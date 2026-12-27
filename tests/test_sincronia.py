"""Sincronia partitura/letra × faixas gravadas (openjam/sincronia.py e
ferramentas/sincronizar.py). As "faixas do Moises" são sintetizadas aqui a partir de
uma partitura conhecida, tocada com introdução, andamento que varia e imprecisão humana;
assim sabemos exatamente onde cada nota deveria cair."""
import glob
import os
import sys
import tempfile
import zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "ferramentas"))
os.environ["OPENJAM_CACHE"] = tempfile.mkdtemp()
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import soundfile as sf  # noqa: E402

from openjam import sincronia as S  # noqa: E402
from openjam.backing import kick, snare, stick  # noqa: E402
from openjam.demo import simulate_singer  # noqa: E402
from openjam.guitar import synth_pluck  # noqa: E402
from openjam.importers import load_song  # noqa: E402
from openjam.importers.stems import _beats_cached, load_stems  # noqa: E402
from openjam.model import Note, Song, TimeMap, Voice  # noqa: E402

GP = os.path.join(ROOT, "exemplos", "groove_de_teste_baixo.gp5")
SR = 44100
PRE = "Artista - Groove de teste _Official Video_-"
SUF = "-E minor-90bpm-440hz"


def tempo_real(s):
    """Partitura → gravação: 5,3 s de introdução, 2% mais lenta e um andamento que
    oscila ±0,4 s (o baterista acelera e freia)."""
    return 5.3 + np.asarray(s) * 0.98 + 0.4 * np.sin(2 * np.pi * np.asarray(s) / 30)


def _put(buf, x, t):
    i = int(round(t * SR))
    if 0 <= i < len(buf):
        x = x[: len(buf) - i]
        buf[i:i + len(x)] += x


def faixas(song, pasta, mapa=tempo_real, metronomo=True, voz=None, jitter=0.01):
    """Grava faixas no padrão de nomes do Moises."""
    os.makedirs(pasta, exist_ok=True)
    rng = np.random.default_rng(0)
    n = int((float(mapa(song.duration)) + 3) * SR)
    for v, nome, kw in ((song.voices[0], "Guitar", {}),
                        (song.voices[1], "Bass", dict(bright=0.4, click=0.03))):
        buf = np.zeros(n, np.float32)
        for nt in v.notes:
            a, b = float(mapa(nt.start)) + rng.normal(0, jitter), float(mapa(nt.end))
            _put(buf, synth_pluck(nt.midi, max(0.05, b - a), SR, amp=0.25, **kw), a)
        sf.write(os.path.join(pasta, f"{PRE}{nome}{SUF}.wav"), buf, SR)
    bat, clk = np.zeros(n, np.float32), np.zeros(n, np.float32)
    k, sn = kick(SR), snare(SR, rng)
    for i, (t, down) in enumerate(song.beats):
        a = float(mapa(t))
        _put(bat, 0.6 * k if i % 2 == 0 else 0.4 * sn, a + rng.normal(0, jitter))
        _put(clk, stick(SR, accent=down), a)
    sf.write(os.path.join(pasta, f"{PRE}Drums{SUF}.wav"), bat, SR)
    if metronomo:
        sf.write(os.path.join(pasta, f"{PRE}Metronome{SUF}.wav"), clk, SR)
    if voz is not None:
        x = simulate_singer(voz, SR)
        sf.write(os.path.join(pasta, f"{PRE}Vocals{SUF}.wav"),
                 0.6 * np.pad(x, (0, max(0, n - len(x))))[:n], SR)
    return pasta


def _alinha(song, pasta):
    st = load_stems(pasta, analyze=False, score=False).stems
    audio = {x.path: S.load_mono(x.path) for x in st}
    grade = "metrônomo" if any(x.kind == "metronomo" for x in st) else "bateria"
    return S.align_score(song, st, audio, _beats_cached(st), grade)


def _erro_ms(r, song, mapa=tempo_real):
    on = np.array([n.start for v in song.voices for n in v.notes])
    return np.abs(r.timemap(on) - mapa(on)) * 1000


