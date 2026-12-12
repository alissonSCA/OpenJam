"""Acompanhamento sintetizado (backing track) para os exercícios — só NumPy.

Uma progressão de acordes (um por compasso) vira bateria + baixo + teclado num estilo:

  rock     colcheias no baixo, bumbo no 1 e 3, caixa no 2 e 4, acordes em mínimas
  pop      baixo e teclado sincopados, chimbal em colcheias
  balada   bumbo/caixa leves, baixo em mínimas (tônica e quinta), acorde longo
  blues    baixo "boogie" (1-3-5-6), shuffle reto em colcheias
  funk     chimbal em semicolcheias, notas-fantasma na caixa, acordes curtos ("stabs")
  piano    só acorde + baixo, sem bateria — para o canto (dá o tom sem atrapalhar)

Antes do primeiro compasso há 4 batidas de contagem (baqueta). `click_track` gera a
faixa de metrônomo (tecla M no app). Tudo em float32 mono, na taxa pedida.
"""
from __future__ import annotations

import re
from typing import Optional

import numpy as np

from .pitch import midi_to_hz

# intervalos de cada tipo de acorde (semitons a partir da fundamental)
QUALITIES = {
    "": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10),
    "maj7": (0, 4, 7, 11), "dim": (0, 3, 6), "sus4": (0, 5, 7), "5": (0, 7),
}
_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NAMES_EN = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]


def parse_chord(name: str) -> tuple[int, str]:
    """'Am' → (9, 'm'); 'F#m7' → (6, 'm7'); 'Bb' → (10, '')."""
    m = re.fullmatch(r"([A-G])([#b]?)(.*)", name.strip())
    if not m or m.group(3) not in QUALITIES:
        raise ValueError(f"acorde desconhecido: {name!r}")
    pc = _PC[m.group(1)] + {"#": 1, "b": -1, "": 0}[m.group(2)]
    return pc % 12, m.group(3)


def transpose_chord(name: str, semitones: int) -> str:
    pc, q = parse_chord(name)
    return _NAMES_EN[(pc + semitones) % 12] + q


def chord_label(name: str) -> str:
    """Cifra para mostrar: igual à americana, mas com ♭/♯ bonitos."""
    return name.replace("b", "♭").replace("#", "♯") if len(name) > 1 else name


# ------------------------------------------------------------------ timbres
def _t(dur: float, sr: int) -> np.ndarray:
    return np.arange(max(1, int(dur * sr))) / sr


def _fade(x: np.ndarray, sr: int, secs: float = 0.015) -> np.ndarray:
    n = min(len(x), int(secs * sr))
    if n:
        x[-n:] *= np.linspace(1, 0, n)
    return x


def kick(sr: int) -> np.ndarray:
    t = _t(0.35, sr)
    f = 45 + 85 * np.exp(-t / 0.03)                     # o "tum": tom que cai rápido
    ph = 2 * np.pi * np.cumsum(f) / sr
    return (np.sin(ph) * np.exp(-t / 0.12)).astype(np.float32)


def snare(sr: int, rng: np.random.Generator) -> np.ndarray:
    t = _t(0.25, sr)
    noise = rng.standard_normal(len(t))
    noise = np.diff(noise, prepend=0) * 0.6             # tira o grave do ruído (esteira)
    body = np.sin(2 * np.pi * 185 * t) * np.exp(-t / 0.04)
    return (0.55 * noise * np.exp(-t / 0.07) + 0.6 * body).astype(np.float32)


def hihat(sr: int, rng: np.random.Generator, open_: bool = False) -> np.ndarray:
    t = _t(0.25 if open_ else 0.06, sr)
    x = rng.standard_normal(len(t))
    x = np.diff(np.diff(x, prepend=0), prepend=0) / 4   # só agudos
    return (x * np.exp(-t / (0.08 if open_ else 0.018))).astype(np.float32)


def stick(sr: int, accent: bool = False) -> np.ndarray:
    """Baqueta da contagem: um 'toc' de madeira."""
    t = _t(0.05, sr)
    f = 2400 if accent else 1900
    return (np.sin(2 * np.pi * f * t) * np.exp(-t / 0.012)).astype(np.float32)


