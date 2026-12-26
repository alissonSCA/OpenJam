"""Acordes: nome a partir das notas, formas abertas da guitarra e o diagrama na tela.

O acorde, na tablatura, é o que o Guitar Pro já entrega: várias notas no mesmo instante,
cada uma na sua corda. Daqui sai:

* o **nome** (`chord_name`): as classes de altura comparadas com moldes (maior, menor, 7,
  m7, 7M, sus, dim, aum, 5, add9…), preferindo a nota mais grave como fundamental; baixo
  diferente da fundamental vira inversão (`C/E`);
* o **diagrama** (`draw_diagram`): o desenho da mão no braço, tirado das próprias cordas e
  casas da tablatura (nenhuma tabela de formas é necessária para mostrar);
* as **formas abertas** (`OPEN_SHAPES`), usadas pelos exercícios de acordes.
"""
from __future__ import annotations

from typing import Iterable, Optional

NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]

# (sufixo, intervalos obrigatórios, opcionais) — ordem = preferência em empate
TEMPLATES = [
    ("", (0, 4, 7), ()), ("m", (0, 3, 7), ()),
    ("7", (0, 4, 10), (7,)), ("m7", (0, 3, 10), (7,)), ("maj7", (0, 4, 11), (7,)),
    ("6", (0, 4, 9), (7,)), ("m6", (0, 3, 9), (7,)),
    ("sus4", (0, 5, 7), ()), ("sus2", (0, 2, 7), ()),
    ("add9", (0, 2, 4, 7), ()), ("madd9", (0, 2, 3, 7), ()),
    ("7sus4", (0, 5, 10), (7,)), ("9", (0, 2, 4, 10), (7,)),
    ("dim", (0, 3, 6), ()), ("m7b5", (0, 3, 6, 10), ()), ("dim7", (0, 3, 6, 9), ()),
    ("aug", (0, 4, 8), ()), ("5", (0, 7), ()),
]


def chord_name(midis: Iterable[float]) -> str:
    """Notas soando juntas → cifra ("Am", "G7", "C/E", "E5"). "" se não parecer acorde."""
    ms = sorted(int(round(m)) for m in midis)
    if len(ms) < 2:
        return ""
    pcs = {m % 12 for m in ms}
    bass = ms[0] % 12
    if len(pcs) == 1:                 # só oitavas: não é acorde
        return ""
    best = None
    for root in sorted(pcs, key=lambda p: (p != bass, p)):
        rel = {(p - root) % 12 for p in pcs}
        for k, (suf, req, opt) in enumerate(TEMPLATES):
            need = set(req)
            if not need <= rel:
                continue
            extra = rel - need - set(opt)
            score = (len(extra), root != bass, k)
            if best is None or score < best[0]:
                best = (score, root, suf)
    if best is None:
        return ""
    (n_extra, _inv, _k), root, suf = best
    if n_extra > 1:
        return ""
    name = NAMES[root] + suf
    if bass != root:
        name += "/" + NAMES[bass]
    return name


def label(name: str) -> str:
    """Cifra para mostrar: ♭/♯ bonitos, maj7 → 7M (escrita brasileira)."""
    if not name:
        return name
    out = name.replace("maj7", "7M").replace("m7b5", "m7(♭5)").replace("dim7", "°7") \
              .replace("dim", "°").replace("aug", "+")
    return out[0] + out[1:].replace("b", "♭").replace("#", "♯")


# formas abertas: corda (1 = Mi agudo … 6 = Mi grave) → casa; corda ausente = não tocar
OPEN_SHAPES = {
    "C": {5: 3, 4: 2, 3: 0, 2: 1, 1: 0},
    "D": {4: 0, 3: 2, 2: 3, 1: 2},
    "Dm": {4: 0, 3: 2, 2: 3, 1: 1},
    "E": {6: 0, 5: 2, 4: 2, 3: 1, 2: 0, 1: 0},
    "Em": {6: 0, 5: 2, 4: 2, 3: 0, 2: 0, 1: 0},
    "G": {6: 3, 5: 2, 4: 0, 3: 0, 2: 0, 1: 3},
    "A": {5: 0, 4: 2, 3: 2, 2: 2, 1: 0},
    "Am": {5: 0, 4: 2, 3: 2, 2: 1, 1: 0},
    "E7": {6: 0, 5: 2, 4: 0, 3: 1, 2: 0, 1: 0},
    "A7": {5: 0, 4: 2, 3: 0, 2: 2, 1: 0},
    "D7": {4: 0, 3: 2, 2: 1, 1: 2},
    "G7": {6: 3, 5: 2, 4: 0, 3: 0, 2: 0, 1: 1},
    "C7": {5: 3, 4: 2, 3: 3, 2: 1, 1: 0},
}
OPEN_TUNING = (64, 59, 55, 50, 45, 40)       # corda 1 … 6

