## Instalar

Baixe o arquivo do seu sistema em **Assets**, logo abaixo:

| Sistema | Arquivo |
|---|---|
| Windows 10/11 | `OpenJam-…-windows-setup.exe` (ou o `…-windows-portatil.zip`) |
| macOS Apple Silicon (M1, M2, M3…) | `OpenJam-…-macos-arm64.dmg` |
| macOS Intel | `OpenJam-…-macos-x86_64.dmg` |
| Ubuntu, Debian, Mint | `openjam_…_amd64.deb` → `sudo apt install ./openjam_…_amd64.deb` |
| Outras distros Linux | `OpenJam-…-linux-x86_64.AppImage` → `chmod +x` e abra |

Não precisa instalar Python. **Use fones de ouvido.**

Os instaladores não são assinados: no Windows, se o SmartScreen avisar, clique em
*Mais informações → Executar assim mesmo*; no macOS, na primeira vez clique com o botão direito
no OpenJam → *Abrir*, e autorize o microfone.

## Nesta versão

- **Teclado (via MIDI).** Notas caindo sobre um teclado, como no Yousician: azul é a mão
  esquerda, roxo a direita, com o nome da nota na barra. A tecla acende na hora de tocar e
  fica verde quando você acerta. `H` estuda uma mão de cada vez. Pianos e órgãos de arquivos
  MIDI viram trilha de teclado, e qualquer melodia da biblioteca também abre.
- **Bateria eletrônica (via MIDI).** Uma pista por peça, com o desenho da peça, na ordem da
  partitura de bateria (pratos em cima, bumbo embaixo); a mão (D/E/P) dentro de cada batida,
  contagem "1 e 2 e", setas para adiantado/atrasado e o kit desenhado que acende a peça
  tocada. A bateria de arquivos MIDI e Guitar Pro agora é lida (antes era ignorada); tocando
  outro instrumento, ela entra no acompanhamento.
- **Dispositivos MIDI** (`F8` com Teclado ou Bateria): encontra o aparelho e testa ao vivo. Na
  bateria, se um pad manda uma nota que o OpenJam não conhece, dá para **ensinar** a peça
  certa (`A`, bata no pad, escolha a peça). No Linux, aparelhos que a biblioteca MIDI não
  mostrava são lidos direto do sistema.
- **Sem instrumento? O teclado do computador toca** (teclado: `A W S E D…`; bateria: `Z`
  bumbo, `X` caixa, `C` chimbal…).
- **Acordes na guitarra.** O nome do acorde aparece em cima da tablatura (só quando muda) e o
  desenho no braço no painel. Por enquanto o acorde **vale pela batida no tempo**: o OpenJam
  já lê se cada nota soou e mostra essa leitura, mas ela ainda não entra na nota (falta
  calibrar com guitarra de verdade).
- **Exercícios novos** (`F7` na aba Estudar): teclado (cinco dedos, acordes, escala,
  arpejos), bateria (semínimas, rock, balada, viradas, pop, blues, funk) e acordes na guitarra
  (Em–Am, G–C–D, E–A–D, blues com sétimas).
- **Baixo nas atividades do professor.** Atividades de baixo agora são importadas (`F7`):
  texto, vídeo, PDF e partituras com a trilha de baixo.
- **Correções.** Guitarra, baixo e teclado não travam mais ao abrir uma partitura que tem
  bateria e outras trilhas de acompanhamento (acontecia em muitos exercícios em Guitar Pro).
  Nomes de trilhas e de acordes não ficam mais um por cima do outro no alto da tela.
