"""Entrada do programa: `python -m openjam` (as opções estão em cli.py; veja --help)."""
from __future__ import annotations

import os
import sys

from .cli import parser, text_only
from .i18n import tt, using


def main(argv=None):
    a = parser().parse_args(argv)
    if a.midi == "keyboard":
        a.midi = "teclado"
    if a.idioma:
        from .i18n import set_language
        set_language(a.idioma)
    if text_only(a):
        with using("en"):
            return _run(a)
    return _run(a)


def _run(a) -> int:
    if a.janela:
        from . import display
        display.force_windowed = True

    if a.receber:
        from .activities import ActivityError, _report_files, receive
        st = _choose_profile(None, quiet=True)
        if st is None:
            return 1
        files = []
        for p in a.receber:
            files += _report_files(p) if os.path.isdir(p) else [p]
        bad = 0
        for f in files:
            try:
                print("✔", receive(f, st)[1])
            except ActivityError as e:
                bad += 1
                print(f"✗ {os.path.basename(f)}: {e}")
        return 1 if bad and bad == len(files) else 0
    if a.turma:
        from .class_screen import ranking
        from .store import fmt_code
        st = _choose_profile(None, quiet=True)
        if st is None:
            return 1
        for period, title in (("semana", "This week"), ("mes", "This month")):
            print(f"{title}:")
            for i, (p, sec) in enumerate(ranking(st, period=period), 1):
                s_ = st.streak(p.id)
                goal = f" / goal {p.weekly_goal}" if p.weekly_goal and period == "semana" else ""
                print(f"  {i:2d}. {p.name:24s} {fmt_code(p.code)}  {int(sec // 60):4d} min{goal}"
                      f"  streak {s_.days}")
        return 0
    if a.pacotes:
        from .activities import builtin_packs
        for p in builtin_packs():
            print(f"  openjam:{p['key']:24s} {p['titulo']} ({len(p['ids'])} exercises)")
        return 0
    if a.instalar_itens:
        from . import avatar as AV
        try:
            name, n = AV.install_pack(a.instalar_itens)
        except AV.AvatarError as e:
            print(f"Not installed: {e}"); return 1
        print(f"Avatar items installed: {name} ({n} items). Press F2 on the student screen.")
        return 0

    if a.nova_atividade is not None:
        from .activities import interactive_new
        try:
            interactive_new(a.nova_atividade or None)
        except (KeyboardInterrupt, EOFError):
            print("\nCanceled.")
            return 1
        return 0
    if a.modelo_atividade:
        from .activities import ActivityError, write_template
        try:
            path = write_template(a.modelo_atividade)
        except ActivityError as e:
            print(e); return 1
        print(f"Template written to {path}. Edit it, put the files (PDFs, scores) in the folder and "
              f"run: python -m openjam --pack-activity {a.modelo_atividade}")
        return 0
    if a.empacotar_atividade:
        from .activities import ActivityError, pack
        try:
            path, act = pack(a.empacotar_atividade)
        except ActivityError as e:
            print("The activity has problems:\n" + "\n".join("  - " + l for l in
                                                           str(e).splitlines()))
            return 1
        print(f"Done: {path}  ({act.title}, {len(act.items)} items). Send this file to your "
              f"students.")
        return 0
    if a.entregas:
        from .activities import summarize_reports
        print(summarize_reports(a.entregas, a.csv))
        return 0
    if a.perfis:
        from . import store as _st
        ps = _st.get().profiles()
        print("\n".join(f"  {p.name}" for p in ps) if ps else "No students yet.")
        return 0
    if a.perfil or a.importar:
        st = _choose_profile(a.perfil)
        if st is None:
            return 1
        if a.codigo:
            from .store import fmt_code
            try:
                c = st.set_code(st.current.id, a.codigo)
            except ValueError as e:
                print(e); return 1
            print(f"Code for {st.current.name}: {fmt_code(c)}")
            if not a.importar and not a.arquivo:
                return 0
        if a.importar:
            from .activities import ActivityError, import_zip
            try:
                act = import_zip(a.importar, st)
            except ActivityError as e:
                print("Could not import:\n" + "\n".join("  - " + l for l in
                                                            str(e).splitlines()))
                return 1
            print(f"Activity “{act.title}” imported for {st.current.name} "
                  f"({len(act.items)} items). It shows up in the Study tab.")
            return 0

    if a.instalar_atalho or a.remover_atalho:
        from . import desktop
        if a.remover_atalho:
            gone = desktop.uninstall()
            print("Removed: " + ", ".join(gone) if gone else "No shortcut was installed.")
        else:
            extra = " ".join(f'--biblioteca "{os.path.abspath(os.path.expanduser(b))}"'
                             for b in a.biblioteca)
            print(f"Shortcut created: {desktop.install(extra)}")
            print("OpenJam now shows up in the applications menu, with its icon.")
        return 0

    if a.exercicios:
        from .exercises import describe_all
        print(describe_all())
        return 0

    if a.portas_midi:
        from .midi_in import describe_devices, list_ports, open_port
        print("MIDI devices reported by the system (no., type, name, [interface]):")
        print("\n".join("  " + d for d in describe_devices()) or "  (none)")
        ports = list_ports()
        if not ports:
            print("No MIDI input found (use --midi keyboard to play on the computer keyboard)")
        for p in ports:                       # testa abrir cada entrada
            try:
                open_port(p).stop()
                print(f"  ✔ opens: {p}")
            except Exception as e:
                print(f"  ✘ does not open: {p} — {type(e).__name__}: {e}")
        return 0

    if a.testar_midi:
        _midi_screen(a, None, a.instrumento if a.instrumento in ("teclado", "bateria") else "teclado")
        return 0

    if a.dispositivos:
        import sounddevice as sd
        print(sd.query_devices())
        return 0

    if a.analisar:
        from .guitar import analyze_guitar, profile_for, report
        from .importers.audio import read_audio
        sig, sr = read_audio(a.analisar)
        prof = profile_for("baixo" if a.instrumento == "baixo" else "guitarra")
        print(report(analyze_guitar(sig, sr, profile=prof), prof))
        return 0

    if a.gravar:
        from .record import record
        try:
            dev, chans = _input_choice(a)
            canal = int(chans.split(",")[0]) - 1
        except ValueError:
            print("--channels must be something like 1 or 2"); return 1
        except RuntimeError as e:
            print(e); return 1
        try:
            record(a.gravar, a.segundos, device=dev, channel=canal)
        except Exception as e:   # PortAudio ausente, dispositivo/canal inexistente...
            print(f"Could not record: {e}\nList the devices with --devices.")
            return 1
        return 0

    if a.calibrar:
        from .calibrate import run_calibration
        try:
            inp, _, sr, _ = _open_inputs(a, solo=True)
        except RuntimeError as e:
            print(e); return 1
        _, lat = run_calibration(inp, sr, engine=_engine(a, sr), instrument=a.instrumento)
        print(f"Latency saved: {lat * 1000:.0f} ms" if lat is not None else "Nothing saved.")
        return 0

    if a.afinador:
        from .tuner import run_tuner
        try:
            inp, _, sr, _ = _open_inputs(a, solo=True)
        except RuntimeError as e:
            print(e); return 1
        run_tuner(inp, sr, instrument="baixo" if a.instrumento == "baixo" else "guitarra")
        return 0

    from .importers import load_song

    if not a.arquivo and not a.demo and not a.info and not a.exercicio:
        return _menu(a)

    from .session import Play, attach, flush_practice
    play = None
    if a.exercicio:
        from .exercises import find
        ex = find(a.exercicio)
        if ex is None:
            print(f"Unknown exercise: {a.exercicio}. See the list with --exercises.")
            return 1
        a.instrumento = ex.instrument
        song = ex.build()
        base = "ex:" + ex.id
    else:
        song = load_song(a.arquivo, a.audio, a.letra) if a.arquivo else _demo(a.instrumento)
        base = None
    if a.transpor:
        song.transpose(a.transpor)
    _print_summary(song)
    if song.lyrics:
        print(f"Lyrics: {len(song.lyrics)} synced lines (.lrc)")
    if a.info:
        return 0
    try:
        app = _make_app(a, song)
    except RuntimeError as e:
        print(e); return 1
    st = None
    if not a.simular:                       # simulação não conta recorde nem prática
        st = _choose_profile(a.perfil, quiet=True)
    if st is not None:
        if base is None:
            base = st.content_key(a.arquivo) if a.arquivo else f"demo:{a.instrumento}"
        play = Play(song, a.instrumento, _level(a), base, title=song.title)
        attach(app, play, st)
    try:
        app.run()
    finally:
        if play is not None:
            flush_practice(app, play, st)
    return 0


