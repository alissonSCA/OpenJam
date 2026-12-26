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

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .model import Note, Song, Stem, TimeMap, Voice, apply_note_edits
from .i18n import decimal_mark, tt

SR = 22050
SCORE_EXTS = (".gp3", ".gp4", ".gp5", ".gpx", ".gp", ".mid", ".midi", ".musicxml",
              ".xml", ".mxl", ".mscz", ".mscx")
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


def pair_groups(voices: list[Voice], stems: list[Stem]) -> list[Group]:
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


def chroma(x: np.ndarray, fmin: float, fmax: float, sr: int = SR,
           n_fft: int = 4096, hop: int = 1024) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(tempos dos quadros, croma (n, 12), volume em dB (n,))."""
    n = _frames(x, n_fft, hop)
    if len(x) < n_fft:
        return np.zeros(0), np.zeros((0, 12)), np.zeros(0)
    f = np.fft.rfftfreq(n_fft, 1 / sr)
    sel = np.flatnonzero((f >= fmin) & (f <= fmax))
    pc = (np.round(12 * np.log2(f[sel] / 440.0) + 69).astype(int)) % 12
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
                progress=lambda msg: None) -> SyncResult:
    """Acha o mapa partitura → gravação. `audio`: caminho → mono a 22 050 Hz (já lido);
    `beats`: grade da gravação [(t, compasso?)] (None = detectar)."""
    groups = pair_groups(song.voices, stems)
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
    feats = []
    for g in groups:
        x = mix(g.stems)
        feats.append(chroma(x, g.fmin, g.fmax))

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
    # cada célula casada dá dois pontos: o começo e (quase) o fim. O fim importa onde o
    # caminho pula um trecho: sem ele, as notas do último tempo antes do pulo seriam
    # esticadas por cima do trecho pulado
    se_, ae_ = _edges(s_grid), _edges(a_grid)
    eps = 1e-3
    s_pts = np.concatenate([s_grid[ii], se_[ii + 1] - eps])
    a_pts = np.concatenate([a_grid[jj], ae_[jj + 1] - eps * (ae_[jj + 1] - a_grid[jj])
                            / np.maximum(1e-6, se_[ii + 1] - s_grid[ii])])
    o = np.argsort(s_pts, kind="stable")
    s_pts, a_pts = s_pts[o], a_pts[o]
    period = float(np.median(np.diff(a_grid))) if len(a_grid) > 1 else 0.5
    s_pts, a_pts = _clean_anchors(s_pts, a_pts, period)
    exact = grid_name == "metrônomo"
    if not exact:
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
        tm, fine = refine(tm, np.array(onsets), env)
    except Exception as e:   # o ajuste fino é um bônus: sem ele o mapa já serve
        notes_out.append(tt("sem ajuste fino ({0})", e))
    sbpm = song.bpm or (60 / float(np.median(np.diff(sb))) if len(sb) > 1 else 0.0)
    abpm = 60 / float(np.median(np.diff([t for t, _ in beats]))) if beats and len(beats) > 1 else 0.0
    return SyncResult(tm, grid_name, [g.label for g in groups], matched, cost,
                      fine * 1000, sbpm, abpm, notes_out)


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
                   notas: Optional[list] = None, letra: Optional[str] = None) -> str:
    """Atualiza o texto do openjam.toml mantendo o resto (e os comentários).
    `replace_faixas`: troca as [[faixa]] existentes (o vocal foi dividido ou juntado de
    novo). `dueto`: a tabela [dueto] (None = tirar). `keep_sync`: não mexe na partitura
    nem na [sincronia] (só o dueto mudou). `notas`: as correções [[nota]] (None = deixar
    como estão). `letra`: nome do .lrc dentro do pacote."""
    text = old or "# Gerado por ferramentas/sincronizar.py (OpenJam)\n"
    if not keep_sync:
        text = _strip_section(text, "sincronia")
    text = _strip_section(text, "dueto")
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
            if fx.get("volume", 1.0) != 1.0:
                text += f"volume = {fx['volume']:g}\n"
            if fx.get("atraso_ms"):
                text += f"atraso_ms = {fx['atraso_ms']:g}\n"
    if tm and score_name and not keep_sync:
        text += ("\n[sincronia]\n# tempo na partitura (s) → tempo nas faixas (s); entre os "
                 "pontos é linear\n" + format_points(tm.points))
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
    if dueto:
        text += ("\n[dueto]\n# vocal dividido entre dois cantores (1, 2; 3 = os dois juntos)\n"
                 f"origem = {_toml_str(dueto['origem'])}\n"
                 "arquivos = [" + ", ".join(_toml_str(a) for a in dueto["arquivos"]) + "]\n"
                 "trechos = [\n" + "".join(f"  [{a:.3f}, {b:.3f}, {int(w)}],\n"
                                           for a, b, w in dueto["trechos"]) + "]\n")
    return text


def stem_entries(stems: list[Stem], voices: list[Voice]) -> list[dict]:
    """[[faixa]] para o manifesto: cada faixa com o seu tipo e, quando é óbvio, a trilha
    da partitura que ela toca (assim, ao tocar essa trilha, a faixa gravada abaixa)."""
    vc = [voice_category(v) for v in voices]
    out = []
    for st in stems:
        cat = stem_category(st)
        parte = None
        if cat in ("guitarra", "baixo", "voz", "teclas"):
            same = [i for i, c in enumerate(vc) if c == cat]
            parte = same[0] + 1 if same else 0
        out.append({"arquivo": os.path.basename(st.path), "nome": st.name,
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
                 letra_text: Optional[str] = None) -> str:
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
                          notas, "letra.lrc" if (letra_text and is_zip) else None)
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
SINGER_NAMES = {1: "Cantor 1", 2: "Cantor 2", 3: "Juntos"}


def paint_segments(segs: list, a: float, b: float, who: int) -> list:
    """Pinta [a, b] com `who` (1, 2, 3 = os dois; 0 = apaga) por cima dos trechos que
    já existem. Trechos vizinhos do mesmo cantor se juntam."""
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


def split_vocal(src: str, segs: list, dest_dir: str, base: str,
                fade: float = 0.015) -> list[str]:
    """Grava duas faixas a partir do vocal: cada cantor só nos seus trechos (e nos
    "juntos"); o que não foi marcado vai para os dois. Bordas com fade curto. Devolve os
    dois caminhos (.flac)."""
    import soundfile as sf
    from .importers.stems import read_audio_any
    x, sr = read_audio_any(src)
    n = len(x)
    t = np.arange(n) / sr
    owner = np.full(n, 3, np.int8)                      # não marcado = os dois
    for a, b, w in segs:
        owner[(t >= a) & (t < b)] = int(w)
    k = max(1, int(fade * sr))
    ker = np.ones(k) / k
    out = []
    for who in (1, 2):
        m = ((owner == who) | (owner == 3)).astype(np.float32)
        m = np.convolve(m, ker, "same").astype(np.float32)   # sem estalos nas bordas
        p = os.path.join(dest_dir, f"{base} - {SINGER_NAMES[who]}.flac")
        sf.write(p, x * m[:, None], sr, format="FLAC")
        out.append(p)
    return out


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
        self.duet: list = []                   # [[início, fim, quem]] no tempo da gravação
        self.duet_saved: list = []
        self.duet_origin: Optional[str] = None # faixa de voz que é dividida
        self.duet_files: list[str] = []        # faixas dos cantores já gravadas no pacote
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
        # vocal já dividido antes: volta a trabalhar com a faixa de voz original
        duet = man.get("dueto") or {}
        self.duet, self.duet_files, self.duet_origin = [], [], None
        if duet.get("origem") and os.path.exists(os.path.join(folder, duet["origem"])):
            self.duet_files = [os.path.basename(f) for f in duet.get("arquivos", [])]
            self.stems = [st for st in self.stems
                          if os.path.basename(st.path) not in self.duet_files]
            orig = os.path.join(folder, duet["origem"])
            if not any(os.path.basename(st.path) == duet["origem"] for st in self.stems):
                from .importers.stems import _audio_duration
                self.stems.insert(0, Stem(orig, "Voz", "voz", duration=_audio_duration(orig)))
            self.duet = [list(t) for t in duet.get("trechos", [])]
        self.duet_saved = [list(t) for t in self.duet]
        self.title = song.title + (f" — {song.artist}" if song.artist else "")
        self.audio = {}
        for i, st in enumerate(self.stems):
            progress(tt("Lendo {0} ({1}/{2})…", st.name, i + 1, len(self.stems)))
            self.audio[st.path] = load_mono(st.path)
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
            except Exception as e:
                progress(tt("Não consegui abrir a partitura do pacote: {0}", e))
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
        self.note_edits = {}
        for e in edits or []:
            key = (int(e["trilha"]), round(float(e["tempo"]), 4), float(e["altura"]))
            self.note_edits[key] = {k: e[k] for k in ("apagar", "mover", "duracao") if k in e}
        self._rebuild_score()
        self.score_path, self.score_src = os.path.abspath(path), src
        self.auto, self.result, self.pins = None, None, []
        self.dirty = True

    # ---------------------------------------------------- correções de notas
    def edits_list(self) -> list:
        return [dict(trilha=k[0], tempo=k[1], altura=k[2], **v)
                for k, v in sorted(self.note_edits.items())]

    def _rebuild_score(self) -> None:
        """A partitura mostrada = a do arquivo + as correções (o arquivo não muda)."""
        import copy
        song = copy.deepcopy(self.score_orig)
        apply_note_edits(song, self.edits_list())
        self.score = song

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
        r = align_score(self.score, self.stems, self.audio, self.beats, self.grid, progress)
        self.result, self.auto, self.pins = r, r.timemap, []
        self.dirty = True
        return r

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
        if not (moved or sized):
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
        self.history.append(([list(p) for p in self.pins], self.lyric_offset_ms,
                             list(self.line_shift), [list(t) for t in self.duet],
                             list(self.line_dur), dict(self.note_edits)))
        del self.history[:-50]

    def undo(self) -> bool:
        if not self.history:
            return False
        pins, off, sh, duet, du, edits = self.history.pop()
        self.pins, self.lyric_offset_ms, self.line_shift, self.duet = pins, off, sh, duet
        self.line_dur = du
        if edits != self.note_edits:
            self.note_edits = edits
            self._rebuild_score()
        self.dirty = True
        return True

    def nudge_score(self, dt: float) -> None:
        """Desloca a partitura inteira (todos os alfinetes juntos)."""
        if self.auto is None:
            return
        self._remember()
        if not self.pins:
            self.pins = [[0.0, 0.0]]
        for p in self.pins:
            p[1] += dt
        self.dirty = True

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

    # ------------------------------------------------------------------ dueto
    def vocal_stem(self) -> Optional[Stem]:
        """A faixa de voz que pode ser dividida entre dois cantores."""
        return next((st for st in self.stems if st.kind == "voz"), None)

    def paint_duet(self, a: float, b: float, who: int, remember: bool = True) -> None:
        if remember:
            self._remember()
        self.duet = paint_segments(self.duet, a, b, who)
        self.dirty = True

    def singer_at(self, t: float) -> int:
        return next((int(w) for a, b, w in self.duet if a <= t < b), 0)

    def score_start(self) -> float:
        ns = [n.start for v in self.score.voices for n in v.notes] if self.score else []
        return min(ns) if ns else 0.0

    # ----------------------------------------------------------------- salvar
    def save(self) -> list[str]:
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
        split = any(w in (1, 2) for _, _, w in self.duet)
        duet_changed = self.duet != self.duet_saved or (split and not self.duet_files)
        score_ok = bool(self.score_src and tm)
        kw: dict = {}
        faixas = stem_entries(self.stems, voices)
        if duet_changed or self.duet_files:
            kw["replace_faixas"] = True
        if split:
            vs = self.vocal_stem()
            if vs is None:
                raise ValueError(tt("não há faixa de voz para dividir"))
            tmpd = tempfile.mkdtemp(prefix="openjam-dueto-")
            base = os.path.splitext(os.path.basename(vs.path))[0]
            paths = split_vocal(vs.path, self.duet, tmpd, base)
            names = [os.path.basename(p) for p in paths]
            nvox = [i for i, v in enumerate(voices) if voice_category(v) == "voz"]
            faixas = [f for f in faixas if f["arquivo"] != os.path.basename(vs.path)]
            for k, nm in enumerate(names):
                faixas.append({"arquivo": nm, "nome": SINGER_NAMES[k + 1], "tipo": "voz",
                               "parte": (nvox[k] + 1 if len(nvox) >= 2 else 0) if voices
                               else None})
            kw.update(dueto={"origem": os.path.basename(vs.path), "arquivos": names,
                             "trechos": self.duet},
                      extra=dict(zip(names, paths)))
            kw["remove"] = [f for f in self.duet_files if f not in names]
            self.duet_files = names
        elif self.duet_files:   # dividido antes, agora não: volta a faixa original
            kw["remove"] = list(self.duet_files)
            self.duet_files = []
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
        if duet_changed:
            done.append(tt("vocal dividido em Cantor 1 e Cantor 2") if split
                        else tt("vocal de volta a uma faixa só"))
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
        self.duet_saved = [list(t) for t in self.duet]
        self.dirty = False
        return [", ".join(done) + tt(" — tudo {0}", where)] if done else []


def _stems_only(path: str) -> Song:
    """As faixas de um zip/pasta, sem abrir a partitura que esteja no pacote."""
    from .importers.stems import load_stems
    return load_stems(path, analyze=False, score=False)