# ------------------------------------------------------------------- mapa
def test_timemap():
    tm = TimeMap([(0, 2), (10, 12), (20, 32)])
    assert tm(5) == 7 and tm(15) == 22
    assert abs(tm(-1) - 1) < 1e-9 and abs(tm(21) - 34) < 1e-9     # inclinação das pontas
    assert abs(tm.inverse(22) - 15) < 1e-9
    assert TimeMap([(3, 5)])(10) == 12                              # um ponto = deslocamento
    assert len(TimeMap([(0, 1), (1, 0.5), (2, 3)]).points) == 2     # tira o que volta no tempo
    s = Song(voices=[Voice("v", [Note(1, 2, 60)])])
    s.beats = [(0.0, True), (10.0, True)]
    tm.apply(s)
    assert s.voices[0].notes[0].start == 3 and s.beats[1] == (12.0, True)


def test_categorias_e_pares():
    song = load_song(GP)
    with tempfile.TemporaryDirectory() as d:
        for nome in ("Guitar", "Bass", "Drums", "Vocals", "Metronome"):
            sf.write(os.path.join(d, f"{PRE}{nome}{SUF}.wav"), np.zeros(SR, np.float32), SR)
        st = load_stems(d, analyze=False).stems
        cats = {x.name: S.stem_category(x) for x in st}
        assert cats == {"Guitarras": "guitarra", "Baixo": "baixo", "Bateria": "bateria",
                        "Voz": "voz", "Metrônomo": "metronomo"}
        g = {x.label: x for x in S.pair_groups(song.voices, st)}
        assert set(g) == {"guitarra", "baixo"}
        assert [st[j].name for j in g["guitarra"].stems] == ["Guitarras"]


# ------------------------------------------------------------- precisão
def test_com_metronomo_e_andamento_variavel():
    song = load_song(GP)
    r = _alinha(song, faixas(song, tempfile.mkdtemp()))
    e = _erro_ms(r, song)
    assert r.confidence == "alta", r.describe()
    assert np.median(e) < 3 and e.max() < 10, (np.median(e), e.max())


def test_sem_metronomo_pela_bateria():
    song = load_song(GP)
    r = _alinha(song, faixas(song, tempfile.mkdtemp(), metronomo=False))
    e = _erro_ms(r, song)
    assert np.median(e) < 12 and np.percentile(e, 95) < 40, (np.median(e), np.percentile(e, 95))


def _forma(secoes, bpm=100):
    """Música sintética em seções (arpejo de guitarra + baixo), 2× cada progressão."""
    prog = {"A": [(40, 3), (45, 3), (43, 4), (47, 4)], "B": [(48, 4), (43, 4), (45, 3), (40, 3)],
            "C": [(41, 4), (43, 4), (45, 3), (47, 4)], "D": [(42, 4), (44, 3), (46, 4), (49, 3)]}
    spb = 60 / bpm
    g, b, beats, t = [], [], [], 0.0
    for sec in secoes:
        for _ in range(2):
            for root, terca in prog[sec]:
                for k in range(4):
                    beats.append((t + k * spb, k == 0))
                    for e in range(2):
                        iv = [0, 7, 12, 12 + terca][(2 * k + e) % 4]
                        g.append(Note(t + (2 * k + e) * spb / 2, t + (2 * k + e + 1) * spb / 2,
                                      root + 12 + iv))
                    b.append(Note(t + k * spb, t + (k + 0.9) * spb, root - 12 + (7 if k == 2 else 0)))
                t += 4 * spb
    s = Song(voices=[Voice("Guitarra", g, instrument="guitarra"),
                     Voice("Baixo", b, instrument="baixo")])
    s.beats, s.bpm = beats, bpm
    return s


def test_gravacao_com_trecho_a_mais():
    """A gravação tem um solo (D) que a partitura não tem: o trecho é pulado e o resto
    continua no lugar."""
    partitura = _forma("ABABCB")
    gravada = _forma("ABABDCB")
    L = 32 * 0.6

    def mapa(u):
        return 12.0 + np.asarray(u) * 1.02 + 0.6 * np.sin(2 * np.pi * np.asarray(u) / 45)

    def verdade(s):
        s = np.asarray(s, float)
        return mapa(np.where(s < 4 * L, s, s + L))
    r = _alinha(partitura, faixas(gravada, tempfile.mkdtemp(), mapa=mapa))
    e = _erro_ms(r, partitura, verdade)
    assert e.max() < 60, e.max()
    assert any("a mais" in n for n in r.notes), r.notes


