#!/usr/bin/env python3
"""Maker worker: scores ONE experiment spec (run as a subprocess with a timeout).

Reads the snapshot/DB, splits held-out, scores before (current engine) and
after (transform applied) with the frozen evaluator, computes the paired
bootstrap CI on the per-pick log-loss difference, and writes maker_result.json.
The maker never grades its own homework: the checker re-runs all of this
independently (checker.py) before any keep is recorded.
"""
import json
import os
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, STAGING)

import evaluator  # noqa: E402
import transforms  # noqa: E402


def main():
    exp_dir = sys.argv[1]
    with open(os.path.join(exp_dir, "spec.json")) as f:
        spec = json.load(f)
    picks, src = evaluator.load_picks()
    _, held = evaluator.heldout_split(picks)
    before = evaluator.score_picks(held)
    prob_fn = lambda pk: transforms.apply_transform(pk, spec)  # noqa: E731
    after = evaluator.score_picks(held, prob_fn=prob_fn)
    before_pairs = [(pk["p_raw"], pk["outcome"]) for pk in held
                    if pk.get("outcome") in (1, 0) and pk.get("p_raw") is not None]
    after_pairs = [(transforms.apply_transform(pk, spec), pk["outcome"]) for pk in held
                   if pk.get("outcome") in (1, 0) and pk.get("p_raw") is not None]
    mean_diff, lo, hi = evaluator.paired_bootstrap_ci(before_pairs, after_pairs)
    result = {
        "evaluator_version": evaluator.EVALUATOR_VERSION,
        "data_source": src,
        "heldout_dates": sorted({p["date"] for p in held}),
        "before": before,
        "after": after,
        "delta_logloss": round(after["logloss_model"] - before["logloss_model"], 6),
        "delta_brier": round(after["brier_model"] - before["brier_model"], 6),
        "bootstrap": {"mean_diff": mean_diff, "ci_lo": lo, "ci_hi": hi,
                      "resamples": evaluator.BOOTSTRAP_RESAMPLES,
                      "seed": evaluator.BOOTSTRAP_SEED,
                      "ci_excludes_zero": (hi < 0 or lo > 0)},
    }
    with open(os.path.join(exp_dir, "maker_result.json"), "w") as f:
        json.dump(result, f, indent=1)
    print(json.dumps({k: result[k] for k in
                      ("before", "after", "delta_logloss", "bootstrap")}, indent=1))


if __name__ == "__main__":
    main()
