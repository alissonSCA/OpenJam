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

Estudar (exercícios com acompanhamento; no menu: aba Estudar ou F1):
  python -m openjam --exercicios                         # lista os exercícios e os níveis
  python -m openjam --exercicio g-penta-la               # pentatônica de Lá com backing track
  python -m openjam --exercicio v-cinco-notas            # vocalise de 5 notas

Alunos (perfis locais — cada um com nível, recordes e atividades):
  python -m openjam --perfil Ana                          # entra direto como Ana (cria se não existir)
  python -m openjam --perfis                              # lista os alunos desta máquina

Atividades do professor (.zip com atividade.toml — ver docs/atividades.md):
  python -m openjam --nova-atividade                      # cria uma atividade com perguntas
  python -m openjam --modelo-atividade PASTA              # escreve um atividade.toml comentado
  python -m openjam --empacotar-atividade PASTA           # confere a pasta e gera o .zip
  python -m openjam --importar atividade.zip --perfil Ana # importa para um aluno
  python -m openjam --entregas PASTA [--csv notas.csv]    # resume as entregas dos alunos
  python -m openjam --pacotes                             # pacotes de exercícios do OpenJam

Turma (o professor cria os alunos e passa o código de cada um; em casa o aluno usa o código):
  python -m openjam --perfil Ana --codigo K7M-Q2P         # (aluno) usa o código do professor
  python -m openjam --receber ~/Downloads/entrega-*.html  # (professor) soma a prática de casa
  python -m openjam --turma                               # ranking de minutos da semana
  python -m openjam --importar openjam:guitarra-iniciante --perfil Ana

Avatar (itens extras, ex.: de Natal — ver docs/avatar.md):
  python -m openjam --instalar-itens natal.zip            # instala um pacote de itens

Guitarra (etapa 1: notas soltas — melodias, riffs, escalas):
  python -m openjam --instrumento guitarra --demo          # exercício de demonstração
  python -m openjam musica.mid --instrumento guitarra      # toque a melodia/trilha de guitarra
  python -m openjam --afinador                             # afinador (Mi Lá Ré Sol Si Mi)
  python -m openjam --gravar teste.wav --segundos 20       # grava o canal 1 num WAV
  python -m openjam --analisar teste.wav                   # notas que o OpenJam ouviu na gravação

Teclado e bateria (entrada MIDI; sem instrumento, o teclado do computador):
  python -m openjam --instrumento teclado --demo           # notas caindo, mão direita/esquerda
  python -m openjam --instrumento bateria --demo           # pistas com o ícone de cada peça
  python -m openjam musica.mid --instrumento bateria       # toque a trilha de bateria (canal 10)
  python -m openjam --portas-midi                          # lista as entradas MIDI
  python -m openjam --testar-midi --instrumento bateria    # encontrar e testar o aparelho MIDI
  python -m openjam --instrumento teclado --demo --midi teclado   # força o teclado do computador
