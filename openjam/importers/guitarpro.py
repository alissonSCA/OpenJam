"""Guitar Pro → Song, com corda e casa de cada nota (tablatura de verdade).

Formatos (todos proprietários da Arobas, lidos por engenharia reversa):
  .gp3 .gp4 .gp5   binários — lidos com a biblioteca PyGuitarPro;
  .gpx             Guitar Pro 6 — contêiner comprimido "BCFZ" com um mini sistema de
                   arquivos "BCFS"; dentro, o XML score.gpif (leitor próprio, abaixo);
  .gp              Guitar Pro 7/8 — zip com Content/score.gpif (mesmo XML).
O tipo é decidido pelo conteúdo, não pela extensão (há .gp5 que na verdade são .gpx).

Tudo vira uma representação intermediária (compassos, andamentos, eventos de nota em
semínimas) e daí uma única rotina monta a linha do tempo: desdobra as repetições
(ritornelos e casas de 1ª/2ª vez), aplica as mudanças de andamento e converte para
segundos. Cada trilha vira uma Voice. Trilhas de bateria viram vozes "bateria" (a nota é
a nota General MIDI da peça) e ficam no FIM da lista, para os índices das outras vozes não
mudarem.

Técnicas: hammer-on/pull-off e slide ligado marcam a nota de chegada como `legato`
(vale cheio sem palhetada); bend guarda quantos semitons sobe; notas abafadas (x) não
são notas; tremolo, harmônicos e notas de enfeite (grace) ficam para depois. Em acordes,
por enquanto só a nota mais aguda é avaliada (as outras aparecem na tablatura).
"""
from __future__ import annotations

import io
import struct
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from typing import Optional

from ..model import Note, Song, Voice
from .musicxml import tone_of


# ------------------------------------------------------ representação intermediária
@dataclass
class _Ev:
    bar: int
    pos: float          # semínimas desde o início do compasso
    dur: float          # semínimas
    string: int         # 1 = mais aguda
    fret: int
    midi: int
    tie: bool = False   # continuação da nota anterior na mesma corda
    legato: bool = False
    bend: float = 0.0
    muted: bool = False


@dataclass
class _Track:
    name: str
    kind: str                       # guitarra / baixo / voz / outro
    tuning: list[int]               # MIDI, da corda 1 (aguda) à mais grave
    events: list[_Ev] = field(default_factory=list)
    program: Optional[int] = None   # instrumento General MIDI (0–127): diz o timbre da guitarra


@dataclass
class _Bar:
    quarters: float                 # duração em semínimas
    num: int = 4                    # numerador da fórmula de compasso (para a grade)
    repeat_start: bool = False
    repeat_count: int = 0           # >0: fim de ritornelo, tocar o trecho N vezes no total
    endings: frozenset = frozenset()  # casas de 1ª/2ª… vez em que este compasso entra


@dataclass
class _Score:
    title: str
    artist: str
    bars: list[_Bar]
    tempos: list[tuple[int, float, float]]   # (compasso, posição em semínimas, bpm)
    tracks: list[_Track]


# ------------------------------------------------------------------ linha do tempo
def playback_order(bars: list[_Bar]) -> list[int]:
    """Ordem em que os compassos são tocados, com ritornelos e casas de 1ª/2ª vez."""
    order: list[int] = []
    i, start, n = 0, 0, len(bars)
    passes: dict[int, int] = {}     # fim de ritornelo → quantas vezes já voltou
    ending = 1                      # vez atual dentro do ritornelo
    jumped = False
    guard = 0
    while i < n and guard < 100000:
        guard += 1
        b = bars[i]
        if b.repeat_start and not jumped:
            start, ending = i, 1
        jumped = False
        if b.endings and ending not in b.endings:
            i += 1
            continue
        order.append(i)
        if b.repeat_count > 1:
            done = passes.get(i, 0)
            if done < b.repeat_count - 1:
                passes[i] = done + 1
                ending += 1
                i, jumped = start, True
                continue
            passes[i] = 0
            ending = 1
        i += 1
    return order