def bass_note(midi: float, dur: float, sr: int) -> np.ndarray:
    t = _t(dur, sr)
    f = midi_to_hz(midi)
    x = sum(np.sin(2 * np.pi * k * f * t) / k ** 1.6 * np.exp(-t * (1.2 + 0.9 * k))
            for k in range(1, 6))
    x = x * np.minimum(1.0, t / 0.004)
    return _fade(x.astype(np.float32), sr)


def keys_note(midi: float, dur: float, sr: int, soft: bool = False) -> np.ndarray:
    """Piano elétrico simples: harmônicos que decaem, os agudos antes."""
    t = _t(dur, sr)
    f = midi_to_hz(midi)
    att = 0.04 if soft else 0.003
    amps = (1.0, 0.45, 0.18, 0.08)
    x = sum(a * np.sin(2 * np.pi * (k + 1) * f * t) * np.exp(-t * (0.7 + 1.4 * k))
            for k, a in enumerate(amps))
    x = x * np.minimum(1.0, t / att)
    return _fade(x.astype(np.float32), sr, 0.04)


# ------------------------------------------------------------------ estilos
# posições em tempos dentro do compasso 4/4: (tempo, volume)
_DRUMS = {
    "rock": {"kick": [(0, 1), (2, 1), (2.5, .7)], "snare": [(1, 1), (3, 1)],
             "hat": [(i / 2, .8 if i % 2 == 0 else .5) for i in range(8)]},
    "pop": {"kick": [(0, 1), (1.5, .7), (2, 1)], "snare": [(1, .9), (3, .9)],
            "hat": [(i / 2, .7 if i % 2 == 0 else .45) for i in range(8)]},
    "balada": {"kick": [(0, .8), (2.5, .5)], "snare": [(1, .45), (3, .45)],
               "hat": [(i, .5) for i in range(4)]},
    "blues": {"kick": [(0, 1), (2, 1)], "snare": [(1, .9), (3, .9)],
              "hat": [(i / 2, .7 if i % 2 == 0 else .45) for i in range(8)]},
    "funk": {"kick": [(0, 1), (0.75, .6), (2.5, .9)],
             "snare": [(1, 1), (1.75, .25), (3, 1), (3.25, .25)],
             "hat": [(i / 4, .55 if i % 2 == 0 else .3) for i in range(16)]},
    "piano": {},
}
# baixo: (tempo, semitons acima da fundamental, duração em tempos)
_BASS = {
    "rock": [(i / 2, 0, 0.45) for i in range(8)],
    "pop": [(0, 0, 1.4), (1.5, 0, 0.45), (2, 0, 0.9), (3, 7, 0.9)],
    "balada": [(0, 0, 1.9), (2, 7, 1.9)],
    "blues": [(0, 0, .9), (1, "3", .9), (2, 7, .9), (3, 9, .9)],
    "funk": [(0, 0, .4), (0.75, 0, .2), (1.5, 12, .2), (2.5, 0, .4), (3.25, 10, .2), (3.5, 7, .4)],
    "piano": [(0, 0, 3.9)],
}
# acordes: (tempo, duração em tempos)
_KEYS = {
    "rock": [(0, 1.9), (2, 1.9)],
    "pop": [(0, 1.4), (1.5, 0.9), (2.5, 1.4)],
    "balada": [(0, 3.9)],
    "blues": [(0, 1.4), (1.5, 0.4), (2.5, 1.4)],
    "funk": [(0.5, .2), (1.75, .2), (2.5, .2), (3.75, .2)],
    "piano": [(0, 3.9)],
}


def _voicing(pc: int, q: str, low: int = 52) -> list[int]:
    """Acorde em posição fechada a partir da primeira fundamental ≥ `low` (região média)."""
    root = low + (pc - low) % 12
    if root > low + 7:                     # nunca agudo demais: desce uma oitava
        root -= 12
    return [root + i for i in QUALITIES[q]]


def _place(out: np.ndarray, x: np.ndarray, t: float, sr: int, gain: float) -> None:
    i0 = int(round(t * sr))
    if i0 >= len(out) or i0 < 0:
        return
    n = min(len(x), len(out) - i0)
    out[i0:i0 + n] += gain * x[:n]


