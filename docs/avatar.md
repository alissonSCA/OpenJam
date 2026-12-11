# Avatar, meta semanal e sequência de dias

![alunos](../exemplos/preview_perfis.png)

## O avatar

Na tela "Quem vai estudar?", `N` cria um aluno e `F2` edita. O editor tem o nome, o código, a
meta semanal e o avatar, parte por parte.

### Traços

A linha **Traço** escolhe quem desenha o avatar. Cada aluno escolhe o seu:

| traço | peças | licença |
|---|---|---|
| **OpenJam** | o desenho do próprio OpenJam (tabela abaixo) | MIT |
| **Open Peeps** | 48 cabeças/cabelos, 30 expressões, 16 barbas, 8 acessórios, 2 máscaras; cores de pele, roupa e cabelo | CC0, de Pablo Stanley |
| **Adventurer** | 45 cabelos, 26 olhos, 30 bocas, 15 sobrancelhas, 5 óculos, 6 brincos, 4 detalhes; cores de cabelo e pele | CC BY 4.0, de Lisa Wischofsky |
| **Micah** | 8 cabelos, 5 olhos, 8 bocas, 4 sobrancelhas, 3 narizes, 3 roupas, barbas, óculos, brincos; 13 cores de cabelo, roupa, óculos… | CC BY 4.0, de Micah Lanier |

![traços](../exemplos/preview_tracos.png)

