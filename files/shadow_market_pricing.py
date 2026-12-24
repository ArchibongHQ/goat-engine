"""Shadow pricing and proof accumulation for shadow market families.

Peter directive: every offered market is considered, and a market
that is not selectable is named with its stage reason. Shadow
families (exact goals, odd or even, winning margin, which team to
score, combos, corners, shots on target) are priced here from the
same score grid and half tensor the story selector already builds,
recorded as shadow rows, settled from the half-time and full-time
score, and judged only against their pre-registered promotion bar
in promotion_bars.json. A shadow row is never selectable, never
enters a slip and is never booked. Promotion is never automatic:
the evaluation returns an owner decision requirement.

Exact variant semantics are the point. Home Team Exact Goals is
priced on the home margin of the full-time grid, 1st Half Exact
Goals on the first-half grid, HT Home Total Odd/Even on first-half
home goals. Pricing every exact variant on the full-time total,
as the old family-only grid predicate did, prices the wrong
market. Where the needed basis is absent (no half grid, no joint
half tensor, corners negative-binomial rates, shots partial
basis) the row is recorded unpriced with the named reason. No
probability is invented and no independence is assumed between
the full-time result and a half market: that joint price needs
the half tensor.

Record-only families are not priced here at all. Consecutive
goals needs a goal-sequence model, Winning Method needs an
overtime and penalties model, player props need a player model,
timing needs a timing model, early-up markets are path
dependent, correct score is signal only and half-time/full-time
has no half-joint proof basis. Those reasons live in
market_register and are published by all_markets_audit.
"""
import json
import math
import random
import re
import sys

from market_register import (classify_market, effective_market_name,
                             is_under_direction)
import promotion_bars

__all__ = ["build_shadow_rows", "settle_shadow_rows",
           "promotion_evaluation", "priceability",
           "FAMILY_BAR_IDS", "SHADOW_FAMILIES"]

SHADOW_FAMILIES = ("exact_goals", "odd_even", "winning_margin",
                   "which_team_to_score", "combos", "corners",
                   "shots_on_target")

FAMILY_BAR_IDS = {
    "exact_goals": "exact-goals",
    "odd_even": "odd-even",
    "winning_margin": "winning-margin",
    "which_team_to_score": "which-team-to-score",
    "combos": "combos",
    "shots_on_target": "shots-on-target",
    "corners": "corners-nb",
}


def _period(name):
    lname = (name or "").lower()
    if "1st half" in lname or lname.startswith("ht "):
        return "h1"
    if "2nd half" in lname:
        return "h2"
    return "ft"


def _quantity_kind(name):
    lname = (name or "").lower()
    if "home" in lname and "away" not in lname:
        return "home"
    if "away" in lname and "home" not in lname:
        return "away"
    return "total"


def _quantity(kind, home, away):
    if kind == "home":
        return home
    if kind == "away":
        return away
    return home + away


def _range_wins(outcome, value):
    """Exact or range outcome against one goal count, or None."""
    label = (outcome or "").strip().lower()
    if label == "no goal":
        return value == 0
    match = re.fullmatch(r"(\d+)-(\d+)", label)
    if match:
        return int(match.group(1)) <= value <= int(match.group(2))
    match = re.fullmatch(r"(\d+)\+", label)
    if match:
        return value >= int(match.group(1))
    if re.fullmatch(r"\d+", label):
        return value == int(label)
    return None


def _result_wins(token, home, away):
    token = (token or "").strip().lower()
    if token == "home":
        return home > away
    if token == "draw":
        return home == away
    if token == "away":
        return home < away
    if token in ("home/draw", "1x"):
        return home >= away
    if token in ("draw/away", "x2"):
        return home <= away
    if token in ("home/away", "12"):
        return home != away
    return None


def _gg_wins(token, home, away):
    token = (token or "").strip().lower()
    if token in ("yes", "gg"):
        return home > 0 and away > 0
    if token in ("no", "ng"):
        return home == 0 or away == 0
    return None


