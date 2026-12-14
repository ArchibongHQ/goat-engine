#!/usr/bin/env python3
"""Tests for goat_scoring.py — the v4 gate + combined-score reconciliation
(GOAT Neural Engine, NE1). Approved by Peter 2 Dec 2026 ~07:39 WAT.

Proves, against the 2 Dec adjudication defects 2/3/4:
  (a) a pick with raw_edge +4..+7 but calibrated edge -2 PASSES the
      gate yet ranks low (gate is raw, rank is calibrated — by design);
  (b) changing only the band discount never changes a gate outcome;
  (c) margin removal is applied identically in gate and score (one
      shared function, one implied probability);
  (d) the corner -4 applies once, never twice.
Plus: the EV (refund-market) calibration, the clip, the single
value_edge definition, and the band table agreeing with model_core.
"""
import inspect
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # staging dir: goat_scoring.py
# Pipeline files dir (for the model_core band-table cross-check):
# staging/tests -> ne1-v4-scoring -> neural-engine -> builds ->
# 2026-12-02 -> daily-runs -> workspace.
sys.path.insert(0, os.path.join(
    HERE, "..", "..", "..", "..", "..", "..", "goals",
    "daily-oracle-report-pipeline", "files"))

import goat_scoring as gs


class TestV4GateIsRaw(unittest.TestCase):
    # These scenarios pin band-map values (written before the F7 flip).
    # Force the flag off so the scenario is exact; the fitted map is
    # covered by test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        # Step-map pins: monotone map is live by default (14 Dec 2026),
        # so pin these scenarios under its kill switch. Live monotone
        # behaviour is covered by test_p0_monotone_band_map.py.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_a_raw_edge_plus7_calibrated_minus2_passes_gate_ranks_low(self):
        # raw 74% vs margin-removed implied 67%: raw edge +7 -> gate PASSES.
        # Band gap at 67% implied is 9 -> confidence 65, calibrated edge
        # 65 - 67 = -2 -> Edge component 0 -> ranks below a pick whose
        # calibrated edge is positive, even though that pick's raw edge
        # (+15) is only a little larger. Gate and rank disagree by design.
        raw, imp = 74.0, 67.0
        self.assertEqual(gs.raw_edge(raw, imp), 7.0)
        self.assertTrue(gs.value_gate_passes(gs.raw_edge(raw, imp)))
        conf = gs.confidence_from_raw(raw, imp)
        self.assertEqual(conf, 65.0)
        self.assertEqual(gs.calibrated_edge(conf, imp), -2.0)
        # FIX 5 Dec 2026 (§2(a)): signed Edge — a -2.0 calibrated edge
        # scores 45.0, not 0.0 (negative value loses points, it is not
        # floored to zero).
        self.assertEqual(gs.edge_component(-2.0), 45.0)
        total_a, _ = gs.combined_score(-2.0, conf, 60, 85, 70)
        # Pick B: raw 80 vs imp 65 -> raw edge +15, conf 71, cal edge +6.
        total_b, _ = gs.combined_score(
            6.0, gs.confidence_from_raw(80.0, 65.0), 60, 85, 70)
        self.assertLess(total_a, total_b)
        # FIX 5 Dec 2026 (§2(b)): rule-22 weights are now
        # 0.40/0.20/0.15/0.15/0.10.
        self.assertEqual(total_a, round(0.40 * 45 + 0.20 * 65 + 0.15 * 60
                                        + 0.15 * 85 + 0.10 * 70, 2))

    def test_a_gate_threshold_is_inclusive(self):
        self.assertTrue(gs.value_gate_passes(3.0))
        self.assertFalse(gs.value_gate_passes(2.99))
        self.assertFalse(gs.value_gate_passes(-5.0))

    def test_b_band_discount_change_never_moves_gate(self):
        # Same raw probability and same margin-removed implied prob;
        # only the discount changes (simulated by extra_discount_pts,
        # i.e. a band-map revision). Gate outcome and raw edge are
        # identical; confidence and total move.
        raw, imp = 74.0, 67.0
        r1 = gs.score_from_raw(raw, imp, 60, 70, extra_discount_pts=0.0)
        r2 = gs.score_from_raw(raw, imp, 60, 70, extra_discount_pts=10.0)
        self.assertEqual(r1["raw_edge"], r2["raw_edge"])
        self.assertEqual(r1["gate_passes"], r2["gate_passes"])
        self.assertTrue(r1["gate_passes"])
        self.assertNotEqual(r1["confidence"], r2["confidence"])
        self.assertNotEqual(r1["total"], r2["total"])
        # And structurally: the gate predicate takes no confidence.
        params = list(inspect.signature(gs.value_gate_passes).parameters)
        self.assertNotIn("confidence", params)
        self.assertNotIn("raw_prob", params)
        self.assertNotIn("implied", params)

    def test_b_gate_ignores_confidence_even_when_confidence_is_negative(self):
        # A pick can pass the gate while its calibrated edge is deeply
        # negative (the adjudication's defect 4, stated the other way):
        # raw 76 vs imp 71 -> raw edge +5 (pass); gap 12 -> conf 64,
        # calibrated edge 64 - 71 = -7.
        self.assertTrue(gs.value_gate_passes(gs.raw_edge(76.0, 71.0)))
        self.assertEqual(
            gs.calibrated_edge(gs.confidence_from_raw(76.0, 71.0), 71.0),
            -7.0)


