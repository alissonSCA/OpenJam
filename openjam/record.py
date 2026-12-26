"""Grava a entrada (um canal da interface) num WAV — para montar o corpus de testes.

    python -m openjam --gravar minha_guitarra.wav --segundos 30 --dispositivo alsa_input.usb-...

Grava em 44,1 kHz, mono, 16 bits, só o canal escolhido em --canais (padrão: 1).
Mostra o nível a cada meio segundo para conferir o ganho (o ideal é o pico ficar
entre −12 e −3 dBFS, sem chegar a 0).
"""
from __future__ import annotations

import math
import time

import numpy as np


def record(path: str, seconds: float, device=None, channel: int = 0, sr: int = 44100,
           countdown: int = 3) -> np.ndarray:
    import sounddevice as sd

    from .demo import write_wav
    n_in = channel + 1
    chunks, peak = [], 0.0

    def cb(indata, frames, t, status):
        chunks.append(indata[:, channel].copy())

    # abre antes da contagem: se o dispositivo/canal não existir, o erro vem logo
    stream = sd.InputStream(samplerate=sr, channels=n_in, dtype="float32", device=device,
                            blocksize=1024, callback=cb)
    for k in range(countdown, 0, -1):
        print(f"  starts in {k}…", flush=True)
        time.sleep(1)
    print(f"Recording {seconds:g} s from channel {channel + 1}… (Ctrl+C stops early)", flush=True)
    t0 = time.perf_counter()
    try:
        with stream:
            while time.perf_counter() - t0 < seconds:
                time.sleep(0.5)
                if chunks:
                    recent = np.concatenate(chunks[-22:])
                    p = float(np.max(np.abs(recent))) if len(recent) else 0.0
                    peak = max(peak, p)
                    db = 20 * math.log10(max(p, 1e-6))
                    bar = "#" * max(0, int((db + 60) / 2))
                    print(f"\r  {time.perf_counter() - t0:5.1f}s  peak {db:6.1f} dBFS  {bar:<30}",
                          end="", flush=True)
    except KeyboardInterrupt:
        pass
    print()
    x = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    write_wav(path, x, sr)
    pk = 20 * math.log10(max(peak, 1e-6))
    print(f"Saved: {path} ({len(x) / sr:.1f} s, peak {pk:.1f} dBFS)")
    if pk > -1:
        print("Warning: it got close to 0 dBFS (it may be distorted) — lower the interface gain.")
    elif pk < -30:
        print("Warning: very low signal — raise the interface gain or check the channel (--channels).")
    return x
