#!/bin/zsh
# Builds a standalone CHDMAN.app (Python and Qt bundled by PyInstaller) and a
# drag-to-install DMG. For Linux, use build_linux.sh.
#
#   bash build_app.sh            # → CHDMAN.app and CHDMAN-<version>.dmg
#   bash build_app.sh --no-dmg   # → CHDMAN.app only
#
# Uses the python.org Python 3.13 by default; set PYTHON to use another
# interpreter (3.10 or later). The finished app needs no Python on the
# machine it runs on, but chdman itself still comes from `brew install mame`.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

PYTHON="${PYTHON:-/Library/Frameworks/Python.framework/Versions/3.13/bin/python3}"
BUILD="$DIR/build"
VENV="$BUILD/venv"
APP="$DIR/CHDMAN.app"
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' chdman_core.py)"
DMG="$DIR/CHDMAN-$VERSION.dmg"
MAKE_DMG=1
[[ "$1" == "--no-dmg" ]] && MAKE_DMG=0

if [[ ! -x "$PYTHON" ]]; then
    echo "✗ Python not found at $PYTHON"
    echo "  Install Python 3.13 from python.org, or run: PYTHON=/path/to/python3 bash build_app.sh"
    exit 1
fi

echo "→ Building CHDMAN $VERSION ($(uname -m))"

# ── Build environment ─────────────────────────────────────────────────────────
if [[ ! -x "$VENV/bin/python" ]]; then
    echo "→ Creating build environment..."
    "$PYTHON" -m venv "$VENV"
fi
echo "→ Installing build dependencies..."
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r requirements-build.txt

# ── Icon from assets/icon.png ─────────────────────────────────────────────────
echo "→ Building icon..."
ICONSET="$BUILD/AppIcon.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET"
for SIZE in 16 32 64 128 256 512; do
    sips -s format png -z $SIZE $SIZE assets/icon.png \
         --out "$ICONSET/icon_${SIZE}x${SIZE}.png" > /dev/null
    sips -s format png -z $((SIZE*2)) $((SIZE*2)) assets/icon.png \
         --out "$ICONSET/icon_${SIZE}x${SIZE}@2x.png" > /dev/null
done
iconutil -c icns "$ICONSET" -o "$BUILD/AppIcon.icns"
rm -rf "$ICONSET"

# ── Freeze the app ────────────────────────────────────────────────────────────
echo "→ Running PyInstaller..."
rm -rf "$APP" "$DIR/dist"
"$VENV/bin/python" -m PyInstaller --noconfirm --clean --log-level WARN \
    --workpath "$BUILD/pyinstaller" --distpath "$DIR/dist" CHDMAN.spec
mv "$DIR/dist/CHDMAN.app" "$APP"
rm -rf "$DIR/dist"

# Local builds shouldn't carry a quarantine flag.
xattr -cr "$APP"
echo "✓ Built: $APP"

# ── DMG ───────────────────────────────────────────────────────────────────────
if (( MAKE_DMG )); then
    echo "→ Creating DMG..."
    STAGE="$BUILD/dmg"
    rm -rf "$STAGE" "$DMG"
    mkdir -p "$STAGE"
    ditto "$APP" "$STAGE/CHDMAN.app"
    ln -s /Applications "$STAGE/Applications"
    hdiutil create -volname "CHDMAN $VERSION" -srcfolder "$STAGE" \
        -fs HFS+ -format UDZO -ov "$DMG" > /dev/null
    rm -rf "$STAGE"
    echo "✓ Built: $DMG"
fi

echo ""
echo "  Drag CHDMAN.app to /Applications or double-click to run."
