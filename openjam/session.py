"""Liga uma partida (música, exercício ou item de atividade) ao aluno: o que tocar, em que
exigência, e onde guardar o resultado (recorde) e o tempo de prática."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .model import Song


@dataclass
class Play:
    song: Song
    instrument: str
    level: str                  # exigência usada na pontuação
    base: str                   # identidade da música (ver store.content_key)
    variant: str = ""
    title: str = ""
    voice: Optional[int] = None  # voz/trilha fixada (atividade), senão a padrão
    warning: str = ""
    saved_practice: float = 0.0


def prepare(entry, instrument: str, level: str, store=None, audio: Optional[str] = None,
            lyrics: Optional[str] = None, demo=None) -> Play:
    """`entry`: SongEntry da biblioteca, Exercise (aba Estudar) ou activities.Item."""
    from .activities import Item
    from .exercises import Exercise
    if isinstance(entry, Item):
        song = entry.build()
        base, var = entry.record_key(store)
        return Play(song, entry.instrument, entry.level or level, base, var, entry.title,
                    entry.voice, getattr(entry, "warning", ""))
    if isinstance(entry, Exercise):
        return Play(entry.build(), entry.instrument, level, "ex:" + entry.id, "", entry.title)
    from .importers import load_song
    if entry.path:
        song = load_song(entry.path, audio, lyrics)
        base = store.content_key(entry.path) if store is not None else "arq:" + entry.path
    else:
        song = demo(instrument)
        base = f"demo:{instrument}"
    return Play(song, instrument, level, base, "", entry.title)


def attach(app, play: Play, store) -> None:
    """Quando a música terminar (sem pular trechos), guarda o resultado do cantor 1 e
    devolve o Outcome para a comemoração."""
    if store is None or store.current is None:
        return

    def on_finish(a):
        before = store.week_seconds()
        flush_practice(a, play, store)
        nota, prec = a.result()
        out = store.add_result(play.base, play.instrument, a.voice_idx, play.level, nota, prec,
                               title=play.title or a.song.title, variant=play.variant)
        out.goal_min = store.current.weekly_goal
        out.week_before, out.week_after = before, store.week_seconds()
        out.streak_days = store.streak().days
        try:
            from .medals import new_medals
            out.new_medals = [m.name for m in new_medals(store, store.current.id)]
        except Exception as e:                # medalha nunca derruba o resultado
            print("Aviso: medalhas:", e)
        return out
    app.on_finish = on_finish


def flush_practice(app, play: Play, store) -> None:
    """Soma ao banco o tempo tocado desde a última vez (chamado no fim e ao sair)."""
    if store is None or store.current is None:
        return
    new = app.practice_seconds - play.saved_practice
    if new > 0.5:
        store.add_practice(play.base, play.instrument, new)
        play.saved_practice = app.practice_seconds
