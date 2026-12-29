#!/usr/bin/env python3
"""Phase 2 (10 Dec 2026) story-first proof-bar tests.

The plan's Appendix C proof bar for Phase 2, plus the two D-67
additions (Fix-9 meaning-not-wording, early-pass gap). Every test is
written against the INTENDED behaviour and is flag-gated: with
GOAT_PHASE2_STORY_FIRST on, the new behaviour holds; with it off,
today's behaviour holds and is pinned. The flag-ON tests FAIL on the
unmodified base (the patches land in parallel work) and the flag-OFF
tests PASS on the base — that split is the proof the tests test the
new behaviour.

Flag contract (same in every Phase 2 piece): the new behaviour is
gated behind env flag GOAT_PHASE2_STORY_FIRST, default OFF. The flag
is set per test via os.environ and restored after (never left set for
other tests). The helper phase2_story_first() lives in goat_scoring
(added by the scoring piece); these tests use it when present and
fall back to the inline env expression otherwise — never failing on
ImportError.

Proof-bar items:
  1. pick == story pick on a fixed board.
  2. a >5-point story pick ships (cap gone at all three sites:
     story_selector, decide_pick, merge).
  3. a corners pick wins where the old code gave 0 in 533 story
     picks over three days.
  4. the story runs before the final pick (story-first, not
     merge-time-only).
  5. (D-67) Fix-9: eligibility keys off MEANING, not wording.
  6. (D-67) Early-pass gap: an early-pass verdict without its event
     record AND story record does not ship (8 Dec model: 3 Bolivian
     verdicts shipped without story records).
"""
import copy
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import goat_merge as gm  # noqa: E402
import goat_scoring as gs  # noqa: E402
import story_selector as ss  # noqa: E402
from test_story_selector import full_enriched_packet  # noqa: E402

FLAG = "GOAT_PHASE2_STORY_FIRST"

MODEL = {"ph": 0.50, "pd": 0.25, "pa": 0.25}

# The 16 whitelist families on the base (Phase 1 adds four more on
# its own branch; these tests pin the base set only).
FAMS = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
        "handicap_3way", "totals", "team_totals", "btts", "both_halves",
        "halves", "result_and_totals", "goal_bounds", "to_qualify",
        "corners", "second_half_goals", "excluded_number_of_goals"]


def _phase2_on():
    """True when the Phase 2 story-first behaviour is on in this
    process. Prefers goat_scoring.phase2_story_first() when the
    scoring piece has added it; falls back to the inline flag
    expression so these tests never fail on ImportError."""
    try:
        from goat_scoring import phase2_story_first
        return bool(phase2_story_first())
    except (ImportError, AttributeError):
        return os.environ.get(FLAG, "").strip().lower() in (
            "1", "true", "yes")


class _FlagTest(unittest.TestCase):
    """setUp/tearDown save and restore the flag around each test."""

    def setUp(self):
        super().setUp()
        self._flag_prev = os.environ.get(FLAG)

    def tearDown(self):
        if self._flag_prev is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._flag_prev
        super().tearDown()

    def set_flag(self, on):
        if on:
            os.environ[FLAG] = "1"
        else:
            os.environ.pop(FLAG, None)


def _cand(market, outcome, edge, raw_prob=60.0, odds=1.90,
          eligible=True):
    """One decide_pick-shaped candidate."""
    return {"market": market, "outcome": outcome,
            "label": "%s %s" % (market, outcome),
            "edge": edge, "raw_prob": raw_prob, "eligible": eligible,
            "ref": {}}


def _raw_cand(market, outcome, edge, family, raw_pct=60.0, imp_pct=45.0,
              odds=1.90, specifier="", market_id=None):
    """One batch-5 raw candidate (the shape _raw_to_dp maps)."""
    return {"market": market, "market_name": market, "outcome": outcome,
            "label": "%s %s" % (market, outcome),
            "value_edge": edge, "raw_pct": raw_pct, "imp_pct": imp_pct,
            "combined_score": 55.0, "conf": 55.0, "raw_edge": edge,
            "specifier": specifier, "odds": odds, "family": family,
            "market_id": market_id or ("mid-%s-%s" % (
                market[:4], outcome[:4]))}


def _story(market, outcome, confidence=55.0):
    return {"market": market, "outcome": outcome,
            "confidence": confidence, "findings": [], "disagrees": True}


def _verdict(eid, market, outcome, value_edge, odds=1.90):
    return {"eventId": eid, "verdict": "SELECTION", "market": market,
            "outcome": outcome, "value_edge": value_edge, "odds": odds,
            "market_family": gm._infer_family(market, outcome)}


