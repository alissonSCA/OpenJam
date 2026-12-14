"""Importador MusicXML (.musicxml, .xml e .mxl compactado) só com a biblioteca padrão.

MusicXML é o formato aberto exportado por MuseScore, Finale, Sibelius, Dorico, TuxGuitar e
pelo próprio Guitar Pro — e é o formato do editor de partituras do OpenJam
(`ferramentas/editor_partituras.py`).

Cada <part> vira uma trilha. O tipo dela (voz, guitarra, baixo, teclado, bateria) sai do
timbre (<midi-program>, canal 10), da clave de percussão, da tablatura (<string>/<fret>,
<staff-tuning>) e do nome. Partes de canto (o padrão, para os arquivos de coral) funcionam
como antes: cada <voice> da parte vira uma Voice, e num acorde fica a nota mais aguda.
Partes de instrumento viram UMA Voice com todas as notas: corda e casa (guitarra/baixo), mão
pela pauta (teclado: pauta 1 = direita, 2 = esquerda) e a peça General MIDI (bateria).
Suporta ligaduras de prolongamento (tie), <backup>/<forward>, mudanças de andamento
(<sound tempo>) e letras (<lyric>).
"""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from typing import Optional

from ..model import Note, Song, Voice

STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# posição na pauta de percussão → peça (quando o arquivo não diz o instrumento)
DRUM_BY_DISPLAY = {("F", 4): 36, ("E", 4): 36, ("C", 5): 38, ("G", 5): 42, ("A", 5): 49,
                   ("F", 5): 51, ("E", 5): 48, ("D", 5): 45, ("A", 4): 43, ("G", 4): 41,
                   ("D", 4): 44, ("B", 5): 49}

CHOIR_WORDS = ("soprano", "contralto", "alto", "tenor", "mezzo", "coro", "choir", "coral")


def _strip_ns(root: ET.Element) -> None:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]


def _read_root(path: str) -> ET.Element:
    if path.lower().endswith(".mxl"):
        with zipfile.ZipFile(path) as z:
            target = None
            if "META-INF/container.xml" in z.namelist():
                c = ET.fromstring(z.read("META-INF/container.xml"))
                _strip_ns(c)
                rf = c.find(".//rootfile")
                if rf is not None:
                    target = rf.get("full-path")
            if not target:
                target = next(n for n in z.namelist()
                              if n.endswith((".xml", ".musicxml")) and not n.startswith("META-INF"))
            root = ET.fromstring(z.read(target))
    else:
        root = ET.parse(path).getroot()
    _strip_ns(root)
    return root


class _TempoMap:
    """Converte posição em semínimas (quarter notes) para segundos."""

    def __init__(self):
        self.changes: list[tuple[float, float]] = [(0.0, 120.0)]

    def add(self, q: float, bpm: float) -> None:
        self.changes = [c for c in self.changes if c[0] != q] + [(q, bpm)]
        self.changes.sort()

    def seconds(self, q: float) -> float:
        s, last_q, last_bpm = 0.0, 0.0, self.changes[0][1]
        for cq, bpm in self.changes:
            if cq > q:
                break
            s += (cq - last_q) * 60.0 / last_bpm
            last_q, last_bpm = cq, bpm
        return s + (q - last_q) * 60.0 / last_bpm


# ------------------------------------------------------------- leitura (em semínimas)
@dataclass
class XEvent:
    """Uma nota lida, em semínimas desde o início da música."""
    start: float
    dur: float
    midi: Optional[float]          # None = nota de percussão
    voice: str = "1"
    staff: int = 1
    lyric: str = ""                # sílaba ("can-" = continua na próxima nota)
    string: Optional[int] = None   # 1 = corda mais aguda
    fret: Optional[int] = None
    drum: Optional[int] = None     # nota General MIDI da peça de bateria
    chord: bool = False
    tie_start: bool = False
    tie_stop: bool = False


@dataclass
class XPart:
    id: str
    name: str
    program: Optional[int] = None  # General MIDI, 0–127
    channel: Optional[int] = None  # 1–16
    percussion: bool = False
    staves: int = 1
    tuning: Optional[list[int]] = None   # MIDI das cordas soltas, da mais grave à mais aguda
    instruments: dict = field(default_factory=dict)   # id do instrumento → nota GM (bateria)
    events: list[XEvent] = field(default_factory=list)
    kind: str = "voz"


