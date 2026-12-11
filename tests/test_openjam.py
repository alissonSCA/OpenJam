"""Testes: rode com `python -m pytest tests` (ou `python tests/test_openjam.py`)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openjam.demo import demo_song, export_midi, export_ultrastar, simulate_singer, write_wav
from openjam.importers import load_song
from openjam.pitch import YinDetector, hz_to_midi, track_pitch
from openjam.scoring import Scorer

TMP = tempfile.mkdtemp()
SR = 44100


def test_yin_precisao():
    det = YinDetector(SR)
    for f in [82.41, 130.8, 220.0, 440.0, 880.0]:
        t = np.arange(4096) / SR
        x = 0.3 * np.sin(2 * np.pi * f * t) + 0.2 * np.sin(4 * np.pi * f * t)
        r = det.detect(x[:2048])
        assert abs(hz_to_midi(r.hz) - hz_to_midi(f)) * 100 < 5, f
    assert det.detect(np.zeros(2048)).hz is None


def test_ultrastar_dueto():
    p = os.path.join(TMP, "d.txt")
    open(p, "w", encoding="utf-8").write(
        "#TITLE:Teste\n#ARTIST:Eu\n#BPM:150\n#GAP:1000\n"
        "P1\n: 0 4 0 Lá\n* 4 4 2 lá\n- 10\nF 12 2 0 hey\n: 16 4 4 fim\n"
        "P2\n: 0 4 -5 Ô\n: 4 8 -3 ô\nE\n")
    s = load_song(p)
    assert s.title == "Teste" and len(s.voices) == 2
    v1 = s.voices[0]
    assert [n.midi for n in v1.notes] == [60, 62, 64]   # freestyle ignorado
    assert v1.notes[1].golden and v1.notes[1].phrase_end
    spb = 60 / (150 * 4)
    assert abs(v1.notes[0].start - 1.0) < 1e-9
    assert abs(v1.notes[2].start - (1.0 + 16 * spb)) < 1e-9
    assert s.voices[1].notes[0].midi == 55


def test_roundtrip_midi_e_ultrastar():
    s = demo_song()
    for ext, fn in ((".mid", export_midi), (".txt", export_ultrastar)):
        p = os.path.join(TMP, "demo" + ext)
        fn(s, p)
        s2 = load_song(p)
        assert len(s2.voices) == 2
        for v, v2 in zip(s.voices, s2.voices):
            assert [n.midi for n in v.notes] == [n.midi for n in v2.notes]
            assert max(abs(a.start - b.start) for a, b in zip(v.notes, v2.notes)) < 0.03
            assert [n.lyric for n in v.notes] == [n.lyric for n in v2.notes]


MUSICXML = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <work><work-title>Coral teste</work-title></work>
  <part-list>
    <score-part id="P1"><part-name>Soprano/Contralto</part-name></score-part>
    <score-part id="P2"><part-name>Baixo</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>2</divisions></attributes>
      <direction><sound tempo="60"/></direction>
      <note><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration><voice>1</voice>
        <lyric><syllabic>begin</syllabic><text>Ale</text></lyric></note>
      <note><pitch><step>F</step><alter>1</alter><octave>4</octave></pitch><duration>2</duration><voice>1</voice>
        <tie type="start"/></note>
      <note><pitch><step>F</step><alter>1</alter><octave>4</octave></pitch><duration>2</duration><voice>1</voice>
        <tie type="stop"/></note>
      <note><rest/><duration>2</duration><voice>1</voice></note>
      <backup><duration>8</duration></backup>
      <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>2</voice></note>
      <note><pitch><step>A</step><octave>3</octave></pitch><duration>4</duration><voice>2</voice></note>
      <note><chord/><pitch><step>B</step><octave>3</octave></pitch><duration>4</duration><voice>2</voice></note>
    </measure>
  </part>
  <part id="P2">
    <measure number="1">
      <attributes><divisions>1</divisions></attributes>
      <note><pitch><step>C</step><octave>3</octave></pitch><duration>4</duration><voice>1</voice></note>
    </measure>
  </part>
</score-partwise>"""