# ------------------------------------------------ ferramenta, pacote e app
def _pacote():
    """Zip do Moises com voz + letra .lrc 1,7 s adiantada."""
    song = load_song(GP)
    bar = 60 / 90 * 4
    notas, linhas = [], []
    frases = ["vou tocar junto com a banda", "sem pressa de chegar no fim",
              "cada nota no seu lugar", "e a letra vem atrás de mim"]
    for k, txt in enumerate(frases):
        s0 = (2 + 3 * k) * bar
        for j in range(6):
            a = s0 + j * bar / 4
            notas.append(Note(float(tempo_real(a)), float(tempo_real(a + bar / 4 * 0.9)),
                              57 + [0, 2, 4, 5, 4, 2][j]))
        linhas.append((float(tempo_real(s0)), txt))
    work = tempfile.mkdtemp()
    d = faixas(song, os.path.join(work, "faixas"), voz=Voice("voz", notas))
    zp = os.path.join(work, f"{PRE[:-1]}{SUF}.zip")
    with zipfile.ZipFile(zp, "w") as z:
        for f in sorted(glob.glob(d + "/*.wav")):
            z.write(f, os.path.basename(f))
    lrc = os.path.join(work, "letra.lrc")
    with open(lrc, "w") as f:
        f.write("[ti:Groove de teste]\n[ar:Artista]\n")
        for t, txt in linhas:
            t -= 1.7
            f.write(f"[{int(t // 60):02d}:{t % 60:05.2f}]{txt}\n")
    return song, zp, lrc


def test_projeto_grava_e_o_app_le():
    song, zp, lrc = _pacote()
    P = S.Projeto()
    P.add(zp)
    P.add(GP)
    P.add(lrc)
    r = P.sync_score()
    a = P.sync_lyrics()
    assert r.confidence == "alta"
    assert a is not None and abs(a.shift - 1.7) < 0.06, a
    P.save()
    assert {"openjam.toml", os.path.basename(GP)} <= set(zipfile.ZipFile(zp).namelist())
    assert "letra.lrc" in zipfile.ZipFile(zp).namelist()         # letra DENTRO do zip
    assert not os.path.exists(os.path.splitext(zp)[0] + ".lrc")  # e nada solto ao lado
    s = load_song(zp)                                            # como o OpenJam abre
    orig = np.array([n.start for n in song.voices[0].notes])
    got = np.array([n.start for n in s.voices[0].notes])
    assert np.abs(got - tempo_real(orig)).max() < 0.01
    assert abs(s.beats[0][0] - 5.3) < 0.01                       # compassos também
    ligado = {st.name: st.voice_idx for st in s.stems}
    assert ligado["Guitarras"] == 0 and ligado["Baixo"] == 1 and ligado["Voz"] is None
    assert abs(s.lyrics[0].start - linhas_esperadas()) < 0.06
    # reabrir: a sincronia salva volta sem recalcular
    P2 = S.Projeto()
    P2.add(zp)
    assert P2.score is not None and P2.auto is not None and P2.result is None
    assert abs(P2.lyric_offset_ms - P.lyric_offset_ms) <= 1


def linhas_esperadas():
    return float(tempo_real(2 * 60 / 90 * 4))


def test_ajustes_manuais():
    P = S.Projeto()
    P.score = load_song(GP)
    P.auto = TimeMap([(0, 5), (40, 45)])
    P.nudge_score(0.1)
    assert abs(P.timemap(10) - 15.1) < 1e-9                       # tudo junto
    P.pin(10, 15.1)                                              # fixa o compasso certo
    P.pin(20, 26.0)                                              # corrige um mais à frente
    assert abs(P.timemap(10) - 15.1) < 1e-9 and abs(P.timemap(20) - 26.0) < 1e-9
    assert abs(P.timemap(15) - 20.55) < 1e-9                      # rampa entre os dois
    assert abs(P.timemap(30) - 36.0) < 1e-9                       # depois: constante
    P.undo()
    assert abs(P.timemap(20) - 25.1) < 1e-9
    P.lyrics_raw = [1]
    P.nudge_lyrics(50)
    assert P.lyric_offset_ms == -50                               # mais tarde = offset menor


