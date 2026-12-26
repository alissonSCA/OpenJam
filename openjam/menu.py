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
  F6           trocar de aluno (volta para "Quem vai estudar?")
  F7 / Ctrl+O  (Estudar) importar uma atividade do professor (.zip) — ou arraste o zip
               para a janela
  F8           escolher a entrada de áudio (interface/microfone) e o canal

Atividades (aba Estudar): aparecem no topo da lista. ENTER abre o roteiro da atividade:
  ENTER        toca o exercício/música; abre o PDF/vídeo fora do programa (e marca visto)
  ESPAÇO       marca/desmarca PDF ou vídeo como visto
  E            gera a entrega (página HTML com os resultados) para mandar ao professor
  ESC / ⌫      volta para a lista
  DEL          (na lista) remove a atividade, depois de confirmar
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

from . import display
from .app import (BG, GRID, GRID_C, MUTED, STRING_COLORS, TEXT, VOICE_COLORS, H, W, dim,
                  load_icon)
from .library import INSTRUMENTS, SongEntry, search, sort_entries
from .i18n import TRows, date_full, date_short, tt

ACCENT = VOICE_COLORS[0]
JAM = (240, 192, 32)        # amarelo do logo
ROW_H = 54
KIND_COLORS = {"ultrastar": (250, 210, 80), "musicxml": (150, 120, 255), "midi": (90, 220, 210),
               "faixas": (255, 110, 170), "audio": (255, 140, 90), "demo": (180, 220, 90)}
MODES = TRows([("tocar", "Tocar"), ("estudar", "Estudar")])


