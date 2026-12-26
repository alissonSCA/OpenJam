# Guia para gerar atividades do OpenJam com uma IA

**Para o professor:** anexe este arquivo numa conversa com um assistente de IA (Claude, ChatGPT,
Gemini…) e descreva no prompt **só a parte musical**: o instrumento, o que o aluno deve estudar,
em que ordem, o nível, o andamento, os acordes. A IA devolve o `atividade.toml` pronto.

Depois:

1. crie uma pasta (ex.: `semana4/`) e salve nela o texto como `atividade.toml`;
2. coloque na pasta os arquivos que a IA listar (PDFs, partituras do MuseScore/Guitar Pro/MIDI),
   com os nomes indicados;
3. rode `python -m openjam --empacotar-atividade semana4`. O OpenJam gera cada exercício de
   verdade e aponta qualquer erro (cole a mensagem de volta na conversa para a IA corrigir);
4. mande o `.zip` gerado aos alunos.

Exemplo de prompt:

> Usando o guia anexo, crie a atividade "Semana 4 — blues" para guitarra, prazo 18/12. Comece
> com um texto pedindo para afinar. Depois o vídeo https://youtu.be/XXXX. Depois a escala blues de
> Lá do OpenJam a 75 bpm. Depois um exercício novo: pentatônica menor de Mi na casa 12, em grupos
> de 3, colcheias, 85 bpm, sobre um blues em Mi (E7 A7 B7, 12 compassos), meta 75. Por último, a
> partitura `turnaround.gp` (trilha 2) a 70% da velocidade. Inclua o PDF `apostila_blues.pdf`.

---

## Instruções para a IA

Você vai escrever um arquivo **`atividade.toml`** (formato TOML) para o OpenJam (versão 0.6), um
programa de estudo de música. O professor descreve o conteúdo musical; você traduz para o formato
abaixo. **Use só o que está neste guia** — o OpenJam recusa o pacote inteiro se um campo tiver
valor errado.

### Regras de saída

1. Responda com **um único bloco de código TOML** contendo o arquivo completo (uma atividade
   por instrumento, se o pedido for para vários — veja "O que ainda não existe"). Fora do bloco, no
   máximo: a lista de arquivos que o professor precisa colocar na pasta (caminho exato) e as
   suposições que você fez.
2. Textos (títulos, dicas, objetivo) em português, curtos, falando com o aluno.
3. Os itens aparecem para o aluno **na ordem do arquivo**. Respeite a ordem pedida.
4. Se o professor pedir algo que o formato não suporta (veja "O que ainda não existe"), **não
   invente campos**: aproxime com o que existe e diga nas suposições.
5. **Confira a música**: cada casa de uma forma tem de cair numa nota da escala pedida (tabelas
   do braço abaixo), a tônica tem de estar entre as notas e os acordes na sintaxe aceita.
6. Se o professor não disser, use `meta = 70`, `figura = "seminima"`, `nivel = "intermediario"`,
   sem `exigencia`.

### O que cada instrumento aceita

Instrumentos válidos em atividades: `"voz"` (canto), `"guitarra"`, `"baixo"`, `"teclado"`, `"bateria"`.

| item | voz | guitarra | baixo | teclado | bateria |
|---|---|---|---|---|---|
| `texto`, `video`, `pdf` | ✔ | ✔ | ✔ | ✔ | ✔ |
| exercício pronto (`id`) | ✔ `v-…` | ✔ `g-…` | — | ✔ `k-…` | ✔ `d-…` |
| exercício novo: forma ou riff (`forma`/`notas`) | — | ✔ | — | — | — |
| exercício novo: vocalise (`graus`/`semitons`) | ✔ | — | — | — | — |
| música/partitura (`tipo = "musica"`) | ✔ | ✔ | ✔ | ✔ | ✔ |
| treino de acordes (`tipo = "acordes"`) | — | ✔ | — | ✔ | — |

