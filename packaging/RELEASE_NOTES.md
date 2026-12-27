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

**Editar partitura** (Modo Professor, cartão 7): escreva ou corrija as notas de voz, guitarra, baixo, teclado e
bateria, cada instrumento desenhado como o aluno o vê.

- **Abre** MusicXML, Guitar Pro, MIDI ou o zip de uma música, ou começa do zero. No zip, só a partitura muda: as
  faixas e o encaixe com a gravação ficam, e a partitura antiga é guardada.
- **Afinação** de guitarra e baixo (padrão, ½ tom abaixo, Drop D… ou corda por corda; baixo de 4 ou 5 cordas).
  As casas são refeitas para a música soar igual, e a tela avisa quantas notas não cabem.
- **Tom e oitava** para teclado e voz, e **troca de instrumento** (uma trilha de guitarra vira teclado).

**Preparar música:** o botão **Editar notas** abre a mesma música no editor e volta para onde você estava. Mover e
apagar notas agora se faz lá; as correções já gravadas continuam valendo. Gravar em zips grandes ficou mais rápido.

**MusicXML:** partes de teclado são reconhecidas, com acordes e mãos, e a afinação escrita no arquivo é respeitada.

Notas abafadas e enfeites que o OpenJam não usa não passam para a partitura gravada no editor. Se for editar um
`.musicxml` solto, guarde uma cópia do original.

Manual de Preparar música: [português](https://github.com/alissonSCA/OpenJam/blob/v0.10.0/docs/preparar-musicas/OpenJam-Preparar-musicas-pt.pdf) · [English](https://github.com/alissonSCA/OpenJam/blob/v0.10.0/docs/preparar-musicas/OpenJam-Preparing-songs-en.pdf) ·
[español](https://github.com/alissonSCA/OpenJam/blob/v0.10.0/docs/preparar-musicas/OpenJam-Preparar-canciones-es.pdf).
