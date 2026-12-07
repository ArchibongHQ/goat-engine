#!/usr/bin/env python3
"""goat_merge.py — canonical merge normalisation for the GOAT Neural Engine.

Promoted from the 2 Dec 2026 run-local merge_main.py (adjudication fixes
2, 5, 6, 7, 8, 9, 12, 15). This module is the single place where a merged
board's fields are normalised and audited before anything is booked or
reported. It is deliberately fail-closed: a verdict whose fields cannot be
verified against the sweep/enrichment is a merge problem, and in strict
mode any problem FAILS the run (MergeValidationError). Correctable
violations are corrected in place and recorded in the corrections log —
never silently.

Canonical definitions (fix 2 — ONE definition, every verdict):
    implied_prob = margin-removed 1/odds, in percent, where the margin is
        removed against the selection's OWN market as offered in the sweep
        (events.json): implied = 100 * (1/odds) / sum(1/o for every
        outcome o of that market). Verified against the 2 Dec early pass,
        which de-vigged correctly (e.g. 1X2 Home @1.08 / Draw 12.0 /
        Away 21.0 -> 87.6%). EXCEPTION (NE16, bug B11): the "own
        market" de-vig is wrong for the two overlapping families, so
        the market-aware goat_scoring.margin_removed_implied_for_market()
        is used instead — Goal Bounds ranges de-vig over the
        exact-total partition (keys 0,1,2,3,4,5+) and Double Chance
        de-vigs with the overlap (sum/2) correction; every other market
        de-vigs over its own outcomes, the same number. When the
        market-aware path cannot derive a value (e.g. an incomplete
        exact-total partition in the sweep) the merge falls back to the
        plain de-vig above rather than failing the verdict.
    value_edge   = calibrated confidence - margin-removed implied
    raw_edge     = raw_prob - margin-removed implied
    (both in percentage points, rounded to 1dp)
    EXCEPTION (D2 fix, Peter-approved Option A, 3 Dec 2026): the three
    EV families — draw_no_bet, double_chance, asian_handicap — do NOT
    follow the two definitions above. Their raw_edge is the rule-25 EV
    edge (raw) and their value_edge is the calibrated rule-25 EV edge
    (band-discounted), exactly as the batch builders record them: the
    evidence audit requires raw_edge to equal the rule-25 EV for
    DNB/DC, and the scored edge IS the rule-25 EV, so rewriting the
    fields to raw-implied / confidence-implied demoted all 40 DC legs
    to WEAKLY_SUPPORTED (RAW_EDGE_MISMATCH) and mis-stated the
    recorded edge on all 41 EV picks. The merge therefore leaves both
    edge fields untouched on EV families (their implied_prob is still
    corrected above); ev_value (fix 15) stays the rule-25 EV label and
    now agrees with raw_edge for DNB/DC.

    Fix 2b (NE17, B14): the fix-2 implied correction stales
    score_breakdown["edge"] (the v4 Edge is confidence minus the
    margin-removed implied) whenever the odds moved between batch time
    and merge time. normalise_verdict refreshes the edge from the fresh
    implied + the recorded confidence (the breakdown's own confidence
    when present), and recomputes score_breakdown["total"] and the
    top-level combined_score through goat_scoring.combined_score.
    EV families (DNB/DC/AH/asian_totals) are untouched: their edge
    never depended on implied. The refresh fires only when the recorded
    edge matches the non-EV v4 formula under the old implied, and is a
    no-op when the fresh implied equals the batch-time implied.

DECISION (recorded, because it changes a downstream contract):
    [SUPERSEDED 3 Dec 2026 by the D2 fix, Peter-approved Option A —
    see the EXCEPTION above.] DNB and Double Chance verdicts used to
    record raw_edge/value_edge as the rule-25 EV edge. Under the single
    definition above, the EV edge now lives in its own field, ev_value
    (fix 15), and raw_edge/value_edge follow the single definitions for
    every verdict including DNB/DC. validate_board.py's R25 check must
    therefore verify ev_value (falling back to raw_edge for pre-NE6
    boards). The staged validate_board.py patch does exactly that.
    The supersession restores the EV edge in raw_edge/value_edge for
    the EV families (DNB/DC/AH) because the evidence audit's
    RAW_EDGE_MISMATCH check requires it; ev_value is unchanged and now
    agrees with raw_edge on DNB/DC, so the R25 check passes on either
    field.

    ev_value     = rule-25 EV edge in points (DNB/DC only):
                     DNB: fair = (1 - P(draw)) / P(win);
                          EV = P(win) * (book - fair) * 100
                     DC:  P = 1 - P(draw) for 12, P(win) + P(draw) else;
                          fair = 1 / P; EV = P * (book - fair) * 100
    negative_ev  = True when ev_value < 0 (DNB/DC only; kept, labelled,
                     never silent — fix 15). Field names negative_ev /
                     ev_value are the NE7 contract: use exactly these.

Fix 5 (corners): a corners pick's rationale must cite the venue-split
    corner rates from enrichment non_goal_rates (last-5 corners for_avg /
    total_corners_avg / combined_expected_corners, or a hit-rate %). No
    citation -> flag_for_review, never dropped.
Fix 6 (pivots): every pivoted verdict records pivot_original_market (the
    Under market it pivoted from) and pivot_edge (the recorded raw edge of
    the pivoted pick — the +3 pivot gate uses raw edge, matching the v4
    gate). pivot_edge < +3 -> flag_for_review. The boilerplate "pivoted
    to the dominant team's AH line" may only stand when the pick IS an AH
    line; otherwise the merge replaces it with the true pivot description
    ("pivoted from <original> to <market> <outcome>").
Fix 7 (Win Either Half): p_win_h1 / p_win_h2 / p_win_match required;
    missing -> flag_for_review.
Fix 8 (phantoms): eventIds matching ^sr:match:11111111 are dropped at
    acquisition (drop_phantom_fixtures, used by acquire.py) and are a
    merge problem here; validate_board.py fails them as a backstop.
Fix 9 (best pick): every evaluated_families entry must record a numeric
    combined_score, and the dict must carry exactly the 16 canonical
    whitelist families (5 Dec 2026, D-b B2 as amended A2/A3) — a cut family recorded
    there is a problem. The selection must be the top eligible score
    (eligible = scored and not banned by rule 17); otherwise
    best_pick_flag=false and best_alternative names the better family
    (family + market + combined_score). market_family is always carried
    on a SELECTION: when the batch left it null (3 Dec v2 defect, 26
    selections) it is derived from the market/outcome here, or the
    verdict is a problem.
Fix 12 (proxy-priced): the "proxy-priced" note may only appear when no
    standard 1X2 market was offered on the fixture (checked against
    events.json). If a plain "1X2" market exists, the note is stripped
    from the rationale and the correction is logged.

Tolerances: recorded values are rounded to 1dp by the batches, so the
merge accepts |recorded - recomputed| <= 0.5 for implied_prob and
<= 1.0 for the edges before correcting. A verdict that cannot be
recomputed at all (no matching market in the sweep, missing odds /
confidence / raw_prob) is a problem, not a silent pass.
"""

import copy
import json
import math
import re

try:
    import goat_scoring  # NE16 (B11): market-aware margin removal.
    # goat_scoring is stdlib-only (no imports at all), so this cannot
    # create a circular import. Same-directory import: merge_main.py
    # puts the live files dir (or the integrated tree root, which
    # holds goat_scoring.py alongside this file) on sys.path.