def render_backing(chords: list[str], bpm: float, start: float, style: str = "rock",
                   sr: int = 44100, count_in: int = 4, tail: float = 2.5,
                   seed: int = 7, with_drums: bool = True) -> np.ndarray:
    """Bateria + baixo + teclado. `chords`: uma cifra por compasso (4/4), o 1º compasso
    começa em `start` (s); as `count_in` batidas anteriores são de baqueta. No estilo
    "piano" a contagem também soa o 1º acorde (o cantor ouve o tom antes de entrar)."""
    if style not in _DRUMS:
        raise ValueError(f"estilo desconhecido: {style}")
    spb = 60.0 / bpm
    bar = 4 * spb
    total = start + len(chords) * bar + tail
    drums = np.zeros(int(total * sr), np.float32)
    bass = np.zeros_like(drums)
    keys = np.zeros_like(drums)
    rng = np.random.default_rng(seed)
    k_, sn = kick(sr), [snare(sr, rng) for _ in range(4)]
    hh = [hihat(sr, rng) for _ in range(4)]

    for i in range(count_in):              # contagem: 1 2 3 4
        _place(drums, stick(sr, i == 0), start - (count_in - i) * spb, sr, 0.5)
    if style == "piano" and chords and count_in:
        pc, q = parse_chord(chords[0])
        for m in _voicing(pc, q, 55):
            _place(keys, keys_note(m, count_in * spb, sr, soft=True), start - count_in * spb,
                   sr, 0.32)

    pat = _DRUMS[style] if with_drums else {}   # sem bateria: exercício de bateria (você toca)
    last = len(chords) - 1
    for b, name in enumerate(chords):
        t0 = start + b * bar
        pc, q = parse_chord(name)
        final = b == last
        if final:                          # último compasso: um acorde só, deixando soar
            if pat:
                _place(drums, k_, t0, sr, 0.9)
            if pat:
                _place(drums, hihat(sr, rng, open_=True), t0, sr, 0.5)
            _place(bass, bass_note(36 + (pc - 36) % 12, 3.5 * spb, sr), t0, sr, 0.7)
            for m in _voicing(pc, q, 55 if style == "piano" else 52):
                _place(keys, keys_note(m, 3.9 * spb, sr), t0, sr, 0.3)
            continue
        for pos, v in pat.get("kick", []):
            _place(drums, k_, t0 + pos * spb, sr, 0.9 * v)
        for j, (pos, v) in enumerate(pat.get("snare", [])):
            _place(drums, sn[j % 4], t0 + pos * spb, sr, 0.55 * v)
        for j, (pos, v) in enumerate(pat.get("hat", [])):
            _place(drums, hh[j % 4], t0 + pos * spb, sr, 0.35 * v)
        broot = 33 + (pc - 33) % 12        # Lá1 … Sol#2
        for pos, iv, dur in _BASS[style]:
            if iv == "3":                  # terça do boogie: menor em acorde menor
                iv = 3 if q.startswith("m") and not q.startswith("maj") else 4
            _place(bass, bass_note(broot + iv, dur * spb, sr), t0 + pos * spb, sr, 0.7)
        voicing = _voicing(pc, q, 55 if style == "piano" else 52)
        for pos, dur in _KEYS[style]:
            for m in voicing:
                _place(keys, keys_note(m, dur * spb, sr, soft=style in ("balada", "piano")),
                       t0 + pos * spb, sr, 0.26 if style != "funk" else 0.22)

    mix = 0.8 * drums + 0.9 * bass + keys
    peak = float(np.max(np.abs(mix))) or 1.0
    return (mix * (0.85 / peak)).astype(np.float32)


def click_track(bpm: float, start: float, bars: int, sr: int = 44100,
                since: Optional[float] = None) -> np.ndarray:
    """Metrônomo: clique agudo no 1 do compasso, mais grave nos outros tempos."""
    spb = 60.0 / bpm
    since = start - 4 * spb if since is None else since
    total = start + bars * 4 * spb + 1.0
    out = np.zeros(int(total * sr), np.float32)
    t = _t(0.03, sr)
    hi = (np.sin(2 * np.pi * 1500 * t) * np.exp(-t / 0.008)).astype(np.float32)
    lo = (np.sin(2 * np.pi * 1000 * t) * np.exp(-t / 0.008)).astype(np.float32)
    k = 0
    while True:
        tb = start + (k - int(round((start - since) / spb))) * spb
        if tb > start + bars * 4 * spb - 1e-6:
            break
        beat_idx = int(round((tb - start) / spb))
        _place(out, hi if beat_idx % 4 == 0 else lo, tb, sr, 0.6)
        k += 1
    return out
