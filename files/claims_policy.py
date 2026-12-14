"""R25 claims policy checker (14 Dec 2026). See docs/claims-policy.md.

A claim is a dict: {"kind": "hit_rate"|"clv"|"roi"|"forecasting_edge"|...,
"text": str, "n_per_bin": int, "days": int, "ci": [lo, hi],
"coverage": float (0-1, CLV), "labelled_soft": bool, "used_as_gate": bool}

Rules: hit-rate claims need >=300 resolved per bin, >=30 days and a CI;
CLV claims need >=80% closing-price coverage and must be labelled soft
(same-feed reference); ROI is reported with a CI only and is never a gate;
the word "profit" (and profitable/profits) is never used in a claim.
"""
import re

MIN_N_PER_BIN = 300
MIN_DAYS = 30
MIN_CLV_COVERAGE = 0.80
_PROFIT = re.compile(r"\bprofit(s|able|ability)?\b", re.IGNORECASE)


def check_claim(claim):
    """Return a list of policy violations (empty = claim may be published)."""
    v = []
    kind = claim.get("kind", "")
    text = claim.get("text", "")
    if _PROFIT.search(text):
        v.append("profit language is never allowed in a claim")
    if kind == "hit_rate":
        if (claim.get("n_per_bin") or 0) < MIN_N_PER_BIN:
            v.append(f"hit-rate claim needs >={MIN_N_PER_BIN} resolved per bin")
        if (claim.get("days") or 0) < MIN_DAYS:
            v.append(f"hit-rate claim needs >={MIN_DAYS} days")
        if not claim.get("ci"):
            v.append("hit-rate claim needs a confidence interval")
    elif kind == "clv":
        if (claim.get("coverage") or 0) < MIN_CLV_COVERAGE:
            v.append(f"CLV claim needs >={MIN_CLV_COVERAGE:.0%} closing-price coverage")
        if not claim.get("labelled_soft"):
            v.append("CLV claim must be labelled soft (same-feed reference)")
    elif kind == "roi":
        if not claim.get("ci"):
            v.append("ROI is reported with a confidence interval only")
        if claim.get("used_as_gate"):
            v.append("ROI is never a promotion/claims gate")
    elif kind == "forecasting_edge":
        # Narrowed by the incremental-information test result per tier/family;
        # until that result exists for the claimed scope, no edge claim.
        if not claim.get("information_test_passed"):
            v.append("forecasting-edge claim needs a passed incremental-"
                     "information test for the claimed tier/family")
    else:
        v.append(f"unknown claim kind {kind!r}: add it to the policy first")
    return v
