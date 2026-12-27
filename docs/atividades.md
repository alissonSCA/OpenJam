# Atividades do professor, alunos e recordes

O OpenJam pode ser usado em aula: o **professor** monta uma atividade, envia como um arquivo
`.zip`, e cada **aluno** importa no seu perfil, faz no seu nível e devolve uma **entrega** com os
resultados.

![atividade](../exemplos/preview_atividade.png)

## Alunos (perfis locais)

Várias pessoas podem usar o OpenJam no mesmo computador. Ao abrir, a tela **"Quem vai estudar?"**
mostra um cartão por aluno; o último que usou já vem escolhido.

| Tecla | Ação |
|---|---|
| `← →` `ENTER` | escolher e entrar (duplo clique também) |
| `N` | novo aluno |
| `F2` | editar: nome, código do aluno, traço, avatar e meta semanal (ver [`avatar.md`](avatar.md)) |
| `T` / `C` | turma (ranking) / conquistas do aluno (ver [`turma.md`](turma.md)) |
| `DEL` | apagar (pede confirmação: apaga também os recordes e as atividades) |

No menu, o aluno aparece no alto (`F6` ou clique troca). `--perfil Ana` entra direto (e cria o
aluno se não existir); `--perfis` lista os alunos.

**O que é de cada aluno:** exigência (`F4`), aba Tocar/Estudar, instrumento, avatar, meta
semanal, recordes, tempo de prática (total e por dia), atividades e o que já foi visto.
**O que é da máquina:** dispositivos de áudio e latência calibrada (dependem da interface, não
da pessoa). Na primeira vez, as preferências antigas viram o aluno **"Padrão"** — nada se perde.

Os perfis **não têm senha**: são de conveniência, não de segurança. Tudo fica em
`~/.local/share/openjam/openjam.sqlite` (ou `$XDG_DATA_HOME/openjam`; `OPENJAM_DATA` troca a
pasta) e as atividades importadas em `~/.local/share/openjam/atividades/`.

## Recordes

Toda música e todo exercício tocado **até o fim, sem pular trechos** (`→`) registra um
resultado. Ao bater o recorde, a tela final mostra **"NOVO RECORDE!"** com confete e uma
fanfarra.

![recorde](../exemplos/preview_recorde.png)

- **O primeiro resultado também é recorde.** É de propósito, como no Yousician: os alunos acham
  graça.
- **Recorde do aluno e recorde da máquina.** Quem passa o recorde de outro aluno ganha uma
  comemoração maior ("NOVO RECORDE DA MÁQUINA!" e "Você superou Ana").
- **Quando não bate:** "Faltou só 2 pontos para o seu recorde (85)!", ou o recorde atual e o da
  máquina.
- **O que conta como "a mesma música":** o conteúdo do arquivo (renomear ou mover não perde o
  recorde) + instrumento + voz/trilha + **exigência**. Um recorde no Iniciante não compete com o
  do Avançado. Transpor e oitava livre não mudam nada. No dueto, só o cantor 1 (o aluno) registra.
- **Empatar não é recorde.** A comparação é pela nota mostrada (inteira).
- **Tempo de prática, não tentativas.** O resultado mostra "Você já praticou isto por 38 min".
  O número de tentativas não aparece: repetir é o estudo, e não deve parecer fracasso.
- As listas de músicas e exercícios mostram **★ 85**, o melhor do aluno na exigência atual.

## Atividades — para o aluno

1. **Importar.** Use uma destas formas:
   - arraste o `.zip` para a janela do OpenJam;
   - na aba **Estudar**, `F7` (ou `Ctrl+O`) lista as atividades encontradas em Downloads, Área de
     Trabalho, Documentos e nas pastas da biblioteca;
   - `python -m openjam --importar atividade.zip --perfil Ana`.

   A lista do `F7` também traz os **pacotes de exercícios do OpenJam** (guitarra e canto, um
   por nível). Eles viram atividades como as do professor, mas só para quem quiser. Pelo
   terminal: `--pacotes` lista, `--importar openjam:guitarra-iniciante` importa.

   Se o professor mandar o mesmo arquivo de novo, a importação atualiza a atividade e mantém o
   progresso.
