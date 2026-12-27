"""Interface em pygame: piano-roll rolando (estilo karaokê/Yousician).

Teclas:
  ESPAÇO  tocar/pausar        R  reiniciar        ← →  voltar/avançar 5 s
  1..9    escolher a voz que você vai cantar     TAB  próxima voz
  SHIFT+1..9  (dueto) voz do cantor 2            X    (dueto) trocar as vozes dos cantores
  V       volume da SUA faixa (faixas separadas): mudo / 20% / 100%
  B       volume do acompanhamento: 100% / 50% / mudo
  G       voz-guia sintetizada: desligada / só a sua voz / todas as vozes
  O       ignorar oitava (liga/desliga)          [ ]  transpor −/+ 1 semitom
  C       mostrar a curva real do cantor (faixas de voz analisadas)
  M       metrônomo (faixa de clique, ex.: do Moises): liga/desliga
  - =     latência −/+ 10 ms                     ESC  sair (ou volta ao menu)
  T       (guitarra/baixo) tablatura ↔ piano-roll
  , .     letra .lrc mais cedo / mais tarde (50 ms; fica gravado no .lrc da música)

Guitarra (instrument="guitarra"): a tela vira uma tablatura — as 6 cordas, cada nota
na sua corda com o número da casa (corda/casa escolhidas por guitar.assign_frets). A
nota vale pela altura logo após a palhetada e pela precisão do ataque em relação ao
início escrito; as palhetadas aparecem como marcas ▲ na base.

Baixo (instrument="baixo"): igual, com o perfil do baixo (guitar.BASS/BASS5): 4 ou 5
cordas, YIN até o Si0, quadro maior. Melodias de outras trilhas descem de oitava.

Acordes na guitarra: notas que começam juntas na tablatura. O nome e o diagrama aparecem
na tela; a nota confere, na energia nova da batida, cada nota do acorde (guitar.chord_presence).

Teclado e bateria (instrument="teclado"/"bateria"): entrada MIDI (ou o teclado do
computador), telas e leitura em midi_views.py:
  H       (teclado) só a mão direita → só a esquerda → as duas
  S       som do OpenJam para o que você toca (controlador sem som próprio)
  Com o teclado do computador como instrumento, as letras tocam: os atalhos de letra
  passam a ser Ctrl+letra (Ctrl+G guia, Ctrl+B acompanhamento, Ctrl+S som…).
"""
from __future__ import annotations

import math
from bisect import bisect_right
import os
import time
from collections import deque
from typing import Optional

import numpy as np
import pygame

from . import display
from .audio_io import render_guide
from .engine import AudioEngine, Track, resample
from .guitar import (ONSET_BUFFER, PLUCKED, InstrumentProfile, PluckScorer, SpectrumHistory,
                     assign_frets, fit_to_range, note_position_label, profile_for)
from .hits import HitScorer
from .midi_views import MIDI_INSTRUMENTS, MidiViews
from .model import TONES, Song
from .pitch import YinDetector, midi_to_name
from .scoring import LEVELS, Scorer, cents_off, grade
from .i18n import TList, decimal_mark, tt

W, H = 1280, 720
BG = (18, 20, 28)
GRID = (34, 38, 52)
GRID_C = (52, 58, 78)
TEXT = (225, 228, 240)
MUTED = (130, 136, 160)
HIT = (80, 220, 120)
MISS = (255, 150, 60)
NOW = (255, 255, 255)
BAR_LINE = (92, 100, 132)    # separa os compassos
BEAT_LINE = (44, 49, 67)     # separa os tempos (discreta)
# cores das cordas na tablatura (1 = Mi agudo … 6 = Mi grave), no espírito do Rocksmith
STRING_COLORS = {1: (190, 110, 255), 2: (90, 210, 120), 3: (255, 150, 50),
                 4: (80, 150, 255), 5: (240, 210, 70), 6: (235, 80, 90)}
# no baixo, a cor vem da nota da corda solta, para Mi/Lá/Ré/Sol terem a mesma cor da
# guitarra (Si grave do baixo de 5 cordas: roxo; Dó agudo do de 6: verde)
PITCH_CLASS_COLORS = {4: STRING_COLORS[6], 9: STRING_COLORS[5], 2: STRING_COLORS[4],
                      7: STRING_COLORS[3], 11: STRING_COLORS[1], 0: STRING_COLORS[2]}


def string_colors(profile: InstrumentProfile) -> dict:
    """Cor de cada corda (1 = a mais aguda) do instrumento."""
    if profile.id == "guitarra" and profile.strings == 6:
        return STRING_COLORS
    extra = [(120, 220, 220), (220, 220, 220)]
    out = {}
    for c in range(1, profile.strings + 1):
        pc = profile.open_midi(c) % 12
        out[c] = PITCH_CLASS_COLORS.get(pc) or extra[c % 2]
    return out
TONE_COLORS = {"limpo": (120, 200, 255), "distorcao": (255, 140, 80)}
VOICE_COLORS = [(90, 170, 255), (255, 110, 170), (250, 210, 80), (150, 120, 255),
                (90, 220, 210), (255, 140, 90), (180, 220, 90), (220, 150, 255)]
GUIDE_MODES = TList(["desligada", "sua voz", "todas"])
OWN_LEVELS = [(0.0, "muda"), (0.2, "20%"), (1.0, "100%")]
BACK_LEVELS = [(1.0, "100%"), (0.5, "50%"), (0.0, "mudo")]


ICON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icon.png")


def load_icon() -> Optional[pygame.Surface]:
    try:
        return pygame.image.load(ICON_PATH)
    except (pygame.error, FileNotFoundError):
        return None


def set_window_icon() -> None:
    """Ícone da janela/barra de tarefas (chamar antes de set_mode)."""
    icon = load_icon()
    if icon is not None:
        pygame.display.set_icon(icon)


def dim(c, f=0.35):
    return tuple(int(BG[i] + (c[i] - BG[i]) * f) for i in range(3))


class Singer:
    """Um cantor (ou guitarrista): sua entrada de áudio, detector, trilha, voz e pontuação."""

    def __init__(self, name: str, inp, voice_idx: int, song: Song, sr: int,
                 tolerance: float, octave_free: bool, instrument: str = "voz", level=None,
                 profile: Optional[InstrumentProfile] = None):
        self.name = name
        self.inp = inp
        self.voice_idx = voice_idx
        self.instrument = instrument
        self.history: deque = deque(maxlen=60 * 30)   # (t, midi|None, cents)
        self.recent: deque = deque(maxlen=5)
        self.current_pitch: Optional[float] = None
        self.current_cents: Optional[float] = None
        self.onsets: deque = deque(maxlen=200)        # palhetadas detectadas (guitarra/baixo)
        self.midi = instrument in MIDI_INSTRUMENTS
        self.hits: deque = deque(maxlen=400)          # MIDI: (t, nota, nota escrita casada)
        self.held: dict = {}                          # MIDI: teclas apertadas agora
        self.flash: dict = {}                         # bateria: peça → (instante, cor)
        self.last_hit = None
        if self.midi:
            from . import drums as _dr
            self.detector = None
            self.onset_tracker = None
            self.spectra = None
            kw = {} if level is None else dict(window=level.timing_window,
                                               full_window=level.timing_full)
            key = _dr.lane_of if instrument == "bateria" else (lambda m: int(round(m)))
            self.scorers = [HitScorer(v, key, **kw) for v in song.voices]
        elif instrument in PLUCKED:
            prof = profile or profile_for(instrument)
            self.detector = prof.detector(sr)
            self.onset_tracker = prof.onset_tracker(sr)
            self.spectra: Optional[SpectrumHistory] = SpectrumHistory(sr)
            kw = {} if level is None else dict(window=level.timing_window,
                                               full_window=level.timing_full,
                                               legato_credit=level.legato)
            self.scorers = [PluckScorer(v, tolerance, octave_free, sr=sr, attack=prof.attack,
                                        judge=prof.judge, lowest=prof.range[0], **kw)
                            for v in song.voices]
        else:
            self.detector = YinDetector(sr, threshold=0.15, min_rms=0.008)
            self.onset_tracker = None
            self.spectra = None
            self.scorers = [Scorer(v, tolerance, octave_free) for v in song.voices]

    @property
    def scorer(self) -> Scorer:
        return self.scorers[self.voice_idx]

    def reset(self):
        for sc in self.scorers:
            sc.reset()
        self.history.clear()
        self.onsets.clear()
        self.hits.clear()
        self.held.clear()
        if hasattr(self.inp, "reset"):
            self.inp.reset()
        if self.onset_tracker is not None:
            self.onset_tracker.reset()
            self.spectra.clear()


