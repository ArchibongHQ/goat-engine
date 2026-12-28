"""Lane 4593 owner pack shape tests, real builder shape.

build_cloud_query_pack returns a dict with a tiers list inside.
Handed that dict, the owner stage must build every task and the
analysis gate must wait. An empty job is ready only when the pack
proves empty. Malformed shape raises, never a silent ready gate.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_owner_pipeline as stage


def real_pack():
    """Shape copied from build_cloud_query_pack and _pack_entry."""
    return {
        "date": "2026-12-28",
        "egress": "cloud",
        "generatedAt": "2026-12-28T04:00:00Z",
        "execution": {"query_cap": None, "queue_sized_from_gaps": True},
        "tiers": [
            {"tier": "stats_gap_thin", "fixtures": 1, "queries": 1,
             "deferred": 0, "entries": [
                 {"rank": 1, "tier": "stats_gap_thin",
                  "eventId": "sr:match:1", "home": "Home FC",
                  "away": "Away FC", "league": "League",
                  "query": "stats home query", "side": "home",
                  "team": "Home FC"}]},
            {"tier": "xg_all_fixtures", "teams": 2, "gap": 2,
             "queries": 2, "deferred": 0, "entries": [
                 {"rank": 1, "tier": "xg_all_fixtures",
                  "eventId": "sr:match:1", "query": "xg home query",
                  "side": "home", "team": "Home FC"},
                 {"rank": 2, "tier": "xg_all_fixtures",
                  "eventId": "sr:match:1", "query": "xg away query",
                  "side": "away", "team": "Away FC"}]},
            {"tier": "rate_fields", "fixtures": 1, "queries": 1,
             "deferred": 0, "entries": [
                 {"rank": 1, "tier": "rate_fields",
                  "eventId": "sr:match:1", "query": "corners query",
                  "side": "home", "team": "Home FC",
                  "field": "corners_for"}]},
        ],
        "excluded_fixtures": [],
    }


class PackShapeTest(unittest.TestCase):
    def test_real_dict_pack_builds_every_task_gate_waits(self):
        seen = []

        def runner(queries):
            seen.extend(queries)
            return {q: "raw " + q for q in queries}

        result = stage.run_owner_stage(
            real_pack(), "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0)
        self.assertEqual(result["census"]["total"], 4)
        self.assertEqual(result["census"]["xg"]["total"], 2)
        self.assertEqual(
            result["census"]["by_field"]["corners_for"]["total"], 1)
        self.assertEqual(seen[:2], ["xg home query", "xg away query"])
        self.assertEqual(result["gate"]["state"], "wait")
        self.assertEqual(len(result["gate"]["pending_task_ids"]), 4)

    def test_malformed_pack_never_ready(self):
        def runner(queries):
            return {q: "raw" for q in queries}

        for bad in (None, {}, {"tiers": None}, {"tiers": {}},
                    {"date": "2026-12-28"}, "tiers", 42):
            with self.assertRaises(ValueError, msg=repr(bad)):
                stage.run_owner_stage(
                    bad, "2026-12-28", "gen-1", "agent-a", runner,
                    now=1000.0, pace_seconds=0)

    def test_tier_count_mismatch_and_bad_entry_raise(self):
        pack = real_pack()
        pack["tiers"][0]["queries"] = 5
        with self.assertRaises(ValueError):
            stage.tasks_from_tiers(pack)

        pack = real_pack()
        del pack["tiers"][1]["entries"][0]["query"]
        with self.assertRaises(ValueError):
            stage.tasks_from_tiers(pack)

        pack = real_pack()
        del pack["tiers"][1]["entries"][0]["eventId"]
        with self.assertRaises(ValueError):
            stage.tasks_from_tiers(pack)

    def test_proven_empty_pack_ready(self):
        def runner(queries):
            raise AssertionError("no shard should run")

        pack = real_pack()
        for tier in pack["tiers"]:
            tier["entries"] = []
            tier["queries"] = 0
        result = stage.run_owner_stage(
            pack, "2026-12-28", "gen-1", "agent-a", runner,
            now=1000.0, pace_seconds=0)
        self.assertEqual(result["census"]["total"], 0)
        self.assertEqual(result["gate"]["state"], "ready")
        self.assertEqual(result["gate"]["pending_task_ids"], [])

    def test_bare_tiers_list_still_works(self):
        tasks = stage.tasks_from_tiers(real_pack()["tiers"])
        self.assertEqual(len(tasks), 4)
        self.assertEqual(stage.tasks_from_tiers([]), [])


if __name__ == "__main__":
    unittest.main()
