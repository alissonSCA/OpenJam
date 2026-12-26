"""Comemoração do recorde na tela de resultado: confete, faixa "NOVO RECORDE!" e fanfarra.

O primeiro resultado também é recorde (como no Yousician — os alunos acham graça). Quem
passa o recorde da MÁQUINA (de outro aluno) ganha uma comemoração maior.
"""
from __future__ import annotations

import math
import random
import numpy as np
import pygame

from .store import Outcome, fmt_minutes
from .i18n import tt

CONFETTI_COLORS = [(250, 210, 80), (255, 110, 170), (90, 170, 255), (90, 220, 120),
                   (255, 140, 90), (190, 120, 255), (255, 255, 255)]
GOLD = (250, 200, 60)


def fanfare(sr: int = 44100, big: bool = False) -> np.ndarray:
    """Arpejo de Dó maior subindo e um acorde final, timbre de metal leve (só NumPy)."""
    seq = [60, 64, 67, 72] + ([76, 79, 84] if big else [])
    step = 0.11
    tail = 1.1 if big else 0.8
    n = int(sr * (step * len(seq) + tail))
    out = np.zeros(n, np.float32)

    def tone(midi, start, dur, amp):
        f = 440.0 * 2 ** ((midi - 69) / 12)
        k = int(start * sr)
        m = min(int(dur * sr), n - k)
        t = np.arange(m) / sr
        env = np.minimum(1.0, t / 0.012) * np.exp(-t * (2.2 / dur))
        w = sum(np.sin(2 * np.pi * f * h * t) / h ** 1.3 for h in range(1, 6))
        out[k:k + m] += (amp * env * w).astype(np.float32)

    for i, m in enumerate(seq):
        tone(m, i * step, 0.35, 0.16)
    t_end = step * len(seq)
    for m in ([72, 76, 79, 84] if big else [72, 76, 79]):
        tone(m, t_end, tail, 0.11)
    peak = float(np.max(np.abs(out))) or 1.0
    return out * (0.45 / peak)