except ImportError:  # layout without goat_scoring.py alongside:
    goat_scoring = None  # _market_aware_implied falls back to plain de-vig

PHANTOM_RE = re.compile(r"^sr:match:11111111")
PROXY_RE = re.compile(r"[^.]*\bproxy\b[^.]*\.?", re.IGNORECASE)
PIVOT_BOILERPLATE_RE = re.compile(
    r"pivots?(?:ed)?\s+to\s+the\s+dominant\s+team['\u2019]s\s+AH\s+line",
    re.IGNORECASE)
PIVOT_GATE = 3.0          # a pivot must carry a recorded raw edge >= +3
TOL_IMPLIED = 0.5         # points; recorded values are 1dp
TOL_EDGE = 1.0            # points; absorbs 1dp rounding of the inputs
BEST_PICK_TOL = 0.5       # points; a selection within this of the top is top

# Whitelist (FIX_PLAN §6, Peter-approved 5 Dec 2026, D-b B2 market-level):
# the 18 canonical keys (19 families — the halves key covers Win Either
# Half + 2nd Half Double Chance) a board may select: D-b B2 as amended
# A2/A3, plus draw_or_btts as the 18th family (issue #3, 7 Dec 2026),
# plus player_goalscorer M1 as the 19th (7 Dec 2026). The 2 cut keys (asian_totals,
# cards_shots_fouls_offsides) may never be SELECTED and may never be
# recorded as a verdict's market_family — but F-228 (7 Dec 2026,
# decisions slice, PR #32) requires them RECORDED in evaluated_families
# as evaluated-not-selected (selected false, combined_score 0.0, reason
# recorded) whenever the book offers them; a cut family recorded in
# evaluated_families is accepted, a cut family as market_family is a
# merge problem. A missing market_family is derived from the
# market/outcome here (the 3 Dec v2 defect: 26 selections shipped with
# market_family null) or the verdict is a problem. A selection whose
# market/outcome derives to asian_totals (D6 whole-line Over/Under
# subset) is recorded as market_family "totals" — the D6 label lives
# in evaluated_families only, never as the selection's family.
WHITELIST_FAMILIES = frozenset({
    "1x2", "double_chance", "draw_no_bet", "totals", "asian_handicap",
    "result_and_totals", "halves", "both_halves", "to_qualify",
    "goal_bounds", "corners", "team_totals", "btts", "handicap_3way",
    "second_half_goals", "excluded_number_of_goals", "draw_or_btts",
    "player_goalscorer",
})
CUT_FAMILIES = frozenset({
    "asian_totals", "cards_shots_fouls_offsides",
})


# H merge-mapping fix (5 Dec 2026, Peter-approved scope expansion):
# stat/player keywords, as singular stems so both "Booking" and
# "Bookings" match. The set is shared by the pre-halves check and the
# trailing fallback in _infer_family so the two arms cannot drift.
# Aligned with the markets mapper (map_inventory.py canon_fams) and the
# verifier's infer_family, which both use these stems — the merge's old
# plural-only set ("bookings", "offsides", ...) missed singular names
# such as "1st Half - Xth Booking" and "Sending Off" entirely.
_STAT_KEYWORDS = ("card", "booking", "sending off", "shot", "foul",
                  "offside", "player ")

_WHOLE_LINE_RE = re.compile(r"^(over|under)\s+\d+(?:\.0)?$")


def _is_whole_line_outcome(outcome):
    """True for a whole-number totals outcome ("Over 2", "Under 3").

    D6 (5 Dec 2026, Peter-approved): the whole-line subset of the match
    Over/Under market is reported as asian_totals (labelling only).
    A ".5" line ("Over 2.5") is not whole; anything else is not a
    totals outcome at all."""
    return bool(_WHOLE_LINE_RE.match(_norm(outcome)))


def _infer_family(market, outcome):
    """Canonical family key for a market/outcome pair, or None when the
    pair cannot be mapped. Returns cut keys too (the caller errors on
    them as a selection's market_family); a cut family recorded in
    evaluated_families is accepted per F-228 (7 Dec 2026) — recorded
    evaluated-not-selected, never selected. Name-based, mirroring the
    engine's family map."""
    m = _norm(market)
    o = _norm(outcome)
    if not m:
        return None
    if m in ("1x2", "match result") or "full time result" in m:
        return "1x2"
    # 2nd Half Double Chance is a HALVES-family market (engine +
    # whitelist table, 5 Dec 2026): it pools into Halves 10 and its
    # probability comes from 2H rates, never the full-match 1X2.
    if "2nd half" in m and "double chance" in m:
        return "halves"
    if "double chance" in m:
        return "double_chance"
    if "draw no bet" in m:
        return "draw_no_bet"
    if "excluded" in m:
        # "Excluded Number of Goals" / "Excluded Goals" (A3, 17th
        # family): match, Home, Away and First Half variants share one
        # key; the variant rides in the market name.
        return "excluded_number_of_goals"
    if "goal bounds" in m:
        return "goal_bounds"
    if "to qualify" in m or "to advance" in m:
        return "to_qualify"
    if "both halves" in m or "to score in both halves" in m:
        return "both_halves"
    if "corners" in m or m.startswith("corner"):
        return "corners"
    # 18th whitelist family (7 Dec 2026, issue #3): 'Draw Or GG/NG' is
    # draw_or_btts, not btts. This arm MUST sit before the gg/ng arm
    # below, which would otherwise claim it.
    if "draw or gg/ng" in m:
        return "draw_or_btts"
    if "gg/ng" in m or "both teams to score" in m:
        return "btts"
    if "3way" in m or "3 way" in m or "3-way" in m:
        return "handicap_3way"
    if "handicap" in m and "booking" not in m and "card" not in m:
        # SportyBet's "Handicap" market carries BOTH families: 3-way
        # lines have (X:Y) outcomes ("Home (0:1)", "Draw (0:1)"),
        # Asian lines have (+N) outcomes ("Home (+1.5)") with an
        # hcp= specifier. The outcome — not the name — distinguishes
        # them. (A 3-way pick was never selected on any measured day,
        # so this arm is outcome-form-based, verified against the
        # 4 Dec inventory, not against a recorded pick.)
        if re.search(r"\(\d+:\d+\)", o):
            return "handicap_3way"
        return "asian_handicap"
    # H merge-mapping fix (5 Dec 2026): stat/player keywords BEFORE the
    # halves branch. The halves branch used to run first, so half-scoped
    # player/card markets (21 names dual-mapped cards_shots_fouls_offsides
    # + halves in mapped.json, plus "Match Cards 1st/2nd Half", "Team 2nd
    # half shots on target" and the half-scoped player props) mapped to
    # "halves" — a player prop priced as a halves market. They are stat
    # markets first; the cut family is their fail-closed home (never
    # selected), never a halves price.
    if any(k in m for k in _STAT_KEYWORDS):
        return "cards_shots_fouls_offsides"
    if ("1st half" in m or "2nd half" in m or m.startswith("h1 ")
            or m.startswith("h2 ") or "win either half" in m
            or "either half" in m):
        if "over/under" in m or "total" in m or "home o/u" in m or "away team total" in m:
            # Half team totals are team totals, not halves; 2nd-half
            # match totals are second_half_goals (A2); 1st-half match
            # totals stay in halves EXCEPT the Over 0.5 line, which is
            # cut (A2: cut = 1st Half Total Over 0.5 only) — returning
            # None makes the merge flag it as a problem, fail-closed.
            if "home o/u" in m or "away team total" in m:
                return "team_totals"
            if "2nd half" in m or m.startswith("h2 "):
                return "second_half_goals"
            if ("1st half" in m or m.startswith("h1 ")) and o.startswith("over 0.5"):
                return None
            return "halves"
        return "halves"
    if "asian handicap" in m or "ah " in m or m.startswith("ah"):
        return "asian_handicap"
    if "asian total" in m or "asian over/under" in m:
        return "asian_totals"
    if "home o/u" in m or "away o/u" in m or "team total" in m:
        return "team_totals"
    if m == "over/under" and _is_whole_line_outcome(o):
        # D6 (5 Dec 2026, Peter-approved): the whole-line subset of the
        # match Over/Under market is reported as asian_totals (labelling
        # only — the lines are already priced under totals with push
        # handling; no new model). Half totals never reach this arm (the
        # halves branch above returns first), team totals return above,
        # and the "Over/Under - Early Goals" variant keeps "totals"
        # (the arm requires the exact market name "Over/Under").
        return "asian_totals"
    if "over/under" in m or m == "total" or "total goals" in m:
        return "totals"
    if "& over" in m or "& under" in m or " and over" in m or "result &" in m:
        return "result_and_totals"
    # M1 (7 Dec 2026): 'Anytime Goalscorer' is player_goalscorer. This
    # arm MUST sit before the trailing stat arm below, whose "player "
    # keyword would otherwise map it to the cards cut family. (The hook
    # only searches the Anytime Goalscorer market, so one arm suffices;
    # 'Player Not to Score' is the complement outcome, never a pick
    # market of its own.)
    if "anytime goalscorer" in m:
        return "player_goalscorer"
    if any(k in m for k in _STAT_KEYWORDS):
        return "cards_shots_fouls_offsides"
    return None


