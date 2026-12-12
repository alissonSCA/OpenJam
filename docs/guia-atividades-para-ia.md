# Guia para gerar atividades do OpenJam com uma IA

**Para o professor:** anexe este arquivo numa conversa com um assistente de IA (Claude, ChatGPT,
Gemini…) e descreva no prompt **só a parte musical**: para qual instrumento (ou instrumentos), o
que o aluno deve estudar, em que ordem, o nível, o andamento, os acordes. A IA devolve o
`atividade.toml` pronto.

Depois:

1. crie uma pasta (ex.: `semana4/`) e salve nela o texto como `atividade.toml`;
2. coloque na pasta os arquivos que a IA listar (PDFs, partituras do MuseScore/Guitar Pro/MIDI),
   com os nomes indicados;
3. rode `python -m openjam --empacotar-atividade semana4`. O OpenJam gera cada exercício de
   verdade e aponta qualquer erro (cole a mensagem de erro de volta na conversa com a IA para ela
   corrigir);
4. mande o `.zip` gerado aos alunos.

**Instrumentos:** `voz` (canto), `guitarra`, `baixo`, `teclado` e `bateria`. Uma atividade pode
ser de um instrumento só, de vários, ou da turma inteira (`"todos"`). Dentro dela, cada item pode
ser de um instrumento, de vários ou de todos — ideal para **teoria musical** (ritmo, intervalos,
escalas, arpejos), que cada aluno faz no instrumento que estuda.

Exemplos de prompt:

> Usando o guia anexo, crie a atividade "Semana 4 — blues" para guitarra, prazo 18/12. Comece
> com um texto pedindo para afinar. Depois o vídeo https://youtu.be/XXXX. Depois a escala blues de
> Lá do OpenJam a 75 bpm. Depois um exercício novo: pentatônica menor de Mi na casa 12, em grupos
> de 3, colcheias, 85 bpm, sobre um blues em Mi (E7 A7 B7, 12 compassos), meta 75. Por último, a
> partitura `turnaround.gp` (trilha 2) a 70% da velocidade. Inclua o PDF `apostila_blues.pdf`.

> Usando o guia anexo, crie "Teoria — semana 5" para a turma toda (canto, guitarra, baixo,
> teclado e bateria). PDF `intervalos.pdf`; um exercício de ritmo com semínimas, colcheias e uma
> pausa, 80 bpm, sobre C G Am F; e terças na escala de Dó maior para quem toca instrumento de
> notas. Para fechar, a música `banda.gp`: guitarra na trilha 1, baixo na 2, teclado na 3,
> bateria na 4.

---

## Instruções para a IA

Você vai escrever um arquivo **`atividade.toml`** (formato TOML) para o OpenJam, um programa de
estudo de música. O professor descreve o conteúdo musical; você traduz para o formato abaixo.

### Regras de saída

1. Responda com **um único bloco de código TOML** contendo o arquivo completo. Fora do bloco,
   no máximo: a lista de arquivos que o professor precisa colocar na pasta (caminho exato) e as
   suposições que você fez.
2. Use **apenas** os campos descritos aqui. Campo desconhecido é ignorado; campo com valor errado
   faz o pacote ser recusado.
3. Textos (títulos, dicas, objetivo) em português, curtos e diretos, falando com o aluno. Num item
   de vários instrumentos, escreva textos que sirvam para todos ("toque" ou "cante", não
   "palhete").
4. Os itens aparecem para o aluno **na ordem do arquivo**. Respeite a ordem pedida.
5. Se o professor pedir algo que o formato não suporta (ex.: acorde com nona, compasso 3/4,
   afinação diferente), **não invente**: aproxime com o que existe e diga na lista de suposições.
6. **Confira a música**: cada casa de uma forma tem de cair numa nota da escala pedida (use as
   tabelas do braço abaixo); a tônica tem de estar entre as notas; os acordes têm de estar na
   sintaxe aceita; cada linha de um padrão de bateria tem o mesmo tamanho. Prefira errar para o
   lado simples a inventar uma digitação estranha.
7. **Escolha o tipo de exercício pelo instrumento** (tabela abaixo). Se o professor pedir um
   conteúdo de teoria para vários instrumentos, use `ritmo` (serve a todos) ou `graus` (serve a
   todos menos a bateria) — **não** use `forma`, `notas` nem `padrao`, que são de um instrumento só.
8. Se o professor não disser, use: `meta = 70`, `figura = "seminima"`, `nivel = "intermediario"`,
   sem `exigencia`, e o `estilo` padrão do instrumento: `"rock"` (guitarra, baixo, bateria),
   `"pop"` (teclado), `"piano"` (canto e itens de vários instrumentos com `graus`).

### Instrumentos e o que cada tipo de exercício aceita

