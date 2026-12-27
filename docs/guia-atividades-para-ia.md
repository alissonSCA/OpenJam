# Guia para gerar atividades do OpenJam com uma IA

Vale para o **OpenJam 0.11 ou mais novo** (antes disso não existe o item `html`, e uma atividade
com ele é recusada). Professor e alunos precisam dessa versão.

## Para o professor

Anexe este arquivo numa conversa com um assistente de IA e cole o pedido abaixo, preenchido.
Escreva só a parte musical. Apague as linhas que não usar.

```text
Siga o guia anexo e crie uma atividade do OpenJam.
Título:
Meu nome:
Instrumento (voz, guitarra, baixo, teclado ou bateria):
Nível da turma (iniciante, intermediário ou avançado):
Prazo (dia/mês/ano):
Nota para concluir (0 a 100):
Itens, na ordem em que o aluno deve fazer:
1.
2.
3.
Arquivos que tenho (PDF, partituras) e o nome de cada um:
Links de vídeo:
Quiz interativo (assunto, quantas perguntas, com ou sem som):
```

Depois que a IA responder:

1. Crie uma pasta (ex.: `semana4`) e salve nela o texto recebido com o nome **`atividade.toml`**.
   Se vier também uma página, salve com o nome indicado (ex.: `material/quiz.html`).
2. Coloque dentro da pasta os arquivos que a IA listar, nas subpastas e com os nomes indicados.
3. Gere o `.zip` de um destes dois jeitos:
   - **no terminal:** `openjam --empacotar-atividade semana4` (pelo código-fonte:
     `python -m openjam --empacotar-atividade semana4`). Ele lista **todos** os erros;
   - **sem terminal:** compacte a pasta em `.zip`, abra o **Modo Professor** e arraste o `.zip`
     para a janela. Ele mostra um erro de cada vez.
4. Se aparecer erro, cole a mensagem na conversa e peça a correção.
5. **Toque cada item uma vez** antes de enviar. A conferência não abre as partituras: trilha
   errada ou arquivo corrompido só aparecem tocando. Abra cada `.html` no navegador, ouça os
   sons e **confira as respostas**: o OpenJam não verifica o conteúdo da página.
6. Mande o `.zip` aos alunos.

---

# Instruções para a IA

Siga esta seção à risca. **Copie os modelos e as tabelas; não invente nem calcule de cabeça o
que já está pronto aqui.**

## 1. Sua tarefa

Escrever o conteúdo de um arquivo `atividade.toml` (formato TOML) com o que o professor pediu.

## 2. Passo a passo

1. Descubra o **instrumento**. Se o professor não disse, pergunte e pare.
2. Faça a lista dos itens, **na ordem pedida**. Não acrescente exercícios que não foram pedidos.
3. Para cada item, escolha o tipo na tabela da seção 5.
4. Copie o modelo daquele tipo (seção 7) e troque apenas os valores.
5. Preencha o que o professor não disse com os valores da seção 6.
6. Confira a lista da seção 11.
7. Responda no formato da seção 3.

## 3. Formato da resposta

Exatamente estas partes, nesta ordem, sem mais nada:

1. **Um bloco de código** `toml` com o arquivo inteiro.
   Para cada item `html`, em seguida: o caminho do arquivo (ex.: `material/quiz.html`) e um bloco
   de código `html` com a página inteira.
2. **Arquivos para colocar na pasta:** um caminho por linha (ou "nenhum").
3. **Suposições:** o que você decidiu sozinho ou não conseguiu fazer como pedido (ou "nenhuma").

Só há **mais de um bloco `toml`** quando o pedido for para vários instrumentos: faça um arquivo
completo para cada instrumento.

## 4. Regras que nunca podem ser quebradas

1. Use **só** os tipos, campos e valores deste guia. O OpenJam **ignora em silêncio** um campo
   que não conhece: se você inventar um, não haverá erro e a atividade sairá errada.
2. `tipo`, `instrumento`, `figura`, `nivel`, `estilo` e `escala` são escritos em minúsculas,
   sem acento: `musica`, `voz`, `seminima`, `intermediario`.
3. O instrumento do canto é `"voz"` (não `"canto"`, não `"violao"`).
4. Texto vai entre aspas. Número vai **sem** aspas: `meta = 75`, `bpm = 80`.
5. `prazo` é uma data sem aspas, ano-mês-dia: `prazo = 2026-12-18`.
6. Todos os campos do cabeçalho vêm **antes** do primeiro `[[item]]`.
7. Cada item começa com uma linha `[[item]]` (dois colchetes).
8. `forma` é escrita numa **única linha**.
9. Não repita o mesmo campo duas vezes no mesmo item.
10. Não invente links, nomes de arquivo, números de trilha nem `id` de exercício.
11. Textos para o aluno em português, curtos, falando diretamente com ele.

## 5. Qual tipo usar

| o professor pede | tipo | observação |
|---|---|---|
| um recado, instrução, "afine antes" | `texto` | |
| um vídeo | `video` | precisa do link |
| uma apostila, um PDF | `pdf` | precisa do arquivo |
| quiz, perguntas, atividade interativa, treino de ouvido com perguntas | `html` | você escreve a página (7.10) |
| um exercício que já está na lista da seção 8 | `exercicio` com `id` | **prefira sempre este** |
| escala ou riff novo na **guitarra** | `exercicio` com `forma` ou `notas` | |
| escala, intervalo ou arpejo novo no **canto** | `exercicio` com `graus` ou `semitons` | |
| treinar troca de acordes contra o relógio | `acordes` | só guitarra ou teclado |
| música, partitura, arquivo do MuseScore/Guitar Pro/MIDI | `musica` | precisa do arquivo |

O que cada instrumento aceita:

| item | voz | guitarra | baixo | teclado | bateria |
|---|---|---|---|---|---|
| `texto`, `video`, `pdf`, `html`, `musica` | sim | sim | sim | sim | sim |
| exercício pronto (`id`) | `v-…` | `g-…` | **não há** | `k-…` | `d-…` |
| exercício novo | `graus`/`semitons` | `forma`/`notas` | **não há** | **não há** | **não há** |
| `acordes` | não | sim | não | sim | não |

