#!/usr/bin/env bash
# Starts Saarathi at http://localhost:8600. The same as: python run.py   (run.py works on Windows too)
cd "$(dirname "$0")" || exit 1
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.homebrew/bin:$HOME/.local/bin"
exec "$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)" run.py start "$@"