class TestMarginRemovalShared(unittest.TestCase):
    def test_c_one_implied_probability_for_gate_and_score(self):
        # Coventry v Ipswich, 1 Dec (Bookie NG 2.44/3.59/3.03):
        # one margin removal feeds both the gate and the score.
        odds = [2.44, 3.59, 3.03]
        imp_home = gs.margin_removed_implied_for_outcome(odds, 0) * 100
        probs, booksum = gs.margin_removed_implied(odds)
        self.assertAlmostEqual(sum(probs), 1.0, places=9)
        self.assertAlmostEqual(probs[0] * 100, imp_home, places=9)
        self.assertGreater(booksum, 1.0)  # a margin exists to remove
        raw = 45.0  # model P(Home)
        conf = gs.confidence_from_raw(raw, imp_home)
        re_ = gs.raw_edge(raw, imp_home)
        ce = gs.calibrated_edge(conf, imp_home)
        # The calibrated edge is the raw edge minus the band gap, exactly:
        # one implied probability, one gap, no second margin removal.
        self.assertAlmostEqual(ce, re_ - gs.band_gap(imp_home), places=9)
        # The raw 1/odds edge (defect 2's error) is NOT the v4 edge:
        # raw implied overstates the probability, so it UNDERSTATES
        # the edge (the adjudication: ~5-7 pts on the 2 Dec board).
        raw_imp = 100.0 / 2.44
        self.assertNotAlmostEqual(gs.raw_edge(raw, raw_imp), re_, places=1)
        self.assertLess(gs.raw_edge(raw, raw_imp), re_)

    def test_c_dc_overlap_uses_half_booksum(self):
        # Double Chance outcomes overlap: the three genuine
        # probabilities sum to 2, not 1. De-vig by sum/2.
        probs, _ = gs.margin_removed_implied([1.20, 3.50, 1.30], overlap=True)
        self.assertAlmostEqual(sum(probs), 2.0, places=9)
        probs_full, _ = gs.margin_removed_implied([1.20, 3.50, 1.30])
        self.assertAlmostEqual(sum(probs_full), 1.0, places=9)
        self.assertAlmostEqual(probs[0], 2 * probs_full[0], places=9)

    def test_c_goal_bounds_uses_exact_total_partition(self):
        exact = {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4, "4": 5.0, "5+": 8.0}
        out = gs.margin_removed_goal_bounds(exact, {"1-3": ("1", "2", "3")})
        probs, _ = gs.margin_removed_implied([exact[k] for k in
                                              ("0", "1", "2", "3", "4", "5+")])
        expect = sum(probs[1:4])
        self.assertAlmostEqual(out["1-3"], expect, places=9)

    def test_c_margin_removal_rejects_bad_odds(self):
        with self.assertRaises(ValueError):
            gs.margin_removed_implied([])
        with self.assertRaises(ValueError):
            gs.margin_removed_implied([1.0, 2.0])

    def test_c_market_level_helper(self):
        # One market-level path for every family: the same implied
        # probability the batch scripts and the verifier compute.
        m = {"name": "1X2",
             "outcomes": {"Home": 2.44, "Draw": 3.59, "Away": 3.03}}
        imp = gs.margin_removed_implied_for_market(m, "Home")
        self.assertAlmostEqual(
            imp, gs.margin_removed_implied_for_outcome([2.44, 3.59, 3.03], 0),
            places=9)
        dc = {"name": "Double Chance",
              "outcomes": {"Home or Draw": 1.20, "Home or Away": 3.50,
                           "Draw or Away": 1.30}}
        imp_dc = gs.margin_removed_implied_for_market(dc, "Home or Draw")
        probs, _ = gs.margin_removed_implied([1.20, 3.50, 1.30], overlap=True)
        self.assertAlmostEqual(imp_dc, probs[0], places=9)
        gb = {"name": "Goal Bounds",
              "outcomes": {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4,
                           "4": 5.0, "5+": 8.0, "1-3": 1.90, "2-4": 2.10}}
        imp_gb = gs.margin_removed_implied_for_market(gb, "1-3")
        exact = gs.margin_removed_goal_bounds(
            {k: gb["outcomes"][k] for k in ("0", "1", "2", "3", "4", "5+")},
            {"1-3": ("1", "2", "3")})
        self.assertAlmostEqual(imp_gb, exact["1-3"], places=9)
        self.assertIsNone(gs.margin_removed_implied_for_market(gb, "9-9"))
        self.assertIsNone(gs.margin_removed_implied_for_market(None, "Home"))

    def test_c_excluded_implied_devigs_by_k_minus_one(self):
        # FIX 5 Dec 2026 (Slice 5 Part A, applied here in gs): the
        # Alaves v Espanyol market — the six "total != N" outcomes
        # overlap, so the fair probabilities sum to 5, not 1. The old
        # partition de-vig showed 18.7% on a 1.03 shot; sum/(K-1)
        # shows 88.8%. Mirrors the verifier's pin test.
        market = {"name": "Excluded Goals",
                  "outcomes": {"0": 1.06, "1": 1.19, "2": 1.29,
                               "3": 1.21, "4": 1.11, "5+": 1.08}}
        self.assertAlmostEqual(
            gs.margin_removed_implied_for_market(market, "5+"), 0.888, 2)
        total = sum(gs.margin_removed_implied_for_market(market, k)
                    for k in market["outcomes"])
        self.assertAlmostEqual(total, 5.0, 2)

    def test_c_dead_odds_return_none_not_raise(self):
        # Live inventory carries suspended outcomes at 0.0 (e.g.
        # Excluded Goals on sr:match:67015504) — the list-level
        # margin_removed_implied raises ValueError there; this
        # market-level path returns None so enumeration skips the
        # market instead of aborting the fixture. Mirrors the
        # verifier's pin test.
        dead_excl = {"name": "Excluded Goals",
                     "outcomes": {"0": 0.0, "1": 1.03, "2": 1.1,
                                  "3": 1.16, "4": 1.19, "5+": 1.65}}
        self.assertIsNone(
            gs.margin_removed_implied_for_market(dead_excl, "5+"))
        dead_1x2 = {"name": "1X2",
                    "outcomes": {"Home": 2.44, "Draw": 0.0, "Away": 3.03}}
        self.assertIsNone(
            gs.margin_removed_implied_for_market(dead_1x2, "Home"))

    def test_c_goal_bounds_range_keys(self):
        self.assertEqual(gs.goal_bounds_range_keys("1-3"), ("1", "2", "3"))
        self.assertEqual(gs.goal_bounds_range_keys("2-4"), ("2", "3", "4"))
        self.assertEqual(gs.goal_bounds_range_keys("5+"), ("5+",))
        self.assertEqual(gs.goal_bounds_range_keys("0"), ("0",))
        self.assertEqual(gs.goal_bounds_range_keys("1-3+"),
                         ("1", "2", "3", "4", "5+"))


