# Módulo de guitarra

Plano: fases curtas, cada uma terminando em algo tocável e testado.

| Etapa | Conteúdo | Estado |
|---|---|---|
| 1 | Notas soltas (melodias, riffs, escalas): altura + palhetada, afinador, gravar/analisar | **feito** |
| 1b | Medir com gravações reais (DI) e calibrar os limiares | **feito** (8 gravações) |
| 2a | Tela em tablatura: 6 cordas, número da casa em cada nota, digitação automática | **feito** |
| 2b | Guitar Pro 3–8 com a tablatura do arquivo, repetições, andamento, ligados, bends | **feito** |
| 2c | Sincronizar Guitar Pro com gravação / faixas do Moises (tempo variável) | **feito** |
| 3 | Acordes: *verificar* o acorde esperado (chroma/CQT), cifras ChordPro | — |
| 4 | Ritmo de batida; técnicas (bend, slide, hammer-on, vibrato) | — |

## Decisões que valem para o programa todo (voz e guitarra)

- **Perfil de instrumento** (`guitar.InstrumentProfile`): afinação, faixa e quadro do YIN, janela
  de altura, detector de ataques e digitação ficam num perfil. A guitarra é `GUITAR` (os números
  abaixo não mudaram); o baixo é `BASS`/`BASS5` — ver [baixo.md](baixo.md).

- **Nota mostrada × precisão**: `nota = 100 · ln(1 + 9p) / ln(10)` (logarítmica, k = 9, escolhida
  comparando com raiz, potência 0,7, seno e quadrática — as duas últimas ficam planas no topo e
  tiram o desafio de quem já é bom). Na tela: "Nota N" em destaque, "precisão nas notas P%"
  discreta. Nunca chamar a precisão de "pontuação real".
- **Níveis** (Iniciante / Intermediário / Avançado) mudam a régua — afinação ±60/50/30 cents,
  tempo cheio até ±150/80/40 ms, palhetada conta até ±250/150/120 ms, ligado sem palhetada
  vale cheio/cheio/metade. Botão discreto no menu (F4), salvo em `~/.config/openjam/config.json`.
  Um perfil por computador até existirem usuários.
- **Latência calibrada** por instrumento (F3 / `--calibrar`): 4 cliques de contagem + 8 medidos,
  mediana de ataque − clique; rejeita se < 5 cliques ou espalhamento > 25 ms.
- **Entrada**: análise sempre no sinal limpo (DI). O som que se ouve pode ter efeitos: no Linux,
  Guitarix (ou outro plugin) e o OpenJam leem o mesmo canal pelo PipeWire; com pedaleira, um
  divisor de sinal manda uma cópia limpa para a interface.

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
- **altura**: fração dos quadros afinados de 50 ms a 250 ms depois da palhetada (70% já vale
  nota cheia — o ataque tem um "sobe" natural de alguns cents e a nota decai);
- **tempo**: 1,0 até ±50 ms do início escrito, caindo até 0,5 em ±150 ms; fora disso a palhetada
  conta como "fora de hora";
- **sem palhetada** mas com a altura certa (ligado, hammer-on): vale 0,5 — exceto se a nota
  anterior for a mesma (aí é só a anterior soando: vale 0);
- **oitava conta** (outra casa/corda): a oitava livre começa desligada;
- cada nota pesa igual (dourada vale o dobro), independente da duração.

A interface é a mesma do `Scorer` (`feed`, `note_accuracy`, `total`, `percent`) mais
`feed_onset`, então o app, o dueto e o resultado funcionam sem mudanças estruturais.

**Interface.** Tablatura (etapa 2a, abaixo) com marcas ▲ das palhetadas na base, corda/casa
da nota esperada no painel, guia com timbre de corda pinçada e o atraso mediano das palhetadas no
resultado. `T` volta ao piano-roll, que na guitarra mostra todas as notas (sem cortar extremos).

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

## Etapa 1b — o que as gravações reais mostraram

Guitarra DI na HD-II (canal 1), 8 gravações. Nível bom: pico −3 a −11 dBFS, ruído de fundo −66 a −90 dB, silêncio com pico −47 dBFS.

