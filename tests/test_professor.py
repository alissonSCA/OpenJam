"""Modo Professor: tela inicial, PIN, editor de atividades, entregas, turma, equipamento,
teste de microfone e ferramentas de aula."""
import datetime
import os
import zipfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame
import pytest

from openjam import activities as A
from openjam import settings, ui
from openjam import teacher as T
from openjam.activity_editor import ActivityEditor
from openjam.classroom import (ClassroomTools, TapTempo, backing_loop, metronome_bar,
                               progression_chords)
from openjam.engine import AudioEngine, Track
from openjam.mic_test import MicTest, analyze
from openjam.profile_screen import ProfileScreen
from openjam.store import Store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIDI = os.path.join(ROOT, "exemplos", "ode_alegria.mid")
SR = 44100


@pytest.fixture
def screen():
    pygame.init()
    ui.reset_fonts()
    return pygame.display.set_mode((1280, 720))


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJAM_DATA", str(tmp_path / "dados"))
    monkeypatch.setenv("OPENJAM_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "Documentos").mkdir()
    return Store(str(tmp_path / "db.sqlite"))


def key(view, k, mod=0):
    return view.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode=""))


def click(view, what, screen):
    view.hits.clear()
    view.draw(screen)
    r = next(r for r, w in view.hits.items if w == what)
    return view.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))


# ------------------------------------------------------------- entrada
def test_botao_na_tela_dos_alunos(store, screen):
    ps = ProfileScreen(store)
    ps.init_fonts()
    assert click(ps, "professor", screen) == "professor"
    assert key(ps, pygame.K_p) == "professor"
    from openjam import i18n
    click(ps, ("idioma", "es"), screen)
    assert i18n.language() == "es"
    i18n.set_language("pt")


def test_todos_os_alunos_aparecem(store, screen):
    """Com mais de 4 alunos os cartões sumiam; agora há duas fileiras e a tela rola."""
    for i in range(14):
        store.create_profile(f"Aluno {i}")
    ps = ProfileScreen(store)
    ps.init_fonts()
    vistos = set()
    for i in range(15):
        ps.sel = i
        ps.draw(screen)
        assert i in {idx for _r, idx in ps._rects}
        assert all(r.bottom < 720 - 40 for r, _i in ps._rects)
        vistos |= {idx for _r, idx in ps._rects}
    assert vistos == set(range(15))


def test_navegar_pelo_modo_professor(store, screen):
    """Entra em cada tela pela tecla e volta com ESC; o último ESC volta para os alunos."""
    pygame.event.clear()
    for k in (pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_5, pygame.K_6):
        for kk in (k, pygame.K_ESCAPE):
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=kk, mod=0, unicode=""))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode=""))
    assert T.enter_teacher(screen, store, {"motor": lambda: AudioEngine(SR, "null")}) == "voltar"


def test_fechar_a_janela_sai_de_tudo(store, screen):
    pygame.event.clear()
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_4, mod=0, unicode=""))
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    assert T.enter_teacher(screen, store, {}) == "quit"


def test_pin(store, screen):
    assert not T.pin_set()
    novo = T.PinScreen("criar")
    assert [novo.type(d) for d in "2580"] == [None, None, None, "ok"]
    assert T.pin_set() and "2580" not in str(settings.load())
    pede = T.PinScreen()
    assert [pede.type(d) for d in "1111"][-1] is None and pede.wrong
    assert [pede.type(d) for d in "2580"][-1] == "ok"
    T.set_pin("")
    assert not T.pin_set()


# ------------------------------------------------------------ atividade
def test_editor_monta_e_o_aluno_importa(store, screen):
    hoje = datetime.date(2026, 12, 26)
    ed = ActivityEditor(store, today=hoje)
    ed.save()
    assert not ed.saved                                  # sem título e sem itens não gera
    ed.title.value, ed.teacher.value = "Semana 1", "Alisson"
    ed.choose("prazo", 7)
    ed.toggle_exercise("g-penta-la")
    ed.tune("item_ritmo", -10)
    ed.tune("item_meta", 5)
    ed.add_path(MIDI)
    ed.tune("item_ritmo", -20)
    ed.add({"tipo": "texto", "texto": "Aqueça antes"})
    ed.move(-1)
    assert [i["tipo"] for i in ed.items] == ["exercicio", "texto", "musica"]
    ed.draw(screen)
    ed.save()
    assert ed.saved.endswith("semana-1.zip"), ed.message
    aluno = store.create_profile("Ana")
    store.use(aluno.id)
    act = A.import_zip(ed.saved, store)
    assert (act.title, act.teacher, act.due) == ("Semana 1", "Alisson", datetime.date(2027, 1, 2))
    ex, _txt, mus = act.items
    assert (ex.spec["bpm"], ex.meta) == (70, 75)
    assert mus.tempo_factor == 0.8 and mus.build().voices
    ed.close()
    assert not os.path.exists(ed.work)


