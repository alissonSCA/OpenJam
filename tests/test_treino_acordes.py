"""Treino de acordes: o ouvido (certo × errado), a contagem, as telas e as atividades."""
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import numpy as np
import pygame
import pytest

from openjam import activities as A
from openjam import teacher as T
from openjam import ui
from openjam.activity_editor import ActivityEditor
from openjam.audio_io import FileInput
from openjam.backing import _NAMES_EN, QUALITIES, parse_chord
from openjam.chords import chord_name, shape_for, shape_notes
from openjam.drill import ChordEar, Drill, DrillError, Run
from openjam.drill_screen import DrillForm, DrillScreen, DrillSetup
from openjam.guitar import synth_pluck
from openjam.midi_in import ScriptedInput
from openjam.session import Play, attach
from openjam.store import Store

SR = 44100
OPEN = ["C", "D", "Dm", "E", "Em", "G", "A", "Am"]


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
    st = Store(str(tmp_path / "db.sqlite"))
    st.use(st.create_profile("Ana").id)
    return st


def strums(hits, dur, seed=0, spread=0.03):
    """[(instante, [(midi, corda)…])] → áudio; cada corda soa até ser tocada de novo."""
    rng = np.random.default_rng(seed)
    out = rng.normal(0, .0006, int(dur * SR))
    strings = {}
    for t, notes in hits:
        for i, (m, c) in enumerate(notes):
            strings.setdefault(c, []).append((t + i * spread / max(1, len(notes) - 1), m))
    for evs in strings.values():
        for j, (t, m) in enumerate(evs):
            end = evs[j + 1][0] if j + 1 < len(evs) else dur
            x = synth_pluck(m, min(2.0, end - t), SR, amp=.09 * rng.uniform(.6, 1.1), fund_gain=.6,
                            seed=int(rng.integers(1e6)))
            i = int(t * SR)
            out[i:i + len(x)] += x[:len(out) - i]
    return out.astype(np.float32)


def fret(name):
    return [(m, c) for m, c, _f in shape_notes(shape_for(name))]


def heard(chords, want, x, since=0.0):
    ear = ChordEar(chords)
    src = FileInput(x, SR)
    ear.expect(want, since)
    for t in np.arange(0.02, len(x) / SR, 1 / 60):
        on = ear.feed(src.latest(ear.frame, t), t)
        if on is not None:
            return on
    return None


# --------------------------------------------------------------- formas
def test_toda_cifra_tem_forma_tocavel():
    for root in _NAMES_EN:
        for q in QUALITIES:
            sh = shape_for(root + q)
            pcs = {m % 12 for m, _c, _f in shape_notes(sh)}
            pc, _ = parse_chord(root + q)
            full = {(pc + i) % 12 for i in QUALITIES[q]}
            fifth = {(pc + 7) % 12} if len(full) == 4 else set()     # o C7 aberto não tem a quinta
            assert full - fifth <= pcs <= full, (root + q, sh)
            pressed = [f for f in sh.values() if f]
            assert max(pressed) - min(pressed) <= 3 and max(pressed) <= 14, (root + q, sh)
    assert chord_name(m for m, _c in fret("F#m")) == "F#m"


def test_dedos_da_pestana():
    from openjam.chords import barre, fingers
    assert fingers(shape_for("F")) == {6: 1, 5: 3, 4: 4, 3: 2, 2: 1, 1: 1}
    assert fingers(shape_for("Bm")) == {5: 1, 4: 3, 3: 4, 2: 2, 1: 1}
    assert barre(shape_for("F")) == (1, 6, 1) and barre(shape_for("Am")) is None


# ---------------------------------------------------------------- ouvido
@pytest.mark.parametrize("name", OPEN + ["F", "Bm", "B7", "Am7", "G5"])
def test_acorde_certo_e_reconhecido(name):
    chords = OPEN + ["F", "Bm", "B7", "Am7", "G5"]
    on = heard(chords, name, strums([(0.3, fret(name))], 1.2))
    assert on is not None and abs(on - 0.3) < 0.05