# formas móveis (pestana): casas da 6ª à 1ª corda com a fundamental na 6ª ("E") ou na 5ª ("A")
_MOVABLE = {
    "E": {"": (0, 2, 2, 1, 0, 0), "m": (0, 2, 2, 0, 0, 0), "7": (0, 2, 0, 1, 0, 0),
          "m7": (0, 2, 0, 0, 0, 0), "maj7": (0, 2, 1, 1, 0, 0), "sus4": (0, 2, 2, 2, 0, 0),
          "5": (0, 2, 2, None, None, None)},
    "A": {"": (None, 0, 2, 2, 2, 0), "m": (None, 0, 2, 2, 1, 0), "7": (None, 0, 2, 0, 2, 0),
          "m7": (None, 0, 2, 0, 1, 0), "maj7": (None, 0, 2, 1, 2, 0),
          "sus4": (None, 0, 2, 2, 3, 0), "5": (None, 0, 2, 2, None, None),
          "dim": (None, 0, 1, 2, 1, None)},
}
# abertas que não saem das móveis e que todo método ensina assim
_MORE_OPEN = {
    "Cmaj7": {5: 3, 4: 2, 3: 0, 2: 0, 1: 0}, "Dmaj7": {4: 0, 3: 2, 2: 2, 1: 2},
    "Dm7": {4: 0, 3: 2, 2: 1, 1: 1}, "Dsus4": {4: 0, 3: 2, 2: 3, 1: 3},
    "D5": {4: 0, 3: 2, 2: 3}, "B7": {5: 2, 4: 1, 3: 2, 2: 0, 1: 2},
    "Fmaj7": {4: 3, 3: 2, 2: 1, 1: 0}, "Gmaj7": {6: 3, 5: 2, 4: 0, 3: 0, 2: 0, 1: 2},
}


def shape_for(name: str) -> dict[int, int]:
    """Uma forma usual para qualquer cifra que o OpenJam conhece (backing.QUALITIES): a aberta,
    se houver; senão a pestana mais perto da pestana do braço."""
    from .backing import parse_chord
    pc, q = parse_chord(name)
    for shapes in (OPEN_SHAPES, _MORE_OPEN):
        for n, sh in shapes.items():
            if parse_chord(n) == (pc, q):
                return dict(sh)
    options = [((pc - root) % 12, _MOVABLE[kind][q]) for kind, root in (("E", 4), ("A", 9))
               if q in _MOVABLE[kind]]
    fret, frets = min(options, key=lambda o: o[0])
    return {6 - i: f + fret for i, f in enumerate(frets) if f is not None}


def is_open(name: str) -> bool:
    """A forma mostrada usa corda solta (sem pestana)?"""
    return 0 in shape_for(name).values()


def shape_notes(shape: dict[int, int], tuning=OPEN_TUNING) -> list[tuple[int, int, int]]:
    """Forma → [(midi, corda, casa)] da corda mais grave para a mais aguda."""
    return [(tuning[c - 1] + f, c, f) for c, f in sorted(shape.items(), reverse=True)]


def barre(frets: dict[int, int]) -> Optional[tuple[int, int, int]]:
    """Pestana da forma: (casa, corda mais grave, corda mais aguda) ou None. É pestana quando
    não há corda solta e a casa mais baixa aparece em duas ou mais cordas."""
    played = {c: f for c, f in frets.items() if f is not None}
    if not played or 0 in played.values():
        return None
    lo = min(played.values())
    at = [c for c, f in played.items() if f == lo]
    return (lo, max(at), min(at)) if len(at) >= 2 else None


