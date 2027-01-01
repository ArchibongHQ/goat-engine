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
# a recorded load value for tests only, honoured only with
# --test-mode (with or without --runner, so the default runner path
# can be proved without depending on host load); production reads
# /proc/loadavg and its status records test_mode=0. This wrapper runs the test runner
# only; it does not run the baseline gate, and its status is
# never baseline proof. Baseline and worker-log import scan are separate
# named steps after a green runner result.
set -u
umask 077
# Sanitise inherited steering environment before any check or launch.
unset CDPATH PYTHONUSERBASE GIT_DIR GIT_EXEC_PATH GIT_SSH_COMMAND GIT_ASKPASS GIT_EXTERNAL_DIFF GIT_PAGER GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_NAMESPACE PYTHONPATH PYTHONHOME PYTHONSTARTUP LD_PRELOAD LD_LIBRARY_PATH GOAT_SUITE_DURATIONS GOAT_TEST_TMPDIR
for _v in $(compgen -e); do case "$_v" in GIT_CONFIG*|DYLD_*) unset "$_v";; esac; done
export PYTHONNOUSERSITE=1
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH"
run_id="$(od -An -N16 -tx1 /dev/urandom 2>/dev/null | tr -d ' \n')"
[ -n "$run_id" ] || run_id="$$-$(date +%s)"

usage() {
  echo "usage: run-exact-suite.sh --checkout DIR --log FILE --heartbeat FILE --status FILE --expected-head SHA --workers 1|2 --load-ceiling NUM [--test-mode [--runner PATH]]" >&2
}

checkout=""
log_file=""
heartbeat_file=""
status_file=""
expected_head=""
workers=""
load_ceiling=""
runner_override=""
test_mode=""
seen_flags=" "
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
  case " $seen_flags " in *" $1 "*) echo "duplicate field: $1" >&2; exit 125;; esac
  seen_flags="$seen_flags $1"
  if [ "$1" != "--test-mode" ] && [ "$1" != "-h" ] && [ "$1" != "--help" ]; then
    [ "$#" -ge 2 ] && [ -n "${2:-}" ] || { echo "missing value for $1" >&2; exit 125; }
  fi
  case "$1" in
    --test-mode) test_mode=1; shift ;;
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

load_values() {
  # Print the 1, 5 and 15 minute load averages. The test-only override
  # lets both Linux and Windows prove the same ceiling decision
  # without depending on the host load average; a single recorded
  # value fills all three windows for older fixtures.
  if [ -n "${GOAT_WRAPPER_LOAD_FILE:-}" ] && [ -n "$test_mode" ]; then
    if [ -r "$GOAT_WRAPPER_LOAD_FILE" ]; then
      awk 'NR == 1 { if (NF >= 3) print $1, $2, $3; else if (NF == 1) print $1, $1, $1; else print "unknown unknown unknown"; exit }' "$GOAT_WRAPPER_LOAD_FILE" 2>/dev/null
      return
    fi
    echo "unknown unknown unknown"
    return
  fi
  if [ -r /proc/loadavg ]; then
    cut -d' ' -f1-3 /proc/loadavg
  else
    echo "unknown unknown unknown"
  fi
}
load_one() { load_values | cut -d' ' -f1; }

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
    printf 'run_id=%s\n' "$run_id"
    printf 'checkout=%s\n' "$checkout"
    printf 'log=%s\n' "$log_file"
    printf 'heartbeat=%s\n' "$heartbeat_file"
    printf 'status=%s\n' "$status_file"
    printf 'expected_head=%s\n' "$expected_head"
    printf 'head=%s\n' "${head:-unknown}"
    printf 'workers=%s\n' "$workers"
    printf 'load_ceiling=%s\n' "$load_ceiling"
    set -- $(load_values)
    printf 'load=%s\n' "${1:-unknown}"
    printf 'load_1=%s\n' "${1:-unknown}"
    printf 'load_5=%s\n' "${2:-unknown}"
    printf 'load_15=%s\n' "${3:-unknown}"
    printf 'runner=%s\n' "${runner_label:-}"
    printf 'runner_kind=%s\n' "${runner_kind:-}"
    printf 'test_mode=%s\n' "${test_mode:-0}"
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
  if [ -n "$status_file" ] && [ -n "${outputs_valid:-}" ]; then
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

for _v in "$checkout" "$log_file" "$heartbeat_file" "$status_file" "$runner_override" "$expected_head" "$workers" "$load_ceiling"; do
  case "$_v" in *$'\n'*|*$'\r'*) echo "newline in path refused" >&2; exit 125;; esac
