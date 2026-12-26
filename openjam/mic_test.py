"""Teste do microfone dentro do OpenJam (Modo Professor → Equipamento).

Grava três trechos guiados — silêncio, fala e um "aaaa" — e diz, em linguagem simples, se o
sinal serve para o OpenJam. A análise (`analyze`) não depende da tela. O script
`ferramentas/testar_microfone.py` faz a versão completa, no terminal, e roda sozinho.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
import pygame

from . import ui
from .app import BG, MUTED, TEXT, H, W
from .i18n import tt
from .pitch import YinDetector, midi_to_name

PHASES = [("silencio", 3.0), ("fala", 5.0), ("vogal", 4.0)]
PREPARE = 2.0                    # segundos para ler a instrução antes de gravar


@dataclass
class Check:
    ok: bool
    name: str
    value: str
    tip: str = ""                # o que fazer (só quando não está bom)


def _db(x: float) -> float:
    return 20 * math.log10(max(x, 1e-10))


def _levels(x: np.ndarray, sr: int, ms: float = 50.0) -> np.ndarray:
    n = max(1, int(sr * ms / 1000))
    k = len(x) // n
    return np.sqrt(np.mean(np.asarray(x[:k * n], np.float64).reshape(k, n) ** 2, axis=1)) \
        if k else np.zeros(1)


def analyze(silence: np.ndarray, speech: np.ndarray, vowel: np.ndarray, sr: int) -> list[Check]:
    noise = _db(float(np.median(_levels(silence, sr))))
    voice = _db(float(np.percentile(_levels(speech, sr), 90)))
    out = [Check(noise < -50, tt("Silêncio da sala"), f"{noise:.0f} dB",
                 tt("Muito ruído: afaste de ventilador e computador, ou baixe o ganho."))]
    if voice - noise < 10:
        out.append(Check(False, tt("Voz"), tt("não se destacou do silêncio"),
                         tt("O som não está chegando: confira a entrada escolhida, o cabo, o mudo e "
                            "o ganho.")))
        return out
    loud, quiet = voice > -8, voice < -35
    out.append(Check(not (loud or quiet), tt("Volume da voz"), f"{voice:.0f} dB",
                     tt("Baixo: aproxime o microfone ou aumente o ganho.") if quiet else
                     tt("Alto demais: reduza o ganho ou afaste o microfone.")))
    clipped = int(np.sum(np.abs(np.concatenate([speech, vowel])) >= 0.999))
    out.append(Check(clipped < 5, tt("Distorção"),
                     tt("nenhuma") if clipped < 5 else tt("o som está estourando"),
                     tt("Reduza o ganho até o medidor não encostar no fim.")))
    snr = voice - noise
    out.append(Check(snr >= 25, tt("Voz acima do ruído"), f"{snr:.0f} dB",
                     tt("Aproxime o microfone da boca (um palmo) em vez de aumentar o ganho.")))
    det = YinDetector(sr)
    frame = max(2048, det.min_frame)
    pitches = []
    total = 0
    for i in range(0, len(vowel) - frame, frame // 4):
        total += 1
        r = det.detect(vowel[i:i + frame])
        if r.hz and r.confidence > 0.6:
            pitches.append(r.midi)
    share = len(pitches) / max(1, total)
    if share < 0.5:
        out.append(Check(False, tt("Leitura da nota"), tt("não consegui ler a nota"),
                         tt("Cante o “aaaa” mais perto e firme, numa nota só, e repita o teste.")))
        return out
    med = float(np.median(pitches))
    jumps = float(np.mean(np.abs(np.array(pitches) - med) > 6))
    out.append(Check(jumps < 0.05, tt("Leitura da nota"),
                     tt("{0}, lida em {1:.0f}% do tempo", midi_to_name(med, pt=True), share * 100),
                     tt("A nota pula de oitava: pode ser eco na sala ou efeito ligado no microfone.")))
    return out


class MicTest(ui.Screen):
    """`source`: objeto com .start() .stop() .latest(n) .level; `None` = não abriu (error)."""

    def __init__(self, source, sr: int = 44100, error: str = "", device: str = "",
                 clock: Callable[[], float] = time.perf_counter):
        super().__init__()
        self.caption = tt("OpenJam — testar o microfone")
        self.source, self.sr, self.error, self.device = source, sr, error, device
        self.clock = clock
        self.phase = -1                       # −1 = antes; len(PHASES) = resultado
        self.t0 = 0.0
        self.takes: list[np.ndarray] = []
        self.chunks: list[np.ndarray] = []
        self.last = 0.0
        self.results: list[Check] = []
        if source is not None:
            source.start()

    def begin(self):
        if self.source is None:
            return
        self.phase, self.takes, self.results = 0, [], []
        self._enter()

    def _enter(self):
        self.t0 = self.clock()
        self.chunks = []
        self.last = self.t0 + PREPARE

    @property
    def recording(self) -> bool:
        return 0 <= self.phase < len(PHASES) and self.clock() >= self.t0 + PREPARE

    def tick(self):
        if not self.recording:
            return
        now = self.clock()
        n = int((now - self.last) * self.sr)
        if n > 0:
            n = min(n, self.sr // 2)
            self.chunks.append(np.array(self.source.latest(n), np.float32))
            self.last = now
        if now - self.t0 - PREPARE >= PHASES[self.phase][1]:
            self.takes.append(np.concatenate(self.chunks) if self.chunks else np.zeros(1, np.float32))
            self.phase += 1
            if self.phase == len(PHASES):
                self.results = analyze(*self.takes, self.sr)
            else:
                self._enter()

    def close(self):
        if self.source is not None:
            self.source.stop()

    def handle_event(self, ev):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.key in (pygame.K_SPACE, pygame.K_RETURN) and self.phase in (-1, len(PHASES)):
                self.begin()
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what == "voltar":
                return what
            if what == "comecar":
                self.begin()
        return None

    def draw(self, s):
        s.fill(BG)
        ui.header(s, tt("Testar o microfone"), tt("Entrada: {0}", self.device or "—"))
        self.back_button(s)
        steps = [tt("Fique em silêncio"), tt("Fale normalmente, como numa conversa"),
                 tt("Cante um “aaaa” longo, numa nota só")]
        done = self.phase == len(PHASES)
        y = 120
        for i, label in enumerate(steps):
            r = pygame.Rect(40, y, 480 if done else W - 80, 74)
            active = i == self.phase
            pygame.draw.rect(s, ui.PANEL_HI if active else ui.PANEL, r, border_radius=14)
            if active:
                pygame.draw.rect(s, ui.JAM, r, 2, border_radius=14)
            col = ui.GREEN if i < self.phase else ui.JAM if active else ui.LINE
            pygame.draw.circle(s, col, (r.left + 38, r.centery), 19)
            ui.text(s, "✔" if i < self.phase else str(i + 1), (r.left + 38, r.centery - 13), 19,
                    (24, 22, 10) if i <= self.phase else TEXT, bold=True, align="center")
            ui.text(s, label, (r.left + 76, r.top + 14), 17, bold=active, width=r.width - 96)
            if active:
                left = self.t0 + PREPARE - self.clock()
                if left > 0:
                    ui.text(s, tt("começa em {0}…", math.ceil(left)), (r.left + 76, r.top + 42), 14, MUTED)
                else:
                    bar = pygame.Rect(r.left + 76, r.top + 48, r.width - 110, 10)
                    pygame.draw.rect(s, ui.LINE, bar, border_radius=5)
                    frac = min(1.0, -left / PHASES[i][1])
                    pygame.draw.rect(s, ui.RED, (bar.left, bar.top, bar.width * frac, 10), border_radius=5)
            else:
                ui.text(s, tt("{0:.0f} segundos", PHASES[i][1]), (r.left + 76, r.top + 42), 14, MUTED)
            y += 86
        # medidor
        if self.source is not None:
            db = _db(float(getattr(self.source, "level", 0.0)))
            frac = max(0.0, min(1.0, (db + 60) / 60))
            ui.text(s, tt("nível"), (40, y + 8), 14, MUTED)
            bar = pygame.Rect(110, y + 10, (520 if done else W - 40) - 110, 14)
            pygame.draw.rect(s, ui.LINE, bar, border_radius=7)
            pygame.draw.rect(s, ui.GREEN if db < -6 else ui.RED,
                             (bar.left, bar.top, bar.width * frac, 14), border_radius=7)
            y += 48
            if self.phase == -1 or done:
                lab = tt("Repetir o teste") if done else tt("Começar o teste")
                ui.button(s, self.hits, (40, y, ui.button_width(lab, tt("ESPAÇO")), 44), lab, "comecar",
                          tt("ESPAÇO"), primary=True)
        else:
            ui.paragraph(s, self.error, (40, y + 10), W - 80, 16, ui.RED)
        if done:
            self._draw_results(s)

    def _draw_results(self, s):
        x, w = 552, W - 40 - 552
        good = all(c.ok for c in self.results)
        col = ui.GREEN if good else ui.AMBER
        r = pygame.Rect(x, 120, w, 58)
        pygame.draw.rect(s, ui.PANEL, r, border_radius=14)
        pygame.draw.rect(s, col, r, 2, border_radius=14)
        ui.text(s, tt("Microfone pronto para a aula") if good else tt("Dá para melhorar"),
                (r.left + 22, r.centery - 14), 21, col, bold=True)
        y = r.bottom + 14
        for c in self.results:
            ccol = ui.GREEN if c.ok else ui.AMBER
            ui.text(s, "✔" if c.ok else "!", (x + 22, y + 2), 18, ccol, bold=True, align="center")
            ui.text(s, c.name, (x + 48, y), 17, bold=True)
            ui.text(s, c.value, (x + w - 10, y + 2), 15, ccol, align="right")
            y += 26
            if not c.ok and c.tip:
                y = ui.paragraph(s, c.tip, (x + 48, y), w - 70, 14, MUTED)
            y += 12
