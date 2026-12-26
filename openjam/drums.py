"""Bateria (via MIDI): peças, pistas, ícones, síntese e a tela em pistas.

A tela segue a ideia do Melodics — "metade Guitar Hero, metade piano-roll" — na horizontal,
como a tablatura e o piano-roll do OpenJam: cada peça é uma PISTA (uma linha), com o ícone
da peça na ponta esquerda, e as batidas correm da direita até a linha do "agora". A ordem das
pistas é a da partitura de bateria (pratos em cima, bumbo embaixo): a tela já é uma
"partitura simplificada", e o caminho para ler partitura depois fica natural.

Notas: `Note.midi` é a nota General MIDI da peça (36 = bumbo, 38 = caixa, 42 = chimbal…),
não uma altura. `Note.hand` ("D", "E" ou "P" = pé) aparece dentro da batida, quando houver.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .model import Note, Song, Voice, regular_beats
from .i18n import TDict

# (id, nome, cor) — de cima para baixo, na ordem da partitura de bateria
LANES = [
    ("ataque", "Prato de ataque", (255, 150, 60)),
    ("chimbal", "Chimbal", (90, 210, 230)),
    ("conducao", "Condução", (240, 210, 70)),
    ("tom1", "Tom 1", (90, 210, 120)),
    ("tom2", "Tom 2", (80, 150, 255)),
    ("caixa", "Caixa", (255, 110, 170)),
    ("surdo", "Surdo", (190, 110, 255)),
    ("bumbo", "Bumbo", (235, 80, 90)),
]
LANE_IDS = [l[0] for l in LANES]
LANE_NAME = TDict({l[0]: l[1] for l in LANES})
LANE_SHORT = TDict({**dict.copy(LANE_NAME), "ataque": "Ataque"})       # onde há pouco espaço
LANE_COLOR = {l[0]: l[2] for l in LANES}

# General MIDI (canal 10) → pista. Notas sem pista (efeitos, percussão latina) são ignoradas.
GM = {35: "bumbo", 36: "bumbo",
      37: "caixa", 38: "caixa", 39: "caixa", 40: "caixa",
      41: "surdo", 43: "surdo",
      45: "tom2", 47: "tom2", 48: "tom1", 50: "tom1",
      42: "chimbal", 44: "chimbal", 46: "chimbal", 54: "chimbal",
      22: "chimbal", 26: "chimbal",          # borda do chimbal (Roland e outras)
      58: "surdo",                           # aro do 3º tom (Roland)
      49: "ataque", 52: "ataque", 55: "ataque", 57: "ataque",
      51: "conducao", 53: "conducao", 59: "conducao", 56: "conducao"}
OPEN_HAT = 46
# nota "padrão" de cada pista (para síntese e para o teclado do computador)
LANE_NOTE = {"bumbo": 36, "caixa": 38, "surdo": 43, "tom2": 45, "tom1": 48,
             "chimbal": 42, "ataque": 49, "conducao": 51}


def lane_of(midi) -> Optional[str]:
    try:
        return GM.get(int(round(float(midi))))
    except (TypeError, ValueError):
        return None


def lanes_for(voice: Voice) -> list[str]:
    """Pistas na tela: o kit inteiro, sempre (quem estuda vê onde fica cada peça, mesmo
    as que a música não usa — elas ficam apagadas)."""
    return list(LANE_IDS)


def used_lanes(voice: Voice) -> set:
    return {lane_of(n.midi) for n in voice.notes} - {None}


# ------------------------------------------------------------------ síntese
_CACHE: dict = {}


def _t(dur, sr):
    return np.arange(int(dur * sr)) / sr


def piece_sound(lane: str, sr: int = 44100, open_hat: bool = False) -> np.ndarray:
    """Som curto de cada peça (só NumPy, como o acompanhamento)."""
    key = (lane, sr, open_hat)
    if key in _CACHE:
        return _CACHE[key]
    from . import backing
    rng = np.random.default_rng(11 + LANE_IDS.index(lane) if lane in LANE_IDS else 3)
    if lane == "bumbo":
        x = backing.kick(sr)
    elif lane == "caixa":
        x = backing.snare(sr, rng)
    elif lane == "chimbal":
        x = backing.hihat(sr, rng, open_=open_hat)
    elif lane in ("tom1", "tom2", "surdo"):
        f0 = {"tom1": 200.0, "tom2": 150.0, "surdo": 100.0}[lane]
        t = _t(0.45, sr)
        f = f0 * (1 + 0.5 * np.exp(-t / 0.03))
        x = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t / 0.16)
        x += 0.15 * rng.standard_normal(len(t)) * np.exp(-t / 0.02)
        x = (0.8 * x).astype(np.float32)
    elif lane in ("ataque", "conducao"):
        dur = 1.6 if lane == "ataque" else 0.9
        t = _t(dur, sr)
        n = rng.standard_normal(len(t))
        n = np.diff(n, prepend=0.0)                # chiado agudo
        tau = 0.55 if lane == "ataque" else 0.25
        x = n * np.exp(-t / tau) * (0.35 if lane == "ataque" else 0.18)
        if lane == "conducao":                     # "sino" do prato de condução
            x += 0.18 * np.sin(2 * np.pi * 620 * t) * np.exp(-t / 0.4)
        x = x.astype(np.float32)
    else:
        x = np.zeros(10, np.float32)
    _CACHE[key] = np.asarray(x, np.float32)
    return _CACHE[key]


def render_drum_voice(voice: Voice, duration: float, sr: int = 44100, amp: float = 0.5) -> np.ndarray:
    """A trilha de bateria sintetizada (banda, voz-guia)."""
    out = np.zeros(int((duration + 2.0) * sr), np.float32)
    for n in voice.notes:
        lane = lane_of(n.midi)
        if lane is None:
            continue
        x = piece_sound(lane, sr, int(round(n.midi)) == OPEN_HAT)
        i0 = int(n.start * sr)
        if i0 < 0 or i0 >= len(out):
            continue
        k = min(len(x), len(out) - i0)
        g = amp * (0.35 + 0.65 * getattr(n, "velocity", 100) / 127.0)
        out[i0:i0 + k] += g * x[:k]
    return out


# ---------------------------------------------------- grooves (exercícios, demo)
# padrão de um compasso 4/4: (tempo, nota GM, mão) — mão: D direita, E esquerda, P pé
def groove_bar(style: str, crash: bool = False) -> list[tuple[float, int, str]]:
    from .backing import _DRUMS
    if style == "seminimas":
        out = [(float(i), 42, "D") for i in range(4)]
        out += [(0.0, 36, "P"), (2.0, 36, "P"), (1.0, 38, "E"), (3.0, 38, "E")]
    else:
        pat = _DRUMS[style]
        out = [(float(p), 42, "D") for p, _v in pat.get("hat", [])]
        out += [(float(p), 38, "E") for p, _v in pat.get("snare", [])]
        out += [(float(p), 36, "P") for p, _v in pat.get("kick", [])]
    if crash:                                  # prato de ataque no 1 (no lugar do chimbal)
        out = [e for e in out if not (e[1] == 42 and e[0] == 0.0)] + [(0.0, 49, "D")]
    return sorted(out)


# virada de 2 tempos (no 3 e 4 do compasso): tom 1, tom 2, surdo em colcheias, mãos alternadas
FILL = [(2.0, 48, "D"), (2.5, 48, "E"), (3.0, 45, "D"), (3.5, 43, "E")]


def fill_bar(style: str) -> list[tuple[float, int, str]]:
    """Compasso de virada: a levada nos tempos 1 e 2, a virada nos tempos 3 e 4."""
    keep = [e for e in groove_bar(style) if e[0] < 2.0]
    return sorted(keep + FILL + [(2.0, 36, "P")])


def groove_notes(style: str, bars: int, start: float, spb: float,
                 crash_every: int = 0, fill_every: int = 0) -> list[Note]:
    notes = []
    for b in range(bars):
        crash = (crash_every and b % crash_every == 0) or (fill_every and b and b % fill_every == 0)
        fill = fill_every and b % fill_every == fill_every - 1
        bar = fill_bar(style) if fill else groove_bar(style, bool(crash))
        for pos, gm, hand in bar:
            t = start + (b * 4 + pos) * spb
            n = Note(t, t + min(0.12, spb * 0.4), float(gm))
            n.hand = hand
            notes.append(n)
    notes.sort(key=lambda n: (n.start, n.midi))
    return notes


def drum_demo_song(bpm: float = 80.0, lead_in: float = 3.0) -> Song:
    """Demo: 2 compassos só de chimbal, 2 de bumbo+caixa, depois o rock básico."""
    spb = 60.0 / bpm
    start = lead_in
    notes = []
    for b in range(2):                     # chimbal em semínimas
        for i in range(4):
            t = start + (b * 4 + i) * spb
            n = Note(t, t + 0.12, 42.0); n.hand = "D"; notes.append(n)
    for b in range(2, 4):                  # bumbo no 1 e 3, caixa no 2 e 4
        for i in range(4):
            t = start + (b * 4 + i) * spb
            n = Note(t, t + 0.12, 36.0 if i % 2 == 0 else 38.0)
            n.hand = "P" if i % 2 == 0 else "E"; notes.append(n)
    notes += groove_notes("seminimas", 4, start + 16 * spb, spb, fill_every=4)
    notes += groove_notes("rock", 4, start + 32 * spb, spb, crash_every=4, fill_every=4)
    end = start + 48 * spb
    t = end
    n = Note(t, t + 0.3, 49.0); n.hand = "D"; notes.append(n)
    n = Note(t, t + 0.3, 36.0); n.hand = "P"; notes.append(n)
    notes.sort(key=lambda n: (n.start, n.midi))
    v = Voice("Bateria", notes, instrument="bateria")
    song = Song(title="Primeiros passos na bateria (demo)", artist="OpenJam", voices=[v])
    song.bpm = bpm
    song.beats = regular_beats(start, spb, 4, end + 4 * spb, since=start - 4 * spb)
    return song


# ---------------------------------------------------------------- desenho
# As peças são PNGs desenhadas em SVG por drum_art.py (assets/bateria): camadas do kit em
# vista de frente (kit_<peça>.png, todas do mesmo tamanho) e ícones (icone_<peça>.png).
_IMG: dict = {}


def _img(name: str):
    import os

    import pygame
    if name not in _IMG:
        from .drum_art import ASSETS
        p = os.path.join(ASSETS, name + ".png")
        try:
            _IMG[name] = pygame.image.load(p).convert_alpha() if pygame.display.get_surface() \
                else pygame.image.load(p)
        except (pygame.error, FileNotFoundError):
            _IMG[name] = None
    return _IMG[name]


def _scaled(name: str, w: int, h: int):
    import pygame
    key = (name, w, h)
    if key not in _IMG:
        im = _img(name)
        _IMG[key] = None if im is None else pygame.transform.smoothscale(im, (max(1, w), max(1, h)))
    return _IMG[key]


def _lit(surf, col):
    """Cópia acesa: clareia na cor dada, mantendo a transparência."""
    import pygame
    out = surf.copy()
    out.fill((int(col[0] * 0.45), int(col[1] * 0.45), int(col[2] * 0.45), 0),
             special_flags=pygame.BLEND_RGBA_ADD)
    return out


def draw_icon(s, lane: str, cx: float, cy: float, size: float, col, bright: float = 1.0) -> None:
    """Ícone da peça (PNG); sem a imagem, um círculo na cor da peça."""
    import pygame
    sz = int(size * 1.5)
    im = _scaled("icone_" + lane, sz, sz)
    if im is None:
        pygame.draw.circle(s, col, (int(cx), int(cy)), int(size * 0.6))
        return
    if bright < 1.0:
        im = im.copy()
        im.set_alpha(int(255 * bright))
    s.blit(im, (cx - sz / 2, cy - sz / 2))


KIT_ORDER = ["conducao", "ataque", "surdo", "tom1", "tom2", "bumbo", "caixa", "chimbal"]


def draw_kit(s, rect, flash: dict, now: float, used: Optional[set] = None) -> None:
    """O kit em vista de frente (camadas PNG); a peça tocada acende (flash: pista →
    (instante, cor), no relógio da música). Peças que a música não usa ficam apagadas."""
    import pygame
    from .drum_art import H as AH, W as AW
    k = min(rect.width / AW, rect.height / AH)
    w, h = int(AW * k), int(AH * k)
    x0, y0 = rect.centerx - w // 2, rect.centery - h // 2
    for lane in KIT_ORDER:
        im = _scaled("kit_" + lane, w, h)
        if im is None:
            continue
        if used is not None and lane not in used:
            im = _scaled_dim(lane, w, h)
        s.blit(im, (x0, y0))
        if lane in flash:
            t, c = flash[lane]
            lit = max(0.0, 1.0 - (now - t) / 0.3) if now >= t else 0.0
            if lit > 0:
                key = ("lit", lane, w, h, tuple(c))
                if key not in _IMG:
                    _IMG[key] = _lit(im, c)
                glow = _IMG[key]
                glow.set_alpha(int(255 * lit))
                s.blit(glow, (x0, y0))


def _scaled_dim(lane, w, h):
    key = ("dim", lane, w, h)
    if key not in _IMG:
        im = _scaled("kit_" + lane, w, h).copy()
        im.set_alpha(90)
        _IMG[key] = im
    return _IMG[key]
