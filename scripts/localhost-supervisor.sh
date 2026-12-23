#!/usr/bin/env bash
# Keep localhost app (8788) and admin (8789) alive across crashes.
# Bounded restart (GOAT v2 slice 8): backoff 5 15 45 120 300 seconds,
# cap 5 restarts, then stop and page in the log. A clean run of
# 30 minutes resets the count. Unbounded restart is rejected.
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
export GOAT_PAYMENTS_STORE_PATH="${GOAT_PAYMENTS_STORE_PATH:-$(dirname "$GOAT_LOCAL_DB")/payments.json}"
export GEMINI_HELPER_PATH="${GEMINI_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.gemini-defter3/bin/gemini_chat.py}"
export PAYSTACK_HELPER_PATH="${PAYSTACK_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.paystack-test/bin/paystack_test.py}"
cd "$ROOT"

BACKOFF=(5 15 45 120 300)
RESTART_CAP=5
CLEAN_RESET_SECONDS=1800

# run_bounded NAME COMMAND... : restart with backoff, stop at cap.
run_bounded() {
  local name="$1"; shift
  local restarts=0 started elapsed code delay
  while [ "$restarts" -le "$RESTART_CAP" ]; do
    started=$(date +%s)
    echo "[supervisor] $name start $(date -Is)"
    "$@"
    code=$?
    elapsed=$(( $(date +%s) - started ))
    if [ "$elapsed" -ge "$CLEAN_RESET_SECONDS" ]; then
      restarts=0
    fi
    if [ "$restarts" -ge "$RESTART_CAP" ]; then
      echo "[supervisor] PAGE $name crash loop: exit $code after $restarts restarts, stopping. No further restart." >&2
      return "$code"
    fi
    delay=${BACKOFF[$restarts]}
    restarts=$((restarts + 1))
    echo "[supervisor] $name exit $code restart $restarts/$RESTART_CAP in ${delay}s"
    sleep "$delay"
  done
}

run_app() {
  run_bounded app env PORT="${PORT:-8788}" node app/public-app/server.mjs
}

run_admin() {
  local hash_file="${ADMIN_UI_LOCAL_PASSWORD_HASH_FILE:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/admin-password-hash}"
  if [ -z "${ADMIN_UI_LOCAL_PASSWORD_HASH:-}" ] && [ -z "${ADMIN_UI_LOCAL_PASSWORD:-}" ] && [ ! -f "$hash_file" ]; then
    echo "[supervisor] admin first-run setup mode: open http://127.0.0.1:${ADMIN_PORT:-8789} and set the admin password"
  fi
  run_bounded admin env ADMIN_AUDIT_LOG_PATH="${ADMIN_AUDIT_LOG_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/audit.jsonl}" ADMIN_CONTROLS_PATH="${ADMIN_CONTROLS_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/controls.json}" ADMIN_RECORDS_PATH="${ADMIN_RECORDS_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/records.json}" ADMIN_ACCESS_PATH="${ADMIN_ACCESS_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/access.json}" ADMIN_INCIDENT_QUEUE_PATH="${ADMIN_INCIDENT_QUEUE_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/incident-queue.json}" ADMIN_INCIDENT_SWEEP_MS="${ADMIN_INCIDENT_SWEEP_MS:-60000}" ADMIN_AGENT_REPAIR_PATH="${ADMIN_AGENT_REPAIR_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/agent-repair.json}" ADMIN_AUTONOMOUS_SCHEDULE="${ADMIN_AUTONOMOUS_SCHEDULE:-1}" ADMIN_AUTONOMOUS_OPS_PATH="${ADMIN_AUTONOMOUS_OPS_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/autonomous-operations.json}" ADMIN_PAPERCLIP_MAPPINGS_PATH="${ADMIN_PAPERCLIP_MAPPINGS_PATH:-${GOAT_ADMIN_STATE_DIR:-$HOME/.local/state/goat-admin}/paperclip-mappings.json}" GOAT_PUBLIC_HEALTH_URL="${GOAT_PUBLIC_HEALTH_URL:-http://127.0.0.1:${PORT:-8788}/health}" PORT="${ADMIN_PORT:-8789}" node app/admin-ui/server.mjs
}

run_app &
run_admin &
wait
