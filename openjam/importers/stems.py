"""Importa uma música em FAIXAS SEPARADAS (multitrack / "kit de ensaio").

Aceita uma PASTA com arquivos de áudio (wav/ogg/flac/mp3) ou um ZIP com eles.

  minha_musica/
    voz_principal.wav      ← faixas de voz: viram vozes cantáveis
    vozes_de_apoio.wav
    bateria.wav            ← demais faixas: acompanhamento
    baixo.wav
    partitura.musicxml     ← opcional: se existir, as notas vêm dela
    openjam.toml           ← opcional: diz explicitamente o que é cada faixa

Sem partitura, as notas de cada faixa de voz são EXTRAÍDAS do próprio áudio
(o resultado fica em cache, então só demora na primeira vez).

Exemplo de openjam.toml:

    titulo = "Happy"
    artista = "Pharrell Williams"
    partitura = "happy.txt"          # opcional (UltraStar, MusicXML, MIDI ou Guitar Pro)
    letra = "happy.lrc"              # opcional (senão, usa o .lrc que estiver na pasta)

    [[faixa]]
    arquivo = "lead_vocals.ogg"
    nome = "Voz principal"
    tipo = "voz"                     # "voz", "acompanhamento" ou "metronomo"
    parte = 1                        # voz correspondente na partitura (número ou nome)
    volume = 1.0
    atraso_ms = 0

    [sincronia]                      # opcional: gerado por ferramentas/sincronizar.py
    # tempo na partitura (s) → tempo nas faixas (s); entre os pontos é linear
    pontos = [[0.0, 2.512], [0.5, 3.004], [1.0, 3.497]]
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import zipfile
from typing import Optional

import numpy as np

from ..model import Note, Song, Stem, Voice
from ..pitch import YinDetector, track_pitch
from ..i18n import tt

AUDIO_EXT = (".wav", ".ogg", ".oga", ".flac", ".mp3", ".opus", ".aif", ".aiff")
SCORE_EXT = (".musicxml", ".mxl", ".xml", ".mid", ".midi", ".txt",
             ".gp3", ".gp4", ".gp5", ".gpx", ".gp")
ANALYSIS_VERSION = 4

VOCAL_WORDS = ["vocal", "vox", "voice", "voz", "vozes", "lead", "backing", "choir", "coro",
               "soprano", "mezzo", "contralto", "alto", "tenor", "baritono", "barítono",
               "canto", "sing", "melodia", "melody"]
CHOIR_WORDS = ["soprano", "mezzo", "contralto", "alto", "tenor", "baritono", "barítono"]

CLICK_RE = r"click|clique|metr[oô]nom|count.?in"

PT_NAMES = [  # (padrão, nome em português) — o primeiro que casar vence
    (CLICK_RE, "Metrônomo"),
    (r"lead.?vocal|main.?vocal|voz.?principal", "Voz principal"),
    (r"(background|backing|bg).?vocal", "Vozes de apoio"),
    (r"^vocals?$|^vox$", "Voz"),
    (r"drum|bateria|percuss", "Bateria"),
    (r"^bass$|bass.?guitar|contrabaixo", "Baixo"),
    (r"guitar|guitarra|violao|violão", "Guitarras"),
    (r"piano|keys|teclado|synth", "Teclado"),
    (r"^other$|^outros?$", "Outros"),
    (r"instrumental|accomp|acomp|playback|backing.?track", "Acompanhamento"),
]


# ----------------------------------------------------------------- utilidades
def read_audio_any(path: str, dtype: str = "float32") -> tuple[np.ndarray, int]:
    """Lê áudio como (n, canais) em float32 ou int16. Usa soundfile; cai para o leitor WAV."""
    try:
        import soundfile as sf
        x, sr = sf.read(path, dtype=dtype, always_2d=True)
        return x, sr
    except ImportError:
        from .audio import read_audio
        x, sr = read_audio(path)
        if dtype == "int16":
            x = (np.clip(x, -1, 1) * 32767).astype(np.int16)
        return x[:, None], sr


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9áéíóúâêôãõç]+", " ", s.lower()).strip()


def _common_affixes(names: list[str]) -> tuple[str, str]:
    if len(names) < 2:
        return "", ""
    pre = os.path.commonprefix(names)
    suf = os.path.commonprefix([n[::-1] for n in names])[::-1]
    # não corta no meio de uma palavra
    m = re.search(r".*[-_ .]", pre)
    pre = m.group(0) if m else ""
    m = re.search(r"[-_ .].*", suf)
    suf = m.group(0) if m else ""
    return pre, suf


def _pretty(raw: str) -> str:
    base = _norm(raw)
    for pat, pt in PT_NAMES:
        if re.search(pat, base):
            return pt
    return raw.replace("_", " ").strip(" -.").title() or raw


# Nome gerado pelo Moises (moises.ai) ao exportar as faixas:
#   "<nome original>-<tom>-<bpm>bpm-<afinação>hz.zip"
#   "<nome original>-<faixa>-<tom>-<bpm>bpm-<afinação>hz.wav"
# O "nome original" costuma ser o título do vídeo, com ( ) , : trocados por "_".
MOISES_RE = re.compile(
    r"^(?P<base>.*?)-(?P<key>[A-G][#b♯♭]?(?: (?:major|minor))?)-(?P<bpm>\d+(?:\.\d+)?)bpm"
    r"-(?P<hz>\d+(?:\.\d+)?)hz(?: ?\(\d+\))?$", re.I)

# ruídos comuns em títulos de vídeo: "(Official Music Video)", "(Lyrics)", "[HD]"...
_NOISE = (r"official|oficial|lyrics?|letra|legendad[oa]|tradu[cç][aã]o|audio|áudio|video|vídeo|"
          r"clipe|visuali[sz]er|hd|hq|4k|remaster(?:ed)?(?: \d{4})?|ao vivo|live")
_NOISE_PAREN = re.compile(r"\s*[(\[][^)\]]*\b(?:" + _NOISE + r")\b[^)\]]*[)\]]", re.I)


def parse_moises(name: str) -> tuple[str, dict]:
    """Separa o sufixo do Moises: ("Bon Jovi - Its My Life _Lyrics_", {"key": "C minor",
    "bpm": 120.0, "hz": 440.0}). Sem o padrão do Moises devolve (name, {})."""
    m = MOISES_RE.match(name.strip())
    if not m:
        return name, {}
    return m.group("base"), {"key": m.group("key"), "bpm": float(m.group("bpm")),
                             "hz": float(m.group("hz"))}


def clean_title(raw: str) -> str:
    """Limpa um nome de arquivo/vídeo: '_Part 2_' → '(Part 2)', 'Billie Eilish_ Khalid' →
    'Billie Eilish, Khalid', tira '(Official Video)', '(Lyrics)', '(1)'..."""
    t = parse_moises(raw)[0]
    t = re.sub(r"\s*\(\d+\)$", "", t)                                 # cópia: "música(1)"
    t = re.sub(r"(?:(?<=\s)|^)_([^_]+?)_(?=\s|-|$)", r"(\1)", t)        # _X_ → (X)
    t = t.replace("_ ", ", ").replace("_", " ")
    t = _NOISE_PAREN.sub("", t)
    t = re.sub(r"\s+official (?:music )?(?:video|audio)\s*$", "", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t).strip(" -.,")


def _guess_title(prefix: str) -> tuple[str, str]:
    t = clean_title(prefix)
    if " - " in t:
        artist, title = t.split(" - ", 1)
        return title.strip(), artist.strip()
    return t, ""


def _tipo(t: str) -> str:
    return "metronomo" if re.search(CLICK_RE, _norm(t)) else t


def _is_vocal(name: str, choir: bool) -> bool:
    n = _norm(name)
    if any(w in n for w in VOCAL_WORDS):
        return True
    return choir and re.search(r"\b(bass|baixo)\b", n) is not None


def _is_ultrastar(path: str) -> bool:
    try:
        head = open(path, "rb").read(2000).decode("utf-8", "ignore").upper()
        return "#BPM" in head or "#TITLE" in head
    except OSError:
        return False


def _cache_dir() -> str:
    d = os.environ.get("OPENJAM_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "openjam")
    os.makedirs(d, exist_ok=True)
    return d


def extract_zip(path: str) -> str:
    """Extrai um zip de faixas uma única vez para o cache e devolve a pasta."""
    st = os.stat(path)
    key = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:10]
    dest = os.path.join(_cache_dir(), "zips",
                        re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(path))[0])[:60] + "-" + key)
    if not os.path.exists(os.path.join(dest, ".ok")):
        print(f"Extracting {os.path.basename(path)} (first time only)...")
        os.makedirs(dest, exist_ok=True)
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                fn = os.path.basename(info.filename)
                if info.is_dir() or not fn or fn.startswith("."):
                    continue
                if not fn.lower().endswith(AUDIO_EXT + SCORE_EXT + (".toml", ".lrc")):
                    continue
                with z.open(info) as src, open(os.path.join(dest, fn), "wb") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
        open(os.path.join(dest, ".ok"), "w").close()
    return dest


# ----------------------------------------------------- extração de melodia
def estimate_tuning(m: np.ndarray) -> float:
    """Desvio global de afinação em semitons (ex.: A=441 Hz → ~+0,04)."""
    frac = m - np.round(m)
    ang = np.angle(np.mean(np.exp(2j * np.pi * frac)))
    return float(ang / (2 * np.pi))


def analyze_vocal(x: np.ndarray, sr: int, hop_s: float = 0.01):
    """Curva de altura + notas de uma faixa de voz isolada."""
    mono = x.mean(axis=1) if x.ndim > 1 else x
    hop = int(sr * hop_s)
    # limiar de volume adaptativo: ignora vazamento/reverb baixos
    nfr = len(mono) // hop
    rms = np.sqrt(np.mean(mono[: nfr * hop].reshape(nfr, hop) ** 2, axis=1)) if nfr else np.zeros(1)
    gate = max(0.004, 0.12 * float(np.percentile(rms, 95)))
    det = YinDetector(sr, fmin=65, fmax=1100, threshold=0.15, min_rms=gate)
    track = track_pitch(mono, sr, frame=2048, hop=hop, detector=det)
    t = np.array([tt for tt, _ in track], np.float32)
    m = np.array([r.midi if (r.hz and r.confidence >= 0.5) else np.nan for _, r in track], np.float32)
    m = despike(m)
    voiced = m[~np.isnan(m)]
    tuning = estimate_tuning(voiced) if len(voiced) > 50 else 0.0
    notes = segment_notes(t, m - tuning)
    # só desloca as notas se a gravação estiver claramente fora do padrão A=440
    # (ex.: A=432 Hz ≈ −32 cents); desvios pequenos são ruído de estimativa
    if abs(tuning) > 0.10:
        for n in notes:
            n.midi += tuning
    return notes, t, m, tuning


def despike(m: np.ndarray, k: int = 7, max_dev: float = 2.0) -> np.ndarray:
    """Remove pontos isolados muito longe da vizinhança (erros de oitava do YIN)
    e trechos vozeados curtíssimos (< 40 ms)."""
    if len(m) < k:
        return m
    import warnings
    pad = np.pad(m, k // 2, mode="constant", constant_values=np.nan)
    win = np.lib.stride_tricks.sliding_window_view(pad, k)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(win, axis=1)
    out = m.copy()
    out[np.abs(m - med) > max_dev] = np.nan
    # remove ilhas vozeadas muito curtas
    voiced = ~np.isnan(out)
    i = 0
    while i < len(out):
        if voiced[i]:
            j = i
            while j < len(out) and voiced[j]:
                j += 1
            if j - i < 4:
                out[i:j] = np.nan
            i = j
        else:
            i += 1
    return out


def segment_notes(t: np.ndarray, m: np.ndarray, min_dur: float = 0.09,
                  jump: float = 0.75, max_gap: float = 0.04) -> list[Note]:
    """Quebra a curva em notas estáveis, arredondando para o semitom."""
    # suaviza com mediana curta (tira saltos de oitava isolados)
    k = 5
    import warnings
    pad = np.pad(m, k // 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, k)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        sm = np.nanmedian(win, axis=1) if len(m) else m
    sm[np.isnan(m)] = np.nan
    hop = float(t[1] - t[0]) if len(t) > 1 else 0.01
    notes: list[Note] = []
    cur_i: list[int] = []
    gap = 0

    def flush():
        if not cur_i:
            return
        vals = sm[cur_i]
        if (len(cur_i)) * hop < min_dur:
            return
        notes.append(Note(float(t[cur_i[0]] - hop / 2), float(t[cur_i[-1]] + hop / 2),
                          float(np.round(np.median(vals)))))

    for i in range(len(sm)):
        v = sm[i]
        if np.isnan(v):
            gap += 1
            if gap * hop > max_gap:
                flush(); cur_i = []
            continue
        gap = 0
        if cur_i:
            ref = np.median(sm[cur_i[-8:]])
            if abs(v - ref) > jump:
                flush(); cur_i = []
        cur_i.append(i)
    flush()
    # junta notas vizinhas iguais separadas por buraco minúsculo
    merged: list[Note] = []
    for n in notes:
        if merged and merged[-1].midi == n.midi and n.start - merged[-1].end < 0.03:
            merged[-1].end = n.end
        else:
            merged.append(n)
    return merged


def _analysis_cached(path: str, x: Optional[np.ndarray], sr: int):
    st = os.stat(path)
    key = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{ANALYSIS_VERSION}"
                       .encode()).hexdigest()[:16]
    cf = os.path.join(_cache_dir(), "analise", key + ".json")
    if os.path.exists(cf):
        d = json.load(open(cf))
        notes = [Note(a, b, c) for a, b, c in d["notes"]]
        m = np.array([np.nan if v is None else v for v in d["m"]], np.float32)
        return notes, np.array(d["t"], np.float32), m, d["tuning"]
    if x is None:
        x, sr = read_audio_any(path)
    print(f"Analyzing the melody of {os.path.basename(path)} (first time only)...")
    notes, t, m, tuning = analyze_vocal(x, sr)
    os.makedirs(os.path.dirname(cf), exist_ok=True)
    json.dump({"notes": [[round(n.start, 4), round(n.end, 4), n.midi] for n in notes],
               "t": np.round(t, 3).tolist(),
               "m": [None if np.isnan(v) else round(float(v), 2) for v in m],
               "tuning": tuning}, open(cf, "w"))
    return notes, t, m, tuning


DRUM_WORDS = ["drum", "bateria", "percuss", "kit"]
BEATS_VERSION = 2


def _beats_cached(stems: list[Stem]) -> list:
    """Linhas de tempo/compasso detectadas no áudio (sem partitura). Usa a bateria se
    houver; senão o acompanhamento todo; em último caso, as vozes."""
    from ..rhythm import detect_beats, detect_clicks
    click = [st for st in stems if st.kind == "metronomo"]
    drums = [st for st in stems if any(w in _norm(st.name + " " + os.path.basename(st.path))
                                       for w in DRUM_WORDS)]
    src = click[:1] or drums or [st for st in stems if st.kind not in ("voz", "metronomo")] or stems
    if not src:
        return []
    sig = "|".join(f"{os.path.abspath(st.path)}:{os.path.getsize(st.path)}:"
                   f"{int(os.path.getmtime(st.path))}:{st.offset}" for st in src)
    key = hashlib.sha1(f"{sig}|{BEATS_VERSION}".encode()).hexdigest()[:16]
    cf = os.path.join(_cache_dir(), "ritmo", key + ".json")
    if os.path.exists(cf):
        try:
            return [tuple(b) for b in json.load(open(cf))["beats"]]
        except (OSError, ValueError, KeyError):
            pass
    if click:
        x, sr = read_audio_any(click[0].path)
        beats, bpm, bar = detect_clicks(x, sr)
        beats = [(t + click[0].offset, b) for t, b in beats]
        print(f"Metronome: ~{bpm:.0f} bpm, {bar} beats per bar")
        _save_beats(cf, beats, bpm)
        return beats
    print(f"Detecting the tempo ({', '.join(st.name for st in src)}) — first time only...")
    mix, sr = None, 44100
    for st in src:
        x, sr_i = read_audio_any(st.path)
        x = x.mean(axis=1) if x.ndim > 1 else x
        if sr_i != sr and mix is None:
            sr = sr_i
        pad = int(round(st.offset * sr))
        if pad > 0:
            x = np.concatenate([np.zeros(pad, np.float32), x])
        elif pad < 0:
            x = x[-pad:]
        if mix is None:
            mix = x.astype(np.float32)
        else:
            n = max(len(mix), len(x))
            mix = np.pad(mix, (0, n - len(mix))) + np.pad(x, (0, n - len(x)))
    beats, bpm = detect_beats(mix, sr, duration=max(st.offset + st.duration for st in stems))
    if bpm:
        print(f"Tempo: ~{bpm:.0f} bpm")
    _save_beats(cf, beats, bpm)
    return beats


def _save_beats(cf: str, beats, bpm: float) -> None:
    try:
        os.makedirs(os.path.dirname(cf), exist_ok=True)
        json.dump({"bpm": bpm, "beats": [[round(t, 4), b] for t, b in beats]}, open(cf, "w"))
    except OSError:
        pass


# --------------------------------------------------------------- carregador
def _load_manifest(folder: str) -> dict:
    p = os.path.join(folder, "openjam.toml")
    if not os.path.exists(p):
        return {}
    try:
        import tomllib
    except ImportError:  # Python < 3.11
        import tomli as tomllib
    with open(p, "rb") as f:
        return tomllib.load(f)


def divisions(man: dict) -> list[dict]:
    """As faixas divididas entre alunos, num formato só: `[dueto]` (o vocal em dois, lido também
    pelas versões antigas) e `[[divisao]]` (qualquer faixa, em até 4 partes)."""
    out = []
    duet = man.get("dueto") or {}
    for d in ([{"nome": "Voz", "tipo": "voz", **duet}] if duet else []) + list(man.get("divisao") or []):
        files = [os.path.basename(str(f)) for f in d.get("arquivos") or []]
        if len(files) < 2 or not d.get("trechos"):
            continue
        out.append({"origem": os.path.basename(str(d.get("origem", ""))), "nome": d.get("nome") or "",
                    "tipo": _tipo(d.get("tipo", "acompanhamento")), "arquivos": files,
                    "trilhas": [int(t) for t in d.get("trilhas") or []],
                    "ligadas": [int(t) for t in d.get("ligadas") or d.get("trilhas") or []],
                    "trechos": [tuple(t) for t in d["trechos"]],
                    "volume": float(d.get("volume", 1.0)), "atraso_ms": float(d.get("atraso_ms", 0))})
    return out


def join_voices(song: Song, man: dict) -> dict[int, int]:
    """Timbre marcado à mão (`[[timbre]]`) e trilhas juntadas (`[[juncao]]`), pelos números das
    trilhas no arquivo. Devolve {trilha no arquivo: trilha na música}."""
    from ..model import merge_voices
    n = len(song.voices)
    for t in man.get("timbre") or []:
        i = int(t.get("trilha", 0)) - 1
        if 0 <= i < n:
            for note in song.voices[i].notes:
                note.tone = str(t.get("timbre", ""))
    head: dict[int, dict] = {}
    gone: set[int] = set()
    for j in man.get("juncao") or []:
        ids = [int(t) - 1 for t in j.get("trilhas") or [] if 0 < int(t) <= n]
        if len(ids) > 1 and not (set(ids) & (gone | set(head))):
            head[ids[0]] = {"ids": ids, "prefer": int(j.get("prioridade", 0)) - 1, "nome": j.get("nome", "")}
            gone |= set(ids[1:])
    out, where = [], {}
    for i, v in enumerate(song.voices):
        if i in gone:
            continue
        if i in head:
            h = head[i]
            where.update({k: len(out) for k in h["ids"]})
            v = merge_voices([song.voices[k] for k in h["ids"]],
                             h["ids"].index(h["prefer"]) if h["prefer"] in h["ids"] else None, h["nome"])
        where[i] = len(out)
        out.append(v)
    song.voices = out
    return where


def transpose_score(song: Song, semitones: int) -> None:
    """Muda o tom da partitura sem mudar as casas: é a afinação do instrumento que sobe ou desce."""
    for v in song.voices:
        if v.instrument == "bateria":
            continue
        for n in v.notes:
            n.midi += semitones
        if v.tuning:
            v.tuning = tuple(t + semitones for t in v.tuning)


def split_voices(song: Song, stems: list[Stem], divs: list[dict]) -> None:
    """Divide as TRILHAS da partitura como as faixas foram divididas: cada aluno fica só com as
    notas dos seus trechos (o que não foi marcado fica com todos)."""
    from dataclasses import replace
    where: dict[int, list[int]] = {}
    voices: list[Voice] = []
    for i, v in enumerate(song.voices):
        d = next((d for d in divs if i + 1 in d["trilhas"]), None)
        where[i] = []
        for k in range(len(d["arquivos"]) if d else 1):
            where[i].append(len(voices))
            if d is None:
                voices.append(v)
                continue

            def mine(n, bit=1 << k):
                t = n.start + 0.02
                w = next((w for a, b, w in d["trechos"] if a <= t < b), None)
                return w is None or int(w) & bit
            name = (f"Cantor {k + 1}" if d["tipo"] == "voz" and len(d["trilhas"]) == 1 else
                    f"{v.name} · {k + 1}")
            voices.append(replace(v, name=name, notes=[replace(n) for n in v.notes if mine(n)]))
    for st in stems:
        f = os.path.basename(st.path)
        d = next((d for d in divs if f in d["arquivos"]), None)
        if d is not None and d["trilhas"]:
            k = d["arquivos"].index(f)
            idx = [where[t - 1][k] for t in d["trilhas"] if t - 1 in where]
        else:
            old = st.voices or (() if st.voice_idx is None else (st.voice_idx,))
            idx = [j for i in old for j in where.get(i, [])]
        if d is not None and d["tipo"] != "voz":
            st.name = f"{tt(d['nome'])} · {d['arquivos'].index(f) + 1}"
        st.voice_idx = idx[0] if idx else None
        st.voices = tuple(idx) if len(idx) > 1 else ()
    song.voices = voices


def _audio_duration(path: str) -> float:
    try:
        import soundfile as sf
        i = sf.info(path)
        return i.frames / i.samplerate
    except Exception:
        return 0.0


def load_stems(path: str, analyze: bool = True, score: bool = True) -> Song:
    """`score=False`: só as faixas, ignorando a partitura do pacote (ferramenta de sincronia)."""
    folder = extract_zip(path) if path.lower().endswith(".zip") else path
    man = _load_manifest(folder)
    files = sorted(f for f in os.listdir(folder) if not f.startswith("."))
    audio = [f for f in files if f.lower().endswith(AUDIO_EXT)]
    if not audio:
        raise ValueError(tt("Nenhum arquivo de áudio em {0}", folder))

    stems: list[Stem] = []
    if man.get("faixa"):
        for fx in man["faixa"]:
            fp = os.path.join(folder, fx["arquivo"])
            stems.append(Stem(fp, fx.get("nome") or _pretty(os.path.splitext(fx["arquivo"])[0]),
                              _tipo(fx.get("tipo", "acompanhamento")), None, float(fx.get("volume", 1.0)),
                              float(fx.get("atraso_ms", 0)) / 1000.0))
            stems[-1]._parte = fx.get("parte")  # type: ignore[attr-defined]
            stems[-1]._partes = fx.get("partes")  # type: ignore[attr-defined]
        pre = suf = ""
    else:
        bases = [os.path.splitext(f)[0] for f in audio]
        pre, suf = _common_affixes(bases)
        cores = [b[len(pre): len(b) - len(suf) if suf else None] or b for b in bases]
        choir = any(w in _norm(c) for c in cores for w in CHOIR_WORDS)
        pretty = [_pretty(c) for c in cores]
        for i, c in enumerate(cores):            # duas guitarras: cada uma com o nome do seu arquivo
            if [_pretty(k) for k in cores].count(pretty[i]) > 1:
                pretty[i] = c.replace("_", " ").strip(" -.").title() or c
        for f, core, name in zip(audio, cores, pretty):
            if re.search(CLICK_RE, _norm(core)):
                kind = "metronomo"
            else:
                kind = "voz" if _is_vocal(core, choir) else "acompanhamento"
            stems.append(Stem(os.path.join(folder, f), name, kind))
    for st in stems:
        st.duration = _audio_duration(st.path)
    if not man.get("faixa"):  # sem manifesto: voz principal primeiro, depois outras vozes
        prio = lambda st: (st.kind != "voz", not re.search(r"principal|lead|main", _norm(st.name)))
        stems.sort(key=prio)

    pkg_name = os.path.splitext(os.path.basename(os.path.normpath(path)))[0]
    title, artist = _guess_title(pre) if pre else ("", "")
    guessed_from_folder = not title and not man.get("titulo")
    if not title:
        title, artist = _guess_title(pkg_name)
        title = title or pkg_name.replace("_", " ")
    # tom/andamento/afinação no nome (Moises): no nome do zip/pasta ou no sufixo das faixas
    info = parse_moises(pkg_name)[1] or (parse_moises("x" + suf)[1] if suf else {})
    title = man.get("titulo", title)
    artist = man.get("artista", artist)

    # partitura (opcional)
    score_file = man.get("partitura") if score else None
    if not score_file and score:
        cands = [f for f in files if f.lower().endswith(SCORE_EXT)
                 and (not f.lower().endswith(".txt") or _is_ultrastar(os.path.join(folder, f)))]
        score_file = cands[0] if cands else None

    if score_file:
        from . import load_song
        song = load_song(os.path.join(folder, score_file))
        song.audio_path = None
        if man.get("nota"):      # correções de notas feitas na ferramenta de sincronia
            from ..model import apply_note_edits
            apply_note_edits(song, man["nota"])
        where = join_voices(song, man)
        up = int((man.get("sincronia") or {}).get("transpor", 0))
        if up:                                 # a gravação está noutro tom
            transpose_score(song, up)
        sync = (man.get("sincronia") or {}).get("pontos")
        if sync:
            from ..model import TimeMap
            TimeMap(sync).apply(song)    # partitura → tempo da gravação
            end = max((st.offset + st.duration for st in stems), default=0.0)
            if end > 1:                  # a gravação acaba antes (fade de um vídeo): idem as notas
                for v in song.voices:
                    v.notes = [n for n in v.notes if n.start < end - 0.05]
                song.beats = [b for b in song.beats if b[0] < end]
                song.sections = [x for x in song.sections if x[0] < end]
        names = [_norm(v.name) for v in song.voices]
        for st in stems:
            parte = getattr(st, "_parte", None)
            if isinstance(parte, int) and not isinstance(parte, bool):
                # qualquer faixa (não só de voz) pode dizer a que trilha corresponde:
                # ex.: a faixa de guitarra abaixa quando você toca a trilha de guitarra
                st.voice_idx = where.get(parte - 1)
                st.voices = tuple(dict.fromkeys(where[p - 1] for p in getattr(st, "_partes", None) or ()
                                                if isinstance(p, int) and p - 1 in where))
                continue
            if st.kind != "voz":
                continue
            target = _norm(str(parte) if parte else st.name)
            best = difflib.get_close_matches(target, names, n=1, cutoff=0.3)
            if best:
                st.voice_idx = names.index(best[0])
            elif len(song.voices) == 1:
                st.voice_idx = 0
    else:
        song = Song(title=title, artist=artist)
        for st in stems:
            if st.kind != "voz":
                continue
            v = Voice(name=st.name)
            if analyze:
                notes, t, m, _tun = _analysis_cached(st.path, None, 0)
                for n in notes:
                    n.start += st.offset; n.end += st.offset
                v.notes, v.curve_t, v.curve_m = notes, t + st.offset, m
            st.voice_idx = len(song.voices)
            song.voices.append(v)
        if analyze:
            song.beats = _beats_cached(stems)
    song.title = man.get("titulo", song.title if score_file else title)
    song.artist = man.get("artista", song.artist or artist)
    song.stems = stems
    if info:
        song.key = song.key or info["key"]
        song.bpm = song.bpm or info["bpm"]
        song.a4_hz = song.a4_hz or info["hz"]
    divs = divisions(man)
    if score_file:                       # a divisão fala das trilhas do arquivo; algumas se juntaram
        for d in divs:
            d["trilhas"] = list(dict.fromkeys(where[t - 1] + 1 for t in d["trilhas"] if t - 1 in where))
    split_voices(song, stems, divs)
    duet = next((d for d in divs if d["tipo"] == "voz"), None)
    if duet:
        # vocal dividido entre cantores (Preparar música): quem canta cada trecho e a voz de
        # cada um — a letra é colorida por cantor. Chave = 1, 2, 4, 8 (ver paint_segments)
        vmap = {}
        for k, f in enumerate(duet["arquivos"]):
            st = next((x for x in stems if os.path.basename(x.path) == f), None)
            if st is not None and st.voice_idx is not None:
                vmap[1 << k] = st.voice_idx
        song._duet = {"trechos": [tuple(t) for t in duet["trechos"]],  # type: ignore[attr-defined]
                      "voices": vmap}
    song._title_from_folder = guessed_from_folder  # type: ignore[attr-defined]
    # título/artista adivinhados do nome do arquivo (a ordem pode estar trocada):
    # os metadados da letra .lrc ([ti:]/[ar:]), se houver, têm preferência
    song._title_guessed = not score_file and not man.get("titulo")  # type: ignore[attr-defined]
    if man.get("letra"):
        song._lrc_hint = os.path.join(folder, man["letra"])  # type: ignore[attr-defined]
    elif folder != path:  # zip extraído: procura o .lrc na pasta extraída
        from ..lyrics import find_lrc
        song._lrc_hint = find_lrc(folder)  # type: ignore[attr-defined]
    return song
