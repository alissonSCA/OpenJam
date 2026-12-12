"""Pontuação por batida/tecla (teclado e bateria via MIDI).

MIDI é exato: cada nota chega com a tecla (ou a peça) e o instante. Não há altura a medir,
então a nota de cada nota escrita é só **tempo**:

  1,0 até ±`full_window` do início escrito; cai até 0,5 no limite de `window`;
  fora disso, ou com outra tecla/peça, 0.

Cada nota escrita casa com UMA batida (a mais perto no tempo, ainda livre). Batidas que
não casam com nada ficam em `extra_onsets` (aparecem em cinza; nesta versão não descontam).
Duração, força e pedal não contam (ainda). Mesma interface do `PluckScorer` (feed_onset,
note_accuracy, timing_of, total, percent, reset), então resultado, recordes e exigência
funcionam sem mudança.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Callable, Optional

from .model import Note, Voice


@dataclass
class HitScorer:
    voice: Voice
    key: Callable[[float], object] = lambda m: int(round(m))   # nota escrita/tocada → "tecla"
    window: float = 0.20
    full_window: float = 0.08
    octave_free: bool = False          # teclado: aceita a mesma nota em outra oitava
    matched: dict = field(default_factory=dict)      # id(nota) → (instante, tecla tocada)
    extra_onsets: list = field(default_factory=list)  # batidas que não casaram (t, tecla)
    last_t: float = -1e9               # instante mais recente visto (notas passadas valem 0)
    include: Optional[Callable[[Note], bool]] = None   # só estas notas contam (ex.: uma mão)

    def reset(self) -> None:
        self.matched.clear()
        self.extra_onsets.clear()
        self.last_t = -1e9

    def _starts(self) -> list[float]:
        c = getattr(self, "_sc", None)
        if c is None or c[0] != len(self.voice.notes):
            c = (len(self.voice.notes), [n.start for n in self.voice.notes])
            self._sc = c
        return c[1]

    def _same(self, n: Note, played: int) -> bool:
        k_note, k_play = self.key(n.midi), self.key(played)
        if k_note is None or k_play is None:
            return False
        if self.octave_free and isinstance(k_note, int) and isinstance(k_play, int):
            return (k_note - k_play) % 12 == 0
        return k_note == k_play

    def feed_hit(self, t: float, played: int) -> Optional[Note]:
        """Uma tecla/peça tocada no instante t (tempo da música, latência já descontada).
        Devolve a nota escrita com que casou (ou None)."""
        self.last_t = max(self.last_t, t)
        notes, starts = self.voice.notes, self._starts()
        i0 = bisect_left(starts, t - self.window)
        i1 = bisect_right(starts, t + self.window)
        best = None
        for n in notes[i0:i1]:
            if not self._counts(n) or id(n) in self.matched or not self._same(n, played):
                continue
            if best is None or abs(n.start - t) < abs(best.start - t):
                best = n
        if best is None:
            self.extra_onsets.append((t, played))
            return None
        self.matched[id(best)] = (t, played)
        return best

    def _counts(self, n: Note) -> bool:
        return n.scored and (self.include is None or self.include(n))

    def feed(self, t: float, *_a, **_k) -> None:
        """Avança o relógio (notas que já passaram sem batida passam a valer 0)."""
        self.last_t = max(self.last_t, t)
        return None

    def feed_onset(self, t: float):          # compatibilidade (o app usa feed_hit)
        return None

    def timing_of(self, note: Note) -> Optional[float]:
        m = self.matched.get(id(note))
        return None if m is None else m[0] - note.start

    def note_accuracy(self, note: Note) -> Optional[float]:
        if not self._counts(note):
            return None
        m = self.matched.get(id(note))
        if m is None:
            return 0.0 if self.last_t > note.start + self.window else None
        dt = abs(m[0] - note.start)
        fw = min(self.full_window, self.window)
        if dt <= fw:
            return 1.0
        return max(0.0, 1.0 - 0.5 * (dt - fw) / max(1e-6, self.window - fw))

    def total(self, upto: Optional[float] = None) -> tuple[float, float]:
        w = lambda n: (2.0 if n.golden else 1.0) if self._counts(n) else 0.0
        all_w = sum(w(n) for n in self.voice.notes) or 1.0
        notes = [n for n in self.voice.notes if upto is None or n.start < upto]
        got = sum(w(n) * (self.note_accuracy(n) or 0.0) for n in notes)
        possible = sum(w(n) for n in notes)
        return 10000.0 * got / all_w, 10000.0 * possible / all_w

    def percent(self, upto: Optional[float] = None) -> float:
        got, possible = self.total(upto)
        return 100.0 * got / possible if possible else 0.0
