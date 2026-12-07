#!/usr/bin/env python3
"""Slice-A tests: weekly-review fixes 1-6 + 12 (6 Dec 2026).

Peter approved all 12 recommendations on 6 Dec 2026 ~09:47 WAT.
This file pins the engine half (items 1-6 + 12).

Run from files/tests:
    python3 -m unittest test_weekly_review_slice_a -v
Stdlib only; synthetic verdicts/candidates throughout — no live files,
no run folders, no booking.
"""
import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

import goat_scoring as gs


def _staging_model_core():
    """model_core loaded explicitly from the files/ dir (the tests dir's parent).

    A plain ``import model_core`` can resolve to the LIVE copy: other
    test modules import tier1_ratings, which puts the live files dir
    first on sys.path, and a cached live model_core then shadows the
    repo one (pre-existing discover-mode artifact — the original
    slice-A dir fails the same two table tests under discover for
    this reason). Loading from the file path is immune to it.
    """
    import importlib.util
    path = os.path.join(os.path.dirname(HERE), "model_core.py")
    spec = importlib.util.spec_from_file_location(
        "model_core_staging", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


model_core = _staging_model_core()
# goal_verifier_evidence BEFORE slip_builder: importing slip_builder
# pulls in tier1_ratings, whose line 52 hardcodes the LIVE files dir
# onto sys.path[0] — any module imported after that resolves live,
# not repo. Importing the repo verifier first pins it in
# sys.modules, so the later poisoned path cannot shadow it.
import goal_verifier_evidence as ge
import slip_builder as sb

CFG = sb.load_config(os.path.join(STAGE, "slips_config.json"))


def _cand(market, edge, raw_prob=80.0, eligible=True, raw_edge=None,
          label=None, ref=None):
    """A decide_pick candidate. edge is the CALIBRATED edge; raw_edge
    is passed explicitly unless ref carries it (driver convention)."""
    c = {"key": 0, "edge": edge, "raw_prob": raw_prob,
         "eligible": eligible, "market": market,
         "outcome": "Over 3.5", "label": label or market, "ref": ref}
    if raw_edge is not None:
        c["raw_edge"] = raw_edge
    return c


def _verdict(eid, market, outcome, odds, value_edge, family=None,
             combined=60.0, raw_edge=None):
    """A minimal KEEP/SUPPORTED verdict for the slip builder."""
    return {"eventId": eid, "verdict": "SELECTION", "market": market,
            "outcome": outcome, "odds": odds, "value_edge": value_edge,
            "raw_edge": raw_edge, "combined_score": combined,
            "confidence": 60.0, "market_family": family,
            "kickoff_wat": "2026-12-05 19:00:00+01:00",
            "goal_verifier": {"action": "KEEP",
                              "evidence_audit": {"verdict": "SUPPORTED"}}}


class TestItem1CornersLeanOnly(unittest.TestCase):
    def test_weak_corners_pick_loses_to_goals_pick(self):
        # Corners raw edge +7.9 (< +8) with the best calibrated edge
        # must NOT be selected; the goals line wins.
        cands = [
            _cand("Corners", edge=12.0, raw_edge=7.9),
            _cand("Over/Under", edge=5.0, raw_edge=2.0),
        ]
        d = gs.decide_pick(cands)
        self.assertEqual(d["pick"]["market"], "Over/Under")

    def test_strong_corners_pick_survives(self):
        cands = [
            _cand("Corners", edge=12.0, raw_edge=8.0),
            _cand("Over/Under", edge=5.0, raw_edge=2.0),
        ]
        d = gs.decide_pick(cands)
        self.assertEqual(d["pick"]["market"], "Corners")

    def test_raw_edge_from_ref_batch_convention(self):
        # batch1-4/6/early drivers carry the raw edge as ref["edge"].
        ref = {"edge": 4.0, "family": "corners"}
        cands = [_cand("Corners", edge=12.0, ref=ref),
                 _cand("Over/Under", edge=5.0, raw_edge=2.0)]
        self.assertEqual(gs.decide_pick(cands)["pick"]["market"],
                         "Over/Under")

    def test_raw_edge_from_ref_batch5_convention(self):
        ref = {"raw_edge": 9.0, "family": "corners"}
        cands = [_cand("Corners", edge=12.0, ref=ref),
                 _cand("Over/Under", edge=5.0, raw_edge=2.0)]
        self.assertEqual(gs.decide_pick(cands)["pick"]["market"],
                         "Corners")

    def test_all_weak_corners_means_no_pick(self):
        cands = [_cand("Corners", edge=12.0, raw_edge=3.0)]
        d = gs.decide_pick(cands)
        self.assertIsNone(d["pick"])
        self.assertIn("corners lean-only", d["reason"])

    def test_corners_detected_via_label_when_market_none(self):
        # The early driver passes market=None; the label is the signal.
        cands = [_cand(None, edge=12.0, raw_edge=3.0,
                       label="Corners Home Over 3.5"),
                 _cand("Over/Under", edge=5.0, raw_edge=2.0)]
        self.assertEqual(gs.decide_pick(cands)["pick"]["market"],
                         "Over/Under")

    def test_non_corners_unaffected_by_gate(self):
        cands = [_cand("Over/Under", edge=-1.0, raw_edge=-9.0)]
        d = gs.decide_pick(cands)
        self.assertIsNotNone(d["pick"])

    def test_tier2_excludes_corners_but_lottery_keeps_them(self):
        # Ten eligible legs: 5 corners (top combined scores) + 5 goals.
        # The live config's lottery ticket is goals-only, so corners
        # legs cannot reach Tier 2 through it today — the Tier 2
        # filter below is defence-in-depth. To prove the filter
        # itself, this test widens the ticket to every family (a
        # config change that must NOT leak corners into Tier 2):
        # the ticket then takes all 10, hundred_odds must take only
        # the 5 goals legs and record the exclusion.
        cfg = copy.deepcopy(CFG)
        for cat in cfg["categories"]:
            if cat["name"] == "lottery_ticket":
                cat["build"]["family"] = None
        verdicts = []
        for i in range(5):
            verdicts.append(_verdict(
                "sr:match:c%d" % i, "Corners", "Home Over 3.5", 1.50,
                10.0, family="corners", combined=90.0 - i))
        for i in range(5):
            verdicts.append(_verdict(
                "sr:match:g%d" % i, "Over/Under", "Over 1.5", 1.30,
                10.0, family="totals", combined=50.0 - i))
        out = sb.build_slips(verdicts, cfg=cfg)
        ticket = out["lottery_ticket"]["legs"]
        self.assertEqual(len(ticket), 10)
        self.assertEqual(
            sum(1 for v in ticket if v["market"] == "Corners"), 5)
        hundred = out["hundred_odds"]["legs"]
        self.assertTrue(all(v["market"] != "Corners" for v in hundred))
        self.assertEqual(len(hundred), 5)
        self.assertTrue(any("corners lean-only" in (n or "")
                            for n in out["hundred_odds"]["notes"]))
        # Corners 10 (Tier 5) still takes corners legs.
        self.assertEqual(len(out["corners_10"]["legs"]), 5)

    def test_drop_corners_helper(self):
        legs = [_verdict("sr:match:c0", "Corners", "Home Over 3.5",
                         1.50, 10.0, family="corners"),
                _verdict("sr:match:g0", "Over/Under", "Over 1.5",
                         1.30, 10.0, family="totals")]
        kept, dropped = sb._drop_corners_legs(legs, CFG)
        self.assertEqual(dropped, 1)
        self.assertEqual([v["market"] for v in kept], ["Over/Under"])


class TestItem2SlipFloorZero(unittest.TestCase):
    def test_floor_default_is_zero(self):
        self.assertEqual(sb.VALUE_FLOOR_DEFAULT, 0.0)

    def test_config_floor_is_zero(self):
        self.assertEqual(CFG["global"]["eligibility"]["value_floor"], 0.0)

    def test_negative_edge_leg_ineligible(self):
        v = _verdict("sr:match:e1", "Over/Under", "Over 2.5", 1.90, -0.1)
        ok, reason = sb.value_floor_check(v, CFG)
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("value_floor"))

    def test_zero_edge_leg_eligible(self):
        v = _verdict("sr:match:e1", "Over/Under", "Over 2.5", 1.90, 0.0)
        ok, _ = sb.value_floor_check(v, CFG)
        self.assertTrue(ok)

    def test_eligibility_uses_zero_floor(self):
        v = _verdict("sr:match:e1", "Over/Under", "Over 2.5", 1.90, -1.0)
        ok, reason = sb.eligibility(v, CFG)
        self.assertFalse(ok)
        self.assertIn("value_floor", reason)

    def test_board_selection_untouched_by_floor(self):
        # The floor lives in slip eligibility only: decide_pick does
        # not consult it — a negative-calibrated-edge pick is still a
        # board selection (EV ranks, never filters, the board).
        cands = [_cand("Over/Under", edge=-1.0, raw_edge=-9.0)]
        self.assertIsNotNone(gs.decide_pick(cands)["pick"])


