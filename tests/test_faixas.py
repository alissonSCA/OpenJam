"""Testes do modo de faixas separadas (multitrack)."""
import os
import shutil
import sys
import tempfile
import zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["OPENJAM_CACHE"] = tempfile.mkdtemp()
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from openjam.demo import demo_song, simulate_singer, write_wav
from openjam.engine import AudioEngine, Track
from openjam.importers import load_song
from openjam.importers.stems import _common_affixes, _pretty, estimate_tuning

EX = os.path.join(ROOT, "exemplos", "ode_faixas")
SR = 44100


def _pasta_sem_manifesto(nomes):
    """Cria uma pasta só com áudio (sem partitura nem manifesto)."""
    d = tempfile.mkdtemp()
    s = demo_song()
    fontes = {"voz": simulate_singer(s.voices[0]), "voz2": simulate_singer(s.voices[1], seed=3),
              "outro": 0.05 * np.random.default_rng(0).standard_normal(SR * 5).astype(np.float32)}
    for nome, fonte in nomes:
        write_wav(os.path.join(d, nome), fontes[fonte])
    return d


def test_nomes_e_afixos():
    nomes = ["Artista - Musica _Official Video_-Lead Vocals-F minor-160bpm",
             "Artista - Musica _Official Video_-Drums-F minor-160bpm"]
    pre, suf = _common_affixes(nomes)
    assert pre.endswith("_-") and suf.startswith("-F minor")
    assert _pretty("Lead Vocals") == "Voz principal"
    assert _pretty("Background Vocals") == "Vozes de apoio"
    assert _pretty("Drums") == "Bateria"
    assert _pretty("bass") == "Baixo"


def test_afinacao_global():
    m = np.array([60.04, 62.05, 64.03, 65.04, 67.05])
    assert abs(estimate_tuning(m) - 0.042) < 0.01


def test_manifesto_com_partitura():
    s = load_song(EX)
    assert s.title == "Ode à Alegria (faixas)"
    assert [v.name for v in s.voices] == ["Melodia", "Harmonia"]
    kinds = {st.name: (st.kind, st.voice_idx) for st in s.stems}
    assert kinds == {"Melodia": ("voz", 0), "Harmonia": ("voz", 1), "Piano": ("acompanhamento", None)}
    assert s.voices[0].notes[0].lyric == "Mi"   # notas e letra vieram da partitura


def test_pasta_sem_manifesto_extrai_notas():
    d = _pasta_sem_manifesto([("Song-Lead Vocals.wav", "voz"), ("Song-Backing Vocals.wav", "voz2"),
                              ("Song-Drums.wav", "outro")])
    s = load_song(d)
    assert [v.name for v in s.voices] == ["Voz principal", "Vozes de apoio"]
    assert s.voices[0].curve_t is not None
    want = [n.midi for n in demo_song().voices[0].notes]
    got = [n.midi for n in s.voices[0].notes]
    dedup = lambda xs: [x for i, x in enumerate(xs) if i == 0 or x != xs[i - 1]]
    assert dedup(got) == dedup(want), (got, want)
    bateria = next(st for st in s.stems if st.name == "Bateria")
    assert bateria.kind == "acompanhamento" and bateria.voice_idx is None


def test_coral_baixo_e_voz():
    d = _pasta_sem_manifesto([("soprano.wav", "voz"), ("baixo.wav", "voz2")])
    s = load_song(d)
    assert all(st.kind == "voz" for st in s.stems)   # num coral, "baixo" é voz


def test_zip():
    d = _pasta_sem_manifesto([("X-Lead Vocals.wav", "voz"), ("X-Drums.wav", "outro")])
    z = os.path.join(tempfile.mkdtemp(), "faixas.zip")
    with zipfile.ZipFile(z, "w") as zf:
        for f in os.listdir(d):
            zf.write(os.path.join(d, f), "pasta/" + f)
    s = load_song(z)
    assert len(s.stems) == 2 and s.voices[0].name == "Voz principal"
    s2 = load_song(z)                       # segunda vez: usa cache
    assert len(s2.voices[0].notes) == len(s.voices[0].notes)
    shutil.rmtree(d)


def test_motor_mistura_e_relogio():
    e = AudioEngine(SR, "null")
    a = e.add(Track("a", np.full(SR, 0.5, np.float32)))
    b = e.add(Track("b", np.full(SR, 0.25, np.float32)))
    assert a.data.dtype == np.int16 and a.data.shape == (SR, 2)
    e.running = True
    out = np.zeros((256, 2), np.float32)
    b.gain = 0.0
    e._callback(out, 256, None, None)
    assert abs(out[0, 0] - 0.5) < 1e-3
    b.gain = 1.0; a.muted = True
    e._callback(out, 256, None, None)
    assert abs(out[0, 0] - 0.25) < 1e-3
    e.running = False
    e.seek(0.5)
    assert abs(e.now() - 0.5) < 1e-6


