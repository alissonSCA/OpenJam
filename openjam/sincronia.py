"""Sincroniza uma partitura (Guitar Pro, MIDI, MusicXML/MuseScore) e uma letra .lrc com
faixas gravadas — por exemplo, as exportadas pelo Moises.

Usado pela ferramenta `ferramentas/sincronizar.py`; o resultado vai para o
`openjam.toml` da música (`partitura = ...` e `[sincronia] pontos = ...`), que o
carregador de faixas (`importers/stems.py`) aplica com `TimeMap.apply`.

Partitura × gravação, em três passos:

  1. GRADE — os tempos da partitura (do próprio arquivo) e os da gravação: da faixa de
     metrônomo, se houver (exatos), senão detectados na bateria/acompanhamento
     (`rhythm.py`). Se uma grade for o dobro da outra (andamento lido em dobro), a mais
     larga é subdividida.
  2. ENCAIXE — em cada tempo, o "croma" (quanto soa de cada uma das 12 notas) e se há som,
     dos dois lados, comparando cada trilha da partitura com a faixa do mesmo instrumento
     (guitarra × Guitarras, baixo × Baixo, voz × Voz; o resto × Outros). Uma programação
     dinâmica (DTW) acha a correspondência tempo a tempo, aceitando introdução, trechos a
     mais de um lado ou do outro e andamento que varia. Cada tempo casado vira um ponto
     do mapa.
  3. AJUSTE FINO — os ataques das notas (já no tempo da gravação) são comparados com os
     ataques das faixas, janela por janela (±80 ms): corrige o atraso de detecção e o
     quanto a banda toca "na frente" ou "atrás" do tempo.

Sem grade (gravação sem pulso claro), o encaixe é feito em quadros de 0,1 s.

A letra é encaixada comparando o início das linhas/palavras com as frases e notas da
faixa de voz (`lyrics_align`), procurando em ±60 s (vídeos costumam ter introdução).
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .model import TONES, Note, Song, Stem, TimeMap, Voice, apply_note_edits, merge_voices
from .i18n import decimal_mark, tt

SR = 22050
SCORE_EXTS = (".gp3", ".gp4", ".gp5", ".gpx", ".gp", ".mid", ".midi", ".musicxml",
              ".xml", ".mxl", ".mscz", ".mscx")
AUDIO_IN = (".mp3", ".wav", ".flac", ".ogg", ".opus", ".aif", ".aiff", ".m4a", ".mp4", ".wma", ".aac")
LYRIC_EXTS = (".lrc", ".yaml", ".yml", ".json")
STEM_EXTS = (".zip",)

# --------------------------------------------------------------- categorias
_DRUM = r"drum|bateria|percuss|\bkit\b"
_BASS = r"\bbass|baixo|contrabaixo"
_VOX = r"vocal|\bvoz|vozes|voice|\bvox|canto|\bsing|melodia|soprano|tenor|\bcoro|choir"
_KEYS = r"piano|keys|teclado|synth|organ|[oó]rg[aã]o|rhodes|\bpad\b"
_GTR = r"guitar|guitarra|viol[aã]o|\bgtr|dist|overdrive|\blead|rhythm|\bsolo|\bbase\b"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9áéíóúâêôãõç]+", " ", s.lower()).strip()


def voice_category(v: Voice) -> str:
    """Instrumento de uma trilha da partitura: guitarra, baixo, voz, teclas, bateria, outro."""
    if v.instrument in ("guitarra", "baixo", "bateria"):
        return v.instrument
    if v.instrument == "teclado":
        return "teclas"
    n = _norm(v.name)
    for cat, pat in (("bateria", _DRUM), ("baixo", _BASS), ("voz", _VOX), ("teclas", _KEYS),
                     ("guitarra", _GTR)):
        if re.search(pat, n):
            return cat
    return "outro"


def stem_category(st: Stem) -> str:
    """Instrumento de uma faixa gravada (pelo nome que o Moises dá ou pelo manifesto)."""
    if st.kind == "metronomo":
        return "metronomo"
    if st.kind == "voz":
        return "voz"
    n = _norm(st.name + " " + os.path.splitext(os.path.basename(st.path))[0])
    for cat, pat in (("bateria", _DRUM), ("baixo", _BASS), ("guitarra", r"guitar|guitarra|viol[aã]o"),
                     ("teclas", _KEYS), ("voz", _VOX)):
        if re.search(pat, n):
            return cat
    return "outro"


@dataclass
class Group:
    """Trilhas da partitura × faixas da gravação que tocam a mesma coisa."""
    label: str
    voices: list[int]
    stems: list[int]
    fmin: float = 60.0
    fmax: float = 4000.0


def auto_links(voices: list[Voice], stems: list[Stem]) -> dict[int, Optional[str]]:
    """Que faixa gravada toca cada trilha da partitura, adivinhado pelo instrumento (e pelo nome,
    quando há várias faixas do mesmo instrumento): {trilha: arquivo da faixa ou None}."""
    import difflib
    out: dict[int, Optional[str]] = {i: None for i in range(len(voices))}
    vc = [voice_category(v) for v in voices]
    sc = [stem_category(s) for s in stems]
    for cat in ("guitarra", "baixo", "voz", "teclas", "bateria"):
        vi = [i for i, c in enumerate(vc) if c == cat]
        si = [j for j, c in enumerate(sc) if c == cat]
        if not (vi and si):
            continue
        if len(vi) > 1 and len(si) > 1:        # guitarra 1/2 × solo/base: os nomes mais parecidos
            score = sorted(((difflib.SequenceMatcher(None, _norm(voices[i].name),
                                                     _norm(stems[j].name)).ratio(), -i, -j)
                            for i in vi for j in si), reverse=True)
            for _r, i, j in score:
                name = os.path.basename(stems[-j].path)
                if out[-i] is None and name not in out.values():
                    out[-i] = name
        for i in vi:
            out[i] = out[i] or os.path.basename(stems[si[0]].path)
    return out


def linked_files(f) -> tuple:
    """As faixas de uma ligação: nenhuma, uma ("Guitarras.wav") ou várias (a limpa e a distorcida)."""
    return () if not f else (f,) if isinstance(f, str) else tuple(f)


def link_groups(voices: list[Voice], stems: list[Stem], links: dict) -> list[Group]:
    """Os grupos a comparar quando o professor disse que faixa é cada trilha."""
    out = []
    for j, st in enumerate(stems):
        vi = [i for i, f in sorted(links.items()) if os.path.basename(st.path) in linked_files(f)
              and i < len(voices) and voice_category(voices[i]) != "bateria"]
        if vi and stem_category(st) not in ("bateria", "metronomo"):
            lo, hi = (30.0, 1200.0) if voice_category(voices[vi[0]]) == "baixo" else (70.0, 4000.0)
            out.append(Group(voice_category(voices[vi[0]]), vi, [j], lo, hi))
    return out


def pair_groups(voices: list[Voice], stems: list[Stem], links: Optional[dict] = None) -> list[Group]:
    """`links`: ligações feitas à mão (None = adivinhar pelo instrumento)."""
    if links:
        g = [g for g in link_groups(voices, stems, links) if any(voices[i].notes for i in g.voices)]
        if g:
            return g
    vc = [voice_category(v) for v in voices]
    sc = [stem_category(s) for s in stems]
    groups: list[Group] = []
    used_v: set[int] = set()
    for cat in ("guitarra", "baixo", "voz", "teclas"):
        vi = [i for i, c in enumerate(vc) if c == cat]
        si = [j for j, c in enumerate(sc) if c == cat]
        if vi and si:
            lo, hi = (30.0, 1200.0) if cat == "baixo" else (70.0, 4000.0)
            groups.append(Group(cat, vi, si, lo, hi))
            used_v.update(vi)
    rest = [i for i, c in enumerate(vc) if i not in used_v and c not in ("bateria", "voz")]
    other = [j for j, c in enumerate(sc) if c in ("outro", "teclas", "guitarra")
             and not any(j in g.stems for g in groups)]
    if rest and other:
        groups.append(Group("outros", rest, other))
    if not groups:   # nada combina pelo nome: tudo × tudo (menos bateria e metrônomo)
        vi = [i for i, c in enumerate(vc) if c != "bateria"]
        si = [j for j, c in enumerate(sc) if c not in ("bateria", "metronomo")]
        if vi and si:
            groups.append(Group("tudo", vi, si, 40.0, 4000.0))
    return groups


# ------------------------------------------------------------------- áudio
def load_mono(path: str, sr: int = SR) -> np.ndarray:
    from .engine import resample
    from .importers.stems import read_audio_any
    x, fsr = read_audio_any(path)
    x = x.mean(axis=1).astype(np.float32) if x.ndim > 1 else x.astype(np.float32)
    if fsr == 2 * sr:
        x = x[: len(x) // 2 * 2].reshape(-1, 2).mean(axis=1)
    elif fsr != sr:
        x = resample(x, fsr, sr)
    return np.ascontiguousarray(x, np.float32)


def _place(x: np.ndarray, offset: float, sr: int = SR) -> np.ndarray:
    pad = int(round(offset * sr))
    if pad > 0:
        return np.concatenate([np.zeros(pad, np.float32), x])
    if pad < 0:
        return x[-pad:]
    return x


def _frames(x: np.ndarray, n_fft: int, hop: int):
    n = 1 + max(0, len(x) - n_fft) // hop
    return n


def tuning_of(x: np.ndarray, sr: int = SR) -> float:
    """Quanto a gravação foge do Lá = 440 Hz, em semitons (−0,5 a 0,5): −0,4 ≈ 430 Hz."""
    n, pad = 8192, 4
    if len(x) < n:
        return 0.0
    win = np.hanning(n)
    f = np.fft.rfftfreq(n * pad, 1 / sr)
    lo, hi = np.searchsorted(f, [110.0, 900.0])
    z = 0j
    for i in np.linspace(0, len(x) - n, min(400, len(x) // n + 1)).astype(int):
        m = np.abs(np.fft.rfft(x[i:i + n] * win, n * pad))[lo:hi]
        k = np.flatnonzero((m[1:-1] > m[:-2]) & (m[1:-1] >= m[2:]) & (m[1:-1] > 0.15 * m.max())) + 1
        z += np.sum(m[k] * np.exp(2j * np.pi * 12 * np.log2(f[lo + k] / 440.0)))
    return float(np.angle(z) / (2 * np.pi)) if abs(z) else 0.0


def chroma(x: np.ndarray, fmin: float, fmax: float, sr: int = SR,
           n_fft: int = 4096, hop: int = 1024, tuning: float = 0.0
           ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(tempos dos quadros, croma (n, 12), volume em dB (n,)). `tuning`: ver tuning_of."""
    n = _frames(x, n_fft, hop)
    if len(x) < n_fft:
        return np.zeros(0), np.zeros((0, 12)), np.zeros(0)
    f = np.fft.rfftfreq(n_fft, 1 / sr)
    sel = np.flatnonzero((f >= fmin) & (f <= fmax))
    pc = (np.round(12 * np.log2(f[sel] / 440.0) + 69 - tuning).astype(int)) % 12
    M = np.zeros((len(sel), 12), np.float32)
    M[np.arange(len(sel)), pc] = 1.0
    win = np.hanning(n_fft).astype(np.float32)
    C = np.zeros((n, 12), np.float32)
    db = np.zeros(n, np.float32)
    view = np.lib.stride_tricks.sliding_window_view(x, n_fft)
    for i0 in range(0, n, 512):
        idx = np.arange(i0, min(n, i0 + 512))
        fr = view[idx * hop]
        db[idx] = 10 * np.log10(np.mean(fr * fr, axis=1) + 1e-10)
        mag = np.abs(np.fft.rfft(fr * win, axis=1))[:, sel]
        C[idx] = mag @ M
    t = (np.arange(n) * hop + n_fft / 2) / sr
    return t, C, db


ONSET_FPS = SR / 110          # ~200 quadros/s
ONSET_NFFT = 512


