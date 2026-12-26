"""Editor do aluno: nome, avatar (parte por parte) e meta semanal de prática.

O avatar tem um TRAÇO: o do OpenJam ou um do DiceBear (Open Peeps, Adventurer, Micah — ver
tracos.py). As linhas de peças e cores mudam conforme o traço; o fundo e o instrumento valem
para todos. As escolhas de cada traço ficam guardadas: voltar a um traço recupera o que era.

Teclas:
  ↑ ↓          escolher a linha (nome, código, meta, traço, fundo, cabelo…)
  ← →          trocar a opção da linha (ou clique nas miniaturas)
  ENTER        no nome/código: editar; nas outras linhas: salvar

Código do aluno: na máquina do professor ele é gerado ao criar o aluno; em casa, o aluno
digita aqui o código que o professor passou, para a entrega atualizar o perfil dele na escola.
  R            sortear um avatar ("normal": a maioria das partes sóbrias)
  SHIFT+R      sortear maluco (quase tudo divertido)
  ESC          cancelar (ou terminar de editar o nome)
"""
from __future__ import annotations

import copy
import random
import time
from typing import Optional

import pygame

from . import avatar as AV
from .app import BG, MUTED, TEXT, H, W, dim
from .store import WEEKLY_GOALS, Profile, Store
from .i18n import tt

JAM = (240, 192, 32)

TOP_ROWS = [("nome", "Nome"), ("codigo", "Código do aluno"), ("meta", "Meta semanal"),
            ("traco", "Traço"), ("fundo", "Fundo")]
OPENJAM_ROWS = ([("pele", "Pele"), ("camiseta", "Camiseta"), ("cabelo", "Cabelo"),
                 ("cor_cabelo", "Cor do cabelo")]
                + [(c, n) for c, n, _o in AV.CATEGORIES if c not in ("cabelo", "instrumento")])
END_ROWS = [("instrumento", "Instrumento")]
ROWS = TOP_ROWS + OPENJAM_ROWS + END_ROWS          # as linhas do traço OpenJam
VISIBLE_ROWS = 15


