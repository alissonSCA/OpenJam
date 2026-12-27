"""Perfis de aluno, recordes, tempo de prática e atividades do professor (sem janela)."""
import datetime
import os
import shutil
import sys
import tempfile
import zipfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame
import pytest

from openjam import activities as A
from openjam import settings
from openjam import store as S

EX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exemplos")


@pytest.fixture
def st(monkeypatch):
    """Banco novo e vazio para cada teste (e preferências da máquina separadas)."""
    d = tempfile.mkdtemp()
    monkeypatch.setenv("OPENJAM_DATA", d)
    monkeypatch.setenv("OPENJAM_CONFIG", os.path.join(d, "config.json"))
    monkeypatch.setenv("HOME", d)
    S.reset_for_tests()
    s = S.get()
    yield s
    S.reset_for_tests()


def _atividade(folder, extra="", items=None):
    os.makedirs(folder, exist_ok=True)
    body = items if items is not None else '''
[[item]]
tipo = "texto"
texto = "Aqueça antes."

[[item]]
tipo = "video"
titulo = "Palhetada"
url = "https://www.youtube.com/watch?v=abc"

[[item]]
tipo = "exercicio"
id = "g-penta-la"
bpm = 70
meta = 80

[[item]]
tipo = "exercicio"
titulo = "Pentatônica de Ré na casa 10"
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"
acordes = ["Dm", "C", "Bb", "C"]
figura = "colcheia"
grupos = 3
bpm = 80

[[item]]
tipo = "exercicio"
instrumento = "voz"
titulo = "Arpejo menor"
graus = [1, 3, 5, 8, 5, 3, 1]
duracoes = [1, 1, 1, 1, 1, 1, 2]
escala = "menor"
inicio = "Lá3"
ate = 2

[[item]]
tipo = "musica"
titulo = "Ode lenta"
arquivo = "musicas/ode.mid"
trilha = 1
andamento = 0.5
meta = 60

[[item]]
tipo = "pdf"
arquivo = "material/apostila.pdf"
'''
    with open(os.path.join(folder, A.MANIFEST), "w", encoding="utf-8") as f:
        f.write(f'titulo = "Semana 3"\nprofessor = "Alisson"\ninstrumento = "guitarra"\n'
                f'prazo = 2026-12-20\n{extra}\n{body}')
    os.makedirs(os.path.join(folder, "musicas"), exist_ok=True)
    os.makedirs(os.path.join(folder, "material"), exist_ok=True)
    shutil.copy(os.path.join(EX, "ode_alegria.mid"), os.path.join(folder, "musicas", "ode.mid"))
    with open(os.path.join(folder, "material", "apostila.pdf"), "wb") as f:
        f.write(b"%PDF-1.4\n%%EOF\n")
    return folder


def _zip(folder):
    out, _act = A.pack(folder)
    return out


# ----------------------------------------------------------------- perfis
def test_perfis_e_preferencias_por_aluno(st):
    settings.put("nivel", "avancado")                  # antes de existir aluno: config.json
    settings.put("latencia_ms_voz", 80)
    st.ensure_default(settings.load())
    padrao = st.profiles()[0]
    assert padrao.name == "Padrão" and padrao.prefs.get("nivel") == "avancado"   # migração
    st.use(padrao.id)
    ana = st.create_profile("  Ana   Clara ")
    assert ana.name == "Ana Clara" and ana.initials == "AC"
    with pytest.raises(ValueError):
        st.create_profile("ana clara")                 # nome repetido (sem maiúsculas)
    with pytest.raises(ValueError):
        st.create_profile("   ")
    st.use(ana.id)
    assert settings.get("nivel", "intermediario") == "intermediario"   # Ana tem o seu
    settings.put("nivel", "iniciante")
    settings.put("latencia_ms_voz", 95)               # latência é da máquina
    st.use(padrao.id)
    assert settings.get("nivel") == "avancado"
    assert settings.get("latencia_ms_voz") == 95
    st.rename_profile(ana.id, "Ana")
    assert st.find_profile("ANA").id == ana.id
    st.use(ana.id)
    assert st.last_used().id == ana.id
    st.delete_profile(ana.id)
    assert [p.name for p in st.profiles()] == ["Padrão"] and st.current is None


# ---------------------------------------------------------------- recordes
def test_recordes_do_aluno_e_da_maquina(st):
    ana, bia = st.create_profile("Ana"), st.create_profile("Bia")
    key = ("sha1:abc", "guitarra", 0, "intermediario")
    o = st.add_result(*key, 61.4, 70, profile=ana.id)
    assert o.personal and o.machine and o.prev_personal is None       # 1º resultado = recorde
    o = st.add_result(*key, 61.2, 70, profile=ana.id)
    assert not o.personal                                             # empate (61) não é
    o = st.add_result(*key, 72, 80, profile=ana.id)
    assert o.personal and round(o.prev_personal.nota) == 61 and o.passed_someone is None
    o = st.add_result(*key, 70, 80, profile=bia.id)
    assert o.personal and not o.machine and o.prev_machine.nome == "Ana"
    o = st.add_result(*key, 75, 85, profile=bia.id)
    assert o.machine and o.passed_someone == "Ana"
    # outra exigência / outra voz / outra variante: outro recorde
    assert st.best("sha1:abc", "guitarra", 0, "avancado") is None
    assert st.best("sha1:abc", "guitarra", 1, "intermediario") is None
    assert st.best("sha1:abc", "guitarra", None, "intermediario").nota == 75
    assert st.best("sha1:abc", "guitarra", 0, "intermediario", "bpm=70") is None
    st.add_practice("sha1:abc", "guitarra", 90, profile=ana.id)
    st.add_practice("sha1:abc", "guitarra", 60, profile=ana.id)
    assert st.practice("sha1:abc", "guitarra", ana.id) == 150
    assert S.fmt_minutes(150) == "2 min" and S.fmt_minutes(3700) == "1 h 02 min"