@dataclass
class XScore:
    title: str
    artist: str
    parts: list[XPart]
    bars: list[tuple[float, float, int, int]]     # (início, fim, tempos, unidade) em semínimas
    tempo: _TempoMap


def parse_score(path: str) -> XScore:
    """Lê o MusicXML em semínimas (sem converter para segundos): usado pelo importador e
    pelo editor de partituras."""
    root = _read_root(path)
    title = (root.findtext("work/work-title") or root.findtext("movement-title")
             or os.path.splitext(os.path.basename(path))[0])
    artist = root.findtext("identification/creator[@type='composer']") or ""

    parts: dict[str, XPart] = {}
    for sp in root.findall("part-list/score-part"):
        pid = sp.get("id")
        p = XPart(pid, (sp.findtext("part-name") or pid).strip())
        inst_name = " ".join(si.findtext("instrument-name") or ""
                             for si in sp.findall("score-instrument"))
        p.name_extra = inst_name  # type: ignore[attr-defined]
        for mi in sp.findall("midi-instrument"):
            try:
                if mi.findtext("midi-channel"):
                    p.channel = p.channel or int(mi.findtext("midi-channel"))
                if mi.findtext("midi-program") and p.program is None:
                    p.program = int(mi.findtext("midi-program")) - 1     # 1-based no arquivo
                if mi.findtext("midi-unpitched"):
                    p.instruments[mi.get("id")] = int(mi.findtext("midi-unpitched")) - 1
            except ValueError:
                pass
        parts[pid] = p

    tempo = _TempoMap()
    bars: list[tuple[float, float, int, int]] = []

    for pi, part in enumerate(root.findall("part")):
        pid = part.get("id")
        xp = parts.setdefault(pid, XPart(pid, pid))
        divisions = 1.0
        meter = (4, 4)
        pos = 0.0  # em semínimas
        for measure in part.findall("measure"):
            measure_start = pos
            max_pos = pos
            last_note_start = pos
            for el in measure:
                tag = el.tag
                if tag == "attributes":
                    d = el.findtext("divisions")
                    if d:
                        divisions = float(d)
                    try:
                        meter = (int(el.findtext("time/beats")), int(el.findtext("time/beat-type")))
                    except (TypeError, ValueError):
                        pass
                    if el.findtext("staves"):
                        xp.staves = max(xp.staves, int(el.findtext("staves")))
                    for clef in el.findall("clef"):
                        if clef.findtext("sign") == "percussion":
                            xp.percussion = True
                    tun = []
                    for st in el.findall("staff-details/staff-tuning"):
                        try:
                            tun.append((int(st.get("line") or 0),
                                        STEP[st.findtext("tuning-step")]
                                        + float(st.findtext("tuning-alter") or 0)
                                        + 12 * (int(st.findtext("tuning-octave")) + 1)))
                        except (KeyError, TypeError, ValueError):
                            pass
                    if tun:
                        xp.tuning = [int(m) for _, m in sorted(tun)]   # linha 1 = mais grave
                elif tag in ("direction", "sound"):
                    snd = el if tag == "sound" else el.find(".//sound")
                    if snd is not None and snd.get("tempo"):
                        tempo.add(pos, float(snd.get("tempo")))
                    if tag == "direction":
                        pm = el.find(".//metronome/per-minute")
                        unit = el.findtext(".//metronome/beat-unit")
                        if pm is not None and pm.text and (snd is None or not snd.get("tempo")):
                            factor = {"half": 2, "quarter": 1, "eighth": 0.5}.get(unit or "quarter", 1)
                            if el.find(".//metronome/beat-unit-dot") is not None:
                                factor *= 1.5
                            try:
                                tempo.add(pos, float(pm.text) * factor)
                            except ValueError:
                                pass
                elif tag == "backup":
                    pos -= float(el.findtext("duration") or 0) / divisions
                elif tag == "forward":
                    pos += float(el.findtext("duration") or 0) / divisions
                    max_pos = max(max_pos, pos)
                elif tag == "note":
                    if el.find("grace") is not None:
                        continue
                    dur = float(el.findtext("duration") or 0) / divisions
                    is_chord = el.find("chord") is not None
                    start = last_note_start if is_chord else pos
                    ev = None
                    p = el.find("pitch")
                    up = el.find("unpitched")
                    if p is not None:
                        midi = (STEP[p.findtext("step")] + float(p.findtext("alter") or 0)
                                + 12 * (int(p.findtext("octave")) + 1))
                        ev = XEvent(start, dur, midi)
                    elif up is not None:
                        inst = el.find("instrument")
                        gm = xp.instruments.get(inst.get("id")) if inst is not None else None
                        if gm is None:
                            try:
                                gm = DRUM_BY_DISPLAY.get((up.findtext("display-step"),
                                                          int(up.findtext("display-octave"))), 38)
                            except (TypeError, ValueError):
                                gm = 38
                        ev = XEvent(start, dur, None, drum=gm)
                        xp.percussion = True
                    if ev is not None:
                        ev.voice = el.findtext("voice") or "1"
                        try:
                            ev.staff = int(el.findtext("staff") or 1)
                        except ValueError:
                            pass
                        ev.chord = is_chord
                        lyric = el.findtext("lyric/text") or ""
                        syl = el.findtext("lyric/syllabic") or ""
                        if lyric and syl in ("begin", "middle"):
                            lyric += "-"
                        ev.lyric = lyric
                        ties = {t.get("type") for t in el.findall("tie")}
                        ties |= {t.get("type") for t in el.findall("notations/tied")}
                        ev.tie_start, ev.tie_stop = "start" in ties, "stop" in ties
                        try:
                            if el.findtext("notations/technical/string"):
                                ev.string = int(el.findtext("notations/technical/string"))
                            if el.findtext("notations/technical/fret"):
                                ev.fret = int(el.findtext("notations/technical/fret"))
                        except ValueError:
                            pass
                        xp.events.append(ev)
                    if not is_chord:
                        last_note_start = pos
                        pos += dur
                        max_pos = max(max_pos, pos)
            pos = max(max_pos, measure_start)
            if pi == 0:
                bars.append((measure_start, pos, *meter))

    plist = [p for p in parts.values() if p.events or p.id in
             {part.get("id") for part in root.findall("part")}]
    choir = any(any(w in (p.name or "").lower() for w in CHOIR_WORDS) for p in plist)
    for p in plist:
        p.kind = part_kind(p, choir)
    return XScore(title, artist, plist, bars, tempo)


