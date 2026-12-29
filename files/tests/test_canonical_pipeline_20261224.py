"""Canonical pipeline drift guards (24 Dec 2026).

The board was built by three trees and a saved cron body ahead
of the repo body. These tests pin the permanent guards: cron
step regression refusal with readback, saved-only drift
visibility, and watchdog reporting that names final checklist
and stale proof. Exact-head suite binding is prepared on its
own branch and is not duplicated here.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import pipeline_watchdog as watchdog  # noqa: E402
import send_telegram  # noqa: E402
import sync_saved_crons  # noqa: E402

NOW = datetime(2026, 12, 24, 6, 25, tzinfo=timezone.utc)


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def cron_text(body, enabled="true", name="daily-oracle-pipeline"):
    return ("---\nid: %s\ntitle: Pipeline\nenabled: %s\n"
            "schedule:\n  kind: daily\n  timezone: Africa/Lagos\n"
            "  time: 01:00:00\ndelivery:\n  - chat_id: saved-chat\n"
            "---\n%s" % (name, enabled, body))


FULL_BODY = (
    "CORRECTED GATE enrichment must run for every acquired "
    "fixture, analysis proceeds with whatever data was acquired, "
    "Not publicly available at weight zero, named gaps, not "
    "blockers, Never claim pending zero or consumed\n"
    "ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
    "ENRICHMENT REFRESH enrichment_v2.json "
    "restored_endpoint_context restored_decision_signal\n"
    "slim_events.py events_story.json preflight-story\n"
    "BATCH SPLIT STEP main_split_batches.py\n"
    "merge_main.py\n"
    "ARBITER PRODUCER STEP arbiter_producer.py\n"
    "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP "
    "endpoint_unavailable_reasons.py "
    "endpoint_unavailable_reasons.json\n"
    "ENDPOINT CENSUS STEP endpoint_census_caller.py "
    "--generation-id <generation>\n"
    "ENGINE SELF-CHECK engine_selfcheck.py\n"
    "VALIDATION GATE validate_board.py\n"
    "suite_gate.py --suite-gate\n"
    "booking book_slips_api.py --run-dir <run folder> --book\n"
    "Delivery Telegram WhatsApp Feeling Lucky last, WhatsApp-only\n")


class SavedCronSync(unittest.TestCase):
    def _trees(self, td, repo_body, saved_body):
        repo = os.path.join(td, "repo")
        saved = os.path.join(td, "saved")
        name = "daily-oracle-pipeline__daily@01:00:00.md"
        # Enabled states must match: a differing pair now refuses
        # as refuse-enabled-mismatch instead of syncing the body
        # over a hidden live enabled state.
        for root, body, enabled in ((repo, repo_body, "true"),
                                    (saved, saved_body, "true")):
            path = os.path.join(root, "daily", name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(cron_text(body, enabled=enabled))
        return repo, saved, name

    def test_repo_body_dropping_batch_split_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _name = self._trees(
                td, FULL_BODY.replace("BATCH SPLIT STEP "
                                      "main_split_batches.py\n", ""),
                FULL_BODY)
            plan = sync_saved_crons.plan_sync(repo, saved)
            self.assertEqual(plan[0]["action"],
                             "refuse-required-step-regression")
            self.assertIn("batch_split",
                          plan[0]["missing_required_steps"])

    def test_apply_preserves_saved_frontmatter_and_reads_back(self):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, name = self._trees(
                td, FULL_BODY + "new wording\n", FULL_BODY)
            plan = sync_saved_crons.plan_sync(repo, saved)
            self.assertEqual(plan[0]["action"], "update")
            applied = sync_saved_crons.apply_sync(plan)
            self.assertEqual(applied, [name])
            with open(os.path.join(saved, "daily", name),
                      encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("enabled: true", text)
            self.assertIn("chat_id: saved-chat", text)
            self.assertIn("new wording", text)
            self.assertEqual(plan[0]["readback_body_sha256"],
                             plan[0]["repo_body_sha256"])
            self.assertTrue(plan[0]["readback_frontmatter_preserved"])

    def test_saved_only_cron_is_named_drift(self):
        with tempfile.TemporaryDirectory() as td:
            repo, saved, _name = self._trees(td, FULL_BODY, FULL_BODY)
            extra = os.path.join(
                saved, "daily", "saved-only__daily@02:00:00.md")
            with open(extra, "w", encoding="utf-8") as fh:
                fh.write(cron_text("saved only\n", name="saved-only"))
            plan = sync_saved_crons.plan_sync(repo, saved)
            rows = [r for r in plan if r["name"].startswith("saved-only")]
            self.assertEqual(rows[0]["action"], "refuse-saved-only")

    def test_repo_main_body_carries_batch_split_before_arbiter(self):
        path = os.path.join(
            REPO, "crons", "daily",
            "daily-oracle-pipeline__daily@01:00:00.md")
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
        self.assertLess(body.index("BATCH SPLIT STEP"),
                        body.index("ARBITER PRODUCER STEP"))
        self.assertEqual(
            sync_saved_crons.missing_required_steps(
                "daily-oracle-pipeline", body), [])


class WatchdogCanonical(unittest.TestCase):
    def test_withheld_record_names_final_checklist_and_stale_proof(self):
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-24")
            os.makedirs(run)
            write_json(os.path.join(run, "withheld_2026-12-24.json"),
                       {"status": "withheld"})
            write_json(os.path.join(run, "codes.json"), {
                "date": "2026-12-24",
                "generated_at_utc": "2026-12-24T05:20:00+00:00",
                "codes": {"Steady 5": "ABC123"}})
            write_json(os.path.join(run, "checklist.json"), {
                "generated_at_utc": "2026-12-24T05:18:00+00:00",
                "final_gate": {"final": True, "blocked": True},
                "items": [{"id": "book-verify", "status": "FAIL",
                           "blocking": True}]})
            checks, identity = watchdog.semantic_checks_for(
                run, "2026-12-24")
            self.assertEqual(identity, "withheld")
            by_name = {c["name"]: c for c in checks}
            self.assertEqual(
                by_name["checklist_not_blocked"]["result"], "fail")
            self.assertIn("book-verify",
                          by_name["checklist_not_blocked"]["detail"])
            self.assertEqual(
                by_name["checklist_current"]["result"], "fail")
            self.assertIn("stale", by_name["checklist_current"]["detail"])
            self.assertIn("suite_gate", by_name)

    def test_watchdog_alert_exact_exemption_is_narrow(self):
        self.assertTrue(send_telegram.is_exact_watchdog_alert(
            "watchdog_alert", "watchdog_alert_text.txt"))
        self.assertFalse(send_telegram.is_exact_watchdog_alert(
            "watchdog_alert", "codes_text.txt"))
        self.assertFalse(send_telegram.is_exact_watchdog_alert(
            "codes_text", "watchdog_alert_text.txt"))


if __name__ == "__main__":
    unittest.main()