def _resolve_story(v):
    """Story-resolution record for a verdict the story selector
    disagreed with (FIX_PLAN §6 step 6 contract).

    The story slice sets story_disagrees=true + story_pick on the
    verdict; the slips slice blocks booking while the flag is set with
    no resolution. This merge records story_resolution:
      - "moved_to_story" when the verdict market agrees with the story
        pick (same canonical family + same outcome);
      - "engine_stands:<reason>" when an upstream reason field is
        present (passed through verbatim);
      - "story_abstains:corners_no_view" when the pick is a corners
        pick and the story pick is not a corners pick (fix round 3,
        C9 — the story has no view on corners, so there is no
        disagreement to resolve; from the verdict's story_abstains
        flag when present, else the family inference below);
      - "unresolved" otherwise (fail-closed: the pick stays on the
        board, labelled, out of slips until resolved).
    An already-set story_resolution is never overwritten. Returns the
    recorded value, or None when the story selector did not disagree.
    NOTE (seam, 5 Dec 2026): the story slice's resolve helper does not
    exist yet in this tree, so the recording is implemented directly
    here per the contract; when the helper lands, this should call it
    and keep the same recorded values."""
    existing = v.get("story_resolution")
    # FIX (fix round 3, F3): the engine now records story_abstains on
    # the verdict (goat_scoring.decide_pick / final_story_flags) when
    # the pick is corners and the story market is not corners. The
    # flag is the authority — record the abstention from it, without
    # family inference. The inference rule below stays as the fallback
    # for verdicts recorded before the flag existed (delivered
    # batches 1-3 carry no story_abstains field).
    if v.get("story_abstains"):
        if existing:
            return existing
        v["story_resolution"] = "story_abstains:corners_no_view"
        return v["story_resolution"]
    if not v.get("story_disagrees"):
        return None
    if existing:
        return existing
    story_pick = v.get("story_pick") or {}
    v_fam = v.get("market_family") or _infer_family(
        v.get("market") or "", v.get("outcome") or "")
    s_fam = None
    if story_pick:
        s_fam = (story_pick.get("family")
                 or story_pick.get("market_family")
                 or _infer_family(story_pick.get("market") or "",
                                  story_pick.get("outcome") or ""))
        if v_fam and s_fam and v_fam == s_fam and _norm(
                v.get("outcome")) == _norm(story_pick.get("outcome")):
            v["story_resolution"] = "moved_to_story"
            return "moved_to_story"
    reason = (v.get("story_resolution_reason")
              or v.get("story_stand_reason"))
    if not reason and isinstance(v.get("story"), dict):
        reason = v["story"].get("reason")
    if reason:
        v["story_resolution"] = "engine_stands:%s" % reason
        return v["story_resolution"]
    # FIX (fix round 3, C9, 5 Dec 2026): story ABSTENTION on corners.
    # The story selector prices corner legs from a separate count model
    # (compound-Poisson / NB over corner rates fed from last-5 counts,
    # story_selector.build_features counts + count_distribution), but
    # its single pick is chosen by combined score over legs priced
    # from the scoreline grid — and the only corner legs that outscore
    # the winner are below the story's distance line, excluded from
    # selection by the V-L1 distance-line rule, while the selectable
    # distance-line corner legs always lose (story_selector.py §3(d)
    # investigation: median gap 15.6 pts, min 3.5; 0 corner picks in
    # 533 story picks over three days). A corners engine pick that
    # "disagrees" is therefore disagreeing with a goals-model pick
    # about a question the story never answered: an abstention, not a
    # disagreement, and an abstention must not block booking. The
    # handoff CAN express a corners pick (ENGINE_MARKET_FOR_STORY maps
    # Team Home/Away Corners), so this is a fact about the selection
    # rule, not a missing mapping — no corner model is invented here.
    # Scope is corners ONLY: every other family keeps the D-d block
    # (a non-corners pick still falls through to "unresolved" below).
    # Guard: when a story_pick IS on record and its family is corners,
    # the disagreement is genuine (corners vs corners) and must NOT
    # abstain. On the current pipeline no story_pick is ever recorded
    # (the batch drivers never write it; it is null on all 229 merged
    # verdicts), so s_fam is None there and the abstention fires on
    # the structural fact above. If the story ever picks corners, the
    # exact check belongs in decide_pick (see the fix-round-3 report
    # spec) — this rule must then be re-checked, not extended.
    if v_fam == "corners" and s_fam != "corners":
        v["story_resolution"] = "story_abstains:corners_no_view"
        return v["story_resolution"]
    v["story_resolution"] = "unresolved"
    return "unresolved"


class MergeValidationError(Exception):
    """Raised by normalise_board(strict=True) when any verdict violates
    the merge definitions in a way that cannot be corrected."""


def is_phantom(event_id):
    """True for the 11111111-prefixed Sportradar ids that have no
    Sportradar record (adjudication defect 10 / fix 8)."""
    return bool(event_id) and bool(PHANTOM_RE.match(str(event_id)))


