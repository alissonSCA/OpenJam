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
LANE_NAME = {l[0]: l[1] for l in LANES}
LANE_COLOR = {l[0]: l[2] for l in LANES}

# General MIDI (canal 10) → pista. Notas sem pista (efeitos, percussão latina) são ignoradas.
GM = {35: "bumbo", 36: "bumbo",
      37: "caixa", 38: "caixa", 39: "caixa", 40: "caixa",
      41: "surdo", 43: "surdo",
      45: "tom2", 47: "tom2", 48: "tom1", 50: "tom1",
      42: "chimbal", 44: "chimbal", 46: "chimbal", 54: "chimbal",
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
    """Pistas que a música usa (bumbo, caixa e chimbal sempre aparecem)."""
    used = {lane_of(n.midi) for n in voice.notes} | {"bumbo", "caixa", "chimbal"}
    return [l for l in LANE_IDS if l in used]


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


def groove_notes(style: str, bars: int, start: float, spb: float,
                 crash_every: int = 0) -> list[Note]:
    notes = []
    for b in range(bars):
        crash = crash_every and b % crash_every == 0
        for pos, gm, hand in groove_bar(style, bool(crash)):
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
    notes += groove_notes("seminimas", 4, start + 16 * spb, spb)
    notes += groove_notes("rock", 4, start + 32 * spb, spb, crash_every=4)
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
def draw_icon(s, lane: str, cx: float, cy: float, size: float, col, bright: float = 1.0) -> None:
    """Ícone simples da peça (vista de lado), desenhado com primitivas do pygame."""
    import pygame
    c = tuple(int(v * bright) for v in col)
    dark = tuple(int(v * 0.45 * bright) for v in col)
    w = size
    if lane in ("ataque", "conducao"):
        r = pygame.Rect(0, 0, w * 1.6, w * 0.38)
        r.center = (cx, cy - w * 0.1)
        pygame.draw.ellipse(s, c, r)
        pygame.draw.ellipse(s, dark, r, 2)
        pygame.draw.circle(s, dark, (int(cx), int(cy - w * 0.12)), max(2, int(w * 0.1)))
        pygame.draw.line(s, dark, (cx, cy + w * 0.08), (cx, cy + w * 0.6), 2)
        if lane == "conducao":
            pygame.draw.circle(s, (255, 255, 255), (int(cx), int(cy - w * 0.14)), max(2, int(w * 0.07)))
    elif lane == "chimbal":
        for dy in (-0.22, 0.02):
            r = pygame.Rect(0, 0, w * 1.4, w * 0.26)
            r.center = (cx, cy + dy * w)
            pygame.draw.ellipse(s, c, r)
            pygame.draw.ellipse(s, dark, r, 2)
        pygame.draw.line(s, dark, (cx, cy + w * 0.15), (cx, cy + w * 0.6), 2)
    elif lane == "bumbo":
        pygame.draw.circle(s, c, (int(cx), int(cy)), int(w * 0.62))
        pygame.draw.circle(s, dark, (int(cx), int(cy)), int(w * 0.62), 2)
        pygame.draw.circle(s, dark, (int(cx), int(cy)), int(w * 0.25), 2)
    else:                                    # caixa, tons, surdo: tambor de lado
        hgt = {"caixa": 0.45, "tom1": 0.55, "tom2": 0.6, "surdo": 0.85}.get(lane, 0.55)
        wid = {"caixa": 1.3, "tom1": 1.0, "tom2": 1.15, "surdo": 1.25}.get(lane, 1.1)
        body = pygame.Rect(0, 0, w * wid, w * hgt)
        body.center = (cx, cy + w * 0.08)
        pygame.draw.rect(s, c, body)
        top = pygame.Rect(0, 0, w * wid, w * 0.3)
        top.center = (cx, body.top)
        pygame.draw.ellipse(s, tuple(min(255, int(v * 1.15)) for v in c), top)
        pygame.draw.ellipse(s, dark, top, 2)
        bot = pygame.Rect(0, 0, w * wid, w * 0.3)
        bot.center = (cx, body.bottom)
        pygame.draw.ellipse(s, c, bot)
        pygame.draw.line(s, dark, body.topleft, (body.left, body.bottom), 2)
        pygame.draw.line(s, dark, body.topright, (body.right, body.bottom), 2)
        if lane == "caixa":                  # esteira
            for k in range(3):
                x = body.left + (k + 1) * body.width / 4
                pygame.draw.line(s, dark, (x, body.top + 3), (x, body.bottom - 2), 1)


# posição de cada peça no desenho do kit visto de cima (fração da caixa) e raio (fração da largura)
KIT_LAYOUT = {"chimbal": (0.12, 0.50, 0.10), "ataque": (0.22, 0.14, 0.12),
              "tom1": (0.42, 0.30, 0.09), "tom2": (0.62, 0.30, 0.095),
              "conducao": (0.86, 0.18, 0.13), "caixa": (0.30, 0.76, 0.10),
              "surdo": (0.83, 0.70, 0.12), "bumbo": (0.56, 0.76, 0.14)}


def draw_kit(s, rect, flash: dict, now: float) -> None:
    """O kit visto de cima; a peça tocada acende (flash: pista → (instante, cor), no
    relógio da música)."""
    import pygame
    order = ["bumbo", "surdo", "caixa", "tom1", "tom2", "chimbal", "ataque", "conducao"]
    for lane in order:
        fx, fy, fr = KIT_LAYOUT[lane]
        cx, cy = rect.left + fx * rect.width, rect.top + fy * rect.height
        r = fr * rect.width
        base = LANE_COLOR[lane]
        lit, col = 0.0, base
        if lane in flash:
            t, c = flash[lane]
            lit = max(0.0, 1.0 - (now - t) / 0.25) if now >= t else 0.0
            if lit > 0:
                col = c
        fill = tuple(int(base[i] * 0.3 + (col[i] - base[i] * 0.3) * lit) for i in range(3))
        if lane == "bumbo":
            rr = pygame.Rect(0, 0, r * 2.0, r * 1.25)
            rr.center = (cx, cy)
            pygame.draw.ellipse(s, fill, rr)
            pygame.draw.ellipse(s, base, rr, 2)
        else:
            pygame.draw.circle(s, fill, (int(cx), int(cy)), int(r))
            pygame.draw.circle(s, base, (int(cx), int(cy)), int(r), 2)
