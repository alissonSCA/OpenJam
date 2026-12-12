"""Testes da biblioteca de músicas e do menu inicial (sem janela)."""
import os
import shutil
import sys
import tempfile
import zipfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy"); os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame

from openjam.library import fold, scan, search, sort_entries

EX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exemplos")

USTAR = """#TITLE:{t}
#ARTIST:{a}
#BPM:120
#GAP:0
: 0 4 0 la
E
"""


def _biblioteca():
    d = tempfile.mkdtemp()
    # pasta UltraStar típica: .txt + .mp3 (o mp3 é acompanhamento, não aparece sozinho)
    os.makedirs(os.path.join(d, "Cartola - As Rosas Não Falam"))
    open(os.path.join(d, "Cartola - As Rosas Não Falam", "rosas.txt"), "w").write(
        USTAR.format(t="As Rosas Não Falam", a="Cartola"))
    shutil.copy(os.path.join(EX, "ode_faixas", "piano.ogg"),
                os.path.join(d, "Cartola - As Rosas Não Falam", "rosas.ogg"))
    open(os.path.join(d, "Asa Branca.txt"), "w").write(USTAR.format(t="Asa Branca", a="Luiz Gonzaga"))
    open(os.path.join(d, "leia-me.txt"), "w").write("não é música")
    shutil.copy(os.path.join(EX, "coral_teste.musicxml"), d)
    shutil.copy(os.path.join(EX, "ode_alegria.mid"), os.path.join(d, "Beethoven - Ode.mid"))
    # faixas separadas: pasta com manifesto, e um zip
    shutil.copytree(os.path.join(EX, "ode_faixas"), os.path.join(d, "multitrack", "ode_faixas"))
    with zipfile.ZipFile(os.path.join(d, "multitrack", "Queen - Teste.zip"), "w") as z:
        z.write(os.path.join(EX, "ode_faixas", "melodia.ogg"), "vocals.ogg")
    return d


def test_biblioteca_varre_e_le_metadados():
    d = _biblioteca()
    cache = os.path.join(d, "cache.json")
    es = scan([d], cache_file=cache)
    got = {(e.title, e.artist, e.kind) for e in es}
    assert ("As Rosas Não Falam", "Cartola", "ultrastar") in got, got
    assert ("Asa Branca", "Luiz Gonzaga", "ultrastar") in got
    assert ("Coral teste", "", "musicxml") in got
    assert ("Ode", "Beethoven", "midi") in got                  # "Artista - Título" no nome
    assert ("Ode à Alegria (faixas)", "L. v. Beethoven", "faixas") in got   # openjam.toml
    assert ("Teste", "Queen", "faixas") in got                  # zip
    assert any(e.kind == "demo" for e in es)
    assert not any(e.path and e.path.endswith(("rosas.ogg", "leia-me.txt")) for e in es)
    assert not any(e.path and "ode_faixas" in e.path and e.kind != "faixas" for e in es)
    assert len(es) == 11, [(e.title, e.path) for e in es]  # 6 músicas + 5 demos (voz, guitarra, baixo, teclado, bateria)
    # segunda varredura vem do cache e dá o mesmo resultado
    assert os.path.exists(cache)
    assert [(e.title, e.artist) for e in scan([d], cache_file=cache)] == \
           [(e.title, e.artist) for e in es]


def test_busca_por_titulo_e_artista():
    es = scan([_biblioteca()], cache_file=os.path.join(tempfile.mkdtemp(), "c.json"))
    titles = lambda q: sorted(e.title for e in search(es, q))
    assert titles("cartola") == ["As Rosas Não Falam"]          # artista
    assert titles("ROSAS nao") == ["As Rosas Não Falam"]        # sem acento, várias palavras
    assert titles("gonzaga asa") == ["Asa Branca"]              # título + artista juntos
    assert titles("beethoven") == ["Ode", "Ode à Alegria (demo)", "Ode à Alegria (faixas)"]
    assert titles("xyz") == []
    assert fold("Canção") == "cancao"
    por_artista = [e.artist for e in sort_entries(es, "artista")]
    assert por_artista[:2] == ["Beethoven", "Cartola"] and por_artista[-1] == ""


