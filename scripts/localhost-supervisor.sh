#!/usr/bin/env bash
# Keep localhost app (8788) and admin (8789) alive across crashes.
# Each restarts on its own; killing one never takes the other down.
# VM restart still needs one manual start:
#   nohup scripts/localhost-supervisor.sh > /tmp/goat-localhost.log 2>&1 &
# Admin credential, in order: ADMIN_UI_LOCAL_PASSWORD_HASH in the
# environment, else the hash file in the state dir (written by the
# first-run setup panel), else setup-only mode on 127.0.0.1 where
# Peter sets the password in the browser. Anonymous API calls stay
# refused in every mode.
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
  local hash_file="${ADMIN_UI_LOCAL_PASSWORD_HASH_FILE:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/admin-password-hash}"
  while true; do
    if [ -z "${ADMIN_UI_LOCAL_PASSWORD_HASH:-}" ] && [ -z "${ADMIN_UI_LOCAL_PASSWORD:-}" ] && [ ! -f "$hash_file" ]; then
      echo "[supervisor] admin first-run setup mode: open http://127.0.0.1:${ADMIN_PORT:-8789} and set the admin password"
    fi
    echo "[supervisor] admin start $(date -Is) port ${ADMIN_PORT:-8789}"
    ADMIN_AUDIT_LOG_PATH="${ADMIN_AUDIT_LOG_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/audit.jsonl}" \
      PORT="${ADMIN_PORT:-8789}" node app/admin-ui/server.mjs
    echo "[supervisor] admin exit $? restart in 3s"
    sleep 3
  done
}

run_app &
run_admin &
wait
