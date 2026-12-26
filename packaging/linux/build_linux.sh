#!/usr/bin/env bash
# Monta os pacotes Linux do OpenJam a partir de dist/OpenJam (gerado pelo PyInstaller):
#   dist/OpenJam-<versão>-linux-x86_64.AppImage   (roda em qualquer distro, sem instalar)
#   dist/openjam_<versão>_amd64.deb               (Ubuntu, Debian, Mint, Pop!_OS...)
# Uso: packaging/linux/build_linux.sh 0.3.0
# Precisa do appimagetool no PATH (ou em $APPIMAGETOOL) para o AppImage.
set -euo pipefail
VERSION="${1:?versão}"
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
[ -x dist/OpenJam/OpenJam ] || { echo "falta dist/OpenJam — rode o PyInstaller antes"; exit 1; }
ICON=openjam/assets/icon.png
DESKTOP=packaging/linux/openjam.desktop

# ---------- AppImage ----------
APPDIR=build/OpenJam.AppDir
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/512x512/apps"
cp -a dist/OpenJam "$APPDIR/usr/lib/openjam"
cp "$DESKTOP" "$APPDIR/openjam.desktop"
cp "$DESKTOP" "$APPDIR/usr/share/applications/openjam.desktop"
cp "$ICON" "$APPDIR/openjam.png"
cp "$ICON" "$APPDIR/usr/share/icons/hicolor/512x512/apps/openjam.png"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/openjam/OpenJam" "$@"
EOF
chmod +x "$APPDIR/AppRun"
TOOL="${APPIMAGETOOL:-appimagetool}"
if command -v "$TOOL" >/dev/null 2>&1 || [ -x "$TOOL" ]; then
  APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOL" --no-appstream "$APPDIR" \
      "dist/OpenJam-${VERSION}-linux-x86_64.AppImage"
else
  echo "appimagetool não encontrado — pulando o AppImage"
fi

# ---------- .deb ----------
PKG=build/deb/openjam_${VERSION}_amd64
rm -rf "$PKG"
mkdir -p "$PKG/DEBIAN" "$PKG/opt" "$PKG/usr/bin" "$PKG/usr/share/applications" \
         "$PKG/usr/share/icons/hicolor/512x512/apps" "$PKG/usr/share/doc/openjam"
cp -a dist/OpenJam "$PKG/opt/openjam"
ln -s /opt/openjam/OpenJam "$PKG/usr/bin/openjam"
cp "$DESKTOP" "$PKG/usr/share/applications/openjam.desktop"
cp packaging/linux/openjam-professor.desktop "$PKG/usr/share/applications/"
cp "$ICON" "$PKG/usr/share/icons/hicolor/512x512/apps/openjam.png"
cp LICENSE "$PKG/usr/share/doc/openjam/copyright"
SIZE=$(du -sk "$PKG" | cut -f1)
cat > "$PKG/DEBIAN/control" <<EOF
Package: openjam
Version: ${VERSION}
Section: education
Priority: optional
Architecture: amd64
Installed-Size: ${SIZE}
Depends: libc6 (>= 2.35), libasound2 | libasound2t64
Maintainer: OpenJam <https://github.com/alissonSCA/OpenJam>
Homepage: https://github.com/alissonSCA/OpenJam
Description: Estudo de música open source (estilo Yousician)
 Canto com afinação em tempo real, guitarra, exercícios com acompanhamento,
 perfis de alunos e atividades do professor.
EOF
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
EOF
chmod 755 "$PKG/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$PKG" "dist/openjam_${VERSION}_amd64.deb"
ls -lh dist/*.AppImage dist/*.deb 2>/dev/null || true
