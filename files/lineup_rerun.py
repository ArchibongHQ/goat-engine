#!/usr/bin/env python3
"""lineup_rerun.py — D-66 pre-kickoff lineup re-run, flag-only.

When the flag GOAT_D66_LINEUP_RERUN is ON, this re-scores booked legs
against the confirmed starting XIs that land 60-75 minutes before
kickoff and reports which legs the lineup news moves. When the flag is
OFF it is a no-op: the board is untouched, byte-identical.

Design sources (read, not guessed):
- decisions-walkthrough BATCHES.md Batch 3, D-66: "A pre-kickoff second
  booking pass plus a lineups baseline feeding the F5c re-price; lineups
  land 60-75 minutes before kickoff so it can't feed the 06:00 board."
- xG probe XG-PROBE.md §3C: "New late step: ~60-75 min before kickoff,
  for fixtures with confirmed lineups, re-score the legs whose picture
  the lineup changes (key starter missing / surprise inclusion)."
  Recommendation: build FLAG-ONLY first — report which booked legs the
  lineup news moves, with the evidence; do not re-book automatically.
- F5c design (reprice.py docstring): the re-price is decision machinery
  at booking time (keep/reprice/drop) and explicitly does NOT re-derive
  pick probability from adjusted lambda — "a re-derivation belongs to a
  pre-kickoff re-analysis step, not to the booker." This step is D-66.

How it works, in plain terms:
1. Expected-XI baseline. For each team, take the XIs the livescore
   feed recorded for that team on recent days (from that day's livescore
   packet + events file). A player is a *regular starter* if they
   started in the team's most recent recorded XI and in at least 2 of
   the last 3 recorded XIs. With only one prior XI, that XI is the
   whole baseline. With none, there is no baseline and the leg is
   honestly reported as un-re-scored — never an invented XI.
2. Materiality. The confirmed XI is diffed against the regular
   starters only, via lineup_feed.missing_from_xi(). A missing squad
   player who is not a regular does not count. Surprise inclusions
   (in the confirmed XI, not in the expected XI) are reported as
   information only — no shift is invented for them, because the
   nominal xG mapping covers missing starters only.
3. Re-score. Nominal shifts from lineup_feed.nominal_lineup_shift
   (1 missing = 0.15 xG, 2 = 0.25, 3+ or heavy rotation = 0.35),
   applied through the D20 guard (lineup_feed.apply_lineup_to_
   lambdas, 10% keep — never bypassed). The leg's raw probability is
   re-derived from the adjusted lambdas with goat_pricing.
4. Honesty guard. The baseline re-derivation must reproduce the leg's
   recorded raw_prob within REPRODUCE_TOLERANCE_POINTS (2.0 points);
   otherwise the leg is reported as not re-scored with the gap
   recorded. The morning model blends ratings/xG/shrinkage, so a delta
   is only attributable to the lineup when the re-derivation reproduces
   the morning number first.
5. "Moved". A leg is moved when its re-scored edge is <= 0 — it would
   fail the D-01 calibrated-edge > 0 gate if picked now. New edge =
   old edge + raw-probability delta in points. (Caveat, recorded on
   the record: the calibration discount is not re-applied, so a leg
   sitting within a point of the band edge could flip either way —
   the report prints the delta so the reader can see it.)

What it never does:
- No re-booking. The output is a report only. Re-booking is a second
  decision for Peter.
- No OddsPapi calls, no re-price. The F5c re-price waits for the
  January 2027 OddsPapi quota reset (December quota exhausted,
  250/250 used). This module imports no booking and no odds code.
- No lambdas are recovered from rationale text. The morning verdict
  record carries no lambda fields, so the caller supplies
  lambdas_by_fixture explicitly (eventId -> (lambda_home, lambda_away)).
  A leg with no lambdas is reported, never guessed.

Coverage of the re-derivation: 1x2, totals, asian_totals, team_totals,
asian_handicap, handicap_3way, draw_no_bet, double_chance, btts,
result_and_totals. Everything else (corners, halves, both_halves,
goal_bounds, excluded_number_of_goals, second_half_goals, ...) returns
"not covered by the lambda re-derivation" — never invented.

Probability basis (must match the morning engine so the reproduction
check means something): the recorded raw_prob is the *not-lose*
probability — analyse_batch1.py records raw_prob = not_lose * 100.
  - 1x2: the grid probability outright.
  - totals / asian_totals: P(over/under) with a whole-line push
    counted at 0.5 (pw + 0.5 * pp).
  - asian_handicap: ah_cover_prob's p_cover, which already counts a
    push at 0.5. The bookie hcp is the HOME handicap (grading.py
    convention): the away line is -hcp.
  - handicap_3way: the (h:a) in the outcome label is the reliable
    source; a specifier that disagrees with it is refused, never
    guessed (grading.py rule).
  - draw_no_bet: the push-adjusted win probability p_win / (1 -
    p_draw) (NE28 / F3) — never p_win + 0.5 * p_draw.
  - double_chance: 1X = ph + pd, 12 = 1 - pd, X2 = pd + pa.
  - btts: (1 - e^-lh) * (1 - e^-la); No = 1 - that.
  - result_and_totals: the joint probability from the Poisson grid
    (1X2 outcome AND total over/under on the same grid).

Flag pattern follows Phases 1-3 (goat_scoring.phase3_edge_gate):
GOAT_D66_LINEUP_RERUN in ("1", "true", "yes"), default OFF.

CLI: python3 files/lineup_rerun.py --run-dir <date folder>
[--now <ISO timestamp, default now UTC>] [--lambdas <json path>]
[--prior-days N, default 7]. Reads that day's slips.json + verdicts
+ livescore packet, the previous N days' packets + events for the
baseline, and writes lineup_rerun_<date>.json into the run folder.
It never writes verdicts or slips.
"""

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import goat_pricing as gp
import lineup_feed as LF

