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

No Linux há um 2º caminho, direto pelo ALSA (`/dev/snd/midiC*D*`, o mesmo do `amidi`): o
PortMidi às vezes não lista ou não abre um aparelho que o sistema vê (aconteceu com uma
bateria AROMA DDRUM). Esses aparecem na lista como "Nome (hw:0,0)"; e se o PortMidi falhar
ao abrir, o OpenJam tenta o mesmo aparelho pelo ALSA.

Entrada simulada (testes): `ScriptedInput([(t, nota, força), ...])` devolve os eventos no
instante certo do relógio da música.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional
from .i18n import tt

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


def rescan() -> list[str]:
    """Procura as portas de novo (instrumento ligado/desligado com o programa aberto): o
    PortMidi só vê aparelhos novos reiniciando. Feche as entradas abertas antes."""
    try:
        import pygame.midi as pm
        if pm.get_init():
            pm.quit()
        pm.init()
    except Exception:
        return []
    return list_ports()


# ------------------------------------------------- mapa das peças (bateria eletrônica)
# Algumas baterias mandam, numa zona, uma nota fora do General MIDI (ou o contrário do que
# se espera). A tela de teste (midi_screen) deixa "ensinar": bate no pad e escolhe a peça.
# Fica salvo por nome de porta: {"nota tocada": nota General MIDI}.
MAP_KEY = "midi_mapas"


def drum_map(port: str) -> dict[int, int]:
    from . import settings
    m = (settings.get(MAP_KEY) or {}).get(port) or {}
    return {int(k): int(v) for k, v in m.items()}


def save_drum_map(port: str, mapping: dict[int, int]) -> None:
    from . import settings
    allm = dict(settings.get(MAP_KEY) or {})
    if mapping:
        allm[port] = {str(k): int(v) for k, v in mapping.items()}
    else:
        allm.pop(port, None)
    settings.put(MAP_KEY, allm)


def _inputs() -> list[tuple[int, str]]:
    """(nº do PortMidi, nome único) de cada entrada. Aparelhos com o MESMO nome (ex.: dois
    "USB Composite Device" de chips Jieli — comum em baterias e fones baratos) ganham
    " #2", " #3"… para dar para escolher cada um."""
    pm = _pm()
    raw = []
    for i in range(pm.get_count()):
        _interf, nm, is_in, _o, _op = pm.get_device_info(i)
        name = nm.decode("utf-8", "replace") if isinstance(nm, bytes) else str(nm)
        if is_in and not name.lower().startswith("midi through"):   # eco do ALSA, não é aparelho
            raw.append((i, name))
    seen: dict[str, int] = {}
    out = []
    for i, nm in raw:
        seen[nm] = seen.get(nm, 0) + 1
        out.append((i, nm if seen[nm] == 1 else f"{nm} #{seen[nm]}"))
    return out


def list_ports() -> list[str]:
    """Nomes das portas de ENTRADA MIDI: as do PortMidi e, no Linux, as do ALSA que o
    PortMidi não mostrou."""
    try:
        pm_names = [nm for _i, nm in _inputs()]
    except Exception:
        pm_names = []
    extra = [r.label for r in raw_ports() if not r.covered_by(pm_names)]
    return pm_names + extra


# ------------------------------------------------------------- ALSA rawmidi (Linux)
@dataclass
class RawPort:
    card: int
    dev: int
    short: str          # nome curto do ALSA (ex.: "DDRUM", "CASIO USB-MIDI")
    long: str           # nome do aparelho (ex.: "AROMA DDRUM")

    @property
    def path(self) -> str:
        return f"/dev/snd/midiC{self.card}D{self.dev}"

    @property
    def label(self) -> str:
        return f"{self.long or self.short} (hw:{self.card},{self.dev})"

    def covered_by(self, pm_names: list[str]) -> bool:
        return any(n.startswith(self.short) for n in pm_names if self.short)

    def matches(self, name: str) -> bool:
        return name == self.label or (bool(self.short) and name.startswith(self.short))


