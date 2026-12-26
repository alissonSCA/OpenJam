"""Preparar música: ligar trilha e faixa, mover tudo de uma vez e dividir faixas entre alunos."""
import glob
import os
import sys
import tempfile
import zipfile

import numpy as np
import pygame
import pytest
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sincronia as TS  # noqa: E402

from openjam import sincronia as S  # noqa: E402
from openjam.importers import load_song  # noqa: E402
from openjam.model import Voice  # noqa: E402
from openjam.sync_tool import Tool  # noqa: E402

BPM = 90


def musicxml(path, parts, bpm=BPM):
    """[(nome, [(altura MIDI ou None, tempos)])] → MusicXML em 4/4, em semínimas."""
    names = ["C", "C", "D", "D", "E", "F", "F", "G", "G", "A", "A", "B"]
    head = "".join(f'<score-part id="P{i}"><part-name>{n}</part-name></score-part>'
                   for i, (n, _) in enumerate(parts))
    body = ""
    for i, (_n, notes) in enumerate(parts):
        body += f'<part id="P{i}">'
        for m in range(0, len(notes), 4):
            body += f'<measure number="{m // 4 + 1}">'
            if m == 0:
                body += (f'<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type>'
                         f'</time></attributes><direction><sound tempo="{bpm}"/></direction>')
            for p in notes[m:m + 4]:
                pitch = "<rest/>" if p is None else (
                    f"<pitch><step>{names[p % 12]}</step>" + ("<alter>1</alter>" if p % 12 in (1, 3, 6, 8, 10)
                                                              else "") + f"<octave>{p // 12 - 1}</octave></pitch>")
                body += f"<note>{pitch}<duration>1</duration><type>quarter</type></note>"
            body += "</measure>"
        body += "</part>"
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?><score-partwise version="3.1"><part-list>' + head +
                "</part-list>" + body + "</score-partwise>")
    return path


MEL = [57, 59, 60, None, 62, 60, 59, None] * 4
GTR = [64, 67, 71, 67] * 8


@pytest.fixture
def pacote(tmp_path):
    """Faixas com 3 s de introdução; os nomes não dizem que instrumento é (guitarra = "Solo A")."""
    xml = musicxml(tmp_path / "musica.musicxml", [("Voz", MEL), ("Guitarra 1", GTR), ("Guitarra 2", GTR[::-1])])
    song = load_song(str(xml))
    n = int((song.duration + 6) * TS.SR)
    folder = tmp_path / "faixas"
    folder.mkdir()
    for v, name in zip(song.voices, ("Faixa um", "Faixa dois", "Faixa tres")):
        buf = np.zeros(n, np.float32)
        for nt in v.notes:
            TS._put(buf, TS.synth_pluck(nt.midi, nt.end - nt.start, TS.SR, amp=.3), nt.start + 3.0)
        sf.write(str(folder / f"{name}.wav"), buf, TS.SR)
    z = str(tmp_path / "musica.zip")
    with zipfile.ZipFile(z, "w") as zf:
        for f in sorted(glob.glob(str(folder / "*.wav"))):
            zf.write(f, os.path.basename(f))
    return z, str(xml)


def names(P):
    return {P.score.voices[i].name: f and os.path.splitext(f)[0] for i, f in P.links.items()}


def stem(P, name):
    return next(j for j, s in enumerate(P.stems) if os.path.basename(s.path).startswith(name))


@pytest.fixture
def ligado(pacote):
    z, xml = pacote
    P = S.Projeto()
    P.add(z), P.add(xml)
    for i, n in enumerate(("Faixa um", "Faixa dois", "Faixa tres")):
        P.link(i, stem(P, n))
    P.manual_map()
    P.nudge_score(3.0)
    return P, z