def test_manifesto_mantem_comentarios():
    old = ('# minhas notas\ntitulo = "X"\npartitura = "velha.mid"\n\n[[faixa]]\n'
           'arquivo = "a.wav"\ntipo = "voz"\n\n[sincronia]\npontos = [[0.0, 1.0]]\n')
    txt = S.build_manifest(old, "nova.gp5", TimeMap([(0, 1.5), (2, 3.5)]),
                           [{"arquivo": "b.wav", "nome": "B", "tipo": "acompanhamento"}])
    try:
        import tomllib
    except ImportError:   # Python 3.10
        import tomli as tomllib
    d = tomllib.loads(txt)
    assert "# minhas notas" in txt and d["titulo"] == "X" and d["partitura"] == "nova.gp5"
    assert [f["arquivo"] for f in d["faixa"]] == ["a.wav"]       # as faixas do usuário ficam
    assert d["sincronia"]["pontos"] == [[0.0, 1.5], [2.0, 3.5]]
    # regravar por cima (listas de números em várias linhas não são cabeçalhos)
    txt2 = S.build_manifest(txt, "nova.gp5", TimeMap([(0, 2.0), (2, 4.0), (4, 6.5)]),
                            dueto={"origem": "v.wav", "arquivos": ["1.flac", "2.flac"],
                                   "trechos": [[0, 5, 1], [5, 9, 2]]})
    txt3 = S.build_manifest(txt2, None, None, dueto=None, keep_sync=True)
    d2, d3 = tomllib.loads(txt2), tomllib.loads(txt3)
    assert d2["sincronia"]["pontos"][-1] == [4.0, 6.5] and d2["dueto"]["trechos"][1] == [5, 9, 2]
    assert "dueto" not in d3 and d3["sincronia"] == d2["sincronia"] and d3["titulo"] == "X"


def test_guitar_pro_numa_pasta_de_faixas():
    with tempfile.TemporaryDirectory() as d:
        import shutil
        shutil.copy(GP, d)
        sf.write(os.path.join(d, "drums.wav"), np.zeros(SR, np.float32), SR)
        sf.write(os.path.join(d, "bass.wav"), np.zeros(SR, np.float32), SR)
        s = load_song(d)
        assert [v.name for v in s.voices] == ["Guitarra base", "Baixo"]


def test_janela_arrastar_compasso_e_salvar():
    import sincronizar as T
    song, zp, lrc = _pacote()
    tool = T.Tool([zp, GP, lrc], headless=True, audio=False)
    tool.wait()
    tool.frame()
    assert "confiança alta" in tool.msg, tool.msg
    L = tool.lanes()
    sc, a, num = tool.downbeats()[5]
    tool.view_t0 = a - 3
    tool.set_mode("trechos")
    x, y = float(tool.x_of(a)), L["Gravação"].centery           # compassos: na onda
    tool.mouse_down((x, y), 1)
    tool.mouse_move((x + 35, y))
    tool.mouse_up((x + 35, y))
    assert abs(tool.P.timemap(sc) - a - 35 / tool.pps) < 1e-6
    tool.key(tool.pg.K_z, tool.pg.KMOD_CTRL)                     # desfazer
    assert not tool.P.pins
    tool.refresh_guide(force=True)
    assert any(t.kind == "guia" for t in tool.engine.tracks)
    tool.key(tool.pg.K_s, tool.pg.KMOD_CTRL)
    tool.wait()
    assert tool.msg.startswith("Salvo"), tool.msg
    tool.draw()


def test_letra_arrastar_linha_move_ela_e_as_seguintes():
    song, zp, lrc = _pacote()
    P = S.Projeto()
    P.add(zp)
    P.add(lrc)
    antes = [ln.start for ln in P.lyric_lines()]
    P._remember()
    P.shift_lines_from(2, 0.5)                                   # da 3ª linha em diante
    depois = [ln.start for ln in P.lyric_lines()]
    assert depois[:2] == antes[:2]                               # as anteriores não mexem
    assert np.allclose(np.array(depois[2:]) - antes[2:], 0.5)
    assert P.shift_lines_from(2, -99.0) > -99.0                  # não passa da anterior
    P.undo()
    assert [ln.start for ln in P.lyric_lines()] == antes
    P.shift_lines_from(2, 0.5)
    P.save()
    lidas = load_song(zp).lyrics                                 # a letra de dentro do zip
    assert np.allclose([ln.start for ln in lidas], depois, atol=0.006)
    assert not any(P.line_shift)                                 # correção já está no texto
    assert np.allclose([ln.start for ln in load_song(zp).lyrics], depois, atol=0.006)


