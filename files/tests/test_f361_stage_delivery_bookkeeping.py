#!/usr/bin/env python3
"""F-361 (14 Dec 2026): stage/delivery bookkeeping false failure.

14 Dec: 12 codes reload-verified, Telegram 97/98/99, WhatsApp board
06:10:56 / Feeling Lucky 06:12:25 / all-fixtures 07:14:24 WAT sent,
yet book=failed, deliver unrecorded, 06:05 health exit 2 with
WhatsApp+main NEVER_ATTEMPTED. Root causes pinned here:
- verify_booked_codes treated explicit recorded no-code slips
  (xG 10 empty, Overnight never-rebook/no standing code, codes map
  "") as missing codes -> book stage failed -> coordinator stopped
  before deliver/main recording.
- evaluate_health flagged WhatsApp families at 06:05 although the
  self-recording jobs were scheduled 06:10/06:12/07:15 (validate_
  delivery_plan already treats scheduled jobs as coverage).
- record_stage/record_outcome overwrote history, so a truthful
  reconciliation had nowhere append-only to go.
- record_main_chat_presentation had no CLI / named owner.
"""

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, FILES_DIR)

import delivery_ledger  # noqa: E402
import engine_selfcheck  # noqa: E402
import pipeline_health as health  # noqa: E402

WAT = timezone(timedelta(hours=1))
DATE = "2026-12-14"


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


def _run_dir(root, booking_slips):
    run = os.path.join(root, DATE)
    os.makedirs(run)
    _write(os.path.join(run, "verdicts.json"),
           {"verdicts": [{"eventId": "sr:match:1", "market": "Over/Under",
                          "outcome": "Over 1.5"}]})
    _write(os.path.join(run, "slips.json"), {"slips": [
        {"category": "three_odds", "name": "3 odds",
         "legs": [{"eventId": "sr:match:1", "market": "Over/Under",
                   "outcome": "Over 1.5"}]},
        {"category": "xg_10", "name": "xG 10", "legs": [],
         "empty_reason": "0 eligible legs"},
        {"category": "overnight", "name": "Overnight",
         "legs": [{"eventId": "sr:match:1", "market": "Over/Under",
                   "outcome": "Over 1.5"}]},
    ]})
    _write(os.path.join(run, "codes.json"), {
        "date": DATE, "generated_at_utc": "2026-12-14T02:16:05+00:00",
        "codes": {"3 odds": "ABC123", "xG 10": "", "Overnight": ""},
        "slips": [{"category": "three_odds", "display_name": "3 odds",
                   "code": "ABC123", "status": "booked", "legs": 1}]})
    if booking_slips is not None:
        _write(os.path.join(run, f"booking_{DATE}.json"),
               {"date": DATE, "slips": booking_slips})
    return run


class TestVerifyRecordedNoCode(unittest.TestCase):
    def test_explicit_no_code_with_booking_record_passes(self):
        with tempfile.TemporaryDirectory() as root:
            run = _run_dir(root, {
                "3 odds": {"code": "ABC123", "error": None},
                "xG 10": {"code": None, "error": None,
                          "note": "slip dropped, no code"},
                "Overnight": {"code": None,
                              "error": "never_rebook but no standing "
                                       "code — refusing to guess"}})
            ok, problems, _ = engine_selfcheck.verify_booked_codes(
                run, DATE)
            self.assertTrue(ok, problems)

    def test_no_code_without_booking_record_still_fails(self):
        with tempfile.TemporaryDirectory() as root:
            run = _run_dir(root, {"3 odds": {"code": "ABC123"}})
            ok, problems, _ = engine_selfcheck.verify_booked_codes(
                run, DATE)
            self.assertFalse(ok)
            self.assertTrue(any("xg_10" in p for p in problems), problems)
            self.assertTrue(any("overnight" in p for p in problems),
                            problems)

    def test_absent_code_key_still_fails(self):
        with tempfile.TemporaryDirectory() as root:
            run = _run_dir(root, {
                "xG 10": {"code": None}, "Overnight": {"code": None}})
            codes = json.load(open(os.path.join(run, "codes.json")))
            del codes["codes"]["xG 10"]
            _write(os.path.join(run, "codes.json"), codes)
            ok, problems, _ = engine_selfcheck.verify_booked_codes(
                run, DATE)
            self.assertFalse(ok)
            self.assertTrue(any("xg_10" in p for p in problems), problems)


