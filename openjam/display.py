"""A janela do OpenJam: tela cheia (padrão) ou janela, sempre com as mesmas 1280 × 720 unidades.

`pygame.SCALED` estica o desenho para o monitor mantendo a proporção e já converte a posição do
mouse, então nenhuma tela precisa saber o tamanho real.

  F11         tela cheia ↔ janela (fica salvo na máquina, chave "tela_cheia")
  --windowed  abre em janela só desta vez

O seletor de arquivos do sistema e os programas externos (PDF, vídeo) ficariam atrás da tela
cheia: `windowed()` sai dela enquanto o seletor está aberto e `step_aside()` minimiza.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

import pygame

W, H = 1280, 720
KEY = "tela_cheia"
force_windowed = False            # --windowed
_full = False


def wanted() -> bool:
    from . import settings
    return not force_windowed and bool(settings.get(KEY, True))


def is_full() -> bool:
    return _full and pygame.display.get_surface() is not None


def open_window() -> pygame.Surface:
    """Abre a janela principal, já no modo escolhido."""
    global _full
    os.environ.setdefault("SDL_RENDER_SCALE_QUALITY", "best")     # texto suave ao ampliar
    _full = wanted()
    for flags in ((pygame.SCALED | pygame.FULLSCREEN,) if _full else ()) + (pygame.SCALED, 0):
        try:
            screen = pygame.display.set_mode((W, H), flags)
            _full = bool(flags & pygame.FULLSCREEN)
            return screen
        except pygame.error:                                       # sem aceleração: tenta o próximo
            continue
    raise RuntimeError("could not open a window")


def _set(full: bool) -> None:
    global _full
    if pygame.display.get_surface() is None or full == _full:
        return
    try:
        pygame.display.toggle_fullscreen()
        _full = full
    except pygame.error:
        pass


def toggle() -> None:
    """F11: troca e guarda a escolha."""
    from . import settings
    _set(not _full)
    settings.put(KEY, _full)


def handle(ev) -> bool:
    """True se o evento era da janela (F11) e já foi tratado."""
    if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
        toggle()
        return True
    return False


def events():
    """`pygame.event.get()` sem os eventos que são da janela."""
    for ev in pygame.event.get():
        if not handle(ev):
            yield ev


@contextmanager
def windowed():
    """Sai da tela cheia enquanto um seletor de arquivos do sistema está aberto."""
    was = is_full()
    if was:
        _set(False)
    try:
        yield
    finally:
        if was:
            _set(True)


def step_aside() -> None:
    """Minimiza a tela cheia para aparecer o que foi aberto fora (navegador, PDF, pasta)."""
    if is_full():
        pygame.display.iconify()