def _print_summary(song) -> None:
    with using("en"):                    # o terminal é sempre em inglês
        print(song.summary())


def _choose_profile(name=None, quiet: bool = False):
    """Abre os dados locais e escolhe o aluno: `name` (cria se não existir) ou o último
    que usou o programa. Na 1ª vez, as preferências antigas viram o aluno "Padrão"."""
    from . import settings
    from . import store as _st
    try:
        st = _st.get()
        st.ensure_default(settings.load())
        if name:
            p = st.find_profile(name)
            if p is None:
                p = st.create_profile(name)
                if not quiet:
                    print(f"New student: {p.name}")
        else:
            p = st.last_used()
        st.use(p.id)
        return st
    except Exception as e:          # disco cheio, sem permissão…: o programa segue sem perfis
        print("Warning: no student profiles in this session:", e)
        return None


def _demo(instrument: str):
    if instrument == "teclado":
        from .keyboard import keyboard_demo_song
        return keyboard_demo_song()
    if instrument == "bateria":
        from .drums import drum_demo_song
        return drum_demo_song()
    if instrument == "guitarra":
        from .guitar import guitar_demo_song
        return guitar_demo_song()
    if instrument == "baixo":
        from .guitar import bass_demo_song
        return bass_demo_song()
    from .demo import demo_song
    return demo_song()


