"""Editor visual de atividades (Modo Professor): monta o roteiro com o mouse e gera o .zip.

Escreve o mesmo `atividade.toml` descrito em docs/atividades.md; quem valida e empacota é
`activities.pack`, então o que passa aqui abre no computador do aluno. Arrastar para a janela:
  * PDF, partitura, MIDI, Guitar Pro, faixas (.zip)…  → vira item do roteiro
  * o .zip de uma atividade já pronta                 → abre para editar

O que ainda se escreve à mão no .toml (exercício novo de guitarra, vocalise novo) é mantido
quando uma atividade existente é aberta e salva de novo.
"""
from __future__ import annotations

import datetime
import os
import shutil
import tempfile

import pygame

from . import activities as A
from . import ui
from .app import BG, MUTED, TEXT, H, W
from .drill import Drill
from .exercises import LEVEL_NAMES, LEVEL_ORDER, all_exercises, exercises_for, find
from .i18n import date_full, tt
from .store import slug

ROW_H, ROW_OPEN = 50, 98
LIST = pygame.Rect(540, 168, W - 40 - 540, H - 168 - 96)
KIND_COLORS = {"texto": (180, 184, 205), "video": (255, 90, 90), "pdf": (255, 150, 60), "html": (120, 210, 120),
               "exercicio": (250, 200, 70), "musica": (150, 120, 255), "acordes": (90, 210, 170)}


def activities_dir() -> str:
    return os.path.join(ui.documents_dir(), "OpenJam Atividades")


