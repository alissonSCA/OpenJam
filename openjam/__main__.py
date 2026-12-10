"""Linha de comando do OpenJam.

Exemplos:
  python -m openjam                          # menu: escolher instrumento e música (com busca)
  python -m openjam --biblioteca ~/Karaoke   # idem, procurando músicas também nessa pasta
  python -m openjam --demo                   # música demo direto (Ode à Alegria, 2 vozes)
  python -m openjam musica.txt               # UltraStar (karaokê)
  python -m openjam coral.musicxml --voz 2   # cantar a 2ª voz
  python -m openjam musica.mid --audio playback.mp3
  python -m openjam pasta_de_faixas/           # faixas separadas (multitrack)
  python -m openjam faixas.zip --voz 2         # zip com as faixas
  python -m openjam --dispositivos           # lista microfones
  python -m openjam musica.txt --dueto --dispositivo 3   # dueto: canal 1 e 2 da interface
  python -m openjam --info arquivo.mxl       # só mostra as vozes encontradas
"""
from __future__ import annotations

import argparse
import os
import sys


def _log_if_no_terminal() -> None:
    """Aberto pelo ícone do menu não há terminal: as mensagens (e erros) vão para
    ~/.cache/openjam/openjam.log, recriado a cada execução."""
    if sys.stderr is not None and sys.stderr.isatty():
        return
    try:
        d = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "openjam")
        os.makedirs(d, exist_ok=True)
        f = open(os.path.join(d, "openjam.log"), "w", buffering=1, encoding="utf-8")
        sys.stdout = sys.stderr = f
    except OSError:
        pass


def main(argv=None):
    if argv is None and os.environ.get("OPENJAM_LOG", "1") != "0":
        _log_if_no_terminal()
    ap = argparse.ArgumentParser(prog="openjam", description="Treino de canto com afinação em tempo real")
    ap.add_argument("arquivo", nargs="?",
                    help="UltraStar .txt, MIDI, MusicXML/.mxl, WAV/MP3 (melodia) ou PASTA/.zip de faixas separadas")
    ap.add_argument("--biblioteca", action="append", metavar="PASTA", default=[],
                    help="pasta com músicas para o menu (pode repetir; também: ~/Músicas/OpenJam "
                         "e a variável OPENJAM_BIBLIOTECA)")
    ap.add_argument("--instalar-atalho", action="store_true",
                    help="(Linux) cria o atalho do OpenJam no menu de aplicativos, com o ícone")
    ap.add_argument("--remover-atalho", action="store_true", help="(Linux) remove o atalho")
    ap.add_argument("--demo", action="store_true", help="abre a música demo direto, sem o menu")
    ap.add_argument("--audio", help="arquivo de acompanhamento (mp3/ogg/wav)")
    ap.add_argument("--letra", help="letra sincronizada .lrc (senão procura ao lado da música)")
    ap.add_argument("--voz", type=int, default=1, help="voz que você (ou o cantor 1) vai cantar (1, 2, ...)")
    ap.add_argument("--dueto", action="store_true",
                    help="dois cantores, cada um num canal da interface de áudio")
    ap.add_argument("--voz2", type=int, default=2, help="voz do cantor 2 no dueto (padrão 2)")
    ap.add_argument("--canais", default="1,2",
                    help="canais de entrada da interface: '1' (solo) ou '1,2' (dueto). Padrão 1,2")
    ap.add_argument("--latencia", type=float, default=60, help="compensação de latência em ms (padrão 60)")
    ap.add_argument("--tolerancia", type=float, default=50, help="tolerância de afinação em cents (padrão 50)")
    ap.add_argument("--transpor", type=int, default=0, help="transpor a música em semitons")
    ap.add_argument("--dispositivo", help="microfone (número ou nome; ver --dispositivos)")
    ap.add_argument("--dispositivos", action="store_true", help="lista dispositivos de áudio e sai")
    ap.add_argument("--info", action="store_true", help="mostra as vozes do arquivo e sai")
    ap.add_argument("--simular", metavar="WAV", help="usa um WAV como se fosse o microfone")
    ap.add_argument("--simular2", metavar="WAV", help="(dueto) WAV para o cantor 2")
    ap.add_argument("--sem-som", action="store_true", help="não toca guia nem acompanhamento")
    ap.add_argument("--guia", choices=["0", "1", "2"], default=None,
                    help="voz-guia: 0 desligada, 1 só sua voz, 2 todas "
                         "(padrão: 1, ou 0 se houver faixas separadas)")
    ap.add_argument("--saida", help="dispositivo de saída de áudio (número ou nome)")
    a = ap.parse_args(argv)

    if a.instalar_atalho or a.remover_atalho:
        from . import desktop
        if a.remover_atalho:
            gone = desktop.uninstall()
            print("Removido: " + ", ".join(gone) if gone else "Não havia atalho instalado.")
        else:
            extra = " ".join(f'--biblioteca "{os.path.abspath(os.path.expanduser(b))}"'
                             for b in a.biblioteca)
            print(f"Atalho criado: {desktop.install(extra)}")
            print("O OpenJam agora aparece no menu de aplicativos, com o ícone.")
        return 0

    if a.dispositivos:
        import sounddevice as sd
        print(sd.query_devices())
        return 0

    from .demo import demo_song
    from .importers import load_song

    if not a.arquivo and not a.demo and not a.info:
        return _menu(a)

    song = load_song(a.arquivo, a.audio, a.letra) if a.arquivo else demo_song()
    if a.transpor:
        song.transpose(a.transpor)
    print(song.summary())
    if song.lyrics:
        print(f"Letra: {len(song.lyrics)} linhas sincronizadas (.lrc)")
    if a.info:
        return 0
    try:
        app = _make_app(a, song)
    except RuntimeError as e:
        print(e); return 1
    app.run()
    return 0


