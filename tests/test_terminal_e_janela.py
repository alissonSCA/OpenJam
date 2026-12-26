"""Terminal em inglês (com os nomes antigos das opções valendo) e a janela em tela cheia."""
import os
import re

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from openjam import display, i18n, settings
from openjam.cli import parser


def test_nomes_em_ingles_e_em_portugues():
    p = parser()
    a = p.parse_args(["x.gp5", "--instrument", "guitar", "--level", "advanced", "--teacher"])
    b = p.parse_args(["x.gp5", "--instrumento", "guitarra", "--nivel", "avancado", "--professor"])
    assert vars(a) == vars(b)
    assert (a.instrumento, a.nivel, a.professor) == ("guitarra", "avancado", True)
    with pytest.raises(SystemExit):
        p.parse_args(["--instrument", "tuba"])


def test_toda_opcao_que_o_programa_usa_existe():
    import openjam.__main__ as M
    usados = set(re.findall(r"\ba\.([a-z_0-9]+)\b", open(M.__file__, encoding="utf-8").read()))
    assert not usados - set(vars(parser().parse_args([])))


def test_terminal_em_ingles_sem_mudar_a_interface(capsys):
    from openjam.__main__ import main
    i18n.set_language("pt", save=False)
    for args in (["--packs"], ["--pacotes"], ["--info", "exemplos/ode_alegria_dueto.txt"], ["--exercises"]):
        assert main(args) == 0
        out = capsys.readouterr().out
        assert out and not re.search(r"[ãçõáéíóú]", out.replace("Ode à Alegria", "")), out[:300]
        assert i18n.language() == "pt"                 # a interface continua em português


def test_janela_e_f11(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJAM_CONFIG", str(tmp_path / "c.json"))
    pygame.init()
    s = display.open_window()
    assert s.get_size() == (1280, 720)
    cheia = display.is_full()
    pygame.event.clear()
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=0, unicode=""))
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a, mod=0, unicode="a"))
    teclas = [e.key for e in display.events() if e.type == pygame.KEYDOWN]
    assert teclas == [pygame.K_a]                      # o F11 não chega às telas
    assert settings.get(display.KEY) == display.is_full()
    assert cheia == display.wanted() or cheia != display.is_full()
    monkeypatch.setattr(display, "force_windowed", True)
    display.open_window()
    assert not display.is_full()


def test_esc_fecha_quando_abre_direto_no_modo_professor(tmp_path):
    from openjam import teacher as T
    from openjam.store import Store
    pygame.init()
    screen = pygame.display.set_mode((1280, 720))
    st = Store(str(tmp_path / "db.sqlite"))
    for direto, tecla, quer in ((True, pygame.K_ESCAPE, "quit"), (True, pygame.K_a, "voltar"),
                                (False, pygame.K_ESCAPE, "voltar")):
        pygame.event.clear()
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=tecla, mod=0, unicode=""))
        assert T.enter_teacher(screen, st, {}, direct=direto) == quer
