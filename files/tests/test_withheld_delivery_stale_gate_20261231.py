"""Withheld notice delivery must not depend on shipped board proof.

31 Dec 2026: the board was withheld and the bundle ledger
commitment was stale. The withheld document reached Telegram, but
the withheld text and the WhatsApp job creation were both refused
by the stale board proof gate, so the honest notice could not
reach every channel. A code-free withheld notice is not a board:
it carries no codes, no slips and no booking, so the shipped
board proof gate must not block it. The board, all-fixtures and
Feeling Lucky jobs must still never be created from a withheld
run.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

import create_whatsapp_jobs as cw  # noqa: E402
import send_telegram as st  # noqa: E402

DATE = "2026-12-31"


class TelegramWithheldTextTest(unittest.TestCase):
    def test_exact_withheld_text_is_exempt(self):
        self.assertTrue(st.is_exact_withheld_notice(
            "withheld", "telegram_withheld_message.txt"))
        self.assertTrue(st.is_exact_withheld_notice(
            "withheld_text", "/run/telegram_withheld_message.txt"))

    def test_board_artefacts_cannot_borrow_exemption(self):
        self.assertFalse(st.is_exact_withheld_notice(
            "codes_text", "telegram_withheld_message.txt"))
        self.assertFalse(st.is_exact_withheld_notice(
            "withheld", "telegram_codes_message.txt"))
        self.assertFalse(st.is_exact_withheld_notice(
            "withheld", "report.html"))


class WhatsAppWithheldNoticeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        os.makedirs(self.run)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.crons)
        # Withheld run: checklist hard failure, no codes, no report.
        with open(os.path.join(self.run, "checklist.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"validator_exit": 1,
                       "items": [{"id": "slip-validate",
                                  "status": "FAIL",
                                  "blocking": True}]}, f)
        with open(os.path.join(self.run, f"withheld_{DATE}.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"date": DATE, "failing": ["slip-validate"]}, f)
        with open(os.path.join(self.run, "withheld.html"),
                  "w", encoding="utf-8") as f:
            f.write("<html><body>WITHHELD board. No slip codes "
                    "were booked.</body></html>")
        with open(os.path.join(
                self.run, "telegram_withheld_message.txt"),
                "w", encoding="utf-8") as f:
            f.write("WITHHELD: 2026-12-31 board. No slip codes "
                    "were booked.\n")

    def test_withheld_notice_job_created_without_board_jobs(self):
        rc = cw.main(["--run-dir", self.run, "--crons-dir", self.crons])
        self.assertEqual(rc, 0)
        names = os.listdir(self.crons)
        board = [n for n in names
                 if n.startswith(f"goat-board-whatsapp-{DATE}")]
        self.assertEqual(len(board), 1, names)
        self.assertFalse(any(
            n.startswith(f"goat-all-fixtures-whatsapp-{DATE}")
            for n in names), names)
        self.assertFalse(any(
            n.startswith(f"goat-feeling-lucky-whatsapp-{DATE}")
            for n in names), names)
        with open(os.path.join(self.run, "whatsapp_job_specs.json"),
                  encoding="utf-8") as f:
            specs = json.load(f)
        self.assertEqual(len(specs["jobs"]), 1)
        job = specs["jobs"][0]
        self.assertEqual(job["ledger"]["artifact"],
                         "whatsapp_withheld")
        self.assertIn("WITHHELD", job["delivery_text"])
        self.assertIn("No slip codes were booked",
                      job["delivery_text"])

    def test_no_withheld_artefact_still_refuses(self):
        for name in ("withheld.html", f"withheld_{DATE}.json",
                     "telegram_withheld_message.txt"):
            os.remove(os.path.join(self.run, name))
        rc = cw.main(["--run-dir", self.run, "--crons-dir", self.crons])
        self.assertEqual(rc, 3)
        self.assertEqual(os.listdir(self.crons), [])


if __name__ == "__main__":
    unittest.main()