def part_kind(p: XPart, choir: bool = False) -> str:
    """voz / guitarra / baixo / teclado / bateria. Sem pista nenhuma: voz (arquivos de coral)."""
    low = f"{p.name} {getattr(p, 'name_extra', '')}".lower()
    if p.percussion or p.channel == 10 or any(w in low for w in ("drum", "bateria", "percuss")):
        return "bateria"
    has_tab = p.tuning is not None or any(e.string is not None for e in p.events)
    prog = p.program
    if any(w in low for w in ("vocal", "voice", "voz", "canto", "singer")) \
            or (prog is not None and 52 <= prog <= 54):
        return "voz"
    if choir and not has_tab and any(w in low for w in ("baixo", "bass", "barítono", "baritono")):
        return "voz"                                  # "Baixo" de um coral é voz
    if any(w in low for w in CHOIR_WORDS) and not has_tab:
        return "voz"
    if has_tab:
        low_string = min(p.tuning) if p.tuning else 40
        if "bass" in low or "baixo" in low or low_string < 36 or (prog is not None and 32 <= prog <= 39):
            return "baixo"
        return "guitarra"
    if prog is not None:
        if 32 <= prog <= 39:
            return "baixo"
        if 24 <= prog <= 31:
            return "guitarra"
        if 0 <= prog <= 23:
            return "teclado"
    if any(w in low for w in ("contrabaixo", "baixo", "bass")):
        return "baixo"
    if any(w in low for w in ("guit", "gtr", "violão", "violao")):
        return "guitarra"
    if any(w in low for w in ("piano", "teclado", "keys", "keyboard", "organ", "órgão", "orgao")):
        return "teclado"
    return "voz"


