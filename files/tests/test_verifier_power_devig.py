#!/usr/bin/env python3
"""Tests for the Goal Verifier price alignment (Idea: "Make the Goal
Verifier match the engine prices") — D2/D3/D5/D1 Phase 1 follow-up wiring.

D2 (approved 3 Dec 2026): power is the LIVE de-vig on both sides.
The verifier's market model carries a LOCAL mirror of ladder.devig_power
(D20 independence: stdlib only, zero imports from the analysis path),
cross-tested against ladder here; the rederive defaults and
verifier_params.json are power; proportional is legacy/fallback only.

Also pins the market-level de-vig sync: the verifier's
_margin_removed_implied_for_market agrees with the engine's
goat_scoring.margin_removed_implied_for_market on sample markets
(Excluded Goals sum/(K-1), dead/suspended odds -> None) — the pin the
rederive docstring promises. The engine is loaded by explicit file
path (test_fix_dec5_engine.py pattern) so the verifier's runtime
independence is untouched: this test harness compares the two, the
verifier module itself never imports the engine.

Run: python3 tests/run_tests.py   (from the goal files dir)
or:  python3 tests/test_verifier_power_devig.py
"""

import importlib.util
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine import goat_verifier_market_model as mm
from engine import goat_verifier_rederive as rd
import ladder

# Engine by explicit file path, not bare import (review F14 hazard:
# another test module can pull in tier1_ratings first, which puts the
# LIVE files dir first on sys.path, and a bare `import goat_scoring`
# would then resolve to the live pre-fix module depending on run order).
_STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "goat_scoring_power_pin", os.path.join(_STAGE, "goat_scoring.py"))
gs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gs)

# Coventry v Ipswich, 1 Dec 2026 (Bookie NG) — the book the D2
# decision was verified on. Power values from grading.devig_1x2_method
# (test_a5_p3_ooepc.py pins the same triple).
COVENTRY = (2.44, 3.59, 3.03)
COVENTRY_POWER = (0.40363310163093596, 0.27253031786082, 0.32383658050824404)
COVENTRY_PROP = (0.4024231886202623, 0.27351325354691924, 0.3240635578328185)

BOOKS = [
    [2.44, 3.59, 3.03],          # Coventry 1X2
    [1.50, 2.60],                # two-way
    [1.20, 5.00, 8.00],          # heavy favourite
    [2.00, 2.00, 2.00],          # even book (booksum 1.5 — margin exists)
    [3.00, 3.00, 3.00],          # booksum exactly 1.0 (no margin)
    [1.01, 1.02, 50.0],          # extreme short prices
    [1.90, 1.90],                # even two-way
    [1.05, 20.0, 50.0],          # longshot book (hi doubling past 2)
    [2.0],                       # single outcome
]


class TestPowerMirror(unittest.TestCase):
    def test_devig_power_matches_ladder(self):
        # The local mirror must agree with ladder.devig_power on every
        # book shape the verifier sees (1X2 and two-way).
        for odds in BOOKS:
            got = mm.devig_power(odds, k=1)
            want = ladder.devig_power(odds, k=1)
            self.assertEqual(len(got), len(want))
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, places=9, msg="odds %r" % (odds,))
            self.assertAlmostEqual(sum(got), 1.0, places=9)

    def test_devig_power_coventry_values(self):
        self.assertEqual(tuple(mm.devig_power(list(COVENTRY), k=1)),
                         COVENTRY_POWER)

    def test_devig_power_no_margin_is_proportional(self):
        # Booksum <= 1: no margin to remove, power e=1 == proportional.
        self.assertEqual(tuple(mm.devig_power([3.00, 3.00, 3.00], k=1)),
                         tuple(mm.devig_proportional_list([3.00, 3.00, 3.00], k=1)))

    def test_devig_power_rejects_dead_odds(self):
        with self.assertRaises(ValueError):
            mm.devig_power([2.44, 0.0, 3.03], k=1)

    def test_devig_power_rejects_non_finite_odds(self):
        # D2 review (6 Dec 2026): NaN/inf must raise exactly as
        # ladder._check_odds raises — a NaN odd must never silently
        # poison the probabilities (the mirror used to return NaNs).
        import math
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError, msg="odds %r" % (bad,)):
                mm.devig_power([2.44, bad, 3.03], k=1)
            with self.assertRaises(ValueError, msg="odds %r" % (bad,)):
                ladder.devig_power([2.44, bad, 3.03], k=1)
        with self.assertRaises(ValueError):
            mm.devig_power([1.0, 2.0, 3.0], k=1)

    def test_devig_power_k_two_matches_ladder(self):
        # k != 1 (used by the Double Chance sum/2 path shape).
        for odds in ([2.44, 3.59, 3.03], [1.05, 20.0, 50.0]):
            got = mm.devig_power(odds, k=2)
            want = ladder.devig_power(odds, k=2)
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, places=9, msg="odds %r" % (odds,))
            self.assertAlmostEqual(sum(got), 2.0, places=9)


