"""Tests for reprice.py — F5c pre-kickoff re-price at booking time.

Run: python3 -m unittest tests.test_reprice_f5c -v
(or: python3 tests/run_tests.py)
"""
import json
import math
import os
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name):
    import importlib.util
    path = os.path.join(FILES, name)
    spec = importlib.util.spec_from_file_location(name[:-3], path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


REPRICE = _load("reprice.py")


class RepriceDecisionCase(unittest.TestCase):
    def test_keep_when_live_at_or_above_morning_no_fair(self):
        d = REPRICE.reprice_decision(2.00, 2.10)
        self.assertEqual(d["action"], "keep")
        self.assertFalse(d["fair_close_available"])

    def test_reprice_when_shortened_no_fair_close(self):
        # Shortening alone, with no fair close, NEVER drops — the edge
        # may still be positive. It books at live and records.
        d = REPRICE.reprice_decision(2.00, 1.90)
        self.assertEqual(d["action"], "reprice")
        self.assertEqual(d["reason"][:len("shortened_vs_morning")],
                         "shortened_vs_morning")
        self.assertEqual(d["shortening_pct"], -5.0)

    def test_reprice_when_shortened_toward_fair_but_above_it(self):
        d = REPRICE.reprice_decision(2.00, 1.90, fair_close_odds=1.80)
        self.assertEqual(d["action"], "reprice")
        # Record rounds sharp edge to 4dp; compare at that precision.
        self.assertAlmostEqual(d["sharp_edge_live"],
                               round(1.90 / 1.80 - 1.0, 4))
        self.assertAlmostEqual(d["clv_log_vs_fair"],
                               round(math.log(1.90 / 1.80), 4))

    def test_drop_when_live_below_fair_close(self):
        d = REPRICE.reprice_decision(2.00, 1.80, fair_close_odds=1.95)
        self.assertEqual(d["action"], "drop")
        self.assertEqual(d["drop_reason"], "repriced_below_fair_close")
        self.assertLess(d["sharp_edge_live"], 0)

    def test_drop_when_adverse_lineup_and_shortened_no_fair(self):
        # D20-shrunk shift of -0.015 (one missing core starter at
        # nominal 0.15) + any shortening drops the leg.
        d = REPRICE.reprice_decision(2.00, 1.95,
                                     lineup_shift_against_pick=-0.015)
        self.assertEqual(d["action"], "drop")
        self.assertEqual(d["drop_reason"], "repriced_lineup_adverse")

    def test_no_lineup_drop_without_shortening(self):
        d = REPRICE.reprice_decision(2.00, 2.05,
                                     lineup_shift_against_pick=-0.035)
        self.assertEqual(d["action"], "keep")

    def test_no_lineup_drop_below_threshold(self):
        # A shift smaller than one missing starter (0.015) does not
        # trigger the lineup drop even with shortening.
        d = REPRICE.reprice_decision(2.00, 1.95,
                                     lineup_shift_against_pick=-0.010)
        self.assertEqual(d["action"], "reprice")

    def test_fail_open_on_missing_or_invalid_odds(self):
        for morning, live in [(None, 1.90), (2.00, None), (0.5, 1.90),
                              ("nonsense", 1.90), (2.00, 1.0)]:
            d = REPRICE.reprice_decision(morning, live,
                                         fair_close_odds=1.80)
            self.assertEqual(d["action"], "keep",
                             "fail open for %r/%r" % (morning, live))
            self.assertIn("reprice_unavailable", d["reason"])

    def test_clv_and_sharp_edge_forms(self):
        self.assertAlmostEqual(REPRICE.clv_log(2.00, 1.90),
                               math.log(2.00 / 1.90))
        self.assertAlmostEqual(REPRICE.sharp_edge(1.90, 2.00), -0.05)
        self.assertIsNone(REPRICE.clv_log(2.00, None))
        self.assertIsNone(REPRICE.sharp_edge(None, 2.00))


class FairCloseLoadingCase(unittest.TestCase):
    def _write_sharp(self, directory, doc):
        with open(os.path.join(directory, "sharp_closing.json"), "w") as f:
            json.dump(doc, f)

    def test_missing_file_is_empty_with_note(self):
        with tempfile.TemporaryDirectory() as d:
            closes, note = REPRICE.load_fair_closes(d)
            self.assertEqual(closes, {})
            self.assertIn("missing", note)

    def test_empty_file_is_empty_with_note(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_sharp(d, {})
            closes, note = REPRICE.load_fair_closes(d)
            self.assertEqual(closes, {})
            self.assertIn("no usable", note)

    def test_real_shape_parses_fair_odds(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_sharp(d, {
                "sr:match:1": {
                    "odds": {"Home": 2.27, "Draw": 3.15, "Away": 3.33},
                    "fair_odds": {"Home": 2.4023, "Draw": 3.3336,
                                  "Away": 3.5241},
                    "bookmaker": "pinnacle",
                    "source": "oddspapi:pinnacle:history"},
                "sr:match:2": {"odds": {"Home": 1.50},
                               "fair_odds": {}},
            })
            closes, note = REPRICE.load_fair_closes(d)
            self.assertEqual(set(closes), {"sr:match:1"})
            self.assertAlmostEqual(closes["sr:match:1"]["Home"], 2.4023)
            self.assertIn("1 fixtures", note)

    def test_fair_close_for_leg(self):
        closes = {"sr:match:1": {"Home": 2.40, "Draw": 3.33,
                                 "Away": 3.52}}
        leg = {"eventId": "sr:match:1", "outcome": "Home"}
        fair, why = REPRICE.fair_close_for_leg(closes, leg)
        self.assertEqual(fair, 2.40)
        self.assertEqual(why, "pinnacle_via_oddspapi")
        # Non-1X2 outcomes have no fair close today (F5b mapping owed).
        fair, why = REPRICE.fair_close_for_leg(
            closes, {"eventId": "sr:match:1", "outcome": "Over 2.5"})
        self.assertIsNone(fair)
        self.assertIn("non-1X2", why)
        # Unknown fixture: no fair close, never invented.
        fair, why = REPRICE.fair_close_for_leg(
            closes, {"eventId": "sr:match:9", "outcome": "Home"})
        self.assertIsNone(fair)


if __name__ == "__main__":
    unittest.main()