def _merge_board(fix):
    """(verdicts, story_by_eid, candidates_by_batch) for one fixed
    board. fix: [(eid, engine(market, outcome, edge, family),
    story(market, outcome, edge, family)), ...]. The board pick is
    the engine favourite; the story candidate is also in the pool."""
    verdicts, story_by_eid, cand_by_batch = [], {}, {4: {}}
    for eid, eng, sto in fix:
        verdicts.append(_verdict(eid, eng[0], eng[1], eng[2]))
        story_by_eid[eid] = _story(sto[0], sto[1])
        cand_by_batch[4][eid] = {
            "cands": [_raw_cand(eng[0], eng[1], eng[2], eng[3]),
                      _raw_cand(sto[0], sto[1], sto[2], sto[3])],
            "model": dict(MODEL)}
    return verdicts, story_by_eid, cand_by_batch


def _run_merge(verdicts, story_by_eid, cand_by_batch):
    return gm.apply_story_at_merge(
        verdicts, story_by_eid, cand_by_batch, {},
        decide_pick=gs.decide_pick,
        final_story_flags=gs.final_story_flags, story_status="ok")


# ---------------------------------------------------------------- flag
class TestFlagHelper(_FlagTest):
    def test_flag_values(self):
        self.set_flag(True)
        self.assertTrue(_phase2_on())
        os.environ[FLAG] = "true"
        self.assertTrue(_phase2_on())
        os.environ[FLAG] = "yes"
        self.assertTrue(_phase2_on())
        self.set_flag(False)
        self.assertFalse(_phase2_on())
        os.environ[FLAG] = "0"
        self.assertFalse(_phase2_on())
        os.environ[FLAG] = "no"
        self.assertFalse(_phase2_on())


# ------------------------------------------------------- 1. pick == story
# Fixed board: four fixtures, known story verdicts and engine
# candidates. Gaps (story edge behind the engine favourite):
# F1 3.0 (inside the old 5-pt window), F2 9.0, F3 0.0, F4 13.0.
FIXED_BOARD = [
    ("sr:match:100001", ("Over/Under", "Over 2.5", 9.0, "totals"),
     ("GG/NG", "Yes", 6.0, "btts")),
    ("sr:match:100002", ("Draw No Bet", "Home", 11.0, "draw_no_bet"),
     ("GG/NG", "Yes", 2.0, "btts")),
    ("sr:match:100003", ("Over/Under", "Over 2.5", 8.0, "totals"),
     ("Draw No Bet", "Home", 8.0, "draw_no_bet")),
    ("sr:match:100004", ("1X2", "Home", 14.0, "1x2"),
     ("Double Chance", "Home or Draw", 1.0, "double_chance")),
]


def _board_cands(fix):
    """Fixed-board candidates in decide_pick shape, per fixture."""
    out = {}
    for eid, eng, sto in fix:
        out[eid] = ([_cand(eng[0], eng[1], eng[2], raw_prob=62.0),
                     _cand(sto[0], sto[1], sto[2], raw_prob=58.0)],
                    _story(sto[0], sto[1]))
    return out


class TestPickEqualsStoryPick(_FlagTest):
    def test_flag_on_pick_equals_story_on_every_fixture(self):
        self.set_flag(True)
        self.assertTrue(_phase2_on())
        for eid, (cands, sv) in _board_cands(FIXED_BOARD).items():
            dec = gs.decide_pick(cands, sv)
            self.assertEqual(
                (dec["pick"]["market"], dec["pick"]["outcome"]),
                (sv["market"], sv["outcome"]),
                "flag ON: %s final pick is not the story pick" % eid)
            self.assertTrue(dec["story_applied"])
            self.assertFalse(dec["story_disagrees"])
        verdicts, story_by_eid, cand_by_batch = _merge_board(FIXED_BOARD)
        rep = _run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 4)
        for v in verdicts:
            sv = story_by_eid[v["eventId"]]
            self.assertEqual((v["market"], v["outcome"]),
                             (sv["market"], sv["outcome"]),
                             "flag ON: merged board pick is not the "
                             "story pick for %s" % v["eventId"])

    def test_flag_off_story_pick_binds_on_every_fixture(self):
        # F-351 C-plus: story assignment binds under either flag,
        # however far behind the engine favourite it sits.
        self.set_flag(False)
        self.assertFalse(_phase2_on())
        for eid, (cands, sv) in _board_cands(FIXED_BOARD).items():
            dec = gs.decide_pick(cands, sv)
            is_story = (dec["pick"]["market"], dec["pick"]["outcome"]) \
                == (sv["market"], sv["outcome"])
            self.assertTrue(is_story, eid)
            self.assertFalse(dec["story_disagrees"], eid)
        verdicts, story_by_eid, cand_by_batch = _merge_board(FIXED_BOARD)
        rep = _run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 4)
        self.assertEqual(rep["counts"].get("engine_stands"), 0)
        for v in verdicts:
            sv = story_by_eid[v["eventId"]]
            self.assertEqual((v["market"], v["outcome"]),
                             (sv["market"], sv["outcome"]),
                             v["eventId"])

