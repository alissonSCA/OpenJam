"""Painel "Letra sincronizada" do menu (Ctrl+L sobre uma música).

Permite, para a música escolhida:
  - adicionar ou trocar a letra: escolher um arquivo da lista (Downloads, Área de
    Trabalho, Documentos, pastas da biblioteca, pasta da música) ou Ctrl+O para
    procurar em outra pasta (seletor de arquivos do sistema, se houver);
  - remover a letra (DEL duas vezes);
  - deslocar a letra no tempo: ← mais cedo, → mais tarde (SHIFT: passos maiores), 0 zera;
  - A: ajuste automático — compara a letra com as notas da voz (ver lyrics_align.py) e
    aplica se a confiança for alta; com confiança média ou baixa só sugere (A de novo
    aplica). Ao adicionar uma letra, o ajuste é calculado e SUGERIDO.

Aceita .lrc e os arquivos do LRCLIB (YAML com tempo por palavra e JSON da API). A
letra é copiada para o lado da música ("musica.zip" → "musica.lrc"); veja lyrics.py.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Optional

import pygame

from .app import GRID_C, MUTED, TEXT, VOICE_COLORS, H, W, dim
from .lyrics import (LYRIC_EXT, lyric_candidates, lyric_status, remove_song_lrc,
                     set_song_lrc, set_song_offset)
from .i18n import decimal_mark, tt

ACCENT = VOICE_COLORS[0]
WARN = (255, 150, 60)
OK = (110, 220, 140)
STEP_MS, BIG_STEP_MS = 50, 500
LIST_ROWS = 7


class LyricsPanel:
    def __init__(self, entry, extra_dirs: Optional[list[str]] = None):
        self.entry = entry
        self.path: str = entry.path
        self.extra_dirs = extra_dirs or []
        self.changed = False
        self.message: tuple[str, tuple, float] = ("", TEXT, 0.0)
        self.confirm_remove_until = 0.0
        self.sel = 0
        self.scroll = 0
        self._picker: Optional[threading.Thread] = None
        self._picked: Optional[tuple[Optional[str], str]] = None
        self._align: Optional[threading.Thread] = None
        self._align_out = None            # Alignment | None | Exception
        self._align_apply = False         # aplicar quando terminar (A) ou só sugerir
        self.suggestion = None            # (Alignment, offset_ms alvo)
        self.refresh()
        self.files = lyric_candidates(self.path, self.extra_dirs)

    # ------------------------------------------------------------ ações
    def refresh(self):
        try:
            self.status = lyric_status(self.path)
        except OSError as e:
            self.status = None
            self.notify(tt("Erro ao ler a letra: {0}", e), WARN)

    def notify(self, msg: str, col=TEXT, secs: float = 3.5):
        self.message = (msg, col, time.perf_counter() + secs)

    def use_file(self, src: str):
        try:
            st = set_song_lrc(self.path, src)
        except (OSError, ValueError) as e:
            self.notify(tt("Não deu para usar {0}: {1}", os.path.basename(src), e), WARN, 6)
            return
        self.status = st
        self.changed = True
        self.suggestion = None
        kind = tt("palavra por palavra") if st.words else tt("linha por linha")
        self.notify(tt("Letra adicionada: {0} linhas ({1}). Calculando o ajuste…", st.lines, kind), OK, 60)
        self.auto_align(apply=False)

    def remove(self):
        now = time.perf_counter()
        if self.status is None or self.status.path is None:
            self.notify(tt("Esta música já está sem letra"))
            return
        if now > self.confirm_remove_until:
            self.confirm_remove_until = now + 3
            self.notify(tt("Aperte DEL de novo para remover a letra"), WARN, 3)
            return
        self.confirm_remove_until = 0
        self.suggestion = None
        try:
            self.status = remove_song_lrc(self.path)
        except OSError as e:
            self.notify(tt("Não consegui remover: {0}", e), WARN, 6)
            return
        self.changed = True
        self.notify(tt("Letra removida (uma cópia ficou em ~/.cache/openjam/letras_removidas)"), OK, 5)

    def shift(self, delta_ms: int):
        """delta_ms > 0 = letra mais cedo (mesmo sentido do [offset:] do LRC)."""
        if self.status is None or self.status.path is None:
            self.notify(tt("Adicione uma letra primeiro"))
            return
        self.suggestion = None
        new = 0 if delta_ms == 0 else self.status.offset_ms + delta_ms
        try:
            self.status = set_song_offset(self.path, new)
        except (OSError, ValueError) as e:
            self.notify(tt("Não consegui gravar o deslocamento: {0}", e), WARN, 6)
            return
        self.changed = True

    # ------------------------------------------------- ajuste automático
    def auto_align(self, apply: bool = True):
        """Calcula (em segundo plano) o deslocamento comparando a letra com as notas da
        voz. apply=True: aplica se a confiança não for baixa; False: só sugere."""
        if self.status is None or self.status.path is None:
            self.notify(tt("Adicione uma letra primeiro"))
            return
        if self._align and self._align.is_alive():
            self._align_apply = self._align_apply or apply
            return
        if apply and self.suggestion is not None:
            self._apply_suggestion()
            return
        self._align_apply = apply
        self._align_out = None
        path, base = self.path, self.status.offset_ms   # o offset com que a letra é lida

        def run():
            try:
                from .importers import load_song
                from .lyrics_align import estimate
                song = load_song(path)
                self._align_out = (estimate(song.lyrics, song), base)
            except Exception as e:  # arquivo ruim etc.
                self._align_out = e
        self._align = threading.Thread(target=run, daemon=True)
        self._align.start()
        self.notify(tt("Comparando a letra com a voz… (na primeira vez a voz é analisada)"), TEXT, 120)

    def _align_done(self):
        out, self._align_out = self._align_out, None
        if isinstance(out, Exception):
            self.notify(tt("Não deu para calcular o ajuste: {0}", out), WARN, 6)
            return
        a, base = out if out else (None, 0)
        if a is None:
            self.notify(tt("Esta música não tem notas de voz para comparar com a letra (ou a "
                           "letra é curta demais). Ajuste ouvindo."), WARN, 7)
            return
        self.suggestion = (a, base + a.offset_delta_ms)
        if abs(a.shift) < 0.005 and a.confidence != "baixa":
            self.suggestion = None
            self.notify(tt("A letra já está no lugar (confiança {0})", tt(a.confidence)), OK, 5)
        elif self._align_apply and a.confidence == "alta":
            self._apply_suggestion()
        elif a.confidence == "baixa":
            self.notify(tt("Não achei com segurança (palpite: {0}). A aplica mesmo assim; "
                            "melhor conferir ouvindo.", a.describe()), WARN, 9)
        elif self._align_apply:   # média: confirma com outro A
            self.notify(tt("Sugestão: letra {0} (confiança média) — A de novo aplica; "
                            "confira ouvindo", a.describe()), WARN, 12)
        else:
            self.notify(tt("Sugestão: letra {0} (confiança {1}) — A aplica", a.describe(), tt(a.confidence)),
                        OK, 12)

    def _apply_suggestion(self):
        a, target = self.suggestion
        try:
            self.status = set_song_offset(self.path, target)
        except (OSError, ValueError) as e:
            self.notify(tt("Não consegui gravar o deslocamento: {0}", e), WARN, 6)
            return
        self.suggestion = None
        self.changed = True
        self.notify(tt("Ajustado: letra {0} (confiança {1}). ← → ou , . na música para "
                        "refinar", a.describe(), tt(a.confidence)), OK, 8)

    def wait_align(self, timeout: float = 120):
        """(testes) espera o cálculo do ajuste terminar e processa o resultado."""
        if self._align:
            self._align.join(timeout)
        self.poll()

    def browse(self):
        if self._picker and self._picker.is_alive():
            return
        start = os.path.expanduser("~/Downloads")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")

        def run():
            self._picked = pick_file_dialog(start)
        from . import display
        self._windowed = display.windowed()          # o seletor ficaria atrás da tela cheia
        self._windowed.__enter__()
        self._picked = None
        self._picker = threading.Thread(target=run, daemon=True)
        self._picker.start()
        self.notify(tt("Escolha o arquivo na janela que abriu…"), TEXT, 60)

    def poll(self):
        if self._align and not self._align.is_alive():
            self._align = None
            self._align_done()
        if self._picker and not self._picker.is_alive():
            self._picker = None
            self._windowed.__exit__(None, None, None)
            path, err = self._picked or (None, "")
            if path:
                self.use_file(path)
                self.files = lyric_candidates(self.path, self.extra_dirs)
            elif err:
                self.notify(err, WARN, 8)
            else:
                self.notify("")

    # ------------------------------------------------------------ eventos
    def handle_event(self, ev) -> bool:
        """Devolve False quando o painel deve fechar."""
        if ev.type == pygame.KEYDOWN:
            return self.handle_key(ev.key, ev.mod)
        if ev.type == pygame.MOUSEWHEEL:
            self.move(-ev.y)
        return True

    def handle_key(self, key, mod: int = 0) -> bool:
        ctrl = mod & (pygame.KMOD_CTRL | pygame.KMOD_META)
        shift = mod & pygame.KMOD_SHIFT
        if key == pygame.K_ESCAPE or (key == pygame.K_l and ctrl):
            return False
        if key == pygame.K_UP:
            self.move(-1)
        elif key == pygame.K_DOWN:
            self.move(1)
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.files:
                self.use_file(self.files[self.sel])
        elif key == pygame.K_o and ctrl:
            self.browse()
        elif key in (pygame.K_DELETE, pygame.K_BACKSPACE):
            self.remove()
        elif key == pygame.K_LEFT:
            self.shift(BIG_STEP_MS if shift else STEP_MS)
        elif key == pygame.K_RIGHT:
            self.shift(-(BIG_STEP_MS if shift else STEP_MS))
        elif key in (pygame.K_0, pygame.K_KP0):
            self.shift(0)
        elif key == pygame.K_a:
            self.auto_align(apply=True)
        return True

    def move(self, d: int):
        if not self.files:
            return
        self.sel = max(0, min(len(self.files) - 1, self.sel + d))
        if self.sel < self.scroll:
            self.scroll = self.sel
        elif self.sel >= self.scroll + LIST_ROWS:
            self.scroll = self.sel - LIST_ROWS + 1

    # ------------------------------------------------------------ desenho
    def draw(self, s: pygame.Surface, fonts):
        self.poll()
        font, small, row, mid = fonts
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((10, 12, 18, 215))
        s.blit(veil, (0, 0))
        box = pygame.Rect(0, 0, 940, 560)
        box.center = (W / 2, H / 2)
        pygame.draw.rect(s, (26, 29, 42), box, border_radius=16)
        pygame.draw.rect(s, GRID_C, box, 2, border_radius=16)
        x, y = box.left + 32, box.top + 24
        s.blit(mid.render(tt("Letra sincronizada"), True, TEXT), (x, y))
        sub = self.entry.title + (f" — {self.entry.artist}" if self.entry.artist else "")
        _blit_fit(s, font.render(sub, True, MUTED), (x, y + 32), box.width - 64)
        y += 74

        st = self.status
        if st is None or st.path is None:
            txt = tt("Sem letra") + (tt(" — a letra que vem com a música está desativada")
                                 if st is not None and st.disabled else "")
            s.blit(row.render(txt, True, MUTED), (x, y))
        else:
            kind = tt("palavra por palavra") if st.words else tt("linha por linha")
            _blit_fit(s, row.render(tt("Letra: {0}", st.source), True, TEXT), (x, y), box.width - 64)
            s.blit(small.render(tt("{0} linhas · {1}", st.lines, kind), True, MUTED), (x, y + 26))
            off = st.offset_ms
            if off == 0:
                desc = tt("sem deslocamento")
            else:
                desc = tt("{0:.2f} s mais {1}", abs(off) / 1000, tt("cedo") if off > 0 else tt("tarde")).replace(".", decimal_mark())
            ot = font.render(tt("Deslocamento: {0}", desc), True, ACCENT if off else TEXT)
            s.blit(ot, (x, y + 50))
            if self.suggestion is not None:
                a, _t = self.suggestion
                sg = font.render(tt("sugestão: {0} (confiança {1}) — A aplica", a.describe(), tt(a.confidence)),
                                 True, OK if a.confidence != "baixa" else WARN)
                s.blit(sg, (x + ot.get_width() + 28, y + 50))
            elif self._align is not None:
                s.blit(font.render(tt("calculando o ajuste…"), True, MUTED), (x + ot.get_width() + 28, y + 50))
            h = small.render(tt("←  mais cedo     →  mais tarde     (SHIFT: {0} ms)     0  "
                                 "zerar     A  ajuste automático     DEL  remover", BIG_STEP_MS), True, MUTED)
            s.blit(h, (x, y + 74))
        y += 112

        pygame.draw.line(s, GRID_C, (x, y), (box.right - 32, y))
        y += 12
        s.blit(font.render(tt("Adicionar ou trocar: escolha um arquivo (.lrc, ou YAML/JSON "
                              "do LRCLIB)"),
                           True, TEXT), (x, y))
        y += 30
        rows_top = y
        if not self.files:
            s.blit(small.render(tt("Nenhum arquivo de letra em Downloads, Área de Trabalho, "
                                   "Documentos ou na pasta da música."), True, MUTED), (x, y + 6))
            s.blit(small.render(tt("Baixe o .lrc (ex.: lrclib.net) ou use Ctrl+O para "
                                   "procurar."),
                                True, MUTED), (x, y + 26))
        home = os.path.expanduser("~")
        now = time.time()
        for i in range(self.scroll, min(len(self.files), self.scroll + LIST_ROWS)):
            p = self.files[i]
            r = pygame.Rect(x - 10, rows_top + (i - self.scroll) * 34, box.width - 44, 30)
            if i == self.sel:
                pygame.draw.rect(s, (44, 50, 74), r, border_radius=8)
                pygame.draw.rect(s, ACCENT, r, 1, border_radius=8)
            name = font.render(os.path.basename(p), True, TEXT)
            folder = os.path.dirname(p)
            folder = "~" + folder[len(home):] if folder.startswith(home) else folder
            try:
                age = _age(now - os.path.getmtime(p))
            except OSError:
                age = ""
            meta = small.render(f"{folder}   ·   {age}", True, dim(MUTED, 0.8))
            maxw = r.width - meta.get_width() - 40
            if name.get_width() > maxw:
                s.blit(name, (r.left + 12, r.top + 5), pygame.Rect(0, 0, maxw, name.get_height()))
            else:
                s.blit(name, (r.left + 12, r.top + 5))
            s.blit(meta, (r.right - meta.get_width() - 12, r.top + 8))
        if len(self.files) > LIST_ROWS:
            more = small.render(tt("{0}–{1} de {2}", self.scroll + 1, min(len(self.files), self.scroll + LIST_ROWS), len(self.files)), True, MUTED)
            s.blit(more, (box.right - 32 - more.get_width(), rows_top - 26))

        foot = small.render(tt("↑↓ escolher   ·   ENTER usar este arquivo   ·   Ctrl+O "
                               "procurar em outra pasta   ·   ESC fechar"), True, MUTED)
        s.blit(foot, (box.centerx - foot.get_width() / 2, box.bottom - 30))
        text, col, until = self.message
        if text and time.perf_counter() < until:
            ts = font.render(text, True, col)
            b = pygame.Rect(0, 0, ts.get_width() + 32, 34)
            b.midbottom = (box.centerx, box.bottom - 44)
            pygame.draw.rect(s, (40, 44, 62), b, border_radius=17)
            s.blit(ts, (b.left + 16, b.top + 8))


def _blit_fit(s, surf, pos, maxw):
    """Desenha cortando com "…" se passar da largura."""
    if surf.get_width() <= maxw:
        s.blit(surf, pos)
        return
    s.blit(surf, pos, pygame.Rect(0, 0, maxw - 14, surf.get_height()))
    pygame.draw.circle(s, MUTED, (pos[0] + maxw - 6, pos[1] + surf.get_height() - 6), 1)
    pygame.draw.circle(s, MUTED, (pos[0] + maxw - 2, pos[1] + surf.get_height() - 6), 1)
    pygame.draw.circle(s, MUTED, (pos[0] + maxw + 2, pos[1] + surf.get_height() - 6), 1)


def _age(secs: float) -> str:
    if secs < 120:
        return "agora"
    if secs < 3600:
        return tt("há {0} min", int(secs // 60))
    if secs < 86400:
        return tt("há {0} h", int(secs // 3600))
    d = int(secs // 86400)
    return tt("há {0} dia", d) if d == 1 else tt("há {0} dias", d)


_TK_PICKER = r"""
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw()
p = filedialog.askopenfilename(title="Letra sincronizada", initialdir=sys.argv[1],
    filetypes=[("Letra (lrc, LRCLIB)", "*.lrc *.LRC *.yaml *.yml *.json"), ("Todos", "*")])
