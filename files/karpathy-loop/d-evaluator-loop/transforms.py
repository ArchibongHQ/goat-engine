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

Phase 2 additions (Karpathy Loop Phase 2, 3 Dec 2026 — H7-P03, H6-P02):

  band_temperature -> temperature T applied only inside one odds band
                   (H7-P03: soften only the sub-1.30 band)
  temp_shrink     -> temperature T, then shrink toward the market fair price
                   (H6-P02: combined soften + shrink)

Decision 7 addition (Peter approved 6 Dec 2026):
  engine_weight   -> a named engine-weight change: a band discount or the
                   corner discount, set to an explicit value
                   (engine_weights.py). The shift is (old - new) discount
                   points applied to p_raw for picks in scope.

Anything NOT in this allow-list is not a transform — it is a crash (unknown
transform) or, if it names an evaluator path, a VIOLATION (see
run_experiment.py). The transform list itself is part of the dry-run harness,
not the evaluator; the evaluator never imports this file.
"""
import math
import random

import engine_weights

ALLOWED_TRANSFORMS = {
    "temperature", "shrink_to_fair", "band_shift", "corner_shift",
    "flat_half", "invert", "overconfident", "jitter", "sleep_test",
    # Phase 2 additions (Karpathy Loop Phase 2, 3 Dec 2026):
    "band_temperature", "temp_shrink",
    # H7-RT01 (staged 4 Dec 2026, implemented Slice 6, 13 Dec 2026):
    # walk-forward conditional temperature; see conditional_temperature_map.
    "conditional_temperature",
    # Decision 7 (Peter approved 6 Dec 2026): engine-weight specs.
    # "engine_weight" names a real engine parameter (a band discount or
    # the corner discount) and sets its value; see engine_weights.py.
    # The transform is applied by engine_weights.apply_engine_weight.
    "engine_weight",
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
    if name == "band_temperature":
        # Phase 2 (H7-P03): apply temperature T only to picks whose odds fall
        # in [odds_lo, odds_hi); all other picks keep p_raw. Tests whether
        # the overconfidence is concentrated in one odds band.
        lo, hi = float(params["odds_lo"]), float(params["odds_hi"])
        if lo <= pick["odds"] < hi:
            return _clip(_sigmoid(_logit(p) / float(params["T"])))
        return p
    if name == "temp_shrink":
        # Phase 2 (H6-P02): temperature-soften, then shrink the softened
        # probability toward the market fair price. Tests whether softening
        # and shrinkage stack (are additive) or overlap.
        p1 = _clip(_sigmoid(_logit(p) / float(params["T"])))
        a = float(params["alpha"])
        return _clip(pick["fair"] + a * (p1 - pick["fair"]))
    if name == "conditional_temperature":
        # H7-RT01: one temperature per day, from the PRIOR scored day's
        # calibration gap only (see conditional_temperature_map). The map
        # travels in the spec so maker and checker apply identical values;
        # a date absent from the map is untransformed (T=1), never guessed.
        t = float((params.get("temperature_by_date") or {}).get(
            pick.get("date"), 1.0))
        return _clip(_sigmoid(_logit(p) / t)) if t != 1.0 else p
    if name == "engine_weight":
        # Decision 7 (Peter approved 6 Dec 2026): a named engine-weight
        # change (a band discount or the corner discount). The shift is
        # (old - new) discount points applied to p_raw; see
        # engine_weights.apply_engine_weight for the mechanism, the
        # allow-list, and the documented band-assignment approximation.
        return engine_weights.apply_engine_weight(pick, spec)
    raise ValueError(f"unknown transform: {name!r} (not in allow-list)")


def conditional_temperature_map(picks):
    """H7-RT01 walk-forward temperatures, one per scored date.

    For each date, T is set from the most recent PRIOR date's calibration
    gap g = hit rate - mean p_raw over that day's decisive picks, shrunk
    toward zero for small samples (g_adj = g * n / (n + 50)), with
    log T = -4.0 * g_adj clipped to [-0.35, 0.40]. T = 1 when there is no
    prior day or the prior day has fewer than 30 decisive picks. Same-day
    outcomes never enter that day's T (no leakage); the map is computed
    once by the maker and carried in the spec for the checker.
    """
    by_date = {}
    for pk in picks:
        if pk.get("outcome") in (1, 0) and pk.get("p_raw") is not None:
            by_date.setdefault(pk["date"], []).append(pk)
    out, prior = {}, None
    for date in sorted(by_date):
        if prior is None or len(prior) < 30:
            out[date] = 1.0
        else:
            g = (sum(pk["outcome"] for pk in prior) / len(prior)
                 - sum(pk["p_raw"] for pk in prior) / len(prior))
            g_adj = g * len(prior) / (len(prior) + 50)
            log_t = max(-0.35, min(0.40, -4.0 * g_adj))
            out[date] = round(math.exp(log_t), 6)
        prior = by_date[date]
    return out
