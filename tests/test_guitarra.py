"""Guitarra, etapa 1 (notas soltas): detecção, ataques, pontuação, afinador.

Usa um "guitarrista sintético" (cordas pinçadas por síntese aditiva) no papel que o
cantor sintético tem nos testes de voz. Rode: python -m pytest tests/test_guitarra.py
"""
import os
import sys
import tempfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

from openjam.guitar import (OnsetTracker, analyze_guitar, assign_frets, guitar_demo_song,
                            guitar_detector, nearest_string, note_position_label, position_label,
                            simulate_guitarist, suggest_position, synth_pluck)
from openjam.model import Note, Song, Voice

SR = 44100


def _curta() -> Song:
    """Demo encurtada (cordas soltas, escala e o começo da melodia): testes rápidos."""
    s = guitar_demo_song()
    s.voices[0].notes = s.voices[0].notes[:24]
    return s


def _tocar(song, sig, latency=0.0, instrument="guitarra"):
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


def test_yin_em_toda_a_extensao():
    det = guitar_detector(SR)
    for m in (40, 45, 50, 55, 59, 64, 69, 76, 84, 88):
        for fund in (1.0, 0.25):                     # fundamental fraca (cordas graves no captador)
            x = synth_pluck(m, 1.0, SR, fund_gain=fund)
            for st in (0.1, 0.4, 0.8):
                i = int(st * SR)
                r = det.detect(x[i:i + 2048])
                assert r.hz and r.confidence > 0.5, (m, fund, st)
                assert abs(r.midi - m) * 100 < 12, (m, fund, st, r.midi)


def test_ataques_e_alturas_da_demo():
    v = guitar_demo_song().voices[0]
    notes = analyze_guitar(simulate_guitarist(v, jitter=0.01), SR)
    assert len(notes) == len(v.notes)
    for p, n in zip(notes, v.notes):
        assert abs(p.onset - n.start) < 0.04, (p.onset, n.start)
        assert p.midi is not None and abs(p.midi - n.midi) < 0.3, (p.name, n.midi)


def test_mesma_nota_palhetada_de_novo():
    v = Voice("g", [Note(0.5 + 0.4 * k, 0.85 + 0.4 * k, 40) for k in range(6)])
    notes = analyze_guitar(simulate_guitarist(v), SR)
    assert len(notes) == 6
    # sem palhetar de novo, a nota que continua soando NÃO gera ataques
    assert len(analyze_guitar(simulate_guitarist(v, no_repick=True), SR)) == 1


def test_ruido_e_zumbido_nao_viram_ataques():
    rng = np.random.default_rng(3)
    t = np.arange(4 * SR) / SR
    hum = 0.02 * np.sin(2 * np.pi * 60 * t) + 0.004 * rng.standard_normal(len(t))
    # (o começo do arquivo, saindo do silêncio, pode contar como um ataque; depois, nada)
    assert [p for p in analyze_guitar(hum.astype(np.float32), SR) if p.onset > 0.1] == []
    # uma nota longa decaindo também não gera ataques extras
    x = synth_pluck(45, 3.0, SR)
    tr = OnsetTracker(SR)
    found = []
    for end in range(441, len(x), 441):
        buf = np.concatenate([np.zeros(4096, np.float32), x])[end:end + 4096]
        found += tr.update(buf, end / SR)
    assert len(found) == 1 and found[0] < 0.01


def test_pontuacao_por_nota_pincada():
    s = _curta()
    v = s.voices[0]
    pct = lambda sig, **kw: _tocar(s, sig, **kw).scorers[0].percent()
    perfeito = pct(simulate_guitarist(v))
    assert perfeito > 97
    assert 75 < pct(simulate_guitarist(v, timing=0.09)) < 95          # atrasado: perde no tempo
    assert pct(simulate_guitarist(v, jitter=0.02)) > 93
    assert 65 < pct(simulate_guitarist(v, wrong_every=4)) < 82       # 1 em 4 errada
    assert pct(simulate_guitarist(v, octave=1)) < 5                  # oitava errada = casa errada
    assert pct(simulate_guitarist(v, detune_cents=25)) > 95          # dentro da tolerância
    assert pct(np.zeros(SR * 30, np.float32)) == 0
    # latência da interface compensada
    atrasado = np.concatenate([np.zeros(int(0.06 * SR), np.float32), simulate_guitarist(v)])
    assert pct(atrasado, latency=0.06) > 97
    # notas repetidas sem palhetar de novo não contam (Ode: Mi Mi, Sol Sol)
    app = _tocar(s, simulate_guitarist(v, no_repick=True))
    sc = app.scorers[0]
    rep = [n for a, n in zip(v.notes, v.notes[1:]) if a.midi == n.midi]
    assert rep and all(sc.note_accuracy(n) in (None, 0.0) for n in rep)
    assert sc.percent() < perfeito
    # resumo do tempo dos ataques
    assert "atrasado" in app._timing_summary(_tocar(s, simulate_guitarist(v, timing=0.05)).scorers[0])