class TestCornerDiscountOnce(unittest.TestCase):
    # This scenario pins band-map values (written before the F7 flip).
    # Force the flag off so the scenario is exact; the fitted map is
    # covered by test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        # Step-map pins: monotone map is live by default (14 Dec 2026),
        # so pin these scenarios under its kill switch. Live monotone
        # behaviour is covered by test_p0_monotone_band_map.py.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_d_corner_minus4_applies_once(self):
        # Bucaramanga v Cali, 2 Dec early pass (real verdict):
        # raw 70.6%, margin-removed implied 61.7%, corner pick.
        raw, imp = 70.6, 61.7
        # Phase 2 (10 Dec 2026): the -4 corners discount is
        # flag-gated. OFF pins the old behaviour; ON it is gone, so
        # the corner twin agrees with the non-corner twin.
        _prev = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        try:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            conf = gs.confidence_from_raw(raw, imp, corner=True)
            # 70.6 - 9 (band 60-70) - 4 (corners) = 57.6 — the recorded
            # confidence is 58 (rounded). A double -4 would give 53.6.
            self.assertAlmostEqual(conf, 57.6, places=9)
            ce = gs.calibrated_edge(conf, imp)
            self.assertAlmostEqual(ce, -4.1, places=9)
            # The -4 flows through the calibrated edge exactly once:
            self.assertAlmostEqual(ce, gs.raw_edge(raw, imp) - 9 - 4, places=9)
            # FIX 5 Dec 2026 (§2(a)): -4.1 calibrated edge scores 39.75.
            self.assertAlmostEqual(gs.edge_component(ce), 39.75, places=2)
            # Non-corner twin: same raw/imp, no -4 -> conf 61.6, edge -0.1.
            conf_nc = gs.confidence_from_raw(raw, imp, corner=False)
            self.assertAlmostEqual(conf_nc, 61.6, places=9)
            self.assertAlmostEqual(
                gs.calibrated_edge(conf_nc, imp),
                gs.calibrated_edge(conf, imp) + 4.0, places=9)
            os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
            conf_on = gs.confidence_from_raw(raw, imp, corner=True)
            # 70.6 - 9 (band 60-70), no corners discount: 61.6.
            self.assertAlmostEqual(conf_on, 61.6, places=9)
            ce_on = gs.calibrated_edge(conf_on, imp)
            self.assertAlmostEqual(ce_on, -0.1, places=9)
            self.assertAlmostEqual(gs.edge_component(ce_on), 49.75, places=2)
            # Corner and non-corner twins now agree exactly.
            conf_nc_on = gs.confidence_from_raw(raw, imp, corner=False)
            self.assertAlmostEqual(conf_nc_on, conf_on, places=9)
            self.assertAlmostEqual(
                gs.calibrated_edge(conf_nc_on, imp),
                gs.calibrated_edge(conf_on, imp), places=9)
        finally:
            if _prev is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _prev

    def test_d_bucaramanga_v4_total(self):
        # The real verdict's old combined score was 59.29 (raw-edge
        # Edge component 44.2). Under v4 the Edge component was 0 and
        # the total was 46.03. FIX 5 Dec 2026 (§2(a)+(b)): signed Edge
        # (-4.1 -> 39.75) and the 0.40/0.20/0.15/0.15/0.10 weights
        # give 56.17 (breakdown edge rounded to 39.8).
        total, bd = gs.combined_score(-4.1, 57.6, 60, 85, 70)
        self.assertEqual(bd["edge"], 39.8)
        self.assertEqual(total, 56.17)


