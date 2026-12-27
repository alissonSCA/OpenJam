# Modo Professor

O professor tem uma tela própria, no mesmo programa e com os mesmos dados dos alunos.

![modo professor](../exemplos/preview_professor.png)

**Como abrir:** botão **Modo Professor** na tela "Quem vai estudar?" (tecla `P`), o atalho
**OpenJam Professor** (Windows e Linux) ou `python -m openjam --teacher`. `ESC` volta para a tela
dos alunos; se abriu direto no Modo Professor (atalho ou `--teacher`), `ESC` fecha o programa e `A`
vai para a tela dos alunos.

| | Cartão | O que faz |
|---|---|---|
| 1 | **Preparar música** | Junta faixas (Moises), partitura e letra num zip só, no tempo da gravação; liga cada trilha à sua faixa e [divide faixas entre alunos](#preparar-música). |
| 2 | **Criar atividade** | Editor visual: exercícios do OpenJam, músicas, PDFs, vídeos e instruções, com prazo, meta e andamento. Gera o `.zip` em `Documentos/OpenJam Atividades`. |
| 3 | **Entregas** | Recebe o arquivo do aluno (arrastar ou abrir), mostra as notas por item e exporta uma planilha CSV. |
| 4 | **Minha turma** | Ranking, códigos, criar e editar alunos. |
| 5 | **Equipamento** | Entrada, latência, MIDI, afinador e **teste do microfone**, por instrumento. |
| 6 | **Ferramentas de aula** | Metrônomo, bases em repetição (7 progressões, 12 tons, 6 estilos), afinador e **[treino de acordes](#treino-de-acordes)**. |
| 7 | **Editar partitura** | Escreve ou corrige as notas de cada instrumento e ajusta a afinação. |

Arrastar um arquivo para a tela inicial também funciona: uma entrega abre em Entregas; um `.zip` de
atividade, um PDF ou uma partitura abrem no editor.

## Preparar música

![dividir uma faixa](../exemplos/preview_dividir_faixa.png)

À esquerda ficam as **trilhas da partitura**; o botão embaixo de cada uma diz que faixa da gravação ela é
("isto é a voz", "isto é a guitarra 1"). Em cima, três modos:

- **Mover tudo:** arraste a partitura ou a letra inteira, ou pare a música na 1ª nota e clique em
  **Começa aqui**.
- **Ajustar trechos:** arraste um compasso ou uma linha da letra.
- **Dividir faixa:** reparte qualquer faixa entre 2 a 4 alunos, por frase, a cada 4 compassos ou à mão.
- **Juntar trilhas…** (embaixo da lista): transforma a guitarra limpa e a distorcida numa trilha só, com o
  timbre de cada nota marcado na edição e no jogo.
- **Editar notas** (embaixo da lista): grava e abre a mesma música em [Editar partitura](#editar-partitura). Ao
  voltar, só a partitura é relida e o encaixe continua. Correções de notas de versões anteriores continuam valendo.

Manual ilustrado em PDF: [português](preparar-musicas/OpenJam-Preparar-musicas-pt.pdf) ·
[English](preparar-musicas/OpenJam-Preparing-songs-en.pdf) ·
[español](preparar-musicas/OpenJam-Preparar-canciones-es.pdf). Mudou a tela? `python
ferramentas/manual_musicas/gerar.py` refaz os três.

Passo a passo completo: [ferramentas](../ferramentas/README.md#sincronizarpy--faixas-do-moises--partitura--letra-no-lugar-certo).

## Editar partitura

![editar partitura](../exemplos/preview_editor_partitura.png)

Abre MusicXML, Guitar Pro, MIDI ou o **zip de uma música** (só a partitura de dentro muda; as faixas e a
sincronia ficam), ou começa do zero. Cada instrumento aparece como o aluno o vê.

- **Pôr uma nota:** clique. Arraste para mover, puxe a ponta direita para alongar, botão direito apaga.
- **Guitarra e baixo:** com a nota escolhida, clique na **casa** no braço, embaixo (ou digite o número).
- **Voz:** dois cliques numa nota e escreva a sílaba. `ESPAÇO` vai para a próxima; hífen continua a palavra.
- **Repetir** (`Ctrl+D`) copia as notas escolhidas para o compasso seguinte. `SHIFT` + arrastar escolhe várias.
- **Afinação** (guitarra e baixo): prontas (padrão, ½ tom abaixo, Drop D…) ou corda por corda; baixo de 4 ou 5
  cordas. *O som fica igual* refaz as casas, e a tela diz antes quantas notas não cabem e mudam de oitava;
  *as casas ficam iguais* muda o som.
- **Mudar o tom ou a oitava** (teclado e voz) e **Trocar o instrumento** (ex.: guitarra → teclado).

O editor mostra as trilhas como estão na partitura, mesmo as que foram juntadas ou divididas em Preparar música;
no jogo elas aparecem juntadas ou divididas.

Grava em MusicXML, que o MuseScore também abre. Uma música nova vai para a pasta do OpenJam e aparece no menu do
aluno. No zip, a partitura de antes fica guardada como `partitura-original`. Notas abafadas e enfeites que o OpenJam
não usa não passam para o arquivo novo.

## Criar atividade

- O que você monta é conferido na hora: se um item tem problema, o aviso aparece para você.
- Arraste o `.zip` de uma atividade pronta para **editar**. A identidade é mantida, então o aluno
  que importar de novo atualiza a atividade sem perder o progresso.
- Exercícios novos (forma de guitarra, vocalises) ainda se escrevem no `atividade.toml` — ver
  [atividades.md](atividades.md). Se a atividade aberta tiver um, ele é mantido.

## Treino de acordes

O aluno tem de acertar **X acordes em até Y segundos**: aparece um acorde de cada vez e o próximo só
vem quando ele acerta o atual. O padrão é 20 acordes em 30 segundos.

![treino de acordes](../exemplos/preview_treino_acordes.png)

O professor escolhe **quais acordes** podem aparecer (12 tons × 8 tipos, ou um grupo pronto), **quantos**
o aluno precisa acertar, **em quanto tempo**, a ordem (aleatória ou a escolhida) e se a tela mostra o
desenho ou só o nome. Há dois jeitos de usar:

- **Na aula:** Ferramentas de aula → **Treino de acordes** (tecla `C`). Começa na hora; não guarda resultado.
- **Para casa:** Criar atividade → **+ Acordes**. O item fica concluído quando o aluno acerta todos no
  tempo; o melhor resultado ("17 de 20") aparece no perfil dele e na entrega.

Serve para **guitarra** (som limpo, sem efeitos; vale qualquer posição do acorde no braço) e **teclado**
MIDI (qualquer inversão). O tempo que o programa leva para reconhecer a batida não é descontado do
aluno. No fim, a tela mostra o tempo médio de cada acorde.

**Limites medidos com guitarra sintetizada** (ainda falta medir com gravações reais): 600 de 600
batidas completas reconhecidas (sem a 1ª corda, D, Dm e Dsus4 ficam sem a nota que os define e não
valem); entre acordes do mesmo treino, 8 trocas em 348 foram aceitas por engano,
quase todas entre um acorde e a versão com sétima (A e A7). Uma corda só, ou fundamental e quinta sem a
terça, não valem.

## PIN

Num computador usado também pelos alunos, **Proteger com PIN** pede 4 números para entrar. Ele evita
a curiosidade, não é segurança: os dados do OpenJam ficam abertos no computador. Quem esquecer o PIN
apaga a linha `professor_pin` do `config.json` (o caminho aparece na tela do PIN).

## Tela cheia

O programa abre em tela cheia. `F11` alterna com a janela e a escolha fica salva; `--windowed` abre em
janela só uma vez. `ESC` volta uma tela e, na primeira, fecha o programa. Para **arrastar arquivos**,
use a janela (`F11`) ou os botões de abrir, que saem da tela cheia sozinhos enquanto o seletor está
aberto.

## Idiomas

Português, inglês e espanhol (América Latina). Troque em **PT / EN / ES**, no alto das telas de
alunos e do professor (tecla `F9`), ou com `--language en`. Na primeira vez vale o idioma do sistema.
As notas acompanham: Dó Ré Mi, C D E ou Do Re Mi. O que as pessoas escrevem (nomes, títulos, textos)
não é traduzido, e as chaves do `atividade.toml` continuam em português.

O **terminal é sempre em inglês**, e as opções ganharam nomes em inglês (`--tuner`, `--import`…). Os
nomes antigos em português (`--afinador`, `--importar`…) continuam valendo.

**Acordes e tons** aparecem em cifra nos três idiomas (Cm, G7, tom Am). Notas soltas e escalas usam o
nome da nota (Dó, Pentatônica menor de Lá).

**Para quem desenvolve:** o texto no código é o português, marcado com `tt("…")`; as traduções ficam
em `openjam/assets/locales/en.json` e `es.json`. `tests/test_idiomas.py` falha se um texto novo
ficar sem tradução. `python tests/render_telas.py PASTA` gera as capturas nos três idiomas.

## Código

```
teacher.py          tela inicial, PIN, Entregas, Minha turma, Equipamento
activity_editor.py  editor visual de atividades (grava com activities.pack)
score_editor.py     Editar partitura (a tela)
partitura.py        partitura editável: abrir, afinação, gravar MusicXML
sync_tool.py        Preparar música (antes em ferramentas/sincronizar.py)
mic_test.py         teste do microfone
classroom.py        metrônomo e bases (AudioEngine.loop: repetição sem emenda)
drill.py            treino de acordes: regras e reconhecimento (som e MIDI)
drill_screen.py     treino de acordes: escolha do professor e tela do aluno
ui.py               botões, campos de texto e avisos dessas telas
i18n.py             idiomas
cli.py              opções da linha de comando (inglês, com os nomes em português como sinônimos)
display.py          tela cheia, F11 e seletores de arquivo
```
