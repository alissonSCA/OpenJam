"""Nomes do Moises e gerenciamento da letra sincronizada (adicionar, trocar, remover,
deslocar) — inclusive pelo painel do menu, sem janela."""
import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["OPENJAM_CACHE"] = tempfile.mkdtemp()
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from openjam.importers import load_song
from openjam.importers.stems import _guess_title, parse_moises
from openjam.library import scan
from openjam.lyrics import (convert_to_lrc, lyric_candidates, lyric_status, parse_lrc,
                            remove_song_lrc, set_song_lrc, set_song_offset, song_lrc_path,
                            write_offset)

EX = os.path.join(ROOT, "exemplos", "ode_faixas")

LRC = """[ti:Ode à Alegria]
[ar:L. v. Beethoven]
[00:01.00]Alegria, bela centelha
[00:03.00]
[00:04.00]<00:04.00>filha <00:04.50>do <00:04.80>Elísio
"""

LRC_ZIP = "[00:02.00]letra que veio no zip\n"

YAML = """version: '1.0'
metadata:
  title: Ode
  artist: Beethoven
lines:
- text: Alegria bela
  start_ms: 1000
  end_ms: 2000
  words:
  - text: 'Alegria '
    start_ms: 1000
  - text: bela
    start_ms: 1500
- text: centelha
  start_ms: 5000
  end_ms: 6000
  words:
  - text: centelha
    start_ms: 5000
plain: |-
  Alegria bela
"""


# ------------------------------------------------------------- nomes do Moises
def test_nomes_do_moises():
    casos = {
        "Bon Jovi - Its My Life _Lyrics_-C minor-120bpm-440hz":
            (("Its My Life", "Bon Jovi"), ("C minor", 120.0, 440.0)),
        "Billie Eilish_ Khalid - lovely-E minor-115bpm-440hz":
            (("lovely", "Billie Eilish, Khalid"), ("E minor", 115.0, 440.0)),
        "Heart - Alone _Official Music Video_-Db major-87bpm-440hz(1)":
            (("Alone", "Heart"), ("Db major", 87.0, 440.0)),
        # aqui o vídeo era "Título - Artista": só a letra ([ti:]/[ar:]) resolve
        "Another Brick in the Wall _Part 2_ - Pink Floyd-A major-104bpm-427hz":
            (("Pink Floyd", "Another Brick in the Wall (Part 2)"), ("A major", 104.0, 427.0)),
    }
    for nome, (ta, (key, bpm, hz)) in casos.items():
        assert _guess_title(nome) == ta, (nome, _guess_title(nome))
        info = parse_moises(nome)[1]
        assert (info["key"], info["bpm"], info["hz"]) == (key, bpm, hz), info
    assert parse_moises("Queen - Teste") == ("Queen - Teste", {})
    assert _guess_title("Beethoven - Ode") == ("Ode", "Beethoven")
    assert _guess_title("Artista - Musica (Official Video)") == ("Musica", "Artista")


def _zip_moises(d, base="Bon Jovi - Its My Life _Lyrics_", sufixo="-C minor-120bpm-427hz",
                lrc=None):
    z = os.path.join(d, base + sufixo + ".zip")
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(os.path.join(EX, "melodia.ogg"), f"{base}-Lead Vocals{sufixo}.ogg")
        zf.write(os.path.join(EX, "piano.ogg"), f"{base}-Other{sufixo}.ogg")
        if lrc:
            zf.writestr("letra.lrc", lrc)
    return z


def test_zip_do_moises_carrega_titulo_tom_e_bpm():
    d = tempfile.mkdtemp()
    z = _zip_moises(d)
    song = load_song(z)
    assert (song.title, song.artist) == ("Its My Life", "Bon Jovi")
    assert (song.key, song.bpm, song.a4_hz) == ("C minor", 120.0, 427.0)
    assert "Lá = 427 Hz" in song.summary()
    assert [st.name for st in song.stems] == ["Voz principal", "Outros"]
    e = [x for x in scan([d], cache_file=os.path.join(d, "c.json"), with_demo=False)][0]
    assert (e.title, e.artist, e.key, e.bpm, e.a4_hz) == ("Its My Life", "Bon Jovi",
                                                          "C minor", 120.0, 427.0)
    assert e.extra == "C minor · 120 bpm · Lá = 427 Hz"