def drop_phantom_fixtures(fixtures):
    """Acquire-path guard (fix 8). Splits a fixture list into
    (kept, dropped); dropped are the phantom 11111111 fixtures.
    acquire.py calls this on the in-scope list and records the drop."""
    kept, dropped = [], []
    for r in fixtures:
        (dropped if is_phantom(r.get("eventId")) else kept).append(r)
    return kept, dropped


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def find_market_entry(event, verdict):
    """The sweep market entry for the verdict's own market, or
    (None, None, reason).

    Matches on the market name exactly (as the batches record it) and on
    the outcome key inside that market's outcomes dict. Where several
    markets share a name (e.g. one Over/Under market per line), the one
    whose outcomes contain the verdict's outcome — at the verdict's odds
    when several qualify — is the match. Returns (market_entry,
    outcomes_dict, None) on success.
    """
    if not isinstance(event, dict):
        return None, None, "no event packet for this fixture"
    markets = (event.get("odds") or {}).get("markets") or []
    mname, outcome = _norm(verdict.get("market")), _norm(verdict.get("outcome"))
    odds = _num(verdict.get("odds"))
    by_name = [m for m in markets
               if isinstance(m, dict) and _norm(m.get("name")) == mname]
    if not by_name:
        return None, None, ("market %r not in the sweep inventory"
                            % (verdict.get("market"),))
    with_outcome = []
    for m in by_name:
        outs = m.get("outcomes") or m.get("selections") or {}
        if not isinstance(outs, dict):
            continue
        for k, o in outs.items():
            if _norm(k) == outcome:
                with_outcome.append((m, outs))
                break
    if not with_outcome:
        return None, None, ("outcome %r not offered under market %r in the sweep"
                            % (verdict.get("outcome"), verdict.get("market")))
    if len(with_outcome) == 1:
        m, outs = with_outcome[0]
        return m, outs, None
    if odds is not None:
        for m, outs in with_outcome:
            for k, o in outs.items():
                if _norm(k) == outcome and _num(o) is not None \
                        and abs(_num(o) - odds) < 0.01:
                    return m, outs, None
    m, outs = with_outcome[0]
    return m, outs, None


def find_market_outcomes(event, verdict):
    """The sweep outcomes for the verdict's own market, or (None, reason).

    Thin wrapper over find_market_entry: same matching, outcomes only.
    Kept so existing callers (normalise_verdict used to call this;
    test_ne6_fields_merge.py calls it) keep their return contract.
    """
    _market, outcomes, why = find_market_entry(event, verdict)
    return outcomes, why


def margin_removed_implied(odds, outcomes):
    """Margin-removed implied probability (percent) for one outcome of a
    market: 100 * (1/odds) / sum(1/o for every outcome o of the market).
    Returns None when the inputs cannot support it."""
    odds = _num(odds)
    if odds is None or odds <= 1:
        return None
    if not isinstance(outcomes, dict) or not outcomes:
        return None
    overround = 0.0
    for o in outcomes.values():
        oo = _num(o)
        if oo is None or oo <= 1:
            return None
        overround += 1.0 / oo
    if overround <= 0:
        return None
    return 100.0 * (1.0 / odds) / overround


def _market_aware_implied(market, verdict, odds, outcomes):
    """Margin-removed implied probability (percent) for one pick.

    B11 (NE16): plain de-vig over a market's own outcomes is wrong for
    the overlapping families — Goal Bounds ranges share exact totals
    (plain de-vig gives ~8% for a 1-4 pick whose true value is ~72%)
    and Double Chance outcomes overlap (plain ~43.8% vs true ~87.5%).
    So the market-aware goat_scoring.margin_removed_implied_for_market()
    is tried first: it de-vigs Goal Bounds over the exact-total
    partition (keys 0,1,2,3,4,5+) and Double Chance with the overlap
    (sum/2) correction, and for every other market it de-vigs over the
    market's own outcomes — the same number plain de-vig gives.

    FALLBACK: when the market-aware path returns None (e.g. a Goal
    Bounds market whose exact-total partition is incomplete in the
    sweep, market entry missing, goat_scoring unavailable, or the
    scoring call raises on a corrupt odds value), fall back to the
    plain de-vig — the pre-B11 behaviour — and never fail the verdict
    on this. Returns None only when both paths fail.
    """
    # Fix 4 (5 Dec 2026): two overlapping families the pricers now
    # emit need the same market-aware treatment as Goal Bounds / DC,
    # until goat_scoring.margin_removed_implied_for_market learns them:
    # - "Excluded Goals": the six "not k" fair probs sum to 5, so the
    #   partition de-vig divides sum(1/o) by 5 (see the pricers).
    # - "2nd Half - Double Chance": DC overlap, sum-to-2 de-vig.
    _mname = (market or {}).get("name") if isinstance(market, dict) else None
    _outs = (market or {}).get("outcomes") or {} if isinstance(market, dict) else {}
    if _mname == "Excluded Goals":
        _keys = ("0", "1", "2", "3", "4", "5+")
        if all(k in _outs for k in _keys):
            _inv = [_num(_outs[k]) for k in _keys]
            if all(v is not None and v > 1 for v in _inv):
                _inv = [1.0 / v for v in _inv]
                _scale = sum(_inv) / 5.0
                _o = _num(odds)
                if _o is not None and _o > 1:
                    return 100.0 * (1.0 / _o) / _scale
    if _mname == "2nd Half - Double Chance":
        _inv = [_num(o) for o in _outs.values()]
        if _inv and all(v is not None and v > 1 for v in _inv):
            _inv = [1.0 / v for v in _inv]
            _o = _num(odds)
            if _o is not None and _o > 1:
                return 100.0 * 2.0 * (1.0 / _o) / sum(_inv)
    # M1 (7 Dec 2026): Anytime Goalscorer "Yes" outcomes are NOT a
    # partition (many players can score), so there is no de-vig to do —
    # the implied probability is raw 1/odds. De-vigging over all
    # players' Yes odds (sum of 1/odds >> 1) would rewrite an M1 pick's
    # implied_prob far below its true value. Same class as the local
    # branches above; the engine hook records imp = 1/odds likewise.
    if _mname in ("Anytime Goalscorer", "Player Not to Score"):
        _o = _num(odds)
        if _o is not None and _o > 1:
            return 100.0 / _o
        return None
    # FIX-FIRST (review F7): for the two new families the local branches
    # above are the ONLY correct de-vig (Excluded /5 partition, 2H DC
    # sum-to-2 overlap). When the partition is incomplete or a leg is
    # dead at merge time, falling through to plain de-vig silently
    # rewrote implied_prob ~20% wrong. Return None instead: the caller
    # records a problem and keeps the batch-time implied (computed over
    # the complete live partition). Merge runs strict=False, so the
    # problem is counted, not fatal.
    if _mname in ("Excluded Goals", "2nd Half - Double Chance"):
        return None
    if goat_scoring is not None:
        try:
            frac = goat_scoring.margin_removed_implied_for_market(
                market, verdict.get("outcome"))
        except Exception:
            frac = None
        if frac is not None:
            return 100.0 * frac
    return margin_removed_implied(odds, outcomes)


def has_plain_1x2(event):
    """True when the sweep offered a standard (unqualified) 1X2 market
    on this fixture. Variant markets ("1X2 - 1UP", "1X2 - 2UP",
    "1X2 - Never Down") do NOT count — a fixture with only variants
    genuinely has no standard 1X2. (Fix 12.)"""
    if not isinstance(event, dict):
        return False
    markets = (event.get("odds") or {}).get("markets") or []
    return any(isinstance(m, dict) and (m.get("name") or "") == "1X2"
               for m in markets)


