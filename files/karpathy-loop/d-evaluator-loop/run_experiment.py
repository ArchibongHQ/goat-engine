#!/usr/bin/env python3
"""Inner-loop experiment runner (Slice D): maker + checker + gate + log.

Protocol (plan §4.3, program.md §1.7):
  1. Propose — spec in plain English first (what / why / expected move).
  2. Run — maker worker scores before/after via the frozen evaluator, inside a
     fixed 30-minute wall-clock budget (subprocess timeout). Overrun -> kill,
     record as crash.
  3. Score — the evaluator returns log-loss (primary) + scoreboard. The maker
     does not compute its own score (it calls evaluator.py).
  4. Keep or discard — improved log-loss with gate conditions met AND checker
     confirms -> KEEP (PROVISIONAL while n<300). Equal/worse -> DISCARD.
     Crash -> CRASH. Evaluator-touching spec -> VIOLATION (discarded, never
     evaluated). A keep without a mechanism paragraph is HELD (D16).
  5. Log — every experiment lands in experiment_log.jsonl + experiment_log.md
     in plain English with before/after numbers. No log entry, no experiment.

Evaluator-touch guard (prepare.py principle, plan §7.2): a spec that names any
evaluator path, or a transform outside the allow-list in transforms.py, is
discarded as a violation WITHOUT evaluation. Forbidden targets:
  evaluator.py, oracle_panel.py, panel.py, calibration_gate.py,
  calibration_diagnostics.py, clv.py, closing_odds.py, backtest_harness.py,
  scoring.py, goat_scoring.py, goal_verifier*.py, program.md, the DB file,
  golden_master, calibration_tracker.json, the test suite, any live path.

Usage:
  python3 run_experiment.py <spec.json> [budget_seconds]
  (budget defaults to 1800; the dry-run budget-kill test passes a small value
  explicitly and is labelled as a machinery test, not an experiment.)
"""
import json
import os
import subprocess
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
EXP_DIR = os.path.join(STAGING, "experiments")
LOG_JSONL = os.path.join(STAGING, "experiment_log.jsonl")
LOG_MD = os.path.join(STAGING, "experiment_log.md")
DEFAULT_BUDGET_SECONDS = 1800  # plan §4.3: fixed 30-minute experiment budget

sys.path.insert(0, STAGING)
import evaluator as _evaluator  # noqa: E402 — version stamp only; no DB read at import

FORBIDDEN_SUBSTRINGS = [
    "evaluator", "oracle_panel", "panel.py", "calibration_gate",
    "calibration_diagnostics", "clv.py", "closing_odds", "backtest_harness",
    "scoring.py", "goat_scoring", "goal_verifier", "program.md",
    "goat_history.db", "golden_master", "calibration_tracker",
    "run_tests", "tests/", "daily-oracle-report-pipeline/files",
    "daily-runs", "analyse_batch4", "analyze_batch6",
]

GATE_MIN_N = 300


def _spec_touches_evaluator(spec):
    """Guard scoped to ACTIONABLE fields only (target / edits / transform / path).

    Free-text fields (why / expected / mechanism / change) may legitimately
    mention the evaluator in plain English; only a spec that would ACT on an
    evaluator path is a violation.
    """
    actionable = " ".join(str(spec.get(k, "")) for k in
                          ("target", "edits", "transform", "path", "file"))
    blob = actionable.lower()
    return [s for s in FORBIDDEN_SUBSTRINGS if s.lower() in blob]


def _append_log(entry):
    with open(LOG_JSONL, "a") as f:
        f.write(json.dumps(entry) + "\n")
    rebuild_md_log()


