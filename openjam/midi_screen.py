"""Tela "Dispositivos MIDI": encontrar e testar o teclado e a bateria eletrônica.

Aberta pelo menu (F8 com Teclado ou Bateria escolhidos) ou por `python -m openjam
--testar-midi`. À esquerda, os aparelhos encontrados (e o teclado do computador); à
direita, o teste ao vivo do aparelho destacado:

  Teclado   o teclado inteiro (88 teclas) acende o que você aperta, com a força; mostra a
            extensão que o seu teclado já mandou (a nota mais grave e a mais aguda) e o pedal.
  Bateria   o kit acende a peça que você bate; cada batida aparece com a nota MIDI, a peça
            reconhecida e a força. Notas sem peça aparecem em laranja — e dá para ENSINAR:
            A, bata no pad, e escolha a peça (1–9). O mapa fica salvo para aquele aparelho.

Teclas: ↑↓ aparelho · TAB teclado/bateria · ENTER usar este (salva) · F5 procurar de novo ·
S som do OpenJam · A ensinar uma peça (bateria) · DEL apaga o que foi ensinado · ESC voltar.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Optional

import pygame

from . import display
from . import drums as dr
from . import keyboard as kb
from .midi_in import (COMPUTER, ComputerKeys, drum_map, list_ports, open_port, rescan,
                      save_drum_map)
from .i18n import tt

BG = (18, 20, 28)
PANEL = (26, 29, 40)
LINE = (52, 58, 78)
TEXT = (225, 228, 240)
MUTED = (130, 136, 160)
ACCENT = (90, 150, 255)
HIT = (80, 220, 120)
WARN = (255, 150, 60)

# peças que se pode ensinar (tecla → nota General MIDI)
TEACH = [("1", "bumbo", 36), ("2", "caixa", 38), ("3", "chimbal", 42), ("4", "chimbal aberto", 46),
         ("5", "tom1", 48), ("6", "tom2", 45), ("7", "surdo", 43), ("8", "ataque", 49),
         ("9", "conducao", 51)]


def _name(note: int) -> str:
    return kb.NAMES[note % 12] + str(note // 12 - 1)


def _lane_label(lane: Optional[str]) -> str:
    if lane is None:
        return "?"
    return dr.LANE_SHORT[lane]


class MidiScreen:
    def __init__(self, instrument: str = "teclado", sr: int = 44100, engine=None):
        from . import settings
        self.instrument = instrument if instrument in ("teclado", "bateria") else "teclado"
        self.saved = settings.get("midi_porta")
        self.ports: list[str] = []
        self.sel = 0
        self.live = None              # entrada aberta do aparelho destacado
        self.live_name: Optional[str] = None
        self.error = ""
        self.log: deque = deque(maxlen=9)       # (texto, cor, instante)
        self.held: dict[int, int] = {}          # teclado: nota → força
        self.flash: dict = {}                   # bateria: peça → (instante, cor)
        self.seen_lo: Optional[int] = None
        self.seen_hi: Optional[int] = None
        self.count = 0
        self.pedal = False
        self.last_vel = 0
        self.teaching = False
        self.pending: Optional[int] = None      # nota esperando a peça (ensinar)
        self.sound = False
        self.engine = engine
        self.sr = sr
        self.message = ("", 0.0)
        self.refresh(first=True)

    # ------------------------------------------------------------- aparelhos
    def options(self) -> list[str]:
        return self.ports + [COMPUTER]

    def refresh(self, first: bool = False):
        self._close()
        self.ports = list_ports() if first else rescan()
        opts = self.options()
        if first and self.saved in opts:
            self.sel = opts.index(self.saved)
        self.sel = min(self.sel, len(opts) - 1)
        if not first:
            n = len(self.ports)
            self.notify(tt("1 aparelho MIDI encontrado") if n == 1 else
                        tt("{0} aparelhos MIDI encontrados", n) if n else tt("Nenhum aparelho MIDI "
                                                                       "encontrado"))

    def _close(self):
        if self.live is not None:
            self.live.stop()
        self.live, self.live_name = None, None

    def _open_selected(self):
        want = self.options()[self.sel]
        if want == self.live_name:
            return
        self._close()
        self.held.clear()
        self.seen_lo = self.seen_hi = None
        self.count = 0
        self.error = ""
        self.live_name = want
        if want == COMPUTER:
            self.live = ComputerKeys(self.instrument)
            return
        try:
            self.live = open_port(want)
        except Exception as e:
            from .midi_in import open_hint
            self.live = None
            detail = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
            self.error = tt("Não consegui abrir “{0}” ({1}).\n{2}", want, detail, open_hint(e))
            print("OpenJam MIDI:", self.error.replace("\n", " "))

    @property
    def mapping(self) -> dict[int, int]:
        name = self.live_name
        return drum_map(name) if name and name != COMPUTER else {}

    def notify(self, msg: str, secs: float = 3.0):
        self.message = (msg, time.perf_counter() + secs)

    # ------------------------------------------------------------- eventos
    def poll(self):
        if self.live is None:
            return
        now = time.perf_counter()
        mp = self.mapping if self.instrument == "bateria" else {}
        for e in self.live.poll():
            if e.kind == "cc":
                if e.note == 64:
                    self.pedal = e.vel >= 64
                    self.log.appendleft((tt("pedal de sustentação {0}", tt("apertado") if self.pedal else tt("solto")),
                                         MUTED, now))
                continue
            if e.kind == "off":
                self.held.pop(e.note, None)
                continue
            self.count += 1
            self.last_vel = e.vel
            self.seen_lo = e.note if self.seen_lo is None else min(self.seen_lo, e.note)
            self.seen_hi = e.note if self.seen_hi is None else max(self.seen_hi, e.note)
            if self.instrument == "bateria":
                self._drum_hit(e.note, e.vel, mp, now)
            else:
                self.held[e.note] = e.vel
                self.log.appendleft((tt("{0}   nota {1} · força {2}", _name(e.note), e.note, e.vel), TEXT, now))
                if self.sound and self.engine is not None:
                    self.engine.play_sfx(kb.key_sound(e.note, self.engine.sr, e.vel), 0.5)

    def _drum_hit(self, raw: int, vel: int, mp: dict, now: float):
        if self.teaching and self.pending is None:
            self.pending = raw
            self.notify(tt("Nota {0}: agora escolha a peça (1–9)", raw), 8)
        gm = mp.get(raw, raw)
        lane = dr.lane_of(gm)
        if lane is None:
            self.log.appendleft((tt("nota {0} → sem peça (A para ensinar) · força {1}", raw, vel), WARN, now))
            return
        taught = " (ensinada)" if raw in mp else ""
        self.log.appendleft((tt("nota {0} → {1}{2} · força {3}", raw, _lane_label(lane), taught, vel),
                             dr.LANE_COLOR[lane], now))
        self.flash[lane] = (now, HIT)
        if self.sound and self.engine is not None:
            self.engine.play_sfx(dr.piece_sound(lane, self.engine.sr, gm == dr.OPEN_HAT), 0.8)

    def teach(self, key_char: str) -> bool:
        """Escolheu a peça para a nota pendente."""
        item = next((t for t in TEACH if t[0] == key_char), None)
        if item is None or self.pending is None or self.live_name in (None, COMPUTER):
            return False
        m = self.mapping
        m[self.pending] = item[2]
        save_drum_map(self.live_name, m)
        lane = dr.lane_of(item[2])
        self.notify(tt("Nota {0} agora é {1}", self.pending, _lane_label(lane))
                    + (tt(" aberto") if item[2] == dr.OPEN_HAT else ""))
        self.pending = None
        self.teaching = False
        return True

    # ------------------------------------------------------------- teclas
    def handle(self, ev) -> Optional[str]:
        """Devolve "quit", "back" ou o nome escolhido (ENTER); None para continuar."""
        if ev.type == pygame.QUIT:
            return "quit"
        if isinstance(self.live, ComputerKeys) and self.live.handle(ev):
            return None                       # a tecla era do "instrumento"
        if ev.type != pygame.KEYDOWN:
            return None
        k = ev.key
        ch = (getattr(ev, "unicode", "") or "").lower()
        if self.pending is not None and ch in "123456789" and ch:
            self.teach(ch)
            return None
        if k == pygame.K_ESCAPE:
            if self.teaching:
                self.teaching, self.pending = False, None
                self.notify(tt("Ensinar: cancelado"))
                return None
            return "back"
        if k == pygame.K_UP:
            self.sel = (self.sel - 1) % len(self.options())
        elif k == pygame.K_DOWN:
            self.sel = (self.sel + 1) % len(self.options())
        elif k == pygame.K_TAB:
            self.instrument = "bateria" if self.instrument == "teclado" else "teclado"
            self.live_name = None                 # reabre (o teclado do computador muda de mapa)
            self.log.clear()
            self.teaching, self.pending = False, None
        elif k == pygame.K_F5:
            self.refresh()
            self.live_name = None             # tenta abrir de novo
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            from . import settings
            name = self.options()[self.sel]
            settings.put("midi_porta", name)
            self.saved = name
            return name
        elif k == pygame.K_s and (not isinstance(self.live, ComputerKeys) or ev.mod & pygame.KMOD_CTRL):
            self.sound = not self.sound
            self.notify(tt("Som do OpenJam: {0}", tt("ligado") if self.sound else tt("desligado")))
        elif k == pygame.K_a and self.instrument == "bateria" and not isinstance(self.live, ComputerKeys):
            if self.live is None:
                self.notify(tt("Escolha um aparelho MIDI para ensinar as peças"))
            else:
                self.teaching, self.pending = True, None
                self.notify(tt("Ensinar: bata no pad (ou pise no pedal) que quer mudar"), 8)
        elif k in (pygame.K_DELETE, pygame.K_BACKSPACE) and self.instrument == "bateria":
            if self.live_name not in (None, COMPUTER) and self.mapping:
                save_drum_map(self.live_name, {})
                self.notify(tt("Peças ensinadas apagadas: vale o General MIDI de novo"))
        return None

    # ------------------------------------------------------------- desenho
    def draw(self, s, fonts):
        big, mid, font, small = fonts
        W, H = s.get_size()
        s.fill(BG)
        s.blit(big.render(tt("Dispositivos MIDI"), True, TEXT), (40, 26))
        sub = (tt("Ligue o teclado ou a bateria eletrônica pelo USB (ou por uma interface "
                  "MIDI) e toque para testar"))
        s.blit(font.render(sub, True, MUTED), (42, 70))
        # abas teclado / bateria
        x = W - 40
        tabs = []
        for iid, label in (("bateria", tt("Bateria")), ("teclado", tt("Teclado"))):
            lab = mid.render(label, True, BG if self.instrument == iid else TEXT)
            r = pygame.Rect(0, 26, lab.get_width() + 36, 40)
            r.right = x
            pygame.draw.rect(s, (240, 192, 32) if self.instrument == iid else PANEL, r, border_radius=20)
            if self.instrument != iid:
                pygame.draw.rect(s, LINE, r, 1, border_radius=20)
            s.blit(lab, (r.left + 18, r.centery - lab.get_height() / 2))
            tabs.append(r)
            x = r.left - 10
        t = small.render("TAB", True, MUTED)
        s.blit(t, (x - t.get_width() - 4, 40))

        # aparelhos
        lst = pygame.Rect(40, 108, 340, H - 170)
        pygame.draw.rect(s, PANEL, lst, border_radius=14)
        s.blit(font.render(tt("Aparelhos"), True, MUTED), (lst.left + 16, lst.top + 12))
        y = lst.top + 40
        for i, o in enumerate(self.options()):
            r = pygame.Rect(lst.left + 10, y, lst.width - 20, 46)
            if i == self.sel:
                pygame.draw.rect(s, ACCENT, r, border_radius=12)
            name = o if len(o) <= 30 else o[:29] + "…"
            s.blit(font.render(name, True, TEXT), (r.left + 14, r.top + 6))
            tag = (tt("em uso") if o == self.saved else "") + \
                  (tt("  ·  teclas do computador") if o == COMPUTER else "")
            if tag:
                s.blit(small.render(tag.strip(" ·"), True, (220, 230, 255) if i == self.sel else MUTED),
                       (r.left + 14, r.top + 26))
            y += 52
        if not self.ports:
            msg = [tt("Nenhum aparelho MIDI encontrado."), "", tt("• Ligue o cabo USB do "
                                                              "instrumento"),
                   tt("  (ou da interface MIDI) e ligue-o;"), tt("• aperte F5 para procurar de "
                                                             "novo;"),
                   tt("• no Linux, confira se aparece em"), "  “aconnect -l”."]
            for k, line in enumerate(msg):
                s.blit(small.render(line, True, WARN if k == 0 else MUTED), (lst.left + 16, y + 10 + 20 * k))
        hint = tt("↑↓ aparelho  ·  ENTER usar este  ·  F5 procurar de novo")
        s.blit(small.render(hint, True, MUTED), (lst.left + 16, lst.bottom - 28))

        # teste ao vivo
        area = pygame.Rect(lst.right + 24, 108, W - lst.right - 64, H - 170)
        pygame.draw.rect(s, PANEL, area, border_radius=14)
        title = tt("Teste — toque o instrumento") if self.live is not None else tt("Teste")
        s.blit(font.render(title, True, MUTED), (area.left + 18, area.top + 12))
        if self.error:
            self._draw_error(s, area, fonts)
            return
        if self.instrument == "teclado":
            self._draw_keys(s, area, fonts)
        else:
            self._draw_drums(s, area, fonts)

        # rodapé
        foot = (tt("S som do OpenJam") + (" (Ctrl+S)" if isinstance(self.live, ComputerKeys) else "")
                + (tt("  ·  A ensinar uma peça  ·  DEL apagar o que foi ensinado")
                   if self.instrument == "bateria" else "")
                + tt("  ·  TAB teclado/bateria  ·  ESC voltar"))
        f = small.render(foot, True, MUTED)
        s.blit(f, (W / 2 - f.get_width() / 2, H - 34))
        text, until = self.message
        if text and time.perf_counter() < until:
            ts = font.render(text, True, TEXT)
            box = pygame.Rect(0, 0, ts.get_width() + 30, 36)
            box.midtop = (area.centerx, area.top + 8)
            pygame.draw.rect(s, (48, 54, 78), box, border_radius=18)
            s.blit(ts, (box.left + 15, box.top + 8))

    def _draw_error(self, s, area, fonts):
        """Porta que não abriu: a mensagem inteira (quebrada em linhas), a dica e a lista
        do que o PortMidi está vendo — para o diagnóstico."""
        from .midi_in import describe_devices
        _big, _mid, font, small = fonts
        y = area.top + 44
        for k, para in enumerate(self.error.split("\n")):
            words, line = para.split(), ""
            f = font if k == 0 else small
            col = WARN if k == 0 else TEXT
            for w in words:
                if f.size(line + " " + w)[0] > area.width - 40:
                    s.blit(f.render(line, True, col), (area.left + 18, y)); y += f.get_height() + 4
                    line = w
                else:
                    line = (line + " " + w).strip()
            if line:
                s.blit(f.render(line, True, col), (area.left + 18, y)); y += f.get_height() + 8
        y += 10
        s.blit(font.render(tt("O que o sistema está mostrando (F5 atualiza):"), True, MUTED),
               (area.left + 18, y))
        y += 26
        for line in describe_devices()[:14]:
            s.blit(small.render(line, True, MUTED), (area.left + 18, y)); y += 19

    def _draw_log(self, s, rect, fonts):
        _big, _mid, font, small = fonts
        now = time.perf_counter()
        y = rect.top
        for text, col, t in self.log:
            age = now - t
            c = col if age < 2 else tuple(int(v * 0.6) for v in col)
            s.blit(small.render(text, True, c), (rect.left, y))
            y += 19
            if y > rect.bottom - 18:
                break

    def _draw_keys(self, s, area, fonts):
        _big, mid, font, small = fonts
        lay = kb.KeyLayout(21, 108, area.left + 18, area.width - 36)
        top, kh = area.top + 60, 120
        for white in (True, False):
            for m in range(21, 109):
                if kb.is_white(m) != white:
                    continue
                x, w = lay.rect_x(m)
                h = kh if white else kh * 0.62
                r = pygame.Rect(round(x), top, max(2, round(w) - (1 if white else 0)), h)
                col = (236, 238, 244) if white else (30, 32, 40)
                if m in self.held:
                    v = self.held[m] / 127
                    col = tuple(int(HIT[i] * (0.55 + 0.45 * v)) for i in range(3))
                elif self.seen_lo is not None and not (self.seen_lo <= m <= self.seen_hi):
                    col = (196, 199, 210) if white else (40, 42, 52)
                pygame.draw.rect(s, col, r, border_radius=3)
                pygame.draw.rect(s, (60, 64, 80), r, 1, border_radius=3)
                if white and m % 12 == 0:
                    lab = small.render(tt("Dó{0}", m // 12 - 1), True, (90, 94, 110))
                    s.blit(lab, (r.centerx - lab.get_width() / 2, r.bottom - 18))
        y = top + kh + 22
        if self.held:
            names = "  ".join(_name(n) for n in sorted(self.held))
            s.blit(mid.render(names, True, HIT), (area.left + 18, y))
        else:
            s.blit(mid.render("—", True, MUTED), (area.left + 18, y))
        y += 44
        # força
        s.blit(small.render(tt("força da última nota: {0}", self.last_vel), True, MUTED), (area.left + 18, y))
        bar = pygame.Rect(area.left + 220, y + 3, 220, 10)
        pygame.draw.rect(s, LINE, bar, border_radius=5)
        pygame.draw.rect(s, HIT, (bar.left, bar.top, bar.width * self.last_vel / 127, bar.height),
                         border_radius=5)
        y += 26
        if self.seen_lo is not None:
            n = self.seen_hi - self.seen_lo + 1
            ext = tt("extensão tocada até agora: {0} a {1} ({2} teclas)", _name(self.seen_lo), _name(self.seen_hi), n)
        else:
            ext = tt("extensão: toque a tecla mais grave e a mais aguda do seu teclado")
        s.blit(small.render(ext, True, MUTED), (area.left + 18, y))
        y += 22
        s.blit(small.render(tt("pedal de sustentação: {0}   ·   notas recebidas: {1}", tt("apertado") if self.pedal else tt("solto"), self.count), True, MUTED), (area.left + 18, y))
        y += 34
        s.blit(font.render(tt("Mensagens"), True, MUTED), (area.left + 18, y))
        self._draw_log(s, pygame.Rect(area.left + 18, y + 26, area.width - 36, area.bottom - y - 40), fonts)
        if isinstance(self.live, ComputerKeys):
            tip = tt("Teclado do computador: A W S E D F T G Y H U J K…  ·  Z/X oitava "
                      "(Dó{0})", self.live.base // 12 - 1)
            s.blit(small.render(tip, True, MUTED), (area.left + 18, area.bottom - 26))

    def _draw_drums(self, s, area, fonts):
        _big, mid, font, small = fonts
        now = time.perf_counter()
        kit = pygame.Rect(area.left + 10, area.top + 44, int(area.width * 0.58), int(area.height * 0.62))
        dr.draw_kit(s, kit, self.flash, now)
        # legenda / ensinar
        lx = kit.right + 16
        y = area.top + 48
        if self.teaching:
            s.blit(font.render(tt("Ensinar uma peça"), True, (240, 192, 32)), (lx, y))
            y += 26
            if self.pending is None:
                s.blit(small.render(tt("Bata no pad que quer mudar…"), True, TEXT), (lx, y))
            else:
                s.blit(small.render(tt("Nota {0}: qual peça é?", self.pending), True, TEXT), (lx, y))
            y += 26
            for key, lane, gm in TEACH:
                ln = dr.lane_of(gm)
                lab = f"{key}  {_lane_label(ln)}" + (tt(" aberto") if gm == dr.OPEN_HAT else "")
                s.blit(small.render(lab, True, dr.LANE_COLOR[ln]), (lx, y))
                y += 19
        else:
            s.blit(font.render(tt("Peças"), True, MUTED), (lx, y))
            y += 26
            for lane in dr.LANE_IDS:
                dr.draw_icon(s, lane, lx + 12, y + 9, 13, dr.LANE_COLOR[lane])
                fl = self.flash.get(lane)
                lit = fl is not None and now - fl[0] < 0.3
                s.blit(small.render(_lane_label(lane), True, HIT if lit else dr.LANE_COLOR[lane]),
                       (lx + 30, y + 1))
                y += 24
            mp = self.mapping
            if mp:
                y += 6
                s.blit(small.render(tt("ensinadas:") + " " + ", ".join(
                    f"{k}→{_lane_label(dr.lane_of(v))}" for k, v in sorted(mp.items()))[:60],
                    True, MUTED), (lx, y))
        y = kit.bottom + 8
        s.blit(small.render(tt("batidas recebidas: {0}   ·   força da última: {1}", self.count, self.last_vel),
                            True, MUTED), (area.left + 18, y))
        y += 26
        s.blit(font.render(tt("Mensagens"), True, MUTED), (area.left + 18, y))
        self._draw_log(s, pygame.Rect(area.left + 18, y + 26, area.width - 36, area.bottom - y - 40), fonts)
        if isinstance(self.live, ComputerKeys):
            tip = tt("Teclado do computador: Z bumbo · X caixa · C chimbal · J K L tons · U "
                     "I pratos")
            s.blit(small.render(tip, True, MUTED), (area.left + 18, area.bottom - 26))


def _fonts():
    f = pygame.font.match_font("dejavusans,arial,liberationsans,helvetica")
    return (pygame.font.Font(f, 30), pygame.font.Font(f, 22), pygame.font.Font(f, 16),
            pygame.font.Font(f, 13))


def run_midi_screen(screen=None, instrument: str = "teclado", engine=None):
    """Laço da tela. Devolve o aparelho escolhido (ENTER), None (ESC) ou "quit"."""
    standalone = screen is None
    if standalone:
        pygame.init()
        from .app import H, W, set_window_icon
        set_window_icon()
        screen = display.open_window()
    pygame.display.set_caption(tt("OpenJam — dispositivos MIDI"))
    ms = MidiScreen(instrument, engine=engine)
    fonts = _fonts()
    clock = pygame.time.Clock()
    try:
        while True:
            ms._open_selected()
            for ev in display.events():
                r = ms.handle(ev)
                if r is not None:
                    return None if r == "back" else r
            ms.poll()
            ms.draw(screen, fonts)
            pygame.display.flip()
            clock.tick(60)
    finally:
        ms._close()
        if standalone:
            pygame.quit()
