"""Desenho na resolução do monitor (hidpi): as telas continuam em 1280 × 720 unidades."""
import pygame
import pytest

from openjam import display, hidpi


@pytest.fixture
def tela():
    pygame.init()
    pygame.display.set_mode((1920, 1080))
    yield hidpi.install(1.5)
    hidpi.uninstall()
    pygame.display.set_mode((1280, 720))


def test_escala_do_monitor():
    assert hidpi.scale_for((1280, 720)) == 1
    assert hidpi.scale_for((1920, 1080)) == 1.5
    assert hidpi.scale_for((1920, 1200)) == 1.5          # 16:10: sobra tarja, não corta
    assert hidpi.scale_for((3840, 2160)) == 2
    assert hidpi.scale_for((1024, 768)) == 1


def test_medidas_em_unidades(tela):
    assert tela.get_size() == (1280, 720) and tela.points() == (1920, 1080)
    assert pygame.display.get_surface() is tela
    s = pygame.Surface((33, 21), pygame.SRCALPHA)
    assert s.get_size() == (33, 21) and s.convert_alpha().get_size() == (33, 21)
    assert abs(s.subsurface((3, 3, 10, 10)).get_width() - 10) <= 1      # arredonda a borda
    f = pygame.font.Font(None, 20)
    assert f.render("Lá", True, (255, 255, 255)).get_width() == f.size("Lá")[0]
    r = pygame.Rect(10, 20, 101, 51)
    tela.set_clip(r)
    assert tela.get_clip() == r
    tela.set_clip(None)
    assert tela.get_clip() == tela.get_rect()


def test_pinta_no_lugar_certo(tela):
    tela.fill((0, 0, 0))
    pygame.draw.rect(tela, (255, 0, 0), (100, 100, 40, 20), border_radius=6)
    pygame.draw.circle(tela, (0, 255, 0), (300, 100), 10)
    at = lambda x, y: tela.get_at((int(x * 1.5), int(y * 1.5)))[:3]
    assert at(120, 110) == (255, 0, 0) and at(98, 110) == (0, 0, 0) and at(142, 110) == (0, 0, 0)
    assert at(300, 100) == (0, 255, 0) and at(312, 100) == (0, 0, 0)
    corner = at(100.4, 100.4)
    assert corner[0] < 200                                  # canto arredondado


def test_mouse_volta_para_unidades(tela):
    pygame.event.clear()
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(960, 540)))
    ev = [e for e in display.events() if e.type == pygame.MOUSEBUTTONDOWN][0]
    assert ev.pos == (640, 360) and ev.button == 1
    pygame.display.flip()


def test_desligado_e_o_pygame_puro(monkeypatch):
    monkeypatch.setenv("OPENJAM_HIDPI", "0")
    pygame.init()
    s = display.open_window()
    assert type(s) is not hidpi.HiSurface and pygame.Surface is hidpi._Surface


def test_janela_abre_e_alterna(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENJAM_CONFIG", str(tmp_path / "c.json"))
    monkeypatch.setattr(display, "_desktop", lambda: (1920, 1080))
    pygame.init()
    try:
        s = display.open_window()
        assert s.get_size() == (1280, 720)
        for full in (False, True):
            display._set(full)
            assert pygame.display.get_surface() is s
            pygame.display.flip()
    finally:
        hidpi.uninstall()
        pygame.display.set_mode((1280, 720))
