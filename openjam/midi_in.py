"""Entrada MIDI (teclado e bateria eletrônica) e o teclado do computador como reserva.

Por que `pygame.midi`: ele já vem dentro do pygame (PortMidi compilado junto, nas wheels
de Windows, macOS e Linux) — nenhuma dependência nova para instalar. Cada mensagem chega
com o instante do PortMidi em ms; convertemos para `time.perf_counter()` e o app converte
para o relógio da música (a posição do áudio): `t_música = agora_música − (agora − t_evento)`.

Sem instrumento MIDI ligado, o teclado do computador faz o papel dele (útil para
experimentar, para testes e para quem ainda não tem o instrumento):

  teclado   A W S E D F T G Y H U J K O L P Ç/;  = Dó … Mi da oitava seguinte (teclas
            brancas na linha do meio, pretas na de cima, como nos sintetizadores de software);
            Z / X descem / sobem uma oitava
  bateria   Z bumbo · X caixa · C chimbal · J tom 1 · K tom 2 · L surdo · U ataque · I condução

Entrada simulada (testes): `ScriptedInput([(t, nota, força), ...])` devolve os eventos no
instante certo do relógio da música.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

COMPUTER = "teclado do computador"


@dataclass
class MidiEvent:
    t: float                 # instante (time.perf_counter(), ou tempo da música nos simulados)
    kind: str                # "on" | "off" | "cc"
    note: int                # nota MIDI (ou número do controle, em "cc")
    vel: int = 100           # força (ou valor do controle)


# ---------------------------------------------------------------- portas
def _pm():
    import pygame.midi as pm
    if not pm.get_init():
        pm.init()
    return pm


def list_ports() -> list[str]:
    """Nomes das portas de ENTRADA MIDI (vazio se não houver ou se o PortMidi falhar)."""
    try:
        pm = _pm()
        out = []
        for i in range(pm.get_count()):
            _interf, name, is_in, _is_out, _opened = pm.get_device_info(i)
            if is_in:
                out.append(name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name))
        return out
    except Exception:
        return []


def _port_id(name: Optional[str]) -> Optional[int]:
    pm = _pm()
    ins = []
    for i in range(pm.get_count()):
        _interf, nm, is_in, _o, _op = pm.get_device_info(i)
        if is_in:
            ins.append((i, nm.decode("utf-8", "replace") if isinstance(nm, bytes) else str(nm)))
    if not ins:
        return None
    if not name:
        did = pm.get_default_input_id()
        return did if did >= 0 else ins[0][0]
    low = name.lower()
    for i, nm in ins:
        if nm == name:
            return i
    for i, nm in ins:
        if low in nm.lower():
            return i
    return None


class MidiInput:
    """Uma porta de entrada MIDI. `poll()` devolve os eventos novos (instante em perf_counter)."""

    def __init__(self, name: Optional[str] = None):
        pm = _pm()
        pid = _port_id(name)
        if pid is None:
            raise RuntimeError(f"Porta MIDI não encontrada: {name}" if name
                               else "Nenhuma entrada MIDI ligada")
        info = pm.get_device_info(pid)
        nm = info[1]
        self.name = nm.decode("utf-8", "replace") if isinstance(nm, bytes) else str(nm)
        self._pm = pm
        self._dev = pm.Input(pid, 256)
        self.level = 0.0          # força da última nota (0–1), para o medidor
        self.computer = False

    def start(self):
        pass

    def stop(self):
        try:
            self._dev.close()
        except Exception:
            pass

    def poll(self) -> list[MidiEvent]:
        out = []
        try:
            while self._dev.poll():
                msgs = self._dev.read(64)
                # PortMidi: instante em ms desde pm.init(); perf_counter de agora ↔ pm.time() de agora
                off = time.perf_counter() - self._pm.time() / 1000.0
                for (st, d1, d2, _d3), ts in msgs:
                    kind = st & 0xF0
                    t = ts / 1000.0 + off
                    if kind == 0x90 and d2 > 0:
                        out.append(MidiEvent(t, "on", d1, d2))
                        self.level = d2 / 127.0
                    elif kind == 0x80 or (kind == 0x90 and d2 == 0):
                        out.append(MidiEvent(t, "off", d1, 0))
                    elif kind == 0xB0:
                        out.append(MidiEvent(t, "cc", d1, d2))
        except Exception:
            pass
        return out


# ------------------------------------------------------- teclado do computador
# piano: linha do meio = teclas brancas, linha de cima = pretas (a partir do Dó)
PIANO_KEYS = {"a": 0, "w": 1, "s": 2, "e": 3, "d": 4, "f": 5, "t": 6, "g": 7, "y": 8,
              "h": 9, "u": 10, "j": 11, "k": 12, "o": 13, "l": 14, "p": 15, ";": 16, "ç": 16}
DRUM_KEYS = {"z": 36, "x": 38, "c": 42, "j": 48, "k": 45, "l": 43, "u": 49, "i": 51}


class ComputerKeys:
    """O teclado do computador como instrumento. O app passa os KEYDOWN/KEYUP do pygame em
    `handle(ev)`; devolve True se a tecla era do instrumento (e não um atalho do app)."""

    def __init__(self, instrument: str, base: int = 60):
        self.instrument = instrument
        self.base = base             # Dó da tecla A
        self.name = COMPUTER
        self.level = 0.0
        self.computer = True
        self._queue: list[MidiEvent] = []
        self._down: dict[str, int] = {}

    def start(self):
        pass

    def stop(self):
        pass

    def keymap(self) -> dict:
        return DRUM_KEYS if self.instrument == "bateria" else PIANO_KEYS

    @staticmethod
    def _char(ev) -> str:
        import pygame
        ch = (getattr(ev, "unicode", "") or "").lower()
        if not ch:
            try:
                ch = pygame.key.name(ev.key).lower()
            except Exception:
                ch = ""
        return ch

    def handle(self, ev) -> bool:
        import pygame
        if ev.type not in (pygame.KEYDOWN, pygame.KEYUP):
            return False
        if ev.type == pygame.KEYDOWN and getattr(ev, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_ALT):
            return False
        now = time.perf_counter()
        if ev.type == pygame.KEYUP:
            note = self._down.pop(ev.key, None)
            if note is not None:
                self._queue.append(MidiEvent(now, "off", note, 0))
                return True
            return False
        ch = self._char(ev)
        if self.instrument != "bateria" and ch in ("z", "x"):
            self.base = max(24, min(96, self.base + (-12 if ch == "z" else 12)))
            return True
        km = self.keymap()
        if ch not in km:
            return False
        note = km[ch] if self.instrument == "bateria" else self.base + km[ch]
        if ev.key in self._down:          # repetição automática do SO
            return True
        self._down[ev.key] = note
        self._queue.append(MidiEvent(now, "on", note, 100))
        self.level = 100 / 127
        return True

    def poll(self) -> list[MidiEvent]:
        q, self._queue = self._queue, []
        return q


class ScriptedInput:
    """Eventos combinados de antemão, no tempo da MÚSICA (testes e prévias):
    `ScriptedInput([(t, nota, força[, duração]), ...])`. O app chama `poll_song(t)`."""

    def __init__(self, hits: list, dur: float = 0.2):
        evs = []
        for h in hits:
            t, note = h[0], int(h[1])
            vel = int(h[2]) if len(h) > 2 else 100
            d = float(h[3]) if len(h) > 3 else dur
            evs.append(MidiEvent(t, "on", note, vel))
            evs.append(MidiEvent(t + d, "off", note, 0))
        self.events = sorted(evs, key=lambda e: e.t)
        self._i = 0
        self.name = "simulado"
        self.level = 0.0
        self.computer = False
        self.song_clock = True

    def start(self):
        pass

    def stop(self):
        pass

    def reset(self):
        self._i = 0

    def poll_song(self, t: float) -> list[MidiEvent]:
        out = []
        while self._i < len(self.events) and self.events[self._i].t <= t:
            out.append(self.events[self._i]); self._i += 1
        return out


def open_input(instrument: str, name: Optional[str] = None):
    """A porta pedida (ou a salva, ou a primeira); sem nenhuma, o teclado do computador."""
    if name == COMPUTER or name == "teclado":
        return ComputerKeys(instrument)
    if name is None:
        from . import settings
        name = settings.get("midi_porta") or None
        if name == COMPUTER:
            return ComputerKeys(instrument)
    if not list_ports():
        if name:
            print(f"Aviso: a entrada MIDI “{name}” não está ligada — usando o teclado do computador")
        return ComputerKeys(instrument)
    try:
        return MidiInput(name)
    except Exception as e:
        print(f"Aviso: {e} — usando o teclado do computador")
        return ComputerKeys(instrument)


# ------------------------------------------------------------ tela F8 (MIDI)
def run_midi_picker(screen, instrument: str = "teclado"):
    """Escolher a entrada MIDI (menu, F8, com Teclado ou Bateria selecionados). Mostra a
    última nota que chega pela porta escolhida, para conferir. Devolve o nome salvo,
    None (ESC) ou "quit" (janela fechada)."""
    import pygame
    from . import settings
    from .drums import LANE_NAME, lane_of
    from .keyboard import NAMES
    opts = list_ports() + [COMPUTER]
    cur = settings.get("midi_porta")
    sel = opts.index(cur) if cur in opts else 0
    f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
    big, mid, small = pygame.font.Font(f, 30), pygame.font.Font(f, 20), pygame.font.Font(f, 14)
    live, live_name, last = None, None, ("", 0.0)
    clock = pygame.time.Clock()
    W, H = screen.get_size()
    try:
        while True:
            want = opts[sel]
            if want != live_name:                  # abre a porta destacada para conferir
                if live is not None:
                    live.stop()
                live, live_name = None, want
                if want != COMPUTER:
                    try:
                        live = MidiInput(want)
                    except Exception:
                        live = None
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    return "quit"
                if ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE:
                        return None
                    if ev.key == pygame.K_UP:
                        sel = (sel - 1) % len(opts)
                    elif ev.key == pygame.K_DOWN:
                        sel = (sel + 1) % len(opts)
                    elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        settings.put("midi_porta", opts[sel])
                        return opts[sel]
            if live is not None:
                for e in live.poll():
                    if e.kind == "on":
                        nm = (LANE_NAME.get(lane_of(e.note), f"nota {e.note}") if instrument == "bateria"
                              else NAMES[e.note % 12] + str(e.note // 12 - 1))
                        last = (f"{nm}  (nota {e.note}, força {e.vel})", time.perf_counter())
            screen.fill((18, 20, 28))
            screen.blit(big.render("Entrada MIDI (teclado e bateria)", True, (225, 228, 240)), (60, 50))
            screen.blit(small.render("↑↓ escolher · ENTER salvar · ESC voltar  —  toque o instrumento "
                                     "para conferir", True, (130, 136, 160)), (62, 94))
            y = 140
            for i, o in enumerate(opts):
                r = pygame.Rect(60, y, W - 120, 40)
                if i == sel:
                    pygame.draw.rect(screen, (60, 110, 200), r, border_radius=20)
                label = o + ("   (salva)" if o == cur else "")
                screen.blit(mid.render(label, True, (240, 242, 248)), (r.left + 20, r.top + 8))
                y += 48
            if len(opts) == 1:
                screen.blit(small.render("Nenhum instrumento MIDI encontrado. Ligue o cabo USB (ou a "
                                         "interface MIDI) e volte a esta tela.", True, (255, 150, 60)),
                            (62, y + 6))
            txt, when = last
            if txt and time.perf_counter() - when < 3:
                screen.blit(mid.render("Chegou: " + txt, True, (80, 220, 120)), (62, H - 90))
            elif opts[sel] == COMPUTER:
                screen.blit(small.render("Teclado: A W S E D F T G Y H U J K (Z/X muda a oitava) · "
                                         "Bateria: Z bumbo, X caixa, C chimbal, J K L tons, U I pratos",
                                         True, (130, 136, 160)), (62, H - 86))
            pygame.display.flip()
            clock.tick(60)
    finally:
        if live is not None:
            live.stop()
