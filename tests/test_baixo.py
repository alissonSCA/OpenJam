"""Baixo: o mesmo caminho da guitarra (YIN + ataques + PluckScorer + tablatura) com o perfil
do baixo (guitar.BASS / BASS5). Usa o "baixista sintético" (simulate_guitarist com o perfil).
Rode: python -m pytest tests/test_baixo.py
"""
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

from openjam.guitar import (BASS, BASS5, GUITAR, analyze_guitar, assign_frets, bass_demo_song,
                            fit_to_range, nearest_string, note_position_label, position_label,
                            profile_for, simulate_guitarist, suggest_position, synth_pluck)
from openjam.model import Note, Song, Voice

SR = 44100


def _tocar(song, sig, latency=0.0, instrument="baixo"):
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    app = App(song, FileInput(sig, SR), latency=latency, engine=AudioEngine(SR, "null"),
              instrument=instrument)
    app.clock.running = True
    t = 0.0
    while t < song.duration + 0.5:
        app.update(t); t += 1 / 60
    return app


def test_perfis():
    assert BASS.strings == 4 and BASS.string_names == ("Mi", "Lá", "Ré", "Sol")
    assert BASS.range == (28, 67)                       # Mi1 .. Sol4 (24 casas)
    assert BASS5.strings == 5 and BASS5.string_names[0] == "Si" and BASS5.fmin < 30.87
    for p in (GUITAR, BASS, BASS5):                      # o quadro enxerga a nota mais grave
        assert p.detector(SR).min_frame <= p.frame
    assert profile_for("baixo") is BASS
    assert profile_for("baixo", notes=[Note(0, 1, 23)]) is BASS5        # Si0: 5 cordas
    assert profile_for("baixo", tuning=(26, 33, 38, 43)).tuning[0] == 26  # drop D
    assert profile_for("guitarra", tuning=(64, 59, 55, 50, 45, 40)) is GUITAR


def test_yin_em_toda_a_extensao():
    for prof in (BASS, BASS5):
        det = prof.detector(SR)
        lo, hi = prof.range
        for m in range(lo, hi + 1, 3):
            for fund in (1.0, 0.25):                     # fundamental fraca no captador
                x = synth_pluck(m, 1.0, SR, fund_gain=fund, **dict(prof.synth))
                for st in (0.1, 0.4, 0.8):
                    i = int(st * SR)
                    r = det.detect(x[i:i + prof.frame])
                    assert r.hz and r.confidence > 0.5, (prof.strings, m, fund, st)
                    assert abs(r.midi - m) * 100 < 12, (prof.strings, m, fund, st, r.midi)


def test_ataques_e_alturas_da_demo():
    v = bass_demo_song().voices[0]
    for fund in (0.6, 0.25):
        notes = analyze_guitar(simulate_guitarist(v, jitter=0.01, fund_gain=fund, profile=BASS),
                               SR, profile=BASS)
        assert len(notes) == len(v.notes), fund
        for p, n in zip(notes, v.notes):
            assert abs(p.onset - n.start) < 0.04, (p.onset, n.start)
            assert p.midi is not None and abs(p.midi - n.midi) < 0.3, (p.name, n.midi)