# ------------------------------------------------- 2. >5-point story pick
# One fixture: the story pick sits 10 calibrated-edge points behind
# the engine's old favourite. The cap must be gone at all three
# sites, so one test per site — a cap surviving in any one site
# fails its test.
FAR_FIXTURE = [
    ("sr:match:100002", ("Over/Under", "Over 2.5", 12.0, "totals"),
     ("GG/NG", "Yes", 2.0, "btts")),
]


class TestBeyondFivePoints(_FlagTest):
    def _cands_and_story(self):
        _, eng, sto = FAR_FIXTURE[0]
        cands = [_cand(eng[0], eng[1], eng[2], raw_prob=62.0),
                 _cand(sto[0], sto[1], sto[2], raw_prob=58.0)]
        return cands, _story(sto[0], sto[1])

    def test_story_selector_site_on(self):
        self.set_flag(True)
        cands, sv = self._cands_and_story()
        winner, expl = ss.apply_story_verdict_to_candidates(cands, sv)
        self.assertEqual((winner["market"], winner["outcome"]),
                         (sv["market"], sv["outcome"]),
                         "flag ON: story_selector still caps the story "
                         "pick: %s" % (expl,))
        self.assertEqual(expl.get("gap_pts"), 10.0)

    def test_story_selector_site_off(self):
        self.set_flag(False)
        cands, sv = self._cands_and_story()
        winner, expl = ss.apply_story_verdict_to_candidates(cands, sv)
        self.assertEqual((winner["market"], winner["outcome"]),
                         ("Over/Under", "Over 2.5"))
        self.assertEqual(expl.get("rule"), "max_edge")
        self.assertEqual(expl.get("gap_pts"), 10.0)

    def test_decide_pick_site_on(self):
        self.set_flag(True)
        cands, sv = self._cands_and_story()
        dec = gs.decide_pick(cands, sv)
        self.assertEqual((dec["pick"]["market"], dec["pick"]["outcome"]),
                         (sv["market"], sv["outcome"]),
                         "flag ON: decide_pick still caps the story pick")
        self.assertTrue(dec["story_applied"])

    def test_decide_pick_site_off(self):
        # F-351 C-plus: decide_pick assigns the story market under
        # either flag (the cap never blocks assignment).
        self.set_flag(False)
        cands, sv = self._cands_and_story()
        dec = gs.decide_pick(cands, sv)
        self.assertEqual((dec["pick"]["market"], dec["pick"]["outcome"]),
                         (sv["market"], sv["outcome"]))
        self.assertTrue(dec["story_applied"])

    def test_merge_site_on(self):
        self.set_flag(True)
        verdicts, story_by_eid, cand_by_batch = _merge_board(FAR_FIXTURE)
        rep = _run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("GG/NG", "Yes"),
                         "flag ON: merge still caps the story pick")

    def test_merge_site_off(self):
        # F-351 C-plus: the merge assigns the story market under
        # either flag.
        self.set_flag(False)
        verdicts, story_by_eid, cand_by_batch = _merge_board(FAR_FIXTURE)
        rep = _run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("engine_stands"), 0)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         ("GG/NG", "Yes"))