class TestDevigSwitch(unittest.TestCase):
    def test_devig_1x2_default_is_power(self):
        probs = mm.devig_1x2({"Home": 2.44, "Draw": 3.59, "Away": 3.03})
        self.assertEqual((probs["Home"], probs["Draw"], probs["Away"]),
                         COVENTRY_POWER)

    def test_devig_1x2_with_meta_records_power(self):
        probs, meta = mm.devig_1x2_with_meta(
            {"Home": 2.44, "Draw": 3.59, "Away": 3.03})
        self.assertEqual(meta["method_requested"], "power")
        self.assertEqual(meta["method_used"], "power")
        self.assertIsNone(meta["fallback"])
        self.assertEqual((probs["Home"], probs["Draw"], probs["Away"]),
                         COVENTRY_POWER)

    def test_devig_1x2_proportional_still_available(self):
        probs = mm.devig_1x2({"Home": 2.44, "Draw": 3.59, "Away": 3.03},
                             method="proportional")
        self.assertEqual((probs["Home"], probs["Draw"], probs["Away"]),
                         COVENTRY_PROP)

    def test_devig_1x2_unknown_method_raises(self):
        with self.assertRaises(ValueError):
            mm.devig_1x2({"Home": 2.44, "Draw": 3.59, "Away": 3.03},
                         method="multiplicative")

    def test_devig_1x2_nan_odd_returns_none(self):
        # D2 review (6 Dec 2026): a NaN odd is unusable, not a NaN
        # probability — the verifier must not trust a NaN fair price.
        probs, meta = mm.devig_1x2_with_meta(
            {"Home": 2.44, "Draw": float("nan"), "Away": 3.03})
        self.assertIsNone(probs)
        self.assertIsNone(meta["method_used"])

    def test_devig_1x2_no_root_fallback_is_recorded(self):
        # D2 review (6 Dec 2026): [1.01, 1.01, 1.01] has no root below
        # hi=64, so both mirrors fall back to proportional — and the
        # meta must say so (it used to say "power" with no fallback).
        probs, meta = mm.devig_1x2_with_meta(
            {"Home": 1.01, "Draw": 1.01, "Away": 1.01})
        self.assertEqual(meta["method_used"], "proportional")
        self.assertEqual(meta["fallback"], "power-no-root-fallback")
        self.assertAlmostEqual(probs["Home"], 1.0 / 3.0, places=9)

    def test_devig_two_way_default_is_power(self):
        p_over, fb = mm.devig_two_way(1.90, 1.90)
        self.assertFalse(fb)
        self.assertAlmostEqual(p_over, 0.5, places=9)
        p_over, _fb = mm.devig_two_way(2.00, 1.80)
        want = ladder.devig_power([2.00, 1.80], k=1)[0]
        self.assertAlmostEqual(p_over, want, places=9)

    def test_devig_two_way_proportional_still_available(self):
        p_over, fb = mm.devig_two_way(2.00, 1.80, method="proportional")
        self.assertFalse(fb)
        self.assertAlmostEqual(p_over, (1.0 / 2.00) / (1.0 / 2.00 + 1.0 / 1.80),
                             places=9)

    def test_devig_two_way_unknown_method_raises(self):
        # D2 review (6 Dec 2026): unknown method must raise here too,
        # matching devig_1x2_with_meta — it used to silently fall
        # through to proportional, indistinguishable from intentional.
        with self.assertRaises(ValueError):
            mm.devig_two_way(2.00, 1.80, method="banana")

    def test_devig_two_way_nan_returns_none(self):
        # D2 review (6 Dec 2026): a NaN odd is unusable.
        p_over, fb = mm.devig_two_way(float("nan"), 1.80)
        self.assertIsNone(p_over)
        self.assertFalse(fb)

    def test_devig_two_way_no_root_fallback_is_recorded(self):
        # D2 review (6 Dec 2026): [1.01, 1.01] has no root, so the
        # proportional fallback runs and fb must be True.
        p_over, fb = mm.devig_two_way(1.01, 1.01)
        self.assertTrue(fb)
        self.assertAlmostEqual(p_over, 0.5, places=9)