FLAG_ENV = "GOAT_D66_LINEUP_RERUN"

# Baseline re-derivation must reproduce the recorded raw_prob within
# this many points, or the leg is not re-scored (see module docstring).
REPRODUCE_TOLERANCE_POINTS = 2.0

# Regular-starter rule: most recent recorded XI + at least this many
# starts in the last this many recorded XIs.
REGULAR_WINDOW = 3
REGULAR_MIN_STARTS = 2


def lineup_rerun_enabled(env=None):
    """True when the D-66 lineup re-run is switched on."""
    env = os.environ if env is None else env
    return env.get(FLAG_ENV, "").strip().lower() in ("1", "true", "yes")


# ---------------------------------------------------------------------
# Expected-XI baseline
# ---------------------------------------------------------------------

def _events_map(events_by_id):
    """Normalise the events input to {eventId: (home, away)}.

    Accepts a dict {eventId: {home, away}} or a list of event dicts
    with eventId/home/away keys.
    """
    out = {}
    if isinstance(events_by_id, dict):
        for eid, ev in events_by_id.items():
            if isinstance(ev, dict):
                out[eid] = (ev.get("home"), ev.get("away"))
    elif isinstance(events_by_id, list):
        for ev in events_by_id:
            if isinstance(ev, dict) and ev.get("eventId"):
                out[ev["eventId"]] = (ev.get("home"), ev.get("away"))
    return out


def xi_records_from_packet(packet, events_by_id, date):
    """Extract {team, date, xi, eventId} records from one day's packet.

    Team names come from that day's events file, keyed by eventId —
    the squads block carries no team name. A fixture with no
    confirmed XI, or with no team names on file, yields no record.
    """
    events = _events_map(events_by_id)
    records = []
    livescore = (packet or {}).get("livescore") or {}
    for event_id, _row in livescore.items():
        lineups = LF.lineups_from_livescore_packet(packet, event_id)
        if lineups.get("status") != "ok":
            continue
        home, away = events.get(event_id, (None, None))
        if not home or not away:
            continue
        for side, team in (("home", home), ("away", away)):
            xi = (lineups.get(side) or {}).get("xi") or []
            if xi:
                records.append({"team": team, "date": str(date),
                                "xi": list(xi), "eventId": event_id})
    return records


def _team_records(records, team):
    """This team's records, most recent first (date, then eventId)."""
    mine = [r for r in (records or []) if r.get("team") == team]
    mine.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("eventId") or "")),
              reverse=True)
    return mine


def build_expected_xi(records, team):
    """The team's most recent recorded XI, or None (no baseline)."""
    mine = _team_records(records, team)
    if not mine:
        return None
    latest = mine[0]
    return {"team": team, "xi": list(latest.get("xi") or []),
            "as_of": latest.get("date"), "prior_matches": len(mine)}


def regular_starters(records, team, window=REGULAR_WINDOW,
                     min_starts=REGULAR_MIN_STARTS):
    """The team's regular starters from the recorded XIs.

    Regular = in the most recent recorded XI AND started in at least
    min_starts of the last window recorded XIs. With fewer than
    min_starts records the most recent XI is the whole baseline, so
    every player in it counts as regular — the report records
    prior_matches so the reader can see the baseline is thin.
    """
    mine = _team_records(records, team)
    if not mine:
        return {"team": team, "regular": [], "prior_matches": 0,
                "window": window, "min_starts": min_starts,
                "as_of": None}
    recent = mine[:window]
    most_recent = list(recent[0].get("xi") or [])
    if len(recent) < min_starts:
        regular = most_recent
    else:
        counts = {}
        for rec in recent:
            for name in set(rec.get("xi") or []):
                counts[name] = counts.get(name, 0) + 1
        regular = [n for n in most_recent if counts.get(n, 0) >= min_starts]
    return {"team": team, "regular": regular,
            "prior_matches": len(mine), "window": window,
            "min_starts": min_starts, "as_of": recent[0].get("date")}