def _device(dev):
    """Número curto (até 3 dígitos) = índice do dispositivo; o resto é parte do nome
    (ex.: o número de série `4250323033333313` que aparece no nome do PipeWire)."""
    return int(dev) if dev is not None and dev.isdigit() and len(dev) <= 3 else dev


def _default_voice(a, song) -> int:
    """--voz dado → ele; guitarra/baixo → a 1ª trilha marcada como esse instrumento;
    senão a 1ª."""
    if a.voz is not None:
        return a.voz
    inst = getattr(a, "instrumento", "voz")
    if inst in ("guitarra", "baixo", "teclado", "bateria"):
        for i, v in enumerate(song.voices):
            if v.instrument == inst:
                return i + 1
    return 1


def _input_choice(a):
    """(dispositivo, "canais") a usar: --dispositivo/--canais > a entrada escolhida no menu
    (F8, salva por nome) > o padrão do sistema, canal 1 (dueto: 1,2)."""
    from .input_screen import saved
    dev, chans = _device(a.dispositivo), a.canais
    if dev is None or chans is None:
        c = saved()
        if dev is None and c.get("name"):
            from .audio_io import resolve_input
            dev = resolve_input(c["name"], c.get("hostapi", ""))
            if dev is None:
                raise RuntimeError(tt("A entrada escolhida (“{0}”) não está ligada. Ligue a "
                                       "interface ou escolha outra entrada no menu (F8).", c['name']))
        if chans is None:
            ch = int(c.get("channel", 1)) if (c.get("name") and a.dispositivo is None) else 1
            chans = f"{ch},{ch + 1}" if a.dueto else str(ch)
    return dev, chans


def _open_inputs(a, solo: bool = False):
    """Abre o(s) microfone(s) — ou os WAVs de --simular. Devolve (inp, inp2, sr, latência).
    Levanta RuntimeError com uma mensagem amigável se não conseguir."""
    sr = 44100
    inp2 = None
    dev, chans = (None, a.canais or "1,2") if a.simular else _input_choice(a)
    try:
        canais = [int(c) - 1 for c in chans.split(",") if c.strip()]
    except ValueError:
        raise RuntimeError(tt("--canais deve ser algo como 1 ou 1,2"))
    if not a.dueto or solo:
        canais = canais[:1]
    elif len(canais) < 2:
        canais = [canais[0], canais[0] + 1]
    if a.simular:
        from .audio_io import FileInput
        from .importers.audio import read_audio
        sig, sr = read_audio(a.simular)
        inp = FileInput(sig, sr)
        if a.dueto and not solo:
            sig2, _ = read_audio(a.simular2) if a.simular2 else (sig, sr)
            inp2 = FileInput(sig2, sr)
        return inp, inp2, sr, 0.0
    try:
        from .audio_io import MicInput
    except OSError as e:
        raise RuntimeError(tt("Erro ao acessar o áudio (PortAudio): {0}", e))
    mic = MicInput(sr, device=dev, channels=tuple(canais))
    if a.dueto and not solo:
        inp, inp2 = mic.channel(canais[0]), mic.channel(canais[1])
        print(f"Duet: singer 1 on channel {canais[0] + 1}, singer 2 on channel {canais[1] + 1}")
    else:
        inp = mic.channel(canais[0]) if canais[0] != 0 else mic
    return inp, inp2, sr, _latency_ms(a) / 1000.0


