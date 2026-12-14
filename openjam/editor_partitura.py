"""Núcleo do editor de partituras do professor (`ferramentas/editor_partituras.py`).

O editor guarda a música como um "projeto" (um dict simples, o mesmo JSON que a página
do editor usa) e grava em **MusicXML** — o formato aberto que o OpenJam já lê e que
MuseScore, TuxGuitar e o próprio Guitar Pro abrem.

Projeto (posições e durações em TICKS: 24 por semínima, o que dá semicolcheia = 6 e
colcheia de tercina = 8):

    {"titulo": "...", "artista": "...", "bpm": 90, "compasso": [4, 4], "compassos": 8,
     "trilhas": [{"tipo": "voz" | "guitarra" | "baixo" | "teclado" | "bateria",
                  "nome": "Voz", "afinacao": [40, 45, 50, 55, 59, 64] (guitarra/baixo),
                  "notas": [{"t": 0, "d": 24, "p": 64, "letra": "can-",
                             "corda": 1, "casa": 0}]}]}

`p` é a altura MIDI (60 = Dó central); na bateria, a nota General MIDI da peça
(36 bumbo, 38 caixa, 42 chimbal…). `letra` termina com "-" quando a palavra continua
na nota seguinte ("can-" "tar"). `corda` 1 = a mais aguda.

Também trata do **pacote de faixas** (o zip ou a pasta do Moises): abre as faixas e a
grade do metrônomo, e salva a partitura dentro do pacote com a `[sincronia]` tirada dos
cliques — assim a partitura cai no tempo da gravação mesmo se o andamento variar.
"""
from __future__ import annotations

import math
import os
import tempfile
from typing import Optional
from xml.sax.saxutils import escape

TPQ = 24                     # ticks por semínima
KINDS = ("voz", "guitarra", "baixo", "teclado", "bateria")
KIND_NAME = {"voz": "Voz", "guitarra": "Guitarra", "baixo": "Baixo", "teclado": "Teclado",
             "bateria": "Bateria"}
DEFAULT_TUNING = {"guitarra": [40, 45, 50, 55, 59, 64], "baixo": [28, 33, 38, 43]}
PROGRAM = {"voz": 53, "guitarra": 27, "baixo": 33, "teclado": 0}   # General MIDI (0-based)
SCORE_NAME = "partitura.musicxml"

# bateria: nota GM da pista → (nome, posição na pauta de percussão, cabeça em x)
DRUM_LANES = {36: ("Bumbo", "F", 4, False), 38: ("Caixa", "C", 5, False),
              43: ("Surdo", "A", 4, False), 45: ("Tom 2", "D", 5, False),
              48: ("Tom 1", "E", 5, False), 42: ("Chimbal", "G", 5, True),
              49: ("Prato de ataque", "A", 5, True), 51: ("Condução", "F", 5, True)}

NAMES = ["C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B"]
SHARP = [0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0]

# figuras: (ticks, tipo, pontos, tercina)
VALUES = [(96, "whole", 0, False), (72, "half", 1, False), (48, "half", 0, False),
          (36, "quarter", 1, False), (24, "quarter", 0, False), (18, "eighth", 1, False),
          (12, "eighth", 0, False), (9, "16th", 1, False), (6, "16th", 0, False),
          (3, "32nd", 0, False), (32, "half", 0, True), (16, "quarter", 0, True),
          (8, "eighth", 0, True), (4, "16th", 0, True), (2, "32nd", 0, True),
          (1, "64th", 0, True)]


def measure_ticks(compasso) -> int:
    num, den = int(compasso[0]), int(compasso[1])
    return num * 4 * TPQ // den


def drum_note(gm) -> Optional[int]:
    """Qualquer nota GM de bateria → a nota da pista do editor (None = peça sem pista)."""
    from .drums import LANE_NOTE, lane_of
    lane = lane_of(gm)
    return LANE_NOTE.get(lane) if lane else None


