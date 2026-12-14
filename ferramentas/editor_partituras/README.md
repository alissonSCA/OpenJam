# Editor de partituras do professor

Para o professor escrever as músicas e os exercícios que os alunos vão tocar no OpenJam, com
**voz, guitarra, baixo, teclado e bateria**. Ele abre no navegador, mas roda inteiro no seu
computador: nenhum arquivo vai para a internet.

```bash
python ferramentas/editor_partituras.py                     # música nova
python ferramentas/editor_partituras.py exercicio.musicxml  # continuar uma partitura
python ferramentas/editor_partituras.py "Musica - faixas.zip"   # escrever por cima das faixas do Moises
```

Rode da raiz do repositório (a mesma instalação do OpenJam serve; não precisa de nada a mais).
O navegador abre sozinho em `http://127.0.0.1:8765/`; para fechar o editor, `Ctrl+C` no
terminal.

## Por que MusicXML

Os "concorrentes" abertos do Guitar Pro são o **TuxGuitar** (`.tg`), o **Power Tab** (`.ptb`),
o **MuseScore** (`.mscz`), o **alphaTex** (texto do alphaTab) e o **MusicXML**. O editor grava em
**MusicXML** (`.musicxml`) porque:

- é um padrão aberto e documentado (W3C), em texto — dá para versionar no git e ler a diferença;
- o OpenJam **já lia** MusicXML; o importador agora entende também o instrumento de cada parte,
  a tablatura (corda e casa), a afinação, as duas mãos do teclado e as peças da bateria;
- **abre no MuseScore, no TuxGuitar e no próprio Guitar Pro** (Arquivo → Importar): o professor
  pode dar o acabamento em outro programa e voltar;
- guarda tudo o que um exercício precisa: letra por sílaba, tablatura, bateria, andamento,
  fórmula de compasso.

Os outros perdem em algum ponto: TuxGuitar e Power Tab são binários e pouco usados fora deles
mesmos; o `.mscz` do MuseScore muda a cada versão; o alphaTex é ótimo para digitar à mão, mas
quase nenhum programa abre.

## A tela

![editor](../../exemplos/preview_editor_partituras.png)

- **No alto**: abrir/salvar, título, artista, andamento (♩ por minuto), compasso (2/4, 3/4, 4/4,
  5/4, 6/8, 12/8), quantos compassos, **▶ Tocar** (`Espaço`), metrônomo e **Testar no OpenJam**.
- **À esquerda**: as trilhas (clique para editar; 🔊 liga/desliga no ▶ Tocar), os botões para
  adicionar uma trilha, as propriedades da trilha escolhida, a letra e as faixas gravadas.
- **No meio**: a trilha escolhida, no jeito de cada instrumento:

| Trilha | Como aparece | Como escrever |
|---|---|---|
| 🎤 **Voz** | piano-roll (uma linha por nota) | clique põe a nota; arraste para alongar; **duplo clique** escreve a sílaba |
| 🎸 **Guitarra / Baixo** | tablatura (uma linha por corda) | clique na corda e **digite a casa** (0–24) |
| 🎹 **Teclado** | piano-roll | clique põe a nota; notas na mesma coluna = acorde |
| 🥁 **Bateria** | uma linha por peça (como a tela de bateria do OpenJam) | clique na linha da peça |

- **Figura** (semibreve … semicolcheia, tercina): é ao mesmo tempo o tamanho da nota nova e o
  passo da grade. Para escrever colcheias, escolha "colcheia" e vá clicando.

## Passo a passo: um exercício do zero

