#!/bin/sh
# Local-only CI gate. GitHub Actions minutes are exhausted on this
# private repo (jobs instant-fail), so hosted workflows are manual
# only and this script is the merge gate. It runs on this machine,
# binds proof to the exact head commit, and never merges anything.
#
# Usage:
#   scripts/local-ci-gate.sh pr       # weaken + writing + relevant suites
#   scripts/local-ci-gate.sh nightly  # full python both flag modes + app
#   BASE=origin/main PR_BODY="..." scripts/local-ci-gate.sh pr
set -u
cd "$(git rev-parse --show-toplevel)" || exit 2
MODE="${1:-pr}"
BASE="${BASE:-origin/main}"
HEAD_SHA="$(git rev-parse HEAD)"
SHORT="$(git rev-parse --short HEAD)"
PROOF=".qa/local-gate-proof-$SHORT.json"
LOGDIR=".qa/local-gate-logs-$SHORT"
mkdir -p "$LOGDIR"
START="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
FAIL=0
STEPS=""

# One gate at a time on this box; parallel suites cap at 2 workers.
exec 9>".qa/local-gate.lock"
if command -v flock >/dev/null 2>&1; then flock 9; fi

run() {
  name="$1"; shift
  echo "== $name"
  if "$@" >"$LOGDIR/$name.log" 2>&1; then
    echo "PASS $name"; STEPS="$STEPS $name:pass"
  else
    echo "FAIL $name (see $LOGDIR/$name.log)"; tail -n 30 "$LOGDIR/$name.log"
    STEPS="$STEPS $name:fail"; FAIL=1
  fi
}

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "FAIL dirty tracked tree; gate proof must bind to a clean head"
  FAIL=1; STEPS="$STEPS clean-tree:fail"
else
  STEPS="$STEPS clean-tree:pass"
fi

git diff "$BASE"...HEAD >"$LOGDIR/pr.diff" 2>/dev/null || git diff HEAD >"$LOGDIR/pr.diff"
run weaken-scan python3 .qa/qa_enforcement.py weaken-scan \
  --diff-file "$LOGDIR/pr.diff" --message "${PR_BODY:-}"
run writing-scan python3 .qa/qa_enforcement.py writing-scan --root .

case "$MODE" in
  pr)
    run qa-gate-tests python3 -m unittest \
      files.tests.test_local_ci_gate files.tests.test_qa_gates_slice_c
    run app-test sh -c 'cd app && npm test'
    run app-liveproof sh -c 'cd app && npm run test:liveproof'
    run app-lint sh -c 'cd app && npm run lint'
    run app-typecheck sh -c 'cd app && npm run typecheck'
    run app-openapi sh -c 'cd app && npm run check:openapi'
    run app-bundle-scan sh -c 'cd app && npm run scan:bundle'
    ;;
  nightly|full)
    run python-suite-both-flags python3 .qa/qa_enforcement.py check --flag-mode both
    run app-test sh -c 'cd app && npm test'
    run app-liveproof sh -c 'cd app && npm run test:liveproof'
    run app-lint sh -c 'cd app && npm run lint'
    run app-typecheck sh -c 'cd app && npm run typecheck'
    run app-openapi sh -c 'cd app && npm run check:openapi'
    run app-bundle-scan sh -c 'cd app && npm run scan:bundle'
    ;;
  *) echo "unknown mode: $MODE (pr|nightly)"; exit 2 ;;
esac

END="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
STATUS="pass"; [ "$FAIL" -ne 0 ] && STATUS="fail"
python3 - "$PROOF" "$HEAD_SHA" "$MODE" "$STATUS" "$START" "$END" "$STEPS" <<'PY'
import json, sys
path, head, mode, status, start, end, steps = sys.argv[1:8]
proof = {"head": head, "mode": mode, "status": status,
         "started_utc": start, "ended_utc": end,
         "steps": [dict(zip(("name", "result"), s.split(":")))
                   for s in steps.split()],
         "gate": "scripts/local-ci-gate.sh"}
open(path, "w").write(json.dumps(proof, indent=2) + "\n")
print(json.dumps(proof, indent=2))
PY
echo "proof: $PROOF status=$STATUS head=$HEAD_SHA"
exit "$FAIL"
