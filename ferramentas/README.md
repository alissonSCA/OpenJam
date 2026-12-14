# Ferramentas

Scripts que **não fazem parte do aplicativo** — não são instalados com o pacote nem aparecem
para o aluno: preparar músicas (sincronizar) e medir o caminho do som com equipamento de
verdade. Os resultados das medições (gravações, tabelas, gráficos) vão para
`ferramentas/resultados/`, que fica fora do git; os números que valem a pena guardar vão para
[`docs/deteccao.md`](../docs/deteccao.md).

Rode da raiz do repositório:

## `editor_partituras.py` — o professor escreve as músicas e os exercícios

![editor](../exemplos/preview_editor_partituras.png)

Editor no navegador (roda no seu computador) para **voz, guitarra, baixo, teclado e bateria**:
piano-roll para voz e teclado, tablatura para guitarra e baixo, pistas para a bateria. Grava em
**MusicXML** (que o OpenJam, o MuseScore e o Guitar Pro abrem). Com as faixas do Moises, a
partitura cai no tempo da gravação pelo **metrônomo** e é salva dentro do zip; a letra `.lrc`
é importada e encaixada na faixa de voz.

```bash
python ferramentas/editor_partituras.py                                # música nova
python ferramentas/editor_partituras.py exemplos/exercicio_editor.musicxml
python ferramentas/editor_partituras.py "Musica - faixas.zip"
```

Manual completo: [`editor_partituras/README.md`](editor_partituras/README.md).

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

1. **Arraste** para a janela o zip (ou a pasta) das faixas, a partitura e a letra, em qualquer
   ordem (ou clique em cada quadro para escolher o arquivo). A sincronia é feita sozinha e a
   linha de cima diz a confiança.
2. **Ouça**: `ESPAÇO` toca as faixas com a **guia** — as notas da trilha escolhida em som de
   corda — por cima. Se a guia cai junto com a gravação, está certo. Na tela, a onda da faixa
   do mesmo instrumento fica em cima das notas, e as linhas amarelas são os compassos da
   partitura. `TAB` troca a trilha, `R` deixa só a faixa de referência, `M` liga o metrônomo.
3. **Corrija o que escorregou** (raro): arraste a linha amarela de um compasso, **na faixa
   da onda**, até o ataque certo. O 1º arrasto desloca a partitura inteira; para corrigir só um trecho,
   **clique** antes nos compassos que já estão certos (eles ficam fixos) — entre dois
   compassos fixos a correção é gradual. Botão direito solta o compasso. `[` `]` deslocam a
   partitura toda (10 ms; com `SHIFT`, 100 ms). **A letra**: arraste uma linha (bloco roxo) e
   ela **e todas as seguintes** se movem juntas, enquanto as anteriores ficam paradas — assim
   dá para acertar do começo para o fim, linha a linha, ou esticar/encolher o espaço entre
   duas linhas (a linha não passa para antes da anterior). Começar o arrasto num espaço
   vazio pega a próxima linha; as anteriores nunca mexem. A letra toda: `,` `.` (50 ms;
   `SHIFT` 500 ms). **Arrastar a borda direita** de um bloco (a alça; o cursor vira ↔) muda
   onde a linha **acaba** — para quando a cantora ainda está no meio da frase e o bloco já
   terminou. As outras linhas não mexem; com tempo por palavra, as palavras se espalham na
   mesma proporção. Linhas com correção própria ficam com contorno. `A` refaz o automático (e zera as correções por linha); `Ctrl+Z` desfaz.
4. **Dois vocalistas** (opcional): na faixa **CANTORES**, embaixo da letra, marque quem canta
   cada trecho — `1` Cantor 1, `2` Cantor 2, `3` os dois juntos, `0` apaga. Um clique embaixo
   de uma linha da letra marca da linha até a próxima; arrastar marca um trecho qualquer (as
   bordas encostam no começo das linhas). O que não for marcado fica com os dois. Ao gravar,
   a faixa de voz vira duas (`… - Cantor 1.flac` e `… - Cantor 2.flac`, cada uma em silêncio
   fora dos trechos do seu cantor); no OpenJam a música vira um **dueto**: uma voz para cada
   cantor (dá para usar `--dueto` com dois microfones), cada faixa abaixa separada, e cada
   linha da letra aparece com o nome e a cor de quem canta. Onde os dois cantam juntos, o
   áudio vai inteiro para as duas faixas (separar duas vozes cantando ao mesmo tempo exige
   separação por IA — o Moises faz "voz principal / backing vocals"). A faixa de voz original
   continua no pacote: reabrindo na ferramenta, as marcações voltam e dá para mudar ou apagar
   tudo (volta a uma faixa só).
5. **Corrija notas da partitura** (opcional), na faixa PARTITURA: clique numa nota para
   selecioná-la, arraste para movê-la, arraste a borda direita para mudar o tamanho, `DEL`
   apaga. O arquivo do Guitar Pro **não** é alterado: as correções ficam no pacote
   (`[[nota]]` no `openjam.toml`) e o OpenJam as aplica ao abrir. Notas corrigidas ficam com
   contorno amarelo. (Para editar de verdade a tablatura, use o
   [TuxGuitar](https://flathub.org/apps/ar.com.tuxguitar.TuxGuitar), livre, que salva `.gp5`.)
6. **`Ctrl+S` grava tudo num arquivo só**: o zip passa a ter as faixas, a partitura, o mapa
   de tempo, as correções de notas, as faixas dos cantores e a letra (`letra.lrc`, com o
   deslocamento no `[offset:]` e as correções por linha já nos tempos). É esse zip que você
   manda para os alunos. Ele é gravado no lugar onde está — não vai sozinho para a
   biblioteca; o aluno põe o zip numa pasta da biblioteca (`~/Músicas/OpenJam`) e a música
   aparece no menu. Se havia um `.lrc` solto ao lado do zip (posto pelo `Ctrl+L` do menu),
   ele vai para `~/.cache/openjam/letras_removidas`, para não passar na frente da letra do
   zip. Numa **pasta** de faixas, tudo fica dentro da pasta (a letra em `letra.lrc`).
   Reabrir o zip na ferramenta traz tudo o que foi salvo.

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
