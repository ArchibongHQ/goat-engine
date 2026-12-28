"""Lane 4637: AI Mode owner efficiency measure.

Queries per consumed task and field must survive takeover and carry,
so the Muse and DeepSeek owner solutions compare on measured spend.
Evidence ingest is not new cloud spend and never inflates the count.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_owner_caller import run_caller
from aimode_owner_pipeline import load_job, mark_consumed, run_owner_stage
from aimode_owner_pipeline import save_job


def tiers():
    return {"tiers": [
        {"tier": "xg_all_fixtures", "entries": [
            {"eventId": "e1", "query": "xg A", "side": "home",
             "field": "xg"},
            {"eventId": "e2", "query": "xg A", "side": "away",
             "field": "xg"}]},
        {"tier": "referee", "entries": [
            {"eventId": "e1", "query": "ref B", "side": None,
             "field": "referee"}]}],
        "excluded_fixtures": []}


def runner(queries):
    return {q: "answer " + q for q in queries}


class EfficiencyMeasureTest(unittest.TestCase):
    def test_unique_queries_counted_once_ratio_after_consumed(self):
        result = run_owner_stage(tiers(), "2026-12-28", "main",
                                 "agent-one", runner, now=1000.0,
                                 pace_seconds=0, batch_size=10)
        self.assertEqual(result["queries_sent"], 2)
        eff = result["census"]["efficiency"]
        self.assertEqual(eff["queries_sent_total"], 2)
        self.assertEqual(eff["batches_total"], 1)
        self.assertEqual(eff["attempts_total"], 3)
        self.assertEqual(eff["consumed_tasks"], 0)
        # No consumed task yet: ratio is unknown, never a fake zero.
        self.assertIsNone(eff["queries_per_consumed_task"])
        self.assertEqual(eff["consumed_per_query"], 0.0)
        self.assertEqual(eff["by_field"]["xg"]["queries_sent"], 1)
        self.assertEqual(eff["by_field"]["referee"]["queries_sent"], 1)
        job = result["job"]
        mark_consumed(job, "agent-one", list(job.tasks), 1001.0)
        eff = job.census()["efficiency"]
        self.assertEqual(eff["consumed_tasks"], 3)
        self.assertAlmostEqual(eff["queries_per_consumed_task"], 2 / 3)
        self.assertAlmostEqual(eff["consumed_per_query"], 1.5)
        self.assertEqual(eff["xg"]["queries_sent"], 1)
        self.assertEqual(eff["xg"]["consumed_tasks"], 2)
        self.assertAlmostEqual(eff["xg"]["queries_per_consumed_task"], 0.5)
        self.assertAlmostEqual(
            eff["by_field"]["referee"]["queries_per_consumed_task"], 1.0)

    def test_counters_persist_and_accumulate_across_calls(self):
        result = run_owner_stage(tiers(), "2026-12-28", "early",
                                 "agent-one", runner, now=1000.0,
                                 pace_seconds=0, batch_size=10)
        # Consumed work survives carry and is never re-asked, so the
        # only new spend in the main pass is the new fixture query.
        mark_consumed(result["job"], "agent-one",
                      list(result["job"].tasks), 1001.0)
        record = save_job(result["job"])
        self.assertEqual(record["efficiency"]["queries_sent_total"], 2)
        job = load_job(record)
        self.assertEqual(job.census()["efficiency"]["queries_sent_total"], 2)
        more = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
            {"eventId": "e3", "query": "xg C", "side": "home",
             "field": "xg"}]}], "excluded_fixtures": []}
        # Lease expired, replacement owner carries early into main and
        # the cumulative spend keeps counting, never resets.
        result = run_owner_stage(more, "2026-12-28", "main",
                                 "agent-two", runner, now=2000.0,
                                 pace_seconds=0, batch_size=10, job=job)
        eff = result["census"]["efficiency"]
        self.assertEqual(eff["queries_sent_total"], 3)
        self.assertEqual(eff["batches_total"], 2)
        self.assertEqual(eff["by_field"]["xg"]["queries_sent"], 2)

    def test_caller_evidence_ingest_is_not_cloud_spend(self):
        run_dir = tempfile.mkdtemp(prefix="lane4637-")
        pack = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
            {"eventId": "e1", "query": "xg A", "side": "home",
             "field": "xg"}]}], "excluded_fixtures": []}
        first = run_caller(run_dir, "2026-12-28", "main", pack,
                           "agent-one", {"xg A": "1.40"}, now=1000.0)
        eff = first["census"]["efficiency"]
        self.assertEqual(eff["queries_sent_total"], 0)
        self.assertEqual(eff["batches_total"], 0)
        self.assertIsNone(eff["queries_per_consumed_task"])
        self.assertIsNone(eff["consumed_per_query"])
        ids = [t["task_id"] for t in
               json.load(open(os.path.join(
                   run_dir, "aimode_owner_job.json")))["tasks"]]
        # Lane 4688 single head: consumed carries accepted and
        # joined proof, a bare consumed record refuses by name.
        second = run_caller(run_dir, "2026-12-28", "main", pack,
                            "agent-one", {}, consumed_ids=ids,
                            accepted_ids=ids, joined_ids=ids,
                            now=1005.0)
        eff = second["census"]["efficiency"]
        self.assertEqual(eff["consumed_tasks"], 1)
        # Consumed with no recorded cloud spend: ratio unknown, the
        # shard-driving agent spend was never recorded in this job.
        self.assertIsNone(eff["queries_per_consumed_task"])
        self.assertEqual(eff["basis"], "recorded_from_this_head")

    def test_note_queries_sent_requires_lease_and_valid_counts(self):
        result = run_owner_stage(tiers(), "2026-12-28", "main",
                                 "agent-one", runner, now=1000.0,
                                 pace_seconds=0, batch_size=10)
        job = result["job"]
        with self.assertRaises(ValueError):
            job.note_queries_sent("agent-two", {"xg": 1}, 1001.0)
        with self.assertRaises(ValueError):
            job.note_queries_sent("agent-one", {"xg": -1}, 1001.0)
        with self.assertRaises(ValueError):
            job.note_queries_sent("agent-one", {"xg": True}, 1001.0)
        self.assertEqual(
            job.census()["efficiency"]["queries_sent_total"], 2)

    def test_older_record_loads_zero_never_backfilled(self):
        result = run_owner_stage(tiers(), "2026-12-28", "main",
                                 "agent-one", runner, now=1000.0,
                                 pace_seconds=0, batch_size=10)
        record = save_job(result["job"])
        record.pop("efficiency", None)
        job = load_job(record)
        eff = job.census()["efficiency"]
        self.assertEqual(eff["queries_sent_total"], 0)
        self.assertEqual(eff["attempts_total"], 3)
        self.assertIsNone(eff["queries_per_consumed_task"])
        record["efficiency"] = {"queries_sent_total": 9,
                                "batches_total": 1,
                                "queries_sent_by_field": {"xg": 1}}
        with self.assertRaises(ValueError):
            load_job(record)


if __name__ == "__main__":
    unittest.main()
