"""Escolher a entrada de áudio (interface, microfone) e o canal — tela aberta pelo menu (F8).

Mostra as entradas que o sistema oferece; a escolhida fica com um medidor de nível ao vivo e a
nota que está chegando, para conferir antes de salvar (toque uma corda: o medidor deve mexer e
a nota aparecer; fale perto do microfone do notebook: se mexer também, é a entrada errada).

  ↑ ↓      escolher a entrada            ← →   escolher o canal (entrada 1, 2…)
  ENTER    salvar (vale para tudo: músicas, afinador, calibração)
  ESC      voltar sem mudar

A escolha fica no config.json da máquina (`settings`, chave "entrada"), pelo NOME do
aparelho — o número dele muda quando se liga ou desliga outro aparelho. `--dispositivo` e
`--canais` na linha de comando continuam valendo por cima dela.
"""
from __future__ import annotations

import math
import time
from typing import Callable, Optional

import numpy as np
from .i18n import tt

SETTINGS_KEY = "entrada"


def saved() -> dict:
    """A entrada salva: {"name", "hostapi", "channel"} (name None = padrão do sistema)."""
    from . import settings
    v = settings.get(SETTINGS_KEY)
    return v if isinstance(v, dict) else {}


def save(choice: dict) -> None:
    from . import settings
    settings.put(SETTINGS_KEY, choice)


def short_label(choice: Optional[dict] = None) -> str:
    """'HD-II · canal 1' para o botão do menu."""
    c = saved() if choice is None else choice
    name = c.get("name")
    if not name:
        return tt("padrão do sistema")
    name = name.split(":")[0].strip()          # ALSA: "HD-II: USB Audio (hw:2,0)" → "HD-II"
    if len(name) > 22:
        name = name[:21] + "…"
    return tt("{0} · canal {1}", name, c.get('channel', 1))


