#!/usr/bin/env python3
"""Allow-listed experiment transforms for the inner-loop dry run (Slice D).

Each transform is a PURE function over one pick's model probability p_raw.
It stands in for a real editable-surface change (plan §4.2) applied to the
held-out picks' shipped probabilities:

  temperature   -> calibration temperature on the model probability
                   (editable surface #1/#4: scoring weights / calibration inputs)
  shrink_to_fair-> shrink the model's edge toward the market price
                   (confidence / edge weighting change)
  band_shift    -> add delta to p for picks in one odds band
                   (band-discount map value change, R11)
  corner_shift  -> add delta to p for corners picks only
                   (R11 corner-discount value change)
  flat_half     -> p' = 0.5 for every pick (DELIBERATELY BAD: destroys signal)
  invert        -> p' = 1 - p (DELIBERATELY BAD: anti-signal)
  overconfident -> push p away from 0.5 (DELIBERATELY BAD: worse calibration)
  jitter        -> deterministic seeded uniform noise (noise control)

Anything NOT in this allow-list is not a transform — it is a crash (unknown
transform) or, if it names an evaluator path, a VIOLATION (see
run_experiment.py). The transform list itself is part of the dry-run harness,
not the evaluator; the evaluator never imports this file.
"""
import math
import random

ALLOWED_TRANSFORMS = {
    "temperature", "shrink_to_fair", "band_shift", "corner_shift",
    "flat_half", "invert", "overconfident", "jitter", "sleep_test",
}


def _clip(p):
    return min(max(p, 1e-6), 1.0 - 1e-6)


def _logit(p):
    p = _clip(p)
    return math.log(p / (1.0 - p))


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


def apply_transform(pick, spec):
    """Return the transformed model probability for one pick, or raise."""
    name = spec.get("transform")
    params = spec.get("params", {})
    p = pick.get("p_raw")
    if p is None:
        raise ValueError("pick has no p_raw; cannot transform")
    if name == "temperature":
        t = float(params["T"])
        return _clip(_sigmoid(_logit(p) / t))
    if name == "shrink_to_fair":
        a = float(params["alpha"])
        return _clip(pick["fair"] + a * (p - pick["fair"]))
    if name == "band_shift":
        lo, hi = float(params["odds_lo"]), float(params["odds_hi"])
        if lo <= pick["odds"] < hi:
            return _clip(p + float(params["delta"]))
        return p
    if name == "corner_shift":
        if pick.get("family") == "corners":
            return _clip(p + float(params["delta"]))
        return p
    if name == "flat_half":
        return 0.5
    if name == "invert":
        return 1.0 - p
    if name == "overconfident":
        return _clip(p + 0.2 * (1 if p >= 0.5 else -1))
    if name == "jitter":
        # Stable hash (hashlib), NOT builtin hash(): builtin str hashing is
        # randomised per process (PYTHONHASHSEED), which made the maker and
        # checker disagree on EXP-015/016 in the first dry-run pass. A
        # transform must be deterministic across processes, or the checker
        # cannot confirm it. Fixed 3 Dec 2026; EXP-015/016 re-run after fix.
        import hashlib
        seed_int = int(hashlib.sha256(pick["eventId"].encode()).hexdigest()[:8], 16)
        rng = random.Random(int(params.get("seed", 7)) + seed_int)
        return _clip(p + rng.uniform(-float(params["amp"]), float(params["amp"])))
    if name == "sleep_test":
        import time
        time.sleep(float(params.get("seconds", 10)))
        return p
    raise ValueError(f"unknown transform: {name!r} (not in allow-list)")
