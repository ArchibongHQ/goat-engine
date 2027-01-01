#!/usr/bin/env python3
"""F-317: delivery completeness guard.

8 Dec 2026 the Telegram codes message was never attempted -- no
INTENDED entry existed, so dedupe/integrity stayed silent and the
gap surfaced only in a later audit (ledger resolved NOT_SENT).
These tests pin absence-checking: a partial board names every
expected family with no SENT entry per channel, and the 06:05
pipeline health check alerts on it the same morning.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, FILES_DIR)


def _load(name):
    path = os.path.join(FILES_DIR, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ledger_mod = _load("delivery_ledger")
health = _load("pipeline_health")
WAT = timezone(timedelta(hours=1))
CHAT = "1115144531"


# Slice G (16 Dec 2026): SENT entries bind to the current
# artefact fingerprint, so the fixture writes the artefacts and
# stamps their hashes instead of relying on vacuous ok.
_ARTEFACTS = {
    "telegram_codes_message.txt": b"codes",
    "main_chat_board_delivery.txt": b"codes",
    "report.html": b"report",
    "feeling_lucky_message.txt": b"lucky",
}
_FAMILY_SHA = {
    "codes_text": hashlib.sha256(b"codes").hexdigest(),
    "report.html": hashlib.sha256(b"report").hexdigest(),
    "whatsapp_board": hashlib.sha256(b"report").hexdigest(),
    "all_fixtures": hashlib.sha256(b"fixtures").hexdigest(),
    "feeling_lucky": hashlib.sha256(b"lucky").hexdigest(),
}


def _entry(date, artifact, status, chat=CHAT, attempt=1):
    key = ledger_mod.make_key(date, artifact, chat, attempt=attempt)
    entry = {"run_date": date, "artifact": artifact,
             "status": status, "attempts": [],
             "content_sha256": _FAMILY_SHA.get(artifact)}
    if str(chat).startswith("main:"):
        entry["evidence"] = "presented [presentation_id: p1]"
    return key, entry


def _ledger(*entries):
    return {"version": 1, "entries": dict(entries), "notices": []}


class CompletenessTest(unittest.TestCase):
    def test_eight_dec_shape_codes_never_attempted(self):
        led = _ledger(_entry("2026-12-08", "report.html", "SENT"),
                      _entry("2026-12-08", "all_fixtures", "SENT"))
        r = ledger_mod.delivery_completeness(led, "2026-12-08")
        self.assertFalse(r["ok"])
        self.assertEqual(r["missing"], [{
            "channel": CHAT, "family": "codes",
            "status": "NEVER_ATTEMPTED", "statuses_seen": []}])

    def test_intended_only_is_missing_with_status(self):
        led = _ledger(_entry("2026-12-12", "report.html", "SENT"),
                      _entry("2026-12-12", "all_fixtures", "SENT"),
                      _entry("2026-12-12", "codes_text", "INTENDED"))
        r = ledger_mod.delivery_completeness(led, "2026-12-12")
        self.assertFalse(r["ok"])
        self.assertEqual(r["missing"][0]["status"], "INTENDED")

    def test_complete_board_variant_labels(self):
        led = _ledger(
            _entry("2026-12-11", "codes_text", "SUPERSEDED"),
            _entry("2026-12-11", "codes_text", "SENT", attempt=4),
            _entry("2026-12-11",
                   "GOAT AI Punter Report - Friday - 11-12-2026.html",
                   "SENT"),
            _entry("2026-12-11", "all_fixtures_replacement", "SENT"))
        self.assertTrue(
            ledger_mod.delivery_completeness(led, "2026-12-11")["ok"])

    def test_withheld_only_day_is_complete(self):
        led = _ledger(_entry("2026-12-12", "withheld.html", "SENT"))
        r = ledger_mod.delivery_completeness(led, "2026-12-12")
        self.assertTrue(r["ok"])
        self.assertTrue(r["channels"][CHAT]["withheld_sent"])

    def test_no_sends_is_dead_mans_switch_not_this_guard(self):
        self.assertTrue(ledger_mod.delivery_completeness(
            _ledger(), "2026-12-12")["ok"])

    def test_per_channel_gap_named(self):
        led = _ledger(
            _entry("2026-12-12", "codes_text", "SENT"),
            _entry("2026-12-12", "report.html", "SENT"),
            _entry("2026-12-12", "all_fixtures", "SENT"),
            _entry("2026-12-12", "report.html", "SENT", chat="999"))
        r = ledger_mod.delivery_completeness(led, "2026-12-12")
        self.assertFalse(r["ok"])
        self.assertEqual({m["channel"] for m in r["missing"]}, {"999"})
        self.assertEqual({m["family"] for m in r["missing"]},
                         {"codes", "all_fixtures"})


class HealthWiringTest(unittest.TestCase):
    def _setup(self, led):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        runs = os.path.join(tmp, "runs")
        os.makedirs(os.path.join(runs, "2026-12-08"))
        with open(os.path.join(runs, "2026-12-08", "codes.json"),
                  "w") as f:
            f.write("codes")
        for name, data in _ARTEFACTS.items():
            with open(os.path.join(runs, "2026-12-08", name),
                      "wb") as f:
                f.write(data)
        with open(os.path.join(
                runs, "2026-12-08", "all_fixtures_2026-12-08.html"),
                "wb") as f:
            f.write(b"fixtures")
        path = os.path.join(tmp, "ledger.json")
        with open(path, "w") as f:
            json.dump(led, f)
        return runs, path

    def test_health_alerts_same_morning_on_partial_board(self):
        runs, path = self._setup(_ledger(
            _entry("2026-12-08", "report.html", "SENT"),
            _entry("2026-12-08", "all_fixtures", "SENT")))
        now = datetime(2026, 12, 8, 6, 5, tzinfo=WAT)
        r = health.evaluate_health(runs, "2026-12-08", now=now,
                                   ledger_path=path)
        self.assertTrue(r["alert"])
        self.assertTrue(any("codes not SENT" in x
                            for x in r["reasons"]))

    def test_health_quiet_before_deadline_and_when_complete(self):
        runs, path = self._setup(_ledger(
            _entry("2026-12-08", "report.html", "SENT")))
        early = datetime(2026, 12, 8, 5, 0, tzinfo=WAT)
        self.assertFalse(health.evaluate_health(
            runs, "2026-12-08", now=early, ledger_path=path)["alert"])
        # Complete means dashboard, Telegram, WhatsApp and main,
        # not Telegram only.
        runs, path = self._setup(_ledger(
            _entry("2026-12-08", "codes_text", "SENT"),
            _entry("2026-12-08", "report.html", "SENT"),
            _entry("2026-12-08", "all_fixtures", "SENT"),
            _entry("2026-12-08", "whatsapp_board", "SENT",
                   chat="whatsapp:1"),
            _entry("2026-12-08", "all_fixtures", "SENT",
                   chat="whatsapp:1"),
            _entry("2026-12-08", "feeling_lucky", "SENT",
                   chat="whatsapp:1"),
            _entry("2026-12-08", "codes_text", "SENT", chat="main:1"),
            _entry("2026-12-08", "report.html", "SENT", chat="main:1"),
            _entry("2026-12-08", "all_fixtures", "SENT",
                   chat="main:1"),
            _entry("2026-12-08", "codes_text", "SENT",
                   chat="dashboard:primary"),
            _entry("2026-12-08", "report.html", "SENT",
                   chat="dashboard:primary"),
            _entry("2026-12-08", "all_fixtures", "SENT",
                   chat="dashboard:primary")))
        now = datetime(2026, 12, 8, 6, 5, tzinfo=WAT)
        self.assertFalse(health.evaluate_health(
            runs, "2026-12-08", now=now, ledger_path=path)["alert"])

    def test_unreadable_ledger_alerts_not_silent(self):
        runs, _ = self._setup(_ledger())
        now = datetime(2026, 12, 8, 6, 5, tzinfo=WAT)
        r = health.evaluate_health(
            runs, "2026-12-08", now=now,
            ledger_path=os.path.join(runs, "nope.json"))
        self.assertTrue(r["alert"])
        self.assertTrue(any("unverifiable" in x for x in r["reasons"]))


if __name__ == "__main__":
    unittest.main()
