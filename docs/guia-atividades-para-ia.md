# Guia para gerar atividades do OpenJam com uma IA

**Para o professor:** anexe este arquivo numa conversa com um assistente de IA (Claude, ChatGPT,
Gemini…) e descreva no prompt **só a parte musical**: o que o aluno deve estudar, em que ordem,
o nível, o andamento, os acordes. A IA devolve o `atividade.toml` pronto.

Depois:

1. crie uma pasta (ex.: `semana4/`) e salve nela o texto como `atividade.toml`;
2. coloque na pasta os arquivos que a IA listar (PDFs, partituras do MuseScore/Guitar Pro/MIDI),
   com os nomes indicados;
3. rode `python -m openjam --empacotar-atividade semana4`. O OpenJam gera cada exercício de
   verdade e aponta qualquer erro (cole a mensagem de erro de volta na conversa com a IA para ela
   corrigir);
4. mande o `.zip` gerado aos alunos.

Exemplo de prompt:

> Usando o guia anexo, crie a atividade "Semana 4 — blues" para guitarra, prazo 18/12. Comece
> com um texto pedindo para afinar. Depois o vídeo https://youtu.be/XXXX. Depois a escala blues de
> Lá do OpenJam a 75 bpm. Depois um exercício novo: pentatônica menor de Mi na casa 12, em grupos
> de 3, colcheias, 85 bpm, sobre um blues em Mi (E7 A7 B7, 12 compassos), meta 75. Por último, a
> partitura `turnaround.gp` (trilha 2) a 70% da velocidade. Inclua o PDF `apostila_blues.pdf`.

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
3. Textos (títulos, dicas, objetivo) em português, curtos e diretos, falando com o aluno.
4. Os itens aparecem para o aluno **na ordem do arquivo**. Respeite a ordem pedida.
5. Se o professor pedir algo que o formato não suporta (ex.: acorde com nona, compasso 3/4,
   afinação diferente), **não invente**: aproxime com o que existe e diga na lista de suposições.
6. **Confira a música**: cada casa da forma tem de cair numa nota da escala pedida (use a tabela
   do braço abaixo); a tônica tem de estar entre as notas; os acordes têm de estar na sintaxe
   aceita. Prefira errar para o lado simples a inventar uma digitação estranha.
7. Se o professor não disser, use: `meta = 70`, `estilo = "rock"` (guitarra) ou `"piano"`
   (canto), `figura = "seminima"`, `nivel = "intermediario"`, sem `exigencia`.

### Cabeçalho (início do arquivo)

```toml
titulo = "Semana 4 — blues"     # obrigatório
professor = "Nome"              # opcional
instrumento = "guitarra"        # "guitarra" ou "voz" — padrão dos itens
prazo = 2026-12-18              # opcional; data TOML sem aspas, AAAA-MM-DD
descricao = "Texto curto para o aluno."   # opcional
meta = 70                       # opcional; nota 0–100 para concluir cada exercício/música
# exigencia = "intermediario"   # opcional; SÓ se o professor pedir para fixar a régua da pontuação
```

Depois vêm os itens, cada um começando com `[[item]]`.

### Campos comuns aos itens jogáveis (exercício e música)

| campo | valores | quando usar |
|---|---|---|
| `titulo` | texto | sempre que ajudar o aluno |
| `meta` | inteiro 0–100 | se o professor der uma nota para este item |
| `exigencia` | `"iniciante"` `"intermediario"` `"avancado"` | só se pedido: fixa a régua da pontuação (tolerância de afinação/tempo) |
| `instrumento` | `"guitarra"` `"voz"` | se diferente do cabeçalho |

> **Nível × exigência:** `nivel` (só em exercício novo) é a etiqueta de dificuldade do conteúdo.
> `exigencia` é quão rígida é a correção. São independentes.

### Tipo `texto`

```toml
[[item]]
tipo = "texto"
texto = "Afine a guitarra e aqueça 5 minutos."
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

Exercícios disponíveis (`id` — nível — descrição — bpm original):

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

Se o pedido bate com um destes, **use o `id`** (com `bpm` se o andamento for outro) em vez de
descrever um exercício novo.

### Tipo `exercicio` — exercício NOVO de guitarra (escala/forma)

O OpenJam toca a forma **subindo e descendo** (ou em grupos), repetindo até a duração, sobre um
acompanhamento sintetizado (bateria, baixo e teclado), com 1 compasso de contagem, em 4/4.

```toml
[[item]]
tipo = "exercicio"
titulo = "Pentatônica de Ré na casa 10"
nivel = "intermediario"            # iniciante | intermediario | avancado
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"                      # obrigatório na prática; tem de estar entre as notas da forma
acordes = ["Dm", "C", "Bb", "C"]   # um acorde por compasso; repete em ciclo
estilo = "rock"                    # rock | pop | balada | blues | funk
bpm = 80                           # 30–260
figura = "colcheia"                # semibreve | minima | seminima | colcheia | tercina | semicolcheia
grupos = 0                         # 0 = sobe e desce; 3 = 1-2-3, 2-3-4…; 4 = grupos de 4 (2–8)
repetir = 1                        # 2 = cada nota tocada duas vezes (1–8)
compassos = 1                      # 12 = fecha em múltiplos de 12 compassos (blues); 1–32
duracao = 90                       # segundos (15–600)
objetivo = "Uma frase dizendo o que se treina."
dicas = ["Dica curta 1", "Dica curta 2"]
```

Regras da `forma`:

- É `{ corda = [casas] }`. **Corda 6 = Mi grave (a mais grossa), corda 1 = Mi agudo.** Casas de 0
  (solta) a 24. Escreva das cordas 6 para a 1.
- O programa ordena as notas pela altura sozinho; a forma precisa de pelo menos 3 notas.
- Cada casa tem de ser uma nota da escala pedida — confira na tabela abaixo. Mantenha a mão numa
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
titulo = "Riff em Mi"
nivel = "iniciante"
notas = [[6, 0], [6, 3], [5, 0], [5, 2], [6, 3], [6, 0], [5, 2], [5, 0]]
tonica = "Mi"
acordes = ["Em", "G"]
bpm = 90
figura = "colcheia"
```

