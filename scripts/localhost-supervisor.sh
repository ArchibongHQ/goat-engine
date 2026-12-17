#!/usr/bin/env bash
# Keep localhost app (8788) and admin (8789) alive across crashes.
# Each restarts on its own; killing one never takes the other down.
# VM restart still needs one manual start:
#   nohup scripts/localhost-supervisor.sh > /tmp/goat-localhost.log 2>&1 &
# Admin needs ADMIN_UI_LOCAL_PASSWORD_HASH in the environment (or
# ADMIN_UI_LOCAL_PASSWORD for local tests only). Without either,
# admin fails closed and this supervisor keeps retrying with a clear
# log line, while the public app stays up.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export HOST="${HOST:-127.0.0.1}"
export GOAT_LOCAL_DB="${GOAT_LOCAL_DB:-$HOME/workspace/scratch/goat-deploy-prep-2026-12-16/local-db.json}"
export GEMINI_HELPER_PATH="${GEMINI_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.gemini-defter3/bin/gemini_chat.py}"
export PAYSTACK_HELPER_PATH="${PAYSTACK_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.paystack-test/bin/paystack_test.py}"
cd "$ROOT"

run_app() {
  while true; do
    echo "[supervisor] app start $(date -Is) port ${PORT:-8788}"
    PORT="${PORT:-8788}" node app/public-app/server.mjs
    echo "[supervisor] app exit $? restart in 3s"
    sleep 3
  done
}

run_admin() {
  while true; do
    if [ -z "${ADMIN_UI_LOCAL_PASSWORD_HASH:-}" ] && [ -z "${ADMIN_UI_LOCAL_PASSWORD:-}" ]; then
      if (exec 3<>"/dev/tcp/127.0.0.1/${ADMIN_PORT:-8789}") 2>/dev/null; then
        echo "[supervisor] admin up on port ${ADMIN_PORT:-8789} outside supervisor (no hash in supervisor env, so supervisor cannot restart it if it crashes), retry in 30s"
      else
        echo "[supervisor] admin held: ADMIN_UI_LOCAL_PASSWORD_HASH not set, retry in 30s"
      fi
      sleep 30
      continue
    fi
    echo "[supervisor] admin start $(date -Is) port ${ADMIN_PORT:-8789}"
    PORT="${ADMIN_PORT:-8789}" node app/admin-ui/server.mjs
    echo "[supervisor] admin exit $? restart in 3s"
    sleep 3
  done
}

run_app &
run_admin &
wait
