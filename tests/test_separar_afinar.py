"""Separar a gravação em faixas e corrigir tom e afinação."""
import hashlib
import os
import sys
import threading
import zipfile

import numpy as np
import pygame
import pytest
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_juntar_trilhas as TJ  # noqa: E402
import test_sincronia as TS  # noqa: E402

from openjam import afinacao as A  # noqa: E402
from openjam import separacao as X  # noqa: E402
from openjam import sincronia as S  # noqa: E402
from openjam.importers import load_song  # noqa: E402

SR = 44100
xml = TJ.xml


def freq(x, sr=SR):
    m = np.abs(np.fft.rfft(x * np.hanning(len(x)), 4 * len(x)))
    return np.argmax(m) / (4 * len(x)) * sr


def tone(hz, secs=3.0):
    t = np.arange(int(secs * SR)) / SR
    return np.stack([np.sin(2 * np.pi * hz * t), np.sin(2 * np.pi * hz * t)], 1).astype(np.float32) * .4


# ------------------------------------------------------------------ afinação
def test_como_numa_fita_muda_tom_e_andamento():
    x = tone(430.0)
    y = A.varispeed(x, 440 / 430)
    assert len(y) == pytest.approx(len(x) * 430 / 440, abs=1)
    assert freq(y[:, 0]) == pytest.approx(440, abs=.2)
    k = np.arange(500, len(y) - 500) * 440 / 430 / SR
    assert np.abs(y[500:-500, 0] - .4 * np.sin(2 * np.pi * 430 * k)).max() < 1e-3      # sem perda


def test_acelerar_nao_cria_som_que_nao_existia():
    y = A.varispeed(tone(18000.0), 1.5)                         # iria a 27 kHz: tem de sumir, não dobrar
    assert np.abs(y[2000:-2000]).max() < .01


def test_so_o_tom_mantem_a_duracao_e_o_tempo():
    x = np.zeros((4 * SR, 2), np.float32)
    x[2 * SR:3 * SR] = tone(440, 1.0) * np.exp(-np.arange(SR) / (.2 * SR))[:, None]
    y = A.pitch_shift(x, SR, 2)
    assert y.shape == x.shape
    assert freq(y[2 * SR:3 * SR, 0]) == pytest.approx(440 * 2 ** (2 / 12), abs=3)
    on = np.argmax(np.convolve(np.abs(y[:, 0]), np.ones(441) / 441, "same") > .05) / SR
    assert on == pytest.approx(2.0, abs=.04)


def test_nome_da_afinacao():
    assert A.tuning_offset((39, 44, 49, 54, 58, 63)) == -1 and A.tuning_offset((38, 45, 50, 55, 59, 64)) == 0
    assert A.tuning_name(-1) == "meio tom abaixo" and A.tuning_offset(None) is None


def _projeto(tmp_path, xml, semis, **kw):
    folder = TJ.gravar(tmp_path / "f", load_song(xml), semis=semis, **kw)
    P = S.Projeto()
    P.add(folder), P.add(xml)
    P.link(0, 0), P.link(1, 1)
    P.sync_score()
    return P, folder


def test_afinar_leva_junto_tudo_o_que_foi_ajustado(tmp_path, xml):
    P, folder = _projeto(tmp_path, xml, -.4)
    before = {f: hashlib.md5(open(os.path.join(folder, f), "rb").read()).hexdigest() for f in os.listdir(folder)}
    lrc = tmp_path / "l.lrc"
    lrc.write_text("[00:10.00]uma linha\n[00:20.00]outra linha\n", encoding="utf-8")
    P.add(str(lrc))
    P.lyric_offset_ms = 0
    P.join([0, 1], 1)
    P.pin(10 * TJ.BAR, float(P.timemap(10 * TJ.BAR)) + .1)
    P.paint(0, 5, 10, 1)
    k = A.speed_of(.4)
    want = [float(P.timemap(t)) / k for t in (0, 10 * TJ.BAR, 40 * TJ.BAR)]
    assert P.tuning() == pytest.approx(-.4, abs=.05) and P.transpose == 0
    k = A.speed_of(-P.tuning())
    out = P.retune(0, False)
    assert os.path.basename(out) == "f (afinada).zip" and not P.dirty
    assert abs(P.tuning()) < .05
    assert [float(P.timemap(t)) for t in (0, 10 * TJ.BAR, 40 * TJ.BAR)] == pytest.approx(want, abs=.15)
    assert P.lyric_lines()[1].start == pytest.approx(20 / k, abs=.02)
    seg = next(iter(P.splits.values()))["segs"][0]
    assert seg[:2] == pytest.approx([5 / k, 10 / k], abs=.01)
    now = {f: hashlib.md5(open(os.path.join(folder, f), "rb").read()).hexdigest() for f in os.listdir(folder)}
    assert now == before                                       # os originais ficam como estavam
    Q = S.Projeto()                                            # reabrir: tudo no lugar
    Q.add(out)
    assert Q.group_of(1) == [0, 1] and [float(Q.timemap(t)) for t in (0, 40 * TJ.BAR)] == \
        pytest.approx([float(P.timemap(t)) for t in (0, 40 * TJ.BAR)], abs=.01)
    assert load_song(out).voices
    assert os.path.basename(Q.retune(1, True)) == "f (afinada) (2).zip"      # outra vez: não grava por cima


