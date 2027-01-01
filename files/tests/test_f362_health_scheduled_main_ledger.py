#!/usr/bin/env python3
"""F-362: health alert semantics + main presentation recording.

15 Dec 06:05 WAT alert: WhatsApp families not yet due read
NEVER_ATTEMPTED/missing in delivery_completeness (only reasons were
suppressed), and main-chat presentation was never recorded in the
ledger although the package existed. One truth: package present is
plan coverage only; ledger SENT is delivery proof.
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
import pipeline_health as health  # noqa: E402

WAT = timezone(timedelta(hours=1))
DATE = "2026-12-15"


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.run = os.path.join(root, DATE)
        os.makedirs(self.run)
        _write(os.path.join(self.run, "codes.json"),
               {"generated_at_utc": "2026-12-15T01:54:58+00:00",
                "codes": {}})
        open(os.path.join(self.run, "main_chat_board_delivery.txt"),
             "w").write("codes package")
        # Slice G (16 Dec 2026): the Telegram codes artefact is
        # telegram_codes_message.txt; a missing current artefact
        # no longer lets an older SENT pass completeness.
        open(os.path.join(self.run, "telegram_codes_message.txt"),
             "w").write("codes package")
        open(os.path.join(self.run, "report.html"), "w").write("<html>r")
        open(os.path.join(self.run,
                          f"all_fixtures_{DATE}.html"),
             "w").write("<html>f")
        self.ledger = os.path.join(root, "delivery_ledger.json")
        _write(self.ledger, {"version": 1, "entries": {}, "notices": []})
        # Slice 7: SENT records bind to the sent file fingerprint.
        for artifact, src in (
                ("codes_text", "telegram_codes_message.txt"),
                ("report", "report.html"),
                ("all_fixtures", f"all_fixtures_{DATE}.html")):
            delivery_ledger.record_channel_delivery(
                self.ledger, DATE, "telegram:111", artifact, "msg",
                source_file=os.path.join(self.run, src))
        for artifact, src in (
                ("codes_text", "codes.json"),
                ("report", "report.html"),
                ("all_fixtures", f"all_fixtures_{DATE}.html")):
            delivery_ledger.record_channel_delivery(
                self.ledger, DATE, "dashboard:primary", artifact,
                "dashboard readback", source_file=os.path.join(
                    self.run, src), generation="test-gen")
        self.crons = os.path.join(root, "runonce")
        os.makedirs(self.crons)
        for name, hhmm in (("goat-board-whatsapp", "06:10:00"),
                           ("goat-feeling-lucky-whatsapp", "06:12:00"),
                           ("goat-all-fixtures-whatsapp", "07:15:00")):
            open(os.path.join(
                self.crons, f"{name}-{DATE}__runonce@{DATE}T{hhmm}.md"),
                "w").write("job")

    def tearDown(self):
        self.tmp.cleanup()

    def evaluate(self, hh, mm):
        return health.evaluate_health(
            self.tmp.name, DATE,
            now=datetime(2026, 12, 15, hh, mm, tzinfo=WAT),
            ledger_path=self.ledger, crons_dir=self.crons)

    def record_main(self, evidence="presented in main chat 03:17 WAT"):
        return delivery_ledger.record_main_chat_presentation(
            self.ledger, DATE, "mainchat", evidence=evidence,
            run_dir=self.run)


class TestScheduledWhatsapp(Fixture):
    def test_before_fire_scheduled_not_missing_no_wa_alert(self):
        self.record_main()
        result = self.evaluate(6, 5)
        self.assertFalse(result["alert"], result["reasons"])
        comp = result["delivery_completeness"]
        self.assertTrue(comp["ok"], comp)
        self.assertEqual(comp["missing"], [])
        scheduled = {(s["channel"], s["family"]): s
                     for s in comp["scheduled"]}
        self.assertEqual(
            {f for _c, f in scheduled},
            {"board", "feeling_lucky", "all_fixtures"})
        for row in scheduled.values():
            self.assertEqual(row["status"], "SCHEDULED")
            self.assertIn("fire_at_wat", row)
            self.assertIn("grace_until_wat", row)

    def test_after_grace_no_sent_alerts(self):
        self.record_main()
        result = self.evaluate(8, 0)
        self.assertTrue(result["alert"])
        missing = {(m["channel"], m["family"])
                   for m in result["delivery_completeness"]["missing"]}
        self.assertIn(("whatsapp", "board"), missing)
        self.assertTrue(any("whatsapp" in r for r in result["reasons"]))

    def test_unparseable_job_stamp_is_not_scheduled(self):
        for name in os.listdir(self.crons):
            os.rename(os.path.join(self.crons, name),
                      os.path.join(self.crons,
                                   name.split("__runonce@")[0]
                                   + "__runonce@x.md"))
        self.record_main()
        result = self.evaluate(6, 5)
        self.assertTrue(result["alert"], result)
        self.assertTrue(any("whatsapp" in r for r in result["reasons"]))


class TestMainLedger(Fixture):
    def test_package_only_alerts_main(self):
        result = self.evaluate(6, 5)
        main = [m for m in result["delivery_completeness"]["missing"]
                if m["channel"] == "main"]
        self.assertEqual({m["family"] for m in main},
                         {"codes", "report", "all_fixtures"})
        self.assertTrue(result["alert"])

    def test_main_recorded_ok_with_hashes_and_idempotent(self):
        out = self.record_main()
        self.assertEqual(set(out),
                         {"codes_text", "report", "all_fixtures"})
        again = self.record_main(
            evidence="retry with different wording after presentation")
        self.assertTrue(all(v["deduplicated"] for v in again.values()),
                        again)
        ledger = delivery_ledger.load_ledger(self.ledger)
        main_entries = [e for e in ledger["entries"].values()
                        if e.get("channel_kind") == "main"]
        self.assertEqual(len(main_entries), 3)
        for entry in main_entries:
            self.assertTrue(entry["content_sha256"])
            self.assertTrue(entry["byte_length"])
        result = self.evaluate(6, 5)
        self.assertFalse(
            [m for m in result["delivery_completeness"]["missing"]
             if m["channel"] == "main"])

    def test_partial_main_alerts_only_missing_family(self):
        delivery_ledger.record_channel_delivery(
            self.ledger, DATE, "main:mainchat", "codes_text",
            "presented codes [presentation_id: p1]",
            source_file=os.path.join(
                self.run, "main_chat_board_delivery.txt"))
        delivery_ledger.record_channel_delivery(
            self.ledger, DATE, "main:mainchat", "report",
            "presented report [presentation_id: p1]",
            source_file=os.path.join(self.run, "report.html"))
        result = self.evaluate(6, 5)
        main = [m["family"]
                for m in result["delivery_completeness"]["missing"]
                if m["channel"].startswith("main")]
        self.assertEqual(main, ["all_fixtures"])

    def test_record_main_missing_artifact_fails_loud(self):
        os.remove(os.path.join(self.run, "report.html"))
        with self.assertRaises((OSError, ValueError)):
            self.record_main()


class TestUnreadableLedger(Fixture):
    def test_corrupt_ledger_alerts(self):
        open(self.ledger, "w").write("{not json")
        result = self.evaluate(6, 5)
        self.assertTrue(result["alert"])
        self.assertTrue(any("unverifiable" in r
                            for r in result["reasons"]), result["reasons"])

    def test_missing_ledger_alerts(self):
        os.remove(self.ledger)
        result = self.evaluate(6, 5)
        self.assertTrue(result["alert"])
        self.assertTrue(any("unverifiable" in r
                            for r in result["reasons"]), result["reasons"])


class TestReviewerGaps(Fixture):
    def test_separate_partial_presentations_do_not_complete_main(self):
        for i, (art, src) in enumerate((
                ("codes_text", "telegram_codes_message.txt"),
                ("report", "report.html"),
                ("all_fixtures", f"all_fixtures_{DATE}.html"))):
            delivery_ledger.record_channel_delivery(
                self.ledger, DATE, "main:mainchat", art,
                "partial %d [presentation_id: p%d]" % (i, i),
                source_file=os.path.join(self.run, src))
        result = self.evaluate(6, 5)
        main = [m for m in result["delivery_completeness"]["missing"]
                if m["channel"].startswith("main")]
        self.assertTrue(main)
        self.assertTrue(all(m["status"] == "PARTIAL_PRESENTATION"
                            for m in main))

    def test_partial_recording_and_hashless_recording_refused(self):
        with self.assertRaises(ValueError):
            delivery_ledger.record_main_chat_presentation(
                self.ledger, DATE, "mainchat",
                artifacts=("codes_text", "report"),
                evidence="partial", run_dir=self.run)
        with self.assertRaises(ValueError):
            delivery_ledger.record_main_chat_presentation(
                self.ledger, DATE, "mainchat", evidence="presented")
        led = delivery_ledger.load_ledger(self.ledger)
        self.assertFalse([e for e in led["entries"].values()
                          if e.get("channel_kind") == "main"])

    def test_withheld_all_fixtures_variant_records(self):
        os.remove(os.path.join(self.run, f"all_fixtures_{DATE}.html"))
        open(os.path.join(
            self.run, f"all_fixtures_withheld_{DATE}.txt"),
            "w").write("withheld notice")
        out = self.record_main()
        self.assertEqual(set(out),
                         {"codes_text", "report", "all_fixtures"})

    def test_fresh_package_not_shadowed_by_stale_original(self):
        open(os.path.join(
            self.run, "main_chat_fresh_board_delivery.txt"),
            "w").write("fresh codes package")
        self.record_main()
        led = delivery_ledger.load_ledger(self.ledger)
        codes = [e for e in led["entries"].values()
                 if e.get("channel_kind") == "main"
                 and e.get("artifact") == "codes_text"][0]
        import hashlib
        self.assertEqual(
            codes["content_sha256"],
            hashlib.sha256(b"fresh codes package").hexdigest())

    def test_empty_artifact_writes_no_entries(self):
        open(os.path.join(self.run, "report.html"), "w").close()
        with self.assertRaises(ValueError):
            self.record_main()
        led = delivery_ledger.load_ledger(self.ledger)
        self.assertFalse([e for e in led["entries"].values()
                          if e.get("channel_kind") == "main"])

    def test_next_day_job_stamp_does_not_suppress(self):
        open(os.path.join(
            self.crons,
            f"goat-board-whatsapp-{DATE}__runonce@2026-12-16T06:10:00.md"),
            "w").write("stray")
        self.record_main()
        result = self.evaluate(8, 0)
        missing = {(m["channel"], m["family"])
                   for m in result["delivery_completeness"]["missing"]}
        self.assertIn(("whatsapp", "board"), missing)

    def test_attempted_whatsapp_alerts_before_grace(self):
        led = delivery_ledger.load_ledger(self.ledger)
        led["entries"]["%s|whatsapp_board|whatsapp:1|1" % DATE] = {
            "run_date": DATE, "artifact": "whatsapp_board",
            "chat_id": "whatsapp:1", "status": "AMBIGUOUS",
            "created_at_utc": "2026-12-15T05:05:00+00:00",
            "updated_at_utc": "2026-12-15T05:05:00+00:00"}
        _write(self.ledger, led)
        self.record_main()
        result = self.evaluate(6, 5)
        self.assertTrue(result["alert"], result)
        board = [m for m in result["delivery_completeness"]["missing"]
                 if m["family"] == "board"]
        self.assertEqual(board[0]["status"], "AMBIGUOUS")
        plan = health.validate_delivery_plan(
            self.run, ledger_path=self.ledger, crons_dir=self.crons,
            date=DATE,
            now=datetime(2026, 12, 15, 6, 5, tzinfo=WAT))
        self.assertFalse(plan["ok"], plan)
        self.assertTrue(any("AMBIGUOUS" in g for g in plan["gaps"]))


if __name__ == "__main__":
    unittest.main()