class TestEvMarkets(unittest.TestCase):
    def test_ev_edge_is_rule25_not_not_lose(self):
        # Vizela v Braga (rule 25 worked example): P(win) 39%,
        # P(draw) 25% -> fair 1.92; book 2.05 -> EV edge +5.0, NOT
        # the +19.6 the not-lose method gives.
        fair = gs.fair_dnb_odds(0.39, 0.25)
        self.assertAlmostEqual(fair, (1 - 0.25) / 0.39, places=9)
        self.assertAlmostEqual(gs.ev_edge(0.39, 2.05, fair), 5.0, places=1)
        not_lose_edge = (0.39 + 0.25 - 1 / 2.05) * 100
        self.assertAlmostEqual(not_lose_edge, 15.2, places=1)
        self.assertNotAlmostEqual(gs.ev_edge(0.39, 2.05, fair),
                                  not_lose_edge, places=0)

    def test_ev_calibrated_edge_discounts_win_prob_once(self):
        # Potosi DNB Home, 2 Dec early pass: P(win) 70%, P(draw) 17%,
        # book 1.16 -> raw EV edge -1.8 (a lean). Not-lose 87%,
        # margin-removed DNB implied 81.2% -> band gap 12 -> conf 75.
        raw_ev = gs.ev_edge(0.70, 1.16, gs.fair_dnb_odds(0.70, 0.17))
        self.assertAlmostEqual(raw_ev, -1.8, places=1)
        self.assertFalse(gs.value_gate_passes(raw_ev))  # gate is raw
        cal = gs.calibrated_ev_edge(0.70, 1.16, 12.0, p_draw=0.17,
                                    kind="dnb")
        # Exact identity: calibrated = raw - discount_pts x book odds.
        self.assertAlmostEqual(cal, raw_ev - 12.0 * 1.16, places=9)
        self.assertAlmostEqual(cal, -15.7, places=1)
        # FIX 5 Dec 2026 (§2(a)): -15.7 calibrated edge scores ~10.7
        # (exact cal is -15.72, not -15.70).
        self.assertAlmostEqual(gs.edge_component(cal), 10.7, places=1)

    def test_ev_dc_calibrated_edge(self):
        # DC 1X: P = 0.87, book 1.16, discount 12 -> calibrated EV.
        raw_ev = gs.ev_edge(0.87, 1.16, gs.fair_dc_odds(0.87))
        cal = gs.calibrated_ev_edge(0.87, 1.16, 12.0, kind="dc")
        self.assertAlmostEqual(cal, raw_ev - 12.0 * 1.16, places=9)

    def test_ev_ah_push_line(self):
        # AH +1.0: P(win) 0.60, P(push) 0.20, book 1.80.
        # F-351: fair odds = (1-push)/win = 0.80/0.60 (the old
        # 1/(win+0.5push) double-counted the push); raw EV =
        # 0.60*1.80 + 0.20 - 1 = +28.0.
        fair = (1.0 - 0.20) / 0.60
        raw_ev = gs.ev_edge(0.60, 1.80, fair)
        self.assertAlmostEqual(raw_ev, 0.60 * (1.80 - fair) * 100, places=9)
        cal = gs.calibrated_ev_edge(0.60, 1.80, 11.0, p_push=0.20, kind="ah")
        # Discount applies to P(win) only; the push probability is held.
        p_cal = 0.60 - 0.11
        fair_cal = (1.0 - 0.20) / p_cal
        self.assertAlmostEqual(cal, p_cal * (1.80 - fair_cal) * 100, places=9)
        self.assertLess(cal, raw_ev)