def test_palhetadas_fora_de_hora():
    s = _curta()
    v = s.voices[0]
    extra = Voice("x", [Note(n.start + 0.4, n.start + 0.5, n.midi) for n in v.notes[:6]])
    sig = simulate_guitarist(v)
    sig2 = simulate_guitarist(extra)
    mix = sig.copy(); mix[: len(sig2)] += sig2[: len(mix)]
    sc = _tocar(s, mix).scorers[0]
    assert len(sc.extra_onsets) >= 5


def test_cordas_casas_e_afinador():
    assert suggest_position(40) == (6, 0)
    assert suggest_position(48) == (5, 3)            # Dó3: corda Lá, casa 3
    assert suggest_position(59) == (2, 0)            # Si3: corda Si solta
    assert suggest_position(88) == (1, 24)
    assert suggest_position(30) is None
    assert position_label(48) == "corda 5 (Lá), casa 3"
    assert position_label(55) == "corda 3 (Sol) solta"
    c, cents = nearest_string(40.1)
    assert c == 6 and abs(cents - 10) < 1e-9

    from openjam.tuner import Tuner
    tu = Tuner(SR)
    x = synth_pluck(45 - 0.2, 2.0, SR)                # Lá 20 cents abaixo
    for k in range(10):
        i = int((0.3 + 0.05 * k) * SR)
        tu.update(x[i:i + 4096])
    assert tu.string == 5 and abs(tu.cents + 20) < 4 and not tu.in_tune
    assert "suba" in tu.hint()
    tu2 = Tuner(SR)
    y = synth_pluck(64, 2.0, SR)
    for k in range(10):
        i = int((0.3 + 0.05 * k) * SR)
        tu2.update(y[i:i + 4096])
    assert tu2.string == 1 and tu2.in_tune and tu2.hint() == "afinada!"
    for _ in range(10):
        tu2.update(np.zeros(4096, np.float32))
    assert tu2.cents is None


def test_digitacao_tablatura():
    v = guitar_demo_song().voices[0]
    assign_frets(v.notes)
    pos = [(n.string, n.fret) for n in v.notes]
    assert pos[:6] == [(6, 0), (5, 0), (4, 0), (3, 0), (2, 0), (1, 0)]          # cordas soltas
    assert pos[6:14] == [(5, 3), (4, 0), (4, 2), (4, 3), (3, 0), (3, 2), (2, 0), (2, 1)]  # Dó maior
    assert all(f <= 3 for _, f in pos)                                         # tudo na 1ª posição
    assert note_position_label(v.notes[6]) == "corda 5 (Lá), casa 3"
    # agudos: fica na 1ª corda, sem ir para casas altas das cordas graves
    ns = [Note(i * 0.5, i * 0.5 + 0.4, m) for i, m in enumerate([76, 79, 81, 83, 86])]
    assign_frets(ns)
    assert [n.string for n in ns[1:]] == [1, 1, 1, 1] and ns[-1].fret == 22
    # corda/casa vindas da partitura são respeitadas
    ns = [Note(0, 0.4, 64, string=2, fret=5), Note(0.5, 0.9, 65)]
    assign_frets(ns)
    assert (ns[0].string, ns[0].fret) == (2, 5) and ns[1].fret is not None


