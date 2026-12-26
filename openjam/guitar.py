"""Guitarra e baixo — notas soltas (melodias, riffs, escalas, linhas de baixo).

A guitarra difere da voz em três pontos que mudam a análise e a pontuação:

* a nota é PINÇADA: tem um ataque forte e depois só decai. O que importa é tocar a
  altura certa NO TEMPO CERTO, não "sustentar" a nota como no canto;
* a extensão vai do Mi2 (82 Hz, 6ª corda solta) ao Mi6 (~1319 Hz, 24ª casa);
* o sinal vem, de preferência, direto da interface (DI): limpo, sem eco da sala.

Este módulo reúne:
  guitar_detector()   YIN ajustado para a extensão da guitarra;
  OnsetTracker        detector de ataques (palhetadas) em tempo real;
  analyze_guitar()    gravação → lista de notas tocadas (ataque + altura);
  PluckScorer         pontuação por nota: altura logo após o ataque × precisão de tempo;
  synth_pluck(), simulate_guitarist()   "guitarrista sintético" para testes e voz-guia;
  suggest_position(), nearest_string()  corda/casa sugerida e afinador;
  guitar_demo_song()  exercício de demonstração (cordas soltas, escala, melodia);
  InstrumentProfile   o que muda de um instrumento de corda pinçada para outro (afinação,
                      extensão, quadro do YIN, janela de altura, digitação): GUITAR, BASS,
                      BASS5; profile_for() escolhe pelo instrumento e pela afinação;
  bass_demo_song()    demonstração do baixo.

O baixo usa tudo isto com o seu perfil: só muda a régua, não o algoritmo.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .model import Note, Song, Voice, regular_beats
from .i18n import tt
from .pitch import NOTE_NAMES_PT, YinDetector, midi_to_hz, midi_to_name

# afinação padrão, da 6ª corda (mais grave) para a 1ª: Mi2 Lá2 Ré3 Sol3 Si3 Mi4
STANDARD_TUNING = (40, 45, 50, 55, 59, 64)
STRING_NAMES = ("Mi", "Lá", "Ré", "Sol", "Si", "Mi")
GUITAR_RANGE = (40, 88)          # Mi2 .. Mi6 (24 casas)
ONSET_BUFFER = 8192              # amostras que o OnsetTracker precisa ver a cada chamada
PLUCKED = ("guitarra", "baixo")  # instrumentos de corda pinçada (tablatura, PluckScorer)


# ------------------------------------------------------- perfil do instrumento
@dataclass(frozen=True)
class InstrumentProfile:
    """Tudo o que muda de um instrumento de corda pinçada para outro. O algoritmo
    (YIN + ataques + PluckScorer + tablatura) é o mesmo; só a régua muda.

    tuning    cordas soltas em MIDI, da mais GRAVE para a mais aguda (a corda 1 da
              tablatura é a última);
    fmin/fmax faixa do YIN (um pouco além da extensão, para afinação baixa e casas altas);
    frame     amostras do quadro de altura: o YIN precisa de ~2 períodos da nota mais
              grave além da defasagem máxima (2 × sr/fmin);
    attack/judge  janela de altura depois do ataque (s). O quadro olha para trás, então
              `attack` tem de passar do tamanho do quadro para não misturar a nota anterior;
    hand_span casas que a mão alcança sem mudar de posição (digitação automática);
    synth     parâmetros do instrumento sintético dos testes (synth_pluck)."""
    id: str
    name: str
    tuning: tuple
    frets: int = 24
    fmin: float = 70.0
    fmax: float = 1400.0
    threshold: float = 0.12
    min_rms: float = 0.004
    frame: int = 2048
    attack: float = 0.05
    judge: float = 0.20
    hand_span: int = 4
    onset: tuple = ()           # pares (parâmetro, valor) para o OnsetTracker
    synth: tuple = ()           # pares (parâmetro, valor) para synth_pluck

    @property
    def strings(self) -> int:
        return len(self.tuning)

    @property
    def range(self) -> tuple[int, int]:
        return self.tuning[0], self.tuning[-1] + self.frets

    @property
    def string_names(self) -> tuple:
        """Nome da nota de cada corda solta, da mais grave para a mais aguda."""
        return tuple(NOTE_NAMES_PT[m % 12] for m in self.tuning)

    def open_midi(self, corda: int) -> int:
        """Corda solta (1 = a mais aguda) → MIDI."""
        return self.tuning[self.strings - corda]

    def string_name(self, corda: int) -> str:
        return self.string_names[self.strings - corda]

    def detector(self, sr: int = 44100) -> YinDetector:
        return YinDetector(sr, fmin=self.fmin, fmax=self.fmax, threshold=self.threshold,
                           min_rms=self.min_rms)

    def onset_tracker(self, sr: int = 44100) -> "OnsetTracker":
        return OnsetTracker(sr, **dict(self.onset))

    def with_tuning(self, tuning) -> "InstrumentProfile":
        """O mesmo perfil com outra afinação (drop D, baixo de 5 cordas…); a faixa do YIN
        desce se a corda mais grave pedir."""
        from dataclasses import replace
        tuning = tuple(int(m) for m in tuning)
        low_hz = midi_to_hz(min(tuning) - 1.5)            # folga de 1,5 semitom
        fmin = min(self.fmin, low_hz)
        frame = self.frame
        while frame < 2 * 44100 / fmin * 1.25:             # ~2 períodos + folga (a 44,1 kHz)
            frame *= 2
        return replace(self, tuning=tuning, fmin=fmin, frame=frame)


# guitarra: Mi2 (82 Hz) … Mi6 (1319 Hz). Quadro de 2048: no Mi2 cabem ~2 períodos além
# da janela, o que basta (ver docs/guitarra.md)
# batida lenta (acorde passando pelas cordas em 50–100 ms com o anterior ainda soando): ver
# OnsetTracker.slow_db. Medido numa gravação de batidas seguidas: 29 → 49 de 62 batidas, sem
# mudar nada nas gravações de notas soltas nem no silêncio
GUITAR = InstrumentProfile("guitarra", "Guitarra", STANDARD_TUNING,
                           onset=(("slow_db", 7.0), ("slow_gap", 0.2)))

# baixo de 4 cordas: Mi1 (41 Hz) … Sol4 (392 Hz, 24ª casa). O período do Mi1 é 24 ms: o
# quadro passa a 4096 amostras (93 ms) e, como ele olha para trás, a altura só é julgada de
# 100 ms a 350 ms depois do ataque. Na digitação, a mão abre 3 casas (dedos 1-2-4 nas casas
# graves, que no baixo são largas). A fundamental do baixo no captador costuma ser mais
# fraca que o 2º harmônico, e o ataque com os dedos é macio (pouco "clique").
BASS = InstrumentProfile("baixo", "Baixo", (28, 33, 38, 43), frets=24,
                         fmin=36.0, fmax=480.0, threshold=0.12, min_rms=0.004,
                         frame=4096, attack=0.10, judge=0.25, hand_span=3,
                         onset=(("smooth", 4), ("rise_db", 6.0)),
                         synth=(("pluck_pos", 0.12), ("decay", 1.6), ("click", 0.05),
                                ("bright", 0.6), ("attack_drop_db", 6.0)))
# baixo de 5 cordas: Si0 (31 Hz) a mais
BASS5 = BASS.with_tuning((23, 28, 33, 38, 43))

PROFILES = {"guitarra": GUITAR, "baixo": BASS}


def profile_for(instrument: str, tuning=None, notes=None) -> InstrumentProfile:
    """Perfil do instrumento. `tuning` (da partitura, grave → aguda) troca a afinação;
    sem ela, notas abaixo do Mi1 no baixo pedem o de 5 cordas."""
    base = PROFILES.get(instrument, GUITAR)
    if tuning:
        return base.with_tuning(sorted(tuning)) if tuple(sorted(tuning)) != base.tuning else base
    if base is BASS and notes and min(n.midi for n in notes) < BASS.tuning[0] - 0.5:
        return BASS5
    return base


def fit_to_range(notes: list[Note], profile: InstrumentProfile, center: Optional[float] = None) -> int:
    """Desce uma melodia de oitava em oitava até a região do instrumento (uma melodia de
    canto tocada no baixo). Para quando a mediana chega perto de `center` (padrão: uma
    oitava e meia acima da corda mais grave) ou quando a nota mais grave sairia do braço.
    Altera as notas; devolve o deslocamento em semitons (0 ou múltiplo de −12)."""
    if not notes:
        return 0
    lo = profile.range[0]
    center = lo + 19 if center is None else center
    med = float(np.median([n.midi for n in notes]))
    low = min(n.midi for n in notes)
    shift = 0
    while med + shift > center and low + shift - 12 >= lo - 0.5:
        shift -= 12
    if shift:
        for n in notes:
            n.midi += shift
            n.string = n.fret = None
    return shift


# ----------------------------------------------------------------- detecção
def guitar_detector(sr: int = 44100, profile: Optional[InstrumentProfile] = None) -> YinDetector:
    """YIN para guitarra: de ~70 Hz (abaixo do Mi2, cobre afinação um pouco baixa) a
    ~1400 Hz. Limiar de volume menor que o da voz: o sinal DI costuma ser baixo.
    Com `profile`, a faixa do instrumento (ex.: BASS)."""
    return (profile or GUITAR).detector(sr)


class OnsetTracker:
    """Detecta ataques (palhetadas) em tempo real.

    A cada chamada recebe as últimas amostras (pelo menos ONSET_BUFFER) e o instante
    `t` da última delas; devolve os instantes dos ataques novos. Método: energia por
    blocos de 256 amostras (~6 ms) do sinal PRÉ-ENFATIZADO (diferença primeira), que
    realça o "clique" da palheta; há ataque quando um bloco sobe `rise_db` acima da
    mediana dos blocos anteriores. Detecta também a mesma nota palhetada de novo
    enquanto a anterior ainda soa. Cada ataque só é confirmado ~50 ms depois
    (`lookahead`, ~50 ms), para descartar o ruído da palheta encostando na corda.

    `smooth`: a energia de cada bloco é medida nos últimos `smooth` blocos. Com 1 (guitarra)
    é o bloco sozinho; no baixo, o período do Mi1 (24 ms) é bem maior que um bloco (6 ms) e
    a energia oscilaria dentro da própria onda, criando ataques falsos — lá ela é medida em
    4 blocos (~23 ms), sem perder a resolução de tempo.

    `slow_db` (guitarra): também vale a subida LENTA — os agudos de agora contra o mínimo de
    ~17–90 ms antes passam de `slow_db` e são o pico da vizinhança. Pega a batida de acorde
    que passa pelas cordas devagar com o acorde anterior ainda soando, onde o salto de um
    bloco só não chega a `rise_db`. `slow_gap`: distância mínima até a batida anterior (uma
    batida lenta não vira duas)."""

    def __init__(self, sr: int = 44100, block: int = 256, rise_db: float = 9.0,
                 history: int = 6, min_gap: float = 0.06, floor_rms: float = 0.003,
                 refractory: float = 0.12, lookahead: int = 9, pretouch_db: float = 12.0,
                 smooth: int = 1, slow_db: Optional[float] = None, slow_back: tuple = (3, 16),
                 slow_gap: float = 0.15):
        self.slow_db, self.slow_back, self.slow_gap = slow_db, slow_back, slow_gap
        self.sr, self.block, self.rise_db = sr, block, rise_db
        self.smooth = max(1, int(smooth))
        self.history, self.min_gap, self.floor_rms = history, min_gap, floor_rms
        self.refractory = refractory
        self.lookahead = lookahead                    # blocos (~30 ms) de espera para confirmar
        self.pretouch = 10 ** (-pretouch_db / 20)
        self.reset()

    def reset(self) -> None:
        self.last_t = -math.inf          # fim do último bloco já examinado
        self.last_onset = -math.inf
        self.last_peak = 0.0

    def update(self, x: np.ndarray, t: float) -> list[float]:
        x = np.asarray(x, np.float64)
        if x.ndim > 1:
            x = x.mean(axis=1)
        b = self.block
        n = len(x) // b
        h0 = self.history + self.smooth - 1      # 1º bloco com referência completa
        if n <= h0:
            return []
        x = x[len(x) - n * b:]
        d = np.diff(x, prepend=x[0])
        e2 = np.mean(d.reshape(n, b) ** 2, axis=1)
        l2 = np.mean(x.reshape(n, b) ** 2, axis=1)
        sm = self.smooth
        if sm > 1:                         # média dos últimos `sm` blocos (energia)
            k = np.ones(sm) / sm
            e2 = np.convolve(e2, k)[:n]
            l2 = np.convolve(l2, k)[:n]
            e2[:sm - 1] = e2[sm - 1]
            l2[:sm - 1] = l2[sm - 1]
        e = np.sqrt(e2) + 1e-9
        lvl = np.sqrt(l2) + 1e-9
        slow = None
        if self.slow_db is not None:
            # subida LENTA: os agudos (3 blocos, ~17 ms) contra o MÍNIMO de ~17–90 ms antes.
            # A batida de acorde passa pelas cordas em 50–100 ms e o acorde anterior ainda
            # soa: o salto de um bloco só (acima) não chega a `rise_db`, mas a subida no todo
            # chega (medido: mediana 12 dB; fora das batidas, até ~6 dB)
            es = np.convolve(e2, np.ones(3) / 3)[:n]
            es[:2] = es[2]                    # começo do buffer: a média ainda não está cheia
            es = 10 * np.log10(es + 1e-14)
            sb0, sb1 = self.slow_back
            slow = np.zeros(n)
            for i in range(sb1, n):
                slow[i] = es[i] - es[i - sb1:i - sb0 + 1].min()
        out = []
        la = self.lookahead
        for i in range(h0, n - la):
            t_end = t - (n - 1 - i) * b / self.sr
            if t_end <= self.last_t + 1e-9:
                continue
            self.last_t = t_end
            if lvl[i] < self.floor_rms:
                continue
            # referência: os blocos de ANTES da janela medida (com smooth > 1, a janela do
            # bloco i já inclui os sm − 1 anteriores)
            j = i - self.smooth + 1
            ref = float(np.median(e[j - self.history:j]))
            ref_l = float(np.median(lvl[j - self.history:j]))
            # sobe o "clique" (agudos) OU o volume geral (ajuda com ruído/zumbido de captador)
            fast = (20 * math.log10(e[i] / ref) >= self.rise_db
                    or 20 * math.log10(lvl[i] / ref_l) >= self.rise_db - 3)
            # encostar a palheta na corda antes de palhetar faz um ruidinho ~20 dB abaixo do
            # ataque de verdade: só vale se este bloco chegar perto do pico dos próximos ~50 ms
            if fast and e[i] < float(e[i:i + la + 1].max()) * self.pretouch:
                fast = False
            if not fast:
                if (slow is None or i < self.slow_back[1] or slow[i] < self.slow_db
                        or slow[i] < slow[max(0, i - la):i + la + 1].max()):
                    continue
                # batida lenta: o instante é o começo da subida (o bloco, para trás, em que a
                # subida passa da metade da de agora)
                k = i
                while k > i - self.slow_back[1] and slow[k - 1] >= 0.5 * slow[i]:
                    k -= 1
                t_on = t_end - (i - k + 1) * b / self.sr
                if t_on - self.last_onset < self.slow_gap:
                    continue
                out.append(t_on)
                self.last_onset = t_on
                self.last_peak = float(e[i])
                continue
            # instante preciso: 1ª amostra (nos blocos medidos) que passa de 3× o nível anterior
            i0 = max(0, i - sm + 1)
            seg = np.abs(d[i0 * b:(i + 1) * b])
            k = int(np.argmax(seg > 3 * ref)) if (seg > 3 * ref).any() else len(seg) - b // 2
            t_on = t_end - (len(seg) - k) / self.sr
            gap = t_on - self.last_onset
            # repique logo depois de uma palhetada (palheta raspando, corda batendo):
            # até `refractory` s, só conta se o clique for tão forte quanto o anterior
            if gap < self.min_gap or (gap < self.refractory and e[i] < self.last_peak):
                continue
            out.append(t_on)
            self.last_onset = t_on
            self.last_peak = float(e[i])
        return out


@dataclass
class PlayedNote:
    onset: float           # segundos
    midi: Optional[float]  # None = não deu para medir a altura (abafada, ruído)
    confidence: float      # fração de quadros com altura confiável

    @property
    def name(self) -> str:
        return midi_to_name(self.midi, pt=True) if self.midi is not None else "?"

    @property
    def cents(self) -> Optional[float]:
        """Desvio em relação ao semitom mais próximo (afinação da corda/dedo)."""
        return None if self.midi is None else (self.midi - round(self.midi)) * 100


def analyze_guitar(signal: np.ndarray, sr: int, fps: float = 100.0,
                   profile: Optional[InstrumentProfile] = None) -> list[PlayedNote]:
    """Gravação de guitarra (ou baixo, com `profile`) → notas tocadas. Usa exatamente os
    mesmos detectores da análise ao vivo, para que os números medidos valham para o jogo."""
    x = np.asarray(signal, np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    prof = profile or GUITAR
    det, onsets = prof.detector(sr), prof.onset_tracker(sr)
    frame, hop = prof.frame, int(sr / fps)
    att = max(0.04, frame / 2 / sr)          # centro do quadro já depois do ataque
    pad = np.concatenate([np.zeros(ONSET_BUFFER, np.float32), x])
    on_t, frames = [], []
    for end in range(hop, len(x) + hop, hop):
        e = min(end, len(x))
        t = e / sr
        buf = pad[e: e + ONSET_BUFFER]          # = x[e-ONSET_BUFFER:e] com zeros antes
        on_t += onsets.update(buf, t)
        r = det.detect(buf[-frame:])
        if r.hz and r.confidence > 0.5:
            frames.append((t - frame / 2 / sr, r.midi))
    ft = np.array([f[0] for f in frames]) if frames else np.zeros(0)
    fm = np.array([f[1] for f in frames]) if frames else np.zeros(0)
    out = []
    for k, t0 in enumerate(on_t):
        t1 = min(on_t[k + 1] if k + 1 < len(on_t) else math.inf, t0 + att + 0.31)
        sel = (ft >= t0 + att) & (ft <= t1)
        n_total = max(1, int((t1 - t0 - att) * fps)) if t1 < math.inf else 1
        if sel.sum() == 0:
            out.append(PlayedNote(t0, None, 0.0)); continue
        out.append(PlayedNote(t0, float(np.median(fm[sel])),
                              min(1.0, float(sel.sum()) / n_total)))
    return out


# ---------------------------------------------------------------- pontuação
@dataclass
class _PluckState:
    frames: list = field(default_factory=list)   # (t, cents | None)
    onsets: list = field(default_factory=list)   # palhetadas candidatas (a melhor vale)


class SpectrumHistory:
    """Espectros dos últimos quadros (≈ 0,6 s), para comparar "antes" e "depois" de uma
    palhetada (ver verify_expected)."""

    N = 4096          # amostras por quadro: resolve semitons a partir do 2º harmônico no Mi2
    NFFT = 16384

    def __init__(self, sr: int = 44100, keep: float = 0.8):
        from collections import deque
        self.sr = sr
        self.items = deque()
        self.keep = keep
        self._win = np.hanning(self.N)

    def push(self, t: float, frame: np.ndarray) -> None:
        x = np.asarray(frame[-self.N:], np.float64)
        if len(x) < self.N:
            return
        self.items.append((t, np.abs(np.fft.rfft((x - x.mean()) * self._win, self.NFFT))))
        while self.items and self.items[0][0] < t - self.keep:
            self.items.popleft()

    def clear(self) -> None:
        self.items.clear()

    def before(self, t: float):
        """Espectro do último quadro que termina antes de t (ou None)."""
        out = None
        for tt, sp in self.items:
            if tt <= t:
                out = sp
            else:
                break
        return out

    def latest(self):
        return self.items[-1][1] if self.items else None


def _harmonic_sum(spec: np.ndarray, midi: float, sr: int, nfft: int, n_harm: int = 6):
    f0 = midi_to_hz(midi)
    df = sr / nfft
    tot = 0.0
    for h in range(1, n_harm + 1):
        f = h * f0
        if f > 5000:
            break
        i = f / df
        lo, hi = int(i * 0.985), int(math.ceil(i * 1.015)) + 1
        tot += float(spec[lo:hi].max()) / math.sqrt(h)
    return tot


def verify_expected(hist: SpectrumHistory, onset: float, expected_midi: float,
                    min_share: float = 0.4, lowest: int = GUITAR_RANGE[0]) -> Optional[float]:
    """A nota esperada foi a que a palhetada trouxe? Confere na ENERGIA NOVA: o espectro de
    agora menos o de antes da palhetada (o que já soava — cordas soltas deixadas soando —
    some na diferença). Testa todas as notas de Mi2 até uma oitava acima da esperada pela
    soma de harmônicos; aceita se a esperada vence e se boa parte (`min_share`) da energia
    dela é nova. Devolve a altura medida (MIDI) ou None. `lowest`: nota mais grave do
    instrumento (Mi2 na guitarra, Mi1 no baixo).

    É o que resolve os arpejos com cordas soando juntas, onde o YIN (monofônico) falha:
    nas gravações reais, cordas soltas deixadas soando — Ré3, Si3 e Mi4 sem altura ou lidos
    como Mi2 pelo YIN — são todas reconhecidas; e um Mi2 tocado no lugar de Si3/Mi4/Mi3/Si2,
    ou um semitom errado, não é aceito."""
    before, now = hist.before(onset - 0.005), hist.latest()
    if before is None or now is None:
        return None
    sr, nfft = hist.sr, hist.NFFT
    new = np.maximum(0.0, now - before)
    exp = int(round(expected_midi))
    scores = {m: _harmonic_sum(new, m, sr, nfft) for m in range(min(lowest - 2, exp - 12), exp + 13)}
    if max(scores, key=scores.get) != exp:
        return None
    if scores[exp] < min_share * (_harmonic_sum(now, exp, sr, nfft) + 1e-12):
        return None
    # oitava abaixo tocada? Ela tem os harmônicos da esperada (os pares) e mais os ímpares:
    # se os ímpares dela também são energia nova, quem soou foi a oitava de baixo.
    # (real: oitava abaixo tocada 0,42–0,56; nota certa ≤ 0,03)
    # (só se a oitava de baixo existir no instrumento)
    f_sub, df = midi_to_hz(expected_midi - 12), sr / nfft
    if expected_midi - 12 >= lowest - 0.5:
        odd = 0.0
        for k in (1, 3, 5):
            i = k * f_sub / df
            odd += float(new[int(i * 0.985):int(math.ceil(i * 1.015)) + 1].max()) / math.sqrt(k)
        if odd > 0.2 * scores[exp]:
            return None
    # altura medida: pico mais forte entre os 4 primeiros harmônicos, com interpolação
    f0, df = midi_to_hz(expected_midi), sr / nfft
    best = None
    for h in range(1, 5):
        i = h * f0 / df
        lo, hi = int(i * 0.985), int(math.ceil(i * 1.015)) + 1
        j = lo + int(np.argmax(now[lo:hi]))
        if best is None or now[j] > best[0]:
            best = (now[j], j, h)
    _, j, h = best
    a, b, c = now[j - 1], now[j], now[j + 1]
    den = a - 2 * b + c
    f = (j + (0.5 * (a - c) / den if abs(den) > 1e-12 else 0.0)) * df / h
    return 69.0 + 12.0 * math.log2(f / 440.0) if f > 0 else None


def _template(pcs) -> np.ndarray:
    return np.array([1.0 if p in pcs else 0.0 for p in range(12)])


_TRIADS = [_template({(r + i) % 12 for i in q}) for r in range(12) for q in ((0, 4, 7), (0, 3, 7))]


def _cos(a: np.ndarray, b: np.ndarray) -> float:
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


CHORD_FULL = 0.6     # fração das notas do acorde (baixo vale o dobro) que já dá nota cheia


def chord_presence(hist: SpectrumHistory, onset: float, expected: list[float],
                   lowest: int = GUITAR_RANGE[0]) -> Optional[tuple[float, list[bool]]]:
    """O acorde esperado soou nesta batida? Versão crua ("verificar, não transcrever"):

    * para cada nota esperada (a altura exata vem da tablatura), mede a ENERGIA NOVA nos
      harmônicos dela — espectro de agora menos o de antes da batida, como o
      `verify_expected`; a nota "está lá" se boa parte da energia dela é nova e se ela não
      é desprezível perto da mais forte do acorde;
    * castigo para outro acorde: um croma da energia nova (fundamental e oitava de cada
      nota) é comparado (cosseno) com o molde do acorde esperado e com os 24 acordes
      maiores e menores; se algum deles combina bem melhor — tocou C no lugar de Am, por
      exemplo —, a presença cai.

    Devolve (presença 0–1, [encontrada?] por nota) ou None se ainda não há espectros. O
    baixo (nota mais grave) pesa o dobro. Harmônicos comuns fazem notas do acorde
    "aparecerem" mesmo sem ser tocadas (o Mi3 dentro do Mi2): é o limite desta versão."""
    before, now = hist.before(onset - 0.005), hist.latest()
    if before is None or now is None or not expected:
        return None
    sr, nfft = hist.sr, hist.NFFT
    new = np.maximum(0.0, now - before)
    hs_new = [_harmonic_sum(new, m, sr, nfft, 4) for m in expected]
    hs_now = [_harmonic_sum(now, m, sr, nfft, 4) for m in expected]
    top = max(hs_new) + 1e-12
    found = [hn >= 0.3 * (hw + 1e-12) and hn >= 0.08 * top for hn, hw in zip(hs_new, hs_now)]
    lo = min(expected)
    w = [2.0 if m == lo else 1.0 for m in expected]
    frac = sum(wi for wi, f in zip(w, found) if f) / sum(w)
    # croma da energia nova (fundamental + oitava), da nota mais grave do instrumento a 3 oitavas
    df = sr / nfft
    chroma = np.zeros(12)
    for m in range(lowest, lowest + 40):
        f0 = midi_to_hz(m)
        for h, g in ((1, 1.0), (2, 0.7)):
            i = h * f0 / df
            a, b = int(i * 0.985), int(math.ceil(i * 1.015)) + 1
            if b < len(new):
                chroma[m % 12] += g * float(new[a:b].max())
    # o croma combina melhor com o acorde esperado do que com qualquer maior/menor?
    pcs = {int(round(m)) % 12 for m in expected}
    best = max(_cos(chroma, t) for t in _TRIADS)
    if best <= 1e-9:          # nada de energia nova (cordas abafadas logo depois da batida)
        return 0.0, [False] * len(expected)
    ratio = _cos(chroma, _template(pcs)) / best
    penalty = max(0.0, min(1.0, (ratio - 0.85) / 0.10))
    return frac * penalty, found


@dataclass
class PluckScorer:
    """Pontuação de notas pinçadas. Mesma interface do `Scorer` da voz (feed,
    note_accuracy, total, percent, reset) mais `feed_onset` para os ataques.

    Nota = altura × tempo:
      altura  fração dos quadros afinados logo depois do ataque (de `attack` até
              `judge` segundos; 70% já vale nota cheia, a nota decai e oscila);
      tempo   1,0 até ±`full_window` do início escrito; cai até 0,5 no limite de `window`.
              Sem ataque detectado, mas com a altura certa (ligado, hammer-on):
              `legato_credit`;
              se a nota anterior for a MESMA, sem nova palhetada vale 0 (deixar a
              nota anterior soando não conta)."""
    voice: Voice
    tolerance_cents: float = 50.0
    octave_free: bool = False
    window: float = 0.15
    attack: float = 0.05
    judge: float = 0.20
    sr: int = 44100
    full_window: float = 0.05     # até aqui o ataque vale tempo cheio
    legato_credit: float = 0.5    # nota certa sem palhetada (ligado)
    lowest: int = GUITAR_RANGE[0]  # nota mais grave do instrumento (verify_expected)
    state: dict = field(default_factory=dict)
    extra_onsets: list = field(default_factory=list)   # palhetadas fora de qualquer nota
    last_fixed: Optional[float] = None   # altura corrigida no último feed (corda grave soando)
    # acordes: id(nota avaliada) → {palhetada (ou None): (presença, [encontrada?])}
    chord_eval: dict = field(default_factory=dict)
    # o acorde vale pela leitura (presença × tempo da batida). Desligado, vale só pela batida
    # no tempo e a leitura é só mostrada. Ficou desligado enquanto a leitura parecia
    # aleatória — a causa era a entrada saturando; com ganho certo, medido com guitarra de
    # verdade (ferramentas/testar_acordes.py), certos deram 100% e errados 0%
    score_chords: bool = True
    # acorde sem palhetada detectada: vale pelo som na hora escrita (chord_eval[None]), com
    # `chord_sound_credit` no lugar do tempo (não se sabe quando foi a batida)
    chord_by_sound: bool = True
    chord_sound_credit: float = 1.0

    def reset(self) -> None:
        self.state.clear()
        self.extra_onsets.clear()
        self.chord_eval.clear()

    def chords(self) -> dict:
        """id(nota avaliada) → as notas do acorde (notas que começam juntas, ≥ 2 com corda
        diferente). A nota avaliada é a que tem `scored` (o Guitar Pro marca a mais aguda);
        a batida vale para o acorde inteiro."""
        cache = getattr(self, "_chord_cache", None)
        if cache is None or cache[0] != len(self.voice.notes):
            from .chords import chord_groups
            out = {}
            for g in chord_groups(self.voice.notes):
                top = next((n for n in g if n.scored), None) or max(g, key=lambda n: n.midi)
                if len({round(n.midi) for n in g}) >= 2:
                    out[id(top)] = g
            self._member = {id(m): top_id for top_id, g in out.items() for m in g}
            cache = (len(self.voice.notes), out)
            self._chord_cache = cache
        return cache[1]

    def _chord_feed(self, t: float, n: Note, spectra) -> None:
        """Guarda a presença do acorde em cada quadro logo depois da batida. Só a partir de
        ~0,1 s: antes disso o quadro de análise (4096 amostras) ainda tem o clique da
        palheta e o que soava antes, e "tudo" parece presente."""
        group = self.chords().get(id(n))
        if group is None or spectra is None:
            return
        st = self.state.get(id(n))
        refs = list(st.onsets) if st and st.onsets else []
        ev = self.chord_eval.setdefault(id(n), {})
        settle = SpectrumHistory.N / spectra.sr + 0.01
        for ref in refs:
            if not (ref + settle <= t <= ref + settle + self.judge):
                continue
            got = chord_presence(spectra, ref, [m.midi for m in group], self.lowest)
            if got is not None:
                ev.setdefault(ref, []).append(got)
        # pelo SOM, sem palhetada (chave None): o detector pode perder a batida, mas o acorde
        # novo aparece no espectro. Compara com o espectro de ~`window` antes da hora escrita
        # (uma batida um pouco adiantada também conta) e olha um pouco mais longe depois
        # (uma atrasada também). Acorde anterior deixado soando não é energia nova: não conta.
        if self.chord_by_sound and n.start + settle <= t <= n.start + settle + self.judge + self.window:
            got = chord_presence(spectra, n.start - self.window + 0.005,
                                 [m.midi for m in group], self.lowest)
            if got is not None:
                ev.setdefault(None, []).append(got)

    def _chord_result(self, note_id: int, onset) -> Optional[tuple[float, list[bool]]]:
        """(presença mediana, notas encontradas na maioria dos quadros) de uma batida."""
        frames = self.chord_eval.get(note_id, {}).get(onset)
        if not frames:
            return None
        pres = float(np.median([f[0] for f in frames]))
        k = len(frames[0][1])
        found = [sum(f[1][i] for f in frames) * 2 >= len(frames) for i in range(k)]
        return pres, found

    def chord_reading(self, note: Note) -> Optional[float]:
        """Leitura do acorde na batida escolhida: presença 0–1 das notas (None = sem leitura).
        Com `score_chords` falso, só para mostrar (não entra na nota)."""
        self.chords()
        top_id = getattr(self, "_member", {}).get(id(note))
        if top_id is None:
            return None
        group = self._chord_cache[1][top_id]
        top = next(m for m in group if id(m) == top_id)
        _acc, on = self._best(top)
        got = self._chord_result(top_id, on)
        return None if got is None else min(1.0, got[0] / CHORD_FULL)

    def chord_note_ok(self, note: Note) -> Optional[bool]:
        """Nota de um acorde: soou na batida escolhida? (None = não é acorde / sem avaliação)."""
        self.chords()
        top_id = getattr(self, "_member", {}).get(id(note))
        if top_id is None:
            return None
        group = self._chord_cache[1][top_id]
        top = next(m for m in group if id(m) == top_id)
        _acc, on = self._best(top)
        got = self._chord_result(top_id, on)
        if got is None:
            return None
        return got[1][[id(m) for m in group].index(id(note))]

    def _starts(self) -> list[float]:
        cache = getattr(self, "_starts_cache", None)
        if cache is None or cache[0] != len(self.voice.notes):
            cache = (len(self.voice.notes), [n.start for n in self.voice.notes])
            self._starts_cache = cache
        return cache[1]

    def _candidates(self, t: float) -> list[Note]:
        notes = self.voice.notes
        i = bisect_right(self._starts(), t + self.window) - 1
        out = []
        for j in range(i, max(-1, i - 12), -1):
            n = notes[j]
            if n.start - self.window <= t <= max(n.end, n.start + self.window):
                out.append(n)
        return out

    def feed_onset(self, t: float) -> Optional[Note]:
        """Registra uma palhetada no instante t (já com latência compensada). Fica como
        candidata da nota mais próxima; na hora de pontuar vale a melhor candidata — um
        ruído de mão perto da nota não "rouba" a palhetada de verdade."""
        cands = [n for n in self._candidates(t) if abs(t - n.start) <= self.window]
        if not cands:
            self.extra_onsets.append(t)
            return None
        n = min(cands, key=lambda n: (abs(t - n.start), not n.scored))
        for m in cands:                      # acorde: a palhetada vale para todas as notas
            if abs(m.start - n.start) < 1e-3:
                self.state.setdefault(id(m), _PluckState()).onsets.append(t)
        return n

    def _cents(self, t: float, played_midi: Optional[float], n: Note, spectra) -> Optional[float]:
        from .scoring import cents_off
        c = None if played_midi is None else cents_off(played_midi, n.midi, self.octave_free)
        if (c is None or abs(c) > self.tolerance_cents) and spectra is not None:
            # YIN sem altura ou com outra nota: várias cordas soando? Confere a energia nova.
            st = self.state.get(id(n))
            ons = [o for o in (st.onsets if st else []) if o <= t - self.attack + 1e-9]
            ref = max(ons) if ons else n.start
            if ref + self.attack <= t <= ref + self.attack + self.judge:
                fixed = verify_expected(spectra, ref, n.midi, lowest=self.lowest)
                if fixed is not None:
                    self.last_fixed = fixed
                    return cents_off(fixed, n.midi, self.octave_free)
        return c

    def feed(self, t: float, played_midi: Optional[float], spectra=None) -> Optional[float]:
        """Registra um quadro de altura; devolve o desvio em cents da nota ativa.
        Com `spectra` (SpectrumHistory), quando o YIN não confirma a nota esperada,
        confere se ela foi a que a palhetada trouxe (verify_expected) — arpejos com cordas
        soando juntas."""
        self.last_fixed = None
        cur = self.voice.note_at(t)
        c_cur = None
        chords = self.chords()
        for n in self._candidates(t):
            c = self._cents(t, played_midi, n, spectra)
            self.state.setdefault(id(n), _PluckState()).frames.append((t, c))
            if id(n) in chords:
                self._chord_feed(t, n, spectra)
            if n is cur:
                c_cur = c
        if cur is None:
            return None
        if all(n is not cur for n in self._candidates(t)):
            c_cur = self._cents(t, played_midi, cur, spectra)
        return c_cur

    def _prev_same(self, note: Note) -> bool:
        notes = self.voice.notes
        i = bisect_right(self._starts(), note.start) - 1
        while i >= 0 and notes[i] is not note:
            i -= 1
        if i <= 0:
            return False
        p = notes[i - 1]
        return round(p.midi) == round(note.midi) and p.end >= note.start - 0.15

    def _evaluate(self, note: Note, st: _PluckState, onset: Optional[float]) -> Optional[float]:
        ref = onset if onset is not None else note.start
        e0 = ref + self.attack
        e1 = min(max(note.end, e0 + 0.08), e0 + self.judge)
        fr = [c for (t, c) in st.frames if e0 <= t <= e1]
        if not fr:
            return None
        if id(note) in self.chords():
            # acorde: a "altura" é a presença das notas do acorde na energia nova
            got = self._chord_result(id(note), onset)
            if self.score_chords:
                pitch = min(1.0, got[0] / CHORD_FULL) if got is not None else 0.0
                if onset is None:     # sem palhetada detectada: vale pelo som (ou 0)
                    return pitch * self.chord_sound_credit if self.chord_by_sound else 0.0
            elif onset is None:
                return 0.0            # sem batida, o acorde não vale
            else:
                pitch = 1.0
        elif note.bend > 0:       # bend: vale da nota de partida até a nota de chegada
            hi = note.bend * 100 + self.tolerance_cents
            ok = sum(1 for c in fr if c is not None and -self.tolerance_cents <= c <= hi)
        else:
            ok = sum(1 for c in fr if c is not None and abs(c) <= self.tolerance_cents)
        if id(note) not in self.chords():
            pitch = min(1.0, ok / len(fr) / 0.7)
        if onset is not None:
            dt = abs(onset - note.start)
            fw = min(self.full_window, self.window)
            timing = 1.0 if dt <= fw else 1.0 - 0.5 * (dt - fw) / max(1e-6, self.window - fw)
        elif note.legato:       # a partitura pede ligado: sem palhetada é o certo
            timing = 1.0
        else:
            timing = 0.0 if self._prev_same(note) else self.legato_credit
        return pitch * max(0.0, timing)

    def _best(self, note: Note) -> tuple[Optional[float], Optional[float]]:
        """(nota, palhetada escolhida) — a candidata que dá a maior nota."""
        st = self.state.get(id(note))
        if st is None:
            return None, None
        best: tuple[Optional[float], Optional[float]] = (None, None)
        for on in st.onsets or [None]:
            a = self._evaluate(note, st, on)
            if a is not None and (best[0] is None or a > best[0]):
                best = (a, on)
        return best

    def timing_of(self, note: Note) -> Optional[float]:
        """Atraso (+) ou adiantamento (−) da palhetada, em segundos; None se não houve."""
        acc, on = self._best(note)
        if on is None:
            st = self.state.get(id(note))
            if st and st.onsets:      # nenhuma deu altura medível: a mais próxima
                on = min(st.onsets, key=lambda o: abs(o - note.start))
        return None if on is None else on - note.start

    def note_accuracy(self, note: Note) -> Optional[float]:
        return self._best(note)[0]

    def total(self, upto: Optional[float] = None) -> tuple[float, float]:
        """(pontos, máximo até agora) — 10.000 pontos na música inteira."""
        w = lambda n: (2.0 if n.golden else 1.0) if n.scored else 0.0
        all_w = sum(w(n) for n in self.voice.notes) or 1.0
        notes = [n for n in self.voice.notes if upto is None or n.start < upto]
        got = sum(w(n) * (self.note_accuracy(n) or 0.0) for n in notes)
        possible = sum(w(n) for n in notes)
        return 10000.0 * got / all_w, 10000.0 * possible / all_w

    def percent(self, upto: Optional[float] = None) -> float:
        got, possible = self.total(upto)
        return 100.0 * got / possible if possible else 0.0


# ------------------------------------------------------ cordas, casas, afinador
def fret_positions(midi: float, tuning=STANDARD_TUNING, frets: int = 24) -> list[tuple[int, int]]:
    """Todas as posições (corda 6..1, casa) onde a nota existe."""
    m = int(round(midi))
    out = []
    for k, open_m in enumerate(tuning):
        f = m - open_m
        if 0 <= f <= frets:
            out.append((len(tuning) - k, f))
    return out


def suggest_position(midi: float, tuning=STANDARD_TUNING) -> Optional[tuple[int, int]]:
    """Posição sugerida (corda, casa): a de casa mais baixa — a "primeira posição",
    onde o iniciante começa. A etapa da tablatura trará a digitação de verdade."""
    pos = fret_positions(midi, tuning)
    return min(pos, key=lambda p: (p[1], p[0])) if pos else None


def _open_name(tuning, corda: int) -> str:
    """Nome da corda solta (corda 1 = a mais aguda; `tuning` da mais grave à mais aguda)."""
    return NOTE_NAMES_PT[int(tuning[len(tuning) - corda]) % 12]


def position_label(midi: float, tuning=STANDARD_TUNING) -> str:
    p = suggest_position(midi, tuning)
    if p is None:
        return tt("fora do braço")
    corda, casa = p
    nome = _open_name(tuning, corda)
    return (tt("corda {0} ({1}) solta", corda, nome) if casa == 0 else
            tt("corda {0} ({1}), casa {2}", corda, nome, casa))


def assign_frets(notes: list[Note], tuning=STANDARD_TUNING, max_fret: int = 24,
                 hand_span: int = 4) -> None:
    """Escolhe corda e casa de cada nota (preenche Note.string/Note.fret) minimizando o
    trabalho da mão esquerda, por programação dinâmica:
      * a mão fica numa "caixa" de `hand_span` casas (guitarra: 4, um dedo por casa; baixo:
        3); notas dentro dela são de graça, sair dela custa um deslocamento (mais barato
        depois de uma pausa);
      * corda solta não move a mão;
      * leve preferência por casas baixas e por não pular de corda à toa.
    Notas que já têm corda e casa (vindas da partitura) são respeitadas."""
    if not notes:
        return
    cands = []
    for n in notes:
        if n.string is not None and n.fret is not None:
            cands.append([(n.string, n.fret)])
        else:
            cands.append(fret_positions(n.midi, tuning, max_fret) or [None])
    # estado: (índice da posição, casa onde a mão está — 0 = ainda não posicionada)
    INF = float("inf")
    prev = {}
    for ci, p in enumerate(cands[0]):
        hand = 0 if p is None or p[1] == 0 else max(1, p[1] - (hand_span - 2))
        prev[(ci, hand)] = (0.0 if p is None else
                            0.12 * p[1] + 0.15 * max(0, p[1] - 12) + 0.02 * p[1] * (p[0] - 1), None)
    layers = [prev]
    for k in range(1, len(notes)):
        gap = notes[k].start - notes[k - 1].end
        cur: dict = {}
        for (pci, hand), (cost, _) in prev.items():
            p = cands[k - 1][pci]
            for ci, q in enumerate(cands[k]):
                c, new_hand = cost, hand
                if q is not None:
                    s_q, f_q = q
                    # casas baixas; acima da 12ª e nas cordas graves, cada vez mais caro
                    c += 0.12 * f_q + 0.15 * max(0, f_q - 12) + 0.02 * f_q * (s_q - 1)
                    if p is not None:
                        c += 0.15 * abs(s_q - p[0])
                    if f_q > 0:
                        if hand == 0:
                            new_hand = max(1, f_q - (hand_span - 2))
                        elif not hand <= f_q <= hand + hand_span - 1:
                            new_hand = f_q if f_q < hand else f_q - (hand_span - 1)
                            c += (1.0 + 0.3 * abs(new_hand - hand)) * (0.5 if gap > 0.8 else 1.0)
                key = (ci, new_hand)
                if c < cur.get(key, (INF, None))[0]:
                    cur[key] = (c, (pci, hand))
        layers.append(cur)
        prev = cur
    key = min(prev, key=lambda k_: prev[k_][0])
    for k in range(len(notes) - 1, -1, -1):
        p = cands[k][key[0]]
        if p is not None:
            notes[k].string, notes[k].fret = p
        key = layers[k][key][1]


def note_position_label(note: Note, tuning=STANDARD_TUNING) -> str:
    """'corda 5 (Lá), casa 3' usando a corda/casa da nota (ou a sugestão)."""
    if note.string is None or note.fret is None:
        return position_label(note.midi, tuning)
    nome = _open_name(tuning, note.string)
    if note.fret == 0:
        return tt("corda {0} ({1}) solta", note.string, nome)
    return tt("corda {0} ({1}), casa {2}", note.string, nome, note.fret)


def nearest_string(midi: float, tuning=STANDARD_TUNING) -> tuple[int, float]:
    """Afinador: (corda mais próxima — 6..1 na guitarra, 4..1 no baixo —, desvio em cents
    em relação a ela)."""
    k = int(np.argmin([abs(midi - s) for s in tuning]))
    return len(tuning) - k, (midi - tuning[k]) * 100.0


# ------------------------------------------------------ guitarrista sintético
def synth_pluck(midi: float, dur: float, sr: int = 44100, amp: float = 0.3,
                pluck_pos: float = 0.18, fund_gain: float = 1.0, decay: float = 1.0,
                seed: int = 0, click: float = 0.15, bright: float = 1.0,
                attack_drop_db: float = 0.0) -> np.ndarray:
    """Corda pinçada por síntese aditiva: harmônicos com o "pente" da posição da
    palheta, leve inarmonicidade, agudos que morrem antes e um clique de ataque.
    `fund_gain` < 1 imita a fundamental fraca das cordas graves num captador;
    `click` é o volume do clique (palheta ~0,15; dedo ~0,05); `bright` < 1 faz os agudos
    morrerem mais rápido (baixo); `attack_drop_db`: decaimento em dois estágios — o começo
    da nota cai tantos dB nos primeiros ~100 ms antes da sustentação lenta (física da corda
    pinçada; no baixo é o que marca o ataque, já que o dedo quase não faz clique)."""
    rng = np.random.default_rng(seed)
    n = max(1, int(dur * sr))
    t = np.arange(n) / sr
    f0 = midi_to_hz(midi)
    out = np.zeros(n)
    base_decay = decay * (110.0 / f0) ** 0.35          # graves soam mais tempo
    for k in range(1, 40):
        fk = k * f0 * math.sqrt(1 + 5e-5 * k * k)
        if fk > 0.45 * sr:
            break
        a = abs(math.sin(math.pi * k * pluck_pos)) / k * (fund_gain if k == 1 else 1.0)
        tau = base_decay / (1 + 0.25 * (k - 1) / bright)
        out += a * np.exp(-t / tau) * np.sin(2 * np.pi * fk * t + rng.uniform(0, 2 * np.pi))
    click_gain = click
    noise = rng.standard_normal(n) * np.exp(-t / 0.0015)
    out += click_gain * np.diff(noise, prepend=0.0)
    if attack_drop_db:
        g = 1 - 10 ** (-attack_drop_db / 20)
        out *= 1 - g * (1 - np.exp(-t / 0.05))         # pico inicial, cai em ~100 ms
    out *= np.clip(t / 0.001, 0, 1)                    # ataque de 1 ms
    rel = min(n, int(0.012 * sr))                      # abafa no fim (12 ms)
    out[n - rel:] *= np.linspace(1, 0, rel)
    peak = float(np.max(np.abs(out))) or 1.0
    return (amp * out / peak).astype(np.float32)


def simulate_guitarist(voice: Voice, sr: int = 44100, timing: float = 0.0, jitter: float = 0.0,
                       detune_cents: float = 0.0, octave: int = 0, wrong_every: int = 0,
                       skip_every: int = 0, no_repick: bool = False, fund_gain: float = 0.6,
                       noise: float = 0.002, ring: float = 0.25, seed: int = 1,
                       profile: Optional[InstrumentProfile] = None) -> np.ndarray:
    """Toca uma voz como um guitarrista: cada nota é palhetada (com atraso `timing`,
    imprecisão `jitter`) e soa até a próxima palhetada. `wrong_every`: erra uma nota a
    cada N (um tom acima); `skip_every`: pula uma a cada N; `no_repick`: notas
    repetidas NÃO são palhetadas de novo (a anterior fica soando). Com `profile` (ex.:
    BASS), o timbre do instrumento sintético é o do perfil."""
    synth_kw = dict(profile.synth) if profile is not None else {}
    rng = np.random.default_rng(seed)
    plucks = []   # [início, midi, fim]
    for k, n in enumerate(voice.notes):
        if skip_every and k % skip_every == skip_every - 1:
            continue
        m = n.midi + 12 * octave + detune_cents / 100
        if wrong_every and k % wrong_every == wrong_every - 1:
            m += 2
        start = n.start + timing + (jitter * rng.standard_normal() if jitter else 0.0)
        if no_repick and plucks and abs(plucks[-1][1] - m) < 0.01 and plucks[-1][2] >= n.start - 0.15:
            plucks[-1][2] = n.end + ring
            continue
        plucks.append([max(0.0, start), m, n.end + ring])
    dur = max((p[2] for p in plucks), default=1.0) + 1.0
    out = np.zeros(int(dur * sr), np.float32)
    for k, (st, m, en) in enumerate(plucks):
        if k + 1 < len(plucks):
            en = min(en, plucks[k + 1][0])            # a próxima palhetada abafa a anterior
        x = synth_pluck(m, max(0.03, en - st), sr, fund_gain=fund_gain, seed=seed + k, **synth_kw)
        i0 = int(st * sr)
        out[i0:i0 + len(x)] += x[: len(out) - i0]
    if noise:
        out += (noise * rng.standard_normal(len(out))).astype(np.float32)
    return out


# ------------------------------------------------------------------- demo
def guitar_demo_song(bpm: float = 80.0, lead_in: float = 3.0) -> Song:
    """Exercício de demonstração: as 6 cordas soltas, a escala de Dó maior na 1ª
    posição e a melodia da Ode à Alegria (domínio público). A "letra" mostra o nome
    de cada nota."""
    from .demo import MELODY
    spb = 60.0 / bpm
    sections = [
        [(m, 1) for m in STANDARD_TUNING],
        [(m, 1) for m in (48, 50, 52, 53, 55, 57, 59, 60)],
        MELODY,
    ]
    notes, t = [], lead_in
    for si, seq in enumerate(sections):
        for k, (m, beats) in enumerate(seq):
            d = beats * spb
            notes.append(Note(t, t + d * 0.92, m, NOTE_NAMES_PT[m % 12],
                              golden=beats >= 2, phrase_end=(k == len(seq) - 1)))
            t += d
        t += 2 * spb                                    # 2 tempos de pausa
    v = Voice("Guitarra", notes, instrument="guitarra")
    song = Song(title="Primeiros passos na guitarra (demo)", artist="OpenJam", voices=[v])
    song.beats = regular_beats(lead_in, spb, 4, song.duration + 2.0)
    song.bpm = bpm
    return song


def bass_demo_song(bpm: float = 80.0, lead_in: float = 3.0) -> Song:
    """Demonstração do baixo: as 4 cordas soltas, a escala de Dó maior (do Dó2, 3ª casa
    da corda Lá) e uma linha de tônica e quinta (Dó, Fá, Sol, Dó)."""
    spb = 60.0 / bpm
    line = []
    for root, fifth in ((36, 43), (29, 36), (31, 38), (36, 43)):    # Dó Fá Sol Dó
        line += [(root, 1), (fifth, 1), (root, 1), (fifth, 1)]
    line[-1] = (48, 1)                                               # termina na oitava
    sections = [
        [(m, 1) for m in BASS.tuning],
        [(m, 1) for m in (36, 38, 40, 41, 43, 45, 47, 48)],
        line,
    ]
    notes, t = [], lead_in
    for seq in sections:
        for k, (m, beats) in enumerate(seq):
            d = beats * spb
            notes.append(Note(t, t + d * 0.92, m, NOTE_NAMES_PT[m % 12],
                              golden=(k == len(seq) - 1), phrase_end=(k == len(seq) - 1)))
            t += d
        t += 2 * spb
    v = Voice("Baixo", notes, instrument="baixo")
    song = Song(title="Primeiros passos no baixo (demo)", artist="OpenJam", voices=[v])
    song.beats = regular_beats(lead_in, spb, 4, song.duration + 2.0)
    song.bpm = bpm
    return song


def main(argv=None) -> int:
    """python -m openjam.guitar gravacao.wav — lista as notas que o OpenJam ouve."""
    import argparse
    from .importers.audio import read_audio
    ap = argparse.ArgumentParser(prog="python -m openjam.guitar",
                                 description="Analisa uma gravação de guitarra ou baixo (notas soltas)")
    ap.add_argument("wav")
    ap.add_argument("--instrumento", choices=list(PROFILES), default="guitarra")
    a = ap.parse_args(argv)
    sig, sr = read_audio(a.wav)
    prof = PROFILES[a.instrumento]
    print(report(analyze_guitar(sig, sr, profile=prof), prof))
    return 0


def report(notes: list[PlayedNote], profile: Optional[InstrumentProfile] = None) -> str:
    tuning = (profile or GUITAR).tuning
    lines = [f"{len(notes)} ataques detectados", "  tempo     nota    cents  confiança  posição sugerida"]
    for p in notes:
        if p.midi is None:
            lines.append(f"  {p.onset:7.3f}s  ?        —       {p.confidence:4.0%}")
            continue
        lines.append(f"  {p.onset:7.3f}s  {p.name:<6} {p.cents:+5.0f}     {p.confidence:4.0%}     "
                     f"{position_label(p.midi, tuning)}")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
