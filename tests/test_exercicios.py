"""Modo Estudar: exercícios de canto e guitarra, acompanhamento sintetizado e o menu.

Rode: python -m pytest tests/test_exercicios.py
"""
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pygame

from openjam.backing import click_track, parse_chord, render_backing, transpose_chord
from openjam.exercises import (LEVEL_ORDER, all_exercises, exercises_for, find, fret_midi,
                               shape_notes)

SR = 44100
# classes de altura esperadas em cada forma de guitarra (0 = Dó)
SCALES = {
    "g-penta-mi": {4, 7, 9, 11, 2},
    "g-penta-la": {9, 0, 2, 4, 7},
    "g-penta-la-dupla": {9, 0, 2, 4, 7},
    "g-penta-la-3": {9, 0, 2, 4, 7},
    "g-penta-la-4": {9, 0, 2, 4, 7},
    "g-blues-la": {9, 0, 2, 3, 4, 7},
    "g-maior-sol": {7, 9, 11, 0, 2, 4, 6},
    "g-maior-sol-3npc": {7, 9, 11, 0, 2, 4, 6},
    "g-menor-la": {9, 11, 0, 2, 4, 5, 7},
    "g-dorico-mi": {4, 6, 7, 9, 11, 1, 2},
    "g-harmonica-la": {9, 11, 0, 2, 4, 5, 8},
}


def test_catalogo_tem_todos_os_niveis_nos_dois_instrumentos():
    exs = all_exercises()
    assert len({e.id for e in exs}) == len(exs)              # ids únicos
    for inst in ("voz", "guitarra"):
        levels = {e.level for e in exercises_for(inst)}
        assert levels == set(LEVEL_ORDER), (inst, levels)
    # ordem: Iniciante → Intermediário → Avançado
    order = [LEVEL_ORDER.index(e.level) for e in exercises_for("guitarra")]
    assert order == sorted(order)
    assert all(e.level == "avancado" for e in exercises_for("voz", "avancado"))


def test_formas_da_guitarra_estao_na_escala_e_em_ordem():
    for ex_id, pcs in SCALES.items():
        ex = find(ex_id)
        seq = shape_notes(ex.shape)
        assert {m % 12 for m, _s, _f in seq} == pcs, ex_id
        ms = [m for m, _s, _f in seq]
        assert ms == sorted(ms) and len(set(ms)) == len(ms), ex_id   # sobe sem repetir
        # as notas da Song respeitam a corda/casa da forma
        song = ex.build()
        for n in song.voices[0].notes:
            assert n.string is not None and n.midi == fret_midi(n.string, n.fret), ex_id
            assert int(n.midi) % 12 in pcs, ex_id


def test_tonica_e_dourada_na_guitarra():
    song = find("g-penta-la").build()
    for n in song.voices[0].notes:
        assert n.golden == (int(n.midi) % 12 == 9)


def test_exercicios_viram_musicas_com_acompanhamento_e_compassos_inteiros():
    for ex in all_exercises():
        song = ex.build()
        v = song.voices[0]
        assert v.instrument == ex.instrument and v.notes
        spb = 60.0 / ex.bpm
        start = song.chords[0][0]
        # toda nota começa numa subdivisão do tempo (colcheia, semicolcheia ou tercina)
        for n in v.notes:
            pos = (n.start - start) / spb
            assert min(abs(pos * 4 - round(pos * 4)), abs(pos * 3 - round(pos * 3))) < 1e-6, ex.id
        # um acorde por compasso, cobrindo todas as notas
        bars = len(song.chords)
        assert song.chords[-1][0] < v.notes[-1].end <= start + bars * 4 * spb + 1e-6, ex.id
        names = {n for n, _x, _k in song.audio_tracks}
        assert names == {"Acompanhamento", "Metrônomo"}
        acc = song.audio_tracks[0][1]
        assert len(acc) / SR >= song.duration and 0.5 < np.abs(acc).max() <= 0.9
        assert song.beats[0][0] < start                     # contagem antes das notas


def test_exercicios_repetem_a_escala_por_cerca_de_minuto_e_meio():
    for ex in exercises_for("guitarra"):
        song = ex.build()
        assert 80 < song.duration < 115, (ex.id, song.duration)
        ns = song.voices[0].notes
        # ciclos emendados: a nota inicial volta várias vezes, sem repetir na emenda
        first = ns[0].midi
        assert sum(n.midi == first for n in ns) >= 3, ex.id
        if ex.id not in ("g-penta-la-dupla", "g-penta-la-3", "g-penta-la-4"):
            assert all(a.midi != b.midi for a, b in zip(ns, ns[1:])), ex.id
    for ex in exercises_for("voz"):
        assert ex.build().duration > 55, ex.id
    assert find("g-penta-la").build(seconds=30).duration < 40     # duração configurável


def test_guia_fica_baixa_nos_exercicios():
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    song = find("g-penta-la").build()
    app = App(song, FileInput(np.zeros(SR, np.float32), SR), engine=AudioEngine(SR, "null"),
              instrument="guitarra")
    guia = [t for t in app.engine.tracks if t.kind == "guia"]
    assert guia and guia[0].gain < 0.3
    acc = app.engine.get("Acompanhamento")
    assert guia[0].gain < acc.gain


def test_blues_fecha_os_12_compassos():
    song = find("g-blues-la").build()
    cs = [c for _t, c in song.chords]
    assert len(cs) % 12 == 0 and cs[4] == "D7" and cs[8] == "E7" and cs[-1] == "A7"
    assert cs[12:24] == cs[:11] + ["E7"]                     # a forma se repete inteira