def onset_env(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """Fluxo espectral positivo (log), ~200 quadros/s: um ataque no instante t dá um pico
    no quadro (t + ONSET_DELAY) · ONSET_FPS."""
    hop, n_fft = 110, ONSET_NFFT
    if len(x) < n_fft:
        return np.zeros(0, np.float32)
    n = _frames(x, n_fft, hop)
    win = np.hanning(n_fft).astype(np.float32)
    view = np.lib.stride_tricks.sliding_window_view(x, n_fft)
    env = np.zeros(n, np.float32)
    prev = None
    for i0 in range(0, n, 2048):
        idx = np.arange(i0, min(n, i0 + 2048))
        mag = np.log1p(100 * np.abs(np.fft.rfft(view[idx * hop] * win, axis=1)))
        p = np.vstack([mag[:1] if prev is None else prev[None], mag[:-1]])
        env[idx] = np.maximum(0, mag - p).sum(axis=1)
        prev = mag[-1]
    k = int(ONSET_FPS * 0.5)
    env = np.maximum(0, env - np.convolve(env, np.ones(k) / k, "same"))
    sd = float(env.std()) or 1.0
    return env / sd


# O quadro k começa em k / ONSET_FPS; o pico do fluxo de um ataque aparece no quadro
# cuja janela acabou de engolir o ataque, ~16 ms ANTES dele (medido com cordas
# sintéticas em tests/test_sincronia.py)
ONSET_DELAY = -0.016


# --------------------------------------------------------- grades e features
def _subdivide(times: np.ndarray, k: int) -> np.ndarray:
    if k <= 1 or len(times) < 2:
        return times
    out = [times[i] + (times[i + 1] - times[i]) * j / k
           for i in range(len(times) - 1) for j in range(k)]
    return np.array(out + [times[-1]])


def _edges(times: np.ndarray) -> np.ndarray:
    """Bordas das células: cada tempo até o próximo; a última dura um período mediano."""
    per = float(np.median(np.diff(times))) if len(times) > 1 else 0.5
    return np.append(times, times[-1] + per)


def audio_cells(t: np.ndarray, C: np.ndarray, db: np.ndarray, edges: np.ndarray):
    """Croma e "há som" (0–1) médios em cada célula da grade do áudio."""
    G = len(edges) - 1
    if len(t) == 0:
        return np.zeros((G, 12)), np.zeros(G)
    i0 = np.searchsorted(t, edges[:-1])
    i1 = np.maximum(np.searchsorted(t, edges[1:]), i0 + 1)
    i0 = np.clip(i0, 0, len(t) - 1)
    i1 = np.clip(i1, 1, len(t))
    cs = np.vstack([np.zeros((1, 12)), np.cumsum(C, axis=0)])
    p = 10 ** (db / 10)
    ps = np.concatenate([[0.0], np.cumsum(p)])
    cnt = np.maximum(1, i1 - i0)[:, None]
    F = (cs[i1] - cs[i0]) / cnt
    lvl = 10 * np.log10((ps[i1] - ps[i0]) / cnt[:, 0] + 1e-10)
    ref = float(np.percentile(db, 95)) if len(db) else 0.0
    act = np.clip((lvl - (ref - 35)) / 20, 0, 1)
    return F, act


def score_cells(notes: list[Note], edges: np.ndarray):
    """Croma esperado (com o 3º harmônico, a quinta) e "há som" em cada célula."""
    G = len(edges) - 1
    F = np.zeros((G, 12))
    cover = np.zeros(G)
    for n in notes:
        if n.end <= edges[0] or n.start >= edges[-1]:
            continue
        a = max(0, int(np.searchsorted(edges, n.start, "right")) - 1)
        b = min(G, int(np.searchsorted(edges, n.end, "left")))
        pc = int(round(n.midi)) % 12
        for i in range(a, b):
            ov = min(n.end, edges[i + 1]) - max(n.start, edges[i])
            if ov <= 0:
                continue
            w = ov * np.exp(-max(0.0, edges[i] - n.start) / 2.0)
            F[i, pc] += w
            F[i, (pc + 7) % 12] += 0.3 * w
            cover[i] += ov
    dur = np.maximum(1e-6, np.diff(edges))
    act = np.clip(2 * cover / dur, 0, 1)
    return F, act


def cost_matrix(blocks) -> np.ndarray:
    """Custo (0–1) de casar a célula i da partitura com a j do áudio, média dos grupos.
    blocks: [(F_score, act_score, F_audio, act_audio), ...]."""
    total = None
    for Fs, As, Fa, Aa in blocks:
        ns = Fs / (np.linalg.norm(Fs, axis=1, keepdims=True) + 1e-9)
        na = Fa / (np.linalg.norm(Fa, axis=1, keepdims=True) + 1e-9)
        cos = np.clip(ns @ na.T, 0, 1)
        c = As[:, None] * Aa[None, :] * (1 - cos) + np.abs(As[:, None] - Aa[None, :])
        total = c if total is None else total + c
    return (total / len(blocks)).astype(np.float32)


def _center(F: np.ndarray) -> np.ndarray:
    """Croma em raiz e sem a média: o que todas as células têm em comum não conta."""
    F = np.sqrt(F / (F.sum(axis=1, keepdims=True) + 1e-9))
    F = F - F.mean(axis=1, keepdims=True)
    return F / (np.linalg.norm(F, axis=1, keepdims=True) + 1e-9)


def long_runs(blocks, jump: float = 6.0, slip: float = 0.9, base: float = 0.3
              ) -> list[tuple[int, int, int]]:
    """O encaixe para músicas que repetem muito os mesmos acordes, para mixagens e para vídeos com
    um trecho cortado. Segue a partitura tempo a tempo pela gravação; escorregar um tempo (a
    detecção perdeu ou inventou um) custa `slip` e pular adiante custa `jump`, qualquer que seja o
    tamanho do pulo. Assim um corte de 16 compassos vira UM pulo, e não dezenas de pulinhos. O
    começo e o fim são livres dos dois lados. Mesmo formato de `dtw`."""
    M = sum(As[:, None] * (_center(Fs) @ _center(Fa).T) for Fs, As, Fa, _Aa in blocks) / len(blocks) - base
    n, m = M.shape
    V = np.full(n, -np.inf)
    back = np.full((n, m), -1, np.int32)        # célula da partitura no tempo anterior; -1 = começa aqui
    best, end = -np.inf, (0, 0)
    for j in range(m):
        prev = np.concatenate([[-np.inf], V[:-1]])
        cand, frm = np.zeros(n), np.full(n, -1)
        for v, i0 in ((prev, np.arange(n) - 1), (V - slip, np.arange(n)),
                      (np.concatenate([[-np.inf] * 2, V[:-2]]) - slip, np.arange(n) - 2)):
            up = v > cand
            cand[up], frm[up] = v[up], i0[up]
        top = np.maximum.accumulate(V)          # o melhor de todos os que ficaram para trás
        arg = np.maximum.accumulate(np.where(V >= top, np.arange(n), 0))
        far = np.concatenate([[-np.inf], top[:-1]]) - jump
        up = far > cand
        cand[up], frm[up] = far[up], np.concatenate([[0], arg[:-1]])[up]
        V = cand + M[:, j]
        back[:, j] = frm
        i = int(np.argmax(V))
        if V[i] > best:
            best, end = float(V[i]), (i, j)
    path, (i, j) = [], end
    while j >= 0 and i >= 0:
        path.append((i, j, 0))
        i, j = int(back[i, j]), j - 1
    path.reverse()
    return [(i, j, 0 if not k or (i, j) == (path[k - 1][0] + 1, path[k - 1][1] + 1) else 3)
            for k, (i, j, _s) in enumerate(path)]


def _steady(s: np.ndarray, a: np.ndarray, half: float = 14.0) -> np.ndarray:
    """O andamento de uma banda muda devagar, mas a detecção de tempos às vezes perde ou inventa um.
    Cada ponto vira o valor de uma reta ajustada aos vizinhos (±`half` tempos), sem atravessar os
    cortes: some o degrau de meio tempo que cada escorregão deixa."""
    out = a.astype(float).copy()
    per = float(np.median(np.diff(s))) if len(s) > 1 else 0.5
    cuts = [0] + [i + 1 for i in range(len(s) - 1) if s[i + 1] - s[i] > 3.5 * per or a[i + 1] - a[i] > 3.5 * per]
    for i0, i1 in zip(cuts, cuts[1:] + [len(s)]):
        S_, A_ = s[i0:i1], a[i0:i1]
        if len(S_) < 6:
            continue
        for i in range(i0, i1):
            w = np.clip(1 - np.abs((S_ - s[i]) / (half * per)) ** 3, 0, None) ** 3
            x = S_ - s[i]
            sw, sx, sy = w.sum(), (w * x).sum(), (w * A_).sum()
            det = sw * (w * x * x).sum() - sx * sx
            out[i] = (((w * x * x).sum() * sy - sx * (w * x * A_).sum()) / det) if det > 1e-9 else a[i]
    return np.maximum.accumulate(out + np.arange(len(out)) * 1e-6)


def move_cut(tm: TimeMap, cut: tuple[float, float], delta: float) -> TimeMap:
    """Muda ONDE um corte acontece, sem mudar o tamanho: com `delta` < 0 a gravação pula mais cedo
    na partitura. Serve quando os acordes se repetem e mais de um lugar soa igual."""
    s0, s1 = cut
    L = s1 - s0
    if delta < 0:
        pts = [(s + L if s0 + delta <= s <= s0 + 1e-6 else s, a) for s, a in tm.points]
    else:
        pts = [(s - L if s1 - 1e-6 <= s <= s1 + delta else s, a) for s, a in tm.points]
    edge = s0 + delta
    at = float(tm(edge)) if delta < 0 else float(tm(s1 + delta))
    pts = [(s, a) for s, a in pts if not edge < s < edge + L and abs(s - edge) > 0.02 and abs(s - edge - L) > 0.02]
    return TimeMap(pts + [(edge, at - 0.0005), (edge + L, at + 0.0005)])


def lyric_anchors(song: Song, lines) -> list[tuple[float, float]]:
    """[(tempo na partitura, tempo na gravação)] das linhas da letra (.lrc) que a partitura também
    canta, casando as palavras. Dá só uma ideia do tempo (±0,5 s), mas não se confunde quando os
    acordes se repetem."""
    import difflib
    clean = lambda w: re.sub(r"[^a-z0-9à-ÿ]", "", w.lower())     # noqa: E731
    best: list = []
    for v in song.voices:
        words, buf, t0 = [], "", 0.0
        for n in v.notes:
            if not n.lyric:
                continue
            t0 = n.start if not buf else t0
            buf += n.lyric.rstrip("-")
            if not n.lyric.endswith("-"):
                words += [(t0, clean(w)) for w in buf.split()]
                buf = ""
        words = [w for w in words if w[1]]
        flat = [(i, clean(w), k) for i, ln in enumerate(lines) for k, w in enumerate(ln.text.split()) if clean(w)]
        if len(words) < 8 or len(flat) < 8:
            continue
        sm = difflib.SequenceMatcher(None, [w for _t, w in words], [w for _i, w, _k in flat], autojunk=False)
        got: dict[int, tuple[float, float]] = {}
        for x, y, size in sm.get_matching_blocks():
            for q in range(size if size >= 3 else 0):
                i, _w, k = flat[y + q]
                if k == 0 and i not in got:
                    got[i] = (words[x + q][0], lines[i].start)
        if len(got) > len(best):
            best = [got[i] for i in sorted(got)]
    return best


def place_cuts(tm: TimeMap, bars: list[float], anchors: list, sections=()) -> TimeMap:
    """Escolhe o lugar de cada corte que mais combina com a letra (de compasso em compasso)."""
    if len(anchors) < 6 or not bars:
        return tm
    bars_ = np.array(bars)

    def err(m: TimeMap) -> float:
        d = [abs(float(m(s)) - a) for s, a in anchors]
        # empate (±1 compasso): o corte costuma começar ou acabar na virada de uma parte da música
        edge = any(abs(t - x) < 0.1 for t in sections for x in m.skips[k])
        return float(np.mean(np.minimum(d, 4.0))) - (0.1 if edge else 0.0)
    for k in range(len(tm.skips)):             # `err` olha para o corte `k`
        best, best_e = tm, err(tm)
        base = tm.skips[k]
        for b in bars_[np.abs(bars_ - base[0]) < 40]:
            try:
                m = move_cut(tm, base, float(b - base[0]))
            except (ValueError, IndexError):
                continue
            if len(m.skips) == len(tm.skips) and err(m) < best_e - 0.02:
                best, best_e = m, err(m)
        tm = best
    return tm


def find_key_shift(blocks, min_gain: float = 0.12) -> int:
    """Quantos semitons a gravação está acima (+) ou abaixo (−) da partitura. Compara 16 tempos
    seguidos de cada vez, em qualquer lugar da partitura: não depende do encaixe estar certo. Só
    sai do zero quando a diferença é clara."""
    L = 16
    score = np.zeros(12)
    for Fs, As, Fa, Aa in blocks:
        A, B = _center(Fs) * (As[:, None] > 0.2), _center(Fa)
        n, m = len(A), len(B)
        if n < 2 * L or m < 2 * L:
            continue
        for k in range(12):
            M = np.roll(A, k, axis=1) @ B.T
            c = np.zeros((n + 1, m + 1))
            for i in range(n):
                c[i + 1, 1:] = c[i, :-1] + M[i]
            score[k] += float(np.median((c[L:, L:] - c[:-L, :-L]).max(axis=0))) / L
    k = int(np.argmax(score))
    if k == 0 or score[k] < score[0] + min_gain * len(blocks) or \
            score[k] < np.sort(score)[-2] + 0.05 * len(blocks):
        return 0
    return k - 12 if k > 6 else k


def dtw(C: np.ndarray, pen_v: float = 0.4, pen_h: float = 0.4) -> list[tuple[int, int, int]]:
    """Caminho de menor custo pela matriz (partitura × áudio). A partitura é percorrida
    inteira; no áudio o começo e o fim são livres (introdução, final a mais).
    Passos: diagonal (0, casou: paga o custo da célula), vertical (1, tempo da partitura
    sem par) e horizontal (2, tempo do áudio sem par) — os dois últimos pagam só a
    penalidade, para que um trecho a mais de um dos lados seja pulado em vez de casado à
    força. Devolve [(i, j, passo)]."""
    n, m = C.shape
    D = np.full((n, m), np.inf)
    step = np.zeros((n, m), np.int8)
    hfrom = np.zeros((n, m), np.int32)
    ar = np.arange(m)
    D[0] = C[0]
    step[0] = 3                                       # começo
    for i in range(1, n):
        diag = np.full(m, np.inf)
        diag[1:] = D[i - 1, :-1] + C[i, 1:]
        vert = D[i - 1] + pen_v
        E = np.minimum(diag, vert)
        st = np.where(diag <= vert, 0, 1).astype(np.int8)
        P = np.arange(1, m + 1) * pen_h
        G = E - P
        cm = np.minimum.accumulate(G)
        arg = np.maximum.accumulate(np.where(G <= cm, ar, 0))
        H = P + cm
        use_h = H < E - 1e-9
        D[i] = np.where(use_h, H, E)
        step[i] = np.where(use_h, 2, st)
        hfrom[i] = arg
    i, j = n - 1, int(np.argmin(D[n - 1]))
    path = []
    while True:
        s = int(step[i, j])
        if s == 2:
            k = int(hfrom[i, j])
            for jj in range(j, k, -1):
                path.append((i, jj, 2))
            j = k
            s = int(step[i, j])
            if s == 2:   # não deve acontecer; evita laço
                s = 0
        path.append((i, j, s))
        if s == 3 or i == 0:
            break
        if s == 0:
            i, j = i - 1, j - 1
        else:
            i -= 1
        if j < 0:
            break
    return path[::-1]


# --------------------------------------------------------------- resultado
@dataclass
class SyncResult:
    timemap: TimeMap
    grid: str               # "metrônomo", "bateria", "acompanhamento" ou "quadros"
    groups: list[str]
    matched: float          # fração dos tempos da partitura (com som) casados 1:1
    cost: float             # custo médio nos tempos casados (0 = idêntico)
    fine_ms: float          # ajuste fino mediano aplicado
    score_bpm: float = 0.0
    audio_bpm: float = 0.0
    notes: list[str] = field(default_factory=list)
    transpose: int = 0      # semitons: a gravação acima (+) ou abaixo (−) da partitura
    tuning: float = 0.0     # afinação da gravação em relação ao Lá 440 (semitons)
    lost: float = 0.0       # segundos da partitura que a gravação não tem

    @property
    def confidence(self) -> str:
        if self.matched >= 0.85 and self.cost <= 0.40:
            return "alta"
        if self.matched >= 0.6 and self.cost <= 0.55:
            return "média"
        return "baixa"

    def describe(self) -> str:
        pts = self.timemap.points
        txt = (tt("{0} pontos ({1}), confiança {2} — {3:.0%} dos tempos casados", len(pts), tt(self.grid), tt(self.confidence), self.matched))
        if pts:
            ini = pts[0][1] - pts[0][0]
            txt += tt("; a partitura começa {0:.2f} s ", abs(ini)).replace(".", decimal_mark())
            txt += tt("depois") if ini >= 0 else tt("antes")
        return txt


def _bar_number(song: Song, t: float) -> int:
    """Número do compasso (1, 2, …) que contém o tempo t da partitura."""
    downs = [bt for bt, d in song.beats if d]
    return max(1, int(np.searchsorted(np.array(downs), t + 1e-6, "right"))) if downs else 0


def _score_beats(song: Song) -> np.ndarray:
    return np.array(sorted({round(t, 6) for t, _ in song.beats}), float)


def _clean_anchors(s: np.ndarray, a: np.ndarray, period: float):
    """Tira pontos que destoam dos vizinhos e garante ordem crescente."""
    if len(s) < 3:
        return s, a
    d = a - s
    k = 7
    pad = np.pad(d, k // 2, mode="edge")
    med = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1)
    ok = np.abs(d - med) <= max(0.06, 0.3 * period)
    s, a = s[ok], a[ok]
    keep_s, keep_a = [], []
    for x, y in zip(s, a):
        if keep_s and (x <= keep_s[-1] or y <= keep_a[-1]):
            continue
        keep_s.append(x); keep_a.append(y)
    return np.array(keep_s), np.array(keep_a)


def _bridge_jumps(s: np.ndarray, a: np.ndarray, jumps: Optional[list] = None
                  ) -> tuple[np.ndarray, np.ndarray]:
    """Onde a gravação tem um trecho a mais (ou a partitura tem um trecho que a gravação
    não tem), o mapa dá um salto entre dois pontos. Sem cuidado, as notas do meio seriam
    esticadas por cima do salto. O trecho casado anterior termina com o ponto do FIM da
    sua última célula; o que sobra até o ponto seguinte é o começo do trecho seguinte (o
    DTW costuma perder a 1ª célula depois de um pulo). Então o salto acontece todo logo
    depois do ponto anterior e as notas do meio seguem o andamento do trecho seguinte.
    `jumps` recebe (tempo na partitura, segundos a mais na gravação)."""
    if len(s) < 4:
        return s, a
    ds, da = np.diff(s), np.diff(a)
    slope = da / np.maximum(ds, 1e-9)
    ref = float(np.median(slope))
    out_s, out_a = [s[0]], [a[0]]
    e = 0.0005
    for k in range(len(ds)):
        r = slope[k] / ref
        if (r > 1.6 or r < 0.6) and max(ds[k], da[k]) > 0.3:
            nxt = slope[k + 1:k + 5]
            sl = float(np.median(nxt)) if len(nxt) else ref
            bs = max(s[k] + e, s[k + 1] - (da[k] - e) / sl)
            ba = max(a[k] + e, a[k + 1] - (ds[k] - e) * sl)
            if s[k] < bs < s[k + 1] and a[k] < ba < a[k + 1]:
                out_s.append(bs); out_a.append(ba)
            if jumps is not None:
                jumps.append((float(s[k]), float(da[k] - ds[k] * sl)))
        out_s.append(s[k + 1]); out_a.append(a[k + 1])
    return np.array(out_s), np.array(out_a)


def _smooth(s: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Tempos detectados (sem metrônomo) tremem alguns ms: suaviza o deslocamento com uma
    mediana curta, que preserva mudanças de andamento."""
    if len(a) < 5:
        return a
    d = a - s
    pad = np.pad(d, 2, mode="edge")
    return s + np.median(np.lib.stride_tricks.sliding_window_view(pad, 5), axis=1)


def _solid_runs(path, s_grid: np.ndarray, min_secs: float = 1.5, min_cells: int = 3):
    """Só as sequências de casamentos 1:1 seguidos. Um casamento solto no meio de um
    trecho pulado é coincidência (um acorde parecido), não encaixe."""
    runs, cur = [], []
    for i, j, st in path:
        if st in (0, 3) and cur and (i, j) == (cur[-1][0] + 1, cur[-1][1] + 1):
            cur.append((i, j, st))
            continue
        if cur:
            runs.append(cur)
        cur = [(i, j, st)] if st in (0, 3) else []
    if cur:
        runs.append(cur)
    keep = []
    for r in runs:
        secs = s_grid[min(len(s_grid) - 1, r[-1][0])] - s_grid[r[0][0]]
        if len(r) >= min_cells and secs >= min_secs or len(runs) == 1:
            keep.extend(r)
    return keep


def align_score(song: Song, stems: list[Stem], audio: dict[str, np.ndarray],
                beats: Optional[list] = None, grid_name: str = "",
                progress=lambda msg: None, links: Optional[dict] = None, anchors: Optional[list] = None) -> SyncResult:
    """Acha o mapa partitura → gravação. `audio`: caminho → mono a 22 050 Hz (já lido);
    `beats`: grade da gravação [(t, compasso?)] (None = detectar)."""
    groups = pair_groups(song.voices, stems, links)
    if not groups:
        raise ValueError(tt("não achei faixas para comparar com a partitura"))
    notes_by_group = [[n for vi in g.voices for n in song.voices[vi].notes] for g in groups]
    if not any(notes_by_group):
        raise ValueError(tt("a partitura não tem notas"))

    def mix(idx):
        xs = [_place(audio[stems[j].path], stems[j].offset) for j in idx]
        n = max(len(x) for x in xs)
        out = np.zeros(n, np.float32)
        for x in xs:
            out[: len(x)] += x
        return out

    progress(tt("Lendo as notas das faixas…"))
    tuning = tuning_of(mix(sorted({j for g in groups for j in g.stems})))
    if abs(tuning) < 0.08:
        tuning = 0.0
    feats = []
    for g in groups:
        x = mix(g.stems)
        feats.append(chroma(x, g.fmin, g.fmax, tuning=tuning))

    sb = _score_beats(song)
    ab = np.array([t for t, _ in beats], float) if beats else np.zeros(0)
    notes_out: list[str] = []
    use_beats = len(sb) >= 8 and len(ab) >= 8
    if use_beats:
        ps, pa = float(np.median(np.diff(sb))), float(np.median(np.diff(ab)))
        r = pa / ps
        if r >= 1.5:
            k = int(round(r)); ab = _subdivide(ab, k)
            notes_out.append(tt("tempos da gravação divididos por {0}", k))
        elif r <= 1 / 1.5:
            k = int(round(1 / r)); sb = _subdivide(sb, k)
            notes_out.append(tt("tempos da partitura divididos por {0}", k))
        s_grid, a_grid = sb, ab
        pen = 0.3
    else:
        grid_name = "quadros"
        hop = 0.1
        end_s = max(n.end for ns in notes_by_group for n in ns) + 1.0
        end_a = max(len(audio[stems[j].path]) / SR + stems[j].offset for g in groups for j in g.stems)
        s_grid = np.arange(min(0.0, min(n.start for ns in notes_by_group for n in ns)), end_s, hop)
        a_grid = np.arange(0.0, end_a, hop)
        pen = 0.5
    se, ae = _edges(s_grid), _edges(a_grid)
    blocks = []
    for (t, Cg, db), notes in zip(feats, notes_by_group):
        Fs, As = score_cells(notes, se)
        Fa, Aa = audio_cells(t, Cg, db, ae)
        blocks.append((Fs, As, Fa, Aa))
    progress(tt("Procurando o encaixe…"))
    shift = find_key_shift(blocks) if use_beats else 0
    if shift:
        blocks = [(np.roll(Fs, shift, axis=1), As, Fa, Aa) for Fs, As, Fa, Aa in blocks]
    C = cost_matrix(blocks)
    path = dtw(C, pen, pen)
    act_s = np.max([b[1] for b in blocks], axis=0)
    # só tempos com nota na partitura viram ponto: silêncio casa com silêncio em qualquer
    # lugar (introdução, final), então não diz nada
    diag = [(i, j) for i, j, st in _solid_runs(path, s_grid) if act_s[i] > 0.2]
    ii = np.array([p[0] for p in diag], int)
    jj = np.array([p[1] for p in diag], int)
    active = act_s > 0.2
    matched = float(np.mean(np.isin(np.flatnonzero(active), ii))) if active.any() else 0.0
    cost = float(np.mean(C[ii, jj][active[ii]])) if len(ii) and active[ii].any() else 1.0
    steady = False
    if use_beats and (matched < 0.6 or cost > 0.55):
        # música que repete os acordes, mixagem ou vídeo cortado: poucos trechos, e longos
        # faixa por faixa e com tudo somado: onde só um instrumento toca, a soma acerta mais
        tries = [blocks]
        if len(blocks) > 1:
            t, Cg, db = chroma(mix(sorted({j for g in groups for j in g.stems})), 60.0, 2000.0, tuning=tuning)
            Fs, As = score_cells([n for ns in notes_by_group for n in ns], se)
            tries.append([(np.roll(Fs, shift, axis=1), As, *audio_cells(t, Cg, db, ae))])
        top = max(1, min(int(active.sum()), len(a_grid)))
        m2, alt = -1.0, []
        for bs in tries:
            runs = [(i, j) for i, j, st in _solid_runs(long_runs(bs), s_grid, 6.0, 8) if act_s[i] > 0.2]
            m = len({i for i, _ in runs}) / top
            if m > m2 + 0.02:
                m2, alt, used = m, runs, bs
        if m2 > matched + 0.1:
            steady, matched = True, m2
            keep = {i: j for i, j in alt}               # um tempo da gravação para cada um
            ii = np.array(sorted(keep), int)
            jj = np.array([keep[i] for i in ii], int)
            F = sum(As[ii] * (1 - np.sum(_center(Fs)[ii] * _center(Fa)[jj], axis=1)) for Fs, As, Fa, _ in used)
            cost = float(np.mean(F)) / len(used) * 0.8
    # cada célula casada dá dois pontos: o começo e (quase) o fim. O fim importa onde o
    # caminho pula um trecho: sem ele, as notas do último tempo antes do pulo seriam
    # esticadas por cima do trecho pulado
    se_, ae_ = _edges(s_grid), _edges(a_grid)
    eps = 1e-3
    if steady:
        a_mid = _steady(s_grid[ii], a_grid[jj])
        per = np.median(np.diff(a_mid)) if len(a_mid) > 1 else 0.5
        # onde a gravação pula, o trecho anterior vai até o fim da sua última célula
        gap = np.flatnonzero(np.diff(s_grid[ii]) > 2.5 * np.median(np.diff(s_grid)))
        s_grid_pts = np.concatenate([s_grid[ii], se_[ii[gap] + 1] - eps])
        a_grid_pts = np.concatenate([a_mid, np.minimum(a_mid[gap] + per, a_mid[gap + 1]) - eps])
    s_pts = np.concatenate([s_grid[ii], se_[ii + 1] - eps])
    a_pts = np.concatenate([a_grid[jj], ae_[jj + 1] - eps * (ae_[jj + 1] - a_grid[jj])
                            / np.maximum(1e-6, se_[ii + 1] - s_grid[ii])])
    if steady:
        s_pts, a_pts = s_grid_pts, a_grid_pts
    o = np.argsort(s_pts, kind="stable")
    s_pts, a_pts = s_pts[o], a_pts[o]
    period = float(np.median(np.diff(a_grid))) if len(a_grid) > 1 else 0.5
    s_pts, a_pts = _clean_anchors(s_pts, a_pts, period)
    exact = grid_name == "metrônomo"
    if not exact and not steady:
        a_pts = _smooth(s_pts, a_pts)
    jumps: list = []
    s_pts, a_pts = _bridge_jumps(s_pts, a_pts, jumps)
    for js, extra in jumps:
        bar = _bar_number(song, js)
        where = tt("do compasso {0}", bar) if bar else tt("de {0}:{1:02d}", int(js // 60), int(js % 60))
        if extra > 0:
            notes_out.append(tt("a gravação tem {0:.0f} s a mais depois {1}", extra, where))
        else:
            notes_out.append(tt("a gravação não tem {0:.0f} s da partitura depois {1} (esse "
                                 "trecho fica sem lugar)", -extra, where))
    tm = TimeMap(zip(s_pts, a_pts))
    if steady and anchors:
        moved = place_cuts(tm, [t for t, d in song.beats if d], anchors, [t for t, _ in song.sections])
        if moved is not tm:
            tm, notes_out = moved, [n for n in notes_out if "gravação" not in n or "divid" in n]
            for a, b in tm.skips:
                notes_out.append(tt("a gravação não tem {0:.0f} s da partitura depois {1} (esse "
                                     "trecho fica sem lugar)", b - a, tt("do compasso {0}", _bar_number(song, a + 0.05))))

    # ajuste fino pelos ataques
    progress(tt("Ajuste fino pelos ataques…"))
    fine = 0.0
    try:
        env = None
        for g in groups:
            e = onset_env(mix(g.stems))
            env = e if env is None else (np.pad(env, (0, max(0, len(e) - len(env))))
                                         + np.pad(e, (0, max(0, len(env) - len(e)))))
        onsets = sorted({round(n.start, 4) for ns in notes_by_group for n in ns
                         if not n.legato})
        if steady:                     # os tempos vieram de uma média: procura mais longe antes
            onsets = [t for t in onsets if tm.has_place(t)]
            tm = follow(tm, np.array(onsets), env)
            tm, _ = refine(tm, np.array(onsets), env, max_lag=0.22, win=10.0, hop=5.0)
        tm, fine = refine(tm, np.array(onsets), env)
    except Exception as e:   # o ajuste fino é um bônus: sem ele o mapa já serve
        notes_out.append(tt("sem ajuste fino ({0})", e))
    sbpm = song.bpm or (60 / float(np.median(np.diff(sb))) if len(sb) > 1 else 0.0)
    abpm = 60 / float(np.median(np.diff([t for t, _ in beats]))) if beats and len(beats) > 1 else 0.0
    return SyncResult(tm, grid_name, [g.label for g in groups], matched, cost,
                      fine * 1000, sbpm, abpm, notes_out, shift, tuning, sum(b - a for a, b in tm.skips))


def refine(tm: TimeMap, onsets: np.ndarray, env: np.ndarray, max_lag: float = 0.08,
           win: float = 16.0, hop: float = 8.0) -> tuple[TimeMap, float]:
    """Corrige o mapa janela a janela comparando os ataques esperados (partitura já
    mapeada) com o envelope de ataques das faixas. Devolve (mapa, ajuste mediano em s)."""
    if env is None or len(env) == 0 or len(onsets) < 6 or not tm:
        return tm, 0.0
    k = 3
    sm = np.convolve(env, np.exp(-0.5 * (np.arange(-3 * k, 3 * k + 1) / k) ** 2), "same")
    t_on = np.asarray(tm(onsets)) + ONSET_DELAY
    lags = np.arange(-max_lag, max_lag + 1e-9, 0.005)
    centers, shifts = [], []
    end = float(t_on.max())
    c = float(t_on.min()) + win / 2
    while True:
        sel = t_on[np.abs(t_on - c) <= win / 2]
        if len(sel) >= 6:
            sc = []
            for lag in lags:
                fr = np.round((sel + lag) * ONSET_FPS).astype(int)
                fr = fr[(fr >= 0) & (fr < len(sm))]
                sc.append(sm[fr].mean() if len(fr) else 0.0)
            sc = np.array(sc)
            b = int(np.argmax(sc))
            base = float(np.median(sc))
            if sc[b] > 1.25 * base + 0.2:
                centers.append(c); shifts.append(float(lags[b]))
        if c >= end:
            break
        c = min(end, c + hop)
    if not shifts:
        return tm, 0.0
    sh = np.array(shifts)
    if len(sh) >= 3:   # tira janelas que destoam das vizinhas
        pad = np.pad(sh, 1, mode="edge")
        sh = np.median(np.lib.stride_tricks.sliding_window_view(pad, 3), axis=1)
    cen = np.array(centers)
    pts = [(s, a + float(np.interp(a, cen, sh))) for s, a in tm.points]
    return TimeMap(pts), float(np.median(sh))


def follow(tm: TimeMap, onsets: np.ndarray, env: np.ndarray, max_lag: float = 0.4) -> TimeMap:
    """Ajuste fino de quem ainda pode estar longe (tempos detectados sem metrônomo). Em janelas curtas
    mede quanto adiantar ou atrasar e escolhe o caminho que mais acerta os ataques SEM dar trancos: um
    desvio de uma colcheia, que casa quase tão bem, não compensa o salto que exigiria."""
    k = 3
    sm = np.convolve(env, np.exp(-0.5 * (np.arange(-3 * k, 3 * k + 1) / k) ** 2), "same")
    t_on = np.asarray(tm(onsets)) + ONSET_DELAY
    t_on = t_on[(t_on > 0) & (t_on < len(sm) / ONSET_FPS)]
    if len(t_on) < 20:
        return tm
    lags = np.arange(-max_lag, max_lag + 1e-9, 0.01)
    cen = np.arange(t_on.min(), t_on.max() + 2.0, 2.0)
    G = np.zeros((len(cen), len(lags)))
    for i, c in enumerate(cen):
        d = np.abs(t_on - c)
        sel, w = t_on[d < 6], 1 - d[d < 6] / 6
        if len(sel) < 4:
            continue
        fr = np.clip(np.round((sel[:, None] + lags) * ONSET_FPS).astype(int), 0, len(sm) - 1)
        g = (w[:, None] * sm[fr]).sum(axis=0) / w.sum()
        G[i] = (g - g.mean()) / (g.std() + 0.05)
    step = np.abs(lags[:, None] - lags)                    # mudar 0,1 s em 2 s custa 2 desvios
    V, back = G[0] - 0.5 * np.abs(lags) / max_lag, []
    for i in range(1, len(cen)):
        T = V[:, None] - 20.0 * step
        back.append(T.argmax(axis=0))
        V = T.max(axis=0) + G[i] - 0.5 * np.abs(lags) / max_lag
    j = int(V.argmax())
    path = [j]
    for b in reversed(back):
        j = int(b[j])
        path.append(j)
    lag = lags[np.array(path[::-1])]
    lag = np.convolve(np.pad(lag, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
    return TimeMap([(s, a + float(np.interp(a, cen, lag))) for s, a in tm.points])


# ------------------------------------------------------------------- letra
def vocal_song(stems: list[Stem]) -> Optional[Song]:
    """Notas das faixas de voz (a mesma análise que o OpenJam faz, com cache)."""
    from .importers.stems import _analysis_cached
    song = Song()
    for st in stems:
        if st.kind != "voz":
            continue
        notes, *_ = _analysis_cached(st.path, None, 0)
        for n in notes:
            n.start += st.offset; n.end += st.offset
        song.voices.append(Voice(st.name, notes))
    return song if song.voices else None


def align_lyrics(lines, stems: list[Stem], max_range: float = 60.0):
    """Quanto deslocar a letra (já com o offset atual) para casar com a voz gravada."""
    from .lyrics_align import estimate
    vs = vocal_song(stems)
    if vs is None:
        return None
    return estimate(lines, vs, max_range=max_range)


# ---------------------------------------------------------------- MuseScore
def _musescore_bins() -> list[str]:
    names = ["mscore4portable", "mscore", "musescore4", "musescore", "mscore3", "musescore3",
             "MuseScore4", "MuseScore3", "MuseScore4.exe", "MuseScore3.exe"]
    out = [shutil.which(n) for n in names]
    extra = ["/Applications/MuseScore 4.app/Contents/MacOS/mscore",
             "/Applications/MuseScore 3.app/Contents/MacOS/mscore",
             r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe",
             r"C:\Program Files\MuseScore 3\bin\MuseScore3.exe"]
    out += [p for p in extra if os.path.exists(p)]
    return [p for p in out if p]


def convert_musescore(path: str) -> str:
    """.mscz/.mscx → MusicXML (.mxl) com o MuseScore instalado na máquina."""
    bins = _musescore_bins()
    if not bins:
        raise ValueError(tt("para abrir .mscz é preciso o MuseScore instalado — ou exporte "
                            "no MuseScore: Arquivo → Exportar → MusicXML (.mxl)"))
    out = os.path.join(tempfile.mkdtemp(prefix="openjam-mscz-"),
                       os.path.splitext(os.path.basename(path))[0] + ".mxl")
    env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    last = ""
    for b in bins:
        try:
            r = subprocess.run([b, "-o", out, path], capture_output=True, text=True,
                               timeout=180, env=env)
            if os.path.exists(out) and os.path.getsize(out) > 0:
                return out
            last = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
            last = last[0]
        except (OSError, subprocess.TimeoutExpired) as e:
            last = str(e)
    raise ValueError(tt("o MuseScore não conseguiu exportar o arquivo")
                     + (f": {last}" if last else ""))


def load_score(path: str) -> tuple[Song, str]:
    """Carrega a partitura; devolve (música, arquivo que vai para o pacote)."""
    from .importers import load_song
    src = path
    if path.lower().endswith((".mscz", ".mscx")):
        src = convert_musescore(path)
    song = load_song(src)
    song.lyrics = []
    return song, src


# ----------------------------------------------------------------- manifesto
def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# cabeçalho de tabela TOML ([nome] ou [[nome]]) — e não uma linha de lista de números
_HEADER = re.compile(r'^\[{1,2}\s*[A-Za-z_"][^\]]*\]{1,2}\s*(#.*)?$')


def _strip_section(text: str, header: str) -> str:
    """Remove uma tabela [header] — ou todas as [[header]] se `header` vier entre
    colchetes — até a próxima tabela ou o fim."""
    out, skip = [], False
    for line in text.splitlines():
        st = line.strip()
        if _HEADER.match(st):
            skip = st.split("#")[0].strip() == f"[{header}]"
            if skip:
                continue
        if not skip:
            out.append(line)
    return "\n".join(out).rstrip() + "\n"


def _set_top_key(text: str, key: str, value: str) -> str:
    """Troca (ou cria, antes da primeira tabela) uma chave de 1º nível."""
    lines = text.splitlines()
    first_table = next((i for i, ln in enumerate(lines) if _HEADER.match(ln.strip())), len(lines))
    pat = re.compile(rf"^\s*{key}\s*=")
    for i in range(first_table):
        if pat.match(lines[i]):
            lines[i] = f"{key} = {value}"
            return "\n".join(lines) + "\n"
    lines.insert(first_table, f"{key} = {value}")
    if first_table < len(lines) - 1 and lines[first_table + 1].strip():
        lines.insert(first_table + 1, "")
    return "\n".join(lines) + "\n"


def format_points(points) -> str:
    rows = [f"[{s:.4f}, {a:.4f}]" for s, a in points]
    body = ",\n".join("  " + ", ".join(rows[i:i + 4]) for i in range(0, len(rows), 4))
    return "pontos = [\n" + body + ",\n]\n" if rows else "pontos = []\n"


def build_manifest(old: str, score_name: Optional[str], tm: Optional[TimeMap],
                   faixas: Optional[list[dict]] = None, replace_faixas: bool = False,
                   dueto: Optional[dict] = None, keep_sync: bool = False,
                   notas: Optional[list] = None, letra: Optional[str] = None,
                   divisoes: Optional[list] = None, transpor: int = 0, juncoes: Optional[list] = None,
                   timbres: Optional[dict] = None) -> str:
    """Atualiza o texto do openjam.toml mantendo o resto (e os comentários).
    `replace_faixas`: troca as [[faixa]] existentes (o vocal foi dividido ou juntado de
    novo). `dueto`: a tabela [dueto] (None = tirar). `keep_sync`: não mexe na partitura
    nem na [sincronia] (só o dueto mudou). `notas`: as correções [[nota]] (None = deixar
    como estão). `letra`: nome do .lrc dentro do pacote. `divisoes`: as outras faixas
    divididas entre alunos ([[divisao]])."""
    text = old or "# Gerado por ferramentas/sincronizar.py (OpenJam)\n"
    if not keep_sync:
        text = _strip_section(text, "sincronia")
    text = _strip_section(text, "dueto")
    text = _strip_section(text, "[divisao]")
    text = _strip_section(text, "[juncao]")
    text = _strip_section(text, "[timbre]")
    if replace_faixas:
        text = _strip_section(text, "[faixa]")
    if notas is not None:
        text = _strip_section(text, "[nota]")
    if letra:
        text = _set_top_key(text, "letra", _toml_str(letra))
    if score_name and not keep_sync:
        text = _set_top_key(text, "partitura", _toml_str(score_name))
    if faixas and not re.search(r"^\s*\[\[faixa\]\]", text, re.M):
        for fx in faixas:
            text += "\n[[faixa]]\n"
            for k in ("arquivo", "nome", "tipo"):
                text += f"{k} = {_toml_str(str(fx[k]))}\n"
            if fx.get("parte") is not None:
                text += f"parte = {int(fx['parte'])}\n"
            if fx.get("partes") is not None:   # todas as trilhas que esta faixa toca
                text += f"partes = {[int(p) for p in fx['partes']]}\n"
            if fx.get("volume", 1.0) != 1.0:
                text += f"volume = {fx['volume']:g}\n"
            if fx.get("atraso_ms"):
                text += f"atraso_ms = {fx['atraso_ms']:g}\n"
    if tm and score_name and not keep_sync:
        text += "\n[sincronia]\n"
        if transpor:
            text += f"transpor = {int(transpor)}   # semitons: a gravação está noutro tom\n"
        text += ("# tempo na partitura (s) → tempo nas faixas (s); entre os "
                 "pontos é linear\n" + format_points(tm.points))
    for j in juncoes or []:
        text += (f"\n[[juncao]]   # trilhas da partitura que viram uma só\ntrilhas = {[int(t) for t in j['trilhas']]}\n"
                 f"nome = {_toml_str(j['nome'])}\n"
                 f"prioridade = {int(j['prioridade'])}   # a que vale quando tocam juntas (0 = todas)\n")
    for i, tone in sorted((timbres or {}).items()):
        text += f"\n[[timbre]]\ntrilha = {int(i)}\ntimbre = {_toml_str(tone)}\n"
    for e in notas or []:
        text += (f"\n[[nota]]   # correção feita na ferramenta de sincronia\n"
                 f"trilha = {int(e['trilha'])}\ntempo = {e['tempo']:.4f}\n"
                 f"altura = {e['altura']:g}\n")
        if e.get("apagar"):
            text += "apagar = true\n"
        else:
            if e.get("mover"):
                text += f"mover = {e['mover']:.4f}\n"
            if e.get("duracao") is not None:
                text += f"duracao = {e['duracao']:.4f}\n"
    for d, head in [(dueto, "[dueto]\n# vocal dividido entre dois cantores (1, 2; 3 = os dois "
                            "juntos)")] + [(d, "[[divisao]]\n# faixa dividida entre alunos (1, 2, 4, "
                                               "8 = partes 1 a 4; somados = juntos)")
                                           for d in divisoes or []]:
        if not d:
            continue
        text += (f"\n{head}\n"
                 f"nome = {_toml_str(d.get('nome', 'Voz'))}\ntipo = {_toml_str(d.get('tipo', 'voz'))}\n"
                 f"trilhas = {[int(t) for t in d.get('trilhas') or []]}\n"
                 f"ligadas = {[int(t) for t in d.get('ligadas') or []]}\n")
        if d.get("volume", 1.0) != 1.0:
            text += f"volume = {d['volume']:g}\n"
        if d.get("atraso_ms"):
            text += f"atraso_ms = {d['atraso_ms']:g}\n"
        text += (f"origem = {_toml_str(d['origem'])}\n"
                 "arquivos = [" + ", ".join(_toml_str(a) for a in d["arquivos"]) + "]\n"
                 "trechos = [\n" + "".join(f"  [{a:.3f}, {b:.3f}, {int(w)}],\n"
                                           for a, b, w in d["trechos"]) + "]\n")
    return text


def stem_entries(stems: list[Stem], voices: list[Voice], links: Optional[dict] = None) -> list[dict]:
    """[[faixa]] para o manifesto: cada faixa com o seu tipo e as trilhas da partitura que ela
    toca (assim, ao tocar uma dessas trilhas, a faixa gravada abaixa)."""
    links = auto_links(voices, stems) if links is None else links
    out = []
    for st in stems:
        partes = [i + 1 for i, f in sorted(links.items()) if os.path.basename(st.path) in linked_files(f)]
        parte = partes[0] if partes else 0 if stem_category(st) not in ("bateria", "metronomo",
                                                                        "outro") else None
        if voices and st.kind != "metronomo":
            parte = parte or 0
        else:
            partes = None
        out.append({"partes": partes,
                    "arquivo": os.path.basename(st.path), "nome": st.name,
                    "tipo": st.kind, "parte": parte, "volume": st.gain,
                    "atraso_ms": round(st.offset * 1000)})
    return out


def read_manifest(folder: str) -> tuple[str, dict]:
    p = os.path.join(folder, "openjam.toml")
    if not os.path.exists(p):
        return "", {}
    text = open(p, encoding="utf-8").read()
    try:
        import tomllib
    except ImportError:   # Python < 3.11
        import tomli as tomllib
    try:
        return text, tomllib.loads(text)
    except Exception:
        return text, {}


def update_zip(path: str, files: dict, remove=()) -> None:
    """Põe/troca arquivos na raiz do zip, mantendo o resto (gravação atômica). Em
    `files`, o valor é o conteúdo (bytes) ou o caminho de um arquivo no disco.
    `remove`: nomes a tirar do zip."""
    tmp = path + ".tmp"
    names = {n.lower() for n in files} | {os.path.basename(n).lower() for n in remove}
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            if os.path.basename(info.filename).lower() in names:
                continue
            with zin.open(info) as src, zout.open(info, "w") as dst:
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
        for name, data in files.items():
            if isinstance(data, (bytes, bytearray)):
                zout.writestr(zipfile.ZipInfo(name, date_time=_now()), data,
                              compress_type=zipfile.ZIP_DEFLATED)
            else:   # áudio já comprimido (FLAC): guardado sem recomprimir
                zout.write(data, name, compress_type=zipfile.ZIP_STORED)
    os.replace(tmp, path)


def _now():
    import time
    return time.localtime()[:6]


def save_package(stems_path: str, score_src: Optional[str], tm: Optional[TimeMap],
                 faixas: Optional[list[dict]] = None, *, replace_faixas: bool = False,
                 dueto: Optional[dict] = None, extra: Optional[dict] = None,
                 remove=(), keep_sync: bool = False, notas: Optional[list] = None,
                 letra_text: Optional[str] = None, divisoes: Optional[list] = None, transpor: int = 0,
                 juncoes: Optional[list] = None, timbres: Optional[dict] = None) -> str:
    """Grava a partitura, a sincronia e o dueto junto das faixas (dentro do zip ou na
    pasta). `extra`: arquivos novos {nome: caminho} (as faixas de cada cantor); `remove`:
    nomes a apagar do pacote. `letra_text`: o .lrc final; num zip vai para dentro dele
    (letra.lrc), para a música inteira ser um arquivo só. Devolve o nome da partitura."""
    folder = stems_path
    if stems_path.lower().endswith(".zip"):
        from .importers.stems import extract_zip
        folder = extract_zip(stems_path)
    old, _ = read_manifest(folder)
    score_name = os.path.basename(score_src) if score_src else None
    is_zip = not os.path.isdir(stems_path)
    text = build_manifest(old, score_name, tm, faixas, replace_faixas, dueto, keep_sync,
                          notas, "letra.lrc" if (letra_text and is_zip) else None, divisoes,
                          transpor, juncoes, timbres)
    extra = extra or {}
    if os.path.isdir(stems_path):
        if score_src and not keep_sync and \
                os.path.abspath(os.path.dirname(score_src)) != os.path.abspath(stems_path):
            shutil.copy2(score_src, os.path.join(stems_path, score_name))
        for name, src in extra.items():
            shutil.copyfile(src, os.path.join(stems_path, name))
        for name in remove:
            fp = os.path.join(stems_path, os.path.basename(name))
            if os.path.exists(fp) and os.path.basename(name) not in extra:
                os.remove(fp)
        tmp = os.path.join(stems_path, "openjam.toml.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, os.path.join(stems_path, "openjam.toml"))
    else:
        files: dict = {"openjam.toml": text.encode("utf-8")}
        if score_src and not keep_sync:
            files[score_name] = open(score_src, "rb").read()
        files.update(extra)
        remove = [r for r in remove if r not in extra]
        if letra_text:
            files["letra.lrc"] = letra_text.encode("utf-8")
            with zipfile.ZipFile(stems_path) as z:   # outra letra no zip atrapalharia
                remove += [n for n in z.namelist() if n.lower().endswith(".lrc")
                           and os.path.basename(n).lower() != "letra.lrc"]
        update_zip(stems_path, files, remove)
    return score_name or ""


# -------------------------------------------------------------------- dueto
MAX_PARTS = 4
SINGER_NAMES = {k: f"Cantor {k}" for k in range(1, MAX_PARTS + 1)}
PART_NAMES = {k: f"Parte {k}" for k in range(1, MAX_PARTS + 1)}


def is_split(split: Optional[dict]) -> bool:
    """Alguém fica de fora em algum trecho? (Tudo "juntos" não divide nada.)"""
    full = (1 << split["n"]) - 1 if split else 0
    return any(0 < int(w) & full < full for _a, _b, w in split["segs"]) if split else False


def paint_segments(segs: list, a: float, b: float, who: int) -> list:
    """Pinta [a, b] com `who` por cima dos trechos que já existem: a soma das partes que tocam
    ali (parte 1 = 1, parte 2 = 2, parte 3 = 4, parte 4 = 8; em dois, 3 = juntos) ou 0 = apaga.
    Trechos vizinhos iguais se juntam."""
    a, b = min(a, b), max(a, b)
    out = []
    for x, y, w in segs:
        if y <= a or x >= b:
            out.append([x, y, w])
            continue
        if x < a:
            out.append([x, a, w])
        if y > b:
            out.append([b, y, w])
    if who and b - a > 0.01:
        out.append([a, b, who])
    out.sort()
    merged: list = []
    for x, y, w in out:
        if merged and merged[-1][2] == w and x - merged[-1][1] < 0.02:
            merged[-1][1] = max(merged[-1][1], y)
        else:
            merged.append([x, y, w])
    return merged


def split_stem(src: str, segs: list, dest_dir: str, base: str, n: int = 2, names=None,
               offset: float = 0.0, fade: float = 0.015) -> list[str]:
    """Grava `n` faixas a partir de uma: cada parte só nos seus trechos (e nos "juntos"); o que
    não foi marcado vai para todas. `segs` no tempo da gravação (`offset` = atraso da faixa).
    Bordas com fade curto. Devolve os caminhos (.flac)."""
    import soundfile as sf
    from .importers.stems import read_audio_any
    x, sr = read_audio_any(src)
    names = names or SINGER_NAMES
    t = np.arange(len(x)) / sr + offset
    owner = np.full(len(x), (1 << n) - 1, np.int8)      # não marcado = todos
    for a, b, w in segs:
        owner[(t >= a) & (t < b)] = int(w)
    k = max(1, int(fade * sr))
    ker = np.ones(k) / k
    out = []
    for who in range(1, n + 1):
        m = ((owner & (1 << (who - 1))) > 0).astype(np.float32)
        m = np.convolve(m, ker, "same").astype(np.float32)   # sem estalos nas bordas
        p = os.path.join(dest_dir, f"{base} - {names[who]}.flac")
        sf.write(p, x * m[:, None], sr, format="FLAC")
        out.append(p)
    return out


# ------------------------------------------------------------------ limpar som
def move_audio(src: np.ndarray, dst: Optional[np.ndarray], sr: int, a: float, b: float, src_at: float = 0.0,
               dst_at: float = 0.0, gain: float = 1.0, fade: float = 0.015) -> tuple:
    """Tira o trecho [a, b] (tempo da gravação) de `src` e, se houver `dst`, soma lá (`gain` acerta a
    diferença de volume entre as faixas). `src`, `dst`: (n, canais). Devolve cópias (src, dst)."""
    src = src.copy()
    i = max(0, int(round((a - src_at) * sr)))
    j = min(len(src), int(round((b - src_at) * sr)))
    if j <= i:
        return src, dst
    k = min(int(fade * sr), (j - i) // 2)
    w = np.ones(j - i, np.float32)
    if k:                                                    # bordas suaves, sem estalos
        w[:k] = np.linspace(0, 1, k, endpoint=False)
        w[-k:] = w[:k][::-1]
    piece = src[i:j] * w[:, None]
    src[i:j] -= piece
    if dst is None:
        return src, None
    at = i + int(round((src_at - dst_at) * sr))              # o mesmo instante, na outra faixa
    if at < 0:
        piece, at = piece[-at:], 0
    out = np.zeros((max(len(dst), at + len(piece)), dst.shape[1]), np.float32)
    out[:len(dst)] = dst
    ch = piece if piece.shape[1] == dst.shape[1] else np.repeat(piece.mean(1, keepdims=True), dst.shape[1], 1)
    out[at:at + len(ch)] += ch * gain
    return src, out


def _write_stem(path: str, x: np.ndarray, sr: int) -> None:
    """Grava uma faixa no mesmo formato em que ela estava (pelo nome)."""
    import soundfile as sf
    ext = os.path.splitext(path)[1].lower()
    if ext in (".ogg", ".oga"):
        from .afinacao import write_ogg
        write_ogg(path, x, sr)
    elif ext == ".opus":
        sf.write(path, x, sr, format="OGG", subtype="OPUS")
    else:
        sf.write(path, x, sr)


# ------------------------------------------------------------------ projeto
def classify(path: str) -> str:
    """O que é um arquivo arrastado: "faixas", "partitura", "letra" ou ""."""
    p = path.lower()
    if os.path.isdir(path) or p.endswith(STEM_EXTS):
        return "faixas"
    if p.endswith(SCORE_EXTS):
        return "partitura"
    if p.endswith(LYRIC_EXTS):
        return "letra"
    if p.endswith(AUDIO_IN):
        return "gravação"                      # a música inteira, ainda por separar
    return ""


class Projeto:
    """Estado da ferramenta: faixas, partitura, letra, mapas e ajustes manuais.

    O mapa final = automático + correções. As correções são "alfinetes" (tempo na
    partitura, quanto somar): entre dois alfinetes a correção varia em linha reta e,
    fora deles, fica constante — um alfinete só desloca tudo."""

    def __init__(self):
        self.stems_path: Optional[str] = None
        self.folder: Optional[str] = None     # pasta das faixas (zip: extraída no cache)
        self.stems: list[Stem] = []
        self.audio: dict[str, np.ndarray] = {}
        self.beats: list = []
        self.grid = ""
        self.title = ""
        self.meta = ("", "")                   # título e artista
        self._tuning: Optional[float] = None
        self.score_path: Optional[str] = None  # o que o usuário escolheu (.gp5, .mscz…)
        self.score_src: Optional[str] = None   # o que vai para o pacote (.mscz → .mxl)
        self.score: Optional[Song] = None
        self.result: Optional[SyncResult] = None
        self.auto: Optional[TimeMap] = None
        self.pins: list[list[float]] = []      # [tempo na partitura, correção em s]
        self.lyrics_src: Optional[str] = None  # arquivo de letra novo (None = o do pacote)
        self.lyrics_text = ""
        self.lyrics_raw: list = []             # linhas SEM o [offset:]
        self.lyric_offset_ms = 0               # [offset:] (positivo = letra mais cedo)
        self.line_shift: list[float] = []      # correção de cada linha (s; + = mais tarde)
        self.line_dur: list = []               # duração escolhida de cada linha (None = a do .lrc)
        self.lyrics_cut = False                # linhas foram tiradas: o .lrc é reescrito
        self.lyrics_removed = False            # a letra toda foi tirada
        # trechos limpos: [faixa de onde sai, faixa para onde vai (None = some), início, fim]
        self.cleans: list = []
        self.audio_orig: dict[str, np.ndarray] = {}
        # faixas divididas entre alunos: {arquivo: {"n": partes, "segs": [[início, fim, quem]]}},
        # no tempo da gravação (`quem`: ver paint_segments)
        self.splits: dict[str, dict] = {}
        self.splits_saved: dict[str, dict] = {}
        self.split_files: dict[str, list[str]] = {}   # partes já gravadas no pacote
        # que faixa toca cada trilha da partitura: {trilha: arquivo ou None}
        self.links: dict[int, Optional[str]] = {}
        self.links_saved: Optional[dict] = None
        self.links_manual = False              # o professor ligou à mão: vale na sincronia
        self.merges: list[dict] = []           # trilhas juntadas: {"ids": [1, 2], "prefer": 2 ou None}
        self.tones: dict[int, str] = {}        # timbre marcado à mão, por trilha
        self.transpose = 0                     # semitons entre a partitura e a gravação
        self.score_orig: Optional[Song] = None # partitura como está no arquivo
        self.note_edits: dict = {}             # (trilha, início, altura) → correção
        self.lyric_saved_ms = 0
        self.lyric_align = None
        self.dirty = False
        self.history: list = []

    # ---------------------------------------------------------------- carga
    def load_stems(self, path: str, progress=lambda m: None) -> None:
        from .importers.stems import _beats_cached, extract_zip
        from .lyrics import _packaged_lrc, _read_text, song_lrc_path, NO_LYRICS_TAG
        path = os.path.abspath(path)
        progress(tt("Abrindo as faixas…"))
        folder = extract_zip(path) if path.lower().endswith(".zip") else path
        _, man = read_manifest(folder)
        # só as faixas: sem partitura (que pode estar no pacote) nem análise de voz
        song = _stems_only(path)
        self.stems_path, self.folder = path, folder
        self.stems = song.stems
        # faixas já divididas antes: volta a trabalhar com a faixa original de cada uma
        from .importers.stems import _audio_duration, divisions
        self.splits, self.split_files = {}, {}
        links_file: dict[int, str] = {}
        for d in divisions(man):
            orig = os.path.join(folder, d["origem"])
            if not d["origem"] or not os.path.exists(orig):
                continue
            files = d["arquivos"]
            at = next((i for i, st in enumerate(self.stems) if os.path.basename(st.path) in files), 0)
            self.stems = [st for st in self.stems if os.path.basename(st.path) not in files]
            if not any(os.path.basename(st.path) == d["origem"] for st in self.stems):
                self.stems.insert(min(at, len(self.stems)), Stem(
                    orig, d["nome"] or "Voz", d["tipo"], None, d["volume"], d["atraso_ms"] / 1000,
                    _audio_duration(orig)))
            self.splits[d["origem"]] = {"n": len(files), "segs": [list(t) for t in d["trechos"]]}
            self.split_files[d["origem"]] = files
            links_file.update({t - 1: d["origem"] for t in d["ligadas"]})
        self.splits_saved = copy.deepcopy(self.splits)
        manual = bool(links_file)
        for st in self.stems:                  # as ligações que estavam gravadas
            ps = getattr(st, "_partes", None)
            manual = manual or ps is not None
            for p in ps if ps is not None else [getattr(st, "_parte", None)]:
                if isinstance(p, int) and not isinstance(p, bool) and p > 0:
                    f, had = os.path.basename(st.path), linked_files(links_file.get(p - 1))
                    links_file[p - 1] = f if not had else had if f in had else had + (f,)
        self.title = song.title + (f" — {song.artist}" if song.artist else "")
        self.meta, self._tuning = (song.title, song.artist), None
        self.audio = {}
        for i, st in enumerate(self.stems):
            progress(tt("Lendo {0} ({1}/{2})…", st.name, i + 1, len(self.stems)))
            self.audio[st.path] = load_mono(st.path)
        self.audio_orig, self.cleans = dict(self.audio), []
        progress(tt("Lendo o pulso da gravação…"))
        self.beats = _beats_cached(self.stems)
        kinds = [stem_category(st) for st in self.stems]
        self.grid = ("metrônomo" if "metronomo" in kinds else
                     "bateria" if "bateria" in kinds else "acompanhamento")
        self.result = None
        self.auto = None
        self.pins = []
        # o que já estava salvo no pacote
        sc = man.get("partitura")
        pts = (man.get("sincronia") or {}).get("pontos")
        if sc and os.path.exists(os.path.join(folder, sc)) and self.score is None:
            try:
                self.load_score(os.path.join(folder, sc), progress, man.get("nota"))
                if pts:
                    self.auto = TimeMap(pts)
                    self.result = None
                for i in self.links if manual else links_file:   # sem `partes`: completa o palpite
                    if i in self.links:
                        self.links[i] = links_file.get(i)
                n = len(self.score.voices)
                self.transpose = int((man.get("sincronia") or {}).get("transpor", 0))
                self.merges = [{"ids": [t - 1 for t in j["trilhas"]],
                                "prefer": j["prioridade"] - 1 if j.get("prioridade") else None}
                               for j in man.get("juncao") or [] if all(0 < t <= n for t in j.get("trilhas", []))]
                self.tones = {t["trilha"] - 1: t.get("timbre", "") for t in man.get("timbre") or []
                              if 0 < t.get("trilha", 0) <= n}
                self._rebuild_score()
                self.links_manual = manual
                self.links_saved = dict(self.links)
            except Exception as e:
                progress(tt("Não consegui abrir a partitura do pacote: {0}", e))
        elif self.score is not None:
            self.relink()
        if self.lyrics_src is None:
            own = song_lrc_path(path)
            text = None
            if os.path.exists(own):
                text = _read_text(own)
                if NO_LYRICS_TAG in text:
                    text = None
            else:
                pk = _packaged_lrc(path)
                text = pk[1] if pk else None
            if text:
                self._set_lyrics_text(text)
                self.lyric_saved_ms = self.lyric_offset_ms
        self.dirty = False

    def load_score(self, path: str, progress=lambda m: None, edits=None) -> None:
        progress(tt("Lendo a partitura…"))
        song, src = load_score(path)
        for vi, v in enumerate(song.voices):      # identidade de cada nota no arquivo
            for n in v.notes:
                n._orig = (vi + 1, round(n.start, 4), n.midi)   # type: ignore[attr-defined]
        self.score_orig = song
        self.note_edits, self.merges, self.tones, self.transpose = {}, [], {}, 0
        for e in edits or []:
            key = (int(e["trilha"]), round(float(e["tempo"]), 4), float(e["altura"]))
            self.note_edits[key] = {k: e[k] for k in ("apagar", "mover", "duracao") if k in e}
        self._rebuild_score()
        self.score_path, self.score_src = os.path.abspath(path), src
        self.auto, self.result, self.pins = None, None, []
        self.relink()
        self.dirty = True

    # ------------------------------------------------- trilha × faixa
    def relink(self) -> None:
        """Volta ao palpite: cada trilha com a faixa do mesmo instrumento."""
        self.links = auto_links(self.score.voices, self.stems) if self.score else {}
        self.links_manual, self.links_saved = False, None

    def stem_of(self, voice: int) -> Optional[int]:
        """Índice da faixa ligada a uma trilha."""
        return next(iter(self.stems_of(voice)), None)

    def stems_of(self, voice: int, group: bool = False) -> list[int]:
        """As faixas ligadas a uma trilha (`group`: e às que foram juntadas a ela)."""
        fs = [f for i in (self.group_of(voice) if group else [voice]) for f in linked_files(self.links.get(i))]
        names = [os.path.basename(st.path) for st in self.stems]
        return list(dict.fromkeys(names.index(f) for f in fs if f in names))

    def voices_of(self, stem: int) -> list[int]:
        f = os.path.basename(self.stems[stem].path)
        return [i for i, x in sorted(self.links.items()) if f in linked_files(x)]

    def link(self, voice: int, stem: Optional[int], also: bool = False) -> None:
        """"Esta trilha é aquela faixa" (None = nenhuma). `also`: liga (ou desliga) mais uma faixa,
        quando a gravação separou o mesmo instrumento em duas, como a limpa e a distorcida."""
        self._remember()
        f = None if stem is None else os.path.basename(self.stems[stem].path)
        if also and f:
            had = linked_files(self.links.get(voice))
            fs = tuple(x for x in had if x != f) if f in had else had + (f,)
            f = None if not fs else fs[0] if len(fs) == 1 else fs
        self.links[voice] = f
        self.links_manual = True
        if stem is not None and voice_category(self.score.voices[voice]) == "voz" and \
                self.stems[stem].kind == "acompanhamento":
            self.stems[stem].kind = "voz"      # a letra também passa a ouvir esta faixa
        self.dirty = True

    # ---------------------------------------------------- correções de notas
    def edits_list(self) -> list:
        return [dict(trilha=k[0], tempo=k[1], altura=k[2], **v)
                for k, v in sorted(self.note_edits.items())]

    def _rebuild_score(self) -> None:
        """A partitura mostrada = a do arquivo + as correções (o arquivo não muda)."""
        song = copy.deepcopy(self.score_orig)
        apply_note_edits(song, self.edits_list())
        for i, tone in self.tones.items():
            for n in song.voices[i].notes:
                n.tone = tone
        self.score = song
        self._shown: dict = {}

    # ------------------------------------------------- trilhas juntadas e timbre
    def group_of(self, voice: int) -> list[int]:
        """As trilhas do arquivo que formam a trilha mostrada (só ela, se não foi juntada)."""
        return next((m["ids"] for m in self.merges if voice in m["ids"]), [voice])

    def shown(self, voice: int) -> Voice:
        """A trilha como o aluno vai ver: já juntada com as outras do grupo."""
        ids = self.group_of(voice)
        if len(ids) == 1:
            return self.score.voices[voice]
        if ids[0] not in self._shown:
            m = next(m for m in self.merges if m["ids"] == ids)
            self._shown[ids[0]] = merge_voices([self.score.voices[i] for i in ids],
                                               ids.index(m["prefer"]) if m["prefer"] in ids else None)
        return self._shown[ids[0]]

    def join(self, ids: list[int], prefer: Optional[int]) -> None:
        """Junta trilhas numa só. `prefer`: a que vale quando tocam ao mesmo tempo (None = todas)."""
        self._remember()
        ids = sorted({k for i in ids for k in self.group_of(i)})
        self.merges = [m for m in self.merges if not set(m["ids"]) & set(ids)] + [{"ids": ids, "prefer": prefer}]
        self._shown = {}
        self.dirty = True

    def separate(self, voice: int) -> None:
        self._remember()
        self.merges = [m for m in self.merges if voice not in m["ids"]]
        self._shown = {}
        self.dirty = True

    def tone_label(self, voice: int) -> str:
        """Os timbres de uma trilha: "limpo", "distorcao", "limpo+distorcao" ou ""."""
        return "+".join(t for t in TONES if any(n.tone == t for n in self.score.voices[voice].notes))

    def set_tone(self, voice: int, tone: str) -> None:
        self._remember()
        self.tones[voice] = tone
        self._rebuild_score()
        self.dirty = True

    # ------------------------------------------------------------ trechos cortados
    def cuts(self) -> list[tuple[float, float]]:
        return self.timemap.skips if self.auto is not None else []

    def shift_cut(self, k: int, bars: int) -> bool:
        """Muda o corte `k` de lugar, `bars` compassos para a frente ou para trás."""
        cut = self.cuts()[k]
        ds = np.array([t for t, d in self.score.beats if d])
        if len(ds) < 2:
            return False
        i = int(np.argmin(np.abs(ds - cut[0]))) + bars
        if not 0 <= i < len(ds):
            return False
        m = move_cut(self.timemap, cut, float(ds[i] - cut[0]))
        if len(m.skips) != len(self.cuts()):
            return False
        self._remember()
        self.auto, self.pins = m, []
        self.dirty = True
        return True

    def edit_note(self, note, *, delete: bool = False, start: Optional[float] = None,
                  end: Optional[float] = None, remember: bool = True) -> None:
        """Corrige uma nota da partitura (tempos da PARTITURA): apaga, muda o início
        (`start`, mantendo a duração) e/ou o fim (`end`)."""
        key = getattr(note, "_orig", None)
        if key is None or self.score_orig is None:
            return
        if remember:
            self._remember()
        e = dict(self.note_edits.get(key, {}))
        if delete:
            e = {"apagar": True}
        else:
            t0 = key[1]
            cur_start = t0 + e.get("mover", 0.0)
            cur_dur = e.get("duracao")
            if cur_dur is None:
                orig = next((n for n in self.score_orig.voices[key[0] - 1].notes
                             if getattr(n, "_orig", None) == key), None)
                cur_dur = (orig.end - orig.start) if orig else 0.25
            if start is not None:
                cur_start = start
            if end is not None:
                cur_dur = max(0.02, end - cur_start)
            e = {"mover": round(cur_start - t0, 4)}
            if end is not None or "duracao" in self.note_edits.get(key, {}):
                e["duracao"] = round(cur_dur, 4)
            if abs(e["mover"]) < 1e-4:
                del e["mover"]
        if e:
            self.note_edits[key] = e
        else:
            self.note_edits.pop(key, None)
        self._rebuild_score()
        self.dirty = True

    def load_lyrics(self, path: str) -> None:
        from .lyrics import convert_to_lrc
        self._set_lyrics_text(convert_to_lrc(path))
        self.lyrics_src = os.path.abspath(path)
        self.lyric_align = None
        self.dirty = True

    def _set_lyrics_text(self, text: str) -> None:
        from .lyrics import _OFFSET_RE, _offset_of, parse_lrc
        _, meta = parse_lrc(text)
        self.lyric_offset_ms = _offset_of(meta)
        self.lyrics_text = _OFFSET_RE.sub("", text).lstrip("\n")
        self.lyrics_raw, _ = parse_lrc(self.lyrics_text)
        self.line_shift = [0.0] * len(self.lyrics_raw)
        self.line_dur = [None] * len(self.lyrics_raw)
        self.lyrics_cut = self.lyrics_removed = False

    def set_line_text(self, i: int, text: str) -> None:
        """Muda o que está escrito numa linha. Com o mesmo número de palavras, cada uma fica no seu
        tempo; senão elas se espalham pela duração da linha, conforme o tamanho."""
        from .lyrics import LyricLine, LyricWord
        tokens = text.split()
        if not tokens or not 0 <= i < len(self.lyrics_raw):
            return
        ln = self.lyrics_raw[i]
        words = []
        if ln.words:
            parts = [t + " " for t in tokens[:-1]] + [tokens[-1]]
            if len(parts) == len(ln.words):
                words = [LyricWord(w.start, p) for w, p in zip(ln.words, parts)]
            else:
                t0, t1, total, done = ln.words[0].start, ln.end, sum(map(len, parts)), 0
                for p in parts:
                    words.append(LyricWord(t0 + (t1 - t0) * done / total, p))
                    done += len(p)
        self._remember()
        self.lyrics_raw = list(self.lyrics_raw)
        self.lyrics_raw[i] = LyricLine(ln.start, ln.end, " ".join(tokens), words, ln.singer)
        self.lyrics_cut = self.dirty = True

    def remove_lyrics(self) -> None:
        self._remember()
        self.lyrics_raw, self.line_shift, self.line_dur = [], [], []
        self.lyrics_removed = self.dirty = True

    # ---------------------------------------------------------- limpar som
    def clean(self, src: int, dst: Optional[int], a: float, b: float) -> None:
        """O som do trecho [a, b] sai da faixa `src` e vai para a `dst` (None = silêncio). Os arquivos
        só mudam ao gravar."""
        a, b = sorted((max(0.0, a), max(0.0, b)))
        if b - a < 0.02 or src == dst:
            return
        self._remember()
        name = lambda i: None if i is None else os.path.basename(self.stems[i].path)
        self.cleans = self.cleans + [[name(src), name(dst), round(a, 3), round(b, 3)]]
        self._apply_cleans()
        self.dirty = True

    def _clean_one(self, audio: dict, sr_of: dict, src, dst, a, b) -> None:
        by = {os.path.basename(st.path): st for st in self.stems}
        s, d = by.get(src), by.get(dst)
        if s is None or (dst is not None and d is None):
            return
        x, y = audio[s.path], audio[d.path] if d else None
        sr = sr_of[s.path]
        if d and sr_of[d.path] != sr:
            raise ValueError(tt("As duas faixas têm taxas de amostragem diferentes."))
        x, y = move_audio(x, y, sr, a, b, s.offset, d.offset if d else 0.0, s.gain / max(d.gain, 1e-6) if d else 1.0)
        audio[s.path] = x
        if d:
            audio[d.path] = y

    def _apply_cleans(self) -> None:
        """O que se ouve e se vê: o original com as limpezas."""
        audio = {p: x[:, None] for p, x in self.audio_orig.items()}
        for c in self.cleans:
            self._clean_one(audio, dict.fromkeys(audio, SR), *c)
        self.audio = {p: x[:, 0] for p, x in audio.items()}

    def originals_dir(self) -> str:
        """Onde ficam guardados os arquivos como eram antes da limpeza."""
        from .store import data_dir
        p = os.path.abspath(self.stems_path)
        name = re.sub(r"[^\w.() -]+", "_", os.path.splitext(os.path.basename(p))[0])[:60]
        return os.path.join(data_dir(), "originais", f"{name}-{hashlib.sha1(p.encode()).hexdigest()[:6]}")

    def _write_cleaned(self, tmpd: str, progress) -> dict:
        """Aplica as limpezas em qualidade total: {nome: arquivo novo}. Os originais vão para
        originals_dir() (só a primeira versão de cada um é guardada)."""
        from .importers.stems import read_audio_any
        touched = {n for c in self.cleans for n in c[:2] if n}
        stems = [st for st in self.stems if os.path.basename(st.path) in touched]
        audio, sr_of = {}, {}
        for st in stems:
            progress(tt("Limpando {0}…", tt(st.name)))
            audio[st.path], sr_of[st.path] = read_audio_any(st.path)
        for c in self.cleans:
            self._clean_one(audio, sr_of, *c)
        keep = self.originals_dir()
        os.makedirs(keep, exist_ok=True)
        out = {}
        for st in stems:
            name = os.path.basename(st.path)
            if not os.path.exists(os.path.join(keep, name)):
                shutil.copy2(st.path, os.path.join(keep, name))
            out[name] = os.path.join(tmpd, name)
            _write_stem(out[name], np.clip(audio[st.path], -1, 1), sr_of[st.path])
        return out

    def crushed_lines(self) -> list[int]:
        """Linhas espremidas umas sobre as outras (mais rápido do que se canta): sobras de um
        trecho que a gravação não tem. A 1ª de cada grupo está no lugar e fica."""
        raw = self.lyrics_raw
        fast = [i + 1 < len(raw) and raw[i + 1].start - raw[i].start < min(1.2, 0.2 * len(raw[i].text.split()))
                for i in range(len(raw))]
        out = [i for i in range(1, len(raw)) if fast[i - 1] and (fast[i] or i + 1 == len(raw))]
        # uma ou duas linhas "normais" no meio de um monte espremido também são sobra
        full = {j for a, b in zip(out, out[1:]) if b - a <= 3 for j in range(a, b + 1)} | set(out)
        return sorted(full) if len(out) >= 2 else []

    def drop_lines(self, idx: list[int]) -> None:
        self._remember()
        keep = [i for i in range(len(self.lyrics_raw)) if i not in set(idx)]
        for k in ("lyrics_raw", "line_shift", "line_dur"):
            setattr(self, k, [getattr(self, k)[i] for i in keep])
        self.lyrics_cut = self.dirty = True

    def add(self, path: str, progress=lambda m: None) -> str:
        kind = classify(path)
        if kind == "faixas":
            self.load_stems(path, progress)
        elif kind == "partitura":
            self.load_score(path, progress)
        elif kind == "letra":
            self.load_lyrics(path)
        else:
            raise ValueError(tt("não sei o que fazer com {0} — arraste o zip ou a pasta das "
                                 "faixas, a partitura (.gp5, .mid, .musicxml, .mscz…) ou a "
                                 "letra (.lrc)", os.path.basename(path)))
        return kind

    # ------------------------------------------------------------- sincronia
    def sync_score(self, progress=lambda m: None) -> SyncResult:
        if not (self.score and self.stems):
            raise ValueError(tt("faltam as faixas ou a partitura"))
        if self.auto is not None:
            self._remember()
        r = align_score(self.score, self.stems, self.audio, self.beats, self.grid, progress,
                        self.links if self.links_manual else None,
                        lyric_anchors(self.score, self.lyric_lines()) if self.lyrics_raw else None)
        self.result, self.auto, self.pins = r, r.timemap, []
        self.transpose = r.transpose
        self.dirty = True
        return r

    def manual_map(self) -> None:
        """Sem encaixe automático: a partitura começa no zero da gravação, e o professor a
        arrasta até o lugar."""
        self.result, self.auto, self.pins = None, TimeMap([(0.0, 0.0), (1.0, 1.0)]), []
        self.dirty = True

    def sync_lyrics(self, progress=lambda m: None):
        if not (self.lyrics_raw and self.stems):
            return None
        progress(tt("Ouvindo a voz para encaixar a letra…"))
        self.line_shift = [0.0] * len(self.lyrics_raw)   # o automático recomeça do arquivo
        self.line_dur = [None] * len(self.lyrics_raw)
        a = align_lyrics(self.lyric_lines(), self.stems)
        self.lyric_align = a
        if a is not None:
            self.lyric_offset_ms += a.offset_delta_ms
            self.dirty = True
        return a

    def lyric_lines(self) -> list:
        """As linhas como vão aparecer: [offset:], correções de posição e de duração.
        Com a duração mudada, as palavras se espalham na mesma proporção; nenhuma linha
        passa do começo da seguinte."""
        from .lyrics import LyricLine, LyricWord
        d = self.lyric_offset_ms / 1000.0
        n = len(self.lyrics_raw)
        sh = self.line_shift if len(self.line_shift) == n else [0.0] * n
        du = self.line_dur if len(self.line_dur) == n else [None] * n
        starts = [ln.start + k - d for ln, k in zip(self.lyrics_raw, sh)]
        out = []
        for i, (ln, s0) in enumerate(zip(self.lyrics_raw, starts)):
            orig = max(1e-3, ln.end - ln.start)
            dur = du[i] if du[i] is not None else orig
            end = s0 + dur
            if i + 1 < n:
                end = min(end, starts[i + 1])
            f = (end - s0) / orig
            out.append(LyricLine(s0, max(end, s0 + 0.05), ln.text,
                                 [LyricWord(s0 + (w.start - ln.start) * f, w.text)
                                  for w in ln.words]))
        return out

    def set_line_end(self, idx: int, end: float) -> float:
        """Faz a linha `idx` terminar em `end` (tempo mostrado); as outras não mexem. A
        linha dura pelo menos 0,15 s e não passa do começo da seguinte. Devolve o fim."""
        lines = self.lyric_lines()
        if not (0 <= idx < len(lines)):
            return 0.0
        lo = lines[idx].start + 0.15
        hi = lines[idx + 1].start if idx + 1 < len(lines) else lines[idx].start + 60
        end = float(min(max(end, lo), hi))
        if len(self.line_dur) != len(self.lyrics_raw):
            self.line_dur = [None] * len(self.lyrics_raw)
        self.line_dur[idx] = end - lines[idx].start
        self.dirty = True
        return end

    def shift_lines_from(self, idx: int, dt: float, base: Optional[list] = None) -> float:
        """Move a linha `idx` e todas as SEGUINTES `dt` segundos (+ = mais tarde); as
        anteriores ficam onde estão. Não deixa a linha passar para antes da anterior (nem a
        1ª para antes do zero). `base`: correções de antes do gesto (ao arrastar). Devolve o
        dt aplicado."""
        base = list(self.line_shift if base is None else base)
        lines = self.lyrics_raw
        if not (0 <= idx < len(lines)):
            return 0.0
        start = lambda i: lines[i].start + base[i]
        if idx > 0:
            dt = max(dt, start(idx - 1) - start(idx) + 0.05)
        else:
            dt = max(dt, -start(0) + self.lyric_offset_ms / 1000.0)
        self.line_shift = [b + (dt if i >= idx else 0.0) for i, b in enumerate(base)]
        self.dirty = True
        return dt

    def _baked_lyrics(self) -> str:
        """O texto do .lrc com as correções já nos tempos (sem o [offset:]). Sem correção,
        o texto original. Com correção, as linhas são reescritas exatamente como aparecem:
        início, tempo de cada palavra e a marca de fim (`<mm:ss.xx>` no final, que o
        OpenJam lê) — assim o que se vê na ferramenta é o que fica gravado."""
        from .lyrics import _LINE_TS
        moved = any(abs(k) > 1e-6 for k in self.line_shift)
        sized = any(x is not None for x in self.line_dur)
        if not (moved or sized or self.lyrics_cut):
            return self.lyrics_text
        d = self.lyric_offset_ms / 1000.0

        def ts(t: float) -> str:
            m, sec = divmod(round(max(0.0, t + d) * 100) / 100, 60)
            return f"{int(m):02d}:{sec:05.2f}"
        out = [ln for ln in self.lyrics_text.splitlines()
               if ln.strip() and not _LINE_TS.search(ln)]          # [ti:], [ar:], …
        for ln in self.lyric_lines():
            if ln.words:
                body = "".join(f"<{ts(w.start)}>{w.text}" for w in ln.words)
            else:
                body = f"<{ts(ln.start)}>{ln.text} "
            # sem espaço antes da marca de fim: ele contaria como letra e a "pintura" da
            # linha terminaria antes da hora
            out.append(f"[{ts(ln.start)}]{body.rstrip()}<{ts(ln.end)}>")
        return "\n".join(out) + "\n"

    # ------------------------------------------------------- afinação e tom
    def tuning(self) -> float:
        """Quanto a gravação foge do Lá 440, em semitons (−0,4 ≈ 430 Hz)."""
        if self._tuning is None:
            xs = [self.audio[st.path] for st in self.stems if stem_category(st) not in ("bateria", "metronomo")
                  and st.path in self.audio]
            n = max(map(len, xs), default=0)
            mix = np.zeros(n, np.float32)
            for x in xs:
                mix[:len(x)] += x
            self._tuning = tuning_of(mix)
        return self._tuning

    def bpm(self) -> float:
        if self.auto is not None and self.score and self.score.bpm and len(self.score.beats) > 16:
            s = np.array([b[0] for b in self.score.beats if self.timemap.has_place(b[0])])
            d = (self.timemap(s[8:]) - self.timemap(s[:-8])) / (s[8:] - s[:-8])
            return float(self.score.bpm / np.median(d))      # o da partitura, na velocidade da gravação
        ts = np.array([b[0] for b in self.beats])
        n = min(8, len(ts) - 1)
        return float(60 * n / np.median(ts[n:] - ts[:-n])) if n > 1 else 0.0

    def retune(self, steps: int, keep_tempo: bool, progress=lambda m: None) -> str:
        """Leva a gravação para o Lá 440, `steps` semitons acima (ou abaixo) do tom mais próximo, numa
        CÓPIA ao lado do original; o que já foi ajustado (encaixe, letra, divisões) vai junto.
        `keep_tempo`: só o tom muda; senão o andamento muda com ele, como numa fita. Devolve o zip."""
        from . import afinacao as A
        from .importers.stems import extract_zip, read_audio_any
        from .separacao import free_name
        if self.cleans:                       # a cópia afinada parte dos arquivos já limpos
            self.save(progress)
        semis = steps - self.tuning()
        k = 1.0 if keep_tempo else A.speed_of(semis)
        tmp = tempfile.mkdtemp(prefix="openjam-afinar-")
        try:
            names, used = {}, set()
            for i, st in enumerate(self.stems):
                progress(tt("Afinando {0} ({1}/{2})…", tt(st.name), i + 1, len(self.stems)))
                x, sr = read_audio_any(st.path)
                if not keep_tempo:
                    x = A.varispeed(x, k)
                elif stem_category(st) not in ("bateria", "metronomo"):      # tambor não tem tom: fica como é
                    x = A.pitch_shift(x, sr, semis)
                old = os.path.basename(st.path)
                new, j = os.path.splitext(old)[0] + ".ogg", 2
                while new.lower() in used:
                    new, j = f"{os.path.splitext(old)[0]} {j}.ogg", j + 1
                used.add(new.lower())
                peak = float(np.abs(x).max()) if len(x) else 0.0
                A.write_ogg(os.path.join(tmp, new), x / peak * 0.99 if peak > 1 else x, sr)
                names[old] = (new, max(1.0, peak / 0.99))
            base = os.path.splitext(os.path.abspath(self.stems_path))[0] if self.stems_path.lower().endswith(".zip") \
                else os.path.abspath(self.stems_path).rstrip("/\\")
            tag = tt("afinada")
            base = re.sub(rf" \({re.escape(tag)}\)( \(\d+\))?$", "", base)
            out = free_name(f"{base} ({tag}).zip")
            head = "# Gerado pelo OpenJam\n" + "".join(f"{key} = {_toml_str(v)}\n" for key, v in
                                                       zip(("titulo", "artista"), self.meta) if v)
            with zipfile.ZipFile(out + ".tmp", "w", zipfile.ZIP_STORED) as z:
                z.writestr("openjam.toml", head)
                for new, _g in names.values():
                    z.write(os.path.join(tmp, new), new)
            os.replace(out + ".tmp", out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        folder = extract_zip(out)
        # tudo o que aponta para um instante da gravação muda na mesma proporção
        for st in self.stems:
            new, gain = names[os.path.basename(st.path)]
            st.path, st.offset, st.duration = os.path.join(folder, new), st.offset / k, st.duration / k
            st.gain *= gain
        to = lambda f: names[f][0] if f in names else f
        self.links = {i: f if f is None else to(f) if isinstance(f, str) else tuple(map(to, f))
                      for i, f in self.links.items()}
        self.splits = {to(f): {"n": sp["n"], "segs": [[a / k, b / k, w] for a, b, w in sp["segs"]]}
                       for f, sp in self.splits.items()}
        self.split_files, self.splits_saved, self.links_saved = {}, {}, None
        if self.auto is not None:
            self.auto = TimeMap([(s, a / k) for s, a in self.auto.points])
            self.pins = [[s, d / k] for s, d in self.pins]
            self.transpose += steps
        if self.lyrics_raw:
            lines = copy.deepcopy(self.lyrics_raw)
            for ln in lines:
                ln.start, ln.end = ln.start / k, ln.end / k
                for w in ln.words:
                    w.start /= k
            self.lyrics_raw = lines
            self.lyric_offset_ms = round(self.lyric_offset_ms / k)
            self.line_shift = [d / k for d in self.line_shift]
            self.line_dur = [d if d is None else d / k for d in self.line_dur]
            self.lyrics_cut = self.lyrics_cut or k != 1.0
        self.beats = [(b[0] / k, *b[1:]) for b in self.beats]
        self.stems_path, self.folder = out, folder
        self.audio = {st.path: load_mono(st.path) for st in self.stems}
        self.audio_orig = dict(self.audio)
        self._tuning, self.result, self.history = None, None, []
        progress(tt("Gravando…"))
        self.save(progress)
        return out

    # -------------------------------------------------- ajustes manuais/mapa
    def correction(self, s):
        if not self.pins:
            return np.zeros_like(np.asarray(s, float)) if np.ndim(s) else 0.0
        ps = sorted(self.pins)
        xs = np.array([p[0] for p in ps]); ys = np.array([p[1] for p in ps])
        y = np.interp(s, xs, ys)
        return float(y) if np.ndim(y) == 0 else y

    @property
    def timemap(self) -> Optional[TimeMap]:
        if self.auto is None:
            return None
        if not self.pins:
            return self.auto
        xs = sorted({p[0] for p in self.auto.points} | {p[0] for p in self.pins})
        return TimeMap((x, self.auto(x) + self.correction(x)) for x in xs)

    def _remember(self):
        self.history.append({
            "pins": [list(p) for p in self.pins], "lyric_offset_ms": self.lyric_offset_ms,
            "line_shift": list(self.line_shift), "line_dur": list(self.line_dur),
            "splits": copy.deepcopy(self.splits), "note_edits": dict(self.note_edits),
            "auto": self.auto, "result": self.result, "links": dict(self.links),
            "links_manual": self.links_manual, "merges": copy.deepcopy(self.merges), "tones": dict(self.tones),
            "transpose": self.transpose, "lyrics_raw": list(self.lyrics_raw), "lyrics_cut": self.lyrics_cut,
            "cleans": list(self.cleans), "lyrics_removed": self.lyrics_removed,
            "_kinds": [st.kind for st in self.stems]})
        del self.history[:-50]

    def undo(self) -> bool:
        if not self.history:
            return False
        old = self.history.pop()
        for st, kind in zip(self.stems, old.pop("_kinds")):
            st.kind = kind
        edited = old["note_edits"] != self.note_edits or old["tones"] != self.tones
        sound = old["cleans"] != self.cleans
        for k, v in old.items():
            setattr(self, k, v)
        if sound:
            self._apply_cleans()
        self._shown = {}
        if edited:
            self._rebuild_score()
        self.dirty = True
        return True

    def nudge_score(self, dt: float) -> None:
        """Desloca a partitura inteira (todos os alfinetes juntos)."""
        if self.auto is None:
            return
        self._remember()
        self.shift_score(dt)

    def shift_score(self, dt: float, base: Optional[list] = None) -> None:
        """O mesmo, sem entrar no "desfazer" (ao arrastar: `base` = alfinetes de antes)."""
        self.pins = [[p[0], p[1] + dt] for p in (self.pins if base is None else base) or [[0.0, 0.0]]]
        self.dirty = True

    def voice_span(self, voice: int) -> Optional[tuple[float, float]]:
        """Começo da primeira e da última nota de uma trilha (tempo da partitura)."""
        ns = [n.start for n in self.shown(voice).notes] if self.score else []
        return (min(ns), max(ns)) if ns else None

    def start_at(self, voice: int, t: float) -> float:
        """A partitura inteira anda até a 1ª nota da trilha cair em `t`. Devolve quanto andou."""
        dt = t - float(self.timemap(self.voice_span(voice)[0]))
        self.nudge_score(dt)
        return dt

    def end_at(self, voice: int, t: float) -> bool:
        """Estica (ou encolhe) por igual até a última nota cair em `t`, sem mexer na primeira."""
        a, b = self.voice_span(voice)
        first = float(self.timemap(a))
        if t <= first + 0.2 or b <= a:
            return False
        self._remember()
        if len(self.pins) < 2:
            self.pin(a, first, remember=False)
        self.pin(b, t, remember=False)
        return True

    def pin(self, s: float, audio_t: float, remember: bool = True) -> None:
        """Prende o tempo `s` da partitura no instante `audio_t` da gravação (ao arrastar,
        só o começo do gesto entra no "desfazer": `remember=False` nos passos seguintes)."""
        if self.auto is None:
            return
        if remember:
            self._remember()
        delta = audio_t - self.auto(s)
        if len(self.pins) == 1 and abs(self.pins[0][0]) < 1e-9 and abs(self.pins[0][1]) > 0:
            # deslocamento global feito antes: vira um alfinete no começo da partitura
            self.pins[0][0] = self.score_start()
        self.pins = [p for p in self.pins if abs(p[0] - s) > 1e-6] + [[s, delta]]
        self.pins.sort()
        self.dirty = True

    def unpin(self, s: float) -> bool:
        near = [p for p in self.pins if abs(p[0] - s) < 1e-6]
        if not near:
            return False
        self._remember()
        self.pins = [p for p in self.pins if p not in near]
        self.dirty = True
        return True

    def nudge_lyrics(self, ms: int) -> None:
        self._remember()
        self.lyric_offset_ms -= ms        # ms > 0 = letra mais TARDE
        self.dirty = True

    # ---------------------------------------------- faixas divididas entre alunos
    def split_of(self, stem: int) -> Optional[dict]:
        return self.splits.get(os.path.basename(self.stems[stem].path))

    def set_parts(self, stem: int, n: int, remember: bool = True) -> None:
        """Em quantas partes dividir a faixa (1 = não dividir). O que já foi marcado fica."""
        if remember:
            self._remember()
        name = os.path.basename(self.stems[stem].path)
        if n < 2:
            self.splits.pop(name, None)
        else:
            old = self.splits.get(name)
            full = (1 << n) - 1
            # "todos juntos" continua sendo todos; quem saiu perde os seus trechos
            segs = [[a, b, full if int(w) == (1 << old["n"]) - 1 else int(w) & full]
                    for a, b, w in old["segs"]] if old else []
            self.splits[name] = {"n": n, "segs": [t for t in segs if t[2]]}
        self.dirty = True

    def paint(self, stem: int, a: float, b: float, who: int, remember: bool = True) -> None:
        """Marca quem toca o trecho [a, b] da faixa (ver paint_segments)."""
        if remember:
            self._remember()
        if self.split_of(stem) is None:
            self.set_parts(stem, 2, remember=False)
        sp = self.split_of(stem)
        sp["segs"] = paint_segments(sp["segs"], a, b, who)
        self.dirty = True

    def alternate(self, stem: int, spans: list, remember: bool = True) -> int:
        """Reveza: cada trecho de `spans` [(início, fim)] vai para a parte seguinte."""
        if remember:
            self._remember()
        if self.split_of(stem) is None:
            self.set_parts(stem, 2, remember=False)
        sp = self.split_of(stem)
        sp["segs"] = []
        for k, (a, b) in enumerate(spans):
            sp["segs"] = paint_segments(sp["segs"], a, b, 1 << (k % sp["n"]))
        self.dirty = True
        return len(spans)

    def phrase_spans(self, stem: int, voice: Optional[int] = None) -> list[tuple[float, float]]:
        """As frases de uma faixa, no tempo da gravação: as linhas da letra (voz) ou as frases
        da trilha ligada a ela. Cada frase vai até o começo da próxima."""
        starts: list[float] = []
        end = 0.0
        if self.stems[stem].kind == "voz" and self.lyrics_raw:
            lines = self.lyric_lines()
            starts, end = [ln.start - 0.25 for ln in lines], lines[-1].end + 1.0
        elif self.score is not None and self.timemap is not None:
            vs = self.voices_of(stem)
            v = voice if voice in vs else vs[0] if vs else None
            if v is not None and self.shown(v).notes:
                ns = [n for n in self.shown(v).notes if self.timemap.has_place(n.start)]
                on = np.asarray(self.timemap(np.array([n.start for n in ns])))
                off = np.maximum.accumulate(np.asarray(self.timemap(np.array([n.end for n in ns]))))
                gap = on[1:] - off[:-1]
                cut = [0] + [i + 1 for i, g in enumerate(gap) if g > 0.35]
                starts, end = [float(on[i]) - 0.05 for i in cut], float(off[-1]) + 0.5
        return [(a, b) for a, b in zip(starts, starts[1:] + [end]) if b > a]

    def vocal_stem(self) -> Optional[Stem]:
        """A (primeira) faixa de voz."""
        return next((st for st in self.stems if st.kind == "voz"), None)

    @property
    def duet(self) -> list:
        """Os trechos do vocal dividido (a letra é colorida por eles)."""
        vs = self.vocal_stem()
        sp = self.splits.get(os.path.basename(vs.path)) if vs else None
        return sp["segs"] if sp else []

    def paint_duet(self, a: float, b: float, who: int, remember: bool = True) -> None:
        self.paint(self.stems.index(self.vocal_stem()), a, b, who, remember)

    def singer_at(self, t: float) -> int:
        return next((int(w) for a, b, w in self.duet if a <= t < b), 0)

    def score_start(self) -> float:
        ns = [n.start for v in self.score.voices for n in v.notes] if self.score else []
        return min(ns) if ns else 0.0

    # ----------------------------------------------------------------- salvar
    def save(self, progress=lambda m: None) -> list[str]:
        """Grava tudo NUM arquivo só: no zip (ou na pasta) vão a partitura, a sincronia,
        as correções de notas, os cantores e a letra."""
        from .lyrics import _discard, _set_offset_text, _write, song_lrc_path
        if not self.stems_path:
            raise ValueError(tt("arraste primeiro as faixas"))
        done = []
        tm = self.timemap
        is_zip = not os.path.isdir(self.stems_path)
        where = tt("no zip") if is_zip else tt("na pasta")
        voices = self.score.voices if self.score else []
        score_ok = bool(self.score_src and tm)
        kw: dict = {}
        faixas = stem_entries(self.stems, voices, self.links if voices else {})
        live = {f: sp for f, sp in self.splits.items() if is_split(sp)}
        split_changed = live != {f: sp for f, sp in self.splits_saved.items() if is_split(sp)}
        if split_changed or live or self.split_files or \
                (voices and self.links_saved is not None and self.links != self.links_saved) or \
                (voices and self.links_saved is None):
            kw["replace_faixas"] = True
        gone = [f for fs in self.split_files.values() for f in fs]
        self.split_files, extra, divs, dueto = {}, {}, [], None
        tmpd = tempfile.mkdtemp(prefix="openjam-divisao-") if live else ""
        cleandir = tempfile.mkdtemp(prefix="openjam-limpeza-") if self.cleans else ""
        cleaned = self._write_cleaned(cleandir, progress) if self.cleans else {}
        extra.update(cleaned)
        for st in self.stems:
            origin = os.path.basename(st.path)
            sp = live.get(origin)
            if sp is None:
                continue
            vocal = st.kind == "voz"
            names_k = SINGER_NAMES if vocal else PART_NAMES
            progress(tt("Dividindo {0}…", tt(st.name)))
            paths = split_stem(cleaned.get(origin, st.path), sp["segs"], tmpd, os.path.splitext(origin)[0], sp["n"], names_k,
                               st.offset)
            names = [os.path.basename(p) for p in paths]
            mine = [i for i, f in sorted(self.links.items()) if origin in linked_files(f)] if voices else []
            # a partitura já tem uma trilha para cada cantor: cada um fica com a sua; senão a
            # trilha é dividida nos mesmos trechos ao abrir a música
            own = vocal and len(mine) >= sp["n"]
            i0 = next(i for i, f in enumerate(faixas) if f["arquivo"] == origin)
            base = faixas.pop(i0)
            for k, nm in enumerate(names):
                faixas.insert(i0 + k, {
                    **base, "arquivo": nm, "nome": names_k[k + 1] if vocal else f"{st.name} · {k + 1}",
                    "parte": (mine[k] + 1 if own else 0) if voices else None, "partes": None})
            d = {"origem": origin, "nome": st.name, "tipo": st.kind, "arquivos": names,
                 "trilhas": [] if own else [i + 1 for i in mine], "ligadas": [i + 1 for i in mine],
                 "trechos": sp["segs"],
                 "volume": st.gain, "atraso_ms": round(st.offset * 1000)}
            if vocal and sp["n"] == 2 and dueto is None:
                dueto = d                        # as versões antigas do OpenJam também leem
            else:
                divs.append(d)
            extra.update(zip(names, paths))
            self.split_files[origin] = names
        if voices:
            kw.update(transpor=self.transpose, timbres={i + 1: t for i, t in self.tones.items()},
                      juncoes=[{"trilhas": [i + 1 for i in m["ids"]], "nome": self.shown(m["ids"][0]).name,
                                "prioridade": 0 if m["prefer"] is None else m["prefer"] + 1} for m in self.merges])
        kw.update(dueto=dueto, divisoes=divs, extra=extra, remove=[f for f in gone if f not in extra])
        if self.score_orig is not None:
            kw["notas"] = self.edits_list()
        text = None
        if self.lyrics_raw:
            moved = sum(1 for k, du in zip(self.line_shift, self.line_dur)
                        if abs(k) > 1e-6 or du is not None)
            text = _set_offset_text(self._baked_lyrics(), self.lyric_offset_ms)
            if is_zip:
                kw["letra_text"] = text
        name = save_package(self.stems_path, self.score_src if score_ok else None,
                            tm if score_ok else None, faixas, keep_sync=not score_ok, **kw)
        if score_ok:
            done.append(tt("partitura {0} e sincronia", name))
        if self.note_edits:
            done.append(tt("{0} nota(s) corrigida(s)", len(self.note_edits)))
        if voices and self.merges:
            done.append(tt("{0} trilha(s) juntada(s)", len(self.merges)))
        if voices and self.links_manual and self.links != self.links_saved:
            done.append(tt("ligação entre trilhas e faixas"))
        if split_changed:
            done += [tt("{0} dividida em {1}", tt(st.name), live[f]["n"]) for st in self.stems
                     if (f := os.path.basename(st.path)) in live]
            done += [tt("{0} de volta a uma faixa só", tt(st.name)) for st in self.stems
                     if (f := os.path.basename(st.path)) not in live and is_split(self.splits_saved.get(f))]
        if text is not None:
            own = song_lrc_path(self.stems_path)
            if is_zip:
                # a letra agora está dentro do zip; um .lrc ao lado teria prioridade sobre
                # ela, então vai para ~/.cache/openjam/letras_removidas
                if os.path.exists(own):
                    _discard(own)
            else:
                _write(own, text)
            self._set_lyrics_text(text)
            self.lyrics_src = None
            self.lyric_saved_ms = self.lyric_offset_ms
            done.append(tt("letra ({0:+d} ms", self.lyric_offset_ms)
                        + (tt(", {0} linha(s) corrigida(s))", moved) if moved else ")"))
        if self.lyrics_removed and not self.lyrics_raw:
            from .lyrics import remove_song_lrc
            remove_song_lrc(self.stems_path)
            self.lyrics_src, self.lyrics_removed = None, False
            done.append(tt("letra tirada"))
        if cleaned:
            done.append(tt("{0} faixa(s) limpa(s) (os originais ficaram em {1})", len(cleaned),
                           self.originals_dir()))
            self.cleans, self.history = [], []
            if is_zip:                    # o zip mudou: as faixas passam a ser as de dentro do novo
                from .importers.stems import extract_zip
                folder = extract_zip(self.stems_path)
                moved_to = {st.path: os.path.join(folder, os.path.basename(st.path)) for st in self.stems}
                self.audio = {moved_to[p]: x for p, x in self.audio.items()}
                for st in self.stems:
                    st.path = moved_to[st.path]
                self.folder = folder
            self.audio_orig = dict(self.audio)
            shutil.rmtree(cleandir, ignore_errors=True)
        self.splits_saved = copy.deepcopy(self.splits)
        self.links_saved = dict(self.links)
        self.dirty = False
        if tmpd:
            shutil.rmtree(tmpd, ignore_errors=True)
        return [", ".join(done) + tt(" — tudo {0}", where)] if done else []


def _stems_only(path: str) -> Song:
    """As faixas de um zip/pasta, sem abrir a partitura que esteja no pacote."""
    from .importers.stems import load_stems
    return load_stems(path, analyze=False, score=False)
