# Teclado, bateria e acordes de guitarra — primeira versão

Três frentes que estavam no roteiro, na mesma ideia do resto do OpenJam: mostrar o que
tocar, na hora certa, junto com a música, e dar uma nota. A leitura do teclado e da bateria
é exata (MIDI); a dos acordes da guitarra é de propósito crua ("verificar, não
transcrever") e fica para calibrar com gravações reais depois, como foi feito com as notas
soltas (etapa 1b de [guitarra.md](guitarra.md)).

```bash
python -m openjam --instrumento teclado --demo           # notas caindo, mão direita/esquerda
python -m openjam --instrumento bateria --demo           # pistas com o ícone de cada peça
python -m openjam --exercicio g-acordes-g-c-d            # acordes: nome + diagrama + nota
python -m openjam musica.mid --instrumento bateria       # a trilha de bateria do MIDI (canal 10)
python -m openjam --portas-midi                          # entradas MIDI encontradas
python -m openjam --instrumento teclado --demo --midi teclado   # força o teclado do computador
```

No menu, **Teclado** e **Bateria** aparecem no `← →`; `F8` abre a tela **Dispositivos MIDI**
(abaixo), onde se escolhe e testa o aparelho. Os pacotes "Exercícios de teclado" e
"Exercícios de bateria" entram pelo `F7` na aba Estudar.

## Entrada MIDI (`midi_in.py`)

- **`pygame.midi`** (PortMidi), que já vem dentro do pygame: nenhuma dependência nova.
  (O `python-rtmidi` não tem wheel para todas as versões de Python e precisa do ALSA para
  compilar — por isso ficou de fora.)
- Cada mensagem chega com o instante do PortMidi (ms); vira `time.perf_counter()` e depois o
  relógio da música: `t = agora_música − (agora − t_evento)`. A posição do áudio já desconta
  a latência da saída, então a latência padrão do MIDI é **0** (`-`/`=` ajustam na música).
- **Sem instrumento ligado, o teclado do computador** faz o papel dele (e serve para testar):
  - teclado: `A W S E D F T G Y H U J K O L P` = Dó … Ré♯ (brancas na linha do meio, pretas na
    de cima), `Z`/`X` descem/sobem uma oitava;
  - bateria: `Z` bumbo · `X` caixa · `C` chimbal · `J` tom 1 · `K` tom 2 · `L` surdo ·
    `U` ataque · `I` condução.
  As letras passam a ser do instrumento: os atalhos de letra do app viram `Ctrl+letra`
  (`Ctrl+G` guia, `Ctrl+B` acompanhamento, `Ctrl+S` som, `Ctrl+H` mão).
- **Som do que você toca** (`S`): ligado no teclado do computador; num instrumento MIDI
  começa desligado (quase todos têm som próprio). Para controladores sem som, `S` liga um
  piano elétrico / a bateria sintetizada do próprio OpenJam.
- **No Linux, também direto pelo ALSA** (`/dev/snd/midiC*D*`, o caminho do `amidi`): o
  PortMidi não listou uma bateria AROMA DDRUM que o sistema via (`aconnect -l`). Aparelhos
  assim aparecem como "Nome (hw:0,0)" e são lidos por uma thread (instante = o da leitura);
  e se o PortMidi lista mas não abre, o OpenJam tenta o mesmo aparelho pelo ALSA.
- **Entrada simulada** para testes: `ScriptedInput([(t, nota, força, duração), …])`.

## Tela "Dispositivos MIDI" (`midi_screen.py`)

`F8` no menu (com Teclado ou Bateria) ou `python -m openjam --testar-midi --instrumento bateria`.
À esquerda, os aparelhos encontrados e o teclado do computador; à direita, o teste ao vivo
do aparelho destacado (ele é aberto na hora em que é destacado):

- **Teclado**: o teclado de 88 teclas acende o que você aperta (mais forte = mais claro), com
  os nomes das notas, a força da última, a **extensão** que o seu teclado já mandou (toque a
  tecla mais grave e a mais aguda: o resto fica cinza) e o pedal de sustentação.
- **Bateria**: o kit acende a peça batida; cada batida aparece com a **nota MIDI**, a peça
  reconhecida e a força. Nota sem peça aparece em laranja — e dá para **ensinar**: `A`, bata
  no pad, escolha a peça (`1` bumbo … `9` condução; `4` é chimbal aberto). O mapa fica salvo
  para aquele aparelho (`midi_mapas` no config.json) e vale nas músicas; `DEL` apaga.
- `ENTER` usa o aparelho (fica salvo), `F5` procura de novo (instrumento ligado com o
  programa aberto: o PortMidi só vê aparelhos novos reiniciando), `S` toca o som do OpenJam,
  `TAB` alterna teclado/bateria.

![dispositivos MIDI](../exemplos/preview_midi_bateria.png)

Notas fora do General MIDI que já vêm reconhecidas: 22 e 26 (borda do chimbal) e 58 (aro do
3º tom → surdo), comuns em baterias Roland.

## Pontuação MIDI (`hits.HitScorer`)

A tecla (ou a peça) é exata; a nota de cada nota escrita é só o **tempo**: 1,0 até
±`timing_full`, caindo até 0,5 no limite de `timing_window` — os mesmos números da régua de
exigência da guitarra (Iniciante ±150/250 ms, Intermediário ±80/150, Avançado ±40/120). Cada
nota escrita casa com uma batida (a mais perto, ainda livre); outra tecla/peça não vale, e
batidas a mais aparecem em cinza (não descontam nesta versão). Duração, força e pedal não
contam ainda. A interface é a do `PluckScorer`, então resultado, recordes, exigência e
atividades funcionam sem mudança; o resultado mostra o ataque mediano (adiantado/atrasado)
e quantas notas foram tocadas.

## Teclado (`keyboard.py`, `midi_views.py`)

![teclado](../exemplos/preview_teclado.png)

É a vista "notas caindo" do Yousician (e do Synthesia): barras descem até as teclas, o
comprimento é a duração, **azul = mão esquerda, roxo = mão direita** (as cores do
Yousician), o nome da nota escrito na barra. No teclado embaixo a tecla acende quando deve
ser tocada e, quando você toca, fica **verde** (certa), **cinza** (não estava escrita).

- **Mão**: `Note.hand` (`"D"`/`"E"`) quando o arquivo/exercício diz; senão o nome da trilha
  (`left`, `esquerda`, `LH`…) ou a altura (abaixo do Dó central = esquerda).
- `H` — só a mão direita → só a esquerda → as duas (a outra mão não conta na nota).
- **Músicas**: MIDI (programas General MIDI 0–23 — pianos, elétricos, órgãos — viram
  `teclado`), Guitar Pro (trilhas de teclado), e qualquer melodia da biblioteca. No
  MusicXML o importador ainda guarda só a nota mais aguda de cada acorde (limite conhecido).
- **Exercícios**: cinco dedos (cada mão), acordes de Dó/Fá/Sol (Iniciante); escala de Dó
  com passagem do polegar e arpejos (Intermediário).

## Bateria (`drums.py`, `midi_views.py`)

![bateria](../exemplos/preview_bateria.png)

Pistas **horizontais**, uma por peça, com o **ícone da peça** na ponta esquerda — "metade
Guitar Hero, metade piano-roll", como o Melodics. Horizontal para ficar coerente com a
tablatura e o piano-roll do OpenJam (mesma linha do "agora", mesmo código de rolagem), e com
as pistas **na ordem da partitura de bateria** (ataque, chimbal, condução, tom 1, tom 2,
caixa, surdo, bumbo): a tela já é uma "partitura simplificada", e o caminho para ler
partitura depois fica natural. O **kit inteiro aparece sempre**; as peças que a música não
usa ficam apagadas (na pista e no kit).

**Desenhos**: as peças são desenhadas em SVG pelo próprio OpenJam (`drum_art.py`, sem
direitos de terceiros) e vêm prontas em PNG em `openjam/assets/bateria/` — uma camada por
peça do kit em vista de frente (o painel empilha as camadas e acende só a peça tocada) e um
ícone por peça para as pistas. Para refazer depois de mudar o desenho:
`python -m openjam.drum_art`.

- Dentro de cada batida, a mão: **D**, **E** ou **P** (pé); chimbal aberto é um anel com "o".
- Depois de tocada, a batida se pinta de verde/laranja; **◄ / ►** mostram se foi adiantada ou
  atrasada. Suas batidas aparecem como risquinhos na pista (cinza = peça que não estava escrita).
- Contagem **"1 e 2 e…"** embaixo das pistas; no painel, a peça que você tocou (no tempo /
  N ms adiantado), a próxima e o **kit em vista de frente**, que acende a peça tocada.
- **General MIDI → pista** (`drums.GM`): 35/36 bumbo; 37–40 caixa; 41/43 surdo; 45/47 tom 2;
  48/50 tom 1; 42/44/46 chimbal; 49/52/55/57 ataque; 51/53/59 condução. Notas sem pista
  (percussão latina, efeitos) são ignoradas.
- **Músicas**: o canal 10 do MIDI (antes ignorado) vira a voz "Bateria"; trilhas de bateria
  do Guitar Pro (GP3–5 pela PyGuitarPro; GP6–8 pela articulação/elemento do GPIF — ainda sem
  arquivo real de teste). A voz de bateria fica sempre **no fim da lista** (os índices das
  outras vozes não mudam). Nos outros instrumentos ela fica escondida e entra na banda
  sintetizada; na bateria, as trilhas melódicas viram a banda ("modo sem bateria").
- **Exercícios** (grooves do `backing.py`, com baixo e teclado de fundo e a bateria
  sintetizada desligada): semínimas, rock, balada e **primeiras viradas** com tom 1, tom 2 e
  surdo no fim de cada 4 compassos (Iniciante); pop com prato a cada 4 e virada a cada 8, e
  blues de 12 (Intermediário); funk em semicolcheias (Avançado). A demo também tem viradas.

## Guitarra: acordes (`chords.py`, `guitar.chord_presence`)

![acordes](../exemplos/preview_acordes.png)

A tela continua a de hoje: o acorde é o que o Guitar Pro já entrega, várias notas no mesmo
instante, cada uma na sua corda. Por cima entram o **nome** (em cima da tablatura, como numa
cifra) e, no painel, **"Acorde esperado"** com o **diagrama** — tirado das próprias cordas e
casas da tablatura (`x` não soa, `o` solta, bolinhas com o dedo sugerido). Solos e acordes
convivem na mesma música; nada de modo novo.

**Nome** (`chord_name`): as classes de altura contra moldes (maior, menor, 7, m7, 7M, 6, sus,
add9, dim, m7(♭5), aum, 5), preferindo o baixo como fundamental; baixo diferente vira
inversão (`C/E`).

**Avaliação** — a batida (o `OnsetTracker` de sempre; o acorde inteiro é um ataque só) e,
logo depois dela, a **energia nova** do espectro (agora − antes da batida, como no
`verify_expected`):

1. cada nota esperada (a altura exata vem da tablatura) "está lá" se boa parte da energia
   dela nos 4 primeiros harmônicos é nova e se ela não é desprezível perto da mais forte; o
   baixo pesa o dobro;
2. um croma da energia nova (fundamental + oitava de cada nota) é comparado (cosseno) com o
   molde do acorde esperado e com os 24 maiores/menores; se algum combina bem melhor, a
   presença cai (tocou C no lugar de Am);
3. só conta de ~0,1 s depois da batida em diante (antes disso o quadro de 4096 amostras
   ainda tem o clique da palheta e o acorde anterior); vale a **mediana** dos quadros;
4. nota do acorde = presença ÷ 0,6 (60% já é nota cheia) × tempo da batida
   (`PluckScorer.score_chords`). Cada nota da tablatura fica verde (soou) ou laranja (não soou);
5. **sem palhetada detectada, vale pelo som** (`chord_by_sound`): a mesma conferência, com o
   espectro de 0,15 s antes da hora escrita como "antes" e os quadros de ~0,1 a ~0,45 s
   depois dela. O acorde novo é energia nova mesmo que o detector de batidas o perca; o
   acorde anterior deixado soando não é (só decai) e não conta. Nota = presença ÷ 0,6 ×
   `chord_sound_credit` (1,0: não se sabe a hora da batida). Só vale quando nenhuma
   palhetada caiu na janela da nota — havendo, conta a palhetada (com o tempo dela).

Com acordes sintetizados (`tests/test_teclado_bateria.py`): os 8 acordes abertos certos dão
nota cheia (também com batida espalhada de 35 ms e o acorde anterior soando); 16 trocas
erradas dão média ~0,15 — erros que sobram: Em × E e C × Em (diferem numa nota só); sem
batida, 0. Sem nenhuma palhetada detectada (detector desligado no teste), pelo som: certos
cheios, errados ~0,15.

**Com guitarra de verdade** (dez/2026, `ferramentas/testar_acordes.py`, DI na HD-II):

- a leitura "aleatória" era a **entrada saturando** (pico −0,7 dBFS, lado negativo cortado):
  a saturação inventa notas (Fá, Fá♯, Dó num Em). Com ganho certo, 31 batidas (Am e A
  certos; G, Em, E, D e A/Am no lugar): **certos 100%, errados 0%**, fortes e fracas — por
  isso o acorde voltou a valer pela leitura. Pelo som só, sem palhetadas: 30 de 31 iguais,
  também com a batida 50–100 ms adiantada ou atrasada;
- caso apertado: **Am × A** (só o Dó/Dó♯): o A errado ficou com razão 0,82–0,83 (corte
  0,85); um Am certo caiu a 0,92;
- o ✓ por corda quase não informa (≈98% ✓ mesmo com o acorde errado: os harmônicos de uma
  corda cobrem as notas das outras); quem separa os acordes é o castigo do croma.

**Exercícios** (pacote de guitarra): Em–Am e G–C–D em mínimas (Iniciante); E–A–D em
semínimas e o blues de 12 com A7/D7/E7 (Intermediário).

## Para depois

Modo espera no teclado; dinâmica (acentos, notas-fantasma) e chimbal aberto/fechado
separados na bateria; teclado e bateria pelo microfone; acordes do MusicXML no teclado;
acordes: medir os pares parecidos (E × Em, C × Am, G × D) e as sétimas, refazer o verde/laranja
por corda (hoje sai quase sempre verde; a leitura experimental da bancada é candidata);
ritmo de batida (etapa 4 da guitarra);
cifras em texto (ChordPro / estilo Cifra Club).