class TestHealthScheduledWhatsapp(unittest.TestCase):
    def _setup(self, root):
        run = os.path.join(root, DATE)
        os.makedirs(run)
        open(os.path.join(run, "codes.json"), "w").write("{}")
        open(os.path.join(run, "main_chat_board_delivery.txt"),
             "w").write("board")
        ledger = os.path.join(root, "delivery_ledger.json")
        _write(ledger, {"version": 1, "entries": {}, "notices": []})
        for artifact in ("codes_text", "report", "all_fixtures"):
            delivery_ledger.record_channel_delivery(
                ledger, DATE, "telegram:111", artifact, "msg id",
                content=delivery_ledger.proof_for_text(
                    "telegram " + artifact))
        crons = os.path.join(root, "runonce")
        os.makedirs(crons)
        for name, hhmm in (("goat-board-whatsapp", "06:10:00"),
                           ("goat-feeling-lucky-whatsapp", "06:12:00"),
                           ("goat-all-fixtures-whatsapp", "07:15:00")):
            open(os.path.join(
                crons, f"{name}-{DATE}__runonce@{DATE}T{hhmm}.md"),
                "w").write("job")
        return run, ledger, crons

    def test_scheduled_whatsapp_not_alert_before_fire_plus_grace(self):
        with tempfile.TemporaryDirectory() as root:
            _run, ledger, crons = self._setup(root)
            result = health.evaluate_health(
                root, DATE,
                now=datetime(2026, 12, 14, 6, 5, tzinfo=WAT),
                ledger_path=ledger, crons_dir=crons)
            wa = [r for r in result["reasons"] if "whatsapp" in r]
            self.assertEqual(wa, [], result["reasons"])

    def test_scheduled_whatsapp_alerts_after_fire_plus_grace(self):
        with tempfile.TemporaryDirectory() as root:
            _run, ledger, crons = self._setup(root)
            result = health.evaluate_health(
                root, DATE,
                now=datetime(2026, 12, 14, 8, 0, tzinfo=WAT),
                ledger_path=ledger, crons_dir=crons)
            self.assertTrue(
                any("whatsapp" in r for r in result["reasons"]),
                result["reasons"])


class TestReconcileAppendOnly(unittest.TestCase):
    def test_record_stage_reconcile_appends_correction(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, DATE)
            os.makedirs(run)
            health.record_stage(
                run, "book", "failed",
                now=datetime(2026, 12, 14, 2, 49, tzinfo=WAT))
            health.record_stage(
                run, "book", "ok", detail="reconciled",
                now=datetime(2026, 12, 14, 7, 55, tzinfo=WAT),
                reconcile_evidence="booking log: 12 codes verified")
            doc = health.load_stage_results(run)
            self.assertEqual(doc["stages"]["book"]["status"], "ok")
            self.assertEqual(len(doc["corrections"]), 1)
            corr = doc["corrections"][0]
            self.assertEqual(corr["stage"], "book")
            self.assertEqual(corr["previous"]["status"], "failed")
            self.assertEqual(corr["previous"]["recorded_at_wat"],
                             "2026-12-14T02:49:00+01:00")
            self.assertEqual(corr["reconciled_at_wat"],
                             "2026-12-14T07:55:00+01:00")
            self.assertIn("12 codes", corr["evidence"])

    def test_record_outcome_reconcile_appends_correction(self):
        with tempfile.TemporaryDirectory() as root:
            health.record_outcome(
                root, DATE, success=False,
                now=datetime(2026, 12, 14, 2, 49, tzinfo=WAT))
            health.record_outcome(
                root, DATE, success=True,
                now=datetime(2026, 12, 14, 7, 55, tzinfo=WAT),
                reconcile_evidence="board delivered all channels")
            state = json.load(open(os.path.join(
                root, health.STATE_FILENAME)))
            self.assertTrue(state["outcomes"][DATE]["success"])
            self.assertEqual(state["consecutive_failures"], 0)
            corr = state["corrections"][0]
            self.assertFalse(corr["previous"]["success"])
            self.assertEqual(corr["reconciled_at_wat"],
                             "2026-12-14T07:55:00+01:00")


class TestMainPresentationCli(unittest.TestCase):
    def test_record_main_presentation_cli_records_three_families(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = os.path.join(root, "delivery_ledger.json")
            for name in ("main_chat_board_delivery.txt", "report.html",
                         "all_fixtures_%s.html" % DATE):
                open(os.path.join(root, name), "w").write(name)
            rc = delivery_ledger.main([
                "--ledger", ledger, "record-main-presentation",
                "--run-date", DATE, "--chat-id", "mainchat",
                "--run-dir", root,
                "--evidence", "presented in main chat; reconciled "
                              "2026-12-14T07:55+01:00 from package",
                "--init"])
            self.assertEqual(rc, 0)
            report = delivery_ledger.delivery_completeness(
                ledger, DATE, expected_channel_kinds=["main"])
            self.assertTrue(report["ok"], report)


if __name__ == "__main__":
    unittest.main()
