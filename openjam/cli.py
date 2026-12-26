"""Opções da linha de comando. A ajuda e as mensagens do terminal são sempre em inglês; a
interface gráfica segue o idioma escolhido (i18n.py).

Cada opção tem o nome em inglês e o original em português (`--tuner` = `--afinador`): os dois
valem, e o código usa o nome em português (`a.afinador`).
"""
from __future__ import annotations

import argparse

EXAMPLES = """examples:
  openjam                                       menu: pick a student, an instrument and a song
  openjam song.gp5 --instrument guitar          open a song directly
  openjam song.mid --audio backing.mp3          score + recorded backing track
  openjam stems_folder/  |  openjam stems.zip   separate tracks (multitrack)
  openjam song.txt --duet --device 3            two singers, channels 1 and 2 of the interface
  openjam --exercise g-penta-la                 open an exercise (list: --exercises)
  openjam --tuner --instrument bass             tuner
  openjam --teacher                             Teacher Mode
  openjam --import week3.zip --student Ana      import an activity for a student
  openjam --receive ~/Downloads/entrega-*.html  add the students' home practice
  openjam --reports FOLDER --csv class.csv      summarize the reports of a class

From the source code use "python -m openjam" instead of "openjam".
The original Portuguese option names (--afinador, --importar...) keep working.
"""

INSTRUMENTS = {"voice": "voz", "guitar": "guitarra", "bass": "baixo", "keyboard": "teclado",
               "drums": "bateria"}
LEVELS = {"beginner": "iniciante", "intermediate": "intermediario", "advanced": "avancado"}