@pytest.mark.parametrize("keep", [False, True])
def test_mudar_o_tom_mantem_as_casas_e_soa_no_tom_certo(tmp_path, xml, keep):
    P, _ = _projeto(tmp_path, xml, 1.6)
    assert P.transpose == 2
    end = float(P.timemap(40 * TJ.BAR))
    P.retune(-2, keep)
    assert P.transpose == 0 and abs(P.tuning()) < .06
    assert float(P.timemap(40 * TJ.BAR)) == pytest.approx(end if keep else end / A.speed_of(-1.6), abs=.06)
    a, b = load_song(P.stems_path).voices[0], load_song(xml).voices[0]
    assert [(n.midi, n.string, n.fret) for n in a.notes[:8]] == [(n.midi, n.string, n.fret) for n in b.notes[:8]]
    P.sync_score()                                             # ouvindo de novo, confirma
    assert P.transpose == 0 and float(P.timemap(40 * TJ.BAR)) == pytest.approx(
        end if keep else end / A.speed_of(-1.6), abs=.06)


# ----------------------------------------------------------------- separação
class Falso:
    """No lugar do modelo: reparte o som em proporções fixas (o piano quase não aparece)."""
    PARTS = np.array([.2, .2, .1, .3, .1999, .0001], np.float32)

    def __init__(self):
        self.n = 0

    def __call__(self, x):
        assert x.shape == (2, X.SEG)
        self.n += 1
        return x[None] * self.PARTS[:, None, None]


def _musica(tmp_path, secs=21.3, sr=SR):
    rng = np.random.default_rng(0)
    p = tmp_path / "Artista - Música.wav"
    x = np.convolve(rng.normal(0, .3, int(secs * sr)), np.ones(8) / 8, "same")
    sf.write(str(p), np.stack([x, .5 * x], 1) + .02, sr)
    return str(p)


def test_espectro_vai_e_volta():
    x = np.stack([tone(440, 8)[:X.SEG, 0], tone(990, 8)[:X.SEG, 0]])
    z = X.spectrum(x)
    assert z.shape == (4, 2048, 336)
    assert np.abs(X.waveform(z) - x)[:, 3000:-3000].max() < 1e-3


@pytest.mark.parametrize("secs", [2.0, 7.8, 13.65, 21.3])
def test_faixas_somadas_sao_a_gravacao(tmp_path, secs):
    p = _musica(tmp_path, secs)
    z = X.separate_to_zip(p, model=Falso())
    assert os.path.basename(z) == "Artista - Música.zip"
    with zipfile.ZipFile(z) as f:
        f.extractall(tmp_path / "x")
    files = sorted(os.listdir(tmp_path / "x"))
    assert [f.rsplit("-", 1)[1] for f in files] == ["Bass.ogg", "Drums.ogg", "Guitar.ogg", "Other.ogg", "Vocals.ogg"]
    orig = sf.read(p)[0]
    parts = {f: sf.read(str(tmp_path / "x" / f))[0] for f in files}
    assert {len(v) for v in parts.values()} == {len(orig)}
    err = sum(parts.values()) - orig + .02                     # a média (contínua) não é som
    per = [np.sqrt(np.mean((e - e.mean()) ** 2)) for e in np.array_split(err, max(2, int(secs * 4)))]
    assert max(per) < .14 * orig.std() and max(per) < 1.3 * np.median(per)      # só a perda do OGG: sem emendas
    song = load_song(z)
    assert song.title == "Música" and {s.name for s in song.stems} == {"Voz", "Bateria", "Baixo", "Guitarras", "Outros"}
    assert X.separate_to_zip(p, model=Falso()).endswith("Música (2).zip")