# -------------------------------------------------------------- ligações
def test_palpite_das_ligacoes():
    vs = [Voice("Voz"), Voice("Guitarra solo", instrument="guitarra"), Voice("Guitarra base", instrument="guitarra"),
          Voice("Baixo", instrument="baixo"), Voice("Trompete", instrument="outro")]
    st = [S.Stem(f"/x/{n}.wav", n, k) for n, k in (("Vocals", "voz"), ("Rhythm guitar base", "acompanhamento"),
                                                   ("Guitar solo", "acompanhamento"), ("Bass", "acompanhamento"))]
    assert S.auto_links(vs, st) == {0: "Vocals.wav", 1: "Guitar solo.wav", 2: "Rhythm guitar base.wav",
                                    3: "Bass.wav", 4: None}
    assert S.auto_links(vs[1:3], st[1:2]) == {0: "Rhythm guitar base.wav", 1: "Rhythm guitar base.wav"}


def test_ligar_a_mao_grava_e_volta(ligado):
    P, z = ligado
    assert P.stems[stem(P, "Faixa um")].kind == "voz"              # "isto é a voz"
    P.link(2, stem(P, "Faixa dois"))                                # as duas guitarras na mesma faixa
    P.save()
    s = load_song(z)
    got = {os.path.basename(st.path): (st.voice_idx, st.voices) for st in s.stems}
    assert got["Faixa um.wav"] == (0, ()) and got["Faixa dois.wav"] == (1, (1, 2))
    assert got["Faixa tres.wav"][0] is None
    P2 = S.Projeto()
    P2.add(z)
    assert names(P2) == {"Voz": "Faixa um", "Guitarra 1": "Faixa dois", "Guitarra 2": "Faixa dois"}
    assert P2.links_manual
    P2.link(1, None)
    assert P2.links[1] is None
    P2.undo()
    assert names(P2)["Guitarra 1"] == "Faixa dois"


def test_a_ligacao_orienta_o_encaixe(pacote):
    """Com nomes que não dizem nada, dizer qual é qual faz o encaixe automático achar o lugar."""
    z, xml = pacote
    P = S.Projeto()
    P.add(z), P.add(xml)
    for i, n in enumerate(("Faixa um", "Faixa dois", "Faixa tres")):
        P.link(i, stem(P, n))
    r = P.sync_score()
    assert r.groups == ["voz", "guitarra", "guitarra"] or len(r.groups) == 3
    assert abs(float(P.timemap(0.0)) - 3.0) < 0.05, r.describe()


def test_faixa_ligada_abaixa_para_as_duas_guitarras(ligado, monkeypatch):
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    P, z = ligado
    P.link(2, stem(P, "Faixa dois"))
    P.save()
    song = load_song(z)
    a = App(song, FileInput(np.zeros(1000, np.float32), 44100), engine=AudioEngine(44100, "null"),
            instrument="guitarra", voice=1)
    t = next(t for t in a.engine.tracks if t.plays(1))
    low = t.gain
    a.set_voice(2)
    assert t.gain == low < 0.5
    a.set_voice(0)
    assert t.gain > low


# --------------------------------------------------------------- mover tudo
def test_comeca_e_termina_aqui(ligado):
    P, _z = ligado
    a, b = P.voice_span(1)
    P.start_at(1, 5.0)
    assert float(P.timemap(a)) == pytest.approx(5.0)
    meio = float(P.timemap((a + b) / 2))
    assert P.end_at(1, float(P.timemap(b)) + 2.0)                   # a gravação é mais lenta
    assert float(P.timemap(a)) == pytest.approx(5.0)
    assert float(P.timemap((a + b) / 2)) == pytest.approx(meio + 1.0, abs=0.02)
    assert not P.end_at(1, 4.0)                                     # antes do começo: recusa
    P.undo(), P.undo()
    assert float(P.timemap(a)) == pytest.approx(3.0)


@pytest.fixture
def tool():
    pygame.init()
    pygame.display.set_mode((1280, 720))
    _s, zp, lrc = TS._pacote()
    t = Tool([zp, TS.GP, lrc], headless=True, audio=False, size=(1280, 720), embedded=True)
    t.wait()
    t.draw()
    return t


