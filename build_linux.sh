#!/bin/sh
# Builds CHDMAN for Linux with PyInstaller (Python and Qt bundled) and packs
# it with a per-user installer:
#
#   sh build_linux.sh     → CHDMAN-<version>-linux-<arch>.tar.gz
#
# Unpack it anywhere and run ./install.sh. The binary only runs on systems
# whose glibc is at least as new as the build machine's, so build on the
# oldest distribution you want to support (Ubuntu 22.04 covers current
# Ubuntu, Fedora and Arch). Set PYTHON to pick the interpreter (3.10+, with
# the venv module: on Debian/Ubuntu, sudo apt install python3-venv).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

PYTHON="${PYTHON:-python3}"
BUILD="$DIR/build"
VENV="$BUILD/venv-linux"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' chdman_core.py)"
ARCH="$(uname -m)"
NAME="CHDMAN-$VERSION-linux-$ARCH"
STAGE="$BUILD/$NAME"

echo "→ Building CHDMAN $VERSION ($ARCH)"

if [ ! -x "$VENV/bin/python" ]; then
    echo "→ Creating build environment..."
    "$PYTHON" -m venv "$VENV"
fi
echo "→ Installing build dependencies..."
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r requirements-build.txt

echo "→ Running PyInstaller..."
rm -rf "$DIR/dist" "$STAGE"
"$VENV/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    --workpath "$BUILD/pyinstaller" --distpath "$DIR/dist" CHDMAN.spec

echo "→ Packing..."
mkdir -p "$STAGE/icons"
mv "$DIR/dist/CHDMAN" "$STAGE/CHDMAN"
rm -rf "$DIR/dist"
cp packaging/linux/io.github.omarhoblos.chdman.desktop "$STAGE/"
cp packaging/linux/install.sh "$STAGE/"
chmod +x "$STAGE/install.sh"
# Icon sizes for the hicolor theme, scaled with Qt (already in the venv).
QT_QPA_PLATFORM=offscreen "$VENV/bin/python" - "$STAGE/icons" <<'EOF'
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage
app = QGuiApplication(sys.argv[:1])
img = QImage("assets/icon.png")
for size in (256, 512):
    img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation) \
       .save(f"{sys.argv[1]}/{size}.png")
EOF
tar -C "$BUILD" -czf "$DIR/$NAME.tar.gz" "$NAME"
rm -rf "$STAGE"

echo "✓ Built: $DIR/$NAME.tar.gz"
echo ""
echo "  To install: tar xzf $NAME.tar.gz && $NAME/install.sh"
