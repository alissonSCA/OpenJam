"""Treino de acordes: acertar N acordes em até S segundos, um atrás do outro.

O acorde seguinte só aparece quando o atual soa certo. Aqui ficam as regras e o "ouvido", sem
tela (a tela é drill_screen.py):

* `Drill`     o que o professor escolhe: acordes, quantidade, tempo, ordem e desenho na tela;
* `ChordEar`  guitarra: reconhece o acorde esperado depois de cada batida;
* `KeyEar`    teclado: o acorde é o conjunto de teclas apertadas (MIDI);
* `Run`       uma tentativa: conta acertos e tempo.

Diferente da música com tablatura (guitar.chord_presence), aqui não há hora marcada nem forma
obrigatória: vale qualquer posição do acorde no braço. O som é comparado, por classe de altura,
com o acorde pedido E com os outros. Contra os maiores e menores, e contra os outros acordes do
próprio treino, o pedido tem de ganhar (`STRICT`). Contra o resto (o C que soa um pouco como C7M)
basta chegar perto (`LOOSE`), porque ali a dúvida não muda o que o aluno está treinando.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .backing import QUALITIES, parse_chord
from .guitar import ONSET_BUFFER, SpectrumHistory, profile_for
from .i18n import tt

COUNT, SECONDS = 20, 30                 # o padrão: 20 acordes em 30 segundos
COUNT_RANGE, SECONDS_RANGE = (1, 200), (5, 600)
INSTRUMENTS = ("guitarra", "teclado")
ORDERS = ("aleatoria", "fixa")
STRICT, LOOSE = 0.97, 0.91


class DrillError(ValueError):
    """Treino mal descrito — a mensagem é para o professor ler."""


def clean_name(name: str) -> str:
    """Aceita também a escrita brasileira: C7M, B°, F♯m, B♭."""
    return (str(name).strip().replace("7M", "maj7").replace("°", "dim").replace("♯", "#")
            .replace("♭", "b"))


@dataclass
class Drill:
    chords: list[str]
    count: int = COUNT
    seconds: float = SECONDS
    order: str = "aleatoria"            # "aleatoria" ou "fixa" (a ordem da lista, em roda)
    diagram: bool = True                # mostrar o desenho do acorde
    instrument: str = "guitarra"

    @classmethod
    def from_spec(cls, sp: dict, default_instrument: str = "guitarra") -> "Drill":
        """Lê e confere um item `tipo = "acordes"` do atividade.toml."""
        names = sp.get("acordes") or []
        if isinstance(names, str):
            names = names.split()
        out, seen = [], set()
        for n in names:
            n = clean_name(n)
            try:
                k = parse_chord(n)
            except ValueError:
                raise DrillError(tt("acorde “{0}” desconhecido (use cifra: Am, G7, F#m…)", n))
            if k not in seen:
                seen.add(k)
                out.append(n)
        if len(out) < 2:
            raise DrillError(tt("escolha pelo menos 2 acordes diferentes"))

        def number(key, default, lo, hi):
            v = sp.get(key, default)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                raise DrillError(tt("{0} deve ser um número de {1} a {2}", key, lo, hi))
            return int(round(v))
        count = number("quantidade", COUNT, *COUNT_RANGE)
        secs = number("segundos", SECONDS, *SECONDS_RANGE)
        order = str(sp.get("ordem", "aleatoria")).replace("ó", "o")
        if order not in ORDERS:
            raise DrillError(tt("ordem deve ser aleatoria ou fixa"))
        inst = sp.get("instrumento") or (default_instrument if default_instrument in INSTRUMENTS
                                         else "guitarra")
        if inst not in INSTRUMENTS:
            raise DrillError(tt("o treino de acordes é para guitarra ou teclado"))
        return cls(out, count, secs, order, bool(sp.get("desenho", True)), inst)

    def to_spec(self) -> dict:
        return {"tipo": "acordes", "instrumento": self.instrument, "acordes": list(self.chords),
                "quantidade": int(self.count), "segundos": int(self.seconds),
                "ordem": self.order, "desenho": self.diagram}

    @property
    def goal_text(self) -> str:
        return tt("{0} acordes em {1} s", self.count, int(self.seconds))

    def sequence(self, rng: Optional[random.Random] = None):
        """Gera os acordes sem fim. Aleatória: todos saem uma vez antes de repetir, e nunca o
        mesmo duas vezes seguidas."""
        rng = rng or random.Random()
        last = None
        while True:
            bag = list(self.chords)
            if self.order == "aleatoria":
                rng.shuffle(bag)
                if bag[0] == last:
                    bag.append(bag.pop(0))
            for c in bag:
                yield c
            last = bag[-1]


# ------------------------------------------------------------------ guitarra
_NFFT = SpectrumHistory.NFFT


def _template(pcs) -> np.ndarray:
    """Molde de um acorde por classe de altura. Cada nota traz um pouco da quinta (3º
    harmônico) e da terça maior (5º): sem isso um Em pareceria mais um G."""
    v = np.zeros(12)
    for p in pcs:
        v[p % 12] += 1.0
        v[(p + 7) % 12] += 0.35
        v[(p + 4) % 12] += 0.15
    return v / np.linalg.norm(v)


_LIB = {(r, q): _template([r + i for i in iv]) for r in range(12) for q, iv in QUALITIES.items()}


class ChordEar:
    """Recebe o áudio quadro a quadro e diz quando o acorde esperado soou."""

    SETTLE = SpectrumHistory.N / 44100 + 0.012   # o quadro de análise já não tem o "antes"
    WINDOW = 0.55                                # até quando uma batida pode ser reconhecida
    HOLD = 3                                     # quadros seguidos certos

    def __init__(self, chords: list[str], sr: int = 44100):
        self.sr = sr
        self.tracker = profile_for("guitarra").onset_tracker(sr)
        self.hist = SpectrumHistory(sr)
        self.names = {parse_chord(c) for c in chords}
        f = np.arange(_NFFT // 2 + 1) * sr / _NFFT
        self._lo, self._hi = np.searchsorted(f, [75.0, 1400.0])
        midi = 69 + 12 * np.log2(np.maximum(f, 1.0) / 440.0)
        self._pc = np.round(midi).astype(int) % 12
        self.want: Optional[tuple[int, str]] = None
        self.expect(None, -math.inf)

    def expect(self, name: Optional[str], since: float) -> None:
        """Passa a esperar `name`; só valem as batidas depois de `since`."""
        self.want = parse_chord(name) if name else None
        self.since = since
        self.onset: Optional[float] = None
        self.streak = 0
        self.missed = 0

    @property
    def frame(self) -> int:
        return max(SpectrumHistory.N, ONSET_BUFFER)

    def _chroma(self, sp: np.ndarray) -> np.ndarray:
        s = sp[self._lo:self._hi]
        top = float(s.max())
        if top <= 1e-9:
            return np.zeros(12)
        pk = (s[1:-1] > s[:-2]) & (s[1:-1] >= s[2:]) & (s[1:-1] > 0.02 * top)
        i = np.nonzero(pk)[0] + 1 + self._lo
        return np.bincount(self._pc[i], np.sqrt(sp[i]), 12)

    def matches(self, sp: np.ndarray, want: tuple[int, str]) -> bool:
        c = self._chroma(sp)
        if not c.any():
            return False
        me = float(c @ _LIB[want])
        for k, v in _LIB.items():
            if k == want or (k[1] == "5" and k[0] != want[0] and k not in self.names):
                continue
            # o "5" da mesma fundamental é o acorde sem a terça: é ela que diz se é C ou Cm
            near = k[1] not in ("", "m", "5") and k not in self.names
            if me < (LOOSE if near else STRICT) * float(c @ v):
                return False
        return me >= 0.8 * float(np.linalg.norm(c))

    def feed(self, buf: np.ndarray, t: float) -> Optional[float]:
        """`buf` termina no instante `t`. Devolve o instante da batida que acertou, ou None."""
        self.hist.push(t, buf)
        for on in self.tracker.update(buf, t):
            if self.want is not None and on > self.since:
                if self.onset is not None and not self.streak:
                    self.missed += 1
                self.onset, self.streak = on, 0
        if self.want is None or self.onset is None:
            return None
        dt = t - self.onset
        if dt > self.WINDOW:
            self.onset = None
            self.missed += 1
            return None
        if dt < self.SETTLE:
            return None
        now, before = self.hist.latest(), self.hist.before(self.onset - 0.005)
        # o som de agora, ou só a energia nova (uma corda solta do acorde anterior ainda soando)
        ok = now is not None and (self.matches(now, self.want) or before is not None and
                                  self.matches(np.maximum(0.0, now - before), self.want))
        self.streak = self.streak + 1 if ok else 0
        return self.onset if self.streak >= self.HOLD else None


# ------------------------------------------------------------------- teclado
class KeyEar:
    """Teclado: vale quando as teclas apertadas são as notas do acorde (qualquer inversão ou
    oitava; nos acordes de 4 notas a quinta pode faltar) e alguma foi apertada agora."""

    def __init__(self):
        self.down: set[int] = set()
        self.want: Optional[tuple[int, str]] = None
        self.since = -math.inf
        self.missed = 0

    def expect(self, name: Optional[str], since: float) -> None:
        self.want = parse_chord(name) if name else None
        self.since, self.missed = since, 0

    def feed(self, events) -> Optional[float]:
        for e in events:
            if e.kind == "off":
                self.down.discard(e.note)
            elif e.kind == "on":
                self.down.add(e.note)
                if self.want is None or e.t <= self.since:
                    continue
                r, q = self.want
                full = {(r + i) % 12 for i in QUALITIES[q]}
                need = full - {(r + 7) % 12} if len(full) == 4 else full
                got = {n % 12 for n in self.down}
                if need <= got <= full:
                    return e.t
        return None


# ----------------------------------------------------------------- tentativa
@dataclass
class Run:
    """Uma tentativa. O tempo que o programa leva para reconhecer a batida não é do aluno: é
    devolvido (`credit`), senão 20 acordes custariam uns 3 s a mais."""
    drill: Drill
    start: float
    rng: Optional[random.Random] = None
    hits: list[tuple[str, float]] = field(default_factory=list)   # (acorde, segundos que levou)
    credit: float = 0.0
    ended: Optional[float] = None

    def __post_init__(self):
        self._seq = self.drill.sequence(self.rng)
        self.current = next(self._seq)
        self.next = next(self._seq)
        self.shown = self.start

    def left(self, now: float) -> float:
        end = self.ended if self.ended is not None else now
        return max(0.0, self.drill.seconds - (end - self.start - self.credit))

    def used(self, now: float) -> float:
        return self.drill.seconds - self.left(now)

    @property
    def done(self) -> bool:
        return self.ended is not None

    @property
    def won(self) -> bool:
        return len(self.hits) >= self.drill.count

    def hit(self, onset: float, now: float) -> None:
        if self.done:
            return
        onset = min(max(onset, self.shown), now)
        self.hits.append((self.current, onset - self.shown))
        self.credit += now - onset
        self.shown = now
        self.current, self.next = self.next, next(self._seq)
        if self.won:
            self.ended = now

    def check_time(self, now: float, pending: Optional[float] = None) -> None:
        """Acaba o tempo. `pending`: batida ainda em análise; se foi dada antes do fim, espera."""
        if self.done or self.left(now) > 0:
            return
        if pending is not None and self.left(pending) > 0:
            return
        self.ended = now

    @property
    def grade(self) -> float:
        """0–100: a fração da quantidade pedida."""
        return min(100.0, 100.0 * len(self.hits) / self.drill.count)

    def slowest(self) -> list[tuple[str, float]]:
        """[(acorde, média de segundos)], do mais demorado ao mais rápido."""
        by: dict[str, list[float]] = {}
        for c, s in self.hits:
            by.setdefault(c, []).append(s)
        return sorted(((c, float(np.mean(v))) for c, v in by.items()), key=lambda x: -x[1])
