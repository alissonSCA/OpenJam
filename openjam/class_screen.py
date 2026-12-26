"""Telas da turma, abertas a partir de "Quem vai estudar?":

  T   Turma — ranking dos alunos deste computador pelos MINUTOS DE PRÁTICA (casa + escola,
      quando o aluno manda a entrega), com a sequência, as proteções, as medalhas e a data da
      última entrega. Dois rankings: da SEMANA e do MÊS (TAB troca); ← → voltam no tempo.
  C   Conquistas — as medalhas do aluno escolhido (ganhas e o progresso das que faltam).
"""
from __future__ import annotations

import datetime
from typing import Optional

import pygame

from . import medals as MD
from .app import BG, MUTED, TEXT, H, W
from .store import Profile, Store, fmt_code, fmt_minutes
from .i18n import TList, date_short, tt

JAM = (240, 192, 32)
GREEN = (90, 210, 120)
ROWS = 9                      # alunos por vez (↑ ↓ ou a rodinha rolam)


def week_range(offset: int, today: Optional[datetime.date] = None):
    """(segunda, domingo-ou-hoje) da semana `offset` semanas atrás."""
    today = today or datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday()) - datetime.timedelta(weeks=offset)
    sunday = monday + datetime.timedelta(days=6)
    return monday, min(sunday, today)


def month_range(offset: int, today: Optional[datetime.date] = None):
    """(dia 1, último-dia-ou-hoje) do mês `offset` meses atrás."""
    today = today or datetime.date.today()
    y, m = today.year, today.month - offset
    while m <= 0:
        m += 12; y -= 1
    first = datetime.date(y, m, 1)
    nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
    return first, min(nxt - datetime.timedelta(days=1), today)


MONTHS = TList(["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
          "setembro", "outubro", "novembro", "dezembro"])


def ranking(store: Store, offset: int = 0, today: Optional[datetime.date] = None,
            period: str = "semana") -> list:
    """[(perfil, segundos no período)] do maior para o menor. period: "semana" ou "mes"."""
    start, end = (week_range if period == "semana" else month_range)(offset, today)
    rows = [(p, store.period_seconds(p.id, start, end)) for p in store.profiles()]
    return sorted(rows, key=lambda r: (-r[1], r[0].name.lower()))


def draw_shield(s, center, h: float, color=(120, 180, 255)):
    x, y = center
    w = h * 0.8
    pts = [(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y), (x, y + h / 2),
           (x - w / 2, y)]
    pygame.draw.polygon(s, color, pts)
    pygame.draw.polygon(s, (230, 240, 255), [(x - w / 4, y - h / 3), (x + w / 4, y - h / 3),
                                             (x + w / 4, y - h * 0.05), (x, y + h / 4),
                                             (x - w / 4, y - h * 0.05)], 1)


def _when(t: float) -> str:
    d = datetime.datetime.fromtimestamp(t)
    return f"{date_short(d)} {d:%H:%M}"


