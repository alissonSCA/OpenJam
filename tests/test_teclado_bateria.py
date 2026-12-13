"""Teclado e bateria via MIDI, e acordes na guitarra.

A entrada MIDI é simulada (`midi_in.ScriptedInput`: eventos no tempo da música), no papel
que o cantor e o guitarrista sintéticos têm nos outros testes. Os acordes da guitarra são
sintetizados com `guitar.synth_pluck` (uma batida = as cordas com ~12 ms entre elas).
Rode: python -m pytest tests/test_teclado_bateria.py
"""
import os
import sys
import tempfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pygame

from openjam.model import Note, Song, Voice

SR = 44100


# ------------------------------------------------------------------ apoio
def _script(voice, jitter=0.0, late=0.0, wrong_every=0, skip_every=0, seed=1):
    """Toca a voz como um músico sintético (eventos MIDI no tempo da música)."""
    from openjam.midi_in import ScriptedInput
    rng = np.random.default_rng(seed)
    hits = []
    for k, n in enumerate(voice.notes):
        if skip_every and k % skip_every == skip_every - 1:
            continue
        m = int(round(n.midi))
        if wrong_every and k % wrong_every == wrong_every - 1:
            m = (38 if m != 38 else 36) if voice.instrument == "bateria" else m + 2
        t = n.start + late + (jitter * rng.standard_normal() if jitter else 0.0)
        hits.append((t, m, 90, max(0.05, n.duration * 0.9)))
    return ScriptedInput(hits)


def _tocar(song, instrument, inp, level=None, until=None):
    from openjam.app import App
    from openjam.engine import AudioEngine
    vi = next(i for i, v in enumerate(song.voices) if v.instrument == instrument)
    app = App(song, inp, latency=0.0, engine=AudioEngine(SR, "null"), instrument=instrument,
              voice=vi, level=level)
    app.clock.running = True
    t, end = 0.0, (song.duration + 0.6 if until is None else until)
    while t < end:
        app.update(t); t += 1 / 60
    return app


def _midi_file(path, with_drums=True):
    import mido
    mf = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack(); mf.tracks.append(tr)
    tr.append(mido.Message("program_change", program=0, channel=0, time=0))   # piano
    for k in range(4):
        tr.append(mido.Message("note_on", note=60 + 2 * k, velocity=80, channel=0, time=0 if k == 0 else 240))
        tr.append(mido.Message("note_off", note=60 + 2 * k, velocity=0, channel=0, time=240))
    if with_drums:
        dt = mido.MidiTrack(); mf.tracks.insert(0, dt)          # bateria ANTES do piano
        for k in range(8):
            for note in (42, 36 if k % 4 == 0 else (38 if k % 4 == 2 else None)):
                if note is None:
                    continue
                dt.append(mido.Message("note_on", note=note, velocity=100, channel=9, time=0))
            dt.append(mido.Message("note_off", note=42, velocity=0, channel=9, time=240))
    mf.save(path)


# ------------------------------------------------------------------ importação
def test_midi_bateria_vira_a_ultima_voz_e_piano_vira_teclado():
    from openjam.importers import load_song
    p = os.path.join(tempfile.mkdtemp(), "banda.mid")
    _midi_file(p)
    s = load_song(p)
    assert [v.instrument for v in s.voices] == ["teclado", "bateria"]   # bateria no fim
    d = s.voices[-1]
    assert d.name == "Bateria"
    assert sum(1 for n in d.notes if int(n.midi) == 42) == 8
    assert sorted({int(n.midi) for n in d.notes}) == [36, 38, 42]
    assert all(n.scored for n in d.notes)                    # bumbo + chimbal juntos: os dois contam
    # transpor não mexe na bateria (a "altura" é a peça)
    s.transpose(3)
    assert sorted({int(n.midi) for n in d.notes}) == [36, 38, 42]
    assert int(s.voices[0].notes[0].midi) == 63


