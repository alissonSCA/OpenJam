"""Tela "Quem vai estudar?": escolher, criar, editar e apagar alunos (perfis locais).

Cada cartão mostra o avatar, com um anel da META SEMANAL de prática em volta (verde quando
batida) e a SEQUÊNCIA de dias seguidos praticando (a chaminha, como a "ofensiva" do Duolingo).

Teclas:
  ← → ↑ ↓     escolher            ENTER   entrar (no cartão "+": criar aluno)
  N           novo aluno          F2      editar (nome, código, avatar, meta semanal)
  T           turma (ranking de minutos da semana)
  C           conquistas (medalhas) do aluno escolhido
  DEL         apagar (pede confirmação: DEL de novo ou S)
  ESC         sair
Mouse: clique escolhe, duplo clique entra.
Arrastar para a janela:
  * a ENTREGA de um aluno (.html) — o professor recebe a prática de casa no perfil dele;
  * um .zip de itens de avatar (ex.: pacote de Natal) — instala os itens.
"""
from __future__ import annotations

import time
from typing import Optional

import pygame

from . import avatar as AV
from .app import BG, MUTED, TEXT, H, W, load_icon
from .store import Profile, Store

JAM = (240, 192, 32)
GOAL_COLOR = (90, 210, 120)
CARD_W, CARD_H, GAP = 190, 230, 26
PER_ROW = 5


def goal_ring(store: Store, p: Profile) -> Optional[tuple]:
    """(fração, cor, cor do trilho) para o anel do avatar, ou None sem meta."""
    goal = p.weekly_goal
    if not goal:
        return None
    frac = min(1.0, store.week_seconds(p.id) / 60.0 / goal)
    return (round(frac, 2), GOAL_COLOR if frac >= 1 else JAM, (52, 58, 78))


def draw_profile_avatar(s, store: Store, p: Profile, center, size: int, font,
                        ring: bool = True):
    """Avatar do aluno (ou as iniciais) com o anel da meta semanal."""
    rg = goal_ring(store, p) if ring else None
    if p.avatar:
        img = AV.render(p.avatar, size, ring=rg)
        s.blit(img, img.get_rect(center=center))
        return
    if rg is not None:                          # iniciais também ganham o anel
        img = AV._with_ring(pygame.Surface((size, size), pygame.SRCALPHA), size, *rg)
        s.blit(img, img.get_rect(center=center))
    AV.draw_initials(s, p, center, size, font)