# ------------------------------------------------------- 3. corners wins
class TestCornersPickWins(_FlagTest):
    def test_confidence_discount_removed_on(self):
        self.set_flag(True)
        # The -4 corner discount in confidence_from_raw is gone: a
        # corner candidate scores exactly like the same candidate
        # scored as non-corner.
        self.assertEqual(
            gs.confidence_from_raw(70.0, 50.0, corner=True),
            gs.confidence_from_raw(70.0, 50.0, corner=False))

    def test_confidence_discount_present_off(self):
        self.set_flag(False)
        self.assertEqual(
            gs.confidence_from_raw(70.0, 50.0, corner=False)
            - gs.confidence_from_raw(70.0, 50.0, corner=True), 4.0)

    def test_combined_discount_removed_on(self):
        self.set_flag(True)
        feats = {"xg_present": True, "fd_covered": True,
                 "last5_present": True, "venue_n": 8, "h2h": True,
                 "stats_present": True}
        base = {"p_stats": 0.70, "final_p": 0.70, "p_fair": 0.45,
                "odds": 2.20}
        corners = dict(base, story="CORNERS")
        goals = dict(base, story="GOALS")
        self.assertEqual(ss.combined_score(corners, feats)["combined"],
                         ss.combined_score(goals, feats)["combined"])

    def test_combined_discount_present_off(self):
        self.set_flag(False)
        feats = {"xg_present": True, "fd_covered": True,
                 "last5_present": True, "venue_n": 8, "h2h": True,
                 "stats_present": True}
        base = {"p_stats": 0.70, "final_p": 0.70, "p_fair": 0.45,
                "odds": 2.20}
        corners = dict(base, story="CORNERS")
        goals = dict(base, story="GOALS")
        self.assertEqual(
            ss.combined_score(goals, feats)["combined"]
            - ss.combined_score(corners, feats)["combined"], 4.0)

    def _corners_fixture(self):
        """A fixture whose data clearly favours corners: both teams
        run high corner rates (home 7.0, away 6.5 a match over the
        last 5), so the corners central number (mu ~13.5) sits well
        above the offered lines. The away corners distance line is
        4.5 and the priced leg steps down to 3.5, so with the flag
        off the V-L1 line rules exclude the corners leg and the
        leader stands, while with the flag on the corners leg is
        exempt from those rules, the -4 discount is removed, and
        the story flips to corners. The market ladder approved on
        21 December 2026 ranks by story percentile weighted by
        edge, so the old combined-points tie-break window no
        longer discriminates on its own."""
        last5 = {
            "home": {"n": 5, "goals_for": 1.6, "goals_against": 1.05,
                     "corners": 7.0, "cards": 2.2, "shots": 13.0,
                     "fouls": 11.0, "offsides": 2.1,
                     "seq_corners": [7, 7, 7, 7, 7]},
            "away": {"n": 5, "goals_for": 1.1, "goals_against": 1.35,
                     "corners": 6.5, "cards": 2.0, "shots": 11.5,
                     "fouls": 11.5, "offsides": 1.9,
                     "seq_corners": [7, 6, 7, 6, 7]},
        }
        event, fd_row, last5d, enrichment = full_enriched_packet(
            last5=last5)
        for mk in event["odds"]["markets"]:
            if mk["name"] == "Away Corners":
                mk["outcomes"]["Over 3.5"] = 2.10
        event["odds"]["markets"].append(
            {"id": "28", "name": "Away Corners", "status": 0,
             "outcomes": {"Over 4.5": 2.20, "Under 4.5": 1.90}})
        return event, fd_row, last5d, enrichment

    def test_story_picks_corners_on(self):
        self.set_flag(True)
        event, fd_row, last5, enrichment = self._corners_fixture()
        v = ss._select_fixture_impl(event, fd_row=fd_row, last5=last5,
                              enrichment=enrichment)
        sel = v.get("selection") or {}
        self.assertEqual(sel.get("story"), "CORNERS",
                         "flag ON: story did not pick corners: %s %s"
                         % (sel.get("market"), sel.get("line")))
        self.assertIn("Corners", sel.get("market") or "")
        sv = v.get("story_verdict") or {}
        self.assertIn("Corners", sv.get("market") or "",
                      "flag ON: story handoff does not express corners")

    def test_story_does_not_pick_corners_off(self):
        self.set_flag(False)
        event, fd_row, last5, enrichment = self._corners_fixture()
        v = ss._select_fixture_impl(event, fd_row=fd_row, last5=last5,
                              enrichment=enrichment)
        sel = v.get("selection") or {}
        # Today's behaviour: 0 corner picks in 533 story picks over
        # three days — the old code does not pick corners here.
        self.assertNotEqual(sel.get("story"), "CORNERS")
        self.assertNotIn("Corners", sel.get("market") or "")


# ------------------------------------------- 4. story before final pick
# The board pick's value_edge (+15.0) is HIGHER than any persisted
# candidate's edge (max +8.0) — the batches 1-3 drift / pivoted-verdict
# case the merge's G2 guard names. The story candidate (+5.0) is 3
# points behind the persisted max, so decide_pick's near-tie rule
# already knows it; only the merge-time application loses it (G2).
# Story-first ships it; merge-time-only does not.
G2_FIXTURE = [
    ("sr:match:100009", ("Over/Under", "Over 2.5", 8.0, "totals"),
     ("GG/NG", "Yes", 5.0, "btts")),
]