def test_identidade_da_musica_sobrevive_a_renomear(st):
    d = tempfile.mkdtemp()
    a = os.path.join(d, "a.mid"); shutil.copy(os.path.join(EX, "ode_alegria.mid"), a)
    k1 = st.content_key(a)
    b = os.path.join(d, "outro nome.mid"); os.rename(a, b)
    assert st.content_key(b) == k1 and k1.startswith("sha1:")
    assert st.content_key(os.path.join(EX, "ode_faixas")).startswith("sha1:")


def _tiny_song():
    from openjam.model import Note, Song, Voice
    notes = [Note(0.3 + i * 0.5, 0.75 + i * 0.5, 60 + 2 * i) for i in range(4)]
    return Song("Teste", voices=[Voice("Voz", notes)])


def test_fim_da_musica_registra_recorde_e_comemora(st):
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.demo import simulate_singer
    from openjam.engine import AudioEngine
    from openjam.session import Play, attach, flush_practice
    ana = st.use(st.create_profile("Ana").id)
    song = _tiny_song()
    sig = simulate_singer(song.voices[0])
    pygame.init()

    def play_once(skip=False):
        app = App(song, FileInput(sig, 44100), latency=0.0, engine=AudioEngine(44100, "null"),
                  level="intermediario")
        play = Play(song, "voz", "intermediario", "teste:tiny", title="Teste")
        attach(app, play, st)
        app.init_display(headless=True)
        app.clock.play()
        app.practice_seconds = 75.0
        t = 0.0
        if skip:
            app.seek(1.5)
        while not app.finished:
            app.update(t); t += 1 / 60
        app.clock.running = False
        app.draw(t)
        flush_practice(app, play, st)
        return app

    app = play_once()
    cel = app.celebration
    assert cel is not None and cel.is_record and app.result()[0] > 90
    assert cel.lines()[0][0].startswith("Novo recorde")
    assert st.practice("teste:tiny", "voz") == 75
    app = play_once()                                   # mesma nota: não é recorde
    assert not app.celebration.is_record
    assert "recorde" in app.celebration.lines()[0][0].lower()
    assert "2 min" in app.celebration.lines()[-1][0] or "3 min" in app.celebration.lines()[-1][0]
    app = play_once(skip=True)                          # pulou trecho: não registra
    assert app.celebration is None
    assert len(st.history("teste:tiny", "voz")) == 2
    out = os.environ.get("OPENJAM_RESULT_PNG")
    if out:
        pygame.image.save(app.screen, out)


def test_fanfarra_e_efeitos_no_motor():
    import numpy as np
    from openjam.celebrate import fanfare
    from openjam.engine import AudioEngine
    f = fanfare(44100, big=True)
    assert 1.5 < len(f) / 44100 < 2.5 and np.max(np.abs(f)) <= 0.5
    eng = AudioEngine(44100, "null")
    eng.play_sfx(f[:1000])
    out = np.zeros((512, 2), np.float32)
    eng._callback(out, 512, None, None)                 # parado: só o efeito toca
    assert np.abs(out).max() > 0 and eng.sfx
    eng._callback(out, 512, None, None)
    assert not eng.sfx


# ------------------------------------------------------------- atividades
def test_manifesto_valido_e_exercicios_novos(st):
    act = A.load(_atividade(os.path.join(tempfile.mkdtemp(), "at")))
    assert act.title == "Semana 3" and act.due == datetime.date(2026, 12, 20)
    kinds = [i.kind for i in act.items]
    assert kinds == ["texto", "video", "exercicio", "exercicio", "exercicio", "musica", "pdf"]
    builtin, gtr, voz, mus = act.items[2], act.items[3], act.items[4], act.items[5]
    assert builtin.record_key() == ("ex:g-penta-la", "bpm=70") and builtin.exercise.bpm == 70
    assert builtin.meta == 80 and gtr.meta == 70
    # guitarra nova: forma, tônica dourada, colcheias em grupos de 3, corda/casa da forma
    song = gtr.build()
    ns = song.voices[0].notes
    assert all(n.string is not None for n in ns) and song.bpm == 80
    assert {n.fret for n in ns} <= {10, 12, 13}
    assert all(n.golden == (int(n.midi) % 12 == 2) for n in ns)            # Ré = tônica
    assert abs((ns[1].start - ns[0].start) - 0.5 * 60 / 80) < 1e-6        # colcheia
    assert 60 < song.duration < 120 and song.audio_tracks
    assert gtr.record_key()[0].startswith("atx:")
    # vocalise: Lá menor, sobe e desce meio tom até 2
    vs = voz.build()
    first = [int(n.midi) for n in vs.voices[0].notes[:7]]
    assert first == [57, 60, 64, 69, 64, 60, 57]
    assert voz.instrument == "voz" and voz.exercise.pattern.startswith("Lá Dó Mi")
    # música do zip com andamento 50%: o dobro do tempo
    from openjam.importers import load_song
    orig = load_song(mus.file)
    slow = mus.build()
    assert abs(slow.duration - 2 * orig.duration) < 0.01 and mus.voice == 0
    assert mus.record_key()[1] == "andamento=0.5"


