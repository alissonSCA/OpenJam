"""Modelo interno de música, independente do formato de arquivo.

Toda importação (MIDI, MusicXML, UltraStar, WAV...) converte para estas
estruturas, com tempos em SEGUNDOS e alturas em números MIDI (60 = Dó central).
Isso permite que a UI, a pontuação e o futuro suporte a outros instrumentos
reaproveitem o mesmo código.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Note:
    start: float          # segundos
    end: float            # segundos
    midi: float           # altura MIDI (pode ser fracionária, ex.: 60.5)
    lyric: str = ""       # sílaba/palavra cantada nesta nota
    golden: bool = False  # nota "dourada" (vale mais pontos, como no UltraStar)
    phrase_end: bool = False  # última nota de uma frase (quebra de linha da letra)

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Voice:
    name: str
    notes: list[Note] = field(default_factory=list)
    instrument: str = "voz"   # futuro: "guitarra", "baixo", "teclado", "bateria"

    def sort(self) -> None:
        self.notes.sort(key=lambda n: n.start)

    def note_at(self, t: float) -> Optional[Note]:
        """Nota ativa no tempo t (busca binária)."""
        lo, hi = 0, len(self.notes) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            n = self.notes[mid]
            if t < n.start:
                hi = mid - 1
            elif t >= n.end:
                lo = mid + 1
            else:
                return n
        return None

    def phrases(self, max_notes: int = 16) -> list[list[Note]]:
        """Agrupa as notas em frases para exibir a letra (karaokê)."""
        if not self.notes:
            return []
        durs = sorted(n.duration for n in self.notes)
        med = durs[len(durs) // 2]
        explicit = any(n.phrase_end for n in self.notes)
        out, cur = [], []
        for i, n in enumerate(self.notes):
            if cur and (n.start - cur[-1].end > 0.8 or len(cur) >= max_notes):
                out.append(cur); cur = []
            cur.append(n)
            nxt = self.notes[i + 1] if i + 1 < len(self.notes) else None
            if explicit:
                brk = n.phrase_end
            else:
                brk = n.duration >= 1.8 * med and len(cur) >= 4
            if brk and nxt is not None:
                out.append(cur); cur = []
        if cur:
            out.append(cur)
        return out

    def pitch_range(self) -> tuple[float, float]:
        if not self.notes:
            return (60, 72)
        ps = [n.midi for n in self.notes]
        return (min(ps), max(ps))


@dataclass
class Song:
    title: str = "Sem título"
    artist: str = ""
    voices: list[Voice] = field(default_factory=list)
    audio_path: Optional[str] = None   # acompanhamento (mp3/ogg/wav), se houver
    audio_offset: float = 0.0          # segundos a somar ao relógio do áudio

    @property
    def duration(self) -> float:
        ends = [n.end for v in self.voices for n in v.notes]
        return max(ends) if ends else 0.0

    def pitch_range(self) -> tuple[float, float]:
        rs = [v.pitch_range() for v in self.voices if v.notes]
        if not rs:
            return (60, 72)
        return (min(r[0] for r in rs), max(r[1] for r in rs))

    def transpose(self, semitones: float) -> None:
        for v in self.voices:
            for n in v.notes:
                n.midi += semitones

    def summary(self) -> str:
        lines = [f"{self.title}" + (f" — {self.artist}" if self.artist else ""),
                 f"Duração: {self.duration:.1f}s"]
        for i, v in enumerate(self.voices, 1):
            lo, hi = v.pitch_range()
            from .pitch import midi_to_name
            lines.append(f"  [{i}] {v.name}: {len(v.notes)} notas, "
                         f"{midi_to_name(lo)}–{midi_to_name(hi)}")
        return "\n".join(lines)
