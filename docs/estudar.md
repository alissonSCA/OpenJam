# Modo Estudar — exercícios com nível e backing track

O menu tem duas abas: **Tocar** (a biblioteca de músicas) e **Estudar** (exercícios gerados pelo
OpenJam). `F1` alterna; a escolha fica salva (`"modo"` em `~/.config/openjam/config.json`).

## Princípios

- **Exercício é música.** Cada exercício vira uma `Song` (`Exercise.build()`), então tablatura,
  piano-roll, pontuação (`PluckScorer` / `Scorer`), exigência (F4), latência calibrada, voz-guia e
  tela de resultado funcionam sem código novo.
- **Dois "níveis" diferentes.** O *nível do exercício* (Iniciante / Intermediário / Avançado) diz
  o que se toca: figura rítmica, andamento, tamanho da forma. A *exigência* (F4, botão
  "Exigência" — antes "Nível") diz quão dura é a régua da pontuação. Combinam-se livremente: um
  exercício iniciante com exigência avançada treina precisão; um avançado com exigência
  iniciante, só o desenho.
- **Na guitarra, a forma importa.** As notas já trazem corda e casa (`Note.string`/`fret`), na
  forma ensinada; `assign_frets` só entra nos arpejos. A **tônica é nota dourada** (vale o dobro e
  tem anel dourado na tablatura).
- **No canto, a tessitura é do cantor.** Escritos a partir do Dó4 com oitava livre ligada; `[` `]`
  transpõem e o acompanhamento é refeito no tom novo (`Song.backing_fn`).

## Níveis

| Nível | Guitarra | Canto |
|---|---|---|
| Iniciante | semínimas (ou colcheias lentas), 70–85 bpm, uma forma só | notas longas, graus conjuntos, terças |
| Intermediário | colcheias, sequências (grupos de 3), escalas de 7 notas, modos | arpejos, escala inteira, saltos de 5ª e 8ª, menor |
| Avançado | semicolcheias e tercinas, 3 notas por corda, arpejos que mudam com o acorde | colcheias rápidas (9 notas), salto + descida, cromática |

## Guitarra

| id | Nível | Exercício | Resumo | bpm | Acompanhamento | Acordes |
|---|---|---|---|---|---|---|
| `g-penta-mi` | Iniciante | Pentatônica menor de Mi (aberta) | Escala pentatônica · cordas soltas · rock em Mi menor | 70 | rock | Em D C |
| `g-penta-la` | Iniciante | Pentatônica menor de Lá (casa 5) | Forma 1 da pentatônica · rock em Lá menor | 80 | rock | Am G F |
| `g-maior-sol` | Iniciante | Escala maior de Sol (aberta) | Escala maior · duas oitavas · pop em Sol | 85 | pop | G D Em C |
| `g-penta-la-dupla` | Iniciante | Palhetada alternada na pentatônica | Pentatônica de Lá · cada nota 2× em colcheias · rock em Lá menor | 70 | rock | Am G F |
| `g-penta-la-3` | Intermediário | Pentatônica de Lá em grupos de 3 | Sequência 1-2-3, 2-3-4… em colcheias · rock em Lá menor | 90 | rock | Am G F |
| `g-blues-la` | Intermediário | Escala blues de Lá | Pentatônica + blue note (Mi♭) · blues em Lá, 12 compassos | 90 | blues | A7 D7 E7 |
| `g-menor-la` | Intermediário | Escala menor natural de Lá | Modo eólio · casa 5 · balada em Lá menor | 85 | balada | Am F C G |
| `g-dorico-mi` | Intermediário | Modo dórico de Mi (funk) | Dórico · posição aberta · funk em Mi menor (Em7–A7) | 95 | funk | Em7 A7 |
| `g-penta-la-4` | Avançado | Pentatônica de Lá em grupos de 4 | Sequência em semicolcheias · rock em Lá menor | 80 | rock | Am G F |
| `g-maior-sol-3npc` | Avançado | Escala maior de Sol — 3 notas por corda | Tercinas · do 3º ao 10º traste · pop/rock em Sol | 90 | pop | G Em C D |
| `g-arpejos` | Avançado | Arpejos que seguem os acordes | Am · G · F · E em colcheias · rock em Lá menor | 90 | rock | Am G F E |
| `g-harmonica-la` | Avançado | Escala menor harmônica de Lá | Semicolcheias · casa 5 · Am–Dm–E7 (clima neoclássico) | 75 | rock | Am Dm E7 |

