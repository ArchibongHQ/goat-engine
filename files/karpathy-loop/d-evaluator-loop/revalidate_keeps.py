#!/usr/bin/env python3
"""Re-validation rule for keeps (Decision 8, Peter approved 6 Dec 2026).

"A keep validated on it stays validated" does NOT follow for a
non-stationary held-out window: the window is an expanding cumulative
set (2 Dec model ahead, 3 Dec market well ahead), so a keep that beat
the baseline on a small held-out set may not beat it on the larger set.
This module re-checks every KEEP in the experiment log against the
CURRENT held-out set before new experiments are proposed.

Rule (the same bar as decide(), minus the checker re-run — the
recomputation below IS the independent re-run: it re-reads the spec
from experiments/<id>/spec.json and re-scores from the live data, never
trusting the stored numbers):
  * delta_logloss < 0 AND bootstrap 95% CI excludes zero (ci_hi < 0)
    on the current held-out set -> REVALIDATED (still a keep).
  * otherwise -> REVALIDATION FAILED — DISCARDED (the keep no longer
    beats the baseline on the expanded set; the original keep entry
    stays in the log as history, and the revalidation entry records
    that it is superseded).

Each keep's outcome is logged as a new experiment-log entry
(id "<keep-id>-REVAL-<YYYY-MM-DD>", status REVALIDATED or
REVALIDATION FAILED — DISCARDED, with before/after/delta/CI and the
held-out n it was re-validated on). The cycle runs this module BEFORE
proposing new experiments, so a stale keep cannot anchor new work.

Exit codes: 0 = all keeps revalidated (or no keeps to check). 1 = at
least one keep failed revalidation (the cycle reports it). 2 = real
error (unreadable log, missing spec file, evaluator failure).

This module never writes to the evaluator, the checker, the gate, the
DB, or any live engine file. Its only write is new entries appended to
the experiment log (via run_experiment's flocked append, so concurrent
runs cannot tear the log). A revalidation entry is a log entry, not a
landing — a discarded keep is never un-landed (keeps are never landed
by the Loop in the first place).
"""
import argparse
import fcntl
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import evaluator  # noqa: E402  (frozen evaluator — read-only scoring)
import transforms  # noqa: E402

WAT = timezone(timedelta(hours=1))  # Africa/Lagos, UTC+1, no DST


def _today_wat() -> str:
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Africa/Lagos")).date().isoformat()
    except Exception:
        return datetime.now(WAT).date().isoformat()