| exercício | identificado por | voz | guitarra | baixo | teclado | bateria |
|---|---|---|---|---|---|---|
| pronto do OpenJam | `id` | ✔ (`v-…`) | ✔ (`g-…`) | — | — | — |
| forma ou riff no braço | `forma` ou `notas` | — | ✔ | ✔ | — | — |
| melodia por graus (escala, intervalo, arpejo, vocalise) | `graus` ou `semitons` | ✔ | ✔ | ✔ | ✔ | — |
| acordes no teclado | `tocar = "acordes"` | — | — | — | ✔ | — |
| padrão de bateria | `padrao` | — | — | — | — | ✔ |
| ritmo (só o tempo conta) | `ritmo` | ✔ | ✔ | ✔ | ✔ | ✔ |
| música/partitura | `tipo = "musica"` | ✔ | ✔ | ✔ | ✔ | ✔ |

`texto`, `video` e `pdf` valem para qualquer instrumento.

### Cabeçalho (início do arquivo)

```toml
titulo = "Semana 4 — blues"     # obrigatório
professor = "Nome"              # opcional
instrumento = "guitarra"        # padrão dos itens: um nome, uma lista ou "todos" (ver abaixo)
prazo = 2026-12-18              # opcional; data TOML sem aspas, AAAA-MM-DD
descricao = "Texto curto para o aluno."   # opcional
meta = 70                       # opcional; nota 0–100 para concluir cada exercício/música
# exigencia = "intermediario"   # opcional; SÓ se o professor pedir para fixar a régua da pontuação
```

Depois vêm os itens, cada um começando com `[[item]]`.

### O campo `instrumento` (cabeçalho e itens)

| valor | significa |
|---|---|
| `"voz"` `"guitarra"` `"baixo"` `"teclado"` `"bateria"` | um instrumento |
| `["guitarra", "baixo"]` | esses instrumentos |
| `"todos"` | todos os instrumentos **que conseguem fazer aquele item** (num `graus`, todos menos a bateria; num `ritmo`, `texto`, `pdf`, `video` ou `musica`, os cinco) |

- O do cabeçalho é o padrão; um item pode trocar com o seu próprio `instrumento`.
- A atividade aparece na aba Estudar de cada instrumento que tiver pelo menos um item; dentro
  dela, o aluno vê só os itens do instrumento que escolheu.
- Um item de vários instrumentos é feito **com o instrumento que o aluno escolheu** no menu. Os
  recordes são separados por instrumento.
- Se o cabeçalho for uma lista ou `"todos"`, todo item de `forma`/`notas`, `padrao`, `tocar` ou
  `id` precisa do **seu** `instrumento` (um só).
- Listar num item um instrumento que não consegue fazê-lo (ex.: `graus` com `"bateria"`) é erro.

### Campos comuns aos itens jogáveis (exercício e música)

| campo | valores | quando usar |
|---|---|---|
| `titulo` | texto | sempre que ajudar o aluno |
| `meta` | inteiro 0–100 | se o professor der uma nota para este item |
| `exigencia` | `"iniciante"` `"intermediario"` `"avancado"` | só se pedido: fixa a régua da pontuação (tolerância de afinação/tempo) |
| `instrumento` | ver acima | se diferente do cabeçalho |
| `concluir` | `"qualquer"` (padrão) `"todos"` | só em itens de vários instrumentos: `"todos"` exige a meta em cada instrumento listado (para quem estuda mais de um) |

> **Nível × exigência:** `nivel` (só em exercício novo) é a etiqueta de dificuldade do conteúdo.
> `exigencia` é quão rígida é a correção. São independentes.

### Tipo `texto`

```toml
[[item]]
tipo = "texto"
texto = "Afine o instrumento e aqueça 5 minutos."
```

### Tipo `video`

```toml
[[item]]
tipo = "video"
titulo = "Técnica de palhetada"
url = "https://www.youtube.com/watch?v=..."     # tem de começar com https://
```

Use só links que o professor forneceu. Se ele não deu link, use uma busca do YouTube
(`https://www.youtube.com/results?search_query=palavras+chave`) e avise nas suposições.

### Tipo `pdf`

```toml
[[item]]
tipo = "pdf"
titulo = "Apostila — capítulo 2"
arquivo = "material/apostila.pdf"   # caminho relativo dentro da pasta; termina em .pdf
```

### Tipo `exercicio` — exercício pronto do OpenJam

```toml
[[item]]
tipo = "exercicio"
id = "g-blues-la"
bpm = 75          # opcional (30–260); senão o andamento original
duracao = 60      # opcional, segundos (15–600); padrão ~90
meta = 75
```

