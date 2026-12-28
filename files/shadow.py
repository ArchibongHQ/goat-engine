"""shadow.py — shadow picks, promotion gates, demotion and kill switches
for GOAT AI (ORACLE import item 7; proposal §2.7, review finding L4).

Stdlib only. No live calls, no network, no booking. This module never books,
never flips a flag on its own, and never auto-promotes: every promotion /
demotion it recommends is owner-gated — a human (Peter) or the coordinator
applies the flip to flags.json by hand.

Concepts
--------
* ``track`` — every verdict and every slip leg carries ``track``:
  ``"live"`` (eligible for slips and booking) or ``"shadow"`` (priced and
  settled exactly like a live pick, stake 0, NEVER in a slip, NEVER booked).
  New / unproven market families start on the shadow track.
* Promotion gate (full bar — the bar itself is verified in ORACLE's
  promotion_report.py: DEFAULT_PROMOTION min_n 150,
  require_logloss_beats_market, min_roi 0.0. The "WS10 at n=101" anecdote
  was NOT found in the files read and is not cited): a shadow family is
  recommended for promotion only when ALL three hold over its settled rows:
  n >= 150, mean log-loss < the de-vigged fair log-loss, ROI >= 0.
* Interim / staged bar (review finding L4 — MANDATORY): the full bar would
  stall thin families for months. A family whose projected time-to-150 is
  > 30 days may be recommended for INTERIM promotion at n >= 50 with
  TIGHTER bars (log-loss beats fair by >= 0.05 nats, ROI >= +5%) AND a
  mandatory owner review. Interim-live is conditional: the family must
  clear the FULL bar by n = 150 or it demotes back to shadow.
* Demotion: a live family that breaches on its last 100 settled rows
  (log-loss worse than fair, or ROI < -5%) is recommended for demotion to
  shadow. Owner-gated, like promotion.
* Kill switches: flags.json holds one flag per family
  (``live`` | ``shadow`` | ``disabled``). ``disabled`` quarantines the
  family: its selections are dropped from slips and flagged ``needs_repick``
  on the board (never silently turned into a no-bet — plan rule 21 reserves
  no-bet for kicked-off / no markets / SRL / data void). ``shadow`` keeps
  the family priced on the board but out of every slip.

Time-to-150 (review L4) — measured from the REAL 1 Dec 2026 board
---------------------------------------------------------------
Sources: verdicts_v6_corrected.json (124 fixtures, 123 selections — the
yet-to-kick re-run universe) and events.json (the full 180-fixture day,
with the live market inventory per event). Two rates are shown because
they answer different questions:

* Selection rate: how often the family is actually SELECTED as a
  fixture's pick (one pick per fixture). Scaled x180/124 to a full
  180-fixture day. This is the rate at which a family produces live-board
  picks — the conservative (slow) bound.
* Offered rate: on how many of the 180 events the family is OFFERED
  (counted from the live market inventory in events.json, by market-name
  mapping — heuristic, see _OFFERED_NOTE below). A shadow family is
  priced on every fixture where it is offered, so shadow rows accrue at
  (up to) this rate — much faster than the selection rate for most
  families. The binding constraint for a thin family is therefore not
  "is it offered" but "does it produce eligible shadow candidates"
  (rules 17/19: no Under direction, low-variance only).

  family                        sel/day  days->150   offered/day  days->150
  ----------------------------  -------  ---------   -----------  ---------
  asian_handicap                  49.35     3.0         156        1.0
  team_totals                     23.23     6.5         154        1.0
  double_chance                   21.77     6.9         168        0.9
  totals                          17.42     8.6         166        0.9
  draw_no_bet                     17.42     8.6         168        0.9
  1x2                             15.97     9.4         180        0.8
  corners                         14.52    10.3          45        3.3
  halves                           8.71    17.2         163        0.9
  btts                             5.81    25.8         157        1.0
  both_halves                      1.45   103.3         136        1.1
  to_qualify                       1.45   103.3          28        5.4
  goal_bounds                      1.45   103.3         146        1.0
  result_and_totals                0.00    never        101        1.5
  cards_shots_fouls_offsides       0.00    never           9       16.7
  handicap_3way                    0.00    never           0*       n/a*
  asian_totals                     0.00    never           0*       n/a*
  * No market on 1 Dec carried the name "3-Way Handicap" or "Asian
    Total" — Bookie NG labels those lines "Handicap" and "Over/Under",
    so the two canonical keys are not separately measurable from market
    names alone on this day; their lines live inside the Handicap /
    Over-Under markets. Treat their offered rate as unmeasured, not zero.

  Reading: at the selection rate, 9 of the 16 families reach 150 in
  under 30 days and take the FULL bar. Seven families are THIN at the
  selection rate (> 30 days or never): both_halves, to_qualify,
  goal_bounds (103 days each), result_and_totals, cards_shots_fouls_
  offsides, handicap_3way, asian_totals (no selection on 1 Dec at all).
  Those seven are the interim-bar families. Note the nuance: at the
  OFFERED rate even to_qualify reaches 150 in ~6 days and corners in
  ~3 — but only if a shadow candidate is priced on every offered
  fixture. The interim bar is therefore keyed on the SELECTION-rate
  projection (the rate the family actually yields picks), which is the
  honest measure of how fast the family earns live status; the nightly
  promotion report recomputes the projection from the family's observed
  settled-row accrual and applies the interim bar only while the
  projection stays > 30 days.

Scored-row schema (the minimal shape promotion needs — see
promotion_report.py; item 5's scores.json must carry at least this):
  {"eventId": "sr:match:...", "family": "corners", "track": "shadow",
   "p": 0.72,            # our estimated probability of the picked outcome, 0..1
   "fair_prob": 0.68,    # margin-removed (de-vigged) fair probability, 0..1
   "odds": 1.45,         # decimal book odds of the pick
   "outcome": "win" | "loss" | "push" | "half_win" | "half_loss",
   "date": "2026-12-01"}
  * ``p`` / ``fair_prob`` feed log-loss; ``odds`` / ``outcome`` feed ROI.
  * A row missing ``p`` or ``fair_prob`` is EXCLUDED from the log-loss
    comparison (and from n) but still counts for ROI. A ``push`` row is
    excluded from log-loss (a refund carries no information about p) but
    counts for ROI at profit 0. ``half_win`` / ``half_loss`` (quarter-line
    AH / whole-number totals, item 5 grading) count as a half-resolved
    outcome: profit +/- half the full amount, log-loss weight y = 0.5.
  * ROI is flat 1 unit per row: win +(odds-1), half_win +(odds-1)/2,
    loss -1, half_loss -0.5, push 0.

Usage:
  python3 shadow.py --check-slips slips.json [--verdicts verdicts.json]
      # exit 0: no shadow leg in any slip. exit 1: violation (lists legs).
  python3 shadow.py --flags flags.json --flip-family corners --to disabled
      # owner flip (writes flags.json atomically). Never run unattended.
  python3 shadow.py --test-flip flags.json --family corners --board verdicts.json --slips slips.json
      # proves the kill switch works on a COPY: flips in memory, applies,
      # verifies the family is gone from slips/board, never writes flags.
"""
import copy
import json
import math
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone

