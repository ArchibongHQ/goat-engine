#!/usr/bin/env python3
"""reprice.py — F5c pre-kickoff re-price at booking time.

The booking path (`book_slips_api.py::bind_leg`) already re-fetches the
live SportyBet price for every leg and records it beside the morning
(analysed) price — but it performs NO comparison: the live price is
booked as-is ("Book at live price", `book_slips_api.py` docstring).
This module is the re-check that was missing. It is pure and stdlib
only: no network, no DB, no odds fetching of its own. The caller
supplies the three prices; this module decides.

Inputs per leg:
  morning_odds  — the odds the morning run analysed (`leg["odds"]`,
                  recorded as `_analysed_odds` by the booker).
  live_odds     — the odds the booker just bound (`selection["odds"]`).
  fair_close    — the Pinnacle fair (de-vigged) close for the leg's
                  outcome, when F5a has one (run-folder
                  `sharp_closing.json`, `fair_odds[outcome]`, 1X2
                  only today). None when unavailable — the common
                  case until F5a's live sampling lands.

Decision (one of keep / reprice / drop):
  * live < fair_close            -> DROP. The live price is worse than
    the sharp fair price: sharp edge (live/fair - 1) is negative, so
    the edge the morning pick was built on is gone at the live price.
    Reason: "repriced_below_fair_close".
  * live < morning (and not dropped) -> REPRICE. Book at the live
    odds and record the shortening + the CLV impact; the leg still
    books. Reason: "shortened_toward_fair_close" (fair known) or
    "shortened_vs_morning_no_fair_close" (fair unknown).
  * otherwise                    -> KEEP. Book at the live odds, no
    shortening to report.

Drop rule, stated plainly (this is the F5c/F13 landing-record rule):
  a leg is dropped ONLY when a fair close exists and the live price
  has fallen below it, OR when the lineup feed reports an adverse
  lineup shift against the picked side (see below) and the live price
  has shortened at all vs the morning price. Shortening alone, with
  no fair close and no adverse lineup, NEVER drops a leg — without a
  fair reference the edge may still be positive, and this module does
  not guess. A drop here is a BOOKING decision (the market moved
  after the board was built; the board itself stands unchanged) — it
  is NOT the D1 gate (no-positive-edge -> No bet, decided after F7)
  and must never be presented as one. Every drop is logged with the
  three prices, the reason, and the fair-close source, in the booking
  log's `unmatched` entry for the leg.

Lineup input (F13): `lineup_shift_against_pick` is the D20-shrunk
net lambda shift (goals) against the picked side, as computed by
`lineup_feed.net_lineup_shift()` — already passed through
`shrink_lineup_adjustment()` (10% keep). It is negative when the
picked side lost structure. The drop threshold
LINEUP_DROP_SHIFT = 0.015 goals is the shrunk size of ONE missing
core starter at the AI Mode nominal 0.15 xG (0.15 * 0.10 = 0.015);
it is a Loop-tunable parameter, not a fitted value. The threshold is
set knowing the shrink — see the D20 tension note in the landing
record. This module does NOT re-derive the pick probability from the
adjusted lambda: the booking path carries no lambda and no goals
model (slip legs carry odds + raw_prob only), so a re-derivation
belongs to a pre-kickoff re-analysis step, not to the booker. The
lineup signal enters the re-price as a drop-condition input only.

Fail-open everywhere: missing or invalid odds, a missing fair close,
or a malformed sharp_closing.json all yield "keep" (today's
behaviour) with the reason recorded — a re-price failure must never
block a booking. A fair close is NEVER invented: missing is
not_available, never zero.

CLV arithmetic is ORACLE's, verbatim: clv_log = log(odds_taken /
odds_close); sharp edge = live_odds / fair_close - 1. (Same forms as
`clv.py::sharp_clv_for_pick` / `oracle_clv.clv_log`; this module
re-implements the one-line forms rather than importing the evaluator
chain — `clv.py` pulls in `grading`, `sharp_closing` and
`call_counter`, which the booking path must not depend on.)

Timing honesty (see landing record): booking runs 04:25-04:40 WAT
inside the 01:00 pipeline, hours before most kickoffs. A re-price
inside that call therefore catches overnight drift (morning odds were
captured ~01:10-02:00) — it does NOT see lineups (60-75 min
pre-kickoff) or the close for afternoon/evening fixtures. A true
pre-kickoff re-price needs a second, pre-kickoff booking pass
(pipeline/cron decision, Phase C); this module is the decision
machinery that pass will call.
"""

