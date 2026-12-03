# OpenJam 🎶

Programa **open source em Python** para estudar música, no estilo Yousician/SingStar.
A meta é cobrir **canto, guitarra, baixo, teclado e bateria**. A primeira versão é para **canto**: funciona como um karaokê que mostra a **nota esperada**
e o **tom que você está cantando**, em tempo real, com pontuação e **várias vozes**
(duetos, corais SATB, melodia + harmonia).

![preview](exemplos/preview_voz2_14s.png)

## Instalação

Requer Python 3.10+.

```bash
pip install -r requirements.txt
```

- **Linux**: o `sounddevice` precisa do PortAudio → `sudo apt install libportaudio2`
- **Windows/macOS**: o PortAudio já vem junto com o `sounddevice`.
- No macOS, autorize o Terminal/Python a usar o microfone.

## Uso

```bash
python -m openjam                                  # demo: Ode à Alegria a 2 vozes
python -m openjam exemplos/ode_alegria_dueto.txt   # UltraStar (karaokê)
python -m openjam coral.musicxml --voz 2           # cantar a 2ª voz
python -m openjam musica.mid --audio playback.mp3  # MIDI + acompanhamento
python -m openjam gravacao_professor.wav           # extrai a melodia de uma gravação
python -m openjam --info arquivo.mxl               # lista as vozes encontradas
python -m openjam --dispositivos                   # lista microfones
python -m openjam --dispositivo 2 --latencia 80    # escolhe o microfone e a latência
```

**Use fones de ouvido**, para o microfone não captar a voz-guia.

### Teclas

| Tecla | Ação |
|---|---|
| `ESPAÇO` | tocar / pausar |
| `R` | recomeçar |
| `← →` | voltar / avançar 5 s |
| `1`…`9`, `TAB` | escolher qual voz você vai cantar |
| `G` | voz-guia: desligada → só a sua voz → todas as vozes |
| `O` | oitava livre (homem cantando melodia escrita para voz feminina e vice-versa) |
| `[` `]` | transpor a música −/+ 1 semitom (ajustar à sua tessitura) |
| `-` `=` | latência −/+ 10 ms (se a trilha aparecer "atrasada" em relação às notas) |
| `ESC` | sair |

## Formatos suportados

| Formato | Extensões | Vozes | Letra | Observações |
|---|---|---|---|---|
| **UltraStar** | `.txt` | P1/P2 (duetos) | ✔ | Padrão aberto de karaokê; milhares de músicas na comunidade. Toca o `#MP3` se estiver na mesma pasta. |
| **MusicXML** | `.musicxml` `.xml` `.mxl` | cada parte e cada `<voice>` | ✔ | Exportado por MuseScore, Finale, Sibelius, Dorico. Ideal para coral. |
| **MIDI** | `.mid` `.midi` | cada trilha/canal | ✔ (eventos *lyrics*) | Canal 10 (percussão) é ignorado por ora. |
| **Áudio** | `.wav` (`.mp3` `.flac` `.ogg` com `soundfile`/`librosa`) | 1 (melodia extraída) | ✘ | Só gravações **monofônicas** (voz a cappella, instrumento solo). |

Para adicionar um formato: escreva `load_xxx(path) -> Song` em `openjam/importers/` e registre em `IMPORTERS`.

## Arquitetura

```
openjam/
  model.py        Note / Voice / Song — modelo interno (segundos + altura MIDI)
  importers/      um módulo por formato → todos produzem Song
  pitch.py        detector YIN em NumPy (<1 cent de erro, ~0,1 ms por quadro)
  scoring.py      compara canto × nota (tolerância em cents, oitava livre, notas douradas)
  audio_io.py     microfone (sounddevice), entrada simulada, relógio, síntese da voz-guia
  app.py          interface pygame: piano-roll rolando, afinador, letra, resultado
  demo.py         música demo, cantor sintético, exportadores UltraStar/MIDI
tests/            testes automáticos + renderização da interface sem janela
```

Fluxo em tempo real (60 vezes por segundo):

```
microfone → buffer circular → YIN (2048 amostras) → mediana curta → compensação de latência
         → Scorer (nota ativa da voz escolhida) → desenho (trilha verde/laranja + afinador)
```

Princípio: **tudo vira `Song` com tempos em segundos e altura MIDI**. A interface, a pontuação
e os futuros módulos de instrumento não sabem de que arquivo a música veio.

## Testes

```bash
python -m pytest tests          # ou: python tests/test_openjam.py
python tests/render_preview.py  # gera capturas da interface com um "cantor" simulado
```

Os testes cobrem: precisão do YIN, UltraStar com dueto/notas douradas/freestyle, MusicXML com
duas vozes na mesma pauta + ligadura + acorde + andamento, ida e volta MIDI/UltraStar,
pontuação (cantor afinado, desafinado, uma oitava abaixo, cantando a voz errada) e extração de
melodia de WAV.

## Roteiro (próximos passos)

**Voz**
- [ ] Tela inicial com biblioteca de músicas (navegar pastas, capa, melhor pontuação)
- [ ] Separar a voz de uma música completa (Demucs) para gerar UltraStar automaticamente
- [ ] Exercícios gerados: escalas, intervalos, arpejos, "repita a frase"
- [ ] Modo prática: repetir um trecho em loop e diminuir o andamento
- [ ] Histórico de progresso (SQLite) e relatório de notas mais desafinadas
- [ ] Gravar a performance e exportar WAV

**Outros instrumentos** — reaproveitam `Song`/`Voice` (campo `instrument`) e o piano-roll:
- [ ] **Baixo**: monofônico → o mesmo YIN funciona (ajustar `fmin` ≈ 35 Hz, quadro 4096)
- [ ] **Teclado**: entrada **MIDI** (`mido` + `python-rtmidi`) — exato e sem latência; áudio polifônico como alternativa (CQT/chroma)
- [ ] **Guitarra**: notas soltas com YIN; acordes com chroma/CQT ou modelo leve (ex.: Basic Pitch); exibição em tablatura
- [ ] **Bateria**: detecção de ataques (onset) + classificação bumbo/caixa/prato por banda de frequência, ou bateria eletrônica via MIDI; pontuação por precisão de tempo (ms) em vez de altura

## Licença

MIT — veja `LICENSE`. A música demo ("Ode à Alegria", Beethoven) é de domínio público.