# ------------------------------------------------------------- letra da música
def _arquivo(d, nome, texto):
    p = os.path.join(d, nome)
    open(p, "w", encoding="utf-8").write(texto)
    return p


def test_adicionar_trocar_deslocar_e_remover():
    d = tempfile.mkdtemp()
    z = _zip_moises(d)
    assert lyric_status(z).path is None
    assert load_song(z).lyrics == []

    st = set_song_lrc(z, _arquivo(d, "baixada.lrc", LRC))
    assert st.path == song_lrc_path(z) == z[:-4] + ".lrc" and st.lines == 2 and st.words
    song = load_song(z)
    assert [ln.text for ln in song.lyrics] == ["Alegria, bela centelha", "filha do Elísio"]
    # a letra traz título/artista confiáveis: vencem o nome adivinhado do arquivo
    assert (song.title, song.artist) == ("Ode à Alegria", "L. v. Beethoven")
    e = scan([d], cache_file=os.path.join(d, "c.json"), with_demo=False)[0]
    assert (e.title, e.artist) == ("Ode à Alegria", "L. v. Beethoven")

    # deslocamento: positivo = letra mais cedo (como o [offset:] do LRC)
    st = set_song_offset(z, 250)
    assert st.offset_ms == 250
    assert abs(load_song(z).lyrics[0].start - 0.75) < 1e-6
    assert set_song_offset(z, 0).offset_ms == 0
    assert "[offset" not in open(song_lrc_path(z), encoding="utf-8").read()

    # trocar: o .lrc anterior vai para o cache (não é apagado)
    st = set_song_lrc(z, _arquivo(d, "outra.lrc", "[00:10.00]outra letra\n"))
    assert st.lines == 1 and not st.words
    removidas = os.path.join(os.environ["OPENJAM_CACHE"], "letras_removidas")
    assert any(f.endswith(".lrc") for f in os.listdir(removidas))

    st = remove_song_lrc(z)
    assert st.path is None and not st.disabled and not os.path.exists(song_lrc_path(z))
    assert load_song(z).lyrics == []


def test_letra_que_vem_no_zip():
    d = tempfile.mkdtemp()
    z = _zip_moises(d, lrc=LRC_ZIP)
    st = lyric_status(z)
    assert st.source.startswith("dentro do zip") and st.lines == 1
    assert [ln.text for ln in load_song(z).lyrics] == ["letra que veio no zip"]
    # deslocar copia a letra do zip para o lado da música
    set_song_offset(z, -500)
    assert os.path.exists(song_lrc_path(z))
    assert abs(load_song(z).lyrics[0].start - 2.5) < 1e-6
    # a letra escolhida tem prioridade sobre a do zip
    set_song_lrc(z, _arquivo(d, "minha.lrc", LRC))
    assert load_song(z).lyrics[0].text == "Alegria, bela centelha"
    # remover desativa a do zip (não dá para mexer no zip)
    st = remove_song_lrc(z)
    assert st.path is None and st.disabled
    assert load_song(z).lyrics == []
    # ... e adicionar de novo volta a funcionar
    set_song_lrc(z, _arquivo(d, "minha.lrc", LRC))
    assert len(load_song(z).lyrics) == 2


def test_formatos_do_lrclib():
    d = tempfile.mkdtemp()
    lrc = convert_to_lrc(_arquivo(d, "lyricsfile.yaml", YAML))
    lines, meta = parse_lrc(lrc)
    assert meta["ti"] == "Ode" and meta["ar"] == "Beethoven"
    assert [ln.text for ln in lines] == ["Alegria bela", "centelha"]
    assert [w.start for w in lines[0].words] == [1.0, 1.5]
    assert "[00:02.00]" in lrc            # pausa longa depois da 1ª linha: limpa a tela
    js = ('{"trackName": "Ode", "artistName": "Beethoven", '
          '"syncedLyrics": "[00:01.00]linha um\\n[00:02.00]linha dois"}')
    lines, meta = parse_lrc(convert_to_lrc(_arquivo(d, "api.json", js)))
    assert len(lines) == 2 and meta["ar"] == "Beethoven"
    try:
        convert_to_lrc(_arquivo(d, "texto.lrc", "só texto, sem tempo"))
        raise AssertionError("deveria recusar")
    except ValueError:
        pass


