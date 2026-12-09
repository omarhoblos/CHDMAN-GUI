#!/bin/sh
# Installs CHDMAN for the current user (no root needed):
#   ~/.local/opt/chdman              the app
#   ~/.local/bin/chdman-gui          launcher on your PATH
#   ~/.local/share/applications/     menu entry
#   ~/.local/share/icons/hicolor/    icon
#
#   ./install.sh               install or update
#   ./install.sh --uninstall   remove it again
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.omarhoblos.chdman"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
OPT="$HOME/.local/opt/chdman"
BIN="$HOME/.local/bin"

refresh() {
    command -v update-desktop-database >/dev/null 2>&1 &&
        update-desktop-database -q "$DATA/applications" || true
    command -v gtk-update-icon-cache >/dev/null 2>&1 &&
        gtk-update-icon-cache -q -t "$DATA/icons/hicolor" || true
}

if [ "$1" = "--uninstall" ]; then
    rm -rf "$OPT"
    rm -f "$BIN/chdman-gui" "$DATA/applications/$APP_ID.desktop"
    for size in 256 512; do
        rm -f "$DATA/icons/hicolor/${size}x${size}/apps/$APP_ID.png"
    done
    refresh
    echo "CHDMAN removed. Your settings are in ~/.config/chdman if you want to delete them too."
    exit 0
fi

rm -rf "$OPT"
mkdir -p "$OPT" "$BIN" "$DATA/applications"
cp -R "$HERE/CHDMAN/." "$OPT/"
ln -sf "$OPT/chdman-gui" "$BIN/chdman-gui"

sed "s|^Exec=chdman-gui|Exec=$BIN/chdman-gui|" "$HERE/$APP_ID.desktop" \
    > "$DATA/applications/$APP_ID.desktop"
for size in 256 512; do
    mkdir -p "$DATA/icons/hicolor/${size}x${size}/apps"
    cp "$HERE/icons/$size.png" "$DATA/icons/hicolor/${size}x${size}/apps/$APP_ID.png"
done
refresh

echo "CHDMAN installed. Open it from your applications menu, or run: chdman-gui"
command -v chdman >/dev/null 2>&1 || {
    echo ""
    echo "chdman itself isn't installed yet. Install your distribution's MAME tools:"
    echo "  Ubuntu / Debian:  sudo apt install mame-tools"
    echo "  Fedora:           sudo dnf install mame-tools"
    echo "  Arch:             sudo pacman -S mame-tools"
}
