"""Teclado (via MIDI): notas caindo sobre um teclado desenhado.

É a vista "notas caindo" do Yousician (e do Synthesia): cada nota é uma barra que desce
até a sua tecla; o comprimento é a duração; **cor por mão** — azul a esquerda, roxo a
direita, como no Yousician — e o nome da nota escrito na barra. Embaixo, o teclado: a
tecla acende quando deve ser tocada e, quando você toca, fica verde (certa), laranja
(certa, fora do tempo) ou cinza (não estava escrita).

A mão vem de `Note.hand` ("D"/"E") quando o arquivo diz; senão, do nome da trilha
("left", "esquerda", "LH"…) ou da altura (abaixo do Dó central = mão esquerda).
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from .model import Note, Song, Voice, regular_beats
from .i18n import NoteNames

RIGHT = (170, 110, 255)     # mão direita: roxo (Yousician)
LEFT = (80, 150, 255)       # mão esquerda: azul
WHITE_PCS = (0, 2, 4, 5, 7, 9, 11)
NAMES = NoteNames(["Dó", "Dó♯", "Ré", "Ré♯", "Mi", "Fá", "Fá♯", "Sol", "Sol♯", "Lá", "Lá♯", "Si"],
                  sharp="♯")


def is_white(m: int) -> bool:
    return m % 12 in WHITE_PCS


def hand_of(n: Note, voice: Optional[Voice] = None) -> str:
    if n.hand in ("D", "E"):
        return n.hand
    name = (voice.name if voice is not None else "").lower()
    if any(w in name for w in ("left", "esquerd", "lh", "m.e", "bass", "baixo")):
        return "E"
    if any(w in name for w in ("right", "direit", "rh", "m.d")):
        return "D"
    return "D" if n.midi >= 60 else "E"


def key_range(notes: list[Note], extra: tuple = ()) -> tuple[int, int]:
    """Teclas a desenhar: as notas da música com folga, no mínimo 2 oitavas e meia,
    começando num Dó (ou Fá) e terminando num Mi (ou Si) — como um teclado de verdade."""
    ms = [int(round(n.midi)) for n in notes] + list(extra)
    lo, hi = (min(ms), max(ms)) if ms else (60, 72)
    lo, hi = max(21, lo - 2), min(108, hi + 2)
    while hi - lo < 29:
        lo, hi = max(21, lo - 1), min(108, hi + 1)
        if lo == 21 and hi == 108:
            break
    while lo > 21 and lo % 12 not in (0, 5):
        lo -= 1
    while hi < 108 and hi % 12 not in (4, 11):
        hi += 1
    return lo, hi


class KeyLayout:
    """Geometria do teclado numa faixa horizontal."""

    def __init__(self, lo: int, hi: int, left: float, width: float):
        self.lo, self.hi = lo, hi
        whites = [m for m in range(lo, hi + 1) if is_white(m)]
        self.ww = width / max(1, len(whites))
        self.left = left
        self._wx = {m: left + i * self.ww for i, m in enumerate(whites)}

    def rect_x(self, m: int) -> tuple[float, float]:
        """(x, largura) da tecla."""
        if is_white(m):
            return self._wx[m], self.ww
        bw = self.ww * 0.62
        nxt = self._wx.get(m + 1)
        x = (nxt if nxt is not None else self._wx.get(m - 1, self.left) + self.ww) - bw / 2
        return x, bw

    def center(self, m: int) -> float:
        x, w = self.rect_x(m)
        return x + w / 2


# ------------------------------------------------------------------ som
_CACHE: dict = {}


def key_sound(m: int, sr: int = 44100, vel: int = 100) -> np.ndarray:
    """Som curto de piano elétrico para quem toca num controlador sem som próprio."""
    key = (m, sr)
    if key not in _CACHE:
        from .backing import keys_note
        _CACHE[key] = np.asarray(keys_note(float(m), 1.2, sr), np.float32)
    return _CACHE[key] * (0.35 + 0.65 * vel / 127.0)


def keyboard_demo_song(bpm: float = 80.0, lead_in: float = 3.0) -> Song:
    """Demo: Dó-Ré-Mi-Fá-Sol com a direita, a mesma coisa com a esquerda, acordes de Dó,
    Fá e Sol (esquerda) e o começo da "Ode à Alegria" (direita) por cima deles."""
    spb = 60.0 / bpm
    t = lead_in
    notes: list[Note] = []

    def add(m, beats, hand):
        nonlocal t
        n = Note(t, t + beats * spb * 0.95, float(m), NAMES[m % 12]); n.hand = hand
        notes.append(n)

    five = [60, 62, 64, 65, 67, 65, 64, 62]
    for m in five:
        add(m, 1, "D"); t += spb
    add(60, 4, "D"); t += 4 * spb
    for m in [48, 50, 52, 53, 55, 53, 52, 50]:
        add(m, 1, "E"); t += spb
    add(48, 4, "E"); t += 4 * spb
    # acordes (mão esquerda), 1 por compasso, e a melodia (direita)
    ode = [64, 64, 65, 67, 67, 65, 64, 62, 60, 60, 62, 64, 64, 62, 62]
    ode_beats = [1] * 12 + [1.5, 0.5, 2]
    chords = [(48, 52, 55), (48, 52, 55), (47, 50, 55), (48, 52, 55)]
    start = t
    for i, ch in enumerate(chords):
        for m in ch:
            n = Note(start + 4 * i * spb, start + (4 * i + 3.8) * spb, float(m)); n.hand = "E"
            notes.append(n)
    tt = start
    for m, b in zip(ode, ode_beats):
        n = Note(tt, tt + b * spb * 0.95, float(m), NAMES[m % 12]); n.hand = "D"
        notes.append(n); tt += b * spb
    end = start + 16 * spb
    notes.sort(key=lambda n: (n.start, n.midi))
    v = Voice("Teclado", notes, instrument="teclado")
    song = Song(title="Primeiros passos no teclado (demo)", artist="OpenJam", voices=[v])
    song.bpm = bpm
    song.beats = regular_beats(lead_in, spb, 4, end + 2 * spb, since=lead_in - 4 * spb)
    song.chords = [(start + 4 * i * spb, c) for i, c in enumerate(["C", "C", "G", "C"])]
    return song
