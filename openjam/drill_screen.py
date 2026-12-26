"""Telas do treino de acordes (as regras e o "ouvido" estão em drill.py).

  DrillForm    o que o professor escolhe: acordes, quantidade, tempo… (peça usada nas duas
               telas abaixo: no editor de atividades e nas ferramentas de aula)
  DrillSetup   Ferramentas de aula → Treino de acordes: escolher e começar na hora
  DrillScreen  o treino: um acorde atrás do outro; o próximo só vem quando o atual soa certo

  ESPAÇO  começar / tentar de novo        R  recomeçar        ESC  voltar
"""
from __future__ import annotations

import math
import time
from typing import Callable, Optional

import numpy as np
import pygame

from . import ui
from .app import BG, MUTED, TEXT, H, W
from .backing import _NAMES_EN, QUALITIES, parse_chord
from .chords import draw_diagram, is_open, label, shape_for
from .drill import (COUNT_RANGE, ORDERS, SECONDS_RANGE, ChordEar, Drill, DrillError, KeyEar, Run)
from .i18n import TRows, decimal_mark, tt

SETTINGS_KEY = "treino_acordes"
COUNT_IN = 3.0
FIRST = ["Em", "Am", "E"]
# linhas da tabela: (tipo do acorde, nome)
KINDS = TRows([("", "Maior"), ("m", "Menor"), ("7", "Sétima"), ("m7", "Menor com 7ª"),
               ("maj7", "Maior com 7M"), ("sus4", "Sus4"), ("5", "Power chord"), ("dim", "Diminuto")])
SETS = TRows([("primeiros", "Primeiros acordes"), ("abertos", "Abertos"), ("setimas", "Com sétima"),
              ("pestana", "Com pestana"), ("power", "Power chords")])
SET_CHORDS = {"primeiros": FIRST, "abertos": ["C", "D", "Dm", "E", "Em", "G", "A", "Am"],
              "setimas": ["A7", "B7", "C7", "D7", "E7", "G7"],
              "pestana": ["F", "Bm", "F#m", "B", "Bb", "Cm", "Gm"],
              "power": ["E5", "F5", "G5", "A5", "C5", "D5"]}


def seconds_text(v: float) -> str:
    return tt("{0} s", f"{v:.1f}".replace(".", decimal_mark()))


