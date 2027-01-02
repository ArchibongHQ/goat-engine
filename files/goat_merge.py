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
Fix 8 (phantoms): eventIds matching ^sr:match:11111111 have no
    Sportradar record and can never settle. Refusal is
    unconditional (2 Jan 2027, R11): priced listing markets and
    a placeholder_markets_bind stamp are ignored for this
    class, because that exception let eight such fixtures reach
    verdicts and slips. Every one drops at acquisition as a
    named exclusion (drop_phantom_fixtures). A row already past
    that boundary, as in a replay of frozen inputs, becomes a
    named phantom no-bet exclusion on the verdict board here,
    never a selection, and validate_board.py fails any phantom
    row that is not in that shape as a backstop.
Fix 9 (best pick): every evaluated_families entry must record a numeric
    combined_score. The dict carries the 17 canonical whitelist families
    (5 Dec 2026, D-b B2 as amended A2/A3; + clean_sheet, D-27, 10 Dec 2026) PLUS the 2 cut families
    (asian_totals, cards_shots_fouls_offsides) whenever the book offers
    them — a cut family is recorded evaluated-not-selected (selected
    false, combined_score 0.0, reason recorded), never selected. That is
    the F-228 ruling (7 Dec 2026): the checklist (the gate) requires the
    record, so the merge accepts it; the whitelist bans only SELECTING
    a cut family. A cut family marked selected, or recorded as
    market_family, is a problem. The selection must be the top eligible score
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
import gzip
import json
import math
import os
import re
from market_register import is_gg_no  # noqa: E402
import coherence_check as _cc  # F9: market-coherence check (check_views at the merge)

try:
    import goat_scoring  # NE16 (B11): market-aware margin removal.
    # goat_scoring is stdlib-only (no imports at all), so this cannot
    # create a circular import. Same-directory import: merge_main.py
    # puts the live files dir (or the integrated tree root, which
    # holds goat_scoring.py alongside this file) on sys.path.
except ImportError:  # layout without goat_scoring.py alongside:
    goat_scoring = None  # _market_aware_implied falls back to plain de-vig

try:
    import board_presentation as _bp  # placeholder probe, count truth
except ImportError:  # layout without the presentation module alongside
    _bp = None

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
# the 17 canonical market families a board may select (D-b B2 as
# amended A2/A3; + clean_sheet, D-27, 10 Dec 2026). The 2 cut keys (asian_totals,
# cards_shots_fouls_offsides) may never be SELECTED — a cut family
# recorded as market_family, or marked selected in evaluated_families,
# is a merge problem. But they MUST be recorded in evaluated_families
# as evaluated-not-selected when the book offers them (plan §6 rule 13;
# F-228 ruling 7 Dec 2026: the checklist requires the record, the
# whitelist bans only the selection — the merge used to forbid the
# record itself, which failed 48 verdicts on the 7 Dec board). A
# missing market_family is derived from the market/outcome here
# (the 3 Dec v2 defect: 26 selections shipped with market_family
# null) or the verdict is a problem.
# Phase 1 (story-first rebuild, 10 Dec 2026): 21 whitelist families —
# the 16 above plus Anytime Goalscorer, Shots on Target, Draw-or-BTTS
# and Asian Totals (moved out of CUT), plus Clean Sheet (D-27).
# catalogue audit (files/market_catalogue.json, 9+10 Dec offered names).
# D-27 (10 Dec 2026): 21 whitelist families — clean_sheet joins.
WHITELIST_FAMILIES = frozenset({
    "1x2", "double_chance", "draw_no_bet", "totals", "asian_handicap",
    "result_and_totals", "halves", "both_halves", "to_qualify",
    "goal_bounds", "corners", "team_totals", "btts", "handicap_3way",
    "second_half_goals", "excluded_number_of_goals",
    "anytime_goalscorer", "shots_on_target", "draw_or_btts",
    "asian_totals", "clean_sheet",
})
CUT_FAMILIES = frozenset({
    "cards_shots_fouls_offsides",
})



def _p0_live():
    """P0 LIVE doctrine flag: constrained global-argmax live.
    GOAT_P0_LIVE=0 reverts to the story path. Rule 17 never-Under
    is preserved either way (14 Dec 2026 conflict resolution): an
    Under argmax pivots to the best non-Under candidate."""
    return os.environ.get("GOAT_P0_LIVE", "1").strip().lower() not in (
        "0", "off", "false", "no", "")


