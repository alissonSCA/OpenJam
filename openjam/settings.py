"""Preferências do usuário (nível, latência calibrada...), num JSON simples em
~/.config/openjam/config.json (ou $XDG_CONFIG_HOME/openjam; OPENJAM_CONFIG troca o arquivo).

O que é do ALUNO (nível, exigência, aba, instrumento) vai para o perfil escolhido, em
`store` (SQLite); aqui fica o que é da MÁQUINA (latência calibrada, dispositivos). Sem
perfil escolhido (linha de comando, testes antigos), tudo cai neste JSON como antes.
"""
from __future__ import annotations

import json
import os
from typing import Any


def path() -> str:
    if os.environ.get("OPENJAM_CONFIG"):
        return os.environ["OPENJAM_CONFIG"]
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "openjam", "config.json")


def load() -> dict:
    try:
        with open(path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _profile_store():
    from . import store
    if store._store is not None and store._store.current is not None:
        return store._store
    return None


def get(key: str, default: Any = None) -> Any:
    from .store import PROFILE_KEYS
    st = _profile_store() if key in PROFILE_KEYS else None
    if st is not None:
        return st.get_pref(key, default)
    return load().get(key, default)


def put(key: str, value: Any) -> None:
    from .store import PROFILE_KEYS
    st = _profile_store() if key in PROFILE_KEYS else None
    if st is not None:
        st.put_pref(key, value)
        return
    d = load()
    d[key] = value
    try:
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        tmp = path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path())
    except OSError:
        pass


def latency_key(instrument: str) -> str:
    """A latência é medida por instrumento (o caminho do sinal pode ser outro)."""
    return f"latencia_ms_{instrument}"
