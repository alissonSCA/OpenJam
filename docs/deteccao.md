# Leitura de notas: medições

Como medir: [`ferramentas/`](../ferramentas/README.md). Anote aqui cada rodada que valha a pena
comparar depois (antes/depois de mudar o detector, outro microfone, outra sala), com a data, o
equipamento e o commit.

## Referência: sala simulada (`--simular`)

Sala de mentira: 35 ms de atraso, caixa sem graves (passa-altas em 150 Hz) e sem agudos acima de
~9 kHz, eco curto e ruído em −62 dBFS. A2–A5 (voz) ou E2–E5 (guitarra), cromático, cada nota com
desvio aleatório de até ±40 cents. Tolerância ±50 cents. Detector e suavização do app.

| Timbre / detector | Notas | Quadros afinados | Pior nota | Erro p90 (mediana) | Oitava | Reconhece (mediana) | Latência medida |
|---|---|---|---|---|---|---|---|
| voz / voz | 37 | 100% | 100% | 0,1 cent | 0 | 25 ms | 35 ms |
| fundamental fraca / voz | 37 | 100% | 100% | 0,2 cent | 0 | 25 ms | 35 ms |
| vibrato ±40 cents / voz | 37 | 100% | 100% | 37,8 cents | 0 | 25 ms | 35 ms |
| corda pinçada / guitarra | 37 | 100% | 100% | 0,6 cent | 0 | 19 ms | 35 ms |

Com a tolerância do Avançado (±30 cents), o mesmo vibrato fica com **57%** dos quadros afinados:
a pontuação quadro a quadro pune um vibrato normal. Candidato a melhoria: comparar a média dos
últimos ~120 ms (o centro do vibrato) com a nota, em vez de cada quadro.

"Reconhece" conta do instante em que a nota chega ao microfone até o primeiro quadro analisado
pelo app com a nota certa (inclui a janela de 2048 amostras e a mediana de 3 quadros).

`tests/test_deteccao.py` repete estas condições (com menos notas) e falha se a leitura piorar.

## Microfones testados (`testar_microfone.py`)

| Data | Microfone | Ruído de fundo | Sinal/ruído | Banda | Observações |
|---|---|---|---|---|---|
| 2026-12-11 | Lapela sem fio 2,4 GHz (receptor USB-C, chip Jieli `3634:4155`) | −68 dBFS | 52 dB | até 16,5 kHz | Sem noise gate agressivo, sem buracos; vogal lida em 89% dos quadros, sem erro de oitava. Pico de −2,4 dBFS só falando: cuidado com o ganho ao cantar forte. |

## Caixa → sala → microfone (`avaliar_deteccao.py`)

| Data | Caixa / microfone / distância | Timbre | Quadros afinados | Erro p90 | Oitava | Latência | Commit |
|---|---|---|---|---|---|---|---|
| 2026-12-11 | saída `default` do sistema / lapela sem fio (Jieli) | voz, A2–A5 | 100% (37/37 notas) | 0,7 cent (A2–C3: 3,6–6,6) | 0 | **463 ms** | f291c96 |

Na lapela + caixa, a leitura ficou igual à da simulação; só as notas mais graves (A2–C3) têm
~+3 cents de desvio e levam ~50 ms para serem reconhecidas (contra ~25 ms nos agudos), por haver
poucos períodos na janela e a caixa reproduzir mal os graves. A latência de ida e volta de 463 ms
é alta demais para cantar sem calibrar; falta separar quanto é da saída e quanto é do sem-fio.

## Voz humana anotada (`avaliar_voz_real.py`, vocadito, 40 trechos)

2026-12-11, commit e4301de. "Pontuação" = quadros dentro das notas anotadas a ±50 cents da nota,
oitava livre (o que o app conta). "Certo" = a ±50 cents da curva real da voz.

