"""R25 claims policy checker (14 Dec 2026). See docs/claims-policy.md.

A claim is a dict: {"kind": "hit_rate"|"clv"|"roi"|"forecasting_edge"|...,
"text": str, "n_per_bin": int, "days": int, "ci": [lo, hi],
"coverage": float (0-1, CLV), "labelled_soft": bool, "used_as_gate": bool}

Rules: hit-rate claims need >=300 resolved per bin, >=7 days and a CI;
CLV claims need >=80% closing-price coverage and must be labelled soft
(same-feed reference); ROI is reported with a CI only and is never a gate;
the word "profit" (and profitable/profits) is never used in a claim.

Slice F BLOCK fix (16 Dec 2026): every number a claim rests on must
be a real, finite number of the right type (bool, str, NaN and inf
fail closed, never pass and never crash the checker), coverage is a
share in [0, 1], counts are whole numbers, a CI is an ordered finite
pair, flags must be exactly True, and a forecasting-edge claim must
name its scope (tier, family or scope) so an overall result cannot
be published as a tier/family edge.
"""
import math
import re

MIN_N_PER_BIN = 300
MIN_DAYS = 7
MIN_HIT_RATE_DAYS = 30  # docs/claims-policy.md hit-rate bar, 17 Dec 2026 audit
MIN_CLV_COVERAGE = 0.80
MIN_PAIRED_PICKS = 3000
_PROFIT = re.compile(r"\bprofit(s|able|ability)?\b", re.IGNORECASE)


def _finite(value):
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool) and math.isfinite(value)


def _count(value, minimum):
    return _finite(value) and float(value).is_integer() \
        and value >= minimum


def _share(value, minimum):
    return _finite(value) and minimum <= value <= 1.0


def _ci_ok(ci):
    return isinstance(ci, (list, tuple)) and len(ci) == 2 \
        and _finite(ci[0]) and _finite(ci[1]) and ci[0] <= ci[1]


def check_claim(claim):
    """Return a list of policy violations (empty = claim may be published)."""
    v = []
    if not isinstance(claim, dict):
        return ["claim must be a dict"]
    kind = claim.get("kind", "")
    text = claim.get("text", "")
    if not isinstance(text, str):
        v.append("claim text must be a string")
    elif _PROFIT.search(text):
        v.append("profit language is never allowed in a claim")
    if kind == "hit_rate":
        if not _count(claim.get("n_per_bin"), MIN_N_PER_BIN):
            v.append(f"hit-rate claim needs >={MIN_N_PER_BIN} resolved per bin")
        if not _count(claim.get("days"), MIN_HIT_RATE_DAYS):
            v.append(f"hit-rate claim needs >={MIN_HIT_RATE_DAYS} days")
        if not _ci_ok(claim.get("ci")):
            v.append("hit-rate claim needs a finite ordered confidence interval")
    elif kind == "clv":
        if not _share(claim.get("coverage"), MIN_CLV_COVERAGE):
            v.append(f"CLV claim needs >={MIN_CLV_COVERAGE:.0%} closing-price coverage")
        if claim.get("labelled_soft") is not True:
            v.append("CLV claim must be labelled soft (same-feed reference)")
    elif kind == "roi":
        if not _ci_ok(claim.get("ci")):
            v.append("ROI is reported with a finite ordered confidence interval only")
        if claim.get("used_as_gate"):
            v.append("ROI is never a promotion/claims gate")
    elif kind == "forecasting_edge":
        # Item 10 (16 Dec 2026): a passed flag alone never licenses
        # an edge claim. The claim must carry its own bars for the
        # claimed tier/family scope: >=7 scored days, >=3,000 paired
        # picks, paired Brier/log-loss interval upper bound < 0 and
        # >=80% CLV coverage. Missing numbers fail closed.
        if claim.get("information_test_passed") is not True:
            v.append("forecasting-edge claim needs a passed incremental-"
                     "information test for the claimed tier/family")
        scope = next((claim.get(k) for k in ("tier", "family", "scope")
                      if isinstance(claim.get(k), str)
                      and claim.get(k).strip()), None)
        if scope is None:
            v.append("forecasting-edge claim must name its scope "
                     "(tier, family or scope)")
        if not _count(claim.get("days"), MIN_DAYS):
            v.append(f"forecasting-edge claim needs >={MIN_DAYS} scored days")
        if not _count(claim.get("paired_picks"), MIN_PAIRED_PICKS):
            v.append("forecasting-edge claim needs "
                     f">={MIN_PAIRED_PICKS} paired picks")
        upper = claim.get("paired_ci_upper")
        if not _finite(upper) or upper >= 0:
            v.append("forecasting-edge claim needs paired interval "
                     "upper bound < 0")
        coverage = claim.get("clv_coverage", claim.get("coverage"))
        if not _share(coverage, MIN_CLV_COVERAGE):
            v.append("forecasting-edge claim needs "
                     f">={MIN_CLV_COVERAGE:.0%} CLV coverage")
    else:
        v.append(f"unknown claim kind {kind!r}: add it to the policy first")
    return v
