#!/usr/bin/env python3
"""Self-test of the keep/discard decision function (run_experiment.decide).

The dry run produced ZERO genuine keeps (every improvement at n=96 fell
inside the bootstrap noise band), so the KEEP — PROVISIONAL and
HELD — unexplained branches were never exercised by real experiments.
This test exercises all five branches with fabricated maker numbers so the
decision logic itself is proven — WITHOUT fabricating a log entry.
"""
import os
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, STAGING)
from run_experiment import decide  # noqa: E402


def maker(delta, ci_lo, ci_hi, n=96):
    return {
        "before": {"logloss_model": 0.595985, "brier_model": 0.199919, "n_decisive": n},
        "after": {"logloss_model": round(0.595985 + delta, 6),
                  "brier_model": 0.19, "n_decisive": n},
        "delta_logloss": delta,
        "bootstrap": {"mean_diff": delta, "ci_lo": ci_lo, "ci_hi": ci_hi,
                      "ci_excludes_zero": (ci_hi < 0 or ci_lo > 0)},
    }


CASES = [
    ("keep-provisional", maker(-0.05, -0.08, -0.02), "CONFIRM",
     {"mechanism": "Softening helps because the model is overconfident."},
     "KEEP — PROVISIONAL"),
    ("keep-gate-met", maker(-0.05, -0.08, -0.02, n=926), "CONFIRM",
     {"mechanism": "Softening helps because the model is overconfident."},
     "KEEP"),
    ("held-unexplained", maker(-0.05, -0.08, -0.02), "CONFIRM",
     {"mechanism": ""}, "HELD — unexplained"),
    ("discard-noise", maker(-0.02, -0.04, +0.005), "CONFIRM",
     {"mechanism": "x"}, "DISCARD — noise"),
    ("discard-worse", maker(+0.03, +0.01, +0.05), "CONFIRM",
     {"mechanism": "x"}, "DISCARD"),
    ("discard-checker-dispute", maker(-0.05, -0.08, -0.02), "DISPUTE",
     {"mechanism": "x"}, "DISCARD — checker dispute"),
]

ok = True
for name, m, verdict, spec, want in CASES:
    status, rationale = decide(m, verdict, spec)
    good = status == want
    ok = ok and good
    print(f"{'PASS' if good else 'FAIL'}  {name}: got {status!r} (want {want!r})")
    print(f"        rationale: {rationale[:120]}")
print("ALL DECISION BRANCHES PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
