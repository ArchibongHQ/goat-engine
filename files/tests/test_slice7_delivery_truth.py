#!/usr/bin/env python3
"""Slice 7 (15 Dec 2026): delivery truth must not read vacuous ok.

- A stale withheld notice does not cover a fresh board.
- A fresh SENT whose content fingerprint is missing or does not
  match the current board artefact does not satisfy completeness.
- WhatsApp/main board recording requires the sent source file, so
  every immediate record carries a fingerprint.
- A checklist with no fingerprint, or a fingerprint for another
  board, withholds instead of reading as no gate failure, and the
  report does not render it as current.
- Saved-cron sync is scripted, dry-run by default, body-only, and
  refuses repo-only or schedule-mismatched bodies.
- The directive register traces these directives to artefacts.
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)
DATE = "2026-12-15"
BOARD_AT = "2026-12-15T04:00:00+00:00"
FRESH = "2026-12-15T05:00:00+00:00"
STALE = "2026-12-15T03:00:00+00:00"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ledger = load("delivery_ledger")


def entry(artifact, chat, when=FRESH, sha=None, status="SENT",
          evidence=None):
    key = ledger.make_key(DATE, artifact, chat)
    e = {"run_date": DATE, "artifact": artifact, "status": status,
         "updated_at_utc": when, "content_sha256": sha,
         "attempts": []}
    if evidence:
        e["evidence"] = evidence
    return key, e


def led(*entries):
    return {"version": 1, "entries": dict(entries), "notices": []}


class FreshnessFingerprintTest(unittest.TestCase):
    def test_stale_withheld_does_not_cover_fresh_board(self):
        r = ledger.delivery_completeness(
            led(entry("withheld.html", "main:1", when=STALE)),
            DATE, board_generated_at=BOARD_AT,
            expected_channel_kinds=["main"])
        self.assertFalse(r["ok"])
        self.assertEqual({m["family"] for m in r["missing"]},
                         {"codes", "report", "all_fixtures"})

    def test_fresh_withheld_still_covers(self):
        r = ledger.delivery_completeness(
            led(entry("withheld.html", "main:1", when=FRESH)),
            DATE, board_generated_at=BOARD_AT,
            expected_channel_kinds=["main"])
        self.assertTrue(r["ok"], r["missing"])

    def test_fingerprint_mismatch_and_missing_are_not_sent(self):
        good = hashlib.sha256(b"report").hexdigest()
        r = ledger.delivery_completeness(
            led(entry("codes_text", "111", sha=None),
                entry("report.html", "111", sha="0" * 64),
                entry("all_fixtures", "111", sha=good)),
            DATE, board_generated_at=BOARD_AT,
            expected_channel_kinds=["telegram"],
            expected_fingerprints={("telegram", "codes"): good,
                                   ("telegram", "report"): good,
                                   ("telegram", "all_fixtures"): good})
        self.assertFalse(r["ok"])
        by_family = {m["family"]: m["status"] for m in r["missing"]}
        self.assertEqual(by_family, {"codes": "FINGERPRINT_MISSING",
                                     "report": "FINGERPRINT_MISMATCH"})

    def test_matching_fingerprints_pass(self):
        good = hashlib.sha256(b"x").hexdigest()
        r = ledger.delivery_completeness(
            led(entry("codes_text", "111", sha=good),
                entry("report.html", "111", sha=good),
                entry("all_fixtures", "111", sha=good)),
            DATE, board_generated_at=BOARD_AT,
            expected_channel_kinds=["telegram"],
            expected_fingerprints={"codes": good, "report": good,
                                   "all_fixtures": good})
        self.assertTrue(r["ok"], r["missing"])


class ImmediateRecordingTest(unittest.TestCase):
    def test_whatsapp_board_record_requires_source_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "ledger.json")
            rc = ledger.main([
                "--ledger", path, "record-delivery",
                "--run-date", DATE, "--channel", "whatsapp:1",
                "--artifact", "whatsapp_board",
                "--evidence", "job fired"])
            self.assertEqual(rc, 1)
            self.assertFalse(os.path.exists(path))

    def test_whatsapp_board_record_with_source_binds_hash(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "report.html")
            with open(src, "wb") as fh:
                fh.write(b"board")
            path = os.path.join(td, "ledger.json")
            rc = ledger.main([
                "--ledger", path, "record-delivery",
                "--run-date", DATE, "--channel", "whatsapp:1",
                "--artifact", "whatsapp_board",
                "--evidence", "job fired", "--source-file", src,
                "--init"])
            self.assertEqual(rc, 0)
            doc = json.load(open(path))
            only = next(iter(doc["entries"].values()))
            self.assertEqual(
                only["content_sha256"],
                hashlib.sha256(b"board").hexdigest())

    def test_cron_wording_requires_immediate_source_bound_record(self):
        main = open(os.path.join(
            REPO, "crons/daily",
            "daily-oracle-pipeline__daily@01:00:00.md")).read()
        self.assertIn("immediately after WhatsApp delivery", main)
        self.assertIn("--source-file <file sent> is REQUIRED", main)
        self.assertIn("hashless WhatsApp/main board record", main)


class ChecklistWithholdTest(unittest.TestCase):
    def _run_dir(self, td, checklist):
        run = os.path.join(td, DATE)
        os.makedirs(run)
        for name, body in (("verdicts.json", "[]"),
                           ("slips.json", "{}")):
            with open(os.path.join(run, name), "w") as fh:
                fh.write(body)
        with open(os.path.join(run, "checklist.json"), "w") as fh:
            json.dump(checklist, fh)
        return run

    def _checklist(self, fp):
        return {"validator_exit": 0, "items": [
            {"id": "rep-deliver", "blocking": True,
             "status": "PENDING", "title": "deliver", "rule": "r",
             "evidence": ""},
            {"id": "wa-deliver", "blocking": True,
             "status": "PENDING", "title": "wa", "rule": "r",
             "evidence": ""},
            {"id": "slip-build", "blocking": True,
             "status": "PASS", "title": "slips", "rule": "r",
             "evidence": "ok"}],
            "summary": {"PASS": 1}, "board_fingerprint": fp}

    def test_missing_fingerprint_withholds(self):
        emit = load("emit_withheld")
        with tempfile.TemporaryDirectory() as td:
            run = self._run_dir(td, self._checklist({}))
            rc = emit.cmd_emit(run, DATE, "report.html", None,
                               ledger_path=os.path.join(td, "l.json"))
            self.assertEqual(rc, 0)
            event = json.load(open(os.path.join(
                run, "withheld_%s.json" % DATE)))
            self.assertIn("checklist-fingerprint",
                          [c["id"] for c in event["failing_checks"]])

    def test_matching_fingerprint_and_delivery_pendings_do_not_withhold(self):
        emit = load("emit_withheld")
        with tempfile.TemporaryDirectory() as td:
            fp = {}
            for key, body in (("verdicts", "[]"), ("slips", "{}")):
                fp[key] = {"file": key + ".json",
                           "sha256": hashlib.sha256(
                               body.encode()).hexdigest()}
            run = self._run_dir(td, self._checklist(fp))
            rc = emit.cmd_emit(run, DATE, "report.html", None,
                               ledger_path=os.path.join(td, "l.json"))
            self.assertEqual(rc, 2)


class SavedCronSyncTest(unittest.TestCase):
    def _tree(self, td, live_body="old\n", repo_body="new\n",
              live_sched="daily@01:00:00", repo_sched="daily@01:00:00",
              live=True):
        repo = os.path.join(td, "repo", "daily")
        saved = os.path.join(td, "saved", "daily")
        os.makedirs(repo)
        os.makedirs(saved)
        name = "job__daily@01:00:00.md"
        with open(os.path.join(repo, name), "w") as fh:
            fh.write("---\nname: job\nschedule: %s\nenabled: true\n"
                     "device_id: repo-device\n---\n%s"
                     % (repo_sched, repo_body))
        if live:
            with open(os.path.join(saved, name), "w") as fh:
                fh.write("---\nname: job\nschedule: %s\nenabled: true\n"
                         "device_id: live-device\n---\n%s"
                         % (live_sched, live_body))
        return os.path.dirname(repo), os.path.dirname(saved), name

    def test_dry_run_changes_nothing_apply_keeps_live_frontmatter(self):
        sync = load("sync_saved_crons")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, name = self._tree(td)
            plan = sync.plan_sync(repo, saved)
            self.assertEqual([p["action"] for p in plan], ["update"])
            with open(os.path.join(saved, "daily", name)) as fh:
                self.assertIn("old", fh.read())
            sync.apply_sync(plan)
            text = open(os.path.join(saved, "daily", name)).read()
            self.assertIn("device_id: live-device", text)
            self.assertTrue(text.endswith("new\n"))

    def test_repo_only_and_schedule_mismatch_refused(self):
        sync = load("sync_saved_crons")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = self._tree(td, live=False)
            self.assertEqual(sync.plan_sync(repo, saved)[0]["action"],
                             "refuse-repo-only")
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _ = self._tree(
                td, repo_sched="daily@02:00:00")
            self.assertEqual(sync.plan_sync(repo, saved)[0]["action"],
                             "refuse-schedule-mismatch")


class DirectiveTraceTest(unittest.TestCase):
    def test_slice7_directives_trace_to_artefacts(self):
        gate = load("directive_trace_gate")
        register = json.load(open(os.path.join(
            FILES, "directive_trace_register.json")))
        ids = {d["id"] for d in register["directives"]}
        self.assertIn("D-DELIVERY-TRUTH-2026-12-15", ids)
        self.assertIn("D-CHECKLIST-WITHHOLD-2026-12-15", ids)
        report = gate.trace(register, {
            "slips": {}, "board": {"verdicts": [{}]},
            "pool": [{"eventId": "1"}],
            "writing_scan_report": "writing-scan: prose clean",
            "delivery_completeness": {"ok": True, "missing": []},
            "checklist": {"board_fingerprint": {
                "verdicts": {"sha256": "a" * 64},
                "slips": {"sha256": "b" * 64}}}})
        mine = {k: report["directives"][k] for k in (
            "D-DELIVERY-TRUTH-2026-12-15",
            "D-CHECKLIST-WITHHOLD-2026-12-15")}
        self.assertTrue(all(v["verdict"] == "PASS"
                            for v in mine.values()), report["findings"])


if __name__ == "__main__":
    unittest.main()
