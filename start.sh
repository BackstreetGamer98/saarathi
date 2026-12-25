#!/usr/bin/env bash
# Starts Saarathi at http://localhost:8600   (./start.sh --voice also installs on-device speech reading, about 2 GB)
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.homebrew/bin:$HOME/.local/bin"  # where Macs keep Python and Docker
[ -f .env ] || cp .env.example .env
PY="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || true)"
if [ ! -x .venv/bin/python ]; then
  if [ -n "$PY" ]; then "$PY" -m venv .venv
  elif command -v uv >/dev/null; then uv venv --python 3.12 --seed .venv
  else echo "Saarathi needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and run this again."; exit 1; fi
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "Installing what Saarathi needs. The first time takes a few minutes."
  .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt && cp requirements.txt .venv/installed.txt
fi
if [ "${1:-}" = "--voice" ]; then .venv/bin/python -m pip install -q --disable-pip-version-check faster-whisper "av<17"; fi  # newer av versions break faster-whisper 1.2

# SF Intelligence (circular search, questions, expert review) runs in Docker. Without Docker, Saarathi uses the practice circulars.
brain() { docker compose --env-file .env --env-file data/sf_intelligence.env -f sf_intelligence/compose.yml "$@"; }
MODE="${POLICY_MODE:-$(sed -n 's/^POLICY_MODE=//p' .env | tail -1)}"; STARTED=
if [ "${MODE:-auto}" = auto ] || [ "$MODE" = built_in ]; then
  if docker info >/dev/null 2>&1; then
    echo "Starting SF Intelligence. The first time takes several minutes."
    .venv/bin/python -m saarathi.intelligence
    docker image inspect saarathi-intelligence-base:1 >/dev/null 2>&1 || docker build -q -t saarathi-intelligence-base:1 -f sf_intelligence/Dockerfile.base .
    AI=(); if grep -q '^OPENROUTER_API_KEY=.' .env; then AI=(--profile ai); fi
    STARTED=yes; trap '[ -z "$STARTED" ] || brain --profile ai stop' EXIT
    brain ${AI[@]+"${AI[@]}"} up -d --build --wait --quiet-pull || echo "SF Intelligence did not start. Loan checks will ask for two signatures until it does."
  else echo "Docker is not running, so questions, circular search and expert review are off. Open Docker Desktop and start Saarathi again to use them."; fi
fi
echo "Getting ready. When you see 'Uvicorn running', open http://localhost:8600"
SAARATHI_PRACTICE_CASES="${SAARATHI_PRACTICE_CASES:-1}" .venv/bin/python -m uvicorn saarathi.app:app --host 127.0.0.1 --port "${SAARATHI_PORT:-8600}" & APP=$!
trap 'kill $APP 2>/dev/null' INT TERM
wait $APP || true; wait $APP 2>/dev/null || true