**Se o pedido não couber na tabela** (ex.: escala nova no baixo ou no teclado, ritmo novo na
bateria, ritmos diferentes por nota, compasso 3/4, outra afinação): **não invente**. Peça ao
professor uma partitura e use `musica`, ou use o exercício pronto mais próximo. Diga isso nas
suposições.

## 6. O que fazer quando o professor não disser

| nível | `bpm` | `figura` | `meta` |
|---|---|---|---|
| iniciante | 70 | `seminima` | 70 |
| intermediário (ou nível não informado) | 80 | `colcheia` | 70 |
| avançado | 100 | `colcheia` | 80 |

- `duracao`: não escreva (o padrão é 90 segundos).
- `exigencia`: **não escreva**, a não ser que o professor peça para fixar o rigor da correção.
- `estilo`: não escreva (`rock` na guitarra, `piano` no canto). Para blues, `estilo = "blues"`.
- `prazo`: sem prazo, não escreva o campo.
- `trilha`: sem número informado, não escreva.

`nivel` é a etiqueta de dificuldade de um exercício novo. `exigencia` é o rigor da correção.
São coisas diferentes.

## 7. Modelos para copiar

### 7.1 Cabeçalho (início do arquivo, uma vez só)

```toml
id = "guitarra-semana-4"
titulo = "Semana 4 — blues"
professor = "Alisson"
instrumento = "guitarra"
prazo = 2026-12-18
descricao = "Blues em Lá: escala e riff."
meta = 70
```

- `titulo`: obrigatório.
- `id`: escreva sempre, em minúsculas e com hífens (instrumento + tema + semana). Se o professor
  corrigir a atividade e reenviar com o **mesmo** `id`, o progresso do aluno é mantido. Atividade
  nova, `id` novo. Não comece com `openjam-`.
- `instrumento`: `voz`, `guitarra`, `baixo`, `teclado` ou `bateria`.

Campos aceitos em qualquer item tocável (`exercicio`, `musica`, `acordes`): `titulo`,
`instrumento`, `exigencia` (`iniciante`, `intermediario`, `avancado`). `meta` (0 a 100) vale em
`exercicio` e `musica`.

### 7.2 Recado

```toml
[[item]]
tipo = "texto"
texto = "Afine o instrumento e aqueça 5 minutos."
```

### 7.3 Vídeo e PDF

```toml
[[item]]
tipo = "video"
titulo = "Como palhetar"
url = "https://www.youtube.com/watch?v=abc123"

[[item]]
tipo = "pdf"
titulo = "Apostila — capítulo 2"
arquivo = "material/apostila.pdf"
```

Sem link do professor, use uma busca,
`https://www.youtube.com/results?search_query=palhetada+alternada`, e avise nas suposições.

### 7.4 Exercício pronto

```toml
[[item]]
tipo = "exercicio"
id = "g-penta-la"
bpm = 70
meta = 75
```

`bpm` (30 a 260), `meta`, `duracao` (15 a 600 segundos) e `titulo` são opcionais. O instrumento
vem do `id`: não escreva `instrumento`.

### 7.5 Exercício novo de guitarra: escala (`forma`)

```toml
[[item]]
tipo = "exercicio"
instrumento = "guitarra"
titulo = "Pentatônica de Ré na casa 10"
nivel = "intermediario"
forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }
tonica = "Ré"
acordes = ["Dm", "C", "Bb", "C"]
bpm = 80
figura = "colcheia"
grupos = 3
objetivo = "Subir e descer a pentatônica em grupos de 3."
dicas = ["Um dedo por casa", "Palhetada alternada"]
```

- **Pegue `forma` e `acordes` nas tabelas da seção 9.** `tonica` é a nota da linha escolhida.
- O programa toca a forma subindo e descendo e repete até o fim.
- `grupos`: 0 ou ausente = sobe e desce; 3 = 1-2-3, 2-3-4…; 4 = grupos de 4. Máximo 8.
- `repetir = 2`: toca cada nota duas vezes (de 1 a 8).
- `compassos = 12`: fecha em blocos de 12 compassos. Use no blues.
- `figura`: `semibreve`, `minima`, `seminima`, `colcheia`, `tercina` ou `semicolcheia`.
- `estilo`: `rock`, `pop`, `balada`, `blues`, `funk` ou `piano`.
- `acordes`: um por compasso; a lista se repete.

### 7.6 Exercício novo de guitarra: riff (`notas`)

Use `notas` **no lugar de** `forma`, para uma sequência tocada exatamente na ordem escrita.
Cada par é `[corda, casa]`. Corda 6 = a mais grossa (Mi grave); corda 1 = a mais fina.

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

Todas as notas têm a mesma duração. Sem pausas e sem acordes dedilhados juntos.

### 7.7 Exercício novo de canto

```toml
[[item]]
tipo = "exercicio"
instrumento = "voz"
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
```

- `graus`: 1 = tônica, 8 = oitava; de 1 a 15; 0 = pausa.
- `duracoes`: em tempos (1 = semínima, 0.5 = colcheia). **Conte: tem de ter a mesma quantidade
  de números que `graus`.** Se todas as notas são iguais, apague `duracoes` e escreva
  `figura = "seminima"`.
- `escala`: `maior`, `menor`, `menor-harmonica`, `dorico` ou `mixolidio`.
- `inicio`: primeira tônica **com o número da oitava**, entre `Mi2` e `Dó6`. Na dúvida, `Dó4`.
- `tonalidades`: `"sobe-desce-meio-tom"`, `"sobe-desce-tom"`, `"fixa"`, ou uma lista de semitons
  como `[0, 2, 4]` (até 30 valores, de -12 a 12).
- `ate`: quantos semitons sobe antes de voltar (só nos modos "sobe-desce"). `pausa`: tempos para
  respirar entre tonalidades.

Para pentatônica, blues ou cromatismo, troque `graus` por `semitons` (distância da tônica) e
apague `duracoes`:

