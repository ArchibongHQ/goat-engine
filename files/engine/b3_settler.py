"""B3 shadow settler + explicit closing prob (14 Dec 2026).

Explicit-prob interface (adapter slice): a closing-feed entry may
carry `explicit: {outcome: {closing_odds, closing_implied_prob,
method, ...}}` computed by the adapter via the engine margin-
removal path. Overlapping families (double_chance, goal_bounds,
excluded_goals) REQUIRE it — without it the prob is a listed miss,
never partition-de-vigged here (that roughly halves DC fair prob
and fakes CLV). An invalid explicit entry is likewise a miss with
NO devig fallback. Partition families keep legacy devig when no
explicit entry is present.

Fills settlement.blocked + settlement.shipped on b3_shadow/2 rows:
result (win/loss/refund) graded from the final score, closing_odds and
closing_implied_prob de-vigged from the FULL closing outcome set of
that market (never 100/odds — that is the vigged price and would
poison CLV).

Join keys:
  result  : event_id -> final score; leg graded by family/outcome/specifier
  closing : (event_id, leg.market_id, leg.specifier, leg.outcome)
Duplicate/idempotency key (writer's): (event_id, target.market_id,
target.specifier, target.outcome). Re-running on a settled file is a
no-op; a conflicting re-grade never rewrites a settled half.

Fail-open: a bad row, missing feed entry or ungradeable leg leaves that
half pending and is listed in the report; other rows still settle.
Schema /1 rows are skipped untouched and never counted.
Record-only: decides nothing, books nothing.
"""
import json
import math
import os
import re
import tempfile

SCHEMA = "b3_shadow/2"
RESULTS = ("win", "loss", "refund")
OVERLAP_METHODS = {
    "double_chance": "double_chance_overlap_sum_div_2",
    "goal_bounds": "goal_bounds_exact_partition",
    "excluded_goals": "excluded_sum_div_k_minus_1",
}
PARTITION_FAMILIES = {"draw_no_bet", "1x2", "match_winner",
                      "full_time_result", "totals", "over_under",
                      "goals_over_under", "team_totals", "corners",
                      "btts", "both_teams_to_score", "both_halves",
                      "asian_handicap", "handicap"}


def _norm_spec(spec):
    return str(spec or "").strip()


def leg_key(event_id, leg):
    return (str(event_id), str((leg or {}).get("market_id") or ""),
            _norm_spec((leg or {}).get("specifier")),
            str((leg or {}).get("outcome") or "").strip())


def dupe_key(row):
    return leg_key(row.get("event_id"), row.get("target"))


def devig_prob_points(outcome_odds, outcome):
    """De-vigged probability (points, 0-100) for `outcome` from the full
    closing outcome set {outcome: odds}. None when the set cannot
    de-vig: fewer than 2 outcomes, outcome absent, or any odds <= 1.
    Never falls back to 100/odds."""
    if not isinstance(outcome_odds, dict) or len(outcome_odds) < 2:
        return None
    if outcome not in outcome_odds:
        return None
    raw = {}
    for name, odds in outcome_odds.items():
        try:
            odds = float(odds)
        except (TypeError, ValueError):
            return None
        if odds <= 1.0:
            return None
        raw[name] = 1.0 / odds
    total = sum(raw.values())
    if total <= 0:
        return None
    return round(raw[outcome] / total * 100.0, 4)


def _line(leg):
    """Numeric line from specifier (total=2.5 / hcp=-1.5) or outcome text."""
    spec = _norm_spec(leg.get("specifier"))
    m = re.search(r"=\s*([+-]?\d+(?:\.\d+)?)", spec)
    if m:
        return float(m.group(1))
    m = re.search(r"([+-]?\d+(?:\.\d+)?)\s*$",
                  str(leg.get("outcome") or "").strip())
    return float(m.group(1)) if m else None


