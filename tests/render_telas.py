"""Capturas das telas do aluno e do Modo Professor, com uma turma fictícia, em cada idioma.

    python tests/render_telas.py PASTA [pt en es]

K=1.5 na frente do comando desenha como num monitor maior (ver openjam/hidpi.py).

Usa as telas de verdade (os mesmos eventos de mouse e teclado), sem janela e sem som."""
import datetime
import os
import random
import shutil
import sys
import tempfile
import time

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
HOME = tempfile.mkdtemp()
os.environ.update(HOME=HOME, OPENJAM_DATA=os.path.join(HOME, "dados"),
                  OPENJAM_CONFIG=os.path.join(HOME, "config.json"))
os.environ.pop("OPENJAM_IDIOMA", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import pygame  # noqa: E402

from openjam import activities as A, avatar as AV, i18n, settings, teacher as T, ui  # noqa: E402
from openjam.activity_editor import ActivityEditor  # noqa: E402
from openjam.app import H, W  # noqa: E402
from openjam.classroom import ClassroomTools  # noqa: E402
from openjam.engine import AudioEngine  # noqa: E402
from openjam.mic_test import MicTest, analyze, PHASES  # noqa: E402
from openjam.profile_screen import ProfileScreen  # noqa: E402
from openjam.store import Store  # noqa: E402

NAMES = ["Ana Clara", "Bruno", "Camila", "Davi", "Elisa", "Felipe"]


def make_class() -> Store:
    st = Store(os.path.join(os.environ["OPENJAM_DATA"], "openjam.sqlite"))
    rnd = random.Random(7)
    today = datetime.date.today()
    cat = AV.catalog()
    for i, name in enumerate(NAMES):
        p = st.create_profile(name)
        st.update_prefs(p.id, avatar=AV.random_avatar(cat, rnd, fun_chance=.3), meta_semanal=[60, 90, 30][i % 3])
        for d in range(16):
            if rnd.random() < 0.85 - i * 0.09:
                st.add_practice("x", "guitarra", rnd.uniform(6, 24) * 60, p.id,
                                today - datetime.timedelta(days=d))
    return st


def make_reports(st: Store, activity_zip: str) -> list[str]:
    """Os 4 primeiros praticaram em casa: outro banco, com o mesmo código."""
    out = []
    from openjam import store as S
    for i, name in enumerate(NAMES[:4]):
        p = next(q for q in st.profiles() if q.name == name)
        home = Store(os.path.join(HOME, f"casa{i}.sqlite"))
        q = home.create_profile(name)
        home._machine = f"{i + 1:016x}"            # outro computador
        home.set_code(q.id, p.code)
        home.use(q.id)
        home.update_prefs(q.id, avatar=p.avatar)
        act = A.import_zip(activity_zip, home)
        for k, it in enumerate(act.items):
            if it.external and i != 2:
                home.set_seen(act.id, it.key, True)
            elif it.playable and not (i == 2 and k > 2):
                base, var = it.record_key(home)
                home.add_result(base, it.instrument, 0, "iniciante", [88, 74, 61, 93][i] - 5 * k + 6, 70,
                                variant=var)
                home.add_practice(base, it.instrument, 700 + 200 * k)
        out.append(A.export_report(None, home, os.path.join(HOME, f"env{i}")))
    assert S
    return out


def click(view, what):
    r = next(r for r, w in view.hits.items if w == what)
    return view.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))


def key(view, k, mod=0):
    return view.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode=""))


