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

    def test_near_gate_and_thin_fixtures_deepened_in_pass(self):
        # retry_queue owes the 10-source treatment to near-gate and
        # thin-data selections, not only the top 20. The pass must
        # deepen the same set it will later queue, or the debt can
        # never clear: 19 Dec 2026 shipped retry owed on 367 such
        # fixtures, none depth-exhausted, max 9 sources.
        fx = fixtures(3)
        fx[0].update({"verdict": "SELECTION", "raw_edge": 1.0})
        fx[1].update({"verdict": "SELECTION", "raw_edge": 9.0,
                      "thin_data": True})
        fx[2].update({"verdict": "SELECTION", "raw_edge": 9.0})
        out = ps.run_preview_pass(fx, free_search_fn=five_per_query,
                                  keyed_top_n=0)
        by_id = {r["eventId"]: r for r in out["records"]}
        self.assertGreaterEqual(by_id["sr:match:0"]["previews_found"],
                                10)
        self.assertGreaterEqual(by_id["sr:match:1"]["previews_found"],
                                10)
        # Neither near-gate nor thin: one search is its treatment.
        self.assertEqual(by_id["sr:match:2"]["previews_found"], 5)
        self.assertEqual(out["summary"]["retry_owed"], 0)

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


def exhausted_queries(base="A vs B preview"):
    return [base] + [base + suffix for suffix in ps.QUERY_VARIANTS]


class DepthExhaustedStampTests(unittest.TestCase):
    """Line 46 proof path: exhaustion must survive the verdict stamp.

    Before this fix apply_preview_records dropped depth_exhausted and
    queries_tried, retry_queue never read exhaustion, and a fixture
    with no further previews in existence could never clear retry
    owed or let an-previews PASS.
    """

    def test_apply_stamps_exhaustion_and_queries_tried(self):
        verdicts = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                     "thin_data": True, "raw_edge": 1.0,
                     "combined_score": 90.0},
                    {"eventId": "sr:match:2", "verdict": "NO BET"}]
        ps.apply_preview_records(verdicts, [{
            "eventId": "sr:match:1", "preview_status": "searched",
            "previews_found": 2, "vetted_preview_count": 2,
            "preview_note": "no further previews exist",
            "depth_exhausted": True,
            "queries_tried": exhausted_queries()}])
        self.assertTrue(verdicts[0]["depth_exhausted"])
        self.assertEqual(verdicts[0]["queries_tried"],
                         exhausted_queries())
        # Unmatched verdict: no exhaustion claim is invented.
        self.assertFalse(verdicts[1]["depth_exhausted"])
        self.assertEqual(verdicts[1]["queries_tried"], [])

    def test_proven_exhausted_clears_retry_queue(self):
        # Top, near-gate, thin-data and searched-zero all at once:
        # proven exhaustion is the treatment, not a retry debt.
        verdicts = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                     "thin_data": True, "raw_edge": 1.0,
                     "combined_score": 90.0,
                     "preview_status": "searched", "previews_found": 0,
                     "depth_exhausted": True,
                     "queries_tried": exhausted_queries()}]
        self.assertEqual(ps.retry_queue(verdicts), [])

    def test_unproven_exhaustion_claim_stays_queued(self):
        # A bare flag with no variant queries tried proves nothing.
        verdicts = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                     "thin_data": True, "raw_edge": 1.0,
                     "combined_score": 90.0,
                     "preview_status": "searched", "previews_found": 2,
                     "depth_exhausted": True,
                     "queries_tried": ["A vs B preview"]}]
        self.assertEqual(len(ps.retry_queue(verdicts)), 1)

    def test_exhaustion_without_searched_status_stays_queued(self):
        verdicts = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                     "thin_data": True, "raw_edge": 1.0,
                     "combined_score": 90.0,
                     "preview_status": "not-attempted-credit",
                     "previews_found": None,
                     "depth_exhausted": True,
                     "queries_tried": exhausted_queries()}]
        self.assertEqual(len(ps.retry_queue(verdicts)), 1)


if __name__ == "__main__":
    unittest.main()
