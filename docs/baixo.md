# Módulo de baixo

O baixo **não é uma cópia da guitarra**: é o mesmo código com outro *perfil de instrumento*
(`guitar.InstrumentProfile`). YIN, detector de ataques, `PluckScorer`, tablatura, digitação
automática, Guitar Pro, níveis e latência são os mesmos; o perfil diz o que muda.

| Etapa | Conteúdo | Estado |
|---|---|---|
| 1 | Perfil de instrumento; guitarra passa a usá-lo (sem mudar nenhum número) | **feito** |
| 2 | Perfil do baixo (4 e 5 cordas), baixista sintético, tablatura, afinador, menu | **feito** |
| 3 | Gravações reais (DI) e calibração dos limiares | próximo |

## O que muda do perfil da guitarra para o do baixo

| | Guitarra (`GUITAR`) | Baixo (`BASS`) | Por quê |
|---|---|---|---|
| Cordas soltas | Mi2 Lá2 Ré3 Sol3 Si3 Mi4 | Mi1 Lá1 Ré2 Sol2 (5 cordas: + Si0) | |
| Faixa do YIN | 70–1400 Hz | 36–480 Hz (5 cordas: desde 28 Hz) | o Mi1 tem 41 Hz, o Si0 31 Hz |
| Quadro do YIN | 2048 amostras (46 ms) | 4096 (93 ms) | o YIN precisa de ~2 períodos além da defasagem: 2 × 44100/36 ≈ 2450 |
| Janela de altura | 50–250 ms depois do ataque | 100–350 ms | o quadro olha para trás: só depois de ~93 ms ele não mistura a nota anterior |
| Energia dos ataques | por bloco de 256 amostras | média de 4 blocos (~23 ms) | o período do Mi1 (24 ms) é maior que um bloco: a energia oscilaria dentro da onda e geraria ataques falsos em toda nota grave |
| Limiar dos ataques | 9 dB | 6 dB | o dedo quase não faz o "clique" da palheta |
| Mão na digitação | 4 casas | 3 casas | casas graves largas; dedos 1-2-4 |
| `verify_expected` | testa desde o Mi2 | desde a nota mais grave do perfil | e não procura oitava abaixo que não existe no braço |

`profile_for(instrumento, afinação, notas)` escolhe o perfil: a afinação da trilha do Guitar Pro
(agora guardada em `Voice.tuning`) troca as cordas (`with_tuning` baixa a faixa do YIN e aumenta o
quadro se for preciso); sem afinação, notas abaixo do Mi1 pedem o baixo de 5 cordas.

## Músicas

- **Guitar Pro / MIDI com trilha de baixo**: ela é a escolhida por padrão (`--voz` troca).
  Corda e casa do arquivo são respeitadas; trilhas de *outro* instrumento têm a digitação
  refeita para o baixo.
- **Qualquer outra música** (melodia de canto, demo): `fit_to_range` desce a melodia de oitava em
  oitava até a mediana ficar no Si2 ou abaixo, sem sair do braço. A Ode à Alegria desce 2 oitavas
  (Dó2–Sol2). Um aviso na tela diz quantas oitavas.
- Demo própria: `bass_demo_song()` — cordas soltas, escala de Dó desde o Dó2 e uma linha de tônica
  e quinta (Dó, Fá, Sol, Dó).

## Música de teste

`exemplos/groove_de_teste_baixo.gp5` (composição própria, gerada por
`ferramentas/gerar_musica_baixo.py`; aparece no menu, no Baixo e na Guitarra): Mi menor, 90 bpm,
baixo + guitarra base (que vira a banda sintetizada). A parte A (tocada 2×) é de colcheias na
mesma nota — Mi, Lá e Sol soltos/na 3ª casa —, o caso frágil; a B é tônica-quinta-oitava (Em, C,
G, D); a C tem hammer-on, pull-off e um Mi grave em semibreve. Com o baixista sintético: 100%
(fundamental a 25%: 100%; 60 ms atrasado: 97,5%).

```bash
python -m openjam exemplos/groove_de_teste_baixo.gp5 --instrumento baixo --dispositivo <interface>
```

Quando a música tem trilha de baixo, as outras trilhas são acompanhamento e ficam na altura
escrita; só música **sem** trilha de baixo tem a melodia descida de oitava.

## Números com o baixista sintético

`simulate_guitarist(..., profile=BASS)` toca com o timbre do perfil: ataque com o dedo (clique
baixo), agudos que morrem rápido, sustentação longa e um pico de ataque que cai 6 dB nos primeiros
~100 ms. Na demo do baixo (28 notas, 80 bpm):

| Caso | Resultado |
|---|---|
| YIN, Mi1–Sol4 (e Si0 no de 5 cordas), fundamental normal e a 25% | erro < 12 cents em todos os quadros |
| Ataques detectados (fundamental 60% e 25%) | 28/28, erro de tempo < 40 ms |
| Perfeito | 100% |
| Fundamental a 25% | 100% |
| Atrasado 90 ms | 85% |
| Imprecisão aleatória de 20 ms | 99,6% |
| Erra 1 nota em 4 | 68% |
| Oitava acima / abaixo | 0% / 0% |
| 25 cents desafinado | 100% |
| Silêncio | 0% |
| Mi1 repetido 6× / colcheias a 120 bpm (24) | 6/6 / 24/24 |
| Mi1 longo decaindo, zumbido de 60 Hz | nenhum ataque falso |
| Custo por quadro de vídeo (análise) | ~0,5 ms (guitarra ~0,4 ms) |

**A suposição mais frágil**: o pico de ataque. Sem ele (nota nova no mesmo volume da anterior e
quase sem clique), o Mi1 repetido dá 2 de 6 e as colcheias 12 de 24 — a energia não sobe o
bastante. Com 3 dB de pico, 5/6 e 19/24; com 6 dB, tudo. Cordas pinçadas de verdade têm esse
decaimento em dois estágios, mas o tamanho dele no seu baixo é a primeira coisa a medir. Se não
bastar, o próximo passo é detectar o ataque pela **quebra de periodicidade** (a onda recomeça
quando a corda é tocada de novo, mesmo no mesmo volume) ou pela nota esperada, no espírito do
`verify_expected`.

Outras coisas a conferir nas gravações: erros de oitava com captador de ponte (fundamental bem
fraca), slap (ataque muito forte: repiques?), notas abafadas com a palma e notas curtas — uma
semicolcheia a 120 bpm (125 ms) fica quase toda antes da janela de altura (100–350 ms).

## Roteiro de gravações (baixo, canal 1, DI)

Mesmo procedimento da guitarra (`--gravar`, pico entre −12 e −3 dBFS), analisando com
`--analisar arquivo.wav --instrumento baixo`:

1. `b01_cordas_soltas` — Mi Lá Ré Sol (Si), uma por segundo, deixando soar; depois de volta.
2. `b02_mi_repetido` — Mi solto 16 vezes em colcheias a ~100 bpm, com os dedos (alternando).
3. `b03_mi_repetido_palheta` — o mesmo com palheta.
4. `b04_escala` — Dó maior desde o Dó2 (corda Lá, casa 3), subindo e descendo, devagar.
5. `b05_casas_altas` — corda Sol, casas 12 a 20.
6. `b06_slap` — algumas notas de slap e pop.
7. `b07_abafado` — notas abafadas com a palma da mão.
8. `b08_ponte` — a escala com o captador da ponte sozinho (fundamental mais fraca).
9. `b09_silencio` — 10 s sem tocar, volume aberto.
10. `b10_demo` — a demo tocada junto (`--instrumento baixo --demo`), para `--simular`.