2. **Fazer.** A aba Estudar mostra **só as atividades importadas** pelo aluno, do instrumento
   escolhido (uma atividade com itens de guitarra e de canto aparece nas duas abas), com o
   prazo e quantos itens já foram feitos. `ENTER` abre o **roteiro**: os itens na ordem do professor, cada um com ✔ ou ○.

   | Tecla | Ação |
   |---|---|
   | `ENTER` | exercício/música: toca. PDF: abre no leitor do sistema. Vídeo e página interativa: abrem no navegador. Ficam marcados como vistos. |
   | `ESPAÇO` | marca/desmarca o PDF ou vídeo como visto |
   | `E` | gera a **entrega** |
   | `ESC` | volta para a lista |
   | `DEL` | (na lista) remove a atividade |

   Exercícios e músicas ficam ✔ quando a nota atinge a **meta**. Contam só os resultados
   **depois da importação**. Se o professor fixou a **exigência**, ela vale para aquele item,
   não importa o que estiver no `F4`.
3. **Entregar.** `Ctrl+E` na aba Estudar (ou `E` dentro de uma atividade) grava
   `Documentos/OpenJam Entregas/entrega-<aluno>-<data>.html`. É uma única entrega com
   **todas** as atividades (o melhor resultado de cada item, a data, o tempo praticado e o que
   foi visto) e o **progresso da semana** (prática por dia, sequência, medalhas). Mande o
   arquivo ao professor. Ele abre em qualquer navegador e, arrastado para o OpenJam do
   professor, soma a prática de casa no perfil do aluno de lá (ver [`turma.md`](turma.md)).

> Como tudo roda no computador do aluno e o código é aberto, a entrega **não tem como provar**
> que não foi alterada. Ela serve para acompanhar o estudo, não para avaliação com nota.

## Atividades — para o professor

Uma atividade é uma pasta com um `atividade.toml` e os arquivos (PDFs, partituras), compactada em
`.zip`. Há três jeitos de criar (e um quarto: anexar
[`guia-atividades-para-ia.md`](guia-atividades-para-ia.md) numa conversa com uma IA, descrever só
a parte musical e ela escreve o `atividade.toml`):

```bash
python -m openjam --nova-atividade                   # perguntas no terminal → gera o .zip
python -m openjam --modelo-atividade minha_aula      # escreve um atividade.toml comentado
python -m openjam --empacotar-atividade minha_aula   # confere tudo e gera minha_aula/../titulo.zip
```

`--empacotar-atividade` **gera cada exercício de verdade** antes de criar o zip. Assim, um erro
aparece para você e não para o aluno: corda que não existe, tônica fora da forma, arquivo
faltando, acorde desconhecido… Todos os problemas são listados de uma vez.

Para juntar as entregas da turma:

```bash
python -m openjam --entregas ~/Entregas --csv turma.csv
```

```
Semana 3 — Ana: 4/6 (gerado 2026-12-15 19:02)
   ✔ Palhetada: visto 2026-12-14 18:40
   ✔ Pentatônica menor de Lá (casa 5): nota 83 (meta 80), 22.5 min
   · Pentatônica de Ré na casa 10: nota 64 (meta 70), 9.0 min
   …
```

### O manifesto `atividade.toml`

```toml
titulo = "Semana 3 — pentatônica"
professor = "Alisson"
instrumento = "guitarra"     # voz, guitarra, baixo, teclado ou bateria (cada item pode trocar)
prazo = 2026-12-20           # opcional
descricao = "Foco na palhetada alternada."
meta = 70                    # nota para concluir (padrão 70; cada item pode trocar)
# exigencia = "intermediario"  # opcional: fixa a régua da pontuação em todos os itens
# id = "turma-a-semana-3"      # opcional: identidade para reenviar a mesma atividade

[[item]]
tipo = "texto"
texto = "Aqueça 5 min antes."

[[item]]
tipo = "video"
titulo = "Técnica de palhetada"
url = "https://youtube.com/..."

[[item]]
tipo = "pdf"
arquivo = "material/apostila.pdf"
```

