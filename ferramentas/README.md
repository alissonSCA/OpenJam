# Ferramentas

Scripts que **não fazem parte do aplicativo** — não são instalados com o pacote nem aparecem
para o aluno: preparar músicas (sincronizar) e medir o caminho do som com equipamento de
verdade. Os resultados das medições (gravações, tabelas, gráficos) vão para
`ferramentas/resultados/`, que fica fora do git; os números que valem a pena guardar vão para
[`docs/deteccao.md`](../docs/deteccao.md).

Rode da raiz do repositório:

> A ferramenta de sincronia agora **faz parte do programa**: Modo Professor → *Preparar música*. O
> comando abaixo continua funcionando.

## `sincronizar.py` — faixas do Moises + partitura + letra, no lugar certo

![sincronizar](../exemplos/preview_sincronizar.png)

Junta as **faixas separadas** (o zip ou a pasta que o Moises exporta), uma **partitura**
(Guitar Pro `.gp3`–`.gp`, MIDI, MusicXML `.musicxml`/`.mxl` ou MuseScore `.mscz`) e uma **letra**
`.lrc` (ou o YAML/JSON do LRCLIB), e acerta o tempo de tudo com a gravação — inclusive quando o
andamento varia, a gravação tem introdução ou um trecho que a partitura não tem.

```bash
python ferramentas/sincronizar.py                                    # janela: arraste os arquivos
python ferramentas/sincronizar.py musica.zip musica.gp5 letra.lrc    # já abre com eles
python ferramentas/sincronizar.py musica.zip musica.gp5 letra.lrc --auto   # sem janela: sincroniza e grava
```

1. **Arraste** o zip (ou a pasta) das faixas, a partitura e a letra, em qualquer ordem, ou clique em
   cada quadro. O encaixe é feito sozinho; se não der, a partitura fica solta para você arrastar.
2. **Confira as ligações**, à esquerda. Cada **trilha da partitura** mostra que **faixa da gravação** ela
   é: "Guitarra 1 é a faixa: Guitarras". Clique no nome da trilha para vê-la e editá-la; clique no botão
   embaixo dele para trocar a faixa (várias trilhas podem usar a mesma). Isso decide o que se compara no
   encaixe automático e que faixa abaixa quando o aluno toca. Trocou? **Encaixar sozinho** refaz usando a
   nova ligação.
3. **Ouça** (`ESPAÇO`). **Som das notas** toca a trilha escolhida por cima da gravação: se cai junto, está
   certo.
4. **Mover tudo** — a partitura começa antes ou depois da gravação? Arraste-a para os lados: ela anda
   inteira. O mesmo vale para a letra, e **As duas** move as duas juntas. Os botões −1 s … +1 s andam aos
   poucos. O jeito mais rápido: pare a música onde a 1ª nota da trilha soa e clique em **Começa aqui**; se
   no fim a partitura ainda escapar, pare na última nota e clique em **Termina aqui** (estica por igual).
5. **Ajustar trechos** — quando só um pedaço escapa. Arraste a **linha amarela** do compasso, na onda, até
   o som certo. Clique antes nos compassos que já estão certos: ficam presos, e o que está fora deles não
   anda. Arrastar uma **linha da letra** leva junto as seguintes; a borda direita muda onde ela acaba.
   **Notas**: arraste, mude o tamanho pela borda direita ou apague. O arquivo da partitura não é alterado.
6. **Dividir faixa** — reparte **qualquer** faixa entre 2 a 4 alunos. Escolha a trilha (ou uma faixa sem
   trilha) à esquerda e o número de partes. **Revezar por frase** e **A cada 4 compassos** dividem
   sozinhos; depois escolha uma parte e clique (ou arraste) na linha **DIVISÃO** para mudar um trecho.
   `SHIFT` + clique junta partes no mesmo trecho; o que ficar sem marca é de todos. No OpenJam cada parte
   vira uma voz própria, com a sua faixa e só as suas notas ("Guitarra 1 · 1", "Guitarra 1 · 2"; no canto,
   "Cantor 1", "Cantor 2"…), e a letra aparece na cor de quem canta. A faixa original continua no pacote:
   reabrindo, dá para mudar ou juntar de novo. (Separar o que soa **ao mesmo tempo** na mesma faixa exige
   separação por IA; aqui se divide no tempo.)
7. **Juntar trilhas…** (embaixo da lista) — o contrário de dividir. Partituras costumam separar o mesmo
   guitarrista em duas trilhas, a limpa e a com distorção. Marque as duas, diga qual vale quando tocam ao
   mesmo tempo e clique em **Juntar**: viram uma guitarra só, e cada nota guarda o seu **timbre** (azul =
   limpa, laranja = distorção). No jogo, uma faixa no alto mostra a hora de trocar. O timbre vem da
   partitura; se vier errado, clique na etiqueta ao lado do nome da trilha. Para desfazer: **Juntar
   trilhas… → Separar de novo**. Se a gravação também separou a guitarra em duas faixas, use o **+** na
   lista de faixas para ligar as duas à mesma trilha.
