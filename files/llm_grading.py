"""Phase 6 (story-first rebuild, 10 Dec 2026) — grading the LLM check.

Design + scaffolding ONLY. This module grades the LLM layer from the
records the check already writes; it never calls an LLM and never
changes a pick.

The grading spec (LAST30DAYS-DECISIONS.md section 2, folded into the
plan's Phase 6 section and docs/phase6-llm-check-design.md section 11):
- when the check runs, every keep/modify recommendation is recorded
  per fixture: what the engine picked, what the LLM recommended,
  whether the engine took it (verdict["llm_check"], plus
  changed_from — the engine-alone pick in full, recorded by
  llm_check.apply_llm_recommendation when a modify is taken);
- the LLM is graded on the same fixtures: hit rate of recommendations
  taken vs not taken, and — the deciding measure — whether taking the
  recommendation improved calibrated edge and closing-line value,
  not broad accuracy;
- the LLM layer is trusted only if its graded record beats the engine
  alone on those measures. If it does not, its recommendations stay
  advisory and are not promoted;
- the grading rides on the existing scoring (same fixtures, same
  results, same closing prices) — no new data source.

What this module reads (nothing else):
- verdicts: the board's verdicts (verdicts.json), carrying the
  llm_check records and the shipped pick per fixture;
- scores: the existing scoring output (scores.json) — the RESULT per
  fixture (grade.outcome), and a cross-check for the shipped pick's
  CLV where the scoring recorded one;
- closing_prices: the existing closing prices (closing_prices.json)
  — the closing price per pick, matched the same way clv.py matches
  them (eventId + market_id + specifier + outcome, snapshot strictly
  before kickoff).

How the deciding measure is computed, and why this way:
- calibrated-edge delta, per taken modify: the shipped pick's
  value_edge minus the engine-alone pick's value_edge, taken from
  the record's changed_from. Both numbers are the engine's own.
- CLV delta, per taken modify: the shipped pick's CLV minus the
  engine-alone pick's CLV, BOTH computed from closing_prices.json
  with one matcher (see _clv_for_pick). One matcher both sides keeps
  the delta unbiased: if the shipped side came from scores.json and
  the baseline side from closing prices, a difference in matching
  rules could manufacture or hide a delta. Where scores.json also
  carries a clv_log for the shipped pick it is cross-checked and any
  mismatch is counted (clv_cross_check_mismatches), but the delta
  uses the computed value. If the shipped pick's CLV is computable
  from neither source it is unavailable, and the fixture is excluded
  from the CLV mean with its reason counted.
- CLV is the log form, log(odds_taken / odds_close) — the plan's
  definition, verbatim (oracle_clv.clv_log). Positive means the pick
  beat the close.
- hit rate is reported, never deciding: taken (shipped pick won /
  graded) vs declined (engine pick won / graded — the pick was
  unchanged, so the result IS the engine pick's result). Ungraded
  fixtures (no result yet, or no grade) are excluded from hit rates
  and counted.

Trust rule (design doc section 11): the layer is "trusted" only when
BOTH deciding measures are computable and positive on the taken
modifies — mean edge delta > 0 AND mean CLV delta > 0. If either
computable mean is <= 0 the verdict is "not_trusted". If there are no
taken modifies, or neither measure is computable (and neither failed),
the verdict is "insufficient_data" — the layer stays advisory, it is
not trusted by default. There is NO promotion mechanism in this job:
whatever the verdict, recommendations stay advisory; promotion is a
future decision, out of scope here.

Output: one record per board (see grade_board), written by
write_grading_record as llm_grading_<date>.json in the run folder.
Run it after scoring, when results and closing prices exist:
    python3 llm_grading.py <run_dir>
"""

import json
import math
import os
import sys
from datetime import datetime, timezone

# ---------------------------------------------------------------- helpers


