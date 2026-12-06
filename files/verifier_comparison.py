#!/usr/bin/env python3
"""verifier_comparison.py — daily hit-rate comparison: engine vs verifier.

NE9 (GOAT Neural Engine build, Peter approved 2 Dec 2026 ~07:39 WAT).
Staged under builds/neural-engine/ne9-run-logging/ — NOT landed.

Given a SCORED day (grading output present), compares hit rates at
level stakes (1 unit per pick) across three cohorts:

  engine   — every engine selection, graded at its ENGINE market/odds.
             For a swapped leg this is the counterfactual: the original
             market, NOT booked, graded hypothetically from the final
             scoreline. That counterfactual is EXACT, not estimated
             (swap_scoring.py research note): the original market's
             outcome is a deterministic function of the observed final
             score, so no propensity weighting is needed.
  swapped  — legs the verifier swapped, graded at the SWAPPED (board)
             market/odds — the market actually booked.
  kept     — legs the verifier kept (KEEP + KEEP_LABELLED), graded at
             the engine (= board) market/odds.

A fourth cohort, board (kept + swapped, graded at board picks), is
reported as derived context: it is the delivered board, and the
board-vs-engine hit-rate gap is the decision-relevant number — did
the verifier help?

Conventions (identical to scoring.py _split_stats and the 1 Dec
results review): decided = W/L/V/U (half-win V counts as a win,
half-loss U as a loss); pushes are excluded from the hit-rate
denominator but included in stake; ROI = profit_units / n_graded
(graded incl. pushes). Unsettleable legs (no_result / not_gradeable)
are excluded from hit rate and ROI but counted in coverage.

Significance gate: minN 300 (significance_gate.MIN_N), ADVISORY ONLY,
never auto-applies. Every cohort below minN carries the small-n note,
and the one-line recommendation carries the caveat when the sample is
too small to conclude. A cohort with zero graded legs is reported as
"no data", never as a 0% hit rate.

Usage:
  python3 verifier_comparison.py --run-date YYYY-MM-DD
      [--run-dir <run folder>] [--run-log neural_run_log_<date>.json]
      [--verdicts verdicts.json] [--results results.json]
      [--scores scores.json] [--out verifier_comparison_<date>.json]
      [--min-n 300]

  python3 verifier_comparison.py --run-date 2026-12-01
      --review <results_v3v4_review.json> --set v3
      (dry-run mode: review rows are pre-graded engine picks; 1 Dec
      had no verifier run, so every leg is KEEP and the swapped
      cohort is empty — this proves the report renders end-to-end.)

Exit 0 on a rendered report (even when every cohort is below minN —
that is an expected measurement outcome, not an error). Exit 1 when
the required inputs are missing or unusable.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta

SCHEMA_VERSION = 1
DEFAULT_MIN_N = 300

# Africa/Lagos (WAT) is UTC+1 all year; no daylight saving.
WAT = timezone(timedelta(hours=1))

DECIDED = ("W", "L", "V", "U")
SETTLED = ("W", "L", "P", "V", "U")


def min_n_default():
    """The significance gate's minN (significance_gate.MIN_N = 300).
    Falls back to 300 when the gate module is not importable — the
    number is a documented constant, not a guess."""
    try:
        from significance_gate import MIN_N
        return int(MIN_N)
    except Exception:
        return DEFAULT_MIN_N


# ---------------------------------------------------------------------------
# Cohort stats (scoring.py _split_stats conventions, verbatim)
# ---------------------------------------------------------------------------
def cohort_stats(name, scored):
    """Hit rate + ROI for a list of scored legs.

    Each leg: {"grade": "W"|"V"|"P"|"U"|"L"|"no_result"|"not_gradeable",
    "profit_units": float|None}. Unsettleable legs count in n and in
    coverage, never in hit rate / ROI.
    """
    decided = [r for r in scored if r.get("grade") in DECIDED]
    graded = [r for r in scored if r.get("grade") in SETTLED]
    wins = sum(1 for r in decided if r.get("grade") in ("W", "V"))
    losses = sum(1 for r in decided if r.get("grade") in ("L", "U"))
    profit = sum(r["profit_units"] for r in graded
                 if r.get("profit_units") is not None)
    n_graded = len(graded)
    stats = {
        "cohort": name,
        "n": len(scored),
        "n_graded": n_graded,
        "n_decided": len(decided),
        "n_win": wins,
        "n_loss": losses,
        "n_push": sum(1 for r in graded if r.get("grade") == "P"),
        "n_half": sum(1 for r in graded if r.get("grade") in ("V", "U")),
        "n_unsettleable": len(scored) - n_graded,
        "hit_rate": round(wins / len(decided), 4) if decided else None,
        "profit_units": round(profit, 2),
        "roi": round(profit / n_graded, 4) if n_graded else None,
    }
    return stats


def _annotate_small_n(stats, min_n):
    """Attach the small-n note. A cohort with no graded legs is 'no
    data' — never a 0% hit rate, never a conclusion."""
    stats = dict(stats)
    if stats["n_graded"] == 0:
        stats["below_min_n"] = True
        stats["note"] = ("no graded legs in this cohort — no hit rate, "
                         "no conclusion")
    elif stats["n_graded"] < min_n:
        stats["below_min_n"] = True
        stats["note"] = ("n=%d graded legs is below the significance gate "
                         "minN %d — measurement only, advisory, never "
                         "auto-apply" % (stats["n_graded"], min_n))
    else:
        stats["below_min_n"] = False
        stats["note"] = None
    return stats