| desenho (sobe e desce) | copie esta linha |
|---|---|
| pentatônica menor | `semitons = [0, 3, 5, 7, 10, 12, 10, 7, 5, 3, 0]` |
| pentatônica maior | `semitons = [0, 2, 4, 7, 9, 12, 9, 7, 4, 2, 0]` |
| blues | `semitons = [0, 3, 5, 6, 7, 10, 12, 10, 7, 6, 5, 3, 0]` |
| cromática até a 5ª | `semitons = [0, 1, 2, 3, 4, 5, 6, 7, 6, 5, 4, 3, 2, 1, 0]` |

Outros pedidos comuns, com `escala = "maior"`:

| desenho | copie esta linha |
|---|---|
| 5 notas | `graus = [1, 2, 3, 4, 5, 4, 3, 2, 1]` |
| escala de uma oitava | `graus = [1, 2, 3, 4, 5, 6, 7, 8, 7, 6, 5, 4, 3, 2, 1]` |
| terças | `graus = [1, 3, 2, 4, 3, 5, 4, 6, 5, 7, 6, 8]` |
| arpejo | `graus = [1, 3, 5, 8, 5, 3, 1]` |
| saltos de quinta e oitava | `graus = [1, 5, 1, 8, 1]` |

### 7.8 Treino de acordes

O aluno precisa acertar os acordes um atrás do outro, contra o relógio.

```toml
[[item]]
tipo = "acordes"
instrumento = "guitarra"
titulo = "Trocas em Sol"
acordes = ["G", "C", "D", "Em"]
quantidade = 20
segundos = 60
ordem = "aleatoria"
desenho = true
```

- `acordes`: pelo menos 2 **diferentes**.
- `quantidade`: 1 a 200 (padrão 20). `segundos`: 5 a 600 (padrão 30).
- `ordem`: `aleatoria` ou `fixa`. `desenho`: `true` mostra o desenho do acorde, `false` só o nome.
- Sem `meta`: conclui quem acerta a quantidade dentro do tempo.
- Só `guitarra` ou `teclado` (no teclado, exige teclado MIDI).
- Iniciante: comece com 2 ou 3 acordes, `quantidade = 10`, `segundos = 60`.

### 7.9 Música ou partitura

```toml
[[item]]
tipo = "musica"
titulo = "Turnaround em Mi"
arquivo = "musicas/turnaround.gp"
trilha = 2
andamento = 0.7
meta = 70
```

- `arquivo`: `.gp`, `.gp3`, `.gp4`, `.gp5`, `.gpx`, `.musicxml`, `.mxl`, `.xml`, `.mid`,
  `.midi`, `.txt` (UltraStar), `.wav`, `.mp3`, `.ogg`, `.flac`, `.m4a`, `.opus` ou `.zip` de
  faixas separadas.
- `trilha`: posição da parte dentro do arquivo (a primeira é 1). Só escreva se o professor disse.
  Sem `trilha`, o OpenJam escolhe a primeira parte do instrumento; para voz, a primeira.
- `andamento`: fração da velocidade, de 0.25 a 2.0 (0.7 = 70%). Ou use `bpm`. Não os dois.
  Não funciona em arquivo com áudio gravado.
- Opcionais: `audio = "musicas/playback.mp3"`, `letra = "musicas/letra.lrc"`.
- Use o nome do arquivo **exatamente** como o professor informou.

### 7.10 Atividade interativa (`html`)

Uma página que abre no navegador do aluno. No `atividade.toml`:

```toml
[[item]]
tipo = "html"
titulo = "Quiz: terça maior ou menor"
arquivo = "material/quiz.html"
```

- O item fica concluído quando o aluno **abre** a página. O OpenJam **não recebe a nota** do
  quiz: não escreva `meta` e não prometa isso ao professor.
- Cada quiz é um arquivo, com um nome diferente (`material/quiz-intervalos.html`).

**Copie o modelo abaixo inteiro** e mude **só** o `TITULO` e a lista `PERGUNTAS`.

- `opcoes`: de 2 a 4 respostas, todas diferentes. O modelo não embaralha: varie a posição da certa.
- `certa`: o texto **idêntico** ao de uma das `opcoes`.
- `explicacao`: uma frase curta.
- `notas` (só se a pergunta tem som): letras `C D E F G A B`, `#` ou `b` se preciso, e a oitava:
  `"C4"` é o Dó central. Dó=C, Ré=D, Mi=E, Fá=F, Sol=G, Lá=A, Si=B. Tocam uma após a outra; com
  `juntas: true`, ao mesmo tempo (acorde).
- Pergunta com som não pode dizer a resposta no texto.
- Antes de responder, **refaça a conta de cada pergunta com som** (quantos semitons há entre as
  notas).

