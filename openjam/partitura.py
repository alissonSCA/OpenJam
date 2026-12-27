"""Partitura editável e gravação em MusicXML: o que está por trás do editor (`score_editor.py`).

A música vira uma `Score`: posições e durações em TICKS (960 por semínima, o bastante para tercinas,
quintinas e semifusas exatas), andamentos e compassos como no arquivo. `open_score` lê o que o
OpenJam lê (MusicXML, Guitar Pro, MIDI ou a partitura de dentro de um pacote de faixas) e
`save_score` grava MusicXML — conferindo, antes de trocar o arquivo, que a música lida de volta é a
mesma. Num pacote, o tempo de cada nota não muda, então a `[sincronia]` com a gravação continua
valendo; a partitura original fica guardada dentro dele.

    sc = open_score("musica.zip")
    retune(sc.tracks[4], BASS_STD)         # afinação normal, mesmo som
    save_score(sc)
"""
from __future__ import annotations

import copy
import os
import re
import tempfile
import zipfile
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Optional
from xml.sax.saxutils import escape

from .model import Note, Song, Voice

TPQ = 960
KINDS = ("voz", "guitarra", "baixo", "teclado", "bateria")
STRINGED = ("guitarra", "baixo")
GTR_STD, BASS_STD, BASS5_STD = (40, 45, 50, 55, 59, 64), (28, 33, 38, 43), (23, 28, 33, 38, 43)
STD = {"guitarra": GTR_STD, "baixo": BASS_STD}
MAX_FRET = 24
SCORE_EXT = (".musicxml", ".xml", ".mxl", ".gp3", ".gp4", ".gp5", ".gpx", ".gp", ".mid", ".midi", ".mscz")
SCORE_NAME, ORIGINAL = "partitura.musicxml", "partitura-original"


@dataclass(eq=False)
class ENote:
    t: int                          # início (ticks)
    d: int                          # duração (ticks)
    p: int                          # altura MIDI; na bateria, a nota General MIDI da peça
    lyric: str = ""                 # sílaba; "can-" continua na próxima nota
    string: Optional[int] = None    # 1 = a mais aguda
    fret: Optional[int] = None
    legato: bool = False
    bend: float = 0.0
    tone: str = ""
    hand: Optional[str] = None      # teclado: "D" ou "E"

    @property
    def end(self) -> int:
        return self.t + self.d


@dataclass(eq=False)
class Track:
    kind: str
    name: str
    notes: list[ENote] = field(default_factory=list)
    tuning: Optional[tuple] = None  # cordas soltas, da grave à aguda
    src: Optional[int] = None       # que trilha era no arquivo aberto (0, 1…)

    def sort(self):
        self.notes.sort(key=lambda n: (n.t, -n.p))


