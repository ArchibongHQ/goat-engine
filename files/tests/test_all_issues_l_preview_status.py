#!/usr/bin/env python3
"""All-issues package L: preview status carry regression.

Purpose: a stale searched status on an existing preview record must
never make a retry that performed no successful search report itself
as searched.

Inputs: in-memory records and fake free search callables only.
Exit: pytest/unittest status.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import preview_search as ps  # noqa: E402


class StaleSearchedStatusTests(unittest.TestCase):
    def _record(self, status="searched"):
        return {
            "eventId": "sr:match:1", "query": "Home v Away preview",
            "preview_status": status, "previews": [],
            "queries_tried": ["Home v Away preview"],
            "previews_found": 0, "vetted_preview_count": 0,
        }

    def test_failed_retry_never_keeps_stale_searched_status(self):
        rec = self._record("searched")

        def fails(query, limit):
            raise RuntimeError("search unavailable")
        out = ps._deepen_record(rec, fails, 10)
        self.assertNotEqual(out.get("preview_status"), "searched")
        self.assertEqual(out.get("preview_status"), "search-error")

    def test_successful_retry_marks_searched_positive_control(self):
        rec = self._record("search-error")

        def returns_one(query, limit):
            return [{"url": "https://example.test/p1",
                     "title": "Preview", "domain": "example.test",
                     "snippet": "team news and form"}]
        out = ps._deepen_record(rec, returns_one, 10)
        self.assertEqual(out.get("preview_status"), "searched")

    def test_no_query_attempted_leaves_status_untouched(self):
        rec = self._record("search-error")
        rec["queries_tried"] = [rec["query"] + s
                                for s in ps.QUERY_VARIANTS]
        out = ps._deepen_record(rec, lambda q, l: self.fail("called"), 10)
        self.assertEqual(out.get("preview_status"), "search-error")


if __name__ == "__main__":
    unittest.main()
