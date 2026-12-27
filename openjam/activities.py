"""Atividades do professor: um .zip com `atividade.toml` + os arquivos.

O professor monta um ROTEIRO de itens, na ordem em que o aluno deve fazer:

  texto       uma instrução ("Aqueça 5 min antes")
  video       um link (YouTube ou outro) — abre no navegador, o aluno marca "visto"
  pdf         um PDF dentro do zip — abre no leitor do sistema, o aluno marca "visto"
  html        uma página interativa (um .html só) dentro do zip — abre no navegador e
              fica "vista"; o OpenJam não recebe nota dela
  exercicio   (a) um exercício do OpenJam (`id = "g-penta-la"`), com ajustes (bpm…), ou
              (b) um exercício NOVO descrito com os mesmos parâmetros dos do OpenJam
                  (guitarra: forma/notas, tônica, acordes, estilo, figura, grupos…;
                   canto: graus, durações, escala, tonalidades…)
  musica      qualquer arquivo que o OpenJam abre (MuseScore/MusicXML, Guitar Pro, MIDI,
              UltraStar, faixas separadas…), dentro do zip
  acordes     treino de acordes: acertar N acordes em até S segundos (ver drill.py)

Exercícios e músicas ficam concluídos quando o aluno atinge a `meta` (nota) — contando só
os resultados depois da importação. PDF, vídeo e página, quando o aluno marca "visto".

Segurança: o OpenJam nunca executa nada do zip (o .html roda só no navegador do aluno,
isolado como qualquer página). Na importação: nada sai da pasta de destino
(sem "../" nem caminhos absolutos), só extensões conhecidas, no máximo 300 arquivos e
500 MB, e links só http(s).

Ver docs/atividades.md para o formato completo.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field, replace
from typing import Any, Optional

try:
    import tomllib
except ModuleNotFoundError:          # Python 3.10
    import tomli as tomllib          # type: ignore

from .exercises import (LEVEL_COLORS, LEVEL_NAMES, LEVEL_ORDER, Exercise, _close_on, _cycle,
                        _repeat, _vocal, fret_midi, groups, ladder, shape_notes, up_down)
from .pitch import NOTE_NAMES_PT
from .i18n import TDict, date_short, language, tt

MANIFEST = "atividade.toml"
KINDS = ("texto", "video", "pdf", "html", "exercicio", "musica", "acordes")
SCORE_EXT = (".txt", ".mid", ".midi", ".musicxml", ".xml", ".mxl", ".gp3", ".gp4", ".gp5",
             ".gpx", ".gp")
AUDIO_EXT = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus")
ALLOWED_EXT = SCORE_EXT + AUDIO_EXT + (".pdf", ".lrc", ".toml", ".png", ".jpg", ".jpeg",
                                       ".md", ".zip", ".html", ".htm")
MAX_FILES = 300
MAX_BYTES = 500 * 1024 * 1024
DEFAULT_META = 70
INSTRUMENTS = TDict({"guitarra": "Guitarra", "voz": "Canto", "baixo": "Baixo",
                     "teclado": "Teclado", "bateria": "Bateria"})
_INST_LIST = "voz, guitarra, baixo, teclado ou bateria"
ACTIVITY_COLOR = (120, 200, 255)

FIGURAS = {"semibreve": 4, "minima": 2, "mínima": 2, "seminima": 1, "semínima": 1,
           "colcheia": 0.5, "tercina": 1 / 3, "semicolcheia": 0.25}
ESCALAS = {"maior": (0, 2, 4, 5, 7, 9, 11), "menor": (0, 2, 3, 5, 7, 8, 10),
           "menor-harmonica": (0, 2, 3, 5, 7, 8, 11), "menor-harmônica": (0, 2, 3, 5, 7, 8, 11),
           "dorico": (0, 2, 3, 5, 7, 9, 10), "dórico": (0, 2, 3, 5, 7, 9, 10),
           "mixolidio": (0, 2, 4, 5, 7, 9, 10), "mixolídio": (0, 2, 4, 5, 7, 9, 10)}
ESTILOS = ("rock", "pop", "balada", "blues", "funk", "piano")
_EN = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


class ActivityError(ValueError):
    """Problema no pacote da atividade — a mensagem é para o professor/aluno ler."""


# ------------------------------------------------------------------ notas
_NOTE_RE = re.compile(r"^\s*(do|dó|re|ré|mi|fa|fá|sol|la|lá|si|[a-g])\s*([#♯b♭]?)\s*(-?\d)?\s*$",
                      re.IGNORECASE)
_PC = {"do": 0, "dó": 0, "c": 0, "re": 2, "ré": 2, "d": 2, "mi": 4, "e": 4, "fa": 5, "fá": 5,
       "f": 5, "sol": 7, "g": 7, "la": 9, "lá": 9, "a": 9, "si": 11, "b": 11}


def parse_note(text: str, default_octave: Optional[int] = None) -> tuple[int, Optional[int]]:
    """'Lá' → (9, None); 'Ré#3' → (3, 51); 'Bb2' → (10, 46). (classe, MIDI ou None)."""
    m = _NOTE_RE.match(str(text))
    if not m:
        raise ActivityError(tt("nota desconhecida: “{0}” (use Dó, Ré#, Sib3, A, Eb4…)", text))
    pc = _PC[m.group(1).lower()]
    acc = m.group(2)
    pc = (pc + (1 if acc in ("#", "♯") else -1 if acc in ("b", "♭") else 0)) % 12
    octv = int(m.group(3)) if m.group(3) is not None else default_octave
    return pc, (None if octv is None else 12 * (octv + 1) + pc)


# --------------------------------------------------------------- estrutura
@dataclass
class Item:
    activity: "Activity"
    index: int
    kind: str
    spec: dict
    key: str
    exercise: Optional[Exercise] = None     # exercícios (do OpenJam ou novos)
    drill: Any = None                       # treino de acordes (drill.Drill)

    # --- o que a lista do menu espera (mesma "cara" de SongEntry/Exercise)
    path: Optional[str] = None
    voices: int = 1
    a4_hz: float = 0.0

    @property
    def title(self) -> str:
        t = self.spec.get("titulo")
        if t:
            return str(t)
        if self.kind == "texto":
            return _first_line(self.spec.get("texto", ""))
        if self.exercise is not None:
            return self.exercise.title
        if self.kind == "musica":
            return os.path.splitext(os.path.basename(self.spec.get("arquivo", "")))[0]
        if self.kind == "pdf":
            return os.path.basename(self.spec.get("arquivo", "PDF"))
        if self.kind == "video":
            return tt("Vídeo")
        if self.kind == "html":
            return os.path.basename(self.spec.get("arquivo", "HTML"))
        if self.kind == "acordes":
            return tt("Treino de acordes")
        return self.kind

    @property
    def artist(self) -> str:
        if self.kind == "texto":
            return tt("instrução do professor")
        if self.kind == "video":
            return tt("abre no navegador · ") + _short_url(self.spec.get("url", ""))
        if self.kind == "pdf":
            return tt("abre no leitor de PDF")
        if self.kind == "html":
            return tt("abre no navegador")
        parts = [INSTRUMENTS.get(self.instrument, self.instrument)]
        if self.drill is not None:
            from .chords import label
            return " · ".join(parts + [" ".join(label(c) for c in self.drill.chords)])
        if self.exercise is not None:
            parts.append(self.exercise.subtitle)
        if self.level:
            parts.append(tt("exigência {0}", LEVEL_NAMES[self.level]))
        return " · ".join(p for p in parts if p)

    @property
    def kind_label(self) -> str:
        return {"texto": tt("Texto"), "video": tt("Vídeo"), "pdf": "PDF", "exercicio": tt("Exercício"),
                "html": tt("Interativo"), "musica": tt("Música"), "acordes": tt("Acordes")}[self.kind]

    @property
    def tag_color(self):
        return {"texto": (180, 184, 205), "video": (255, 90, 90), "pdf": (255, 150, 60),
                "html": (120, 210, 120), "exercicio": (250, 200, 70), "musica": (150, 120, 255),
                "acordes": (90, 210, 170)}[self.kind]

    @property
    def extra(self) -> str:
        if self.drill is not None:
            return self.drill.goal_text
        if self.playable:
            return tt("meta {0}", self.meta)
        return ""

    def matches(self, query: str) -> bool:
        from .library import fold
        return all(w in fold(self.title + " " + self.artist) for w in fold(query).split())

    # --- o que o item pede
    @property
    def playable(self) -> bool:
        return self.kind in ("exercicio", "musica", "acordes")

    @property
    def external(self) -> bool:
        return self.kind in ("video", "pdf", "html")

    @property
    def instrument(self) -> str:
        if self.exercise is not None:
            return self.exercise.instrument
        if self.drill is not None:
            return self.drill.instrument
        return self.spec.get("instrumento") or self.activity.instrument or "voz"

    @property
    def level(self) -> Optional[str]:
        """Exigência fixada pelo professor (None = a do aluno)."""
        return self.spec.get("exigencia") or self.activity.exigencia

    @property
    def meta(self) -> int:
        if self.kind == "acordes":        # concluir é acertar a quantidade pedida, no tempo
            return 100
        return int(self.spec.get("meta", self.activity.meta))

    @property
    def voice(self) -> Optional[int]:
        """Voz/trilha (0, 1, …) que o aluno toca, se o professor escolheu."""
        v = self.spec.get("trilha", self.spec.get("voz"))
        return int(v) - 1 if v else None

    @property
    def file(self) -> Optional[str]:
        f = self.spec.get("arquivo")
        return os.path.join(self.activity.folder, f) if f else None

    @property
    def target(self) -> str:
        """O que abrir fora do programa (vídeo/PDF/página)."""
        return self.spec.get("url") if self.kind == "video" else (self.file or "")

    @property
    def tempo_factor(self) -> float:
        return float(self.spec.get("andamento", 1.0))

    # --- identidade para recordes
    def record_key(self, store=None) -> tuple[str, str]:
        """(base, variante) — a mesma música/exercício no OpenJam e na atividade compartilha
        o recorde quando nada foi mudado pelo professor."""
        if self.kind == "musica":
            base = store.content_key(self.file) if store is not None else "arq:" + self.key
            var = []
            if self.spec.get("bpm"):
                var.append(f"bpm={float(self.spec['bpm']):g}")
            elif abs(self.tempo_factor - 1) > 1e-6:
                var.append(f"andamento={self.tempo_factor:g}")
            return base, ",".join(var)
        sp = self.spec
        if sp.get("id") and not _is_custom(sp):
            var = f"bpm={float(sp['bpm']):g}" if sp.get("bpm") else ""
            return "ex:" + sp["id"], var
        return "atx:" + _spec_hash(sp), ""

    # --- tocar
    def build(self, sr: int = 44100):
        """Song pronta para tocar (exercício gerado ou música do zip, no andamento pedido)."""
        if self.exercise is not None:
            secs = float(self.spec.get("duracao", 90))
            return self.exercise.build(sr, seconds=secs)
        from .importers import load_song
        audio = self.spec.get("audio")
        letra = self.spec.get("letra")
        song = load_song(self.file,
                         os.path.join(self.activity.folder, audio) if audio else None,
                         os.path.join(self.activity.folder, letra) if letra else None)
        factor = self.tempo_factor
        if self.spec.get("bpm"):
            if not song.bpm:
                self.warning = tt("a música não informa o andamento: tocando no original")
                factor = 1.0
            else:
                factor = float(self.spec["bpm"]) / song.bpm
        if abs(factor - 1) > 1e-6:
            if song.has_recorded_audio:
                self.warning = tt("a música tem áudio gravado: tocando no andamento original")
            else:
                song.scale_tempo(factor)
        if self.spec.get("titulo"):
            song.title = self.spec["titulo"]
        return song

    warning: str = ""

    # --- progresso
    def status(self, store, profile: Optional[int] = None) -> dict:
        """{'done': bool, 'best': Best|None, 'seen': float|None, 'practice': s}"""
        pid = profile if profile is not None else store.current.id
        if self.kind == "texto":
            return {"done": True, "best": None, "seen": None, "practice": 0.0}
        if self.external:
            seen = store.seen(self.activity.id, pid).get(self.key)
            return {"done": seen is not None, "best": None, "seen": seen, "practice": 0.0}
        base, var = self.record_key(store)
        best = None
        levels = [self.level] if self.level else LEVEL_ORDER
        for lvl in levels:
            b = store.best(base, self.instrument, self.voice, lvl, var, pid,
                           since=self.activity.imported)
            if b is not None and (best is None or b.nota > best.nota):
                best = b
                best.level = lvl
        done = best is not None and round(best.nota) >= self.meta
        return {"done": done, "best": best, "seen": None,
                "practice": store.practice(base, self.instrument, pid)}


@dataclass
class Activity:
    id: str
    title: str
    folder: str
    teacher: str = ""
    instrument: str = ""
    due: Optional[_dt.date] = None
    description: str = ""
    exigencia: Optional[str] = None
    meta: int = DEFAULT_META
    items: list[Item] = field(default_factory=list)
    imported: float = 0.0

    # --- o que a lista do menu espera
    path: Optional[str] = None
    voices: int = 1
    a4_hz: float = 0.0
    kind: str = "atividade"

    @property
    def artist(self) -> str:
        parts = []
        if self.teacher:
            parts.append(tt("Prof. {0}", self.teacher))
        if self.due:
            parts.append(tt("prazo {0}", date_short(self.due)))
        parts.append(tt("{0} itens", len([i for i in self.items if i.kind != "texto"])))
        return " · ".join(parts)

    @property
    def kind_label(self) -> str:
        return tt("Atividade")

    @property
    def tag_color(self):
        return ACTIVITY_COLOR

    @property
    def overdue(self) -> bool:
        return self.due is not None and self.due < _dt.date.today()

    extra: str = ""

    def matches(self, query: str) -> bool:
        from .library import fold
        return all(w in fold(self.title + " " + self.teacher) for w in fold(query).split())

    @property
    def instruments(self) -> set[str]:
        """Instrumentos dos itens tocáveis (a atividade aparece na aba desses instrumentos)."""
        got = {i.instrument for i in self.items if i.playable}
        return got or ({self.instrument} if self.instrument else set())

    def for_instrument(self, instrument: str) -> bool:
        ins = self.instruments
        return not ins or instrument in ins

    def progress(self, store, profile: Optional[int] = None) -> tuple[int, int]:
        todo = [i for i in self.items if i.kind != "texto"]
        done = sum(1 for i in todo if i.status(store, profile)["done"])
        return done, len(todo)


def _first_line(s: str, n: int = 70) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def _short_url(u: str) -> str:
    u = re.sub(r"^https?://(www\.)?", "", u)
    return u if len(u) <= 40 else u[:39] + "…"


def _is_custom(sp: dict) -> bool:
    return any(k in sp for k in ("forma", "notas", "graus", "semitons"))


def _spec_hash(sp: dict) -> str:
    keep = {k: v for k, v in sp.items()
            if k not in ("meta", "titulo", "dicas", "objetivo", "resumo", "exigencia", "id")}
    return hashlib.sha1(json.dumps(keep, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ------------------------------------------------------- exercícios novos
def _level_of(sp: dict, where: str) -> str:
    lvl = str(sp.get("nivel", "intermediario")).lower().replace("á", "a").replace("ç", "c")
    lvl = {"intermedio": "intermediario"}.get(lvl, lvl)
    if lvl not in LEVEL_ORDER:
        raise ActivityError(tt("{0}: nivel deve ser iniciante, intermediario ou avancado", where))
    return lvl


def _beats_of(sp: dict, where: str, default: float = 1.0) -> float:
    fig = sp.get("figura", default)
    if isinstance(fig, str):
        key = fig.lower().strip()
        if key not in FIGURAS:
            raise ActivityError(tt("{0}: figura “{1}” desconhecida ({2})", where, fig, ', '.join(sorted(set(FIGURAS) - {'mínima', 'semínima'}))))
        return FIGURAS[key]
    try:
        b = float(fig)
    except (TypeError, ValueError):
        raise ActivityError(tt("{0}: figura deve ser um nome (colcheia…) ou tempos (0.5)", where))
    if not 0.1 <= b <= 8:
        raise ActivityError(tt("{0}: figura fora do razoável ({1} tempos)", where, b))
    return b


def _common(sp: dict, where: str, instrument: str) -> dict:
    bpm = float(sp.get("bpm", 80))
    if not 30 <= bpm <= 260:
        raise ActivityError(tt("{0}: bpm deve estar entre 30 e 260", where))
    style = sp.get("estilo", "rock" if instrument == "guitarra" else "piano")
    if style not in ESTILOS:
        raise ActivityError(tt("{0}: estilo “{1}” desconhecido ({2})", where, style, ', '.join(ESTILOS)))
    tips = sp.get("dicas", [])
    if isinstance(tips, str):
        tips = [tips]
    return {"bpm": bpm, "style": style, "tips": [str(t) for t in tips],
            "level": _level_of(sp, where)}


def _chords(sp: dict, where: str, default: list[str]) -> list[str]:
    from .backing import parse_chord
    cs = sp.get("acordes", default)
    if isinstance(cs, str):
        cs = cs.split()
    for c in cs:
        try:
            parse_chord(str(c))
        except Exception:
            raise ActivityError(tt("{0}: acorde “{1}” desconhecido (use cifra: Am, G7, F#m…)", where, c))
    return [str(c) for c in cs] or default


def guitar_exercise(sp: dict, where: str, ex_id: str) -> Exercise:
    """Exercício de guitarra descrito no manifesto (mesmos parâmetros de `_gx`)."""
    c = _common(sp, where, "guitarra")
    beats = _beats_of(sp, where, 1.0)
    each = int(sp.get("repetir", 1))
    group = int(sp.get("grupos", 0))
    bars_multiple = int(sp.get("compassos", 1))
    if not 1 <= each <= 8 or group < 0 or group > 8 or not 1 <= bars_multiple <= 32:
        raise ActivityError(tt("{0}: repetir (1–8), grupos (0–8) ou compassos (1–32) fora "
                                "do razoável", where))
    shape = None
    if "forma" in sp:
        raw = sp["forma"]
        if not isinstance(raw, dict) or not raw:
            raise ActivityError(tt("{0}: forma deve ser {{ 6 = [5, 8], 5 = [5, 7], … }}", where))
        shape = {}
        for k, frets in raw.items():
            try:
                corda = int(k)
                frets = [int(f) for f in (frets if isinstance(frets, list) else [frets])]
            except (TypeError, ValueError):
                raise ActivityError(tt("{0}: forma — corda {1}: use números de casa", where, k))
            if not 1 <= corda <= 6:
                raise ActivityError(tt("{0}: forma — corda {1} não existe (1 a 6)", where, k))
            if any(not 0 <= f <= 24 for f in frets):
                raise ActivityError(tt("{0}: forma — corda {1}: casas de 0 a 24", where, k))
            shape[corda] = sorted(set(frets))
        seq = shape_notes(shape)
        if len(seq) < 3:
            raise ActivityError(tt("{0}: a forma precisa de pelo menos 3 notas", where))
        if group and group >= len(seq):
            raise ActivityError(tt("{0}: grupos maior que o número de notas da forma", where))
        cyc = groups(seq, group) if group else up_down(seq)
    elif "notas" in sp:
        try:
            seq = [(fret_midi(int(s), int(f)), int(s), int(f)) for s, f in sp["notas"]]
        except (TypeError, ValueError):
            raise ActivityError(tt("{0}: notas deve ser [[corda, casa], [corda, casa], …]", where))
        if any(not 1 <= s <= 6 or not 0 <= f <= 24 for _m, s, f in seq):
            raise ActivityError(tt("{0}: notas — corda de 1 a 6, casa de 0 a 24", where))
        if not seq:
            raise ActivityError(tt("{0}: notas está vazia", where))
        cyc = seq                                          # a sequência, como escrita
    else:
        raise ActivityError(tt("{0}: exercício de guitarra precisa de forma ou notas", where))
    if "tonica" in sp:
        root_pc = parse_note(sp["tonica"])[0]
        if root_pc not in {m % 12 for m, _s, _f in seq}:
            raise ActivityError(tt("{0}: a tônica {1} não está nas notas do exercício", where, sp['tonica']))
    else:
        root_pc = min(seq)[0] % 12
    pcs = {m % 12 for m, _s, _f in seq}
    minor = (root_pc + 3) % 12 in pcs and (root_pc + 4) % 12 not in pcs
    chords = _chords(sp, where, [_EN[root_pc] + ("m" if minor else "")])
    m0, s0, f0 = cyc[0]

    def build(target_beats: float):
        items = _repeat(_cycle(cyc, beats, each), (m0, beats, s0, f0), target_beats,
                        bars_multiple)
        return items, chords
    title = str(sp.get("titulo") or tt("Exercício do professor"))
    return Exercise(ex_id, "guitarra", c["level"], title,
                    str(sp.get("resumo") or f"{' '.join(chords)} · {c['style']}"),
                    str(sp.get("objetivo") or tt("Exercício preparado pelo seu professor.")),
                    c["tips"], c["bpm"], c["style"], build,
                    shape=shape if shape else _shape_of(seq), root_pc=root_pc, order=0)


def _shape_of(seq) -> dict[int, list[int]]:
    out: dict[int, list[int]] = {}
    for _m, s, f in seq:
        out.setdefault(s, [])
        if f not in out[s]:
            out[s].append(f)
    return out


def voice_exercise(sp: dict, where: str, ex_id: str) -> Exercise:
    """Vocalise descrito no manifesto (mesmos parâmetros de `_vx`/`_vocal`)."""
    c = _common(sp, where, "voz")
    scale_name = str(sp.get("escala", "maior")).lower()
    if scale_name not in ESCALAS:
        raise ActivityError(tt("{0}: escala “{1}” desconhecida ({2})", where, scale_name, ', '.join(k for k in ESCALAS if k.isascii())))
    scale = ESCALAS[scale_name]
    if "graus" in sp:
        try:
            pattern = [None if int(g) == 0 else int(g) for g in sp["graus"]]
        except (TypeError, ValueError):
            raise ActivityError(tt("{0}: graus deve ser uma lista de números (0 = pausa)", where))
        if any(p is not None and not 1 <= p <= 15 for p in pattern):
            raise ActivityError(tt("{0}: graus de 1 a 15 (8 = oitava; 0 = pausa)", where))
    else:
        try:
            pattern = [(int(x),) for x in sp["semitons"]]
        except (TypeError, ValueError):
            raise ActivityError(tt("{0}: semitons deve ser uma lista de números", where))
    durs = sp.get("duracoes")
    if durs is None:
        durs = [_beats_of(sp, where, 1.0)] * len(pattern)
    try:
        durs = [float(d) for d in durs]
    except (TypeError, ValueError):
        raise ActivityError(tt("{0}: duracoes deve ser uma lista de tempos (1 = semínima)", where))
    if len(durs) != len(pattern) or not pattern:
        raise ActivityError(tt("{0}: graus e duracoes precisam ter o mesmo tamanho", where))
    if any(not 0.1 <= d <= 16 for d in durs):
        raise ActivityError(tt("{0}: duracoes fora do razoável", where))
    keys = sp.get("tonalidades", "sobe-desce-meio-tom")
    top = int(sp.get("ate", 4))
    if isinstance(keys, str):
        if keys == "sobe-desce-meio-tom":
            keys = ladder(top)
        elif keys == "sobe-desce-tom":
            keys = ladder(top, 2)
        elif keys in ("fixa", "uma"):
            keys = [0]
        else:
            raise ActivityError(tt("{0}: tonalidades = sobe-desce-meio-tom, sobe-desce-tom, "
                                    "fixa ou uma lista de semitons [0, 2, 4]", where))
    try:
        keys = [int(k) for k in keys]
    except (TypeError, ValueError):
        raise ActivityError(tt("{0}: tonalidades deve ser uma lista de semitons", where))
    if not keys or any(abs(k) > 12 for k in keys) or len(keys) > 30:
        raise ActivityError(tt("{0}: tonalidades — até 30, entre −12 e +12 semitons", where))
    pc, base = parse_note(sp.get("inicio", "Dó4"), default_octave=4)
    if not 40 <= base <= 84:
        raise ActivityError(tt("{0}: inicio fora da extensão da voz", where))
    minor = scale[2] == 3
    chord = str(sp.get("acorde") or (_EN[pc] + ("m" if minor else "")))
    _chords({"acordes": [chord]}, where, [])
    rest = float(sp.get("pausa", 0))
    names = [NOTE_NAMES_PT[(base + (_deg(p, scale) if isinstance(p, int) else p[0])) % 12]
             if p is not None else "—" for p in pattern]
    title = str(sp.get("titulo") or tt("Vocalise do professor"))
    return Exercise(ex_id, "voz", c["level"], title,
                    str(sp.get("resumo") or " ".join(names)),
                    str(sp.get("objetivo") or tt("Exercício preparado pelo seu professor.")),
                    c["tips"], c["bpm"], c["style"],
                    lambda _t: _vocal(pattern, durs, keys, base=base, chord=chord, scale=scale,
                                      rest=rest),
                    pattern=" ".join(names), order=0)


def _deg(d: int, scale) -> int:
    o, i = divmod(d - 1, len(scale))
    return 12 * o + scale[i]


def make_exercise(sp: dict, where: str, default_instrument: str) -> Exercise:
    from .exercises import find
    if sp.get("id") and not _is_custom(sp):
        ex = find(str(sp["id"]))
        if ex is None:
            raise ActivityError(tt("{0}: o OpenJam não tem o exercício “{1}” (lista: python "
                                    "-m openjam --exercicios)", where, sp['id']))
        if sp.get("bpm"):
            bpm = float(sp["bpm"])
            if not 30 <= bpm <= 260:
                raise ActivityError(tt("{0}: bpm deve estar entre 30 e 260", where))
            ex = replace(ex, bpm=bpm)
        if sp.get("titulo"):
            ex = replace(ex, title=str(sp["titulo"]))
        return ex
    inst = sp.get("instrumento") or default_instrument
    ex_id = "atx-" + _spec_hash(sp)
    if inst == "guitarra":
        return guitar_exercise(sp, where, ex_id)
    if inst == "voz":
        return voice_exercise(sp, where, ex_id)
    if inst in ("teclado", "bateria"):
        raise ActivityError(tt("{0}: no {1}, por enquanto, use um exercício do OpenJam pelo "
                                "id (lista: python -m openjam --exercicios)", where, inst))
    if inst == "baixo":
        raise ActivityError(tt("{0}: no baixo, por enquanto, use uma partitura (tipo = "
                                "\"musica\", ex.: um .gp5 com a trilha de baixo)", where))
    raise ActivityError(tt("{0}: instrumento deve ser {1}", where, tt(_INST_LIST)))


# -------------------------------------------------------------- manifesto
def load(folder: str, imported: float = 0.0, check_files: bool = True) -> Activity:
    """Lê e valida `atividade.toml` numa pasta. Levanta ActivityError com TODOS os
    problemas encontrados (um por linha)."""
    mpath = os.path.join(folder, MANIFEST)
    if not os.path.exists(mpath):
        raise ActivityError(tt("não encontrei {0} no pacote", MANIFEST))
    try:
        with open(mpath, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ActivityError(tt("{0} com erro de escrita: {1}", MANIFEST, e))
    errors: list[str] = []
    title = str(data.get("titulo") or "").strip()
    if not title:
        errors.append(tt("falta o titulo da atividade"))
    instrument = str(data.get("instrumento", "")).lower().replace("canto", "voz")
    if instrument and instrument not in INSTRUMENTS:
        errors.append(tt("instrumento “{0}” — use {1}", instrument, tt(_INST_LIST)))
    due = data.get("prazo")
    if isinstance(due, str):
        try:
            due = _dt.date.fromisoformat(due)
        except ValueError:
            try:
                due = _dt.datetime.strptime(due, "%d/%m/%Y").date()
            except ValueError:
                errors.append(tt("prazo deve ser uma data: 2026-12-20 (ou \"20/12/2026\")"))
                due = None
    elif isinstance(due, _dt.datetime):
        due = due.date()
    elif due is not None and not isinstance(due, _dt.date):
        errors.append(tt("prazo deve ser uma data: 2026-12-20"))
        due = None
    exig = data.get("exigencia")
    if exig is not None and exig not in LEVEL_ORDER:
        errors.append(tt("exigencia deve ser iniciante, intermediario ou avancado"))
        exig = None
    meta = data.get("meta", DEFAULT_META)
    if not isinstance(meta, int) or not 0 <= meta <= 100:
        errors.append(tt("meta deve ser um número de 0 a 100"))
        meta = DEFAULT_META
    act_id = str(data.get("id") or "").strip()
    if act_id.startswith("openjam-"):            # pacote do OpenJam: título no idioma de agora
        own = next((p for p in builtin_packs() if p["id"] == act_id), None)
        if own is not None:
            title = own["titulo"]
            data["descricao"] = own["descricao"]
    if not act_id:
        h = hashlib.sha1(open(mpath, "rb").read()).hexdigest()[:10]
        act_id = f"{_slug(title)}-{h}"
    act = Activity(_slug(act_id, keep_case=False), title, folder, str(data.get("professor", "")),
                   instrument, due, str(data.get("descricao", "")), exig, meta,
                   imported=imported)
    raw_items = data.get("item", [])
    if not isinstance(raw_items, list) or not raw_items:
        errors.append(tt("a atividade não tem nenhum [[item]]"))
        raw_items = []
    seen_keys: dict[str, int] = {}
    for i, sp in enumerate(raw_items, 1):
        where = f"item {i}"
        if not isinstance(sp, dict):
            errors.append(tt("{0}: formato inválido", where)); continue
        kind = str(sp.get("tipo", "")).lower().replace("ú", "u").replace("í", "i")
        kind = {"exercício": "exercicio", "música": "musica", "vídeo": "video",
                "acorde": "acordes", "página": "html", "pagina": "html"}.get(kind, kind)
        if kind not in KINDS:
            errors.append(tt("{0}: tipo deve ser {1}", where, ', '.join(KINDS))); continue
        sp = dict(sp); sp["tipo"] = kind
        if sp.get("titulo"):
            where += f" (“{sp['titulo']}”)"
        base_key = str(sp.get("id_item") or _spec_hash(sp))
        n = seen_keys.get(base_key, 0); seen_keys[base_key] = n + 1
        key = base_key if n == 0 else f"{base_key}-{n}"
        item = Item(act, i - 1, kind, sp, key)
        try:
            _check_item(item, where, check_files)
        except ActivityError as e:
            errors.append(str(e)); continue
        if "exigencia" in sp and sp["exigencia"] not in LEVEL_ORDER:
            errors.append(tt("{0}: exigencia deve ser iniciante, intermediario ou avancado", where))
            continue
        if "meta" in sp and (not isinstance(sp["meta"], int) or not 0 <= sp["meta"] <= 100):
            errors.append(tt("{0}: meta deve ser um número de 0 a 100", where)); continue
        act.items.append(item)
    if errors:
        raise ActivityError("\n".join(errors))
    return act


def _check_item(item: Item, where: str, check_files: bool) -> None:
    sp = item.spec
    if item.kind == "texto":
        if not str(sp.get("texto", "")).strip():
            raise ActivityError(tt("{0}: texto vazio", where))
    elif item.kind == "video":
        url = str(sp.get("url", ""))
        if not re.match(r"^https?://\S+$", url):
            raise ActivityError(tt("{0}: url deve começar com https://", where))
    elif item.kind in ("pdf", "html", "musica"):
        rel = sp.get("arquivo")
        if not rel:
            raise ActivityError(tt("{0}: falta o arquivo", where))
        _safe_rel(rel, where)
        if item.kind == "pdf" and not rel.lower().endswith(".pdf"):
            raise ActivityError(tt("{0}: arquivo deve ser .pdf", where))
        if item.kind == "html" and not rel.lower().endswith((".html", ".htm")):
            raise ActivityError(tt("{0}: arquivo deve ser .html", where))
        if item.kind == "musica" and not (rel.lower().endswith(SCORE_EXT + AUDIO_EXT + (".zip",))
                                          or os.path.isdir(item.file or "")):
            raise ActivityError(tt("{0}: {1} não é um formato de música que o OpenJam abre", where, rel))
        for extra in ("audio", "letra"):
            if sp.get(extra):
                _safe_rel(sp[extra], where)
                if check_files and not os.path.exists(os.path.join(item.activity.folder,
                                                                   sp[extra])):
                    raise ActivityError(tt("{0}: não encontrei {1} no pacote", where, sp[extra]))
        if check_files and not os.path.exists(item.file):
            raise ActivityError(tt("{0}: não encontrei {1} no pacote", where, rel))
        if item.kind == "musica":
            f = float(sp.get("andamento", 1.0))
            if not 0.25 <= f <= 2.0:
                raise ActivityError(tt("{0}: andamento de 0.25 a 2.0 (1.0 = original)", where))
            if sp.get("bpm") and not 30 <= float(sp["bpm"]) <= 260:
                raise ActivityError(tt("{0}: bpm deve estar entre 30 e 260", where))
            inst = sp.get("instrumento") or item.activity.instrument
            if inst and inst not in INSTRUMENTS:
                raise ActivityError(tt("{0}: instrumento deve ser {1}", where, tt(_INST_LIST)))
    elif item.kind == "exercicio":
        item.exercise = make_exercise(sp, where, item.activity.instrument or "guitarra")
        # gera as notas de verdade (pega forma/graus impossíveis), sem o áudio do acompanhamento
        item.exercise.build(seconds=float(sp.get("duracao", 90)), audio=False)
        d = float(sp.get("duracao", 90))
        if not 15 <= d <= 600:
            raise ActivityError(tt("{0}: duracao de 15 a 600 segundos", where))
    elif item.kind == "acordes":
        from .drill import Drill, DrillError
        try:
            item.drill = Drill.from_spec(sp, item.activity.instrument or "guitarra")
        except DrillError as e:
            raise ActivityError(f"{where}: {e}")


def drill_result(it: dict) -> str:
    """"17 de 20 acordes" — o melhor resultado de um treino, num item de entrega."""
    d = it.get("treino") or {}
    return tt("{0} de {1} acordes", d.get("acertos", 0), d.get("quantidade", 0))


def _safe_rel(rel: str, where: str) -> None:
    norm = os.path.normpath(str(rel))
    if os.path.isabs(str(rel)) or norm.startswith("..") or ":" in str(rel)[:3]:
        raise ActivityError(tt("{0}: o arquivo {1} tem de estar dentro do pacote", where, rel))


def _slug(s: str, keep_case: bool = False) -> str:
    from .store import slug
    return slug(s)[:60]


# --------------------------------------------------------------- importar
def peek(zip_path: str) -> Optional[dict]:
    """Título/professor de um zip de atividade (None se não for atividade). Não extrai."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            name = _manifest_name(z)
            if name is None:
                return None
            data = tomllib.loads(z.read(name).decode("utf-8"))
        return {"titulo": str(data.get("titulo", os.path.basename(zip_path))),
                "professor": str(data.get("professor", "")), "path": zip_path}
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None


