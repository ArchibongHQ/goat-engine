"""Rebook booking reconcile (17 Dec 2026 evening defect).

Lottery rebook NPTXR6 updated codes.json and delivered the revised
code, but booking_2026-12-17.json kept XS7EYK and report.html kept
the old code. Evening checklist rerun then FAILed book-verify and
rep-build on bookkeeping drift, not on the delivered board.

Rule: rebook proof refresh must reconcile the booking file from the
rebook booking record before re-running the checklist, verify must
name a codes/booking mismatch as stale, and rep-build must WARN
(not FAIL) when the absent code is a recorded supersede whose
revised code was delivered separately.

Run: python3 -m unittest tests.test_rebook_reconcile_17dec (from files/)
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rebook_commit  # noqa: E402

DATE = "2026-12-17"


class RebookReconcileCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, DATE)
        os.makedirs(os.path.join(self.run, "lottery-rebook2"))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, doc):
        path = os.path.join(self.run, rel)
        with open(path, "w") as f:
            json.dump(doc, f)
        return path

    def stale(self):
        self.write("codes.json", {
            "date": DATE,
            "codes": {"Lottery ticket": "NPTXR6"},
            "superseded_codes": {"Lottery ticket": "XS7EYK"},
            "lottery_superseded": {"old_code": "XS7EYK",
                                   "new_code": "NPTXR6"}})
        self.write("booking_%s.json" % DATE, {
            "date": DATE,
            "slips": {"Lottery ticket": {
                "code": "XS7EYK", "booked": 36, "requested": 36,
                "category": "lottery_ticket", "booked_legs": []}}})
        self.write(os.path.join("lottery-rebook2",
                                "booking_%s.json" % DATE), {
            "date": DATE,
            "slips": {"Lottery ticket": {
                "code": "NPTXR6", "booked": 26, "requested": 38,
                "category": "lottery_ticket", "booked_legs": [],
                "shortfall": "ships short"}}})

    def test_verify_names_codes_booking_mismatch_stale(self):
        self.stale()
        problems = rebook_commit.verify(self.run, DATE)
        self.assertTrue(any("booking" in p and "NPTXR6" in p
                            for p in problems), problems)

    def test_reconcile_merges_rebook_entry_with_audit(self):
        self.stale()
        problems = rebook_commit.reconcile_booking(self.run, DATE)
        self.assertEqual(problems, [])
        with open(os.path.join(self.run,
                               "booking_%s.json" % DATE)) as f:
            booking = json.load(f)
        entry = booking["slips"]["Lottery ticket"]
        self.assertEqual(entry["code"], "NPTXR6")
        self.assertEqual(entry["booked"], 26)
        self.assertEqual(entry["superseded_entry"]["code"], "XS7EYK")
        # After reconcile the mismatch problem is gone.
        problems = rebook_commit.verify(self.run, DATE)
        self.assertFalse(any("booking" in p and "NPTXR6" in p
                             for p in problems), problems)

    def test_reconcile_recomputes_drop_summary(self):
        self.stale()
        # Rebook entry carries 2 unmatched drops; summary must follow.
        path = os.path.join(self.run, "lottery-rebook2",
                            "booking_%s.json" % DATE)
        with open(path) as f:
            doc = json.load(f)
        doc["slips"]["Lottery ticket"]["unmatched"] = [
            {"eventId": "sr:match:1", "market": "1X2",
             "outcome": "Home", "reason": "kickoff_too_close"},
            {"eventId": "sr:match:2", "market": "1X2",
             "outcome": "Away", "reason": "kickoff_too_close"}]
        with open(path, "w") as f:
            json.dump(doc, f)
        self.assertEqual(
            rebook_commit.reconcile_booking(self.run, DATE), [])
        with open(os.path.join(self.run,
                               "booking_%s.json" % DATE)) as f:
            summary = json.load(f)["drop_summary"]
        self.assertEqual(summary["instances"], 2)
        self.assertEqual(summary["fixtures"], 2)
        self.assertEqual(summary["by_reason"],
                         {"kickoff_too_close": 2})

    def test_reconcile_without_rebook_record_fails_closed(self):
        self.stale()
        os.remove(os.path.join(self.run, "lottery-rebook2",
                               "booking_%s.json" % DATE))
        problems = rebook_commit.reconcile_booking(self.run, DATE)
        self.assertTrue(problems)
        with open(os.path.join(self.run,
                               "booking_%s.json" % DATE)) as f:
            self.assertEqual(
                json.load(f)["slips"]["Lottery ticket"]["code"],
                "XS7EYK")


if __name__ == "__main__":
    unittest.main()