class TestFairPriceSource(unittest.TestCase):
    def test_default_source_is_power(self):
        resolved = mm.resolve_fair_price_source({})
        self.assertEqual(resolved["source"], "power")
        self.assertEqual(resolved["devig_method"], "power")
        self.assertIsNone(resolved.get("finding"))

    def test_live_params_resolve_to_power(self):
        params_path = os.path.join(_STAGE, "verifier_params.json")
        with open(params_path) as fh:
            import json
            params = json.load(fh)
        self.assertEqual(params["devig_method"], "power")
        resolved = mm.resolve_fair_price_source(params)
        self.assertEqual(resolved["source"], "power")

    def test_unknown_method_falls_back_to_power(self):
        resolved = mm.resolve_fair_price_source({"devig_method": "banana"})
        self.assertEqual(resolved["source"], "power")
        self.assertEqual(resolved["devig_method"], "power")
        self.assertIn("banana", resolved.get("finding") or "")

    def test_oo_epc_still_accepted(self):
        resolved = mm.resolve_fair_price_source({"devig_method": "oo_epc"})
        self.assertEqual(resolved["source"], "oo_epc")
        self.assertEqual(resolved["devig_method"], "oo_epc")

    def test_fl_glm_guard_falls_back_to_power(self):
        # FL-GLM claiming fitted with no per-family CI excluding 0 must
        # fall back to the odds-only method — which is power now.
        params = {"devig_method": "power",
                  "fl_glm": {"status": "fitted",
                             "per_family": {"totals": {"parameter": 0.05,
                                                       "ci_excludes_zero": False}}}}
        resolved = mm.resolve_fair_price_source(params)
        self.assertEqual(resolved["source"], "power")
        self.assertIsNotNone(resolved.get("finding"))


class TestMarketLevelSync(unittest.TestCase):
    """The verifier's _margin_removed_implied_for_market agrees with
    the engine's margin_removed_implied_for_market (D4 market-level
    sync — the pin the rederive docstring promises)."""

    def _agree(self, market, outcome):
        got = rd._margin_removed_implied_for_market(market, outcome)
        want = gs.margin_removed_implied_for_market(market, outcome)
        self.assertEqual(got, want, "market %r outcome %r" % (market, outcome))
        return got

    def test_1x2_agrees(self):
        m = {"name": "1X2",
             "outcomes": {"Home": 2.44, "Draw": 3.59, "Away": 3.03}}
        self.assertAlmostEqual(self._agree(m, "Home"), 0.4024231886202623, places=9)

    def test_double_chance_agrees(self):
        m = {"name": "Double Chance",
             "outcomes": {"Home or Draw": 1.20, "Home or Away": 3.50,
                          "Draw or Away": 1.30}}
        self._agree(m, "Home or Draw")

    def test_goal_bounds_agrees(self):
        m = {"name": "Goal Bounds",
             "outcomes": {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4,
                          "4": 5.0, "5+": 8.0, "1-3": 1.90, "2-4": 2.10}}
        self._agree(m, "1-3")
        self._agree(m, "2-4")

    def test_excluded_goals_k_minus_one(self):
        # Alaves v Espanyol, 5 Dec fix: a 1.03 shot reads ~88.8%,
        # not ~18.7% (the phantom +53pt edge bug).
        m = {"name": "Excluded Goals",
             "outcomes": {"0": 1.06, "1": 1.19, "2": 1.29,
                          "3": 1.21, "4": 1.11, "5+": 1.08}}
        self.assertAlmostEqual(self._agree(m, "5+"), 0.888, places=2)
        total = sum(self._agree(m, k) for k in m["outcomes"])
        self.assertAlmostEqual(total, 5.0, places=2)

    def test_dead_odds_return_none_not_raise(self):
        dead_excl = {"name": "Excluded Goals",
                     "outcomes": {"0": 0.0, "1": 1.03, "2": 1.1,
                                  "3": 1.16, "4": 1.19, "5+": 1.65}}
        self.assertIsNone(self._agree(dead_excl, "5+"))
        dead_1x2 = {"name": "1X2",
                    "outcomes": {"Home": 2.44, "Draw": 0.0, "Away": 3.03}}
        self.assertIsNone(self._agree(dead_1x2, "Home"))

    def test_unknown_outcome_is_none(self):
        m = {"name": "1X2",
             "outcomes": {"Home": 2.44, "Draw": 3.59, "Away": 3.03}}
        self.assertIsNone(self._agree(m, "Home or Draw"))
        self.assertIsNone(rd._margin_removed_implied_for_market(None, "Home"))

    def test_excluded_single_outcome_is_none(self):
        # D2 review (6 Dec 2026): K-1 needs at least 2 outcomes.
        m = {"name": "Excluded Goals", "outcomes": {"0": 1.06}}
        self.assertIsNone(self._agree(m, "0"))

    def test_goal_bounds_missing_exact_key_is_none(self):
        # D2 review (6 Dec 2026): the partition needs every exact key.
        m = {"name": "Goal Bounds",
             "outcomes": {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4,
                          "4": 5.0, "1-3": 1.90}}
        self.assertIsNone(self._agree(m, "1-3"))

    def test_non_numeric_and_nan_odds_are_none(self):
        # D2 review (6 Dec 2026): the dead-odds guard rejects NaN too
        # (o != o) and non-numeric values — never a raise.
        import math
        m = {"name": "1X2",
             "outcomes": {"Home": 2.44, "Draw": float("nan"), "Away": 3.03}}
        self.assertIsNone(self._agree(m, "Home"))
        m2 = {"name": "1X2",
              "outcomes": {"Home": 2.44, "Draw": "abc", "Away": 3.03}}
        self.assertIsNone(rd._margin_removed_implied_for_market(m2, "Home"))
        # The engine agrees on the NaN case (its guard is identical).
        self.assertIsNone(gs.margin_removed_implied_for_market(m, "Home"))