def test_arpejo_com_cordas_soando_juntas():
    """As 6 cordas soltas deixadas soando (polifonia): o YIN se perde a partir da 3ª, mas a
    pontuação confere a energia nova de cada palhetada (verify_expected)."""
    notas = [Note(0.5 + 0.6 * k, 0.5 + 0.6 * k + 0.55, m) for k, m in enumerate((40, 45, 50, 55, 59, 64))]
    x = np.zeros(int(5.5 * SR), np.float32)
    for k, n in enumerate(notas):
        y = synth_pluck(n.midi, 5.0 - n.start, SR, amp=0.25, seed=k, decay=2.0)
        i = int(n.start * SR)
        x[i:i + len(y)] += y[: len(x) - i]
    s = Song(voices=[Voice("g", notas)])
    sc = _tocar(s, x).scorers[0]
    assert all((sc.note_accuracy(n) or 0) > 0.9 for n in notas), \
        [round(sc.note_accuracy(n) or 0, 2) for n in notas]


def test_corda_grave_soando_nao_engole_a_nota_nova():
    """Mi2 continua soando e toca-se o Si3 (3º harmônico dele): o YIN responde Mi2, mas a
    pontuação confere no espectro que o Si3 está soando. Tocar só o Mi2 continua errado."""
    e2 = synth_pluck(40, 3.5, SR, amp=0.4)
    b3 = synth_pluck(59, 1.0, SR, amp=0.25, seed=2)
    e4 = synth_pluck(64, 1.0, SR, amp=0.25, seed=3)
    x = np.zeros(int(4.0 * SR), np.float32)
    x[int(0.5 * SR):int(0.5 * SR) + len(e2)] += e2[: len(x) - int(0.5 * SR)]
    x[int(1.5 * SR):int(1.5 * SR) + len(b3)] += b3
    x[int(2.5 * SR):int(2.5 * SR) + len(e4)] += e4
    s = Song(voices=[Voice("g", [Note(0.5, 1.45, 40), Note(1.5, 2.45, 59), Note(2.5, 3.4, 64)])])
    sc = _tocar(s, x).scorers[0]
    assert [round(sc.note_accuracy(n) or 0, 1) for n in s.voices[0].notes] == [1.0, 1.0, 1.0]
    # só o Mi2, repalhetado nas mesmas horas: as notas agudas valem 0
    only = simulate_guitarist(Voice("g", [Note(n.start, n.end, 40) for n in s.voices[0].notes]))
    sc = _tocar(s, only).scorers[0]
    assert [round(sc.note_accuracy(n) or 0, 1) for n in s.voices[0].notes][1:] == [0.0, 0.0]


DADOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados", "guitarra")
# gravações reais (guitarra DI): o que foi tocado em cada uma, nota por nota
GRAVACOES = {
    "01_cordas_soltas": [40, 45, 50, 55, 59, 64, 64, 59, 55, 50, 45, 40],
    "02_mi_grave_repetido": [40] * 16,
    "03_escala_do": [48, 50, 52, 53, 55, 57, 59, 60, 60, 60, 59, 57, 55, 53, 52, 50, 48],
    "04_casas_altas": [76, 76, 79, 79, 81, 81, 83, 83, 86, 86, 52, 52, 55, 55, 57, 57],
    "06_abafado": [40] * 8 + [45] * 8,
}


def test_gravacoes_reais():
    """Regressão com gravações reais, se existirem em tests/dados/guitarra/: cada palhetada
    com altura vira uma nota esperada (com a altura que foi de fato tocada) e o OpenJam tem
    de dar ≥ 95% tocando a própria gravação."""
    if not os.path.isdir(DADOS):
        return
    from openjam.importers.audio import read_audio
    for name, pitches in GRAVACOES.items():
        path = os.path.join(DADOS, name + ".wav")
        if not os.path.exists(path):
            continue
        x, sr = read_audio(path)
        ons = [p.onset for p in analyze_guitar(x, sr) if p.midi is not None]
        assert len(ons) == len(pitches), (name, len(ons))
        notes = [Note(o, (ons[k + 1] if k + 1 < len(ons) else o + 0.8) - 0.05, m)
                 for k, (o, m) in enumerate(zip(ons, pitches))]
        s = Song(voices=[Voice("g", notes, instrument="guitarra")])
        assert _tocar(s, x).scorers[0].percent() >= 95, name
    silencio = os.path.join(DADOS, "07_silencio.wav")
    if os.path.exists(silencio):
        x, sr = read_audio(silencio)
        assert analyze_guitar(x, sr) == []