class InputPicker:
    """Lógica da tela (sem desenho, testável). `opener(device, channel)` abre a entrada para o
    medidor e devolve um objeto com .start() .stop() .level .latest(n); padrão: MicInput."""

    def __init__(self, devices: list[dict], current: Optional[dict] = None, sr: int = 44100,
                 opener: Optional[Callable] = None):
        # 1ª linha: o padrão do sistema (o que o sistema operacional escolher)
        self.rows = [{"index": None, "name": None, "hostapi": "", "channels": 1,
                      "default": False}] + list(devices)
        self.sr = sr
        self.opener = opener or self._open_mic
        self.sel, self.channel = 0, 1
        cur = current or {}
        if cur.get("name"):
            for i, d in enumerate(self.rows[1:], 1):
                if d["name"] == cur["name"] and (not cur.get("hostapi")
                                                 or d["hostapi"] == cur["hostapi"]):
                    self.sel = i
                    break
            else:
                for i, d in enumerate(self.rows[1:], 1):
                    if d["name"] == cur["name"]:
                        self.sel = i
                        break
            self.channel = max(1, min(int(cur.get("channel", 1)), self.row["channels"]))
        self.stream = None
        self.error = ""
        self._want = None            # (sel, canal) pedido; abre depois de ~0,25 s parado
        self._want_t = 0.0
        self._open_key = None
        from .pitch import YinDetector
        self.det = YinDetector(sr, fmin=30.0, fmax=1400.0, threshold=0.15, min_rms=0.004)
        self.note: Optional[float] = None
        self.request()

    # ------------------------------------------------------------ escolha
    @property
    def row(self) -> dict:
        return self.rows[self.sel]

    def move(self, d: int) -> None:
        self.sel = max(0, min(len(self.rows) - 1, self.sel + d))
        self.channel = min(self.channel, self.row["channels"])
        self.request()

    def set_channel(self, d: int) -> None:
        self.channel = max(1, min(self.row["channels"], self.channel + d))
        self.request()

    def choice(self) -> dict:
        r = self.row
        return {"name": r["name"], "hostapi": r["hostapi"], "channel": self.channel}

    # ------------------------------------------------------------ medidor
    def _open_mic(self, device, channel):
        from .audio_io import MicInput
        return MicInput(self.sr, device=device, channels=(channel - 1,))

    def request(self) -> None:
        self._want = (self.sel, self.channel)
        self._want_t = time.perf_counter()

    def close(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
            except Exception:
                pass
            self.stream = None
        self._open_key = None

    def update(self, now: Optional[float] = None) -> None:
        """Abre o medidor da entrada escolhida (depois de parar nela ~0,25 s) e lê o nível."""
        now = time.perf_counter() if now is None else now
        if self._want is not None and self._want != self._open_key and now - self._want_t > 0.25:
            self.close()
            self.error = ""
            sel, ch = self._want
            try:
                self.stream = self.opener(self.rows[sel]["index"], ch)
                self.stream.start()
                self._open_key = self._want
            except Exception as e:                     # aparelho ocupado, canal inexistente…
                self.stream = None
                self._open_key = self._want
                self.error = tt("não abriu: {0}", e).splitlines()[0][:110]
        self.note = None
        if self.stream is not None:
            try:
                x = self.stream.latest(4096)
                r = self.det.detect(x)
                if r.hz and r.confidence > 0.6:
                    self.note = r.midi
            except Exception:
                pass

    @property
    def level(self) -> float:
        return float(getattr(self.stream, "level", 0.0)) if self.stream is not None else 0.0


def run_input_picker(screen, sr: int = 44100) -> object:
    """Mostra a tela. Devolve o dict escolhido (já salvo), None (ESC) ou "quit" (fechou)."""
    import pygame

    from . import display

    from .audio_io import list_inputs
    picker = InputPicker(list_inputs(), saved(), sr)
    fname = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
    fonts = tuple(pygame.font.Font(fname, z) for z in (30, 18, 14, 40))
    pygame.display.set_caption(tt("OpenJam — entrada de áudio"))
    clock = pygame.time.Clock()
    rects: list = []
    try:
        while True:
            for ev in display.events():
                if ev.type == pygame.QUIT:
                    return "quit"
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        return None
                    if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        c = picker.choice()
                        save(c)
                        return c
                    if ev.key == pygame.K_UP:
                        picker.move(-1)
                    elif ev.key == pygame.K_DOWN:
                        picker.move(1)
                    elif ev.key == pygame.K_LEFT:
                        picker.set_channel(-1)
                    elif ev.key == pygame.K_RIGHT:
                        picker.set_channel(1)
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    for r, i in rects:
                        if r.collidepoint(ev.pos):
                            picker.move(i - picker.sel)
                if ev.type == pygame.MOUSEWHEEL:
                    picker.move(-ev.y)
            picker.update()
            rects = draw_input_picker(screen, picker, fonts)
            pygame.display.flip()
            clock.tick(30)
    finally:
        picker.close()


def draw_input_picker(s, picker: InputPicker, fonts) -> list:
    import pygame

    from .app import BG, GRID, GRID_C, HIT, MISS, MUTED, TEXT, H, W
    from .pitch import midi_to_name
    f_title, f, f_small, f_big = fonts
    s.fill(BG)
    t = f_title.render(tt("Entrada de áudio"), True, TEXT)
    s.blit(t, (60, 34))
    sub = f.render(tt("Escolha a interface onde o instrumento está ligado (ou o microfone, "
                      "para o canto) e o canal."), True, MUTED)
    s.blit(sub, (60, 78))

    # lista
    rects = []
    top, row_h = 120, 44
    visible = max(1, (H - 260 - top) // row_h)
    first = max(0, min(picker.sel - visible // 2, len(picker.rows) - visible))
    for i in range(first, min(len(picker.rows), first + visible)):
        d = picker.rows[i]
        y = top + (i - first) * row_h
        r = pygame.Rect(60, y, W - 120, row_h - 6)
        sel = i == picker.sel
        pygame.draw.rect(s, (40, 46, 66) if sel else (26, 29, 40), r, border_radius=10)
        if sel:
            pygame.draw.rect(s, HIT, r, 2, border_radius=10)
        if d["name"] is None:
            name, info = tt("Padrão do sistema"), tt("o que o sistema operacional escolher")
        else:
            name = d["name"]
            n = d["channels"]
            info = f"{d['hostapi']} · " + (tt("1 canal") if n == 1 else tt("{0} canais", n)) + \
                   (tt(" · padrão do sistema") if d["default"] else "")
        lab = f.render(name, True, TEXT)
        s.blit(lab, (r.left + 16, r.centery - lab.get_height() / 2),
               pygame.Rect(0, 0, r.width - 380, lab.get_height()))
        inf = f_small.render(info, True, MUTED)
        s.blit(inf, (r.right - 16 - inf.get_width(), r.centery - inf.get_height() / 2))
        rects.append((r, i))
    if len(picker.rows) == 1:
        m = f.render(tt("Nenhuma entrada encontrada (o PortAudio está instalado? a interface "
                        "está ligada?)"), True, MISS)
        s.blit(m, (60, top + row_h + 10))

    # canal + medidor
    by = H - 130
    d = picker.row
    chans = d["channels"]
    ch_txt = tt("Canal: ◀ {0} ▶", picker.channel) if chans > 1 else tt("Canal: 1")
    s.blit(f.render(ch_txt, True, TEXT), (60, by))
    s.blit(f_small.render(tt("(entrada da interface onde o cabo está)") if chans > 1 else "",
                          True, MUTED), (60, by + 26))
    lvl = picker.level
    db = 20 * math.log10(max(lvl, 1e-6))
    frac = max(0.0, min(1.0, (db + 60) / 60))
    bar = pygame.Rect(330, by + 4, 520, 16)
    pygame.draw.rect(s, GRID, bar, border_radius=8)
    col = MUTED if db < -40 else (HIT if db < -6 else MISS)
    pygame.draw.rect(s, col, (bar.left, bar.top, bar.width * frac, bar.height), border_radius=8)
    s.blit(f_small.render(tt("nível"), True, MUTED), (bar.left, bar.bottom + 6))
    if picker.error:
        s.blit(f_small.render(picker.error, True, MISS), (bar.left, bar.bottom + 26))
    elif db > -6:
        s.blit(f_small.render(tt("saturando: abaixe o ganho da interface"), True, MISS),
               (bar.left + 60, bar.bottom + 6))
    note = midi_to_name(picker.note, pt=True) if picker.note is not None else "—"
    nl = f_big.render(note, True, TEXT if picker.note is not None else GRID_C)
    s.blit(nl, (bar.right + 40, by - 8))
    h = f_small.render(tt("↑↓ entrada · ←→ canal · toque uma corda para conferir · ENTER "
                          "salvar · ESC voltar"), True, MUTED)
    s.blit(h, (W / 2 - h.get_width() / 2, H - 38))
    return rects
