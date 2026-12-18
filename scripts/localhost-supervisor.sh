#!/usr/bin/env bash
# Keep localhost app (8788) and admin (8789) alive across crashes.
# Each restarts on its own; killing one never takes the other down.
# VM restart still needs one manual start:
#   nohup scripts/localhost-supervisor.sh > /tmp/goat-localhost.log 2>&1 &
# Admin needs ADMIN_UI_LOCAL_PASSWORD_HASH in the environment (or
# ADMIN_UI_LOCAL_PASSWORD for local tests only). Without either,
# admin fails closed and this supervisor keeps retrying with a clear
# log line, while the public app stays up.
#
# Fail closed on a hostile caller shell: this supervisor is localhost
# only, so HOST is pinned to loopback whatever the caller set, the
# ports must be sane and distinct, production mode and the live
# vendor flag refuse to start, and a port already taken refuses
# instead of crash-looping against whoever holds it.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

refuse() {
  echo "[supervisor] refusing to start: $1" >&2
  exit 2
}

norm() {
  local v="${1:-}"
  v="${v#"${v%%[![:space:]]*}"}"
  v="${v%"${v##*[![:space:]]}"}"
  printf '%s' "$v" | tr '[:upper:]' '[:lower:]'
}

check_port() {
  local name="$1" value="$2"
  case "$value" in
    ''|*[!0-9]*) refuse "$name must be a port number, got a non-numeric value" ;;
  esac
  if [ "$((10#$value))" -lt 1024 ] || [ "$((10#$value))" -gt 65535 ]; then
    refuse "$name must be between 1024 and 65535"
  fi
}

PORT="${PORT:-8788}"
ADMIN_PORT="${ADMIN_PORT:-8789}"
check_port PORT "$PORT"
check_port ADMIN_PORT "$ADMIN_PORT"
if [ "$((10#$PORT))" -eq "$((10#$ADMIN_PORT))" ]; then
  refuse "PORT and ADMIN_PORT must differ, both name the same port"
fi

for name in NODE_ENV GOAT_ENV APP_ENV ENVIRONMENT; do
  case "$(norm "${!name:-}")" in
    production|prod) refuse "$name names production; this supervisor is localhost only" ;;
  esac
done

case "$(norm "${GOAT_ALLOW_LIVE_VENDORS:-}")" in
  ''|0|false|no|off|disabled) ;;
  *) refuse "GOAT_ALLOW_LIVE_VENDORS is on; live vendors never run under the localhost supervisor" ;;
esac

if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
  refuse "PORT $PORT is already listening; another supervisor or app holds it"
fi

export HOST="127.0.0.1"
export PORT ADMIN_PORT
export GOAT_LOCAL_DB="${GOAT_LOCAL_DB:-$HOME/workspace/scratch/goat-deploy-prep-2026-12-16/local-db.json}"
export GEMINI_HELPER_PATH="${GEMINI_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.gemini-defter3/bin/gemini_chat.py}"
export PAYSTACK_HELPER_PATH="${PAYSTACK_HELPER_PATH:-$HOME/workspace/custom-connectors/custom.paystack-test/bin/paystack_test.py}"
cd "$ROOT"

run_app() {
  while true; do
    echo "[supervisor] app start $(date -Is) port $PORT"
    PORT="$PORT" node app/public-app/server.mjs
    echo "[supervisor] app exit $? restart in 3s"
    sleep 3
  done
}

run_admin() {
  while true; do
    if [ -z "${ADMIN_UI_LOCAL_PASSWORD_HASH:-}" ] && [ -z "${ADMIN_UI_LOCAL_PASSWORD:-}" ]; then
      if (exec 3<>"/dev/tcp/127.0.0.1/$ADMIN_PORT") 2>/dev/null; then
        echo "[supervisor] admin up on port $ADMIN_PORT outside supervisor (no hash in supervisor env, so supervisor cannot restart it if it crashes), retry in 30s"
      else
        echo "[supervisor] admin held: ADMIN_UI_LOCAL_PASSWORD_HASH not set, retry in 30s"
      fi
      sleep 30
      continue
    fi
    echo "[supervisor] admin start $(date -Is) port $ADMIN_PORT"
    PORT="$ADMIN_PORT" node app/admin-ui/server.mjs
    echo "[supervisor] admin exit $? restart in 3s"
    sleep 3
  done
}

run_app &
run_admin &
wait
