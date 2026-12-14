"""Editor de partituras do professor (openjam/editor_partitura.py e
ferramentas/editor_partituras.py): projeto ↔ MusicXML, o importador MusicXML com
instrumentos, e o pacote de faixas do Moises com a sincronia pelo metrônomo."""
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "ferramentas"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("OPENJAM_CACHE", tempfile.mkdtemp())
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from openjam import editor_partitura as E  # noqa: E402
from openjam.importers import load_song  # noqa: E402
from openjam.importers.musicxml import load_musicxml  # noqa: E402

TMP = tempfile.mkdtemp()


def projeto():
    return {"titulo": "Exercício 1", "artista": "Prof. Ana", "bpm": 120, "compasso": [4, 4],
            "compassos": 2, "trilhas": [
                {"tipo": "voz", "nome": "Voz", "notas": [
                    {"t": 0, "d": 24, "p": 64, "letra": "can-"}, {"t": 24, "d": 36, "p": 65, "letra": "tar"},
                    {"t": 72, "d": 48, "p": 67, "letra": "lá"},      # atravessa a barra: ligadura
                    {"t": 128, "d": 8, "p": 60}]},                   # tercina
                {"tipo": "guitarra", "nome": "Guitarra", "afinacao": [40, 45, 50, 55, 59, 64], "notas": [
                    {"t": 0, "d": 24, "p": 40, "corda": 6, "casa": 0},
                    {"t": 0, "d": 24, "p": 47, "corda": 5, "casa": 2},
                    {"t": 24, "d": 12, "p": 52, "corda": 4, "casa": 2}]},
                {"tipo": "baixo", "nome": "Baixo", "afinacao": [28, 33, 38, 43],
                 "notas": [{"t": 0, "d": 96, "p": 28, "corda": 4, "casa": 0}]},
                {"tipo": "teclado", "nome": "Teclado", "notas": [
                    {"t": 0, "d": 96, "p": 48}, {"t": 0, "d": 24, "p": 64}, {"t": 0, "d": 24, "p": 67}]},
                {"tipo": "bateria", "nome": "Bateria", "notas": [
                    {"t": 0, "d": 6, "p": 36}, {"t": 0, "d": 6, "p": 42}, {"t": 24, "d": 6, "p": 38}]}]}


def _key(tr):
    return sorted((n["t"], n["d"], n["p"], n.get("letra", ""), n.get("corda"), n.get("casa"))
                  for n in tr["notas"])


def test_figuras():
    for ticks in range(1, 200):
        parts = E.split_duration(ticks)
        assert sum(p[0] for p in parts) == ticks
    assert [p[1:] for p in E.split_duration(24)] == [("quarter", 0, False)]
    assert [p[1:] for p in E.split_duration(36)] == [("quarter", 1, False)]
    assert [p[1:] for p in E.split_duration(8)] == [("eighth", 0, True)]     # tercina
    assert len(E.split_duration(30)) == 2                                    # semínima + semicolcheia


def test_ida_e_volta_e_o_app_le():
    p = os.path.join(TMP, "exercicio.musicxml")
    E.save_musicxml(projeto(), p)
    volta = E.musicxml_to_project(p)
    assert volta["bpm"] == 120 and volta["compasso"] == [4, 4] and volta["compassos"] == 2
    assert [t["tipo"] for t in volta["trilhas"]] == ["voz", "guitarra", "baixo", "teclado", "bateria"]
    for a, b in zip(projeto()["trilhas"], volta["trilhas"]):
        assert _key(a) == _key(b), a["tipo"]

    s = load_song(p)                                  # como o OpenJam abre
    assert s.title == "Exercício 1" and s.artist == "Prof. Ana" and s.bpm == 120
    kinds = [v.instrument for v in s.voices]
    assert kinds == ["voz", "guitarra", "baixo", "teclado", "bateria"]
    voz, gtr, bx, tec, bat = s.voices
    assert [n.lyric for n in voz.notes[:3]] == ["can-", "tar", "lá"]
    assert abs(voz.notes[2].end - 2.5) < 1e-6         # a ligadura sobre a barra soma
    assert abs(voz.notes[3].end - voz.notes[3].start - 1 / 6) < 1e-6   # tercina: 1/3 de tempo
    assert gtr.tuning == (40, 45, 50, 55, 59, 64)
    assert [(n.string, n.fret, n.scored) for n in gtr.notes[:2]] == [(5, 2, True), (6, 0, False)]
    assert bx.tuning == (28, 33, 38, 43) and bx.notes[0].string == 4
    assert {n.midi: n.hand for n in tec.notes} == {67: "D", 64: "D", 48: "E"}
    assert sorted(n.midi for n in bat.notes) == [36, 38, 42]
    assert s.beats[0] == (0.0, True) and len([b for b in s.beats if b[1]]) == 3


