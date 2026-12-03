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
python -m openjam exemplos/ode_faixas              # faixas separadas (multitrack)
python -m openjam ~/Musicas/minha_musica.zip       # zip com as faixas separadas
```

**Use fones de ouvido**, para o microfone não captar a voz-guia.

### Teclas

| Tecla | Ação |
|---|---|
| `ESPAÇO` | tocar / pausar |
| `R` | recomeçar |
| `← →` | voltar / avançar 5 s |
| `1`…`9`, `TAB` | escolher qual voz você vai cantar (no dueto: o cantor 1) |
| `SHIFT`+`1`…`9` | (dueto) escolher a voz do cantor 2 |
| `X` | (dueto) trocar as vozes entre os dois cantores |
| `V` | volume da **sua** faixa (faixas separadas): mudo → 20% → 100% |
| `B` | volume do acompanhamento: 100% → 50% → mudo |
| `G` | voz-guia sintetizada: desligada → só a sua voz → todas as vozes |
| `C` | mostrar/ocultar a curva real do cantor (vozes extraídas de faixas) |
| `O` | oitava livre (homem cantando melodia escrita para voz feminina e vice-versa) |
| `[` `]` | transpor a música −/+ 1 semitom (ajustar à sua tessitura; não vale para faixas gravadas) |
| `-` `=` | latência −/+ 10 ms (se a trilha aparecer "atrasada" em relação às notas) |
| `ESC` | sair |

## Formatos suportados

| Formato | Extensões | Vozes | Letra | Observações |
|---|---|---|---|---|
| **UltraStar** | `.txt` | P1/P2 (duetos) | ✔ | Padrão aberto de karaokê; milhares de músicas na comunidade. Toca o `#MP3` se estiver na mesma pasta. |
| **MusicXML** | `.musicxml` `.xml` `.mxl` | cada parte e cada `<voice>` | ✔ | Exportado por MuseScore, Finale, Sibelius, Dorico. Ideal para coral. |
| **MIDI** | `.mid` `.midi` | cada trilha/canal | ✔ (eventos *lyrics*) | Canal 10 (percussão) é ignorado por ora. |
| **Áudio** | `.wav` (`.mp3` `.flac` `.ogg` com `soundfile`/`librosa`) | 1 (melodia extraída) | ✘ | Só gravações **monofônicas** (voz a cappella, instrumento solo). |

| **Faixas separadas** | pasta ou `.zip` com `.wav` `.ogg` `.flac` `.mp3` | uma por faixa de voz | se houver partitura | Ver seção abaixo. |

Para adicionar um formato: escreva `load_xxx(path) -> Song` em `openjam/importers/` e registre em `IMPORTERS`.

## Faixas separadas (multitrack / "kit de ensaio")

Se você tem cada voz e cada instrumento num arquivo separado, o OpenJam toca **todas as faixas
juntas** e **abaixa a sua** automaticamente: você ouve o resto do grupo e canta a sua parte.

![faixas](exemplos/preview_faixas_13s.png)

```
minha_musica/              (ou minha_musica.zip)
  lead_vocals.wav          ← faixas de voz: viram vozes cantáveis
  background_vocals.wav
  drums.wav  bass.wav ...  ← o resto: acompanhamento
  partitura.musicxml       ← opcional: se existir, as notas vêm dela
  openjam.toml             ← opcional: diz o que é cada faixa
```

- **Sem partitura, as notas vêm das próprias faixas de voz**: o OpenJam extrai a melodia de cada
  uma (fica em cache em `~/.cache/openjam`, então só demora na primeira vez). A tecla `C` mostra
  também a **curva real** do cantor por trás das barras — útil para copiar o jeito de cantar
  (deslizes, floreios, vibrato), não só as notas.
- **O papel de cada faixa é adivinhado pelo nome**: `vocal`, `voz`, `lead`, `soprano`, `tenor`...
  viram voz; o resto vira acompanhamento. Num coral (se houver soprano/contralto/tenor), `baixo`
  conta como voz. Prefixos e sufixos comuns são removidos, e nomes como `Lead Vocals` viram
  "Voz principal". O título e o artista saem do prefixo comum (`Artista - Música-...`).
- **`openjam.toml`** deixa tudo explícito — veja o exemplo comentado em
  [`exemplos/ode_faixas/openjam.toml`](exemplos/ode_faixas/openjam.toml): título, partitura,
  tipo de cada faixa, a que voz da partitura ela corresponde, volume e atraso (para faixas
  exportadas desalinhadas).
- **Letra estilo karaokê**: coloque um `.lrc` (letra sincronizada) na pasta — veja a seção abaixo.
  Ou coloque um UltraStar `.txt` da música: aí notas **e** sílabas vêm dele.
