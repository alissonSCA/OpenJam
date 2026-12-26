"""Tablatura do Songsterr, gravação em outro tom ou cortada, juntar trilhas e marcar o timbre."""
import os
import sys

import numpy as np
import pygame
import pytest
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sincronia as TS  # noqa: E402

from openjam import sincronia as S  # noqa: E402
from openjam.importers import load_song  # noqa: E402
from openjam.sync_tool import Tool  # noqa: E402

BPM, BAR = 100, 2.4
OPEN = [64, 59, 55, 50, 45, 40]                       # E padrão, da 1ª à 6ª corda
STEP = [("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0), ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0)]


def _riff(seed, bars):
    """{compasso: [(corda, casa)] × 4}, sem repetir, para o encaixe ter o que comparar."""
    rng = np.random.default_rng(seed)
    return {b: [(int(rng.integers(1, 7)), int(rng.integers(0, 10))) for _ in range(4)] for b in bars}


def tab_xml(path, parts, nbars, marks=None):
    """parts: [(nome, programa MIDI, riff ou "bateria")] em semínimas."""
    def note(p, extra, chord=False):
        s, a = STEP[p % 12]
        return (f'<note>{"<chord/>" if chord else ""}<pitch><step>{s}</step><alter>{a}</alter><octave>{p // 12 - 1}</octave></pitch>'
                f'<duration>1</duration><type>quarter</type>{extra}</note>')
    head = body = ""
    for i, (name, prog, riff) in enumerate(parts):
        if riff == "bateria":                             # como no Songsterr: um instrumento por peça
            head += f'<score-part id="P{i}"><part-name>{name}</part-name>' + "".join(
                f'<score-instrument id="P{i}I{k}"><instrument-name>Percussion {k}</instrument-name></score-instrument>' for k in (36, 38)
            ) + "".join(f'<midi-instrument id="P{i}I{k}"><midi-channel>10</midi-channel><midi-unpitched>{k + 1}</midi-unpitched>'
                        '</midi-instrument>' for k in (36, 38)) + '</score-part>'
        else:
            head += (f'<score-part id="P{i}"><part-name>{name}</part-name><score-instrument id="P{i}-I"><instrument-name>x'
                     f'</instrument-name></score-instrument><midi-instrument id="P{i}-I"><midi-channel>{i + 1}</midi-channel>'
                     f'<midi-program>{prog}</midi-program></midi-instrument></score-part>')
        body += f'<part id="P{i}">'
        for b in range(nbars):
            body += f'<measure number="{b + 1}">'
            if b == 0:
                clef = "<sign>percussion</sign>" if riff == "bateria" else "<sign>TAB</sign><line>5</line>"
                body += (f'<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>'
                         f'<clef>{clef}</clef></attributes><direction><sound tempo="{BPM}"/></direction>')
            if marks and i == 0 and b in marks:
                body += f'<direction><direction-type><rehearsal>{marks[b]}</rehearsal></direction-type></direction>'
            if riff == "bateria":
                for k in range(4):
                    st, o = ("F", 4) if k % 2 == 0 else ("C", 5)
                    body += (f'<note><unpitched><display-step>{st}</display-step><display-octave>{o}</display-octave></unpitched>'
                             f'<duration>1</duration><instrument id="P{i}I{36 if k % 2 == 0 else 38}"/><type>quarter</type></note>')
            elif b in riff:
                for s, f in riff[b]:
                    body += note(OPEN[s - 1] + f, f'<notations><technical><string>{s}</string><fret>{f}</fret></technical></notations>')
            else:
                body += '<note><rest/><duration>4</duration></note>'
            body += '</measure>'
        body += '</part>'
    path.write_text('<?xml version="1.0"?><score-partwise version="3.1"><part-list>' + head + '</part-list>' + body +
                    '</score-partwise>', encoding="utf-8")
    return str(path)


NB = 48
CLEAN = _riff(1, range(0, 26))
DIRTY = _riff(2, range(24, NB))                      # tocam juntas nos compassos 25 e 26
PARTS = [("Clean Guitar", 28, CLEAN), ("Lead Guitar", 31, DIRTY), ("Drums", 1, "bateria")]


@pytest.fixture
def xml(tmp_path):
    return tab_xml(tmp_path / "musica.musicxml", PARTS, NB, {0: "Intro", 24: "Solo"})


def gravar(folder, song, semis=0.0, cut=None, intro=1.5):
    """Uma faixa por guitarra. `cut`: (compasso inicial, final) que a gravação não toca."""
    folder.mkdir()
    a, b = (cut[0] * BAR, cut[1] * BAR) if cut else (1e9, 1e9)
    n = int((song.duration + 4) * TS.SR)
    for v, name in zip(song.voices[:2], ("Guitarra limpa", "Guitarra suja")):
        buf = np.zeros(n, np.float32)
        for nt in v.notes:
            if a - 1e-3 <= nt.start < b - 1e-3:
                continue
            t = nt.start + intro - (b - a if nt.start >= b - 1e-3 else 0)
            TS._put(buf, TS.synth_pluck(nt.midi + semis, nt.end - nt.start, TS.SR, amp=.3), t)
        sf.write(str(folder / f"{name}.wav"), buf[:int(n - (b - a if cut else 0) * TS.SR)], TS.SR)
    return str(folder)


def projeto(*files, auto=True):
    P = S.Projeto()
    for f in files:
        P.add(f)
    if auto:
        P.sync_score()
    return P


# ------------------------------------------------------------------- leitura
def test_tablatura_do_musicxml(xml):
    song = load_song(xml)
    assert [v.name for v in song.voices] == ["Clean Guitar", "Lead Guitar", "Drums"]
    assert [v.instrument for v in song.voices] == ["guitarra", "guitarra", "bateria"]
    c, d, drums = song.voices
    assert [(n.string, n.fret) for n in c.notes[:4]] == CLEAN[0]
    assert {n.tone for n in c.notes} == {"limpo"} and {n.tone for n in d.notes} == {"distorcao"}
    assert len(drums.notes) == NB * 4
    assert [(round(t, 2), n) for t, n in song.sections] == [(0.0, "Intro"), (round(24 * BAR, 2), "Solo")]


def test_faixas_com_o_mesmo_nome_se_distinguem(tmp_path):
    from openjam.importers.stems import load_stems
    for n in ("Vocals", "Guitar 1", "Guitar 2", "Bass"):
        sf.write(str(tmp_path / f"Musica-{n}.wav"), np.zeros(8000, np.float32), 8000)
    assert sorted(s.name for s in load_stems(str(tmp_path), analyze=False, score=False).stems) == \
        ["Baixo", "Guitar 1", "Guitar 2", "Voz"]


# ------------------------------------------------------------------- encaixe
def test_gravacao_em_outro_tom_e_desafinada(tmp_path, xml):
    song = load_song(xml)
    P = projeto(gravar(tmp_path / "f", song, semis=1.6), xml)
    assert P.transpose == 2 and P.result.tuning == pytest.approx(-0.4, abs=0.06)
    for t in (0, 24 * BAR, 40 * BAR):
        assert float(P.timemap(t)) == pytest.approx(t + 1.5, abs=0.05)
    P.save()
    v = load_song(P.stems_path).voices[0]
    assert v.notes[0].midi == song.voices[0].notes[0].midi + 2                # soa no tom da gravação…
    assert v.notes[0].fret == song.voices[0].notes[0].fret                    # …com os mesmos dedos


def test_gravacao_que_pula_um_trecho(tmp_path, xml):
    song = load_song(xml)
    P = projeto(gravar(tmp_path / "f", song, cut=(28, 36)), xml)
    (a, b), = P.cuts()
    assert b - a == pytest.approx(8 * BAR, abs=0.1) and a == pytest.approx(28 * BAR, abs=BAR + 0.1)
    assert float(P.timemap(10 * BAR)) == pytest.approx(10 * BAR + 1.5, abs=0.05)
    assert float(P.timemap(42 * BAR)) == pytest.approx(34 * BAR + 1.5, abs=0.05)
    P.save()
    got = load_song(P.stems_path).voices[1]
    assert len(got.notes) == len(song.voices[1].notes) - 8 * 4                # as notas do trecho somem
    assert P.shift_cut(0, 1)
    assert P.cuts()[0][0] == pytest.approx(a + BAR, abs=0.1)
    assert float(P.timemap(42 * BAR)) == pytest.approx(34 * BAR + 1.5, abs=0.05)
    P.undo()
    assert P.cuts()[0][0] == pytest.approx(a, abs=1e-6)


# -------------------------------------------------------------------- juntar
def _juntado(tmp_path, xml, prefer=1):
    P = projeto(gravar(tmp_path / "f", load_song(xml)), xml, auto=False)
    P.link(0, 0), P.link(1, 1)
    P.manual_map()
    P.join([0, 1], prefer)
    return P


def test_juntar_limpa_e_distorcida(tmp_path, xml):
    P = _juntado(tmp_path, xml)
    v = P.shown(0)
    assert P.group_of(1) == [0, 1] and P.shown(1) is v
    assert len(v.notes) == 24 * 4 + 24 * 4                                    # no trecho comum vale a distorcida
    assert [t for _a, _b, t in v.tone_runs()] == ["limpo", "distorcao"]
    assert v.tone_runs()[1][0] == pytest.approx(24 * BAR, abs=0.05)
    assert P.stems_of(0, group=True) == [0, 1]
    P.save()
    song = load_song(P.stems_path)
    g = [x for x in song.voices if x.instrument == "guitarra"]
    assert len(g) == 1 and [t for _a, _b, t in g[0].tone_runs()] == ["limpo", "distorcao"]
    Q = projeto(P.stems_path, auto=False)                                        # reabrir e separar
    assert Q.group_of(0) == [0, 1] and Q.stems_of(1, group=True) == [0, 1]
    Q.separate(1)
    Q.save()
    assert len([x for x in load_song(Q.stems_path).voices if x.instrument == "guitarra"]) == 2


def test_juntar_todas_as_notas(tmp_path, xml):
    P = _juntado(tmp_path, xml, prefer=None)
    assert len(P.shown(0).notes) >= 48 * 4


def test_marcar_o_timbre_a_mao(tmp_path, xml):
    P = projeto(gravar(tmp_path / "f", load_song(xml)), xml, auto=False)
    P.manual_map()
    P.set_tone(0, "distorcao")
    assert P.tone_label(0) == "distorcao"
    P.save()
    assert {n.tone for n in load_song(P.stems_path).voices[0].notes} == {"distorcao"}
    assert projeto(P.stems_path, auto=False).tone_label(0) == "distorcao"


def test_uma_trilha_em_duas_faixas(tmp_path, xml):
    P = projeto(gravar(tmp_path / "f", load_song(xml)), xml, auto=False)
    P.manual_map()
    P.link(0, 0), P.link(0, 1, also=True)
    assert P.stems_of(0) == [0, 1]
    P.save()
    assert projeto(P.stems_path, auto=False).stems_of(0) == [0, 1]
    P.link(0, 0, also=True)
    assert P.stems_of(0) == [1]


# --------------------------------------------------------------------- letra
def test_tirar_linhas_espremidas(tmp_path, xml):
    lrc = tmp_path / "l.lrc"
    ts = [5, 10, 15, 20.0, 20.4, 20.8, 21.2, 25, 30]
    lrc.write_text("\n".join(f"[00:{t:05.2f}]linha {i} com cinco palavras" for i, t in enumerate(ts)), encoding="utf-8")
    P = projeto(gravar(tmp_path / "f", load_song(xml)), xml, str(lrc), auto=False)
    bad = P.crushed_lines()
    assert bad and set(bad) <= {3, 4, 5, 6} and {4, 5} <= set(bad)
    P.drop_lines(bad)
    assert len(P.lyrics_raw) == 9 - len(bad) and not P.crushed_lines()
    P.undo()
    assert len(P.lyrics_raw) == 9


# ---------------------------------------------------------------------- tela
def click(t, what):
    t.draw()
    r = next(r for r, w in reversed(t.hits.items) if w == what)
    at = (r.x + 6, r.y + 6)
    assert t.hits.at(at) == what
    t.mouse_down(at, 1)


def test_juntar_com_o_mouse(tmp_path, xml):
    from openjam.i18n import using
    pygame.init()
    pygame.display.set_mode((1280, 720))
    song = load_song(xml)
    t = Tool([gravar(tmp_path / "f", song, cut=(28, 36)), xml], headless=True, audio=False, size=(1280, 720), embedded=True)
    t.wait()
    click(t, ("trilha", 0))
    click(t, "juntar")
    click(t, ("junta", 1))
    assert t.joining == {"ids": [0, 1], "prefer": 1}                          # palpite: a distorcida
    for lang in ("en", "es", "pt"):
        with using(lang):
            t.draw()
            assert all(0 <= r.x and r.right <= 1280 and r.bottom <= 720 for r, _w in t.hits.items)
    click(t, "junta_ok")
    assert t.joining is None and [i for k, i in t.rows() if k == "trilha"] == [0, 2]
    click(t, ("ligar", 0))
    click(t, ("faixa_e", 0))
    click(t, ("ligar", 0))
    click(t, ("tambem", 1))
    assert t.P.stems_of(0) == [0, 1] and len(t.seen_stems()) == 2
    click(t, ("modo", "trechos"))
    t.fit_all()
    a = t.P.cuts()[0][0]
    click(t, ("corte", (0, 1)))
    assert t.P.cuts()[0][0] > a + 1
    click(t, "juntar")
    click(t, ("separar", 0))
    assert [i for k, i in t.rows() if k == "trilha"] == [0, 1, 2]
    click(t, ("timbre", 0))
    assert t.P.tone_label(0) == "distorcao"


def test_o_jogo_mostra_o_timbre(tmp_path, xml):
    from openjam.app import App, TONE_COLORS
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    P = _juntado(tmp_path, xml)
    P.save()
    song = load_song(P.stems_path)
    a = App(song, FileInput(np.zeros(44100, np.float32), 44100), engine=AudioEngine(44100, "null"), instrument="guitarra", voice=0)
    a.init_display(headless=True)
    for t, tone in ((5.0, "limpo"), (24 * BAR + 10, "distorcao")):
        a.update(t)
        a.draw(t)
        assert a.screen.get_at((a.roll.centerx, a.roll.top + 1))[:3] == TONE_COLORS[tone]
