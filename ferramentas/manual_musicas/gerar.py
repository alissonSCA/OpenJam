"""Gera o manual "Preparar músicas" em PDF, nos três idiomas, com as telas do próprio programa.

    python ferramentas/manual_musicas/gerar.py            # precisa do Google Chrome ou do Chromium

O texto está em pt.html, en.html e es.html. Nele, [[Começa aqui]] vira o nome do botão no idioma do
manual (tirado das traduções do programa) e {{img:nome|legenda}} vira a tela. Mudou a tela? Rode de novo.
A música das imagens é inventada: nada aqui tem direitos de terceiros.
"""
import base64
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "docs", "preparar-musicas")
TMP = tempfile.mkdtemp(prefix="manual_openjam_")
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", OPENJAM_CONFIG=os.path.join(TMP, "config.json"),
                  OPENJAM_DATA=os.path.join(TMP, "dados"), OPENJAM_CACHE=os.path.join(TMP, "cache"))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

import numpy as np  # noqa: E402
import pygame  # noqa: E402
import soundfile as sf  # noqa: E402

from openjam import i18n, ui  # noqa: E402

FILES = {"pt": "OpenJam - Preparar musicas (pt).pdf", "en": "OpenJam - Preparing songs (en).pdf",
         "es": "OpenJam - Preparar canciones (es).pdf"}
FILES = {k: v.replace(" ", "-").replace("(", "").replace(")", "").replace("---", "-") for k, v in FILES.items()}
SONG = {"pt": "Música de exemplo", "en": "Example song", "es": "Canción de ejemplo"}
LYRICS = {"pt": ["O sol abriu na janela", "e eu peguei o violão", "toquei bem devagar", "pra não errar a canção",
                 "agora entra a banda", "o som ficou maior", "a gente toca junto", "e soa bem melhor"],
          "en": ["Morning came through the window", "I picked up my guitar", "I played it nice and slowly",
                 "to get the song this far", "and now the band is coming", "the sound is getting wide",
                 "we play it all together", "with everyone in time"],
          "es": ["El sol entró en la ventana", "y tomé la guitarra", "toqué muy despacito", "para no equivocarme",
                 "ahora entra la banda", "el ruido se hizo grande", "tocamos todos juntos", "y suena más brillante"]}
