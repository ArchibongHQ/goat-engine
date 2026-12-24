"""Story-selector validator rules V-S1..V-C1 (holistic plan item B1, STAGED).

These are the staged additions to the live ``validate_board.py`` (pass 1).
They are written as pure functions over the board artefacts so the
regression suite can prove each rule can go red (mutation tests in
``tests/test_story_selector.py``) before the coordinator wires them into
the live validator. See ``patch_validate_board.diff`` for the exact hook
point (after the R26 slip checks, before the final RESULT line).

Rules (design SS8.1), live doctrine 14 Dec 2026 (constrained
global-argmax live; rule 17 never-Under preserved):
  V-S1 story in the adapted list, or no story / global-argmax marker
       (FAIL only for a retired/unknown story name)
  V-S2 Under-direction selection in ANY family: rule 17 HARD FAIL
       (off-board/labelled board-only fixtures WARN per F-348)
  V-P1 pivot is complete and auditable (FAIL)
  V-P2 pivot passes both tests, recomputed (FAIL)
  V-L1 distance-from-central-estimate (FAIL)
  V-L2 step-down recorded (FAIL) — NE31: the low-variance-set test is
       gone; only the reason-recorded check remains
  V-T1 thin-data consistency (FAIL)
  V-N1 non-senior routing (FAIL)
  V-B1 benchmark never booked (FAIL)
  V-F1 fallback flagged (FAIL)
  V-C1 central-estimate adjustments logged (WARN)
"""

# FIX PLAN §3 Stage 1 (5 Dec 2026, market-level whitelist D-b B2,
# Slice 2) as REVISED by Amendments A2/A3 (5 Dec 2026 ~09:50/09:52
# WAT): the 5 new arms (§3(a)) are added — DOUBLE_CHANCE,
# GOAL_BOUNDS, TO_QUALIFY, RESULT_TOTALS, H2_DOUBLE_CHANCE — but
# only CARDS / SHOTS / FOULS / OFFSIDES are retired. BTTS and
# TEAM_GOALS STAY: their families (btts, team_totals) are kept
# families under A2, so a verdict carrying those story names must
# NOT fail V-S1. NOTE (review F11, 5 Dec 2026): this list agrees with
# Slice 2's story_selector.py SELECTABLE_STORIES, which lists
# BTTS/TEAM_GOALS as selectable story arms (Amendment A2: their
# families, btts/team_totals, are kept families). The old comment here
# wrongly said Slice 2 still retired BTTS/TEAM_GOALS — it does not.
import os

SELECTABLE_STORIES = [
    "GOALS", "BTTS", "TEAM_GOALS", "RESULT_HANDICAP", "HALVES",
    "CORNERS", "DOUBLE_CHANCE", "GOAL_BOUNDS", "TO_QUALIFY",
    "RESULT_TOTALS", "H2_DOUBLE_CHANCE", "DRAW_OR_BTTS", "CLEAN_SHEET", "WIN_TO_NIL",
]
RETIRED_STORIES_STAGE1 = [
    "CARDS", "SHOTS", "FOULS", "OFFSIDES",
]
PIVOT_CUSHION = 0.25
PIVOT_MIN_EDGE_PTS = 3.0
# NE31 (2 Dec 2026): LOWVAR_MAX_ODDS = 1.55, LOWVAR_MIN_PROB = 0.65
# and PIVOT_MIN_PROB = 0.55 are REMOVED with the V-L2 low-variance-set
# test they fed (rule-19 odds ceiling + 65% bar gone). PIVOT_CUSHION
# and PIVOT_MIN_EDGE_PTS stay — they are V-P2's pivot tests, not bounds.


def _is_under_leg(leg):
    """Under-direction in any family, including count-family
    Unders and Both Halves Under 1.5 - Yes.

    One fence, one home: market_register.is_under_direction,
    plus the selector direction stamp. An "under" stamp bans.
    A "no" stamp bans the record-only No sides, except Both
    Halves Under 1.5 - No, which Peter ruled allowed on
    24 Dec 2026. The old copy banned every "no" stamp and
    only recognised the exact display string for Both
    Halves, missing the template spelling with outcome Yes.
    """
    if not isinstance(leg, dict):
        return False
    direction = leg.get("direction")
    if direction == "over":
        return False
    market = str(leg.get("market") or "")
    outcome = str(leg.get("outcome") or "")
    from market_register import is_under_direction as _shared
    if _shared(market, outcome,
               leg.get("family") or leg.get("market_family")):
        return True
    if direction == "under":
        return True
    if direction == "no":
        return not ("both halves under" in market.strip().lower()
                    and outcome.strip().lower() == "no")
    return False

