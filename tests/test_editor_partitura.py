"""Editar partitura: ler e gravar sem perder nada, afinação, pacote de faixas e a tela."""
import os
import wave
import zipfile

import numpy as np
import pygame
import pytest

from openjam import partitura as P
from openjam.engine import AudioEngine
from openjam.importers import load_song
from openjam.score_editor import X0, ScoreEditor, tuning_name

EX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exemplos")
N = P.ENote
Q = P.TPQ


def _band() -> P.Score:
    """Andamento e compasso que mudam, tercinas, acordes, ligados, bend, timbres, letra e bateria."""
    sc = P.Score("Banda & cia", "Alguém", [(0, 103.0), (3 * Q, 89.5), (9 * Q, 120.0)],
                 [(0, 4 * Q, 4, 4), (4 * Q, 6 * Q, 2, 4), (6 * Q, 10 * Q, 4, 4), (10 * Q, 14 * Q, 4, 4)], [(4 * Q, "Refrão")])
    sc.tracks = [
        P.Track("voz", "Voz", [N(0, Q, 60, "can-"), N(Q, Q, 62, "tar"), N(3 * Q, 2 * Q, 64, "já")], src=0),
        P.Track("guitarra", "Guitarra", [
            N(0, Q, 52, string=4, fret=2, tone="limpo"), N(0, Q, 47, string=5, fret=2, tone="limpo"),
            N(Q, Q // 3, 57, string=3, fret=2, tone="distorcao"), N(Q + Q // 3, Q // 3, 59, string=3, fret=4, legato=True,
                                                                    tone="distorcao"),
            N(Q + 2 * Q // 3, Q // 3, 57, string=3, fret=2, legato=True, tone="distorcao"),
            N(3 * Q, 4 * Q, 64, string=1, fret=0, bend=1.0, tone="distorcao"),
            N(3 * Q + Q // 2, Q, 50, string=4, fret=0, tone="distorcao")], P.GTR_STD, src=1),
        P.Track("baixo", "Baixo", [N(0, 2 * Q, 25, string=4, fret=0), N(2 * Q, Q, 32, string=3, fret=0),
                                   N(4 * Q, Q, 26, string=4, fret=1), N(5 * Q, Q, 30, string=4, fret=5)],
                (25, 32, 37, 42), src=2),
        P.Track("teclado", "Piano", [N(0, 5 * Q, 60, hand="D"), N(0, 5 * Q, 64, hand="D"), N(0, Q, 43, hand="E")], src=3),
        P.Track("bateria", "Bateria", [N(0, Q // 4, 36), N(0, Q // 4, 42), N(Q, Q // 4, 38), N(5 * Q, Q // 4, 48)], src=4)]
    for tr in sc.tracks:
        tr.sort()
    return sc


def _notes(song):
    return [(v.name, v.instrument, v.tuning, sorted((round(n.start, 3), round(n.end, 3), n.midi, n.lyric, n.string or 0,
                                                     n.fret or 0, n.legato, n.bend, n.tone, n.hand or "") for n in v.notes))
            for v in song.voices]


def test_grava_e_le_igual(tmp_path):
    sc = _band()
    a = P.save_score(sc, str(tmp_path / "a.musicxml"))
    song = load_song(a)
    assert [v.instrument for v in song.voices] == ["voz", "guitarra", "baixo", "teclado", "bateria"]
    assert song.voices[2].tuning == (25, 32, 37, 42) and song.title == "Banda & cia"
    assert [n.lyric for n in song.voices[0].notes] == ["can-", "tar", "já"]
    assert [n.legato for n in song.voices[1].notes].count(True) == 2
    assert song.sections == [(pytest.approx(sc.seconds(4 * Q)), "Refrão")]
    v = song.voices[1].notes[-1]
    assert song.voices[3].notes[0].end == pytest.approx(sc.seconds(5 * Q))       # atravessa o compasso: uma nota só
    assert v.start == pytest.approx(sc.seconds(3 * Q + Q // 2))
    b = P.save_score(P.open_score(a), str(tmp_path / "b.musicxml"))              # e de novo
    assert _notes(load_song(b)) == _notes(song)


@pytest.mark.parametrize("name", ["coral_teste.musicxml", "ode_alegria.mid"])
def test_abre_os_formatos_do_openjam(name, tmp_path):
    src = os.path.join(EX, name)
    sc = P.open_score(src)
    out = P.save_score(sc, str(tmp_path / "x.musicxml"))
    assert _notes(load_song(out)) == _notes(load_song(src))


def test_duracao_estranha_nao_se_perde(tmp_path):
    sc = P.new_score("teclado", "x")
    sc.tracks[0].notes = [N(7, 1111, 60), N(2000, 333, 62)]
    v = load_song(P.save_score(sc, str(tmp_path / "x.musicxml"))).voices[0]
    assert [round(sc.ticks(n.end - n.start)) for n in v.notes] == [1111, 333]


# ------------------------------------------------------------------ afinação
def test_afinacao_mantendo_o_som():
    tr = _band().tracks[2]
    before = [n.p for n in tr.notes]
    assert P.out_of_reach(tr, P.BASS_STD) == 2
    assert P.retune(tr, P.BASS_STD) == 2                          # Dó# e Ré graves sobem uma oitava
    assert [n.p for n in tr.notes] == [before[0] + 12, before[1], before[2] + 12, before[3]]
    assert all(P.open_midi(tr.tuning, n.string) + n.fret == n.p for n in tr.notes)
    tr = _band().tracks[2]
    assert P.retune(tr, P.BASS5_STD) == 0 and [n.p for n in tr.notes] == before
    assert tr.notes[0].string == 5 and tr.notes[0].fret == 2


def test_afinacao_mantendo_as_casas():
    tr = _band().tracks[1]
    frets, ps = [(n.string, n.fret) for n in tr.notes], [n.p for n in tr.notes]
    P.retune(tr, [m - 1 for m in P.GTR_STD], "casas")
    assert [(n.string, n.fret) for n in tr.notes] == frets and [n.p for n in tr.notes] == [p - 1 for p in ps]


def test_acorde_nao_repete_corda():
    tr = P.Track("teclado", "x", [N(0, Q, p) for p in (48, 52, 55, 60, 64)])
    P.change_kind(tr, "guitarra")
    assert len({n.string for n in tr.notes}) == 5
    assert sorted(n.p for n in tr.notes) == [48, 52, 55, 60, 64]


def test_guitarra_vira_teclado_e_grava(tmp_path):
    sc = _band()
    P.change_kind(sc.tracks[1], "teclado")
    song = load_song(P.save_score(sc, str(tmp_path / "x.musicxml")))
    assert song.voices[1].instrument == "teclado" and len(song.voices[1].notes) == 7


# -------------------------------------------------------------------- pacote
def _package(tmp_path, zipped=True) -> str:
    d = tmp_path / "pac"
    d.mkdir()
    P.save_score(_band(), str(d / "minha.musicxml"))
    for name in ("voz", "baixo", "teclado"):
        with wave.open(str(d / f"{name}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
            w.writeframes(np.random.default_rng(1).integers(-99, 99, 8000 * 12, np.int16).tobytes())
    (d / "openjam.toml").write_text(
        'partitura = "minha.musicxml"\n\n[[faixa]]\narquivo = "voz.wav"\ntipo = "voz"\nparte = 1\npartes = [1]\n\n'
        '[[faixa]]\narquivo = "baixo.wav"\nparte = 3\npartes = [3]\n\n[[faixa]]\narquivo = "teclado.wav"\nparte = 4\n'
        'partes = [4]\n\n[sincronia]\npontos = [[0.0, 1.0], [8.0, 9.4]]\n\n[[nota]]\ntrilha = 1\n'
        f'tempo = {_band().seconds(Q):.4f}\naltura = 62\napagar = true\n', encoding="utf-8")
    if not zipped:
        return str(d)
    z = str(tmp_path / "m.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for n in os.listdir(d):
            f.write(d / n, n)
    return z


@pytest.mark.parametrize("zipped", [True, False])
def test_pacote_guarda_faixas_sincronia_e_original(tmp_path, monkeypatch, zipped):
    monkeypatch.setenv("OPENJAM_CACHE", str(tmp_path / "cache"))
    path = _package(tmp_path, zipped)
    before = load_song(path)
    sc = P.open_score(path)
    assert sc.package and len(sc.tracks[0].notes) == 2              # a correção de Preparar música já entrou
    P.retune(sc.tracks[2], P.BASS5_STD)
    del sc.tracks[1]                                                # as trilhas seguintes mudam de número
    P.save_score(sc)
    song = load_song(path)
    assert [v.instrument for v in song.voices] == ["voz", "baixo", "teclado", "bateria"]
    assert song.voices[1].tuning == P.BASS5_STD
    assert [n.start for n in song.voices[1].notes] == pytest.approx([n.start for n in before.voices[2].notes], abs=1e-3)
    assert [st.voice_idx for st in song.stems] == [0, 1, 2]
    P.save_score(sc)                                                # gravar de novo não troca a original
    if zipped:
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            names = z.namelist()
            assert len(names) == len(set(names)) and "partitura-original.musicxml" in names and "minha.musicxml" not in names
            assert b"<part-name>Guitarra" in z.read("partitura-original.musicxml")


def test_pacote_sem_partitura_avisa(tmp_path):
    z = str(tmp_path / "m.zip")
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("voz.wav", b"x")
    with pytest.raises(P.NoScore):
        P.open_score(z)


# ---------------------------------------------------------------------- tela
@pytest.fixture
def ed(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    pygame.init()
    e = ScoreEditor(AudioEngine(44100, "null"))
    e.window = pygame.Surface((1280, 720))
    e.draw(e.window)
    return e


def _click(e, pos, button=1, up=True):
    e.hits.clear()
    e.draw(e.window)
    e.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=button, pos=pos))
    if up:
        e.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=button, pos=pos))


def _press(e, what):
    e.hits.clear()
    e.draw(e.window)
    r = next(r for r, w in reversed(e.hits.items) if w == what)
    return e.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))


def _key(e, k, mod=0):
    return e.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode=""))


def _at(e, beat, row):
    return int(e.x(beat * Q)) + 4, int(142 + (row + .5) * e.row_h())


def test_escrever_na_guitarra(ed):
    _press(ed, ("zero", "guitarra"))
    _click(ed, _at(ed, 0, 5))                       # 6ª corda, no 1º tempo
    n = ed.track.notes[0]
    assert (n.t, n.d, n.string, n.fret, n.p) == (0, Q, 6, 0, 40)
    _press(ed, ("casa", 3))
    assert (n.fret, n.p) == (3, 43)
    _key(ed, pygame.K_1); _key(ed, pygame.K_2)      # digitar 1 e 2 = casa 12
    assert n.fret == 12
    _press(ed, ("passo", 0.5))
    assert n.d == Q // 2
    _key(ed, pygame.K_d, pygame.KMOD_CTRL)          # repete no compasso seguinte
    assert [m.t for m in ed.track.notes] == [0, 4 * Q]
    for _ in range(9):
        _key(ed, pygame.K_z, pygame.KMOD_CTRL)
    assert not ed.track.notes
    _key(ed, pygame.K_y, pygame.KMOD_CTRL)
    assert len(ed.track.notes) == 1


def test_arrastar_esticar_e_apagar(ed):
    _press(ed, ("zero", "teclado"))
    _click(ed, _at(ed, 1, 10))
    n = ed.track.notes[0]
    p = n.p
    x, y = int(ed.x(n.t)) + 20, int(ed.y_of(n))
    _click(ed, (x, y), up=False)
    ed.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(x + 90, y - round(2 * ed.row_h())), rel=(0, 0), buttons=(1, 0, 0)))
    ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(x + 90, y)))
    assert (n.t, n.p) == (2 * Q, p + 2)
    end = (int(ed.x(n.end)) - 3, int(ed.y_of(n)))
    _click(ed, end, up=False)
    ed.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(end[0] + 92, end[1]), rel=(0, 0), buttons=(1, 0, 0)))
    ed.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=end))
    assert n.d == 2 * Q
    _click(ed, (int(ed.x(n.t)) + 20, int(ed.y_of(n))), button=3)
    assert not ed.track.notes