class TestStoryBeforeFinalPick(_FlagTest):
    def _cands_and_story(self):
        _, eng, sto = G2_FIXTURE[0]
        cands = [_cand(eng[0], eng[1], eng[2], raw_prob=62.0),
                 _cand(sto[0], sto[1], sto[2], raw_prob=58.0)]
        return cands, _story(sto[0], sto[1])

    def test_flag_on_story_first_pick_ships(self):
        self.set_flag(True)
        cands, sv = self._cands_and_story()
        dec = gs.decide_pick(cands, sv)
        # The story was consulted BEFORE decide_pick returned: the
        # pick differs from the pre-story pick, and the decision
        # records the story as the driver.
        self.assertEqual((dec["pick"]["market"], dec["pick"]["outcome"]),
                         (sv["market"], sv["outcome"]))
        self.assertTrue(dec["story_applied"])
        self.assertEqual(
            (dec["pre_story_pick"]["market"],
             dec["pre_story_pick"]["outcome"]),
            ("Over/Under", "Over 2.5"))
        # And the merge-time-only failure mode is gone too: with the
        # same drifted board edge (+15.0) the merge now swaps to the
        # story pick instead of G2-blocking it (the 5-pt guard is
        # removed at the merge site as well — proof item 2's third
        # site, exercised here on the drifted board).
        verdicts, story_by_eid, cand_by_batch = _merge_board(G2_FIXTURE)
        verdicts[0]["value_edge"] = 15.0
        rep = _run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual(rep["counts"].get("g2_blocked"), 0)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         (sv["market"], sv["outcome"]))

    def test_flag_off_merge_time_g2_gap_still_binds(self):
        # F-351 C-plus: the merge-time G2 gap never blocks the
        # story assignment under either flag.
        self.set_flag(False)
        cands, sv = self._cands_and_story()
        dec = gs.decide_pick(cands, sv)
        self.assertEqual((dec["pick"]["market"], dec["pick"]["outcome"]),
                         (sv["market"], sv["outcome"]))
        verdicts, story_by_eid, cand_by_batch = _merge_board(G2_FIXTURE)
        verdicts[0]["value_edge"] = 15.0  # the drifted board edge
        rep = _run_merge(verdicts, story_by_eid, cand_by_batch)
        self.assertEqual(rep["counts"].get("g2_blocked"), 0)
        self.assertEqual(rep["counts"].get("swaps"), 1)
        self.assertEqual((verdicts[0]["market"], verdicts[0]["outcome"]),
                         (sv["market"], sv["outcome"]))

# ----------------------------------- 5. (D-67) Fix-9: meaning, not wording
# _best_pick keys family eligibility off the reason PROSE today: any
# family whose reason contains "banned by rule 17" is dropped from
# the eligible pool. The batch drivers write that sentence into a
# family's reason whenever the family's Under-direction lines are
# noted — including for the SELECTED family when the selected line
# itself is a non-Under line (after a merge-time swap the reason
# stays the batch's original wording). The family then reads as
# "has no eligible line" and the verdict is mis-flagged. The fix
# keys eligibility off MEANING: the structured record — the family's
# best_line (the eligible, in-set, non-Under line, None when there
# is none; the slip builder already reads best_line, never the
# reason text) and the selected pick itself. Same meaning must give
# the same eligibility whatever the prose says.
def _best_line(market, outcome, score, odds=1.80):
    return {"market": market, "market_id": "1", "specifier": "",
            "outcome": outcome, "odds": odds, "raw_prob": 62.0,
            "implied_prob": 55.6, "combined_score": score,
            "confidence": 60.0, "value_edge": 6.0, "raw_edge": 6.4,
            "score_breakdown": {"total": score}}


