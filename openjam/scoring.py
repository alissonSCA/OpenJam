"""Avaliação do canto: compara o pitch detectado com a nota esperada.

Cada quadro de análise durante uma nota é classificado como acerto se o
desvio estiver dentro da tolerância (em cents). A nota recebe a fração de
quadros acertados; notas douradas valem o dobro. Opcionalmente ignora a
oitava (útil quando um homem canta uma melodia escrita para voz feminina).

A voz real não é uma linha reta: ela escorrega para entrar na nota e oscila no
vibrato. Por isso (medido com voz anotada, ver docs/deteccao.md):
- os primeiros `attack_grace` segundos de cada nota não contam (nem acerto nem erro);
- o desvio de cada quadro é a MÉDIA dos desvios dos últimos `window` segundos da
  mesma nota, ou seja, o centro do vibrato, e não o ponto em que a oscilação está.
"""
from __future__ import annotations

import math
from collections import deque

from dataclasses import dataclass, field
from typing import Optional

from .model import Note, Voice


@dataclass(frozen=True)
class Level:
    """Nível de exigência. A pontuação é a mesma conta; o nível só muda a régua."""
    name: str
    cents: float           # tolerância de afinação
    timing_full: float     # guitarra: até aqui (s) o ataque vale tempo cheio
    timing_window: float   # guitarra: limite (s) para a palhetada contar para a nota
    legato: float          # guitarra: quanto vale a nota certa sem palhetada (ligado)


LEVELS = {
    "iniciante": Level("Iniciante", 60.0, 0.15, 0.25, 1.0),
    "intermediario": Level("Intermediário", 50.0, 0.08, 0.15, 1.0),
    "avancado": Level("Avançado", 30.0, 0.04, 0.12, 0.5),
}
LEVEL_ORDER = ["iniciante", "intermediario", "avancado"]

# Nota mostrada × precisão: curva logarítmica. Sobe rápido no começo (o iniciante vê
# progresso) e cada vez mais devagar no fim (subir de 90 para 95 custa muito mais que de
# 50 para 55), sem nunca ficar plana. Com k = 9: 30% → 57, 50% → 74, 70% → 86, 90% → 96.
GRADE_K = 9.0


def grade(precision_pct: float, k: float = GRADE_K) -> float:
    """Precisão nas notas (0–100%) → nota mostrada (0–100)."""
    a = min(1.0, max(0.0, precision_pct / 100.0))
    return 100.0 * math.log1p(k * a) / math.log1p(k)
DEFAULT_LEVEL = "intermediario"


def cents_off(sung_midi: float, target_midi: float, octave_free: bool = False) -> float:
    d = (sung_midi - target_midi) * 100.0
    if octave_free:
        d = (d + 600.0) % 1200.0 - 600.0
    return d


@dataclass
class NoteScore:
    frames: int = 0
    hits: int = 0
    cents_sum: float = 0.0

    @property
    def accuracy(self) -> float:
        return self.hits / self.frames if self.frames else 0.0


ATTACK_GRACE = 0.08     # s no começo de cada nota que não contam (a voz "escorrega" para entrar)
PITCH_WINDOW = 0.12     # s de média do desvio (cobre ~2/3 de um ciclo de vibrato de 5,5 Hz)


@dataclass
class Scorer:
    voice: Voice
    tolerance_cents: float = 50.0
    octave_free: bool = True
    attack_grace: float = ATTACK_GRACE
    window: float = PITCH_WINDOW
    per_note: dict[int, NoteScore] = field(default_factory=dict)
    _recent: deque = field(default_factory=deque, repr=False)   # (t, midi cantado)

    def reset(self) -> None:
        self.per_note.clear()
        self._recent.clear()

    def feed(self, t: float, sung_midi: Optional[float]) -> Optional[float]:
        """Registra um quadro no tempo t (já com latência compensada).
        Retorna o desvio em cents (ou None se não há nota / não cantou)."""
        rec = self._recent
        if sung_midi is not None:
            rec.append((t, sung_midi))
        while rec and rec[0][0] <= t - self.window:
            rec.popleft()
        note = self.voice.note_at(t)
        if note is None:
            return None
        grace = min(self.attack_grace, 0.3 * note.duration)   # notas curtas: até 30% delas
        if sung_midi is None:
            c = None
        elif self.window > 0 and rec:
            # média dos desvios recentes desta nota depois do ataque (o escorregão de entrada
            # e a nota anterior ficam de fora)
            ini = note.start + grace
            ds = [cents_off(m, note.midi, self.octave_free) for tm, m in rec if tm >= ini]
            c = sum(ds) / len(ds) if ds else cents_off(sung_midi, note.midi, self.octave_free)
        else:
            c = cents_off(sung_midi, note.midi, self.octave_free)
        # ataque: mostra o desvio, mas não conta
        if t - note.start < grace:
            return c
        ns = self.per_note.setdefault(id(note), NoteScore())
        ns.frames += 1
        if c is None:
            return None
        ns.cents_sum += c
        if abs(c) <= self.tolerance_cents:
            ns.hits += 1
        return c

    def note_accuracy(self, note: Note) -> Optional[float]:
        ns = self.per_note.get(id(note))
        return ns.accuracy if ns and ns.frames else None

    def total(self, upto: Optional[float] = None) -> tuple[float, float]:
        """(pontos, máximo) — 10.000 pontos para a música inteira, como no UltraStar."""
        notes = [n for n in self.voice.notes if upto is None or n.start < upto]
        weight = lambda n: n.duration * (2.0 if n.golden else 1.0) * (1.0 if n.scored else 0.0)
        all_w = sum(weight(n) for n in self.voice.notes) or 1.0
        got = sum(weight(n) * (self.note_accuracy(n) or 0.0) for n in notes)
        possible = sum(weight(n) for n in notes)
        return 10000.0 * got / all_w, 10000.0 * possible / all_w

    def percent(self, upto: Optional[float] = None) -> float:
        got, possible = self.total(upto)
        return 100.0 * got / possible if possible else 0.0
