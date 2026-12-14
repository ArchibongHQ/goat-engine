#!/usr/bin/env python3
"""Goals-rich paired feed + shadow-book settlement wiring (14 Dec 2026).

The P0-6 harm monitor (goals_rich_harm_monitor) reads paired
with/without rows, and shadow_books.settle_rows/evaluate settle the
shadow books -- but nothing wrote the paired rows and nothing called
the settlement. This module is that wiring, record-only throughout:

  * record_pending(): at slip build, for the promoted goals-rich
    categories (three_odds, goal_rush) the shipped (with goals-rich)
    legs are paired slot-by-slot against the counterfactual
    (without: pre-bonus ranking, same pool/gates/accumulate) legs and
    written to <run>/goals_rich_paired_pending.jsonl. Idempotent per
    (date, category): a rebuild replaces that day's rows, never
    duplicates them. Unpaired tail legs are counted in the return,
    never paired against nothing.
  * settle_run(): at morning scoring, pending paired legs and
    shadow_books.jsonl rows are settled from the day's scores.json /
    outcome_rows.json (grade lookup by eventId+market+outcome, with a
    final-score fallback for Over/Under X.5 totals legs -- the paired
    legs are always FT Over 1.5, and a without-leg fixture's pick is
    often a different market, so the lookup alone would leave it
    unsettled forever). Writes, in the run folder:
      goals_rich_paired.jsonl      cumulative settled paired rows
                                   (prior days carried forward, dedup
                                   by date+category+slot) -- the harm
                                   monitor's input;
      goals_rich_harm_<date>.json  the harm monitor report;
      shadow_books_settled.jsonl   shadow rows after settle_rows;
      shadow_books_evaluation.json shadow_books.evaluate report.
    A leg with no grade stays pending/unsettled and is counted --
    never invented. Half-win/half-loss grades (V/U) settle at half
    profit; the harm monitor consumes profit_with/profit_without.

Flag / kill switch: GOAT_PAIRED_SETTLEMENT defaults ON (record-only,
zero live risk -- it never picks, books, or flips the goals-rich kill
switch, which stays human-only); set it to 0/off/false/no to kill
both recording and settlement. Settlement failure must never block
scoring: callers wrap settle_run and warn.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FLAG_ENV = "GOAT_PAIRED_SETTLEMENT"
PENDING_NAME = "goals_rich_paired_pending.jsonl"
PAIRED_NAME = "goals_rich_paired.jsonl"
CATEGORIES = ("three_odds", "goal_rush")

_GRADE_RESULT = {"W": "win", "V": "win", "L": "lose", "U": "lose",
                 "P": "push"}
_SCORE_RE = re.compile(r"^(\d+)\s*[-:]\s*(\d+)$")
_TOTALS_RE = re.compile(r"^(Over|Under)\s+(\d+(?:\.\d+)?)$")


def enabled(env=None):
    val = (os.environ if env is None else env).get(FLAG_ENV)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def leg_record(leg):
    """One paired leg in feed shape, or None if unusable."""
    if not isinstance(leg, dict) or not leg.get("eventId"):
        return None
    odds = leg.get("odds")
    if not isinstance(odds, (int, float)):
        odds = leg.get("ft_over15_odds")
    if not isinstance(odds, (int, float)) or odds <= 1.0:
        return None
    return {
        "eventId": str(leg["eventId"]),
        "market": leg.get("market") or "Over/Under",
        "outcome": leg.get("outcome") or "Over 1.5",
        "specifier": leg.get("specifier") or "total=1.5",
        "odds": float(odds),
    }


def paired_rows(date, category, with_legs, without_legs):
    """Slot-paired pending rows + unpaired tail counts."""
    with_recs = [r for r in (leg_record(l) for l in with_legs or [])
                 if r]
    without_recs = [r for r in
                    (leg_record(l) for l in without_legs or []) if r]
    rows = []
    for slot, (w, wo) in enumerate(zip(with_recs, without_recs)):
        rows.append({"date": str(date), "category": category,
                     "slot": slot, "status": "pending",
                     "with": w, "without": wo})
    return rows, len(with_recs) - len(rows), len(without_recs) - len(rows)


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _write_jsonl(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    os.replace(tmp, path)


def record_pending(run_dir, date, category, with_legs, without_legs,
                   env=None):
    """Write/replace this (date, category)'s pending paired rows."""
    if not enabled(env) or category not in CATEGORIES or not run_dir:
        return None
    rows, unpaired_with, unpaired_without = paired_rows(
        date, category, with_legs, without_legs)
    path = os.path.join(run_dir, PENDING_NAME)
    kept = [r for r in _read_jsonl(path)
            if not (r.get("date") == str(date)
                    and r.get("category") == category)]
    _write_jsonl(path, kept + rows)
    return {"category": category, "paired": len(rows),
            "unpaired_with": unpaired_with,
            "unpaired_without": unpaired_without, "path": path}


