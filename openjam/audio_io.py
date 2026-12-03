"""Entrada de áudio (microfone ou arquivo simulado) e síntese da voz-guia."""
from __future__ import annotations

import threading
import time
from typing import Optional

import numpy as np

from .model import Song, Voice
from .pitch import midi_to_hz


class Clock:
    """Relógio da música com pausa. Tempo em segundos."""

    def __init__(self):
        self._start = None
        self._acc = 0.0
        self.running = False

    def play(self):
        if not self.running:
            self._start = time.perf_counter()
            self.running = True

    def pause(self):
        if self.running:
            self._acc += time.perf_counter() - self._start
            self.running = False

    def reset(self, t: float = 0.0):
        self._acc = t
        self._start = time.perf_counter()

    def now(self) -> float:
        return self._acc + (time.perf_counter() - self._start if self.running else 0.0)


class RingBuffer:
    def __init__(self, size: int):
        self.buf = np.zeros(size, np.float32)
        self.pos = 0
        self.lock = threading.Lock()

    def write(self, x: np.ndarray) -> None:
        with self.lock:
            n = len(x)
            if n >= len(self.buf):
                self.buf[:] = x[-len(self.buf):]
                self.pos = 0
                return
            end = self.pos + n
            if end <= len(self.buf):
                self.buf[self.pos:end] = x
            else:
                k = len(self.buf) - self.pos
                self.buf[self.pos:] = x[:k]
                self.buf[: n - k] = x[k:]
            self.pos = end % len(self.buf)

    def latest(self, n: int) -> np.ndarray:
        with self.lock:
            return np.roll(self.buf, -self.pos)[-n:].copy()


class MicInput:
    """Captura do microfone via sounddevice (PortAudio)."""

    def __init__(self, sample_rate: int = 44100, device=None, block: int = 512):
        import sounddevice as sd
        self.sr = sample_rate
        self.ring = RingBuffer(sample_rate)  # 1 s de histórico
        self.level = 0.0

        def cb(indata, frames, t, status):
            x = indata[:, 0]
            self.ring.write(x)
            self.level = float(np.sqrt(np.mean(x * x)))

        self.stream = sd.InputStream(samplerate=sample_rate, channels=1, dtype="float32",
                                     blocksize=block, device=device, callback=cb)

    def start(self):
        self.stream.start()

    def stop(self):
        self.stream.stop(); self.stream.close()

    def latest(self, n: int, t: Optional[float] = None) -> np.ndarray:
        return self.ring.latest(n)


class FileInput:
    """Simula um microfone tocando um sinal pré-gravado, sincronizado ao relógio.
    Útil para testes, demonstrações e para avaliar uma gravação já feita."""

    def __init__(self, signal: np.ndarray, sample_rate: int):
        self.sig = signal.astype(np.float32)
        self.sr = sample_rate
        self.level = 0.0

    def start(self):
        pass

    def stop(self):
        pass

    def latest(self, n: int, t: Optional[float] = None) -> np.ndarray:
        end = int((t or 0.0) * self.sr)
        start = end - n
        if end <= 0 or start >= len(self.sig):
            return np.zeros(n, np.float32)
        out = np.zeros(n, np.float32)
        s0, e0 = max(0, start), min(len(self.sig), end)
        out[s0 - start: e0 - start] = self.sig[s0:e0]
        self.level = float(np.sqrt(np.mean(out * out)))
        return out


def synth_voice(voice: Voice, duration: float, sr: int = 44100, amp: float = 0.18,
                vibrato: float = 0.0, timbre: str = "soft") -> np.ndarray:
    """Renderiza uma voz como tom-guia (seno + harmônicos suaves com envelope)."""
    out = np.zeros(int((duration + 0.5) * sr), np.float32)
    for n in voice.notes:
        i0, i1 = int(n.start * sr), int(n.end * sr)
        if i1 <= i0:
            continue
        t = np.arange(i1 - i0) / sr
        f = midi_to_hz(n.midi)
        ph = 2 * np.pi * f * t
        if vibrato:
            ph += vibrato * np.sin(2 * np.pi * 5.5 * t)
        if timbre == "soft":
            w = np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph)
        else:
            w = np.sin(ph)
        att, rel = min(0.02, n.duration / 4), min(0.06, n.duration / 3)
        env = np.ones_like(t)
        a, r = int(att * sr), int(rel * sr)
        if a: env[:a] = np.linspace(0, 1, a)
        if r: env[-r:] = np.minimum(env[-r:], np.linspace(1, 0, r))
        seg = (amp * w * env).astype(np.float32)
        end = min(len(out), i1)
        out[i0:end] += seg[: end - i0]
    return out


def render_guide(song: Song, voice_idx: list[int], sr: int = 44100) -> np.ndarray:
    mix = None
    for i in voice_idx:
        s = synth_voice(song.voices[i], song.duration, sr)
        mix = s if mix is None else mix + s
    if mix is None:
        return np.zeros(sr, np.float32)
    peak = float(np.max(np.abs(mix))) or 1.0
    return (mix / max(1.0, peak / 0.9)).astype(np.float32)