# ---------------------------------------------------------------------------
# Scored-leg construction
# ---------------------------------------------------------------------------
def grade_pick(pick, result):
    """Grade one pick dict against one results.json fixture row, via
    grading.grade_goat_pick. Imported lazily so the review-row path
    (pre-graded rows) works without the grading module on sys.path."""
    import grading
    return grading.grade_goat_pick(pick, result)


def build_scored_legs(run_log, verdicts, results_by_id):
    """Join a neural run log with verdicts + results into scored legs.

    run_log: neural_run_log.py output (legs carry engine_pick,
        board_pick, verifier_action).
    verdicts: the run's verdicts list (engine picks; used only to
        confirm the engine pick matches the verdict — a mismatch is
        recorded, never silently overwritten).
    results_by_id: {eventId: results.json fixture row}.

    Returns (scored_legs, problems). Each scored leg:
      {"eventId", "verifier_action",
       "engine": {pick fields, "grade", "profit_units"},
       "board":  {pick fields, "grade", "profit_units"}}
    A leg whose engine pick disagrees with its verdict is still
    scored (from the run log, the provenance record) and listed in
    problems — the log is the record of what the engine picked.
    """
    problems = []
    verdict_by_id = {v.get("eventId"): v for v in (verdicts or [])
                     if isinstance(v, dict) and v.get("eventId")}
    scored = []
    for leg in run_log.get("legs") or []:
        event_id = leg.get("eventId")
        engine_pick = leg.get("engine_pick") or {}
        board_pick = leg.get("board_pick") or engine_pick
        verdict = verdict_by_id.get(event_id)
        if verdict is not None:
            for field in ("market", "outcome", "odds"):
                if verdict.get(field) != engine_pick.get(field):
                    problems.append(
                        "%s: run-log engine pick %s=%r disagrees with "
                        "verdict %r — scored from the run log"
                        % (event_id, field, engine_pick.get(field),
                           verdict.get(field)))
                    break
        result = results_by_id.get(event_id)
        engine_grade = grade_pick(engine_pick, result)
        board_grade = grade_pick(board_pick, result)
        scored.append({
            "eventId": event_id,
            "verifier_action": leg.get("verifier_action"),
            "engine": dict(engine_pick, grade=engine_grade["outcome"],
                           profit_units=engine_grade.get("profit_units")),
            "board": dict(board_pick, grade=board_grade["outcome"],
                          profit_units=board_grade.get("profit_units")),
        })
    return scored, problems


def scored_legs_from_review_rows(rows):
    """Adapter for a results-review file (results_v3v4_review.json):
    rows are pre-graded picks {"grade", "profit_units", ...}.

    1 Dec 2026 had no verifier run, so every row is an engine pick
    with verifier action KEEP and the board pick identical to the
    engine pick; the swapped cohort is therefore empty (reported as
    no data). This adapter exists to prove the report renders
    end-to-end on real graded data — it is NOT a substitute for a run
    log on a day the verifier ran.
    """
    scored = []
    for row in rows:
        pick = {"market": row.get("market"), "outcome": row.get("outcome"),
                "odds": row.get("odds"),
                "grade": row.get("grade"),
                "profit_units": row.get("profit_units")}
        scored.append({
            "eventId": row.get("eventId"),
            "verifier_action": "KEEP",
            "engine": dict(pick),
            "board": dict(pick),
        })
    return scored