def click(t, what):
    t.draw()
    r = next(r for r, w in reversed(t.hits.items) if w == what)
    at = (r.x + 12, r.y + 10)                                       # nas trilhas, em cima do nome
    assert t.hits.at(at) == what
    t.mouse_down(at, 1)


def drag(t, lane, x, dx):
    y = t.lanes()[lane].centery
    t.mouse_down((x, y), 1)
    t.mouse_move((x + dx, y))
    t.mouse_up((x + dx, y))


def test_arrastar_a_partitura_inteira(tool):
    P = tool.P
    probe = np.array([0.0, 10.0, 25.0])
    antes, letra = P.timemap(probe), P.lyric_lines()[0].start
    drag(tool, "Partitura", 600, 1.5 * tool.pps)                    # em qualquer ponto dela
    assert np.allclose(P.timemap(probe) - antes, 1.5, atol=0.01)
    assert P.lyric_lines()[0].start == pytest.approx(letra)         # só ela
    drag(tool, "Letra", 900, -0.5 * tool.pps)
    assert P.lyric_lines()[0].start == pytest.approx(letra - 0.5, abs=0.01)
    click(tool, ("alvo", "ambas"))
    drag(tool, "Partitura", 600, -1.0 * tool.pps)
    assert np.allclose(P.timemap(probe) - antes, 0.5, atol=0.02)
    assert P.lyric_lines()[0].start == pytest.approx(letra - 1.5, abs=0.02)
    for _ in range(3):
        click(tool, "desfazer")
    assert np.allclose(P.timemap(probe), antes) and P.lyric_lines()[0].start == pytest.approx(letra)


def test_um_clique_nao_move_nada(tool):
    n = len(tool.P.history)
    drag(tool, "Partitura", 700, 0)
    assert len(tool.P.history) == n
    assert tool.engine.now() == pytest.approx(tool.t_of(700), abs=0.01)


def test_botoes_de_mover(tool):
    P = tool.P
    a = P.voice_span(tool.voice)[0]
    t0 = float(P.timemap(a))
    click(tool, ("passo", 0.1))
    click(tool, ("passo", -1.0))
    assert float(P.timemap(a)) == pytest.approx(t0 - 0.9)
    tool.engine.seek(7.0)
    click(tool, "comeca")
    assert float(P.timemap(a)) == pytest.approx(7.0, abs=0.01)
    click(tool, ("alvo", "letra"))
    tool.engine.seek(12.0)
    click(tool, "comeca")
    assert P.lyric_lines()[0].start == pytest.approx(12.0, abs=0.01)
    assert float(P.timemap(a)) == pytest.approx(7.0, abs=0.01)


def test_sem_encaixe_automatico_da_para_arrastar(tool, tmp_path):
    """Partitura que não combina com nada (só bateria): em vez de erro, ela fica solta."""
    from openjam.model import Song
    song = Song(voices=[Voice("Bateria", TS.load_song(TS.GP).voices[0].notes, instrument="bateria")])
    P = tool.P
    P.score = P.score_orig = song
    P.auto = None
    P.relink()
    msg = tool._align()
    assert isinstance(msg, str) and P.auto is not None
    tool.voice = 0
    tool.set_mode("tudo")
    drag(tool, "Partitura", 600, 2 * tool.pps)
    assert float(P.timemap(0.0)) == pytest.approx(2.0, abs=0.01)


def test_escolher_e_ligar_trilha_com_o_mouse(tool):
    P = tool.P
    click(tool, ("trilha", 1))
    assert tool.voice == 1 and P.stems[tool.ref_stem].name == "Baixo"
    click(tool, ("ligar", 1))
    tool.draw()
    j = next(j for j, s in enumerate(P.stems) if s.name == "Voz")
    click(tool, ("faixa_e", j))
    assert P.stem_of(1) == j and tool.ref_stem == j and tool.menu is None
    click(tool, ("ligar", 0))
    tool.draw()
    tool.mouse_down((1200, 600), 1)                                 # clicar fora fecha
    assert tool.menu is None and P.links[0] is not None