class DrillForm:
    """Tabela de acordes e os números do treino. Cliques: ("dr_…", valor)."""

    def __init__(self, drill: Optional[Drill] = None):
        d = drill or Drill(list(FIRST))
        self.chosen = [self._canon(c) for c in d.chords]
        self.count, self.seconds = int(d.count), int(d.seconds)
        self.order, self.diagram, self.instrument = d.order, d.diagram, d.instrument
        self.hover: Optional[str] = None

    @staticmethod
    def _canon(name: str) -> str:
        pc, q = parse_chord(name)
        return _NAMES_EN[pc] + q

    @property
    def ready(self) -> bool:
        return len(self.chosen) >= 2

    def drill(self) -> Drill:
        return Drill(list(self.chosen), self.count, self.seconds, self.order, self.diagram,
                     self.instrument)

    def choose(self, what: str, v) -> bool:
        """True se o clique era do formulário."""
        if what == "dr_acorde":
            self.chosen.remove(v) if v in self.chosen else self.chosen.append(v)
        elif what == "dr_grupo":
            names = SET_CHORDS.get(v, [])
            # clicar de novo num grupo já marcado tira o grupo
            if names and all(n in self.chosen for n in names):
                self.chosen = [c for c in self.chosen if c not in names]
            else:
                self.chosen += [n for n in names if n not in self.chosen]
        elif what == "dr_limpar":
            self.chosen = []
        elif what == "dr_qtd":
            self.count = self._step(self.count, v, COUNT_RANGE)
        elif what == "dr_seg":
            self.seconds = self._step(self.seconds, v, SECONDS_RANGE)
        elif what == "dr_ordem":
            self.order = v
        elif what == "dr_desenho":
            self.diagram = v
        elif what == "dr_inst":
            self.instrument = v
        else:
            return False
        return True

    @staticmethod
    def _step(value: int, d: int, limits: tuple[int, int]) -> int:
        lo, hi = limits
        return max(lo, min(hi, value + d))

    # ------------------------------------------------------------ desenho
    def draw(self, s, hits: ui.Hits, x: float, y: float, w: float) -> float:
        """Desenha a partir de (x, y); usa uns 500 px de altura."""
        ui.text(s, tt("Quais acordes podem aparecer"), (x, y + 6), 14, MUTED)
        bx = x + ui.font(14).size(tt("Quais acordes podem aparecer"))[0] + 18
        for sid, name in SETS:
            bw = ui.font(13, True).size(name)[0] + 24
            on = all(n in self.chosen for n in SET_CHORDS[sid])
            ui.button(s, hits, (bx, y, bw, 28), name, ("dr_grupo", sid), on=on, size=13)
            bx += bw + 6
        ui.button(s, hits, (bx + 6, y, ui.font(13, True).size(tt("Limpar"))[0] + 24, 28), tt("Limpar"),
                  ("dr_limpar", None), size=13)
        y += 42
        lab_w, rh = 126, 33
        cw = (w - lab_w) / 12
        self.hover = None
        mouse = pygame.mouse.get_pos()
        for r, (q, kind) in enumerate(KINDS):
            yy = y + r * rh
            ui.text(s, kind, (x, yy + 6), 13, MUTED, width=lab_w - 8)
            for c, root in enumerate(_NAMES_EN):
                name = root + q
                cell = pygame.Rect(x + lab_w + c * cw, yy, cw - 5, rh - 5)
                on = name in self.chosen
                over = cell.collidepoint(mouse)
                if over:
                    self.hover = name
                pygame.draw.rect(s, ui.JAM if on else ui.PANEL_HI if over else (32, 36, 50), cell,
                                 border_radius=8)
                if not on and self.instrument == "guitarra" and is_open(name):
                    pygame.draw.rect(s, (112, 124, 164), cell, 1, border_radius=8)
                ui.text(s, label(name), (cell.centerx, cell.centery - 10), 15,
                        (24, 22, 10) if on else TEXT, bold=on, align="center")
                hits.add(cell, ("dr_acorde", name))
        y += len(KINDS) * rh + 10
        # números
        col = 292
        for k, (title, val, what, steps) in enumerate((
                (tt("Quantos ele precisa acertar"), str(self.count), "dr_qtd", (-5, -1, 1, 5)),
                (tt("Em quantos segundos"), str(self.seconds), "dr_seg", (-10, -5, 5, 10)))):
            bx = x + k * (col + 18)
            box = pygame.Rect(bx, y, col, 128)
            pygame.draw.rect(s, ui.PANEL, box, border_radius=14)
            ui.text(s, title, (box.centerx, y + 10), 14, MUTED, align="center", width=col - 20)
            ui.text(s, val, (box.centerx, y + 28), 40, bold=True, align="center")
            for i, d in enumerate(steps):
                ui.button(s, hits, (bx + 14 + i * 67, y + 84, 62, 32), f"{d:+d}".replace("-", "−"),
                          (what, d), size=14)
        bx = x + 2 * (col + 18)
        room = x + w
        yy = y
        for title, opts, cur, what in (
                (tt("Ordem"), [(ORDERS[0], tt("Aleatória")), (ORDERS[1], tt("Na ordem escolhida"))],
                 self.order, "dr_ordem"),
                (tt("Na tela do aluno"), [(True, tt("Nome e desenho")), (False, tt("Só o nome"))],
                 self.diagram, "dr_desenho"),
                (tt("Instrumento"), [("guitarra", tt("Guitarra")), ("teclado", tt("Teclado"))],
                 self.instrument, "dr_inst")):
            ui.text(s, title, (bx, yy + 7), 14, MUTED, width=128)
            ui.chips(s, hits, bx + 134, yy, opts, cur, what, size=13, h=30, max_x=room)
            yy += 43
        y += 142
        if self.ready:
            per = self.seconds / self.count
            txt = tt("{0} acordes escolhidos  ·  {1} por acorde, em média", len(self.chosen), seconds_text(per))
            ui.text(s, txt, (x, y), 15, bold=True, width=w)
        else:
            ui.text(s, tt("Escolha pelo menos 2 acordes."), (x, y), 15, ui.AMBER, bold=True)
        ui.text(s, "  ".join(label(c) for c in self.chosen), (x, y + 24), 15, ui.JAM, width=w)
        return y + 46