# ---------------------------------------------------------------------------
# The comparison
# ---------------------------------------------------------------------------
def compare(scored_legs, run_date, min_n=None, inputs=None):
    """Compare the three cohorts + the derived board cohort.

    Returns the report dict. Never raises on ordinary inputs: empty
    cohorts are 'no data', small cohorts carry the caveat, and the
    recommendation always says what can (and cannot) be concluded.
    """
    min_n = DEFAULT_MIN_N if min_n is None else int(min_n)
    engine = [{"grade": s["engine"]["grade"],
               "profit_units": s["engine"].get("profit_units")}
              for s in scored_legs]
    swapped = [{"grade": s["board"]["grade"],
                "profit_units": s["board"].get("profit_units")}
               for s in scored_legs if s.get("verifier_action") == "SWAP"]
    kept = [{"grade": s["board"]["grade"],
             "profit_units": s["board"].get("profit_units")}
            for s in scored_legs
            if s.get("verifier_action") in ("KEEP", "KEEP_LABELLED")]
    board = [{"grade": s["board"]["grade"],
              "profit_units": s["board"].get("profit_units")}
             for s in scored_legs]
    cohorts = {
        "engine": _annotate_small_n(cohort_stats("engine", engine), min_n),
        "swapped": _annotate_small_n(cohort_stats("swapped", swapped), min_n),
        "kept": _annotate_small_n(cohort_stats("kept", kept), min_n),
        "board": _annotate_small_n(cohort_stats("board", board), min_n),
    }
    # The recommendation ranks the three NAMED cohorts (engine /
    # swapped / kept) by hit rate; ROI breaks ties. A cohort with no
    # graded legs cannot win. The board cohort is context, never a
    # candidate — it contains the other two.
    ranked = [(name, c) for name, c in cohorts.items()
              if name in ("engine", "swapped", "kept")
              and c["hit_rate"] is not None]
    ranked.sort(key=lambda kv: (kv[1]["hit_rate"], kv[1]["roi"] or 0.0),
                reverse=True)
    now_utc = datetime.now(timezone.utc)
    gap_board_vs_engine = None
    if not ranked:
        best = None
        recommendation = (
            "No graded legs in any cohort — no hit-rate comparison "
            "is possible for %s." % run_date)
    else:
        best, best_stats = ranked[0]
        if cohorts["engine"]["hit_rate"] is not None \
                and cohorts["board"]["hit_rate"] is not None:
            gap_board_vs_engine = round(
                cohorts["board"]["hit_rate"] - cohorts["engine"]["hit_rate"], 4)
        if best_stats["n_graded"] < min_n:
            caveat = (" — sample too small to conclude "
                      "(n=%d graded < minN %d; measurement only, advisory, "
                      "never auto-apply)"
                      % (best_stats["n_graded"], min_n))
        else:
            caveat = ""
        recommendation = (
            "%s had the better hit rate on %s: %.1f%% (%d/%d decided, "
            "ROI %+.1f%%) vs engine %.1f%%, swapped %s, kept %.1f%%%s."
            % (best, run_date, best_stats["hit_rate"] * 100,
               best_stats["n_win"], best_stats["n_decided"],
               (best_stats["roi"] or 0.0) * 100,
               (cohorts["engine"]["hit_rate"] or 0.0) * 100,
               ("%.1f%%" % (cohorts["swapped"]["hit_rate"] * 100)
                if cohorts["swapped"]["hit_rate"] is not None else "no data"),
               (cohorts["kept"]["hit_rate"] or 0.0) * 100,
               caveat))
    report = {
        "schema_version": SCHEMA_VERSION,
        "run_date": run_date,
        "generated_at_utc": now_utc.isoformat(),
        "generated_at_wat": now_utc.astimezone(WAT).isoformat(),
        "inputs": inputs or {},
        "min_n": min_n,
        "gate": ("significance gate minN %d, advisory only — the "
                 "comparison recommends, it never auto-applies" % min_n),
        "conventions": {
            "stakes": "level stakes, 1 unit per pick",
            "hit_rate": "wins / decided (wins + losses); pushes excluded "
                        "from the denominator",
            "roi": "profit_units / n_graded (graded incl. pushes)",
            "half_win": "V counts as a win, U counts as a loss",
        },
        "cohorts": cohorts,
        "comparison": {
            "best_by_hit_rate": best,
            "hit_rate_gap_board_vs_engine": gap_board_vs_engine,
            "recommendation": recommendation,
        },
    }
    return report


def compare_from_run(run_dir, run_date, run_log_path=None,
                     verdicts_path=None, results_path=None, min_n=None):
    """Full comparison for a scored run folder.

    Inputs: neural_run_log_<date>.json + verdicts.json + results.json.
    Returns (report, problems). Raises FileNotFoundError / ValueError
    when a required input is missing or unusable.
    """
    run_log_path = run_log_path or os.path.join(
        run_dir, "neural_run_log_%s.json" % run_date)
    verdicts_path = verdicts_path or os.path.join(run_dir, "verdicts.json")
    results_path = results_path or os.path.join(run_dir, "results.json")
    for path in (run_log_path, verdicts_path, results_path):
        if not os.path.exists(path):
            raise FileNotFoundError("comparison input missing: %s" % path)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from neural_run_log import load_run_log
    run_log = load_run_log(run_log_path)
    with open(verdicts_path, encoding="utf-8") as f:
        verdicts_doc = json.load(f)
    verdicts = verdicts_doc.get("verdicts") if isinstance(verdicts_doc, dict) \
        else verdicts_doc
    with open(results_path, encoding="utf-8") as f:
        results_doc = json.load(f)
    results_by_id = {fx["eventId"]: fx
                     for fx in results_doc.get("fixtures", [])}
    scored, problems = build_scored_legs(run_log, verdicts, results_by_id)
    inputs = {"run_log": run_log_path, "verdicts": verdicts_path,
              "results": results_path,
              "n_scored_legs": len(scored),
              "join_problems": problems}
    return compare(scored, run_date, min_n=min_n, inputs=inputs), problems


