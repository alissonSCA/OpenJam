"""Motor de áudio multitrack.

Mistura em tempo real várias faixas (vozes separadas, acompanhamento, voz-guia
sintetizada), cada uma com volume próprio. O relógio da música É a posição de
reprodução do áudio, então a tela nunca escorrega em relação ao que se ouve.

Back-ends:
  * "sounddevice": saída real via PortAudio (padrão);
  * "null": sem som, relógio de parede — testes, máquinas sem placa de som.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class Track:
    name: str
    data: np.ndarray            # int16 (n, 2) na taxa do motor (economiza memória)
    gain: float = 1.0
    muted: bool = False
    kind: str = "acompanhamento"  # "voz" | "acompanhamento" | "guia"
    voice_idx: Optional[int] = None
    voices: tuple = ()          # todas as vozes desta faixa (ex.: guitarra 1 e 2 na mesma)

    def plays(self, vi: int) -> bool:
        return vi == self.voice_idx or vi in self.voices

    @property
    def effective_gain(self) -> float:
        return 0.0 if self.muted else self.gain


def to_stereo(x: np.ndarray) -> np.ndarray:
    """Converte para int16 estéreo contíguo."""
    x = np.asarray(x)
    if x.dtype != np.int16:
        x = (np.clip(x, -1.0, 1.0) * 32767).astype(np.int16)
    if x.ndim == 1:
        x = x[:, None]
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    return np.ascontiguousarray(x[:, :2])


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Reamostragem linear simples (suficiente para playback de estudo)."""
    if sr_in == sr_out:
        return x
    n_out = int(round(len(x) * sr_out / sr_in))
    t_in = np.arange(len(x)) / sr_in
    t_out = np.arange(n_out) / sr_out
    if x.ndim == 1:
        return np.interp(t_out, t_in, x).astype(np.float32)
    return np.stack([np.interp(t_out, t_in, x[:, c]) for c in range(x.shape[1])], 1).astype(np.float32)


class AudioEngine:
    def __init__(self, sample_rate: int = 44100, backend: str = "sounddevice",
                 device=None, blocksize: int = 512):
        self.sr = sample_rate
        self.tracks: list[Track] = []
        self.master = 1.0
        self.running = False
        self._pos = 0                     # posição em amostras
        self._lock = threading.Lock()
        self._last_cb = time.perf_counter()
        self._wall_start = 0.0
        self.output_latency = 0.0
        self.stream = None
        self.backend = backend
        self.loop: Optional[tuple[int, int]] = None   # (início, fim) em amostras: repete sem emenda
        self.sfx: list[list] = []         # efeitos avulsos (fanfarra do recorde): [áudio, pos]
        if backend == "sounddevice":
            try:
                import sounddevice as sd
                self.stream = sd.OutputStream(samplerate=sample_rate, channels=2, dtype="float32",
                                              blocksize=blocksize, device=device,
                                              callback=self._callback)
                self.stream.start()
                self.output_latency = float(self.stream.latency or 0.0)
            except Exception as e:  # sem PortAudio / sem placa
                print("Warning: no audio output, continuing without sound:", e)
                self.backend = "null"

    # --------------------------------------------------------------- faixas
    def add(self, track: Track) -> Track:
        track.data = to_stereo(track.data)
        with self._lock:
            self.tracks.append(track)
        return track

    def remove_kind(self, kind: str) -> None:
        with self._lock:
            self.tracks = [t for t in self.tracks if t.kind != kind]

    def get(self, name: str) -> Optional[Track]:
        return next((t for t in self.tracks if t.name == name), None)

    @property
    def duration(self) -> float:
        return max((len(t.data) for t in self.tracks), default=0) / self.sr

    # ------------------------------------------------------------- callback
    def play_sfx(self, x: np.ndarray, gain: float = 1.0) -> None:
        """Toca um som avulso (mono ou estéreo, float −1..1) por cima de tudo, mesmo com a
        música parada — não mexe no relógio."""
        x = np.asarray(x, np.float32)
        if x.ndim == 1:
            x = np.repeat(x[:, None], 2, axis=1)
        with self._lock:
            self.sfx.append([x * gain, 0])

    def _mix_sfx(self, mix: np.ndarray, frames: int) -> None:
        keep = []
        for item in self.sfx:
            x, p = item
            seg = x[p:p + frames]
            mix[: len(seg)] += seg
            item[1] = p + frames
            if item[1] < len(x):
                keep.append(item)
        self.sfx = keep

    def _callback(self, out, frames, t, status):
        with self._lock:
            if not self.running:
                if self.sfx:
                    mix = np.zeros((frames, 2), np.float32)
                    self._mix_sfx(mix, frames)
                    np.clip(mix, -1.0, 1.0, out=mix)
                    out[:] = mix
                else:
                    out.fill(0)
                return
            p = self._pos
            mix = np.zeros((frames, 2), np.float32)
            done = 0
            while done < frames:                 # com repetição, o bloco pode cruzar a emenda
                n = frames - done
                if self.loop is not None and p < self.loop[1]:
                    n = min(n, self.loop[1] - p)
                for tr in self.tracks:
                    g = tr.effective_gain
                    if g <= 0 or p >= len(tr.data):
                        continue
                    seg = tr.data[p:p + n]
                    mix[done: done + len(seg)] += seg * (g / 32768.0)
                p += n
                done += n
                if self.loop is not None and p == self.loop[1]:
                    p = self.loop[0]
            mix *= self.master
            if self.sfx:
                self._mix_sfx(mix, frames)
            np.clip(mix, -1.0, 1.0, out=mix)
            out[:] = mix
            self._pos = p
            self._last_cb = time.perf_counter()

    # --------------------------------------------------- relógio/transporte
    def now(self) -> float:
        """Tempo da música (s) que está saindo no alto-falante agora."""
        if self.backend == "null":
            if self.running:
                t = self._pos / self.sr + (time.perf_counter() - self._wall_start)
                if self.loop is not None and t >= self.loop[1] / self.sr:
                    a, b = self.loop[0] / self.sr, self.loop[1] / self.sr
                    t = a + (t - a) % (b - a)
                return t
            return self._pos / self.sr
        with self._lock:
            base = self._pos / self.sr
            if self.running:  # interpola entre callbacks para animação suave
                base += min(time.perf_counter() - self._last_cb, 0.05)
        return max(0.0, base - (self.output_latency if self.running else 0.0))

    def play(self):
        if self.running:
            return
        with self._lock:
            self.running = True
            self._last_cb = time.perf_counter()
            self._wall_start = time.perf_counter()

    def pause(self):
        if not self.running:
            return
        if self.backend == "null":
            self._pos = int(self.now() * self.sr)
        with self._lock:
            self.running = False

    def seek(self, t: float):
        with self._lock:
            self._pos = max(0, int(t * self.sr))
            self._last_cb = time.perf_counter()
            self._wall_start = time.perf_counter()

    def reset(self, t: float = 0.0):
        self.seek(t)

    def close(self):
        if self.stream is not None:
            self.stream.stop(); self.stream.close()
            self.stream = None
