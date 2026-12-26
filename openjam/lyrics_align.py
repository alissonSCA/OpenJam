"""Acha sozinho o deslocamento da letra .lrc comparando-a com as notas da voz.

Duas etapas:
  1. GROSSA — o início de cada linha da letra × o início de cada frase cantada (nota que
     vem depois de um silêncio). Procura em ±8 s. Usar frases (e não notas) evita os
     "falsos encaixes" de músicas muito regulares, em que deslocar uma batida inteira
     também faz muitas palavras caírem em cima de alguma nota.
  2. FINA — perto do resultado (±0,3 s), o início de cada PALAVRA (letra com tempo por
     palavra) ou de cada linha × o início de cada nota.

A confiança compara o melhor encaixe com o segundo melhor longe dele (>0,4 s): um pico
único e alto = alta; dois picos parecidos = baixa (melhor ajustar ouvindo).

As notas vêm da partitura (MIDI, MusicXML, UltraStar) ou da voz extraída das faixas
separadas — qualquer `Song` serve.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
from .i18n import decimal_mark, tt

COARSE_RANGE = 8.0      # s
COARSE_STEP = 0.02
COARSE_TOL = 0.15       # linha × frase
FINE_RANGE = 0.30
FINE_STEP = 0.005
FINE_TOL = 0.06         # palavra × nota
PHRASE_GAP = 0.35       # silêncio que separa frases cantadas
MIN_LINES = 4


@dataclass
class Alignment:
    shift: float          # segundos a SOMAR aos tempos da letra (positivo = letra mais tarde)
    confidence: str       # "alta", "média" ou "baixa"
    match: float          # fração das linhas que caem num início de frase (com o ajuste)
    match_before: float   # ... sem o ajuste
    voice: str = ""       # voz usada como referência

    @property
    def offset_delta_ms(self) -> int:
        """Quanto somar ao [offset:] do LRC (lá, positivo = letra mais CEDO)."""
        return int(round(-self.shift * 1000))

    def describe(self) -> str:
        if abs(self.shift) < 0.005:
            return tt("a letra já está no lugar")
        return (tt("{0:.2f} s mais {1}", abs(self.shift), tt("tarde") if self.shift > 0 else tt("cedo"))
                .replace(".", decimal_mark()))


def _match(events: np.ndarray, ref: np.ndarray, lags: np.ndarray, tol: float) -> np.ndarray:
    """Para cada deslocamento, fração dos eventos a menos de `tol` de algum ponto de `ref`."""
    out = np.empty(len(lags))
    n = len(ref)
    for k, lag in enumerate(lags):
        e = events + lag
        i = np.clip(np.searchsorted(ref, e), 1, n - 1)
        d = np.minimum(np.abs(e - ref[i - 1]), np.abs(ref[i] - e))
        out[k] = np.mean(d < tol)
    return out


def _median_residual(events: np.ndarray, ref: np.ndarray, tol: float) -> float:
    i = np.clip(np.searchsorted(ref, events), 1, len(ref) - 1)
    left, right = ref[i - 1] - events, ref[i] - events
    d = np.where(np.abs(left) <= np.abs(right), left, right)
    d = d[np.abs(d) < tol]
    return float(np.median(d)) if len(d) else 0.0


def _phrase_starts(notes) -> np.ndarray:
    st = np.array([n.start for n in notes])
    en = np.array([n.end for n in notes])
    keep = np.r_[True, st[1:] - en[:-1] >= PHRASE_GAP]
    return st[keep]


def estimate(lines, song, voice_idx: Optional[int] = None,
             max_range: float = COARSE_RANGE) -> Optional[Alignment]:
    """Deslocamento da letra (`lines`: LyricLine, já com o offset atual) em relação às notas
    da voz. Sem voz escolhida, tenta todas e fica com a mais confiável. None se não dá
    para estimar (sem notas, ou letra curta demais). `max_range`: até quantos segundos
    procurar (a ferramenta de sincronia usa ±60 s: vídeos costumam ter introdução)."""
    lines = [ln for ln in lines if ln.text.strip()]
    if len(lines) < MIN_LINES:
        return None
    idxs = [voice_idx] if voice_idx is not None else range(len(song.voices))
    best = None
    rank = {"alta": 2, "média": 1, "baixa": 0}
    for vi in idxs:
        v = song.voices[vi]
        notes = sorted((n for n in v.notes if n.end > n.start), key=lambda n: n.start)
        if len(notes) < 2 * MIN_LINES:
            continue
        a = _estimate_voice(lines, notes, max_range)
        if a is None:
            continue
        a.voice = v.name
        if best is None or (rank[a.confidence], a.match) > (rank[best.confidence], best.match):
            best = a
    return best


def _estimate_voice(lines, notes, max_range: float = COARSE_RANGE) -> Optional[Alignment]:
    starts = np.array(sorted(ln.start for ln in lines))
    phrases = _phrase_starts(notes)
    onsets = np.array([n.start for n in notes])
    if len(phrases) < 2 or len(onsets) < 2:
        return None
    # 1) grossa: linhas × frases
    lags = np.arange(-max_range, max_range + 1e-9, COARSE_STEP)
    sc = _match(starts, phrases, lags, COARSE_TOL)
    # suaviza um pouco (±1 passo) para não premiar picos de um ponto só
    sc_s = np.convolve(sc, np.ones(3) / 3, mode="same")
    i = int(np.argmax(sc_s))
    coarse, top = float(lags[i]), float(sc_s[i])
    far = np.abs(lags - coarse) > 0.4
    second = float(sc_s[far].max()) if far.any() else 0.0
    # 2) fina: palavras (ou linhas) × inícios de nota
    words = np.array(sorted(w.start for ln in lines for w in ln.words))
    events = words if len(words) >= 2 * MIN_LINES else starts
    fl = np.arange(coarse - FINE_RANGE, coarse + FINE_RANGE + 1e-9, FINE_STEP)
    fs = _match(events, onsets, fl, FINE_TOL)
    fs = np.convolve(fs, np.ones(5) / 5, mode="same")
    shift = float(fl[int(np.argmax(fs))])
    # com tolerância de 60 ms há uma faixa inteira de deslocamentos "igualmente bons":
    # centraliza pela mediana da diferença palavra → nota mais próxima
    shift += _median_residual(events + shift, onsets, FINE_TOL)
    # confiança
    if top >= 0.2 and second <= 0.75 * top:
        conf = "alta"
    elif top >= 0.12 and second <= 0.9 * top:
        conf = "média"
    else:
        conf = "baixa"
    before = float(_match(starts, phrases, np.array([0.0]), COARSE_TOL)[0])
    after = float(_match(starts, phrases, np.array([shift]), COARSE_TOL)[0])
    return Alignment(round(shift, 3), conf, after, before)