def raw_ports(root: str = "/") -> list[RawPort]:
    """Aparelhos MIDI do ALSA (/dev/snd/midiC*D*), com o nome de /proc/asound."""
    import glob
    import os
    import re
    out = []
    longs = {}
    try:
        with open(os.path.join(root, "proc/asound/cards"), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        for i, ln in enumerate(lines):
            m = re.match(r"\s*(\d+)\s+\[", ln)
            if m and i + 1 < len(lines):
                longs[int(m.group(1))] = lines[i + 1].strip().split(" at ")[0].strip()
    except OSError:
        pass
    for p in sorted(glob.glob(os.path.join(root, "dev/snd/midiC*D*"))):
        m = re.search(r"midiC(\d+)D(\d+)$", p)
        if not m:
            continue
        c, d = int(m.group(1)), int(m.group(2))
        short = ""
        try:
            with open(os.path.join(root, f"proc/asound/card{c}/midi{d}"), encoding="utf-8",
                      errors="replace") as f:
                short = f.readline().strip()
            with open(os.path.join(root, f"proc/asound/card{c}/midi{d}"), encoding="utf-8",
                      errors="replace") as f:
                if "Input" not in f.read():          # só saída: não serve de entrada
                    continue
        except OSError:
            pass
        out.append(RawPort(c, d, short, longs.get(c, "")))
    return out


class MidiParser:
    """Bytes MIDI → MidiEvent (com "running status"; ignora tempo real e SysEx)."""

    def __init__(self):
        self.status = 0
        self.data: list[int] = []
        self.sysex = False

    def feed(self, data: bytes, t: float) -> list[MidiEvent]:
        out = []
        for b in data:
            if b >= 0xF8:                    # tempo real (clock, active sensing…)
                continue
            if b == 0xF0:                    # SysEx: ignora até o F7 (ou outro status)
                self.sysex, self.status = True, 0
                continue
            if self.sysex:
                if not b & 0x80:
                    continue
                self.sysex = False
                if b == 0xF7:
                    continue
            if b & 0x80:
                self.status, self.data = (b if b < 0xF0 else 0), []
                continue
            if not self.status:
                continue
            self.data.append(b)
            kind = self.status & 0xF0
            need = 1 if kind in (0xC0, 0xD0) else 2
            if len(self.data) < need:
                continue
            d = self.data; self.data = []
            if kind == 0x90 and d[1] > 0:
                out.append(MidiEvent(t, "on", d[0], d[1]))
            elif kind == 0x80 or (kind == 0x90 and d[1] == 0):
                out.append(MidiEvent(t, "off", d[0], 0))
            elif kind == 0xB0:
                out.append(MidiEvent(t, "cc", d[0], d[1]))
        return out


class RawMidiInput:
    """Entrada direto pelo ALSA rawmidi: uma thread lê os bytes assim que chegam (o
    instante de cada nota é o da leitura, em perf_counter)."""

    def __init__(self, port: RawPort, path: Optional[str] = None):
        import os
        import threading
        from collections import deque
        self.name = port.label
        self.level = 0.0
        self.computer = False
        self.note_map: dict[int, int] = {}
        self._fd = os.open(path or port.path, os.O_RDONLY | os.O_NONBLOCK)
        self._q: deque = deque()
        self._stop = threading.Event()
        self._parser = MidiParser()
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def _run(self):
        import os
        import select
        while not self._stop.is_set():
            try:
                r, _w, _x = select.select([self._fd], [], [], 0.2)
                if not r:
                    continue
                data = os.read(self._fd, 512)
            except (OSError, ValueError):
                break
            if not data:
                time.sleep(0.005)
                continue
            for e in self._parser.feed(data, time.perf_counter()):
                self._q.append(e)

    def start(self):
        pass

    def stop(self):
        import os
        self._stop.set()
        self._th.join(timeout=0.5)
        try:
            os.close(self._fd)
        except OSError:
            pass

    def poll(self) -> list[MidiEvent]:
        out = []
        while self._q:
            e = self._q.popleft()
            if e.kind in ("on", "off"):
                e.note = self.note_map.get(e.note, e.note)
            if e.kind == "on":
                self.level = e.vel / 127.0
            out.append(e)
        return out


def open_port(name: Optional[str]):
    """Abre uma entrada pelo nome da lista: PortMidi ou, no Linux, ALSA rawmidi (direto, ou
    como 2ª tentativa quando o PortMidi lista mas não abre)."""
    raws = raw_ports()
    if name:
        for r in raws:
            if name == r.label:
                return RawMidiInput(r)
    try:
        return MidiInput(name)
    except Exception as first:
        for r in raws:
            if name and r.matches(name):
                try:
                    return RawMidiInput(r)
                except OSError:
                    break
        if not name and raws:
            return RawMidiInput(raws[0])
        raise first


def _port_id(name: Optional[str]) -> Optional[int]:
    pm = _pm()
    ins = _inputs()
    if not ins:
        return None
    if not name:
        did = pm.get_default_input_id()
        return did if did >= 0 else ins[0][0]
    for i, nm in ins:
        if nm == name:
            return i
    low = name.lower()
    for i, nm in ins:
        if low in nm.lower():
            return i
    return None


def describe_devices() -> list[str]:
    """Todos os aparelhos que o PortMidi vê (entradas e saídas) e os do ALSA, para o
    diagnóstico."""
    raw = [f"ALSA     {r.label}   [{r.path}]" for r in raw_ports()]
    return _describe_pm() + raw


def _describe_pm() -> list[str]:
    try:
        pm = _pm()
        out = []
        for i in range(pm.get_count()):
            interf, nm, is_in, is_out, opened = pm.get_device_info(i)
            dec = lambda b: b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
            kind = "entrada" if is_in else (tt("saída") if is_out else "?")
            out.append(f"{i:2d}  {kind:7s}  {dec(nm)}   [{dec(interf)}]"
                       + ("   (aberta)" if opened else ""))
        return out
    except Exception as e:
        return [tt("PortMidi não iniciou: {0}", e)]


def open_hint(err: Exception) -> str:
    """Explicação provável para uma porta que não abre."""
    import sys
    txt = str(err)
    if sys.platform.startswith("win"):
        return (tt("No Windows, uma entrada MIDI só pode ser aberta por UM programa de cada "
                   "vez: feche o app da bateria, DAWs (Reaper, FL, Ableton…), o Melodics ou "
                   "outra janela do OpenJam e aperte F5. Se continuar, desligue e ligue o "
                   "cabo USB."))
    if sys.platform == "darwin":
        return tt("Feche outros programas que usam a bateria e aperte F5; se continuar, "
                  "reconecte o USB.")
    return (tt("No Linux, confira se a porta aparece em “aconnect -l” e se outro programa "
               "(DAW, a2jmidid, JACK) não a está segurando; aperte F5. ") + ("" if txt else ""))


class MidiInput:
    """Uma porta de entrada MIDI. `poll()` devolve os eventos novos (instante em perf_counter)."""

    def __init__(self, name: Optional[str] = None):
        pm = _pm()
        pid = _port_id(name)
        if pid is None:
            raise RuntimeError(tt("Porta MIDI não encontrada: {0}", name) if name
                               else tt("Nenhuma entrada MIDI ligada"))
        self.name = next((nm for i, nm in _inputs() if i == pid), name or "MIDI")
        self._pm = pm
        try:
            self._dev = pm.Input(pid, 1024)
        except Exception:
            # 2ª tentativa com o PortMidi reiniciado: solta qualquer porta que tenha ficado
            # presa neste processo (outra tela/música que não fechou direito)
            rescan()
            pm = self._pm = _pm()
            pid = _port_id(self.name)
            if pid is None:
                raise RuntimeError(tt("a porta “{0}” sumiu ao reiniciar o MIDI", self.name))
            self._dev = pm.Input(pid, 1024)
        self.level = 0.0          # força da última nota (0–1), para o medidor
        self.computer = False
        self.note_map: dict[int, int] = {}   # bateria: nota tocada → nota General MIDI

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
                    if kind in (0x80, 0x90):
                        d1 = self.note_map.get(d1, d1)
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
        inp = open_port(name)
        if instrument == "bateria":
            inp.note_map = drum_map(inp.name)
        return inp
    except Exception as e:
        print(f"Aviso: {e} — usando o teclado do computador")
        return ComputerKeys(instrument)

