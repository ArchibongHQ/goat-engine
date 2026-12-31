"""B20 (18 Dec 2026): Feeling Lucky delivery receipt.

Faults: the message printed the retired gate (+8/70/60) after the
16 Dec approval flipped it to +5/65/55; create_whatsapp_jobs wrote
the Feeling Lucky job file but never put it in whatsapp_job_specs
(so it was never registered from specs); and there was no
feeling-lucky-only route, so after the board jobs existed the
Feeling Lucky cron hand-created a bare runonce that never recorded
its delivery in the ledger. No sends, no booking in these tests.
"""
import hashlib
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

import build_feeling_lucky as bfl  # noqa: E402
import create_whatsapp_jobs as cw  # noqa: E402
import send_feeling_lucky as sfl  # noqa: E402

DATE = "2026-12-10"
MSG = "Feeling Lucky message body\n"


class GateTextTests(unittest.TestCase):
    def test_constants_match_builder(self):
        self.assertEqual(
            (sfl.EDGE_MIN, sfl.CONF_MIN, sfl.COMBINED_MIN),
            (bfl.EDGE_MIN, bfl.CONF_MIN, bfl.COMBINED_MIN))

    def test_no_leg_message_prints_current_gate(self):
        msg = sfl.build_message(
            {"date": DATE, "legs": [], "excluded": {}}, None)
        self.assertIn("calibrated edge \u2265 +5", msg)
        self.assertIn("confidence \u2265 65", msg)
        self.assertIn("combined \u2265 55", msg)
        self.assertNotIn("+8", msg)

    def test_leg_message_prints_current_gate(self):
        leg = {"home": "A", "away": "B", "market": "Over 2.5",
               "outcome": "Yes", "odds": 1.9, "value_edge": 6,
               "confidence": 66, "reason": "form"}
        msg = sfl.build_message(
            {"date": DATE, "legs": [leg], "total_odds": 1.9}, None)
        self.assertIn("calibrated edge \u2265 +5", msg)
        self.assertIn("confidence \u2265 65", msg)
        self.assertIn("combined \u2265 55", msg)
        self.assertNotIn("+8", msg)


class FeelingLuckyOnlyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.run)
        os.makedirs(self.crons)

    def args(self, *extra):
        return ["--run-dir", self.run, "--crons-dir", self.crons,
                "--feeling-lucky-only",
                "--feeling-lucky-at", f"{DATE}T06:35:00", *extra]

    def test_missing_message_fails_and_creates_nothing(self):
        self.assertEqual(cw.main(self.args()), 1)
        self.assertEqual(os.listdir(self.crons), [])

    def test_creates_self_recording_job_and_spec_after_board(self):
        # Board job and specs already exist (Feeling Lucky runs
        # after board delivery); the FL route must not need them
        # recreated and must preserve the board spec.
        open(os.path.join(
            self.crons,
            f"goat-board-whatsapp-{DATE}__runonce@{DATE}T06:10:00.md"),
            "w").write("board\n")
        with open(os.path.join(self.run, "whatsapp_job_specs.json"),
                  "w") as f:
            json.dump({"run_date": DATE, "registered": True,
                       "jobs": [{"id": f"goat-board-whatsapp-{DATE}"}]}, f)
        msg_path = os.path.join(self.run, "feeling_lucky_message.txt")
        open(msg_path, "w").write(MSG)

        self.assertEqual(cw.main(self.args()), 0)
        job = os.path.join(
            self.crons,
            f"goat-feeling-lucky-whatsapp-{DATE}"
            f"__runonce@{DATE}T06:35:00.md")
        self.assertTrue(os.path.exists(job))
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json"), encoding="utf-8"))
        ids = [j["id"] for j in specs["jobs"]]
        self.assertEqual(ids, [f"goat-board-whatsapp-{DATE}",
                               f"goat-feeling-lucky-whatsapp-{DATE}"])
        fl = specs["jobs"][1]
        self.assertEqual(fl["delivery_text_source"], msg_path)
        self.assertEqual(fl["ledger"]["artifact"], "feeling_lucky")
        self.assertEqual(fl["ledger"]["source_file"], msg_path)
        digest = hashlib.sha256(MSG.encode()).hexdigest()
        self.assertIn(digest, fl["ledger"]["evidence"])
        self.assertIn("record-delivery", fl["body"])
        self.assertIn("--artifact feeling_lucky", fl["body"])
        self.assertIn(f"--source-file {msg_path}", fl["body"])
        self.assertIn("completeness", fl["body"])
        # Re-run without --force refuses to mint a second job.
        self.assertEqual(cw.main(self.args()), 1)


class CronSpecTests(unittest.TestCase):
    def test_cron_specs_use_ledger_route_not_bare_runonce(self):
        checked = 0
        for rel in ("crons/minutely/"
                    "goat-feeling-lucky__interval@30m.md",
                    "crons/daily/goat-feeling-lucky__daily@06:30:00.md"):
            path = os.path.join(REPO, rel)
            if not os.path.exists(path):
                # Daily spec is repo-only: live sync refuses to
                # restore it without a fresh decision, so in the
                # live tree only the minutely spec is checked.
                continue
            text = open(path, encoding="utf-8").read()
            self.assertIn("--feeling-lucky-only", text, rel)
            self.assertIn("delivery ledger", text, rel)
            self.assertNotIn("verbatim as its final reply and do "
                             "nothing else", text, rel)
            checked += 1
        self.assertGreaterEqual(checked, 1)


class StaleBoardGuardTests(unittest.TestCase):
    """A stale board or slip must never build or send as today's
    Feeling Lucky. The date guard fails closed and writes nothing."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = os.path.join(self.tmp, DATE)
        os.makedirs(self.run)

    def test_builder_refuses_stale_board_date(self):
        with open(os.path.join(self.run, "verdicts.json"), "w") as h:
            json.dump({"date": "2026-12-09", "verdicts": []}, h)
        rc = bfl.main(["--run-dir", self.run])
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "feeling_lucky.json")))

    def test_sender_refuses_stale_slip_date(self):
        with open(os.path.join(self.run, "feeling_lucky.json"), "w") as h:
            json.dump({"date": "2026-12-09", "legs": []}, h)
        rc = sfl.main(["--run-dir", self.run])
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "feeling_lucky_message.txt")))

    def test_sender_refuses_stale_slip_in_non_date_folder(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        with open(os.path.join(plain, "feeling_lucky.json"), "w") as h:
            json.dump({"date": "2026-12-09", "legs": []}, h)
        rc = sfl.main(["--run-dir", plain])
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(
            os.path.join(plain, "feeling_lucky_message.txt")))


if __name__ == "__main__":
    unittest.main()