@pytest.mark.parametrize("extra, items, msg", [
    ("", '[[item]]\ntipo = "exercicio"\nforma = { 7 = [1, 2] }\n', "corda 7"),
    ("", '[[item]]\ntipo = "exercicio"\nforma = { 6 = [5, 8], 5 = [5, 7] }\ntonica = "Si"\n',
     "tônica"),
    ("", '[[item]]\ntipo = "exercicio"\nid = "nao-existe"\n', "não tem o exercício"),
    ("", '[[item]]\ntipo = "video"\nurl = "javascript:alert(1)"\n', "https"),
    ("", '[[item]]\ntipo = "pdf"\narquivo = "../../etc/passwd.pdf"\n', "dentro do pacote"),
    ("", '[[item]]\ntipo = "musica"\narquivo = "nao_tem.mid"\n', "não encontrei"),
    ("", '[[item]]\ntipo = "exercicio"\ninstrumento = "voz"\ngraus = [1, 2]\n'
         'duracoes = [1]\n', "mesmo tamanho"),
    ("", '[[item]]\ntipo = "exercicio"\nforma = { 6 = [5, 8], 5 = [5, 7] }\n'
         'acordes = ["H7"]\n', "acorde"),
    ('meta = 300', '[[item]]\ntipo = "texto"\ntexto = "x"\n', "meta"),
    ("", "", "nenhum [[item]]"),
])
def test_manifesto_com_problemas(extra, items, msg):
    folder = _atividade(os.path.join(tempfile.mkdtemp(), "at"), extra, items)
    with pytest.raises(A.ActivityError) as e:
        A.load(folder)
    assert msg in str(e.value), str(e.value)


def test_zip_perigoso_e_rejeitado(st):
    st.use(st.create_profile("Ana").id)
    d = tempfile.mkdtemp()
    z = os.path.join(d, "mal.zip")
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("atividade.toml", 'titulo = "x"\n[[item]]\ntipo = "texto"\ntexto = "x"\n')
        f.writestr("../../fora.pdf", b"%PDF")
    with pytest.raises(A.ActivityError, match="perigoso"):
        A.import_zip(z, st)
    assert not os.path.exists(os.path.join(os.path.dirname(d), "fora.pdf"))
    z2 = os.path.join(d, "naoe.zip")
    with zipfile.ZipFile(z2, "w") as f:
        f.writestr("vocals.ogg", b"x")
    assert not A.is_activity_zip(z2)
    with pytest.raises(A.ActivityError, match="não é uma atividade"):
        A.import_zip(z2, st)
    # código e arquivos desconhecidos são ignorados
    z3 = os.path.join(d, "com_py.zip")
    with zipfile.ZipFile(z3, "w") as f:
        f.writestr("Semana/atividade.toml", 'titulo = "x"\n[[item]]\ntipo = "texto"\ntexto = "x"\n')
        f.writestr("Semana/virus.py", "import os")
    act = A.import_zip(z3, st)
    assert not os.path.exists(os.path.join(act.folder, "virus.py"))


def test_atividade_com_pagina_interativa(st):
    st.use(st.create_profile("Ana").id)
    item = '[[item]]\ntipo = "html"\narquivo = "material/quiz.html"\n'
    src = _atividade(os.path.join(tempfile.mkdtemp(), "at"), "", item)
    with pytest.raises(A.ActivityError, match="não encontrei"):
        A.load(src)
    with open(os.path.join(src, "material", "quiz.html"), "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html><title>q</title>")
    act = A.import_zip(_zip(src), st)
    page = act.items[0]
    assert page.external and not page.playable and page.title == "quiz.html"
    assert page.target.endswith("quiz.html") and os.path.exists(page.target)
    assert act.progress(st) == (0, 1)
    st.set_seen(act.id, page.key)
    assert act.progress(st) == (1, 1)
    path = A.export_report(act, st, tempfile.mkdtemp())
    assert A.read_report_file(path)["atividades"][0]["itens"][0]["tipo"] == "html"
    bad = _atividade(os.path.join(tempfile.mkdtemp(), "at"), "",
                     item.replace("quiz.html", "apostila.pdf"))
    with pytest.raises(A.ActivityError, match="deve ser .html"):
        A.load(bad)


def test_importar_progresso_e_entrega(st):
    ana = st.use(st.create_profile("Ana").id)
    src = _atividade(os.path.join(tempfile.mkdtemp(), "Semana 3"))
    # resultado ANTES de importar não conta para a atividade
    st.add_result("ex:g-penta-la", "guitarra", 0, "intermediario", 95, 99, variant="bpm=70",
                  when=1.0)
    z = _zip(src)
    assert z.endswith("semana-3.zip") and A.is_activity_zip(z)
    act = A.import_zip(z, st)
    assert os.path.exists(os.path.join(act.folder, "material", "apostila.pdf"))
    assert act.progress(st) == (0, 6)
    pen = act.items[2]
    assert pen.status(st)["best"] is None
    st.add_result("ex:g-penta-la", "guitarra", 0, "avancado", 78, 85, variant="bpm=70")
    stt = pen.status(st)
    assert not stt["done"] and round(stt["best"].nota) == 78               # meta 80
    st.add_result("ex:g-penta-la", "guitarra", 0, "intermediario", 83, 88, variant="bpm=70")
    assert pen.status(st)["done"]
    st.set_seen(act.id, act.items[1].key)
    assert act.progress(st) == (2, 6)
    # reimportar (o professor mandou de novo) mantém o progresso
    act2 = A.import_zip(z, st)
    assert act2.id == act.id and act2.progress(st) == (2, 6)
    assert len(A.load_all(st)) == 1
    # outro aluno não vê a atividade
    st.use(st.create_profile("Bia").id)
    assert A.load_all(st) == []
    st.use(ana.id)
    # entrega
    out = tempfile.mkdtemp()
    path = A.export_report(act2, st, out)
    text = open(path, encoding="utf-8").read()
    assert "Ana" in text and "Semana 3" in text and "<b>83</b>" in text
    reps = A.read_reports(out)
    assert reps[0]["concluidos"] == 2 and reps[0]["aluno"] == "Ana"
    csv_path = os.path.join(out, "notas.csv")
    summary = A.summarize_reports(out, csv_path)
    assert "Semana 3 — Ana: 2/6" in summary and os.path.exists(csv_path)
    st.remove_activity(act.id)
    assert A.load_all(st) == [] and not os.path.exists(act2.folder)