@pytest.mark.parametrize("want,played", [("C", "Am"), ("Am", "C"), ("Em", "G"), ("G", "Em"), ("E", "Em"),
                                         ("Em", "E"), ("D", "Dm"), ("Dm", "D"), ("A", "Am"), ("C", "Em")])
def test_acorde_parecido_nao_vale(want, played):
    assert heard(OPEN, want, strums([(0.3, fret(played))], 1.2)) is None


def test_o_que_nao_e_acorde_nao_vale():
    for name in OPEN:
        assert heard(OPEN, name, strums([(0.3, fret(name)[:1])], 1.2)) is None, name        # uma corda
    for name in ("E", "Em", "A", "Am", "D", "Dm"):                       # sem a terça: maior ou menor?
        root, fifth = fret(name)[:2]
        assert heard(OPEN, name, strums([(0.3, [root, fifth])], 1.2)) is None, name
    rng = np.random.default_rng(1)
    x = rng.normal(0, .0006, SR)
    x[13000:17000] += rng.normal(0, .2, 4000) * np.exp(-np.arange(4000) / 900)          # abafado
    assert heard(OPEN, "E", x.astype(np.float32)) is None
    assert heard(OPEN, "E", np.zeros(SR, np.float32)) is None


def test_so_vale_batida_depois_que_o_acorde_apareceu():
    x = strums([(0.3, fret("C"))], 1.6)
    assert heard(OPEN, "C", x, since=0.5) is None


# --------------------------------------------------------------- regras
def test_sequencia_nunca_repete_e_mostra_todos():
    d = Drill(["C", "G", "Am", "D"])
    g = d.sequence(random.Random(2))
    seq = [next(g) for _ in range(40)]
    assert all(a != b for a, b in zip(seq, seq[1:]))
    assert all(set(seq[i:i + 4]) == set(d.chords) for i in range(0, 40, 4))
    g = Drill(["C", "G", "Am"], order="fixa").sequence()
    assert [next(g) for _ in range(5)] == ["C", "G", "Am", "C", "G"]


def test_tempo_de_analise_nao_conta():
    r = Run(Drill(["C", "G"], 2, 5), 10.0, random.Random(1))
    r.hit(11.0, 11.15)
    assert r.left(11.15) == pytest.approx(4.0)               # só o 1 s até a batida
    assert r.hits[0][1] == pytest.approx(1.0)
    r.check_time(15.2, pending=15.1)                         # tocou a tempo, ainda em análise
    assert not r.done
    r.hit(15.1, 15.25)
    assert r.done and r.won and r.grade == 100
    assert r.used(99) == pytest.approx(1.0 + 15.1 - 11.15)


def test_tempo_acaba():
    r = Run(Drill(["C", "G"], 4, 5), 0.0)
    r.hit(1.0, 1.0)
    r.check_time(4.9)
    assert not r.done
    r.check_time(5.0)
    assert r.done and not r.won and r.grade == 25


@pytest.mark.parametrize("sp,msg", [({"acordes": ["C"]}, "2 acordes"), ({"acordes": ["C", "H9"]}, "H9"),
                                    ({"acordes": ["C", "G"], "quantidade": 0}, "quantidade"),
                                    ({"acordes": ["C", "G"], "segundos": "dez"}, "segundos"),
                                    ({"acordes": ["C", "G"], "ordem": "x"}, "ordem"),
                                    ({"acordes": ["C", "G"], "instrumento": "voz"}, "guitarra")])
def test_treino_mal_escrito(sp, msg):
    with pytest.raises(DrillError, match=msg):
        Drill.from_spec(sp)


def test_padrao_e_escrita_brasileira():
    d = Drill.from_spec({"acordes": "C7M B° F♯m Db C#"})
    assert d.chords == ["Cmaj7", "Bdim", "F#m", "Db"]        # Db e C# são o mesmo
    assert (d.count, d.seconds) == (20, 30)
    assert Drill.from_spec(d.to_spec()) == d