def _smart_combo_wins(outcome, home, away):
    """Pre-canned joint outcome text, for example
    "Home / Over 1.5 / GG". Every token must parse; one unknown
    token means the semantics are not proven and nothing prices.
    """
    tokens = [t.strip() for t in (outcome or "").split("/")]
    if not tokens or any(not t for t in tokens):
        return None
    wins = True
    for token in tokens:
        low = token.lower()
        result = _result_wins(low, home, away)
        if result is not None:
            wins = wins and result
            continue
        gg = _gg_wins(low, home, away)
        if gg is not None:
            wins = wins and gg
            continue
        match = re.fullmatch(r"(over|under)\s+(\d+(?:\.\d+)?)", low)
        if match:
            line = float(match.group(2))
            total = home + away
            wins = wins and (total > line if match.group(1) == "over"
                             else total < line)
            continue
        return None
    return wins


def _period_scores(period, ht_home, ht_away, ft_home, ft_away):
    if period == "h1":
        return ht_home, ht_away
    if period == "h2":
        if None in (ht_home, ht_away, ft_home, ft_away):
            return None, None
        return ft_home - ht_home, ft_away - ht_away
    return ft_home, ft_away


def _wins(name, family, outcome, ht_home, ht_away, ft_home, ft_away):
    """True, False or None (semantics not proven or score absent)
    for one shadow outcome at one realised score."""
    lname = (name or "").lower()
    label = (outcome or "").strip().lower()
    if family in ("exact_goals", "odd_even"):
        home, away = _period_scores(
            _period(name), ht_home, ht_away, ft_home, ft_away)
        if home is None:
            return None
        value = _quantity(_quantity_kind(name), home, away)
        if family == "exact_goals":
            return _range_wins(outcome, value)
        if label == "odd":
            return value % 2 == 1
        if label == "even":
            return value % 2 == 0
        return None
    if family == "winning_margin":
        if None in (ft_home, ft_away):
            return None
        if label == "draw":
            return ft_home == ft_away
        match = re.fullmatch(r"(home|away) by (\d+)(\+)?", label)
        if not match:
            return None
        margin = (ft_home - ft_away if match.group(1) == "home"
                  else ft_away - ft_home)
        return margin >= int(match.group(2)) if match.group(3) \
            else margin == int(match.group(2))
    if family == "which_team_to_score":
        if None in (ft_home, ft_away):
            return None
        return {"none": ft_home == 0 and ft_away == 0,
                "only home": ft_home > 0 and ft_away == 0,
                "only away": ft_away > 0 and ft_home == 0,
                "both teams": ft_home > 0 and ft_away > 0}.get(label)
    if family == "combos":
        if "smart combo" in lname:
            if None in (ft_home, ft_away):
                return None
            return _smart_combo_wins(outcome, ft_home, ft_away)
        parts = [p.strip() for p in (outcome or "").split("&")]
        if len(parts) != 2:
            return None
        if "both teams score" in lname:
            # Full-time double chance joint with one half BTTS.
            if None in (ht_home, ht_away, ft_home, ft_away):
                return None
            period = "h1" if "1st half" in lname else "h2"
            home, away = _period_scores(
                period, ht_home, ht_away, ft_home, ft_away)
            result = _result_wins(parts[0], ft_home, ft_away)
            gg = _gg_wins(parts[1], home, away)
            if result is None or gg is None:
                return None
            return result and gg
        home, away = _period_scores(
            _period(name), ht_home, ht_away, ft_home, ft_away)
        if home is None:
            return None
        result = _result_wins(parts[0], home, away)
        gg = _gg_wins(parts[1], home, away)
        if result is None or gg is None:
            return None
        return result and gg
    return None


def priceability(name, outcome):
    """(basis, unpriced_reason) for one shadow outcome, without
    needing the grids. Basis names the lawful model that prices
    the exact variant when its inputs are supplied."""
    cls = classify_market(name)
    family = cls["family"]
    if cls["stage"] != "shadow":
        return None, "not a shadow family: %s" % cls["reason"]
    if family == "corners":
        return None, ("corners price through the existing "
                      "negative-binomial path in corners_pricing, "
                      "not the score grid; proof bar corners-nb "
                      "not met")
    if family == "shots_on_target":
        return None, ("partial count basis only, no exact-variant "
                      "pricing arm; proof bar shots-on-target "
                      "not met")
    # Semantics probe at a realised score: a predicate that
    # cannot grade cannot price.
    probe = _wins(name, family, outcome, 1, 0, 2, 1)
    if probe is None:
        return None, ("outcome semantics not proven for exact "
                      "variant %r; named unpriced, never guessed"
                      % outcome)
    lname = (name or "").lower()
    if "both teams score" in lname and family == "combos":
        return ("half tensor joint (full-time result with half "
                "both-teams-score)"), None
    period = _period(name)
    if period == "h1":
        return "first-half score grid from the half tensor", None
    if period == "h2":
        return "second-half score grid from the half tensor", None
    return "full-time score grid", None