def test_musicxml_valido_pelo_esquema():
    """Quando o esquema oficial do MusicXML 4.0 estiver disponível (MUSICXML_XSD), valida."""
    xsd = os.environ.get("MUSICXML_XSD")
    if not xsd or not os.path.exists(xsd):
        return
    from lxml import etree
    schema = etree.XMLSchema(etree.parse(xsd))
    p = os.path.join(TMP, "valida.musicxml")
    E.save_musicxml(projeto(), p)
    doc = etree.parse(p, etree.XMLParser(load_dtd=False, no_network=True))
    assert schema.validate(doc), schema.error_log


def test_voz_uma_nota_por_vez():
    pr = projeto()
    pr["trilhas"] = [{"tipo": "voz", "nome": "Voz", "notas": [
        {"t": 0, "d": 48, "p": 60, "letra": "a"}, {"t": 24, "d": 24, "p": 62, "letra": "b"},
        {"t": 24, "d": 24, "p": 50}]}]
    p = os.path.join(TMP, "mono.musicxml")
    E.save_musicxml(pr, p)
    s = load_song(p)
    assert len(s.voices) == 1                        # não virou "voz 1" e "voz 2"
    assert [(n.midi, n.lyric) for n in s.voices[0].notes] == [(60, "a"), (62, "b")]
    assert abs(s.voices[0].notes[0].end - 0.5) < 1e-6


def test_importador_reconhece_instrumentos_de_outros_programas():
    """Arquivo como o do MuseScore: o tipo da parte vem do timbre e da tablatura; o coral
    continua sendo voz (inclusive a parte "Baixo")."""
    xml = """<?xml version="1.0"?><score-partwise version="4.0"><part-list>
      <score-part id="P1"><part-name>Electric Guitar</part-name>
        <midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>30</midi-program></midi-instrument></score-part>
      <score-part id="P2"><part-name>Piano</part-name>
        <midi-instrument id="P2-I1"><midi-channel>2</midi-channel><midi-program>1</midi-program></midi-instrument></score-part>
      <score-part id="P3"><part-name>Drumset</part-name>
        <midi-instrument id="P3-I37"><midi-channel>10</midi-channel><midi-unpitched>37</midi-unpitched></midi-instrument></score-part>
      </part-list>
      <part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>
        <note><pitch><step>E</step><octave>3</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type>
        <notations><technical><string>4</string><fret>2</fret></technical></notations></note></measure></part>
      <part id="P2"><measure number="1"><attributes><divisions>1</divisions></attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note>
        <note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note></measure></part>
      <part id="P3"><measure number="1"><attributes><divisions>1</divisions><clef><sign>percussion</sign></clef></attributes>
        <note><unpitched><display-step>F</display-step><display-octave>4</display-octave></unpitched><duration>2</duration><instrument id="P3-I37"/><voice>1</voice></note>
        <note><unpitched><display-step>C</display-step><display-octave>5</display-octave></unpitched><duration>2</duration><voice>1</voice></note>
      </measure></part></score-partwise>"""
    p = os.path.join(TMP, "outro.musicxml")
    open(p, "w").write(xml)
    s = load_musicxml(p)
    assert [v.instrument for v in s.voices] == ["guitarra", "teclado", "bateria"]
    assert (s.voices[0].notes[0].string, s.voices[0].notes[0].fret) == (4, 2)
    assert sorted(n.midi for n in s.voices[1].notes) == [60, 64]      # acorde inteiro
    assert [n.midi for n in s.voices[2].notes] == [36, 38]            # pelo instrumento / pela posição
    coral = load_song(os.path.join(ROOT, "exemplos", "coral_teste.musicxml"))
    assert all(v.instrument == "voz" for v in coral.voices)


def test_guitar_pro_vira_projeto():
    pr = E.open_any(os.path.join(ROOT, "exemplos", "groove_de_teste_baixo.gp5"))
    assert pr["tipo"] == "partitura" and pr["caminho"] is None       # salvar pede um nome
    kinds = [t["tipo"] for t in pr["projeto"]["trilhas"]]
    assert kinds == ["guitarra", "baixo"]
    bx = next(t for t in pr["projeto"]["trilhas"] if t["tipo"] == "baixo")
    assert all(n.get("corda") and n.get("casa") is not None for n in bx["notas"])


