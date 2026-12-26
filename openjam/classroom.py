"""Ferramentas de aula do Modo Professor: metrônomo e bases (backing tracks) avulsos.

Os dois tocam em repetição sem emenda (`AudioEngine.loop`), um de cada vez.

  ESPAÇO   liga/para o que está aberto        TAB   metrônomo ↔ bases
  ← →      andamento −1/+1 (SHIFT: 10)        T     marca o andamento batendo a tecla
  A        afinador                           C     treino de acordes (drill_screen.py)
  ESC      volta
"""
from __future__ import annotations

import time
from typing import Optional

import numpy as np
import pygame

from . import backing as B
from . import ui
from .app import BG, MUTED, TEXT, H, W
from .engine import AudioEngine, Track
from .i18n import TRows, tt

BPM_MIN, BPM_MAX = 30, 240
METERS = [2, 3, 4, 5, 6, 7]
SUBDIV = TRows([(1, "Semínimas"), (2, "Colcheias"), (3, "Tercinas"), (4, "Semicolcheias")])
# (id, nome, estilo sugerido, andamento, [(semitons acima do tom, tipo do acorde)])
PROGRESSIONS = TRows([
    ("pop", "Pop  I–V–vi–IV", "pop", 100, [(0, ""), (7, ""), (9, "m"), (5, "")]),
    ("rock", "Rock menor  i–VII–VI–VII", "rock", 90, [(0, "m"), (10, ""), (8, ""), (10, "")]),
    ("tres", "Três acordes  I–IV–V–I", "rock", 100, [(0, ""), (5, ""), (7, ""), (0, "")]),
    ("balada", "Balada  I–vi–IV–V", "balada", 72, [(0, ""), (9, "m"), (5, ""), (7, "")]),
    ("blues", "Blues de 12 compassos", "blues", 90,
     [(0, "7")] * 4 + [(5, "7")] * 2 + [(0, "7")] * 2 + [(7, "7"), (5, "7"), (0, "7"), (7, "7")]),
    ("funk", "Funk dórico  i7–IV7", "funk", 95, [(0, "m7"), (5, "7")]),
    ("jazz", "ii–V–I", "balada", 110, [(2, "m7"), (7, "7"), (0, "maj7"), (0, "maj7")]),
])
STYLES = TRows([("rock", "Rock"), ("pop", "Pop"), ("balada", "Balada"), ("blues", "Blues"),
                ("funk", "Funk"), ("piano", "Só piano")])


def progression_chords(prog_id: str, key: int) -> list[str]:
    """['C', 'G', 'Am', 'F'] para ("pop", 0)."""
    chords = next(p[4] for p in PROGRESSIONS if p[0] == prog_id)
    return [B._NAMES_EN[(key + d) % 12] + q for d, q in chords]


def metronome_bar(bpm: float, beats: int, subdiv: int, accent: bool = True,
                  sr: int = 44100) -> np.ndarray:
    """Um compasso exato (repetido em seguida pelo motor): agudo no 1, médio nos tempos,
    fraco nas subdivisões."""
    step = 60.0 / bpm / subdiv
    out = np.zeros(int(round(beats * 60.0 / bpm * sr)), np.float32)
    t = np.arange(int(0.035 * sr)) / sr
    env = np.exp(-t / 0.008)
    for k in range(beats * subdiv):
        beat, sub = divmod(k, subdiv)
        hz, vol = ((1500, .9) if beat == 0 and accent else (1000, .7)) if sub == 0 else (750, .28)
        B._place(out, (np.sin(2 * np.pi * hz * t) * env).astype(np.float32), k * step, sr, vol)
    return out


def backing_loop(chords: list[str], bpm: float, style: str, sr: int = 44100
                 ) -> tuple[np.ndarray, float, float]:
    """(áudio, início e fim da repetição em s). O começo tem 1 compasso de contagem; a volta
    repetida é a 2ª, para as notas que ainda soam da volta anterior não sumirem na emenda."""
    bar = 240.0 / bpm
    n = len(chords)
    audio = B.render_backing(chords * 3, bpm, bar, style, sr)
    a, b = bar + n * bar, bar + 2 * n * bar
    return audio, a, b


class TapTempo:
    """Andamento pela média das últimas batidas da tecla."""

    def __init__(self):
        self.times: list[float] = []

    def tap(self, now: float) -> Optional[int]:
        if self.times and now - self.times[-1] > 2.0:
            self.times = []
        self.times = (self.times + [now])[-6:]
        if len(self.times) < 3:
            return None
        return int(round(60.0 / float(np.mean(np.diff(self.times)))))