class TestScoreShape(unittest.TestCase):
    # These scenarios pin band-map values (written before the F7 flip).
    # Force the flag off so the scenario is exact; the fitted map is
    # covered by test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        # Step-map pins: monotone map is live by default (14 Dec 2026),
        # so pin these scenarios under its kill switch. Live monotone
        # behaviour is covered by test_p0_monotone_band_map.py.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_edge_component_clips(self):
        # FIX 5 Dec 2026 (§2(a)): signed Edge on [-20,+20] -> [0,100];
        # 0 edge scores 50, negative value loses points.
        self.assertEqual(gs.edge_component(25.0), 100.0)
        self.assertEqual(gs.edge_component(20.0), 100.0)
        self.assertEqual(gs.edge_component(10.0), 75.0)
        self.assertEqual(gs.edge_component(0.0), 50.0)
        self.assertEqual(gs.edge_component(-3.0), 42.5)
        self.assertEqual(gs.edge_component(-20.0), 0.0)
        self.assertEqual(gs.edge_component(-25.0), 0.0)

    def test_lowvar_bands(self):
        self.assertEqual(gs.lowvar_component(80), 100)
        self.assertEqual(gs.lowvar_component(72), 85)
        self.assertEqual(gs.lowvar_component(66), 70)
        self.assertEqual(gs.lowvar_component(62), 50)
        self.assertEqual(gs.lowvar_component(55), 25)

    def test_combined_weights_5_dec_2026(self):
        # FIX 5 Dec 2026 (§2(b), D-c/C1): rule-22 weights are now
        # 0.40/0.20/0.15/0.15/0.10. Only the Edge INPUT changed before
        # (raw -> calibrated); now the weights changed too. A -20 edge
        # scores 0, so the all-zero case needs a -20 edge input.
        total, bd = gs.combined_score(20.0, 100.0, 100, 100, 100)
        self.assertEqual(total, 100.0)
        total, bd = gs.combined_score(-20.0, 0.0, 0, 0, 0)
        self.assertEqual(total, 0.0)
        # Worked total: edge 0 -> 50, conf 60, data 80, lowvar 90,
        # news 70 -> 0.40*50 + 0.20*60 + 0.15*80 + 0.15*90 + 0.10*70.
        total, _ = gs.combined_score(0.0, 60.0, 80, 90, 70)
        self.assertEqual(total, 64.5)

    def test_value_edge_has_one_definition(self):
        # Defect 3: value_edge is the calibrated edge, for every
        # family — score_from_raw returns it under one name.
        plain = gs.score_from_raw(74.0, 67.0, 60, 70)
        self.assertEqual(plain["calibrated_edge"], -2.0)
        self.assertEqual(plain["raw_edge"], 7.0)
        ev = gs.score_from_raw(
            87.0, 81.2, 60, 70,
            ev={"p_win": 0.70, "book_odds": 1.16, "p_draw": 0.17,
                "kind": "dnb"})
        self.assertAlmostEqual(ev["raw_edge"], -1.8, places=1)
        self.assertAlmostEqual(ev["calibrated_edge"], -15.7, places=1)
        self.assertNotEqual(ev["calibrated_edge"], ev["raw_edge"])

    def test_band_table(self):
        self.assertEqual(gs.band_gap(5), 33)
        self.assertEqual(gs.band_gap(15), 23)
        self.assertEqual(gs.band_gap(25), 18)
        self.assertEqual(gs.band_gap(35), 15)
        self.assertEqual(gs.band_gap(45), 11)
        self.assertEqual(gs.band_gap(55), 11)
        self.assertEqual(gs.band_gap(65), 9)
        self.assertEqual(gs.band_gap(75), 12)
        # 80%+: no row in the interim map; scoring convention is the
        # highest defined discount (12), flagged in the module docstring.
        self.assertEqual(gs.band_gap(85), 12)
        self.assertEqual(gs.band_gap(95), 12)

    def test_band_table_matches_model_core(self):
        try:
            import model_core
        except ImportError:
            self.skipTest("model_core not importable from this layout")
        table = {label: disc for (_, _, label, disc)
                 in model_core.PLAN_BANDS if disc is not None}
        mine = {label: disc for (_, _, label, disc)
                in gs.PLAN_BANDS if label != "80%+"}
        self.assertEqual(mine, table)