def test_editor_recusa_item_ruim(store):
    ed = ActivityEditor(store)
    ed.modal, ed.f1.value = "video", "ftp://x"
    ed.confirm_modal()
    assert ed.items == [] and "https://" in ed.message[0]
    ed.f1.value = "youtu.be/abc"                         # sem o https:// também serve
    ed.confirm_modal()
    assert ed.items[0]["url"] == "https://youtu.be/abc"
    ed.add_path("/x/virus.exe")
    assert len(ed.items) == 1


def test_editor_reabre_atividade_e_mantem_o_que_nao_edita(store, tmp_path):
    """Exercício novo escrito à mão no .toml sobrevive; o id fica (o reenvio atualiza)."""
    pasta = tmp_path / "a"
    pasta.mkdir()
    (pasta / A.MANIFEST).write_text(
        'titulo = "Riff"\nid = "riff-1"\ninstrumento = "guitarra"\n[[item]]\ntipo = "exercicio"\n'
        'titulo = "Meu riff"\nnotas = [[6, 0], [6, 3], [5, 0]]\ntonica = "Mi"\nbpm = 80\n', "utf-8")
    zp, antes = A.pack(str(pasta))
    ed = ActivityEditor(store)
    ed.add_path(zp)
    assert ed.title.value == "Riff" and ed.items[0]["notas"] == [[6, 0], [6, 3], [5, 0]]
    ed.toggle_exercise("g-penta-mi")
    ed.save()
    with zipfile.ZipFile(ed.saved) as z:
        assert 'id = "riff-1"' in z.read(A.MANIFEST).decode()
    out = tmp_path / "b"
    out.mkdir()
    depois = A.load(A.safe_extract(ed.saved, str(out)))
    assert depois.id == antes.id and len(depois.items) == 2


def test_esc_avisa_antes_de_perder_a_atividade(store):
    ed = ActivityEditor(store)
    ed.toggle_exercise("g-penta-la")
    assert key(ed, pygame.K_ESCAPE) is None
    assert key(ed, pygame.K_ESCAPE) == "voltar"


# ------------------------------------------------------------- entregas
def _entrega(store, tmp_path, nome="Ana", maquina="a" * 16):
    p = next((q for q in store.profiles() if q.name == nome), None) or store.create_profile(nome)
    casa = Store(str(tmp_path / f"casa-{nome}-{maquina[:2]}.sqlite"))
    q = casa.create_profile(nome)
    casa._machine = maquina
    casa.set_code(q.id, p.code)
    casa.use(q.id)
    act = A.import_zip("openjam:guitarra-iniciante", casa)
    base, var = act.items[0].record_key(casa)
    casa.add_result(base, "guitarra", 0, "iniciante", 82, 60, variant=var)
    casa.add_practice(base, "guitarra", 1200)
    return p, A.export_report(None, casa, str(tmp_path / f"env-{nome}"))


def test_entregas_recebe_mostra_e_exporta(store, tmp_path, screen):
    p, path = _entrega(store, tmp_path)
    view = T.InboxScreen(store)
    view.handle_event(pygame.event.Event(pygame.DROPFILE, file=path))
    assert view.sel == p.id and round(store.week_seconds(p.id)) == 1200
    assert view.reports[p.id][0]["atividades"][0]["concluidos"] == 1
    view.add_paths([path])                               # de novo: nada é contado duas vezes
    assert round(store.week_seconds(p.id)) == 1200 and len(view.reports[p.id]) == 1
    view.draw(screen)
    view.export_csv()
    csvs = [f for f in os.listdir(A._docs_dir()) if f.endswith(".csv")]
    assert len(csvs) == 1 and "Ana" in open(os.path.join(A._docs_dir(), csvs[0]), encoding="utf-8").read()


def test_entrega_invalida_nao_derruba(store, tmp_path):
    ruim = tmp_path / "x.html"
    ruim.write_text("<html></html>")
    view = T.InboxScreen(store)
    view.add_paths([str(ruim)])
    assert "x.html" in view.message[0]


# ---------------------------------------------------- turma e equipamento
def test_turma_do_professor(store, screen):
    for i in range(12):
        store.create_profile(f"Aluno {i:02d}")
    view = T.TeacherClass(store)
    view.draw(screen)
    assert len(view.table.row_rects) == 9
    view.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, y=-3, x=0))
    view.draw(screen)
    assert view.table.row_rects[-1][1].name == "Aluno 11"
    r, p = view.table.row_rects[0]
    view.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))
    assert view.editor.profile.id == p.id


def test_equipamento_mostra_o_que_serve_a_cada_instrumento(store, screen):
    g = T.GearScreen()
    got = {}
    for inst in ("voz", "guitarra", "baixo", "teclado", "bateria"):
        g.instrument = inst
        got[inst] = [r[0] for r in g.rows()]
        g.draw(screen)
    assert got["voz"] == ["entrada", "calibrar", "microfone"]
    assert got["guitarra"] == got["baixo"] == ["entrada", "calibrar", "afinador"]
    assert got["teclado"] == got["bateria"] == ["midi"]


