#!/usr/bin/env python3
"""Nightly settlement of every analysed fixture (D-24).

Every night, record — for EVERY analysed fixture, not only shipped picks —
the final score and the half-time score, the last pre-kickoff odds for every
scored candidate, and the model's numbers. That full record is the raw
material for recalibration and closing-line value.

WHAT THIS MODULE DOES
---------------------
Reads one run folder and writes one unified settlement record,
``settlement.json``: one entry per fixture in ``events.json`` (the analysed
universe), each carrying:

  * final score (``score_ft``) and half-time score (``score_ht``), with the
    result source (gismo / BetExplorer) and whether BetExplorer confirmed it;
  * every scored candidate — the picked market, plus the scoreline-derivable
    candidates (1X2, Over/Under 2.5, BTTS) — with the odds taken, the last
    pre-kickoff odds, CLV where measurable, the model's numbers, the grade
    and the profit in units;
  * the verdict's evaluated-families model numbers, so a fixture's full
    analysis is in the record even when only one market shipped;
  * a status: ``settled`` / ``pending`` (no result yet) / ``disputed``
    (the two sources disagree — held ungraded) / ``no_verdict`` (acquired
    but no verdict recorded — a defect, never silently skipped).

WHAT IT DOES NOT DO
-------------------
  * It never fetches. Results come from ``results.json`` (written by
    ``results_fetch.py``); closing prices come from ``closing_prices.json``
    and the ``closing_odds/<date>.jsonl`` capture (the D-14 sweep owns the
    capture — this module only consumes it).
  * It never invents a result. A fixture with no result is ``pending``:
    its model numbers and closing odds are still recorded, the grade
    stays ``no_result``, and a later run upgrades the row when the
    result arrives. A disputed fixture is held ungraded — no outcome is
    guessed from either source.
  * It never downgrades a settled row. Re-runs merge first-write-wins:
    a settled row keeps its first-settled values; a pending row upgrades
    when a result arrives; closing odds merge in when the sweep lands
    them later.
  * It never touches the ORACLE settlement file (``oracle_settlement.json``,
    1,717 rows Oct–Dec). That file's historical backfill is D-11's work;
    this module writes the GOAT AI nightly record going forward.
  * It never books, never picks, never changes the board.

GRADING
-------
Grading reuses the tested paths, never a re-implementation:
``scoring.score_board`` (picks + CLV, CLV computed before the result),
``learning.build_rows`` (candidate rows for fixtures with results) and
``scoring.build_outcome_rows`` (scoreline-derivable candidates). A market
with no grading rule raises ``NoGradingRuleError`` (D-12) — the run fails
loudly instead of going silently ungradeable.

CLOSING ODDS
------------
A pick's close comes from ``clv.match_closing_price`` (the same matcher
``scoring.py`` uses: eventId + market_id + specifier + outcome, latest
snapshot strictly before kickoff). A derivable candidate's close is
matched by market name + outcome against the same sweep rows, under the
same pre-kickoff rule — an entry without a timestamp, or at/after
kickoff, is dropped, never assumed. A candidate with no close is counted
(``candidates_missing_closing``) instead of hidden.

USAGE
-----
    python3 nightly_settlement.py --run-dir <run folder> --date <YYYY-MM-DD> [--write]

Without --write this is a DRY RUN: it prints the summary and writes
nothing. With --write it writes (or upserts) settlement.json in the run
folder. Exit 0 = written; exit 2 = nothing to settle (no events.json or
an empty event list — the honest guard, not a failure); exit 1 = hard
error (unreadable inputs, or a ruleless market failing loudly per D-12).

SCHEDULING (D-24)
-----------------
Nightly step in the 23:59 nightly-scorecard cron, after ``scoring.py
--write``; re-run in the 01:00 pipeline cron's step 5 (against
yesterday's run folder, after ``learning.py``) so pending rows complete
once results are final.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import clv as clv_mod
import fixture_stream
import closing_odds as co_mod  # noqa: F401  (kept for the closing-odds lineage)
import learning
import oracle_clv as oclv_mod
import scoring

SETTLED_GRADES = ("W", "L", "P", "V", "U")

#: Derivable candidate -> (closing market name, closing outcome) spellings
#: accepted in the sweep rows. Matched on normalised (lower, collapsed)
#: strings; anything else is missing, never guessed.
DERIVABLE_CLOSING = {
    "1x2_home": ("1x2", "home"),
    "1x2_draw": ("1x2", "draw"),
    "1x2_away": ("1x2", "away"),
    "over_2.5": ("over/under", "over 2.5"),
    "under_2.5": ("over/under", "under 2.5"),
    "btts_yes": ("both teams to score", "yes"),
    "btts_no": ("both teams to score", "no"),
}
#: Market-name aliases the sweep uses for the same market.
#: SportyBet's display names: BTTS is sold as "GG/NG", not
#: "Both Teams To Score" (verified on the 9 Dec sweep rows: 102 of
#: 129 events carry a plain "GG/NG" market with Yes/No outcomes).
MARKET_ALIASES = {
    "1x2": ("1x2", "1 x 2", "match result"),
    "over/under": ("over/under", "over-under", "total goals", "totals"),
    "both teams to score": ("both teams to score", "btts", "gg/ng"),
}
#: Outcome spellings accepted for a derivable candidate's closing row.
OUTCOME_ALIASES = {
    "home": ("home", "1", "home win"),
    "draw": ("draw", "x", "tie"),
    "away": ("away", "2", "away win"),
    "over 2.5": ("over 2.5", "over 2,5", "over 2.5 goals"),
    "under 2.5": ("under 2.5", "under 2,5", "under 2.5 goals"),
    "yes": ("yes", "y", "gg"),
    "no": ("no", "n", "ng"),
}


def _norm(s):
    return " ".join(str(s or "").strip().lower().split())


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        try:
            number = float(v)
        except OverflowError:
            return None
    elif isinstance(v, str):
        try:
            number = float(v.strip())
        except ValueError:
            return None
    else:
        return None
    return number if number == number and abs(number) != float("inf") \
        and abs(number) <= 1e12 else None


def _load_json(path):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def _event_list(doc):
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        return doc.get("events") or doc.get("fixtures") or []
    return []


def _verdict_list(doc):
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        return doc.get("verdicts") or doc.get("selections") or []
    return []


def _pick_keys(verdicts):
    """Exact (eventId, market_id, specifier, outcome) of every pick."""
    keys = set()
    for v in verdicts or []:
        if v.get("verdict") != "SELECTION":
            continue
        keys.add((str(v.get("eventId") or ""),
                  str(v.get("market_id") or ""),
                  str(v.get("specifier") or ""),
                  str(v.get("outcome") or "").strip()))
    return keys


def _slim_event(ev, pick_keys):
    """Scalar identity fields plus only the picked opening-odds rows.

    events.json carries the full market inventory per fixture (740 MB
    on 19 Dec 2026); whole-loading it OOM-killed the nightly run
    (exit 137). Settlement reads identity fields and, via
    learning._opening_odds, the picked market/outcome price only.
    """
    slim = {k: v for k, v in ev.items()
            if not isinstance(v, (dict, list))}
    eid = str(ev.get("eventId") or "")
    wanted = {(mid, outcome) for (e, mid, _spec, outcome) in pick_keys
              if e == eid}
    if wanted:
        markets = []
        for m in ((ev.get("odds") or {}).get("markets") or []):
            if not isinstance(m, dict):
                continue
            outs = {o: price for o, price in (m.get("outcomes") or {}).items()
                    if (str(m.get("id") or ""), str(o).strip()) in wanted}
            if outs:
                markets.append({"id": m.get("id"), "outcomes": outs})
        if markets:
            slim["odds"] = {"markets": markets}
    return slim


def load_events(run_dir, verdicts=None):
    """Stream events.json one fixture at a time, slimmed (see above).

    A legacy wrapper object ({"events": [...]}) falls back to a whole
    load; the acquire-written top-level array always streams.
    """
    path = os.path.join(run_dir, "events.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        head = f.read(4096)
    pick_keys = _pick_keys(verdicts)
    if head.lstrip().startswith("{"):
        return [_slim_event(ev, pick_keys)
                for ev in _event_list(_load_json(path))
                if isinstance(ev, dict)]
    return [_slim_event(ev, pick_keys)
            for ev in fixture_stream.iter_json_array(path)
            if isinstance(ev, dict)]


def _closing_entry_wanted(entry, eid, pick_keys, verdict_eids):
    if (eid, str(entry.get("market_id") or ""),
            str(entry.get("specifier") or ""),
            str(entry.get("outcome") or "").strip()) in pick_keys:
        return True
    if eid not in verdict_eids:
        return False
    market, outcome = _norm(entry.get("market")), _norm(entry.get("outcome"))
    for want_market, want_outcome in DERIVABLE_CLOSING.values():
        if (market in MARKET_ALIASES.get(want_market, (want_market,))
                and outcome in OUTCOME_ALIASES.get(want_outcome,
                                                   (want_outcome,))):
            return True
    return False


def load_closing_prices(run_dir, verdicts=None):
    """Stream closing_prices.json, keeping only rows settlement reads.

    The file holds every market of every fixture (119 MB on 19 Dec
    2026); settlement reads pick-exact rows (CLV) and derivable-alias
    rows only. Entries are decoded one event at a time from the
    "prices" object; order within an event is preserved, so
    match_closing_price first-match behaviour is unchanged.
    """
    path = os.path.join(run_dir, "closing_prices.json")
    if not os.path.exists(path):
        return {}
    pick_keys = _pick_keys(verdicts)
    verdict_eids = {str(v.get("eventId") or "") for v in verdicts or []}
    dec = json.JSONDecoder()
    out = {}
    with open(path, encoding="utf-8") as f:
        buf = f.read(1 << 20)
        idx = buf.find('"prices"')
        if idx < 0:
            return {}
        brace = buf.find("{", idx)
        if brace < 0:
            return {}
        buf, pos, eof = buf[brace + 1:], 0, False

        def fill():
            nonlocal buf, pos, eof
            chunk = f.read(1 << 20)
            if not chunk:
                eof = True
                return False
            buf, pos = buf[pos:] + chunk, 0
            return True

        def decode():
            nonlocal pos
            while True:
                try:
                    value, end = dec.raw_decode(buf, pos)
                    pos = end
                    return value
                except ValueError:
                    if eof or not fill():
                        raise

        while True:
            while pos < len(buf) and buf[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(buf):
                if eof or not fill():
                    break
                continue
            if buf[pos] == "}":
                break
            eid = decode()
            while pos < len(buf) and buf[pos] in " \t\r\n:":
                pos += 1
            if pos >= len(buf) and not fill():
                break
            entries = decode()
            if isinstance(entries, dict):
                entries = [entries]
            if isinstance(entries, list):
                kept = [e for e in entries if isinstance(e, dict)
                        and _closing_entry_wanted(
                            e, str(eid), pick_keys, verdict_eids)]
                if kept:
                    out[str(eid)] = kept
            if pos > (1 << 20):
                buf, pos = buf[pos:], 0
    return out


def load_closing_rows(run_dir, date, verdicts=None):
    """Stream closing_odds/<date>.jsonl, keeping pick-exact rows only.

    202 MB on 19 Dec 2026; latest_closing is only ever queried for a
    pick's exact (eventId, market_id, specifier, outcome).
    """
    path = os.path.join(run_dir, "closing_odds", f"{date}.jsonl")
    if not os.path.exists(path):
        return []
    pick_keys = _pick_keys(verdicts)
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if (str(r.get("eventId") or ""),
                    str(r.get("market_id") or ""),
                    str(r.get("specifier") or ""),
                    str(r.get("outcome") or "").strip()) in pick_keys:
                rows.append(r)
    return rows


def load_verdicts(run_dir):
    return _verdict_list(_load_json(os.path.join(run_dir, "verdicts.json")))


def load_results(run_dir):
    """(results_by_id, disputed_by_id) from results.json.

    A results fixture row carries home_score / away_score / ht_home /
    ht_away / source / confirmed_by. Disputed entries are keyed by
    eventId; each carries the two disagreeing scores (never resolved
    here — held ungraded).
    """
    doc = _load_json(os.path.join(run_dir, "results.json")) or {}
    fixtures = doc.get("fixtures") or []
    by_id = {}
    for r in fixtures:
        eid = str(r.get("eventId") or "")
        if eid:
            by_id[eid] = r
    disputed = {}
    header = doc.get("header") or {}
    for d in header.get("disputed") or []:
        if isinstance(d, dict):
            eid = str(d.get("eventId") or d.get("event_id") or "")
            if eid:
                disputed[eid] = d
        elif d:
            disputed[str(d)] = {"eventId": str(d)}
    return by_id, disputed


def load_slips(run_dir):
    """{slip name: slip} for slip membership, or None.

    slips.json is {"slips": [...]}; each slip carries "legs" with
    eventId. Anything else is ignored (shipped=False), never guessed.
    """
    doc = _load_json(os.path.join(run_dir, "slips.json"))
    if not isinstance(doc, dict):
        return None
    slips = doc.get("slips")
    if isinstance(slips, dict):
        return slips
    if isinstance(slips, list):
        out = {}
        for i, s in enumerate(slips):
            if isinstance(s, dict):
                out[str(s.get("name") or s.get("kind") or s.get("label")
                        or f"slip_{i}")] = s
        return out or None
    codes = doc.get("codes")
    if isinstance(codes, list):
        out = {}
        for i, s in enumerate(codes):
            if isinstance(s, dict):
                out[str(s.get("kind") or s.get("label") or f"slip_{i}")] = s
        return out or None
    return None


def _closing_rows_for_event(closing_prices, event_id):
    entries = closing_prices.get(event_id) if isinstance(closing_prices, dict) else None
    if entries is None:
        return []
    if isinstance(entries, dict):
        return [entries]
    return list(entries) if isinstance(entries, list) else []


def _parse_utc(value):
    try:
        return oclv_mod.parse_utc(value)
    except Exception:
        return None


def closing_for_derivable(candidate, closing_prices, event_id, kickoff):
    """Closing row for a scoreline-derivable candidate, or (None, reason).

    Matches by market name + outcome against the sweep rows for the
    event, under the same pre-kickoff rule as clv.match_closing_price:
    the entry must carry a timestamp strictly before kickoff. Latest
    pre-kickoff entry wins. Nothing is assumed and nothing is guessed.
    """
    want = DERIVABLE_CLOSING.get(candidate)
    if want is None:
        return None, f"no closing mapping for derivable candidate {candidate}"
    want_market, want_outcome = want
    market_ok = MARKET_ALIASES.get(want_market, (want_market,))
    outcome_ok = OUTCOME_ALIASES.get(want_outcome, (want_outcome,))
    if kickoff is None:
        return None, "no kickoff on the timeline — closing price cannot be placed pre-kickoff"
    best = None
    best_seen = None
    for entry in _closing_rows_for_event(closing_prices, event_id):
        if _norm(entry.get("market")) not in market_ok:
            continue
        if _norm(entry.get("outcome")) not in outcome_ok:
            continue
        odds = _num(entry.get("odds"))
        if odds is None or odds <= 1.0:
            continue
        seen = _parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        if seen is None or seen >= kickoff:
            continue
        if best_seen is None or seen > best_seen:
            best, best_seen = entry, seen
    if best is None:
        return None, "no pre-kickoff closing row for this candidate in the sweep"
    return best, None


def _model_from_learn_row(r):
    return {
        "p_raw": r.get("p_raw"),
        "p_cal": r.get("p_cal"),
        "fair": r.get("fair"),
        "ev": r.get("ev"),
        "confidence": None,
        "combined_score": r.get("combined_score"),
        "value_edge": None,
        "odds": r.get("odds"),
        "odds_open": r.get("odds_open"),
    }


def _model_from_score_row(r):
    return {
        "p_raw": (_num(r.get("raw_prob")) / 100.0) if r.get("raw_prob") is not None else None,
        "p_cal": (_num(r.get("confidence")) / 100.0) if r.get("confidence") is not None else None,
        "fair": (1.0 / float(r["odds"])) if r.get("odds") else None,
        "ev": _num(r.get("raw_edge")),
        "confidence": _num(r.get("confidence")),
        "combined_score": _num(r.get("combined_score")),
        "value_edge": None,
        "odds": _num(r.get("odds")),
        "odds_open": None,
    }


def _verdict_for(verdicts, market=None, market_family=None,
                 outcome=None, specifier=None):
    """The verdict a pick row came from, matched by exact leg.

    Market, specifier and outcome must all match when supplied.
    There is no first verdict fallback, because that could attach
    another selection Arbiter stamp and decision cohort to a
    settled candidate. No exact match returns None and the cohort
    is recorded as unknown.
    """
    if not isinstance(market, str) or not market.strip():
        return None
    if not isinstance(outcome, str) or not outcome.strip():
        return None
    if not isinstance(specifier, str):
        return None
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        if v.get("market") != market:
            continue
        if market_family is not None and v.get("market_family") != market_family:
            continue
        if not isinstance(v.get("specifier"), str) \
                or v["specifier"] != specifier:
            continue
        if v.get("outcome") != outcome:
            continue
        return v
    return None


def _arbiter_stamp_fields(verdict):
    """One coherent sanitised judge group from an Arbiter stamp.

    The shared Arbiter core validator decides coherence, so
    settlement, census, report, and producer can never disagree
    about which cohort a stamp belongs to. An incoherent group
    carries no cohort and counts as unknown in metrics.
    """
    stamp = verdict.get("arbiter") if isinstance(verdict, dict) else None
    if not isinstance(stamp, dict):
        stamp = {}
    try:
        import arbiter_core
    except ImportError:
        from files import arbiter_core
    safe = arbiter_core.sanitise_judge_labels(stamp)
    cohort = arbiter_core.coherent_judge_cohort(stamp)
    return {
        "decision_cohort": cohort,
        "judge_route": safe["judge_route"],
        "judge_route_attempted": safe["judge_route_attempted"],
        "judge_provider": safe["judge_provider"],
        "judge_model": safe["judge_model"],
        "intended_judge_model": safe["intended_judge_model"],
        "judge_degraded": safe["judge_degraded"],
        "judge_error_kind": safe["judge_error_kind"],
        "judge_fallback_cause": safe["judge_fallback_cause"],
        "judge_triggers": safe["judge_triggers"],
        "model_fact_check_ran": safe["model_fact_check_ran"],
        "judge_model_attempted": safe["judge_model_attempted"],
        "judge_model_response_received":
            safe["judge_model_response_received"],
        "judge_model_decided": safe["judge_model_decided"],
        "agreement_audit_due": safe["agreement_audit_due"],
        "agreement": arbiter_core.agreement_fact(stamp),
        "agreement_case": arbiter_core.agreement_fact(stamp),
        "strong_agreement": stamp.get("strong_agreement") is True
        if isinstance(stamp, dict) else False,
    }

def decision_cohort_metrics(fixtures):
    try:
        return _decision_cohort_metrics(fixtures)
    except Exception:
        return _decision_cohort_metrics([])


def _decision_cohort_metrics(fixtures):
    """Settled calibration, hit rate and closing-line value by cohort.

    Only the selected market candidate carries an Arbiter decision
    cohort. Wins and losses form the hit denominator. Pushes are
    counted separately. Claimed probability comes from the settled
    candidate model record. Closing-line value uses odds taken
    divided by closing odds minus one, with coverage named.
    """
    cohorts = {}
    for fixture in fixtures or []:
        if not isinstance(fixture, dict):
            continue
        candidates = fixture.get("candidates")
        if not isinstance(candidates, (list, tuple)):
            continue
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if candidate.get("candidate") != "selected_market":
                continue
            try:
                import arbiter_core
            except ImportError:
                from files import arbiter_core
            cohort = arbiter_core.coherent_judge_cohort(
                candidate) or "unknown"
            row = cohorts.setdefault(cohort, {
                "fixtures": 0, "settled": 0, "wins": 0, "losses": 0,
                "pushes": 0, "hit_rate": None,
                "mean_claimed_probability": None,
                "calibration_gap": None, "brier_score": None,
                "closing_line_value": None,
                "closing_odds_coverage": None,
                "_claims": [], "_claimed_wins": 0,
                "_brier": [], "_clv": []})
            row["fixtures"] += 1
            grade = candidate.get("grade")
            if grade in SETTLED_GRADES:
                row["settled"] += 1
            if grade in ("W", "V"):
                row["wins"] += 1
            elif grade in ("L", "U"):
                row["losses"] += 1
            elif grade == "P":
                row["pushes"] += 1
            model = candidate.get("model")
            if not isinstance(model, dict):
                model = {}
            claim = model.get("p_cal")
            if claim is None and model.get("confidence") is not None:
                claim = _num(model.get("confidence"))
                claim = claim / 100.0 if claim is not None else None
            if grade in ("W", "V", "L", "U") and isinstance(
                    claim, (int, float)) and not isinstance(claim, bool) \
                    and 0 <= claim <= 1:
                outcome = 1.0 if grade in ("W", "V") else 0.0
                row["_claims"].append(float(claim))
                row["_claimed_wins"] += int(outcome)
                row["_brier"].append((float(claim) - outcome) ** 2)
            taken = _num(candidate.get("odds_taken"))
            closing = _num(candidate.get("closing_odds"))
            # Closing-line value belongs to settled fixtures
            # only, pushes included. An unsettled candidate with
            # closing odds is not a scored result yet.
            if grade in SETTLED_GRADES and taken and closing \
                    and taken > 1 and closing > 1:
                row["_clv"].append(taken / closing - 1.0)
    for row in cohorts.values():
        decided = row["wins"] + row["losses"]
        row["hit_rate"] = (round(row["wins"] / decided, 6)
                           if decided else None)
        if row["_claims"]:
            mean_claim = sum(row["_claims"]) / len(row["_claims"])
            row["mean_claimed_probability"] = round(mean_claim, 6)
            claimed_hit_rate = (
                row["_claimed_wins"] / len(row["_claims"]))
            row["calibration_hit_rate"] = round(claimed_hit_rate, 6)
            row["calibration_denominator"] = len(row["_claims"])
            row["calibration_gap"] = round(
                mean_claim - claimed_hit_rate, 6)
            row["brier_score"] = round(
                sum(row["_brier"]) / len(row["_brier"]), 6)
        if row["_clv"]:
            row["closing_line_value"] = round(
                sum(row["_clv"]) / len(row["_clv"]), 6)
        row["closing_odds_coverage"] = (
            round(len(row["_clv"]) / row["settled"], 6)
            if row["settled"] else None)
        row["closing_odds_count"] = len(row["_clv"])
        row["claimed_probability_count"] = len(row["_claims"])
        row.setdefault("calibration_hit_rate", None)
        row.setdefault("calibration_denominator", 0)
        del row["_claims"], row["_claimed_wins"], row["_brier"], row["_clv"]
    return dict(sorted(cohorts.items()))


def _candidate_from_learn_row(r, verdicts=None):
    """One settlement candidate from a learning.build_rows pick row."""
    clv = r.get("clv")
    model = _model_from_learn_row(r)
    verdict = _verdict_for(
        verdicts, market=r.get("market"),
        market_family=r.get("family"), outcome=r.get("outcome_name"),
        specifier=r.get("specifier"))
    if verdict is not None:
        model["value_edge"] = _num(verdict.get("value_edge"))
    return {
        "candidate": "selected_market",
        "picked": True,
        "market": verdict.get("market") if verdict is not None else r.get("market_type"),
        "market_family": r.get("family"),
        "outcome": verdict.get("outcome") if verdict is not None else None,
        "odds_taken": r.get("odds"),
        "odds_open": r.get("odds_open"),
        "closing_odds": r.get("closing_odds"),
        "closing_seen_at": r.get("closing_seen_at"),
        "closing_source": r.get("closing_source"),
        "closing_missing_reason": None if r.get("closing_odds") is not None
        else "no pre-kickoff closing row for this pick in the sweep",
        "clv": clv,
        "clv_log": r.get("clv_log"),
        "model": model,
        "grade": _grade_letter(r.get("outcome")),
        "profit_units": None,
        "unsettleable_reason": r.get("unsettleable_reason"),
        "pivoted": bool(r.get("pivoted")),
        "thin_data": bool(r.get("thin_data")),
        "slip_kinds": list(r.get("slip_kinds") or []),
        **_arbiter_stamp_fields(verdict),
    }


def _grade_letter(outcome):
    """learning.build_rows outcome (1/0/None) -> grade letter."""
    if outcome == 1:
        return "W"
    if outcome == 0:
        return "L"
    return None


def _candidate_from_score_row(r, verdicts=None, events_by_id=None):
    """One settlement candidate from a score_board row (pending picks).

    Used for fixtures with no result yet: the grade stays no_result,
    but CLV is already measurable (CLV is computed before the result).
    """
    clv_row = r.get("clv") or {}
    closing_odds = clv_row.get("closing_odds") if clv_row.get("clv") == "available" else None
    model = _model_from_score_row(r)
    verdict = _verdict_for(verdicts, market=r.get("market"),
                           market_family=r.get("market_family"),
                           outcome=r.get("outcome"),
                           specifier=r.get("specifier"))
    if verdict is not None:
        model["value_edge"] = _num(verdict.get("value_edge"))
        model["odds_open"] = learning._opening_odds(events_by_id or {}, verdict)
    return {
        "candidate": "selected_market",
        "picked": True,
        "market": r.get("market"),
        "market_family": r.get("market_family"),
        "outcome": r.get("outcome"),
        "odds_taken": _num(r.get("odds")),
        "odds_open": model["odds_open"],
        "closing_odds": closing_odds,
        "closing_seen_at": clv_row.get("closing_retrieved_at"),
        "closing_source": clv_row.get("reference"),
        "closing_missing_reason": None if closing_odds is not None
        else "no pre-kickoff closing row for this pick in the sweep",
        "clv": clv_row.get("clv_linear") if clv_row.get("clv") == "available" else None,
        "clv_log": clv_row.get("clv_log") if clv_row.get("clv") == "available" else None,
        "model": model,
        "grade": None,
        "profit_units": None,
        "unsettleable_reason": (r.get("grade") or {}).get("reason"),
        "pivoted": bool(r.get("pivoted")),
        "thin_data": bool(r.get("thin_data")),
        "slip_kinds": [],
        **_arbiter_stamp_fields(verdict),
    }


def _derivable_for_pick(verdicts):
    """Derivable-candidate keys a pick already covers (avoid double-count).

    A 1X2 Home pick IS the 1x2_home derivable; a totals Over 2.5 pick
    IS over_2.5; a BTTS Yes pick IS btts_yes. Any other family has no
    derivable twin.
    """
    mapping = {
        ("1x2", "home"): "1x2_home",
        ("1x2", "draw"): "1x2_draw",
        ("1x2", "away"): "1x2_away",
        ("totals", "over 2.5"): "over_2.5",
        ("totals", "under 2.5"): "under_2.5",
        ("btts", "yes"): "btts_yes",
        ("btts", "no"): "btts_no",
    }
    out = set()
    for v in verdicts or []:
        if v.get("verdict") != "SELECTION":
            continue
        key = mapping.get((_norm(v.get("market_family")),
                           _norm(v.get("outcome"))))
        if key:
            out.add(key)
    return out


def _synth_derivable(candidate, closing_prices, event_id, kickoff):
    """A derivable candidate for a fixture with no result yet.

    The scoreline is unknown so the grade stays None, but the last
    pre-kickoff odds are already knowable — record them now so the
    23:59 settlement is complete for every fixture, and let the 01:00
    re-run grade the row once the result arrives (the merge keys on
    the candidate name, so the upgrade replaces this row, never
    duplicates it).
    """
    closing, missing = closing_for_derivable(
        candidate, closing_prices, event_id, kickoff)
    return {
        "candidate": candidate,
        "picked": False,
        "market": candidate,
        "market_family": "candidate",
        "outcome": candidate,
        "odds_taken": None,
        "odds_open": None,
        "closing_odds": _num(closing.get("odds")) if closing else None,
        "closing_seen_at": closing.get("retrieved_at") or closing.get("seen_at") if closing else None,
        "closing_source": closing.get("source") if closing else None,
        "closing_missing_reason": missing,
        "clv": None,
        "clv_log": None,
        "model": None,
        "grade": None,
        "profit_units": None,
        "unsettleable_reason": "no result yet — candidate not gradeable",
        "pivoted": False,
        "thin_data": None,
        "slip_kinds": [],
    }


def _candidate_from_outcome_row(oc, closing_prices, event_id, kickoff):
    """One settlement candidate from a build_outcome_rows derivable row."""
    cand = oc.get("candidate")
    closing = None
    missing = None
    if cand in DERIVABLE_CLOSING:
        closing, missing = closing_for_derivable(cand, closing_prices, event_id, kickoff)
    elif cand not in ("selected_market", "no_bet"):
        missing = f"no closing mapping for derivable candidate {cand}"
    grade = oc.get("grade")
    return {
        "candidate": cand,
        "picked": False,
        "market": oc.get("market"),
        "market_family": oc.get("market_family"),
        "outcome": oc.get("outcome"),
        "odds_taken": None,
        "odds_open": None,
        "closing_odds": _num(closing.get("odds")) if closing else None,
        "closing_seen_at": closing.get("retrieved_at") or closing.get("seen_at") if closing else None,
        "closing_source": closing.get("source") if closing else None,
        "closing_missing_reason": missing,
        "clv": None,
        "clv_log": None,
        "model": None,
        "grade": grade if grade in ("W", "L") else None,
        "profit_units": oc.get("profit_units"),
        "unsettleable_reason": None if grade in ("W", "L") else "no result yet — candidate not gradeable",
        "pivoted": False,
        "thin_data": None,
        "slip_kinds": [],
    }


def build_settlement(run_dir, date):
    """Build the settlement dict for one run folder. Pure (no writes).

    Raises NoGradingRuleError (from grading, via score_board) for a
    market with no grading rule — loud, per D-12 — instead of going
    silently ungradeable.
    """
    verdicts = load_verdicts(run_dir)
    events = load_events(run_dir, verdicts)
    if not events:
        return None
    results_by_id, disputed = load_results(run_dir)
    closing_prices = load_closing_prices(run_dir, verdicts)
    closing_rows = load_closing_rows(run_dir, date, verdicts)
    slips = load_slips(run_dir)
    events_by_id = {}
    for ev in events:
        eid = str(ev.get("eventId") or "")
        if eid:
            events_by_id[eid] = ev
    verdicts_by_id = {}
    for v in verdicts:
        eid = str(v.get("eventId") or "")
        if eid:
            verdicts_by_id.setdefault(eid, []).append(v)

    # Grade via the tested paths (never a re-implementation).
    pick_rows, _ = scoring.score_board(
        verdicts, results_by_id, closing_prices, closing_rows=closing_rows)
    learn_rows, _ = learning.build_rows(
        verdicts, results_by_id, date, closing_prices=closing_prices,
        closing_rows=closing_rows, events_by_id=events_by_id, slips=slips)
    outcome_rows = scoring.build_outcome_rows(verdicts, results_by_id)

    learn_by_event = {}
    for r in learn_rows:
        learn_by_event.setdefault(str(r.get("eventId") or ""), []).append(r)
    score_by_event = {}
    for r in pick_rows:
        score_by_event.setdefault(str(r.get("eventId") or ""), []).append(r)
    outcome_by_event = {}
    for oc in outcome_rows:
        outcome_by_event.setdefault(str(oc.get("eventId") or ""), []).append(oc)

    fixtures = []
    for ev in events:
        eid = str(ev.get("eventId") or "")
        home = ev.get("home") or ""
        away = ev.get("away") or ""
        vs = verdicts_by_id.get(eid, [])
        result = results_by_id.get(eid)
        is_disputed = eid in disputed
        kickoff = _parse_utc(ev.get("kickoffUtc") or ev.get("kickoff_utc")
                             or (vs[0].get("kickoff_wat") if vs else None))
        if is_disputed:
            status = "disputed"
        elif not vs:
            status = "no_verdict"
        elif result is None:
            status = "pending"
        else:
            status = "settled"

        candidates = []
        if result is not None:
            # Fixtures with a result: candidate rows from learning (picks
            # with model numbers + closing + CLV) and outcome rows
            # (derivable candidates, closing attached by name-match).
            for r in learn_by_event.get(eid, []):
                if r.get("type_key") == "no_bet":
                    candidates.append({
                        "candidate": "no_bet",
                        "picked": False,
                        "market": None,
                        "market_family": None,
                        "outcome": None,
                        "odds_taken": None,
                        "odds_open": None,
                        "closing_odds": None,
                        "closing_seen_at": None,
                        "closing_source": None,
                        "closing_missing_reason": "no-bet fixture — no market to close",
                        "clv": None,
                        "clv_log": None,
                        "model": None,
                        "grade": None,
                        "profit_units": None,
                        "unsettleable_reason": r.get("unsettleable_reason"),
                        "pivoted": False,
                        "thin_data": bool(r.get("thin_data")),
                        "slip_kinds": [],
                    })
                elif r.get("is_pick"):
                    candidates.append(_candidate_from_learn_row(
                        r, verdicts=verdicts_by_id.get(eid, [])))
            for oc in outcome_by_event.get(eid, []):
                if oc.get("picked") or oc.get("candidate") in ("selected_market", "no_bet"):
                    continue
                candidates.append(_candidate_from_outcome_row(
                    oc, closing_prices, eid, kickoff))
        else:
            # No result yet (pending) or held (disputed): the pick still
            # carries its model numbers and its CLV — CLV is computed
            # before the result — and derivable candidates carry their
            # closing price. Nothing is graded on a guess.
            for r in score_by_event.get(eid, []):
                candidates.append(_candidate_from_score_row(
                    r, verdicts=verdicts_by_id.get(eid, []),
                    events_by_id=events_by_id))
            for oc in outcome_by_event.get(eid, []):
                if oc.get("picked") or oc.get("candidate") in ("selected_market", "no_bet"):
                    continue
                cand = _candidate_from_outcome_row(oc, closing_prices, eid, kickoff)
                cand["grade"] = None
                cand["unsettleable_reason"] = "no result yet — candidate not gradeable"
                candidates.append(cand)
            # Derivable candidates do not exist yet for a fixture with
            # no result (build_outcome_rows only emits them once the
            # scoreline is known). Synthesise them — but only for a
            # fixture that was analysed into a verdict; a no-verdict
            # fixture has no scored candidates, so it stays empty.
            # The 01:00 re-run grades them once the result arrives.
            if vs:
                present = {c.get("candidate") for c in candidates}
                covered = _derivable_for_pick(vs)
                for key in DERIVABLE_CLOSING:
                    if key in present or key in covered:
                        continue
                    candidates.append(_synth_derivable(
                        key, closing_prices, eid, kickoff))
            for v in vs:
                if v.get("verdict") != "SELECTION":
                    candidates.append({
                        "candidate": "no_bet",
                        "picked": False,
                        "market": None,
                        "market_family": None,
                        "outcome": None,
                        "odds_taken": None,
                        "odds_open": None,
                        "closing_odds": None,
                        "closing_seen_at": None,
                        "closing_source": None,
                        "closing_missing_reason": "no-bet fixture — no market to close",
                        "clv": None,
                        "clv_log": None,
                        "model": None,
                        "grade": None,
                        "profit_units": None,
                        "unsettleable_reason": v.get("no_bet_reason") or v.get("decision_reason"),
                        "pivoted": False,
                        "thin_data": bool(v.get("thin_data")),
                        "slip_kinds": [],
                    })

        evaluated = None
        for v in vs:
            if isinstance(v.get("evaluated_families"), dict):
                evaluated = v.get("evaluated_families")
                break
        fixtures.append({
            "eventId": eid,
            "fixture": f"{home} v {away}".strip(" v") or eid,
            "home": home,
            "away": away,
            "league": ev.get("league") or (vs[0].get("league") if vs else None),
            "level": ev.get("level") or (vs[0].get("level") if vs else None),
            "kickoffUtc": ev.get("kickoffUtc") or ev.get("kickoff_utc")
            or (vs[0].get("kickoff_wat") if vs else None),
            "status": status,
            "score_ft": (f"{result['home_score']}-{result['away_score']}"
                         if result is not None else None),
            "score_ht": (f"{result['ht_home']}-{result['ht_away']}"
                         if result is not None and result.get("ht_home") is not None
                         and result.get("ht_away") is not None else None),
            "result_source": result.get("source") if result else None,
            "confirmed_by": result.get("confirmed_by") if result else None,
            "disputed": disputed.get(eid) if is_disputed else None,
            "shipped": any(c.get("slip_kinds") for c in candidates),
            "no_bet_reason": next(
                (v.get("no_bet_reason") or v.get("decision_reason")
                 for v in vs if v.get("verdict") != "SELECTION"), None),
            "evaluated_families": evaluated,
            "candidates": candidates,
        })

    summary = {
        "date": date,
        "fixtures_total": len(fixtures),
        "fixtures_settled": sum(1 for f in fixtures if f["status"] == "settled"),
        "fixtures_pending": sum(1 for f in fixtures if f["status"] == "pending"),
        "fixtures_disputed": sum(1 for f in fixtures if f["status"] == "disputed"),
        "fixtures_no_verdict": sum(1 for f in fixtures if f["status"] == "no_verdict"),
        "candidates_total": sum(len(f["candidates"]) for f in fixtures),
        "candidates_settled": sum(
            1 for f in fixtures for c in f["candidates"]
            if c.get("grade") in SETTLED_GRADES),
        "candidates_with_closing": sum(
            1 for f in fixtures for c in f["candidates"]
            if c.get("closing_odds") is not None),
        "candidates_missing_closing": sum(
            1 for f in fixtures for c in f["candidates"]
            if c.get("closing_odds") is None
            and c.get("candidate") != "no_bet"),
        "decision_cohort_metrics": decision_cohort_metrics(fixtures),
    }
    return {
        "date": date,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generator": "nightly_settlement.py (D-24)",
        "fixtures": fixtures,
        "summary": summary,
    }


_JUDGE_GROUP = (
    "decision_cohort", "judge_route", "judge_route_attempted",
    "judge_provider", "judge_model", "intended_judge_model",
    "judge_degraded",
    "judge_error_kind", "judge_fallback_cause", "judge_triggers",
    "model_fact_check_ran", "judge_model_attempted",
    "judge_model_response_received", "judge_model_decided",
    "agreement_audit_due", "agreement", "agreement_case",
    "strong_agreement")


def _sanitised_judge_group(row):
    try:
        return _sanitised_judge_group_inner(row)
    except Exception:
        return {}


def _sanitised_judge_group_inner(row):
    # Validate the whole row before extracting the group, so
    # nested conflicting identity or a conflicting intended
    # model outside the listed group keys cannot be stripped
    # away and then claimed as a complete judge group.
    try:
        import arbiter_core
    except ImportError:
        from files import arbiter_core
    stamp = {key: row.get(key) for key in _JUDGE_GROUP}
    fields = _arbiter_stamp_fields({"arbiter": stamp})
    if arbiter_core.coherent_judge_cohort(row) is None:
        fields["decision_cohort"] = None
    return fields


def _judge_group_complete(fields):
    """Complete means coherent under the shared validator.

    The Kimi route names and the exact intended Kimi model are
    accepted, a no trigger group must carry the full fast path
    shape, and an incoherent group loses to a coherent group in
    both merge orders.
    """
    try:
        import arbiter_core
    except ImportError:
        from files import arbiter_core
    return arbiter_core.coherent_judge_cohort(fields) is not None

def _fill_judge_group(merged, other):
    """Copy the judge stamp as one atomic sanitised group.

    An invalid or incomplete kept group is treated as missing.
    The other group moves whole only when it is valid and
    complete, so no mixed or unknown judge group remains.
    """
    if not any(key in merged for key in _JUDGE_GROUP) \
            and not any(key in other for key in _JUDGE_GROUP):
        return merged
    def strip_identity_evidence(value, top=True, depth=0,
                                budget=None):
        # Strip only identity declarations under the shared
        # collector semantics. The bare nested probability
        # model field and other legitimate candidate fields
        # survive, so calibration data is never deleted. A
        # retained string naming DeepSeek outside the judge
        # group is conflicting identity evidence and goes too,
        # so merge order cannot change whole row truth.
        try:
            import arbiter_core
        except ImportError:
            from files import arbiter_core
        import re as _re
        if budget is None:
            budget = [1000]
        budget[0] -= 1
        if depth > 12 or budget[0] < 0:
            return "[truncated]"
        if isinstance(value, dict):
            out = {}
            try:
                entries = list(value.items())
            except Exception:
                return "[truncated]"
            for key, item in entries:
                normalised = arbiter_core._normalised_identity_key(
                    key)
                if top and key in _JUDGE_GROUP:
                    out[key] = item
                    continue
                if normalised in ("metadata", "meta", "identity",
                                  "upstream"):
                    continue
                if arbiter_core.is_deepseek_text(key):
                    continue
                if isinstance(item, str) and \
                        arbiter_core.is_deepseek_text(item):
                    continue
                if isinstance(item, (bytes, bytearray)) and \
                        arbiter_core.is_deepseek_text(
                            bytes(item).decode("utf-8", "ignore")):
                    continue
                if normalised in ("provider", "route", "model"):
                    if isinstance(item, str):
                        continue
                elif arbiter_core.identity_key_kind(
                        normalised, item) is not None:
                    continue
                out[key] = strip_identity_evidence(
                    item, top=False, depth=depth + 1,
                    budget=budget)
            return out
        if isinstance(value, (list, tuple, set, frozenset)):
            try:
                items = list(value)
            except Exception:
                return "[truncated]"
            return [strip_identity_evidence(
                        item, top=False, depth=depth + 1,
                        budget=budget)
                    for item in items
                    if not (isinstance(item, str)
                            and arbiter_core.is_deepseek_text(
                                item))
                    and not (isinstance(
                        item, (bytes, bytearray))
                        and arbiter_core.is_deepseek_text(
                            bytes(item).decode(
                                "utf-8", "ignore")))]
        return value
    kept = _sanitised_judge_group(merged)
    if _judge_group_complete(kept):
        merged = strip_identity_evidence(merged)
        for key in _JUDGE_GROUP:
            merged[key] = kept.get(key)
        return merged
    incoming = _sanitised_judge_group(other)
    chosen = incoming if _judge_group_complete(incoming) else kept
    if _judge_group_complete(chosen):
        merged = strip_identity_evidence(merged)
    for key in _JUDGE_GROUP:
        merged[key] = chosen.get(key)
    return merged


def _merge_candidate(old, new):
    try:
        return _merge_candidate_inner(old, new)
    except Exception:
        return {"decision_cohort": None}


def _merge_candidate_inner(old, new):
    """Merge one candidate across runs. Settled never downgrades.

    Prefer the row with a grade; prefer the row with closing odds;
    otherwise keep the first-written row.
    """
    if old is None:
        return new
    if new is None:
        return old
    old_graded = old.get("grade") in SETTLED_GRADES
    new_graded = new.get("grade") in SETTLED_GRADES
    if new_graded and not old_graded:
        merged = dict(new)
        # Keep the first-seen closing price if the new row lost it.
        if merged.get("closing_odds") is None and old.get("closing_odds") is not None:
            for k in ("closing_odds", "closing_seen_at", "closing_source",
                      "clv", "clv_log"):
                merged[k] = old.get(k)
            merged["closing_missing_reason"] = None
        return _fill_judge_group(merged, old)
    if old_graded and not new_graded:
        merged = dict(old)
        if merged.get("closing_odds") is None and new.get("closing_odds") is not None:
            for k in ("closing_odds", "closing_seen_at", "closing_source",
                      "clv", "clv_log"):
                merged[k] = new.get(k)
            merged["closing_missing_reason"] = None
        return _fill_judge_group(merged, new)
    # Both graded or both ungraded: keep the first-written row, merging
    # in closing odds the first row lacked.
    merged = dict(old)
    if merged.get("closing_odds") is None and new.get("closing_odds") is not None:
        for k in ("closing_odds", "closing_seen_at", "closing_source",
                  "clv", "clv_log"):
            merged[k] = new.get(k)
        merged["closing_missing_reason"] = None
    merged = _fill_judge_group(merged, new)
    if merged.get("grade") is None and new.get("grade") in SETTLED_GRADES:
        merged["grade"] = new.get("grade")
        merged["profit_units"] = new.get("profit_units")
        merged["unsettleable_reason"] = new.get("unsettleable_reason")
    return merged


def _merge_fixture(old, new):
    """Merge one fixture across runs. Settled never downgrades to pending."""
    if old is None:
        return new
    if new is None:
        return old
    old_settled = old.get("status") == "settled"
    new_settled = new.get("status") == "settled"
    if old_settled and not new_settled:
        merged = dict(old)
    elif new_settled and not old_settled:
        merged = dict(new)
    else:
        # Both settled or both unsettled: keep the first-written row,
        # merging candidates (closing odds land later than results).
        merged = dict(old)
        if merged.get("score_ft") is None and new.get("score_ft") is not None:
            for k in ("score_ft", "score_ht", "result_source", "confirmed_by"):
                merged[k] = new.get(k)
            merged["status"] = new.get("status")
    old_c = {c.get("candidate"): c for c in old.get("candidates") or []}
    new_c = {c.get("candidate"): c for c in new.get("candidates") or []}
    merged_c = []
    for key in list(old_c.keys()) + [k for k in new_c if k not in old_c]:
        merged_c.append(_merge_candidate(old_c.get(key), new_c.get(key)))
    merged["candidates"] = merged_c
    if merged.get("evaluated_families") is None:
        merged["evaluated_families"] = new.get("evaluated_families")
    if merged.get("shipped") is False:
        merged["shipped"] = bool(new.get("shipped"))
    return merged


def merge_settlement(existing, new):
    """Merge a fresh settlement into an existing one (first-write-wins).

    ``existing`` may be None (first write). Returns the merged dict.
    """
    if not existing:
        return new
    old_by_id = {f.get("eventId"): f for f in existing.get("fixtures") or []}
    merged_fixtures = []
    seen = set()
    for f in new.get("fixtures") or []:
        eid = f.get("eventId")
        merged_fixtures.append(_merge_fixture(old_by_id.get(eid), f))
        seen.add(eid)
    for eid, f in old_by_id.items():
        if eid not in seen:
            merged_fixtures.append(f)
    out = dict(new)
    out["fixtures"] = merged_fixtures
    out["first_generated_at"] = existing.get("first_generated_at") or existing.get("generated_at")
    out["summary"] = _summarise(merged_fixtures, new.get("date"))
    return out


def _summarise(fixtures, date):
    return {
        "date": date,
        "fixtures_total": len(fixtures),
        "fixtures_settled": sum(1 for f in fixtures if f["status"] == "settled"),
        "fixtures_pending": sum(1 for f in fixtures if f["status"] == "pending"),
        "fixtures_disputed": sum(1 for f in fixtures if f["status"] == "disputed"),
        "fixtures_no_verdict": sum(1 for f in fixtures if f["status"] == "no_verdict"),
        "candidates_total": sum(len(f["candidates"]) for f in fixtures),
        "candidates_settled": sum(
            1 for f in fixtures for c in f["candidates"]
            if c.get("grade") in SETTLED_GRADES),
        "candidates_with_closing": sum(
            1 for f in fixtures for c in f["candidates"]
            if c.get("closing_odds") is not None),
        "candidates_missing_closing": sum(
            1 for f in fixtures for c in f["candidates"]
            if c.get("closing_odds") is None
            and c.get("candidate") != "no_bet"),
        "decision_cohort_metrics": decision_cohort_metrics(fixtures),
    }


def _atomic_write_json(path, data):
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".settlement-", dir=directory)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise



def settle_paired_feed(run_dir, date):
    """Fail-open nightly paired harm settlement (P0-6, record-only).

    Same settle_run morning scoring runs as the final pass; nightly
    settles every paired leg whose result is final so a HARM crossing
    flags the same day, leaving the rest pending (counted). Partial
    then final is idempotent by (date, category, slot). Never raises,
    never changes the nightly exit code, never flips the kill switch
    (human-only). Returns the summary dict or None on failure.
    """
    try:
        import paired_settlement
        summary = paired_settlement.settle_run(run_dir, date)
    except Exception as exc:  # noqa: BLE001 record-only
        print("paired harm settlement FAILED (%r); settlement.json "
              "unaffected, morning scoring retries" % (exc,))
        return None
    if not summary.get("enabled"):
        print("paired harm settlement: disabled "
              "(GOAT_PAIRED_SETTLEMENT=0)")
        return summary
    print("paired harm settlement: %d settled, %d still pending, "
          "cumulative live paired n=%d, harm %s (INSUFFICIENT below "
          "30 live units is expected; reconstructed rows stay "
          "labelled and excluded)"
          % (summary["settled_today"], summary["still_pending"],
             summary["cumulative_paired"], summary["harm_status"]))
    if summary.get("harm_flag_path"):
        print("HARM FLAG (same day): %s -- surface to Peter tonight; "
              "kill switch flip is human-only, never flip it here"
              % summary["harm_flag_path"])
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Nightly settlement of every analysed fixture (D-24).")
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--date", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--write", action="store_true",
                    help="actually write settlement.json (default is dry-run)")
    args = ap.parse_args(argv)
    run_dir = args.run_dir or os.environ.get("GOAT_RUN_DIR") or os.getcwd()
    date = args.date or os.path.basename(os.path.normpath(run_dir))
    out_path = args.out or os.path.join(run_dir, "settlement.json")

    settlement = build_settlement(run_dir, date)
    if settlement is None:
        print("settlement: nothing to settle — no events.json or empty event list")
        return 2
    s = settlement["summary"]
    print(f"settlement: {s['fixtures_total']} fixtures "
          f"({s['fixtures_settled']} settled, {s['fixtures_pending']} pending, "
          f"{s['fixtures_disputed']} disputed, {s['fixtures_no_verdict']} no verdict), "
          f"{s['candidates_total']} candidates "
          f"({s['candidates_settled']} settled, "
          f"{s['candidates_with_closing']} with closing, "
          f"{s['candidates_missing_closing']} missing closing)")
    if not args.write:
        print("settlement: dry run — nothing written (pass --write)")
        return 0
    existing = None
    if os.path.exists(out_path):
        try:
            with open(out_path) as f:
                existing = json.load(f)
        except (OSError, ValueError):
            existing = None
    merged = merge_settlement(existing, settlement)
    _atomic_write_json(out_path, merged)
    print(f"settlement: wrote {out_path} "
          f"({merged['summary']['fixtures_total']} fixtures)")
    settle_paired_feed(run_dir, date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