```html
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Quiz</title>
<style>
body{font-family:system-ui,sans-serif;background:#14161f;color:#eef;max-width:640px;margin:0 auto;padding:24px 16px;font-size:18px}
button{display:block;width:100%;margin:8px 0;padding:14px;font-size:18px;border:0;border-radius:10px;background:#2b3050;color:#eef;cursor:pointer;text-align:left}
button:disabled{cursor:default}
button.certa{background:#1f7a46} button.errada{background:#9a3030}
button.som,button.acao{background:#f5c542;color:#222;font-weight:bold;text-align:center}
.mudo{color:#99a;font-size:15px}
</style>
</head>
<body>
<h1 id="titulo"></h1>
<div id="tela"></div>
<script>
// ====== MUDE SÓ ESTA PARTE ======
const TITULO = "Ouvido: terça maior ou menor?";
const PERGUNTAS = [
  { pergunta: "Que intervalo você ouviu?", notas: ["C4", "E4"],
    opcoes: ["Terça maior", "Terça menor"], certa: "Terça maior",
    explicacao: "Dó e Mi: 4 semitons." },
  { pergunta: "Que intervalo você ouviu?", notas: ["A3", "C4"],
    opcoes: ["Terça maior", "Terça menor"], certa: "Terça menor",
    explicacao: "Lá e Dó: 3 semitons." },
  { pergunta: "Quantos tempos dura uma mínima no compasso 4/4?",
    opcoes: ["1", "2", "4"], certa: "2",
    explicacao: "A mínima vale 2 tempos." }
];
// ====== NÃO MUDE DAQUI PARA BAIXO ======
let audio, numero = 0, acertos = 0;
const tela = document.getElementById("tela");
document.getElementById("titulo").textContent = TITULO;
document.title = TITULO;

function el(tipo, texto, classe) {
  const e = document.createElement(tipo);
  e.textContent = texto;
  if (classe) e.className = classe;
  tela.appendChild(e);
  return e;
}
function frequencia(nota) {
  const m = /^([A-G])([#b]?)(\d)$/.exec(nota);
  const semi = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 }[m[1]]
    + (m[2] === "#" ? 1 : m[2] === "b" ? -1 : 0);
  return 440 * Math.pow(2, (semi + 12 * (Number(m[3]) + 1) - 69) / 12);
}
function tocar(notas, juntas) {
  audio = audio || new AudioContext();
  audio.resume();
  notas.forEach(function (nota, i) {
    const t = audio.currentTime + 0.05 + (juntas ? 0 : i * 0.7);
    const osc = audio.createOscillator(), vol = audio.createGain();
    osc.type = "triangle";
    osc.frequency.value = frequencia(nota);
    vol.gain.setValueAtTime(0.25, t);
    vol.gain.exponentialRampToValueAtTime(0.001, t + 1.2);
    osc.connect(vol).connect(audio.destination);
    osc.start(t);
    osc.stop(t + 1.25);
  });
}
function mostrar() {
  tela.textContent = "";
  if (numero >= PERGUNTAS.length) {
    el("h2", "Você acertou " + acertos + " de " + PERGUNTAS.length + ".");
    el("p", "Feche esta página e volte ao OpenJam.");
    el("button", "Fazer de novo", "acao").onclick = function () { numero = 0; acertos = 0; mostrar(); };
    return;
  }
  const p = PERGUNTAS[numero];
  el("p", "Pergunta " + (numero + 1) + " de " + PERGUNTAS.length, "mudo");
  el("h2", p.pergunta);
  if (!p.opcoes.includes(p.certa)) el("p", "ERRO: \"certa\" não está em \"opcoes\".");
  if (p.notas) el("button", "▶ Ouvir", "som").onclick = function () { tocar(p.notas, p.juntas); };
  const botoes = p.opcoes.map(function (opcao) { return el("button", opcao); });
  botoes.forEach(function (botao) {
    botao.onclick = function () {
      botoes.forEach(function (b) {
        b.disabled = true;
        if (b.textContent === p.certa) b.className = "certa";
      });
      if (botao.textContent === p.certa) acertos++;
      else botao.className = "errada";
      el("p", (botao.textContent === p.certa ? "Acertou! " : "Não foi dessa vez. ") + (p.explicacao || ""));
      el("button", "Continuar", "acao").onclick = function () { numero++; mostrar(); };
    };
  });
}
mostrar();
</script>
</body>
</html>
```

**Outro tipo de atividade** (ligar colunas, arrastar, jogo): só se o professor pedir. A página
tem de ser **um único arquivo**, com CSS e JavaScript dentro dele, sem nada da internet (nem
bibliotecas, fontes ou imagens por link), em português, sem pedir nome ou dados do aluno e sem
enviar nada a ninguém.

## 8. Exercícios prontos (`id`)

**Canto**

| id | nível | exercício | bpm |
|---|---|---|---|
| `v-notas-longas` | iniciante | Dó Ré Mi Fá Sol, notas longas com respiração | 72 |
| `v-cinco-notas` | iniciante | Escala de 5 notas, sobe e desce meio tom | 90 |
| `v-tercas` | iniciante | Terças subindo e descendo | 80 |
| `v-arpejo` | intermediário | Arpejo maior | 100 |
| `v-escala-maior` | intermediário | Escala maior de uma oitava | 90 |
| `v-quintas-oitavas` | intermediário | Saltos de quinta e oitava | 84 |
| `v-menor` | intermediário | Escala menor natural | 84 |
| `v-nove-notas` | avançado | Nove notas em colcheias (agilidade) | 100 |
| `v-oitava-desce` | avançado | Salto de oitava e descida da escala | 96 |
| `v-cromatica` | avançado | Cromática até a 5ª justa | 72 |

**Guitarra**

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
| `g-acordes-e-a-d` | intermediário | Acordes E, A e D | 90 |
| `g-acordes-blues` | intermediário | Blues de 12 compassos com sétimas | 85 |
| `g-penta-la-4` | avançado | Pentatônica de Lá em grupos de 4 | 80 |
| `g-maior-sol-3npc` | avançado | Maior de Sol, 3 notas por corda | 90 |
| `g-arpejos` | avançado | Arpejos que seguem os acordes | 90 |
| `g-harmonica-la` | avançado | Menor harmônica de Lá | 75 |

**Teclado**

| id | nível | exercício | bpm |
|---|---|---|---|
| `k-cinco-dedos-d` | iniciante | Cinco dedos, mão direita | 80 |
| `k-cinco-dedos-e` | iniciante | Cinco dedos, mão esquerda | 80 |
| `k-acordes-cfg` | iniciante | Acordes de Dó, Fá e Sol | 70 |
| `k-escala-do` | intermediário | Escala de Dó maior | 90 |
| `k-arpejos-cfg` | intermediário | Arpejos de Dó, Fá e Sol | 80 |

**Bateria**

| id | nível | exercício | bpm |
|---|---|---|---|
| `d-seminimas` | iniciante | Primeira levada: semínimas | 70 |
| `d-rock` | iniciante | Rock básico (colcheias) | 80 |
| `d-balada` | iniciante | Balada | 68 |
| `d-viradas` | iniciante | Primeiras viradas: tons e surdo | 75 |
| `d-pop` | intermediário | Pop com bumbo sincopado | 95 |
| `d-blues` | intermediário | Blues (12 compassos) | 90 |
| `d-funk` | avançado | Funk em semicolcheias | 90 |

## 9. Tabelas prontas da guitarra