W, H = 1280, 720
BPM, BAR, NB, CUT, INTRO = 100, 2.4, 40, (24, 30), 2.4
STEP = [("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0), ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0)]
GTR, BASS = [64, 59, 55, 50, 45, 40], [43, 38, 33, 28]
JAM, INK = (250, 196, 40), (17, 20, 28)


# ------------------------------------------------------------ música de exemplo
def song_parts():
    """{trilha: {compasso: [(altura, corda, casa)]}} em semínimas; a voz sem corda."""
    chords = [[(5, 3), (4, 2), (2, 1), (1, 0)], [(6, 3), (4, 0), (3, 0), (1, 3)], [(5, 0), (4, 2), (2, 1), (1, 0)],
              [(4, 3), (3, 2), (2, 1), (1, 1)]]                                 # C G Am F, dedilhados
    roots = [(3, 3), (4, 3), (4, 5), (4, 1)]
    mel = [[64, 67, 69, 67], [62, 67, 71, 67], [64, 69, 72, 69], [65, 69, 67, 65]]
    rng = np.random.default_rng(4)
    clean = {b: [(GTR[s - 1] + f, s, f) for s, f in rng.permutation(chords[b % 4]).tolist()] for b in range(16)}
    lead = {b: [(GTR[s - 1] + f, s, f) for s, f in ((int(rng.integers(1, 4)), int(rng.choice([5, 7, 8]))) for _ in range(4))]
            for b in range(16, NB)}
    bass = {b: [(BASS[s - 1] + f, s, f)] * 4 for b in range(NB) for s, f in [roots[b % 4]]}
    voz = {b: [(m, None, None) for m in mel[b // 2 % 4]] for b in range(4, NB, 2)}
    return {"Vocals": voz, "Clean Guitar": clean, "Lead Guitar": lead, "Bass": bass, "Drums": None}


def write_xml(path, parts):
    prog = {"Vocals": 54, "Clean Guitar": 28, "Lead Guitar": 31, "Bass": 35}
    head = body = ""
    for i, (name, bars) in enumerate(parts.items()):
        drums = bars is None
        ids = (36, 38) if drums else (0,)
        head += (f'<score-part id="P{i}"><part-name>{name}</part-name>' +
                 "".join(f'<score-instrument id="P{i}I{k}"><instrument-name>x{k}</instrument-name></score-instrument>' for k in ids) +
                 "".join(f'<midi-instrument id="P{i}I{k}"><midi-channel>{10 if drums else i + 1}</midi-channel>' +
                         (f'<midi-unpitched>{k + 1}</midi-unpitched>' if drums else f'<midi-program>{prog[name]}</midi-program>') +
                         '</midi-instrument>' for k in ids) + '</score-part>')
        clef = ("<sign>percussion</sign>" if drums else "<sign>G</sign><line>2</line>" if name == "Vocals"
                else "<sign>TAB</sign><line>5</line>")
        body += f'<part id="P{i}">'
        for b in range(NB):
            body += f'<measure number="{b + 1}">'
            if b == 0:
                body += (f'<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef>{clef}'
                         f'</clef></attributes><direction><sound tempo="{BPM}"/></direction>')
            mark = {0: "Intro", 4: "Verse 1", 16: "Chorus", 32: "Solo"}.get(b)
            if mark and i == 0:
                body += f'<direction><direction-type><rehearsal>{mark}</rehearsal></direction-type></direction>'
            if drums:
                for k in range(4):
                    st, o, n = ("F", 4, 36) if k % 2 == 0 else ("C", 5, 38)
                    body += (f'<note><unpitched><display-step>{st}</display-step><display-octave>{o}</display-octave></unpitched>'
                             f'<duration>1</duration><instrument id="P{i}I{n}"/><type>quarter</type></note>')
            elif b in bars:
                for m, s, f in bars[b]:
                    tab = "" if s is None else (f'<notations><technical><string>{s}</string><fret>{f}</fret></technical></notations>')
                    body += (f'<note><pitch><step>{STEP[m % 12][0]}</step><alter>{STEP[m % 12][1]}</alter><octave>{m // 12 - 1}'
                             f'</octave></pitch><duration>1</duration><type>quarter</type>{tab}</note>')
            else:
                body += '<note><rest/><duration>4</duration></note>'
            body += '</measure>'
        body += '</part>'
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0"?><score-partwise version="3.1"><part-list>' + head + '</part-list>' + body +
                '</score-partwise>')


def demo(lang):
    """Faixas (com um trecho a menos que a partitura), partitura e letra."""
    import test_sincronia as TS
    parts, folder = song_parts(), os.path.join(TMP, lang)
    tracks = os.path.join(folder, SONG[lang])
    os.makedirs(tracks)
    xml, lrc = os.path.join(folder, SONG[lang] + ".musicxml"), os.path.join(folder, SONG[lang] + ".lrc")
    write_xml(xml, parts)

    def at(bar):                                                    # compasso → segundo na gravação
        return None if CUT[0] <= bar < CUT[1] else INTRO + BAR * (bar - (CUT[1] - CUT[0] if bar >= CUT[1] else 0))
    n = int((INTRO + BAR * (NB - CUT[1] + CUT[0]) + 2) * TS.SR)
    q = BAR / 4
    names = {"Vocals": "Vocals", "Clean Guitar": "Guitar 1", "Lead Guitar": "Guitar 2", "Bass": "Bass", "Drums": "Drums"}
    rng = np.random.default_rng(0)
    for part, bars in parts.items():
        buf = np.zeros(n, np.float32)
        for b in range(NB):
            t = at(b)
            if t is None:
                continue
            for k in range(4):
                if bars is None:
                    m = int(.12 * TS.SR)
                    TS._put(buf, (rng.normal(0, .25, m) * np.exp(-np.arange(m) / (.02 * TS.SR))).astype(np.float32), t + k * q)
                elif b in bars:
                    TS._put(buf, TS.synth_pluck(bars[b][k][0], q, TS.SR, amp=.3), t + k * q)
        sf.write(os.path.join(tracks, f"{SONG[lang]}-{names[part]}.wav"), buf, TS.SR)
    bars = [b for b in range(4, NB, 2) if at(b) is not None]
    lines = [(at(b), LYRICS[lang][i % 8]) for i, b in enumerate(bars)]
    k = next(i for i, b in enumerate(bars) if b >= CUT[1])          # três linhas do trecho que falta, amontoadas
    lines[k:k] = [(lines[k][0] - .9 + .3 * j, LYRICS[lang][(k + j) % 8]) for j in range(3)]
    with open(lrc, "w", encoding="utf-8") as f:
        f.writelines(f"[{int(t // 60):02d}:{t % 60:05.2f}]{x}\n" for t, x in lines)
    return tracks, xml, lrc


# ---------------------------------------------------------------------- telas
def badge(img, pos, n):
    f = pygame.font.SysFont("dejavusans", 17, bold=True)
    pygame.draw.circle(img, (255, 255, 255), pos, 15)
    pygame.draw.circle(img, (214, 40, 70), pos, 13)
    t = f.render(str(n), True, (255, 255, 255))
    img.blit(t, t.get_rect(center=pos))


def screens(lang):
    from openjam import teacher as T
    from openjam.app import App
    from openjam.audio_io import FileInput
    from openjam.engine import AudioEngine
    from openjam.importers import load_song
    from openjam.sync_tool import Tool
    out = {}
    pygame.display.set_mode((W, H))
    ui.reset_fonts()

    def save(name, surf, crop=None, marks=()):
        img = surf.copy()
        for n, pos in enumerate(marks, 1):
            badge(img, pos, n)
        if crop:
            img = img.subsurface(crop).copy()
        out[name] = os.path.join(TMP, f"{lang}_{name}.png")
        pygame.image.save(img, out[name])

    home = teacher_home(T)
    s = pygame.Surface((W, H))
    home.draw(s)
    save("professor", s)

    t = Tool(list(demo(lang)), headless=True, audio=False, size=(W, H), embedded=True)
    t.wait()
    P = t.P
    stem = {os.path.splitext(os.path.basename(x.path))[0].rsplit("-", 1)[1]: j for j, x in enumerate(P.stems)}
    for i, n in enumerate(("Vocals", "Guitar 1", "Guitar 2", "Bass", "Drums")):
        P.link(i, stem[n])
    assert len(P.cuts()) == 1, P.cuts()

    def pic(name, crop=None, marks=()):
        t.draw()
        t.draw()
        save(name, t.screen, crop, marks() if callable(marks) else marks)

    def hit(what):
        return next(r for r, w in reversed(t.hits.items) if w == what)
    t.pick_voice(1)
    t.engine.seek(9.0)
    t.pps, t.view_t0 = 38.0, 1.0
    pic("mapa", marks=lambda: [(t.slots["faixas"].right - 18, 70), (22, 128), (hit(("modo", "tudo")).x - 4, 136),
                               (hit("ouvir").x, 12), (t.X0 + 380, t.lanes()["Partitura"].y + 8),
                               (hit("gravar").x, 12), (hit("juntar").x + 6, hit("juntar").y)])
    t.press(("ligar", 1))
    pic("ligar", crop=(0, 118, 620, 412))
    t.menu = None
    t.press(("modo", "tudo"))
    pic("mover", crop=(t.X0 - 8, 122, W - t.X0 - 4, 320))
    t.press(("modo", "trechos"))
    a = float(P.timemap(P.cuts()[0][0]))
    t.pps, t.view_t0 = 40.0, a - 13
    t.pick_voice(2)
    t.view_t0 = a - 13
    pic("trechos", crop=(t.X0 - 8, 122, W - t.X0 - 4, 440))
    P.drop_lines(P.crushed_lines())
    t.press(("trilha", 1))
    t.press("juntar")
    t.press(("junta", 2))
    pic("juntar", crop=(W // 2 - 330, H // 2 - 190, 660, 380))
    t.press("junta_ok")
    t.pps, t.view_t0 = 38.0, INTRO + 16 * BAR - 14
    pic("juntada", crop=(0, 95, W, 400))
    t.press(("trilha", 0))
    t.press(("modo", "dividir"))
    t.press(("partes", 2))
    t.press(("revezar", "frase"))
    t.fit_all()
    pic("dividir", crop=(t.X0 - 8, 122, W - t.X0 - 4, 560))
    P.save()
    package = P.stems_path

    # a mesma música, gravada devagar (Lá = 430 Hz)
    from openjam import afinacao, separacao
    slow = os.path.join(TMP, lang, "430")
    os.makedirs(slow)
    for st in P.stems:
        x, sr = sf.read(st.path, always_2d=True, dtype="float32")
        sf.write(os.path.join(slow, os.path.basename(st.path)), afinacao.varispeed(x, 430 / 440), sr)
    separacao.model_path = lambda: None
    t = Tool([slow, os.path.join(TMP, lang, SONG[lang] + ".musicxml")], headless=True, audio=False, size=(W, H), embedded=True)
    t.wait()
    t.press("afinar")
    t.wait()
    pic("afinar", crop=(W // 2 - 346, H // 2 - 206, 692, 412))
    t.tuning = None
    t.splitting = {"path": SONG[lang] + ".mp3"}
    pic("separar", crop=(W // 2 - 346, H // 2 - 192, 692, 384))

    song = load_song(package)
    a = App(song, FileInput(np.zeros(44100, np.float32), 44100), engine=AudioEngine(44100, "null"), instrument="guitarra",
            voice=next(i for i, v in enumerate(song.voices) if v.instrument == "guitarra"))
    a.init_display(headless=True)
    a.clock.running = True
    x = INTRO + 16 * BAR - 1.6
    a.update(x)
    a.draw(x)
    save("jogo", a.screen, crop=(0, 0, a.screen.get_width(), int(a.screen.get_height() * .66)))
    return out


def teacher_home(T):
    from openjam.store import Store
    return T.TeacherHome(Store(os.path.join(TMP, "perfis")))


# ------------------------------------------------------------------------ PDF
CSS = """
@page { size: A4; margin: 17mm 17mm 18mm 17mm; }
* { box-sizing: border-box; }
body { font: 11pt/1.45 Inter, "DejaVu Sans", sans-serif; color: #1b1f2a; margin: 0; }
h1 { font-size: 29pt; line-height: 1.12; margin: 0 0 4mm; letter-spacing: -.02em; }
h2 { font-size: 17pt; line-height: 1.2; margin: 9mm 0 2.5mm; padding-top: 2.5mm; border-top: 2.5pt solid #fac428; break-after: avoid; }
h2 .n { color: #b27d00; margin-right: 2mm; }
h3 { font-size: 12.5pt; margin: 5mm 0 1mm; break-after: avoid; }
p { margin: 0 0 2.6mm; orphans: 3; widows: 3; } ul, ol { margin: 0 0 3mm; padding-left: 6mm; } li { margin-bottom: 1.3mm; }
.new { break-before: page; } h2.new { margin-top: 0; }
.cover img { width: 62mm; margin: 0 0 9mm -1mm; } .lead { font-size: 13pt; color: #444b5c; }
.steps { list-style: none; padding: 0; margin: 6mm 0; }
.steps li { position: relative; padding: 2.6mm 3mm 2.6mm 14mm; border-bottom: .6pt solid #d9dce5; margin: 0; }
.steps li::before { content: attr(data-n); position: absolute; left: 1mm; top: 2.4mm; width: 8mm; height: 8mm; border-radius: 50%;
  background: #fac428; font-weight: 700; text-align: center; line-height: 8mm; }
b.ui { background: #eceef4; border: .5pt solid #c9cddb; border-radius: 3pt; padding: 0 1.3mm; font-weight: 600; font-size: .94em; white-space: nowrap; }
code { font: .92em "DejaVu Sans Mono", monospace; background: #f3f4f8; padding: 0 1mm; border-radius: 2pt; }
figure { margin: 3.5mm 0 4mm; break-inside: avoid; } figure img { width: 100%; display: block; border-radius: 4pt; }
figure.m img { width: 62%; } figure.s img { width: 47%; } figure.l img { width: 76%; } figcaption { font-size: 9.5pt; color: #5b6275; margin-top: 1.4mm; }
table { width: 100%; border-collapse: collapse; margin: 2mm 0 4mm; font-size: 10.3pt; line-height: 1.4; }
th { text-align: left; border-bottom: 1.2pt solid #1b1f2a; padding: 1.5mm 2mm; } td { border-bottom: .5pt solid #d9dce5; padding: 1.8mm 2mm; vertical-align: top; }
tr { break-inside: avoid; } td:first-child { width: 34%; }
.tip { background: #fff7dc; border-radius: 4pt; padding: 3mm 4mm; margin: 3mm 0 4mm; break-inside: avoid; } .tip p:last-child { margin: 0; }
.map { columns: 2; column-gap: 8mm; } .map li { break-inside: avoid; }
"""


def build(lang):
    with i18n.using(lang):
        pics = screens(lang)
        with open(os.path.join(HERE, lang + ".html"), encoding="utf-8") as f:
            text = f.read()
        used = set()

        def label(m):
            s = m.group(1)
            if lang != "pt":
                with open(os.path.join(i18n.LOCALES, lang + ".json"), encoding="utf-8") as f:
                    assert f'"{s}":' in f.read(), f"{lang}: botão desconhecido: {s}"
            return f'<b class="ui">{html.escape(i18n.tt(s))}</b>'

        def picture(m):
            name, _, cap = m.group(1).partition("|")
            used.add(name)
            with open(pics[name], "rb") as f:
                data = base64.b64encode(f.read()).decode()
            alt = html.escape(re.sub(r"\[\[|\]\]", "", cap), quote=True)
            return (f'<figure class="{"s" if name == "ligar" else "m" if name in ("juntar", "professor", "afinar", "separar") else "" if name == "mapa" else "l"}"><img alt="{alt}" src="data:image/png;base64,{data}">'
                    f'<figcaption>{cap}</figcaption></figure>')
        text = re.sub(r"\{\{img:([^}]+)\}\}", picture, text)
        text = re.sub(r"\[\[([^\]]+)\]\]", label, text)
        with open(os.path.join(ROOT, "docs", "logo.png"), "rb") as f:
            text = text.replace("{{logo}}", "data:image/png;base64," + base64.b64encode(f.read()).decode())
        title = re.sub("<[^>]+>", " ", re.search(r"<h1>(.*?)</h1>", text, re.S).group(1))
    page = os.path.join(TMP, lang + ".html")
    code = {"pt": "pt-BR", "en": "en", "es": "es-419"}[lang]
    with open(page, "w", encoding="utf-8") as f:
        f.write(f'<!doctype html><html lang="{code}"><meta charset="utf-8"><title>OpenJam · {title.strip()}</title>'
                f'<style>{CSS}</style><body>{text}</body></html>')
    chrome = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "chrome"))))
    raw = os.path.join(TMP, lang + ".pdf")
    subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    "--generate-pdf-document-outline", f"--print-to-pdf={raw}", "file://" + page],
                   check=True, stderr=subprocess.DEVNULL, timeout=120)
    number(raw, os.path.join(OUT, FILES[lang]))
    print(FILES[lang], "telas sem uso:", set(pics) - used or "nenhuma")


def number(src, dst):
    """Número da página no rodapé."""
    import io

    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    w = PdfWriter(clone_from=PdfReader(src))
    for i, p in enumerate(w.pages, 1):
        if i == 1:
            continue
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(float(p.mediabox.width), float(p.mediabox.height)))
        c.setFont("Helvetica", 9)
        c.setFillGray(.42)
        c.drawCentredString(float(p.mediabox.width) / 2, 26, f"OpenJam  ·  {i}")
        c.save()
        p.merge_page(PdfReader(buf).pages[0])
    w.compress_identical_objects()
    w.write(dst)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    pygame.init()
    try:
        for lg in sys.argv[1:] or ("pt", "en", "es"):
            build(lg)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