def test_biblioteca_ignora_zip_de_atividade(st):
    from openjam.library import scan
    d = tempfile.mkdtemp()
    _zip(_atividade(os.path.join(d, "src", "Semana 3")))
    shutil.move(os.path.join(d, "src", "semana-3.zip"), os.path.join(d, "semana-3.zip"))
    shutil.rmtree(os.path.join(d, "src"))
    es = scan([d], cache_file=os.path.join(d, "c.json"), with_demo=False)
    assert es == []
    found = A.find_zips([d])
    assert [f["titulo"] for f in found] == ["Semana 3"] and found[0]["professor"] == "Alisson"


def test_nova_atividade_interativa(st):
    d = tempfile.mkdtemp()
    answers = iter([
        "Escalas", "Alisson", "guitarra", "", "",          # cabeçalho (prazo vazio, meta 70)
        "1", "Afine a guitarra",                            # texto
        "4", "g-penta-mi", "60", "",                        # exercício do OpenJam
        "5", "Riff em Mi", "iniciante",                     # exercício novo de guitarra
        "0 3", "0 2", "0 2", "0 2", "0 3", "0 3",           # forma (pentatônica aberta)
        "Mi", "Em D", "rock", "", "colcheia", "", "",
        "7", os.path.join(EX, "ode_alegria.mid"), "Ode", "1", "80", "",   # partitura
        "0",
    ])
    out = os.path.join(d, "escalas.zip")
    said = []
    path = A.interactive_new(out, ask=lambda _p: next(answers), say=said.append)
    assert path == out
    tmp = tempfile.mkdtemp()
    A.safe_extract(out, tmp)
    act = A.load(tmp)
    assert [i.kind for i in act.items] == ["texto", "exercicio", "exercicio", "musica"]
    assert act.items[1].exercise.bpm == 60
    assert act.items[2].exercise.shape[6] == [0, 3]
    assert act.items[3].tempo_factor == 0.8


# ------------------------------------------------------------------- telas
def test_tela_de_perfis(st):
    from openjam.profile_screen import ProfileScreen
    pygame.init()
    screen = pygame.Surface((1280, 720))
    st.ensure_default({})
    ps = ProfileScreen(st)
    ps.init_fonts()
    ps.draw(screen)
    assert ps.handle_key(pygame.K_n) is None and ps.editor is not None
    ps.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="n"))      # o N que abriu
    for ch in "Bia":
        ps.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    ps.draw(screen)
    key = lambda k, mod=0: ps.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod))
    assert key(pygame.K_RETURN) is None and not ps.editor.editing_name   # nome digitado
    assert ps.editor.key == "codigo"                                     # depois: o código
    key(pygame.K_DOWN)
    assert ps.editor.key == "meta"
    key(pygame.K_RIGHT)                                                  # meta: 60 → 90
    assert ps.editor.goal == 90
    key(pygame.K_DOWN)                                                   # traço
    assert ps.editor.key == "traco"
    key(pygame.K_DOWN); key(pygame.K_RIGHT)                              # fundo
    for _ in range(3):
        key(pygame.K_DOWN)
    assert ps.editor.key == "cabelo"
    before = ps.editor.avatar["cabelo"]
    key(pygame.K_RIGHT)
    assert ps.editor.avatar["cabelo"] != before
    key(pygame.K_r, pygame.KMOD_SHIFT)                                   # sorteio maluco
    ps.draw(screen)
    got = key(pygame.K_RETURN)                                           # salva e entra
    assert isinstance(got, S.Profile) and got.name == "Bia" and st.current.name == "Bia"
    assert got.weekly_goal == 90 and got.avatar["olhos"]
    # editar (F2): trocar nome; ESC cancela sem mudar nada
    ps.reload(got.id)
    ps.handle_key(pygame.K_F2)
    assert ps.editor.name == "Bia"
    key(pygame.K_ESCAPE)
    assert ps.editor is None
    ps.handle_key(pygame.K_DELETE)
    assert ps.confirm_delete
    ps.draw(screen)
    ps.handle_key(pygame.K_s)
    assert [p.name for p in st.profiles()] == ["Padrão"]
    assert ps.handle_key(pygame.K_ESCAPE) == "quit"
    out = os.environ.get("OPENJAM_PERFIS_PNG")
    if out:
        import random
        from openjam import avatar as AV
        rnd = random.Random(7)
        for name, goal, mins in (("Ana Clara", 60, [30, 25, 10]), ("João", 90, [20]),
                                 ("Lia", 0, [])):
            p = st.create_profile(name)
            st.update_prefs(p.id, avatar=AV.random_avatar(rnd=rnd), meta_semanal=goal)
            for k, m in enumerate(mins):
                st.add_practice("x", "voz", m * 60, profile=p.id,
                                day=datetime.date.today() - datetime.timedelta(days=k))
        ps.reload(); ps.sel = 1
        ps.draw(screen); pygame.image.save(screen, out)
        ps.handle_key(pygame.K_F2); ps.editor.row = 5
        ps.draw(screen); pygame.image.save(screen, out.replace(".png", "_editor.png"))