class TestRecordedCalibratedEdge(unittest.TestCase):
    """recorded_calibrated_edge(): the verdict-side calibrated edge the
    verifier's D4 and swap paths share — one definition, in gs."""

    # These scenarios pin band-map values (written before the F7 flip).
    # Force the flag off so the scenario is exact; the fitted map is
    # covered by test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        # Step-map pins: monotone map is live by default (14 Dec 2026),
        # so pin these scenarios under its kill switch. Live monotone
        # behaviour is covered by test_p0_monotone_band_map.py.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_non_ev_is_confidence_minus_implied(self):
        v = {"confidence": 58, "implied_prob": 61.7, "raw_prob": 70.6,
             "odds": 1.50}
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(v, "corners"), -3.7, places=6)

    def test_dnb_uses_discounted_ev(self):
        # DNB: the win probability is recovered from the push-adjusted
        # raw_prob — raw_prob is P(win)/(1-P(draw)), NOT the not-lose
        # probability (NE28 F3) — and the discount is the total
        # actually applied to the confidence (P(win)x100 - confidence).
        # Real board numbers: DNB Away @1.44, push-adjusted raw 64.6%,
        # confidence 40.2 (= P(win) 49.2 - 9 band gap), P(draw) 0.239;
        # the calibrated EV edge is -18.2. The verdict's own p_win
        # field is NOT used (its meaning is pick-dependent).
        v = {"confidence": 40.2, "raw_prob": 64.6, "odds": 1.44,
             "p_draw": 0.239}
        got = gs.recorded_calibrated_edge(v, "draw_no_bet")
        want = gs.calibrated_ev_edge(0.646 * (1 - 0.239), 1.44,
                                     0.646 * (1 - 0.239) * 100 - 40.2,
                                     p_draw=0.239, kind="dnb")
        self.assertAlmostEqual(got, want, places=9)
        self.assertAlmostEqual(got, -18.2, places=1)

    def test_dc_uses_discounted_ev(self):
        # DC: the discount is rebuilt from its components —
        # band_gap(implied) + the thin-data -5 — because the
        # confidence basis is P(win) of the favoured side, which the
        # verdict does not record. The old discount
        # (raw_prob - confidence) counted the not-lose-to-win basis
        # change as a discount. Real board numbers: DC 12 @1.25,
        # P(DC) 76.1%, implied 74.0% (band gap 12), confidence 37.2;
        # the calibrated EV edge is -19.8.
        v = {"confidence": 37.2, "raw_prob": 76.1, "odds": 1.25,
             "implied_prob": 74.0, "thin_data": False}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        want = gs.calibrated_ev_edge(0.761, 1.25, 12.0, kind="dc")
        self.assertAlmostEqual(got, want, places=9)
        # Recorded value_edge is rounded to 1 decimal (-19.8);
        # the exact recomputation is -19.875.
        self.assertAlmostEqual(got, -19.8, delta=0.1)

    def test_none_when_fields_missing(self):
        self.assertIsNone(gs.recorded_calibrated_edge({}, "1x2"))
        self.assertIsNone(gs.recorded_calibrated_edge(
            {"confidence": 60}, "1x2"))
        self.assertIsNone(gs.recorded_calibrated_edge(
            {"confidence": 60, "raw_prob": 80, "odds": 1.5}, "draw_no_bet"))
        self.assertIsNone(gs.recorded_calibrated_edge(None, "1x2"))