Cada `id` é de um instrumento só: `v-` voz, `g-` guitarra, `b-` baixo, `t-` teclado, `d-`
bateria. As tabelas abaixo trazem os exercícios conhecidos quando este guia foi escrito; o OpenJam
pode ter outros (o professor vê a lista com `python -m openjam --exercicios`). Se o professor
citar um `id` que não está aqui, use-o como ele escreveu. Para um instrumento sem exercício
pronto que sirva, descreva um exercício novo.

**Guitarra**

| id | nível | exercício | bpm |
|---|---|---|---|
| `g-penta-mi` | iniciante | Pentatônica menor de Mi, posição aberta, semínimas, rock Em–D–C | 70 |
| `g-penta-la` | iniciante | Pentatônica menor de Lá, forma 1 na casa 5, rock Am–G–F | 80 |
| `g-maior-sol` | iniciante | Escala maior de Sol aberta, duas oitavas, pop | 85 |
| `g-penta-la-dupla` | iniciante | Pentatônica de Lá, cada nota 2× em colcheias (palhetada alternada) | 70 |
| `g-penta-la-3` | intermediário | Pentatônica de Lá em grupos de 3, colcheias | 90 |
| `g-blues-la` | intermediário | Escala blues de Lá, blues de 12 compassos A7–D7–E7 | 90 |
| `g-menor-la` | intermediário | Menor natural (eólio) de Lá na casa 5, balada | 85 |
| `g-dorico-mi` | intermediário | Dórico de Mi aberto, funk Em7–A7 | 95 |
| `g-penta-la-4` | avançado | Pentatônica de Lá em grupos de 4, semicolcheias | 80 |
| `g-maior-sol-3npc` | avançado | Maior de Sol, 3 notas por corda, tercinas | 90 |
| `g-arpejos` | avançado | Arpejos Am–G–F–E que seguem os acordes, colcheias | 90 |
| `g-harmonica-la` | avançado | Menor harmônica de Lá, semicolcheias, Am–Dm–E7 | 75 |

**Canto**

| id | nível | exercício | bpm |
|---|---|---|---|
| `v-notas-longas` | iniciante | Dó Ré Mi Fá Sol, 3 tempos cada, com respiração | 72 |
| `v-cinco-notas` | iniciante | 1-2-3-4-5-4-3-2-1, sobe e desce meio tom | 90 |
| `v-tercas` | iniciante | Terças (Dó-Mi, Ré-Fá…) subindo e descendo | 80 |
| `v-arpejo` | intermediário | Arpejo maior 1-3-5-8-5-3-1 | 100 |
| `v-escala-maior` | intermediário | Escala maior de uma oitava | 90 |
| `v-quintas-oitavas` | intermediário | Saltos 1-5-1-8-1 | 84 |
| `v-menor` | intermediário | Escala menor natural de uma oitava | 84 |
| `v-nove-notas` | avançado | 1 a 9 e de volta em colcheias (agilidade) | 100 |
| `v-oitava-desce` | avançado | Salto de oitava e descida da escala | 96 |
| `v-cromatica` | avançado | Cromática até a 5ª justa | 72 |