class TestItem3LongOddsNeedEdge(unittest.TestCase):
    def test_long_odds_low_edge_ineligible(self):
        v = _verdict("sr:match:e1", "Over/Under", "Over 2.5", 2.00, 4.9)
        ok, reason = sb.value_floor_check(v, CFG)
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("long_odds_edge"))

    def test_long_odds_boundary_passes(self):
        v = _verdict("sr:match:e1", "Over/Under", "Over 2.5", 2.00, 5.0)
        self.assertTrue(sb.value_floor_check(v, CFG)[0])

    def test_short_odds_unaffected(self):
        v = _verdict("sr:match:e1", "Over/Under", "Over 2.5", 1.99, 0.0)
        self.assertTrue(sb.value_floor_check(v, CFG)[0])

    def test_config_carries_the_rule(self):
        elig = CFG["global"]["eligibility"]
        self.assertEqual(elig["long_odds_threshold"], 2.0)
        self.assertEqual(elig["long_odds_min_edge"], 5.0)


class TestItem4CupDiscount(unittest.TestCase):
    def test_review_section_8a_leagues_are_cups(self):
        for league in ("Coppa Italia", "Copa del Rey", "KNVB beker",
                       "Czech Cup", "DBU Pokalen", "Beker van Belgie",
                       "DFB Pokal"):
            self.assertTrue(gs.is_domestic_cup(league), league)

    def test_leagues_are_not_cups(self):
        for league in ("Premier League", "Serie A", "La Liga",
                       "Bundesliga", "Division de Honor", ""):
            self.assertFalse(gs.is_domestic_cup(league), league)

    def test_generic_cup_names_match(self):
        self.assertTrue(gs.is_domestic_cup("FA Cup"))
        self.assertTrue(gs.is_domestic_cup("Turkiye Kupasi"))
        self.assertTrue(gs.is_domestic_cup("League Cup"))

    def test_cup_banker_pick(self):
        self.assertTrue(
            gs.is_cup_banker_pick("Coppa Italia", "Home O/U", 1.05))
        self.assertTrue(gs.is_cup_banker_pick(
            "Copa del Rey", "Double Chance", 1.07))
        self.assertTrue(gs.is_cup_banker_pick(
            "DFB Pokal", "2nd Half - Away Team Total", 1.10))

    def test_cup_banker_requires_banker_odds(self):
        # 1.30 is not < 1.30; totals are not team totals / DC.
        self.assertFalse(
            gs.is_cup_banker_pick("Coppa Italia", "Home O/U", 1.30))
        self.assertFalse(
            gs.is_cup_banker_pick("Coppa Italia", "Over/Under", 1.05))
        self.assertFalse(
            gs.is_cup_banker_pick("Premier League", "Home O/U", 1.05))

    def test_corners_team_totals_are_not_team_totals(self):
        self.assertFalse(gs.is_cup_banker_pick(
            "Coppa Italia", "Home Team Total Corners", 1.10))

    def test_confidence_drops_five_on_cup_banker(self):
        # Como v Cremonese, Coppa Italia (review §8a): Home Over 0.5
        # @1.05, raw 93.3 — the cup discount is exactly -5 on the
        # uncapped confidence. (On the real Como numbers the 80 cap
        # binds first — 93.3 - 12 = 81.3 -> 80 — so the effective
        # drop there is 3.7; this test uses numbers below the cap to
        # pin the -5 itself.)
        base = gs.confidence_from_raw(88.0, 90.0)
        cup = gs.confidence_from_raw(88.0, 90.0, cup=True)
        self.assertAlmostEqual(base - cup, 5.0, places=9)

    def test_dc_recompute_includes_cup_discount(self):
        # The DC recompute rebuilds its discount from components, so
        # it must add the cup -5 for a DC cup banker — otherwise a DC
        # cup banker recomputes 5pts high. DC 12 @1.25, P(DC) 76.1%,
        # implied 74.0% (band gap 7), Coppa Italia: discount 7 + 5.
        v = {"confidence": 37.2, "raw_prob": 76.1, "odds": 1.25,
             "implied_prob": 74.0, "thin_data": False,
             "league": "Coppa Italia", "market": "Double Chance"}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        want = gs.calibrated_ev_edge(0.761, 1.25, 12.0, kind="dc")
        self.assertAlmostEqual(got, want, places=9)

    def test_cup_flag_off_by_default(self):
        self.assertEqual(
            gs.confidence_from_raw(80.0, 65.0),
            gs.confidence_from_raw(80.0, 65.0, cup=False))