def _fix9_verdict(btts_reason, btts_score=70.0, btts_selected=True,
                  btts_best_line=True, totals_score=55.0,
                  totals_selected=False):
    """A verdict whose pick is the btts family (GG/NG Yes) unless
    totals_selected: same family/market/central estimate in every
    variant — only the btts reason prose varies. Every family
    carries an explicit best_line (the structured meaning record)
    except where btts_best_line=False (no eligible line)."""
    ef = {}
    for f in FAMS:
        ef[f] = {"selected": False, "combined_score": 45.0,
                 "reason": "Priced from the model.",
                 "best_line": _best_line("1X2", "Home", 45.0)}
    ef["totals"] = {"selected": totals_selected,
                    "combined_score": totals_score,
                    "reason": "Priced from the model.",
                    "best_line": _best_line("Over/Under", "Over 2.5",
                                            totals_score, 2.00)}
    ef["btts"] = {"selected": btts_selected,
                  "combined_score": btts_score,
                  "reason": btts_reason,
                  "best_line": _best_line("GG/NG", "Yes", btts_score)
                  if btts_best_line else None}
    market, outcome = ("GG/NG", "Yes")
    if totals_selected:
        market, outcome = ("Over/Under", "Over 2.5")
    return {"eventId": "sr:match:90000001", "home": "Home FC",
            "away": "Away FC", "verdict": "SELECTION",
            "market": market, "outcome": outcome,
            "market_family": "btts" if btts_selected else "totals",
            # The story's central estimate: identical in every
            # variant — the two verdicts mean the same thing.
            "central": {"mu_total": 2.8, "mu_corners": 10.2},
            "evaluated_families": ef}


# The batch's original wording for a family whose Under-direction
# lines are noted (stale after a swap selects the family).
PHRASE_REASON = ("Model BTTS Yes 62%. Not selected; BTTS No is "
                 "Under-direction, banned by rule 17.")
# The same meaning, reworded without the phrase.
REWORD_REASON = ("Model BTTS Yes 62%. BTTS No is Under-direction and "
                 "excluded; the selected Yes line is non-Under-direction.")


class TestFix9MeaningNotWording(_FlagTest):
    def test_same_meaning_same_eligibility_on(self):
        self.set_flag(True)
        a = _fix9_verdict(PHRASE_REASON)
        b = _fix9_verdict(REWORD_REASON)
        self.assertEqual(a["central"], b["central"])
        pa, fa = gm._best_pick(copy.deepcopy(a))
        pb, fb = gm._best_pick(copy.deepcopy(b))
        self.assertEqual((pa, fa), (pb, fb),
                         "flag ON: same meaning, different wording, "
                         "different eligibility")
        self.assertEqual(pa, [])
        self.assertEqual(fa, [])

    def test_same_meaning_different_eligibility_off(self):
        self.set_flag(False)
        a = _fix9_verdict(PHRASE_REASON)
        b = _fix9_verdict(REWORD_REASON)
        pa, fa = gm._best_pick(copy.deepcopy(a))
        pb, fb = gm._best_pick(copy.deepcopy(b))
        # Today's behaviour, pinned: the phrase alone decides
        # eligibility — the phrase-carrying verdict mis-fires, the
        # reworded twin does not.
        self.assertEqual(
            pa, ["selected family 'btts' has no eligible score"])
        self.assertEqual(pb, [])
        self.assertNotEqual((pa, fa), (pb, fb))

    def test_misfire_no_longer_fires_on(self):
        self.set_flag(True)
        v = _fix9_verdict(PHRASE_REASON)
        v2 = copy.deepcopy(v)
        problems, flags = gm._best_pick(v2)
        self.assertEqual(problems, [])
        self.assertEqual(flags, [])
        self.assertTrue(v2.get("best_pick_flag"))

    def test_misfire_fires_off(self):
        self.set_flag(False)
        v = _fix9_verdict(PHRASE_REASON)
        v2 = copy.deepcopy(v)
        problems, flags = gm._best_pick(v2)
        self.assertEqual(
            problems, ["selected family 'btts' has no eligible score"])
        self.assertIsNone(v2.get("best_pick_flag"))

    def test_all_under_family_still_excluded_on(self):
        self.set_flag(True)
        # Genuine meaning, not wording: totals is the selected
        # family (55.0); btts outscores it (70.0) but has NO
        # eligible line (best_line None — every priced line is
        # Under-direction), so it must stay out of the pool. The
        # fix must not just delete the check.
        v = _fix9_verdict(
            "All priced lines are Under-direction - banned by rule 17.",
            btts_score=70.0, btts_selected=False, btts_best_line=False,
            totals_score=55.0, totals_selected=True)
        v2 = copy.deepcopy(v)
        problems, flags = gm._best_pick(v2)
        self.assertEqual(problems, [])
        self.assertEqual(flags, [])
        self.assertTrue(v2.get("best_pick_flag"))

    def test_all_under_family_still_excluded_off(self):
        self.set_flag(False)
        v = _fix9_verdict(
            "All priced lines are Under-direction - banned by rule 17.",
            btts_score=70.0, btts_selected=False, btts_best_line=False,
            totals_score=55.0, totals_selected=True)
        v2 = copy.deepcopy(v)
        problems, flags = gm._best_pick(v2)
        self.assertEqual(problems, [])
        self.assertEqual(flags, [])
        self.assertTrue(v2.get("best_pick_flag"))