class ProfileEditor:
    def __init__(self, store: Store, profile: Optional[Profile] = None,
                 rnd: Optional[random.Random] = None):
        self.store = store
        self.profile = profile
        self.cat = AV.catalog()
        self.rnd = rnd or random.Random()
        if profile is not None:
            self.name = profile.name
            self.avatar = AV.normalize(profile.avatar) if profile.avatar \
                else AV.random_avatar(self.cat, self.rnd)
            self.goal = profile.weekly_goal
            self.code = profile.code
        else:
            self.name = ""
            self.avatar = AV.random_avatar(self.cat, self.rnd)
            self.goal = 60
            self.code = ""                            # gerado ao salvar (ou o do professor)
        self.row = 0
        self.scroll = 0
        self.editing = "nome" if profile is None else None   # campo de texto sendo editado
        self.error = ""
        self._thumb_rects: list = []
        self._row_rects: list = []

    # -------------------------------------------------------------- opções
    @property
    def traco(self) -> str:
        t = self.avatar.get("traco") or "openjam"
        return t if t in dict(AV.tracos()) else "openjam"

    @property
    def rows(self) -> list[tuple[str, str]]:
        if self.traco == "openjam":
            return ROWS
        from . import tracos as T
        mid = ([("db:" + c, n) for c, n, _o, _v in T.parts(self.traco)]
               + [("dbc:" + k, n) for k, n, _v in T.colors(self.traco)])
        return TOP_ROWS + mid + END_ROWS

    @property
    def key(self) -> str:
        rows = self.rows
        self.row = min(self.row, len(rows) - 1)
        return rows[self.row][0]

    def _db(self) -> dict:
        """Escolhas do aluno no traço atual do DiceBear."""
        from . import tracos as T
        d = self.avatar.setdefault("dicebear", {})
        d[self.traco] = T.normalize(self.traco, d.get(self.traco))
        return d[self.traco]

    def options(self, key: Optional[str] = None) -> list:
        key = key or self.key
        if key == "meta":
            return [g for g, _n in WEEKLY_GOALS]
        if key == "traco":
            return [t for t, _n in AV.tracos()]
        if key.startswith("db:"):
            from . import tracos as T
            for c, _n, opt, variants in T.parts(self.traco):
                if c == key[3:]:
                    return ([None] if opt else []) + variants
            return []
        if key.startswith("dbc:"):
            from . import tracos as T
            return next((v for k, _n, v in T.colors(self.traco) if k == key[4:]), [])
        if key in AV.PALETTES:
            return list(range(len(AV.PALETTES[key])))
        if key in AV.CATEGORY_IDS:
            return self.cat.options(key, keep=self.avatar.get(key))
        return []

    @property
    def editing_name(self) -> bool:
        return self.editing is not None

    def value(self, key: Optional[str] = None):
        key = key or self.key
        if key == "meta":
            return self.goal
        if key == "nome":
            return self.name
        if key == "codigo":
            return self.code
        if key == "traco":
            return self.traco
        if key.startswith("db:"):
            return self._db()["partes"].get(key[3:])
        if key.startswith("dbc:"):
            return self._db()["cores"].get(key[4:])
        return self.avatar.get(key)

    def set_value(self, v, key: Optional[str] = None, avatar: Optional[dict] = None):
        """Muda uma opção (no avatar do editor ou numa cópia, para as miniaturas)."""
        key = key or self.key
        a = self.avatar if avatar is None else avatar
        if key == "meta":
            self.goal = v
        elif key == "traco":
            a["traco"] = v
            if v != "openjam":
                from . import tracos as T
                a.setdefault("dicebear", {})[v] = T.normalize(v, a.get("dicebear", {}).get(v))
        elif key.startswith("db:") or key.startswith("dbc:"):
            from . import tracos as T
            tr = a.get("traco")
            d = a.setdefault("dicebear", {})
            d[tr] = T.normalize(tr, d.get(tr))
            if key.startswith("db:"):
                d[tr]["partes"][key[3:]] = v
            else:
                d[tr]["cores"][key[4:]] = v
        else:
            a[key] = v

    def step(self, d: int):
        opts = self.options()
        if not opts:
            return
        cur = self.value()
        i = opts.index(cur) if cur in opts else 0
        self.set_value(opts[(i + d) % len(opts)])

    def label(self, key: str, v) -> str:
        if key == "nome":
            return v or "—"
        if key == "codigo":
            from .store import fmt_code
            c = v.replace("-", "").upper() if v else ""
            return fmt_code(c) if len(c) == 6 else (v or tt("gerado ao salvar"))
        if key == "meta":
            name = dict(WEEKLY_GOALS)[v]
            return name if not v else tt("{0}: {1} min por semana", name, v)
        if key == "traco":
            return dict(AV.tracos()).get(v, v)
        if key.startswith("db:") or key.startswith("dbc:"):
            opts = self.options(key)
            if v is None:
                return tt("Nenhum")
            i = opts.index(v) + (0 if None in opts else 1) if v in opts else 1
            n = len([o for o in opts if o is not None])
            return (tt("Opção {0} de {1}", i, n) if key.startswith("db:")
                    else tt("Cor {0} de {1}", i, n))
        if key in AV.PALETTES:
            return tt(AV.PALETTES[key][v][1])
        it = self.cat.get(v)
        return tt(it.name) if it else tt("Nenhum")

    def randomize(self, crazy: bool = False):
        self.avatar = AV.random_avatar(self.cat, self.rnd, fun_chance=0.9 if crazy else 0.25,
                                       traco=self.traco, keep=self.avatar)

    # -------------------------------------------------------------- salvar
    def save(self) -> Optional[Profile]:
        from .store import normalize_code
        code = None
        if self.code and (self.profile is None or self.code != self.profile.code):
            try:
                code = normalize_code(self.code)
                other = self.store.find_by_code(code)
                if other and (self.profile is None or other.id != self.profile.id):
                    raise ValueError(tt("Esse código já é de {0} neste computador", other.name))
            except ValueError as e:
                self.error = str(e)
                self.row, self.editing = 1, "codigo"
                return None
        try:
            if self.profile is None:
                p = self.store.create_profile(self.name)
            else:
                if self.name != self.profile.name:
                    self.store.rename_profile(self.profile.id, self.name)
                p = self.profile
        except ValueError as e:
            self.error = str(e)
            self.row, self.editing = 0, "nome"
            return None
        if code:
            self.store.set_code(p.id, code)
        return self.store.update_prefs(p.id, avatar=self.avatar, meta_semanal=self.goal)

    # ------------------------------------------------------------- eventos
    def handle_event(self, ev):
        """Devolve o Profile salvo, 'cancelar' ou None."""
        if self.editing:
            field = self.editing
            text = self.name if field == "nome" else self.code
            limit = 40 if field == "nome" else 7
            if ev.type == pygame.TEXTINPUT and ev.text.isprintable():
                if len(text) < limit:
                    text += ev.text.upper() if field == "codigo" else ev.text
                self.error = ""
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_BACKSPACE:
                    text = text[:-1]
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB, pygame.K_DOWN):
                    if field == "nome" and not self.name.strip():
                        self.error = tt("Digite um nome")
                    else:
                        self.editing = None
                        self.row = [k for k, _n in self.rows].index(field) + 1
                elif ev.key == pygame.K_ESCAPE:
                    if field == "nome" and self.profile is None and not self.name.strip():
                        return "cancelar"
                    self.editing = None
            if field == "nome":
                self.name = text
            else:
                self.code = text
            return None
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE:
                return "cancelar"
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.key in ("nome", "codigo"):
                    self.editing = self.key
                    return None
                return self.save()
            if k == pygame.K_UP:
                self.row = (self.row - 1) % len(self.rows)
            elif k == pygame.K_DOWN:
                self.row = (self.row + 1) % len(self.rows)
            elif k == pygame.K_LEFT:
                self.step(-1)
            elif k == pygame.K_RIGHT:
                self.step(1)
            elif k == pygame.K_r:
                self.randomize(crazy=bool(ev.mod & pygame.KMOD_SHIFT))
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for r, i in self._row_rects:
                if r.collidepoint(ev.pos):
                    self.row = i
                    if self.rows[i][0] in ("nome", "codigo"):
                        self.editing = self.rows[i][0]
                    return None
            for r, v in self._thumb_rects:
                if r.collidepoint(ev.pos):
                    self.set_value(v)
                    return None
        return None

    # -------------------------------------------------------------- desenho
    def draw(self, s: pygame.Surface, fonts: dict):
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((10, 12, 18, 230))
        s.blit(veil, (0, 0))
        box = pygame.Rect(60, 40, W - 120, H - 80)
        pygame.draw.rect(s, (26, 29, 40), box, border_radius=18)
        pygame.draw.rect(s, JAM, box, 2, border_radius=18)
        title = tt("Novo aluno") if self.profile is None else tt("Editar aluno")
        t = fonts["mid"].render(title, True, TEXT)
        s.blit(t, (box.left + 30, box.top + 20))

        # avatar grande
        big = AV.render(self.avatar, 260, self.cat)
        ax, ay = box.left + 50, box.top + 80
        s.blit(big, (ax, ay))
        nm = fonts["name"].render(self.name or "…", True, TEXT)
        s.blit(nm, (ax + 130 - nm.get_width() / 2, ay + 272))
        tip = fonts["small"].render(tt("R sortear") + (tt("  ·  SHIFT+R sortear maluco")
                                                   if self.traco == "openjam" else ""),
                                    True, MUTED)
        s.blit(tip, (ax + 130 - tip.get_width() / 2, ay + 306))
        if self.traco != "openjam":
            from . import tracos as T
            cr = fonts["tiny"].render(tt("Traço: ") + T.credit(self.traco), True, MUTED)
            s.blit(cr, (ax + 130 - cr.get_width() / 2, ay + 330))

        # linhas
        x0, y0 = box.left + 380, box.top + 74
        rw, rh = box.right - 30 - x0, 31
        self._row_rects = []
        rows = self.rows
        self.row = min(self.row, len(rows) - 1)
        if self.row < self.scroll:
            self.scroll = self.row
        elif self.row >= self.scroll + VISIBLE_ROWS:
            self.scroll = self.row - VISIBLE_ROWS + 1
        self.scroll = max(0, min(self.scroll, len(rows) - VISIBLE_ROWS))
        for i, (key, name) in enumerate(rows):
            if not self.scroll <= i < self.scroll + VISIBLE_ROWS:
                continue
            r = pygame.Rect(x0, y0 + (i - self.scroll) * rh, rw, rh - 4)
            sel = i == self.row
            if sel:
                pygame.draw.rect(s, (40, 46, 68), r, border_radius=8)
                pygame.draw.rect(s, JAM, r, 2, border_radius=8)
            lab = fonts["small"].render(tt(name), True, MUTED if not sel else TEXT)
            s.blit(lab, (r.left + 12, r.centery - lab.get_height() / 2))
            v = self.value(key)
            text = self.label(key, v)
            col = TEXT
            if key == self.editing:
                text = self.name if key == "nome" else self.code
                col = JAM
            val = fonts["body"].render(text, True, col)
            vx = r.left + 150
            if sel and key not in ("nome", "codigo"):
                arrows = fonts["body"].render("‹", True, JAM), fonts["body"].render("›", True, JAM)
                s.blit(arrows[0], (vx, r.centery - arrows[0].get_height() / 2))
                vx += 18
                s.blit(arrows[1], (vx + val.get_width() + 8, r.centery - arrows[1].get_height() / 2))
            s.blit(val, (vx, r.centery - val.get_height() / 2))
            if key == self.editing and int(time.perf_counter() * 2) % 2 == 0:
                xx = vx + val.get_width() + 2
                pygame.draw.line(s, JAM, (xx, r.top + 6), (xx, r.bottom - 6), 2)
            it = self.cat.get(v) if key in AV.CATEGORY_IDS else None
            if it is not None and it.period:
                tag = fonts["tiny"].render(it.season_label, True, BG)
                tr = pygame.Rect(0, 0, tag.get_width() + 14, 18)
                tr.midright = (r.right - 10, r.centery)
                pygame.draw.rect(s, (255, 120, 120), tr, border_radius=9)
                s.blit(tag, (tr.left + 7, tr.centery - tag.get_height() / 2))
            swatch = (AV._hex(AV.PALETTES[key][v][0]) if key in AV.PALETTES else
                      AV._hex("#" + v) if key.startswith("dbc:") and v else None)
            if swatch:
                sw = pygame.Rect(0, 0, 18, 18)
                sw.midright = (r.right - 12, r.centery)
                pygame.draw.rect(s, swatch, sw, border_radius=9)
            self._row_rects.append((r, i))
        if len(rows) > VISIBLE_ROWS:                     # barrinha de rolagem
            track = pygame.Rect(box.right - 22, y0, 4, VISIBLE_ROWS * rh - 4)
            pygame.draw.rect(s, (52, 58, 78), track, border_radius=2)
            hh = track.height * VISIBLE_ROWS / len(rows)
            yy = track.top + (track.height - hh) * self.scroll / (len(rows) - VISIBLE_ROWS)
            pygame.draw.rect(s, JAM, (track.left, yy, 4, hh), border_radius=2)

        # miniaturas das opções da linha escolhida
        self._thumb_rects = []
        key = self.key
        if key in AV.CATEGORY_IDS or key in AV.PALETTES or key in ("traco",) \
                or key.startswith("db:") or key.startswith("dbc:"):
            opts = self.options()
            cur = self.value()
            n = 9
            i0 = opts.index(cur) if cur in opts else 0
            start = max(0, min(i0 - n // 2, len(opts) - n))
            shown = opts[start:start + n]
            ts = 64
            tx = box.left + 50
            ty = box.bottom - 96
            for j, v in enumerate(shown):
                a = copy.deepcopy(self.avatar)
                self.set_value(v, key, a)
                img = AV.render(a, ts, self.cat)
                r = pygame.Rect(tx + j * (ts + 12), ty, ts, ts)
                s.blit(img, r)
                if v == cur:
                    pygame.draw.circle(s, JAM, r.center, ts / 2 + 4, 3)
                self._thumb_rects.append((r, v))
            more = len(opts) - len(shown)
            if more > 0:
                m = fonts["small"].render(tt("{0} opções  ← →", len(opts)), True, MUTED)
                s.blit(m, (tx + len(shown) * (ts + 12) + 6, ty + ts / 2 - m.get_height() / 2))

        hint = ((tt("digite o código que o professor passou (ex.: K7M-Q2P) · ENTER confirma")
                 if self.editing == "codigo" else tt("digite o nome · ENTER confirma"))
                if self.editing else
                tt("↑↓ escolher  ·  ← → trocar  ·  ENTER salvar  ·  R sortear  ·  ESC "
                   "cancelar"))
        if self.error:
            hint = self.error
        h = fonts["small"].render(hint, True, (255, 150, 60) if self.error else MUTED)
        s.blit(h, (box.centerx - h.get_width() / 2, box.bottom - 26))
