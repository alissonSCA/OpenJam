"""Editar partitura (Modo Professor): escrever e corrigir músicas, uma trilha por vez.

Cada instrumento aparece como o aluno o vê: cordas com o número da casa (guitarra e baixo), alturas
(voz e teclado) e peças (bateria). Clicar põe uma nota, arrastar move, a borda direita estica, o
botão direito apaga. Embaixo fica o que se pode mudar na nota escolhida: as casas do braço ou a
sílaba. A partitura em si (ler, gravar, afinação) está em `partitura.py`.
"""
from __future__ import annotations

import os
import re
import threading
import time
from typing import Optional

import numpy as np
import pygame

from . import drums as dr, partitura as P, ui
from .app import BG, MUTED, TEXT, H, W, dim, string_colors
from .audio_io import synth_voice
from .engine import AudioEngine, Track as Sound
from .guitar import profile_for, synth_pluck
from .i18n import TDict, TList, tt
from .partitura import STRINGED, TPQ, ENote, Score, Track
from .pitch import midi_to_name

KIND_NAME = TDict({"voz": "Voz", "guitarra": "Guitarra", "baixo": "Baixo", "teclado": "Teclado", "bateria": "Bateria"})
KIND_COLOR = {"voz": (90, 170, 255), "guitarra": (255, 150, 90), "baixo": (150, 130, 255), "teclado": (90, 220, 170),
              "bateria": (255, 110, 160)}
STEPS = [(4.0, "4"), (2.0, "2"), (1.0, "1"), (0.5, "½"), (0.25, "¼")]           # duração, em tempos
METERS = [(2, 4), (3, 4), (4, 4), (6, 8)]
# afinações prontas: quanto cada corda muda em relação à padrão (da grave à aguda; a 1ª é a mais grave)
PRESETS = TList(["Padrão", "½ tom abaixo", "1 tom abaixo", "Drop D", "Drop D, ½ tom abaixo"])
PRESET_SHIFT = [(0, 0), (-1, -1), (-2, -2), (-2, 0), (-3, -1)]                    # (corda grave, as outras)
X0, X1, Y0, Y1 = 326, W - 20, 142, 588                                            # a área das notas
SIDE = 226
SR = 44100
HINTS = {
    "cordas": lambda: tt("Clique numa corda para pôr uma nota e escolha a casa. Arraste para mover; puxe a ponta "
                         "direita para alongar; botão direito apaga."),
    "alturas": lambda: tt("Clique para pôr uma nota. Arraste para mover ou mudar a altura; puxe a ponta direita para "
                          "alongar; botão direito apaga."),
    "voz": lambda: tt("Clique para pôr uma nota. Arraste para mover ou mudar a altura. Clique duas vezes numa nota para "
                      "escrever a sílaba."),
    "bateria": lambda: tt("Clique na linha de uma peça para pôr uma batida. Botão direito apaga."),
}


def note_name(p: int) -> str:
    return midi_to_name(p, pt=True)


def tuning_name(tuning) -> str:
    """"Padrão", "½ tom abaixo"… ou as notas das cordas."""
    std = {6: P.GTR_STD, 4: P.BASS_STD, 5: P.BASS5_STD}.get(len(tuning))
    if std:
        for name, (low, rest) in zip(PRESETS, PRESET_SHIFT):
            if tuple(m + (rest if i else low) for i, m in enumerate(std)) == tuple(tuning):
                return name
    return " ".join(re.sub(r"-?\d+$", "", note_name(m)) for m in tuning)


def music_dir() -> str:
    """A pasta de músicas do OpenJam (a que aparece no menu do aluno)."""
    home = os.path.expanduser("~")
    for d in ("Músicas", "Music", "Música"):
        if os.path.isdir(os.path.join(home, d)):
            return os.path.join(home, d, "OpenJam")
    return os.path.join(home, "Music", "OpenJam")


