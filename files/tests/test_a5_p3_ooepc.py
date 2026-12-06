#!/usr/bin/env python3
"""Tests for the P3 OO-EPC de-vig hook in A5 (grading.devig_1x2_method
+ clv.closing_price_from_football_data devig_method).

Approved by Peter 1 Dec 2026 ~19:50 WAT (arXiv proposal P3, OO-EPC part).
E5 owns the OO-EPC implementation (builds/holistic/E5/ladder.py);
A5 consumes it through a clean hook. D2 (approved 3 Dec 2026) changed
the default de-vig to power: power is live now, OO-EPC is the shadow
trial (it becomes live only if it wins the devig trial at n >= 300 AND
Peter approves) — the OO-EPC hook stays opt-in by design.

Run: python3 -m unittest discover -s tests -v   (from the goal files dir)
or:  python3 tests/test_a5_p3_ooepc.py
"""

import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clv as clv_mod
import grading

# Real football-data closing row (Notts County v Stevenage, E2, 21 Nov 2026),
# copied from test_item5_scoring.py — no invented closing numbers.
FD_ROW = {"Div": "E2", "Date": "2026-11-21", "HomeTeam": "Notts County",
          "AwayTeam": "Stevenage", "AvgCH": 1.99, "AvgCD": 3.35,
          "AvgCA": 3.67, "MaxCH": 2.05, "MaxCD": 3.5, "MaxCA": 3.9,
          "BFECH": 2.1, "BFECD": 3.55, "BFECA": 4.0,
          "AvgC>2.5": 2.11, "AvgC<2.5": 1.67,
          "MaxC>2.5": 2.2, "MaxC<2.5": 1.75,
          "BFEC>2.5": 2.14, "BFEC<2.5": 1.7}
FD_INDEX = {("E2", "Notts County", "Stevenage", "2026-11-21"): FD_ROW}
FD_META = {"generated_at": "2026-12-01T02:51:37Z",
           "latest_date_by_division": {"E2": "2026-11-28"}}
FD_BLOCK = {"eventId": "sr:match:999", "covered": True, "division": "E2",
            "data_through": "2026-11-28",
            "home_team": {"football_data_name": "Notts County"},
            "away_team": {"football_data_name": "Stevenage"}}


class TestDevigMethodDefault(unittest.TestCase):
    def test_default_is_power_and_unchanged(self):
        # D2 (approved 3 Dec 2026): the default de-vig is power now,
        # not proportional — power is live, OO-EPC is the shadow trial.
        probs = grading.devig_1x2_method(2.44, 3.59, 3.03)[:3]
        out = grading.devig_1x2_method(2.44, 3.59, 3.03)
        self.assertEqual(out[:3], probs)
        # Power de-vig of the Coventry v Ipswich 2.44/3.59/3.03 triple
        # (verified against grading.devig_1x2_method / ladder.devig_power);
        # the old proportional values were
        # (0.4024231886202623, 0.27351325354691924, 0.3240635578328185).
        self.assertEqual(out[:3], (0.40363310163093596, 0.27253031786082,
                                   0.32383658050824404))
        self.assertEqual(out[3], "power")
        self.assertIsNone(out[4])

    def test_unknown_method_raises(self):
        with self.assertRaises(ValueError):
            grading.devig_1x2_method(2.44, 3.59, 3.03, method="shin")