1. **Novo**. Dê o título, o andamento e o compasso.
2. Escolha (ou adicione) a trilha. Ex.: **+ Guitarra**.
3. Escolha a **figura** e clique onde a nota começa.
   - Guitarra/baixo: clique na corda e digite o número da casa (`1` `2` = casa 12). `↑` `↓`
     mudam a casa. A afinação fica nas propriedades da trilha (padrão, Drop D, meio tom abaixo,
     7 cordas; baixo de 4 ou 5 cordas).
   - Voz/teclado: a altura é a linha em que você clica (o nome aparece na margem e no canto
     direito). `↑` `↓` sobem/descem meio tom (`Shift`: uma oitava).
   - Bateria: clique na linha da peça (prato, chimbal, condução, tons, caixa, surdo, bumbo).
4. **Arraste** a nota para mudar de lugar; arraste a **borda direita** para mudar a duração.
5. **Repetir**: selecione as notas de um compasso (`Shift`+arrastar, ou `Ctrl+A` para tudo) e
   aperte `Ctrl+D` — elas são copiadas para o(s) compasso(s) seguinte(s). `Ctrl+C` / `Ctrl+V`
   cola no cursor (clique na régua de números para pôr o cursor).
6. **Espaço** toca tudo (com metrônomo, se ligado). Confira ouvindo.
7. **Salvar** (`Ctrl+S`) grava o `.musicxml`.
8. **Testar no OpenJam** salva e abre a música no OpenJam, já no instrumento e na trilha que
   está na tela — é o jeito mais rápido de ver como o aluno vai ver.

### Letra (voz)

- **Uma sílaba por nota.** Duplo clique na nota (ou `Enter` com ela escolhida) e digite. `Espaço`
  (ou `Tab`) vai para a próxima nota; `-` liga a sílaba com a próxima ("can-" "tar"), e já vai
  para ela. `Shift+Tab` volta.
- **Escrever / colar letra…**: cole o texto inteiro, com as sílabas separadas por hífen
  (`can-tar a mú-si-ca`), e ele é espalhado pelas notas, a partir da nota selecionada.
- **Importar letra .lrc…**: a letra sincronizada (a mesma que o OpenJam usa no karaokê, ou o
  YAML/JSON do LRCLIB). Cada palavra vai para a nota que começa mais perto dela. Se a trilha de
  voz ainda não tem notas, o editor cria uma nota por palavra (em Mi4): é só arrastar cada uma
  para a altura certa.

## Com as faixas do Moises (o jeito mais rápido para uma música inteira)

Abra o **zip** que o Moises exporta (ou uma pasta de faixas) com **Abrir…** ou **Pasta de
faixas…**. Exporte do Moises **com o metrônomo** marcado: é ele que faz a partitura cair no
tempo exato da gravação.

- **A grade vem do metrônomo**: cada clique é um tempo e o clique acentuado é o início do
  compasso. O andamento, o compasso e o número de compassos são preenchidos sozinhos, e mesmo
  que a banda acelere ou freie, as barras acompanham a gravação. Se o compasso 1 ficou no lugar
  errado (contagem antes da música, anacruse), use **◀ ▶** em "Compasso 1 começa no clique".
  Sem metrônomo, a grade é detectada na bateria (aproximada — confira ouvindo).
- **As faixas tocam junto** no ▶ Tocar; cada uma tem liga/desliga e volume. O clique da faixa
  de metrônomo é a caixinha **Metrônomo** do alto.
- **Onda de fundo**: a faixa do mesmo instrumento aparece atrás das notas (dá para escolher
  outra nas propriedades da trilha), para ver onde cada nota começa.
- **Transcrever a voz gravada (rascunho)**: tira as notas da faixa de voz (a mesma análise que o
  OpenJam faz) e põe na trilha de voz, já na grade. É um rascunho — confira ouvindo e corrija.
- **Importar letra .lrc…**: além do que está acima, a letra é **encaixada na faixa de voz**
  automaticamente (o mesmo ajuste do painel de letra do OpenJam e do `sincronizar.py`). O aviso
  diz quanto ela foi deslocada.
