#!/usr/bin/env bash
# Exact suite wrapper: one checkout, one log, one heartbeat file, one
# status file, bound to an expected full commit head, worker count and
# load ceiling. It starts the tracked suite runner, records Nigerian
# time (+01:00) start and end stamps, writes a heartbeat on a fixed
# interval, and exits with the runner exit code exactly. Setup faults
# exit 125 with the reason written into the status file. A signalled
# runner never exits zero.
#
# The runner command can be replaced by an executable fake through
# --runner for tests only; it runs inside --checkout with the bound
# GOAT_SUITE_JOBS, GOAT_EXPECTED_HEAD and GOAT_SUITE_LOAD_CEILING
# environment variables. GOAT_WRAPPER_HEARTBEAT_SECONDS shortens the
# heartbeat interval for tests only and defaults to 60 seconds.
set -u

usage() {
  echo "usage: run-exact-suite.sh --checkout DIR --log FILE --heartbeat FILE --status FILE --expected-head SHA --workers N --load-ceiling NUM [--runner CMD]" >&2
}

checkout=""
log_file=""
heartbeat_file=""
status_file=""
expected_head=""
workers=""
load_ceiling=""
runner=""
if command -v python3 >/dev/null 2>&1; then
  python_bin="python3"
elif command -v python >/dev/null 2>&1; then
  python_bin="python"
else
  python_bin=""
fi
runner="${python_bin} files/tests/run_tests.py"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --checkout) checkout="${2:-}"; shift 2 ;;
    --log) log_file="${2:-}"; shift 2 ;;
    --heartbeat) heartbeat_file="${2:-}"; shift 2 ;;
    --status) status_file="${2:-}"; shift 2 ;;
    --expected-head) expected_head="${2:-}"; shift 2 ;;
    --workers) workers="${2:-}"; shift 2 ;;
    --load-ceiling) load_ceiling="${2:-}"; shift 2 ;;
    --runner) runner="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 125 ;;
    *) usage; echo "unknown field: $1" >&2; exit 125 ;;
  esac
done

now_wat() {
  if [ "${BASH_VERSINFO[0]}" -gt 4 ] || \
     { [ "${BASH_VERSINFO[0]}" -eq 4 ] && [ "${BASH_VERSINFO[1]}" -ge 2 ]; }; then
    printf '%(%Y-%m-%dT%H:%M:%S+01:00)T\n' -1
    return
  fi
  "$python_bin" -c 'from datetime import datetime, timedelta, timezone; print(datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=1))).isoformat(timespec="seconds"))' 2>/dev/null \
    || date +%Y-%m-%dT%H:%M:%S+01:00
}

load_one() {
  if [ -r /proc/loadavg ]; then
    cut -d' ' -f1 /proc/loadavg
  else
    echo "unknown"
  fi
}

status_write() {
  # Fields are written whole on every update so a reader never sees a
  # half-updated status file.
  {
    printf 'checkout=%s\n' "$checkout"
    printf 'log=%s\n' "$log_file"
    printf 'heartbeat=%s\n' "$heartbeat_file"
    printf 'status=%s\n' "$status_file"
    printf 'expected_head=%s\n' "$expected_head"
    printf 'head=%s\n' "${head:-unknown}"
    printf 'workers=%s\n' "$workers"
    printf 'load_ceiling=%s\n' "$load_ceiling"
    printf 'load=%s\n' "$(load_one)"
    printf 'started_at=%s\n' "${started_at:-}"
    printf 'updated_at=%s\n' "$(now_wat)"
    printf 'ended_at=%s\n' "${ended_at:-}"
    printf 'heartbeats=%s\n' "${heartbeats:-0}"
    printf 'runner_exit=%s\n' "${runner_exit:-}"
    printf 'wrapper_exit=%s\n' "${wrapper_exit:-}"
    printf 'reason=%s\n' "${reason:-}"
  } > "$status_file.tmp.$$" && mv "$status_file.tmp.$$" "$status_file"
}

setup_fail() {
  reason="$1"
  wrapper_exit=125
  ended_at="$(now_wat)"
  if [ -n "$status_file" ]; then
    status_write 2>/dev/null || true
  fi
  echo "run-exact-suite: setup failed: $reason" >&2
  exit 125
}