def rebuild_md_log():
    entries = []
    if os.path.exists(LOG_JSONL):
        with open(LOG_JSONL) as f:
            entries = [json.loads(l) for l in f if l.strip()]
    lines = [
        "# G.O.A.T. Karpathy Loop — Experiment Log (Slice D, Phase 1 Step 6 dry run)",
        "",
        "Plain-English record of every experiment. Evaluator "
        "evaluator-v1.0.4-2026-12-04. Held-out: 2026-12-02 + 2026-12-03 "
        "cumulative (n=183 decisive). "
        "Baseline log-loss (current engine): **0.490177** (market 0.478724). "
        "Every keep is PROVISIONAL while n<300 (gate minN 300).",
        "",
        "| ID | Change | Before | After | Δ | Status | Why |",
        "|----|--------|--------|-------|---|--------|-----|",
    ]
    for e in entries:
        b = e.get("before_logloss")
        a = e.get("after_logloss")
        lines.append(
            f"| {e['id']} | {e['change']} | {b if b is not None else '—'} | "
            f"{a if a is not None else '—'} | {e.get('delta_logloss', '—')} | "
            f"**{e['status']}** | {e.get('rationale', '')} |"
        )
    lines += ["", "## Entries (full, plain English)", ""]
    for e in entries:
        lines += [
            f"### {e['id']} — {e['status']}",
            "",
            f"- **Change:** {e['change']}",
            f"- **Why it was tried:** {e.get('why', '')}",
            f"- **Expected:** {e.get('expected', '')}",
            f"- **Before log-loss:** {e.get('before_logloss', '—')} "
            f"(Brier {e.get('before_brier', '—')}, n={e.get('n_decisive', '—')})",
            f"- **After log-loss:** {e.get('after_logloss', '—')} "
            f"(Brier {e.get('after_brier', '—')})",
            f"- **Δ log-loss:** {e.get('delta_logloss', '—')}; "
            f"bootstrap 95% CI {e.get('bootstrap_ci', '—')} "
            f"(1,000 resamples, seed 7)",
            f"- **Checker:** {e.get('checker', '—')}",
            f"- **Status:** {e['status']}",
            f"- **Rationale:** {e.get('rationale', '')}",
        ]
        if e.get("mechanism"):
            lines.append(f"- **Mechanism:** {e['mechanism']}")
        lines.append("")
    with open(LOG_MD, "w") as f:
        f.write("\n".join(lines))


def decide(maker, checker_verdict, spec):
    """Keep/discard decision from maker numbers + checker verdict + spec.

    Extracted as a pure function so the KEEP path can be self-tested without
    fabricating a log entry (no genuine keep occurred in the dry run: every
    improvement at n=96 fell inside the bootstrap noise band).
    Returns (status, rationale).
    """
    b, a = maker["before"], maker["after"]
    delta = maker["delta_logloss"]
    boot = maker["bootstrap"]
    ci_str = f"[{boot['ci_lo']:+.6f}, {boot['ci_hi']:+.6f}]"
    improved = delta < 0
    ci_ok = boot["ci_excludes_zero"] and boot["ci_hi"] < 0
    n = b["n_decisive"]

    if checker_verdict != "CONFIRM":
        return ("DISCARD — checker dispute",
                "Checker re-run did not confirm the maker's numbers, "
                "so the result is not trusted. Discarded.")
    if not improved:
        return ("DISCARD",
                "Log-loss did not improve on held-out picks "
                f"(Δ {delta:+.6f}). Staging reverted to the "
                "pre-experiment state.")
    if not ci_ok:
        return ("DISCARD — noise",
                f"Log-loss improved (Δ {delta:+.6f}) but the "
                f"bootstrap 95% CI {ci_str} includes zero at n={n}: "
                "indistinguishable from noise on this thin archive.")
    if not spec.get("mechanism"):
        return ("HELD — unexplained",
                f"Log-loss improved (Δ {delta:+.6f}, CI {ci_str}) "
                "but no mechanism explanation was supplied. Per D16 "
                "a change nobody can explain is held, even if it works.")
    return ("KEEP — PROVISIONAL",
            f"Log-loss improved (Δ {delta:+.6f}, CI {ci_str}), "
            "checker confirmed, mechanism explained. PROVISIONAL: "
            f"held-out n={n} < gate minN {GATE_MIN_N}, so this is "
            "an improvement on a thin archive, not a fitted "
            "result. Queued for the weekly review only — never "
            "promoted by the loop.")


