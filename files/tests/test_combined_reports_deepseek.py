"""Combined reports DeepSeek tests, written in full sentences.

These tests cover the two gaps this change builds. The first gap is
the sample aware calibration ladder from recommendation seven. The
second gap is the shrunk combined score weighting from recommendation
two. Every other DeepSeek recommendation already had merged or queued
work, and the coverage record in the docs folder names that evidence
item by item so this change does not duplicate a lane.
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import calibration_ladder as ladder  # noqa: E402


class LadderRungTests(unittest.TestCase):
    def test_small_family_keeps_interim_band_map(self):
        self.assertEqual(ladder.method_for_sample(0),
                         "interim_band_map")
        self.assertEqual(ladder.method_for_sample(299),
                         "interim_band_map")

    def test_medium_family_fits_beta_calibration(self):
        self.assertEqual(ladder.method_for_sample(300), "beta")
        self.assertEqual(ladder.method_for_sample(999), "beta")

    def test_large_family_uses_isotonic_only_when_non_monotone(self):
        self.assertEqual(ladder.method_for_sample(1000), "beta")
        self.assertEqual(
            ladder.method_for_sample(1000, non_monotone=True),
            "isotonic")
        self.assertEqual(
            ladder.method_for_sample(5000, non_monotone=True),
            "isotonic")

    def test_small_sample_record_prints_the_sample_size(self):
        pairs = [(0.6, 1)] * 40 + [(0.6, 0)] * 20
        record = ladder.ladder_for_pairs(pairs)
        self.assertEqual(record["method"], "interim_band_map")
        self.assertEqual(record["n_resolved"], 60)
        self.assertIn("60 resolved picks", record["reason"])
        self.assertFalse(record["promotable"])


class LadderFitTests(unittest.TestCase):
    def _overconfident_pairs(self, n, seed=7):
        rng = random.Random(seed)
        pairs = []
        for _ in range(n):
            stated = rng.choice([0.55, 0.65, 0.75, 0.85])
            true_rate = stated - 0.15
            pairs.append((stated, 1 if rng.random() < true_rate else 0))
        return pairs

    def test_beta_fit_beats_interim_on_overconfident_family(self):
        record = ladder.ladder_for_pairs(self._overconfident_pairs(800))
        self.assertEqual(record["method"], "beta")
        self.assertLess(record["held_out_log_loss_fitted"],
                        record["held_out_log_loss_interim"])
        self.assertIn("beta_params", record)

    def test_beta_map_is_monotone_and_bounded(self):
        values = [ladder.beta_calibrate(p, 1.2, 0.8, -0.3)
                  for p in (0.05, 0.3, 0.5, 0.7, 0.95)]
        self.assertEqual(values, sorted(values))
        self.assertTrue(all(0.0 < value < 1.0 for value in values))

    def test_isotonic_blocks_never_fall(self):
        pairs = [(0.1, 1), (0.2, 0), (0.3, 0), (0.8, 1), (0.9, 1)]
        blocks = ladder.fit_isotonic(pairs)
        rates = [block["rate"] for block in blocks]
        self.assertEqual(rates, sorted(rates))

    def test_family_report_groups_rows_and_names_methods(self):
        picks = []
        for index in range(50):
            picks.append({
                "market_family": "corners",
                "raw_prob": 60,
                "grade": {"outcome": "W" if index % 2 else "L"},
            })
        picks.append({"market_family": "corners", "raw_prob": 60,
                      "grade": {"outcome": "P"}})
        report = ladder.ladder_for_picks(picks)
        record = report["families"]["corners"]
        self.assertEqual(record["n_resolved"], 50)
        self.assertEqual(record["method"], "interim_band_map")
        self.assertIn("corners", ladder.render_text(report))


class CombinedWeightTests(unittest.TestCase):
    def test_weights_are_shrunk_halfway_toward_equal(self):
        import story_selector as selector
        weights = (selector.W_EDGE, selector.W_CONF, selector.W_DATA,
                   selector.W_LOWVAR, selector.W_NEWS)
        self.assertEqual(weights, (30.0, 20.0, 17.5, 17.5, 15.0))
        self.assertEqual(sum(weights), 100.0)
        self.assertTrue(selector.COMBINED_WEIGHTS_PROVISIONAL)
        self.assertEqual(
            selector.COMBINED_WEIGHTS_LEARNED_MIN_N_PER_FAMILY, 1000)

    def test_probability_derived_share_fell_from_sixty_to_fifty(self):
        import story_selector as selector
        self.assertEqual(selector.W_EDGE + selector.W_CONF, 50.0)


if __name__ == "__main__":
    unittest.main()