class TestLoadParamsDevigMethod(unittest.TestCase):
    """D2 review (6 Dec 2026): load_params rejects an unknown
    devig_method at load time (fail loudly, no silent defaults) —
    a typo used to crash every leg's D5/D6 fit mid-run."""

    def test_unknown_devig_method_raises(self):
        import json
        import tempfile
        from engine import goat_verifier as gv
        with open(os.path.join(_STAGE, "verifier_params.json")) as fh:
            live = json.load(fh)
        live["devig_method"] = "banana"
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as fh:
            json.dump(live, fh)
            path = fh.name
        try:
            with self.assertRaises(ValueError) as ctx:
                gv.load_params(path)
            self.assertIn("banana", str(ctx.exception))
        finally:
            os.unlink(path)

    def test_known_devig_methods_load(self):
        # A known method must load cleanly (the value check must not
        # reject a legitimate method). Builds on the live params file
        # so all required keys are present.
        import json
        import tempfile
        from engine import goat_verifier as gv
        with open(os.path.join(_STAGE, "verifier_params.json")) as fh:
            live = json.load(fh)
        for method in ("power", "proportional", "oo_epc"):
            params = dict(live)
            params["devig_method"] = method
            with tempfile.NamedTemporaryFile("w", suffix=".json",
                                             delete=False) as fh:
                json.dump(params, fh)
                path = fh.name
            try:
                loaded = gv.load_params(path)
                self.assertEqual(loaded["devig_method"], method)
            finally:
                os.unlink(path)


class TestRule25EvUsesPower(unittest.TestCase):
    """D2 review (6 Dec 2026): _rule25_ev (goal_verifier.py) names
    the power de-vig explicitly — it must not silently follow a
    future default change. Pinned on the floor fixture's 1X2
    (1.30, 5.00, 10.50): power gives p_win 0.7509 / p_draw 0.1724,
    so a DNB Home @1.23 target has EV +9.6 pts; proportional would
    give +7.7 pts. The two methods are far enough apart that this
    assertion pins the method, not just the arithmetic."""

    def test_rule25_ev_is_power(self):
        from engine import goal_verifier as gv
        event = {"eventId": "sr:match:9001",
                 "odds": {"markets": [
                     {"id": "1", "name": "1X2", "specifier": "",
                      "outcomes": {"Home": 1.30, "Draw": 5.00,
                                   "Away": 10.50}}]}}
        target = {"market": "Draw No Bet", "outcome": "Home", "odds": 1.23}
        ev = gv._rule25_ev(target, event)
        self.assertIsNotNone(ev)
        self.assertAlmostEqual(ev, 9.6, places=1)
        # And it is NOT the proportional value (+7.7).
        probs = mm.devig_1x2({"Home": 1.30, "Draw": 5.00, "Away": 10.50},
                             method="proportional")
        fair = (1.0 - probs["Draw"]) / probs["Home"]
        prop_ev = probs["Home"] * (1.23 - fair) * 100
        self.assertAlmostEqual(prop_ev, 7.7, places=1)
        self.assertNotAlmostEqual(ev, prop_ev, places=1)


if __name__ == "__main__":
    unittest.main()
