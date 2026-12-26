<p align="center"><img src="docs/logo.png" alt="OpenJam" width="480"></p>

<p align="center"><a href="README.md">Português</a> · <b>English</b> · <a href="README.es.md">Español</a></p>

# OpenJam

An **open source music practice program written in Python**, in the style of Yousician: play or
sing and see right away whether you got the note and the timing right, with a score from 0 to 100.

![preview](exemplos/preview_voz2_14s.png)

| Instrument | Input | Status |
|---|---|---|
| **Voice** | microphone | complete: karaoke, several voices, separate tracks, duet |
| **Guitar** | audio interface | single notes, tablature, Guitar Pro, chords (1st version) |
| **Bass** | audio interface | in testing |
| **Keyboard** and **Drums** | MIDI (USB) or the computer keyboard | 1st version |

It also has exercises by level with a backing band, **student accounts** with records, avatar and
weekly goal, **teacher activities** in a `.zip`, and a **class** ranking.

**For teachers:** [Teacher Mode](docs/professor.md) brings together song preparation, activities,
student reports, the class, equipment checks, and a metronome with backing tracks. The interface is
available in **Portuguese, English and Spanish**.

## Install

Download the installer for your system from
[**Releases**](https://github.com/alissonSCA/OpenJam/releases/latest) (Windows `.exe`, macOS
`.dmg`, Linux `.deb` or `.AppImage`). Python is not needed.

Or run it from the source code (Python 3.10+):

```bash
git clone https://github.com/alissonSCA/OpenJam.git && cd OpenJam
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                      # Linux: sudo apt install libportaudio2
python -m openjam
```

**Use headphones** (with speakers, the microphone picks up the backing track).

## Use

`python -m openjam` opens the menu: choose the instrument (`← →`) and the song (type to search), then
press `ENTER`. `F1` switches between **Play** (songs) and **Study** (exercises and activities).

The program follows your system's language; change it with **PT / EN / ES** on the student screen
(`F9`). It opens in **full screen**: `F11` switches to a window, and `ESC` goes back, or closes the
program on the first screen.

```bash
python -m openjam --demo                         # demo
python -m openjam song.gp5 --instrument guitar
python -m openjam --help                         # all options
```

It opens UltraStar, MusicXML (MuseScore), MIDI, Guitar Pro, WAV/MP3, and folders/zips of separate tracks.

## Documentation

The detailed documentation is in Portuguese for now:

- [**Manual**](docs/manual.md): keys, formats, tracks, lyrics, each instrument, architecture and tests
- [**How to prepare songs** (PDF)](docs/preparar-musicas/OpenJam-Preparing-songs-en.pdf): illustrated step by step
- [**Teacher Mode** and languages](docs/professor.md)
- [Teacher activities](docs/atividades.md), and the [guide to creating activities with AI](docs/guia-atividades-para-ia.md)
- [Study](docs/estudar.md) · [Class](docs/turma.md) · [Avatar](docs/avatar.md)
- [Guitar](docs/guitarra.md) · [Bass](docs/baixo.md) · [Keyboard and drums](docs/teclado-bateria.md) · [Detection](docs/deteccao.md)
- [Building the installers](packaging/README.md) · [Tools](ferramentas/README.md)

Tests: `python -m pytest tests`

## License

MIT, see `LICENSE`. Third-party credits (Noto Emoji, DiceBear and its styles) are in the
[manual](docs/manual.md#créditos).