def _latency_ms(a, instrument=None) -> float:
    """--latencia > a calibrada para o instrumento > 60 ms."""
    if a.latencia is not None:
        return a.latencia
    from . import settings
    return float(settings.get(settings.latency_key(instrument or a.instrumento), 60))


def _level(a) -> str:
    from . import settings
    from .scoring import DEFAULT_LEVEL, LEVELS
    lvl = a.nivel or settings.get("nivel", DEFAULT_LEVEL)
    return lvl if lvl in LEVELS else DEFAULT_LEVEL


def _engine(a, sr):
    from .engine import AudioEngine
    out = _device(a.saida)
    return AudioEngine(sr, "null" if a.sem_som else "sounddevice", device=out)


def _make_app(a, song, instrument=None, level=None, voice=None):
    from .app import App
    from .midi_views import MIDI_INSTRUMENTS
    if (instrument or a.instrumento) in MIDI_INSTRUMENTS:
        return _make_midi_app(a, song, instrument or a.instrumento, level, voice)
    inp, inp2, sr, latency = _open_inputs(a)
    engine = _engine(a, sr)
    if song.stems:
        print("Loading tracks...")
    instrument = instrument or a.instrumento
    a.instrumento = instrument
    latency = _latency_ms(a, instrument) / 1000.0 if not a.simular else latency
    v = voice if voice is not None and a.voz is None else _default_voice(a, song) - 1
    app = App(song, inp, sample_rate=sr, latency=latency, voice=v,
              guide_mode=None if a.guia is None else int(a.guia),
              tolerance=a.tolerancia, engine=engine, level=level or _level(a),
              second_input=inp2, voice2=a.voz2 - 1, instrument=instrument)
    app.transpose = a.transpor
    return app


def _make_midi_app(a, song, instrument, level=None, voice=None):
    """Teclado/bateria: a entrada é MIDI (ou o teclado do computador), não áudio."""
    from .app import App
    from .midi_in import open_input
    sr = 44100
    inp = open_input(instrument, a.midi)
    print(f"MIDI input: {inp.name}")
    a.instrumento = instrument
    # a latência MIDI é só a da saída de som (o que você ouve): 0 por padrão, ou a calibrada
    latency = (a.latencia / 1000.0 if a.latencia is not None else
               _latency_ms(a, instrument) / 1000.0 if _calibrated(instrument) else 0.0)
    v = voice if voice is not None and a.voz is None else _default_voice(a, song) - 1
    app = App(song, inp, sample_rate=sr, latency=latency, voice=v,
              guide_mode=None if a.guia is None else int(a.guia),
              tolerance=a.tolerancia, engine=_engine(a, sr), level=level or _level(a),
              instrument=instrument)
    app.transpose = a.transpor
    if getattr(inp, "computer", False):
        app.notify(tt("Sem instrumento MIDI: toque no teclado do computador ")
                   + (tt("(Z bumbo, X caixa, C chimbal…)") if instrument == "bateria"
                      else tt("(A W S E D… · Z/X oitava)")), 6)
    return app


def _midi_screen(a, screen, instrument: str):
    """Tela "Dispositivos MIDI" (com som, se der: S toca o que chega pela porta)."""
    from .midi_screen import run_midi_screen
    try:
        engine = _engine(a, 44100)
    except Exception:
        engine = None
    try:
        return run_midi_screen(screen, instrument, engine)
    finally:
        if engine is not None:
            engine.close()