def _num(value, default=None):
    """A number as a float. None/invalid -> default."""
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_utc(value):
    """ISO-8601 -> aware UTC datetime, or None. A naive string is read
    as UTC (the oracle_clv convention: every timestamp here carries an
    explicit offset, and guessing a local one could move a snapshot
    across the kickoff boundary CLV depends on)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _clv_log(odds_taken, odds_close):
    """log(odds_taken / odds_close), or None when either price is
    unusable. Positive = the pick beat the close. The plan's CLV
    definition, verbatim (oracle_clv.clv_log)."""
    taken = _num(odds_taken)
    close = _num(odds_close)
    if taken is None or close is None or taken <= 0 or close <= 0:
        return None
    return math.log(taken / close)


# ---------------------------------------------------------------- closing prices


def _closing_map(closing_prices):
    """Normalise the closing-prices input to {eventId: [entry, ...]}.

    Accepts the closing_prices.json shape ({"prices": {...}}) and the
    bare mapping. Anything else -> empty (nothing matches, every CLV
    is unavailable, and the record says so)."""
    if not isinstance(closing_prices, dict):
        return {}
    prices = closing_prices.get("prices", closing_prices)
    if not isinstance(prices, dict):
        return {}
    out = {}
    for event_id, entries in prices.items():
        if isinstance(entries, dict):
            entries = [entries]
        if isinstance(entries, list):
            out[event_id] = entries
    return out


def _match_closing_price(prices_by_event, pick, kickoff_wat=None):
    """The closing entry for one pick, or None.

    Same rule as clv.match_closing_price: eventId + market_id +
    specifier + outcome (outcome stripped; market_id/specifier as
    strings), and the snapshot must be STRICTLY before kickoff — an
    entry at/after kickoff is an in-play price, and an entry with no
    timestamp cannot be placed on the timeline, so both are dropped.
    The pick's kickoff comes from kickoff_wat (verdicts) or the
    entry's own kickoff_utc; without it the entry cannot be placed
    and is dropped."""
    if not isinstance(pick, dict):
        return None
    event_id = pick.get("eventId")
    entries = prices_by_event.get(event_id) if isinstance(event_id, str) else None
    if not entries:
        return None
    want_market = str(pick.get("market_id") or "")
    want_spec = str(pick.get("specifier") or "")
    want_outcome = str(pick.get("outcome") or "").strip()
    kickoff = _parse_utc(kickoff_wat or pick.get("kickoff_wat")
                         or pick.get("kickoff_utc"))
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("market_id") or "") != want_market:
            continue
        if str(entry.get("specifier") or "") != want_spec:
            continue
        if str(entry.get("outcome") or "").strip() != want_outcome:
            continue
        seen = _parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        entry_kickoff = _parse_utc(entry.get("kickoff_utc")) or kickoff
        if seen is None or entry_kickoff is None or seen >= entry_kickoff:
            continue
        return entry
    return None


def _clv_for_pick(prices_by_event, pick, kickoff_wat=None):
    """(clv_log, reason): the pick's CLV from the closing prices, or
    (None, reason) when no usable close exists. Never raises."""
    entry = _match_closing_price(prices_by_event, pick, kickoff_wat)
    if entry is None:
        return None, "no closing price recorded for this pick"
    value = _clv_log(pick.get("odds"), entry.get("odds"))
    if value is None:
        return None, "odds missing or out of range (analysis or closing)"
    return value, None


# ---------------------------------------------------------------- grading


def grade_board(verdicts, scores=None, closing_prices=None, date=None):
    """Grade the LLM layer on one board. Pure function — reads its
    three inputs, changes nothing, returns the grading record dict
    (see the module docstring and design doc section 11 for the
    field list).

    verdicts: the board's verdict list (verdicts.json "verdicts").
    scores: the existing scoring output (scores.json dict) — results
      only; a pick with no grade row is ungraded.
    closing_prices: the existing closing prices (closing_prices.json
      dict) — both sides of the CLV delta.
    date: the board date ("2026-12-09"); taken from scores/verdicts
      when not given.
    """
    verdicts = [v for v in (verdicts or []) if isinstance(v, dict)]
    scores = scores if isinstance(scores, dict) else {}
    if date is None:
        date = scores.get("date")
    prices_by_event = _closing_map(closing_prices)

    # Results, by eventId, from the existing scoring.
    results = {}
    for pick in scores.get("picks") or []:
        if not isinstance(pick, dict):
            continue
        event_id = pick.get("eventId")
        if not isinstance(event_id, str):
            continue
        grade = pick.get("grade") if isinstance(pick.get("grade"), dict) else {}
        outcome = grade.get("outcome")
        clv = pick.get("clv") if isinstance(pick.get("clv"), dict) else {}
        results[event_id] = {
            "grade_outcome": outcome if outcome in ("W", "L", "P", "H") else None,
            "clv_log": _num(clv.get("clv_log")),
        }

    counts = {"short_listed": 0, "ran": 0, "taken_keep": 0,
              "taken_modify": 0, "declined": 0, "not_run": 0,
              "timed_out": 0, "unavailable": 0, "unusable": 0,
              "graded": 0, "ungraded": 0}
    taken_hits = {"n_graded": 0, "n_win": 0}
    declined_hits = {"n_graded": 0, "n_win": 0}
    taken_modify_hits = {"n_graded": 0, "n_win": 0}
    taken_keep_hits = {"n_graded": 0, "n_win": 0}
    edge_deltas = []
    clv_deltas = []
    n_clv_excluded = 0
    clv_cross_check_mismatches = 0
    rows = []

    for verdict in verdicts:
        record = verdict.get("llm_check")
        if not isinstance(record, dict):
            continue
        counts["short_listed"] += 1
        event_id = verdict.get("eventId")
        fixture = "%s v %s" % (verdict.get("home") or "?",
                               verdict.get("away") or "?")
        status = record.get("status")
        taken = record.get("taken")
        action = record.get("action")
        recommendation = record.get("recommendation")
        if status == "ran":
            counts["ran"] += 1
        elif status == "timed_out":
            counts["timed_out"] += 1
        elif status == "unavailable":
            counts["unavailable"] += 1
        elif status == "unusable":
            counts["unusable"] += 1
        else:
            # not_run and anything unexpected: the check did not run.
            counts["not_run"] += 1
        if status == "ran" and taken is True and action == "modified":
            cohort = "taken_modify"
            counts["taken_modify"] += 1
        elif status == "ran" and taken is True:
            cohort = "taken_keep"
            counts["taken_keep"] += 1
        elif status == "ran" and taken is False:
            cohort = "declined"
            counts["declined"] += 1
        else:
            cohort = "not_run"

        scored = results.get(event_id) if isinstance(event_id, str) else None
        grade_outcome = (scored or {}).get("grade_outcome")
        if grade_outcome is not None:
            counts["graded"] += 1
        else:
            counts["ungraded"] += 1
        if cohort in ("taken_modify", "taken_keep") and grade_outcome is not None:
            taken_hits["n_graded"] += 1
            if grade_outcome == "W":
                taken_hits["n_win"] += 1
        if cohort == "declined" and grade_outcome is not None:
            declined_hits["n_graded"] += 1
            if grade_outcome == "W":
                declined_hits["n_win"] += 1
        if cohort == "taken_modify" and grade_outcome is not None:
            taken_modify_hits["n_graded"] += 1
            if grade_outcome == "W":
                taken_modify_hits["n_win"] += 1
        if cohort == "taken_keep" and grade_outcome is not None:
            taken_keep_hits["n_graded"] += 1
            if grade_outcome == "W":
                taken_keep_hits["n_win"] += 1

        engine_pick = None
        shipped_pick = {
            "market": verdict.get("market"),
            "outcome": verdict.get("outcome"),
            "market_id": verdict.get("market_id"),
            "specifier": verdict.get("specifier"),
            "odds": _num(verdict.get("odds")),
            "value_edge": _num(verdict.get("value_edge")),
        }
        edge_delta = None
        shipped_clv = None
        engine_clv = None
        clv_delta = None
        clv_sources = {"shipped": None, "engine": None}
        if cohort == "taken_modify":
            changed = record.get("changed_from")
            if isinstance(changed, dict):
                engine_pick = {
                    "market": changed.get("market"),
                    "outcome": changed.get("outcome"),
                    "market_id": changed.get("market_id"),
                    "specifier": changed.get("specifier"),
                    "odds": _num(changed.get("odds")),
                    "value_edge": _num(changed.get("value_edge")),
                }
            else:
                engine_pick = None
            if (engine_pick is not None
                    and shipped_pick["value_edge"] is not None
                    and engine_pick["value_edge"] is not None):
                edge_delta = (shipped_pick["value_edge"]
                              - engine_pick["value_edge"])
                edge_deltas.append({
                    "eventId": event_id, "fixture": fixture,
                    "engine_edge": engine_pick["value_edge"],
                    "shipped_edge": shipped_pick["value_edge"],
                    "delta": edge_delta,
                })
            # CLV, both sides from the same closing prices.
            shipped_clv, _reason = _clv_for_pick(
                prices_by_event, verdict, verdict.get("kickoff_wat"))
            if shipped_clv is not None:
                clv_sources["shipped"] = "closing_prices"
            elif scored is not None and scored.get("clv_log") is not None:
                # No matching close entry, but the scoring recorded a
                # CLV for the shipped pick (e.g. a derived close) —
                # use it, and say so.
                shipped_clv = scored["clv_log"]
                clv_sources["shipped"] = "scores"
            if engine_pick is not None:
                engine_as_pick = dict(engine_pick)
                engine_as_pick["eventId"] = event_id
                engine_clv, _reason = _clv_for_pick(
                    prices_by_event, engine_as_pick,
                    verdict.get("kickoff_wat"))
                if engine_clv is not None:
                    clv_sources["engine"] = "closing_prices"
            if shipped_clv is not None and engine_clv is not None:
                clv_delta = shipped_clv - engine_clv
                clv_deltas.append({
                    "eventId": event_id, "fixture": fixture,
                    "engine_clv_log": engine_clv,
                    "shipped_clv_log": shipped_clv,
                    "delta": clv_delta,
                    "shipped_source": clv_sources["shipped"],
                    "engine_source": clv_sources["engine"],
                })
            else:
                n_clv_excluded += 1
            # Cross-check: where the scoring recorded a CLV for the
            # shipped pick AND we computed one, they must agree.
            if (scored is not None and scored.get("clv_log") is not None
                    and clv_sources["shipped"] == "closing_prices"
                    and shipped_clv is not None
                    and abs(shipped_clv - scored["clv_log"]) > 0.001):
                clv_cross_check_mismatches += 1

        rows.append({
            "eventId": event_id,
            "fixture": fixture,
            "status": status,
            "recommendation": recommendation,
            "taken": taken,
            "action": action,
            "cohort": cohort,
            "engine_pick": engine_pick,
            "shipped_pick": shipped_pick,
            "result": grade_outcome,
            "shipped_clv_log": shipped_clv,
            "engine_clv_log": engine_clv,
            "edge_delta": edge_delta,
            "clv_delta": clv_delta,
            "clv_sources": clv_sources,
        })

    def _hit_rate(bucket):
        if bucket["n_graded"] == 0:
            return None
        return round(bucket["n_win"] / bucket["n_graded"], 4)

    edge_mean = None
    if edge_deltas:
        edge_mean = round(
            sum(d["delta"] for d in edge_deltas) / len(edge_deltas), 4)
    clv_mean = None
    if clv_deltas:
        clv_mean = round(
            sum(d["delta"] for d in clv_deltas) / len(clv_deltas), 4)

    # Trust: BOTH deciding measures computable and positive. One
    # failing measure -> not trusted. Neither computable (and neither
    # failed) -> insufficient data: advisory stays, trust is not
    # assumed. Hit rate is reported above; it never decides trust.
    if counts["taken_modify"] == 0:
        trust_verdict = "insufficient_data"
        trust_reason = ("no modify was taken on this board, so there "
                        "is nothing to grade the LLM on")
    elif edge_mean is not None and edge_mean <= 0:
        trust_verdict = "not_trusted"
        trust_reason = ("mean calibrated-edge delta of taken modifies "
                        "is %.4f (not > 0)" % edge_mean)
    elif clv_mean is not None and clv_mean <= 0:
        trust_verdict = "not_trusted"
        trust_reason = ("mean CLV delta of taken modifies is %.4f "
                        "(not > 0)" % clv_mean)
    elif edge_mean is not None and clv_mean is not None:
        trust_verdict = "trusted"
        trust_reason = ("taken modifies beat the engine alone on both "
                        "deciding measures: mean edge delta %.4f, mean "
                        "CLV delta %.4f" % (edge_mean, clv_mean))
    else:
        missing = []
        if edge_mean is None:
            missing.append("calibrated edge")
        if clv_mean is None:
            missing.append("CLV")
        trust_verdict = "insufficient_data"
        trust_reason = ("a deciding measure could not be computed for "
                        "any taken modify: %s" % " and ".join(missing))

    return {
        "date": date,
        "generated_from": {
            "verdicts": "verdicts.json (llm_check records)",
            "scores": "scores.json (results + shipped CLV cross-check)",
            "closing_prices": "closing_prices.json (both sides of "
                              "the CLV delta)",
        },
        "counts": counts,
        "hit_rate": {
            "taken": dict(taken_hits,
                          hit_rate=_hit_rate(taken_hits)),
            "declined": dict(declined_hits,
                             hit_rate=_hit_rate(declined_hits)),
            "taken_modify": dict(taken_modify_hits,
                                 hit_rate=_hit_rate(taken_modify_hits)),
            "taken_keep": dict(taken_keep_hits,
                               hit_rate=_hit_rate(taken_keep_hits)),
        },
        "edge_delta": {
            "n": len(edge_deltas),
            "mean": edge_mean,
            "per_fixture": edge_deltas,
        },
        "clv_delta": {
            "n": len(clv_deltas),
            "mean": clv_mean,
            "n_excluded_no_close": n_clv_excluded,
            "cross_check_mismatches": clv_cross_check_mismatches,
            "per_fixture": clv_deltas,
        },
        "trust": {
            "verdict": trust_verdict,
            "reason": trust_reason,
            "promotion": "none — recommendations stay advisory; "
                         "promotion is a future decision, out of scope",
        },
        "rows": rows,
    }


# ---------------------------------------------------------------- record I/O


def load_grading_inputs(run_dir):
    """Read a run folder's verdicts.json, scores.json and
    closing_prices.json. Returns (verdicts, scores, closing_prices,
    date). Raises FileNotFoundError naming the missing file — the
    caller decides what that means (usually: grading cannot run
    before scoring)."""
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    scores_path = os.path.join(run_dir, "scores.json")
    closing_path = os.path.join(run_dir, "closing_prices.json")
    for path in (verdicts_path, scores_path, closing_path):
        if not os.path.exists(path):
            raise FileNotFoundError(path)
    with open(verdicts_path, encoding="utf-8") as fh:
        verdicts_doc = json.load(fh)
    with open(scores_path, encoding="utf-8") as fh:
        scores = json.load(fh)
    with open(closing_path, encoding="utf-8") as fh:
        closing_prices = json.load(fh)
    verdicts = (verdicts_doc.get("verdicts") if isinstance(verdicts_doc, dict)
                else verdicts_doc)
    date = scores.get("date") if isinstance(scores, dict) else None
    if date is None and isinstance(verdicts_doc, dict):
        date = verdicts_doc.get("date")
    if date is None:
        date = os.path.basename(os.path.abspath(run_dir))
    return verdicts, scores, closing_prices, date


def write_grading_record(record, run_dir):
    """Write llm_grading_<date>.json into the run folder. Returns the
    path written."""
    date = record.get("date") or "unknown"
    path = os.path.join(run_dir, "llm_grading_%s.json" % date)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return path


def main(argv):
    """CLI: python3 llm_grading.py <run_dir> — grade one board from
    its run folder and write llm_grading_<date>.json next to the
    inputs. Reads only; writes only the grading record."""
    if len(argv) != 2:
        print("usage: python3 llm_grading.py <run_dir>", file=sys.stderr)
        return 2
    run_dir = argv[1]
    try:
        verdicts, scores, closing_prices, date = load_grading_inputs(run_dir)
    except FileNotFoundError as exc:
        print("llm_grading: missing input: %s" % exc, file=sys.stderr)
        return 1
    record = grade_board(verdicts, scores, closing_prices, date=date)
    path = write_grading_record(record, run_dir)
    trust = record["trust"]
    print("llm_grading %s: short_listed=%d taken_modify=%d "
          "edge_mean=%s clv_mean=%s trust=%s (%s) -> %s"
          % (date, record["counts"]["short_listed"],
             record["counts"]["taken_modify"],
             record["edge_delta"]["mean"], record["clv_delta"]["mean"],
             trust["verdict"], trust["reason"], path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