def dnb_ev(p_win, p_draw, odds):
    """Rule-25 DNB EV edge in points, or None when uncomputable."""
    pw, pd, o = _num(p_win), _num(p_draw), _num(odds)
    if pw is None or pd is None or o is None:
        return None
    if not (0 < pw <= 1) or not (0 <= pd < 1) or pw + pd > 1:
        return None
    return pw * (o - (1 - pd) / pw) * 100


def _is_ev_family(v):
    """True when the verdict is an EV family (draw_no_bet,
    double_chance, asian_handicap) — the families whose raw_edge /
    value_edge are the rule-25 EV edges (D2 fix, 3 Dec 2026). The
    market_family field is None on early-pass legs, so the market name
    (and, for Handicap, the parenthesised outcome key) is the fallback:
    a bare "Handicap" market with a "Home (-0.5)"-style outcome is an
    AH line; the priced-only 3-way Handicap never ships a SELECTION."""
    fam = (v.get("market_family") or "").strip().lower()
    if fam in ("draw_no_bet", "double_chance", "asian_handicap"):
        return True
    market = (v.get("market") or "").lower()
    if "draw no bet" in market or "double chance" in market:
        return True
    if (v.get("market") or "") == "Handicap" and "(" in (v.get("outcome") or ""):
        return True
    return False


def dc_ev(p_win, p_draw, odds, outcome):
    """Rule-25 Double Chance EV edge in points, or None when uncomputable.

    D3 fix (3 Dec 2026): p_win MUST be the SELECTED side's win
    probability (home-win for 1X, away-win for X2) — the batch builders
    now record it that way. The old builders recorded the home win
    probability for every pick, so an X2 leg was evaluated as
    p = ph + pd (the 1X probability) and its EV came out at -86.4
    instead of ~-1.7 (Wales v Spain). The formula itself is unchanged:
    for 1X/X2 the DC probability is p_win + p_draw with p_win the
    selected side's win prob; for 12 it is 1 - p_draw."""
    pw, pd, o = _num(p_win), _num(p_draw), _num(odds)
    if pw is None or pd is None or o is None:
        return None
    if not (0 < pw <= 1) or not (0 <= pd < 1) or pw + pd > 1:
        return None
    out = str(outcome or "")
    if out in ("Home or Away", "12", "1 or 2"):
        p = 1 - pd
    elif out in ("Home or Draw", "1X", "1 or X", "Draw or Away", "X2", "X or 2"):
        p = pw + pd
    else:
        return None
    if not (0 < p < 1):
        return None
    return p * (o - 1 / p) * 100


def _corner_rates(non_goal_rates):
    """Venue-split last-5 corner rates from enrichment, as a list of
    (label, value) pairs to match a rationale citation against. Empty
    when the enrichment has no usable corner data."""
    rates = []
    if not isinstance(non_goal_rates, dict):
        return rates
    for side in ("home", "away"):
        blk = non_goal_rates.get(side) or {}
        corners = blk.get("corners") or {}
        for key in ("for_avg",):
            v = _num(corners.get(key))
            if v is not None:
                rates.append(("%s corners for_avg" % side, v))
        for key in ("total_corners_avg", "combined_expected_corners"):
            v = _num(blk.get(key))
            if v is not None:
                rates.append(("%s %s" % (side, key), v))
        hit = blk.get("total_corners_hit_rates") or {}
        if isinstance(hit, dict):
            for k, v in hit.items():
                vv = _num(v)
                if vv is not None:
                    rates.append(("%s hit %s" % (side, k), vv))
    return rates


def corners_citation_ok(rationale, non_goal_rates):
    """Fix 5: does the rationale cite the venue-split corner rates?

    A citation is a number within 0.15 of a corner rate (or within 1pt
    of a hit-rate %) that appears NEAR a mention of "corner" (within 100
    characters) AND near a rate cue (avg / average / per match / /match
    / rate / last-5 / hit). The window + cue requirements matter: bare
    numbers elsewhere in a long rationale (weather dicts, preview
    percentages, goal lambdas such as "Model lambda H 1.85 / A 0.83",
    and the market line in "Corners Over 3.5") are not corner-rate
    citations. A combined-total citation (total_corners_avg /
    combined_expected_corners) counts for total-corners picks, which
    are priced off it; the detail string records what matched.
    Returns (ok, detail)."""
    text = rationale or ""
    rates = _corner_rates(non_goal_rates)
    if not rates:
        return False, "no corner data in enrichment to cite"
    if "corner" not in text.lower():
        return False, "rationale never mentions corners"
    cue_re = re.compile(r"avg|average|per\s+match|/match|rate|last-?\s*5|hit",
                        re.IGNORECASE)
    numbers = []
    for m in re.finditer(r"corner", text, re.IGNORECASE):
        window = text[max(0, m.start() - 100): m.end() + 100]
        if cue_re.search(window):
            numbers += [float(n) for n in re.findall(r"\d+(?:\.\d+)?", window)]
    for label, rate in rates:
        for n in numbers:
            tol = 1.0 if "hit" in label else 0.15
            if abs(n - rate) <= tol:
                return True, "cites %s = %s" % (label, rate)
    return False, ("rationale mentions corners but cites no venue-split "
                   "corner rate (rates: %s)"
                   % ", ".join("%s %.2f" % (l, r) for l, r in rates))


def _is_ah_line(v):
    return (v.get("market_family") == "asian_handicap"
            or "handicap" in (v.get("market") or "").lower())


def _true_pivot_description(v):
    return ("pivoted from %s to %s %s"
            % (v.get("pivot_original_market") or v.get("original_under_market"),
               v.get("market"), v.get("outcome")))


def _strip_proxy_note(v):
    """Remove the proxy-priced sentence(s) from the rationale in place.
    Returns the removed text ('' when nothing matched)."""
    rationale = v.get("rationale") or ""
    removed = PROXY_RE.findall(rationale)
    if not removed:
        return ""
    new = PROXY_RE.sub("", rationale)
    new = re.sub(r"\s{2,}", " ", new).strip(" ;")
    v["rationale"] = new
    return "; ".join(t.strip() for t in removed if t.strip())


