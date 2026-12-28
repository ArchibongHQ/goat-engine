"""Claimed window aggregator tests, lane 4544 slice 2.

The aggregator reads slice 1 claimed_numerator counts only,
sums numerator, denominator and missing by day, prints all
counts beside the share, and refuses the fit by name below
90 percent claimed present, on a legacy uncomputed day not
named excluded, and on an empty window. No fit maths here.
"""
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import claimed_window as cw  # noqa: E402


def day(date, present, missing=0, invalid=0, **extra):
    denominator = present + missing + invalid
    row = {
        "date": date,
        "claimed_confidence_vs_hit_rate": {
            "claimed_numerator": {
                "decisive_denominator": denominator,
                "present": present,
                "missing": missing,
                "invalid": invalid,
                "present_share": (present / denominator
                                  if denominator else None),
                "missing_reasons": ({"claimed_probability_absent": missing}
                                    if missing else {}),
                "invalid_reasons": ({"claimed_probability_corrupt": invalid}
                                    if invalid else {}),
                "excluded_by_outcome": {"P": 1},
                "reconciled": True,
            },
        },
    }
    row.update(extra)
    return row


def legacy(date):
    return {"date": date, "claimed_confidence_vs_hit_rate": {}}


class ClaimedWindowTests(unittest.TestCase):
    def test_at_bar_returns_all_counts_beside_share(self):
        window = cw.aggregate_claimed_window([
            day("2026-12-29", 5), day("2026-12-30", 4, missing=1)])
        self.assertEqual(window["present"], 9)
        self.assertEqual(window["decisive_denominator"], 10)
        self.assertEqual(window["missing"], 1)
        self.assertEqual(window["invalid"], 0)
        self.assertEqual(window["present_share"], 0.9)
        self.assertEqual(window["bar"], 0.90)
        self.assertTrue(window["meets_bar"])
        self.assertEqual(window["days_included"],
                         ["2026-12-29", "2026-12-30"])
        self.assertEqual(window["days_excluded"], [])

    def test_below_bar_refuses_with_counts(self):
        with self.assertRaises(ValueError) as caught:
            cw.aggregate_claimed_window([
                day("2026-12-29", 8, missing=2)])
        message = str(caught.exception)
        self.assertIn("claimed_window_below_bar", message)
        self.assertIn("present 8", message)
        self.assertIn("denominator 10", message)
        self.assertIn("missing 2", message)

    def test_legacy_day_refuses_unless_named_excluded(self):
        with self.assertRaises(ValueError) as caught:
            cw.aggregate_claimed_window([
                legacy("2026-12-23"), day("2026-12-29", 10)])
        self.assertIn("claimed_window_legacy_uncomputed",
                      str(caught.exception))
        self.assertIn("2026-12-23", str(caught.exception))
        window = cw.aggregate_claimed_window(
            [legacy("2026-12-23"), day("2026-12-29", 10)],
            excluded={"2026-12-23": "legacy row, numerator never "
                                    "backfilled"})
        self.assertEqual(window["present"], 10)
        self.assertEqual(window["decisive_denominator"], 10)
        self.assertEqual(window["days_excluded"], [{
            "date": "2026-12-23",
            "reason": "legacy row, numerator never backfilled"}])

    def test_empty_window_refuses(self):
        with self.assertRaises(ValueError) as caught:
            cw.aggregate_claimed_window([])
        self.assertIn("claimed_window_empty", str(caught.exception))

    def test_zero_denominator_refuses_never_passed(self):
        with self.assertRaises(ValueError) as caught:
            cw.aggregate_claimed_window([day("2026-12-29", 0)])
        self.assertIn("claimed_window_zero_denominator",
                      str(caught.exception))

    def test_ineligible_day_excluded_by_name(self):
        window = cw.aggregate_claimed_window([
            day("2026-12-05", 0, missing=100,
                calibration_eligible=False),
            day("2026-12-29", 10)])
        self.assertEqual(window["present"], 10)
        self.assertEqual(window["days_excluded"], [{
            "date": "2026-12-05", "reason": "calibration_ineligible"}])

    def test_corrupt_counts_refuse(self):
        row = day("2026-12-29", 9, missing=1)
        block = row["claimed_confidence_vs_hit_rate"]["claimed_numerator"]
        block["present"] = 11
        with self.assertRaises(ValueError) as caught:
            cw.aggregate_claimed_window([row])
        self.assertIn("claimed_window_counts_corrupt",
                      str(caught.exception))
        self.assertIn("2026-12-29", str(caught.exception))

    def test_boolean_count_refuses(self):
        row = day("2026-12-29", 1)
        block = row["claimed_confidence_vs_hit_rate"]["claimed_numerator"]
        block["present"] = True
        with self.assertRaises(ValueError):
            cw.aggregate_claimed_window([row])

    def test_duplicate_date_refuses(self):
        with self.assertRaises(ValueError) as caught:
            cw.aggregate_claimed_window([
                day("2026-12-29", 10), day("2026-12-29", 10)])
        self.assertIn("claimed_window_duplicate_date",
                      str(caught.exception))

    def test_excluded_unknown_date_and_blank_reason_refuse(self):
        with self.assertRaises(ValueError):
            cw.aggregate_claimed_window(
                [day("2026-12-29", 10)],
                excluded={"2026-12-01": "not in window"})
        with self.assertRaises(ValueError):
            cw.aggregate_claimed_window(
                [legacy("2026-12-23"), day("2026-12-29", 10)],
                excluded={"2026-12-23": "  "})

    def test_per_day_rows_and_reason_maps_sum(self):
        window = cw.aggregate_claimed_window([
            day("2026-12-29", 19, missing=1),
            day("2026-12-30", 18, invalid=2)])
        self.assertEqual(
            sum(r["present"] for r in window["per_day"]),
            window["present"])
        self.assertEqual(
            sum(r["decisive_denominator"] for r in window["per_day"]),
            window["decisive_denominator"])
        self.assertEqual(window["missing_reasons"],
                         {"claimed_probability_absent": 1})
        self.assertEqual(window["invalid_reasons"],
                         {"claimed_probability_corrupt": 2})
        self.assertEqual(window["excluded_by_outcome"], {"P": 2})
        self.assertEqual(window["per_day"][0]["present_share"], 0.95)


if __name__ == "__main__":
    unittest.main()