Os itens aparecem **na ordem do arquivo**. Campos que valem para todos os itens jogáveis:

| campo | o que faz |
|---|---|
| `titulo` | nome no roteiro (senão o do exercício/arquivo) |
| `meta` | nota (0–100) para concluir |
| `exigencia` | `iniciante` / `intermediario` / `avancado` — fixa a régua da pontuação |
| `instrumento` | `voz`, `guitarra`, `baixo`, `teclado` ou `bateria` (senão o da atividade) |

### Atividade interativa (`html`)

```toml
[[item]]
tipo = "html"
titulo = "Quiz de intervalos"
arquivo = "material/quiz.html"
```

Uma página (quiz, jogo, material com botões) que abre no navegador do aluno e conta como vista,
como o PDF. O OpenJam não recebe nota dela. Use **um arquivo só**, com CSS, JavaScript e imagens
dentro dele: os arquivos ao lado não entram no pacote. O
[guia para IA](guia-atividades-para-ia.md) traz um modelo de quiz. Precisa do OpenJam 0.11.

### Exercício do OpenJam, com ajustes

```toml
[[item]]
tipo = "exercicio"
id = "g-penta-la"      # lista: python -m openjam --exercicios
bpm = 70               # opcional: outro andamento (recorde separado do original)
meta = 80
duracao = 60           # opcional: segundos (padrão ~90)
```

Sem `bpm`, o recorde é o mesmo do exercício nos pacotes do OpenJam.

### Exercício novo de guitarra

Os mesmos parâmetros dos exercícios do OpenJam (ver [`estudar.md`](estudar.md)):

```toml
[[item]]
tipo = "exercicio"
titulo = "Pentatônica de Ré na casa 10"
nivel = "intermediario"                # o "nível do exercício" (etiqueta e cor)
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"                          # nota dourada (vale o dobro); tem de estar na forma
acordes = ["Dm", "C", "Bb", "C"]       # um por compasso, em cifra
estilo = "rock"                        # rock, pop, balada, blues, funk
bpm = 80
figura = "colcheia"                    # semibreve, minima, seminima, colcheia, tercina, semicolcheia (ou tempos: 0.5)
grupos = 3                             # 0 = sobe e desce; 3 = 1-2-3, 2-3-4…; 4 = grupos de 4
repetir = 1                            # 2 = cada nota duas vezes (palhetada alternada)
compassos = 1                          # 12 = fecha em múltiplos de 12 compassos (blues)
objetivo = "O que se treina."
dicas = ["Um dedo por casa", "Palhetada alternada"]
```

- `forma` é `{corda = [casas]}`, com a corda 6 = Mi grave e a 1 = Mi agudo.
- Em vez de `forma`, um **riff** ou sequência fixa pode ser dado com
  `notas = [[corda, casa], …]`. A sequência é tocada como escrita e repetida até a duração.
- Sem `acordes`, o acompanhamento fica no acorde da tônica, maior ou menor conforme a terça da
  forma.

### Vocalise novo (canto)

```toml
[[item]]
tipo = "exercicio"
instrumento = "voz"
titulo = "Arpejo menor"
graus = [1, 3, 5, 8, 5, 3, 1]          # 1 = tônica, 8 = oitava, 9 = nona; 0 = pausa
duracoes = [1, 1, 1, 1, 1, 1, 2]       # em tempos (ou figura = "colcheia" para todas iguais)
escala = "menor"                       # maior, menor, menor-harmonica, dorico, mixolidio
inicio = "Lá3"                         # nota da tônica na 1ª tonalidade (padrão Dó4)
tonalidades = "sobe-desce-meio-tom"    # ou sobe-desce-tom, fixa, ou uma lista [0, 2, 4]
ate = 4                                # até quantos semitons acima (sobe-desce)
pausa = 2                              # tempos de respiração entre as tonalidades
bpm = 90
```