def is_activity_zip(path: str) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return _manifest_name(z) is not None
    except (OSError, zipfile.BadZipFile):
        return False


def _manifest_name(z: zipfile.ZipFile) -> Optional[str]:
    """`atividade.toml` na raiz do zip ou dentro de UMA pasta (zip feito da pasta)."""
    names = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == MANIFEST]
    names = [n for n in names if n.count("/") <= 1]
    return min(names, key=lambda n: n.count("/")) if names else None


def safe_extract(zip_path: str, dest: str) -> str:
    """Extrai com proteções e devolve a pasta onde está o atividade.toml."""
    try:
        z = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile):
        raise ActivityError(tt("o arquivo não é um .zip válido"))
    with z:
        man = _manifest_name(z)
        if man is None:
            raise ActivityError(tt("este zip não é uma atividade (falta {0})", MANIFEST))
        prefix = man[:-len(MANIFEST)]
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise ActivityError(tt("pacote com arquivos demais (máximo {0})", MAX_FILES))
        if sum(i.file_size for i in infos) > MAX_BYTES:
            raise ActivityError(tt("pacote grande demais (máximo 500 MB descompactado)"))
        root = os.path.realpath(dest)
        for info in infos:
            name = info.filename
            base = name.rsplit("/", 1)[-1]
            if base.startswith(".") or "__MACOSX" in name:
                continue
            if not name.startswith(prefix):
                continue
            rel = name[len(prefix):]
            if os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/") or ":" in rel:
                raise ActivityError(tt("caminho perigoso no zip: {0}", name))
            if not base.lower().endswith(ALLOWED_EXT):
                continue                      # ignora o que não é dado conhecido
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ActivityError(tt("link simbólico no zip: {0}", name))
            target = os.path.realpath(os.path.join(root, rel))
            if not target.startswith(root + os.sep):
                raise ActivityError(tt("caminho perigoso no zip: {0}", name))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    return dest