class App(MidiViews):
    def __init__(self, song: Song, audio_input, sample_rate: int = 44100,
                 latency: float = 0.06, voice: int = 0, guide_mode: Optional[int] = None,
                 sound: bool = True, tolerance: Optional[float] = 50.0,
                 engine: Optional[AudioEngine] = None,
                 second_input=None, voice2: int = 1, instrument: str = "voz",
                 level: Optional[str] = None):
        self.song = song
        self.sr = sample_rate
        self.latency = latency
        # nível: muda a régua (afinação, tempo, ligados); sem nível, vale `tolerance`
        self.level = LEVELS.get(level) if level else None
        if tolerance is None:               # sem --tolerancia: a do nível (ou 50 cents)
            tolerance = self.level.cents if self.level is not None else 50.0
        self.tolerance = tolerance
        self.instrument = instrument
        # guitarra e baixo: mesma análise (notas pinçadas) e tablatura, cada um com seu perfil
        self.plucked = instrument in PLUCKED
        # na guitarra/baixo a oitava importa: é outra casa/corda
        self.octave_free = not self.plucked
        self.tab_view = self.plucked          # tablatura (T alterna com o piano-roll)
        self.midi_mode = instrument in MIDI_INSTRUMENTS
        # trilhas de bateria ficam escondidas (viram parte da banda) quando não é a bateria
        # (e, na bateria, as trilhas melódicas — se a música tiver trilha de bateria)
        drums_i = {i for i, v in enumerate(song.voices) if v.instrument == "bateria"}
        if instrument == "bateria":
            self.hidden = set(range(len(song.voices))) - drums_i if drums_i else set()
        else:
            self.hidden = drums_i
        if instrument == "voz":
            self.hidden = self.hidden | self._band_voices(song, voice)
        if voice in self.hidden or voice >= len(song.voices):
            voice = next((i for i in range(len(song.voices)) if i not in self.hidden), 0)
        if second_input is not None and voice2 in self.hidden:
            voice2 = next((i for i in range(len(song.voices)) if i not in self.hidden and i != voice), voice)
        if self.midi_mode:
            self.octave_free = False
        self.hand_only: Optional[str] = None   # teclado: "D" ou "E" (tecla H)
        # som do que você toca: ligado no teclado do computador; num instrumento MIDI de
        # verdade começa desligado (quase todos têm som próprio) — S liga
        self.local_sound = bool(getattr(audio_input, "computer", False))
        self.profile: Optional[InstrumentProfile] = None
        self.octave_note = ""
        if self.plucked:
            mine = song.voices[min(voice, len(song.voices) - 1)]
            self.profile = profile_for(instrument, mine.tuning, mine.notes)
            # música sem trilha de baixo, tocada no baixo: as melodias descem algumas oitavas,
            # para a região do baixo (com trilha de baixo, as outras são acompanhamento: ficam)
            if instrument == "baixo" and not any(v.instrument == "baixo" for v in song.voices):
                shifts = {fit_to_range(v.notes, self.profile) for v in song.voices
                          if v.instrument != "baixo"}
                low = min(shifts, default=0)
                if low:
                    k = -low // 12
                    self.octave_note = (tt("Melodia uma oitava abaixo, na região do baixo") if k == 1 else
                                        tt("Melodia {0} oitavas abaixo, na região do baixo", k))
            # corda/casa escritas para OUTRO instrumento (trilha de guitarra tocada no baixo e
            # vice-versa) não valem aqui: a digitação é refeita
            for v in song.voices:
                if v.instrument != instrument:
                    for n in v.notes:
                        n.string = n.fret = None
            self._assign_frets()
            if instrument == "guitarra":
                # baixo que não cabe no braço da guitarra apareceria vazio: some da lista
                self.hidden = self.hidden | {
                    i for i, v in enumerate(song.voices) if v.instrument == "baixo" and i != voice
                    and sum(n.fret is None for n in v.notes) * 2 > len(v.notes)}
        self.transpose = 0
        self.frame = self.profile.frame if self.profile else 2048
        self.engine = engine or AudioEngine(sample_rate, "sounddevice" if sound else "null")
        self.clock = self.engine          # o relógio da música é o próprio áudio
        self.finished = False
        nv = len(song.voices)
        who = (self.profile.name if self.plucked else
               {"teclado": tt("Tecladista"), "bateria": tt("Baterista")}.get(instrument, "Cantor"))
        self.singers = [Singer(f"{who} 1", audio_input, min(voice, nv - 1), song, sample_rate,
                               tolerance, self.octave_free, instrument, self.level, self.profile)]
        if second_input is not None:      # modo dueto: dois microfones/canais
            self.singers.append(Singer(f"{who} 2", second_input, min(voice2, nv - 1), song,
                                       sample_rate, tolerance, self.octave_free, instrument,
                                       self.level, self.profile))
        self.pps = 170.0          # pixels por segundo
        self.now_x = int(W * 0.30)
        self.roll = pygame.Rect(70, 92, W - 70 - 230, H - 92 - 90)
        self.own_level = 1         # índice em OWN_LEVELS (20%)
        self.back_level = 0        # índice em BACK_LEVELS (100%)
        self.toast: tuple[str, float] = ("", 0.0)
        if self.octave_note:
            self.toast = (self.octave_note, time.perf_counter() + 6)
        self.show_curve = False    # curva real do cantor (tecla C)
        self.from_menu = False     # aberto pelo menu inicial: ESC volta para ele
        self.click_on = False      # faixa de metrônomo começa muda (tecla M)
        # recordes: `on_finish(app) -> Outcome` é chamado quando a música termina (sem ter
        # pulado trechos); o resultado vira a comemoração na tela final
        self.on_finish = None
        self.celebration = None
        self._skipped = False
        self.practice_seconds = 0.0   # tempo tocando de verdade (relógio rodando)
        self._load_tracks()
        has_own_stem = any(st.voice_idx is not None for st in song.stems)
        self.guide_mode = guide_mode if guide_mode is not None else (0 if has_own_stem else 1)
        self._update_range()
        self._refresh_guide()
        self._apply_mix()

    @staticmethod
    def _band_voices(song: Song, asked: int) -> set[int]:
        """Ao cantar: as trilhas de guitarra, baixo e teclado, que somem da tela (o som continua).
        Fica o que se canta: trilha de voz, com letra ou ligada a uma faixa de voz. Sem nada
        disso, nenhuma some (canta-se a melodia do instrumento), nem a pedida com `--voz N`."""
        linked = {i for st in song.stems if st.kind == "voz"
                  for i in (st.voices or (st.voice_idx,)) if i is not None}
        sung = {i for i, v in enumerate(song.voices)
                if v.instrument == "voz" or i in linked or any(n.lyric for n in v.notes)}
        if not sung:
            return set()
        return {i for i, v in enumerate(song.voices)
                if v.instrument in ("guitarra", "baixo", "teclado") and i not in sung
                and not (i == asked and asked > 0)}

    # ------------------------------------------------- atalhos para o cantor 1
    @property
    def duet(self) -> bool:
        return len(self.singers) > 1

    @property
    def inp(self):
        return self.singers[0].inp

    @property
    def voice_idx(self) -> int:
        return self.singers[0].voice_idx

    @voice_idx.setter
    def voice_idx(self, i: int):
        self.singers[0].voice_idx = i

    @property
    def scorers(self):
        return self.singers[0].scorers

    @property
    def current_pitch(self):
        return self.singers[0].current_pitch

    @property
    def current_cents(self):
        return self.singers[0].current_cents

    def sung_voices(self) -> list[int]:
        out = []
        for sg in self.singers:
            if sg.voice_idx not in out:
                out.append(sg.voice_idx)
        return out

    def singer_of(self, vi: int) -> Optional[Singer]:
        return next((sg for sg in self.singers if sg.voice_idx == vi), None)

    def singer_tag(self, vi: int) -> str:
        if not self.duet:
            return ""
        tags = [f"C{k + 1}" for k, sg in enumerate(self.singers) if sg.voice_idx == vi]
        return "+".join(tags)

    # ------------------------------------------------------------------ setup
    def init_display(self, headless: bool = False):
        pygame.init()
        try:
            pygame.mixer.quit()   # o som sai pelo AudioEngine, não pelo pygame
        except pygame.error:
            pass
        if not headless:
            set_window_icon()
        self._init_fonts(display.open_window() if not headless else pygame.Surface((W, H)))

    def _init_fonts(self, screen):
        self.screen = screen
        pygame.display.set_caption(tt("OpenJam — {0}", self.song.title))
        f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
        self.font = pygame.font.Font(f, 16)
        self.font_small = pygame.font.Font(f, 13)
        self.font_big = pygame.font.Font(f, 44)
        self.font_mid = pygame.font.Font(f, 24)

    def _update_range(self):
        """Faixa vertical do piano-roll: a tessitura da voz escolhida (sem extremos raros)."""
        ps = np.array([n.midi for vi in self.sung_voices() for n in self.song.voices[vi].notes])
        if not len(ps):
            ps = np.array([60.0, 72.0])
        if len(ps) > 40 and not self.plucked:   # na guitarra toda nota tem de caber (cordas soltas!)
            lo, hi = np.percentile(ps, 2), np.percentile(ps, 98)
        else:
            lo, hi = ps.min(), ps.max()
        lo, hi = math.floor(lo) - 3, math.ceil(hi) + 3
        if hi - lo < 14:
            mid = (hi + lo) / 2
            lo, hi = int(mid - 7), int(mid + 7)
        self.pmin, self.pmax = int(lo), int(hi)

    # ----------------------------------------------------------------- áudio
    def _load_tracks(self):
        from .importers.stems import read_audio_any
        sr = self.engine.sr
        sources = []
        if self.song.stems:
            for st in self.song.stems:
                sources.append((st, st.path))
        elif self.song.audio_path:
            sources.append((None, self.song.audio_path))
        for st, path in sources:
            try:
                x, fsr = read_audio_any(path, "int16")   # 16 bits: metade da memória
            except Exception as e:
                print(f"Warning: could not read {path}: {e}")
                continue
            if fsr != sr:
                x = resample(x.astype(np.float32) / 32768.0, fsr, sr)
            off = (st.offset if st else self.song.audio_offset)
            if off > 0:
                x = np.concatenate([np.zeros((int(off * sr), x.shape[1]), x.dtype), x])
            elif off < 0:
                x = x[int(-off * sr):]
            if st is None:
                self.engine.add(Track("Acompanhamento", x))
            else:
                self.engine.add(Track(st.name, x, st.gain, kind=st.kind, voice_idx=st.voice_idx,
                                      voices=st.voices))
            del x
        self._add_rendered(self.song.audio_tracks)
        self._base_gain = {id(t): t.gain for t in self.engine.tracks}

    def _add_rendered(self, tracks):
        """Faixas já sintetizadas (acompanhamento e metrônomo dos exercícios)."""
        for name, x, kind in tracks:
            if self.engine.sr != 44100:
                x = resample(x, 44100, self.engine.sr)
            self.engine.add(Track(name, x, 1.0, kind=kind))

    def _rerender_backing(self):
        """Transpôs um exercício: o acompanhamento acompanha a nova tonalidade."""
        tracks = self.song.backing_fn(self.transpose)
        for kind in {k for _n, _x, k in tracks}:
            self.engine.remove_kind(kind)
        self._add_rendered(tracks)
        self._base_gain = {id(t): self._base_gain.get(id(t), t.gain) for t in self.engine.tracks}
        self._apply_mix()

    def _apply_mix(self):
        own = OWN_LEVELS[self.own_level][0]
        back = BACK_LEVELS[self.back_level][0]
        for t in self.engine.tracks:
            if t.kind == "guia":
                continue
            base = self._base_gain.get(id(t), 1.0)
            if t.kind == "metronomo":
                t.gain = base if self.click_on else 0.0
            elif any(t.plays(vi) for vi in self.sung_voices()):
                t.gain = base * own
            elif t.kind == "acompanhamento":
                t.gain = base * back
            else:
                t.gain = base     # as outras vozes do grupo
        if self.engine.tracks:
            n = len([t for t in self.engine.tracks if t.kind != "metronomo"])
            self.engine.master = 1.0 / max(1.0, math.sqrt(n) * 0.7)

    def _guide_voices(self) -> list[int]:
        if self.guide_mode == 0:
            return []
        if self.guide_mode == 1:
            return self.sung_voices()
        return list(range(len(self.song.voices)))

    def _wants_band(self) -> bool:
        """Partitura sem áudio (Guitar Pro, MIDI…) com várias trilhas, tocando guitarra:
        as outras trilhas viram uma "banda sintetizada" (controlada pela tecla B)."""
        return ((self.plucked or self.midi_mode) and not self.song.stems
                and not self.song.audio_path and len(self.song.voices) > 1)

    def _refresh_band(self):
        if not self._wants_band():
            return
        from .audio_io import synth_voice
        cache = self.__dict__.setdefault("_band_cache", {})
        sung = set(self.sung_voices())
        key = tuple(sorted(sung))
        if getattr(self, "_band_key", None) == key:
            return
        self._band_key = key
        mix = None
        for i, v in enumerate(self.song.voices):
            if i in sung:
                continue
            if i not in cache:
                if v.instrument == "bateria":
                    from .drums import render_drum_voice
                    cache[i] = render_drum_voice(v, self.song.duration, self.engine.sr, amp=0.3)
                else:
                    tb = "pluck" if v.instrument in ("guitarra", "baixo") else "soft"
                    cache[i] = synth_voice(v, self.song.duration, self.engine.sr, amp=0.12,
                                           timbre=tb)
            # bateria e trilhas melódicas saem com caudas de tamanhos diferentes: soma
            # no tamanho da maior
            x = cache[i]
            if mix is None:
                mix = x.copy()
            else:
                if len(x) > len(mix):
                    mix = np.concatenate([mix, np.zeros(len(x) - len(mix), mix.dtype)])
                mix[:len(x)] += x
        self.engine.remove_kind("acompanhamento")
        if mix is not None:
            self.engine.add(Track("Banda (sintetizada)", mix, 1.0, kind="acompanhamento"))
        self._apply_mix()

    def _refresh_guide(self):
        self._refresh_band()
        self.engine.remove_kind("guia")
        voices = [i for i in self._guide_voices() if i not in self.hidden]
        if voices and self.instrument == "bateria":
            from .drums import render_drum_voice
            g = sum(render_drum_voice(self.song.voices[i], self.song.duration, self.engine.sr)
                    for i in voices)
            self.engine.add(Track("Guia (bateria)", g, self.song.guide_gain, kind="guia"))
        elif voices:
            g = render_guide(self.song, voices, self.engine.sr,
                             timbre="pluck" if self.plucked else "soft")
            self.engine.add(Track("Voz-guia", g, self.song.guide_gain, kind="guia"))

    def has_stems(self) -> bool:
        return bool(self.song.stems)

    def notify(self, msg: str, secs: float = 2.5):
        self.toast = (msg, time.perf_counter() + secs)

    # -------------------------------------------------------------- controles
    def _ensure_input(self):
        if not getattr(self, "_inp_started", False):
            for sg in self.singers:
                sg.inp.start()
            self._inp_started = True

    def play_pause(self):
        if self.clock.running:
            self.clock.pause()
        else:
            if self.finished:
                self.restart(); return
            self._ensure_input()
            self.clock.play()

    def seek(self, t: float):
        t = max(0.0, min(t, self.song.duration))
        if t > self.clock.now() + 1.0:     # pulou um trecho: o resultado não vale recorde
            self._skipped = True
        self.clock.seek(t)
        for sg in self.singers:
            sg.history.clear()
            sg.onsets.clear()
            sg.held.clear()
            if hasattr(sg.inp, "events"):            # entrada simulada: pula para t
                sg.inp._i = bisect_right([e.t for e in sg.inp.events], t)
            if sg.onset_tracker is not None:
                sg.onset_tracker.reset()
                sg.spectra.clear()

    def restart(self):
        for sg in self.singers:
            sg.reset()
        self.finished = False
        self.celebration = None
        self._skipped = False
        self.clock.seek(0.0)
        self._ensure_input()
        self.clock.play()

    def set_voice(self, i: int, singer: int = 0):
        if i in self.hidden:
            if self.instrument == "guitarra" and self.song.voices[i].instrument == "baixo":
                self.notify(tt("Esta trilha é de baixo: volte ao menu e escolha Baixo"))
            return
        if 0 <= i < len(self.song.voices) and singer < len(self.singers):
            self.singers[singer].voice_idx = i
            self._update_range()
            self._apply_mix()
            if self.guide_mode == 1:
                self._refresh_guide()
            plays = self.plucked or self.midi_mode
            who = (f"{tt(self.singers[singer].name)} {tt('canta')}" if self.duet else
                   tt("Você toca") if plays else tt("Você canta"))
            self.notify(f"{who}: {tt(self.song.voices[i].name)}")

    def handle_key(self, key, mod: int = 0) -> bool:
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
            nv = len(self.song.voices)
            nxt = next(((self.voice_idx + k) % nv for k in range(1, nv + 1)
                        if (self.voice_idx + k) % nv not in self.hidden), self.voice_idx)
            self.set_voice(nxt)
        elif key == pygame.K_s and self.midi_mode:
            self.local_sound = not self.local_sound
            self.notify(tt("Som do OpenJam para o que você toca: {0}", tt("ligado") if self.local_sound else tt("desligado")))
        elif key == pygame.K_h and self.instrument == "teclado":
            self.hand_only = {None: "D", "D": "E", "E": None}[self.hand_only]
            from .keyboard import hand_of
            for sg in self.singers:
                for sc, v in zip(sg.scorers, self.song.voices):
                    sc.include = (None if self.hand_only is None else
                                  (lambda n, v=v, h=self.hand_only: hand_of(n, v) == h))
            self.notify({None: tt("As duas mãos"), "D": tt("Só a mão direita (a esquerda não "
                                                        "conta)"),
                         "E": tt("Só a mão esquerda (a direita não conta)")}[self.hand_only])
        elif pygame.K_1 <= key <= pygame.K_9:
            singer = 1 if (self.duet and mod & pygame.KMOD_SHIFT) else 0
            self.set_voice(key - pygame.K_1, singer)
        elif key == pygame.K_x and self.duet:
            a, b = self.singers[0].voice_idx, self.singers[1].voice_idx
            self.singers[0].voice_idx, self.singers[1].voice_idx = b, a
            self._apply_mix()
            self.notify(tt("Vozes trocadas entre os cantores"))
        elif key == pygame.K_v:
            self.own_level = (self.own_level + 1) % len(OWN_LEVELS)
            self._apply_mix()
            if not any(t.plays(self.voice_idx) for t in self.engine.tracks):
                self.notify(tt("Esta voz não tem faixa própria (use G para a voz-guia)"))
            else:
                self.notify(tt("Sua faixa: {0}", OWN_LEVELS[self.own_level][1]))
        elif key == pygame.K_b:
            self.back_level = (self.back_level + 1) % len(BACK_LEVELS)
            self._apply_mix()
            self.notify(tt("Acompanhamento: {0}", BACK_LEVELS[self.back_level][1]))
        elif key == pygame.K_g:
            self.guide_mode = (self.guide_mode + 1) % 3
            self._refresh_guide()
            self.notify(tt("Voz-guia: {0}", GUIDE_MODES[self.guide_mode]))
        elif key == pygame.K_c:
            v = self.song.voices[self.voice_idx]
            if v.curve_t is None:
                self.notify(tt("Esta voz não tem curva (só vozes extraídas de faixas)"))
            else:
                self.show_curve = not self.show_curve
                self.notify(tt("Curva do cantor: {0}", tt("visível") if self.show_curve else tt("oculta")))
        elif key == pygame.K_m:
            if not any(t.kind == "metronomo" for t in self.engine.tracks):
                self.notify(tt("Esta música não tem faixa de metrônomo"))
            else:
                self.click_on = not self.click_on
                self._apply_mix()
                self.notify(tt("Metrônomo: {0}", tt("ligado") if self.click_on else tt("desligado")))
        elif key == pygame.K_t and self.plucked:
            self.tab_view = not self.tab_view
            self.notify(tt("Tablatura") if self.tab_view else tt("Piano-roll (altura das notas)"))
        elif key == pygame.K_o:
            self.octave_free = not self.octave_free
            for sg in self.singers:
                for sc in sg.scorers:
                    sc.octave_free = self.octave_free
            self.notify(tt("Oitava livre: {0}", tt("sim") if self.octave_free else tt("não")))
        elif key in (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
            if self.instrument == "bateria":
                self.notify(tt("Na bateria não há tom para transpor"))
                return True
            if self.has_stems():
                self.notify(tt("Com faixas gravadas não dá para transpor (o áudio ficaria em "
                               "outro tom)"))
                return True
            d = 1 if key == pygame.K_RIGHTBRACKET else -1
            self.song.transpose(d); self.transpose += d; self._update_range()
            if self.song.backing_fn is not None:
                self._rerender_backing()
            if self.plucked:                    # outra altura: outras casas
                for v in self.song.voices:
                    for n in v.notes:
                        n.string = n.fret = None
                self._assign_frets()
            self._refresh_guide()
        elif key in (pygame.K_COMMA, pygame.K_PERIOD) and self.song.lyrics:
            self.shift_lyrics(50 if key == pygame.K_COMMA else -50)
        elif key in (pygame.K_MINUS, pygame.K_EQUALS, pygame.K_KP_MINUS, pygame.K_KP_PLUS):
            d = 0.01 if key in (pygame.K_EQUALS, pygame.K_KP_PLUS) else -0.01
            self.latency = max(0.0, round(self.latency + d, 3))
        return True

    def shift_lyrics(self, delta_ms: int):
        """Desloca a letra .lrc (delta > 0 = mais cedo) e grava o novo [offset:]."""
        from .lyrics import shift_lines, write_offset
        shift_lines(self.song.lyrics, -delta_ms / 1000.0)
        try:
            total = write_offset(self.song, delta_ms)
        except (OSError, ValueError) as e:
            self.notify(tt("Letra deslocada (não gravei: {0})", e))
            return
        if total == 0:
            self.notify(tt("Letra: sem deslocamento"))
        else:
            self.notify(tt("Letra {0:.2f} s mais {1}", abs(total) / 1000, tt("cedo") if total > 0 else tt("tarde"))
                        .replace(".", decimal_mark()))

    # ---------------------------------------------------------------- análise
    def update(self, t: float):
        """Lê o áudio mais recente de cada cantor, detecta o pitch e pontua."""
        ts = t - self.latency
        for sg in self.singers:
            if sg.midi:
                self._update_midi(sg, t)
                continue
            if sg.onset_tracker is not None:
                buf = sg.inp.latest(max(self.frame, ONSET_BUFFER), t)
                x = buf[-self.frame:]
                if self.clock.running or t > 0:
                    sg.spectra.push(t - self.latency, buf)
                    for to in sg.onset_tracker.update(buf, t):
                        sg.onsets.append(to - self.latency)
                        for sc in sg.scorers:
                            sc.feed_onset(to - self.latency)
            else:
                x = sg.inp.latest(self.frame, t)
            r = sg.detector.detect(x)
            m = r.midi if (r.hz and r.confidence > 0.5) else None
            if sg.onset_tracker is not None:
                # guitarra: mediana curta dos últimos válidos (ainda não medida com dados reais)
                sg.recent.append(m)
                valid = [p for p in sg.recent if p is not None]
                smooth = float(np.median(valid[-3:])) if m is not None and valid else None
            else:
                # voz: o YIN direto. Medido com voz anotada (docs/deteccao.md), a mediana só
                # atrasava a curva 1 quadro e não tirava os erros de oitava (que duram vários
                # quadros); com oitava livre eles já não contam, e o Scorer faz a média.
                smooth = m
            sg.current_pitch = smooth
            sg.current_cents = None
            for i, sc in enumerate(sg.scorers):
                if not (self.clock.running or t > 0):
                    c = None
                elif sg.onset_tracker is not None:      # guitarra: confere corda grave soando
                    c = sc.feed(ts, smooth, sg.spectra)
                    if i == sg.voice_idx and sc.last_fixed is not None:
                        sg.current_pitch = sc.last_fixed
                else:
                    c = sc.feed(ts, smooth)
                if i == sg.voice_idx:
                    sg.current_cents = c
            sg.history.append((ts, sg.current_pitch, sg.current_cents))
        if t > self.song.duration + 1.0 and not self.finished:
            self.finished = True
            self._report_finish()

    def result(self) -> tuple[float, float]:
        """(nota, precisão %) do cantor 1 na voz dele."""
        p = self.singers[0].scorers[self.voice_idx].percent()
        return grade(p), p

    def _report_finish(self):
        """Fim da música: registra o resultado (recorde) e prepara a comemoração."""
        if self.on_finish is None or self._skipped:
            return
        try:
            outcome = self.on_finish(self)
        except Exception as e:          # banco ocupado/corrompido: não derruba a música
            print("Warning: could not save the result:", e)
            return
        if outcome is None:
            return
        from .celebrate import Celebration, fanfare
        self.celebration = Celebration(outcome, time.perf_counter())
        if self.celebration.cheers:
            self.engine.play_sfx(fanfare(self.sr, self.celebration.big))

    # ---------------------------------------------------------------- desenho
    def y_of(self, midi: float) -> float:
        r = self.roll
        return r.bottom - (midi - self.pmin) / (self.pmax - self.pmin) * r.height

    def x_of(self, t: float, now: float) -> float:
        return self.roll.left + (self.now_x - self.roll.left) + (t - now) * self.pps

    def _display_pitch(self, sung: float, t: float, vi: Optional[int] = None) -> float:
        """Com oitava livre, desenha o canto na oitava da nota-alvo."""
        if not self.octave_free:
            return sung
        v = self.song.voices[self.voice_idx if vi is None else vi]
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
        if self.midi_mode:
            if self.instrument == "bateria":
                self._draw_drums(now)
            else:
                self._draw_keys(now)
        else:
            self._draw_roll(now)
        r = self.roll
        self._draw_header(now)
        self._draw_lyrics(now)
        if self.midi_mode:
            self._draw_midi_panel(now)
        else:
            self._draw_tuner(now)
        if self.finished:
            self._draw_results()
        elif not self.clock.running:
            msg = self.font_mid.render(tt("ESPAÇO para ") + (tt("tocar") if self.plucked or self.midi_mode
                                                         else tt("cantar")),
                                       True, TEXT)
            s.blit(msg, (r.centerx - msg.get_width() / 2, r.centery - 14))
            if self.from_menu:
                esc = self.font_small.render(tt("ESC volta ao menu"), True, MUTED)
                s.blit(esc, (r.centerx - esc.get_width() / 2, r.centery + 20))
        text, until = self.toast
        if text and time.perf_counter() < until:
            ts = self.font.render(text, True, TEXT)
            box = pygame.Rect(0, 0, ts.get_width() + 28, 34)
            box.midtop = (r.centerx, r.top + 12)
            pygame.draw.rect(s, (40, 44, 62), box, border_radius=17)
            s.blit(ts, (box.left + 14, box.top + 8))

    def _draw_roll(self, now: float):
        s = self.screen
        r = self.roll
        row_h = r.height / (self.pmax - self.pmin)

        tab = self.plucked and self.tab_view
        if not tab:
            self._draw_pitch_rows(row_h)
        else:
            self._draw_tab_strings(now)

        clip = s.get_clip(); s.set_clip(r)
        t0 = now - (self.now_x - r.left) / self.pps
        t1 = now + (r.right - self.now_x) / self.pps

        # linhas de tempo (discretas) e de compasso (mais fortes), por baixo das notas;
        # na tablatura só entre a 1ª e a 6ª corda, como numa pauta
        y_top, y_bot = ((self.string_y(1), self.string_y(self.n_strings)) if tab
                        else (r.top, r.bottom))
        for bt, is_bar in self.song.beats_between(t0, t1):
            x = round(self.x_of(bt, now))
            if is_bar:
                pygame.draw.line(s, BAR_LINE, (x, y_top), (x, y_bot), 2)
            else:
                pygame.draw.line(s, BEAT_LINE, (x, y_top), (x, y_bot), 1)
        bar_h = max(6, row_h * 0.7)

        if tab:
            self._draw_tab(now, t0, t1)
        else:
            self._draw_pitch_notes(now, t0, t1, bar_h)

        if self.plucked:
            self._draw_tones(now, t0, t1)
        # palhetadas (guitarra): marcas na base do piano-roll, no instante do ataque
        if self.plucked:
            for k, sg in enumerate(self.singers):
                col = VOICE_COLORS[sg.voice_idx % 8] if self.duet else TEXT
                for to in sg.onsets:
                    if t0 - 0.1 <= to <= t1:
                        x = self.x_of(to, now)
                        y = r.bottom - 4 - 12 * k
                        pygame.draw.polygon(s, col, [(x, y - 10), (x - 5, y), (x + 5, y)])

        # linha do "agora" + bolinha de cada cantor (anel na cor da voz no dueto)
        if tab:   # na tablatura, só um pouco além da 1ª e da 6ª corda
            pygame.draw.line(s, NOW, (self.now_x, y_top - 26), (self.now_x, y_bot + 26), 2)
        else:
            pygame.draw.line(s, NOW, (self.now_x, r.top), (self.now_x, r.bottom), 2)
        if tab:
            self._draw_tab_now(now)
        else:
            self._draw_pitch_balls(now)
        s.set_clip(clip)
        if not tab:     # na tablatura, sem moldura: as linhas de cima/baixo pareciam cordas
            pygame.draw.rect(s, GRID_C, r, 1)


    # ------------------------------------------------ tablatura (guitarra e baixo)
    def _assign_frets(self):
        p = self.profile
        for v in self.song.voices:
            if v.instrument == "bateria":
                continue
            assign_frets(v.notes, p.tuning, p.frets, p.hand_span)

    @property
    def n_strings(self) -> int:
        return self.profile.strings if self.profile else 6

    def string_gap(self) -> float:
        return self.roll.height / (self.n_strings + 0.6)

    def string_y(self, corda: int) -> float:
        """Altura da linha da corda (1 = a mais aguda, em cima, como na tablatura)."""
        gap = self.string_gap()
        return self.roll.top + gap * 0.8 + (corda - 1) * gap

    def _tab_target(self, now):
        """Nota da sua voz que está soando agora ou é a próxima (para destacar a corda)."""
        v = self.song.voices[self.voice_idx]
        tnow = now - self.latency
        n = v.note_at(tnow)
        if n is None:
            n = next((m for m in v.notes if m.start >= tnow), None)
            if n is not None and n.start - tnow > 1.5:
                n = None
        return n

    def _draw_tab_strings(self, now: float = 0.0):
        """As cordas (6 na guitarra, 4 ou 5 no baixo), cada uma com sua cor (a mesma das
        notas tocadas nela), espessura de acordo com o calibre, e um selo à esquerda com o
        número e o nome da corda. A corda da nota atual/próxima fica acesa."""
        s, r = self.screen, self.roll
        target = self._tab_target(now)
        hot = target.string if target is not None else None
        ns = self.n_strings
        colors = string_colors(self.profile)
        bass = self.profile.id == "baixo"
        for corda in range(1, ns + 1):
            y = self.string_y(corda)
            col = colors[corda]
            lit = corda == hot
            thick = 1 + (corda - 1) * 3 // ns + (1 if bass else 0) + (1 if lit else 0)
            pygame.draw.line(s, col if lit else dim(col, 0.45), (r.left, y), (r.right, y), thick)
            # selo: círculo com o número + nome da nota da corda solta
            cx = r.left - 52
            pygame.draw.circle(s, col if lit else dim(col, 0.6), (cx, int(y)), 13)
            num = self.font.render(str(corda), True, BG)
            s.blit(num, (cx - num.get_width() / 2, y - num.get_height() / 2))
            lab = self.font.render(self.profile.string_name(corda), True,
                                   col if lit else dim(col, 0.8))
            s.blit(lab, (cx + 17, y - lab.get_height() / 2))

    def _draw_tab(self, now, t0, t1):
        """Notas sobre as cordas, na cor da corda: barra com a duração + círculo com o
        número da casa. Depois de tocada, a barra se pinta de verde/laranja e o círculo
        ganha um anel com o resultado."""
        s = self.screen
        rad = int(min(17, self.string_gap() * 0.36))
        colors = string_colors(self.profile)
        bar_h = max(8, int(rad * 1.1))
        sung = self.sung_voices()
        for vi in sung:            # na tablatura só as trilhas que você está tocando
            v = self.song.voices[vi]
            sel = True
            sc = self.singer_of(vi).scorers[vi]
            # acordes: as notas não avaliadas mostram o resultado da nota avaliada do ataque
            chord_acc = {round(n.start, 3): sc.note_accuracy(n) for n in v.notes
                         if n.scored and t0 <= n.end and n.start <= t1}
            groups = self._chord_groups(vi)
            self._draw_chord_names(groups, now, t0, t1, rad)
            for n in v.notes:
                if n.end < t0 or n.start > t1 or n.string is None or n.string not in colors:
                    continue
                base = colors[n.string]
                x0, x1 = self.x_of(n.start, now), self.x_of(n.end, now)
                y = self.string_y(n.string)
                rect = pygame.Rect(x0, y - bar_h / 2, max(3, x1 - x0), bar_h)
                if not sel:
                    pygame.draw.rect(s, dim(base, 0.3), rect, border_radius=bar_h // 2)
                    continue
                pygame.draw.rect(s, dim(base, 0.45), rect, border_radius=bar_h // 2)
                acc = sc.note_accuracy(n) if n.scored else chord_acc.get(round(n.start, 3))
                done = acc is not None and n.start < now - self.latency
                res = tuple(int(MISS[i] + (HIT[i] - MISS[i]) * acc) for i in range(3)) if done else None
                if done and id(n) in groups.get("_member", {}):
                    ok = sc.chord_note_ok(n)        # cada nota do acorde: soou ou não
                    if ok is not None:
                        res = res if ok else MISS
                if done:
                    prog = min(1.0, (now - self.latency - n.start) / max(1e-6, n.duration))
                    fill = rect.copy(); fill.width = max(1, int(rect.width * prog))
                    pygame.draw.rect(s, res, fill, border_radius=bar_h // 2)
                c = (int(x0), int(y))
                pygame.draw.circle(s, base, c, rad)
                if n.golden:
                    pygame.draw.circle(s, (255, 215, 0), c, rad + 2, 2)
                if res is not None:
                    pygame.draw.circle(s, res, c, rad + 4, 4)
                num = self.font.render(str(n.fret), True, BG)
                s.blit(num, (x0 - num.get_width() / 2, y - num.get_height() / 2))

    def _draw_tones(self, now: float, t0: float, t1: float):
        """Faixa fina no alto: guitarra limpa ou com distorção. Só quando a trilha muda de timbre."""
        cache = self.__dict__.setdefault("_tones", {})
        for vi in self.sung_voices()[:1]:
            v = self.song.voices[vi]
            if id(v) not in cache:
                runs = v.tone_runs()
                cache[id(v)] = runs if len({t for _a, _b, t in runs}) > 1 else []
            for a, b, tone in cache[id(v)]:
                if b < t0 or a > t1:
                    continue
                x0, x1 = max(self.roll.left, self.x_of(a, now)), min(self.roll.right, self.x_of(b, now))
                col = TONE_COLORS[tone]
                pygame.draw.rect(self.screen, col, (x0, self.roll.top, max(2, x1 - x0), 3))
                lab = self.font_small.render(tt(TONES[tone]), True, col)
                if x1 - x0 > lab.get_width() + 8:
                    self.screen.blit(lab, (x0 + 4, self.roll.top + 4))

    def _draw_chord_names(self, groups: dict, now: float, t0: float, t1: float, rad: int):
        """Nome do acorde em cima da tablatura, como numa cifra: só quando o acorde muda
        (repetido não se escreve de novo) e sem encavalar com o nome anterior."""
        from .chords import label
        gs = sorted((g for k, g in groups.items() if k != "_member"), key=lambda g: g[0].start)
        prev, right = None, -1e9
        y = self.string_y(1) - rad - 30
        for g in gs:
            if g[0].start > t1:
                break
            name = label(self._chord_name(g) or "")
            visible = self.x_of(g[0].start, now) >= self.roll.left
            if not name or (name == prev and right > -1e9) or not visible:
                prev = name or prev       # (o 1º visível sempre mostra o nome)
                continue
            prev = name
            lab = self.font.render(name, True, (240, 192, 32))
            x = max(self.roll.left, self.x_of(g[0].start, now) - lab.get_width() / 2)
            if x < right + 8:            # cairia em cima do anterior: empurra para a direita
                x = right + 8
            self.screen.blit(lab, (x, y))
            right = x + lab.get_width()

    def _chord_groups(self, vi: int) -> dict:
        """id(1ª nota) → notas de cada acorde da voz (e "_member": id(nota) → grupo)."""
        cache = self.__dict__.setdefault("_cg_cache", {})
        v = self.song.voices[vi]
        key = (id(v), len(v.notes), self.transpose)
        if cache.get(vi, (None,))[0] != key:
            from .chords import chord_groups
            gs = [g for g in chord_groups(v.notes) if len({round(n.midi) for n in g}) >= 2]
            d = {id(g[0]): g for g in gs}
            d["_member"] = {id(n): g for g in gs for n in g}
            cache[vi] = (key, d)
        return cache[vi][1]

    def _chord_name(self, group) -> str:
        from .chords import chord_name
        return chord_name([n.midi for n in group])

    def _draw_tab_now(self, now):
        """Na linha do agora: um anel na corda da nota esperada, verde se o que soa está
        afinado com ela, laranja se não; o nome do que soa ao lado."""
        s = self.screen
        for k, sg in enumerate(self.singers):
            v = self.song.voices[sg.voice_idx]
            n = v.note_at(now - self.latency)
            if (n is None or n.string is None or n.string > self.n_strings
                    or sg.current_pitch is None):
                continue
            if id(n) in self._chord_groups(sg.voice_idx).get("_member", {}):
                continue        # acorde: a altura de uma nota só não diz nada
            y = int(self.string_y(n.string))
            ok = sg.current_cents is not None and abs(sg.current_cents) <= self.tolerance
            col = HIT if ok else MISS
            pygame.draw.circle(s, col, (self.now_x, y), 22, 4)
            lab = self.font_small.render(midi_to_name(sg.current_pitch, pt=True)
                                         + (f" · G{k + 1}" if self.duet else ""), True, col)
            s.blit(lab, (self.now_x + 26, y - 24))

    # ------------------------------------------------- piano-roll (altura × tempo)
    def _draw_pitch_rows(self, row_h):
        s, r = self.screen, self.roll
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

    def _draw_pitch_notes(self, now, t0, t1, bar_h):
        s = self.screen
        # notas: vozes não selecionadas primeiro (apagadas), a sua por cima
        sung = self.sung_voices()
        order = [i for i in range(len(self.song.voices)) if i not in sung and i not in self.hidden] + sung
        for vi in order:
            v = self.song.voices[vi]
            base = VOICE_COLORS[vi % len(VOICE_COLORS)]
            sel = vi in sung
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
                acc = self.singer_of(vi).scorers[vi].note_accuracy(n)
                if acc is not None and n.start < now:
                    prog = min(1.0, (now - self.latency - n.start) / n.duration)
                    fill = rect.copy(); fill.width = max(1, int(rect.width * prog))
                    col = tuple(int(MISS[i] + (HIT[i] - MISS[i]) * acc) for i in range(3))
                    pygame.draw.rect(s, col, fill, border_radius=5)
                edge = (255, 215, 0) if n.golden else base
                pygame.draw.rect(s, edge, rect, 2, border_radius=5)

        # curva real da voz (quando extraída de uma faixa isolada)
        if self.show_curve:
            self._draw_reference_curve(now, t0, t1)

        # trilha de cada cantor
        for sg in self.singers:
            pts = []
            for (t, m, c) in sg.history:
                if t < t0 - 0.1:
                    continue
                if m is None:
                    if len(pts) > 1:
                        self._draw_trace(pts)
                    pts = []
                    continue
                dm = self._display_pitch(m, t, sg.voice_idx)
                pts.append((self.x_of(t, now), self.y_of(dm), c))
            if len(pts) > 1:
                self._draw_trace(pts)

    def _draw_pitch_balls(self, now):
        s = self.screen
        for k, sg in enumerate(self.singers):
            if sg.current_pitch is None:
                continue
            dm = self._display_pitch(sg.current_pitch, now - self.latency, sg.voice_idx)
            ok = sg.current_cents is not None and abs(sg.current_cents) <= self.tolerance
            ring = VOICE_COLORS[sg.voice_idx % 8] if self.duet else NOW
            cy = int(self.y_of(dm))
            pygame.draw.circle(s, HIT if ok else MISS, (self.now_x, cy), 9)
            pygame.draw.circle(s, ring, (self.now_x, cy), 9 if not self.duet else 11, 2 if not self.duet else 3)
            if self.duet:
                lab = self.font_small.render(f"C{k + 1}", True, ring)
                s.blit(lab, (self.now_x + 14, cy - lab.get_height() / 2))

    def _draw_reference_curve(self, now, t0, t1):
        v = self.song.voices[self.voice_idx]
        if v.curve_t is None or v.curve_m is None:
            return
        ct, cm = v.curve_t, v.curve_m
        i0, i1 = np.searchsorted(ct, [t0, t1])
        col = dim(VOICE_COLORS[self.voice_idx % 8], 0.9)
        seg = []
        prev = None
        for t, m in zip(ct[i0:i1], cm[i0:i1]):
            if not np.isnan(m) and prev is not None and abs(m - prev) > 2.5:
                if len(seg) > 1:
                    pygame.draw.lines(self.screen, col, False, seg, 2)
                seg = []
            prev = None if np.isnan(m) else m
            if np.isnan(m):
                if len(seg) > 1:
                    pygame.draw.lines(self.screen, col, False, seg, 2)
                seg = []
                continue
            seg.append((self.x_of(float(t), now), self.y_of(float(m))))
        if len(seg) > 1:
            pygame.draw.lines(self.screen, col, False, seg, 2)

    def _draw_mixer(self, px, top, wdt):
        tracks = [t for t in self.engine.tracks if t.kind != "guia"]
        if not tracks:
            return top
        s = self.screen
        from .ui import text                        # menor, para caber na coluna
        text(s, tt("faixas   (V voz · B acomp. · M clique)"), (px, top + 1), 11, MUTED, width=W - px - 8)
        y = top + 20
        for t in tracks[:8]:
            own = [vi for vi in self.sung_voices() if t.plays(vi)]
            mine = bool(own)
            col = VOICE_COLORS[t.voice_idx % 8] if t.voice_idx is not None else (170, 176, 196)
            tag = (" ← " + self.singer_tag(own[0])) if self.duet and mine else tt(" ← você")
            name = tt(t.name)[:16] + (tag if mine else "")
            s.blit(self.font_small.render(name, True, TEXT if mine else col), (px, y))
            g = min(1.0, t.effective_gain)
            pygame.draw.rect(s, GRID, (px, y + 16, wdt, 5), border_radius=2)
            if g > 0:
                pygame.draw.rect(s, col, (px, y + 16, wdt * g, 5), border_radius=2)
            y += 26
        return y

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
        x = self._draw_voice_pills(W * 0.42)
        pills_end = x
        tnow = now - self.latency
        if not self.duet:
            # em destaque a nota (curva de scoring.grade); discreta, a precisão nas notas
            sc = self.singers[0].scorer
            p = sc.percent(tnow)
            txt = self.font_mid.render(tt("Nota {0:.0f}", grade(p)), True, TEXT)
            s.blit(txt, (W - txt.get_width() - 16, 10))
            sub = self.font_small.render(tt("precisão nas notas {0:.0f}%", p), True, MUTED)
            s.blit(sub, (W - txt.get_width() - 28 - sub.get_width(), 20))
        else:
            x = W - 16
            for k in reversed(range(len(self.singers))):
                sg = self.singers[k]
                txt = self.font_mid.render(tt("C{0} nota {1:.0f}", k + 1, grade(sg.scorer.percent(tnow))), True,
                                           VOICE_COLORS[sg.voice_idx % 8])
                x -= txt.get_width()
                s.blit(txt, (x, 10))
                x -= 26
        dur = self.song.duration
        m1, s1 = divmod(int(max(0, now)), 60); m2, s2 = divmod(int(dur), 60)
        lvl = tt("nível: {0}   ", tt(self.level.name)) if self.level else ""
        info = (tt("{0}:{1:02d}/{2}:{3:02d}   {4}guia: {5}   oitava livre: {6}   tom: "
                    "{7:+d}   latência: {8} ms", m1, s1, m2, s2, lvl, GUIDE_MODES[self.guide_mode], tt("sim") if self.octave_free else tt("não"), self.transpose, int(self.latency * 1000)))
        it = self.font_small.render(info, True, MUTED)
        s.blit(it, (W - it.get_width() - 16, 56))
        if self.song.chords:
            self._draw_chord(now, pills_end + 8)
        # barra de progresso
        pygame.draw.rect(s, GRID, (0, H - 4, W, 4))
        if dur:
            pygame.draw.rect(s, VOICE_COLORS[self.voice_idx % 8], (0, H - 4, W * min(1, now / dur), 4))

    def _draw_voice_pills(self, limit: float) -> float:
        """As trilhas/vozes (1, 2, … — teclas para trocar). Cabendo, cada uma com o nome
        (curto); não cabendo, a sua com o nome e as outras só com o número."""
        s = self.screen
        shown = [i for i in range(len(self.song.voices)) if i not in self.hidden]
        sung = set(self.sung_voices())

        def short(name: str, n: int) -> str:
            name = name.split(" | ")[-1].strip() or name       # "Fulano | Guitarra" → "Guitarra"
            return name if len(name) <= n else name[:n - 1].rstrip() + "…"

        def text(i: int, full: bool) -> str:
            tag = self.singer_tag(i) if i in sung else ""
            t = f"{i + 1} {short(tt(self.song.voices[i].name), 18)}" if full else str(i + 1)
            return t + (f" · {tag}" if tag else "")

        def width(full_all: bool) -> float:
            return sum(self.font.size(text(i, full_all or i in sung))[0] + 26 for i in shown)

        full_all = len(shown) <= 4 and 16 + width(True) <= limit
        x = 16
        for i in shown:
            col = VOICE_COLORS[i % len(VOICE_COLORS)]
            sel = i in sung
            lab = self.font.render(text(i, full_all or sel), True, BG if sel else col)
            rect = pygame.Rect(x, 50, max(28, lab.get_width() + 18), 28)
            if x + rect.width > limit and not sel:
                continue                                       # não cabe: some (as teclas valem)
            if sel:
                pygame.draw.rect(s, col, rect, border_radius=14)
            else:
                pygame.draw.rect(s, col, rect, 2, border_radius=14)
            s.blit(lab, (rect.centerx - lab.get_width() / 2, 54))
            x += rect.width + 8
        return x

    def _draw_chord(self, now: float, x: float):
        """Exercícios: o acorde que está soando (e o próximo), ao lado das vozes."""
        from .backing import chord_label, transpose_chord
        cs = self.song.chords
        i = max(0, bisect_right([c[0] for c in cs], now) - 1)
        cur = chord_label(transpose_chord(cs[i][1], self.transpose))
        s = self.screen
        lab = self.font_small.render(tt("acorde"), True, MUTED)
        s.blit(lab, (x, 58))
        big = self.font_mid.render(cur, True, (240, 192, 32))
        s.blit(big, (x + lab.get_width() + 8, 48))
        if i + 1 < len(cs) and cs[i + 1][1] != cs[i][1]:
            nxt = self.font_small.render("→ " + chord_label(transpose_chord(cs[i + 1][1], self.transpose)),
                                         True, MUTED)
            s.blit(nxt, (x + lab.get_width() + 16 + big.get_width(), 58))

    def _draw_lyrics(self, now):
        """Letra estilo karaokê. Solo: frase atual + próxima da sua voz.
        Dueto: a frase atual de cada voz cantada, uma linha por cantor."""
        voices = [vi for vi in self.sung_voices() if any(n.lyric for n in self.song.voices[vi].notes)]
        if not voices:
            if self.song.lyrics:
                self._draw_lrc(now)
            return
        tnow = now - self.latency
        y = self.roll.bottom + 16
        if len(voices) == 1:
            vi = voices[0]
            phrases = self._phrases_of(vi)
            idx = self._phrase_idx(phrases, tnow)
            for k, ph in enumerate(phrases[idx: idx + 2]):
                self._blit_phrase(ph, vi, tnow, y, dim_rest=bool(k), big=(k == 0))
                y += 34
        else:
            for vi in voices[:2]:
                phrases = self._phrases_of(vi)
                idx = self._phrase_idx(phrases, tnow)
                if phrases:
                    self._blit_phrase(phrases[idx], vi, tnow, y, dim_rest=False, big=False,
                                      tag=self.singer_tag(vi))
                y += 30

    def _phrases_of(self, vi: int):
        cache = self.__dict__.setdefault("_phr_cache", {})
        v = self.song.voices[vi]
        if cache.get(vi, (None,))[0] is not v:
            cache[vi] = (v, v.phrases())
        return cache[vi][1]

    @staticmethod
    def _phrase_idx(phrases, tnow):
        return next((i for i, p in enumerate(phrases) if p[-1].end + 0.4 >= tnow), len(phrases) - 1)

    def _blit_phrase(self, ph, vi, tnow, y, dim_rest: bool, big: bool, tag: str = ""):
        s = self.screen
        font = self.font_mid if big else self.font
        sung_col = VOICE_COLORS[vi % 8]
        surfs = []
        if tag:
            surfs.append(self.font_small.render(tag + "  ", True, sung_col))
        for n in ph:
            txt = (n.lyric or "").replace("~", "")
            if tnow >= n.end:
                col = sung_col
            elif n.start <= tnow < n.end:
                col = (255, 215, 0) if n.golden else (255, 255, 255)
            else:
                col = MUTED if dim_rest else (190, 194, 210)
            sep = "" if txt.endswith("-") or txt.startswith(" ") else " "
            surfs.append(font.render(txt.rstrip("-") + sep, True, col))
        total = sum(su.get_width() for su in surfs)
        if total > self.roll.width:  # frase longa demais: encolhe
            k_ = self.roll.width / total
            surfs = [pygame.transform.smoothscale(su, (int(su.get_width() * k_), int(su.get_height() * k_)))
                     for su in surfs]
            total = sum(su.get_width() for su in surfs)
        x = self.roll.centerx - total / 2
        for su in surfs:
            s.blit(su, (x, y + (font.get_height() - su.get_height()) / 2)); x += su.get_width()

    def _draw_lrc(self, now):
        """Letra .lrc: linha atual "pintando" da esquerda para a direita + próxima linha."""
        s = self.screen
        lines = self.song.lyrics
        tnow = now - self.latency
        # linha atual = última que já começou (e ainda não acabou há muito tempo)
        idx = None
        for i, ln in enumerate(lines):
            if ln.start <= tnow + 0.15:
                idx = i
            else:
                break
        if idx is not None and tnow > lines[idx].end + 1.5:
            cur, nxt = None, lines[idx + 1] if idx + 1 < len(lines) else None
        elif idx is None:
            cur, nxt = None, lines[0] if lines else None
        else:
            cur, nxt = lines[idx], lines[idx + 1] if idx + 1 < len(lines) else None
        y = self.roll.bottom + 14
        hl = VOICE_COLORS[self.voice_idx % 8]
        duet = getattr(self.song, "_duet", None)
        if cur is not None and duet and cur.singer:
            # dueto marcado na ferramenta: a linha tem a cor e o nome de quem canta
            hl, tag = self._singer_style(cur.singer, duet)
            t = self.font_small.render(tag, True, hl)
            s.blit(t, (self.roll.x + 8, y + 8))
        if cur is not None:
            base = self.font_mid.render(cur.text, True, (190, 194, 210))
            done = self.font_mid.render(cur.text, True, hl)
            maxw = self.roll.width
            if base.get_width() > maxw:
                k = maxw / base.get_width()
                size = (int(base.get_width() * k), int(base.get_height() * k))
                base = pygame.transform.smoothscale(base, size)
                done = pygame.transform.smoothscale(done, size)
            x = self.roll.centerx - base.get_width() / 2
            s.blit(base, (x, y))
            p = cur.progress(tnow)
            if p > 0:
                w = int(base.get_width() * p)
                s.blit(done, (x, y), pygame.Rect(0, 0, w, done.get_height()))
        elif nxt is not None and nxt.start - tnow < 4:
            # contagem antes da próxima linha
            left = max(0, nxt.start - tnow)
            dots = "● " * min(3, int(left) + 1)
            d = self.font_mid.render(dots.strip(), True, hl)
            s.blit(d, (self.roll.centerx - d.get_width() / 2, y))
        y += 34
        if nxt is not None and (cur is not None or nxt.start - tnow < 8):
            if duet and nxt.singer:
                col, tag = self._singer_style(nxt.singer, duet)
                t = self.font_small.render(tag, True, tuple(int(c * 0.7) for c in col))
                s.blit(t, (self.roll.x + 8, y + 3))
            n = self.font.render(nxt.text, True, MUTED)
            if n.get_width() > self.roll.width:
                k = self.roll.width / n.get_width()
                n = pygame.transform.smoothscale(n, (int(n.get_width() * k), int(n.get_height() * k)))
            s.blit(n, (self.roll.centerx - n.get_width() / 2, y))

    def _singer_style(self, singer: int, duet: dict):
        """(cor, nome) de quem canta uma linha da letra no dueto marcado."""
        vs = duet.get("voices", {})
        if singer in vs and vs[singer] < len(self.song.voices):
            vi = vs[singer]
            return VOICE_COLORS[vi % 8], tt(self.song.voices[vi].name)
        some = [vs[k] for k in sorted(vs) if singer & k and vs[k] < len(self.song.voices)]
        if some and len(some) < len(vs):      # só alguns juntos (vocal dividido em 3 ou 4)
            return (250, 210, 80), " + ".join(tt(self.song.voices[vi].name) for vi in some)
        return (250, 210, 80), tt("Juntos")

    def _cents_bar(self, px, my, wdt, c):
        s = self.screen
        pygame.draw.rect(s, GRID, (px, my, wdt, 26), border_radius=6)
        tol_w = wdt * self.tolerance / 200.0
        pygame.draw.rect(s, dim(HIT, 0.5), (px + wdt / 2 - tol_w, my, 2 * tol_w, 26))
        pygame.draw.line(s, TEXT, (px + wdt / 2, my - 4), (px + wdt / 2, my + 30), 1)
        if c is not None:
            cc = max(-100, min(100, c))
            xx = px + wdt / 2 + cc / 100 * (wdt / 2)
            ok = abs(c) <= self.tolerance
            pygame.draw.rect(s, HIT if ok else MISS, (xx - 4, my - 6, 8, 38), border_radius=3)

    def _hint(self, c):
        ok = abs(c) <= self.tolerance
        return ("afinado!" if ok else (tt("suba ↑") if c < 0 else tt("desça ↓"))), ok

    def _level_bar(self, px, ly, wdt, rms, label):
        s = self.screen
        db = 20 * math.log10(max(rms, 1e-6))
        lvl = max(0.0, min(1.0, (db + 60) / 60))      # -60 dB .. 0 dB
        s.blit(self.font_small.render(label, True, MUTED), (px, ly - 18))
        pygame.draw.rect(s, GRID, (px, ly, wdt, 10), border_radius=5)
        col = MUTED if db < -40 else (HIT if db < -6 else MISS)   # baixo / bom / saturando
        pygame.draw.rect(s, col, (px, ly, wdt * lvl, 10), border_radius=5)

    def _draw_tuner(self, now):
        s = self.screen
        px = self.roll.right + 20
        top = self.roll.top
        wdt = 190
        if self.duet:
            y = top
            for k, sg in enumerate(self.singers):
                col = VOICE_COLORS[sg.voice_idx % 8]
                s.blit(self.font_small.render(f"{tt(sg.name)} · {tt(self.song.voices[sg.voice_idx].name)}"[:30],
                                              True, col), (px, y))
                p = sg.current_pitch
                target = self.song.voices[sg.voice_idx].note_at(now - self.latency)
                sung = midi_to_name(p, pt=True) if p is not None else "—"
                tgt = midi_to_name(target.midi, pt=True) if target else "—"
                s.blit(self.font_mid.render(sung, True, TEXT), (px, y + 18))
                arrow = self.font_mid.render("→", True, MUTED)
                s.blit(arrow, (px + 82, y + 18))
                s.blit(self.font_mid.render(tgt, True, col), (px + 112, y + 18))
                self._cents_bar(px, y + 58, wdt, sg.current_cents)
                if sg.current_cents is not None:
                    hint, ok = self._hint(sg.current_cents)
                    s.blit(self.font_small.render(f"{sg.current_cents:+.0f} cents  {hint}", True,
                                                  HIT if ok else MISS), (px, y + 90))
                y += 122
            self._draw_mixer(px, y + 4, wdt)
            for k, sg in enumerate(self.singers):
                self._level_bar(px + k * (wdt // 2 + 5), self.roll.bottom + 30, wdt // 2 - 5,
                                getattr(sg.inp, "level", 0.0), f"mic {k + 1}")
            return
        s.blit(self.font.render(tt("Você está tocando") if self.plucked else tt("Você está "
                                                                              "cantando"),
                                True, MUTED), (px, top))
        p = self.current_pitch
        name = midi_to_name(p, pt=True) if p is not None else "—"
        s.blit(self.font_big.render(name, True, TEXT), (px, top + 24))
        target = self.song.voices[self.voice_idx].note_at(now - self.latency)
        s.blit(self.font.render(tt("Nota esperada"), True, MUTED), (px, top + 100))
        if self.plucked and target is None:          # entre notas: mostra a próxima
            nxt = next((n for n in self.song.voices[self.voice_idx].notes
                        if n.start >= now - self.latency), None)
            target = nxt
        group = (self._chord_groups(self.voice_idx).get("_member", {}).get(id(target))
                 if self.plucked and target is not None else None)
        if group is not None:
            pygame.draw.rect(s, BG, (px, top + 22, wdt + 40, 74))     # altura não serve no acorde
            s.blit(self.font_big.render("♪", True, MUTED), (px, top + 24))
            self._draw_expected_chord(group, px, top, wdt)
            self._draw_mixer(px, top + 312, wdt)
            self._level_bar(px, self.roll.bottom + 30, wdt, getattr(self.inp, "level", 0.0), "entrada")
            return
        tname = midi_to_name(target.midi, pt=True) if target else "—"
        s.blit(self.font_big.render(tname, True, VOICE_COLORS[self.voice_idx % 8]), (px, top + 124))
        if self.plucked and target is not None:
            pcol = string_colors(self.profile).get(target.string, MUTED) if target.string else MUTED
            s.blit(self.font.render(note_position_label(target, self.profile.tuning), True, pcol),
                   (px, top + 176))
        # medidor de cents
        my = top + 220
        c = self.current_cents
        self._cents_bar(px, my, wdt, c)
        if c is not None:
            hint, ok = self._hint(c)
            s.blit(self.font.render(f"{c:+.0f} cents  {hint}", True, HIT if ok else MISS), (px, my + 40))
        s.blit(self.font_small.render("−100", True, MUTED), (px, my + 30 if c is None else my + 64))
        lab = self.font_small.render("+100", True, MUTED)
        s.blit(lab, (px + wdt - lab.get_width(), my + 30 if c is None else my + 64))
        self._draw_mixer(px, my + 92, wdt)
        self._level_bar(px, self.roll.bottom + 30, wdt, getattr(self.inp, "level", 0.0),
                        tt("entrada") if self.plucked else tt("microfone"))

    def _draw_expected_chord(self, group, px, top, wdt):
        """No lugar da nota esperada: o nome do acorde e o diagrama (da própria tablatura)."""
        from .chords import draw_diagram, group_frets, label
        s = self.screen
        # "Nota esperada" já foi escrito; cobre com "Acorde esperado"
        pygame.draw.rect(s, BG, (px, top + 98, wdt + 20, 24))
        s.blit(self.font.render(tt("Acorde esperado"), True, MUTED), (px, top + 100))
        name = label(self._chord_name(group)) or tt("acorde")
        s.blit(self.font_big.render(name, True, (240, 192, 32)), (px, top + 122))
        frets = group_frets(group)
        if frets:
            box = pygame.Rect(px + 28, top + 180, 120, 118)
            draw_diagram(s, box, frets, self.n_strings, self.font_small)
        sc = self.scorers[self.voice_idx]
        top_n = next((n for n in group if n.scored), group[0])
        acc = sc.chord_reading(top_n) if hasattr(sc, "chord_reading") else None
        if acc is not None:
            col = tuple(int(MISS[i] + (HIT[i] - MISS[i]) * acc) for i in range(3))
            word = (tt("soou") if acc >= 0.8 else
                    tt("faltou nota") if acc >= 0.3 else tt("outro acorde?"))
            s.blit(self.font_small.render(word, True, col), (px, top + 300))

    def _draw_results(self):
        s = self.screen
        rows = len(self.singers) if self.duet else len(self.song.voices) - len(self.hidden)
        cel = self.celebration
        extra = cel.lines() if cel is not None else []
        box = pygame.Rect(0, 0, 600, 120 + 40 * rows + 30 * len(extra)
                          + (24 if (self.plucked or self.midi_mode) and not self.duet else 0))
        box.center = self.roll.center
        now = time.perf_counter()
        if cel is not None:                       # confete atrás do quadro (texto legível)
            cel.draw_confetti(s, now)
            cel.draw_banner(s, self.font_mid, box.centerx, box.top - 34, now)
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=16)
        pygame.draw.rect(s, GRID_C, box, 2, border_radius=16)
        t = self.font_mid.render(tt("Resultado"), True, TEXT)
        s.blit(t, (box.centerx - t.get_width() / 2, box.top + 18))
        if self.duet:
            best = max(self.singers, key=lambda sg: sg.scorer.percent())
            for k, sg in enumerate(self.singers):
                p = sg.scorer.percent()
                crown = "  ★" if sg is best and p > 0 else ""
                line = self.font.render(tt("{0} — {1}: nota {2:.0f}   (precisão nas notas "
                                            "{3:.0f}%){4}", tt(sg.name), tt(self.song.voices[sg.voice_idx].name), grade(p), p, crown),
                                        True, VOICE_COLORS[sg.voice_idx % 8])
                s.blit(line, (box.left + 40, box.top + 64 + 40 * k))
            self._draw_outcome_lines(extra, box, box.top + 64 + 40 * len(self.singers) + 6)
            h = self.font_small.render(tt("R ou ESPAÇO para {0} de novo · X trocar as vozes", tt("tocar") if self.plucked else tt("cantar")), True, MUTED)
            s.blit(h, (box.centerx - h.get_width() / 2, box.bottom - 30))
            return
        shown = [i for i in range(len(self.song.voices)) if i not in self.hidden]
        for row, i in enumerate(shown):
            v, sc = self.song.voices[i], self.scorers[i]
            p = sc.percent()
            col = VOICE_COLORS[i % 8]
            mine = i == self.voice_idx
            line = (self.font_mid if mine else self.font).render(
                tt("{0}: nota {1:.0f}", tt(v.name), grade(p)) + (tt("  ← você") if mine else ""), True, col)
            y = box.top + 62 + 40 * row
            s.blit(line, (box.left + 40, y))
            sub = self.font_small.render(tt("precisão nas notas {0:.0f}%", p), True, MUTED)
            s.blit(sub, (box.right - 40 - sub.get_width(), y + line.get_height() - sub.get_height() - 2))
        y = box.top + 62 + 40 * len(shown)
        if self.plucked or self.midi_mode:
            sc = self.scorers[self.voice_idx]
            txt = self._midi_summary(sc) if self.midi_mode else self._timing_summary(sc)
            line = self.font_small.render(txt, True, MUTED)
            s.blit(line, (box.left + 40, y))
            y += 24
        self._draw_outcome_lines(extra, box, y + 6)
        h = self.font_small.render(tt("R ou ESPAÇO para {0} de novo · 1–9 trocar de voz", tt("tocar") if self.plucked or self.midi_mode else tt("cantar"))
                                   + (tt(" · ESC menu") if self.from_menu else ""), True, MUTED)
        s.blit(h, (box.centerx - h.get_width() / 2, box.bottom - 30))

    def _draw_outcome_lines(self, lines, box, y):
        for text, col, strong in lines:
            t = (self.font_mid if strong else self.font).render(text, True, col)
            self.screen.blit(t, (box.centerx - t.get_width() / 2, y))
            y += 30

    @staticmethod
    def _timing_summary(sc) -> str:
        """Guitarra: 'ataque médio 23 ms atrasado · 2 palhetadas fora de hora'."""
        dts = [sc.timing_of(n) for n in sc.voice.notes]
        dts = [d for d in dts if d is not None]
        if not dts:
            return tt("nenhuma palhetada no tempo das notas")
        med = float(np.median(dts)) * 1000
        ms, n, tot = abs(med), len(dts), len(sc.voice.notes)
        out = (tt("ataque mediano {0:.0f} ms atrasado · {1}/{2} notas palhetadas", ms, n, tot) if med > 0 else
               tt("ataque mediano {0:.0f} ms adiantado · {1}/{2} notas palhetadas", ms, n, tot))
        if sc.extra_onsets:
            out += tt(" · {0} fora de hora", len(sc.extra_onsets))
        return out

    # ------------------------------------------------------------ loop main
    def run(self, standalone: bool = True) -> bool:
        """Loop principal. ESC encerra; devolve True se a janela foi fechada (sair de vez).
        Com standalone=False (aberto pelo menu) reaproveita a janela e não encerra o pygame."""
        if standalone or pygame.display.get_surface() is None:
            self.init_display()
        else:
            self._init_fonts(pygame.display.get_surface())
        self.from_menu = not standalone
        fps = pygame.time.Clock()
        running = True
        closed = False
        last_wall = time.perf_counter()
        try:
            while running:
                for ev in display.events():
                    if ev.type == pygame.QUIT:
                        running = False; closed = True
                    elif ev.type in (pygame.KEYDOWN, pygame.KEYUP):
                        ck = self.singers[0].inp
                        if getattr(ck, "computer", False) and ck.handle(ev):
                            continue                  # a tecla era do instrumento
                        if ev.type == pygame.KEYDOWN:
                            running = self.handle_key(ev.key, ev.mod)
                now = self.clock.now()
                wall = time.perf_counter()
                if self.clock.running:
                    self.practice_seconds += min(0.25, wall - last_wall)
                    self.update(now)
                    if self.finished:
                        self.clock.pause()
                elif self.midi_mode:            # parado: o que você toca soa e acende, sem nota
                    for sg in self.singers:
                        self._update_midi(sg, now)
                last_wall = wall
                self.draw(now)
                pygame.display.flip()
                fps.tick(60)
        finally:
            mics = []
            for sg in self.singers:
                sg.inp.stop()
                m = getattr(sg.inp, "mic", None)   # canal de uma interface: fecha o stream
                if m is not None and m not in mics:
                    mics.append(m)
            for m in mics:
                m.stop()
            self.engine.close()
            if standalone:
                pygame.quit()
        return closed
