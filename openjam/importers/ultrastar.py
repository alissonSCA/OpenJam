"""Importador do formato UltraStar (.txt) — o padrão aberto de karaokê.

Suporta: #TITLE, #ARTIST, #BPM, #GAP, #MP3/#AUDIO, notas normais (:),
douradas (*), freestyle (F, ignoradas na pontuação), rap (R/G), quebras de
linha (-) e duetos (P1/P2/P3...). Altura 0 no UltraStar = Dó4 (MIDI 60).
"""
from __future__ import annotations

import os

from ..model import Note, Song, Voice, regular_beats


def _read_text(path: str) -> str:
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def load_ultrastar(path: str) -> Song:
    text = _read_text(path)
    headers: dict[str, str] = {}
    voices: dict[str, list[tuple]] = {}
    current = "P1"
    relative = False

    for line in text.splitlines():
        line = line.rstrip("\r\n")
        if not line:
            continue
        if line.startswith("#"):
            k, _, v = line[1:].partition(":")
            headers[k.strip().upper()] = v.strip()
            continue
        tag = line[0]
        if tag == "E":
            break
        if tag == "-":
            if voices.get(current):
                voices[current].append(("-", 0, 0, 0, ""))
            continue
        if tag == "P":
            current = "P" + line[1:].strip()
            continue
        if tag in ":*FRG":
            parts = line[1:].strip().split(" ", 3)
            if len(parts) < 3:
                continue
            beat, length, pitch = int(parts[0]), int(parts[1]), int(parts[2])
            lyric = line[1:].lstrip().split(" ", 3)[3] if len(parts) > 3 else ""
            voices.setdefault(current, []).append((tag, beat, length, pitch, lyric))

    if headers.get("RELATIVE", "").lower() == "yes":
        relative = True  # formato antigo raro; tratado de forma aproximada

    bpm = float(headers.get("BPM", "120").replace(",", "."))
    gap = float(headers.get("GAP", "0").replace(",", ".")) / 1000.0
    sec_per_beat = 60.0 / (bpm * 4.0)  # UltraStar usa "quartos de batida"

    song = Song(title=headers.get("TITLE", os.path.basename(path)),
                artist=headers.get("ARTIST", ""))
    audio = headers.get("AUDIO") or headers.get("MP3")
    if audio:
        cand = os.path.join(os.path.dirname(path), audio)
        if os.path.exists(cand):
            song.audio_path = cand

    names = {"P1": headers.get("DUETSINGERP1") or headers.get("P1") or "Voz 1",
             "P2": headers.get("DUETSINGERP2") or headers.get("P2") or "Voz 2"}
    for key in sorted(voices):
        v = Voice(name=names.get(key, f"Voz {key[1:]}"))
        offset = 0
        for tag, beat, length, pitch, lyric in voices[key]:
            if tag == "-":
                if v.notes:
                    v.notes[-1].phrase_end = True
                continue
            if tag == "F":
                continue  # freestyle: sem altura definida
            b = beat + offset if relative else beat
            start = gap + b * sec_per_beat
            v.notes.append(Note(start=start, end=start + length * sec_per_beat,
                                midi=60 + pitch, lyric=lyric, golden=(tag == "*")))
        v.sort()
        song.voices.append(v)
    # UltraStar não guarda a fórmula de compasso: supõe 4/4, com o #BPM como semínima
    # (4 unidades UltraStar por tempo) e o #GAP num início de compasso.
    song.beats = regular_beats(gap, 4 * sec_per_beat, 4, song.duration + 2.0)
    return song
