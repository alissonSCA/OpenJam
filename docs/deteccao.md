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
