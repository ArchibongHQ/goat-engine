"""REVISED / FRESH board labelling (14 Dec 2026, issue #292).

Prep defect: no native REVISED flag; --corrected WhatsApp text said
"supersedes the WITHHELD page" for a board superseding the morning
codes. These tests pin: revised wording on every channel, old codes
passed in (never hardcoded, never Feeling Lucky), --corrected
withheld wording unchanged, fail-closed validation.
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
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

import build_telegram_codes_message as bcm  # noqa: E402
import create_whatsapp_jobs as cw  # noqa: E402
import daily_bundle_ledger as ledger  # noqa: E402
from manifest_fixture import write_fresh_manifest  # noqa: E402
import revised_board as rb  # noqa: E402
import send_feeling_lucky as sfl  # noqa: E402

DATE = "2026-12-14"  # a Monday
OLD = ["3 odds=OLD111", "Goal Rush=OLD222"]


def make_run(tmp):
    run = os.path.join(tmp, DATE)
    os.makedirs(run)
    with open(os.path.join(run, "codes.json"), "w") as f:
        json.dump({"codes": {"3 odds": "NEW111", "Goal Rush": "NEW222"},
                   "slips": [
                       {"category": "3 odds", "code": "NEW111",
                        "legs": 3, "combined_odds": 3.10},
                       {"category": "Goal Rush", "code": "NEW222",
                        "legs": 9, "combined_odds": 12.5}]}, f)
    with open(os.path.join(run, "slips.json"), "w") as f:
        json.dump({"slips": [
            {"name": "3 odds", "category": "three_odds",
             "legs": [1, 2, 3], "combined_odds": 3.10},
            {"name": "Goal Rush", "category": "goal_rush",
             "legs": list(range(9)), "combined_odds": 12.5}]}, f)
    with open(os.path.join(run, "verdicts.json"), "w") as f:
        json.dump({"verdicts": [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "home": "A", "away": "B", "market": "Over 2.5",
             "outcome": "Yes", "odds": 1.9, "confidence": 70,
             "combined_score": 1.0},
            {"eventId": "sr:match:2", "verdict": "NO_BET"}]}, f)
    with open(os.path.join(run, "fixtures.json"), "w") as f:
        json.dump([{"eventId": "sr:match:1"},
                   {"eventId": "sr:match:2"}], f)
    open(os.path.join(run, "report.html"), "w").write("<html/>\n")
    open(os.path.join(run, f"all_fixtures_{DATE}.html"), "w").write(
        "<html/>\n")
    # Slice 3: board delivery requires a passing checklist.
    # Rebook proof (17 Dec 2026): a full board also carries a current
    # checklist fingerprint and bundle ledger commitment, or the
    # delivery gate refreshes them and withholds if it cannot.
    def sha(name):
        with open(os.path.join(run, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    with open(os.path.join(run, "checklist.json"), "w") as f:
        json.dump({"validator_exit": 0,
                   "board_fingerprint": {
                       "verdicts": {"file": "verdicts.json",
                                    "sha256": sha("verdicts.json")},
                       "slips": {"file": "slips.json",
                                 "sha256": sha("slips.json")}},
                   "items": [{"id": "book-verify", "status": "PASS",
                              "blocking": True}]}, f)
    # Lane 269: fresh manifest beside the checklist, as
    # run_checklist.py leaves a passed board.
    write_fresh_manifest(run)
    ledger.append_commitment(
        os.path.join(run, "bundle_ledger.jsonl"),
        {"date": DATE,
         "selector": "p0_live_global_argmax_constrained_non_under",
         "picks": [{"eventId": "sr:match:1", "market": "Over 2.5",
                    "outcome": "Yes", "odds": 1.9}]},
        committed_at="2026-12-14T04:00:00+00:00",
        env={"GOAT_BUNDLE_LEDGER": "on"},
        earliest_kickoff="2026-12-14 20:00:00+01:00")
    return run


class HelperCase(unittest.TestCase):
    def test_note_wording(self):
        note = rb.revised_note("Monday 14 Dec 2026",
                               rb.parse_old_codes(OLD))
        # Test-change-reason: revised note is now compact, with the
        # instruction first and cancelled codes grouped below it.
        self.assertTrue(note.startswith("REVISED / FRESH BOARD - "
                                        "Monday 14 Dec 2026"))
        self.assertIn("Use only the codes below", note)
        self.assertIn("Cancelled morning codes (2), do not place:", note)
        # Test-change-reason (lane 119): the revised note
        # label carries a colon at the same strength.
        self.assertIn("3 odds SportyBet code: OLD111; Goal Rush SportyBet code: OLD222",
                      note)
        self.assertNotIn("WITHHELD", note)

    def test_parse_rejects_bad_specs(self):
        for bad in (["noequals"], ["=ABC123"], ["3 odds="],
                    ["3 odds=ab!"], ["Feeling Lucky=ABC123"],
                    ["feeling lucky=ABC123"],
                    ["3 odds=ABC123", "3 odds=DEF456"],
                    ["3 odds=ABC123", "100 odds=ABC123"]):
            with self.assertRaises(ValueError, msg=str(bad)):
                rb.parse_old_codes(bad)

    def test_require_and_disjoint(self):
        with self.assertRaises(ValueError):
            rb.require_old_codes([])
        with self.assertRaises(ValueError):
            rb.assert_disjoint(rb.parse_old_codes(OLD), ["NEW111",
                                                          "OLD222"])
        rb.assert_disjoint(rb.parse_old_codes(OLD), ["NEW111", None, ""])

    def test_banner_escapes(self):
        html = rb.revised_banner_html(
            "Monday 14 Dec 2026",
            rb.parse_old_codes(["A<B=OLD111"]))
        self.assertIn("A&lt;B SportyBet code: <b>OLD111</b>", html)
        self.assertIn("REVISED / FRESH BOARD", html)


class TelegramCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.run = make_run(tmp)

    def test_revised_first_line(self):
        text = bcm.build(self.run, DATE, old_code_specs=OLD)
        # Test-change-reason: generated board text carries a plain
        # hyphen, never an em dash, at the output boundary.
        self.assertTrue(text.startswith("REVISED / FRESH BOARD - "
                                        "Monday 14 Dec 2026"))
        self.assertIn("Cancelled morning codes (2), do not place:", text)
        self.assertIn("3 odds SportyBet code: OLD111", text)
        self.assertIn("NEW111", text)
        self.assertNotIn("kicked off before 06:00", text)

    def test_revised_banned_shaped_old_code_stays_exact(self):
        # Lane 119: a cancelled morning code spelled like a
        # shorthand word must print exactly as cancelled, so
        # the producer names it as an exact value.
        text = bcm.build(
            self.run, DATE,
            old_code_specs=["3 odds=DIFF11", "Goal Rush=OLD222"])
        self.assertIn("3 odds SportyBet code: DIFF11", text)
        self.assertNotIn("code: Difference", text)

    def test_normal_unchanged(self):
        text = bcm.build(self.run, DATE)
        self.assertTrue(text.startswith("GOAT AI - Monday 14 Dec 2026"))
        self.assertNotIn("REVISED", text)
        self.assertIn("kicked off before 06:00", text)

    def test_revised_requires_old_codes_and_disjoint(self):
        with self.assertRaises(SystemExit):
            bcm.build(self.run, DATE, old_code_specs=[])
        with self.assertRaises(SystemExit):
            bcm.build(self.run, DATE,
                      old_code_specs=["3 odds=NEW111"])


class WhatsAppCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run = make_run(self.tmp)
        self.crons = os.path.join(self.tmp, "runonce")
        os.makedirs(self.crons)

    def args(self, *extra):
        return ["--run-dir", self.run, "--crons-dir", self.crons,
                "--board-at", f"{DATE}T10:00:00",
                "--fixtures-at", f"{DATE}T10:02:00", *extra]

    def board_job(self):
        path = os.path.join(
            self.crons,
            f"goat-board-whatsapp-{DATE}__runonce@{DATE}T10:00:00.md")
        return open(path).read()

    def test_revised_board_and_package(self):
        rc = cw.main(self.args("--revised",
                               "--old-code", OLD[0],
                               "--old-code", OLD[1]))
        self.assertEqual(rc, 0)
        specs0 = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json")))
        job = specs0["jobs"][0]["delivery_text"]
        self.assertIn("REVISED / FRESH BOARD - Monday 14 Dec 2026", job)
        self.assertIn("3 odds SportyBet code: OLD111; Goal Rush SportyBet code: OLD222",
                      job)
        self.assertNotIn("supersedes the WITHHELD page", job)
        pkg = open(os.path.join(self.run,
                                "main_chat_board_delivery.txt")).read()
        self.assertTrue(pkg.startswith("REVISED / FRESH BOARD"))
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json")))
        self.assertIn("REVISED / FRESH", specs["jobs"][0]["delivery_text"])
        # Test-change-reason (lane 119): channel text
        # carries a plain hyphen, never the banned dash.
        self.assertIn("REVISED / FRESH BOARD - this all-fixtures file",
                      specs["jobs"][1]["delivery_text"])

    def test_revised_banned_shaped_old_code_stays_exact(self):
        # Lane 119: WhatsApp board text and the main chat
        # package name cancelled morning codes exact, so a
        # code spelled like a shorthand word stays exact.
        rc = cw.main(self.args("--revised",
                               "--old-code", "3 odds=DIFF11",
                               "--old-code", OLD[1]))
        self.assertEqual(rc, 0)
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json")))
        job = specs["jobs"][0]["delivery_text"]
        self.assertIn("3 odds SportyBet code: DIFF11", job)
        self.assertNotIn("code: Difference", job)
        pkg = open(os.path.join(self.run,
                                "main_chat_board_delivery.txt")).read()
        self.assertIn("3 odds SportyBet code: DIFF11", pkg)
        self.assertNotIn("code: Difference", pkg)

    def test_corrected_still_withheld_wording(self):
        self.assertEqual(cw.main(self.args("--corrected")), 0)
        specs = json.load(open(os.path.join(
            self.run, "whatsapp_job_specs.json")))
        job = specs["jobs"][0]["delivery_text"]
        self.assertIn("Corrected board", job)
        self.assertIn("supersedes the WITHHELD page", job)
        self.assertNotIn("REVISED", job)

    def test_revised_corrected_mutually_exclusive(self):
        with self.assertRaises(SystemExit):
            cw.main(self.args("--corrected", "--revised",
                              "--old-code", OLD[0]))

    def test_revised_without_old_code_fails(self):
        self.assertEqual(cw.main(self.args("--revised")), 1)
        self.assertEqual(os.listdir(self.crons), [])


class FeelingLuckyCase(unittest.TestCase):
    SLIP = {"date": DATE, "total_odds": 5.0, "legs": [
        {"home": "A", "away": "B", "market": "Over 2.5",
         "outcome": "Yes", "odds": 1.9, "value_edge": 9,
         "confidence": 72, "reason": "data"}]}
    CODE = {"code": "FLNEW1", "totalOdds": 5.0, "booked": 1,
            "requested": 1}

    def test_revised_label_no_old_code(self):
        msg = sfl.build_message(self.SLIP, self.CODE, revised=True)
        self.assertTrue(msg.startswith("REVISED Feeling Lucky - "
                                       "Mon 14 Dec 2026"))
        self.assertIn("supersedes this morning's Feeling Lucky", msg)
        self.assertIn("do not place this morning's Feeling Lucky code",
                      msg)
        self.assertIn("FLNEW1", msg)

    def test_normal_unchanged(self):
        msg = sfl.build_message(self.SLIP, self.CODE)
        self.assertTrue(msg.startswith("Feeling Lucky - "))
        self.assertNotIn("REVISED", msg)

    def test_revised_zero_legs_labelled(self):
        msg = sfl.build_message({"date": DATE, "legs": []}, None,
                                revised=True)
        self.assertTrue(msg.startswith("REVISED Feeling Lucky"))


if __name__ == "__main__":
    unittest.main()
