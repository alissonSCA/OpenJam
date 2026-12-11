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
