"""Telas e leitura do teclado e da bateria (entrada MIDI), como métodos do `App`.

Fica separado do app.py só para não inchar aquele arquivo: `App` herda `MidiViews`.
O fluxo é o mesmo dos outros instrumentos — `update(t)` lê a entrada e pontua,
`draw(now)` desenha —, mas a entrada são eventos MIDI (ou o teclado do computador) em vez
de áudio, e a pontuação é `hits.HitScorer` (só tempo: a tecla/peça é exata).
"""
from __future__ import annotations

import time
from bisect import bisect_right
from typing import Optional

import numpy as np
import pygame

from . import drums as dr
from . import keyboard as kb
from .i18n import tt

MIDI_INSTRUMENTS = ("teclado", "bateria")
H_FULL = 720

BG = (18, 20, 28)
GRID = (34, 38, 52)
TEXT = (225, 228, 240)
MUTED = (130, 136, 160)
HIT = (80, 220, 120)
MISS = (255, 150, 60)
NOW = (255, 255, 255)
BAR_LINE = (92, 100, 132)
BEAT_LINE = (44, 49, 67)
WRONG = (150, 154, 170)       # tecla/peça que não estava escrita


def _dim(c, f=0.35):
    return tuple(int(BG[i] + (c[i] - BG[i]) * f) for i in range(3))


