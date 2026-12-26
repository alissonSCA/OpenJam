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
from .i18n import tt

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
    singer: int = 0          # dueto: 1 ou 2 = quem canta a linha, 3 = os dois, 0 = não marcado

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
    raw: list[tuple[float, str, list[LyricWord], Optional[float]]] = []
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
        # marca sem texto no fim ("...palavra <00:12.00>") = fim da linha cantada
        end_mark = None
        if len(words) > 1 and not words[-1].text.strip():
            end_mark = words.pop().start
        for st in stamps:
            t = _secs(st.group(1), st.group(2))
            if words and st is not stamps[0]:  # linha repetida: desloca as palavras
                d = t - _secs(stamps[0].group(1), stamps[0].group(2))
                ws = [LyricWord(w.start + d, w.text) for w in words]
            else:
                ws = list(words)
            em = None if end_mark is None else end_mark + (ws[0].start - words[0].start if ws else 0)
            raw.append((t, clean, ws, em))
    raw.sort(key=lambda r: r[0])
    off = float(meta.get("offset", 0) or 0) / 1000.0
    lines: list[LyricLine] = []
    for i, (t, txt, ws, em) in enumerate(raw):
        nxt = raw[i + 1][0] if i + 1 < len(raw) else t + 8.0
        if ws and em is not None:
            end = min(nxt, max(em, ws[-1].start + 0.1))
        elif ws:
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


def assign_singers(lines: list[LyricLine], trechos) -> None:
    """Dueto: cada linha fica com o cantor do trecho que mais a cobre. `trechos`:
    [[início, fim, quem]] em segundos (quem: 1, 2 ou 3 = os dois)."""
    for ln in lines:
        best, cover = 0, 0.0
        end = max(ln.end, ln.start + 0.3)
        for a, b, who in trechos:
            ov = min(end, b) - max(ln.start, a)
            if ov > cover:
                best, cover = int(who), ov
        ln.singer = best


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


# ------------------------------------------------------- letra de cada música
# A letra escolhida pelo menu fica num arquivo .lrc AO LADO da música, com o mesmo
# nome ("musica.zip" → "musica.lrc"; pasta de faixas → "pasta/letra.lrc"). Esse
# arquivo tem prioridade sobre um .lrc que venha dentro do zip/pasta, e é nele que
# fica o deslocamento ([offset:...]). "Remover" uma letra que vem dentro do zip
# grava ali um .lrc vazio marcado com [openjam:sem-letra].

LYRIC_EXT = (".lrc", ".yaml", ".yml", ".json")
NO_LYRICS_TAG = "[openjam:sem-letra]"
_OFFSET_RE = re.compile(r"^\s*\[offset:\s*([+-]?\d+)\s*\]\s*$", re.I | re.M)


def song_lrc_path(song_path: str) -> str:
    """Onde fica a letra própria da música (existindo ou não)."""
    p = os.path.normpath(song_path)
    if os.path.isdir(p):
        return os.path.join(p, "letra.lrc")
    return os.path.splitext(p)[0] + ".lrc"


def _read_text(path: str) -> str:
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _packaged_lrc(song_path: str) -> Optional[tuple[str, str]]:
    """A letra que já vem com a música: (descrição, texto). Dentro do zip (lida direto
    do zip, sem extrair), indicada no openjam.toml, ou um .lrc solto na pasta."""
    own = song_lrc_path(song_path)
    if song_path.lower().endswith(".zip") and os.path.isfile(song_path):
        import zipfile
        try:
            with zipfile.ZipFile(song_path) as z:
                names = [n for n in z.namelist() if n.lower().endswith(".lrc")
                         and not os.path.basename(n).startswith(".")]
                if names:
                    n = sorted(names)[0]
                    data = z.read(n)
                    for enc in ("utf-8-sig", "cp1252", "latin-1"):
                        try:
                            return tt("dentro do zip ({0})", os.path.basename(n)), data.decode(enc)
                        except UnicodeDecodeError:
                            continue
        except (OSError, zipfile.BadZipFile):
            return None
        return None
    if os.path.isdir(song_path):
        cand = None
        man = os.path.join(song_path, "openjam.toml")
        if os.path.exists(man):
            try:
                m = re.search(r'^\s*letra\s*=\s*"([^"]+)"', open(man, encoding="utf-8").read(), re.M)
                cand = os.path.join(song_path, m.group(1)) if m else None
            except OSError:
                pass
        if not cand:
            lrcs = sorted(f for f in os.listdir(song_path)
                          if f.lower().endswith(".lrc") and os.path.join(song_path, f) != own)
            cand = os.path.join(song_path, lrcs[0]) if lrcs else None
        if cand and os.path.exists(cand) and os.path.normpath(cand) != os.path.normpath(own):
            return tt("na pasta ({0})", os.path.basename(cand)), _read_text(cand)
    return None