def test_letra_e_gravar_musica_nova(ed, tmp_path):
    _press(ed, ("zero", "voz"))
    for b in (0, 1):
        _click(ed, _at(ed, b, 12))
    ed.sel = {ed.track.notes[0]}
    _press(ed, "silaba")
    for ch in "can-tar":
        ed.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    assert [n.lyric for n in ed.track.notes] == ["can-", "tar"]
    _key(ed, pygame.K_RETURN)
    _key(ed, pygame.K_s, pygame.KMOD_CTRL)
    assert ed.modal["id"] == "musica"               # pede o nome antes
    ed.modal["titulo"].value = "Minha: canção"
    _press(ed, "aplicar")
    ed.wait()
    assert not ed.dirty and os.path.exists(ed.score.path), ed.message
    assert [n.lyric for n in load_song(ed.score.path).voices[0].notes] == ["can-", "tar"]


def test_afinacao_pela_tela(ed, tmp_path):
    path = P.save_score(_band(), str(tmp_path / "b.musicxml"))
    ed.open(path); ed.wait()
    ed.pick_track(2)
    _press(ed, ("janela", "afinacao"))
    _press(ed, ("pronta", 0))
    ed.draw(ed.window)
    _press(ed, "aplicar")
    assert ed.track.tuning == P.BASS_STD and tuning_name(ed.track.tuning) == "Padrão" and "2 " in ed.message[0]
    _press(ed, ("janela", "afinacao"))
    _press(ed, ("cordas", 5))
    _press(ed, ("corda", (0, 1)))
    assert ed.modal["tuning"][0] == 24
    _key(ed, pygame.K_ESCAPE)
    assert ed.modal is None and len(ed.track.tuning) == 4