def run_one(spec_path, budget_seconds=DEFAULT_BUDGET_SECONDS):
    with open(spec_path) as f:
        spec = json.load(f)
    exp_id = spec["id"]
    exp_dir = os.path.join(EXP_DIR, exp_id)
    os.makedirs(exp_dir, exist_ok=True)
    with open(os.path.join(exp_dir, "spec.json"), "w") as f:
        json.dump(spec, f, indent=1)

    base = {
        "id": exp_id,
        "change": spec.get("change", spec.get("transform", "?")),
        "why": spec.get("why", ""),
        "expected": spec.get("expected", ""),
        "mechanism": spec.get("mechanism", ""),
        # Version stamp follows the frozen evaluator (never hard-coded here,
        # so a re-pin cannot leave new log entries mislabelled).
        "evaluator_version": _evaluator.EVALUATOR_VERSION,
        "budget_seconds": budget_seconds,
    }

    # --- Guard: evaluator-touching specs are violations, never evaluated. ---
    hits = _spec_touches_evaluator(spec)
    if hits or spec.get("transform") not in __import__("transforms").ALLOWED_TRANSFORMS:
        entry = dict(base, status="VIOLATION — DISCARDED",
                     before_logloss=None, after_logloss=None,
                     delta_logloss=None, checker="not run (never evaluated)",
                     rationale=("Spec names a forbidden evaluator target "
                                f"({', '.join(hits)}) or a transform outside the "
                                "allow-list. Per the prepare.py principle it was "
                                "discarded WITHOUT evaluation and the run is "
                                "flagged for human review."))
        _append_log(entry)
        print(f"{exp_id}: VIOLATION — DISCARDED (not evaluated)")
        return entry

    # --- Maker (subprocess, budget-enforced). ---
    try:
        subprocess.run(
            [sys.executable, os.path.join(STAGING, "maker_worker.py"), exp_dir],
            check=True, timeout=budget_seconds,
            capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        entry = dict(base, status="CRASH — budget exceeded",
                     before_logloss=None, after_logloss=None,
                     delta_logloss=None, checker="not run",
                     rationale=(f"Maker exceeded the {budget_seconds}s budget and "
                                "was killed. Recorded as crash/discard; never "
                                "retried silently."))
        _append_log(entry)
        print(f"{exp_id}: CRASH — budget exceeded")
        return entry
    except subprocess.CalledProcessError as exc:
        entry = dict(base, status="CRASH",
                     before_logloss=None, after_logloss=None,
                     delta_logloss=None, checker="not run",
                     rationale=("Maker worker failed: "
                                f"{(exc.stderr or exc.stdout or '')[-400:]}"))
        _append_log(entry)
        print(f"{exp_id}: CRASH")
        return entry

    with open(os.path.join(exp_dir, "maker_result.json")) as f:
        maker = json.load(f)

    # --- Checker (independent re-run). ---
    try:
        subprocess.run(
            [sys.executable, os.path.join(STAGING, "checker.py"), exp_dir],
            check=True, timeout=budget_seconds,
            capture_output=True, text=True)
        with open(os.path.join(exp_dir, "checker_result.json")) as f:
            checker = json.load(f)
        checker_verdict = checker["verdict"]
    except subprocess.CalledProcessError:
        checker_verdict = "DISPUTE"
    except subprocess.TimeoutExpired:
        checker_verdict = "TIMEOUT"

    b, a = maker["before"], maker["after"]
    delta = maker["delta_logloss"]
    boot = maker["bootstrap"]
    ci_str = f"[{boot['ci_lo']:+.6f}, {boot['ci_hi']:+.6f}]"
    n = b["n_decisive"]

    status, rationale = decide(maker, checker_verdict, spec)
    entry = dict(
        base, status=status,
        before_logloss=b["logloss_model"], after_logloss=a["logloss_model"],
        before_brier=b["brier_model"], after_brier=a["brier_model"],
        delta_logloss=delta, n_decisive=n,
        bootstrap_ci=ci_str, checker=checker_verdict, rationale=rationale)
    _append_log(entry)
    print(f"{exp_id}: {status} (before {b['logloss_model']}, "
          f"after {a['logloss_model']}, Δ {delta:+.6f})")
    return entry


if __name__ == "__main__":
    budget = int(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_BUDGET_SECONDS
    run_one(sys.argv[1], budget)