def test_musicxml_coral():
    p = os.path.join(TMP, "c.musicxml")
    open(p, "w").write(MUSICXML)
    s = load_song(p)
    assert s.title == "Coral teste"
    names = [v.name for v in s.voices]
    assert len(s.voices) == 3, names
    sop = next(v for v in s.voices if v.name.endswith("(voz 1)"))
    assert [n.midi for n in sop.notes] == [64, 66]         # ligadura juntou o Fá#
    assert abs(sop.notes[1].duration - 2.0) < 1e-9         # 2 semínimas a 60 bpm
    assert sop.notes[0].lyric == "Ale-"
    alto = next(v for v in s.voices if v.name.endswith("(voz 2)"))
    assert [n.midi for n in alto.notes] == [60, 59]        # acorde: fica a mais aguda
    assert abs(alto.notes[1].start - 2.0) < 1e-9
    baixo = next(v for v in s.voices if v.name == "Baixo")
    assert baixo.notes[0].midi == 48 and abs(baixo.notes[0].end - 4.0) < 1e-9


def _score(song, voice_idx, sig, octave_free=True):
    det = YinDetector(SR)
    sc = Scorer(song.voices[voice_idx], 50, octave_free)
    for t, r in track_pitch(sig, SR, 2048, 735, det):
        sc.feed(t, r.midi if r.hz and r.confidence > 0.5 else None)
    return sc.percent()


def test_pontuacao():
    s = demo_song()
    bom = _score(s, 0, simulate_singer(s.voices[0]))
    errado = _score(s, 0, simulate_singer(s.voices[0], wrong_every=3))
    oitava = _score(s, 0, simulate_singer(s.voices[0], octave=-1))
    oitava_estrita = _score(s, 0, simulate_singer(s.voices[0], octave=-1), octave_free=False)
    voz_errada = _score(s, 0, simulate_singer(s.voices[1]))
    assert bom > 80, bom
    assert errado < bom - 20, (errado, bom)
    assert oitava > 80, oitava
    assert oitava_estrita < 10, oitava_estrita
    assert voz_errada < 30, voz_errada


def test_extrair_melodia_de_wav():
    s = demo_song()
    p = os.path.join(TMP, "canto.wav")
    write_wav(p, simulate_singer(s.voices[0]))
    s2 = load_song(p)
    got = [n.midi for n in s2.voices[0].notes]
    want = [n.midi for n in s.voices[0].notes]
    # notas repetidas e coladas podem se fundir; exige a sequência sem repetições
    dedup = lambda xs: [x for i, x in enumerate(xs) if i == 0 or x != xs[i - 1]]
    assert dedup(got) == dedup(want), (got, want)


COMPASSOS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>Voz</part-name></score-part></part-list>
  <part id="P1">
    <measure number="0" implicit="yes">
      <attributes><divisions>1</divisions><time><beats>3</beats><beat-type>4</beat-type></time></attributes>
      <direction><sound tempo="60"/></direction>
      <note><pitch><step>G</step><octave>4</octave></pitch><duration>1</duration></note>
    </measure>
    <measure number="1">
      <note><pitch><step>C</step><octave>5</octave></pitch><duration>3</duration></note>
    </measure>
    <measure number="2">
      <attributes><time><beats>6</beats><beat-type>8</beat-type></time></attributes>
      <note><pitch><step>C</step><octave>5</octave></pitch><duration>3</duration></note>
    </measure>
  </part>
