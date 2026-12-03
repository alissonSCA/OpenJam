"""Interface em pygame: piano-roll rolando (estilo karaokê/Yousician).

Teclas:
  ESPAÇO  tocar/pausar        R  reiniciar        ← →  voltar/avançar 5 s
  1..9    escolher a voz que você vai cantar     TAB  próxima voz
  G       voz-guia: desligada / só a sua voz / todas as vozes
  O       ignorar oitava (liga/desliga)          [ ]  transpor −/+ 1 semitom
  - =     latência −/+ 10 ms                     ESC  sair
"""
from __future__ import annotations

import math
from collections import deque
from typing import Optional

import numpy as np
import pygame

from .audio_io import Clock, render_guide
from .model import Song
from .pitch import YinDetector, midi_to_name
from .scoring import Scorer, cents_off

W, H = 1280, 720
BG = (18, 20, 28)
GRID = (34, 38, 52)
GRID_C = (52, 58, 78)
TEXT = (225, 228, 240)
MUTED = (130, 136, 160)
HIT = (80, 220, 120)
MISS = (255, 150, 60)
NOW = (255, 255, 255)
VOICE_COLORS = [(90, 170, 255), (255, 110, 170), (250, 210, 80), (150, 120, 255),
                (90, 220, 210), (255, 140, 90), (180, 220, 90), (220, 150, 255)]
GUIDE_MODES = ["desligada", "sua voz", "todas"]


def dim(c, f=0.35):
    return tuple(int(BG[i] + (c[i] - BG[i]) * f) for i in range(3))


