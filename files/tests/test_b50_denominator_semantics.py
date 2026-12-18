#!/usr/bin/env python3
"""B50: one denominator definition for the confidence honesty feed.

Evidence (18 Dec 2026): claimed confidence counted an unstamped
decisive pick on a stamped day, while the CLV denominator (headline
picks as shipped) excluded it, and wins and losses came from the
summary. The three figures could describe three different pick sets.

One base population per day, headline picks as shipped
(clv.headline_picks): on a stamped day only in_slip legs, on a legacy
unstamped day only unlabelled rows. Named denominators derive from
that base and are reported in the denominators block: decisive
(headline win or loss) for the hit rate, claimed confidence over the
decisive headline picks with a recorded confidence, and CLV over all
headline picks including pushes and unsettled. A summary only day
keeps its summary counts and is named as the fallback it is.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calibration_website_feed as feed


def _write_day(root, date, picks, summary=None):
    os.makedirs(os.path.join(root, date))
    doc = {"date": date, "picks": picks,
           "summary": summary or {
               "overall": {"n_graded": 99, "n_win": 99, "n_loss": 99},
               "clv": {"n_picks": 999, "headline_n": 999,
                       "mean_clv_pct": 9.99}}}
    with open(os.path.join(root, date, "scores.json"), "w") as f:
        json.dump(doc, f)


def _pick(conf, outcome, **kw):
    row = {"confidence": conf, "grade": {"outcome": outcome},
           "clv": {"clv": "not_available"}}
    row.update(kw)
    return row


class DenominatorSemanticsTest(unittest.TestCase):
    def test_stamped_day_unstamped_decisive_counts_nowhere(self):
        with tempfile.TemporaryDirectory() as root:
            _write_day(root, "2026-12-17", [
                _pick(70.0, "W", in_slip=True),
                _pick(50.0, "L", in_slip=True),
                # Unstamped decisive pick on a stamped day: the B50
                # evidence row. It is in no denominator.
                _pick(100.0, "W"),
                _pick(100.0, "W", in_slip=False, labelled=True),
                # Push and unsettled headline picks: CLV base only.
                _pick(10.0, "P", in_slip=True),
                _pick(10.0, "no_result", in_slip=True),
            ])
            out = feed.build(root)
        self.assertEqual(out["wins"], 1)
        self.assertEqual(out["losses"], 1)
        self.assertEqual(out["decisive_picks"], 2)
        self.assertEqual(out["hit_rate_pct"], 50.0)
        self.assertEqual(out["claimed_confidence_n"], 2)
        self.assertEqual(out["claimed_confidence_pct"], 60.0)
        self.assertEqual(out["clv_record"]["denominator"], 4)
        den = out["denominators"]
        self.assertEqual(den["base"], "headline picks as shipped")
        self.assertEqual(den["headline_picks"], 4)
        self.assertEqual(den["decisive_picks"], 2)
        self.assertEqual(den["claimed_confidence_n"], 2)
        self.assertEqual(den["clv_denominator"], 4)
        self.assertEqual(den["summary_fallback_days"], 0)
        self.assertLessEqual(den["claimed_confidence_n"],
                             den["decisive_picks"])
        self.assertLessEqual(den["decisive_picks"], den["clv_denominator"])

    def test_legacy_unstamped_day_labelled_counts_nowhere(self):
        with tempfile.TemporaryDirectory() as root:
            _write_day(root, "2026-12-01", [
                _pick(80.0, "W"),
                _pick(40.0, "L"),
                _pick(100.0, "W", labelled=True),
                _pick(100.0, "W", gate_labels=["thin_data"]),
            ])
            out = feed.build(root)
        self.assertEqual(out["decisive_picks"], 2)
        self.assertEqual(out["hit_rate_pct"], 50.0)
        self.assertEqual(out["claimed_confidence_n"], 2)
        self.assertEqual(out["claimed_confidence_pct"], 60.0)
        self.assertEqual(out["clv_record"]["denominator"], 2)

    def test_decisive_without_confidence_named_subset(self):
        with tempfile.TemporaryDirectory() as root:
            _write_day(root, "2026-12-17", [
                _pick(90.0, "W", in_slip=True),
                {"in_slip": True, "grade": {"outcome": "L"},
                 "clv": {"clv": "not_available"}},
                _pick("high", "W", in_slip=True),
            ])
            out = feed.build(root)
        self.assertEqual(out["decisive_picks"], 3)
        self.assertEqual(out["claimed_confidence_n"], 1)
        self.assertEqual(out["claimed_confidence_pct"], 90.0)
        self.assertIn("with a recorded confidence",
                      out["claimed_confidence_denominator"])

    def test_summary_only_day_is_named_fallback(self):
        with tempfile.TemporaryDirectory() as root:
            _write_day(root, "2026-12-01", [], summary={
                "overall": {"n_graded": 5, "n_win": 3, "n_loss": 2},
                "clv": {"n_picks": 6, "headline_n": 3,
                        "mean_clv_pct": 1.0}})
            out = feed.build(root)
        self.assertEqual(out["wins"], 3)
        self.assertEqual(out["losses"], 2)
        self.assertEqual(out["decisive_picks"], 5)
        self.assertIsNone(out["claimed_confidence_pct"])
        self.assertEqual(out["claimed_confidence_n"], 0)
        self.assertEqual(out["clv_record"]["denominator"], 6)
        self.assertEqual(out["summary_fallback_days"], 1)
        self.assertEqual(out["denominators"]["summary_fallback_days"], 1)
        self.assertIn("summary", out["denominators"]["fallback"])


if __name__ == "__main__":
    unittest.main()
