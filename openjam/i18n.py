"""Idiomas da interface: português (o texto original), inglês e espanhol latino-americano.

O texto no código é o português; `tt()` troca pela tradução na hora de mostrar:

    tt("Quem vai estudar?")
    tt("Nota {0:.0f}", nota)                 # nada de f-string dentro do tt

As traduções ficam em `assets/locales/en.json` e `es.json` ({texto em português: tradução}).
Texto sem tradução aparece em português — nada quebra. `tests/test_idiomas.py` confere que
todo `tt("…")` do código tem as duas traduções, com os mesmos {campos}.

O idioma é da máquina (config.json, chave "idioma"). Na primeira vez vale o do sistema;
OPENJAM_IDIOMA ou --idioma valem por cima.

Para tabelas de nomes no nível do módulo, `TDict`, `TList` e `TRows` traduzem na leitura.
O que o professor ou o aluno escreve (nomes, títulos, textos) nunca é traduzido.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager

LANGUAGES = [("pt", "Português", "PT"), ("en", "English", "EN"), ("es", "Español", "ES")]
CODES = [c for c, _n, _s in LANGUAGES]
SETTINGS_KEY = "idioma"
LOCALES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "locales")

_lang: str | None = None
_catalog: dict[str, str] = {}

_NOTES = {
    "en": ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"],
    "es": ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"],
}


def _match(tag: str | None) -> str | None:
    """'pt_BR.UTF-8', 'es-MX', 'English_United States' → 'pt', 'es', 'en'."""
    t = (tag or "").strip().lower()
    if not t or t in ("c", "posix") or t.startswith("c."):
        return None
    for code, names in (("pt", ("pt", "portug")), ("es", ("es", "spanish", "español"))):
        if any(t == n or t.startswith((n + "_", n + "-", n + ".")) or (len(n) > 2 and
               t.startswith(n)) for n in names):
            return code
    return "en"


def system_language() -> str:
    """O idioma do sistema; sem informação, português."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        got = _match(os.environ.get(var))
        if got:
            return got
    try:
        if sys.platform == "win32":
            import ctypes
            import locale
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return _match(locale.windows_locale.get(lcid)) or "pt"
        if sys.platform == "darwin":             # aberto pelo Finder não há LANG
            import subprocess
            r = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True,
                               text=True, timeout=3)
            return _match(r.stdout) or "pt"
    except Exception:
        pass
    return "pt"


def _load(code: str) -> dict[str, str]:
    if code == "pt":
        return {}
    try:
        with open(os.path.join(LOCALES, code + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def language() -> str:
    """Código do idioma atual ("pt", "en" ou "es")."""
    if _lang is None:
        from . import settings
        want = os.environ.get("OPENJAM_IDIOMA") or settings.get(SETTINGS_KEY)
        set_language(want if want in CODES else system_language(), save=False)
    return _lang


def set_language(code: str, save: bool = True) -> str:
    global _lang, _catalog
    if code not in CODES:
        raise ValueError(f"idioma desconhecido: {code} ({', '.join(CODES)})")
    _lang, _catalog = code, _load(code)
    if save:
        from . import settings
        settings.put(SETTINGS_KEY, code)
    return code


def next_language() -> str:
    """Passa para o próximo idioma (tecla F9)."""
    return set_language(CODES[(CODES.index(language()) + 1) % len(CODES)])


@contextmanager
def using(code: str):
    """Só dentro do `with`, sem salvar (o terminal é sempre em inglês)."""
    before = language()
    set_language(code, save=False)
    try:
        yield
    finally:
        set_language(before, save=False)


def tt(text: str, *args) -> str:
    """O texto no idioma atual; `args` preenchem {0}, {1}…"""
    lang = language()
    s = text if lang == "pt" else _catalog.get(text, text)
    if not args:
        return s
    try:
        return s.format(*args)
    except (IndexError, KeyError, ValueError):   # tradução com campo errado: volta ao original
        return text.format(*args)


def decimal_mark() -> str:
    """Vírgula em português; ponto em inglês e no espanhol da América Latina (México, Peru…)."""
    return "," if language() == "pt" else "."


def date_short(d) -> str:
    """Dia e mês: 26/12 (pt, es) ou 12/26 (en)."""
    return d.strftime("%m/%d" if language() == "en" else "%d/%m")


def date_full(d) -> str:
    return d.strftime("%m/%d/%Y" if language() == "en" else "%d/%m/%Y")


class TDict(dict):
    """dict cujos valores (texto) saem traduzidos."""

    def __getitem__(self, k):
        v = super().__getitem__(k)
        return tt(v) if isinstance(v, str) else v

    def get(self, k, default=None):
        return self[k] if k in self else default

    def values(self):
        return [self[k] for k in self]

    def items(self):
        return [(k, self[k]) for k in self]


class TList(list):
    """Lista de textos que saem traduzidos."""

    def __getitem__(self, i):
        v = super().__getitem__(i)
        return [tt(x) for x in v] if isinstance(i, slice) else tt(v)

    def __iter__(self):
        return (tt(x) for x in super().__iter__())

    def __reversed__(self):
        return iter(self[::-1])


class TRows(list):
    """Lista de tuplas; só a coluna `col` é texto para traduzir (as outras são ids)."""

    def __init__(self, rows, col: int = 1):
        super().__init__(rows)
        self.col = col

    def _tr(self, row):
        c = self.col
        return row[:c] + (tt(row[c]),) + row[c + 1:]

    def __getitem__(self, i):
        v = super().__getitem__(i)
        return [self._tr(r) for r in v] if isinstance(i, slice) else self._tr(v)

    def __iter__(self):
        return (self._tr(r) for r in super().__iter__())

    def __reversed__(self):
        return iter(self[::-1])


class NoteNames(list):
    """Nomes das notas: Dó Ré Mi (pt), Do Re Mi (es), C D E (en)."""

    def __init__(self, names, sharp: str = "#"):
        super().__init__(names)
        self.sharp = sharp

    def _now(self) -> list:
        ns = _NOTES.get(language())
        return [n.replace("#", self.sharp) for n in ns] if ns else list(super().__iter__())

    def __getitem__(self, i):
        return self._now()[i]

    def __iter__(self):
        return iter(self._now())