def shot_drill(shot, lang, st, text):
    """Treino de acordes: a escolha do professor, os três momentos do aluno e o item da atividade."""
    import test_treino_acordes as TT
    from openjam.audio_io import FileInput
    from openjam.drill import Drill
    from openjam.drill_screen import DrillForm, DrillScreen, DrillSetup
    from openjam.session import Play, attach
    chords = ["C", "G", "Am", "Em", "D", "F"]
    setup = DrillSetup()
    setup.form = DrillForm(Drill(chords))
    shot("10_treino_escolha", setup, lang)
    ed = ActivityEditor(st)
    ed.instrument = "guitarra"
    ed.open_drill()
    ed.form = DrillForm(Drill(chords, 15, 40))
    shot("10b_treino_atividade", ed, lang)
    ed.confirm_modal()
    ed.message = ("", 0, None)
    shot("10c_treino_item", ed, lang)
    ed.close()
    for name, d, last in (("11", Drill(chords, 20, 30, "fixa"), 20), ("12", Drill(chords, 20, 30, "fixa"), 13),
                          ("13", Drill(chords, 20, 30, "fixa", instrument="teclado"), 0)):
        rng = random.Random(5)
        t, hits = 3.2, []
        for i in range(last):
            t += rng.uniform(.9, 1.3) + (.7 if chords[i % 6] == "F" else 0)
            hits.append((t, TT.fret(chords[i % 6])))
        clock = TT.Clock()
        keys = d.instrument == "teclado"
        src = TT.ScriptedInput([(4, 60, 90, 1), (4, 64, 90, 1), (4, 67, 90, 1)]) if keys else \
            FileInput(TT.strums(hits, 36), 44100)
        v = DrillScreen(d, src, 44100, clock=clock)
        attach(v, Play(None, d.instrument, "iniciante", "atx:tela" + name + lang, "", v.title), st)
        if name != "12":
            shot(name + "a_treino_pronto", v, lang)
        v.begin()
        TT.play(v, clock, hits[7][0] + .5 if hits else 5.5)
        if name != "12":
            shot(name + "b_treino_tocando", v, lang)
        if not keys:
            TT.play(v, clock, 60)
            if v.celebration:
                v.celebration.t0 = time.perf_counter() - 1.2
            shot(name + "c_treino_fim", v, lang)