print(p or "")
"""


def pick_file_dialog(start_dir: str) -> tuple[Optional[str], str]:
    """Abre o seletor de arquivos do sistema (zenity, kdialog ou tkinter, o que houver).
    Devolve (caminho ou None, mensagem de erro)."""
    pats = " ".join(f"*{e} *{e.upper()}" for e in LYRIC_EXT)
    cmds = []
    if shutil.which("zenity"):
        cmds.append(["zenity", "--file-selection", "--title=Letra sincronizada",
                     f"--filename={start_dir.rstrip('/')}/",
                     f"--file-filter=Letra (lrc, LRCLIB) | {pats}", "--file-filter=Todos | *"])
    if shutil.which("kdialog"):
        cmds.append(["kdialog", "--title", tt("Letra sincronizada"), "--getopenfilename",
                     start_dir, tt("Letra (lrc, LRCLIB) ({0})", pats)])
    cmds.append([sys.executable, "-c", _TK_PICKER, start_dir])
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired):
            continue
        out = r.stdout.strip()
        if r.returncode == 0 and out:
            return out.splitlines()[-1], ""
        if cmd[0] != sys.executable and r.returncode in (0, 1):
            return None, ""          # usuário cancelou
        if cmd[0] == sys.executable and r.returncode == 0:
            return None, ""          # cancelou no tkinter
    return None, (tt("Não há seletor de arquivos (instale zenity ou python3-tk). Coloque o "
                     "arquivo em ~/Downloads que ele aparece na lista."))