def new_project(titulo: str = "Nova música") -> dict:
    return {"titulo": titulo, "artista": "", "bpm": 90, "compasso": [4, 4], "compassos": 8,
            "trilhas": [{"tipo": "voz", "nome": "Voz", "notas": []}]}


# ----------------------------------------------------------------- figuras e tempo
_SPLIT_CACHE: dict[int, list] = {}


def split_duration(ticks: int) -> list[tuple[int, str, int, bool]]:
    """Menor soma de figuras escritas que dá `ticks` (preferindo figuras sem tercina)."""
    ticks = int(ticks)
    if ticks in _SPLIT_CACHE:
        return _SPLIT_CACHE[ticks]
    best: list = [(0, 0, [])] + [None] * ticks          # (peças, tercinas, lista)
    for n in range(1, ticks + 1):
        cand = None
        for v in VALUES:
            if v[0] <= n and best[n - v[0]] is not None:
                c, tr, lst = best[n - v[0]]
                key = (c + 1, tr + (1 if v[3] else 0))
                if cand is None or key < cand[:2]:
                    cand = (key[0], key[1], lst + [v])
        best[n] = cand
    out = sorted(best[ticks][2], key=lambda v: -v[0]) if ticks > 0 else []
    _SPLIT_CACHE[ticks] = out
    return out


def _pitch_xml(midi: int) -> str:
    midi = int(round(midi))
    pc, octave = midi % 12, midi // 12 - 1
    alter = "<alter>1</alter>" if SHARP[pc] else ""
    return f"<pitch><step>{NAMES[pc]}</step>{alter}<octave>{octave}</octave></pitch>"


# ------------------------------------------------------------- projeto → MusicXML
def _pieces(notes: list[dict], ml: int, staff_of) -> dict:
    """Corta as notas nas barras de compasso → {(compasso, pauta): [peça]}."""
    out: dict = {}
    for n in notes:
        t, d = int(n["t"]), max(1, int(n["d"]))
        first = True
        while d > 0:
            m = t // ml
            end = min(t + d, (m + 1) * ml)
            piece = {"n": n, "t": t - m * ml, "d": end - t, "first": first,
                     "tie_start": end < t + d, "tie_stop": not first}
            out.setdefault((m, staff_of(n)), []).append(piece)
            d -= end - t
            t = end
            first = False
    return out


def _layers(pieces: list[dict]) -> list[list[list[dict]]]:
    """Agrupa em acordes (mesmo início e duração) e distribui em camadas (vozes do
    MusicXML) sem sobreposição. Devolve [camada][acorde][peça]."""
    chords: dict = {}
    for p in pieces:
        chords.setdefault((p["t"], p["d"]), []).append(p)
    units = sorted(chords.values(), key=lambda c: (c[0]["t"], -c[0]["d"]))
    layers: list[list] = []
    ends: list[int] = []
    for u in units:
        for i, e in enumerate(ends):
            if e <= u[0]["t"]:
                layers[i].append(u)
                ends[i] = u[0]["t"] + u[0]["d"]
                break
        else:
            layers.append([u])
            ends.append(u[0]["t"] + u[0]["d"])
    return layers


def _rest_xml(ticks: int, voice: int, staff: Optional[int]) -> str:
    out = []
    for dur, typ, dots, trip in split_duration(ticks):
        out.append("<note><rest/>" + f"<duration>{dur}</duration><voice>{voice}</voice>"
                   f"<type>{typ}</type>" + "<dot/>" * dots
                   + ("<time-modification><actual-notes>3</actual-notes>"
                      "<normal-notes>2</normal-notes></time-modification>" if trip else "")
                   + (f"<staff>{staff}</staff>" if staff else "") + "</note>")
    return "".join(out)


