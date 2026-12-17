#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1

PYTHON="$(command -v python3 || command -v python)"
if [ -z "$PYTHON" ]; then
    echo "[JARVIS] Python 3 introuvable. Installez Python 3.10+ puis relancez."
    exit 1
fi

exec "$PYTHON" jarvis.py