def test_menu_teclado_e_render():
    from openjam.menu import Menu
    # preferências limpas (outro teste pode ter deixado a guitarra escolhida)
    os.environ["OPENJAM_CONFIG"] = os.path.join(tempfile.mkdtemp(), "config.json")
    d = _biblioteca()
    es = scan([d], cache_file=os.path.join(d, "c.json"))
    pygame.init()
    screen = pygame.Surface((1280, 720))
    m = Menu(es, [d]); m.init_fonts()
    assert len(m.items) == 7 and m.items[0].title == "As Rosas Não Falam"
    for ch in "luiz":
        m.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    assert [e.title for e in m.items] == ["Asa Branca"]
    assert m.handle_key(pygame.K_RETURN) == "play" and m.selected.title == "Asa Branca"
    m.handle_key(pygame.K_BACKSPACE, pygame.KMOD_CTRL)          # apaga a palavra
    assert m.query == "" and len(m.items) == 7
    assert m.selected.title == "Asa Branca"                      # mantém a seleção
    m.handle_key(pygame.K_DOWN)
    assert m.selected.title != "Asa Branca"
    # guitarra: as mesmas músicas (melodia), com a demo da guitarra no lugar da de canto
    m.handle_key(pygame.K_RIGHT)
    assert m.instrument_id == "guitarra" and len(m.items) == 7
    assert "Primeiros passos na guitarra (demo)" in [e.title for e in m.items]
    assert "Ode à Alegria (demo)" not in [e.title for e in m.items]
    assert m.handle_key(pygame.K_F2) == "afinador"
    assert m.handle_key(pygame.K_F3) == "calibrar"
    from openjam import settings
    lvl0 = m.level
    m.handle_key(pygame.K_F4)
    assert m.level != lvl0 and settings.get("nivel") == m.level      # fica salvo
    for _ in range(2):
        m.handle_key(pygame.K_F4)
    assert m.level == lvl0
    m.draw(screen)
    # baixo: as mesmas melodias (descem de oitava ao abrir) e a demo do baixo; tem afinador
    m.handle_key(pygame.K_RIGHT)
    assert m.instrument_id == "baixo" and len(m.items) == 7
    assert "Primeiros passos no baixo (demo)" in [e.title for e in m.items]
    assert m.handle_key(pygame.K_F2) == "afinador"
    m.draw(screen)
    # teclado: as mesmas melodias + a demo do teclado; sem afinador, sem calibrar (MIDI)
    m.handle_key(pygame.K_RIGHT)
    assert m.instrument_id == "teclado" and len(m.items) == 7
    assert "Primeiros passos no teclado (demo)" in [e.title for e in m.items]
    assert m.handle_key(pygame.K_F2) is None and m.handle_key(pygame.K_F3) is None
    m.draw(screen)
    # bateria: só o que tem bateria (aqui, só a demo)
    m.handle_key(pygame.K_RIGHT)
    assert m.instrument_id == "bateria"
    assert [e.title for e in m.items] == ["Primeiros passos na bateria (demo)"]
    assert m.handle_key(pygame.K_RETURN) == "play"
    m.draw(screen)
    for _ in range(4):
        m.handle_key(pygame.K_LEFT)
    assert m.instrument_id == "voz" and len(m.items) == 7
    for ch in "zzz":
        m.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    m.draw(screen)                                               # "nada encontrado"
    assert m.handle_key(pygame.K_ESCAPE) is None and m.query == ""   # ESC limpa a busca
    assert m.handle_key(pygame.K_ESCAPE) == "quit"                   # ESC de novo sai
    m.draw(screen)
    out = os.environ.get("OPENJAM_MENU_PNG")
    if out:
        pygame.image.save(screen, out)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
