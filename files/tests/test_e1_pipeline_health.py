#!/usr/bin/env python3
"""E1+E3 (11 Dec 2026 out-of-scope sweep): pipeline stage-result health
check and closing-odds consolidation support.

E1: stage results (acquire/analyse/gates/book/deliver), alert on 2
consecutive pipeline failures or no board by 06:00 WAT, dead-man's
switch on absence of output, success resets the counter, fail-open.
E3: closing coverage % + missed-fixture list printed, closing source
tier (sharp/soft/SportyBet) per pick, tiers never pooled in headline
CLV, shipped selections fetched first, paced requests.
"""

import importlib.util
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, FILES_DIR)

_PREV = {n: sys.modules.get(n) for n in (
    "pipeline_health", "closing_sweep_summary", "closing_odds",
    "closing_snapshot_driver", "clv")}


def _load(name):
    path = os.path.join(FILES_DIR, name + ".py")
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


health = _load("pipeline_health")
summ = _load("closing_sweep_summary")
co = _load("closing_odds")
drv = _load("closing_snapshot_driver")
clv = _load("clv")

for _n, _m in _PREV.items():
    if _m is None:
        sys.modules.pop(_n, None)
    else:
        sys.modules[_n] = _m

WAT = timezone(timedelta(hours=1))


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