def test_guitar_pro_com_trilha_de_bateria():
    import guitarpro as gp
    from openjam.importers import load_song
    s = gp.Song(); s.title, s.tempo = "GP com bateria", 120
    g = s.tracks[0]; g.name = "Guitarra"; g.channel.instrument = 25
    dt = gp.Track(s, number=2, name="Drums", isPercussionTrack=True,
                  strings=[gp.GuitarString(i, 0) for i in range(1, 7)])
    dt.channel.channel = 9
    s.tracks.append(dt)
    for h in s.measureHeaders:
        dt.measures.append(gp.Measure(dt, h))

    def beat(t, notes, value=4):
        v = t.measures[0].voices[0]
        b = gp.Beat(v, status=gp.BeatStatus.normal); b.duration = gp.Duration(value=value)
        for string, val in notes:
            b.notes.append(gp.Note(b, value=val, string=string, type=gp.NoteType.normal))
        v.beats.append(b)
    beat(g, [(1, 0)], 1)
    for k in range(4):
        beat(dt, [(1, 42), (2, 36 if k % 2 == 0 else 38)])
    p = os.path.join(tempfile.mkdtemp(), "d.gp5"); gp.write(s, p)
    song = load_song(p)
    assert [v.instrument for v in song.voices] == ["guitarra", "bateria"]
    d = song.voices[1]
    assert sorted(int(n.midi) for n in d.notes[:2]) == [36, 42]
    assert sorted(int(n.midi) for n in d.notes[2:4]) == [38, 42]
    assert len(d.notes) == 8 and all(n.scored for n in d.notes)


def test_biblioteca_mostra_bateria_so_onde_ha_bateria():
    from openjam.library import describe, scan
    d = tempfile.mkdtemp()
    p1, p2 = os.path.join(d, "com.mid"), os.path.join(d, "sem.mid")
    _midi_file(p1); _midi_file(p2, with_drums=False)
    assert "bateria" in describe(p1, "midi").instruments
    assert "bateria" not in describe(p2, "midi").instruments
    assert "teclado" in describe(p2, "midi").instruments
    demos = [e for e in scan([], cache_file=os.path.join(d, "c.json")) if e.kind == "demo"]
    assert {"teclado", "bateria"} <= {i for e in demos for i in e.instruments}


# ------------------------------------------------------------------ pontuação MIDI
def test_hitscorer_tempo_tecla_e_nota_a_mais():
    from openjam.hits import HitScorer
    v = Voice("t", [Note(1.0, 1.4, 60), Note(2.0, 2.4, 62), Note(3.0, 3.4, 64)], instrument="teclado")
    sc = HitScorer(v, window=0.2, full_window=0.08)
    assert sc.feed_hit(1.02, 60) is v.notes[0]               # no tempo
    assert sc.feed_hit(2.15, 62) is v.notes[1]               # atrasado (parcial)
    assert sc.feed_hit(3.0, 65) is None                      # tecla errada
    assert sc.feed_hit(3.01, 76) is None                     # oitava errada também
    sc.feed(4.0)
    assert sc.note_accuracy(v.notes[0]) == 1.0
    assert 0.5 < sc.note_accuracy(v.notes[1]) < 1.0
    assert sc.note_accuracy(v.notes[2]) == 0.0
    assert len(sc.extra_onsets) == 2
    assert abs(sc.timing_of(v.notes[1]) - 0.15) < 1e-9


def test_teclado_demo_perfeito_atrasado_e_errado():
    from openjam.keyboard import keyboard_demo_song
    s = keyboard_demo_song()
    v = s.voices[0]
    ok = _tocar(s, "teclado", _script(v, jitter=0.01)).scorers[0].percent()
    s = keyboard_demo_song()
    late = _tocar(s, "teclado", _script(s.voices[0], late=0.12)).scorers[0].percent()
    s = keyboard_demo_song()
    wrong = _tocar(s, "teclado", _script(s.voices[0], wrong_every=4)).scorers[0].percent()
    assert ok > 99, ok
    assert 55 < late < 95, late
    assert 70 < wrong < 80, wrong