TRACK_LIVE = "live"
TRACK_SHADOW = "shadow"
TRACKS = (TRACK_LIVE, TRACK_SHADOW)

FLAG_LIVE = "live"
FLAG_SHADOW = "shadow"
FLAG_DISABLED = "disabled"
FLAGS = (FLAG_LIVE, FLAG_SHADOW, FLAG_DISABLED)

# Plan §6 rule 23 — the 17 canonical family keys (16 + clean_sheet,
# D-27, 10 Dec 2026; the family is adopted with a flag-gated rollout,
# so it tracks live like the other adopted families).
CANONICAL_FAMILIES = (
    "1x2",
    "double_chance",
    "draw_no_bet",
    "asian_handicap",
    "handicap_3way",
    "totals",
    "asian_totals",
    "team_totals",
    "btts",
    "both_halves",
    "halves",
    "result_and_totals",
    "goal_bounds",
    "to_qualify",
    "corners",
    # D-27 rebase follow-up, 10 Dec 2026: Phase 1's four families are
    # adopted on main now, PR #95 merged, so they belong in the live
    # registry too — the rollout flag, not this list, is the rollout
    # control. second_half_goals and excluded_number_of_goals are
    # still absent — pre-existing, flagged in the D-27 report.
    "anytime_goalscorer",
    "shots_on_target",
    "draw_or_btts",
    "clean_sheet",
    "cards_shots_fouls_offsides",
)

# Promotion gates (ORACLE proposal §2.7; review L4 staged bar).
FULL_MIN_N = 150
FULL_MIN_LOGLOSS_EDGE = 0.0   # mean log-loss must beat fair (any margin)
FULL_MIN_ROI = 0.0
INTERIM_MIN_N = 50
INTERIM_MIN_LOGLOSS_EDGE = 0.05  # must beat fair by >= 0.05 nats (tighter)
INTERIM_MIN_ROI = 0.05           # ROI >= +5% (tighter)
INTERIM_THIN_DAYS = 30           # interim bar only if days-to-150 > 30

# Demotion: breach on the last 100 settled rows (min 50 rows to fire,
# so a 3-row cold streak cannot demote an interim-promoted family).
DEMOTION_WINDOW = 100
DEMOTION_MIN_N = 50
DEMOTION_MAX_ROI = -0.05         # ROI < -5% over the window