def _teacher_actions(a) -> dict:
    """O que o Modo Professor usa e depende do áudio e da linha de comando (ver teacher.py)."""
    def with_input(fn):
        def run(screen, instrument):
            try:
                inp, _, sr, _ = _open_inputs(a, solo=True)
            except Exception as e:            # microfone ocupado, sem PortAudio…
                return str(e)
            return fn(inp, sr, instrument)
        return run

    def tuner(inp, sr, instrument):
        from .tuner import run_tuner
        return "quit" if run_tuner(inp, sr, standalone=False, instrument=instrument) else None

    def latency(inp, sr, instrument):
        from .calibrate import run_calibration
        closed, lat = run_calibration(inp, sr, engine=_engine(a, sr), instrument=instrument,
                                      standalone=False)
        return "quit" if closed else tt("Latência salva: {0:.0f} ms", lat * 1000) if lat is not None else None

    def pick_input(screen, _instrument):
        from .input_screen import run_input_picker, short_label
        got = run_input_picker(screen, 44100)
        return got if got == "quit" else tt("Entrada: {0}", short_label(got)) if got else None

    def midi(screen, instrument):
        got = _midi_screen(a, screen, instrument)
        return got if got in ("quit", None) else tt("Entrada MIDI: {0}", got)

    def mic(screen, _instrument):
        from .input_screen import short_label
        from .mic_test import MicTest
        from .ui import run_screen
        src, err, sr = None, "", 44100
        try:
            src, _, sr, _ = _open_inputs(a, solo=True)
        except Exception as e:
            err = str(e)
        try:
            got = run_screen(screen, MicTest(src, sr, err, short_label()))
        finally:
            m = getattr(src, "mic", None)     # um canal: quem fecha o aparelho é a MicInput
            if m is not None:
                m.stop()
        return "quit" if got == "quit" else None

    def drill(screen, d):
        return _drill(a, screen, d)

    return {"treino": drill, "afinador": with_input(tuner), "calibrar": with_input(latency), "entrada": pick_input,
            "midi": midi, "microfone": mic, "motor": lambda: _engine(a, 44100)}


def _drill(a, screen, drill, play=None, store=None):
    """Treino de acordes. Devolve "quit" (fechou a janela), uma mensagem de erro ou None. Com
    `play`, o resultado e a prática ficam no perfil do aluno."""
    import time

    from .drill_screen import DrillScreen
    from .session import attach, flush_practice
    from .ui import run_screen
    sr, clock = 44100, time.perf_counter
    try:
        if drill.instrument == "teclado":
            from .midi_in import open_input
            src = open_input("teclado", a.midi)
        else:
            src, _, sr, _ = _open_inputs(a, solo=True)
        engine = _engine(a, sr) if play is not None else None
    except Exception as e:                    # sem PortAudio, microfone ocupado…
        return str(e)
    if a.simular:                             # o WAV começa quando o treino abre
        t0 = time.perf_counter()
        clock = lambda: time.perf_counter() - t0      # noqa: E731
    view = DrillScreen(drill, src, sr, play.title if play else "", engine, clock)
    if getattr(src, "computer", False):
        view.notify(tt("Sem instrumento MIDI: toque no teclado do computador ") + tt("(A W S E D… · Z/X oitava)"), 6)
    save = play is not None and not a.simular
    if save:
        attach(view, play, store)
    try:
        got = run_screen(screen, view, fps=60)
    finally:
        if save:
            flush_practice(view, play, store)
    return "quit" if got == "quit" else None


def _calibrated(instrument: str) -> bool:
    from . import settings
    return settings.get(settings.latency_key(instrument)) is not None


