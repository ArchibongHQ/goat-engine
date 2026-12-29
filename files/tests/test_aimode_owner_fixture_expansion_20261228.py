"""Fixture expansion: early to main pack growth keeps gate truth.

Purpose: prove task identity survives reorder and expansion, new
fixtures enter pending and gate analysis, retained and excluded
fixtures are named in the census, never silently dropped.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_acquisition_owner import AcquisitionJob
from aimode_owner_pipeline import expand_job, tasks_from_tiers


def pack(entries, excluded=None):
    return {"date": "2026-12-28",
            "tiers": [{"tier": "xg_all_fixtures",
                       "queries": len(entries), "entries": entries}],
            "excluded_fixtures": excluded or []}


def entry(event, query):
    return {"eventId": event, "query": query, "field": "xg"}


class FixtureExpansionTest(unittest.TestCase):
    def test_reorder_keeps_task_identity(self):
        a = tasks_from_tiers(pack([entry("e1", "q1"), entry("e2", "q2")]))
        b = tasks_from_tiers(pack([entry("e2", "q2"), entry("e1", "q1")]))
        self.assertEqual({t["task_id"] for t in a},
                         {t["task_id"] for t in b})

    def test_expansion_adds_new_preserves_consumed_gates(self):
        job = AcquisitionJob("2026-12-28", "early",
                             tasks_from_tiers(pack([entry("e1", "q1")])))
        job.claim("agent-a", 100)
        tid = next(iter(job.tasks))
        # Lawful route under the lane 4606 state guard: a pending
        # task is claimed into a batch and answered before it can
        # be consumed. Pending straight to consumed is refused.
        job.next_batch("agent-a", 100)
        job.record("agent-a", tid, "answered", 101)
        job.record("agent-a", tid, "consumed", 101)
        report = expand_job(job, pack([entry("e1", "q1"),
                                       entry("e2", "q2")]))
        self.assertEqual(report["added_event_ids"], ["e2"])
        self.assertEqual(job.tasks[tid]["state"], "consumed")
        gate = job.analysis_gate(102)
        self.assertFalse(gate["state"] == "ready")
        self.assertTrue(any("e2" in str(p) for p in gate["pending_task_ids"]))

    def test_retained_absent_task_still_gates(self):
        job = AcquisitionJob("2026-12-28", "early", tasks_from_tiers(
            pack([entry("e1", "q1"), entry("e2", "q2")])))
        report = expand_job(job, pack([entry("e1", "q1")]))
        self.assertEqual(report["retained_event_ids"], ["e2"])
        self.assertFalse(job.analysis_gate(100)["state"] == "ready")

    def test_excluded_fixture_named_unavailable(self):
        job = AcquisitionJob("2026-12-28", "main",
                             tasks_from_tiers(pack([entry("e1", "q1")])))
        report = expand_job(job, pack(
            [entry("e1", "q1")],
            excluded=[{"eventId": "e9", "reason": "kickoff_passed"}]))
        self.assertEqual(report["excluded_event_ids"], ["e9"])
        states = {t["event_id"]: t["state"] for t in job.tasks.values()}
        self.assertEqual(states["e9"], "unavailable_named")
        census = job.census()
        self.assertIn("unavailable_named", str(census))

    def test_duplicate_exact_entry_one_task(self):
        tasks = tasks_from_tiers(pack([entry("e1", "q1"),
                                       entry("e1", "q1")]))
        self.assertEqual(len(tasks), 1)

    def test_malformed_excluded_raises(self):
        job = AcquisitionJob("2026-12-28", "main",
                             tasks_from_tiers(pack([entry("e1", "q1")])))
        bad = pack([entry("e1", "q1")], excluded="e9")
        with self.assertRaises(ValueError):
            expand_job(job, bad)


if __name__ == "__main__":
    unittest.main()