def test_janela_arrastar_linha_da_letra():
    import sincronizar as T
    song, zp, lrc = _pacote()
    tool = T.Tool([zp, lrc], headless=True, audio=False)
    tool.wait()
    lines = tool.P.lyric_lines()
    antes = [ln.start for ln in lines]
    tool.view_t0 = lines[1].start - 2
    tool.set_mode("trechos")
    L = tool.lanes()
    x, y = float(tool.x_of(lines[1].start + 0.3)), L["Letra"].centery
    tool.mouse_down((x, y), 1)
    tool.mouse_move((x + 0.4 * tool.pps, y))                     # 0,4 s mais tarde
    tool.mouse_up((x + 0.4 * tool.pps, y))
    depois = [ln.start for ln in tool.P.lyric_lines()]
    assert depois[0] == antes[0]
    assert np.allclose(np.array(depois[1:]) - antes[1:], 0.4, atol=0.011)
    assert "as seguintes" in tool.msg and "anteriores ficaram" in tool.msg
    # começar num espaço vazio entre a 2ª e a 3ª linha: move da 3ª em diante
    meio = [ln.start for ln in tool.P.lyric_lines()]
    x = float(tool.x_of((tool.P.lyric_lines()[1].end + meio[2]) / 2))
    tool.mouse_down((x, y), 1)
    tool.mouse_move((x - 0.2 * tool.pps, y))
    tool.mouse_up((x - 0.2 * tool.pps, y))
    fim = [ln.start for ln in tool.P.lyric_lines()]
    assert fim[:2] == meio[:2] and np.allclose(np.array(fim[2:]) - meio[2:], -0.2, atol=0.011)
    tool.draw()


def test_trechos_do_dueto():
    segs = S.paint_segments([], 0, 10, 1)
    segs = S.paint_segments(segs, 4, 6, 2)
    assert segs == [[0, 4, 1], [4, 6, 2], [6, 10, 1]]
    segs = S.paint_segments(segs, 3, 7, 0)                       # apaga
    assert segs == [[0, 3, 1], [7, 10, 1]]
    assert S.paint_segments(segs, 3, 7, 1) == [[0, 10, 1]]        # junta vizinhos iguais


def test_dividir_vocal_entre_dois_cantores():
    song, zp, lrc = _pacote()
    P = S.Projeto()
    P.add(zp)
    P.add(lrc)
    P.sync_lyrics()
    L = P.lyric_lines()
    span = lambda i: (L[i].start - 0.25, (L[i + 1].start if i + 1 < len(L) else L[i].end + 1) - 0.25)
    for i, who in enumerate((1, 2, 1, 3)):
        P.paint_duet(*span(i), who)
    P.save()
    names = zipfile.ZipFile(zp).namelist()
    assert sum(n.endswith((" - Cantor 1.flac", " - Cantor 2.flac")) for n in names) == 2
    s = load_song(zp)                                            # como o OpenJam abre
    assert [v.name for v in s.voices] == ["Cantor 1", "Cantor 2"]
    assert [ln.singer for ln in s.lyrics] == [1, 2, 1, 3]
    # cada cantor só tem notas nos seus trechos (e nos "juntos")
    for vi, mine in ((0, (0, 2, 3)), (1, (1, 3))):
        for n in s.voices[vi].notes:
            k = max(i for i in range(4) if span(i)[0] <= n.start + 0.05)
            assert k in mine, (vi, n.start, k)
    assert all(s.voices[vi].notes for vi in (0, 1))
    # reabrir: as marcações voltam e a faixa de voz original também
    P2 = S.Projeto()
    P2.add(zp)
    assert [w for _, _, w in P2.duet] == [1, 2, 1, 3]
    assert P2.vocal_stem().name == "Voz" and len(P2.stems) == 5
    # desfazer a divisão: volta a uma faixa de voz só
    P2.paint_duet(0, 1e6, 0)
    P2.save()
    s3 = load_song(zp)
    assert len(s3.voices) == 1 and not any(n.endswith(".flac") for n in zipfile.ZipFile(zp).namelist())


def test_janela_marcar_cantor_clicando_embaixo_da_linha():
    import sincronizar as T
    song, zp, lrc = _pacote()
    tool = T.Tool([zp, lrc], headless=True, audio=False)
    tool.wait()
    ln = tool.P.lyric_lines()[1]
    tool.view_t0 = ln.start - 2
    tool.key(tool.pg.K_2, 0)
    L = tool.lanes()
    x = float(tool.x_of(ln.start + 0.5))
    tool.mouse_down((x, L["Cantores"].centery), 1)
    tool.mouse_up((x, L["Cantores"].centery))
    assert tool.P.singer_at(ln.start + 0.5) == 2
    assert tool.P.singer_at(tool.P.lyric_lines()[0].start) == 0
    tool.draw()