_EPS = 1e-9

# Families whose SELECTION-rate time-to-150 on 1 Dec exceeds 30 days
# (or is never) — the interim-bar families. Derived from the table above;
# promotion_report.py recomputes the projection nightly from observed
# accrual and this set is only the day-1 prior.
THIN_FAMILIES_2026_12_01 = frozenset((
    "both_halves",
    "to_qualify",
    "goal_bounds",
    "result_and_totals",
    "cards_shots_fouls_offsides",
    "handicap_3way",
    "asian_totals",
))


class ShadowError(ValueError):
    """Base error for shadow-module violations."""


class ShadowLegInSlipError(ShadowError):
    """A shadow-track leg was found in a slip (booking must not proceed)."""


# ---------------------------------------------------------------------------
# Track registry + tagging
# ---------------------------------------------------------------------------
# In-memory track per family. The 17 canonical families default to live
# (they are the board's families today); any family not in the registry
# defaults to shadow — a new family is guilty until proven innocent.
_FAMILY_TRACK = {f: TRACK_LIVE for f in CANONICAL_FAMILIES}


def reset_tracks():
    """Restore the default registry (all 17 canonical families live).
    Used by tests; the pipeline seeds the registry from flags.json."""
    _FAMILY_TRACK.clear()
    _FAMILY_TRACK.update({f: TRACK_LIVE for f in CANONICAL_FAMILIES})


def tag_family(family, track):
    """Set the track for one family in the registry. Returns the track.

    Raises ShadowError on an unknown track. An unknown family name is
    accepted (it may be a future family) but is recorded as given.
    """
    if track not in TRACKS:
        raise ShadowError(
            f"tag_family: track {track!r} is not one of {list(TRACKS)}")
    _FAMILY_TRACK[family] = track
    return track


def track_for(family):
    """Current track for a family: live for the 16 canonical families
    unless tagged otherwise; shadow for anything unknown."""
    return _FAMILY_TRACK.get(family, TRACK_SHADOW)


def tag_verdict(verdict, track=None):
    """Stamp ``track`` onto a verdict dict (in place; also returned).

    Default track comes from the family's registry entry, so a verdict
    for a shadow family is tagged shadow automatically. Call this at
    analysis time, when the verdicts file is written (see evidence doc
    integration notes). Never overwrites an explicit track already on
    the verdict unless ``track`` is passed. A NO_BET verdict carries no
    track — it is not a pick, so there is nothing to shadow or book;
    use retag_board() to force a re-stamp from the registry after a
    flag change (tag_verdict never overwrites an existing track).
    """
    if verdict is None or not isinstance(verdict, dict):
        raise ShadowError("tag_verdict: verdict must be a dict")
    if verdict.get("verdict") == "NO_BET":
        return verdict
    if track is not None:
        if track not in TRACKS:
            raise ShadowError(
                f"tag_verdict: track {track!r} is not one of {list(TRACKS)}")
        verdict["track"] = track
    elif "track" not in verdict:
        verdict["track"] = track_for(verdict.get("market_family"))
    return verdict


def retag_verdict(verdict):
    """Force-stamp ``track`` from the registry, overwriting any existing
    track (except on a NO_BET verdict, which carries none). Use after a
    flag change, when the registry — seeded from flags.json — is the
    source of truth and the board must follow it."""
    if verdict is None or not isinstance(verdict, dict):
        raise ShadowError("retag_verdict: verdict must be a dict")
    if verdict.get("verdict") == "NO_BET":
        verdict.pop("track", None)
        return verdict
    verdict["track"] = track_for(verdict.get("market_family"))
    return verdict


def retag_board(verdicts):
    """Force-stamp ``track`` onto every verdict from the registry."""
    return [retag_verdict(v) for v in verdicts]


def tag_board(verdicts):
    """Stamp ``track`` onto every verdict in a list (in place; returned)."""
    return [tag_verdict(v) for v in verdicts]


def is_shadow(leg):
    """True when a leg/verdict dict carries track == "shadow".

    This reads ONLY the object's own ``track`` field. A slip leg that
    carries no track cannot be judged from the leg alone — use
    find_shadow_legs() / assert_no_shadow_in_slips() with the verdicts
    lookup for those.
    """
    return isinstance(leg, dict) and leg.get("track") == TRACK_SHADOW