def test_app_abaixa_a_sua_faixa():
    from openjam.app import App
    from openjam.audio_io import FileInput
    s = load_song(EX)
    app = App(s, FileInput(np.zeros(SR, np.float32), SR), engine=AudioEngine(SR, "null"))
    g = {t.name: t.gain for t in app.engine.tracks}
    assert app.guide_mode == 0                       # com faixas, a guia começa desligada
    assert g["Melodia"] == 0.2 and g["Harmonia"] == 1.0 and abs(g["Piano"] - 0.8) < 1e-9
    app.set_voice(1)
    g = {t.name: t.gain for t in app.engine.tracks}
    assert g["Melodia"] == 1.0 and g["Harmonia"] == 0.2
    import pygame
    app.handle_key(pygame.K_v)                      # 20% -> 100%
    app.handle_key(pygame.K_v)                      # 100% -> mudo
    assert app.engine.get("Harmonia").gain == 0.0
    app.handle_key(pygame.K_b)                      # acompanhamento 50%
    assert abs(app.engine.get("Piano").gain - 0.4) < 1e-9
    app.handle_key(pygame.K_g)                      # liga voz-guia
    assert app.engine.get("Voz-guia") is not None


def test_letra_lrc():
    from openjam.lyrics import parse_lrc
    lines, meta = parse_lrc("[ti:T]\n[offset:+500]\n[00:02.00]um dois tres\n"
                            "[00:06.00]<00:06.00>pa <00:06.50>la <00:07.00>vra\n"
                            "[00:12.00][00:30.00]refrao\n")
    assert meta["ti"] == "T" and len(lines) == 4
    assert abs(lines[0].start - 1.5) < 1e-9                  # offset +500 ms adianta
    assert [w.text.strip() for w in lines[1].words] == ["pa", "la", "vra"]
    assert lines[1].progress(5.4) == 0 and lines[1].progress(6.6) > 0.3
    assert abs(lines[3].start - 29.5) < 1e-9                 # linha repetida
    assert lines[0].end <= lines[1].start                    # nunca invade a próxima


def test_letra_na_pasta_de_faixas():
    d = _pasta_sem_manifesto([("Lead Vocals.wav", "voz"), ("Drums.wav", "outro")])
    open(os.path.join(d, "letra.lrc"), "w").write("[ti:Minha Musica]\n[ar:Banda]\n[00:03.00]ola\n")
    s = load_song(d)
    assert len(s.lyrics) == 1 and s.title == "Minha Musica" and s.artist == "Banda"
    from openjam.app import App
    from openjam.audio_io import FileInput
    import pygame
    app = App(s, FileInput(np.zeros(SR, np.float32), SR), engine=AudioEngine(SR, "null"))
    app.init_display(headless=True)
    assert app.show_curve is False                          # curva começa oculta
    app.handle_key(pygame.K_c)
    assert app.show_curve is True
    for t in (1.0, 3.2, 10.0):
        app.draw(t)                                         # contagem, linha, depois


def test_dueto():
    import pygame
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.pitch import YinDetector  # noqa: F401
    s = load_song(EX)                                   # faixas: Melodia, Harmonia, Piano
    demo = demo_song()
    a = simulate_singer(demo.voices[0])                  # cantor 1 afinado na melodia
    b = simulate_singer(demo.voices[1], wrong_every=2)   # cantor 2 erra metade da harmonia
    app = App(s, FileInput(a, SR), engine=AudioEngine(SR, "null"),
              second_input=FileInput(b, SR), voice2=1)
    app.init_display(headless=True)
    assert app.duet and app.sung_voices() == [0, 1]
    g = {t.name: t.gain for t in app.engine.tracks}
    assert g["Melodia"] == 0.2 and g["Harmonia"] == 0.2   # as duas faixas cantadas abaixam
    app.clock.running = True
    t = 0.0
    while t < 26:
        app.update(t); t += 1 / 30
    app.draw(12.0)
    p1, p2 = (sg.scorer.percent() for sg in app.singers)
    assert p1 > 80 and p2 < p1 - 20, (p1, p2)
    app.handle_key(pygame.K_x)                            # troca as vozes
    assert [sg.voice_idx for sg in app.singers] == [1, 0]
    app.handle_key(pygame.K_1, pygame.KMOD_SHIFT)         # SHIFT+1: cantor 2 -> voz 1
    assert app.singers[1].voice_idx == 0 and app.singers[0].voice_idx == 1
    app.handle_key(pygame.K_1)                            # 1: cantor 1 -> voz 1 (os dois na mesma)
    assert app.sung_voices() == [0]
    app.finished = True
    app.draw(26.0)                                        # tela de resultado do dueto


def test_mic_multicanal_sem_hardware():
    from openjam.audio_io import RingBuffer, MicChannel
    class Falso:                                          # imita MicInput sem PortAudio
        rings = {0: RingBuffer(1000), 1: RingBuffer(1000)}
        levels = {0: 0.1, 1: 0.2}
        def start(self): self.ok = True
    f = Falso()
    f.rings[0].write(np.ones(100, np.float32))
    f.rings[1].write(np.full(100, 2.0, np.float32))
    c0, c1 = MicChannel(f, 0), MicChannel(f, 1)
    assert c0.latest(10)[-1] == 1.0 and c1.latest(10)[-1] == 2.0
    assert c1.level == 0.2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
