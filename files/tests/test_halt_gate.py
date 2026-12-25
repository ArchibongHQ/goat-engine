import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_gate as h

NOW = datetime(2026, 12, 25, 13, 50, tzinfo=timezone.utc)
RECORD = os.path.join(os.path.dirname(__file__), "..", "halt_record.json")


def load():
    with open(RECORD, encoding="utf-8") as handle:
        return json.load(handle)


def lifted():
    record = load()
    record["active"] = False
    for issue in record["eight_issues"].values():
        issue.update(status="closed_proven", proof="artefact named")
    for row in record["matrix_rows"].values():
        row["status"] = "proven"
    record["cron_audit_decision"] = {
        "recorded": True, "decision": "groups decided",
        "decided_at_wat": "2026-12-26T10:00:00+01:00"}
    record["halt_flag_proof"] = "dry replay refusal and lift pass"
    record["lift"] = {
        "decided_by": "Peter Archibong",
        "exact_words": "Lift the halt and ship.",
        "decided_at_wat": "2026-12-26T11:00:00+01:00",
        "scope": ["all_shipping"]}
    return record


class HaltGateTest(unittest.TestCase):
    def test_early_pipeline_entry_refused_codes_zero(self):
        allowed, reasons = h.evaluate("early_generation", load(), NOW)
        self.assertFalse(allowed)
        self.assertIn("codes stay zero", reasons[0])

    def test_main_generation_booking_delivery_refused(self):
        for action in ("generation", "booking", "delivery",
                       "telegram_delivery", "whatsapp_delivery",
                       "feeling_lucky", "withheld_notice"):
            allowed, _ = h.evaluate(action, load(), NOW)
            self.assertFalse(allowed, action)

    def test_boundary_actions_allowed_without_job_change(self):
        for action in ("prep_cache_warming",
                       "withheld_watcher_report", "fix_work"):
            allowed, reasons = h.evaluate(action, {}, NOW)
            self.assertTrue(allowed, action)
            self.assertIn("scheduled job state unchanged", reasons[0])

    def test_missing_and_corrupt_record_refuse(self):
        with self.assertRaises(h.HaltRefusal):
            h.require_allowed("booking", "/nonexistent/halt.json", NOW)
        with tempfile.NamedTemporaryFile(
                "w", suffix=".json", delete=False) as handle:
            handle.write("{broken")
            path = handle.name
        try:
            with self.assertRaises(h.HaltRefusal) as caught:
                h.require_allowed("booking", path, NOW)
            self.assertTrue(caught.exception.unreadable)
        finally:
            os.unlink(path)

    def test_stale_record_refuses_even_with_lift(self):
        late = datetime(2026, 12, 27, tzinfo=timezone.utc)
        allowed, reasons = h.evaluate("booking", lifted(), late)
        self.assertFalse(allowed)
        self.assertTrue(any("stale" in r for r in reasons))

    def test_inactive_without_lift_refuses(self):
        record = load()
        record["active"] = False
        allowed, reasons = h.evaluate("booking", record, NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("no recorded Peter lift" in r
                            for r in reasons))

    def test_complete_lift_passes(self):
        allowed, _ = h.evaluate("booking", lifted(), NOW)
        self.assertTrue(allowed)

    def test_one_open_issue_blocks_lift(self):
        record = lifted()
        record["eight_issues"]["arbiter_reconciliation"]["status"] = \
            "open"
        allowed, reasons = h.evaluate("booking", record, NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("arbiter_reconciliation" in r
                            for r in reasons))

    def test_unproven_row_needs_recorded_peter_ruling(self):
        record = lifted()
        record["matrix_rows"]["D04"] = {"status": "unproven",
                                        "peter_ruling": None}
        allowed, _ = h.evaluate("booking", record, NOW)
        self.assertFalse(allowed)
        record["matrix_rows"]["D04"]["peter_ruling"] = {
            "decided_by": "Peter Archibong",
            "exact_words": "Ship with D04 named.",
            "decided_at_wat": "2026-12-26T11:00:00+01:00",
            "scope": "D04 only", "review_point": "next board"}
        allowed, _ = h.evaluate("booking", record, NOW)
        self.assertTrue(allowed)

    def test_lift_scope_must_cover_action(self):
        record = lifted()
        record["lift"]["scope"] = ["generation"]
        allowed, _ = h.evaluate("booking", record, NOW)
        self.assertFalse(allowed)
        allowed, _ = h.evaluate("generation", record, NOW)
        self.assertTrue(allowed)

    def test_exact_words_tamper_refuses(self):
        record = lifted()
        record["peter_halt_words"] = "summary instead of exact words"
        allowed, reasons = h.evaluate("booking", record, NOW)
        self.assertFalse(allowed)
        self.assertTrue(any("exact halt words" in r for r in reasons))

    def test_unknown_action_refuses(self):
        allowed, _ = h.evaluate("ship_it_anyway", lifted(), NOW)
        self.assertFalse(allowed)

    def test_cli_dry_replay_early_and_main_refuse(self):
        script = os.path.join(os.path.dirname(__file__), "..",
                              "halt_gate.py")
        for action in ("early_generation", "generation", "booking",
                       "delivery"):
            run = subprocess.run(
                [sys.executable, script, "--action", action,
                 "--record", RECORD,
                 "--now", "2026-12-25T14:50:00+01:00"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 2, action)
            self.assertIn("HALT GATE REFUSED", run.stdout)

    def test_record_names_five_disabled_jobs_prior_enabled(self):
        jobs = load()["disabled_jobs"]
        self.assertEqual([j["id"] for j in jobs], [
            "daily-oracle-prep", "daily-oracle-early-pass",
            "goat-withheld-watcher-evening",
            "goat-withheld-watcher-morning", "daily-oracle-pipeline"])
        self.assertTrue(all(j["prior_enabled"] for j in jobs))
        self.assertTrue(all(j["next_runs_suppressed"] for j in jobs))

    def test_entry_point_inventory_covers_shipping_paths(self):
        flat = [name for names in h.ENTRY_POINTS.values()
                for name in names]
        for required in ("regenerate_board.py", "merge_early.py",
                         "book_slips_api.py", "book_early_slips.py",
                         "book_feeling_lucky.py", "send_telegram.py",
                         "create_whatsapp_jobs.py", "emit_withheld.py"):
            self.assertIn(required, flat)


if __name__ == "__main__":
    unittest.main()
