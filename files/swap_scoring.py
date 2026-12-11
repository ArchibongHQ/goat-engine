#!/usr/bin/env python3
"""swap_scoring.py — 06:30 swap scoring (C1 §7.3) + outcomes annotation.

For every settled leg the review computes three numbers:
- Swapped legs: the swapped market, actually booked (hit rate, ROI at
  flat 1 unit, mean log CLV).
- Kept legs: the original market, actually booked (same three numbers).
- Counterfactual (original markets of swapped legs): the original market,
  NOT booked, graded hypothetically from the result — would it have won?
  At what odds (the verification-time price)? This is measurable from the
  final score; no booking is needed to grade it.

RESEARCH NOTE (see research_note.md): this counterfactual is EXACT, not
estimated. Off-policy evaluation (Joachims et al. 2013, arXiv:1403.1891;
Narita, arXiv:2002.08536) needs propensity weighting because the
counterfactual outcome is normally unobserved. Here the original market's
outcome is a deterministic function of the final scoreline, which IS
observed — so the counterfactual leg is graded from the same result as
the swapped leg, with no IPS/DR estimator and no propensity to estimate.
The paired bootstrap below is therefore a bootstrap over exact paired
differences (swapped units minus counterfactual units per leg), which is
tighter and more honest than an independent-sample CI.

Net swap value (per trigger, and overall) = (swapped legs' settled
units) - (counterfactual original markets' settled units), in units and
with a bootstrap 95% CI when n >= 30 (params swap_score_min_n_ci).

GOVERNANCE (never auto-applied): if a trigger's net swap value is
negative over n >= 150 settled swapped legs (params
swap_score_review_n), the trigger's threshold is PROPOSED for review at
the weekly review (tighten the margin, or retire the trigger). The
change ships only when it clears the entry-4 significance gate (minN
300, effect floor 0.002, 95% CI). The verifier never tunes itself.

P1 review framing (Pitcan 2026): the 06:30 review also reports the
calibration slope separately from sharpness, and the log-opinion-pool
weight of G.O.A.T.'s own judgement vs the market fair price — the
numbers the pool-weight gate consumes. annotate_outcomes() stamps every
settled leg with verifier_swap_id / verifier_label so the calibration
loop can slice swapped vs kept legs without joining files.
"""

import json
import math
import os
import random

from engine.goat_verifier_poolweight import calibration_slope, fit_pool_weight

STAKE_FRACTION = {"win": 1.0, "half-win": 0.5, "push": 0.0,
                  "half-loss": -0.5, "loss": -1.0}


def grade_outcome(letter):
    """Stake fraction for a settled letter (W/V/P/U/L)."""
    mapping = {"W": 1.0, "V": 0.5, "P": 0.0, "U": -0.5, "L": -1.0}
    return mapping.get(letter)