def _is_nonsenior_slip(name):
    """True when the slip is the non-senior slip, by any spelling of
    its name. D-17 ships it as "NONSENIOR" (slips_config.json display
    name); the story routing calls it "Non-senior" (slip_routing).
    Hyphens, spaces and underscores are ignored when comparing, so
    "NONSENIOR", "Non-senior" and "non-senior" all match. D-56
    (10 Dec 2026): the old check compared against the literal
    "non-senior", so the live "NONSENIOR" slip was treated as a senior
    slip and every non-senior leg on it tripped V-N1 — the first board
    with the slip would have failed its own checklist."""
    return (str(name).strip().lower().replace("-", "").replace(" ", "")
            .replace("_", "") == "nonsenior")


def check_story_rules(verdicts, slips=None, benchmark=None, codes=None,
                      board_ids=None, labelled_ids=None):
    """Check the B1 validator rules over story verdicts.

    verdicts: list of story verdict dicts (story_verdicts.json "verdicts").
    slips: the slips dict (name -> legs) or None (V-N1 / V-B1 need it).
    benchmark: the price-only Top 40 doc or None.
    codes: the codes.json content or None.
    board_ids / labelled_ids (F-348 consolidation, 12 Dec 2026):
    story verdicts cover every analysed fixture; the board ships a
    subset, and labelled board-only selections are slip-ineligible
    and scored separately. When board_ids is supplied, gate findings
    (V-S1/V-P1/V-P2/V-L1/V-L2/V-T1/V-F1) on off-board or labelled
    fixtures are WARN records, not board FAILs — the 12 Dec board
    failed V-L1/V-L2 x3 on fixtures not on the board at all.
    V-S2 (Under-direction) is a rule-17 HARD FAIL on-board. With
    board_ids=None (standalone), every other rule keeps FAIL severity.
    Returns (fails, warns): lists of "V-XX: ..." strings.
    """
    fails, warns = [], []

    def fail(msg):
        fails.append(msg)

    for v in verdicts:
        if not isinstance(v, dict):
            # Was _gate(...) before _gate was bound: a non-object
            # verdict crashed the validator (NameError) instead of
            # failing closed. Fixed 14 Dec 2026.
            fail("V-S1: a story verdict is not an object")
            continue
        eid = v.get("eventId") or "?"
        sel = v.get("selection")
        story = v.get("story")
        _off_board = board_ids is not None and eid not in board_ids
        _labelled = bool(labelled_ids) and eid in labelled_ids
        # Gate-finding severity for this fixture (F-348, see docstring).
        _gate = warns.append if (_off_board or _labelled) else fail
        _gate_note = (" [off-board fixture]" if _off_board else
                      " [labelled board-only]" if _labelled else "")
        if v.get("no_bet"):
            continue
        # V-S1: story in the adapted list; CORRECT_SCORE / PLAYER_SHOTS
        # never appear as a selection. Live global-argmax doctrine
        # (14 Dec 2026): a pick with NO story, or an explicit
        # global-argmax marker, is the doctrine working as ordered —
        # not a V-S1 defect. A retired/unknown story NAME still fails.
        _argmax = (story in (None, "GLOBAL_ARGMAX", "global_argmax")
                   or v.get("global_argmax") is True
                   or v.get("argmax_rank") is not None
                   or str(v.get("doctrine") or "").strip().lower()
                   in ("global_argmax", "global-argmax"))
        if story is not None and story not in SELECTABLE_STORIES \
                and not _argmax:
            _gate("V-S1: %s selects story %r (not in the adapted list)"
                 % (eid, story))
        if sel is not None and sel.get("story") is not None \
                and sel.get("story") not in SELECTABLE_STORIES \
                and not _argmax:
            _gate("V-S1: %s selection story %r (not in the adapted list)"
                 % (eid, sel.get("story")))
        if sel is None:
            _gate("V-S1: %s has no selection and no no_bet flag" % eid)
            continue
        # V-S2: rule 17 never-Under HARD FAIL (restored 14 Dec 2026).
        if _is_under_leg(sel):
            _gate("V-S2: %s selects an Under-direction market (%s)%s"
                  % (eid, sel.get("market"), _gate_note))
        for leg in v.get("legs") or []:
            if leg.get("eligible") and _is_under_leg(leg):
                _gate("V-S2: %s has an eligible Under-direction leg (%s)%s"
                      % (eid, leg.get("market"), _gate_note))
        # V-P1 / V-P2: pivot completeness + both tests, recomputed.
        if sel.get("pivoted") or v.get("pivoted"):
            rec = sel.get("pivot_record") or v.get("pivot_record") or {}
            # Producers record the original under several spellings
            # (original_under_market / original_market on the record,
            # original_under_market on the verdict); reading only
            # original_story FAILed truthful pivot records (R19/V-P1
            # defect class, 14 Dec 2026).
            orig = (rec.get("original_story") or sel.get("pivot_original_story")
                    or rec.get("original_under_market")
                    or rec.get("original_market")
                    or sel.get("original_under_market")
                    or v.get("original_under_market"))
            if not orig:
                _gate("V-P1: %s pivoted leg names no original Under story/market" % eid)
            else:
                rationale = str(v.get("selection", {}).get("market") or "")
                if orig not in str(sel) and orig not in str(v.get("story_scores", {})):
                    # The original must be NAMED on the verdict (record or
                    # rationale); the pivot_record carries it.
                    if not (rec.get("original_story")
                            or rec.get("original_under_market")
                            or rec.get("original_market")):
                        _gate("V-P1: %s pivot record lacks the original Under story" % eid)
            cushion = rec.get("cushion")
            edge = rec.get("edge_pts")
            if cushion is None or edge is None:
                _gate("V-P2: %s pivoted leg records no cushion/edge" % eid)
            else:
                if cushion < PIVOT_CUSHION:
                    _gate("V-P2: %s pivot cushion %.3f < %.2f" % (eid, cushion, PIVOT_CUSHION))
                if edge < PIVOT_MIN_EDGE_PTS:
                    _gate("V-P2: %s pivot raw edge %.2f < +%.0f" % (eid, edge, PIVOT_MIN_EDGE_PTS))
            # Recompute the cushion from the recorded central estimate.
            central = v.get("central") or {}
            gd = central.get("goal_diff")
            line = sel.get("line")
            if gd is not None and isinstance(line, (int, float)):
                recomputed = abs(gd) + line
                if abs(recomputed - (cushion or recomputed)) > 0.01:
                    _gate("V-P2: %s pivot cushion %.3f does not recompute "
                         "from goal_diff %.2f and line %s (%.3f)"
                         % (eid, cushion, gd, line, recomputed))
        # V-L1: distance from the central estimate (at most one rung).
        # Phase 2 story-first exempts CORNERS in the selector guard
        # (_line_rules_selectable) so corners compete on calibrated
        # edge; the validator mirrors that exemption as a WARN, never
        # a FAIL for a leg the selector deliberately allowed. The
        # exemption must be RECORDED on the leg at selection time
        # (phase2_corners_exempt + step_down_reason, stamped by
        # story_selector._stamp_phase2_corners_exemption) -- never
        # re-derived from ambient env here. 14 Dec 2026: env-derived
        # severity flipped the same delivered board WARN->FAIL on a
        # rerun without the flag. Unstamped legs FAIL as before.
        _corners_exempt = (sel.get("story") == "CORNERS" and
                           sel.get("phase2_corners_exempt") is True and
                           bool(sel.get("step_down_reason")))
        ld = sel.get("line_distance")
        ls = sel.get("line_selected")
        if ld is not None and ls is not None and ld != ls:
            offered = sorted({l.get("line") for l in (v.get("legs") or [])
                              if l.get("story") == sel.get("story")
                              and l.get("market") == sel.get("market")
                              and isinstance(l.get("line"), (int, float))})
            if offered and ld in offered and ls in offered:
                if offered.index(ls) < offered.index(ld) - 1:
                    (warns.append if (_corners_exempt or _off_board or _labelled) else fail)(
                        "V-L1: %s selected line %s is more than one rung "
                        "below the distance line %s%s" % (eid, ls, ld,
                        " (corners Phase 2 exemption)" if _corners_exempt else ""))
            elif isinstance(ld, (int, float)) and isinstance(ls, (int, float)):
                if ls < ld - 1.0:
                    (warns.append if (_corners_exempt or _off_board or _labelled) else fail)(
                        "V-L1: %s selected line %s is more than one rung "
                        "below the distance line %s%s" % (eid, ls, ld,
                        " (corners Phase 2 exemption)" if _corners_exempt else ""))
        # V-L2: step-down recorded. NE31: the low-variance-set test
        # (selected line in the low-variance set, pivot escape, lean
        # escape) is gone with the rule-19 odds ceiling / 65% bar.
        # Only the auditability check remains: a selected line that
        # differs from the distance line must record why.
        if ld is not None and ls is not None and ld != ls:
            if not sel.get("step_down_reason"):
                (warns.append if (_corners_exempt or _off_board or _labelled) else fail)(
                    "V-L2: %s line_selected != line_distance with no "
                    "step-down reason recorded%s" % (eid,
                    " (corners Phase 2 exemption)" if _corners_exempt else ""))
        # V-T1: thin_data <=> Data component < 40.
        data100 = v.get("data_100")
        thin = bool(v.get("thin_data"))
        if data100 is not None:
            if thin and data100 >= 40:
                _gate("V-T1: %s thin_data true but Data %d >= 40" % (eid, data100))
            if (not thin) and data100 < 40:
                _gate("V-T1: %s Data %d < 40 but thin_data is false" % (eid, data100))
        # V-F1: fallback flagged with the error recorded; fallback leg
        # still satisfies rules 17/19/21/25.
        if v.get("fallback"):
            if not v.get("fallback_error"):
                _gate("V-F1: %s fallback:true records no error" % eid)
            if _is_under_leg(sel):
                _gate("V-F1: %s fallback leg is Under-direction "
                      "(rule 17)" % eid)
            if not sel.get("eventId") and not v.get("eventId"):
                _gate("V-F1: %s fallback leg has no eventId" % eid)
        # V-C1 (WARN): adjustments logged with value + source.
        for adj in v.get("adjustments") or []:
            if not isinstance(adj, dict) or "value" not in adj or "source" not in adj:
                warns.append("V-C1: %s adjustment entry lacks a value/source: %r"
                             % (eid, adj))
            if isinstance(adj, dict) and adj.get("name", "").startswith("weather"):
                weather = None
                # A weather adjustment needs a weather reading on the verdict.
                if v.get("weather_present") is False:
                    warns.append("V-C1: %s weather adjustment without a weather reading" % eid)
        # DNB/DC legs must carry structured p_win/p_draw (FCSB regression).
        if sel.get("market") in ("DNB", "DC", "Double Chance"):
            if sel.get("p_win") is None or sel.get("p_draw") is None:
                _gate("V-S1: %s %s leg lacks structured p_win/p_draw fields "
                     "(FCSB regression)" % (eid, sel.get("market")))

    # V-N1: no non-senior leg in a senior slip (checked against the slip files).
    if slips:
        # NE19: the small high-conviction slip is now Tier 1 "3 odds"
        # (Peter, 2 Dec 2026 ~08:47 WAT). The old names ("Strongest 5",
        # "Top 3 treble", "3 odds slip") are retired. "20,000 odds" is
        # NOT listed: it is a 23-leg composite embedding the Strongest 5
        # / Top 3 pools, not a small high-conviction slip -- and the
        # first loop below already fails for ANY slip (except the
        # non-senior slip, matched by _is_nonsenior_slip on any
        # spelling of its name) containing a non-senior leg, so
        # this second loop only adds the "small high-conviction slip"
        # wording for "3 odds"; coverage does not depend on it.
        senior_slips = ("3 odds",)
        non_senior_ids = {v.get("eventId") for v in verdicts
                          if isinstance(v, dict)
                          and not (v.get("routing") or {}).get("senior_eligible", True)}
        for name, legs in slips.items():
            if not isinstance(legs, list):
                continue
            if _is_nonsenior_slip(name):
                continue
            for leg in legs:
                eid = leg.get("eventId") if isinstance(leg, dict) else None
                if eid in non_senior_ids:
                    fail("V-N1: non-senior fixture %s appears in senior slip %r" % (eid, name))
            if str(name).strip() in senior_slips:
                for leg in legs:
                    eid = leg.get("eventId") if isinstance(leg, dict) else None
                    if eid in non_senior_ids:
                        fail("V-N1: non-senior fixture %s appears in small "
                             "high-conviction slip %r" % (eid, name))
    # V-B1: the price-only Top 40 benchmark has no code, no journal entry,
    # no leg in any booked slip.
    if benchmark is not None:
        if isinstance(benchmark, dict):
            if benchmark.get("code") or benchmark.get("booking_code"):
                fail("V-B1: price-only Top 40 benchmark carries a booking code")
            for leg in benchmark.get("legs") or []:
                if isinstance(leg, dict) and (leg.get("code") or leg.get("booked")):
                    fail("V-B1: benchmark leg %s carries a code/booked flag"
                         % leg.get("eventId"))
        if slips and isinstance(benchmark, dict):
            bench_keys = {(l.get("eventId"), l.get("market"), l.get("line"))
                          for l in benchmark.get("legs") or []
                          if isinstance(l, dict)}
            for name, legs in slips.items():
                if not isinstance(legs, list):
                    continue
                for leg in legs:
                    if not isinstance(leg, dict):
                        continue
                    key = (leg.get("eventId"), leg.get("market"), leg.get("line"))
                    if key in bench_keys and leg.get("source") == "price-only":
                        fail("V-B1: price-only benchmark leg %s is in booked slip %r"
                             % (leg.get("eventId"), name))
    if codes is not None and isinstance(benchmark, dict):
        codes_text = str(codes)
        for leg in benchmark.get("legs") or []:
            if isinstance(leg, dict) and leg.get("eventId") and leg["eventId"] in codes_text:
                # A benchmark eventId appearing in codes.json is only a
                # failure when the benchmark leg itself is the coded leg;
                # the slip check above is the precise one, so this is a
                # warning, not a failure.
                warns.append("V-B1: benchmark eventId %s appears in codes.json "
                             "(check it is not the benchmark leg)"
                             % leg.get("eventId"))
    return fails, warns