class ClassScreen:
    def __init__(self, store: Store, fonts: dict, teacher: bool = False):
        self.store = store
        self.f = fonts
        self.teacher = teacher                          # no Modo Professor: clique edita o aluno
        self.row_rects: list = []
        self.tab_rects: list = []
        self.scroll = 0
        self.offset = 0
        self.period = "semana"                          # "semana" | "mes"
        self.today: Optional[datetime.date] = None      # testes fixam o dia

    def handle_event(self, ev) -> Optional[str]:
        if ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_ESCAPE, pygame.K_t, pygame.K_BACKSPACE):
                return "fechar"
            if ev.key == pygame.K_TAB:
                self.period = "mes" if self.period == "semana" else "semana"
                self.offset = 0
            elif ev.key in (pygame.K_UP, pygame.K_DOWN):
                self.scroll += 1 if ev.key == pygame.K_DOWN else -1
            elif ev.key == pygame.K_LEFT:
                self.offset = min(52, self.offset + 1)
            elif ev.key == pygame.K_RIGHT:
                self.offset = max(0, self.offset - 1)
        elif ev.type == pygame.MOUSEWHEEL:
            self.scroll -= ev.y
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for r, key in self.tab_rects:
                if r.collidepoint(ev.pos) and key != self.period:
                    self.period, self.offset = key, 0
        return None

    def draw(self, s):
        from .profile_screen import draw_profile_avatar
        s.fill(BG)
        weekly = self.period == "semana"
        if weekly:
            start, end = week_range(self.offset, self.today)
            label = (tt("esta semana") if self.offset == 0 else tt("semana passada") if self.offset == 1
                     else tt("{0} semanas atrás", self.offset))
            label += (f" ({date_short(start)} – "
                      f"{date_short(start + datetime.timedelta(days=6))})")
        else:
            start, end = month_range(self.offset, self.today)
            label = tt("{0} de {1}", MONTHS[start.month - 1], start.year) + (tt(" (este mês)")
                                                                     if self.offset == 0 else "")
        t = self.f["big"].render(tt("Turma"), True, TEXT)
        s.blit(t, (60, 30))
        # abas Semana | Mês
        x = 62 + t.get_width() + 24
        self.tab_rects = []
        for key, name in (("semana", tt("Semana")), ("mes", tt("Mês"))):
            lab = self.f["body"].render(name, True, BG if key == self.period else TEXT)
            r = pygame.Rect(x, 36, lab.get_width() + 28, 32)
            if key == self.period:
                pygame.draw.rect(s, JAM, r, border_radius=16)
            else:
                pygame.draw.rect(s, (58, 63, 84), r, 2, border_radius=16)
            s.blit(lab, (r.centerx - lab.get_width() / 2, r.centery - lab.get_height() / 2))
            self.tab_rects.append((r, key))
            x = r.right + 8
        sub = self.f["body"].render(tt("minutos de prática — {0}  ·  TAB semana/mês  ·  ← → "
                                        "anterior", label), True, MUTED)
        s.blit(sub, (62, 80) if self.teacher else (x + 14, 43))   # em cima ficam os botões
        rows = ranking(self.store, self.offset, self.today, self.period)
        top = max((sec for _p, sec in rows), default=0) or 1
        y = 110
        head = ["", tt("aluno"), tt("minutos"), "", tt("sequência"), tt("medalhas"), tt("última entrega")]
        xs = [60, 160, 420, 520, 820, 960, 1080]
        for x, h in zip(xs, head):
            if h:
                s.blit(self.f["small"].render(h, True, MUTED), (x, y))
        y += 26
        if not rows:
            s.blit(self.f["body"].render(tt("Nenhum aluno ainda."), True, MUTED), (60, y + 10))
        self.row_rects = []
        self.scroll = max(0, min(self.scroll, len(rows) - ROWS))
        for i, (p, sec) in list(enumerate(rows))[self.scroll:self.scroll + ROWS]:
            r = pygame.Rect(48, y, W - 96, 50)
            self.row_rects.append((r, p))
            pygame.draw.rect(s, (30, 33, 46) if i % 2 == 0 else (24, 27, 38), r, border_radius=10)
            pos = self.f["name"].render(tt("{0}º", i + 1), True,
                                        JAM if i == 0 and sec > 0 else TEXT)
            s.blit(pos, (xs[0], r.centery - pos.get_height() / 2))
            draw_profile_avatar(s, self.store, p, (xs[0] + 66, r.centery), 38, self.f["body"],
                                ring=False)
            nm = self.f["name"].render(p.name[:20], True, TEXT)
            s.blit(nm, (xs[1], r.top + 5))
            s.blit(self.f["tiny"].render(fmt_code(p.code), True, MUTED), (xs[1], r.top + 30))
            mins = self.f["name"].render(f"{int(sec // 60)}", True, TEXT)
            s.blit(mins, (xs[2], r.centery - mins.get_height() / 2))
            bar = pygame.Rect(xs[3], r.centery - 7, 270, 14)
            pygame.draw.rect(s, (44, 48, 64), bar, border_radius=7)
            goal = p.weekly_goal * 60 if weekly else 0       # meta só faz sentido na semana
            if sec > 0:
                fill = pygame.Rect(bar.left, bar.top, max(14, bar.width * sec / top), 14)
                pygame.draw.rect(s, GREEN if goal and sec >= goal else JAM, fill, border_radius=7)
            if goal:
                gx = bar.left + min(1.0, goal / top) * bar.width
                pygame.draw.line(s, TEXT, (gx, bar.top - 4), (gx, bar.bottom + 4), 2)
            st = self.store.streak(p.id, end if self.offset else self.today)
            from .avatar import draw_flame
            draw_flame(s, (xs[4] + 8, r.centery), 18,
                       *(() if st.today or self.offset else ((120, 120, 140), (170, 170, 185))))
            s.blit(self.f["body"].render(str(st.days), True, TEXT), (xs[4] + 22, r.centery - 10))
            for k in range(st.protections):
                draw_shield(s, (xs[4] + 62 + 18 * k, r.centery), 16)
            n = sum(1 for _m, won, _p, _c in MD.compute(self.store, p.id) if won)
            s.blit(self.f["body"].render(tt("{0} de {1}", n, len(MD.MEDALS)), True, TEXT),
                   (xs[5], r.centery - 10))
            last = (p.prefs or {}).get("recebido_em")
            when = (_when(last) if last
                    else "—")
            s.blit(self.f["small"].render(when, True, MUTED), (xs[6], r.centery - 8))
            y += 56
        if self.teacher:
            foot = tt("Clique num aluno para editar  ·  arraste uma entrega para somar a prática de "
                      "casa  ·  TAB semana/mês  ·  ← → anterior")
        else:
            foot = (tt("Para somar a prática de casa: o aluno gera a entrega (Ctrl+E na aba "
                       "Estudar) e você arrasta o arquivo para esta janela  ·  ESC volta"))
        h = self.f["small"].render(foot, True, MUTED)
        s.blit(h, (W / 2 - h.get_width() / 2, H - 34))