def _grid_states(grid):
    return [((h, a), p) for h, row in enumerate(grid or [])
            for a, p in enumerate(row) if p]


def _price(name, family, outcome, ft_grid, h1_grid, h2_grid,
           tensor):
    basis, reason = priceability(name, outcome)
    if basis is None:
        return None, None, reason
    lname = (name or "").lower()
    if family == "combos" and "both teams score" in lname:
        if not tensor:
            return None, None, (
                "joint full-time and half basis missing: the half "
                "tensor was not supplied, and independence between "
                "the full-time result and half both-teams-score "
                "is not assumed")
        total = 0.0
        for (h1, a1, h2, a2), p in tensor.items():
            if _wins(name, family, outcome, h1, a1, h1 + h2, a1 + a2):
                total += p
        return total, basis, None
    period = _period(name)
    grid = {"ft": ft_grid, "h1": h1_grid, "h2": h2_grid}[period]
    if not grid:
        needed = {"ft": "full-time score grid",
                  "h1": "first-half score grid",
                  "h2": "second-half score grid"}[period]
        return None, None, "%s not supplied for this fixture" % needed
    total = 0.0
    for (home, away), p in _grid_states(grid):
        if period == "h1":
            wins = _wins(name, family, outcome, home, away,
                         home, away)
        elif period == "h2":
            wins = _wins(name, family, outcome, 0, 0, home, away)
        else:
            wins = _wins(name, family, outcome, 0, 0, home, away)
        if wins:
            total += p
    return total, basis, None


def _fair_probabilities(name, outcomes):
    """Proportional de-vig only where the offered outcomes form
    a partition. Multigoals ranges overlap and a Smart Combo row
    carries one pre-canned outcome, so no fair probability is
    manufactured for them."""
    lname = (name or "").lower()
    if "multigoals" in lname or "smart combo" in lname:
        return {outcome: None for outcome in outcomes}, (
            "overlapping or single pre-canned outcomes are not a "
            "partition, so no de-vigged fair probability exists")
    implied = {}
    for outcome, odds in outcomes.items():
        if isinstance(odds, bool) \
                or not isinstance(odds, (int, float)) or odds <= 1.0:
            return {o: None for o in outcomes}, "bad offered odds"
        implied[outcome] = 1.0 / odds
    total = sum(implied.values())
    return ({outcome: value / total
             for outcome, value in implied.items()},
            "proportional de-vig over the offered partition")


def build_shadow_rows(event, ft_grid=None, h1_grid=None,
                      h2_grid=None, tensor=None, date=None):
    """One shadow row per active shadow outcome on one fixture.

    Rows carry exact identity (market, specifier, outcome), the
    model probability or the named unpriced reason, the de-vigged
    fair probability where a partition exists, the banned
    direction flag and track shadow with selectable False. The
    caller in story_selector supplies the grid and half tensor it
    already built; half grids are marginalised from the tensor
    when not supplied directly.
    """
    if tensor and (h1_grid is None or h2_grid is None):
        size = 0
        for h1, a1, h2, a2 in tensor:
            size = max(size, h1, a1, h2, a2)
        derived_h1 = [[0.0] * (size + 1) for _ in range(size + 1)]
        derived_h2 = [[0.0] * (size + 1) for _ in range(size + 1)]
        for (h1, a1, h2, a2), p in tensor.items():
            derived_h1[h1][a1] += p
            derived_h2[h2][a2] += p
        h1_grid = h1_grid or derived_h1
        h2_grid = h2_grid or derived_h2
    rows = []
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    for market in markets:
        if not isinstance(market, dict):
            continue
        if market.get("status") not in (0, None):
            continue
        name = effective_market_name(market)
        cls = classify_market(name, market.get("desc") or "")
        if cls["stage"] != "shadow":
            continue
        outcomes = market.get("outcomes") or {}
        if isinstance(outcomes, list):
            outcomes = {str(o.get("desc") or o.get("name") or ""):
                        o.get("odds") for o in outcomes
                        if isinstance(o, dict)}
        if not outcomes:
            continue
        fair, fair_method = _fair_probabilities(name, outcomes)
        for outcome, odds in outcomes.items():
            outcome = str(outcome).strip()
            p, basis, reason = _price(
                name, cls["family"], outcome, ft_grid, h1_grid,
                h2_grid, tensor)
            rows.append({
                "eventId": (event or {}).get("eventId"),
                "date": date,
                "market": name,
                "specifier": market.get("specifier") or "",
                "outcome": outcome,
                "odds": odds,
                "family": cls["family"],
                "stage": "shadow",
                "track": "shadow",
                "selectable": False,
                "banned_direction": is_under_direction(
                    name, outcome, cls["family"]),
                "p": round(p, 6) if p is not None else None,
                "pricing_basis": basis,
                "unpriced_reason": reason,
                "fair_prob": (round(fair[outcome], 6)
                              if fair.get(outcome) is not None
                              else None),
                "fair_method": fair_method,
                "promotion_bar": FAMILY_BAR_IDS.get(cls["family"]),
                "outcome_grade": None,
            })
    return rows