def test_calibracao_de_latencia():
    from openjam.calibrate import LatencyCalibrator
    from openjam.guitar import ONSET_BUFFER
    for lat in (0.0, 0.045, 0.13):
        cal = LatencyCalibrator(SR)
        rng = np.random.default_rng(4)
        notes = [Note(c + lat + rng.normal(0, 0.006), c + lat + 0.3, 40) for c in cal.clicks]
        sig = simulate_guitarist(Voice("g", notes))
        pad = np.concatenate([np.zeros(ONSET_BUFFER, np.float32), sig])
        t = 0.0
        while t < cal.end_time:
            e = int(t * SR)
            cal.feed(pad[e:e + ONSET_BUFFER], t)
            t += 1 / 60
        got, msg = cal.result()
        assert got is not None and abs(got - lat) < 0.012, (lat, got, msg)
    # tocando fora do ritmo / sem tocar: não salva nada
    cal = LatencyCalibrator(SR)
    cal.onsets = [cal.measured_clicks[0] + 0.05, cal.measured_clicks[3] + 0.2]
    assert cal.result()[0] is None


def test_niveis_mudam_a_regua():
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    s = _curta()
    v = s.voices[0]
    sig = simulate_guitarist(v, timing=0.1, detune_cents=40)
    pct = {}
    for lvl in ("iniciante", "intermediario", "avancado"):
        app = App(s, FileInput(sig, SR), latency=0.0, engine=AudioEngine(SR, "null"),
                  instrument="guitarra", level=lvl, tolerance=None)
        app.clock.running = True
        t = 0.0
        while t < s.duration + 0.5:
            app.update(t); t += 1 / 60
        pct[lvl] = app.scorers[0].percent()
    assert pct["iniciante"] > 97                      # 100 ms e 40 cents: ok para iniciante
    assert pct["iniciante"] > pct["intermediario"] > pct["avancado"]
    assert pct["avancado"] < 10                       # 40 cents passa da tolerância (30)


def test_midi_com_trilha_de_guitarra():
    import mido
    from types import SimpleNamespace
    from openjam.__main__ import _default_voice
    from openjam.importers import load_song
    mf = mido.MidiFile(ticks_per_beat=480)
    for prog, base in ((0, 72), (25, 52)):           # piano e violão de aço
        tr = mido.MidiTrack(); mf.tracks.append(tr)
        tr.append(mido.Message("program_change", program=prog, channel=len(mf.tracks) - 1, time=0))
        for k in range(4):
            tr.append(mido.Message("note_on", note=base + k, velocity=80,
                                   channel=len(mf.tracks) - 1, time=0 if k == 0 else 240))
            tr.append(mido.Message("note_off", note=base + k, velocity=0,
                                   channel=len(mf.tracks) - 1, time=240))
    p = os.path.join(tempfile.mkdtemp(), "riff.mid")
    mf.save(p)
    s = load_song(p)
    assert [v.instrument for v in s.voices] == ["teclado", "guitarra"]
    a = SimpleNamespace(voz=None, instrumento="guitarra")
    assert _default_voice(a, s) == 2
    a.instrumento = "voz"
    assert _default_voice(a, s) == 1


def test_interface_guitarra_e_afinador_renderizam():
    import pygame
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.tuner import Tuner, draw_tuner
    s = _curta()
    sig = simulate_guitarist(s.voices[0], wrong_every=5)
    app = App(s, FileInput(sig, SR), latency=0.0, engine=AudioEngine(SR, "null"),
              instrument="guitarra")
    assert not app.octave_free
    assert any(t.kind == "guia" for t in app.engine.tracks)       # guia com timbre de corda
    app.init_display(headless=True)
    app.clock.running = True
    t = 0.0
    while t < 9.0:
        app.update(t); t += 1 / 60
    assert len(app.singers[0].onsets) >= 6
    app.draw(9.0)
    app.finished = True
    app.draw(9.0)
    assert app.tab_view and all(n.string is not None for n in s.voices[0].notes)
    import pygame as pg
    app.handle_key(pg.K_t); app.draw(9.0)                     # piano-roll
    assert not app.tab_view
    app.handle_key(pg.K_t); assert app.tab_view
    tu = Tuner(SR)
    tu.update(synth_pluck(50, 0.5, SR)[4000:8096])
    f = pygame.font.Font(None, 30)
    draw_tuner(pygame.Surface((1280, 720)), tu, (f, f, f))
    out = os.environ.get("OPENJAM_GUITARRA_PNG")
    if out:
        pygame.image.save(app.screen, out)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