# -------------------------------------- 6. (D-67) Early-pass gap (8 Dec)
# Model: the 8 Dec early pass shipped 4 verdicts onto the main board;
# 3 of them (Blooming Santa Cruz v Real Potosi, CA Nacional Potosi v
# San Antonio Bulo Bulo, Independiente Petrolero v The Strongest —
# all Division Profesional) had NO story record in
# story_verdicts.json AND no event record in the main events.json,
# yet shipped as complete SELECTIONs. The merge appends early
# verdicts as-is (merge_main.py: "already booked overnight
# fixtures, appended as-is") with no completeness check. The fix:
# under the flag, an early-pass verdict without its event record
# AND story record is flagged/recorded and never ships as complete.
# The seam is the shipped artifact itself: merge_main.main() run
# in-process over a synthetic run folder (goat_merge/goat_scoring
# are imported from this tree FIRST, so the worktree copies are
# what the merge uses — sys.modules wins over merge_main's own
# live-dir path insert).
def _early_ef(selected="draw_no_bet"):
    out = {}
    for f in FAMS:
        out[f] = {"selected": f == selected,
                  "combined_score": 70.0 if f == selected else 45.0,
                  "reason": "Priced from the model."}
    return out


def _early_verdict(eid, home, away, league="Division Profesional"):
    return {
        "eventId": eid, "home": home, "away": away, "league": league,
        "kickoff_wat": "2026-12-08 00:30", "verdict": "SELECTION",
        "market": "Draw No Bet", "outcome": "Home", "odds": 1.85,
        "confidence": 68.0, "implied_prob": 61.9, "value_edge": 6.1,
        "edge_basis": "implied",
        "rationale": "Home side stronger on the model.",
        "bookAs": {"market_name": "Draw No Bet", "specifier": "",
                   "selection_desc": "Home", "market_id": "20"},
        "flag_for_oddsportal": False,
        "evaluated_families": _early_ef(),
        "score_breakdown": {"edge": 40.0, "confidence": 20.0,
                            "data": 15.0, "lowvar": 15.0, "news": 10.0},
        "combined_score": 25.5, "p_win": 0.62, "p_draw": 0.25,
        "pivoted": False, "thin_data": False, "previews_found": 0,
        "level": "Senior", "market_family": "draw_no_bet",
        "specifier": "", "raw_prob": 70.0, "raw_edge": 8.1,
    }


def _early_event(eid, home, away):
    return {"eventId": eid, "home": home, "away": away,
            "league": "Division Profesional",
            "kickoff_wat": "2026-12-08 00:30",
            "odds": {"markets": [
                {"id": "20", "name": "Draw No Bet", "status": 0,
                 "outcomes": {"Home": 1.85, "Away": 3.00}}]}}


COMPLETE_EID = "sr:match:90000001"
INCOMPLETE_EID = "sr:match:90000002"

_GAP_PHRASES = ("missing event", "missing story", "no event record",
                "no story record", "without event", "without story",
                "missing record")


def _gap_recorded(verdict, report):
    """True when the verdict's missing event/story records are
    named for this fixture — on the verdict (flag reasons,
    rationale) or in the merge report (problems/corrections).

    Report items count only when they name THIS fixture (eventId
    or home team): the report is shared across the board, so an
    unscoped scan would credit every verdict with another
    fixture's gap."""
    texts = []
    for val in (verdict or {}).values():
        if isinstance(val, str):
            texts.append(val)
        elif isinstance(val, list):
            texts.extend(x for x in val if isinstance(x, str))
    ident = ((verdict or {}).get("eventId") or "")
    home = (verdict or {}).get("home") or ""
    for key in ("problems", "corrections"):
        for item in (report or {}).get(key) or []:
            item_s = str(item)
            if (ident and ident in item_s) or (home and home in item_s):
                texts.append(item_s)
    blob = " ".join(texts)
    low = blob.lower()
    return bool(any(p in low for p in _GAP_PHRASES))


