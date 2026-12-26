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
    hand: Optional[str] = None   # teclado/bateria: "D" direita, "E" esquerda, "P" pé
    velocity: int = 100    # força (MIDI); ainda não pontua
    tone: str = ""         # guitarra: timbre ("limpo", "distorcao" ou "" = não se sabe)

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
    voices: tuple = ()               # todas as vozes que ela toca (vazio = só voice_idx)


@dataclass
class Voice:
    name: str
    notes: list[Note] = field(default_factory=list)
    instrument: str = "voz"   # "voz", "guitarra", "baixo", "teclado", "bateria", "outro"
    # guitarra/baixo: afinação das cordas soltas em MIDI, da mais grave à mais aguda (vinda
    # da partitura; None = a padrão do instrumento)
    tuning: Optional[tuple] = None
    # curva de altura real (ex.: extraída da faixa isolada): tempos (s) e MIDI (nan = silêncio)
    curve_t: Optional[np.ndarray] = None
    curve_m: Optional[np.ndarray] = None

    def sort(self) -> None:
        self.notes.sort(key=lambda n: n.start)

    def tone_runs(self) -> list[tuple[float, float, str]]:
        """[(início, fim, timbre)]: os trechos de guitarra limpa e com distorção, na ordem."""
        out: list[tuple[float, float, str]] = []
        for n in self.notes:
            if not n.tone:
                continue
            if out and out[-1][2] == n.tone:
                out[-1] = (out[-1][0], max(out[-1][1], n.end), n.tone)
            else:
                out.append((n.start, n.end, n.tone))
        return out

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
    sections: list = field(default_factory=list)     # (tempo em s, nome): Intro, Verse, Chorus…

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
            if v.instrument == "bateria":     # na bateria a "altura" é a peça: não transpõe
                continue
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
        """Resumo para o terminal (em inglês)."""
        from .i18n import tt
        lines = [f"{self.title}" + (f" — {self.artist}" if self.artist else ""),
                 f"Length: {self.duration:.1f}s"]
        extra = describe_extra(self.key, self.bpm, self.a4_hz)
        if extra:
            lines.append(extra)
        for i, v in enumerate(self.voices, 1):
            lo, hi = v.pitch_range()
            from .pitch import midi_to_name
            lines.append(f"  [{i}] {tt(v.name)}: {len(v.notes)} notes, "
                         f"{midi_to_name(lo)}–{midi_to_name(hi)}")
        if self.stems:
            lines.append("Tracks:")
            for st in self.stems:
                link = f" → voice {st.voice_idx + 1}" if st.voice_idx is not None else ""
                lines.append(f"  - {tt(st.name)} ({tt(st.kind)}){link}  [{st.duration:.0f}s]")
        return "\n".join(lines)


def describe_extra(key: str = "", bpm: float = 0.0, a4_hz: float = 0.0) -> str:
    """'C minor · 120 bpm · Lá = 427 Hz' (a afinação só aparece se não for 440 Hz)."""
    parts = [key] if key else []
    if bpm:
        parts.append(f"{bpm:g} bpm")
    if a4_hz and abs(a4_hz - 440) >= 0.5:
        from .i18n import tt
        parts.append(tt("Lá = {0:g} Hz", a4_hz))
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