class _Lyric:
    """Sílabas: decide begin/middle/end/single pelo "-" no fim."""

    def __init__(self):
        self.cont = False

    def xml(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        goes_on = text.endswith("-")
        word = text.rstrip("-").strip() or text
        if self.cont:
            syl = "middle" if goes_on else "end"
        else:
            syl = "begin" if goes_on else "single"
        self.cont = goes_on
        return (f'<lyric number="1"><syllabic>{syl}</syllabic>'
                f"<text>{escape(word)}</text></lyric>")


def _chord_xml(chord: list[dict], kind: str, voice: int, staff: Optional[int],
               pid: str, lyr: _Lyric) -> str:
    """Um acorde (ou nota) — vira várias figuras ligadas se a duração pedir."""
    parts = split_duration(chord[0]["d"])
    chord = sorted(chord, key=lambda p: -int(p["n"]["p"]))
    out = []
    for k, (dur, typ, dots, trip) in enumerate(parts):
        for j, p in enumerate(chord):
            n = p["n"]
            tie_stop = p["tie_stop"] or k > 0
            tie_start = p["tie_start"] or k < len(parts) - 1
            x = ["<note>"]
            if j:
                x.append("<chord/>")
            if kind == "bateria":
                gm = drum_note(n["p"]) or 38
                _name, step, octave, _xh = DRUM_LANES[gm]
                x.append(f"<unpitched><display-step>{step}</display-step>"
                         f"<display-octave>{octave}</display-octave></unpitched>")
            else:
                x.append(_pitch_xml(n["p"]))
            x.append(f"<duration>{dur}</duration>")
            if tie_stop:
                x.append('<tie type="stop"/>')
            if tie_start:
                x.append('<tie type="start"/>')
            if kind == "bateria":
                x.append(f'<instrument id="{pid}-I{gm + 1}"/>')
            x.append(f"<voice>{voice}</voice><type>{typ}</type>" + "<dot/>" * dots)
            if trip:
                x.append("<time-modification><actual-notes>3</actual-notes>"
                         "<normal-notes>2</normal-notes></time-modification>")
            if kind == "bateria":
                x.append("<stem>up</stem>")
                if DRUM_LANES[gm][3]:
                    x.append("<notehead>x</notehead>")
            if staff:
                x.append(f"<staff>{staff}</staff>")
            nots = []
            if tie_stop:
                nots.append('<tied type="stop"/>')
            if tie_start:
                nots.append('<tied type="start"/>')
            if kind in ("guitarra", "baixo") and n.get("corda") is not None \
                    and n.get("casa") is not None:
                nots.append(f"<technical><string>{int(n['corda'])}</string>"
                            f"<fret>{int(n['casa'])}</fret></technical>")
            if nots:
                x.append("<notations>" + "".join(nots) + "</notations>")
            if kind == "voz" and k == 0 and j == 0 and p["first"]:
                x.append(lyr.xml(n.get("letra", "")))
            x.append("</note>")
            out.append("".join(x))
    return "".join(out)


def _attributes(tr: dict, compasso, staves: int) -> str:
    kind = tr["tipo"]
    num, den = int(compasso[0]), int(compasso[1])
    x = [f"<attributes><divisions>{TPQ}</divisions><key><fifths>0</fifths></key>"
         f"<time><beats>{num}</beats><beat-type>{den}</beat-type></time>"]
    if staves > 1:
        x.append(f"<staves>{staves}</staves>")
    if kind == "bateria":
        x.append("<clef><sign>percussion</sign><line>2</line></clef>")
    elif kind == "teclado":
        x.append('<clef number="1"><sign>G</sign><line>2</line></clef>'
                 '<clef number="2"><sign>F</sign><line>4</line></clef>')
    elif kind == "guitarra":
        x.append("<clef><sign>G</sign><line>2</line>"
                 "<clef-octave-change>-1</clef-octave-change></clef>")
    elif kind == "baixo":
        x.append("<clef><sign>F</sign><line>4</line>"
                 "<clef-octave-change>-1</clef-octave-change></clef>")
    else:
        ps = sorted(int(n["p"]) for n in tr.get("notas", []))
        low = ps and ps[len(ps) // 2] < 55
        x.append("<clef><sign>F</sign><line>4</line></clef>" if low
                 else "<clef><sign>G</sign><line>2</line></clef>")
    if kind in ("guitarra", "baixo"):
        tun = tr.get("afinacao") or DEFAULT_TUNING[kind]
        x.append("<staff-details>")
        for i, m in enumerate(sorted(tun), 1):
            pc, octave = m % 12, m // 12 - 1
            alter = "<tuning-alter>1</tuning-alter>" if SHARP[pc] else ""
            x.append(f'<staff-tuning line="{i}"><tuning-step>{NAMES[pc]}</tuning-step>'
                     f"{alter}<tuning-octave>{octave}</tuning-octave></staff-tuning>")
        x.append("</staff-details>")
    x.append("</attributes>")
    return "".join(x)


def project_to_musicxml(proj: dict) -> str:
    compasso = proj.get("compasso") or [4, 4]
    ml = measure_ticks(compasso)
    bpm = float(proj.get("bpm") or 90)
    tracks = [t for t in proj.get("trilhas", []) if t.get("tipo") in KINDS]
    last = max([int(n["t"]) + int(n["d"]) for t in tracks for n in t.get("notas", [])] or [0])
    n_bars = max(1, int(proj.get("compassos") or 1), math.ceil(last / ml))

    head = ['<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC '
            '"-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">\n<score-partwise version="4.0">',
            f"<work><work-title>{escape(proj.get('titulo') or 'Sem título')}</work-title></work>",
            "<identification>"]
    if proj.get("artista"):
        head.append(f'<creator type="composer">{escape(proj["artista"])}</creator>')
    head.append("<encoding><software>OpenJam — editor de partituras</software></encoding>"
                "</identification><part-list>")
    body = []
    for i, tr in enumerate(tracks, 1):
        pid, kind = f"P{i}", tr["tipo"]
        name = escape(tr.get("nome") or KIND_NAME[kind])
        head.append(f'<score-part id="{pid}"><part-name>{name}</part-name>')
        if kind == "bateria":
            for gm, (nm, *_r) in DRUM_LANES.items():
                head.append(f'<score-instrument id="{pid}-I{gm + 1}">'
                            f"<instrument-name>{escape(nm)}</instrument-name></score-instrument>")
            for gm in DRUM_LANES:
                head.append(f'<midi-instrument id="{pid}-I{gm + 1}"><midi-channel>10'
                            f"</midi-channel><midi-program>1</midi-program>"
                            f"<midi-unpitched>{gm + 1}</midi-unpitched></midi-instrument>")
        else:
            ch = 1 + (i - 1) % 15
            ch += ch >= 10
            head.append(f'<score-instrument id="{pid}-I1"><instrument-name>{name}'
                        f'</instrument-name></score-instrument><midi-instrument id="{pid}-I1">'
                        f"<midi-channel>{ch}</midi-channel><midi-program>{PROGRAM[kind] + 1}"
                        "</midi-program></midi-instrument>")
        head.append("</score-part>")

        staves = 2 if kind == "teclado" else 1
        staff_of = (lambda n: 1 if int(n["p"]) >= 60 else 2) if staves == 2 else (lambda n: 1)
        notes = sorted(tr.get("notas", []), key=lambda n: (int(n["t"]), -int(n["p"])))
        if kind == "voz":
            notes = monophonic(notes)
        pieces = _pieces(notes, ml, staff_of)
        lyr = _Lyric()
        body.append(f'<part id="{pid}">')
        for m in range(n_bars):
            x = [f'<measure number="{m + 1}">']
            if m == 0:
                x.append(_attributes(tr, compasso, staves))
                x.append('<direction placement="above"><direction-type><metronome>'
                         f"<beat-unit>quarter</beat-unit><per-minute>{bpm:g}</per-minute>"
                         f'</metronome></direction-type><sound tempo="{bpm:g}"/></direction>')
            pos = 0
            for s in range(1, staves + 1):
                layers = _layers(pieces.get((m, s), []))
                if not layers:
                    layers = [[]]
                for li, layer in enumerate(layers):
                    voice = (s - 1) * 4 + li + 1
                    staff = s if staves > 1 else None
                    if pos:
                        x.append(f"<backup><duration>{pos}</duration></backup>")
                        pos = 0
                    if not layer:
                        x.append('<note><rest measure="yes"/>' f"<duration>{ml}</duration>"
                                 f"<voice>{voice}</voice>"
                                 + (f"<staff>{staff}</staff>" if staff else "") + "</note>")
                        pos = ml
                        continue
                    for chord in layer:
                        t0 = chord[0]["t"]
                        if t0 > pos:
                            x.append(_rest_xml(t0 - pos, voice, staff))
                        x.append(_chord_xml(chord, kind, voice, staff, pid, lyr))
                        pos = t0 + chord[0]["d"]
                    if li == 0 and pos < ml:
                        x.append(_rest_xml(ml - pos, voice, staff))
                        pos = ml
            if m == n_bars - 1:
                x.append('<barline location="right"><bar-style>light-heavy</bar-style></barline>')
            x.append("</measure>")
            body.append("".join(x))
        body.append("</part>")
    head.append("</part-list>")
    return "\n".join(head + body) + "\n</score-partwise>\n"


def monophonic(notes: list[dict]) -> list[dict]:
    """Voz: uma nota por vez (senão o MusicXML vira duas vozes). Notas que começam juntas:
    fica a mais aguda (ou a que tem sílaba); uma nota que invade a seguinte é encurtada."""
    out: list[dict] = []
    for n in sorted(notes, key=lambda n: (int(n["t"]), not n.get("letra"), -int(n["p"]))):
        if out and int(out[-1]["t"]) == int(n["t"]):
            continue
        if out and int(out[-1]["t"]) + int(out[-1]["d"]) > int(n["t"]):
            out[-1] = {**out[-1], "d": int(n["t"]) - int(out[-1]["t"])}
        out.append(n)
    return out


def save_musicxml(proj: dict, path: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(project_to_musicxml(proj))
    os.replace(tmp, path)


# ------------------------------------------------------------- MusicXML → projeto
def guess_fret(midi: int, tuning: list[int], prefer_max: int = 5) -> tuple[int, int]:
    """Corda (1 = mais aguda) e casa mais confortáveis para a nota: a casa mais baixa
    possível, de preferência até a 5ª."""
    tun = sorted(tuning)
    opts = [(len(tun) - i, midi - m) for i, m in enumerate(tun) if 0 <= midi - m <= 24]
    if not opts:
        i = 0 if midi < tun[0] else len(tun) - 1
        return len(tun) - i, max(0, midi - tun[i])
    low = [o for o in opts if o[1] <= prefer_max]
    return min(low or opts, key=lambda o: (o[1], o[0]))


def musicxml_to_project(path: str) -> dict:
    """Lê um MusicXML (do editor ou de outro programa) como projeto do editor."""
    from .importers.musicxml import parse_score
    sc = parse_score(path)
    bars = sc.bars or [(0.0, 4.0, 4, 4)]
    compasso = [int(bars[0][2]), int(bars[0][3])]
    ml = measure_ticks(compasso)
    first_len = round((bars[0][1] - bars[0][0]) * TPQ)
    shift = ml - first_len if 0 < first_len < ml else 0       # anacruse: fim do 1º compasso
    proj = {"titulo": sc.title, "artista": sc.artist,
            "bpm": round(sc.tempo.changes[0][1], 2), "compasso": compasso,
            "compassos": max(1, len(bars)), "trilhas": []}
    for p in sc.parts:
        kind = p.kind
        groups: dict[str, list] = {}
        for e in p.events:
            key = e.voice if kind == "voz" else "1"
            groups.setdefault(key, []).append(e)
        for vid, evs in groups.items():
            name = p.name + (f" (voz {vid})" if len(groups) > 1 else "")
            tr = {"tipo": kind, "nome": name, "notas": []}
            if kind in ("guitarra", "baixo"):
                tr["afinacao"] = sorted(p.tuning) if p.tuning else list(DEFAULT_TUNING[kind])
            open_ties: dict = {}
            for e in sorted(evs, key=lambda e: (e.start, -(e.midi or 0))):
                t = round(e.start * TPQ) + shift
                d = max(1, round(e.dur * TPQ))
                if kind == "bateria":
                    if e.tie_stop:
                        continue
                    gm = drum_note(e.drum)
                    if gm is not None:
                        tr["notas"].append({"t": t, "d": d, "p": gm})
                    continue
                midi = int(round(e.midi))
                key = (e.string, midi)
                prev = open_ties.get(key)
                if e.tie_stop and prev is not None and prev["t"] + prev["d"] == t:
                    prev["d"] += d
                    continue
                n = {"t": t, "d": d, "p": midi}
                if kind == "voz" and e.lyric:
                    n["letra"] = e.lyric
                if kind in ("guitarra", "baixo"):
                    if e.string is not None and e.fret is not None:
                        n["corda"], n["casa"] = e.string, e.fret
                    else:
                        n["corda"], n["casa"] = guess_fret(midi, tr["afinacao"])
                tr["notas"].append(n)
                open_ties[key] = n
            proj["trilhas"].append(tr)
    if shift:
        proj["compassos"] = max(1, len(bars))
    return proj


# -------------------------------------------------------------- pacote de faixas
AUDIO_URL = "/faixa/{i}"


def open_package(path: str) -> dict:
    """Abre o zip/pasta de faixas: as faixas, a grade de tempos (do metrônomo, se houver;
    senão detectada na bateria) e, se houver, a partitura do editor e a sincronia."""
    from .importers.stems import _beats_cached, extract_zip, load_stems
    from .sincronia import read_manifest
    song = load_stems(path, analyze=False, score=False)
    stems = song.stems
    folder = extract_zip(path) if path.lower().endswith(".zip") else path
    _text, man = read_manifest(folder)
    beats = _beats_cached(stems)
    has_click = any(st.kind == "metronomo" for st in stems)
    from .sincronia import stem_category
    out = {"pacote": path, "titulo": song.title, "artista": song.artist,
           "faixas": [{"i": i, "nome": st.name, "tipo": st.kind, "arquivo": os.path.basename(st.path),
                       "categoria": STEM_KIND.get(stem_category(st), ""),
                       "atraso": st.offset, "volume": st.gain, "duracao": st.duration}
                      for i, st in enumerate(stems)],
           "batidas": [[round(t, 4), bool(b)] for t, b in beats],
           "fonte_batidas": "metronomo" if has_click else ("bateria" if beats else ""),
           "projeto": None, "pontos": None, "partitura_outra": None, "partitura": None}
    score = man.get("partitura")
    if score:
        sp = os.path.join(folder, score)
        if score.lower().endswith((".musicxml", ".xml", ".mxl")) and os.path.exists(sp):
            out["projeto"] = musicxml_to_project(sp)
            out["partitura"] = score
            pts = (man.get("sincronia") or {}).get("pontos")
            if pts:
                bpm = float(out["projeto"]["bpm"] or 120)
                out["pontos"] = [[s * bpm / 60.0, a] for s, a in pts]   # semínimas → áudio
        elif os.path.exists(sp):
            # partitura de outro programa (Guitar Pro, MIDI…): vira o ponto de partida, e a
            # sincronia dela continua valendo (os segundos dela viram semínimas no mesmo bpm)
            from .importers import load_song
            try:
                out["projeto"] = song_to_project(load_song(sp))
                out["partitura_outra"] = score
                pts = (man.get("sincronia") or {}).get("pontos")
                if pts:
                    bpm = float(out["projeto"]["bpm"])
                    out["pontos"] = [[s * bpm / 60.0, a] for s, a in pts]
            except Exception as e:      # noqa: BLE001 — partitura ilegível: começa do zero
                out["aviso"] = f"Não consegui ler a partitura {score}: {e}"
    if out["projeto"] is None:
        proj = new_project(song.title or "Nova música")
        proj["artista"] = song.artist or ""
        kinds = []
        for f in out["faixas"]:
            if f["categoria"] and f["categoria"] not in kinds:
                kinds.append(f["categoria"])
        kinds.sort(key=KINDS.index)
        proj["trilhas"] = [new_track(k) for k in (kinds or ["voz"])]
        out["projeto"] = proj
    return out


STEM_KIND = {"voz": "voz", "guitarra": "guitarra", "baixo": "baixo", "teclas": "teclado",
             "bateria": "bateria"}


def new_track(kind: str) -> dict:
    tr = {"tipo": kind, "nome": KIND_NAME[kind], "notas": []}
    if kind in DEFAULT_TUNING:
        tr["afinacao"] = list(DEFAULT_TUNING[kind])
    return tr


def song_to_project(song) -> dict:
    """Song (Guitar Pro, MIDI…) → projeto, num andamento só (o do início)."""
    beats = [t for t, _ in song.beats]
    bpm = float(song.bpm or 0)
    if not bpm and len(beats) > 2:
        import numpy as np
        bpm = 60.0 / float(np.median(np.diff(beats)))
    bpm = round(bpm or 120.0, 2)
    downs = [i for i, (_t, b) in enumerate(song.beats) if b]
    num = downs[1] - downs[0] if len(downs) > 1 and 1 < downs[1] - downs[0] <= 12 else 4
    proj = {"titulo": song.title or "Sem título", "artista": song.artist or "", "bpm": bpm,
            "compasso": [num, 4], "compassos": 1, "trilhas": []}
    q = lambda s: int(round(s * bpm / 60.0 * TPQ))       # noqa: E731
    end = 0
    for v in song.voices:
        kind = v.instrument if v.instrument in KINDS else "teclado"
        tr = new_track(kind)
        tr["nome"] = v.name or tr["nome"]
        if kind in DEFAULT_TUNING and v.tuning:
            tr["afinacao"] = sorted(int(m) for m in v.tuning)
        for n in v.notes:
            t, d = q(n.start), max(1, q(n.end) - q(n.start))
            if kind == "bateria":
                gm = drum_note(n.midi)
                if gm is None:
                    continue
                note = {"t": t, "d": 6, "p": gm}
            else:
                note = {"t": t, "d": d, "p": int(round(n.midi))}
                if kind == "voz" and n.lyric:
                    note["letra"] = n.lyric
                if kind in DEFAULT_TUNING:
                    if n.string is not None and n.fret is not None:
                        note["corda"], note["casa"] = int(n.string), int(n.fret)
                    else:
                        note["corda"], note["casa"] = guess_fret(note["p"], tr["afinacao"])
            tr["notas"].append(note)
            end = max(end, t + note["d"])
        if tr["notas"]:
            proj["trilhas"].append(tr)
    proj["compassos"] = max(1, math.ceil(end / measure_ticks(proj["compasso"])))
    return proj


def open_any(path: str) -> dict:
    """Abre o que o professor escolher: pacote de faixas (zip/pasta), MusicXML (do editor ou
    de outro programa) ou outra partitura (Guitar Pro, MIDI) como ponto de partida."""
    low = path.lower()
    if os.path.isdir(path) or low.endswith(".zip"):
        return {"tipo": "pacote", **open_package(path)}
    if low.endswith((".musicxml", ".xml", ".mxl")):
        return {"tipo": "partitura", "caminho": path if low.endswith(".musicxml") else None,
                "projeto": musicxml_to_project(path)}
    from .importers import load_song
    return {"tipo": "partitura", "caminho": None, "projeto": song_to_project(load_song(path)),
            "aviso": "Importado de " + os.path.basename(path) + ": ao salvar, vira um .musicxml."}


def stem_paths(path: str) -> list[str]:
    from .importers.stems import load_stems
    return [st.path for st in load_stems(path, analyze=False, score=False).stems]


def save_to_package(path: str, proj: dict, pontos: Optional[list] = None,
                    score_name: Optional[str] = None) -> str:
    """Grava a partitura dentro do pacote de faixas (zip ou pasta), com a [sincronia]
    `pontos` = [[semínimas, segundos no áudio], ...]. Devolve o nome da partitura."""
    from .importers.musicxml import load_musicxml
    from .importers.stems import load_stems
    from .model import TimeMap
    from .sincronia import save_package, stem_entries
    name = score_name if score_name and score_name.lower().endswith(".musicxml") else SCORE_NAME
    tmpdir = tempfile.mkdtemp(prefix="openjam_editor_")
    src = os.path.join(tmpdir, name)
    save_musicxml(proj, src)
    bpm = float(proj.get("bpm") or 120)
    tm = TimeMap([(q * 60.0 / bpm, a) for q, a in pontos]) if pontos else None
    stems = load_stems(path, analyze=False, score=False).stems
    voices = load_musicxml(src).voices
    save_package(path, src, tm, stem_entries(stems, voices), notas=[])
    if tm is None:     # sem grade: tira uma [sincronia] velha que não vale mais
        _drop_sync(path)
    return name


def _drop_sync(path: str) -> None:
    from .importers.stems import extract_zip
    from .sincronia import _strip_section, read_manifest, update_zip
    folder = extract_zip(path) if path.lower().endswith(".zip") else path
    text, man = read_manifest(folder)
    if not man.get("sincronia"):
        return
    text = _strip_section(text, "sincronia")
    if os.path.isdir(path):
        with open(os.path.join(path, "openjam.toml"), "w", encoding="utf-8") as f:
            f.write(text)
    else:
        update_zip(path, {"openjam.toml": text.encode("utf-8")})


def read_lyrics(path: str, pacote: Optional[str] = None) -> tuple[list[dict], Optional[dict]]:
    """Letra sincronizada (.lrc ou LRCLIB) → linhas com o tempo de cada palavra, em
    segundos do áudio. Linhas sem tempo por palavra têm as palavras espalhadas.
    Com o pacote de faixas, a letra é encaixada na faixa de voz (o mesmo ajuste automático
    do OpenJam e da ferramenta de sincronia) quando a confiança é alta ou média.
    Devolve (linhas, ajuste ou None)."""
    from .lyrics import convert_to_lrc, parse_lrc, shift_lines
    lines, _meta = parse_lrc(convert_to_lrc(path))
    ajuste = None
    if pacote:
        from .importers.stems import load_stems
        from .sincronia import align_lyrics
        try:
            a = align_lyrics(lines, load_stems(pacote, analyze=False, score=False).stems)
        except Exception:      # noqa: BLE001 — sem ajuste, a letra vem como está
            a = None
        if a is not None:
            ajuste = {"segundos": a.shift, "confianca": a.confidence, "texto": a.describe(),
                      "aplicado": a.confidence in ("alta", "média") and abs(a.shift) >= 0.02}
            if ajuste["aplicado"]:
                shift_lines(lines, a.shift)
    out = []
    for ln in lines:
        if ln.words:
            words = [{"t": w.start, "texto": w.text.strip()} for w in ln.words if w.text.strip()]
        else:
            toks = ln.text.split()
            span = max(0.2, ln.end - ln.start)
            words = [{"t": ln.start + span * k / max(1, len(toks)), "texto": tk}
                     for k, tk in enumerate(toks)]
        out.append({"inicio": ln.start, "fim": ln.end, "texto": ln.text, "palavras": words})
    return out, ajuste


def transcribe_voice(path: str) -> list[dict]:
    """Notas extraídas das faixas de voz do pacote (rascunho para o professor corrigir):
    [{"nome", "notas": [[início s, fim s, midi], ...]}]."""
    from .importers.stems import load_stems
    song = load_stems(path, analyze=True, score=False)
    return [{"nome": v.name, "notas": [[round(n.start, 4), round(n.end, 4), float(n.midi)]
                                       for n in v.notes]}
            for v in song.voices if v.notes]
