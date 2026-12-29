#!/usr/bin/env python3
"""Slice A fix-all (15 Dec 2026): vacuous-ok completeness hole and
cron ledger wording.

The completeness guard named a wholly absent expected channel, but
a channel that was present in the ledger with only non-board or
superseded entries and nothing SENT still read ok. An expected
channel must show a SENT board family (or a SENT withheld notice)
before it can count as covered.

Cron pins: midday is enabled in the repo copy and carries delivery
ledger recording wording; early and midday ledger wording never
records the main board presentation through the generic command;
all three bodies carry the SportyBet booking-link label rule and
the daily body carries the one-presentation main recording owner.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(FILES_DIR)
CRONS = os.path.join(REPO, "crons", "daily")
sys.path.insert(0, FILES_DIR)


def _load(name):
    path = os.path.join(FILES_DIR, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ledger_mod = _load("delivery_ledger")

EARLY = "daily-oracle-early-pass__daily@22:00:00.md"
MAIN = "daily-oracle-pipeline__daily@01:00:00.md"
MIDDAY = "daily-oracle-midday-refresh__daily@12:00:00.md"
DATE = "2026-12-15"


def _entry(artifact, status, chat, attempt=1):
    key = ledger_mod.make_key(DATE, artifact, chat, attempt=attempt)
    entry = {"run_date": DATE, "artifact": artifact,
             "status": status, "attempts": []}
    if str(chat).startswith("main:"):
        entry["evidence"] = "presented [presentation_id: p1]"
    return key, entry


def _ledger(*entries):
    return {"version": 1, "entries": dict(entries), "notices": []}


def _complete_telegram_whatsapp():
    return [
        _entry("codes_text", "SENT", "111"),
        _entry("report.html", "SENT", "111"),
        _entry("all_fixtures", "SENT", "111"),
        _entry("whatsapp_board", "SENT", "whatsapp:1"),
        _entry("all_fixtures", "SENT", "whatsapp:1"),
        _entry("feeling_lucky", "SENT", "whatsapp:1"),
    ]


def body(name):
    with open(os.path.join(CRONS, name), encoding="utf-8") as fh:
        return fh.read()


class VacuousOkTest(unittest.TestCase):
    def test_expected_channel_with_only_correction_is_not_ok(self):
        led = _ledger(
            *_complete_telegram_whatsapp(),
            _entry("correction_note", "SENT", "main:1"))
        r = ledger_mod.delivery_completeness(
            led, DATE,
            expected_channel_kinds=["telegram", "whatsapp", "main"])
        self.assertFalse(r["ok"])
        self.assertEqual(
            {m["family"] for m in r["missing"]
             if m["channel"].startswith("main")},
            {"codes", "report", "all_fixtures"})

    def test_expected_channel_with_only_superseded_is_not_ok(self):
        led = _ledger(
            *_complete_telegram_whatsapp(),
            _entry("codes_text", "SUPERSEDED", "main:1"),
            _entry("report.html", "SUPERSEDED", "main:1"),
            _entry("all_fixtures", "SUPERSEDED", "main:1"))
        r = ledger_mod.delivery_completeness(
            led, DATE,
            expected_channel_kinds=["telegram", "whatsapp", "main"])
        self.assertFalse(r["ok"])
        self.assertEqual(
            {m["family"] for m in r["missing"]
             if m["channel"].startswith("main")},
            {"codes", "report", "all_fixtures"})

    def test_expected_channel_withheld_sent_still_covers(self):
        led = _ledger(
            *_complete_telegram_whatsapp(),
            _entry("withheld.html", "SENT", "main:1"))
        r = ledger_mod.delivery_completeness(
            led, DATE,
            expected_channel_kinds=["telegram", "whatsapp", "main"])
        self.assertTrue(r["ok"], r["missing"])

    def test_no_expected_kinds_keeps_dead_mans_switch_split(self):
        # Without an expectation, absence stays the dead-man's
        # switch job, not this guard (F-317 contract).
        self.assertTrue(
            ledger_mod.delivery_completeness(_ledger(), DATE)["ok"])


class CronWordingTest(unittest.TestCase):
    def test_midday_enabled_in_repo_copy(self):
        # Test-change-reason: Peter approved re-enabling only after
        # settled proof, in a named order, and midday was
        # re-enabled live on 15 Dec 2026 after that proof gate.
        # The repository record stayed disabled until repo enabled
        # records were reconciled to live state on 29 Dec 2026.
        # The record must now say enabled, matching live state,
        # so cron sync refuses drift instead of hiding it.
        text = body(MIDDAY)
        self.assertIn("\nenabled: true\n", text.split("---", 2)[1])

    def test_midday_ledger_recording_wording(self):
        text = body(MIDDAY)
        self.assertIn("MIDDAY DELIVERY LEDGER RECORDING", text)
        self.assertIn("record-delivery", text)
        self.assertIn("midday_update", text)
        self.assertIn("all_fixtures_midday", text)
        self.assertIn("never a resend", text)
        self.assertIn("separate fixtures ledger", text)

    def test_early_ledger_wording_never_generic_main_board(self):
        text = body(EARLY)
        self.assertIn("EARLY DELIVERY LEDGER RECORDING", text)
        self.assertIn("codes_text_early", text)
        self.assertNotIn(
            "--artifact whatsapp_board|all_fixtures|feeling_lucky"
            "|codes_text|report.html", text)

    def test_all_three_carry_booking_link_label_rule(self):
        for name in (MAIN, EARLY, MIDDAY):
            with self.subTest(cron=name):
                text = body(name)
                self.assertIn("SportyBet code:", text)
                self.assertIn(
                    "https://www.sportybet.com/ng/?shareCode=", text)

    def test_daily_main_presentation_recording_owner(self):
        text = body(MAIN)
        self.assertIn("MAIN-CHAT RECORDING OWNER", text)
        self.assertIn("record-main-presentation", text)
        self.assertIn("codes, report and all-fixtures are all shown "
                      "in ONE presentation", text)
        self.assertIn("MAIN-CHAT CLOSE-OUT OWED", text)


if __name__ == "__main__":
    unittest.main()