@dataclass(eq=False)
class Score:
    title: str = ""
    artist: str = ""
    tempos: list = field(default_factory=lambda: [(0, 90.0)])        # (tick, bpm)
    bars: list = field(default_factory=list)                         # (início, fim, tempos, unidade)
    sections: list = field(default_factory=list)                     # (tick, nome)
    tracks: list[Track] = field(default_factory=list)
    path: Optional[str] = None      # o arquivo aberto (o .zip ou a pasta, se for um pacote)
    package: bool = False
    score_name: str = ""            # nome da partitura dentro do pacote

    # ---- tempo
    def __post_init__(self):
        self.tempo_changed()

    def tempo_changed(self):
        self._q = [t for t, _ in self.tempos]
        self._s = [0.0]
        for (t0, b0), (t1, _) in zip(self.tempos, self.tempos[1:]):
            self._s.append(self._s[-1] + (t1 - t0) / TPQ * 60.0 / b0)

    def seconds(self, tick: float) -> float:
        i = max(0, bisect_right(self._q, tick) - 1)
        return self._s[i] + (tick - self._q[i]) / TPQ * 60.0 / self.tempos[i][1]

    def ticks(self, sec: float) -> float:
        i = max(0, bisect_right(self._s, sec + 1e-9) - 1)
        return self._q[i] + (sec - self._s[i]) * self.tempos[i][1] / 60.0 * TPQ

    # ---- compassos
    @property
    def end(self) -> int:
        return self.bars[-1][1] if self.bars else 0

    def used_end(self) -> int:
        return max((n.end for tr in self.tracks for n in tr.notes), default=0)

    def ensure_bars(self, tick: int) -> None:
        """Acrescenta compassos (como o último) até passar de `tick`."""
        if not self.bars:
            self.bars = [(0, 4 * TPQ, 4, 4)]
        while self.end < tick:
            _a, b, n, u = self.bars[-1]
            self.bars.append((b, b + n * 4 * TPQ // u, n, u))

    def bar_at(self, tick: int) -> int:
        return max(0, min(len(self.bars) - 1, bisect_right([b[0] for b in self.bars], tick) - 1))

    def set_meter(self, num: int, unit: int) -> None:
        """Um compasso só na música toda (partitura nova)."""
        need, self.bars = max(self.used_end(), 1), [(0, num * 4 * TPQ // unit, num, unit)]
        self.ensure_bars(need)

    def snapshot(self):
        return copy.deepcopy((self.title, self.artist, self.tempos, self.bars, self.sections, self.tracks))

    def restore(self, snap) -> None:
        self.title, self.artist, self.tempos, self.bars, self.sections, self.tracks = copy.deepcopy(snap)
        self.tempo_changed()

    def to_voice(self, tr: Track) -> Voice:
        """A trilha em segundos, para tocar."""
        return Voice(tr.name, [Note(self.seconds(n.t), self.seconds(n.end), n.p, n.lyric, string=n.string, fret=n.fret,
                                    hand=n.hand, tone=n.tone) for n in tr.notes], instrument=tr.kind, tuning=tr.tuning)


# ------------------------------------------------------------------- abrir
def new_score(kind: str, title: str = "", name: str = "") -> Score:
    sc = Score(title)
    sc.ensure_bars(8 * 4 * TPQ)
    sc.tracks.append(Track(kind, name or kind.capitalize(), tuning=STD.get(kind)))
    return sc


def _grid_from_beats(beats) -> tuple[list, list]:
    """Sem a grade do arquivo: cada tempo da música vira uma semínima, com o seu andamento."""
    ts = [t for t, _ in beats]
    tempos = [(i, 60.0 / (b - a)) for i, (a, b) in enumerate(zip(ts, ts[1:])) if b - a > 1e-6]
    strong = [i for i, (_, s) in enumerate(beats) if s] or [0]
    if strong[0]:
        strong.insert(0, 0)
    if strong[-1] < len(ts) - 1:
        strong.append(len(ts) - 1)
    return tempos, [(a, b, b - a, 4) for a, b in zip(strong, strong[1:])]


def from_song(song: Song) -> Score:
    tempos, bars = getattr(song, "_grid", None) or (_grid_from_beats(song.beats) if len(song.beats) > 2 else ([], []))
    tick = lambda q: int(round(q * TPQ))
    changes: list = []
    for q, bpm in tempos or [(0.0, 120.0)]:
        if changes and changes[-1][0] == tick(q):
            changes[-1] = (tick(q), bpm)
        elif not changes or abs(changes[-1][1] - bpm) > 1e-9:
            changes.append((tick(q), bpm))
    if changes[0][0]:
        changes.insert(0, (0, changes[0][1]))
    sc = Score(song.title or "", song.artist or "", changes, [(tick(a), tick(b), int(n), int(u)) for a, b, n, u in bars
                                                              if b > a])
    sc.sections = [(int(round(sc.ticks(s))), name) for s, name in song.sections]
    for i, v in enumerate(song.voices):
        kind = v.instrument if v.instrument in KINDS else "teclado"
        tr = Track(kind, v.name, src=i, tuning=tuple(sorted(v.tuning)) if v.tuning and kind in STRINGED else None)
        for n in v.notes:
            t = max(0, int(round(sc.ticks(n.start))))
            d = max(1, int(round(sc.ticks(n.end))) - t)
            tr.notes.append(ENote(t, TPQ // 4 if kind == "bateria" else d, int(round(n.midi)), n.lyric, n.string, n.fret,
                                  n.legato, n.bend, n.tone, n.hand))
        if kind in STRINGED:
            tr.tuning = tr.tuning or STD[kind]
            place(tr, [n for n in tr.notes if n.string is None or n.fret is None])
        tr.sort()
        sc.tracks.append(tr)
    sc.ensure_bars(max(sc.used_end(), 1))
    return sc


def _score_in(names: list[str], man: dict) -> Optional[str]:
    if man.get("partitura") in names:
        return man["partitura"]
    return next((n for n in sorted(names) if n.lower().endswith(SCORE_EXT[:-1])), None)


def open_score(path: str) -> Score:
    """Abre uma partitura, ou a que está dentro de um pacote de faixas (.zip ou pasta)."""
    from .sincronia import load_score, read_manifest
    if not (os.path.isdir(path) or path.lower().endswith(".zip")):
        sc = from_song(load_score(path)[0])
        sc.path = os.path.abspath(path)
        return sc
    with tempfile.TemporaryDirectory() as tmp:
        folder = path
        if not os.path.isdir(path):                      # só a partitura e o manifesto: as faixas são grandes
            folder = tmp
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    n = os.path.basename(info.filename)
                    if n.lower().endswith((*SCORE_EXT, ".toml")):
                        with open(os.path.join(tmp, n), "wb") as f:
                            f.write(z.read(info))
        _text, man = read_manifest(folder)
        name = _score_in(os.listdir(folder), man)
        if name is None:
            raise NoScore()
        song = load_score(os.path.join(folder, name))[0]
        if man.get("nota"):                              # correções feitas em Preparar música: já entram aqui
            from .model import apply_note_edits
            apply_note_edits(song, man["nota"])
        sc = from_song(song)
    sc.path, sc.package, sc.score_name = os.path.abspath(path), True, name
    sc.title, sc.artist = man.get("titulo") or sc.title, man.get("artista") or sc.artist
    return sc


class NoScore(ValueError):
    """O pacote só tem faixas de áudio."""


# ---------------------------------------------------------- cordas, casas e afinação
def open_midi(tuning, string: int) -> int:
    return tuning[len(tuning) - string]


def positions(p: int, tuning) -> list[tuple[int, int]]:
    n = len(tuning)
    return [(n - k, p - m) for k, m in enumerate(tuning) if 0 <= p - m <= MAX_FRET]


def fits(p: int, tuning) -> int:
    """`p`, ou a oitava mais perto que cabe no braço."""
    lo, hi = min(tuning), max(tuning) + MAX_FRET
    while p < lo:
        p += 12
    while p > hi:
        p -= 12
    return p


def place(tr: Track, notes: list[ENote]) -> int:
    """Escolhe corda e casa: na mesma corda se der; senão, perto de onde a mão está, sem duas notas
    do mesmo ataque na mesma corda. O que não cabe muda de oitava. Devolve quantas mudaram."""
    todo = {id(n) for n in notes}
    tuning, moved, hand = tr.tuning, 0, 3.0
    groups: dict[int, list[ENote]] = {}
    for n in tr.notes:
        groups.setdefault(n.t, []).append(n)
    for t in sorted(groups):
        g = groups[t]
        busy = {n.string for n in g if id(n) not in todo}
        for n in sorted((n for n in g if id(n) in todo), key=lambda n: len(positions(n.p, tuning))):
            p = fits(n.p, tuning)
            if p != n.p:                                  # mudou de oitava: a corda antiga já não diz nada
                n.p, n.string, moved = p, None, moved + 1
            opts = positions(p, tuning)
            free = [o for o in opts if o[0] not in busy] or opts
            same = next((o for o in free if o[0] == n.string and o[1] <= 15), None)
            n.string, n.fret = same or min(free, key=lambda o: ((abs(o[1] - hand) if o[1] else 1.5) + 0.15 * o[1]))
            busy.add(n.string)
        fretted = [n.fret for n in g if n.fret]
        if fretted:
            hand = 0.5 * hand + 0.5 * sum(fretted) / len(fretted)
    return moved


def retune(tr: Track, tuning, keep: str = "som") -> int:
    """Muda a afinação. `keep="som"`: as notas continuam as mesmas e as casas mudam (o que não cabe
    muda de oitava); `keep="casas"`: as casas ficam e o som muda. Devolve quantas mudaram de oitava."""
    tuning = tuple(sorted(int(m) for m in tuning))
    if keep == "casas" and all(n.string and n.string <= len(tuning) for n in tr.notes):
        tr.tuning = tuning
        for n in tr.notes:
            n.p = open_midi(tuning, n.string) + n.fret
        tr.sort()
        return 0
    tr.tuning = tuning
    moved = place(tr, tr.notes)
    tr.sort()
    return moved


def out_of_reach(tr: Track, tuning) -> int:
    """Quantas notas não cabem no braço com esta afinação."""
    return sum(fits(n.p, tuning) != n.p for n in tr.notes)


def shift(tr: Track, semitones: int) -> None:
    """Sobe ou desce a trilha toda (teclado e voz; na guitarra, as casas são refeitas)."""
    for n in tr.notes:
        n.p += semitones
    if tr.kind in STRINGED:
        place(tr, tr.notes)
    tr.sort()


def change_kind(tr: Track, kind: str) -> int:
    """A mesma música noutro instrumento (guitarra → teclado…). Devolve quantas notas mudaram de oitava."""
    if kind == tr.kind or "bateria" in (kind, tr.kind):
        return 0
    old, tr.kind = tr.kind, kind
    if kind in STRINGED:
        tr.tuning = STD[kind]
        for n in tr.notes:
            n.string = n.fret = n.hand = None
        if old != kind and tr.notes:                     # a trilha inteira, por oitavas, para a região do instrumento
            mid = sorted(n.p for n in tr.notes)[len(tr.notes) // 2]
            want = tr.tuning[0] + (12 if kind == "baixo" else 19)
            k = round((want - mid) / 12) * 12
            if k and (mid < tr.tuning[0] or mid > max(tr.tuning) + 12):
                for n in tr.notes:
                    n.p += k
        return place(tr, tr.notes)
    tr.tuning = None
    for n in tr.notes:
        n.string = n.fret = n.hand = None
        n.legato, n.bend, n.tone = False, 0.0, ""
    if kind == "voz":
        tr.notes = one_at_a_time(tr.notes)
    return 0


def one_at_a_time(notes: list[ENote]) -> list[ENote]:
    """Voz: de cada ataque fica a mais aguda; uma nota acaba quando começa a próxima."""
    out: list[ENote] = []
    for n in sorted(notes, key=lambda n: (n.t, -n.p)):
        if out and out[-1].t == n.t:
            continue
        if out and out[-1].end > n.t:
            out[-1].d = n.t - out[-1].t
        out.append(n)
    return out


# --------------------------------------------------------------- MusicXML: escrever
_TYPES = {4 * TPQ: "whole", 2 * TPQ: "half", TPQ: "quarter", TPQ // 2: "eighth", TPQ // 4: "16th", TPQ // 8: "32nd",
          TPQ // 16: "64th"}
FIG: dict[int, tuple] = {}
for _t, _n in _TYPES.items():
    FIG[_t] = (_n, 0, None)
    FIG[_t * 3 // 2] = (_n, 1, None)
for _t, _n in _TYPES.items():
    FIG.setdefault(_t * 2 // 3, (_n, 0, (3, 2)))
    FIG.setdefault(_t * 4 // 5, (_n, 0, (5, 4)))
_PLAIN = sorted((t for t, f in FIG.items() if f[2] is None), reverse=True)
_NAMES = "C C D D E F F G G A A B".split()
_SHARP = (0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0)
# peça → (posição na pauta de percussão, cabeça em x)
_DRUM_POS = {"bumbo": ("F", 4, 0), "caixa": ("C", 5, 0), "surdo": ("A", 4, 0), "tom2": ("D", 5, 0), "tom1": ("E", 5, 0),
             "chimbal": ("G", 5, 1), "ataque": ("A", 5, 1), "conducao": ("F", 5, 1)}
_PROGRAM = {"voz": 54, "baixo": 34, "teclado": 1}                       # General MIDI, 1–128
_SOUND = {"voz": "voice.vocals", "baixo": "pluck.bass.electric", "teclado": "keyboard.piano",
          "guitarra": "pluck.guitar.electric", "bateria": "drum.group.set"}
_TONE_INST = {"limpo": ("Electric Guitar (clean)", 28), "distorcao": ("Distortion Guitar", 31), "": ("Guitar", None)}


def figures(d: int) -> list[tuple[int, Optional[tuple]]]:
    """Duração → figuras escritas. Uma duração sem escrita simples vai inteira, sem figura."""
    if d in FIG:
        return [(d, FIG[d])]
    out, rest = [], d
    while rest and len(out) < 3:
        f = rest if rest in FIG else next((t for t in _PLAIN if t <= rest), None)
        if f is None:
            break
        out.append((f, FIG[f]))
        rest -= f
    return out if not rest else [(d, None)]


def _fig_xml(fig) -> str:
    if fig is None:
        return ""
    name, dots, tm = fig
    return (f"<type>{name}</type>" + "<dot/>" * dots + (
        f"<time-modification><actual-notes>{tm[0]}</actual-notes><normal-notes>{tm[1]}</normal-notes>"
        "</time-modification>" if tm else ""))


def _pitch(tag: str, p: int, pre: str = "") -> str:
    alter = f"<{pre}alter>1</{pre}alter>" if _SHARP[p % 12] else ""
    body = f"<{pre}step>{_NAMES[p % 12]}</{pre}step>{alter}<{pre}octave>{p // 12 - 1}</{pre}octave>"
    return f"<{tag}>{body}</{tag}>" if tag else body


def _layers(pieces: list[tuple]) -> list[list[list[tuple]]]:
    """Peças (início, duração, …) → camadas sem sobreposição; notas iguais no tempo formam acorde."""
    chords: dict = {}
    for p in pieces:
        chords.setdefault((p[0], p[1]), []).append(p)
    layers: list[list] = []
    ends: list[int] = []
    for (t, d), c in sorted(chords.items(), key=lambda kv: (kv[0][0], -kv[0][1])):
        i = next((i for i, e in enumerate(ends) if e <= t), None)
        if i is None:
            layers.append([])
            ends.append(0)
            i = len(ends) - 1
        layers[i].append(c)
        ends[i] = t + d
    return layers


class _PartWriter:
    def __init__(self, sc: Score, tr: Track, pid: str, first: bool):
        self.sc, self.tr, self.pid, self.first = sc, tr, pid, first
        self.cont = False                                 # sílaba no meio de uma palavra
        self.tones = sorted({n.tone for n in tr.notes} or {""}, key=("limpo", "distorcao", "").index) \
            if tr.kind == "guitarra" else []
        notes = sorted(tr.notes, key=lambda n: (n.t, -n.p))
        if tr.kind == "voz":
            notes = one_at_a_time([copy.copy(n) for n in notes])
        self.hammer: set[int] = set()                     # a nota ANTES de um ligado avisa que vem um
        last: dict = {}
        for n in notes:
            if n.legato and n.string in last:
                self.hammer.add(id(last[n.string]))
            last[n.string] = n
        if tr.kind == "bateria":                          # a batida dura até a próxima, no máximo uma semicolcheia
            times = sorted({n.t for n in notes})
            gap = {a: min(TPQ // 4, b - a) for a, b in zip(times, times[1:])}
            notes = [ENote(n.t, gap.get(n.t, TPQ // 4), n.p) for n in notes]
        self.pieces: dict[tuple[int, int], list] = {}     # (compasso, pauta) → [(início, dur, nota, emenda antes, depois)]
        for n in notes:
            t, first_piece = n.t, True
            staff = (2 if (n.hand or ("D" if n.p >= 60 else "E")) == "E" else 1) if tr.kind == "teclado" else 1
            while t < n.end:
                b = sc.bar_at(t)
                stop = min(n.end, sc.bars[b][1])
                self.pieces.setdefault((b, staff), []).append((t - sc.bars[b][0], stop - t, n, not first_piece,
                                                               stop < n.end))
                t, first_piece = stop, False

    def header(self) -> str:
        tr, pid = self.tr, self.pid
        if tr.kind == "bateria":
            from .drums import LANE_NAME, LANE_NOTE, lane_of
            gms = sorted({n.p for n in tr.notes} | set(LANE_NOTE.values()))
            items = [(gm, f"{dict.get(LANE_NAME, lane_of(gm), 'Percussion')} {gm}", 1) for gm in gms]
        elif tr.kind == "guitarra":
            items = [(t or "x", *_TONE_INST[t]) for t in self.tones]
        else:
            items = [(1, {"voz": "Voice", "baixo": "Electric Bass", "teclado": "Piano"}[tr.kind], _PROGRAM[tr.kind])]
        x = [f'<score-part id="{pid}"><part-name>{escape(tr.name)}</part-name>']
        x += [f'<score-instrument id="{pid}-I{k}"><instrument-name>{escape(name)}</instrument-name>'
              f"<instrument-sound>{_SOUND[tr.kind]}</instrument-sound></score-instrument>" for k, name, _ in items]
        n = int(pid[1:])
        ch = 10 if tr.kind == "bateria" else (n - 1) % 15 + 1 + ((n - 1) % 15 >= 9)
        for k, _name, prog in items:
            x.append(f'<midi-instrument id="{pid}-I{k}"><midi-channel>{ch}</midi-channel>' +
                     (f"<midi-program>{prog}</midi-program>" if prog else "") +
                     (f"<midi-unpitched>{k + 1}</midi-unpitched>" if tr.kind == "bateria" else "") + "</midi-instrument>")
        return "".join(x) + "</score-part>"

    def attributes(self, num: int, unit: int, full: bool) -> str:
        tr = self.tr
        x = ["<attributes>"]
        if full:
            x.append(f"<divisions>{TPQ}</divisions><key><fifths>0</fifths></key>")
        x.append(f"<time><beats>{num}</beats><beat-type>{unit}</beat-type></time>")
        if full:
            clef = lambda sign, line, octave=0, n="": (
                f"<clef{n}><sign>{sign}</sign><line>{line}</line>" +
                (f"<clef-octave-change>{octave}</clef-octave-change>" if octave else "") + "</clef>")
            low = tr.kind == "voz" and tr.notes and sorted(n.p for n in tr.notes)[len(tr.notes) // 2] < 55
            x.append({"teclado": "<staves>2</staves>" + clef("G", 2, n=' number="1"') + clef("F", 4, n=' number="2"'),
                      "bateria": clef("percussion", 2), "guitarra": clef("G", 2, -1), "baixo": clef("F", 4, -1),
                      "voz": clef("F", 4) if low else clef("G", 2)}[tr.kind])
            if tr.kind in STRINGED:
                x.append(f"<staff-details><staff-lines>{len(tr.tuning)}</staff-lines>" + "".join(
                    f'<staff-tuning line="{i}">{_pitch("", m, "tuning-")}</staff-tuning>'
                    for i, m in enumerate(tr.tuning, 1)) + "</staff-details>")
        return "".join(x) + "</attributes>"

    def note(self, piece, k: int, last: int, dur: int, fig, chord: bool, voice: int, staff: Optional[int]) -> str:
        tr, (_t, _d, n, before, after) = self.tr, piece
        stop, start = before or k > 0, after or k < last
        x = ["<note>", "<chord/>" if chord else ""]
        inst = ""
        if tr.kind == "bateria":
            from .drums import lane_of
            step, octave, head = _DRUM_POS.get(lane_of(n.p), ("C", 5, 1))
            x.append(f"<unpitched><display-step>{step}</display-step><display-octave>{octave}</display-octave></unpitched>")
            inst, stop, start = f'<instrument id="{self.pid}-I{n.p}"/>', False, False
        else:
            x.append(_pitch("pitch", n.p))
            if tr.kind == "guitarra":
                inst = f'<instrument id="{self.pid}-I{n.tone or "x"}"/>'
        x.append(f"<duration>{dur}</duration>" + '<tie type="stop"/>' * stop + '<tie type="start"/>' * start)
        x.append(f"{inst}<voice>{voice}</voice>{_fig_xml(fig)}")
        if tr.kind == "bateria" and head:
            x.append("<notehead>x</notehead>")
        if staff:
            x.append(f"<staff>{staff}</staff>")
        nots = '<tied type="stop"/>' * stop + '<tied type="start"/>' * start
        if tr.kind in STRINGED:
            tech = f"<string>{n.string}</string><fret>{n.fret}</fret>"
            if not stop:
                if id(n) in self.hammer:
                    tech += '<hammer-on type="start">H</hammer-on>'
                if n.bend:
                    tech += f"<bend><bend-alter>{n.bend:g}</bend-alter></bend>"
            nots += f"<technical>{tech}</technical>"
        if nots:
            x.append(f"<notations>{nots}</notations>")
        word = n.lyric.strip()
        if tr.kind == "voz" and word and not stop:
            on = word.endswith("-") and word != "-"
            syl = ("middle" if on else "end") if self.cont else ("begin" if on else "single")
            self.cont = on
            x.append(f'<lyric number="1"><syllabic>{syl}</syllabic><text>{escape(word[:-1] if on else word)}</text></lyric>')
        return "".join(x) + "</note>"

    def rest(self, d: int, voice: int, staff: Optional[int]) -> str:
        st = f"<staff>{staff}</staff>" if staff else ""
        return "".join(f"<note><rest/><duration>{f}</duration><voice>{voice}</voice>{_fig_xml(fig)}{st}</note>"
                       for f, fig in figures(d))

    def measure(self, b: int) -> str:
        sc, tr = self.sc, self.tr
        a, z, num, unit = sc.bars[b]
        size = z - a
        x = [f'<measure number="{b + 1}">']
        if b == 0 or (num, unit) != sc.bars[b - 1][2:]:
            x.append(self.attributes(num, unit, b == 0))
        if self.first:
            pos = 0
            for t, name in sc.sections:
                if a <= t < z:
                    x.append(f"<direction><direction-type><rehearsal>{escape(name)}</rehearsal></direction-type></direction>")
            for t, bpm in sc.tempos:
                if a <= t < z:
                    if t - a > pos:
                        x.append(f"<forward><duration>{t - a - pos}</duration></forward>")
                        pos = t - a
                    x.append('<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>'
                             f"<per-minute>{bpm:.4g}</per-minute></metronome></direction-type>"
                             f'<sound tempo="{bpm!r}"/></direction>')
            if pos:
                x.append(f"<backup><duration>{pos}</duration></backup>")
        pos = 0
        staves = 2 if tr.kind == "teclado" else 1
        for s in range(1, staves + 1):
            staff = s if staves > 1 else None
            for li, layer in enumerate(_layers(self.pieces.get((b, s), [])) or [[]]):
                voice = (s - 1) * 4 + li + 1
                if pos:
                    x.append(f"<backup><duration>{pos}</duration></backup>")
                    pos = 0
                if not layer:
                    x.append(f'<note><rest measure="yes"/><duration>{size}</duration><voice>{voice}</voice>' +
                             (f"<staff>{staff}</staff>" if staff else "") + "</note>")
                    pos = size
                    continue
                for chord in layer:
                    t, d = chord[0][0], chord[0][1]
                    if t > pos:
                        x.append(self.rest(t - pos, voice, staff))
                    figs = figures(d)
                    for k, (dur, fig) in enumerate(figs):
                        for j, piece in enumerate(sorted(chord, key=lambda c: -c[2].p)):
                            x.append(self.note(piece, k, len(figs) - 1, dur, fig, j > 0, voice, staff))
                    pos = t + d
                if li == 0 and pos < size:
                    x.append(self.rest(size - pos, voice, staff))
                    pos = size
        if b == len(sc.bars) - 1:
            x.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
        return "".join(x) + "</measure>"


def ordered(tracks: list[Track]) -> list[Track]:
    """A ordem em que o OpenJam lê: só trilhas com notas, a bateria no fim."""
    return sorted((tr for tr in tracks if tr.notes), key=lambda tr: tr.kind == "bateria")


def to_musicxml(sc: Score) -> str:
    sc = copy.copy(sc)
    sc.bars = list(sc.bars)
    sc.ensure_bars(max(sc.used_end(), 1))
    parts = [_PartWriter(sc, tr, f"P{i}", i == 1) for i, tr in enumerate(ordered(sc.tracks), 1)]
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 '
            'Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n<score-partwise version="4.0">'
            f"<work><work-title>{escape(sc.title)}</work-title></work><identification>" +
            (f'<creator type="composer">{escape(sc.artist)}</creator>' if sc.artist else "") +
            "<encoding><software>OpenJam</software></encoding></identification>\n<part-list>")
    return (head + "".join(p.header() for p in parts) + "</part-list>\n" + "\n".join(
        f'<part id="{p.pid}">' + "\n".join(p.measure(b) for b in range(len(sc.bars))) + "</part>" for p in parts) +
        "\n</score-partwise>\n")


# ------------------------------------------------------------------- gravar
class SaveError(ValueError):
    """A música lida de volta não era a mesma: o arquivo antigo foi mantido."""


def _check(sc: Score, path: str) -> None:
    from .importers.musicxml import load_musicxml
    back, mine = load_musicxml(path), ordered(sc.tracks)
    if len(back.voices) != len(mine):
        raise SaveError(f"{len(mine)} != {len(back.voices)}")
    for tr, v in zip(mine, back.voices):
        notes = one_at_a_time([copy.copy(n) for n in tr.notes]) if tr.kind == "voz" else tr.notes
        a = sorted((round(sc.seconds(n.t), 2), n.p, n.string, n.fret) for n in notes)
        b = sorted((round(n.start, 2), int(round(n.midi)), n.string, n.fret) for n in v.notes)
        same = len(a) == len(b) and all(abs(x[0] - y[0]) < 0.03 and x[1:] == y[1:] for x, y in zip(a, b))
        if not same:                                      # arredondar pode trocar a ordem de dois ataques
            same = len(a) == len(b) and sorted(x[1:3] for x in a if x[2]) == sorted(y[1:3] for y in b if y[2]) and \
                sorted(x[1] for x in a) == sorted(y[1] for y in b)
        if not same or v.instrument != tr.kind:
            raise SaveError(tr.name)


def remap_manifest(text: str, where: dict[int, int]) -> str:
    """As trilhas mudaram de número (uma foi apagada…): corrige o que o manifesto diz delas.
    `where`: {número antigo: novo}, contando de 1. As `[[nota]]` já entraram na partitura."""
    from .sincronia import _strip_section
    text = _strip_section(text, "[nota]")

    def one(m):
        return f"{m[1]}{where.get(int(m[2]), 0)}"

    def many(m):
        ids = [where[int(i)] for i in re.findall(r"\d+", m[2]) if int(i) in where]
        return f"{m[1]}[{', '.join(map(str, ids))}]"
    text = re.sub(r"(?m)^(\s*(?:parte|trilha|prioridade)\s*=\s*)(\d+)", one, text)
    return re.sub(r"(?m)^(\s*(?:partes|trilhas|ligadas)\s*=\s*)\[([\d,\s]*)\]", many, text)


def save_score(sc: Score, path: Optional[str] = None) -> str:
    """Grava e devolve o caminho. Pacote: dentro dele. Partitura de outro formato: um .musicxml ao lado."""
    from .sincronia import _set_top_key, _toml_str, read_manifest, update_zip
    path = path or sc.path
    if not ordered(sc.tracks):
        raise SaveError("0")
    fd, tmp = tempfile.mkstemp(suffix=".musicxml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(to_musicxml(sc))
        _check(sc, tmp)
        data = open(tmp, "rb").read()
    finally:
        os.unlink(tmp)
    if not sc.package:
        base, ext = os.path.splitext(path)
        path = path if ext.lower() == ".musicxml" else base + ".musicxml"
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)
        sc.path = path
    else:
        zipped = not os.path.isdir(path)
        with tempfile.TemporaryDirectory() as t2:
            folder, old = path, None
            if zipped:
                folder = t2
                with zipfile.ZipFile(path) as z:
                    names = {os.path.basename(i.filename): i for i in z.infolist()}
                    if "openjam.toml" in names:
                        open(os.path.join(t2, "openjam.toml"), "wb").write(z.read(names["openjam.toml"]))
                    keep = ORIGINAL + os.path.splitext(sc.score_name)[1]
                    if keep not in names and sc.score_name in names:
                        old = (keep, z.read(names[sc.score_name]))
            text, _man = read_manifest(folder)
            text = remap_manifest(text, {tr.src + 1: i for i, tr in enumerate(ordered(sc.tracks), 1) if tr.src is not None})
            text = _set_top_key(text or "# Gerado pelo editor de partituras (OpenJam)\n", "partitura", _toml_str(SCORE_NAME))
            if sc.title:
                text = _set_top_key(text, "titulo", _toml_str(sc.title))
            if sc.artist:
                text = _set_top_key(text, "artista", _toml_str(sc.artist))
            files = {SCORE_NAME: data, "openjam.toml": text.encode("utf-8")}
            if old:
                files[old[0]] = old[1]
            if zipped:
                update_zip(path, files, remove=[sc.score_name] if old else ())
            else:
                for name, blob in files.items():
                    open(os.path.join(path, name), "wb").write(blob)
        sc.score_name = SCORE_NAME
    for i, tr in enumerate(ordered(sc.tracks)):
        tr.src = i
    return path
