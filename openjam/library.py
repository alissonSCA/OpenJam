"""Biblioteca de músicas: encontra as músicas nas pastas e lê título/artista
sem carregar a música inteira (nada de analisar áudio só para montar a lista).

Pastas varridas (nesta ordem, as que existirem):
  - as passadas com --biblioteca (pode repetir) ou na variável OPENJAM_BIBLIOTECA
    (várias separadas por ':' — ';' no Windows);
  - ~/Músicas/OpenJam  e  ~/Music/OpenJam;
  - a pasta `exemplos/` do OpenJam.

Dentro delas, cada arquivo de música vira um item. Uma SUBpasta com `openjam.toml`
ou com 2+ arquivos de áudio é uma música de faixas separadas (um item só). Numa pasta
com partitura (UltraStar, MIDI, MusicXML), os áudios são o acompanhamento dela e não
aparecem sozinhos. Os metadados ficam em cache em ~/.cache/openjam/biblioteca.json.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Optional

from .importers.stems import AUDIO_EXT, _guess_title, _is_ultrastar, parse_moises
from .i18n import TDict, TRows

GP_EXT = (".gp3", ".gp4", ".gp5", ".gpx", ".gp")
SCORE_EXT = (".txt", ".mid", ".midi", ".musicxml", ".xml", ".mxl") + GP_EXT
MAX_DEPTH = 4
CACHE_VERSION = 7

# instrumentos do menu: (id, nome, disponível)
INSTRUMENTS = TRows([
    ("voz", "Voz", True),
    ("guitarra", "Guitarra", True),
    ("baixo", "Baixo", True),
    ("teclado", "Teclado", True),
    ("bateria", "Bateria", True),
])

KIND_LABEL = TDict({"ultrastar": "UltraStar", "musicxml": "MusicXML", "midi": "MIDI",
              "faixas": "Faixas", "audio": "Gravação", "demo": "Demo"})


@dataclass
class SongEntry:
    path: Optional[str]          # None = música demo embutida
    title: str
    artist: str = ""
    kind: str = "audio"          # ultrastar | musicxml | midi | faixas | audio | demo
    voices: int = 0              # 0 = desconhecido (só se sabe ao carregar)
    # qualquer melodia pode ser tocada na guitarra (etapa 1: notas soltas) e no baixo
    # (algumas oitavas abaixo: guitar.fit_to_range)
    instruments: list[str] = field(default_factory=lambda: ["voz", "guitarra", "baixo", "teclado"])
    key: str = ""                # tom, andamento e afinação (ex.: do nome dado pelo Moises)
    bpm: float = 0.0
    a4_hz: float = 0.0

    @property
    def extra(self) -> str:
        from .model import describe_extra
        return describe_extra(self.key, self.bpm, self.a4_hz)

    @property
    def kind_label(self) -> str:
        return KIND_LABEL.get(self.kind, self.kind)

    def matches(self, query: str) -> bool:
        """Todas as palavras da busca aparecem no título, artista ou nome do arquivo."""
        hay = fold(" ".join([self.title, self.artist,
                             os.path.basename(self.path or "")]))
        return all(w in hay for w in fold(query).split())


def fold(s: str) -> str:
    """Minúsculas e sem acento: 'Canção' casa com 'cancao'."""
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def default_dirs(extra: Optional[list[str]] = None) -> list[str]:
    dirs = list(extra or [])
    env = os.environ.get("OPENJAM_BIBLIOTECA")
    if env:
        dirs += [d for d in env.split(os.pathsep) if d]
    home = os.path.expanduser("~")
    dirs += [os.path.join(home, "Músicas", "OpenJam"), os.path.join(home, "Music", "OpenJam")]
    dirs.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "exemplos"))
    out, seen = [], set()
    for d in dirs:
        d = os.path.abspath(os.path.expanduser(d))
        if os.path.isdir(d) and d not in seen:
            seen.add(d); out.append(d)
    return out


# ------------------------------------------------------------------ varredura
def _is_musicxml(path: str) -> bool:
    if path.lower().endswith((".musicxml", ".mxl")):
        return True
    try:
        head = open(path, "rb").read(4000).decode("utf-8", "ignore")
    except OSError:
        return False
    return "score-partwise" in head or "score-timewise" in head


def _is_stems_folder(folder: str, files: list[str]) -> bool:
    if "openjam.toml" in files:
        return True
    return sum(f.lower().endswith(AUDIO_EXT) for f in files) >= 2


def _candidates(root: str):
    """Gera (caminho, tipo) das músicas dentro de `root`."""
    def walk(folder: str, depth: int, is_root: bool):
        try:
            files = sorted(f for f in os.listdir(folder) if not f.startswith("."))
        except OSError:
            return
        full = {f: os.path.join(folder, f) for f in files}
        if not is_root and _is_stems_folder(folder, [f for f in files if os.path.isfile(full[f])]):
            yield folder, "faixas"
            return
        has_score = False
        for f in files:
            p = full[f]
            if not os.path.isfile(p):
                continue
            low = f.lower()
            kind = None
            if low.endswith(".txt"):
                kind = "ultrastar" if _is_ultrastar(p) else None
            elif low.endswith((".mid", ".midi")):
                kind = "midi"
            elif low.endswith((".musicxml", ".mxl", ".xml")):
                kind = "musicxml" if _is_musicxml(p) else None
            elif low.endswith(".zip"):
                from .activities import is_activity_zip     # atividade do professor ≠ música
                from .avatar import is_pack_zip               # itens de avatar ≠ música
                kind = None if (is_activity_zip(p) or is_pack_zip(p)) else "faixas"
            elif low.endswith(GP_EXT):
                kind = "guitarpro"
            if kind:
                has_score = has_score or kind != "faixas"
                yield p, kind
        if not has_score:  # áudio solto (gravação monofônica) só se não for acompanhamento
            for f in files:
                if os.path.isfile(full[f]) and f.lower().endswith(AUDIO_EXT):
                    yield full[f], "audio"
        if depth < MAX_DEPTH:
            for f in files:
                if os.path.isdir(full[f]):
                    yield from walk(full[f], depth + 1, False)

    yield from walk(root, 0, True)


def _split_name(path: str) -> tuple[str, str]:
    base = os.path.splitext(os.path.basename(os.path.normpath(path)))[0]
    title, artist = _guess_title(base)
    title = title or base.replace("_", " ")
    if title.islower():
        title = title[0].upper() + title[1:]
    return title, artist


def _read_ultrastar(path: str) -> tuple[str, str, int]:
    from .importers.ultrastar import _read_text
    head: dict[str, str] = {}
    duet = set()
    for line in _read_text(path).splitlines():
        if line.startswith("#") and ":" in line:
            k, v = line[1:].split(":", 1)
            head.setdefault(k.strip().upper(), v.strip())
        elif re.match(r"P\d", line.strip()):
            duet.add(line.strip())
    t, a = _split_name(path)
    return head.get("TITLE") or t, head.get("ARTIST") or a, max(1, len(duet))


def _read_musicxml(path: str) -> tuple[str, str, int]:
    from .importers.musicxml import _read_root
    root = _read_root(path)
    t, a = _split_name(path)
    title = root.findtext("work/work-title") or root.findtext("movement-title") or t
    artist = (root.findtext("identification/creator[@type='composer']")
              or root.findtext("identification/creator") or a)
    return title.strip(), artist.strip(), len(root.findall("part-list/score-part"))


def _read_folder(path: str) -> tuple[str, str]:
    from .importers.stems import _load_manifest
    t, a = _split_name(path)
    man = {}
    if os.path.isdir(path):
        try:
            man = _load_manifest(path)
        except Exception:
            man = {}
    if not man.get("titulo"):
        # título adivinhado do nome do arquivo: a letra ([ti:]/[ar:]) é mais confiável
        lt, la = _lrc_title(path)
        if lt:
            return lt, la or a
    return man.get("titulo") or t, man.get("artista") or a


def _lrc_title(path: str) -> tuple[str, str]:
    from .lyrics import _META, resolve_song_lrc
    own, _ = resolve_song_lrc(path)
    if not own:
        return "", ""
    meta = {}
    try:
        with open(own, encoding="utf-8", errors="replace") as f:
            for line in f.read(4000).splitlines():
                m = _META.match(line.strip())
                if m:
                    meta[m.group(1).lower()] = m.group(2).strip()
    except OSError:
        pass
    return meta.get("ti", ""), meta.get("ar", "")


def describe(path: str, kind: str) -> SongEntry:
    """Lê título/artista de um item, rápido e sem levantar exceção."""
    title, artist = _split_name(path)
    voices = 0
    instruments: Optional[list[str]] = None
    try:
        if kind == "ultrastar":
            title, artist, voices = _read_ultrastar(path)
        elif kind == "musicxml":
            title, artist, voices = _read_musicxml(path)
        elif kind == "faixas":
            title, artist = _read_folder(path)
        elif kind == "guitarpro":
            from .importers.guitarpro import load_guitarpro
            song = load_guitarpro(path)
            title, artist, voices = song.title or title, song.artist or artist, len(song.voices)
            kinds = {v.instrument for v in song.voices}
            instruments = [i for i in ("voz", "guitarra", "baixo") if i in kinds] or ["guitarra"]
            if kinds - {"bateria"}:
                instruments.append("teclado")       # qualquer melodia/acorde dá para tocar
            if "bateria" in kinds:
                instruments.append("bateria")
        elif kind == "midi":
            from .importers.midi import load_midi
            song = load_midi(path)
            voices = len(song.voices)
            instruments = ["voz", "guitarra", "baixo", "teclado"]
            if any(v.instrument == "bateria" for v in song.voices):
                instruments.append("bateria")
        elif kind == "audio":
            voices = 1
    except Exception:
        pass
    info = parse_moises(os.path.splitext(os.path.basename(os.path.normpath(path)))[0])[1]
    e = SongEntry(path, title, artist, kind, voices, key=info.get("key", ""),
                  bpm=info.get("bpm", 0.0), a4_hz=info.get("hz", 0.0))
    if instruments:
        e.instruments = instruments
    return e


def _mtime(path: str) -> float:
    try:
        m = os.path.getmtime(path)
        if os.path.isdir(path):  # pasta de faixas: muda se o manifesto mudar
            toml = os.path.join(path, "openjam.toml")
            if os.path.exists(toml):
                m = max(m, os.path.getmtime(toml))
        from .lyrics import song_lrc_path
        lrc = song_lrc_path(path)   # a letra pode trazer título/artista
        if os.path.exists(lrc):
            m = max(m, os.path.getmtime(lrc))
        return m
    except OSError:
        return 0.0


def _cache_path() -> str:
    return os.path.join(os.path.expanduser("~"), ".cache", "openjam", "biblioteca.json")


def scan(dirs: list[str], cache_file: Optional[str] = None,
         with_demo: bool = True) -> list[SongEntry]:
    cache_file = cache_file or _cache_path()
    try:
        with open(cache_file, encoding="utf-8") as f:
            cache = json.load(f)
        if cache.get("v") != CACHE_VERSION:
            cache = {}
    except (OSError, ValueError):
        cache = {}
    old = cache.get("items", {})
    items: dict[str, dict] = {}
    out: list[SongEntry] = []
    seen = set()
    for d in dirs:
        for path, kind in _candidates(d):
            if path in seen:
                continue
            seen.add(path)
            mt = _mtime(path)
            c = old.get(path)
            if c and c.get("mtime") == mt and c.get("kind") == kind:
                e = SongEntry(**c["entry"])
            else:
                e = describe(path, kind)
            items[path] = {"mtime": mt, "kind": kind, "entry": asdict(e)}
            out.append(e)
    if items != old:
        try:
            os.makedirs(os.path.dirname(cache_file), exist_ok=True)
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"v": CACHE_VERSION, "items": items}, f, ensure_ascii=False)
        except OSError:
            pass
    if with_demo:
        out.append(SongEntry(None, "Ode à Alegria (demo)", "L. v. Beethoven", "demo", 2,
                             instruments=["voz"]))
        out.append(SongEntry(None, "Primeiros passos na guitarra (demo)", "OpenJam", "demo", 1,
                             instruments=["guitarra"]))
        out.append(SongEntry(None, "Primeiros passos no baixo (demo)", "OpenJam", "demo", 1,
                             instruments=["baixo"]))
        out.append(SongEntry(None, "Primeiros passos no teclado (demo)", "OpenJam", "demo", 1,
                             instruments=["teclado"]))
        out.append(SongEntry(None, "Primeiros passos na bateria (demo)", "OpenJam", "demo", 1,
                             instruments=["bateria"]))
    return out


def sort_entries(entries: list[SongEntry], by: str = "titulo") -> list[SongEntry]:
    if by == "artista":
        key = lambda e: (fold(e.artist) or "￿", fold(e.title))
    else:
        key = lambda e: (fold(e.title), fold(e.artist))
    return sorted(entries, key=key)


def search(entries: list[SongEntry], query: str, instrument: str = "voz") -> list[SongEntry]:
    return [e for e in entries if instrument in e.instruments and e.matches(query)]
