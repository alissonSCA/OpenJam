"""Medalhas (conquistas) do aluno.

São CALCULADAS a partir do que já está guardado (prática por dia, resultados, atividades),
então valem igual em qualquer computador. As que dependem de dados que não viajam na entrega
(recordes, atividades feitas em casa) chegam pela própria entrega: o professor recebe a lista
das medalhas que o aluno já ganhou em casa e soma com as daqui (`medalhas_recebidas`).

Na tela de resultado, as medalhas novas aparecem uma vez ("Nova medalha: …"); as já mostradas
ficam em `medalhas_vistas` no perfil.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Callable, Optional

BRONZE, SILVER, GOLD, SPECIAL = (205, 127, 50), (192, 192, 205), (245, 197, 24), (140, 110, 255)


@dataclass
class Medal:
    id: str
    name: str
    desc: str
    glyph: str                    # texto curto dentro da medalha
    color: tuple
    target: int
    measure: str                  # qual número da `Stats` mede o progresso


MEDALS = [
    Medal("primeira", "Primeira música", "Tocar uma música ou exercício até o fim", "♪", BRONZE, 1,
          "finished"),
    Medal("dez", "Repertório", "10 músicas ou exercícios diferentes até o fim", "10", SILVER, 10,
          "distinct"),
    Medal("hora-1", "Primeira hora", "1 hora de prática", "1h", BRONZE, 60, "minutes"),
    Medal("hora-10", "Dez horas", "10 horas de prática", "10h", SILVER, 600, "minutes"),
    Medal("hora-50", "Cinquenta horas", "50 horas de prática", "50h", GOLD, 3000, "minutes"),
    Medal("hora-100", "Cem horas", "100 horas de prática", "100h", SPECIAL, 6000, "minutes"),
    Medal("seq-7", "Uma semana", "7 dias seguidos praticando", "7d", BRONZE, 7, "best_streak"),
    Medal("seq-30", "Um mês", "30 dias seguidos praticando", "30d", SILVER, 30, "best_streak"),
    Medal("seq-100", "Cem dias", "100 dias seguidos praticando", "100d", GOLD, 100, "best_streak"),
    Medal("meta-1", "Meta cumprida", "Bater a meta da semana", "✔", BRONZE, 1, "goal_weeks"),
    Medal("meta-4", "Constância", "Bater a meta em 4 semanas", "4×", SILVER, 4, "goal_weeks"),
    Medal("fds", "Fim de semana musical", "Praticar no sábado e no domingo", "S+D", BRONZE, 1,
          "weekends"),
    Medal("nota-90", "Afinado", "Tirar nota 90 ou mais", "90", SILVER, 1, "grade90"),
    Medal("nota-100", "Perfeito", "Tirar nota 100", "100", GOLD, 1, "grade100"),
    Medal("avancado", "Exigente", "Nota 90 ou mais na exigência Avançado", "★", GOLD, 1,
          "advanced90"),
    Medal("atividade-1", "Lição de casa", "Completar uma atividade", "✎", BRONZE, 1, "activities"),
    Medal("atividade-5", "Aluno dedicado", "Completar 5 atividades", "5✎", GOLD, 5, "activities"),
]
BY_ID = {m.id: m for m in MEDALS}


def stats(store, pid: int, today: Optional[datetime.date] = None) -> dict:
    """Os números que as medalhas medem."""
    today = today or datetime.date.today()
    days = store.day_seconds(pid)
    q = lambda sql, *a: store.db.execute(sql, (pid,) + a).fetchone()[0] or 0
    out = {"minutes": int(sum(days.values()) // 60),
           "finished": q("SELECT COUNT(*) FROM resultados WHERE perfil = ?"),
           "distinct": q("SELECT COUNT(DISTINCT base || instrumento) FROM resultados "
                         "WHERE perfil = ?"),
           "grade90": q("SELECT COUNT(*) FROM resultados WHERE perfil = ? AND nota >= 89.5"),
           "grade100": q("SELECT COUNT(*) FROM resultados WHERE perfil = ? AND nota >= 99.5"),
           "advanced90": q("SELECT COUNT(*) FROM resultados WHERE perfil = ? AND nota >= 89.5 "
                           "AND nivel = 'avancado'"),
           "best_streak": store.streak(pid, today).best}
    # semanas com a meta batida (pela meta atual do aluno)
    goal = store.profile(pid).weekly_goal * 60
    weeks: dict = {}
    for d, sec in days.items():
        dt = datetime.date.fromisoformat(d)
        k = dt.isocalendar()[:2]
        weeks[k] = weeks.get(k, 0) + sec
    out["goal_weeks"] = sum(1 for v in weeks.values() if goal and v >= goal)
    # fim de semana: sábado e o domingo seguinte, os dois com prática
    on = {d for d, sec in days.items() if sec >= 60}
    out["weekends"] = sum(1 for d in on if datetime.date.fromisoformat(d).weekday() == 5 and
                          (datetime.date.fromisoformat(d) + datetime.timedelta(days=1))
                          .isoformat() in on)
    # atividades completas
    n = 0
    try:
        from .activities import load_all
        prev = store.current
        store.current = store.profile(pid)
        try:
            for act in load_all(store):
                done, tot = act.progress(store, pid)
                n += bool(tot) and done == tot
        finally:
            store.current = prev
    except Exception:
        pass
    out["activities"] = n
    return out


def compute(store, pid: int, today: Optional[datetime.date] = None) -> list[tuple]:
    """[(Medal, ganhou, progresso 0..1, valor atual)] na ordem da lista."""
    st = stats(store, pid, today)
    received = set((store.profile(pid).prefs or {}).get("medalhas_recebidas", []))
    out = []
    for m in MEDALS:
        cur = st.get(m.measure, 0)
        won = cur >= m.target or m.id in received
        out.append((m, won, 1.0 if won else min(1.0, cur / m.target), cur))
    return out


def earned_ids(store, pid: int) -> list[str]:
    return [m.id for m, won, _p, _c in compute(store, pid) if won]


def new_medals(store, pid: int) -> list[Medal]:
    """Medalhas ganhas que o aluno ainda não viu — e marca como vistas."""
    won = earned_ids(store, pid)
    seen = set((store.profile(pid).prefs or {}).get("medalhas_vistas", []))
    fresh = [BY_ID[i] for i in won if i not in seen]
    if fresh:
        store.update_prefs(pid, medalhas_vistas=sorted(seen | set(won)))
    return fresh


def draw_medal(surf, center, radius: int, medal: Medal, won: bool, font, progress: float = 0):
    """Medalha redonda com o símbolo; bloqueada fica cinza com o anel do progresso."""
    import math

    import pygame
    x, y = center
    col = medal.color if won else (70, 74, 92)
    if won:   # fitinha
        pygame.draw.polygon(surf, (200, 60, 70), [(x - radius * 0.55, y - radius * 0.2),
                                                  (x - radius * 0.2, y + radius * 1.35),
                                                  (x, y + radius * 1.0)])
        pygame.draw.polygon(surf, (60, 110, 210), [(x + radius * 0.55, y - radius * 0.2),
                                                   (x + radius * 0.2, y + radius * 1.35),
                                                   (x, y + radius * 1.0)])
    pygame.draw.circle(surf, col, center, radius)
    pygame.draw.circle(surf, tuple(int(c * 0.7) for c in col), center, radius, max(2, radius // 8))
    if not won and progress > 0:
        r = pygame.Rect(0, 0, 2 * radius + 8, 2 * radius + 8)
        r.center = center
        pygame.draw.arc(surf, (240, 192, 32), r, math.pi / 2 - 2 * math.pi * progress,
                        math.pi / 2, 3)
    t = font.render(medal.glyph, True, (40, 30, 10) if won else (130, 136, 160))
    if t.get_width() > radius * 1.6:
        t = pygame.transform.smoothscale(t, (int(radius * 1.6),
                                             int(t.get_height() * radius * 1.6 / t.get_width())))
    surf.blit(t, (x - t.get_width() / 2, y - t.get_height() / 2))