class TimeMap:
    """Mapa de tempo partitura → gravação: pontos (tempo na partitura, tempo no áudio),
    ambos crescentes. Entre os pontos é linear; fora deles segue a inclinação do
    trecho da ponta. Um ponto só = deslocamento constante. Vem da `[sincronia]` do
    openjam.toml (gerada por `ferramentas/sincronizar.py`)."""

    def __init__(self, points=()):
        pts = sorted((float(s), float(a)) for s, a in points)
        clean: list[tuple[float, float]] = []
        for s, a in pts:                       # descarta o que quebraria a ordem
            if clean and (s <= clean[-1][0] + 1e-6 or a <= clean[-1][1] + 1e-6):
                continue
            clean.append((s, a))
        self.points = clean
        self._s = np.array([p[0] for p in clean], float)
        self._a = np.array([p[1] for p in clean], float)

    def __bool__(self) -> bool:
        return bool(self.points)

    @property
    def skips(self) -> list[tuple[float, float]]:
        """Trechos da partitura que a gravação não tem (um vídeo mais curto, por exemplo): vários
        segundos espremidos num instante. As notas dali não têm onde soar."""
        out: list[tuple[float, float]] = []
        for (s0, a0), (s1, a1) in zip(self.points, self.points[1:]):
            if s1 - s0 > 0.4 and a1 - a0 < 0.2 * (s1 - s0):
                if out and s0 - out[-1][1] < 1e-3:
                    out[-1] = (out[-1][0], s1)
                else:
                    out.append((s0, s1))
        return out

    def has_place(self, t: float) -> bool:
        """O tempo `t` da partitura existe na gravação?"""
        return not any(a - 1e-6 <= t < b - 0.02 for a, b in self.skips)

    def _map(self, x, xs, ys):
        x = np.asarray(x, float)
        if len(xs) == 0:
            return x
        if len(xs) == 1:
            return x + (ys[0] - xs[0])
        y = np.interp(x, xs, ys)
        k0 = (ys[1] - ys[0]) / (xs[1] - xs[0])
        k1 = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
        y = np.where(x < xs[0], ys[0] + (x - xs[0]) * k0, y)
        return np.where(x > xs[-1], ys[-1] + (x - xs[-1]) * k1, y)

    def __call__(self, t):
        y = self._map(t, self._s, self._a)
        return float(y) if np.ndim(y) == 0 else y

    def inverse(self, t):
        y = self._map(t, self._a, self._s)
        return float(y) if np.ndim(y) == 0 else y

    def apply(self, song: "Song") -> None:
        """Leva a partitura para o tempo da gravação: notas, curvas, tempos e cifras.
        A letra .lrc já está no tempo do áudio e não muda."""
        if not self.points:
            return
        cut = self.skips
        if cut:
            ok = lambda t: not any(a - 1e-6 <= t < b - 0.02 for a, b in cut)       # noqa: E731
            for v in song.voices:
                v.notes = [n for n in v.notes if ok(n.start)]
            song.beats = [x for x in song.beats if ok(x[0])]
            song.chords = [x for x in song.chords if ok(x[0])]
            song.sections = [x for x in song.sections if ok(x[0])]
        for v in song.voices:          # todas as notas de uma vez (rápido em músicas longas)
            if v.notes:
                st = self(np.array([n.start for n in v.notes], float))
                en = self(np.array([n.end for n in v.notes], float))
                for n, s, e in zip(v.notes, st.tolist(), en.tolist()):
                    n.start, n.end = s, max(e, s + 0.005)
            if v.curve_t is not None:
                v.curve_t = self(np.asarray(v.curve_t))
        if song.beats:
            bt = self(np.array([t for t, _ in song.beats], float))
            song.beats = [(t, b) for t, (_, b) in zip(np.atleast_1d(bt).tolist(), song.beats)]
        if song.chords:
            ct = self(np.array([t for t, _ in song.chords], float))
            song.chords = [(t, c) for t, (_, c) in zip(np.atleast_1d(ct).tolist(), song.chords)]
        song.sections = [(float(self(t)), c) for t, c in song.sections]


TONES = {"limpo": "Limpa", "distorcao": "Distorção"}      # timbre da guitarra → nome na tela


def merge_voices(voices: list["Voice"], prefer: Optional[int] = None, name: str = "") -> "Voice":
    """Junta trilhas numa só (ex.: a guitarra limpa e a com distorção do mesmo guitarrista). Cada
    nota guarda o seu timbre. `prefer`: qual delas vale quando duas tocam ao mesmo tempo (None = as
    notas de todas ficam)."""
    from dataclasses import replace
    busy: list[list[float]] = []
    if prefer is not None:
        for n in voices[prefer].notes:         # pausas de até 1,5 s ainda são "está tocando"
            if busy and n.start - busy[-1][1] < 1.5:
                busy[-1][1] = max(busy[-1][1], n.end)
            else:
                busy.append([n.start, n.end])
    keep = []
    for k, v in enumerate(voices):
        for n in v.notes:
            if prefer is not None and k != prefer and any(n.start < b and n.end > a for a, b in busy):
                continue
            m = replace(n)
            if hasattr(n, "_orig"):
                m._orig = n._orig              # type: ignore[attr-defined]
            keep.append(m)
    keep.sort(key=lambda n: (n.start, -n.midi))
    for a, b in zip(keep, keep[1:]):
        if abs(a.start - b.start) < 1e-4:
            b.scored = False
    return replace(voices[0], name=name or merged_name([v.name for v in voices]), notes=keep,
                   curve_t=None, curve_m=None)


def merged_name(names: list[str]) -> str:
    """"Clean Lead Guitar" + "Lead Guitar" → "Lead Guitar"; nomes diferentes → "A + B"."""
    short = min(names, key=len)
    return short if all(short.lower() in n.lower() for n in names) else " + ".join(dict.fromkeys(names))


def apply_note_edits(song: "Song", edits) -> None:
    """Correções de notas feitas na ferramenta de sincronia (`[[nota]]` do openjam.toml),
    no tempo da PARTITURA: cada uma acha a nota pela trilha (1, 2, …), pelo início
    original e pela altura, e a apaga (`apagar = true`) ou muda o início (`mover`, em s) e
    a duração (`duracao`, em s). O arquivo da partitura não é alterado."""
    targets = []
    for e in edits or []:
        vi = int(e.get("trilha", 0)) - 1
        if not 0 <= vi < len(song.voices):
            continue
        t, m = float(e.get("tempo", -1)), float(e.get("altura", -1))
        n = next((n for n in song.voices[vi].notes
                  if abs(n.start - t) < 0.003 and abs(n.midi - m) < 0.01), None)
        if n is not None:
            targets.append((vi, n, e))          # acha todas antes de mexer em alguma
    for vi, n, e in targets:
        if e.get("apagar"):
            if n in song.voices[vi].notes:
                song.voices[vi].notes.remove(n)
            continue
        dur = float(e["duracao"]) if e.get("duracao") is not None else n.end - n.start
        n.start = n.start + float(e.get("mover", 0.0))
        n.end = n.start + max(0.02, dur)
    for v in song.voices:
        v.sort()
