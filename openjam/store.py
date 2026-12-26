"""Dados locais do OpenJam: perfis (alunos), resultados, recordes, tempo de prática e
atividades do professor — num SQLite em ~/.local/share/openjam/openjam.sqlite
(ou $XDG_DATA_HOME/openjam; OPENJAM_DATA troca a pasta).

O que é da MÁQUINA continua em `settings` (config.json): dispositivos e latência calibrada,
que dependem da interface de áudio e não da pessoa. O que é do ALUNO fica aqui: nível,
exigência, aba, instrumento, recordes, histórico e atividades.

Perfis não têm senha: são de conveniência, não de segurança (qualquer um no computador lê os
arquivos).

Recordes
--------
Cada resultado guarda a música (`base`: hash do conteúdo, "ex:<id>" para exercícios…),
o instrumento, a voz/trilha, a exigência e uma `variante` (ex.: andamento mudado pelo
professor). O recorde de um aluno é o melhor resultado dele nessa combinação; o recorde da
máquina é o melhor de todos os alunos. A comparação é pela NOTA mostrada (inteira): empatar
não é recorde, e o primeiro resultado já é recorde (os alunos acham graça, como no Yousician).
Só entram músicas tocadas até o fim, sem pular trechos.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Optional
from .i18n import TRows, tt

SCHEMA = """
CREATE TABLE IF NOT EXISTS perfis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
    cor INTEGER NOT NULL DEFAULT 0,
    criado REAL NOT NULL,
    usado REAL NOT NULL DEFAULT 0,
    prefs TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS resultados (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    perfil INTEGER NOT NULL REFERENCES perfis(id) ON DELETE CASCADE,
    base TEXT NOT NULL,
    instrumento TEXT NOT NULL,
    voz INTEGER NOT NULL DEFAULT 0,
    nivel TEXT NOT NULL,
    variante TEXT NOT NULL DEFAULT '',
    titulo TEXT NOT NULL DEFAULT '',
    nota REAL NOT NULL,
    precisao REAL NOT NULL,
    quando REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS resultados_chave
    ON resultados(base, instrumento, voz, nivel, variante);
CREATE TABLE IF NOT EXISTS pratica (
    perfil INTEGER NOT NULL REFERENCES perfis(id) ON DELETE CASCADE,
    base TEXT NOT NULL,
    instrumento TEXT NOT NULL,
    segundos REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (perfil, base, instrumento)
);
CREATE TABLE IF NOT EXISTS pratica_dia (
    perfil INTEGER NOT NULL REFERENCES perfis(id) ON DELETE CASCADE,
    dia TEXT NOT NULL,
    origem TEXT NOT NULL DEFAULT '',          -- computador onde foi praticado
    segundos REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (perfil, dia, origem)
);
CREATE TABLE IF NOT EXISTS atividades (
    perfil INTEGER NOT NULL REFERENCES perfis(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    pasta TEXT NOT NULL,
    importada REAL NOT NULL,
    PRIMARY KEY (perfil, id)
);
CREATE TABLE IF NOT EXISTS vistos (
    perfil INTEGER NOT NULL REFERENCES perfis(id) ON DELETE CASCADE,
    atividade TEXT NOT NULL,
    item TEXT NOT NULL,
    quando REAL NOT NULL,
    PRIMARY KEY (perfil, atividade, item)
);
CREATE TABLE IF NOT EXISTS hashes (
    caminho TEXT PRIMARY KEY,
    mtime REAL NOT NULL,
    tamanho INTEGER NOT NULL,
    hash TEXT NOT NULL
);
"""

# preferências que pertencem ao aluno (o resto do config.json é da máquina)
PROFILE_KEYS = {"nivel", "modo", "instrumento", "nivel_exercicios"}
# meta semanal de prática (minutos): (valor, nome) — 0 = sem meta
WEEKLY_GOALS = TRows([(0, "Sem meta"), (30, "Tranquila"), (60, "Regular"), (90, "Firme"),
                (150, "Puxada"), (210, "Intensa")])
STREAK_MIN_SECONDS = 60        # um dia conta para a sequência com pelo menos 1 min de prática
MAX_PROTECTIONS = 2            # proteções de sequência guardadas, no máximo
PROTECTION_DAYS = 5            # semana com 5+ dias de prática ganha 1 proteção
# código do aluno: 6 letras/números sem os que se confundem (0/O, 1/I/L)
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
COLORS = [(90, 170, 255), (255, 110, 170), (250, 210, 80), (150, 220, 110),
          (150, 120, 255), (90, 220, 210), (255, 140, 90), (220, 150, 255)]


def data_dir() -> str:
    if os.environ.get("OPENJAM_DATA"):
        return os.environ["OPENJAM_DATA"]
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local",
                                                           "share")
    return os.path.join(base, "openjam")


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s or "x"


def new_code() -> str:
    import secrets
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def normalize_code(text: str) -> str:
    """'k7m q2p' / 'K7M-Q2P' → 'K7MQ2P'. Levanta ValueError se não for um código válido."""
    c = re.sub(r"[^A-Za-z0-9]", "", text or "").upper()
    if len(c) != 6 or any(ch not in CODE_ALPHABET for ch in c):
        raise ValueError(tt("O código tem 6 letras/números, como K7M-Q2P"))
    return c


def fmt_code(code: Optional[str]) -> str:
    return f"{code[:3]}-{code[3:]}" if code else ""


@dataclass
class StreakInfo:
    days: int = 0                 # dias seguidos (os protegidos não somam, só não quebram)
    today: bool = False           # hoje já conta
    protections: int = 0          # proteções guardadas
    free_off: bool = True         # a folga desta semana ainda está disponível
    best: int = 0                 # maior sequência de todas
    protected: list = None        # dias salvos (folga ou proteção), do mais antigo ao recente

    def __iter__(self):           # compatível com `n, hoje = store.streak()`
        return iter((self.days, self.today))


@dataclass
class Profile:
    id: int
    name: str
    color: int = 0
    prefs: dict = None
    code: str = ""

    @property
    def rgb(self) -> tuple[int, int, int]:
        return COLORS[self.color % len(COLORS)]

    @property
    def avatar(self) -> Optional[dict]:
        a = (self.prefs or {}).get("avatar")
        return a if isinstance(a, dict) else None

    @property
    def weekly_goal(self) -> int:
        try:
            return int((self.prefs or {}).get("meta_semanal", 0))
        except (TypeError, ValueError):
            return 0

    @property
    def initials(self) -> str:
        parts = self.name.split()
        return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper() if parts else "?"


@dataclass
class Best:
    nota: float
    precisao: float
    quando: float
    perfil: int = 0
    nome: str = ""


@dataclass
class Outcome:
    """O que aconteceu com um resultado novo (para a tela de resultado)."""
    nota: float
    personal: bool                      # bateu (ou fez o primeiro) recorde pessoal
    machine: bool                       # é o novo recorde da máquina
    prev_personal: Optional[Best]
    prev_machine: Optional[Best]        # recorde da máquina antes deste resultado
    practice_seconds: float = 0.0       # tempo total de prática nesta música (com este)
    goal_min: int = 0                   # meta semanal do aluno (min; 0 = sem meta)
    week_before: float = 0.0            # prática da semana antes desta partida (s)
    week_after: float = 0.0             # … e depois dela
    streak_days: int = 0                # dias seguidos praticando (contando hoje)
    new_medals: list = field(default_factory=list)   # nomes das medalhas ganhas agora

    @property
    def goal_reached_now(self) -> bool:
        g = self.goal_min * 60
        return bool(g) and self.week_before < g <= self.week_after

    @property
    def passed_someone(self) -> Optional[str]:
        """Nome de quem tinha o recorde da máquina, se era outra pessoa e foi superada."""
        pm = self.prev_machine
        if self.machine and pm is not None and pm.nome and pm.perfil != self._me:
            return pm.nome
        return None

    _me: int = 0


def _r(x: float) -> int:
    return int(round(x))


class Store:
    def __init__(self, path: Optional[str] = None):
        self.path = path or os.path.join(data_dir(), "openjam.sqlite")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        # check_same_thread=False: importar/carregar roda numa thread enquanto a janela desenha
        # (o sqlite3 do Python é "serialized": a conexão pode ser compartilhada)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self._migrate_before()
        self.db.executescript(SCHEMA)
        self._migrate_after()
        self.db.commit()
        self.current: Optional[Profile] = None
        self._machine: Optional[str] = None

    def _columns(self, table: str) -> list[str]:
        return [r[1] for r in self.db.execute(f"PRAGMA table_info({table})")]

    def _migrate_before(self):
        # pratica_dia sem a coluna origem (versão anterior): recria guardando os dados
        cols = self._columns("pratica_dia")
        if cols and "origem" not in cols:
            self.db.execute("ALTER TABLE pratica_dia RENAME TO pratica_dia_antiga")
            self._old_days = True

    def _migrate_after(self):
        if getattr(self, "_old_days", False):
            self.db.execute("INSERT INTO pratica_dia (perfil, dia, origem, segundos) "
                            "SELECT perfil, dia, ?, segundos FROM pratica_dia_antiga",
                            (self.machine_id(),))
            self.db.execute("DROP TABLE pratica_dia_antiga")
        if "codigo" not in self._columns("perfis"):
            self.db.execute("ALTER TABLE perfis ADD COLUMN codigo TEXT")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS perfis_codigo ON perfis(codigo)")
        for (pid,) in self.db.execute("SELECT id FROM perfis WHERE codigo IS NULL").fetchall():
            self._assign_code(pid)

    def _assign_code(self, pid: int) -> str:
        while True:
            c = new_code()
            if not self.db.execute("SELECT 1 FROM perfis WHERE codigo = ?", (c,)).fetchone():
                self.db.execute("UPDATE perfis SET codigo = ? WHERE id = ?", (c, pid))
                return c

    def machine_id(self) -> str:
        """Identidade deste computador (fica no config.json da máquina). Separa a prática
        feita aqui da que chega de casa, para nada ser contado duas vezes."""
        if getattr(self, "_machine", None):
            return self._machine
        from . import settings
        mid = settings.load().get("maquina_id")
        if not isinstance(mid, str) or len(mid) < 8:
            import uuid
            mid = uuid.uuid4().hex[:16]
            settings.put("maquina_id", mid)
        self._machine = mid
        return mid

    def close(self):
        self.db.close()

    # ---------------------------------------------------------------- perfis
    def profiles(self) -> list[Profile]:
        rows = self.db.execute("SELECT * FROM perfis ORDER BY usado DESC, nome").fetchall()
        return [self._profile(r) for r in rows]

    @staticmethod
    def _profile(r) -> Profile:
        try:
            prefs = json.loads(r["prefs"]) or {}
        except ValueError:
            prefs = {}
        code = r["codigo"] if "codigo" in r.keys() else ""
        return Profile(r["id"], r["nome"], r["cor"], prefs, code or "")

    def profile(self, pid: int) -> Optional[Profile]:
        r = self.db.execute("SELECT * FROM perfis WHERE id = ?", (pid,)).fetchone()
        return self._profile(r) if r else None

    def find_profile(self, name: str) -> Optional[Profile]:
        r = self.db.execute("SELECT * FROM perfis WHERE nome = ?", (name.strip(),)).fetchone()
        return self._profile(r) if r else None

    def create_profile(self, name: str, prefs: Optional[dict] = None) -> Profile:
        name = " ".join(name.split())
        if not name:
            raise ValueError(tt("Digite um nome"))
        if len(name) > 40:
            raise ValueError(tt("Nome muito longo (máx. 40 letras)"))
        if self.find_profile(name):
            raise ValueError(tt("Já existe um aluno chamado {0}", name))
        n = self.db.execute("SELECT COUNT(*) FROM perfis").fetchone()[0]
        cur = self.db.execute(
            "INSERT INTO perfis (nome, cor, criado, usado, prefs) VALUES (?, ?, ?, ?, ?)",
            (name, n % len(COLORS), time.time(), 0, json.dumps(prefs or {})))
        self._assign_code(cur.lastrowid)
        self.db.commit()
        return self.profile(cur.lastrowid)

    def set_code(self, pid: int, text: str) -> str:
        """Troca o código do aluno (em casa, ele digita o código que o professor passou)."""
        code = normalize_code(text)
        other = self.find_by_code(code)
        if other and other.id != pid:
            raise ValueError(tt("O código {0} já é de {1} neste computador", fmt_code(code), other.name))
        self.db.execute("UPDATE perfis SET codigo = ? WHERE id = ?", (code, pid))
        self.db.commit()
        if self.current and self.current.id == pid:
            self.current.code = code
        return code

    def find_by_code(self, text: str) -> Optional[Profile]:
        try:
            code = normalize_code(text)
        except ValueError:
            return None
        r = self.db.execute("SELECT * FROM perfis WHERE codigo = ?", (code,)).fetchone()
        return self._profile(r) if r else None

    def rename_profile(self, pid: int, name: str) -> None:
        name = " ".join(name.split())
        if not name:
            raise ValueError(tt("Digite um nome"))
        other = self.find_profile(name)
        if other and other.id != pid:
            raise ValueError(tt("Já existe um aluno chamado {0}", name))
        self.db.execute("UPDATE perfis SET nome = ? WHERE id = ?", (name, pid))
        self.db.commit()
        if self.current and self.current.id == pid:
            self.current.name = name

    def delete_profile(self, pid: int) -> None:
        """Apaga o aluno com recordes, histórico e atividades (os arquivos também)."""
        import shutil
        for (pasta,) in self.db.execute("SELECT pasta FROM atividades WHERE perfil = ?", (pid,)):
            shutil.rmtree(pasta, ignore_errors=True)
        self.db.execute("DELETE FROM perfis WHERE id = ?", (pid,))
        self.db.commit()
        shutil.rmtree(os.path.join(data_dir(), "atividades", str(pid)), ignore_errors=True)
        if self.current and self.current.id == pid:
            self.current = None

    def use(self, pid: int) -> Profile:
        self.db.execute("UPDATE perfis SET usado = ? WHERE id = ?", (time.time(), pid))
        self.db.commit()
        self.current = self.profile(pid)
        return self.current

    def last_used(self) -> Optional[Profile]:
        ps = self.profiles()
        return ps[0] if ps else None

    def ensure_default(self, legacy: Optional[dict] = None) -> None:
        """Primeira vez: as preferências antigas (um perfil por computador) viram o
        perfil "Padrão" — nada se perde."""
        if self.db.execute("SELECT COUNT(*) FROM perfis").fetchone()[0]:
            return
        prefs = {k: v for k, v in (legacy or {}).items() if k in PROFILE_KEYS}
        self.create_profile("Padrão", prefs)

    def update_prefs(self, pid: int, **values) -> Profile:
        """Grava preferências de um aluno (qualquer um, não só o atual)."""
        p = self.profile(pid)
        prefs = dict(p.prefs or {})
        prefs.update(values)
        self.db.execute("UPDATE perfis SET prefs = ? WHERE id = ?",
                        (json.dumps(prefs, ensure_ascii=False), pid))
        self.db.commit()
        if self.current and self.current.id == pid:
            self.current.prefs = prefs
        return self.profile(pid)

    def get_pref(self, key: str, default: Any = None) -> Any:
        if self.current is None:
            return default
        return (self.current.prefs or {}).get(key, default)

    def put_pref(self, key: str, value: Any) -> None:
        if self.current is None:
            return
        self.current.prefs = dict(self.current.prefs or {})
        self.current.prefs[key] = value
        self.db.execute("UPDATE perfis SET prefs = ? WHERE id = ?",
                        (json.dumps(self.current.prefs, ensure_ascii=False), self.current.id))
        self.db.commit()

    # ------------------------------------------------------------- recordes
    def best(self, base: str, instrument: str, voice: Optional[int], level: str,
             variant: str = "", profile: Optional[int] = None,
             since: float = 0.0) -> Optional[Best]:
        """Melhor resultado (de um aluno, ou da máquina com profile=None).
        voice=None: o melhor entre todas as vozes. `since`: só resultados a partir daí."""
        sql = ("SELECT r.nota, r.precisao, r.quando, r.perfil, p.nome FROM resultados r "
               "JOIN perfis p ON p.id = r.perfil "
               "WHERE r.base = ? AND r.instrumento = ? AND r.nivel = ? AND r.variante = ?")
        args: list = [base, instrument, level, variant]
        if voice is not None:
            sql += " AND r.voz = ?"; args.append(voice)
        if profile is not None:
            sql += " AND r.perfil = ?"; args.append(profile)
        if since:
            sql += " AND r.quando >= ?"; args.append(since)
        sql += " ORDER BY r.nota DESC, r.quando ASC LIMIT 1"
        r = self.db.execute(sql, args).fetchone()
        return Best(r[0], r[1], r[2], r[3], r[4]) if r else None

    def best_any_level(self, base: str, instrument: str, profile: int,
                       variant: str = "") -> dict[str, Best]:
        """{nível: melhor} de um aluno (para listas)."""
        out = {}
        for r in self.db.execute(
                "SELECT nivel, MAX(nota), precisao, quando FROM resultados WHERE base = ? AND "
                "instrumento = ? AND perfil = ? AND variante = ? GROUP BY nivel",
                (base, instrument, profile, variant)):
            out[r[0]] = Best(r[1], r[2], r[3], profile)
        return out

    def add_result(self, base: str, instrument: str, voice: int, level: str, nota: float,
                   precisao: float, title: str = "", variant: str = "",
                   profile: Optional[int] = None, when: Optional[float] = None) -> Outcome:
        pid = profile if profile is not None else (self.current.id if self.current else None)
        if pid is None:
            raise RuntimeError(tt("Nenhum aluno escolhido"))
        prev_p = self.best(base, instrument, voice, level, variant, pid)
        prev_m = self.best(base, instrument, voice, level, variant)
        self.db.execute(
            "INSERT INTO resultados (perfil, base, instrumento, voz, nivel, variante, titulo, "
            "nota, precisao, quando) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (pid, base, instrument, voice, level, variant, title, nota, precisao,
             when or time.time()))
        self.db.commit()
        personal = prev_p is None or _r(nota) > _r(prev_p.nota)
        machine = prev_m is None or _r(nota) > _r(prev_m.nota)
        out = Outcome(nota, personal, machine, prev_p, prev_m,
                      self.practice(base, instrument, pid))
        out._me = pid
        return out

    def history(self, base: str, instrument: str, profile: Optional[int] = None) -> list:
        pid = profile if profile is not None else self.current.id
        return self.db.execute(
            "SELECT nota, precisao, nivel, quando FROM resultados WHERE base = ? AND "
            "instrumento = ? AND perfil = ? ORDER BY quando", (base, instrument, pid)).fetchall()

    # -------------------------------------------------------------- prática
    def add_practice(self, base: str, instrument: str, seconds: float,
                     profile: Optional[int] = None, day: Optional[datetime.date] = None) -> None:
        pid = profile if profile is not None else (self.current.id if self.current else None)
        if pid is None or seconds <= 0:
            return
        d = (day or datetime.date.today()).isoformat()
        self.db.execute(
            "INSERT INTO pratica_dia (perfil, dia, origem, segundos) VALUES (?,?,?,?) "
            "ON CONFLICT(perfil, dia, origem) DO UPDATE SET segundos = segundos + ?",
            (pid, d, self.machine_id(), seconds, seconds))
        self.db.execute(
            "INSERT INTO pratica (perfil, base, instrumento, segundos) VALUES (?,?,?,?) "
            "ON CONFLICT(perfil, base, instrumento) DO UPDATE SET segundos = segundos + ?",
            (pid, base, instrument, seconds, seconds))
        self.db.commit()

    def practice(self, base: str, instrument: Optional[str] = None,
                 profile: Optional[int] = None) -> float:
        pid = profile if profile is not None else (self.current.id if self.current else None)
        sql = "SELECT COALESCE(SUM(segundos), 0) FROM pratica WHERE perfil = ? AND base = ?"
        args: list = [pid, base]
        if instrument:
            sql += " AND instrumento = ?"; args.append(instrument)
        return float(self.db.execute(sql, args).fetchone()[0])

    def week_seconds(self, profile: Optional[int] = None,
                     today: Optional[datetime.date] = None) -> float:
        """Prática desta semana (segunda a domingo)."""
        pid = profile if profile is not None else (self.current.id if self.current else None)
        today = today or datetime.date.today()
        monday = today - datetime.timedelta(days=today.weekday())
        r = self.db.execute("SELECT COALESCE(SUM(segundos), 0) FROM pratica_dia WHERE perfil = ? "
                            "AND dia >= ? AND dia <= ?",
                            (pid, monday.isoformat(), today.isoformat())).fetchone()
        return float(r[0])

    def day_seconds(self, profile: Optional[int] = None) -> dict[str, float]:
        """{dia ISO: segundos} somando todos os computadores."""
        pid = profile if profile is not None else (self.current.id if self.current else None)
        return {r[0]: float(r[1]) for r in self.db.execute(
            "SELECT dia, SUM(segundos) FROM pratica_dia WHERE perfil = ? GROUP BY dia", (pid,))}

    def local_days(self, profile: Optional[int] = None) -> dict[str, float]:
        """Só a prática feita NESTE computador (é o que vai na entrega)."""
        pid = profile if profile is not None else (self.current.id if self.current else None)
        return {r[0]: float(r[1]) for r in self.db.execute(
            "SELECT dia, segundos FROM pratica_dia WHERE perfil = ? AND origem = ?",
            (pid, self.machine_id()))}

    def replace_days(self, pid: int, origin: str, days: dict[str, float]) -> None:
        """Prática que veio de outro computador: substitui tudo daquela origem (receber a
        mesma entrega duas vezes não duplica nada)."""
        if origin == self.machine_id():
            raise ValueError(tt("essa entrega foi gerada neste mesmo computador"))
        self.db.execute("DELETE FROM pratica_dia WHERE perfil = ? AND origem = ?", (pid, origin))
        self.db.executemany(
            "INSERT INTO pratica_dia (perfil, dia, origem, segundos) VALUES (?,?,?,?)",
            [(pid, d, origin, float(sec)) for d, sec in days.items()
             if re.match(r"^\d{4}-\d\d-\d\d$", str(d)) and 0 < float(sec) < 86400])
        self.db.commit()

    def period_seconds(self, pid: int, start: datetime.date, end: datetime.date) -> float:
        """Prática de `start` a `end` (inclusive), somando todos os computadores."""
        r = self.db.execute("SELECT COALESCE(SUM(segundos), 0) FROM pratica_dia WHERE perfil = ? "
                            "AND dia >= ? AND dia <= ?",
                            (pid, start.isoformat(), end.isoformat())).fetchone()
        return float(r[0])

    def streak(self, profile: Optional[int] = None,
               today: Optional[datetime.date] = None) -> StreakInfo:
        """Sequência de dias praticando (pelo menos 1 min por dia).

        Para um dia sem prática não quebrar a sequência, há duas defesas, usadas nesta ordem:
          * a FOLGA da semana: um dia sem prática por semana (segunda a domingo) é perdoado;
          * as PROTEÇÕES: cada semana com 5+ dias de prática ganha uma (guarda até 2).
        Dias salvos não somam na sequência, só não a quebram. Hoje ainda não conta como falta.
        O cálculo parte só dos dias praticados, então vale igual em qualquer computador."""
        pid = profile if profile is not None else (self.current.id if self.current else None)
        today = today or datetime.date.today()
        days = {d for d, sec in self.day_seconds(pid).items() if sec >= STREAK_MIN_SECONDS}
        info = StreakInfo(protected=[])
        if not days:
            return info
        d = min(datetime.date.fromisoformat(x) for x in days)
        streak = best = prot = week_days = 0
        free_off = True
        one = datetime.timedelta(days=1)
        while d <= today:
            if d.weekday() == 0:                       # segunda: semana nova
                free_off, week_days = True, 0
            if d.isoformat() in days:
                streak += 1; week_days += 1
                best = max(best, streak)
            elif d < today and streak > 0:             # faltou neste dia
                if free_off:
                    free_off = False; info.protected.append(d)
                elif prot > 0:
                    prot -= 1; info.protected.append(d)
                else:
                    streak = 0
            if d.weekday() == 6 and week_days >= PROTECTION_DAYS and d < today:
                prot = min(MAX_PROTECTIONS, prot + 1)  # domingo: a semana rendeu proteção
            d += one
        info.days, info.today, info.protections, info.free_off, info.best = (
            streak, today.isoformat() in days, prot, free_off, best)
        return info

    # ------------------------------------------------------------ atividades
    def activities(self, profile: Optional[int] = None) -> list[tuple[str, str, float]]:
        pid = profile if profile is not None else self.current.id
        return [(r[0], r[1], r[2]) for r in self.db.execute(
            "SELECT id, pasta, importada FROM atividades WHERE perfil = ? ORDER BY importada DESC",
            (pid,))]

    def add_activity(self, act_id: str, folder: str, profile: Optional[int] = None) -> None:
        pid = profile if profile is not None else self.current.id
        self.db.execute("INSERT OR REPLACE INTO atividades (perfil, id, pasta, importada) "
                        "VALUES (?,?,?,?)", (pid, act_id, folder, time.time()))
        self.db.commit()

    def remove_activity(self, act_id: str, profile: Optional[int] = None) -> None:
        import shutil
        pid = profile if profile is not None else self.current.id
        r = self.db.execute("SELECT pasta FROM atividades WHERE perfil = ? AND id = ?",
                            (pid, act_id)).fetchone()
        if r:
            shutil.rmtree(r[0], ignore_errors=True)
        self.db.execute("DELETE FROM atividades WHERE perfil = ? AND id = ?", (pid, act_id))
        self.db.execute("DELETE FROM vistos WHERE perfil = ? AND atividade = ?", (pid, act_id))
        self.db.commit()

    def seen(self, act_id: str, profile: Optional[int] = None) -> dict[str, float]:
        pid = profile if profile is not None else self.current.id
        return {r[0]: r[1] for r in self.db.execute(
            "SELECT item, quando FROM vistos WHERE perfil = ? AND atividade = ?", (pid, act_id))}

    def set_seen(self, act_id: str, item: str, seen: bool = True,
                 profile: Optional[int] = None) -> None:
        pid = profile if profile is not None else self.current.id
        if seen:
            self.db.execute("INSERT OR IGNORE INTO vistos (perfil, atividade, item, quando) "
                            "VALUES (?,?,?,?)", (pid, act_id, item, time.time()))
        else:
            self.db.execute("DELETE FROM vistos WHERE perfil = ? AND atividade = ? AND item = ?",
                            (pid, act_id, item))
        self.db.commit()

    # ---------------------------------------------- identidade das músicas
    def content_key(self, path: Optional[str]) -> str:
        """Identidade de uma música que sobrevive a renomear/mover o arquivo: hash do
        conteúdo (pastas de faixas: dos nomes e tamanhos). Fica em cache por mtime/tamanho."""
        if not path:
            return "demo"
        path = os.path.abspath(path)
        try:
            st = os.stat(path)
        except OSError:
            return "arq:" + slug(os.path.basename(path))
        mtime, size = st.st_mtime, st.st_size
        r = self.db.execute("SELECT mtime, tamanho, hash FROM hashes WHERE caminho = ?",
                            (path,)).fetchone()
        if r and r[0] == mtime and r[1] == size:
            return r[2]
        h = "sha1:" + content_hash(path)
        self.db.execute("INSERT OR REPLACE INTO hashes (caminho, mtime, tamanho, hash) "
                        "VALUES (?,?,?,?)", (path, mtime, size, h))
        self.db.commit()
        return h


def content_hash(path: str) -> str:
    h = hashlib.sha1()
    if os.path.isdir(path):
        for root, dirs, files in os.walk(path):
            dirs.sort()
            for f in sorted(files):
                if f.startswith(".") or f.endswith((".lrc", ".toml")):
                    continue        # letra e manifesto podem ser editados sem mudar a música
                p = os.path.join(root, f)
                h.update(os.path.relpath(p, path).encode())
                h.update(str(os.path.getsize(p)).encode())
        return h.hexdigest()[:16]
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


# a instância usada pelo programa (os testes apontam OPENJAM_DATA para uma pasta temporária)
_store: Optional[Store] = None


def get() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


def reset_for_tests() -> None:
    global _store
    if _store is not None:
        _store.close()
    _store = None


def fmt_minutes(seconds: float) -> str:
    m = int(round(seconds / 60))
    if seconds < 60:
        return tt("menos de 1 min")
    if m < 60:
        return f"{m} min"
    return tt("{0} h {1:02d} min", m // 60, m % 60) if m % 60 else f"{m // 60} h"
