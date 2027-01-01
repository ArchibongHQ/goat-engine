#!/bin/sh
# Local-only CI gate. GitHub Actions minutes are exhausted on this
# private repo (jobs instant-fail), so hosted workflows are manual
# only and this script is the merge gate. It runs on this machine,
# binds proof to the exact head commit, and never merges anything.
#
# Usage:
#   scripts/local-ci-gate.sh pr       # weaken + writing + relevant suites
#   scripts/local-ci-gate.sh nightly  # full python, both flag env modes
#                                     # (same canonical suite, QA-014) + app
#   BASE=origin/main PR_BODY="..." scripts/local-ci-gate.sh pr
set -u
# PR 1125 blocking guard: an inherited shard, worker or lock value must
# never turn the local exact suite into a partial run, so clear them
# before any step reads the environment.
unset GOAT_SUITE_SHARD GOAT_SUITE_JOBS GOAT_EXPECTED_HEAD \
  GOAT_SUITE_LOCK GOAT_EXACT_SUITE_LOCK 2>/dev/null || true
cd "$(git rev-parse --show-toplevel)" || exit 2
MODE="${1:-pr}"
case "$MODE" in
  pr|nightly|full) ;;
  *) echo "unknown mode: $MODE (pr|nightly)"; exit 2 ;;
esac
BASE="${BASE:-origin/main}"
# Fail closed: an unresolvable BASE must stop the gate. Falling
# back to an empty diff would let weaken-scan pass on nothing.
if ! git rev-parse --verify --quiet "$BASE^{commit}" >/dev/null; then
  echo "FAIL base ref does not resolve: $BASE"; exit 2
fi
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
# Fail closed: without flock the one-gate rule cannot be held.
command -v flock >/dev/null 2>&1 || { echo "FAIL flock missing; gate cannot lock"; exit 2; }
flock 9 || { echo "FAIL flock failed; gate cannot lock"; exit 2; }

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

if ! git diff "$BASE"...HEAD >"$LOGDIR/pr.diff"; then
  echo "FAIL diff against $BASE failed"; exit 2
fi
run weaken-scan python3 .qa/qa_enforcement.py weaken-scan \
  --diff-file "$LOGDIR/pr.diff" --message "${PR_BODY:-}"
# S4 orphan rule audit: every enforced rule this diff adds traces to
# a pinned S1 registry row carrying Peter exact words, or the merge
# blocks with the rule named. The registry lands in the S1 serial
# slot before S4; an absent registry or a pin mismatch exits 2 and
# fails this gate closed by name, never passes silently. Neither
# census allow flag belongs on this caller line: warns fail, and an
# empty diff refuses. A registry change is a new serial slot that
# updates this pin in the same commit, with fresh review.
run orphan-rule-audit python3 files/orphan_rule_audit.py \
  --registry docs/directive-registry.json \
  --registry-sha256 352713c5f98a9dfdf1a04be9c9fd1a00a00b9fd791d88df30a45a96681eb24fd \
  --base "$BASE" --head HEAD
run writing-scan python3 .qa/qa_enforcement.py writing-scan --root .
# QA-015 skip register truth: every static skip site has exactly one
# register row with named owner, expiry inside ninety days and a
# grounded unskip condition, and every row names a real site. The
# checker exits nonzero on any violation, so this step fails the
# gate closed by name. No allow flag belongs on this caller line.
# This caller lands only in the register serial slot, after the
# register itself; wiring it earlier would gate every merge on a
# register that still carries unknown owners.
run skip-register-truth python3 files/skip_register_truth.py --root .
# B35: a secret committed then removed still sits in history. Scan
# the pull request range; findings print commit, file and rule only.
run history-secret-scan python3 scripts/history-secret-scan.py \
  --range "$BASE"..HEAD