def material_absences(confirmed_xi, records, team):
    """Diff a confirmed XI against the team's regular starters.

    Missing = regular starters absent from the confirmed XI.
    Surprise inclusions = confirmed-XI players who were not in the
    expected XI; reported as information only, never counted as a
    shift (the nominal xG mapping covers missing starters only).
    """
    expected = build_expected_xi(records, team)
    if expected is None:
        return {"team": team, "missing": [], "n_missing": 0,
                "surprise_inclusions": [], "expected_xi": None,
                "regular": [], "prior_matches": 0, "as_of": None}
    regs = regular_starters(records, team)
    confirmed = set(confirmed_xi or [])
    missing = [n for n in regs["regular"] if n not in confirmed]
    expected_set = set(expected["xi"])
    surprises = [n for n in (confirmed_xi or []) if n not in expected_set]
    return {"team": team, "missing": missing, "n_missing": len(missing),
            "surprise_inclusions": surprises,
            "expected_xi": expected["xi"], "regular": regs["regular"],
            "prior_matches": regs["prior_matches"],
            "as_of": regs["as_of"]}


# ---------------------------------------------------------------------
# Lambda re-derivation (goat_pricing, same grid as the batch builders)
# ---------------------------------------------------------------------

def _spec_value(specifier, key):
    """Parse 'key=<number>' from a specifier (grading.py convention)."""
    if not specifier:
        return None
    m = re.search(rf"{re.escape(key)}=(-?[\d.]+)", str(specifier))
    return float(m.group(1)) if m else None


def _side_from_outcome(outcome):
    # The side word must stand alone or be followed by a plain
    # space, the same boundary grading applies. Lawful outcomes
    # here are the bare word ("Home", "Away"), an Asian handicap
    # line suffix ("Home (-0.5)", "Away +0.5"), and a
    # result-and-totals suffix ("Home & Over 2.5"). A bare prefix
    # read would price an outcome that merely starts with the
    # letters Home or Away, such as "Homestead", as naming that
    # side, which guesses the booked proposition, so those refuse
    # and the leg is not rescored.
    text = (outcome or "").strip()
    if text == "Home" or text.startswith("Home "):
        return "home"
    if text == "Away" or text.startswith("Away "):
        return "away"
    return None


def _totals_not_lose(lam, line, over):
    """Not-lose probability for a totals line (push counts at 0.5).

    Half lines have no push mass, so this reduces to the plain
    poisson_over / poisson_under value.
    """
    pmf = gp._poisson_pmf_list(lam)
    push = 0.0
    if abs(line - round(line)) < 1e-9 and 0 <= int(round(line)) < len(pmf):
        push = pmf[int(round(line))]
    if over:
        return gp.poisson_over(lam, line) + 0.5 * push
    return gp.poisson_under(lam, line) + 0.5 * push


def _grid_1x2_and_total(lam_h, lam_a, side, line, over):
    """Joint P(1X2 side AND total over/under) from the Poisson grid."""
    pmf_h = gp._poisson_pmf_list(lam_h)
    pmf_a = gp._poisson_pmf_list(lam_a)
    total = 0.0
    for h, p_h in enumerate(pmf_h):
        for a, p_a in enumerate(pmf_a):
            if side == "home" and not h > a:
                continue
            if side == "draw" and h != a:
                continue
            if side == "away" and not a > h:
                continue
            if over and not (h + a) > line:
                continue
            if not over and not (h + a) < line:
                continue
            total += p_h * p_a
    return total


_MARKET_FAMILY = {
    "1x2": "1x2",
    "over/under": "totals",
    "asian total": "asian_totals",
    "draw no bet": "draw_no_bet",
    "double chance": "double_chance",
    "both teams to score": "btts",
    "gg/ng": "btts",
    "handicap": None,  # disambiguated by the specifier below
    "home team total goals": "team_totals",
    "away team total goals": "team_totals",
    "home o/u": "team_totals",
    "away o/u": "team_totals",
    "result & total": "result_and_totals",
    "result and total": "result_and_totals",
    "result & total goals": "result_and_totals",
}


def _family_from_market(market, specifier):
    name = (market or "").strip().lower()
    fam = _MARKET_FAMILY.get(name)
    if fam is not None:
        return fam
    if name == "handicap":
        spec = specifier or ""
        return "handicap_3way" if re.search(r"hcp=\d+:\d+", spec) else "asian_handicap"
    return None