As formas (casas por corda) estão em `exercises.py` (`PENTA_LA_5`, `BLUES_LA_5`, …); o teste
`test_formas_da_guitarra_estao_na_escala_e_em_ordem` confere que cada forma contém exatamente as
notas da escala, sobe sem repetir e que a Song respeita a corda/casa.

## Canto

| id | Nível | Exercício | Resumo | bpm | Acompanhamento | Acordes |
|---|---|---|---|---|---|---|
| `v-notas-longas` | Iniciante | Notas longas | Dó Ré Mi Fá Sol · 3 tempos cada, com respiração | 72 | piano | C |
| `v-cinco-notas` | Iniciante | Escala de 5 notas | 1-2-3-4-5-4-3-2-1 · sobe meio tom a cada vez | 90 | piano | C C♯ D E♭ |
| `v-tercas` | Iniciante | Terças | Dó-Mi, Ré-Fá, Mi-Sol… subindo e descendo | 80 | piano | C |
| `v-arpejo` | Intermediário | Arpejo maior | 1-3-5-8-5-3-1 · sobe meio tom a cada vez | 100 | piano | C C♯ D E♭ E |
| `v-escala-maior` | Intermediário | Escala maior completa | Uma oitava, subindo e descendo · Dó e Ré maior | 90 | piano | C D |
| `v-quintas-oitavas` | Intermediário | Quintas e oitavas | 1-5-1-8-1 · sobe meio tom a cada vez | 84 | piano | C C♯ D E♭ |
| `v-menor` | Intermediário | Escala menor natural | Lá menor · uma oitava, subindo e descendo | 84 | piano | Am |
| `v-nove-notas` | Avançado | Escala de 9 notas (agilidade) | 1 a 9 e de volta em colcheias · sobe meio tom | 100 | piano | C C♯ D E♭ |
| `v-oitava-desce` | Avançado | Salto de oitava e descida | 1-8-7-6-5-4-3-2-1 · sobe meio tom | 96 | piano | C C♯ D E♭ |
| `v-cromatica` | Avançado | Escala cromática | Dó a Sol de meio em meio tom · subindo e descendo | 72 | piano | C D |

Os vocalises "sobem meio tom": o mesmo desenho em várias tonalidades, cada uma num número inteiro
de compassos, com o acorde da tonalidade embaixo (estilo `piano`: acorde + baixo, sem bateria; na
contagem soa o primeiro acorde, para o cantor ouvir o tom antes de entrar).

## Acompanhamento (`backing.py`)

Uma cifra por compasso (4/4) → bateria + baixo + teclado, só NumPy, ~0,1 s para 30 s de música.

| Estilo | Bateria | Baixo | Teclado |
|---|---|---|---|
| rock | bumbo 1 e 3, caixa 2 e 4, chimbal em colcheias | colcheias na fundamental | mínimas |
| pop | bumbo sincopado | 1, "e" do 2, 3 e quinta no 4 | sincopado |
| balada | leve, chimbal em semínimas | fundamental e quinta em mínimas | acorde longo |
| blues | como o rock | boogie 1-3-5-6 | 1, "e" do 2, "e" do 3 |
| funk | chimbal em semicolcheias, notas-fantasma | sincopado com oitava | "stabs" curtos |
| piano | — | semibreve | acorde longo (para o canto) |

Antes do 1º compasso há 4 batidas de baqueta; o último compasso é um acorde só, deixando soar
(na guitarra ele volta à tônica). A faixa de metrônomo (`click_track`) começa muda (tecla `M`).

## Criar um exercício

```python
# guitarra: uma forma {corda: [casas]}, a tônica, a progressão e o desenho
_gx("g-minha", "intermediario", "Título", "resumo na lista", "objetivo", ["dica 1", "dica 2"],
    bpm=90, style="rock", shape={6: [5, 8], 5: [5, 7], ...}, root_pc=9,
    chords=["Am", "G", "F", "G"], make=lambda s: _gitems(up_down(s), 0.5), order=14)

# canto: graus da escala (1 = tônica, 8 = oitava; None = pausa), durações em tempos, tonalidades
_vx("v-meu", "iniciante", "Título", "resumo", "objetivo", ["dica"], 80, "Dó Mi Sol …",
    lambda: _vocal([1, 3, 5, 3, 1], [1, 1, 1, 1, 4], keys=[0, 1, 2]), order=4)
```

## Ideias para depois

- **Chamada e resposta**: o OpenJam toca uma frase, você repete (canto e guitarra).
- **Improviso livre**: compassos sem notas escritas, pontuados por "nota da escala no tempo".
- **Progressão**: liberar o próximo exercício com nota ≥ 80; subir o andamento a cada acerto.
- **Bends e vibrato** (etapa 4 da guitarra) como exercícios próprios.