@dataclass
class LyricStatus:
    path: Optional[str]      # arquivo que será usado (None = sem letra)
    source: str              # descrição para mostrar
    offset_ms: int = 0       # [offset:] atual (positivo = letra mais cedo)
    lines: int = 0           # nº de linhas com tempo
    words: bool = False      # tem tempo por palavra
    disabled: bool = False   # letra do pacote desativada pelo usuário


def lyric_status(song_path: str) -> LyricStatus:
    own = song_lrc_path(song_path)
    if os.path.exists(own):
        text = _read_text(own)
        if NO_LYRICS_TAG in text:
            return LyricStatus(None, tt("nenhuma (a letra que vem com a música foi "
                                        "desativada)"),
                               disabled=True)
        lines, meta = parse_lrc(text)
        return LyricStatus(own, tt("{0} (ao lado da música)", os.path.basename(own)),
                           _offset_of(meta), len(lines), any(ln.words for ln in lines))
    pk = _packaged_lrc(song_path)
    if pk:
        lines, meta = parse_lrc(pk[1])
        return LyricStatus(own, pk[0], _offset_of(meta), len(lines), any(ln.words for ln in lines))
    return LyricStatus(None, "nenhuma")


def _offset_of(meta: dict) -> int:
    try:
        return int(float(meta.get("offset", 0) or 0))
    except ValueError:
        return 0


def resolve_song_lrc(song_path: str) -> tuple[Optional[str], bool]:
    """(.lrc próprio da música se existir, letra desativada?)."""
    own = song_lrc_path(song_path)
    if os.path.exists(own):
        try:
            if NO_LYRICS_TAG in _read_text(own):
                return None, True
        except OSError:
            return None, False
        return own, False
    return None, False


def convert_to_lrc(path: str) -> str:
    """Lê um arquivo de letra e devolve o texto LRC. Aceita .lrc e o que o LRCLIB
    (lrclib.net) oferece: o YAML com tempo por palavra ("lyricsfile") e o JSON da API
    (campos syncedLyrics/lyricsfile). Levanta ValueError se não houver tempos."""
    text = _read_text(path)
    stripped = text.lstrip()
    lrc = None
    if stripped.startswith("{"):
        import json
        try:
            d = json.loads(stripped)
        except ValueError:
            d = None
        if isinstance(d, dict):
            if d.get("lyricsfile"):
                lrc = _lyricsfile_to_lrc(d["lyricsfile"])
            elif d.get("syncedLyrics"):
                lrc = d["syncedLyrics"]
                meta = "".join(f"[{tag}:{d[k]}]\n" for k, tag in
                               (("trackName", "ti"), ("artistName", "ar"), ("albumName", "al"))
                               if d.get(k))
                lrc = meta + lrc
    elif re.search(r"^lines:\s*$", text, re.M) and "start_ms" in text:
        lrc = _lyricsfile_to_lrc(text)
    else:
        lrc = text
    if lrc is None:
        raise ValueError(tt("não encontrei uma letra sincronizada nesse arquivo"))
    lines, _ = parse_lrc(lrc)
    if not lines:
        raise ValueError(tt("o arquivo não tem linhas com tempo ([mm:ss.xx])"))
    return lrc