class TestStageResults(unittest.TestCase):
    def test_record_all_stages_and_read_back(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-12")
            os.makedirs(run)
            for stage in ("acquire", "analyse", "gates", "book", "deliver"):
                self.assertTrue(health.record_stage(run, stage, "ok"))
            doc = health.load_stage_results(run)
            self.assertEqual(
                [doc["stages"][s]["status"] for s in health.STAGES],
                ["ok"] * 5)
            self.assertEqual(health.stopped_at(doc), None)

    def test_stopped_at_names_first_failed_or_missing_stage(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-12")
            os.makedirs(run)
            health.record_stage(run, "acquire", "ok")
            health.record_stage(run, "analyse", "failed", detail="timeout")
            doc = health.load_stage_results(run)
            self.assertEqual(health.stopped_at(doc), "analyse")

    def test_record_stage_fail_open_never_raises(self):
        # Missing run dir / bad stage: returns False, never raises, so
        # recording can never block board delivery.
        self.assertFalse(health.record_stage(
            "/nonexistent-dir-xyz/run", "acquire", "ok"))
        with tempfile.TemporaryDirectory() as root:
            self.assertFalse(health.record_stage(root, "bogus", "ok"))


class TestHealthCheck(unittest.TestCase):
    def _root_with_board(self, root, date="2026-12-12"):
        run = os.path.join(root, date)
        os.makedirs(run)
        health.record_stage(run, "deliver", "ok")
        return run

    def test_two_consecutive_failures_alert_and_success_resets(self):
        with tempfile.TemporaryDirectory() as root:
            self._root_with_board(root)
            now = datetime(2026, 12, 12, 5, 0, tzinfo=WAT)
            health.record_outcome(root, "2026-12-10", success=False)
            r1 = health.evaluate_health(root, "2026-12-12", now=now)
            self.assertFalse(r1["alert"])
            self.assertEqual(r1["consecutive_failures"], 1)
            health.record_outcome(root, "2026-12-11", success=False)
            r2 = health.evaluate_health(root, "2026-12-12", now=now)
            self.assertTrue(r2["alert"])
            self.assertEqual(r2["consecutive_failures"], 2)
            self.assertTrue(any("consecutive" in x for x in r2["reasons"]))
            # Idempotent: re-recording the same date does not double count.
            health.record_outcome(root, "2026-12-11", success=False)
            self.assertEqual(
                health.evaluate_health(root, "2026-12-12", now=now)
                ["consecutive_failures"], 2)
            health.record_outcome(root, "2026-12-12", success=True)
            r3 = health.evaluate_health(root, "2026-12-12", now=now)
            self.assertFalse(r3["alert"])
            self.assertEqual(r3["consecutive_failures"], 0)

    def test_no_board_by_0600_alerts_dead_mans_switch(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-12")
            os.makedirs(run)
            health.record_stage(run, "acquire", "ok")
            before = datetime(2026, 12, 12, 5, 59, tzinfo=WAT)
            self.assertFalse(
                health.evaluate_health(root, "2026-12-12", now=before)["alert"])
            after = datetime(2026, 12, 12, 6, 1, tzinfo=WAT)
            r = health.evaluate_health(root, "2026-12-12", now=after)
            self.assertTrue(r["alert"])
            self.assertTrue(any("06:00" in x for x in r["reasons"]))
            self.assertEqual(r["stopped_at"], "analyse")

    def test_board_artifact_suppresses_dead_mans_alert(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-12")
            os.makedirs(run)
            with open(os.path.join(
                    run, "GOAT AI Punter Report - Saturday - 12-12-2026.html"),
                    "w") as f:
                f.write("<html>board</html>")
            after = datetime(2026, 12, 12, 6, 30, tzinfo=WAT)
            r = health.evaluate_health(root, "2026-12-12", now=after)
            self.assertFalse(r["alert"])
            self.assertTrue(r["board_present"])

    def test_corrupt_state_fail_open(self):
        with tempfile.TemporaryDirectory() as root:
            self._root_with_board(root)
            with open(os.path.join(root, health.STATE_FILENAME), "w") as f:
                f.write("{not json")
            now = datetime(2026, 12, 12, 5, 0, tzinfo=WAT)
            r = health.evaluate_health(root, "2026-12-12", now=now)
            self.assertFalse(r["alert"])
            self.assertEqual(r["consecutive_failures"], 0)

    def test_cli_check_exit_codes(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-12")
            os.makedirs(run)
            out = io.StringIO()
            with redirect_stdout(out):
                rc = health.main(["check", "--runs-root", root,
                                  "--date", "2026-12-12",
                                  "--now", "2026-12-12T06:05:00+01:00"])
            self.assertEqual(rc, 2)
            self.assertIn("ALERT", out.getvalue())
            health.record_stage(run, "deliver", "ok")
            # Slice G (16 Dec 2026): SENT entries bind to the
            # current artefact fingerprint; write the artefacts
            # and stamp their hashes.
            _data = {
                "codes.json": b"codes",
                "telegram_codes_message.txt": b"codes",
                "main_chat_board_delivery.txt": b"codes",
                "report.html": b"report",
                "all_fixtures_2026-12-12.html": b"fixtures",
                "feeling_lucky_message.txt": b"lucky",
            }
            for _name, _bytes in _data.items():
                with open(os.path.join(run, _name), "wb") as f:
                    f.write(_bytes)
            _sha = {
                "codes_text": hashlib.sha256(b"codes").hexdigest(),
                "report.html": hashlib.sha256(b"report").hexdigest(),
                "whatsapp_board":
                    hashlib.sha256(b"report").hexdigest(),
                "all_fixtures":
                    hashlib.sha256(b"fixtures").hexdigest(),
                "feeling_lucky":
                    hashlib.sha256(b"lucky").hexdigest(),
            }
            # Complete = dashboard, Telegram, WhatsApp and main.
            entries = {}
            for art, chat in [
                    ("codes_text", "999"), ("report.html", "999"),
                    ("all_fixtures", "999"),
                    ("whatsapp_board", "whatsapp:1"),
                    ("all_fixtures", "whatsapp:1"),
                    ("feeling_lucky", "whatsapp:1"),
                    ("codes_text", "main:1"), ("report.html", "main:1"),
                    ("all_fixtures", "main:1"),
                    ("codes_text", "dashboard:primary"),
                    ("report.html", "dashboard:primary"),
                    ("all_fixtures", "dashboard:primary")]:
                entries["2026-12-12|%s|%s|1" % (art, chat)] = {
                    "run_date": "2026-12-12", "artifact": art,
                    "chat_id": chat, "status": "SENT",
                    "evidence": "presented [presentation_id: p1]",
                    "content_sha256": _sha[art],
                    "created_at_utc": "2026-12-12T05:30:00+00:00",
                    "updated_at_utc": "2026-12-12T05:30:00+00:00"}
            ledger = os.path.join(root, "ledger.json")
            with open(ledger, "w") as f:
                json.dump({"version": 1, "entries": entries, "notices": []}, f)
            out = io.StringIO()
            with redirect_stdout(out):
                rc = health.main(["check", "--runs-root", root,
                                  "--date", "2026-12-12",
                                  "--ledger", ledger,
                                  "--now", "2026-12-12T06:05:00+01:00"])
            self.assertEqual(rc, 0)



if __name__ == "__main__":
    unittest.main()
