"""Importa a MELODIA de uma gravação monofônica (ex.: voz a cappella, um
instrumento solo) e transforma em notas. Útil para estudar a partir de uma
gravação do professor ou de uma voz isolada.

WAV funciona só com a biblioteca padrão. Para MP3/FLAC/OGG instale
`soundfile` ou `librosa` (opcional). Para música completa (com banda),
separe a voz antes com uma ferramenta como Demucs/Spleeter — ver ROADMAP.
"""
from __future__ import annotations

import os
import wave

import numpy as np

from ..model import Note, Song, Voice
from ..pitch import YinDetector, track_pitch
from ..i18n import tt


def read_audio(path: str) -> tuple[np.ndarray, int]:
    """Lê áudio como float32 mono em [-1, 1]."""
    if path.lower().endswith(".wav"):
        try:
            with wave.open(path, "rb") as w:
                sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
                data = w.readframes(n)
            if sw == 2:
                x = np.frombuffer(data, "<i2").astype(np.float32) / 32768.0
            elif sw == 4:
                x = np.frombuffer(data, "<i4").astype(np.float32) / 2147483648.0
            elif sw == 1:
                x = (np.frombuffer(data, np.uint8).astype(np.float32) - 128) / 128.0
            else:
                raise ValueError(tt("largura de amostra {0} não suportada", sw))
            if ch > 1:
                x = x.reshape(-1, ch).mean(axis=1)
            return x, sr
        except wave.Error:
            pass  # WAV float etc. -> tenta bibliotecas abaixo
    try:
        import soundfile as sf
        x, sr = sf.read(path, dtype="float32", always_2d=True)
        return x.mean(axis=1), sr
    except ImportError:
        pass
    try:
        import librosa
        x, sr = librosa.load(path, sr=None, mono=True)
        return x.astype(np.float32), sr
    except ImportError:
        raise RuntimeError(tt("Para ler este formato instale: pip install soundfile (ou "
                              "librosa)"))


def notes_from_pitch_track(track, min_dur: float = 0.12, tol: float = 0.6,
                           min_conf: float = 0.6) -> list[Note]:
    """Segmenta uma curva de pitch em notas: junta quadros vizinhos estáveis."""
    notes: list[Note] = []
    cur: list[tuple[float, float]] = []   # (t, midi)
    hop = track[1][0] - track[0][0] if len(track) > 1 else 0.01

    def flush():
        if cur and cur[-1][0] - cur[0][0] + hop >= min_dur:
            m = float(np.median([p for _, p in cur]))
            notes.append(Note(cur[0][0] - hop / 2, cur[-1][0] + hop / 2, round(m)))

    for t, r in track:
        m = r.midi if (r.hz and r.confidence >= min_conf) else None
        if m is None:
            flush(); cur = []
            continue
        if cur and abs(m - np.median([p for _, p in cur[-5:]])) > tol:
            flush(); cur = []
        cur.append((t, m))
    flush()
    return notes


def load_audio_melody(path: str) -> Song:
    x, sr = read_audio(path)
    track = track_pitch(x, sr, frame=2048, hop=256, detector=YinDetector(sr))
    v = Voice(name="Melodia extraída", notes=notes_from_pitch_track(track))
    s = Song(title=os.path.splitext(os.path.basename(path))[0], voices=[v])
    s.audio_path = path  # toca a própria gravação como referência
    return s