def fingers(frets: dict[int, int]) -> dict[int, int]:
    """Dedos sugeridos (1 indicador … 4 mínimo) pela ordem das casas: casa mais baixa,
    dedo mais baixo; na mesma casa, a corda mais grave primeiro. Simples, mas acerta as
    formas abertas comuns. Na pestana, o indicador fica com toda a casa mais baixa."""
    pressed = sorted(((f, -c) for c, f in frets.items() if f and f > 0))
    out = {}
    lo = pressed[0][0] if pressed else 1
    used = 0
    if barre(frets):
        out = {-mc: 1 for f, mc in pressed if f == lo}
        pressed = [p for p in pressed if p[0] > lo]
        used = 1
    for f, mc in pressed:
        d = max(used + 1, 1 + (f - lo))
        d = min(4, d)
        out[-mc] = d
        used = d
    return out


def draw_diagram(s, rect, frets: dict[int, int], n_strings: int = 6, font=None,
                 col=(235, 238, 245), dot=(240, 192, 32), muted_col=(130, 136, 160),
                 numbers: bool = True) -> None:
    """Diagrama do acorde (braço na vertical, 6ª corda à esquerda, como nas revistas de
    cifra): bolinhas com o dedo, "x" corda que não soa, "o" corda solta e a casa inicial
    ao lado quando a forma não está no começo do braço."""
    import pygame
    pressed = [f for f in frets.values() if f and f > 0]
    lo = min(pressed) if pressed else 1
    hi = max(pressed) if pressed else 1
    first = 1 if hi <= 4 else lo
    nfr = max(4, hi - first + 1)
    top = rect.top + 18
    gap_x = rect.width / (n_strings - 1 + 0.001)
    gap_y = (rect.height - 22) / nfr
    xs = {c: rect.left + (n_strings - c) * gap_x for c in range(1, n_strings + 1)}
    # pestana (nut) ou casa inicial
    if first == 1:
        pygame.draw.line(s, col, (rect.left, top), (rect.right, top), 4)
    elif font is not None:
        lab = font.render(f"{first}ª", True, muted_col)
        s.blit(lab, (rect.left - lab.get_width() - 6, top + gap_y / 2 - lab.get_height() / 2))
    for k in range(nfr + 1):
        y = top + k * gap_y
        pygame.draw.line(s, muted_col, (rect.left, y), (rect.right, y), 1)
    for c, x in xs.items():
        pygame.draw.line(s, muted_col, (x, top), (x, top + nfr * gap_y), 1 + (c > 3))
    fing = fingers(frets)
    r = max(5, int(min(gap_x, gap_y) * 0.36))
    bar = barre(frets)
    if bar:
        y = top + (bar[0] - first + 0.5) * gap_y
        pygame.draw.line(s, dot, (xs[bar[1]], y), (xs[bar[2]], y), max(4, r))
    for c in range(1, n_strings + 1):
        x = xs[c]
        f = frets.get(c)
        if f is None:
            if font is not None:
                m = font.render("x", True, muted_col)
                s.blit(m, (x - m.get_width() / 2, rect.top))
            continue
        if f == 0:
            pygame.draw.circle(s, col, (int(x), int(rect.top + 8)), max(3, r // 2 + 1), 2)
            continue
        y = top + (f - first + 0.5) * gap_y
        pygame.draw.circle(s, dot, (int(x), int(y)), r)
        if numbers and font is not None and c in fing:
            d = font.render(str(fing[c]), True, (18, 20, 28))
            s.blit(d, (x - d.get_width() / 2, y - d.get_height() / 2))


def chord_groups(notes: list, eps: float = 1e-3) -> list[list]:
    """Notas que começam juntas (≥ 2) → grupos (cada grupo é um acorde)."""
    out, cur = [], []
    for n in sorted(notes, key=lambda n: n.start):
        if cur and abs(n.start - cur[0].start) < eps:
            cur.append(n)
        else:
            if len(cur) >= 2:
                out.append(cur)
            cur = [n]
    if len(cur) >= 2:
        out.append(cur)
    return out


def group_frets(group) -> Optional[dict[int, int]]:
    """{corda: casa} de um acorde da tablatura (None se faltar corda/casa)."""
    out = {}
    for n in group:
        if n.string is None or n.fret is None:
            return None
        out[n.string] = n.fret
    return out
