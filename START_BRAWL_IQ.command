#!/bin/bash
set -Eeuo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"

printf '\n===========================================\n'
printf '  BRAWL IQ — LOCAL MAC VERSION\n'
printf '  Created by Greenminion\n'
printf '===========================================\n\n'

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is not installed."
  echo "Install Python 3.11 or newer from https://www.python.org/downloads/macos/"
  read -r -p "Press Return to close this window..."
  exit 1
fi

PYTHON_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PYTHON_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3,10) else 0)')"
if [[ "$PYTHON_OK" != "1" ]]; then
  echo "BRAWL IQ needs Python 3.10 or newer. Detected Python $PYTHON_VERSION."
  echo "Install Python 3.11 or newer from https://www.python.org/downloads/macos/"
  read -r -p "Press Return to close this window..."
  exit 1
fi

DATA_DIR="$HOME/Library/Application Support/BRAWL IQ"
mkdir -p "$DATA_DIR"
chmod 700 "$DATA_DIR"

# Migrate local data from an older folder-based install if it exists.
for filename in brawl_iq.sqlite3 private_config.json; do
  if [[ -f "$APP_DIR/$filename" && ! -f "$DATA_DIR/$filename" ]]; then
    cp "$APP_DIR/$filename" "$DATA_DIR/$filename"
    chmod 600 "$DATA_DIR/$filename" || true
    echo "Preserved existing $filename in your Mac user data folder."
  fi
done

# Pick an unused localhost port so another app cannot block startup.
PORT="$(python3 - <<'PY'
import socket
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1])
PY
)"

export BRAWL_IQ_PUBLIC_MODE=0
export BRAWL_IQ_DATA_DIR="$DATA_DIR"
export PORT

printf 'Starting BRAWL IQ on this Mac only.\n'
printf 'Your database and API key are stored in:\n%s\n\n' "$DATA_DIR"
printf 'Your browser should open automatically.\n'
printf 'Keep this Terminal window open while using BRAWL IQ.\n'
printf 'To stop BRAWL IQ, press Control + C in this window.\n\n'

exec python3 "$APP_DIR/server.py"