def compare_from_review(review_path, run_date, set_name=None, min_n=None):
    """Dry-run / legacy comparison from a results-review file
    (results_v3v4_review.json shape: {"sets": {name: {"picks": [...]}},
    "rows": [...]}). Picks carry grade + profit_units already.

    set_name selects one set's picks (e.g. "v3"); with no set, all
    top-level rows are used. See scored_legs_from_review_rows for the
    KEEP-only caveat.
    """
    with open(review_path, encoding="utf-8") as f:
        doc = json.load(f)
    if set_name:
        picks = doc.get("sets", {}).get(set_name, {}).get("picks")
        if picks is None:
            raise ValueError("review file has no set %r" % set_name)
        rows = picks
        source = "sets.%s.picks" % set_name
    else:
        rows = doc.get("rows") or []
        source = "rows"
    scored = scored_legs_from_review_rows(rows)
    inputs = {"review": review_path, "review_source": source,
              "set": set_name, "n_scored_legs": len(scored),
              "note": ("review rows are pre-graded engine picks; 1 Dec "
                       "2026 had no verifier run, so every leg is KEEP "
                       "and the swapped cohort is empty by construction")}
    return compare(scored, run_date, min_n=min_n, inputs=inputs), []


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _print_report(report):
    print("verifier comparison %s (minN %d, advisory only)"
          % (report["run_date"], report["min_n"]))
    for name in ("engine", "swapped", "kept", "board"):
        c = report["cohorts"][name]
        hr = ("%.1f%%" % (c["hit_rate"] * 100)) if c["hit_rate"] is not None \
            else "no data"
        roi = ("%+.1f%%" % (c["roi"] * 100)) if c["roi"] is not None else "n/a"
        print("  %-8s n=%-4d graded=%-4d %dW/%dL/%dP hit_rate=%s profit=%+.2fu roi=%s%s"
              % (name, c["n"], c["n_graded"], c["n_win"], c["n_loss"],
                 c["n_push"], hr, c["profit_units"], roi,
                 "  [below minN]" if c["below_min_n"] else ""))
        if c["note"]:
            print("           note: %s" % c["note"])
    print(report["comparison"]["recommendation"])


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Daily hit-rate comparison: engine vs verifier-swapped vs verifier-kept.")
    ap.add_argument("--run-date", required=True, help="YYYY-MM-DD")
    ap.add_argument("--run-dir", default=None,
                    help="run folder (default ~/workspace/daily-runs/<date>)")
    ap.add_argument("--run-log", default=None)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--results", default=None)
    ap.add_argument("--review", default=None,
                    help="results-review JSON (dry-run mode)")
    ap.add_argument("--set", default=None,
                    help="review set to compare (e.g. v3); default: all rows")
    ap.add_argument("--out", default=None,
                    help="write the JSON report here (default "
                         "<run-dir>/verifier_comparison_<date>.json)")
    ap.add_argument("--min-n", type=int, default=None,
                    help="significance-gate minN (default: significance_gate.MIN_N, 300)")
    args = ap.parse_args(argv)

    run_dir = args.run_dir or os.path.join(
        os.path.expanduser("~/workspace/daily-runs"), args.run_date)
    min_n = args.min_n if args.min_n is not None else min_n_default()
    try:
        if args.review:
            report, _ = compare_from_review(args.review, args.run_date,
                                            set_name=args.set, min_n=min_n)
        else:
            report, _ = compare_from_run(
                run_dir, args.run_date, run_log_path=args.run_log,
                verdicts_path=args.verdicts, results_path=args.results,
                min_n=min_n)
    except (FileNotFoundError, ValueError) as e:
        print("verifier_comparison: %s" % e)
        return 1
    _print_report(report)
    out_path = args.out or os.path.join(
        run_dir, "verifier_comparison_%s.json" % args.run_date)
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
        print("wrote %s" % out_path)
    except OSError as e:
        print("verifier_comparison: cannot write %s: %s" % (out_path, e))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
