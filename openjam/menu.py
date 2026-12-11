"""Menu inicial: escolher o instrumento e a música (com busca por título/artista).

Dois modos, nas abas do topo (F1 alterna):
  Tocar     a biblioteca de músicas (o que existia antes);
  Estudar   exercícios gerados (exercises.py): escalas com acompanhamento na guitarra,
            vocalises no canto — cada um com nível (Iniciante / Intermediário / Avançado),
            e um painel com o objetivo, as dicas e o desenho da escala no braço.

Teclas:
  digitar      busca por título, artista ou nome do arquivo (sem acento, sem maiúsculas)
  ↑ ↓ PgUp PgDn Home End   escolher a música
  ENTER        tocar a música escolhida
  ← →          trocar de instrumento
  TAB          ordenar por título / artista  (Estudar: filtrar por nível)
  F1           alterna Tocar / Estudar
  F5           procurar músicas novas nas pastas
  Ctrl+L       letra sincronizada da música escolhida: adicionar, trocar, remover,
               deslocar no tempo (ver lyrics_panel.py)
  ESC          limpa a busca; com a busca vazia, sai
Mouse: clique escolhe, duplo clique toca, rodinha rola a lista.
"""
from __future__ import annotations

import os
import time
from typing import Callable, Optional

import pygame

from .app import (BG, GRID, GRID_C, MUTED, STRING_COLORS, TEXT, VOICE_COLORS, H, W, dim,
                  load_icon)
from .library import INSTRUMENTS, SongEntry, search, sort_entries

ACCENT = VOICE_COLORS[0]
JAM = (240, 192, 32)        # amarelo do logo
ROW_H = 54
KIND_COLORS = {"ultrastar": (250, 210, 80), "musicxml": (150, 120, 255), "midi": (90, 220, 210),
               "faixas": (255, 110, 170), "audio": (255, 140, 90), "demo": (180, 220, 90)}
MODES = [("tocar", "Tocar"), ("estudar", "Estudar")]