- **Salvar** grava a partitura **dentro do pacote** (`partitura.musicxml`), com a
  `[sincronia]` tirada dos cliques no `openjam.toml`. O zip continua sendo **um arquivo só**
  para mandar aos alunos: faixas + partitura + letra. Se o pacote já tinha uma partitura de
  outro programa (Guitar Pro, MIDI), ela abre como ponto de partida e, ao salvar, a do editor
  passa a valer. **Salvar cópia…** grava também um `.musicxml` solto.

Na hora de tocar, o OpenJam abaixa a faixa gravada do instrumento que o aluno está tocando, como
em qualquer pacote de faixas.

## Abrir outras partituras

**Abrir…** aceita também MusicXML de outros programas (`.musicxml`, `.xml`, `.mxl`), Guitar Pro
(`.gp3`–`.gp`) e MIDI. Eles viram o ponto de partida; ao salvar, viram `.musicxml`. O editor usa
um andamento só (o do início da música).

## Atalhos

| Tecla | O quê |
|---|---|
| `Espaço` | tocar / parar |
| clique na régua (números) | põe o cursor (o ▶ Tocar começa dali) |
| `Home` | cursor no começo |
| clique | põe uma nota (bateria: uma batida) |
| arrastar a nota / a borda direita | move / muda a duração |
| `Shift`+clique, `Shift`+arrastar | seleciona várias |
| `Ctrl+A` | seleciona a trilha toda |
| `Del`, `Backspace`, botão direito | apaga |
| `↑` `↓` | meio tom (`Shift`: oitava) · casa na tablatura · peça na bateria |
| `←` `→` | move a seleção um passo da grade (`Shift`: um compasso); sem seleção, move o cursor |
| `0`–`9` | (guitarra/baixo) casa da nota escolhida; dois dígitos seguidos = casa 10–24 |
| `Enter` / duplo clique | (voz) escrever a sílaba |
| `Ctrl+C` `Ctrl+X` `Ctrl+V` | copiar, recortar, colar no cursor |
| `Ctrl+D` | repetir a seleção no(s) compasso(s) seguinte(s) |
| `Ctrl+Z` / `Ctrl+Y` | desfazer / refazer |
| `Ctrl+S` | salvar |
| `Ctrl`+roda do mouse | zoom (ou os botões − +) |
| roda / `Shift`+roda | rolar na vertical / horizontal |

## Usar nas atividades

O `.musicxml` (ou o zip de faixas com a partitura dentro) entra numa atividade como qualquer
música: `tipo = "musica"`, `arquivo = "musicas/exercicio.musicxml"` — veja
[`docs/atividades.md`](../../docs/atividades.md). Para escolher a trilha, use `voz = 2` (a ordem
é a das trilhas do editor, com a bateria por último).

## Problemas comuns

- **"Não consegui abrir a janela de arquivos"**: o editor usa a janela do sistema (zenity,
  kdialog ou tkinter). Instale um deles (`sudo apt install zenity`) ou digite o caminho na
  caixinha que aparece.
- **Sem som no ▶ Tocar**: alguns navegadores só liberam o som depois de um clique na página.
  Clique em qualquer lugar e toque de novo.
- **A porta 8765 está ocupada**: o editor tenta as seguintes sozinho, ou use `--porta 9000`.
- **Não quero que o navegador abra sozinho**: `--sem-navegador` (o endereço aparece no
  terminal).

## Para quem mexe no código

- `openjam/editor_partitura.py` — o projeto (JSON, em ticks: 24 por semínima) ↔ MusicXML,
  abrir/salvar o pacote de faixas, letra, transcrição. Testado em
  `tests/test_editor_partituras.py`.
- `openjam/importers/musicxml.py` — o importador (instrumentos, tablatura, bateria, mãos).
- `ferramentas/editor_partituras.py` — servidor local (biblioteca padrão do Python) e as
  janelas de arquivo do sistema.
- `ferramentas/editor_partituras/` — a página: `index.html`, `editor.css`, `editor.js`
  (desenho em canvas e som pelo Web Audio; sem bibliotecas externas).
