"""Linha de comando do OpenJam.

Exemplos:
  python -m openjam                          # música demo (Ode à Alegria, 2 vozes)
  python -m openjam musica.txt               # UltraStar (karaokê)
  python -m openjam coral.musicxml --voz 2   # cantar a 2ª voz
  python -m openjam musica.mid --audio playback.mp3
  python -m openjam --dispositivos           # lista microfones
  python -m openjam --info arquivo.mxl       # só mostra as vozes encontradas
"""
from __future__ import annotations

import argparse
import os
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="openjam", description="Treino de canto com afinação em tempo real")
    ap.add_argument("arquivo", nargs="?", help="UltraStar .txt, MIDI, MusicXML/.mxl ou WAV/MP3 (melodia)")
    ap.add_argument("--audio", help="arquivo de acompanhamento (mp3/ogg/wav)")
    ap.add_argument("--voz", type=int, default=1, help="voz que você vai cantar (1, 2, ...)")
    ap.add_argument("--latencia", type=float, default=60, help="compensação de latência em ms (padrão 60)")
    ap.add_argument("--tolerancia", type=float, default=50, help="tolerância de afinação em cents (padrão 50)")
    ap.add_argument("--transpor", type=int, default=0, help="transpor a música em semitons")
    ap.add_argument("--dispositivo", help="microfone (número ou nome; ver --dispositivos)")
    ap.add_argument("--dispositivos", action="store_true", help="lista dispositivos de áudio e sai")
    ap.add_argument("--info", action="store_true", help="mostra as vozes do arquivo e sai")
    ap.add_argument("--simular", metavar="WAV", help="usa um WAV como se fosse o microfone")
    ap.add_argument("--sem-som", action="store_true", help="não toca guia nem acompanhamento")
    ap.add_argument("--guia", choices=["0", "1", "2"], default="1",
                    help="voz-guia: 0 desligada, 1 só sua voz, 2 todas")
    a = ap.parse_args(argv)

    if a.dispositivos:
        import sounddevice as sd
        print(sd.query_devices())
        return 0

    from .demo import demo_song
    from .importers import load_song

    song = load_song(a.arquivo, a.audio) if a.arquivo else demo_song()
    if a.transpor:
        song.transpose(a.transpor)
    print(song.summary())
    if a.info:
        return 0

    sr = 44100
    if a.simular:
        from .audio_io import FileInput
        from .importers.audio import read_audio
        sig, sr = read_audio(a.simular)
        inp = FileInput(sig, sr)
        latency = 0.0
    else:
        try:
            from .audio_io import MicInput
        except OSError as e:
            print("Erro ao acessar o áudio (PortAudio):", e)
            return 1
        dev = a.dispositivo
        if dev is not None and dev.isdigit():
            dev = int(dev)
        inp = MicInput(sr, device=dev)
        latency = a.latencia / 1000.0

    from .app import App
    app = App(song, inp, sample_rate=sr, latency=latency, voice=a.voz - 1,
              guide_mode=int(a.guia), sound=not a.sem_som, tolerance=a.tolerancia)
    app.transpose = a.transpor
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
