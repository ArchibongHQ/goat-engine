#!/usr/bin/env python3
"""P0-2 tests: synthetic known-w recovery, Murphy identity, devig rules."""
import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import information_test as it


def synth_rows(w_true, n=4000, days=20, seed=11, engine_noise=0.9):
    """Outcomes drawn from the logit pool at w_true.

    Market logit ~ N(0.4, 0.8); engine logit = market + noise, so the
    engine carries signal only through the pool weight used to draw y.
    """
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        lm = rng.gauss(0.4, 0.8)
        le = lm + rng.gauss(0.0, engine_noise)
        p_pool = it._sigmoid(lm + w_true * (le - lm))
        rows.append({
            "date": f"2026-12-{1 + i % days:02d}",
            "y": 1 if rng.random() < p_pool else 0,
            "p_engine": it._sigmoid(le), "p_market": it._sigmoid(lm),
            "family": "totals", "tier": "obscure",
            "clv_log": 0.0, "profit_units": 0.0,
        })
    return it._prepare(rows)


class TestKnownWRecovery(unittest.TestCase):
    def test_recovers_w_0(self):
        rows = synth_rows(0.0)
        self.assertLess(it.fit_w(rows), 0.08)

    def test_recovers_w_03_within_ci(self):
        rows = synth_rows(0.3)
        w = it.fit_w(rows)
        lo, hi = it.cluster_bootstrap(rows, lambda s: it.fit_w(s),
                                      resamples=200, seed=3)
        self.assertLess(abs(w - 0.3), 0.12)
        self.assertLessEqual(lo, 0.3)
        self.assertGreaterEqual(hi, 0.3)

    def test_recovers_w_07(self):
        rows = synth_rows(0.7)
        self.assertLess(abs(it.fit_w(rows) - 0.7), 0.12)

    def test_prior_pulls_w_toward_03(self):
        rows = synth_rows(0.0, n=300)
        self.assertGreater(it.fit_w(rows, prior=True), it.fit_w(rows))


class TestMurphy(unittest.TestCase):
    def test_decomposition_sums_to_brier(self):
        rows = synth_rows(0.3, n=2000)
        for key in ("p_engine", "p_market"):
            m = it.murphy(rows, key)
            self.assertLess(m["identity_gap"], 1e-12)
            self.assertAlmostEqual(m["rel"] - m["res"] + m["unc"],
                                   m["brier_binned"], places=12)
            self.assertGreaterEqual(m["rel"], 0.0)
            self.assertGreaterEqual(m["res"], 0.0)
            self.assertGreater(m["unc"], 0.0)


class TestDevig(unittest.TestCase):
    def snaps(self):
        return {
            ("e1", "Over/Under", "total=2.5"):
                {"2026-12-01T10:00:00Z": {"Over 2.5": 1.90,
                                          "Under 2.5": 1.90}},
            ("e1", "Goal Bounds", ""):
                {"2026-12-01T10:00:00Z": {"1-3": 1.50, "2-4": 1.60,
                                          "0-2": 2.20}},
            ("e1", "1X2", ""):
                {"2026-12-01T10:00:00Z": {"Home": 2.0, "Draw": 3.5,
                                          "Away": 3.5}},
        }

    def test_partition_devig_sums(self):
        p, odds, ov, why = it._devigged(self.snaps(), "e1", "Over/Under",
                                        "total=2.5", "Over 2.5")
        self.assertIsNone(why)
        self.assertAlmostEqual(p, 0.5)
        self.assertAlmostEqual(ov, 2 / 1.9)

    def test_non_partition_excluded(self):
        p, odds, ov, why = it._devigged(self.snaps(), "e1", "Goal Bounds",
                                        "", "1-3")
        self.assertIsNone(p)
        self.assertEqual(why, "non_partition_market")
        self.assertEqual(odds, 1.50)  # closing odds still returned

    def test_double_chance_from_1x2(self):
        p, ov, why = it._dc_from_1x2(self.snaps(), "e1", "Home or Draw")
        self.assertIsNone(why)
        fair = [(1 / 2.0), (1 / 3.5), (1 / 3.5)]
        self.assertAlmostEqual(p, (fair[0] + fair[1]) / sum(fair))


class TestTiersAndSummary(unittest.TestCase):
    def test_tier_classifier(self):
        self.assertEqual(it.league_tier("Premier League"), "top5")
        self.assertEqual(it.league_tier("Serie A"), "top5")
        self.assertEqual(it.league_tier("Championship"), "mid")
        self.assertEqual(it.league_tier("Gamma Ethniki"), "obscure")
        self.assertEqual(it.league_tier(None), "obscure")

    def test_summarise_paired_diff_sign(self):
        # Engine perfect-ish, market coin flip: diffs must be negative.
        rows = []
        for i in range(400):
            y = i % 2
            rows.append({"date": f"2026-12-{1 + i % 10:02d}", "y": y,
                         "p_engine": 0.9 if y else 0.1,
                         "p_market": 0.5, "family": "1x2",
                         "tier": "top5", "clv_log": 0.01,
                         "profit_units": 0.5 if y else -1.0})
        b = it.summarise(rows, resamples=100)
        self.assertLess(b["brier_diff"], 0)
        self.assertLess(b["brier_diff_ci"][1], 0)
        self.assertGreater(b["w_hat"], 0.5)
        self.assertEqual(b["clv_coverage"], 1.0)


class TestBoardPanel(unittest.TestCase):
    def test_panel_renders_and_absent_file_is_plain(self):
        import build_report
        import json as _json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            absent = build_report._information_test_html(d)
            self.assertIn("not yet published", absent)
            rows = synth_rows(0.0, n=600)
            rep = it.build_report(rows, {}, resamples=50)
            with open(os.path.join(d, "information_test.json"), "w") as f:
                _json.dump(rep, f, default=str)
            panel = build_report._information_test_html(d)
            # Test-change-reason (lane 114): the heading no
            # longer carries the internal check code.
            self.assertIn("Information test:", panel)
            # Test-change-reason (lane 119): tier labels print
            # in full words, never the recorded short form.
            self.assertIn("top five leagues", panel)
            self.assertIn("less covered leagues", panel)
            self.assertNotIn("top5", panel)


if __name__ == "__main__":
    unittest.main()
