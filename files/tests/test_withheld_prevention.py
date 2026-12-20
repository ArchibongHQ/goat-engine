"""Seeded 20 Dec 2026 withheld shape: root causes, downstream split,
dispatch proof, fail-closed delivery. Synthetic fixtures only."""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import withheld_prevention as wp  # noqa: E402

DATE = "2026-12-20"


def write(run, name, obj):
    path = os.path.join(run, name)
    if isinstance(obj, str):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(obj)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh)
    return path


def today_board(run):
    write(run, "checklist.json", {"items": [
        {"id": "acq-count", "status": "FAIL", "blocking": True,
         "evidence": "1 board events without a market inventory: "
                     "sr:match:73258938; sweep 526 = events.json 526"},
        {"id": "an-rule21", "status": "FAIL", "blocking": True,
         "evidence": "no-bet reason is 'buffer' but the kickoff is "
                     "more than an hour from now"},
        {"id": "an-scored-share", "status": "FAIL", "blocking": False,
         "evidence": "scored-share census stale: census covers 9 "
                     "fixtures but the board has 526"},
        {"id": "slip-validate", "status": "FAIL", "blocking": True,
         "evidence": "validate_board.py exit 1; RESULT: FAIL"},
        {"id": "rep-fixtures", "status": "FAIL", "blocking": False,
         "evidence": "all_fixtures_2026-12-20.html missing from the "
                     "run folder"},
        {"id": "book-live", "status": "PENDING", "blocking": True,
         "evidence": "no booking file yet"},
        {"id": "slip-merge", "status": "PENDING", "blocking": True,
         "evidence": "no booking file yet"},
    ]})
    write(run, "validator_recovery2_2026-12-20.log",
          "FAIL R32 stale snapshot\nFAIL R33 Double Chance devig\n"
          "RESULT: FAIL\n")
    write(run, "preflight_2026-12-20.log",
          "PREFLIGHT: FAIL live<->repo drift\n")
    write(run, "suite_recovery_2026-12-20.log",
          "FAILED (failures=23, errors=5, skipped=14)\n")
    write(run, "driver5c_recovery_2026-12-20.log",
          "refresh rc=137 Killed python3 refresh.py\n")
    write(run, "withheld_%s.json" % DATE,
          {"status": "withheld", "ledger_notice": "recorded"})
    write(run, "withheld.html", "<html>WITHHELD</html>")


class TestRootCauseSplit(unittest.TestCase):
    def test_today_causes_classified_downstream_separated(self):
        with tempfile.TemporaryDirectory() as run:
            today_board(run)
            audit = wp.audit_run(run, DATE)
            cats = {c["category"] for c in audit["root_causes"]}
            self.assertEqual(cats, {
                "live_repo_drift", "oom_killed_stage", "suite_red",
                "stale_snapshot_r32", "double_chance_devig_r33",
                "missing_market_inventory", "stale_no_bet_reason",
                "stale_census", "all_fixtures_missing"})
            self.assertEqual(audit["downstream_pending"],
                             ["book-live", "slip-merge"])
            for cause in audit["root_causes"]:
                self.assertTrue(cause["prevention"])
                self.assertTrue(cause["recovery"])
                self.assertTrue(cause["proof"])
                self.assertTrue(cause["owner_lane"])

    def test_clear_board_not_blocked(self):
        with tempfile.TemporaryDirectory() as run:
            write(run, "checklist.json", {"items": [
                {"id": "acq-count", "status": "PASS"}]})
            audit = wp.audit_run(run, DATE)
            self.assertFalse(audit["blocked"])
            problems, _ = wp.verify(run, DATE, audit=audit)
            self.assertEqual(problems, [])