def test_letra_mudar_onde_a_linha_acaba():
    song, zp, lrc = _pacote()
    P = S.Projeto()
    P.add(zp)
    P.add(lrc)
    antes = P.lyric_lines()
    fim = antes[1].end + 1.2                                     # a cantora vai mais longe
    assert abs(P.set_line_end(1, fim) - fim) < 1e-9
    depois = P.lyric_lines()
    assert abs(depois[1].end - fim) < 1e-9
    assert [ln.start for ln in depois] == [ln.start for ln in antes]       # ninguém se mexe
    assert [ln.end for ln in depois[2:]] == [ln.end for ln in antes[2:]]
    assert P.set_line_end(1, 1e6) <= depois[2].start                        # não passa da próxima
    assert P.set_line_end(1, 0) >= depois[1].start + 0.15                   # nem some
    P.set_line_end(1, fim)
    P.shift_lines_from(1, 0.3)                                   # mover depois de esticar
    esperado = P.lyric_lines()
    P.save()
    lidas = load_song(zp).lyrics                                 # a letra de dentro do zip
    for a, b in zip(lidas, esperado):
        assert abs(a.start - b.start) < 0.006 and abs(a.end - b.end) < 0.006, (a, b)
        assert a.text == b.text
    app = load_song(zp).lyrics                                   # o OpenJam lê igual
    assert abs(app[1].end - esperado[1].end) < 0.006
    assert app[1].progress(esperado[1].end - 0.1) < 1.0          # ainda "pintando" perto do fim


def test_letra_esticar_espalha_as_palavras():
    P = S.Projeto()
    P._set_lyrics_text("[00:10.00]<00:10.00>um <00:11.00>dois <00:12.00>tres <00:13.00>\n"
                       "[00:20.00]outra linha\n")
    P.set_line_end(0, 16.0)                                      # de 3 s para 6 s
    w = [x.start for x in P.lyric_lines()[0].words]
    assert np.allclose(w, [10, 12, 14])
    from openjam.lyrics import parse_lrc
    lidas, _ = parse_lrc(P._baked_lyrics())
    assert np.allclose([x.start for x in lidas[0].words], [10, 12, 14])
    assert abs(lidas[0].end - 16) < 1e-6 and lidas[1].text == "outra linha"


def test_janela_arrastar_borda_da_linha():
    import sincronizar as T
    song, zp, lrc = _pacote()
    tool = T.Tool([zp, lrc], headless=True, audio=False)
    tool.wait()
    ln = tool.P.lyric_lines()[0]
    tool.view_t0 = ln.start - 1
    L = tool.lanes()
    tool.set_mode("trechos")
    x, y = float(tool.x_of(ln.end)), L["Letra"].centery
    tool.mouse_down((x, y), 1)
    tool.mouse_move((x + 0.8 * tool.pps, y))
    tool.mouse_up((x + 0.8 * tool.pps, y))
    novo = tool.P.lyric_lines()[0]
    assert abs(novo.end - (ln.end + 0.8)) < 0.02 and novo.start == ln.start
    assert "dura" in tool.msg
    tool.draw()


def test_um_arquivo_so_para_mandar_aos_alunos():
    """Depois de gravar, só o zip basta: copiado sozinho para outra pasta, abre com
    partitura sincronizada, correções, letra e cantores."""
    import shutil
    song, zp, lrc = _pacote()
    # alguém já tinha posto uma letra ao lado do zip pelo menu (Ctrl+L): ela sai do caminho
    with open(os.path.splitext(zp)[0] + ".lrc", "w") as f:
        f.write("[00:01.00]letra velha\n")
    P = S.Projeto()
    P.add(zp)
    P.add(GP)
    P.add(lrc)
    P.sync_score()
    P.sync_lyrics()
    msg = P.save()
    assert "tudo no zip" in msg[0], msg
    outra = tempfile.mkdtemp()
    so_zip = shutil.copy(zp, outra)
    assert os.listdir(outra) == [os.path.basename(zp)]
    s = load_song(so_zip)
    assert [v.name for v in s.voices] == ["Guitarra base", "Baixo"]
    assert abs(s.voices[0].notes[0].start - tempo_real(song.voices[0].notes[0].start)) < 0.01
    assert [ln.text for ln in s.lyrics][0] == "vou tocar junto com a banda"
    assert abs(s.lyrics[0].start - linhas_esperadas()) < 0.06


