"""Afinação e tom de uma gravação.

Dois jeitos de subir ou descer o som:

- `varispeed`: toca mais devagar (ou mais rápido), como uma fita. Tom e andamento mudam juntos e o som
  não perde nada. É o conserto certo para uma gravação acelerada (vídeos que fogem de direitos autorais,
  fitas fora de rotação).
- `pitch_shift`: muda só o tom, e o andamento fica (Signalsmith Stretch, licença MIT). Soa bem em poucos
  semitons; a voz fica artificial em mudanças grandes.
"""
from __future__ import annotations

import numpy as np

from .i18n import tt

STANDARD = {6: (40, 45, 50, 55, 59, 64), 7: (35, 40, 45, 50, 55, 59, 64), 4: (28, 33, 38, 43),
            5: (23, 28, 33, 38, 43)}


def speed_of(semitones: float) -> float:
    """Quantas vezes mais rápido tocar para o som subir `semitones`."""
    return 2.0 ** (semitones / 12.0)


def varispeed(x: np.ndarray, speed: float, taps: int = 32) -> np.ndarray:
    """`x` (n, canais) tocado `speed` vezes mais rápido: reamostragem por seno cardinal janelado."""
    x = np.asarray(x, np.float32)
    x = x[:, None] if x.ndim == 1 else x
    if abs(speed - 1) < 1e-7:
        return x.copy()
    n = int(round(len(x) / speed))
    half, cut = taps // 2, min(1.0, 1.0 / speed) * 0.97          # acelerar corta o que passaria do limite
    pad = np.pad(x, ((half, half + 1), (0, 0)))
    # filtro tabelado em 512 frações de amostra, com interpolação entre elas
    N = 512
    k = np.arange(-half + 1, half + 1)
    d = np.arange(N + 1)[:, None] / N - k[None]
    h = cut * np.sinc(cut * d) * np.i0(9.0 * np.sqrt(np.clip(1 - (d / half) ** 2, 0, 1))) / np.i0(9.0)
    h = (h / h.sum(axis=1, keepdims=True)).astype(np.float32)
    out = np.empty((n, x.shape[1]), np.float32)
    for a in range(0, n, 1 << 16):
        t = np.arange(a, min(n, a + (1 << 16))) * speed
        i = np.floor(t).astype(np.int64)
        f = (t - i) * N
        j = f.astype(np.int64)
        w = (f - j).astype(np.float32)[:, None]
        g = h[j] * (1 - w) + h[j + 1] * w
        idx = np.minimum(i[:, None] + k[None] + half, len(pad) - 1)
        for c in range(x.shape[1]):
            out[a:a + len(t), c] = (pad[idx, c] * g).sum(axis=1)
    return out


def pitch_shift(x: np.ndarray, sr: int, semitones: float) -> np.ndarray:
    """`x` (n, canais) com o tom mudado e a mesma duração."""
    x = np.asarray(x, np.float32)
    x = x[:, None] if x.ndim == 1 else x
    if abs(semitones) < 1e-4 or not len(x):
        return x.copy()
    try:
        from python_stretch.Signalsmith import Stretch
    except ImportError:
        raise ValueError(tt("falta a biblioteca que muda o tom: pip install python-stretch")) from None
    st = Stretch(1)
    st.preset(x.shape[1], float(sr))
    st.setTransposeSemitones(float(semitones))
    y = np.asarray(st.process(np.ascontiguousarray(x.T)), np.float32).T
    return y[:len(x)] if len(y) >= len(x) else np.pad(y, ((0, len(x) - len(y)), (0, 0)))


def write_ogg(path: str, x: np.ndarray, sr: int) -> None:
    """OGG em alta qualidade, aos poucos (de uma vez, a libsndfile estoura a pilha no Windows)."""
    with open_ogg(path, sr, x.shape[1]) as f:
        for a in range(0, len(x), 1 << 15):
            f.write(x[a:a + (1 << 15)])


def open_ogg(path: str, sr: int, channels: int):
    import soundfile as sf
    kw = dict(samplerate=sr, channels=channels, format="OGG", subtype="VORBIS")
    try:
        return sf.SoundFile(path, "w", compression_level=0.25, **kw)
    except TypeError:                                              # soundfile < 0.13
        return sf.SoundFile(path, "w", **kw)


def tuning_offset(tuning) -> int | None:
    """Quantos semitons as cordas estão acima (+) ou abaixo (−) da afinação padrão. Só a corda mais
    grave diferente (drop D) não conta. None = instrumento sem afinação conhecida."""
    std = STANDARD.get(len(tuning or ()))
    if not std:
        return None
    return int(np.median([a - b for a, b in zip(sorted(tuning), std)]))


def tuning_name(offset: int) -> str:
    if offset == 0:
        return tt("afinação padrão")
    n = abs(offset)
    if n == 1:
        return tt("meio tom abaixo") if offset < 0 else tt("meio tom acima")
    return tt("{0} semitons abaixo", n) if offset < 0 else tt("{0} semitons acima", n)
