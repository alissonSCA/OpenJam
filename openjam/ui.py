"""Peças de interface do Modo Professor: fontes, botões, campos de texto, avisos.

As telas do professor são usadas com o mouse; todo botão tem também uma tecla. Cada tela é um
objeto com `handle_event(ev)` e `draw(s)`, e roda em `run_screen`.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Callable, Optional

import pygame

from . import display
from .app import BG, MUTED, TEXT, H, W, load_icon
from .i18n import tt

JAM = (240, 192, 32)
GREEN = (90, 210, 120)
RED = (255, 120, 100)
AMBER = (255, 190, 90)
PANEL = (26, 29, 40)
PANEL_HI = (40, 46, 68)
LINE = (58, 63, 84)
_fonts: dict = {}


def font(size: int, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    f = _fonts.get(key)
    if f is None or not pygame.font.get_init():
        names = "dejavusans,arial,liberationsans,helvetica"
        path = pygame.font.match_font(names, bold=bold) or pygame.font.match_font(names)
        f = _fonts[key] = pygame.font.Font(path, size)
    return f


def reset_fonts() -> None:
    """Depois de um pygame.quit() as fontes guardadas não valem mais."""
    _fonts.clear()


def fit(text: str, f: pygame.font.Font, width: float) -> str:
    """O texto cortado com "…" para caber em `width`."""
    text = str(text).replace("\n", " ")
    if f.size(text)[0] <= width:
        return text
    while text and f.size(text + "…")[0] > width:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(text: str, f: pygame.font.Font, width: float) -> list[str]:
    out = []
    for par in str(text).split("\n"):
        cur = ""
        for w in par.split():
            t = (cur + " " + w).strip()
            if f.size(t)[0] <= width or not cur:
                cur = t
            else:
                out.append(cur)
                cur = w
        out.append(cur)
    return out


def text(s, txt: str, pos, size: int = 16, color=TEXT, bold: bool = False, align: str = "left",
         width: Optional[float] = None) -> pygame.Rect:
    f = font(size, bold)
    if width is not None:
        txt = fit(txt, f, width)
    im = f.render(txt, True, color)
    r = im.get_rect()
    setattr(r, {"left": "topleft", "center": "midtop", "right": "topright"}[align],
            (round(pos[0]), round(pos[1])))
    s.blit(im, r)
    return r


def paragraph(s, txt: str, pos, width: float, size: int = 14, color=MUTED, lines: int = 99,
              gap: int = 4) -> float:
    """Texto em várias linhas; devolve o y de baixo."""
    f = font(size)
    x, y = pos
    for ln in wrap(txt, f, width)[:lines]:
        s.blit(f.render(ln, True, color), (x, y))
        y += f.get_height() + gap
    return y


class Hits:
    """Áreas clicáveis do quadro desenhado: `add` ao desenhar, `at` no clique."""

    def __init__(self):
        self.items: list[tuple[pygame.Rect, object]] = []

    def clear(self):
        self.items.clear()

    def add(self, rect, what):
        self.items.append((pygame.Rect(rect), what))

    def at(self, pos):
        for r, what in reversed(self.items):
            if r.collidepoint(pos):
                return what
        return None


def button(s, hits: Hits, rect, label: str, what, key: str = "", primary: bool = False,
           on: bool = False, enabled: bool = True, size: int = 15, color=JAM) -> pygame.Rect:
    r = pygame.Rect(rect)
    hover = enabled and r.collidepoint(pygame.mouse.get_pos())
    if primary or on:
        pygame.draw.rect(s, color if enabled else LINE, r, border_radius=10)
        fg = (24, 22, 10) if enabled else MUTED
    else:
        pygame.draw.rect(s, PANEL_HI if hover else (32, 36, 50), r, border_radius=10)
        pygame.draw.rect(s, LINE, r, 1, border_radius=10)
        fg = TEXT if enabled else (90, 95, 115)
    f = font(size, primary or on)
    k = font(12).render(key, True, fg if primary or on else MUTED) if key else None
    room = r.width - (8 if r.width < 60 else 20) - (k.get_width() + 10 if k else 0)
    im = f.render(fit(label, f, room), True, fg)
    tot = im.get_width() + (k.get_width() + 10 if k else 0)
    x = r.centerx - tot / 2
    s.blit(im, (x, r.centery - im.get_height() / 2))
    if k:
        s.blit(k, (x + im.get_width() + 10, r.centery - k.get_height() / 2 + 1))
    if enabled:
        hits.add(r, what)
    return r


def button_width(label: str, key: str = "", size: int = 15) -> int:
    return font(size, True).size(label)[0] + (font(12).size(key)[0] + 10 if key else 0) + 32


def chips(s, hits: Hits, x: float, y: float, options, current, what: str, size: int = 14,
          h: int = 30, max_x: float = W - 40, gap: int = 8) -> float:
    """Fila de opções [(id, nome)]; quebra a linha se não couber. Devolve o y de baixo."""
    x0 = x
    for oid, name in options:
        w = font(size, True).size(name)[0] + 26
        if x + w > max_x and x > x0:
            x, y = x0, y + h + gap
        button(s, hits, (x, y, w, h), name, (what, oid), on=oid == current, size=size)
        x += w + gap
    return y + h


def header(s, title: str, subtitle: str = "", badge: str = "") -> None:
    """Título da tela, no alto à esquerda."""
    r = text(s, title, (40, 24), 30, bold=True)
    if badge:
        f = font(13, True)
        b = pygame.Rect(r.right + 16, r.centery - 12, f.size(badge)[0] + 22, 24)
        pygame.draw.rect(s, JAM, b, border_radius=12)
        im = f.render(badge, True, (24, 22, 10))
        s.blit(im, (b.left + 11, b.centery - im.get_height() / 2))
    if subtitle:
        text(s, subtitle, (42, 66), 15, MUTED, width=W - 320)


def logo(s, x: int = 40, y: int = 24) -> int:
    """Ícone + OpenJam; devolve o x de onde acabou."""
    icon = load_icon()
    if icon:
        s.blit(pygame.transform.smoothscale(icon, (48, 48)), (x, y))
        x += 62
    a = text(s, "Open", (x, y + 2), 40, bold=True)
    b = text(s, "Jam", (a.right, y + 2), 40, JAM, bold=True)
    return b.right


class Field:
    """Campo de texto de uma linha."""

    def __init__(self, value: str = "", limit: int = 120, placeholder: str = "",
                 allowed: Optional[Callable[[str], bool]] = None):
        self.value = value
        self.limit = limit
        self.placeholder = placeholder
        self.allowed = allowed

    def handle_event(self, ev) -> bool:
        """True se o evento era do campo."""
        if ev.type == pygame.TEXTINPUT:
            for ch in ev.text:
                if (ch.isprintable() and len(self.value) < self.limit
                        and (self.allowed is None or self.allowed(ch))):
                    self.value += ch
            return True
        if ev.type == pygame.KEYDOWN:
            ctrl = ev.mod & (pygame.KMOD_CTRL | pygame.KMOD_META)
            if ev.key == pygame.K_BACKSPACE:
                self.value = "" if ctrl else self.value[:-1]
                return True
            if ev.key == pygame.K_v and ctrl:
                self.value = (self.value + clipboard().replace("\n", " ").strip())[:self.limit]
                return True
        return False

    def draw(self, s, hits: Hits, rect, what, focused: bool, size: int = 16):
        r = pygame.Rect(rect)
        pygame.draw.rect(s, (20, 22, 31), r, border_radius=8)
        pygame.draw.rect(s, JAM if focused else LINE, r, 2 if focused else 1, border_radius=8)
        f = font(size)
        shown = self.value or ("" if focused else self.placeholder)
        room = r.width - 24
        while shown and f.size(shown)[0] > room:      # mostra o fim do que se digita
            shown = shown[1:] if focused else shown[:-1]
        im = f.render(shown, True, TEXT if self.value else MUTED)
        s.blit(im, (r.left + 11, r.centery - im.get_height() / 2))
        if focused and int(time.perf_counter() * 2) % 2 == 0:
            x = r.left + 12 + (im.get_width() if self.value else 0)
            pygame.draw.line(s, JAM, (x, r.top + 8), (x, r.bottom - 8), 2)
        hits.add(r, what)


def clipboard() -> str:
    """O texto copiado (para colar links); vazio se o sistema não deixar."""
    try:
        if hasattr(pygame.scrap, "get_text"):
            return pygame.scrap.get_text() or ""
        if not pygame.scrap.get_init():
            pygame.scrap.init()
        raw = pygame.scrap.get("text/plain;charset=utf-8") or pygame.scrap.get(pygame.SCRAP_TEXT)
        return (raw or b"").decode("utf-8", "ignore").replace("\x00", "")
    except Exception:
        return ""


class Screen:
    """Base das telas: aviso passageiro, áreas clicáveis e a volta com ESC."""

    caption = "OpenJam"

    def __init__(self):
        self.hits = Hits()
        self.message = ("", 0.0, TEXT)
        self.window: Optional[pygame.Surface] = None

    def notify(self, msg: str, secs: float = 4.0, color=TEXT):
        self.message = (msg, time.perf_counter() + secs, color)

    def draw_message(self, s, y: int = H - 48):
        msg, until, color = self.message
        if not msg or time.perf_counter() > until:
            return
        f = font(15)
        lines = wrap(msg, f, W - 240)[:4]
        w = max(f.size(ln)[0] for ln in lines) + 36
        h = 22 * len(lines) + 16
        b = pygame.Rect(0, 0, w, h)
        b.midbottom = (W // 2, y)
        pygame.draw.rect(s, (46, 51, 72), b, border_radius=14)
        pygame.draw.rect(s, color if color != TEXT else LINE, b, 1, border_radius=14)
        for i, ln in enumerate(lines):
            text(s, ln, (b.centerx, b.top + 9 + 22 * i), 15, color, align="center")

    def back_button(self, s, what="voltar"):
        lab = tt("Voltar")
        w = button_width(lab, "ESC")
        button(s, self.hits, (W - 40 - w, 28, w, 38), lab, what, "ESC")

    # uma tela devolve "voltar", "quit" ou outra ação; None = continua
    def handle_event(self, ev):
        raise NotImplementedError

    def draw(self, s):
        raise NotImplementedError

    def tick(self):
        """Chamado a cada quadro."""

    def close(self):
        """Ao sair da tela (fecha o áudio, etc.)."""


def run_screen(screen: pygame.Surface, view: Screen, fps: int = 30):
    """Laço de uma tela. Devolve o que `handle_event` devolver ("quit" se fechou a janela)."""
    pygame.display.set_caption(view.caption)
    pygame.key.start_text_input()
    pygame.key.set_repeat(350, 35)
    view.window = screen
    clock = pygame.time.Clock()
    try:
        while True:
            # um por vez: o que sobrar na fila é da próxima tela
            while (ev := pygame.event.poll()).type != pygame.NOEVENT:
                if display.handle(ev):
                    continue
                got = "quit" if ev.type == pygame.QUIT else view.handle_event(ev)
                if got is not None:
                    return got
            view.tick()
            view.hits.clear()
            view.draw(screen)
            pygame.display.flip()
            clock.tick(fps)
    finally:
        view.close()
        pygame.key.stop_text_input()
        pygame.key.set_repeat()


def ask_file(view: Screen, title: str, exts: tuple, start: Optional[str] = None) -> Optional[str]:
    """Abre o seletor de arquivos do sistema sem congelar a janela."""
    from .sync_tool import pick_file
    start = start or downloads_dir()
    box: dict = {}
    th = threading.Thread(target=lambda: box.update(p=pick_file(title, exts, start)), daemon=True)
    clock = pygame.time.Clock()
    with display.windowed():
        th.start()
        while th.is_alive():
            for ev in display.events():
                if ev.type == pygame.QUIT:
                    pygame.event.post(pygame.event.Event(pygame.QUIT))
                    return None
            if view.window is not None:
                view.hits.clear()
                view.draw(view.window)
                pygame.display.flip()
            clock.tick(20)
    return box.get("p")


def _home_dir(names: tuple) -> str:
    home = os.path.expanduser("~")
    for n in names:
        if os.path.isdir(os.path.join(home, n)):
            return os.path.join(home, n)
    return home


def downloads_dir() -> str:
    return _home_dir(("Downloads", "Transferências", "Descargas"))


def documents_dir() -> str:
    return _home_dir(("Documentos", "Documents"))