# Security Enforcement scan on the exact head, tracked files only:
# ignored test residue and untracked folders in the working tree
# cannot fail a clean head, and a secret in a tracked file still
# fails. Exit 1 is ship with named warnings (baselined fixtures,
# coverage gaps) and passes; exit 2 is a critical or high finding
# and fails the gate.
security_enforcement_scan() {
  python3 .security/security_enforcement.py scan . --tracked-only \
    --baseline .security/baseline.json --expect-head "$HEAD_SHA"
  rc=$?
  [ "$rc" -le 1 ]
}
run security-enforcement-scan security_enforcement_scan

# Q104 pair from ci-gates.yml: a new failure must block, clean passes.
# rule-map: D36 effect=gate lines=8
baseline_gate_check() {
  printf 'FAIL: test_new_regression (tests.example)\n' >"$LOGDIR/baseline-new-failure.txt"
  if python3 files/tests/baseline_gate.py "$LOGDIR/baseline-new-failure.txt"; then
    echo 'baseline gate let a new failure through'; return 1
  fi
  echo 'baseline gate blocked the new failure as required'
  : >"$LOGDIR/baseline-clean.txt"
  python3 files/tests/baseline_gate.py "$LOGDIR/baseline-clean.txt"
}

case "$MODE" in
  pr)
    # 22 Dec 2026: the board failed between stages while each
    # stage unit test passed, so the seam regression suite runs
    # on every pull request gate, not only in the nightly suite.
    # Same gates as ci-gates.yml, judged locally on every PR head.
    # q100 reads PR_BODY, so pr mode needs the exact PR body passed in.
    run ci-gates-q57 node scripts/ci-gates.mjs q57
    run ci-gates-q58 node scripts/ci-gates.mjs q58
    run ci-gates-q71 node scripts/ci-gates.mjs q71
    run security-scan node app/beta-ops/scripts/security-scan.mjs \
      --sbom-out "$LOGDIR/sbom.cdx.json"
    run ci-gates-q100 node scripts/ci-gates.mjs q100
    run ci-gates-q104 node scripts/ci-gates.mjs q104
    run baseline-gate baseline_gate_check
    run ci-gates-tests node --test app/tests/ci-gates-u5.test.mjs
    run qa-gate-tests python3 -m unittest \
      files.tests.test_local_ci_gate files.tests.test_qa_gates_slice_c \
      files.tests.test_recurrence_20261222 \
      files.tests.test_audit_stub_reaudit \
      files.tests.test_board_resume_causes \
      files.tests.test_withheld_completeness_page \
      files.tests.test_all_fixtures_verifier_20261222 \
      files.tests.test_withheld_drift_permanent \
      files.tests.test_qa_gates_agent8_20261223 \
      files.tests.test_recurrence_20261223 \
      files.tests.test_report_presentation_20261223 \
      files.tests.test_backup_to_r2 \
      files.tests.test_slip_ranking_overlap_exit_20261223 \
      files.tests.test_cutoff_buffer_20261223 \
      files.tests.test_allocation_starvation_20261223 \
      files.tests.test_fixture_coverage_20261223 \
      files.tests.test_coverage_first_slip_filling \
      files.tests.test_closing_sweep_coverage_alarm \
      files.tests.test_postbooking_quality_20261223 \
files.tests.test_arbiter_pipeline_seams_20261223 \
      files.tests.test_arbiter_early_producer_binding_20261223 \
      files.tests.test_three_odds_fifth70_20261223 \
      files.tests.test_lottery_40_second_20261223 \
      files.tests.test_oracle_distribution_bridge_20261223 \
      files.tests.test_empty_majority_core_gate_20261223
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
esac

END="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
STATUS="pass"; [ "$FAIL" -ne 0 ] && STATUS="fail"
if ! python3 - "$PROOF" "$HEAD_SHA" "$MODE" "$STATUS" "$START" "$END" "$STEPS" <<'PY'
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
then
  echo "FAIL proof write failed: $PROOF"; exit 2
fi
echo "proof: $PROOF status=$STATUS head=$HEAD_SHA"
exit "$FAIL"
