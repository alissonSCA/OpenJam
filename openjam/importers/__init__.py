"""Ponto único de importação: escolhe o importador pela extensão do arquivo.

Para adicionar um formato novo, escreva uma função `load_xxx(path) -> Song`
e registre-a em IMPORTERS.
"""
from __future__ import annotations

import os

from ..model import Song
from .audio import load_audio_melody
from .guitarpro import load_guitarpro
from .midi import load_midi
from .musicxml import load_musicxml
from .stems import load_stems
from .ultrastar import load_ultrastar
from ..i18n import tt

IMPORTERS = {
    ".txt": load_ultrastar,
    ".mid": load_midi,
    ".midi": load_midi,
    ".musicxml": load_musicxml,
    ".xml": load_musicxml,
    ".mxl": load_musicxml,
    ".wav": load_audio_melody,
    ".mp3": load_audio_melody,
    ".flac": load_audio_melody,
    ".ogg": load_audio_melody,
    ".zip": load_stems,      # zip com faixas separadas
    ".gp3": load_guitarpro,
    ".gp4": load_guitarpro,
    ".gp5": load_guitarpro,
    ".gpx": load_guitarpro,
    ".gp": load_guitarpro,
}


def load_song(path: str, audio: str | None = None, lyrics: str | None = None) -> Song:
    """Carrega um arquivo — ou uma PASTA de faixas separadas (multitrack).
    Uma letra .lrc é anexada se for passada ou encontrada ao lado do arquivo."""
    song = _load(path, audio)
    song.source_path = path
    from ..lyrics import find_lrc, load_lrc, resolve_song_lrc
    # prioridade: --letra > letra da música escolhida no menu (ao lado dela) > a que vem
    # dentro do zip/pasta ou indicada no openjam.toml > um .lrc com o mesmo nome
    own, disabled = resolve_song_lrc(path)
    lrc = lyrics or own or (None if disabled else
                            getattr(song, "_lrc_hint", None) or find_lrc(path))
    if lrc and os.path.exists(lrc):
        song.lyrics, meta = load_lrc(lrc)
        song.lyrics_path = lrc                      # type: ignore[attr-defined]
        song.lyrics_explicit = bool(lyrics)         # type: ignore[attr-defined]
        guessed = getattr(song, "_title_guessed", False)
        if meta.get("ti") and (song.title in ("", "Sem título") or guessed
                               or getattr(song, "_title_from_folder", False)):
            song.title = meta["ti"]
        if meta.get("ar") and (not song.artist or guessed):
            song.artist = meta["ar"]
    duet = getattr(song, "_duet", None)
    if duet and song.lyrics:
        from ..lyrics import assign_singers
        assign_singers(song.lyrics, duet["trechos"])
    return song


def _load(path: str, audio: str | None) -> Song:
    if os.path.isdir(path):
        song = load_stems(path)
        if audio:
            song.audio_path = audio
        return song
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMPORTERS:
        raise ValueError(tt("Formato '{0}' não suportado. Use: {1}", ext, ', '.join(sorted(IMPORTERS))))
    song = IMPORTERS[ext](path)
    if audio:
        song.audio_path = audio
    if not song.voices:
        raise ValueError(tt("Nenhuma voz/nota encontrada no arquivo."))
    return song


def supported_extensions() -> list[str]:
    return sorted(IMPORTERS)
