# Modo Professor

O professor tem uma tela própria, no mesmo programa e com os mesmos dados dos alunos.

![modo professor](../exemplos/preview_professor.png)

**Como abrir:** botão **Modo Professor** na tela "Quem vai estudar?" (tecla `P`), o atalho
**OpenJam Professor** (Windows e Linux) ou `python -m openjam --teacher`. `ESC` volta para a tela
dos alunos; se abriu direto no Modo Professor (atalho ou `--teacher`), `ESC` fecha o programa e `A`
vai para a tela dos alunos.

| | Cartão | O que faz |
|---|---|---|
| 1 | **Preparar música** | Junta faixas (Moises), partitura e letra num zip só, no tempo da gravação. É a ferramenta de [sincronia](../ferramentas/README.md), agora dentro do programa. |
| 2 | **Criar atividade** | Editor visual: exercícios do OpenJam, músicas, PDFs, vídeos e instruções, com prazo, meta e andamento. Gera o `.zip` em `Documentos/OpenJam Atividades`. |
| 3 | **Entregas** | Recebe o arquivo do aluno (arrastar ou abrir), mostra as notas por item e exporta uma planilha CSV. |
| 4 | **Minha turma** | Ranking, códigos, criar e editar alunos. |
| 5 | **Equipamento** | Entrada, latência, MIDI, afinador e **teste do microfone**, por instrumento. |
| 6 | **Ferramentas de aula** | Metrônomo e bases em repetição (7 progressões, 12 tons, 6 estilos). |

Arrastar um arquivo para a tela inicial também funciona: uma entrega abre em Entregas; um `.zip` de
atividade, um PDF ou uma partitura abrem no editor.

## Criar atividade

- O que você monta é conferido na hora: se um item tem problema, o aviso aparece para você.
- Arraste o `.zip` de uma atividade pronta para **editar**. A identidade é mantida, então o aluno
  que importar de novo atualiza a atividade sem perder o progresso.
- Exercícios novos (forma de guitarra, vocalises) ainda se escrevem no `atividade.toml` — ver
  [atividades.md](atividades.md). Se a atividade aberta tiver um, ele é mantido.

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
sync_tool.py        Preparar música (antes em ferramentas/sincronizar.py)
mic_test.py         teste do microfone
classroom.py        metrônomo e bases (AudioEngine.loop: repetição sem emenda)
ui.py               botões, campos de texto e avisos dessas telas
i18n.py             idiomas
cli.py              opções da linha de comando (inglês, com os nomes em português como sinônimos)
display.py          tela cheia, F11 e seletores de arquivo
```