Escolha a tabela pela escala e a linha pela tônica. Copie as duas linhas inteiras.

### 9.1 Pentatônica menor

| tônica | copie esta linha `forma` | copie esta linha `acordes` |
|---|---|---|
| **Lá** (casa 5) | `forma = { 6 = [5, 8], 5 = [5, 7], 4 = [5, 7], 3 = [5, 7], 2 = [5, 8], 1 = [5, 8] }` | `acordes = ["Am", "G", "F", "G"]` |
| **Mi** (casa 0) | `forma = { 6 = [0, 3], 5 = [0, 2], 4 = [0, 2], 3 = [0, 2], 2 = [0, 3], 1 = [0, 3] }` | `acordes = ["Em", "D", "C", "D"]` |
| **Ré** (casa 10) | `forma = { 6 = [10, 13], 5 = [10, 12], 4 = [10, 12], 3 = [10, 12], 2 = [10, 13], 1 = [10, 13] }` | `acordes = ["Dm", "C", "Bb", "C"]` |
| **Sol** (casa 3) | `forma = { 6 = [3, 6], 5 = [3, 5], 4 = [3, 5], 3 = [3, 5], 2 = [3, 6], 1 = [3, 6] }` | `acordes = ["Gm", "F", "Eb", "F"]` |
| **Dó** (casa 8) | `forma = { 6 = [8, 11], 5 = [8, 10], 4 = [8, 10], 3 = [8, 10], 2 = [8, 11], 1 = [8, 11] }` | `acordes = ["Cm", "Bb", "Ab", "Bb"]` |
| **Si** (casa 7) | `forma = { 6 = [7, 10], 5 = [7, 9], 4 = [7, 9], 3 = [7, 9], 2 = [7, 10], 1 = [7, 10] }` | `acordes = ["Bm", "A", "G", "A"]` |
| **Fá** (casa 1) | `forma = { 6 = [1, 4], 5 = [1, 3], 4 = [1, 3], 3 = [1, 3], 2 = [1, 4], 1 = [1, 4] }` | `acordes = ["Fm", "Eb", "C#", "Eb"]` |
| **Fá#** (casa 2) | `forma = { 6 = [2, 5], 5 = [2, 4], 4 = [2, 4], 3 = [2, 4], 2 = [2, 5], 1 = [2, 5] }` | `acordes = ["F#m", "E", "D", "E"]` |
| **Dó#** (casa 9) | `forma = { 6 = [9, 12], 5 = [9, 11], 4 = [9, 11], 3 = [9, 11], 2 = [9, 12], 1 = [9, 12] }` | `acordes = ["C#m", "B", "A", "B"]` |
| **Láb** (casa 4) | `forma = { 6 = [4, 7], 5 = [4, 6], 4 = [4, 6], 3 = [4, 6], 2 = [4, 7], 1 = [4, 7] }` | `acordes = ["Abm", "F#", "E", "F#"]` |
| **Sib** (casa 6) | `forma = { 6 = [6, 9], 5 = [6, 8], 4 = [6, 8], 3 = [6, 8], 2 = [6, 9], 1 = [6, 9] }` | `acordes = ["Bbm", "Ab", "F#", "Ab"]` |
| **Mib** (casa 11) | `forma = { 6 = [11, 14], 5 = [11, 13], 4 = [11, 13], 3 = [11, 13], 2 = [11, 14], 1 = [11, 14] }` | `acordes = ["Ebm", "C#", "B", "C#"]` |

**Pentatônica maior:** use a linha da tônica que está 3 semitons **abaixo** e troque `tonica` e
`acordes`. Dó maior usa a forma de Lá; Sol maior, a de Mi; Ré maior, a de Si; Lá maior, a de
Fá#; Mi maior, a de Dó#; Fá maior, a de Ré. Ex.: `tonica = "Dó"`, `acordes = ["C", "F", "G", "C"]`.

### 9.2 Blues (acompanhamento de 12 compassos)

Escreva também `estilo = "blues"` e `compassos = 12`.