def test_menu_com_atividade(st):
    from openjam.activities import Activity, Item
    from openjam.menu import Menu
    pygame.init()
    screen = pygame.Surface((1280, 720))
    st.use(st.create_profile("Ana").id)
    A.import_zip(_zip(_atividade(os.path.join(tempfile.mkdtemp(), "Semana 3"))), st)
    st.add_result("ex:g-penta-la", "guitarra", 0, "intermediario", 88, 90)   # ★ na lista
    m = Menu([], [], store=st)
    m.init_fonts()
    m.set_instrument(1)
    m.set_mode("estudar")
    assert settings.get("modo") == "estudar" and st.current.prefs["instrumento"] == "guitarra"
    assert isinstance(m.items[0], Activity) and m.items[0].title == "Semana 3"
    m.draw(screen)
    if os.environ.get("OPENJAM_ATIV_PNG"):
        pygame.image.save(screen, os.environ["OPENJAM_ATIV_PNG"].replace(".png", "_lista.png"))
    assert m.handle_key(pygame.K_RETURN) is None and m.open_act is not None
    assert isinstance(m.selected, Item) and m.selected.kind == "video"   # 1º não feito
    m.handle_key(pygame.K_SPACE)                                         # marca visto
    assert m.selected.status(st)["done"]
    m.draw(screen)
    m.handle_key(pygame.K_DOWN)
    assert m.selected.kind == "exercicio" and m.handle_key(pygame.K_RETURN) == "play"
    m.draw(screen)
    if os.environ.get("OPENJAM_ATIV_PNG"):
        pygame.image.save(screen, os.environ["OPENJAM_ATIV_PNG"])
    for _ in range(3):
        m.handle_key(pygame.K_DOWN)
    assert m.selected.kind == "musica"
    m.draw(screen)
    m.handle_key(pygame.K_e)                                             # entrega
    assert "Entrega salva" in m.message[0]
    m.handle_key(pygame.K_ESCAPE)
    assert m.open_act is None and isinstance(m.selected, Activity)
    m.handle_key(pygame.K_DELETE)
    assert m.confirm_remove
    m.draw(screen)
    m.handle_key(pygame.K_ESCAPE)                                       # cancela
    assert not m.confirm_remove and m.activities
    m.handle_key(pygame.K_F7)
    assert m.picker is not None
    m.draw(screen)
    m.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert m.picker is None
    assert m.handle_key(pygame.K_F6) == "trocar_aluno"
    # sessão: o item da atividade vira uma partida com a exigência/voz do professor
    from openjam.session import prepare
    it = m.activities[0].items[5]
    play = prepare(it, "guitarra", "iniciante", st)
    assert play.voice == 0 and play.base.startswith("sha1:") and play.variant == "andamento=0.5"


# ------------------------------------------------------- avatar e meta semanal
def test_itens_de_avatar_renderizam_e_sorteio(st):
    import random
    from openjam import avatar as AV
    pygame.init()
    cat = AV.Catalog(extra_dirs=[os.path.join(EX, "itens_avatar", "natal")])
    assert not cat.errors and len(cat.items) > 50
    for it in cat.items.values():                       # todo item desenha sem erro
        a = AV.default_avatar(); a[it.category] = it.id
        img = AV.render(a, 48, cat)
        assert img.get_size() == (48, 48)
        assert img.get_at((0, 0)).a == 0 and img.get_at((24, 24)).a == 255   # redondo
    assert AV.render(AV.default_avatar(), 40, cat, ring=(0.5, (0, 255, 0), (40, 40, 40))) \
        .get_width() > 40
    rnd = random.Random(1)
    sober = [AV.random_avatar(cat, rnd, fun_chance=0) for _ in range(30)]
    assert not any(cat.get(a[c]) and cat.get(a[c]).fun for a in sober for c in AV.CATEGORY_IDS)
    crazy = [AV.random_avatar(cat, rnd, fun_chance=1) for _ in range(10)]
    assert all(cat.get(a["olhos"]).fun for a in crazy)
    assert AV.normalize({"pele": 99, "lixo": 1})["pele"] == 0          # dado ruim não quebra
    # instrumentos: ícone do Noto como adesivo no canto, por cima do recorte redondo
    gt = cat.get("base/guitarra")
    assert gt.image.endswith("noto/guitarra.png") and gt.sticker and gt.box == (62, 62, 38, 38)
    a = AV.default_avatar(); a["instrumento"] = "base/guitarra"
    def outside(img):                                  # pixels visíveis fora do círculo
        return sum(1 for x in range(100) for y in range(100)
                   if (x - 49.5) ** 2 + (y - 49.5) ** 2 > 51 ** 2 and img.get_at((x, y)).a > 40)
    assert outside(AV.render(a, 100, cat)) > 30        # o adesivo passa da borda
    a["instrumento"] = None
    assert outside(AV.render(a, 100, cat)) == 0


def test_itens_da_epoca_e_instalacao(st):
    from openjam import avatar as AV
    natal = os.path.join(EX, "itens_avatar", "natal")
    cat = AV.Catalog(extra_dirs=[natal])
    gorro = cat.get("natal/gorro-noel")
    assert gorro.available(datetime.date(2026, 12, 20)) and gorro.available(datetime.date(2027, 1, 3))
    assert not gorro.available(datetime.date(2027, 3, 1))
    assert "natal/gorro-noel" in cat.options("chapeu", datetime.date(2026, 12, 20))
    março = cat.options("chapeu", datetime.date(2027, 3, 1))
    assert "natal/gorro-noel" not in março
    assert "natal/gorro-noel" in cat.options("chapeu", datetime.date(2027, 3, 1),
                                             keep="natal/gorro-noel")   # quem usa, continua
    # instalar o zip (sem nada estranho dentro)
    d = tempfile.mkdtemp()
    z = os.path.join(d, "natal.zip")
    with zipfile.ZipFile(z, "w") as f:
        f.write(os.path.join(natal, "avatar.toml"), "natal/avatar.toml")
        f.writestr("natal/script.py", "import os")
    assert AV.is_pack_zip(z)
    name, n = AV.install_pack(z)
    assert name == "Natal" and n == 5
    inst = os.path.join(AV.packs_dir(), "natal")
    assert os.listdir(inst) == ["avatar.toml"]
    assert "natal/sino" in AV.catalog().items
    bad = os.path.join(d, "ruim.zip")
    with zipfile.ZipFile(bad, "w") as f:
        f.writestr("avatar.toml", 'id = "x"\n[[item]]\nid = "a"\ncategoria = "sapato"\n')
    with pytest.raises(AV.AvatarError, match="categoria"):
        AV.install_pack(bad)
    with zipfile.ZipFile(bad, "w") as f:
        f.writestr("avatar.toml", 'id = "x"\n[[item]]\nid = "a"\ncategoria = "chapeu"\n'
                   'formas = [{ tipo = "estrela", x = 1 }]\n')
    with pytest.raises(AV.AvatarError, match="tipo desconhecido"):
        AV.install_pack(bad)