class TestItem5BandRecalibrationAndCap(unittest.TestCase):
    def test_new_band_values(self):
        self.assertEqual(gs.band_gap(25), 23)
        self.assertEqual(gs.band_gap(35), 20)
        self.assertEqual(gs.band_gap(75), 7)

    def test_unchanged_bands(self):
        self.assertEqual(gs.band_gap(5), 33)
        self.assertEqual(gs.band_gap(15), 23)
        self.assertEqual(gs.band_gap(45), 11)
        self.assertEqual(gs.band_gap(55), 11)
        self.assertEqual(gs.band_gap(65), 9)
        self.assertEqual(gs.band_gap(85), 12)

    def test_tables_agree(self):
        # Fix round (6 Dec 2026, review I3): the 80%+ discount (12)
        # is pinned in both tables now — no exclusions.
        mine = {label: disc for (_, _, label, disc)
                in gs.PLAN_BANDS}
        table = {label: disc for (_, _, label, disc)
                 in model_core.PLAN_BANDS}
        self.assertEqual(mine, table)
        self.assertEqual(mine["80%+"], 12)

    def test_confidence_capped_at_80(self):
        # raw 95 vs imp 65: 95 - 9 = 86 without the cap.
        self.assertEqual(gs.confidence_from_raw(95.0, 65.0), 80.0)
        self.assertEqual(gs.confidence_from_raw(90.0, 65.0), 80.0)

    def test_confidence_below_cap_unchanged(self):
        self.assertEqual(gs.confidence_from_raw(74.0, 67.0), 65.0)

    def test_dc_recompute_uses_new_70_80_gap(self):
        # DC 12 @1.25, P(DC) 76.1%, implied 74.0% (band gap now 7).
        v = {"confidence": 37.2, "raw_prob": 76.1, "odds": 1.25,
             "implied_prob": 74.0, "thin_data": False}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        want = gs.calibrated_ev_edge(0.761, 1.25, 7.0, kind="dc")
        self.assertAlmostEqual(got, want, places=9)


