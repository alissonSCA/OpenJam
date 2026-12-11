# Empacotamento e versões do OpenJam

Os instaladores são gerados automaticamente pelo GitHub Actions
([`.github/workflows/release.yml`](../.github/workflows/release.yml)) quando uma tag `v*` é
enviada. O workflow compila em cada sistema (Windows, Linux, macOS Apple Silicon e macOS Intel),
roda os testes e publica uma *Release* com todos os arquivos.

| Arquivo gerado | Ferramenta |
|---|---|
| `OpenJam-X.Y.Z-windows-setup.exe` | PyInstaller + [Inno Setup](https://jrsoftware.org/isinfo.php) ([`windows/openjam.iss`](windows/openjam.iss)) |
| `OpenJam-X.Y.Z-windows-portatil.zip` | PyInstaller |
| `OpenJam-X.Y.Z-macos-arm64.dmg` / `-x86_64.dmg` | PyInstaller (`OpenJam.app`) + `hdiutil` ([`macos/build_dmg.sh`](macos/build_dmg.sh)) |
| `OpenJam-X.Y.Z-linux-x86_64.AppImage` | PyInstaller + appimagetool ([`linux/build_linux.sh`](linux/build_linux.sh)) |
| `openjam_X.Y.Z_amd64.deb` | PyInstaller + `dpkg-deb` (mesmo script) |

## Lançar uma versão nova

1. Troque a versão em **dois lugares**: `__version__` em `openjam/__init__.py` e `version` em
   `pyproject.toml` (o workflow recusa a tag se ela não bater com `__version__`).
2. Escreva as novidades em [`RELEASE_NOTES.md`](RELEASE_NOTES.md).
3. Faça o commit na `main` e crie a tag:

   ```bash
   git tag v0.3.0
   git push origin v0.3.0
   ```

4. Acompanhe na aba **Actions**; ao terminar, a versão aparece em **Releases**.

Sem tag (aba Actions → *Release* → *Run workflow*) o workflow só gera os arquivos como
artefatos para teste, sem publicar.

## Gerar na sua máquina

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt pyinstaller pillow
pyinstaller --noconfirm packaging/openjam.spec          # → dist/OpenJam/ (e dist/OpenJam.app no macOS)
```

Depois, o instalador do sistema:

- **Linux**: `sudo apt install libportaudio2` antes do PyInstaller (a biblioteca vai junto no
  pacote); depois `packaging/linux/build_linux.sh 0.3.0` (para o AppImage, ponha o
  `appimagetool` no PATH ou em `$APPIMAGETOOL`).
- **macOS**: `packaging/macos/build_dmg.sh 0.3.0`
- **Windows**: gere `build\openjam.ico` a partir de `openjam/assets/icon.png` (veja o workflow) e
  rode `iscc /DAppVersion=0.3.0 packaging\windows\openjam.iss`.

## Detalhes

- [`launcher.py`](launcher.py) é o ponto de entrada. Ele trata `OpenJam -c CÓDIGO`, porque o
  OpenJam chama `sys.executable -c` para abrir o seletor de arquivos (tkinter) e, no app
  empacotado, `sys.executable` é o próprio OpenJam.
- [`rthook_portaudio.py`](rthook_portaudio.py): no Linux o `sounddevice` não traz a PortAudio;
  o pacote leva a do sistema e este hook faz o `sounddevice` encontrá-la.
- A pasta `exemplos/` vai junto (aparece no menu como antes).
- No Windows são dois executáveis na mesma pasta: `OpenJam.exe` (janela, sem terminal) e
  `openjam-cli.exe` (para os comandos de linha).
- Os apps **não são assinados** (assinar custa caro: certificado no Windows, conta de
  desenvolvedor na Apple). Por isso o SmartScreen e o Gatekeeper avisam na primeira vez; o
  README explica como abrir.
- Os dados dos alunos ficam em `~/.local/share/openjam` e `~/.config/openjam` (ou o que
  `XDG_DATA_HOME` / `XDG_CONFIG_HOME` indicarem), fora da pasta do programa.
