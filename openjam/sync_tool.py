#!/usr/bin/env python3
"""Sincroniza as faixas do Moises com uma partitura (Guitar Pro, MIDI, MusicXML,
MuseScore) e uma letra .lrc — e grava tudo junto, pronto para o OpenJam.

    python ferramentas/sincronizar.py                       # abre a janela: arraste os arquivos
    python ferramentas/sincronizar.py musica.zip musica.gp5 letra.lrc
    python ferramentas/sincronizar.py musica.zip musica.gp5 letra.lrc --auto   # sem janela

Na janela:
  1. arraste o zip (ou a pasta) das faixas, a partitura e a letra — em qualquer ordem;
  2. a sincronia é feita sozinha; ESPAÇO toca as faixas com a "guia" (as notas da
     partitura em som de corda) por cima: se a guia cai junto com a gravação, está certo;
  3. se algum trecho escorregar, arraste a linha amarela do compasso até o ataque certo
     na onda; [ ] desloca a partitura toda, , . desloca a letra;
  4. Ctrl+S grava: a partitura e a sincronia vão para dentro do zip/pasta
     (openjam.toml) e a letra para o lado dela, com o deslocamento.

O que o OpenJam faz com isso: ao abrir a música, as notas, os compassos e a tablatura
seguem a gravação — inclusive quando o andamento varia.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np  # noqa: E402

from . import sincronia as S  # noqa: E402
from .i18n import decimal_mark, tt  # noqa: E402

BG = (18, 20, 28)
PANEL = (28, 31, 43)
PANEL_HI = (40, 44, 60)
GRID = (44, 49, 67)
TEXT = (225, 228, 240)
MUTED = (130, 136, 160)
JAM = (240, 192, 32)
JAM_DIM = (120, 98, 30)
GOOD = (80, 220, 120)
WARN = (255, 200, 70)
BAD = (255, 130, 70)
WAVE = (96, 140, 200)
NOTE = (120, 200, 255)
LYR = (200, 150, 255)
CONF_COL = {"alta": GOOD, "média": WARN, "baixa": BAD}

HELP = [
    "ESPAÇO tocar/pausar · clique: ir para · roda: rolar · Ctrl+roda ou + −: zoom · Z: visão geral"
    " · G guia · R só a faixa de referência · M metrônomo · TAB trilha",
    "compassos: arraste a linha amarela NA ONDA até o ataque certo (clique fixa, botão direito"
    " solta) · [ ] partitura ±10 ms · notas: clique seleciona, arraste move, borda muda o"
    " tamanho, DEL apaga",
    "letra: arraste o bloco — ele e os seguintes se movem (os anteriores ficam) · arraste a borda"
    " direita: muda onde a linha acaba · , . a letra toda ±50 ms · A · Ctrl+Z · Ctrl+S · ESC",
    "dueto: 1 Cantor 1 · 2 Cantor 2 · 3 juntos · 0 apaga — clique na faixa CANTORES embaixo de"
    " uma linha da letra (marca até a próxima linha) ou arraste para marcar um trecho",
]


# ------------------------------------------------------------ seletor de arquivo
_TK = r"""
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw()
pats = sys.argv[3].split()
p = filedialog.askopenfilename(title=sys.argv[1], initialdir=sys.argv[2],
    filetypes=[(sys.argv[1], " ".join(pats)), ("Todos", "*")])