def _append_to_log(log_path: Path, entry: dict) -> None:
    """Append one entry to the given log file (flock + fsync).

    Writes to the log path this run was given — never to a module-level
    default. (An earlier version called run_experiment._append_log, which
    writes to run_experiment's own LOG_JSONL and silently put a
    revalidation entry in the wrong log when --log pointed elsewhere.
    Fixed here: the entry lands in the log that was read.)
    """
    with open(log_path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            fh.write(json.dumps(entry) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def load_keeps(log_path: Path) -> list[dict]:
    """Experiment-log entries whose status is a KEEP (plain or provisional)."""
    keeps = []
    if not log_path.exists():
        return keeps
    with open(log_path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            status = str(entry.get("status", ""))
            if status.startswith("KEEP"):
                keeps.append(entry)
    return keeps


def revalidate_keep(entry: dict, picks: list, exp_dir: Path) -> dict:
    """Re-score one keep's spec on the current held-out set.

    Returns a dict with the recomputed before/after log-loss, delta,
    bootstrap CI, held-out n, and the verdict ("REVALIDATED" or
    "REVALIDATION FAILED — DISCARDED"). Raises FileNotFoundError when
    the keep's spec file is missing (a real error — the keep cannot be
    re-checked without its spec) and ValueError on a malformed spec.
    """
    keep_id = entry["id"]
    spec_path = exp_dir / keep_id / "spec.json"
    if not spec_path.exists():
        raise FileNotFoundError(
            f"keep {keep_id} has no spec file {spec_path} — cannot "
            f"re-validate without the spec")
    with open(spec_path, encoding="utf-8") as fh:
        spec = json.load(fh)
    if not isinstance(spec, dict) or not isinstance(spec.get("transform"), str):
        raise ValueError(f"keep {keep_id} spec is malformed (no transform)")
    _, held = evaluator.heldout_split(picks)
    before = evaluator.score_picks(held)
    prob_fn = lambda pk: transforms.apply_transform(pk, spec)  # noqa: E731
    after = evaluator.score_picks(held, prob_fn=prob_fn)
    before_pairs = [(pk["p_raw"], pk["outcome"]) for pk in held
                    if pk.get("outcome") in (1, 0) and pk.get("p_raw") is not None]
    after_pairs = [(transforms.apply_transform(pk, spec), pk["outcome"])
                   for pk in held
                   if pk.get("outcome") in (1, 0) and pk.get("p_raw") is not None]
    mean_diff, lo, hi = evaluator.paired_bootstrap_ci(before_pairs, after_pairs)
    delta = round(after["logloss_model"] - before["logloss_model"], 6)
    improved = delta < 0
    ci_ok = hi < 0
    verdict = ("REVALIDATED" if (improved and ci_ok)
               else "REVALIDATION FAILED — DISCARDED")
    rationale = (
        f"Re-validated on the current held-out set "
        f"(n={before['n_decisive']} decisive): "
        f"before {before['logloss_model']}, after {after['logloss_model']}, "
        f"delta {delta:+.6f}, bootstrap 95% CI [{lo:+.6f}, {hi:+.6f}]. "
        + (f"Still beats the baseline (delta < 0, CI excludes zero) — "
           f"keep stands."
           if (improved and ci_ok) else
           f"No longer beats the baseline on the expanded set "
           f"({'delta >= 0' if not improved else 'CI includes zero'}) — "
           f"keep discarded; the original keep entry remains as history."))
    return {
        "keep_id": keep_id,
        "verdict": verdict,
        "before_logloss": before["logloss_model"],
        "after_logloss": after["logloss_model"],
        "delta_logloss": delta,
        "bootstrap_ci": f"[{lo:+.6f}, {hi:+.6f}]",
        "n_decisive": before["n_decisive"],
        "rationale": rationale,
        "spec_transform": spec.get("transform"),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Re-validate every KEEP in the experiment log against "
                    "the current held-out set (Decision 8).")
    ap.add_argument("--log", default=str(HERE / "experiment_log.jsonl"))
    ap.add_argument("--exp-dir", default=str(HERE / "experiments"))
    args = ap.parse_args(argv)

    log_path = Path(args.log)
    exp_dir = Path(args.exp_dir)

    try:
        picks, src = evaluator.load_picks()
    except Exception as exc:  # noqa: BLE001 -- evaluator failure is fatal here
        print(f"error: cannot load picks for re-validation: {exc}",
              file=sys.stderr)
        return 2
    _, held = evaluator.heldout_split(picks)
    n_current = sum(1 for p in held if p.get("outcome") in (1, 0))
    print(f"held-out: {n_current} decisive (source: {src})")

    keeps = load_keeps(log_path)
    if not keeps:
        print("no keeps in the experiment log — nothing to re-validate.")
        return 0
    print(f"keeps to re-validate: {len(keeps)}")

    failed = 0
    today = _today_wat()
    for entry in keeps:
        keep_id = entry["id"]
        try:
            result = revalidate_keep(entry, picks, exp_dir)
        except (FileNotFoundError, ValueError) as exc:
            print(f"error: cannot re-validate keep {keep_id}: {exc}",
                  file=sys.stderr)
            return 2
        reval_id = f"{keep_id}-REVAL-{today}"
        log_entry = {
            "id": reval_id,
            "change": f"re-validation of keep {keep_id} "
                      f"({result['spec_transform']})",
            "why": ("Decision 8: re-check keeps as the held-out set grows; "
                    "a keep that no longer beats the baseline is discarded."),
            "expected": "The keep still beats the baseline on the current held-out set.",
            "mechanism": entry.get("mechanism", ""),
            "evaluator_version": evaluator.EVALUATOR_VERSION,
            "status": result["verdict"],
            "before_logloss": result["before_logloss"],
            "after_logloss": result["after_logloss"],
            "delta_logloss": result["delta_logloss"],
            "n_decisive": result["n_decisive"],
            "bootstrap_ci": result["bootstrap_ci"],
            "checker": "recomputed from spec + live data (independent re-run)",
            "rationale": result["rationale"],
            "revalidates_keep": keep_id,
        }
        _append_to_log(log_path, log_entry)
        print(f"  {keep_id}: {result['verdict']} "
              f"(delta {result['delta_logloss']:+.6f}, "
              f"CI {result['bootstrap_ci']}, n={result['n_decisive']})")
        if result["verdict"] != "REVALIDATED":
            failed += 1
    print(f"re-validation done: {len(keeps) - failed} revalidated, "
          f"{failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