def probability_for_leg(lam_h, lam_a, leg):
    """Re-derive the leg's raw (not-lose) probability, in percent.

    Returns (prob, {"family": ..., "detail": ...}) or
    (None, {"reason": ...}) when the family or line is not covered —
    never an invented number. See the module docstring for the basis
    of each family (it must match the morning engine, or the
    reproduction guard in rescore_leg refuses the leg).
    """
    lam_h = gp._check_lambda(lam_h, "lam_h")
    lam_a = gp._check_lambda(lam_a, "lam_a")
    leg = leg or {}
    fam = (leg.get("market_family") or "").strip().lower()
    if not fam:
        fam = _family_from_market(leg.get("market"), leg.get("specifier"))
    if not fam:
        return None, {"reason": "family not covered by the lambda "
                                "re-derivation: market %r"
                                % (leg.get("market"),)}
    outcome = (leg.get("outcome") or "").strip()
    spec = leg.get("specifier") or ""
    detail = {"family": fam}

    if fam == "1x2":
        side = _side_from_outcome(outcome)
        if side is None and outcome.strip().lower() == "draw":
            side = "draw"
        if side is None:
            return None, {"reason": "unparseable 1x2 outcome: %r" % (outcome,)}
        ph, pd, pa = gp._poisson_1x2(lam_h, lam_a)
        return {"home": ph, "draw": pd, "away": pa}[side] * 100.0, detail

    if fam in ("totals", "asian_totals"):
        total = _spec_value(spec, "total")
        if total is None:
            return None, {"reason": "totals pick without total specifier: %r" % (spec,)}
        if outcome.startswith("Over"):
            return _totals_not_lose(lam_h + lam_a, total, True) * 100.0, detail
        if outcome.startswith("Under"):
            return _totals_not_lose(lam_h + lam_a, total, False) * 100.0, detail
        return None, {"reason": "unparseable totals outcome: %r" % (outcome,)}

    if fam == "team_totals":
        total = _spec_value(spec, "total")
        if total is None:
            return None, {"reason": "team totals pick without total specifier: %r" % (spec,)}
        market = (leg.get("market") or "").lower()
        if "home" in market:
            lam = lam_h
        elif "away" in market:
            lam = lam_a
        else:
            return None, {"reason": "team totals market names no side: %r" % (leg.get("market"),)}
        if outcome.startswith("Over"):
            return _totals_not_lose(lam, total, True) * 100.0, detail
        if outcome.startswith("Under"):
            return _totals_not_lose(lam, total, False) * 100.0, detail
        return None, {"reason": "unparseable team totals outcome: %r" % (outcome,)}

    if fam == "asian_handicap":
        hcp = _spec_value(spec, "hcp")
        if hcp is None:
            return None, {"reason": "AH pick without hcp specifier: %r" % (spec,)}
        side = _side_from_outcome(outcome)
        if side is None:
            return None, {"reason": "unparseable AH outcome: %r" % (outcome,)}
        # Bookie hcp is the HOME handicap (grading.py): away line = -hcp.
        line = hcp if side == "home" else -hcp
        cover, _push = gp.ah_cover_prob(lam_h, lam_a, line, side)
        return cover * 100.0, detail

    if fam == "handicap_3way":
        # The (h:a) in the outcome label is the reliable source; a
        # specifier that disagrees is refused, never guessed.
        m = re.match(r"\s*(Home|Draw|Away)\s*\((\d+):(\d+)\)\s*$", outcome)
        if not m:
            return None, {"reason": "unparseable handicap_3way outcome: %r" % (outcome,)}
        side = m.group(1).lower()
        hcp_home, hcp_away = int(m.group(2)), int(m.group(3))
        hm = re.search(r"hcp=(\d+):(\d+)", spec)
        if hm and (int(hm.group(1)), int(hm.group(2))) != (hcp_home, hcp_away):
            return None, {"reason": "handicap_3way specifier %r disagrees with outcome %r"
                          % (spec, outcome)}
        pmf_h = gp._poisson_pmf_list(lam_h)
        pmf_a = gp._poisson_pmf_list(lam_a)
        prob = 0.0
        for h, p_h in enumerate(pmf_h):
            for a, p_a in enumerate(pmf_a):
                adj_h, adj_a = h + hcp_home, a + hcp_away
                won = ("home" if adj_h > adj_a
                       else "away" if adj_a > adj_h else "draw")
                if won == side:
                    prob += p_h * p_a
        return prob * 100.0, detail

    if fam == "draw_no_bet":
        side = _side_from_outcome(outcome)
        if side is None:
            return None, {"reason": "unparseable DNB outcome: %r" % (outcome,)}
        ph, pd, pa = gp._poisson_1x2(lam_h, lam_a)
        pwin = ph if side == "home" else pa
        if pd >= 1.0:
            return None, {"reason": "DNB with P(draw) = 1 is degenerate"}
        return (pwin / (1.0 - pd)) * 100.0, detail

    if fam == "double_chance":
        ph, pd, pa = gp._poisson_1x2(lam_h, lam_a)
        text = outcome.strip().lower()
        if text in ("home or draw", "1x"):
            return (ph + pd) * 100.0, detail
        if text in ("home or away", "12"):
            return (1.0 - pd) * 100.0, detail
        if text in ("draw or away", "x2"):
            return (pd + pa) * 100.0, detail
        return None, {"reason": "unparseable DC outcome: %r" % (outcome,)}

    if fam == "btts":
        pbtts = (1.0 - math.exp(-lam_h)) * (1.0 - math.exp(-lam_a))
        text = outcome.strip().lower()
        if text in ("yes", "gg", "both teams"):
            return pbtts * 100.0, detail
        if text in ("no", "ng"):
            return (1.0 - pbtts) * 100.0, detail
        return None, {"reason": "unparseable BTTS outcome: %r" % (outcome,)}

    if fam == "result_and_totals":
        total = _spec_value(spec, "total")
        if total is None:
            return None, {"reason": "result_and_totals pick without total specifier: %r" % (spec,)}
        text = outcome.strip()
        side = _side_from_outcome(text)
        if side is None and (text.lower() == "draw"
                             or text.lower().startswith("draw ")):
            # The draw side must also stand as its own word, as
            # in "Draw & Over 2.5"; a boundaryless word beginning
            # with the same letters names no proven side.
            side = "draw"
        if side is None:
            return None, {"reason": "unparseable result_and_totals outcome: %r" % (outcome,)}
        if "over" in text.lower():
            over = True
        elif "under" in text.lower():
            over = False
        else:
            return None, {"reason": "result_and_totals outcome names no total direction: %r" % (outcome,)}
        return _grid_1x2_and_total(lam_h, lam_a, side, total, over) * 100.0, detail

    return None, {"reason": "family not covered by the lambda "
                            "re-derivation: %s" % (fam,)}