def test_mesma_nota_de_novo_e_nota_longa():
    v = Voice("b", [Note(0.5 + 0.4 * k, 0.85 + 0.4 * k, 28) for k in range(6)])    # Mi1 repetido
    assert len(analyze_guitar(simulate_guitarist(v, profile=BASS), SR, profile=BASS)) == 6
    assert len(analyze_guitar(simulate_guitarist(v, no_repick=True, profile=BASS), SR,
                              profile=BASS)) == 1
    # Mi1 longo decaindo: a energia oscila dentro do período (24 ms), mas não vira ataque
    x = synth_pluck(28, 3.0, SR, **dict(BASS.synth))
    x = np.concatenate([np.zeros(SR // 2, np.float32), x])
    assert len(analyze_guitar(x, SR, profile=BASS)) == 1


def test_ruido_e_zumbido_nao_viram_ataques():
    rng = np.random.default_rng(3)
    t = np.arange(4 * SR) / SR
    hum = 0.02 * np.sin(2 * np.pi * 60 * t) + 0.004 * rng.standard_normal(len(t))
    assert [p for p in analyze_guitar(hum.astype(np.float32), SR, profile=BASS)
            if p.onset > 0.1] == []


def test_pontuacao():
    s = bass_demo_song()
    v = s.voices[0]
    pct = lambda sig, **kw: _tocar(s, sig, **kw).scorers[0].percent()
    sim = lambda **kw: simulate_guitarist(v, profile=BASS, **kw)
    assert pct(sim()) > 97
    assert pct(sim(fund_gain=0.25)) > 97
    assert 75 < pct(sim(timing=0.09)) < 95
    assert pct(sim(jitter=0.02)) > 93
    assert 60 < pct(sim(wrong_every=4)) < 82
    assert pct(sim(octave=1)) < 5 and pct(sim(octave=-1)) < 10      # oitava = outra casa
    assert pct(sim(detune_cents=25)) > 95
    assert pct(np.zeros(SR * 30, np.float32)) == 0
    atrasado = np.concatenate([np.zeros(int(0.06 * SR), np.float32), sim()])
    assert pct(atrasado, latency=0.06) > 97


def test_cordas_casas_e_afinador():
    T = BASS.tuning
    assert suggest_position(28, T) == (4, 0)
    assert suggest_position(36, T) == (3, 3)              # Dó2: corda Lá, casa 3
    assert suggest_position(43, T) == (1, 0)              # Sol2: corda Sol solta
    assert suggest_position(25, T) is None
    assert position_label(36, T) == "corda 3 (Lá), casa 3"
    assert nearest_string(33.1, T)[0] == 3
    assert suggest_position(23, BASS5.tuning) == (5, 0)   # Si0 no de 5 cordas

    v = bass_demo_song().voices[0]
    assign_frets(v.notes, T, BASS.frets, BASS.hand_span)
    pos = [(n.string, n.fret) for n in v.notes]
    assert pos[:4] == [(4, 0), (3, 0), (2, 0), (1, 0)]                    # cordas soltas
    assert pos[4:8] == [(3, 3), (2, 0), (2, 2), (2, 3)]                   # Dó Ré Mi Fá
    assert all(f <= 5 for _, f in pos)
    assert note_position_label(v.notes[4], T) == "corda 3 (Lá), casa 3"

    from openjam.tuner import Tuner
    tu = Tuner(SR, profile=BASS)
    x = synth_pluck(33 - 0.2, 2.0, SR, **dict(BASS.synth))                 # Lá1 20 cents abaixo
    for k in range(10):
        i = int((0.3 + 0.05 * k) * SR)
        tu.update(x[i:i + tu.frame])
    assert tu.string == 3 and abs(tu.cents + 20) < 4 and "suba" in tu.hint()


def test_melodia_desce_para_a_regiao_do_baixo():
    from openjam.demo import demo_song
    s = demo_song()                                         # Ode à Alegria (Dó4…Sol4)
    notes = s.voices[0].notes
    assert fit_to_range(notes, BASS) == -24
    assert min(n.midi for n in notes) >= BASS.range[0]
    assert fit_to_range(bass_demo_song().voices[0].notes, BASS) == 0   # já está no lugar
    # no app: a melodia desce sozinha, ganha cordas/casas do baixo e o aviso aparece
    s = demo_song()
    app = _tocar(s, simulate_guitarist(Voice("x", [Note(n.start, n.end, n.midi - 24)
                                                   for n in demo_song().voices[0].notes]),
                                       profile=BASS))
    assert "oitavas abaixo" in app.octave_note
    assert all(n.string is not None and n.string <= 4 for n in s.voices[0].notes)
    assert app.scorers[0].percent() > 95


def test_midi_e_guitarpro_com_trilha_de_baixo():
    """Arquivo com guitarra + baixo: no baixo, a trilha de baixo é a escolhida e a afinação
    dela vale (5 cordas → perfil de 5 cordas)."""
    import argparse
    from openjam.__main__ import _default_voice
    g = Voice("Guitarra", [Note(1, 1.5, 52)], instrument="guitarra", tuning=GUITAR.tuning)
    b = Voice("Baixo", [Note(1, 1.5, 23, string=5, fret=0), Note(2, 2.5, 30, string=4, fret=2)],
              instrument="baixo", tuning=(23, 28, 33, 38, 43))
    s = Song(title="t", voices=[g, b])
    assert _default_voice(argparse.Namespace(voz=None, instrumento="baixo"), s) == 2
    assert _default_voice(argparse.Namespace(voz=None, instrumento="guitarra"), s) == 1
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    app = App(s, FileInput(np.zeros(SR, np.float32), SR), engine=AudioEngine(SR, "null"),
              instrument="baixo", voice=1)
    assert app.profile.strings == 5 and app.frame == 4096
    assert (b.notes[0].string, b.notes[0].fret) == (5, 0)            # a da partitura vale
    assert g.notes[0].string is not None and g.notes[0].string <= 5   # refeita para o baixo


def test_musica_de_teste_do_baixo():
    """exemplos/groove_de_teste_baixo.gp5 (gerado por ferramentas/gerar_musica_baixo.py):
    baixo + guitarra; no baixo, a trilha de baixo é a escolhida e a guitarra (acompanhamento)
    NÃO desce de oitava."""
    import importlib.util
    import tempfile
    from openjam.importers import load_song
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "gerar", os.path.join(root, "ferramentas", "gerar_musica_baixo.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    import guitarpro
    path = os.path.join(tempfile.mkdtemp(), "groove.gp5")
    guitarpro.write(mod.build(), path)
    s = load_song(path)
    kinds = [v.instrument for v in s.voices]
    assert kinds == ["guitarra", "baixo"] and s.bpm == 90
    b = s.voices[1]
    assert b.tuning == BASS.tuning and len(b.notes) == 83          # parte A tocada 2×
    assert sum(n.legato for n in b.notes) == 2                     # hammer-on e pull-off
    g0 = [n.midi for n in s.voices[0].notes]
    app = _tocar_voz(s, simulate_guitarist(b, profile=BASS), voice=1)
    assert app.octave_note == "" and [n.midi for n in s.voices[0].notes] == g0
    assert app.scorers[1].percent() > 97


def _tocar_voz(song, sig, voice):
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    app = App(song, FileInput(sig, SR), latency=0.0, engine=AudioEngine(SR, "null"),
              instrument="baixo", voice=voice)
    app.clock.running = True
    t = 0.0
    while t < song.duration + 0.5:
        app.update(t); t += 1 / 60
    return app


def test_interface_do_baixo_renderiza():
    import pygame as pg
    from openjam.app import App, string_colors
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.tuner import Tuner, draw_tuner
    s = bass_demo_song()
    app = App(s, FileInput(simulate_guitarist(s.voices[0], profile=BASS), SR),
              engine=AudioEngine(SR, "null"), instrument="baixo")
    app.init_display(headless=True)
    assert app.tab_view and app.n_strings == 4
    assert string_colors(BASS)[4] == string_colors(GUITAR)[6]       # Mi grave: mesma cor
    app.clock.running = True
    for t in np.arange(0, 6, 1 / 30):
        app.update(float(t))
    app.draw(6.0)
    app.handle_key(pg.K_t); app.draw(6.0); app.handle_key(pg.K_t)
    app.finished = True; app.draw(6.0); app.finished = False
    tu = Tuner(SR, profile=BASS)
    f = pg.font.Font(None, 30)
    draw_tuner(pg.Surface((1280, 720)), tu, (f, f, f))
    out = os.environ.get("OPENJAM_BAIXO_PNG")
    if out:
        app.draw(6.0)
        pg.image.save(app.screen, out)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
