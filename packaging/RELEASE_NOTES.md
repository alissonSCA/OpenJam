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

- **Primeira versão com instaladores** para Windows, macOS (Apple Silicon e Intel) e Linux
  (`.deb` e AppImage), gerados automaticamente a cada versão.
- No Windows, `openjam-cli.exe` (na pasta de instalação) roda os comandos de linha
  (`--perfis`, `--turma`, `--nova-atividade`…).
- `--instalar-atalho` funciona também no AppImage.
- Inclui tudo o que já existe no código: canto com afinação em tempo real, guitarra (notas
  soltas), aba Estudar com exercícios e backing track, alunos com recordes, avatar, meta
  semanal e sequência, turma com ranking e medalhas, e atividades do professor.
