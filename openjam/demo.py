"""Música de demonstração (domínio público): "Ode à Alegria" (Beethoven) a duas
vozes, com as sílabas de solfejo como letra — ótima para treinar afinação.
Também contém exportadores simples para UltraStar e MIDI.
"""
from __future__ import annotations

from .model import Note, Song, Voice, regular_beats
from .pitch import NOTE_NAMES_PT

# (midi, duração em tempos)
MELODY = [
    (64, 1), (64, 1), (65, 1), (67, 1), (67, 1), (65, 1), (64, 1), (62, 1),
    (60, 1), (60, 1), (62, 1), (64, 1), (64, 1.5), (62, 0.5), (62, 2),
    (64, 1), (64, 1), (65, 1), (67, 1), (67, 1), (65, 1), (64, 1), (62, 1),
    (60, 1), (60, 1), (62, 1), (64, 1), (62, 1.5), (60, 0.5), (60, 2),
]
# segunda voz: harmonia em terças/sextas abaixo
HARMONY = [
    (60, 1), (60, 1), (62, 1), (64, 1), (64, 1), (62, 1), (60, 1), (59, 1),
    (57, 1), (57, 1), (59, 1), (60, 1), (60, 1.5), (59, 0.5), (59, 2),
    (60, 1), (60, 1), (62, 1), (64, 1), (64, 1), (62, 1), (60, 1), (59, 1),
    (57, 1), (57, 1), (59, 1), (60, 1), (59, 1.5), (55, 0.5), (55, 2),
]


def solfege(midi: int) -> str:
    return NOTE_NAMES_PT[midi % 12].replace("#", "")


def _voice(name: str, seq, bpm: float, lead_in: float) -> Voice:
    spb = 60.0 / bpm
    t = lead_in
    notes = []
    for m, beats in seq:
        d = beats * spb
        notes.append(Note(t, t + d * 0.92, m, solfege(m), golden=beats >= 2))
        t += d
    return Voice(name, notes)


def demo_song(bpm: float = 90.0, lead_in: float = 3.0) -> Song:
    song = Song(title="Ode à Alegria (demo)", artist="L. v. Beethoven",
                voices=[_voice("Melodia", MELODY, bpm, lead_in),
                        _voice("Harmonia", HARMONY, bpm, lead_in)])
    song.beats = regular_beats(lead_in, 60.0 / bpm, 4, song.duration + 2.0)
    return song


def simulate_singer(voice: Voice, sr: int = 44100, detune_cents: float = 0.0,
                    octave: int = 0, wrong_every: int = 0, seed: int = 1):
    """Gera um 'cantor' sintético (vibrato, ataque desafinado, ruído) para testes."""
    import numpy as np
    from .pitch import midi_to_hz
    rng = np.random.default_rng(seed)
    dur = max(n.end for n in voice.notes) + 1.0
    out = np.zeros(int(dur * sr), np.float32)
    for k, n in enumerate(voice.notes):
        i0, i1 = int(n.start * sr), int(n.end * sr)
        t = np.arange(i1 - i0) / sr
        m = n.midi + 12 * octave + detune_cents / 100
        if wrong_every and k % wrong_every == wrong_every - 1:
            m += 2  # erra um tom inteiro
        scoop = -0.6 * np.exp(-t / 0.06)        # entra um pouco abaixo e sobe
        vib = 0.25 * np.sin(2 * np.pi * 5.5 * t) * np.clip(t / 0.3, 0, 1)
        f = midi_to_hz(m) * 2 ** ((scoop + vib) / 12)
        ph = 2 * np.pi * np.cumsum(f) / sr
        w = np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph) + 0.1 * np.sin(4 * ph)
        env = np.clip(t / 0.03, 0, 1) * np.clip((t[-1] - t) / 0.05, 0, 1)
        out[i0:i1] += (0.15 * w * env).astype(np.float32)
    out += (0.003 * rng.standard_normal(len(out))).astype(np.float32)
    return out


def write_wav(path: str, x, sr: int = 44100) -> None:
    import wave
    import numpy as np
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------------------------------------------------------- exportadores
def export_ultrastar(song: Song, path: str, bpm: float = 300.0) -> None:
    """Grava a música em UltraStar .txt (duetos viram P1/P2)."""
    qb = 60.0 / (bpm * 4)
    lines = [f"#TITLE:{song.title}", f"#ARTIST:{song.artist}", "#MP3:",
             f"#BPM:{bpm:g}", "#GAP:0"]
    for i, v in enumerate(song.voices[:2], 1):
        lines.append(f"#P{i}:{v.name}")
    multi = len(song.voices) > 1
    for i, v in enumerate(song.voices, 1):
        if multi:
            lines.append(f"P{i}")
        phrases = v.phrases()
        for pi, ph in enumerate(phrases):
            for n in ph:
                tag = "*" if n.golden else ":"
                lines.append(f"{tag} {round(n.start / qb)} {max(1, round(n.duration / qb))} "
                             f"{int(round(n.midi)) - 60} {n.lyric or '~'}")
            if pi + 1 < len(phrases):
                lines.append(f"- {round(ph[-1].end / qb) + 1}")
    lines.append("E")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def export_midi(song: Song, path: str, bpm: float = 120.0) -> None:
    import mido
    mf = mido.MidiFile(ticks_per_beat=480)
    tempo = mido.bpm2tempo(bpm)
    s2t = lambda s: int(round(s / (60.0 / bpm) * 480))
    for ci, v in enumerate(song.voices):
        tr = mido.MidiTrack(); mf.tracks.append(tr)
        tr.append(mido.MetaMessage("track_name", name=v.name, time=0))
        if ci == 0:
            tr.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
        events = []
        for n in v.notes:
            events.append((s2t(n.start), 1, "on", n))
            events.append((s2t(n.end), 0, "off", n))
        events.sort(key=lambda e: (e[0], e[1]))
        last = 0
        for tick, _, kind, n in events:
            dt = tick - last; last = tick
            if kind == "on" and n.lyric:
                tr.append(mido.MetaMessage("lyrics", text=n.lyric, time=dt)); dt = 0
            tr.append(mido.Message("note_on" if kind == "on" else "note_off", channel=ci,
                                   note=int(round(n.midi)), velocity=80 if kind == "on" else 0,
                                   time=dt))
    mf.save(path)
