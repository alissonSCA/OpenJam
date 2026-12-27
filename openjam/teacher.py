"""Modo Professor: a tela inicial do professor e as telas de entregas, turma e equipamento.

Abre pelo botão "Modo Professor" da tela "Quem vai estudar?" (tecla P), por
`python -m openjam --professor` ou pelo atalho "OpenJam Professor". É o mesmo programa e os
mesmos dados: só junta num lugar o que o professor usa.

  1 Preparar música   sync_tool.py          4 Minha turma          class_screen.py
  2 Criar atividade   activity_editor.py    5 Equipamento          mic_test.py e telas do menu
  3 Entregas          InboxScreen (aqui)    6 Ferramentas de aula  classroom.py
  7 Editar partitura  score_editor.py

O PIN (opcional) só evita que o aluno entre por curiosidade: os dados do OpenJam ficam abertos
no computador, como os perfis, que não têm senha.
"""
from __future__ import annotations

import datetime
import hashlib
import os
import shutil
from typing import Callable, Optional

import pygame

from . import activities as A
from . import settings, ui
from .app import BG, MUTED, TEXT, H, W
from .class_screen import ClassScreen
from .i18n import LANGUAGES, date_short, language, next_language, set_language, tt
from .library import INSTRUMENTS
from .store import Store, data_dir, fmt_code, fmt_minutes

PIN_KEY = "professor_pin"


# ----------------------------------------------------------------- PIN
def _hash(pin: str) -> str:
    return hashlib.sha256(("openjam:" + pin).encode()).hexdigest()


def pin_set() -> bool:
    return bool(settings.get(PIN_KEY))


def set_pin(pin: str) -> None:
    settings.put(PIN_KEY, _hash(pin) if pin else None)


def check_pin(pin: str) -> bool:
    return _hash(pin) == settings.get(PIN_KEY)