class TestItem6ThinDiscountDropped(unittest.TestCase):
    def test_thin_discount_is_zero(self):
        self.assertEqual(gs.THIN_DISCOUNT, 0.0)

    def test_thin_flag_changes_nothing(self):
        self.assertEqual(
            gs.confidence_from_raw(80.0, 65.0, thin=True),
            gs.confidence_from_raw(80.0, 65.0, thin=False))

    def test_thin_flag_still_recorded(self):
        # The flag and its plumbing stay: a verdict still carries
        # thin_data, and the DC recompute still reads it.
        v = {"confidence": 69.0, "raw_prob": 80.0, "odds": 1.40,
             "implied_prob": 40.0, "thin_data": True}
        self.assertIsNotNone(gs.recorded_calibrated_edge(v, "totals"))

    def test_verifier_recompute_variants_agree(self):
        with_thin, without_thin = ge._confidence_recompute(
            80.0, 40.0, False, True)
        self.assertAlmostEqual(with_thin, without_thin, places=9)

    def test_verifier_does_not_flag_thin_pick(self):
        gap = ge._band_discount(40.0)
        verdict = {
            "eventId": "sr:match:90000001", "home": "Home FC",
            "away": "Away FC", "league": "Test League",
            "kickoff_wat": "2026-12-02 19:00", "verdict": "SELECTION",
            "market": "Over/Under", "market_id": "18",
            "specifier": "total=2.5", "outcome": "Over 2.5",
            "odds": 1.40, "confidence": 80.0 - gap,
            "implied_prob": 40.0, "raw_prob": 80.0,
            "value_edge": None, "raw_edge": None,
            "edge_basis": "implied",
            "rationale": "Model lambda H 1.20 / A 1.30 (total 2.50).",
            "bookAs": {"market_name": "Over/Under",
                       "specifier": "total=2.5",
                       "selection_desc": "Over 2.5", "market_id": "18"},
            "evaluated_families": {}, "score_breakdown": {},
            "combined_score": 70.0, "p_win": 0.45, "p_draw": 0.25,
            "pivoted": False, "thin_data": True, "previews_found": 2,
            "level": "Senior", "market_family": "totals",
            "original_under_market": None,
        }
        enrichment = {"goal_timing_halves": {
            "home": {"matches": 10, "avg_1h_goals_for": 0.6,
                     "avg_2h_goals_for": 0.7,
                     "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_against": 0.6},
            "away": {"matches": 10, "avg_1h_goals_for": 0.6,
                     "avg_2h_goals_for": 0.7,
                     "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_against": 0.6}}}
        audit = ge.audit_pick(verdict, enrichment)
        self.assertNotIn("THIN_DISCOUNT_INCONSISTENT", audit["flags"])
        self.assertNotIn("CONF_FORMULA_MISMATCH", audit["flags"])

    def test_verifier_band_table_mirrors_engine(self):
        self.assertEqual(ge.BAND_DISCOUNTS[20], 23)
        self.assertEqual(ge.BAND_DISCOUNTS[30], 20)
        self.assertEqual(ge.BAND_DISCOUNTS[70], 7)
        self.assertEqual(ge._band_discount(74.0), 7.0)


class TestItem12PivotRuleProtected(unittest.TestCase):
    def test_pivot_floor_still_minus_five(self):
        self.assertEqual(gs.PIVOT_FALLBACK_VALUE_FLOOR, -5.0)

    def test_pivot_floor_differs_from_slip_floor(self):
        # The two floors are different rules now (item 2 vs item 12);
        # a future "alignment" that moves either one breaks this test.
        self.assertNotEqual(gs.PIVOT_FALLBACK_VALUE_FLOOR,
                            sb.VALUE_FLOOR_DEFAULT)

    def test_pivot_fallback_gates_on_calibrated_edge(self):
        # The G1a rule, restated: a fallback landing below -5.0 on
        # calibrated edge is refused; at/above -5.0 it lands.
        scored = [
            {"score": {"value_edge": -5.6, "total": 90.0},
             "not_lose": 0.9, "family": "totals"},
            {"score": {"value_edge": -4.9, "total": 50.0},
             "not_lose": 0.9, "family": "totals"},
        ]
        ok = [c for c in scored
              if c["score"]["value_edge"] >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
        self.assertEqual(len(ok), 1)
        self.assertEqual(ok[0]["score"]["value_edge"], -4.9)


if __name__ == "__main__":
    unittest.main()
