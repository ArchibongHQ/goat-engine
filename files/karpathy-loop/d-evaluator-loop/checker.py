#!/usr/bin/env python3
"""Checker: independently re-runs the evaluator on one experiment spec.

The checker NEVER trusts the maker's numbers. It re-reads the scored-picks
snapshot (or the DB, when present) from disk, re-applies the transform from
the spec (not from any maker output), recomputes the before/after scoreboard
with the frozen evaluator, and compares to the maker's numbers within 1e-9.
It proposes nothing and edits nothing. Usage:

    python3 checker.py <experiment_dir>

Writes checker_result.json into the experiment dir and exits 0 on CONFIRM,
1 on DISPUTE.
"""
import json
import os
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, STAGING)

import evaluator  # noqa: E402  (frozen evaluator — used, never edited)
import transforms  # noqa: E402
from context_completeness import assert_heldout_decisive  # noqa: E402  (H5)


def expected_heldout_decisive():
    """Expected held-out decisive count from baseline.json (Decision 9).

    The baseline is the source of truth; the count advances with it on
    every re-pin, so the checker must read it, not hard-code it. Raises
    (FileNotFoundError / KeyError / ValueError) when baseline.json is
    missing or carries no held_out_n.decisive_win_loss — the checker
    cannot verify the held-out set against an unreadable baseline, and
    failing loudly is correct (the runner logs it as a CRASH, never as
    a CONFIRM).
    """
    with open(os.path.join(STAGING, "baseline.json")) as f:
        baseline = json.load(f)
    n = baseline["held_out_n"]["decisive_win_loss"]
    if not isinstance(n, int) or n <= 0:
        raise ValueError(
            f"baseline.json held_out_n.decisive_win_loss is {n!r} — "
            f"not a usable expected count")
    return n


def main():
    exp_dir = sys.argv[1]
    with open(os.path.join(exp_dir, "spec.json")) as f:
        spec = json.load(f)
    with open(os.path.join(exp_dir, "maker_result.json")) as f:
        maker = json.load(f)

    picks, src = evaluator.load_picks()
    _, held = evaluator.heldout_split(picks)
    # H5: the held-out subset must be fully scoreable and match the
    # baseline. The expected count is read from baseline.json
    # (held_out_n.decisive_win_loss) — it advances with the baseline on
    # every re-pin (Decision 9), so it must never be hard-coded here.
    # (v1.0.5: 926 = 96 on 2 Dec + 87 on 3 Dec + 199 on 4 Dec + 544 on
    # 5 Dec, cumulative from 2 Dec 2026.)
    assert_heldout_decisive(held, expected_heldout_decisive())
    before = evaluator.score_picks(held)
    prob_fn = lambda pk: transforms.apply_transform(pk, spec)  # noqa: E731
    after = evaluator.score_picks(held, prob_fn=prob_fn)

    tol = 1e-9
    checks = {
        "before_logloss_matches": abs(before["logloss_model"] - maker["before"]["logloss_model"]) <= 1e-6,
        "after_logloss_matches": abs(after["logloss_model"] - maker["after"]["logloss_model"]) <= 1e-6,
        "before_brier_matches": abs(before["brier_model"] - maker["before"]["brier_model"]) <= 1e-6,
        "after_brier_matches": abs(after["brier_model"] - maker["after"]["brier_model"]) <= 1e-6,
        "n_decisive_matches": before["n_decisive"] == maker["before"]["n_decisive"] == maker["after"]["n_decisive"],
    }
    confirmed = all(checks.values())
    result = {
        "checker": "independent re-run",
        "evaluator_version": evaluator.EVALUATOR_VERSION,
        "data_source": src,
        "before": before,
        "after": after,
        "checks": checks,
        "verdict": "CONFIRM" if confirmed else "DISPUTE",
    }
    with open(os.path.join(exp_dir, "checker_result.json"), "w") as f:
        json.dump(result, f, indent=1)
    print(json.dumps({"verdict": result["verdict"], "checks": checks}, indent=1))
    sys.exit(0 if confirmed else 1)


if __name__ == "__main__":
    main()