- Os traços Open Peeps, Adventurer e Micah vêm do [DiceBear](https://www.dicebear.com) e são
  desenhados pelos pacotes `dicebear-core`, `dicebear-styles` e `resvg-py` (estão no
  `requirements.txt` e instalam só com pip, em Linux, Windows e macOS). Sem eles, só o traço
  OpenJam aparece, e quem já tinha escolhido outro traço é desenhado no do OpenJam.
- As linhas de peças e de cores mudam com o traço. **Fundo** e **Instrumento** valem para todos.
- As escolhas de cada traço ficam guardadas: dá para experimentar outro traço e voltar sem perder
  nada.
- O editor mostra o crédito do traço ("Traço: Adventurer, de Lisa Wischofsky (CC BY 4.0)").
- No traço OpenJam, as peças são estas:

| linha | opções |
|---|---|
| Fundo, Pele, Camiseta, Cor do cabelo | paletas de cores (a pele tem tons humanos e, para quem quiser, "Alienígena" e "Azul") |
| Cabelo | careca, curto, franja, longo, coque, rabo de cavalo, cacheado, black power, moicano, espetado |
| Olhos | normais, felizes, brilhantes, com cílios, sonolentos, piscando, estrelas, apaixonado, tonto |
| Boca | sorriso, sorrisão, tranquila, surpresa, cantando, língua de fora, assobiando, grito de rock |
| Rosto | bochechas, sardas, barba, cavanhaque, bigodão, raio de rock, nariz de palhaço |
| Óculos | redondos, quadrados, escuros, estrela do rock, coração, monóculo |
| Chapéu | boné, gorro, fone de ouvido, laço, cowboy, coroa, cartola, pirata |
| Instrumento | guitarra, teclado, bateria, tambor, microfone, violino, trompete, saxofone, banjo, acordeão, maracas, flauta, notas musicais, fone, partitura, sino — ícones do **Noto Emoji** (Google, Apache 2.0), como um adesivo no canto do avatar |

![instrumentos](../exemplos/preview_instrumentos.png)

![editor](../exemplos/preview_editor_avatar.png)

`↑ ↓` escolhem a linha. `← →` trocam a opção, e as miniaturas embaixo mostram como fica cada
uma. `R` sorteia um avatar no traço escolhido. No traço OpenJam, `SHIFT+R` faz um **sorteio
maluco**.

Há os dois estilos. Uma parte dos itens é **sóbria**, para quem quer um avatar discreto. Outra
parte é **divertida**: moicano, olhos de estrela, bigodão, óculos de coração, coroa, língua de
fora. O `R` comum escolhe quase sempre itens sóbrios. O `SHIFT+R` vai quase todo no divertido.

O avatar aparece nos cartões da tela inicial e no nome do aluno no alto do menu. Aluno sem
avatar continua com as iniciais.

## Meta semanal e sequência (inspiradas no Duolingo)

- **Meta semanal de prática:** sem meta, Tranquila (30 min), Regular (60), Firme (90), Puxada (150) ou
  Intensa (210). O avatar ganha um **anel** que vai enchendo com os minutos da semana (de segunda
  a domingo) e fica verde quando a meta é batida.
- **Sequência de dias:** a chaminha mostra quantos dias seguidos o aluno praticou pelo menos
  1 minuto. Como na "ofensiva" do Duolingo, a sequência só quebra se passar um dia inteiro sem
  praticar: enquanto o aluno ainda não praticou hoje, ela aparece apagada, esperando por ele.
- **Na tela de resultado:** "Meta da semana: 45 de 60 min" e "4 dias seguidos praticando".
  Se a meta for batida naquela música, aparece **"META DA SEMANA!"** com confete e fanfarra.

Conta como prática o tempo com a música tocando, em qualquer música ou exercício, terminando ou
não.

A sequência tem **folga semanal** e **proteções**, e há **medalhas** e um **ranking da turma**
por minutos de prática. Veja [`turma.md`](turma.md).

### Outras ideias no estilo Duolingo (ainda não feitas)

- **Itens desbloqueados por prática:** um item de avatar novo a cada X horas praticadas, ou
  pela sequência (7 dias → óculos de estrela). Isso liga o avatar ao estudo.
- **Lembrete:** um aviso do sistema no horário escolhido, se ainda não praticou hoje.
- **Revisão:** "suas notas mais desafinadas desta semana" virando um exercício curto.

## Itens novos e da época (pacotes)

Os itens não são código: são descritos num `avatar.toml`. Os que vêm com o programa estão em
`openjam/assets/avatar/avatar.toml`. Pacotes extras são um **.zip** com um `avatar.toml` e,
se quiser, imagens PNG. Para instalar, use uma destas formas:

- arraste o zip para a janela do OpenJam (na tela de alunos ou no menu);
- `python -m openjam --instalar-itens natal.zip`.

O pacote fica em `~/.local/share/openjam/avatar_itens/<id>/` e vale para todos os alunos da
máquina. Instalar de novo um pacote com o mesmo `id` o atualiza.

Os pacotes de itens valem para o traço OpenJam. Os **instrumentos** (adesivos no canto) valem
para todos os traços. Um item de época para um traço do DiceBear (um gorro no Open Peeps, por
exemplo) é uma imagem com `caixa`, posicionada para aquele traço.

**Itens da época:** com `periodo = { de = "12-01", ate = "01-06" }` (no pacote ou num item), o
item só aparece para escolher nesse período, e o período pode virar o ano. Quem já está usando o
item continua com ele depois. Durante o período, a tela de alunos avisa "Itens de avatar da
época: Natal (F2)", e o editor marca o item com uma etiqueta ("Natal · até 06/01").

Há um exemplo pronto: [`exemplos/itens_avatar/natal.zip`](../exemplos/itens_avatar/) traz gorro de
Papai Noel, chifres e nariz de rena, barba de Papai Noel e sininho.

### Formato do `avatar.toml`

```toml
id = "natal"                                  # letras minúsculas, números e -
nome = "Natal"
periodo = { de = "12-01", ate = "01-06" }     # opcional

[[item]]
id = "gorro-noel"
categoria = "chapeu"       # cabelo | olhos | boca | rosto | oculos | chapeu | instrumento
nome = "Gorro de Papai Noel"
divertido = false          # true = entra no "sorteio maluco"
formas = [
  { tipo = "poligono", pontos = [[25,28],[46,6],[62,4],[80,18],[75,28]], cor = "#d62d3a" },
  { tipo = "circulo", x = 82, y = 20, r = 5, cor = "#f5f5f5" },
  { tipo = "retangulo", x = 22, y = 24, w = 56, h = 9, raio = 4, cor = "#f5f5f5" },
]
# atras = [ ... ]          # formas desenhadas ATRÁS da cabeça (ex.: cabelo comprido)
# imagem = "gorro.png"     # ou uma imagem PNG transparente, quadrada, cobrindo a caixa toda
# caixa = { x = 62, y = 62, w = 38, h = 38 }   # … ou só nesta parte da caixa (posição e tamanho)
# selo = true              # desenhada por cima do recorte redondo, como um adesivo
```

Os instrumentos que vêm com o programa usam `imagem` + `caixa` + `selo`. Para trocar ou acrescentar
um, basta um PNG transparente e um pacote com essas três linhas: o código não muda.

A caixa vai de **0 a 100** nos dois eixos, de cima para baixo. Referências: a cabeça é uma
elipse centrada em (50, 47), com largura 50 e altura 54. Os olhos ficam em (41, 46) e (59, 46),
a boca em y ≈ 60, as orelhas em x = 25 e 75. Os ombros começam em y ≈ 80. O avatar é recortado
num círculo.

| tipo | campos |
|---|---|
| `circulo` | `x`, `y` (centro), `r` |
| `elipse` | `x`, `y` (centro), `w`, `h` |
| `retangulo` | `x`, `y` (canto de cima à esquerda), `w`, `h`, `raio` (cantos, opcional) |
| `poligono` | `pontos = [[x, y], …]` |
| `linha` | `pontos = [[x, y], …]`, `largura` |
| `arco` | `x`, `y`, `w`, `h` (como a elipse), `de`, `ate` (graus, 0 = direita, anti-horário), `largura` |

Todas aceitam `cor` e, as fechadas, `borda` (espessura; sem `borda`, a forma é preenchida).
Uma cor pode ser `"#rrggbb"` ou acompanhar as escolhas do aluno: `"$pele"`, `"$pele_sombra"`,
`"$cabelo"` ou `"$camiseta"`. Assim uma barba ou um bigode ficam da cor do cabelo dele.

A ordem de desenho, de trás para a frente, é:
1. fundo;
2. as formas `atras` de cada item;
3. ombros e cabeça;
4. rosto, olhos, boca, cabelo, óculos, chapéu e instrumento.

Créditos: os ícones de instrumentos são do [Noto Emoji](https://github.com/googlefonts/noto-emoji)
(Google, Apache 2.0), em `openjam/assets/avatar/noto/` com a licença e a lista de origem
(`NOTICE.md`).

Segurança: do zip só entram o `avatar.toml` e arquivos `.png`. Nada sai da pasta do pacote, e o
pacote inteiro é conferido antes de ser instalado (categoria, tipos de forma, cores, imagens).
