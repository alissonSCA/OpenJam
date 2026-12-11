"""Importação de Guitar Pro: GP5 (escrito com a PyGuitarPro), GP7 (.gp = zip com
score.gpif) e GP6 (.gpx = BCFZ/BCFS), com repetições, andamento, ligadura, hammer-on,
acorde e corda/casa da tablatura. Os arquivos são gerados aqui mesmo (sem direitos
autorais de terceiros)."""
import os
import struct
import sys
import tempfile
import zipfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openjam.importers import load_song
from openjam.importers.guitarpro import _Bar, _bcfs, _bcfz, playback_order


def _gp5(path):
    import guitarpro as gp
    s = gp.Song()
    s.title, s.artist, s.tempo = "Teste GP5", "OpenJam", 120
    t = s.tracks[0]
    t.name = "Guitarra"
    t.channel.instrument = 25
    for _ in range(2):
        s.newMeasure()
    # compasso 1: Mi solto (semínima), Lá casa 2 com hammer para a casa 4, ligadura
    def beat(m, notes, value=4, start_q=0):
        v = t.measures[m].voices[0]
        b = gp.Beat(v, status=gp.BeatStatus.normal)
        b.duration = gp.Duration(value=value)
        for string, fret, kw in notes:
            n = gp.Note(b, value=fret, string=string, type=kw.get("type", gp.NoteType.normal))
            if kw.get("hammer"):
                n.effect.hammer = True
            b.notes.append(n)
        v.beats.append(b)
        return b
    beat(0, [(1, 0, {})])                                     # Mi4
    beat(0, [(5, 2, {"hammer": True})])                       # Si2 → hammer
    beat(0, [(5, 4, {})])                                     # Dó#3 (ligado)
    beat(0, [(5, 4, {"type": gp.NoteType.tie})])              # ligadura: estende o anterior
    # compasso 2: acorde (Mi menor) em mínima + 2 semínimas
    beat(1, [(6, 0, {}), (5, 2, {}), (4, 2, {})], value=2)
    beat(1, [(3, 0, {})])
    beat(1, [(2, 0, {})])
    # compasso 3: uma semínima e pausa
    beat(2, [(1, 3, {})])
    # repetição: compassos 2–3 tocados duas vezes
    s.measureHeaders[1].isRepeatOpen = True
    s.measureHeaders[2].repeatClose = 1
    gp.write(s, path)


def test_gp5_pyguitarpro():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "teste.gp5")
    _gp5(p)
    s = load_song(p)
    assert s.title == "Teste GP5" and s.bpm == 120
    v = s.voices[0]
    assert v.instrument == "guitarra"
    ns = v.notes
    # 1º compasso: Mi4 (1/0), Si2 (5/2), Dó#3 (5/4, ligado, com a ligadura somada)
    assert [(n.string, n.fret, int(n.midi)) for n in ns[:3]] == [(1, 0, 64), (5, 2, 47), (5, 4, 49)]
    assert ns[2].legato and not ns[1].legato
    assert abs(ns[2].start - 1.0) < 1e-6 and abs(ns[2].end - 2.0) < 1e-6     # 2 semínimas a 120
    # acorde: 3 notas no mesmo instante, só a mais aguda avaliada
    chord = [n for n in ns if abs(n.start - 2.0) < 1e-6]
    assert sorted(int(n.midi) for n in chord) == [40, 47, 52]
    assert [n.scored for n in sorted(chord, key=lambda n: -n.midi)] == [True, False, False]
    # repetição: compassos 2 e 3 duas vezes → o Sol3 solto aparece 2 vezes (2,0+1,0 e 6,0+1,0)
    g = [n.start for n in ns if n.string == 3 and n.fret == 0]
    assert [round(x, 3) for x in g] == [3.0, 7.0]
    assert len(s.beats) == 4 * 5 and sum(b for _, b in s.beats) == 5   # 5 compassos tocados


