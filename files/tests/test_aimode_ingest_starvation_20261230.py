"""Regression: AI Mode ingest starvation, 30 Dec 2026 board.

Purpose: the 30 Dec 2026 daily run stuck at 464 answered and 600
pending. The first batch of pending tasks had no gathered evidence,
returned to pending, and was claimed again in every following batch
of the same caller run, so later tasks holding verbatim evidence
were never reached. The validator record then named one of those
later tasks accepted while it still sat pending, ingest raised,
the census was never written, and analysis stayed blocked.

Inputs: a small pack shaped like that run, where the first batch
worth of expected goals tasks has no evidence and a later rate
task holds verbatim evidence plus accepted, joined and consumed
records from the validator and apply path.

Outputs: ingest completes without raising, the evidence task is
answered then accepted, joined and consumed, the no-evidence
tasks stay pending by name with one attempt each in the run, a
repeated run still reaches the evidence task, and an accepted
record with no verbatim evidence anywhere still refuses by name
so no stage is ever claimed without evidence.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_enrichment_owner import CENSUS_NAME  # noqa: E402
from aimode_enrichment_owner import run_enrichment_owner  # noqa: E402
from aimode_owner_caller import run_caller  # noqa: E402
from aimode_owner_pipeline import tasks_from_tiers  # noqa: E402


def pack():
    """Two expected goals tasks first, one rate task after them."""
    return {
        "date": "2026-12-30", "egress": "cloud",
        "generatedAt": "x", "execution": {},
        "excluded_fixtures": [],
        "tiers": [
            {"tier": "xg_all_fixtures", "queries": 2, "entries": [
                {"eventId": "e1", "side": "home", "field": "xg",
                 "query": "xg home one"},
                {"eventId": "e2", "side": "away", "field": "xg",
                 "query": "xg away two"}]},
            {"tier": "rate_fields", "queries": 1, "entries": [
                {"eventId": "e3", "side": "home",
                 "field": "big_chances_for_against",
                 "query": "big chances home three"}]},
        ],
    }


def rate_task_id():
    return [t["task_id"] for t in tasks_from_tiers(pack())
            if t["field"] == "big_chances_for_against"][0]


class IngestStarvationTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="aimode-starvation-")

    def job_tasks(self):
        with open(os.path.join(self.dir, "aimode_owner_job.json"),
                  encoding="utf-8") as handle:
            return {t["task_id"]: t for t in json.load(handle)["tasks"]}

    def test_evidence_task_behind_missing_batch_is_ingested(self):
        rate_id = rate_task_id()
        result = run_caller(
            self.dir, "2026-12-30", "main", pack(), "agent-one",
            {"big chances home three": "verbatim reply"},
            consumed_ids=[rate_id], accepted_ids=[rate_id],
            joined_ids=[rate_id], now=1000.0, batch_size=2)
        tasks = self.job_tasks()
        self.assertEqual(tasks[rate_id]["state"], "consumed")
        self.assertEqual(
            sorted(tasks[rate_id]["milestones"]),
            ["accepted", "answered", "consumed", "joined"])
        pending = [t for t in tasks.values()
                   if t["state"] == "pending"]
        self.assertEqual(len(pending), 2)
        # One attempt per task per caller run, as the caller
        # promises: missing tasks are not reclaimed inside the
        # same run while later evidence waits behind them.
        self.assertEqual([t["attempts"] for t in pending], [1, 1])
        self.assertEqual(result["census"]["by_state"]["pending"], 2)
        self.assertEqual(result["census"]["by_state"]["consumed"], 1)

    def test_repeated_run_advances_instead_of_restarting_batch(self):
        rate_id = rate_task_id()
        for now in (1000.0, 1010.0):
            run_caller(
                self.dir, "2026-12-30", "main", pack(), "agent-one",
                {"big chances home three": "verbatim reply"},
                consumed_ids=[rate_id], accepted_ids=[rate_id],
                joined_ids=[rate_id], now=now, batch_size=2)
        tasks = self.job_tasks()
        self.assertEqual(tasks[rate_id]["state"], "consumed")
        self.assertEqual(tasks[rate_id]["attempts"], 1)

    def test_enrichment_owner_writes_census_with_gaps_named(self):
        # The enrichment owner claims at batch size 50, so the
        # fault shape needs a full first batch with no evidence
        # and the evidence task behind it. Before the fix this
        # raised and the census file was never written, which is
        # what blocked analysis on 30 Dec 2026.
        entries = [{"eventId": "e%d" % index, "side": "home",
                    "field": "xg", "query": "xg %d" % index}
                   for index in range(50)]
        big_pack = {
            "producer": {"board_date": "2026-12-30",
                         "generation": "main", "fixture_count": 51,
                         "total_queries": 51, "task_count": 51},
            "excluded_fixtures": [],
            "tiers": [
                {"tier": "xg_all_fixtures", "queries": 50,
                 "entries": entries},
                {"tier": "rate_fields", "queries": 1, "entries": [
                    {"eventId": "e99", "side": "home",
                     "field": "big_chances_for_against",
                     "query": "big chances home"}]}]}
        rate_id = [t["task_id"] for t in tasks_from_tiers(big_pack)
                   if t["field"] == "big_chances_for_against"][0]
        result = run_enrichment_owner(
            self.dir, "2026-12-30", "main", big_pack, "agent-one",
            evidence={"big chances home": "verbatim reply"},
            now=1000.0, accepted_ids=[rate_id],
            joined_ids=[rate_id], consumed_ids=[rate_id])
        census_path = os.path.join(self.dir, CENSUS_NAME)
        self.assertTrue(os.path.exists(census_path))
        with open(census_path, encoding="utf-8") as handle:
            census = json.load(handle)
        self.assertEqual(census["pending"], 50)
        self.assertEqual(census["answered"], 1)
        self.assertEqual(census["accepted"], 1)
        self.assertEqual(census["joined"], 1)
        self.assertEqual(census["consumed"], 1)
        self.assertEqual(result["census"]["pending"], 50)

    def test_accepted_without_verbatim_evidence_still_refuses(self):
        rate_id = rate_task_id()
        with self.assertRaises(ValueError) as raised:
            run_caller(
                self.dir, "2026-12-30", "main", pack(), "agent-one",
                {}, accepted_ids=[rate_id], now=1000.0, batch_size=2)
        self.assertIn("not answered", str(raised.exception))
        tasks = self.job_tasks()
        self.assertEqual(tasks[rate_id]["state"], "pending")
        self.assertNotIn("accepted", tasks[rate_id]["milestones"])


if __name__ == "__main__":
    unittest.main()
