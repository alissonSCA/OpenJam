"""Exercícios do modo "Estudar": escalas e acordes com acompanhamento (guitarra), vocalises
(canto), cinco dedos/escalas/acordes (teclado) e grooves (bateria).

Cada exercício vira uma `Song` como qualquer música — a interface, a pontuação, o nível de
exigência e a latência funcionam do mesmo jeito. O que muda:

* as notas são geradas aqui (com corda/casa fixas na guitarra: o desenho da escala importa);
* o acompanhamento é sintetizado por `backing.render_backing` (tecla B), com contagem de
  1 compasso e faixa de metrônomo (tecla M);
* `Song.backing_fn` refaz o acompanhamento ao transpor (teclas [ ]).

Níveis dos exercícios (independentes da *exigência* da pontuação, F4 no menu):
  Iniciante      semínimas, andamento lento, uma posição/forma só
  Intermediário  colcheias, sequências (grupos de 3), escalas de 7 notas, modos
  Avançado       semicolcheias/tercinas, 3 notas por corda, arpejos que seguem os acordes

Na guitarra a tônica é nota dourada (vale o dobro e aparece destacada): o objetivo é
sempre saber onde ela está na forma.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Callable, Optional

from .model import Note, Song, Voice, regular_beats
from .pitch import NOTE_NAMES_PT
from .i18n import TDict, tt

STANDARD_TUNING = (40, 45, 50, 55, 59, 64)     # 6ª → 1ª corda (igual a guitar.py)
LEVEL_ORDER = ["iniciante", "intermediario", "avancado"]
LEVEL_NAMES = TDict({"iniciante": "Iniciante", "intermediario": "Intermediário",
                     "avancado": "Avançado"})
LEVEL_COLORS = {"iniciante": (90, 210, 120), "intermediario": (250, 200, 70),
                "avancado": (255, 105, 105)}
PRE = 0.5            # segundos de silêncio antes da contagem
TARGET_SECONDS = 90  # a escala se repete até o exercício durar ~1,5 min
# volume da guia sintetizada nos exercícios: baixo, para não encobrir o instrumento de verdade
GUIDE_GAIN = {"guitarra": 0.22, "voz": 0.45, "teclado": 0.3, "bateria": 0.45}
VOICE_NAMES = TDict({"guitarra": "Guitarra", "voz": "Voz", "teclado": "Teclado",
                     "bateria": "Bateria"})


def fret_midi(string: int, fret: int) -> int:
    """Corda 1 (Mi agudo) … 6 (Mi grave) + casa → altura MIDI."""
    return STANDARD_TUNING[6 - string] + fret


# ------------------------------------------------------------- o exercício
@dataclass
class Exercise:
    """Um item do modo Estudar. Tem a mesma "cara" de `library.SongEntry` para o menu
    (title, artist, kind, kind_label, extra, matches...) e sabe se transformar em Song."""
    id: str
    instrument: str                  # "voz" | "guitarra" | "teclado" | "bateria"
    level: str                       # iniciante | intermediario | avancado
    title: str
    subtitle: str                    # linha de baixo na lista (escala · acompanhamento)
    goal: str                        # o que se treina
    tips: list[str]
    bpm: float
    style: str                       # estilo do acompanhamento (backing.py)
    _build: Callable[[], tuple[list, list[str]]] = field(repr=False, default=None)
    shape: Optional[dict[int, list[int]]] = None   # guitarra: {corda: [casas]} p/ o desenho
    root_pc: Optional[int] = None    # classe da tônica (0 = Dó) para destacar no desenho
    pattern: str = ""                # canto: o desenho melódico em texto
    order: int = 0
    groove: str = ""                 # bateria: padrão (drums.groove_bar)
    crash_every: int = 0             # bateria: prato de ataque a cada N compassos
    fill_every: int = 0              # bateria: virada (tons e surdo) no fim de cada N compassos
    # campos que o menu espera de uma SongEntry
    path: Optional[str] = None
    kind: str = "exercicio"
    voices: int = 1
    a4_hz: float = 0.0

    @property
    def artist(self) -> str:
        return self.subtitle

    @property
    def instruments(self) -> list[str]:
        return [self.instrument]

    @property
    def key(self) -> str:
        return ""

    @property
    def level_name(self) -> str:
        return LEVEL_NAMES[self.level]

    @property
    def kind_label(self) -> str:
        return self.level_name

    @property
    def tag_color(self) -> tuple[int, int, int]:
        return LEVEL_COLORS[self.level]

    @property
    def extra(self) -> str:
        return f"{self.bpm:g} bpm"

    def matches(self, query: str) -> bool:
        from .library import fold
        hay = fold(" ".join([self.title, self.subtitle, self.goal, self.level_name]))
        return all(w in hay for w in fold(query).split())

    # ------------------------------------------------------------------
    def build(self, sr: int = 44100, seconds: float = TARGET_SECONDS,
              audio: bool = True) -> Song:
        """`seconds`: duração aproximada (na guitarra o ciclo se repete até chegar nela).
        `audio=False`: só as notas, sem sintetizar o acompanhamento (para conferir um
        exercício sem gastar tempo — é o acompanhamento que pesa)."""
        if self.instrument == "bateria":
            return make_drum_song(self, seconds, sr, audio)
        items, chords = self._build(seconds * self.bpm / 60.0)
        return make_song(self, items, chords, sr, audio)


# ---------------------------------------------- montagem de notas e da Song
# um item é (midi | None para pausa, duração em tempos, corda, casa)
Item = tuple


def _close_on(items: list, min_beats: float = 2.0, bars_multiple: int = 1) -> list:
    """Alonga a última nota até o fim do compasso (pelo menos `min_beats`). Com
    `bars_multiple` (ex.: 12 no blues), o total fecha num múltiplo desse nº de compassos."""
    if not items:
        return items
    total = sum(it[1] for it in items)
    m, d, *rest = items[-1]
    end = total + max(0.0, min_beats - d)
    end = math.ceil(end / (4 * bars_multiple) - 1e-9) * 4 * bars_multiple
    items[-1] = (m, d + end - total, *rest)
    return items


def make_song(ex: Exercise, items: list, chords: list[str], sr: int = 44100,
              audio: bool = True) -> Song:
    """Notas + cifras (um acorde por compasso) → Song com acompanhamento e metrônomo."""
    spb = 60.0 / ex.bpm
    start = PRE + 4 * spb                      # 1 compasso de contagem
    notes: list[Note] = []
    t = 0.0
    guitar = ex.instrument == "guitarra"
    keys = ex.instrument == "teclado"
    for it in items:
        m, beats, string, fret = it[:4]
        hand = it[4] if len(it) > 4 else None
        if isinstance(m, (list, tuple)):          # acorde: várias notas ao mesmo tempo
            dur = beats * spb
            gap = min(0.08 * dur, 0.06)
            t0 = start + t * spb
            group = []
            for cm, cs, cf, ch in m:
                n = Note(t0, t0 + dur - gap, float(cm), string=cs, fret=cf)
                n.hand = ch
                group.append(n)
            group.sort(key=lambda n: -n.midi)
            for n in group[1:]:
                n.scored = not guitar             # guitarra: a mais aguda vale pelo acorde
            notes.extend(group)
        elif m is not None:
            dur = beats * spb
            gap = min(0.08 * dur, 0.06) if (guitar or keys) else min(0.12 * dur, 0.1)
            name = NOTE_NAMES_PT[int(m) % 12]
            root = ex.root_pc is not None and int(m) % 12 == ex.root_pc
            n = Note(start + t * spb, start + t * spb + dur - gap, float(m), name,
                     golden=root if guitar else (False if keys else beats >= 3),
                     string=string, fret=fret)
            n.hand = hand
            notes.append(n)
        t += beats
    bars = max(1, math.ceil(t / 4 - 1e-9))
    chords = (list(chords) * (bars // max(1, len(chords)) + 1))[:bars] if chords else ["C"] * bars
    if guitar:                                 # o último compasso volta à tônica
        chords[-1] = chords[0]
    # frases: quebra a letra (nomes das notas) a cada compasso cheio de notas
    per_bar: dict[int, Note] = {}
    for n in notes:
        per_bar[int((n.start - start) / (4 * spb) + 1e-6)] = n
    for n in per_bar.values():
        n.phrase_end = True

    inst = ex.instrument
    v = Voice(VOICE_NAMES.get(inst, "Voz"), notes, instrument=inst)
    song = Song(title=ex.title, artist=tt("Exercício · {0}", ex.level_name), voices=[v])
    song.bpm = ex.bpm
    song.beats = regular_beats(start, spb, 4, start + bars * 4 * spb, since=PRE)
    song.chords = [(start + i * 4 * spb, c) for i, c in enumerate(chords)]

    def backing(semitones: int = 0):
        from .backing import click_track, render_backing, transpose_chord
        cs = [transpose_chord(c, semitones) for c in chords]
        return [("Acompanhamento", render_backing(cs, ex.bpm, start, ex.style, sr),
                 "acompanhamento"),
                ("Metrônomo", click_track(ex.bpm, start, bars, sr), "metronomo")]

    song.backing_fn = backing
    song.audio_tracks = backing(0) if audio else []
    song.guide_gain = GUIDE_GAIN.get(ex.instrument, 1.0)
    return song


def make_drum_song(ex: Exercise, seconds: float = TARGET_SECONDS, sr: int = 44100,
                   audio: bool = True) -> Song:
    """Groove de bateria: o padrão `ex.groove` repetido até ~`seconds`, fechando com prato
    de ataque + bumbo no 1 do último compasso. O acompanhamento é só baixo e teclado (a
    bateria é você); a voz-guia (G) toca a bateria escrita, baixinho."""
    from .drums import groove_notes
    spb = 60.0 / ex.bpm
    start = PRE + 4 * spb
    bars = max(2, round(seconds / (4 * spb)))
    notes = groove_notes(ex.groove, bars - 1, start, spb, ex.crash_every, ex.fill_every)
    t_end = start + (bars - 1) * 4 * spb
    for gm, hand in ((49, "D"), (36, "P")):
        n = Note(t_end, t_end + 0.3, float(gm)); n.hand = hand
        notes.append(n)
    notes.sort(key=lambda n: (n.start, n.midi))
    prog = list(ex._build(0)[1]) if ex._build else ["C"]
    chords = (prog * (bars // len(prog) + 1))[:bars]
    chords[-1] = prog[0]
    v = Voice("Bateria", notes, instrument="bateria")
    song = Song(title=ex.title, artist=tt("Exercício · {0}", ex.level_name), voices=[v])
    song.bpm = ex.bpm
    song.beats = regular_beats(start, spb, 4, start + bars * 4 * spb, since=PRE)
    song.chords = [(start + i * 4 * spb, c) for i, c in enumerate(chords)]

    def backing(semitones: int = 0):
        from .backing import click_track, render_backing, transpose_chord
        cs = [transpose_chord(c, semitones) for c in chords]
        return [("Acompanhamento", render_backing(cs, ex.bpm, start, ex.style, sr, with_drums=False),
                 "acompanhamento"),
                ("Metrônomo", click_track(ex.bpm, start, bars, sr), "metronomo")]

    song.backing_fn = backing
    song.audio_tracks = backing(0) if audio else []
    song.guide_gain = GUIDE_GAIN["bateria"]
    return song


# ----------------------------------------------------------------- guitarra
def shape_notes(shape: dict[int, list[int]]) -> list[tuple[int, int, int]]:
    """{corda: [casas]} → [(midi, corda, casa)] em ordem de altura (da 6ª para a 1ª)."""
    out = [(fret_midi(s, f), s, f) for s in sorted(shape, reverse=True) for f in sorted(shape[s])]
    return sorted(out, key=lambda x: (x[0], -x[1]))


# Um CICLO é o desenho uma vez, sem a nota de chegada: sobe e desce e para logo antes da
# nota inicial, para o ciclo seguinte emendar sem repetir nota. No fim entra a nota final.
def up_down(seq: list) -> list:
    """Ciclo sobe-desce: 1 2 … N … 2 (o próximo ciclo recomeça no 1)."""
    return seq + seq[-2:0:-1]


def groups(seq: list, n: int) -> list:
    """Ciclo em grupos: 1-2-3, 2-3-4, … subindo; depois descendo até o grupo que
    termina na 2ª nota (o próximo ciclo recomeça no 1)."""
    up = [x for i in range(len(seq) - n + 1) for x in seq[i:i + n]]
    rev = seq[::-1][:-1]
    down = [x for i in range(len(rev) - n + 1) for x in rev[i:i + n]]
    return up + down


def _cycle(cycle: list, beats: float, each: int = 1) -> list:
    """(midi, corda, casa) → itens com a mesma duração (`each` vezes cada nota)."""
    return [(m, beats, s, f) for m, s, f in cycle for _ in range(each)]


def _repeat(cycle_items: list, final: tuple, target_beats: float,
            bars_multiple: int = 1) -> list:
    """Repete o ciclo até `target_beats` e fecha na nota final, longa."""
    per = sum(it[1] for it in cycle_items)
    n = max(1, round(target_beats / per))
    return _close_on(cycle_items * n + [final], bars_multiple=bars_multiple)


def _gx(id, level, title, subtitle, goal, tips, bpm, style, shape, root_pc, chords,
        beats: float, order: int, each: int = 1, group: int = 0,
        bars_multiple: int = 1) -> Exercise:
    """Exercício de escala: a forma `shape` em ciclos sobe-desce (ou em grupos de `group`
    notas), `beats` tempos por nota, repetida até a duração-alvo."""
    seq = shape_notes(shape)
    cyc = groups(seq, group) if group else up_down(seq)
    m0, s0, f0 = seq[0]

    def build(target_beats: float):
        items = _repeat(_cycle(cyc, beats, each), (m0, beats, s0, f0), target_beats,
                        bars_multiple)
        return items, chords
    return Exercise(id, "guitarra", level, title, subtitle, goal, tips, bpm, style, build,
                    shape=shape, root_pc=root_pc, order=order)


# formas (corda: casas)
PENTA_MI_ABERTA = {6: [0, 3], 5: [0, 2], 4: [0, 2], 3: [0, 2], 2: [0, 3], 1: [0, 3]}
PENTA_LA_5 = {6: [5, 8], 5: [5, 7], 4: [5, 7], 3: [5, 7], 2: [5, 8], 1: [5, 8]}
BLUES_LA_5 = {6: [5, 8], 5: [5, 6, 7], 4: [5, 7], 3: [5, 7, 8], 2: [5, 8], 1: [5, 8]}
MAIOR_SOL_ABERTA = {6: [3], 5: [0, 2, 3], 4: [0, 2, 4], 3: [0, 2], 2: [0, 1, 3], 1: [0, 2, 3]}
MENOR_LA_5 = {6: [5, 7, 8], 5: [5, 7, 8], 4: [5, 7], 3: [4, 5, 7], 2: [5, 6, 8], 1: [5, 7, 8]}
DORICO_MI_ABERTA = {6: [0, 2, 3], 5: [0, 2, 4], 4: [0, 2, 4], 3: [0, 2], 2: [0, 2, 3],
                    1: [0, 2, 3]}
MAIOR_SOL_3NPC = {6: [3, 5, 7], 5: [3, 5, 7], 4: [4, 5, 7], 3: [4, 5, 7], 2: [5, 7, 8],
                  1: [5, 7, 8]}
HARMONICA_LA_5 = {6: [5, 7, 8], 5: [5, 7, 8], 4: [6, 7], 3: [4, 5, 7], 2: [5, 6, 9],
                  1: [5, 7, 8]}

# arpejos (Avançado): 8 colcheias por acorde, 1-3-5-8-5-3-1 + nota de passagem para baixo
ARPEJOS = [("Am", (57, 60, 64, 69, 64, 60, 57, 52)), ("G", (55, 59, 62, 67, 62, 59, 55, 50)),
           ("F", (53, 57, 60, 65, 60, 57, 53, 48)), ("E", (52, 56, 59, 64, 59, 56, 52, 47))]


def _arpejos(target_beats: float) -> list:
    from .guitar import assign_frets
    cycle = [(m, 0.5, None, None) for _name, ms in ARPEJOS for m in ms]
    items = _repeat(cycle, (57, 0.5, None, None), target_beats)
    # corda/casa pela digitação automática (a mão acompanha os acordes perto da 5ª casa)
    notes = [Note(i, i + 1, float(m)) for i, (m, *_r) in enumerate(items)]
    assign_frets(notes)
    return [(m, b, n.string, n.fret) for (m, b, _s, _f), n in zip(items, notes)]


def guitar_exercises() -> list[Exercise]:
    E, A, G = 4, 9, 7
    ROCK_MI = ["Em", "D", "C", "D"]
    ROCK_LA = ["Am", "G", "F", "G"]
    BLUES_LA = ["A7", "A7", "A7", "A7", "D7", "D7", "A7", "A7", "E7", "D7", "A7", "E7"]
    return [
        # ---------------------------------------------------------- iniciante
        _gx("g-penta-mi", "iniciante", tt("Pentatônica menor de Mi (aberta)"),
            tt("Escala pentatônica · cordas soltas · rock em Mi menor"),
            tt("A primeira escala de solo: só as casas 0, 2 e 3. Suba e desça uma nota por "
               "tempo."),
            [tt("Dedo 2 na casa 2 e dedo 3 na casa 3 — o dedo 1 descansa."),
             tt("Palhetada alternada: para baixo, para cima, para baixo…"),
             tt("As notas douradas são Mi, a tônica: repare onde elas caem.")],
            70, "rock", PENTA_MI_ABERTA, E, ROCK_MI,
            1.0, 1),
        _gx("g-penta-la", "iniciante", tt("Pentatônica menor de Lá (casa 5)"),
            tt("Forma 1 da pentatônica · rock em Lá menor"),
            tt("A forma mais usada em solos de rock e blues. Dedo 1 na casa 5, dedo 3/4 na "
               "7/8."),
            [tt("Dedo 1 na 5ª casa, dedo 3 na 7ª, dedo 4 na 8ª."),
             tt("Mantenha a mão parada na posição: só os dedos se movem."),
             tt("Quando soar fácil, suba o nível de exigência (F4 no menu).")],
            80, "rock", PENTA_LA_5, A, ROCK_LA,
            1.0, 2),
        _gx("g-maior-sol", "iniciante", tt("Escala maior de Sol (aberta)"),
            tt("Escala maior · duas oitavas · pop em Sol"),
            tt("Do Sol grave (6ª corda, casa 3) ao Sol agudo (1ª corda, casa 3) e de volta."),
            [tt("Um dedo por casa: casa 1 = dedo 1, casa 2 = dedo 2, casa 3 = dedo 3, casa 4 "
                "= dedo 4."),
             tt("Cante o nome das notas enquanto toca: ajuda a decorar o braço."),
             tt("O Fá# (4ª corda, casa 4) é a nota que mais escapa — dedo 4.")],
            85, "pop", MAIOR_SOL_ABERTA, G, ["G", "D", "Em", "C"],
            1.0, 3),
        _gx("g-penta-la-dupla", "iniciante", tt("Palhetada alternada na pentatônica"),
            tt("Pentatônica de Lá · cada nota 2× em colcheias · rock em Lá menor"),
            tt("Duas palhetadas por nota (baixo-cima) num andamento tranquilo: a base da "
               "velocidade."),
            [tt("Sempre baixo-cima, mesmo ao trocar de corda."),
             tt("Movimento pequeno: a palheta mal sai da corda."),
             tt("Se perder o tempo, deixe passar e entre de novo no próximo compasso.")],
            70, "rock", PENTA_LA_5, A, ROCK_LA,
            0.5, 4, each=2),
        # ------------------------------------------------------ intermediário
        _gx("g-penta-la-3", "intermediario", tt("Pentatônica de Lá em grupos de 3"),
            tt("Sequência 1-2-3, 2-3-4… em colcheias · rock em Lá menor"),
            tt("Sequências quebram a escala 'em linha reta' e soam como frases de solo."),
            [tt("Conte '1-2-3' em voz alta: o grupo cruza o tempo (é de propósito)."),
             tt("Comece com a exigência em Iniciante até a sequência sair sem pensar."),
             tt("Depois, invente: troque a ordem dentro do grupo (3-2-1).")],
            90, "rock", PENTA_LA_5, A, ROCK_LA,
            0.5, 10, group=3),
        _gx("g-blues-la", "intermediario", tt("Escala blues de Lá"),
            tt("Pentatônica + blue note (Mi♭) · blues em Lá, 12 compassos"),
            tt("A pentatônica com a 'blue note' (5ª diminuta): o som do blues. 12 compassos."),
            [tt("A blue note (casa 6 na 5ª corda, casa 8 na 3ª) é de passagem: não pare nela."),
             tt("Repare na troca de acorde no compasso 5 (Ré7) e no 9 (Mi7)."),
             tt("Depois de dominar, tente bends de ½ tom na 3ª corda, casa 7.")],
            90, "blues", BLUES_LA_5, A, BLUES_LA,
            0.5, 11, bars_multiple=12),
        _gx("g-menor-la", "intermediario", tt("Escala menor natural de Lá"),
            tt("Modo eólio · casa 5 · balada em Lá menor"),
            tt("Sete notas, com a mão parada na 5ª casa: a escala das baladas e do rock "
               "melódico."),
            [tt("Na 3ª corda a forma começa na casa 4 (Si): estique o dedo 1."),
             tt("Compare com a pentatônica: as notas novas são Si e Fá."),
             tt("Toque legato: deixe cada nota soar até a próxima.")],
            85, "balada", MENOR_LA_5, A, ["Am", "F", "C", "G"],
            0.5, 12),
        _gx("g-dorico-mi", "intermediario", tt("Modo dórico de Mi (funk)"),
            tt("Dórico · posição aberta · funk em Mi menor (Em7–A7)"),
            tt("O som 'menor com sexta maior' do funk e do jazz-fusion, sobre Em7 e A7."),
            [tt("A nota característica é o Dó# (5ª corda casa 4, 2ª corda casa 2)."),
             tt("Palhetada leve e curta: o funk pede notas secas."),
             tt("Ouça o chimbal em semicolcheias e encaixe as colcheias nele.")],
            95, "funk", DORICO_MI_ABERTA, E, ["Em7", "A7"],
            0.5, 13),
        # ----------------------------------------------------------- avançado
        _gx("g-penta-la-4", "avancado", tt("Pentatônica de Lá em grupos de 4"),
            tt("Sequência em semicolcheias · rock em Lá menor"),
            tt("Quatro notas por tempo, em grupos 1-2-3-4, 2-3-4-5…: velocidade e precisão."),
            [tt("Cada grupo começa no tempo: acentue a 1ª nota."),
             tt("Se embolar, abaixe a exigência; o andamento é o que é."),
             tt("Mão esquerda e direita juntas: a palheta não pode adiantar o dedo.")],
            80, "rock", PENTA_LA_5, A, ROCK_LA,
            0.25, 20, group=4),
        _gx("g-maior-sol-3npc", "avancado", tt("Escala maior de Sol — 3 notas por corda"),
            tt("Tercinas · do 3º ao 10º traste · pop/rock em Sol"),
            tt("Três notas em cada corda, três por tempo: o desenho dos solos rápidos."),
            [tt("A mão sobe ao longo do braço: na 4ª corda ela já está na casa 4."),
             tt("Tercina: '1-e-a, 2-e-a'. A 1ª de cada corda cai no tempo."),
             tt("Experimente palhetada econômica ao trocar de corda subindo.")],
            90, "pop", MAIOR_SOL_3NPC, G, ["G", "Em", "C", "D"],
            1 / 3, 21),
        Exercise("g-arpejos", "guitarra", "avancado", tt("Arpejos que seguem os acordes"),
                 tt("Am · G · F · E em colcheias · rock em Lá menor"),
                 tt("Tocar as notas de cada acorde na hora em que ele soa: a base de um solo "
                    "que 'fala' com a harmonia."),
                 [tt("Am = Lá Dó Mi, G = Sol Si Ré, F = Fá Lá Dó, E = Mi Sol# Si."),
                  tt("Repare no Sol# do Mi maior: ele 'puxa' de volta para Lá menor."),
                  tt("A tablatura mostra a digitação sugerida, perto da 5ª casa.")],
                 90, "rock", lambda tb: (_arpejos(tb), ["Am", "G", "F", "E"]),
                 root_pc=A, pattern=tt("Am: Lá Dó Mi Lá · G: Sol Si Ré Sol · F: Fá Lá Dó Fá "
                                       "· E: Mi Sol# Si Mi"), order=22),
        _gx("g-harmonica-la", "avancado", tt("Escala menor harmônica de Lá"),
            tt("Semicolcheias · casa 5 · Am–Dm–E7 (clima neoclássico)"),
            tt("A menor com sétima maior (Sol#): o som do rock neoclássico."),
            [tt("O salto Fá → Sol# (um tom e meio) é a assinatura: na 2ª corda, casas 6 e 9."),
             tt("Sol# na 4ª corda é a casa 6 — use o dedo 2."),
             tt("Com semicolcheias, a mão direita conta 4 por tempo sem acelerar.")],
            75, "rock", HARMONICA_LA_5, A, ["Am", "Dm", "E7", "Am"],
            0.25, 23),
    ]


# -------------------------------------------------------- guitarra: acordes
def _chord_item(name: str, beats: float) -> tuple:
    from .chords import OPEN_SHAPES, shape_notes as chord_shape
    return ([(m, c, f, None) for m, c, f in chord_shape(OPEN_SHAPES[name])], beats, None, None)


def _cx(id, level, title, subtitle, goal, tips, bpm, style, prog, beats, order,
        bars_multiple: int = 1) -> Exercise:
    """Exercício de acordes: a progressão `prog` (um acorde por compasso), batendo o
    acorde a cada `beats` tempos, repetida até a duração-alvo; fecha no 1º acorde."""
    per_bar = int(round(4 / beats))

    def build(target_beats: float):
        cycles = max(1, round(target_beats / (4 * len(prog))))
        if bars_multiple > 1:
            cycles = max(1, cycles)
        items = [_chord_item(c, beats) for c in prog * cycles for _ in range(per_bar)]
        items.append(_chord_item(prog[0], 4.0))
        return items, prog * cycles + [prog[0]]
    from .chords import label
    pattern = "  ·  ".join(dict.fromkeys(label(c) for c in prog))
    return Exercise(id, "guitarra", level, title, subtitle, goal, tips, bpm, style, build,
                    pattern=tt("Acordes: ") + pattern, order=order)


def chord_exercises() -> list[Exercise]:
    return [
        _cx("g-acordes-em-am", "iniciante", tt("Acordes: Mi menor e Lá menor"),
            tt("Dois acordes abertos · uma batida a cada 2 tempos · rock"),
            tt("Os dois acordes mais fáceis: Em e Am têm o mesmo desenho, só mudam de corda."),
            [tt("Em: dedos 2 e 3 na casa 2 (5ª e 4ª cordas). Toque as 6 cordas."),
             tt("Am: o mesmo desenho uma corda abaixo + dedo 1 na 2ª corda, casa 1. Não "
                "toque a 6ª."),
             tt("Troque no tempo 4, sem parar a mão direita: o acorde chega junto com o '1'.")],
            70, "rock", ["Em", "Am"], 2.0, 30),
        _cx("g-acordes-g-c-d", "iniciante", tt("Acordes: Sol, Dó e Ré"),
            tt("Três acordes · mínimas · pop em Sol"),
            tt("A progressão de milhares de músicas (I–IV–V). Uma batida a cada 2 tempos."),
            [tt("G: dedos 2 e 3 na 3ª casa das cordas graves, dedo 4 na 1ª corda."),
             tt("C: não toque a 6ª corda. D: só as 4 cordas de baixo (Ré, Sol, Si, Mi)."),
             tt("O nome do acorde aparece em cima da tablatura e o desenho no painel à "
                "direita.")],
            75, "pop", ["G", "C", "G", "D"], 2.0, 31),
        _cx("g-acordes-e-a-d", "intermediario", tt("Acordes: Mi, Lá e Ré em semínimas"),
            tt("Uma batida por tempo · rock em Mi"),
            tt("Trocas mais rápidas: quatro batidas por compasso, sem atrasar a primeira."),
            [tt("Prepare o próximo acorde no tempo 4: levante os dedos um pouco antes."),
             tt("A: dedos 1-2-3 juntos na casa 2 (4ª, 3ª e 2ª cordas)."),
             tt("Se a troca atrasa, o OpenJam mostra: a nota do acorde cai pelo tempo.")],
            90, "rock", ["E", "A", "D", "A"], 1.0, 32),
        _cx("g-acordes-blues", "intermediario", tt("Blues de 12 compassos com sétimas"),
            tt("A7 · D7 · E7 · semínimas · blues em Lá"),
            tt("Os acordes com sétima do blues, na forma de 12 compassos."),
            [tt("A7, D7 e E7 são as formas abertas: veja o desenho no painel."),
             tt("Conte os compassos: 4 de A7, 2 de D7, 2 de A7, E7-D7-A7-E7."),
             tt("A sétima (Sol no A7) é o que dá o 'tempero' de blues.")],
            85, "blues", ["A7", "A7", "A7", "A7", "D7", "D7", "A7", "A7", "E7", "D7", "A7", "E7"],
            1.0, 33),
    ]


# -------------------------------------------------------------------- teclado
KEY_RH, KEY_LH = "D", "E"


def _kx(id, level, title, subtitle, goal, tips, bpm, style, chords, cycle, beats, order,
        pattern="") -> Exercise:
    """Exercício de teclado: `cycle` = [(midi | [midis], mão)] repetido até a duração-alvo."""
    def build(target_beats: float):
        per = len(cycle) * beats
        n = max(1, round(target_beats / per))
        items = []
        for m, hand in cycle * n:
            if isinstance(m, (list, tuple)):
                items.append(([(x, None, None, hand) for x in m], beats, None, None))
            else:
                items.append((m, beats, None, None, hand))
        last_m, last_h = cycle[0]
        if isinstance(last_m, (list, tuple)):
            items.append(([(x, None, None, last_h) for x in last_m], 4.0, None, None))
        else:
            items.append((last_m, 4.0, None, None, last_h))
        return _close_on(items), chords
    return Exercise(id, "teclado", level, title, subtitle, goal, tips, bpm, style, build,
                    pattern=pattern, order=order)


def keyboard_exercises() -> list[Exercise]:
    up_down5 = [60, 62, 64, 65, 67, 65, 64, 62]
    triads = {"C": [60, 64, 67], "F": [60, 65, 69], "G": [59, 62, 67]}
    return [
        _kx("k-cinco-dedos-d", "iniciante", tt("Cinco dedos — mão direita"),
            tt("Dó Ré Mi Fá Sol · semínimas · mão direita"), tt("Um dedo para cada tecla, "
                                                                   "sem mover a mão."),
            [tt("Polegar (1) no Dó central, mindinho (5) no Sol."),
             tt("As barras roxas são da mão direita; o nome da nota está escrito nelas."),
             tt("Solte a tecla quando a barra acabar.")],
            80, "balada", ["C", "G"], [(m, KEY_RH) for m in up_down5], 1.0, 40,
            pattern=tt("Dó Ré Mi Fá Sol Fá Mi Ré (dedos 1 2 3 4 5 4 3 2)")),
        _kx("k-cinco-dedos-e", "iniciante", tt("Cinco dedos — mão esquerda"),
            tt("Dó Ré Mi Fá Sol uma oitava abaixo · mão esquerda"),
            tt("O mesmo desenho com a mão esquerda: agora o mindinho começa."),
            [tt("Mindinho (5) no Dó abaixo do Dó central, polegar (1) no Sol."),
             tt("As barras azuis são da mão esquerda."),
             tt("Se quiser, toque com o teclado do computador: A S D F G (Z desce a oitava).")],
            80, "balada", ["C", "G"], [(m - 12, KEY_LH) for m in up_down5], 1.0, 41,
            pattern=tt("Dó Ré Mi Fá Sol Fá Mi Ré (dedos 5 4 3 2 1 2 3 4)")),
        _kx("k-acordes-cfg", "iniciante", tt("Acordes de Dó, Fá e Sol"),
            tt("Tríades na mão direita · um acorde por compasso"),
            tt("Os três acordes principais de Dó maior, com a mão quase parada (inversões)."),
            [tt("C: Dó-Mi-Sol (dedos 1-3-5). F: Dó-Fá-Lá (1-3-5). G: Si-Ré-Sol (1-2-5)."),
             tt("O Dó (ou o Si) fica sempre no polegar: a mão quase não anda."),
             tt("Toque as três teclas juntas, no '1' de cada compasso.")],
            70, "balada", ["C", "F", "G", "C"],
            [(triads[c], KEY_RH) for c in ("C", "F", "G", "C")], 4.0, 42,
            pattern=tt("C (Dó Mi Sol) · F (Dó Fá Lá) · G (Si Ré Sol)")),
        _kx("k-escala-do", "intermediario", tt("Escala de Dó maior"),
            tt("Uma oitava, subindo e descendo · mão direita · passagem do polegar"),
            tt("A escala inteira com a passagem do polegar por baixo do dedo 3."),
            [tt("Dedilhado: 1 2 3 · 1 2 3 4 5 (o polegar passa por baixo depois do Mi)."),
             tt("Na descida, o dedo 3 cruza por cima do polegar (5 4 3 2 1 · 3 2 1)."),
             tt("Mantenha o pulso solto; as barras marcam a duração.")],
            90, "pop", ["C", "F", "G", "C"],
            [(m, KEY_RH) for m in [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62]],
            1.0, 43, pattern=tt("Dó Ré Mi Fá Sol Lá Si Dó (1 2 3 1 2 3 4 5)")),
        _kx("k-arpejos-cfg", "intermediario", tt("Arpejos de Dó, Fá e Sol"),
            tt("Colcheias · mão direita · acompanha os acordes"),
            tt("As notas de cada acorde uma de cada vez, seguindo o acompanhamento."),
            [tt("C: Dó Mi Sol Mi. F: Dó Fá Lá Fá. G: Si Ré Sol Ré."),
             tt("Conte '1 e 2 e': uma nota em cada."),
             tt("O acorde do acompanhamento aparece em cima, à esquerda.")],
            80, "pop", ["C", "F", "G", "C"],
            [(m, KEY_RH) for c in ("C", "F", "G", "C")
             for m in (triads[c] + [triads[c][1]]) * 2], 0.5, 44,
            pattern=tt("C (Dó Mi Sol Mi) · F (Dó Fá Lá Fá) · G (Si Ré Sol Ré)")),
    ]


# -------------------------------------------------------------------- bateria
def _dx(id, level, title, subtitle, goal, tips, bpm, style, groove, chords, order,
        crash_every: int = 0, pattern="", fill_every: int = 0) -> Exercise:
    return Exercise(id, "bateria", level, title, subtitle, goal, tips, bpm, style,
                    lambda _tb: ([], chords), pattern=pattern, order=order, groove=groove,
                    crash_every=crash_every, fill_every=fill_every)


def drum_exercises() -> list[Exercise]:
    return [
        _dx("d-seminimas", "iniciante", tt("Primeira levada: semínimas"),
            tt("Chimbal em todos os tempos · bumbo no 1 e 3 · caixa no 2 e 4"),
            tt("A base de quase tudo: mão direita no chimbal, esquerda na caixa, pé no bumbo."),
            [tt("Comece só com o chimbal (D) contando 1 2 3 4 em voz alta."),
             tt("O bumbo (P = pé) cai junto com o chimbal no 1 e no 3; a caixa (E) no 2 e no "
                "4."),
             tt("Sem bateria? Use o teclado do computador: Z bumbo, X caixa, C chimbal.")],
            70, "rock", "seminimas", ["Am", "G", "F", "G"], 50,
            pattern=tt("1: chimbal+bumbo · 2: chimbal+caixa · 3: chimbal+bumbo · 4: "
                       "chimbal+caixa")),
        _dx("d-rock", "iniciante", tt("Rock básico (colcheias)"),
            tt("Chimbal em colcheias · bumbo no 1, 3 e '3 e' · caixa no 2 e 4"),
            tt("A levada de rock mais tocada: o chimbal conta '1 e 2 e 3 e 4 e'."),
            [tt("A mão direita não para: 8 batidas por compasso no chimbal."),
             tt("O bumbo extra no '3 e' dá o balanço — tente sem ele primeiro, se precisar."),
             tt("A contagem aparece embaixo das pistas.")],
            80, "rock", "rock", ["Am", "G", "F", "G"], 51),
        _dx("d-balada", "iniciante", tt("Balada"),
            tt("Chimbal em semínimas · bumbo no 1 e '3 e' · caixa leve no 2 e 4"),
            tt("Pouca coisa, muito espaço: a balada treina tocar devagar sem correr."),
            [tt("Devagar é mais difícil que rápido: não adiante a caixa."),
             tt("O bumbo no '3 e' cai entre o 3 e o 4 — conte em voz alta."),
             tt("O resultado mostra se você está adiantado ou atrasado.")],
            68, "balada", "balada", ["C", "Am", "F", "G"], 52),
        _dx("d-viradas", "iniciante", tt("Primeiras viradas: tons e surdo"),
            tt("Rock básico · virada no fim de cada 4 compassos · prato depois"),
            tt("A levada por 3 compassos e meio; nos tempos 3 e 4 do 4º, desça pelos "
               "tambores."),
            [tt("Virada: tom 1, tom 1, tom 2, surdo — em colcheias, mãos alternadas (D E D "
                "E)."),
             tt("Depois da virada, o prato de ataque cai junto com o bumbo no '1'."),
             tt("Não acelere na virada: ela tem o mesmo andamento da levada.")],
            75, "rock", "rock", ["Am", "G", "F", "G"], 53, fill_every=4,
            pattern=tt("Virada: Tom 1 · Tom 1 · Tom 2 · Surdo (tempos 3 e 4)")),
        _dx("d-pop", "intermediario", tt("Pop com bumbo sincopado"),
            tt("Chimbal em colcheias · bumbo no 1, '2 e' e 3 · caixa no 2 e 4"),
            tt("O bumbo no contratempo ('2 e') é o que faz o pop 'andar'."),
            [tt("Toque o bumbo do '2 e' junto com o chimbal, não sozinho."),
             tt("Prato de ataque a cada 4 compassos, no lugar do chimbal do '1'."),
             tt("Se o pé atrasar, o triângulo laranja aparece à direita da batida.")],
            95, "pop", "pop", ["G", "D", "Em", "C"], 60, crash_every=4, fill_every=8),
        _dx("d-blues", "intermediario", tt("Blues (12 compassos)"),
            tt("Colcheias retas · bumbo no 1 e 3 · prato a cada 12 compassos"),
            tt("A forma de 12 compassos do blues: ouça a mudança de acorde enquanto toca."),
            [tt("A levada é a do rock; o desafio é não se perder na forma."),
             tt("O prato de ataque marca o começo de cada volta de 12."),
             tt("Os acordes do acompanhamento aparecem no alto da tela.")],
            90, "blues", "blues", ["A7", "A7", "A7", "A7", "D7", "D7", "A7", "A7",
                                   "E7", "D7", "A7", "E7"], 61, crash_every=12),
        _dx("d-funk", "avancado", tt("Funk em semicolcheias"),
            tt("Chimbal em semicolcheias · notas-fantasma na caixa · bumbo sincopado"),
            tt("Mãos alternadas no chimbal e a caixa 'fantasma' entre os tempos."),
            [tt("16 batidas por compasso no chimbal: conte '1 e e a'."),
             tt("As notas-fantasma (no '2 a' e no '4 e') são bem leves — por enquanto a "
                "força não conta."),
             tt("Comece com exigência Iniciante (F4 no menu) e vá subindo.")],
            90, "funk", "funk", ["Em7", "A7"], 70, crash_every=4),
    ]


# -------------------------------------------------------------------- canto
MAJOR = (0, 2, 4, 5, 7, 9, 11)


def degree(d: int, scale=MAJOR) -> int:
    """Grau da escala (1 = tônica, 8 = oitava, 9 = nona…) → semitons."""
    o, i = divmod(d - 1, len(scale))
    return 12 * o + scale[i]


def _vocal(pattern: list, durs: list, keys: list[int], base: int = 60,
           chord: str = "C", scale=MAJOR, rest: float = 0.0) -> tuple[list, list[str]]:
    """Mesmo desenho em várias tonalidades (semitons a partir de `base`), cada uma num
    número inteiro de compassos, com o acorde da tonalidade embaixo."""
    from .backing import transpose_chord
    items, chords = [], []
    for k in keys:
        seg = [(None if p is None else
                base + k + (degree(p, scale) if isinstance(p, int) else p[0]), d, None, None)
               for p, d in zip(pattern, durs)]
        if rest:
            seg.append((None, rest, None, None))
        total = sum(x[1] for x in seg)
        bars = math.ceil(total / 4 - 1e-9)
        if bars * 4 > total:                       # completa o compasso com pausa
            seg.append((None, bars * 4 - total, None, None))
        items += seg
        chords += [transpose_chord(chord, k)] * bars
    # remove a pausa final (o app termina quando a última nota acaba)
    while items and items[-1][0] is None:
        items.pop()
    return items, chords


def ladder(top: int, step: int = 1) -> list[int]:
    """Tonalidades do vocalise: sobe de `step` em `step` semitons até `top` e volta.
    ladder(4) = [0, 1, 2, 3, 4, 3, 2, 1, 0]."""
    up = list(range(0, top + 1, step))
    return up + up[-2::-1]


def _vx(id, level, title, subtitle, goal, tips, bpm, pattern_txt, build, order) -> Exercise:
    # o vocalise já tem o tamanho dado pelas tonalidades: a duração-alvo não se aplica
    return Exercise(id, "voz", level, title, subtitle, goal, tips, bpm, "piano",
                    lambda _target: build(), pattern=pattern_txt, order=order)


def voice_exercises() -> list[Exercise]:
    return [
        # ---------------------------------------------------------- iniciante
        _vx("v-notas-longas", "iniciante", tt("Notas longas"),
            tt("Dó Ré Mi Fá Sol · 3 tempos cada, com respiração · em Dó, Ré e Mi"),
            tt("Sustentar a nota firme do começo ao fim, sem subir nem descer."),
            [tt("Respire no tempo de pausa, pelo nariz, enchendo a barriga."),
             tt("Ataque a nota no centro: a trilha deve ficar verde desde o início."),
             tt("Oitava livre está ligada: cante na região confortável para você.")],
            72, tt("Dó (3 tempos) — pausa — Ré — pausa — Mi — pausa — Fá — pausa — Sol"),
            lambda: _vocal([1, None, 2, None, 3, None, 4, None, 5], [3, 1] * 4 + [4], ladder(4, 2)), 1),
        _vx("v-cinco-notas", "iniciante", tt("Escala de 5 notas"),
            tt("1-2-3-4-5-4-3-2-1 · sobe e desce meio tom"),
            tt("O aquecimento clássico: subir e descer cinco notas, mudando de tom a cada "
               "vez."),
            [tt("Cante em 'lá' ou 'nó' se o nome das notas atrapalhar."),
             tt("Ouça o acorde novo antes de entrar: ele dá a primeira nota."),
             tt("Se ficar agudo demais, transponha para baixo com [ .")],
            90, tt("Dó Ré Mi Fá Sol Fá Mi Ré Dó → Dó# … → Ré … → Ré# …"),
            lambda: _vocal([1, 2, 3, 4, 5, 4, 3, 2, 1], [1] * 8 + [2], ladder(5), rest=2), 2),
        _vx("v-tercas", "iniciante", tt("Terças"),
            tt("Dó-Mi, Ré-Fá, Mi-Sol… subindo e descendo · em Dó, Ré e Mi"),
            tt("Ouvir e afinar o intervalo de terça, o mais comum nas melodias."),
            [tt("Pense na 2ª nota antes de cantá-la."),
             tt("Terça maior (Dó-Mi) e menor (Ré-Fá) soam diferentes: repare."),
             tt("Use a voz-guia (G) nas primeiras vezes.")],
            80, tt("Dó-Mi Ré-Fá Mi-Sol Fá-Lá Sol-Si Lá-Dó … e de volta"),
            lambda: _vocal([1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6, 8, 6, 4, 5, 3, 4, 2, 3, 1],
                           [1] * 19 + [5], ladder(4, 2)), 3),
        # ------------------------------------------------------ intermediário
        _vx("v-arpejo", "intermediario", tt("Arpejo maior"),
            tt("1-3-5-8-5-3-1 · sobe e desce meio tom"),
            tt("Saltar entre as notas do acorde com afinação precisa e passar pela região de "
               "passagem."),
            [tt("Na oitava (8), não empurre: deixe a voz leve."),
             tt("Mantenha a boca aberta e o queixo solto na subida."),
             tt("Sobe de Dó a Fá# e volta: se doer ou apertar, pare.")],
            100, tt("Dó Mi Sol Dó' Sol Mi Dó → Dó# … → Ré … → Ré# … → Mi …"),
            lambda: _vocal([1, 3, 5, 8, 5, 3, 1], [1] * 6 + [2], ladder(6)), 10),
        _vx("v-escala-maior", "intermediario", tt("Escala maior completa"),
            tt("Uma oitava, subindo e descendo · sobe e desce meio tom (Dó a Mi)"),
            tt("A escala inteira com afinação constante — atenção ao Si (sensível) e ao Fá."),
            [tt("O Si 'quer' ir para o Dó: não deixe ele ficar baixo."),
             tt("Na descida a voz tende a cair: mantenha o apoio até o fim."),
             tt("Compare o resultado nas tonalidades: qual ficou mais afinada?")],
            90, tt("Dó Ré Mi Fá Sol Lá Si Dó' Si Lá Sol Fá Mi Ré Dó"),
            lambda: _vocal(list(range(1, 9)) + list(range(7, 0, -1)), [1] * 14 + [2], ladder(4)),
            11),
        _vx("v-quintas-oitavas", "intermediario", tt("Quintas e oitavas"),
            tt("1-5-1-8-1 · sobe e desce meio tom"),
            tt("Saltos grandes, afinados de primeira: a voz tem de 'mirar' a nota."),
            [tt("Imagine a nota de chegada antes de saltar."),
             tt("Na oitava, aponte para cima mas sem gritar."),
             tt("Se a nota chega deslizando, o começo fica laranja: ataque direto.")],
            84, tt("Dó Sol Dó Dó' Dó → Dó# … → Ré … → Ré# …"),
            lambda: _vocal([1, 5, 1, 8, 1], [1, 1, 1, 1, 2], ladder(5), rest=2), 12),
        _vx("v-menor", "intermediario", tt("Escala menor natural"),
            tt("Uma oitava, subindo e descendo · sobe e desce meio tom (Lá a Dó#)"),
            tt("O som triste da escala menor: terça, sexta e sétima menores."),
            [tt("Do Lá ao Lá só notas brancas do piano: Lá Si Dó Ré Mi Fá Sol Lá."),
             tt("O semitom Si-Dó vem cedo: não deixe o Dó alto."),
             tt("Pense na melodia de uma canção menor que você conhece.")],
            84, tt("Lá Si Dó Ré Mi Fá Sol Lá' Sol Fá Mi Ré Dó Si Lá"),
            lambda: _vocal(list(range(1, 9)) + list(range(7, 0, -1)), [1] * 14 + [2], ladder(4),
                           base=57, chord="Am", scale=(0, 2, 3, 5, 7, 8, 10)), 13),
        # ----------------------------------------------------------- avançado
        _vx("v-nove-notas", "avancado", tt("Escala de 9 notas (agilidade)"),
            tt("1 a 9 e de volta em colcheias · sobe e desce meio tom"),
            tt("Agilidade: notas rápidas, cada uma afinada, sem 'borrar' a escala."),
            [tt("Comece com a exigência em Intermediário: a régua de afinação do Avançado é "
                "dura."),
             tt("Articule leve, como se cada nota tivesse um 'h' bem sutil."),
             tt("O fôlego é de uma tonalidade inteira: respire na pausa.")],
            100, tt("Dó Ré Mi Fá Sol Lá Si Dó' Ré' Dó' Si Lá Sol Fá Mi Ré Dó (colcheias)"),
            lambda: _vocal(list(range(1, 10)) + list(range(8, 0, -1)), [0.5] * 16 + [2],
                           ladder(5), rest=2), 20),
        _vx("v-oitava-desce", "avancado", tt("Salto de oitava e descida"),
            tt("1-8-7-6-5-4-3-2-1 · sobe e desce meio tom"),
            tt("Saltar a oitava e descer a escala inteira sem perder a afinação no grave."),
            [tt("O salto é o mais difícil: a 1ª nota de cima tem de nascer afinada."),
             tt("Na descida, o Si e o Fá tendem a cair: mantenha o apoio."),
             tt("Se a voz quebrar na passagem, cante mais leve (menos volume).")],
            96, tt("Dó Dó' Si Lá Sol Fá Mi Ré Dó → Dó# …"),
            lambda: _vocal([1, 8, 7, 6, 5, 4, 3, 2, 1], [1] + [0.5] * 7 + [2.5], ladder(5), rest=2),
            21),
        _vx("v-cromatica", "avancado", tt("Escala cromática"),
            tt("5ª justa de meio em meio tom · sobe e desce meio tom (Dó a Mi)"),
            tt("Os menores intervalos possíveis: o ouvido precisa separar cada meio tom."),
            [tt("Use a voz-guia (G) nas primeiras vezes."),
             tt("Pense 'um pouquinho acima' a cada nota, sem pular."),
             tt("Excelente para treinar a régua de ±30 cents do Avançado.")],
            72, tt("Dó Dó# Ré Ré# Mi Fá Fá# Sol Fá# Fá Mi Ré# Ré Dó# Dó"),
            lambda: _vocal([(s,) for s in list(range(0, 8)) + list(range(6, -1, -1))],
                           [1] * 14 + [2], ladder(4)), 22),
    ]


def all_exercises() -> list[Exercise]:
    return (guitar_exercises() + chord_exercises() + voice_exercises() + keyboard_exercises()
            + drum_exercises())


def exercises_for(instrument: str, level: Optional[str] = None) -> list[Exercise]:
    out = [e for e in all_exercises() if e.instrument == instrument
           and (level is None or e.level == level)]
    return sorted(out, key=lambda e: (LEVEL_ORDER.index(e.level), e.order))


def find(ex_id: str) -> Optional[Exercise]:
    return next((e for e in all_exercises() if e.id == ex_id), None)


def describe_all() -> str:
    """Lista para a linha de comando (--exercicios)."""
    lines = []
    for inst, name in (("voz", "Canto"), ("guitarra", "Guitarra"), ("teclado", "Teclado"),
                       ("bateria", "Bateria")):
        lines.append(f"{name}:")
        for e in exercises_for(inst):
            lines.append(f"  {e.id:20s} [{e.level_name:13s}] {e.title} — {e.bpm:g} bpm")
    return os.linesep.join(lines)
