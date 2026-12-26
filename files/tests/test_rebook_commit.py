"""Rebook proof refresh (17 Dec 2026): after any rebook the checklist
fingerprint and the bundle ledger must describe the shipped board.

Regression: lottery rebook NPTXR6 changed slips.json after the
checklist ran, and the ledger latest entry stayed the morning board
(77 picks, committed_before_kickoff false) while the revised board
shipped 74 selections. Delivery gates read checklist items only, so
the stale proof passed. ensure_current must refresh both records
before delivery, or withhold.

Run: python3 -m unittest tests.test_rebook_commit (from files/)
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import daily_bundle_ledger as ledger  # noqa: E402
import rebook_commit  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manifest_fixture import write_fresh_manifest  # noqa: E402

DATE = "2026-12-17"


def verdict(i, verdict="SELECTION"):
    return {"eventId": "sr:match:%d" % i, "verdict": verdict,
            "market": "1X2", "outcome": "Home", "odds": 2.0,
            "kickoff_wat": "2026-12-17 20:00:00+01:00"}


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class RebookCommitCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, DATE)
        os.makedirs(self.run)
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, doc):
        path = os.path.join(self.run, name)
        with open(path, "w") as f:
            json.dump(doc, f)
        return path

    def fake_checklist(self, run_dir, date):
        """Stand in for run_checklist.py: fingerprint current files."""
        self.calls.append((run_dir, date))
        fp = {key: {"file": name, "sha256": sha(os.path.join(run_dir, name))}
              for key, name in (("verdicts", "verdicts.json"),
                                ("slips", "slips.json"))}
        self.write("checklist.json", {
            "validator_exit": 0, "board_fingerprint": fp,
            "items": [{"id": "book-verify", "blocking": True,
                       "status": "PASS", "evidence": "ok"}]})
        # The real run_checklist.py also writes the fresh
        # manifest beside the checklist (lane 269), so the
        # stand-in does the same or delivery refuses stale.
        write_fresh_manifest(run_dir)
        return 0

    def stale_board(self):
        """Morning proof (3 picks) over a revised board (2 picks)."""
        morning = {"date": DATE, "selector":
                   "p0_live_global_argmax_constrained_non_under",
                   "picks": [{"eventId": "sr:match:%d" % i, "market": "1X2",
                              "outcome": "Home", "odds": 2.0}
                             for i in (1, 2, 3)]}
        ledger.append_commitment(
            os.path.join(self.run, "bundle_ledger.jsonl"), morning,
            committed_at="2026-12-17T01:17:29+00:00",
            env={"GOAT_BUNDLE_LEDGER": "on"},
            earliest_kickoff="2026-12-17 00:00:00+01:00")
        self.write("verdicts.json",
                   {"verdicts": [verdict(1), verdict(2),
                                 verdict(3, "NO_BET")]})
        self.write("slips.json", {"date": DATE, "slips": [
            {"name": "Lottery ticket", "code": "NPTXR6", "legs": [1, 2]}]})
        self.write("checklist.json", {
            "validator_exit": 0,
            "board_fingerprint": {
                "verdicts": {"file": "verdicts.json",
                             "sha256": sha(os.path.join(
                                 self.run, "verdicts.json"))},
                "slips": {"file": "slips.json", "sha256": "0" * 64}},
            "items": [{"id": "book-verify", "blocking": True,
                       "status": "PASS", "evidence": "morning"}]})

    def test_verify_names_stale_fingerprint_and_ledger(self):
        self.stale_board()
        problems = rebook_commit.verify(self.run)
        self.assertTrue(any("slips" in p for p in problems), problems)
        self.assertTrue(any("ledger" in p for p in problems), problems)

    def test_refresh_recommits_revised_board_and_refingerprints(self):
        self.stale_board()
        problems = rebook_commit.ensure_current(
            self.run, runner=self.fake_checklist)
        self.assertEqual(problems, [])
        self.assertEqual(len(self.calls), 1)
        entries = ledger.load_entries(
            os.path.join(self.run, "bundle_ledger.jsonl"))
        self.assertEqual(ledger.verify_chain(entries), [])
        latest = entries[-1]
        self.assertEqual(latest["picks"], 2)
        self.assertEqual(latest["supersedes"], entries[0]["entry_hash"])
        with open(os.path.join(self.run, "checklist.json")) as f:
            checklist = json.load(f)
        self.assertEqual(
            checklist["board_fingerprint"]["slips"]["sha256"],
            sha(os.path.join(self.run, "slips.json")))

    def test_current_board_is_a_no_op(self):
        self.stale_board()
        self.assertEqual(rebook_commit.ensure_current(
            self.run, runner=self.fake_checklist), [])
        self.calls.clear()
        self.assertEqual(rebook_commit.ensure_current(
            self.run, runner=self.fake_checklist), [])
        self.assertEqual(self.calls, [])

    def test_failed_checklist_rerun_withholds(self):
        self.stale_board()
        problems = rebook_commit.ensure_current(
            self.run, runner=lambda run_dir, date: 1)
        self.assertTrue(problems)

    def test_whatsapp_gate_refreshes_stale_proof_before_delivery(self):
        import create_whatsapp_jobs as wa
        self.stale_board()
        original = rebook_commit._run_checklist
        rebook_commit._run_checklist = self.fake_checklist
        try:
            decision, error = wa.checklist_delivery_decision(self.run)
        finally:
            rebook_commit._run_checklist = original
        self.assertIsNone(error)
        self.assertFalse(decision["withhold"])
        self.assertEqual(rebook_commit.verify(self.run), [])

    def test_missing_fingerprint_entry_is_stale_not_a_pass(self):
        # A checklist with no fingerprint for a shipped board file
        # proves nothing about that file; refresh, never pass.
        self.stale_board()
        self.write("checklist.json", {
            "validator_exit": 0, "board_fingerprint": {},
            "items": [{"id": "book-verify", "blocking": True,
                       "status": "PASS", "evidence": "morning"}]})
        problems = rebook_commit.verify(self.run)
        self.assertTrue(any("fingerprint" in p for p in problems),
                        problems)
        self.assertEqual(rebook_commit.ensure_current(
            self.run, runner=self.fake_checklist), [])
        self.assertEqual(rebook_commit.verify(self.run), [])

    def test_absent_ledger_is_stale_not_a_pass(self):
        # Board files plus a current fingerprint but no bundle
        # commitment at all: the ledger proof is missing, so the
        # refresh must commit the shipped selections.
        self.write("verdicts.json", {"verdicts": [verdict(1)]})
        self.write("slips.json", {"date": DATE, "slips": []})
        self.fake_checklist(self.run, DATE)
        self.calls.clear()
        problems = rebook_commit.verify(self.run)
        self.assertTrue(any("ledger" in p for p in problems), problems)
        self.assertEqual(rebook_commit.ensure_current(
            self.run, runner=self.fake_checklist), [])
        entries = ledger.load_entries(
            os.path.join(self.run, "bundle_ledger.jsonl"))
        self.assertEqual(entries[-1]["picks"], 1)

    def test_no_board_artifacts_keeps_existing_gate_behaviour(self):
        # Early or notice sends may have no verdicts/slips/ledger yet;
        # the checklist-absent gate already owns that refusal.
        self.assertEqual(rebook_commit.ensure_current(
            self.run, runner=self.fake_checklist), [])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
