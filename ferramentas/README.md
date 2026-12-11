# Ferramentas de desenvolvimento

Scripts para medir o caminho do som com equipamento de verdade. **Não fazem parte do
aplicativo**: não são instalados com o pacote nem aparecem para o aluno. Os resultados
(gravações, tabelas, gráficos) vão para `ferramentas/resultados/`, que fica fora do git;
os números que valem a pena guardar vão para [`docs/deteccao.md`](../docs/deteccao.md).

Rode da raiz do repositório:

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

## `comparar_sessao.py` — cantando a música de verdade, no jogo

Grave uma sessão com o app e compare depois:

```bash
python -m openjam musica.txt --dispositivo "microfone" --gravar-sessao   # canta; ao sair grava
python ferramentas/comparar_sessao.py sessoes/2026-12-11_193000_Minha_musica
```

`--gravar-sessao [PASTA]` (padrão `./sessoes`) guarda, do cantor 1: o áudio bruto do microfone
(`voz.flac`), quando cada bloco chegou no relógio da música (`blocos.csv`), cada quadro que o
app analisou — com quantas amostras já tinham chegado, altura e confiança do YIN, altura
mostrada, desvio e nota-alvo (`quadros.csv`) — e a música, as notas, a latência, a tolerância,
os eventos (recomeçar/pular) e o resultado (`sessao.json`). Funciona também pelo menu.

A comparação responde:

1. **O app analisou o áudio direito?** quadros por segundo, buracos (tela travada) e se
   reanalisar as mesmas amostras dá a mesma altura (tem de dar 100%).
2. **A pontuação bate?** a do app × a mesma conta com os quadros gravados × com a gravação
   inteira reanalisada sem perder quadros.
3. **A latência está certa?** a latência que melhor encaixa esta voz nas notas. Costuma ficar
   ~25 ms acima da real (o app marca a altura no fim da janela de 46 ms); bem mais longe que
   isso, recalibre (F3) — ou você entra sistematicamente atrasado/adiantado.
4. **Onde você errou?** desvio mediano por nota, quanto da nota você cantou e quando entrou.

Gera `comparacao_notas.csv` e `comparacao_N.png` (notas-alvo, sua voz reanalisada e o que o app
mostrou, 15 s por linha) na pasta da sessão. Com recomeços, analisa a última tomada.