def _build_song(sc: _Score) -> Song:
    order = playback_order(sc.bars)
    # início de cada ocorrência, em semínimas
    starts, q = [], 0.0
    for b in order:
        starts.append(q)
        q += sc.bars[b].quarters

    # mapa de andamento ao longo da execução: (semínima absoluta, bpm)
    by_bar: dict[int, list[tuple[float, float]]] = {}
    for bar, pos, bpm in sc.tempos:
        by_bar.setdefault(bar, []).append((pos, bpm))
    first_bpm = sorted(sc.tempos)[0][2] if sc.tempos else 120.0
    tmap = [(0.0, first_bpm)]
    for k, b in enumerate(order):
        for pos, bpm in sorted(by_bar.get(b, [])):
            tmap.append((starts[k] + pos, bpm))
    tmap.sort()
    # semínima → segundos (andamento constante entre mudanças)
    secs = [0.0]
    for (q0, bpm0), (q1, _) in zip(tmap, tmap[1:]):
        secs.append(secs[-1] + (q1 - q0) * 60.0 / bpm0)

    def to_s(qq: float) -> float:
        lo, hi = 0, len(tmap) - 1
        while lo < hi:                      # último ponto do mapa com q0 <= qq
            mid = (lo + hi + 1) // 2
            if tmap[mid][0] <= qq:
                lo = mid
            else:
                hi = mid - 1
        q0, bpm = tmap[lo]
        return secs[lo] + (qq - q0) * 60.0 / bpm

    voices = []
    for tr in sc.tracks:
        evs_by_bar: dict[int, list[_Ev]] = {}
        for e in tr.events:
            evs_by_bar.setdefault(e.bar, []).append(e)
        notes: list[Note] = []
        last_on_string: dict[int, Note] = {}
        for k, b in enumerate(order):
            for e in sorted(evs_by_bar.get(b, []), key=lambda e: (e.pos, e.string)):
                if e.muted:
                    continue
                t0, t1 = to_s(starts[k] + e.pos), to_s(starts[k] + e.pos + e.dur)
                prev = last_on_string.get(e.string)
                if e.tie and prev is not None and prev.fret == e.fret:
                    prev.end = t1
                    continue
                if tr.kind == "bateria":            # bateria: só o ataque e a peça
                    notes.append(Note(t0, t0 + min(0.12, max(0.03, t1 - t0)), float(e.midi)))
                    continue
                n = Note(t0, t1, e.midi, string=e.string if tr.kind in ("guitarra", "baixo") else None,
                         fret=e.fret if tr.kind in ("guitarra", "baixo") else None,
                         legato=e.legato, bend=e.bend)
                notes.append(n)
                last_on_string[e.string] = n
        if not notes:
            continue
        notes.sort(key=lambda n: (n.start, -n.midi))
        # acordes: a nota mais aguda de cada ataque é a "avaliada" (na guitarra ela recebe a
        # nota do acorde inteiro: guitar.chord_presence); na bateria toda batida conta
        if tr.kind != "bateria":
            for a, b in zip(notes, notes[1:]):
                if abs(b.start - a.start) < 1e-4:
                    b.scored = False
        if tr.kind == "guitarra":
            tone = tone_of(tr.name, None if tr.program is None else tr.program + 1)
            for n in notes:
                n.tone = tone
        voices.append(Voice(tr.name, notes, instrument=tr.kind,
                            tuning=tuple(sorted(tr.tuning)) if tr.kind in ("guitarra", "baixo")
                            and tr.tuning else None))
    voices.sort(key=lambda v: v.instrument == "bateria")      # bateria no fim (sort estável)
    if not voices:
        raise ValueError("nenhuma trilha com notas")
    song = Song(title=sc.title or "Sem título", artist=sc.artist, voices=voices)
    # grade de tempos e compassos
    beats = []
    for k, b in enumerate(order):
        bar = sc.bars[b]
        step = bar.quarters / max(1, bar.num)
        for j in range(max(1, bar.num)):
            beats.append((to_s(starts[k] + j * step), j == 0))
    song.beats = beats
    song.bpm = round(first_bpm)
    song._grid = (tmap, [(q0, q0 + sc.bars[b].quarters, max(1, sc.bars[b].num),    # type: ignore[attr-defined]
                          max(1, round(sc.bars[b].num * 4 / sc.bars[b].quarters))) for q0, b in zip(starts, order)])
    return song


def _kind(name: str, program: Optional[int], tuning: list[int], percussion: bool) -> str:
    """Tipo da trilha: nome, afinação e timbre (programa General MIDI). Corda mais grave
    abaixo do Dó2 → baixo; timbre de guitarra ou de baixo numa afinação de guitarra (há
    guitarras gravadas com som de baixo fretless) → guitarra; teclados etc. → outro."""
    low = (name or "").lower()
    if percussion or "drum" in low or "bateria" in low or "perc" in low:
        return "bateria"
    if any(w in low for w in ("vocal", "voice", "voz", "lead vox", "singer")) or \
            (program is not None and 52 <= program <= 54):
        return "voz"
    lowest = min(tuning) if tuning else 40
    if "bass" in low or "baixo" in low or lowest < 36:
        return "baixo"
    if (program is not None and 0 <= program <= 23) or \
            any(w in low for w in ("piano", "keys", "teclado", "organ", "órgão", "orgao")):
        return "teclado"
    if any(w in low for w in ("gtr", "guit", "violão", "violao")) or \
            (program is not None and 24 <= program <= 39) or program is None:
        return "guitarra"
    return "outro"        # teclados, cordas, sopros… escritos em "tablatura" padrão