def main():
    folder = sys.argv[1]
    langs = sys.argv[2:] or ["pt", "en", "es"]
    os.makedirs(folder, exist_ok=True)
    os.makedirs(os.path.join(HOME, "Documentos"))
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    if os.environ.get("K"):                       # K=1.5: como num monitor de 1920 × 1080
        from openjam import hidpi
        screen = hidpi.install(float(os.environ["K"]))
    st = make_class()
    settings.put("professor_nome", "Alisson")
    settings.put("latencia_ms_voz", 74)
    settings.put("entrada", {"name": "HD-II: USB Audio (hw:2,0)", "hostapi": "ALSA", "channel": 1})
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def shot(name, view, lang):
        view.hits.clear() if hasattr(view, "hits") else None
        view.draw(screen)
        pygame.image.save(screen, os.path.join(folder, f"{name}_{lang}.png"))

    def text(pt, en, es):
        return {"pt": pt, "en": en, "es": es}[i18n.language()]

    reports = None
    for lang in langs:
        i18n.set_language(lang)
        ps = ProfileScreen(st)
        ps.init_fonts()
        shot("1_aluno_inicio", ps, lang)
        home = T.TeacherHome(st)

        from openjam.exercises import find
        from openjam.library import scan
        from openjam.menu import Menu
        st.use(next(p for p in st.profiles() if p.name == "Bruno").id)
        if lang == langs[0]:
            A.import_zip("openjam:guitarra-iniciante", st)
            A.import_zip("openjam:guitarra-intermediario", st)
        menu = Menu(scan([os.path.join(root, "exemplos")]), [], store=st)
        menu.init_fonts()
        menu.set_instrument(1)
        menu.set_mode("tocar")
        shot("1b_aluno_tocar", menu, lang)
        menu.set_mode("estudar")
        menu.open_activity(menu.items[0])
        menu.move(1)
        shot("1c_aluno_estudar", menu, lang)
        from openjam.app import App
        from openjam.audio_io import FileInput
        app = App(find("g-penta-la").build(), FileInput(np.zeros(44100, np.float32), 44100), latency=0.0,
                  engine=AudioEngine(44100, "null"), instrument="guitarra")
        app.init_display(headless=True)
        app.update(6.0)
        app.draw(6.0)
        pygame.image.save(app.screen, os.path.join(folder, f"1d_aluno_tocando_{lang}.png"))

        ed = ActivityEditor(st)
        ed.title.value = text("Semana 3 — pentatônica", "Week 3 — pentatonic", "Semana 3 — pentatónica")
        ed.instrument, ed.focus = "guitarra", None
        ed.choose("prazo", 7)
        ed.add({"tipo": "texto", "texto": text("Aqueça os dedos por 5 minutos antes de começar.",
                                               "Warm up your fingers for 5 minutes before you start.",
                                               "Calienta los dedos 5 minutos antes de empezar.")})
        for ex in ("g-penta-la", "g-acordes-g-c-d"):
            ed.toggle_exercise(ex)
        ed.add({"tipo": "video", "titulo": text("Técnica de palhetada", "Picking technique", "Técnica de púa"),
                "url": "https://youtube.com/watch?v=exemplo"})
        ed.add_path(os.path.join(root, "exemplos", "ode_alegria.mid"))
        ed.items[-1]["titulo"] = text("Ode à Alegria", "Ode to Joy", "Himno a la alegría")
        ed.tune("item_ritmo", -20)
        ed.message = ("", 0, None)
        shot("4_atividade", ed, lang)
        ed.save()
        assert ed.saved, ed.message
        if reports is None:
            reports = make_reports(st, ed.saved)
            box = T.InboxScreen(st)
            box.add_paths(reports)
            for p in st.profiles():
                if p.name == "Davi":
                    st.update_prefs(p.id, recebido_em=time.time() - 9 * 86400)
        ed.message = ("", 0, None)
        ed.choose("novo", "exercicio")
        shot("4b_atividade_exercicios", ed, lang)
        ed.close()

        shot("2_professor_inicio", home, lang)
        ana = next(p for p in st.profiles() if p.name == "Ana Clara")
        box = T.InboxScreen(st)
        box.sel = ana.id
        shot("5_entregas", box, lang)
        shot("6_turma", T.TeacherClass(st), lang)
        shot("7_equipamento", T.GearScreen("voz"), lang)

        sr = 44100
        t = np.arange(int(5 * sr)) / sr
        rng = np.random.default_rng(1)
        noise = rng.normal(0, .0011, len(t))
        vowel = sum(np.sin(2 * np.pi * 220 * k * t) / k for k in range(1, 6)) * .16 + noise
        speech = vowel * (np.sin(2 * np.pi * 2.2 * t) > -.3) + noise
        mic = MicTest(None, sr, "", "HD-II · " + i18n.tt("{0} · canal {1}", "", 1).strip(" ·"))
        mic.source = type("Src", (), {"level": .02, "stop": lambda s: None})()
        mic.results = analyze(noise[:3 * sr], speech, vowel, sr)
        mic.phase = len(PHASES)
        shot("7b_microfone", mic, lang)

        tools = ClassroomTools(AudioEngine(sr, "null"))
        tools.play()
        tools.engine._pos = int(sr * 60 / 80 * 1.2)
        tools.draw(screen)
        shot("8_metronomo", tools, lang)
        tools.set_tab("bases")
        tools.choose("prog", "blues")
        tools.choose("key", 9)
        tools.play()
        tools.engine._pos = tools.engine.loop[0] + int(sr * 60 / 90 * 17.3)
        shot("8b_bases", tools, lang)
        tools.close()
        shot_drill(shot, lang, st, text)
        shot("9_pin", T.PinScreen(), lang)

        from openjam.sync_tool import Tool
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import test_sincronia as TS
        _song, stems, lrc = TS._pacote()
        tool = Tool([stems, TS.GP, lrc], headless=True, audio=False, size=(W, H), embedded=True)
        tool.wait()
        tool.engine.seek(11.0)
        tool.view_t0 = 5.0
        tool.draw()
        pygame.image.save(tool.screen, os.path.join(folder, f"3_preparar_musica_{lang}.png"))
        tool.press(("ligar", 0))
        tool.draw()
        pygame.image.save(tool.screen, os.path.join(folder, f"3b_ligar_faixa_{lang}.png"))
        tool.menu = None
        tool.press(("modo", "dividir"))
        tool.press(("partes", 2))
        tool.press(("revezar", "compassos"))
        tool.fit_all()
        tool.draw()
        pygame.image.save(tool.screen, os.path.join(folder, f"3c_dividir_faixa_{lang}.png"))
        ui.reset_fonts()
    shutil.rmtree(HOME, ignore_errors=True)


if __name__ == "__main__":
    main()