def test_pasta_de_faixas_e_offset_no_jogo():
    d = tempfile.mkdtemp()
    pasta = os.path.join(d, "ode")
    shutil.copytree(EX, pasta)
    st = set_song_lrc(pasta, _arquivo(d, "ode.lrc", LRC))
    assert st.path == os.path.join(pasta, "letra.lrc")
    song = load_song(pasta)
    assert len(song.lyrics) == 2
    assert write_offset(song, 50) == 50 and write_offset(song, 50) == 100
    assert lyric_status(pasta).offset_ms == 100
    # letra passada com --letra: o deslocamento vai para esse arquivo
    cli = _arquivo(d, "cli.lrc", LRC)
    song = load_song(pasta, lyrics=cli)
    assert write_offset(song, -200) == -200
    assert "[offset:-200]" in open(cli, encoding="utf-8").read()


def test_teclas_virgula_e_ponto_durante_a_musica():
    import numpy as np
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    d = tempfile.mkdtemp()
    z = _zip_moises(d)
    set_song_lrc(z, _arquivo(d, "l.lrc", LRC))
    song = load_song(z)
    app = App(song, FileInput(np.zeros(44100, np.float32), 44100), engine=AudioEngine(44100, "null"))
    app.init_display(headless=True)
    t0 = song.lyrics[0].start
    app.handle_key(pygame.K_COMMA); app.handle_key(pygame.K_COMMA)   # 100 ms mais cedo
    app.handle_key(pygame.K_PERIOD)                                  # 50 ms mais tarde
    assert abs(song.lyrics[0].start - (t0 - 0.05)) < 1e-6
    assert lyric_status(z).offset_ms == 50
    assert abs(load_song(z).lyrics[0].start - (t0 - 0.05)) < 1e-6   # gravado
    app.draw(1.5)


# ------------------------------------------------------------- ajuste automático
def _musica_e_letra(atraso=0.8, n_linhas=24, seed=1):
    """UltraStar com frases irregulares + um .lrc (por palavra) com as mesmas frases
    `atraso` segundos depois. BPM 150 → 1 batida UltraStar = 0,1 s."""
    import random
    rnd = random.Random(seed)
    us = ["#TITLE:Teste", "#ARTIST:Alguém", "#BPM:150", "#GAP:0"]
    lrc = []
    beat = 20
    for _ in range(n_linhas):
        ws = []
        for _w in range(rnd.randint(3, 7)):
            ln = rnd.choice([2, 3, 4, 6])
            us.append(f": {beat} {ln} {rnd.randint(0, 7)} la ")
            ws.append(beat * 0.1)
            beat += ln + rnd.choice([0, 0, 1])
        us.append(f"- {beat + 2}")
        t0 = ws[0] + atraso
        lrc.append(f"[{_mmss(t0)}]" + "".join(f"<{_mmss(w + atraso)}>la " for w in ws))
        beat += rnd.choice([8, 12, 16, 20, 30])          # silêncio entre frases
    us.append("E")
    return "\n".join(us) + "\n", "\n".join(lrc) + "\n"


def _mmss(t):
    m, s = divmod(t, 60)
    return f"{int(m):02d}:{s:05.2f}"


def test_ajuste_automatico_acha_o_deslocamento():
    from openjam.lyrics_align import estimate
    d = tempfile.mkdtemp()
    for atraso in (0.8, -1.5, 3.2, 0.0):
        us, lrc = _musica_e_letra(atraso)
        txt = _arquivo(d, "m.txt", us)
        song = load_song(txt, lyrics=_arquivo(d, "m.lrc", lrc))
        a = estimate(song.lyrics, song)
        assert a is not None and a.confidence == "alta", (atraso, a)
        assert abs(a.shift + atraso) < 0.03, (atraso, a)
        if atraso:
            assert a.match > a.match_before
    # letra curta demais / música sem notas: não estima
    song = load_song(txt, lyrics=_arquivo(d, "curta.lrc", "[00:01.00]só uma linha\n"))
    assert estimate(song.lyrics, song) is None