# ---------------------------------------------------------------------
# Re-score one leg
# ---------------------------------------------------------------------

def _old_edge(leg):
    for key in ("value_edge", "raw_edge", "edge"):
        val = leg.get(key)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                return None
    return None


def rescore_leg(leg, lam_h, lam_a, missing_home, missing_away):
    """Re-score one leg against the lineup-adjusted lambdas.

    missing_home / missing_away are the lists of missing regular
    starters per side (names). Returns a record with decision
    "rescored" or "not_rescored" plus the full evidence.
    """
    base = {"eventId": leg.get("eventId"), "home": leg.get("home"),
            "away": leg.get("away"), "market": leg.get("market"),
            "market_family": leg.get("market_family"),
            "outcome": leg.get("outcome"),
            "specifier": leg.get("specifier"),
            "odds": leg.get("odds"),
            "missing_home": list(missing_home or []),
            "missing_away": list(missing_away or []),
            "n_missing_home": len(missing_home or []),
            "n_missing_away": len(missing_away or [])}
    nominal_home = LF.nominal_lineup_shift(len(missing_home or []))
    nominal_away = LF.nominal_lineup_shift(len(missing_away or []))
    base["nominal_shift_home"] = nominal_home
    base["nominal_shift_away"] = nominal_away
    # D20 guard: only 10% of any lineup adjustment is kept. The
    # wrapper takes POSITIVE deduction magnitudes and negates them
    # into the signed shifts the guard expects.
    adj_h, adj_a, _guard_report = LF.apply_lineup_to_lambdas(
        lam_h, lam_a, nominal_home, nominal_away)
    base["lambda_home"] = lam_h
    base["lambda_away"] = lam_a
    base["adjusted_lambda_home"] = adj_h
    base["adjusted_lambda_away"] = adj_a
    base["net_shift_home"] = round(adj_h - lam_h, 4)
    base["net_shift_away"] = round(adj_a - lam_a, 4)

    baseline_prob, detail = probability_for_leg(lam_h, lam_a, leg)
    if baseline_prob is None:
        base["decision"] = "not_rescored"
        base["reason"] = detail["reason"]
        return base
    new_prob, _ = probability_for_leg(adj_h, adj_a, leg)
    if new_prob is None:  # pragma: no cover — same leg, same family
        base["decision"] = "not_rescored"
        base["reason"] = "re-derivation failed on adjusted lambdas"
        return base
    recorded = leg.get("raw_prob")
    try:
        recorded = float(recorded) if recorded is not None else None
    except (TypeError, ValueError):
        recorded = None
    base["baseline_prob"] = round(baseline_prob, 2)
    base["recorded_raw_prob"] = recorded
    base["new_prob"] = round(new_prob, 2)
    if recorded is not None:
        gap = abs(baseline_prob - recorded)
        base["reproduction_gap_points"] = round(gap, 2)
        if gap > REPRODUCE_TOLERANCE_POINTS:
            base["decision"] = "not_rescored"
            base["reason"] = ("re-derivation does not reproduce the "
                              "morning probability (baseline %.2f vs "
                              "recorded %.2f, gap %.2f points > %.1f "
                              "tolerance); the delta is not attributable "
                              "to the lineup"
                              % (baseline_prob, recorded, gap,
                                 REPRODUCE_TOLERANCE_POINTS))
            return base
    # Lineup-attributable delta: same machinery, baseline vs adjusted.
    delta = new_prob - baseline_prob
    base["delta_points"] = round(delta, 2)
    old_edge = _old_edge(leg)
    base["old_edge"] = old_edge
    if old_edge is None:
        base["new_edge"] = None
        base["moved"] = False
        base["edge_note"] = ("no edge on the leg, so moved/not-moved "
                             "cannot be decided; probability delta only")
    else:
        new_edge = old_edge + delta
        base["new_edge"] = round(new_edge, 2)
        # Moved = would fail the D-01 calibrated-edge > 0 gate now.
        base["moved"] = bool(new_edge <= 0.0)
        base["edge_note"] = ("calibration discount not re-applied; a "
                             "leg within a point of the band edge could "
                             "flip either way — read the delta")
    base["decision"] = "rescored"
    return base


