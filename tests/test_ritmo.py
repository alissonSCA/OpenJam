"""Testes: andamento/compassos detectados no áudio (faixas sem partitura)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openjam.rhythm import detect_beats

SR = 44100


def bateria(bpm, dur=40.0, off=0.37, seed=0):
    """Bumbo no 1 e no 3, caixa/chimbal em todos os tempos, chimbal fraco no contratempo."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.01, int(dur * SR) + SR).astype(np.float32)
    p, n = 60 / bpm, int(0.12 * SR)
    tt = np.arange(n) / SR
    k, t = 0, off
    while t < dur - 0.5:
        i = int(t * SR)
        if k % 4 == 0:
            x[i:i + n] += 0.8 * np.sin(2 * np.pi * 60 * tt) * np.exp(-tt * 25)
        elif k % 4 == 2:
            x[i:i + n] += 0.5 * np.sin(2 * np.pi * 70 * tt) * np.exp(-tt * 30)
        x[i:i + n] += (0.3 if k % 2 else 0.15) * rng.normal(0, 1, n) * np.exp(-tt * 60)
        j = int((t + p / 2) * SR)
        x[j:j + n] += 0.08 * rng.normal(0, 1, n) * np.exp(-tt * 80)
        k += 1; t += p
    return x[:int(dur * SR)]


def _erro(ts, periodo, off=0.37):
    return max(abs(((t - off) / periodo + 0.5) % 1 - 0.5) * periodo for t in ts)


def test_detecta_andamento_e_compasso():
    for bpm in (80, 120, 140):
        grid, got = detect_beats(bateria(bpm), SR, duration=40)
        assert abs(got - bpm) < 1.5, (bpm, got)
        p = 60 / bpm
        assert _erro([t for t, _ in grid[1:-1]], p) < 0.03             # cada tempo no lugar
        assert _erro([t for t, b in grid[1:-1] if b], 4 * p) < 0.03    # o "1" no bumbo
        assert grid[0][0] < p and grid[-1][0] >= 40 - p                # cobre a música toda


def test_faixas_sem_partitura_ganham_linhas():
    import soundfile as sf
    from openjam.demo import demo_song, simulate_singer
    from openjam.importers import load_song
    d = tempfile.mkdtemp()
    os.environ["XDG_CACHE_HOME"] = os.path.join(d, "cache")
    sf.write(os.path.join(d, "Banda - Teste-vocals.wav"),
             simulate_singer(demo_song(bpm=120).voices[0])[: 30 * SR], SR)
    sf.write(os.path.join(d, "Banda - Teste-drums.wav"), bateria(120, dur=30, off=3.0), SR)
    s = load_song(d)
    assert s.beats, "sem linhas de tempo"
    bars = [t for t, b in s.beats if b]
    tocando = [t for t, _ in s.beats[:-1] if t >= 3.0]          # depois que a bateria entra
    assert len(tocando) > 40 and _erro(tocando, 0.5, off=3.0) < 0.03
    assert _erro([t for t in bars[:-1] if t >= 3.0], 2.0, off=3.0) < 0.03
    # segunda vez vem do cache
    again = load_song(d).beats
    assert len(again) == len(s.beats) and all(abs(a[0] - b[0]) < 1e-3 and a[1] == b[1]
                                              for a, b in zip(again, s.beats))


def metronomo(bpm, por_compasso, dur=30.0, inicio=2.3, acento="agudo"):
    x = np.zeros(int(dur * SR), np.float32)
    n = int(0.03 * SR); tt = np.arange(n) / SR
    t, k = inicio, 0
    while t < dur - 0.1:
        forte = k % por_compasso == 0
        f = 1500 if (forte and acento == "agudo") else 1000
        amp = 0.9 if (forte and acento == "forte") else 0.5
        if acento is None:
            f, amp = 1000, 0.5
        i = int(t * SR)
        x[i:i + n] += amp * np.sin(2 * np.pi * f * tt) * np.exp(-tt * 150)
        t += 60 / bpm; k += 1
    return x


def test_metronomo():
    from openjam.rhythm import detect_clicks
    for bpm, bar, ac in ((100, 3, "agudo"), (160, 4, "agudo"), (90, 6, "forte"), (120, 4, None)):
        grid, got, nb = detect_clicks(metronomo(bpm, bar, acento=ac), SR)
        p = 60 / bpm
        assert abs(got - bpm) < 0.5 and nb == bar, (bpm, bar, ac, got, nb)
        assert _erro([t for t, _ in grid], p, off=2.3) < 0.003       # tempos exatos
        bars = [t for t, b in grid if b]
        assert abs(bars[0] - 2.3) < 0.003 and _erro(bars, bar * p, off=2.3) < 0.003


def test_faixa_de_metronomo_do_moises():
    import soundfile as sf
    import pygame
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.demo import demo_song, simulate_singer
    from openjam.engine import AudioEngine
    from openjam.importers import load_song
    d = tempfile.mkdtemp()
    os.environ["XDG_CACHE_HOME"] = os.path.join(d, "cache")
    sf.write(os.path.join(d, "Banda - Teste-vocals.wav"),
             simulate_singer(demo_song(bpm=120).voices[0])[: 20 * SR], SR)
    sf.write(os.path.join(d, "Banda - Teste-drums.wav"), bateria(97, dur=20), SR)  # bateria "errada"
    sf.write(os.path.join(d, "Banda - Teste-click.wav"), metronomo(120, 3, dur=20, inicio=1.0), SR)
    s = load_song(d)
    click = [st for st in s.stems if st.kind == "metronomo"]
    assert len(click) == 1 and click[0].name == "Metrônomo"
    assert _erro([t for t, _ in s.beats], 0.5, off=1.0) < 0.003      # veio do clique, não da bateria
    assert _erro([t for t, b in s.beats if b], 1.5, off=1.0) < 0.003  # 3/4
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    app = App(s, FileInput(np.zeros(SR, np.float32), SR), engine=AudioEngine(SR, "null"))
    trk = next(t for t in app.engine.tracks if t.kind == "metronomo")
    assert trk.gain == 0.0                                            # começa mudo
    pygame.init(); app.init_display(headless=True)
    app.handle_key(pygame.K_m)
    assert trk.gain > 0
    app.engine.close()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
