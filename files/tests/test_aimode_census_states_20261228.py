"""Lane 4627: census funnel states accepted, joined, affected.

Answered is not consumed, and consumed must not invent accepted or
joined. The funnel counts milestones actually recorded, per field,
and affected only ever follows consumed.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_acquisition_owner import AcquisitionJob
from aimode_owner_caller import run_caller
from aimode_owner_pipeline import load_job, save_job


def make_job():
    job = AcquisitionJob("2026-12-28", "gen1", [
        {"task_id": "t1", "event_id": "e1", "field": "xg",
         "side": "home", "query": "xg home?"},
        {"task_id": "t2", "event_id": "e1", "field": "referee",
         "side": None, "query": "referee?"},
    ], batch_size=10, pace_seconds=0, lease_seconds=300)
    job.claim("agent-a", 1000.0)
    job.next_batch("agent-a", 1000.0)
    return job


class CensusStatesTest(unittest.TestCase):
    def test_funnel_counts_recorded_stages_per_field(self):
        job = make_job()
        job.record("agent-a", "t1", "answered", 1001.0)
        job.record("agent-a", "t1", "accepted", 1002.0)
        job.record("agent-a", "t1", "joined", 1003.0)
        job.record("agent-a", "t1", "consumed", 1004.0)
        job.note_milestone("agent-a", "t1", "reader_consumed", 1004.5, verified=True)
        job.note_milestone("agent-a", "t1", "affected", 1005.0)
        census = job.census()
        self.assertEqual(census["funnel"], {
            "answered": 1, "accepted": 1, "joined": 1,
            "consumed": 1, "reader_consumed": 1, "affected": 1})
        self.assertEqual(census["xg"]["funnel"]["affected"], 1)
        self.assertEqual(census["by_field"]["referee"]["funnel"], {
            "answered": 0, "accepted": 0, "joined": 0,
            "consumed": 0, "reader_consumed": 0, "affected": 0})
        self.assertEqual(census["by_state"]["consumed"], 1)

    def test_direct_consumed_invents_no_accepted_or_joined(self):
        job = make_job()
        job.record("agent-a", "t1", "answered", 1001.0)
        job.record("agent-a", "t1", "consumed", 1002.0)
        funnel = job.census()["funnel"]
        self.assertEqual(funnel["accepted"], 0)
        self.assertEqual(funnel["joined"], 0)
        # Validator record can backfill truthfully afterwards.
        job.note_milestone("agent-a", "t1", "accepted", 1003.0)
        self.assertEqual(job.census()["funnel"]["accepted"], 1)

    def test_affected_requires_consumed_and_is_idempotent(self):
        job = make_job()
        job.record("agent-a", "t1", "answered", 1001.0)
        with self.assertRaises(ValueError):
            job.note_milestone("agent-a", "t1", "affected", 1002.0)
        job.record("agent-a", "t1", "consumed", 1003.0)
        with self.assertRaises(ValueError):
            job.note_milestone("agent-a", "t1", "affected", 1003.5)
        job.note_milestone("agent-a", "t1", "reader_consumed", 1003.6, verified=True)
        job.note_milestone("agent-a", "t1", "affected", 1004.0)
        job.note_milestone("agent-a", "t1", "affected", 1005.0)
        self.assertEqual(job.census()["funnel"]["affected"], 1)
        with self.assertRaises(ValueError):
            job.note_milestone("agent-a", "nope", "affected", 1006.0)
        with self.assertRaises(ValueError):
            job.note_milestone("agent-a", "t1", "bogus", 1006.0)

    def test_milestones_survive_save_load(self):
        job = make_job()
        job.record("agent-a", "t1", "answered", 1001.0)
        job.record("agent-a", "t1", "accepted", 1002.0)
        restored = load_job(save_job(job))
        self.assertEqual(restored.census()["funnel"]["accepted"], 1)
        self.assertEqual(restored.tasks["t1"]["milestones"],
                         ["answered", "accepted"])

    def test_caller_records_stages_and_gate_waits(self):
        pack = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
            {"eventId": "e1", "field": "xg", "side": "home",
             "query": "xg home?"}]}]}
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_caller(
                run_dir, "2026-12-28", "gen1", pack, "agent-a",
                {"xg home?": "1.20"}, now=1000.0)
            task_id = result["gate"]["pending_task_ids"][0]
            result = run_caller(
                run_dir, "2026-12-28", "gen1", pack, "agent-a", {},
                accepted_ids=[task_id], joined_ids=[task_id],
                consumed_ids=[task_id], affected_ids=[task_id],
                reader_ids=[task_id],
                verdicts=[{"eventId": "e1", "generation_id": "gen1",
                           "xg_kind": "proxy",
                           "xg_home_source": "google_ai",
                           "xg_w_home": 0.5}],
                now=1010.0)
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(result["census"]["funnel"], {
                "answered": 1, "accepted": 1, "joined": 1,
                "consumed": 1, "reader_consumed": 1,
                "affected": 1})

    def test_caller_unknown_stage_id_marks_nothing(self):
        pack = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
            {"eventId": "e1", "field": "xg", "side": "home",
             "query": "xg home?"}]}]}
        with tempfile.TemporaryDirectory() as run_dir:
            run_caller(run_dir, "2026-12-28", "gen1", pack, "agent-a",
                       {"xg home?": "1.20"}, now=1000.0)
            with self.assertRaises(ValueError):
                run_caller(run_dir, "2026-12-28", "gen1", pack,
                           "agent-a", {}, accepted_ids=["bogus"],
                           now=1010.0)


if __name__ == "__main__":
    unittest.main()