def test_ajuste_automatico_no_painel():
    from openjam.lyrics_panel import LyricsPanel
    from openjam.library import describe
    d = tempfile.mkdtemp()
    us, lrc = _musica_e_letra(0.8)
    txt = _arquivo(d, "musica.txt", us)
    baixada = _arquivo(d, "musica baixada.lrc", lrc)
    pygame.init()
    screen = pygame.Surface((1280, 720))
    p = LyricsPanel(describe(txt, "ultrastar"))
    assert p.files[0] == baixada
    p.handle_key(pygame.K_RETURN)                 # adiciona → calcula e só SUGERE
    p.wait_align()
    a, alvo = p.suggestion
    assert a.confidence == "alta" and abs(alvo - 800) <= 30
    assert lyric_status(txt).offset_ms == 0       # ainda não aplicou
    p.draw(screen, (pygame.font.Font(None, 16),) * 4)
    p.handle_key(pygame.K_a)                      # A aplica a sugestão
    assert abs(lyric_status(txt).offset_ms - 800) <= 30 and p.suggestion is None
    assert abs(load_song(txt).lyrics[0].start - 2.0) < 0.05   # 1ª nota em 2,0 s
    # mexer à mão e pedir de novo: A calcula e aplica direto
    p.handle_key(pygame.K_RIGHT, pygame.KMOD_SHIFT)
    p.handle_key(pygame.K_a); p.wait_align()
    assert abs(lyric_status(txt).offset_ms - 800) <= 30


def test_candidatos_vem_primeiro_o_que_lembra_a_musica():
    d = tempfile.mkdtemp()
    z = _zip_moises(d)
    _arquivo(d, "qualquer.lrc", LRC)
    _arquivo(d, "bon-jovi-its-my-life.yaml", YAML)
    c = lyric_candidates(z)
    assert os.path.basename(c[0]) == "bon-jovi-its-my-life.yaml"
    assert any(p.endswith("qualquer.lrc") for p in c)


def test_painel_no_menu():
    from openjam.menu import Menu
    d = tempfile.mkdtemp()
    z = _zip_moises(d)
    lrc_baixado = _arquivo(d, "its my life.lrc", LRC)
    cache = os.path.join(d, "c.json")
    es = scan([d], cache_file=cache)
    pygame.init()
    screen = pygame.Surface((1280, 720))
    m = Menu(es, [d], rescan=lambda: scan([d], cache_file=cache)); m.init_fonts()
    m.sel = [e.path for e in m.items].index(z)
    m.draw(screen)
    key = lambda k, mod=0: m.handle_event(pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod))
    key(pygame.K_l, pygame.KMOD_CTRL)
    assert m.panel is not None and m.panel.files[0] == lrc_baixado
    m.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="x"))   # não vai para a busca
    assert m.query == ""
    m.draw(screen)
    key(pygame.K_RETURN)                                   # usa o arquivo escolhido
    assert lyric_status(z).lines == 2
    key(pygame.K_LEFT); key(pygame.K_LEFT)                 # 2 × 50 ms mais cedo
    key(pygame.K_RIGHT, pygame.KMOD_SHIFT)                 # 500 ms mais tarde
    assert lyric_status(z).offset_ms == -400
    m.draw(screen)
    key(pygame.K_0)
    assert lyric_status(z).offset_ms == 0
    key(pygame.K_DELETE)                                   # pede confirmação
    assert lyric_status(z).path is not None
    key(pygame.K_DELETE)
    assert lyric_status(z).path is None
    key(pygame.K_RETURN)                                   # adiciona de novo
    key(pygame.K_ESCAPE)                                   # fecha e atualiza a lista
    assert m.panel is None
    assert m.selected.path == z and m.selected.title == "Ode à Alegria"
    m.draw(screen)
    out = os.environ.get("OPENJAM_LETRA_PNG")
    if out:
        key(pygame.K_l, pygame.KMOD_CTRL); m.draw(screen)
        pygame.image.save(screen, out)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