class ProfileScreen:
    def __init__(self, store: Store, selected: Optional[int] = None):
        self.store = store
        self.profiles: list[Profile] = []
        self.sel = 0
        self.editor = None                       # ProfileEditor aberto
        self.sub = None                          # tela Turma / Conquistas aberta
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

    def notify(self, msg: str, secs: float = 3.0):
        self.message = (msg, time.perf_counter() + secs)

    # ------------------------------------------------------------- eventos
    def handle_event(self, ev) -> Optional[object]:
        """Devolve um Profile (entrar), 'quit' ou None."""
        if ev.type == pygame.QUIT:
            return "quit"
        if ev.type == getattr(pygame, "DROPFILE", -1):
            path = getattr(ev, "file", "")
            if path.lower().endswith((".html", ".htm", ".json")):
                self.receive(path)
            else:
                self.install_items(path)
            return None
        if self.sub is not None:
            if self.sub.handle_event(ev) == "fechar":
                self.sub = None
            return None
        if self.editor is not None:
            if (self._swallow and ev.type == pygame.TEXTINPUT and ev.text.lower() == "n"):
                self._swallow = False                    # o "N" que abriu o editor
                return None
            if ev.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
                self._swallow = False
            res = self.editor.handle_event(ev)
            if res == "cancelar":
                self.editor = None
            elif isinstance(res, Profile):
                new = self.editor.profile is None
                self.editor = None
                self.reload(res.id)
                if new:
                    return self.store.use(res.id)            # aluno novo já entra
                self.notify("Aluno salvo")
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
                        self.open_editor(new=True)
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
            self.open_editor(new=True)
            self._swallow = True
        elif key == pygame.K_F2 and self.selected:
            self.open_editor(new=False)
        elif key == pygame.K_t:
            from .class_screen import ClassScreen
            self.sub = ClassScreen(self.store, self.fonts)
        elif key == pygame.K_c and self.selected:
            from .class_screen import MedalsScreen
            self.sub = MedalsScreen(self.store, self.selected, self.fonts)
        elif key == pygame.K_DELETE and self.selected:
            self.confirm_delete = True
        return None

    def enter(self):
        if self.on_new_card:
            self.open_editor(new=True)
            return None
        return self.store.use(self.selected.id)

    def open_editor(self, new: bool):
        from .avatar_editor import ProfileEditor
        self.editor = ProfileEditor(self.store, None if new else self.selected)

    def receive(self, path: str):
        """Professor: entrega de um aluno arrastada para a janela."""
        from .activities import ActivityError, receive
        try:
            p, msg = receive(path, self.store)
        except ActivityError as e:
            self.notify(f"Não recebi: {e}", 8)
            return
        self.reload(p.id)
        self.notify(msg, 6)

    def install_items(self, path: str):
        if not path.lower().endswith(".zip"):
            return
        try:
            name, n = AV.install_pack(path)
        except AV.AvatarError as e:
            self.error = str(e)
            self.notify(f"Não instalei: {e}", 5)
            return
        self.notify(f"Itens de avatar instalados: {name} ({n} itens)", 5)

    # ------------------------------------------------------------- desenho
    def init_fonts(self):
        f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
        fb = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica", bold=True) or f
        self.font = pygame.font.Font(f, 16)
        self.font_small = pygame.font.Font(f, 13)
        self.font_tiny = pygame.font.Font(f, 11)
        self.font_name = pygame.font.Font(fb, 19)
        self.font_mid = pygame.font.Font(f, 24)
        self.font_avatar = pygame.font.Font(fb, 40)
        self.font_big = pygame.font.Font(fb, 40)
        icon = load_icon()
        self.icon = pygame.transform.smoothscale(icon, (48, 48)) if icon else None
        self.fonts = {"mid": self.font_mid, "name": self.font_name, "small": self.font_small,
                      "tiny": self.font_tiny, "body": self.font, "big": self.font_big}

    def draw(self, s: pygame.Surface):
        if self.sub is not None:
            self.sub.draw(s)
            self._draw_message(s)
            return
        s.fill(BG)
        x0 = 40
        if self.icon:
            s.blit(self.icon, (40, 24)); x0 += 62
        o = self.font_big.render("Open", True, TEXT)
        j = self.font_big.render("Jam", True, JAM)
        s.blit(o, (x0, 26)); s.blit(j, (x0 + o.get_width(), 26))
        t = self.font_big.render("Quem vai estudar?", True, TEXT)
        s.blit(t, (W / 2 - t.get_width() / 2, 110))
        sub = self.font.render("Cada aluno tem o seu nível, os seus recordes e as atividades do "
                               "seu professor.", True, MUTED)
        s.blit(sub, (W / 2 - sub.get_width() / 2, 166))
        seasonal = AV.catalog().seasonal()
        if seasonal:
            packs = sorted({i.pack_name for i in seasonal})
            tag = self.font_small.render(f"Itens de avatar da época: {', '.join(packs)}  (F2)",
                                         True, (255, 140, 140))
            s.blit(tag, (W / 2 - tag.get_width() / 2, 190))

        cards = len(self.profiles) + 1
        rows = (cards + PER_ROW - 1) // PER_ROW
        self._rects = []
        top = 226 if rows == 1 else 214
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
            hint = ("←→ escolher  ·  ENTER entrar  ·  N novo  ·  F2 editar  ·  T turma  ·  "
                    "C conquistas  ·  DEL apagar  ·  ESC sair")
            col = MUTED
        h = self.font_small.render(hint, True, col)
        s.blit(h, (W / 2 - h.get_width() / 2, H - 34))
        self._draw_message(s)
        if self.editor is not None:
            self.editor.draw(s, self.fonts)

    def _draw_message(self, s):
        text, until = self.message
        if text and time.perf_counter() < until:
            ts = self.font.render(text, True, TEXT)
            b = pygame.Rect(0, 0, ts.get_width() + 32, 36)
            b.midbottom = (W / 2, H - 52)
            pygame.draw.rect(s, (40, 44, 62), b, border_radius=18)
            s.blit(ts, (b.left + 16, b.top + 9))

    def _draw_card(self, s, r: pygame.Rect, idx: int):
        sel = idx == self.sel
        pygame.draw.rect(s, (40, 46, 68) if sel else (26, 29, 40), r, border_radius=16)
        if sel:
            pygame.draw.rect(s, JAM, r, 3, border_radius=16)
        c = (r.centerx, r.top + 72)
        if idx == len(self.profiles):                     # "+ Novo aluno"
            pygame.draw.circle(s, (58, 63, 84), c, 46, 3)
            pygame.draw.line(s, TEXT, (c[0] - 16, c[1]), (c[0] + 16, c[1]), 4)
            pygame.draw.line(s, TEXT, (c[0], c[1] - 16), (c[0], c[1] + 16), 4)
            t = self.font_name.render("Novo aluno", True, TEXT)
            s.blit(t, (r.centerx - t.get_width() / 2, r.top + 138))
            return
        p = self.profiles[idx]
        draw_profile_avatar(s, self.store, p, c, 96, self.font_avatar)
        name = p.name if self.font_name.size(p.name)[0] <= CARD_W - 20 else p.name[:14] + "…"
        t = self.font_name.render(name, True, TEXT)
        s.blit(t, (r.centerx - t.get_width() / 2, r.top + 136))
        y = r.top + 164
        week = self.store.week_seconds(p.id) / 60
        if p.weekly_goal:
            done = week >= p.weekly_goal
            line = (f"meta da semana: {int(week)}/{p.weekly_goal} min" if not done
                    else "meta da semana batida!")
            u = self.font_small.render(line, True, GOAL_COLOR if done else MUTED)
        else:
            u = self.font_small.render(f"{int(week)} min esta semana", True, MUTED)
        s.blit(u, (r.centerx - u.get_width() / 2, y))
        st = self.store.streak(p.id)
        n, today = st.days, st.today
        if n:
            from .class_screen import draw_shield
            txt = self.font.render(f"{n} dia{'s' if n > 1 else ''} seguido{'s' if n > 1 else ''}",
                                   True, (255, 170, 70) if today else MUTED)
            extra = 16 * st.protections
            fx = r.centerx - (txt.get_width() + 18 + extra) / 2
            AV.draw_flame(s, (fx + 6, y + 31), 16,
                          *(() if today else ((120, 120, 140), (170, 170, 185))))
            s.blit(txt, (fx + 18, y + 22))
            for k in range(st.protections):
                draw_shield(s, (fx + 26 + txt.get_width() + 16 * k, y + 31), 13)
        else:
            v = self.font_small.render("comece uma sequência hoje!", True, MUTED)
            s.blit(v, (r.centerx - v.get_width() / 2, y + 24))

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
