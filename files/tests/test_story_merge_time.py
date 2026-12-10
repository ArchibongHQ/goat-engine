#!/usr/bin/env python3
"""Tests for the story-at-merge-time fix (Option A, Week 2, 8 Dec 2026).

Proves, against goat_merge.apply_story_at_merge + its loaders and
normaliser:
  (a) the normaliser maps all three persisted candidate shapes
      (batches 1-3 raw, batch 5 raw, batch 6 raw) and passes
      decide_pick-shaped inputs (batch 4) through;
  (b) eligibility is recomputed by the decide_pick rule (raw_prob >=
      50, non-Under, not an OR-market "No") — batches 1-3 record
      "eligible" as in_set, which is NOT trusted;
  (c) a story candidate within 5 pts of the pre-story max-EDGE pick
      AND within 5 pts of the published pick swaps the pick, with
      every verdict field updated (market/market_id/specifier/
      outcome/odds/confidence/implied/raw_prob/value_edge/raw_edge/
      edge_basis/breakdown/combined/family/bookAs/flag/p_win/p_draw/
      evaluated_families/pick_changed_from/rationale) and
      decision_reason reading "story breaks the near-tie";
  (d) agreement (story candidate IS the board pick) records applied
      False by design; too-far and not-a-candidate record
      engine_stands via _resolve_story; a G2-block (story within 5
      of pre but >5 below the published pick) keeps the pick with a
      merge-specific reason;
  (e) corners abstention (story has no view on corners) never
      disagrees and never blocks booking;
  (f) Phase 2 (story-first, 10 Dec 2026): the too-far, G2-block,
      swap-field and corners-abstention tests are flag-aware — flag
      OFF pins the behaviour above, flag ON pins the binding re-pick
      (the cap is gone at this site, the corners abstention is
      gone). See test_phase2_story_first_merge.py for the full
      flag-ON suite (live gates, no double-apply, corner wiring).
  (f) a pivoted verdict can still be story-swapped (the batch-time
      pivot is history, not a post-decision replacement);
  (g) swap guards fail closed (cut family, missing market id, missing
      model, missing WEH fields, missing specifier, bad odds, missing
      implied) — the published pick stands, counted;
  (h) missing story file / missing candidates / NO_BET / early
      verdicts are counted no-ops, never failures.
  (i) the apply_story_merge CLI --in-place round trip preserves
      every top-level key of the input doc (date, generated_at_utc,
      run, slip keys) and replaces only the verdicts;
  (j) golden_check.eligible_best accepts both candidate-dump shapes
      (the flat DIAG shape and the branch's merge shape
      {eid: {"model", "cands"}}) — the NE13 collision fix.
"""
import copy
import os
import sys
import unittest
from unittest import mock

FLAG = "GOAT_PHASE2_STORY_FIRST"


def flag_on():
    return mock.patch.dict(os.environ, {FLAG: "1"})


def flag_off():
    return mock.patch.dict(os.environ, {FLAG: ""})

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/: goat_merge, goat_scoring
sys.path.insert(0, HERE)  # tests/: golden_check (NE13 oracle)

import goat_merge as gm
import goat_scoring as gs

MODEL = {"ph": 0.45, "pd": 0.25, "pa": 0.30}


def b1_cand(label, family, market, outcome, edge_cal, raw_pct, imp_pct,
            conf, combined, specifier="", odds=1.80, in_set=True,
            ev=False, raw_edge=None, extra=None):
    """A batches 1-3 raw candidate: fractions + a score dict."""
    c = {"label": label, "family": family, "market": market,
         "market_name": market, "specifier": specifier,
         "outcome": outcome, "odds": odds,
         "raw": raw_pct / 100.0, "not_lose": raw_pct / 100.0,
         "imp": imp_pct / 100.0,
         "edge": raw_edge if raw_edge is not None else raw_pct - imp_pct,
         "ev": ev, "in_set": in_set,
         "score": {"conf": conf, "value_edge": edge_cal, "total": combined,
                   "breakdown": {"edge": 50, "confidence": conf,
                                 "data": 60, "lowvar": 70, "news": 70,
                                 "total": combined}}}
    if extra:
        c.update(extra)
    return c


def b5_cand(family, market, outcome, edge_cal, raw_pct, imp_pct, conf,
            combined, specifier="", odds=1.80, in_set=True,
            direction="goals", is_ev=False, raw_edge=None, extra=None):
    """A batch 5 raw candidate: percents throughout."""
    c = {"family": family, "market": market, "specifier": specifier,
         "outcome": outcome, "odds": odds,
         "raw": raw_pct / 100.0, "raw_pct": raw_pct,
         "lv_pct": raw_pct, "imp": imp_pct / 100.0, "imp_pct": imp_pct,
         "conf": conf, "value_edge": edge_cal,
         "raw_edge": raw_edge if raw_edge is not None else raw_pct - imp_pct,
         "edge_basis": "ev" if is_ev else "implied", "in_set": in_set,
         "direction": direction, "is_ev": is_ev,
         "ev_p_win": raw_pct / 100.0, "ev_p_draw": 0.25, "ev_p_push": 0.0,
         "score_breakdown": {"edge": 50, "confidence": conf, "data": 60,
                             "lowvar": 70, "news": 70, "total": combined},
         "combined_score": combined}
    if extra:
        c.update(extra)
    return c


