#!/usr/bin/env python3
"""Sincroniza as faixas do Moises com uma partitura (Guitar Pro, MIDI, MusicXML,
MuseScore) e uma letra .lrc — e grava tudo junto, pronto para o OpenJam.

    python ferramentas/sincronizar.py                       # abre a janela: arraste os arquivos
    python ferramentas/sincronizar.py musica.zip musica.gp5 letra.lrc
    python ferramentas/sincronizar.py musica.zip musica.gp5 letra.lrc --auto   # sem janela

Na janela, três modos (botões no alto da linha do tempo):
  MOVER TUDO       arraste a partitura (ou a letra) inteira até o lugar; ou pare a música onde
                   a 1ª nota soa e clique em "Começa aqui"
  AJUSTAR TRECHOS  arraste a linha amarela de um compasso, uma linha da letra ou uma nota
  DIVIDIR FAIXA    reparte qualquer faixa entre 2 a 4 alunos
À esquerda, as trilhas da partitura: clique para ver e editar; o botão embaixo de cada uma diz
que faixa da gravação ela é ("isto é a voz"). F1 mostra todos os atalhos.

O que o OpenJam faz com isso: ao abrir a música, as notas, os compassos e a tablatura
seguem a gravação — inclusive quando o andamento varia.
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import sys
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np  # noqa: E402

from . import afinacao, separacao  # noqa: E402
from . import sincronia as S  # noqa: E402
from .model import TONES  # noqa: E402
from .i18n import TDict, TList, TRows, decimal_mark, tt  # noqa: E402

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
TONE_COL = {"limpo": (120, 200, 255), "distorcao": (255, 140, 80)}
CONF_COL = {"alta": GOOD, "média": WARN, "baixa": BAD}

MODES = TRows([("tudo", "Mover tudo"), ("trechos", "Ajustar trechos"), ("dividir", "Dividir faixa"), ("limpar", "Limpar som")])
HINTS = TDict({
    "tudo": "Arraste a partitura ou a letra para os lados: ela anda inteira. Ou ouça, pare onde a 1ª "
            "nota soa e clique em Começa aqui.",
    "trechos": "Arraste a linha amarela do compasso até o som certo na onda. Clique num compasso que já "
               "está certo para prendê-lo.",
    "dividir": "Escolha em quantas partes, depois quem toca, e clique ou arraste na linha DIVISÃO.",
    "limpar": "Escolha a faixa à esquerda e arraste na onda para marcar o trecho com o som que sobrou.",
})
STEP_TITLES = TList([
    "Arraste os arquivos",
    "Confira as ligações",
    "Ouça e acerte o tempo",
    "Divida, se quiser, e grave",
])
STEPS = TList([
    "As faixas (ou um MP3, para separar aqui), a partitura (MusicXML, Guitar Pro, MIDI) e a letra "
    "(.lrc). Em qualquer ordem.",
    "À esquerda, cada trilha da partitura mostra que faixa ela é: voz, guitarra 1, baixo… Clique "
    "para trocar.",
    "Se a partitura começar antes ou depois, arraste-a inteira ou use Começa aqui.",
    "Uma faixa pode ser repartida entre 2 a 4 alunos. Gravar põe tudo num arquivo só.",
])
SHORTCUT_KEYS = TList([
    "ESPAÇO",
    "clique na onda",
    "← →",
    "roda do mouse",
    "Ctrl + roda, + −",
    "Z",
    "TAB",
    "A",
    "[ ]",
    ", .",
    "botão direito no compasso",
    "DEL",
    "borda direita",
    "1 2 3 4 · T · 0",
    "SHIFT + clique na parte",
    "G · R · M",
    "Ctrl+Z · Ctrl+S",
])
SHORTCUTS = TList([
    "tocar / pausar",
    "ir para esse ponto",
    "voltar / avançar 2 s (SHIFT: 10 s)",
    "andar na música",
    "zoom",
    "ver a música inteira",
    "próxima trilha",
    "encaixar sozinho de novo",
    "partitura 10 ms para cada lado (SHIFT: 100 ms)",
    "letra 50 ms para cada lado (SHIFT: 500 ms)",
    "soltar o compasso preso",
    "apagar a nota selecionada",
    "mudar onde a nota ou a linha da letra acaba",
    "dividir: parte 1 a 4 · todos · apagar",
    "dividir: juntar partes no mesmo trecho",
    "som das notas · só esta faixa · metrônomo",
    "desfazer · gravar",
])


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
             ("Cantores", 34))
    X0 = 272                        # onde começa a linha do tempo (à esquerda, as trilhas)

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
        self.brush = 1              # dividir: soma das partes que tocam (0 = apaga)
        self.mode = "tudo"          # "tudo" | "trechos" | "dividir"
        self.what = "partitura"     # o que "mover tudo" move: "partitura" | "letra" | "ambas"
        self.menu: int | None = None    # trilha cuja lista de faixas está aberta
        self.joining: dict | None = None    # janela "juntar trilhas": {"ids": [...], "prefer": trilha}
        self.splitting: dict | None = None  # janela "separar a gravação": {"path": …}
        self.tuning: dict | None = None     # janela "tom e afinação": {"steps": tom, "keep": manter andamento}
        self.frac: float | None = None      # andamento de uma tarefa longa (0 a 1); None = sem barra
        self.cancel = threading.Event()
        self.wait_note = ""                 # aviso que espera o encaixe terminar
        self.help_on = False
        self.scroll = 0             # lista de trilhas
        self.paint_preview = None
        self.sel = None             # nota selecionada (identidade no arquivo)
        self.sel_line: int | None = None    # linha da letra selecionada
        self.editing = None                 # caixa de texto da linha (ui.Field) ou None
        self.mark: tuple | None = None      # trecho marcado em "limpar som" (início, fim)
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

    def progress(self, text: str, frac: float | None = None):
        self.busy, self.frac = text, frac

    def poll(self):
        while self._done:
            done, res, err = self._done.pop(0)
            self.busy = self.frac = None
            if isinstance(err, separacao.Cancelled):
                self.notify(tt("Cancelado. Nada foi alterado."), MUTED, 5)
            elif err is not None:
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
        whole = [p for p in paths if S.classify(p) == "gravação"]
        if whole:                              # a música inteira: oferece separar (e abre o resto agora)
            self.splitting = {"path": whole[0]}
            paths = [p for p in paths if p not in whole]
            if not paths:
                return

        def job():
            kinds = []
            for p in paths:
                kinds.append(P.add(p, self.progress))
            report = []
            if P.stems and P.score and P.auto is None:
                report.append(("score", self._align()))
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
            if self.wait_note:
                self.msg, self.wait_note = f"{self.wait_note} {self.msg}" if report else self.wait_note, ""
        self.run_bg(job, done)

    # ---------------------------------------------- separar e afinar a gravação
    def start_splitting(self):
        path, self.splitting = self.splitting["path"], None
        self.cancel.clear()
        self.engine.pause()

        def done(z):
            self.wait_note = tt("Faixas guardadas em “{0}”, ao lado da gravação.", os.path.basename(z))
            self.add_paths([z])
        self.run_bg(lambda: separacao.separate_to_zip(path, self.progress, self.cancel.is_set), done)

    def _guitar(self) -> int | None:
        """A trilha de cordas que decide a afinação: a escolhida, ou a 1ª guitarra."""
        P = self.P
        if not P.score:
            return None
        ok = [i for i, v in enumerate(P.score.voices) if v.instrument == "guitarra" and
              afinacao.tuning_offset(v.tuning) is not None]
        return self.voice if self.voice in ok else ok[0] if ok else None

    def open_tuning(self):
        def done(res):
            t, bpm = res
            P, g = self.P, self._guitar()
            steps = 0
            if g is not None:                  # a guitarra do aluno na afinação padrão, se for perto
                k = -(afinacao.tuning_offset(P.score.voices[g].tuning) + P.transpose)
                steps = k if abs(k - t) <= 2.5 else 0
            self.tuning = {"t": t, "bpm": bpm, "steps": steps, "keep": abs(steps - t) > 1}
        self.engine.pause()
        self.run_bg(lambda: (self.progress(tt("Medindo a afinação…")), (self.P.tuning(), self.P.bpm()))[1], done)

    def apply_tuning(self):
        J, self.tuning, P = self.tuning, None, self.P

        def done(z):
            self._load_audio()
            self.map_changed()
            self._fix_brush()
            self.notify(tt("Pronto e gravado em “{0}”. O original não mudou.", os.path.basename(z)), GOOD, 12)
        self.run_bg(lambda: P.retune(J["steps"], J["keep"], self.progress), done)

    def _align(self):
        """Encaixe automático; se não der, a partitura fica solta para arrastar à mão."""
        try:
            return self.P.sync_score(self.progress)
        except ValueError as e:
            self.P.manual_map()
            return str(e)

    def _summary(self, report):
        P = self.P
        parts, col = [], GOOD
        for kind, r in report:
            if kind == "score" and isinstance(r, str):
                parts.append(tt("Não encaixei sozinho ({0}): arraste a partitura até o lugar", r))
                col = CONF_COL["baixa"]
            elif kind == "score":
                parts.append(tt("Partitura encaixada (confiança {0})", tt(r.confidence)))
                if r.transpose:
                    parts.append(tt("tom da gravação: {0:+d}", r.transpose))
                if abs(r.tuning) >= 0.15:
                    parts.append(tt("Lá = {0:.0f} Hz: use Tom e afinação…", 440 * 2 ** (r.tuning / 12)))
                cuts = self.P.cuts()
                if r.lost > 1:
                    parts.append(tt("a gravação pula {0:.0f} s da partitura", r.lost))
                parts += [n for n in r.notes if "gravação" in n and not cuts]     # trechos a mais
                if r.confidence == "baixa":
                    parts.append(tt("confira ouvindo e arraste a partitura até o lugar"))
                col = CONF_COL[r.confidence]
            elif kind == "lyrics":
                a = r
                if a is None:
                    parts.append(tt("letra não conferida (sem faixa de voz)"))
                else:
                    parts.append(tt("Letra encaixada (confiança {0})", tt(a.confidence)))
                    if a.confidence != "alta" and col == GOOD:
                        col = CONF_COL[a.confidence]
        if not parts:
            missing = [n for n, ok in ((tt("as faixas"), P.stems), (tt("a partitura"), P.score),
                                       (tt("a letra"), P.lyrics_raw)) if not ok]
            parts.append(tt("Falta ") + " e ".join(missing) + "." if missing else tt("Pronto."))
        if P.score and P.stems and P.auto is not None and P.result is None:
            parts.append(tt("Sincronia já salva no pacote (A refaz)"))
        self.notify(" · ".join(parts) + tt("  —  ouça para conferir"), col, 25)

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
        """Trilha mostrada: a 1ª ligada a uma faixa (guitarra de preferência)."""
        P = self.P
        if not P.score:
            self.ref_stem = self._default_ref()
            return
        linked = [i for i in range(len(P.score.voices)) if P.stem_of(i) is not None]
        gtr = [i for i in linked if S.voice_category(P.score.voices[i]) == "guitarra"]
        self.voice = (gtr or linked or [0])[0]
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
            j = next(iter(P.stems_of(self.voice, group=True)), None)
            if j is None:                      # sem ligação: a do mesmo grupo de instrumentos
                j = next((g.stems[0] for g in S.pair_groups(P.score.voices, P.stems)
                          if self.voice in g.voices), self.ref_stem)
            self.ref_stem = j
        self._fix_brush()
        self.apply_mix()

    def pick_voice(self, i: int):
        """Escolhe a trilha que se vê e edita (e a faixa ligada a ela)."""
        self.voice, self.sel, self.picked, self.mark = i, None, None, None
        self._ref_for_voice()
        self.map_changed()

    def pick_stem(self, j: int):
        """Escolhe uma faixa da gravação sem trilha na partitura."""
        vs = self.P.voices_of(j) if self.P.score else []
        if vs:
            self.pick_voice(vs[0])
        self.ref_stem, self.picked, self.mark = j, None if vs else j, None
        self._fix_brush()
        self.apply_mix()

    picked: int | None = None       # faixa escolhida que não é a da trilha atual

    def _fix_brush(self):
        full = self.full()
        if self.brush > full:
            self.brush = 1

    def seen_stems(self) -> list[int]:
        """As faixas da trilha escolhida (a limpa e a distorcida, se foram ligadas ou juntadas)."""
        if self.ref_stem is None:
            return []
        js = self.P.stems_of(self.voice, group=True) if self.P.score and self.picked is None else []
        return js if self.ref_stem in js else [self.ref_stem]

    def split(self):
        return self.P.split_of(self.ref_stem) if self.ref_stem is not None and self.P.stems else None

    def full(self) -> int:
        sp = self.split()
        return (1 << (sp["n"] if sp else 2)) - 1

    def part_name(self, w: int) -> str:
        """Quem é a marca `w` na faixa atual: "Cantor 1", "Parte 2", "Todos"…"""
        if not w:
            return tt("Ninguém marcado")
        if w >= self.full():
            return tt("Todos")
        vocal = self.ref_stem is not None and self.P.stems[self.ref_stem].kind == "voz"
        names = S.SINGER_NAMES if vocal else S.PART_NAMES
        return " + ".join(tt(names[k + 1]) for k in range(S.MAX_PARTS) if w >> k & 1)

    def set_mode(self, mode: str):
        self.mode, self.menu, self.sel_line, self.mark = mode, None, None, None

    # ----------------------------------------------------------------- áudio
    def apply_mix(self):
        for i, tr in enumerate(self.engine.tracks):
            if tr.kind == "guia":
                tr.gain = 1.0 if self.guide_on else 0.0
            elif tr.kind == "metronomo":
                tr.gain = 0.7 if self.click_on else 0.0
            elif self.solo_ref:
                tr.gain = 1.0 if i in self.seen_stems() else 0.0
            else:
                tr.gain = 0.75

    def refresh_guide(self, force: bool = False):
        """Refaz a guia (notas da trilha escolhida em som de corda, já no tempo da
        gravação) quando o mapa muda — com um pequeno atraso para não pesar ao arrastar."""
        P = self.P
        tm = P.timemap
        key = (id(P.score), self.voice, str(P.merges), P.transpose, tuple(map(tuple, P.pins)), id(P.auto))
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
        notes = [nt for nt in P.shown(self.voice).notes if tm.has_place(nt.start)]
        starts = np.asarray(tm(np.array([nt.start for nt in notes])))
        for nt, t in zip(notes, starts):
            m = int(round(nt.midi)) + P.transpose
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
        return self.X0 + (np.asarray(t) - self.view_t0) * self.pps

    def t_of(self, x):
        return self.view_t0 + (x - self.X0) / self.pps

    @property
    def view_w(self) -> int:
        return self.W - 20 - self.X0

    def lanes(self):
        y = 198
        out = {}
        ruler, gaps = self.LANES[0][1], 6 * (len(self.LANES) - 1)
        h_total = self.H - y - 40 - ruler - gaps             # embaixo, uma linha de dica
        k = max(0.6, h_total / sum(h for _, h in self.LANES[1:]))
        for name, h in self.LANES:
            hh = h if name == "régua" else int(h * k)
            out[name] = self.pg.Rect(self.X0, y, self.view_w, hh)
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
        cut = tm.skips
        return [(s, float(a), i + 1) for i, (s, a) in enumerate(zip(ds, at))
                if not any(x - 1e-6 <= s < y - 0.02 for x, y in cut)]

    # -------------------------------------------------------------- desenho
    def draw(self):
        pg, s = self.pg, self.screen
        s.fill(BG)
        self._draw_slots()
        self._draw_status()
        self._draw_tools()
        self._draw_tracks()
        L = self.lanes()
        if not self.P.stems and not self.busy:
            self._draw_steps()
            self._draw_dialogs()
            return
        for name, r in L.items():
            pg.draw.rect(s, PANEL, r, border_radius=4)
        self._draw_ruler(L["régua"])
        self._draw_wave(L["Gravação"])
        self._draw_score(L["Partitura"])
        self._draw_lyrics(L["Letra"])
        self._draw_singers(L["Cantores"])
        self._draw_bars(L)
        if self.mode == "limpar" and self.mark:
            r = L["Gravação"]
            a, b = (float(self.x_of(t)) for t in self.mark)
            a, b = max(r.left, a), min(r.right, b)
            if b > a:
                shade = pg.Surface((int(b - a) + 1, r.height), pg.SRCALPHA)
                shade.fill((250, 210, 80, 60))
                s.blit(shade, (a, r.y))
                pg.draw.rect(s, (250, 210, 80), (a, r.y, int(b - a) + 1, r.height), 2)
        now = self.engine.now()
        x = float(self.x_of(now))
        top, bot = L["régua"].top, L["Cantores"].bottom
        if self.X0 <= x <= self.W - 20:
            pg.draw.line(s, (255, 255, 255), (x, top), (x, bot), 2)
        lab = tt("Atalhos")
        bw = ui.button_width(lab, "F1", 12)
        ui.button(s, self.hits, (self.W - 20 - bw, self.H - 34, bw, 26), lab, "ajuda", "F1", size=12)
        ui.text(s, HINTS[self.mode], (self.X0, self.H - 30), 13, MUTED, width=self.view_w - bw - 16)
        self._draw_menu()
        if self.joining is not None:
            self._draw_join()
        if self.help_on:
            self._draw_help()
        self._draw_dialogs()

    def _draw_dialogs(self):
        """O que aparece por cima de tudo, com ou sem faixas abertas."""
        pg, s = self.pg, self.screen
        if self.splitting is not None and not self.busy:
            self._draw_splitting()
        if self.tuning is not None and not self.busy:
            self._draw_tuning()
        if self.editing is not None and not self.busy:
            box, x, y = self._panel(680, 190, tt("Editar a linha {0}", self.sel_line + 1), "fecha_texto")
            self.editing.draw(s, self.hits, (x, y + 8, box.width - 48, 40), "nada", True, 17)
            ui.button(s, self.hits, (box.right - 164, box.bottom - 54, 140, 36), tt("Guardar"), "texto_ok",
                      "ENTER", primary=True, color=GOOD)
            ui.button(s, self.hits, (box.right - 316, box.bottom - 54, 140, 36), tt("Cancelar"), "fecha_texto", "ESC")
        if self.busy:
            long = self.frac is not None
            box = pg.Rect(0, 0, 560 if long else 520, 150 if long else 70)
            box.center = (self.W // 2, self.H // 2)
            pg.draw.rect(s, PANEL_HI, box, border_radius=8)
            pg.draw.rect(s, JAM, box, 2, border_radius=8)
            dots = "." * (int(time.time() * 3) % 4)
            txt = self.busy.rstrip("…") + dots
            f = self.mid if self.mid.size(txt)[0] < box.width - 30 else self.font
            t = f.render(ui.fit(txt, f, box.width - 24), True, TEXT)
            s.blit(t, t.get_rect(center=(box.centerx, box.y + 35)))
            if long:                               # barra e Cancelar
                self.hits.clear()
                bar = pg.Rect(box.x + 24, box.y + 64, box.width - 48, 12)
                pg.draw.rect(s, GRID, bar, border_radius=6)
                pg.draw.rect(s, JAM, (bar.x, bar.y, max(12, bar.width * min(1.0, self.frac)), 12), border_radius=6)
                lab = tt("Cancelar")
                w = ui.button_width(lab, "ESC", 14)
                ui.button(s, self.hits, (box.centerx - w // 2, box.bottom - 48, w, 34), lab, "cancela", "ESC", size=14)

    def _panel(self, w, h, title, close):
        pg, s = self.pg, self.screen
        self.hits.clear()
        self.hits.add((0, 0, self.W, self.H), close)
        box = pg.Rect(0, 0, w, h)
        box.center = (self.W // 2, self.H // 2)
        self.hits.add(box, "nada")
        pg.draw.rect(s, (24, 27, 38), box, border_radius=14)
        pg.draw.rect(s, JAM, box, 1, border_radius=14)
        ui.text(s, title, (box.x + 24, box.y + 16), 22, bold=True)
        return box, box.x + 24, box.y + 54

    def _draw_splitting(self):
        """Janela "separar a gravação": o que vai acontecer, quanto demora e a licença do modelo."""
        s = self.screen
        have = separacao.model_path() is not None
        box, x, y = self._panel(680, 372, tt("Separar a gravação em faixas"), "fecha_separar")
        w = box.width - 48
        ui.text(s, os.path.basename(self.splitting["path"]), (x, y), 15, JAM, width=w)
        y = ui.paragraph(s, tt("Voz, bateria, baixo, guitarra, piano e o resto, no seu próprio computador. A gravação "
                               "não é enviada a lugar nenhum nem alterada. Leva mais ou menos o tempo da música e usa "
                               "uns 2,5 GB de memória."), (x, y + 30), w, 15, TEXT)
        if not have:
            y = ui.paragraph(s, tt("Na primeira vez, baixa o separador (116 MB)."), (x, y + 8), w, 15, TEXT)
        y = ui.paragraph(s, tt("Separador: Demucs v4, de Alexandre Défossez e colegas (Meta AI). O programa é livre (MIT), "
                               "mas o autor já escreveu que o modelo treinado é só para fins científicos. Não o use em "
                               "trabalho comercial sem conferir essa licença."), (x, y + 12), w, 13, WARN)
        ui.paragraph(s, tt("Duas guitarras saem juntas numa faixa só. Já tem as faixas do Moises? Use-as: arraste o .zip."),
                     (x, y + 10), w, 13)
        lab = tt("Baixar e separar") if not have else tt("Separar")
        bw = ui.button_width(lab)
        ui.button(s, self.hits, (box.right - 24 - bw, box.bottom - 54, bw, 38), lab, "separa_ok", primary=True)
        lab = tt("Cancelar")
        ui.button(s, self.hits, (x, box.bottom - 54, ui.button_width(lab), 38), lab, "fecha_separar")

    def _draw_tuning(self):
        """Janela "tom e afinação": como está, como fica, e se o andamento muda junto."""
        s, J, P = self.screen, self.tuning, self.P
        box, x, y = self._panel(680, 400, tt("Tom e afinação da gravação"), "fecha_afinar")
        semis = J["steps"] - J["t"]
        k = 1.0 if J["keep"] else afinacao.speed_of(semis)
        g = self._guitar() if P.auto is not None else None
        cols = (x + 170, x + 400)
        for c, t in zip(cols, (tt("agora"), tt("como fica"))):
            ui.text(s, t, (c, y), 13, MUTED)
        rows = [(tt("Afinação"), tt("Lá = {0:.0f} Hz", 440 * 2 ** (J["t"] / 12)), tt("Lá = {0:.0f} Hz", 440))]
        if J["bpm"]:
            rows.append((tt("Andamento"), f"{J['bpm']:.0f} bpm", f"{J['bpm'] * k:.0f} bpm"))
        if g is not None:
            o = afinacao.tuning_offset(P.score.voices[g].tuning) + P.transpose
            now = afinacao.tuning_name(o) if abs(J["t"]) < 0.15 else tt("entre duas afinações")
            rows.append((tt("Guitarra do aluno"), now, afinacao.tuning_name(o + J["steps"])))
        y += 22
        for name, a, b in rows:
            ui.text(s, name, (x, y), 15, MUTED)
            ui.text(s, a, (cols[0], y), 15, width=220)
            ui.text(s, b, (cols[1], y), 15, GOOD, bold=True, width=box.right - cols[1] - 20)
            y += 26
        y = box.y + 178
        ui.text(s, tt("Tom"), (x, y + 6), 15, MUTED)
        ui.button(s, self.hits, (cols[0], y, 40, 32), "−", ("tom", -1), size=18, enabled=J["steps"] > -7)
        ui.text(s, f"{semis:+.1f}".replace(".", decimal_mark()).replace("-", "−"), (cols[0] + 84, y + 5), 18, bold=True,
                align="center")
        ui.button(s, self.hits, (cols[0] + 128, y, 40, 32), "+", ("tom", 1), size=18, enabled=J["steps"] < 7)
        ui.text(s, tt("semitons em relação ao som de agora"), (cols[0] + 180, y + 8), 13, MUTED,
                width=box.right - cols[0] - 200)
        y += 46
        ui.text(s, tt("Andamento"), (x, y + 6), 15, MUTED)
        x1 = cols[0]
        for keep, lab in ((False, tt("Muda junto")), (True, tt("Fica igual"))):
            w = ui.font(14, True).size(lab)[0] + 28
            ui.button(s, self.hits, (x1, y, w, 32), lab, ("andamento", keep), on=J["keep"] == keep, size=14)
            x1 += w + 8
        ui.paragraph(s, tt("Só o tom muda, e a bateria não é mexida. Em mais de 3 semitons a voz fica artificial.")
                     if J["keep"] else tt("Como numa fita: o som não perde nada. É o conserto certo para uma gravação "
                                          "acelerada ou lenta."), (x, y + 42), box.width - 48, 13, MUTED)
        ui.paragraph(s, tt("Cria uma cópia ao lado, com os seus ajustes. O original não muda."), (x, box.bottom - 84),
                     box.width - 48, 13, MUTED)
        lab = tt("Aplicar")
        bw = ui.button_width(lab)
        ui.button(s, self.hits, (box.right - 24 - bw, box.bottom - 54, bw, 38), lab, "afina_ok", primary=True,
                  enabled=abs(semis) > 0.02)
        lab = tt("Cancelar")
        ui.button(s, self.hits, (x, box.bottom - 54, ui.button_width(lab), 38), lab, "fecha_afinar")

    def _draw_slots(self):
        pg, s, P = self.pg, self.screen, self.P
        ui.text(s, tt("Preparar música"), (20, 10), 24, JAM, bold=True)
        self.hits.clear()
        x = self.W - 20
        for lab, key_, what in ((tt("Voltar"), "ESC", "voltar"), (tt("Gravar"), "Ctrl+S", "gravar"),
                                (tt("Desfazer"), "Ctrl+Z", "desfazer"),
                                (tt("Parar") if self.engine.running else tt("Ouvir"), tt("ESPAÇO"), "ouvir")):
            if what != "voltar" and not P.stems:
                continue
            bw = ui.button_width(lab, key_, 14)
            x -= bw
            ui.button(s, self.hits, (x, 8, bw, 34), lab, what, key_, primary=what == "gravar" and P.dirty,
                      on=what == "ouvir" and self.engine.running, size=14,
                      enabled=what != "desfazer" or bool(P.history))
            x -= 10
        w = (self.W - 40 - 20) // 3
        items = [
            ("faixas", tt("Faixas"), P.title if P.stems else "", tt("zip ou pasta das faixas, ou um MP3")),
            ("partitura", tt("Partitura"), os.path.basename(P.score_path or ""),
             tt(".gp5 .gpx .gp .mid .musicxml .mxl .mscz")),
            ("letra", tt("Letra"), os.path.basename(P.lyrics_src or "") or
             (tt("do pacote") if P.lyrics_raw else ""), tt(".lrc (ou YAML/JSON do LRCLIB)")),
        ]
        self.slots = {}
        for k, (key, label, name, hint) in enumerate(items):
            r = pg.Rect(20 + k * (w + 10), 50, w, 40)
            self.slots[key] = r
            ok = bool(name)
            pg.draw.rect(s, PANEL_HI if ok else PANEL, r, border_radius=8)
            pg.draw.rect(s, GOOD if ok else GRID, r, 1, border_radius=8)
            t = ui.text(s, label + (" ✔" if ok else ""), (r.x + 12, r.y + 10), 14, GOOD if ok else TEXT, bold=True)
            ui.text(s, name if ok else tt("arraste aqui ou clique") + "  ·  " + hint, (t.right + 12, r.y + 12), 13,
                    TEXT if ok else MUTED, width=r.right - t.right - 24)

    def _draw_steps(self):
        """Tela vazia: o caminho todo, em quatro passos."""
        s = self.screen
        box = self.pg.Rect(self.X0, 122, self.view_w, self.H - 162)
        self.pg.draw.rect(s, PANEL, box, border_radius=10)
        y = box.y + 40
        for n, (title, text) in enumerate(zip(STEP_TITLES, STEPS), 1):
            ui.text(s, str(n), (box.x + 60, y - 2), 34, JAM, bold=True, align="center")
            ui.text(s, title, (box.x + 104, y), 19, bold=True)
            ui.paragraph(s, text, (box.x + 104, y + 28), box.width - 150, 15, lines=2)
            y += 104

    # ------------------------------------------------------- modos e botões
    def _row(self, x, y, items):
        """Fila de botões [(nome, ação, opções)] (None = espaço); encolhe a letra se não couber.
        Devolve o x depois do último."""
        for size, pad, gap in ((13, 22, 6), (12, 22, 4), (11, 21, 3), (10, 21, 2)):
            ws = [10 if it is None else ui.font(size, True).size(it[0])[0] + pad for it in items]
            if x + sum(ws) + gap * len(ws) <= self.W - 20:
                break
        for it, w in zip(items, ws):
            if it is not None:
                ui.button(self.screen, self.hits, (x, y, w, 30), it[0], it[1], size=size, **(it[2] if len(it) > 2 else {}))
            x += w + gap
        return x

    def _draw_tools(self):
        s, P = self.screen, self.P
        if not P.stems:
            return
        x, y = self.X0, 122
        x = self._row(x, y, [(name, ("modo", m), {"on": self.mode == m}) for m, name in MODES])
        right = self.W - 20
        for lab, what, on in ((tt("Ver tudo"), "tudo", False), ("+", "zoom+", False), ("−", "zoom-", False),
                              (tt("Metrônomo"), "clique", self.click_on),
                              (tt("Só esta faixa"), "so", self.solo_ref),
                              (tt("Som das notas"), "guia", self.guide_on)):
            if what == "guia" and not P.score:
                continue
            w = ui.font(13, True).size(lab)[0] + 24
            right -= w
            ui.button(s, self.hits, (right, y, w, 30), lab, what, size=13, on=on, color=(120, 200, 255))
            right -= 6
        if self.sel_line is not None and self.sel_line < len(P.lyrics_raw):
            self._tools_line(self.X0, 158)
            return
        {"tudo": self._tools_move, "trechos": self._tools_bars, "dividir": self._tools_split,
         "limpar": self._tools_clean}[self.mode](self.X0, 158)

    def _tools_line(self, x, y):
        x = self._row(x, y, [(tt("Editar o texto"), "editar_linha", {"primary": True, "color": GOOD}),
                             (tt("Apagar a linha"), "apagar_linha"), None, (tt("Apagar a letra toda"), "apagar_letra"),
                             None, (tt("Pronto"), "solta_linha")])
        text = tt("Linha {0}: {1}", self.sel_line + 1, self.P.lyrics_raw[self.sel_line].text)
        ui.text(self.screen, text, (x + 4, y + 7), 13, MUTED, width=max(20, self.W - 24 - x))

    def _tools_clean(self, x, y):
        s, P = self.screen, self.P
        if self.ref_stem is None:
            return
        name = tt(P.stems[self.ref_stem].name)
        if self.mark is None:
            ui.text(s, tt("Faixa {0}: arraste na onda para marcar o trecho.", name), (x + 4, y + 7), 14, MUTED,
                    width=self.W - 24 - x)
            return
        others = [(tt(st.name), ("limpa", j)) for j, st in enumerate(P.stems)
                  if j != self.ref_stem and S.stem_category(st) != "metronomo"]
        label = tt("Passar de {0} para:", name)
        ui.text(s, label, (x, y + 7), 13, TEXT)
        self._row(x + ui.font(13).size(label)[0] + 10, y, others + [None, (tt("Silenciar"), ("limpa", None)),
                                                                   (tt("Ouvir o trecho"), "ouve_trecho")])

    def targets(self) -> list[tuple[str, str]]:
        P = self.P
        out = []
        if P.score and P.auto is not None:
            out.append(("partitura", tt("Partitura")))
        if P.lyrics_raw:
            out.append(("letra", tt("Letra")))
        return out + ([("ambas", tt("As duas"))] if len(out) == 2 else [])

    def target(self) -> str | None:
        ids = [i for i, _ in self.targets()]
        return self.what if self.what in ids else ids[0] if ids else None

    def _tools_move(self, x, y):
        s, now = self.screen, self.target()
        if now is None:
            ui.text(s, tt("Arraste para cá a partitura ou a letra."), (x, y + 6), 14, MUTED)
            return
        steps = [(f"{d:+g}".replace("-", "−").replace(".", decimal_mark()) + (" s" if abs(d) == 1 else ""),
                  ("passo", d)) for d in (-1.0, -0.1, -0.01, 0.01, 0.1, 1.0)]
        self._row(x, y, [(name, ("alvo", tid), {"on": tid == now}) for tid, name in self.targets()] + [None] + steps +
                  [None, (tt("Começa aqui"), "comeca", {"color": GOOD, "primary": True})] +
                  ([(tt("Termina aqui"), "termina")] if now != "letra" else []) +
                  [(tt("Encaixar sozinho"), "auto")])

    def _tools_bars(self, x, y):
        s, P = self.screen, self.P
        n = len(P.pins)
        x = self._row(x, y, ([(tt("Soltar os compassos ({0})", n), "soltar")] if n else []) +
                      ([(tt("Apagar a nota"), "apagar_nota")] if self.sel is not None else []) +
                      [it for k in range(len(P.cuts()) if P.score else 0) if self._near_cut(k)
                       for it in ((tt("◂ corte 1 compasso antes"), ("corte", (k, -1))),
                                  (tt("corte 1 compasso depois ▸"), ("corte", (k, 1))))] +
                      ([(tt("Tirar {0} linhas espremidas da letra", len(P.crushed_lines())), "espremidas")]
                       if P.crushed_lines() else []))
        ui.text(s, tt("Letra: arrastar uma linha leva junto as seguintes. Notas: arraste; a borda direita muda o "
                      "tamanho."), (x + 4, y + 7), 13, MUTED, width=self.W - 24 - x)

    def _near_cut(self, k: int) -> bool:
        """O corte `k` está à vista? (Com vários, só os botões do que se vê.)"""
        x = float(self.x_of(self.P.timemap(self.P.cuts()[k][0])))
        vis = [i for i, c in enumerate(self.P.cuts()) if self.X0 <= float(self.x_of(self.P.timemap(c[0]))) <= self.W - 20]
        return bool(vis) and vis[0] == k and x >= self.X0

    def _tools_split(self, x, y):
        s, P = self.screen, self.P
        sp = self.split()
        items = [(tt("Inteira") if n == 1 else tt("{0} partes", n) if n == 2 else str(n), ("partes", n),
                  {"on": (sp["n"] if sp else 1) == n}) for n in range(1, S.MAX_PARTS + 1)]
        if sp:
            items += [None] + [(self.part_name(1 << k), ("quem", 1 << k), {
                "on": bool(self.brush >> k & 1) and self.brush != self.full(), "color": self.PART_COL[k]})
                for k in range(sp["n"])]
            items += [(tt("Todos"), ("quem", self.full()), {"on": self.brush == self.full(), "color": (250, 210, 80)}),
                      (tt("Apagar"), ("quem", 0), {"on": self.brush == 0, "color": (170, 176, 196)}), None,
                      (tt("Revezar por frase"), ("revezar", "frase")),
                      (tt("A cada 4 compassos"), ("revezar", "compassos"))]
        x = self._row(x, y, items)
        if not sp:
            ui.text(s, tt("Quantos alunos vão dividir “{0}”?", tt(P.stems[self.ref_stem].name)), (x + 8, y + 7), 14,
                    MUTED, width=self.W - 28 - x)

    # ----------------------------------------------------- lista de trilhas
    def rows(self) -> list[tuple[str, int]]:
        """[("trilha", i)] da partitura e, embaixo, [("faixa", j)] da gravação sem trilha."""
        P = self.P
        out = [("trilha", i) for i in range(len(P.score.voices)) if P.group_of(i)[0] == i] if P.score else []
        used = {j for _k, i in out for j in P.stems_of(i, group=True)}
        return out + [("faixa", j) for j, st in enumerate(P.stems) if j not in used and st.kind != "metronomo"]

    def _draw_tracks(self):
        pg, s, P = self.pg, self.screen, self.P
        box = pg.Rect(20, 122, self.X0 - 34, self.H - 122 - 40)
        if P.stems:
            box.height -= 36
            ui.button(s, self.hits, (20, box.bottom + 6, box.width, 30), tt("Tom e afinação…"), "afinar", size=13)
        if P.score and len(P.score.voices) > 1:
            box.height -= 36
            ui.button(s, self.hits, (20, box.bottom + 6, box.width, 30), tt("Juntar trilhas…"), "juntar", size=13)
        pg.draw.rect(s, PANEL, box, border_radius=10)
        rows = self.rows()
        if not rows:
            ui.paragraph(s, tt("As trilhas da música aparecem aqui."), (box.x + 12, box.y + 12), box.width - 24, 13)
            return
        hs = [34 + 24 * len(P.group_of(i)) if k == "trilha" else 32 for k, i in rows]
        n_t = sum(k == "trilha" for k, _ in rows)
        total = sum(hs) + (26 if n_t else 0) + (26 if n_t < len(rows) else 0)
        self.scroll = max(0, min(self.scroll, total - box.height + 8))
        clip = s.get_clip()
        s.set_clip(box)
        y = box.y + 6 - self.scroll
        for k, ((kind, i), h) in enumerate(zip(rows, hs)):
            if k in (0, n_t):
                ui.text(s, tt("Trilhas da partitura") if kind == "trilha" else
                        tt("Faixas sem trilha") if n_t else tt("Faixas da gravação"), (box.x + 12, y + 5), 12, MUTED,
                        width=box.width - 24)
                y += 26
            r = pg.Rect(box.x + 6, y, box.width - 12, h - 4)
            seen = r.clip(box)
            on = (self.picked is None and i == P.group_of(self.voice)[0]) if kind == "trilha" else i == (
                self.ref_stem if self.picked is not None or not P.score else None)
            if seen.height > 8:
                pg.draw.rect(s, PANEL_HI if on else (32, 36, 50), r, border_radius=8)
                if on:
                    pg.draw.rect(s, JAM, r, 2, border_radius=8)
                self.hits.add(seen, (kind, i))
            split = None
            if kind == "trilha":
                ids = P.group_of(i)
                js = P.stems_of(i, group=True)
                split = next((P.split_of(j) for j in js if P.split_of(j)), None)
                right = r.right - 10 - (12 * split["n"] if split else 0)
                if P.score.voices[i].instrument == "guitarra":       # timbre: clique troca
                    tone = "+".join(dict.fromkeys(t for k_ in ids for t in P.tone_label(k_).split("+") if t))
                    lab = {"limpo": tt("limpa"), "distorcao": tt("distorção"), "": tt("timbre?")}.get(tone, tt("limpa + dist."))
                    w = ui.font(11, True).size(lab)[0] + 14
                    c = TONE_COL.get(tone, (190, 170, 170) if tone else MUTED)
                    chip = pg.Rect(right - w, r.y + 5, w, 18)
                    pg.draw.rect(s, c, chip, 1, border_radius=9)
                    ui.text(s, lab, (chip.centerx, chip.y + 1), 11, c, align="center")
                    if chip.clip(box).height > 8 and len(ids) == 1:
                        self.hits.add(chip.clip(box), ("timbre", i))
                    right -= w + 6
                ui.text(s, tt(P.shown(i).name), (r.x + 10, r.y + 5), 14, bold=on, width=right - r.x - 10)
                for q, k_ in enumerate(ids):
                    mine = P.stems_of(k_)
                    names = " + ".join(tt(P.stems[j].name) for j in mine)
                    lab = tt("ligar a uma faixa…") if not mine else tt("é a faixa: {0}", names) if len(ids) == 1 \
                        else tt("{0}: {1}", tt(P.score.voices[k_].name), names)
                    b = pg.Rect(r.x + 8, r.y + 27 + 24 * q, r.width - 16, 21)
                    if b.clip(box).height > 8:
                        ui.button(s, self.hits, b, lab + "  ▾", ("ligar", k_), size=12)
                        if not mine and P.stems:
                            pg.draw.rect(s, WARN, b, 1, border_radius=10)
            else:
                ui.text(s, tt(P.stems[i].name), (r.x + 10, r.y + 6), 14, bold=on, width=r.width - 20)
                split = P.split_of(i)
            if split:
                for q in range(split["n"]):
                    pg.draw.circle(s, self.PART_COL[q], (r.right - 12 - 12 * (split["n"] - 1 - q), r.y + 13), 5)
            y += h
        s.set_clip(clip)

    def _draw_menu(self):
        """Lista de faixas: "esta trilha é qual faixa da gravação?"."""
        if self.menu is None or not self.P.stems:
            return
        pg, s, P = self.pg, self.screen, self.P
        at = next((r for r, w in self.hits.items if w == ("ligar", self.menu)), None)
        if at is None:
            self.menu = None
            return
        opts = [(j, tt(st.name)) for j, st in enumerate(P.stems) if st.kind != "metronomo"] + [(None, tt("Nenhuma"))]
        box = pg.Rect(at.x, 0, 270, 56 + 32 * len(opts))
        box.y = min(at.bottom + 4, self.H - box.height - 10)
        self.hits.add((0, 0, self.W, self.H), "fecha_menu")
        pg.draw.rect(s, (24, 27, 38), box, border_radius=10)
        pg.draw.rect(s, JAM, box, 1, border_radius=10)
        ui.text(s, tt("“{0}” é qual faixa?", tt(P.score.voices[self.menu].name)), (box.x + 12, box.y + 9), 13, MUTED,
                width=box.width - 24)
        cur = P.stems_of(self.menu)
        for k, (j, name) in enumerate(opts):
            more = j is not None and cur and (j not in cur or len(cur) > 1)
            w = box.width - 16 - (40 if more else 0)
            ui.button(s, self.hits, (box.x + 8, box.y + 32 + 32 * k, w, 28), name, ("faixa_e", j),
                      on=j in cur or j is None and not cur, size=13)
            if more:                               # o mesmo instrumento em duas faixas (limpa e distorcida)
                ui.button(s, self.hits, (box.right - 42, box.y + 32 + 32 * k, 34, 28), "−" if j in cur else "+",
                          ("tambem", j), size=15)
        ui.text(s, tt("+ liga mais de uma faixa"), (box.x + 12, box.bottom - 20), 11, MUTED, width=box.width - 24)

    def _draw_join(self):
        """Janela "juntar trilhas": quais, e qual vale quando tocam ao mesmo tempo."""
        pg, s, P, J = self.pg, self.screen, self.P, self.joining
        self.hits.clear()
        self.hits.add((0, 0, self.W, self.H), "fecha_juntar")
        opts = [i for i in range(len(P.score.voices)) if P.score.voices[i].instrument != "bateria"]
        box = pg.Rect(0, 0, 640, 190 + 34 * len(opts))
        box.center = (self.W // 2, self.H // 2)
        self.hits.add(box, "nada")
        pg.draw.rect(s, (24, 27, 38), box, border_radius=14)
        pg.draw.rect(s, JAM, box, 1, border_radius=14)
        x, y = box.x + 24, box.y + 16
        ui.text(s, tt("Juntar trilhas"), (x, y), 22, bold=True)
        ui.text(s, tt("Para o aluno tocar tudo como uma guitarra só. O timbre de cada nota fica marcado."), (x, y + 32),
                14, MUTED, width=box.width - 48)
        y += 62
        for i in opts:
            on = i in J["ids"]
            v = P.score.voices[i]
            tone = " + ".join(tt(TONES[t]) for t in P.tone_label(i).split("+") if t)
            ui.button(s, self.hits, (x, y, box.width - 48, 30), ("✔  " if on else "") + tt(v.name) +
                      (f"  ·  {tone}" if tone else ""), ("junta", i), on=on, size=14)
            y += 34
        y += 8
        if len(J["ids"]) > 1:
            ui.text(s, tt("Quando tocam ao mesmo tempo, vale:"), (x, y + 6), 14, MUTED)
            x1 = x + ui.font(14).size(tt("Quando tocam ao mesmo tempo, vale:"))[0] + 12
            names = [(i, tt(P.score.voices[i].name)) for i in sorted(J["ids"])] + [(None, tt("todas"))]
            for i, name in names:
                w = min(150, ui.font(13, True).size(name)[0] + 24)
                if x1 + w > box.right - 20:
                    break
                ui.button(s, self.hits, (x1, y, w, 28), name, ("vale", i), on=J["prefer"] == i, size=13)
                x1 += w + 6
        y = box.bottom - 50
        group = next((i for i in J["ids"] if len(P.group_of(i)) > 1), None)
        lab = tt("Juntar")
        w = ui.button_width(lab)
        ui.button(s, self.hits, (box.right - 24 - w, y, w, 36), lab, "junta_ok", primary=True, enabled=len(J["ids"]) > 1)
        if group is not None:
            lab = tt("Separar de novo")
            ui.button(s, self.hits, (x, y, ui.button_width(lab), 36), lab, ("separar", group))

    def _draw_help(self):
        pg, s = self.pg, self.screen
        self.hits.add((0, 0, self.W, self.H), "ajuda")
        box = pg.Rect(0, 0, 720, 70 + 29 * len(SHORTCUTS))
        box.center = (self.W // 2, self.H // 2)
        pg.draw.rect(s, (24, 27, 38), box, border_radius=14)
        pg.draw.rect(s, JAM, box, 1, border_radius=14)
        ui.text(s, tt("Atalhos"), (box.x + 24, box.y + 16), 22, bold=True)
        for k, (keys, what) in enumerate(zip(SHORTCUT_KEYS, SHORTCUTS)):
            y = box.y + 56 + 29 * k
            ui.text(s, keys, (box.x + 24, y), 15, JAM, bold=True, width=230)
            ui.text(s, what, (box.x + 270, y), 15, width=box.width - 290)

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
        self.screen.blit(s, (20, 106 - s.get_height() // 2))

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
        tm = self.P.timemap
        if self.P.score and tm is not None:        # Intro, Verse, Chorus…
            for sc, name in self.P.score.sections:
                a = float(tm(sc))
                if tm.has_place(sc) and t0 <= a <= t1:
                    x = float(self.x_of(a))
                    w = self.small.size(name)[0] + 10
                    pg.draw.rect(s, JAM_DIM, (x, r.y + 1, w, 15), border_radius=4)
                    s.blit(self.small.render(name, True, TEXT), (x + 5, r.y + 1))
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
            js = [self.ref_stem] if self.mode == "limpar" else self.seen_stems()
            name = " + ".join(tt(P.stems[j].name) for j in js)
            es = [e for e in (self.env.get(P.stems[j].path) for j in js) if e is not None and len(e)]
            env = None
            if es:                                 # várias faixas: a mais forte em cada instante
                env = np.zeros(max(map(len, es)), np.float32)
                for e in es:
                    env[:len(e)] = np.maximum(env[:len(e)], e)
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
        lbl = tt("GRAVAÇÃO") + (f" · {name}" if name else "")
        s.blit(self.small.render(lbl, True, MUTED), (r.x + 6, r.y + 4))

    def _draw_score(self, r):
        pg, s, P = self.pg, self.screen, self.P
        tm = P.timemap
        if P.score is None or tm is None:
            hint = (tt("arraste a partitura") if P.score is None else tt("arraste as faixas"))
            t = self.mid.render(hint, True, GRID)
            s.blit(t, t.get_rect(center=r.center))
            s.blit(self.small.render(tt("Partitura").upper(), True, MUTED), (r.x + 6, r.y + 4))
            return
        v = P.shown(self.voice)
        ps = [n.midi for n in v.notes] or [60]
        lo, hi = min(ps) - 1, max(ps) + 1
        span = max(12, hi - lo)
        t0, t1 = self.view_t0 - 1, self.t_of(r.right) + 1
        notes = [n for n in v.notes if tm.has_place(n.start)]
        self._note_rects = []
        two = len({n.tone for n in notes if n.tone}) > 1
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
                col = TONE_COL.get(n.tone, NOTE) if two else NOTE
                pg.draw.rect(s, col if n.scored else tuple(int(c * 0.6) for c in col), rect, border_radius=3)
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
            if ln.singer:   # vocal dividido: a linha na cor de quem canta
                c = self.part_col(ln.singer, (1 << P.splits[os.path.basename(P.vocal_stem().path)]["n"]) - 1)
                fill = tuple(int(0.35 * v + 0.65 * f) for v, f in zip(c, fill))
            pg.draw.rect(s, fill, box, border_radius=4)
            du = P.line_dur[i] if i < len(P.line_dur) else None
            if i < len(sh) and abs(sh[i]) > 1e-6 or du is not None:   # correção própria
                pg.draw.rect(s, LYR, box, 1, border_radius=4)
            if x1 <= r.right:          # alça: arraste para mudar onde a linha acaba
                hot = self.drag and self.drag[0] == "end" and self.drag[1] == i
                pg.draw.line(s, (255, 255, 255) if hot else LYR,
                             (x1 - 2, box.top + 4), (x1 - 2, box.bottom - 4), 3)
            if i == self.sel_line:
                pg.draw.rect(s, (255, 255, 255), box, 2, border_radius=4)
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

    PART_COL = ((90, 170, 255), (255, 110, 170), (120, 220, 130), (190, 130, 255))

    def part_col(self, w: int, full: int | None = None):
        """Cor de uma marca: a da parte, ou amarelo quando mais de uma toca junto."""
        full = full or self.full()
        return next((self.PART_COL[k] for k in range(S.MAX_PARTS) if w == 1 << k), (250, 210, 80))

    def _draw_singers(self, r):
        """A linha DIVISÃO: quem toca cada trecho da faixa escolhida."""
        pg, s, P = self.pg, self.screen, self.P
        if not P.stems or self.ref_stem is None:
            return
        sp = self.split()
        name = tt(P.stems[self.ref_stem].name)
        if sp is None and not self.paint_preview:
            ui.text(s, tt("DIVISÃO · {0}: inteira", name), (r.x + 6, r.centery - 8), 12, MUTED, width=r.width - 12)
            return
        segs = [tuple(t) for t in sp["segs"]] if sp else []
        if self.paint_preview:
            a, b = self.paint_preview
            segs = [tuple(t) for t in S.paint_segments([list(t) for t in segs], a, b, self.brush)]
        t0, t1 = self.view_t0, self.t_of(r.right)
        busy = []
        for a, b, w in segs:
            if b < t0 or a > t1:
                continue
            x0, x1 = max(r.left, float(self.x_of(a))), min(r.right, float(self.x_of(b)))
            busy.append((x0, x1))
            box = pg.Rect(x0, r.y + 3, max(2, x1 - x0), r.height - 6)
            who = [k for k in range(S.MAX_PARTS) if int(w) >> k & 1]
            for q, k in enumerate(who):        # juntos: uma listra de cada cor
                h = box.height / len(who)
                pg.draw.rect(s, self.PART_COL[k], (box.x, box.y + q * h, box.width, math.ceil(h)),
                             border_radius=3 if len(who) == 1 else 0)
            if box.width > 50:
                ui.text(s, self.part_name(int(w)), (box.x + 6, box.centery - 9), 13, BG, bold=True,
                        width=box.width - 10)
        lbl = tt("DIVISÃO · {0}: sem marca = todos tocam", name)
        w = self.small.size(lbl)[0]
        for x in (r.x + 6, r.right - w - 6):   # onde não cobre nenhum trecho
            if all(x + w < x0 or x > x1 for x0, x1 in busy):
                s.blit(self.small.render(lbl, True, MUTED), (x, r.centery - 8))
                break

    def _draw_bars(self, L):
        pg, s, P = self.pg, self.screen, self.P
        top, bot = L["Gravação"].top, L["Partitura"].bottom
        for a, b in P.cuts() if P.score else []:          # onde a gravação pula um trecho
            x = float(self.x_of(P.timemap(a)))
            if self.X0 <= x <= self.W - 20:
                pg.draw.line(s, BAD, (x, top), (x, bot), 3)
                n = max(1, round((b - a) / max(1e-6, self._score_bar())))
                ui.text(s, tt("corte: {0} compassos", n), (x + 6, L["Partitura"].bottom - 20), 12, BAD, bold=True)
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

    def _score_bar(self) -> float:
        ds = [t for t, d in self.P.score.beats if d]
        return float(np.median(np.diff(ds))) if len(ds) > 1 else 2.0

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
            if self.editing is None or not self.editing.handle_event(ev):
                self.key(ev.key, ev.mod)
        elif ev.type == pg.TEXTINPUT and self.editing is not None:
            self.editing.handle_event(ev)
        elif ev.type == pg.MOUSEWHEEL:
            mods = pg.key.get_mods()
            mx, my = pg.mouse.get_pos()
            if mx < self.X0 - 10 and my > 120:
                self.scroll -= 40 * ev.y
            elif mods & pg.KMOD_CTRL:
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
        mx = self.X0 + self.view_w / 2 if mx is None else mx
        t = self.t_of(mx)
        self.pps = float(np.clip(self.pps * k, 2.0, 800.0))
        self.view_t0 = t - (mx - self.X0) / self.pps

    def fit_all(self):
        self.pps = max(2.0, self.view_w / self.song_len())
        self.view_t0 = 0.0

    def key(self, k, mod):
        pg, P = self.pg, self.P
        ctrl, shift = mod & pg.KMOD_CTRL, mod & pg.KMOD_SHIFT
        if self.busy and self.frac is not None:
            if k == pg.K_ESCAPE:
                self.cancel.set()
            return
        if self.editing is not None:
            if k in (pg.K_RETURN, pg.K_KP_ENTER):
                self.finish_edit(True)
            elif k == pg.K_ESCAPE:
                self.finish_edit(False)
            return
        if self.splitting is not None or self.tuning is not None:
            if k == pg.K_ESCAPE:
                self.splitting = self.tuning = None
            return
        if self.help_on:                      # qualquer tecla fecha a lista de atalhos
            self.help_on = False
        elif k == pg.K_F1:
            self.help_on, self.menu = True, None
        elif k == pg.K_ESCAPE and (self.menu is not None or self.joining is not None):
            self.menu = self.joining = None
        elif k == pg.K_ESCAPE and (self.sel_line is not None or self.mark is not None):
            self.sel_line = self.mark = None
        elif k in (pg.K_DELETE, pg.K_BACKSPACE) and self.sel_line is not None:
            self.delete_line()
        elif k in (pg.K_RETURN, pg.K_KP_ENTER) and self.sel_line is not None:
            self.edit_line()
        elif k == pg.K_ESCAPE:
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
            if self.busy:
                return
            sound, self.sel_line = list(P.cleans), None
            if P.undo():
                if sound != P.cleans:
                    self._reload_audio()
                self._fix_brush()
                self.map_changed(); self.notify(tt("Desfeito"), MUTED, 2)
        elif k == pg.K_o and ctrl:
            self.browse("faixas")
        elif k in (pg.K_DELETE, pg.K_BACKSPACE) and self.sel is not None and P.score:
            n = next((n for n in P.shown(self.voice).notes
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
            if self.pps * self.song_len() > self.view_w + 1:
                self._detail = (self.pps, self.view_t0)
                self.fit_all()
            else:
                pps, _ = getattr(self, "_detail", (70.0, 0))
                self.pps = pps
                self.view_t0 = max(0, self.engine.now() - (self.view_w / 3) / self.pps)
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
        elif k == pg.K_r:
            self.solo_ref = not self.solo_ref; self.apply_mix()
        elif k == pg.K_m:
            self.click_on = not self.click_on; self.apply_mix()
        elif k in (pg.K_1, pg.K_2, pg.K_3, pg.K_4, pg.K_0, pg.K_t) or pg.K_KP1 <= k <= pg.K_KP4 or \
                k == pg.K_KP0:
            if not P.stems:
                return
            n = 0 if k in (pg.K_0, pg.K_KP0) else k - pg.K_KP1 + 1 if pg.K_KP1 <= k <= pg.K_KP4 else k - pg.K_0
            full = self.full()
            w = full if k == pg.K_t else 0 if not n else 1 << (n - 1)
            if w <= full:
                self.set_mode("dividir")
                self.brush = w
        elif k == pg.K_TAB and P.score:
            ids = [i for kind, i in self.rows() if kind == "trilha"]
            at = ids.index(P.group_of(self.voice)[0])
            self.pick_voice(ids[(at + (-1 if shift else 1)) % len(ids)])

    # --------------------------------------------------------------- botões
    def press(self, what):
        """Um botão da tela."""
        pg, P = self.pg, self.P
        keys = {"voltar": (pg.K_ESCAPE, 0), "gravar": (pg.K_s, pg.KMOD_CTRL), "ouvir": (pg.K_SPACE, 0),
                "desfazer": (pg.K_z, pg.KMOD_CTRL), "tudo": (pg.K_z, 0), "zoom+": (pg.K_PLUS, 0),
                "zoom-": (pg.K_MINUS, 0), "clique": (pg.K_m, 0), "so": (pg.K_r, 0), "guia": (pg.K_g, 0),
                "auto": (pg.K_a, 0), "apagar_nota": (pg.K_DELETE, 0)}
        kind, v = what if isinstance(what, tuple) else (what, None)
        if kind in keys:
            self.key(*keys[kind])
        elif kind == "ajuda":
            self.help_on = not self.help_on
        elif kind == "fecha_menu":
            self.menu = None
        elif kind == "ligar":
            self.menu = None if self.menu == v else v
        elif kind == "cancela":
            self.cancel.set()
            self.busy = tt("Cancelando…")
        elif kind == "texto_ok":
            self.finish_edit(True)
        elif kind == "fecha_texto":
            self.finish_edit(False)
        elif kind == "fecha_separar":
            self.splitting = None
        elif kind == "separa_ok":
            self.start_splitting()
        elif kind == "afinar":
            self.open_tuning()
        elif kind == "fecha_afinar":
            self.tuning = None
        elif kind == "tom":
            self.tuning["steps"] = max(-7, min(7, self.tuning["steps"] + v))
        elif kind == "andamento":
            self.tuning["keep"] = v
        elif kind == "afina_ok":
            self.apply_tuning()
        elif kind == "fecha_juntar":
            self.joining = None
        elif kind == "nada":
            pass
        elif kind == "junta":
            J = self.joining
            J["ids"] = [i for i in J["ids"] if i != v] if v in J["ids"] else J["ids"] + [v]
            if J["prefer"] not in J["ids"]:
                J["prefer"] = self._best_of(J["ids"])
        elif kind == "vale":
            self.joining["prefer"] = v
        elif self.busy:                       # daqui para baixo, mexe na música
            self.notify(tt("Espere terminar o que está sendo feito…"), WARN, 2)
        elif kind == "modo":
            self.set_mode(v)
        elif kind == "editar_linha":
            self.edit_line()
        elif kind == "apagar_linha":
            self.delete_line()
        elif kind == "apagar_letra":
            P.remove_lyrics()
            self.sel_line = None
            self.notify(tt("Letra apagada (Ctrl+Z desfaz). Arraste outro .lrc se quiser trocar."), GOOD, 8)
        elif kind == "solta_linha":
            self.sel_line = None
        elif kind == "limpa" and self.mark:
            src, name = self.ref_stem, tt(P.stems[self.ref_stem].name)
            P.clean(src, v, *self.mark)
            self._reload_audio()
            self.notify(tt("Trecho passado de {0} para {1} (Ctrl+Z desfaz).", name, tt(P.stems[v].name))
                        if v is not None else tt("Trecho silenciado em {0} (Ctrl+Z desfaz).", name), GOOD, 6)
        elif kind == "ouve_trecho" and self.mark:
            self.seek(min(self.mark))
            if not self.engine.running:
                self.key(pg.K_SPACE, 0)
        elif kind == "trilha":
            self.pick_voice(v)
        elif kind == "faixa":
            self.pick_stem(v)
        elif kind == "faixa_e":
            i, self.menu = self.menu, None
            P.link(i, v)
            self.pick_voice(i)
            self.notify(tt("“{0}” agora é a faixa {1}. Se a partitura estiver fora do lugar, clique em Encaixar "
                           "sozinho.", tt(P.score.voices[i].name), tt(P.stems[v].name)) if v is not None else
                        tt("“{0}” ficou sem faixa.", tt(P.score.voices[i].name)), GOOD, 8)
        elif kind == "tambem":
            i, self.menu = self.menu, None
            P.link(i, v, also=True)
            self.pick_voice(P.group_of(i)[0])
        elif kind == "timbre":
            order = ["limpo", "distorcao", ""]
            now = P.tone_label(v)
            P.set_tone(v, order[(order.index(now) + 1) % 3] if now in order else "limpo")
            self.map_changed()
            self.notify(tt("Timbre de “{0}”: {1}", tt(P.score.voices[v].name),
                           tt(TONES[P.tones[v]]) if P.tones[v] else tt("não marcado")), MUTED, 4)
        elif kind == "juntar":
            ids = list(P.group_of(self.voice))
            m = next((m for m in P.merges if m["ids"] == ids), None)
            self.menu = None
            self.joining = {"ids": ids, "prefer": m["prefer"] if m else self._best_of(ids)}
        elif kind == "junta_ok":
            J, self.joining = self.joining, None
            P.join(J["ids"], J["prefer"])
            self.pick_voice(min(J["ids"]))
            self.notify(tt("Trilhas juntadas em “{0}”. As cores mostram o timbre.", tt(P.shown(self.voice).name)), GOOD, 6)
        elif kind == "separar":
            self.joining = None
            P.separate(v)
            self.pick_voice(v)
        elif kind == "corte":
            if P.shift_cut(*v):
                self.map_changed()
                self.notify(tt("Corte mudado de lugar. Ouça para conferir."), MUTED, 4)
        elif kind == "espremidas":
            n = P.crushed_lines()
            P.drop_lines(n)
            self.notify(tt("{0} linhas tiradas da letra (Ctrl+Z desfaz).", len(n)), GOOD, 5)
        elif kind == "alvo":
            self.what = v
        elif kind == "passo":
            self.move_all(v)
        elif kind == "comeca":
            self.start_here()
        elif kind == "termina":
            now = self.engine.now()
            if P.end_at(self.voice, now):
                self.map_changed()
                self.notify(tt("Partitura esticada: a primeira nota ficou no lugar e a última cai aqui."), GOOD, 6)
            else:
                self.notify(tt("Pare a música onde a ÚLTIMA nota desta trilha soa e clique de novo."), WARN, 6)
        elif kind == "soltar":
            P._remember()
            P.pins, P.dirty = [], True
            self.map_changed()
        elif kind == "partes":
            P._remember()
            for j in self.seen_stems():
                P.set_parts(j, v, remember=False)
            self._fix_brush()
        elif kind == "quem":
            shift = pg.key.get_mods() & pg.KMOD_SHIFT
            self.brush = (self.brush ^ v or v) if shift and v and v != self.full() else v
        elif kind == "revezar":
            self.take_turns(v)

    def edit_line(self):
        if self.sel_line is None or self.sel_line >= len(self.P.lyrics_raw):
            return
        self.engine.pause()
        self.editing = ui.Field(self.P.lyrics_raw[self.sel_line].text, limit=200)
        self.pg.key.start_text_input()

    def finish_edit(self, keep: bool):
        field, self.editing = self.editing, None
        if keep and field and field.value.split() and field.value != self.P.lyrics_raw[self.sel_line].text:
            self.P.set_line_text(self.sel_line, field.value)
            self.notify(tt("Texto da linha mudado (Ctrl+Z desfaz)"), MUTED, 4)

    def delete_line(self):
        if self.sel_line is None or self.sel_line >= len(self.P.lyrics_raw):
            return
        self.P.drop_lines([self.sel_line])
        self.sel_line = None
        self.notify(tt("Linha apagada (Ctrl+Z desfaz)"), MUTED, 4)

    def _reload_audio(self):
        """Depois de mudar o som: refaz o que se ouve, sem sair do lugar."""
        now = self.engine.now()
        self._load_audio()
        self.refresh_guide(force=True)
        self.engine.seek(now)

    def _best_of(self, ids: list[int]) -> int | None:
        """Quando tocam juntas, o palpite: a guitarra com distorção (o solo), senão a primeira."""
        dirty = [i for i in sorted(ids) if self.P.tone_label(i) == "distorcao"]
        return (dirty or sorted(ids) or [None])[0] if len(ids) > 1 else None

    def move_all(self, dt: float):
        """Anda com a partitura, a letra ou as duas (`dt` > 0 = mais tarde)."""
        P, what = self.P, self.target()
        if what is None:
            return
        P._remember()
        if what != "letra":
            P.shift_score(dt)
        if what != "partitura":
            P.lyric_offset_ms -= round(dt * 1000)
            P.dirty = True
        self.map_changed()
        self.notify(self._moved_text(what, dt), MUTED, 3)

    def _moved_text(self, what: str, dt: float) -> str:
        name = dict(self.targets()).get(what, "")
        t = f"{abs(dt):.2f}".replace(".", decimal_mark())
        return tt("{0}: {1} s mais tarde", name, t) if dt > 0 else tt("{0}: {1} s mais cedo", name, t)

    def start_here(self):
        """A 1ª nota da trilha (ou a 1ª linha da letra) passa a cair onde a música está parada."""
        P, what, now = self.P, self.target(), self.engine.now()
        if what is None:
            return
        if what == "letra":
            first = P.lyric_lines()[0].start
        else:
            span = P.voice_span(self.voice)
            if span is None:
                self.notify(tt("Esta trilha não tem notas."), WARN, 4)
                return
            first = float(P.timemap(span[0]))
        self.move_all(now - first)
        self.notify(tt("Pronto: o começo ficou aqui. Ouça para conferir."), GOOD, 6)

    def take_turns(self, how: str):
        P = self.P
        if how == "frase":
            spans = P.phrase_spans(self.ref_stem, self.voice)
        else:
            bars = [a for _s, a, _n in self.downbeats()] or [t for t, d in P.beats if d]
            cut = bars[::4]
            spans = list(zip(cut, cut[1:] + [self.song_len()]))
        if len(spans) < 2:
            self.notify(tt("Não achei frases nesta faixa. Marque à mão, clicando na linha DIVISÃO.") if how == "frase"
                        else tt("Não achei os compassos desta música."), WARN, 6)
            return
        P._remember()
        for j in self.seen_stems():
            n = P.alternate(j, spans, remember=False)
        self.notify(tt("{0} trechos revezados. Mude os que quiser na linha DIVISÃO.", n), GOOD, 6)

    def seek(self, t: float):
        t = max(0.0, min(self.song_len(), t))
        self.engine.seek(t)
        vis = self.view_w / self.pps
        if not (self.view_t0 <= t <= self.view_t0 + vis):
            self.view_t0 = max(-1.0, t - vis / 3)

    def redo_auto(self):
        P = self.P

        def job():
            rep = []
            if P.stems and P.score:
                rep.append(("score", self._align()))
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
        self.run_bg(lambda: (self.progress(tt("Gravando…")), P.save(self.progress))[1],
                    lambda done: (self._reload_audio(),
                                  self.notify(tt("Salvo: ") + "; ".join(done or [tt("nada a gravar")])
                                              + tt(". Pode abrir a música no OpenJam."), GOOD, 12)))

    def browse(self, slot: str):
        exts = {"faixas": (".zip",) + S.AUDIO_IN, "partitura": S.SCORE_EXTS, "letra": S.LYRIC_EXTS}[slot]
        title = {"faixas": tt("Faixas (.zip) ou a música (.mp3)"), "partitura": tt("Partitura"),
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
        if what is not None:
            if button == 1:
                self.press(what)
            return
        for key, r in self.slots.items():
            if r.collidepoint(pos):
                if button == 1 and not self.busy:
                    self.browse(key)
                return
        L = self.lanes()
        if self.busy or not (L["régua"].top <= y <= L["Cantores"].bottom and L["régua"].left <= x):
            return
        if L["Letra"].collidepoint(pos) and button == 1 and self._line_at(x) is None:
            self.sel_line = None
        if self.mode == "limpar" and button == 1 and L["Gravação"].collidepoint(pos):
            self.sel_line = None
            self.drag = ("mark", self.t_of(x), x, False)
            return
        if self.mode == "tudo" and button == 1:
            what = self._grab(L, pos)
            if what:
                self.P._remember()
                self.drag = ("all", ([list(p) for p in self.P.pins], self.P.lyric_offset_ms, what), x, False)
                return
        if self.mode != "tudo" and L["Partitura"].collidepoint(pos) and button == 1:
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
        if self.mode != "tudo" and L["régua"].top <= y <= L["Gravação"].bottom:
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
            if self.ref_stem is None:
                return
            if self.mode != "dividir":
                self.set_mode("dividir")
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

    def _grab(self, L, pos) -> str | None:
        """No modo "mover tudo", o que o arrasto pega: a faixa sob o mouse (ou as duas)."""
        ids = [i for i, _ in self.targets()]
        what = next((w for lane, w in (("Partitura", "partitura"), ("Letra", "letra"))
                     if L[lane].collidepoint(pos) and w in ids), None)
        return "ambas" if what and self.what == "ambas" and "ambas" in ids else what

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

    def _line_at(self, x: float):
        """A linha da letra que está mesmo sob o x (None no vazio)."""
        t = self.t_of(x)
        return next((i for i, ln in enumerate(self.P.lyric_lines()) if ln.start <= t <= ln.end), None)

    def mouse_move(self, pos):
        kind, ref, x0, moved = self.drag
        x = pos[0]
        if abs(x - x0) >= 3:
            moved = True
        self.drag = (kind, ref, x0, moved)
        if not moved:
            return
        if kind == "all":
            pins, off, what = ref
            dt = round((x - x0) / self.pps, 3)
            if what != "letra":
                self.P.shift_score(dt, pins)
            if what != "partitura":
                self.P.lyric_offset_ms = off - round(dt * 1000)
                self.P.dirty = True
            self.map_changed()
            self.notify(self._moved_text(what, dt), TEXT, 3)
        elif kind == "mark":
            self.mark = tuple(sorted((max(0.0, ref), max(0.0, self.t_of(x)))))
        elif kind == "bar":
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

    def _edges(self) -> list[float]:
        """Onde os trechos da divisão encostam: as frases da faixa e os compassos."""
        spans = self.P.phrase_spans(self.ref_stem, self.voice)
        out = [a for a, _b in spans] + [b for _a, b in spans[-1:]]
        if self.P.stems[self.ref_stem].kind != "voz" or not spans:
            out += [a for _s, a, _n in self.downbeats()] or [t for t, d in self.P.beats if d]
        return sorted(out)

    def _phrase_at(self, t: float):
        """O trecho que um clique marca: a frase sob o mouse (sem frases, o compasso)."""
        spans = self.P.phrase_spans(self.ref_stem, self.voice)
        if not spans:
            e = self._edges()
            spans = list(zip(e, e[1:]))
        return next(((a, b) for a, b in spans if a <= t < b), None)

    def _snap(self, t: float) -> float:
        """Encosta a borda do trecho no começo de uma frase ou compasso, se estiver perto."""
        near = min(self._edges(), key=lambda e: abs(e - t), default=t)
        return near if abs(near - t) < 10 / self.pps else t

    def mouse_up(self, pos):
        kind, ref, x0, moved = self.drag
        self.drag = None
        if kind == "mark":
            if not moved:
                self.mark = None
                self.seek(self.t_of(pos[0]))
            return
        if kind == "all":
            if not moved:                     # só um clique: vai para esse ponto (na letra: escolhe a linha)
                self.P.history.pop()
                k = self._line_at(pos[0]) if self.lanes()["Letra"].collidepoint(pos) else None
                self.sel_line = k
                if k is None:
                    self.seek(self.t_of(pos[0]))
            return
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
                span = self._phrase_at(ref)
                if span is None:
                    self.P.history.pop()
                    self.notify(tt("Arraste para marcar um trecho."), MUTED, 3)
                    return
                a, b = span
            for j in self.seen_stems():
                self.P.paint(j, a, b, self.brush, remember=False)
            self.notify(tt("{0}: {1:.1f}–{2:.1f} s", self.part_name(self.brush), min(a, b), max(a, b))
                        .replace(".", decimal_mark()), MUTED, 4)
            return
        if kind == "bar":
            if not moved:   # clique: fixa o compasso onde está
                self.P.pin(ref, self.P.timemap(ref), remember=False)
                self.notify(tt("Compasso fixado: as correções dos lados não passam dele"), MUTED, 3)
            elif len(self.P.pins) == 1:
                self.notify(tt("A partitura inteira andou junto. Para mexer só num trecho, clique antes nos "
                               "compassos que já estão certos: eles ficam presos."), MUTED, 8)
            else:
                self.notify(tt("Trecho corrigido entre os compassos fixos — ouça com ESPAÇO; "
                               "botão direito solta o compasso"), MUTED, 5)
            self.map_changed()
        elif kind == "line":
            k, base = ref
            if not moved:
                self.sel_line, self.sel = self._line_at(pos[0]), None
                return
            dt = self.P.line_shift[k] - base[k]
            n = k + 1
            last = n == len(self.P.lyrics_raw)
            self.notify(tt("Linha {0}", n) + ("" if last else tt(" e as seguintes")) +
                        tt(" {0:.0f} ms mais {1}", abs(dt) * 1000, tt("tarde") if dt > 0 else tt("cedo"))
                        + (tt("; as anteriores ficaram no lugar") if n > 1 else "")
                        + tt(" (Ctrl+Z desfaz)"), MUTED, 5)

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
        if self.engine.running and not self.drag:
            now = self.engine.now()
            vis = self.view_w / self.pps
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
            L = self.lanes()
            if self.mode == "tudo":            # a mão: dá para pegar e arrastar tudo
                edge = False
                grab = self.drag and self.drag[0] == "all" or self._grab(L, (x, y))
            else:
                grab = self.mode == "trechos" and L["Gravação"].collidepoint((x, y)) and \
                    self._hit_bar(x) is not None
            if self.hits.at((x, y)) is not None and not self.drag:
                edge = grab = False
            want = pg.SYSTEM_CURSOR_SIZEWE if edge or grab else pg.SYSTEM_CURSOR_ARROW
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
