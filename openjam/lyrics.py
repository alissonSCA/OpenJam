"""Letra sincronizada no formato LRC (o mais comum para letras com tempo).

Formato básico (uma marca de tempo por linha):
    [ti:Título]
    [ar:Artista]
    [offset:+200]            ← opcional, em ms (positivo = letra aparece ANTES)
    [00:12.30]Primeira linha da letra
    [00:15.80]Segunda linha
    [00:20.00][01:20.00]Refrão que se repete

Formato estendido (tempo por palavra, opcional):
    [00:12.30]<00:12.30>Primeira <00:12.90>linha <00:13.40>da <00:13.60>letra

Fontes de .lrc: LRCLIB (lrclib.net), players como foobar2000/MusicBee, ou
ferramentas de sincronização. Coloque o arquivo na pasta das faixas (ou com o
mesmo nome do arquivo da música, ex.: musica.mid + musica.lrc).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Optional

_TIME = r"(\d+):(\d+(?:[.:]\d+)?)"
_LINE_TS = re.compile(r"\[" + _TIME + r"\]")
_WORD_TS = re.compile(r"<" + _TIME + r">")
_META = re.compile(r"^\[(\w+):(.*)\]\s*$")


@dataclass
class LyricWord:
    start: float
    text: str


@dataclass
class LyricLine:
    start: float
    end: float
    text: str
    words: list[LyricWord] = field(default_factory=list)  # vazio = sem tempo por palavra

    def progress(self, t: float) -> float:
        """Fração (0..1) da linha já cantada no tempo t, por caracteres."""
        if t <= self.start:
            return 0.0
        if t >= self.end:
            return 1.0
        if self.words:
            total = len(self.text) or 1
            done = 0
            for i, w in enumerate(self.words):
                nxt = self.words[i + 1].start if i + 1 < len(self.words) else self.end
                if t >= nxt:
                    done += len(w.text)
                elif t >= w.start:
                    done += len(w.text) * (t - w.start) / max(1e-3, nxt - w.start)
                    break
                else:
                    break
            return min(1.0, done / total)
        return (t - self.start) / max(1e-3, self.end - self.start)


def _secs(m: str, s: str) -> float:
    return int(m) * 60 + float(s.replace(":", "."))


def parse_lrc(text: str) -> tuple[list[LyricLine], dict]:
    meta: dict = {}
    raw: list[tuple[float, str, list[LyricWord]]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        stamps = list(_LINE_TS.finditer(line))
        if not stamps:
            mm = _META.match(line)
            if mm:
                meta[mm.group(1).lower()] = mm.group(2).strip()
            continue
        body = line[stamps[-1].end():]
        words: list[LyricWord] = []
        wts = list(_WORD_TS.finditer(body))
        if wts:
            for i, w in enumerate(wts):
                seg_end = wts[i + 1].start() if i + 1 < len(wts) else len(body)
                words.append(LyricWord(_secs(w.group(1), w.group(2)), body[w.end():seg_end]))
            clean = "".join(w.text for w in words)
        else:
            clean = body
        clean = clean.strip()
        for st in stamps:
            t = _secs(st.group(1), st.group(2))
            if words and st is not stamps[0]:  # linha repetida: desloca as palavras
                d = t - _secs(stamps[0].group(1), stamps[0].group(2))
                ws = [LyricWord(w.start + d, w.text) for w in words]
            else:
                ws = list(words)
            raw.append((t, clean, ws))
    raw.sort(key=lambda r: r[0])
    off = float(meta.get("offset", 0) or 0) / 1000.0
    lines: list[LyricLine] = []
    for i, (t, txt, ws) in enumerate(raw):
        nxt = raw[i + 1][0] if i + 1 < len(raw) else t + 8.0
        if ws:
            # termina um pouco depois da última palavra (ou na próxima linha)
            end = min(nxt, max(ws[-1].start + 0.6, t + 0.5))
        else:
            # sem tempo por palavra: estima a duração pelo nº de palavras,
            # para a "pintura" não se arrastar durante solos instrumentais
            n = max(1, len(txt.split()))
            end = min(nxt - 0.05, t + max(1.5, 0.42 * n + 0.6))
        if not txt:   # linha vazia em LRC = fim da frase anterior
            continue
        lines.append(LyricLine(t - off, max(t - off + 0.2, end - off), txt,
                               [LyricWord(w.start - off, w.text) for w in ws]))
    return lines, meta


def load_lrc(path: str) -> tuple[list[LyricLine], dict]:
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return parse_lrc(raw.decode(enc))
        except UnicodeDecodeError:
            continue
    return parse_lrc(raw.decode("latin-1", errors="replace"))


def find_lrc(path: str) -> Optional[str]:
    """Procura um .lrc: mesmo nome do arquivo, ou o único .lrc da pasta."""
    if os.path.isdir(path):
        cands = sorted(f for f in os.listdir(path) if f.lower().endswith(".lrc"))
        return os.path.join(path, cands[0]) if cands else None
    base = os.path.splitext(path)[0]
    for ext in (".lrc", ".LRC"):
        if os.path.exists(base + ext):
            return base + ext
    return None