def b6_cand(family, market, outcome, edge_cal, raw_pct, imp_pct, conf,
            combined, specifier="", odds=1.80, inset=True, under=False,
            ev=False, raw_edge=None, extra=None):
    """A batch 6 raw candidate: raw in percent, imp a fraction."""
    c = {"family": family, "market": market, "market_id": "4242",
         "specifier": specifier, "outcome": outcome, "odds": odds,
         "imp": imp_pct / 100.0, "raw": raw_pct,
         "edge": raw_edge if raw_edge is not None else raw_pct - imp_pct,
         "ev": ev, "under": under, "inset": inset,
         "conf": conf, "value_edge": edge_cal,
         "score_breakdown": {"edge": 50, "confidence": conf, "data": 60,
                             "lowvar": 70, "news": 70, "total": combined},
         "combined": combined}
    if extra:
        c.update(extra)
    return c


def verdict(eid="sr:match:100", market="1X2", outcome="Home", odds=1.80,
            value_edge=2.0, raw_prob=60.0, combined=55.0, family="1x2",
            pivoted=False, verdict_kind="SELECTION", early=False):
    v = {"eventId": eid, "home": "Home FC", "away": "Away FC",
         "league": "Test League", "kickoff_wat": "2026-12-08 15:00",
         "verdict": verdict_kind, "market": market, "market_id": "1001",
         "specifier": "", "outcome": outcome, "odds": odds,
         "confidence": 58.0, "implied_prob": 55.0,
         "value_edge": value_edge, "raw_edge": 5.0,
         "edge_basis": "implied", "rationale": "Engine rationale.",
         "bookAs": {"market_name": market, "specifier": "",
                    "selection_desc": outcome, "market_id": "1001"},
         "flag_for_oddsportal": False,
         "evaluated_families": {
             "1x2": {"selected": family == "1x2", "reason": "1X2 line.",
                     "combined_score": combined if family == "1x2" else 40.0},
             "totals": {"selected": family == "totals",
                        "reason": "Totals line.",
                        "combined_score": combined if family == "totals" else 50.0},
             "double_chance": {"selected": family == "double_chance",
                               "reason": "DC line.", "combined_score": 45.0},
             "corners": {"selected": family == "corners",
                         "reason": "Corners line.", "combined_score": 30.0}},
         "score_breakdown": {"edge": 50, "confidence": 58.0, "data": 60,
                             "lowvar": 70, "news": 70, "total": combined},
         "combined_score": combined, "p_win": 0.45, "p_draw": 0.25,
         "pivoted": pivoted, "thin_data": False, "previews_found": 3,
         "level": "Senior", "market_family": family,
         "original_under_market": "Over/Under Under 2.5" if pivoted else None}
    if early:
        v["early_pass_done"] = True
    return v


def story(market, outcome):
    return {"market": market, "outcome": outcome, "confidence": 62.0,
            "findings": [], "disagrees": True}


def event_with(market, outcome, odds, mid="4242"):
    return {"eventId": "sr:match:100",
            "odds": {"markets": [{"id": mid, "name": market,
                                  "outcomes": {outcome: odds}}]}}


def apply_one(v, story_verdict, entry, event=None):
    by_batch = {1: {"sr:match:100": entry}}
    rep = gm.apply_story_at_merge(
        [v], {"sr:match:100": story_verdict}, by_batch,
        events_by_id={"sr:match:100": event} if event else {},
        decide_pick=gs.decide_pick,
        final_story_flags=gs.final_story_flags)
    return rep