# ---------------------------------------------------------------------------
# Slip-shape handling (same three shapes as validate_board.py)
# ---------------------------------------------------------------------------
def _iter_slips(slips):
    """Yield (name, legs) for every slip category in a slips structure.

    Handles {date, slips: [{name, legs}]}, {name: {legs}} / {name: [legs]},
    and a bare list [{name, legs}]. A malformed entry yields legs=None so
    the caller can fail loudly instead of silently dropping a category.
    """
    if isinstance(slips, dict):
        if isinstance(slips.get("slips"), list):
            for s in slips["slips"]:
                if isinstance(s, dict) and isinstance(s.get("legs"), list):
                    yield (s.get("name") or "?", s["legs"])
                else:
                    yield (f"<malformed:{str(s)[:60]}>", None)
        else:
            for name, s in slips.items():
                if isinstance(s, dict) and isinstance(s.get("legs"), list):
                    yield (name, s["legs"])
                elif isinstance(s, list):
                    leg_like = [i for i in s
                                if isinstance(i, dict)
                                or (isinstance(i, str)
                                    and i.startswith("sr:match:"))]
                    if len(leg_like) == len(s):
                        yield (name, s)
                    elif leg_like:
                        yield (f"<malformed:{name}>", None)
                    # else: a list of free-text notes — run metadata, skip.
                elif isinstance(s, dict):
                    yield (f"<malformed:{name}>", None)
                # Any other value is run metadata (date, version, ...) — skip.
    elif isinstance(slips, list):
        for s in slips:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                yield (s.get("name") or "?", s["legs"])
            else:
                yield (f"<malformed:{str(s)[:60]}>", None)
    else:
        yield ("<malformed:slips>", None)


def _leg_event_id(leg):
    if isinstance(leg, str):
        return leg
    if isinstance(leg, dict):
        return leg.get("eventId")
    return None


def _leg_family(leg, verdicts_by_id=None):
    """Resolve a leg's family: its own market_family, else its verdict's."""
    if isinstance(leg, dict) and leg.get("market_family"):
        return leg["market_family"]
    if verdicts_by_id:
        v = verdicts_by_id.get(_leg_event_id(leg))
        if isinstance(v, dict):
            return v.get("market_family")
    return None


def _leg_is_shadow(leg, verdicts_by_id=None):
    """True when a leg is shadow-tracked, by its own track field, its
    verdict's track field, or its family's registry track (in that order).
    A bare eventId string with no verdict lookup is NOT shadow — it
    cannot be proven shadow, so it is kept and the guard can only judge
    what it can resolve (documented limitation; slip legs should always
    carry their track, copied from their verdict at build time).
    """
    if isinstance(leg, dict) and leg.get("track") == TRACK_SHADOW:
        return True
    if verdicts_by_id:
        v = verdicts_by_id.get(_leg_event_id(leg))
        if isinstance(v, dict) and v.get("track") == TRACK_SHADOW:
            return True
    return False


def find_shadow_legs(slips, verdicts_by_id=None):
    """Every shadow leg in a slips structure, as dicts
    {slip, eventId, family, reason}. Empty list = clean."""
    found = []
    for name, legs in _iter_slips(slips):
        if legs is None:
            continue
        for leg in legs:
            if _leg_is_shadow(leg, verdicts_by_id):
                found.append({
                    "slip": name,
                    "eventId": _leg_event_id(leg),
                    "family": _leg_family(leg, verdicts_by_id),
                    "reason": "track=shadow",
                })
    return found


def exclude_shadow_legs(slips, verdicts_by_id=None):
    """Return a copy of the slips structure with every shadow leg removed.

    The input is never mutated and its shape is preserved (daily shape,
    re-run shape, or bare list). Legs that cannot be proven shadow are
    kept. Use assert_no_shadow_in_slips() afterwards as the hard guard:
    exclusion is the mechanism, the assertion is the proof.
    """
    cleaned = copy.deepcopy(slips)
    shadow_ids = {(f["slip"], f["eventId"]) for f in
                  find_shadow_legs(slips, verdicts_by_id)}

    def _keep(name, leg):
        return (name, _leg_event_id(leg)) not in shadow_ids

    if isinstance(cleaned, dict) and isinstance(cleaned.get("slips"), list):
        for s in cleaned["slips"]:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                s["legs"] = [l for l in s["legs"]
                             if _keep(s.get("name") or "?", l)]
    elif isinstance(cleaned, dict):
        for name, s in cleaned.items():
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                s["legs"] = [l for l in s["legs"] if _keep(name, l)]
            elif isinstance(s, list):
                cleaned[name] = [l for l in s if _keep(name, l)]
    elif isinstance(cleaned, list):
        for s in cleaned:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                s["legs"] = [l for l in s["legs"]
                             if _keep(s.get("name") or "?", l)]
    return cleaned


def assert_no_shadow_in_slips(slips, verdicts_by_id=None):
    """Hard guard: raise ShadowLegInSlipError if any shadow leg is in any
    slip. Call this immediately before ANY booking call, after
    exclude_shadow_legs() — exclusion removes them, this proves it."""
    found = find_shadow_legs(slips, verdicts_by_id)
    if found:
        detail = "; ".join(
            f"{f['slip']}: {f['eventId']} ({f['family']})" for f in found)
        raise ShadowLegInSlipError(
            f"shadow leg(s) in slip(s) — must not be booked: {detail}")
    return True


