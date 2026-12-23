#!/usr/bin/env bash
# Starts Kural at http://localhost:8600   (./start.sh --voice also installs on-device speech reading, about 2 GB)
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.homebrew/bin:$HOME/.local/bin"  # where Macs keep Python
[ -f .env ] || cp .env.example .env
PY="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || true)"
if [ ! -x .venv/bin/python ]; then
  if [ -n "$PY" ]; then "$PY" -m venv .venv
  elif command -v uv >/dev/null; then uv venv --python 3.12 --seed .venv
  else echo "Kural needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and run this again."; exit 1; fi
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "Installing what Kural needs. The first time takes a few minutes."
  .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt && cp requirements.txt .venv/installed.txt
fi
if [ "${1:-}" = "--voice" ]; then .venv/bin/python -m pip install -q --disable-pip-version-check faster-whisper; fi
echo "Getting ready. When you see 'Uvicorn running', open http://localhost:8600"
exec .venv/bin/python -m uvicorn kural.app:app --host 127.0.0.1 --port "${KURAL_PORT:-8600}"
