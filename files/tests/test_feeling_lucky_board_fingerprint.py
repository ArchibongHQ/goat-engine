"""Feeling Lucky board fingerprint (18 Dec 2026).

Fault: the done-guard checked that a message file existed, not
which board the slip was built from. When the corrected board
replaced the morning board, the stale morning slip blocked the
fresh slip a replaced board requires. No sends, no booking here:
booking decisions are tested as a pure function and the WhatsApp
route only writes job files in a temp dir.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import book_feeling_lucky as book  # noqa: E402
import build_feeling_lucky as bfl  # noqa: E402
import create_whatsapp_jobs as cw  # noqa: E402
import send_feeling_lucky as sfl  # noqa: E402

DATE = "2026-12-10"
MSG = "Feeling Lucky message body\n"
FAKE_CODE = "FAKECODE1"


def board(verdict="SELECTION", market="Over 2.5"):
    return {"date": DATE, "run": "main", "verdicts": [
        {"eventId": "sr:match:1", "home": "A", "away": "B",
         "verdict": verdict, "market": market, "outcome": "Yes",
         "specifier": "total=2.5"},
        {"eventId": "sr:match:2", "home": "C", "away": "D",
         "verdict": "NO_BET", "market": None, "outcome": None,
         "specifier": None}]}


class FingerprintTests(unittest.TestCase):
    def test_same_board_same_fingerprint(self):
        self.assertEqual(bfl.board_fingerprint(board()),
                         bfl.board_fingerprint(board()))

    def test_changed_verdict_changes_fingerprint(self):
        self.assertNotEqual(
            bfl.board_fingerprint(board()),
            bfl.board_fingerprint(board(verdict="NO_BET")))

    def test_changed_market_changes_fingerprint(self):
        self.assertNotEqual(
            bfl.board_fingerprint(board()),
            bfl.board_fingerprint(board(market="Over 1.5")))


class DoneGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fp = bfl.board_fingerprint(board())

    def write(self, slip):
        if slip is not None:
            with open(os.path.join(self.tmp, "feeling_lucky.json"),
                      "w") as f:
                json.dump(slip, f)
        open(os.path.join(self.tmp, "feeling_lucky_message.txt"),
             "w").write(MSG)

    def test_no_message_is_fresh(self):
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "fresh")

    def test_same_board_is_done(self):
        self.write({"board_fingerprint": self.fp})
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "done")

    def test_changed_board_is_stale(self):
        self.write({"board_fingerprint": "0" * 64})
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "stale")

    def test_legacy_unfingerprinted_is_stale(self):
        self.write({"legs": []})
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "stale")

    def test_message_without_slip_is_stale(self):
        self.write(None)
        self.assertEqual(bfl.done_guard_state(self.tmp, self.fp),
                         "stale")


class JournalDecisionTests(unittest.TestCase):
    def entry(self, fp="a" * 64):
        e = {"code": FAKE_CODE, "booked": 3, "totalOdds": 2.5}
        if fp is not None:
            e["board_fingerprint"] = fp
        return e

    def test_no_entry_books(self):
        self.assertEqual(book.journal_decision(
            None, {"board_fingerprint": "a" * 64}), "book")

    def test_same_board_skips(self):
        self.assertEqual(book.journal_decision(
            self.entry(), {"board_fingerprint": "a" * 64}), "skip")

    def test_changed_board_books_superseding(self):
        self.assertEqual(book.journal_decision(
            self.entry(), {"board_fingerprint": "b" * 64,
                           "supersedes_board_fingerprint": "a" * 64}),
            "book_superseding")

    def test_legacy_entry_without_supersedes_skips(self):
        self.assertEqual(book.journal_decision(
            self.entry(fp=None), {"board_fingerprint": "b" * 64}),
            "skip")

    def test_legacy_entry_with_supersedes_books_superseding(self):
        self.assertEqual(book.journal_decision(
            self.entry(fp=None),
            {"board_fingerprint": "b" * 64,
             "supersedes_board_fingerprint": "legacy-unfingerprinted"}),
            "book_superseding")

    def test_force_books(self):
        self.assertEqual(book.journal_decision(
            self.entry(), {"board_fingerprint": "a" * 64},
            force=True), "book")

    def test_skip_message_never_prints_code(self):
        text = book.skip_message(self.entry())
        self.assertNotIn(FAKE_CODE, text)
        self.assertIn("already journaled", text)

    def test_archive_keeps_old_entry(self):
        journal = {"slips": {"feeling_lucky": self.entry()}}
        book.archive_superseded(journal, "b" * 64)
        self.assertEqual(len(journal["superseded"]), 1)
        old = journal["superseded"][0]
        self.assertEqual(old["code"], FAKE_CODE)
        self.assertEqual(old["superseded_by_board_fingerprint"],
                         "b" * 64)
        self.assertIn("superseded_at_utc", old)


class RevisedWhatsAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.run)
        os.makedirs(self.crons)
        open(os.path.join(self.run, "feeling_lucky_message.txt"),
             "w").write(MSG)
        # Morning job already exists and fired.
        open(os.path.join(
            self.crons,
            f"goat-feeling-lucky-whatsapp-{DATE}"
            f"__runonce@{DATE}T06:35:00.md"), "w").write("morning\n")
        with open(os.path.join(self.run, "whatsapp_job_specs.json"),
                  "w") as f:
            json.dump({"run_date": DATE, "jobs": [
                {"id": f"goat-feeling-lucky-whatsapp-{DATE}"}]}, f)

    def args(self, *extra):
        return ["--run-dir", self.run, "--crons-dir", self.crons,
                "--feeling-lucky-only",
                "--feeling-lucky-at", f"{DATE}T14:05:00", *extra]

    def write_slip(self, **kw):
        slip = {"date": DATE, "legs": []}
        slip.update(kw)
        with open(os.path.join(self.run, "feeling_lucky.json"),
                  "w") as f:
            json.dump(slip, f)

    def test_normal_route_still_refuses_second_job(self):
        self.write_slip(board_fingerprint="b" * 64,
                        supersedes_board_fingerprint="a" * 64)
        self.assertEqual(cw.main(self.args()), 1)

    def test_revised_route_distinct_and_ledger_recorded(self):
        self.write_slip(board_fingerprint="b" * 64,
                        supersedes_board_fingerprint="a" * 64,
                        revised=True)
        self.assertEqual(
            cw.main(self.args("--feeling-lucky-revised")), 0)
        job = os.path.join(
            self.crons,
            f"goat-feeling-lucky-whatsapp-{DATE}-revised"
            f"__runonce@{DATE}T14:05:00.md")
        self.assertTrue(os.path.exists(job))
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        ids = [j["id"] for j in specs["jobs"]]
        self.assertEqual(ids, [
            f"goat-feeling-lucky-whatsapp-{DATE}",
            f"goat-feeling-lucky-whatsapp-{DATE}-revised"])
        rev = specs["jobs"][1]
        self.assertEqual(rev["ledger"]["artifact"], "feeling_lucky")
        self.assertIn("record-delivery", rev["body"])
        self.assertIn("--artifact feeling_lucky", rev["body"])
        self.assertIn("b" * 64, rev["ledger"]["evidence"])
        # A second revised job for the same date is refused.
        self.assertEqual(
            cw.main(self.args("--feeling-lucky-revised")), 1)

    def test_revised_route_requires_superseding_slip(self):
        self.write_slip(board_fingerprint="b" * 64)
        self.assertEqual(
            cw.main(self.args("--feeling-lucky-revised")), 1)
        self.assertEqual(len(os.listdir(self.crons)), 1)


class RevisedLabelTests(unittest.TestCase):
    def test_revised_stamp_labels_message_without_flag(self):
        self.assertTrue(sfl.resolve_revised({"revised": True}, False))
        self.assertTrue(sfl.resolve_revised({}, True))
        self.assertFalse(sfl.resolve_revised({}, False))


class CronBodyTests(unittest.TestCase):
    def test_cron_body_uses_fingerprint_guard(self):
        checked = 0
        for rel in ("crons/minutely/"
                    "goat-feeling-lucky__interval@30m.md",
                    "crons/daily/goat-feeling-lucky__daily@06:30:00.md"):
            path = os.path.join(REPO, rel)
            if not os.path.exists(path):
                continue
            text = open(path, encoding="utf-8").read()
            self.assertIn("board fingerprint", text, rel)
            self.assertIn("--feeling-lucky-revised", text, rel)
            self.assertIn("2026-12-18", text, rel)
            self.assertNotIn("never mint a second code for the "
                             "same day", text.lower(), rel)
            checked += 1
        self.assertGreaterEqual(checked, 1)


if __name__ == "__main__":
    unittest.main()
