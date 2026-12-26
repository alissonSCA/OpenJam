"""Afinador de guitarra (afinação padrão Mi Lá Ré Sol Si Mi) e de baixo (Mi Lá Ré Sol).

    python -m openjam --afinador [--instrumento baixo] [--dispositivo ...] [--canais N]

Mostra a corda mais próxima, o desvio em cents com um ponteiro e o nível de
entrada. A leitura é a mediana dos últimos quadros, para o ponteiro não tremer
com o ataque da palhetada. Também serve para conferir se a interface está
chegando bem ao OpenJam antes de tocar uma música.
"""
from __future__ import annotations

import math
from collections import deque
from typing import Optional

import numpy as np

from .guitar import GUITAR, InstrumentProfile, nearest_string, profile_for
from .pitch import midi_to_name
from .i18n import tt

IN_TUNE = 5.0      # cents: dentro disso a corda está afinada


class Tuner:
    """Lógica do afinador, sem interface (testável)."""

    def __init__(self, sr: int = 44100, frame: int = 4096, a4_hz: float = 440.0,
                 profile: InstrumentProfile = GUITAR):
        self.profile = profile
        self.sr, self.frame = sr, max(frame, profile.frame)
        self.det = profile.detector(sr)
        self.recent: deque = deque(maxlen=7)
        self.a4_offset = 12 * math.log2(a4_hz / 440.0)   # Lá diferente de 440 Hz
        self.midi: Optional[float] = None
        self.string: Optional[int] = None
        self.cents: Optional[float] = None
        self.level = 0.0

    def update(self, x: np.ndarray) -> None:
        r = self.det.detect(x[-self.frame:])
        self.level = r.rms
        if r.hz and r.confidence > 0.6:
            self.recent.append(r.midi - self.a4_offset)
        elif self.recent:
            self.recent.popleft()                 # silêncio: esvazia aos poucos
        if not self.recent:
            self.midi = self.string = self.cents = None
            return
        self.midi = float(np.median(self.recent))
        corda, c = nearest_string(self.midi, self.profile.tuning)
        if abs(c) <= 450:                         # perto de uma corda solta
            self.string, self.cents = corda, c
        else:                                     # nota qualquer: semitom mais próximo
            self.string, self.cents = None, (self.midi - round(self.midi)) * 100

    @property
    def in_tune(self) -> bool:
        return self.cents is not None and abs(self.cents) <= IN_TUNE

    def hint(self) -> str:
        if self.cents is None:
            return tt("toque uma corda solta")
        if self.in_tune:
            return "afinada!"
        if self.string is not None and abs(self.cents) > 100:
            return tt("aperte a tarraxa (está baixa)") if self.cents < 0 else tt("afrouxe (está "
                                                                              "alta)")
        return tt("suba um pouco ↑") if self.cents < 0 else tt("desça um pouco ↓")


def run_tuner(inp, sr: int = 44100, standalone: bool = True, instrument: str = "guitarra") -> bool:
    """Janela do afinador. ESC sai (devolve True se a janela foi fechada)."""
    import pygame

    from . import display

    from .app import H, W, set_window_icon

    tuner = Tuner(sr, profile=profile_for(instrument))
    if standalone or pygame.display.get_surface() is None:
        pygame.init()
        set_window_icon()
        screen = display.open_window()
    else:
        screen = pygame.display.get_surface()
    pygame.display.set_caption(tt("OpenJam — afinador"))
    fname = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
    f_huge, f_mid, f = (pygame.font.Font(fname, s) for s in (120, 28, 18))
    clock = pygame.time.Clock()
    inp.start()
    closed = False
    t = 0.0
    try:
        while True:
            for ev in display.events():
                if ev.type == pygame.QUIT:
                    closed = True
                    return closed
                if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                    return closed
            t += 1 / 60
            tuner.update(inp.latest(tuner.frame, t))
            draw_tuner(screen, tuner, (f_huge, f_mid, f))
            pygame.display.flip()
            clock.tick(60)
    finally:
        inp.stop()
        m = getattr(inp, "mic", None)
        if m is not None:
            m.stop()
        if standalone:
            pygame.quit()


