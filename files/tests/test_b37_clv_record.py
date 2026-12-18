#!/usr/bin/env python3
"""B37: denominator-consistent CLV record.

Evidence (18 Dec 2026): the website feed printed SportyBet close
coverage 18.2% and mean -0.15% with consensus/sharp reading as 0, and
the rolling reader pooled every tier over a different pick set, so the
three surfaces contradicted each other. One denominator (headline
picks as shipped), three tiers reported apart, a tier with no measured
close is not_available with a null mean (never 0), and rolling windows
recompute from per-pick rows instead of cached summary means.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calibration_website_feed as feed
import clv as clv_mod
import rolling as rolling_mod


def pick(in_slip=True, labelled=False, clv_log=None, tier="sportybet",
         consensus_log="absent", sharp_log=None, outcome="W"):
    row = {"in_slip": in_slip, "labelled": labelled,
           "grade": {"outcome": outcome, "profit_units": 0.5}}
    if clv_log is None:
        row["clv"] = {"clv": "not_available", "reason": "no close"}
    else:
        row["clv"] = {"clv": "available", "usable": True,
                      "clv_log": clv_log, "closing_source_tier": tier,
                      "reference": "bookie_close"}
    if consensus_log != "absent":
        row["consensus_clv"] = (
            {"consensus_clv": "not_available", "reason": "uncovered"}
            if consensus_log is None else
            {"consensus_clv": "available", "usable": True,
             "consensus_clv_log": consensus_log})
    row["sharp_clv"] = (
        {"sharp_clv": "not_available", "reason": "inactive"}
        if sharp_log is None else
        {"sharp_clv": "available", "sharp_clv_log": sharp_log})
    return row


class ClvRecordTest(unittest.TestCase):
    def test_one_denominator_three_tiers_apart(self):
        picks = [
            pick(clv_log=0.02, consensus_log=0.01, sharp_log=-0.03),
            pick(clv_log=None, consensus_log=None, sharp_log=None),
            # Board-only row: never in the denominator.
            pick(in_slip=False, labelled=True, clv_log=0.50,
                 consensus_log=0.50, sharp_log=0.50),
            # Soft-tier headline close: not the SportyBet headline.
            pick(clv_log=0.40, tier="soft", consensus_log=None),
        ]
        rec = clv_mod.clv_record(picks)
        self.assertEqual(rec["denominator"], 3)
        for tier in ("sportybet", "consensus", "sharp"):
            self.assertEqual(rec[tier]["denominator"], 3, tier)
            self.assertEqual(rec[tier]["n"], 1, tier)
            self.assertEqual(rec[tier]["coverage_pct"], 33.3, tier)
        self.assertEqual(rec["sportybet"]["mean_clv_pct"], 2.0)
        self.assertEqual(rec["consensus"]["mean_clv_pct"], 1.0)
        self.assertEqual(rec["sharp"]["mean_clv_pct"], -3.0)

    def test_unmeasured_tier_is_unavailable_never_zero(self):
        rec = clv_mod.clv_record([pick(clv_log=0.01), pick(clv_log=None)])
        for tier in ("consensus", "sharp"):
            self.assertEqual(rec[tier]["status"], "not_available", tier)
            self.assertIsNone(rec[tier]["mean_clv_pct"], tier)
            self.assertEqual(rec[tier]["n"], 0, tier)
            self.assertEqual(rec[tier]["coverage_pct"], 0.0, tier)
        # Consensus field absent on every row says so, apart from a
        # recorded-but-empty tier.
        self.assertIn("not recorded", rec["consensus"]["reason"])

    def test_empty_denominator_coverage_is_null(self):
        rec = clv_mod.clv_record([])
        self.assertEqual(rec["denominator"], 0)
        self.assertIsNone(rec["sportybet"]["coverage_pct"])
        self.assertIsNone(rec["sportybet"]["mean_clv_pct"])


class FeedRecordTest(unittest.TestCase):
    def _day(self, root, date, picks):
        os.makedirs(os.path.join(root, date))
        doc = {"date": date, "picks": picks,
               "summary": {"overall": {"n_graded": len(picks),
                                       "n_win": len(picks), "n_loss": 0},
                           # Stale cached summary: must not be trusted
                           # when per-pick rows exist.
                           "clv": {"n_picks": 999,
                                   "n_with_closing_price": 999,
                                   "mean_clv_pct": 9.99}},
               "by_confidence_band": []}
        with open(os.path.join(root, date, "scores.json"), "w") as f:
            json.dump(doc, f)

    def test_feed_recomputes_and_rolling_windows(self):
        with tempfile.TemporaryDirectory() as root:
            legacy = [pick(clv_log=0.10), pick(clv_log=None)]
            for row in legacy:
                row["in_slip"] = None
            self._day(root, "2026-12-10", legacy)
            self._day(root, "2026-12-17",
                      [pick(clv_log=-0.02), pick(clv_log=-0.04),
                       pick(in_slip=False, labelled=True, clv_log=0.90)])
            out = feed.build(root)
        self.assertEqual(out["scored_days"], 2)
        self.assertEqual(out["scored_shipped_days"], 1)
        rec = out["clv_record"]
        self.assertEqual(rec["denominator"], 4)
        self.assertEqual(rec["sportybet"]["n"], 3)
        self.assertEqual(rec["sportybet"]["coverage_pct"], 75.0)
        self.assertAlmostEqual(rec["sportybet"]["mean_clv_pct"], 1.33)
        self.assertEqual(out["clv_coverage_pct"], 75.0)
        self.assertAlmostEqual(out["mean_clv_pct"], 1.33)
        self.assertEqual(rec["consensus"]["status"], "not_available")
        self.assertIsNone(rec["consensus"]["mean_clv_pct"])
        self.assertEqual(rec["sharp"]["status"], "not_available")
        # Rolling 7 days to the latest scored date holds only 17 Dec.
        roll7 = out["clv_rolling"]["last_7"]
        self.assertEqual(roll7["denominator"], 2)
        self.assertEqual(roll7["sportybet"]["mean_clv_pct"], -3.0)
        roll30 = out["clv_rolling"]["last_30"]
        self.assertEqual(roll30["denominator"], 4)


class RollingReaderTest(unittest.TestCase):
    def test_rolling_clv_headline_sportybet_only_with_denominator(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "2026-12-16"))
            picks = [pick(clv_log=0.02),
                     pick(clv_log=0.40, tier="soft"),
                     pick(in_slip=False, labelled=True, clv_log=0.90),
                     pick(clv_log=None)]
            doc = {"date": "2026-12-16", "picks": picks,
                   "summary": {"overall": {"n_graded": 3, "n_win": 3,
                                           "n_loss": 0, "n_push": 0,
                                           "hit_rate": 1.0,
                                           "profit_units": 1.5,
                                           "roi": 0.5}}}
            with open(os.path.join(root, "2026-12-16", "scores.json"),
                      "w") as f:
                json.dump(doc, f)
            out = rolling_mod.rolling_for_date("2026-12-17", root)
        agg = out["last_7"]
        self.assertEqual(agg["n_clv"], 1)
        self.assertEqual(agg["mean_clv_pct"], 2.0)
        self.assertEqual(agg["clv_denominator"], 3)
        self.assertEqual(agg["clv_coverage_pct"], 33.3)
        self.assertEqual(agg["clv_record"]["consensus"]["status"],
                         "not_available")
        self.assertIsNone(agg["clv_record"]["sharp"]["mean_clv_pct"])
        day = out["days"][0]
        self.assertEqual(day["clv_denominator"], 3)
        self.assertEqual(day["mean_clv_pct"], 2.0)


if __name__ == "__main__":
    unittest.main()