# ------------------------------------------------------------------- MusicXML → Song
def load_musicxml(path: str) -> Song:
    sc = parse_score(path)
    tempo = sc.tempo
    song = Song(title=sc.title, artist=sc.artist)
    drums = []
    for p in sc.parts:
        if not p.events:
            continue
        if p.kind == "voz":
            song.voices.extend(_vocal_voices(p, tempo, len(sc.parts)))
        else:
            v = _instrument_voice(p, tempo)
            if v.notes:
                (drums if v.instrument == "bateria" else song.voices).append(v)
    song.voices.extend(drums)                    # bateria no fim, como no Guitar Pro
    song.beats = _beat_grid(sc.bars, tempo)
    song.bpm = round(tempo.changes[0][1])        # andamento do início
    return song


def _vocal_voices(p: XPart, tempo: _TempoMap, n_parts: int) -> list[Voice]:
    """Parte de canto: cada <voice> vira uma Voice; num acorde fica a nota mais aguda."""
    raw: dict[str, list[list]] = {}
    for e in p.events:
        notes = raw.setdefault(e.voice, [])
        if e.chord and notes and notes[-1][0] == e.start:
            if e.midi > notes[-1][2]:
                notes[-1][2] = e.midi                  # fica a nota mais aguda
        elif e.tie_stop and notes and abs(notes[-1][1] - e.start) < 1e-6 \
                and notes[-1][2] == e.midi:
            notes[-1][1] = e.start + e.dur             # prolonga a nota ligada
        else:
            notes.append([e.start, e.start + e.dur, e.midi, e.lyric])
    out = []
    for vid, notes in raw.items():
        if not notes:
            continue
        name = p.name
        if len(raw) > 1:
            name += f" (voz {vid})"
        v = Voice(name=name, notes=[Note(tempo.seconds(s), tempo.seconds(e), m, l)
                                    for s, e, m, l in notes])
        v.sort()
        out.append(v)
    return out


def _instrument_voice(p: XPart, tempo: _TempoMap) -> Voice:
    """Parte de instrumento: todas as notas numa Voice (acordes inteiros, ligaduras somadas)."""
    kind = p.kind
    notes: list[Note] = []
    open_ties: dict = {}
    for e in sorted(p.events, key=lambda e: (e.start, -(e.midi or 0))):
        t0, t1 = tempo.seconds(e.start), tempo.seconds(e.start + e.dur)
        if kind == "bateria":
            if e.tie_stop:
                continue
            notes.append(Note(t0, t0 + min(0.12, max(0.03, t1 - t0)), float(e.drum or 38)))
            continue
        key = (e.string, e.midi) if e.string is not None else e.midi
        prev = open_ties.get(key)
        if e.tie_stop and prev is not None and abs(prev.end - t0) < 1e-4:
            prev.end = t1
            continue
        tab = kind in ("guitarra", "baixo")
        n = Note(t0, t1, e.midi, string=e.string if tab else None,
                 fret=e.fret if tab else None)
        if kind == "teclado" and p.staves > 1:
            n.hand = "D" if e.staff == 1 else "E"
        notes.append(n)
        open_ties[key] = n
    notes.sort(key=lambda n: (n.start, -n.midi))
    if kind != "bateria":                            # acordes: só a mais aguda é avaliada
        for a, b in zip(notes, notes[1:]):
            if abs(b.start - a.start) < 1e-4:
                b.scored = False
    tuning = tuple(sorted(p.tuning)) if p.tuning and kind in ("guitarra", "baixo") else None
    return Voice(p.name, notes, instrument=kind, tuning=tuning)


def _beat_grid(bars, tempo: "_TempoMap") -> list[tuple[float, bool]]:
    """Linhas de compasso e de tempo a partir dos compassos lidos (anacruse incluída)."""
    out = []
    for start, end, beats, unit in bars:
        if end <= start:
            continue
        step = 4.0 / unit                       # tempo = a unidade da fórmula (semínima em x/4)
        if unit >= 8 and beats % 3 == 0 and beats > 3:
            step *= 3                           # compostos (6/8, 9/8, 12/8): tempo pontuado
        q, first = start, True
        while q < end - 1e-6:
            out.append((tempo.seconds(q), first))
            q += step; first = False
    if bars:
        out.append((tempo.seconds(bars[-1][1]), True))  # barra final
    return out