def draw_tuner(s, tuner: Tuner, fonts) -> None:
    import pygame

    from .app import BG, GRID, HIT, MISS, MUTED, TEXT, H, W, dim
    f_huge, f_mid, f = fonts
    s.fill(BG)
    prof = tuner.profile
    title = f_mid.render(tt("Afinador de baixo") if prof.name == "Baixo" else tt("Afinador de "
                                                                             "guitarra"), True, TEXT)
    s.blit(title, (W / 2 - title.get_width() / 2, 30))
    sub = f.render(tt("afinação padrão · ESC volta"), True, MUTED)
    s.blit(sub, (W / 2 - sub.get_width() / 2, 70))

    # as cordas (6 na guitarra, 4 ou 5 no baixo)
    n = prof.strings
    bw, gap = 130, 16
    x0 = W / 2 - (n * bw + (n - 1) * gap) / 2
    for k, m in enumerate(prof.tuning):
        corda = n - k
        r = pygame.Rect(x0 + k * (bw + gap), 120, bw, 70)
        sel = tuner.string == corda
        col = (HIT if tuner.in_tune else MISS) if sel else GRID
        pygame.draw.rect(s, col if sel else BG, r, border_radius=14)
        pygame.draw.rect(s, col, r, 2, border_radius=14)
        lab = f_mid.render(f"{prof.string_names[k]}", True, BG if sel else TEXT)
        s.blit(lab, (r.centerx - lab.get_width() / 2, r.top + 8))
        sm = f.render(f"{corda}ª · {midi_to_name(m)}", True, BG if sel else MUTED)
        s.blit(sm, (r.centerx - sm.get_width() / 2, r.top + 42))

    # nota e ponteiro
    cy = 360
    name = midi_to_name(tuner.midi, pt=True) if tuner.midi is not None else "—"
    col = HIT if tuner.in_tune else (MISS if tuner.cents is not None else MUTED)
    big = f_huge.render(name, True, col)
    s.blit(big, (W / 2 - big.get_width() / 2, cy - 140))
    wdt = 800
    bar = pygame.Rect(W / 2 - wdt / 2, cy + 20, wdt, 34)
    pygame.draw.rect(s, GRID, bar, border_radius=10)
    ok_w = wdt * IN_TUNE / 100
    pygame.draw.rect(s, dim(HIT, 0.6), (W / 2 - ok_w, bar.top, 2 * ok_w, bar.height))
    for c in range(-50, 51, 10):
        x = W / 2 + c / 50 * wdt / 2
        pygame.draw.line(s, MUTED, (x, bar.bottom + 4), (x, bar.bottom + (14 if c % 50 == 0 else 8)), 1)
    for c, lab in ((-50, "−50"), (0, "0"), (50, "+50")):
        t_ = f.render(lab, True, MUTED)
        s.blit(t_, (W / 2 + c / 50 * wdt / 2 - t_.get_width() / 2, bar.bottom + 16))
    if tuner.cents is not None:
        c = max(-50.0, min(50.0, tuner.cents))
        x = W / 2 + c / 50 * wdt / 2
        pygame.draw.rect(s, col, (x - 5, bar.top - 10, 10, bar.height + 20), border_radius=4)
        txt = f_mid.render(tt("{0:+.0f} cents — {1}", tuner.cents, tuner.hint()), True, col)
    else:
        txt = f_mid.render(tuner.hint(), True, MUTED)
    s.blit(txt, (W / 2 - txt.get_width() / 2, cy + 110))

    # nível de entrada
    db = 20 * math.log10(max(tuner.level, 1e-6))
    lvl = max(0.0, min(1.0, (db + 60) / 60))
    lab = f.render(tt("entrada"), True, MUTED)
    s.blit(lab, (W / 2 - 200, H - 70))
    pygame.draw.rect(s, GRID, (W / 2 - 120, H - 66, 320, 12), border_radius=6)
    lcol = MUTED if db < -40 else (HIT if db < -6 else MISS)
    pygame.draw.rect(s, lcol, (W / 2 - 120, H - 66, 320 * lvl, 12), border_radius=6)
    if db < -45:
        w_ = f.render(tt("sinal muito baixo: confira o canal e o ganho da interface"), True, MUTED)
        s.blit(w_, (W / 2 - w_.get_width() / 2, H - 44))