def import_zip(zip_path: str, store) -> Activity:
    """Importa a atividade para o aluno atual. Reimportar (mesmo id) atualiza os arquivos e
    mantém o progresso. `openjam:<id>` importa um pacote de exercícios do OpenJam."""
    if zip_path.startswith(BUILTIN_PREFIX):
        return import_builtin(zip_path[len(BUILTIN_PREFIX):], store)
    if store.current is None:
        raise ActivityError(tt("escolha um aluno antes de importar"))
    tmp = tempfile.mkdtemp(prefix="openjam-atividade-")
    try:
        safe_extract(zip_path, tmp)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return _install(tmp, store)


def _install(tmp: str, store) -> Activity:
    """Move uma atividade já extraída (pasta temporária) para os dados do aluno."""
    from .store import data_dir
    if store.current is None:
        shutil.rmtree(tmp, ignore_errors=True)
        raise ActivityError(tt("escolha um aluno antes de importar"))
    try:
        act = load(tmp)
        dest = os.path.join(data_dir(), "atividades", str(store.current.id), act.id)
        old = {a for a, _p, _t in store.activities()}
        if os.path.exists(dest):
            shutil.rmtree(dest)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(tmp, dest)
        tmp = None
        if act.id in old:          # mantém a data da 1ª importação (e o progresso)
            when = next(t for a, _p, t in store.activities() if a == act.id)
            store.db.execute("UPDATE atividades SET pasta = ? WHERE perfil = ? AND id = ?",
                             (dest, store.current.id, act.id))
            store.db.commit()
        else:
            store.add_activity(act.id, dest)
            when = next(t for a, _p, t in store.activities() if a == act.id)
        return load(dest, imported=when)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------- pacotes de exercícios do OpenJam