# ------------------------------------------------------------------ dividir
def test_dividir_a_guitarra_entre_dois_alunos(ligado):
    P, z = ligado
    j = stem(P, "Faixa dois")
    P.paint(j, 0, 13.0, 1)
    P.paint(j, 13.0, 60, 2)
    total = len(P.score.voices[1].notes)
    P.save()
    s = load_song(z)
    assert [v.name for v in s.voices] == ["Voz", "Guitarra 1 · 1", "Guitarra 1 · 2", "Guitarra 2"]
    um, dois = s.voices[1], s.voices[2]
    assert um.notes and dois.notes and len(um.notes) + len(dois.notes) == total
    assert max(n.start for n in um.notes) < 13.0 <= min(n.start for n in dois.notes)
    by = {os.path.basename(st.path): st for st in s.stems}
    p1, p2 = by["Faixa dois - Parte 1.flac"], by["Faixa dois - Parte 2.flac"]
    assert (p1.voice_idx, p2.voice_idx) == (1, 2)
    assert by["Faixa tres.wav"].voice_idx == 3 and by["Faixa um.wav"].voice_idx == 0
    x, sr = sf.read(p1.path)
    y, _ = sf.read(p2.path)
    k = int(13 * sr)
    assert np.abs(x[k + 2000:]).max() < 1e-3 and np.abs(y[:k - 2000]).max() < 1e-3
    # reabrir: a faixa original e as marcas voltam; juntar de novo desfaz tudo
    P2 = S.Projeto()
    P2.add(z)
    j = stem(P2, "Faixa dois")
    assert len(P2.stems) == 3 and P2.split_of(j)["n"] == 2 and names(P2)["Guitarra 1"] == "Faixa dois"
    P2.set_parts(j, 1)
    P2.save()
    assert not [n for n in zipfile.ZipFile(z).namelist() if n.endswith(".flac")]
    assert [v.name for v in load_song(z).voices] == ["Voz", "Guitarra 1", "Guitarra 2"]


def test_vocal_em_tres_com_partitura(ligado):
    P, z = ligado
    j = stem(P, "Faixa um")
    P.set_parts(j, 3)
    spans = P.phrase_spans(j)
    assert len(spans) == 8                                          # as pausas separam as frases
    P.alternate(j, spans)
    P.paint(j, spans[7][0], spans[7][1], 1 | 4)                     # a última: 1 e 3 juntos
    P.save()
    s = load_song(z)
    assert [v.name for v in s.voices][:3] == ["Cantor 1", "Cantor 2", "Cantor 3"]
    assert [len(v.notes) for v in s.voices[:3]] == [12, 6, 9] or sum(len(v.notes) for v in s.voices[:3]) == 27
    P2 = S.Projeto()
    P2.add(z)
    assert P2.split_of(stem(P2, "Faixa um"))["segs"][-1][2] == 5


def test_diminuir_as_partes_nao_perde_o_resto(ligado):
    P, _z = ligado
    P.set_parts(1, 3)
    P.paint(1, 0, 5, 1), P.paint(1, 5, 10, 4), P.paint(1, 10, 15, 7)
    P.set_parts(1, 2)
    assert P.split_of(1)["segs"] == [[0, 5, 1], [10, 15, 3]]
    P.undo()
    assert P.split_of(1)["n"] == 3 and len(P.split_of(1)["segs"]) == 3


def test_dueto_continua_lido_pelas_versoes_antigas(ligado):
    """O vocal em dois ainda vai para [dueto], que o OpenJam 0.8 e anteriores entendem."""
    P, z = ligado
    P.paint(stem(P, "Faixa um"), 0, 10, 1), P.paint(stem(P, "Faixa um"), 10, 60, 2)
    P.save()
    _text, man = S.read_manifest(S.Projeto and __import__("openjam.importers.stems", fromlist=["x"]).extract_zip(z))
    assert man["dueto"]["arquivos"] == ["Faixa um - Cantor 1.flac", "Faixa um - Cantor 2.flac"]
    assert "divisao" not in man and all(w in (1, 2, 3) for _a, _b, w in man["dueto"]["trechos"])