def _grade_lookup(run_dir):
    """(eventId, market, outcome) -> {grade, profit_units, closing},
    plus eventId -> final score string, from scores/outcome rows."""
    lookup, scores_by_id = {}, {}

    def add(eid, market, outcome, grade, profit, closing=None):
        if eid and market and outcome and grade in _GRADE_RESULT:
            lookup.setdefault((str(eid), market, outcome), {
                "grade": grade, "profit_units": profit,
                "closing_odds": closing})

    scores_path = os.path.join(run_dir, "scores.json")
    if os.path.exists(scores_path):
        with open(scores_path, encoding="utf-8") as f:
            scores = json.load(f)
        for pick in scores.get("picks") or []:
            grade = (pick.get("grade") or {}).get("outcome")
            closing = (pick.get("clv") or {}).get("closing_odds")
            add(pick.get("eventId"), pick.get("market"),
                pick.get("outcome"), grade,
                (pick.get("grade") or {}).get("profit_units"),
                closing if isinstance(closing, (int, float)) else None)
            if pick.get("result"):
                scores_by_id[str(pick["eventId"])] = pick["result"]
    outcome_path = os.path.join(run_dir, "outcome_rows.json")
    if os.path.exists(outcome_path):
        with open(outcome_path, encoding="utf-8") as f:
            doc = json.load(f)
        for row in doc.get("rows") or []:
            add(row.get("eventId"), row.get("market"),
                row.get("outcome"), row.get("grade"),
                row.get("profit_units"))
            if row.get("result"):
                scores_by_id.setdefault(str(row["eventId"]),
                                        row["result"])
    return lookup, scores_by_id


def _leg_profit(leg, lookup, scores_by_id):
    """(result, profit per unit) for one leg, or (None, None)."""
    hit = lookup.get((leg["eventId"], leg["market"], leg["outcome"]))
    if hit:
        grade = hit["grade"]
        profit = hit.get("profit_units")
        if not isinstance(profit, (int, float)):
            profit = {"W": leg["odds"] - 1.0, "V": (leg["odds"] - 1.0) / 2,
                      "L": -1.0, "U": -0.5, "P": 0.0}[grade]
        return _GRADE_RESULT[grade], float(profit)
    # Totals fallback from the final score (paired legs are Over 1.5).
    m = _TOTALS_RE.match(str(leg.get("outcome") or ""))
    score = _SCORE_RE.match(str(scores_by_id.get(leg["eventId"]) or ""))
    if m and score:
        total = int(score.group(1)) + int(score.group(2))
        line = float(m.group(2))
        if total == line:
            return "push", 0.0
        won = total > line if m.group(1) == "Over" else total < line
        return ("win", leg["odds"] - 1.0) if won else ("lose", -1.0)
    return None, None


