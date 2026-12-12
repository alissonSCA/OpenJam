<p align="center"><img src="docs/logo.png" alt="OpenJam" width="480"></p>

# OpenJam

Programa **open source em Python** para estudar música, no estilo Yousician/SingStar.
A meta é cobrir **canto, guitarra, baixo, teclado e bateria**; a versão atual é para **canto**,
**guitarra (notas soltas e acordes)**, **baixo** (em teste) e, numa primeira versão, **teclado** e
**bateria** via MIDI — veja [Guitarra](#guitarra), [Baixo](#baixo) e [Teclado e bateria](#teclado-e-bateria-midi).

Funciona como um karaokê que mostra a **nota esperada** e o **tom que você está cantando** em tempo
real, com pontuação, **várias vozes**, **faixas separadas** (você ouve o resto do grupo e a sua voz
abaixa), **letra estilo karaokê** e **dueto** com dois microfones.

![preview](exemplos/preview_voz2_14s.png)

## Recursos

- **Menu inicial**: escolha o instrumento e a música numa lista com **busca por título ou artista**.
- **Tocar × Estudar**: a aba **Tocar** abre as músicas; a aba **Estudar** mostra as **atividades**
  do aluno — as do professor e os **pacotes de exercícios do OpenJam** (Iniciante /
  Intermediário / Avançado: escalas de solo com **backing track** na guitarra e vocalises no
  canto), que se importa com `F7` (ver [Estudar](#estudar-exercícios)).
- **Para usar em aula**: cada aluno tem **sua conta local** (nível, recordes, atividades) e o
  professor envia **atividades em `.zip`** — roteiro com exercícios (do OpenJam ou criados por
  ele), partituras do MuseScore/Guitar Pro/MIDI, PDFs e vídeos do YouTube — e recebe de volta uma
  **entrega** com os resultados (ver [Alunos e atividades](#alunos-recordes-e-atividades-do-professor)).
- **Recordes**: cada música e exercício guarda o melhor do aluno e o da máquina; bater o recorde
  ganha confete e fanfarra.
- **Avatar, meta semanal e sequência** (estilo Duolingo): cada aluno monta o seu avatar — sóbrio
  ou maluco — com itens que podem chegar em pacotes, como os de Natal (ver [`docs/avatar.md`](docs/avatar.md)).
- **Turma**: o aluno pratica em casa e na escola; a entrega semanal, recebida no computador do
  professor pelo **código do aluno**, soma a prática de casa. Ranking por minutos da semana,
  medalhas, sequência com folga e proteções (ver [`docs/turma.md`](docs/turma.md)).

- **Afinação em tempo real**: trilha verde (afinado) / laranja (desafinado) sobre as notas,
  afinador em cents, **nota de 0 a 100** com notas douradas (ver [Nota](#nota-e-precisão)).
- **Muitos formatos**: UltraStar, MusicXML (MuseScore, Finale, Sibelius…), MIDI, gravações WAV/MP3
  e **pastas ou zips de faixas separadas**.
- **Várias vozes**: duetos, coral SATB, melodia + harmonia — escolha qual cantar a qualquer momento.
- **Faixas separadas (multitrack)**: todas tocam juntas e a sua abaixa (mudo / 20% / 100%).
  Sem partitura, as notas são **extraídas das próprias faixas de voz**.
- **Letra karaokê**: sílaba por sílaba (UltraStar) ou linha por linha "pintando" (`.lrc`).
- **Dueto**: dois cantores, dois canais de uma interface de áudio, cada um com sua pontuação.
- **Linhas de compasso e de tempo** no piano-roll: vêm da partitura ou, em faixas sem
  partitura, são **detectadas no áudio** (bateria/acompanhamento).
- **Para estudar**: oitava livre, transposição, voz-guia sintetizada, ajuste de latência.

## Instalação

### Instaladores (sem precisar de Python)

Baixe o arquivo do seu sistema na página de
[**versões (Releases)**](https://github.com/alissonSCA/OpenJam/releases/latest):

| Sistema | Arquivo | Como instalar |
|---|---|---|
| **Windows** 10/11 | `OpenJam-X.Y.Z-windows-setup.exe` | Abra e siga o assistente. Se o SmartScreen avisar, clique em *Mais informações → Executar assim mesmo*. Também há a versão `…-windows-portatil.zip` (é só descompactar). |
| **macOS** Apple Silicon (M1/M2/M3…) | `OpenJam-X.Y.Z-macos-arm64.dmg` | Abra o `.dmg` e arraste o OpenJam para *Aplicativos*. Na 1ª vez: botão direito no app → *Abrir* (o app não é assinado pela Apple). |
| **macOS** Intel | `OpenJam-X.Y.Z-macos-x86_64.dmg` | Igual ao de cima. |
| **Linux** Ubuntu/Debian/Mint | `openjam_X.Y.Z_amd64.deb` | `sudo apt install ./openjam_X.Y.Z_amd64.deb` — aparece no menu de aplicativos e no terminal como `openjam`. |
| **Linux** (qualquer distro) | `OpenJam-X.Y.Z-linux-x86_64.AppImage` | `chmod +x OpenJam-*.AppImage` e abra. Para criar o atalho no menu: `./OpenJam-*.AppImage --instalar-atalho`. |

Os comandos de linha (`--perfis`, `--turma`, `--nova-atividade`…) funcionam com o programa
instalado: no Linux, `openjam --perfis`; no macOS,
`/Applications/OpenJam.app/Contents/MacOS/OpenJam --perfis`; no Windows, use o
`openjam-cli.exe` da pasta de instalação. Os dados dos alunos ficam na pasta do usuário, então
atualizar ou desinstalar o OpenJam não apaga perfis nem recordes.

Para gerar os instaladores você mesmo, veja [`packaging/README.md`](packaging/README.md).

### Pelo código-fonte

Requer Python 3.10+.

```bash
git clone https://github.com/alissonSCA/OpenJam.git
cd OpenJam
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m openjam                                      # menu: escolha instrumento e música
```

- **Linux**: para o OpenJam aparecer no menu de aplicativos com o ícone (no Wayland a dock só
  mostra o ícone assim), rode uma vez `python -m openjam --instalar-atalho`
  (`--remover-atalho` desfaz).
- **Linux**: o `sounddevice` precisa do PortAudio → `sudo apt install libportaudio2`
  (Fedora: `sudo dnf install portaudio`; Arch: `sudo pacman -S portaudio`).
- **Windows/macOS**: o PortAudio já vem junto com o `sounddevice`.
- No macOS, autorize o Terminal/Python a usar o microfone.

**Use fones de ouvido**: com caixas de som o microfone capta o playback e a voz-guia.

## Uso

```bash
python -m openjam                                  # menu inicial (biblioteca de músicas)
python -m openjam --biblioteca ~/Karaoke           # menu, procurando músicas também nessa pasta
python -m openjam --demo                           # demo direto: Ode à Alegria a 2 vozes
python -m openjam exemplos/ode_alegria_dueto.txt   # UltraStar (karaokê)
python -m openjam coral.musicxml --voz 2           # cantar a 2ª voz
python -m openjam musica.mid --audio playback.mp3  # MIDI + acompanhamento
python -m openjam gravacao_professor.wav           # extrai a melodia de uma gravação
python -m openjam exemplos/ode_faixas              # pasta de faixas separadas
python -m openjam minha_musica.zip                 # zip com as faixas separadas
python -m openjam musica --dueto --dispositivo 24  # dueto (ver "Dueto")
python -m openjam --info arquivo.mxl               # só lista as vozes e faixas encontradas
python -m openjam --dispositivos                   # lista os dispositivos de áudio
python -m openjam --perfil Ana                     # entra direto como a aluna Ana
python -m openjam --importar semana3.zip --perfil Ana   # importa uma atividade do professor
python -m openjam --nova-atividade                 # (professor) cria uma atividade e gera o .zip
```

Opções úteis: `--voz N` (voz que você canta), `--transpor N` (semitons), `--latencia MS`,
`--tolerancia CENTS`, `--letra arquivo.lrc`, `--dispositivo` (entrada), `--saida` (saída),
`--guia 0|1|2`, `--sem-som`, `--simular arquivo.wav` (usa um WAV como se fosse o microfone).
Veja todas com `python -m openjam --help`.

### Menu inicial

Sem um arquivo na linha de comando, o OpenJam abre o menu. Ele lista as músicas de
`~/Músicas/OpenJam` (ou `~/Music/OpenJam`), da pasta `exemplos/` e das pastas passadas com
`--biblioteca PASTA` (pode repetir) ou na variável `OPENJAM_BIBLIOTECA`. Cada arquivo de música vira
um item; uma subpasta com `openjam.toml` ou com 2+ áudios é uma música de faixas separadas; numa
pasta com partitura (ex.: UltraStar `.txt` + `.mp3`), o áudio é o acompanhamento e não aparece
sozinho. Título e artista vêm do próprio arquivo (`#TITLE`/`#ARTIST`, MusicXML, `openjam.toml`) ou
do nome no formato `Artista - Título`. Nomes gerados pelo **Moises**
(`Artista - Título _Official Video_-C minor-120bpm-440hz.zip`) são limpos, e o tom, o andamento e
a afinação (quando não é Lá = 440 Hz) aparecem na lista. Se a música tiver letra `.lrc` com
`[ti:]`/`[ar:]`, o título e o artista vêm dela.

| Tecla | Ação |
|---|---|
| digitar | buscar por título, artista ou nome do arquivo (ignora acentos e maiúsculas) |
| `↑ ↓` `PgUp` `PgDn` | escolher a música (ou clique; duplo clique toca) |
| `F1` | alternar **Tocar** (músicas) / **Estudar** (atividades) — abas no alto, à direita |
| `ENTER` | cantar a música escolhida (ou começar o exercício) |
| `← →` | trocar de instrumento (**Voz**, **Guitarra**, **Baixo**, **Teclado** ou **Bateria**) |
| `F2` | (Guitarra / Baixo) abrir o afinador |
| `F3` | calibrar a latência do instrumento escolhido (botão "Latência" no alto, à direita) |
| `F4` | exigência da pontuação: Iniciante → Intermediário → Avançado (botão "Exigência"; fica salvo) |
| `F8` | **entrada de áudio**: escolher a interface (ou o microfone) e o canal, com medidor de nível e a nota que está chegando (botão "Entrada", no alto; fica salvo pelo nome do aparelho e vale para músicas, afinador e calibração — `--dispositivo`/`--canais` valem por cima) |
| `TAB` | ordenar por título / artista |
| `F5` | procurar músicas novas nas pastas |
| `F6` | trocar de aluno (ou clique no nome, no alto) |
| `F7` / `Ctrl+O` | (Estudar) importar uma atividade do professor ou um pacote de exercícios do OpenJam — ou arraste o `.zip` para a janela |
| `Ctrl+L` | letra sincronizada da música escolhida: adicionar, trocar, remover, deslocar (ver [Letra](#letra-karaokê)) |
| `ESC` | limpar a busca; com a busca vazia, sair |

Durante a música, `ESC` volta para o menu.

### Estudar (exercícios)

![estudar](exemplos/preview_estudar.png)

Na aba **Estudar** (`F1`) ficam só as atividades que o aluno importou, do instrumento escolhido.
Os exercícios gerados pelo próprio OpenJam vêm em **pacotes por nível** — "Exercícios de
guitarra — Iniciante", "… — Intermediário", "… — Avançado", e o mesmo para o canto — que
aparecem na lista do `F7` (ou `--pacotes` / `--importar openjam:guitarra-iniciante`). Assim a
lista fica limpa: só o que o professor mandou e o que o aluno escolheu. O painel à direita mostra o objetivo, as dicas e, na guitarra, **o desenho da escala no braço**
(1ª corda em cima, como na tablatura; a tônica em quadrado dourado).

| | Iniciante | Intermediário | Avançado |
|---|---|---|---|
| **Guitarra** (escalas sobre backing track) | pentatônica de Mi (aberta) e de Lá (casa 5), maior de Sol (aberta), palhetada alternada — semínimas, 70–85 bpm | pentatônica em grupos de 3, escala blues (12 compassos), menor natural, dórico (funk) — colcheias | pentatônica em grupos de 4 (semicolcheias), maior em 3 notas por corda (tercinas), arpejos que seguem os acordes, menor harmônica |
| **Canto** (vocalises com piano) | notas longas, escala de 5 notas, terças | arpejo maior, escala maior, quintas e oitavas, escala menor | escala de 9 notas (agilidade), salto de oitava e descida, cromática |

O exercício abre como uma música: tablatura (ou piano-roll), nota de 0 a 100, mesma régua de
**exigência** (`F4`) e de latência. O **acompanhamento é sintetizado** (bateria, baixo e teclado
em rock, pop, balada, blues ou funk; piano no canto), com **1 compasso de contagem**; o acorde que
está soando (e o próximo) aparece no alto. `B` muda o volume do acompanhamento, `M` liga o
metrônomo, `G` a guia e `[` `]` transpõem — o acompanhamento é refeito no tom novo. Na guitarra a
**tônica é nota dourada** (vale o dobro). Os vocalises que "sobem meio tom" trocam o acorde junto.

```bash
python -m openjam --exercicios              # lista (id, nível, andamento)
python -m openjam --exercicio g-blues-la    # abre direto um exercício
```

![blues](exemplos/preview_estudar_blues.png)

Detalhes e como criar novos exercícios: [`docs/estudar.md`](docs/estudar.md).

### Alunos, recordes e atividades do professor

![atividade](exemplos/preview_atividade.png)

- **Alunos.** Ao abrir, a tela *Quem vai estudar?* mostra um cartão por aluno com o **avatar**,
  o anel da **meta semanal** e a **sequência de dias** (`N` cria, `F2` edita nome, código, traço,
  avatar e meta, `DEL` apaga; `T` turma, `C` conquistas). Exigência, aba, instrumento, recordes, tempo de prática e atividades
  são de cada um; latência e dispositivos são da máquina. Sem senha: é um perfil de
  conveniência.
- **Recordes.** Toda música ou exercício tocado até o fim registra o resultado, separado por
  instrumento, voz e exigência. O 1º resultado já é recorde. Bater o seu recorde, ou o da
  máquina (de outro aluno), mostra **NOVO RECORDE!** com confete e fanfarra. Em vez do número de
  tentativas, o resultado mostra o **tempo de prática** naquela música. As listas mostram
  **★ 85**.
- **Atividades.** O professor monta um `atividade.toml` com o roteiro — texto, vídeo (abre no
  navegador), PDF (abre no leitor), exercício do OpenJam com ajustes, **exercício novo** (forma,
  tônica, acordes, estilo, figura… ou graus e tonalidades no canto) ou **qualquer partitura**
  (MuseScore, Guitar Pro, MIDI) com trilha e andamento — e manda o `.zip`. O aluno importa,
  segue o roteiro na aba Estudar (✔ quando atinge a meta ou vê o material) e gera a **entrega**
  (`E`): uma página HTML com os resultados. `--entregas PASTA` junta as da turma numa tabela/CSV.

![recorde](exemplos/preview_recorde.png)

Formato completo, exemplos e segurança do pacote: [`docs/atividades.md`](docs/atividades.md).
Para gerar o `atividade.toml` com uma IA (o professor descreve só a música), anexe
[`docs/guia-atividades-para-ia.md`](docs/guia-atividades-para-ia.md) na conversa.

### Teclas durante a música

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
| `M` | metrônomo (faixa de clique, ex.: do Moises): liga/desliga |
| `O` | oitava livre (homem cantando melodia escrita para voz feminina e vice-versa) |
| `[` `]` | transpor −/+ 1 semitom (não vale para faixas gravadas) |
| `T` | (guitarra) tablatura ↔ piano-roll |
| `H` | (teclado) só a mão direita → só a esquerda → as duas |
| `S` | (teclado/bateria) som do OpenJam para o que você toca (controlador sem som próprio) |
| `-` `=` | latência −/+ 10 ms (se a sua trilha aparecer atrasada em relação às notas) |
| `,` `.` | letra `.lrc` 50 ms mais cedo / mais tarde (fica gravado) |
| `ESC` | sair (ou voltar ao menu) |

## Escolhendo o microfone / interface de áudio

`python -m openjam --dispositivos` lista **todos** os dispositivos. Para entrada, interessam só os
que têm `in` maior que zero. No Linux, o mesmo aparelho costuma aparecer de duas formas:

| Como aparece | Exemplo | Quando usar |
|---|---|---|
| **PulseAudio/PipeWire** (`alsa_input.usb-...`) | `24 alsa_input.usb-HD-II_HD-II-00.analog-stereo, PulseAudio (2 in, 0 out)` | **Recomendado.** Compartilhado com outros programas, converte a taxa de amostragem sozinho. |
| **ALSA direto** (`hw:X,Y`) | `13 HD-II: USB Audio (hw:4,0), ALSA (2 in, 2 out)` | Latência um pouco menor, mas **toma o aparelho só para si** (outros programas ficam sem som) e falha se ele não aceitar 44,1 kHz. |
| `default`, `pulse`, `pipewire` | `17 default, ALSA (128 in, 128 out)` | O dispositivo padrão do sistema — funciona se a interface já for o padrão nas configurações de som. |
| `...monitor` | `23 alsa_output....monitor` | **Não** é microfone: é o que está **saindo** nas caixas/fones. Evite. |
| Webcam, HDMI | `EMEET SmartCam`, `HDMI` | Microfone da webcam (serve num aperto); HDMI não tem entrada. |

Os números mudam quando você liga/desliga aparelhos; dá para usar **parte do nome**, que é estável
(até o número de série que alguns aparelhos têm no nome, ex. `--dispositivo 4250323033333313`):

```bash
python -m openjam musica --dispositivo alsa_input.usb-HD-II            # entrada: a interface
python -m openjam musica --saida alsa_output.usb-HD-II                 # saída: fones na interface
```

Numa interface de 2 entradas no perfil estéreo, o **canal 1 é a entrada 1** e o **canal 2 é a
entrada 2**. No modo solo o OpenJam escuta o canal 1 (mude com `--canais 2`).

## Formatos suportados

| Formato | Extensões | Vozes | Letra | Observações |
|---|---|---|---|---|
| **UltraStar** | `.txt` | P1/P2 (duetos) | ✔ sílabas | Padrão aberto de karaokê; milhares de músicas na comunidade. Toca o `#MP3` da mesma pasta. |
| **MusicXML** | `.musicxml` `.xml` `.mxl` | cada parte e cada `<voice>` | ✔ sílabas | Exportado por MuseScore, Finale, Sibelius, Dorico. Ideal para coral. |
| **MIDI** | `.mid` `.midi` | cada trilha/canal | ✔ (eventos *lyrics*) | Canal 10 (percussão) vira a voz "Bateria"; pianos/órgãos viram teclado. |
| **Guitar Pro** | `.gp3` `.gp4` `.gp5` `.gpx` `.gp` | cada trilha (bateria por último) | — | Tablatura com corda/casa do arquivo, ritornelos, andamento, ligados, bends. Ver [Guitarra](#guitarra). |
| **Áudio** | `.wav` `.mp3` `.flac` `.ogg` | 1 (melodia extraída) | — | Só gravações **monofônicas** (voz a cappella, instrumento solo). |
| **Faixas separadas** | pasta ou `.zip` de áudio | uma por faixa de voz | `.lrc` ou partitura | Ver a seção abaixo. |
| **Letra sincronizada** | `.lrc` | — | ✔ linhas/palavras | Acompanha qualquer formato acima. |

Para adicionar um formato: escreva `load_xxx(path) -> Song` em `openjam/importers/` e registre em `IMPORTERS`.

## Faixas separadas (multitrack / "kit de ensaio")

Se você tem cada voz e cada instrumento num arquivo separado, o OpenJam toca **todas as faixas
juntas** e **abaixa a sua**: você ouve o resto do grupo e canta a sua parte.

![faixas](exemplos/preview_faixas_13s.png)

```
minha_musica/              (ou minha_musica.zip)
  lead_vocals.wav          ← faixas de voz: viram vozes cantáveis
  background_vocals.wav
  drums.wav  bass.wav ...  ← o resto: acompanhamento
  partitura.musicxml       ← opcional: se existir, as notas vêm dela
  letra.lrc                ← opcional: letra karaokê
  openjam.toml             ← opcional: diz o que é cada faixa
```

- **Sem partitura, as notas vêm das próprias faixas de voz**: o OpenJam extrai a melodia de cada
  uma (fica em cache em `~/.cache/openjam`, então só demora na primeira vez). A tecla `C` mostra
  também a **curva real** do cantor por trás das barras — útil para copiar o jeito de cantar
  (deslizes, floreios, vibrato), não só as notas.
- **O papel de cada faixa é adivinhado pelo nome**: `vocal`, `voz`, `lead`, `soprano`, `tenor`…
  viram voz; o resto vira acompanhamento. Num coral (se houver soprano/contralto/tenor), `baixo`
  conta como voz. Prefixos e sufixos comuns são removidos, e nomes como `Lead Vocals` viram
  "Voz principal". O título e o artista saem do prefixo comum (`Artista - Música-...`).
- **`openjam.toml`** deixa tudo explícito — veja o exemplo comentado em
  [`exemplos/ode_faixas/openjam.toml`](exemplos/ode_faixas/openjam.toml): título, partitura,
  letra, tipo de cada faixa, a que voz da partitura ela corresponde, volume e atraso (para faixas
  exportadas desalinhadas).
- **Linhas de compasso e de tempo**: sem partitura, vêm da **faixa de metrônomo** se houver
  (no Moises, marque o metrônomo ao exportar; arquivos com `click`, `metronome` ou `metrônomo`
  no nome). Ela dá os tempos exatos e a fórmula de compasso (pelo clique acentuado) e fica
  **muda** — `M` liga/desliga. Sem metrônomo, o andamento é estimado na bateria (ou no
  acompanhamento) supondo 4/4: em músicas rápidas pode marcar metade do andamento, e às vezes o
  "1" cai no "3". Tudo é calculado uma vez só e fica em cache.
- **Zip**: é extraído uma única vez para o cache (`~/.cache/openjam/zips`); se o zip mudar, é
  extraído de novo.
- **Moises**: o nome que ele dá (`<nome>-<faixa>-<tom>-<bpm>bpm-<afinação>hz`) é reconhecido —
  título e artista saem do `<nome>` (sem `_Official Video_`, `_Lyrics_`, `(1)`…), e o tom, o
  andamento e a afinação ficam guardados na música. Como o `<nome>` costuma ser o título do vídeo,
  às vezes vem `Título - Artista` em vez de `Artista - Título`; uma letra com `[ti:]`/`[ar:]` (ou o
  `openjam.toml`) corrige.
- Com faixas, a voz-guia sintetizada começa desligada (a própria faixa já serve de guia) — `G` liga.
- Faixas gravadas não podem ser transpostas (o áudio ficaria em outro tom).
- **Partitura + faixas do Moises**: com uma partitura (Guitar Pro, MIDI, MusicXML/MuseScore) as
  notas e a tablatura vêm dela. Para que caiam no tempo da gravação — introdução, andamento
  que varia, trechos a mais —, sincronize uma vez com
  [`ferramentas/sincronizar.py`](ferramentas/README.md#sincronizarpy--faixas-do-moises--partitura--letra-no-lugar-certo):
  arraste o zip, a partitura e a letra, confira ouvindo e `Ctrl+S`: o zip passa a ter tudo
  (faixas, partitura, mapa de tempo `[sincronia]`, correções de notas e a letra) — um arquivo
  só para mandar aos alunos. A mesma ferramenta divide um vocal com
  **dois cantores** por trechos (vira um dueto, com a letra na cor de quem canta).
- **Só tem a música pronta (mixada)?** Separe as faixas com o [Demucs](https://github.com/facebookresearch/demucs)
  (`pip install demucs && demucs musica.mp3`) e abra a pasta resultante.

## Letra (karaokê)

Há dois jeitos de ter letra na tela:

1. **UltraStar `.txt`** — cada sílaba presa à sua nota (o karaokê "completo"). Funciona sozinho ou
   dentro de uma pasta de faixas (aí as notas também vêm dele).
2. **`.lrc` (letra sincronizada)** — o formato mais comum de letra com tempo; há milhões em sites
   como o [LRCLIB](https://lrclib.net). A linha atual vai "pintando" no ritmo e a próxima aparece
   embaixo. Se o `.lrc` for do tipo estendido (`<mm:ss.xx>` antes de cada palavra), cada palavra
   acende na hora certa.

**Pelo menu**: escolha a música e aperte `Ctrl+L`. O painel mostra a letra atual e permite:

- **adicionar ou trocar** — a lista traz os arquivos de letra de Downloads, Área de Trabalho,
  Documentos, das pastas da biblioteca e da pasta da música (os que lembram o nome da música
  primeiro); `ENTER` usa o escolhido, `Ctrl+O` abre o seletor de arquivos do sistema (zenity,
  kdialog ou tkinter). Aceita `.lrc` e os arquivos do LRCLIB: o YAML com tempo por palavra e o
  JSON da API (precisa do `pyyaml` para o YAML);
- **deslocar** — `←` mais cedo, `→` mais tarde (50 ms; com `SHIFT`, 500 ms), `0` zera;
- **ajuste automático** — `A` compara a letra com as **notas da voz** (da partitura ou extraídas
  da faixa de voz) e acha o deslocamento: primeiro o início de cada linha × o início de cada
  frase cantada (busca em ±8 s), depois cada palavra × o início das notas. Com confiança alta
  aplica direto; média ou baixa só sugere (`A` de novo aplica). Ao adicionar uma letra o ajuste
  é calculado e **sugerido**. Em músicas muito repetitivas pode errar por uma frase — confira
  ouvindo;
- **remover** — `DEL` duas vezes. O arquivo vai para `~/.cache/openjam/letras_removidas`, não é
  apagado.

Durante a música, `,` e `.` também deslocam a letra (bom para acertar ouvindo).

A letra escolhida é **copiada para o lado da música** com o mesmo nome (`musica.zip` →
`musica.lrc`; numa pasta de faixas, `pasta/letra.lrc`), e o deslocamento é gravado nela como
`[offset:+200]` (ms; positivo = letra mais cedo). Ordem de prioridade: `--letra arquivo.lrc` → o
`.lrc` ao lado da música → o que vem dentro do zip/pasta ou na chave `letra = "..."` do
`openjam.toml`. Se a música traz uma letra dentro do zip, "remover" grava ao lado um `.lrc` vazio
marcado `[openjam:sem-letra]`, que a desativa sem mexer no zip.

## Guitarra

**Etapa 1: notas soltas** — melodias, riffs e escalas, uma nota de cada vez. Ligue a guitarra
direto na interface (entrada de instrumento/Hi-Z) e escolha **Guitarra** no menu, ou:

```bash
python -m openjam --instrumento guitarra --demo                 # cordas soltas, escala de Dó, Ode à Alegria
python -m openjam musica.mid --instrumento guitarra             # toca a 1ª trilha de guitarra do MIDI
python -m openjam musica.musicxml --instrumento guitarra --voz 2
python -m openjam --afinador --dispositivo alsa_input.usb-...   # afinador (também: F2 no menu)
```

![guitarra](exemplos/preview_guitarra_13s.png)

- **A nota vale pelo ataque.** Diferente do canto, a nota da guitarra é palhetada e decai: o OpenJam
  detecta cada **palhetada** (marcas ▲ na base) e avalia a altura logo depois dela.
  Nota = altura certa × tempo certo (até ±50 ms vale tudo; até ±150 ms vale parte). Deixar a nota
  anterior soando não vale para uma nota repetida: palhete de novo.
- **Cordas soando juntas** (arpejos, cordas soltas deixadas soando) são conferidas pela energia
  nova de cada palhetada, já que o detector de altura sozinho só segue uma nota.
- **Oitava importa** (é outra casa ou outra corda): a oitava livre começa desligada (`O` liga).
- **Tablatura**: as 6 cordas (1ª, Mi agudo, em cima), **cada uma com sua cor**, e cada nota na sua
  corda com o **número da casa**; a corda da nota atual fica acesa. Corda e casa são escolhidas automaticamente para a mão andar o mínimo (1ª posição
  sempre que dá; corda solta não move a mão). `T` alterna com o piano-roll.
- A **guia** (`G`) toca as notas com timbre de corda pinçada.
- No fim, o resultado mostra o **atraso mediano** das palhetadas e as palhetadas fora de hora —
  se tudo aparecer sempre atrasado pelo mesmo tanto, **calibre a latência** (abaixo).

### Músicas em Guitar Pro

Abra um arquivo do Guitar Pro (3 a 8: `.gp3` `.gp4` `.gp5` `.gpx` `.gp`) ou coloque-o numa pasta
da biblioteca:

```bash
python -m openjam musica.gp5 --instrumento guitarra            # 1ª trilha de guitarra
python -m openjam musica.gp5 --instrumento guitarra --voz 3    # outra trilha
python -m openjam --info musica.gp5                            # lista as trilhas
```

![guitar pro](exemplos/preview_guitarpro.png)

- A **tablatura vem do arquivo**: corda e casa como o autor escreveu (não são recalculadas).
- **Ritornelos e casas de 1ª/2ª vez** são desdobrados; mudanças de **andamento** respeitadas.
- **Ligados** (hammer-on, pull-off, slide ligado) valem cheio sem palhetada; **bends** valem da
  nota de partida até a de chegada.
- **Acordes**: nome e diagrama na tela; a batida vale para o acorde inteiro e cada nota dele é
  conferida (ver [Acordes](#acordes)).
- As **outras trilhas** tocam como uma **banda sintetizada** (`B` ajusta o volume); a sua trilha
  fica de fora (a voz-guia `G` continua disponível).
- O tipo do arquivo é reconhecido pelo conteúdo (um `.gp5` que na verdade é Guitar Pro 6 abre).
  GP3–GP5 são lidos com a [PyGuitarPro](https://pypi.org/project/PyGuitarPro/); GP6–GP8 (XML
  `score.gpif` dentro de um contêiner) com um leitor próprio.

### Acordes

O acorde aparece na tablatura como sempre — as notas no mesmo instante, cada uma na sua
corda —, com o **nome em cima** (como numa cifra) e, no painel, **"Acorde esperado"** com o
**diagrama** (tirado das próprias cordas e casas). A nota confere, na energia nova logo depois
da batida, se cada nota do acorde soou (e se não soou outro acorde): cada nota da tablatura
fica verde ou laranja. É uma primeira versão, crua de propósito ("verificar, não
transcrever"); detalhes e números em [`docs/teclado-bateria.md`](docs/teclado-bateria.md).
Exercícios de acordes (Em–Am, G–C–D, E–A–D, blues com sétimas) estão nos pacotes de guitarra.

```bash
python -m openjam --exercicio g-acordes-g-c-d
```

![acordes](exemplos/preview_acordes.png)

## Teclado e bateria (MIDI)

**Primeira versão.** Ligue o teclado ou a bateria eletrônica pelo USB (ou por uma interface
MIDI) e escolha **Teclado** ou **Bateria** no menu; `F8` abre a tela **Dispositivos MIDI**, que
encontra o aparelho e testa ao vivo (o teclado acende as teclas; a bateria acende a peça e
mostra a nota MIDI — e dá para ensinar a peça certa a um pad que manda outra nota). Sem instrumento, o
**teclado do computador** toca (teclado: `A W S E D…`, `Z`/`X` oitava; bateria: `Z` bumbo,
`X` caixa, `C` chimbal, `J K L` tons, `U I` pratos — aí os atalhos de letra viram `Ctrl+letra`).

```bash
python -m openjam --instrumento teclado --demo       # notas caindo sobre o teclado
python -m openjam --instrumento bateria --demo       # pistas com o ícone de cada peça
python -m openjam musica.mid --instrumento bateria   # trilha de bateria do MIDI (canal 10)
python -m openjam --portas-midi                      # entradas MIDI encontradas
python -m openjam --testar-midi --instrumento bateria   # encontrar e testar o aparelho
```

![teclado](exemplos/preview_teclado.png)

![bateria](exemplos/preview_bateria.png)

- **Teclado**: notas caindo (como no Yousician), **azul = mão esquerda, roxo = direita**, nome
  da nota na barra; a tecla acende na hora e fica verde quando você acerta. `H` estuda uma mão
  de cada vez. MIDI com piano/órgão vira trilha de teclado; qualquer melodia também abre.
- **Bateria**: uma pista por peça, na ordem da partitura (pratos em cima, bumbo embaixo), com
  o ícone da peça; mão (D/E/P) dentro da batida, contagem "1 e 2 e", ◄ ► para adiantado e
  atrasado e um kit (desenhado em vista de frente) que acende a peça tocada. O canal 10 do MIDI e as trilhas de bateria do Guitar Pro
  viram a voz "Bateria"; nos outros instrumentos ela entra na banda sintetizada.
- A nota é só **tempo** (a tecla/peça vem exata pelo MIDI), com a mesma régua de exigência
  (`F4`) da guitarra. `S` liga o som do OpenJam para controladores sem som próprio.
- Exercícios: pacotes "Exercícios de teclado" (cinco dedos, acordes, escala, arpejos) e
  "Exercícios de bateria" (semínimas, rock, balada, viradas com tons e surdo, pop, blues, funk) no `F7`.

Detalhes, decisões e limites em [`docs/teclado-bateria.md`](docs/teclado-bateria.md).

## Baixo

**Em teste** (só com o baixista sintético; falta medir com gravações reais). O baixo usa
exatamente o caminho da guitarra — ataques, altura logo depois do ataque, tablatura, Guitar Pro,
nível e latência — com outra régua. Detalhes e números em [docs/baixo.md](docs/baixo.md).

```bash
python -m openjam --instrumento baixo --demo                 # cordas soltas, escala de Dó, tônica e quinta
python -m openjam exemplos/groove_de_teste_baixo.gp5 --instrumento baixo   # música de teste (baixo + guitarra)
python -m openjam musica.gp5 --instrumento baixo             # 1ª trilha de baixo do arquivo
python -m openjam musica.mid --instrumento baixo             # trilha de baixo (GM 32–39); sem ela, a melodia
python -m openjam --afinador --instrumento baixo             # afinador de baixo (também: F2 no menu)
python -m openjam --analisar gravacao.wav --instrumento baixo
```

- **4 ou 5 cordas**: o de 5 cordas (Si grave) entra sozinho quando a afinação do Guitar Pro tem
  5 cordas ou quando há notas abaixo do Mi1. Afinações diferentes (drop D) vêm do arquivo.
- **Tablatura** com as cordas do baixo nas mesmas cores da guitarra (Mi vermelho, Lá amarelo,
  Ré azul, Sol laranja; Si grave roxo).
- **Qualquer melodia** da biblioteca também aparece no Baixo: numa música sem trilha de baixo, ela
  desce de oitava até a região do baixo (um aviso mostra quantas oitavas).
- A altura é julgada um pouco mais tarde que na guitarra (de 100 a 350 ms depois do ataque): a
  nota grave precisa de um quadro maior para ser medida.

### Latência e nível (voz, guitarra e baixo)

- **Calibrar latência** (`F3` no menu ou `python -m openjam --calibrar --instrumento guitarra`):
  o OpenJam toca 4 cliques de contagem e 8 medidos; palhete a corda solta (ou bata palma, na voz)
  junto com cada um. A diferença mediana entre clique e ataque é a latência do seu caminho de
  áudio, salva por instrumento em `~/.config/openjam/config.json` e usada como padrão
  (`--latencia` ainda vale para uma vez só).
- **Nível de exigência** (`F4` no menu — botão "Exigência" — ou `--nivel`): muda a régua, não a
  conta. (É independente do nível dos exercícios do modo Estudar.)

  | Nível | Afinação | Tempo cheio até | Palhetada conta até | Ligado sem palhetada |
  |---|---|---|---|---|
  | Iniciante | ±60 cents | ±150 ms | ±250 ms | vale cheio |
  | Intermediário | ±50 cents | ±80 ms | ±150 ms | vale cheio |
  | Avançado | ±30 cents | ±40 ms | ±120 ms | vale metade |

  Na voz, o nível muda a tolerância de afinação.

### Nota e precisão

Durante a música e no resultado aparecem duas coisas: em destaque a **nota** (0 a 100) e,
discreta, a **precisão nas notas** (a fração das notas acertadas, ponderada; douradas valem o
dobro). A nota vem da precisão por uma curva logarítmica, `nota = 100 · ln(1 + 9p) / ln(10)`:
sobe rápido no começo e cada vez mais devagar perto do topo, sem nunca ficar plana — quem
começa vê progresso, e quem já toca bem ainda tem o que buscar.

| Precisão nas notas | 10% | 30% | 50% | 70% | 90% | 100% |
|---|---|---|---|---|---|---|
| Nota | 28 | 57 | 74 | 86 | 96 | 100 |

Para medir a detecção com a **sua** guitarra (o próximo passo do módulo):

```bash
python -m openjam --gravar cordas_soltas.wav --segundos 20 --dispositivo alsa_input.usb-...
python -m openjam --analisar cordas_soltas.wav     # cada ataque: tempo, nota, cents, corda/casa
python -m openjam --instrumento guitarra --demo --simular minha_demo.wav   # pontua uma gravação
```

Detalhes, decisões e o roteiro de gravações em [`docs/guitarra.md`](docs/guitarra.md).

## Dueto (dois cantores, dois microfones)

Com uma **interface de áudio de 2 entradas**, cada canal vira um cantor, com sua trilha, seu
afinador e sua pontuação. As faixas das duas vozes abaixam.

```bash
python -m openjam musica --dueto --dispositivo alsa_input.usb-HD-II   # canal 1 = cantor 1 (voz 1), canal 2 = cantor 2 (voz 2)
python -m openjam musica --dueto --voz 2 --voz2 1                     # inverte as vozes
python -m openjam musica --dueto --canais 3,4                         # outras entradas da interface
```

![dueto](exemplos/preview_dueto_10s.png)

- Os dois podem cantar **a mesma voz** (`SHIFT+1` com o cantor 1 na voz 1): vira uma disputa.
- Um microfone por pessoa: o detector segue **um** som por canal; duas vozes no mesmo microfone confundem.
- Se aparecer "Não consegui abrir 2 canal(is)", o dispositivo escolhido é mono — veja
  [Escolhendo o microfone](#escolhendo-o-microfone--interface-de-áudio).
- Se um cantor aparecer na trilha do outro, é vazamento: afastem os microfones, baixem o ganho
  da interface e usem fones.

## Arquitetura

```
openjam/
  model.py        Note / Voice / Song / Stem — modelo interno (segundos + altura MIDI)
  importers/      um módulo por formato → todos produzem Song (stems.py: pastas/zips de faixas)
  rhythm.py       andamento, tempos e compassos detectados no áudio (programação dinâmica)
  desktop.py      atalho .desktop com ícone (Linux)
  pitch.py        detector YIN em NumPy (<1 cent de erro, ~0,1 ms por quadro)
  lyrics.py       letra sincronizada .lrc (por linha ou por palavra); letra de cada música
                  (adicionar/trocar/remover/deslocar; YAML/JSON do LRCLIB)
  lyrics_panel.py painel "Letra sincronizada" do menu (Ctrl+L)
  lyrics_align.py ajuste automático da letra: compara as linhas/palavras com as notas da voz
  sincronia.py    partitura/letra × faixas gravadas: grade de tempos, croma, DTW, ajuste fino
                  (usado por ferramentas/sincronizar.py; o app só aplica o mapa salvo)
  scoring.py      compara canto × nota (tolerância em cents, oitava livre, notas douradas)
  audio_io.py     microfone multicanal (sounddevice), entrada simulada, síntese da voz-guia
  engine.py       motor de áudio multitrack: mistura as faixas em tempo real; é o relógio da música
  library.py      biblioteca: acha as músicas nas pastas, lê título/artista (com cache), busca
  menu.py         menu inicial: instrumento, abas Tocar/Estudar, lista, busca, painel do exercício
  exercises.py    exercícios do modo Estudar (escalas e acordes de guitarra, vocalises,
                  teclado, grooves de bateria) → Song
  chords.py       acordes: nome a partir das notas, formas abertas, diagrama
  midi_in.py      entrada MIDI (pygame.midi), teclado do computador, entrada simulada, tela F8
  hits.py         pontuação por batida/tecla (teclado e bateria)
  keyboard.py     teclado: mãos, geometria das teclas, som, demo
  drums.py        bateria: General MIDI → pistas, ícones, kit, síntese, grooves, demo
  midi_views.py   telas e leitura do teclado e da bateria (métodos do App)
  midi_screen.py  tela "Dispositivos MIDI": encontrar e testar o aparelho, ensinar peças
  drum_art.py     desenho da bateria em SVG → PNGs (assets/bateria)
  backing.py      acompanhamento sintetizado (bateria, baixo, teclado; 6 estilos) e metrônomo
  app.py          interface pygame: piano-roll, cantores, afinador, letra, painel de faixas, resultado
  demo.py         música demo, cantor sintético, exportadores UltraStar/MIDI
  guitar.py       guitarra: YIN ajustado, detector de palhetadas, pontuação por nota pinçada,
                  corda/casa sugerida, guitarrista sintético, demo
  tuner.py        afinador de guitarra
  calibrate.py    calibração de latência (cliques × ataques)
  settings.py     preferências da máquina (latência) e, com aluno escolhido, as dele (via store)
  store.py        SQLite local: alunos, resultados/recordes, tempo de prática, atividades
  profile_screen.py  tela "Quem vai estudar?"
  session.py      liga a partida ao aluno (exigência, recorde, prática)
  celebrate.py    comemoração do recorde (confete, faixa, fanfarra)
  activities.py   atividades do professor: manifesto, exercícios novos, importação, entrega;
                  pacotes de exercícios do OpenJam
  avatar.py       avatar por partes (itens em TOML/PNG, pacotes da época), anel, chaminha
  tracos.py       traços do DiceBear (Open Peeps, Adventurer, Micah) via dicebear-core + resvg-py
  avatar_editor.py  editor do aluno: nome, código, traço, avatar, meta semanal
  medals.py       medalhas calculadas a partir da prática e dos resultados
  class_screen.py telas Turma (ranking de minutos) e Conquistas
  assets/avatar/  itens de avatar que vêm com o programa
  record.py       grava um canal da interface num WAV (--gravar)
tests/            testes automáticos + renderização da interface sem janela
ferramentas/      fora do pacote: sincronizar.py (faixas do Moises + partitura + letra), testar
                  microfone, medir a leitura de notas com caixa + microfone — ver ferramentas/README.md
```

Fluxo em tempo real (60 vezes por segundo, para cada cantor):

```
microfone/canal → buffer circular → YIN (2048 amostras) → compensação de latência
               → Scorer (nota ativa da voz do cantor: folga de 80 ms no ataque, média do
                 desvio nos últimos 120 ms da nota) → desenho (trilha verde/laranja + afinador)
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

Para conferir um microfone ou medir a leitura de notas com som de verdade (caixa → sala →
microfone), use as ferramentas em [`ferramentas/`](ferramentas/README.md); os resultados medidos
ficam em [`docs/deteccao.md`](docs/deteccao.md).

Cobrem: precisão do YIN; UltraStar (dueto, notas douradas, freestyle); MusicXML (duas vozes na
mesma pauta, ligadura, acorde, andamento); ida e volta MIDI/UltraStar; pontuação (afinado,
desafinado, oitava abaixo, voz errada; vibrato e escorregão tolerados, desafinação punida); extração de melodia; faixas separadas (nomes, manifesto,
zip, coral, mixagem, volume da sua faixa); letra `.lrc`; dueto (dois cantores, troca de vozes);
leitura de notas numa sala simulada (atraso, caixa sem graves, eco, ruído; voz, fundamental fraca,
vibrato e corda pinçada); guitarra (YIN do Mi2 ao Mi6, palhetadas, nota repetida, ruído/zumbido, pontuação por ataque,
latência, afinador, trilha de guitarra no MIDI) com um guitarrista sintético; acordes (nome, dedos,
acorde certo × errado × sem batida); teclado e bateria com entrada MIDI simulada (tempo, tecla/peça
errada, uma mão só, exigência, canal 10 e Guitar Pro com bateria, teclado do computador); alunos (preferências
por aluno, migração), recordes (1º resultado, empate, recorde da máquina, trecho pulado),
atividades (manifesto, exercícios novos, erros, zip malicioso, importação, progresso, entrega,
criação interativa) e as telas de perfis e de atividade.

## Roteiro (próximos passos)

**Voz**
- [x] Faixas separadas: tocar o resto do grupo e abaixar a sua voz
- [x] Letra sincronizada `.lrc` em estilo karaokê
- [x] Dueto com dois microfones (interface de 2 canais)
- [x] Menu inicial: instrumento + biblioteca de músicas com busca por título/artista
- [ ] Menu: capa de cada música
- [x] Alunos (perfis locais), recordes do aluno e da máquina, tempo de prática
- [x] Atividades do professor (.zip): roteiro com exercícios, partituras, PDF e vídeo; entrega
- [ ] Modo "todas as vozes" para uma pessoa (segue a voz que tem nota a cada momento)
- [ ] Alinhar uma letra em texto puro automaticamente com a faixa de voz (Whisper)
- [ ] Integrar o Demucs: abrir uma música mixada e separar as faixas automaticamente
- [x] Exercícios gerados (modo Estudar): escalas, intervalos, arpejos, com nível e backing track
- [ ] Exercícios: "repita a frase" (chamada e resposta) e improviso livre pontuado pela escala
- [ ] Modo prática: repetir um trecho em loop e diminuir o andamento
- [ ] Gráfico do histórico de progresso (os resultados já ficam no SQLite) e relatório de notas mais desafinadas
- [ ] Atividades: editor visual para o professor dentro do programa
- [ ] Gravar a performance e exportar WAV

**Outros instrumentos** — reaproveitam `Song`/`Voice` (campo `instrument`), o motor multitrack e o piano-roll:
- [ ] **Baixo**: monofônico → o mesmo YIN funciona (ajustar `fmin` ≈ 35 Hz, quadro 4096); abaixar a faixa do baixo
- **Teclado** (detalhes em [`docs/teclado-bateria.md`](docs/teclado-bateria.md))
  - [x] Entrada MIDI (`pygame.midi`) e teclado do computador; notas caindo com mão direita/esquerda; exercícios
  - [ ] Modo espera, dedilhado na tela, duração/pedal; acordes do MusicXML; áudio polifônico (CQT/chroma)
- **Guitarra** (detalhes em [`docs/guitarra.md`](docs/guitarra.md))
  - [x] Etapa 1 — notas soltas: YIN + detector de palhetadas, pontuação por ataque, afinador, gravar/analisar
  - [ ] Medir com gravações reais (DI) e calibrar limiares
  - [x] Etapa 2 — tablatura na tela (digitação automática) e Guitar Pro 3–8 com corda/casa do arquivo
  - [x] Sincronizar Guitar Pro/MIDI/MusicXML e letra com as faixas do Moises, com tempo variável (`ferramentas/sincronizar.py`)
  - [ ] MusicXML com corda/casa; enfeites (grace), harmônicos, tremolo
  - [x] Etapa 3 (1ª versão) — acordes: nome e diagrama, verificar o acorde esperado na energia nova (não transcrever)
  - [ ] Acordes: calibrar com gravações reais; cifras ChordPro / texto
  - [ ] Etapa 4 — ritmo de batida; depois técnicas (bend, slide, hammer-on)
- **Bateria**
  - [x] Bateria eletrônica via MIDI: pistas com ícones, General MIDI, canal 10 do MIDI e Guitar Pro, grooves; pontuação por tempo
  - [ ] Dinâmica (acentos, fantasmas), chimbal aberto/fechado; bateria acústica pelo microfone (ataques + bandas de frequência)

## Licença

MIT — veja `LICENSE`. A música demo ("Ode à Alegria", Beethoven) é de domínio público.
Os ícones de instrumentos dos avatares são do [Noto Emoji](https://github.com/googlefonts/noto-emoji)
(Google, Apache 2.0) — ver `openjam/assets/avatar/noto/NOTICE.md`.
Traços de avatar via [DiceBear](https://www.dicebear.com) (código MIT): **Open Peeps**, de Pablo
Stanley (CC0 1.0); **Adventurer**, de Lisa Wischofsky (CC BY 4.0); **Avatar Illustration System**
("Micah"), de Micah Lanier (CC BY 4.0) — remixes do DiceBear, com o crédito também no editor.