No **baixo**, todo exercício é uma partitura (`tipo = "musica"`, ex.: um `.gp5` com a trilha
de baixo) — ainda não há exercício pronto nem exercício novo de baixo.

### O que ainda não existe (não use)

- Exercício **novo** de baixo, teclado ou bateria (no teclado e na bateria, só os prontos, pelo
  `id`; no baixo, só partituras).
- `graus` na guitarra (só no canto); `forma`/`notas` no canto.
- Vários instrumentos num item: `instrumento` é **um nome**, nunca uma lista nem `"todos"`.
- Filtrar itens por instrumento: o aluno vê **todos** os itens da atividade. Para a turma
  inteira (vários instrumentos), escreva **uma atividade por instrumento**, cada uma no seu
  bloco TOML (exceção à regra 1), com `titulo` dizendo o instrumento.
- Campos como `ritmo`, `padrao`, `tocar`, `trilhas`, `concluir`, `cordas`, `mao`.
- Compasso diferente de 4/4, afinações alternativas, acordes fora da lista aceita.

### Cabeçalho (início do arquivo)

```toml
titulo = "Semana 4 — blues"     # obrigatório
professor = "Nome"              # opcional
instrumento = "guitarra"        # padrão dos itens: voz | guitarra | baixo | teclado | bateria
prazo = 2026-12-18              # opcional; data TOML sem aspas, AAAA-MM-DD
descricao = "Texto curto para o aluno."   # opcional
meta = 70                       # opcional; nota 0–100 para concluir cada exercício/música
# exigencia = "intermediario"   # opcional; SÓ se o professor pedir para fixar a régua
```

Depois vêm os itens, cada um começando com `[[item]]`. Um item pode ter o seu próprio
`instrumento` (um nome), mas prefira uma atividade de um instrumento só. Sem `instrumento` no
cabeçalho nem no item, um exercício novo é de guitarra. A atividade aparece na aba **Estudar** de
cada instrumento que tiver exercício ou música.

### Campos comuns aos itens jogáveis (exercício e música)

| campo | valores | quando usar |
|---|---|---|
| `titulo` | texto | sempre que ajudar o aluno |
| `meta` | inteiro 0–100 | se o professor der uma nota para este item |
| `exigencia` | `"iniciante"` `"intermediario"` `"avancado"` | só se pedido: fixa a tolerância de afinação/tempo |
| `instrumento` | um nome | se diferente do cabeçalho |

> `nivel` (só em exercício novo) é a etiqueta de dificuldade do conteúdo; `exigencia` é quão
> rígida é a correção. São independentes.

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