BUILTIN_PREFIX = "openjam:"
_BUILTIN_TEXT = {
    "guitarra": {"iniciante": "Primeiras escalas: pentatônicas, maior aberta e palhetada "
                              "alternada, em semínimas. Primeiros acordes: Em, Am, G, C, D.",
                 "intermediario": "Sequências, escala blues, menor natural e modo dórico, em "
                                  "colcheias. Trocas de acorde em semínimas e o blues com sétimas.",
                 "avancado": "Grupos de 4, 3 notas por corda, arpejos e menor harmônica."},
    "voz": {"iniciante": "Notas longas, escala de 5 notas e terças.",
            "intermediario": "Arpejos, escala maior e menor, quintas e oitavas.",
            "avancado": "Agilidade (9 notas), salto de oitava e escala cromática."},
    "teclado": {"iniciante": "Cinco dedos com cada mão e os acordes C, F e G.",
                "intermediario": "Escala de Dó maior (passagem do polegar) e arpejos."},
    "bateria": {"iniciante": "Primeiras levadas (semínimas, rock básico, balada) e as primeiras "
                             "viradas com tons e surdo.",
                "intermediario": "Pop com bumbo sincopado e o blues de 12 compassos.",
                "avancado": "Funk em semicolcheias com notas-fantasma."},
}


