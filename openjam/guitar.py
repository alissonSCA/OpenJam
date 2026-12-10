"""Guitarra — etapa 1: notas soltas (melodias, riffs, escalas).

A guitarra difere da voz em três pontos que mudam a análise e a pontuação:

* a nota é PINÇADA: tem um ataque forte e depois só decai. O que importa é tocar a
  altura certa NO TEMPO CERTO, não "sustentar" a nota como no canto;
* a extensão vai do Mi2 (82 Hz, 6ª corda solta) ao Mi6 (~1319 Hz, 24ª casa);
* o sinal vem, de preferência, direto da interface (DI): limpo, sem eco da sala.

Este módulo reúne:
  guitar_detector()   YIN ajustado para a extensão da guitarra;
  OnsetTracker        detector de ataques (palhetadas) em tempo real;
  analyze_guitar()    gravação → lista de notas tocadas (ataque + altura);
  PluckScorer         pontuação por nota: altura logo após o ataque × precisão de tempo;
  synth_pluck(), simulate_guitarist()   "guitarrista sintético" para testes e voz-guia;
  suggest_position(), nearest_string()  corda/casa sugerida e afinador;
  guitar_demo_song()  exercício de demonstração (cordas soltas, escala, melodia).
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .model import Note, Song, Voice, regular_beats
from .pitch import NOTE_NAMES_PT, YinDetector, midi_to_hz, midi_to_name

# afinação padrão, da 6ª corda (mais grave) para a 1ª: Mi2 Lá2 Ré3 Sol3 Si3 Mi4
STANDARD_TUNING = (40, 45, 50, 55, 59, 64)
STRING_NAMES = ("Mi", "Lá", "Ré", "Sol", "Si", "Mi")
GUITAR_RANGE = (40, 88)          # Mi2 .. Mi6 (24 casas)
ONSET_BUFFER = 4096              # amostras que o OnsetTracker precisa ver a cada chamada


# ----------------------------------------------------------------- detecção
def guitar_detector(sr: int = 44100) -> YinDetector:
    """YIN para guitarra: de ~70 Hz (abaixo do Mi2, cobre afinação um pouco baixa) a
    ~1400 Hz. Limiar de volume menor que o da voz: o sinal DI costuma ser baixo."""
    return YinDetector(sr, fmin=70.0, fmax=1400.0, threshold=0.12, min_rms=0.004)


class OnsetTracker:
    """Detecta ataques (palhetadas) em tempo real.

    A cada chamada recebe as últimas amostras (pelo menos ONSET_BUFFER) e o instante
    `t` da última delas; devolve os instantes dos ataques novos. Método: energia por
    blocos de 256 amostras (~6 ms) do sinal PRÉ-ENFATIZADO (diferença primeira), que
    realça o "clique" da palheta; há ataque quando um bloco sobe `rise_db` acima da
    mediana dos blocos anteriores. Detecta também a mesma nota palhetada de novo
    enquanto a anterior ainda soa."""

    def __init__(self, sr: int = 44100, block: int = 256, rise_db: float = 9.0,
                 history: int = 6, min_gap: float = 0.06, floor_rms: float = 0.003):
        self.sr, self.block, self.rise_db = sr, block, rise_db
        self.history, self.min_gap, self.floor_rms = history, min_gap, floor_rms
        self.reset()

    def reset(self) -> None:
        self.last_t = -math.inf          # fim do último bloco já examinado
        self.last_onset = -math.inf

    def update(self, x: np.ndarray, t: float) -> list[float]:
        x = np.asarray(x, np.float64)
        if x.ndim > 1:
            x = x.mean(axis=1)
        b = self.block
        n = len(x) // b
        if n <= self.history:
            return []
        x = x[len(x) - n * b:]
        d = np.diff(x, prepend=x[0])
        e = np.sqrt(np.mean(d.reshape(n, b) ** 2, axis=1)) + 1e-9
        lvl = np.sqrt(np.mean(x.reshape(n, b) ** 2, axis=1)) + 1e-9
        out = []
        for i in range(self.history, n):
            t_end = t - (n - 1 - i) * b / self.sr
            if t_end <= self.last_t + 1e-9:
                continue
            if lvl[i] < self.floor_rms:
                continue
            ref = float(np.median(e[i - self.history:i]))
            ref_l = float(np.median(lvl[i - self.history:i]))
            # sobe o "clique" (agudos) OU o volume geral (ajuda com ruído/zumbido de captador)
            if (20 * math.log10(e[i] / ref) < self.rise_db
                    and 20 * math.log10(lvl[i] / ref_l) < self.rise_db - 3):
                continue
            # instante preciso: 1ª amostra do bloco que passa de 3× o nível anterior
            seg = np.abs(d[i * b:(i + 1) * b])
            k = int(np.argmax(seg > 3 * ref)) if (seg > 3 * ref).any() else b // 2
            t_on = t_end - (b - k) / self.sr
            if t_on - self.last_onset >= self.min_gap:
                out.append(t_on)
                self.last_onset = t_on
        self.last_t = max(self.last_t, t)
        return out


@dataclass
class PlayedNote:
    onset: float           # segundos
    midi: Optional[float]  # None = não deu para medir a altura (abafada, ruído)
    confidence: float      # fração de quadros com altura confiável

    @property
    def name(self) -> str:
        return midi_to_name(self.midi, pt=True) if self.midi is not None else "?"

    @property
    def cents(self) -> Optional[float]:
        """Desvio em relação ao semitom mais próximo (afinação da corda/dedo)."""
        return None if self.midi is None else (self.midi - round(self.midi)) * 100


def analyze_guitar(signal: np.ndarray, sr: int, fps: float = 100.0) -> list[PlayedNote]:
    """Gravação de guitarra (notas soltas) → notas tocadas. Usa exatamente os mesmos
    detectores da análise ao vivo, para que os números medidos valham para o jogo."""
    x = np.asarray(signal, np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    det, onsets = guitar_detector(sr), OnsetTracker(sr)
    frame, hop = 2048, int(sr / fps)
    pad = np.concatenate([np.zeros(ONSET_BUFFER, np.float32), x])
    on_t, frames = [], []
    for end in range(hop, len(x) + hop, hop):
        e = min(end, len(x))
        t = e / sr
        buf = pad[e: e + ONSET_BUFFER]          # = x[e-ONSET_BUFFER:e] com zeros antes
        on_t += onsets.update(buf, t)
        r = det.detect(buf[-frame:])
        if r.hz and r.confidence > 0.5:
            frames.append((t - frame / 2 / sr, r.midi))
    ft = np.array([f[0] for f in frames]) if frames else np.zeros(0)
    fm = np.array([f[1] for f in frames]) if frames else np.zeros(0)
    out = []
    for k, t0 in enumerate(on_t):
        t1 = min(on_t[k + 1] if k + 1 < len(on_t) else math.inf, t0 + 0.35)
        sel = (ft >= t0 + 0.04) & (ft <= t1)
        n_total = max(1, int((t1 - t0 - 0.04) * fps)) if t1 < math.inf else 1
        if sel.sum() == 0:
            out.append(PlayedNote(t0, None, 0.0)); continue
        out.append(PlayedNote(t0, float(np.median(fm[sel])),
                              min(1.0, float(sel.sum()) / n_total)))
    return out


# ---------------------------------------------------------------- pontuação
@dataclass
class _PluckState:
    frames: list = field(default_factory=list)   # (t, cents | None)
    onset: Optional[float] = None


@dataclass
class PluckScorer:
    """Pontuação de notas pinçadas. Mesma interface do `Scorer` da voz (feed,
    note_accuracy, total, percent, reset) mais `feed_onset` para os ataques.

    Nota = altura × tempo:
      altura  fração dos quadros afinados logo depois do ataque (de `attack` até
              `judge` segundos; 70% já vale nota cheia, a nota decai e oscila);
      tempo   1,0 até ±50 ms do início escrito; cai até 0,5 no limite de `window`.
              Sem ataque detectado, mas com a altura certa (ligado, hammer-on): 0,5;
              se a nota anterior for a MESMA, sem nova palhetada vale 0 (deixar a
              nota anterior soando não conta)."""
    voice: Voice
    tolerance_cents: float = 50.0
    octave_free: bool = False
    window: float = 0.15
    attack: float = 0.05
    judge: float = 0.30
    state: dict = field(default_factory=dict)
    extra_onsets: list = field(default_factory=list)   # palhetadas fora de qualquer nota

    def reset(self) -> None:
        self.state.clear()
        self.extra_onsets.clear()

    def _starts(self) -> list[float]:
        cache = getattr(self, "_starts_cache", None)
        if cache is None or cache[0] != len(self.voice.notes):
            cache = (len(self.voice.notes), [n.start for n in self.voice.notes])
            self._starts_cache = cache
        return cache[1]

    def _candidates(self, t: float) -> list[Note]:
        notes = self.voice.notes
        i = bisect_right(self._starts(), t + self.window) - 1
        out = []
        for j in range(i, max(-1, i - 12), -1):
            n = notes[j]
            if n.start - self.window <= t <= max(n.end, n.start + self.window):
                out.append(n)
        return out

    def feed_onset(self, t: float) -> Optional[Note]:
        """Registra uma palhetada no instante t (já com latência compensada)."""
        cands = [n for n in self._candidates(t) if abs(t - n.start) <= self.window]
        if not cands:
            self.extra_onsets.append(t)
            return None
        n = min(cands, key=lambda n: abs(t - n.start))
        st = self.state.setdefault(id(n), _PluckState())
        if st.onset is None or abs(t - n.start) < abs(st.onset - n.start):
            st.onset = t
            return n
        self.extra_onsets.append(t)
        return None

    def feed(self, t: float, played_midi: Optional[float]) -> Optional[float]:
        """Registra um quadro de altura; devolve o desvio em cents da nota ativa."""
        from .scoring import cents_off
        for n in self._candidates(t):
            c = None if played_midi is None else cents_off(played_midi, n.midi, self.octave_free)
            self.state.setdefault(id(n), _PluckState()).frames.append((t, c))
        cur = self.voice.note_at(t)
        if cur is None or played_midi is None:
            return None
        return cents_off(played_midi, cur.midi, self.octave_free)

    def _prev_same(self, note: Note) -> bool:
        notes = self.voice.notes
        i = bisect_right(self._starts(), note.start) - 1
        while i >= 0 and notes[i] is not note:
            i -= 1
        if i <= 0:
            return False
        p = notes[i - 1]
        return round(p.midi) == round(note.midi) and p.end >= note.start - 0.15

    def timing_of(self, note: Note) -> Optional[float]:
        """Atraso (+) ou adiantamento (−) da palhetada, em segundos; None se não houve."""
        st = self.state.get(id(note))
        return None if st is None or st.onset is None else st.onset - note.start

    def note_accuracy(self, note: Note) -> Optional[float]:
        st = self.state.get(id(note))
        if st is None:
            return None
        ref = st.onset if st.onset is not None else note.start
        e0 = ref + self.attack
        e1 = min(max(note.end, e0 + 0.08), e0 + self.judge)
        fr = [c for (t, c) in st.frames if e0 <= t <= e1]
        if not fr:
            return None
        ok = sum(1 for c in fr if c is not None and abs(c) <= self.tolerance_cents)
        pitch = min(1.0, ok / len(fr) / 0.7)
        if st.onset is not None:
            dt = abs(st.onset - note.start)
            timing = 1.0 if dt <= 0.05 else 1.0 - 0.5 * (dt - 0.05) / max(1e-6, self.window - 0.05)
        else:
            timing = 0.0 if self._prev_same(note) else 0.5
        return pitch * max(0.0, timing)

    def total(self, upto: Optional[float] = None) -> tuple[float, float]:
        """(pontos, máximo até agora) — 10.000 pontos na música inteira."""
        w = lambda n: 2.0 if n.golden else 1.0
        all_w = sum(w(n) for n in self.voice.notes) or 1.0
        notes = [n for n in self.voice.notes if upto is None or n.start < upto]
        got = sum(w(n) * (self.note_accuracy(n) or 0.0) for n in notes)
        possible = sum(w(n) for n in notes)
        return 10000.0 * got / all_w, 10000.0 * possible / all_w

    def percent(self, upto: Optional[float] = None) -> float:
        got, possible = self.total(upto)
        return 100.0 * got / possible if possible else 0.0


# ------------------------------------------------------ cordas, casas, afinador
def fret_positions(midi: float, tuning=STANDARD_TUNING, frets: int = 24) -> list[tuple[int, int]]:
    """Todas as posições (corda 6..1, casa) onde a nota existe."""
    m = int(round(midi))
    out = []
    for k, open_m in enumerate(tuning):
        f = m - open_m
        if 0 <= f <= frets:
            out.append((len(tuning) - k, f))
    return out


def suggest_position(midi: float, tuning=STANDARD_TUNING) -> Optional[tuple[int, int]]:
    """Posição sugerida (corda, casa): a de casa mais baixa — a "primeira posição",
    onde o iniciante começa. A etapa da tablatura trará a digitação de verdade."""
    pos = fret_positions(midi, tuning)
    return min(pos, key=lambda p: (p[1], p[0])) if pos else None


def position_label(midi: float, tuning=STANDARD_TUNING) -> str:
    p = suggest_position(midi, tuning)
    if p is None:
        return "fora da guitarra"
    corda, casa = p
    nome = STRING_NAMES[len(tuning) - corda]
    return f"corda {corda} ({nome}) solta" if casa == 0 else f"corda {corda} ({nome}), casa {casa}"


def nearest_string(midi: float, tuning=STANDARD_TUNING) -> tuple[int, float]:
    """Afinador: (corda 6..1 mais próxima, desvio em cents em relação a ela)."""
    k = int(np.argmin([abs(midi - s) for s in tuning]))
    return len(tuning) - k, (midi - tuning[k]) * 100.0


# ------------------------------------------------------ guitarrista sintético
def synth_pluck(midi: float, dur: float, sr: int = 44100, amp: float = 0.3,
                pluck_pos: float = 0.18, fund_gain: float = 1.0, decay: float = 1.0,
                seed: int = 0) -> np.ndarray:
    """Corda pinçada por síntese aditiva: harmônicos com o "pente" da posição da
    palheta, leve inarmonicidade, agudos que morrem antes e um clique de ataque.
    `fund_gain` < 1 imita a fundamental fraca das cordas graves num captador."""
    rng = np.random.default_rng(seed)
    n = max(1, int(dur * sr))
    t = np.arange(n) / sr
    f0 = midi_to_hz(midi)
    out = np.zeros(n)
    base_decay = decay * (110.0 / f0) ** 0.35          # graves soam mais tempo
    for k in range(1, 40):
        fk = k * f0 * math.sqrt(1 + 5e-5 * k * k)
        if fk > 0.45 * sr:
            break
        a = abs(math.sin(math.pi * k * pluck_pos)) / k * (fund_gain if k == 1 else 1.0)
        tau = base_decay / (1 + 0.25 * (k - 1))
        out += a * np.exp(-t / tau) * np.sin(2 * np.pi * fk * t + rng.uniform(0, 2 * np.pi))
    click = rng.standard_normal(n) * np.exp(-t / 0.0015)
    out += 0.15 * np.diff(click, prepend=0.0)
    out *= np.clip(t / 0.001, 0, 1)                    # ataque de 1 ms
    rel = min(n, int(0.012 * sr))                      # abafa no fim (12 ms)
    out[n - rel:] *= np.linspace(1, 0, rel)
    peak = float(np.max(np.abs(out))) or 1.0
    return (amp * out / peak).astype(np.float32)


def simulate_guitarist(voice: Voice, sr: int = 44100, timing: float = 0.0, jitter: float = 0.0,
                       detune_cents: float = 0.0, octave: int = 0, wrong_every: int = 0,
                       skip_every: int = 0, no_repick: bool = False, fund_gain: float = 0.6,
                       noise: float = 0.002, ring: float = 0.25, seed: int = 1) -> np.ndarray:
    """Toca uma voz como um guitarrista: cada nota é palhetada (com atraso `timing`,
    imprecisão `jitter`) e soa até a próxima palhetada. `wrong_every`: erra uma nota a
    cada N (um tom acima); `skip_every`: pula uma a cada N; `no_repick`: notas
    repetidas NÃO são palhetadas de novo (a anterior fica soando)."""
    rng = np.random.default_rng(seed)
    plucks = []   # [início, midi, fim]
    for k, n in enumerate(voice.notes):
        if skip_every and k % skip_every == skip_every - 1:
            continue
        m = n.midi + 12 * octave + detune_cents / 100
        if wrong_every and k % wrong_every == wrong_every - 1:
            m += 2
        start = n.start + timing + (jitter * rng.standard_normal() if jitter else 0.0)
        if no_repick and plucks and abs(plucks[-1][1] - m) < 0.01 and plucks[-1][2] >= n.start - 0.15:
            plucks[-1][2] = n.end + ring
            continue
        plucks.append([max(0.0, start), m, n.end + ring])
    dur = max((p[2] for p in plucks), default=1.0) + 1.0
    out = np.zeros(int(dur * sr), np.float32)
    for k, (st, m, en) in enumerate(plucks):
        if k + 1 < len(plucks):
            en = min(en, plucks[k + 1][0])            # a próxima palhetada abafa a anterior
        x = synth_pluck(m, max(0.03, en - st), sr, fund_gain=fund_gain, seed=seed + k)
        i0 = int(st * sr)
        out[i0:i0 + len(x)] += x[: len(out) - i0]
    if noise:
        out += (noise * rng.standard_normal(len(out))).astype(np.float32)
    return out


# ------------------------------------------------------------------- demo
def guitar_demo_song(bpm: float = 80.0, lead_in: float = 3.0) -> Song:
    """Exercício de demonstração: as 6 cordas soltas, a escala de Dó maior na 1ª
    posição e a melodia da Ode à Alegria (domínio público). A "letra" mostra o nome
    de cada nota."""
    from .demo import MELODY
    spb = 60.0 / bpm
    sections = [
        [(m, 1) for m in STANDARD_TUNING],
        [(m, 1) for m in (48, 50, 52, 53, 55, 57, 59, 60)],
        MELODY,
    ]
    notes, t = [], lead_in
    for si, seq in enumerate(sections):
        for k, (m, beats) in enumerate(seq):
            d = beats * spb
            notes.append(Note(t, t + d * 0.92, m, NOTE_NAMES_PT[m % 12],
                              golden=beats >= 2, phrase_end=(k == len(seq) - 1)))
            t += d
        t += 2 * spb                                    # 2 tempos de pausa
    v = Voice("Guitarra", notes, instrument="guitarra")
    song = Song(title="Primeiros passos na guitarra (demo)", artist="OpenJam", voices=[v])
    song.beats = regular_beats(lead_in, spb, 4, song.duration + 2.0)
    song.bpm = bpm
    return song


def main(argv=None) -> int:
    """python -m openjam.guitar gravacao.wav — lista as notas que o OpenJam ouve."""
    import argparse
    from .importers.audio import read_audio
    ap = argparse.ArgumentParser(prog="python -m openjam.guitar",
                                 description="Analisa uma gravação de guitarra (notas soltas)")
    ap.add_argument("wav")
    a = ap.parse_args(argv)
    sig, sr = read_audio(a.wav)
    print(report(analyze_guitar(sig, sr)))
    return 0


def report(notes: list[PlayedNote]) -> str:
    lines = [f"{len(notes)} ataques detectados", "  tempo     nota    cents  confiança  posição sugerida"]
    for p in notes:
        if p.midi is None:
            lines.append(f"  {p.onset:7.3f}s  ?        —       {p.confidence:4.0%}")
            continue
        lines.append(f"  {p.onset:7.3f}s  {p.name:<6} {p.cents:+5.0f}     {p.confidence:4.0%}     "
                     f"{position_label(p.midi)}")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