def test_teclado_so_uma_mao():
    from openjam.app import App
    from openjam.engine import AudioEngine
    from openjam.keyboard import hand_of, keyboard_demo_song
    s = keyboard_demo_song()
    v = s.voices[0]
    right = Voice("r", [n for n in v.notes if hand_of(n, v) == "D"], instrument="teclado")
    app = App(s, _script(right), latency=0.0, engine=AudioEngine(SR, "null"), instrument="teclado")
    app.handle_key(pygame.K_h)                               # só a mão direita
    assert app.hand_only == "D"
    app.clock.running = True
    t = 0.0
    while t < s.duration + 0.6:
        app.update(t); t += 1 / 60
    assert app.scorers[0].percent() > 99                     # a esquerda não conta


def test_bateria_demo_perfeito_peca_errada_e_pulada():
    from openjam.drums import drum_demo_song
    s = drum_demo_song()
    ok = _tocar(s, "bateria", _script(s.voices[0], jitter=0.015)).scorers[0]
    assert ok.percent() > 98, ok.percent()
    s = drum_demo_song()
    wrong = _tocar(s, "bateria", _script(s.voices[0], wrong_every=5)).scorers[0].percent()
    s = drum_demo_song()
    skip = _tocar(s, "bateria", _script(s.voices[0], skip_every=4)).scorers[0].percent()
    assert 75 < wrong < 85, wrong
    assert 70 < skip < 80, skip


def test_exigencia_muda_a_regua_da_bateria():
    from openjam.drums import drum_demo_song
    s = drum_demo_song()
    easy = _tocar(s, "bateria", _script(s.voices[0], late=0.07), level="iniciante").scorers[0].percent()
    s = drum_demo_song()
    hard = _tocar(s, "bateria", _script(s.voices[0], late=0.07), level="avancado").scorers[0].percent()
    assert easy > 99 and hard < 85, (easy, hard)       # avançado: 70 ms já perde ~20%


def test_pecas_general_midi_e_pistas():
    from openjam import drums as dr
    assert [dr.lane_of(m) for m in (36, 38, 42, 46, 49, 51, 48, 45, 43)] == \
        ["bumbo", "caixa", "chimbal", "chimbal", "ataque", "conducao", "tom1", "tom2", "surdo"]
    assert dr.lane_of(81) is None
    v = Voice("b", [Note(0, 0.1, 36), Note(0, 0.1, 49)], instrument="bateria")
    assert dr.lanes_for(v) == ["ataque", "chimbal", "conducao", "tom1", "tom2", "caixa",
                               "surdo", "bumbo"]                # o kit todo, na ordem da partitura
    assert dr.used_lanes(v) == {"bumbo", "ataque"}             # as outras ficam apagadas
    x = dr.render_drum_voice(dr.drum_demo_song().voices[0], 40.0, SR)
    assert np.max(np.abs(x)) > 0.05


def test_teclado_do_computador():
    from openjam.midi_in import ComputerKeys
    ck = ComputerKeys("teclado")
    ev = lambda t, ch, key: pygame.event.Event(t, key=key, unicode=ch, mod=0)
    assert ck.handle(ev(pygame.KEYDOWN, "a", pygame.K_a))
    assert ck.handle(ev(pygame.KEYDOWN, "w", pygame.K_w))
    assert not ck.handle(ev(pygame.KEYDOWN, " ", pygame.K_SPACE))    # ESPAÇO é do app
    assert ck.handle(ev(pygame.KEYUP, "a", pygame.K_a))
    assert [(e.kind, e.note) for e in ck.poll()] == [("on", 60), ("on", 61), ("off", 60)]
    assert ck.handle(ev(pygame.KEYDOWN, "x", pygame.K_x))            # sobe uma oitava
    ck.handle(ev(pygame.KEYDOWN, "a", pygame.K_a))
    assert ck.poll()[-1].note == 72
    ctrl = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_g, unicode="g", mod=pygame.KMOD_CTRL)
    assert not ck.handle(ctrl)                                       # Ctrl+G: atalho do app
    dk = ComputerKeys("bateria")
    dk.handle(ev(pygame.KEYDOWN, "z", pygame.K_z)); dk.handle(ev(pygame.KEYDOWN, "x", pygame.K_x))
    assert [e.note for e in dk.poll()] == [36, 38]


