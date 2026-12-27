"""Ao cantar, as trilhas de guitarra, baixo e teclado da partitura não aparecem na tela."""
import numpy as np

from openjam.app import App
from openjam.audio_io import FileInput
from openjam.engine import AudioEngine
from openjam.model import Note, Song, Stem, Voice

SR = 44100


def _app(kinds, instrument="voz", **kw):
    voices = [Voice(f"{k} {i}", [Note(0.5, 1.0, 60)], instrument=k) for i, k in enumerate(kinds)]
    prepare = kw.pop("prepare", None)
    song = Song(title="t", artist="", voices=voices)
    if prepare:
        prepare(song)
    inp = lambda: FileInput(np.zeros(SR, np.float32), SR)
    if kw.pop("dueto", False):
        kw["second_input"] = inp()
    return App(song, inp(), engine=AudioEngine(SR, "null"), instrument=instrument, **kw)


def test_so_a_voz_aparece():
    app = _app(["voz", "guitarra", "guitarra", "baixo", "teclado", "bateria"])
    assert app.hidden == {1, 2, 3, 4, 5} and app.voice_idx == 0
    app.set_voice(1)
    assert app.voice_idx == 0


def test_voz_que_nao_e_a_primeira_trilha():
    app = _app(["guitarra", "voz"])
    assert app.hidden == {0} and app.voice_idx == 1


def test_coral_e_musica_sem_voz_ficam_iguais():
    assert _app(["voz"] * 4).hidden == set()
    assert _app(["guitarra", "baixo", "bateria"]).hidden == {2}


def test_letra_ou_faixa_de_voz_contam_como_voz():
    def lyric(s):
        s.voices[1].notes[0].lyric = "la"
    assert _app(["voz", "teclado", "guitarra"], prepare=lyric).hidden == {2}
    s = Song(title="t", artist="", voices=[Voice("a", [Note(0, 1, 60)], instrument="guitarra"),
                                           Voice("b", [Note(0, 1, 60)], instrument="baixo")])
    s.stems = [Stem("v.wav", "Voz", "voz", 0)]
    assert App._band_voices(s, 0) == {1}


def test_trilha_pedida_continua():
    app = _app(["voz", "guitarra", "baixo"], voice=1)
    assert app.hidden == {2} and app.voice_idx == 1


def test_dueto_nao_cai_numa_guitarra():
    assert [s.voice_idx for s in _app(["voz", "guitarra", "voz"], dueto=True, voice2=1).singers] == [0, 2]
    assert [s.voice_idx for s in _app(["voz", "guitarra"], dueto=True, voice2=1).singers] == [0, 0]


def test_guitarra_continua_vendo_tudo():
    assert _app(["voz", "guitarra", "baixo", "bateria"], "guitarra", voice=1).hidden == {3}


def test_baixo_nao_aparece_vazio_na_guitarra():
    """O baixo grave não cabe no braço da guitarra; um agudo (que cabe) continua na lista."""
    def low(s):
        for n in s.voices[1].notes:
            n.midi = 30
    app = _app(["guitarra", "baixo", "baixo"], "guitarra", prepare=low)
    assert app.hidden == {1}
    app.set_voice(1)
    assert app.voice_idx == 0 and "Baixo" in app.toast[0]
    app = _app(["guitarra", "baixo"], "baixo", prepare=low, voice=1)
    assert app.hidden == set() and app.voice_idx == 1 and app.song.voices[1].notes[0].fret is not None


def test_guia_da_bateria_usa_som_de_bateria(monkeypatch):
    """Em Preparar música, "Som das notas" toca as peças da bateria, não cordas."""
    from openjam import guitar
    from openjam.sincronia import SR as SSR
    from openjam.sync_tool import Tool
    from types import SimpleNamespace
    v = Voice("Drums", [Note(0.5, 0.6, 36), Note(1.0, 1.1, 38)], instrument="bateria")
    called = []
    monkeypatch.setattr(guitar, "synth_pluck", lambda *a, **k: called.append(a) or np.zeros(10, np.float32))
    P = SimpleNamespace(timemap=type("T", (), {"has_place": lambda s, t: True, "__call__": lambda s, t: t})(),
                        score=SimpleNamespace(voices=[v]), stems=[1], merges=[], transpose=2, pins=[], auto=None,
                        shown=lambda i: v)
    eng = AudioEngine(SSR, "null")
    tool = SimpleNamespace(P=P, voice=0, guide_key=None, guide_due=0, engine=eng, apply_mix=lambda: None)
    eng.tracks = [SimpleNamespace(data=np.zeros((2 * SSR, 2), np.int16), kind="acompanhamento")]
    Tool.refresh_guide(tool, force=True)
    g = eng.tracks[-1].data
    assert not called
    assert np.abs(g[: SSR // 2 - 10]).max() == 0 and np.abs(g[SSR // 2: SSR]).max() > 1000