def _menu(a) -> int:
    """Menu inicial → música → volta ao menu (ESC), até fechar a janela."""
    import pygame

    from . import display
    from .app import set_window_icon
    from .importers import load_song
    from .library import default_dirs, scan
    from .menu import Menu

    from . import desktop
    if desktop.needs_shortcut():
        print("Tip: to get the icon in the dock (Wayland), run once: "
              "python -m openjam --install-shortcut")
    from .profile_screen import ProfileScreen
    from .session import Play, attach, flush_practice, prepare
    dirs = default_dirs(a.biblioteca)
    entries = scan(dirs)
    st = _choose_profile(a.perfil)
    pygame.init()
    try:
        pygame.mixer.quit()   # o som sai pelo AudioEngine
    except pygame.error:
        pass
    set_window_icon()
    screen = display.open_window()

    def pick_profile(teacher: bool = False) -> bool:
        """Tela "Quem vai estudar?" (e, a partir dela, o Modo Professor). False = fechou."""
        from .teacher import enter_teacher
        while True:
            cur = st.current.id if st.current else None
            direct, teacher = teacher, False
            got = "professor" if direct else ProfileScreen(st, cur).run(screen)
            if got != "professor":
                return got is not None
            if enter_teacher(screen, st, _teacher_actions(a), direct) == "quit":
                return False

    if st is not None and (a.professor or not a.perfil) and not pick_profile(a.professor):
        return 0

    def new_menu():
        return Menu(entries, dirs, rescan=lambda: scan(dirs), store=st)
    menu = new_menu()
    try:
        while True:
            entry = menu.run(screen)
            if entry is None:
                return 0
            if entry == "trocar_aluno":
                if not pick_profile():
                    return 0
                entries = menu.all
                menu = new_menu()        # nível, aba e atividades são do aluno novo
                continue
            if entry == "calibrar":
                from .calibrate import run_calibration
                try:
                    inp, _, sr, _ = _open_inputs(a, solo=True)
                except RuntimeError as e:
                    menu.error = str(e); continue
                closed, lat = run_calibration(inp, sr, engine=_engine(a, sr),
                                              instrument=menu.instrument_id, standalone=False)
                if lat is not None:
                    menu.notify(tt("Latência salva: {0:.0f} ms", lat * 1000))
                if closed:
                    return 0
                screen = pygame.display.get_surface()
                continue
            if entry == "entrada" and menu.instrument_id in ("teclado", "bateria"):
                got = _midi_screen(a, screen, menu.instrument_id)
                if got == "quit":
                    return 0
                if got:
                    menu.notify(tt("Entrada MIDI: {0}", got))
                continue
            if entry == "entrada":
                from .input_screen import run_input_picker, short_label
                got = run_input_picker(screen, 44100)
                if got == "quit":
                    return 0
                if isinstance(got, dict):
                    menu.notify(tt("Entrada: {0}", short_label(got)))
                    if a.dispositivo or a.canais:
                        menu.notify(tt("Entrada salva (nesta vez vale o "
                                       "--dispositivo/--canais)"))
                continue
            if entry == "afinador":
                from .tuner import run_tuner
                try:
                    inp, _, sr, _ = _open_inputs(a, solo=True)
                except RuntimeError as e:
                    menu.error = str(e); continue
                if run_tuner(inp, sr, standalone=False, instrument=menu.instrument_id):
                    return 0
                screen = pygame.display.get_surface()
                continue
            if getattr(entry, "drill", None) is not None:        # treino de acordes
                base, var = entry.record_key(st)
                got = _drill(a, screen, entry.drill,
                             Play(None, entry.instrument, entry.level or a.nivel or menu.level, base, var,
                                  entry.title), st)
                if got == "quit":
                    return 0
                if got:
                    menu.error = got
                continue
            try:
                level = a.nivel or menu.level
                # carregar (faixas, análise de gravações) numa thread: a janela segue viva
                play = menu.busy(tt("Carregando “{0}”…", entry.title),
                                 lambda: prepare(entry, menu.instrument_id, level, st, a.audio,
                                                 a.letra, demo=_demo), screen)
                if menu.closed:
                    return 0
                song = play.song
                if a.transpor:
                    song.transpose(a.transpor)
                _print_summary(song)
                app = _make_app(a, song, play.instrument, level=play.level, voice=play.voice)
            except Exception as e:  # arquivo ruim, microfone ocupado...
                menu.error = tt("Não consegui abrir “{0}”: {1}", entry.title, e)
                continue
            if play.warning:
                app.notify(play.warning, 5)
            if not a.simular:
                attach(app, play, st)
            try:
                closed = app.run(standalone=False)
            finally:
                if not a.simular:
                    flush_practice(app, play, st)
            if closed:                      # janela fechada: sai de vez
                return 0
            screen = pygame.display.get_surface()
    finally:
        pygame.quit()

if __name__ == "__main__":
    sys.exit(main())