import json
import math
import os

# Loop-tunable parameters (program.md hypothesis surface, item 2).
# A leg drops on the fair close when live_odds < fair_close_odds
# (sharp edge negative at the live price). No separate margin today:
# the fair close is already the no-vig price.
FAIR_CLOSE_DROP = True

# Drop threshold for the lineup signal, in shrunk lambda goals.
# 0.015 = one missing core starter at nominal 0.15 xG through the
# D20 10% keep (0.15 * 0.10). Two missing starters net 0.025, heavy
# rotation (nominal 0.35) nets 0.035 — all clear this threshold, so
# any adverse lineup report + any shortening drops the leg. That is
# the honest consequence of the 10% keep: the threshold cannot
# distinguish one from three missing starters (0.015 vs 0.035).
# Revisiting the keep fraction itself is a Peter decision (D20).
LINEUP_DROP_SHIFT = 0.015

# 1X2 outcomes as they appear in sharp_closing.json fair_odds.
OUTCOMES_1X2 = ("Home", "Draw", "Away")


def _as_odds(value):
    """Odds as a float, or None when missing/invalid (fail open)."""
    try:
        odds = float(value)
    except (TypeError, ValueError):
        return None
    if not (odds > 1.0) or math.isnan(odds) or math.isinf(odds):
        return None
    return odds


def clv_log(odds_taken, odds_close):
    """ORACLE log CLV: log(odds_taken / odds_close). None when unusable."""
    taken = _as_odds(odds_taken)
    close = _as_odds(odds_close)
    if taken is None or close is None:
        return None
    return math.log(taken / close)


def sharp_edge(live_odds, fair_close_odds):
    """Sharp edge at the live price: live/fair - 1. None when unusable."""
    live = _as_odds(live_odds)
    fair = _as_odds(fair_close_odds)
    if live is None or fair is None:
        return None
    return live / fair - 1.0


def reprice_decision(morning_odds, live_odds, fair_close_odds=None,
                     lineup_shift_against_pick=None):
    """Decide keep / reprice / drop for one leg at booking time.

    Returns a record with at least: action, reason, morning_odds,
    live_odds, fair_close_odds, fair_close_available, sharp_edge_live,
    shortening_pct, clv_log_vs_fair. "keep" is the fail-open default.
    """
    morning = _as_odds(morning_odds)
    live = _as_odds(live_odds)
    fair = _as_odds(fair_close_odds)
    record = {
        "morning_odds": morning,
        "live_odds": live,
        "fair_close_odds": fair,
        "fair_close_available": fair is not None,
        "sharp_edge_live": None,
        "shortening_pct": None,
        "clv_log_vs_fair": None,
        "lineup_shift_against_pick": None,
    }
    if morning is None or live is None:
        record["action"] = "keep"
        record["reason"] = ("reprice_unavailable: morning or live odds "
                            "missing/invalid (fail open, book at live)")
        return record
    record["shortening_pct"] = round((live / morning - 1.0) * 100.0, 2)
    if fair is not None:
        record["sharp_edge_live"] = round(live / fair - 1.0, 4)
        record["clv_log_vs_fair"] = round(math.log(live / fair), 4)
    # Lineup shift: negative = adverse to the picked side.
    shift = None
    if lineup_shift_against_pick is not None:
        try:
            shift = float(lineup_shift_against_pick)
        except (TypeError, ValueError):
            shift = None
    if shift is not None:
        record["lineup_shift_against_pick"] = round(shift, 4)
    shortened = live < morning
    # Drop 1: live price below the sharp fair close (edge gone).
    if FAIR_CLOSE_DROP and fair is not None and live < fair:
        record["action"] = "drop"
        record["drop_reason"] = "repriced_below_fair_close"
        record["reason"] = ("repriced_below_fair_close: live %.2f below "
                            "Pinnacle fair close %.2f (sharp edge %.1f%%)"
                            % (live, fair,
                               (live / fair - 1.0) * 100.0))
        return record
    # Drop 2: adverse lineup (D20-shrunk shift at/beyond threshold)
    # plus any shortening vs the morning price.
    if shift is not None and shift <= -LINEUP_DROP_SHIFT and shortened:
        record["action"] = "drop"
        record["drop_reason"] = "repriced_lineup_adverse"
        record["reason"] = ("repriced_lineup_adverse: shrunk lineup shift "
                            "%.3f goals against the pick and live price "
                            "shortened %.2f%% vs morning"
                            % (shift, record["shortening_pct"]))
        return record
    # Reprice: shortened toward the close (or vs morning), edge intact.
    if shortened:
        record["action"] = "reprice"
        if fair is not None:
            record["reason"] = ("shortened_toward_fair_close: live %.2f vs "
                                "morning %.2f (%.2f%%), still above fair "
                                "%.2f — book at live, edge reduced"
                                % (live, morning, record["shortening_pct"],
                                   fair))
        else:
            record["reason"] = ("shortened_vs_morning_no_fair_close: live "
                                "%.2f vs morning %.2f (%.2f%%), no Pinnacle "
                                "fair close — book at live, record only"
                                % (live, morning, record["shortening_pct"]))
        return record
    record["action"] = "keep"
    record["reason"] = "no_shortening: live price at or above morning price"
    return record