def test_gravacao_em_48_khz(tmp_path):
    z = X.separate_to_zip(_musica(tmp_path, 9.0, 48000), model=Falso())
    with zipfile.ZipFile(z) as f, f.open(f.namelist()[0]) as g:
        i = sf.info(g)
    assert i.samplerate == SR and i.frames == pytest.approx(9 * SR, abs=2)


def test_cancelar_nao_deixa_restos(tmp_path):
    m = Falso()
    p = _musica(tmp_path)
    with pytest.raises(X.Cancelled):
        X.separate_to_zip(p, cancelled=lambda: m.n >= 1, model=m)
    assert os.listdir(tmp_path) == [os.path.basename(p)]


def test_baixar_confere_o_arquivo_e_tenta_o_seguinte(tmp_path, monkeypatch):
    import http.server
    data = os.urandom(300_000)
    (tmp_path / "www").mkdir()
    (tmp_path / "www" / "bom.onnx").write_bytes(data)
    (tmp_path / "www" / "ruim.onnx").write_bytes(data[:-1] + b"x")
    monkeypatch.setattr(X, "models_dir", lambda: str(tmp_path / "modelos"))

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(tmp_path / "www"), **k)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    url, sha = f"http://127.0.0.1:{srv.server_port}/", hashlib.sha256(data).hexdigest()
    try:
        got = X.download_model(models=[(url + "sumiu.onnx", len(data), sha), (url + "ruim.onnx", len(data), sha),
                                       (url + "bom.onnx", len(data), sha)])
        assert open(got, "rb").read() == data
        with pytest.raises(ValueError, match="separador"):
            X.download_model(models=[(url + "ruim.onnx", len(data), "0" * 64)])
        assert os.listdir(tmp_path / "modelos") == [sha[:16] + ".onnx"]
    finally:
        srv.shutdown()


# ---------------------------------------------------------------------- tela
@pytest.fixture
def tela():
    from openjam.sync_tool import Tool
    pygame.init()
    pygame.display.set_mode((1280, 720))
    return lambda *files: Tool(list(files), headless=True, audio=False, size=(1280, 720), embedded=True)


def _cabe(t):
    from openjam import ui
    from openjam.i18n import using
    cut, real = [], ui.fit

    def spy(text, f, width):
        out = real(text, f, width)
        if out != text:
            cut.append(text)
        return out
    ui.fit = spy
    try:
        for lang in ("en", "es", "pt"):
            with using(lang):
                cut.clear()
                t.hits.clear()
                t._draw_dialogs()
                assert not cut, (lang, cut)
                rs = [r for r, w in t.hits.items if w not in ("nada",) and r.width < 600]
                assert all(not a.colliderect(b) for i, a in enumerate(rs) for b in rs[i + 1:]), lang
    finally:
        ui.fit = real


def test_separar_pela_tela(tmp_path, tela, monkeypatch):
    monkeypatch.setattr(X, "model_path", lambda: None)
    monkeypatch.setattr(X, "download_model", lambda *a, **k: "x")
    monkeypatch.setattr(X, "Demucs", lambda p: Falso())
    t = tela(_musica(tmp_path))
    assert t.splitting and not t.busy                          # nada começa sem a pessoa confirmar
    _cabe(t)
    TJ.click(t, "separa_ok")
    t.wait()
    assert len(t.P.stems) == 5 and "Música.zip" in t.msg
    t.add_paths([_musica(tmp_path)])
    t.press("separa_ok")
    t.frac = .1
    t.key(pygame.K_ESCAPE, 0)
    t.wait()
    assert "Cancelado" in t.msg and len(t.P.stems) == 5


def test_afinar_pela_tela(tmp_path, xml, tela):
    t = tela(TJ.gravar(tmp_path / "f", load_song(xml), semis=1.6), xml)
    t.wait()
    assert "430" in t.msg
    TJ.click(t, "afinar")
    t.wait()
    J = t.tuning
    assert J["steps"] == -2 and J["keep"] and J["t"] == pytest.approx(-.4, abs=.05)      # volta à afinação padrão
    assert J["bpm"] == pytest.approx(TJ.BPM, abs=1.5)
    _cabe(t)
    TJ.click(t, ("andamento", False))
    TJ.click(t, ("tom", 1))
    TJ.click(t, ("tom", -1))
    _cabe(t)
    TJ.click(t, "afina_ok")
    t.wait()
    assert t.P.transpose == 0 and abs(t.P.tuning()) < .06 and "(afinada).zip" in t.msg
    t.draw()