# ----------------------------------------------------------------- telas
def key(view, k, mod=0):
    return view.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode=""))


def click(view, what, screen):
    view.hits.clear()
    view.draw(screen)
    r = next(r for r, w in reversed(view.hits.items) if w == what)
    return view.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=r.center))


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def play(view, clock, until, screen=None):
    while clock.t < until and view.state != "fim":
        view.tick()
        clock.t += 1 / 60
    if screen is not None:
        view.draw(screen)


def test_treino_inteiro_com_som(screen, store):
    """Toca certo, um errado no meio (não avança), o certo de novo; guarda no perfil."""
    d = Drill(["Em", "C", "G"], 6, 20, "fixa")
    seq = ["Em", "C", "Am", "G", "Em", "C", "G"]             # o Am no lugar do G não conta
    x = strums([(4.0 + i, fret(c)) for i, c in enumerate(seq)], 13)
    clock = Clock()
    v = DrillScreen(d, FileInput(x, SR), SR, clock=clock)
    attach(v, Play(None, "guitarra", "iniciante", "atx:teste", "", "Treino"), store)
    v.draw(screen)
    assert key(v, pygame.K_SPACE) is None
    play(v, clock, 6.5, screen)
    assert [c for c, _ in v.run.hits] == ["Em", "C"] and v.run.current == "G"
    play(v, clock, 12.9)
    assert v.state == "fim" and v.run.won
    v.draw(screen)
    assert store.best("atx:teste", "guitarra", None, "iniciante").nota == 100
    assert v.run.slowest()[0][0] == "G"                      # o que teve o erro demorou mais
    assert 6 < v.practice_seconds < 9
    click(v, "comecar", screen)
    assert v.state == "contagem"


def test_tempo_esgotado_guarda_o_parcial(screen, store):
    clock = Clock()
    x = strums([(3.5, fret("Em")), (4.5, fret("Am"))], 6)
    v = DrillScreen(Drill(["Em", "Am"], 4, 5, "fixa"), FileInput(x, SR), SR, clock=clock)
    attach(v, Play(None, "guitarra", "iniciante", "atx:t", "", "Treino"), store)
    v.begin()
    play(v, clock, 20)
    v.draw(screen)
    assert v.state == "fim" and not v.run.won and v.result()[0] == 50


def test_treino_no_teclado(screen):
    clock = Clock()
    ev = [(3.5, 60, 90, .4), (3.5, 64, 90, .4), (3.52, 67, 90, .4),         # C
          (4.5, 57, 90, .4), (4.5, 60, 90, .4), (4.5, 65, 90, .4),          # F/A: errado
          (5.5, 59, 90, .4), (5.5, 62, 90, .4), (5.5, 67, 90, .4),          # G/B
          (6.5, 48, 90, .4), (6.5, 64, 90, .4), (6.5, 67, 90, .4)]          # C aberto
    v = DrillScreen(Drill(["C", "G"], 3, 10, "fixa", instrument="teclado"), ScriptedInput(ev), clock=clock)
    v.draw(screen)
    v.begin()
    play(v, clock, 5.0, screen)
    assert len(v.run.hits) == 1
    play(v, clock, 9)
    assert v.run.won


def test_professor_escolhe(screen, store):
    v = DrillSetup()
    assert v.form.count == 20 and v.form.seconds == 30
    click(v, ("dr_limpar", None), screen)
    assert key(v, pygame.K_SPACE) is None                    # sem acordes não começa
    for c in ("C", "G", "F#m"):
        click(v, ("dr_acorde", c), screen)
    click(v, ("dr_acorde", "G"), screen)
    click(v, ("dr_qtd", -5), screen)
    click(v, ("dr_seg", 10), screen)
    click(v, ("dr_ordem", "fixa"), screen)
    click(v, ("dr_desenho", False), screen)
    what, d = click(v, "comecar", screen)
    assert what == "comecar" and d == Drill(["C", "F#m"], 15, 40, "fixa", False)
    assert DrillSetup().form.drill() == d                    # lembra da última escolha