def load_fair_closes(run_dir):
    """Load the run-folder Pinnacle fair closes (F5a contract).

    Reads <run-dir>/sharp_closing.json: {event_id: {fair_odds:
    {Home, Draw, Away}, bookmaker: "pinnacle", ...}}. Returns
    (closes, note): closes is {event_id: {outcome: fair_odds}};
    a missing/empty/malformed file yields ({}, note) — never an
    exception, never a blocking failure. This is the EXISTING F5a
    storage contract (closing_prices with
    close_source='pinnacle_via_oddspapi' is the DB twin); F5a owns
    the contract and may move it — if it does, this loader is the
    one place to re-point.
    """
    path = os.path.join(run_dir or "", "sharp_closing.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        return {}, "sharp_closing.json missing in run dir (no fair closes)"
    except (OSError, ValueError) as e:
        return {}, "sharp_closing.json unreadable (%s)" % (type(e).__name__,)
    if not isinstance(doc, dict):
        return {}, "sharp_closing.json is not an object (no fair closes)"
    closes = {}
    for event_id, entry in doc.items():
        if not isinstance(entry, dict):
            continue
        fair = entry.get("fair_odds") or {}
        if not isinstance(fair, dict):
            continue
        row = {}
        for outcome in OUTCOMES_1X2:
            odds = _as_odds(fair.get(outcome))
            if odds is not None:
                row[outcome] = odds
        if row:
            closes[str(event_id)] = row
    if not closes:
        return {}, ("sharp_closing.json present but carries no usable "
                    "fair_odds (0 Pinnacle closes?)")
    return closes, "loaded %d fixtures with Pinnacle fair closes" % len(closes)


def fair_close_for_leg(fair_closes, leg):
    """Fair close odds for one slip leg, or (None, reason).

    1X2 legs match on outcome (Home/Draw/Away). Every other family
    has no Pinnacle fair close today — F5b's cross-market mapping
    (AH/Goal Line -> 1X2/Totals) is the follow-up that extends this.
    """
    if not fair_closes:
        return None, "no fair closes loaded"
    event_id = str((leg or {}).get("eventId") or "")
    outcome = str((leg or {}).get("outcome") or "").strip()
    if not event_id or event_id not in fair_closes:
        return None, "no Pinnacle fair close for this fixture"
    if outcome not in OUTCOMES_1X2:
        return None, ("no fair close for non-1X2 outcome %r "
                      "(cross-market mapping not yet landed)" % outcome)
    return fair_closes[event_id][outcome], "pinnacle_via_oddspapi"