class ScoreEditor(ui.Screen):
    def __init__(self, engine: Optional[AudioEngine] = None, path: Optional[str] = None,
                 track: int = 0, at: Optional[float] = None):
        """`track` e `at` (segundos da partitura): onde abrir, quando se vem de Preparar música."""
        super().__init__()
        self.caption = tt("OpenJam — editar partitura")
        self.engine = engine or AudioEngine(SR)
        self.score: Optional[Score] = None
        self.busy = ""
        self._done = None
        self.saved = False
        self._reset()
        if path:
            self.open(path, track, at)

    def _reset(self):
        self.cur = 0                       # trilha mostrada
        self.sel: set[ENote] = set()
        self.step, self.triplet = 1.0, False
        self.view, self.ppq = -TPQ / 4, 90.0    # 1º tick à vista; pontos por semínima
        self.cursor = 0                    # onde o som começa
        self.undo_stack: list = []
        self.redo_stack: list = []
        self.clip: list[ENote] = []
        self.drag: Optional[dict] = None
        self.modal: Optional[dict] = None
        self.dirty = False
        self.solo, self.click = True, False
        self.typing: Optional[ENote] = None      # nota cuja sílaba está sendo escrita
        self._digit = (0.0, None)
        self._last_click = (0.0, None)
        self._sounds: dict = {}
        self._range = (48, 72)
        self.track_scroll = 0

    # ----------------------------------------------------------------- arquivo
    @property
    def track(self) -> Optional[Track]:
        return self.score.tracks[self.cur] if self.score and self.score.tracks else None

    def open(self, path: str, track: int = 0, at: Optional[float] = None):
        def job():
            return P.open_score(path)

        def done(sc):
            self._reset()
            self.score = sc
            self.cur = max(0, min(track, len(sc.tracks) - 1))
            self._fit_range()
            if at is not None:
                self.cursor = sc.bars[sc.bar_at(int(sc.ticks(at)))][0]
                self.view = self.cursor - TPQ // 2
                return
            first = min((n.t for n in self.track.notes), default=0) if self.track else 0
            self.view = max(0, sc.bars[sc.bar_at(first)][0] - TPQ // 2)
            self.cursor = sc.bars[sc.bar_at(first)][0]
        self._run(tt("Abrindo…"), job, done)

    def _run(self, label: str, job, done):
        """Faz `job` numa thread (abrir e gravar podem demorar) e chama `done` na tela."""
        box: dict = {}

        def work():
            try:
                box["ok"] = job()
            except Exception as e:                           # vira aviso na tela
                box["err"] = e
        self.busy, self._done = label, (box, done)
        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def wait(self):
        """(testes) espera o que está sendo feito."""
        while self.busy:
            self._thread.join()
            self.tick()

    def tick(self):
        if self.busy and not self._thread.is_alive():
            (box, done), self.busy, self._done = self._done, "", None
            e = box.get("err")
            if isinstance(e, P.NoScore):
                self.notify(tt("Este pacote só tem as faixas de áudio. Junte uma partitura em Preparar música, ou comece "
                               "uma do zero."), 9, ui.AMBER)
            elif isinstance(e, P.SaveError):
                self.notify(tt("Não gravei: a partitura não ficou igual ao ser lida de volta ({0}). O arquivo antigo está "
                               "intacto.", e), 10, ui.RED)
            elif e is not None:
                self.notify(tt("Não consegui: {0}", e), 8, ui.AMBER)
            else:
                done(box.get("ok"))
        if self.engine.running and self.score:
            now = self.score.ticks(self.engine.now())
            if self.engine.now() > self.engine.duration + 0.1:
                self.stop()
            elif self.x(now) > X1 - 90 or self.x(now) < X0:
                self.view = now - TPQ // 2

    def pick(self):
        path = ui.ask_file(self, tt("Partitura ou pacote de faixas"), (*P.SCORE_EXT, ".zip"))
        if path:
            self.leave_to(("abrir", path))

    def leave_to(self, what):
        """Faz `what` (abrir outra, sair); com mudanças não gravadas, pergunta antes."""
        if self.dirty and any(tr.notes for tr in self.score.tracks):
            self.modal = {"id": "sair", "depois": what}
            return None
        return self._go(what)

    def _go(self, what):
        self.modal, self.dirty = None, False
        if isinstance(what, tuple):
            self.open(what[1])
            return None
        return what

    def new(self, kind: str):
        self._reset()
        self.score = P.new_score(kind, "", str(KIND_NAME[kind]))
        self._fit_range()

    def save(self, then=None):
        sc = self.score
        if not any(tr.notes for tr in sc.tracks):
            self.notify(tt("Ainda não há notas para gravar."), 4, ui.AMBER)
            return
        if not sc.path:
            if not sc.title.strip():
                self.open_modal("musica", gravar=True, depois=then)
                return
            name = re.sub(r'[\\/:*?"<>|]+', " ", sc.title).strip() or "partitura"
            base, k = os.path.join(music_dir(), name), 1
            while os.path.exists(base + (f" ({k})" if k > 1 else "") + ".musicxml"):
                k += 1
            sc.path = base + (f" ({k})" if k > 1 else "") + ".musicxml"
            fresh = True
        else:
            fresh = False
        self.stop()

        def job():
            try:
                return P.save_score(sc)
            except Exception:
                if fresh:
                    sc.path = None
                raise

        def done(path):
            self.dirty, self.saved = False, True
            self.notify(tt("Gravado em {0}", path), 6, ui.GREEN)
            if then is not None:
                got = self._go(then)
                self._leaving = got
        self._run(tt("Gravando…"), job, done)

    _leaving = None

    # ---------------------------------------------------------------- desfazer
    def remember(self):
        self.undo_stack.append(self.score.snapshot())
        del self.undo_stack[:-60]
        self.redo_stack.clear()
        self.dirty = True

    def undo(self, redo: bool = False):
        a, b = (self.redo_stack, self.undo_stack) if redo else (self.undo_stack, self.redo_stack)
        if not a:
            return
        b.append(self.score.snapshot())
        self.score.restore(a.pop())
        self.sel, self.typing, self.dirty = set(), None, True
        self.cur = max(0, min(self.cur, len(self.score.tracks) - 1))
        self._fit_range()

    # ----------------------------------------------------------------- medidas
    def x(self, tick: float) -> float:
        return X0 + (tick - self.view) / TPQ * self.ppq

    def tick_at(self, x: float) -> float:
        return self.view + (x - X0) / self.ppq * TPQ

    @property
    def grid(self) -> int:
        g = int(self.step * TPQ)
        return g * 2 // 3 if self.triplet else g

    def snap(self, tick: float, near: bool = False) -> int:
        """O ponto da grade: o quadradinho em que se clicou, ou o mais perto."""
        sc = self.score
        sc.ensure_bars(int(max(0, tick)) + 1)
        a, z = sc.bars[sc.bar_at(int(max(0, tick)))][:2]
        g = min(self.grid, z - a)
        return a + int((max(0, tick) - a) / g + (0.5 if near else 0)) * g

    def _fit_range(self):
        """Voz e teclado: as alturas à vista (as da trilha, com folga)."""
        tr = self.track
        ps = [n.p for n in tr.notes] if tr else []
        lo, hi = (min(ps), max(ps)) if ps else (60, 72)
        lo, hi = lo - 3, hi + 3
        while hi - lo < 24:
            lo, hi = lo - 1, hi + 1
        self._range = (max(0, lo), min(127, hi))

    def shown(self) -> list[ENote]:
        """As notas à vista: percussão que o OpenJam não usa (pandeiro…) fica guardada, sem aparecer."""
        tr = self.track
        return [n for n in tr.notes if dr.lane_of(n.p)] if tr.kind == "bateria" else tr.notes

    def rows(self) -> int:
        tr = self.track
        return (len(tr.tuning) if tr.kind in STRINGED else len(dr.LANE_IDS) if tr.kind == "bateria"
                else self._range[1] - self._range[0] + 1)

    def row_h(self) -> float:
        return (Y1 - Y0) / self.rows()

    def y_of(self, n: ENote) -> float:
        """Meio da linha da nota."""
        tr = self.track
        if tr.kind in STRINGED:
            r = n.string - 1
        elif tr.kind == "bateria":
            r = dr.LANE_IDS.index(dr.lane_of(n.p))
        else:
            r = self._range[1] - n.p
        return Y0 + (r + 0.5) * self.row_h()

    def row_at(self, y: float) -> int:
        return max(0, min(self.rows() - 1, int((y - Y0) / self.row_h())))

    def note_at(self, pos) -> Optional[ENote]:
        x, y = pos
        best = None
        for n in self.shown():
            x0 = self.x(n.t)
            left = 15 if self.track.kind in (*STRINGED, "bateria") else 0
            if x0 - left <= x <= max(self.x(n.end), x0 + 12) and abs(self.y_of(n) - y) <= max(self.row_h() / 2, 8):
                if best is None or abs(self.x(best.t) - x) > abs(x0 - x):
                    best = n
        return best

    # --------------------------------------------------------------------- som
    def _beep(self, n: ENote):
        kind = self.track.kind
        if kind == "bateria":
            lane = dr.lane_of(n.p)
            if lane:
                self.engine.play_sfx(0.5 * dr.piece_sound(lane, SR))
        else:
            self.engine.play_sfx(synth_pluck(n.p, 0.45, SR, amp=0.3, decay=0.5))

    def _sound(self, tr: Track) -> np.ndarray:
        sc = self.score
        key = (tr.kind, tuple(sc.tempos), tuple((n.t, n.d, n.p) for n in tr.notes))
        got = self._sounds.get(id(tr))
        if got is None or got[0] != key:
            v = sc.to_voice(tr)
            dur = sc.seconds(sc.used_end()) + 1
            x = dr.render_drum_voice(v, dur, SR, 0.35) if tr.kind == "bateria" else synth_voice(
                v, dur, SR, 0.16, timbre="pluck" if tr.kind in STRINGED else "soft")
            got = self._sounds[id(tr)] = (key, x)
        return got[1]

    def play(self):
        if self.engine.running:
            self.stop()
            return
        sc, eng = self.score, self.engine
        with eng._lock:
            eng.tracks = []
        for tr in [self.track] if self.solo else sc.tracks:
            if tr.notes:
                eng.add(Sound(tr.name, self._sound(tr)))
        if self.click:
            out = np.zeros(int((sc.seconds(sc.end) + 1) * SR), np.float32)
            t = np.arange(int(0.03 * SR)) / SR
            for a, z, num, unit in sc.bars:
                for k in range(num):
                    i = int(sc.seconds(a + k * 4 * TPQ // unit) * SR)
                    tick = 0.35 * np.sin(2 * np.pi * (1600 if k == 0 else 1100) * t) * np.exp(-t / 0.008)
                    out[i:i + len(t)] += tick[: len(out) - i].astype(np.float32)
            eng.add(Sound("Clique", out))
        if not eng.tracks:
            return
        if self.cursor >= sc.used_end():
            self.cursor = 0
        eng.seek(sc.seconds(self.cursor))
        eng.play()

    def stop(self):
        self.engine.pause()

    def close(self):
        self.engine.close()

    # ------------------------------------------------------------------ mudanças
    def add_note(self, pos) -> ENote:
        tr, t = self.track, self.snap(self.tick_at(pos[0]))
        n = ENote(t, self.grid, 60)
        r = self.row_at(pos[1])
        self.remember()
        if tr.kind in STRINGED:
            n.string, n.fret = r + 1, 0
            n.p = P.open_midi(tr.tuning, n.string)
        elif tr.kind == "bateria":
            n.p, n.d = dr.LANE_NOTE[dr.LANE_IDS[r]], TPQ // 4
        else:
            n.p = self._range[1] - r
        tr.notes.append(n)
        tr.sort()
        self.score.ensure_bars(n.end)
        self.sel, self.typing = {n}, None
        self._beep(n)
        return n

    def delete(self, notes=None):
        notes = set(notes if notes is not None else self.sel)
        if notes:
            self.remember()
            self.track.notes = [n for n in self.track.notes if n not in notes]
            self.sel -= notes
            self.typing = None

    def set_fret(self, fret: int):
        tr = self.track
        if tr.kind in STRINGED and self.sel and 0 <= fret <= P.MAX_FRET:
            self.remember()
            for n in self.sel:
                n.fret, n.p = fret, P.open_midi(tr.tuning, n.string) + fret
            tr.sort()
            self._beep(next(iter(self.sel)))

    def nudge(self, up: int = 0, right: int = 0):
        """Setas: altura (casa, peça) e tempo da seleção."""
        tr, ns = self.track, self.sel
        if right and min(n.t for n in ns) + right < 0:
            return
        if tr.kind in STRINGED and not all(0 <= n.fret + up <= P.MAX_FRET for n in ns):
            return
        self.remember()
        for n in ns:
            n.t += right
            if tr.kind == "bateria" and up:
                i = dr.LANE_IDS.index(dr.lane_of(n.p) or "caixa") - (1 if up > 0 else -1)
                n.p = dr.LANE_NOTE[dr.LANE_IDS[max(0, min(len(dr.LANE_IDS) - 1, i))]]
            elif up:
                n.p = max(12, min(115, n.p + up))
                if tr.kind in STRINGED:
                    n.fret += up
        tr.sort()
        self.score.ensure_bars(max(n.end for n in ns))
        if up:
            self._grow_range()
            self._beep(next(iter(ns)))

    def _grow_range(self):
        ps = [n.p for n in self.sel]
        self._range = (min(self._range[0], *ps), max(self._range[1], *ps))

    def copy(self) -> bool:
        if self.sel:
            self.clip = [self._clone(n) for n in sorted(self.sel, key=lambda n: n.t)]
        return bool(self.sel)

    @staticmethod
    def _clone(n: ENote, dt: int = 0) -> ENote:
        return ENote(n.t + dt, n.d, n.p, n.lyric, n.string, n.fret, n.legato, n.bend, n.tone, n.hand)

    def paste(self, at: int):
        """Cola em `at`, mantendo o lugar da primeira nota dentro do seu compasso."""
        tr = self.track
        if not self.clip:
            return
        bad = (self.clip[0].string is None) != (tr.kind not in STRINGED)
        dt = at - self.clip[0].t
        new = [self._clone(n, dt) for n in self.clip]
        self.remember()
        tr.notes += new
        if bad or tr.kind in STRINGED and any(n.string > len(tr.tuning) for n in new):
            for n in new:
                n.string = n.fret = None
            if tr.kind in STRINGED:
                P.place(tr, new)
        tr.sort()
        self.sel = set(new)
        self.score.ensure_bars(max(n.end for n in new))

    def repeat(self):
        """Repete a seleção logo depois dela, no compasso seguinte."""
        if not self.copy():
            return
        sc = self.score
        a, b = sc.bar_at(min(n.t for n in self.sel)), sc.bar_at(max(n.end - 1 for n in self.sel))
        size = b - a + 1
        sc.ensure_bars(sc.bars[b][1] + 1)
        while len(sc.bars) <= b + size:
            sc.ensure_bars(sc.end + 1)
        self.paste(self.clip[0].t + sc.bars[a + size][0] - sc.bars[a][0])
        end = max(n.end for n in self.sel)
        if self.x(end) > X1:
            self.view = sc.bars[a + size][0] - TPQ // 2

    # ------------------------------------------------------------------- janelas
    def open_modal(self, mid: str, **kw):
        self.stop()
        self.typing = None
        m = self.modal = {"id": mid, **kw}
        tr, sc = self.track, self.score
        if mid == "afinacao":
            m.update(tuning=list(tr.tuning), keep="som")
        elif mid == "tom":
            m.update(shift=0)
        elif mid == "musica":
            m.update(titulo=ui.Field(sc.title, 80, tt("Nome da música")), artista=ui.Field(sc.artist, 80, tt("Artista")),
                     bpm=sc.tempos[0][1], focus="titulo")

    def _modal_click(self, what):
        m, tr, sc = self.modal, self.track, self.score
        kind, v = what if isinstance(what, tuple) else (what, None)
        if kind == "cancela":
            self.modal = None
        elif m["id"] == "sair":
            if kind == "gravar":
                then, self.modal = m["depois"], None
                self.save(then)
            elif kind == "sem_gravar":
                return self._go(m["depois"])
        elif m["id"] == "nova" and kind == "tipo":
            self.modal = None
            self.remember()
            n = sum(t.kind == v for t in sc.tracks)
            sc.tracks.append(Track(v, str(KIND_NAME[v]) + (f" {n + 1}" if n else ""), tuning=P.STD.get(v)))
            self.pick_track(len(sc.tracks) - 1)
        elif m["id"] == "instrumento" and kind == "tipo":
            self.modal = None
            if v != tr.kind:
                self.remember()
                moved = P.change_kind(tr, v)
                self.sel = set()
                self._fit_range()
                msg = tt("“{0}” agora é {1}.", tr.name, KIND_NAME[v])
                self.notify(msg + (" " + tt("{0} notas mudaram de oitava para caber.", moved) if moved else ""), 7, ui.GREEN)
        elif m["id"] == "apagar" and kind == "sim":
            self.modal = None
            self.remember()
            del sc.tracks[self.cur]
            self.pick_track(max(0, self.cur - 1))
        elif m["id"] == "afinacao":
            if kind == "corda":
                i, d = v
                if 15 <= m["tuning"][i] + d <= 76:
                    m["tuning"][i] += d
                self._string_sound(m["tuning"][i])
            elif kind == "ouvir_corda":
                self._string_sound(m["tuning"][v])
            elif kind == "pronta":
                std = {6: P.GTR_STD, 4: P.BASS_STD, 5: P.BASS5_STD}[len(m["tuning"])]
                low, rest = PRESET_SHIFT[v]
                m["tuning"] = [s + (rest if i else low) for i, s in enumerate(std)]
            elif kind == "cordas":
                m["tuning"] = list(P.BASS5_STD if v == 5 else P.BASS_STD)
                m["keep"] = "som"
            elif kind == "fica":
                m["keep"] = v
            elif kind == "aplicar":
                self.modal = None
                if tuple(m["tuning"]) != tuple(tr.tuning):
                    self.remember()
                    moved = P.retune(tr, m["tuning"], m["keep"])
                    self.notify(tt("Afinação de “{0}”: {1}.", tr.name, tuning_name(tr.tuning)) + (
                        " " + tt("{0} notas mudaram de oitava para caber.", moved) if moved else ""), 7, ui.GREEN)
        elif m["id"] == "tom":
            if kind == "mais" and -24 <= m["shift"] + v <= 24:
                m["shift"] += v
            elif kind == "aplicar":
                self.modal = None
                if m["shift"]:
                    self.remember()
                    P.shift(tr, m["shift"])
                    self._fit_range()
                    self.notify(tt("“{0}” mudou {1} semitons.", tr.name, f"{m['shift']:+d}"), 6, ui.GREEN)
        elif m["id"] == "musica":
            if kind in ("titulo", "artista"):
                m["focus"] = kind
            elif kind == "bpm":
                m["bpm"] = max(30, min(300, m["bpm"] + v))
            elif kind == "compasso":
                m["compasso"] = v
            elif kind == "aplicar":
                self.modal = None
                self.remember()
                sc.title, sc.artist = m["titulo"].value.strip(), m["artista"].value.strip()
                k = m["bpm"] / sc.tempos[0][1]
                if not sc.package and abs(k - 1) > 1e-6:           # os outros andamentos acompanham
                    sc.tempos = [(t, b * k) for t, b in sc.tempos]
                    sc.tempo_changed()
                if m.get("compasso") and m["compasso"] != sc.bars[0][2:]:
                    sc.set_meter(*m["compasso"])
                if m.get("gravar") and sc.title:
                    self.save(m.get("depois"))
        return None

    def _string_sound(self, p: int):
        self.engine.play_sfx(synth_pluck(p, 1.2, SR, amp=0.4))

    def pick_track(self, i: int):
        self.stop()
        self.cur, self.sel, self.typing = max(0, min(i, len(self.score.tracks) - 1)), set(), None
        self._fit_range()

    # ------------------------------------------------------------------- eventos
    def handle_event(self, ev):
        if self._leaving is not None:
            return self._leaving
        if ev.type == getattr(pygame, "DROPFILE", -1) and not self.busy:
            return self.leave_to(("abrir", ev.file))
        if self.busy:
            return None
        if self.modal:
            return self._modal_event(ev)
        if ev.type == pygame.MOUSEBUTTONDOWN:
            return self.mouse_down(ev)
        if self.score is None:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_o:
                self.pick()
            return None
        if ev.type == pygame.MOUSEMOTION and self.drag:
            self.mouse_move(ev.pos)
        elif ev.type == pygame.MOUSEBUTTONUP and self.drag:
            self.mouse_up()
        elif ev.type == pygame.MOUSEWHEEL:
            if pygame.key.get_mods() & pygame.KMOD_CTRL:
                self.zoom(1.2 ** ev.y, pygame.mouse.get_pos()[0])
            elif pygame.mouse.get_pos()[0] < X0 - 90:
                self.track_scroll = max(0, self.track_scroll - ev.y)
            else:
                self.scroll_by(-(ev.y or -ev.x) * TPQ * 90 / self.ppq)
        elif ev.type == pygame.TEXTINPUT and self.typing is not None:
            self._type(ev.text)
        elif ev.type == pygame.KEYDOWN:
            return self.key(ev)
        return None

    def _modal_event(self, ev):
        m = self.modal
        field = m.get(m.get("focus")) if m["id"] == "musica" else None
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            return self._modal_click(what) if what else None
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self.modal = None
                return None
            if ev.key == pygame.K_TAB and field:
                m["focus"] = "artista" if m["focus"] == "titulo" else "titulo"
                return None
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return self._modal_click({"sair": "gravar", "apagar": "sim"}.get(m["id"], "aplicar"))
        if field is not None:
            field.handle_event(ev)
        return None

    def scroll_by(self, ticks: float):
        self.view = max(-TPQ / 4, min(self.view + ticks, max(0, self.score.end - TPQ)))

    def zoom(self, k: float, at: float = (X0 + X1) / 2):
        t = self.tick_at(at)
        self.ppq = max(14.0, min(360.0, self.ppq * k))
        self.view = max(-TPQ / 4, t - (at - X0) / self.ppq * TPQ)

    def key(self, ev):
        k, mod = ev.key, ev.mod
        ctrl, shift = mod & (pygame.KMOD_CTRL | pygame.KMOD_META), mod & pygame.KMOD_SHIFT
        if self.typing is not None and not ctrl:
            if k in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER):
                self.typing = None
            elif k == pygame.K_BACKSPACE:
                self.typing.lyric = self.typing.lyric[:-1]
            elif k in (pygame.K_TAB, pygame.K_RIGHT, pygame.K_LEFT):
                self._next_syllable(-1 if shift or k == pygame.K_LEFT else 1)
            return None
        if ctrl:
            if k == pygame.K_s:
                self.save()
            elif k == pygame.K_z:
                self.undo(redo=bool(shift))
            elif k == pygame.K_y:
                self.undo(redo=True)
            elif k == pygame.K_a:
                self.sel = set(self.shown())
            elif k == pygame.K_c:
                self.copy()
            elif k == pygame.K_x and self.copy():
                self.delete()
            elif k == pygame.K_v:
                self.paste(self.cursor)
            elif k == pygame.K_d:
                self.repeat()
            return None
        if k == pygame.K_ESCAPE:
            if self.sel:
                self.sel = set()
                return None
            return self.leave_to("voltar")
        if k == pygame.K_SPACE:
            self.play()
        elif k in (pygame.K_DELETE, pygame.K_BACKSPACE):
            self.delete()
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.track.kind == "voz" and self.sel:
            self.start_typing(min(self.sel, key=lambda n: n.t))
        elif k in (pygame.K_UP, pygame.K_DOWN) and self.sel:
            d = 12 if shift and self.track.kind not in STRINGED else 1
            self.nudge(up=d if k == pygame.K_UP else -d)
        elif k in (pygame.K_LEFT, pygame.K_RIGHT):
            d = self.grid * (1 if k == pygame.K_RIGHT else -1)
            if self.sel:
                self.nudge(right=d)
            else:
                self.cursor = max(0, self.snap(self.cursor, True) + d)
        elif k == pygame.K_HOME:
            self.view, self.cursor = -TPQ / 4, 0
        elif k in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self.scroll_by((1 if k == pygame.K_PAGEDOWN else -1) * (X1 - X0) / self.ppq * TPQ * 0.8)
        elif k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.zoom(1.25)
        elif k in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.zoom(0.8)
        else:
            digit = k - pygame.K_0 if pygame.K_0 <= k <= pygame.K_9 else \
                (k - pygame.K_KP_1 + 1) % 10 if pygame.K_KP_1 <= k <= pygame.K_KP_0 else None
            if digit is not None and self.sel and self.track.kind in STRINGED:
                when, prev = self._digit                    # dois algarismos seguidos: 1 e 2 → casa 12
                now = time.perf_counter()
                two = prev * 10 + digit if prev in (1, 2) and now - when < 1.0 else None
                self._digit = (now, None if two is not None else digit)
                self.set_fret(two if two is not None and two <= P.MAX_FRET else digit)
        return None

    def start_typing(self, n: ENote):
        self.remember()
        self.typing, self.sel = n, {n}
        if not X0 + 20 < self.x(n.t) < X1 - 60:
            self.view = n.t - TPQ

    def _next_syllable(self, d: int):
        ns = self.track.notes
        i = ns.index(self.typing) + d
        if 0 <= i < len(ns):
            self.start_typing(ns[i])
        else:
            self.typing = None

    def _type(self, text: str):
        for ch in text:
            n = self.typing
            if n is None:
                return
            if ch == " ":
                self._next_syllable(1)
            elif ch == "-":                               # a palavra continua na próxima nota
                n.lyric = n.lyric.rstrip("-") + "-"
                self._next_syllable(1)
            elif ch.isprintable() and len(n.lyric) < 24:
                n.lyric = n.lyric.rstrip("-") + ch

    def mouse_down(self, ev):
        what = self.hits.at(ev.pos)
        if ev.button == 3 and what == "area":
            n = self.note_at(ev.pos)
            if n:
                self.delete(self.sel if n in self.sel else {n})
            return None
        if ev.button != 1 or what is None:
            return None
        kind, v = what if isinstance(what, tuple) else (what, None)
        if kind == "voltar":
            return self.leave_to("voltar") if self.score else "voltar"
        if kind == "abrir":
            self.pick()
        elif kind == "zero":
            self.new(v)
        elif kind == "gravar":
            self.save()
        elif kind == "ouvir":
            self.play()
        elif kind == "desfazer":
            self.undo()
        elif kind == "refazer":
            self.undo(redo=True)
        elif kind == "trilha":
            self.pick_track(v)
        elif kind == "janela":
            self.open_modal(v)
        elif kind == "passo":
            self.step = v
            self._resize_sel()
        elif kind == "tercina":
            self.triplet = not self.triplet
            self._resize_sel()
        elif kind == "zoom":
            self.zoom(v)
        elif kind == "repetir":
            self.repeat()
        elif kind == "apagar":
            self.delete()
        elif kind == "so_esta":
            self.solo = not self.solo
        elif kind == "metronomo":
            self.click = not self.click
        elif kind == "casa":
            self.set_fret(v)
        elif kind == "silaba":
            self.start_typing(min(self.sel, key=lambda n: n.t))
        elif kind == "regua":
            self.cursor = max(0, self.snap(self.tick_at(ev.pos[0]), True))
            if self.engine.running:
                self.engine.seek(self.score.seconds(self.cursor))
        elif kind == "mapa":
            self.drag = {"id": "mapa"}
            self.mouse_move(ev.pos)
        elif kind == "area":
            self._press_area(ev.pos)
        return None

    def _resize_sel(self):
        """Trocar a duração com notas escolhidas muda essas notas."""
        if self.sel and self.track.kind != "bateria":
            self.remember()
            for n in self.sel:
                n.d = self.grid
            self.score.ensure_bars(max(n.end for n in self.sel))

    def _press_area(self, pos):
        n, shift = self.note_at(pos), pygame.key.get_mods() & pygame.KMOD_SHIFT
        self.typing = None
        now, (when, prev) = time.perf_counter(), self._last_click
        self._last_click = (now, n)
        if n is None:
            if shift:
                self.drag = {"id": "laco", "a": pos, "b": pos}
                return
            n = self.add_note(pos)
            self._last_click = (now, n)
            self.drag = {"id": "estica", "n": n, "t": n.end, "moved": True, "new": True}
            return
        if self.track.kind == "voz" and n is prev and now - when < 0.45:
            self.start_typing(n)
            return
        if shift:
            self.sel ^= {n}
            return
        if n not in self.sel:
            self.sel = {n}
        x1 = self.x(n.end)
        edge = self.track.kind != "bateria" and x1 - 9 <= pos[0] and x1 - self.x(n.t) > 18
        self.drag = {"id": "estica" if edge else "move", "n": n, "pos": pos, "moved": False,
                     "was": [(m, m.t, m.d, m.p, m.string, m.fret) for m in self.sel], "row": self.row_at(self.y_of(n))}
        self._beep(n)

    def mouse_move(self, pos):
        d = self.drag
        if d["id"] == "mapa":
            t = (pos[0] - X0) / (X1 - X0) * self.score.end
            self.view = max(-TPQ / 4, t - (X1 - X0) / self.ppq * TPQ / 2)
            return
        if d["id"] == "laco":
            d["b"] = pos
            r = pygame.Rect(min(d["a"][0], pos[0]), min(d["a"][1], pos[1]), abs(pos[0] - d["a"][0]), abs(pos[1] - d["a"][1]))
            self.sel = {n for n in self.shown() if r.left <= self.x(n.t) <= r.right and r.top <= self.y_of(n) <= r.bottom}
            return
        n = d["n"]
        if not d["moved"]:
            if abs(pos[0] - d["pos"][0]) + abs(pos[1] - d["pos"][1]) < 5:
                return
            self.remember()
            d["moved"] = True
        if d["id"] == "estica":
            if self.track.kind == "bateria" or d.get("new") and self.tick_at(pos[0]) < n.t + self.grid:
                return
            n.d = max(self.grid // 2 if n.d < self.grid else self.grid, self.snap(self.tick_at(pos[0]), True) - n.t)
            self.score.ensure_bars(n.end)
            return
        tr, g = self.track, self.grid
        dt = round((pos[0] - d["pos"][0]) / self.ppq * TPQ / g) * g
        dt = max(dt, -min(t for _m, t, *_ in d["was"]))
        dr_ = self.row_at(pos[1]) - d["row"]
        before = n.p, n.string
        for m, t, _d, p, string, fret in d["was"]:
            m.t = t + dt
            if tr.kind in STRINGED:                      # outra corda: a mesma nota, noutra casa
                s = max(1, min(len(tr.tuning), string + dr_))
                f = p - P.open_midi(tr.tuning, s)
                if 0 <= f <= P.MAX_FRET:
                    m.string, m.fret = s, f
            elif tr.kind == "bateria":
                i = dr.LANE_IDS.index(dr.lane_of(p) or "caixa") + dr_
                m.p = dr.LANE_NOTE[dr.LANE_IDS[max(0, min(len(dr.LANE_IDS) - 1, i))]] if dr_ else p
            else:
                m.p = max(12, min(115, p - dr_))
        self.score.ensure_bars(max(m.end for m in self.sel))
        if (n.p, n.string) != before:
            self._beep(n)

    def mouse_up(self):
        self.drag = None
        self.track.sort()

    # -------------------------------------------------------------------- desenho
    def draw(self, s):
        s.fill(BG)
        if self.score is None:
            self._draw_start(s)
        else:
            self._draw_top(s)
            self._draw_tracks(s)
            self._draw_area(s)
            self._draw_map(s)
            self._draw_bottom(s)
        if self.modal:
            self.hits.clear()
            shade = pygame.Surface((W, H), pygame.SRCALPHA)
            shade.fill((8, 9, 14, 190))
            s.blit(shade, (0, 0))
            getattr(self, "_modal_" + self.modal["id"])(s)
        if self.busy:
            self.hits.clear()
            b = pygame.Rect(0, 0, 300, 70)
            b.center = (W // 2, H // 2)
            pygame.draw.rect(s, (46, 51, 72), b, border_radius=16)
            ui.text(s, self.busy, (b.centerx, b.y + 23), 18, bold=True, align="center")
        self.draw_message(s, H - 12)
        if self._leaving is not None:
            pygame.event.post(pygame.event.Event(pygame.USEREVENT))

    def _draw_start(self, s):
        ui.header(s, tt("Editar partitura"), tt("Escreva uma música nova ou corrija uma que já existe."))
        self.back_button(s)
        a = pygame.Rect(40, 130, W - 80, 170)
        pygame.draw.rect(s, ui.PANEL, a, border_radius=18)
        ui.text(s, tt("Abrir"), (a.x + 30, a.y + 24), 24, bold=True)
        ui.paragraph(s, tt("Arraste para cá uma partitura (MusicXML, Guitar Pro, MIDI) ou o zip de uma música. As faixas "
                           "gravadas não mudam."), (a.x + 30, a.y + 62), 700, 16)
        lab = tt("Escolher arquivo…")
        ui.button(s, self.hits, (a.right - 30 - 220, a.centery - 24, 220, 48), lab, "abrir", "O", primary=True, size=17)
        b = pygame.Rect(40, 324, W - 80, 250)
        pygame.draw.rect(s, ui.PANEL, b, border_radius=18)
        ui.text(s, tt("Começar do zero"), (b.x + 30, b.y + 24), 24, bold=True)
        ui.text(s, tt("Para que instrumento? Dá para acrescentar outros depois."), (b.x + 30, b.y + 62), 16, MUTED)
        self._kind_cards(s, P.KINDS, b.x + 30, b.y + 104, b.width - 60, 116, "zero")

    def _kind_cards(self, s, kinds, x, y, width, h, what, on=None):
        w = (width - 14 * (len(kinds) - 1)) / len(kinds)
        for i, k in enumerate(kinds):
            r = pygame.Rect(x + i * (w + 14), y, w, h)
            hover = r.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(s, ui.PANEL_HI if hover or k == on else (32, 36, 50), r, border_radius=14)
            pygame.draw.rect(s, KIND_COLOR[k] if k == on or hover else ui.LINE, r, 2 if k == on else 1, border_radius=14)
            self._icon(s, k, (r.centerx, r.y + h * 0.38), 1.5)
            ui.text(s, KIND_NAME[k], (r.centerx, r.bottom - 34), 17, bold=True, align="center")
            self.hits.add(r, (what, k))

    @staticmethod
    def _icon(s, kind: str, c, k: float = 1.0):
        """Desenho pequeno do instrumento."""
        x, y = c
        col = KIND_COLOR[kind]
        rect, circle, line = pygame.draw.rect, pygame.draw.circle, pygame.draw.line
        if kind == "voz":
            rect(s, col, (x - 4 * k, y - 11 * k, 8 * k, 14 * k), border_radius=int(4 * k))
            pygame.draw.arc(s, TEXT, (x - 8 * k, y - 8 * k, 16 * k, 16 * k), 3.3, 6.12, max(1, int(2 * k)))
            line(s, TEXT, (x, y + 8 * k), (x, y + 12 * k), max(1, int(2 * k)))
        elif kind in STRINGED:
            n = 4 if kind == "baixo" else 6
            for i in range(n):
                yy = y - 9 * k + i * 18 * k / (n - 1)
                line(s, dim(TEXT, 0.55), (x - 14 * k, yy), (x + 14 * k, yy), 1)
            circle(s, col, (x - 5 * k, y - 9 * k + 18 * k / (n - 1)), 4.5 * k)
            circle(s, col, (x + 7 * k, y - 9 * k + 18 * k * (n - 2) / (n - 1)), 4.5 * k)
        elif kind == "teclado":
            for i in range(4):
                rect(s, TEXT, (x + (i * 7 - 14) * k, y - 9 * k, 6 * k, 18 * k), border_radius=1)
            for i in (0, 1, 2):
                rect(s, col if i == 1 else (24, 26, 36), (x + (i * 7 - 10) * k, y - 9 * k, 5 * k, 11 * k))
        else:
            rect(s, col, (x - 12 * k, y - 3 * k, 24 * k, 12 * k), border_radius=int(3 * k))
            pygame.draw.ellipse(s, TEXT, (x - 12 * k, y - 8 * k, 24 * k, 9 * k))
            line(s, ui.JAM, (x - 14 * k, y - 14 * k), (x - 2 * k, y - 5 * k), max(1, int(2 * k)))

    def _draw_top(self, s):
        sc = self.score
        x = W - 20
        for lab, what, k, kw in ((tt("Voltar"), "voltar", "", {}),
                                 (tt("Gravar"), "gravar", "Ctrl+S", {"primary": True, "enabled": self.dirty or not sc.path}),
                                 (tt("Desfazer"), "desfazer", "", {"enabled": bool(self.undo_stack)}),
                                 (tt("Parar") if self.engine.running else tt("Ouvir"), "ouvir", tt("ESPAÇO"),
                                  {"on": self.engine.running, "color": ui.GREEN})):
            w = ui.button_width(lab, k)
            x -= w
            ui.button(s, self.hits, (x, 14, w, 36), lab, what, k, **kw)
            x -= 8
        for lab, what, on in ((tt("Metrônomo"), "metronomo", self.click), (tt("Só esta trilha"), "so_esta", self.solo)):
            w = ui.button_width(lab, size=13)
            x -= w
            ui.button(s, self.hits, (x, 17, w, 30), lab, what, on=on, size=13, color=(120, 190, 255))
            x -= 6
        title = sc.title or tt("Sem nome")
        r = pygame.Rect(16, 10, x - 24, 46)
        if r.collidepoint(pygame.mouse.get_pos()):
            pygame.draw.rect(s, ui.PANEL, r, border_radius=10)
        a = ui.text(s, title, (24, 13), 20, bold=True, width=r.width - 40)
        bpm, (_a, _b, num, unit) = sc.tempos[0][1], sc.bars[0]
        info = " · ".join(t for t in (sc.artist, f"♩ = {bpm:.0f}" + ("…" if len(sc.tempos) > 1 else ""), f"{num}/{unit}") if t)
        ui.text(s, info, (24, 37), 12, MUTED, width=r.width - 20)
        ui.text(s, "✎", (a.right + 8, 15), 15, MUTED)
        self.hits.add(r, ("janela", "musica"))
        # duração e ações
        y = 64
        x = X0 - 80
        x = ui.text(s, tt("Duração, em tempos:"), (x, y + 8), 13, MUTED).right + 10
        for v, lab in STEPS:
            on = self.step == v
            r = ui.button(s, self.hits, (x, y, 46, 32), "", ("passo", v), on=on)
            col = (24, 22, 10) if on else TEXT
            ui.text(s, lab, (r.centerx, r.y + 4), 14, col, bold=True, align="center")
            pygame.draw.rect(s, col, (r.centerx - 16, r.bottom - 8, max(3, 32 * v / 4), 3))
            x += 50
        lab = tt("tercina")
        w = ui.button_width(lab, size=13)
        ui.button(s, self.hits, (x + 4, y, w, 32), lab, "tercina", on=self.triplet, size=13)
        x += w + 22
        for lab, what, k in ((tt("Repetir"), "repetir", "Ctrl+D"), (tt("Apagar"), "apagar", "Del")):
            w = ui.button_width(lab, k, 13)
            ui.button(s, self.hits, (x, y, w, 32), lab, what, k, enabled=bool(self.sel), size=13)
            x += w + 6
        ui.button(s, self.hits, (X1 - 34, y, 34, 32), "+", ("zoom", 1.25), size=16)
        ui.button(s, self.hits, (X1 - 72, y, 34, 32), "−", ("zoom", 0.8), size=16)

    def _draw_tracks(self, s):
        sc = self.score
        x, y, w = 16, 64, SIDE - 16
        room = H - 24 - 44 - y
        tall = 96 if self.track.kind == "bateria" else 168
        first = min(self.track_scroll, max(0, len(sc.tracks) - 1))
        if self.cur < first:
            first = self.cur
        need = lambda f: sum(tall if i == self.cur else 48 for i in range(f, len(sc.tracks)))
        first = min(first, next((f for f in range(len(sc.tracks)) if need(f) <= room), len(sc.tracks) - 1))
        while first < self.cur and sum(tall if i == self.cur else 48 for i in range(first, self.cur + 1)) > room:
            first += 1
        self.track_scroll = first
        for i in range(first, len(sc.tracks)):
            tr, on = sc.tracks[i], i == self.cur
            r = pygame.Rect(x, y, w, tall - 8 if on else 42)
            if r.bottom > 64 + room + 6:
                break
            pygame.draw.rect(s, ui.PANEL_HI if on else ui.PANEL, r, border_radius=12)
            if on:
                pygame.draw.rect(s, KIND_COLOR[tr.kind], r, 2, border_radius=12)
            self.hits.add(r, ("trilha", i))
            self._icon(s, tr.kind, (r.x + 24, r.y + 21), 0.85)
            ui.text(s, tr.name, (r.x + 48, r.y + 6), 14, bold=True, width=w - 56)
            ui.text(s, tt("{0} · {1} notas", KIND_NAME[tr.kind], len(self.shown()) if on else len(tr.notes)), (r.x + 48, r.y + 24), 11, MUTED, width=w - 56)
            if on:
                bx, bw = r.x + 10, w - 20
                if tr.kind in STRINGED:
                    lab, what = tt("Afinação: {0}", tuning_name(tr.tuning)), ("janela", "afinacao")
                elif tr.kind == "bateria":
                    lab, what = "", None
                else:
                    lab, what = tt("Mudar o tom ou a oitava"), ("janela", "tom")
                if what:
                    ui.button(s, self.hits, (bx, r.y + 48, bw, 32), lab, what, size=13, on=tr.kind in STRINGED)
                    ui.button(s, self.hits, (bx, r.y + 84, bw, 30), tt("Trocar o instrumento"), ("janela", "instrumento"),
                              size=13)
                ui.button(s, self.hits, (bx, r.bottom - 40, bw, 30), tt("Apagar trilha"), ("janela", "apagar"), size=13,
                          enabled=len(sc.tracks) > 1)
            y = r.bottom + 6
        ui.button(s, self.hits, (x, H - 24 - 36, w, 36), tt("+ Trilha"), ("janela", "nova"), size=14)

    def _draw_area(self, s):
        sc, tr = self.score, self.track
        area = pygame.Rect(X0, Y0, X1 - X0, Y1 - Y0)
        rh, n_rows = self.row_h(), self.rows()
        pygame.draw.rect(s, (22, 25, 35), area)
        stringed, drums = tr.kind in STRINGED, tr.kind == "bateria"
        colors = string_colors(profile_for(tr.kind, tr.tuning)) if stringed else {}
        clip = s.get_clip()
        # linhas e seus nomes
        for r in range(n_rows):
            yc = Y0 + (r + 0.5) * rh
            if stringed:
                col = colors[r + 1]
                pygame.draw.line(s, dim(col, 0.6), (X0, yc), (X1, yc), 1 + r // 2)
                pygame.draw.circle(s, dim(col, 0.8), (X0 - 66, yc), 11)
                ui.text(s, str(r + 1), (X0 - 66, yc - 9), 13, BG, bold=True, align="center")
                ui.text(s, re.sub(r"-?\d+$", "", note_name(P.open_midi(tr.tuning, r + 1))), (X0 - 50, yc - 9), 14, col)
            elif drums:
                lane = dr.LANE_IDS[r]
                if r % 2:
                    pygame.draw.rect(s, (26, 29, 41), (X0, Y0 + r * rh, area.width, rh))
                dr.draw_icon(s, lane, X0 - 74, yc, 17, dr.LANE_COLOR[lane])
                ui.text(s, dr.LANE_SHORT[lane], (X0 - 58, yc - 8), 11, dr.LANE_COLOR[lane], width=56)
            else:
                p = self._range[1] - r
                black = p % 12 in (1, 3, 6, 8, 10)
                if black:
                    pygame.draw.rect(s, (18, 20, 29), (X0, Y0 + r * rh, area.width, rh))
                pygame.draw.rect(s, (34, 37, 50) if black else (222, 225, 236), (X0 - 44, Y0 + r * rh, 42, max(1, rh - 1)))
                if p % 12 == 0:
                    pygame.draw.line(s, (52, 57, 78), (X0, Y0 + (r + 1) * rh), (X1, Y0 + (r + 1) * rh), 1)
                if p % 12 == 0 or rh >= 15 and not black:
                    ui.text(s, note_name(p), (X0 - 48, yc - 7), 11, TEXT if p % 12 == 0 else MUTED, align="right")
        # compassos e tempos
        ruler = pygame.Rect(X0, Y0 - 34, X1 - X0, 32)
        pygame.draw.rect(s, (28, 31, 43), ruler, border_radius=6)
        self.hits.add(ruler, "regua")
        s.set_clip(pygame.Rect(X0, Y0 - 34, X1 - X0, Y1 - Y0 + 34))
        last_x = -99.0
        t1 = self.tick_at(X1)
        b = sc.bar_at(int(max(0, self.view)))
        while b < len(sc.bars) and sc.bars[b][0] <= t1:
            a, z, num, unit = sc.bars[b]
            g = min(self.grid, z - a)
            if g / TPQ * self.ppq >= 9:
                for k in range(1, (z - a + g - 1) // g):
                    pygame.draw.line(s, (31, 35, 48), (self.x(a + k * g), Y0), (self.x(a + k * g), Y1), 1)
            for k in range(1, num):
                xx = self.x(a + k * 4 * TPQ // unit)
                if self.ppq >= 26:
                    pygame.draw.line(s, (46, 51, 70), (xx, Y0), (xx, Y1), 1)
            xx = self.x(a)
            pygame.draw.line(s, (98, 106, 140), (xx, Y0 - 10), (xx, Y1), 2)
            if xx - last_x > 28:
                ui.text(s, str(b + 1), (xx + 6, Y0 - 30), 13, TEXT)
                last_x = xx
            b += 1
        for t, name in sc.sections:
            xx = self.x(t)
            if X0 - 200 < xx < X1:
                ui.text(s, name, (xx + 32, Y0 - 29), 12, ui.JAM)
        s.set_clip(area)
        self.hits.add(area, "area")
        self._draw_notes(s, area, colors)
        # cursor
        s.set_clip(pygame.Rect(X0 - 8, Y0 - 34, X1 - X0 + 16, Y1 - Y0 + 34))
        now = sc.ticks(self.engine.now()) if self.engine.running else self.cursor
        xx = self.x(now)
        if X0 - 2 <= xx <= X1:
            pygame.draw.line(s, ui.GREEN, (xx, Y0 - 18), (xx, Y1), 2)
            pygame.draw.polygon(s, ui.GREEN, [(xx - 7, Y0 - 32), (xx + 7, Y0 - 32), (xx, Y0 - 18)])
        s.set_clip(clip)
        if not tr.notes:
            ui.text(s, tt("Clique aqui para pôr a primeira nota"), (area.centerx, area.centery - 14), 20, MUTED, align="center")

    def _draw_notes(self, s, area, colors):
        tr, rh = self.track, self.row_h()
        round_, stringed = tr.kind in (*STRINGED, "bateria"), tr.kind in STRINGED
        rad = min(15, rh * 0.42)
        now = self.score.ticks(self.engine.now()) if self.engine.running else None
        ghost = None
        mouse = pygame.mouse.get_pos()
        if area.collidepoint(mouse) and not self.drag and not self.modal and self.note_at(mouse) is None and \
                not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            r = self.row_at(mouse[1])                      # onde a nota cairia
            ghost = pygame.Rect(self.x(self.snap(self.tick_at(mouse[0]))), Y0 + r * rh + 2,
                                self.grid / TPQ * self.ppq, max(2, rh - 4))
            pygame.draw.rect(s, (40, 45, 63), ghost, border_radius=6)
        notes = self.shown()
        for n in sorted(notes, key=lambda n: n in self.sel) if self.sel else notes:
            x0, x1 = self.x(n.t), self.x(n.end)
            if x1 < X0 - 20 or x0 > X1 + 20:
                continue
            y = self.y_of(n)
            sel = n in self.sel
            if stringed:
                col = colors.get(n.string, TEXT)
            elif tr.kind == "bateria":
                col = dr.LANE_COLOR.get(dr.lane_of(n.p), MUTED)
            else:
                col = KIND_COLOR["guitarra"] if tr.kind == "teclado" and (
                    n.hand or ("D" if n.p >= 60 else "E")) == "E" else KIND_COLOR[tr.kind]
            lit = now is not None and n.t <= now < n.end
            if round_:
                if stringed:
                    h = max(5, rad * 0.8)
                    pygame.draw.rect(s, (255, 255, 255) if sel else dim(col, 0.8 if lit else 0.5),
                                     (x0, y - h / 2, max(3, x1 - x0 - 2), h), border_radius=int(h / 2))
                pygame.draw.circle(s, (255, 255, 255) if sel or lit else col, (x0, y), rad)
                if sel:
                    pygame.draw.circle(s, col, (x0, y), rad, 3)
                if stringed:
                    ui.text(s, str(n.fret), (x0, y - 9), 13, BG, bold=True, align="center")
            else:
                r = pygame.Rect(x0, y - rh / 2 + 1, max(4, x1 - x0 - 1), max(3, rh - 2))
                pygame.draw.rect(s, (255, 255, 255) if lit else col, r, border_radius=min(6, r.height // 2))
                if sel:
                    pygame.draw.rect(s, (255, 255, 255), r.inflate(4, 4), 2, border_radius=7)
                if n.lyric and tr.kind == "voz":
                    ui.text(s, n.lyric, (x0 + 2, r.bottom + 2), 13, (255, 255, 255) if sel else TEXT)
        if self.drag and self.drag["id"] == "laco":
            (ax, ay), (bx, by) = self.drag["a"], self.drag["b"]
            pygame.draw.rect(s, (120, 190, 255), (min(ax, bx), min(ay, by), abs(ax - bx) + 1, abs(ay - by) + 1), 1)

    def _draw_map(self, s):
        """A música inteira, em miniatura: clique para ir."""
        sc, tr = self.score, self.track
        r = pygame.Rect(X0, Y1 + 10, X1 - X0, 34)
        pygame.draw.rect(s, (28, 31, 43), r, border_radius=8)
        k = r.width / max(1, sc.end)
        lo, hi = self._range
        for n in self.shown():
            f = (self.y_of(n) - Y0) / (Y1 - Y0)
            pygame.draw.rect(s, dim(KIND_COLOR[tr.kind], 0.8), (r.x + n.t * k, r.y + 3 + f * 26, max(1.0, n.d * k), 2))
        a = r.x + max(0, self.view) * k
        w = (X1 - X0) / self.ppq * TPQ * k
        v = pygame.Rect(a, r.y, max(8, min(w, r.right - a)), r.height)
        pygame.draw.rect(s, TEXT, v, 1, border_radius=8)
        self.hits.add(r, "mapa")

    def _draw_bottom(self, s):
        tr = self.track
        y = Y1 + 56
        if tr.kind in STRINGED and self.sel:
            one = next(iter(self.sel))
            same = len({n.fret for n in self.sel}) == 1
            ui.text(s, tt("Casa"), (X0 - 80, y + (11 if len(self.sel) > 1 else 2)), 14, bold=True, width=76)
            if len(self.sel) == 1:
                ui.text(s, note_name(one.p), (X0 - 80, y + 21), 13, MUTED)
            w = (X1 - X0) / (P.MAX_FRET + 1)
            for f in range(P.MAX_FRET + 1):
                r = pygame.Rect(X0 + f * w, y, w - 3, 38)
                ui.button(s, self.hits, r, str(f), ("casa", f), on=same and f == one.fret, size=14)
                if f in (3, 5, 7, 9, 12, 15, 17, 19, 21, 24):          # as marcas do braço
                    pygame.draw.circle(s, dim(ui.JAM, 0.7), (r.centerx, r.bottom + 7), 2.5)
        elif tr.kind == "voz" and self.sel:
            n = self.typing or min(self.sel, key=lambda n: n.t)
            ui.text(s, tt("Sílaba"), (X0 - 80, y + 11), 14, bold=True)
            f = ui.Field(n.lyric, placeholder=tt("clique para escrever"))
            f.draw(s, self.hits, (X0, y, 300, 38), "silaba", self.typing is not None, 17)
            ui.text(s, tt("ESPAÇO: próxima nota  ·  hífen: a palavra continua na próxima nota  ·  ENTER: pronto")
                    if self.typing else note_name(n.p), (X0 + 316, y + 11), 14, MUTED, width=X1 - X0 - 320)
        else:
            hint = HINTS["cordas" if tr.kind in STRINGED else tr.kind if tr.kind in ("voz", "bateria") else "alturas"]()
            ui.paragraph(s, hint, (X0, y + 2), X1 - X0, 14)

    # ---- janelas
    def _box(self, s, w: int, h: int, title: str, why: str = "") -> pygame.Rect:
        self.hits.add((0, 0, W, H), "cancela")
        b = pygame.Rect(0, 0, w, h)
        b.center = (W // 2, H // 2)
        pygame.draw.rect(s, (28, 31, 43), b, border_radius=18)
        pygame.draw.rect(s, ui.LINE, b, 1, border_radius=18)
        self.hits.add(b, None)
        ui.text(s, title, (b.x + 28, b.y + 22), 23, bold=True, width=w - 56)
        if why:
            ui.paragraph(s, why, (b.x + 28, b.y + 56), w - 56, 14)
        return b

    def _buttons(self, s, b, ok: str, what: str = "aplicar", enabled: bool = True, extra=()):
        x = b.right - 28
        for lab, wh, kw in ((ok, what, {"primary": True, "enabled": enabled}), *extra, (tt("Cancelar"), "cancela", {})):
            w = ui.button_width(lab)
            x -= w
            ui.button(s, self.hits, (x, b.bottom - 60, w, 38), lab, wh, **kw)
            x -= 10

    def _modal_sair(self, s):
        b = self._box(s, 560, 200, tt("Gravar as mudanças?"), tt("Você mudou esta partitura e ainda não gravou."))
        self._buttons(s, b, tt("Gravar"), "gravar", extra=((tt("Não gravar"), "sem_gravar", {}),))

    def _modal_apagar(self, s):
        b = self._box(s, 560, 200, tt("Apagar “{0}”?", self.track.name),
                      tt("As notas desta trilha saem da partitura. Dá para desfazer enquanto o editor estiver aberto."))
        self._buttons(s, b, tt("Apagar trilha"), "sim")

    def _modal_nova(self, s):
        b = self._box(s, 860, 270, tt("Nova trilha"), tt("Para que instrumento?"))
        self._kind_cards(s, P.KINDS, b.x + 28, b.y + 92, b.width - 56, 140, "tipo")

    def _modal_instrumento(self, s):
        b = self._box(s, 860, 300, tt("Trocar o instrumento de “{0}”", self.track.name),
                      tt("As notas continuam as mesmas. Se alguma não couber no novo instrumento, muda de oitava."))
        self._kind_cards(s, P.KINDS[:4], b.x + 28, b.y + 116, b.width - 56, 140, "tipo", on=self.track.kind)

    def _modal_musica(self, s):
        m, sc = self.modal, self.score
        b = self._box(s, 640, 400, tt("Dê um nome para gravar") if m.get("gravar") else tt("Música"))
        x, y = b.x + 28, b.y + 72
        for key in ("titulo", "artista"):
            m[key].draw(s, self.hits, (x, y, b.width - 56, 42), key, m["focus"] == key, 17)
            y += 54
        ui.text(s, tt("Andamento"), (x, y + 10), 16, bold=True)
        if sc.package:
            ui.text(s, tt("segue a gravação ({0} por minuto no começo)", f"{m['bpm']:.0f}"), (x + 130, y + 11), 14, MUTED,
                    width=b.width - 190)
        else:
            for lab, v, bx in (("−10", -10, 130), ("−1", -1, 186), ("+1", 1, 336), ("+10", 10, 392)):
                ui.button(s, self.hits, (x + bx, y, 50, 38), lab, ("bpm", v))
            ui.text(s, f"♩ = {m['bpm']:.0f}", (x + 286, y + 7), 19, bold=True, align="center")
        y += 54
        uniform = len({bar[2:] for bar in sc.bars}) == 1 and not sc.package
        ui.text(s, tt("Compasso"), (x, y + 10), 16, bold=True)
        cur = m.get("compasso") or sc.bars[0][2:]
        if uniform:
            for i, mt in enumerate(METERS):
                ui.button(s, self.hits, (x + 130 + i * 68, y, 60, 38), f"{mt[0]}/{mt[1]}", ("compasso", mt), on=mt == tuple(cur))
        else:
            ui.text(s, f"{cur[0]}/{cur[1]}", (x + 130, y + 10), 16, MUTED)
        self._buttons(s, b, tt("Gravar") if m.get("gravar") else tt("Pronto"),
                      enabled=not m.get("gravar") or bool(m["titulo"].value.strip()))

    def _modal_tom(self, s):
        m, tr = self.modal, self.track
        b = self._box(s, 640, 330, tt("Tom de “{0}”", tr.name),
                      tt("Sobe ou desce todas as notas desta trilha.") + (" " + tt(
                          "A gravação não muda: só use se o aluno vai tocar noutro tom.") if self.score.package else ""))
        y = b.y + 116
        x = b.centerx
        for lab, v, dx in ((tt("− oitava"), -12, -270), (tt("− ½ tom"), -1, -160), (tt("+ ½ tom"), 1, 60), (tt("+ oitava"), 12, 170)):
            ui.button(s, self.hits, (x + dx, y, 100, 46), lab, ("mais", v), enabled=-24 <= m["shift"] + v <= 24)
        ui.text(s, f"{m['shift']:+d}" if m["shift"] else "0", (x, y + 6), 28, ui.JAM, bold=True, align="center")
        if tr.notes:
            p = tr.notes[0].p
            ui.text(s, tt("A primeira nota: {0} → {1}", note_name(p), note_name(p + m["shift"])), (x, y + 72), 16, MUTED,
                    align="center")
        self._buttons(s, b, tt("Aplicar"), enabled=bool(m["shift"]))

    def _modal_afinacao(self, s):
        m, tr = self.modal, self.track
        tun = m["tuning"]
        n = len(tun)
        b = self._box(s, 900, 330 + 46 * min(n, 6) + (42 if tr.kind == "baixo" else 0), tt("Afinação de “{0}”", tr.name))
        x, y = b.x + 28, b.y + 66
        if tr.kind == "baixo":
            for v in (4, 5):
                ui.button(s, self.hits, (x + (v - 4) * 108, y, 100, 32), tt("{0} cordas", v), ("cordas", v), on=n == v, size=14,
                          color=(120, 190, 255))
            y += 42
        if n in (4, 5, 6):
            std = {6: P.GTR_STD, 4: P.BASS_STD, 5: P.BASS5_STD}[n]
            now = next((i for i, (lo, re_) in enumerate(PRESET_SHIFT)
                        if [q + (re_ if k else lo) for k, q in enumerate(std)] == tun), None)
            opts = [(i, name) for i, name in enumerate(PRESETS) if n != 5 or i < 3]
            ui.chips(s, self.hits, x, y, opts, now, "pronta", max_x=b.right - 28)
        y += 44
        # as cordas, como no braço (a mais aguda em cima)
        colors = string_colors(profile_for(tr.kind, tuple(tun)))
        rh = min(46, (b.bottom - 190 - y) / n)
        for r in range(n):
            i, yc = n - 1 - r, y + (r + 0.5) * rh
            col = colors[r + 1]
            pygame.draw.circle(s, col, (x + 12, yc), 12)
            ui.text(s, str(r + 1), (x + 12, yc - 9), 13, BG, bold=True, align="center")
            pygame.draw.line(s, dim(col, 0.7), (x + 210, yc), (b.right - 28, yc), 1 + r // 2)
            h = min(34, rh - 6)
            ui.button(s, self.hits, (x + 36, yc - h / 2, 40, h), "−", ("corda", (i, -1)), size=17)
            ui.button(s, self.hits, (x + 80, yc - h / 2, 76, h), note_name(tun[i]), ("ouvir_corda", i), size=16)
            ui.button(s, self.hits, (x + 160, yc - h / 2, 40, h), "+", ("corda", (i, 1)), size=17)
            if i < len(tr.tuning) and n == len(tr.tuning) and tun[i] != tr.tuning[i]:
                lab = tt("era {0}", note_name(tr.tuning[i]))
                f = ui.font(13)
                pygame.draw.rect(s, (28, 31, 43), (x + 226, yc - 10, f.size(lab)[0] + 12, 20))
                ui.text(s, lab, (x + 232, yc - 9), 13, ui.JAM)
        y = b.bottom - 178
        ui.text(s, tt("O que fica igual?"), (x, y + 8), 16, bold=True)
        bx = x + 170
        same_n = all(q.string <= n for q in tr.notes)
        for v, lab in (("som", tt("O som (as casas mudam)")), ("casas", tt("As casas (o som muda)"))):
            w = ui.button_width(lab, size=14)
            ui.button(s, self.hits, (bx, y, w, 34), lab, ("fica", v), on=m["keep"] == v, size=14, enabled=v == "som" or same_n)
            bx += w + 8
        changed = tuple(tun) != tuple(tr.tuning)
        if not changed:
            msg, col = tt("Toque no nome de uma corda para ouvi-la."), MUTED
        elif m["keep"] == "casas":
            msg, col = tt("O aluno toca nas mesmas casas; a música soa diferente.") + (
                " " + tt("Não vai combinar com a gravação.") if self.score.package else ""), ui.AMBER
        else:
            out = P.out_of_reach(tr, tun)
            msg = tt("Todas as {0} notas cabem, na mesma altura.", len(tr.notes)) if not out else \
                tt("{0} notas ficam na mesma altura; {1} não cabem no braço e mudam de oitava.", len(tr.notes) - out, out)
            col = ui.AMBER if out else ui.GREEN
        ui.paragraph(s, msg, (x, y + 50), b.width - 56, 16, col)
        self._buttons(s, b, tt("Aplicar"), enabled=changed)