# ------------------------------------------------------------------ exercícios
def test_exercicios_de_teclado_bateria_e_acordes():
    from openjam.activities import builtin_packs
    from openjam.drums import lane_of as dr_lane
    from openjam.exercises import exercises_for, find
    assert len(exercises_for("teclado")) >= 4 and len(exercises_for("bateria")) >= 5
    rock = find("d-rock").build(seconds=20)
    v = rock.voices[0]
    assert v.instrument == "bateria" and {int(n.midi) for n in v.notes} >= {36, 38, 42}
    assert {n.hand for n in v.notes} == {"D", "E", "P"}
    fill = find("d-viradas").build(seconds=30, audio=False).voices[0]
    assert {dr_lane(n.midi) for n in fill.notes} >= {"tom1", "tom2", "surdo", "ataque"}
    assert rock.audio_tracks and rock.chords                    # acompanhamento sem bateria
    keys = find("k-acordes-cfg").build(seconds=20, audio=False)
    first = [n for n in keys.voices[0].notes if n.start == keys.voices[0].notes[0].start]
    assert sorted(int(n.midi) for n in first) == [60, 64, 67] and all(n.scored for n in first)
    ac = find("g-acordes-em-am").build(seconds=20, audio=False)
    em = [n for n in ac.voices[0].notes if n.start == ac.voices[0].notes[0].start]
    assert sorted((n.string, n.fret) for n in em) == [(1, 0), (2, 0), (3, 0), (4, 2), (5, 2), (6, 0)]
    assert sum(n.scored for n in em) == 1                       # o acorde vale como uma nota
    keys_packs = {p["key"] for p in builtin_packs()}
    assert {"teclado-iniciante", "bateria-iniciante", "bateria-avancado"} <= keys_packs
    assert "teclado-avancado" not in keys_packs                 # nível sem exercício: sem pacote


# ------------------------------------------------------------------ acordes
def test_nome_e_dedos_dos_acordes():
    from openjam.chords import OPEN_SHAPES, chord_name, fingers, label, shape_notes
    for name, shape in OPEN_SHAPES.items():
        assert chord_name([m for m, _c, _f in shape_notes(shape)]) == name
    assert chord_name([52, 55, 60]) == "C/E"
    assert chord_name([40, 47, 52]) == "E5"
    assert chord_name([48, 52, 55, 59]) == "Cmaj7" and label("Cmaj7") == "C7M"
    assert chord_name([60, 72]) == ""
    assert fingers(OPEN_SHAPES["Am"]) == {2: 1, 4: 2, 3: 3}


def _strum_song(expected, played, spread=0.012):
    from openjam.chords import OPEN_SHAPES, shape_notes
    from openjam.guitar import synth_pluck
    notes = []
    x = np.zeros(int((1 + 1.2 * len(expected) + 2) * SR), np.float32)
    for k, (e, p) in enumerate(zip(expected, played)):
        t = 1 + 1.2 * k
        grp = [Note(t, t + 1.1, float(m), string=c, fret=f)
               for m, c, f in shape_notes(OPEN_SHAPES[e])]
        grp.sort(key=lambda n: -n.midi)
        for n in grp[1:]:
            n.scored = False
        notes += grp
        if p:
            for j, (m, _c, _f) in enumerate(shape_notes(OPEN_SHAPES[p])):
                y = synth_pluck(m, 1.15, SR, amp=0.18, seed=10 * k + j)
                i = int((t + j * spread) * SR)
                x[i:i + len(y)] += y[: len(x) - i]
    x += 0.002 * np.random.default_rng(0).standard_normal(len(x)).astype(np.float32)
    return Song(voices=[Voice("g", notes, instrument="guitarra")]), x


