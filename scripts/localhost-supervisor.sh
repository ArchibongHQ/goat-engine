#!/usr/bin/env bash
# Keep localhost app alive across crashes. VM restart still needs one
# manual start: nohup scripts/localhost-supervisor.sh &
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export PORT="${PORT:-8788}" HOST="${HOST:-127.0.0.1}"
export GOAT_LOCAL_DB="${GOAT_LOCAL_DB:-$HOME/workspace/scratch/goat-deploy-prep-2026-12-16/local-db.json}"
export GEMINI_HELPER_PATH="${GEMINI_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.gemini-defter3/bin/gemini_chat.py}"
export PAYSTACK_HELPER_PATH="${PAYSTACK_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.paystack-test/bin/paystack_test.py}"
cd "$ROOT"
while true; do
  echo "[supervisor] start $(date -Is) port $PORT"
  node app/public-app/server.mjs
  echo "[supervisor] exit $? restart in 3s"
  sleep 3
done
