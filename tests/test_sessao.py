"""Gravação de sessão (--gravar-sessao) e a comparação depois (ferramentas/comparar_sessao.py).

Um cantor sintético canta a demo dentro do app (sem janela); a sessão é gravada e comparada.
"""
import importlib.util
import json
import os
import tempfile
from pathlib import Path

import numpy as np

from openjam.app import App
from openjam.audio_io import FileInput, RingBuffer
from openjam.demo import demo_song, simulate_singer
from openjam.engine import AudioEngine
from openjam.sessao import SessionRecorder

SR = 44100
_spec = importlib.util.spec_from_file_location(
    "comparar_sessao", Path(__file__).resolve().parents[1] / "ferramentas" / "comparar_sessao.py")
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)


def _sessao(base, atraso=0.0, latencia=0.0, errado=0, pular=False):
    s = demo_song()
    sig = simulate_singer(s.voices[0], wrong_every=errado)
    sig = np.r_[np.zeros(int(atraso * SR), np.float32), sig]
    app = App(s, FileInput(sig, SR), latency=latencia, engine=AudioEngine(SR, "null"))
    SessionRecorder(base, SR).attach(app)
    app.clock.running = True
    t = 0.0
    while t < s.duration + 1.2:
        app.update(t)
        t += 1 / 60
        if pular and abs(t - 2.0) < 1 / 120:
            app.restart(); t = 0.0; pular = False
    return app.recorder.save(), app


def test_grava_e_reproduz_o_que_o_app_leu():
    base = tempfile.mkdtemp()
    pasta, app = _sessao(base, pular=True)
    for f in ("voz.flac", "blocos.csv", "quadros.csv", "sessao.json"):
        assert os.path.exists(os.path.join(pasta, f)), f
    meta = json.load(open(os.path.join(pasta, "sessao.json")))
    assert meta["eventos"][0]["evento"] == "recomecar"
    assert len(meta["notas"]) == len(app.song.voices[0].notes)
    r = cs.comparar(pasta, desenhar=False, verbose=False)
    assert r["consistencia"] == 100.0                      # mesmas amostras → mesma altura
    assert abs(r["pontuacao_quadros"] - app.result()[1]) < 0.01   # conta refeita = a do app
    assert abs(r["pontuacao_reanalise"] - app.result()[1]) < 2
    assert 55 <= r["ritmo"]["qps"] <= 65 and r["ritmo"]["buracos"] == 0


def test_acha_latencia_errada_e_nota_errada():
    base = tempfile.mkdtemp()
    pasta, _ = _sessao(base, atraso=0.12)                   # canta 120 ms atrasado
    r = cs.comparar(pasta, desenhar=False, verbose=False)
    assert 0.12 <= r["melhor_latencia"] <= 0.17, r["melhor_latencia"]   # + janela de análise
    assert r["pontuacao_melhor"] > r["pontuacao_reanalise"] + 5
    entradas = [n["entrada_ms"] for n in r["notas"] if n["entrada_ms"] is not None]
    assert 90 <= np.median(entradas) <= 150

    pasta, _ = _sessao(base, errado=4)                      # 1 nota em 4, 2 semitons acima
    r = cs.comparar(pasta, desenhar=False, verbose=False)
    fora = [n for n in r["notas"] if abs(n["desvio_mediano"]) > 150]
    assert len(fora) == len(r["notas"]) // 4, len(fora)
    assert abs(r["melhor_latencia"] - 0.0) <= 0.05


def test_ring_buffer_conta_amostras():
    rb = RingBuffer(1000)
    rb.write(np.arange(700, dtype=np.float32))
    rb.write(np.arange(700, 1500, dtype=np.float32))
    x, total = rb.latest_counted(100)
    assert total == 1500 and x[-1] == 1499 and x[0] == 1400


def test_grava_do_microfone_pelo_callback(monkeypatch):
    """Caminho do microfone de verdade: blocos chegando pelo callback do sounddevice
    (um InputStream falso), com o app lendo no meio e o relógio da música andando."""
    import sys
    import types

    class StreamFalso:
        def __init__(self, callback=None, **kw):
            self.cb = callback
        def start(self): pass
        def stop(self): pass
        def close(self): pass

    falso = types.SimpleNamespace(InputStream=StreamFalso, query_devices=lambda *a, **k: {})
    monkeypatch.setitem(sys.modules, "sounddevice", falso)
    from openjam.audio_io import MicInput
    mic = MicInput(SR, block=512)
    s = demo_song()
    sig = simulate_singer(s.voices[0])
    app = App(s, mic, latency=0.0, engine=AudioEngine(SR, "null"))
    rec = SessionRecorder(tempfile.mkdtemp(), SR)
    rec.attach(app)
    relogio = {"t": 0.0}
    app.clock.now = lambda: relogio["t"]          # o relógio que o tap consulta
    app.clock.running = True
    n = 0
    while n + 512 <= len(sig) and n < SR * 12:
        bloco = sig[n:n + 512].reshape(-1, 1)
        n += 512
        relogio["t"] = n / SR
        mic.stream.cb(bloco, 512, None, types.SimpleNamespace(input_overflow=False))
        if (n // 512) % 3 == 0:                    # o app lê a cada ~35 ms
            app.update(relogio["t"])
    pasta = rec.save()
    r = cs.comparar(pasta, desenhar=False, verbose=False)
    assert r["consistencia"] == 100.0
    assert abs(r["pontuacao_quadros"] - app.result()[1]) < 0.01
    assert abs(r["melhor_latencia"]) <= 0.05