def test_grupos_de_acordes(screen):
    f = DrillForm(Drill(["Em", "F"]))
    f.choose("dr_grupo", "primeiros")
    assert f.chosen == ["Em", "F", "Am", "E"]
    f.choose("dr_grupo", "primeiros")
    assert f.chosen == ["F"]


def test_ferramentas_de_aula_abrem_o_treino(screen, store, monkeypatch):
    got = iter(["treino", ("comecar", "D"), "voltar", "voltar"])
    monkeypatch.setattr(ui, "run_screen", lambda s, v, fps=30: next(got))
    asked = []
    T._run_classroom(screen, {"treino": lambda s, d: asked.append(d)})
    assert asked == ["D"]


# ------------------------------------------------------------ atividades
def test_editor_cria_e_edita_o_treino(screen, store):
    ed = ActivityEditor(store)
    ed.title.value = "Semana 1"
    ed.instrument = "guitarra"
    click(ed, ("novo", "acordes"), screen)
    assert ed.modal == "acordes"
    click(ed, ("dr_grupo", "abertos"), screen)
    click(ed, ("dr_qtd", 5), screen)
    click(ed, "ok_modal", screen)
    assert ed.modal is None and ed.items[0]["quantidade"] == 25
    assert "25" in ed.item_detail(ed.items[0])
    click(ed, ("editar", 0), screen)
    click(ed, ("dr_seg", 10), screen)
    key(ed, pygame.K_RETURN)
    assert len(ed.items) == 1 and ed.items[0]["segundos"] == 40
    ed.save()
    act = A.import_zip(ed.saved, store)
    it = act.items[0]
    assert it.drill.count == 25 and it.drill.seconds == 40 and "Am" in it.drill.chords
    assert act.for_instrument("guitarra") and it.playable and it.meta == 100
    ed2 = ActivityEditor(store)
    ed2.open_zip(ed.saved)                                   # reabre para editar
    assert ed2.items[0]["acordes"] == ed.items[0]["acordes"]
    ed.close(), ed2.close()


def test_resultado_na_atividade_e_na_entrega(store, screen, tmp_path):
    folder = tmp_path / "ativ"
    folder.mkdir()
    (folder / "atividade.toml").write_text(A.dump_manifest(
        {"titulo": "Acordes", "instrumento": "guitarra", "meta": 70},
        [{"tipo": "acordes", "acordes": ["C", "G", "Am"], "quantidade": 20, "segundos": 30}]),
        encoding="utf-8")
    path, _ = A.pack(str(folder))
    it = A.import_zip(path, store).items[0]
    base, var = it.record_key(store)
    store.add_result(base, "guitarra", 0, "iniciante", 85, 85, variant=var)
    assert not it.status(store)["done"]                      # 17 de 20: a meta 70 não vale aqui
    rep = A.report(it.activity, store)["itens"][0]
    assert rep["treino"] == {"quantidade": 20, "segundos": 30, "acertos": 17}
    html = open(A.export_report(None, store, str(tmp_path)), encoding="utf-8").read()
    assert "17 de 20 acordes" in html
    store.add_result(base, "guitarra", 0, "iniciante", 100, 100, variant=var)
    assert it.status(store)["done"]
    from openjam.menu import Menu
    m = Menu([], [], store=store)
    m.init_fonts()
    m.set_instrument(1)
    m.set_mode("estudar")
    m.open_activity(m.items[0])
    m.draw(screen)
    assert m.activate_item(m.selected) == "play" and m.selected.drill.count == 20


def test_erro_do_treino_diz_qual_item(tmp_path):
    (tmp_path / "atividade.toml").write_text(
        'titulo = "x"\n[[item]]\ntipo = "acordes"\nacordes = ["C"]\n', encoding="utf-8")
    with pytest.raises(A.ActivityError, match="item 1.*2 acordes"):
        A.load(str(tmp_path))