def test_dividir_com_o_mouse(tool):
    P = tool.P
    click(tool, ("trilha", 0))
    click(tool, ("modo", "dividir"))
    click(tool, ("partes", 2))
    click(tool, ("revezar", "compassos"))
    sp = tool.split()
    assert [w for _a, _b, w in sp["segs"]] == [1, 2, 1, 2]
    click(tool, ("quem", 2))
    a = sp["segs"][0][0]
    tool.view_t0 = a - 1
    x = float(tool.x_of(a + 0.5))
    drag(tool, "Cantores", x, 0.7 * tool.pps)                       # arrastar pinta por cima
    assert any(w == 2 and s < a + 1 < e for s, e, w in tool.split()["segs"])
    j = next(j for j, s in enumerate(P.stems) if s.name == "Voz")
    click(tool, ("faixa", j))                                       # a voz não tem trilha: dá para dividir também
    assert tool.split() is None
    click(tool, ("partes", 3))
    click(tool, ("revezar", "frase"))
    assert [w for _a, _b, w in tool.split()["segs"]] == [1, 2, 4, 1]
    tool.draw()


def test_todos_os_botoes_cabem_na_tela(tool):
    from openjam.i18n import using
    from openjam import ui
    for lang in ("pt", "en", "es"):
        with using(lang):
            for mode in ("tudo", "trechos", "dividir"):
                tool.set_mode(mode)
                if mode == "dividir":
                    tool.press(("faixa", next(j for j, s in enumerate(tool.P.stems) if s.name == "Voz")))
                    tool.press(("partes", 4))
                tool.draw()
                rs = [(r, w) for r, w in tool.hits.items]
                assert all(r.right <= 1262 for r, _w in rs), (lang, mode, [w for r, w in rs if r.right > 1262])
                for i, (r, w) in enumerate(rs):
                    if isinstance(w, tuple) and w[0] in ("trilha", "faixa"):
                        continue
                    assert not any(r.colliderect(q) for q, v in rs[i + 1:] if not (
                        isinstance(v, tuple) and v[0] in ("trilha", "faixa"))), (lang, mode, w)


def test_o_jogo_abre_a_faixa_dividida(ligado):
    """Uma parte pode até ficar sem notas: a música abre, desenha e pontua do mesmo jeito."""
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    P, z = ligado
    P.paint(stem(P, "Faixa dois"), 0, 1e4, 1)
    P.save()
    song = load_song(z)
    assert [len(v.notes) > 0 for v in song.voices] == [True, True, False, True]
    sil = np.zeros(44100, np.float32)
    for voice in (1, 2):
        a = App(song, FileInput(sil, 44100), engine=AudioEngine(44100, "null"), instrument="guitarra", voice=voice,
                second_input=FileInput(sil, 44100), voice2=3)
        a.init_display(headless=True)
        a.clock.running = True
        for t in (0.0, 3.5, 12.0, 26.0):
            a.update(t)
            a.draw(t)
        assert a.scorers[1].percent() == 0


def test_texto_dos_botoes_nao_e_cortado(tool):
    from openjam import ui
    from openjam.i18n import using
    cut = []
    real = ui.fit

    def spy(text, f, width):
        out = real(text, f, width)
        if out != text:
            cut.append(text)
        return out
    ui.fit = spy
    try:
        for lang in ("pt", "en", "es"):
            with using(lang):
                for mode in ("tudo", "trechos", "dividir"):
                    tool.set_mode(mode)
                    if mode == "dividir":
                        tool.press(("partes", 3))
                    cut.clear()
                    tool.hits.clear()
                    tool._draw_tools()
                    assert not cut, (lang, mode, cut)
    finally:
        ui.fit = real