def _best_pick(v):
    """Fix 9: check the selection against the recorded family scores.

    Returns (problems, flags) and sets best_pick_flag / best_alternative
    on the verdict. A family entry without a numeric combined_score is a
    problem (the record is unauditable). Eligibility excludes families
    banned by rule 17 (Under-direction). The dict must carry exactly
    the 16 canonical whitelist families (5 Dec 2026, D-b B2 as amended
    A2/A3): a cut family recorded there, or an unknown key, is a problem."""
    problems, flags = [], []
    ef = v.get("evaluated_families")
    if not isinstance(ef, dict) or not ef:
        return (["evaluated_families missing or not a dict"], flags)
    cut = sorted(set(ef) & CUT_FAMILIES)
    unknown = sorted(set(ef) - WHITELIST_FAMILIES - CUT_FAMILIES)
    if cut:
        problems.append("evaluated_families records cut famil%s: %s "
                        "(5 Dec 2026 whitelist)"
                        % ("y" if len(cut) == 1 else "ies", ", ".join(cut)))
    if unknown:
        problems.append("evaluated_families records unknown famil%s: %s"
                        % ("y" if len(unknown) == 1 else "ies",
                           ", ".join(unknown)))
    if cut or unknown:
        return problems, flags
    missing = [f for f, d in ef.items()
               if not isinstance(d, dict) or _num(d.get("combined_score")) is None]
    if missing:
        problems.append("evaluated_families without a combined_score: %s"
                        % ", ".join(sorted(missing)))
        return problems, flags
    scored = {}
    for fam, d in ef.items():
        reason = str(d.get("reason") or "").lower()
        if "banned by rule 17" in reason:
            continue
        scored[fam] = _num(d.get("combined_score"))
    if not scored:
        return (["evaluated_families: no eligible family scored"], flags)
    selected = [f for f, d in ef.items() if isinstance(d, dict) and d.get("selected")]
    if len(selected) != 1:
        return (["evaluated_families: %d families marked selected (need 1)"
                 % len(selected)], flags)
    sel = selected[0]
    top_fam = max(scored, key=lambda f: scored[f])
    top_score = scored[top_fam]
    sel_score = scored.get(sel)
    if sel_score is None:
        return (["selected family %r has no eligible score" % sel], flags)
    if sel_score + BEST_PICK_TOL < top_score:
        v["best_pick_flag"] = False
        v["best_alternative"] = {"family": top_fam, "market": top_fam,
                                 "combined_score": round(top_score, 2)}
        flags.append("selection %s (%.1f) outscored by %s (%.1f)"
                     % (sel, sel_score, top_fam, top_score))
    else:
        v["best_pick_flag"] = True
        v.pop("best_alternative", None)
    return problems, flags


def _refresh_score_edge(v, old_implied, fresh_implied):
    """Fix 2b (NE17, B14): keep score_breakdown["edge"] consistent with
    a fix-2 implied_prob correction. Returns a correction string, or
    None when nothing was refreshed.

    Only the non-EV v4 Edge (confidence - margin-removed implied,
    clipped [0, 20] x 5) depends on implied_prob at all: DNB/DC/AH
    edges are EV edges built from p_win/p_draw/p_push, odds and the
    recorded confidence, none of which fix 2 touches, so those families
    are left alone (asian_totals whole lines are EV edges too). The
    refresh fires only when the recorded edge matches the non-EV v4
    formula under the OLD implied -- i.e. only when the merge itself
    staled it -- so an EV edge that merely coincides with the non-EV
    value, or a leg whose edge came from elsewhere, is never rewritten.
    The confidence used is the breakdown's own when present: the batch
    built the breakdown from its internal confidence (two Dec 2 corners
    legs record a breakdown confidence 0.4-0.5pts from the top-level
    one). Total and the top-level combined_score are recomputed from
    the refreshed breakdown through goat_scoring.combined_score, the
    single home for scoring; the verdict's top-level confidence is
    never touched (a model judgment, not re-derived). When the fresh
    implied equals the batch-time implied the refresh is a no-op: the
    recomputed edge equals the recorded one within rounding, so
    nothing is written. The refresh is idempotent: re-running the
    merge recomputes the same edge from the already-corrected implied.
    """
    if goat_scoring is None:
        return None
    fam = (v.get("market_family") or "").strip().lower()
    if fam in ("draw_no_bet", "double_chance", "asian_handicap",
               "asian_totals"):
        return None
    sb = v.get("score_breakdown")
    if not isinstance(sb, dict) or "edge" not in sb:
        return None
    conf = _num(sb.get("confidence"))
    if conf is None:
        conf = _num(v.get("confidence"))
    if conf is None or old_implied is None:
        return None
    if not all(k in sb for k in ("data", "lowvar", "news")):
        return None
    recorded = _num(sb.get("edge"))
    if recorded is None:
        return None
    old_pct = old_implied
    if 0.0 < old_pct < 1.0:
        # The batch stored implied_prob as a fraction (the audit flags
        # this IMPLIED_SCALE_FRACTION); the Edge was computed against
        # the percent scale all along, so compare on that scale.
        old_pct = old_pct * 100.0
    old_edge = goat_scoring.edge_component(
        goat_scoring.calibrated_edge(conf, old_pct))
    if abs(recorded - old_edge) > TOL_EDGE:
        return None  # not a non-EV v4 edge; the merge did not stale it
    new_ce = goat_scoring.calibrated_edge(conf, fresh_implied)
    total, bd = goat_scoring.combined_score(
        new_ce, conf, sb["data"], sb["lowvar"], sb["news"])
    if abs(bd["edge"] - recorded) <= 0.05:
        return None  # no-op: the fresh implied leaves the edge unchanged
    old_total = sb.get("total")
    sb["edge"] = bd["edge"]
    sb["total"] = total
    v["combined_score"] = total
    return ("score edge %s -> %s, total %s -> %s "
            "(implied %s -> %s, v4 refresh)"
            % (recorded, bd["edge"], old_total, total,
               old_implied, fresh_implied))