class Menu:
    def __init__(self, entries: list[SongEntry], dirs: list[str],
                 rescan: Optional[Callable[[], list[SongEntry]]] = None):
        self.all = entries
        self.dirs = dirs
        self.rescan = rescan
        self.query = ""
        self.sort_by = "titulo"
        self.instrument = 0
        self.sel = 0
        self.scroll = 0
        self.message: tuple[str, float] = ("", 0.0)
        self.error = ""
        self._last_click = (0.0, -1)
        self._row_rects: list[tuple[pygame.Rect, int]] = []
        self._inst_rects: list[pygame.Rect] = []
        self.list_rect = pygame.Rect(40, 222, W - 80, H - 222 - 56)
        self.panel = None   # painel de letra aberto (LyricsPanel)
        self._opt_rects: dict[str, pygame.Rect] = {}
        from . import settings
        from .scoring import DEFAULT_LEVEL, LEVELS
        lvl = settings.get("nivel", DEFAULT_LEVEL)
        self.level = lvl if lvl in LEVELS else DEFAULT_LEVEL
        mode = settings.get("modo", "tocar")
        self.mode = mode if mode in dict(MODES) else "tocar"
        self.ex_level: Optional[str] = None     # filtro de nível dos exercícios (None = todos)
        self._mode_rects: list[tuple[pygame.Rect, str]] = []
        self.list_rect.width = (W - 80) * (0.56 if self.studying else 1)
        self._refilter()

    # ------------------------------------------------------------- estado
    @property
    def instrument_id(self) -> str:
        return INSTRUMENTS[self.instrument][0]

    def cycle_level(self, step: int = 1) -> None:
        """Nível de exigência (F4 ou clique): Iniciante → Intermediário → Avançado."""
        from . import settings
        from .scoring import LEVEL_ORDER, LEVELS
        i = (LEVEL_ORDER.index(self.level) + step) % len(LEVEL_ORDER)
        self.level = LEVEL_ORDER[i]
        settings.put("nivel", self.level)
        self.notify(f"Nível: {LEVELS[self.level].name}")

    def latency_ms(self) -> Optional[int]:
        """Latência calibrada para o instrumento escolhido (None = nunca calibrada)."""
        from . import settings
        v = settings.get(settings.latency_key(self.instrument_id))
        return int(v) if isinstance(v, (int, float)) else None

    @property
    def instrument_ready(self) -> bool:
        return INSTRUMENTS[self.instrument][2]

    @property
    def studying(self) -> bool:
        return self.mode == "estudar"

    def set_mode(self, mode: str):
        from . import settings
        if mode == self.mode:
            return
        self.mode = mode
        settings.put("modo", mode)
        self.query = ""
        self._refilter()
        self.list_rect.width = (W - 80) * (0.56 if self.studying else 1)

    def cycle_ex_level(self):
        from .exercises import LEVEL_NAMES, LEVEL_ORDER
        order = [None] + LEVEL_ORDER
        self.ex_level = order[(order.index(self.ex_level) + 1) % len(order)]
        self._refilter(self.selected)
        self.notify("Exercícios: " + (LEVEL_NAMES[self.ex_level] if self.ex_level else "todos os níveis"))

    def _refilter(self, keep: Optional[SongEntry] = None):
        if self.studying:
            from .exercises import exercises_for
            self.items = [e for e in exercises_for(self.instrument_id, self.ex_level)
                          if e.matches(self.query)]
        else:
            self.items = sort_entries(search(self.all, self.query, self.instrument_id),
                                      self.sort_by)
        if not self.instrument_ready:
            self.items = []
        self.sel = self.items.index(keep) if keep in self.items else 0
        self.scroll = 0
        self._ensure_visible()

    @property
    def visible_rows(self) -> int:
        return max(1, self.list_rect.height // ROW_H)

    def _ensure_visible(self):
        n = self.visible_rows
        if self.sel < self.scroll:
            self.scroll = self.sel
        elif self.sel >= self.scroll + n:
            self.scroll = self.sel - n + 1
        self.scroll = max(0, min(self.scroll, max(0, len(self.items) - n)))

    def move(self, d: int):
        if self.items:
            self.sel = max(0, min(len(self.items) - 1, self.sel + d))
            self._ensure_visible()

    def set_instrument(self, i: int):
        self.instrument = i % len(INSTRUMENTS)
        self._refilter()
        name, ok = INSTRUMENTS[self.instrument][1], INSTRUMENTS[self.instrument][2]
        if not ok:
            self.notify(f"{name}: em breve")

    def type_text(self, text: str):
        cur = self.selected
        self.query += text
        self._refilter(cur)

    def backspace(self, word: bool = False):
        cur = self.selected
        if word:
            self.query = self.query.rstrip()
            self.query = self.query[:self.query.rfind(" ") + 1] if " " in self.query else ""
        else:
            self.query = self.query[:-1]
        self._refilter(cur)

    def notify(self, msg: str, secs: float = 2.5):
        self.message = (msg, time.perf_counter() + secs)

    @property
    def selected(self) -> Optional[SongEntry]:
        return self.items[self.sel] if self.items else None

    # ------------------------------------------------------------- eventos
    def handle_event(self, ev) -> Optional[str]:
        """Devolve 'play', 'quit' ou None."""
        if ev.type == pygame.QUIT:
            return "quit"
        if self.panel is not None:
            if not self.panel.handle_event(ev):
                self.close_lyrics()
            return None
        if ev.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self.error = ""
        if ev.type == pygame.TEXTINPUT:
            if ev.text.isprintable():
                self.type_text(ev.text)
        elif ev.type == pygame.KEYDOWN:
            return self.handle_key(ev.key, ev.mod)
        elif ev.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, min(self.scroll - ev.y * 3,
                                     max(0, len(self.items) - self.visible_rows)))
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for r, mode in self._mode_rects:
                if r.collidepoint(ev.pos):
                    self.set_mode(mode)
                    return None
            for i, r in enumerate(self._inst_rects):
                if r.collidepoint(ev.pos):
                    self.set_instrument(i)
                    return None
            if self._opt_rects.get("nivel", pygame.Rect(0, 0, 0, 0)).collidepoint(ev.pos):
                self.cycle_level()
                return None
            if self._opt_rects.get("latencia", pygame.Rect(0, 0, 0, 0)).collidepoint(ev.pos) \
                    and self.instrument_ready:
                return "calibrar"
            for r, idx in self._row_rects:
                if r.collidepoint(ev.pos):
                    now = time.perf_counter()
                    double = self._last_click[1] == idx and now - self._last_click[0] < 0.4
                    self.sel = idx
                    self._last_click = (now, idx)
                    if double:
                        return "play"
        return None

    def handle_key(self, key, mod: int = 0) -> Optional[str]:
        ctrl = mod & (pygame.KMOD_CTRL | pygame.KMOD_META)
        if key == pygame.K_ESCAPE:
            if self.query:
                cur = self.selected
                self.query = ""
                self._refilter(cur)
                return None
            return "quit"
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if not self.instrument_ready:
                self.notify(f"{INSTRUMENTS[self.instrument][1]} ainda não está disponível")
                return None
            return "play" if self.selected else None
        if key == pygame.K_F2 and self.instrument_id == "guitarra":
            return "afinador"
        if key == pygame.K_F3 and self.instrument_ready:
            return "calibrar"
        if key == pygame.K_F4:
            self.cycle_level()
            return None
        if key == pygame.K_F1:
            self.set_mode("tocar" if self.studying else "estudar")
            return None
        if key == pygame.K_UP:
            self.move(-1)
        elif key == pygame.K_DOWN:
            self.move(1)
        elif key == pygame.K_PAGEUP:
            self.move(-self.visible_rows)
        elif key == pygame.K_PAGEDOWN:
            self.move(self.visible_rows)
        elif key == pygame.K_HOME and not self.query:
            self.move(-len(self.items))
        elif key == pygame.K_END and not self.query:
            self.move(len(self.items))
        elif key == pygame.K_LEFT:
            self.set_instrument(self.instrument - 1)
        elif key == pygame.K_RIGHT:
            self.set_instrument(self.instrument + 1)
        elif key == pygame.K_TAB and self.studying:
            self.cycle_ex_level()
        elif key == pygame.K_TAB:
            self.sort_by = "artista" if self.sort_by == "titulo" else "titulo"
            self._refilter(self.selected)
            self.notify(f"Ordenado por {'artista' if self.sort_by == 'artista' else 'título'}")
        elif key == pygame.K_BACKSPACE:
            self.backspace(word=bool(ctrl))
        elif key == pygame.K_l and ctrl:
            self.open_lyrics()
        elif key == pygame.K_u and ctrl:
            self.query = ""
            self._refilter(self.selected)
        elif key == pygame.K_F5 and self.rescan:
            cur = self.selected
            self.all = self.rescan()
            self._refilter(cur)
            self.notify(f"{len(self.all)} músicas na biblioteca")
        return None

    def open_lyrics(self):
        e = self.selected
        if e is None or self.studying:
            return
        if not e.path:
            self.notify("A música demo não aceita letra .lrc")
            return
        from .lyrics_panel import LyricsPanel
        self.panel = LyricsPanel(e, self.dirs)

    def close_lyrics(self):
        panel, self.panel = self.panel, None
        if panel and panel.changed and self.rescan:   # a letra pode trazer título/artista
            path = panel.path
            self.all = self.rescan()
            keep = next((x for x in self.all if x.path == path), None)
            self._refilter(keep)

    # ------------------------------------------------------------- desenho
    def init_fonts(self):
        f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
        fb = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica", bold=True) or f
        self.font = pygame.font.Font(f, 16)
        self.font_small = pygame.font.Font(f, 13)
        self.font_tiny = pygame.font.Font(f, 11)
        self.font_row = pygame.font.Font(fb, 18)
        self.font_mid = pygame.font.Font(f, 22)
        self.font_big = pygame.font.Font(fb, 40)
        icon = load_icon()
        self.icon = pygame.transform.smoothscale(icon, (48, 48)) if icon else None

    def draw(self, screen: pygame.Surface, loading: str = ""):
        s = screen
        s.fill(BG)
        # título
        x0 = 40
        if self.icon:
            s.blit(self.icon, (40, 24))
            x0 = 40 + 48 + 14
        open_ = self.font_big.render("Open", True, TEXT)
        jam = self.font_big.render("Jam", True, JAM)
        s.blit(open_, (x0, 26)); s.blit(jam, (x0 + open_.get_width(), 26))
        sub = self.font.render("Escolha o instrumento e "
                               + ("o exercício" if self.studying else "a música"), True, MUTED)
        s.blit(sub, (x0 + open_.get_width() + jam.get_width() + 18, 46))
        self._draw_modes(s)

        # instrumentos
        self._inst_rects = []
        x = 40
        for i, (_iid, name, ok) in enumerate(INSTRUMENTS):
            sel = i == self.instrument
            lab = self.font_mid.render(name, True, BG if sel else (TEXT if ok else MUTED))
            extra = self.font_small.render("em breve", True, BG if sel else MUTED) if not ok else None
            wdt = lab.get_width() + 36 + (extra.get_width() + 10 if extra else 0)
            r = pygame.Rect(x, 92, wdt, 44)
            col = ACCENT if ok else (110, 116, 140)
            if sel:
                pygame.draw.rect(s, col, r, border_radius=22)
            else:
                pygame.draw.rect(s, dim(col, 0.6), r, 2, border_radius=22)
            s.blit(lab, (r.left + 18, r.centery - lab.get_height() / 2))
            if extra:
                s.blit(extra, (r.left + 28 + lab.get_width(), r.centery - extra.get_height() / 2 + 2))
            self._inst_rects.append(r)
            x += wdt + 12
        self._draw_options(s)

        # busca
        box = pygame.Rect(40, 156, W - 80, 46)
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=23)
        pygame.draw.rect(s, ACCENT if self.query else GRID_C, box, 2, border_radius=23)
        cx, cy = box.left + 26, box.centery - 2
        pygame.draw.circle(s, MUTED, (cx, cy), 8, 2)
        pygame.draw.line(s, MUTED, (cx + 6, cy + 6), (cx + 12, cy + 12), 3)
        if self.query:
            q = self.font_mid.render(self.query, True, TEXT)
        else:
            q = self.font_mid.render("Buscar exercício…" if self.studying
                                     else "Buscar por título ou artista…", True, MUTED)
        s.blit(q, (box.left + 48, box.centery - q.get_height() / 2))
        if int(time.perf_counter() * 2) % 2 == 0:
            xq = box.left + 48 + (q.get_width() if self.query else 0) + 2
            pygame.draw.line(s, TEXT, (xq, box.top + 12), (xq, box.bottom - 12), 2)
        n = len(self.items)
        if self.studying:
            from .exercises import LEVEL_NAMES
            info = self.font_small.render(
                f"{n} exercício{'s' if n != 1 else ''} · nível: "
                f"{LEVEL_NAMES[self.ex_level] if self.ex_level else 'todos'} (TAB)", True, MUTED)
        else:
            info = self.font_small.render(
                f"{n} música{'s' if n != 1 else ''} · ordem: "
                f"{'artista' if self.sort_by == 'artista' else 'título'} (TAB)", True, MUTED)
        s.blit(info, (box.right - info.get_width() - 22, box.centery - info.get_height() / 2))

        # lista
        self._draw_list(s)
        if self.studying and self.instrument_ready:
            self._draw_details(s)

        # rodapé
        guitar = self.instrument_id == "guitarra"
        if self.studying:
            hint = ("↑↓ escolher  ·  ENTER começar  ·  ←→ instrumento  ·  TAB nível  ·  "
                    + ("F2 afinador  ·  " if guitar else "")
                    + "F1 tocar músicas  ·  ESC " + ("limpar busca" if self.query else "sair"))
        else:
            hint = ("digite para buscar  ·  ↑↓ escolher  ·  ENTER "
                    + ("tocar" if guitar else "cantar")
                    + "  ·  ←→ instrumento  ·  "
                    + ("F2 afinador  ·  " if guitar else "")
                    + "TAB ordenar  ·  F1 estudar  ·  F5 atualizar  ·  Ctrl+L letra  ·  ESC "
                    + ("limpar busca" if self.query else "sair"))
        h = self.font_small.render(hint, True, MUTED)
        s.blit(h, (W / 2 - h.get_width() / 2, H - 34))

        text, until = self.message
        if self.error:
            text, until = self.error, float("inf")
        if text and time.perf_counter() < until:
            col = (255, 150, 60) if self.error else TEXT
            ts = self.font.render(text, True, col)
            b = pygame.Rect(0, 0, ts.get_width() + 32, 36)
            b.midbottom = (W / 2, H - 52)
            pygame.draw.rect(s, (40, 44, 62), b, border_radius=18)
            s.blit(ts, (b.left + 16, b.top + 9))
        if loading:
            veil = pygame.Surface((W, H), pygame.SRCALPHA)
            veil.fill((10, 12, 18, 200))
            s.blit(veil, (0, 0))
            t1 = self.font_mid.render(loading, True, TEXT)
            s.blit(t1, (W / 2 - t1.get_width() / 2, H / 2 - 30))
            t2 = self.font_small.render("Na primeira vez, faixas e gravações são analisadas "
                                        "(pode levar alguns segundos).", True, MUTED)
            s.blit(t2, (W / 2 - t2.get_width() / 2, H / 2 + 8))
        if self.panel is not None and not loading:
            self.panel.draw(s, (self.font, self.font_small, self.font_row, self.font_mid))

    def _draw_options(self, s):
        """Nível e latência: dois botões discretos à direita da fila de instrumentos."""
        from .scoring import LEVELS
        self._opt_rects = {}
        lat = self.latency_ms()
        items = [("nivel", f"Exigência: {LEVELS[self.level].name}", "F4")]
        if self.instrument_ready:
            items.append(("latencia", (f"Latência: {lat} ms" if lat is not None
                                       else "Latência: calibrar"), "F3"))
        x = W - 40
        for key, text, fk in reversed(items):
            lab = self.font_small.render(text, True, TEXT)
            kk = self.font_small.render(fk, True, MUTED)
            wdt = lab.get_width() + kk.get_width() + 34
            r = pygame.Rect(x - wdt, 99, wdt, 30)
            pygame.draw.rect(s, (30, 33, 46), r, border_radius=15)
            pygame.draw.rect(s, (58, 63, 84), r, 1, border_radius=15)
            s.blit(lab, (r.left + 14, r.centery - lab.get_height() / 2))
            s.blit(kk, (r.right - kk.get_width() - 12, r.centery - kk.get_height() / 2))
            self._opt_rects[key] = r
            x = r.left - 10

    def _draw_list(self, s):
        r = self.list_rect
        self._row_rects = []
        if not self.instrument_ready:
            name = INSTRUMENTS[self.instrument][1]
            self._center_msg(s, f"{name}: ainda não disponível",
                             "Por enquanto o OpenJam treina canto e guitarra (notas soltas). "
                             "Baixo, teclado e bateria estão no roteiro.")
            return
        if not self.items:
            if self.studying:
                self._center_msg(s, "Nenhum exercício encontrado",
                                 "TAB troca o nível · ESC limpa a busca")
            elif self.query:
                self._center_msg(s, f"Nada encontrado para “{self.query}”",
                                 "A busca procura no título, no artista e no nome do arquivo. "
                                 "ESC limpa a busca.")
            else:
                where = "  ·  ".join(self.dirs) or "~/Músicas/OpenJam"
                self._center_msg(s, "Nenhuma música na biblioteca",
                                 f"Coloque músicas em: {where}  (ou use --biblioteca PASTA)")
            return
        clip = s.get_clip(); s.set_clip(r)
        for row in range(self.visible_rows + 1):
            idx = self.scroll + row
            if idx >= len(self.items):
                break
            e = self.items[idx]
            rr = pygame.Rect(r.left, r.top + row * ROW_H, r.width, ROW_H - 6)
            sel = idx == self.sel
            pygame.draw.rect(s, (40, 46, 68) if sel else (24, 27, 38), rr, border_radius=10)
            if sel:
                pygame.draw.rect(s, ACCENT, rr, 2, border_radius=10)
            t = self.font_row.render(e.title, True, TEXT)
            s.blit(t, (rr.left + 18, rr.top + 6))
            sub = e.artist or "artista desconhecido"
            a = self.font_small.render(sub, True, MUTED if e.artist else dim(MUTED, 0.6))
            s.blit(a, (rr.left + 18, rr.top + 28))
            # etiqueta do formato (ou do nível do exercício) + nº de vozes
            kc = getattr(e, "tag_color", None) or KIND_COLORS.get(e.kind, MUTED)
            tag = self.font_small.render(e.kind_label, True, kc)
            tr = pygame.Rect(0, 0, tag.get_width() + 20, 24)
            tr.midright = (rr.right - 16, rr.centery)
            pygame.draw.rect(s, kc, tr, 1, border_radius=12)
            s.blit(tag, (tr.left + 10, tr.centery - tag.get_height() / 2))
            info = "  ·  ".join(x for x in (getattr(e, "extra", ""),
                                            f"{e.voices} vozes" if e.voices > 1 else "") if x)
            right = tr.left
            if info:
                v = self.font_small.render(info, True, MUTED)
                right = tr.left - v.get_width() - 14
                s.blit(v, (right, rr.centery - v.get_height() / 2))
            if sel and e.path:
                p = self.font_small.render(_short(e.path), True, dim(MUTED, 0.7))
                px = rr.left + 30 + max(t.get_width(), a.get_width())
                room = right - 20 - px
                if room > 40:
                    s.blit(p, (px, rr.top + 28), pygame.Rect(0, 0, room, p.get_height()))
            self._row_rects.append((rr, idx))
        s.set_clip(clip)
        # barra de rolagem
        n = len(self.items)
        if n > self.visible_rows:
            frac = self.visible_rows / n
            bh = max(30, r.height * frac)
            by = r.top + (r.height - bh) * self.scroll / max(1, n - self.visible_rows)
            pygame.draw.rect(s, GRID, (r.right + 10, r.top, 5, r.height), border_radius=2)
            pygame.draw.rect(s, GRID_C, (r.right + 10, by, 5, bh), border_radius=2)

    def _draw_modes(self, s):
        """Abas Tocar / Estudar, à direita do título."""
        self._mode_rects = []
        x = W - 40
        for mode, name in reversed(MODES):
            sel = mode == self.mode
            lab = self.font_mid.render(name, True, BG if sel else TEXT)
            r = pygame.Rect(0, 0, lab.get_width() + 40, 42)
            r.topright = (x, 26)
            if sel:
                pygame.draw.rect(s, JAM, r, border_radius=21)
            else:
                pygame.draw.rect(s, (58, 63, 84), r, 2, border_radius=21)
            s.blit(lab, (r.centerx - lab.get_width() / 2, r.centery - lab.get_height() / 2))
            self._mode_rects.append((r, mode))
            x = r.left - 10
        k = self.font_small.render("F1", True, MUTED)
        s.blit(k, (x - k.get_width() - 4, 26 + 21 - k.get_height() / 2))

    def _wrap(self, text: str, font, width: int) -> list[str]:
        out, cur = [], ""
        for w in text.split():
            t = (cur + " " + w).strip()
            if font.size(t)[0] <= width or not cur:
                cur = t
            else:
                out.append(cur); cur = w
        if cur:
            out.append(cur)
        return out

    def _draw_details(self, s):
        """Painel do exercício escolhido: objetivo, desenho da escala (ou da melodia), dicas."""
        e = self.selected
        lr = self.list_rect
        box = pygame.Rect(lr.right + 30, lr.top, W - 40 - lr.right - 30, lr.height - 6)
        pygame.draw.rect(s, (24, 27, 38), box, border_radius=12)
        if e is None:
            return
        x, y, wdt = box.left + 20, box.top + 16, box.width - 40
        # nível + andamento + acompanhamento
        tag = self.font_small.render(e.level_name, True, BG)
        tr = pygame.Rect(x, y, tag.get_width() + 20, 24)
        pygame.draw.rect(s, e.tag_color, tr, border_radius=12)
        s.blit(tag, (tr.left + 10, tr.centery - tag.get_height() / 2))
        style = {"piano": "piano"}.get(e.style, e.style)
        meta = self.font_small.render(f"{e.bpm:g} bpm  ·  acompanhamento: {style}", True, MUTED)
        s.blit(meta, (tr.right + 12, tr.centery - meta.get_height() / 2))
        y = tr.bottom + 12
        for line in self._wrap(e.title, self.font_row, wdt):
            t = self.font_row.render(line, True, TEXT)
            s.blit(t, (x, y)); y += t.get_height() + 2
        y += 6
        for line in self._wrap(e.goal, self.font, wdt):
            t = self.font.render(line, True, (200, 204, 220))
            s.blit(t, (x, y)); y += t.get_height() + 2
        y += 12
        if e.shape:
            y = self._draw_fretboard(s, e, pygame.Rect(x, y, wdt, 150)) + 12
        elif e.pattern:
            head = self.font_small.render("Notas", True, MUTED)
            s.blit(head, (x, y)); y += head.get_height() + 4
            for line in self._wrap(e.pattern, self.font, wdt):
                t = self.font.render(line, True, JAM)
                s.blit(t, (x, y)); y += t.get_height() + 2
            y += 12
        head = self.font_small.render("Dicas", True, MUTED)
        s.blit(head, (x, y)); y += head.get_height() + 4
        for tip in e.tips:
            lines = self._wrap(tip, self.font_small, wdt - 16)
            if y + len(lines) * 17 > box.bottom - 36:
                break
            pygame.draw.circle(s, e.tag_color, (x + 4, y + 8), 3)
            for line in lines:
                t = self.font_small.render(line, True, TEXT)
                s.blit(t, (x + 16, y)); y += 17
            y += 5
        foot = self.font_tiny.render("no exercício: B acompanhamento · M metrônomo · G guia · "
                                     "[ ] transpor", True, MUTED)
        s.blit(foot, (x, box.bottom - 26))

    def _draw_fretboard(self, s, e, r: pygame.Rect) -> int:
        """Desenho da escala no braço: 1ª corda em cima (como na tablatura), tônica dourada."""
        from .exercises import fret_midi
        from .pitch import NOTE_NAMES_PT
        frets = [f for fs in e.shape.values() for f in fs]
        lo, hi = min(frets), max(frets)
        first = max(1, lo)
        last = max(hi, first + 3)
        ncol = last - first + 1
        open_w = 22 if lo == 0 else 0
        left = r.left + 26 + open_w
        cw = (r.right - left) / ncol
        top, sh = r.top + 10, 20                           # espaço entre cordas
        bottom = top + 5 * sh
        # traste zero (pestana) ou número da 1ª casa
        for c in range(ncol + 1):
            xx = left + c * cw
            width = 5 if (c == 0 and first == 1) else 1
            pygame.draw.line(s, (90, 96, 120), (xx, top), (xx, bottom), width)
        for c in range(ncol):
            fr = first + c
            num = self.font_tiny.render(str(fr), True, TEXT if fr in (3, 5, 7, 9, 12) else MUTED)
            s.blit(num, (left + (c + 0.5) * cw - num.get_width() / 2, bottom + 8))
        for corda in range(1, 7):
            yy = top + (corda - 1) * sh
            pygame.draw.line(s, dim(STRING_COLORS[corda], 0.55), (left - open_w, yy), (r.right, yy),
                             1 + (corda > 3))
            name = self.font_tiny.render(str(corda), True, STRING_COLORS[corda])
            s.blit(name, (r.left, yy - name.get_height() / 2))
            for fr in e.shape.get(corda, []):
                xx = left - open_w / 2 - 2 if fr == 0 else left + (fr - first + 0.5) * cw
                midi = fret_midi(corda, fr)
                root = e.root_pc is not None and midi % 12 == e.root_pc
                rad = 8
                if root:                     # tônica: quadrado branco/dourado (não confunde
                    q = pygame.Rect(0, 0, 2 * rad + 2, 2 * rad + 2)   # com a cor da corda)
                    q.center = (int(xx), int(yy))
                    pygame.draw.rect(s, TEXT, q.inflate(4, 4), border_radius=4)
                    pygame.draw.rect(s, JAM, q, border_radius=3)
                    pygame.draw.rect(s, STRING_COLORS[corda], q.inflate(-10, -10), border_radius=2)
                elif fr == 0:
                    pygame.draw.circle(s, STRING_COLORS[corda], (xx, yy), rad - 1, 2)
                else:
                    pygame.draw.circle(s, STRING_COLORS[corda], (xx, yy), rad)
        y = bottom + 26
        if e.root_pc is not None:
            q = pygame.Rect(r.left, y + 1, 13, 13)
            pygame.draw.rect(s, TEXT, q.inflate(2, 2), border_radius=3)
            pygame.draw.rect(s, JAM, q, border_radius=3)
            leg = self.font_small.render(f"tônica ({NOTE_NAMES_PT[e.root_pc]})  ·  números = casas"
                                         + ("  ·  ○ corda solta" if lo == 0 else ""), True, MUTED)
            s.blit(leg, (r.left + 18, y))
            y += leg.get_height()
        return y

    def _center_msg(self, s, title, detail):
        r = self.list_rect
        t = self.font_mid.render(title, True, TEXT)
        s.blit(t, (r.centerx - t.get_width() / 2, r.top + 90))
        d = self.font_small.render(detail, True, MUTED)
        s.blit(d, (r.centerx - d.get_width() / 2, r.top + 128))

    # ------------------------------------------------------------- loop
    def run(self, screen: pygame.Surface) -> Optional[SongEntry]:
        """Mostra o menu até o usuário escolher uma música (ou sair → None).
        Devolve a string "afinador" se pedirem o afinador (F2, na guitarra)."""
        self.init_fonts()
        pygame.display.set_caption("OpenJam")
        pygame.key.start_text_input()
        pygame.key.set_repeat(350, 35)
        fps = pygame.time.Clock()
        try:
            while True:
                for ev in pygame.event.get():
                    act = self.handle_event(ev)
                    if act == "quit":
                        return None
                    if act == "play" and self.selected:
                        self.error = ""
                        return self.selected
                    if act in ("afinador", "calibrar"):
                        self.error = ""
                        return act          # type: ignore[return-value]
                self.draw(screen)
                pygame.display.flip()
                fps.tick(30)
        finally:
            pygame.key.stop_text_input()
            pygame.key.set_repeat()


def _short(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path
