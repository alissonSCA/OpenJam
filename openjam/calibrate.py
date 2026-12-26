"""Calibração de latência: o OpenJam toca cliques e você palheta (ou bate palma / canta
"tá") junto com eles; a diferença mediana entre cada clique e o ataque que chegou é a
latência do seu caminho de áudio (saída + interface + entrada + seu reflexo, que é o
mesmo quando você toca as músicas).

    python -m openjam --calibrar [--instrumento guitarra] [--dispositivo ...]

Também no menu: F3. O resultado fica salvo (settings) e passa a ser o padrão de
--latencia para aquele instrumento.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from .guitar import ONSET_BUFFER, OnsetTracker, profile_for
from .i18n import tt

BPM = 90
COUNT_IN = 4          # cliques de contagem (não medidos)
MEASURED = 8          # cliques medidos
LEAD = 1.0            # segundos de silêncio antes do 1º clique
SEARCH = (-0.12, 0.40)  # um ataque vale para um clique se cair nesta janela (s)


def _click(sr: int, accent: bool) -> np.ndarray:
    n = int(0.04 * sr)
    t = np.arange(n) / sr
    f = 1760.0 if accent else 1320.0
    return (0.5 * np.sin(2 * np.pi * f * t) * np.exp(-t / 0.008)).astype(np.float32)


class LatencyCalibrator:
    def __init__(self, sr: int = 44100, bpm: float = BPM, count_in: int = COUNT_IN,
                 measured: int = MEASURED, instrument: str = "guitarra"):
        self.sr = sr
        spb = 60.0 / bpm
        self.clicks = [LEAD + k * spb for k in range(count_in + measured)]
        self.count_in = count_in
        self.measured_clicks = self.clicks[count_in:]
        # o detector de ataques do instrumento (no baixo, energia suavizada e limiar menor)
        self.tracker = (profile_for(instrument).onset_tracker(sr)
                        if instrument in ("guitarra", "baixo") else OnsetTracker(sr))
        self.onsets: list[float] = []

    @property
    def end_time(self) -> float:
        return self.clicks[-1] + 0.8

    def click_track(self) -> np.ndarray:
        out = np.zeros(int((self.end_time + 0.5) * self.sr), np.float32)
        for k, c in enumerate(self.clicks):
            x = _click(self.sr, accent=(k % 4 == 0))
            i = int(c * self.sr)
            out[i:i + len(x)] += x
        return out

    def feed(self, buf: np.ndarray, t: float) -> list[float]:
        """Últimas amostras da entrada (≥ ONSET_BUFFER) e o relógio do áudio em t."""
        new = self.tracker.update(buf, t)
        self.onsets += new
        return new

    def offsets(self) -> list[Optional[float]]:
        """Para cada clique medido, a diferença ataque − clique (s), ou None."""
        cand = [[o - c for o in self.onsets if SEARCH[0] <= o - c <= SEARCH[1]]
                for c in self.measured_clicks]
        flat = [d for ds in cand for d in ds]
        if not flat:
            return [None] * len(cand)
        # moda das diferenças (janela de 30 ms): ignora ataques soltos fora do ritmo
        mode = max(flat, key=lambda d: sum(abs(d - e) <= 0.03 for e in flat))
        out = []
        for ds in cand:
            near = [d for d in ds if abs(d - mode) <= 0.06]
            out.append(min(near, key=lambda d: abs(d - mode)) if near else None)
        return out

    def result(self) -> tuple[Optional[float], str]:
        """(latência em s, mensagem). Latência None = não deu para medir com confiança."""
        ds = [d for d in self.offsets() if d is not None]
        if len(ds) < 5:
            return None, (tt("Só {0} de {1} cliques tiveram um ataque junto. Confira o "
                              "nível da entrada e tente de novo.", len(ds), len(self.measured_clicks)))
        med = float(np.median(ds))
        spread = float(np.median(np.abs(np.array(ds) - med)))
        if spread > 0.025:
            return None, (tt("Os ataques variaram muito (±{0:.0f} ms). Tente de novo, "
                              "tocando bem junto do clique.", spread * 1000))
        lat = max(0.0, med)
        return lat, tt("Latência: {0:.0f} ms (variação ±{1:.0f} ms, {2} cliques)", lat * 1000, spread * 1000, len(ds))


def run_calibration(inp, sr: int = 44100, engine=None, instrument: str = "guitarra",
                    standalone: bool = True) -> tuple[bool, Optional[float]]:
    """Tela da calibração. Devolve (janela fechada?, latência salva em s ou None)."""
    import time

    import pygame

    from . import display

    from . import settings
    from .app import BG, GRID, HIT, MISS, MUTED, TEXT, H, W, set_window_icon
    from .engine import AudioEngine, Track

    cal = LatencyCalibrator(sr, instrument=instrument)
    engine = engine or AudioEngine(sr)
    engine.add(Track("clique", cal.click_track(), 1.0, kind="metronomo"))
    if standalone or pygame.display.get_surface() is None:
        pygame.init()
        set_window_icon()
        screen = display.open_window()
    else:
        screen = pygame.display.get_surface()
    pygame.display.set_caption(tt("OpenJam — calibrar latência"))
    fname = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
    f_big, f_mid, f = (pygame.font.Font(fname, s) for s in (40, 24, 17))
    what = {"guitarra": tt("palhete a 6ª corda solta (abafando logo depois)"),
            "baixo": tt("toque a corda Mi solta (abafando logo depois)")}.get(
        instrument, "bata palma perto do microfone (ou cante “tá”)")
    clock = pygame.time.Clock()
    inp.start()
    started, saved, result = False, None, None
    try:
        while True:
            for ev in display.events():
                if ev.type == pygame.QUIT:
                    return True, saved
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        return False, saved
                    if ev.key in (pygame.K_SPACE, pygame.K_r) and (not started or result):
                        cal = LatencyCalibrator(sr, instrument=instrument)
                        engine.remove_kind("metronomo")
                        engine.add(Track("clique", cal.click_track(), 1.0, kind="metronomo"))
                        engine.seek(0.0); engine.play()
                        started, result = True, None
                    if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and result and result[0] is not None:
                        saved = result[0]
                        settings.put(settings.latency_key(instrument), round(saved * 1000))
                        return False, saved
            t = engine.now()
            if started and result is None:
                cal.feed(inp.latest(ONSET_BUFFER, t), t)
                if t > cal.end_time:
                    engine.pause()
                    result = cal.result()
            _draw(screen, cal, t if started else 0.0, started, result, what,
                  (f_big, f_mid, f), (BG, GRID, HIT, MISS, MUTED, TEXT, W, H))
            pygame.display.flip()
            clock.tick(60)
            time.sleep(0)
    finally:
        engine.close()
        inp.stop()
        m = getattr(inp, "mic", None)
        if m is not None:
            m.stop()
        if standalone:
            pygame.quit()


def _draw(s, cal, t, started, result, what, fonts, pal):
    import pygame
    f_big, f_mid, f = fonts
    BG, GRID, HIT, MISS, MUTED, TEXT, W, H = pal
    s.fill(BG)
    title = f_big.render(tt("Calibrar latência"), True, TEXT)
    s.blit(title, (W / 2 - title.get_width() / 2, 50))
    lines = [tt("Junto com cada clique, {0}.", what),
             tt("{0} cliques de contagem, depois {1} medidos. Use fones de ouvido.", len(cal.clicks) - len(cal.measured_clicks), len(cal.measured_clicks))]
    for i, ln in enumerate(lines):
        x = f.render(ln, True, MUTED)
        s.blit(x, (W / 2 - x.get_width() / 2, 120 + 26 * i))
    # bolinhas dos cliques
    n = len(cal.clicks)
    gap = 80
    x0 = W / 2 - (n - 1) * gap / 2
    offs = cal.offsets()
    for k, c in enumerate(cal.clicks):
        x, y = x0 + k * gap, 300
        counting = k < cal.count_in
        past = started and t >= c
        col = (90, 96, 120) if counting else TEXT
        pygame.draw.circle(s, col if past else GRID, (int(x), y), 18 if k % 4 == 0 else 14,
                           0 if past else 2)
        if not counting and past:
            d = offs[k - cal.count_in]
            lab = f.render("—" if d is None else f"{d * 1000:+.0f}", True, MISS if d is None else HIT)
            s.blit(lab, (x - lab.get_width() / 2, y + 28))
        elif counting:
            lab = f.render(str(k + 1), True, MUTED)
            s.blit(lab, (x - lab.get_width() / 2, y + 28))
    # mensagem
    if not started:
        msg, col = tt("ESPAÇO para começar  ·  ESC volta"), TEXT
    elif result is None:
        msg, col = tt("toque junto com os cliques…"), TEXT
    elif result[0] is None:
        msg, col = result[1] + tt("   (R tenta de novo)"), MISS
    else:
        msg, col = result[1] + tt("   ENTER salva · R repete · ESC descarta"), HIT
    m = f_mid.render(msg, True, col)
    if m.get_width() > W - 60:
        m = pygame.transform.smoothscale(m, (W - 60, int(m.get_height() * (W - 60) / m.get_width())))
    s.blit(m, (W / 2 - m.get_width() / 2, 430))
