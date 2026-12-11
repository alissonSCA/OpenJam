"""Escolha da entrada de áudio (F8 no menu): lista, medidor, salvar por nome, usar na abertura.
Rode: python -m pytest tests/test_entrada.py
"""
import argparse
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pytest

from openjam.audio_io import resolve_input
from openjam.input_screen import InputPicker, saved, save, short_label

SR = 44100
DEVS = [
    {"index": 0, "name": "HDA Intel PCH: ALC257 Analog (hw:0,0)", "hostapi": "ALSA",
     "channels": 2, "default": True},
    {"index": 3, "name": "HD-II: USB Audio (hw:2,0)", "hostapi": "ALSA", "channels": 2,
     "default": False},
    {"index": 7, "name": "HD-II: USB Audio (hw:2,0)", "hostapi": "JACK", "channels": 2,
     "default": False},
]


class FakeIn:
    """Entrada falsa: um Lá2 (110 Hz) no canal 2 da HD-II, silêncio no resto."""
    opened = []

    def __init__(self, device, channel):
        if device == 99:
            raise RuntimeError("Device unavailable")
        self.device, self.channel = device, channel
        FakeIn.opened.append((device, channel))
        sig = device == 3 and channel == 2
        t = np.arange(SR) / SR
        self.x = (0.2 * np.sin(2 * np.pi * 110 * t) if sig else np.zeros(SR)).astype(np.float32)
        self.level = 0.14 if sig else 0.0

    def start(self):
        pass

    def stop(self):
        pass

    def latest(self, n):
        return self.x[-n:]


def test_resolve_por_nome():
    assert resolve_input("HD-II: USB Audio (hw:2,0)", "JACK", DEVS) == 7
    assert resolve_input("HD-II: USB Audio (hw:2,0)", "ALSA", DEVS) == 3
    assert resolve_input("HD-II: USB Audio (hw:2,0)", "", DEVS) == 3
    assert resolve_input("ALC257", "", DEVS) == 0            # pedaço do nome, único
    assert resolve_input("HD-II", "", DEVS) is None          # pedaço ambíguo (2 sistemas)
    assert resolve_input("Focusrite", "", DEVS) is None      # desligada


def test_picker_escolhe_mede_e_salva():
    FakeIn.opened.clear()
    p = InputPicker(DEVS, {}, SR, opener=FakeIn)
    assert p.sel == 0 and p.choice()["name"] is None          # padrão do sistema
    p.move(2)                                                 # HD-II (ALSA)
    p.update(now=p._want_t + 0.1)
    assert FakeIn.opened == []                                # espera parar na linha
    p.update(now=p._want_t + 0.5)
    assert FakeIn.opened == [(3, 1)] and p.level == 0.0
    p.set_channel(1)                                          # canal 2
    p.update(now=p._want_t + 0.5)
    assert FakeIn.opened[-1] == (3, 2) and p.level > 0.1
    assert p.note is not None and abs(p.note - 45) < 0.2      # Lá2 chegando
    p.set_channel(1)
    assert p.channel == 2                                     # só tem 2 canais
    c = p.choice()
    assert c == {"name": "HD-II: USB Audio (hw:2,0)", "hostapi": "ALSA", "channel": 2}
    save(c)
    assert saved() == c and short_label() == "HD-II · canal 2"
    # reabrir a tela: começa na entrada salva
    p2 = InputPicker(DEVS, saved(), SR, opener=FakeIn)
    assert p2.sel == 2 and p2.channel == 2
    # aparelho que não abre: mensagem, sem quebrar
    p3 = InputPicker([{"index": 99, "name": "Ocupada", "hostapi": "ALSA", "channels": 1,
                       "default": False}], {"name": "Ocupada"}, SR, opener=FakeIn)
    p3.update(now=p3._want_t + 0.5)
    assert "não abriu" in p3.error and p3.level == 0.0
    save({})


def test_abertura_usa_a_entrada_salva(monkeypatch):
    import openjam.audio_io as aio
    from openjam.__main__ import _input_choice
    monkeypatch.setattr(aio, "list_inputs", lambda: DEVS)
    a = argparse.Namespace(dispositivo=None, canais=None, dueto=False)
    save({})
    assert _input_choice(a) == (None, "1")                    # nada salvo: padrão, canal 1
    save({"name": "HD-II: USB Audio (hw:2,0)", "hostapi": "ALSA", "channel": 2})
    assert _input_choice(a) == (3, "2")
    a.dueto = True
    assert _input_choice(a) == (3, "2,3")
    a.dueto = False
    # linha de comando vale por cima
    assert _input_choice(argparse.Namespace(dispositivo="5", canais="1", dueto=False)) == (5, "1")
    assert _input_choice(argparse.Namespace(dispositivo=None, canais="1", dueto=False)) == (3, "1")
    # salva mas desligada: erro claro (não cai no microfone do notebook sem avisar)
    save({"name": "Focusrite Scarlett", "hostapi": "ALSA", "channel": 1})
    with pytest.raises(RuntimeError, match="não está ligada"):
        _input_choice(a)
    save({})


def test_menu_f8_e_tela_desenham():
    import pygame
    from openjam.app import H, W
    from openjam.input_screen import draw_input_picker
    from openjam.menu import Menu
    pygame.init()
    screen = pygame.display.set_mode((W, H))
    m = Menu([], [])
    m.init_fonts()
    m.draw(screen)
    assert "entrada" in m._opt_rects
    assert m.handle_key(pygame.K_F8) == "entrada"
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=m._opt_rects["entrada"].center)
    assert m.handle_event(ev) == "entrada"
    p = InputPicker(DEVS, {}, SR, opener=FakeIn)
    p.move(2); p.set_channel(1); p.update(now=p._want_t + 0.5)
    f = pygame.font.Font(None, 24)
    rects = draw_input_picker(screen, p, (f, f, f, f))
    assert len(rects) == 4
    out = os.environ.get("OPENJAM_ENTRADA_PNG")
    if out:
        pygame.image.save(screen, out)