8. **Gravar** (`Ctrl+S`) põe tudo **num arquivo só**, no lugar onde o zip está: é ele que você manda para
   os alunos. O aluno põe o zip numa pasta da biblioteca (`~/Músicas/OpenJam`) e a música aparece no menu.
   Um `.lrc` solto ao lado do zip vai para `~/.cache/openjam/letras_removidas`, para não passar na frente
   da letra do zip.

### Separar a gravação aqui mesmo

Arraste um MP3 (ou WAV, FLAC, OGG) no lugar das faixas. O OpenJam separa em voz, bateria, baixo, guitarra,
piano e o resto, no próprio computador, e guarda um zip ao lado. Usa o
[Demucs v4](https://github.com/adefossez/demucs) de seis faixas pelo ONNX Runtime: sem placa de vídeo, em
Windows, macOS e Linux. Medido em 2 núcleos: 4 min 20 s para uma música de 4 min 48 s, com 2,3 GB de memória.

- O modelo (116 MB) é baixado na primeira vez e conferido pelo SHA-256. Ele **não** faz parte do OpenJam.
- **Licença:** o código do Demucs é MIT, mas o autor já escreveu que os pesos treinados são só para fins
  científicos. Confira antes de usar em trabalho comercial.
- Duas guitarras saem numa faixa só, e o piano é o ponto fraco do modelo. Instrumento que a música não tem
  não vira faixa.

### Quando a gravação não é igual à partitura

O encaixe automático percebe três casos e avisa na mensagem do alto:

- **Tom diferente** ("tom da gravação: +2"): a partitura sobe ou desce para o tom da gravação. As casas da
  tablatura não mudam; muda a afinação que o instrumento precisa ter.
- **Afinação fora do Lá 440** ("Lá = 430 Hz"): a guitarra do aluno soaria desafinada. **Tom e afinação…**,
  embaixo da lista de trilhas, corrige todas as faixas de uma vez, numa cópia. Com o andamento mudando
  junto, o som não perde nada (é o conserto de um vídeo acelerado); com o andamento igual, serve para
  mudar o tom para um cantor.
- **Trecho que a gravação não tem** (videoclipe, versão de rádio): aparece como uma linha **corte: N
  compassos**, e as notas dele não entram no jogo. Em **Ajustar trechos**, os botões **◂ corte** e **corte ▸**
  mudam o lugar, um compasso por vez.

Letra (`.lrc`) feita para uma versão mais longa costuma vir com linhas amontoadas onde falta música:
**Ajustar trechos → Tirar N linhas espremidas** apaga só essas. Se a partitura já traz a letra nas notas da
voz, o `.lrc` nem é necessário.

`Ctrl+Z` desfaz qualquer passo. `F1` mostra todos os atalhos.

**Versões antigas do OpenJam:** um vocal dividido em dois continua abrindo como dueto. As outras divisões
(guitarra, 3 ou 4 partes) tocam certo, mas a partitura não aparece dividida; peça aos alunos que atualizem.

No OpenJam, a música aparece no menu como sempre; as notas, a tablatura e as linhas de
compasso seguem a gravação, e a faixa do instrumento que você toca abaixa (V).

Dicas: exporte do Moises **com o metrônomo** — os tempos ficam exatos (sem ele, são
detectados na bateria). `.mscz` precisa do MuseScore instalado (ou exporte MusicXML no
MuseScore: *Arquivo → Exportar*). Como funciona e a precisão medida:
[`docs/guitarra.md`](../docs/guitarra.md#etapa-2c--sincronizar-com-as-faixas-do-moises).

## `testar_microfone.py` — o microfone funciona? o sinal é bom?

Grava 3 trechos guiados (silêncio, fala, vogal sustentada) e diz, com ✅/⚠️: ruído de fundo,
zumbido de rede (50/60 Hz), noise gate, nível da voz, picos e saturação, sinal/ruído, banda de
frequência, buracos de transmissão (sem fio) e se a altura da voz é lida sem erros de oitava.

```bash
python ferramentas/testar_microfone.py --listar
python ferramentas/testar_microfone.py --dispositivo "parte do nome"
python ferramentas/testar_microfone.py --arquivo ferramentas/resultados/teste_mic.wav   # reanalisa
```

Não depende do OpenJam: dá para copiar sozinho para outra máquina.

## `avaliar_deteccao.py` — quão bem as notas são lidas?

O alto-falante toca uma escala com afinação conhecida (cada nota até ±40 cents fora do
semitom), o microfone grava, e o **detector e a suavização do próprio OpenJam** analisam.
Por nota: % de quadros detectados, % dentro da tolerância (o que a pontuação vê), erro mediano
e p90 em cents, erros de oitava e o tempo até o app mostrar a nota certa. Mede também a latência
de ida e volta (caixa → microfone) com um sinal de sincronia.

```bash
python ferramentas/avaliar_deteccao.py --entrada "microfone" --nome voz
python ferramentas/avaliar_deteccao.py --entrada "microfone" --timbre fraca --nome fraca
python ferramentas/avaliar_deteccao.py --entrada "microfone" --timbre vibrato --nome vibrato
python ferramentas/avaliar_deteccao.py --entrada "microfone" --timbre pluck --detector guitarra \
       --de E2 --ate E5 --nome guitarra
python ferramentas/avaliar_deteccao.py --simular          # sem áudio: sala simulada
```

| Opção | Padrão | |
|---|---|---|
| `--entrada` / `--saida` | do sistema | microfone / caixa: índice (até 3 dígitos) ou parte do nome |
| `--timbre` | `voz` | `voz`, `fraca` (fundamental 15 dB abaixo do 2º harmônico), `seno`, `pluck`, `vibrato` (±40 cents) |
| `--detector` | `voz` | `voz` ou `guitarra` (os parâmetros de cada um no app) |
| `--de` / `--ate` / `--passo` | A2 / A5 / 1 | faixa de notas e semitons entre elas |
| `--tolerancia` | 50 | cents (Iniciante 60, Intermediário 50, Avançado 30) |
| `--volume` | 0,3 | volume do sinal tocado (0–1) |

Dicas: caixa em volume moderado e microfone a 30–50 cm; silêncio na sala. Se só os graves
falharem, compare com `--timbre fraca` — caixas pequenas quase não reproduzem graves, e o
problema pode ser a caixa e não o detector. A latência medida vale para a configuração **com
caixa**; com fones, use a calibração do app (F3).

O modo `--simular` é o mesmo que `tests/test_deteccao.py` usa para pegar regressões.

## `avaliar_voz_real.py` — e com voz humana de verdade?

Usa o [vocadito](https://zenodo.org/records/5578807): 40 trechos de canto solo (7 idiomas,
cantores de vários níveis) com a curva de altura **anotada por músicos** (CC BY 4.0; Bittner,
Pasalo, Bosch, Meseguer-Brocal e Rubinstein, Spotify/IRCAM, 2021). Na 1ª vez baixa o zip (58 MB)
para `ferramentas/dados/`, fora do git.

Como a anotação já contém o vibrato, os escorregões e as pausas da voz, o que sobra de diferença
é erro do detector. Compara duas versões: `antes` (mediana + pontuação quadro a quadro) e
`agora` (YIN direto + o `Scorer` atual). A coluna "pontuação" usa o próprio `Scorer` do app com
as notas anotadas, ou seja, é a nota que o app daria a esses cantores.

```bash
python ferramentas/avaliar_voz_real.py                          # direto: arquivo → detector
python ferramentas/avaliar_voz_real.py --entrada "microfone"    # caixa → sala → microfone
python ferramentas/avaliar_voz_real.py --dados PASTA            # vocadito já baixado
```

Mostra, por trecho e no total: pontuação, voz pega, falso (altura inventada sem canto — inclui o eco da
sala), certo (±50 cents da anotação), oitava, ruído (o tremido que o detector põe por cima da
voz) e saltos/s (saltos de >100 cents que a voz não deu). O gráfico mostra os 3 piores trechos
com a anotação e as três curvas.

## `testar_acordes.py` — o que a conferência de acordes está vendo?

Bancada para calibrar os acordes da guitarra com a guitarra de verdade. Escolha o acorde
(`←` `→` ou `1`–`9`, `0`), palhete, e a tela mostra as batidas detectadas (▲, as mesmas marcas
da base da tela do jogo), corda por corda o que a conferência do app (`chord_presence`)
concluiu e os números por trás (energia nova ≥ 0,30; força ≥ 0,08), o croma com os acordes
mais parecidos e o castigo, e uma leitura **experimental** independente (notas achadas por
estimativa e cancelamento de harmônicos, sem saber o acorde). Cada batida também sai numa
linha no terminal. Acima de −3 dBFS avisa "SATURANDO": entrada saturada inventa notas e
estraga a leitura (era a causa da leitura "aleatória" medida em dez/2026).

```bash
python ferramentas/testar_acordes.py                       # entrada do menu (F8)
python ferramentas/testar_acordes.py --dispositivo 3 --canal 1 --acorde Am
python ferramentas/testar_acordes.py --arquivo ferramentas/resultados/acordes/<data>.wav
```

Ao sair (`ESC`), grava `ferramentas/resultados/acordes/<data>.wav` + `.json` (acorde esperado
em cada momento e a leitura de cada batida); `--arquivo` reanalisa sem tocar de novo.
