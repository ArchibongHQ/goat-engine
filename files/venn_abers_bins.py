#!/usr/bin/env python3
"""Venn-Abers bin definition, frozen 14 Dec 2026 (P3-2) — SHADOW ONLY.

The P3 register (PR #301) gate: probability bins defined and frozen in
the hypothesis registry BEFORE counting, then >=300 settled rows in
every occupied bin, per market family, before Venn-Abers intervals may
even be compared against Beta/Platt on a frozen holdout. Bin edges were
defined nowhere; the calibration shadow's ad-hoc deciles were not a
definition. This module is the definition, and the eligibility counter
that counts settled rows against it. Nothing here prints an interval,
selects, books, or promotes anything: eligibility only licenses the
shadow comparison, and promotion still needs the frozen-holdout
log-loss bar plus explicit owner approval.

Bins (printed confidence c_hat, board confidence points / 100, at
selection time), chosen a priori — no settled bin counts were inspected
before freezing (the register records them as absent):

    [0.00, 0.50)  [0.50, 0.60)  [0.60, 0.70)  [0.70, 0.80)  [0.80, 1.00]

Rationale: 10-point bands in the 50-80 core, matching the interim
band map (goat_scoring.PLAN_BANDS) and the scorecard confidence bands,
so a Venn-Abers category means the same thing as every other
calibration band in the engine. Tails are merged: below 50 (including
any below the 40-point selection floor) is one bin and 80+ is one bin
(the band map's own extension band), so a rare extreme pick cannot
occupy a bin alone and block the >=300/occupied-bin gate forever.
Within a bin the isotonic step still orders by c_hat, so merging tails
costs pool homogeneity, not ordering.

Counting window: decisive settled rows (W/L) whose run date is on or
after the freeze date. Rows settled before the freeze never count —
the bar was not dated/hashed before their window, and a changed bar
starts a new window (register common bar). Pushes/voids/pending are
not decisive and never count. Rows without a date or a printed
confidence are excluded and tallied, never assumed.

CLI:
  python3 venn_abers_bins.py definition
  python3 venn_abers_bins.py count [runs_root]   # */scores.json picks
"""
import hashlib
import json
import os
import re
import sys

BIN_DEFINITION = {
    "id": "venn-abers-bins-v1",
    "frozen_at": "2026-12-14",
    "variable": "printed confidence c_hat (board confidence points / 100) "
                "at selection time",
    "scope": "per market family",
    "edges": [0.0, 0.5, 0.6, 0.7, 0.8, 1.0],
    "labels": ["[0.00,0.50)", "[0.50,0.60)", "[0.60,0.70)",
               "[0.70,0.80)", "[0.80,1.00]"],
    "min_per_occupied_bin": 300,
    "inclusion": "decisive settled rows (W/L) with run date >= frozen_at; "
                 "pushes/voids/pending excluded; rows without date or "
                 "printed confidence excluded and tallied",
    "rationale": "a priori, no settled bin counts inspected: 10-point "
                 "bands matching PLAN_BANDS/scorecard bands in the "
                 "50-80 core, tails merged (<50, >=80) so a rare "
                 "extreme cannot occupy a bin alone and block the "
                 ">=300/occupied-bin gate",
    "promotion": "eligibility licenses only the shadow comparison vs "
                 "Beta/Platt; printing intervals still needs "
                 "frozen-holdout log-loss beating identity and market "
                 "plus explicit owner approval",
}