def test_ordem_com_ritornelo_e_casas():
    # | 0 |: 1 | 2 (1ª vez) :| 3 (2ª vez) | 4 |
    bars = [_Bar(4), _Bar(4, repeat_start=True), _Bar(4, endings=frozenset({1}), repeat_count=2),
            _Bar(4, endings=frozenset({2})), _Bar(4)]
    assert playback_order(bars) == [0, 1, 2, 1, 3, 4]
    # ritornelo de 3 vezes, sem casas
    bars = [_Bar(4, repeat_start=True), _Bar(4, repeat_count=3), _Bar(4)]
    assert playback_order(bars) == [0, 1, 0, 1, 0, 1, 2]


_GPIF = """<?xml version="1.0" encoding="utf-8"?>
<GPIF><Score><Title><![CDATA[Teste GPIF]]></Title><Artist><![CDATA[OpenJam]]></Artist></Score>
<MasterTrack><Tracks>0 1</Tracks><Automations>
 <Automation><Type>Tempo</Type><Bar>0</Bar><Position>0</Position><Value>60 2</Value></Automation>
 <Automation><Type>Tempo</Type><Bar>1</Bar><Position>0</Position><Value>120 2</Value></Automation>
</Automations></MasterTrack>
<Tracks>
 <Track id="0"><Name><![CDATA[Gtr.I]]></Name><Properties><Property name="Tuning"><Pitches>40 45 50 55 59 64</Pitches></Property></Properties>
  <GeneralMidi><Program>29</Program><PrimaryChannel>0</PrimaryChannel></GeneralMidi></Track>
 <Track id="1"><Name><![CDATA[Drumkit]]></Name><GeneralMidi><Program>0</Program><PrimaryChannel>9</PrimaryChannel></GeneralMidi></Track>
</Tracks>
<MasterBars>
 <MasterBar><Time>4/4</Time><Bars>0 1</Bars></MasterBar>
 <MasterBar><Time>2/4</Time><Bars>2 3</Bars></MasterBar>
</MasterBars>
<Bars><Bar id="0"><Voices>0 -1 -1 -1</Voices></Bar><Bar id="1"><Voices>-1 -1 -1 -1</Voices></Bar>
 <Bar id="2"><Voices>1 -1 -1 -1</Voices></Bar><Bar id="3"><Voices>-1 -1 -1 -1</Voices></Bar></Bars>
<Voices><Voice id="0"><Beats>0 1</Beats></Voice><Voice id="1"><Beats>2</Beats></Voice></Voices>
<Beats>
 <Beat id="0"><Rhythm ref="0"/><Notes>0</Notes></Beat>
 <Beat id="1"><Rhythm ref="1"/><Notes>1</Notes></Beat>
 <Beat id="2"><Rhythm ref="0"/><Notes>2</Notes></Beat>
</Beats>
<Notes>
 <Note id="0"><Properties><Property name="String"><String>0</String></Property><Property name="Fret"><Fret>3</Fret></Property></Properties></Note>
 <Note id="1"><Properties><Property name="String"><String>1</String></Property><Property name="Fret"><Fret>2</Fret></Property>
   <Property name="HopoDestination"><Enable/></Property></Properties></Note>
 <Note id="2"><Properties><Property name="String"><String>5</String></Property><Property name="Fret"><Fret>5</Fret></Property>
   <Property name="BendDestinationValue"><Float>100</Float></Property></Properties></Note>
</Notes>
<Rhythms><Rhythm id="0"><NoteValue>Half</NoteValue></Rhythm>
 <Rhythm id="1"><NoteValue>Quarter</NoteValue><AugmentationDot count="1"/></Rhythm></Rhythms>
</GPIF>"""


def _check_gpif_song(s):
    assert s.title == "Teste GPIF" and len(s.voices) == 1            # bateria ignorada
    v = s.voices[0]
    ns = v.notes
    # 60 bpm: mínima = 2 s; semínima pontuada = 1,5 s
    assert [(n.string, n.fret, int(n.midi)) for n in ns] == [(6, 3, 43), (5, 2, 47), (1, 5, 69)]
    assert abs(ns[1].start - 2.0) < 1e-6 and abs(ns[1].end - 3.5) < 1e-6 and ns[1].legato
    # compasso 2 a 120 bpm (começa em 4 s); bend de 1 tom
    assert abs(ns[2].start - 4.0) < 1e-6 and abs(ns[2].end - 5.0) < 1e-6
    assert ns[2].bend == 2.0


