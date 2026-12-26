#!/usr/bin/env bash
# Double-click this to start Saarathi. The page opens by itself when it is ready.
cd "$(dirname "$0")"
URL="http://localhost:${SAARATHI_PORT:-8600}"
if curl -fs "$URL/api/setup" >/dev/null 2>&1; then echo "Saarathi is already running."; open "$URL"; exit 0; fi
( for _ in $(seq 1800); do sleep 1; curl -fs "$URL/api/setup" >/dev/null 2>&1 && { open "$URL"; break; }; done ) &
WAITER=$!
echo "Starting Saarathi. Keep this window open while you use it."
./start.sh --quiet
kill "$WAITER" 2>/dev/null
echo; echo "Saarathi has stopped. If you did not stop it yourself, copy the lines above and send them to your AI assistant."
read -r -p "Press Return to close."
