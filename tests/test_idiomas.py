"""Idiomas: todo texto marcado com tt() tem inglês e espanhol, com os mesmos campos."""
import ast
import glob
import json
import os
import re

import pytest

from openjam import i18n

PKG = os.path.dirname(os.path.abspath(i18n.__file__))


def _strings():
    """{texto: arquivo} de tt("…"), TDict (valores), TList e TRows (coluna 1)."""
    out = {}
    for f in glob.glob(os.path.join(PKG, "**", "*.py"), recursive=True):
        if f.endswith("i18n.py"):
            continue
        for n in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
            if not isinstance(n, ast.Call) or not isinstance(n.func, ast.Name) or not n.args:
                continue
            a, got = n.args[0], []
            if n.func.id == "tt" and isinstance(a, ast.Constant):
                got = [a]
            elif n.func.id == "TDict" and isinstance(a, ast.Dict):
                got = a.values
            elif n.func.id == "TList" and isinstance(a, ast.List):
                got = a.elts
            elif n.func.id == "TRows" and isinstance(a, ast.List):
                got = [t.elts[1] for t in a.elts]
            for c in got:
                if isinstance(c, ast.Constant) and isinstance(c.value, str):
                    out[c.value] = os.path.basename(f)
    return out


def _catalog(code):
    with open(os.path.join(i18n.LOCALES, code + ".json"), encoding="utf-8") as f:
        return json.load(f)


def _fields(s):
    return sorted(re.findall(r"(?<!\{)\{(\d+[^{}]*)\}", s))


@pytest.fixture(autouse=True)
def _portugues():
    i18n.set_language("pt", save=False)
    yield
    i18n.set_language("pt", save=False)


@pytest.mark.parametrize("code", ["en", "es"])
def test_todo_texto_tem_traducao(code):
    cat = _catalog(code)
    falta = [f"{f}: {s}" for s, f in _strings().items() if s not in cat]
    assert not falta, f"sem tradução em {code}.json:\n" + "\n".join(falta)


@pytest.mark.parametrize("code", ["en", "es"])
def test_traducoes_tem_os_mesmos_campos(code):
    ruins = [k for k, v in _catalog(code).items() if _fields(k) != _fields(v)]
    assert not ruins, ruins


def test_exercicios_medalhas_e_avatares_traduzidos():
    from openjam import avatar as AV
    from openjam.activities import _BUILTIN_TEXT
    from openjam.medals import MEDALS
    nomes = [x for m in MEDALS for x in (m.name, m.desc)]
    nomes += [t for d in _BUILTIN_TEXT.values() for t in d.values()]
    nomes += [n for p in AV.PALETTES.values() for _c, n in p] + [c[1] for c in AV.CATEGORIES]
    nomes += [i.name for i in AV.catalog().items.values()]
    for code in ("en", "es"):
        cat = _catalog(code)
        assert not [n for n in nomes if n not in cat], code


def test_trocar_de_idioma():
    from openjam.exercises import LEVEL_NAMES, find
    from openjam.library import INSTRUMENTS
    from openjam.pitch import midi_to_name
    assert i18n.tt("Quem vai estudar?") == "Quem vai estudar?"
    assert (find("g-penta-la").level_name, midi_to_name(60, pt=True)) == ("Iniciante", "Dó4")
    i18n.set_language("en", save=False)
    assert i18n.tt("Quem vai estudar?") == "Who is going to study?"
    assert LEVEL_NAMES["avancado"] == "Advanced"
    assert find("g-penta-la").title.startswith("A minor")
    assert dict(i[:2] for i in INSTRUMENTS)["guitarra"] == "Guitar"      # o id não muda
    assert midi_to_name(60, pt=True) == "C4"
    i18n.set_language("es", save=False)
    assert i18n.tt("{0} dias", 3) == "3 días"
    assert midi_to_name(62, pt=True) == "Re4"


def test_texto_sem_traducao_volta_ao_portugues():
    i18n.set_language("en", save=False)
    assert i18n.tt("texto que não existe {0}", 1) == "texto que não existe 1"
    assert i18n.tt("chaves {soltas} ficam") == "chaves {soltas} ficam"


@pytest.mark.parametrize("tag,code", [
    ("pt_BR.UTF-8", "pt"), ("es-MX", "es"), ("es_419", "es"), ("en_US", "en"), ("de_DE", "en"),
    ("Portuguese_Brazil", "pt"), ("Spanish_Mexico", "es"), ("C", None), ("", None), (None, None)])
def test_idioma_do_sistema(tag, code):
    assert i18n._match(tag) == code


def test_idioma_salvo_na_maquina():
    from openjam import settings
    i18n.set_language("es")
    assert settings.get("idioma") == "es"
    i18n.set_language("pt")


def test_pacote_importado_muda_de_idioma(tmp_path):
    """O pacote do OpenJam foi importado em português e aparece no idioma de agora; o título
    que o professor escreveu não muda."""
    from openjam import activities as A
    from openjam.store import Store
    st = Store(str(tmp_path / "db.sqlite"))
    st.use(st.create_profile("Ana").id)
    A.import_zip("openjam:guitarra-iniciante", st)
    i18n.set_language("en", save=False)
    assert A.load_all(st)[0].title == "Guitar exercises — Beginner"
