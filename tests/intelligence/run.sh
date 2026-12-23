#!/usr/bin/env bash
# Runs the SF Intelligence tests against a throwaway copy with its own empty databases, then removes that copy.
set -euo pipefail
cd "$(dirname "$0")/../.."
export KURAL_SFI_PORT=8611 KURAL_SFI_KEY=test-key KURAL_SFI_ADMIN=test-admin KURAL_SFI_MANAGER=test-manager KURAL_SFI_LITELLM=test-llm OPENROUTER_API_KEY=
dc() { docker compose --env-file /dev/null -p kural-intelligence-test -f sf_intelligence/compose.yml "$@"; }
trap 'dc down -v >/dev/null 2>&1' EXIT
dc up -d --build --wait --quiet-pull >/dev/null 2>&1 || { dc logs --tail 40; exit 1; }
KURAL_TEST_SFI=1 "${PYTHON:-.venv/bin/python}" -m pytest -q tests/intelligence "$@"