class ActivityEditor(ui.Screen):
    def __init__(self, store=None, today: datetime.date | None = None):
        super().__init__()
        from . import settings
        self.caption = tt("OpenJam — criar atividade")
        self.store = store
        self.today = today or datetime.date.today()
        self.work = tempfile.mkdtemp(prefix="openjam-editor-")
        self.title = ui.Field("", 80, tt("Ex.: Semana 3 — pentatônica"))
        self.teacher = ui.Field(str(settings.get("professor_nome") or ""), 40, tt("Seu nome"))
        self.description = ui.Field("", 200, tt("Opcional: um recado curto para a turma"))
        self.instrument = str(settings.get("professor_instrumento") or "guitarra")
        self.due: datetime.date | None = None
        self.goal = A.DEFAULT_META
        self.extra: dict = {}                   # o resto do cabeçalho de uma atividade aberta
        self.items: list[dict] = []
        self.sel = -1
        self.scroll = 0
        self.focus: str | None = "title"
        self.modal: str | None = None           # "exercicio" | "acordes" | "video" | "texto"
        self.form = None                        # treino de acordes em edição (DrillForm)
        self.editing: int | None = None         # item que o treino edita (None = novo)
        self.f1 = ui.Field()
        self.f2 = ui.Field()
        self.ex_inst = self.instrument if exercises_for(self.instrument) else "guitarra"
        self.ex_level: str | None = None
        self.ex_scroll = 0
        self.saved = ""                         # o .zip gerado
        self.dirty = False
        self.leave_at = 0.0

    def close(self):
        shutil.rmtree(self.work, ignore_errors=True)

    # ------------------------------------------------------------ roteiro
    def head(self) -> dict:
        h = {"titulo": self.title.value.strip(), "professor": self.teacher.value.strip(),
             "instrumento": self.instrument, "prazo": self.due,
             "descricao": self.description.value.strip(), "meta": self.goal}
        return {**self.extra, **h}

    def add(self, item: dict) -> bool:
        """Confere o item na hora (o erro aparece para o professor, não para o aluno)."""
        try:
            self._check([item])
        except A.ActivityError as e:
            self.notify(str(e).splitlines()[-1], 7, ui.AMBER)
            return False
        self.items.append(item)
        self.sel = len(self.items) - 1
        self.changed()
        self._show_selected()
        return True

    def _check(self, items: list[dict]):
        with open(os.path.join(self.work, A.MANIFEST), "w", encoding="utf-8") as f:
            f.write(A.dump_manifest({**self.head(), "titulo": self.title.value.strip() or "?"}, items))
        A.load(self.work)

    def changed(self):
        self.dirty = True
        self.saved = ""

    def add_path(self, path: str):
        """Arquivo arrastado ou escolhido."""
        if path.lower().endswith(".zip") and A.is_activity_zip(path):
            self.open_zip(path)
            return
        ext = os.path.splitext(path)[1].lower()
        kind = "pdf" if ext == ".pdf" else "html" if ext in (".html", ".htm") else "musica"
        if ext not in A.SCORE_EXT + A.AUDIO_EXT + (".pdf", ".zip", ".html", ".htm") and not os.path.isdir(path):
            self.notify(tt("O OpenJam não abre arquivos {0}.", ext or "?"), 5, ui.AMBER)
            return
        name = os.path.basename(path.rstrip("/\\"))
        sub = "musicas" if kind == "musica" else "material"
        rel = f"{sub}/{name}"
        dest = os.path.join(self.work, sub, name)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            if os.path.isdir(path):
                shutil.copytree(path, dest, dirs_exist_ok=True)
            else:
                shutil.copy(path, dest)
                lrc = os.path.splitext(path)[0] + ".lrc"      # letra ao lado da música
                if kind == "musica" and os.path.exists(lrc):
                    shutil.copy(lrc, os.path.splitext(dest)[0] + ".lrc")
        except OSError as e:
            self.notify(tt("Não consegui copiar {0}: {1}", name, e), 6, ui.AMBER)
            return
        item = {"tipo": kind, "titulo": os.path.splitext(name)[0].replace("_", " "), "arquivo": rel}
        if kind == "musica":
            item["instrumento"] = self.instrument
            item["meta"] = self.goal
        self.add(item)

    def open_zip(self, path: str):
        """Abre uma atividade pronta para editar (mantém a identidade, para o reenvio atualizar)."""
        tmp = tempfile.mkdtemp(prefix="openjam-editor-")
        try:
            folder = A.safe_extract(path, tmp)
            act = A.load(folder)
        except A.ActivityError as e:
            shutil.rmtree(tmp, ignore_errors=True)
            self.notify(str(e).splitlines()[0], 7, ui.AMBER)
            return
        shutil.rmtree(self.work, ignore_errors=True)
        self.work = folder
        self.title.value, self.teacher.value = act.title, act.teacher
        self.description.value = act.description
        self.instrument = act.instrument or self.instrument
        self.due, self.goal = act.due, act.meta
        self.extra = {"id": act.id}
        if act.exigencia:
            self.extra["exigencia"] = act.exigencia
        self.items = [dict(i.spec) for i in act.items]
        self.sel, self.scroll, self.focus = -1, 0, None
        self.dirty, self.saved = False, ""
        self.notify(tt("Atividade aberta: {0}", act.title), 4)

    def move(self, d: int):
        i, j = self.sel, self.sel + d
        if 0 <= i < len(self.items) and 0 <= j < len(self.items):
            self.items[i], self.items[j] = self.items[j], self.items[i]
            self.sel = j
            self.changed()
            self._show_selected()

    def remove(self):
        if 0 <= self.sel < len(self.items):
            self.items.pop(self.sel)
            self.sel = min(self.sel, len(self.items) - 1)
            self.changed()

    def item_title(self, it: dict) -> str:
        if it.get("titulo"):
            return str(it["titulo"])
        if it["tipo"] == "texto":
            return A._first_line(it.get("texto", ""), 90)
        if it["tipo"] == "exercicio" and it.get("id"):
            ex = find(it["id"])
            return ex.title if ex else it["id"]
        if it["tipo"] == "acordes":
            return tt("Treino de acordes")
        return it.get("arquivo") or it.get("url") or tt("Exercício do professor")

    def item_detail(self, it: dict) -> str:
        parts = []
        if it["tipo"] == "exercicio" and it.get("id"):
            ex = find(it["id"])
            if ex:
                parts += [A.INSTRUMENTS[ex.instrument], ex.level_name,
                          f"{float(it.get('bpm') or ex.bpm):g} bpm"]
        elif it["tipo"] == "musica":
            parts.append(A.INSTRUMENTS[it.get("instrumento") or self.instrument])
            parts.append(tt("andamento {0}%", round(float(it.get("andamento", 1)) * 100)))
            parts.append(os.path.basename(it.get("arquivo", "")))
        elif it["tipo"] == "acordes":
            from .chords import label
            d = Drill.from_spec(it, self.instrument)
            parts += [A.INSTRUMENTS[d.instrument], d.goal_text, " ".join(label(c) for c in d.chords)]
        elif it["tipo"] == "video":
            parts.append(A._short_url(it.get("url", "")))
        elif it["tipo"] in ("pdf", "html"):
            parts.append(os.path.basename(it.get("arquivo", "")))
        if it["tipo"] in ("exercicio", "musica"):
            parts.append(tt("meta {0}", it.get("meta", self.goal)))
        return "  ·  ".join(p for p in parts if p)

    def save(self):
        """Confere tudo e grava o .zip na pasta de atividades."""
        from . import settings
        if not self.title.value.strip():
            self.focus = "title"
            self.notify(tt("Dê um título para a atividade."), 4, ui.AMBER)
            return
        if not self.items:
            self.notify(tt("Adicione pelo menos um item ao roteiro."), 4, ui.AMBER)
            return
        settings.put("professor_nome", self.teacher.value.strip())
        settings.put("professor_instrumento", self.instrument)
        try:
            self._check(self.items)
            os.makedirs(activities_dir(), exist_ok=True)
            out = os.path.join(activities_dir(), slug(self.title.value) + ".zip")
            path, _act = A.pack(self.work, out)
        except A.ActivityError as e:
            self.notify(str(e), 10, ui.AMBER)
            return
        except OSError as e:
            self.notify(tt("Não consegui gravar: {0}", e), 8, ui.AMBER)
            return
        self.saved, self.dirty = path, False
        self.notify(tt("Pronto: {0} — mande este arquivo aos alunos.", os.path.basename(path)), 8, ui.GREEN)

    # ------------------------------------------------------------ eventos
    @property
    def field(self) -> ui.Field | None:
        return {"title": self.title, "teacher": self.teacher, "description": self.description,
                "f1": self.f1, "f2": self.f2}.get(self.focus or "")

    def handle_event(self, ev):
        import time
        if ev.type == getattr(pygame, "DROPFILE", -1):
            self.modal = None
            self.add_path(ev.file)
            return None
        if ev.type == pygame.MOUSEWHEEL:
            if self.modal == "exercicio":
                self.ex_scroll = max(0, self.ex_scroll - ev.y)
            else:
                self.scroll = max(0, self.scroll - ev.y * 30)
            return None
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            return self.click(self.hits.at(ev.pos))
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                return self.escape(time.perf_counter())
            if ev.key == pygame.K_s and ev.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
                self.save()
                return None
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.modal in ("video", "texto", "acordes"):
                self.confirm_modal()
                return None
            if ev.key == pygame.K_TAB:
                order = {"video": ["f1", "f2"], "texto": ["f1"]}.get(
                    self.modal or "", ["title", "teacher", "description"])
                i = order.index(self.focus) if self.focus in order else -1
                self.focus = order[(i + 1) % len(order)]
                return None
            if self.field is None and self.modal is None:
                if ev.key == pygame.K_DELETE:
                    self.remove()
                elif ev.key in (pygame.K_UP, pygame.K_DOWN) and self.items:
                    d = 1 if ev.key == pygame.K_DOWN else -1
                    if ev.mod & pygame.KMOD_SHIFT:
                        self.move(d)
                    else:
                        self.sel = max(0, min(len(self.items) - 1, self.sel + d))
                        self._show_selected()
                return None
        if self.field is not None and self.field.handle_event(ev) and self.modal is None:
            self.changed()
        return None

    def escape(self, now: float):
        if self.modal:
            self.modal = None
            self.focus = None
            return None
        if self.dirty and self.items and now - self.leave_at > 4:
            self.leave_at = now
            self.notify(tt("A atividade não foi gerada. ESC de novo sai sem salvar."), 4, ui.AMBER)
            return None
        return "voltar"

    def click(self, what):
        import time
        if what is None:
            if self.modal is None:
                self.focus = None
            return None
        if what == "voltar":
            return self.escape(time.perf_counter())
        if what in ("title", "teacher", "description", "f1", "f2"):
            self.focus = what
        elif what == "salvar":
            self.save()
        elif what == "pasta":
            A.open_external(os.path.dirname(self.saved) if self.saved else activities_dir())
        elif what == "fechar_modal":
            self.modal = None
        elif what == "ok_modal":
            self.confirm_modal()
        elif what == "subir":
            self.move(-1)
        elif what == "descer":
            self.move(1)
        elif what == "tirar":
            self.remove()
        elif isinstance(what, tuple):
            self.choose(*what)
        return None

    def open_drill(self, index: int | None = None):
        """Janela do treino de acordes: um novo ou o item `index`."""
        from .drill_screen import DrillForm
        self.editing = index
        self.form = DrillForm(Drill.from_spec(self.items[index], self.instrument)
                              if index is not None else None)
        if index is None and self.instrument == "teclado":
            self.form.instrument = "teclado"
        self.modal, self.focus = "acordes", None

    def choose(self, what: str, v):
        if self.modal == "acordes" and self.form.choose(what, v):
            return
        if what == "inst":
            self.instrument = v
            if exercises_for(v):
                self.ex_inst = v
            self.changed()
        elif what == "prazo":
            if v is None:
                self.due = None
            else:
                self.due = max(self.today, (self.due or self.today) + datetime.timedelta(days=v))
            self.changed()
        elif what == "meta":
            self.goal = max(0, min(100, self.goal + v))
            self.changed()
        elif what == "novo":
            self.focus = None
            if v == "acordes":
                self.open_drill()
            elif v in ("exercicio", "video", "texto"):
                self.modal = v
                self.f1.value = self.f2.value = ""
                self.f1.limit, self.f2.limit = (600 if v == "texto" else 300), 80
                self.focus = "f1" if v != "exercicio" else None
            else:
                label, exts = {"pdf": (tt("PDF"), (".pdf",)), "html": ("HTML", (".html", ".htm")),
                               "musica": (tt("Música ou partitura"),
                                          A.SCORE_EXT + (".zip",) + A.AUDIO_EXT)}[v]
                path = ui.ask_file(self, label, exts)
                if path:
                    self.add_path(path)
        elif what == "item":
            self.sel = v
            self.focus = None
        elif what in ("item_meta", "item_ritmo") and 0 <= self.sel < len(self.items):
            self.tune(what, v)
        elif what == "editar":
            self.open_drill(v)
        elif what == "ex_inst":
            self.ex_inst, self.ex_scroll = v, 0
        elif what == "ex_level":
            self.ex_level, self.ex_scroll = v, 0
        elif what == "ex":
            self.toggle_exercise(v)

    def tune(self, what: str, d: int):
        """Ajusta a meta ou o andamento do item escolhido."""
        it = self.items[self.sel]
        if what == "item_meta":
            it["meta"] = max(0, min(100, int(it.get("meta", self.goal)) + d))
        elif it["tipo"] == "musica":
            v = round(float(it.get("andamento", 1.0)) + d / 100, 2)
            it["andamento"] = max(0.25, min(2.0, v))
        elif it.get("id"):
            base = find(it["id"]).bpm
            v = max(30, min(260, float(it.get("bpm") or base) + d))
            it["bpm"] = v
            if v == base:                    # no andamento original o recorde é o mesmo do pacote
                it.pop("bpm")
        self.changed()

    def toggle_exercise(self, ex_id: str):
        have = [i for i, it in enumerate(self.items) if it.get("id") == ex_id]
        if have:
            self.items.pop(have[-1])
            self.sel = min(self.sel, len(self.items) - 1)
            self.changed()
        else:
            self.add({"tipo": "exercicio", "id": ex_id, "meta": self.goal})

    def confirm_modal(self):
        if self.modal == "acordes":
            if not self.form.ready:
                return
            item = self.form.drill().to_spec()
            if self.editing is None:
                if not self.add(item):
                    return
            else:                                # mantém o que o formulário não edita (título…)
                self.items[self.editing] = {**self.items[self.editing], **item}
                self.changed()
            self.modal = None
            return
        v = self.f1.value.strip()
        if self.modal == "video":
            if v and "://" not in v:
                v = "https://" + v
            item = {"tipo": "video", "titulo": self.f2.value.strip() or tt("Vídeo"), "url": v}
        else:
            item = {"tipo": "texto", "texto": v}
        if self.add(item):
            self.modal, self.focus = None, None

    # ------------------------------------------------------------- desenho
    def _row_h(self, i: int) -> int:
        return ROW_OPEN if i == self.sel and self.items[i]["tipo"] in ("exercicio", "musica", "acordes") else ROW_H

    def _show_selected(self):
        y = sum(self._row_h(i) + 6 for i in range(self.sel))
        h = self._row_h(self.sel) if self.sel >= 0 else 0
        self.scroll = max(min(self.scroll, y), y + h - LIST.height)

    def draw(self, s):
        s.fill(BG)
        ui.header(s, tt("Criar atividade"),
                  tt("Monte o roteiro, gere o arquivo e mande aos alunos."))
        self.back_button(s)
        self._draw_head(s)
        self._draw_list(s)
        lab = tt("Gerar a atividade")
        w = ui.button_width(lab, "Ctrl+S", 17)
        ui.button(s, self.hits, (W - 40 - w, H - 78, w, 48), lab, "salvar", "Ctrl+S", primary=True, size=17)
        if self.saved:
            lab = tt("Abrir a pasta")
            w2 = ui.button_width(lab)
            ui.button(s, self.hits, (W - 52 - w - w2, H - 78, w2, 48), lab, "pasta")
        ui.paragraph(s, tt("Arraste PDFs, partituras ou músicas para a janela. Arraste o .zip de uma "
                           "atividade pronta para editá-la."), (40, H - 72), 470, 13)
        if self.modal:
            self._draw_modal(s)
        self.draw_message(s, H - 90)

    def _draw_head(self, s):
        x, w, y = 40, 460, 112
        for key, label, fld in (("title", tt("Título"), self.title), ("teacher", tt("Professor"), self.teacher),
                                ("description", tt("Recado"), self.description)):
            ui.text(s, label, (x, y), 13, MUTED)
            fld.draw(s, self.hits, (x, y + 20, w, 38), key, self.focus == key)
            y += 70
        ui.text(s, tt("Instrumento"), (x, y), 13, MUTED)
        y = ui.chips(s, self.hits, x, y + 20, list(A.INSTRUMENTS.items()), self.instrument, "inst",
                     size=13, h=32, max_x=x + w, gap=6) + 14
        ui.text(s, tt("Prazo de entrega"), (x, y), 13, MUTED)
        y += 20
        if self.due is None:
            ui.button(s, self.hits, (x, y, 150, 34), tt("Sem prazo"), ("prazo", None), on=True, size=14)
            ui.button(s, self.hits, (x + 160, y, 150, 34), tt("Em 1 semana"), ("prazo", 7), size=14)
        else:
            ui.button(s, self.hits, (x, y, 40, 34), "−1", ("prazo", -1), size=14)
            ui.text(s, date_full(self.due), (x + 118, y + 5), 18, bold=True, align="center")
            ui.button(s, self.hits, (x + 196, y, 40, 34), "+1", ("prazo", 1), size=14)
            ui.button(s, self.hits, (x + 244, y, 48, 34), "+7", ("prazo", 7), size=14)
            ui.button(s, self.hits, (x + 300, y, 140, 34), tt("Tirar prazo"), ("prazo", None), size=14)
        y += 50
        ui.text(s, tt("Nota para concluir cada item"), (x, y), 13, MUTED)
        y += 20
        ui.button(s, self.hits, (x, y, 40, 34), "−5", ("meta", -5), size=14)
        ui.text(s, str(self.goal), (x + 76, y + 3), 20, bold=True, align="center")
        ui.button(s, self.hits, (x + 112, y, 40, 34), "+5", ("meta", 5), size=14)

    def _draw_list(self, s):
        x = LIST.left
        ui.text(s, tt("Adicionar ao roteiro"), (x, 112), 13, MUTED)
        bx = x
        for v, name in (("exercicio", tt("Exercício")), ("acordes", tt("Acordes")), ("musica", tt("Música")), ("pdf", "PDF"), ("html", "HTML"),
                        ("video", tt("Vídeo")), ("texto", tt("Texto"))):
            w = ui.font(14, True).size("+  " + name)[0] + 24
            r = ui.button(s, self.hits, (bx, 131, w, 32), "+  " + name, ("novo", v), size=14)
            pygame.draw.rect(s, KIND_COLORS[v], (r.left + 10, r.bottom - 4, r.width - 20, 2))
            bx += w + 8
        area = LIST.move(0, 6)
        if not self.items:
            pygame.draw.rect(s, ui.PANEL, area, border_radius=16)
            ui.text(s, tt("O roteiro está vazio"), (area.centerx, area.centery - 44), 22, align="center")
            lines = ui.wrap(tt("O aluno vai seguir os itens na ordem em que aparecem aqui. Comece por um "
                               "exercício do OpenJam ou por uma música."), ui.font(15), 480)
            for i, ln in enumerate(lines):
                ui.text(s, ln, (area.centerx, area.centery - 4 + 24 * i), 15, MUTED, align="center")
            return
        total = sum(self._row_h(i) + 6 for i in range(len(self.items)))
        self.scroll = max(0, min(self.scroll, total - area.height))
        clip = s.get_clip()
        s.set_clip(area)
        y = area.top - self.scroll
        for i, it in enumerate(self.items):
            h = self._row_h(i)
            if y + h > area.top and y < area.bottom:
                self._draw_item(s, i, it, pygame.Rect(x, y, area.width - 14, h), area)
            y += h + 6
        s.set_clip(clip)
        if total > area.height:
            bh = area.height * area.height / total
            by = area.top + (area.height - bh) * self.scroll / (total - area.height)
            pygame.draw.rect(s, ui.LINE, (area.right - 6, by, 5, bh), border_radius=2)

    def _draw_item(self, s, i: int, it: dict, r: pygame.Rect, area: pygame.Rect):
        sel = i == self.sel
        pygame.draw.rect(s, ui.PANEL_HI if sel else ui.PANEL, r, border_radius=12)
        self.hits.add(r.clip(area), ("item", i))
        if sel:
            pygame.draw.rect(s, ui.JAM, r, 2, border_radius=12)
        col = KIND_COLORS[it["tipo"]]
        pygame.draw.circle(s, col, (r.left + 26, r.top + 25), 14)
        ui.text(s, str(i + 1), (r.left + 26, r.top + 15), 15, (24, 22, 10), bold=True, align="center")
        room = r.width - 60 - (136 if sel else 12)
        ui.text(s, self.item_title(it), (r.left + 52, r.top + 5), 16, bold=True, width=room)
        ui.text(s, self.item_detail(it), (r.left + 52, r.top + 27), 13, MUTED, width=room)
        if not sel:
            return
        bx = r.right - 126
        for lab, what in (("↑", "subir"), ("↓", "descer"), ("✕", "tirar")):
            ui.button(s, self.hits, (bx, r.top + 9, 36, 32), lab, what)
            bx += 40
        if it["tipo"] == "acordes":
            lab = tt("Editar o treino")
            ui.button(s, self.hits, (r.left + 52, r.top + 56, ui.button_width(lab, size=13), 30), lab,
                      ("editar", i), size=13)
        if it["tipo"] not in ("exercicio", "musica"):
            return
        y = r.top + 56
        ui.text(s, tt("Meta"), (r.left + 52, y + 6), 13, MUTED)
        mx = r.left + 52 + ui.font(13).size(tt("Meta"))[0] + 12
        ui.button(s, self.hits, (mx, y, 36, 30), "−5", ("item_meta", -5), size=13)
        ui.text(s, str(it.get("meta", self.goal)), (mx + 62, y + 4), 16, bold=True, align="center")
        ui.button(s, self.hits, (mx + 88, y, 36, 30), "+5", ("item_meta", 5), size=13)
        if it["tipo"] == "musica" or it.get("id"):
            tx = mx + 160
            ui.text(s, tt("Andamento"), (tx, y + 6), 13, MUTED)
            tx += ui.font(13).size(tt("Andamento"))[0] + 12
            val = (f"{round(float(it.get('andamento', 1)) * 100)}%" if it["tipo"] == "musica" else
                   f"{float(it.get('bpm') or find(it['id']).bpm):g} bpm")
            ui.button(s, self.hits, (tx, y, 36, 30), "−5", ("item_ritmo", -5), size=13)
            ui.text(s, val, (tx + 82, y + 4), 16, bold=True, align="center")
            ui.button(s, self.hits, (tx + 128, y, 36, 30), "+5", ("item_ritmo", 5), size=13)

    def _draw_modal(self, s):
        self.hits.clear()                      # só a janelinha recebe cliques
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((10, 12, 18, 215))
        s.blit(veil, (0, 0))
        if self.modal == "exercicio":
            self._draw_exercises(s)
            return
        if self.modal == "acordes":
            self._draw_drill(s)
            return
        box = pygame.Rect(0, 0, 720, 330 if self.modal == "video" else 300)
        box.center = (W // 2, H // 2 - 20)
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=16)
        pygame.draw.rect(s, ui.LINE, box, 1, border_radius=16)
        x, w = box.left + 32, box.width - 64
        if self.modal == "video":
            ui.text(s, tt("Vídeo"), (x, box.top + 22), 24, bold=True)
            ui.text(s, tt("Link (YouTube ou outro) — Ctrl+V cola"), (x, box.top + 72), 13, MUTED)
            self.f1.draw(s, self.hits, (x, box.top + 92, w, 40), "f1", self.focus == "f1")
            ui.text(s, tt("Título"), (x, box.top + 148), 13, MUTED)
            self.f2.draw(s, self.hits, (x, box.top + 168, w, 40), "f2", self.focus == "f2")
        else:
            ui.text(s, tt("Instrução para o aluno"), (x, box.top + 22), 24, bold=True)
            r = pygame.Rect(x, box.top + 74, w, 130)
            pygame.draw.rect(s, (20, 22, 31), r, border_radius=8)
            pygame.draw.rect(s, ui.JAM, r, 2, border_radius=8)
            lines = ui.wrap(self.f1.value + "▏", ui.font(16), r.width - 28)[-5:]
            for i, ln in enumerate(lines):
                ui.text(s, ln, (r.left + 14, r.top + 10 + 22 * i), 16)
            self.hits.add(r, "f1")
        y = box.bottom - 66
        lab = tt("Adicionar")
        bw = ui.button_width(lab, "ENTER")
        ui.button(s, self.hits, (box.right - 32 - bw, y, bw, 42), lab, "ok_modal", "ENTER", primary=True,
                  enabled=bool(self.f1.value.strip()))
        lab = tt("Cancelar")
        cw = ui.button_width(lab, "ESC")
        ui.button(s, self.hits, (box.right - 44 - bw - cw, y, cw, 42), lab, "fechar_modal", "ESC")

    def _draw_drill(self, s):
        box = pygame.Rect(20, 24, W - 40, H - 48)
        pygame.draw.rect(s, (24, 27, 38), box, border_radius=16)
        pygame.draw.rect(s, ui.LINE, box, 1, border_radius=16)
        x, w = box.left + 26, box.width - 52
        ui.text(s, tt("Treino de acordes"), (x, box.top + 16), 24, bold=True)
        ui.text(s, tt("Um acorde atrás do outro: o próximo só aparece quando o aluno acerta o atual."),
                (x, box.top + 48), 14, MUTED, width=w)
        self.form.draw(s, self.hits, x, box.top + 78, w)
        y = box.bottom - 58
        lab = tt("Adicionar") if self.editing is None else tt("Salvar")
        bw = ui.button_width(lab, "ENTER")
        ui.button(s, self.hits, (box.right - 26 - bw, y, bw, 42), lab, "ok_modal", "ENTER", primary=True,
                  enabled=self.form.ready)
        lab = tt("Cancelar")
        cw = ui.button_width(lab, "ESC")
        ui.button(s, self.hits, (box.right - 38 - bw - cw, y, cw, 42), lab, "fechar_modal", "ESC")

    def _draw_exercises(self, s):
        box = pygame.Rect(120, 50, W - 240, H - 100)
        pygame.draw.rect(s, (28, 31, 44), box, border_radius=16)
        pygame.draw.rect(s, ui.LINE, box, 1, border_radius=16)
        x = box.left + 30
        ui.text(s, tt("Exercícios do OpenJam"), (x, box.top + 20), 24, bold=True)
        lab = tt("Pronto")
        w = ui.button_width(lab, "ESC")
        ui.button(s, self.hits, (box.right - 30 - w, box.top + 18, w, 40), lab, "fechar_modal", "ESC",
                  primary=True)
        insts = [(k, n) for k, n in A.INSTRUMENTS.items() if any(e.instrument == k for e in all_exercises())]
        ui.chips(s, self.hits, x, box.top + 72, insts, self.ex_inst, "ex_inst", max_x=box.right - 30)
        ui.chips(s, self.hits, x, box.top + 110,
                 [(None, tt("Todos os níveis"))] + [(k, LEVEL_NAMES[k]) for k in LEVEL_ORDER],
                 self.ex_level, "ex_level", max_x=box.right - 30)
        rows = exercises_for(self.ex_inst, self.ex_level)
        top, rh = box.top + 156, 56
        n = (box.bottom - 20 - top) // rh
        self.ex_scroll = max(0, min(self.ex_scroll, len(rows) - n))
        chosen = {it.get("id") for it in self.items}
        for i, e in enumerate(rows[self.ex_scroll:self.ex_scroll + n]):
            r = pygame.Rect(x, top + i * rh, box.width - 74, rh - 6)
            on = e.id in chosen
            hover = r.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(s, ui.PANEL_HI if on or hover else ui.PANEL, r, border_radius=10)
            c = (r.left + 24, r.centery)
            pygame.draw.circle(s, ui.GREEN if on else ui.LINE, c, 12, 0 if on else 2)
            if on:
                pygame.draw.lines(s, BG, False, [(c[0] - 5, c[1]), (c[0] - 1, c[1] + 4),
                                                 (c[0] + 6, c[1] - 5)], 3)
            ui.text(s, e.title, (r.left + 48, r.top + 5), 16, bold=True, width=r.width - 250)
            ui.text(s, e.subtitle, (r.left + 48, r.top + 27), 13, MUTED, width=r.width - 250)
            ui.text(s, e.level_name, (r.right - 90, r.top + 15), 13, e.tag_color, align="right")
            ui.text(s, f"{e.bpm:g} bpm", (r.right - 14, r.top + 15), 13, MUTED, align="right")
            self.hits.add(r, ("ex", e.id))
        if len(rows) > n:
            hh = n * rh - 6
            bh = hh * n / len(rows)
            by = top + (hh - bh) * self.ex_scroll / (len(rows) - n)
            pygame.draw.rect(s, ui.LINE, (box.right - 30, by, 5, bh), border_radius=2)
