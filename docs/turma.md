# Turma: casa + escola, ranking, medalhas e sequência

O aluno pratica **em casa** e **na escola**, no computador do professor. Toda aula ele traz a
**entrega** da semana, e o professor a recebe no **mesmo aluno** da máquina dele. Assim, o
ranking da turma mostra a prática de casa e da escola somadas.

![turma](../exemplos/preview_turma.png)

## Passo a passo

**Professor (uma vez):**

1. Na tela "Quem vai estudar?", crie cada aluno (`N`). Cada um ganha um **código** de 6
   letras/números, como `K7M-Q2P`. Ele aparece no `F2` (editar) e na tela **Turma** (`T`).
2. Passe o código para o aluno.

**Aluno (uma vez, em casa):**

3. Crie o seu aluno, ou use o que já tem, e no `F2` → **Código do aluno**, digite o código que o
   professor passou. Também dá pelo terminal: `python -m openjam --perfil Ana --codigo K7M-Q2P`.

**Toda semana:**

4. **Aluno:** na aba **Estudar**, `Ctrl+E` (ou `E` dentro de uma atividade) gera a **entrega**:
   um arquivo `entrega-<aluno>-<data>.html` em `Documentos/OpenJam Entregas`. Ele mostra o
   código do aluno, a prática da semana, a sequência, as medalhas e **todas** as atividades. O
   aluno manda o arquivo ao professor (e-mail, pendrive, WhatsApp…).
5. **Professor:** arraste o arquivo para a janela do OpenJam (na tela de alunos ou no menu), ou
   use `python -m openjam --receber ~/Downloads/entrega-*.html` (aceita vários arquivos ou uma
   pasta). O OpenJam acha o aluno pelo **código** e:
   - soma a prática de casa, dia a dia, à que ele fez na escola;
   - junta as medalhas que ele ganhou em casa;
   - atualiza o avatar (o aluno monta em casa e aparece igual na escola);
   - guarda a data da última entrega.

**Nada é contado duas vezes.** Cada computador tem uma identidade, e a prática fica separada
por computador. Receber a mesma entrega de novo não muda nada. Uma entrega nova substitui a
anterior daquele computador, porque ela traz a semana inteira de novo. A entrega da escola
nunca reenvia a prática que veio de casa.

A entrega ainda serve como relatório. Ela abre em qualquer navegador, e
`--entregas PASTA [--csv turma.csv]` resume as da turma inteira, com os itens de cada
atividade.

## Tela Turma (`T`)

Fica na tela de alunos e tem **dois rankings por minutos de prática**: o da **semana** (segunda
a domingo) e o do **mês**. `TAB` troca entre os dois, e `← →` voltam para semanas ou meses
anteriores. É o esforço que conta, não a nota. Para cada aluno aparecem:

- o código;
- os minutos, numa barra com a marca da **meta semanal** (só no ranking da semana; fica
  verde quando batida);
- a **sequência** de dias e as **proteções** guardadas (escudinhos);
- quantas **medalhas** ele tem;
- quando chegou a última entrega.

Pelo terminal: `python -m openjam --turma` (mostra os dois rankings).

## Sequência, folga e proteções

Um dia conta para a sequência com pelo menos 1 minuto de prática. Um dia sem prática não quebra
a sequência se houver uma destas defesas, nesta ordem:

1. **Folga da semana:** um dia sem prática por semana (segunda a domingo) é perdoado
   automaticamente.
2. **Proteções:** cada semana com **5 dias ou mais** de prática ganha 1 proteção (guarda até
   2), que salva mais uma falta.

Dias salvos não somam na sequência, só não a quebram. "Hoje" ainda não conta como falta. O
cálculo usa só os dias praticados, então dá o mesmo resultado em qualquer computador.

## Medalhas (`C`)

`C` na tela de alunos mostra as conquistas do aluno escolhido: as ganhas e o progresso das que
faltam. Uma medalha nova aparece também na tela de resultado ("Nova medalha: Primeira hora!").

| medalha | como ganhar |
|---|---|
| Primeira música · Repertório | tocar 1 / 10 músicas ou exercícios diferentes até o fim |
| Primeira hora · Dez · Cinquenta · Cem horas | 1 / 10 / 50 / 100 horas de prática |
| Uma semana · Um mês · Cem dias | sequência de 7 / 30 / 100 dias |
| Meta cumprida · Constância | bater a meta da semana 1 / 4 vezes |
| Fim de semana musical | praticar no sábado e no domingo |
| Afinado · Perfeito · Exigente | nota 90+ / nota 100 / nota 90+ na exigência Avançado |
| Lição de casa · Aluno dedicado | completar 1 / 5 atividades |

As medalhas de prática, sequência e meta são calculadas a partir dos minutos, que viajam na
entrega. As de nota e de atividade chegam prontas na lista que a entrega traz.

## O que ainda não existe

- **Itens de avatar desbloqueados por prática** (a decidir).
- O professor **mandar** de volta para o aluno o que mudou na escola: hoje a sincronização é
  só de casa para a escola.

> Como tudo roda no computador do aluno e o código é aberto, uma entrega pode ser editada à mão.
> O ranking serve para motivar, não para avaliar.
