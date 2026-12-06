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
     confirms -> KEEP (PROVISIONAL while n<300; plain KEEP once the gate
     is met). Equal/worse -> DISCARD.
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
import fcntl
import hashlib
import json
import os
import re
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
    # Review fix (6 Dec 2026, red-team HIGH): one torn line used to brick all
    # future logging (rebuild_md_log crashed on a bare json.loads), and two
    # concurrent runs raced the .md read-modify-write. The append now holds
    # an exclusive flock + fsync, and rebuild_md_log skips bad lines loudly.
    with open(LOG_JSONL, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(json.dumps(entry) + "\n")
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    rebuild_md_log()


def rebuild_md_log():
    entries = []
    skipped = []
    if os.path.exists(LOG_JSONL):
        with open(LOG_JSONL) as f:
            for i, line in enumerate(f, start=1):
                if not line.strip():
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    skipped.append(i)
                    continue
                if not isinstance(e, dict) or "id" not in e or "status" not in e:
                    skipped.append(i)
                    continue
                entries.append(e)
    if skipped:
        print(f"warning: rebuild_md_log skipped {len(skipped)} unparseable "
              f"log line(s) in {LOG_JSONL} (lines {skipped}) — run "
              f"repair_experiment_log.py to quarantine them",
              file=sys.stderr)
    lines = [
        "# G.O.A.T. Karpathy Loop — Experiment Log (Slice D, Phase 1 Step 6 dry run)",
        "",
        "Plain-English record of every experiment. Evaluator "
        "evaluator-v1.0.5-2026-12-06. Held-out: 2026-12-02 + 2026-12-03 + "
        "2026-12-04 + 2026-12-05 cumulative (n=926 decisive). "
        "Baseline log-loss (current engine): **0.456485** (market 0.459155). "
        "Gate MET (n=926 ≥ 300, gate minN 300): keeps are no longer "
        "provisional on n grounds; they still queue for the Sunday weekly "
        "review.",
        "",
        "| ID | Change | Before | After | Δ | Status | Why |",
        "|----|--------|--------|-------|---|--------|-----|",
    ]
    if skipped:
        lines += [
            "",
            f"WARNING: {len(skipped)} unparseable log line(s) skipped in "
            f"this rebuild (lines {skipped}); the JSONL is the record of "
            f"truth — run repair_experiment_log.py to quarantine them.",
        ]
    for e in entries:
        b = e.get("before_logloss")
        a = e.get("after_logloss")
        lines.append(
            f"| {e.get('id', '?')} | {e.get('change', '?')} | {b if b is not None else '—'} | "
            f"{a if a is not None else '—'} | {e.get('delta_logloss', '—')} | "
            f"**{e.get('status', '?')}** | {e.get('rationale', '')} |"
        )
    lines += ["", "## Entries (full, plain English)", ""]
    for e in entries:
        lines += [
            f"### {e.get('id', '?')} — {e.get('status', '?')}",
            "",
            f"- **Change:** {e.get('change', '?')}",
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
            f"- **Status:** {e.get('status', '?')}",
            f"- **Rationale:** {e.get('rationale', '')}",
        ]
        if e.get("mechanism"):
            lines.append(f"- **Mechanism:** {e['mechanism']}")
        if e.get("db_sha256_live") or e.get("heldout_digest"):
            lines.append(
                f"- **Data provenance:** db_sha256_live="
                f"{(e.get('db_sha256_live') or '—')[:12]}..., "
                f"heldout_digest={(e.get('heldout_digest') or '—')[:12]}... "
                f"({e.get('heldout_digest_vs_pin', '—')})")
        lines.append("")
    tmp = LOG_MD + f".tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        f.write("\n".join(lines))
    os.replace(tmp, LOG_MD)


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
    if n >= GATE_MIN_N:
        return ("KEEP",
                f"Log-loss improved (Δ {delta:+.6f}, CI {ci_str}), "
                "checker confirmed, mechanism explained. Gate MET "
                f"(held-out n={n} >= gate minN {GATE_MIN_N}). "
                "Queued for the weekly review only — never "
                "promoted by the loop.")
    return ("KEEP — PROVISIONAL",
            f"Log-loss improved (Δ {delta:+.6f}, CI {ci_str}), "
            "checker confirmed, mechanism explained. PROVISIONAL: "
            f"held-out n={n} < gate minN {GATE_MIN_N}, so this is "
            "an improvement on a thin archive, not a fitted "
            "result. Queued for the weekly review only — never "
            "promoted by the loop.")


_SPEC_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def _collect_provenance():
    """Live data provenance for the log entry (never raises).

    db_sha256_live: sha256 of the DB file at run start (None when the DB is
    absent, e.g. staging runs). heldout_digest: the held-out content digest
    (evaluator.heldout_content_digest) with its comparison to the pin. A
    whole-file hash alone cannot pin scored content (it drifts on every
    6-hourly loader refresh at identical counts), so the content digest is
    the real pin; the file hash is recorded so a later audit can tell what
    bytes a KEEP was computed on. Any failure here degrades to
    "unavailable" — provenance must never fail an experiment.
    """
    prov = {"db_sha256_live": None, "heldout_digest": None,
            "heldout_digest_vs_pin": "unavailable"}
    try:
        db_path = _evaluator.DB_PATH
        if os.path.exists(db_path):
            h = hashlib.sha256()
            with open(db_path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            prov["db_sha256_live"] = h.hexdigest()
    except (OSError, ValueError):
        pass
    try:
        picks, _ = _evaluator.load_picks()
        digest = _evaluator.heldout_content_digest(picks)
        prov["heldout_digest"] = digest
        pinned = _evaluator.pin_heldout_digest()
        if pinned is None:
            prov["heldout_digest_vs_pin"] = "unpinned"
        elif digest == pinned:
            prov["heldout_digest_vs_pin"] = "match"
        else:
            prov["heldout_digest_vs_pin"] = "mismatch"
    except Exception:
        pass
    return prov


def _malformed_spec_entry(exp_id, reason):
    """CRASH entry for a spec that fails shape validation (never evaluated)."""
    return {
        "id": exp_id,
        "change": "?",
        "why": "",
        "expected": "",
        "mechanism": "",
        "evaluator_version": _evaluator.EVALUATOR_VERSION,
        "budget_seconds": DEFAULT_BUDGET_SECONDS,
        "status": "CRASH",
        "before_logloss": None, "after_logloss": None,
        "delta_logloss": None, "checker": "not run (never evaluated)",
        "rationale": ("Malformed experiment spec — " + reason + ". Logged "
                      "as CRASH so the failure exists in the record; the "
                      "spec was never evaluated."),
        **_collect_provenance(),
    }


def _transform_param_error(spec):
    """Error string when a known transform's params are malformed, else None.

    Only the two Phase 2 transforms have a param contract here; other
    allow-listed transforms keep their existing behaviour (a bad param
    crashes the maker and is logged CRASH). A T of 0 used to raise
    ZeroDivisionError inside the maker, a tiny T overflowed _sigmoid, and
    odds_lo > odds_hi silently tested nothing (delta exactly 0).
    """
    name = spec.get("transform")
    params = spec.get("params") or {}
    if not isinstance(params, dict):
        return "spec params must be an object"
    if name == "engine_weight":
        # Decision 7 (Peter approved 6 Dec 2026): an engine-weight spec
        # names a real engine parameter and sets its value. Validate it
        # here (before the maker runs) so a malformed one is a VIOLATION,
        # not a maker crash. engine_weights is the allow-list; the
        # parameter must be an exact key (dict lookup, no traversal) and
        # the value numeric inside [min, max].
        try:
            import engine_weights
            engine_weights.validate_engine_weight_spec(spec)
        except ValueError as exc:
            return f"engine_weight: {exc}"
        return None
    if name == "band_temperature":
        for key in ("T", "odds_lo", "odds_hi"):
            if key not in params:
                return f"band_temperature missing param {key!r}"
            try:
                float(params[key])
            except (TypeError, ValueError):
                return f"band_temperature param {key!r} must be numeric"
        if not 0 < float(params["T"]) <= 10:
            return "band_temperature param 'T' must be in (0, 10]"
        if not float(params["odds_lo"]) < float(params["odds_hi"]):
            return "band_temperature requires odds_lo < odds_hi"
    if name == "temp_shrink":
        for key in ("T", "alpha"):
            if key not in params:
                return f"temp_shrink missing param {key!r}"
            try:
                float(params[key])
            except (TypeError, ValueError):
                return f"temp_shrink param {key!r} must be numeric"
        if not 0 < float(params["T"]) <= 10:
            return "temp_shrink param 'T' must be in (0, 10]"
        if not 0 <= float(params["alpha"]) <= 1:
            return "temp_shrink param 'alpha' must be in [0, 1]"
    return None


def run_one(spec_path, budget_seconds=DEFAULT_BUDGET_SECONDS):
    with open(spec_path) as f:
        spec = json.load(f)
    # Review fix (6 Dec 2026, red-team MEDIUM): spec ids were trusted
    # verbatim as filesystem paths ('../../x' escapes EXP_DIR) and a
    # malformed spec crashed with no log entry at all. Validate shape up
    # front; a malformed spec is logged as CRASH and never evaluated.
    if not isinstance(spec, dict):
        entry = _malformed_spec_entry(
            "MALFORMED-SPEC", "spec is not a JSON object")
        _append_log(entry)
        print("MALFORMED-SPEC: CRASH — spec is not a JSON object")
        return entry
    exp_id = spec.get("id")
    if not isinstance(exp_id, str) or not _SPEC_ID_RE.fullmatch(exp_id):
        entry = _malformed_spec_entry(
            "MALFORMED-SPEC",
            f"spec id must match [A-Za-z0-9][A-Za-z0-9_-]*, got {exp_id!r}")
        _append_log(entry)
        print(f"MALFORMED-SPEC: CRASH — bad spec id {exp_id!r}")
        return entry
    if not isinstance(spec.get("transform"), str):
        entry = _malformed_spec_entry(
            exp_id, "spec transform must be a string, got "
                    f"{spec.get('transform')!r}")
        _append_log(entry)
        print(f"{exp_id}: CRASH — spec transform must be a string")
        return entry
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
        **_collect_provenance(),
    }

    # --- Guard: evaluator-touching specs are violations, never evaluated. ---
    hits = _spec_touches_evaluator(spec)
    param_error = _transform_param_error(spec)
    if (hits or param_error
            or spec.get("transform") not in __import__("transforms").ALLOWED_TRANSFORMS):
        causes = []
        if hits:
            causes.append(f"forbidden evaluator target ({', '.join(hits)})")
        if spec.get("transform") not in __import__("transforms").ALLOWED_TRANSFORMS:
            causes.append(f"transform {spec.get('transform')!r} outside the allow-list")
        if param_error:
            causes.append(f"malformed transform params: {param_error}")
        entry = dict(base, status="VIOLATION — DISCARDED",
                     before_logloss=None, after_logloss=None,
                     delta_logloss=None, checker="not run (never evaluated)",
                     rationale=("Spec rejected WITHOUT evaluation: " +
                                "; ".join(causes) + ". Per the prepare.py "
                                "principle it was discarded and the run is "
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