def settle_shadow_rows(rows, ht_home=None, ht_away=None,
                       ft_home=None, ft_away=None):
    """Grade shadow rows from the realised score. Corners and
    shots rows stay ungraded here because their settlement needs
    count data, not the score; that absence is named on the row.
    """
    settled = []
    for row in rows or []:
        graded = dict(row)
        wins = _wins(row.get("market"), row.get("family"),
                     row.get("outcome"), ht_home, ht_away,
                     ft_home, ft_away)
        if wins is None:
            graded["outcome_grade"] = None
            graded["settlement_reason"] = (
                "settlement needs count data or a half-time score "
                "that was not supplied")
        else:
            graded["outcome_grade"] = "win" if wins else "loss"
            graded.pop("settlement_reason", None)
        settled.append(graded)
    return settled


def _paired_brier_diffs(rows):
    diffs = []
    for row in rows:
        p, fair = row.get("p"), row.get("fair_prob")
        grade = row.get("outcome_grade") or row.get("outcome")
        if grade not in ("win", "loss"):
            continue
        if not all(isinstance(v, (int, float))
                   and not isinstance(v, bool)
                   and math.isfinite(v) and 0.0 < v < 1.0
                   for v in (p, fair)):
            continue
        y = 1.0 if grade == "win" else 0.0
        diffs.append((row.get("date"),
                      (p - y) ** 2 - (fair - y) ** 2))
    return diffs


def _day_clustered_upper(diffs, resamples=1000, seed=7):
    """Upper bound of the day-clustered bootstrap interval for
    the mean paired Brier difference. One day cannot prove a
    day-clustered claim, so it returns None and fails closed."""
    by_day = {}
    for date, diff in diffs:
        by_day.setdefault(date, []).append(diff)
    days = [values for date, values in by_day.items()
            if date is not None]
    if len(days) < 2:
        return None
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        sample = []
        for _day in days:
            sample.extend(rng.choice(days))
        means.append(sum(sample) / len(sample))
    means.sort()
    return means[min(len(means) - 1,
                     int(0.975 * len(means)))]


def promotion_evaluation(rows, family, owner_approved=False,
                         clv_coverage=None, clv_mean=None,
                         family_share=None, registry=None):
    """Judge settled shadow rows against the registered bar.

    The bar is the existing R12 bar: at least seven scored days,
    at least three thousand paired rows from all candidate rows,
    paired Brier difference day-clustered interval upper bound
    below zero, closing-line coverage at least eighty percent
    with mean at least zero, family share at most thirty-five
    percent, and explicit owner approval because widening
    selection to a new family is a doctrine change. Nothing here
    promotes anything; the action is always an owner decision.
    """
    bar_id = FAMILY_BAR_IDS.get(family)
    registry = registry or promotion_bars.load()
    bar = next((b for b in registry.get("bars", [])
                if b.get("id") == bar_id), None)
    family_rows = [r for r in rows or []
                   if r.get("family") == family
                   and r.get("track", "shadow") == "shadow"]
    diffs = _paired_brier_diffs(family_rows)
    days = len({date for date, _diff in diffs if date is not None})
    # Family share is the family's share of the board pick
    # population, supplied by the caller. Dividing by shadow
    # candidate rows would punish a family for being offered
    # often, so an unsupplied share stays unrecorded and the
    # bar fails closed instead of judging a wrong denominator.
    result = {
        "days": days,
        "paired_picks": len(diffs),
        "paired_ci_upper": _day_clustered_upper(diffs),
        "family_share": family_share,
        "clv_coverage": clv_coverage,
        "clv_mean": clv_mean,
        "population": "all_candidate_rows",
        "owner_approved": owner_approved is True,
    }
    if bar is None:
        promotable, reasons = False, [
            "no registered promotion bar for family %s" % family]
    else:
        promotable, reasons = promotion_bars.evaluate(bar, result)
    return {
        "family": family,
        "bar_id": bar_id,
        "promotable": promotable,
        "reasons": reasons,
        "metrics": result,
        "action": "owner_decision_required",
        "note": ("Shadow rows never ship. A promotable result "
                 "still needs the owner decision recorded before "
                 "the register stage changes."),
    }


