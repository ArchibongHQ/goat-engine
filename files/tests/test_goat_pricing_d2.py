#!/usr/bin/env python3
"""D2 tests: live power de-vig, OO-EPC shadow trial, daily margin (goat_pricing.py).

The power solver itself lives in ladder.py (E5) — this module delegates
to it, so these tests pin the POLICY (power is live, OO-EPC never
decides, margin is measured from the odds supplied) and the delegation,
not a second solver.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goat_pricing as g

# Coventry v Ipswich, 1 Dec 2026, Bookie NG (from the live probe).
COVENTRY = [2.44, 3.59, 3.03]


class TestLiveIsPower(unittest.TestCase):
    def test_live_method_is_power(self):
        self.assertEqual(g.LIVE_DEVIG_METHOD, "shin (3-way) / power")
        self.assertEqual(g.SHADOW_DEVIG_METHOD, "oo_epc")
        self.assertEqual(g.LEGACY_DEVIG_METHOD, "proportional")

    def test_power_devig_sums_to_one(self):
        probs = g.power_devig(COVENTRY)
        self.assertAlmostEqual(sum(probs), 1.0, places=9)
        self.assertTrue(all(0.0 < p < 1.0 for p in probs))

    def test_power_loads_margin_onto_longshots(self):
        # Favourite–longshot bias correction: under power the favourite's
        # fair probability is HIGHER than under proportional (the margin
        # is loaded onto the longshots instead of spread evenly).
        power = g.power_devig(COVENTRY)
        booksum = sum(1.0 / o for o in COVENTRY)
        prop = [(1.0 / o) / booksum for o in COVENTRY]
        self.assertGreater(power[0], prop[0])
        self.assertLess(power[2], prop[2])

    def test_power_matches_ladder(self):
        # Delegation, not a second implementation: identical to ladder.
        import ladder
        self.assertEqual(g.power_devig(COVENTRY),
                         [float(p) for p in ladder.devig_power(COVENTRY, k=1)])

    def test_power_devig_1x2(self):
        p_home, p_draw, p_away = g.power_devig_1x2(*COVENTRY)
        self.assertAlmostEqual(p_home + p_draw + p_away, 1.0, places=9)
        self.assertAlmostEqual(p_home, 0.403633, places=5)

    def test_devig_live_record(self):
        rec = g.devig_live(COVENTRY)
        # P0 LIVE 14 Dec 2026: Shin for 3-way books, power otherwise.
        self.assertEqual(rec["method"], "shin")
        self.assertEqual(g.devig_live(COVENTRY[:2])["method"], "power")
        self.assertTrue(rec["decides"])
        self.assertAlmostEqual(rec["overround"], 0.018421, places=5)
        self.assertAlmostEqual(rec["booksum"], 1.018421, places=5)

    def test_power_rejects_bad_odds(self):
        for bad in ([1.0, 2.0], [2.0], [], ["x", 2.0]):
            with self.assertRaises(ValueError):
                g.power_devig(bad)


class TestOoEpcShadow(unittest.TestCase):
    def test_shadow_never_decides(self):
        rec = g.oo_epc_shadow(COVENTRY)
        self.assertEqual(rec["method"], "oo_epc")
        self.assertFalse(rec["decides"])
        self.assertEqual(rec["live_method"], "shin")  # 3-way live = Shin
        self.assertAlmostEqual(sum(rec["probabilities"]), 1.0, places=5)
        self.assertAlmostEqual(sum(rec["live_probabilities"]), 1.0, places=5)

    def test_shadow_matches_ladder(self):
        import ladder
        probs, fb = ladder.devig_oo_epc(COVENTRY, k=1)
        rec = g.oo_epc_shadow(COVENTRY)
        self.assertEqual(rec["used_fallback"], fb)
        for a, b in zip(rec["probabilities"], probs):
            self.assertAlmostEqual(a, b, places=5)

    def test_shadow_fallback_recorded(self):
        # Extreme overround forces OO-EPC's prescribed fallback.
        rec = g.oo_epc_shadow([1.05, 1.06, 1.07])
        if rec["used_fallback"]:
            self.assertEqual(rec["fallback_method"], "proportional")
            self.assertIsNotNone(rec["fallback_note"])


class TestMeasureMargins(unittest.TestCase):
    def test_measured_not_hardcoded(self):
        rows = [
            {"league": "E0", "family": "1x2", "odds": COVENTRY},
            {"league": "E0", "family": "1x2", "odds": [1.50, 4.00, 6.00]},
            {"league": "JAM", "family": "1x2", "odds": [2.00, 3.40, 3.80]},
        ]
        rec = g.measure_margins(rows)
        e0 = rec["by_league_family"]["E0|1x2"]
        self.assertEqual(e0["n"], 2)
        # (1/2.44+1/3.59+1/3.03-1) = 0.018421; (1/1.5+1/4+1/6-1) = 0.083333
        self.assertAlmostEqual(e0["min_overround"], 0.018421, places=5)
        self.assertAlmostEqual(e0["max_overround"], 0.083333, places=5)
        self.assertAlmostEqual(e0["mean_overround"], 0.050877, places=5)
        self.assertIn("JAM|1x2", rec["by_league_family"])
        self.assertEqual(rec["measured_on"], 3)
        self.assertEqual(rec["rows_skipped"], 0)

    def test_same_league_different_margin_inputs_differ(self):
        # The margin comes from the odds supplied: different odds give a
        # different measured margin (no hard-coded constant could do this).
        thin = g.measure_margins([{"league": "E0", "family": "1x2",
                                   "odds": [2.44, 3.59, 3.03]}])
        fat = g.measure_margins([{"league": "E0", "family": "1x2",
                                  "odds": [1.20, 5.00, 9.00]}])
        self.assertNotEqual(thin["overall"]["mean_overround"],
                            fat["overall"]["mean_overround"])

    def test_bad_rows_skipped_and_counted(self):
        rec = g.measure_margins([{"league": "E0", "family": "1x2", "odds": [1.0]},
                                 {"league": "E0", "family": "1x2"}])
        self.assertEqual(rec["measured_on"], 0)
        self.assertEqual(rec["rows_skipped"], 2)
        self.assertIsNone(rec["overall"])


class TestDevigTrialRecord(unittest.TestCase):
    def test_insufficient_data_below_min_n(self):
        rows = [{"odds": COVENTRY, "outcome": "home"}] * 5
        rec = g.devig_trial_record(rows)
        self.assertEqual(rec["status"], "insufficient_data")
        self.assertIsNone(rec["winner"])
        self.assertEqual(rec["live_method"], "shin")  # 3-way live = Shin
        self.assertIn("ONLY if it wins", rec["switch_rule"])

    def test_trial_judges_at_min_n_without_switching_live(self):
        rows = [{"odds": COVENTRY, "outcome": "home"}] * 300
        rec = g.devig_trial_record(rows)
        self.assertEqual(rec["status"], "ok")
        self.assertIsNotNone(rec["winner"])
        self.assertEqual(rec["live_method"], "shin")  # 3-way live = Shin
        for m in ("power", "oo_epc", "proportional"):
            self.assertIsNotNone(rec["methods"][m])

    def test_legacy_margin_removed_implied_still_proportional(self):
        # Back-compat: the legacy helper is unchanged arithmetic.
        self.assertAlmostEqual(g.margin_removed_implied(2.44, 1.018421),
                               (1 / 2.44) / 1.018421, places=9)


if __name__ == "__main__":
    unittest.main()
