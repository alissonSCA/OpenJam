"""Entrada de áudio (microfone ou arquivo simulado) e síntese da voz-guia."""
from __future__ import annotations

import threading
import time
from typing import Optional

import numpy as np

from .model import Song, Voice
from .pitch import midi_to_hz
from .i18n import tt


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


def list_inputs() -> list[dict]:
    """Entradas de áudio do sistema: [{index, name, hostapi, channels, default}]. Lista vazia se
    o PortAudio não estiver disponível."""
    try:
        import sounddevice as sd
        devs = sd.query_devices()
        apis = sd.query_hostapis()
        try:
            default_in = sd.default.device[0]
        except Exception:
            default_in = -1
    except Exception:
        return []
    out = []
    for i, d in enumerate(devs):
        if d.get("max_input_channels", 0) > 0:
            api = apis[d["hostapi"]]["name"] if 0 <= d.get("hostapi", -1) < len(apis) else ""
            out.append({"index": i, "name": d["name"], "hostapi": api,
                        "channels": int(d["max_input_channels"]), "default": i == default_in})
    return out


def resolve_input(name: str, hostapi: str = "", devices: Optional[list] = None) -> Optional[int]:
    """Índice atual da entrada salva pelo nome (os índices mudam quando se liga/desliga um
    aparelho; o nome não). Nome exato e mesmo sistema de áudio primeiro; senão, nome exato;
    senão, a única entrada que contém o nome. None = não está ligada agora."""
    devs = list_inputs() if devices is None else devices
    exact = [d for d in devs if d["name"] == name]
    for d in exact:
        if not hostapi or d["hostapi"] == hostapi:
            return d["index"]
    if exact:
        return exact[0]["index"]
    part = [d for d in devs if name and name.lower() in d["name"].lower()]
    return part[0]["index"] if len(part) == 1 else None


class MicInput:
    """Captura do microfone via sounddevice (PortAudio).

    `channels` escolhe quais entradas do dispositivo escutar (0 = primeira).
    Numa interface de áudio com 2 entradas, MicInput(channels=(0, 1)) abre as
    duas de uma vez; `channel(i)` devolve um objeto que se comporta como um
    microfone independente (usado no modo dueto).
    """

    def __init__(self, sample_rate: int = 44100, device=None, block: int = 512,
                 channels: tuple = (0,)):
        import sounddevice as sd
        self.sr = sample_rate
        self.channels = tuple(channels)
        n_in = max(self.channels) + 1
        self.rings = {c: RingBuffer(sample_rate) for c in self.channels}  # 1 s de histórico
        self.levels = {c: 0.0 for c in self.channels}
        self._started = False

        def cb(indata, frames, t, status):
            for c in self.channels:
                x = indata[:, c]
                self.rings[c].write(x)
                self.levels[c] = float(np.sqrt(np.mean(x * x)))

        try:
            self.stream = sd.InputStream(samplerate=sample_rate, channels=n_in, dtype="float32",
                                         blocksize=block, device=device, callback=cb)
        except Exception as e:
            info = sd.query_devices(device, "input")
            raise RuntimeError(
                tt("Não consegui abrir {0} canal(is) de entrada em '{1}' (ele tem {2}). "
                    "Escolha a interface com --dispositivo (veja --dispositivos). Detalhe: "
                    "{3}", n_in, info['name'], info['max_input_channels'], e)) from e

    @property
    def level(self) -> float:
        return self.levels[self.channels[0]]

    def start(self):
        if not self._started:
            self.stream.start(); self._started = True

    def stop(self):
        if self._started:
            self.stream.stop(); self._started = False
        self.stream.close()

    def latest(self, n: int, t: Optional[float] = None) -> np.ndarray:
        return self.rings[self.channels[0]].latest(n)

    def channel(self, c: int) -> "MicChannel":
        return MicChannel(self, c)


class MicChannel:
    """Um canal de uma MicInput, visto como um microfone independente."""

    def __init__(self, mic: MicInput, c: int):
        self.mic, self.c = mic, c

    @property
    def level(self) -> float:
        return self.mic.levels[self.c]

    def start(self):
        self.mic.start()

    def stop(self):
        pass  # quem fecha o stream é a MicInput

    def latest(self, n: int, t: Optional[float] = None) -> np.ndarray:
        return self.mic.rings[self.c].latest(n)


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


_TABLE_N = 2048
_ph = 2 * np.pi * np.arange(_TABLE_N) / _TABLE_N
# um ciclo de corda pinçada: 6 harmônicos com o "pente" da palheta (posição 0,18)
_PLUCK_TABLE = sum(abs(np.sin(np.pi * k * 0.18)) / k * np.sin(k * _ph) for k in range(1, 7))
del _ph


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
        if timbre == "pluck":                 # corda pinçada (guitarra/baixo), versão leve
            # 6 harmônicos com o "pente" da palheta e decaimento exponencial: rápido o
            # bastante para renderizar a música inteira (guitar.synth_pluck é o detalhado)
            tau = 0.9 * (110.0 / f) ** 0.35
            w = _PLUCK_TABLE[((f * t) % 1.0 * _TABLE_N).astype(np.int32)]   # tabela de 1 ciclo
            env = np.exp(-t / tau) * np.minimum(1.0, t / 0.002)
            rel = min(len(t), int(0.02 * sr))
            env[len(t) - rel:] *= np.linspace(1, 0, rel)
            seg = (amp * 2.2 * w * env).astype(np.float32)
            end = min(len(out), i1)
            out[i0:end] += seg[: end - i0]
            continue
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


def render_guide(song: Song, voice_idx: list[int], sr: int = 44100,
                 timbre: str = "soft") -> np.ndarray:
    mix = None
    for i in voice_idx:
        s = synth_voice(song.voices[i], song.duration, sr, timbre=timbre)
        mix = s if mix is None else mix + s
    if mix is None:
        return np.zeros(sr, np.float32)
    peak = float(np.max(np.abs(mix))) or 1.0
    return (mix / max(1.0, peak / 0.9)).astype(np.float32)