def _fmt(ms: float) -> str:
    ms = max(0, int(round(ms)))
    m, s = divmod(ms / 1000.0, 60)
    return f"{int(m):02d}:{s:05.2f}"


def _lyricsfile_to_lrc(src) -> str:
    """YAML/dict "lyricsfile" do LRCLIB (linhas com start_ms/end_ms e palavras) → LRC
    estendido, com tempo por palavra."""
    if isinstance(src, str):
        try:
            import yaml
        except ImportError:
            raise ValueError(tt("para ler esse YAML do LRCLIB instale o PyYAML (pip install "
                                "pyyaml) ou baixe o .lrc"))
        d = yaml.safe_load(src)
    else:
        d = src
    if not isinstance(d, dict) or not d.get("lines"):
        raise ValueError(tt("não encontrei 'lines' no arquivo"))
    md = d.get("metadata") or {}
    out = [f"[{tag}:{md[k]}]" for k, tag in (("title", "ti"), ("artist", "ar"), ("album", "al"))
           if md.get(k)]
    lines = d["lines"]
    for i, ln in enumerate(lines):
        words = ln.get("words") or []
        start = ln.get("start_ms", words[0]["start_ms"] if words else 0)
        if words:
            body = "".join(f"<{_fmt(w['start_ms'])}>{w['text']}" for w in words).rstrip()
            if ln.get("end_ms"):
                body += f" <{_fmt(ln['end_ms'])}>"
        else:
            body = ln.get("text", "")
        out.append(f"[{_fmt(start)}]{body}")
        end = ln.get("end_ms")
        nxt = lines[i + 1].get("start_ms") if i + 1 < len(lines) else None
        if end and (nxt is None or nxt - end > 1500):   # pausa longa: limpa a tela
            out.append(f"[{_fmt(end)}]")
    return "\n".join(out) + "\n"


