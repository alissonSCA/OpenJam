"""Detecção de andamento, tempos e compassos a partir do áudio (só NumPy).

Usado quando a música não tem partitura (faixas separadas extraídas, ex.: pelo Demucs):
assim o piano-roll também ganha as linhas de compasso e de tempo.

Método (Ellis, 2007, "Beat Tracking by Dynamic Programming"):
  1. envelope de ataques: fluxo espectral positivo (log-magnitude), ~86 quadros/s;
  2. andamento: autocorrelação do envelope, com preferência suave por ~120 bpm;
  3. tempos: programação dinâmica que equilibra "cair num ataque" e "manter o
     intervalo constante" — acompanha pequenas variações de andamento;
  4. compassos: supõe 4/4 e escolhe, entre as 4 fases possíveis, a que põe o "1"
     onde há mais ataque de graves (bumbo/baixo).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

HOP = 512
N_FFT = 2048
FRAME_DELAY = (N_FFT / 2 + HOP / 2) / 2 / 22050   # centro da janela (~29 ms), medido


def _onset_envelopes(x: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray, float]:
    """Devolve (envelope geral, envelope dos graves, quadros por segundo).
    O quadro i corresponde ao instante i / fps + FRAME_DELAY."""
    if x.ndim > 1:
        x = x.mean(axis=1)
    x = np.asarray(x, np.float32)
    if sr > 24000:                      # 44,1/48 kHz → metade: mais rápido, mesma informação
        x = x[: len(x) // 2 * 2].reshape(-1, 2).mean(axis=1)
        sr //= 2
    hop, n_fft = HOP // 2, N_FFT // 2   # mantém ~86 quadros/s
    n = 1 + max(0, len(x) - n_fft) // hop
    if n < 8:
        return np.zeros(0), np.zeros(0), sr / hop
    win = np.hanning(n_fft).astype(np.float32)
    env, low = np.zeros(n, np.float32), np.zeros(n, np.float32)
    lo_bin = max(2, int(150 / (sr / n_fft)))
    prev = None
    for i0 in range(0, n, 2048):        # em blocos, para não usar memória demais
        idx = np.arange(i0, min(n, i0 + 2048))
        frames = np.lib.stride_tricks.sliding_window_view(x, n_fft)[idx * hop] * win
        lin = np.abs(np.fft.rfft(frames, axis=1))
        mag = np.log1p(100 * lin)
        lo = np.sqrt(lin[:, :lo_bin])   # graves sem tanta compressão: bumbo do "1" > do "3"
        if prev is not None:
            mag_prev = np.vstack([prev[0][None], mag[:-1]])
            lo_prev = np.vstack([prev[1][None], lo[:-1]])
        else:
            mag_prev = np.vstack([mag[:1], mag[:-1]])
            lo_prev = np.vstack([lo[:1], lo[:-1]])
        env[idx] = np.maximum(0, mag - mag_prev).sum(axis=1)
        low[idx] = np.maximum(0, lo - lo_prev).sum(axis=1)
        prev = (mag[-1], lo[-1])
    fps = sr / hop
    k = int(fps)                        # tira a média local (~1 s): sobra só o "ataque"
    ker = np.ones(k) / k
    env = np.maximum(0, env - np.convolve(env, ker, "same"))
    low = np.maximum(0, low - np.convolve(low, ker, "same"))
    sd = env.std()
    return (env / sd if sd > 0 else env), low, fps


def estimate_tempo(env: np.ndarray, fps: float, lo_bpm: float = 60, hi_bpm: float = 200,
                   center: float = 120.0) -> float:
    """Andamento (bpm) pela autocorrelação do envelope de ataques."""
    if len(env) < fps * 4:
        return 0.0
    e = env - env.mean()
    nfft = 1 << int(np.ceil(np.log2(2 * len(e))))
    ac = np.fft.irfft(np.abs(np.fft.rfft(e, nfft)) ** 2)[: len(e)]
    lags = np.arange(int(fps * 60 / hi_bpm), int(fps * 60 / lo_bpm) + 1)
    bpm = 60 * fps / lags
    weight = np.exp(-0.5 * (np.log2(bpm / center) / 0.9) ** 2)
    score = ac[lags] * weight
    i = int(np.argmax(score))
    lag = float(lags[i])
    if 0 < i < len(lags) - 1:           # refina com uma parábola
        a, b, c = score[i - 1], score[i], score[i + 1]
        d = a - 2 * b + c
        if d < 0:
            lag += 0.5 * (a - c) / d
    return 60 * fps / lag


def track_beats(env: np.ndarray, fps: float, bpm: float, tightness: float = 100.0) -> np.ndarray:
    """Índices dos quadros de cada tempo (programação dinâmica)."""
    n = len(env)
    period = fps * 60 / bpm
    if n == 0 or period <= 1:
        return np.zeros(0, int)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    offs = np.arange(-hi, -lo + 1)                       # deslocamentos para o tempo anterior
    penalty = -tightness * np.log(-offs / period) ** 2
    score = env.astype(np.float64).copy()
    back = np.full(n, -1)
    for t in range(lo, n):
        cand = t + offs
        ok = cand >= 0
        if not ok.any():
            continue
        vals = score[cand[ok]] + penalty[ok]
        j = int(np.argmax(vals))
        if vals[j] > 0:
            score[t] = env[t] + vals[j]
            back[t] = cand[ok][j]
    # termina no melhor ponto do último período e volta pelo caminho
    tail = max(0, n - int(period))
    t = tail + int(np.argmax(score[tail:]))
    beats = [t]
    while back[t] >= 0:
        t = back[t]
        beats.append(t)
    return np.array(beats[::-1], int)


def detect_beats(x: np.ndarray, sr: int, beats_per_bar: int = 4,
                 duration: float = 0.0) -> tuple[list[tuple[float, bool]], float]:
    """Grade rítmica de um áudio: ([(tempo em s, é início de compasso)], bpm)."""
    env, low, fps = _onset_envelopes(x, sr)
    bpm = estimate_tempo(env, fps)
    if bpm <= 0:
        return [], 0.0
    idx = track_beats(env, fps, bpm)
    # andamento dobrado? Se os tempos alternam forte/fraco (o fraco é só o contratempo),
    # o tempo de verdade é a metade.
    if bpm > 110 and len(idx) >= 16:
        a, b = env[idx[0::2]].mean(), env[idx[1::2]].mean()
        if max(a, b) > 1.8 * max(1e-9, min(a, b)):
            bpm /= 2
            idx = track_beats(env, fps, bpm)
    if len(idx) < beats_per_bar * 2:
        return [], bpm
    # fase do compasso: o "1" é onde os graves atacam mais
    lw = low / (low.std() or 1)
    strength = [lw[idx[k::beats_per_bar]].mean() + 0.1 * env[idx[k::beats_per_bar]].mean()
                for k in range(beats_per_bar)]
    phase = int(np.argmax(strength))
    times = idx / fps + FRAME_DELAY
    period = 60 / bpm
    # completa o começo (antes do 1º ataque) e o fim com o andamento médio
    head = []
    t = times[0] - period
    while t > -1e-6:
        head.append(t); t -= period
    times = np.concatenate([np.array(head[::-1]), times])
    phase = (phase + len(head)) % beats_per_bar
    end = duration or (len(env) / fps)
    extra = []
    t = times[-1] + period
    while t <= end + period:
        extra.append(t); t += period
    times = np.concatenate([times, np.array(extra)])
    grid = [(float(t), (i - phase) % beats_per_bar == 0) for i, t in enumerate(times) if t >= 0]
    return grid, bpm


# ----------------------------------------------------------------- metrônomo
def _split_two(v: np.ndarray) -> Optional[np.ndarray]:
    """Separa valores em dois grupos se houver um vão claro; devolve a máscara do grupo menor."""
    if len(v) < 4:
        return None
    sv = np.sort(v)
    gaps = np.diff(sv)
    i = int(np.argmax(gaps))
    spread = sv[-1] - sv[0]
    if spread <= 0 or gaps[i] < 0.35 * spread or gaps[i] < 0.08 * max(abs(sv[-1]), 1e-9):
        return None
    hi = v > sv[i]
    mask = hi if hi.sum() <= (~hi).sum() else ~hi
    return mask if mask.sum() >= max(1, 0.08 * len(v)) else None


def detect_clicks(x: np.ndarray, sr: int, default_bar: int = 4
                  ) -> tuple[list[tuple[float, bool]], float, int]:
    """Lê uma faixa de metrônomo (como a do Moises): cada clique é um tempo e o clique
    acentuado (mais agudo ou mais forte) é o início do compasso. Devolve (grade, bpm,
    tempos por compasso). Sem acento, supõe `default_bar` a partir do 1º clique."""
    x = np.asarray(x, np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    a = np.abs(x)
    hop = max(1, sr // 1000)                         # 1 ms
    n = len(a) // hop
    if n < 10:
        return [], 0.0, default_bar
    env = a[: n * hop].reshape(n, hop).max(axis=1)
    peak = np.percentile(env, 99.9)
    if peak <= 0:
        return [], 0.0, default_bar
    on = env > 0.2 * peak
    starts = np.flatnonzero(on & ~np.concatenate([[False], on[:-1]]))
    clicks, feats = [], []
    min_gap = 60                                     # ms: nada de cliques mais rápidos que 1000 bpm
    for st in starts:
        if clicks and st - clicks[-1] < min_gap:
            continue
        i0 = st * hop
        seg = x[i0: i0 + int(0.02 * sr)]
        zc = np.count_nonzero(np.diff(np.signbit(seg))) / max(1, len(seg)) * sr / 2  # ~Hz
        clicks.append(st)
        feats.append((zc, float(env[st: st + 30].max())))
    if len(clicks) < 2:
        return [], 0.0, default_bar
    times = np.array(clicks) * hop / sr
    f = np.array(feats)
    accent = _split_two(f[:, 0])                     # mais agudo...
    if accent is None:
        accent = _split_two(f[:, 1])                 # ...ou mais forte
    bpm = 60.0 / float(np.median(np.diff(times)))
    if accent is not None:
        acc_idx = np.flatnonzero(accent)
        if len(acc_idx) >= 2:
            per = np.diff(acc_idx)
            vals, counts = np.unique(per, return_counts=True)
            bar = int(vals[np.argmax(counts)])
            if 2 <= bar <= 12:
                return [(float(t), bool(m)) for t, m in zip(times, accent)], bpm, bar
    return ([(float(t), i % default_bar == 0) for i, t in enumerate(times)], bpm, default_bar)