</score-partwise>"""


def test_grade_de_compassos():
    # MusicXML: anacruse de 1 tempo, um 3/4 e um 6/8 (2 tempos pontuados), a 60 bpm
    p = os.path.join(TMP, "compassos.musicxml")
    open(p, "w").write(COMPASSOS_XML)
    s = load_song(p)
    assert s.beats == [(0.0, True), (1.0, True), (2.0, False), (3.0, False),
                       (4.0, True), (5.5, False), (7.0, True)], s.beats
    # demo (4/4, 90 bpm, primeira nota em 3 s): compasso na 1ª nota e a cada 4 tempos
    d = demo_song()
    bars = [t for t, b in d.beats if b]
    assert abs(bars[1] - 3.0) < 1e-9 and abs(bars[2] - bars[1] - 4 * 60 / 90) < 1e-9
    assert d.beats[0][0] >= 0 and d.beats[-1][0] >= d.duration
    assert d.beats_between(3.0, 4.4) == [(3.0, True), (3.0 + 2 / 3, False), (3.0 + 4 / 3, False)]
    # MIDI sem time_signature: 4/4 no andamento do arquivo
    pm = os.path.join(TMP, "grade.mid")
    export_midi(d, pm, bpm=120)
    sm = load_song(pm)
    assert sm.beats[:5] == [(0.0, True), (0.5, False), (1.0, False), (1.5, False), (2.0, True)]
    # UltraStar: tempo = #BPM, compasso começa no #GAP
    pu = os.path.join(TMP, "grade.txt")
    export_ultrastar(d, pu)
    su = load_song(pu)
    assert su.beats[0] == (0.0, True) and abs(su.beats[1][0] - 0.2) < 1e-9


def test_nota_mostrada_curva_logaritmica():
    from openjam.scoring import grade
    assert grade(0) == 0 and abs(grade(100) - 100) < 1e-9
    assert [round(grade(p)) for p in (30, 50, 70, 90)] == [57, 74, 86, 96]
    # sempre sobe, e cada ponto custa mais quanto mais alto se está
    passos = [grade(p + 10) - grade(p) for p in range(0, 100, 10)]
    assert all(x > 0 for x in passos) and passos == sorted(passos, reverse=True)
    assert grade(-5) == 0 and grade(130) == 100


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)


def _feed_curva(curva, tol=50.0, **kw):
    """Alimenta o Scorer com uma curva de altura (função t → midi|None) a 60 quadros/s
    sobre uma nota Dó4 de 1 s."""
    from openjam.model import Note, Voice
    sc = Scorer(Voice("v", [Note(1.0, 2.0, 60.0)]), tol, True, **kw)
    for k in range(int(3.0 * 60)):
        t = k / 60
        sc.feed(t, curva(t))
    return sc.percent()


def test_pontuacao_tolera_vibrato_e_escorregao():
    """Voz real: vibrato de ±40 cents e entrada escorregando de 1 semitom abaixo.
    Quadro a quadro, o Avançado (±30) puniria; com a média e a folga no ataque, não."""
    import math
    vib = lambda t: 60 + 0.4 * math.sin(2 * math.pi * 5.5 * t)
    assert _feed_curva(vib, 30, attack_grace=0, window=0) < 70
    assert _feed_curva(vib, 30) > 95
    escorrega = lambda t: 60 - max(0.0, 1.0 - (t - 1.0) / 0.06)    # 60 ms subindo 1 semitom
    assert _feed_curva(escorrega, 30, attack_grace=0, window=0) < 97
    assert _feed_curva(escorrega, 30) == 100


def test_pontuacao_continua_punindo_quem_desafina():
    """A média não salva quem está fora: 60 cents acima o tempo todo, a nota errada ou
    silêncio continuam errados."""
    assert _feed_curva(lambda t: 60.6) == 0
    assert _feed_curva(lambda t: 62.0) == 0
    assert _feed_curva(lambda t: None) == 0
    # metade da nota certa e metade 1 semitom acima: ~metade dos pontos
    meio = _feed_curva(lambda t: 60.0 if t < 1.5 else 61.0)
    assert 35 < meio < 60, meio