def test_meta_semanal_e_sequencia(st):
    ana = st.create_profile("Ana")
    hoje = datetime.date(2026, 12, 10)                 # quinta-feira
    dia = lambda n: hoje - datetime.timedelta(days=n)
    for n, mins in ((0, 20), (1, 15), (2, 10), (4, 30), (7, 40)):
        st.add_practice("x", "voz", mins * 60, profile=ana.id, day=dia(n))
    assert st.week_seconds(ana.id, hoje) == (20 + 15 + 10) * 60     # semana desde segunda (7/12)
    st.update_prefs(ana.id, meta_semanal=60)
    assert st.profile(ana.id).weekly_goal == 60


def test_sequencia_com_folga_e_protecoes(st):
    bia = st.create_profile("Bia")
    d0 = datetime.date(2026, 11, 30)                   # segunda
    day = lambda n: d0 + datetime.timedelta(days=n)
    for n in range(7):                                 # semana inteira: ganha 1 proteção
        st.add_practice("x", "voz", 120, profile=bia.id, day=day(n))
    info = st.streak(bia.id, day(7))                   # segunda seguinte, ainda sem prática
    assert (info.days, info.today, info.protections, info.free_off) == (7, False, 1, True)
    # seg (7) e ter (8) sem prática: a folga salva a segunda, a proteção salva a terça
    for n in (9, 10):
        st.add_practice("x", "voz", 120, profile=bia.id, day=day(n))
    info = st.streak(bia.id, day(10))
    assert (info.days, info.today, info.protections, info.free_off) == (9, True, 0, False)
    assert info.protected == [day(7), day(8)] and info.best == 9
    assert st.streak(bia.id, day(11)).days == 9        # sexta: hoje ainda não é falta
    assert st.streak(bia.id, day(12)).days == 0        # sábado: sexta faltou sem defesa
    assert st.streak(bia.id, day(12)).best == 9


def test_comemora_meta_da_semana(st):
    from openjam.celebrate import Celebration
    o = S.Outcome(70, False, False, S.Best(80, 85, 0, 1, "Ana"), S.Best(80, 85, 0, 1, "Ana"),
                  goal_min=60, week_before=50 * 60, week_after=62 * 60, streak_days=4)
    o._me = 1
    c = Celebration(o, 0.0)
    assert c.cheers and not c.is_record and c.parts
    texts = [t for t, _c, _s in c.lines()]
    assert "Meta da semana batida: 62 de 60 min!" in texts
    assert "4 dias seguidos praticando" in texts
    o.week_before = 63 * 60                             # já tinha batido: não comemora de novo
    assert not Celebration(o, 0.0).cheers


def test_pacote_de_exercicios_pela_linha_de_comando(st, capsys):
    from openjam.__main__ import main
    assert main(["--pacotes"]) == 0
    assert "openjam:voz-iniciante" in capsys.readouterr().out
    assert main(["--importar", "openjam:voz-iniciante", "--perfil", "Ana"]) == 0
    S.reset_for_tests()
    s2 = S.get(); s2.use(s2.find_profile("Ana").id)
    acts = A.load_all(s2)
    assert [a.title for a in acts] == ["Exercícios de canto — Iniciante"]
    assert acts[0].for_instrument("voz") and not acts[0].for_instrument("guitarra")
    assert main(["--instalar-itens", os.path.join(EX, "ode_alegria.mid")]) == 1


def test_importar_nao_trava_a_janela(st):
    """Importar e carregar rodam numa thread; a janela continua respondendo."""
    import time as _t
    from openjam.menu import Menu
    pygame.init()
    screen = pygame.display.set_mode((1280, 720))
    st.use(st.create_profile("Ana").id)
    m = Menu([], [], store=st)
    m.init_fonts()
    m._screen, m.closed = screen, False
    t0 = _t.perf_counter()
    act = m.busy("teste", lambda: A.import_zip("openjam:guitarra-avancado", st))
    assert act.title.startswith("Exercícios de guitarra") and _t.perf_counter() - t0 < 2
    with pytest.raises(A.ActivityError):
        m.busy("teste", lambda: A.import_zip("openjam:nao-existe", st))
    # conferir uma atividade não gera o áudio do acompanhamento (era o que travava)
    t0 = _t.perf_counter()
    for _ in range(5):
        A.load_all(st)
    assert _t.perf_counter() - t0 < 1.0
    pygame.display.quit()


# ----------------------------------------------------- turma: código e entrega
def test_codigo_do_aluno(st):
    ana = st.create_profile("Ana")
    assert len(ana.code) == 6 and all(c in S.CODE_ALPHABET for c in ana.code)
    assert st.find_by_code(S.fmt_code(ana.code).lower()).id == ana.id   # aceita k7m-q2p
    bia = st.create_profile("Bia")
    with pytest.raises(ValueError, match="já é de Ana"):
        st.set_code(bia.id, ana.code)
    with pytest.raises(ValueError, match="6 letras"):
        st.set_code(bia.id, "XYZ")
    assert st.set_code(bia.id, "abc 234") == "ABC234" and st.profile(bia.id).code == "ABC234"


