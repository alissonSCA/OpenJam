# Módulo de guitarra

Plano: fases curtas, cada uma terminando em algo tocável e testado.

| Etapa | Conteúdo | Estado |
|---|---|---|
| 1 | Notas soltas (melodias, riffs, escalas): altura + palhetada, afinador, gravar/analisar | **feito** (só com guitarrista sintético) |
| 1b | Medir com gravações reais (DI) e calibrar os limiares | próximo |
| 2 | Tablatura: MusicXML com `<string>/<fret>`, Guitar Pro (PyGuitarPro), digitação automática para MIDI | — |
| 3 | Acordes: *verificar* o acorde esperado (chroma/CQT), cifras ChordPro | — |
| 4 | Ritmo de batida; técnicas (bend, slide, hammer-on, vibrato) | — |

## Etapa 1 — decisões

**Entrada.** Guitarra direto na interface (DI, entrada Hi-Z), canal 1. Sinal limpo, sem eco
da sala e sem o playback vazando — por isso não há filtro de ruído especial.

**Altura: YIN, o mesmo do canto, com outros parâmetros** (`guitar.guitar_detector`): de 70 Hz
(abaixo do Mi2 = 82 Hz) a 1400 Hz (acima do Mi6 = 1319 Hz), limiar 0,12 e volume mínimo menor
(o DI chega baixo). Quadro de 2048 amostras: no Mi2 cabem ~2 períodos além da janela, o que basta.

**A nota vale pelo ataque, não pela sustentação.** A nota da guitarra é pinçada e decai; a
pontuação do canto (fração dos quadros afinados durante toda a nota) não serve. Em `PluckScorer`:

- **palhetadas** (`OnsetTracker`): energia em blocos de 256 amostras (~6 ms) do sinal
  pré-enfatizado (diferença primeira, que realça o clique da palheta) *ou* do sinal cru (ajuda com
  zumbido de captador); há ataque quando um bloco sobe 9 dB (6 dB no cru) acima da mediana dos 6
  anteriores. Detecta a **mesma nota palhetada de novo** com a anterior ainda soando, e uma nota
  longa decaindo não gera ataques falsos;
- **altura**: fração dos quadros afinados de 50 ms a 350 ms depois da palhetada (70% já vale
  nota cheia — o ataque tem um "sobe" natural de alguns cents e a nota decai);
- **tempo**: 1,0 até ±50 ms do início escrito, caindo até 0,5 em ±150 ms; fora disso a palhetada
  conta como "fora de hora";
- **sem palhetada** mas com a altura certa (ligado, hammer-on): vale 0,5 — exceto se a nota
  anterior for a mesma (aí é só a anterior soando: vale 0);
- **oitava conta** (outra casa/corda): a oitava livre começa desligada;
- cada nota pesa igual (dourada vale o dobro), independente da duração.

A interface é a mesma do `Scorer` (`feed`, `note_accuracy`, `total`, `percent`) mais
`feed_onset`, então o app, o dueto e o resultado funcionam sem mudanças estruturais.

**Interface.** O piano-roll continua (a tablatura é a etapa 2). Mudanças: marcas ▲ das
palhetadas na base, corda/casa sugerida para a nota esperada (1ª posição — a de casa mais
baixa), guia com timbre de corda pinçada, resultado com atraso mediano das palhetadas.
A extensão vertical mostra todas as notas (sem cortar extremos: as cordas soltas graves importam).

**Afinador** (`--afinador`, ou `F2` no menu com Guitarra selecionada): corda mais próxima,
ponteiro em cents (afinada em ±5 cents), mediana de 7 quadros para o ponteiro não tremer.

![afinador](../exemplos/preview_afinador.png)

**Músicas.** Qualquer música da biblioteca aparece também na Guitarra (toca-se a melodia). Em MIDI,
trilhas com programa General MIDI 24–31 são marcadas como guitarra e escolhidas por padrão.

## Números com o guitarrista sintético

`simulate_guitarist` toca cada nota com síntese aditiva de corda pinçada (posição da palheta,
leve inarmonicidade, agudos morrendo antes, clique de ataque, fundamental fraca opcional).
Na demo (44 notas, 80 bpm):

| Caso | Resultado |
|---|---|
| YIN, Mi2–Mi6, fundamental normal e a 25% | erro < 12 cents em todos os quadros (≈ +7 cents no ataque, < 3 depois) |
| Palhetadas detectadas | 44/44, erro de tempo < 1 ms |
| Perfeito | 100% |
| Atrasado 80 ms (constante) | 85% — resultado mostra "ataque mediano 80 ms atrasado" |
| Imprecisão aleatória de 30 ms | 99% |
| Erra 1 nota em 4 | 74% |
| Pula 1 nota em 5 | 83% |
| Notas repetidas sem palhetar de novo | 76% (as repetidas valem 0) |
| Oitava acima | 0% |
| 30 cents desafinado | 100% (tolerância padrão 50 cents) |
| Ruído branco a −34 dBFS | 96% |

O sintético é otimista: o próximo passo é repetir isso com gravações reais.

## Etapa 1b — roteiro de gravações (sua guitarra, canal 1)

Grave cada item com `--gravar` (mono, 44,1 kHz), deixando o pico entre −12 e −3 dBFS:

```bash
python -m openjam --gravar 01_cordas_soltas.wav --segundos 20 --dispositivo <interface>
python -m openjam --analisar 01_cordas_soltas.wav
```

1. `01_cordas_soltas` — as 6 cordas soltas, da 6ª à 1ª, uma por segundo, depois de volta.
2. `02_mi_grave_repetido` — 6ª corda solta palhetada 8 vezes, a ~2 por segundo, sem abafar.
3. `03_escala_do` — escala de Dó maior na 1ª posição, subindo e descendo, devagar.
4. `04_casas_altas` — Mi na 1ª corda: casas 12, 15, 17, 19, 22/24 (agudos).
5. `05_ligados` — hammer-ons e pull-offs (ex.: 5ª corda 0→2→3, 3→2→0).
6. `06_abafado` — notas com palm mute.
7. `07_silencio` — 10 s sem tocar, guitarra ligada e volume aberto (ruído/zumbido do captador).
8. `08_demo` — a demo da guitarra tocada junto com o OpenJam (`--instrumento guitarra --demo`),
   para depois pontuar com `--simular 08_demo.wav`.

Com isso medimos: palhetadas perdidas/falsas, erros de oitava nas cordas graves e nas casas altas,
o comportamento nos ligados e no palm mute, e a latência real da interface. Os WAVs viram testes
de regressão (em `tests/dados/guitarra/`, se você topar publicá-los no repositório).