# ---------------------------------------------------------------------
# The step
# ---------------------------------------------------------------------

def _parse_kickoff(value):
    """Parse a kickoff string to an aware datetime, or None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        # A bare timestamp is read as Nigerian time (WAT, UTC+1),
        # the pipeline's standing convention.
        from datetime import timedelta
        dt = dt.replace(tzinfo=timezone(timedelta(hours=1)))
    return dt


def _xi_of(lineup, side):
    if not isinstance(lineup, dict):
        return None
    part = lineup.get(side)
    if not isinstance(part, dict):
        return None
    xi = part.get("xi")
    return list(xi) if isinstance(xi, list) else None


def run_lineup_rerun(legs, lineups_by_fixture, xi_records,
                     lambdas_by_fixture, now, env=None):
    """Run the D-66 step over the board's legs.

    legs: verdict-style dicts (eventId, home, away, kickoff_wat,
    market, market_family, outcome, specifier, odds, raw_prob,
    value_edge). lineups_by_fixture: {eventId: lineup_feed dict}.
    xi_records: baseline records from xi_records_from_packet.
    lambdas_by_fixture: {eventId: (lambda_home, lambda_away)}.
    now: aware datetime (UTC). env: mapping for the flag (default:
    os.environ).

    Flag OFF returns {"status": "flag_off", ...} immediately and the
    inputs are untouched. Flag ON returns a report dict: status,
    summary counts, one record per leg, and report_text (the board
    update section). Nothing here re-books or mutates the board.
    """
    if not lineup_rerun_enabled(env):
        return {"status": "flag_off", "flag": FLAG_ENV,
                "reason": "flag off — board unchanged",
                "checked": 0, "legs": [], "summary": {},
                "report_text": ""}
    legs = legs or []
    lineups_by_fixture = lineups_by_fixture or {}
    lambdas_by_fixture = lambdas_by_fixture or {}
    out_legs = []
    summary = {"checked": 0, "rescored": 0, "moved": 0,
               "no_material_change": 0, "not_rescored": 0,
               "skipped_kicked_off": 0}
    for leg in legs:
        summary["checked"] += 1
        rec = {"eventId": leg.get("eventId"), "home": leg.get("home"),
               "away": leg.get("away"), "market": leg.get("market"),
               "market_family": leg.get("market_family"),
               "outcome": leg.get("outcome"),
               "specifier": leg.get("specifier"),
               "odds": leg.get("odds"),
               "kickoff_wat": leg.get("kickoff_wat")}
        kickoff = _parse_kickoff(leg.get("kickoff_wat"))
        if kickoff is not None and now is not None and kickoff <= now:
            rec["decision"] = "skipped"
            rec["reason"] = "kicked_off"
            summary["skipped_kicked_off"] += 1
            out_legs.append(rec)
            continue
        event_id = leg.get("eventId")
        lineup = lineups_by_fixture.get(event_id)
        if not isinstance(lineup, dict) or lineup.get("status") != "ok":
            reason = "no confirmed lineup"
            if isinstance(lineup, dict):
                reason += " (%s%s)" % (
                    lineup.get("status"),
                    (": " + str(lineup.get("reason"))
                     if lineup.get("reason") else ""))
            rec["decision"] = "not_rescored"
            rec["reason"] = reason
            summary["not_rescored"] += 1
            out_legs.append(rec)
            continue
        lambdas = lambdas_by_fixture.get(event_id)
        if lambdas is None:
            rec["decision"] = "not_rescored"
            rec["reason"] = ("no lambdas recorded for this fixture "
                             "(the verdict record carries no lambda "
                             "fields; supply lambdas_by_fixture)")
            summary["not_rescored"] += 1
            out_legs.append(rec)
            continue
        try:
            lam_h, lam_a = float(lambdas[0]), float(lambdas[1])
        except (TypeError, ValueError, IndexError):
            rec["decision"] = "not_rescored"
            rec["reason"] = "lambdas for this fixture are unusable: %r" % (lambdas,)
            summary["not_rescored"] += 1
            out_legs.append(rec)
            continue
        home, away = leg.get("home"), leg.get("away")
        base_home = build_expected_xi(xi_records, home)
        base_away = build_expected_xi(xi_records, away)
        missing_side = None
        if base_home is None:
            missing_side = home
        elif base_away is None:
            missing_side = away
        if missing_side is not None:
            rec["decision"] = "not_rescored"
            rec["reason"] = ("no expected-XI baseline for %s "
                             "(no recorded XI on recent days)" % (missing_side,))
            summary["not_rescored"] += 1
            out_legs.append(rec)
            continue
        xi_home = _xi_of(lineup, "home")
        xi_away = _xi_of(lineup, "away")
        if xi_home is None or xi_away is None:
            rec["decision"] = "not_rescored"
            rec["reason"] = "confirmed lineup has no XI for a side"
            summary["not_rescored"] += 1
            out_legs.append(rec)
            continue
        abs_home = material_absences(xi_home, xi_records, home)
        abs_away = material_absences(xi_away, xi_records, away)
        rec["missing_home"] = abs_home["missing"]
        rec["missing_away"] = abs_away["missing"]
        rec["surprise_inclusions_home"] = abs_home["surprise_inclusions"]
        rec["surprise_inclusions_away"] = abs_away["surprise_inclusions"]
        rec["baseline_as_of_home"] = abs_home["as_of"]
        rec["baseline_as_of_away"] = abs_away["as_of"]
        rec["baseline_prior_matches_home"] = abs_home["prior_matches"]
        rec["baseline_prior_matches_away"] = abs_away["prior_matches"]
        if abs_home["n_missing"] == 0 and abs_away["n_missing"] == 0:
            rec["decision"] = "no_material_change"
            rec["reason"] = ("confirmed XI matches the expected XI: "
                             "no regular starter missing")
            summary["no_material_change"] += 1
            out_legs.append(rec)
            continue
        rescored = rescore_leg(leg, lam_h, lam_a,
                               abs_home["missing"], abs_away["missing"])
        rec.update(rescored)
        if rec["decision"] == "rescored":
            summary["rescored"] += 1
            if rec.get("moved"):
                summary["moved"] += 1
        else:
            summary["not_rescored"] += 1
        out_legs.append(rec)
    report = {"status": "on", "flag": FLAG_ENV, "checked": summary["checked"],
              "legs": out_legs, "summary": summary}
    report["report_text"] = _report_text(report)
    return report


def _report_text(report):
    """The board-update text section for a flag-ON run."""
    s = report["summary"]
    lines = ["## Lineup re-run (D-66, pre-kickoff)",
             "",
             "Checked %d legs. Re-scored %d. Moved (edge now <= 0): %d. "
             "No material change: %d. Not re-scored: %d. Already kicked "
             "off: %d."
             % (s["checked"], s["rescored"], s["moved"],
                s["no_material_change"], s["not_rescored"],
                s["skipped_kicked_off"]),
             "",
             "Flag-only: nothing was re-booked. A moved leg is a "
             "recommendation to review it before kickoff, not a new "
             "booking.",
             ""]
    moved = [r for r in report["legs"]
             if r.get("decision") == "rescored" and r.get("moved")]
    if moved:
        lines.append("### Moved legs")
        for r in moved:
            lines.append("- %s v %s — %s %s @%s: edge %.1f -> %.1f "
                         "(raw prob %.1f%% -> %.1f%%, delta %+.1f). "
                         "Missing: %s."
                         % (r.get("home"), r.get("away"), r.get("market"),
                            r.get("outcome"), r.get("odds"),
                            r.get("old_edge", 0.0) or 0.0,
                            r.get("new_edge", 0.0) or 0.0,
                            r.get("baseline_prob", 0.0) or 0.0,
                            r.get("new_prob", 0.0) or 0.0,
                            r.get("delta_points", 0.0) or 0.0,
                            ", ".join((r.get("missing_home") or [])
                                     + (r.get("missing_away") or []))
                            or "none"))
        lines.append("")
    rescored = [r for r in report["legs"]
                if r.get("decision") == "rescored" and not r.get("moved")]
    if rescored:
        lines.append("### Re-scored, still positive")
        for r in rescored:
            lines.append("- %s v %s — %s %s @%s: edge %.1f -> %.1f "
                         "(delta %+.1f)."
                         % (r.get("home"), r.get("away"), r.get("market"),
                            r.get("outcome"), r.get("odds"),
                            r.get("old_edge", 0.0) or 0.0,
                            r.get("new_edge", 0.0) or 0.0,
                            r.get("delta_points", 0.0) or 0.0))
        lines.append("")
    not_rescored = [r for r in report["legs"]
                    if r.get("decision") == "not_rescored"]
    if not_rescored:
        lines.append("### Not re-scored")
        for r in not_rescored:
            lines.append("- %s v %s — %s %s: %s"
                         % (r.get("home"), r.get("away"), r.get("market"),
                            r.get("outcome"), r.get("reason")))
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------

def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _read_verdicts(run_dir):
    """All verdict dicts from the run folder's analysis_results."""
    out = []
    folder = os.path.join(run_dir, "analysis_results")
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json") or name.endswith(".tmp"):
            continue
        try:
            data = _load_json(os.path.join(folder, name))
        except (OSError, ValueError):
            continue
        verdicts = data.get("verdicts") if isinstance(data, dict) else None
        if isinstance(verdicts, list):
            out.extend(v for v in verdicts if isinstance(v, dict))
    return out