Use só links que o professor forneceu. Sem link, use uma busca do YouTube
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
instrumento = "teclado"   # o do id
id = "k-escala-do"
bpm = 75                  # opcional (30–260); senão o andamento original
duracao = 60              # opcional, segundos (15–600); padrão 90
meta = 75
```

O `id` precisa existir (lista completa: `python -m openjam --exercicios`). Os de hoje:

**Canto (`v-`)**

| id | nível | exercício | bpm |
|---|---|---|---|
| `v-notas-longas` | iniciante | Dó Ré Mi Fá Sol, notas longas com respiração | 72 |
| `v-cinco-notas` | iniciante | 1-2-3-4-5-4-3-2-1, sobe e desce meio tom | 90 |
| `v-tercas` | iniciante | Terças subindo e descendo | 80 |
| `v-arpejo` | intermediário | Arpejo maior 1-3-5-8-5-3-1 | 100 |
| `v-escala-maior` | intermediário | Escala maior de uma oitava | 90 |
| `v-quintas-oitavas` | intermediário | Saltos 1-5-1-8-1 | 84 |
| `v-menor` | intermediário | Escala menor natural | 84 |
| `v-nove-notas` | avançado | 1 a 9 e de volta em colcheias (agilidade) | 100 |
| `v-oitava-desce` | avançado | Salto de oitava e descida da escala | 96 |
| `v-cromatica` | avançado | Cromática até a 5ª justa | 72 |

**Guitarra (`g-`)**

| id | nível | exercício | bpm |
|---|---|---|---|
| `g-penta-mi` | iniciante | Pentatônica menor de Mi, posição aberta | 70 |
| `g-penta-la` | iniciante | Pentatônica menor de Lá, casa 5 | 80 |
| `g-maior-sol` | iniciante | Escala maior de Sol aberta | 85 |
| `g-penta-la-dupla` | iniciante | Pentatônica de Lá, palhetada alternada | 70 |
| `g-acordes-em-am` | iniciante | Acordes Em e Am | 70 |
| `g-acordes-g-c-d` | iniciante | Acordes G, C e D | 75 |
| `g-penta-la-3` | intermediário | Pentatônica de Lá em grupos de 3 | 90 |
| `g-blues-la` | intermediário | Escala blues de Lá, blues de 12 compassos | 90 |
| `g-menor-la` | intermediário | Menor natural de Lá | 85 |
| `g-dorico-mi` | intermediário | Dórico de Mi, funk | 95 |
| `g-acordes-e-a-d` | intermediário | Acordes E, A e D em semínimas | 90 |
| `g-acordes-blues` | intermediário | Blues de 12 compassos com sétimas | 85 |
| `g-penta-la-4` | avançado | Pentatônica de Lá em grupos de 4 | 80 |
| `g-maior-sol-3npc` | avançado | Maior de Sol, 3 notas por corda | 90 |
| `g-arpejos` | avançado | Arpejos que seguem os acordes | 90 |
| `g-harmonica-la` | avançado | Menor harmônica de Lá | 75 |

**Teclado (`k-`)**

| id | nível | exercício | bpm |
|---|---|---|---|
| `k-cinco-dedos-d` | iniciante | Cinco dedos, mão direita | 80 |
| `k-cinco-dedos-e` | iniciante | Cinco dedos, mão esquerda | 80 |
| `k-acordes-cfg` | iniciante | Acordes C, F e G | 70 |
| `k-escala-do` | intermediário | Escala de Dó maior | 90 |
| `k-arpejos-cfg` | intermediário | Arpejos de C, F e G | 80 |

**Bateria (`d-`)**

| id | nível | exercício | bpm |
|---|---|---|---|
| `d-seminimas` | iniciante | Primeira levada: semínimas | 70 |
| `d-rock` | iniciante | Rock básico (colcheias) | 80 |
| `d-balada` | iniciante | Balada | 68 |
| `d-viradas` | iniciante | Primeiras viradas: tons e surdo | 75 |
| `d-pop` | intermediário | Pop com bumbo sincopado | 95 |
| `d-blues` | intermediário | Blues (12 compassos) | 90 |
| `d-funk` | avançado | Funk em semicolcheias | 90 |

Se o pedido bate com um destes, **use o `id`** (com `bpm` se o andamento for outro).

### Campos comuns aos exercícios novos (guitarra e canto)

O OpenJam gera o exercício e o repete até a `duracao`, sobre um acompanhamento sintetizado, com 1
compasso de contagem, em 4/4.

| campo | valores | padrão |
|---|---|---|
| `titulo` | texto | — |
| `nivel` | `iniciante` `intermediario` `avancado` | `intermediario` |
| `estilo` | `rock` `pop` `balada` `blues` `funk` `piano` | `rock` na guitarra, `piano` no canto |
| `bpm` | 30–260 | 80 |
| `duracao` | segundos, 15–600 | 90 |
| `objetivo` | uma frase dizendo o que se treina | — |
| `dicas` | lista de frases curtas | — |

### Exercício novo — forma ou riff na guitarra

O OpenJam toca a forma **subindo e descendo** (ou em grupos), repetindo até a duração.

```toml
[[item]]
tipo = "exercicio"
instrumento = "guitarra"
titulo = "Pentatônica de Ré na casa 10"
nivel = "intermediario"
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"                      # tem de estar entre as notas da forma
acordes = ["Dm", "C", "Bb", "C"]   # um por compasso, em ciclo; padrão: acorde da tônica
estilo = "rock"
bpm = 80
figura = "colcheia"                # semibreve | minima | seminima | colcheia | tercina | semicolcheia
grupos = 0                         # 0 = sobe e desce; 3 = 1-2-3, 2-3-4…; 4 = grupos de 4 (até 8)
repetir = 1                        # 2 = cada nota tocada duas vezes (1–8)
compassos = 1                      # 12 = fecha em múltiplos de 12 compassos (blues); 1–32
objetivo = "Uma frase dizendo o que se treina."
dicas = ["Dica curta 1", "Dica curta 2"]
```

Regras da `forma`:

- `{ corda = [casas] }`; corda 6 = Mi grave (a mais grossa), corda 1 = Mi agudo; casas 0 a 24.
- O programa ordena as notas pela altura sozinho; a forma precisa de pelo menos 3 notas.
- Cada casa tem de ser nota da escala pedida. Mantenha a mão numa região de 4–5 casas, salvo
  pedido de 3 notas por corda ou mudança de posição.
- `grupos` tem de ser menor que o total de notas da forma.
- A tônica aparece em destaque (nota dourada, vale o dobro) e o painel mostra o desenho no braço.

**Riff ou sequência fixa** (no lugar de `forma`): `notas = [[corda, casa], [corda, casa], …]`,
tocada exatamente nessa ordem, todas com a mesma `figura`. Ritmos diferentes por nota **não** são
suportados — para isso, use uma partitura (tipo `musica`).

```toml
[[item]]
tipo = "exercicio"
instrumento = "guitarra"
titulo = "Riff em Mi"
nivel = "iniciante"
notas = [[6, 0], [6, 3], [5, 0], [5, 2], [6, 0], [6, 3], [5, 2], [5, 0]]
tonica = "Mi"
acordes = ["E5"]
bpm = 90
figura = "colcheia"
```

### Exercício novo — vocalise (canto)

Escalas, intervalos e arpejos escritos em graus e cantados em uma ou várias tonalidades, com o
acorde de cada tonalidade no piano.

```toml
[[item]]
tipo = "exercicio"
instrumento = "voz"
titulo = "Arpejo menor"
nivel = "iniciante"
graus = [1, 3, 5, 8, 5, 3, 1]          # 1 = tônica, 8 = oitava, 9 = nona (até 15); 0 = pausa
duracoes = [1, 1, 1, 1, 1, 1, 2]       # em tempos (1 = semínima, 0.5 = colcheia); MESMO tamanho
escala = "menor"                       # maior | menor | menor-harmonica | dorico | mixolidio
inicio = "Lá3"                         # 1ª tônica, com oitava (Dó4 = dó central); de Mi2 a Dó6
tonalidades = "sobe-desce-meio-tom"    # | "sobe-desce-tom" | "fixa" | lista de semitons, ex. [0, 2, 4]
ate = 4                                # até quantos semitons acima (nos modos sobe-desce); padrão 4
pausa = 2                              # tempos de respiração entre tonalidades (opcional)
bpm = 90
```

- Em vez de `duracoes`, `figura = "colcheia"` deixa todas as notas iguais.
- Para desenhos cromáticos ou fora da escala (pentatônica, blues, trítono), troque `graus` por
  `semitons = [0, 1, 2, 3, 4, 3, 2, 1, 0]` (distância em semitons da tônica).
- `tonalidades` em lista: até 30 valores, entre −12 e +12. Padrão de `inicio`: `"Dó4"`.
- Opcional: `acorde = "Am7"` troca o acorde do piano (padrão: o da tônica, maior ou menor
  conforme a escala).

### Tipo `acordes` — treino de troca de acordes (guitarra e teclado)

O aluno acerta `quantidade` acordes em até `segundos`; o próximo só aparece quando acerta o atual.

```toml
[[item]]
tipo = "acordes"
acordes = ["C", "G", "Am", "Em"]    # 2 ou mais, em cifra: maior, m, 7, m7, maj7, sus4, 5, dim
quantidade = 20                     # 1 a 200 (padrão 20)
segundos = 30                       # 5 a 600 (padrão 30); iniciante: 60 ou mais
ordem = "aleatoria"                 # ou "fixa"
desenho = true                      # false = só o nome do acorde
```

Não use `meta`, `bpm` nem `exigencia` neste tipo.

### Tipo `musica` — partitura ou gravação

```toml
[[item]]
tipo = "musica"
titulo = "Turnaround em Mi"
arquivo = "musicas/turnaround.gp"   # .gp .gp3 .gp4 .gp5 .gpx | .musicxml .mxl .xml | .mid .midi | .txt (UltraStar) | .wav .mp3 .ogg .flac | .zip de faixas
trilha = 2                          # qual trilha/voz o aluno toca (1, 2, …): a do instrumento dele
andamento = 0.7                     # opcional: fração da velocidade (0.25–2.0)
# bpm = 70                          # alternativa a andamento (se a partitura informa o andamento)
meta = 70
# audio = "musicas/playback.mp3"    # opcional: acompanhamento gravado
# letra = "musicas/letra.lrc"       # opcional: letra sincronizada
```

Use para melodias, músicas e riffs com ritmo variado — tudo que o professor já tem no MuseScore,
Guitar Pro ou num MIDI. `andamento`/`bpm` só funcionam em partituras sem áudio gravado. Só ponha
`trilha` se o professor informou o número; senão omita (o OpenJam usa a 1ª trilha do instrumento)
e avise nas suposições.

### Referência musical

**Afinação padrão da guitarra:** corda 6 = Mi2, 5 = Lá2, 4 = Ré3, 3 = Sol3, 2 = Si3, 1 = Mi4.
Cada casa sobe um semitom.

| corda | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 (Mi) | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol |
| 2 (Si) | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré |
| 3 (Sol) | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# |
| 4 (Ré) | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá |
| 5 (Lá) | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó |
| 6 (Mi) | Mi | Fá | Fá# | Sol | Sol# | Lá | Lá# | Si | Dó | Dó# | Ré | Ré# | Mi | Fá | Fá# | Sol |

(Bemóis: Ré♭ = Dó#, Mi♭ = Ré#, Sol♭ = Fá#, Lá♭ = Sol#, Si♭ = Lá#.)

**Nomes de nota aceitos** em `tonica` e `inicio`: `Dó Ré Mi Fá Sol Lá Si` (com ou sem acento) ou
`C D E F G A B`, com `#` ou `b` (`Fá#`, `Sib`, `Eb`); em `inicio`, com a oitava (`Lá3`, `Dó4`).