class DrillSetup(ui.Screen):
    """O professor escolhe e o aluno faz ali mesmo. Devolve ("comecar", Drill)."""

    def __init__(self):
        super().__init__()
        from . import settings
        self.caption = tt("OpenJam — treino de acordes")
        try:
            last = Drill.from_spec(settings.get(SETTINGS_KEY) or {})
        except (DrillError, TypeError, AttributeError):
            last = None
        self.form = DrillForm(last)

    def start(self):
        from . import settings
        if not self.form.ready:
            self.notify(tt("Escolha pelo menos 2 acordes."), 4, ui.AMBER)
            return None
        d = self.form.drill()
        settings.put(SETTINGS_KEY, d.to_spec())
        return ("comecar", d)

    def handle_event(self, ev):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_KP_ENTER):
                return self.start()
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what == "voltar":
                return what
            if what == "comecar":
                return self.start()
            if isinstance(what, tuple):
                self.form.choose(*what)
        return None

    def draw(self, s):
        s.fill(BG)
        ui.header(s, tt("Treino de acordes"),
                  tt("Um acorde atrás do outro: o próximo só aparece quando o aluno acerta o atual."))
        self.back_button(s)
        self.form.draw(s, self.hits, 40, 108, W - 80)
        lab = tt("Começar")
        w = ui.button_width(lab, tt("ESPAÇO"), 17)
        ui.button(s, self.hits, (W - 40 - w, H - 68, w, 48), lab, "comecar", tt("ESPAÇO"), primary=True,
                  enabled=self.form.ready, size=17)
        ui.text(s, tt("Contorno claro: acorde com corda solta."), (40, H - 36), 12, MUTED)
        self.draw_message(s, H - 80)