"""
from __future__ import annotations

import argparse
import os
import sys

from .i18n import tt


def main(argv=None):
    ap = argparse.ArgumentParser(prog="openjam",
                                 description="Treino de canto e guitarra com afinação em tempo real")
    ap.add_argument("arquivo", nargs="?",
                    help="UltraStar .txt, MIDI, MusicXML/.mxl, WAV/MP3 (melodia) ou PASTA/.zip de faixas separadas")
    ap.add_argument("--biblioteca", action="append", metavar="PASTA", default=[],
                    help="pasta com músicas para o menu (pode repetir; também: ~/Músicas/OpenJam "
                         "e a variável OPENJAM_BIBLIOTECA)")
    ap.add_argument("--instalar-atalho", action="store_true",
                    help="(Linux) cria o atalho do OpenJam no menu de aplicativos, com o ícone")
    ap.add_argument("--remover-atalho", action="store_true", help="(Linux) remove o atalho")
    ap.add_argument("--demo", action="store_true", help="abre a música demo direto, sem o menu")
    ap.add_argument("--exercicio", metavar="ID",
                    help="abre um exercício do modo Estudar direto (ver --exercicios)")
    ap.add_argument("--exercicios", action="store_true",
                    help="lista os exercícios de canto e guitarra (com o nível) e sai")
    ap.add_argument("--audio", help="arquivo de acompanhamento (mp3/ogg/wav)")
    ap.add_argument("--letra", help="letra sincronizada .lrc (senão procura ao lado da música)")
    ap.add_argument("--voz", type=int, default=None,
                    help="voz/trilha que você (ou o cantor 1) vai cantar ou tocar (1, 2, ...). "
                         "Padrão: 1 (na guitarra, a 1ª trilha de guitarra do arquivo)")
    ap.add_argument("--instrumento", choices=["voz", "guitarra", "baixo", "teclado", "bateria"],
                    default="voz",
                    help="o que você vai praticar (padrão: voz)")
    ap.add_argument("--afinador", action="store_true",
                    help="abre o afinador (de guitarra; com --instrumento baixo, de baixo)")
    ap.add_argument("--gravar", metavar="WAV", help="grava a entrada (canal de --canais) neste WAV e sai")
    ap.add_argument("--segundos", type=float, default=20, help="duração da gravação (padrão 20 s)")
    ap.add_argument("--analisar", metavar="WAV",
                    help="lista as notas de guitarra (ou baixo, com --instrumento baixo) que o "
                         "OpenJam ouve numa gravação e sai")
    ap.add_argument("--dueto", action="store_true",
                    help="dois cantores, cada um num canal da interface de áudio")
    ap.add_argument("--voz2", type=int, default=2, help="voz do cantor 2 no dueto (padrão 2)")
    ap.add_argument("--canais", default=None,
                    help="canais de entrada da interface: '1' (solo) ou '1,2' (dueto). Padrão: o "
                         "canal escolhido no menu (F8), senão 1 (dueto: 1,2)")
    ap.add_argument("--latencia", type=float, default=None,
                    help="compensação de latência em ms (padrão: a calibrada com --calibrar, senão 60)")
    ap.add_argument("--calibrar", action="store_true",
                    help="mede a latência tocando junto com cliques e salva como padrão")
    ap.add_argument("--nivel", choices=["iniciante", "intermediario", "avancado"], default=None,
                    help="nível de exigência (padrão: o escolhido no menu, senão intermediario)")
    ap.add_argument("--tolerancia", type=float, default=None,
                    help="tolerância de afinação em cents (padrão: a do nível)")
    ap.add_argument("--transpor", type=int, default=0, help="transpor a música em semitons")
    ap.add_argument("--dispositivo", help="microfone (número ou nome; ver --dispositivos)")
    ap.add_argument("--midi", metavar="PORTA",
                    help="(teclado/bateria) entrada MIDI: parte do nome da porta, ou "
                         "'teclado' para usar o teclado do computador (ver --portas-midi)")
    ap.add_argument("--portas-midi", action="store_true", help="lista as entradas MIDI")
    ap.add_argument("--testar-midi", action="store_true",
                    help="tela para encontrar e testar o teclado/bateria MIDI (com --instrumento)")
    ap.add_argument("--dispositivos", action="store_true", help="lista dispositivos de áudio e sai")
    ap.add_argument("--info", action="store_true", help="mostra as vozes do arquivo e sai")
    ap.add_argument("--simular", metavar="WAV", help="usa um WAV como se fosse o microfone")
    ap.add_argument("--simular2", metavar="WAV", help="(dueto) WAV para o cantor 2")
    ap.add_argument("--sem-som", action="store_true", help="não toca guia nem acompanhamento")
    ap.add_argument("--guia", choices=["0", "1", "2"], default=None,
                    help="voz-guia: 0 desligada, 1 só sua voz, 2 todas "
                         "(padrão: 1, ou 0 se houver faixas separadas)")
    ap.add_argument("--saida", help="dispositivo de saída de áudio (número ou nome)")
    ap.add_argument("--perfil", metavar="NOME",
                    help="aluno que vai estudar (cria se não existir; sem isto o menu pergunta)")
    ap.add_argument("--professor", action="store_true",
                    help="abre direto o Modo Professor (preparar músicas, atividades, entregas…)")
    ap.add_argument("--idioma", choices=["pt", "en", "es"], default=None,
                    help="idioma da interface (fica salvo; no programa: F9 na tela de alunos)")
    ap.add_argument("--perfis", action="store_true", help="lista os alunos desta máquina e sai")
    ap.add_argument("--importar", metavar="ZIP", help="importa uma atividade do professor e sai")
    ap.add_argument("--nova-atividade", nargs="?", const="", metavar="ZIP",
                    help="(professor) cria uma atividade respondendo perguntas e gera o .zip")
    ap.add_argument("--modelo-atividade", metavar="PASTA",
                    help="(professor) escreve um atividade.toml de exemplo, comentado")
    ap.add_argument("--empacotar-atividade", metavar="PASTA",
                    help="(professor) confere a atividade da pasta e gera o .zip")
    ap.add_argument("--entregas", metavar="PASTA",
                    help="(professor) resume as entregas (.html) dos alunos numa pasta")
    ap.add_argument("--csv", metavar="ARQUIVO", help="com --entregas: grava também uma planilha")
    ap.add_argument("--pacotes", action="store_true",
                    help="lista os pacotes de exercícios do OpenJam (importe com "
                         "--importar openjam:ID) e sai")
    ap.add_argument("--codigo", metavar="CÓDIGO",
                    help="com --perfil: define o código do aluno (o que o professor passou)")
    ap.add_argument("--receber", nargs="+", metavar="ENTREGA",
                    help="(professor) recebe entregas de alunos (.html ou pastas) e atualiza os "
                         "perfis deles neste computador")
    ap.add_argument("--turma", action="store_true",
                    help="mostra o ranking de minutos de prática da semana e sai")
    ap.add_argument("--instalar-itens", metavar="ZIP",
                    help="instala um pacote de itens de avatar (ex.: de Natal) e sai")
    a = ap.parse_args(argv)
    if a.idioma:
        from .i18n import set_language
        set_language(a.idioma)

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
        for period, title in (("semana", "Esta semana"), ("mes", "Este mês")):
            print(f"{title}:")
            for i, (p, sec) in enumerate(ranking(st, period=period), 1):
                s_ = st.streak(p.id)
                goal = f" / meta {p.weekly_goal}" if p.weekly_goal and period == "semana" else ""
                print(f"  {i:2d}º {p.name:24s} {fmt_code(p.code)}  {int(sec // 60):4d} min{goal}"
                      f"  sequência {s_.days}")
        return 0
    if a.pacotes:
        from .activities import builtin_packs
        for p in builtin_packs():
            print(f"  openjam:{p['key']:24s} {p['titulo']} ({len(p['ids'])} exercícios)")
        return 0
    if a.instalar_itens:
        from . import avatar as AV
        try:
            name, n = AV.install_pack(a.instalar_itens)
        except AV.AvatarError as e:
            print(f"Não instalei: {e}"); return 1
        print(f"Itens de avatar instalados: {name} ({n} itens). Use F2 na tela de alunos.")
        return 0

    if a.nova_atividade is not None:
        from .activities import interactive_new
        try:
            interactive_new(a.nova_atividade or None)
        except (KeyboardInterrupt, EOFError):
            print("\nCancelado.")
            return 1
        return 0
    if a.modelo_atividade:
        from .activities import ActivityError, write_template
        try:
            path = write_template(a.modelo_atividade)
        except ActivityError as e:
            print(e); return 1
        print(f"Modelo escrito em {path}. Edite, ponha os arquivos (PDF, partituras) na pasta e "
              f"rode: python -m openjam --empacotar-atividade {a.modelo_atividade}")
        return 0
    if a.empacotar_atividade:
        from .activities import ActivityError, pack
        try:
            path, act = pack(a.empacotar_atividade)
        except ActivityError as e:
            print("A atividade tem problemas:\n" + "\n".join("  - " + l for l in
                                                           str(e).splitlines()))
            return 1
        print(f"Pronto: {path}  ({act.title}, {len(act.items)} itens). Mande este arquivo aos "
              f"alunos.")
        return 0
    if a.entregas:
        from .activities import summarize_reports
        print(summarize_reports(a.entregas, a.csv))
        return 0
    if a.perfis:
        from . import store as _st
        ps = _st.get().profiles()
        print("\n".join(f"  {p.name}" for p in ps) if ps else "Nenhum aluno ainda.")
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
            print(f"Código de {st.current.name}: {fmt_code(c)}")
            if not a.importar and not a.arquivo:
                return 0
        if a.importar:
            from .activities import ActivityError, import_zip
            try:
                act = import_zip(a.importar, st)
            except ActivityError as e:
                print("Não consegui importar:\n" + "\n".join("  - " + l for l in
                                                            str(e).splitlines()))
                return 1
            print(f"Atividade “{act.title}” importada para {st.current.name} "
                  f"({len(act.items)} itens). Ela aparece na aba Estudar.")
            return 0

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

    if a.exercicios:
        from .exercises import describe_all
        print(describe_all())
        return 0

    if a.portas_midi:
        from .midi_in import describe_devices, list_ports, open_port
        print("Aparelhos MIDI que o sistema mostra (nº, tipo, nome, [interface]):")
        print("\n".join("  " + d for d in describe_devices()) or "  (nenhum)")
        ports = list_ports()
        if not ports:
            print("Nenhuma entrada MIDI encontrada (use --midi teclado para tocar no teclado do computador)")
        for p in ports:                       # testa abrir cada entrada
            try:
                open_port(p).stop()
                print(f"  ✔ abre: {p}")
            except Exception as e:
                print(f"  ✘ não abre: {p} — {type(e).__name__}: {e}")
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
            print("--canais deve ser algo como 1 ou 2"); return 1
        except RuntimeError as e:
            print(e); return 1
        try:
            record(a.gravar, a.segundos, device=dev, channel=canal)
        except Exception as e:   # PortAudio ausente, dispositivo/canal inexistente...
            print(f"Não consegui gravar: {e}\nVeja os dispositivos com --dispositivos.")
            return 1
        return 0

    if a.calibrar:
        from .calibrate import run_calibration
        try:
            inp, _, sr, _ = _open_inputs(a, solo=True)
        except RuntimeError as e:
            print(e); return 1
        _, lat = run_calibration(inp, sr, engine=_engine(a, sr), instrument=a.instrumento)
        print(f"Latência salva: {lat * 1000:.0f} ms" if lat is not None else "Nada salvo.")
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
            print(f"Exercício desconhecido: {a.exercicio}. Veja a lista com --exercicios.")
            return 1
        a.instrumento = ex.instrument
        song = ex.build()
        base = "ex:" + ex.id
    else:
        song = load_song(a.arquivo, a.audio, a.letra) if a.arquivo else _demo(a.instrumento)
        base = None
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
                    print(f"Aluno novo: {p.name}")
        else:
            p = st.last_used()
        st.use(p.id)
        return st
    except Exception as e:          # disco cheio, sem permissão…: o programa segue sem perfis
        print("Aviso: sem perfis de aluno nesta sessão:", e)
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
        raise RuntimeError("--canais deve ser algo como 1 ou 1,2")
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
        print(f"Dueto: cantor 1 no canal {canais[0] + 1}, cantor 2 no canal {canais[1] + 1}")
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
        print("Carregando faixas...")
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
    print(f"Entrada de {instrument}: {inp.name}")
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

    return {"afinador": with_input(tuner), "calibrar": with_input(latency), "entrada": pick_input,
            "midi": midi, "microfone": mic, "motor": lambda: _engine(a, 44100)}


def _calibrated(instrument: str) -> bool:
    from . import settings
    return settings.get(settings.latency_key(instrument)) is not None


def _menu(a) -> int:
    """Menu inicial → música → volta ao menu (ESC), até fechar a janela."""
    import pygame

    from .app import H, W, set_window_icon
    from .importers import load_song
    from .library import default_dirs, scan
    from .menu import Menu

    from . import desktop
    if desktop.needs_shortcut():
        print("Dica: para o ícone aparecer na dock (Wayland), rode uma vez: "
              "python -m openjam --instalar-atalho")
    from .profile_screen import ProfileScreen
    from .session import attach, flush_practice, prepare
    dirs = default_dirs(a.biblioteca)
    entries = scan(dirs)
    st = _choose_profile(a.perfil)
    pygame.init()
    try:
        pygame.mixer.quit()   # o som sai pelo AudioEngine
    except pygame.error:
        pass
    set_window_icon()
    screen = pygame.display.set_mode((W, H))

    def pick_profile(teacher: bool = False) -> bool:
        """Tela "Quem vai estudar?" (e, a partir dela, o Modo Professor). False = fechou."""
        from .teacher import enter_teacher
        while True:
            cur = st.current.id if st.current else None
            got = "professor" if teacher else ProfileScreen(st, cur).run(screen)
            teacher = False
            if got != "professor":
                return got is not None
            if enter_teacher(screen, st, _teacher_actions(a)) == "quit":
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
                    menu.error = str(e); print(e); continue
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
                    menu.error = str(e); print(e); continue
                if run_tuner(inp, sr, standalone=False, instrument=menu.instrument_id):
                    return 0
                screen = pygame.display.get_surface()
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
                print(song.summary())
                app = _make_app(a, song, play.instrument, level=play.level, voice=play.voice)
            except Exception as e:  # arquivo ruim, microfone ocupado...
                menu.error = tt("Não consegui abrir “{0}”: {1}", entry.title, e)
                print(menu.error)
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