**Acordes** (`acordes`, `acorde`): cifra americana — letra `A`–`G`, acidente opcional `#` ou `b`,
e uma destas qualidades: nada (maior), `m`, `7`, `m7`, `maj7`, `dim`, `sus4`, `5`.
Válidos: `C`, `Am`, `F#m`, `Bb`, `E7`, `Dm7`, `Cmaj7`, `Bdim`, `Asus4`, `E5`.
**Não** aceitos: `Am9`, `C/G`, `G6`, `Bm7b5`, `Caug`, `Dsus2` — aproxime (`Am7`, `C`, `G`,
`Bdim`, `C`, `D`) e avise.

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

Em `escala` (canto), só `maior`, `menor`, `menor-harmonica`, `dorico` e `mixolidio`. Para
pentatônica ou blues no canto, use `semitons` (pentatônica menor subindo e descendo:
`[0, 3, 5, 7, 10, 12, 10, 7, 5, 3, 0]`).

**Intervalos** (com `graus` na escala maior): 2ª = 1-2, 3ª = 1-3 … oitava = 1-8. Terças em
sequência: `[1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6, 8]`.

**Formas de referência na guitarra** (para transportar, some o mesmo número a todas as casas):

- Pentatônica menor, forma 1, tônica na corda 6 casa N:
  `{ 6 = [N, N+3], 5 = [N, N+2], 4 = [N, N+2], 3 = [N, N+2], 2 = [N, N+3], 1 = [N, N+3] }`
  (N = 5 → Lá; N = 10 → Ré; N = 12 → Mi; N = 3 → Sol; N = 8 → Dó)