def builtin_packs() -> list[dict]:
    """Os exercícios do OpenJam, agrupados por instrumento e nível, como atividades que o
    aluno importa se quiser (a aba Estudar mostra só o que foi importado)."""
    from .exercises import exercises_for
    out = []
    for inst in ("guitarra", "voz", "teclado", "bateria"):
        for lvl in LEVEL_ORDER:
            exs = exercises_for(inst, lvl)
            if not exs:
                continue
            title = tt("Exercícios de {0} — {1}", INSTRUMENTS[inst].lower(), LEVEL_NAMES[lvl])
            title = title[:1].upper() + title[1:]
            out.append({"key": f"{inst}-{lvl}", "path": BUILTIN_PREFIX + f"{inst}-{lvl}",
                        "id": f"openjam-{inst}-{lvl}",
                        "titulo": title,
                        "professor": "OpenJam", "instrumento": inst, "nivel": lvl,
                        "descricao": tt(_BUILTIN_TEXT[inst][lvl]), "ids": [e.id for e in exs]})
    return out


def builtin_manifest(pack: dict) -> str:
    head = {"id": pack["id"], "titulo": pack["titulo"], "professor": pack["professor"],
            "instrumento": pack["instrumento"], "descricao": pack["descricao"], "meta": 70}
    return dump_manifest(head, [{"tipo": "exercicio", "id": i} for i in pack["ids"]])


def import_builtin(key: str, store) -> Activity:
    pack = next((p for p in builtin_packs() if p["key"] == key), None)
    if pack is None:
        raise ActivityError(tt("não existe o pacote {0} ({1})", key, ', '.join(p['key'] for p in builtin_packs())))
    tmp = tempfile.mkdtemp(prefix="openjam-atividade-")
    with open(os.path.join(tmp, MANIFEST), "w", encoding="utf-8") as f:
        f.write(builtin_manifest(pack))
    return _install(tmp, store)


def load_all(store) -> list[Activity]:
    """Atividades do aluno atual (as que não abrem mais são ignoradas com um aviso)."""
    out = []
    if store.current is None:
        return out
    for act_id, folder, when in store.activities():
        try:
            out.append(load(folder, imported=when))
        except ActivityError as e:
            print(f"Warning: activity {act_id} has a problem: {e}")
    out.sort(key=lambda a: (a.due or _dt.date.max, -a.imported))
    return out


def find_zips(dirs: list[str]) -> list[dict]:
    """Zips de atividade nas pastas comuns (Downloads, Área de Trabalho, Documentos…) e nas
    pastas da biblioteca — para a lista "Importar atividade"."""
    home = os.path.expanduser("~")
    cands = [os.path.join(home, d) for d in ("Downloads", "Transferências", "Desktop",
                                             "Área de Trabalho", "Documentos", "Documents")]
    seen, out = set(), []
    for d in cands + list(dirs):
        for root, depth in ((d, 0),):
            try:
                names = os.listdir(root)
            except OSError:
                continue
            for n in names:
                p = os.path.join(root, n)
                if n.lower().endswith(".zip") and os.path.isfile(p) and p not in seen:
                    seen.add(p)
                    info = peek(p)
                    if info:
                        info["mtime"] = os.path.getmtime(p)
                        out.append(info)
                elif depth == 0 and os.path.isdir(p) and not n.startswith("."):
                    try:
                        for n2 in os.listdir(p):
                            p2 = os.path.join(p, n2)
                            if n2.lower().endswith(".zip") and p2 not in seen:
                                seen.add(p2)
                                info = peek(p2)
                                if info:
                                    info["mtime"] = os.path.getmtime(p2)
                                    out.append(info)
                    except OSError:
                        pass
    return sorted(out, key=lambda i: -i["mtime"])