# ------------------------------------------------------------------- treino
class DrillScreen(ui.Screen):
    """`source`: áudio (`latest(n, t)`) na guitarra; MIDI (`poll()`) no teclado.

    Tem a mesma "cara" do App para session.attach: `on_finish`, `result()`, `voice_idx` e
    `practice_seconds`."""

    voice_idx = 0

    def __init__(self, drill: Drill, source, sr: int = 44100, title: str = "", engine=None,
                 clock: Callable[[], float] = time.perf_counter, rng=None):
        super().__init__()
        self.caption = tt("OpenJam — treino de acordes")
        self.drill, self.source, self.sr = drill, source, sr
        self.title = title or tt("Treino de acordes")
        self.engine, self.clock, self.rng = engine, clock, rng
        self.keys = drill.instrument == "teclado"
        self.ear = KeyEar() if self.keys else ChordEar(drill.chords, sr)
        self.state = "pronto"                 # pronto → contagem → tocando → fim
        self.t0 = 0.0
        self.run: Optional[Run] = None
        self.flash = -10.0
        self.on_finish = None
        self.celebration = None
        self.outcome = None
        self.practice_seconds = 0.0
        self._last = None
        source.start()

    # -------------------------------------------------------------- treino
    def begin(self):
        self.state, self.t0 = "contagem", self.clock()
        self.run = self.celebration = self.outcome = None
        self.ear.expect(None, -math.inf)

    def _listen(self, now: float) -> Optional[float]:
        if self.keys:
            src = self.source
            evs = src.poll_song(now) if getattr(src, "song_clock", False) else src.poll()
            return self.ear.feed(evs)
        return self.ear.feed(self.source.latest(self.ear.frame, now), now)

    def tick(self):
        now = self.clock()
        got = self._listen(now)
        if self.state == "contagem" and now - self.t0 >= COUNT_IN:
            self.state = "tocando"
            self.run = Run(self.drill, now, self.rng)
            self.ear.expect(self.run.current, now)
            self._last = now
            return
        if self.state != "tocando":
            return
        self.practice_seconds += min(0.25, now - self._last)
        self._last = now
        if got is not None:
            self.run.hit(got, now)
            self.flash = now
            self.ear.expect(None if self.run.done else self.run.current, now)
        self.run.check_time(now, getattr(self.ear, "onset", None))
        if self.run.done:
            self._finish()

    def result(self) -> tuple[float, float]:
        g = self.run.grade if self.run else 0.0
        return g, g

    def _finish(self):
        self.state = "fim"
        self.ear.expect(None, -math.inf)
        if self.on_finish is None:
            return
        try:
            self.outcome = self.on_finish(self)
        except Exception as e:                # banco ocupado: não derruba o treino
            print("Warning: could not save the result:", e)
            return
        if self.outcome is None:
            return
        from .celebrate import Celebration, fanfare
        self.celebration = Celebration(self.outcome, time.perf_counter())
        if self.celebration.cheers and self.engine is not None:
            self.engine.play_sfx(fanfare(self.engine.sr, self.celebration.big))

    def close(self):
        self.source.stop()
        m = getattr(self.source, "mic", None)     # um canal: quem fecha o aparelho é a MicInput
        if m is not None:
            m.stop()
        if self.engine is not None:
            self.engine.close()

    def handle_event(self, ev):
        if ev.type in (pygame.KEYDOWN, pygame.KEYUP):
            if getattr(self.source, "computer", False) and self.source.handle(ev):
                return None                       # a tecla era do instrumento
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.key in (pygame.K_SPACE, pygame.K_RETURN) and self.state in ("pronto", "fim"):
                self.begin()
            elif ev.key == pygame.K_r and self.state != "pronto":
                self.begin()
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what == "comecar":
                self.begin()
            elif what == "voltar":
                return what
        return None

    # ------------------------------------------------------------- desenho
    def draw(self, s):
        s.fill(BG)
        ui.header(s, self.title, tt("Acerte {0} acordes em até {1} segundos.", self.drill.count,
                                    int(self.drill.seconds)))
        self.back_button(s)
        {"pronto": self._draw_ready, "contagem": self._draw_count, "tocando": self._draw_play,
         "fim": self._draw_end}[self.state](s)
        self.draw_message(s)

    def _draw_level(self, s, y: float):
        """Medidor da entrada: mostra que o instrumento está chegando."""
        lev = float(getattr(self.source, "level", 0.0))
        frac = max(0.0, min(1.0, (20 * math.log10(max(lev, 1e-6)) + 60) / 60))
        bar = pygame.Rect(W // 2 - 160, y, 320, 8)
        pygame.draw.rect(s, ui.LINE, bar, border_radius=4)
        pygame.draw.rect(s, ui.GREEN if frac < 0.9 else ui.RED, (bar.left, bar.top, bar.width * frac, 8),
                         border_radius=4)
        ui.text(s, tt("nível"), (bar.left - 14, y - 6), 13, MUTED, align="right")

    def _draw_shape(self, s, name: str, box: pygame.Rect, numbers: bool = True):
        if self.keys:
            draw_keys(s, box, name)
        else:
            draw_diagram(s, box, shape_for(name), font=ui.font(max(12, box.width // 11)),
                         numbers=numbers)

    def _draw_ready(self, s):
        ui.text(s, tt("Os acordes deste treino"), (W / 2, 124), 18, MUTED, align="center")
        names = self.drill.chords
        cols = min(6, len(names)) if len(names) <= 12 else 8
        rows = (len(names) + cols - 1) // cols
        show = self.drill.diagram and rows <= 2
        cw = 176 if show else 130
        ch = 190 if show and rows == 2 else 230 if show else 62
        top = 158 + (max(0, 400 - rows * ch) / 2 if show else 40)
        for i, n in enumerate(names):
            r = i // cols
            in_row = min(cols, len(names) - r * cols)
            cx = W / 2 + (i % cols - (in_row - 1) / 2) * cw
            y = top + r * ch
            ui.text(s, label(n), (cx, y), 30, ui.JAM, bold=True, align="center")
            if show:
                if self.keys:
                    draw_keys(s, pygame.Rect(cx - 62, y + 48, 124, 62), n)
                else:
                    self._draw_shape(s, n, pygame.Rect(cx - 50, y + 44, 100, ch - 66), numbers=False)
        self._draw_level(s, H - 128)
        lab = tt("Começar")
        w = ui.button_width(lab, tt("ESPAÇO"), 20) + 30
        ui.button(s, self.hits, (W / 2 - w / 2, H - 96, w, 54), lab, "comecar", tt("ESPAÇO"), primary=True,
                  size=20)

    def _draw_count(self, s):
        left = max(1, math.ceil(COUNT_IN - (self.clock() - self.t0)))
        ui.text(s, tt("Prepare-se"), (W / 2, 190), 26, MUTED, align="center")
        ui.text(s, str(left), (W / 2, 240), 190, ui.JAM, bold=True, align="center")

    def _draw_play(self, s):
        now, run = self.clock(), self.run
        left = run.left(now)
        # tempo
        bar = pygame.Rect(40, 112, W - 80, 16)
        frac = left / self.drill.seconds
        col = ui.GREEN if frac > 0.4 else ui.AMBER if frac > 0.15 else ui.RED
        pygame.draw.rect(s, ui.LINE, bar, border_radius=8)
        pygame.draw.rect(s, col, (bar.left, bar.top, bar.width * frac, 16), border_radius=8)
        ui.text(s, str(math.ceil(left)), (W - 40, 138), 44, col, bold=True, align="right")
        r = ui.text(s, str(len(run.hits)), (40, 138), 44, bold=True)
        ui.text(s, tt("de {0}", self.drill.count), (r.right + 10, 158), 20, MUTED)
        # acorde de agora
        box = pygame.Rect(W / 2 - 330, 200, 660, 330)
        glow = max(0.0, 1 - (now - self.flash) / 0.35)
        base = ui.PANEL_HI
        pygame.draw.rect(s, tuple(int(a + (b - a) * 0.55 * glow) for a, b in zip(base, ui.GREEN)), box,
                         border_radius=24)
        pygame.draw.rect(s, ui.GREEN if glow > 0 else ui.JAM, box, 3, border_radius=24)
        name = label(run.current)
        if self.drill.diagram:
            size = 130 if len(name) <= 3 else 92
            ui.text(s, name, (box.left + 190, box.centery - size * 0.62), size, bold=True, align="center")
            self._draw_shape(s, run.current, pygame.Rect(box.left + 385, box.centery - 62, 240, 124)
                             if self.keys else pygame.Rect(box.left + 420, box.top + 38, 170, 262))
        else:
            size = 190 if len(name) <= 3 else 130
            ui.text(s, name, (box.centerx, box.centery - size * 0.62), size, bold=True, align="center")
        # o próximo
        ui.text(s, tt("a seguir"), (box.right + 145, 296), 16, MUTED, align="center")
        ui.text(s, label(run.next), (box.right + 145, 322), 54, MUTED, bold=True, align="center", width=230)
        if self.ear.missed >= 2:
            ui.text(s, tt("Ainda não ouvi este acorde. Toque todas as notas dele."), (W / 2, 546), 17, ui.AMBER,
                    align="center")
        # um traço por acorde
        n = self.drill.count
        gap = 4 if n <= 60 else 1
        pw = (W - 80 - gap * (n - 1)) / n
        for i in range(n):
            pygame.draw.rect(s, ui.GREEN if i < len(run.hits) else ui.LINE,
                             (40 + i * (pw + gap), H - 96, max(1, pw), 12), border_radius=4)
        self._draw_level(s, H - 56)
        ui.text(s, tt("R recomeçar"), (W - 40, H - 62), 13, MUTED, align="right")

    def _draw_end(self, s):
        run, now = self.run, time.perf_counter()
        c = self.celebration
        if c is not None:
            c.draw_confetti(s, now)
        ui.text(s, tt("Conseguiu!") if run.won else tt("O tempo acabou"), (W / 2, 128), 50,
                ui.GREEN if run.won else ui.AMBER, bold=True, align="center")
        ui.text(s, tt("{0} de {1} acordes", len(run.hits), self.drill.count), (W / 2, 200), 32, bold=True,
                align="center")
        sub = (tt("em {0}", seconds_text(run.used(self.clock()))) if run.won else
               tt("Faltaram {0}. Tente de novo!", self.drill.count - len(run.hits)))
        ui.text(s, sub, (W / 2, 246), 20, MUTED, align="center")
        y = 290
        slow = run.slowest()
        if slow:
            ui.text(s, tt("Tempo médio de cada acorde"), (W / 2, y), 16, MUTED, align="center")
            y += 30
            rows = slow[:8]
            worst = max(rows[0][1], 0.1)
            cw = min(130, (W - 120) / len(rows))
            for i, (name, sec) in enumerate(rows):
                cx = W / 2 + (i - (len(rows) - 1) / 2) * cw
                h = max(4, 80 * sec / worst)
                col = ui.AMBER if i == 0 and len(rows) > 1 else (110, 160, 230)
                pygame.draw.rect(s, col, (cx - 24, y + 84 - h, 48, h), border_radius=6)
                ui.text(s, label(name), (cx, y + 90), 20, bold=True, align="center")
                ui.text(s, seconds_text(sec), (cx, y + 118), 14, MUTED, align="center")
            y += 146
            if len(rows) > 1 and rows[0][1] > 1.25 * float(np.median([v for _n, v in slow])):
                ui.text(s, tt("Vale treinar mais: {0}", label(rows[0][0])), (W / 2, y), 17, ui.AMBER, align="center")
                y += 30
        if self.outcome is not None:
            o = self.outcome
            best = max(run.grade, o.prev_personal.nota if o.prev_personal else 0.0)
            hits = round(best * self.drill.count / 100)
            txt = (tt("Novo recorde: {0} de {1}!", hits, self.drill.count) if o.personal else
                   tt("Seu recorde: {0} de {1}", hits, self.drill.count))
            ui.text(s, txt, (W / 2, y), 19, (250, 200, 60) if o.personal else TEXT, bold=True, align="center")
            y += 28
            for t, col, _big in c.other_lines()[:2]:
                ui.text(s, t, (W / 2, y), 15, col, align="center")
                y += 22
        lab = tt("Tentar de novo")
        w = ui.button_width(lab, tt("ESPAÇO"), 18) + 20
        ui.button(s, self.hits, (W / 2 - w / 2, H - 76, w, 50), lab, "comecar", tt("ESPAÇO"), primary=True,
                  size=18)


def draw_keys(s, box: pygame.Rect, name: str) -> None:
    """Duas oitavas de teclado com as notas do acorde acesas (posição fundamental)."""
    pc, q = parse_chord(name)
    on = {pc + i for i in QUALITIES[q]}
    whites = [n for n in range(24) if n % 12 in (0, 2, 4, 5, 7, 9, 11)]
    kw = box.width / len(whites)
    for i, n in enumerate(whites):
        r = pygame.Rect(box.left + i * kw, box.top, kw - 1, box.height)
        pygame.draw.rect(s, ui.JAM if n in on else (235, 238, 245), r, border_bottom_left_radius=4,
                         border_bottom_right_radius=4)
    for i, n in enumerate(whites[:-1]):
        if n % 12 in (4, 11):
            continue
        r = pygame.Rect(box.left + (i + 1) * kw - kw * 0.32, box.top, kw * 0.62, box.height * 0.6)
        pygame.draw.rect(s, (222, 160, 0) if n + 1 in on else (18, 20, 28), r, border_bottom_left_radius=3,
                         border_bottom_right_radius=3)
