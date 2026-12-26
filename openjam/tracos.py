"""Traços de avatar do DiceBear (https://www.dicebear.com): cada aluno escolhe o traço e monta
o avatar com as peças dele.

Cada traço é um arquivo de definição (JSON) com as peças (cabelos, olhos, bocas… em desenho
vetorial), as paletas de cores e a licença. Quem desenha é o `dicebear-core` (gera o SVG) e o
`resvg-py` (SVG → PNG); os dois e o `dicebear-styles` (as definições) instalam só com pip.
Sem eles, o OpenJam segue só com o traço dele.

No avatar do aluno (ver avatar.py):
  {"traco": "open-peeps", "fundo": 3, "instrumento": "base/guitarra",
   "dicebear": {"open-peeps": {"partes": {"head": "afro", "accessories": None, …},
                               "cores": {"skin": "edb98a", …}}}}
As escolhas de cada traço ficam guardadas separadas: voltar a um traço recupera o que era.
"""
from __future__ import annotations

import io
import json
import random
from typing import Optional
from .i18n import TDict, tt

# traços oferecidos (os de licença CC BY mostram o crédito no editor e no README)
STYLES = [("open-peeps", "Open Peeps"), ("adventurer", "Adventurer"), ("micah", "Micah")]
NAMES = dict(STYLES)

PARTS_PT = TDict({"head": "Cabeça", "hair": "Cabelo", "expression": "Expressão", "eyes": "Olhos",
            "eyebrows": "Sobrancelhas", "mouth": "Boca", "nose": "Nariz", "ears": "Orelhas",
            "facialHair": "Barba", "accessories": "Acessório", "glasses": "Óculos",
            "earrings": "Brincos", "mask": "Máscara", "details": "Detalhes", "clothes": "Roupa"})
COLORS_PT = TDict({"skin": "Pele", "base": "Pele", "hair": "Cor do cabelo",
             "headContrast": "Cor do cabelo", "clothing": "Cor da roupa", "shirt": "Cor da roupa",
             "glasses": "Cor dos óculos", "earring": "Cor do brinco", "earrings": "Cor do brinco",
             "eyeShadow": "Sombra", "eyebrows": "Cor das sobrancelhas",
             "facialHair": "Cor da barba"})

_defs: dict = {}
_styles: dict = {}
_ok: Optional[bool] = None


def available() -> bool:
    """dicebear-core, dicebear-styles e resvg-py instalados?"""
    global _ok
    if _ok is None:
        try:
            import dicebear  # noqa: F401
            import dicebear_styles  # noqa: F401
            import resvg_py  # noqa: F401
            _ok = True
        except Exception:
            _ok = False
    return _ok


def definition(name: str) -> dict:
    if name not in _defs:
        import importlib.resources as r
        _defs[name] = json.loads(r.files("dicebear_styles").joinpath(name + ".json")
                                 .read_text("utf-8"))
    return _defs[name]


def _style(name: str):
    if name not in _styles:
        from dicebear import Style
        _styles[name] = Style(definition(name))
    return _styles[name]


def credit(name: str) -> str:
    """'Adventurer, de Lisa Wischofsky (CC BY 4.0)'."""
    meta = definition(name).get("meta", {})
    who = meta.get("creator", {}).get("name", "")
    lic = meta.get("license", {}).get("name", "")
    src = meta.get("source", {}).get("name", NAMES.get(name, name))
    return tt("{0}, de {1} ({2})", src, who, lic) if who else f"{src} ({lic})"


def parts(name: str) -> list[tuple[str, str, bool, list[str]]]:
    """[(peça, nome em português, opcional, variações)] — só as que têm escolha."""
    out = []
    for comp, info in definition(name).get("components", {}).items():
        variants = list(info.get("variants", {}))
        optional = "probability" in info and info["probability"] < 100
        if len(variants) > 1 or optional:
            out.append((comp, PARTS_PT.get(comp, comp), optional, variants))
    return out


def colors(name: str) -> list[tuple[str, str, list[str]]]:
    """[(cor, nome em português, valores sem '#')] — só as que têm mais de uma opção."""
    out = []
    for key, info in definition(name).get("colors", {}).items():
        vals = [v.lstrip("#").lower() for v in info.get("values", [])]
        if len(vals) > 1:
            out.append((key, COLORS_PT.get(key, key), vals))
    return out


def random_choice(name: str, rnd: Optional[random.Random] = None) -> dict:
    rnd = rnd or random.Random()
    comps = definition(name).get("components", {})
    p = {}
    for comp, _label, optional, variants in parts(name):
        prob = comps[comp].get("probability", 100)
        p[comp] = None if optional and rnd.random() * 100 >= prob else rnd.choice(variants)
    return {"partes": p, "cores": {k: rnd.choice(v) for k, _l, v in colors(name)}}


def normalize(name: str, choice: Optional[dict]) -> dict:
    """Garante uma escolha válida para o traço (peças/cores que não existem são trocadas)."""
    base = random_choice(name, random.Random(name))
    if not isinstance(choice, dict):
        return base
    pv = {c: (opt, vs) for c, _l, opt, vs in parts(name)}
    for comp, val in (choice.get("partes") or {}).items():
        if comp in pv and (val in pv[comp][1] or (val is None and pv[comp][0])):
            base["partes"][comp] = val
    cv = {k: vs for k, _l, vs in colors(name)}
    for key, val in (choice.get("cores") or {}).items():
        if key in cv and isinstance(val, str) and val.lower() in cv[key]:
            base["cores"][key] = val.lower()
    return base


def svg(name: str, choice: dict, background: str) -> str:
    """SVG do avatar, com o fundo na cor dada (sem '#')."""
    from dicebear import Avatar
    c = normalize(name, choice)
    opts: dict = {"seed": "openjam", "backgroundColor": [background.lstrip("#")]}
    comps = definition(name).get("components", {})
    for comp in comps:
        val = c["partes"].get(comp)
        if comp in c["partes"]:
            if val is None:
                opts[f"{comp}Probability"] = 0
            else:
                opts[f"{comp}Variant"] = [val]
                opts[f"{comp}Probability"] = 100
    for key, val in c["cores"].items():
        opts[f"{key}Color"] = [val]
    return Avatar(_style(name), opts).to_string()


def render(name: str, choice: dict, background: str, size: int):
    """Superfície pygame quadrada (size × size) com o avatar desenhado."""
    import pygame
    import resvg_py
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg(name, choice, background),
                                      width=size, height=size))
    return pygame.image.load(io.BytesIO(png), "avatar.png")