# ------------------------------------------------------------- GP3/GP4/GP5 (PyGuitarPro)
def _from_pyguitarpro(path: str) -> _Score:
    import guitarpro
    gs = guitarpro.parse(path)
    QT = guitarpro.Duration.quarterTime          # 960 ticks por semínima
    bars = []
    for h in gs.measureHeaders:
        ts = h.timeSignature
        quarters = ts.numerator * 4.0 / ts.denominator.value
        bars.append(_Bar(quarters, ts.numerator, h.isRepeatOpen,
                         h.repeatClose + 1 if h.repeatClose > 0 else 0,
                         frozenset(i + 1 for i in range(8) if h.repeatAlternative & (1 << i))))
    tempos = [(0, 0.0, float(gs.tempo))]
    tracks = []
    for t in gs.tracks:
        tuning = [s.value for s in t.strings]
        kind = _kind(t.name, t.channel.instrument, tuning, t.isPercussionTrack)
        tr = _Track(t.name.strip() or f"Trilha {t.number}", kind, tuning, program=t.channel.instrument)
        hammer_next: dict[int, bool] = {}
        for mi, m in enumerate(t.measures):
            h = m.header
            for v in m.voices:
                for b in v.beats:
                    mt = b.effect.mixTableChange
                    if mt is not None and mt.tempo is not None and mt.tempo.value > 0:
                        tempos.append((mi, (b.start - h.start) / QT, float(mt.tempo.value)))
                    if b.status != guitarpro.BeatStatus.normal:
                        continue
                    pos, dur = (b.start - h.start) / QT, b.duration.time / QT
                    for n in b.notes:
                        e = n.effect
                        midi = tuning[n.string - 1] + n.value + (t.offset or 0)
                        bend = 0.0
                        if e.bend is not None and e.bend.points:   # PyGuitarPro: 1 = ½ semitom
                            bend = max(p.value for p in e.bend.points) / 2.0
                        slides = [s.name for s in (e.slides or [])]
                        ev = _Ev(mi, pos, dur, n.string, n.value, midi,
                                 tie=n.type == guitarpro.NoteType.tie,
                                 legato=hammer_next.pop(n.string, False),
                                 bend=bend, muted=n.type == guitarpro.NoteType.dead)
                        tr.events.append(ev)
                        if e.hammer or "legatoSlideTo" in slides:
                            hammer_next[n.string] = True
        tracks.append(tr)
    return _Score(gs.title or "", gs.artist or "", bars, tempos, tracks)


# ---------------------------------------------------------- GPX (GP6) e GP (GP7/8)
def _bcfz(data: bytes) -> bytes:
    """Descomprime o contêiner BCFZ do Guitar Pro 6 (LZ77 em bits)."""
    expected = struct.unpack("<i", data[4:8])[0]
    out = bytearray()
    pos, nbits = 64, len(data) * 8

    def bits(k: int) -> int:                     # MSB primeiro
        nonlocal pos
        if pos + k > nbits:
            raise EOFError
        v = 0
        for _ in range(k):
            v = (v << 1) | ((data[pos >> 3] >> (7 - (pos & 7))) & 1)
            pos += 1
        return v

    def rbits(k: int) -> int:                    # LSB primeiro
        nonlocal pos
        if pos + k > nbits:
            raise EOFError
        v = 0
        for i in range(k):
            v |= ((data[pos >> 3] >> (7 - (pos & 7))) & 1) << i
            pos += 1
        return v

    try:
        while len(out) < expected:
            if bits(1):
                ws = bits(4)
                off, size = rbits(ws), rbits(ws)
                src = len(out) - off
                for i in range(min(off, size)):
                    out.append(out[src + i])
            else:
                for _ in range(rbits(2)):
                    out.append(bits(8))
    except EOFError:
        pass
    return bytes(out)


def _bcfs(data: bytes) -> dict[str, bytes]:
    """Lê o mini sistema de arquivos BCFS (setores de 4 KiB) → {nome: conteúdo}."""
    data = data[4:]
    S = 0x1000
    gi = lambda o: struct.unpack("<i", data[o:o + 4])[0]
    files, off = {}, S
    while off + 3 < len(data):
        if gi(off) == 2:
            name = data[off + 4:off + 4 + 127].split(b"\0")[0].decode("utf-8", "replace")
            size = gi(off + 0x8C)
            buf, p, k = bytearray(), off + 0x94, 0
            while True:
                sec = gi(p + 4 * k)
                k += 1
                if sec == 0:
                    break
                off = sec * S
                buf += data[off:off + S]
            files[name] = bytes(buf[:size])
        off += S
    return files