def _load_merge_main():
    spec = importlib.util.spec_from_file_location(
        "merge_main_worktree", os.path.join(FILES, "merge_main.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestEarlyPassGap(_FlagTest):
    def _run_dir(self):
        tmp = tempfile.mkdtemp(prefix="goat-early-gap-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, "analysis_batches"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "analysis_results"), exist_ok=True)
        for i in range(1, 7):
            with open(os.path.join(tmp, "analysis_batches",
                                   "batch_%d.json" % i), "w") as f:
                json.dump({"eventIds": []}, f)
            with open(os.path.join(tmp, "analysis_results",
                                   "batch_%d.json" % i), "w") as f:
                json.dump({"verdicts": []}, f)
        complete = _early_verdict(COMPLETE_EID, "Blooming Santa Cruz",
                                  "Real Potosi")
        incomplete = _early_verdict(INCOMPLETE_EID,
                                    "CA Nacional Potosi",
                                    "San Antonio Bulo Bulo")
        with open(os.path.join(tmp, "early_verdicts.json"), "w") as f:
            json.dump({"verdicts": [complete, incomplete]}, f)
        with open(os.path.join(tmp, "events.json"), "w") as f:
            json.dump([_early_event(COMPLETE_EID, "Blooming Santa Cruz",
                                    "Real Potosi")], f)
        with open(os.path.join(tmp, "enrichment_v2.json"), "w") as f:
            json.dump({COMPLETE_EID: {
                "pi_ratings": {"pi_home": 0.5, "pi_away": 0.4,
                               "pi_diff": 0.1,
                               "as_of": "2026-12-08"}}}, f)
        with open(os.path.join(tmp, "story_verdicts.json"), "w") as f:
            json.dump({"verdicts": [
                {"eventId": COMPLETE_EID,
                 "story_verdict": {"market": "Draw No Bet",
                                   "outcome": "Home", "confidence": 68.0,
                                   "findings": [], "disagrees": False}}]},
                      f)
        return tmp, complete, incomplete

    def _run_merge_main(self, tmp):
        saved_path = list(sys.path)
        try:
            mm = _load_merge_main()
            mm.RUN = tmp
            rc = mm.main()
        finally:
            sys.path[:] = saved_path
        with open(os.path.join(tmp, "verdicts.json")) as f:
            shipped = {v["eventId"]: v
                       for v in json.load(f)["verdicts"]}
        with open(os.path.join(tmp, "merge_main_report.json")) as f:
            report = json.load(f)
        return rc, shipped, report

    def test_flag_on_incomplete_early_verdict_does_not_ship(self):
        self.set_flag(True)
        tmp, complete, incomplete = self._run_dir()
        rc, shipped, report = self._run_merge_main(tmp)
        # The complete early verdict ships as a SELECTION.
        self.assertIn(COMPLETE_EID, shipped)
        self.assertEqual(shipped[COMPLETE_EID]["verdict"], "SELECTION")
        self.assertFalse(_gap_recorded(shipped[COMPLETE_EID], report))
        # The incomplete one never ships as complete: it is absent,
        # or downgraded from SELECTION, or flagged with the gap
        # named — and the gap is recorded.
        got = shipped.get(INCOMPLETE_EID)
        shipped_complete = got is not None \
            and got.get("verdict") == "SELECTION" \
            and not _gap_recorded(got, report)
        self.assertFalse(
            shipped_complete,
            "flag ON: early verdict %s shipped as a complete "
            "SELECTION with no event or story record (rc=%s)"
            % (INCOMPLETE_EID, rc))
        self.assertTrue(
            got is None or _gap_recorded(got, report)
            or got.get("verdict") != "SELECTION",
            "flag ON: the missing records are not recorded anywhere "
            "for %s (rc=%s)" % (INCOMPLETE_EID, rc))

    def test_flag_off_incomplete_early_verdict_ships(self):
        self.set_flag(False)
        tmp, complete, incomplete = self._run_dir()
        rc, shipped, report = self._run_merge_main(tmp)
        # Today's behaviour, pinned: the incomplete verdict ships
        # as a complete SELECTION in the file — and the run fails
        # on the missing event packet (rc=1), while the missing
        # story record is never mentioned anywhere.
        self.assertIn(INCOMPLETE_EID, shipped)
        self.assertEqual(shipped[INCOMPLETE_EID]["verdict"], "SELECTION")
        self.assertEqual(rc, 1)
        problems = " ".join(report.get("problems") or [])
        self.assertIn("no event packet", problems)
        self.assertFalse(_gap_recorded(shipped[INCOMPLETE_EID], report),
                         "flag OFF: the story gap is somehow recorded "
                         "today — recheck the fixture")
        self.assertIn(COMPLETE_EID, shipped)
        self.assertEqual(shipped[COMPLETE_EID]["verdict"], "SELECTION")


if __name__ == "__main__":
    unittest.main()