class TestDispatchProof(unittest.TestCase):
    def test_missing_dispatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as run:
            today_board(run)
            problems, _ = wp.verify(run, DATE)
            self.assertTrue(any("no fix dispatch" in p
                                for p in problems))
            self.assertEqual(wp.main([run, "--date", DATE]), 3)

    def test_record_dispatch_dedupes_and_verifies(self):
        with tempfile.TemporaryDirectory() as run:
            today_board(run)
            record, deduped = wp.record_dispatch(
                run, DATE, "board-owner", "agent-1")
            self.assertFalse(deduped)
            again, deduped = wp.record_dispatch(
                run, DATE, "board-owner", "agent-1")
            self.assertTrue(deduped)
            self.assertEqual(record["dispatch_id"],
                             again["dispatch_id"])
            problems, _ = wp.verify(run, DATE)
            self.assertEqual(problems, [])
            self.assertEqual(wp.main([
                run, "--date", DATE, "--record-dispatch",
                "--owner", "board-owner",
                "--dispatch-id", "agent-1"]), 0)

    def test_changed_causes_supersede_stale_dispatch(self):
        with tempfile.TemporaryDirectory() as run:
            today_board(run)
            wp.record_dispatch(run, DATE, "board-owner", "agent-1")
            write(run, "checklist.json", {"items": [
                {"id": "mystery", "status": "FAIL",
                 "evidence": "something new broke"}]})
            problems, _ = wp.verify(run, DATE)
            self.assertTrue(any("stale cause set" in p
                                for p in problems))
            record, _ = wp.record_dispatch(
                run, DATE, "board-owner", "agent-2")
            self.assertEqual(len(record["history"]), 1)
            self.assertIn("unknown_blocking_failure",
                          record["categories"])

    def test_dispatch_requires_owner_and_id(self):
        with tempfile.TemporaryDirectory() as run:
            today_board(run)
            with self.assertRaises(ValueError):
                wp.record_dispatch(run, DATE, "", "agent-1")
            with self.assertRaises(ValueError):
                wp.record_dispatch(run, DATE, "owner", "")

    def test_missing_page_and_ledger_fail_closed(self):
        with tempfile.TemporaryDirectory() as run:
            today_board(run)
            os.remove(os.path.join(run, "withheld.html"))
            write(run, "withheld_%s.json" % DATE,
                  {"status": "withheld",
                   "ledger_notice": "failed: ledger down"})
            wp.record_dispatch(run, DATE, "board-owner", "agent-1")
            problems, _ = wp.verify(run, DATE)
            self.assertTrue(any("withheld.html" in p
                                for p in problems))
            self.assertTrue(any("ledger notice" in p
                                for p in problems))


if __name__ == "__main__":
    unittest.main()


class TestSendBoundaryBypasses(unittest.TestCase):
    """20 Dec 2026 P0 audit: exemptions must never clear a hard gate."""

    def test_empty_checklist_withholds(self):
        import withheld_page
        decision = withheld_page.delivery_decision(
            [], checklist={"validator_exit": 0})
        self.assertTrue(decision["withhold"])
        self.assertIn("checklist-empty",
                      [i["id"] for i in decision["blocking"]])

    def test_missing_fingerprint_withholds(self):
        import withheld_page
        with tempfile.TemporaryDirectory() as run:
            decision = withheld_page.delivery_decision(
                [{"id": "acq-count", "status": "PASS"}],
                checklist={"validator_exit": 0}, run_dir=run)
            self.assertTrue(decision["withhold"])
            self.assertIn("board-fingerprint",
                          [i["id"] for i in decision["blocking"]])

    def test_whatsapp_fixtures_notice_never_clears_board_gate(self):
        src = open(os.path.join(FILES, "create_whatsapp_jobs.py"),
                   encoding="utf-8").read()
        self.assertNotIn("decision, error = None, None", src)

    def test_telegram_exemption_is_exact_not_name_based(self):
        src = open(os.path.join(FILES, "send_telegram.py"),
                   encoding="utf-8").read()
        self.assertNotIn('"withheld" not in artifact', src)
        self.assertIn("_exact_withheld", src)
        self.assertIn("assert_code_free", src)

    def test_resolve_refuses_without_passing_checklist(self):
        import emit_withheld
        with tempfile.TemporaryDirectory() as run:
            write(run, "withheld_%s.json" % DATE,
                  {"status": "withheld", "fixed": False})
            write(run, "checklist.json", {
                "validator_exit": 1,
                "items": [{"id": "slip-validate", "status": "FAIL"}]})
            self.assertEqual(
                emit_withheld.cmd_resolve(run, DATE, "corrected"), 1)
            event = json.load(open(os.path.join(
                run, "withheld_%s.json" % DATE)))
            self.assertEqual(event["status"], "withheld")
