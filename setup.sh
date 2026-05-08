#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> Creando entorno virtual..."
python3 -m venv "$DIR/.venv"

echo "==> Instalando dependencias..."
"$DIR/.venv/bin/pip" install -q --upgrade pip
"$DIR/.venv/bin/pip" install -q textual spotipy Pillow requests python-dotenv

echo ""
echo "==> Listo!"
echo ""
echo "Antes de ejecutar, configura tus credenciales:"
echo "  cp .env.example .env"
echo "  nano .env   # pon tu Client ID y Secret"
echo ""
echo "Consigue las credenciales en: https://developer.spotify.com/dashboard"
echo "  1. Crea una app"
echo "  2. Agrega redirect URI: http://localhost:8888/callback"
echo "  3. Copia Client ID y Client Secret al .env"
echo ""
echo "Para ejecutar:"
echo "  .venv/bin/python spotify_tui.py"
echo ""
echo "O usa el wrapper:"
echo "  ./run.sh"