def test_gp7_zip_gpif():
    p = os.path.join(tempfile.mkdtemp(), "teste.gp")
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Content/score.gpif", _GPIF)
    _check_gpif_song(load_song(p))


def _literal_bcfz(raw: bytes) -> bytes:
    """Comprime 'sem compressão' (só literais), no formato BCFZ."""
    bits = []

    def put(v, k, reverse=False):
        rng = range(k) if reverse else range(k - 1, -1, -1)
        bits.extend((v >> i) & 1 for i in rng)
    i = 0
    while i < len(raw):
        chunk = raw[i:i + 3]
        put(0, 1)
        put(len(chunk), 2, reverse=True)
        for b in chunk:
            put(b, 8)
        i += 3
    bits += [0] * (-len(bits) % 8)
    body = bytes(int("".join(map(str, bits[j:j + 8])), 2) for j in range(0, len(bits), 8))
    return b"BCFZ" + struct.pack("<i", len(raw)) + body


def _bcfs_image(files: dict) -> bytes:
    S = 0x1000
    sectors = [bytes(S)]                 # setor 0 vazio
    entries = []
    for name, data in files.items():
        entry_idx = len(sectors)
        sectors.append(None)             # reservado para a entrada
        ptrs = []
        for k in range(0, len(data), S):
            ptrs.append(len(sectors))
            sectors.append(data[k:k + S].ljust(S, b"\0"))
        e = bytearray(S)
        e[0:4] = struct.pack("<i", 2)
        e[4:4 + len(name)] = name.encode()
        e[0x8C:0x90] = struct.pack("<i", len(data))
        for j, sct in enumerate(ptrs):
            e[0x94 + 4 * j:0x98 + 4 * j] = struct.pack("<i", sct)
        sectors[entry_idx] = bytes(e)
        entries.append(entry_idx)
    return b"BCFS" + b"".join(sectors)


def test_gpx_bcfz_bcfs():
    img = _bcfs_image({"misc.xml": b"<x/>", "score.gpif": _GPIF.encode()})
    assert _bcfs(_bcfz(_literal_bcfz(img)))["score.gpif"] == _GPIF.encode()
    # arquivo .gp5 que na verdade é GP6: decide pelo conteúdo, não pela extensão
    p = os.path.join(tempfile.mkdtemp(), "engano.gp5")
    with open(p, "wb") as f:
        f.write(_literal_bcfz(img))
    _check_gpif_song(load_song(p))


def test_gp_na_biblioteca_e_no_app():
    from openjam.library import scan
    d = tempfile.mkdtemp()
    _gp5(os.path.join(d, "teste.gp5"))
    es = [e for e in scan([d], cache_file=os.path.join(d, "c.json")) if e.path]
    assert [(e.kind, e.title) for e in es] == [("guitarpro", "Teste GP5")]
    assert "guitarra" in es[0].instruments

    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.guitar import simulate_guitarist
    from openjam.model import Voice
    s = load_song(os.path.join(d, "teste.gp5"))
    s.voices.append(Voice("Baixo", [type(n)(n.start, n.end, n.midi - 12) for n in s.voices[0].notes],
                          instrument="baixo"))
    v = s.voices[0]
    sig = simulate_guitarist(Voice("x", [n for n in v.notes if n.scored]))
    app = App(s, FileInput(sig, 44100), latency=0.0, engine=AudioEngine(44100, "null"),
              instrument="guitarra")
    # as outras trilhas viram a "banda sintetizada" (tecla B), a sua não
    assert any(t.kind == "acompanhamento" for t in app.engine.tracks)
    # corda/casa do arquivo preservadas (não recalculadas)
    assert (v.notes[1].string, v.notes[1].fret) == (5, 2)
    app.clock.running = True
    t = 0.0
    while t < s.duration + 0.5:
        app.update(t); t += 1 / 60
    sc = app.scorers[0]
    # nota ligada (hammer-on) sem palhetada vale cheio; o resto foi palhetado
    assert sc.percent() > 90, [round(sc.note_accuracy(n) or 0, 2) for n in v.notes if n.scored]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
