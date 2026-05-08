#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -d "$DIR/.venv" ]; then
    echo "Primero ejecuta: ./setup.sh"
    exit 1
fi

exec "$DIR/.venv/bin/python" "$DIR/spotify_tui.py" "$@"