print(p or "")
"""


def pick_file(title: str, exts: tuple, start: str) -> str | None:
    pats = " ".join(f"*{e} *{e.upper()}" for e in exts)
    cmds = []
    if shutil.which("zenity"):
        cmds.append(["zenity", "--file-selection", f"--title={title}",
                     f"--filename={start.rstrip('/')}/", f"--file-filter={title} | {pats}",
                     "--file-filter=Todos | *"])
    if shutil.which("kdialog"):
        cmds.append(["kdialog", "--title", title, "--getopenfilename", start, f"{title} ({pats})"])
    cmds.append([sys.executable, "-c", _TK, title, start, pats])
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired):
            continue
        out = r.stdout.strip()
        if r.returncode == 0 and out:
            return out.splitlines()[-1]
        if r.returncode in (0, 1):
            return None
    return None


# ------------------------------------------------------------------- janela
class Tool:
    LANES = (("régua", 26), ("Gravação", 120), ("Partitura", 160), ("Letra", 60),
             ("Cantores", 30))

    def __init__(self, paths=(), headless: bool = False, audio: bool = True,
                 size=(1280, 760), embedded: bool = False):
        import pygame
        from . import ui as _ui
        global ui
        ui = _ui                        # só aqui: `ui` precisa do pygame
        self.pg = pygame
        pygame.init()
        self.W, self.H = size
        self.embedded = embedded        # aberta pelo Modo Professor: não encerra o pygame
        if headless:
            self.screen = pygame.Surface(size)
        elif embedded and pygame.display.get_surface() is not None:
            self.screen = pygame.display.get_surface()         # a mesma janela (tela cheia ou não)
            pygame.display.set_caption(tt("OpenJam — sincronizar faixas, partitura e letra"))
        else:
            self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            pygame.display.set_caption(tt("OpenJam — sincronizar faixas, partitura e letra"))
            try:
                from .app import set_window_icon
                set_window_icon()
            except Exception:
                pass
        f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
        self.font = pygame.font.Font(f, 15)
        self.small = pygame.font.Font(f, 12)
        self.mid = pygame.font.Font(f, 19)
        self.big = pygame.font.Font(f, 24)
        from .engine import AudioEngine
        self.engine = AudioEngine(S.SR, backend="sounddevice" if audio else "null")
        self.P = S.Projeto()
        self.view_t0 = 0.0
        self.pps = 70.0             # pixels por segundo
        self.voice = 0
        self.ref_stem: int | None = None
        self.guide_on = True
        self.solo_ref = False
        self.click_on = False
        self.brush = 1              # dueto: 1, 2, 3 (juntos) ou 0 (apaga)
        self.paint_preview = None
        self.sel = None             # nota selecionada (identidade no arquivo)
        self._note_rects: list = [] # (retângulo, nota) desenhados na faixa da partitura
        self.msg, self.msg_col, self.msg_until = (
            tt("Arraste para cá o zip (ou a pasta) das faixas, a partitura e a letra."), TEXT, 0.0)
        self.busy: str | None = None
        self._done: list = []
        self._drops: list[str] = []
        self.drag = None
        self.env: dict[str, np.ndarray] = {}
        self.guide_key = None
        self.guide_due = 0.0
        self.esc_at = 0.0
        self.slots: dict[str, "pygame.Rect"] = {}
        self.running = True
        self.hits = ui.Hits()           # botões de cima, no Modo Professor
        self.closed = False             # fecharam a janela (e não ESC)
        if paths:
            self.add_paths(list(paths))

    # -------------------------------------------------------------- tarefas
    def notify(self, text: str, col=TEXT, secs: float = 6.0):
        self.msg, self.msg_col, self.msg_until = text, col, time.time() + secs

    def run_bg(self, fn, done=None):
        if self.busy:
            self.notify(tt("Espere terminar o que está sendo feito…"), WARN, 2)
            return

        def work():
            try:
                res, err = fn(), None
            except Exception as e:     # noqa: BLE001 — a mensagem vai para a tela
                res, err = None, e
            self._done.append((done, res, err))
        self.busy = tt("Trabalhando…")
        threading.Thread(target=work, daemon=True).start()

    def progress(self, text: str):
        self.busy = text

    def poll(self):
        while self._done:
            done, res, err = self._done.pop(0)
            self.busy = None
            if err is not None:
                self.notify(tt("Erro: {0}", err), BAD, 12)
                import traceback
                traceback.print_exception(err)
            elif done:
                done(res)

    def wait(self, timeout: float = 600):
        t0 = time.time()
        while (self.busy or self._done) and time.time() - t0 < timeout:
            time.sleep(0.02)
            self.poll()

    # ---------------------------------------------------------------- arquivos
    def add_paths(self, paths: list[str]):
        order = {"faixas": 0, "partitura": 1, "letra": 2}
        paths = sorted(paths, key=lambda p: order.get(S.classify(p), 9))
        P = self.P

        def job():
            kinds = []
            for p in paths:
                kinds.append(P.add(p, self.progress))
            report = []
            if P.stems and P.score and P.auto is None:
                r = P.sync_score(self.progress)
                report.append(("score", r))
            if P.stems and P.lyrics_raw and ("letra" in kinds or
                                             ("faixas" in kinds and P.lyrics_src)):
                report.append(("lyrics", P.sync_lyrics(self.progress)))
            return kinds, report

        def done(res):
            kinds, report = res
            if "faixas" in kinds:
                self._load_audio()
                self.view_t0 = 0.0
            if "partitura" in kinds or "faixas" in kinds:
                self._pick_voice()
            self.guide_key = None
            self._summary(report)
        self.run_bg(job, done)

    def _summary(self, report):
        P = self.P
        parts, col = [], GOOD
        for kind, r in report:
            if kind == "score":
                parts.append(tt("Partitura: ") + r.describe())
                parts += [n for n in r.notes if "gravação" in n]   # trechos pulados
                if r.confidence == "baixa":
                    parts.append(tt("confira ouvindo e corrija arrastando os compassos"))
                col = CONF_COL[r.confidence]
            elif kind == "lyrics":
                a = r
                if a is None:
                    parts.append(tt("Letra: não deu para encaixar sozinho (sem faixa de voz?)"))
                else:
                    parts.append(tt("Letra: {0} (confiança {1})", a.describe(), tt(a.confidence)))
                    if a.confidence != "alta" and col == GOOD:
                        col = CONF_COL[a.confidence]
        if not parts:
            missing = [n for n, ok in ((tt("as faixas"), P.stems), (tt("a partitura"), P.score),
                                       (tt("a letra"), P.lyrics_raw)) if not ok]
            parts.append(tt("Falta ") + " e ".join(missing) + "." if missing else tt("Pronto."))
        if P.score and P.stems and P.auto is not None and P.result is None:
            parts.append(tt("Sincronia já salva no pacote (A refaz)"))
        self.notify(" · ".join(parts) + tt("  —  ESPAÇO para ouvir"), col, 25)

    def _load_audio(self):
        from .engine import Track
        eng = self.engine
        eng.pause()
        with eng._lock:
            eng.tracks = []
        self.env = {}
        for st in self.P.stems:
            x = S._place(self.P.audio[st.path], st.offset)
            eng.add(Track(st.name, x, st.gain, kind=st.kind))
            hop = S.SR // 200
            n = len(x) // hop
            self.env[st.path] = np.abs(x[: n * hop]).reshape(n, hop).max(axis=1)
        eng.seek(0)
        self.apply_mix()

    def _pick_voice(self):
        """Trilha mostrada: a 1ª com faixa correspondente (guitarra de preferência)."""
        P = self.P
        if not P.score:
            self.ref_stem = self._default_ref()
            return
        groups = S.pair_groups(P.score.voices, P.stems) if P.stems else []
        for g in groups:
            if g.label == "guitarra":
                self.voice = g.voices[0]
                break
        else:
            self.voice = groups[0].voices[0] if groups else 0
        self.voice = min(self.voice, len(P.score.voices) - 1)
        self._ref_for_voice()

    def _default_ref(self):
        for i, st in enumerate(self.P.stems):
            if S.stem_category(st) not in ("bateria", "metronomo"):
                return i
        return 0 if self.P.stems else None

    def _ref_for_voice(self):
        P = self.P
        self.ref_stem = self._default_ref()
        if P.score and P.stems:
            for g in S.pair_groups(P.score.voices, P.stems):
                if self.voice in g.voices:
                    self.ref_stem = g.stems[0]
                    break
        self.apply_mix()

    # ----------------------------------------------------------------- áudio
    def apply_mix(self):
        for i, tr in enumerate(self.engine.tracks):
            if tr.kind == "guia":
                tr.gain = 1.0 if self.guide_on else 0.0
            elif tr.kind == "metronomo":
                tr.gain = 0.7 if self.click_on else 0.0
            elif self.solo_ref:
                tr.gain = 1.0 if i == self.ref_stem else 0.0
            else:
                tr.gain = 0.75

    def refresh_guide(self, force: bool = False):
        """Refaz a guia (notas da trilha escolhida em som de corda, já no tempo da
        gravação) quando o mapa muda — com um pequeno atraso para não pesar ao arrastar."""
        P = self.P
        tm = P.timemap
        key = (id(P.score), self.voice, tuple(map(tuple, P.pins)), id(P.auto))
        if tm is None or not P.stems or key == self.guide_key:
            return
        if not force and time.time() < self.guide_due:
            return
        self.guide_key = key
        from .engine import Track
        from openjam.guitar import synth_pluck
        sr = S.SR
        n = int((self.engine.duration or 1) * sr)
        out = np.zeros(n, np.float32)
        cache: dict = {}
        v = P.score.voices[self.voice]
        starts = np.asarray(tm(np.array([nt.start for nt in v.notes])))
        for nt, t in zip(v.notes, starts):
            m = int(round(nt.midi))
            if m not in cache:
                cache[m] = synth_pluck(m, 0.35, sr, amp=0.22, decay=0.4, click=0.3)
            x = cache[m]
            i = int(round(t * sr))
            if 0 <= i < n:
                seg = x[: n - i]
                out[i:i + len(seg)] += seg
        np.clip(out, -1, 1, out=out)
        self.engine.remove_kind("guia")
        self.engine.add(Track("Guia", out, 1.0, kind="guia"))
        self.apply_mix()

    def map_changed(self):
        self.guide_due = time.time() + 0.25

    # ------------------------------------------------------------- geometria
    def x_of(self, t):
        return 20 + (np.asarray(t) - self.view_t0) * self.pps

    def t_of(self, x):
        return self.view_t0 + (x - 20) / self.pps

    def lanes(self):
        y = 150
        out = {}
        ruler, gaps = self.LANES[0][1], 6 * (len(self.LANES) - 1)
        h_total = self.H - 150 - 82 - ruler - gaps          # embaixo ficam 4 linhas de ajuda
        k = max(0.6, h_total / sum(h for _, h in self.LANES[1:]))
        for name, h in self.LANES:
            hh = h if name == "régua" else int(h * k)
            out[name] = self.pg.Rect(20, y, self.W - 40, hh)
            y += hh + 6
        return out

    def song_len(self) -> float:
        return max(1.0, self.engine.duration)

    def downbeats(self):
        """[(tempo na partitura, tempo na gravação, nº do compasso)]."""
        P = self.P
        tm = P.timemap
        if tm is None:
            return []
        ds = [t for t, d in P.score.beats if d]
        if not ds:
            return []
        at = np.asarray(tm(np.array(ds)))
        return [(s, float(a), i + 1) for i, (s, a) in enumerate(zip(ds, at))]

    # -------------------------------------------------------------- desenho
    def draw(self):
        pg, s = self.pg, self.screen
        s.fill(BG)
        self._draw_slots()
        self._draw_status()
        L = self.lanes()
        for name, r in L.items():
            pg.draw.rect(s, PANEL, r, border_radius=4)
        self._draw_ruler(L["régua"])
        self._draw_wave(L["Gravação"])
        self._draw_score(L["Partitura"])
        self._draw_lyrics(L["Letra"])
        self._draw_singers(L["Cantores"])
        self._draw_bars(L)
        now = self.engine.now()
        x = float(self.x_of(now))
        top, bot = L["régua"].top, L["Cantores"].bottom
        if 20 <= x <= self.W - 20:
            pg.draw.line(s, (255, 255, 255), (x, top), (x, bot), 2)
        for i, line in enumerate(HELP):
            s.blit(self.small.render(tt(line), True, MUTED), (20, self.H - 75 + 17 * i))
        if self.busy:
            box = pg.Rect(0, 0, 520, 70)
            box.center = (self.W // 2, self.H // 2)
            pg.draw.rect(s, PANEL_HI, box, border_radius=8)
            pg.draw.rect(s, JAM, box, 2, border_radius=8)
            dots = "." * (int(time.time() * 3) % 4)
            t = self.mid.render(self.busy.rstrip("…") + dots, True, TEXT)
            s.blit(t, t.get_rect(center=box.center))

    def _draw_slots(self):
        pg, s, P = self.pg, self.screen, self.P
        s.blit(self.big.render(tt("Sincronizar"), True, JAM), (20, 12))
        s.blit(self.font.render(tt("faixas do Moises · partitura · letra"), True, MUTED),
               (20 + self.big.size(tt("Sincronizar"))[0] + 20, 19))
        self.hits.clear()
        if self.embedded:                       # Modo Professor: também dá para usar só o mouse
            x = self.W - 20
            for lab, key_, what in ((tt("Voltar"), "ESC", "voltar"), (tt("Gravar"), "Ctrl+S", "gravar"),
                                    (tt("Parar") if self.engine.running else tt("Ouvir"), tt("ESPAÇO"),
                                     "ouvir")):
                if what != "voltar" and not P.stems:
                    continue
                bw = ui.button_width(lab, key_, 14)
                x -= bw
                ui.button(s, self.hits, (x, 10, bw, 34), lab, what, key_, primary=what == "gravar" and
                          P.dirty, size=14)
                x -= 10
        w = (self.W - 40 - 20) // 3
        st_desc = ""
        if P.stems:
            names = ", ".join(tt(st.name) for st in P.stems)
            st_desc = tt("{0} · pulso: {1}", names, tt(P.grid))
        sc_desc = ""
        if P.score:
            sc_desc = tt("{0} trilhas · trilha: {1}", len(P.score.voices), tt(P.score.voices[self.voice].name))
        ly_desc = ""
        if P.lyrics_raw:
            ly_desc = tt("{0} linhas · deslocamento {1:+d} ms", len(P.lyrics_raw), P.lyric_offset_ms)
        items = [
            ("faixas", tt("Faixas").upper(), P.title if P.stems else "", st_desc,
             tt("zip ou pasta do Moises")),
            ("partitura", tt("Partitura").upper(), os.path.basename(P.score_path or ""), sc_desc,
             tt(".gp5 .gpx .gp .mid .musicxml .mxl .mscz")),
            ("letra", tt("Letra").upper(), os.path.basename(P.lyrics_src or "") or
             (tt("do pacote") if P.lyrics_raw else ""), ly_desc, tt(".lrc (ou YAML/JSON do "
                                                                "LRCLIB)")),
        ]
        self.slots = {}
        for k, (key, label, name, desc, hint) in enumerate(items):
            r = pg.Rect(20 + k * (w + 10), 52, w, 62)
            self.slots[key] = r
            ok = bool(name)
            pg.draw.rect(s, PANEL_HI if ok else PANEL, r, border_radius=6)
            pg.draw.rect(s, GOOD if ok else GRID, r, 1, border_radius=6)
            s.blit(self.small.render(label + ("  ✔" if ok else ""), True, GOOD if ok else MUTED),
                   (r.x + 10, r.y + 6))
            if ok:
                self._blit_fit(self.font.render(name, True, TEXT), (r.x + 10, r.y + 22), w - 20)
                self._blit_fit(self.small.render(desc, True, MUTED), (r.x + 10, r.y + 42), w - 20)
            else:
                s.blit(self.font.render(tt("arraste aqui ou clique"), True, MUTED), (r.x + 10, r.y + 22))
                s.blit(self.small.render(hint, True, GRID), (r.x + 10, r.y + 42))

    def _blit_fit(self, surf, pos, maxw):
        if surf.get_width() > maxw:
            surf = surf.subsurface((0, 0, maxw, surf.get_height()))
        self.screen.blit(surf, pos)

    def _draw_status(self):
        col = self.msg_col if time.time() < self.msg_until or self.msg_until == 0 else MUTED
        text = self.msg
        if self.P.dirty and time.time() >= self.msg_until and self.msg_until:
            text, col = tt("Mudanças não salvas — Ctrl+S grava"), WARN
        f = self.font if self.font.size(text)[0] <= self.W - 40 else self.small
        s = f.render(ui.fit(text, f, self.W - 40), True, col)
        self.screen.blit(s, (20, 131 - s.get_height() // 2))

    def _draw_ruler(self, r):
        pg, s = self.pg, self.screen
        t0, t1 = self.view_t0, self.t_of(r.right)
        step = next(x for x in (0.5, 1, 2, 5, 10, 15, 30, 60, 120) if x * self.pps >= 60)
        t = np.ceil(t0 / step) * step
        while t <= t1:
            x = float(self.x_of(t))
            pg.draw.line(s, GRID, (x, r.bottom - 8), (x, r.bottom))
            lbl = f"{int(t // 60)}:{t % 60:04.1f}" if step < 1 else f"{int(t // 60)}:{int(t % 60):02d}"
            s.blit(self.small.render(lbl, True, MUTED), (x + 3, r.y + 2))
            t += step
        if self.P.beats and self.pps >= 25:
            for bt, down in self.P.beats:
                if t0 <= bt <= t1:
                    x = float(self.x_of(bt))
                    pg.draw.line(s, (90, 96, 120) if down else (60, 64, 84),
                                 (x, r.bottom - (12 if down else 6)), (x, r.bottom))

    def _draw_wave(self, r):
        pg, s, P = self.pg, self.screen, self.P
        name = ""
        if self.ref_stem is not None and P.stems:
            st = P.stems[self.ref_stem]
            name = tt(st.name)
            env = self.env.get(st.path)
            if env is not None and len(env):
                xs = np.arange(r.left, r.right)
                ta = self.t_of(xs)
                tb = self.t_of(xs + 1)
                ia = np.clip((ta * 200).astype(int), 0, len(env))
                ib = np.clip(np.maximum((tb * 200).astype(int), ia + 1), 0, len(env))
                peak = float(np.percentile(env, 99.5)) or 1.0
                mid = r.centery
                for x, a, b in zip(xs, ia, ib):
                    if a >= len(env):
                        break
                    v = float(env[a:b].max()) / peak
                    h = min(r.height / 2 - 4, v * (r.height / 2 - 4))
                    if h >= 1:
                        pg.draw.line(s, WAVE, (x, mid - h), (x, mid + h))
        lbl = tt("GRAVAÇÃO") + (f" · {name}" + (tt("  (só ela tocando — R)") if self.solo_ref else "")
                            if name else "")
        s.blit(self.small.render(lbl, True, MUTED), (r.x + 6, r.y + 4))

    def _draw_score(self, r):
        pg, s, P = self.pg, self.screen, self.P
        tm = P.timemap
        if P.score is None or tm is None:
            hint = (tt("arraste a partitura") if P.score is None else
                    tt("arraste as faixas") if not P.stems else tt("A para sincronizar"))
            t = self.mid.render(hint, True, GRID)
            s.blit(t, t.get_rect(center=r.center))
            s.blit(self.small.render("PARTITURA", True, MUTED), (r.x + 6, r.y + 4))
            return
        v = P.score.voices[self.voice]
        ps = [n.midi for n in v.notes] or [60]
        lo, hi = min(ps) - 1, max(ps) + 1
        span = max(12, hi - lo)
        t0, t1 = self.view_t0 - 1, self.t_of(r.right) + 1
        notes = [n for n in v.notes]
        self._note_rects = []
        if notes:
            st = np.asarray(tm(np.array([n.start for n in notes])))
            en = np.asarray(tm(np.array([n.end for n in notes])))
            for n, a, b in zip(notes, st, en):
                if b < t0 or a > t1:
                    continue
                y = r.bottom - 8 - (n.midi - lo) / span * (r.height - 26)
                x0, x1 = float(self.x_of(a)), float(self.x_of(b))
                x0c, x1c = max(r.left, x0), min(r.right, max(x0 + 3, x1))
                if x1c <= x0c:
                    continue
                rect = pg.Rect(x0c, y - 4, x1c - x0c, 7)
                self._note_rects.append((rect, n))
                pg.draw.rect(s, NOTE if n.scored else (70, 110, 150), rect, border_radius=3)
                if getattr(n, "_orig", None) == self.sel and self.sel is not None:
                    pg.draw.rect(s, (255, 255, 255), rect.inflate(4, 4), 2, border_radius=4)
                elif getattr(n, "_orig", None) in P.note_edits:   # nota corrigida
                    pg.draw.rect(s, JAM, rect.inflate(2, 2), 1, border_radius=4)
                if r.left <= x0 <= r.right:
                    pg.draw.line(s, (255, 255, 255), (x0, y - 6), (x0, y + 5), 2)
                    if n.fret is not None and self.pps >= 60:
                        s.blit(self.small.render(str(n.fret), True, TEXT), (x0 + 3, y - 19))
        lbl = tt("PARTITURA · {0} ({1})", tt(v.name), tt(v.instrument))
        if P.result:
            lbl += tt(" · confiança {0}", tt(P.result.confidence))
        if P.pins:
            lbl += tt(" · {0} compasso(s) corrigido(s)", len(P.pins))
        if P.note_edits:
            lbl += tt(" · {0} nota(s) corrigida(s)", len(P.note_edits))
        s.blit(self.small.render(lbl, True, MUTED), (r.x + 6, r.y + 4))

    def _draw_lyrics(self, r):
        pg, s, P = self.pg, self.screen, self.P
        s.blit(self.small.render(tt("LETRA · {0:+d} ms", P.lyric_offset_ms) if P.lyrics_raw else "LETRA",
                                 True, MUTED), (r.x + 6, r.y + 4))
        if not P.lyrics_raw:
            return
        t0, t1 = self.view_t0, self.t_of(r.right)
        frm = self.drag[1][0] if self.drag and self.drag[0] == "line" else None
        sh = P.line_shift
        shown = P.lyric_lines()
        if P.duet:
            from openjam.lyrics import assign_singers
            assign_singers(shown, P.duet)
        for i, ln in enumerate(shown):
            if ln.end < t0 or ln.start > t1:
                continue
            x0, x1 = float(self.x_of(ln.start)), float(self.x_of(ln.end))
            x0c, x1c = max(r.left, x0), min(r.right, x1)
            box = pg.Rect(x0c, r.y + 22, max(2, x1c - x0c), r.height - 28)
            fill = (92, 66, 140) if frm is not None and i >= frm else (60, 46, 90)
            if ln.singer:   # dueto: a linha na cor de quem canta
                c = self.SING_COL[ln.singer]
                fill = tuple(int(0.35 * v + 0.65 * f) for v, f in zip(c, fill))
            pg.draw.rect(s, fill, box, border_radius=4)
            du = P.line_dur[i] if i < len(P.line_dur) else None
            if i < len(sh) and abs(sh[i]) > 1e-6 or du is not None:   # correção própria
                pg.draw.rect(s, LYR, box, 1, border_radius=4)
            if x1 <= r.right:          # alça: arraste para mudar onde a linha acaba
                hot = self.drag and self.drag[0] == "end" and self.drag[1] == i
                pg.draw.line(s, (255, 255, 255) if hot else LYR,
                             (x1 - 2, box.top + 4), (x1 - 2, box.bottom - 4), 3)
            pg.draw.line(s, LYR, (x0, box.top), (x0, box.bottom), 2) if x0 >= r.left else None
            for w in ln.words:
                xw = float(self.x_of(w.start))
                if r.left <= xw <= r.right:
                    pg.draw.line(s, LYR, (xw, box.bottom - 6), (xw, box.bottom))
            if box.width > 20:
                t = self.small.render(ln.text, True, TEXT)
                if t.get_width() > box.width - 6:
                    t = t.subsurface((0, 0, box.width - 6, t.get_height()))
                s.blit(t, (box.x + 4, box.y + 4))

    SING_COL = {1: (90, 170, 255), 2: (255, 110, 170), 3: (250, 210, 80)}

    def _draw_singers(self, r):
        pg, s, P = self.pg, self.screen, self.P
        segs = [tuple(t) for t in P.duet]
        if self.paint_preview:
            a, b = self.paint_preview
            segs = [tuple(t) for t in S.paint_segments([list(t) for t in P.duet], a, b, self.brush)]
        t0, t1 = self.view_t0, self.t_of(r.right)
        for a, b, w in segs:
            if b < t0 or a > t1:
                continue
            x0, x1 = max(r.left, float(self.x_of(a))), min(r.right, float(self.x_of(b)))
            box = pg.Rect(x0, r.y + 3, max(2, x1 - x0), r.height - 6)
            if w == 3:   # juntos: metade de cada cor
                pg.draw.rect(s, self.SING_COL[1], (box.x, box.y, box.w, box.h // 2))
                pg.draw.rect(s, self.SING_COL[2], (box.x, box.y + box.h // 2, box.w, box.h - box.h // 2))
            else:
                pg.draw.rect(s, self.SING_COL[w], box, border_radius=3)
            if box.width > 70:
                t = self.small.render(tt(S.SINGER_NAMES[w]), True, BG)
                s.blit(t, (box.x + 5, box.centery - t.get_height() // 2))
        b = self.brush
        lbl = (tt("Cantores").upper() if P.duet else tt("CANTORES (vocal inteiro para os dois)")) + \
            tt(" · marcar: {0} (1 2 3 0)", tt("apagar") if not b else tt(S.SINGER_NAMES[b]))
        t = self.small.render(lbl, True, MUTED)
        busy = [(float(self.x_of(a)), float(self.x_of(b_))) for a, b_, _ in segs]
        for x in (r.x + 6, r.right - t.get_width() - 6):   # onde não cobre nenhum trecho
            if all(x + t.get_width() < x0 or x > x1 for x0, x1 in busy):
                s.blit(t, (x, r.centery - t.get_height() // 2))
                break

    def _draw_bars(self, L):
        pg, s, P = self.pg, self.screen, self.P
        top, bot = L["Gravação"].top, L["Partitura"].bottom
        pinned = {round(p[0], 6) for p in P.pins}
        t0, t1 = self.view_t0, self.t_of(self.W - 20)
        db = self.downbeats()
        every = max(1, int(60 / max(1e-6, self.pps * self._bar_len(db))))
        for sc, a, num in db:
            if not (t0 <= a <= t1):
                continue
            x = float(self.x_of(a))
            pin = round(sc, 6) in pinned
            drag = self.drag and self.drag[0] == "bar" and abs(self.drag[1] - sc) < 1e-6
            col = JAM if (pin or drag) else JAM_DIM
            pg.draw.line(s, col, (x, top), (x, bot), 2 if (pin or drag) else 1)
            if pin or drag:
                pg.draw.circle(s, JAM, (int(x), top + 6), 5)
            if num % every == 0 or pin:
                s.blit(self.small.render(str(num), True, col), (x + 3, L["Partitura"].top + 18))

    def _bar_len(self, db) -> float:
        if len(db) < 2:
            return 2.0
        return float(np.median(np.diff([a for _, a, _ in db])))

    # ------------------------------------------------------------- controles
    def handle(self, ev):
        pg = self.pg
        if ev.type == pg.QUIT:
            self.running = False
            self.closed = True
        elif ev.type == getattr(pg, "DROPFILE", -1):
            self._drops.append(ev.file)
        elif ev.type == pg.VIDEORESIZE and not self.embedded:
            self.W, self.H = max(900, ev.w), max(600, ev.h)
            self.screen = pg.display.set_mode((self.W, self.H), pg.RESIZABLE)
        elif ev.type == pg.KEYDOWN:
            self.key(ev.key, ev.mod)
        elif ev.type == pg.MOUSEWHEEL:
            mods = pg.key.get_mods()
            mx = pg.mouse.get_pos()[0]
            if mods & pg.KMOD_CTRL:
                self.zoom(1.25 ** ev.y, mx)
            else:
                self.view_t0 = max(-2.0, self.view_t0 - (ev.y or -ev.x) * 120 / self.pps)
        elif ev.type == pg.MOUSEBUTTONDOWN and ev.button in (1, 3):
            self.mouse_down(ev.pos, ev.button)
        elif ev.type == pg.MOUSEMOTION and self.drag:
            self.mouse_move(ev.pos)
        elif ev.type == pg.MOUSEBUTTONUP and ev.button == 1 and self.drag:
            self.mouse_up(ev.pos)

    def zoom(self, k: float, mx: float | None = None):
        mx = self.W / 2 if mx is None else mx
        t = self.t_of(mx)
        self.pps = float(np.clip(self.pps * k, 2.0, 800.0))
        self.view_t0 = t - (mx - 20) / self.pps

    def fit_all(self):
        self.pps = max(2.0, (self.W - 40) / self.song_len())
        self.view_t0 = 0.0

    def key(self, k, mod):
        pg, P = self.pg, self.P
        ctrl, shift = mod & pg.KMOD_CTRL, mod & pg.KMOD_SHIFT
        if k == pg.K_ESCAPE:
            if P.dirty and time.time() - self.esc_at > 3:
                self.esc_at = time.time()
                self.notify(tt("Há mudanças não salvas: Ctrl+S grava; ESC de novo sai sem "
                               "gravar."),
                            WARN, 3)
            else:
                self.running = False
        elif k == pg.K_s and ctrl:
            self.save()
        elif k == pg.K_z and ctrl:
            if P.undo():
                self.map_changed(); self.notify(tt("Desfeito"), MUTED, 2)
        elif k == pg.K_o and ctrl:
            self.browse("faixas")
        elif k in (pg.K_DELETE, pg.K_BACKSPACE) and self.sel is not None and P.score:
            n = next((n for n in P.score.voices[self.voice].notes
                      if getattr(n, "_orig", None) == self.sel), None)
            if n is not None:
                P.edit_note(n, delete=True)
                self.sel = None
                self.map_changed()
                self.notify(tt("Nota apagada (Ctrl+Z desfaz)"), MUTED, 3)
        elif k == pg.K_SPACE:
            if self.engine.running:
                self.engine.pause()
            else:
                self.refresh_guide(force=True)
                self.engine.play()
        elif k in (pg.K_LEFT, pg.K_RIGHT):
            d = (10 if shift else 2) * (1 if k == pg.K_RIGHT else -1)
            self.seek(self.engine.now() + d)
        elif k == pg.K_HOME:
            self.seek(0)
        elif k in (pg.K_PLUS, pg.K_EQUALS, pg.K_KP_PLUS):
            self.zoom(1.5)
        elif k in (pg.K_MINUS, pg.K_KP_MINUS):
            self.zoom(1 / 1.5)
        elif k == pg.K_z:
            if self.pps * self.song_len() > self.W:
                self._detail = (self.pps, self.view_t0)
                self.fit_all()
            else:
                pps, _ = getattr(self, "_detail", (70.0, 0))
                self.pps = pps
                self.view_t0 = max(0, self.engine.now() - (self.W / 3) / self.pps)
        elif k in (pg.K_LEFTBRACKET, pg.K_RIGHTBRACKET):
            if P.auto is None:
                return
            d = (0.1 if shift else 0.01) * (1 if k == pg.K_RIGHTBRACKET else -1)
            P.nudge_score(d); self.map_changed()
            self.notify(tt("Partitura {0} {1:.0f} ms", tt("mais tarde") if d > 0 else tt("mais cedo"), abs(d) * 1000),
                        MUTED, 2)
        elif k in (pg.K_COMMA, pg.K_PERIOD):
            if not P.lyrics_raw:
                return
            ms = (500 if shift else 50) * (1 if k == pg.K_PERIOD else -1)
            P.nudge_lyrics(ms)
            self.notify(tt("Letra {0} {1} ms (deslocamento {2:+d} ms)", tt("mais tarde") if ms > 0 else tt("mais cedo"), abs(ms), P.lyric_offset_ms), MUTED, 2)
        elif k == pg.K_a:
            self.redo_auto()
        elif k == pg.K_g:
            self.guide_on = not self.guide_on; self.apply_mix()
            self.notify(tt("Guia da partitura ") + (tt("ligada") if self.guide_on else tt("desligada")), MUTED, 2)
        elif k == pg.K_r:
            self.solo_ref = not self.solo_ref; self.apply_mix()
        elif k == pg.K_m:
            self.click_on = not self.click_on; self.apply_mix()
            self.notify(tt("Metrônomo ") + (tt("ligado") if self.click_on else tt("desligado")), MUTED, 2)
        elif k in (pg.K_1, pg.K_2, pg.K_3, pg.K_0, pg.K_KP1, pg.K_KP2, pg.K_KP3, pg.K_KP0):
            self.brush = {pg.K_1: 1, pg.K_2: 2, pg.K_3: 3, pg.K_0: 0, pg.K_KP1: 1,
                          pg.K_KP2: 2, pg.K_KP3: 3, pg.K_KP0: 0}[k]
            self.notify(tt("Marcar: ") + (tt("apagar") if not self.brush else tt(S.SINGER_NAMES[self.brush]))
                        + tt(" — clique na faixa CANTORES embaixo de uma linha, ou arraste"), MUTED, 4)
        elif k == pg.K_TAB and P.score:
            self.voice = (self.voice + (-1 if shift else 1)) % len(P.score.voices)
            self._ref_for_voice(); self.map_changed()

    def seek(self, t: float):
        t = max(0.0, min(self.song_len(), t))
        self.engine.seek(t)
        vis = (self.W - 40) / self.pps
        if not (self.view_t0 <= t <= self.view_t0 + vis):
            self.view_t0 = max(-1.0, t - vis / 3)

    def redo_auto(self):
        P = self.P

        def job():
            rep = []
            if P.stems and P.score:
                rep.append(("score", P.sync_score(self.progress)))
            if P.stems and P.lyrics_raw:
                rep.append(("lyrics", P.sync_lyrics(self.progress)))
            return rep

        def done(rep):
            self.guide_key = None
            self._summary(rep)
        self.run_bg(job, done)

    def save(self):
        P = self.P
        if not P.stems:
            self.notify(tt("Arraste primeiro as faixas."), WARN); return
        self.engine.pause()
        self.run_bg(lambda: (self.progress(tt("Gravando…")), P.save())[1],
                    lambda done: self.notify(tt("Salvo: ") + "; ".join(done or [tt("nada a gravar")])
                                             + tt(". Pode abrir a música no OpenJam."), GOOD, 12))

    def browse(self, slot: str):
        exts = {"faixas": (".zip",), "partitura": S.SCORE_EXTS, "letra": S.LYRIC_EXTS}[slot]
        title = {"faixas": tt("Faixas (zip do Moises)"), "partitura": tt("Partitura"),
                 "letra": tt("Letra sincronizada")}[slot]
        start = os.path.dirname(self.P.stems_path or "") or os.path.expanduser("~/Downloads")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        from . import display
        with display.windowed():
            p = pick_file(title, exts, start)
        if p:
            self.add_paths([p])

    def _hit_bar(self, x: float):
        best, bd = None, 7.0
        for sc, a, _ in self.downbeats():
            d = abs(float(self.x_of(a)) - x)
            if d < bd:
                best, bd = sc, d
        return best

    def mouse_down(self, pos, button):
        x, y = pos
        what = self.hits.at(pos)
        if what:
            pg = self.pg
            self.key(*{"voltar": (pg.K_ESCAPE, 0), "gravar": (pg.K_s, pg.KMOD_CTRL),
                       "ouvir": (pg.K_SPACE, 0)}[what])
            return
        for key, r in self.slots.items():
            if r.collidepoint(pos):
                if button == 1 and not self.busy:
                    self.browse(key)
                return
        L = self.lanes()
        if L["Partitura"].collidepoint(pos) and button == 1:
            hit = self._hit_note(pos)
            if hit is not None:
                n, edge = hit
                self.sel = n._orig
                tm = self.P.timemap
                self.P._remember()
                self.drag = ("nend" if edge else "nmove",
                             (n, float(tm(n.start)), n.end - n.start), x, False)
                return
            self.sel = None
        if L["régua"].top <= y <= L["Gravação"].bottom:
            sc = self._hit_bar(x)
            if sc is not None:
                if button == 3:
                    if self.P.unpin(sc):
                        self.map_changed(); self.notify(tt("Correção removida"), MUTED, 2)
                    return
                self.P._remember()
                self.drag = ("bar", sc, x, False)
                return
        if button != 1:
            return
        if L["Cantores"].collidepoint(pos):
            if self.P.vocal_stem() is None:
                self.notify(tt("Não há faixa de voz para dividir entre cantores."), WARN, 3)
                return
            self.P._remember()
            self.drag = ("paint", self.t_of(x), x, False)
            return
        if L["Letra"].collidepoint(pos) and self.P.lyrics_raw:
            self.P._remember()
            # a linha sob o mouse (ou a próxima, num espaço vazio) e as seguintes; as
            # anteriores nunca mexem. A letra inteira: , e .
            e = self._hit_end(x)
            if e is not None:        # borda direita: onde a linha acaba
                self.drag = ("end", e, x, False)
                return
            k = self._hit_line(x)
            if k is not None:
                self.drag = ("line", (k, list(self.P.line_shift)), x, False)
            return
        if L["régua"].top <= y <= L["Cantores"].bottom:
            self.seek(self.t_of(x))

    def _hit_note(self, pos):
        """(nota, na borda direita?) sob o mouse na faixa da partitura."""
        x, y = pos
        for rect, n in reversed(self._note_rects):
            if rect.inflate(2, 8).collidepoint(pos):
                return n, rect.right - x <= 5 and rect.width >= 10
        return None

    def _hit_end(self, x: float):
        """Linha cuja borda direita está sob o x (± 6 px)."""
        best, bd = None, 6.0
        for i, ln in enumerate(self.P.lyric_lines()):
            d = abs(float(self.x_of(ln.end)) - x)
            if d <= bd:
                best, bd = i, d
        return best

    def _hit_line(self, x: float):
        """Linha da letra sob o x; num espaço vazio, a próxima linha (None = depois da
        última)."""
        t = self.t_of(x)
        for i, ln in enumerate(self.P.lyric_lines()):
            if t <= max(ln.end, ln.start + 6 / self.pps):
                return i
        return None

    def mouse_move(self, pos):
        kind, ref, x0, moved = self.drag
        x = pos[0]
        if abs(x - x0) >= 3:
            moved = True
        self.drag = (kind, ref, x0, moved)
        if not moved:
            return
        if kind == "bar":
            self.P.pin(ref, self.t_of(x), remember=False)
            self.map_changed()
        elif kind == "paint":
            self.paint_preview = (self._snap(ref), self._snap(self.t_of(x)))
        elif kind == "end":
            self.P.set_line_end(ref, self.t_of(x))
        elif kind in ("nmove", "nend"):     # só na tela; grava a correção ao soltar
            n, a0, dur = ref
            tm = self.P.timemap
            if kind == "nmove":
                n.start = float(tm.inverse(a0 + (x - x0) / self.pps))
                n.end = n.start + dur
            else:
                n.end = max(n.start + 0.02, float(tm.inverse(self.t_of(x))))
        elif kind == "line":
            k, base = ref
            dt = round((x - x0) / self.pps * 100) / 100
            self.P.shift_lines_from(k, dt, base)
        else:
            dms = int(round((x - x0) / self.pps * 100)) * 10
            self.P.lyric_offset_ms = ref - dms
            self.P.dirty = True

    def _line_span(self, t: float):
        """Trecho de uma linha da letra para o dueto: de um pouco antes dela até um pouco
        antes da próxima (pega a respiração e o fim da frase)."""
        lines = self.P.lyric_lines()
        for i, ln in enumerate(lines):
            nxt = lines[i + 1].start if i + 1 < len(lines) else ln.end + 1.0
            if ln.start - 0.25 <= t < nxt - 0.25:
                return ln.start - 0.25, nxt - 0.25
        return None

    def _snap(self, t: float) -> float:
        """Encosta a borda do trecho no começo de uma linha da letra, se estiver perto."""
        best, bd = t, 10 / self.pps
        for ln in self.P.lyric_lines():
            e = ln.start - 0.25
            if abs(e - t) < bd:
                best, bd = e, abs(e - t)
        return best

    def mouse_up(self, pos):
        kind, ref, x0, moved = self.drag
        self.drag = None
        if kind in ("nmove", "nend"):
            n, a0, dur = ref
            if not moved:
                self.P.history.pop()          # só selecionou
                self.notify(tt("Nota selecionada: arraste para mover, a borda direita muda o "
                               "tamanho, DEL apaga"), MUTED, 4)
                return
            if kind == "nmove":
                self.P.edit_note(n, start=n.start, remember=False)
                dt = float(self.P.timemap(n.start)) - a0
                self.notify(tt("Nota {0:.0f} ms mais {1} (Ctrl+Z desfaz)", abs(dt) * 1000, tt("tarde") if dt > 0 else tt("cedo")), MUTED, 3)
            else:
                self.P.edit_note(n, end=n.end, remember=False)
                self.notify(tt("Tamanho da nota mudado (Ctrl+Z desfaz)"), MUTED, 3)
            self.map_changed()
            return
        if kind == "end":
            if moved:
                ln = self.P.lyric_lines()[ref]
                self.notify(tt("Linha {0} agora dura {1:.2f} s", ref + 1, ln.end - ln.start).replace(".", decimal_mark())
                            + tt(" — as outras não mexeram (Ctrl+Z desfaz)"), MUTED, 4)
            return
        if kind == "paint":
            self.paint_preview = None
            if moved:
                a, b = self._snap(ref), self._snap(self.t_of(pos[0]))
            else:
                span = self._line_span(ref)
                if span is None:
                    return
                a, b = span
            self.P.paint_duet(a, b, self.brush, remember=False)
            who = tt("apagado") if not self.brush else tt(S.SINGER_NAMES[self.brush])
            self.notify(tt("{0}: {1:.1f}–{2:.1f} s · Ctrl+S grava as duas faixas", who, min(a, b), max(a, b))
                        .replace(".", decimal_mark()), MUTED, 4)
            return
        if kind == "bar":
            if not moved:   # clique: fixa o compasso onde está
                self.P.pin(ref, self.P.timemap(ref), remember=False)
                self.notify(tt("Compasso fixado: as correções dos lados não passam dele"), MUTED, 3)
            elif len(self.P.pins) == 1:
                self.notify(tt("Partitura inteira deslocada. Para corrigir só um trecho, "
                               "primeiro clique nos compassos que já estão certos (ficam "
                               "fixos)."), MUTED, 8)
            else:
                self.notify(tt("Trecho corrigido entre os compassos fixos — ouça com ESPAÇO; "
                               "botão direito solta o compasso"), MUTED, 5)
            self.map_changed()
        elif kind == "line":
            k, base = ref
            if not moved:
                return
            dt = self.P.line_shift[k] - base[k]
            n = k + 1
            last = n == len(self.P.lyrics_raw)
            self.notify(tt("Linha {0}", n) + ("" if last else tt(" e as seguintes")) +
                        tt(" {0:.0f} ms mais {1}", abs(dt) * 1000, tt("tarde") if dt > 0 else tt("cedo"))
                        + (tt("; as anteriores ficaram no lugar") if n > 1 else "")
                        + tt(" (Ctrl+Z desfaz)"), MUTED, 5)
        else:
            self.notify(tt("Letra: deslocamento {0:+d} ms", self.P.lyric_offset_ms), MUTED, 2)

    # --------------------------------------------------------------- laço
    def frame(self):
        from . import display
        for ev in (display.events() if self.embedded else self.pg.event.get()):
            self.handle(ev)
        if self._drops and not self.busy:
            drops, self._drops = self._drops, []
            self.add_paths(drops)
        self.poll()
        if not self.drag:
            self.refresh_guide()
        self._update_cursor()
        if self.engine.running:
            now = self.engine.now()
            vis = (self.W - 40) / self.pps
            if now > self.view_t0 + 0.85 * vis or now < self.view_t0:
                self.view_t0 = now - 0.15 * vis
        self.draw()

    def _update_cursor(self):
        """Seta ↔ sobre a borda direita de uma linha da letra."""
        pg = self.pg
        try:
            if not pg.display.get_surface() or not pg.mouse.get_focused():
                return
            x, y = pg.mouse.get_pos()
            edge = (self.drag and self.drag[0] == "end") or (
                self.P.lyrics_raw and self.lanes()["Letra"].collidepoint((x, y))
                and self._hit_end(x) is not None)
            want = pg.SYSTEM_CURSOR_SIZEWE if edge else pg.SYSTEM_CURSOR_ARROW
            if getattr(self, "_cursor", None) != want:
                pg.mouse.set_cursor(want)
                self._cursor = want
        except Exception:      # sem janela (testes) ou sistema sem esses cursores
            pass

    def run(self):
        clock = self.pg.time.Clock()
        while self.running:
            self.frame()
            self.pg.display.flip()
            clock.tick(60)
        self.engine.close()
        if not self.embedded:
            self.pg.quit()


# ------------------------------------------------------------- sem janela
def run_auto(paths: list[str], save: bool = True) -> int:
    P = S.Projeto()
    order = {"faixas": 0, "partitura": 1, "letra": 2}
    for p in sorted(paths, key=lambda p: order.get(S.classify(p), 9)):
        kind = {"faixas": "tracks", "partitura": "score", "letra": "lyrics"}.get(S.classify(p), "?")
        print(f"{kind}: {p}")
        P.add(p, print)
    if not P.stems:
        print("The tracks are missing (zip or folder).")
        return 2
    if P.score:
        r = P.sync_score(print)
        print("Score:", r.describe())
        for n in r.notes:
            print("  -", n)
        if r.confidence == "baixa":
            print("  Low confidence: check it in the window (without --auto).")
    if P.lyrics_raw:
        a = P.sync_lyrics(print)
        print("Lyrics:", "no vocal track to compare with" if a is None
              else f"{a.describe()} (confidence {tt(a.confidence)})")
    if save:
        for line in P.save():
            print("Saved:", line)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Sync tracks (Moises), score and lyrics "
                                 "for OpenJam.")
    ap.add_argument("arquivos", nargs="*", help="tracks zip/folder, score, lyrics")
    ap.add_argument("--auto", action="store_true", help="no window: sync and save")
    ap.add_argument("--no-save", "--nao-gravar", dest="nao_gravar", action="store_true",
                    help="with --auto: only show the result")
    ap.add_argument("--screenshot", "--captura", dest="captura", metavar="PNG",
                    help="(tests) draw the window to a PNG and exit")
    ap.add_argument("--mute", "--sem-som", dest="sem_som", action="store_true", help="no sound")
    a = ap.parse_args(argv)
    if a.auto:
        from .i18n import using
        with using("en"):
            return run_auto(a.arquivos, save=not a.nao_gravar)
    if a.captura:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        tool = Tool(a.arquivos, headless=True, audio=False)
        tool.wait()
        tool.refresh_guide(force=True)
        tool.engine.seek(min(20.0, tool.song_len() / 3))
        tool.view_t0 = max(0.0, tool.engine.now() - 4)
        tool.draw()
        tool.pg.image.save(tool.screen, a.captura)
        print("screenshot:", a.captura)
        return 0
    Tool(a.arquivos, audio=not a.sem_som).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
