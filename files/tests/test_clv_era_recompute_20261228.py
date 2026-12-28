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


class R1HostileTest(unittest.TestCase):
    """Lane 5103: lane 5095 blocker shapes read finding or a named
    disposition, never a match, never a crash."""

    def rec(self):
        return {"mean_log": round(math.log(2.0 / 1.8), 4),
                "n_with_closing": 1, "denominator": 1, "decimals": 4}

    def test_reconciliation_tamper_shapes_are_findings(self):
        for bad in (dict(self.rec(), mean_log=0.5, decimals=-3),
                    dict(self.rec(), mean_log=0.14, decimals=True),
                    dict(self.rec(), decimals="4"),
                    dict(self.rec(), decimals=-1000),
                    dict(self.rec(), decimals=13),
                    dict(self.rec(), mean_log=True),
                    dict(self.rec(), mean_log=None),
                    dict(self.rec(), mean_log=float("nan")),
                    dict(self.rec(), n_with_closing=True),
                    dict(self.rec(), denominator=1.0),
                    [1, 2], "junk"):
            r = recompute_day([pick()], [close()], STAMP, recorded=bad)
            self.assertEqual(r["reconciliation"]["status"], "finding", bad)

    def test_identity_is_exact_typed(self):
        for p, c in ((pick(eid=1), close(eid=True)),
                     (pick(eid=1), close(eid=1.0)),
                     (pick(spec=0), close(spec="")),
                     (pick(spec=False), close(spec=""))):
            r = recompute_day([p], [c], STAMP)
            self.assertEqual(r["dispositions"]["missing_closing_row"], 1)
        r = recompute_day([pick(eid=1)], [close(eid=1)], STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)

    def test_hostile_rows_never_crash_or_consume(self):
        cases = [
            ([pick(eid=["e1"])], [close()]),
            ([pick()], [close(usable=False, reason=["x"])]),
            (["junk"], [close()]),
            ([pick()], ["junk"]),
            ([pick(odds=10 ** 400)], [close()]),
            ([pick()], [close(odds=10 ** 400)]),
            ([pick()], [close(retrieved=123)]),
            ([pick()], [close(usable="false")]),
        ]
        for picks, rows in cases:
            r = recompute_day(picks, rows, STAMP)
            self.assertEqual(r["dispositions"]["consumed"], 0)
            self.assertEqual(sum(r["dispositions"].values()), len(picks))
        for complete in ("false", 0, False):
            row = close()
            row["outcome_set_complete"] = complete
            r = recompute_day([pick()], [row], STAMP)
            self.assertEqual(r["dispositions"]["incomplete_outcome_set"], 1)
        row = close()
        row["outcome_set_complete"] = True
        r = recompute_day([pick()], [row], STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)

    def test_capture_time_compares_as_instant(self):
        r = recompute_day([pick()],
                          [close(retrieved="2026-12-10T16:40:00+02:00")],
                          STAMP)
        self.assertEqual(r["dispositions"]["consumed"], 1)
        r = recompute_day([pick()],
                          [close(retrieved="2026-12-10T17:30:00+02:00")],
                          STAMP)
        self.assertEqual(r["dispositions"]["late_capture"], 1)
        for junk in ("not-a-time", "2026-12-10T14:40:00", None, 123):
            r = recompute_day([pick()], [close(retrieved=junk)], STAMP)
            self.assertEqual(r["dispositions"]["late_capture"], 1, junk)

    def test_stamp_values_must_be_named_text(self):
        for stamp in ({k: False for k in "abcdefgh"},
                      {k: 0 for k in "abcdefgh"},
                      {k: [] for k in "abcdefgh"}):
            with self.assertRaises(ValueError):
                recompute_day([pick()], [close()], stamp)


class R1EchoVolumeTest(unittest.TestCase):
    """Lane 5119: lane 5110 blocker shapes read finding or a bounded
    result, never a crash, never a raw echo, never unbounded volume."""

    def rec(self):
        return {"mean_log": round(math.log(2.0 / 1.8), 4),
                "n_with_closing": 1, "denominator": 1, "decimals": 4}

    def test_huge_integer_mean_is_finding_not_crash(self):
        for huge in (10 ** 400, -(10 ** 400)):
            r = recompute_day([pick()], [close()], STAMP,
                              recorded=dict(self.rec(), mean_log=huge))
            self.assertEqual(r["reconciliation"]["status"], "finding")

    def test_recorded_echo_keys_are_cleaned(self):
        hostile = "evil\nhttps://evil.example/\u202e" + "x" * 200
        rec = dict(self.rec())
        rec[hostile] = 1
        r = recompute_day([pick()], [close()], STAMP, recorded=rec)
        echo = r["reconciliation"]["recorded"]
        for key in echo:
            self.assertNotIn("\n", key)
            self.assertNotIn("\u202e", key)
            self.assertNotIn("https://", key)
            self.assertLessEqual(len(key), 120)
        self.assertIn("mean_log", echo)

    def test_unusable_reasons_volume_is_bounded(self):
        picks = [pick("e%d" % i) for i in range(300)]
        rows = [close("e%d" % i, usable=False, reason="reason_%d" % i)
                for i in range(300)]
        r = recompute_day(picks, rows, STAMP)
        self.assertEqual(r["dispositions"]["closing_unusable"], 300)
        self.assertEqual(sum(r["dispositions"].values()), 300)
        self.assertLessEqual(len(r["unusable_reasons"]), 17)
        self.assertEqual(sum(r["unusable_reasons"].values()), 300)
        self.assertIn("other_reasons", r["unusable_reasons"])


if __name__ == "__main__":
    unittest.main()
