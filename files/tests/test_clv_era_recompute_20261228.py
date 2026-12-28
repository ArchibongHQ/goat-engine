"""Lane 4562 R1 tests: denominator one closing value recomputation."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from clv_era_recompute import recompute_day, recompute_era  # noqa: E402

STAMP = {k: "x" for k in ("a", "b", "c", "d", "e", "f", "g", "h")}


def pick(eid="e1", odds=2.0, spec=""):
    return {"eventId": eid, "market": "1X2", "specifier": spec,
            "outcome": "Home", "odds": odds}


def close(eid="e1", odds=1.8, spec="", usable=True, reason=None,
          retrieved="2026-12-10T14:40:00Z", kickoff="2026-12-10T15:00:00Z"):
    return {"eventId": eid, "market": "1X2", "specifier": spec,
            "outcome": "Home", "odds": odds, "usable": usable,
            "unusable_reason": reason, "retrieved_at": retrieved,
            "kickoff_utc": kickoff}


class R1Test(unittest.TestCase):
    def test_dispositions_sum_and_mean(self):
        r = recompute_day([pick(), pick("e2"), pick("e3")],
                          [close(), close("e2", usable=False, reason="no_pair")],
                          STAMP)
        self.assertEqual(sum(r["dispositions"].values()), 3)
        self.assertEqual(r["dispositions"]["consumed"], 1)
        self.assertEqual(r["dispositions"]["closing_unusable"], 1)
        self.assertEqual(r["dispositions"]["missing_closing_row"], 1)
        self.assertAlmostEqual(r["mean_log"], math.log(2.0 / 1.8), places=9)
        self.assertEqual(r["coverage"], {"consumed": 1, "denominator": 3})

    def test_exact_identity_specifier_mismatch_missing(self):
        r = recompute_day([pick(spec="total=2.5")], [close(spec="")], STAMP)
        self.assertEqual(r["dispositions"]["missing_closing_row"], 1)
        self.assertIsNone(r["mean_log"])

    def test_late_capture_refused(self):
        r = recompute_day([pick()], [close(retrieved="2026-12-10T15:00:00Z")], STAMP)
        self.assertEqual(r["dispositions"]["late_capture"], 1)

    def test_ambiguous_duplicate(self):
        r = recompute_day([pick()], [close(), close(odds=1.9)], STAMP)
        self.assertEqual(r["dispositions"]["ambiguous_duplicate"], 1)
        self.assertIsNone(r["mean_log"])

    def test_reconciliation_rounding(self):
        rec = {"mean_log": round(math.log(2.0 / 1.8), 4), "n_with_closing": 1,
               "denominator": 1, "decimals": 4}
        r = recompute_day([pick()], [close()], STAMP, recorded=rec)
        self.assertEqual(r["reconciliation"]["status"], "match")
        bad = dict(rec, mean_log=0.5)
        r2 = recompute_day([pick()], [close()], STAMP, recorded=bad)
        self.assertEqual(r2["reconciliation"]["status"], "finding")
        bad2 = dict(rec, n_with_closing=2)
        r3 = recompute_day([pick()], [close()], STAMP, recorded=bad2)
        self.assertEqual(r3["reconciliation"]["status"], "finding")

    def test_era_b_no_pooled_era_a_pooled(self):
        days = {"2026-12-02": ([pick()], [close()])}
        b = recompute_era(days, "B", STAMP)
        self.assertNotIn("pooled", b)
        a = recompute_era(days, "A", STAMP)
        self.assertEqual(a["pooled"]["coverage"]["denominator"], 1)

    def test_short_stamp_refused(self):
        with self.assertRaises(ValueError):
            recompute_day([pick()], [close()], {"a": "x"})


if __name__ == "__main__":
    unittest.main()