- Blues, forma 1: a pentatônica acima + `N+1` na corda 5 e `N+3` na corda 3.
- Menor natural, tônica na corda 6 casa N:
  `{ 6 = [N, N+2, N+3], 5 = [N, N+2, N+3], 4 = [N, N+2], 3 = [N-1, N, N+2], 2 = [N, N+1, N+3], 1 = [N, N+2, N+3] }`
- Maior, tônica na corda 6 casa N (dedo 2 na tônica; N ≥ 2):
  `{ 6 = [N-1, N, N+2], 5 = [N-1, N, N+2], 4 = [N-1, N+1, N+2], 3 = [N-1, N+1, N+2], 2 = [N, N+2], 1 = [N-1, N, N+2] }`
  (N = 3 → Sol; N = 8 → Dó; N = 5 → Lá)

### Checklist antes de responder

- [ ] Um único bloco TOML; `titulo` no cabeçalho; pelo menos um `[[item]]`.
- [ ] Cada item tem `tipo` = `texto`, `video`, `pdf`, `exercicio` ou `musica`.
- [ ] `instrumento` é **um** de `voz`, `guitarra`, `baixo`, `teclado`, `bateria` (nada de listas
      ou `"todos"`).
- [ ] `prazo` como data sem aspas (`2026-12-18`); `meta` inteiro 0–100.
- [ ] Exercício pronto: `id` da lista e do instrumento do item.
- [ ] Exercício novo só na guitarra (`forma`/`notas`) ou no canto (`graus`/`semitons`).
- [ ] Forma/riff: cordas 1–6, casas 0–24, todas na escala, `tonica` entre as notas, `grupos`
      menor que o número de notas.