def _infer_family(market, outcome):
    """Canonical family key for a market/outcome pair, or None when the
    pair cannot be mapped. Returns cut keys too (the caller errors on
    them); a cut family recorded on a verdict is a problem, never a
    silent pass. Name-based, mirroring the engine's family map."""
    m = _norm(market)
    o = _norm(outcome)
    if not m:
        return None
    if m in ("1x2", "match result") or "full time result" in m:
        return "1x2"
    # 1st/2nd Half Double Chance is a HALVES-family market (engine +
    # whitelist table, 5 Dec 2026 for 2H; D-27, 10 Dec 2026 for 1H):
    # it pools into Halves 10 and its probability comes from the half
    # rates, never the full-match 1X2. (The merge used to file 1H DC
    # under double_chance while batch 6 filed it under halves — D-27
    # aligns them; the grading key halves:dc:fh already existed.)
    if ("1st half" in m or "2nd half" in m) and "double chance" in m:
        return "halves"
    if "double chance" in m and "&" in m:
        # Compound cover plus totals or both teams score is
        # a result and totals market, settled in closing odds,
        # story selection and grading. Filing it as plain
        # double chance made validator R25 judge a compound
        # outcome as a 1X, 12 or X2 cover in gen1217 replay2.
        return "result_and_totals"
    if "double chance" in m:
        return "double_chance"
    if "draw no bet" in m:
        return "draw_no_bet"
    if "no bet" in m:
        # "Home/Away No Bet": DNB-shaped (one side + Draw, the other
        # side void) — the DNB family is priced from the Draw No Bet
        # market, so this is a map-only fix (Phase 1 Tier B).
        return "draw_no_bet"
    if "excluded" in m:
        # "Excluded Number of Goals" / "Excluded Goals" (A3, 17th
        # family): match, Home, Away and First Half variants share one
        # key; the variant rides in the market name.
        return "excluded_number_of_goals"
    if "clean sheet" in m or "win to nil" in m:
        # D-27 (10 Dec 2026): Clean Sheet / Win to Nil is one family
        # (team, win-to-nil, half-scoped and Or-Any variants share the
        # key; the variant rides in the market name). This arm sits
        # BEFORE the half arm below, so the half-scoped clean sheets
        # file here, not under halves.
        return "clean_sheet"
    if "goal bounds" in m:
        return "goal_bounds"
    if "to qualify" in m or "to advance" in m:
        return "to_qualify"
    # Phase 1 (10 Dec 2026): player markets route here, before any
    # other arm can swallow them — "Player to score in both halves"
    # used to land in both_halves, "Player 1st half shots on target"
    # in halves. Goalscorer markets file under anytime_goalscorer;
    # every other player prop stays in the cut family.
    if "player" in m:
        if "score" in m or "goals" in m:
            return "anytime_goalscorer"
        return "cards_shots_fouls_offsides"
    if "goalscorer" in m or m.startswith("first to score"):
        return "anytime_goalscorer"
    if "both halves" in m or "to score in both halves" in m:
        return "both_halves"
    if "corners" in m or m.startswith("corner"):
        return "corners"
    if "corner" in m and os.environ.get(
            "GOAT_PHASE2_STORY_FIRST", "").strip().lower() in (
                "1", "true", "yes"):
        # Phase 2 (story-first, 10 Dec 2026): every offered corner
        # market files under corners. The arm above misses the
        # singular-"corner" forms: "1st Half - Corner 1X2" filed as
        # halves, "1st Half - Corner Handicap" as asian_handicap,
        # "1st Half - Corner Range" / "1st Half - Last Corner" /
        # "1st Half - Xth Corner" as halves, and "Home/Away Team
        # Corner Range", "Last Corner", "Xth Corner" unmapped
        # (None). All 22 corner names in files/market_catalogue.json
        # contain "corner" and no non-corners market does, so the
        # substring is exact on the offered catalogue. Flag OFF
        # keeps the old mapping exactly.
        return "corners"
    if "draw or gg" in m or "draw or btts" in m or "draw or both teams to score" in m:
        # "Draw Or GG/NG" IS Draw-or-BTTS (draw OR both teams score) —
        # not plain BTTS: the gg/ng arm below used to swallow it, batch
        # 6 filed it under result_and_totals, and batch 4 recorded it
        # unpriced. One family now, everywhere (Phase 1).
        return "draw_or_btts"
    if "gg/ng" in m or "both teams to score" in m or "which team to score" in m:
        return "btts"
    if "3way" in m or "3 way" in m or "3-way" in m:
        return "handicap_3way"
    if "handicap" in m and "booking" not in m and "card" not in m:
        # Bookie's "Handicap" market carries BOTH families: 3-way
        # lines have (X:Y) outcomes ("Home (0:1)", "Draw (0:1)"),
        # Asian lines have (+N) outcomes ("Home (+1.5)") with an
        # hcp= specifier. The outcome — not the name — distinguishes
        # them. (A 3-way pick was never selected on any measured day,
        # so this arm is outcome-form-based, verified against the
        # 4 Dec inventory, not against a recorded pick.)
        if re.search(r"\(\d+:\d+\)", o):
            return "handicap_3way"
        return "asian_handicap"
    if "shots on target" in m and "player" not in m:
        # Team/match Shots on Target (Phase 1 family). Player SoT was
        # routed to the cut family by the player arm above; the guard
        # here is belt-and-braces. Placed before the halves arm, which
        # used to swallow the 1st-half SoT markets.
        return "shots_on_target"
    if ("1st half" in m or "2nd half" in m or m.startswith("h1 ")
            or m.startswith("h2 ") or "win either half" in m
            or "either half" in m):
        # Bookings/cards markets with "1st/2nd half" + "total" in the
        # name ("1st Half - Home Total Bookings") are cut, not halves.
        if "booking" in m or "card" in m:
            return "cards_shots_fouls_offsides"
        if "over/under" in m or "total" in m or "home o/u" in m or "away o/u" in m or "away team total" in m:
            # Half team totals are team totals, not halves; 2nd-half
            # match totals are second_half_goals (A2); 1st-half match
            # totals stay in halves EXCEPT the Over 0.5 line, which is
            # cut (A2: cut = 1st Half Total Over 0.5 only) — returning
            # None makes the merge flag it as a problem, fail-closed.
            # Away twin included: producers stamp 1st Half -
            # Away O/U as team_totals, and inference returning
            # halves rewrote its grading key on 1 January 2027.
            if "home o/u" in m or "away o/u" in m or "away team total" in m or "home team total" in m:
                # D-27: "2nd Half - Home Team Total" used to fall through
                # to second_half_goals while its Away twin filed under
                # team_totals — both are team totals now, matching batch 6.
                return "team_totals"
            if "2nd half" in m or m.startswith("h2 "):
                return "second_half_goals"
            # 16 Dec 2026: H1 Over 0.5 cut lifted (Peter 09:29 WAT);
            # first-half match totals file under halves, all lines.
            return "halves"
        return "halves"
    if "asian handicap" in m or "ah " in m or m.startswith("ah"):
        return "asian_handicap"
    if "asian total" in m or "asian over/under" in m:
        return "asian_totals"
    if "home o/u" in m or "away o/u" in m or "team total" in m:
        return "team_totals"
    if ("& over" in m or "& under" in m or " and over" in m or "result &" in m
            or ((" or over" in m or " or under" in m)
                and m.startswith(("home", "away", "draw")))):
        # Result-and-totals combos BEFORE the totals arm: "1X2 &
        # Over/Under" used to land in totals (the "over/under" arm
        # fired first) while the batches price it as result_and_totals.
        # The " or over"/" or under" extension covers the Or-Over/
        # Or-Under markets the batches' OR-markets block already prices;
        # the home/away/draw prefix keeps "GG or Over 2.5 Goals" (a
        # BTTS-or-totals combo with no joint model) out of this family.
        return "result_and_totals"
    if "over/under" in m or m == "total" or "total goals" in m:
        # Count-prop Over/Under markets (shots/fouls/offsides/cards/
        # goal kicks/throw-ins/tackles/saves) are cut, not totals — the
        # totals arm used to swallow them on "over/under" alone.
        if any(k in m for k in ("shots", "fouls", "offsides", "cards",
                                "bookings", "goal kicks", "throw-ins",
                                "tackles", "saves")):
            return "cards_shots_fouls_offsides"
        return "totals"
    if any(k in m for k in ("card", "cards", "shots", "fouls", "offsides",
                            "bookings", "player ")):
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
        flag when present, else the family inference below).
        Flag OFF only: under GOAT_PHASE2_STORY_FIRST (Phase 2,
        story-first) the abstention is removed and a corners
        disagreement resolves like any other family's;
      - "unresolved" otherwise (fail-closed: the pick stays on the
        board, labelled, out of slips until resolved).
    An already-set story_resolution is never overwritten. Returns the
    recorded value, or None when the story selector did not disagree.
    NOTE (seam, 5 Dec 2026): the story slice's resolve helper does not
    exist yet in this tree, so the recording is implemented directly
    here per the contract; when the helper lands, this should call it
    and keep the same recorded values."""
    existing = v.get("story_resolution")
    # Phase 2 (story-first, 10 Dec 2026): the corners abstention is
    # REMOVED under GOAT_PHASE2_STORY_FIRST — the story can hold a
    # corners view now, so a corners pick vs a non-corners story
    # market is a genuine disagreement, resolved like any other
    # family's (moved_to_story / engine_stands / unresolved below).
    # Both corners-specific branches below are therefore skipped
    # when the flag is ON. Flag OFF keeps the fix-round-3 (C9)
    # behaviour exactly.
    _story_first = os.environ.get(
        "GOAT_PHASE2_STORY_FIRST", "").strip().lower() in (
            "1", "true", "yes")
    # FIX (fix round 3, F3): the engine now records story_abstains on
    # the verdict (goat_scoring.decide_pick / final_story_flags) when
    # the pick is corners and the story market is not corners. The
    # flag is the authority — record the abstention from it, without
    # family inference. The inference rule below stays as the fallback
    # for verdicts recorded before the flag existed (delivered
    # batches 1-3 carry no story_abstains field).
    if v.get("story_abstains") and not _story_first:
        if existing:
            return existing
        v["story_resolution"] = "story_abstains:corners_no_view"
        return v["story_resolution"]
    if _story_first and existing:
        # Phase 2: the abstention branch above is skipped when the
        # flag is ON, but the "never overwrite" contract still holds
        # — an already-set resolution is returned, whatever the
        # disagreement flags say. (Flag OFF never reaches this line:
        # the branch above returns existing first when the flag is
        # set, so flag-OFF behaviour is unchanged.)
        return existing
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
    # F-338: shipped aligned fall-through entry (story_pick itself is
    # the original selection, preserved truthfully).
    _used = v.get("story_market_used") or {}
    if _used.get("market") and _norm(v.get("market")) == _norm(
            _used.get("market")) and _norm(v.get("outcome")) == _norm(
            _used.get("outcome")):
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
    # Phase 2 (story-first, 10 Dec 2026): REMOVED under
    # GOAT_PHASE2_STORY_FIRST — the branch below is skipped when the
    # flag is ON (see the note at the top of _resolve_story) and a
    # corners pick vs a non-corners story falls through to
    # "unresolved" like any other family's genuine disagreement.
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
    if v_fam == "corners" and s_fam != "corners" and not _story_first:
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


def placeholder_bindable(row):
    """Whether a placeholder row may bind. Always False.

    The probe lives in board_presentation so acquisition, merge,
    validator and checklist all refuse the same way. Priced
    markets and stamps are ignored for this class.
    """
    return False


PHANTOM_NO_BET_REASON = (
    "No bet (phantom_11111111): placeholder 11111111 eventId "
    "with no Sportradar record; excluded from analysis, "
    "never booked.")


def convert_phantom_to_no_bet(v):
    """Turn one phantom verdict row into a named exclusion.

    Inputs: a verdict dict whose eventId is a placeholder id.
    Output: True when the row was a phantom and now stands as
    a NO_BET with code phantom_11111111, else False with the
    row untouched. The shipped pick fields are cleared and
    the original pick is kept only as gated_original_pick for
    audit, so no later stage can read the row as a selection,
    a slip leg or a signed final. Priced markets and bindable
    stamps are ignored for this class. Idempotent.
    """
    if not isinstance(v, dict) or not is_phantom(v.get("eventId")):
        return False
    if _bp is not None:
        _bp.stamp_placeholder(v)
    else:
        v["placeholder_id"] = True
        v["placeholder_markets_bind"] = False
    if v.get("market") is not None or v.get("confidence") is not None:
        v["gated_original_pick"] = {
            k: v.get(k) for k in (
                "market", "outcome", "odds", "confidence",
                "value_edge", "raw_edge", "market_family",
                "bookAs", "rationale")}
    for key in ("market", "market_family", "family", "market_id",
                "outcome", "odds", "confidence", "value_edge",
                "raw_edge", "implied_prob", "combined_score",
                "combined_score_labelled", "ranking_edge",
                "bookAs", "p_fair_live", "edge_live_pts",
                "odds_age_hours",
                "devig_method_live", "odds_snapshot_id",
                "odds_snapshot_carried"):
        v[key] = None
    v.pop("devig_pick_key", None)
    v.pop("needs_odds_refresh", None)
    check = v.get("odds_check")
    if isinstance(check, dict):
        check.pop("snapshot_id", None)
        check.pop("age_hours", None)
    fams = v.get("evaluated_families")
    if isinstance(fams, dict):
        for rec in fams.values():
            if isinstance(rec, dict):
                rec["selected"] = False
    v["specifier"] = ""
    v["verdict"] = "NO_BET"
    v["no_bet"] = True
    v["no_bet_reason_code"] = "phantom_11111111"
    v["no_bet_bucket"] = "phantom_11111111"
    v["no_bet_reason"] = PHANTOM_NO_BET_REASON
    v["decision_reason"] = PHANTOM_NO_BET_REASON
    v["rationale"] = PHANTOM_NO_BET_REASON
    v["slip_eligible"] = False
    v["slip_ineligible_reason"] = "phantom_11111111"
    v["gate_labels"] = []
    v["story_pick"] = None
    v["story_runner_up"] = None
    v.pop("two_picks", None)
    v.pop("arbiter", None)
    v["arbiter_final"] = False
    return True


def drop_phantom_fixtures(fixtures):
    """Acquire-path guard (fix 8). Splits a fixture list into
    (kept, dropped). Every placeholder fixture drops, priced
    markets and stamps notwithstanding; the caller records it
    as a named exclusion, never a silent count."""
    kept, dropped = [], []
    for r in fixtures:
        if is_phantom(r.get("eventId")):
            if _bp is not None:
                _bp.stamp_placeholder(r)
            dropped.append(r)
        else:
            kept.append(r)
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


def ah_ev(raw_prob_pct, p_push, odds):
    """Whole-line AH EV in points (F-351): raw_prob is the value
    probability P(win)+0.5*P(push), so P(win)=raw-0.5*push and
    EV = P(win)*odds + P(push) - 100. Adding the push to
    raw_prob*odds double-counts it (12 Dec audit, 14/14 picks)."""
    raw, push, o = _num(raw_prob_pct), _num(p_push), _num(odds)
    if raw is None or o is None:
        return None
    if push is None:
        push = 0.0
    if push > 1.0:
        push /= 100.0
    if not (0 <= push < 1):
        return None
    win = raw / 100.0 - 0.5 * push
    if not (0 <= win <= 1):
        return None
    return (win * o + push - 1.0) * 100.0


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


# Sentinel for "no best_line key at all" in _best_pick (D-67 Fix-9):
# distinct from best_line None, which means "no eligible line".
_NO_BEST_LINE = object()


def _best_pick(v):
    """Fix 9: check the selection against the recorded family scores.

    Returns (problems, flags) and sets best_pick_flag / best_alternative
    on the verdict. A family entry without a numeric combined_score is a
    problem (the record is unauditable). Eligibility excludes families
    banned by rule 17 (Under-direction) and cut families (F-228 ruling,
    7 Dec 2026: a cut family may be RECORDED evaluated-not-selected when
    offered — selected false — but it is never eligible to be the pick,
    so it never enters the best-pick scoring pool). Under
    GOAT_PHASE2_STORY_FIRST (Phase 2, D-67 Fix-9) the rule-17 exclusion
    keys off meaning, not prose: the "banned by rule 17" sentence in a
    reason is a note about a family's non-selected Under-direction
    lines, and after a story swap selects the family the note is stale
    — so a family is excluded only when its structured best_line is
    explicitly None (no eligible line recorded) and it is not the
    selected family; a family with no best_line key at all keeps the
    prose rule because there is no structured record to key off. The
    dict carries the 17 canonical whitelist families (5 Dec 2026, D-b B2 as amended
    A2/A3; + clean_sheet, D-27, 10 Dec 2026) plus the cut families when offered; a cut family marked
    selected, or an unknown key, is a problem."""
    problems, flags = [], []
    ef = v.get("evaluated_families")
    if not isinstance(ef, dict) or not ef:
        return (["evaluated_families missing or not a dict"], flags)
    cut = sorted(set(ef) & CUT_FAMILIES)
    unknown = sorted(set(ef) - WHITELIST_FAMILIES - CUT_FAMILIES)
    cut_selected = [f for f in cut
                    if isinstance(ef.get(f), dict) and ef[f].get("selected")]
    if cut_selected:
        problems.append("evaluated_families marks cut famil%s as selected: "
                        "%s (5 Dec 2026 whitelist — a cut family is "
                        "recorded evaluated-not-selected, never selected)"
                        % ("y" if len(cut_selected) == 1 else "ies",
                           ", ".join(cut_selected)))
    if unknown:
        problems.append("evaluated_families records unknown famil%s: %s"
                        % ("y" if len(unknown) == 1 else "ies",
                           ", ".join(unknown)))
    if cut_selected or unknown:
        return problems, flags
    missing = [f for f, d in ef.items()
               if not isinstance(d, dict) or _num(d.get("combined_score")) is None]
    if missing:
        problems.append("evaluated_families without a combined_score: %s"
                        % ", ".join(sorted(missing)))
        return problems, flags
    scored = {}
    for fam, d in ef.items():
        if fam in CUT_FAMILIES:
            continue  # recorded, never eligible — cannot be the pick
        reason = str(d.get("reason") or "").lower()
        if os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower() in (
                "1", "true", "yes"):
            # D-67 Fix-9: eligibility keys off meaning, not prose (see
            # the docstring). best_line is the structured record: an
            # explicitly-None best_line means no eligible line.
            _bl = d.get("best_line", _NO_BEST_LINE)
            if _bl is None and not d.get("selected"):
                continue
            if _bl is _NO_BEST_LINE and "banned by rule 17" in reason:
                continue
        elif "banned by rule 17" in reason:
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
    # Stamp the weights the recompute used (F-354): the breakdown
    # must prove its own total in any validator shell.
    if isinstance(bd.get("weights"), dict):
        sb["weights"] = dict(bd["weights"])
    v["combined_score"] = total
    return ("score edge %s -> %s, total %s -> %s "
            "(implied %s -> %s, v4 refresh)"
            % (recorded, bd["edge"], old_total, total,
               old_implied, fresh_implied))


def capture_pick_specifier(v):
    """F-233: fill an empty pick-level specifier from the pick's own
    family best_line. Returns the correction string, or None when
    nothing was captured.

    The analysis records the specifier in the selected family's
    best_line but drops it at pick level for some markets (market 14
    Handicap 3-way, halves/both_halves totals), so an exact bind on
    (market + specifier + outcome) can never match and the leg is
    dropped at booking. The copy is GATED: it fires only when the
    best_line IS the pick -- same market, outcome and odds, in the
    pick's own market_family. best_line is the family's best line, not
    necessarily the pick's line (7 Dec 2026 sr:match:72735948: the
    halves best_line is a 2H Total line while the pick is a 2H DC leg
    -- a blind copy would stamp total=0.5 onto a DC pick). The family
    flagged `selected` is not a safe source either: verifier swaps
    leave that flag on the pre-swap family (7 Dec sr:match:72735958).
    A non-empty pick specifier is never overwritten, and a bookAs
    whose market/outcome do not match the pick is left alone.
    """
    if (v.get("specifier") or "") != "":
        return None
    fam = v.get("market_family")
    if not fam:
        return None
    fams = v.get("evaluated_families") or {}
    entry = fams.get(fam)
    if not isinstance(entry, dict):
        return None
    best = entry.get("best_line")
    if not isinstance(best, dict):
        return None
    spec = best.get("specifier") or ""
    if not spec:
        return None
    if (best.get("market") != v.get("market")
            or str(best.get("outcome")) != str(v.get("outcome"))
            or _num(best.get("odds")) != _num(v.get("odds"))):
        return None
    v["specifier"] = spec
    book_as = v.get("bookAs")
    if isinstance(book_as, dict):
        if ((book_as.get("market_name") or v.get("market")) == v.get("market")
                and (book_as.get("selection_desc") or v.get("outcome")) == v.get("outcome")):
            book_as["specifier"] = spec
    return "specifier '' -> %s (from %s best_line)" % (spec, fam)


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
        # Unconditional refusal: priced markets on the verdict
        # or the event packet, and any bindable stamp, are
        # ignored for this class. The row becomes a named
        # phantom no-bet exclusion on the verdict board, never
        # a selection, so counts reconcile and no later gate
        # can resurrect, sign or book it.
        convert_phantom_to_no_bet(v)
        corrections.append(
            "%s: phantom 11111111 eventId (no Sportradar record) "
            "converted to named no-bet exclusion "
            "phantom_11111111, priced markets and stamps "
            "notwithstanding" % tag)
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
            problems.append("%s: market %r outcome %r maps to cut family "
                            "%r (5 Dec 2026 whitelist)"
                            % (tag, v.get("market"), v.get("outcome"), derived))
        else:
            corrections.append("%s: market_family None -> %s (derived "
                               "from market/outcome)" % (tag, derived))
            v["market_family"] = derived
            # Keep the family record in step with the derivation
            # (17 Dec 2026: derived asian_handicap with the
            # evaluated_families flag cleared and no best_line
            # FAILed an-checklist candidate coverage).
            _fams = v.get("evaluated_families")
            if isinstance(_fams, dict) and isinstance(
                    _fams.get(derived), dict):
                for _fam, _rec in _fams.items():
                    if isinstance(_rec, dict):
                        _rec["selected"] = (_fam == derived)
                if not _fams[derived].get("best_line"):
                    _fams[derived]["best_line"] = {
                        "market": v.get("market"),
                        "outcome": v.get("outcome"),
                        "specifier": v.get("specifier") or "",
                        "odds": v.get("odds"),
                        "confidence": v.get("confidence"),
                        "raw_prob": v.get("raw_prob"),
                        "combined_score": v.get("combined_score"),
                    }
    elif fam in CUT_FAMILIES:
        problems.append("%s: market_family %r is a cut family "
                        "(5 Dec 2026 whitelist)" % (tag, fam))
    elif fam not in WHITELIST_FAMILIES:
        problems.append("%s: market_family %r is not a canonical "
                        "whitelist family" % (tag, fam))

    # --- F-233: pick-level specifier capture ---
    # A pick whose specifier is empty but whose own family's best_line
    # IS the pick (same market + outcome + odds) takes the specifier
    # from that line, top-level and bookAs. The gate is in
    # capture_pick_specifier: a best_line from another line, or from the
    # family flagged `selected` after a verifier swap, never matches.
    captured = capture_pick_specifier(v)
    if captured:
        corrections.append("%s: %s" % (tag, captured))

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
    elif _num(v.get("p_push")):
        # F-351: whole-line push markets (AH/totals) get the same
        # unconditional EV correction at merge, not only at the
        # board gate, so no stored ev_value carries the double-count.
        ev = ah_ev(v.get("raw_prob"), v.get("p_push"), odds)
        if ev is not None:
            ev = round(ev, 1)
            if _num(v.get("ev_value")) is None or \
                    abs(_num(v["ev_value"]) - ev) > 1.5:
                corrections.append(
                    "%s: ev_value %s -> %s (unconditional push EV)"
                    % (tag, v.get("ev_value"), ev))
            v["ev_value"] = ev
            v["negative_ev"] = bool(ev < 0)
            _push = _num(v.get("p_push"))
            _push = _push / 100.0 if _push and _push > 1 else (_push or 0)
            _win = (_num(v.get("raw_prob")) or 0) / 100.0 - 0.5 * _push
            v["p_win"] = round(_win, 4)
            v["p_push"] = round(_push, 4)
            v["p_lose"] = round(max(0.0, 1.0 - _win - _push), 4)

    # --- Fix 5: corners rationale must cite the corner data ---
    if fam == "corners":
        # F-344: never cite shots-on-target for a corners pick. Replace
        # any SoT sentence with lastxextended for/against + reconciled mu.
        ngr0 = (enrichment or {}).get("non_goal_rates") if isinstance(enrichment, dict) else None
        if isinstance(ngr0, dict):
            parts = []
            mus = {}
            for side, opp in (("home", "away"), ("away", "home")):
                lx = (ngr0.get(side) or {}).get("corners_lastxextended") or {}
                ox = (ngr0.get(opp) or {}).get("corners_lastxextended") or {}
                if lx.get("for_avg") is not None and ox.get("against_avg") is not None:
                    mus[side] = (float(lx["for_avg"]) + float(ox["against_avg"])) / 2.0
                    parts.append("%s corners lastx for %.2f/against %.2f (n=%s/%s)" % (side, lx["for_avg"], lx.get("against_avg") or 0, lx.get("for_n"), lx.get("against_n")))
            if parts:
                cite = ("Corners data (corners_lastxextended): " + "; ".join(parts)
                        + "; reconciled mu home %.2f away %.2f total %.2f." % (mus.get("home",0), mus.get("away",0), sum(mus.values())))
                rat = re.sub(r"[^.]*\bSoT\b[^.]*\.", "", v.get("rationale") or "")
                rat = re.sub(r"[^.]*shots on target[^.]*\.", "", rat, flags=re.I)
                if "corners_lastxextended" not in rat:
                    rat = (rat.rstrip() + " " + cite).strip()
                v["rationale"] = rat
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
                         "specifier_captured": 0,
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
            if "phantom 11111111" in corr:
                c["phantom"] += 1
            elif ": implied_prob " in corr:
                c["implied_corrected"] += 1
            elif ": value_edge " in corr:
                c["value_edge_corrected"] += 1
            elif ": raw_edge " in corr:
                c["raw_edge_corrected"] += 1
            elif ": score edge " in corr:
                c["score_edge_refreshed"] += 1
            elif ": ev_value " in corr:
                c["ev_labelled"] += 1
            elif "specifier '' -> " in corr:
                c["specifier_captured"] += 1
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
            if "without a combined_score" in p or "no eligible family" in p \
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
    # Archived run folders gzip delivered JSON in place; a plain
    # path resolves to its .gz sibling when only that remains.
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    gz = path + ".gz"
    if os.path.isfile(gz):
        with gzip.open(gz, "rt", encoding="utf-8") as f:
            return json.load(f)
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


# ---------------------------------------------------------------------------
# STORY AT MERGE TIME (Option A — Week 2 fix, 8 Dec 2026)
#
# The story selector runs at cron step 5b (Amendment A1, 8 Dec 2026),
# BEFORE the step-6 batch analysis and BEFORE the merge — so
# story_verdicts.json already exists when the batches call
# goat_scoring.decide_pick, and the merge is where the FINAL pick is
# settled: this application runs before validation, over each
# fixture's persisted scored candidates + story verdict. (The
# "story runs AFTER the batches" note below predates A1: on the
# 8 Dec board the story file did not exist at batch time, so
# decide_pick saw no story input there. The live order since A1 is
# story -> batches -> merge.)
#
# Candidate plumbing: the merge CANNOT reconstruct candidate lists from
# evaluated_families best_lines — measured on the 8 Dec board, the
# best_line pool misses 12/23 story candidates on the batch-6 oracle
# (the story candidate is usually NOT its family's best_line). Batches
# 1-5 therefore persist their full scored candidate lists to
# analysis_results/batch_N_candidates.json (batch 6 already did); the
# merge loads them here. This is data plumbing, NOT a story-logic
# change: no driver loads story_verdicts.json newly, batches 1-3 still
# never call decide_pick, and the story application stays single-point
# at the merge.
#
# Rule (final form, flag OFF): pool = persisted candidates;
# decision = decide_pick(pool, story_verdict) — G1: the story candidate
# is eligible and within STORY_NEAR_TIE_PTS (5.0) of decide_pick's
# pre-story max-EDGE pick. PLUS the board-pick guard G2: the story
# candidate's edge >= the BOARD pick's value_edge - 5.0. G2 binds only
# when decide_pick's pre differs from the board pick (batches 1-3
# in_set-vs-raw>=50 drift; pivoted verdicts). Swap iff G1 AND G2 AND
# the story candidate != the board pick. story_applied (recorded) = a
# swap happened. On a G2-block the merge records its own reason
# ("story market ... within 5 pts of max-EDGE but X pts below the
# published pick; published pick stands").
#
# Rule (Phase 2, flag ON — GOAT_PHASE2_STORY_FIRST): the story pick
# BINDS. The 5-point cap is gone at this site (G1's near-tie test in
# decide_pick and the G2 board-pick guard below are both skipped):
# when the story candidate is an eligible candidate (the live gates
# that exist today — raw_prob >= 50% with the Phase 7 flag OFF
# (floor-free with it ON), non-Under-direction, not an
# OR-market "No" complement) and it is not already the board pick,
# the engine re-picks to it, whatever the edge gap. The coherence
# check and the _swap_pick guards (cut family, specifier, market id,
# model, odds, implied prob) still apply — they are live gates, not
# the cap. When the board pick already IS the story pick, the
# application is a no-op consistency check (agreement, counted, no
# swap, no double-apply). When the story candidate is not eligible,
# the pick stands, recorded as engine_stands with the gate reason
# ("story_ineligible"). Phase 3 (GOAT_PHASE3_EDGE_GATE ON) replaces
# this branch entirely — see _apply_story_phase3, dispatched from
# _apply_story_to_verdict before the top-story lookup: the swap
# target is decide_pick's gated, fallen-through pick, and the
# calibrated-edge gate is the gate that lands there.
#
# Disagreement resolution (D-d): a story (dis)agreement left unresolved
# blocks the leg in slip_builder.story_check, so the merge resolves
# every story verdict it sees using the near-tie rule as the
# adjudication. Swap -> the final pick IS the story market, so
# story_disagrees is False (decide_pick semantics) and the swap itself
# is the record (story_applied + decision_reason + pick_changed_from);
# no resolution field is needed. No-swap with a genuine disagreement ->
# story_pick + story_resolution_reason are set so normalise_board's
# _resolve_story (which runs AFTER this application) records
# "engine_stands:<reason>" and the leg stays bookable. Corners ->
# story_abstains=True, story_disagrees=False, _resolve_story records
# "story_abstains:corners_no_view" (flag OFF only — Phase 2 removes
# the corners abstention; under the flag a corners disagreement is a
# genuine disagreement like any other family's). Agreement (story
# candidate IS the board pick) records applied=False by design.
#
# decide_pick / final_story_flags are INJECTED as parameters (never
# imported): goat_merge is stdlib-only with no imports — the same
# sibling-loader discipline goat_scoring uses for _infer_family.
# With no injected functions the application is a counted no-op.
# The story step must run BEFORE the merge in the pipeline (cron step
# 5b runs before the merge invocation); a missing story file is a
# fail-open no-op, counted, never a merge failure.
# ---------------------------------------------------------------------------

# G2 guard; mirrors goat_scoring.STORY_NEAR_TIE_PTS. The injected
# decide_pick is the authority for G1; this constant is only the
# board-pick guard. Flag OFF only: under GOAT_PHASE2_STORY_FIRST the
# cap is gone at this site (both G1's near-tie test and this G2 guard
# are skipped — see _apply_story_to_verdict) and the constant is
# unused by the binding path.
STORY_NEAR_TIE_PTS = 5.0

_STORY_MARKET_ALIASES = {"btts": "gg/ng"}


def _with_odds_check(sv, rec):
    """Story handoff with its odds_check attached (D-63).

    Recorded story files carry odds_check on the outer record, not
    inside story_verdict; newer emits carry it in both. Merge-owned
    propagation needs it on the handoff either way. Returns a copy
    when attaching, never mutates the loaded record."""
    if not isinstance(sv, dict):
        return sv
    # Batch C (F-330): outer record also carries data_100/thin/xg and
    # the story selection; attach any the handoff lacks so merge can
    # propagate them onto the verdict for the data-honesty gate.
    out = dict(sv)
    for key in ("odds_check", "data_100", "thin_data", "xg_kind",
                "xg_source", "selection", "runner_up",
                "news_rows_verified"):
        if out.get(key) is None and (rec or {}).get(key) is not None:
            out[key] = (rec or {}).get(key)
    # Line 46: the outer record carries the preview stamp read from
    # the preview file; the handoff may carry no status and a stale
    # count (19 Dec 2026: 10 searched zeros shipped unknown, one
    # searched 3 shipped as 0). Where the outer record has a
    # status, its preview record wins as a set.
    # Stale guard (Wave A 787), fail closed. A preview record,
    # inner or outer, stands only with strict string identity
    # agreement, every date/generation alias present agreeing,
    # at least one freshness proof (date or generation) named on
    # both sides, allowlisted status, bounded count, plain note.
    rec = rec or {}
    def _aliases(doc, keys):
        vals = [doc[k] for k in keys if k in doc and doc[k] is not None]
        if any(not isinstance(v, str) or not v.strip() for v in vals):
            return None
        return {v.strip() for v in vals}
    def _valid(doc, other):
        if doc.get("preview_status") not in (
                "searched", "not-attempted",
                "not-attempted-credit", "search-error"):
            return False
        if not (isinstance(doc.get("eventId"), str)
                and doc["eventId"].strip()
                and isinstance(other.get("eventId"), str)
                and doc["eventId"].strip() == other["eventId"].strip()):
            return False
        proof = False
        for keys in (("board_date", "date", "run_date"),
                     ("generation_id", "generation",
                      "board_generation_id",
                      "artefact_generation_id",
                      "artifact_generation_id")):
            a, b = _aliases(doc, keys), _aliases(other, keys)
            if a is None or b is None or len(a) > 1 or len(b) > 1:
                return False
            if a and b:
                if a != b:
                    return False
                proof = True
            elif a or b:
                return False
        count = doc.get("previews_found")
        note = doc.get("preview_note")
        return bool(proof and isinstance(count, int)
                    and not isinstance(count, bool)
                    and 0 <= count <= 1000
                    and (note is None or (isinstance(note, str)
                         and len(note) <= 300
                         and "<" not in note and ">" not in note)))
    if out.get("preview_status") and not _valid(out, rec):
        for key in ("previews_found", "preview_status",
                    "preview_note"):
            out.pop(key, None)
    if rec.get("preview_status") and \
            out.get("preview_status") != "searched" and \
            _valid(rec, out):
        for key in ("previews_found", "preview_status",
                    "preview_note"):
            out[key] = rec.get(key)
    return out


def propagate_story_data(verdicts, story_by_eid, events_by_id=None,
                         enrichment_by_id=None):
    """Copy story data fields onto verdicts (Batch C, F-330).

    story_data_100/story_thin_data/xg_kind/story_pick, odds
    retrieved-at from the event inventory, verified news rows from
    enrichment. data_honesty.reconcile (board gate) then publishes
    the lower score and gates divergence/thin/stale odds."""
    counts = {"propagated": 0, "no_story": 0}
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        sv = (story_by_eid or {}).get(v.get("eventId")) or {}
        if not sv:
            counts["no_story"] += 1
        else:
            if sv.get("data_100") is not None:
                v["story_data_100"] = sv["data_100"]
            if sv.get("thin_data") is not None:
                v["story_thin_data"] = bool(sv["thin_data"])
            for key in ("data_score_components", "data_100_uncapped",
                        "thin_reasons"):
                if sv.get(key) is not None:
                    v["story_" + key] = sv[key]
            for key in ("xg_kind", "xg_source"):
                if sv.get(key) is not None:
                    v[key] = sv[key]
            sel = sv.get("selection") or {}
            # F-338: story_pick is the ORIGINAL story selection, complete
            # (market/outcome/family/story/line). Raw selection legs often
            # carry outcome=None (CORNERS Team Over 2.5 on 12 Dec); derive
            # "Over <line>" from direction+line, preferring the handoff's
            # engine outcome. A fall-through market that shipped is kept
            # separately as story_market_used, never overwriting this.
            _mkt = sv.get("market") or sel.get("market")
            if _mkt:
                _out = sv.get("outcome") or sel.get("outcome")
                if not _out and sel.get("line") is not None:
                    _dir = (sel.get("direction") or "over").capitalize()
                    _out = "%s %g" % (_dir, float(sel["line"]))
                _orig = {"market": _mkt, "outcome": _out,
                         "family": _infer_family(_mkt, _out or ""),
                         "story": sv.get("story") or sel.get("story"),
                         "line": sel.get("line"),
                         # Slice 8: first-pick metrics for two-picks.
                         "odds": sv.get("odds") or sel.get("odds"),
                         "confidence": sv.get("confidence"),
                         "ev_value": sv.get("ev_value"),
                         "arbitration_score": sv.get(
                             "arbitration_score")}
                _existing = v.get("story_pick") or {}
                if (_existing.get("market")
                        and (_existing.get("market"), _existing.get("outcome"))
                        != (_orig["market"], _orig["outcome"])
                        and not v.get("story_market_used")):
                    v["story_market_used"] = _existing
                v["story_pick"] = _orig
            # F-347: the story runner-up is the second story-directed
            # market; board-gate fall-through may land on it when the
            # story pick itself fails the calibrated gate. Without
            # this, alignment knew only the single story pick.
            _ru = sv.get("runner_up") or {}
            if _ru.get("market"):
                _ru_out = _ru.get("outcome") or _ru.get("outcome_label")
                if not _ru_out and _ru.get("line") is not None:
                    _ru_dir = (_ru.get("direction") or "over").capitalize()
                    _ru_out = "%s %g" % (_ru_dir, float(_ru["line"]))
                if not _ru_out:
                    # No-line raw legs (1X2/DNB/BTTS/Both Halves).
                    _team = (_ru.get("team") or "").lower()
                    if _ru.get("market") in ("1X2", "DNB") and _team:
                        _ru_out = _team.capitalize()
                    elif _ru.get("market") in (
                            "BTTS", "Win Either Half", "Clean Sheet",
                            "Win To Nil"):
                        _ru_out = "Yes"
                    elif "Both Halves" in str(_ru.get("market")):
                        _ru_out = "No"
                _ru_market = {"AH": "Handicap", "DNB": "Draw No Bet",
                              "BTTS": "GG/NG"}.get(
                                  _ru.get("market"), _ru.get("market"))
                if _ru_market == "Team Over":
                    _ru_market = ("Home O/U" if (
                        _ru.get("team") or "").lower() == "home"
                        else "Away O/U")
                # Slice 8: carry the runner-up metrics, not just its
                # market. Raw outer-record legs carry final_p/ev as
                # fractions; the handoff record is already points.
                _conf = _ru.get("confidence")
                if _conf is None:
                    _adj = ((_ru.get("score") or {})
                            .get("confidence_adj"))
                    _base = _adj if _adj is not None else _ru.get(
                        "final_p")
                    _conf = (round(float(_base) * 100.0, 1)
                             if isinstance(_base, (int, float))
                             else None)
                _ev = _ru.get("ev_value")
                if _ev is None and isinstance(
                        _ru.get("ev"), (int, float)):
                    _ev = round(float(_ru["ev"]) * 100.0, 1)
                v["story_runner_up"] = {
                    "market": _ru_market, "outcome": _ru_out,
                    "family": _ru.get("family") or _infer_family(
                        _ru_market or "", _ru_out or ""),
                    "story": _ru.get("story"), "line": _ru.get("line"),
                    "specifier": _ru.get("specifier") or "",
                    "odds": _ru.get("odds"), "confidence": _conf,
                    "ev_value": _ev,
                    "value_edge": _ru.get("value_edge"),
                    "implied_prob": _ru.get("implied_prob") or (
                        round(float(_ru["p_fair"]) * 100.0, 1)
                        if isinstance(_ru.get("p_fair"),
                                      (int, float)) else None),
                    "raw_edge": _ru.get("raw_edge",
                                        _ru.get("raw_edge_pts")),
                    "arbitration_score": _ru.get("arbitration_score"),
                    "direction": _ru.get("direction"),
                    "story_aligned": True}
            counts["propagated"] += 1
        ev = (events_by_id or {}).get(v.get("eventId")) or {}
        retrieved = (ev.get("odds") or {}).get("retrieved_at")
        if retrieved and not v.get("odds_retrieved_at"):
            v["odds_retrieved_at"] = retrieved
        # Snapshot identity rides with the price it priced (R32,
        # 2 Jan 2027) only with proof: captured and retrieved
        # inside one window, neither in the future, judged by
        # the one data_honesty probe. Time equality alone
        # stamped any string the event carried. Stamp only
        # when the verdict price time is the event inventory
        # time, never borrow a fresh snapshot stamp for an
        # older recorded price. A verdict stamp claiming this
        # event snapshot without proof, or for a different
        # price time, clears. A different stamp for a
        # different price time is left alone: it may carry
        # refresh proof this seam cannot judge.
        # Slip legs already copy odds_snapshot_id.
        _claimed = (ev.get("odds") or {}).get("snapshot_id")
        if _claimed is None:
            _claimed = ev.get("odds_snapshot_id")
        try:
            import data_honesty as _dh
            _snap = _dh.snapshot_proof(ev)
        except Exception:
            _snap = None
        if _snap and retrieved \
                and v.get("odds_retrieved_at") == retrieved:
            v["odds_snapshot_id"] = _snap
        elif ev and v.get("odds_snapshot_id") is not None and (
                v.get("odds_snapshot_id") == _claimed
                or (retrieved
                    and v.get("odds_retrieved_at")
                    == retrieved)):
            v.pop("odds_snapshot_id", None)
            _check = v.get("odds_check")
            if isinstance(_check, dict) and _check.get(
                    "snapshot_id") == _claimed:
                _check.pop("snapshot_id", None)
        en = (enrichment_by_id or {}).get(v.get("eventId")) or {}
        news = en.get("news") or {}
        rows = 0
        for side in ("home", "away"):
            rows += len(((news.get(side) or {}).get("rows")) or [])
        if news:
            v["news_rows_verified"] = rows
    return counts


def _norm_pick_text(x):
    return " ".join(str(x or "").strip().lower().split())


def propagate_odds_check(verdicts, story_by_eid):
    """Copy story odds_check onto final verdicts (merge-owned, D-63).

    R27 fails a shipped selection whose odds_check book_odds is None,
    but only once the field is present -- and until now the merge
    dropped it, so unverified story odds shipped unlabelled. The
    check describes the STORY pick, so it propagates only when the
    final shipped pick is that same market+outcome; on a mismatch
    the verdict records odds_check_story_mismatch instead of
    inheriting a check that describes a different leg. Verdicts
    already carrying odds_check are left alone. Returns counts."""
    counts = {"propagated": 0, "mismatch": 0, "already_present": 0,
              "no_story_odds_check": 0}
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        if v.get("odds_check") is not None:
            counts["already_present"] += 1
            continue
        sv = (story_by_eid or {}).get(v.get("eventId")) or {}
        oc = sv.get("odds_check")
        if oc is None:
            counts["no_story_odds_check"] += 1
            continue
        book_as = v.get("bookAs") or {}
        final_market = v.get("market") or book_as.get("market_name")
        final_outcome = v.get("outcome") or book_as.get("selection_desc")
        if (_norm_pick_text(final_market)
                == _norm_pick_text(sv.get("market"))
                and _norm_pick_text(final_outcome)
                == _norm_pick_text(sv.get("outcome"))):
            v["odds_check"] = copy.deepcopy(oc)
            counts["propagated"] += 1
        else:
            v["odds_check_story_mismatch"] = {
                "story_market": sv.get("market"),
                "story_outcome": sv.get("outcome"),
                "final_market": final_market,
                "final_outcome": final_outcome}
            counts["mismatch"] += 1
    return counts


def propagate_preview_record(verdicts, story_by_eid):
    """Copy the story preview record onto every final verdict.

    Rule 16: the count found is recorded per fixture. The story
    verdict carries it (the selector read preview_search_<date>.json),
    but the merge only carried previews_found onto non-early
    SELECTIONs, and never carried preview_status, so NO_BET and
    early verdicts kept the batch zero: on 17 Dec 2026 the search
    file held 2 true zeros and the verdicts showed 6 (4 mismatches
    named on the night board, PR #612). The record describes the
    fixture, not the pick, so every verdict kind carries it. A
    not-attempted record clears the count to None: zero would claim
    a searched absence that never happened. Verdicts with no story
    record are left alone and counted. Returns counts."""
    counts = {"propagated": 0, "corrected": 0, "no_story": 0,
              "no_record": 0}
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        sv = (story_by_eid or {}).get(v.get("eventId")) or {}
        if not sv:
            counts["no_story"] += 1
            continue
        status = sv.get("preview_status")
        raw = sv.get("previews_found")
        count = (int(raw) if isinstance(raw, (int, float))
                 and not isinstance(raw, bool)
                 and raw == raw and raw >= 0 else None)
        if not status and count is None:
            counts["no_record"] += 1
            continue
        if str(status or "").startswith("not-attempted") \
                or status == "search-error":
            new_count = None
        elif count is not None and count > 0:
            new_count = count
            status = status or "searched"
        elif count == 0 and status == "searched":
            # searched_ok zero: a proven searched absence (B23).
            new_count = 0
        elif count == 0:
            # Zero with no searched status proves nothing: ship
            # None, never a searched zero the record cannot back.
            new_count = None
            if sv.get("preview_note") is None:
                v["preview_note"] = "Not publicly available"
        else:
            # Status recorded, count not: keep the verdict count
            # rather than invent one, stamp the status only.
            new_count = v.get("previews_found")
        if v.get("previews_found") != new_count:
            counts["corrected"] += 1
        v["previews_found"] = new_count
        if status:
            v["preview_status"] = status
        if sv.get("preview_note") is not None:
            v["preview_note"] = sv["preview_note"]
        elif status == "searched":
            v["preview_note"] = None
        counts["propagated"] += 1
    return counts


# The expected-goals stamp is one record. Copying it field by
# field and skipping missing values can splice a fresh home
# value onto a stale complete away value, so the whole stamp
# moves together, missing fields included.
XG_STAMP_FIELDS = (
    "xg_kind", "xg_source", "xg_src", "xg_w_used", "xg_w_home",
    "xg_w_away", "xg_pair_complete", "xg_share", "xg_home_pg",
    "xg_home_conc_pg", "xg_away_pg", "xg_away_conc_pg",
    "xg_home_sample", "xg_away_sample", "xg_home_source",
    "xg_away_source",
)

# The endpoint reader marker record is one record, like the
# expected-goals stamp. The marker list, the read rows it names,
# the identity cross-checks and the read basis were written
# together by the selector reader, so they move together or not
# at all. Splicing a fresh marker list onto stale read rows
# would let the census count a read whose provenance belongs to
# another run.
ENDPOINT_MARKER_FIELDS = (
    "endpoint_family_reads", "restored_endpoint_context",
    "endpoint_identity_cross_checks", "endpoint_read_basis",
)

DATA_CONSUMPTION_FIELDS = (
    "weather", "xg_kind", "xg_source", "xg_src", "xg_w_used",
    "xg_w_home", "xg_w_away", "xg_pair_complete", "xg_share",
    "xg_home_pg", "xg_home_conc_pg", "xg_away_pg",
    "xg_away_conc_pg", "xg_home_sample", "xg_away_sample",
    "xg_home_source", "xg_away_source",
    "elo_home", "elo_away", "elo_rd_home", "elo_rd_away",
    "elo_w", "elo_w_basis", "elo_missing_reason", "livescore",
    "livescore_form_present", "data_citations", "data_100",
    "data_score_components", "market_coverage",
)


def propagate_data_consumption_record(verdicts, story_by_eid):
    """Copy fixture-level data proof from story verdicts to finals.

    Batch verdicts settle the pick, while the story verdict is the
    record that consumed weather, expected goals, Elo, Livescore
    and preview-adjacent evidence. On 24 Dec 2026 weather was
    present on 19 story verdicts and absent from every merged
    verdict, so the board could not prove consumption. These
    fields describe the fixture and its evidence, not the chosen
    market, so every verdict kind carries the story record when
    one exists. Missing story data stays missing and is counted.

    The endpoint reader marker record moves the same way. The
    selector stamps endpoint_family_reads on the story verdict,
    and the census reads merged board verdicts, so a marker that
    stops at the story verdict can never count as consumed. The
    four marker fields copy atomically when the story verdict
    carries the marker key, even when the list is empty, because
    an empty list means the reader ran and read nothing and must
    replace any stale marker on the final verdict. A story
    verdict without the key predates reader markers and leaves
    the final verdict untouched, so no empty record is invented.
    """
    counts = {"propagated": 0, "fields": 0, "no_story": 0,
              "no_record": 0}
    for verdict in verdicts or []:
        if not isinstance(verdict, dict):
            continue
        story = (story_by_eid or {}).get(verdict.get("eventId")) or {}
        if not story:
            counts["no_story"] += 1
            continue
        copied = 0
        if "endpoint_family_reads" in story:
            for field in ENDPOINT_MARKER_FIELDS:
                if field in story:
                    verdict[field] = copy.deepcopy(story[field])
                else:
                    verdict.pop(field, None)
                copied += 1
        if "xg_pair_complete" in story:
            for field in XG_STAMP_FIELDS:
                if field in story:
                    verdict[field] = story[field]
                else:
                    verdict.pop(field, None)
                copied += 1
        for field in DATA_CONSUMPTION_FIELDS:
            if field in XG_STAMP_FIELDS and \
                    "xg_pair_complete" in story:
                continue
            if field not in story:
                continue
            story_value = story[field]
            final_value = verdict.get(field)
            # A missing story value must not erase proof already on
            # the final verdict. Explicit scalar states such as
            # xg_source="none" still replace stale final claims.
            if story_value in (None, [], {}) and final_value not in (
                    None, [], {}):
                continue
            verdict[field] = story_value
            copied += 1
        if copied:
            counts["propagated"] += 1
            counts["fields"] += copied
        else:
            counts["no_record"] += 1
    return counts


def load_story_verdicts(path):
    """story_verdicts.json -> ({eventId: story_verdict dict}, status).

    Tolerant of the shapes the selector and the batch loaders accept:
    a {"verdicts": [...]} doc, a bare list of records, or a mapping
    eventId -> verdict-or-record. Each record's verdict is its
    "story_verdict" sub-dict when present (the A1 handoff), else the
    record itself. Status: "ok" | "no_story_file" | "unparseable".
    A missing/unparseable file is a fail-open no-op upstream, never an
    exception here.
    """
    if not os.path.exists(path) and not os.path.exists(path + ".gz"):
        return {}, "no_story_file"
    try:
        doc = load_json(path)
    except Exception:
        return {}, "unparseable"
    by_eid = {}
    records = []
    envelope = {}
    if isinstance(doc, dict):
        for k in ("run_date", "generation_id"):
            if doc.get(k):
                envelope[k] = doc[k]
    if isinstance(doc, dict) and isinstance(doc.get("verdicts"), list):
        records = doc["verdicts"]
    elif isinstance(doc, list):
        records = doc
    elif isinstance(doc, dict):
        for eid, rec in doc.items():
            if not isinstance(rec, dict):
                continue
            sv = rec.get("story_verdict")
            by_eid[eid] = _with_odds_check(
                sv if isinstance(sv, dict) else rec, rec)
        return by_eid, "ok"
    else:
        return {}, "unparseable"
    for rec in records:
        if not isinstance(rec, dict):
            continue
        for k, val in envelope.items():
            rec.setdefault(k, val)
            if isinstance(rec.get("story_verdict"), dict):
                rec["story_verdict"].setdefault(k, val)
        sv = rec.get("story_verdict")
        eid = rec.get("eventId") or (sv or {}).get("eventId")
        if not eid:
            continue
        by_eid[eid] = _with_odds_check(
            sv if isinstance(sv, dict) else rec, rec)
    return by_eid, "ok"


def load_batch_candidates(candidates_dir, batch_no):
    """analysis_results/batch_N_candidates.json -> (doc, status).

    Status: "ok" | "missing" | "unparseable". A missing file is
    fail-open per fixture upstream (the pick stands, counted).
    """
    path = os.path.join(candidates_dir, "batch_%d_candidates.json" % batch_no)
    if not os.path.exists(path) and not os.path.exists(path + ".gz"):
        return {}, "missing"
    try:
        doc = load_json(path)
    except Exception:
        return {}, "unparseable"
    if not isinstance(doc, dict):
        return {}, "unparseable"
    return doc, "ok"


def _is_under_candidate(cand):
    """True when a candidate is Under-direction (mirror of
    merge_main.is_under_direction, plus the drivers' explicit flags).

    Explicit flags win: batch 6 records "under", batch 5 records
    direction="under". Otherwise the family/outcome inference applies
    (batches 1-3 carry neither flag). Corners/cards families are
    never Under-direction.
    """
    if cand.get("under") is True:
        return True
    if (cand.get("direction") or "") == "under":
        return True
    fam = cand.get("family") or _infer_family(
        cand.get("market_name") or cand.get("market") or "",
        cand.get("outcome") or "")
    out = cand.get("outcome") or ""
    if fam in ("corners", "cards_shots_fouls_offsides"):
        return False
    # F-250 (10 Dec 2026): an "Or Under" combo ("Home Team Or Under
    # X.5" / Yes) wins on the Under leg alone, so it is Under-direction
    # even though the outcome is just "Yes" and the result_and_totals
    # arm below (which looks at the outcome only) misses it. Any market
    # whose name contains "Or Under" counts, whatever the family.
    if "Or Under" in (cand.get("market_name") or cand.get("market") or ""):
        return True
    if fam in ("totals", "asian_totals", "team_totals", "halves"):
        return out.startswith("Under")
    if is_gg_no(cand.get("market_name") or cand.get("market"), out, fam):
        return True
    if fam == "both_halves":
        return out == "Yes"
    if fam == "result_and_totals":
        return "Under" in out
    if fam == "goal_bounds":
        return bool(re.match(r"^\s*0\s*[-–]", out))
    return False


def _dp_eligible(raw_prob, cand):
    """decide_pick eligibility, recomputed uniformly for raw
    candidates: non-Under-direction AND not an OR-market "No"
    complement — and, with the Phase 7 flag OFF only, raw_prob >=
    50. Phase 7 (10 Dec 2026, GOAT_PHASE7_OBJECTIVE=ON) removes
    the 50% floor (the Phase 3 edge gate replaces it); goat_scoring
    may be None in the exotic layout without it alongside, in which
    case the floor applies (flag OFF behaviour). This is the rule
    batches 4-6 build their decide_pick inputs with; batches 1-3
    record "eligible" as in_set instead, so their flag is NOT
    trusted here.
    """
    floor_on = not (goat_scoring is not None
                    and goat_scoring.phase7_objective())
    if floor_on and (raw_prob is None or raw_prob < 50.0):
        return False
    if _is_under_candidate(cand):
        return False  # rule 17: Under-direction never eligible
    market = cand.get("market_name") or cand.get("market") or ""
    if " Or " in market and cand.get("outcome") == "No":
        return False
    return True


def _ref_conf(ref):
    if isinstance(ref.get("score"), dict):
        return _num(ref["score"].get("conf"))
    return _num(ref.get("conf"))


def _ref_imp_pct(ref):
    if isinstance(ref.get("score"), dict):
        imp = _num(ref.get("imp"))
        return round(imp * 100.0, 1) if imp is not None else None
    if ref.get("imp_pct") is not None:
        return _num(ref.get("imp_pct"))
    imp = _num(ref.get("imp"))
    return round(imp * 100.0, 1) if imp is not None else None


def _ref_combined(ref):
    if isinstance(ref.get("score"), dict):
        return _num(ref["score"].get("total"))
    if ref.get("combined_score") is not None:
        return _num(ref.get("combined_score"))
    return _num(ref.get("combined"))


def _ref_raw_edge(ref):
    if ref.get("raw_edge") is not None:
        return _num(ref.get("raw_edge"))
    return _num(ref.get("edge"))


def _ref_breakdown(ref):
    if isinstance(ref.get("score"), dict):
        return ref["score"].get("breakdown")
    return ref.get("score_breakdown")


def _raw_to_dp(c):
    """One raw scored candidate -> a decide_pick-shaped dict, or None
    when the shape is unrecognised or lacks edge/raw_prob/confidence.

    Shapes (one per driver family):
      batches 1-3: fractions (not_lose/imp) + a "score" dict
        {conf, value_edge, total, breakdown};
      batch 6: raw already in percent, imp a fraction, "combined";
      batch 5: percents throughout (raw_pct/imp_pct), "combined_score".
    The returned dict carries the scalars the merge-time swap needs
    (edge/value_edge, raw_prob, confidence, implied_prob,
    combined_score, score_breakdown, raw_edge, edge_basis, in_set,
    market_id) plus "ref" (the raw candidate, untouched) for the
    audit fields (p_win_h1/h2/match, p_push, ev_p_*).
    D-75 (F-283): conf_basis rides along too — the probability the
    confidence was computed from — so a story-swapped verdict still
    carries the basis the evidence audit re-derives from.
    """
    market = c.get("market_name") or c.get("market")
    outcome = c.get("outcome")
    if not market or outcome is None:
        return None
    if isinstance(c.get("score"), dict):
        edge = _num(c["score"].get("value_edge"))
        raw_prob = _num(c.get("not_lose"))
        raw_prob = round(raw_prob * 100.0, 1) if raw_prob is not None else None
        imp_pct = _num(c.get("imp"))
        imp_pct = round(imp_pct * 100.0, 1) if imp_pct is not None else None
        combined = _num(c["score"].get("total"))
        breakdown = c["score"].get("breakdown")
        conf = _num(c["score"].get("conf"))
        conf_basis = _num(c["score"].get("conf_basis"))
        raw_edge = _num(c.get("edge"))
        ev_flag = bool(c.get("ev"))
    elif "combined" in c:
        edge = _num(c.get("value_edge"))
        raw_prob = _num(c.get("raw"))
        raw_prob = round(raw_prob, 1) if raw_prob is not None else None
        imp_pct = _num(c.get("imp"))
        imp_pct = round(imp_pct * 100.0, 1) if imp_pct is not None else None
        combined = _num(c.get("combined"))
        breakdown = c.get("score_breakdown")
        conf = _num(c.get("conf"))
        conf_basis = _num(c.get("conf_basis"))
        raw_edge = _num(c.get("edge"))
        ev_flag = bool(c.get("ev"))
    elif "combined_score" in c:
        edge = _num(c.get("value_edge"))
        raw_prob = _num(c.get("raw_pct"))
        raw_prob = round(raw_prob, 1) if raw_prob is not None else None
        imp_pct = _num(c.get("imp_pct"))
        imp_pct = round(imp_pct, 1) if imp_pct is not None else None
        combined = _num(c.get("combined_score"))
        breakdown = c.get("score_breakdown")
        conf = _num(c.get("conf"))
        conf_basis = _num(c.get("conf_basis"))
        raw_edge = _num(c.get("raw_edge"))
        ev_flag = bool(c.get("is_ev"))
    else:
        return None
    if edge is None or raw_prob is None or conf is None:
        return None
    d = {"edge": edge, "raw_prob": raw_prob, "market": market,
         "outcome": outcome,
         "label": c.get("label") or "%s %s" % (market, outcome),
         "family": c.get("family"), "specifier": c.get("specifier"),
         "odds": _num(c.get("odds")), "confidence": conf,
         "conf_basis": conf_basis,
         "implied_prob": imp_pct, "combined_score": combined,
         "score_breakdown": breakdown, "raw_edge": raw_edge,
         "edge_basis": "EV" if ev_flag else "implied",
         "in_set": (c.get("in_set") if c.get("in_set") is not None
                    else c.get("inset")),
         "market_id": c.get("_mid") or c.get("market_id"),
         "ref": c}
    d["eligible"] = _dp_eligible(raw_prob, c)
    return d


def normalise_candidates(entry):
    """One fixture's candidates record -> (dp_list, model).

    Accepts both persisted shapes: decide_pick-shaped lists (batch 4
    capture — dicts with a "ref", used as-is with scalar gaps filled
    from the ref) and raw scored lists (batches 1-3, 5, 6 — mapped
    through _raw_to_dp). model is {"ph","pd","pa"} (batch 6 records
    the triple at the top level; batches 1-5 under "model") or None
    when the record carries none. Unrecognised candidates are
    dropped, never fatal.
    """
    if not isinstance(entry, dict):
        return [], None
    cands = entry.get("cands") or []
    model = entry.get("model")
    if model is None and all(k in entry for k in ("ph", "pd", "pa")):
        model = {"ph": entry.get("ph"), "pd": entry.get("pd"),
                 "pa": entry.get("pa")}
        # F9: batch 6 records (lh, la) as top-level "lam" — carry
        # it into the model so the future grid check (check_fixture,
        # OWED until F6 lands) sees one shape for every batch.
        if isinstance(entry.get("lam"), (list, tuple)) \
                and len(entry["lam"]) == 2:
            model["lh"], model["la"] = entry["lam"]
    dp = []
    for c in cands:
        if not isinstance(c, dict):
            continue
        if isinstance(c.get("ref"), dict):
            ref = c["ref"]
            d = dict(c)
            _rp = _num(d.get("raw_prob"))
            if _rp is not None:
                d["raw_prob"] = round(_rp, 1)
            d.setdefault("market",
                         ref.get("market_name") or ref.get("market"))
            d.setdefault("label", ref.get("label") or "%s %s" % (
                d.get("market") or "", d.get("outcome") or ""))
            d.setdefault("family", ref.get("family"))
            d.setdefault("specifier", ref.get("specifier"))
            d.setdefault("odds", ref.get("odds"))
            d.setdefault("in_set", ref.get("in_set"))
            # ref._mid is live market id; top-level market_id may be
            # first-match wrong id (Handicap 90 vs live 16, BOOK_AS_NOT_OFFERED)
            if ref.get("_mid"):
                d["market_id"] = ref["_mid"]
            else:
                d.setdefault("market_id", ref.get("market_id"))
            d.setdefault("confidence", _ref_conf(ref))
            d.setdefault("implied_prob", _ref_imp_pct(ref))
            d.setdefault("combined_score", _ref_combined(ref))
            d.setdefault("score_breakdown", _ref_breakdown(ref))
            d.setdefault("raw_edge", _ref_raw_edge(ref))
            d.setdefault("edge_basis",
                         "EV" if ref.get("ev") else "implied")
            # F-250 (10 Dec 2026): never trust a driver flag for the
            # rule-17 ban — recompute eligibility uniformly (the same
            # _dp_eligible the raw shapes go through). Verified 0
            # diffs on the 9 Dec batch-4 file: the recompute agrees
            # with the driver flag on all 997 candidates except
            # Under-direction ones, which the driver had marked
            # eligible (its "never creates Under-direction candidates"
            # claim was false for "Or Under" combos).
            d["eligible"] = _dp_eligible(d.get("raw_prob"), ref)
            dp.append(d)
        else:
            d = _raw_to_dp(c)
            if d is not None:
                dp.append(d)
    return dp, model


def _story_matches(cand, story_verdict):
    """Mirror of goat_scoring._story_matches (same BTTS->GG/NG alias,
    same (market, outcome) / label forms) — kept here so the merge
    can locate the story candidate without importing goat_scoring.
    If the two ever disagree, goat_scoring is the authority and this
    mirror must be re-synced, not extended.
    """
    if not story_verdict:
        return False
    sm, so = _norm(story_verdict.get("market")), _norm(story_verdict.get("outcome"))
    sm = _STORY_MARKET_ALIASES.get(sm, sm)
    cm, co = _norm(cand.get("market") or cand.get("market_name")), _norm(cand.get("outcome"))
    cm = _STORY_MARKET_ALIASES.get(cm, cm)
    cl = _norm(cand.get("label"))
    if sm and so and cm == sm and co == so:
        return True
    if sm and cl and (cl == sm or cl == (sm + " " + so).strip()
                      or cl == (so + " " + sm).strip()):
        return True
    if sm and so and cl == (sm + " " + so).strip():
        return True
    return False


def _same_pick(m1, o1, m2, o2):
    """(market, outcome) identity with the BTTS->GG/NG alias."""
    a = _STORY_MARKET_ALIASES.get(_norm(m1), _norm(m1))
    b = _STORY_MARKET_ALIASES.get(_norm(m2), _norm(m2))
    return a == b and _norm(o1) == _norm(o2)


def _p_win_for_pick(ref, model):
    """D3 mirror (analyse_batch4.p_win_for_pick, text-identical in
    batches 5/6): the SELECTED side's 1X2 win probability from the
    persisted model triple — never unconditionally the home win
    probability. model is {"ph","pd","pa"} fractions.
    """
    ph, pd, pa = model["ph"], model["pd"], model["pa"]
    if ref is None:
        return round(ph, 3)
    fam = ref.get("family")
    out = ref.get("outcome") or ""
    if fam == "double_chance":
        if out.startswith("Draw or Away"):
            return round(pa, 3)
        return round(ph, 3)  # 1X and 12 (12 resolves to home)
    text = (out + " " + (ref.get("market")
                         or ref.get("market_name") or "")).lower()
    if out.startswith("Away") or "away team or" in text or "away or" in text:
        return round(pa, 3)
    if out.startswith("Home") or "home team or" in text or "home or" in text:
        return round(ph, 3)
    return round(ph, 3)


def _market_id_from_event(event, market, outcome, odds):
    """Market id for a (market, outcome) from the sweep inventory —
    the find_market_entry match (name + outcome, odds tiebreak),
    stricter than the batches' first-match market_id and equal to
    batch 5's live_market_id (name + outcome). Returns a str id or
    None when the market is not offered.
    """
    if not isinstance(event, dict):
        return None
    entry, _outs, _why = find_market_entry(
        event, {"market": market, "outcome": outcome, "odds": odds})
    if entry is None:
        return None
    mid = entry.get("id")
    return str(mid) if mid is not None else None


def _set_story_flags(v, story_verdict, story_applied_before,
                     final_story_flags, candidate_found, reason):
    """Write the story flags for the FINAL pick (decide_pick
    semantics, via the injected final_story_flags with pivoted=False:
    no pivot happens after the merge-time application — a batch-time
    pivot is already reflected in the board pick). Returns the
    (applied, disagrees, abstains) triple.

    Phase 2 (story-first): under GOAT_PHASE2_STORY_FIRST the corners
    abstention is removed, so the recorded flags are normalised
    here — story_abstains is forced False and story_disagrees is
    recomputed from the final pick alone (True exactly when the
    final pick is not the story market). This keeps the merge's
    record self-consistent whatever the injected final_story_flags
    still computes (the scoring-side abstention removal is a sibling
    Phase 2 piece behind the same flag). Flag OFF: the injected
    values are recorded exactly as returned.
    """
    pick = {"market": v.get("market"), "outcome": v.get("outcome"),
            "label": "%s %s" % (v.get("market") or "",
                                v.get("outcome") or "")}
    applied, disagrees, abstains = final_story_flags(
        pick, story_verdict, story_applied_before=story_applied_before,
        pivoted=False)
    abstains = False  # C-plus: flags recomputed vs effective story
    disagrees = not _story_matches(pick, story_verdict)
    v["story_applied"] = applied
    v["story_disagrees"] = disagrees
    v["story_abstains"] = abstains
    v["story_candidate_found"] = bool(candidate_found)
    v["decision_reason"] = reason
    return applied, disagrees, abstains


def _record_engine_stands(v, story_verdict, story_candidate, reason,
                          original_verdict=None):
    """Record a genuine disagreement the engine stands on: story_pick
    + story_resolution_reason, so normalise_board's _resolve_story
    (which runs after this application) records
    "engine_stands:<reason>" and slip_builder.story_check releases
    the leg. Only called when the final pick disagrees (never on a
    swap, an agreement, or an abstention).
    """
    # F-338: story_pick is the ORIGINAL story selection; when the
    # effective fall-through entry differs it rides separately.
    _orig = original_verdict or story_verdict
    fam = _infer_family(_orig.get("market") or "",
                        _orig.get("outcome") or "")
    v["story_pick"] = {"market": _orig.get("market"),
                       "outcome": _orig.get("outcome"),
                       "family": fam, "story": _orig.get("story")}
    if (story_verdict.get("market"), story_verdict.get("outcome")) != (
            _orig.get("market"), _orig.get("outcome")):
        v["story_market_used"] = {
            "market": story_verdict.get("market"),
            "outcome": story_verdict.get("outcome"),
            "family": (story_candidate or {}).get("family")
            or _infer_family(story_verdict.get("market") or "",
                             story_verdict.get("outcome") or "")}
    v["story_resolution_reason"] = reason


def _strip_rule17_ban_note(reason):
    """Drop the sentence(s) carrying the 'banned by rule 17' marker
    from a family reason.

    _best_pick (fix 9) keys family eligibility on that prose phrase:
    a family whose reason contains it is excluded from the eligible
    pool. The batches write the phrase on btts / both_halves /
    goal_bounds / result_and_totals families to note that the
    family's UNDER-direction lines are banned — even when the
    family's best line is a selectable non-Under line (the phrase
    also trips fix 9 on 2 unswapped picks on the delivered 8 Dec
    board). A merge-time swap selects a non-Under line by
    construction (the swap guard enforces it), so the marker is
    false for the newly selected family: the sentence is dropped and
    the SELECTED note below restates the rule-17 fact (Under lines
    stay excluded) without the trigger phrase. The rest of the
    reason is kept verbatim.
    """
    parts = re.split(r"\.\s+", reason or "")
    kept = [p for p in parts if "banned by rule 17" not in p.lower()]
    out = ". ".join(p.strip() for p in kept if p.strip())
    if out and not out.endswith("."):
        out += "."
    return out


def repair_probability_coherence_after_pick_change(
        verdicts, include_early=False):
    """Recompute probability fields for every shipped selection.

    Input is the verdict list after the last pick change and
    any de-vig reprice. Each selection is normalised in place
    through coherence_gate, the one probability definition, so
    calibrated chance, push chance, expected value and lower
    bound all describe the pick that ships. Returns the count
    of selections carrying a numeric calibrated chance after
    repair. A selection that cannot be normalised keeps its
    pick and reads unproven downstream. It is never dropped
    or swapped here.
    """
    try:
        import coherence_gate as _coherence_gate
    except Exception:  # noqa: BLE001 missing gate reads unproven
        return 0
    repaired = 0
    for verdict in verdicts or []:
        if not isinstance(verdict, dict) \
                or verdict.get("verdict") not in (None, "SELECTION") \
                or (verdict.get("early_pass_done")
                    and not include_early):
            continue
        _coherence_gate.normalise(verdict)
        if _num(verdict.get("c_hat")) is not None:
            repaired += 1
    return repaired


def _swap_pick(v, story_cand, model, event, decision_reason, counts):
    """Replace the board pick with the story candidate (G1 AND G2
    passed). Returns True on a swap, False when a guard blocks it
    (fail-closed: the published pick stands, counted).

    Field updates mirror the batch verdict construction: market /
    market_id / specifier / outcome / odds / confidence /
    implied_prob / raw_prob / value_edge / raw_edge / edge_basis /
    score_breakdown / combined_score / market_family / bookAs /
    flag_for_oddsportal / in_low_variance_set / p_win / p_draw, the
    WEH triple and p_push when the candidate carries them,
    evaluated_families selected flags flipped, pick_changed_from in
    the build_early_analysis precedent format ("Market Outcome"), and
    the batch-4 story sentence appended to the rationale.
    pre_story_pick is LEFT as the batch-time record. pivoted is LEFT
    as the batch-time record (the batch-time pivot is history; the
    swap does not un-pivot it).
    """
    ref = story_cand.get("ref") or {}
    new_market = story_cand.get("market")
    new_outcome = story_cand.get("outcome")
    new_family = story_cand.get("family") or _infer_family(
        new_market or "", new_outcome or "")
    if not new_family:
        new_family = "unclassified"  # C-plus: story wins, labelled downstream
    if _is_under_candidate(ref):  # rule 17: never swap to Under
        counts["swap_blocked_under"] = \
            counts.get("swap_blocked_under", 0) + 1
        return False
    specifier = story_cand.get("specifier")
    if specifier is None:
        specifier = ref.get("specifier")
    if specifier is None:
        counts["swap_blocked_no_specifier"] = \
            counts.get("swap_blocked_no_specifier", 0) + 1
        return False
    odds = _num(story_cand.get("odds"))
    if odds is None or odds <= 1.0:
        counts["swap_blocked_bad_odds"] = \
            counts.get("swap_blocked_bad_odds", 0) + 1
        return False
    if story_cand.get("implied_prob") is None:
        counts["swap_blocked_no_implied"] = \
            counts.get("swap_blocked_no_implied", 0) + 1
        return False
    if model is None:
        model = {}  # C-plus: missing model labels, never blocks
    mid = ref.get("_mid") or story_cand.get("market_id") \
        or ref.get("market_id") \
        or _market_id_from_event(event, new_market, new_outcome, odds)
    if mid is None:
        counts["swap_blocked_no_market_id"] = \
            counts.get("swap_blocked_no_market_id", 0) + 1
        return False
    if "Win Either Half" in (new_market or "") and not all(
            k in ref for k in ("p_win_h1", "p_win_h2", "p_win_match")):
        counts["swap_blocked_missing_weh_fields"] = \
            counts.get("swap_blocked_missing_weh_fields", 0) + 1
        return False
    old_pick = "%s %s" % (v.get("market") or "", v.get("outcome") or "")
    old_family = v.get("market_family")
    value_edge = story_cand.get("edge")
    combined = story_cand.get("combined_score")
    breakdown = story_cand.get("score_breakdown")
    try:
        breakdown = json.loads(json.dumps(breakdown)) \
            if isinstance(breakdown, dict) else breakdown
    except (TypeError, ValueError):
        breakdown = story_cand.get("score_breakdown")
    v["market"] = new_market
    v["market_id"] = str(mid)
    v["specifier"] = specifier
    v["outcome"] = new_outcome
    v["odds"] = odds
    v["confidence"] = story_cand.get("confidence")
    # D-75 (F-283): the swapped pick's confidence basis rides with the
    # swap, so the evidence audit re-derives from the right number.
    if story_cand.get("conf_basis") is not None:
        v["conf_basis"] = story_cand.get("conf_basis")
    imp_pct = story_cand.get("implied_prob")
    v["implied_prob"] = round(imp_pct, 1) if imp_pct is not None else None
    v["raw_prob"] = story_cand.get("raw_prob")
    v["value_edge"] = value_edge
    v["raw_edge"] = story_cand.get("raw_edge")
    v["edge_basis"] = story_cand.get("edge_basis") or "implied"
    v["score_breakdown"] = breakdown
    v["combined_score"] = combined
    v["market_family"] = new_family
    v["family"] = new_family
    v["bookAs"] = {"market_name": new_market, "specifier": specifier,
                   "selection_desc": new_outcome, "market_id": str(mid)}
    v["flag_for_oddsportal"] = bool(
        value_edge is not None and abs(value_edge) > 10)
    v["in_low_variance_set"] = bool(story_cand.get("in_set"))
    # A pick change invalidates every probability field priced
    # from the old pick. Mirror the board gate swap clearing:
    # calibrated chance, push split, expected value, lower
    # bound, live de-vig and ranking stamps from the old pick
    # never stand beside the new pick. Candidate fields are
    # stamped below, and full coherence repair after the last
    # pick change recomputes them in one basis.
    for stale in (
            "raw_prob_unshrunk", "both_halves_shrunk_prob",
            "halves_shrunk_prob", "claimed_raw_edge_pts",
            "both_halves_rate", "both_halves_n_home",
            "both_halves_n_away", "both_halves_source",
            "p_win_h1", "p_win_h2", "p_win_match",
            "p_win_dc", "p_win_pct", "p_push", "p_push_pct",
            "p_lose_pct", "p_lose", "dc_basis",
            "ranking_edge", "family_haircut",
            "devig_pick_key", "devig_fallback",
            "devig_partition", "push_split_known",
            "push_split_source", "p_conditional_win_pct",
            "c_hat", "c_hat_value_prob",
            "confidence_calibrated", "ev_value",
            "ev_printed_pts", "negative_ev", "lb_chance",
            "lb_ev", "lower_bound_ev", "lb_basis", "lb_sd",
            "lb_shrink_weight", "lb_rank_score",
            "live_rank_score", "below_clean_floor",
            "clean_floor_penalty_pts",
            "signed_final_lottery_only",
            "signed_final_lottery_only_analysed_lb_ev",
            "signed_final_lottery_only_identity",
            "signed_final_lottery_only_lb_basis",
            "signed_final_lottery_only_p_push",
            "goat_coherence_confidence_pct",
            "goat_coherence_c_hat_pct", "goat_coherence_basis",
            "goat_coherence_raw_edge_pts",
            "goat_coherence_value_edge_pts",
            "goat_coherence_ev_pct",
            "goat_coherence_discount_pts",
            "goat_coherence_p_win_pct",
            "goat_coherence_p_push_pct",
            "goat_coherence_p_lose_pct",
            "confidence_source", "confidence_scale",
            "signed_confidence_basis"):
        v.pop(stale, None)
    v["p_fair_live"] = None
    v["edge_live_pts"] = None
    v["devig_method_live"] = None
    v["devig_stale_cleared"] = "pick changed at merge"
    candidate_win = _num(ref.get("ev_p_win"))
    if candidate_win is None:
        candidate_win = _num(story_cand.get("ev_p_win"))
    v["p_win"] = candidate_win if candidate_win is not None else (
        _p_win_for_pick(ref, model) if model else None)
    candidate_draw = _num(model.get("pd"))
    if candidate_draw is None:
        candidate_draw = _num(ref.get("ev_p_draw"))
    if candidate_draw is None:
        candidate_draw = _num(ref.get("p_draw"))
    v["p_draw"] = round(candidate_draw, 3) \
        if candidate_draw is not None else None
    if "p_win_h1" in ref:
        v["p_win_h1"] = ref["p_win_h1"]
        v["p_win_h2"] = ref["p_win_h2"]
        v["p_win_match"] = ref["p_win_match"]
    if new_family == "both_halves" and ref.get("bh_rate") is not None:
        # D-18: the measured rate rides on the verdict so the board can
        # print it with its sample size (build_report.py). The rate comes
        # from the batch candidate (ref), the same source as the WEH
        # triple above, the story leg own rate is the same number.
        v["both_halves_rate"] = ref["bh_rate"]
        v["both_halves_n_home"] = ref["bh_n_home"]
        v["both_halves_n_away"] = ref["bh_n_away"]
        v["both_halves_source"] = ref["bh_source"]
    push = _num(ref.get("p_push"))
    if push is None:
        push = _num(ref.get("ev_p_push"))
    if push is None:
        push = _num(story_cand.get("p_push"))
    if push is None and new_family == "draw_no_bet" \
            and candidate_draw is not None:
        push = candidate_draw
    if push is not None:
        # Candidate push may be a fraction or a percent. The
        # verdict convention is a fraction. A market that
        # cannot push reads zero at coherence repair.
        v["p_push"] = round(push / 100.0 if push > 1.0 else push, 4)
    else:
        try:
            import metric_definitions as _md
            if not _md.is_push_capable(v):
                v["p_push"] = 0.0
        except Exception:  # noqa: BLE001 push stays unrecorded
            pass
    # Stamp the candidate calibrated claim and its lower
    # bound now, so no old pick number stands beside the new
    # pick. Full coherence repair runs after the last pick
    # change, before audit live and Arbiter, where raw chance
    # and implied chance recompute the claim in one basis.
    # Story assignment edge fields above stay as recorded
    # until that repair, as the story record requires.
    confidence = _num(v.get("confidence"))
    if confidence is not None:
        v["c_hat"] = confidence
        v["confidence_calibrated"] = confidence
        push_pct = (v.get("p_push") or 0.0) * 100.0
        v["p_win_pct"] = confidence
        v["p_push_pct"] = round(push_pct, 4)
        v["p_lose_pct"] = round(
            max(0.0, 100.0 - confidence - push_pct), 4)
        v["ev_value"] = round(
            confidence * odds + push_pct - 100.0, 4)
        v["ev_printed_pts"] = round(v["ev_value"], 1)
        v["negative_ev"] = bool(v["ev_value"] < 0)
        try:
            import leg_parity as _lp
            scored = _lp.compute_lb(v, odds=odds)
        except Exception:  # noqa: BLE001 lower bound unproven
            scored = {}
        if scored:
            v.update(scored)
            v["lower_bound_ev"] = v["lb_ev"]
        else:
            for field in ("lb_chance", "lb_ev", "lower_bound_ev",
                          "lb_basis", "lb_sd",
                          "lb_shrink_weight", "lb_rank_score"):
                v[field] = None
    ef = v.get("evaluated_families")
    if isinstance(ef, dict):
        if old_family != new_family and isinstance(ef.get(old_family), dict):
            ef[old_family]["selected"] = False
            ef[old_family]["reason"] = "%s Deselected at merge by the story (Amendment A1)." % (
                ef[old_family].get("reason") or "")
        if isinstance(ef.get(new_family), dict):
            ef[new_family]["selected"] = True
            if combined is not None:
                ef[new_family]["combined_score"] = combined
            # Fix 9 interaction: the batch's reason for btts /
            # both_halves / goal_bounds / result_and_totals notes the
            # family's Under-direction lines as "banned by rule 17",
            # which _best_pick reads as "family has no eligible line"
            # — a merge PROBLEM on the swapped verdict. The selected
            # line is non-Under by construction (swap guard), so the
            # marker sentence is dropped and the rule-17 fact restated
            # (see _strip_rule17_ban_note); the rest stays verbatim.
            ef[new_family]["reason"] = "%s SELECTED at merge by the story (Amendment A1). The family's Under-direction lines remain excluded under rule 17; the selected %s %s line is non-Under-direction." % (
                _strip_rule17_ban_note(ef[new_family].get("reason") or ""),
                new_market, new_outcome)
        else:
            ef[new_family] = {"selected": True,
                              "reason": "SELECTED at merge by the story (Amendment A1). The family's Under-direction lines remain excluded under rule 17; the selected %s %s line is non-Under-direction." % (new_market, new_outcome),
                              "combined_score": combined}
    v["pick_changed_from"] = old_pick
    # F-351: rationale regenerated from the assigned market; the
    # pre-assignment text described the old pick and is preserved
    # for audit only, never printed as the pick rationale.
    if v.get("rationale"):
        v.setdefault("rationale_pre_assignment", v["rationale"])
    v["rationale"] = (
        "Assigned market: %s %s @ %.2f. Story selector assigns this "
        "market (C-plus: story binds; negative EV/value/confidence "
        "never block assignment)."
        % (new_market, new_outcome, odds))
    v["decision_reason"] = decision_reason
    return True


def _story_ineligible_why(story_cand):
    """One-line reason a story candidate fails the live pick gates
    (Phase 2 binding path): the 50% raw-probability floor (Phase 7
    flag OFF only — with GOAT_PHASE7_OBJECTIVE=ON the floor is
    gone), the Under-direction ban, or the OR-market "No"
    complement ban — the gates that exist today, in the order
    _dp_eligible applies them.
    """
    raw_prob = _num(story_cand.get("raw_prob"))
    floor_on = not (goat_scoring is not None
                    and goat_scoring.phase7_objective())
    if floor_on and raw_prob is not None and raw_prob < 50.0:
        return "raw_prob %.1f%% below the 50%% floor" % raw_prob
    if _is_under_candidate(story_cand.get("ref") or story_cand):
        return "Under-direction (rule 17)"
    return "OR-market \"No\" complement"


def _board_pick_is_under(v):
    """True when a merged verdict's PUBLISHED pick is Under-direction
    (Phase 8, F-301) — the verdict-level form of the F-250 rule.

    The check is _is_under_candidate on a candidate-shaped view of
    the verdict (family + market name + outcome), so it is the SAME
    rule the merge already applies to candidates — including the
    "Or Under" arm (any market whose name contains "Or Under" counts,
    whatever the family or outcome). It agrees with
    merge_main.is_under_direction on the same verdict by construction
    (same arms, same order): the merge gate is the backstop that fails
    the run when an Under pick survives here, so the two must never
    disagree about a pick."""
    return _is_under_candidate({
        "family": v.get("market_family"),
        "market_name": v.get("market"),
        "market": v.get("market"),
        "outcome": v.get("outcome")})


def _try_under_pivot(v, pick, model, event, flags_verdict,
                     decision_reason, final_story_flags, counts):
    """Swap an Under-direction published pick to decide_pick's pick
    (Phase 8, F-301). Returns True on a swap, False otherwise.

    The published pick was built by a batch driver and can be stale:
    the 9 Dec board shipped five "Or Under" picks the drivers had
    marked eligible, and the story application let four of them stand
    because no story market was gated — the "published pick stands"
    branches never asked whether the pick itself was Under-direction.
    Under the story-first flags that question is asked first, and an
    Under pick is pivoted to decide_pick's pick — the best non-Under
    gated (Phase 3) or max-EDGE (Phase 2) market, the same landing
    the F-250 replay produces. The AH landing stays where it lives:
    the drivers' NE28 pivot, which fires on the clean pick at batch
    time (on the 9 Dec evidence it fires for one of the five and
    lands on the fallback pool's best non-Under market because no AH
    line clears the bars — the merge does not re-run it).

    The swap re-uses _swap_pick, whose own _is_under_candidate guard
    re-verifies the replacement is non-Under — the pivot can never
    land on another Under pick. No coherence check runs here: the
    check's stand-still outcome (keep the engine pick) is forbidden
    for an Under pick, so there is nothing for it to protect; a
    disagreement with the story is recorded instead, via
    _record_engine_stands, so _resolve_story releases the leg. The
    verdict is marked pivoted with the original Under market named,
    so the merge gate's pivoted-without-original check passes.
    _swap_pick appends the "story pick binds" sentence under the
    Phase 2 flag; when the replacement is not the story pick that
    sentence is false, so it is stripped and the pivot is named
    instead."""
    if pick is None:
        return False
    eid = v.get("eventId")
    old_pick = "%s %s" % (v.get("market") or "",
                          v.get("outcome") or "")
    new_pick = "%s %s" % (pick.get("market") or "",
                          pick.get("outcome") or "")
    board_edge = _num(v.get("value_edge"))
    pick_edge = _num(pick.get("edge"))
    is_story_pick = _same_pick(
        pick.get("market"), pick.get("outcome"),
        flags_verdict.get("market"), flags_verdict.get("outcome"))
    reason = ("Under-direction published pick %s (rule 17 — Phase 8 "
              "under pivot): replaced with %s"
              % (old_pick, new_pick))
    if not _swap_pick(v, pick, model, event, reason, counts):
        return False
    new_family = v.get("market_family")
    v["pivoted"] = True
    v["original_under_market"] = old_pick
    v["pivot_record"] = {
        "original_under_market": old_pick,
        "pivot_target": new_pick,
        "pivot_target_family": new_family,
        "reason": reason,
        "source": "merge-time under pivot (Phase 8, F-301)"}
    if not is_story_pick:
        # _swap_pick appended the binding sentence under the Phase 2
        # flag; the story did not drive this swap, so the sentence is
        # false here — strip it (exact literal) and name the pivot.
        bind_sentence = (" Story selector assigns this market "
                         "(C-plus: story binds; negative "
                         "EV/value/confidence never block assignment).")
        rat = v.get("rationale") or ""
        if rat.endswith(bind_sentence):
            rat = rat[:-len(bind_sentence)]
        v["rationale"] = rat + (" Under-direction published pick "
                                "pivoted at merge (Phase 8, F-301).")
    applied, disagrees, abstains = _set_story_flags(
        v, flags_verdict, is_story_pick, final_story_flags, True, reason)
    if disagrees:
        _record_engine_stands(v, flags_verdict, pick, reason)
        counts["engine_stands"] = counts.get("engine_stands", 0) + 1
    elif abstains:
        counts["abstentions"] = counts.get("abstentions", 0) + 1
    else:
        v["story_pick"] = {
            "market": pick.get("market"),
            "outcome": pick.get("outcome"),
            "family": new_family}
    counts["swaps"] = counts.get("swaps", 0) + 1
    counts["under_pivots"] = counts.get("under_pivots", 0) + 1
    if is_story_pick:
        counts["story_first_binds"] = \
            counts.get("story_first_binds", 0) + 1
    counts.setdefault("swapped", []).append(
        {"eventId": eid, "from": old_pick, "to": new_pick,
         "story_edge": pick_edge, "board_edge": board_edge,
         "under_pivot": True})
    return True


def _apply_story_phase3(v, story_verdict, dp_list, model, event,
                        decision, final_story_flags, counts):
    """Apply the story to ONE merged verdict under the Phase 3 flag
    (GOAT_PHASE3_EDGE_GATE ON). The swap target is decide_pick's
    pick — already gated at calibrated edge > 0 and fallen through
    the story order — not the top-story candidate, and the Phase 2
    near-tie / binding branches do not run. Returns the same outcome
    strings as _apply_story_to_verdict. The fall-through audit
    (decision's story_fallthrough) is recorded on the verdict so the
    board shows what was tried and why each entry failed."""
    eid = v.get("eventId")
    pick = decision.get("pick")
    pre = decision.get("pre_story_pick") or {}
    if pre and not _same_pick(pre.get("market"), pre.get("outcome"),
                              v.get("market"), v.get("outcome")):
        counts["pre_mismatch"] = counts.get("pre_mismatch", 0) + 1
    if decision.get("story_candidate_found"):
        counts["story_candidate_found"] = \
            counts.get("story_candidate_found", 0) + 1
    else:
        counts["story_not_a_candidate"] = \
            counts.get("story_not_a_candidate", 0) + 1
    # The EFFECTIVE story: the entry that supplied the pick
    # (fall-through), so the flags and the resolution record agree
    # with the pick that ships — a fall-through pick is not a
    # disagreement with the story order that produced it.
    eff_verdict = story_verdict
    if decision.get("story_market_used") is not None:
        eff_verdict = dict(story_verdict)
        eff_verdict["market"] = decision["story_market_used"]["market"]
        eff_verdict["outcome"] = decision["story_market_used"]["outcome"]
    v["story_fallthrough"] = decision.get("story_fallthrough") or []
    # Phase 8 (F-301): the published pick is a batch-driver pick and
    # can be stale — the 9 Dec board shipped five "Or Under" picks
    # the drivers had marked eligible. The branches below let the
    # published pick stand when no story market is gated (or no gated
    # pick exists at all); they never asked whether the pick itself
    # was Under-direction. When it is, try the Under pivot to
    # decide_pick's pick first. The attempt runs only on the branches
    # where the normal path would not swap anyway (no pick, or no
    # gated story market): when a gated story market exists the swap
    # below handles it, so the pivot is never attempted twice. On a
    # failed pivot the code falls through to the existing branches,
    # which record engine_stands — and the merge gate (rule 17) then
    # fails the run rather than shipping the Under pick.
    if _board_pick_is_under(v) and (
            pick is None or not decision.get("story_candidate_found")):
        if _try_under_pivot(v, pick, model, event, eff_verdict,
                            decision.get("reason") or "",
                            final_story_flags, counts):
            return "swapped"
        counts["under_unreplaced"] = \
            counts.get("under_unreplaced", 0) + 1
    if pick is None:
        # F-339: decide_pick returned no pick (story gate F-331 or no
        # gated pool). The published driver pick must NOT stand: that
        # shipped non-story / Under picks the board gate then had to
        # veto downstream (phase8 replay, 12 Dec suite). Convert to
        # honest NO_BET here, original preserved for audit.
        reason = (decision.get("reason")
                  or "no assignable non-Under market priced")
        _a, disagrees, abstains = _set_story_flags(
            v, eff_verdict, False, final_story_flags, False, reason)
        v["gated_original_pick"] = {
            "market": v.get("market"), "outcome": v.get("outcome"),
            "odds": v.get("odds"), "confidence": v.get("confidence"),
            "value_edge": v.get("value_edge")}
        code = decision.get("no_bet_reason_code") or "no_markets"
        v["verdict"] = "NO_BET"
        v["market"] = None
        v["market_family"] = None
        v["market_id"] = None
        v["outcome"] = None
        v["odds"] = None
        v["specifier"] = ""
        v["combined_score"] = None
        v["score_breakdown"] = None
        v["confidence"] = None
        v["pivoted"] = False
        v["no_bet_reason_code"] = code
        v["no_bet_reason"] = reason
        v["story_resolution_reason"] = reason
        v["rationale"] = reason
        efs = v.get("evaluated_families")
        if isinstance(efs, dict):
            for fam in efs.values():
                if isinstance(fam, dict) and fam.get("selected"):
                    fam["selected"] = False
        counts["story_gate_no_bet"] = counts.get("story_gate_no_bet", 0) + 1
        counts["story_ineligible"] = counts.get("story_ineligible", 0) + 1
        return "story_ineligible"
    if _same_pick(pick.get("market"), pick.get("outcome"),
                  v.get("market"), v.get("outcome")):
        if not decision.get("story_candidate_found"):
            # F-351: the story market is not priced (or pivoted as
            # Under-direction) and the assigned fallback happens to
            # be the published pick. That is a labelled
            # story-unaligned assignment, never an agreement:
            # candidate_found stays False and the disagreement is
            # recorded truthfully.
            reason = (decision.get("reason")
                      or "story market not priced; assigned market "
                         "labelled story-unaligned (C-plus)")
            _set_story_flags(v, eff_verdict, False,
                             final_story_flags, False, reason)
            _record_engine_stands(v, eff_verdict, pick, reason,
                                  original_verdict=story_verdict)
            counts["story_not_priced_assigned"] = \
                counts.get("story_not_priced_assigned", 0) + 1
            counts["engine_stands"] = \
                counts.get("engine_stands", 0) + 1
            return "not_a_candidate"
        # Agreement: the board already carries the story pick.
        _a, _d, abstains = _set_story_flags(
            v, eff_verdict, False, final_story_flags, True,
            "story market %s %s is already the published pick; no change"
            % (eff_verdict.get("market"), eff_verdict.get("outcome")))
        counts["story_agrees_with_board"] = \
            counts.get("story_agrees_with_board", 0) + 1
        if abstains:
            counts["abstentions"] = counts.get("abstentions", 0) + 1
        return "agrees"
    if not decision.get("story_candidate_found"):
        counts["story_not_priced_assigned"] = counts.get("story_not_priced_assigned", 0) + 1
    # The gated story pick differs from the board pick: the story
    # binds (the pick came from the gated pool, so no further
    # eligibility check is needed — decide_pick already gated it).
    # The coherence check and the _swap_pick guards still apply —
    # they are live gates, not the cap.
    board_edge = _num(v.get("value_edge"))
    pick_edge = _num(pick.get("edge"))
    reason = ("story-first (Phase 3): %s" % decision.get("reason")) \
        if decision.get("reason") else \
        ("story-first (Phase 3): story market %s %s binds"
         % (pick.get("market"), pick.get("outcome")))
    _coh = _cc.check_views([
        ("engine", v.get("market"), v.get("outcome"),
         v.get("specifier") or ""),
        ("story", pick.get("market"), pick.get("outcome"),
         pick.get("specifier") or "")])
    if _coh:
        counts.setdefault("coherence_violations", []).append(
            {"eventId": eid,
             "engine": "%s %s" % (v.get("market") or "",
                                  v.get("outcome") or ""),
             "story": "%s %s" % (pick.get("market") or "",
                                 pick.get("outcome") or "")})
        reason = reason + "; coherence label: disjoint scoreline views (story assignment wins, C-plus)"
        counts["coherence_labelled"] = counts.get("coherence_labelled", 0) + 1
    fell_through = not _same_pick(
        pick.get("market"), pick.get("outcome"),
        story_verdict.get("market"), story_verdict.get("outcome"))
    old_pick = "%s %s" % (v.get("market") or "",
                          v.get("outcome") or "")
    _was_under = _board_pick_is_under(v)
    if _swap_pick(v, pick, model, event, reason, counts):
        if _was_under:
            # Rule 17 recording: a published Under-direction pick
            # replaced by the story bind is a pivot, exactly as on
            # the _try_under_pivot path -- pivoted/original/count
            # must not vanish because the story candidate was found
            # (9 Dec five: all five bind, under_pivots read None).
            v["pivoted"] = True
            v["original_under_market"] = old_pick
            v["pivot_record"] = {
                "original_under_market": old_pick,
                "pivot_target": "%s %s" % (pick.get("market") or "",
                                           pick.get("outcome") or ""),
                "pivot_target_family": v.get("market_family"),
                "reason": reason,
                "source": "merge-time story bind over Under pick"}
            counts["under_pivots"] = counts.get("under_pivots", 0) + 1
        _found = bool(decision.get("story_candidate_found"))
        _set_story_flags(v, eff_verdict, _found,
                         final_story_flags, _found, reason)
        # F-338: story_pick stays the ORIGINAL story selection
        # (truthful record; a CORNERS pick that fell through must not
        # be rewritten as the fall-through market). The shipped
        # fall-through entry rides as story_market_used; _resolve_story
        # and story_gate's aligned-fallthrough check use it. F-351:
        # a fallback (story-unaligned) assignment records NO
        # story_market_used — the shipped market is not a story
        # market — and the disagreement stands as engine_stands.
        if _found:
            v["story_market_used"] = {
                "market": pick.get("market"),
                "outcome": pick.get("outcome"),
                "family": pick.get("family") or _infer_family(
                    pick.get("market") or "", pick.get("outcome") or "")}
        else:
            v.pop("story_market_used", None)
            _record_engine_stands(v, eff_verdict, pick, reason,
                                  original_verdict=story_verdict)
            counts["engine_stands"] = \
                counts.get("engine_stands", 0) + 1
        if not (v.get("story_pick") or {}).get("market"):
            v["story_pick"] = {
                "market": story_verdict.get("market"),
                "outcome": story_verdict.get("outcome"),
                "family": _infer_family(
                    story_verdict.get("market") or "",
                    story_verdict.get("outcome") or ""),
                "story": story_verdict.get("story")}
        counts["swaps"] = counts.get("swaps", 0) + 1
        if _found:
            counts["story_first_binds"] = \
                counts.get("story_first_binds", 0) + 1
        if _found and fell_through:
            counts["phase3_fallthrough_swaps"] = \
                counts.get("phase3_fallthrough_swaps", 0) + 1
        counts.setdefault("swapped", []).append(
            {"eventId": eid,
             "from": old_pick,
             "to": "%s %s" % (pick.get("market") or "",
                             pick.get("outcome") or ""),
             "story_edge": pick_edge,
             "board_edge": board_edge,
             "under_pivot": _was_under,
             "fell_through": fell_through})
        return "swapped"
    # A swap guard blocked it: the published pick stands, recorded
    # as engine_stands.
    reason = ("story-first (Phase 3): assigned market %s %s cannot "
              "swap in (bookability guard: market id / specifier / "
              "odds / implied); published pick stands"
              % (pick.get("market"), pick.get("outcome")))
    _a, disagrees, abstains = _set_story_flags(
        v, eff_verdict, False, final_story_flags,
        bool(decision.get("story_candidate_found")), reason)
    if disagrees:
        _record_engine_stands(v, eff_verdict, pick, reason,
                                      original_verdict=story_verdict)
        counts["engine_stands"] = counts.get("engine_stands", 0) + 1
    elif abstains:
        counts["abstentions"] = counts.get("abstentions", 0) + 1
    return "swap_blocked"


def _apply_story_to_verdict(v, story_verdict, dp_list, model, event,
                            decide_pick, final_story_flags, counts):
    """Apply the story to ONE merged verdict in place. Returns the
    outcome string for the counts: "swapped" | "agrees" |
    "too_far" | "not_a_candidate" | "g2_blocked" | "swap_blocked" |
    "story_ineligible" (Phase 2: the story candidate exists but fails
    a live pick gate, so the published pick stands).
    """
    eid = v.get("eventId")
    # Six restored families vote on board candidates too (owner
    # order, 21 December 2026), so confidence and slip ranking see
    # the same decision the selector saw.
    try:
        import decision_sources as _decision_sources
        _context = (event or {}).get("restored_endpoint_context")
        _votes = _decision_sources.votes_from_context(_context)
        if _votes:
            v["decision_source_contributions"] = (
                _decision_sources.apply_votes_to_candidates(
                    dp_list, _votes))
    except Exception as _decision_error:
        v["decision_source_error"] = str(_decision_error)
    decision = decide_pick(dp_list, story_verdict)
    if True:  # C-plus: story-binds always
        # Phase 3 (10 Dec 2026): the swap target is decide_pick's
        # pick (gated at calibrated edge > 0, fallen through the
        # story order), not the top-story candidate; the Phase 2
        # branches below do not run. The calibrated-edge gate the
        # section comment above said would land "in a later phase"
        # IS this phase.
        return _apply_story_phase3(v, story_verdict, dp_list, model,
                                   event, decision, final_story_flags,
                                   counts)
    story_cand = None
    for c in dp_list:
        if _story_matches(c, story_verdict):
            story_cand = c
            break
    found = story_cand is not None
    if found:
        counts["story_candidate_found"] = \
            counts.get("story_candidate_found", 0) + 1
    else:
        counts["story_not_a_candidate"] = \
            counts.get("story_not_a_candidate", 0) + 1
    pre = decision.get("pre_story_pick") or {}
    if pre and not _same_pick(pre.get("market"), pre.get("outcome"),
                              v.get("market"), v.get("outcome")):
        counts["pre_mismatch"] = counts.get("pre_mismatch", 0) + 1
    board_is_story = found and _same_pick(
        story_cand.get("market"), story_cand.get("outcome"),
        v.get("market"), v.get("outcome"))
    # Phase 8 (F-301): under the Phase 2 flag an Under-direction
    # published pick must never stand — same hole as the Phase 3
    # path (the 9 Dec board shipped five "Or Under" picks the
    # drivers had marked eligible, and the "stands" branches below
    # never asked whether the pick itself was Under-direction).
    # Try the Under pivot to decide_pick's pick first; the binding
    # branch below only runs when the story candidate is eligible,
    # and the flag-OFF branches are untouched (flag OFF = the old
    # path, byte-identical). On a failed pivot the code falls through
    # to the existing branches, which record engine_stands — and the
    # merge gate (rule 17) then fails the run rather than shipping
    # the Under pick. (Narrow wart, documented: if the pivot was
    # guard-blocked on the story candidate itself, the binding branch
    # below re-attempts the same swap and counts the block a second
    # time. The pick is unchanged; only the diagnostic counter
    # double-counts.)
    if (os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower()
            in ("1", "true", "yes")) and _board_pick_is_under(v):
        if _try_under_pivot(v, decision.get("pick"), model, event,
                            story_verdict,
                            decision.get("reason") or "",
                            final_story_flags, counts):
            return "swapped"
        counts["under_unreplaced"] = \
            counts.get("under_unreplaced", 0) + 1
    if not found:
        # The story market is not an eligible candidate: the
        # max-EDGE pick stands, recorded as engine_stands (unless
        # the story abstains on a corners pick).
        _a, disagrees, abstains = _set_story_flags(
            v, story_verdict, False, final_story_flags, False,
            decision.get("reason") or "")
        if disagrees:
            _record_engine_stands(v, story_verdict, None,
                                  decision.get("reason") or "")
            counts["engine_stands"] = counts.get("engine_stands", 0) + 1
        elif abstains:
            counts["abstentions"] = counts.get("abstentions", 0) + 1
        return "not_a_candidate"
    if board_is_story:
        # Agreement: the board already carries the story market.
        # applied=False by design; no swap, no resolution needed
        # (unless the story abstains on a corners pick).
        _a, _d, abstains = _set_story_flags(
            v, story_verdict, False, final_story_flags, True,
            "story market %s %s is already the published pick; no change"
            % (story_verdict.get("market"), story_verdict.get("outcome")))
        counts["story_agrees_with_board"] = \
            counts.get("story_agrees_with_board", 0) + 1
        if abstains:
            counts["abstentions"] = counts.get("abstentions", 0) + 1
        return "agrees"
    story_first = os.environ.get(
        "GOAT_PHASE2_STORY_FIRST", "").strip().lower() in (
            "1", "true", "yes")
    if story_first and found and not board_is_story:
        # Phase 2 (story-first): the story pick BINDS. The 5-point
        # cap is gone at this site, so neither decide_pick's G1
        # near-tie test nor the G2 board-pick guard below applies —
        # this branch runs before both. The story candidate wins
        # whenever it is an eligible candidate under the live gates
        # (raw_prob >= 50% with the Phase 7 flag OFF — floor-free
        # with it ON — non-Under-direction, not an OR-market
        # "No" — the eligibility normalise_candidates recomputed
        # uniformly). This branch runs only while the Phase 3 flag
        # is OFF (the dispatch above routes flag-ON runs to
        # _apply_story_phase3): a story pick further than 5 points
        # behind the max-EDGE line still binds when eligible; the
        # calibrated-edge gate is Phase 3. The coherence check and
        # the _swap_pick guards still apply (live gates, not the cap).
        board_edge = _num(v.get("value_edge"))
        story_edge = _num(story_cand.get("edge"))
        if story_cand.get("eligible"):
            reason = ("story-first (Phase 2): story pick %s %s binds; "
                      "replaces max-EDGE pick %s %s (edge %+.1f vs "
                      "%+.1f)"
                      % (story_verdict.get("market"),
                         story_verdict.get("outcome"),
                         pre.get("market"), pre.get("outcome"),
                         _num(story_cand.get("edge")) or 0.0,
                         _num(pre.get("edge")) or 0.0))
            _coh = _cc.check_views([
                ("engine", v.get("market"), v.get("outcome"),
                 v.get("specifier") or ""),
                ("story", story_cand.get("market"),
                 story_cand.get("outcome"),
                 story_cand.get("specifier") or "")])
            if _coh:
                counts.setdefault("coherence_violations", []).append(
                    {"eventId": eid,
                     "engine": "%s %s" % (v.get("market") or "",
                                          v.get("outcome") or ""),
                     "story": "%s %s" % (story_cand.get("market") or "",
                                         story_cand.get("outcome") or "")})
                reason = ("coherence: engine pick %s %s and story pick "
                          "%s %s are disjoint scoreline views; published "
                          "pick stands"
                          % (v.get("market"), v.get("outcome"),
                             story_cand.get("market"),
                             story_cand.get("outcome")))
                _a, disagrees, abstains = _set_story_flags(
                    v, story_verdict, False, final_story_flags, True,
                    reason)
                if disagrees:
                    _record_engine_stands(v, story_verdict, story_cand,
                                          reason)
                    counts["engine_stands"] = \
                        counts.get("engine_stands", 0) + 1
                elif abstains:
                    counts["abstentions"] = counts.get("abstentions", 0) + 1
                return "swap_blocked"
            old_pick = "%s %s" % (v.get("market") or "",
                                  v.get("outcome") or "")
            if _swap_pick(v, story_cand, model, event, reason, counts):
                _set_story_flags(v, story_verdict, True,
                                 final_story_flags, True, reason)
                counts["swaps"] = counts.get("swaps", 0) + 1
                counts["story_first_binds"] = \
                    counts.get("story_first_binds", 0) + 1
                counts.setdefault("swapped", []).append(
                    {"eventId": eid,
                     "from": old_pick,
                     "to": "%s %s" % (story_cand.get("market") or "",
                                      story_cand.get("outcome") or ""),
                     "story_edge": story_edge,
                     "board_edge": board_edge})
                return "swapped"
            # A swap guard blocked it: the published pick stands,
            # recorded as engine_stands.
            reason = ("story-first (Phase 2): story pick %s %s binds "
                      "but a swap guard blocks it; published pick stands"
                      % (story_verdict.get("market"),
                         story_verdict.get("outcome")))
            _a, disagrees, abstains = _set_story_flags(
                v, story_verdict, False, final_story_flags, True, reason)
            if disagrees:
                _record_engine_stands(v, story_verdict, story_cand, reason)
                counts["engine_stands"] = \
                    counts.get("engine_stands", 0) + 1
            elif abstains:
                counts["abstentions"] = counts.get("abstentions", 0) + 1
            return "swap_blocked"
        # Story candidate exists but is not pick-eligible under the
        # live gates: the published pick stands, recorded as
        # engine_stands (never a bind to an Under-direction line,
        # or — with the Phase 7 flag OFF — a sub-50% line).
        reason = ("story-first (Phase 2): story market %s %s is not "
                  "pick-eligible under the live gates (%s); published "
                  "pick stands"
                  % (story_verdict.get("market"),
                     story_verdict.get("outcome"),
                     _story_ineligible_why(story_cand)))
        _a, disagrees, abstains = _set_story_flags(
            v, story_verdict, False, final_story_flags, True, reason)
        if disagrees:
            _record_engine_stands(v, story_verdict, story_cand, reason)
            counts["engine_stands"] = counts.get("engine_stands", 0) + 1
        elif abstains:
            counts["abstentions"] = counts.get("abstentions", 0) + 1
        counts["story_ineligible"] = counts.get("story_ineligible", 0) + 1
        return "story_ineligible"
    if decision.get("story_applied"):
        # G1 passed (story within 5 pts of decide_pick's pre, and
        # story != pre). G2: the story edge must also be within 5
        # pts of the PUBLISHED pick's value_edge — G1 alone compares
        # against a pick that may not be on the board (batches 1-3
        # drift; pivoted verdicts).
        board_edge = _num(v.get("value_edge"))
        story_edge = _num(story_cand.get("edge"))
        if board_edge is not None and story_edge is not None \
                and story_edge >= board_edge - STORY_NEAR_TIE_PTS:
            # F9: coherence check — the engine pick and the story
            # pick must not be disjoint full-time scoreline views
            # (e.g. Over 2.5 vs a 0-0 view). On a violation the
            # merge surfaces it and keeps the engine pick; the
            # swap does NOT apply. The grid check (check_fixture)
            # is OWED until F6 lands (no rho table on main) —
            # see DECISIONS §54; do not wire it with an invented
            # rho.
            _coh = _cc.check_views([
                ("engine", v.get("market"), v.get("outcome"),
                 v.get("specifier") or ""),
                ("story", story_cand.get("market"),
                 story_cand.get("outcome"),
                 story_cand.get("specifier") or "")])
            if _coh:
                counts.setdefault("coherence_violations", []).append(
                    {"eventId": eid,
                     "engine": "%s %s" % (v.get("market") or "",
                                          v.get("outcome") or ""),
                     "story": "%s %s" % (story_cand.get("market") or "",
                                         story_cand.get("outcome") or "")})
                reason = ("coherence: engine pick %s %s and story pick "
                          "%s %s are disjoint scoreline views; published "
                          "pick stands"
                          % (v.get("market"), v.get("outcome"),
                             story_cand.get("market"),
                             story_cand.get("outcome")))
                _a, disagrees, abstains = _set_story_flags(
                    v, story_verdict, False, final_story_flags, True,
                    reason)
                if disagrees:
                    _record_engine_stands(v, story_verdict, story_cand,
                                          reason)
                    counts["engine_stands"] = \
                        counts.get("engine_stands", 0) + 1
                elif abstains:
                    counts["abstentions"] = counts.get("abstentions", 0) + 1
                return "swap_blocked"
            old_pick = "%s %s" % (v.get("market") or "",
                                  v.get("outcome") or "")
            if _swap_pick(v, story_cand, model, event,
                          decision.get("reason") or "", counts):
                _set_story_flags(v, story_verdict, True,
                                 final_story_flags, True,
                                 decision.get("reason") or "")
                counts["swaps"] = counts.get("swaps", 0) + 1
                counts.setdefault("swapped", []).append(
                    {"eventId": eid,
                     "from": old_pick,
                     "to": "%s %s" % (story_cand.get("market") or "",
                                      story_cand.get("outcome") or ""),
                     "story_edge": story_edge,
                     "board_edge": board_edge})
                return "swapped"
            # A swap guard blocked it: the published pick stands,
            # recorded as engine_stands.
            reason = ("story market %s %s within %.1f pts of max-EDGE "
                      "but blocked by a swap guard; published pick stands"
                      % (story_verdict.get("market"),
                         story_verdict.get("outcome"),
                         STORY_NEAR_TIE_PTS))
            _a, disagrees, abstains = _set_story_flags(
                v, story_verdict, False, final_story_flags, True, reason)
            if disagrees:
                _record_engine_stands(v, story_verdict, story_cand, reason)
                counts["engine_stands"] = \
                    counts.get("engine_stands", 0) + 1
            elif abstains:
                counts["abstentions"] = counts.get("abstentions", 0) + 1
            return "swap_blocked"
        reason = ("story market %s %s within %.1f pts of max-EDGE "
                  "(edge %+.1f vs %+.1f) but %.1f pts below the published "
                  "pick (edge %+.1f); published pick stands"
                  % (story_verdict.get("market"),
                     story_verdict.get("outcome"), STORY_NEAR_TIE_PTS,
                     story_edge if story_edge is not None else 0.0,
                     _num(decision.get("pre_story_edge")) or 0.0,
                     (board_edge - story_edge)
                     if board_edge is not None
                     and story_edge is not None else 0.0,
                     board_edge if board_edge is not None else 0.0))
        _a, disagrees, abstains = _set_story_flags(
            v, story_verdict, False, final_story_flags, True, reason)
        if disagrees:
            _record_engine_stands(v, story_verdict, story_cand, reason)
            counts["engine_stands"] = counts.get("engine_stands", 0) + 1
        elif abstains:
            counts["abstentions"] = counts.get("abstentions", 0) + 1
        counts["g2_blocked"] = counts.get("g2_blocked", 0) + 1
        return "g2_blocked"
    # Story candidate exists but is too far behind on value: the
    # max-EDGE pick stands, recorded as engine_stands (unless the
    # story abstains on a corners pick).
    _a, disagrees, abstains = _set_story_flags(
        v, story_verdict, False, final_story_flags, True,
        decision.get("reason") or "")
    if disagrees:
        _record_engine_stands(v, story_verdict, story_cand,
                              decision.get("reason") or "")
        counts["engine_stands"] = counts.get("engine_stands", 0) + 1
    elif abstains:
        counts["abstentions"] = counts.get("abstentions", 0) + 1
    counts["story_too_far"] = counts.get("story_too_far", 0) + 1
    return "too_far"


# ---------------------------------------------------------------- D-42
# Non-senior / no-story exclusion (Peter, 10 Dec 2026, decided by
# delegation: "rich or average stats data" = Data score >= 40, because
# existing code already uses Data < 40 for thin-data — see
# analyse_batch1.py `thin = data < 40` and the verdicts' thin_data
# flag, which agrees with score_breakdown["data"] < 40 on every
# recorded verdict).
#
# Rule: a fixture that is non-senior (youth, women, reserve) or has no
# story is excluded (No bet) UNLESS its Data score is >= 40.
#
# Non-senior here is the D-17 classification — the same marker rules as
# story_selector.classify_fixture (canonical) and
# slip_builder.classify_nonsenior (mirror), NOT the verdict's `level`
# field: level_of only detects Women/U21/U23, so it misses development
# competitions such as U19 Premier League, Premier League 2, EFL
# Trophy and Premier League Cup (6 fixtures on the 9 Dec board carry
# level "Senior" but classify as development). A mirror is used, not
# an import, because this module is stdlib-only and must not depend on
# the slip/story modules; tests/test_d42_non_senior_exclusion.py pins
# the mirror in agreement with slip_builder.classify_nonsenior on a
# shared fixture table (the test_nonsenior_slip.py precedent).
#
# This is an explicit exception to rule 21 (every fixture gets a
# market): the excluded fixture gets a structured No-bet reason code
# (d42_non_senior / d42_no_story) instead of a market. The codes are
# registered in merge_main.PERMITTED_NB_CODES and
# validate_board.NO_BET_CODES, like Phase 3's no_positive_edge.
#
# Placement: the gate runs in merge_main.py, after
# apply_story_at_merge (the story binding settles the final pick
# first) and before the REQUIRED-field loop (so the converted No-bet
# verdicts are validated as No-bets, not as selections) and before the
# early verdicts are appended (already-booked overnight verdicts are
# never touched). The early driver (build_early_analysis.py) is NOT
# gated here: at 22:00 the story has not run yet, so the no-story arm
# cannot be evaluated there, and its NO_BET plumbing
# (early_no_bets.json) carries a single whole-list code, not
# per-fixture codes. Gating the early pass is a follow-up, not this
# change.
#
# Fail-open rules: the flag defaults OFF (flag OFF changes nothing);
# a verdict with no usable Data score is never excluded (Data unknown
# fails open here, unlike the slip routing's fail-closed); when the
# story file is unavailable, has_story defaults True so the no-story
# arm cannot fire on a pipeline outage.

D42_DATA_THRESHOLD = 40
D42_NON_SENIOR_CODE = "d42_non_senior"
D42_NO_STORY_CODE = "d42_no_story"
D42_FLAG_ENV = "GOAT_D42_NON_SENIOR_EXCLUSION"

_D42_WOMEN_MARKERS = ("women", "wom", "female", "ladies")
_D42_WOMEN_INTL_MARKERS = (
    "international", "world cup", "euro", "euros", "nations",
    "olympic", "friendly", "championship", "qualif")
_D42_DEV_MARKERS = (
    "u21", "u23", "u19", "u20", "u18", "u17", "u16", "u15",
    "reserve", "reserves", "youth", "academy", "junior", "juvenil",
    "development", "premier league 2",
    "efl trophy")


def d42_exclusion_on():
    """D-42 hard gate (15 Dec 2026 audit Phase 1): always on.

    The env flag can no longer disable it. Scope is the standing
    exception only: a non-senior fixture with thin data (Data < 40)
    gets no market. Senior fixtures, rich/average non-senior
    fixtures, and senior no-story fixtures stay analysed."""
    return True


def d42_classify(v):
    """Non-senior class of one verdict's fixture, mirroring
    story_selector.classify_fixture / slip_builder.classify_nonsenior:
    "senior" | "development" | "women_senior" | "women_club".
    Returns (class, reason)."""
    league = v.get("league") or ""
    home = v.get("home") or ""
    away = v.get("away") or ""
    low_league = league.lower()
    text = low_league + " " + home.lower() + " " + away.lower()
    if any(k in low_league for k in _D42_WOMEN_MARKERS):
        intl = any(k in low_league for k in _D42_WOMEN_INTL_MARKERS)
        return ("women_senior" if intl else "women_club",
                "women's %s competition"
                % ("senior international" if intl else "club"))
    if any(re.search(r"\b" + re.escape(m) + r"\b", text)
           for m in _D42_DEV_MARKERS):
        return ("development",
                "development/reserve/youth marker in competition "
                "or team name")
    # An explicit non-senior level marker is honoured after the
    # name checks and before the senior return, so a senior
    # sounding competition name can never override it.
    level = str(v.get("level") or "").strip().lower()
    if level and level != "senior":
        if any(k in level for k in ("women", "wom", "female", "ladies")):
            intl = "international" in level or any(
                k in low_league for k in _D42_WOMEN_INTL_MARKERS)
            return ("women_senior" if intl else "women_club",
                    "explicit non-senior level marker: %s" % level)
        return ("development",
                "explicit non-senior level marker: %s" % level)
    return "senior", "senior competition"


def d42_data_score(v):
    """Data score 0-100 for one verdict: score_breakdown["data"] when
    present, else None. The thin_data flag is NOT a score — see
    d42_is_thin for the fallback."""
    # Published score is the board's Data truth (story score);
    # score_breakdown is its mirror, story_data_100 its source.
    for d in (v.get("data_score_published"),
              (v.get("score_breakdown") or {}).get("data"),
              v.get("story_data_100")):
        if isinstance(d, (int, float)) and not isinstance(d, bool):
            return d
    return None


def d42_is_thin(v):
    """True when the fixture's Data score is below the D-42 threshold
    (Data < 40). Prefers the numeric score; falls back to the recorded
    thin_data flag (which agrees with data < 40 on every recorded
    verdict). Data unknown -> False (fail-open: never exclude)."""
    d = d42_data_score(v)
    if d is not None:
        return d < D42_DATA_THRESHOLD
    if v.get("thin_data") is True:
        return True
    return False


def d42_exclusion_code(v, has_story=True):
    """D-42 no-bet reason code for verdict v, or None when the fixture
    keeps its selection. has_story: True when a story verdict exists
    for the eventId (False = no story). When the story file is
    unavailable the caller passes True (fail-open)."""
    if not d42_exclusion_on():
        return None
    if v.get("verdict") != "SELECTION":
        return None
    if not d42_is_thin(v):
        return None
    cls, _why = d42_classify(v)
    if cls != "senior":
        return D42_NON_SENIOR_CODE
    # Senior thin / no-story: analysed and labelled, never excluded
    # (every-fixture doctrine; D-42 hard arm is non-senior only).
    return None


def apply_d42_exclusion(v, code):
    """Convert a SELECTION verdict to the NO_BET shape the batch
    drivers emit (analyse_batch1.py NO_BET verdicts): pick fields
    nulled, evaluated_families kept with no family selected, Data and
    level kept for audit. Records the structured reason code and a
    rationale naming the rule, the class/level and the Data score.
    Returns the code. The verdict is mutated in place.

    Pick-derived audit fields are dropped, not kept stale: the
    best-pick check (best_alternative, best_pick_flag), the merge
    flagging (flag_for_review, flag_reasons) and the story resolution
    label (story_resolution) are all set by normalise_verdict on
    SELECTIONs only, so a NO_BET that went through the merge normally
    never carries them. The story-application fields (story_applied,
    story_disagrees, pick_changed_from, decision_reason, story_pick,
    story_resolution_reason) are kept: they record what the story did
    to the pick before the exclusion, and the merge report's D-42
    correction records the exclusion itself.
    """
    data = d42_data_score(v)
    cls, why = d42_classify(v)
    level = v.get("level") or "Senior"
    data_txt = ("%.0f" % data) if data is not None else "unknown"
    if code == D42_NON_SENIOR_CODE:
        text = ("D-42: no selection — %s fixture (%s; level %s) with "
                "thin stats data (Data %s < 40); non-senior fixtures "
                "are excluded unless Data >= 40."
                % (cls, why, level, data_txt))
    else:
        text = ("D-42: no selection — no story for this fixture with "
                "thin stats data (Data %s < 40; level %s); fixtures "
                "with no story are excluded unless Data >= 40."
                % (data_txt, level))
    v["verdict"] = "NO_BET"
    v["market"] = None
    v["market_family"] = None
    v["market_id"] = None
    v["outcome"] = None
    v["odds"] = None
    v["specifier"] = ""
    v["combined_score"] = None
    v["score_breakdown"] = None
    v["flag_for_oddsportal"] = False
    v["pivoted"] = False
    v["original_under_market"] = None
    v["no_bet_reason_code"] = code
    v["no_bet_reason"] = text
    v["rationale"] = text
    # Pick-derived audit fields (normalise_verdict sets these on
    # SELECTIONs only): a NO_BET must not carry the void pick's.
    for _k in ("best_alternative", "best_pick_flag", "flag_for_review",
               "flag_reasons", "story_resolution"):
        v.pop(_k, None)
    efs = v.get("evaluated_families")
    if isinstance(efs, dict):
        for fam in efs.values():
            if isinstance(fam, dict) and fam.get("selected"):
                fam["selected"] = False
    return code


def _append_data_citations(v, story_verdict):
    """Audit 14 Dec 2026 (dead-data wiring): the story selector's
    data citations (Elo blend weight/basis or why not blended,
    livescore form/position/referee, previews found/cited, weather
    with its real retrieved_at at zero weight) reach the printed
    rationale. Idempotent -- a citation already in the rationale is
    not repeated. Wiring fields ride on the verdict for audit."""
    cites = [c for c in (story_verdict.get("data_citations") or [])
             if isinstance(c, str) and c]
    if cites:
        v["data_citations"] = cites
        rat = v.get("rationale") or ""
        fresh = [c for c in cites if c not in rat]
        if fresh:
            v["rationale"] = (rat.rstrip() + " " if rat.strip()
                              else "") + " ".join(fresh)
    for key in ("elo_w", "elo_w_basis", "previews_found",
                "preview_status", "preview_note",
                "livescore_form_present"):
        if story_verdict.get(key) is not None:
            v[key] = story_verdict[key]


def apply_story_at_merge(verdicts, story_by_eid, candidates_by_batch,
                         events_by_id=None, decide_pick=None,
                         final_story_flags=None, story_status="ok"):
    """Apply the story at merge time (Option A) over a merged board.

    verdicts is mutated in place. story_by_eid maps eventId -> the A1
    handoff dict (see load_story_verdicts). candidates_by_batch maps
    batch number (1-6) -> {eventId: candidates record} (see
    load_batch_candidates / normalise_candidates). events_by_id maps
    eventId -> the sweep event (for market-id lookup on a swap; None
    disables the lookup — a swap then needs the candidate's own id).
    decide_pick / final_story_flags are the injected goat_scoring
    functions (see the section header — never imported here).

    Skips, in order: non-SELECTION verdicts, early-pass verdicts
    (already booked overnight — the merge must not change them),
    fixtures with no story verdict, fixtures with no persisted
    candidates. A missing story file (story_status != "ok") or
    missing decide_pick is a counted no-op, never a failure.

    Returns a report dict {status, counts, swapped, ...} where
    counts carries every gate (the diagnostic's gate table is the
    template) and "swapped" lists each swap for the landing record.
    "story_first" records whether the binding Phase 2 rule ran
    (GOAT_PHASE2_STORY_FIRST); under it, "swaps" are binding
    re-picks (counted again as "story_first_binds") and the
    near-tie outcomes "story_too_far" / "g2_blocked" cannot occur
    (an ineligible story candidate is "story_ineligible" instead).
    """
    counts = {"verdicts": len(verdicts), "selections": 0,
              "skipped_no_bet": 0, "skipped_early": 0,
              "no_story_verdict": 0, "no_candidates": 0,
              "story_candidate_found": 0, "story_not_a_candidate": 0,
              "story_agrees_with_board": 0, "story_too_far": 0,
              "g2_blocked": 0, "swaps": 0, "pre_mismatch": 0,
              "engine_stands": 0, "abstentions": 0, "swapped": [],
              "coherence_violations": [], "story_first_binds": 0,
              "story_ineligible": 0, "phase3_fallthrough_swaps": 0}
    report = {"status": "ok", "story_status": story_status,
              "story_first": os.environ.get(
                  "GOAT_PHASE2_STORY_FIRST", "").strip().lower() in (
                      "1", "true", "yes"),
              "phase3": os.environ.get(
                  "GOAT_PHASE3_EDGE_GATE", "").strip().lower() in (
                      "1", "true", "yes"),
              "counts": counts}
    if decide_pick is None or final_story_flags is None:
        report["status"] = "no_decide_pick"
        # odds_check propagation is merge-owned and does not depend
        # on the story application running (D-63).
        counts["odds_check"] = propagate_odds_check(
            verdicts, story_by_eid)
        counts["preview_record"] = propagate_preview_record(
            verdicts, story_by_eid)
        counts["data_consumption_record"] = \
            propagate_data_consumption_record(verdicts, story_by_eid)
        return report
    if not story_by_eid:
        report["status"] = "no_story_verdicts"
        counts["odds_check"] = propagate_odds_check(
            verdicts, story_by_eid)
        counts["preview_record"] = propagate_preview_record(
            verdicts, story_by_eid)
        counts["data_consumption_record"] = \
            propagate_data_consumption_record(verdicts, story_by_eid)
        return report
    events_by_id = events_by_id or {}
    cand_by_eid = {}
    for _n in range(1, 7):
        cand_by_eid.update(candidates_by_batch.get(_n) or {})
    for v in verdicts:
        eid = v.get("eventId")
        if v.get("verdict") != "SELECTION":
            counts["skipped_no_bet"] += 1
            continue
        counts["selections"] += 1
        if v.get("early_pass_done"):
            counts["skipped_early"] += 1
            continue
        story_verdict = story_by_eid.get(eid)
        if not story_verdict:
            counts["no_story_verdict"] += 1
            continue
        entry = cand_by_eid.get(eid)
        if entry is None:
            counts["no_candidates"] += 1
            _append_data_citations(v, story_verdict)
            continue
        dp_list, model = normalise_candidates(entry)
        if not dp_list:
            counts["no_candidates"] += 1
            _append_data_citations(v, story_verdict)
            continue
        _apply_story_to_verdict(v, story_verdict, dp_list, model,
                                events_by_id.get(eid), decide_pick,
                                final_story_flags, counts)
        _append_data_citations(v, story_verdict)
    # Final picks are settled: propagate the story odds verification
    # onto matching final verdicts so R27 can fail closed on
    # unverified story odds (D-63). Early verdicts appended later in
    # merge_main get the same call there.
    counts["odds_check"] = propagate_odds_check(verdicts, story_by_eid)
    # Every verdict kind, not only the SELECTIONs the loop touched:
    # NO_BET and early verdicts carry the same fixture record.
    counts["preview_record"] = propagate_preview_record(
        verdicts, story_by_eid)
    counts["data_consumption_record"] = \
        propagate_data_consumption_record(verdicts, story_by_eid)
    return report