def test_acorde_certo_errado_e_sem_batida():
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine

    def run(expected, played):
        s, x = _strum_song(expected, played)
        app = App(s, FileInput(x, SR), latency=0.0, engine=AudioEngine(SR, "null"),
                  instrument="guitarra")
        app.clock.running = True
        t = 0.0
        while t < s.duration + 0.5:
            app.update(t); t += 1 / 60
        sc = app.scorers[0]
        top = [n for n in s.voices[0].notes if n.scored]
        return ([sc.note_accuracy(n) or 0.0 for n in top],
                [sc.chord_reading(n) or 0.0 for n in top], sc, s)

    E = ["Em", "Am", "C", "G", "D", "E", "A", "Dm"]
    ok, read, sc, s = run(E, E)
    assert min(ok) > 0.95, ok
    assert min(read) > 0.95, read
    # cada nota do acorde: soou (para pintar a tablatura)
    assert all(sc.chord_note_ok(n) for n in s.voices[0].notes)
    # acorde errado: a leitura cai e entra na nota (PluckScorer.score_chords)
    wrong, wread, _, _ = run(E, ["G", "C", "Am", "Em", "A", "Em", "D", "D"])
    assert np.mean(wread) < 0.35, wread
    assert np.mean(wrong) < 0.35, wrong
    none, _, _, _ = run(E, [None] * len(E))      # sem batida: nada
    assert max(none) == 0.0, none


def test_acorde_pelo_som_sem_palhetada():
    """O detector de palhetadas pode perder a batida (batida lenta, acorde anterior soando):
    o acorde ainda vale pelo som na hora escrita — o certo vale, o errado e o anterior deixado
    soando não."""
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine

    def run(expected, played):
        s, x = _strum_song(expected, played)
        app = App(s, FileInput(x, SR), latency=0.0, engine=AudioEngine(SR, "null"),
                  instrument="guitarra")
        app.singers[0].onset_tracker.update = lambda buf, t: []     # nenhuma palhetada
        app.clock.running = True
        t = 0.0
        while t < s.duration + 0.5:
            app.update(t); t += 1 / 60
        sc = app.scorers[0]
        return [sc.note_accuracy(n) or 0.0 for n in s.voices[0].notes if n.scored]

    E = ["Em", "Am", "C", "G", "D", "E", "A", "Dm"]
    ok = run(E, E)
    assert min(ok) > 0.95, ok
    wrong = run(E, ["G", "C", "Am", "Em", "A", "Em", "D", "D"])
    assert np.mean(wrong) < 0.35, wrong
    # só o 1º acorde tocado, os outros ficam só soando: não valem
    ring = run(["Em", "Em", "Am"], ["Em", None, None])
    assert ring[0] > 0.95 and max(ring[1:]) == 0.0, ring


def test_desenhos_da_bateria():
    """As PNGs do kit (camadas do mesmo tamanho) e os ícones existem e carregam."""
    from openjam import drums as dr
    from openjam.drum_art import H, LAYERS, W
    for lane in dr.LANE_IDS:
        assert lane in LAYERS
        kit = dr._img("kit_" + lane)
        assert kit is not None and kit.get_size() == (2 * W, 2 * H)
        assert dr._img("icone_" + lane) is not None
    surf = pygame.Surface((300, 200))
    dr.draw_kit(surf, surf.get_rect(), {"bumbo": (1.0, (80, 220, 120))}, 1.05, {"bumbo"})
    dr.draw_icon(surf, "tom1", 40, 40, 30, (0, 0, 0))