# ----------------------------------------------------- abrir fora (PDF/vídeo)
def open_external(target: str) -> None:
    """Abre um link no navegador ou um arquivo no programa padrão do sistema."""
    import subprocess
    import webbrowser

    from .display import step_aside
    step_aside()
    if re.match(r"^https?://", target):
        webbrowser.open(target)
        return
    if not os.path.exists(target):
        raise FileNotFoundError(target)
    if sys.platform.startswith("win"):
        os.startfile(target)                           # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- entrega
def _docs_dir() -> str:
    home = os.path.expanduser("~")
    for d in ("Documentos", "Documents"):
        if os.path.isdir(os.path.join(home, d)):
            return os.path.join(home, d, "OpenJam Entregas")
    return os.path.join(home, "OpenJam Entregas")


def report(act: Activity, store) -> dict:
    """Dados da entrega: o melhor de cada item, a data, o tempo praticado e o visto."""
    from . import __version__
    items = []
    for it in act.items:
        if it.kind == "texto":
            continue
        st = it.status(store)
        b = st["best"]
        items.append({
            "titulo": it.title, "tipo": it.kind, "concluido": st["done"],
            "meta": it.meta if it.playable else None,
            "melhor_nota": round(b.nota) if b else None,
            "precisao": round(b.precisao, 1) if b else None,
            "exigencia": getattr(b, "level", None) if b else None,
            "data_melhor": _iso(b.quando) if b else None,
            "minutos_praticados": round(st["practice"] / 60, 1) if it.playable else None,
            "visto_em": _iso(st["seen"]) if st["seen"] else None,
        })
        if it.drill is not None:
            n = it.drill.count
            items[-1]["treino"] = {"quantidade": n, "segundos": int(it.drill.seconds),
                                   "acertos": round(b.nota * n / 100) if b else 0}
    done, total = act.progress(store)
    return {"formato": "openjam-entrega/1", "aluno": store.current.name,
            "atividade": act.title, "atividade_id": act.id, "professor": act.teacher,
            "prazo": act.due.isoformat() if act.due else None, "gerado_em": _iso(time.time()),
            "concluidos": done, "total": total, "openjam": __version__, "itens": items}


def _iso(t: Optional[float]) -> Optional[str]:
    return _dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M") if t else None


ENTREGA_V2 = "openjam-entrega/2"


def weekly_report(store, today: Optional[_dt.date] = None) -> dict:
    """A entrega da semana: o progresso do aluno (prática por dia NESTE computador, medalhas,
    avatar) e o resultado de todas as atividades dele."""
    from . import __version__
    from .medals import earned_ids
    from .store import fmt_minutes
    p = store.current
    today = today or _dt.date.today()
    acts = []
    for act in load_all(store):
        r = report(act, store)
        acts.append({k: r[k] for k in ("atividade", "atividade_id", "professor", "prazo",
                                       "concluidos", "total", "itens")})
    st = store.streak(p.id, today)
    week = store.week_seconds(p.id, today)
    return {"formato": ENTREGA_V2, "aluno": p.name, "codigo": p.code,
            "maquina": store.machine_id(), "gerado_em": _iso(time.time()),
            "openjam": __version__,
            "progresso": {"dias": {d: round(sec, 1) for d, sec in store.local_days(p.id).items()},
                          "minutos_semana": round(week / 60, 1),
                          "texto_semana": fmt_minutes(week), "sequencia": st.days,
                          "medalhas": earned_ids(store, p.id),
                          "meta_semanal": p.weekly_goal, "avatar": p.avatar},
            "atividades": acts}