def test_sair_pergunta_e_grava(ed, tmp_path):
    path = P.save_score(_band(), str(tmp_path / "b.musicxml"))
    ed.open(path); ed.wait()
    assert ed.leave_to("voltar") == "voltar"        # nada mudou: sai direto
    ed.pick_track(4)
    _click(ed, _at(ed, 2, 0))
    assert _key(ed, pygame.K_ESCAPE) is None and _key(ed, pygame.K_ESCAPE) is None and ed.modal["id"] == "sair"
    _press(ed, "gravar")
    ed.wait()
    assert ed.handle_event(pygame.event.Event(pygame.USEREVENT)) == "voltar"
    assert len(load_song(path).voices[4].notes) == 5


def test_todas_as_janelas_desenham_e_o_som_toca(ed, tmp_path):
    ed.open(P.save_score(_band(), str(tmp_path / "b.musicxml"))); ed.wait()
    for i, tr in enumerate(ed.score.tracks):
        ed.pick_track(i)
        ed.sel = set(tr.notes[:1])
        ed.draw(ed.window)
        ed.click = ed.solo = bool(i % 2)
        ed.play()
        assert ed.engine.running and max(np.abs(t.data).max() for t in ed.engine.tracks) > 500
        ed.draw(ed.window)
        ed.tick()
        for m in ("musica", "nova", "apagar") + ((() if tr.kind == "bateria" else ("instrumento", "tom"))) + (
                ("afinacao",) if tr.tuning else ()):
            ed.open_modal(m)
            ed.draw(ed.window)
            ed.modal = None
    assert X0 > 0