| tônica | copie esta linha `forma` | copie esta linha `acordes` |
|---|---|---|
| **Lá** (casa 5) | `forma = { 6 = [5, 8], 5 = [5, 6, 7], 4 = [5, 7], 3 = [5, 7, 8], 2 = [5, 8], 1 = [5, 8] }` | `acordes = ["A7", "A7", "A7", "A7", "D7", "D7", "A7", "A7", "E7", "D7", "A7", "E7"]` |
| **Mi** (casa 0) | `forma = { 6 = [0, 3], 5 = [0, 1, 2], 4 = [0, 2], 3 = [0, 2, 3], 2 = [0, 3], 1 = [0, 3] }` | `acordes = ["E7", "E7", "E7", "E7", "A7", "A7", "E7", "E7", "B7", "A7", "E7", "B7"]` |
| **Ré** (casa 10) | `forma = { 6 = [10, 13], 5 = [10, 11, 12], 4 = [10, 12], 3 = [10, 12, 13], 2 = [10, 13], 1 = [10, 13] }` | `acordes = ["D7", "D7", "D7", "D7", "G7", "G7", "D7", "D7", "A7", "G7", "D7", "A7"]` |
| **Sol** (casa 3) | `forma = { 6 = [3, 6], 5 = [3, 4, 5], 4 = [3, 5], 3 = [3, 5, 6], 2 = [3, 6], 1 = [3, 6] }` | `acordes = ["G7", "G7", "G7", "G7", "C7", "C7", "G7", "G7", "D7", "C7", "G7", "D7"]` |
| **Dó** (casa 8) | `forma = { 6 = [8, 11], 5 = [8, 9, 10], 4 = [8, 10], 3 = [8, 10, 11], 2 = [8, 11], 1 = [8, 11] }` | `acordes = ["C7", "C7", "C7", "C7", "F7", "F7", "C7", "C7", "G7", "F7", "C7", "G7"]` |
| **Si** (casa 7) | `forma = { 6 = [7, 10], 5 = [7, 8, 9], 4 = [7, 9], 3 = [7, 9, 10], 2 = [7, 10], 1 = [7, 10] }` | `acordes = ["B7", "B7", "B7", "B7", "E7", "E7", "B7", "B7", "F#7", "E7", "B7", "F#7"]` |
| **Fá** (casa 1) | `forma = { 6 = [1, 4], 5 = [1, 2, 3], 4 = [1, 3], 3 = [1, 3, 4], 2 = [1, 4], 1 = [1, 4] }` | `acordes = ["F7", "F7", "F7", "F7", "Bb7", "Bb7", "F7", "F7", "C7", "Bb7", "F7", "C7"]` |
| **Fá#** (casa 2) | `forma = { 6 = [2, 5], 5 = [2, 3, 4], 4 = [2, 4], 3 = [2, 4, 5], 2 = [2, 5], 1 = [2, 5] }` | `acordes = ["F#7", "F#7", "F#7", "F#7", "B7", "B7", "F#7", "F#7", "C#7", "B7", "F#7", "C#7"]` |
| **Dó#** (casa 9) | `forma = { 6 = [9, 12], 5 = [9, 10, 11], 4 = [9, 11], 3 = [9, 11, 12], 2 = [9, 12], 1 = [9, 12] }` | `acordes = ["C#7", "C#7", "C#7", "C#7", "F#7", "F#7", "C#7", "C#7", "Ab7", "F#7", "C#7", "Ab7"]` |
| **Láb** (casa 4) | `forma = { 6 = [4, 7], 5 = [4, 5, 6], 4 = [4, 6], 3 = [4, 6, 7], 2 = [4, 7], 1 = [4, 7] }` | `acordes = ["Ab7", "Ab7", "Ab7", "Ab7", "C#7", "C#7", "Ab7", "Ab7", "Eb7", "C#7", "Ab7", "Eb7"]` |
| **Sib** (casa 6) | `forma = { 6 = [6, 9], 5 = [6, 7, 8], 4 = [6, 8], 3 = [6, 8, 9], 2 = [6, 9], 1 = [6, 9] }` | `acordes = ["Bb7", "Bb7", "Bb7", "Bb7", "Eb7", "Eb7", "Bb7", "Bb7", "F7", "Eb7", "Bb7", "F7"]` |
| **Mib** (casa 11) | `forma = { 6 = [11, 14], 5 = [11, 12, 13], 4 = [11, 13], 3 = [11, 13, 14], 2 = [11, 14], 1 = [11, 14] }` | `acordes = ["Eb7", "Eb7", "Eb7", "Eb7", "Ab7", "Ab7", "Eb7", "Eb7", "Bb7", "Ab7", "Eb7", "Bb7"]` |

### 9.3 Maior

| tônica | copie esta linha `forma` | copie esta linha `acordes` |
|---|---|---|
| **Sol** (casa 3) | `forma = { 6 = [2, 3, 5], 5 = [2, 3, 5], 4 = [2, 4, 5], 3 = [2, 4, 5], 2 = [3, 5], 1 = [2, 3, 5] }` | `acordes = ["G", "C", "D", "G"]` |
| **Dó** (casa 8) | `forma = { 6 = [7, 8, 10], 5 = [7, 8, 10], 4 = [7, 9, 10], 3 = [7, 9, 10], 2 = [8, 10], 1 = [7, 8, 10] }` | `acordes = ["C", "F", "G", "C"]` |
| **Ré** (casa 10) | `forma = { 6 = [9, 10, 12], 5 = [9, 10, 12], 4 = [9, 11, 12], 3 = [9, 11, 12], 2 = [10, 12], 1 = [9, 10, 12] }` | `acordes = ["D", "G", "A", "D"]` |
| **Lá** (casa 5) | `forma = { 6 = [4, 5, 7], 5 = [4, 5, 7], 4 = [4, 6, 7], 3 = [4, 6, 7], 2 = [5, 7], 1 = [4, 5, 7] }` | `acordes = ["A", "D", "E", "A"]` |
| **Mi** (casa 12) | `forma = { 6 = [11, 12, 14], 5 = [11, 12, 14], 4 = [11, 13, 14], 3 = [11, 13, 14], 2 = [12, 14], 1 = [11, 12, 14] }` | `acordes = ["E", "A", "B", "E"]` |
| **Fá** (casa 1) | `forma = { 6 = [0, 1, 3], 5 = [0, 1, 3], 4 = [0, 2, 3], 3 = [0, 2, 3], 2 = [1, 3], 1 = [0, 1, 3] }` | `acordes = ["F", "Bb", "C", "F"]` |
| **Sib** (casa 6) | `forma = { 6 = [5, 6, 8], 5 = [5, 6, 8], 4 = [5, 7, 8], 3 = [5, 7, 8], 2 = [6, 8], 1 = [5, 6, 8] }` | `acordes = ["Bb", "Eb", "F", "Bb"]` |
| **Si** (casa 7) | `forma = { 6 = [6, 7, 9], 5 = [6, 7, 9], 4 = [6, 8, 9], 3 = [6, 8, 9], 2 = [7, 9], 1 = [6, 7, 9] }` | `acordes = ["B", "E", "F#", "B"]` |
| **Mib** (casa 11) | `forma = { 6 = [10, 11, 13], 5 = [10, 11, 13], 4 = [10, 12, 13], 3 = [10, 12, 13], 2 = [11, 13], 1 = [10, 11, 13] }` | `acordes = ["Eb", "Ab", "Bb", "Eb"]` |
| **Láb** (casa 4) | `forma = { 6 = [3, 4, 6], 5 = [3, 4, 6], 4 = [3, 5, 6], 3 = [3, 5, 6], 2 = [4, 6], 1 = [3, 4, 6] }` | `acordes = ["Ab", "C#", "Eb", "Ab"]` |
| **Dó#** (casa 9) | `forma = { 6 = [8, 9, 11], 5 = [8, 9, 11], 4 = [8, 10, 11], 3 = [8, 10, 11], 2 = [9, 11], 1 = [8, 9, 11] }` | `acordes = ["C#", "F#", "Ab", "C#"]` |
| **Fá#** (casa 2) | `forma = { 6 = [1, 2, 4], 5 = [1, 2, 4], 4 = [1, 3, 4], 3 = [1, 3, 4], 2 = [2, 4], 1 = [1, 2, 4] }` | `acordes = ["F#", "B", "C#", "F#"]` |

