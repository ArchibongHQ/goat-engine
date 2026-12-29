"""Lane 4570: cloud shard dispatch, expected goals first, verbatim."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aimode_cloud_dispatch import ShardBlocked, dispatch_cloud_shards


def pack():
    return [
        {"tier": "rate_fields", "entries": [{"query": "rate q"}]},
        {"tier": "stats_gap_thin", "entries": [{"query": "stats q"}]},
        {"tier": "xg_all_fixtures",
         "entries": [{"query": "xg q1"}, {"query": "xg q2"}]},
        {"tier": "referee_injuries_shared",
         "entries": [{"query": "ref q"}]},
    ]


class DispatchTest(unittest.TestCase):
    def test_expected_goals_first_verbatim(self):
        seen = []

        def runner(queries):
            seen.extend(queries)
            return {q: " raw answer for " + q + " " for q in queries}

        out = dispatch_cloud_shards(pack(), runner, shard_size=2)
        self.assertEqual(seen[:2], ["xg q1", "xg q2"])
        self.assertEqual(out["answers"]["xg q1"],
                         " raw answer for xg q1 ")
        self.assertEqual(out["answered"], 5)
        self.assertEqual(out["tiers"]["xg_all_fixtures"]["answered"], 2)

    def test_blocked_shard_stops_later_shards_run(self):
        calls = []

        def runner(queries):
            calls.append(list(queries))
            if len(calls) == 1:
                raise ShardBlocked("captcha")
            return {q: "ok " + q for q in queries}

        out = dispatch_cloud_shards(pack(), runner, shard_size=2)
        self.assertEqual(out["blocked_shards"], 1)
        self.assertEqual(out["pending_queries"], ["xg q1", "xg q2"])
        self.assertEqual(out["answered"], 3)

    def test_block_answer_never_enters_map(self):
        def runner(queries):
            return {q: "captcha unusual traffic" for q in queries}

        out = dispatch_cloud_shards(pack(), runner, shard_size=8)
        self.assertEqual(out["answers"], {})
        self.assertEqual(out["blocked_shards"], 1)

    def test_unknown_query_refused_drop_named(self):
        def runner(queries):
            return {"never asked": "text", queries[0]: "ok"}

        out = dispatch_cloud_shards(pack(), runner, shard_size=8)
        self.assertEqual(out["refused_unknown_queries"], ["never asked"])
        self.assertNotIn("never asked", out["answers"])
        self.assertEqual(len(out["pending_queries"]), 4)

    def test_empty_pack(self):
        out = dispatch_cloud_shards([], lambda q: {})
        self.assertEqual(out["queued"], 0)
        self.assertEqual(out["answers"], {})


if __name__ == "__main__":
    unittest.main()