def definition_digest(definition=None):
    """SHA-256 of the canonical definition (digest field excluded)."""
    defn = {k: v for k, v in (definition or BIN_DEFINITION).items()
            if k != "digest"}
    blob = json.dumps(defn, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


BIN_DEFINITION["digest"] = definition_digest()
EDGES = BIN_DEFINITION["edges"]
LABELS = BIN_DEFINITION["labels"]
MIN_PER_BIN = BIN_DEFINITION["min_per_occupied_bin"]
FROZEN_AT = BIN_DEFINITION["frozen_at"]


def bin_index(c_hat):
    """Frozen bin index for a printed confidence fraction, or None."""
    if c_hat is None:
        return None
    try:
        p = float(c_hat)
    except (TypeError, ValueError):
        return None
    if not (0.0 <= p <= 1.0):
        return None
    for i in range(len(EDGES) - 1):
        if EDGES[i] <= p < EDGES[i + 1]:
            return i
    return len(EDGES) - 2  # p == 1.0 lands in the last, closed bin


def _c_hat(row):
    """Printed confidence as a fraction from a settled row, or None.

    Accepts confidence/c_hat in points (>1) or fraction (<=1); falls
    back to p (fraction) for calibration-shadow rows. raw_prob /
    p_engine are deliberately NOT read: the interval is on printed
    confidence, and substituting the raw probability would count a
    different variable than the one frozen."""
    for key in ("confidence", "c_hat", "p"):
        v = row.get(key)
        if v is None:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return v / 100.0 if v > 1.0 else v
    return None


def _decisive(row):
    y = row.get("y")
    if y is not None:
        return float(y) in (0.0, 1.0)
    grade = row.get("grade")
    outcome = grade.get("outcome") if isinstance(grade, dict) else grade
    outcome = outcome or row.get("outcome_grade")
    return outcome in ("W", "L")


def eligibility_counter(rows):
    """Count settled rows per family x frozen bin vs the >=300 bar.

    Returns per-family bin counts, occupied-bin shortfalls and
    eligibility (at least one occupied bin and every occupied bin
    >=300; empty bins never block), plus exclusion tallies so a
    shortfall is never confused with missing data. Record-only."""
    families, excluded = {}, {}
    for row in rows or []:
        if not isinstance(row, dict):
            excluded["not_a_row"] = excluded.get("not_a_row", 0) + 1
            continue
        date = row.get("date") or row.get("run_date")
        if not date or str(date) < FROZEN_AT:
            key = "no_date" if not date else "before_freeze"
            excluded[key] = excluded.get(key, 0) + 1
            continue
        if not _decisive(row):
            excluded["not_decisive"] = excluded.get("not_decisive", 0) + 1
            continue
        idx = bin_index(_c_hat(row))
        if idx is None:
            excluded["no_printed_confidence"] = \
                excluded.get("no_printed_confidence", 0) + 1
            continue
        fam = row.get("family") or row.get("market_family") or "unknown"
        counts = families.setdefault(fam, [0] * len(LABELS))
        counts[idx] += 1
    out = {}
    for fam, counts in sorted(families.items()):
        occupied = [c for c in counts if c > 0]
        shortfalls = [max(0, MIN_PER_BIN - c) if c > 0 else 0
                      for c in counts]
        out[fam] = {
            "n_counted": sum(counts),
            "bin_counts": counts,
            "bin_labels": LABELS,
            "occupied_bins": len(occupied),
            "min_occupied_bin": min(occupied) if occupied else 0,
            "shortfall_per_bin": shortfalls,
            "total_shortfall": sum(shortfalls),
            "eligible": bool(occupied) and all(
                c >= MIN_PER_BIN for c in occupied),
        }
    return {
        "track": "shadow",
        "bin_definition": BIN_DEFINITION,
        "families": out,
        "eligible_families": [f for f, e in out.items() if e["eligible"]],
        "excluded": excluded,
        "note": "eligibility licenses only the Venn-Abers vs Beta/Platt "
                "shadow comparison; no interval is printed and nothing "
                "is promoted without the frozen-holdout bar and "
                "explicit owner approval",
    }


def count_runs(runs_root):
    """Eligibility counter over */scores.json settled picks."""
    rows = []
    for date in sorted(os.listdir(runs_root)):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        path = os.path.join(runs_root, date, "scores.json")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            picks = json.load(fh).get("picks") or []
        for pick in picks:
            if isinstance(pick, dict):
                rows.append(dict(pick, date=date))
    return eligibility_counter(rows)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "definition"
    if cmd == "count":
        root = argv[1] if len(argv) > 1 else os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "..",
            "daily-runs")
        print(json.dumps(count_runs(root), indent=1, sort_keys=True))
        return 0
    print(json.dumps(BIN_DEFINITION, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
