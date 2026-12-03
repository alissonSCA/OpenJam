"""Renderiza a UI sem janela, com um cantor simulado. Uso: python tests/render_preview.py"""
import os, sys
os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pygame
from openjam.demo import demo_song, simulate_singer
from openjam.audio_io import FileInput
from openjam.app import App
from openjam.engine import AudioEngine

def render(times, voice=0, out="preview", wrong_every=7, octave=0, singer_voice=None, song=None,
           sig=None, skip=True, sig2=None, voice2=1):
    song = song or demo_song()
    sv = song.voices[voice if singer_voice is None else singer_voice]
    if sig is None:
        sig = simulate_singer(sv, wrong_every=wrong_every, octave=octave)
    app = App(song, FileInput(sig, 44100), latency=0.0, voice=voice,
              engine=AudioEngine(44100, "null"),
              second_input=FileInput(sig2, 44100) if sig2 is not None else None, voice2=voice2)
    app.init_display(headless=True)
    app.clock.running = True
    t, files = 0.0, []
    for T in sorted(times):
        if skip and T - t > 12:  # pula o começo para não simular minutos à toa
            t = T - 12
        while t < T:
            app.update(t); t += 1 / 60
        if T > song.duration: app.clock.running = False
        app.draw(T)
        f = f"{out}_{T:.0f}s.png"; pygame.image.save(app.screen, f); files.append(f)
    sc = app.scorers[voice]
    return files, sc.percent(), sc.total()[0]

if __name__ == "__main__":
    files, pct, pts = render([9.0, 26.0], out="exemplos/preview")
    print(files, f"{pct:.1f}% {pts:.0f} pts")
