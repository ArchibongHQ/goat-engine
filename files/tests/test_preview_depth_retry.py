"""Preview depth and retry (18 Dec 2026, checklist line 46).

The shipped board recorded 158/158 counts, max 5 sources, 0/158 at
10 sources, retry owed on 49 fixtures. Cause: one query per fixture
at limit 10, vetted by domain with odds pages excluded, can almost
never yield 10 vetted previews, and the retry queue had no consumer.
The pass now deepens owed fixtures with distinct query variants
until 10 vetted sources or the variants run out, and the retry
queue lists only fixtures still owed treatment. No network.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import preview_search as ps


def fixtures(n):
    return [{"eventId": "sr:match:%d" % i,
             "query": "Team %d vs Team %d preview" % (i, i + 100),
             "combined_score": float(i)} for i in range(n)]


def five_per_query(q, limit):
    # Each distinct query surfaces 5 new domains, like 18 Dec.
    tag = abs(hash(q)) % 100000
    return [{"title": "P", "url": "https://d%d-%d.example/p" % (tag, j)}
            for j in range(5)]


class PreviewDepthRetryTests(unittest.TestCase):
    def test_top_fixture_reaches_ten_via_variant_queries(self):
        out = ps.run_preview_pass(fixtures(25),
                                  free_search_fn=five_per_query)
        by_id = {r["eventId"]: r for r in out["records"]}
        top = by_id["sr:match:24"]
        self.assertGreaterEqual(top["previews_found"], 10)
        self.assertGreater(len(top["queries_tried"]), 1)
        self.assertEqual(out["summary"]["ge10"], 20)

    def test_non_top_fixture_not_deepened_and_not_in_retry_queue(self):
        out = ps.run_preview_pass(fixtures(25),
                                  free_search_fn=five_per_query)
        queued = {r["eventId"] for r in out["retry_queue"]}
        # Fixtures 0..4 are outside the top 20: one search is the
        # rule-16 treatment for them, 5 sources is not a debt.
        self.assertFalse(queued & {"sr:match:%d" % i for i in range(5)})
        self.assertEqual(out["summary"]["retry_owed"], 0)

    def test_exhausted_variants_recorded_honestly_not_invented(self):
        def same_two(q, limit):
            return [{"title": "P", "url": "https://a.example/p"},
                    {"title": "P", "url": "https://b.example/p"}]
        out = ps.run_preview_pass(fixtures(3), free_search_fn=same_two)
        rec = out["records"][0]
        self.assertEqual(rec["previews_found"], 2)
        self.assertTrue(rec["depth_exhausted"])
        self.assertEqual(rec["preview_note"],
                         "no further previews exist")
        # Exhausted is a proven end, not a retry debt.
        self.assertEqual(out["retry_queue"], [])

    def test_zero_preview_fixture_retried_with_variants(self):
        calls = []
        def empty_then_found(q, limit):
            calls.append(q)
            if "team news" in q:
                return [{"title": "P", "url": "https://a.example/p"}]
            return []
        out = ps.run_preview_pass(fixtures(1),
                                  free_search_fn=empty_then_found)
        self.assertEqual(out["records"][0]["previews_found"], 1)
        self.assertGreater(len(calls), 1)

    def test_run_retry_pass_consumes_checklist_queue(self):
        records = [{"eventId": "sr:match:1", "query": "A vs B preview",
                    "preview_status": "searched", "previews_found": 5,
                    "vetted_preview_count": 5,
                    "previews": [{"title": "P",
                                  "url": "https://d%d.example/p" % j,
                                  "domain": "d%d.example" % j}
                                 for j in range(5)],
                    "queries_tried": ["A vs B preview"]}]
        queue = [{"eventId": "sr:match:1",
                  "reason": "near-gate selection below 10 sources"}]
        out = ps.run_retry_pass(records, queue,
                                free_search_fn=five_per_query)
        self.assertGreaterEqual(out["records"][0]["previews_found"], 10)
        self.assertEqual(out["retry_queue"], [])


if __name__ == "__main__":
    unittest.main()
