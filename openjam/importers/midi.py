"""Importador MIDI (.mid/.midi) usando `mido`.

Cada trilha (ou canal, em arquivos tipo 0) vira uma Voice. O canal 10 (percussão) vira
uma voz "Bateria" (instrument="bateria", `Note.midi` = a nota General MIDI da peça), sempre
a ÚLTIMA da lista — assim os índices das outras vozes não mudam em relação às versões que
ignoravam a bateria (faixas e atividades guardam o índice da voz).
Letras em eventos `lyrics` são associadas à nota que começa no mesmo instante.
"""
from __future__ import annotations

import os

from ..model import Note, Song, Voice


def load_midi(path: str) -> Song:
    import mido

    mf = mido.MidiFile(path)
    tpb = mf.ticks_per_beat

    # 1) mapa de andamento (tempo) global
    tempo_events = []
    meters = []   # (tick, numerador, denominador)
    last_tick = 0
    for track in mf.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if msg.type == "set_tempo":
                tempo_events.append((tick, msg.tempo))
            elif msg.type == "time_signature":
                meters.append((tick, msg.numerator, msg.denominator))
        last_tick = max(last_tick, tick)
    tempo_events.sort()
    if not tempo_events or tempo_events[0][0] != 0:
        tempo_events.insert(0, (0, 500000))

    seg = []  # (tick_inicio, seg_inicio, tempo)
    sec = 0.0
    for i, (tick, tempo) in enumerate(tempo_events):
        if i:
            pt, ptempo = tempo_events[i - 1][0], tempo_events[i - 1][1]
            sec += (tick - pt) * ptempo / 1e6 / tpb
        seg.append((tick, sec, tempo))

    def t2s(tick: int) -> float:
        for st, ss, tempo in reversed(seg):
            if tick >= st:
                return ss + (tick - st) * tempo / 1e6 / tpb
        return 0.0

    song = Song(title=os.path.splitext(os.path.basename(path))[0])
    drum_notes: list[Note] = []
    for ti, track in enumerate(mf.tracks):
        tick = 0
        name = None
        active: dict[tuple, list] = {}
        programs: dict[int, int] = {}
        per_channel: dict[int, list[Note]] = {}
        lyrics: list[tuple[int, str]] = []
        for msg in track:
            tick += msg.time
            if msg.type == "track_name" and not name:
                name = msg.name.strip()
            elif msg.type == "program_change":
                programs.setdefault(msg.channel, msg.program)
            elif msg.type == "lyrics":
                lyrics.append((tick, msg.text))
            elif msg.type == "note_on" and msg.velocity > 0:
                if msg.channel == 9:              # bateria: só o ataque importa
                    t = t2s(tick)
                    drum_notes.append(Note(start=t, end=t + 0.12, midi=float(msg.note),
                                           velocity=int(msg.velocity)))
                    continue
                active.setdefault((msg.channel, msg.note), []).append(tick)
            elif msg.type in ("note_off", "note_on"):
                key = (msg.channel, msg.note)
                if active.get(key):
                    st = active[key].pop(0)
                    per_channel.setdefault(msg.channel, []).append(
                        Note(start=t2s(st), end=t2s(tick), midi=msg.note))
        lyr_by_time = {round(t2s(t), 3): txt for t, txt in lyrics}
        for ch, notes in sorted(per_channel.items()):
            if not notes:
                continue
            label = name or f"Trilha {ti + 1}"
            if len(per_channel) > 1:
                label += f" (canal {ch + 1})"
            v = Voice(name=label, notes=notes, instrument=_instrument(programs.get(ch)))
            v.sort()
            for n in v.notes:
                n.lyric = lyr_by_time.get(round(n.start, 3), "")
            song.voices.append(v)
    if drum_notes:
        v = Voice(name="Bateria", notes=drum_notes, instrument="bateria")
        v.sort()
        song.voices.append(v)
    song.beats = _beat_grid(meters, last_tick, tpb, t2s)
    song._grid = ([(tick / tpb, 6e7 / tempo) for tick, tempo in tempo_events],     # type: ignore[attr-defined]
                  _bars(meters, last_tick, tpb))
    return song


def _instrument(program) -> str:
    """Programa General MIDI → instrumento do OpenJam (0–23 pianos, teclados elétricos,
    órgãos e acordeões; 24–31 guitarras; 32–39 baixos)."""
    if program is None:
        return "voz"
    if 0 <= program <= 23:
        return "teclado"
    if 24 <= program <= 31:
        return "guitarra"
    if 32 <= program <= 39:
        return "baixo"
    return "voz" if program in range(52, 55) else "outro"


def _bars(meters, last_tick: int, tpb: int) -> list[tuple[float, float, int, int]]:
    """Compassos em semínimas: (início, fim, tempos, unidade)."""
    meters = sorted(meters)
    if not meters or meters[0][0]:
        meters.insert(0, (0, 4, 4))
    out = []
    for i, (start, num, den) in enumerate(meters):
        stop = meters[i + 1][0] if i + 1 < len(meters) else last_tick
        q, size = start / tpb, num * 4 / den
        while q < stop / tpb - 1e-6:
            out.append((q, q + size, num, den))
            q += size
    return out


def _beat_grid(meters, last_tick: int, tpb: int, t2s) -> list[tuple[float, bool]]:
    """Tempos e compassos a partir dos eventos time_signature (padrão: 4/4)."""
    meters = sorted(meters)
    if not meters or meters[0][0] != 0:
        meters.insert(0, (0, 4, 4))
    out = []
    for i, (start, num, den) in enumerate(meters):
        stop = meters[i + 1][0] if i + 1 < len(meters) else last_tick
        step = tpb * 4 / den
        per_bar = num
        if den >= 8 and num % 3 == 0 and num > 3:   # 6/8, 9/8, 12/8: tempo pontuado
            step *= 3; per_bar = num // 3
        k = 0
        while start + k * step < stop or (i + 1 == len(meters) and k % per_bar):
            out.append((t2s(int(round(start + k * step))), k % per_bar == 0))
            k += 1
    if out:
        out.append((t2s(int(round(start + k * step))), True))  # barra final
    return out