def test_interfaces_renderizam():
    """Teclado, bateria e guitarra com acorde: desenha durante e no fim (resultado)."""
    from openjam.drums import drum_demo_song
    from openjam.keyboard import keyboard_demo_song
    for song, inst in ((keyboard_demo_song(), "teclado"), (drum_demo_song(), "bateria")):
        app = _tocar(song, inst, _script(song.voices[0], jitter=0.02, wrong_every=7), until=12.0)
        app.init_display(headless=True)
        app.draw(12.0)
        assert app.screen.get_at((app.now_x, app.roll.centery))[:3] != (0, 0, 0)
        app.update(song.duration + 2)
        app.draw(song.duration + 2)                  # quadro de resultado
        assert app.finished
        assert "tocadas" in app._midi_summary(app.scorers[app.voice_idx])
    s, x = _strum_song(["G", "C"], ["G", "C"])
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    app = App(s, FileInput(x, SR), latency=0.0, engine=AudioEngine(SR, "null"), instrument="guitarra")
    app.init_display(headless=True)
    app.clock.running = True
    t = 0.0
    while t < 1.6:
        app.update(t); t += 1 / 60
    app.draw(1.6)


def test_bateria_escondida_vira_banda_na_guitarra():
    """Numa música com bateria, tocando outro instrumento a trilha de bateria some da tela
    e das vozes escolhíveis, e entra na banda sintetizada."""
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.importers import load_song
    p = os.path.join(tempfile.mkdtemp(), "banda.mid")
    _midi_file(p)
    s = load_song(p)
    s.voices[0].instrument = "guitarra"
    app = App(s, FileInput(np.zeros(SR * 4, np.float32), SR), engine=AudioEngine(SR, "null"),
              instrument="guitarra")
    assert app.hidden == {1}
    app.set_voice(1)
    assert app.voice_idx == 0                       # não dá para "tocar" a bateria na guitarra
    assert any(t.name.startswith("Banda") for t in app.engine.tracks)


