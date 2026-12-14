"""Regression tests for the preview-search credit guard.

14 Dec 2026: 16/107 fixtures searched, credits exhausted, then 66
repeat 402s with no circuit-break, 25 unattempted, 92 recorded
previews_found=0 (absence claimed where the truth was not-attempted)
and raw result counts 17-20 stored as if vetted. Each test below pins
one of those failures shut. No network, no key: search/credit are
injected fakes.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import preview_search as ps


def fixtures(n):
    return [{"eventId": "sr:match:%d" % i, "query": "Team %d preview" % i}
            for i in range(n)]


class PreviewCreditGuardTests(unittest.TestCase):
    def test_default_limit_is_10_and_credit_maths(self):
        self.assertEqual(ps.DEFAULT_LIMIT, 10)
        # 2 credits/fixture at limit 10; 107 fixtures = 214, not 428.
        self.assertEqual(ps.estimate_credits(107), 214)
        self.assertEqual(ps.estimate_credits(107, limit=20), 428)

    def test_preflight_zero_credits_skips_all_keyed_calls(self):
        calls = []
        out = ps.run_preview_pass(
            fixtures(5),
            search_fn=lambda q, limit: calls.append(q) or [],
            credit_fn=lambda: 0)
        self.assertEqual(calls, [])
        self.assertEqual(out["summary"]["searched"], 0)
        self.assertEqual(len(out["fallback_queue"]), 5)
        for rec in out["records"]:
            self.assertEqual(rec["preview_status"], "not-attempted-credit")
            self.assertIsNone(rec["previews_found"])  # never 0/absence
            self.assertEqual(rec["preview_note"], "Not publicly available")

    def test_preflight_unknown_credits_fails_open_to_fallback(self):
        calls = []

        def credit_fn():
            raise RuntimeError("credit check unavailable")

        out = ps.run_preview_pass(
            fixtures(3),
            search_fn=lambda q, limit: calls.append(q) or [],
            credit_fn=credit_fn)
        self.assertEqual(calls, [])
        self.assertEqual(out["summary"]["preflight_reason"],
                         "preflight-credit-unknown")
        self.assertEqual(len(out["fallback_queue"]), 3)

    def test_preflight_partial_credits_searches_only_affordable(self):
        calls = []
        out = ps.run_preview_pass(
            fixtures(10),
            search_fn=lambda q, limit: calls.append(q) or [],
            credit_fn=lambda: 6)  # 6 credits / 2 per fixture = 3 searches
        self.assertEqual(len(calls), 3)
        self.assertEqual(out["summary"]["searched"], 3)
        self.assertEqual(out["summary"]["not_attempted_credit"], 7)

    def test_first_402_circuit_breaks_no_repeat_calls(self):
        calls = []

        def search_fn(q, limit):
            calls.append(q)
            if len(calls) == 2:
                raise RuntimeError("FIRECRAWL_OUT_OF_CREDITS (402)")
            return [{"title": "Preview", "url": "https://example.com/p"}]

        out = ps.run_preview_pass(fixtures(107), search_fn=search_fn,
                                  credit_fn=lambda: 1000)
        # One success + the single 402; the other 105 are never called.
        self.assertEqual(len(calls), 2)
        self.assertTrue(out["summary"]["circuit_broken"])
        self.assertEqual(out["summary"]["searched"], 1)
        self.assertEqual(out["summary"]["not_attempted_credit"], 106)
        self.assertEqual(len(out["fallback_queue"]), 106)
        for rec in out["records"][1:]:
            self.assertIsNone(rec["previews_found"])
            self.assertEqual(rec["preview_note"], "Not publicly available")

    def test_raw_count_is_never_the_vetted_count(self):
        raw = ([{"title": "A preview", "url": "https://a.com/x"},
                {"title": "A again", "url": "https://www.a.com/y"},
                {"title": "Odds", "url": "https://b.com/odds"},
                {"title": "Live", "url": "https://livescore.c.com/m"}]
               + [{"title": "P%d" % i, "url": "https://d%d.com/p" % i}
                  for i in range(16)])
        out = ps.run_preview_pass(fixtures(1),
                                  search_fn=lambda q, limit: raw,
                                  credit_fn=lambda: 1000)
        rec = out["records"][0]
        self.assertEqual(rec["raw_result_count"], 20)
        # 1 (a.com deduped) + 16 distinct; odds/livescore excluded.
        self.assertEqual(rec["vetted_preview_count"], 17)
        self.assertEqual(rec["previews_found"], 17)
        self.assertNotEqual(rec["previews_found"], rec["raw_result_count"])

    def test_fallback_queue_file_written(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "preview_fallback_queue.json")
            ps.run_preview_pass(fixtures(2),
                                search_fn=lambda q, limit: [],
                                credit_fn=lambda: 0,
                                fallback_queue_path=path)
            with open(path) as fh:
                queue = json.load(fh)
        self.assertEqual([q["eventId"] for q in queue],
                         ["sr:match:0", "sr:match:1"])
        self.assertTrue(all(q["reason"] == "preflight-zero-credits"
                            for q in queue))

    def test_non_credit_error_queues_one_and_continues(self):
        def search_fn(q, limit):
            if "1" in q:
                raise RuntimeError("timeout")
            return []

        out = ps.run_preview_pass(fixtures(3), search_fn=search_fn,
                                  credit_fn=lambda: 1000)
        self.assertEqual(out["summary"]["searched"], 2)
        self.assertEqual(out["records"][1]["preview_status"], "search-error")
        self.assertIsNone(out["records"][1]["previews_found"])


if __name__ == "__main__":
    unittest.main()
