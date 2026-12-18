#!/usr/bin/env python3
"""B48/Q09: daily public record artifact and its publishable gate.

The artifact is built from scored records only, shows misses beside
wins, and is publishable only when every Q09 bar passes. Building
never publishes: published stays false and publish surfaces refuse.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import public_record_artifact as pra


def _day(root, date, wins, losses, units, clv_n=0, band_wins=None, band_losses=None):
    picks = []
    for i in range(wins + losses):
        pick = {"in_slip": True, "confidence": 60,
                "grade": {"outcome": "W" if i < wins else "L"}}
        if i < clv_n:
            pick["clv"] = {"clv": "available", "usable": True, "clv_log": 0.02,
                           "closing_source_tier": "sportybet"}
        picks.append(pick)
    os.makedirs(os.path.join(root, date))
    json.dump({
        "date": date, "picks": picks,
        "summary": {"overall": {"n_graded": wins + losses, "n_win": wins,
                                "n_loss": losses, "n_push": 0,
                                "profit_units": units}},
        "by_confidence_band": [{"band": "60-70%", "claimed": 0.65,
                                "n_win": wins if band_wins is None else band_wins,
                                "n_loss": losses if band_losses is None else band_losses}],
    }, open(os.path.join(root, date, "scores.json"), "w"))


class TestPublicRecordArtifact(unittest.TestCase):
    def test_thin_record_builds_but_is_not_publishable(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, "2026-12-16", 2, 1, 0.5, clv_n=1)
            _day(d, "2026-12-17", 1, 2, -1.5, clv_n=0)
            art = pra.build(d)
            self.assertFalse(art["published"])
            self.assertFalse(art["publishable"])
            self.assertEqual(art["scored_days"], 2)
            self.assertEqual(art["headline"]["sample_size"], 6)
            self.assertEqual(art["headline"]["hit_rate_pct"], 50.0)
            self.assertEqual(art["headline"]["flat_stake_units"], -1.0)
            self.assertIsNotNone(art["headline"]["hit_rate_ci"])
            self.assertEqual([r["losses"] for r in art["days"]], [1, 2])
            self.assertEqual(len(art["sources"]), 2)
            reasons = " ".join(art["gate"]["reasons"])
            self.assertIn("scored days 2 below 30", reasons)
            self.assertIn("below 300", reasons)
            self.assertIn("CLV coverage", reasons)
            md = pra.render_markdown(art)
            self.assertIn("No proven edge yet", md)
            self.assertIn("Published: no", md)
            for word in pra.BANNED_CLAIM_WORDS:
                self.assertNotIn(word, md.lower())

    def test_full_bars_pass_gate_but_still_not_published(self):
        with tempfile.TemporaryDirectory() as d:
            for day in range(1, 31):
                _day(d, "2026-11-%02d" % day, 6, 4, 1.0, clv_n=9)
            art = pra.build(d)
            self.assertEqual(art["scored_days"], 30)
            self.assertEqual(art["per_bin_min_resolved"], 300)
            self.assertEqual(art["gate"]["reasons"], [])
            self.assertTrue(art["publishable"])
            self.assertFalse(art["published"])

    def test_empty_record_invents_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            art = pra.build(d)
            self.assertFalse(art["publishable"])
            self.assertIsNone(art["headline"]["hit_rate_pct"])
            self.assertIsNone(art["headline"]["as_of_date"])
            self.assertIn("missing required field", " ".join(art["gate"]["reasons"]))

    def test_fingerprint_stable_and_source_bound(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, "2026-12-16", 2, 1, 0.5, clv_n=1)
            first, second = pra.build(d), pra.build(d)
            self.assertEqual(first["fingerprint"], second["fingerprint"])
            _day(d, "2026-12-17", 1, 0, 0.5, clv_n=1)
            self.assertNotEqual(first["fingerprint"], pra.build(d)["fingerprint"])

    def test_write_refuses_publish_surface_and_writes_elsewhere(self):
        with tempfile.TemporaryDirectory() as d:
            _day(d, "2026-12-16", 2, 1, 0.5, clv_n=1)
            with self.assertRaises(ValueError):
                pra.write(d, os.path.join(d, "app", "web-home"))
            art, paths = pra.write(d, os.path.join(d, "out"))
            self.assertEqual(len(paths), 2)
            written = json.load(open(paths[0]))
            self.assertEqual(written["fingerprint"], art["fingerprint"])
            self.assertFalse(written["published"])


if __name__ == "__main__":
    unittest.main()