def _read_slips(run_dir):
    """Booked legs from slips.json (empty list when absent)."""
    path = os.path.join(run_dir, "slips.json")
    if not os.path.isfile(path):
        return []
    try:
        data = _load_json(path)
    except (OSError, ValueError):
        return []
    slips = data.get("slips") if isinstance(data, dict) else None
    if not isinstance(slips, list):
        return []
    legs = []
    for slip in slips:
        if isinstance(slip, dict) and isinstance(slip.get("legs"), list):
            legs.extend(l for l in slip["legs"] if isinstance(l, dict))
    return legs


def _key(leg):
    return (str(leg.get("eventId") or ""),
            str(leg.get("market") or "").strip(),
            str(leg.get("outcome") or "").strip())


def main(argv=None, env=None):
    """CLI: re-run the lineup step for one run folder.

    Writes lineup_rerun_<date>.json into the run folder and prints
    the report text. Flag OFF still writes the flag_off report (so
    the run records the step was considered) and never touches
    verdicts or slips. Returns 0 on success, 2 on usage error.
    """
    parser = argparse.ArgumentParser(
        description="D-66 pre-kickoff lineup re-run (flag-only).")
    parser.add_argument("--run-dir", required=True,
                        help="dated run folder (e.g. daily-runs/2026-12-10)")
    parser.add_argument("--now", default=None,
                        help="ISO timestamp for 'now' (default: now UTC)")
    parser.add_argument("--lambdas", default=None,
                        help="JSON file: {eventId: [lambda_home, lambda_away]}")
    parser.add_argument("--prior-days", type=int, default=7,
                        help="prior days to build the expected-XI baseline from (default 7)")
    args = parser.parse_args(argv)
    env = os.environ if env is None else env

    run_dir = args.run_dir
    date = os.path.basename(os.path.normpath(run_dir))
    now = (datetime.fromisoformat(args.now) if args.now
           else datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    if not lineup_rerun_enabled(env):
        report = {"status": "flag_off", "flag": FLAG_ENV,
                  "reason": "flag off — board unchanged",
                  "date": date, "checked": 0, "legs": [], "summary": {},
                  "report_text": ""}
        out_path = os.path.join(run_dir, "lineup_rerun_%s.json" % date)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print("lineup re-run: flag off — nothing changed (%s)" % out_path)
        return 0

    verdicts = _read_verdicts(run_dir)
    by_key = {_key(v): v for v in verdicts}
    slips = _read_slips(run_dir)
    legs = []
    for leg in slips:
        # Enrich the booked leg with the verdict record (raw_prob,
        # value_edge) where the board carries it.
        merged = dict(by_key.get(_key(leg), {}))
        merged.update(leg)
        legs.append(merged)

    # Today's confirmed lineups (first choice: the livescore packet).
    packet_name = "livescore_packet_%s.json" % date
    packet_path = os.path.join(run_dir, packet_name)
    packet = _load_json(packet_path) if os.path.isfile(packet_path) else {}
    events_path = os.path.join(run_dir, "events.json")
    events = _load_json(events_path) if os.path.isfile(events_path) else []
    lineups_by_fixture = {}
    for event_id in (packet.get("livescore") or {}):
        lineups_by_fixture[event_id] = LF.lineups_from_livescore_packet(
            packet, event_id)

    # Expected-XI baseline from the previous N days' packets.
    xi_records = []
    parent = os.path.dirname(os.path.normpath(run_dir))
    for day in sorted(os.listdir(parent)) if os.path.isdir(parent) else []:
        if day >= date or len(xi_records) > 10000:
            continue
        prior_dir = os.path.join(parent, day)
        prior_packet = os.path.join(prior_dir, "livescore_packet_%s.json" % day)
        prior_events = os.path.join(prior_dir, "events.json")
        if not (os.path.isfile(prior_packet) and os.path.isfile(prior_events)):
            continue
        try:
            p = _load_json(prior_packet)
            e = _load_json(prior_events)
        except (OSError, ValueError):
            continue
        xi_records.extend(xi_records_from_packet(p, e, day))
    # Keep only the most recent N days of records.
    seen_days = sorted({r["date"] for r in xi_records}, reverse=True)
    keep_days = set(seen_days[:max(1, args.prior_days)])
    xi_records = [r for r in xi_records if r["date"] in keep_days]

    # Lambdas: explicit file, or the run folder's lambdas.json.
    lambdas = {}
    lambdas_path = args.lambdas or os.path.join(run_dir, "lambdas.json")
    if os.path.isfile(lambdas_path):
        try:
            raw = _load_json(lambdas_path)
            if isinstance(raw, dict):
                lambdas = {k: tuple(v) for k, v in raw.items()
                           if isinstance(v, (list, tuple)) and len(v) == 2}
        except (OSError, ValueError):
            lambdas = {}

    report = run_lineup_rerun(legs, lineups_by_fixture, xi_records,
                              lambdas, now, env=env)
    report["date"] = date
    report["run_dir"] = run_dir
    out_path = os.path.join(run_dir, "lineup_rerun_%s.json" % date)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(report.get("report_text") or "lineup re-run: %s" % report["status"])
    print("report: %s" % out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