| Caminho | Suavização | Pontuação | Voz pega | Certo | Oitava | Saltos/s |
|---|---|---|---|---|---|---|
| direto (arquivo → detector) | bruto | 78,7% | 97,0% | 93,2% | 2,2% | 0,75 |
| direto | app | 77,0% | 97,0% | 82,1% | 2,2% | 1,11 |
| caixa `default` → lapela (latência 464 ms) | bruto | — | 74,6% | 63,6% | 8,5% | 2,26 |
| caixa → lapela | app | — | 74,6% | 60,2% | 8,2% | 2,00 |

O que isso mostra:

- **O detector acompanha bem a voz real** (93% dos quadros a ±50 cents da curva anotada).
- **A mediana do app só atrasa a curva em 1 quadro (~17 ms)**: comparada com a anotação atrasada
  1 quadro, volta aos mesmos 93%. Não tira erros de oitava (2,2% → 2,2%), porque eles duram
  vários quadros. Uma mediana centrada daria o mesmo resultado sem atraso, mas precisa de 1
  quadro do futuro.
- **A maior parte do "fora da nota" é a própria voz**: mesmo com o detector seguindo a voz,
  só 79% dos quadros ficam a ±50 cents da nota anotada (64% a ±30 cents) — escorregões na
  entrada da nota, vibrato, ornamentos.
- Simulação de pontuação contra as notas anotadas (YIN bruto):

  | Regra | ±50 cents | ±30 cents |
  |---|---|---|
  | hoje (quadro a quadro) | 78,6% | 64,4% |
  | ignorar os primeiros 80 ms de cada nota | 83,6% | 70,7% |
  | + média dos últimos 120 ms (centro do vibrato) | 84,6% | 75,1% |
  | só a média de 120 ms (sem folga no ataque) | 69,8% | — |

  A média sozinha piora (no começo da nota ela ainda carrega a nota anterior); com a folga no
  ataque, as duas juntas são o maior ganho, sobretudo no Avançado.
- **Pela caixa → lapela a leitura cai muito** (oitava 8,5%, voz pega 75%; três trechos quase
  sumiram). Parte é da caixa (pequena, sem graves) e da sala, que não existem quando a pessoa
  canta direto no microfone; falta medir com a voz do próprio usuário.

## Mudança na leitura e na pontuação da voz (2026-12-11)

Com base na tabela acima, no app:

1. **Voz sem a mediana**: o app usa o YIN direto (confiança > 0,5). A mediana só atrasava a curva
   e não tirava erros de oitava; com oitava livre eles já não contam nem aparecem (o desenho põe o
   canto na oitava da nota). Na guitarra a mediana continua (não medida com dados reais).
2. **Scorer**: os primeiros 80 ms de cada nota (até 30% das notas curtas) não contam, e o desvio
   de cada quadro é a média dos desvios dos últimos 120 ms **da mesma nota, depois do ataque**.

Medido com o próprio `Scorer` nas 40 vozes do vocadito (notas do anotador 1, oitava livre):

| | ±50 cents (Intermediário) | ±30 cents (Avançado) |
|---|---|---|
| antes (mediana + quadro a quadro) | 76,3% | 62,6% |
| YIN direto, regra antiga | 78,0% | 63,5% |
| **agora** (folga 80 ms + média 120 ms) | **90,2%** | **80,9%** |

Outros valores testados: folga 50/80/120 ms × janela 90/120/180 ms dão de 88,6% a 91,0% (±50);
média que atravessa o início da nota piora (carrega a nota anterior e o escorregão de entrada).

A regra não ficou frouxa com quem desafina — as mesmas vozes deslocadas de propósito:

| Deslocamento | ±50: antes → agora | ±30: antes → agora |
|---|---|---|
| +25 cents | 69,9% → 84,3% | 46,8% → 57,4% |
| +40 cents | 57,8% → 68,8% | 23,6% → 21,4% |
| +60 cents | 26,5% → 22,0% | 11,2% → 6,1% |
| +100 cents | 7,6% → 2,0% | 3,8% → 0,7% |

Dentro da tolerância, a oscilação natural pesa menos; fora dela, a punição ficou maior.