# ------------------------------------------------------------ microfone
def _sinais(ganho=1.0, ruido=0.001):
    t = np.arange(4 * SR) / SR
    rng = np.random.default_rng(0)
    n = rng.normal(0, ruido, len(t))
    a = ganho * 0.16 * sum(np.sin(2 * np.pi * 220 * k * t) / k for k in range(1, 6))
    return n, a * (np.sin(2 * np.pi * 2 * t) > -.3) + n, a + n


def test_microfone_bom_baixo_estourado_e_mudo():
    assert all(c.ok for c in analyze(*_sinais(), SR))
    baixo = {c.name: c for c in analyze(*_sinais(0.04, 0.0002), SR)}
    assert not baixo["Volume da voz"].ok and "Baixo" in baixo["Volume da voz"].tip
    s, f, v = _sinais(8)
    alto = {c.name: c.ok for c in analyze(s, np.clip(f, -1, 1), np.clip(v, -1, 1), SR)}
    assert not alto["Volume da voz"] and not alto["Distorção"]
    n = _sinais()[0]
    assert not analyze(n, n, n, SR)[-1].ok               # nada chegou


def test_microfone_grava_as_tres_fases(screen):
    s, f, v = _sinais()
    agora = [0.0]

    class Fonte:
        level = 0.1
        parou = False

        def start(self): pass
        def stop(self): self.parou = True
        def latest(self, n):
            x = (s, f, v)[min(tela.phase, 2)]
            return x[:n] if n <= len(x) else np.pad(x, (0, n - len(x)))
    fonte = Fonte()
    tela = MicTest(fonte, SR, clock=lambda: agora[0])
    key(tela, pygame.K_SPACE)
    while tela.phase < 3:
        agora[0] += 0.1
        tela.tick()
        tela.draw(screen)
        assert agora[0] < 30
    assert [round(len(x) / SR) for x in tela.takes] == [3, 5, 4] and tela.results
    tela.close()
    assert fonte.parou


# ------------------------------------------------------ ferramentas de aula
def test_motor_repete_sem_emenda():
    e = AudioEngine(SR, "null")
    x = np.arange(1000, dtype=np.int16)
    e.add(Track("x", np.stack([x, x], 1)))
    e.loop = (200, 700)
    e.running = True
    out, seen = np.zeros((256, 2), np.float32), []
    for _ in range(8):
        e._callback(out, 256, None, None)
        seen += list(np.round(out[:, 0] * 32768).astype(int))
    want = list(range(700)) + list(range(200, 700)) * 3
    assert seen == want[:len(seen)]


def test_metronomo_tem_o_tamanho_exato():
    x = metronome_bar(90, 3, 2)
    assert len(x) == round(3 * 60 / 90 * SR)
    passo = 60 / 90 / 2 * SR
    picos = [np.abs(x[int(k * passo):int(k * passo) + 900]).max() for k in range(6)]
    assert picos[0] > picos[2] > picos[1] > 0.1          # 1 forte, tempo, subdivisão fraca


def test_bases():
    assert progression_chords("pop", 0) == ["C", "G", "Am", "F"]
    assert progression_chords("blues", 9)[4:6] == ["D7", "D7"]
    audio, a, b = backing_loop(["C", "G"], 120, "rock")
    assert (a, b) == (6.0, 10.0)
    i, j, n = int(a * SR), int(b * SR), 2000
    # o que toca depois do fim é igual ao que toca no começo da volta: a emenda não se ouve
    assert np.allclose(audio[i:i + n], audio[j:j + n], atol=0.08)


def test_ferramentas_de_aula(screen):
    v = ClassroomTools(AudioEngine(SR, "null"))
    v.set_bpm(500)
    assert v.bpm["metronomo"] == 240
    v.set_bpm(120)
    key(v, pygame.K_SPACE)
    v.engine._pos = int(1.1 * SR)
    assert v.beat_now() == (0, 2)
    key(v, pygame.K_TAB)
    assert v.tab == "bases" and not v.playing
    v.choose("prog", "blues")
    assert (v.style, v.bpm["bases"]) == ("blues", 90)
    v.play()
    assert v.beat_now()[0] == -1                         # contagem
    v.draw(screen)
    v.close()


def test_bater_o_andamento():
    t = TapTempo()
    got = [t.tap(i * 0.5) for i in range(4)]
    assert got[-1] == 120
    assert t.tap(10.0) is None                           # pausa longa: recomeça


def test_atalho_do_professor(tmp_path, monkeypatch):
    from openjam import desktop
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    desktop.install()
    txt = open(desktop.teacher_desktop_path(), encoding="utf-8").read()
    assert "--professor" in txt and "Name=OpenJam Professor" in txt
    desktop.uninstall()
    assert not os.path.exists(desktop.teacher_desktop_path())