status_dir="$(dirname "${status_file:-.}")"
[ -n "$status_file" ] && [ -d "$status_dir" ] || { echo "status path missing" >&2; exit 125; }
[ -n "$checkout" ] || setup_fail "checkout field is blank"
[ -d "$checkout" ] || setup_fail "checkout directory does not exist: $checkout"
[ -n "$log_file" ] || setup_fail "log field is blank"
[ -n "$heartbeat_file" ] || setup_fail "heartbeat field is blank"
[ -n "$status_file" ] || setup_fail "status field is blank"
[ -n "$expected_head" ] || setup_fail "expected head is blank"
case "$expected_head" in
  *[!0-9a-f]*|"") setup_fail "expected head is not full lowercase hex" ;;
esac
[ "${#expected_head}" -eq 40 ] || setup_fail "expected head is not a full 40 character commit id"
case "$workers" in
  ''|*[!0-9]*) setup_fail "workers is not a positive integer" ;;
esac
[ "$workers" -ge 1 ] && [ "$workers" -le 8 ] || setup_fail "workers must be between 1 and 8"
case "$load_ceiling" in
  ''|*[!0-9.]*|*.*.*|.) setup_fail "load ceiling is not a number" ;;
esac
if ! head_full="$(git -C "$checkout" rev-parse HEAD 2>/dev/null)"; then
  setup_fail "checkout is not a readable git worktree"
fi
head="$head_full"
[ "${#head}" -eq 40 ] || setup_fail "checkout head is not a full commit id"
[ "$head" = "$expected_head" ] || setup_fail "checkout head $head does not match expected head $expected_head"

interval="${GOAT_WRAPPER_HEARTBEAT_SECONDS:-60}"
case "$interval" in
  ''|*[!0-9.]*|*.*.*|.) setup_fail "heartbeat interval is not a number" ;;
esac

: > "$log_file" || setup_fail "log file is not writable: $log_file"
: > "$heartbeat_file" || setup_fail "heartbeat file is not writable: $heartbeat_file"
started_at="$(now_wat)"
reason=""
head="$head_full"
heartbeats=0
runner_exit=""
wrapper_exit=""
status_write || setup_fail "status file is not writable: $status_file"

child=""
signal_num=""
on_signal() {
  signal_num="$1"
  if [ -n "$child" ] && kill -0 "$child" 2>/dev/null; then
    kill -TERM "$child" 2>/dev/null || true
  fi
}
trap 'on_signal 15' TERM
trap 'on_signal 2' INT
trap 'on_signal 1' HUP

(
  cd "$checkout" || exit 125
  export GOAT_SUITE_JOBS="$workers"
  export GOAT_EXPECTED_HEAD="$expected_head"
  export GOAT_SUITE_LOAD_CEILING="$load_ceiling"
  if [ -x "$runner" ]; then
    exec "$runner"
  fi
  exec $runner
) >> "$log_file" 2>&1 &
child=$!

while kill -0 "$child" 2>/dev/null; do
  if [ -n "$signal_num" ]; then
    wait "$child" 2>/dev/null
    runner_exit=$?
    break
  fi
  now="$(now_wat)"
  printf '%s\n' "$now" >> "$heartbeat_file"
  heartbeats=$((heartbeats + 1))
  status_write
  sleep "$interval" &
  sleeper=$!
  wait "$sleeper" 2>/dev/null
  if [ -n "$signal_num" ]; then
    kill "$sleeper" 2>/dev/null || true
  fi
done
if [ -z "$runner_exit" ]; then
  if [ -n "$signal_num" ]; then
    wait "$child" 2>/dev/null
    runner_exit=$?
  else
    wait "$child" 2>/dev/null
    runner_exit=$?
  fi
fi

if [ -n "$signal_num" ]; then
  # A terminated runner never reports success, whatever the child
  # process printed or returned.
  wrapper_exit=$((128 + signal_num))
  reason="wrapper received signal $signal_num"
elif [ "$runner_exit" -gt 128 ] && [ "$runner_exit" -le 192 ]; then
  wrapper_exit="$runner_exit"
  reason="runner ended by signal $((runner_exit - 128))"
else
  wrapper_exit="$runner_exit"
  reason=""
fi
ended_at="$(now_wat)"
status_write
exit "$wrapper_exit"