_NOTE_VALUES = {"Whole": 4.0, "Half": 2.0, "Quarter": 1.0, "Eighth": 0.5, "16th": 0.25,
                "32nd": 0.125, "64th": 0.0625, "128th": 0.03125}
_TEMPO_UNIT = {1: 0.5, 2: 1.0, 3: 1.5, 4: 2.0, 5: 3.0}   # unidade do andamento, em semínimas


def _kids(root, tag: str) -> list:
    e = root.find(tag)
    return list(e) if e is not None else []


def _ids(text: Optional[str]) -> list[int]:
    return [int(x) for x in (text or "").split()]


def _from_gpif(xml: bytes) -> _Score:
    r = ET.fromstring(xml)
    title = (r.findtext("Score/Title") or "").strip()
    artist = (r.findtext("Score/Artist") or "").strip()
    rhythms = {}
    for e in _kids(r, "Rhythms"):
        q = _NOTE_VALUES.get((e.findtext("NoteValue") or "Quarter").strip(), 1.0)
        dot = e.find("AugmentationDot")
        if dot is not None:
            c = int(dot.get("count", "1"))
            q *= 2 - 0.5 ** c
        tup = e.find("PrimaryTuplet")
        if tup is not None:
            q *= int(tup.get("den", "1")) / int(tup.get("num", "1"))
        rhythms[e.get("id")] = q
    notes = {e.get("id"): e for e in _kids(r, "Notes")}
    beats = {e.get("id"): e for e in _kids(r, "Beats")}
    voices = {e.get("id"): e for e in _kids(r, "Voices")}
    bars_x = {e.get("id"): e for e in _kids(r, "Bars")}

    def prop(note, name, child):
        p = note.find(f"Properties/Property[@name='{name}']")
        return None if p is None else p.findtext(child)

    # compassos
    bars, bar_ids = [], []
    for mb in _kids(r, "MasterBars"):
        num, den = (int(x) for x in (mb.findtext("Time") or "4/4").split("/"))
        rep = mb.find("Repeat")
        rs = rep is not None and rep.get("start") == "true"
        rc = int(rep.get("count", "0")) if rep is not None and rep.get("end") == "true" else 0
        ends = frozenset(_ids(mb.findtext("AlternateEndings")))
        bars.append(_Bar(num * 4.0 / den, num, rs, rc, ends))
        bar_ids.append(_ids(mb.findtext("Bars")))
    # andamentos
    tempos = []
    for a in r.findall("MasterTrack/Automations/Automation"):
        if (a.findtext("Type") or "").strip() != "Tempo":
            continue
        vals = (a.findtext("Value") or "120 2").split()
        bpm = float(vals[0]) * _TEMPO_UNIT.get(int(vals[1]) if len(vals) > 1 else 2, 1.0)
        bar = int(a.findtext("Bar") or 0)
        frac = float(a.findtext("Position") or 0)
        q = bars[bar].quarters if bar < len(bars) else 4.0
        tempos.append((bar, frac * q, bpm))
    # trilhas
    tracks = []
    for ti, t in enumerate(_kids(r, "Tracks")):
        name = (t.findtext("Name") or f"Trilha {ti + 1}").strip()
        pitches = t.find(".//Property[@name='Tuning']/Pitches")
        tuning_low_high = _ids(pitches.text) if pitches is not None else []
        prog = t.findtext("GeneralMidi/Program") or t.findtext(".//Sounds/Sound/MIDI/Program")
        chan = t.findtext("GeneralMidi/PrimaryChannel")
        inst = (t.find("Instrument").get("ref", "") if t.find("Instrument") is not None else "")
        perc = (chan is not None and chan.strip() == "9") or "drum" in inst.lower() or not tuning_low_high
        kind = _kind(name, int(prog) if prog and prog.strip().isdigit() else None,
                     tuning_low_high, perc)
        arts = []          # bateria (GP7/8): articulação → nota General MIDI
        if kind == "bateria":
            for a in t.findall(".//InstrumentSet/Elements/Element/Articulations/Articulation"):
                try:
                    arts.append(int(a.findtext("OutputMidiNumber") or -1))
                except ValueError:
                    arts.append(-1)
        tuning = list(reversed(tuning_low_high))          # corda 1 = mais aguda
        tr = _Track(name, kind, tuning, program=int(prog) if prog and prog.strip().isdigit() else None)
        nstr = len(tuning)
        slide_next: dict[int, bool] = {}        # slide ligado: a próxima nota da corda é legato
        for bi, ids in enumerate(bar_ids):
            if ti >= len(ids) or str(ids[ti]) not in bars_x:
                continue
            for vid in _ids(bars_x[str(ids[ti])].findtext("Voices")):
                if vid < 0 or str(vid) not in voices:
                    continue
                pos = 0.0
                for bid in _ids(voices[str(vid)].findtext("Beats")):
                    b = beats.get(str(bid))
                    if b is None:
                        continue
                    rr = b.find("Rhythm")
                    dur = rhythms.get(rr.get("ref") if rr is not None else "", 1.0)
                    if b.find("GraceNotes") is not None:      # enfeite: não ocupa tempo
                        continue
                    for nid in _ids(b.findtext("Notes")):
                        n = notes.get(str(nid))
                        if n is None:
                            continue
                        if kind == "bateria":
                            gm = _drum_midi(n, arts, prop)
                            if gm is not None:
                                tr.events.append(_Ev(bi, pos, dur, 0, 0, gm))
                            continue
                        s_idx, fret = prop(n, "String", "String"), prop(n, "Fret", "Fret")
                        if s_idx is None or fret is None:
                            continue
                        s_low = int(s_idx)                    # 0 = corda mais grave
                        if not 0 <= s_low < nstr:
                            continue
                        tie = n.find("Tie")
                        bend = prop(n, "BendDestinationValue", "Float")
                        slide = prop(n, "Slide", "Flags")
                        string = nstr - s_low
                        hopo = n.find("Properties/Property[@name='HopoDestination']") is not None
                        tr.events.append(_Ev(
                            bi, pos, dur, string, int(fret), tuning_low_high[s_low] + int(fret),
                            tie=tie is not None and tie.get("destination") == "true",
                            legato=hopo or slide_next.pop(string, False),
                            bend=(float(bend) / 50.0) if bend else 0.0,   # 100 = 1 tom
                            muted=n.find("Properties/Property[@name='Muted']") is not None))
                        if slide and int(slide) & 2:
                            slide_next[string] = True
                    pos += dur
        tracks.append(tr)
    return _Score(title, artist, bars, tempos, tracks)