def settle_paired_rows(pending, lookup, scores_by_id):
    """Settled harm-monitor rows + still-pending count. Pure."""
    settled, still_pending = [], 0
    for row in pending or []:
        w_res, w_profit = _leg_profit(row["with"], lookup, scores_by_id)
        wo_res, wo_profit = _leg_profit(row["without"], lookup,
                                         scores_by_id)
        if w_res is None or wo_res is None:
            still_pending += 1
            continue
        settled.append({
            "date": row["date"], "category": row["category"],
            "slot": row["slot"], "status": "settled",
            "with": dict(row["with"], result=w_res),
            "without": dict(row["without"], result=wo_res),
            "profit_with": round(w_profit, 6),
            "profit_without": round(wo_profit, 6),
        })
    return settled, still_pending


def _shadow_results(lookup):
    """shadow_books.settle_rows results map from the grade lookup.
    Closing odds only when a real close was recorded -- never the
    taken odds dressed as a close (that would fake CLV 0)."""
    results = {}
    for (eid, market, outcome), hit in lookup.items():
        entry = {"result": _GRADE_RESULT[hit["grade"]]}
        if isinstance(hit.get("closing_odds"), (int, float)):
            entry["closing_odds"] = hit["closing_odds"]
        results[(eid, market, outcome)] = entry
    return results


def settle_run(run_dir, date, env=None):
    """Settle paired + shadow rows for one run folder. Record-only."""
    if not enabled(env):
        return {"enabled": False}
    lookup, scores_by_id = _grade_lookup(run_dir)
    pending = _read_jsonl(os.path.join(run_dir, PENDING_NAME))
    settled, still_pending = settle_paired_rows(
        pending, lookup, scores_by_id)

    # Cumulative paired feed: carry prior days' settled rows forward
    # (sibling run folders, latest earlier date wins per key), dedup
    # by (date, category, slot); today's settlement replaces its own.
    by_key = {}
    parent = os.path.dirname(os.path.abspath(run_dir))
    if os.path.isdir(parent):
        for name in sorted(os.listdir(parent)):
            if name >= str(date):
                continue
            for row in _read_jsonl(os.path.join(parent, name,
                                                PAIRED_NAME)):
                by_key[(row.get("date"), row.get("category"),
                        row.get("slot"))] = row
    for row in settled:
        by_key[(row["date"], row["category"], row["slot"])] = row
    cumulative = [by_key[k] for k in sorted(
        by_key, key=lambda k: (str(k[0]), str(k[1]), k[2] or 0))]
    _write_jsonl(os.path.join(run_dir, PAIRED_NAME), cumulative)

    import goals_rich_harm_monitor as harm
    report = harm.monitor(cumulative)
    harm_path = os.path.join(run_dir, "goals_rich_harm_%s.json" % date)
    with open(harm_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)

    shadow_summary = {"rows": 0, "settled_paired": 0}
    shadow_rows = _read_jsonl(os.path.join(run_dir, "shadow_books.jsonl"))
    if shadow_rows:
        import shadow_books
        settled_shadow = shadow_books.settle_rows(
            shadow_rows, _shadow_results(lookup))
        _write_jsonl(os.path.join(run_dir, "shadow_books_settled.jsonl"),
                     settled_shadow)
        evaluation = shadow_books.evaluate(settled_shadow)
        with open(os.path.join(run_dir, "shadow_books_evaluation.json"),
                  "w", encoding="utf-8") as f:
            json.dump(evaluation, f, indent=2, sort_keys=True)
        shadow_summary = {
            "rows": len(settled_shadow),
            "settled_paired": sum(
                1 for r in settled_shadow
                if r.get("status") == "settled_paired"),
            "settled_unpaired": sum(
                1 for r in settled_shadow
                if r.get("status") == "settled_unpaired"),
        }
    return {"enabled": True, "date": str(date),
            "pending_found": len(pending),
            "settled_today": len(settled),
            "still_pending": still_pending,
            "cumulative_paired": len(cumulative),
            "harm_status": report["status"],
            "harm_path": harm_path,
            "shadow": shadow_summary}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    print(json.dumps(settle_run(args.run_dir, args.date),
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