| Gravação | Antes | Depois dos ajustes |
|---|---|---|
| 01 cordas soltas (deixando soar) | Si3 e Mi4 subindo lidos como **Mi2** | 100% |
| 02 Mi grave repetido (16) | 19 ataques: 2 duplos + 1 ruído | 16 + 1 ruído entre as partes; 100% |
| 03 escala de Dó | alturas e ataques certos | 100% |
| 04 casas altas (até a 22ª) | alturas certas; 6ª corda na 12ª–17ª fica +23 a +39 cents | 100% |
| 05 ligados | hammer-on/pull-off sem palhetada: corretamente *não* são ataques; a altura segue (Lá→Si→Dó) | — |
| 06 palm mute | 16/16, alturas exatas | 100% |
| 07 silêncio | 0 ataques | 0 ataques |
| 02 tocado contra a nota errada (Si3/Mi4/Mi3/Si4 esperados) | — | 0% (não aceita o Mi2 nem como harmônico nem como oitava) |
| 08 demo tocada junto (44 notas) | 88,9% — cordas soltas deixadas soando: Ré3, Si3, Mi4 = 0 | **93,2%**; ataque mediano ~40 ms atrasado |

Ajustes feitos:

1. **Palheta encostando na corda.** Antes do ataque de verdade há um ruidinho ~20 dB abaixo,
   20–50 ms antes (a palheta toca a corda para abafar a anterior). Cada ataque agora só é
   confirmado ~50 ms depois, e só vale se chegar a 12 dB do pico seguinte. Somado a um período
   refratário de 120 ms (um repique só conta se for tão forte quanto a palhetada anterior).
2. **Cordas soando juntas (arpejo, cordas soltas deixadas soando).** O YIN é monofônico: com o
   Mi2 soando, o Si3 e o Mi4 (harmônicos dele) fazem a mistura ter o período do Mi2; com Mi2 + Lá2
   + Ré3 ele nem acha período. Na pontuação (que sabe a nota esperada), quando o YIN não confirma,
   `verify_expected` olha só a **energia nova**: espectro de agora (quadro de 4096) menos o de
   antes da palhetada — o que já soava some. Entre todas as notas de Mi2 a uma oitava acima da
   esperada, pela soma de harmônicos, a esperada tem de vencer, e ≥ 40% da energia dela tem de
   ser nova. Contra a confusão de oitava: se os harmônicos ímpares da oitava de baixo também são
   novos, quem soou foi a oitava de baixo (real: 0,42–0,56 quando foi; ≤ 0,03 quando não).
   Na 08 (demo), com as cordas soltas soando juntas, o Ré3 foi de 0 para 0,89, o Mi4 de 0 para
   0,68 e o Si3 de 0 para 0,42 (a altura é reconhecida, mas a palhetada dele não foi detectada,
   ver abaixo); semitom errado e oitava errada continuam rejeitados.
3. **Janela de altura menor**: 50–250 ms depois da palhetada (antes 50–350). A identidade da nota
   está no começo; o fim do decaimento só atrapalhava (e é onde a nota nova perde para a corda grave).
4. **Várias palhetadas candidatas por nota**: um ruído de mão perto do início não "rouba" a
   palhetada de verdade — vale a candidata que dá a maior nota.

Ainda falta: uma palhetada fraca com várias cordas soando alto sobe só ~7 dB nos agudos e não
vira ataque (o Si3 solto na 08) — a nota recebe 0,5 como "ligado". Baixar o limiar para 7 dB
pega esse caso mas cria ataques falsos no palm mute e nas notas repetidas; fica para depois
(detecção de ataque por nota esperada, no mesmo espírito do verify_expected).

