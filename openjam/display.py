"""A janela do OpenJam: tela cheia (padrão) ou janela, sempre com as mesmas 1280 × 720 unidades.

O desenho é feito na resolução do monitor (`hidpi.py`) e `pygame.SCALED` completa o que faltar,
mantendo a proporção; nenhuma tela precisa saber o tamanho real nem converter o mouse.

  F11         tela cheia ↔ janela (fica salvo na máquina, chave "tela_cheia")
  --windowed  abre em janela só desta vez

O seletor de arquivos do sistema e os programas externos (PDF, vídeo) ficariam atrás da tela
cheia: `windowed()` sai dela enquanto o seletor está aberto e `step_aside()` minimiza.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

import pygame

from . import hidpi

W, H = 1280, 720
KEY = "tela_cheia"
force_windowed = False            # --windowed
_full = False


def wanted() -> bool:
    from . import settings
    return not force_windowed and bool(settings.get(KEY, True))


def is_full() -> bool:
    return _full and pygame.display.get_surface() is not None


def _desktop() -> tuple[int, int]:
    try:
        return pygame.display.get_desktop_sizes()[0]
    except (pygame.error, IndexError, AttributeError):
        return W, H


def _open(full: bool, k: float) -> bool:
    """Abre a janela com `k` pontos por unidade. Em janela, um pouco menor que o monitor."""
    global _full
    if not full:
        k = max(1.0, k * 0.75)
    size = (round(W * k), round(H * k))
    for flags in ((pygame.SCALED | pygame.FULLSCREEN,) if full else ()) + (pygame.SCALED, 0):
        try:
            pygame.display.set_mode(size, flags)
            _full = bool(flags & pygame.FULLSCREEN)
            return True
        except pygame.error:                                       # sem aceleração: tenta o próximo
            continue
    return False


def open_window() -> pygame.Surface:
    """Abre a janela principal, já no modo escolhido."""
    os.environ.setdefault("SDL_RENDER_SCALE_QUALITY", "best")     # texto suave ao ampliar
    if not pygame.display.get_init():
        pygame.display.init()
    k = hidpi.scale_for(_desktop(), W, H) if hidpi.enabled() else 1.0
    if not _open(wanted(), k) and not _open(wanted(), 1.0):
        raise RuntimeError("could not open a window")
    return hidpi.install(k, (W, H)) if hidpi.enabled() else pygame.display.get_surface()


def _set(full: bool) -> None:
    global _full
    if pygame.display.get_surface() is None or full == _full:
        return
    try:
        if hidpi.enabled():
            _open(full, hidpi.K)
        else:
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