class Menu:
    def __init__(self, entries: list[SongEntry], dirs: list[str],
                 rescan: Optional[Callable[[], list[SongEntry]]] = None, store=None):
        self.store = store                # perfis, recordes e atividades (None = sem aluno)
        self.activities: list = []
        self.open_act = None              # atividade aberta (roteiro)
        self.picker: Optional[list[dict]] = None   # zips encontrados para importar
        self.picker_sel = 0
        self.confirm_remove = False
        self._best_cache: dict = {}
        self._key_cache: dict = {}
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
        inst = settings.get("instrumento", "voz")
        ids = [i[0] for i in INSTRUMENTS]
        self.instrument = ids.index(inst) if inst in ids else 0
        from .exercises import LEVEL_ORDER as _EXL
        exl = settings.get("nivel_exercicios")
        self.ex_level: Optional[str] = exl if exl in _EXL else None   # filtro (None = todos)
        self.reload_activities()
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
        self.notify(tt("Nível: {0}", tt(LEVELS[self.level].name)))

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
        self.open_act = None
        self.query = ""
        self._refilter()
        self.list_rect.width = (W - 80) * (0.56 if self.studying else 1)

    def cycle_ex_level(self):
        from .exercises import LEVEL_NAMES, LEVEL_ORDER
        order = [None] + LEVEL_ORDER
        self.ex_level = order[(order.index(self.ex_level) + 1) % len(order)]
        from . import settings
        settings.put("nivel_exercicios", self.ex_level)
        self._refilter(self.selected)
        self.notify(tt("Exercícios: ") + (LEVEL_NAMES[self.ex_level] if self.ex_level else tt("todos "
                                                                                           "os "
                                                                                           "níveis")))

    def _refilter(self, keep: Optional[SongEntry] = None):
        if self.studying and self.open_act is not None:
            self.items = [it for it in self.open_act.items if it.matches(self.query)]
        elif self.studying:
            # só as atividades importadas por este aluno, do instrumento escolhido (os
            # exercícios do OpenJam viram pacotes que se importa com F7, se quiser)
            self.items = [a for a in self.activities if a.matches(self.query)
                          and a.for_instrument(self.instrument_id)]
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
        if self.instrument_ready:
            from . import settings
            settings.put("instrumento", self.instrument_id)
        self._refilter()
        name, ok = INSTRUMENTS[self.instrument][1], INSTRUMENTS[self.instrument][2]
        if not ok:
            self.notify(tt("{0}: em breve", name))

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

    # ---------------------------------------------------------- atividades
    def reload_activities(self, select_id: Optional[str] = None):
        if self.store is None or self.store.current is None:
            self.activities = []
        else:
            from .activities import load_all
            self.activities = load_all(self.store)
        if self.open_act is not None:          # reabre a mesma (dados novos)
            self.open_act = next((a for a in self.activities if a.id == self.open_act.id), None)
        self._best_cache.clear()
        keep = next((a for a in self.activities if a.id == select_id), None) \
            if select_id else None
        if hasattr(self, "items"):
            self._refilter(keep)

    def open_activity(self, act):
        self.open_act = act
        self.query = ""
        self.confirm_remove = False
        self._refilter()
        # começa no primeiro item ainda não feito
        for i, it in enumerate(self.items):
            if not it.status(self.store)["done"]:
                self.sel = i; self._ensure_visible(); break

    def close_activity(self):
        act, self.open_act = self.open_act, None
        self.query = ""
        self._refilter(act)

    def activate_item(self, it) -> Optional[str]:
        """ENTER num item do roteiro."""
        if it.playable:
            return "play"
        if it.external:
            from .activities import open_external
            try:
                open_external(it.target)
            except Exception as e:
                self.notify(tt("Não consegui abrir: {0}", e), 4)
                return None
            self.store.set_seen(self.open_act.id, it.key, True)
            self._best_cache.clear()
            self.notify(tt("Abrindo fora do OpenJam… marcado como visto (ESPAÇO desmarca)"), 3.5)
        else:
            self.notify(tt("Instrução do professor — leia no painel ao lado"))
        return None

    def toggle_seen(self, it):
        if not it.external:
            return
        seen = it.key in self.store.seen(self.open_act.id)
        self.store.set_seen(self.open_act.id, it.key, not seen)
        self._best_cache.clear()
        self.notify(tt("Marcado como visto") if not seen else tt("Desmarcado"))

    def export_report(self):
        from .activities import export_report
        try:
            path = export_report(self.open_act, self.store)
        except OSError as e:
            self.error = tt("Não consegui gravar a entrega: {0}", e)
            return
        from .store import fmt_code
        print("Report:", path)
        self.notify(tt("Entrega salva em {0} (código {1}) — mande ao professor", _short(path), fmt_code(self.store.current.code)), 8)

    def open_picker(self):
        if self.store is None or self.store.current is None:
            return
        from .activities import builtin_packs, find_zips
        have = {a for a, _p, _t in self.store.activities()}
        packs = []
        for p in builtin_packs():
            p = dict(p)
            p["imported"] = p["id"] in have
            packs.append(p)
        # primeiro o que veio do professor; depois os pacotes do OpenJam do instrumento atual
        mine = [p for p in packs if p["instrumento"] == self.instrument_id]
        other = [p for p in packs if p["instrumento"] != self.instrument_id]
        self.picker = find_zips(self.dirs) + mine + other
        self.picker_sel = 0

    def busy(self, label: str, fn, screen: Optional[pygame.Surface] = None):
        """Roda `fn()` numa thread e, enquanto isso, mantém a janela viva (desenha "label…" e
        atende o sistema) — sem isso o sistema acha que o programa travou e oferece fechá-lo.
        Devolve o resultado de fn ou levanta a exceção dela. Fechar a janela no meio espera
        a tarefa terminar e devolve 'quit' via `self.closed`."""
        screen = screen or getattr(self, "_screen", None)
        if screen is None:                       # sem janela (testes, linha de comando)
            return fn()
        import threading
        box: dict = {}

        def work():
            try:
                box["ok"] = fn()
            except BaseException as e:          # repassa para a thread principal
                box["err"] = e
        th = threading.Thread(target=work, daemon=True)
        th.start()
        clock = pygame.time.Clock()
        while th.is_alive():
            for ev in display.events():
                if ev.type == pygame.QUIT:
                    self.closed = True
            self.draw(screen, loading=label)
            pygame.display.flip()
            clock.tick(30)
        if "err" in box:
            raise box["err"]
        return box.get("ok")

    def import_path(self, path: str):
        from .activities import ActivityError, import_zip
        try:
            act = self.busy(tt("Importando a atividade…"), lambda: import_zip(path, self.store))
        except ActivityError as e:
            print(f"Could not import {path}:\n{e}")
            first = str(e).splitlines()[0]
            more = tt(" (mais problemas no terminal)") if "\n" in str(e) else ""
            self.error = tt("Atividade com problema: {0}{1}", first, more)
            return
        except Exception as e:
            self.error = tt("Não consegui importar: {0}", e)
            return
        self.picker = None
        if not self.studying:
            self.set_mode("estudar")
        self.open_act = None
        self.reload_activities(act.id)
        self.notify(tt("Atividade importada: {0}", act.title), 4)

    def remove_selected_activity(self):
        from .activities import Activity
        a = self.selected
        if not isinstance(a, Activity):
            return
        self.store.remove_activity(a.id)
        self.confirm_remove = False
        self.reload_activities()
        self.notify(tt("Atividade removida: {0}", a.title))

    def _picker_event(self, ev) -> Optional[str]:
        if ev.type == pygame.KEYDOWN:
            n = len(self.picker)
            if ev.key == pygame.K_ESCAPE:
                self.picker = None
            elif ev.key == pygame.K_UP and n:
                self.picker_sel = (self.picker_sel - 1) % n
            elif ev.key == pygame.K_DOWN and n:
                self.picker_sel = (self.picker_sel + 1) % n
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and n:
                self.import_path(self.picker[self.picker_sel]["path"])
            elif ev.key == pygame.K_o and ev.mod & pygame.KMOD_CTRL:
                with display.windowed():
                    path = _ask_file()
                if path:
                    self.import_path(path)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for r, i in getattr(self, "_picker_rects", []):
                if r.collidepoint(ev.pos):
                    if i == self.picker_sel:
                        self.import_path(self.picker[i]["path"])
                    self.picker_sel = i
        return None

    # ------------------------------------------------------------- eventos
    def handle_event(self, ev) -> Optional[str]:
        """Devolve 'play', 'quit', 'trocar_aluno' ou None."""
        if ev.type == pygame.QUIT:
            return "quit"
        if ev.type == getattr(pygame, "DROPFILE", -1) and self.store is not None:
            path = getattr(ev, "file", "")
            if path.lower().endswith((".html", ".htm")):
                from .activities import ActivityError, receive
                try:
                    _p, msg = receive(path, self.store)
                    self.notify(msg, 6)
                except ActivityError as e:
                    self.error = tt("Não recebi: {0}", e)
            elif path.lower().endswith(".zip"):
                from . import avatar as AV
                from .activities import is_activity_zip
                if is_activity_zip(path):
                    self.import_path(path)
                elif AV.is_pack_zip(path):
                    try:
                        name, n = AV.install_pack(path)
                        self.notify(tt("Itens de avatar instalados: {0} ({1}) — F6 e F2 "
                                        "para usar", name, n), 5)
                    except AV.AvatarError as e:
                        self.error = tt("Itens de avatar com problema: {0}", e)
                else:
                    self.error = tt("Esse zip não é uma atividade nem um pacote de itens de "
                                    "avatar")
            return None
        if self.picker is not None:
            return self._picker_event(ev)
        if self.panel is not None:
            if not self.panel.handle_event(ev):
                self.close_lyrics()
            return None
        if ev.type in (pygame.TEXTINPUT, pygame.KEYDOWN):
            self.error = ""
        if ev.type == pygame.TEXTINPUT:
            if ev.text.isprintable() and self.open_act is None:   # no roteiro não há busca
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
            if getattr(self, "_profile_rect", None) and self._profile_rect.collidepoint(ev.pos):
                return "trocar_aluno"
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
            if self._opt_rects.get("entrada", pygame.Rect(0, 0, 0, 0)).collidepoint(ev.pos):
                return "entrada"
            for r, idx in self._row_rects:
                if r.collidepoint(ev.pos):
                    now = time.perf_counter()
                    double = self._last_click[1] == idx and now - self._last_click[0] < 0.4
                    self.sel = idx
                    self._last_click = (now, idx)
                    if double:
                        return self.handle_key(pygame.K_RETURN)
        return None

    def handle_key(self, key, mod: int = 0) -> Optional[str]:
        ctrl = mod & (pygame.KMOD_CTRL | pygame.KMOD_META)
        from .activities import Activity
        if self.confirm_remove:
            if key in (pygame.K_DELETE, pygame.K_s):
                self.remove_selected_activity()
            else:
                self.confirm_remove = False
            return None
        if key == pygame.K_F6 and self.store is not None:
            return "trocar_aluno"
        if self.studying and key == pygame.K_e and (ctrl or self.open_act is not None):
            if self.store is not None and self.store.current is not None:
                self.export_report()           # entrega da semana: todas as atividades
            return None
        if self.studying and (key == pygame.K_F7 or (key == pygame.K_o and ctrl)):
            if self.store is not None:
                self.open_picker()
            return None
        if self.open_act is not None:                      # roteiro da atividade
            it = self.selected
            if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                self.close_activity()
                return None
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER) and it is not None:
                return self.activate_item(it)
            if key == pygame.K_SPACE and it is not None:
                self.toggle_seen(it)
                return None
            if key == pygame.K_e:
                self.export_report()
                return None
            if key in (pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP, pygame.K_PAGEDOWN,
                       pygame.K_HOME, pygame.K_END, pygame.K_F1, pygame.K_F4, pygame.K_F8):
                pass                                       # seguem o caminho normal
            else:
                return None
        if self.studying and isinstance(self.selected, Activity):
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.open_activity(self.selected)
                return None
            if key == pygame.K_DELETE:
                self.confirm_remove = True
                return None
        if key == pygame.K_ESCAPE:
            if self.query:
                cur = self.selected
                self.query = ""
                self._refilter(cur)
                return None
            return "quit"
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if not self.instrument_ready:
                self.notify(tt("{0} ainda não está disponível", INSTRUMENTS[self.instrument][1]))
                return None
            return "play" if self.selected else None
        if key == pygame.K_F2 and self.instrument_id in ("guitarra", "baixo"):
            return "afinador"
        if key == pygame.K_F3 and self.instrument_ready:
            if self.instrument_id in ("teclado", "bateria"):
                self.notify(tt("Teclado e bateria via MIDI não precisam calibrar: se o som "
                               "que você ouve atrasar, ajuste com - e = durante a música"))
                return None
            return "calibrar"
        if key == pygame.K_F4:
            self.cycle_level()
            return None
        if key == pygame.K_F8:
            return "entrada"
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
            pass
        elif key == pygame.K_TAB:
            self.sort_by = "artista" if self.sort_by == "titulo" else "titulo"
            self._refilter(self.selected)
            self.notify(tt("Ordenado por {0}", tt("artista") if self.sort_by == 'artista' else tt("título")))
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
            self.notify(tt("{0} músicas na biblioteca", len(self.all)))
        return None

    def open_lyrics(self):
        e = self.selected
        if e is None or self.studying:
            return
        if not e.path:
            self.notify(tt("A música demo não aceita letra .lrc"))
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
        self.font_student = pygame.font.Font(fb, 24)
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
        self._draw_modes(s)
        tx = x0 + open_.get_width() + jam.get_width() + 24
        if self.store is not None and self.store.current is not None:
            self._draw_student(s, tx)                 # o aluno, em destaque, ao lado do título
        else:
            sub = self.font.render(tt("Escolha o instrumento e ")
                                   + (tt("a atividade") if self.studying else tt("a música")), True,
                                   MUTED)
            s.blit(sub, (tx - 6, 46))

        # instrumentos
        self._inst_rects = []
        x = 40
        for i, (_iid, name, ok) in enumerate(INSTRUMENTS):
            sel = i == self.instrument
            lab = self.font_mid.render(name, True, BG if sel else (TEXT if ok else MUTED))
            extra = self.font_small.render(tt("em breve"), True, BG if sel else MUTED) if not ok else None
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
        if self.open_act is not None:
            q = self.font_mid.render(tt("Atividade: {0}", self.open_act.title), True, TEXT)
        elif self.query:
            q = self.font_mid.render(self.query, True, TEXT)
        else:
            q = self.font_mid.render(tt("Buscar atividade…") if self.studying
                                     else tt("Buscar por título ou artista…"), True, MUTED)
        s.blit(q, (box.left + 48, box.centery - q.get_height() / 2),
               pygame.Rect(0, 0, box.width - 420, q.get_height()))
        if int(time.perf_counter() * 2) % 2 == 0 and self.open_act is None:
            xq = box.left + 48 + (q.get_width() if self.query else 0) + 2
            pygame.draw.line(s, TEXT, (xq, box.top + 12), (xq, box.bottom - 12), 2)
        n = len(self.items)
        if self.open_act is not None:
            done, tot = self.open_act.progress(self.store)
            prazo = (tt(" · prazo {0}", date_full(self.open_act.due))
                     if self.open_act.due else "")
            info = self.font_small.render(tt("{0} de {1} feitos{2}", done, tot, prazo), True,
                                          (255, 130, 110) if self.open_act.overdue and done < tot
                                          else MUTED)
        elif self.studying:
            info = self.font_small.render(
                (tt("{0} atividade · F7 importar", n) if n == 1 else tt("{0} atividades · F7 "
                                                                    "importar", n)), True, MUTED)
        else:
            info = self.font_small.render(
                (tt("{0} música", n) if n == 1 else tt("{0} músicas", n))
                + tt(" · ordem: {0} (TAB)", tt("artista") if self.sort_by == 'artista' else tt("título")), True, MUTED)
        s.blit(info, (box.right - info.get_width() - 22, box.centery - info.get_height() / 2))

        # lista
        # painel de detalhes só quando há o que mostrar (Estudar vazio: lista na largura toda)
        self.list_rect.width = (W - 80) * (0.56 if self.studying and self.items else 1)
        self._draw_list(s)
        if self.studying and self.items:
            self._draw_details(s)

        # rodapé
        guitar = self.instrument_id in ("guitarra", "baixo")      # corda pinçada
        from .activities import Activity
        if self.confirm_remove and isinstance(self.selected, Activity):
            hint = (tt("Remover “{0}” e o progresso nela? DEL ou S confirma · qualquer "
                        "outra tecla cancela", self.selected.title))
        elif self.open_act is not None:
            hint = (tt("↑↓ escolher  ·  ENTER tocar / abrir  ·  ESPAÇO marcar visto  ·  E "
                       "gerar entrega  ·  ESC voltar"))
        elif self.studying:
            hint = (tt("↑↓ escolher  ·  ENTER abrir  ·  Ctrl+E gerar entrega  ·  ←→ "
                       "instrumento  ·  ")
                    + (tt("F2 afinador  ·  ") if guitar else "")
                    + tt("F7 importar atividade  ·  F1 músicas  ·  F6 aluno  ·  ESC ")
                    + (tt("limpar busca") if self.query else tt("sair")))
        else:
            hint = (tt("digite para buscar  ·  ↑↓ escolher  ·  ENTER ")
                    + (tt("cantar") if self.instrument_id == "voz" else tt("tocar"))
                    + tt("  ·  ←→ instrumento  ·  ")
                    + (tt("F2 afinador  ·  ") if guitar else "")
                    + tt("F8 entrada  ·  TAB ordenar  ·  F1 estudar  ·  F5 atualizar  ·  "
                         "Ctrl+L letra  ·  ESC ")
                    + (tt("limpar busca") if self.query else tt("sair")))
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
            t2 = self.font_small.render(tt("Na primeira vez, faixas e gravações são "
                                           "analisadas (pode levar alguns segundos)."), True, MUTED)
            s.blit(t2, (W / 2 - t2.get_width() / 2, H / 2 + 8))
        if self.panel is not None and not loading:
            self.panel.draw(s, (self.font, self.font_small, self.font_row, self.font_mid))
        if self.picker is not None and not loading:
            self._draw_picker(s)

    def _draw_picker(self, s):
        """Janela "Importar atividade": os zips de atividade achados no computador."""
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((10, 12, 18, 210))
        s.blit(veil, (0, 0))
        box = pygame.Rect(0, 0, 820, 480)
        box.center = (W / 2, H / 2)
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=16)
        pygame.draw.rect(s, JAM, box, 2, border_radius=16)
        t = self.font_mid.render(tt("Importar atividade do professor"), True, TEXT)
        s.blit(t, (box.left + 30, box.top + 20))
        sub = self.font_small.render(tt("Para {0} · também dá para arrastar o .zip para a "
                                         "janela", self.store.current.name if self.store and self.store.current else '?'),
                                     True, MUTED)
        s.blit(sub, (box.left + 30, box.top + 56))
        self._picker_rects = []
        y = box.top + 90
        if not any(not i["path"].startswith("openjam:") for i in self.picker):
            u = self.font_small.render(tt("Nenhuma atividade do professor em Downloads, Área "
                                          "de Trabalho ou Documentos — arraste o .zip ou use "
                                          "Ctrl+O."),
                                       True, MUTED)
            s.blit(u, (box.left + 30, y - 6))
            y += 18
        n_show = 6
        first = max(0, min(self.picker_sel - n_show // 2, len(self.picker) - n_show))
        for i, info in list(enumerate(self.picker))[first:first + n_show]:
            r = pygame.Rect(box.left + 24, y, box.width - 48, 46)
            sel = i == self.picker_sel
            pygame.draw.rect(s, (40, 46, 68) if sel else (22, 25, 35), r, border_radius=10)
            if sel:
                pygame.draw.rect(s, ACCENT, r, 2, border_radius=10)
            a = self.font_row.render(info["titulo"], True, TEXT)
            s.blit(a, (r.left + 14, r.top + 4))
            if info["path"].startswith("openjam:"):
                who = (tt("pacote de exercícios do OpenJam · ") + info["descricao"]
                       + (tt("  (já importado)") if info.get("imported") else ""))
            else:
                who = (tt("Prof. {0} · ", info['professor']) if info.get("professor") else "") \
                    + _short(info["path"])
            b = self.font_small.render(who, True, MUTED)
            s.blit(b, (r.left + 14, r.top + 26), pygame.Rect(0, 0, r.width - 28, 20))
            self._picker_rects.append((r, i))
            y += 52
        h = self.font_small.render(tt("↑↓ escolher · ENTER importar · Ctrl+O procurar "
                                      "arquivo · ESC fechar"), True, MUTED)
        s.blit(h, (box.centerx - h.get_width() / 2, box.bottom - 32))

    def _draw_options(self, s):
        """Entrada, nível e latência: botões discretos à direita da fila de instrumentos."""
        from .input_screen import short_label
        from .scoring import LEVELS
        self._opt_rects = {}
        lat = self.latency_ms()
        items = [("nivel", tt("Exigência: {0}", tt(LEVELS[self.level].name)), "F4")]
        midi = self.instrument_id in ("teclado", "bateria")
        if self.instrument_ready and not midi:
            items.append(("latencia", (tt("Latência: {0} ms", lat) if lat is not None
                                       else tt("Latência: calibrar")), "F3"))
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
        # entrada de áudio: na linha do título, à esquerda das abas Tocar / Estudar (e do "F1")
        if midi:
            from . import settings
            port = settings.get("midi_porta") or tt("a 1ª porta MIDI")
            lab = self.font_small.render(tt("Entrada MIDI: {0}", port)[:46], True, TEXT)
        else:
            lab = self.font_small.render(tt("Entrada: {0}", short_label()), True, TEXT)
        kk = self.font_small.render("F8", True, MUTED)
        wdt = lab.get_width() + kk.get_width() + 34
        tabs = [r for r, _ in getattr(self, "_mode_rects", [])]
        right = (min(r.left for r in tabs) - 40) if tabs else W - 300
        pr = getattr(self, "_profile_rect", None)
        if pr is not None and right - wdt < pr.right + 12:        # cartão do aluno largo
            lab = self.font_small.render(tt("Entrada"), True, TEXT)
            wdt = lab.get_width() + kk.get_width() + 34
        r = pygame.Rect(right - wdt, 32, wdt, 30)
        pygame.draw.rect(s, (30, 33, 46), r, border_radius=15)
        pygame.draw.rect(s, (58, 63, 84), r, 1, border_radius=15)
        s.blit(lab, (r.left + 14, r.centery - lab.get_height() / 2))
        s.blit(kk, (r.right - kk.get_width() - 12, r.centery - kk.get_height() / 2))
        self._opt_rects["entrada"] = r

    def _draw_list(self, s):
        r = self.list_rect
        self._row_rects = []
        if not self.instrument_ready and not (self.studying and self.items):
            name = INSTRUMENTS[self.instrument][1]
            self._center_msg(s, tt("{0}: ainda não disponível", name),
                             tt("Este instrumento ainda não está pronto."))
            return
        if not self.items:
            if self.studying and self.query:
                self._center_msg(s, tt("Nenhuma atividade com “{0}”", self.query), tt("ESC "
                                                                                    "limpa a "
                                                                                    "busca"))
            elif self.studying:
                name = INSTRUMENTS[self.instrument][1].lower()
                self._center_msg(s, tt("Nenhuma atividade de {0} ainda", name),
                                 tt("F7 importa a atividade que o professor mandou (ou "
                                    "arraste o .zip para a janela)\nou um dos pacotes de "
                                    "exercícios do OpenJam: iniciante, intermediário e "
                                    "avançado."))
            elif self.query:
                self._center_msg(s, tt("Nada encontrado para “{0}”", self.query),
                                 tt("A busca procura no título, no artista e no nome do "
                                    "arquivo. ESC limpa a busca."))
            else:
                where = "  ·  ".join(self.dirs) or tt("~/Músicas/OpenJam")
                self._center_msg(s, tt("Nenhuma música na biblioteca"),
                                 tt("Coloque músicas em: {0}  (ou use --biblioteca PASTA)", where))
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
            tx = rr.left + 18
            st = self._row_status(e)
            if st is not None and "done" in st:            # item do roteiro: ✔ ou ○
                c = (rr.left + 24, rr.centery)
                if st["done"]:
                    pygame.draw.circle(s, (80, 210, 120), c, 11)
                    pygame.draw.lines(s, BG, False, [(c[0] - 5, c[1]), (c[0] - 1, c[1] + 4),
                                                     (c[0] + 6, c[1] - 5)], 3)
                else:
                    pygame.draw.circle(s, (90, 96, 120), c, 11, 2)
                tx = rr.left + 46
            full = title = tt(e.title) if e.kind == "demo" else e.title
            maxw = rr.width * 0.55
            while self.font_row.size(title)[0] > maxw and len(title) > 4:
                title = title[:-2]
            if title != full:
                title = title.rstrip() + "…"
            t = self.font_row.render(title, True, TEXT)
            s.blit(t, (tx, rr.top + 6))
            sub = e.artist or tt("artista desconhecido")
            subcol = MUTED if e.artist else dim(MUTED, 0.6)
            if getattr(e, "overdue", False):
                subcol = (255, 130, 110)
            a = self.font_small.render(sub, True, subcol)
            s.blit(a, (tx, rr.top + 28), pygame.Rect(0, 0, rr.width * 0.6, 20))
            # etiqueta do formato (ou do nível do exercício) + nº de vozes
            kc = getattr(e, "tag_color", None) or KIND_COLORS.get(e.kind, MUTED)
            tag = self.font_small.render(e.kind_label, True, kc)
            tr = pygame.Rect(0, 0, tag.get_width() + 20, 24)
            tr.midright = (rr.right - 16, rr.centery)
            pygame.draw.rect(s, kc, tr, 1, border_radius=12)
            s.blit(tag, (tr.left + 10, tr.centery - tag.get_height() / 2))
            info = "  ·  ".join(x for x in (getattr(e, "extra", ""),
                                            tt("{0} vozes", e.voices) if e.voices > 1 else "") if x)
            if st is not None and st.get("progress"):
                done, tot = st["progress"]
                info = tt("{0}/{1} feitos", done, tot) + (f"  ·  {info}" if info else "")
            right = tr.left
            if info:
                v = self.font_small.render(info, True, MUTED)
                right = tr.left - v.get_width() - 14
                s.blit(v, (right, rr.centery - v.get_height() / 2))
            if st is not None and st.get("best") is not None:      # ★ recorde
                b = self.font.render(f"★ {round(st['best'].nota)}", True, JAM)
                right = right - b.get_width() - 16
                s.blit(b, (right, rr.centery - b.get_height() / 2))
            if sel and e.path and isinstance(e, SongEntry):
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

    def _row_status(self, e) -> Optional[dict]:
        """O que mostrar na linha: ✔ (item do roteiro), progresso (atividade), ★ recorde."""
        if self.store is None or self.store.current is None:
            return None
        from .activities import Activity, Item
        from .exercises import Exercise
        if isinstance(e, Item):
            ck = ("item", e.activity.id, e.key)
        elif isinstance(e, Activity):
            ck = ("act", e.id)
        else:
            ck = ("best", id(e), self.instrument_id, self.level)
        if ck in self._best_cache:
            return self._best_cache[ck]
        if isinstance(e, Item):
            st = e.status(self.store)
        elif isinstance(e, Activity):
            st = {"progress": e.progress(self.store)}
        else:
            if isinstance(e, Exercise):
                base = "ex:" + e.id
            elif e.path:
                key = (e.path, os.path.getmtime(e.path) if os.path.exists(e.path) else 0)
                if key not in self._key_cache:
                    self._key_cache[key] = self.store.content_key(e.path)
                base = self._key_cache[key]
            else:
                base = f"demo:{self.instrument_id}"
            inst = e.instrument if isinstance(e, Exercise) else self.instrument_id
            st = {"best": self.store.best(base, inst, None, self.level, "",
                                          self.store.current.id)}
        self._best_cache[ck] = st
        return st

    def _draw_modes(self, s):
        """Abas Tocar / Estudar, à direita do título."""
        self._profile_rect = None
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

    def _draw_student(self, s, x: int):
        """Cartão do aluno no cabeçalho: avatar grande com o anel da meta semanal, nome,
        sequência de dias e minutos da semana. Clique (ou F6) troca de aluno."""
        from .avatar import draw_flame
        from .profile_screen import GOAL_COLOR, draw_profile_avatar
        p = self.store.current
        size = 72
        name = p.name if self.font_student.size(p.name)[0] <= 300 else p.name[:16] + "…"
        lab = self.font_student.render(name, True, TEXT)
        st = self.store.streak(p.id)
        week = int(self.store.week_seconds(p.id) // 60)
        goal = p.weekly_goal
        if goal:
            wk_txt = (tt("meta da semana batida!") if week >= goal
                      else tt("{0} de {1} min nesta semana", week, goal))
            wk_col = GOAL_COLOR if week >= goal else MUTED
        else:
            wk_txt, wk_col = tt("{0} min nesta semana", week), MUTED
        wk = self.font_small.render(wk_txt, True, wk_col)
        stx = self.font_small.render(tt("{0} dia", st.days) if st.days == 1 else tt("{0} dias", st.days), True,
                                     (255, 170, 70) if st.today else MUTED)
        hint = self.font_tiny.render(tt("F6 trocar de aluno"), True, dim(MUTED, 0.8))
        line2_w = 16 + stx.get_width() + 14 + wk.get_width()
        width = size + 34 + max(lab.get_width(), line2_w, hint.get_width()) + 22
        r = pygame.Rect(x - 6, 4, width, 84)
        pygame.draw.rect(s, (28, 31, 44), r, border_radius=42)
        pygame.draw.rect(s, dim(p.rgb, 0.7), r, 2, border_radius=42)
        draw_profile_avatar(s, self.store, p, (r.left + 6 + size // 2 + 4, r.centery), size,
                            self.font_mid)
        tx = r.left + size + 30
        s.blit(lab, (tx, r.top + 8))
        y2 = r.top + 40
        draw_flame(s, (tx + 6, y2 + 8), 15,
                   *(() if st.today else ((120, 120, 140), (170, 170, 185))))
        s.blit(stx, (tx + 16, y2))
        s.blit(wk, (tx + 16 + stx.get_width() + 14, y2))
        s.blit(hint, (tx, r.top + 62))
        self._profile_rect = r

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
        """Painel à direita na aba Estudar: exercício, atividade ou item do roteiro."""
        from .activities import Activity, Item
        e = self.selected
        lr = self.list_rect
        box = pygame.Rect(lr.right + 30, lr.top, W - 40 - lr.right - 30, lr.height - 6)
        pygame.draw.rect(s, (24, 27, 38), box, border_radius=12)
        if e is None:
            return
        if isinstance(e, Activity):
            self._draw_activity_details(s, e, box)
        elif isinstance(e, Item):
            st = self._row_status(e) or {}
            if e.exercise is not None:
                self._draw_exercise_details(s, e.exercise, box, self._item_status_lines(e, st))
            else:
                self._draw_item_details(s, e, box, st)
        else:
            self._draw_exercise_details(s, e, box)

    def _item_status_lines(self, it, st) -> list[tuple[str, tuple]]:
        from .exercises import LEVEL_NAMES
        from .store import fmt_minutes
        out = []
        if it.playable:
            b = st.get("best")
            if it.drill is not None:
                n = it.drill.count
                out.append((tt("Meta: {0}", it.drill.goal_text), TEXT))
                if b is None:
                    out.append((tt("Você ainda não completou este item"), MUTED))
                elif st.get("done"):
                    out.append((tt("✔ Concluído"), (90, 210, 120)))
                else:
                    out.append((tt("Seu melhor: {0} de {1}", round(b.nota * n / 100), n), (255, 190, 90)))
                if st.get("practice", 0) >= 60:
                    out.append((tt("{0} de prática", fmt_minutes(st['practice'])), MUTED))
                return out
            meta = tt("Meta: nota {0}", it.meta)
            if it.level:
                meta += tt(" · exigência {0}", LEVEL_NAMES[it.level])
            out.append((meta, TEXT))
            if b is None:
                out.append((tt("Você ainda não completou este item"), MUTED))
            elif st.get("done"):
                out.append((tt("✔ Concluído — seu melhor: {0}", round(b.nota)), (90, 210, 120)))
            else:
                out.append((tt("Seu melhor: {0} — faltam {1}", round(b.nota), it.meta - round(b.nota)),
                            (255, 190, 90)))
            if st.get("practice", 0) >= 60:
                out.append((tt("{0} de prática", fmt_minutes(st['practice'])), MUTED))
        return out

    def _draw_activity_details(self, s, a, box):
        x, y, wdt = box.left + 20, box.top + 16, box.width - 40
        tag = self.font_small.render(tt("Atividade do professor"), True, BG)
        tr = pygame.Rect(x, y, tag.get_width() + 20, 24)
        pygame.draw.rect(s, a.tag_color, tr, border_radius=12)
        s.blit(tag, (tr.left + 10, tr.centery - tag.get_height() / 2))
        y = tr.bottom + 12
        for line in self._wrap(a.title, self.font_row, wdt):
            t = self.font_row.render(line, True, TEXT)
            s.blit(t, (x, y)); y += t.get_height() + 2
        meta = []
        if a.teacher:
            meta.append(tt("Prof. {0}", a.teacher))
        if a.due:
            meta.append((tt("prazo encerrado ") if a.overdue else "prazo ")
                        + date_full(a.due))
        if meta:
            m = self.font_small.render(" · ".join(meta), True,
                                       (255, 130, 110) if a.overdue else MUTED)
            s.blit(m, (x, y + 2)); y += 24
        done, tot = a.progress(self.store)
        bar = pygame.Rect(x, y + 8, wdt, 10)
        pygame.draw.rect(s, (40, 44, 62), bar, border_radius=5)
        if tot:
            pygame.draw.rect(s, (90, 210, 120), (bar.left, bar.top, bar.width * done / tot, 10),
                             border_radius=5)
        p = self.font_small.render(tt("{0} de {1} itens feitos", done, tot), True, TEXT)
        s.blit(p, (x, bar.bottom + 6)); y = bar.bottom + 32
        if a.description:
            for line in self._wrap(a.description, self.font, wdt)[:6]:
                t = self.font.render(line, True, (200, 204, 220))
                s.blit(t, (x, y)); y += t.get_height() + 2
            y += 10
        head = self.font_small.render(tt("Roteiro"), True, MUTED)
        s.blit(head, (x, y)); y += head.get_height() + 4
        for it in a.items:
            if y > box.bottom - 50:
                break
            ok = (self._row_status(it) or {}).get("done")
            col = (90, 210, 120) if ok else it.tag_color
            pygame.draw.circle(s, col, (x + 5, y + 8), 4 if not ok else 5)
            line = f"{it.kind_label}: {it.title}"
            while self.font_small.size(line)[0] > wdt - 20 and len(line) > 8:
                line = line[:-2]
            t = self.font_small.render(line, True, TEXT if not ok else MUTED)
            s.blit(t, (x + 16, y)); y += 19
        foot = self.font_tiny.render(tt("ENTER abre o roteiro · DEL remove a atividade"), True, MUTED)
        s.blit(foot, (x, box.bottom - 26))

    def _draw_item_details(self, s, it, box, st):
        x, y, wdt = box.left + 20, box.top + 16, box.width - 40
        tag = self.font_small.render(it.kind_label, True, BG)
        tr = pygame.Rect(x, y, tag.get_width() + 20, 24)
        pygame.draw.rect(s, it.tag_color, tr, border_radius=12)
        s.blit(tag, (tr.left + 10, tr.centery - tag.get_height() / 2))
        y = tr.bottom + 12
        if it.kind == "texto":
            for line in self._wrap(str(it.spec.get("texto", "")), self.font_mid, wdt)[:12]:
                t = self.font_mid.render(line, True, TEXT)
                s.blit(t, (x, y)); y += t.get_height() + 4
            return
        for line in self._wrap(it.title, self.font_row, wdt):
            t = self.font_row.render(line, True, TEXT)
            s.blit(t, (x, y)); y += t.get_height() + 2
        y += 8
        body: list[tuple[str, tuple]] = []
        if it.external:
            what = tt("o vídeo no navegador") if it.kind == "video" else tt("o PDF no leitor do "
                                                                         "sistema")
            body.append((tt("ENTER abre {0}.", what), TEXT))
            body.append((tt("Depois de ver, ele fica marcado como visto (ESPAÇO desmarca)."), MUTED))
            if it.kind == "video":
                body.append((it.target, (120, 180, 255)))
            if st.get("seen"):
                when = _when(st["seen"])
                body.append((tt("✔ Visto em {0}", when), (90, 210, 120)))
        else:
            body.append((it.artist, MUTED))
            if it.drill is not None:
                body.append((tt("Um acorde atrás do outro: o próximo só aparece quando você acerta o "
                                "atual."), TEXT))
                body.append((tt("ENTER abre o treino."), MUTED))
            if it.spec.get("arquivo"):
                body.append((tt("Arquivo: {0}", it.spec['arquivo']), MUTED))
            if it.voice is not None:
                body.append((tt("Você toca a trilha/voz {0}", it.voice + 1), TEXT))
            if it.spec.get("bpm"):
                body.append((tt("Andamento: {0:g} bpm", float(it.spec['bpm'])), TEXT))
            elif abs(it.tempo_factor - 1) > 1e-6:
                body.append((tt("Andamento: {0}% do original", round(it.tempo_factor * 100)), TEXT))
            body.append(("", MUTED))
            body += self._item_status_lines(it, st)
        for text, col in body:
            for line in self._wrap(text, self.font, wdt) or [""]:
                t = self.font.render(line, True, col)
                s.blit(t, (x, y)); y += t.get_height() + 3
            y += 4

    def _draw_exercise_details(self, s, e, box, status: Optional[list] = None):
        """Painel do exercício escolhido: objetivo, desenho da escala (ou da melodia), dicas."""
        x, y, wdt = box.left + 20, box.top + 16, box.width - 40
        # nível + andamento + acompanhamento
        tag = self.font_small.render(e.level_name, True, BG)
        tr = pygame.Rect(x, y, tag.get_width() + 20, 24)
        pygame.draw.rect(s, e.tag_color, tr, border_radius=12)
        s.blit(tag, (tr.left + 10, tr.centery - tag.get_height() / 2))
        style = {"piano": "piano"}.get(e.style, e.style)
        meta = self.font_small.render(tt("{0:g} bpm  ·  acompanhamento: {1}", e.bpm, style), True, MUTED)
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
            head = self.font_small.render(tt("Notas"), True, MUTED)
            s.blit(head, (x, y)); y += head.get_height() + 4
            for line in self._wrap(e.pattern, self.font, wdt):
                t = self.font.render(line, True, JAM)
                s.blit(t, (x, y)); y += t.get_height() + 2
            y += 12
        if e.tips:
            head = self.font_small.render(tt("Dicas"), True, MUTED)
            s.blit(head, (x, y)); y += head.get_height() + 4
        limit = box.bottom - 36 - (24 * len(status) + 8 if status else 0)
        for tip in e.tips:
            lines = self._wrap(tip, self.font_small, wdt - 16)
            if y + len(lines) * 17 > limit:
                break
            pygame.draw.circle(s, e.tag_color, (x + 4, y + 8), 3)
            for line in lines:
                t = self.font_small.render(line, True, TEXT)
                s.blit(t, (x + 16, y)); y += 17
            y += 5
        if status:
            yy = box.bottom - 34 - 24 * len(status)
            pygame.draw.line(s, (52, 58, 78), (x, yy - 6), (x + wdt, yy - 6))
            for text, col in status:
                t = self.font.render(text, True, col)
                s.blit(t, (x, yy)); yy += 24
        foot = self.font_tiny.render(tt("no exercício: B acompanhamento · M metrônomo · G "
                                        "guia · [ ] transpor"), True, MUTED)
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
            leg = self.font_small.render(tt("tônica ({0})  ·  números = casas", NOTE_NAMES_PT[e.root_pc])
                                         + (tt("  ·  ○ corda solta") if lo == 0 else ""), True, MUTED)
            s.blit(leg, (r.left + 18, y))
            y += leg.get_height()
        return y

    def _center_msg(self, s, title, detail):
        r = self.list_rect
        t = self.font_mid.render(title, True, TEXT)
        s.blit(t, (r.centerx - t.get_width() / 2, r.top + 90))
        for k, line in enumerate(detail.split("\n")):
            d = self.font_small.render(line, True, MUTED)
            s.blit(d, (r.centerx - d.get_width() / 2, r.top + 128 + 20 * k))

    # ------------------------------------------------------------- loop
    def run(self, screen: pygame.Surface) -> Optional[SongEntry]:
        """Mostra o menu até o usuário escolher uma música (ou sair → None).
        Devolve a string "afinador" se pedirem o afinador (F2, na guitarra)."""
        self.init_fonts()
        self._screen = screen
        self.closed = False
        self._best_cache.clear()              # pode ter recorde novo desde a última vez
        pygame.display.set_caption("OpenJam" + (f" — {self.store.current.name}"
                                                if self.store and self.store.current else ""))
        pygame.key.start_text_input()
        pygame.key.set_repeat(350, 35)
        fps = pygame.time.Clock()
        try:
            while True:
                for ev in display.events():
                    act = self.handle_event(ev)
                    if act == "quit":
                        return None
                    if act == "play" and self.selected:
                        self.error = ""
                        return self.selected
                    if act in ("afinador", "calibrar", "trocar_aluno", "entrada"):
                        self.error = ""
                        return act          # type: ignore[return-value]
                if self.closed:             # fecharam a janela durante uma tarefa
                    return None
                self.draw(screen)
                pygame.display.flip()
                fps.tick(30)
        finally:
            pygame.key.stop_text_input()
            pygame.key.set_repeat()


def _ask_file() -> Optional[str]:
    """Janela "Abrir arquivo" do sistema (tkinter), se existir."""
    try:
        import tkinter
        from tkinter import filedialog
    except Exception:
        return None
    try:
        root = tkinter.Tk(); root.withdraw()
        path = filedialog.askopenfilename(title=tt("Atividade do professor"),
                                          filetypes=[(tt("Atividade do OpenJam"), "*.zip")])
        root.destroy()
        return path or None
    except Exception:
        return None


def _when(t: float) -> str:
    import datetime
    d = datetime.datetime.fromtimestamp(t)
    return f"{date_short(d)} {d:%H:%M}"


def _short(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path
