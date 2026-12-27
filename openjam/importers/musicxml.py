"""Importador MusicXML (.musicxml, .xml e .mxl compactado) só com a biblioteca padrão.

MusicXML é o formato exportado por MuseScore, Finale, Sibelius, Dorico etc.,
ideal para partituras corais (SATB). Cada <part> vira uma voz; se uma parte
tiver várias <voice> (ex.: Soprano e Contralto na mesma pauta), cada uma
vira uma Voice separada. Acordes: fica a nota mais aguda da voz.
Parte com TABLATURA (Songsterr, Guitar Pro e MuseScore exportam assim) vira guitarra ou baixo,
com a corda e a casa de cada nota e os acordes inteiros; a pauta que repete as mesmas notas é
ignorada. Parte de teclado (piano, órgão…) vem com os acordes e as mãos. Bateria vira a voz "bateria" (no fim da lista). O timbre (guitarra limpa ou com
distorção) vem do instrumento de cada nota.
Suporta ligaduras de prolongamento (tie), <backup>/<forward>, mudanças de
andamento (<sound tempo>) e letras (<lyric>).
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass, field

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


# programas General MIDI (1–128) e palavras no nome do instrumento
_CLEAN, _DIRTY = {25, 26, 27, 28, 29}, {30, 31}


def tone_of(name: str, program: int | None) -> str:
    """Timbre de guitarra pelo instrumento da partitura: "limpo", "distorcao" ou ""."""
    n = name.lower()
    if re.search(r"distor|overdriv|\bod\b|crunch|high ?gain", n):
        return "distorcao"
    if re.search(r"clean|acoustic|nylon|steel|jazz|limp|viol[aã]o", n):
        return "limpo"
    return "distorcao" if program in _DIRTY else "limpo" if program in _CLEAN else ""


@dataclass
class _Part:
    """O que se sabe de uma parte antes de ler as notas."""
    name: str
    kind: str = ""                              # "guitarra", "baixo", "bateria" ou "" (voz/outro)
    tab: bool = False
    tones: dict = field(default_factory=dict)   # id do instrumento → timbre
    drums: dict = field(default_factory=dict)   # id do instrumento → nota General MIDI
    strings: dict = field(default_factory=dict) # corda (1 = a mais aguda) → nota solta escrita no arquivo


def _read_part(sp: ET.Element, part: ET.Element) -> _Part:
    name = (sp.findtext("part-name") or sp.get("id") or "").strip()
    # "Rhythm Guitar | Rudolf Schenker | Gibson Flying V" (Songsterr): só a função interessa
    p = _Part(name.split(" | ")[0].strip() or name)
    names = {i.get("id"): i.findtext("instrument-name") or "" for i in sp.findall("score-instrument")}
    progs = {}
    for m in sp.findall("midi-instrument"):
        for tag, out in (("midi-program", progs), ("midi-unpitched", p.drums)):
            v = m.findtext(tag)
            if v and v.strip().isdigit():
                out[m.get("id")] = int(v)
    p.drums = {k: v - 1 for k, v in p.drums.items()}         # no MusicXML vai de 1 a 128
    p.tab = part.find(".//technical/fret") is not None
    if part.find(".//note/unpitched") is not None:
        p.kind = "bateria"
        for i, n in names.items():                            # "Percussion 38" (Songsterr)
            m = re.search(r"(\d+)$", n)
            if m:
                p.drums[i] = int(m.group(1))
    elif p.tab:
        strings = {int(s.text) for s in part.iter("string") if (s.text or "").isdigit()}
        low = " ".join([name, *names.values()]).lower()
        bass = "bass" in low or "baixo" in low or any(33 <= v <= 40 for v in progs.values())
        p.kind = "baixo" if bass and max(strings, default=6) <= 6 else "guitarra"
        sounds = {i.findtext("instrument-sound") or "" for i in sp.findall("score-instrument")}
        if sounds and all(x.startswith("pluck.guitar") for x in sounds):      # diz com todas as letras
            p.kind = "guitarra"
        p.strings = _staff_tuning(part)
    elif _is_keyboard(sp, name, names.values()):
        p.kind = "teclado"
    p.tones = {i: tone_of(n, progs.get(i)) for i, n in names.items()} if p.kind == "guitarra" else {}
    return p


def _is_keyboard(sp: ET.Element, name: str, names) -> bool:
    if re.search(r"voc|voice|voz|sopran|alto|tenor|bar[ií]ton|coro|choir", name.lower()):
        return False
    low = " ".join([name, *names]).lower()
    return bool(re.search(r"\bpiano|teclad|keyboard|\bkeys\b|[oó]rg[aã]o\b|\borgan\b|\bsynth", low)) or any(
        (i.findtext("instrument-sound") or "").startswith("keyboard.") for i in sp.findall("score-instrument"))


def _staff_tuning(part: ET.Element) -> dict:
    """{corda: nota solta} da afinação escrita na pauta de tablatura (linha 1 = a mais grave)."""
    for sd in part.iter("staff-details"):
        rows = sd.findall("staff-tuning")
        try:
            got = {int(r.get("line")): STEP[r.findtext("tuning-step")] + int(float(r.findtext("tuning-alter") or 0)) +
                   12 * (int(r.findtext("tuning-octave")) + 1) for r in rows}
        except (KeyError, TypeError, ValueError):
            continue
        if len(got) >= 4:
            return {len(got) + 1 - line: m for line, m in got.items()}
    return {}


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

    by_id = {part.get("id"): part for part in root.findall("part")}
    parts = {sp.get("id"): _read_part(sp, by_id[sp.get("id")])
             for sp in root.findall("part-list/score-part") if sp.get("id") in by_id}
    names = [p.name for p in parts.values()]
    for sp in root.findall("part-list/score-part"):           # nomes iguais: fica o nome inteiro
        if sp.get("id") in parts and names.count(parts[sp.get("id")].name) > 1:
            parts[sp.get("id")].name = (sp.findtext("part-name") or sp.get("id")).strip()
    tabs: dict[str, list[dict]] = {}          # notas com corda e casa (ou peças da bateria)

    tempo = _TempoMap()
    # (part_id, voice) -> lista de [start_q, end_q, midi, lyric]
    raw: dict[tuple[str, str], list[list]] = {}
    keys: dict[str, list[Note]] = {}          # teclado: notas ainda em semínimas

    # compassos da 1ª parte (todas compartilham os compassos): (início_q, fim_q, tempos, unidade)
    bars: list[tuple[float, float, int, int]] = []

    for pi, part in enumerate(root.findall("part")):
        pid = part.get("id")
        info = parts.get(pid) or _Part(pid or "")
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
                    if info.kind == "teclado":
                        if p is not None:
                            _key_note(el, start, dur, keys.setdefault(pid, []))
                    elif info.kind:
                        ev = _tab_note(el, info, start, dur, tabs.setdefault(pid, []))
                        if ev is not None:
                            tabs[pid].append(ev)
                    elif p is not None:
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
    song._grid = (list(tempo.changes), bars)   # type: ignore[attr-defined]   (para o editor)
    voices_per_part: dict[str, int] = {}
    for (pid, _vid) in raw:
        voices_per_part[pid] = voices_per_part.get(pid, 0) + 1
    done: dict[str, list[Voice]] = {}
    for (pid, vid), notes in raw.items():
        if not notes:
            continue
        name = parts[pid].name if pid in parts else pid
        if voices_per_part[pid] > 1:
            name += f" (voz {vid})"
        v = Voice(name=name, notes=[Note(tempo.seconds(s), tempo.seconds(e), m, l)
                                    for s, e, m, l in notes])
        v.sort()
        song.voices.append(v)
        done.setdefault(pid, []).append(v)
    voices = []
    for pid in parts:                         # na ordem da partitura; a bateria no fim
        if pid in tabs:
            voices.append(_tab_voice(parts[pid], tabs[pid], tempo))
        if pid in keys:
            v = Voice(parts[pid].name, keys[pid], instrument="teclado")
            for n in v.notes:
                n.start, n.end = tempo.seconds(n.start), tempo.seconds(n.end)
            v.sort()
            voices.append(v)
        voices += done.get(pid, [])
    if tabs or keys:
        song.voices = [v for v in voices if v.notes]
        song.voices.sort(key=lambda v: v.instrument == "bateria")
    song.beats = _beat_grid(bars, tempo)
    first = root.find("part")
    for (start, *_), measure in zip(bars, first.findall("measure") if first is not None else []):
        r = measure.find("direction/direction-type/rehearsal")
        if r is not None and (r.text or "").strip():
            song.sections.append((tempo.seconds(start), r.text.strip()))
    return song


def _key_note(el, q: float, dur: float, notes: list) -> None:
    """Uma nota de teclado (acordes inteiros; a pauta de baixo é a mão esquerda)."""
    p = el.find("pitch")
    midi = STEP[p.findtext("step")] + float(p.findtext("alter") or 0) + 12 * (int(p.findtext("octave")) + 1)
    if any(t.get("type") == "stop" for t in el.findall("tie")):
        last = next((n for n in reversed(notes) if n.midi == midi and abs(n.end - q) < 1e-6), None)
        if last is not None:
            last.end = q + dur
            return
    hand = {"1": "D", "2": "E"}.get(el.findtext("staff") or "")
    notes.append(Note(q, q + dur, midi, hand=hand))


def _tab_note(el, info: _Part, start: float, dur: float, notes: list) -> dict | None:
    """Uma nota de tablatura (ou batida de bateria). None = pausa, cópia da pauta ou nota abafada."""
    inst = el.find("instrument")
    iid = inst.get("id") if inst is not None else None
    only = next(iter(info.tones.values())) if len(set(info.tones.values())) == 1 else ""
    if info.kind == "bateria":
        gm = info.drums.get(iid)
        if el.find("unpitched") is None or gm is None or any(t.get("type") == "stop" for t in el.findall("tie")):
            return None
        return {"start": start, "dur": min(dur, 0.25), "midi": gm}
    tech = el.find("notations/technical")
    p = el.find("pitch")
    if p is None or tech is None or tech.find("fret") is None or tech.find("string") is None:
        return None                           # a pauta de cima: as mesmas notas, sem corda
    string = int(tech.findtext("string"))
    midi = STEP[p.findtext("step")] + float(p.findtext("alter") or 0) + 12 * (int(p.findtext("octave")) + 1)
    ties = {t.get("type") for t in el.findall("tie")}
    if "stop" in ties:
        last = next((n for n in reversed(notes) if n["string"] == string and n["midi"] == midi), None)
        if last is not None and abs(last["start"] + last["dur"] - start) < 1e-3:
            last["dur"] += dur
            return None
    hammer = any(h.get("type") == "start" for tag in ("hammer-on", "pull-off") for h in tech.findall(tag)) or any(
        h.get("type") == "start" and h.get("line-type") != "dashed" for h in el.findall("notations/slide"))
    bends = [float(b.findtext("bend-alter") or 0) for b in tech.findall("bend")]
    return {"start": start, "dur": dur, "midi": midi, "string": string, "fret": int(tech.findtext("fret")),
            "hammer": hammer, "muted": (el.findtext("notehead") or "") == "x", "bend": max(bends, default=0.0), "tone": info.tones.get(iid, only)}


def _tab_voice(info: _Part, evs: list[dict], tempo: "_TempoMap") -> Voice:
    if info.kind != "bateria":                # hammer-on, pull-off ou slide: a PRÓXIMA nota da corda chega ligada
        coming: dict = {}
        for e in sorted(evs, key=lambda e: e["start"]):
            e["legato"] = coming.pop(e["string"], False)
            if e["hammer"]:
                coming[e["string"]] = True
        evs = [e for e in evs if not e["muted"]]
    notes = [Note(tempo.seconds(e["start"]), tempo.seconds(e["start"] + e["dur"]), e["midi"],
                  string=e.get("string"), fret=e.get("fret"), legato=e.get("legato", False),
                  bend=e.get("bend", 0.0), tone=e.get("tone", "")) for e in evs]
    tuning = None
    if info.kind != "bateria":
        notes.sort(key=lambda n: (n.start, -n.midi))
        for a, b in zip(notes, notes[1:]):    # como no Guitar Pro: no acorde, avalia-se a mais aguda
            if abs(a.start - b.start) < 1e-4:
                b.scored = False
        # afinação: a corda solta que as próprias notas dizem (altura − casa)
        open_ = {}
        for n in notes:
            open_.setdefault(n.string, Counter())[int(round(n.midi)) - n.fret] += 1
        std = (dict(zip(range(1, 7), (64, 59, 55, 50, 45, 40))) if info.kind == "guitarra" else
               dict(zip(range(1, 5), (43, 38, 33, 28))))
        got = {s: c.most_common(1)[0][0] for s, c in open_.items()}
        drop = Counter(got[s] - std[s] for s in got if s in std).most_common(1)
        tuning = tuple(sorted(got.get(s, m + (drop[0][0] if drop else 0)) for s, m in std.items())) \
            if set(got) <= set(std) else tuple(sorted(got.values()))
        if info.strings and all(info.strings.get(s) == m for s, m in got.items()):
            tuning = tuple(sorted(info.strings.values()))      # a escrita no arquivo, que bate com as notas
    v = Voice(info.name, notes, instrument=info.kind, tuning=tuning)
    v.sort()
    return v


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
