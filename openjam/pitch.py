"""Detecção de altura (pitch) monofônica com o algoritmo YIN.

Referência: de Cheveigné & Kawahara (2002), "YIN, a fundamental frequency
estimator for speech and music". Implementação vetorizada em NumPy (FFT),
rápida o bastante para tempo real em Python puro.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np
from .i18n import NoteNames

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# nomes para mostrar, no idioma da interface (Dó Ré Mi / Do Re Mi / C D E)
NOTE_NAMES_PT = NoteNames(["Dó", "Dó#", "Ré", "Ré#", "Mi", "Fá", "Fá#", "Sol", "Sol#", "Lá", "Lá#",
                          "Si"])


def hz_to_midi(hz: float) -> float:
    return 69.0 + 12.0 * math.log2(hz / 440.0)


def midi_to_hz(m: float) -> float:
    return 440.0 * 2.0 ** ((m - 69.0) / 12.0)


def midi_to_name(m: float, pt: bool = False) -> str:
    r = int(round(m))
    names = NOTE_NAMES_PT if pt else NOTE_NAMES
    return f"{names[r % 12]}{r // 12 - 1}"


@dataclass
class PitchResult:
    hz: Optional[float]      # None = silêncio / sem altura definida
    confidence: float        # 0..1 (1 - aperiodicidade do YIN)
    rms: float               # volume do quadro

    @property
    def midi(self) -> Optional[float]:
        return hz_to_midi(self.hz) if self.hz else None


class YinDetector:
    """Detector YIN. Faixa padrão cobre baixo profundo a soprano (~60–1100 Hz)."""

    def __init__(self, sample_rate: int = 44100, fmin: float = 60.0,
                 fmax: float = 1100.0, threshold: float = 0.15,
                 min_rms: float = 0.01):
        self.sr = sample_rate
        self.tau_min = max(2, int(sample_rate / fmax))
        self.tau_max = int(sample_rate / fmin)
        self.threshold = threshold
        self.min_rms = min_rms

    @property
    def min_frame(self) -> int:
        """Tamanho mínimo do quadro para enxergar fmin."""
        return 2 * self.tau_max

    def _difference(self, x: np.ndarray, w: int) -> np.ndarray:
        # d(tau) = sum_{j<w} (x[j] - x[j+tau])^2 = e0 + e_tau - 2*cc(tau)
        size = 1 << (len(x) + w).bit_length()
        fx = np.fft.rfft(x, size)
        cs = np.concatenate(([0.0], np.cumsum(x * x)))
        taus = np.arange(self.tau_max + 1)
        e0 = cs[w]                       # energia de x[0:w]
        et = cs[taus + w] - cs[taus]     # energia de x[tau:tau+w]
        a = np.fft.rfft(x[:w], size)     # correlação cruzada janela × sinal
        cc = np.fft.irfft(np.conj(a) * fx, size)[: self.tau_max + 1]
        return e0 + et - 2.0 * cc

    def detect(self, frame: np.ndarray) -> PitchResult:
        x = np.asarray(frame, dtype=np.float64)
        if x.ndim > 1:
            x = x.mean(axis=1)
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        if rms < self.min_rms or len(x) < self.min_frame:
            return PitchResult(None, 0.0, rms)
        x = x - x.mean()
        w = len(x) - self.tau_max
        d = self._difference(x, w)
        # Diferença média cumulativa normalizada (CMND)
        cmnd = np.ones_like(d)
        cums = np.cumsum(d[1:])
        cmnd[1:] = d[1:] * np.arange(1, len(d)) / np.maximum(cums, 1e-12)

        tau = None
        seg = cmnd[self.tau_min:]
        below = np.nonzero(seg < self.threshold)[0]
        if len(below):
            t = below[0] + self.tau_min
            # desce até o mínimo local
            while t + 1 < len(cmnd) and cmnd[t + 1] < cmnd[t]:
                t += 1
            tau = t
        else:
            t = int(np.argmin(seg)) + self.tau_min
            if cmnd[t] < 0.35:      # aceita, mas com baixa confiança
                tau = t
        if tau is None:
            return PitchResult(None, 0.0, rms)

        # Interpolação parabólica para precisão sub-amostra
        if 1 <= tau < len(cmnd) - 1:
            a, b, c = cmnd[tau - 1], cmnd[tau], cmnd[tau + 1]
            den = a - 2 * b + c
            shift = 0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0
        else:
            shift = 0.0
        hz = self.sr / (tau + shift)
        conf = float(max(0.0, min(1.0, 1.0 - cmnd[tau])))
        return PitchResult(hz, conf, rms)


def track_pitch(signal: np.ndarray, sr: int, frame: int = 2048, hop: int = 512,
                detector: Optional[YinDetector] = None):
    """Analisa um sinal inteiro. Retorna lista de (tempo_central_s, PitchResult)."""
    det = detector or YinDetector(sr)
    out = []
    for i in range(0, max(1, len(signal) - frame), hop):
        r = det.detect(signal[i:i + frame])
        out.append(((i + frame / 2) / sr, r))
    return out