def _open_inputs(a):
    """Abre o(s) microfone(s) — ou os WAVs de --simular. Devolve (inp, inp2, sr, latência).
    Levanta RuntimeError com uma mensagem amigável se não conseguir."""
    sr = 44100
    inp2 = None
    try:
        canais = [int(c) - 1 for c in a.canais.split(",") if c.strip()]
    except ValueError:
        raise RuntimeError("--canais deve ser algo como 1 ou 1,2")
    if not a.dueto:
        canais = canais[:1]
    elif len(canais) < 2:
        canais = [canais[0], canais[0] + 1]
    if a.simular:
        from .audio_io import FileInput
        from .importers.audio import read_audio
        sig, sr = read_audio(a.simular)
        inp = FileInput(sig, sr)
        if a.dueto:
            sig2, _ = read_audio(a.simular2) if a.simular2 else (sig, sr)
            inp2 = FileInput(sig2, sr)
        return inp, inp2, sr, 0.0
    try:
        from .audio_io import MicInput
    except OSError as e:
        raise RuntimeError(f"Erro ao acessar o áudio (PortAudio): {e}")
    dev = a.dispositivo
    if dev is not None and dev.isdigit():
        dev = int(dev)
    mic = MicInput(sr, device=dev, channels=tuple(canais))
    if a.dueto:
        inp, inp2 = mic.channel(canais[0]), mic.channel(canais[1])
        print(f"Dueto: cantor 1 no canal {canais[0] + 1}, cantor 2 no canal {canais[1] + 1}")
    else:
        inp = mic.channel(canais[0]) if canais[0] != 0 else mic
    return inp, inp2, sr, a.latencia / 1000.0


def _make_app(a, song):
    from .app import App
    from .engine import AudioEngine
    inp, inp2, sr, latency = _open_inputs(a)
    out = a.saida
    if out is not None and out.isdigit():
        out = int(out)
    engine = AudioEngine(sr, "null" if a.sem_som else "sounddevice", device=out)
    if song.stems:
        print("Carregando faixas...")
    app = App(song, inp, sample_rate=sr, latency=latency, voice=a.voz - 1,
              guide_mode=None if a.guia is None else int(a.guia),
              tolerance=a.tolerancia, engine=engine,
              second_input=inp2, voice2=a.voz2 - 1)
    app.transpose = a.transpor
    return app


def _menu(a) -> int:
    """Menu inicial → música → volta ao menu (ESC), até fechar a janela."""
    import pygame

    from .app import H, W, set_window_icon
    from .demo import demo_song
    from .importers import load_song
    from .library import default_dirs, scan
    from .menu import Menu

    from . import desktop
    if desktop.needs_shortcut():
        print("Dica: para o ícone aparecer na dock (Wayland), rode uma vez: "
              "python -m openjam --instalar-atalho")
    dirs = default_dirs(a.biblioteca)
    menu = Menu(scan(dirs), dirs, rescan=lambda: scan(dirs))
    pygame.init()
    try:
        pygame.mixer.quit()   # o som sai pelo AudioEngine
    except pygame.error:
        pass
    set_window_icon()
    screen = pygame.display.set_mode((W, H))
    try:
        while True:
            entry = menu.run(screen)
            if entry is None:
                return 0
            menu.draw(screen, loading=f"Carregando “{entry.title}”…")
            pygame.display.flip()
            pygame.event.pump()
            try:
                song = load_song(entry.path, a.audio, a.letra) if entry.path else demo_song()
                if a.transpor:
                    song.transpose(a.transpor)
                print(song.summary())
                app = _make_app(a, song)
            except Exception as e:  # arquivo ruim, microfone ocupado...
                menu.error = f"Não consegui abrir “{entry.title}”: {e}"
                print(menu.error)
                continue
            if app.run(standalone=False):   # janela fechada: sai de vez
                return 0
            screen = pygame.display.get_surface()
    finally:
        pygame.quit()

if __name__ == "__main__":
    sys.exit(main())
