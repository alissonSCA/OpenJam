"""Gera exemplos/groove_de_teste_baixo.gp5 — música de teste para o baixo (composição própria,
domínio público), com uma guitarra de acompanhamento que vira a "banda sintetizada".

    python ferramentas/gerar_musica_baixo.py

Mi menor, 90 bpm, 4/4. Cada parte testa uma coisa do baixo:

  A  (4 compassos, tocada 2×: ritornelo)  colcheias na MESMA nota — Mi solto, Lá solto, Sol —
     o caso frágil do detector de ataques (a nota nova chega no volume da anterior);
  B  (4 compassos)  tônica-quinta-oitava em semínimas: Mi, Dó, Sol, Ré — saltos de corda e casas
     até a 7ª;
  C  (2 compassos)  ligados (hammer-on Lá 0→2, pull-off Ré 2→0) e um Mi grave em semibreve
     (nota longa decaindo: não pode gerar ataques falsos).

A guitarra toca os acordes em mínimas (Em, C, G, D) — só a nota mais aguda é avaliada se você
escolher tocá-la; aqui ela serve de acompanhamento quando você toca o baixo.
"""
import os
import sys

import guitarpro as gp

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "exemplos", "groove_de_teste_baixo.gp5")

E, Q, H, W = 8, 4, 2, 1          # colcheia, semínima, mínima, semibreve (gp.Duration.value)

# baixo: (corda, casa, duração[, "h"=hammer/pull na nota de ORIGEM]); corda 4 = Mi grave
BASS = [
    # A — mesma nota repetida
    [(4, 0, E)] * 6 + [(4, 3, E), (3, 0, E)],                     # Mi Mi Mi Mi Mi Mi Sol Lá
    [(3, 0, E)] * 6 + [(3, 3, E), (2, 0, E)],                     # Lá … Dó Ré
    [(4, 3, E)] * 6 + [(3, 2, E), (3, 0, E)],                     # Sol … Si Lá
    [(4, 0, E)] * 4 + [(4, 0, Q), (2, 2, Q)],                     # Mi … Mi(semínima) Mi2
    # B — tônica, quinta, oitava, quinta
    [(4, 0, Q), (3, 2, Q), (2, 2, Q), (3, 2, Q)],                 # Em: Mi1 Si1 Mi2 Si1
    [(3, 3, Q), (2, 5, Q), (1, 5, Q), (2, 5, Q)],                 # C:  Dó2 Sol2 Dó3 Sol2
    [(4, 3, Q), (3, 5, Q), (2, 5, Q), (3, 5, Q)],                 # G:  Sol1 Ré2 Sol2 Ré2
    [(3, 5, Q), (2, 7, Q), (1, 7, Q), (2, 7, Q)],                 # D:  Ré2 Lá2 Ré3 Lá2
    # C — ligados e nota longa
    [(3, 0, E, "h"), (3, 2, E), (3, 3, Q), (2, 2, E, "h"), (2, 0, E), (3, 2, Q)],
    [(4, 0, W)],
]
# guitarra: acordes (lista de (corda, casa)) em mínimas; um por meio compasso
EM, C, G, D = [(6, 0), (5, 2), (4, 2)], [(5, 3), (4, 5), (3, 5)], \
    [(6, 3), (5, 5), (4, 5)], [(5, 5), (4, 7), (3, 7)]
A5 = [(5, 0), (4, 2), (3, 2)]
GUITAR = [
    [EM, EM], [A5, A5], [G, G], [EM, EM],
    [EM, EM], [C, C], [G, G], [D, D],
    [A5, D], [EM],
]


def _beat(voice, notes, value):
    b = gp.Beat(voice, status=gp.BeatStatus.normal)
    b.duration = gp.Duration(value=value)
    for string, fret, hammer in notes:
        n = gp.Note(b, value=fret, string=string, type=gp.NoteType.normal)
        n.effect.hammer = hammer
        b.notes.append(n)
    voice.beats.append(b)


def build() -> gp.Song:
    s = gp.Song()
    s.title, s.artist, s.tempo = "Groove de teste (baixo)", "OpenJam", 90
    gtr = s.tracks[0]
    gtr.name = "Guitarra base"
    gtr.channel.instrument = 29                  # overdriven guitar
    bass = gp.Track(s, number=2, name="Baixo")
    bass.channel = gp.MidiChannel(channel=2, effectChannel=3, instrument=33)   # finger bass
    bass.strings = [gp.GuitarString(1, 43), gp.GuitarString(2, 38),
                    gp.GuitarString(3, 33), gp.GuitarString(4, 28)]
    s.tracks.append(bass)
    for _ in range(len(BASS) - 1):
        s.newMeasure()
    for m, bar in enumerate(BASS):
        v = bass.measures[m].voices[0]
        for ev in bar:
            _beat(v, [(ev[0], ev[1], len(ev) > 3 and ev[3] == "h")], ev[2])
    for m, bar in enumerate(GUITAR):
        v = gtr.measures[m].voices[0]
        for chord in bar:
            _beat(v, [(st, fr, False) for st, fr in chord], H if len(bar) == 2 else W)
    s.measureHeaders[0].isRepeatOpen = True       # parte A duas vezes
    s.measureHeaders[3].repeatClose = 1
    return s


def main() -> int:
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    gp.write(build(), out)
    print(f"Escrito: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