def _mix(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def _acc_color(acc: float):
    return _mix(MISS, HIT, max(0.0, min(1.0, acc)))


class MidiViews:
    # ------------------------------------------------------------- leitura
    def _midi_key_fn(self):
        if self.instrument == "bateria":
            return dr.lane_of
        return lambda m: int(round(m))

    def _update_midi(self, sg, t: float) -> None:
        """Eventos novos da entrada MIDI → som (opcional), teclas acesas e pontuação."""
        inp = sg.inp
        wall = time.perf_counter()
        if getattr(inp, "song_clock", False):
            evs = [(e, e.t) for e in inp.poll_song(t)]
        else:
            evs = [(e, t - (wall - e.t)) for e in inp.poll()]
        running = self.clock.running or t > 0
        for e, te in evs:
            if e.kind == "off":
                sg.held.pop(e.note, None)
                continue
            if e.kind != "on":
                continue
            if self.local_sound:
                if self.instrument == "bateria":
                    lane = dr.lane_of(e.note)
                    if lane:
                        self.engine.play_sfx(dr.piece_sound(lane, self.engine.sr,
                                                            e.note == dr.OPEN_HAT), 0.8)
                else:
                    self.engine.play_sfx(kb.key_sound(e.note, self.engine.sr, e.vel), 0.5)
            ts = te - self.latency
            matched = None
            if running and self.clock.running:
                for i, sc in enumerate(sg.scorers):
                    m = sc.feed_hit(ts, e.note)
                    if i == sg.voice_idx:
                        matched = m
            sg.held[e.note] = matched is not None
            sg.hits.append((ts, e.note, matched))
            sg.current_pitch = float(e.note)
            sg.last_hit = (ts, e.note, matched, wall)
            if self.instrument == "bateria":
                lane = dr.lane_of(e.note)
                if lane:
                    col = HIT if matched is not None else (240, 240, 245)
                    sg.flash[lane] = (te, col)
        if running:
            for sc in sg.scorers:
                sc.feed(t - self.latency)

    # ---------------------------------------------------------- teclado
    def _key_area(self):
        r = self.roll
        kb_h = 112
        return r, r.bottom - kb_h, kb_h

    def _key_layout(self):
        v = self.song.voices[self.voice_idx]
        extra = ()
        inp = self.singers[0].inp
        if getattr(inp, "computer", False):
            extra = (inp.base, inp.base + 16)
        key = (id(v), len(v.notes), extra, self.transpose)
        if getattr(self, "_kl_key", None) != key:
            lo, hi = kb.key_range(v.notes, extra)
            self._kl = kb.KeyLayout(lo, hi, self.roll.left, self.roll.width)
            self._kl_key = key
        return self._kl

    def _draw_keys(self, now: float) -> None:
        s = self.screen
        r, hit_y, kb_h = self._key_area()
        lay = self._key_layout()
        pps = self.pps * 0.9
        tnow = now - self.latency
        area = pygame.Rect(r.left, r.top, r.width, hit_y - r.top)
        pygame.draw.rect(s, (22, 24, 33), area)
        # faixas das teclas pretas (guia para o olho) e linhas de Dó
        for m in range(lay.lo, lay.hi + 1):
            x, w = lay.rect_x(m)
            if not kb.is_white(m):
                pygame.draw.rect(s, (19, 21, 29), (x, area.top, w, area.height))
            elif m % 12 == 0:
                pygame.draw.line(s, GRID, (x, area.top), (x, area.bottom), 1)
        clip = s.get_clip(); s.set_clip(area)
        t_top = tnow + (hit_y - r.top) / pps
        for bt, is_bar in self.song.beats_between(tnow - 0.2, t_top):
            y = hit_y - (bt - tnow) * pps
            pygame.draw.line(s, BAR_LINE if is_bar else BEAT_LINE, (r.left, y), (r.right, y),
                             2 if is_bar else 1)
        v = self.song.voices[self.voice_idx]
        sc = self.singers[0].scorers[self.voice_idx]
        expected_now = {}
        for n in v.notes:
            if n.end < tnow - 0.05 or n.start > t_top:
                continue
            m = int(round(n.midi))
            if not lay.lo <= m <= lay.hi:
                continue
            hand = kb.hand_of(n, v)
            col = kb.RIGHT if hand == "D" else kb.LEFT
            if self.hand_only and hand != self.hand_only:
                col = _dim(col, 0.3)
            x, w = lay.rect_x(m)
            if kb.is_white(m):
                x, w = x + 2, w - 4
            y0 = hit_y - (n.end - tnow) * pps
            y1 = hit_y - (n.start - tnow) * pps
            rect = pygame.Rect(x, y0, max(4, w), max(6, y1 - y0))
            acc = sc.note_accuracy(n)
            if acc is not None and n.start <= tnow:
                pygame.draw.rect(s, _dim(col, 0.5), rect, border_radius=6)
                pygame.draw.rect(s, _acc_color(acc), rect, 3, border_radius=6)
            else:
                pygame.draw.rect(s, col, rect, border_radius=6)
                pygame.draw.rect(s, _mix(col, (255, 255, 255), 0.35), rect, 1, border_radius=6)
            if w >= 20 and rect.height >= 18:
                lab = self.font_small.render(kb.NAMES[m % 12], True, BG)
                if lab.get_width() > w - 2:
                    lab = self.font_small.render(kb.NAMES[m % 12][:3], True, BG)
                s.blit(lab, (x + w / 2 - lab.get_width() / 2, rect.bottom - lab.get_height() - 3))
            if n.start - 0.03 <= tnow <= n.end:
                expected_now[m] = col
        s.set_clip(clip)
        pygame.draw.line(s, NOW, (r.left, hit_y), (r.right, hit_y), 2)
        # o teclado
        held = self.singers[0].held
        for pass_white in (True, False):
            for m in range(lay.lo, lay.hi + 1):
                if kb.is_white(m) != pass_white:
                    continue
                x, w = lay.rect_x(m)
                h = kb_h if pass_white else kb_h * 0.62
                rect = pygame.Rect(round(x), hit_y + 2, max(2, round(w) - (1 if pass_white else 0)), h - 2)
                base = (236, 238, 244) if pass_white else (30, 32, 40)
                col = base
                if m in expected_now:
                    col = _mix(base, expected_now[m], 0.55)
                if m in held:
                    col = HIT if (held[m] or m in expected_now) else WRONG
                pygame.draw.rect(s, col, rect, border_radius=4)
                pygame.draw.rect(s, (60, 64, 80), rect, 1, border_radius=4)
                if pass_white and m % 12 == 0:
                    lab = self.font_small.render(tt("Dó{0}", m // 12 - 1), True, (90, 94, 110))
                    s.blit(lab, (rect.centerx - lab.get_width() / 2, rect.bottom - 20))

    # ---------------------------------------------------------- bateria
    def _drum_lanes(self) -> list[str]:
        v = self.song.voices[self.voice_idx]
        key = (id(v), len(v.notes))
        if getattr(self, "_dl_key", None) != key:
            self._dl = dr.lanes_for(v)
            self._dl_used = dr.used_lanes(v) if v.instrument == "bateria" else set(dr.LANE_IDS)
            self._dl_key = key
        return self._dl

    def _drum_rect(self):
        r = self.roll
        return pygame.Rect(170, r.top, r.right - 170, r.height - 26)

    def _lane_y(self, i: int, n: int) -> float:
        dr_ = self._drum_rect()
        gap = dr_.height / (n + 0.2)
        return dr_.top + gap * (0.6 + i)

    def _beat_numbers(self):
        """(instante, rótulo) — "1 e 2 e 3 e 4 e" embaixo das pistas."""
        if getattr(self, "_bn_src", None) is not self.song.beats:
            out, k = [], 0
            beats = self.song.beats
            for j, (bt, is_bar) in enumerate(beats):
                k = 1 if is_bar else k + 1
                out.append((bt, str(k)))
                if j + 1 < len(beats):
                    out.append(((bt + beats[j + 1][0]) / 2, "e"))
            self._bn, self._bn_src = out, self.song.beats
            self._bn_t = [b[0] for b in out]
        return self._bn

    def _draw_drums(self, now: float) -> None:
        s = self.screen
        area = self._drum_rect()
        lanes = self._drum_lanes()
        nl = len(lanes)
        gap = area.height / (nl + 0.2)
        rad = int(max(7, min(16, gap * 0.34)))
        tnow = now - self.latency
        t0 = now - (self.now_x - area.left) / self.pps
        t1 = now + (area.right - self.now_x) / self.pps
        inp = self.singers[0].inp
        keys = {}
        if getattr(inp, "computer", False):
            from .midi_in import DRUM_KEYS
            keys = {dr.lane_of(n): k.upper() for k, n in DRUM_KEYS.items()}
        y_first, y_last = self._lane_y(0, nl), self._lane_y(nl - 1, nl)
        # pistas: linha na cor da peça + ícone e nome à esquerda
        used = self._dl_used
        for i, lane in enumerate(lanes):
            y = self._lane_y(i, nl)
            col = dr.LANE_COLOR[lane]
            on = lane in used                  # peça que a música não usa: apagada
            pygame.draw.line(s, _dim(col, 0.45 if on else 0.18), (area.left, y), (area.right, y), 2)
            size = min(34, gap * 0.62)
            bright = 1.0 if on else 0.35
            if not on:
                col = _dim(col, 0.55)
            fl = self.singers[0].flash.get(lane)
            if fl and 0 <= now - fl[0] < 0.25:      # acende: um anel na cor do resultado
                k = 1.0 - (now - fl[0]) / 0.25
                pygame.draw.circle(s, _dim(fl[1], 0.3 + 0.7 * k), (44, int(y)), int(size * 0.98), 3)
            dr.draw_icon(s, lane, 44, y, size, col, bright)
            name = dr.LANE_SHORT[lane]
            lab = self.font_small.render(name, True, col)
            s.blit(lab, (84, y - lab.get_height() / 2 - (7 if lane in keys else 0)))
            if lane in keys:
                k = self.font_small.render(f"[{keys[lane]}]", True, MUTED)
                s.blit(k, (84, y - 1))
        clip = s.get_clip(); s.set_clip(area)
        for bt, is_bar in self.song.beats_between(t0, t1):
            x = round(self.x_of(bt, now))
            pygame.draw.line(s, BAR_LINE if is_bar else BEAT_LINE, (x, y_first - rad - 4),
                             (x, y_last + rad + 4), 2 if is_bar else 1)
        v = self.song.voices[self.voice_idx]
        sc = self.singers[0].scorers[self.voice_idx]
        idx = {lane: i for i, lane in enumerate(lanes)}
        for n in v.notes:
            if n.start < t0 - 0.2 or n.start > t1:
                continue
            lane = dr.lane_of(n.midi)
            if lane not in idx:
                continue
            x, y = self.x_of(n.start, now), self._lane_y(idx[lane], nl)
            col = dr.LANE_COLOR[lane]
            acc = sc.note_accuracy(n)
            done = acc is not None and n.start <= tnow
            open_hat = int(round(n.midi)) == dr.OPEN_HAT
            c = (int(x), int(y))
            if done:
                pygame.draw.circle(s, _acc_color(acc), c, rad)
                pygame.draw.circle(s, col, c, rad, 2)
                dt = sc.timing_of(n)
                if dt is not None and abs(dt) > sc.full_window:     # adiantado ◄ / atrasado ►
                    sx = x - rad - 7 if dt < 0 else x + rad + 7
                    d = -1 if dt < 0 else 1
                    pygame.draw.polygon(s, MISS, [(sx + 5 * d, y), (sx - 3 * d, y - 6), (sx - 3 * d, y + 6)])
            elif open_hat:
                pygame.draw.circle(s, BG, c, rad)
                pygame.draw.circle(s, col, c, rad, 3)
            else:
                pygame.draw.circle(s, col, c, rad)
                pygame.draw.circle(s, _mix(col, (255, 255, 255), 0.4), c, rad, 1)
            txt = "o" if open_hat and not done else (n.hand or "")
            if txt and rad >= 9:
                lab = self.font_small.render(txt, True, col if (open_hat and not done) else BG)
                s.blit(lab, (x - lab.get_width() / 2, y - lab.get_height() / 2))
        # suas batidas: marquinha na pista (cinza = peça que não estava escrita)
        for (th, note, matched) in self.singers[0].hits:
            if not t0 - 0.2 <= th <= t1:
                continue
            lane = dr.lane_of(note)
            if lane not in idx:
                continue
            x, y = self.x_of(th, now), self._lane_y(idx[lane], nl)
            col = NOW if matched is not None else WRONG
            pygame.draw.line(s, col, (x, y - rad - 5), (x, y + rad + 5), 2)
        pygame.draw.line(s, NOW, (self.now_x, y_first - rad - 14), (self.now_x, y_last + rad + 8), 2)
        s.set_clip(clip)
        s.set_clip(pygame.Rect(area.left, area.top, area.width, H_FULL))
        # contagem 1 e 2 e…
        bn = self._beat_numbers()
        i0 = bisect_right(self._bn_t, t0) if bn else 0
        yc = y_last + rad + 10
        for bt, lab_ in bn[i0:]:
            if bt > t1:
                break
            col = TEXT if lab_ == "1" else (MUTED if lab_ != "e" else _dim(MUTED, 0.7))
            lab = self.font_small.render(lab_, True, col)
            s.blit(lab, (self.x_of(bt, now) - lab.get_width() / 2, yc))
        s.set_clip(clip)

    # ------------------------------------------------------- painel direito
    def _draw_midi_panel(self, now: float) -> None:
        s = self.screen
        px, top, wdt = self.roll.right + 20, self.roll.top, 190
        sg = self.singers[0]
        tnow = now - self.latency
        v = self.song.voices[self.voice_idx]
        drums = self.instrument == "bateria"
        s.blit(self.font.render(tt("Você tocou"), True, MUTED), (px, top))
        last = getattr(sg, "last_hit", None)
        if last is not None and time.perf_counter() - last[3] < 2.5:
            _th, note, matched, _w = last
            if drums:
                lane = dr.lane_of(note)
                name = dr.LANE_SHORT.get(lane, f"nota {note}")
                col = dr.LANE_COLOR.get(lane, TEXT)
            else:
                name = kb.NAMES[note % 12] + str(note // 12 - 1)
                col = TEXT
            s.blit(self.font_mid.render(name, True, col), (px, top + 22))
            if matched is not None:
                dt = (_th - matched.start) * 1000
                sc = sg.scorers[self.voice_idx]
                if abs(dt) <= sc.full_window * 1000:
                    msg, c = tt("no tempo!"), HIT
                else:
                    msg, c = f"{abs(dt):.0f} ms {'adiantado' if dt < 0 else 'atrasado'}", MISS
            else:
                msg, c = (tt("peça que não estava escrita") if drums else tt("nota que não "
                                                                           "estava escrita")), WRONG
            s.blit(self.font_small.render(msg, True, c), (px, top + 54))
        else:
            s.blit(self.font_mid.render("—", True, MUTED), (px, top + 22))
        # o que vem
        s.blit(self.font.render(tt("Agora / próxima"), True, MUTED), (px, top + 82))
        nxt = [n for n in v.notes if n.start >= tnow - 0.06][:12]
        if nxt:
            t_n = nxt[0].start
            group = [n for n in nxt if abs(n.start - t_n) < 0.02]
            if drums:
                names = []
                for n in group:
                    ln = dr.lane_of(n.midi)
                    if ln and dr.LANE_NAME[ln] not in names:
                        names.append(dr.LANE_NAME[ln])
                txt = " + ".join(nm.replace("Prato de ataque", "Ataque") for nm in names)
                col = dr.LANE_COLOR.get(dr.lane_of(group[0].midi), TEXT)
            else:
                ms = sorted({int(round(n.midi)) for n in group})
                txt = " ".join(kb.NAMES[m % 12] for m in ms)
                col = kb.RIGHT if kb.hand_of(group[0], v) == "D" else kb.LEFT
            lab = self.font_mid.render(txt, True, col)
            if lab.get_width() > wdt + 10:
                lab = self.font.render(txt, True, col)
            s.blit(lab, (px, top + 104))
        y = top + 146
        if drums:
            box = pygame.Rect(px - 12, y, wdt + 24, 156)
            self._drum_lanes()
            dr.draw_kit(s, box, sg.flash, now, self._dl_used)
            y = box.bottom + 10
        else:
            if self.hand_only:
                s.blit(self.font_small.render(
                    tt("só a mão {0} (H)", tt("direita") if self.hand_only == 'D' else tt("esquerda")),
                    True, kb.RIGHT if self.hand_only == "D" else kb.LEFT), (px, y))
                y += 20
            for lab_, col in ((tt("mão direita"), kb.RIGHT), (tt("mão esquerda"), kb.LEFT)):
                pygame.draw.rect(s, col, (px, y + 3, 14, 10), border_radius=3)
                s.blit(self.font_small.render(lab_, True, MUTED), (px + 20, y))
                y += 18
            y += 8
        y = self._draw_mixer(px, y, wdt)
        # entrada
        inp = sg.inp
        name = getattr(inp, "name", "MIDI")
        som = tt("som do OpenJam: ") + ("ligado" if self.local_sound else "desligado")
        s.blit(self.font_small.render(tt("entrada: {0}", name)[:34], True, MUTED),
               (px, self.roll.bottom + 8))
        hint = "Ctrl+S" if getattr(inp, "computer", False) else "S"
        s.blit(self.font_small.render(f"{som} ({hint})", True, MUTED), (px, self.roll.bottom + 26))
        if getattr(inp, "computer", False):
            if drums:
                tip = tt("Z bumbo · X caixa · C chimbal")
            else:
                tip = tt("A W S E D…  ·  Z/X oitava (Dó{0})", inp.base // 12 - 1)
            s.blit(self.font_small.render(tip, True, MUTED), (px, self.roll.bottom + 44))

    def _midi_summary(self, sc) -> str:
        """'batida mediana 12 ms adiantada · 30/32 notas · 3 a mais'."""
        notes = [n for n in sc.voice.notes if n.scored]
        dts = [sc.timing_of(n) for n in notes]
        dts = [d for d in dts if d is not None]
        drums = self.instrument == "bateria"
        if not dts:
            return (tt("nenhuma das batidas foi tocada no tempo") if drums
                    else tt("nenhuma das notas foi tocada no tempo"))
        med = float(np.median(dts)) * 1000
        ms, n, tot = abs(med), len(dts), len(notes)
        if drums:
            out = (tt("batida mediana {0:.0f} ms atrasada · {1}/{2} batidas tocadas", ms, n, tot) if med > 0 else
                   tt("batida mediana {0:.0f} ms adiantada · {1}/{2} batidas tocadas", ms, n, tot))
        else:
            out = (tt("ataque mediano {0:.0f} ms atrasado · {1}/{2} notas tocadas", ms, n, tot) if med > 0 else
                   tt("ataque mediano {0:.0f} ms adiantado · {1}/{2} notas tocadas", ms, n, tot))
        if sc.extra_onsets:
            out += tt(" · {0} a mais", len(sc.extra_onsets))
        return out