class PinScreen(ui.Screen):
    """Pede o PIN (mode "entrar") ou cria um novo ("criar"). Devolve "ok" ou "voltar"."""

    def __init__(self, mode: str = "entrar"):
        super().__init__()
        self.caption = tt("OpenJam — Modo Professor")
        self.mode = mode
        self.pin = ""
        self.wrong = False

    def type(self, d: str):
        self.wrong = False
        self.pin = (self.pin + d)[:4]
        if len(self.pin) < 4:
            return None
        if self.mode == "criar":
            set_pin(self.pin)
            return "ok"
        if check_pin(self.pin):
            return "ok"
        self.pin, self.wrong = "", True
        return None

    def handle_event(self, ev):
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.key == pygame.K_BACKSPACE:
                self.pin = self.pin[:-1]
        elif ev.type == pygame.TEXTINPUT and ev.text.isascii() and ev.text.isdigit():
            return self.type(ev.text)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what == "voltar":
                return what
            if what == "apagar":
                self.pin = self.pin[:-1]
            elif isinstance(what, tuple):
                return self.type(what[1])
        return None

    def draw(self, s):
        s.fill(BG)
        ui.logo(s)
        self.back_button(s)
        title = tt("Escolha um PIN de 4 números") if self.mode == "criar" else tt("PIN do professor")
        ui.text(s, title, (W / 2, 130), 28, bold=True, align="center")
        for i in range(4):
            c = (int(W / 2 - 75 + 50 * i), 210)
            pygame.draw.circle(s, ui.JAM if i < len(self.pin) else ui.LINE, c, 13,
                               0 if i < len(self.pin) else 3)
        if self.wrong:
            ui.text(s, tt("PIN errado, tente de novo"), (W / 2, 240), 15, ui.RED, align="center")
        for i, d in enumerate(["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "⌫"]):
            if d:
                r = (W / 2 - 138 + 96 * (i % 3), 280 + 76 * (i // 3), 84, 64)
                ui.button(s, self.hits, r, d, "apagar" if d == "⌫" else ("d", d), size=24)
        if self.mode == "entrar":
            ui.text(s, tt("Esqueceu? Apague a linha “professor_pin” em {0}", settings.path()),
                    (W / 2, H - 40), 12, MUTED, align="center", width=W - 80)


# ------------------------------------------------------------- entregas
def inbox_dir() -> str:
    return os.path.join(data_dir(), "entregas")


def receive_file(path: str, store: Store):
    """`activities.receive` + guarda o arquivo: um por aluno e computador (a entrega nova
    substitui a anterior, como na prática). É dele que saem os detalhes e a planilha."""
    p, msg = A.receive(path, store)
    d = A.read_report_file(path)
    os.makedirs(inbox_dir(), exist_ok=True)
    dest = os.path.join(inbox_dir(), f"{p.code}-{str(d.get('maquina', ''))[:8]}.html")
    if os.path.abspath(path) != os.path.abspath(dest):
        shutil.copyfile(path, dest)
    return p, msg


def kept_reports(code: str) -> list[dict]:
    """As entregas guardadas de um aluno, a mais nova primeiro."""
    out = []
    if code and os.path.isdir(inbox_dir()):
        for n in os.listdir(inbox_dir()):
            if n.startswith(code + "-"):
                d = A.read_report_file(os.path.join(inbox_dir(), n))
                if d:
                    out.append(d)
    return sorted(out, key=lambda d: str(d.get("gerado_em")), reverse=True)


class InboxScreen(ui.Screen):
    def __init__(self, store: Store):
        super().__init__()
        self.caption = tt("OpenJam — entregas")
        self.store = store
        self.sel: Optional[int] = None
        self.scroll = 0
        self.reload()

    def reload(self, select: Optional[int] = None):
        rows = self.store.profiles()
        self.rows = sorted(rows, key=lambda p: (-(p.prefs or {}).get("recebido_em", 0), p.name.lower()))
        if select is not None:
            self.sel = select
        elif self.sel is None and self.rows:
            self.sel = self.rows[0].id
        self.reports = {p.id: kept_reports(p.code) for p in self.rows}

    def add_paths(self, paths: list[str]):
        good, bad, last, msg = 0, [], None, ""
        for path in paths:
            for f in A._report_files(path) if os.path.isdir(path) else [path]:
                try:
                    p, msg = receive_file(f, self.store)
                    good, last = good + 1, p.id
                except (A.ActivityError, OSError) as e:
                    bad.append(f"{os.path.basename(f)}: {e}")
        self.reload(last)
        if bad:
            self.notify("\n".join(bad[:3]), 9, ui.AMBER)
        elif good == 1:
            self.notify(msg, 6, ui.GREEN)
        elif good:
            self.notify(tt("{0} entregas recebidas", good), 6, ui.GREEN)

    def export_csv(self):
        folder = A._docs_dir()
        try:
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f"{tt('turma')}-{datetime.date.today().isoformat()}.csv")
            A.summarize_reports(inbox_dir(), path)
        except OSError as e:
            self.notify(tt("Não consegui gravar: {0}", e), 6, ui.AMBER)
            return
        self.notify(tt("Planilha salva em {0}", path), 7, ui.GREEN)

    def handle_event(self, ev):
        if ev.type == getattr(pygame, "DROPFILE", -1):
            self.add_paths([ev.file])
        elif ev.type == pygame.MOUSEWHEEL:
            self.scroll = max(0, min(self.scroll - ev.y, max(0, len(self.rows) - 9)))
        elif ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.key in (pygame.K_UP, pygame.K_DOWN) and self.rows:
                ids = [p.id for p in self.rows]
                i = ids.index(self.sel) if self.sel in ids else 0
                i = max(0, min(len(ids) - 1, i + (1 if ev.key == pygame.K_DOWN else -1)))
                self.sel = ids[i]
                self.scroll = max(min(self.scroll, i), i - 8)
            elif ev.key == pygame.K_o:
                self.pick()
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what == "voltar":
                return what
            if what == "abrir":
                self.pick()
            elif what == "planilha":
                self.export_csv()
            elif isinstance(what, tuple):
                self.sel = what[1]
        return None

    def pick(self):
        path = ui.ask_file(self, tt("Entrega do aluno"), (".html", ".htm"))
        if path:
            self.add_paths([path])

    def draw(self, s):
        from .profile_screen import draw_profile_avatar
        s.fill(BG)
        ui.header(s, tt("Entregas"), tt("Arraste para a janela o arquivo que o aluno mandou."))
        self.back_button(s)
        lab = tt("Abrir entrega…")
        w = ui.button_width(lab, "O")
        ui.button(s, self.hits, (40, 104, w, 38), lab, "abrir", "O", primary=True)
        have = any(self.reports.values())
        lab = tt("Exportar planilha")
        ui.button(s, self.hits, (52 + w, 104, ui.button_width(lab), 38), lab, "planilha", enabled=have)
        # alunos
        x, y, lw = 40, 164, 520
        if not self.rows:
            ui.paragraph(s, tt("Nenhum aluno ainda. Crie os alunos em “Minha turma” e passe o código "
                               "de cada um."), (x, y), lw, 16)
        monday = datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday())
        for p in self.rows[self.scroll:self.scroll + 9]:
            r = pygame.Rect(x, y, lw, 50)
            sel = p.id == self.sel
            pygame.draw.rect(s, ui.PANEL_HI if sel else ui.PANEL, r, border_radius=12)
            if sel:
                pygame.draw.rect(s, ui.JAM, r, 2, border_radius=12)
            draw_profile_avatar(s, self.store, p, (r.left + 32, r.centery), 38, ui.font(14, True), ring=False)
            ui.text(s, p.name, (r.left + 64, r.top + 6), 16, bold=True, width=230)
            ui.text(s, fmt_code(p.code), (r.left + 64, r.top + 28), 12, MUTED)
            when = (p.prefs or {}).get("recebido_em")
            if when:
                d = datetime.datetime.fromtimestamp(when)
                fresh = d.date() >= monday
                ui.text(s, tt("recebida em {0}", date_short(d)), (r.right - 16, r.top + 6), 14,
                        ui.GREEN if fresh else ui.AMBER, align="right")
                ui.text(s, tt("{0} esta semana", fmt_minutes(self.store.week_seconds(p.id))),
                        (r.right - 16, r.top + 27), 12, MUTED, align="right")
            else:
                ui.text(s, tt("nenhuma entrega"), (r.right - 16, r.centery - 9), 14, MUTED, align="right")
            self.hits.add(r, ("aluno", p.id))
            y += 56
        self._draw_details(s, pygame.Rect(590, 104, W - 40 - 590, H - 104 - 40))
        self.draw_message(s)

    def _draw_details(self, s, box):
        pygame.draw.rect(s, ui.PANEL, box, border_radius=16)
        p = next((q for q in self.rows if q.id == self.sel), None)
        if p is None:
            return
        x, w, y = box.left + 26, box.width - 52, box.top + 20
        ui.text(s, p.name, (x, y), 24, bold=True, width=w)
        st = self.store.streak(p.id)
        y += 38
        ui.text(s, tt("{0} de prática esta semana  ·  sequência de {1} dia(s)",
                      fmt_minutes(self.store.week_seconds(p.id)), st.days), (x, y), 14, MUTED, width=w)
        y += 34
        reps = self.reports.get(p.id) or []
        if not reps:
            ui.paragraph(s, tt("Quando este aluno mandar a entrega, as atividades e as notas dele aparecem "
                               "aqui."), (x, y), w, 15)
            return
        for a in reps[0].get("atividades", []):
            if y > box.bottom - 60:
                break
            done, tot = a.get("concluidos", 0), a.get("total", 0)
            ui.text(s, tt("{0} de {1}", done, tot), (x + w, y + 2), 14,
                    ui.GREEN if tot and done == tot else MUTED, align="right")
            ui.text(s, a.get("atividade") or "?", (x, y), 17, bold=True, width=w - 90)
            y += 28
            for it in a.get("itens", []):
                if y > box.bottom - 30:
                    break
                ok = it.get("concluido")
                ui.text(s, "✔" if ok else "·", (x + 8, y), 15, ui.GREEN if ok else MUTED, bold=True,
                        align="center")
                if it.get("tipo") in ("video", "pdf", "html"):
                    res = tt("visto") if it.get("visto_em") else tt("não visto")
                elif it.get("melhor_nota") is None:
                    res = tt("sem resultado")
                elif it.get("treino"):
                    res = A.drill_result(it)
                else:
                    res = tt("nota {0}  ·  meta {1}", it["melhor_nota"], it.get("meta"))
                rr = ui.text(s, res, (x + w, y + 1), 13, ui.GREEN if ok else ui.AMBER if
                             it.get("melhor_nota") is not None else MUTED, align="right")
                ui.text(s, it.get("titulo") or "", (x + 24, y), 14, width=rr.left - x - 40)
                y += 24
            y += 14


# ---------------------------------------------------------------- turma
class TeacherClass(ui.Screen):
    """A tela Turma com o que o professor faz nela: criar e editar alunos (e ver o código)."""

    def __init__(self, store: Store):
        super().__init__()
        self.caption = tt("OpenJam — minha turma")
        self.store = store
        self.fonts = {"mid": ui.font(24), "name": ui.font(19, True), "small": ui.font(13),
                      "tiny": ui.font(11), "body": ui.font(16), "big": ui.font(40, True)}
        self.table = ClassScreen(store, self.fonts, teacher=True)
        self.editor = None
        self._swallow = False

    def edit(self, profile=None):
        from .avatar_editor import ProfileEditor
        self.editor = ProfileEditor(self.store, profile)

    def handle_event(self, ev):
        if self.editor is not None:
            if self._swallow and ev.type == pygame.TEXTINPUT:
                self._swallow = False               # o "N" que abriu o editor
                return None
            got = self.editor.handle_event(ev)
            if got == "cancelar":
                self.editor = None
            elif got is not None:
                new = self.editor.profile is None
                self.editor = None
                p = self.store.profile(got.id)
                self.notify(tt("{0} entrou na turma. Código: {1}", p.name, fmt_code(p.code)) if new
                            else tt("Aluno salvo"), 8 if new else 3, ui.GREEN)
            return None
        if ev.type == getattr(pygame, "DROPFILE", -1):
            try:
                self.notify(receive_file(ev.file, self.store)[1], 6, ui.GREEN)
            except (A.ActivityError, OSError) as e:
                self.notify(str(e), 8, ui.AMBER)
            return None
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_n:
            self._swallow = True
            self.edit()
            return None
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if what == "voltar":
                return what
            if what == "novo":
                self.edit()
                return None
            for r, p in self.table.row_rects:
                if r.collidepoint(ev.pos):
                    self.edit(p)
                    return None
        return "voltar" if self.table.handle_event(ev) == "fechar" else None

    def draw(self, s):
        self.table.draw(s)
        if self.editor is not None:
            self.editor.draw(s, self.fonts)
        else:
            self.back_button(s)
            lab = tt("Novo aluno")
            w = ui.button_width(lab, "N")
            ui.button(s, self.hits, (W - 52 - ui.button_width(tt("Voltar"), "ESC") - w, 28, w, 38), lab, "novo", "N", primary=True)
        self.draw_message(s)


# ---------------------------------------------------------- equipamento
class GearScreen(ui.Screen):
    """Tudo de ligar e conferir o som, por instrumento. Devolve a ação para quem abriu."""

    def __init__(self, instrument: str = "voz"):
        super().__init__()
        self.caption = tt("OpenJam — equipamento")
        self.instrument = instrument
        self.sel = 0

    def rows(self) -> list[tuple[str, str, str, str]]:
        """[(ação, título, situação, explicação)] para o instrumento escolhido."""
        from .input_screen import short_label
        midi = self.instrument in ("teclado", "bateria")
        out = []
        if midi:
            out.append(("midi", tt("Dispositivos MIDI"), str(settings.get("midi_porta") or
                                                             tt("a 1ª porta MIDI")),
                        tt("Encontrar o teclado ou a bateria, testar e ensinar as peças.")))
        else:
            out.append(("entrada", tt("Entrada de áudio"), short_label(),
                        tt("Escolher a interface ou o microfone e o canal, com medidor de nível.")))
            lat = settings.get(settings.latency_key(self.instrument))
            out.append(("calibrar", tt("Latência"), f"{int(lat)} ms" if lat is not None else
                        tt("não calibrada"),
                        tt("Medir o atraso do som, para a nota do aluno contar na hora certa.")))
        if self.instrument == "voz":
            out.append(("microfone", tt("Testar o microfone"), "",
                        tt("Em menos de 20 segundos, diz se o som está bom e o que ajustar.")))
        if self.instrument in ("guitarra", "baixo"):
            out.append(("afinador", tt("Afinador"), "", tt("Afinar antes da aula, corda por corda.")))
        return out

    def handle_event(self, ev):
        rows = self.rows()
        if ev.type == pygame.KEYDOWN:
            ids = [i[0] for i in INSTRUMENTS]
            i = ids.index(self.instrument)
            if ev.key == pygame.K_ESCAPE:
                return "voltar"
            if ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
                self.instrument = ids[(i + (1 if ev.key == pygame.K_RIGHT else -1)) % len(ids)]
                self.sel = 0
            elif ev.key in (pygame.K_UP, pygame.K_DOWN):
                self.sel = (self.sel + (1 if ev.key == pygame.K_DOWN else -1)) % len(rows)
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return rows[min(self.sel, len(rows) - 1)][0]
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if isinstance(what, tuple):
                self.instrument, self.sel = what[1], 0
            elif what:
                return what
        return None

    def draw(self, s):
        s.fill(BG)
        ui.header(s, tt("Equipamento"), tt("Confira antes da aula: cada instrumento usa um caminho diferente."))
        self.back_button(s)
        ui.chips(s, self.hits, 40, 112, [i[:2] for i in INSTRUMENTS], self.instrument, "inst", size=16, h=40)
        y = 186
        for i, (act, title, state, why) in enumerate(self.rows()):
            r = pygame.Rect(40, y, W - 80, 104)
            on = i == self.sel or r.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(s, ui.PANEL_HI if on else ui.PANEL, r, border_radius=16)
            if i == self.sel:
                pygame.draw.rect(s, ui.JAM, r, 2, border_radius=16)
            ui.text(s, title, (r.left + 28, r.top + 20), 21, bold=True)
            ui.text(s, why, (r.left + 28, r.top + 58), 15, MUTED, width=700)
            self.hits.add(r, act)
            lab = tt("Abrir")
            w = ui.button_width(lab)
            ui.button(s, self.hits, (r.right - 28 - w, r.centery - 20, w, 40), lab, act)
            if state:
                ui.text(s, state, (r.right - 48 - w, r.centery - 11), 16, ui.JAM, align="right", width=300)
            y += 118
        ui.text(s, tt("← → instrumento  ·  ↑↓ escolher  ·  ENTER abrir"), (W / 2, H - 34), 13, MUTED,
                align="center")
        self.draw_message(s)


# --------------------------------------------------------- tela inicial
CARD_COLORS = [(150, 120, 255), (250, 200, 70), (90, 210, 120), (120, 200, 255), (255, 150, 60),
               (255, 110, 170), (90, 220, 210)]


def _icon(s, name: str, c, col):
    """Desenhos simples dos cartões (56 px)."""
    x, y = c
    line, circle, rect = pygame.draw.line, pygame.draw.circle, pygame.draw.rect
    if name == "musica":                       # duas ondas e a linha que as alinha
        for k, h in enumerate((10, 22, 34, 18, 28, 12)):
            rect(s, col, (x - 24 + k * 9, y - h / 2, 5, h), border_radius=2)
        line(s, TEXT, (x + 3, y - 27), (x + 3, y + 27), 2)
    elif name == "atividade":                  # lista com ✔ e um +
        for k in range(3):
            yy = y - 17 + k * 17
            circle(s, col, (x - 18, yy), 5)
            line(s, col, (x - 7, yy), (x + (22 if k < 2 else 8), yy), 4)
        line(s, TEXT, (x + 21, y + 9), (x + 21, y + 25), 4)
        line(s, TEXT, (x + 13, y + 17), (x + 29, y + 17), 4)
    elif name == "entregas":                   # caixa de entrada
        pygame.draw.lines(s, col, False, [(x - 24, y + 4), (x - 24, y + 23), (x + 24, y + 23),
                                          (x + 24, y + 4)], 5)
        line(s, TEXT, (x, y - 26), (x, y + 6), 4)
        pygame.draw.polygon(s, TEXT, [(x - 10, y), (x + 10, y), (x, y + 13)])
    elif name == "turma":
        for dx, dy, r in ((-18, 2, 7), (18, 2, 7), (0, -9, 9)):
            circle(s, col, (x + dx, y + dy), r)
            rect(s, col, (x + dx - r - 3, y + dy + r + 3, 2 * r + 6, 14 if r == 7 else 22),
                 border_top_left_radius=9, border_top_right_radius=9)
    elif name == "equipamento":                # microfone
        rect(s, col, (x - 9, y - 27, 18, 32), border_radius=9)
        pygame.draw.arc(s, TEXT, (x - 17, y - 21, 34, 34), 3.24, 6.18, 3)
        line(s, TEXT, (x, y + 13), (x, y + 24), 3)
        line(s, TEXT, (x - 10, y + 25), (x + 10, y + 25), 3)
    elif name == "partitura":                  # cordas com duas notas e um lápis
        for i in range(4):
            line(s, TEXT, (x - 26, y - 18 + 12 * i), (x + 26, y - 18 + 12 * i), 2)
        circle(s, col, (x - 14, y + 6), 8)
        circle(s, col, (x + 4, y - 6), 8)
        pygame.draw.polygon(s, col, [(x + 12, y + 24), (x + 15, y + 13), (x + 30, y - 4), (x + 37, y + 3), (x + 22, y + 21)])
    else:                                      # metrônomo
        pygame.draw.polygon(s, col, [(x - 11, y - 26), (x + 11, y - 26), (x + 22, y + 25), (x - 22, y + 25)], 4)
        line(s, TEXT, (x, y + 17), (x + 17, y - 21), 4)
        circle(s, TEXT, (x + 11, y - 8), 5)


class TeacherHome(ui.Screen):
    def __init__(self, store: Store, direct: bool = False):
        super().__init__()
        self.caption = tt("OpenJam — Modo Professor")
        self.store = store
        self.direct = direct                 # aberto pelo atalho do professor: ESC fecha
        self.sel = 0

    def cards(self) -> list[tuple[str, str, str, str]]:
        """[(ação, título, para que serve, situação)]"""
        ps = self.store.profiles()
        monday = datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday())
        fresh = sum(1 for p in ps if (p.prefs or {}).get("recebido_em") and datetime.date.fromtimestamp(
            p.prefs["recebido_em"]) >= monday)
        n = len(ps)
        return [
            ("musica", tt("Preparar música"),
             tt("Junte faixas, partitura e letra num arquivo só, no tempo da gravação."), ""),
            ("atividade", tt("Criar atividade"),
             tt("Monte o roteiro da semana com exercícios, músicas, PDFs e vídeos."), ""),
            ("entregas", tt("Entregas"), tt("Receba o que os alunos praticaram em casa e veja as notas."),
             tt("{0} de {1} esta semana", fresh, n) if n else ""),
            ("turma", tt("Minha turma"), tt("Alunos, códigos e o ranking de minutos de prática."),
             tt("1 aluno") if n == 1 else tt("{0} alunos", n)),
            ("equipamento", tt("Equipamento"), tt("Entrada, latência, MIDI e teste do microfone."), ""),
            ("aula", tt("Ferramentas de aula"), tt("Metrônomo, bases para tocar junto, treino de acordes e afinador."), ""),
            ("partitura", tt("Editar partitura"),
             tt("Escreva ou corrija as notas de cada instrumento e ajuste a afinação."), ""),
        ]

    def handle_event(self, ev):
        if ev.type == pygame.KEYDOWN:
            k = ev.key
            if k == pygame.K_ESCAPE:
                return "quit" if self.direct else "voltar"
            if k == pygame.K_a:
                return "voltar"
            if k == pygame.K_F9:
                self.set_lang(next_language())
            elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
                d = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1, pygame.K_UP: -4, pygame.K_DOWN: 4}[k]
                if 0 <= self.sel + d < len(self.cards()):
                    self.sel += d
            elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return self.cards()[self.sel][0]
            elif pygame.K_1 <= k <= pygame.K_7:
                return self.cards()[k - pygame.K_1][0]
        elif ev.type == getattr(pygame, "DROPFILE", -1):
            return ("arquivo", ev.file)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            what = self.hits.at(ev.pos)
            if isinstance(what, tuple) and what[0] == "idioma":
                self.set_lang(what[1])
            elif what:
                return what
        return None

    def set_lang(self, code: str):
        set_language(code)
        self.caption = tt("OpenJam — Modo Professor")
        pygame.display.set_caption(self.caption)

    def draw(self, s):
        s.fill(BG)
        x = ui.logo(s)
        f = ui.font(15, True)
        lab = tt("Professor")
        b = pygame.Rect(x + 18, 36, f.size(lab)[0] + 28, 28)
        pygame.draw.rect(s, ui.JAM, b, border_radius=14)
        ui.text(s, lab, (b.centerx, b.top + 5), 15, (24, 22, 10), bold=True, align="center")
        back = tt("Tela dos alunos")
        kk = "A" if self.direct else "ESC"
        w = ui.button_width(back, kk)
        ui.button(s, self.hits, (W - 40 - w, 30, w, 38), back, "voltar", kk)
        language_pills(s, self.hits, W - 60 - w, 34)
        ui.text(s, tt("O que vamos fazer hoje?"), (40, 106), 30, bold=True)
        cw, ch, gap = (W - 80 - 3 * 18) / 4, 214, 18
        for i, (act, title, why, state) in enumerate(self.cards()):
            r = pygame.Rect(40 + (i % 4) * (cw + gap), 170 + (i // 4) * (ch + gap), cw, ch)
            on = i == self.sel
            if r.collidepoint(pygame.mouse.get_pos()):
                on = True
            pygame.draw.rect(s, ui.PANEL_HI if on else ui.PANEL, r, border_radius=18)
            if i == self.sel:
                pygame.draw.rect(s, ui.JAM, r, 2, border_radius=18)
            _icon(s, act, (r.left + 54, r.top + 56), CARD_COLORS[i])
            ui.text(s, str(i + 1), (r.right - 22, r.top + 16), 14, MUTED, align="right")
            if state:
                ui.text(s, state, (r.right - 22, r.top + 48), 15, CARD_COLORS[i], bold=True, align="right")
            ui.text(s, title, (r.left + 26, r.top + 106), 22, bold=True, width=r.width - 50)
            ui.paragraph(s, why, (r.left + 26, r.top + 142), r.width - 48, 14, lines=3)
            self.hits.add(r, act)
        lab = tt("PIN: ligado") if pin_set() else tt("Proteger com PIN")
        wp = ui.button_width(lab, size=13)
        ui.button(s, self.hits, (40, H - 48, wp, 30), lab, "pin", size=13)
        ui.text(s, tt("1–7 abrir  ·  F11 tela cheia/janela") + (tt("  ·  ESC fechar") if self.direct else ""),
                (W - 40, H - 41), 13, MUTED, align="right")
        self.draw_message(s, H - 60)


def language_pills(s, hits: ui.Hits, right: float, y: float) -> pygame.Rect:
    """PT | EN | ES, encostado à direita em `right`."""
    w, h = 40, 30
    box = pygame.Rect(right - 3 * w - 8, y, 3 * w + 8, h)
    pygame.draw.rect(s, (30, 33, 46), box, border_radius=15)
    pygame.draw.rect(s, ui.LINE, box, 1, border_radius=15)
    for i, (code, _name, short) in enumerate(LANGUAGES):
        r = pygame.Rect(box.left + 4 + i * w, y + 3, w, h - 6)
        on = code == language()
        if on:
            pygame.draw.rect(s, ui.JAM, r, border_radius=12)
        ui.text(s, short, (r.centerx, r.top + 4), 13, (24, 22, 10) if on else MUTED, bold=on, align="center")
        hits.add(r, ("idioma", code))
    return box


def enter_teacher(screen, store: Store, actions: dict[str, Callable], direct: bool = False) -> str:
    """O Modo Professor inteiro. `actions`: o que depende do áudio e da linha de comando
    (entrada, calibrar, midi, afinador, microfone), cada uma `f(screen, instrumento)` →
    "quit", uma mensagem ou None. Devolve "voltar" (tela dos alunos) ou "quit"."""
    if pin_set():
        got = ui.run_screen(screen, PinScreen())
        if got != "ok":
            return "quit" if direct else got
    home = TeacherHome(store, direct)
    gear = GearScreen(str(settings.get("professor_instrumento") or "voz"))
    while True:
        got = ui.run_screen(screen, home)
        if got in ("quit", "voltar"):
            return got
        end = None
        if isinstance(got, tuple):                       # arquivo solto na tela inicial
            end = _dropped(screen, store, got[1])
        elif got == "pin":
            if pin_set():
                set_pin("")
                home.notify(tt("PIN desligado"))
            else:
                end = ui.run_screen(screen, PinScreen("criar"))
                if end == "ok":
                    home.notify(tt("PIN ligado: ele será pedido ao entrar no Modo Professor."), 5, ui.GREEN)
        elif got == "musica":
            end = _run_sync(screen)
        elif got == "partitura":
            from .score_editor import ScoreEditor
            engine = actions.get("motor")
            end = ui.run_screen(screen, ScoreEditor(engine() if engine else None), fps=60)
        elif got == "atividade":
            from .activity_editor import ActivityEditor
            end = ui.run_screen(screen, ActivityEditor(store))
        elif got == "entregas":
            end = ui.run_screen(screen, InboxScreen(store))
        elif got == "turma":
            end = ui.run_screen(screen, TeacherClass(store))
        elif got == "aula":
            end = _run_classroom(screen, actions)
        elif got == "equipamento":
            end = _run_gear(screen, gear, actions)
        if end == "quit":
            return "quit"


def _dropped(screen, store: Store, path: str):
    """Entrega → Entregas; .zip de atividade ou material → editor."""
    if path.lower().endswith((".html", ".htm", ".json")) or os.path.isdir(path) and A._report_files(path):
        view = InboxScreen(store)
        view.add_paths([path])
    else:
        from .activity_editor import ActivityEditor
        view = ActivityEditor(store)
        view.add_path(path)
    return ui.run_screen(screen, view)


def _run_sync(screen, paths=()):
    from .sync_tool import Tool
    tool = Tool(paths, size=(W, H), embedded=True)
    tool.run()
    return "quit" if tool.closed else None


def _run_classroom(screen, actions):
    from .classroom import ClassroomTools
    engine = actions.get("motor")
    while True:
        got = ui.run_screen(screen, ClassroomTools(engine() if engine else None), fps=60)
        if got == "treino":
            if _run_drill(screen, actions) == "quit":
                return "quit"
            continue
        if got != "afinador":
            return got
        if actions["afinador"](screen, "guitarra") == "quit":
            return "quit"


def _run_drill(screen, actions):
    """Treino de acordes na aula: escolher → treinar → voltar à escolha."""
    from .drill_screen import DrillSetup
    setup = DrillSetup()
    while True:
        got = ui.run_screen(screen, setup)
        if not isinstance(got, tuple):
            return got
        end = actions["treino"](screen, got[1])
        if end == "quit":
            return "quit"
        if end:                                   # microfone ocupado, sem entrada…
            setup.notify(str(end), 7, ui.AMBER)


def _run_gear(screen, gear: GearScreen, actions):
    while True:
        got = ui.run_screen(screen, gear)
        if got in ("quit", "voltar"):
            return got
        end = actions[got](screen, gear.instrument)
        if end == "quit":
            return "quit"
        if end:
            gear.notify(str(end), 6)