def _either(names: dict):
    """Aceita o valor em inglês ou em português e devolve o em português (o id interno)."""
    def conv(v: str) -> str:
        v = names.get(v.lower(), v.lower())
        if v not in names.values():
            raise argparse.ArgumentTypeError(f"choose one of: {', '.join(names)}")
        return v
    return conv


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="openjam", epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Music practice with real-time feedback: voice, guitar, bass, keyboard and drums")
    ap.add_argument("arquivo", nargs="?", metavar="FILE",
                    help="UltraStar .txt, MIDI, MusicXML/.mxl, Guitar Pro, WAV/MP3 (melody), or a "
                         "FOLDER/.zip of separate tracks")

    def opt(group, en: str, pt: str, **kw):
        names = [f"--{en}"] + ([f"--{pt}"] if pt != en else [])
        group.add_argument(*names, dest=pt.replace("-", "_"), **kw)

    g = ap.add_argument_group("window and language")
    opt(g, "language", "idioma", choices=["pt", "en", "es"],
        help="interface language (saved; in the program: F9 on the student screen)")
    opt(g, "windowed", "janela", action="store_true",
        help="open in a window this time instead of full screen (F11 switches and saves)")
    opt(g, "install-shortcut", "instalar-atalho", action="store_true",
        help="(Linux) add OpenJam to the applications menu, with its icon")
    opt(g, "remove-shortcut", "remover-atalho", action="store_true", help="(Linux) remove the shortcut")

    g = ap.add_argument_group("playing")
    opt(g, "library", "biblioteca", action="append", metavar="FOLDER", default=[],
        help="folder with songs for the menu (repeatable; also ~/Music/OpenJam and the "
             "OPENJAM_BIBLIOTECA variable)")
    opt(g, "demo", "demo", action="store_true", help="open the demo song, skipping the menu")
    opt(g, "exercise", "exercicio", metavar="ID", help="open an exercise directly (see --exercises)")
    opt(g, "exercises", "exercicios", action="store_true", help="list the exercises and their levels")
    opt(g, "instrument", "instrumento", type=_either(INSTRUMENTS), default="voz", metavar="NAME",
        help="voice, guitar, bass, keyboard or drums (default: voice)")
    opt(g, "level", "nivel", type=_either(LEVELS), metavar="NAME",
        help="scoring strictness: beginner, intermediate or advanced (default: the one saved in the menu)")
    opt(g, "voice", "voz", type=int, metavar="N",
        help="voice/part you will sing or play: 1, 2... (default: 1, or the first part of your instrument)")
    opt(g, "duet", "dueto", action="store_true", help="two singers, one per input channel")
    opt(g, "voice2", "voz2", type=int, default=2, metavar="N", help="second singer's voice (default: 2)")
    opt(g, "audio", "audio", metavar="FILE", help="backing track (mp3/ogg/wav)")
    opt(g, "lyrics", "letra", metavar="FILE", help="synced .lrc lyrics (default: the one next to the song)")
    opt(g, "transpose", "transpor", type=int, default=0, metavar="N", help="transpose by N semitones")
    opt(g, "tolerance", "tolerancia", type=float, metavar="CENTS",
        help="tuning tolerance in cents (default: from the level)")
    opt(g, "guide", "guia", choices=["0", "1", "2"],
        help="guide voice: 0 off, 1 your part only, 2 all (default: 1, or 0 with separate tracks)")
    opt(g, "info", "info", action="store_true", help="show the voices in the file and exit")

    g = ap.add_argument_group("audio and MIDI")
    opt(g, "devices", "dispositivos", action="store_true", help="list audio devices and exit")
    opt(g, "device", "dispositivo", metavar="NAME", help="input: number or part of the name (see --devices)")
    opt(g, "output", "saida", metavar="NAME", help="output: number or part of the name")
    opt(g, "channels", "canais", metavar="N[,N]",
        help="interface input channels: '1' (solo) or '1,2' (duet). Default: the one chosen in the menu (F8)")
    opt(g, "latency", "latencia", type=float, metavar="MS",
        help="latency compensation (default: the calibrated one, or 60)")
    opt(g, "calibrate", "calibrar", action="store_true", help="measure the latency and save it")
    opt(g, "tuner", "afinador", action="store_true", help="open the tuner (guitar, or --instrument bass)")
    opt(g, "record", "gravar", metavar="WAV", help="record the input to this WAV and exit")
    opt(g, "seconds", "segundos", type=float, default=20, metavar="S", help="recording length (default: 20)")
    opt(g, "analyze", "analisar", metavar="WAV",
        help="list the guitar (or bass) notes OpenJam hears in a recording")
    opt(g, "midi", "midi", metavar="PORT",
        help="MIDI input: part of the port name, or 'keyboard' to play on the computer keyboard")
    opt(g, "midi-ports", "portas-midi", action="store_true", help="list MIDI inputs and test each one")
    opt(g, "test-midi", "testar-midi", action="store_true", help="screen to find and test a MIDI device")
    opt(g, "mute", "sem-som", action="store_true", help="no guide or backing sound")
    opt(g, "simulate", "simular", metavar="WAV", help="use a WAV as if it were the microphone")
    opt(g, "simulate2", "simular2", metavar="WAV", help="(duet) WAV for singer 2")

    g = ap.add_argument_group("students")
    opt(g, "student", "perfil", metavar="NAME", help="go in as this student (created if new)")
    opt(g, "students", "perfis", action="store_true", help="list the students on this computer")
    opt(g, "code", "codigo", metavar="CODE", help="with --student: set the code given by the teacher")
    opt(g, "import", "importar", metavar="ZIP", help="import an activity, or openjam:ID (see --packs)")
    opt(g, "packs", "pacotes", action="store_true", help="list the OpenJam exercise packs")
    opt(g, "install-items", "instalar-itens", metavar="ZIP", help="install a pack of avatar items")

    g = ap.add_argument_group("teachers")
    opt(g, "teacher", "professor", action="store_true", help="open Teacher Mode directly")
    opt(g, "new-activity", "nova-atividade", nargs="?", const="", metavar="ZIP",
        help="create an activity by answering questions in the terminal")
    opt(g, "activity-template", "modelo-atividade", metavar="FOLDER", help="write a commented atividade.toml")
    opt(g, "pack-activity", "empacotar-atividade", metavar="FOLDER", help="check a folder and create the .zip")
    opt(g, "receive", "receber", nargs="+", metavar="REPORT",
        help="receive student reports (.html or folders) and update their profiles")
    opt(g, "reports", "entregas", metavar="FOLDER", help="summarize the reports in a folder")
    opt(g, "csv", "csv", metavar="FILE", help="with --reports: also write a spreadsheet")
    opt(g, "class", "turma", action="store_true", help="show the practice ranking of the week and month")
    return ap


# estes comandos só escrevem no terminal (não abrem janela): rodam inteiros em inglês
TEXT_ONLY = ("exercicios", "info", "dispositivos", "gravar", "analisar", "portas_midi", "perfis", "importar",
             "pacotes", "instalar_itens", "modelo_atividade", "empacotar_atividade", "receber",
             "entregas", "turma")


def text_only(a) -> bool:
    return any(getattr(a, k) for k in TEXT_ONLY) or a.nova_atividade is not None or \
        bool(a.codigo and not a.arquivo)