def normalise_verdict(v, event=None, enrichment=None):
    """Normalise and audit ONE verdict in place (fix 2/5/6/7/9/12/15).

    Returns {"corrections": [...], "flags": [...], "problems": [...]} where
    each entry is a human-readable string; corrections are (field,
    old -> new) style. Flagged verdicts get flag_for_review=True plus
    flag_reasons; flagged verdicts are NEVER dropped. Problems are
    fail-the-run in strict mode.
    """
    eid = v.get("eventId")
    corrections, flags, problems = [], [], []
    tag = "%s v %s (%s)" % (v.get("home"), v.get("away"), eid)

    if is_phantom(eid):
        problems.append("%s: phantom 11111111 eventId (no Sportradar "
                        "record) — drop at acquisition" % tag)
        return {"corrections": corrections, "flags": flags, "problems": problems}

    if v.get("verdict") != "SELECTION":
        return {"corrections": corrections, "flags": flags, "problems": problems}

    odds = _num(v.get("odds"))
    if odds is None:
        problems.append("%s: no numeric odds (cannot margin-remove)" % tag)
        return {"corrections": corrections, "flags": flags, "problems": problems}

    # --- Whitelist (5 Dec 2026, D-b B2): market_family is always
    # carried. A SELECTION with market_family null (the 3 Dec v2
    # defect — 26 selections shipped with the field null) gets the
    # family derived from its market/outcome here; a family that
    # cannot be derived, or a cut family recorded as market_family,
    # is a problem, never a silent pass.
    fam = v.get("market_family")
    if not fam:
        derived = _infer_family(v.get("market") or "", v.get("outcome") or "")
        if derived is None:
            problems.append("%s: market_family missing and cannot be "
                            "derived from market %r outcome %r"
                            % (tag, v.get("market"), v.get("outcome")))
        elif derived in CUT_FAMILIES:
            if derived == "asian_totals":
                # D6 (5 Dec 2026, Peter-approved) + F-228 (7 Dec 2026):
                # _infer_family returns asian_totals only for the
                # whole-line Over/Under subset (or an "Asian Total"
                # market) — the approved label, but it lives in
                # evaluated_families only, never as the selection's
                # family. The selection itself is recorded as "totals"
                # (the lines are priced under totals with push
                # handling); the D6 label is kept in the correction
                # note so the mapping is auditable.
                corrections.append("%s: market_family None -> totals "
                                   "(derived whole-line Over/Under subset; "
                                   "D6 label asian_totals lives in "
                                   "evaluated_families, F-228)" % tag)
                v["market_family"] = "totals"
            else:
                problems.append("%s: market %r outcome %r maps to cut family "
                                "%r (5 Dec 2026 whitelist)"
                                % (tag, v.get("market"), v.get("outcome"), derived))
        else:
            corrections.append("%s: market_family None -> %s (derived "
                               "from market/outcome)" % (tag, derived))
            v["market_family"] = derived
    elif fam in CUT_FAMILIES:
        problems.append("%s: market_family %r is a cut family "
                        "(5 Dec 2026 whitelist)" % (tag, fam))
    elif fam not in WHITELIST_FAMILIES:
        problems.append("%s: market_family %r is not a canonical "
                        "whitelist family" % (tag, fam))

    # --- Fix 2: implied_prob / value_edge / raw_edge, one definition ---
    # (EV families exempt from the edge rewrite — D2 fix, 3 Dec 2026;
    # see _is_ev_family and the module header. Their implied_prob is
    # still corrected here; only the two edge fields are left alone.)
    # NE16 (B11): route through the market-aware path — plain de-vig
    # over the market's own outcomes is wrong for Goal Bounds ranges
    # and Double Chance (overlapping outcomes). _market_aware_implied
    # falls back to plain de-vig when the market-aware path cannot
    # derive a value, so this never fails a verdict by itself.
    market, outcomes, why = find_market_entry(event, v)
    if outcomes is None:
        problems.append("%s: cannot margin-remove implied_prob: %s" % (tag, why))
    else:
        implied = _market_aware_implied(market, v, odds, outcomes)
        if implied is None:
            problems.append("%s: margin removal failed on market odds" % tag)
        else:
            implied = round(implied, 1)
            old = _num(v.get("implied_prob"))
            implied_corrected = old is None or abs(old - implied) > TOL_IMPLIED
            if implied_corrected:
                corrections.append("%s: implied_prob %s -> %s (margin-removed)"
                                   % (tag, v.get("implied_prob"), implied))
                v["implied_prob"] = implied
            conf = _num(v.get("confidence"))
            if conf is None:
                problems.append("%s: no numeric confidence (cannot define "
                                "value_edge)" % tag)
            elif not _is_ev_family(v):
                # D2 fix (3 Dec 2026): EV families (DNB/DC/AH) keep
                # their builder-recorded rule-25 EV edges — see the
                # module header. Rewriting them to confidence-implied
                # demoted every DC leg (RAW_EDGE_MISMATCH).
                value_edge = round(conf - v["implied_prob"], 1)
                old_ve = _num(v.get("value_edge"))
                if old_ve is None or abs(old_ve - value_edge) > TOL_EDGE:
                    corrections.append("%s: value_edge %s -> %s "
                                       "(confidence - implied)"
                                       % (tag, v.get("value_edge"), value_edge))
                    v["value_edge"] = value_edge
            raw_prob = _num(v.get("raw_prob"))
            if raw_prob is None:
                problems.append("%s: no numeric raw_prob (cannot define "
                                "raw_edge)" % tag)
            elif not _is_ev_family(v):
                raw_edge = round(raw_prob - v["implied_prob"], 1)
                old_re = _num(v.get("raw_edge"))
                if old_re is None or abs(old_re - raw_edge) > TOL_EDGE:
                    corrections.append("%s: raw_edge %s -> %s "
                                       "(raw_prob - implied)"
                                       % (tag, v.get("raw_edge"), raw_edge))
                    v["raw_edge"] = raw_edge

            # --- Fix 2b (NE17, B14): the implied correction above stales
            # score_breakdown["edge"] (the v4 Edge is confidence minus
            # the margin-removed implied) whenever the odds moved between
            # batch time and merge time. Refresh it from the fresh
            # implied + the recorded confidence, with total +
            # combined_score recomputed (see _refresh_score_edge). EV
            # families are untouched: their edge never depended on
            # implied in the first place.
            if implied_corrected and old is not None:
                refresh = _refresh_score_edge(v, old, implied)
                if refresh is not None:
                    corrections.append("%s: %s" % (tag, refresh))

    # --- Fix 15: DNB/DC EV label (ev_value is the rule-25 EV edge) ---
    fam = v.get("market_family") or ""
    market = v.get("market") or ""
    is_dnb = fam == "draw_no_bet" or "draw no bet" in market.lower()
    is_dc = fam == "double_chance" or "double chance" in market.lower()
    if is_dnb or is_dc:
        ev = (dnb_ev(v.get("p_win"), v.get("p_draw"), odds) if is_dnb
              else dc_ev(v.get("p_win"), v.get("p_draw"), odds, v.get("outcome")))
        if ev is None:
            flags.append("DNB/DC EV uncomputable (p_win/p_draw/outcome "
                         "missing or out of range) — cannot label")
        else:
            ev = round(ev, 1)
            if _num(v.get("ev_value")) is None or abs(_num(v["ev_value"]) - ev) > 1.5:
                corrections.append("%s: ev_value %s -> %s (rule-25 EV)"
                                   % (tag, v.get("ev_value"), ev))
            v["ev_value"] = ev
            v["negative_ev"] = bool(ev < 0)
            if ev < 0:
                flags.append("negative-EV %s selection (EV %+.1f) — kept, labelled"
                             % ("DNB" if is_dnb else "DC", ev))

    # --- Fix 5: corners rationale must cite the corner data ---
    if fam == "corners":
        ngr = (enrichment or {}).get("non_goal_rates") \
            if isinstance(enrichment, dict) else None
        ok, detail = corners_citation_ok(v.get("rationale"), ngr)
        if not ok:
            flags.append("corners rationale does not cite venue-split "
                         "corner rates: %s" % detail)

    # --- Fix 6: pivot audit fields + gate + boilerplate ---
    if v.get("pivoted"):
        orig = v.get("original_under_market")
        if not orig:
            problems.append("%s: pivoted=true but no original_under_market "
                            "(pivot unauditable)" % tag)
        else:
            v["pivot_original_market"] = orig
            pivot_edge = _num(v.get("raw_edge"))
            if pivot_edge is None:
                problems.append("%s: pivoted but raw_edge missing "
                                "(cannot set pivot_edge)" % tag)
            else:
                if _num(v.get("pivot_edge")) is None \
                        or abs(_num(v["pivot_edge"]) - pivot_edge) > TOL_EDGE:
                    corrections.append("%s: pivot_edge %s -> %s (recorded "
                                       "raw edge of the pivot)"
                                       % (tag, v.get("pivot_edge"), pivot_edge))
                v["pivot_edge"] = pivot_edge
                if pivot_edge < PIVOT_GATE:
                    flags.append("pivot gate: pivot_edge %+.1f < +%.0f"
                                 % (pivot_edge, PIVOT_GATE))
        if PIVOT_BOILERPLATE_RE.search(v.get("rationale") or "") \
                and not _is_ah_line(v) and orig:
            old_text = PIVOT_BOILERPLATE_RE.search(v["rationale"]).group(0)
            v["rationale"] = PIVOT_BOILERPLATE_RE.sub(
                _true_pivot_description(v), v["rationale"], count=1)
            corrections.append("%s: false pivot boilerplate %r replaced "
                               "with the true pivot description"
                               % (tag, old_text))

    # --- Fix 7: Win Either Half Bradford fields ---
    if "Win Either Half" in market:
        missing = [k for k in ("p_win_h1", "p_win_h2", "p_win_match")
                   if v.get(k) is None]
        if missing:
            flags.append("Win Either Half verdict missing %s"
                         % ", ".join(missing))

    # --- Fix 9: best pick by recorded family scores ---
    probs, fl = _best_pick(v)
    problems.extend("%s: %s" % (tag, p) for p in probs)
    flags.extend(fl)

    # --- Story resolution (5 Dec 2026, FIX_PLAN §6 step 6 contract) ---
    # The story slice sets story_disagrees=true + story_pick; the slips
    # slice blocks booking while the flag is set with no resolution.
    # Record story_resolution here (engine_stands:<reason> /
    # moved_to_story / unresolved — see _resolve_story). An unresolved
    # disagreement is flagged for review, never dropped.
    resolution = _resolve_story(v)
    if resolution == "unresolved":
        flags.append("story disagreement unresolved (story_disagrees=true, "
                     "no story_resolution reason) — pick stays labelled, "
                     "out of slips until resolved")

    # --- Fix 12: false "proxy-priced" boilerplate ---
    if "proxy" in (v.get("rationale") or "").lower():
        if event is None:
            flags.append("proxy-priced note unchecked (no event packet)")
        elif has_plain_1x2(event):
            removed = _strip_proxy_note(v)
            v["proxy_note_removed"] = True
            corrections.append("%s: false proxy-priced note removed "
                               "(standard 1X2 was offered): %r" % (tag, removed))
        else:
            v["proxy_note_removed"] = False

    # --- D5: pi-ratings block carried from the enrichment packet ---
    # The merge is the packet-fields hook for pi-ratings: a verdict
    # whose enrichment carries a pi_ratings block gets the block
    # attached (with its as_of); a SELECTION verdict whose enrichment
    # has no pi block is flagged, never dropped and never failed —
    # pi-ratings are enrichment, and a missing enrichment block must
    # not lose a leg (a leg is NEVER removed).
    if isinstance(enrichment, dict) and enrichment.get("pi_ratings"):
        v["pi_ratings"] = enrichment["pi_ratings"]
    elif v.get("verdict") == "SELECTION":
        flags.append("pi-ratings missing (enrichment without pi block)")

    if flags:
        v["flag_for_review"] = True
        v["flag_reasons"] = list(flags)
    return {"corrections": corrections, "flags": flags, "problems": problems}