- [ ] Vocalise: `graus` e `duracoes` com o mesmo tamanho; `escala` da lista; `inicio` com oitava
      entre Mi2 e Dó6.
- [ ] Acordes na sintaxe aceita.
- [ ] Arquivos (`pdf`, `musica`) com caminho relativo (`material/…`, `musicas/…`), sem `..`, e
      listados fora do bloco para o professor colocar na pasta.
- [ ] Links `https://`.

### Exemplo completo — guitarra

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

### Exemplo completo — canto

Pedido: *"Aquecimento da semana para o canto, prazo 19/12: notas longas do OpenJam; terças em Dó
e em Sol; arpejo menor subindo meio tom até 4 semitons; e a música coral.musicxml, voz 2."*

```toml
titulo = "Canto — aquecimento da semana"
professor = "Alisson"
instrumento = "voz"
prazo = 2026-12-19
descricao = "Aqueça com calma antes de cantar a música."
meta = 70

[[item]]
tipo = "exercicio"
id = "v-notas-longas"

[[item]]
tipo = "exercicio"
titulo = "Terças em Dó e em Sol"
nivel = "iniciante"
graus = [1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6, 8]
figura = "seminima"
escala = "maior"
inicio = "Dó4"
tonalidades = [0, 7]
pausa = 4
bpm = 80
objetivo = "Ouvir e cantar a distância de terça em cada grau da escala."

[[item]]
tipo = "exercicio"
titulo = "Arpejo menor"
nivel = "iniciante"
graus = [1, 3, 5, 8, 5, 3, 1]
duracoes = [1, 1, 1, 1, 1, 1, 2]
escala = "menor"
inicio = "Lá3"
tonalidades = "sobe-desce-meio-tom"
ate = 4
pausa = 2
bpm = 90

[[item]]
tipo = "musica"
titulo = "Coral — sua voz"
arquivo = "musicas/coral.musicxml"
trilha = 2
```

Arquivos para colocar na pasta: `musicas/coral.musicxml`.