def export_report(act: Optional[Activity], store, folder: Optional[str] = None) -> str:
    """Gera a ENTREGA: uma página HTML legível (abre em qualquer navegador) com o progresso da
    semana e todas as atividades, que também carrega os dados em JSON. O professor recebe no
    OpenJam dele (arrastando o arquivo ou --receber) e junta várias com --entregas.
    `act` é aceito por compatibilidade: a entrega sempre leva todas as atividades."""
    from .medals import BY_ID
    from .store import fmt_code, slug
    data = weekly_report(store)
    folder = folder or _docs_dir()
    os.makedirs(folder, exist_ok=True)
    day = data["gerado_em"][:10]
    path = os.path.join(folder, f"entrega-{slug(data['aluno'])}-{day}.html")
    esc = html.escape
    kinds = {"texto": tt("Texto"), "video": tt("Vídeo"), "pdf": "PDF", "html": tt("Interativo"),
             "exercicio": tt("Exercício"), "musica": tt("Música"), "acordes": tt("Acordes")}
    sections = []
    for a in data["atividades"]:
        rows = []
        for it in a["itens"]:
            if it["tipo"] in ("video", "pdf", "html"):
                res = tt("visto em {0}", esc(it['visto_em'])) if it["visto_em"] else tt("não visto")
                extra = ""
            else:
                res = (tt("<b>{0}</b> (precisão {1}%) em {2}", it['melhor_nota'], it['precisao'], esc(it['data_melhor'])) if it["melhor_nota"] is not None
                       else tt("ainda não completou"))
                extra = tt("meta {0} · {1} min de prática", it['meta'], it['minutos_praticados'])
                if it.get("treino"):
                    if it["melhor_nota"] is not None:
                        res = tt("<b>{0}</b> em {1}", drill_result(it), esc(it["data_melhor"]))
                    extra = tt("em até {0} s · {1} min de prática", it["treino"]["segundos"],
                               it["minutos_praticados"])
            ok = "✔" if it["concluido"] else "—"
            rows.append(f"<tr class='{'ok' if it['concluido'] else ''}'><td>{ok}</td>"
                        f"<td>{esc(it['titulo'])}<div class='s'>{esc(kinds.get(it['tipo'], it['tipo']))}</div></td>"
                        f"<td>{res}<div class='s'>{esc(extra)}</div></td></tr>")
        sections.append(
            f"<h2>{esc(a['atividade'])}</h2><div class='s'>"
            + tt("Professor: {0} · prazo {1} · concluídos {2}", esc(a["professor"] or "—"),
                 esc(a["prazo"] or "—"), done_total(a))
            + f"</div><table>{''.join(rows)}</table>")
    prog = data["progresso"]
    medals = ", ".join(tt(BY_ID[m].name) for m in prog["medalhas"] if m in BY_ID) or "—"
    payload = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    name = esc(data["aluno"])
    made = tt("gerado em {0} pelo OpenJam {1} — para atualizar o perfil do aluno, arraste este "
              "arquivo para a janela do OpenJam do professor (ou: python -m openjam --receber "
              "ARQUIVO)", esc(data["gerado_em"]), esc(data["openjam"]))
    note = tt("Os resultados são registrados no computador do aluno; o OpenJam é aberto e roda "
              "localmente, então esta entrega não tem como provar que não foi alterada.")
    empty = "<p>" + tt("Nenhuma atividade importada.") + "</p>"
    html_lang = {"pt": "pt-BR", "es": "es-419"}.get(language(), "en")
    page = f"""<!DOCTYPE html>
<html lang="{html_lang}"><head><meta charset="utf-8">
<title>{tt('Entrega')} — {name} — {esc(day)}</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#222}}
h1{{font-size:1.5em;margin-bottom:.2em}} h2{{font-size:1.15em;margin:1.4em 0 .1em}}
.s{{color:#777;font-size:.85em}}
table{{border-collapse:collapse;width:100%;margin-top:.5em}}
td{{border-bottom:1px solid #ddd;padding:8px;vertical-align:top}}
tr.ok td:first-child{{color:#1a8a3a;font-weight:bold}} td:first-child{{width:2em;text-align:center}}
.box{{background:#f4f6fa;border-radius:8px;padding:10px 14px}}
</style></head><body>
<h1>{tt('Entrega de {0}', name)}</h1>
<div class="box"><b>{tt('Código:')}</b> {esc(fmt_code(data['codigo']))} &nbsp;·&nbsp;
<b>{tt('Prática nesta semana:')}</b> {esc(prog['texto_semana'])} &nbsp;·&nbsp;
<b>{tt('Sequência:')}</b> {tt('{0} dia(s)', prog['sequencia'])}<br><b>{tt('Medalhas:')}</b> {esc(medals)}<br>
<span class="s">{made}</span></div>
{''.join(sections) or empty}
<p class="s">{note}</p>
<script type="application/json" id="openjam-entrega">{payload}</script>
</body></html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path


def done_total(d: dict) -> str:
    return tt("{0} de {1}", d["concluidos"], d["total"])


def read_report_file(path: str) -> Optional[dict]:
    try:
        text = open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return None
    m = re.search(r'<script type="application/json" id="openjam-entrega">(.*?)</script>',
                  text, re.S)
    raw = m.group(1).replace("<\\/", "</") if m else text
    try:
        d = json.loads(raw)
    except ValueError:
        return None
    if isinstance(d, dict) and str(d.get("formato", "")).startswith("openjam-entrega"):
        d["_arquivo"] = os.path.basename(path)
        return d
    return None


def _report_files(folder: str) -> list[str]:
    out = []
    for root, _dirs, files in os.walk(folder):
        out += [os.path.join(root, n) for n in sorted(files)
                if n.lower().endswith((".html", ".htm", ".json"))]
    return out


def read_reports(folder: str) -> list[dict]:
    """Uma entrada por aluno e atividade (formato antigo e novo), com `_progresso` quando há."""
    out = []
    for path in _report_files(folder):
        d = read_report_file(path)
        if d is None:
            continue
        if d["formato"] == ENTREGA_V2:
            for a in d.get("atividades", []):
                out.append({**a, "aluno": d["aluno"], "gerado_em": d["gerado_em"],
                            "_arquivo": d["_arquivo"], "_progresso": d.get("progresso")})
        else:
            out.append(d)
    return out


def summarize_reports(folder: str, csv_path: Optional[str] = None) -> str:
    """Tabela (texto, em inglês: é do terminal) das entregas de uma pasta + CSV opcional (uma linha por aluno e item)."""
    import csv
    docs = [d for d in (read_report_file(p) for p in _report_files(folder)) if d]
    reps = read_reports(folder)
    if not docs:
        return f"No OpenJam reports in {folder}"
    lines = []
    for d in sorted((d for d in docs if d["formato"] == ENTREGA_V2),
                    key=lambda d: -d["progresso"].get("minutos_semana", 0)):
        pr = d["progresso"]
        lines.append(f"{d['aluno']}: {pr.get('texto_semana', '?')} of practice this week, "
                     f"streak {pr.get('sequencia', 0)}, {len(pr.get('medalhas', []))} medals "
                     f"(created {d['gerado_em']})")
    if lines:
        lines.append("")
    for d in sorted(reps, key=lambda d: (d["atividade"], d["aluno"].lower())):
        lines.append(f"{d['atividade']} — {d['aluno']}: {d['concluidos']}/{d['total']} "
                     f"(created {d['gerado_em']})")
        for it in d["itens"]:
            mark = "✔" if it["concluido"] else "·"
            if it["tipo"] in ("video", "pdf", "html"):
                res = f"seen {it['visto_em']}" if it["visto_em"] else "not seen"
            else:
                res = (f"score {it['melhor_nota']} (goal {it['meta']}), "
                       f"{it['minutos_praticados']} min" if it["melhor_nota"] is not None
                       else f"no result (goal {it['meta']}), {it['minutos_praticados']} min")
            lines.append(f"   {mark} {it['titulo']}: {res}")
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["atividade", "aluno", "item", "tipo", "concluido", "meta", "melhor_nota",
                        "precisao", "data_melhor", "minutos_praticados", "visto_em"])
            for d in reps:
                for it in d["itens"]:
                    w.writerow([d["atividade"], d["aluno"], it["titulo"], it["tipo"],
                                "sim" if it["concluido"] else "não", it["meta"],
                                it["melhor_nota"], it["precisao"], it["data_melhor"],
                                it["minutos_praticados"], it["visto_em"]])
        lines.append(f"\nSpreadsheet: {csv_path}")
    return "\n".join(lines).strip()


def receive(path: str, store):
    """Professor: recebe a entrega de um aluno e atualiza o perfil dele NESTE computador —
    a prática feita em casa (por dia, sem duplicar), as medalhas e o avatar. O aluno é
    achado pelo CÓDIGO (o professor cria o aluno aqui e passa o código para ele digitar em
    casa, no F2). Devolve (perfil, resumo)."""
    from .store import fmt_code, fmt_minutes
    d = read_report_file(path)
    if d is None:
        raise ActivityError(tt("este arquivo não é uma entrega do OpenJam"))
    if d["formato"] != ENTREGA_V2:
        raise ActivityError(tt("entrega de uma versão antiga do OpenJam, sem o progresso — "
                               "peça ao aluno para atualizar e gerar de novo (E na aba "
                               "Estudar)"))
    code = d.get("codigo") or ""
    p = store.find_by_code(code)
    if p is None:
        raise ActivityError(tt("nenhum aluno com o código {0} neste computador ({1}). Crie "
                                "o aluno aqui e passe o código dele para o aluno digitar em "
                                "casa (F2 → Código).", fmt_code(code) or '?', d.get('aluno', '?')))
    origin = str(d.get("maquina", ""))
    if not re.match(r"^[0-9a-f]{8,32}$", origin):
        raise ActivityError(tt("entrega sem a identificação do computador"))
    pr = d.get("progresso") or {}
    try:
        store.replace_days(p.id, origin, pr.get("dias") or {})
    except ValueError as e:
        raise ActivityError(str(e))
    prefs = p.prefs or {}
    from .medals import BY_ID
    got = sorted(set(prefs.get("medalhas_recebidas", []))
                 | {m for m in pr.get("medalhas", []) if m in BY_ID})
    upd = {"medalhas_recebidas": got, "recebido_em": time.time(),
           "ultima_entrega": {"gerado_em": d.get("gerado_em"),
                              "atividades": [[a.get("atividade"), a.get("concluidos"),
                                              a.get("total")] for a in d.get("atividades", [])]}}
    if isinstance(pr.get("avatar"), dict):
        upd["avatar"] = pr["avatar"]
    store.update_prefs(p.id, **upd)
    week = store.week_seconds(p.id)
    return store.profile(p.id), (tt("{0}: entrega de {1} recebida — {2} de prática nesta "
                                     "semana (casa + escola)", p.name, d.get('gerado_em'), fmt_minutes(week)))


# ------------------------------------------------------ para o professor
TEMPLATE = '''# Atividade do OpenJam — edite e empacote com:
#   python -m openjam --empacotar-atividade ESTA_PASTA
# Referência completa: docs/atividades.md

titulo = "Semana 3 — pentatônica"
professor = "Seu nome"
instrumento = "guitarra"          # voz, guitarra, baixo, teclado ou bateria (cada item pode trocar)
prazo = 2026-12-20                # opcional
descricao = "Foco na palhetada alternada."
# exigencia = "intermediario"     # opcional: fixa a régua da pontuação para todos os itens
meta = 70                         # nota para concluir cada exercício/música (cada item pode trocar)

[[item]]
tipo = "texto"
texto = "Aqueça 5 minutos antes: cordas soltas, devagar."

[[item]]
tipo = "video"
titulo = "Técnica de palhetada"
url = "https://www.youtube.com/watch?v=XXXXXXXXXXX"

# [[item]]
# tipo = "pdf"
# titulo = "Apostila — capítulo 2"
# arquivo = "material/apostila.pdf"

# Atividade interativa: um .html único (abre no navegador)
# [[item]]
# tipo = "html"
# titulo = "Quiz de intervalos"
# arquivo = "material/quiz.html"

# Um exercício do OpenJam (lista: python -m openjam --exercicios), mais lento
[[item]]
tipo = "exercicio"
id = "g-penta-la"
bpm = 70
meta = 80

# Um exercício NOVO, com os mesmos parâmetros dos exercícios do OpenJam
[[item]]
tipo = "exercicio"
titulo = "Pentatônica de Ré na casa 10"
nivel = "intermediario"
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"
acordes = ["Dm", "C", "Bb", "C"]
estilo = "rock"                    # rock, pop, balada, blues, funk
bpm = 80
figura = "colcheia"               # seminima, colcheia, tercina, semicolcheia
grupos = 3                         # 0 = sobe e desce; 3 = grupos de 3
dicas = ["Um dedo por casa", "Palhetada alternada"]

# Treino de acordes: acertar 20 acordes em até 30 segundos
# [[item]]
# tipo = "acordes"
# acordes = ["C", "G", "Am", "Em", "D"]
# quantidade = 20
# segundos = 30
# ordem = "aleatoria"               # ou "fixa" (na ordem da lista)
# desenho = true                    # false = mostra só o nome do acorde

# Vocalise novo (canto)
# [[item]]
# tipo = "exercicio"
# instrumento = "voz"
# titulo = "Arpejo menor"
# graus = [1, 3, 5, 8, 5, 3, 1]     # 8 = oitava, 0 = pausa
# duracoes = [1, 1, 1, 1, 1, 1, 2]  # em tempos
# escala = "menor"
# tonalidades = "sobe-desce-meio-tom"
# ate = 4
# bpm = 90

# Qualquer partitura (MuseScore/MusicXML, Guitar Pro, MIDI, UltraStar) dentro do pacote
# [[item]]
# tipo = "musica"
# arquivo = "musicas/riff.gp"
# trilha = 1                        # qual trilha/voz o aluno toca
# andamento = 0.8                   # 80% da velocidade (ou bpm = 70)
# meta = 75
'''


def write_template(folder: str) -> str:
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, MANIFEST)
    if os.path.exists(path):
        raise ActivityError(f"já existe {path}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE)
    return path


def pack(folder: str, out: Optional[str] = None) -> tuple[str, Activity]:
    """Valida a pasta e gera o .zip (só os arquivos usados + o manifesto)."""
    act = load(folder)
    used = {MANIFEST}
    for it in act.items:
        for k in ("arquivo", "audio", "letra"):
            if it.spec.get(k):
                rel = os.path.normpath(it.spec[k])
                p = os.path.join(folder, rel)
                if os.path.isdir(p):
                    for root, _d, files in os.walk(p):
                        used |= {os.path.relpath(os.path.join(root, f), folder) for f in files}
                else:
                    used.add(rel)
                    stem = os.path.splitext(rel)[0]   # letra .lrc ao lado da música
                    if os.path.exists(os.path.join(folder, stem + ".lrc")):
                        used.add(stem + ".lrc")
    from .store import slug
    out = out or os.path.join(os.path.dirname(os.path.abspath(folder)),
                              slug(act.title) + ".zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(used):
            z.write(os.path.join(folder, rel), rel.replace(os.sep, "/"))
    return out, act


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return f"{v:g}" if isinstance(v, float) else str(v)
    if isinstance(v, _dt.date):
        return v.isoformat()
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + " }"
    return json.dumps(str(v), ensure_ascii=False)


def dump_manifest(head: dict, items: list[dict]) -> str:
    lines = ["# Atividade do OpenJam (gerada por --nova-atividade)"]
    lines += [f"{k} = {_toml_value(v)}" for k, v in head.items() if v not in (None, "")]
    for it in items:
        lines += ["", "[[item]]"] + [f"{k} = {_toml_value(v)}" for k, v in it.items()
                                     if v not in (None, "")]
    return "\n".join(lines) + "\n"


def interactive_new(out_zip: Optional[str] = None, ask=input, say=print) -> Optional[str]:
    """Cria uma atividade fazendo perguntas no terminal; confere tudo e gera o .zip."""
    from .exercises import describe_all

    def q(prompt, default=None, conv=str, choices=None):
        while True:
            d = f" [{default}]" if default not in (None, "") else ""
            raw = ask(f"{prompt}{d}: ").strip()
            if not raw and default is not None:
                return default
            if not raw:
                continue
            if choices and raw not in choices:
                say(f"  choose one of: {', '.join(choices)}"); continue
            try:
                return conv(raw)
            except (ValueError, ActivityError) as e:
                say(f"  invalid value: {e}")

    def int_list(s):
        return [int(x) for x in re.split(r"[\s,;]+", s.strip()) if x]

    def float_list(s):
        return [float(x.replace(",", ".")) for x in re.split(r"[\s;]+|,(?=\s)", s.strip()) if x]

    say("New OpenJam activity — ENTER accepts the value in brackets.\n")
    head = {"titulo": q("Activity title"), "professor": q("Your name (teacher)", ""),
            "instrumento": q("Instrument (guitarra = guitar, voz = voice)", "guitarra",
                             choices=["guitarra", "voz"])}
    prazo = q("Due date (YYYY-MM-DD, empty = none)", "")
    if prazo:
        head["prazo"] = _dt.date.fromisoformat(prazo)
    head["meta"] = q("Score needed to complete each exercise (0–100)", 70, int)
    work = tempfile.mkdtemp(prefix="openjam-nova-")
    items: list[dict] = []
    menu = ("1 text  2 video  3 pdf  4 OpenJam exercise  5 new guitar exercise  "
            "6 new vocal exercise  7 score/song  8 chord drill  0 finish")
    while True:
        say("\n" + menu)
        op = q("Add", "0", choices=list("012345678"))
        it: dict = {}
        if op == "0":
            if items:
                break
            say("  add at least one item"); continue
        if op == "1":
            it = {"tipo": "texto", "texto": q("Text")}
        elif op == "2":
            it = {"tipo": "video", "titulo": q("Title", "Video"), "url": q("Link (https://…)")}
        elif op in ("3", "7"):
            src = os.path.expanduser(q("Path of the file on your computer"))
            if not os.path.exists(src):
                say("  file not found"); continue
            sub = "material" if op == "3" else "musicas"
            os.makedirs(os.path.join(work, sub), exist_ok=True)
            rel = f"{sub}/{os.path.basename(src)}"
            (shutil.copytree if os.path.isdir(src) else shutil.copy)(src, os.path.join(work, rel))
            it = {"tipo": "pdf" if op == "3" else "musica", "arquivo": rel,
                  "titulo": q("Title", os.path.splitext(os.path.basename(src))[0])}
            if op == "7":
                it["trilha"] = q("Part/voice the student plays (empty = automatic)", "", int) or None
                pct = q("Tempo in % of the original", 100, float)
                if pct != 100:
                    it["andamento"] = round(pct / 100, 3)
                it["meta"] = q("Goal (score)", head["meta"], int)
        elif op == "4":
            say(describe_all())
            it = {"tipo": "exercicio", "id": q("Exercise id")}
            bpm = q("Tempo in bpm (empty = the exercise's own)", "", float)
            if bpm:
                it["bpm"] = bpm
            it["meta"] = q("Goal (score)", head["meta"], int)
        elif op == "5":
            it = {"tipo": "exercicio", "instrumento": "guitarra", "titulo": q("Title"),
                  "nivel": q("Level", "intermediario", choices=LEVEL_ORDER)}
            say("  Shape: for each string (6 = low E … 1 = high E), the frets separated by "
                "spaces; empty = string not used.")
            forma = {}
            for corda in range(6, 0, -1):
                cs = q(f"   string {corda}", "", int_list)
                if cs:
                    forma[str(corda)] = cs
            it["forma"] = forma
            it["tonica"] = q("Root (A, D#, …)")
            it["acordes"] = q("Chords (one per bar, e.g. Am G F G)", "").split() or None
            it["estilo"] = q("Style (balada = ballad)", "rock", choices=list(ESTILOS))
            it["bpm"] = q("Tempo (bpm)", 80, float)
            it["figura"] = q("Note value (seminima = quarter, colcheia = eighth, tercina = triplet, "
                             "semicolcheia = sixteenth)", "seminima",
                             choices=["seminima", "colcheia", "tercina", "semicolcheia"])
            it["grupos"] = q("Groups (0 = up and down; 3 = groups of 3)", 0, int)
            it["meta"] = q("Goal (score)", head["meta"], int)
        elif op == "6":
            it = {"tipo": "exercicio", "instrumento": "voz", "titulo": q("Title"),
                  "nivel": q("Level", "iniciante", choices=LEVEL_ORDER),
                  "graus": q("Degrees (1 = root, 8 = octave, 0 = rest), e.g. 1 3 5 8 5 3 1",
                             conv=int_list)}
            it["duracoes"] = q("Durations in beats (same count), e.g. 1 1 1 1 1 1 2",
                               conv=float_list)
            it["escala"] = q("Scale (maior = major, menor = minor)", "maior", choices=[k for k in ESCALAS if k.isascii()])
            it["tonalidades"] = q("Keys (sobe-desce = up and down, meio-tom = semitone, fixa = fixed)", "sobe-desce-meio-tom",
                                  choices=["sobe-desce-meio-tom", "sobe-desce-tom", "fixa"])
            it["ate"] = q("Up to how many semitones above", 4, int)
            it["bpm"] = q("Tempo (bpm)", 90, float)
            it["meta"] = q("Goal (score)", head["meta"], int)
        elif op == "8":
            it = {"tipo": "acordes", "acordes": q("Chords (at least 2, e.g. C G Am Em)").split(),
                  "quantidade": q("How many chords to get right", 20, int),
                  "segundos": q("In how many seconds", 30, int)}
        it = {k: v for k, v in it.items() if v not in (None, "", [])}
        # confere o item já, para o professor corrigir na hora
        with open(os.path.join(work, MANIFEST), "w", encoding="utf-8") as f:
            f.write(dump_manifest(head, items + [it]))
        try:
            load(work)
        except ActivityError as e:
            say("  Problem: " + str(e).splitlines()[-1] + " — item discarded, try again.")
            continue
        items.append(it)
        say(f"  ok ({len(items)} items)")
    with open(os.path.join(work, MANIFEST), "w", encoding="utf-8") as f:
        f.write(dump_manifest(head, items))
    from .store import slug
    out_zip = out_zip or os.path.abspath(slug(head["titulo"]) + ".zip")
    path, act = pack(work, out_zip)
    shutil.rmtree(work, ignore_errors=True)
    say(f"\nDone: {path}  ({len(act.items)} items). Send this file to your students.")
    return path