class App:
    def __init__(self, song: Song, audio_input, sample_rate: int = 44100,
                 latency: float = 0.06, voice: int = 0, guide_mode: int = 1,
                 sound: bool = True, tolerance: float = 50.0):
        self.song = song
        self.inp = audio_input
        self.sr = sample_rate
        self.latency = latency
        self.voice_idx = min(voice, len(song.voices) - 1)
        self.guide_mode = guide_mode
        self.sound_enabled = sound
        self.tolerance = tolerance
        self.octave_free = True
        self.transpose = 0
        self.detector = YinDetector(sample_rate, threshold=0.15, min_rms=0.008)
        self.frame = 2048
        self.clock = Clock()
        self.history: deque = deque(maxlen=60 * 30)   # (t, midi|None)
        self.recent: deque = deque(maxlen=5)
        self.current_pitch: Optional[float] = None
        self.current_cents: Optional[float] = None
        self.finished = False
        self.scorers = [Scorer(v, tolerance, self.octave_free) for v in song.voices]
        self.pps = 170.0          # pixels por segundo
        self.now_x = int(W * 0.30)
        self.roll = pygame.Rect(70, 92, W - 70 - 230, H - 92 - 90)
        self._update_range()
        self.guide_sound = None
        self.guide_channel = None
        self._guide_cache: dict = {}

    # ------------------------------------------------------------------ setup
    def init_display(self, headless: bool = False):
        pygame.init()
        flags = 0
        self.screen = pygame.display.set_mode((W, H), flags) if not headless else pygame.Surface((W, H))
        pygame.display.set_caption(f"OpenJam — {self.song.title}")
        f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
        self.font = pygame.font.Font(f, 16)
        self.font_small = pygame.font.Font(f, 13)
        self.font_big = pygame.font.Font(f, 44)
        self.font_mid = pygame.font.Font(f, 24)
        if self.sound_enabled:
            try:
                pygame.mixer.init(frequency=self.sr, size=-16, channels=2, buffer=512)
            except pygame.error as e:
                print("Aviso: sem saída de áudio:", e)
                self.sound_enabled = False

    def _update_range(self):
        lo, hi = self.song.pitch_range()
        lo, hi = math.floor(lo) - 3, math.ceil(hi) + 3
        if hi - lo < 14:
            mid = (hi + lo) / 2
            lo, hi = int(mid - 7), int(mid + 7)
        self.pmin, self.pmax = lo, hi

    # ----------------------------------------------------------------- áudio
    def _guide_voices(self) -> list[int]:
        if self.guide_mode == 0:
            return []
        if self.guide_mode == 1:
            return [self.voice_idx]
        return list(range(len(self.song.voices)))

    def _start_audio(self, t: float):
        if not self.sound_enabled:
            return
        self._stop_audio()
        if self.song.audio_path:
            try:
                pygame.mixer.music.load(self.song.audio_path)
                pygame.mixer.music.play(start=max(0.0, t + self.song.audio_offset))
            except pygame.error as e:
                print("Aviso: não consegui tocar o acompanhamento:", e)
        voices = tuple(self._guide_voices())
        if voices:
            key = (voices, self.transpose)
            if key not in self._guide_cache:
                self._guide_cache = {key: render_guide(self.song, list(voices), self.sr)}
            mono = self._guide_cache[key][int(t * self.sr):]
            if len(mono):
                st = np.repeat((mono * 32767).astype(np.int16)[:, None], 2, axis=1)
                self.guide_sound = pygame.sndarray.make_sound(np.ascontiguousarray(st))
                self.guide_channel = self.guide_sound.play()

    def _stop_audio(self):
        if not self.sound_enabled:
            return
        pygame.mixer.music.stop()
        if self.guide_channel:
            self.guide_channel.stop()
            self.guide_channel = None

    # -------------------------------------------------------------- controles
    def play_pause(self):
        if self.clock.running:
            self.clock.pause(); self._stop_audio()
        else:
            if self.finished:
                self.restart(); return
            self.clock.play(); self.inp.start() if not getattr(self, "_inp_started", False) else None
            self._inp_started = True
            self._start_audio(self.clock.now())

    def seek(self, t: float):
        t = max(0.0, min(t, self.song.duration))
        self.clock.reset(t)
        self.history.clear()
        if self.clock.running:
            self._start_audio(t)

    def restart(self):
        for s in self.scorers:
            s.reset()
        self.finished = False
        self.history.clear()
        self.clock = Clock()
        self.clock.play()
        if not getattr(self, "_inp_started", False):
            self.inp.start(); self._inp_started = True
        self._start_audio(0.0)

    def set_voice(self, i: int):
        if 0 <= i < len(self.song.voices):
            self.voice_idx = i
            if self.clock.running and self.guide_mode == 1:
                self._start_audio(self.clock.now())

    def handle_key(self, key) -> bool:
        if key == pygame.K_ESCAPE:
            return False
        if key == pygame.K_SPACE:
            self.play_pause()
        elif key == pygame.K_r:
            self.restart()
        elif key == pygame.K_LEFT:
            self.seek(self.clock.now() - 5)
        elif key == pygame.K_RIGHT:
            self.seek(self.clock.now() + 5)
        elif key == pygame.K_TAB:
            self.set_voice((self.voice_idx + 1) % len(self.song.voices))
        elif pygame.K_1 <= key <= pygame.K_9:
            self.set_voice(key - pygame.K_1)
        elif key == pygame.K_g:
            self.guide_mode = (self.guide_mode + 1) % 3
            if self.clock.running:
                self._start_audio(self.clock.now())
        elif key == pygame.K_o:
            self.octave_free = not self.octave_free
            for s in self.scorers:
                s.octave_free = self.octave_free
        elif key in (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
            d = 1 if key == pygame.K_RIGHTBRACKET else -1
            self.song.transpose(d); self.transpose += d; self._update_range()
            if self.clock.running:
                self._start_audio(self.clock.now())
        elif key in (pygame.K_MINUS, pygame.K_EQUALS, pygame.K_KP_MINUS, pygame.K_KP_PLUS):
            d = 0.01 if key in (pygame.K_EQUALS, pygame.K_KP_PLUS) else -0.01
            self.latency = max(0.0, round(self.latency + d, 3))
        return True

    # ---------------------------------------------------------------- análise
    def update(self, t: float):
        """Lê o áudio mais recente, detecta o pitch e pontua."""
        x = self.inp.latest(self.frame, t)
        r = self.detector.detect(x)
        m = r.midi if (r.hz and r.confidence > 0.5) else None
        self.recent.append(m)
        valid = [p for p in self.recent if p is not None]
        # mediana curta para tirar saltos de oitava espúrios
        smooth = float(np.median(valid[-3:])) if m is not None and valid else None
        ts = t - self.latency
        self.current_pitch = smooth
        self.current_cents = None
        for i, sc in enumerate(self.scorers):
            c = sc.feed(ts, smooth) if self.clock.running or t > 0 else None
            if i == self.voice_idx:
                self.current_cents = c
        self.history.append((ts, smooth, self.current_cents))
        if t > self.song.duration + 1.0:
            self.finished = True

    # ---------------------------------------------------------------- desenho
    def y_of(self, midi: float) -> float:
        r = self.roll
        return r.bottom - (midi - self.pmin) / (self.pmax - self.pmin) * r.height

    def x_of(self, t: float, now: float) -> float:
        return self.roll.left + (self.now_x - self.roll.left) + (t - now) * self.pps

    def _display_pitch(self, sung: float, t: float) -> float:
        """Com oitava livre, desenha o canto na oitava da nota-alvo."""
        if not self.octave_free:
            return sung
        v = self.song.voices[self.voice_idx]
        note = v.note_at(t)
        if note is None:  # entre notas: usa a nota mais próxima no tempo
            near = [n for n in v.notes if n.start - 0.8 < t < n.end + 0.8]
            if near:
                note = min(near, key=lambda n: min(abs(n.start - t), abs(n.end - t)))
        ref = note.midi if note else (self.pmin + self.pmax) / 2
        return ref + cents_off(sung, ref, True) / 100.0

    def draw(self, now: float):
        s = self.screen
        s.fill(BG)
        r = self.roll
        row_h = r.height / (self.pmax - self.pmin)

        # linhas das notas
        for p in range(self.pmin, self.pmax + 1):
            y = self.y_of(p)
            col = GRID_C if p % 12 == 0 else GRID
            if p % 12 in (1, 3, 6, 8, 10):
                pygame.draw.rect(s, (24, 26, 36), (r.left, y - row_h / 2, r.width, row_h))
            pygame.draw.line(s, col, (r.left, y), (r.right, y), 1)
            if p % 12 in (0, 2, 4, 5, 7, 9, 11):
                lab = self.font_small.render(midi_to_name(p), True, MUTED if p % 12 else TEXT)
                s.blit(lab, (r.left - lab.get_width() - 8, y - lab.get_height() / 2))

        clip = s.get_clip(); s.set_clip(r)
        t0 = now - (self.now_x - r.left) / self.pps
        t1 = now + (r.right - self.now_x) / self.pps
        bar_h = max(6, row_h * 0.7)

        # notas: vozes não selecionadas primeiro (apagadas), a sua por cima
        order = [i for i in range(len(self.song.voices)) if i != self.voice_idx] + [self.voice_idx]
        for vi in order:
            v = self.song.voices[vi]
            base = VOICE_COLORS[vi % len(VOICE_COLORS)]
            sel = vi == self.voice_idx
            for n in v.notes:
                if n.end < t0 or n.start > t1:
                    continue
                x0, x1 = self.x_of(n.start, now), self.x_of(n.end, now)
                y = self.y_of(n.midi)
                rect = pygame.Rect(x0, y - bar_h / 2, max(3, x1 - x0), bar_h)
                if not sel:
                    pygame.draw.rect(s, dim(base, 0.45), rect, border_radius=5)
                    continue
                pygame.draw.rect(s, dim(base, 0.55), rect, border_radius=5)
                acc = self.scorers[vi].note_accuracy(n)
                if acc is not None and n.start < now:
                    prog = min(1.0, (now - self.latency - n.start) / n.duration)
                    fill = rect.copy(); fill.width = max(1, int(rect.width * prog))
                    col = tuple(int(MISS[i] + (HIT[i] - MISS[i]) * acc) for i in range(3))
                    pygame.draw.rect(s, col, fill, border_radius=5)
                edge = (255, 215, 0) if n.golden else base
                pygame.draw.rect(s, edge, rect, 2, border_radius=5)

        # trilha do seu canto
        pts = []
        for (t, m, c) in self.history:
            if t < t0 - 0.1:
                continue
            if m is None:
                if len(pts) > 1:
                    self._draw_trace(pts)
                pts = []
                continue
            dm = self._display_pitch(m, t)
            pts.append((self.x_of(t, now), self.y_of(dm), c))
        if len(pts) > 1:
            self._draw_trace(pts)

        # linha do "agora"
        pygame.draw.line(s, NOW, (self.now_x, r.top), (self.now_x, r.bottom), 2)
        if self.current_pitch is not None:
            dm = self._display_pitch(self.current_pitch, now - self.latency)
            ok = self.current_cents is not None and abs(self.current_cents) <= self.tolerance
            pygame.draw.circle(s, HIT if ok else MISS, (self.now_x, int(self.y_of(dm))), 9)
            pygame.draw.circle(s, NOW, (self.now_x, int(self.y_of(dm))), 9, 2)
        s.set_clip(clip)
        pygame.draw.rect(s, GRID_C, r, 1)

        self._draw_header(now)
        self._draw_lyrics(now)
        self._draw_tuner(now)
        if self.finished:
            self._draw_results()
        elif not self.clock.running:
            msg = self.font_mid.render("ESPAÇO para cantar", True, TEXT)
            s.blit(msg, (r.centerx - msg.get_width() / 2, r.centery - 14))

    def _draw_trace(self, pts):
        for (x0, y0, c0), (x1, y1, c1) in zip(pts, pts[1:]):
            ok = c1 is not None and abs(c1) <= self.tolerance
            col = HIT if ok else (MISS if c1 is not None else (200, 200, 210))
            pygame.draw.line(self.screen, col, (x0, y0), (x1, y1), 4)

    def _draw_header(self, now):
        s = self.screen
        title = self.font_mid.render(self.song.title, True, TEXT)
        s.blit(title, (16, 10))
        if self.song.artist:
            s.blit(self.font.render(self.song.artist, True, MUTED), (20 + title.get_width() + 10, 18))
        x = 16
        for i, v in enumerate(self.song.voices):
            col = VOICE_COLORS[i % len(VOICE_COLORS)]
            sel = i == self.voice_idx
            lab = self.font.render(f"{i + 1} {v.name}", True, BG if sel else col)
            rect = pygame.Rect(x, 50, lab.get_width() + 18, 28)
            if sel:
                pygame.draw.rect(s, col, rect, border_radius=14)
            else:
                pygame.draw.rect(s, col, rect, 2, border_radius=14)
            s.blit(lab, (x + 9, 54))
            x += rect.width + 8
        sc = self.scorers[self.voice_idx]
        pts, _ = sc.total(now - self.latency)
        txt = self.font_mid.render(f"{int(pts):>5} pts  ·  {sc.percent(now - self.latency):4.0f}%", True, TEXT)
        s.blit(txt, (W - txt.get_width() - 16, 10))
        dur = self.song.duration
        m1, s1 = divmod(int(max(0, now)), 60); m2, s2 = divmod(int(dur), 60)
        info = (f"{m1}:{s1:02d}/{m2}:{s2:02d}   guia: {GUIDE_MODES[self.guide_mode]}   "
                f"oitava livre: {'sim' if self.octave_free else 'não'}   "
                f"tom: {self.transpose:+d}   latência: {int(self.latency * 1000)} ms")
        it = self.font_small.render(info, True, MUTED)
        s.blit(it, (W - it.get_width() - 16, 56))
        # barra de progresso
        pygame.draw.rect(s, GRID, (0, H - 4, W, 4))
        if dur:
            pygame.draw.rect(s, VOICE_COLORS[self.voice_idx % 8], (0, H - 4, W * min(1, now / dur), 4))

    def _draw_lyrics(self, now):
        """Linha de letra estilo karaokê: frase atual da sua voz."""
        s = self.screen
        v = self.song.voices[self.voice_idx]
        if not any(n.lyric for n in v.notes):
            return
        if getattr(self, "_phr_voice", None) is not v:
            self._phr_voice, self._phrases = v, v.phrases()
        phrases = self._phrases
        tt = now - self.latency
        idx = next((i for i, p in enumerate(phrases) if p[-1].end + 0.4 >= tt), len(phrases) - 1)
        y = self.roll.bottom + 16
        for k, ph in enumerate(phrases[idx: idx + 2]):
            words = []
            for n in ph:
                txt = (n.lyric or "").replace("~", "")
                if tt >= n.end:
                    col = VOICE_COLORS[self.voice_idx % 8]
                elif n.start <= tt < n.end:
                    col = (255, 255, 255)
                else:
                    col = MUTED if k else (190, 194, 210)
                words.append((txt, col, n.golden))
            font = self.font_mid if k == 0 else self.font
            surfs = []
            for txt, col, gold in words:
                sep = "" if txt.endswith("-") or txt.startswith(" ") else " "
                surfs.append(font.render(txt.rstrip("-") + sep, True, (255, 215, 0) if gold and col == (255, 255, 255) else col))
            total = sum(su.get_width() for su in surfs)
            if total > self.roll.width:  # frase longa demais: encolhe
                k_ = self.roll.width / total
                surfs = [pygame.transform.smoothscale(su, (int(su.get_width() * k_), int(su.get_height() * k_)))
                         for su in surfs]
                total = sum(su.get_width() for su in surfs)
            x = self.roll.centerx - total / 2
            for su in surfs:
                s.blit(su, (x, y)); x += su.get_width()
            y += 34

    def _draw_tuner(self, now):
        s = self.screen
        px = self.roll.right + 20
        top = self.roll.top
        s.blit(self.font.render("Você está cantando", True, MUTED), (px, top))
        p = self.current_pitch
        name = midi_to_name(p, pt=True) if p is not None else "—"
        s.blit(self.font_big.render(name, True, TEXT), (px, top + 24))
        target = self.song.voices[self.voice_idx].note_at(now - self.latency)
        s.blit(self.font.render("Nota esperada", True, MUTED), (px, top + 100))
        tname = midi_to_name(target.midi, pt=True) if target else "—"
        s.blit(self.font_big.render(tname, True, VOICE_COLORS[self.voice_idx % 8]), (px, top + 124))
        # medidor de cents
        my = top + 220
        wdt = 190
        pygame.draw.rect(s, GRID, (px, my, wdt, 26), border_radius=6)
        tol_w = wdt * self.tolerance / 200.0
        pygame.draw.rect(s, dim(HIT, 0.5), (px + wdt / 2 - tol_w, my, 2 * tol_w, 26))
        pygame.draw.line(s, TEXT, (px + wdt / 2, my - 4), (px + wdt / 2, my + 30), 1)
        c = self.current_cents
        if c is not None:
            cc = max(-100, min(100, c))
            xx = px + wdt / 2 + cc / 100 * (wdt / 2)
            ok = abs(c) <= self.tolerance
            pygame.draw.rect(s, HIT if ok else MISS, (xx - 4, my - 6, 8, 38), border_radius=3)
            hint = "afinado!" if ok else ("suba ↑" if c < 0 else "desça ↓")
            s.blit(self.font.render(f"{c:+.0f} cents  {hint}", True, HIT if ok else MISS), (px, my + 40))
        s.blit(self.font_small.render("−100", True, MUTED), (px, my + 30 if c is None else my + 64))
        lab = self.font_small.render("+100", True, MUTED)
        s.blit(lab, (px + wdt - lab.get_width(), my + 30 if c is None else my + 64))
        # nível do microfone
        rms = getattr(self.inp, "level", 0.0)
        db = 20 * math.log10(max(rms, 1e-6))
        lvl = max(0.0, min(1.0, (db + 60) / 60))      # -60 dB .. 0 dB
        ly = self.roll.bottom - 40
        s.blit(self.font_small.render("microfone", True, MUTED), (px, ly - 18))
        pygame.draw.rect(s, GRID, (px, ly, wdt, 10), border_radius=5)
        col = MUTED if db < -40 else (HIT if db < -6 else MISS)   # baixo / bom / saturando
        pygame.draw.rect(s, col, (px, ly, wdt * lvl, 10), border_radius=5)

    def _draw_results(self):
        s = self.screen
        box = pygame.Rect(0, 0, 560, 120 + 40 * len(self.song.voices))
        box.center = self.roll.center
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=16)
        pygame.draw.rect(s, GRID_C, box, 2, border_radius=16)
        t = self.font_mid.render("Resultado", True, TEXT)
        s.blit(t, (box.centerx - t.get_width() / 2, box.top + 18))
        for i, (v, sc) in enumerate(zip(self.song.voices, self.scorers)):
            pts, _ = sc.total()
            col = VOICE_COLORS[i % 8]
            mark = "  ← você" if i == self.voice_idx else ""
            line = self.font.render(f"{v.name}: {int(pts)} pts ({sc.percent():.0f}%){mark}", True, col)
            s.blit(line, (box.left + 40, box.top + 64 + 40 * i))
        h = self.font_small.render("R ou ESPAÇO para cantar de novo · 1–9 trocar de voz", True, MUTED)
        s.blit(h, (box.centerx - h.get_width() / 2, box.bottom - 30))

    # ------------------------------------------------------------ loop main
    def run(self):
        self.init_display()
        fps = pygame.time.Clock()
        running = True
        try:
            while running:
                for ev in pygame.event.get():
                    if ev.type == pygame.QUIT:
                        running = False
                    elif ev.type == pygame.KEYDOWN:
                        running = self.handle_key(ev.key)
                now = self.clock.now()
                if self.clock.running:
                    self.update(now)
                    if self.finished:
                        self.clock.pause(); self._stop_audio()
                self.draw(now)
                pygame.display.flip()
                fps.tick(60)
        finally:
            self.inp.stop()
            pygame.quit()
