"""Lane 4568 slice R2 tests: booked leg denominator, counted once."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from clv_booked_legs import recompute_booked_legs  # noqa: E402

STAMP = {("field_%d" % i): "value" for i in range(8)}


def leg(event="e1", reload_odds=2.0, booked=True, **kw):
    row = {"eventId": event, "market": "1X2", "specifier": "",
           "outcome": "Home", "booked": booked,
           "reload_odds": reload_odds, "odds": 9.9}
    row.update(kw)
    return row


def closing(event="e1", odds=1.8, **kw):
    row = {"eventId": event, "market": "1X2", "specifier": "",
           "outcome": "Home", "odds": odds, "usable": True,
           "retrieved_at": "2026-12-10T17:30:00Z",
           "kickoff_utc": "2026-12-10T18:00:00Z",
           "outcome_set_complete": True}
    row.update(kw)
    return row


class BookedLegsTest(unittest.TestCase):
    def test_identity_counted_once_across_slips(self):
        result = recompute_booked_legs(
            [leg(), leg(), leg()], [closing()], STAMP)
        self.assertEqual(result["coverage"],
                         {"consumed": 1, "denominator": 1})
        self.assertEqual(result["duplicate_legs_counted_once"], 2)
        self.assertAlmostEqual(result["mean_log"], math.log(2.0 / 1.8))

    def test_unbooked_named_and_excluded(self):
        result = recompute_booked_legs(
            [leg(), leg(event="e2", booked=False)], [closing()], STAMP)
        self.assertEqual(result["unbooked_rows_named"], 1)
        self.assertEqual(result["coverage"]["denominator"], 1)

    def test_reload_basis_never_built_price(self):
        result = recompute_booked_legs(
            [leg(reload_odds=None)], [closing()], STAMP)
        self.assertEqual(result["dispositions"]["reload_price_missing"], 1)
        self.assertIsNone(result["mean_log"])

    def test_backup_variant_refused(self):
        with self.assertRaises(ValueError):
            recompute_booked_legs([leg()], [closing()], STAMP,
                                  input_names=["booking_backup.json"])

    def test_dispositions_sum_and_late_and_duplicate(self):
        legs = [leg(), leg(event="e2"), leg(event="e3"), leg(event="e4")]
        rows = [closing(),
                closing(event="e2",
                        retrieved_at="2026-12-10T18:00:00Z"),
                closing(event="e3"), closing(event="e3")]
        result = recompute_booked_legs(legs, rows, STAMP)
        self.assertEqual(sum(result["dispositions"].values()), 4)
        self.assertEqual(result["dispositions"]["late_capture"], 1)
        self.assertEqual(result["dispositions"]["ambiguous_duplicate"], 1)
        self.assertEqual(result["dispositions"]["missing_closing_row"], 1)

    def test_short_stamp_refused(self):
        with self.assertRaises(ValueError):
            recompute_booked_legs([leg()], [closing()], {"a": "b"})


if __name__ == "__main__":
    unittest.main()