def grade_leg(leg, home_goals, away_goals):
    """win/loss/refund for one leg from the final score, or None when
    the family/outcome is not gradeable here (caller leaves pending
    and flags — never invent a result). Quarter-line AH is None:
    half-win/half-loss is not in the win/loss/refund enum."""
    if not isinstance(leg, dict):
        return None
    fam = str(leg.get("family") or "").strip().lower()
    out = str(leg.get("outcome") or "").strip().lower()
    hg, ag = int(home_goals), int(away_goals)
    home_side = out in ("home", "1") or out.startswith("home ")
    away_side = out in ("away", "2") or out.startswith("away ")

    if fam == "draw_no_bet":
        if hg == ag:
            return "refund" if (home_side or away_side) else None
        if home_side:
            return "win" if hg > ag else "loss"
        if away_side:
            return "win" if ag > hg else "loss"
        return None
    if fam == "double_chance":
        if out in ("1x", "home or draw", "home/draw"):
            return "win" if hg >= ag else "loss"
        if out in ("x2", "draw or away", "draw/away"):
            return "win" if ag >= hg else "loss"
        if out in ("12", "home or away", "home/away"):
            return "win" if hg != ag else "loss"
        return None
    if fam in ("1x2", "match_winner", "full_time_result"):
        if home_side:
            return "win" if hg > ag else "loss"
        if away_side:
            return "win" if ag > hg else "loss"
        if out in ("draw", "x"):
            return "win" if hg == ag else "loss"
        return None
    if fam in ("totals", "over_under", "goals_over_under"):
        line = _line(leg)
        if line is None:
            return None
        total = hg + ag
        if total == line:
            return "refund"
        if out.startswith("over"):
            return "win" if total > line else "loss"
        if out.startswith("under"):
            return "win" if total < line else "loss"
        return None
    if fam in ("btts", "both_teams_to_score"):
        both = hg > 0 and ag > 0
        if out == "yes":
            return "win" if both else "loss"
        if out == "no":
            return "win" if not both else "loss"
        return None
    if fam in ("asian_handicap", "handicap"):
        line = _line(leg)
        if line is None or not (home_side or away_side):
            return None
        if abs(line * 4 - round(line * 4)) > 1e-9 or \
                round(abs(line) * 4) % 2 == 1:
            return None  # quarter line: half result, not in enum
        diff = (hg - ag + line) if home_side else (ag - hg + line)
        if diff == 0:
            return "refund"
        return "win" if diff > 0 else "loss"
    return None


def _closing_index(closing_feed):
    """{(event_id, market_id, specifier): {outcomes, explicit}} from
    feed {event_id: [{market_id, specifier, outcomes, explicit?}]}."""
    index = {}
    for event_id, markets in (closing_feed or {}).items():
        for market in markets or []:
            key = (str(event_id), str(market.get("market_id") or ""),
                   _norm_spec(market.get("specifier")))
            index[key] = {"outcomes": dict(market.get("outcomes") or {}),
                          "explicit": dict(market.get("explicit") or {})}
    return index


def _explicit_prob(leg, outcome, odds, explicit, report, event_id, half):
    """Validate an adapter explicit entry. Returns prob points or
    None (listed miss). Method must match the leg family exactly;
    odds must match the block; prob finite in (0, 100). Fair above
    raw 100/odds is accepted but listed suspect (underround book
    or adapter error — the checker flags it too)."""
    fam = str((leg or {}).get("family") or "").strip().lower()
    fam = {"dc": "double_chance", "dnb": "draw_no_bet",
           "excluded": "excluded_goals",
           "ah": "asian_handicap"}.get(fam, fam)
    expected = OVERLAP_METHODS.get(fam) or \
        ("partition" if fam in PARTITION_FAMILIES else None)
    prob = explicit.get("closing_implied_prob")
    if prob is None:
        return None  # adapter already listed the reason
    def invalid(why):
        report["explicit_invalid"].append(
            {"event_id": event_id, "half": half, "reason": why,
             "method": explicit.get("method"), "family": fam})
        return None
    if expected is None or explicit.get("method") != expected:
        return invalid("method_family_mismatch")
    try:
        prob = float(prob)
        exp_odds = float(explicit.get("closing_odds"))
    except (TypeError, ValueError):
        return invalid("non_numeric_explicit")
    if not math.isfinite(prob) or not 0.0 < prob < 100.0:
        return invalid("prob_out_of_range")
    if abs(exp_odds - float(odds)) > 1e-9:
        return invalid("closing_odds_mismatch")
    if prob > 100.0 / float(odds) + 1e-4:
        report["closing_suspects"].append(
            {"event_id": event_id, "half": half,
             "closing_implied_prob": prob,
             "raw": round(100.0 / float(odds), 4)})
    report["explicit_used"] += 1
    return round(prob, 4)


def settle_rows(rows, results_feed, closing_feed, settled_at):
    """Settle /2 rows in place-copy. Returns (rows, report).
    results_feed: {event_id: {status: finished|void|postponed|...,
    home_goals, away_goals}}. Void => refund both halves.
    Anything not finished/void stays pending."""
    closing = _closing_index(closing_feed)
    report = {"settled": 0, "already_settled": 0, "pending": [],
              "skipped_not_v2": 0, "dupes": [], "conflicts": [],
              "ungradeable": [], "closing_missing": [], "errors": [],
              "explicit_used": 0, "explicit_invalid": [],
              "closing_suspects": []}
    seen = set()
    out_rows = []
    for row in rows:
        try:
            out_rows.append(_settle_one(row, results_feed or {}, closing,
                                        settled_at, seen, report))
        except Exception as exc:  # fail-open per row
            report["errors"].append(
                {"event_id": (row or {}).get("event_id"),
                 "error": "%s: %s" % (type(exc).__name__, exc)})
            out_rows.append(row)
    return out_rows, report