class Celebration:
    """Estado da comemoração de um resultado (texto + animação)."""

    def __init__(self, outcome: Outcome, started: float, title_size: int = 0):
        self.o = outcome
        self.t0 = started
        self.big = outcome.machine and outcome.passed_someone is not None
        rnd = random.Random(int(outcome.nota * 1000) + int(started))
        n = 0
        if outcome.personal:
            n = 260 if self.big else 150
        elif outcome.goal_reached_now or outcome.new_medals:
            n = 150
        # partícula: x (0..1), atraso, velocidade, deriva, tamanho, cor, giro
        self.parts = [(rnd.random(), rnd.random() * (1.2 if self.big else 0.6),
                       rnd.uniform(160, 330), rnd.uniform(-60, 60), rnd.uniform(5, 11),
                       rnd.choice(CONFETTI_COLORS), rnd.uniform(2, 9)) for _ in range(n)]

    @property
    def is_record(self) -> bool:
        return self.o.personal

    @property
    def cheers(self) -> bool:
        """Tem comemoração (recorde ou meta da semana batida agora)?"""
        return self.o.personal or self.o.goal_reached_now or bool(self.o.new_medals)

    def lines(self) -> list[tuple[str, tuple[int, int, int], bool]]:
        """(texto, cor, destaque) — as linhas sob as notas, na tela de resultado."""
        return self.record_lines() + self.other_lines()

    def record_lines(self) -> list[tuple[str, tuple[int, int, int], bool]]:
        o = self.o
        nota = round(o.nota)
        out = []
        if o.personal:
            if o.prev_personal is None:
                out.append((tt("Novo recorde: {0}!", nota), GOLD, True))
            else:
                prev = round(o.prev_personal.nota)
                out.append((tt("Novo recorde! {0} → {1}  (+{2})", prev, nota, nota - prev), GOLD, True))
            who = o.passed_someone
            if who:
                out.append((tt("Recorde da máquina! Você superou {0} ({1})", who, round(o.prev_machine.nota)), (255, 140, 200), False))
            elif o.machine and o.prev_machine is not None:
                out.append((tt("E continua sendo o recorde da máquina"), (255, 140, 200), False))
            elif not o.machine and o.prev_machine is not None:
                out.append((tt("Recorde da máquina: {0} ({1})", round(o.prev_machine.nota), o.prev_machine.nome), (180, 184, 205), False))
        else:
            best = round(o.prev_personal.nota) if o.prev_personal else 0
            falta = best - nota
            if 0 < falta <= 3:
                out.append((tt("Faltou só 1 ponto para o seu recorde ({0})!", best) if falta == 1 else
                            tt("Faltaram só {0} pontos para o seu recorde ({1})!", falta, best),
                            (255, 190, 90), True))
            elif falta == 0:
                out.append((tt("Empatou com o seu recorde ({0})!", best), (255, 190, 90), True))
            else:
                out.append((tt("Seu recorde: {0}", best), (200, 204, 220), False))
            pm = o.prev_machine
            if pm is not None and pm.perfil != o._me:
                out.append((tt("Recorde da máquina: {0} ({1})", round(pm.nota), pm.nome),
                            (180, 184, 205), False))
        return out

    def other_lines(self) -> list[tuple[str, tuple[int, int, int], bool]]:
        """Prática, meta da semana, sequência e medalhas."""
        o, out = self.o, []
        if o.practice_seconds >= 60:
            out.append((tt("Você já praticou isto por {0}", fmt_minutes(o.practice_seconds)),
                        (150, 210, 160), False))
        if o.goal_min:
            wk = int(o.week_after // 60)
            if o.goal_reached_now:
                out.append((tt("Meta da semana batida: {0} de {1} min!", wk, o.goal_min),
                            (90, 210, 120), True))
            elif wk < o.goal_min:
                out.append((tt("Meta da semana: {0} de {1} min", wk, o.goal_min), (150, 210, 160), False))
        if o.streak_days >= 2:
            out.append((tt("{0} dias seguidos praticando", o.streak_days), (255, 170, 70), False))
        for name in o.new_medals[:2]:
            out.append((tt("Nova medalha: {0}!", tt(name)), (245, 197, 24), True))
        if len(o.new_medals) > 2:
            out.append((tt("… e mais {0} medalhas novas", len(o.new_medals) - 2), (245, 197, 24), False))
        return out

    def draw_banner(self, s: pygame.Surface, font, center_x: float, y: float, now: float):
        if not self.cheers:
            return
        dt = now - self.t0
        scale = 1.0 + 0.06 * math.sin(dt * 5.0) if dt < 6 else 1.0
        text = (tt("NOVO RECORDE DA MÁQUINA!") if self.big else tt("NOVO RECORDE!") if self.o.personal
                else tt("META DA SEMANA!") if self.o.goal_reached_now else tt("MEDALHA NOVA!"))
        surf = font.render(text, True, GOLD)
        if scale != 1.0:
            surf = pygame.transform.smoothscale(
                surf, (int(surf.get_width() * scale), int(surf.get_height() * scale)))
        r = surf.get_rect(center=(center_x, y))
        glow = pygame.Rect(r).inflate(40, 16)
        pygame.draw.rect(s, (60, 48, 16), glow, border_radius=glow.height // 2)
        pygame.draw.rect(s, GOLD, glow, 2, border_radius=glow.height // 2)
        s.blit(surf, r)
        # estrelinhas dos lados
        for side in (-1, 1):
            cx = glow.centerx + side * (glow.width / 2 + 22)
            _star(s, (cx, glow.centery), 11 + 2 * math.sin(dt * 6 + side), GOLD, dt * 2 * side)

    def draw_confetti(self, s: pygame.Surface, now: float):
        dt = now - self.t0
        if not self.parts or dt > 7:
            return
        w, h = s.get_size()
        for x, delay, vy, drift, size, col, spin in self.parts:
            t = dt - delay
            if t < 0:
                continue
            yy = -20 + vy * t + 30 * t * t
            if yy > h + 20:
                continue
            xx = x * w + drift * t + 14 * math.sin(t * spin)
            a = abs(math.cos(t * spin))           # "virando" no ar
            r = pygame.Rect(0, 0, max(2, size * a), size * 0.6 + 2)
            r.center = (xx, yy)
            pygame.draw.rect(s, col, r)


def _star(s, c, r, col, rot=0.0):
    pts = []
    for k in range(10):
        ang = rot + k * math.pi / 5 - math.pi / 2
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((c[0] + rr * math.cos(ang), c[1] + rr * math.sin(ang)))
    pygame.draw.polygon(s, col, pts)