def _drum_midi(n, arts: list, prop) -> Optional[int]:
    """Nota de bateria do GPIF → nota General MIDI: pela articulação do instrumento (GP7/8),
    pela propriedade "Midi" ou, no GP6, pelo "Element"/"Variation" mais comuns."""
    ia = n.findtext("InstrumentArticulation")
    if ia is not None and ia.strip().lstrip("-").isdigit():
        k = int(ia)
        if 0 <= k < len(arts) and arts[k] > 0:
            return arts[k]
    m = n.find("Properties/Property[@name='Midi']/Number")
    if m is not None and (m.text or "").strip().isdigit():
        return int(m.text)
    el, var = prop(n, "Element", "Element"), prop(n, "Variation", "Variation")
    gp6 = {(0, 0): 35, (1, 0): 38, (1, 1): 37, (2, 0): 37, (3, 0): 41, (4, 0): 43,
           (5, 0): 45, (6, 0): 47, (7, 0): 48, (8, 0): 50, (10, 0): 42, (10, 1): 46,
           (10, 2): 44, (11, 0): 44, (12, 0): 57, (13, 0): 49, (14, 0): 55, (15, 0): 51,
           (15, 1): 59, (15, 2): 53, (16, 0): 52}
    if el is not None:
        return gp6.get((int(el), int(var or 0)))
    return None


def _gpif_from_file(path: str) -> Optional[bytes]:
    with open(path, "rb") as f:
        head = f.read(4)
        f.seek(0)
        data = f.read() if head in (b"BCFZ", b"BCFS", b"PK\x03\x04") else None
    if data is None:
        return None
    if head == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next((n for n in z.namelist() if n.endswith("score.gpif")), None)
            if name is None:
                raise ValueError("arquivo .gp sem Content/score.gpif")
            return z.read(name)
    raw = _bcfz(data) if head == b"BCFZ" else data
    files = _bcfs(raw)
    if "score.gpif" not in files:
        raise ValueError("arquivo Guitar Pro 6 sem score.gpif")
    return files["score.gpif"]


def load_guitarpro(path: str) -> Song:
    gpif = _gpif_from_file(path)
    sc = _from_gpif(gpif) if gpif is not None else _from_pyguitarpro(path)
    return _build_song(sc)