def attach_pi_ratings_to_verdict(verdict, pi_block):
    """Attach a pi-ratings block (pi_ratings.pi_features_for_fixture)
    to a verdict dict in place under key "pi_ratings". Returns the
    block. Raises ValueError on a non-dict verdict/block, or on a
    block missing pi_home/pi_away/as_of — an incomplete pi block is
    not attached silently."""
    if not isinstance(verdict, dict):
        raise ValueError("attach_pi_ratings_to_verdict: verdict must be "
                         "a dict, got %r" % (verdict,))
    if not isinstance(pi_block, dict):
        raise ValueError("attach_pi_ratings_to_verdict: pi_block must be "
                         "a dict, got %r" % (pi_block,))
    for key in ("pi_home", "pi_away", "pi_diff", "as_of"):
        if key not in pi_block:
            raise ValueError("attach_pi_ratings_to_verdict: pi_block "
                             "missing %r" % (key,))
    verdict["pi_ratings"] = pi_block
    return pi_block


def normalise_board(verdicts, events_by_id=None, enrichment_by_id=None,
                    strict=True):
    """Normalise every verdict in a merged board (fixes 2/5/6/7/9/12/15).

    verdicts is mutated in place. events_by_id / enrichment_by_id map
    eventId -> the sweep event / enrichment record (None disables the
    checks that need them, except the implied_prob check, which FAILS
    without an event packet). Returns a report dict with per-fix counts.
    In strict mode any problem raises MergeValidationError (fail the run);
    in audit mode (strict=False) problems are counted and returned so a
    past board can be recomputed for diagnosis.
    """
    events_by_id = events_by_id or {}
    enrichment_by_id = enrichment_by_id or {}
    report = {"verdicts": len(verdicts), "problems": [], "corrections": [],
              "flagged": 0,
              "counts": {"implied_corrected": 0, "value_edge_corrected": 0,
                         "raw_edge_corrected": 0, "score_edge_refreshed": 0,
                         "ev_labelled": 0,
                         "ev_negative": 0, "corners_uncited": 0,
                         "pivot_gate_failed": 0, "pivot_boilerplate_fixed": 0,
                         "weh_missing_fields": 0, "phantom": 0,
                         "best_pick_not_top": 0, "best_pick_unverifiable": 0,
                         "proxy_note_removed": 0, "proxy_note_kept": 0}}
    for v in verdicts:
        eid = v.get("eventId")
        res = normalise_verdict(v, events_by_id.get(eid),
                                enrichment_by_id.get(eid))
        report["problems"].extend(res["problems"])
        report["corrections"].extend(res["corrections"])
        if res["flags"]:
            report["flagged"] += 1
        c = report["counts"]
        for corr in res["corrections"]:
            if ": implied_prob " in corr:
                c["implied_corrected"] += 1
            elif ": value_edge " in corr:
                c["value_edge_corrected"] += 1
            elif ": raw_edge " in corr:
                c["raw_edge_corrected"] += 1
            elif ": score edge " in corr:
                c["score_edge_refreshed"] += 1
            elif ": ev_value " in corr:
                c["ev_labelled"] += 1
            elif "false proxy-priced note removed" in corr:
                c["proxy_note_removed"] += 1
            elif "false pivot boilerplate" in corr:
                c["pivot_boilerplate_fixed"] += 1
        for fl in res["flags"]:
            if fl.startswith("corners rationale"):
                c["corners_uncited"] += 1
            elif fl.startswith("pivot gate:"):
                c["pivot_gate_failed"] += 1
            elif fl.startswith("Win Either Half verdict missing"):
                c["weh_missing_fields"] += 1
            elif fl.startswith("negative-EV"):
                c["ev_negative"] += 1
            elif fl.startswith("selection ") and "outscored by" in fl:
                c["best_pick_not_top"] += 1
        for p in res["problems"]:
            if "phantom 11111111" in p:
                c["phantom"] += 1
            elif "without a combined_score" in p or "no eligible family" in p \
                    or "evaluated_families missing" in p:
                c["best_pick_unverifiable"] += 1
        if v.get("proxy_note_removed") is False:
            c["proxy_note_kept"] += 1
    if report["problems"] and strict:
        raise MergeValidationError(
            "%d merge problem(s):\n%s"
            % (len(report["problems"]), "\n".join(report["problems"][:20])))
    return report


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def events_by_id(events_doc):
    """events.json (list or {"events": [...]}) -> {eventId: event}."""
    ev_list = events_doc if isinstance(events_doc, list) \
        else events_doc.get("events", [])
    return {e.get("eventId"): e for e in ev_list
            if isinstance(e, dict) and e.get("eventId")}


def enrichment_by_id(enrichment_doc):
    """enrichment_v2.json ({eventId: record}) -> the same mapping."""
    if isinstance(enrichment_doc, dict):
        return enrichment_doc
    return {}
