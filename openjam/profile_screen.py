"""Tela "Quem vai estudar?": escolher, criar, renomear e apagar alunos (perfis locais).

Teclas:
  ← → ↑ ↓     escolher            ENTER   entrar (no cartão "+": criar aluno)
  N           novo aluno          F2      renomear
  DEL         apagar (pede confirmação: DEL de novo ou S)
  ESC         sair (ou cancela a digitação)
Mouse: clique escolhe, duplo clique entra.
"""
from __future__ import annotations

import time
from typing import Optional

import pygame

from .app import BG, MUTED, TEXT, H, W, dim, load_icon
from .store import Profile, Store, fmt_minutes

JAM = (240, 192, 32)
CARD_W, CARD_H, GAP = 190, 200, 26
PER_ROW = 5


class ProfileScreen:
    def __init__(self, store: Store, selected: Optional[int] = None):
        self.store = store
        self.profiles: list[Profile] = []
        self.sel = 0
        self.editing: Optional[str] = None      # "novo" | "renomear"
        self.text = ""
        self.confirm_delete = False
        self.error = ""
        self.message: tuple[str, float] = ("", 0.0)
        self._rects: list[tuple[pygame.Rect, int]] = []
        self._last_click = (0.0, -1)
        self._swallow = False
        self.reload(selected)

    def reload(self, select_id: Optional[int] = None):
        self.profiles = self.store.profiles()
        if select_id is not None:
            ids = [p.id for p in self.profiles]
            self.sel = ids.index(select_id) if select_id in ids else 0
        self.sel = max(0, min(self.sel, len(self.profiles)))   # len = cartão "+"

    @property
    def on_new_card(self) -> bool:
        return self.sel == len(self.profiles)

    @property
    def selected(self) -> Optional[Profile]:
        return None if self.on_new_card else self.profiles[self.sel]

    def notify(self, msg: str, secs: float = 2.5):
        self.message = (msg, time.perf_counter() + secs)

    # ------------------------------------------------------------- eventos
    def handle_event(self, ev) -> Optional[object]:
        """Devolve um Profile (entrar), 'quit' ou None."""
        if ev.type == pygame.QUIT:
            return "quit"
        if self.editing:
            if ev.type == pygame.TEXTINPUT and ev.text.isprintable():
                if self._swallow and ev.text.lower() == "n":   # o "N" que abriu o campo
                    self._swallow = False
                    return None
                self._swallow = False
                if len(self.text) < 40:
                    self.text += ev.text
                self.error = ""
            elif ev.type == pygame.KEYDOWN:
                if ev.key not in (pygame.K_n,):
                    self._swallow = False
                if ev.key == pygame.K_ESCAPE:
                    self.editing = None; self.error = ""
                elif ev.key == pygame.K_BACKSPACE:
                    self.text = self.text[:-1]
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    return self._finish_edit()
            return None
        if ev.type == pygame.KEYDOWN:
            return self.handle_key(ev.key)
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for r, idx in self._rects:
                if r.collidepoint(ev.pos):
                    now = time.perf_counter()
                    double = self._last_click[1] == idx and now - self._last_click[0] < 0.4
                    self.sel = idx
                    self._last_click = (now, idx)
                    self.confirm_delete = False
                    if idx == len(self.profiles):
                        self.start_edit("novo")
                    elif double:
                        return self.enter()
        return None

    def handle_key(self, key) -> Optional[object]:
        n = len(self.profiles) + 1
        if self.confirm_delete:
            if key in (pygame.K_DELETE, pygame.K_s):
                p = self.selected
                self.store.delete_profile(p.id)
                self.confirm_delete = False
                self.reload()
                self.notify(f"{p.name} foi apagado")
            else:
                self.confirm_delete = False
            return None
        if key == pygame.K_ESCAPE:
            return "quit"
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            return self.enter()
        if key == pygame.K_LEFT:
            self.sel = (self.sel - 1) % n
        elif key == pygame.K_RIGHT:
            self.sel = (self.sel + 1) % n
        elif key == pygame.K_UP:
            self.sel = max(0, self.sel - PER_ROW)
        elif key == pygame.K_DOWN:
            self.sel = min(n - 1, self.sel + PER_ROW)
        elif key == pygame.K_n:
            self.start_edit("novo")
            self._swallow = True
        elif key == pygame.K_F2 and self.selected:
            self.start_edit("renomear")
        elif key == pygame.K_DELETE and self.selected:
            self.confirm_delete = True
        return None

    def enter(self):
        if self.on_new_card:
            self.start_edit("novo")
            return None
        return self.store.use(self.selected.id)

    def start_edit(self, mode: str):
        self.editing = mode
        self.text = self.selected.name if mode == "renomear" and self.selected else ""
        self.error = ""

    def _finish_edit(self):
        try:
            if self.editing == "novo":
                p = self.store.create_profile(self.text)
                self.editing = None
                self.reload(p.id)
                return self.store.use(p.id)            # novo aluno já entra
            self.store.rename_profile(self.selected.id, self.text)
            pid = self.selected.id
            self.editing = None
            self.reload(pid)
        except ValueError as e:
            self.error = str(e)
        return None

    # ------------------------------------------------------------- desenho
    def init_fonts(self):
        f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
        fb = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica", bold=True) or f
        self.font = pygame.font.Font(f, 16)
        self.font_small = pygame.font.Font(f, 13)
        self.font_name = pygame.font.Font(fb, 19)
        self.font_mid = pygame.font.Font(f, 24)
        self.font_avatar = pygame.font.Font(fb, 40)
        self.font_big = pygame.font.Font(fb, 40)
        icon = load_icon()
        self.icon = pygame.transform.smoothscale(icon, (48, 48)) if icon else None

    def draw(self, s: pygame.Surface):
        s.fill(BG)
        x0 = 40
        if self.icon:
            s.blit(self.icon, (40, 24)); x0 += 62
        o = self.font_big.render("Open", True, TEXT)
        j = self.font_big.render("Jam", True, JAM)
        s.blit(o, (x0, 26)); s.blit(j, (x0 + o.get_width(), 26))
        t = self.font_big.render("Quem vai estudar?", True, TEXT)
        s.blit(t, (W / 2 - t.get_width() / 2, 120))
        sub = self.font.render("Cada aluno tem o seu nível, os seus recordes e as atividades do "
                               "seu professor.", True, MUTED)
        s.blit(sub, (W / 2 - sub.get_width() / 2, 176))

        cards = len(self.profiles) + 1
        rows = (cards + PER_ROW - 1) // PER_ROW
        self._rects = []
        top = 236 if rows == 1 else 220
        for idx in range(cards):
            row, col = divmod(idx, PER_ROW)
            in_row = min(PER_ROW, cards - row * PER_ROW)
            left = W / 2 - (in_row * CARD_W + (in_row - 1) * GAP) / 2
            r = pygame.Rect(left + col * (CARD_W + GAP), top + row * (CARD_H + GAP),
                            CARD_W, CARD_H)
            if r.bottom > H - 70:
                break
            self._draw_card(s, r, idx)
            self._rects.append((r, idx))

        if self.confirm_delete and self.selected:
            hint = (f"Apagar {self.selected.name}, com recordes e atividades? "
                    "DEL ou S confirma · qualquer outra tecla cancela")
            col = (255, 150, 60)
        else:
            hint = ("←→ escolher  ·  ENTER entrar  ·  N novo aluno  ·  F2 renomear  ·  "
                    "DEL apagar  ·  ESC sair")
            col = MUTED
        h = self.font_small.render(hint, True, col)
        s.blit(h, (W / 2 - h.get_width() / 2, H - 34))
        text, until = self.message
        if text and time.perf_counter() < until:
            ts = self.font.render(text, True, TEXT)
            b = pygame.Rect(0, 0, ts.get_width() + 32, 36)
            b.midbottom = (W / 2, H - 52)
            pygame.draw.rect(s, (40, 44, 62), b, border_radius=18)
            s.blit(ts, (b.left + 16, b.top + 9))
        if self.editing:
            self._draw_editor(s)

    def _draw_card(self, s, r: pygame.Rect, idx: int):
        sel = idx == self.sel
        pygame.draw.rect(s, (40, 46, 68) if sel else (26, 29, 40), r, border_radius=16)
        if sel:
            pygame.draw.rect(s, JAM, r, 3, border_radius=16)
        c = (r.centerx, r.top + 70)
        if idx == len(self.profiles):                     # "+ Novo aluno"
            pygame.draw.circle(s, (58, 63, 84), c, 44, 3)
            pygame.draw.line(s, TEXT, (c[0] - 16, c[1]), (c[0] + 16, c[1]), 4)
            pygame.draw.line(s, TEXT, (c[0], c[1] - 16), (c[0], c[1] + 16), 4)
            t = self.font_name.render("Novo aluno", True, TEXT)
            s.blit(t, (r.centerx - t.get_width() / 2, r.top + 132))
            return
        p = self.profiles[idx]
        pygame.draw.circle(s, p.rgb, c, 44)
        ini = self.font_avatar.render(p.initials, True, BG)
        s.blit(ini, (c[0] - ini.get_width() / 2, c[1] - ini.get_height() / 2))
        name = p.name if self.font_name.size(p.name)[0] <= CARD_W - 20 else p.name[:14] + "…"
        t = self.font_name.render(name, True, TEXT)
        s.blit(t, (r.centerx - t.get_width() / 2, r.top + 128))
        secs = self.store.db.execute("SELECT COALESCE(SUM(segundos),0) FROM pratica WHERE "
                                     "perfil = ?", (p.id,)).fetchone()[0]
        acts = len(self.store.activities(p.id))
        info = [f"{fmt_minutes(secs)} de prática" if secs >= 60 else "começando agora"]
        if acts:
            info.append(f"{acts} atividade{'s' if acts > 1 else ''}")
        for k, line in enumerate(info):
            u = self.font_small.render(line, True, MUTED)
            s.blit(u, (r.centerx - u.get_width() / 2, r.top + 156 + 18 * k))

    def _draw_editor(self, s):
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((10, 12, 18, 200))
        s.blit(veil, (0, 0))
        box = pygame.Rect(0, 0, 560, 200)
        box.center = (W / 2, H / 2)
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=16)
        pygame.draw.rect(s, JAM, box, 2, border_radius=16)
        title = "Novo aluno" if self.editing == "novo" else "Renomear aluno"
        t = self.font_mid.render(title, True, TEXT)
        s.blit(t, (box.left + 30, box.top + 22))
        field = pygame.Rect(box.left + 30, box.top + 70, box.width - 60, 46)
        pygame.draw.rect(s, (18, 20, 28), field, border_radius=10)
        pygame.draw.rect(s, dim(JAM, 0.8), field, 2, border_radius=10)
        q = self.font_mid.render(self.text or "", True, TEXT)
        s.blit(q, (field.left + 14, field.centery - q.get_height() / 2))
        if int(time.perf_counter() * 2) % 2 == 0:
            xq = field.left + 16 + q.get_width()
            pygame.draw.line(s, TEXT, (xq, field.top + 10), (xq, field.bottom - 10), 2)
        msg = self.error or "Digite o nome e tecle ENTER · ESC cancela"
        m = self.font_small.render(msg, True, (255, 150, 60) if self.error else MUTED)
        s.blit(m, (box.left + 30, box.bottom - 48))

    # ------------------------------------------------------------- loop
    def run(self, screen: pygame.Surface) -> Optional[Profile]:
        self.init_fonts()
        pygame.display.set_caption("OpenJam — quem vai estudar?")
        pygame.key.start_text_input()
        pygame.key.set_repeat(350, 35)
        fps = pygame.time.Clock()
        try:
            while True:
                for ev in pygame.event.get():
                    act = self.handle_event(ev)
                    if act == "quit":
                        return None
                    if isinstance(act, Profile):
                        return act
                self.draw(screen)
                pygame.display.flip()
                fps.tick(30)
        finally:
            pygame.key.stop_text_input()
            pygame.key.set_repeat()
