#!/usr/bin/env bash
# run_verifier_agent.sh — cron wrapper: cron step -> goat_verify (Goal Verifier CLI)
# -> verifier agent -> deterministic gate. NE8, 2 Dec 2026.
# Staged (not wired into any live cron by this build).
#
# Usage:
#   run_verifier_agent.sh --date 2026-12-02 --run-dir DIR \
#       --verifier-dir DIR [--agent-dir DIR] [--stage p1p2|p3] [--dry-run]
#
# Fail-closed rule: on any non-zero CLI exit with no verdict file in the
# run dir, the wrapper writes a withheld event itself (AGENT_CRASH) and
# propagates the non-zero exit. It NEVER fabricates a PASS.
set -u
DATE=""
RUN_DIR=""
VERIFIER_DIR="/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
AGENT_DIR="$(cd "$(dirname "$0")" && pwd)"
STAGE="p1p2"
DRY_RUN=""

while [ $# -gt 0 ]; do
  case "$1" in
    --date) DATE="$2"; shift 2 ;;
    --run-dir) RUN_DIR="$2"; shift 2 ;;
    --verifier-dir) VERIFIER_DIR="$2"; shift 2 ;;
    --agent-dir) AGENT_DIR="$2"; shift 2 ;;
    --stage) STAGE="$2"; shift 2 ;;
    --dry-run) DRY_RUN="--dry-run"; shift 1 ;;
    *) echo "run_verifier_agent.sh: unknown option $1" >&2; exit 2 ;;
  esac
done

if [ -z "$DATE" ] || [ -z "$RUN_DIR" ]; then
  echo "run_verifier_agent.sh: --date and --run-dir are required" >&2
  exit 2
fi

# NE8: the wrapper now calls the Goal Verifier CLI (goat_verify), which owns the
# JSONL audit log, the guardrail re-check, the checklist recording, the
# correction note, and the run record. The CLI invokes the agent, which
# invokes the deterministic gate. No step in this chain decides a market.
python3 "$AGENT_DIR/goat_verify" --date "$DATE" --run-dir "$RUN_DIR" \
  --stage "$STAGE" --verifier-dir "$VERIFIER_DIR" --agent-dir "$AGENT_DIR" \
  --verifier-params "$VERIFIER_DIR/verifier_params.json" \
  --agent-timeout 900 --gate-timeout 600 \
  --max-fix-attempts 3 --deadline 06:00 $DRY_RUN
CLI_EXIT=$?

if [ "$CLI_EXIT" -ne 0 ] && [ ! -f "$RUN_DIR/verifier_result_${DATE}.json" ]; then
  # The CLI died before anything was written: write the withheld event
  # ourselves (stdlib only, same shape as C1's writer) so the run is
  # WITHHELD, never silent, never a pass.
  RUN_DIR="$RUN_DIR" DATE="$DATE" python3 - <<'EOF'
import json, os, sys, tempfile
from datetime import date as _date
run_dir = os.environ["RUN_DIR"]
date = os.environ["DATE"]
try:
    _parsed = _date.fromisoformat(str(date))
except ValueError:
    print("run_verifier_agent.sh: refusing withheld event, "
          "run_date is not a real YYYY-MM-DD date")
    sys.exit(0)
if _parsed.isoformat() != str(date):
    print("run_verifier_agent.sh: refusing withheld event, "
          "run_date is not a real YYYY-MM-DD date")
    sys.exit(0)
if not run_dir or "\x00" in run_dir:
    print("run_verifier_agent.sh: refusing withheld event, "
          "run folder is not an existing directory")
    sys.exit(0)
run_dir = os.path.realpath(run_dir)
if not os.path.isdir(run_dir):
    print("run_verifier_agent.sh: refusing withheld event, "
          "run folder is not an existing directory")
    sys.exit(0)
_name = "withheld_%s.json" % date
for _candidate in (os.path.join(run_dir, _name),
                   os.path.join(run_dir, _name + ".tmp")):
    if os.path.islink(_candidate):
        print("run_verifier_agent.sh: refusing withheld event, "
              "run folder event path is a link")
        sys.exit(0)
    if os.path.commonpath([run_dir, _candidate]) != run_dir:
        print("run_verifier_agent.sh: refusing withheld event, "
              "run folder event path escapes the folder")
        sys.exit(0)
event = {"date": date, "run_date": date, "status": "withheld",
         "run_id": date + "T04:15", "event_type": "WITHHELD",
         "failing_checks": ["AGENT_CRASH"],
         "verdict_file": "", "timestamp_utc": "",
         "fixed": False, "fix_attempts": []}
from datetime import datetime, timezone
event["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
path = os.path.join(run_dir, "withheld_%s.json" % date)
# Unique exclusive temp: a planted hardlink or symlink at a guessed
# temp name can never be the file written (lane 4325 finding).
_fd, tmp = tempfile.mkstemp(
    dir=run_dir, prefix=_name + ".", suffix=".tmp")
try:
    try:
        os.fchmod(_fd, 0o644)
    except (AttributeError, OSError):
        pass
    with os.fdopen(_fd, "w", encoding="utf-8") as h:
        json.dump(event, h, indent=1, sort_keys=True)
    os.replace(tmp, path)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
print("run_verifier_agent.sh: CLI died with no verdict file - "
      "wrote WITHHELD event %s" % path)
EOF
fi

exit "$CLI_EXIT"