`semitons = [0, 1, 2, 3, 4, 3, 2, 1, 0]` substitui `graus` para desenhos cromáticos. O
acompanhamento é o piano dos vocalises, com o acorde de cada tonalidade.

### Treino de acordes (guitarra e teclado)

```toml
[[item]]
tipo = "acordes"
acordes = ["C", "G", "Am", "Em", "D"]  # pelo menos 2, em cifra
quantidade = 20                        # quantos acertar (padrão 20)
segundos = 30                          # em até quantos segundos (padrão 30)
ordem = "aleatoria"                    # ou "fixa": na ordem da lista, em roda
desenho = true                         # false = mostra só o nome do acorde
# instrumento = "teclado"              # padrão: o da atividade (senão, guitarra)
```

O próximo acorde só aparece quando o atual soa certo. O item fica concluído quando o aluno acerta a
quantidade pedida dentro do tempo (a `meta` não se aplica). Tipos aceitos: maior, `m`, `7`, `m7`,
`maj7` (ou `7M`), `sus4`, `5` e `dim`. Precisa do OpenJam com o treino de acordes: versões anteriores
recusam a atividade inteira.

### Partitura ou música (MuseScore, Guitar Pro, MIDI…)

```toml
[[item]]
tipo = "musica"
arquivo = "musicas/riff_semana3.gp"    # .gp/.gp5, .musicxml/.mxl, .mid, UltraStar .txt, pasta/zip de faixas, áudio
trilha = 1                             # qual trilha ou voz o aluno toca
andamento = 0.8                        # opcional: 80% da velocidade (ou bpm = 70)
meta = 75
# audio = "musicas/playback.mp3"       # opcional: acompanhamento gravado
# letra = "musicas/letra.lrc"          # opcional: letra sincronizada
```

Tudo o que o OpenJam abre funciona aqui. Do Guitar Pro vêm a tablatura, as técnicas e a banda
sintetizada com as outras trilhas. **Andamento** só muda em partituras (MuseScore, Guitar Pro,
MIDI, UltraStar sem mp3): a banda é sintetizada das notas. Se houver áudio gravado
(acompanhamento ou faixas), a música toca no andamento original e o aluno é avisado.

### O que o pacote pode ter

Partituras, áudio, PDF, `.lrc`, imagens, `.md` e páginas `.html`. O OpenJam não executa nada do
pacote; o JavaScript de uma página roda só no navegador, e pode acessar a internet como qualquer
site. **Importe apenas atividades de quem você conhece.** Na importação, o OpenJam:

- recusa caminhos que saem da pasta (`../`, absolutos) e links simbólicos;
- ignora outros arquivos (um `.py` no zip nunca é extraído nem executado);
- aceita no máximo 300 arquivos e 500 MB descompactados;
- só abre links `http(s)` e só abre fora do programa o que o aluno pediu com `ENTER`.

O zip pode ter o `atividade.toml` na raiz ou dentro de uma pasta (como sai quando se compacta a
pasta inteira).

## Arquitetura

```
store.py           SQLite: perfis, resultados (recordes), prática, atividades, vistos, hash das músicas
profile_screen.py  tela "Quem vai estudar?"
session.py         liga uma partida ao aluno: o que tocar, exigência, onde guardar o resultado
celebrate.py       comemoração do recorde: textos, confete, fanfarra (AudioEngine.play_sfx)
activities.py      manifesto, exercícios novos, importação segura, roteiro, entrega, ferramentas do professor
```

O `App` chama `on_finish(app)` uma vez, quando a música termina sem trechos pulados. O
`session.attach` registra o resultado do cantor 1 e devolve o `Outcome`, que vira a
`Celebration` na tela de resultado. O tempo de prática conta só com o relógio rodando e é gravado
no fim e ao sair (`session.flush_practice`).