class ClassroomTools(ui.Screen):
    def __init__(self, engine: Optional[AudioEngine] = None):
        super().__init__()
        self.caption = tt("OpenJam — ferramentas de aula")
        self.engine = engine or AudioEngine(44100)
        self.tab = "metronomo"
        self.bpm = {"metronomo": 80, "bases": 100}
        self.beats, self.subdiv, self.accent = 4, 1, True
        self.prog, self.key, self.style = "pop", 0, "pop"
        self.playing = False
        self.start = 0.0                 # quando começa o 1º compasso (bases: depois da contagem)
        self.tap = TapTempo()

    # --------------------------------------------------------------- som
    @property
    def chords(self) -> list[str]:
        return progression_chords(self.prog, self.key)

    def play(self):
        e, sr = self.engine, self.engine.sr
        e.pause()
        e.remove_kind("aula")
        bpm = self.bpm[self.tab]
        if self.tab == "metronomo":
            x = metronome_bar(bpm, self.beats, self.subdiv, self.accent, sr)
            e.loop, self.start = (0, len(x)), 0.0
        else:
            x, a, b = backing_loop(self.chords, bpm, self.style, sr)
            e.loop, self.start = (int(round(a * sr)), int(round(b * sr))), 240.0 / bpm
        e.add(Track("aula", x, 1.0, kind="aula"))
        e.seek(0.0)
        e.play()
        self.playing = True

    def stop(self):
        self.engine.pause()
        self.playing = False

    def changed(self):
        """Mudou alguma escolha: se está tocando, recomeça com ela."""
        if self.playing:
            self.play()

    def set_bpm(self, v: int):
        self.bpm[self.tab] = max(BPM_MIN, min(BPM_MAX, int(v)))
        self.changed()

    def close(self):
        self.engine.close()

    def beat_now(self) -> tuple[int, int]:
        """(compasso, tempo) tocando agora; compasso −1 = contagem."""
        if not self.playing:
            return 0, -1
        spb = 60.0 / self.bpm[self.tab]
        n = self.beats if self.tab == "metronomo" else 4
        t = self.engine.now() - self.start
        k = int(np.floor(t / spb + 1e-6))
        return k // n, k % n

    # ------------------------------------------------------------ eventos
    def handle_event(self, ev):
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE:
                return "voltar"
            if k == pygame.K_SPACE:
                self.stop() if self.playing else self.play()
            elif k == pygame.K_TAB:
                self.set_tab("bases" if self.tab == "metronomo" else "metronomo")
            elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                d = 10 if ev.mod & pygame.KMOD_SHIFT else 1
                self.set_bpm(self.bpm[self.tab] + (d if k == pygame.K_RIGHT else -d))
            elif k == pygame.K_t:
                self.do_tap()
            elif k == pygame.K_a:
                return "afinador"
            elif k == pygame.K_c:
                return "treino"
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what in ("voltar", "afinador", "treino"):
                return what
            if what == "play":
                self.stop() if self.playing else self.play()
            elif what == "tap":
                self.do_tap()
            elif what == "acento":
                self.accent = not self.accent
                self.changed()
            elif isinstance(what, tuple):
                self.choose(*what)
        return None

    def do_tap(self):
        got = self.tap.tap(time.perf_counter())
        if got:
            self.bpm[self.tab] = max(BPM_MIN, min(BPM_MAX, got))
            self.changed()

    def set_tab(self, tab: str):
        if tab != self.tab:
            self.stop()
            self.tab = tab

    def choose(self, what: str, v):
        if what == "aba":
            self.set_tab(v)
            return
        if what == "bpm":
            self.set_bpm(self.bpm[self.tab] + v)
            return
        if what == "prog":
            row = next(p for p in PROGRESSIONS if p[0] == v)
            self.prog, self.style, self.bpm["bases"] = v, row[2], row[3]
        else:
            setattr(self, what, v)
        self.changed()

    # ------------------------------------------------------------- desenho
    def draw(self, s):
        s.fill(BG)
        ui.header(s, tt("Ferramentas de aula"), tt("Para usar com o som ligado, na frente do aluno."))
        self.back_button(s)
        lab = tt("Afinador")
        w = ui.button_width(lab, "A")
        x = W - 52 - ui.button_width(tt("Voltar"), "ESC") - w
        ui.button(s, self.hits, (x, 28, w, 38), lab, "afinador", "A")
        lab = tt("Treino de acordes")
        w = ui.button_width(lab, "C")
        ui.button(s, self.hits, (x - 12 - w, 28, w, 38), lab, "treino", "C")
        ui.chips(s, self.hits, 40, 104, [("metronomo", tt("Metrônomo")), ("bases", tt("Bases"))],
                 self.tab, "aba", size=16, h=38)
        (self._draw_metronome if self.tab == "metronomo" else self._draw_backing)(s)
        ui.text(s, tt("ESPAÇO tocar/parar  ·  ← → andamento  ·  T bater o andamento  ·  TAB trocar"),
                (W / 2, H - 34), 13, MUTED, align="center")
        self.draw_message(s)

    def _bpm_box(self, s, box: pygame.Rect):
        pygame.draw.rect(s, ui.PANEL, box, border_radius=16)
        cx = box.centerx
        ui.text(s, str(self.bpm[self.tab]), (cx, box.top + 14), 76, bold=True, align="center")
        ui.text(s, "bpm", (cx, box.top + 104), 16, MUTED, align="center")
        y = box.top + 138
        for i, d in enumerate((-10, -1, 1, 10)):
            ui.button(s, self.hits, (cx - 154 + i * 78, y, 70, 38), f"{d:+d}".replace("-", "−"),
                      ("bpm", d))
        ui.button(s, self.hits, (cx - 154, y + 50, 148, 40), tt("Bater"), "tap", "T")
        ui.button(s, self.hits, (cx + 2, y + 50, 148, 40), tt("Parar") if self.playing else tt("Tocar"),
                  "play", primary=True, color=ui.RED if self.playing else ui.GREEN)

    def _draw_metronome(self, s):
        self._bpm_box(s, pygame.Rect(40, 166, 380, 246))
        x, y = 460, 166
        _bar, beat = self.beat_now()
        gap = min(118, (W - 40 - x) / self.beats)
        for i in range(self.beats):
            c = (int(x + gap / 2 + i * gap), y + 76)
            on = i == beat
            col = ui.JAM if i == 0 and self.accent else (120, 200, 255)
            rad = int(min(44, gap / 2 - 6))
            if on:
                pygame.draw.circle(s, col, c, rad)
            else:
                pygame.draw.circle(s, ui.PANEL, c, rad)
                pygame.draw.circle(s, tuple(v // 2 for v in col), c, rad, 3)
            ui.text(s, str(i + 1), (c[0], c[1] - 17), 28, (24, 22, 10) if on else TEXT, bold=True,
                    align="center")
        y = 330
        ui.text(s, tt("Tempos por compasso"), (x, y), 14, MUTED)
        ui.chips(s, self.hits, x, y + 24, [(m, str(m)) for m in METERS], self.beats, "beats", size=16,
                 h=38)
        y += 92
        ui.text(s, tt("Subdivisão"), (x, y), 14, MUTED)
        ui.chips(s, self.hits, x, y + 24, SUBDIV, self.subdiv, "subdiv", size=15, h=38)
        y += 92
        ui.button(s, self.hits, (x, y, ui.button_width(tt("Acento no 1")), 38), tt("Acento no 1"),
                  "acento", on=self.accent)

    def _draw_backing(self, s):
        self._bpm_box(s, pygame.Rect(40, 166, 380, 246))
        x, y = 460, 160
        ui.text(s, tt("Progressão"), (x, y), 14, MUTED)
        y = ui.chips(s, self.hits, x, y + 22, [p[:2] for p in PROGRESSIONS], self.prog, "prog", h=34) + 14
        ui.text(s, tt("Tom"), (x, y), 14, MUTED)
        y = ui.chips(s, self.hits, x, y + 22, [(i, B.chord_label(n)) for i, n in enumerate(B._NAMES_EN)], self.key,
                     "key", size=13, h=34, gap=6) + 14
        ui.text(s, tt("Estilo"), (x, y), 14, MUTED)
        ui.chips(s, self.hits, x, y + 22, STYLES, self.style, "style", h=34)
        # os compassos, com o acorde de agora aceso
        chords = self.chords
        bar, beat = self.beat_now()
        cur = bar % len(chords) if self.playing and bar >= 0 else -1
        cols = 4 if len(chords) <= 4 else 6
        top, w = 440, (W - 80 - (cols - 1) * 12) / cols
        rows = (len(chords) + cols - 1) // cols
        h = 150 if rows == 1 else 92
        for i, name in enumerate(chords):
            r = pygame.Rect(40 + (i % cols) * (w + 12), top + (i // cols) * (h + 12), w, h)
            on = i == cur
            pygame.draw.rect(s, ui.JAM if on else ui.PANEL, r, border_radius=14)
            size = 44 if rows == 1 else 30
            ui.text(s, B.chord_label(name), (r.centerx, r.centery - size * .72), size,
                    (24, 22, 10) if on else TEXT, bold=True, align="center")
            if on:
                for k in range(4):
                    c = (int(r.centerx - 27 + 18 * k), r.bottom - 14)
                    pygame.draw.circle(s, (24, 22, 10), c, 5, 0 if k == beat else 1)
        if self.playing and bar < 0:
            ui.text(s, tt("contagem: {0}", beat + 1), (230, 418), 14, ui.JAM, align="center")
