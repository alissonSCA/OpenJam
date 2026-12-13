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

- **Acordes na guitarra valem pelo que soou.** O OpenJam confere se o acorde certo soou em
  cada batida: tocar outro acorde (G no lugar de Am, A no lugar de Am…) não vale mais. Medido
  com guitarra de verdade: acordes certos 100%, errados 0%, com batidas fortes e fracas.
- **Batidas que o OpenJam perdia agora contam.** A batida lenta (a palheta passando pelas
  cordas com o acorde anterior ainda soando) passou a ser detectada — numa gravação de batidas
  seguidas, de 29 para 49 de 62. E se a batida ainda escapar, o acorde vale pelo **som** na
  hora certa; deixar o acorde anterior soando sem tocar de novo não conta.
- **Dica: não deixe a entrada saturar.** Som saturado inventa notas e atrapalha a leitura dos
  acordes. Ajuste o ganho da interface para os picos ficarem bem abaixo do máximo.
- **Correção.** O jogo não fecha mais ao abafar as cordas logo depois de uma batida.
- **Para quem desenvolve:** `ferramentas/testar_acordes.py`, uma bancada para ver, batida a
  batida, o que a conferência de acordes está lendo (e gravar para reanalisar).
