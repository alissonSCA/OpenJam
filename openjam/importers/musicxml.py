"""Importador MusicXML (.musicxml, .xml e .mxl compactado) só com a biblioteca padrão.

MusicXML é o formato exportado por MuseScore, Finale, Sibelius, Dorico etc.,
ideal para partituras corais (SATB). Cada <part> vira uma voz; se uma parte
tiver várias <voice> (ex.: Soprano e Contralto na mesma pauta), cada uma
vira uma Voice separada. Acordes: fica a nota mais aguda da voz.
Suporta ligaduras de prolongamento (tie), <backup>/<forward>, mudanças de
andamento (<sound tempo>) e letras (<lyric>).
"""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
import zipfile

from ..model import Note, Song, Voice

STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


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


def load_musicxml(path: str) -> Song:
    root = _read_root(path)
    title = (root.findtext("work/work-title") or root.findtext("movement-title")
             or os.path.splitext(os.path.basename(path))[0])
    artist = root.findtext("identification/creator[@type='composer']") or ""

    part_names = {sp.get("id"): (sp.findtext("part-name") or sp.get("id"))
                  for sp in root.findall("part-list/score-part")}

    tempo = _TempoMap()
    # (part_id, voice) -> lista de [start_q, end_q, midi, lyric]
    raw: dict[tuple[str, str], list[list]] = {}

    # compassos da 1ª parte (todas compartilham os compassos): (início_q, fim_q, tempos, unidade)
    bars: list[tuple[float, float, int, int]] = []

    for pi, part in enumerate(root.findall("part")):
        pid = part.get("id")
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
                elif tag in ("direction", "sound"):
                    snd = el if tag == "sound" else el.find(".//sound")
                    if snd is not None and snd.get("tempo"):
                        tempo.add(pos, float(snd.get("tempo")))
                    if tag == "direction":
                        pm = el.find(".//metronome/per-minute")
                        unit = el.findtext(".//metronome/beat-unit")
                        if pm is not None and pm.text and (snd is None or not snd.get("tempo")):
                            factor = {"half": 2, "quarter": 1, "eighth": 0.5}.get(unit or "quarter", 1)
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
                    voice_id = el.findtext("voice") or "1"
                    p = el.find("pitch")
                    if p is not None:
                        midi = (STEP[p.findtext("step")] + float(p.findtext("alter") or 0)
                                + 12 * (int(p.findtext("octave")) + 1))
                        lyric = el.findtext("lyric/text") or ""
                        syl = el.findtext("lyric/syllabic") or ""
                        if lyric and syl in ("begin", "middle"):
                            lyric += "-"
                        ties = {t.get("type") for t in el.findall("tie")}
                        notes = raw.setdefault((pid, voice_id), [])
                        if is_chord and notes and notes[-1][0] == start:
                            if midi > notes[-1][2]:
                                notes[-1][2] = midi  # fica a nota mais aguda
                        elif "stop" in ties and notes and abs(notes[-1][1] - start) < 1e-6 \
                                and notes[-1][2] == midi:
                            notes[-1][1] = start + dur  # prolonga a nota ligada
                        else:
                            notes.append([start, start + dur, midi, lyric])
                    if not is_chord:
                        last_note_start = pos
                        pos += dur
                        max_pos = max(max_pos, pos)
            pos = max(max_pos, measure_start)
            if pi == 0:
                bars.append((measure_start, pos, *meter))

    song = Song(title=title, artist=artist)
    voices_per_part: dict[str, int] = {}
    for (pid, _vid) in raw:
        voices_per_part[pid] = voices_per_part.get(pid, 0) + 1
    for (pid, vid), notes in raw.items():
        if not notes:
            continue
        name = part_names.get(pid, pid)
        if voices_per_part[pid] > 1:
            name += f" (voz {vid})"
        v = Voice(name=name, notes=[Note(tempo.seconds(s), tempo.seconds(e), m, l)
                                    for s, e, m, l in notes])
        v.sort()
        song.voices.append(v)
    song.beats = _beat_grid(bars, tempo)
    return song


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