def test_corrigir_notas_da_partitura():
    song, zp, lrc = _pacote()
    P = S.Projeto()
    P.add(zp)
    P.add(GP)
    P.sync_score()
    tm = P.timemap
    g = P.score.voices[0].notes
    apagar, mover, esticar = g[3], g[10], g[20]
    alvo = (apagar.start, apagar.midi)
    P.edit_note(apagar, delete=True)
    n = next(x for x in P.score.voices[0].notes if x._orig == mover._orig)
    P.edit_note(n, start=n.start + 0.05)
    n = next(x for x in P.score.voices[0].notes if x._orig == esticar._orig)
    fim = n.end + 0.3
    P.edit_note(n, end=fim)
    assert len(P.score.voices[0].notes) == len(g) - 1
    P.undo()                                                     # desfaz a última
    assert len(P.note_edits) == 2
    n = next(x for x in P.score.voices[0].notes if x._orig == esticar._orig)
    P.edit_note(n, end=fim)
    P.save()
    s = load_song(zp)                                            # como o OpenJam abre
    notas = s.voices[0].notes
    assert len(notas) == len(g) - 1
    assert not any(abs(x.start - tm(alvo[0])) < 1e-3 and x.midi == alvo[1] for x in notas)
    assert any(abs(x.start - tm(mover.start + 0.05)) < 0.002 for x in notas)
    assert any(abs(x.end - tm(fim)) < 0.002 for x in notas)
    assert len(load_song(GP).voices[0].notes) == len(g)           # o .gp5 não mudou
    P2 = S.Projeto()                                             # reabrir: as correções voltam
    P2.add(zp)
    assert len(P2.note_edits) == 3 and len(P2.score.voices[0].notes) == len(g) - 1


def test_editar_notas_no_editor_e_voltar(monkeypatch):
    """O botão grava, abre a mesma música no editor e, na volta, relê só a partitura."""
    import sincronizar as T
    from openjam import partitura as Pt, ui
    song, zp, lrc = _pacote()
    tool = T.Tool([zp, GP], headless=True, audio=False, size=(1280, 720), embedded=True)
    tool.wait()
    tool.pick_voice(1)
    tool.engine.seek(12.0)
    tool.draw()
    assert tool.P.dirty and any(w == "editar_notas" for _r, w in tool.hits.items)
    antes = [float(tool.P.timemap(n.start)) for n in tool.P.score.voices[1].notes]
    audio, links = tool.P.audio, dict(tool.P.links)
    seen = {}

    def usar(screen, ed, fps=30):
        ed.wait()
        seen.update(cur=ed.cur, at=ed.score.seconds(ed.cursor))
        Pt.retune(ed.track, Pt.BASS5_STD)
        ed.remember()
        ed.save()
        ed.wait()
        ed.close()
        return "voltar"
    monkeypatch.setattr(ui, "run_screen", usar)
    tool.press("editar_notas")
    tool.wait()
    assert tool._edit and not tool.P.dirty                       # gravou antes de abrir
    tool._open_editor()
    tool.wait()
    P = tool.P
    assert seen["cur"] == 1 and 0 < float(P.timemap(seen["at"])) <= 12.0
    assert tool.running and tool.voice == 1 and abs(tool.engine.now() - 12.0) < 0.01
    assert P.score.voices[1].tuning == Pt.BASS5_STD and P.audio is audio and P.links == links and not P.dirty
    assert np.allclose([float(P.timemap(n.start)) for n in P.score.voices[1].notes], antes, atol=2e-3)
    P.join([0, 1], None)                                         # e continua dando para mexer e gravar
    tool.save()
    tool.wait()
    P2 = S.Projeto()
    P2.add(zp)
    assert P2.score.voices[1].tuning == Pt.BASS5_STD and P2.merges and P2.links == links

    monkeypatch.setattr(ui, "run_screen", lambda s, ed, fps=30: (ed.wait(), "quit")[1])
    tool._open_editor()
    assert tool.closed and not tool.running