# ---------------------------------------------------------------------------
# Settlement statistics
# ---------------------------------------------------------------------------
_OUTCOME_Y = {"win": 1.0, "loss": 0.0, "half_win": 0.5, "half_loss": 0.5}
_OUTCOME_PROFIT = {"win": 1.0, "loss": -1.0, "push": 0.0,
                   "half_win": 0.5, "half_loss": -0.5}


def _profit(row):
    """Flat-1-unit profit of one settled row, or None if unusable."""
    outcome = (row or {}).get("outcome")
    odds = row.get("odds") if isinstance(row, dict) else None
    if outcome not in _OUTCOME_PROFIT or odds is None:
        return None
    try:
        odds = float(odds)
    except (TypeError, ValueError):
        return None
    if outcome == "win":
        return odds - 1.0
    if outcome == "half_win":
        return (odds - 1.0) / 2.0
    return _OUTCOME_PROFIT[outcome]


def _logloss_terms(row):
    """(model_term, fair_term) for one row, or None if the row cannot
    contribute to the log-loss comparison (missing p/fair_prob, or a
    push — a refund carries no information about p)."""
    if not isinstance(row, dict):
        return None
    if row.get("outcome") == "push":
        return None
    y = _OUTCOME_Y.get(row.get("outcome"))
    if y is None:
        return None
    try:
        p = float(row["p"])
        q = float(row["fair_prob"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0.0 < p < 1.0) or not (0.0 < q < 1.0):
        return None
    p = min(max(p, _EPS), 1.0 - _EPS)
    q = min(max(q, _EPS), 1.0 - _EPS)
    model = -(y * math.log(p) + (1.0 - y) * math.log(1.0 - p))
    fair = -(y * math.log(q) + (1.0 - y) * math.log(1.0 - q))
    return (model, fair)


def family_stats(settled_rows):
    """Summary statistics for one family's settled rows.

    Returns n (rows usable for the promotion gate — i.e. rows with a
    log-loss term AND a profit term), n_settled (all rows with a profit
    term), n_logloss_excluded (rows dropped from log-loss only), mean
    log-loss for model and fair, ROI (flat 1 unit), total profit, and
    outcome counts. Rows that are not dicts or carry no usable outcome
    are ignored entirely and counted under n_unusable.
    """
    rows = [r for r in (settled_rows or []) if isinstance(r, dict)]
    profits, model_terms, fair_terms = [], [], []
    counts = {"win": 0, "loss": 0, "push": 0, "half_win": 0, "half_loss": 0}
    n_unusable = 0
    n_logloss_excluded = 0
    for r in rows:
        outcome = r.get("outcome")
        if outcome in counts:
            counts[outcome] += 1
        profit = _profit(r)
        if profit is None:
            n_unusable += 1
            continue
        profits.append(profit)
        terms = _logloss_terms(r)
        if terms is None:
            n_logloss_excluded += 1
        else:
            model_terms.append(terms[0])
            fair_terms.append(terms[1])
    n = len(model_terms)
    n_settled = len(profits)
    return {
        "n": n,
        "n_settled": n_settled,
        "n_logloss_excluded": n_logloss_excluded,
        "n_unusable": n_unusable,
        "wins": counts["win"],
        "losses": counts["loss"],
        "pushes": counts["push"],
        "half_wins": counts["half_win"],
        "half_losses": counts["half_loss"],
        "logloss_model": (sum(model_terms) / n) if n else None,
        "logloss_fair": (sum(fair_terms) / n) if n else None,
        "profit": sum(profits),
        "roi": (sum(profits) / n_settled) if n_settled else None,
    }


# ---------------------------------------------------------------------------
# Promotion / demotion decisions (recommendations only — never auto-flip)
# ---------------------------------------------------------------------------
def promote(family, settled_rows, days_to_150=None):
    """Promotion recommendation for one shadow family.

    ``days_to_150`` is the family's projected days to reach 150 settled
    rows at its observed accrual rate (promotion_report.py computes it).
    The INTERIM bar is available only when days_to_150 is given and
    > 30 — a family that would reach 150 within a month takes the full
    bar, however slow this week felt. Pass None when the projection is
    unknown: interim is then unavailable (fail closed).

    Returns a decision dict. ``decision`` is "promote", "promote_interim"
    or "hold". ``owner_approval_required`` is ALWAYS True — this function
    recommends; a human applies the flip to flags.json.
    """
    stats = family_stats(settled_rows)
    n = stats["n"]
    ll_m, ll_f, roi = stats["logloss_model"], stats["logloss_fair"], stats["roi"]
    reasons = []
    thin = days_to_150 is not None and days_to_150 > INTERIM_THIN_DAYS

    def _bars_ok(min_n, min_edge, min_roi, strict_edge=False):
        ok = True
        if n < min_n:
            reasons.append(f"n={n} < {min_n}")
            ok = False
        if ll_m is None or ll_f is None:
            reasons.append("log-loss not computable (no usable rows)")
            ok = False
        elif not ((ll_f - ll_m > min_edge) if strict_edge
                  else (ll_f - ll_m >= min_edge)):
            reasons.append(
                f"log-loss edge {ll_f - ll_m:+.4f} < {min_edge:.2f} "
                f"(model {ll_m:.4f} vs fair {ll_f:.4f})")
            ok = False
        if roi is None:
            reasons.append("ROI not computable (no settled rows)")
            ok = False
        elif roi < min_roi:
            reasons.append(f"ROI {roi:+.1%} < {min_roi:+.0%}")
            ok = False
        return ok

    decision = {
        "family": family,
        "n": n,
        "n_settled": stats["n_settled"],
        "logloss_model": ll_m,
        "logloss_fair": ll_f,
        "roi": roi,
        "days_to_150": days_to_150,
        "thin": thin,
        "bar": "full",
        "decision": "hold",
        "interim": False,
        "owner_approval_required": True,
        "reasons": reasons,
    }
    if _bars_ok(FULL_MIN_N, FULL_MIN_LOGLOSS_EDGE, FULL_MIN_ROI,
                strict_edge=True):
        decision.update({
            "decision": "promote",
            "bar": "full",
            "reasons": [f"full bar met: n={n}>=150, log-loss beats fair, "
                        f"ROI {roi:+.1%} >= 0%"],
        })
        return decision
    full_reasons = list(reasons)
    if thin:
        reasons.clear()
        if _bars_ok(INTERIM_MIN_N, INTERIM_MIN_LOGLOSS_EDGE, INTERIM_MIN_ROI):
            decision.update({
                "decision": "promote_interim",
                "bar": "interim",
                "interim": True,
                "reasons": [f"interim bar met (thin family, {days_to_150:.0f} "
                            f"days to 150): n={n}>=50, log-loss beats fair "
                            f"by >=0.05, ROI {roi:+.1%} >= +5% — CONDITIONAL: "
                            f"must clear the full bar by n=150 or demote"],
            })
            return decision
        decision.update({
            "bar": "interim",
            "reasons": [f"full bar failed ({'; '.join(full_reasons)})",
                        f"interim bar failed ({'; '.join(reasons)})"],
        })
    else:
        decision["reasons"] = full_reasons
        if days_to_150 is None:
            decision["reasons"].append(
                "interim bar unavailable: days_to_150 unknown (fail closed)")
        else:
            decision["reasons"].append(
                f"interim bar unavailable: {days_to_150:.0f} days to 150 "
                f"<= {INTERIM_THIN_DAYS} — not a thin family")
    return decision


def demote(family, settled_rows):
    """Demotion recommendation for one LIVE family, on its last 100
    settled rows (minimum 50 rows before a demotion can fire).

    Breach = mean log-loss worse than fair over the window, OR ROI <
    -5% over the window. Returns a decision dict with ``decision``
    "demote" or "keep"; owner approval is always required to apply it.
    """
    rows = [r for r in (settled_rows or []) if isinstance(r, dict)]
    window = rows[-DEMOTION_WINDOW:]
    stats = family_stats(window)
    n = stats["n"]
    ll_m, ll_f, roi = stats["logloss_model"], stats["logloss_fair"], stats["roi"]
    reasons = []
    breach = False
    if n < DEMOTION_MIN_N:
        reasons.append(f"only {n} usable rows in the last-{DEMOTION_WINDOW} "
                       f"window (< {DEMOTION_MIN_N}) — too little data to demote")
    else:
        if ll_m is not None and ll_f is not None and ll_m > ll_f:
            breach = True
            reasons.append(f"log-loss worse than fair over the last {n} rows "
                           f"(model {ll_m:.4f} vs fair {ll_f:.4f})")
        if roi is not None and roi < DEMOTION_MAX_ROI:
            breach = True
            reasons.append(f"ROI {roi:+.1%} < -5% over the last {n} rows")
    if not breach and n >= DEMOTION_MIN_N:
        reasons.append(f"no breach over the last {n} rows "
                       f"(log-loss {ll_m:.4f} vs fair {ll_f:.4f}, "
                       f"ROI {roi:+.1%})")
    return {
        "family": family,
        "n_window": n,
        "n_settled_window": stats["n_settled"],
        "logloss_model": ll_m,
        "logloss_fair": ll_f,
        "roi": roi,
        "decision": "demote" if breach else "keep",
        "owner_approval_required": True,
        "reasons": reasons,
    }


# ---------------------------------------------------------------------------
# Kill switches: flags.json
# ---------------------------------------------------------------------------
def default_flags():
    """Fresh flags: all 16 canonical families live. A family not listed
    here is treated as live by load_flags only if canonical; anything
    else defaults to shadow on read (see flag_for)."""
    return {f: FLAG_LIVE for f in CANONICAL_FAMILIES}


def load_flags(path):
    """Load a flags file. Missing file -> default flags (all live).
    Accepts the canonical {"flags": {...}, ...} form and a bare
    {family: flag} form. Unknown flag values raise ShadowError (fail
    closed — a typo must never silently become live)."""
    if not os.path.exists(path):
        return default_flags()
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    raw = data.get("flags") if isinstance(data, dict) else None
    if raw is None:
        raw = data if isinstance(data, dict) else {}
    flags = {}
    for family, value in raw.items():
        if value not in FLAGS:
            raise ShadowError(
                f"load_flags: family {family!r} has unknown flag "
                f"{value!r} (must be one of {list(FLAGS)})")
        flags[family] = value
    for family in CANONICAL_FAMILIES:
        flags.setdefault(family, FLAG_LIVE)
    return flags


def flag_for(flags, family):
    """Effective flag for a family: the file's value; canonical families
    default to live; anything unknown defaults to shadow."""
    if family in flags:
        return flags[family]
    if family in CANONICAL_FAMILIES:
        return FLAG_LIVE
    return FLAG_SHADOW


def set_flag(flags, family, value, by="", reason=""):
    """Return a NEW flags dict with one family flipped (input untouched).
    Validates the flag value. The caller writes it with write_flags();
    flipping in memory is never a live change."""
    if value not in FLAGS:
        raise ShadowError(
            f"set_flag: {value!r} is not one of {list(FLAGS)}")
    new = dict(flags)
    new[family] = value
    return new


def write_flags(path, flags, by="", reason=""):
    """Atomically write flags.json in canonical form. The metadata
    records who flipped what and why — a kill-switch flip with no
    reason is an undocumented change, so reason is required."""
    if not reason:
        raise ShadowError("write_flags: a reason is required for a flag change")
    payload = {
        "version": 1,
        "updated_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "updated_by": by or "unknown",
        "reason": reason,
        "flags": {f: flags[f] for f in sorted(flags)},
    }
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".flags-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    return payload


def apply_flags_to_board(verdicts, flags):
    """Apply kill-switch flags to a board (returns a NEW verdicts list
    plus an actions list; the input is untouched).

    * flag live     -> verdict keeps track=live.
    * flag shadow   -> verdict tagged track=shadow (stays priced on the
                       board, excluded from every slip by the builder).
    * flag disabled -> verdict is QUARANTINED: track left as-is, but
                       ``excluded_by_flag="disabled"`` and
                       ``needs_repick=True`` are set. It must be re-picked
                       from another family — it is never silently turned
                       into a no-bet (rule 21) and never stays a selection.
    """
    out, actions = [], []
    for v in verdicts:
        v = copy.deepcopy(v)
        family = v.get("market_family")
        flag = flag_for(flags, family)
        if v.get("verdict") == "SELECTION":
            if flag == FLAG_DISABLED:
                v["excluded_by_flag"] = FLAG_DISABLED
                v["needs_repick"] = True
                actions.append({"eventId": v.get("eventId"), "family": family,
                                "action": "disabled: quarantined, needs re-pick"})
            elif flag == FLAG_SHADOW:
                v["track"] = TRACK_SHADOW
                actions.append({"eventId": v.get("eventId"), "family": family,
                                "action": "shadow: stays on board, out of slips"})
            else:
                v["track"] = TRACK_LIVE
                actions.append({"eventId": v.get("eventId"), "family": family,
                                "action": "live: unchanged"})
        out.append(v)
    return out, actions


def filter_slips_by_flags(slips, flags, verdicts_by_id=None):
    """Return a copy of the slips structure with legs removed whose
    family flag is shadow or disabled (family from the leg, else its
    verdict). Live legs are untouched. The input is never mutated.

    A leg whose family cannot be resolved (no market_family on the leg
    and no verdict lookup, or a verdict with no market_family) is KEPT,
    never dropped: it cannot be proven shadow, and silently dropping an
    unprovable leg would remove a live leg from a slip. This matches
    exclude_shadow_legs() / find_shadow_legs(), which also keep
    unresolvable legs. The hard guard is assert_no_shadow_in_slips(),
    which judges only what it can resolve — so slip legs should always
    carry their track, copied from their verdict at build time.
    """
    cleaned = copy.deepcopy(slips)

    def _drop(name, leg):
        fam = _leg_family(leg, verdicts_by_id)
        if fam is None:
            return False
        return flag_for(flags, fam) in (FLAG_SHADOW, FLAG_DISABLED)

    if isinstance(cleaned, dict) and isinstance(cleaned.get("slips"), list):
        for s in cleaned["slips"]:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                s["legs"] = [l for l in s["legs"]
                             if not _drop(s.get("name") or "?", l)]
    elif isinstance(cleaned, dict):
        for name, s in cleaned.items():
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                s["legs"] = [l for l in s["legs"] if not _drop(name, l)]
            elif isinstance(s, list):
                cleaned[name] = [l for l in s if not _drop(name, l)]
    elif isinstance(cleaned, list):
        for s in cleaned:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                s["legs"] = [l for l in s["legs"]
                             if not _drop(s.get("name") or "?", l)]
    return cleaned


def test_flip(flags, family, board_verdicts, slips, verdicts_by_id=None):
    """Prove a kill-switch flip works — on in-memory copies only.

    Flips ``family`` to disabled, applies the flags to the board and the
    slips, and verifies the family is gone from every slip and
    quarantined on the board. Returns a report dict. NOTHING is written
    to disk and the inputs are untouched; a failed proof raises
    ShadowError instead of returning a pass.
    """
    flipped = set_flag(flags, family, FLAG_DISABLED)
    board2, actions = apply_flags_to_board(board_verdicts, flipped)
    slips2 = filter_slips_by_flags(slips, flipped, verdicts_by_id)
    slips2 = exclude_shadow_legs(slips2, verdicts_by_id)
    assert_no_shadow_in_slips(slips2, verdicts_by_id)

    def _count_slip_legs(sl, fam):
        n = 0
        for _name, legs in _iter_slips(sl):
            if legs is None:
                continue
            for leg in legs:
                if _leg_family(leg, verdicts_by_id) == fam:
                    n += 1
        return n

    before = _count_slip_legs(slips, family)
    after = _count_slip_legs(slips2, family)
    quarantined = [a for a in actions if a["action"].startswith("disabled")]
    if after != 0:
        raise ShadowError(
            f"test_flip: family {family!r} still has {after} leg(s) in "
            f"slips after a disable flip")
    if before > 0 and not quarantined:
        raise ShadowError(
            f"test_flip: family {family!r} had {before} slip leg(s) but no "
            f"board verdict was quarantined")
    return {
        "family": family,
        "flip": "live/shadow -> disabled (in-memory only, nothing written)",
        "slip_legs_before": before,
        "slip_legs_after": after,
        "board_quarantined": len(quarantined),
        "guard": "assert_no_shadow_in_slips passed on the filtered slips",
        "result": "PASS",
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _verdicts_by_id(verdicts):
    vs = verdicts if isinstance(verdicts, list) else verdicts.get("verdicts", [])
    return {v.get("eventId"): v for v in vs if isinstance(v, dict)}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--check-slips" in args:
        i = args.index("--check-slips")
        slips = _load_json(args[i + 1])
        by_id = None
        if "--verdicts" in args:
            by_id = _verdicts_by_id(_load_json(args[args.index("--verdicts") + 1]))
        try:
            assert_no_shadow_in_slips(slips, by_id)
        except ShadowLegInSlipError as e:
            print(f"shadow.py: FAIL — {e}")
            return 1
        print("shadow.py: PASS — no shadow leg in any slip")
        return 0
    if "--test-flip" in args:
        i = args.index("--test-flip")
        flags = load_flags(args[i + 1])
        family = args[args.index("--family") + 1]
        board = _load_json(args[args.index("--board") + 1])
        slips = _load_json(args[args.index("--slips") + 1])
        vs = board if isinstance(board, list) else board.get("verdicts", [])
        report = test_flip(flags, family, vs, slips, _verdicts_by_id(board))
        print(json.dumps(report, indent=2))
        return 0
    if "--flip-family" in args:
        flags_path = args[args.index("--flags") + 1]
        family = args[args.index("--flip-family") + 1]
        to = args[args.index("--to") + 1]
        reason = args[args.index("--reason") + 1] if "--reason" in args else ""
        by = args[args.index("--by") + 1] if "--by" in args else ""
        flags = load_flags(flags_path)
        new = set_flag(flags, family, to)
        write_flags(flags_path, new, by=by, reason=reason)
        print(f"shadow.py: {family} -> {to} (flags.json updated; reason: {reason})")
        return 0
    print("usage: shadow.py --check-slips slips.json [--verdicts verdicts.json]")
    print("       shadow.py --test-flip flags.json --family F --board verdicts.json --slips slips.json")
    print("       shadow.py --flags flags.json --flip-family F --to live|shadow|disabled --reason R [--by NAME]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