class MedalsScreen:
    def __init__(self, store: Store, profile: Profile, fonts: dict):
        self.store = store
        self.p = profile
        self.f = fonts

    def handle_event(self, ev) -> Optional[str]:
        if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_c,
                                                    pygame.K_BACKSPACE, pygame.K_RETURN):
            return "fechar"
        return None

    def draw(self, s):
        from .profile_screen import draw_profile_avatar
        s.fill(BG)
        draw_profile_avatar(s, self.store, self.p, (100, 70), 70, self.f["mid"])
        t = self.f["big"].render(tt("Conquistas de {0}", self.p.name), True, TEXT)
        s.blit(t, (160, 30))
        items = MD.compute(self.store, self.p.id)
        won = sum(1 for _m, w, _p, _c in items if w)
        st = self.store.streak(self.p.id)
        sub = (tt("{0} de {1} medalhas  ·  sequência {2} (recorde {3})  ·  proteções "
                   "guardadas: {4}  ·  folga desta semana: {5}", won, len(items), st.days, st.best, st.protections, tt("disponível") if st.free_off else tt("usada")))
        s.blit(self.f["body"].render(sub, True, MUTED), (162, 84))
        cols, cw, ch = 6, 196, 150
        x0, y0 = (W - cols * cw) / 2, 140
        for i, (m, w, prog, cur) in enumerate(items):
            cx = x0 + (i % cols) * cw + cw / 2
            cy = y0 + (i // cols) * ch + 40
            MD.draw_medal(s, (cx, cy), 30, m, w, self.f["name"], prog)
            nm = self.f["small"].render(tt(m.name), True, TEXT if w else MUTED)
            s.blit(nm, (cx - nm.get_width() / 2, cy + 46))
            desc = tt(m.desc) if w else f"{tt(m.desc)} ({min(cur, m.target)}/{m.target})"
            if m.measure == "minutes" and not w:
                desc = f"{tt(m.desc)} ({fmt_minutes(cur * 60)})"
            words, lines, cur = desc.split(), [], ""
            for w_ in words:                                  # quebra em até 2 linhas
                t_ = (cur + " " + w_).strip()
                if self.f["tiny"].size(t_)[0] <= cw - 12 or not cur:
                    cur = t_
                else:
                    lines.append(cur); cur = w_
            lines.append(cur)
            for k, line in enumerate(lines[:2]):
                d = self.f["tiny"].render(line, True, MUTED)
                s.blit(d, (cx - d.get_width() / 2, cy + 64 + 14 * k))
        h = self.f["small"].render(tt("ESC volta"), True, MUTED)
        s.blit(h, (W / 2 - h.get_width() / 2, H - 34))
