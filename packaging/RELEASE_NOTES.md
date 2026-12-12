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

- **Músicas do Moises com partitura e letra no tempo certo.** Um zip de faixas do Moises pode
  trazer a partitura (Guitar Pro, MIDI ou MusicXML) e a letra já sincronizadas com a
  gravação — introdução, andamento que varia e trechos a mais inclusive. As notas, a
  tablatura e as linhas de compasso seguem a gravação, e a faixa do instrumento que você toca
  abaixa (`V`). É **um arquivo só**: o professor prepara o zip e manda para os alunos, que o
  põem em `~/Músicas/OpenJam` (ou na pasta de músicas da biblioteca).
- **Dueto a partir de um vocal só**: quando o zip vem com o vocal dividido entre dois
  cantores, a música vira um dueto (uma voz para cada cantor) e cada linha da letra aparece
  com o nome e a cor de quem canta.
- **Correções de notas** feitas pelo professor (nota apagada, movida, com outro tamanho) são
  aplicadas ao abrir a música; o arquivo do Guitar Pro dentro do zip continua o original.
- Partitura Guitar Pro dentro de pastas e zips de faixas separadas.

Para o professor: os zips são preparados com a ferramenta `ferramentas/sincronizar.py`, que
roda a partir do código-fonte (não vem nos instaladores) — arraste o zip do Moises, a
partitura e a letra, confira ouvindo e grave. Instruções em `ferramentas/README.md`.
