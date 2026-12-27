#!/usr/bin/env bash
# Exact suite wrapper: one checkout, one log, one heartbeat file, one
# status file, bound to an expected full commit head, worker count and
# load ceiling. It resolves one usable Python interpreter to a full path,
# starts the tracked suite runner with it, records Africa/Lagos time
# (+01:00) start and end stamps, writes a heartbeat on a fixed
# interval, and exits with the runner exit code exactly. Setup faults
# exit 125 with the reason written into the status file. A signalled
# runner never exits zero.
#
# Workers are capped at 2 to match the standing suite rule recorded in
# docs/missing-fields-overlap-map-2026-12-20.md. The load ceiling is
# enforced before the runner starts and the tracked runner repeats the
# same check under its own suite lock. A load value that cannot be read
# while a ceiling is bound refuses setup instead of silently passing.
#
# The runner can be replaced by an executable fake through --runner for
# tests only; it runs inside --checkout with the bound GOAT_SUITE_JOBS,
# GOAT_EXPECTED_HEAD and GOAT_SUITE_LOAD_CEILING environment variables.
# GOAT_WRAPPER_HEARTBEAT_SECONDS shortens the heartbeat interval for
# tests only and defaults to 60 seconds. GOAT_WRAPPER_LOAD_FILE supplies
# a recorded load value for tests only; production reads /proc/loadavg.
set -u
umask 077

usage() {
  echo "usage: run-exact-suite.sh --checkout DIR --log FILE --heartbeat FILE --status FILE --expected-head SHA --workers 1|2 --load-ceiling NUM [--runner PATH]" >&2
}

checkout=""
log_file=""
heartbeat_file=""
status_file=""
expected_head=""
workers=""
load_ceiling=""
runner_override=""
resolve_usable_python() {
  local name path
  for name in python3 python; do
    path="$(type -P "$name" 2>/dev/null || true)"
    if [ -n "$path" ] && [ -x "$path" ] \
        && "$path" -c 'pass' >/dev/null 2>&1; then
      printf '%s\n' "$path"
      return 0
    fi
  done
  return 1
}
python_bin="$(resolve_usable_python || true)"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --checkout) checkout="${2:-}"; shift 2 ;;
    --log) log_file="${2:-}"; shift 2 ;;
    --heartbeat) heartbeat_file="${2:-}"; shift 2 ;;
    --status) status_file="${2:-}"; shift 2 ;;
    --expected-head) expected_head="${2:-}"; shift 2 ;;
    --workers) workers="${2:-}"; shift 2 ;;
    --load-ceiling) load_ceiling="${2:-}"; shift 2 ;;
    --runner) runner_override="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 125 ;;
    *) usage; echo "unknown field: $1" >&2; exit 125 ;;
  esac
done

now_wat() {
  if [ -n "$python_bin" ] && "$python_bin" -c '
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
try:
    tz = ZoneInfo("Africa/Lagos")
except Exception:
    tz = timezone(timedelta(hours=1))
print(datetime.now(tz).isoformat(timespec="seconds"))
' 2>/dev/null; then
    return
  fi
  TZ=Africa/Lagos date +%Y-%m-%dT%H:%M:%S+01:00
}

load_one() {
  # The test-only override lets both Linux and Windows prove the same
  # ceiling decision without depending on the host load average.
  if [ -n "${GOAT_WRAPPER_LOAD_FILE:-}" ]; then
    if [ -r "$GOAT_WRAPPER_LOAD_FILE" ]; then
      awk 'NR == 1 { print $1; exit }' "$GOAT_WRAPPER_LOAD_FILE" 2>/dev/null
      return
    fi
    echo "unknown"
    return
  fi
  if [ -r /proc/loadavg ]; then
    cut -d' ' -f1 /proc/loadavg
  else
    echo "unknown"
  fi
}

valid_number() {
  case "$1" in
    ''|*[!0-9.]*|.*|*.|*.*.*) return 1 ;;
  esac
  return 0
}

status_write() {
  # Write a fresh temporary file in the status directory with mktemp
  # so a guessed pid-based name cannot be pre-linked to another file,
  # then rename it whole so a reader never sees a partial update.
  [ -d "$status_file" ] && return 1
  local tmp
  tmp="$(mktemp "${status_file}.tmp.XXXXXX" 2>/dev/null)" || return 1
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
  } > "$tmp" || { rm -f "$tmp"; return 1; }
  if ! mv -f "$tmp" "$status_file"; then
    rm -f "$tmp"
    return 1
  fi
  return 0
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

prepare_output_file() {
  # Create a fresh regular file and rename it over the target. A target
  # that is a symlink or hard link is replaced, never followed, so a
  # pre-linked log or heartbeat cannot truncate another file.
  local target="$1" label="$2" dir base tmp
  dir="$(dirname "$target")"
  base="$(basename "$target")"
  [ -d "$dir" ] || setup_fail "$label directory does not exist: $dir"
  [ -d "$target" ] && setup_fail "$label path is a directory: $target"
  tmp="$(mktemp "$dir/.${base}.XXXXXX" 2>/dev/null)" \
    || setup_fail "$label path is not writable: $target"
  if ! mv -f "$tmp" "$target"; then
    rm -f "$tmp"
    setup_fail "$label path is not writable: $target"
  fi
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
[ "$workers" -ge 1 ] && [ "$workers" -le 2 ] \
  || setup_fail "workers must be 1 or 2 under the standing two worker suite cap"

valid_number "$load_ceiling" || setup_fail "load ceiling is not a number"
awk -v c="$load_ceiling" 'BEGIN { exit !(c + 0 > 0) }' \
  || setup_fail "load ceiling must be greater than zero"

interval="${GOAT_WRAPPER_HEARTBEAT_SECONDS:-60}"
valid_number "$interval" || setup_fail "heartbeat interval is not a number"
awk -v i="$interval" 'BEGIN { exit !(i + 0 > 0) }' \
  || setup_fail "heartbeat interval must be greater than zero"

if [ -n "$runner_override" ]; then
  runner_cmd=("$runner_override")
else
  [ -n "$python_bin" ] || setup_fail "python interpreter not found for default runner"
  runner_cmd=("$python_bin" "files/tests/run_tests.py")
fi
[ -x "${runner_cmd[0]}" ] \
  || setup_fail "runner is not executable: ${runner_cmd[0]}"

if ! head_full="$(git -C "$checkout" rev-parse HEAD 2>/dev/null)"; then
  setup_fail "checkout is not a readable git worktree"
fi
head="$head_full"
[ "${#head}" -eq 40 ] || setup_fail "checkout head is not a full commit id"
[ "$head" = "$expected_head" ] || setup_fail "checkout head $head does not match expected head $expected_head"

current_load="$(load_one)"
valid_number "$current_load" \
  || setup_fail "load average is not readable while load ceiling $load_ceiling is bound"
if awk -v l="$current_load" -v c="$load_ceiling" 'BEGIN { exit !(l + 0 > c + 0) }'; then
  setup_fail "load $current_load is above ceiling $load_ceiling"
fi

prepare_output_file "$log_file" "log"
prepare_output_file "$heartbeat_file" "heartbeat"

started_at="$(now_wat)"
reason=""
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
  exec "${runner_cmd[@]}"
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