def score_swaps(settled_legs, params, n_resamples=1000, seed=7):
    """Score swapped vs kept vs counterfactual legs.

    settled_legs: list of dicts, each with:
      eventId, trigger (or None for kept legs), swapped (bool),
      letter_swapped (W/V/P/U/L or None), odds_swapped,
      letter_counterfactual (W/V/P/U/L or None), odds_counterfactual
      (verification-time price), letter_kept / odds_kept for kept legs,
      clv_swapped / clv_kept (log CLV or None).
    Returns a report dict: per-trigger and overall net swap value in
    units, hit rates, ROI, mean log CLV, bootstrap 95% CI at n >= 30,
    and a `proposal` field (never an applied change) when a trigger is
    negative over n >= 150.
    """
    min_n_ci = params.get("swap_score_min_n_ci", 30)
    review_n = params.get("swap_score_review_n", 150)
    swapped = [leg for leg in settled_legs if leg.get("swapped")]
    kept = [leg for leg in settled_legs if not leg.get("swapped")]
    per_trigger = {}
    for leg in swapped:
        trigger = leg.get("trigger") or "UNKNOWN"
        per_trigger.setdefault(trigger, []).append(leg)

    def _units(legs, letter_key, odds_key=None):
        total = 0.0
        decided = 0
        for leg in legs:
            frac = grade_outcome(leg.get(letter_key))
            if frac is None:
                continue
            total += frac
            decided += 1
        return total, decided

    def _hit_rate(legs, letter_key):
        wins = losses = 0
        for leg in legs:
            frac = grade_outcome(leg.get(letter_key))
            if frac is None or frac == 0.0:
                continue
            if frac > 0:
                wins += 1
            else:
                losses += 1
        n = wins + losses
        return (wins / n) if n else None, n

    def _mean_clv(legs, key):
        vals = [leg[key] for leg in legs if leg.get(key) is not None]
        return (sum(vals) / len(vals)) if vals else None, len(vals)

    def _bootstrap_ci(diffs, n_resamples, seed):
        if len(diffs) < min_n_ci:
            return None, None, "n < %d — CI withheld" % min_n_ci
        rng = random.Random(seed)
        means = []
        n = len(diffs)
        for _ in range(n_resamples):
            sample = [diffs[rng.randrange(n)] for _ in range(n)]
            means.append(sum(sample) / n)
        means.sort()
        return means[int(0.025 * len(means))], means[int(0.975 * len(means)) - 1], None

    def _trigger_report(trigger, legs):
        units_s, _ = _units(legs, "letter_swapped")
        units_c, _ = _units(legs, "letter_counterfactual")
        diffs = []
        for leg in legs:
            fs = grade_outcome(leg.get("letter_swapped"))
            fc = grade_outcome(leg.get("letter_counterfactual"))
            if fs is not None and fc is not None:
                diffs.append(fs - fc)
        net = units_s - units_c
        ci_low, ci_high, ci_note = _bootstrap_ci(diffs, n_resamples, seed)
        hit_s, n_s = _hit_rate(legs, "letter_swapped")
        hit_c, n_c = _hit_rate(legs, "letter_counterfactual")
        clv_s, clv_n = _mean_clv(legs, "clv_swapped")
        proposal = None
        if len(legs) >= review_n and net < 0:
            proposal = ("PROPOSED FOR REVIEW (never auto-applied): trigger %s has net swap "
                        "value %.2f units over n=%d settled swapped legs — propose tightening "
                        "its margin or retiring it at the weekly review, via the A4 "
                        "significance gate (minN 300, effect floor 0.002, 95%% CI)"
                        % (trigger, net, len(legs)))
        return {
            "trigger": trigger, "n_swapped": len(legs),
            "units_swapped": round(units_s, 2),
            "units_counterfactual": round(units_c, 2),
            "net_swap_value_units": round(net, 2),
            "net_per_leg": round(net / len(legs), 4) if legs else None,
            "ci_low": (round(ci_low, 4) if ci_low is not None else None),
            "ci_high": (round(ci_high, 4) if ci_high is not None else None),
            "ci_note": ci_note,
            "hit_rate_swapped": hit_s, "hit_rate_counterfactual": hit_c,
            "mean_log_clv_swapped": clv_s,
            "proposal": proposal,
        }

    triggers = {t: _trigger_report(t, legs) for t, legs in sorted(per_trigger.items())}
    overall = _trigger_report("ALL", swapped)
    units_k, _ = _units(kept, "letter_kept")
    hit_k, n_k = _hit_rate(kept, "letter_kept")
    clv_k, _ = _mean_clv(kept, "clv_kept")
    return {
        "n_swapped": len(swapped),
        "n_kept": len(kept),
        "swap_rate": (len(swapped) / (len(swapped) + len(kept))) if (swapped or kept) else None,
        "triggers": triggers,
        "overall": overall,
        "kept": {"units": round(units_k, 2), "hit_rate": hit_k,
                 "decided": n_k, "mean_log_clv": clv_k},
        "counterfactual_note": ("Counterfactual legs are graded exactly from the final "
                                "scoreline at verification-time odds — no propensity "
                                "estimation (see module docstring)."),
    }


def pool_weight_and_slope(settled_legs, params):
    """P1 review framing: the log-opinion-pool weight of G.O.A.T.'s own
    judgement vs the market fair price, and the calibration slope
    separately from sharpness.

    settled_legs: dicts with judgement_probs (list per outcome),
    market_probs (de-vigged fair, same order), outcome_index, and
    judgement_prob (binary prob of the selected outcome) + won (0/1).
    Returns {"pool_weight": fit dict or None, "calibration_slope": ...,
    "sharpness": mean |p - 0.5| of the judgement probabilities}."""
    min_n = (params.get("pool_weight") or {}).get("min_n", 300)
    rows = [leg for leg in settled_legs
            if leg.get("judgement_probs") and leg.get("market_probs")
            and leg.get("outcome_index") is not None]
    out = {"n": len(rows), "min_n": min_n, "pool_weight": None,
           "calibration_slope": None, "sharpness": None}
    if len(rows) >= min_n:
        n_resamples = (params.get("pool_weight") or {}).get("n_resamples", 1000)
        seed = (params.get("pool_weight") or {}).get("seed", 7)
        out["pool_weight"] = fit_pool_weight(
            [leg["market_probs"] for leg in rows],
            [leg["judgement_probs"] for leg in rows],
            [leg["outcome_index"] for leg in rows],
            n_resamples=n_resamples, seed=seed)
    binary = [(leg["judgement_prob"], leg["won"]) for leg in settled_legs
              if leg.get("judgement_prob") is not None and leg.get("won") in (0, 1)]
    if binary:
        out["calibration_slope"] = calibration_slope(
            [p for p, _ in binary], [y for _, y in binary])
        out["sharpness"] = round(sum(abs(p - 0.5) for p, _ in binary) / len(binary), 4)
    return out


def annotate_outcomes(outcomes, swap_records):
    """Stamp every settled leg with verifier_swap_id / verifier_label
    (entry 5's all-candidate rows carry these, so the calibration loop
    can slice swapped vs kept legs without joining files). Returns the
    annotated list (mutated in place). Legs with no swap record get
    verifier_swap_id None and verifier_label None."""
    by_event = {}
    for record in swap_records or []:
        by_event.setdefault(record.get("event_id"), record)
    for leg in outcomes or []:
        record = by_event.get(leg.get("eventId"))
        leg["verifier_swap_id"] = record.get("swap_id") if record else None
        leg["verifier_label"] = record.get("label") if record and record.get("kind") == "label" else None
        if record and record.get("kind") == "swap":
            leg["verifier_swap_trigger"] = record.get("trigger")
    return outcomes