def _settle_one(row, results_feed, closing, settled_at, seen, report):
    row = json.loads(json.dumps(row))  # deep copy; input untouched
    if row.get("schema") != SCHEMA:
        report["skipped_not_v2"] += 1
        return row
    key = dupe_key(row)
    if key in seen:
        report["dupes"].append(key)
        return row  # duplicate: never settled/counted twice
    seen.add(key)

    settlement = row.setdefault("settlement", {})
    halves = {}
    for name in ("blocked", "shipped"):
        half = settlement.get(name)
        if not isinstance(half, dict):
            half = {"result": None, "closing_odds": None,
                    "closing_implied_prob": None}
            settlement[name] = half
        halves[name] = half
    legs = {"blocked": row.get("target"), "shipped": row.get("shipped")}

    if all(halves[n].get("result") in RESULTS for n in halves) and \
            settlement.get("status") == "settled":
        # Idempotent re-run: verify, never rewrite. A re-grade that
        # disagrees is a conflict to surface, not a silent edit.
        feed = results_feed.get(str(row.get("event_id"))) or {}
        if feed.get("status") == "finished":
            for name in halves:
                again = grade_leg(legs[name], feed.get("home_goals"),
                                  feed.get("away_goals"))
                if again and again != halves[name]["result"]:
                    report["conflicts"].append(
                        {"event_id": row.get("event_id"), "half": name,
                         "settled": halves[name]["result"],
                         "regraded": again})
        report["already_settled"] += 1
        return row

    feed = results_feed.get(str(row.get("event_id"))) or {}
    status = feed.get("status")
    if status not in ("finished", "void"):
        report["pending"].append(row.get("event_id"))
        return row

    if status == "finished":
        settlement["home_goals"] = feed.get("home_goals")
        settlement["away_goals"] = feed.get("away_goals")

    complete = True
    for name in ("blocked", "shipped"):
        half, leg = halves[name], legs[name]
        if half.get("result") not in RESULTS:
            if status == "void":
                half["result"] = "refund"
            else:
                result = grade_leg(leg, feed.get("home_goals"),
                                   feed.get("away_goals"))
                if result is None:
                    complete = False
                    report["ungradeable"].append(
                        {"event_id": row.get("event_id"), "half": name,
                         "family": (leg or {}).get("family"),
                         "outcome": (leg or {}).get("outcome")})
                else:
                    half["result"] = result
        # Closing: exact join on event_id + market_id/specifier/outcome.
        ckey = leg_key(row.get("event_id"), leg)
        block = closing.get(ckey[:3]) or {}
        outcomes = block.get("outcomes") or {}
        outcome = ckey[3]
        miss_reason = "no_closing_block_or_outcome"
        if outcome in outcomes:
            odds = float(outcomes[outcome])
            if half.get("closing_odds") is None:
                half["closing_odds"] = odds
            elif float(half["closing_odds"]) != odds:
                report["conflicts"].append(
                    {"event_id": row.get("event_id"), "half": name,
                     "settled_closing_odds": half["closing_odds"],
                     "feed_closing_odds": odds})
            if half.get("closing_implied_prob") is None:
                explicit = (block.get("explicit") or {}).get(outcome)
                fam = str((leg or {}).get("family") or "").strip().lower()
                fam = {"dc": "double_chance",
                       "excluded": "excluded_goals"}.get(fam, fam)
                if isinstance(explicit, dict):
                    half["closing_implied_prob"] = _explicit_prob(
                        leg, outcome, odds, explicit, report,
                        row.get("event_id"), name)
                    miss_reason = explicit.get("reason") or \
                        "explicit_invalid_or_none"
                elif fam in OVERLAP_METHODS:
                    # NEVER partition-de-vig an overlapping market:
                    # fake CLV. Explicit adapter prob or listed miss.
                    miss_reason = "explicit_required_overlap"
                else:
                    half["closing_implied_prob"] = devig_prob_points(
                        outcomes, outcome)
                    miss_reason = "partition_devig_failed"
        if half.get("closing_odds") is None or \
                half.get("closing_implied_prob") is None:
            # CLV coverage miss: listed, never backfilled from 100/odds.
            report["closing_missing"].append(
                {"event_id": row.get("event_id"), "half": name,
                 "reason": miss_reason})

    if complete and all(halves[n].get("result") in RESULTS
                         for n in halves):
        settlement["status"] = "settled"
        settlement["settled_at"] = settled_at
        report["settled"] += 1
    else:
        settlement["status"] = "pending"
        report["pending"].append(row.get("event_id"))
    return row


def settle_file(path, results_feed, closing_feed, settled_at):
    """Settle a b3_shadow_<date>.jsonl in place, atomically
    (tmp + rename, header preserved). /1 file: untouched, reported."""
    with open(path) as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    if not lines:
        return {"settled": 0, "errors": [{"error": "empty file"}]}
    header, rows = lines[0], lines[1:]
    if header.get("schema") != SCHEMA:
        return {"settled": 0, "skipped_not_v2": len(rows),
                "note": "header schema %r is not %s; file untouched, "
                        "rows never counted" % (header.get("schema"),
                                                SCHEMA)}
    rows, report = settle_rows(rows, results_feed, closing_feed,
                               settled_at)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps(header) + "\n")
            for row in rows:
                fh.write(json.dumps(row) + "\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return report