**Batida lenta (dez/2026).** Numa batida de acorde a palheta passa pelas cordas em 50–100 ms
e o acorde anterior ainda soa: a energia sobe 7–12 dB no todo, mas nunca 9 dB num bloco só.
Numa gravação de batidas seguidas o detector achava 29 de 62. Agora (`OnsetTracker.slow_db`,
só na guitarra) também vale a subida lenta: os agudos (média de 3 blocos) contra o MÍNIMO de
~17–90 ms antes passam de 7 dB e são o pico da vizinhança; a batida fica no começo da subida e
precisa de 0,2 s da anterior (uma batida lenta não vira duas). Resultado: 49 de 62, sem mudar
nada nas gravações de notas soltas (01–04, 06), no silêncio (07) nem no tempo (desvio mediano
0 ms); nos ligados (05), 11 ataques em vez de 9. Medido: na subida lenta, as batidas têm
mediana 12 dB; fora delas, até ~6 dB. Os acordes que ainda escapam valem pelo som (ver
[teclado-bateria.md](teclado-bateria.md#guitarra-acordes-chordspy-guitarchord_presence)).

Observações para depois: as notas saem sistematicamente +5 a +12 cents no ataque (palhetada forte;
normal) e até +40 cents nas casas altas das cordas graves e nos ligados com força — perto da
tolerância de 50 cents. Ruídos sem altura ("?") aparecem ao mexer a mão; não pontuam.

## Etapa 2a — tablatura na tela

As 6 cordas na horizontal (1ª, Mi agudo, em cima, como na tablatura escrita) e cada nota sobre a
sua corda: barra com a duração e um círculo com o **número da casa** no início. **Cada corda tem
uma cor** (6 Mi vermelho, 5 Lá amarelo, 4 Ré azul, 3 Sol laranja, 2 Si verde, 1 Mi roxo) usada na
linha, no selo com o número/nome à esquerda, nas notas e na posição escrita no painel; a corda da
nota atual/próxima fica acesa. Depois de tocada, a barra se pinta de verde/laranja e o círculo
ganha um anel com o resultado; na linha do "agora", um anel na corda da nota esperada mostra se
o que soa está afinado com ela. `T` alterna com o piano-roll.

Corda e casa vêm de `assign_frets` (programação dinâmica): a mão fica numa caixa de 4 casas;
notas dentro dela são de graça, sair custa um deslocamento (mais barato depois de pausa); corda
solta não move a mão; casas baixas preferidas e, acima da 12ª, cordas agudas. Na demo, tudo
cai na 1ª posição (escala de Dó: 5/3, 4/0, 4/2, 4/3, 3/0, 3/2, 2/0, 2/1). Notas que já trazem
corda/casa (`Note.string`, `Note.fret`) são respeitadas — é por aí que entram MusicXML e Guitar
Pro na etapa 2b.

## Etapa 2b — Guitar Pro

`importers/guitarpro.py`. O tipo é decidido pelo conteúdo: `PK` = GP7/8 (zip com
`Content/score.gpif`), `BCFZ`/`BCFS` = GP6 (contêiner próprio: LZ77 em bits + sistema de arquivos
em setores de 4 KiB; leitor escrito a partir da descrição do alphaTab), senão GP3–5 pela
PyGuitarPro. Um dos arquivos de teste era um ".gp5" que na verdade é GP6.

Tudo passa por uma representação intermediária (compassos com ritornelo/casas, andamentos em
semínimas, eventos de nota) e uma rotina única monta a linha do tempo: desdobra as repetições,
integra o mapa de andamento e converte para segundos. Detalhes:

- **Trilhas**: bateria ignorada; tipo pela afinação e pelo timbre (corda mais grave abaixo do Dó2
  → baixo; timbre de guitarra ou de baixo numa afinação de guitarra → guitarra — há guitarras
  gravadas com som de baixo fretless; teclados escritos em "tablatura" padrão → outro).
- **GPIF**: corda 0 = a mais grave (invertida para o nosso 1 = Mi agudo); afinação em
  `Property[@name='Tuning']/Pitches` (grave → aguda); andamento `"100 2"` = 100 semínimas por
  minuto (o 2º número é a unidade); `Position` da automação é fração do compasso.
- **Técnicas**: hammer/pull (GP5: `effect.hammer` na nota de origem; GPIF: `HopoDestination` na
  de chegada) e slide ligado → `Note.legato` (vale cheio sem palhetada); bend → `Note.bend` em
  semitons (aceita da partida até a chegada); nota abafada (x) não vira nota; ligadura soma a
  duração; enfeites (grace) ignorados.
- **Acordes**: todas as notas aparecem; só a mais aguda é avaliada (`Note.scored`), a palhetada
  vale para todas e a cor do resultado também.
- **Banda sintetizada**: as outras trilhas viram uma faixa de acompanhamento (tecla `B`), com
  síntese leve por tabela de um ciclo (6 harmônicos com decaimento) — a música inteira em ~2,5 s.

Arquivos testados: Heart — *Alone* (GP4, 7 trilhas, sem repetições) e Scorpions — *Still Loving
You* (GP6, 5 trilhas, 2 ritornelos com casas de 1ª/2ª vez, 4 mudanças de andamento). Os testes
automáticos geram os próprios arquivos (GP5 pela PyGuitarPro, GP7 em zip, GP6 com um compressor
"só literais"), sem músicas de terceiros.

## Etapa 2c — sincronizar com as faixas do Moises

`openjam/sincronia.py` + a ferramenta [`ferramentas/sincronizar.py`](../ferramentas/README.md)
(fora do app). O resultado vai para o `openjam.toml` do zip/pasta das faixas:

```toml
partitura = "musica.gp5"
[sincronia]
pontos = [[0.0, 5.30], [0.6667, 6.008], ...]   # tempo na partitura → tempo na gravação
```

e `importers/stems.py` aplica o mapa (`model.TimeMap.apply`) nas notas, tempos/compassos e
cifras. Entre os pontos o mapa é linear; fora deles segue a inclinação da ponta.

Como o mapa é achado:

- **Grade**: os tempos da partitura (do arquivo) × os da gravação — da faixa de metrônomo do
  Moises, se houver (exatos), senão detectados na bateria (`rhythm.py`). Grade com o dobro da
  outra (andamento lido em dobro) → a mais larga é subdividida.
- **Encaixe tempo a tempo**: em cada tempo, croma (12 classes de altura, com o 3º harmônico
  na partitura) e "há som" (0–1), comparando **cada trilha com a faixa do mesmo instrumento**
  (guitarra × Guitarras, baixo × Baixo, voz × Voz; o resto × Outros). Custo =
  `som·som·(1 − cos) + |som − som|`, média dos grupos. DTW com início/fim livres na gravação;
  passos fora da diagonal pagam só uma penalidade fixa (0,3) — assim um trecho a mais de um
  dos lados é **pulado** em vez de casado à força. Casamentos soltos (< 3 tempos ou < 1,5 s
  seguidos) e tempos sem nota na partitura não viram ponto; onde o mapa salta, as notas do
  meio seguem o trecho seguinte e o salto é avisado ("a gravação tem 21 s a mais depois do
  compasso 32").
- **Ajuste fino**: janelas de 16 s comparam os ataques esperados com o fluxo espectral das
  faixas (±80 ms, passo 5 ms) — corrige o atraso da detecção de tempos e o quanto a banda
  toca na frente/atrás do tempo. Pico do fluxo ≈ 16 ms antes do ataque (medido).
- Sem grade nenhuma: o mesmo encaixe em quadros de 0,1 s (reserva; ~25 ms de erro mediano).

Precisão com faixas sintéticas (intro de 5,3 s, andamento oscilando ±0,4 s, ±10 ms de
imprecisão humana — `tests/test_sincronia.py`): com metrônomo, erro mediano < 1 ms e máximo
2 ms; só com a bateria, mediano ~6 ms e p95 ~18 ms; com um solo de 21 s que só existe na
gravação, máximo 42 ms. A letra `.lrc` usa o `lyrics_align` (frases e notas da faixa de voz)
procurando em ±60 s, e o deslocamento vai para o `[offset:]` do `.lrc` ao lado da música.

Correções na ferramenta: "alfinetes" (tempo na partitura, quanto somar). Um alfinete só =
deslocamento global; entre dois, a correção varia em linha reta; fora deles, constante. Clicar
numa linha de compasso a fixa onde está; arrastar corrige.

Também: as `[[faixa]]` do manifesto podem ter `parte` mesmo sem ser voz — a faixa de guitarra
ligada à trilha de guitarra abaixa quando você toca essa trilha.

## Roteiro de gravações (sua guitarra, canal 1)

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
