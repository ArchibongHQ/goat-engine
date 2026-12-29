"""Endpoint census cron wiring guards (29 Dec 2026 prep).

The census caller and the re-attach stage exist and are in the
synced manifest, but no saved job body ran them, so consumption
could stay silent zero in production. These tests pin the repo
pipeline body carrying both steps in lawful order (re-attach
before analysis, census on the promoted finals before slips,
report or booking) and the saved-cron sync refusing a repo body
that drops or reorders either step. Branch preparation only:
applying the body through the sync gates is the serial slot.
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
        order = ("ENDPOINT RE-ATTACH STEP", "BATCH SPLIT STEP",
                 "ARBITER PRODUCER STEP", "ENDPOINT CENSUS STEP",
                 "VALIDATION GATE")
        positions = [body.index(marker) for marker in order]
        self.assertEqual(positions, sorted(positions))

    def test_census_binds_generation_from_independent_record(self):
        body = repo_body()
        self.assertIn("endpoint_census_caller.py", body)
        self.assertIn("--generation-id", body)
        self.assertIn("aimode_enrichment_census.json", body)
        self.assertIn("never copied out of verdicts.json", body)

    def test_census_refusal_withholds_before_booking(self):
        body = repo_body()
        census = body.index("ENDPOINT CENSUS STEP")
        section = body[census:body.index("VALIDATION GATE")]
        self.assertIn("Exit 2", section)
        self.assertIn("WITHHELD", section)
        self.assertIn("never book", section)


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

    def test_dropping_reattach_step_is_refused_by_name(self):
        body = repo_body()
        dropped = body.replace("endpoint_reattach.py", "reattach.py")
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, dropped, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")
        self.assertIn("endpoint_reattach",
                      row["missing_required_steps"])

    def test_census_before_arbiter_is_an_order_error(self):
        body = ("ENDPOINT RE-ATTACH STEP endpoint_reattach.py\n"
                "BATCH SPLIT STEP main_split_batches.py\n"
                "merge_main.py\n"
                "ENDPOINT CENSUS STEP endpoint_census_caller.py "
                "--generation-id <generation>\n"
                "ARBITER PRODUCER STEP arbiter_producer.py\n"
                "VALIDATION GATE validate_board.py\n"
                "suite_gate.py --suite-gate\n"
                "book_slips_api.py --book\n"
                "Telegram WhatsApp Feeling Lucky WhatsApp-only\n")
        errors = sync_saved_crons.required_step_order_errors(
            MAIN_NAME, body)
        self.assertIn(
            "ARBITER PRODUCER STEP after ENDPOINT CENSUS STEP",
            errors)
        with tempfile.TemporaryDirectory() as td:
            row = self._plan(td, body, body)
        self.assertEqual(row["action"],
                         "refuse-required-step-regression")


if __name__ == "__main__":
    unittest.main()