class TestNormaliseCandidates(unittest.TestCase):
    def test_b1_raw_shape(self):
        c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                    0.5, 58.0, 52.0, 60.0, 52.0)
        dp, model = gm.normalise_candidates(
            {"model": MODEL, "cands": [c]})
        self.assertEqual(len(dp), 1)
        d = dp[0]
        self.assertEqual(d["edge"], 0.5)
        self.assertEqual(d["raw_prob"], 58.0)
        self.assertEqual(d["implied_prob"], 52.0)
        self.assertEqual(d["confidence"], 60.0)
        self.assertEqual(d["combined_score"], 52.0)
        self.assertTrue(d["eligible"])
        self.assertIs(d["ref"], c)
        self.assertEqual(model, MODEL)

    def test_b1_eligible_recomputed_not_in_set(self):
        # in_set True but raw_prob 40 < 50: decide_pick-ineligible.
        # Batches 1-3 record "eligible" as in_set; the merge must NOT
        # trust it.
        c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                    12.0, 40.0, 30.0, 55.0, 60.0, in_set=True)
        c["eligible"] = True  # what the batch recorded (in_set)
        dp, _ = gm.normalise_candidates({"model": MODEL, "cands": [c]})
        self.assertFalse(dp[0]["eligible"])

    def test_b5_raw_shape_and_under_direction(self):
        over = b5_cand("totals", "Over/Under", "Over 2.5",
                       1.0, 58.0, 52.0, 60.0, 52.0)
        under = b5_cand("totals", "Over/Under", "Under 2.5",
                        9.0, 62.0, 50.0, 60.0, 55.0, direction="under")
        dp, _ = gm.normalise_candidates(
            {"model": MODEL, "cands": [over, under]})
        self.assertEqual(len(dp), 2)
        self.assertEqual(dp[0]["raw_prob"], 58.0)
        self.assertTrue(dp[0]["eligible"])
        self.assertFalse(dp[1]["eligible"])  # direction == under

    def test_b6_raw_shape(self):
        c = b6_cand("totals", "Over/Under", "Over 2.5",
                    0.5, 58.0, 52.0, 60.0, 52.0)
        dp, model = gm.normalise_candidates(
            {"ph": 0.45, "pd": 0.25, "pa": 0.30, "cands": [c]})
        self.assertEqual(dp[0]["edge"], 0.5)
        self.assertEqual(dp[0]["raw_prob"], 58.0)  # already percent
        self.assertEqual(dp[0]["implied_prob"], 52.0)
        self.assertEqual(model, MODEL)

    def test_b4_dp_shaped_passthrough(self):
        raw = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                      0.5, 58.0, 52.0, 60.0, 52.0)
        dp_in = {"key": 0, "edge": 0.5, "raw_prob": 58.0, "eligible": True,
                 "market": "Over/Under", "outcome": "Over 2.5",
                 "label": "Over 2.5", "ref": raw}
        dp, _ = gm.normalise_candidates(
            {"model": MODEL, "cands": [dp_in]})
        self.assertEqual(len(dp), 1)
        self.assertEqual(dp[0]["edge"], 0.5)
        self.assertTrue(dp[0]["eligible"])  # recorded value kept
        self.assertEqual(dp[0]["confidence"], 60.0)  # filled from ref
        self.assertEqual(dp[0]["combined_score"], 52.0)
        self.assertEqual(dp[0]["family"], "totals")

    def test_btts_alias_matches_gg_ng(self):
        c = b1_cand("BTTS Yes", "btts", "GG/NG", "Yes",
                    1.0, 58.0, 52.0, 60.0, 52.0)
        dp, _ = gm.normalise_candidates({"model": MODEL, "cands": [c]})
        self.assertTrue(gm._story_matches(dp[0], story("BTTS", "Yes")))

    def test_or_market_no_excluded(self):
        # Real " Or " market name (live inventory: "Home Team Or
        # GG/NG", "Draw Or GG/NG", ...). The "No" complement is
        # never a pick.
        c = b5_cand("result_and_totals", "Home Team Or GG/NG", "No",
                    5.0, 70.0, 60.0, 65.0, 55.0)
        dp, _ = gm.normalise_candidates({"model": MODEL, "cands": [c]})
        self.assertFalse(dp[0]["eligible"])

    def test_unrecognised_shape_dropped(self):
        dp, _ = gm.normalise_candidates(
            {"model": MODEL, "cands": [{"weird": True}]})
        self.assertEqual(dp, [])


class TestPWinOrientation(unittest.TestCase):
    def test_dc_draw_or_away_is_pa(self):
        self.assertEqual(
            gm._p_win_for_pick({"family": "double_chance",
                                "outcome": "Draw or Away"}, MODEL), 0.30)

    def test_dc_home_or_away_is_ph(self):
        self.assertEqual(
            gm._p_win_for_pick({"family": "double_chance",
                                "outcome": "Home or Away"}, MODEL), 0.45)

    def test_away_outcome_is_pa(self):
        self.assertEqual(
            gm._p_win_for_pick({"family": "1x2", "market": "1X2",
                                "outcome": "Away"}, MODEL), 0.30)

    def test_totals_anchor_is_ph(self):
        self.assertEqual(
            gm._p_win_for_pick({"family": "totals", "market": "Over/Under",
                                "outcome": "Over 2.5"}, MODEL), 0.45)


class TestMarketIdLookup(unittest.TestCase):
    def test_prefers_outcome_match(self):
        ev = {"eventId": "sr:match:100", "odds": {"markets": [
            {"id": "11", "name": "Over/Under",
             "outcomes": {"Over 1.5": 1.20, "Under 1.5": 4.50}},
            {"id": "22", "name": "Over/Under",
             "outcomes": {"Over 2.5": 1.90, "Under 2.5": 1.95}}]}}
        self.assertEqual(
            gm._market_id_from_event(ev, "Over/Under", "Over 2.5", 1.90),
            "22")

    def test_missing_market_is_none(self):
        self.assertIsNone(gm._market_id_from_event(
            event_with("Over/Under", "Over 2.5", 1.90),
            "Double Chance", "Home or Draw", 1.30))


