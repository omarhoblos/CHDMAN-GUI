#!/bin/zsh
# Double-click launcher: runs CHDMAN from source. Uses the project's .venv if
# you made one (see README), otherwise python3 with PySide6 installed.
DIR="$(cd "$(dirname "$0")" && pwd)"
if [[ -x "$DIR/.venv/bin/python" ]]; then
    exec "$DIR/.venv/bin/python" "$DIR/chdman_tool.py"
fi
exec python3 "$DIR/chdman_tool.py"
