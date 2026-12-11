#!/usr/bin/env bash
# Monta o .dmg do OpenJam a partir de dist/OpenJam.app (gerado pelo PyInstaller).
# Uso: packaging/macos/build_dmg.sh 0.3.0 [arm64|x86_64]
set -euo pipefail
VERSION="${1:?versão}"
ARCH="${2:-$(uname -m)}"
cd "$(dirname "$0")/../.."

APP=dist/OpenJam.app
[ -d "$APP" ] || { echo "falta $APP — rode o PyInstaller antes"; exit 1; }

# Assinatura ad-hoc (sem conta de desenvolvedor Apple): necessária no Apple Silicon.
codesign --force --deep --sign - "$APP"

STAGE=$(mktemp -d)
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Aplicativos"
cat > "$STAGE/LEIA-ME.txt" <<'EOF'
Arraste o OpenJam para a pasta Aplicativos.

Na primeira vez, o macOS pode dizer que o app "não pode ser aberto" (ele não é
assinado por um desenvolvedor Apple pago). Para abrir:
  - clique com o botão direito no OpenJam > Abrir > Abrir; ou
  - Ajustes do Sistema > Privacidade e Segurança > "Abrir mesmo assim"; ou
  - no Terminal:  xattr -dr com.apple.quarantine /Applications/OpenJam.app

Autorize o uso do microfone quando o OpenJam pedir.
EOF

OUT="dist/OpenJam-${VERSION}-macos-${ARCH}.dmg"
rm -f "$OUT"
hdiutil create -volname "OpenJam ${VERSION}" -srcfolder "$STAGE" -ov -format UDZO "$OUT"
rm -rf "$STAGE"
echo "$OUT"