### Tipo `exercicio` — vocalise NOVO (canto)

O desenho é cantado em várias tonalidades (sobe e desce meio tom), com o acorde da tonalidade no
piano.

```toml
[[item]]
tipo = "exercicio"
instrumento = "voz"
titulo = "Arpejo menor"
nivel = "iniciante"
graus = [1, 3, 5, 8, 5, 3, 1]          # graus da escala: 1 = tônica, 8 = oitava, 9 = nona; 0 = pausa
duracoes = [1, 1, 1, 1, 1, 1, 2]       # em tempos (1 = semínima, 0.5 = colcheia); MESMO tamanho de graus
escala = "menor"                       # maior | menor | menor-harmonica | dorico | mixolidio
inicio = "Lá3"                         # tônica da 1ª tonalidade, com oitava (Dó4 = dó central); padrão Dó4
tonalidades = "sobe-desce-meio-tom"    # | "sobe-desce-tom" | "fixa" | lista de semitons, ex. [0, 2, 4]
ate = 4                                # até quantos semitons acima (nos modos sobe-desce); padrão 4
pausa = 2                              # tempos de respiração entre tonalidades (opcional)
bpm = 90
```

- Graus de 1 a 15; escreva `0` para pausa (com a duração da pausa em `duracoes`).
- Para desenhos cromáticos, troque `graus` por `semitons = [0, 1, 2, 3, 4, 3, 2, 1, 0]`
  (distância em semitons da tônica).
- `inicio` entre Mi2 e Dó6. Para vozes graves, algo como `"Dó3"`; o aluno ainda pode transpor.
- Cada tonalidade ocupa um número inteiro de compassos (o resto vira pausa automaticamente).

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

### Referência musical

**Afinação padrão (guitarra):** corda 6 = Mi2, 5 = Lá2, 4 = Ré3, 3 = Sol3, 2 = Si3, 1 = Mi4.
Cada casa sobe um semitom.

**Notas no braço (casas 0 a 15):**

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

**Acordes** (`acordes` e `acorde`): cifra americana — letra `A`–`G`, acidente opcional `#` ou
`b`, e uma destas qualidades: nada (maior), `m`, `7`, `m7`, `maj7`, `dim`, `sus4`, `5`.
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

**Formas de referência** (para transportar: some o mesmo número de casas em todas):

- Pentatônica menor, forma 1, tônica na corda 6 casa N:
  `{ 6 = [N, N+3], 5 = [N, N+2], 4 = [N, N+2], 3 = [N, N+2], 2 = [N, N+3], 1 = [N, N+3] }`
  (N = 5 → Lá; N = 10 → Ré; N = 12 → Mi; N = 3 → Sol; N = 8 → Dó)
- Blues, forma 1: a pentatônica acima + `N+1` na corda 5 e `N+3` na corda 3.
- Menor natural, tônica na corda 6 casa N:
  `{ 6 = [N, N+2, N+3], 5 = [N, N+2, N+3], 4 = [N, N+2], 3 = [N-1, N, N+2], 2 = [N, N+1, N+3], 1 = [N, N+2, N+3] }`
- Maior, tônica na corda 6 casa N (dedo 2 na tônica; N ≥ 2):
  `{ 6 = [N-1, N, N+2], 5 = [N-1, N, N+2], 4 = [N-1, N+1, N+2], 3 = [N-1, N+1, N+2], 2 = [N, N+2], 1 = [N-1, N, N+2] }`
  (N = 3 → Sol; N = 8 → Dó; N = 5 → Lá)

Sempre confira o resultado na tabela do braço: todas as casas devem cair em notas da escala.

### Checklist antes de responder

- [ ] Um único bloco TOML; `titulo` no cabeçalho; pelo menos um `[[item]]`.
- [ ] Cada item tem `tipo` = `texto`, `video`, `pdf`, `exercicio` ou `musica`.
- [ ] `prazo` como data sem aspas (`2026-12-18`); `meta` inteiro 0–100.
- [ ] Exercício pronto: `id` existe na lista acima.
- [ ] Exercício novo de guitarra: cordas 1–6, casas 0–24, todas na escala, `tonica` entre as notas,
      acordes na sintaxe aceita, `grupos` menor que o número de notas.
- [ ] Vocalise: `graus` e `duracoes` com o mesmo tamanho; `escala` da lista; `inicio` com oitava.
- [ ] Arquivos (`pdf`, `musica`) com caminho relativo (`material/…`, `musicas/…`), sem `..`, e
      listados fora do bloco para o professor colocar na pasta.
- [ ] Links `https://`.

### Exemplo completo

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