class TestSwap(unittest.TestCase):
    def _swap_fixture(self):
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        third = b1_cand("DC 1X", "double_chance", "Double Chance",
                        "Home or Draw", -3.0, 70.0, 68.0, 62.0, 45.0,
                        odds=1.30)
        v = verdict()
        entry = {"model": MODEL, "cands": [board, story_c, third]}
        return v, entry

    def test_swap_updates_every_field(self):
        # Flag OFF: the near-tie swap, as before. Flag ON (Phase 2,
        # story-first): the same fixture swaps via the binding
        # re-pick instead — every field updates the same way, but the
        # recorded reason is the binding reason, not the near-tie one.
        for flag_ctx, binding in ((flag_off(), False), (flag_on(), True)):
            with flag_ctx:
                v, entry = self._swap_fixture()
                rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                                event_with("Over/Under", "Over 2.5", 1.90))
                self.assertEqual(rep["counts"]["swaps"], 1)
                self.assertEqual(v["market"], "Over/Under")
                self.assertEqual(v["outcome"], "Over 2.5")
                self.assertEqual(v["market_id"], "4242")  # from the event lookup
                self.assertEqual(v["odds"], 1.90)
                self.assertEqual(v["confidence"], 60.0)
                self.assertEqual(v["implied_prob"], 52.0)
                self.assertEqual(v["raw_prob"], 58.0)
                self.assertEqual(v["value_edge"], 0.5)
                self.assertEqual(v["combined_score"], 52.0)
                self.assertEqual(v["market_family"], "totals")
                self.assertEqual(v["bookAs"], {"market_name": "Over/Under",
                                               "specifier": "",
                                               "selection_desc": "Over 2.5",
                                               "market_id": "4242"})
                self.assertFalse(v["flag_for_oddsportal"])
                self.assertEqual(v["p_win"], 0.45)
                self.assertEqual(v["p_draw"], 0.25)
                self.assertEqual(v["pick_changed_from"], "1X2 Home")
                self.assertTrue(v["story_applied"])
                self.assertFalse(v["story_disagrees"])
                self.assertTrue(v["story_candidate_found"])
                ef = v["evaluated_families"]
                self.assertTrue(ef["totals"]["selected"])
                self.assertEqual(ef["totals"]["combined_score"], 52.0)
                self.assertFalse(ef["1x2"]["selected"])
                self.assertEqual(len(rep["counts"]["swapped"]), 1)
                self.assertEqual(rep["counts"]["swapped"][0]["from"], "1X2 Home")
                self.assertEqual(rep["counts"]["swapped"][0]["to"],
                                 "Over/Under Over 2.5")
                if binding:
                    self.assertEqual(rep["counts"]["story_first_binds"], 1)
                    self.assertIn("story-first", v["decision_reason"])
                    self.assertIn("Story pick binds", v["rationale"])
                    self.assertNotIn("near-tie", v["rationale"])
                else:
                    self.assertEqual(
                        rep["counts"].get("story_first_binds"), 0)
                    self.assertIn("story breaks the near-tie",
                                  v["decision_reason"])
                    self.assertIn("Story verdict broke a value near-tie",
                                  v["rationale"])

    def test_swap_uses_candidate_market_id_when_present(self):
        v, entry = self._swap_fixture()
        entry["cands"][1]["market_id"] = "777"
        rep = apply_one(v, story("Over/Under", "Over 2.5"), entry)
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(v["market_id"], "777")

    def test_agreement_records_applied_false_by_design(self):
        board = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                        2.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        other = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        0.5, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        v = verdict(market="Over/Under", outcome="Over 2.5", odds=1.90,
                    value_edge=2.0, family="totals")
        entry = {"model": MODEL, "cands": [board, other]}
        rep = apply_one(v, story("Over/Under", "Over 2.5"), entry)
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"]["story_agrees_with_board"], 1)
        self.assertFalse(v["story_applied"])
        self.assertFalse(v["story_disagrees"])
        self.assertEqual(v["market"], "Over/Under")  # unchanged
        self.assertIsNone(v.get("pick_changed_from"))

    def test_too_far_records_engine_stands(self):
        # Flag OFF: the story pick is 13 points behind, so the
        # max-EDGE pick stands, recorded as engine_stands. Flag ON
        # (Phase 2, story-first): the cap is gone, so the story pick
        # binds and ships instead.
        for flag_ctx, binding in ((flag_off(), False), (flag_on(), True)):
            with flag_ctx:
                board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                                8.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
                story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                                  -5.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
                v = verdict(value_edge=8.0)
                entry = {"model": MODEL, "cands": [board, story_c]}
                rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                                event_with("Over/Under", "Over 2.5", 1.90)
                                if binding else None)
                if binding:
                    self.assertEqual(rep["counts"]["swaps"], 1)
                    self.assertEqual(rep["counts"]["story_first_binds"], 1)
                    self.assertEqual(rep["counts"].get("story_too_far"), 0)
                    self.assertEqual(v["market"], "Over/Under")
                    self.assertTrue(v["story_applied"])
                    self.assertFalse(v["story_disagrees"])
                    self.assertIsNone(gm._resolve_story(v))
                else:
                    self.assertEqual(rep["counts"]["swaps"], 0)
                    self.assertEqual(rep["counts"]["story_too_far"], 1)
                    self.assertEqual(rep["counts"]["engine_stands"], 1)
                    self.assertTrue(v["story_disagrees"])
                    self.assertFalse(v["story_applied"])
                    self.assertEqual(v["story_pick"]["market"], "Over/Under")
                    self.assertEqual(v["story_pick"]["outcome"], "Over 2.5")
                    self.assertTrue(v["story_resolution_reason"])
                    self.assertEqual(v["market"], "1X2")  # unchanged
                    # _resolve_story (runs in normalise_board after this) records it.
                    self.assertTrue(
                        gm._resolve_story(v).startswith("engine_stands:"))

    def test_not_a_candidate_records_engine_stands(self):
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        v = verdict()
        entry = {"model": MODEL, "cands": [board]}
        rep = apply_one(v, story("BTTS", "Yes"), entry)
        self.assertEqual(rep["counts"]["story_not_a_candidate"], 1)
        self.assertFalse(v["story_candidate_found"])
        self.assertTrue(v["story_disagrees"])
        self.assertEqual(v["story_pick"]["market"], "BTTS")
        self.assertTrue(gm._resolve_story(v).startswith("engine_stands:"))

    def test_g2_block_keeps_published_pick(self):
        # Batches 1-3 drift: the board pick is the max in_set edge
        # (+12, raw 45%) while decide_pick's pre is +6. The story
        # candidate (+2) is within 5 of pre (G1 passes) but >5 below
        # the published pick (G2 fails). Flag OFF: the published pick
        # stands. Flag ON (Phase 2, story-first): the G2 guard is
        # gone with the cap, so the story pick binds and ships.
        for flag_ctx, binding in ((flag_off(), False), (flag_on(), True)):
            with flag_ctx:
                board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                                12.0, 45.0, 30.0, 55.0, 60.0, odds=1.60)
                pre = b1_cand("1X2 Away", "1x2", "1X2", "Away",
                              6.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
                story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                                  2.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
                v = verdict(market="1X2", outcome="Home",
                            odds=1.60, value_edge=12.0, raw_prob=45.0,
                            combined=60.0, family="1x2")
                entry = {"model": MODEL, "cands": [board, pre, story_c]}
                rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                                event_with("Over/Under", "Over 2.5", 1.90)
                                if binding else None)
                if binding:
                    self.assertEqual(rep["counts"]["swaps"], 1)
                    self.assertEqual(rep["counts"]["story_first_binds"], 1)
                    self.assertEqual(rep["counts"].get("g2_blocked"), 0)
                    self.assertEqual(v["market"], "Over/Under")
                    self.assertTrue(v["story_applied"])
                    self.assertFalse(v["story_disagrees"])
                else:
                    self.assertEqual(rep["counts"]["swaps"], 0)
                    self.assertEqual(rep["counts"]["g2_blocked"], 1)
                    self.assertEqual(rep["counts"]["pre_mismatch"], 1)
                    self.assertEqual(v["market"], "1X2")
                    self.assertIn("below the published pick", v["decision_reason"])
                    self.assertTrue(v["story_disagrees"])
                    self.assertTrue(gm._resolve_story(v).startswith("engine_stands:"))

    def test_corners_abstention_never_disagrees(self):
        # Flag OFF (fix round 3, C9): a corners pick vs a non-corners
        # story market is an abstention, never a disagreement, and
        # never blocks booking. Flag ON (Phase 2, story-first): the
        # abstention is gone — the story pick is an eligible
        # candidate, so it binds over the corners board pick.
        for flag_ctx, binding in ((flag_off(), False), (flag_on(), True)):
            with flag_ctx:
                board = b1_cand("Corners Over", "corners",
                                "Home Team Total Corners", "Over 4.5",
                                8.0, 60.0, 30.0, 55.0, 60.0, odds=2.10)
                story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                                  -5.0, 58.0, 52.0, 60.0, 52.0, odds=1.90)
                v = verdict(market="Home Team Total Corners", outcome="Over 4.5",
                            odds=2.10, value_edge=8.0, family="corners")
                entry = {"model": MODEL, "cands": [board, story_c]}
                rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                                event_with("Over/Under", "Over 2.5", 1.90)
                                if binding else None)
                if binding:
                    self.assertEqual(rep["counts"]["swaps"], 1)
                    self.assertEqual(rep["counts"]["story_first_binds"], 1)
                    self.assertEqual(rep["counts"].get("abstentions"), 0)
                    self.assertFalse(v["story_abstains"])
                    self.assertFalse(v["story_disagrees"])
                    self.assertEqual(v["market"], "Over/Under")
                    self.assertIsNone(gm._resolve_story(v))
                else:
                    self.assertEqual(rep["counts"]["abstentions"], 1)
                    self.assertTrue(v["story_abstains"])
                    self.assertFalse(v["story_disagrees"])
                    self.assertNotIn("story_pick", v)
                    self.assertEqual(gm._resolve_story(v),
                                     "story_abstains:corners_no_view")

    def test_pivoted_verdict_can_still_swap(self):
        v, entry = self._swap_fixture()
        v["pivoted"] = True
        v["original_under_market"] = "Over/Under Under 2.5"
        rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                        event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertTrue(v["story_applied"])
        # The batch-time pivot is history, preserved on the verdict.
        self.assertTrue(v["pivoted"])
        self.assertEqual(v["original_under_market"],
                         "Over/Under Under 2.5")

    def test_weh_fields_copied_on_swap(self):
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        weh = b1_cand("Win Either Half Home", "halves",
                      "Win Either Half", "Home",
                      0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90,
                      extra={"p_win_h1": 0.34, "p_win_h2": 0.55,
                             "p_win_match": 0.62})
        v = verdict()
        entry = {"model": MODEL, "cands": [board, weh]}
        rep = apply_one(
            v, story("Win Either Half", "Home"), entry,
            event_with("Win Either Half", "Home", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(v["p_win_h1"], 0.34)
        self.assertEqual(v["p_win_h2"], 0.55)
        self.assertEqual(v["p_win_match"], 0.62)

    def test_swap_rewrites_rule17_ban_note_on_new_family(self):
        # Fix 9 interaction: the batch's btts reason notes the
        # Under-direction side as "banned by rule 17", which
        # _best_pick reads as "family has no eligible line" — a
        # merge PROBLEM on the swapped verdict. The swap must
        # restate the family reason so the selected (non-Under)
        # line is eligible, keeping the rule-17 fact.
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        story_c = b1_cand("BTTS Yes", "btts", "GG/NG", "Yes",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        v = verdict()
        v["evaluated_families"]["btts"] = {
            "selected": False,
            "reason": "Model BTTS Yes 66.1%. BTTS Yes @1.55 P 66.1% "
                      "imp 58.7% Not selected; BTTS No is "
                      "Under-direction, banned by rule 17.",
            "combined_score": 60.7}
        entry = {"model": MODEL, "cands": [board, story_c]}
        rep = apply_one(v, story("GG/NG", "Yes"), entry,
                        event_with("GG/NG", "Yes", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        reason = v["evaluated_families"]["btts"]["reason"]
        self.assertNotIn("banned by rule 17", reason.lower())
        self.assertIn("SELECTED at merge by the story", reason)
        self.assertIn("Model BTTS Yes 66.1%", reason)  # rest kept
        self.assertIn("remain excluded under rule 17", reason)
        # And fix 9 now passes on the swapped verdict.
        problems, _flags = gm._best_pick(v)
        self.assertEqual(problems, [])

    def test_swap_within_same_family_keeps_selected_true(self):
        board = b1_cand("DC 1X", "double_chance", "Double Chance",
                        "Home or Draw", 2.0, 70.0, 68.0, 62.0, 45.0,
                        odds=1.30)
        story_c = b1_cand("DC X2", "double_chance", "Double Chance",
                          "Draw or Away", 0.5, 72.0, 70.0, 63.0, 44.0,
                          odds=1.35)
        v = verdict(market="Double Chance", outcome="Home or Draw",
                    odds=1.30, value_edge=2.0, family="double_chance")
        entry = {"model": MODEL, "cands": [board, story_c]}
        rep = apply_one(v, story("Double Chance", "Draw or Away"), entry,
                        event_with("Double Chance", "Draw or Away", 1.35))
        self.assertEqual(rep["counts"]["swaps"], 1)
        ef = v["evaluated_families"]["double_chance"]
        self.assertTrue(ef["selected"])
        self.assertNotIn("Deselected at merge", ef["reason"])
        self.assertIn("SELECTED at merge by the story", ef["reason"])


class TestSwapGuards(unittest.TestCase):
    def _base(self, story_c, board_edge=2.0):
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        board_edge, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        return board, {"model": MODEL, "cands": [board, story_c]}

    def test_cut_family_blocked(self):
        # cards_shots_fouls_offsides is the CUT family (F-228):
        # recorded, never selected. A story candidate on a cut family
        # cannot swap in. (asian_totals used to be the example here;
        # Phase 1 moved it CUT -> WHITELIST, so it can swap in now —
        # see test_asian_totals_now_swaps_in below.)
        story_c = b1_cand("Over 2.5 Bookings", "cards_shots_fouls_offsides",
                          "Total Bookings", "Over 2.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        board, entry = self._base(story_c)
        v = verdict()
        rep = apply_one(v, story("Total Bookings", "Over 2.5"), entry)
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"].get("swap_blocked_cut_family"), 1)
        self.assertEqual(v["market"], "1X2")

    def test_asian_totals_now_swaps_in(self):
        # Phase 1 (10 Dec 2026): asian_totals moved CUT -> WHITELIST,
        # so a story candidate on it is no longer blocked by the cut
        # guard and swaps in like any other whitelist family.
        story_c = b1_cand("Asian Over 2.25", "asian_totals",
                          "Asian Total Goals", "Over 2.25",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        board, entry = self._base(story_c)
        v = verdict()
        v["evaluated_families"]["asian_totals"] = {
            "selected": False, "reason": "Asian Total line.",
            "combined_score": 52.0}
        rep = apply_one(v, story("Asian Total Goals", "Over 2.25"), entry,
                        event_with("Asian Total Goals", "Over 2.25", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 1)
        self.assertEqual(rep["counts"].get("swap_blocked_cut_family"), None)
        self.assertEqual(v["market"], "Asian Total Goals")

    def test_missing_market_id_blocked(self):
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        board, entry = self._base(story_c)
        v = verdict()
        # No event at all: no _mid on the candidate, no lookup.
        rep = apply_one(v, story("Over/Under", "Over 2.5"), entry)
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"].get("swap_blocked_no_market_id"), 1)

    def test_missing_model_blocked(self):
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        v = verdict()
        rep = apply_one(v, story("Over/Under", "Over 2.5"),
                        {"cands": [board, story_c]},  # no model triple
                        event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"].get("swap_blocked_no_model"), 1)

    def test_weh_missing_fields_blocked(self):
        story_c = b1_cand("Win Either Half Home", "halves",
                          "Win Either Half", "Home",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        board, entry = self._base(story_c)
        v = verdict()
        rep = apply_one(v, story("Win Either Half", "Home"), entry,
                        event_with("Win Either Half", "Home", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(
            rep["counts"].get("swap_blocked_missing_weh_fields"), 1)

    def test_missing_implied_blocked(self):
        story_c = b1_cand("Over 2.5", "totals", "Over/Under", "Over 2.5",
                          0.5, 58.0, 52.0, 60.0, 52.0, odds=1.90)
        del story_c["imp"]
        board, entry = self._base(story_c)
        v = verdict()
        rep = apply_one(v, story("Over/Under", "Over 2.5"), entry,
                        event_with("Over/Under", "Over 2.5", 1.90))
        self.assertEqual(rep["counts"]["swaps"], 0)
        self.assertEqual(rep["counts"].get("swap_blocked_no_implied"), 1)


class TestSkipsAndLoaders(unittest.TestCase):
    def test_no_decide_pick_is_counted_noop(self):
        v = verdict()
        rep = gm.apply_story_at_merge([v], {"sr:match:100": story(
            "Over/Under", "Over 2.5")}, {1: {}}, decide_pick=None,
            final_story_flags=None)
        self.assertEqual(rep["status"], "no_decide_pick")
        self.assertEqual(v["market"], "1X2")

    def test_no_story_verdicts_is_counted_noop(self):
        v = verdict()
        rep = gm.apply_story_at_merge(
            [v], {}, {1: {}}, decide_pick=gs.decide_pick,
            final_story_flags=gs.final_story_flags,
            story_status="no_story_file")
        self.assertEqual(rep["status"], "no_story_verdicts")
        self.assertEqual(v["market"], "1X2")

    def test_no_bet_and_early_skipped(self):
        nb = verdict(verdict_kind="NO_BET")
        early = verdict(early=True)
        board = b1_cand("1X2 Home", "1x2", "1X2", "Home",
                        2.0, 60.0, 55.0, 58.0, 55.0, odds=1.80)
        entry = {"model": MODEL, "cands": [board]}
        rep = gm.apply_story_at_merge(
            [nb, early], {"sr:match:100": story("Over/Under", "Over 2.5")},
            {1: {"sr:match:100": entry}}, decide_pick=gs.decide_pick,
            final_story_flags=gs.final_story_flags)
        self.assertEqual(rep["counts"]["skipped_no_bet"], 1)
        self.assertEqual(rep["counts"]["skipped_early"], 1)
        self.assertEqual(rep["counts"]["swaps"], 0)

    def test_no_candidates_counted(self):
        v = verdict()
        rep = gm.apply_story_at_merge(
            [v], {"sr:match:100": story("Over/Under", "Over 2.5")}, {},
            decide_pick=gs.decide_pick,
            final_story_flags=gs.final_story_flags)
        self.assertEqual(rep["counts"]["no_candidates"], 1)
        self.assertEqual(v["market"], "1X2")

    def test_load_story_verdicts_shapes(self):
        import json
        import tempfile
        doc = {"verdicts": [
            {"eventId": "sr:match:1",
             "story_verdict": {"market": "Over/Under", "outcome": "Over 2.5",
                               "eventId": "sr:match:1"}},
            {"eventId": "sr:match:2", "market": "1X2", "outcome": "Home"}]}
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as f:
            json.dump(doc, f)
            path = f.name
        by_eid, status = gm.load_story_verdicts(path)
        self.assertEqual(status, "ok")
        self.assertEqual(by_eid["sr:match:1"]["market"], "Over/Under")
        self.assertEqual(by_eid["sr:match:2"]["market"], "1X2")
        os.unlink(path)
        by_eid, status = gm.load_story_verdicts("/nonexistent/x.json")
        self.assertEqual(status, "no_story_file")
        self.assertEqual(by_eid, {})

    def test_load_batch_candidates_missing(self):
        by_eid, status = gm.load_batch_candidates("/nonexistent", 1)
        self.assertEqual(status, "missing")


class TestGoldenCheckNormalise(unittest.TestCase):
    """golden_check.eligible_best on both candidate-dump shapes.

    The branch's _write_candidates runs AFTER golden_check's injected
    DIAG dump, so the file on disk after a branch run is the merge
    shape ({eid: {"model", "cands"}}), not the flat shape. The
    oracle must read either — these tests pin the normaliser.
    """

    def test_flat_list_passthrough(self):
        import golden_check
        cands = [{"family": "totals", "in_set": True, "total": 55.0,
                  "not_lose": 0.60, "market_name": "Over/Under",
                  "outcome": "Over 2.5", "value_edge": 2.0}]
        self.assertEqual(
            golden_check.eligible_best("batch_4", cands, "totals"), 55.0)

    def test_batch4_merge_shape_projects_ref(self):
        import golden_check
        raw = {"family": "totals", "in_set": True,
               "score": {"total": 55.0, "value_edge": 2.0},
               "not_lose": 0.60, "market_name": "Over/Under",
               "outcome": "Over 2.5"}
        entry = {"model": MODEL,
                 "cands": [{"key": 0, "edge": 2.0, "raw_prob": 60.0,
                            "eligible": True, "market": "Over/Under",
                            "outcome": "Over 2.5", "label": "Over 2.5",
                            "ref": raw}]}
        self.assertEqual(
            golden_check.eligible_best("batch_4", entry, "totals"), 55.0)

    def test_batch5_merge_shape_unwraps(self):
        import golden_check
        entry = {"model": MODEL,
                 "cands": [{"family": "totals", "raw_pct": 60.0,
                            "direction": "goals", "combined_score": 55.0,
                            "market": "Over/Under", "outcome": "Over 2.5",
                            "value_edge": 2.0}]}
        self.assertEqual(
            golden_check.eligible_best("batch_5", entry, "totals"), 55.0)


class TestCliInPlace(unittest.TestCase):
    """apply_story_merge --in-place preserves the input doc's keys."""

    def test_in_place_preserves_top_level_keys(self):
        import json
        import tempfile
        import apply_story_merge
        doc = {"date": "2026-12-08",
               "generated_at_utc": "2026-12-08T02:30:00Z",
               "run": "2026-12-08", "verdicts": [verdict()],
               "strongest_5": ["sr:match:100"]}
        with tempfile.TemporaryDirectory() as d:
            vpath = os.path.join(d, "verdicts.json")
            spath = os.path.join(d, "story_verdicts.json")
            with open(vpath, "w") as f:
                json.dump(doc, f)
            with open(spath, "w") as f:
                json.dump({"verdicts": [{"eventId": "sr:match:100",
                                         "market": "1X2",
                                         "outcome": "Home"}]}, f)
            argv = ["apply_story_merge", "--verdicts", vpath,
                    "--story-verdicts", spath,
                    "--candidates-dir", os.path.join(d, "analysis_results"),
                    "--in-place"]
            old_argv = sys.argv
            try:
                sys.argv = argv
                rc = apply_story_merge.main()
            finally:
                sys.argv = old_argv
            self.assertEqual(rc, 0)
            with open(vpath) as f:
                out = json.load(f)
            self.assertEqual(out["date"], "2026-12-08")
            self.assertEqual(out["generated_at_utc"], "2026-12-08T02:30:00Z")
            self.assertEqual(out["run"], "2026-12-08")
            self.assertEqual(out["strongest_5"], ["sr:match:100"])
            self.assertEqual(len(out["verdicts"]), 1)
            self.assertEqual(out["verdicts"][0]["market"], "1X2")


if __name__ == "__main__":
    unittest.main()