- **Zip**: é extraído uma única vez para o cache (`~/.cache/openjam/zips`).
- Com faixas, a voz-guia sintetizada começa desligada (a própria faixa já serve de guia) — `G` liga.
- **Só tem a música pronta (mixada)?** Separe as faixas com o [Demucs](https://github.com/facebookresearch/demucs)
  (`pip install demucs && demucs musica.mp3`) e abra a pasta resultante.

## Dueto (dois cantores, dois microfones)

Com uma **interface de áudio de 2 entradas** (ou qualquer placa com entrada estéreo), cada canal
vira um cantor, com sua trilha, seu afinador e sua pontuação. As faixas das duas vozes abaixam.

```bash
python -m openjam --dispositivos                       # ache o número da sua interface
python -m openjam musica --dueto --dispositivo 3       # canal 1 = cantor 1 (voz 1), canal 2 = cantor 2 (voz 2)
python -m openjam musica --dueto --voz 2 --voz2 1      # inverte as vozes
python -m openjam musica --dueto --canais 3,4          # outras entradas da interface
```

![dueto](exemplos/preview_dueto_10s.png)

- Os dois podem cantar **a mesma voz** (`SHIFT+1` com o cantor 1 na voz 1): vira uma disputa.
- Um microfone por pessoa: o detector segue **um** som por canal; duas vozes no mesmo microfone confundem.
- Se aparecer "Não consegui abrir 2 canal(is)", o dispositivo padrão do sistema é mono — escolha a
  interface com `--dispositivo`.
- Use fones: com caixas de som, cada microfone capta o outro cantor e o playback.

## Letra (karaokê)

Há dois jeitos de ter letra na tela:

1. **UltraStar `.txt`** — cada sílaba presa à sua nota (o karaokê "completo"). Funciona sozinho ou
   dentro de uma pasta de faixas (aí as notas também vêm dele).
2. **`.lrc` (letra sincronizada por linha)** — o formato mais comum de letra com tempo; há milhões
   em sites como o [LRCLIB](https://lrclib.net). A linha atual vai "pintando" no ritmo e a próxima
   aparece embaixo. Se o `.lrc` for do tipo estendido (`<mm:ss.xx>` antes de cada palavra), cada
   palavra acende na hora certa.

O `.lrc` é encontrado automaticamente na pasta das faixas, ao lado do arquivo da música
(`musica.mid` + `musica.lrc`), pela chave `letra = "..."` do `openjam.toml`, ou com
`--letra arquivo.lrc`. Se a letra estiver adiantada/atrasada, ajuste com a tag `[offset:+200]`
(ms) no topo do arquivo.

## Arquitetura

```
openjam/
  model.py        Note / Voice / Song — modelo interno (segundos + altura MIDI)
  importers/      um módulo por formato → todos produzem Song (stems.py: pastas/zips de faixas)
  pitch.py        detector YIN em NumPy (<1 cent de erro, ~0,1 ms por quadro)
  lyrics.py       letra sincronizada .lrc (por linha ou por palavra)
  scoring.py      compara canto × nota (tolerância em cents, oitava livre, notas douradas)
  audio_io.py     microfone (sounddevice), entrada simulada, síntese da voz-guia
  engine.py       motor de áudio multitrack: mistura as faixas em tempo real; é o relógio da música
  app.py          interface pygame: piano-roll rolando, afinador, letra, painel de faixas, resultado
  demo.py         música demo, cantor sintético, exportadores UltraStar/MIDI
tests/            testes automáticos + renderização da interface sem janela
```

Fluxo em tempo real (60 vezes por segundo):

```
microfone → buffer circular → YIN (2048 amostras) → mediana curta → compensação de latência
         → Scorer (nota ativa da voz escolhida) → desenho (trilha verde/laranja + afinador)
```

Toda a saída de som (faixas, acompanhamento, voz-guia) passa pelo `AudioEngine`, e o relógio da
tela é a posição do próprio áudio — por isso nada escorrega, mesmo em músicas longas.

Princípio: **tudo vira `Song` com tempos em segundos e altura MIDI**. A interface, a pontuação
e os futuros módulos de instrumento não sabem de que arquivo a música veio.

## Testes

```bash
python -m pytest tests          # ou: python tests/test_openjam.py && python tests/test_faixas.py
python tests/render_preview.py  # gera capturas da interface com um "cantor" simulado
```

Os testes cobrem: precisão do YIN, UltraStar com dueto/notas douradas/freestyle, MusicXML com
duas vozes na mesma pauta + ligadura + acorde + andamento, ida e volta MIDI/UltraStar,
pontuação (cantor afinado, desafinado, uma oitava abaixo, cantando a voz errada) e extração de
melodia de WAV.

## Roteiro (próximos passos)

**Voz**
- [ ] Tela inicial com biblioteca de músicas (navegar pastas, capa, melhor pontuação)
- [x] Faixas separadas: tocar o resto do grupo e abaixar a sua voz
- [x] Letra sincronizada `.lrc` em estilo karaokê
- [x] Dueto com dois microfones (interface de 2 canais)
- [ ] Modo "todas as vozes" para uma pessoa (segue a voz que tem nota a cada momento)
- [ ] Alinhar uma letra em texto puro automaticamente com a faixa de voz (Whisper)
- [ ] Integrar o Demucs: abrir uma música mixada e separar as faixas automaticamente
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