### 9.4 Menor natural

| tônica | copie esta linha `forma` | copie esta linha `acordes` |
|---|---|---|
| **Lá** (casa 5) | `forma = { 6 = [5, 7, 8], 5 = [5, 7, 8], 4 = [5, 7], 3 = [4, 5, 7], 2 = [5, 6, 8], 1 = [5, 7, 8] }` | `acordes = ["Am", "Dm", "Em", "Am"]` |
| **Mi** (casa 12) | `forma = { 6 = [12, 14, 15], 5 = [12, 14, 15], 4 = [12, 14], 3 = [11, 12, 14], 2 = [12, 13, 15], 1 = [12, 14, 15] }` | `acordes = ["Em", "Am", "Bm", "Em"]` |
| **Ré** (casa 10) | `forma = { 6 = [10, 12, 13], 5 = [10, 12, 13], 4 = [10, 12], 3 = [9, 10, 12], 2 = [10, 11, 13], 1 = [10, 12, 13] }` | `acordes = ["Dm", "Gm", "Am", "Dm"]` |
| **Sol** (casa 3) | `forma = { 6 = [3, 5, 6], 5 = [3, 5, 6], 4 = [3, 5], 3 = [2, 3, 5], 2 = [3, 4, 6], 1 = [3, 5, 6] }` | `acordes = ["Gm", "Cm", "Dm", "Gm"]` |
| **Dó** (casa 8) | `forma = { 6 = [8, 10, 11], 5 = [8, 10, 11], 4 = [8, 10], 3 = [7, 8, 10], 2 = [8, 9, 11], 1 = [8, 10, 11] }` | `acordes = ["Cm", "Fm", "Gm", "Cm"]` |
| **Si** (casa 7) | `forma = { 6 = [7, 9, 10], 5 = [7, 9, 10], 4 = [7, 9], 3 = [6, 7, 9], 2 = [7, 8, 10], 1 = [7, 9, 10] }` | `acordes = ["Bm", "Em", "F#m", "Bm"]` |
| **Fá** (casa 1) | `forma = { 6 = [1, 3, 4], 5 = [1, 3, 4], 4 = [1, 3], 3 = [0, 1, 3], 2 = [1, 2, 4], 1 = [1, 3, 4] }` | `acordes = ["Fm", "Bbm", "Cm", "Fm"]` |
| **Fá#** (casa 2) | `forma = { 6 = [2, 4, 5], 5 = [2, 4, 5], 4 = [2, 4], 3 = [1, 2, 4], 2 = [2, 3, 5], 1 = [2, 4, 5] }` | `acordes = ["F#m", "Bm", "C#m", "F#m"]` |
| **Dó#** (casa 9) | `forma = { 6 = [9, 11, 12], 5 = [9, 11, 12], 4 = [9, 11], 3 = [8, 9, 11], 2 = [9, 10, 12], 1 = [9, 11, 12] }` | `acordes = ["C#m", "F#m", "Abm", "C#m"]` |
| **Láb** (casa 4) | `forma = { 6 = [4, 6, 7], 5 = [4, 6, 7], 4 = [4, 6], 3 = [3, 4, 6], 2 = [4, 5, 7], 1 = [4, 6, 7] }` | `acordes = ["Abm", "C#m", "Ebm", "Abm"]` |
| **Sib** (casa 6) | `forma = { 6 = [6, 8, 9], 5 = [6, 8, 9], 4 = [6, 8], 3 = [5, 6, 8], 2 = [6, 7, 9], 1 = [6, 8, 9] }` | `acordes = ["Bbm", "Ebm", "Fm", "Bbm"]` |
| **Mib** (casa 11) | `forma = { 6 = [11, 13, 14], 5 = [11, 13, 14], 4 = [11, 13], 3 = [10, 11, 13], 2 = [11, 12, 14], 1 = [11, 13, 14] }` | `acordes = ["Ebm", "Abm", "Bbm", "Ebm"]` |

### 9.5 Notas no braço (afinação padrão), para riffs

| corda \ casa | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 (Mi agudo) | Mi | Fá | Fá# | Sol | Láb | Lá | Sib | Si | Dó | Dó# | Ré | Mib | Mi | Fá | Fá# | Sol |
| 2 (Si) | Si | Dó | Dó# | Ré | Mib | Mi | Fá | Fá# | Sol | Láb | Lá | Sib | Si | Dó | Dó# | Ré |
| 3 (Sol) | Sol | Láb | Lá | Sib | Si | Dó | Dó# | Ré | Mib | Mi | Fá | Fá# | Sol | Láb | Lá | Sib |
| 4 (Ré) | Ré | Mib | Mi | Fá | Fá# | Sol | Láb | Lá | Sib | Si | Dó | Dó# | Ré | Mib | Mi | Fá |
| 5 (Lá) | Lá | Sib | Si | Dó | Dó# | Ré | Mib | Mi | Fá | Fá# | Sol | Láb | Lá | Sib | Si | Dó |
| 6 (Mi grave) | Mi | Fá | Fá# | Sol | Láb | Lá | Sib | Si | Dó | Dó# | Ré | Mib | Mi | Fá | Fá# | Sol |

Mib = Ré#, Láb = Sol#, Sib = Lá#. As casas 12 a 24 repetem as casas 0 a 12.

### 9.6 Cifras aceitas

Letra de `A` a `G`, com `#` ou `b` se for o caso, seguida de **uma** destas terminações: nada
(maior), `m`, `7`, `m7`, `maj7`, `dim`, `sus4`, `5`.

| pedido | escreva |
|---|---|
| `Am9` | `Am7` |
| `C/G` (baixo invertido) | `C` |
| `G6`, `Gadd9` | `G` |
| `Dsus2` | `D` |
| `Bm7b5`, `B°` | `Bdim` |
| `C7M` | `Cmaj7` |

