"""Editar/apagar a letra e passar som de uma faixa para outra."""
import os
import zipfile

import numpy as np
import soundfile as sf

from openjam import sincronia as S

LRC = "[00:01.00]um dois tres\n[00:03.00]quatro cinco\n[00:05.00]seis\n"


def _pack(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJAM_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("OPENJAM_DATA", str(tmp_path / "data"))
    sr, t = 44100, np.arange(44100 * 8) / 44100
    zp = str(tmp_path / "Banda - Musica.zip")
    with zipfile.ZipFile(zp, "w") as z:
        for name, f in (("Banda - Musica-Vocals.wav", 440), ("Banda - Musica-Guitar.wav", 220)):
            x = (0.2 * np.sin(2 * np.pi * f * t)).astype(np.float32)
            sf.write(str(tmp_path / name), np.stack([x, x], 1), sr, subtype="FLOAT")
            z.write(tmp_path / name, name)
        z.writestr("letra.lrc", LRC)
    P = S.Projeto()
    P.load_stems(zp)
    return P, zp


def test_editar_e_apagar_letra(tmp_path, monkeypatch):
    P, zp = _pack(tmp_path, monkeypatch)
    P.set_line_text(0, "um 2 tres")
    P.drop_lines([1])
    assert [ln.text for ln in P.lyrics_raw] == ["um 2 tres", "seis"]
    P.save()
    Q = S.Projeto(); Q.load_stems(zp)
    assert [ln.text for ln in Q.lyrics_raw] == ["um 2 tres", "seis"]
    assert abs(Q.lyrics_raw[1].start - 5.0) < 0.02
    Q.remove_lyrics()
    assert Q.undo() and len(Q.lyrics_raw) == 2
    Q.remove_lyrics(); Q.save()
    R = S.Projeto(); R.load_stems(zp)
    assert R.lyrics_raw == []


def test_passar_som_de_faixa(tmp_path, monkeypatch):
    P, zp = _pack(tmp_path, monkeypatch)
    voz = next(i for i, st in enumerate(P.stems) if st.kind == "voz")
    gtr = 1 - voz
    antes = {i: P.audio[P.stems[i].path].copy() for i in (voz, gtr)}
    P.clean(voz, gtr, 2.0, 3.0)
    v, g = (P.audio[P.stems[i].path] for i in (voz, gtr))
    mid = slice(int(2.2 * S.SR), int(2.8 * S.SR))
    assert np.abs(v[mid]).max() < 1e-6
    assert np.allclose(v + g, antes[voz] + antes[gtr], atol=1e-5)      # a soma não muda
    assert P.undo() and np.allclose(P.audio[P.stems[voz].path], antes[voz])
    P.clean(voz, gtr, 2.0, 3.0)
    out = P.save()
    assert "originais" in out[0]
    x, sr = sf.read(P.stems[voz].path, dtype="float32")
    assert np.abs(x[int(2.2 * sr):int(2.8 * sr)]).max() < 1e-6 and np.abs(x[sr:int(1.5 * sr)]).max() > 0.1
    o, _ = sf.read(os.path.join(P.originals_dir(), "Banda - Musica-Vocals.wav"), dtype="float32")
    assert np.abs(o[int(2.2 * sr):int(2.8 * sr)]).max() > 0.1
    Q = S.Projeto(); Q.load_stems(zp)
    q = Q.audio[next(st for st in Q.stems if st.kind == "voz").path]
    assert np.abs(q[int(2.2 * S.SR):int(2.8 * S.SR)]).max() < 1e-6


def test_tela(tmp_path, monkeypatch):
    import pygame
    from openjam.sync_tool import Tool
    P, zp = _pack(tmp_path, monkeypatch)
    T = Tool([zp], headless=True, audio=False)
    T.wait(); T.draw()
    lane = T.lanes()
    y = lane["Letra"].centery
    x = int(T.x_of(T.P.lyric_lines()[1].start)) + 30
    T.mouse_down((x, y), 1); T.mouse_up((x, y))
    assert T.sel_line == 1
    T.draw(); T.press("editar_linha")
    T.editing.value = "novo texto"
    T.draw(); T.press("texto_ok")
    assert T.P.lyrics_raw[1].text == "novo texto"
    T.press("apagar_linha")
    assert len(T.P.lyrics_raw) == 2
    T.press(("modo", "limpar")); T.draw()
    g = lane["Gravação"]
    a, b = int(T.x_of(2.0)), int(T.x_of(3.0))
    T.mouse_down((a, g.centery), 1); T.mouse_move((b, g.centery)); T.mouse_up((b, g.centery))
    assert T.mark and abs(T.mark[0] - 2.0) < 0.1
    T.draw()
    T.press(("limpa", 1 - T.ref_stem))
    assert len(T.P.cleans) == 1
    T.key(pygame.K_z, pygame.KMOD_CTRL)
    assert not T.P.cleans