done
status_dir="$(dirname "${status_file:-.}")"
[ -n "$status_file" ] && [ -d "$status_dir" ] || { echo "status path missing" >&2; exit 125; }
[ -n "$checkout" ] || setup_fail "checkout field is blank"
case "$checkout" in /*) checkout_lexical="$checkout";; *) checkout_lexical="$PWD/$checkout";; esac
for _out in "$log_file" "$heartbeat_file" "$status_file"; do
  [ -n "$_out" ] || { echo "output field is blank" >&2; exit 125; }
  _dir="$(cd "$(dirname "$_out")" 2>/dev/null && pwd -P)" || { echo "output directory does not exist: $_out" >&2; exit 125; }
  _real="$_dir/$(basename "$_out")"
  case "$_real" in "$checkout_lexical"/*) echo "run-exact-suite: output inside checkout refused: $_out" >&2; exit 125;; esac
  case " ${outputs_real:-} " in *" $_real "*) echo "run-exact-suite: output paths must be distinct" >&2; exit 125;; esac
  outputs_real="${outputs_real:-} $_real"
done
outputs_valid=1
[ -d "$checkout" ] || setup_fail "checkout directory does not exist: $checkout"
checkout="$(cd "$checkout" && pwd -P)"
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
awk -v c="$load_ceiling" 'BEGIN { exit !(c + 0 > 0 && c + 0 <= 16) }' \
  || setup_fail "load ceiling must be greater than zero and at most 16"

interval="${GOAT_WRAPPER_HEARTBEAT_SECONDS:-60}"
valid_number "$interval" || setup_fail "heartbeat interval is not a number"
awk -v i="$interval" 'BEGIN { exit !(i + 0 > 0) }' \
  || setup_fail "heartbeat interval must be greater than zero"

if [ -n "$runner_override" ] && [ -z "$test_mode" ]; then
  setup_fail "--runner requires --test-mode"
fi
if [ -n "${GOAT_WRAPPER_LOAD_FILE:-}" ] && [ -z "$test_mode" ]; then
  setup_fail "GOAT_WRAPPER_LOAD_FILE is honoured only with --test-mode"
fi
if [ -n "${GOAT_WRAPPER_HEARTBEAT_SECONDS:-}" ] && [ -z "$test_mode" ]; then
  setup_fail "GOAT_WRAPPER_HEARTBEAT_SECONDS is honoured only with --test-mode"
fi
if [ -n "$runner_override" ]; then
  runner_cmd=("$runner_override")
  runner_label="$runner_override"
  runner_kind="override"
else
  [ -n "$python_bin" ] || setup_fail "python interpreter not found for default runner"
  runner_cmd=("$python_bin" "files/tests/run_tests.py")
  runner_label="$python_bin files/tests/run_tests.py"
  runner_kind="default"
fi
[ -x "${runner_cmd[0]}" ] \
  || setup_fail "runner is not executable: ${runner_cmd[0]}"

if ! head_full="$(git -C "$checkout" rev-parse HEAD 2>/dev/null)"; then
  setup_fail "checkout is not a readable git worktree"
fi
head="$head_full"
[ "${#head}" -eq 40 ] || setup_fail "checkout head is not a full commit id"
[ "$head" = "$expected_head" ] || setup_fail "checkout head $head does not match expected head $expected_head"
dirty="$(git -C "$checkout" status --porcelain --untracked-files=all --ignore-submodules=none 2>/dev/null)" \
  || setup_fail "checkout status is not readable"
[ -z "$dirty" ] || setup_fail "dirty_checkout: bound checkout has modified or untracked files"
if git -C "$checkout" ls-files -v 2>/dev/null | grep -q '^[a-zS]'; then
  setup_fail "dirty_checkout: skip-worktree or assume-unchanged entries present"
fi
ignored_tests="$(git -C "$checkout" status --porcelain --ignored=matching -- files/tests 2>/dev/null | grep '^!!' || true)"
[ -z "$ignored_tests" ] || setup_fail "dirty_checkout: ignored files under files/tests present"

set -- $(load_values)
load_1="${1:-unknown}"; load_5="${2:-unknown}"; load_15="${3:-unknown}"
for window_load in "$load_1" "$load_5" "$load_15"; do
  valid_number "$window_load" \
    || setup_fail "load average is not readable while load ceiling $load_ceiling is bound"
done
if awk -v l="$load_1" -v c="$load_ceiling" 'BEGIN { exit !(l + 0 > c + 0) }'; then
  setup_fail "load $load_1 (1 minute) is above ceiling $load_ceiling"
fi
if awk -v l="$load_5" -v c="$load_ceiling" 'BEGIN { exit !(l + 0 > c + 0) }'; then
  setup_fail "load $load_5 (5 minute) is above ceiling $load_ceiling"
fi
if awk -v l="$load_15" -v c="$load_ceiling" 'BEGIN { exit !(l + 0 > c + 0) }'; then
  setup_fail "load $load_15 (15 minute) is above ceiling $load_ceiling"
fi

prepare_output_file "$log_file" "log"
prepare_output_file "$heartbeat_file" "heartbeat"

[ ! -L "$log_file" ] && [ ! -L "$heartbeat_file" ] || setup_fail "output path is a symlink"
exec 3>>"$log_file"
exec 4>>"$heartbeat_file"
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
    # Runner runs in its own process group; signal the whole group so
    # workers it spawned cannot outlive the wrapper.
    kill -TERM "-$child" 2>/dev/null || kill -TERM "$child" 2>/dev/null || true
  fi
}
trap 'on_signal 15' TERM
trap 'on_signal 2' INT
trap 'on_signal 1' HUP

runner_launch=()
if command -v setsid >/dev/null 2>&1; then
  runner_launch=(setsid)
elif [ "$(uname -s 2>/dev/null)" = "Linux" ]; then
  setup_fail "setsid unavailable, process group stop cannot be guaranteed"
fi
[ -z "$signal_num" ] || setup_fail "wrapper received signal $signal_num before launch"
(
  cd "$checkout" || exit 125
  export GOAT_SUITE_JOBS="$workers"
  export GOAT_EXPECTED_HEAD="$expected_head"
  export GOAT_SUITE_LOAD_CEILING="$load_ceiling"
  unset GOAT_SUITE_SHARD
  unset GOAT_SUITE_LOCK_HELD
  exec 3>&- 4>&-
  exec "${runner_launch[@]}" "${runner_cmd[@]}"
) >&3 2>&1 &
child=$!

while kill -0 "$child" 2>/dev/null; do
  if [ -n "$signal_num" ]; then
    kill -TERM "-$child" 2>/dev/null || true
    _grace=0
    while kill -0 "$child" 2>/dev/null && [ "$_grace" -lt 50 ]; do sleep 0.1; _grace=$((_grace+1)); done
    kill -KILL "-$child" 2>/dev/null || true
    wait "$child" 2>/dev/null
    runner_exit=$?
    break
  fi
  now="$(now_wat)"
  printf '%s\n' "$now" >&4
  heartbeats=$((heartbeats + 1))
  status_write || true
  # Sleep in short chunks so runner exit is noticed promptly even
  # with the production 60 second heartbeat interval.
  _slept=0
  while kill -0 "$child" 2>/dev/null && [ -z "$signal_num" ] && awk -v a="$_slept" -v i="$interval" 'BEGIN{exit !(a<i)}'; do
    sleep 0.2
    _slept="$(awk -v a="$_slept" 'BEGIN{printf "%.2f", a+0.2}')"
  done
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

kill -TERM "-$child" 2>/dev/null || true
_grace=0
while kill -0 "-$child" 2>/dev/null && [ "$_grace" -lt 50 ]; do sleep 0.1; _grace=$((_grace+1)); done
kill -KILL "-$child" 2>/dev/null || true
head_after="$(git -C "$checkout" rev-parse HEAD 2>/dev/null || echo unknown)"
dirty_after="$(git -C "$checkout" status --porcelain --untracked-files=all --ignore-submodules=none 2>/dev/null || echo unknown)"
# Runner may write untracked artefacts; tracked modification is the breach.
tracked_dirty="$(git -C "$checkout" status --porcelain --untracked-files=no 2>/dev/null || echo unknown)"
index_bits_after="$(git -C "$checkout" ls-files -v 2>/dev/null | grep '^[a-zS]' || true)"
new_test_files="$(git -C "$checkout" status --porcelain --untracked-files=all -- files/tests 2>/dev/null | grep '^??' || true)"
if [ "$head_after" != "$expected_head" ] || [ -n "$tracked_dirty" ] || [ -n "$new_test_files" ] || [ -n "$index_bits_after" ]; then
  reason="checkout changed during run: head $head_after tracked_dirty present"
  wrapper_exit=125
  ended_at="$(now_wat)"
  status_write || echo "run-exact-suite: final status write failed: $status_file" >&2
  exit 125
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
if ! status_write; then
  echo "run-exact-suite: final status write failed: $status_file" >&2
  exit 125
fi
exit "$wrapper_exit"
