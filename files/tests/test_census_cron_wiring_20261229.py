"""Endpoint census cron wiring guards (29 Dec 2026 prep).

The census caller and the re-attach stage exist and are in the
synced manifest, but no saved job body ran them, so consumption
could stay silent zero in production. These tests pin the repo
pipeline body carrying the steps in lawful order (re-attach
and its enrichment refresh before slim, preflight, split and
analysis, the unavailable-reasons producer after re-attach and
immediately after Arbiter promotion, census immediately after
the producer on the promoted finals and before self-check,
slips, report or booking) and the saved-cron sync refusing a
repo body that drops or reorders any of those steps. Branch
preparation only: applying the body through the sync gates is
the serial slot.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import sync_saved_crons  # noqa: E402

MAIN_NAME = "daily-oracle-pipeline__daily@01:00:00.md"


def repo_body():
    path = os.path.join(REPO, "crons", "daily", MAIN_NAME)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def cron_text(body):
    return ("---\nid: daily-oracle-pipeline\ntitle: Pipeline\n"
            "enabled: true\nschedule:\n  kind: daily\n"
            "  timezone: Africa/Lagos\n  time: 01:00:00\n"
            "delivery:\n  - chat_id: saved-chat\n---\n%s" % body)


class RepoBodyCarriesSteps(unittest.TestCase):
    def test_both_steps_present_and_in_lawful_order(self):
        body = repo_body()
        self.assertEqual(
            sync_saved_crons.missing_required_steps(MAIN_NAME, body),
            [])
        self.assertEqual(
            sync_saved_crons.required_step_order_errors(
                MAIN_NAME, body), [])
        order = ("ENDPOINT RE-ATTACH STEP", "ENRICHMENT REFRESH",
                 "BATCH SPLIT STEP", "ARBITER PRODUCER STEP",
                 "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP",
                 "ENDPOINT CENSUS STEP", "ENGINE SELF-CHECK",
                 "VALIDATION GATE")
        positions = [body.index(marker) for marker in order]
        self.assertEqual(positions, sorted(positions))

    def test_corrected_gate_wording_and_no_chat_id_contamination(self):
        body = repo_body()
        self.assertIn("CORRECTED GATE", body)
        self.assertIn(
            "enrichment must run for every acquired fixture", body)
        self.assertIn(
            "analysis proceeds with whatever data was acquired",
            body)
        self.assertIn(
            "Not publicly available at weight zero", body)
        self.assertIn("named gaps, not blockers", body)
        self.assertIn("Never claim pending zero or consumed", body)
        self.assertNotIn("HARD GATE", body)
        self.assertNotIn("No degraded proceed", body)
        self.assertFalse(
            sync_saved_crons.chat_id_contamination(
                MAIN_NAME, body))

    def test_reader_path_order_in_item4_and_pinned_steps(self):
        body = repo_body()
        item4 = body[body.index("4. Pipeline in order"):
                     body.index("5. ETA LOG")]
        sequence = ("endpoint re-attach step below including its "
                    "enrichment refresh of enrichment_v2.json",
                    "enrichment owner gate-only check",
                    "slim events to events_story.json",
                    "preflight-story check",
                    "batch split step below",
                    "analysis through the six batch drivers")
        positions = [item4.index(marker) for marker in sequence]
        self.assertEqual(positions, sorted(positions))
        pinned = body[body.index("\nPINNED PIPELINE STEPS"):
                      body.index("ENGINE SELF-CHECK")]
        sequence = ("ENRICHMENT OWNER SEQUENCE",
                    "ENDPOINT RE-ATTACH STEP",
                    "enrichment refresh syncs "
                    "restored_endpoint_context and "
                    "restored_decision_signal into "
                    "enrichment_v2.json",
                    "gate-only owner check",
                    "slim_events.py to events_story.json",
                    "preflight-story check",
                    "BATCH SPLIT STEP",
                    "six analysis batch drivers")
        positions = [pinned.index(marker) for marker in sequence]
        self.assertEqual(positions, sorted(positions))
        self.assertIn(
            "re-attach, enrichment refresh, gate-only check, "
            "slim, preflight-story, batch split, drivers, is "
            "the only lawful order", pinned)
        self.assertIn(
            "producer rewrite after the re-attach step forces "
            "the whole sequence again", pinned)

    def test_refresh_is_not_separable_from_reattach(self):
        body = repo_body()
        section = body[body.index("ENDPOINT RE-ATTACH STEP"):
                       body.index("\nBATCH SPLIT STEP")]
        self.assertIn("ENRICHMENT REFRESH, same command, same "
                      "step, never separable", section)
        self.assertIn("restored_endpoint_context and "
                      "restored_decision_signal", section)
        self.assertIn("enrichment_v2.json entry by eventId",
                      section)
        self.assertIn("enrichment_refresh fixtures_synced",
                      section)
        self.assertIn("never start the drivers on pre-re-attach "
                      "events or a pre-refresh enrichment packet",
                      section)
        self.assertIn("run this step again, then the gate-only "
                      "check, slim, preflight-story check, split "
                      "and drivers again", section)

    def test_census_binds_generation_from_independent_record(self):
        body = repo_body()
        self.assertIn("endpoint_census_caller.py", body)
        self.assertIn("--generation-id", body)
        self.assertIn("aimode_enrichment_census.json", body)
        self.assertIn("never copied out of verdicts.json", body)

    def test_census_refusal_withholds_before_booking(self):
        body = repo_body()
        census = body.index("ENDPOINT CENSUS STEP")
        section = body[census:body.index("ENGINE SELF-CHECK")]
        self.assertIn("Exit 2", section)
        self.assertIn("WITHHELD", section)
        self.assertIn("never book", section)


    def test_reasons_producer_immediately_before_census(self):
        body = repo_body()
        item4 = body[body.index("4. Pipeline in order"):
                     body.index("5. ETA LOG")]
        sequence = ("endpoint re-attach step below",
                    "Arbiter producer step below",
                    "endpoint unavailable-reasons producer step "
                    "below immediately after promotion",
                    "endpoint census step below immediately after "
                    "the unavailable-reasons producer")
        positions = [item4.index(marker) for marker in sequence]
        self.assertEqual(positions, sorted(positions))
        start = body.index(
            "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP")
        section = body[start:body.index("ENDPOINT CENSUS STEP")]
        self.assertIn("after the ENDPOINT RE-ATTACH STEP above",
                      section)
        self.assertIn("immediately before the endpoint census "
                      "step below", section)
        self.assertIn("endpoint_unavailable_reasons.py "
                      "<run folder>", section)
        self.assertIn("endpoint_unavailable_reasons.json", section)
        self.assertIn("endpoint_unavailable_reasons_report.json",
                      section)
        self.assertIn("never inventing a reason", section)
        self.assertIn("Exit 2", section)
        self.assertIn("WITHHELD", section)
        self.assertIn("never run the census on a stale or "
                      "hand-written reasons file", section)
        self.assertIn("never book", section)
        self.assertLess(body.index("ARBITER PRODUCER STEP"), start)


class SyncRefusesDroppedSteps(unittest.TestCase):
    def _plan(self, td, repo_text, saved_text):
        repo = os.path.join(td, "repo")
        saved = os.path.join(td, "saved")
        for root, text in ((repo, repo_text), (saved, saved_text)):
            path = os.path.join(root, "daily", MAIN_NAME)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(cron_text(text))
        return sync_saved_crons.plan_sync(repo, saved)[0]

    def test_dropping_census_step_is_refused_by_name(self):
        body = repo_body()
        dropped = body.replace("ENDPOINT CENSUS STEP", "CENSUS")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, dropped, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")
        self.assertIn("endpoint_census",
                      row["missing_required_steps"])

    def test_dropping_corrected_gate_is_refused_by_name(self):
        body = repo_body()
        dropped = body.replace("CORRECTED GATE", "GATE")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, dropped, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")
        self.assertIn("aimode_corrected_gate",
                      row["missing_required_steps"])

    def test_chat_id_contamination_is_refused(self):
        body = repo_body()
        contaminated = body + (
            "\ndelivery chat_id: "
            "123e4567-e89b-12d3-a456-426614174000\n")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, contaminated, body)
        self.assertEqual(
            row["action"], "refuse-chat-id-contamination-repo")
        self.assertTrue(row["repo_chat_id_contamination"])

    def test_dropping_reattach_step_is_refused_by_name(self):
        body = repo_body()
        dropped = body.replace("endpoint_reattach.py", "reattach.py")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, dropped, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")
        self.assertIn("endpoint_reattach",
                      row["missing_required_steps"])

    def test_dropping_refresh_is_refused_by_name(self):
        body = repo_body()
        dropped = body.replace("ENRICHMENT REFRESH", "REFRESH")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, dropped, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")
        self.assertIn("enrichment_refresh",
                      row["missing_required_steps"])

    def test_census_before_arbiter_is_an_order_error(self):
        body = ("ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
                "ENRICHMENT REFRESH enrichment_v2.json "
                "restored_endpoint_context "
                "restored_decision_signal\n"
                "slim_events.py events_story.json preflight-story\n"
                "BATCH SPLIT STEP main_split_batches.py\n"
                "merge_main.py\n"
                "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP "
                "endpoint_unavailable_reasons.py "
                "endpoint_unavailable_reasons.json\n"
                "ENDPOINT CENSUS STEP endpoint_census_caller.py "
                "--generation-id <generation>\n"
                "ARBITER PRODUCER STEP arbiter_producer.py\n"
                "ENGINE SELF-CHECK engine_selfcheck.py\n"
                "VALIDATION GATE validate_board.py\n"
                "suite_gate.py --suite-gate\n"
                "book_slips_api.py --book\n"
                "Telegram WhatsApp Feeling Lucky WhatsApp-only\n")
        errors = sync_saved_crons.required_step_order_errors(
            MAIN_NAME, body)
        self.assertIn(
            "ARBITER PRODUCER STEP after ENDPOINT "
            "UNAVAILABLE-REASONS PRODUCER STEP",
            errors)
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, body, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")


    def test_refresh_before_reattach_is_an_order_error(self):
        body = ("ENRICHMENT REFRESH enrichment_v2.json "
                "restored_endpoint_context "
                "restored_decision_signal\n"
                "ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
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
                "book_slips_api.py --book\n"
                "Telegram WhatsApp Feeling Lucky WhatsApp-only\n")
        errors = sync_saved_crons.required_step_order_errors(
            MAIN_NAME, body)
        self.assertIn(
            "ENDPOINT RE-ATTACH STEP after ENRICHMENT REFRESH",
            errors)
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, body, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")

    def test_selfcheck_before_census_is_an_order_error(self):
        body = ("ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
                "ENRICHMENT REFRESH enrichment_v2.json "
                "restored_endpoint_context "
                "restored_decision_signal\n"
                "slim_events.py events_story.json preflight-story\n"
                "BATCH SPLIT STEP main_split_batches.py\n"
                "merge_main.py\n"
                "ARBITER PRODUCER STEP arbiter_producer.py\n"
                "ENGINE SELF-CHECK engine_selfcheck.py\n"
                "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP "
                "endpoint_unavailable_reasons.py "
                "endpoint_unavailable_reasons.json\n"
                "ENDPOINT CENSUS STEP endpoint_census_caller.py "
                "--generation-id <generation>\n"
                "VALIDATION GATE validate_board.py\n"
                "suite_gate.py --suite-gate\n"
                "book_slips_api.py --book\n"
                "Telegram WhatsApp Feeling Lucky WhatsApp-only\n")
        errors = sync_saved_crons.required_step_order_errors(
            MAIN_NAME, body)
        self.assertIn(
            "ENDPOINT CENSUS STEP after ENGINE SELF-CHECK",
            errors)
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, body, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")


    def test_dropping_reasons_producer_is_refused_by_name(self):
        body = repo_body()
        dropped = body.replace("endpoint_unavailable_reasons.py",
                               "reasons.py")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, dropped, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")
        self.assertIn("endpoint_unavailable_reasons",
                      row["missing_required_steps"])

    def test_reasons_producer_after_census_is_an_order_error(self):
        body = ("ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
                "ENRICHMENT REFRESH enrichment_v2.json "
                "restored_endpoint_context "
                "restored_decision_signal\n"
                "slim_events.py events_story.json preflight-story\n"
                "BATCH SPLIT STEP main_split_batches.py\n"
                "merge_main.py\n"
                "ARBITER PRODUCER STEP arbiter_producer.py\n"
                "ENDPOINT CENSUS STEP endpoint_census_caller.py "
                "--generation-id <generation>\n"
                "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP "
                "endpoint_unavailable_reasons.py "
                "endpoint_unavailable_reasons.json\n"
                "ENGINE SELF-CHECK engine_selfcheck.py\n"
                "VALIDATION GATE validate_board.py\n"
                "suite_gate.py --suite-gate\n"
                "book_slips_api.py --book\n"
                "Telegram WhatsApp Feeling Lucky WhatsApp-only\n")
        errors = sync_saved_crons.required_step_order_errors(
            MAIN_NAME, body)
        self.assertIn(
            "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP after "
            "ENDPOINT CENSUS STEP", errors)
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, body, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")

    def test_reasons_producer_before_arbiter_is_an_order_error(self):
        body = ("ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
                "ENRICHMENT REFRESH enrichment_v2.json "
                "restored_endpoint_context "
                "restored_decision_signal\n"
                "slim_events.py events_story.json preflight-story\n"
                "BATCH SPLIT STEP main_split_batches.py\n"
                "merge_main.py\n"
                "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP "
                "endpoint_unavailable_reasons.py "
                "endpoint_unavailable_reasons.json\n"
                "ARBITER PRODUCER STEP arbiter_producer.py\n"
                "ENDPOINT CENSUS STEP endpoint_census_caller.py "
                "--generation-id <generation>\n"
                "ENGINE SELF-CHECK engine_selfcheck.py\n"
                "VALIDATION GATE validate_board.py\n"
                "suite_gate.py --suite-gate\n"
                "book_slips_api.py --book\n"
                "Telegram WhatsApp Feeling Lucky WhatsApp-only\n")
        errors = sync_saved_crons.required_step_order_errors(
            MAIN_NAME, body)
        self.assertIn(
            "ARBITER PRODUCER STEP after "
            "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP", errors)
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, body, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")


if __name__ == "__main__":
    unittest.main()