def _score_map(data):
    """eventId -> (ht_home, ht_away, ft_home, ft_away) from a
    scores document: a mapping, or rows carrying eventId plus
    ht_home/ht_away/ft_home/ft_away (or home/away full-time)."""
    out = {}
    rows = []
    if isinstance(data, dict) and isinstance(data.get("rows"), list):
        rows = data["rows"]
    elif isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = [dict(value, eventId=key) for key, value in data.items()
                if isinstance(value, dict)]
    for row in rows:
        if not isinstance(row, dict) or not row.get("eventId"):
            continue
        out[row["eventId"]] = (
            row.get("ht_home"), row.get("ht_away"),
            row.get("ft_home", row.get("home_goals")),
            row.get("ft_away", row.get("away_goals")))
    return out


def settle_and_evaluate(story_docs, scores, owner_approved=False,
                        clv_coverage=None, clv_mean=None):
    """Settle shadow rows from story verdict documents against
    realised scores and judge every shadow family against its
    registered bar. Rows without a realised score stay ungraded
    and named; they never count toward proof."""
    score_map = _score_map(scores)
    settled, ungraded = [], 0
    for doc in story_docs or []:
        verdicts = doc.get("verdicts") if isinstance(doc, dict) \
            else doc
        for verdict in verdicts or []:
            if not isinstance(verdict, dict):
                continue
            rows = verdict.get("shadow_market_rows") or []
            score = score_map.get(verdict.get("eventId"))
            if score is None:
                ungraded += len(rows)
                settled.extend(dict(row) for row in rows)
                continue
            settled.extend(settle_shadow_rows(rows, *score))
    evaluations = {
        family: promotion_evaluation(
            settled, family, owner_approved=owner_approved,
            clv_coverage=clv_coverage, clv_mean=clv_mean)
        for family in SHADOW_FAMILIES}
    return {"rows": settled, "ungraded_rows": ungraded,
            "evaluations": evaluations,
            "note": ("Shadow proof accumulation only. No family "
                     "was promoted and no shadow row shipped.")}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--story-verdicts" not in argv or "--scores" not in argv:
        print("usage: shadow_market_pricing.py --story-verdicts "
              "PATH [--story-verdicts PATH ...] --scores PATH "
              "[--out PATH] [--owner-approved] "
              "[--clv-coverage X] [--clv-mean X]", file=sys.stderr)
        return 2
    docs, scores_path, out_path = [], None, None
    owner_approved = "--owner-approved" in argv
    clv_coverage = clv_mean = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--story-verdicts":
            with open(argv[index + 1], encoding="utf-8") as handle:
                docs.append(json.load(handle))
            index += 2
        elif arg == "--scores":
            scores_path = argv[index + 1]
            index += 2
        elif arg == "--out":
            out_path = argv[index + 1]
            index += 2
        elif arg == "--clv-coverage":
            clv_coverage = float(argv[index + 1])
            index += 2
        elif arg == "--clv-mean":
            clv_mean = float(argv[index + 1])
            index += 2
        else:
            index += 1
    with open(scores_path, encoding="utf-8") as handle:
        scores = json.load(handle)
    result = settle_and_evaluate(
        docs, scores, owner_approved=owner_approved,
        clv_coverage=clv_coverage, clv_mean=clv_mean)
    text = json.dumps(result, indent=2, sort_keys=True)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