def test_tela_de_dispositivos_midi(tmp_path, monkeypatch):
    """Teste ao vivo (com uma entrada falsa): teclado acende, bateria reconhece a peça,
    nota sem peça pode ser ensinada e o mapa vale na entrada MIDI daquele aparelho."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("OPENJAM_CONFIG", str(tmp_path / "config.json"))
    from openjam.midi_in import MidiEvent, drum_map
    from openjam.midi_screen import MidiScreen, _fonts

    class Fake:
        computer = False

        def __init__(self, name):
            self.name, self.evs = name, []

        def poll(self):
            e, self.evs = self.evs, []
            return e

        def stop(self):
            pass

    pygame.init()
    screen = pygame.Surface((1280, 720))
    ms = MidiScreen("teclado")
    ms.ports, ms.sel = ["Teclado USB"], 0
    ms.live, ms.live_name = Fake("Teclado USB"), "Teclado USB"
    ms.live.evs = [MidiEvent(0, "on", 60, 90), MidiEvent(0, "on", 72, 50), MidiEvent(0, "off", 72, 0)]
    ms.poll()
    assert set(ms.held) == {60} and (ms.seen_lo, ms.seen_hi) == (60, 72) and ms.count == 2
    ms.draw(screen, _fonts())
    ms.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, unicode="\t", mod=0))
    assert ms.instrument == "bateria"
    ms.live, ms.live_name = Fake("Bateria X"), "Bateria X"
    ms.live.evs = [MidiEvent(0, "on", 38, 90), MidiEvent(0, "on", 27, 80)]
    ms.poll()
    assert "caixa" in ms.flash and "sem peça" in ms.log[0][0]
    ms.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a, unicode="a", mod=0))
    ms.live.evs = [MidiEvent(0, "on", 27, 80)]
    ms.poll()
    assert ms.pending == 27
    ms.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_7, unicode="7", mod=0))  # surdo
    assert drum_map("Bateria X") == {27: 43}
    ms.draw(screen, _fonts())
    ms.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DELETE, unicode="", mod=0))
    assert drum_map("Bateria X") == {}
    assert ms.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="", mod=0)) == "back"


def test_midi_direto_pelo_alsa(tmp_path):
    """Linux: aparelho que o PortMidi não mostra, lido direto do ALSA rawmidi (como a bateria
    AROMA DDRUM): nome pelo /proc/asound, bytes → notas (running status, tempo real e SysEx
    ignorados), e a leitura numa thread."""
    import os
    import time as _t
    from openjam.midi_in import MidiParser, RawMidiInput, raw_ports
    root = tmp_path
    (root / "proc/asound/card0").mkdir(parents=True)
    (root / "proc/asound/card7").mkdir(parents=True)
    (root / "dev/snd").mkdir(parents=True)
    (root / "proc/asound/cards").write_text(
        " 0 [DDRUM          ]: USB-Audio - DDRUM\n                      AROMA DDRUM at usb-0000:02:00.0-7.1, full speed\n"
        " 7 [USBMIDI        ]: USB-Audio - CASIO USB-MIDI\n                      CASIO CASIO USB-MIDI at usb-0000:02:00.0-3, full speed\n")
    (root / "proc/asound/card0/midi0").write_text("DDRUM\n\nOutput 0\nInput 0\n")
    (root / "proc/asound/card7/midi0").write_text("CASIO USB-MIDI\n\nOutput 0\nInput 0\n")
    for c in (0, 7):
        (root / f"dev/snd/midiC{c}D0").write_bytes(b"")
    ports = raw_ports(str(root))
    assert [p.label for p in ports] == ["AROMA DDRUM (hw:0,0)", "CASIO CASIO USB-MIDI (hw:7,0)"]
    pm_names = ["CASIO USB-MIDI MIDI 1"]                      # o que o PortMidi mostrou
    assert [p.covered_by(pm_names) for p in ports] == [False, True]
    assert ports[0].matches("DDRUM MIDI 1")                    # 2ª tentativa pelo ALSA

    p = MidiParser()
    data = bytes([0xF8, 0x99, 36, 100, 38, 90, 0xFE, 0x89, 36, 0, 0xF0, 1, 2, 3, 0xF7,
                  0xB9, 4, 127, 0x99, 42, 0])
    evs = [(e.kind, e.note, e.vel) for e in p.feed(data, 1.0)]
    assert evs == [("on", 36, 100), ("on", 38, 90), ("off", 36, 0), ("cc", 4, 127), ("off", 42, 0)]

    fifo = tmp_path / "midi.fifo"
    os.mkfifo(fifo)
    w = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)              # mantém a FIFO aberta
    inp = RawMidiInput(ports[0], path=str(fifo))
    inp.note_map = {27: 43}
    os.write(w, bytes([0x99, 38, 80, 27, 70]))
    got = []
    for _ in range(50):
        got += inp.poll()
        if len(got) >= 2:
            break
        _t.sleep(0.02)
    inp.stop(); os.close(w)
    assert [(e.note, e.vel) for e in got] == [(38, 80), (43, 70)]
    assert inp.name == "AROMA DDRUM (hw:0,0)"


def test_banda_sintetizada_com_bateria_e_outras_trilhas():
    """Guitarra/teclado sobre uma partitura com bateria + outras trilhas: a banda soma
    áudios de tamanhos diferentes (a bateria tem cauda maior) sem travar."""
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.midi_in import ScriptedInput
    notes = [Note(1.0 + 0.5 * k, 1.4 + 0.5 * k, 52 + k % 5) for k in range(8)]
    for inst in ("guitarra", "teclado", "baixo"):
        s = Song("banda", voices=[Voice("Eu", list(notes), instrument=inst),
                           Voice("Baixo", [Note(1.0, 4.0, 40)], instrument="baixo"),
                           Voice("Cordas", [Note(1.0, 4.0, 64)], instrument="outro"),
                           Voice("Bateria", [Note(1.0 + 0.5 * k, 1.1 + 0.5 * k, 36)
                                             for k in range(8)], instrument="bateria")])
        inp = (ScriptedInput([]) if inst == "teclado"
               else FileInput(np.zeros(SR, np.float32), SR))
        app = App(s, inp, latency=0.0, engine=AudioEngine(SR, "null"), instrument=inst)
        assert any(t.kind == "acompanhamento" for t in app.engine.tracks)