def test_vocalises_sobem_meio_tom_com_o_acorde():
    song = find("v-cinco-notas").build()
    cs = [c for _t, c in song.chords]
    assert cs[0] == "C" and "C#" in cs and "F" in cs and cs[-1] == "C"
    firsts = [n.midi for n in song.voices[0].notes[::9]]
    assert firsts == [60, 61, 62, 63, 64, 65, 64, 63, 62, 61, 60]   # sobe e desce


def test_acordes_e_backing():
    assert parse_chord("Am") == (9, "m") and parse_chord("F#m7") == (6, "m7")
    assert parse_chord("Bb") == (10, "") and transpose_chord("A7", 3) == "C7"
    x = render_backing(["Am", "G"], 120, start=2.5, style="funk", sr=SR)
    assert len(x) == int((2.5 + 2 * 2.0 + 2.5) * SR)
    assert np.abs(x[: int(0.4 * SR)]).max() < 1e-6          # silêncio antes da contagem
    c = click_track(120, 2.5, 2, SR)
    on = np.flatnonzero(np.abs(c) > 0.05)
    hits = 1 + np.count_nonzero(np.diff(on) > 0.1 * SR)    # cliques separados por > 100 ms
    assert hits == 12                                   # 4 da contagem + 2 × 4


def test_guitarrista_sintetico_tira_nota_maxima_num_exercicio():
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.guitar import simulate_guitarist
    song = find("g-penta-la").build()
    sig = simulate_guitarist(song.voices[0], SR)
    app = App(song, FileInput(sig, SR), latency=0.0, engine=AudioEngine(SR, "null"),
              instrument="guitarra")
    assert {t.name for t in app.engine.tracks} >= {"Acompanhamento", "Metrônomo"}
    app.clock.running = True
    t = 0.0
    while t < song.duration + 0.3:
        app.update(t); t += 1 / 60
    assert app.scorers[0].percent() > 95


def test_transpor_exercicio_refaz_o_acompanhamento():
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    song = find("v-tercas").build()
    app = App(song, FileInput(np.zeros(SR, np.float32), SR), engine=AudioEngine(SR, "null"))
    app.init_display(headless=True)
    before = app.engine.get("Acompanhamento").data.copy()
    first = song.voices[0].notes[0].midi
    app.handle_key(pygame.K_LEFTBRACKET)
    after = app.engine.get("Acompanhamento").data
    assert song.voices[0].notes[0].midi == first - 1
    assert len([t for t in app.engine.tracks if t.kind == "acompanhamento"]) == 1
    assert not np.array_equal(before[: len(after)], after[: len(before)])
    app.draw(5.0)                                            # mostra o acorde (Si)


def test_menu_estudar_mostra_so_atividades_e_pacotes_do_openjam(tmp_path, monkeypatch):
    """A aba Estudar mostra só as atividades importadas; os exercícios do OpenJam viram
    pacotes (por instrumento e nível) que o aluno importa se quiser."""
    from openjam import activities as A
    from openjam import settings
    from openjam import store as S
    from openjam.menu import Menu
    monkeypatch.setenv("OPENJAM_DATA", str(tmp_path))
    monkeypatch.setenv("OPENJAM_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("HOME", str(tmp_path))
    S.reset_for_tests()
    try:
        st = S.get()
        st.use(st.create_profile("Ana").id)
        pygame.init()
        screen = pygame.Surface((1280, 720))
        m = Menu([], [], store=st)
        m.init_fonts()
        m.set_mode("estudar")
        m.set_instrument(1)                                  # guitarra
        assert m.items == []                                 # nada importado: lista limpa
        m.draw(screen)
        packs = A.builtin_packs()
        # guitarra e canto (3 níveis cada), teclado (2) e bateria (3)
        assert len(packs) == 11 and sum(len(p["ids"]) for p in packs) == 37
        m.handle_key(pygame.K_F7)                            # importar: pacotes no fim
        keys = [i["path"] for i in m.picker]
        assert keys[0] == "openjam:guitarra-iniciante"       # do instrumento atual primeiro
        m.draw(screen)
        m.picker_sel = keys.index("openjam:guitarra-intermediario")
        m.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
        assert m.picker is None and [a.title for a in m.items] == \
            ["Exercícios de guitarra — Intermediário"]
        m.set_instrument(0)                                  # voz: a de guitarra não aparece
        assert m.items == []
        m.set_instrument(1)
        m.handle_key(pygame.K_RETURN)                        # abre o roteiro
        assert [it.exercise.id for it in m.items] == \
            ["g-penta-la-3", "g-blues-la", "g-menor-la", "g-dorico-mi", "g-acordes-e-a-d",
             "g-acordes-blues"]
        assert m.handle_key(pygame.K_RETURN) == "play" and m.selected.build().voices
        m.draw(screen)                                       # painel com o braço
        assert m.selected.record_key() == ("ex:g-penta-la-3", "")   # mesmo recorde de sempre
        m.handle_key(pygame.K_ESCAPE)
        m.handle_key(pygame.K_F1)
        assert m.mode == "tocar" and settings.get("modo") == "tocar"
    finally:
        S.reset_for_tests()


def test_linha_de_comando_lista_exercicios(capsys):
    from openjam.__main__ import main
    assert main(["--exercicios"]) == 0
    out = capsys.readouterr().out
    assert "g-penta-la" in out and "v-cinco-notas" in out and "Avançado" in out
    assert main(["--exercicio", "nao-existe"]) == 1