def _write(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _set_offset_text(text: str, offset_ms: int) -> str:
    text = _OFFSET_RE.sub("", text).lstrip("\n")
    if offset_ms:
        text = f"[offset:{offset_ms:+d}]\n" + text
    return text


def set_song_lrc(song_path: str, src: str) -> LyricStatus:
    """Adiciona ou troca a letra da música (copia o arquivo para o lado dela)."""
    own = song_lrc_path(song_path)
    lrc = convert_to_lrc(src)
    if os.path.exists(own) and os.path.abspath(src) != os.path.abspath(own):
        _discard(own)
    _write(own, lrc)
    return lyric_status(song_path)


def remove_song_lrc(song_path: str) -> LyricStatus:
    """Tira a letra. O .lrc ao lado da música vai para ~/.cache/openjam/letras_removidas
    (não é apagado); se a música traz uma letra própria (no zip/pasta), ela é desativada."""
    own = song_lrc_path(song_path)
    if os.path.exists(own):
        if NO_LYRICS_TAG not in _read_text(own):
            _discard(own)
        else:
            os.remove(own)       # já estava desativada: nada a guardar
    if _packaged_lrc(song_path):
        _write(own, NO_LYRICS_TAG + "\n")
    return lyric_status(song_path)


def set_song_offset(song_path: str, offset_ms: int) -> LyricStatus:
    """Grava o deslocamento (ms; positivo = letra mais cedo) no .lrc da música. Se a letra
    vier de dentro do zip/pasta, ela é copiada para o lado da música antes."""
    own = song_lrc_path(song_path)
    if os.path.exists(own) and NO_LYRICS_TAG not in _read_text(own):
        text = _read_text(own)
    else:
        pk = _packaged_lrc(song_path)
        if not pk:
            raise ValueError(tt("esta música não tem letra"))
        text = pk[1]
    _write(own, _set_offset_text(text, int(offset_ms)))
    return lyric_status(song_path)


def _discard(path: str) -> None:
    """Move um arquivo para ~/.cache/openjam/letras_removidas (em vez de apagar)."""
    import shutil
    import time
    d = os.path.join(os.environ.get("OPENJAM_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "openjam"),
        "letras_removidas")
    os.makedirs(d, exist_ok=True)
    shutil.move(path, os.path.join(d, time.strftime("%Y%m%d-%H%M%S-") + os.path.basename(path)))


def shift_lines(lines: list[LyricLine], seconds: float) -> None:
    """Desloca a letra já carregada (positivo = mais tarde)."""
    for ln in lines:
        ln.start += seconds; ln.end += seconds
        for w in ln.words:
            w.start += seconds


def lyric_candidates(song_path: Optional[str], extra_dirs: Optional[list[str]] = None,
                     limit: int = 40) -> list[str]:
    """Arquivos de letra para oferecer no menu: Downloads, Área de Trabalho, Documentos,
    as pastas da biblioteca e a pasta da música. Os que lembram o nome da música vêm
    primeiro; depois os mais recentes."""
    home = os.path.expanduser("~")
    dirs = [os.path.join(home, d) for d in ("Downloads", "Transferências", "Desktop",
                                            "Área de Trabalho", "Documents", "Documentos")]
    if song_path:
        dirs.insert(0, os.path.dirname(os.path.normpath(song_path)))
        if os.path.isdir(song_path):
            dirs.insert(0, song_path)
    dirs += list(extra_dirs or [])
    own = os.path.normpath(song_lrc_path(song_path)) if song_path else None
    found: dict[str, float] = {}
    seen = set()
    for d in dirs:
        d = os.path.normpath(d)
        if d in seen or not os.path.isdir(d):
            continue
        seen.add(d)
        for root, subdirs, files in os.walk(d):
            depth = root[len(d):].count(os.sep)
            subdirs[:] = [s for s in subdirs if not s.startswith(".")] if depth < 2 else []
            for f in files:
                if not f.lower().endswith(LYRIC_EXT) or f.startswith("."):
                    continue
                p = os.path.join(root, f)
                if not f.lower().endswith(".lrc") and not _looks_like_lrclib(p):
                    continue
                if os.path.normpath(p) != own:
                    try:
                        found[p] = os.path.getmtime(p)
                    except OSError:
                        pass
    words = set()
    if song_path:
        words = {w for w in re.split(r"[^a-z0-9]+", _fold(os.path.basename(song_path))) if len(w) > 2}
        words -= {"lyrics", "official", "music", "video", "major", "minor", "zip", "bpm", "the"}

    def score(p):
        name = _fold(os.path.basename(p))
        hits = sum(w in name for w in words)
        return (-hits, -found[p])
    return sorted(found, key=score)[:limit]


def _looks_like_lrclib(path: str) -> bool:
    """YAML/JSON do LRCLIB (não lista qualquer .json/.yaml da pasta Downloads)."""
    try:
        if os.path.getsize(path) > 5_000_000:
            return False
        head = open(path, "rb").read(20000).decode("utf-8", "ignore")
    except OSError:
        return False
    return ("syncedLyrics" in head or "lyricsfile" in head
            or ("start_ms" in head and re.search(r"^lines:", head, re.M) is not None))


def _fold(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def write_offset(song, delta_ms: int) -> int:
    """Soma delta_ms (positivo = mais cedo) ao [offset:] da letra da música carregada e
    grava. Devolve o deslocamento total. Letra passada com --letra: grava nesse arquivo;
    senão, no .lrc ao lado da música (copiando o do zip/pasta, se for o caso)."""
    explicit = getattr(song, "lyrics_explicit", False)
    used = getattr(song, "lyrics_path", None)
    if explicit and used:
        text = _read_text(used)
        total = _offset_of(parse_lrc(text)[1]) + int(delta_ms)
        _write(used, _set_offset_text(text, total))
        return total
    if not song.source_path:
        raise ValueError(tt("música sem arquivo"))
    total = lyric_status(song.source_path).offset_ms + int(delta_ms)
    set_song_offset(song.source_path, total)
    return total