Sempre que trocar um acorde, diga nas suposições. Em `tonica` e `inicio` valem `Dó Ré Mi Fá Sol
Lá Si` ou `C D E F G A B`, com `#` ou `b`.

## 10. Erros comuns

| errado | certo |
|---|---|
| `tipo = "música"` ou `"canção"` | `tipo = "musica"` |
| `instrumento = "canto"` | `instrumento = "voz"` |
| `meta = "70"` ou `meta = 70%` | `meta = 70` |
| `prazo = "18 de dezembro"` | `prazo = 2026-12-18` |
| `andamento = 70` | `andamento = 0.7` |
| `[item]` | `[[item]]` |
| `inicio = "Dó"` | `inicio = "Dó4"` |
| `acordes = "C, G, Am"` | `acordes = ["C", "G", "Am"]` |
| exercício novo de baixo, teclado ou bateria | partitura (`musica`) ou exercício pronto |
| campos inventados (`repeticoes`, `ritmo`, `tempo`, `cordas`) | só os campos deste guia |

Se o professor colar uma mensagem de erro do OpenJam, corrija o item indicado ("item 3" é o
terceiro `[[item]]`) e devolva **o arquivo inteiro** de novo.

| a mensagem diz | o que corrigir |
|---|---|
| "com erro de escrita" | falta aspas, colchete ou vírgula; o número da linha vem na mensagem |
| "não encontrei … no pacote" | o arquivo não está na pasta ou o nome não é idêntico |
| "a tônica … não está nas notas" | `tonica` não combina com `forma`; recopie a linha da seção 9 |
| "graus e duracoes precisam ter o mesmo tamanho" | conte os números das duas listas |
| "arquivo deve ser .html" | o `arquivo` do item `html` tem de terminar em `.html` |
| "o OpenJam não tem o exercício" | use um `id` da seção 8 |
| "acorde … desconhecido" | veja a seção 9.6 |

## 11. Conferência antes de responder

- [ ] O cabeçalho tem `id`, `titulo` e `instrumento`, antes do primeiro `[[item]]`.
- [ ] Há pelo menos um `[[item]]`, e todos têm `tipo`.
- [ ] Os itens estão na ordem pedida e nenhum foi inventado.
- [ ] Cada campo usado aparece neste guia, no tipo certo.
- [ ] Números sem aspas; `prazo` no formato ano-mês-dia.
- [ ] `id` de exercício pronto copiado da seção 8, com o prefixo do instrumento certo.
- [ ] `forma` e `acordes` copiados da seção 9; `tonica` é a da linha copiada.
- [ ] No canto, `graus` e `duracoes` com a mesma quantidade de números.
- [ ] Cada item `html` tem a sua página inteira na resposta, e toda `certa` está em `opcoes`.
- [ ] Todo arquivo citado está na lista "Arquivos para colocar na pasta".

## 12. Exemplos completos

### 12.1 Guitarra

Pedido: *"Semana 4, blues, guitarra intermediário, prazo 18/12/2026. Afinar; vídeo
https://youtu.be/abc123; blues de Lá do OpenJam a 75 bpm, nota 75; pentatônica de Mi na casa 12
em grupos de 3, 85 bpm, sobre blues; partitura turnaround.gp, trilha 2, a 70%; apostila
apostila_blues.pdf."*

```toml
id = "guitarra-blues-semana-4"
titulo = "Semana 4 — blues"
instrumento = "guitarra"
prazo = 2026-12-18
descricao = "Blues em Lá e em Mi."
meta = 70

[[item]]
tipo = "texto"
texto = "Afine a guitarra antes de começar."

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
titulo = "Pentatônica de Mi na casa 12"
nivel = "intermediario"
forma = { 6 = [12, 15], 5 = [12, 14], 4 = [12, 14], 3 = [12, 14], 2 = [12, 15], 1 = [12, 15] }
tonica = "Mi"
acordes = ["E7", "E7", "E7", "E7", "A7", "A7", "E7", "E7", "B7", "A7", "E7", "B7"]
estilo = "blues"
compassos = 12
bpm = 85
figura = "colcheia"
grupos = 3

[[item]]
tipo = "musica"
titulo = "Turnaround em Mi (70%)"
arquivo = "musicas/turnaround.gp"
trilha = 2
andamento = 0.7

[[item]]
tipo = "pdf"
titulo = "Apostila de blues"
arquivo = "material/apostila_blues.pdf"
```

Arquivos para colocar na pasta: `musicas/turnaround.gp`, `material/apostila_blues.pdf`.
Suposições: a pentatônica de Mi "na casa 12" é a mesma forma da casa 0, uma oitava acima.

### 12.2 Canto

```toml
id = "voz-aquecimento-semana-2"
titulo = "Canto — aquecimento"
instrumento = "voz"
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
bpm = 70

[[item]]
tipo = "musica"
titulo = "Coral"
arquivo = "musicas/coral.musicxml"
```

### 12.3 Teclado

```toml
id = "teclado-acordes-semana-1"
titulo = "Primeiros acordes"
instrumento = "teclado"
meta = 70

[[item]]
tipo = "exercicio"
id = "k-acordes-cfg"

[[item]]
tipo = "acordes"
titulo = "Dó, Fá e Sol contra o relógio"
acordes = ["C", "F", "G"]
quantidade = 10
segundos = 60
```

### 12.4 Bateria

```toml
id = "bateria-rock-semana-1"
titulo = "Primeiro rock"
instrumento = "bateria"
meta = 70

[[item]]
tipo = "exercicio"
id = "d-seminimas"

[[item]]
tipo = "exercicio"
id = "d-rock"
bpm = 70
```

### 12.5 Baixo

```toml
id = "baixo-linha-semana-1"
titulo = "Linha de baixo da semana"
instrumento = "baixo"
meta = 70

[[item]]
tipo = "texto"
texto = "Ouça a música uma vez antes de tocar."

[[item]]
tipo = "musica"
titulo = "Linha de baixo (80%)"
arquivo = "musicas/linha.gp5"
andamento = 0.8
```