# --------------------------------------------------------------- faixas do Moises
def _pacote():
    import test_sincronia as T
    return T._pacote()


def test_pacote_partitura_no_tempo_do_metronomo():
    _song, zp, lrc = _pacote()
    info = E.open_any(zp)
    assert info["tipo"] == "pacote" and info["fonte_batidas"] == "metronomo"
    assert [t["tipo"] for t in info["projeto"]["trilhas"]] == ["voz", "guitarra", "baixo", "bateria"]
    beats = info["batidas"]
    k0 = next(i for i, (_t, down) in enumerate(beats) if down)
    pontos = [[k - k0, t] for k, (t, _d) in enumerate(beats)]        # 1 clique = 1 semínima
    pr = info["projeto"]
    pr["bpm"] = 90
    pr["trilhas"][0]["notas"] = [{"t": 24 * q, "d": 12, "p": 60, "letra": "lá"} for q in range(0, 40, 4)]
    assert E.save_to_package(zp, pr, pontos) == "partitura.musicxml"
    assert "partitura.musicxml" in zipfile.ZipFile(zp).namelist()

    s = load_song(zp)                                                # como o OpenJam abre
    got = np.array([n.start for n in s.voices[0].notes])
    want = np.array([beats[k0 + q][0] for q in range(0, 40, 4)])     # andamento variando!
    assert np.abs(got - want).max() < 0.002
    assert {st.name: st.voice_idx for st in s.stems}["Voz"] == 0     # a faixa de voz abaixa

    again = E.open_any(zp)                                           # reabrir: tudo volta
    assert again["partitura"] == "partitura.musicxml" and len(again["pontos"]) == len(pontos)
    assert again["projeto"]["trilhas"][0]["notas"][0] == {"t": 0, "d": 12, "p": 60, "letra": "lá"}

    linhas, ajuste = E.read_lyrics(lrc)
    assert ajuste is None
    assert linhas[0]["texto"].startswith("vou tocar") and len(linhas[0]["palavras"]) == 6
    # com o pacote: a letra (1,7 s adiantada) é encaixada na faixa de voz
    import test_sincronia as T
    linhas, ajuste = E.read_lyrics(lrc, zp)
    assert ajuste["aplicado"] and abs(ajuste["segundos"] - 1.7) < 0.06
    assert abs(linhas[0]["inicio"] - T.linhas_esperadas()) < 0.06


# --------------------------------------------------------------- servidor
def _post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-OpenJam": "1"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def test_servidor_salva_abre_e_serve_a_pagina():
    import editor_partituras as srv
    srv.STATE["sem_janelas"] = True
    httpd = srv.serve(18765)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        page = urllib.request.urlopen(base + "/", timeout=10).read().decode()
        assert "editor.js" in page and "Testar no OpenJam" in page
        assert urllib.request.urlopen(base + "/editor.js", timeout=10).status == 200
        assert _post(base + "/api/inicial", {})["tipo"] == "novo"
        # sem janela de arquivos: a página pergunta o caminho
        assert _post(base + "/api/salvar", {"projeto": projeto()})["erro"] == "sem-janela"
        dest = os.path.join(TMP, "pelo_servidor")
        r = _post(base + "/api/salvar", {"projeto": projeto(), "novo_caminho": dest})
        assert r["caminho"] == dest + ".musicxml" and os.path.exists(r["caminho"])
        r = _post(base + "/api/abrir", {"caminho": dest + ".musicxml"})
        assert r["tipo"] == "partitura" and len(r["projeto"]["trilhas"]) == 5
        r = _post(base + "/api/testar", {"projeto": projeto(), "caminho": dest + ".musicxml",
                                         "trilha": 1, "simular": True})
        assert "--instrumento guitarra --voz 2" in r["comando"]
        assert "erro" in _post(base + "/api/abrir", {"caminho": "/nao/existe.musicxml"})
        # outro site não consegue mandar pedidos (sem o cabeçalho → 403)
        req = urllib.request.Request(base + "/api/inicial", b"{}", {"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=10)
            assert False, "devia ter sido barrado"
        except urllib.error.HTTPError as e:
            assert e.code == 403
    finally:
        httpd.shutdown()