Se o pedido bate com um destes **e** é para esse instrumento só, **use o `id`** (com `bpm` se o
andamento for outro). Se o mesmo conteúdo for para vários instrumentos (ex.: "terças para a
turma toda"), descreva-o com `graus` em vez de usar o `id` do canto.

### Campos comuns aos exercícios novos

O OpenJam gera o exercício e o repete até a `duracao`, sobre um acompanhamento sintetizado
(bateria, baixo e teclado — **a parte do instrumento do aluno fica de fora**), com 1 compasso de
contagem, em 4/4.

| campo | valores | padrão |
|---|---|---|
| `titulo` | texto | — |
| `nivel` | `iniciante` `intermediario` `avancado` | `intermediario` |
| `acordes` | lista de cifras, uma por compasso, repetida em ciclo | acorde da tônica (ou só metrônomo, na bateria e no ritmo) |
| `estilo` | `rock` `pop` `balada` `blues` `funk` `piano` | o do instrumento (regra 8) |
| `bpm` | 30–260 | 80 |
| `duracao` | segundos, 15–600 | ~90 |
| `objetivo` | uma frase dizendo o que se treina | — |
| `dicas` | lista de frases curtas | — |

### Exercício novo — forma ou riff no braço (guitarra e baixo)

O OpenJam toca a forma **subindo e descendo** (ou em grupos), repetindo até a duração.

```toml
[[item]]
tipo = "exercicio"
instrumento = "guitarra"           # ou "baixo"
titulo = "Pentatônica de Ré na casa 10"
nivel = "intermediario"
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"                      # obrigatório na prática; tem de estar entre as notas da forma
acordes = ["Dm", "C", "Bb", "C"]
estilo = "rock"
bpm = 80
figura = "colcheia"                # semibreve | minima | seminima | colcheia | tercina | semicolcheia
grupos = 0                         # 0 = sobe e desce; 3 = 1-2-3, 2-3-4…; 4 = grupos de 4 (2–8)
repetir = 1                        # 2 = cada nota tocada duas vezes (1–8)
compassos = 1                      # 12 = fecha em múltiplos de 12 compassos (blues); 1–32
duracao = 90
objetivo = "Uma frase dizendo o que se treina."
dicas = ["Dica curta 1", "Dica curta 2"]
```

Regras da `forma`:

- É `{ corda = [casas] }`, casas de 0 (solta) a 24. Escreva da corda mais grave para a mais aguda.
- **Guitarra:** corda 6 = Mi grave (a mais grossa), corda 1 = Mi agudo.
- **Baixo:** corda 4 = Mi grave, corda 1 = Sol. Corda 5 = Si grave, só no baixo de 5 cordas: se
  usar, ponha `cordas = 5` no item. Prefira formas de até 4 casas (a mão do baixo abre menos) e
  andamentos e figuras mais calmos (colcheias no máximo, salvo pedido).
- O programa ordena as notas pela altura sozinho; a forma precisa de pelo menos 3 notas.
- Cada casa tem de ser uma nota da escala pedida — confira nas tabelas abaixo. Mantenha a mão numa
  região de 4–5 casas (a "posição"), a não ser que o professor peça 3 notas por corda ou mudança de
  posição.
- Com `grupos`, o número tem de ser menor que o total de notas da forma.
- A tônica aparece em destaque (nota dourada, vale o dobro) e o painel mostra o desenho no braço.

**Riff ou sequência fixa** (no lugar de `forma`): `notas = [[corda, casa], [corda, casa], …]`,
tocada exatamente nessa ordem, todas com a mesma `figura`, repetida até a `duracao`. Ritmos
diferentes por nota **não** são suportados aqui — para isso, use uma partitura (tipo `musica`).

```toml
[[item]]
tipo = "exercicio"
instrumento = "baixo"
titulo = "Tônica, quinta e oitava"
nivel = "iniciante"
notas = [[4, 3], [3, 5], [2, 5], [3, 5], [3, 3], [2, 5], [1, 5], [2, 5]]   # Sol Ré Sol Ré | Dó Sol Dó Sol
tonica = "Sol"
acordes = ["G", "C"]
bpm = 80
figura = "seminima"
```

### Exercício novo — melodia por graus (canto, guitarra, baixo, teclado)

É o exercício de **teoria** por excelência: escalas, intervalos, arpejos, vocalises. O desenho é
escrito em graus da escala e tocado (ou cantado) em uma ou várias tonalidades, com o acorde de
cada tonalidade no acompanhamento. Na guitarra e no baixo, corda e casa são escolhidas
automaticamente (a mão anda o mínimo).

```toml
[[item]]
tipo = "exercicio"
instrumento = "todos"                  # aqui: voz, guitarra, baixo e teclado
titulo = "Arpejo menor"
nivel = "iniciante"
graus = [1, 3, 5, 8, 5, 3, 1]          # graus da escala: 1 = tônica, 8 = oitava, 9 = nona; 0 = pausa
duracoes = [1, 1, 1, 1, 1, 1, 2]       # em tempos (1 = semínima, 0.5 = colcheia); MESMO tamanho de graus
escala = "menor"                       # maior | menor | menor-harmonica | dorico | mixolidio
inicio = "Lá"                          # tônica da 1ª tonalidade; com oitava (Lá3) só para um instrumento
tonalidades = "sobe-desce-meio-tom"    # | "sobe-desce-tom" | "fixa" | lista de semitons, ex. [0, 2, 4]
ate = 4                                # até quantos semitons acima (nos modos sobe-desce); padrão 4
pausa = 2                              # tempos de respiração/descanso entre tonalidades (opcional)
bpm = 90
```

- Graus de 1 a 15; escreva `0` para pausa (com a duração da pausa em `duracoes`). Em vez de
  `duracoes`, `figura = "colcheia"` deixa todas as notas iguais.
- Para desenhos cromáticos, troque `graus` por `semitons = [0, 1, 2, 3, 4, 3, 2, 1, 0]`
  (distância em semitons da tônica).
- **`inicio` e a oitava.** Sem oitava (`"Lá"`), cada instrumento toca na sua região: voz perto do
  Dó4 (o aluno transpõe para a sua tessitura), guitarra na 3ª oitava, baixo na 2ª (tônica entre
  Mi1 e Sol2), teclado na 4ª. **Em itens de vários instrumentos, escreva `inicio` sem oitava.**
  Com oitava (`"Lá3"`, Dó4 = dó central), vale só para um instrumento: voz entre Mi2 e Dó6;
  guitarra entre Mi2 e Mi5; baixo entre Mi1 (Si0 com 5 cordas) e Sol3; teclado entre Dó2 e Dó7.
  Padrão: Dó.
- Cada tonalidade ocupa um número inteiro de compassos (o resto vira pausa automaticamente).
- **Teclado:** `mao = "direita"` (padrão), `"esquerda"` (uma oitava abaixo) ou `"ambas"` (as
  duas mãos em oitavas). Só vale quando `instrumento` inclui o teclado; nos outros é ignorado.

### Exercício novo — acordes no teclado

O aluno toca os acordes de `acordes`, um por compasso, no ritmo da `figura`. Vale qualquer
inversão e qualquer oitava; conta se todas as notas do acorde forem tocadas juntas.

```toml
[[item]]
tipo = "exercicio"
instrumento = "teclado"
titulo = "I–VI–IV–V em Dó"
nivel = "iniciante"
tocar = "acordes"
acordes = ["C", "Am", "F", "G"]
figura = "minima"                      # cada acorde tocado em mínimas (2 por compasso)
estilo = "pop"
bpm = 80
dicas = ["Procure a inversão mais próxima do acorde anterior"]
```

### Exercício novo — padrão de bateria

Uma grade por peça: cada caractere é um passo; `x` = toque, `X` = toque acentuado (vale o dobro,
como a nota dourada), `.` = nada. Espaços e `|` são ignorados (use para separar tempos e
compassos). O acompanhamento (baixo e teclado) segue `acordes`; sem `acordes`, só o metrônomo.

```toml
[[item]]
tipo = "exercicio"
instrumento = "bateria"
titulo = "Rock básico com colcheias no chimbal"
nivel = "iniciante"
subdivisao = 8                         # passos por compasso: 4 (semínimas), 8 (colcheias), 12 (tercinas), 16 (semicolcheias)
padrao = { chimbal = "x.x.x.x.", caixa = "..X...X.", bumbo = "x...x..." }
acordes = ["A", "D", "E", "D"]
estilo = "rock"
bpm = 90
```

- Peças: `bumbo`, `caixa`, `chimbal` (fechado), `chimbal-aberto`, `chimbal-pe`, `prato`
  (ataque), `conducao`, `tom1`, `tom2`, `surdo`.
- Todas as linhas têm **o mesmo número de passos**, múltiplo de `subdivisao` (1 compasso = 
  `subdivisao` passos; 2 compassos = o dobro…). O padrão se repete até a `duracao`.
- Para uma virada no fim de um ciclo, escreva mais compassos no padrão (ex.: 3 compassos de groove
  e 1 de virada nos tons).
- Prefira padrões que uma pessoa toca com 2 mãos e 2 pés: no máximo 2 peças de mão no mesmo passo
  (chimbal/condução/prato/caixa/tons).

### Exercício novo — ritmo (todos os instrumentos)

Só o **tempo** dos ataques conta; a altura não. Serve para teoria de ritmo com a turma toda: o
cantor canta qualquer nota (ou sílaba "tá"), guitarra e baixo tocam qualquer nota (de
preferência uma corda solta abafada), o teclado qualquer tecla, a bateria qualquer peça.

```toml
[[item]]
tipo = "exercicio"
instrumento = "todos"
titulo = "Semínimas, colcheias e pausa"
nivel = "iniciante"
ritmo = [1, 1, 0.5, 0.5, 1,   1, -1, 0.5, 0.5, 1]   # em tempos; NEGATIVO = pausa
acordes = ["C", "G", "Am", "F"]
estilo = "pop"
bpm = 80
```

- Cada valor é a duração em tempos (1 = semínima, 0.5 = colcheia, 0.25 = semicolcheia, 2 =
  mínima, 1/3 ≈ `0.333` = tercina, só em grupos de 3); valor negativo é pausa da mesma duração.
- A soma dos valores (sem o sinal) tem de ser **múltiplo de 4** (compassos inteiros de 4/4). A
  figura rítmica se repete até a `duracao`.
- Opcional: `nota = "Lá"` faz os instrumentos de notas tocarem essa nota (aí a altura também
  conta); `peca = "caixa"` fixa a peça da bateria.

### Tipo `musica` — partitura ou gravação

```toml
[[item]]
tipo = "musica"
titulo = "Turnaround em Mi"
arquivo = "musicas/turnaround.gp"   # .gp .gp3 .gp4 .gp5 .gpx | .musicxml .mxl .xml | .mid .midi | .txt (UltraStar) | .wav .mp3 .ogg .flac
trilha = 2                          # opcional: qual trilha/voz o aluno toca (1, 2, …)
andamento = 0.7                     # opcional: fração da velocidade (0.25–2.0)
# bpm = 70                          # alternativa a andamento (se a partitura informa o andamento)
meta = 70
# audio = "musicas/playback.mp3"    # opcional: acompanhamento gravado
# letra = "musicas/letra.lrc"       # opcional: letra sincronizada
```

Use este tipo para melodias, músicas, riffs com ritmo variado — tudo que o professor já tem
escrito no MuseScore, Guitar Pro ou num MIDI. `andamento`/`bpm` só funcionam em partituras sem
áudio gravado.

**Música para vários instrumentos (a banda):** em vez de `trilha`, use `trilhas`, dizendo qual
trilha cada instrumento toca. As outras trilhas viram a banda sintetizada.

```toml
[[item]]
tipo = "musica"
instrumento = ["guitarra", "baixo", "teclado", "bateria"]
titulo = "Música da banda"
arquivo = "musicas/banda.gp"
trilhas = { guitarra = 1, baixo = 2, teclado = 3, bateria = 4 }
andamento = 0.8
```

- Instrumento sem trilha indicada: o OpenJam usa a primeira trilha daquele instrumento no arquivo
  e, se não houver, a melodia (no baixo, descida de oitava).
- Só ponha em `trilhas` números que o professor informou; se ele não disse, omita e avise nas
  suposições.

### Referência musical

**Afinação padrão:** guitarra — corda 6 = Mi2, 5 = Lá2, 4 = Ré3, 3 = Sol3, 2 = Si3, 1 = Mi4.
Baixo — corda 4 = Mi1, 3 = Lá1, 2 = Ré2, 1 = Sol2 (5 cordas: corda 5 = Si0). Cada casa sobe um
semitom.

**Notas no braço da guitarra (casas 0 a 15):**

| corda | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 (Mi) | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol |
| 2 (Si) | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré |
| 3 (Sol) | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# |
| 4 (Ré) | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá |
| 5 (Lá) | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó |
| 6 (Mi) | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol |

**Notas no braço do baixo (casas 0 a 12):** as cordas 1–4 do baixo têm os mesmos nomes de nota
das cordas 3–6 da guitarra (uma oitava abaixo).

| corda | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 (Sol) | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol |
| 2 (Ré) | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré |
| 3 (Lá) | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá |
| 4 (Mi) | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi |
| 5 (Si) | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si |

(Bemóis: Ré♭ = Dó#, Mi♭ = Ré#, Sol♭ = Fá#, Lá♭ = Sol#, Si♭ = Lá#.)

**Nomes de nota aceitos** em `tonica`, `inicio` e `nota`: `Dó Ré Mi Fá Sol Lá Si` (com ou sem
acento) ou `C D E F G A B`, com `#` ou `b` (`Fá#`, `Sib`, `Eb`); em `inicio`, a oitava é opcional
(`Lá3`, `Dó4`).

**Acordes** (`acordes`): cifra americana — letra `A`–`G`, acidente opcional `#` ou `b`, e uma
destas qualidades: nada (maior), `m`, `7`, `m7`, `maj7`, `dim`, `sus4`, `5`.
Exemplos válidos: `C`, `Am`, `F#m`, `Bb`, `E7`, `Dm7`, `Cmaj7`, `Bdim`, `Asus4`, `E5`.
**Não** aceitos: `Am9`, `C/G`, `G6`, `Bm7b5`, `Ebm6` — aproxime (`Am7`, `C`, `G`, `Bdim`, `Ebm`)
e avise.

**Escalas (fórmulas em semitons):**

| escala | semitons | exemplo em Lá |
|---|---|---|
| pentatônica menor | 0 3 5 7 10 | Lá Dó Ré Mi Sol |
| pentatônica maior | 0 2 4 7 9 | Lá Si Dó# Mi Fá# |
| blues | 0 3 5 6 7 10 | Lá Dó Ré Ré# Mi Sol |
| maior | 0 2 4 5 7 9 11 | Lá Si Dó# Ré Mi Fá# Sol# |
| menor natural | 0 2 3 5 7 8 10 | Lá Si Dó Ré Mi Fá Sol |
| menor harmônica | 0 2 3 5 7 8 11 | Lá Si Dó Ré Mi Fá Sol# |
| dórico | 0 2 3 5 7 9 10 | Lá Si Dó Ré Mi Fá# Sol |
| mixolídio | 0 2 4 5 7 9 10 | Lá Si Dó# Ré Mi Fá# Sol |

Em `graus`, só `maior`, `menor`, `menor-harmonica`, `dorico` e `mixolidio` existem. Para
pentatônica ou blues num exercício de vários instrumentos, use `semitons` (ex.: pentatônica menor
subindo e descendo: `[0, 3, 5, 7, 10, 12, 10, 7, 5, 3, 0]`).

**Intervalos (para exercícios de teoria com `graus` na escala maior):** 2ª = graus 1-2, 3ª = 1-3,
4ª = 1-4, 5ª = 1-5, 6ª = 1-6, 7ª = 1-7, oitava = 1-8. Terças em sequência:
`[1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6, 8]`. Para intervalos fora da escala (3ª menor sobre tônica
maior, trítono…), use `semitons`.

**Formas de referência na guitarra** (para transportar: some o mesmo número de casas em todas):

- Pentatônica menor, forma 1, tônica na corda 6 casa N:
  `{ 6 = [N, N+3], 5 = [N, N+2], 4 = [N, N+2], 3 = [N, N+2], 2 = [N, N+3], 1 = [N, N+3] }`
  (N = 5 → Lá; N = 10 → Ré; N = 12 → Mi; N = 3 → Sol; N = 8 → Dó)
- Blues, forma 1: a pentatônica acima + `N+1` na corda 5 e `N+3` na corda 3.
- Menor natural, tônica na corda 6 casa N:
  `{ 6 = [N, N+2, N+3], 5 = [N, N+2, N+3], 4 = [N, N+2], 3 = [N-1, N, N+2], 2 = [N, N+1, N+3], 1 = [N, N+2, N+3] }`
- Maior, tônica na corda 6 casa N (dedo 2 na tônica; N ≥ 2):
  `{ 6 = [N-1, N, N+2], 5 = [N-1, N, N+2], 4 = [N-1, N+1, N+2], 3 = [N-1, N+1, N+2], 2 = [N, N+2], 1 = [N-1, N, N+2] }`
  (N = 3 → Sol; N = 8 → Dó; N = 5 → Lá)

**Formas de referência no baixo** (tônica na corda 4, casa N):

- Pentatônica menor: `{ 4 = [N, N+3], 3 = [N, N+2], 2 = [N, N+2], 1 = [N, N+2] }`
  (N = 5 → Lá; N = 3 → Sol; N = 7 → Si; N = 0 → Mi, com cordas soltas)
- Maior, uma oitava (um dedo por casa, N ≥ 1):
  `{ 4 = [N, N+2], 3 = [N-1, N, N+2], 2 = [N-1, N+1, N+2] }` (N = 3 → Sol; N = 8 → Dó)
- Arpejo maior (tônica, 3ª, 5ª, oitava): `{ 4 = [N], 3 = [N-1, N+2], 2 = [N+2] }`;
  arpejo menor: `{ 4 = [N], 3 = [N-2, N+2], 2 = [N+2] }` — confira o resultado na tabela.

Sempre confira o resultado nas tabelas do braço: todas as casas devem cair em notas da escala.

### Checklist antes de responder

- [ ] Um único bloco TOML; `titulo` no cabeçalho; pelo menos um `[[item]]`.
- [ ] Cada item tem `tipo` = `texto`, `video`, `pdf`, `exercicio` ou `musica`.
- [ ] `instrumento` (cabeçalho e itens) só com `voz`, `guitarra`, `baixo`, `teclado`, `bateria`,
      uma lista deles ou `"todos"`; e cada item só com instrumentos que conseguem fazê-lo (tabela).
- [ ] Cabeçalho em lista ou `"todos"`: itens de `forma`/`notas`, `padrao`, `tocar` e `id` têm o
      seu `instrumento` (um só).
- [ ] `prazo` como data sem aspas (`2026-12-18`); `meta` inteiro 0–100.
- [ ] Exercício pronto: `id` existe na lista acima e é do instrumento do item.
- [ ] Forma/riff: guitarra cordas 1–6, baixo 1–4 (5 só com `cordas = 5`), casas 0–24, todas na
      escala, `tonica` entre as notas, `grupos` menor que o número de notas.
- [ ] Graus: `graus` e `duracoes` com o mesmo tamanho; `escala` da lista; em item de vários
      instrumentos, `inicio` sem oitava; nada de bateria.
- [ ] Ritmo: soma (sem sinal) múltipla de 4; pausas negativas.
- [ ] Bateria: todas as linhas do `padrao` com o mesmo número de passos, múltiplo de `subdivisao`;
      só peças da lista.
- [ ] Acordes na sintaxe aceita.
- [ ] Arquivos (`pdf`, `musica`) com caminho relativo (`material/…`, `musicas/…`), sem `..`, e
      listados fora do bloco para o professor colocar na pasta.
- [ ] Links `https://`.

### Exemplo completo — um instrumento

Pedido: *"Semana 4 — blues para guitarra, prazo 18/12. Texto para afinar; vídeo
https://youtu.be/abc123; a escala blues de Lá do OpenJam a 75 bpm, meta 75; um exercício novo com
a pentatônica de Mi na casa 12 em grupos de 3, colcheias, 85 bpm, sobre blues em Mi; a partitura
turnaround.gp, trilha 2, a 70%; e a apostila apostila_blues.pdf."*

```toml
titulo = "Semana 4 — blues"
professor = "Alisson"
instrumento = "guitarra"
prazo = 2026-12-18
descricao = "Blues em Lá e em Mi: escala, sequência e turnaround."
meta = 70

[[item]]
tipo = "texto"
texto = "Afine a guitarra antes de começar (F2 no menu abre o afinador)."

[[item]]
tipo = "pdf"
titulo = "Apostila de blues"
arquivo = "material/apostila_blues.pdf"

[[item]]
tipo = "video"
titulo = "Vídeo da semana"
url = "https://youtu.be/abc123"

[[item]]
tipo = "exercicio"
id = "g-blues-la"
bpm = 75
meta = 75

[[item]]
tipo = "exercicio"
titulo = "Pentatônica de Mi na casa 12 (grupos de 3)"
nivel = "intermediario"
forma = { 6 = [12, 15], 5 = [12, 14], 4 = [12, 14], 3 = [12, 14], 2 = [12, 15], 1 = [12, 15] }
tonica = "Mi"
acordes = ["E7", "E7", "E7", "E7", "A7", "A7", "E7", "E7", "B7", "A7", "E7", "B7"]
estilo = "blues"
bpm = 85
figura = "colcheia"
grupos = 3
compassos = 12
objetivo = "A forma 1 da pentatônica uma oitava acima, em sequência de 3, sobre o blues em Mi."
dicas = ["É a mesma forma da casa 0, doze casas acima", "Acentue a 1ª nota de cada grupo"]

[[item]]
tipo = "musica"
titulo = "Turnaround em Mi (70%)"
arquivo = "musicas/turnaround.gp"
trilha = 2
andamento = 0.7
```

Arquivos para colocar na pasta: `material/apostila_blues.pdf`, `musicas/turnaround.gp`.

### Exemplo completo — teoria para a turma toda

Pedido: *"Teoria — semana 5, para todos (canto, guitarra, baixo, teclado, bateria), prazo
19/12. PDF intervalos.pdf; ritmo com semínimas, colcheias e uma pausa a 80 bpm sobre C G Am F;
terças na escala de Dó maior, em Dó e depois em Sol, para quem toca instrumento de notas; um
groove de rock só para a bateria; e a música banda.gp: guitarra trilha 1, baixo 2, teclado 3,
bateria 4, a 80%."*

```toml
titulo = "Teoria — semana 5"
professor = "Alisson"
instrumento = "todos"
prazo = 2026-12-19
descricao = "Ritmo e terças: cada um no seu instrumento."
meta = 70

[[item]]
tipo = "pdf"
titulo = "Intervalos — leitura"
arquivo = "material/intervalos.pdf"

[[item]]
tipo = "exercicio"
titulo = "Semínimas, colcheias e pausa"
nivel = "iniciante"
ritmo = [1, 1, 0.5, 0.5, 1,   1, -1, 0.5, 0.5, 1]
acordes = ["C", "G", "Am", "F"]
estilo = "pop"
bpm = 80
objetivo = "Ler e tocar semínimas, colcheias e a pausa de semínima no tempo certo."
dicas = ["Conte em voz alta: 1 e 2 e 3 e 4 e", "Na pausa, não toque — mas continue contando"]

[[item]]
tipo = "exercicio"
titulo = "Terças na escala maior"
nivel = "iniciante"
graus = [1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6, 8]
duracoes = [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
escala = "maior"
inicio = "Dó"
tonalidades = [0, 7]
pausa = 4
bpm = 80
objetivo = "Ouvir e tocar a distância de terça em cada grau da escala."
dicas = ["Cante ou toque devagar e ouça a diferença entre terças maiores e menores"]

[[item]]
tipo = "exercicio"
instrumento = "bateria"
titulo = "Groove de rock"
nivel = "iniciante"
subdivisao = 8
padrao = { chimbal = "x.x.x.x.", caixa = "..X...X.", bumbo = "x...x.x." }
acordes = ["C", "G", "Am", "F"]
estilo = "rock"
bpm = 80

[[item]]
tipo = "musica"
instrumento = ["guitarra", "baixo", "teclado", "bateria"]
titulo = "Música da banda (80%)"
arquivo = "musicas/banda.gp"
trilhas = { guitarra = 1, baixo = 2, teclado = 3, bateria = 4 }
andamento = 0.8
```

Arquivos para colocar na pasta: `material/intervalos.pdf`, `musicas/banda.gp`.

Suposições: o item de terças vale para voz, guitarra, baixo e teclado (`"todos"` exclui a
bateria); a música da banda não tem trilha de canto, então fica fora da aba da voz.
