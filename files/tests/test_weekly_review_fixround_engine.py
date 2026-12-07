#!/usr/bin/env python3
"""Fix-round engine tests: weekly-review pre-landing review C1-C4, C6,
M4-M6, I3, I9 (6 Dec 2026).

Gstack session for this fix round: 799-1796553498-4db07b4b.
Peter authorised the fix round 6 Dec 2026 ~11:27 WAT.

Run from files/tests:
    python3 -m unittest test_weekly_review_fixround_engine -v
Stdlib only; synthetic verdicts/candidates throughout — no live files,
no run folders, no booking. Driver wiring is pinned by source checks
(the batch drivers are run-folder scripts, not importable modules:
importing one would execute it), plus functional tests of the exact
gate/discount functions the drivers call.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

import goat_scoring as gs
import goal_verifier_evidence as ge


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


def _driver_text(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


def _audit_verdict(**over):
    """A minimal SELECTION verdict, mirroring the slice-A thin test."""
    v = {
        "eventId": "sr:match:90000001", "home": "Home FC",
        "away": "Away FC", "league": "Test League",
        "kickoff_wat": "2026-12-02 19:00", "verdict": "SELECTION",
        "market": "Over/Under", "market_id": "18",
        "specifier": "total=2.5", "outcome": "Over 2.5",
        "odds": 1.40, "confidence": 69.0,
        "implied_prob": 40.0, "raw_prob": 80.0,
        "value_edge": None, "raw_edge": None,
        "edge_basis": "implied",
        "rationale": "Model lambda H 1.20 / A 1.30 (total 2.50).",
        "bookAs": {"market_name": "Over/Under",
                   "specifier": "total=2.5",
                   "selection_desc": "Over 2.5", "market_id": "18"},
        "evaluated_families": {}, "score_breakdown": {},
        "combined_score": 70.0, "p_win": 0.45, "p_draw": 0.25,
        "pivoted": False, "thin_data": False, "previews_found": 2,
        "level": "Senior", "market_family": "totals",
        "original_under_market": None,
    }
    v.update(over)
    return v


_ENRICHMENT = {"goal_timing_halves": {
    "home": {"matches": 10, "avg_1h_goals_for": 0.6,
             "avg_2h_goals_for": 0.7,
             "avg_1h_goals_against": 0.5,
             "avg_2h_goals_against": 0.6},
    "away": {"matches": 10, "avg_1h_goals_for": 0.6,
             "avg_2h_goals_for": 0.7,
             "avg_1h_goals_against": 0.5,
             "avg_2h_goals_against": 0.6}}}


def _cand(market, edge, raw_prob=80.0, eligible=True, raw_edge=None,
          label=None, ref=None):
    c = {"key": 0, "edge": edge, "raw_prob": raw_prob,
         "eligible": eligible, "market": market,
         "outcome": "Over 3.5", "label": label or market, "ref": ref}
    if raw_edge is not None:
        c["raw_edge"] = raw_edge
    return c


class TestC1VerifierCupAndCap(unittest.TestCase):
    def test_cup_pick_recompute(self):
        # Review C1 proven trigger: Coppa Italia Home O/U @1.10,
        # raw 90, imp 85, conf 73 (90 - 12 band - 5 cup).
        with_thin, without_thin = ge._confidence_recompute(
            90.0, 85.0, False, False, cup=True)
        self.assertAlmostEqual(with_thin, 73.0, places=9)
        self.assertAlmostEqual(without_thin, 73.0, places=9)

    def test_capped_pick_recompute(self):
        # Review C1 proven trigger: raw 95, imp 75, conf 80
        # (95 - 7 = 88, capped at 80).
        with_thin, without_thin = ge._confidence_recompute(
            95.0, 75.0, False, False)
        self.assertAlmostEqual(with_thin, 80.0, places=9)
        self.assertAlmostEqual(without_thin, 80.0, places=9)

    def test_cup_pick_not_flagged_by_audit(self):
        v = _audit_verdict(league="Coppa Italia", market="Home O/U",
                           outcome="Over 0.5", odds=1.10,
                           confidence=73.0, implied_prob=85.0,
                           raw_prob=90.0)
        audit = ge.audit_pick(v, _ENRICHMENT)
        self.assertNotIn("CONF_FORMULA_MISMATCH", audit["flags"])
        self.assertNotIn("SCORE_CONF_MISMATCH", audit["flags"])

    def test_capped_pick_not_flagged_by_audit(self):
        v = _audit_verdict(league="Premier League", odds=1.30,
                           confidence=80.0, implied_prob=75.0,
                           raw_prob=95.0)
        audit = ge.audit_pick(v, _ENRICHMENT)
        self.assertNotIn("CONF_FORMULA_MISMATCH", audit["flags"])
        self.assertNotIn("SCORE_CONF_MISMATCH", audit["flags"])


class TestC2CappedDCRecompute(unittest.TestCase):
    def test_capped_dc_matches_driver_edge(self):
        # Review C2 proven trigger: capped DC pick raw 95, imp 75,
        # odds 1.15, conf 80 — driver edge -8.0 (discount 15, the
        # cap floor raw - 80), not the old recompute +1.2 (discount 7).
        v = {"confidence": 80.0, "raw_prob": 95.0, "odds": 1.15,
             "implied_prob": 75.0, "thin_data": False}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        want = gs.calibrated_ev_edge(0.95, 1.15, 15.0, kind="dc")
        self.assertAlmostEqual(want, -8.0, places=6)
        self.assertAlmostEqual(got, want, places=9)

    def test_uncapped_dc_unchanged(self):
        # Below the cap the max() must not bind: discount stays the
        # component sum (band 7, no cup) — the slice-A DC case.
        v = {"confidence": 37.2, "raw_prob": 76.1, "odds": 1.25,
             "implied_prob": 74.0, "thin_data": False}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        want = gs.calibrated_ev_edge(0.761, 1.25, 7.0, kind="dc")
        self.assertAlmostEqual(got, want, places=9)


class TestC3DCCupBankerAgreement(unittest.TestCase):
    def test_fixed_driver_dc_cup_banker_agrees(self):
        # Review C3, in its FIXED-driver form: the driver now applies
        # the cup discount (C6 wiring), so conf is 90 - 12 - 5 = 73
        # (the review's conf 78 was the PRE-fix driver value, which
        # never had the cup subtracted). Recompute discount is
        # max(12 band + 5 cup, 90 - 80 cap floor) = 17.
        conf = gs.confidence_from_raw(90.0, 80.0, cup=True)
        self.assertAlmostEqual(conf, 73.0, places=9)
        v = {"confidence": conf, "raw_prob": 90.0, "odds": 1.10,
             "implied_prob": 80.0, "thin_data": False,
             "league": "Coppa Italia", "market": "Double Chance"}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        want = gs.calibrated_ev_edge(0.90, 1.10, 17.0, kind="dc")
        self.assertAlmostEqual(got, want, places=9)
        self.assertLess(abs(got - want), ge.ARITH_TOL)

    def test_prefixed_driver_value_still_disagrees(self):
        # The review's trigger numbers, kept as a pin: with the
        # pre-fix driver confidence (78, cup never applied) the
        # recompute (-19.7) and the driver edge (-14.2) differ by
        # 5.5pts — over ARITH_TOL 2.0. This is WHY the recompute
        # change must land atomically with the C6 wiring, never alone.
        v = {"confidence": 78.0, "raw_prob": 90.0, "odds": 1.10,
             "implied_prob": 80.0, "thin_data": False,
             "league": "Coppa Italia", "market": "Double Chance"}
        got = gs.recorded_calibrated_edge(v, "double_chance")
        driver_edge = gs.calibrated_ev_edge(0.90, 1.10, 12.0, kind="dc")
        self.assertAlmostEqual(driver_edge, -14.2, places=6)
        self.assertAlmostEqual(got, -19.7, places=6)
        self.assertGreater(abs(got - driver_edge), ge.ARITH_TOL)


class TestC4Batch123Gate(unittest.TestCase):
    def _driver_pick(self, cands):
        """The batch 1-3 pick as written: _corners_gate over the
        driver-shaped pool, then max combined score. Driver-shaped
        candidates carry the RAW edge as c['edge'] (non-EV lines)."""
        gated = gs._corners_gate(
            [dict(market=c.get("market_name"), label=c.get("label"),
                  raw_edge=c.get("edge"), ref=c) for c in cands])
        pool = [w["ref"] for w in gated]
        if not pool:
            return None
        return max(pool, key=lambda c: c["score"]["total"])

    def test_weak_corners_gated_out_on_batch123_path(self):
        # Weak corners line (raw edge +7.9) with the best combined
        # score must NOT ship as the board selection.
        cands = [
            {"family": "corners", "market": "Corners",
             "market_name": "Corners", "label": "Corners Home Over 3.5",
             "edge": 7.9, "score": {"total": 90.0}},
            {"family": "totals", "market": "Over/Under",
             "market_name": "Over/Under", "label": "Over 2.5",
             "edge": 2.0, "score": {"total": 50.0}},
        ]
        pick = self._driver_pick(cands)
        self.assertIsNotNone(pick)
        self.assertEqual(pick["family"], "totals")

    def test_strong_corners_survives_on_batch123_path(self):
        cands = [
            {"family": "corners", "market": "Corners",
             "market_name": "Corners", "label": "Corners Home Over 3.5",
             "edge": 8.0, "score": {"total": 90.0}},
            {"family": "totals", "market": "Over/Under",
             "market_name": "Over/Under", "label": "Over 2.5",
             "edge": 2.0, "score": {"total": 50.0}},
        ]
        self.assertEqual(self._driver_pick(cands)["family"], "corners")

    def test_all_weak_corners_means_no_pick(self):
        cands = [{"family": "corners", "market": "Corners",
                  "market_name": "Corners",
                  "label": "Corners Home Over 3.5",
                  "edge": 3.0, "score": {"total": 90.0}}]
        self.assertIsNone(self._driver_pick(cands))

    def test_gate_wired_in_batch123_drivers(self):
        for name in ("analyse_batch1.py", "analyse_batch2.py",
                     "analyse_batch3.py"):
            text = _driver_text(name)
            self.assertIn("def _gate_corners(pool):", text, name)
            self.assertIn("elig = _gate_corners(", text, name)
            self.assertIn("alt = _gate_corners(", text, name)
            self.assertIn("inset = _gate_corners(", text, name)
            self.assertIn("pool = _gate_corners(scored)", text, name)


class TestC6CupWiring(unittest.TestCase):
    def test_cup_fixture_confidence_carries_minus_five(self):
        base = gs.confidence_from_raw(88.0, 90.0)
        cup = gs.confidence_from_raw(
            88.0, 90.0,
            cup=gs.is_cup_banker_pick("Coppa Italia", "Home O/U", 1.10))
        self.assertAlmostEqual(base - cup, 5.0, places=9)

    def test_cup_wired_at_all_confidence_sites(self):
        for name in ("analyse_batch1.py", "analyse_batch2.py",
                     "analyse_batch3.py", "analyse_batch4.py",
                     "analyze_batch6.py", "build_batch5.py"):
            self.assertIn("cup=gs.is_cup_banker_pick(",
                          _driver_text(name), name)

    def test_early_driver_uses_single_confidence_path(self):
        text = _driver_text("build_early_analysis.py")
        self.assertIn("gs.confidence_from_raw(", text)
        # The old inline confidence (which also missed the 80 cap)
        # must be gone.
        self.assertNotIn("conf = raw_pct - band_gap(", text)
        self.assertIn("_cup_market_for_label", text)


class TestM4LowVarThinDropped(unittest.TestCase):
    def test_thin_changes_nothing_with_lambdas(self):
        a = gs.lowvar_component(raw_pct=None, engine_lam=2.5,
                                market_lam=2.8, thin=True)
        b = gs.lowvar_component(raw_pct=None, engine_lam=2.5,
                                market_lam=2.8, thin=False)
        self.assertEqual(a, b)

    def test_thin_changes_nothing_without_raw(self):
        self.assertEqual(
            gs.lowvar_component(raw_pct=None, thin=True), 100.0)
        self.assertEqual(
            gs.lowvar_component(raw_pct=None, thin=False), 100.0)

    def test_combined_score_effect_is_zero(self):
        # The old residual was 5 LowVar pts = 0.15 x 5 = 0.75
        # combined-score points on every thin pick. Now zero.
        lv_thin = gs.lowvar_component(raw_pct=None, engine_lam=2.5,
                                      market_lam=2.8, thin=True)
        lv_rich = gs.lowvar_component(raw_pct=None, engine_lam=2.5,
                                      market_lam=2.8, thin=False)
        self.assertEqual(0.15 * (lv_rich - lv_thin), 0.0)


class TestM5CupDetector(unittest.TestCase):
    def test_international_cups_excluded(self):
        for league in ("CAF Confederations Cup",
                       "CONCACAF Caribbean Cup",
                       "FIFA World Cup, Women, Qualification",
                       "U21 Premier League International Cup"):
            self.assertFalse(gs.is_domestic_cup(league), league)
            self.assertFalse(
                gs.is_cup_banker_pick(league, "Home O/U", 1.10),
                league)

    def test_decision5_extended_denylist_excluded(self):
        # Decision 5 (6 Dec 2026, review N2): Copa Libertadores,
        # Copa América, AFC Cup and UEFA Super Cup must not take
        # the domestic-cup -5 discount, nor any other competition
        # run by a continental confederation (catch-all).
        for league in ("Copa Libertadores",
                       "CONMEBOL Libertadores",
                       "Copa Sudamericana",
                       "Copa América",
                       "Copa America",
                       "AFC Cup",
                       "UEFA Super Cup",
                       "UEFA Champions League",
                       "CONMEBOL Copa America",
                       "CAF Champions League",
                       "OFC Champions League"):
            self.assertFalse(gs.is_domestic_cup(league), league)
            self.assertFalse(
                gs.is_cup_banker_pick(league, "Home O/U", 1.10),
                league)

    def test_decision5_domestic_cups_still_included(self):
        # The Decision 5 extension must not exclude genuine
        # domestic cups -- including domestic super cups, which are
        # domestic competitions (only the UEFA Super Cup is
        # international).
        for league in ("Coppa Italia", "Copa del Rey", "FA Cup",
                       "Spanish Super Cup", "Italian Super Cup",
                       "Coupe de France", "DFB Pokal"):
            self.assertTrue(gs.is_domestic_cup(league), league)
            self.assertTrue(
                gs.is_cup_banker_pick(league, "Home O/U", 1.10),
                league)

    def test_coupe_and_trophy_included(self):
        for league in ("Coupe de France", "EFL Trophy", "FA Trophy"):
            self.assertTrue(gs.is_domestic_cup(league), league)
            self.assertTrue(
                gs.is_cup_banker_pick(league, "Home O/U", 1.10),
                league)

    def test_double_chance_and_total_combo_excluded(self):
        self.assertFalse(gs.is_cup_banker_pick(
            "Coppa Italia", "Double Chance & Total", 1.10))
        self.assertTrue(gs.is_cup_banker_pick(
            "Coppa Italia", "Double Chance", 1.10))

    def test_review_section_8a_still_cups(self):
        for league in ("Coppa Italia", "Copa del Rey", "KNVB beker",
                       "Czech Cup", "DBU Pokalen", "Beker van Belgie",
                       "DFB Pokal"):
            self.assertTrue(gs.is_domestic_cup(league), league)


class TestM6CornersLeanOnlyReason(unittest.TestCase):
    def test_gate_emptied_pool_is_reported(self):
        d = gs.decide_pick([_cand("Corners", edge=12.0, raw_edge=3.0)])
        self.assertIsNone(d["pick"])
        self.assertTrue(d["corners_gate_emptied_pool"])
        self.assertTrue(d["corners_gated_out"])
        self.assertIn("raw edge", d["corners_gated_out"][0])

    def test_no_candidates_is_not_gate_emptied(self):
        d = gs.decide_pick([])
        self.assertIsNone(d["pick"])
        self.assertFalse(d["corners_gate_emptied_pool"])
        self.assertEqual(d["corners_gated_out"], [])

    def test_pick_survives_gate_reports_not_emptied(self):
        d = gs.decide_pick([
            _cand("Corners", edge=12.0, raw_edge=3.0),
            _cand("Over/Under", edge=5.0, raw_edge=2.0)])
        self.assertIsNotNone(d["pick"])
        self.assertFalse(d["corners_gate_emptied_pool"])
        self.assertEqual(len(d["corners_gated_out"]), 1)

    def test_reason_code_wired_in_decide_pick_drivers(self):
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py", "build_early_analysis.py"):
            self.assertIn("corners_lean_only", _driver_text(name), name)
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            self.assertIn("corners_gate_emptied_pool",
                          _driver_text(name), name)
        self.assertIn("corners_lean_only_eventIds",
                      _driver_text("build_early_analysis.py"))


class TestI9UnknownRawEdge(unittest.TestCase):
    def test_unknown_raw_edge_corners_dropped_with_reason(self):
        reasons = []
        kept = gs._corners_gate(
            [_cand("Corners", edge=12.0)], reasons=reasons)
        self.assertEqual(kept, [])
        self.assertEqual(len(reasons), 1)
        self.assertIn("unknown", reasons[0].lower())

    def test_unknown_raw_edge_empties_pool_via_decide_pick(self):
        d = gs.decide_pick([_cand("Corners", edge=12.0)])
        self.assertIsNone(d["pick"])
        self.assertTrue(d["corners_gate_emptied_pool"])

    def test_non_corners_unaffected(self):
        d = gs.decide_pick([_cand("Over/Under", edge=-1.0)])
        self.assertIsNotNone(d["pick"])


class TestI3Band80Pin(unittest.TestCase):
    def test_80_plus_pinned_at_12_everywhere(self):
        mine = {label: disc for (_, _, label, disc) in gs.PLAN_BANDS}
        table = {label: disc for (_, _, label, disc)
                 in model_core.PLAN_BANDS}
        self.assertEqual(mine, table)
        self.assertEqual(mine["80%+"], 12)
        self.assertEqual(table["80%+"], 12)
        self.assertEqual(gs.band_gap(85), 12)
        self.assertEqual(gs.band_gap(95), 12)
        self.assertEqual(ge.BAND_DISCOUNTS[80], 12)
        self.assertEqual(ge.BAND_DISCOUNTS[90], 12)
        self.assertEqual(ge._band_discount(85.0), 12.0)


if __name__ == "__main__":
    unittest.main()