class TestOoEpcHook(unittest.TestCase):
    def test_oo_epc_sums_to_one_and_differs_from_proportional(self):
        # Coventry v Ipswich 1X2 2.44/3.59/3.03 (live 1 Dec values).
        p_home, p_draw, p_away, used, fb = grading.devig_1x2_method(
            2.44, 3.59, 3.03, method="oo_epc")
        self.assertEqual(used, "oo_epc")
        self.assertIsNone(fb)
        self.assertAlmostEqual(p_home + p_draw + p_away, 1.0, places=9)
        prop = grading.devig_1x2(2.44, 3.59, 3.03)
        self.assertNotAlmostEqual(p_home, prop[0], places=3)
        # OO-EPC fair 12 sits just under the proportional 1.376.
        fair12 = 1.0 / (1.0 - p_draw)
        self.assertAlmostEqual(fair12, 1.374, delta=0.005)

    def test_oo_epc_falls_back_when_e5_unavailable(self):
        real = grading._load_e5_ladder
        grading._load_e5_ladder = lambda: None
        try:
            out = grading.devig_1x2_method(2.44, 3.59, 3.03, method="oo_epc")
        finally:
            grading._load_e5_ladder = real
        self.assertEqual(out[3], "proportional")
        self.assertIn("unavailable", out[4])
        self.assertEqual(out[:3], grading.devig_1x2(2.44, 3.59, 3.03))

    def test_oo_epc_constraint_failure_falls_back(self):
        # A heavy favourite + longshot book trips the OO-EPC constraint
        # (z >= pi/sigma for the longshot leg) — verified against E5:
        # devig_oo_epc([1.01, 1.5, 100.0]) returns used_fallback=True.
        out = grading.devig_1x2_method(1.01, 1.5, 100.0, method="oo_epc")
        self.assertEqual(out[3], "proportional")
        self.assertEqual(out[4], "oo-epc-constraint-failed")
        self.assertAlmostEqual(sum(out[:3]), 1.0, places=9)
        # And a book whose constraint holds does NOT fall back.
        ok = grading.devig_1x2_method(1.01, 50.0, 100.0, method="oo_epc")
        self.assertEqual(ok[3], "oo_epc")
        self.assertIsNone(ok[4])


class TestClvThreadThrough(unittest.TestCase):
    def _dc_pick(self):
        return {"eventId": "sr:match:999", "market_family": "double_chance",
                "outcome": "Home or Away", "specifier": "", "odds": 1.35}

    def test_default_thread_is_power(self):
        # D2 (approved 3 Dec 2026): the closing-price thread defaults
        # to the power de-vig now (was proportional).
        entry, reason = clv_mod.closing_price_from_football_data(
            self._dc_pick(), FD_INDEX, FD_META, FD_BLOCK, "2026-11-21")
        self.assertIsNone(reason)
        self.assertEqual(entry["consensus"]["devig_method"], "power")
        self.assertIsNone(entry["consensus"]["devig_fallback"])

    def test_oo_epc_thread_records_method(self):
        entry, reason = clv_mod.closing_price_from_football_data(
            self._dc_pick(), FD_INDEX, FD_META, FD_BLOCK, "2026-11-21",
            devig_method="oo_epc")
        self.assertIsNone(reason)
        self.assertEqual(entry["consensus"]["devig_method"], "oo_epc")
        self.assertTrue(entry["derived_from_closing_1x2_fair"])
        self.assertGreater(entry["odds"], 1.0)


class TestBiasedDevigWorsensLogloss(unittest.TestCase):
    """Proposals-doc §(c)3 mutation test, on synthetic scored fixtures:
    a deliberately biased de-vig must worsen log-loss measurably."""

    def test_biased_devig_worsens_logloss(self):
        rng = random.Random(11)
        tot = {"proportional": 0.0, "biased": 0.0}
        n = 0
        for _ in range(400):
            true = [rng.uniform(0.10, 0.25), rng.uniform(0.20, 0.30), 0.0]
            true[2] = 1.0 - true[0] - true[1]
            book = [1.0 / (t * 1.08) for t in true]  # 8% margin
            y = rng.choices([0, 1, 2], weights=true)[0]
            prop = grading.devig_1x2(*book)
            s = 1.0 / book[0] + 1.0 / book[2]  # biased: draw leg ignored
            biased = [(1.0 / book[0]) / s, 0.05, (1.0 / book[2]) / s]
            tot["proportional"] += -math.log(max(1e-12, prop[y]))
            tot["biased"] += -math.log(max(1e-12, biased[y]))
            n += 1
        self.assertLess(tot["proportional"] / n, tot["biased"] / n - 0.10)


if __name__ == "__main__":
    unittest.main()