def test_migra_pratica_dia_antiga(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setenv("OPENJAM_CONFIG", str(tmp_path / "c.json"))
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE perfis (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL UNIQUE,
            cor INTEGER NOT NULL DEFAULT 0, criado REAL NOT NULL, usado REAL NOT NULL DEFAULT 0,
            prefs TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE pratica_dia (perfil INTEGER NOT NULL, dia TEXT NOT NULL,
            segundos REAL NOT NULL DEFAULT 0, PRIMARY KEY (perfil, dia));
        INSERT INTO perfis (nome, criado) VALUES ('Ana', 0);
        INSERT INTO pratica_dia VALUES (1, '2026-12-10', 600);
    """)
    con.commit(); con.close()
    s = S.Store(str(db))
    p = s.find_profile("Ana")
    assert len(p.code) == 6                                   # ganhou um código
    assert s.day_seconds(p.id) == {"2026-12-10": 600}
    assert s.local_days(p.id) == {"2026-12-10": 600}         # ficou como prática daqui
    s.close()


def _maquina(tmp_path, nome, mid):
    s = S.Store(str(tmp_path / f"{nome}.sqlite"))
    s._machine = mid
    return s


def test_entrega_de_casa_atualiza_o_perfil_na_escola(tmp_path, st):
    from openjam.medals import earned_ids
    hoje = datetime.date.today()
    ontem = hoje - datetime.timedelta(days=1)
    escola = _maquina(tmp_path, "escola", "aaaaaaaa11111111")
    casa = _maquina(tmp_path, "casa", "bbbbbbbb22222222")
    # professor cria a aluna e passa o código; na escola ela pratica 10 min hoje
    ana_e = escola.create_profile("Ana Clara")
    escola.add_practice("x", "voz", 600, profile=ana_e.id, day=hoje)
    # em casa: outro nome, o código da escola, 30 min ontem e 20 hoje, avatar e um recorde
    ana_c = casa.create_profile("Ana")
    casa.set_code(ana_c.id, S.fmt_code(ana_e.code))
    casa.use(ana_c.id)
    casa.add_practice("x", "voz", 1800, day=ontem)
    casa.add_practice("x", "voz", 1200, day=hoje)
    casa.add_result("ex:v-tercas", "voz", 0, "avancado", 95, 97)
    casa.update_prefs(ana_c.id, avatar={"fundo": 4, "cabelo": "base/black"})
    path = A.export_report(None, casa, str(tmp_path / "entregas"))
    html_text = open(path, encoding="utf-8").read()
    assert "Entrega de Ana" in html_text and S.fmt_code(ana_e.code) in html_text
    assert "nota-90" in earned_ids(casa, ana_c.id)
    # professor recebe: a prática de casa soma à da escola
    p, msg = A.receive(path, escola)
    assert p.id == ana_e.id and p.name == "Ana Clara" and "recebida" in msg
    assert escola.day_seconds(ana_e.id) == {ontem.isoformat(): 1800,
                                            hoje.isoformat(): 1200 + 600}
    assert escola.profile(ana_e.id).avatar["cabelo"] == "base/black"
    assert "nota-90" in earned_ids(escola, ana_e.id)        # medalha ganha em casa
    assert escola.streak(ana_e.id).days == 2
    # receber de novo não duplica; uma entrega nova substitui a de antes
    A.receive(path, escola)
    assert escola.day_seconds(ana_e.id)[hoje.isoformat()] == 1800
    casa.add_practice("x", "voz", 300, day=hoje)
    A.receive(A.export_report(None, casa, str(tmp_path / "entregas2")), escola)
    assert escola.day_seconds(ana_e.id)[hoje.isoformat()] == 1200 + 300 + 600
    # a escola não reenvia a prática de casa na entrega dela
    escola.use(ana_e.id)
    assert escola.local_days(ana_e.id) == {hoje.isoformat(): 600}
    # erros: entrega da própria máquina, código desconhecido
    with pytest.raises(A.ActivityError, match="mesmo computador"):
        A.receive(A.export_report(None, escola, str(tmp_path / "e3")), escola)
    casa.set_code(ana_c.id, "ZZZ222")
    with pytest.raises(A.ActivityError, match="nenhum aluno com o código ZZZ-222"):
        A.receive(A.export_report(None, casa, str(tmp_path / "e4")), escola)
    # o resumo do professor mostra a prática da semana
    assert "of practice this week" in A.summarize_reports(str(tmp_path / "entregas2"))
    escola.close(); casa.close()


def test_medalhas(st):
    from openjam import medals as MD
    ana = st.use(st.create_profile("Ana").id)
    d0 = datetime.date(2026, 11, 28)                     # sábado
    for n in range(8):
        st.add_practice("x", "voz", 600, day=d0 + datetime.timedelta(days=n))
    st.add_result("ex:a", "voz", 0, "intermediario", 100, 100)
    won = {m.id for m, w, _p, _c in MD.compute(st, ana.id) if w}
    assert {"primeira", "hora-1", "seq-7", "fds", "nota-90", "nota-100"} <= won
    assert "avancado" not in won and "hora-10" not in won
    prog = {m.id: p for m, _w, p, _c in MD.compute(st, ana.id)}
    assert 0.1 < prog["hora-10"] < 0.2                    # 80 de 600 min
    fresh = MD.new_medals(st, ana.id)
    assert {m.id for m in fresh} == won and MD.new_medals(st, ana.id) == []   # só uma vez


def test_telas_turma_e_conquistas(st):
    from openjam.class_screen import ClassScreen, MedalsScreen, ranking
    from openjam.profile_screen import ProfileScreen
    pygame.init()
    screen = pygame.Surface((1280, 720))
    a, b, c = (st.create_profile(n) for n in ("Ana", "Bia", "Caio"))
    hoje = datetime.date.today()
    st.add_practice("x", "voz", 1500, profile=b.id, day=hoje)
    st.add_practice("x", "voz", 600, profile=a.id, day=hoje)
    st.update_prefs(a.id, meta_semanal=30)
    assert [p.name for p, _s in ranking(st)] == ["Bia", "Ana", "Caio"]
    # mês: conta também o começo do mês (Caio praticou muito no dia 1)
    d1 = hoje.replace(day=1)
    if d1 < hoje - datetime.timedelta(days=hoje.weekday()):          # dia 1 fora desta semana
        st.add_practice("x", "voz", 5000, profile=c.id, day=d1)
        assert [p.name for p, _s in ranking(st)][-1] == "Caio"
        assert [p.name for p, _s in ranking(st, period="mes")][0] == "Caio"
    from openjam.class_screen import month_range
    assert month_range(1, datetime.date(2026, 1, 15)) == (datetime.date(2025, 12, 1),
                                                          datetime.date(2025, 12, 31))
    ps = ProfileScreen(st)
    ps.init_fonts()
    ps.handle_key(pygame.K_t)
    assert isinstance(ps.sub, ClassScreen)
    ps.draw(screen)
    if os.environ.get("OPENJAM_TURMA_PNG"):
        pygame.image.save(screen, os.environ["OPENJAM_TURMA_PNG"])
    ps.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0))
    ps.draw(screen)                                       # semana passada
    ps.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0))
    assert ps.sub.period == "mes" and ps.sub.offset == 0
    ps.draw(screen)
    ps.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
    assert ps.sub is None
    ps.handle_key(pygame.K_c)
    assert isinstance(ps.sub, MedalsScreen)
    ps.draw(screen)
    if os.environ.get("OPENJAM_TURMA_PNG"):
        pygame.image.save(screen, os.environ["OPENJAM_TURMA_PNG"].replace(".png", "_medalhas.png"))


def test_turma_pela_linha_de_comando(tmp_path, st, capsys):
    from openjam.__main__ import main
    assert main(["--perfil", "Ana", "--codigo", "abc-234"]) == 0   # define o código e sai
    S.reset_for_tests()
    s1 = S.get()
    code = s1.find_profile("Ana").code
    assert code == "ABC234"
    s1._machine = "cccccccc33333333"
    casa = _maquina(tmp_path, "casa", "dddddddd44444444")
    p = casa.create_profile("Ana"); casa.set_code(p.id, code); casa.use(p.id)
    casa.add_practice("x", "voz", 900)
    f = A.export_report(None, casa, str(tmp_path / "ent"))
    S.reset_for_tests()
    capsys.readouterr()
    assert main(["--receber", str(tmp_path / "ent")]) == 0
    assert "✔ Ana" in capsys.readouterr().out
    assert main(["--turma"]) == 0
    out = capsys.readouterr().out
    assert "This week" in out and "This month" in out and "15 min" in out
    casa.close()


def test_tracos_do_dicebear(st):
    import copy
    import random
    from openjam import avatar as AV
    from openjam import tracos as T
    from openjam.avatar_editor import ProfileEditor
    pygame.init()
    assert T.available()
    assert [t for t, _n in AV.tracos()] == ["openjam", "open-peeps", "adventurer", "micah"]
    assert "Pablo Stanley" in T.credit("open-peeps") and "CC BY 4.0" in T.credit("micah")
    for tr, _n in T.STYLES:
        a = AV.random_avatar(rnd=random.Random(1), traco=tr)
        a["instrumento"] = "base/guitarra"
        img = AV.render(a, 64)
        assert img.get_size() == (64, 64) and img.get_at((32, 32)).a == 255
        c = T.normalize(tr, {"partes": {"naoexiste": "x"}, "cores": {"skin": "zzzzzz"}})
        assert set(c["partes"]) == {p for p, _l, _o, _v in T.parts(tr)}
    # editor: trocar de traço, mexer, voltar — cada traço guarda as próprias escolhas
    p = st.create_profile("Ana")
    ed = ProfileEditor(st, p, random.Random(3))
    K = lambda k, m=0: ed.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=m))
    ed.row = [k for k, _n in ed.rows].index("traco")
    K(pygame.K_RIGHT)
    assert ed.traco == "open-peeps" and "db:head" in [k for k, _n in ed.rows]
    ed.row = [k for k, _n in ed.rows].index("db:head")
    before = ed.value()
    K(pygame.K_RIGHT)
    head = ed.value()
    assert head != before and ed.label("db:head", head).startswith("Opção")
    ed.row = [k for k, _n in ed.rows].index("traco")
    K(pygame.K_LEFT)                                    # volta ao OpenJam
    assert ed.traco == "openjam" and "cabelo" in [k for k, _n in ed.rows]
    K(pygame.K_RIGHT)
    assert ed.traco == "open-peeps" and ed._db()["partes"]["head"] == head
    saved = K(pygame.K_RETURN) if False else ed.save()
    assert saved.avatar["traco"] == "open-peeps"
    # sem os pacotes do DiceBear: desenha no traço do OpenJam, sem quebrar
    T._ok = False
    try:
        assert AV.tracos() == [AV.TRACO_OPENJAM]
        AV._cache.clear()
        assert AV.render(saved.avatar, 48).get_size() == (48, 48)
    finally:
        T._ok = None
        AV._cache.clear()


def test_atividade_de_baixo(st):
    """Baixo nas atividades: partitura com a trilha de baixo; exercício novo ainda não."""
    d = tempfile.mkdtemp()
    _atividade(d, items='''
[[item]]
tipo = "musica"
titulo = "Ode no baixo"
arquivo = "musicas/ode.mid"
''')
    path = os.path.join(d, A.MANIFEST)
    txt = open(path, encoding="utf-8").read().replace('instrumento = "guitarra"',
                                                       'instrumento = "baixo"')
    open(path, "w", encoding="utf-8").write(txt)
    act = A.load(d)
    assert act.items[0].instrument == "baixo"
    assert act.for_instrument("baixo") and not act.for_instrument("guitarra")
    with open(path, "a", encoding="utf-8") as f:
        f.write('\n[[item]]\ntipo = "exercicio"\nforma = { 4 = [5, 8], 3 = [5, 7] }\n')
    with pytest.raises(A.ActivityError, match="no baixo"):
        A.load(d)