class TestRederiveIndependenceCrossCheck(unittest.TestCase):
    """The verifier re-derives margin removal from scratch (D20
    independence) — this pins that its independent copy agrees with
    goat_scoring on sample markets, so the second engine checks the
    same numbers without sharing the code."""

    @staticmethod
    def _staged_rederive():
        # Phase 5: the rederive module moved into engine/ and uses a
        # relative import, so it can no longer be loaded standalone
        # by file path (no parent package). Import it through the
        # engine package instead: under test the package resolves
        # to the worktree copy, which is the staged module.
        from engine import goat_verifier_rederive
        return goat_verifier_rederive

    def test_rederive_market_helper_agrees_with_gs(self):
        rd = self._staged_rederive()
        markets = [
            ({"name": "1X2", "outcomes": {"Home": 2.44, "Draw": 3.59,
                                          "Away": 3.03}}, "Home"),
            ({"name": "1X2", "outcomes": {"Home": 2.44, "Draw": 3.59,
                                          "Away": 3.03}}, "Draw"),
            ({"name": "Double Chance",
              "outcomes": {"Home or Draw": 1.20, "Home or Away": 3.50,
                           "Draw or Away": 1.30}}, "Home or Draw"),
            ({"name": "Goal Bounds",
              "outcomes": {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4,
                           "4": 5.0, "5+": 8.0, "1-3": 1.90}},
             "1-3"),
            ({"name": "Draw No Bet",
              "outcomes": {"Home": 1.98, "Away": 1.85}}, "Home"),
        ]
        for market, outcome in markets:
            got = rd._margin_removed_implied_for_market(market, outcome)
            want = gs.margin_removed_implied_for_market(market, outcome)
            self.assertIsNotNone(got, (market, outcome))
            self.assertAlmostEqual(got, want, places=9, msg=(market, outcome))

    def test_rederive_range_keys_agree_with_gs(self):
        rd = self._staged_rederive()
        for outcome in ("1-3", "2-4", "5+", "0", "1-3+", "0-1"):
            self.assertEqual(rd._goal_bounds_range_keys(outcome),
                             gs.goal_bounds_range_keys(outcome), outcome)


if __name__ == "__main__":
    unittest.main()
