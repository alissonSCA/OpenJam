"""Modelo interno de música, independente do formato de arquivo.

Toda importação (MIDI, MusicXML, UltraStar, WAV...) converte para estas
estruturas, com tempos em SEGUNDOS e alturas em números MIDI (60 = Dó central).
Isso permite que a UI, a pontuação e o futuro suporte a outros instrumentos
reaproveitem o mesmo código.
"""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np


@dataclass
class Note:
    start: float          # segundos
    end: float            # segundos
    midi: float           # altura MIDI (pode ser fracionária, ex.: 60.5)
    lyric: str = ""       # sílaba/palavra cantada nesta nota
    golden: bool = False  # nota "dourada" (vale mais pontos, como no UltraStar)
    phrase_end: bool = False  # última nota de uma frase (quebra de linha da letra)
    string: Optional[int] = None  # guitarra: corda (1 = Mi agudo … 6 = Mi grave)
    fret: Optional[int] = None    # guitarra: casa (0 = corda solta)
    legato: bool = False   # chega sem palhetada (hammer-on, pull-off, slide ligado)
    bend: float = 0.0      # bend: quantos semitons a nota sobe
    scored: bool = True    # False = só aparece (ex.: notas de baixo de um acorde, por ora)

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Stem:
    """Uma faixa de áudio separada (voz isolada, bateria, piano...)."""
    path: str
    name: str
    kind: str = "acompanhamento"     # "voz" (cantável) ou "acompanhamento"
    voice_idx: Optional[int] = None  # voz da música a que esta faixa corresponde
    gain: float = 1.0
    offset: float = 0.0              # segundos (positivo = faixa começa depois)
    duration: float = 0.0


@dataclass
class Voice:
    name: str
    notes: list[Note] = field(default_factory=list)
    instrument: str = "voz"   # "voz", "guitarra", "baixo"; futuro: "teclado", "bateria"
    # guitarra/baixo: afinação das cordas soltas em MIDI, da mais grave à mais aguda (vinda
    # da partitura; None = a padrão do instrumento)
    tuning: Optional[tuple] = None
    # curva de altura real (ex.: extraída da faixa isolada): tempos (s) e MIDI (nan = silêncio)
    curve_t: Optional[np.ndarray] = None
    curve_m: Optional[np.ndarray] = None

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
    stems: list[Stem] = field(default_factory=list)  # faixas separadas (multitrack)
    lyrics: list = field(default_factory=list)       # LyricLine (letra .lrc), opcional
    # grade rítmica: (tempo em s, True = início de compasso). Vazia se a fonte não tem
    # andamento (gravações/faixas sem partitura).
    beats: list[tuple[float, bool]] = field(default_factory=list)
    # informações extras (ex.: do nome dado pelo Moises): tom, andamento e afinação do Lá
    key: str = ""
    bpm: float = 0.0
    a4_hz: float = 0.0
    source_path: Optional[str] = None  # arquivo/pasta de onde a música veio
    # faixas já renderizadas (ex.: acompanhamento dos exercícios): (nome, áudio float, tipo)
    audio_tracks: list = field(default_factory=list)
    # refaz `audio_tracks` numa outra tonalidade (semitons) — permite transpor exercícios
    backing_fn: Optional[Callable[[int], list]] = None
    chords: list = field(default_factory=list)       # (tempo em s, cifra), se houver
    guide_gain: float = 1.0   # volume da guia sintetizada (exercícios: baixo)

    def beats_between(self, t0: float, t1: float) -> list[tuple[float, bool]]:
        i = bisect_left(self.beats, (t0, False))
        out = []
        while i < len(self.beats) and self.beats[i][0] <= t1:
            out.append(self.beats[i]); i += 1
        return out

    @property
    def duration(self) -> float:
        ends = [n.end for v in self.voices for n in v.notes]
        ends += [st.offset + st.duration for st in self.stems]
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
            if v.curve_m is not None:
                v.curve_m = np.asarray(v.curve_m) + semitones

    @property
    def has_recorded_audio(self) -> bool:
        """Áudio gravado (acompanhamento, faixas) não muda de andamento sem distorcer."""
        return bool(self.audio_path or self.stems
                    or (self.audio_tracks and self.backing_fn is None))

    def scale_tempo(self, factor: float) -> None:
        """Muda o andamento: factor 0.8 = 80% da velocidade (tudo fica 1,25× mais longo).
        Só para músicas sem áudio gravado (partituras: a banda é sintetizada das notas)."""
        if factor <= 0 or abs(factor - 1.0) < 1e-6:
            return
        if self.has_recorded_audio:
            raise ValueError("a música tem áudio gravado: o andamento não pode mudar")
        k = 1.0 / factor
        for v in self.voices:
            for n in v.notes:
                n.start *= k; n.end *= k
            if v.curve_t is not None:
                v.curve_t = np.asarray(v.curve_t) * k
        self.beats = [(t * k, b) for t, b in self.beats]
        self.chords = [(t * k, c) for t, c in self.chords]
        for ln in self.lyrics:
            ln.start *= k; ln.end *= k
            for w in getattr(ln, "words", []):
                w.start *= k
        if self.bpm:
            self.bpm *= factor

    def summary(self) -> str:
        lines = [f"{self.title}" + (f" — {self.artist}" if self.artist else ""),
                 f"Duração: {self.duration:.1f}s"]
        extra = describe_extra(self.key, self.bpm, self.a4_hz)
        if extra:
            lines.append(extra)
        for i, v in enumerate(self.voices, 1):
            lo, hi = v.pitch_range()
            from .pitch import midi_to_name
            lines.append(f"  [{i}] {v.name}: {len(v.notes)} notas, "
                         f"{midi_to_name(lo)}–{midi_to_name(hi)}")
        if self.stems:
            lines.append("Faixas:")
            for st in self.stems:
                link = f" → voz {st.voice_idx + 1}" if st.voice_idx is not None else ""
                lines.append(f"  - {st.name} ({st.kind}){link}  [{st.duration:.0f}s]")
        return "\n".join(lines)


def describe_extra(key: str = "", bpm: float = 0.0, a4_hz: float = 0.0) -> str:
    """'C minor · 120 bpm · Lá = 427 Hz' (a afinação só aparece se não for 440 Hz)."""
    parts = [key] if key else []
    if bpm:
        parts.append(f"{bpm:g} bpm")
    if a4_hz and abs(a4_hz - 440) >= 0.5:
        parts.append(f"Lá = {a4_hz:g} Hz")
    return " · ".join(parts)


def regular_beats(anchor: float, sec_per_beat: float, beats_per_bar: int,
                  until: float, since: float = 0.0) -> list[tuple[float, bool]]:
    """Grade de andamento constante; `anchor` é um início de compasso. Estende-se
    para trás até `since` (contagem antes da primeira nota)."""
    if sec_per_beat <= 0:
        return []
    k = -int((anchor - since) // sec_per_beat)
    out = []
    while True:
        t = anchor + k * sec_per_beat
        if t > until:
            return out
        if t >= since - 1e-9:
            out.append((t, k % beats_per_bar == 0))
        k += 1
