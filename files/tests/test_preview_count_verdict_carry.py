#!/usr/bin/env python3
"""Verdict carry of preview counts (PR #612 follow-up, 17 Dec 2026).

The night board named 4 mismatches: the preview_search file held
83 searched fixtures (2 true zeros) while verdict rows showed 6
zeros. Two carries dropped the count on the way:

1. load_previews_file let the previews rows dict overwrite the
   searched_ok count, so a count-only fixture (rows not persisted)
   read as 0 found.
2. The merge only carried previews_found onto non-early SELECTIONs
   with candidates, and never carried preview_status. NO_BET and
   early verdicts kept the batch zero.

These tests pin both carries. No preview is invented: a
not-attempted record still clears the count to None.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import goat_merge as gm
import story_selector as ss


def _load(doc):
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "preview_search_2026-12-17.json")
        with open(path, "w") as f:
            json.dump(doc, f)
        return ss.load_previews_file(path)


class TestLoadPreviewsMerge(unittest.TestCase):
    def test_empty_rows_do_not_clobber_searched_count(self):
        # Cron shape: rows + searched_ok. Count-only fixture rows=[]
        # must keep its searched count, not read as found-none.
        out = _load({
            "previews": {"sr:match:1": [], "sr:match:2": [
                {"title": "A"}, {"title": "B"}, {"title": "C"}]},
            "searched_ok": {"sr:match:1": 3, "sr:match:2": 3,
                            "sr:match:3": 0}})
        self.assertEqual(out["sr:match:1"]["count"], 3)
        self.assertEqual(out["sr:match:1"]["status"], "searched")
        self.assertEqual(out["sr:match:2"]["count"], 3)
        self.assertEqual(len(out["sr:match:2"]["rows"]), 3)
        self.assertEqual(out["sr:match:3"]["count"], 0)
        self.assertEqual(out["sr:match:3"]["status"], "searched")

    def test_records_status_survives_searched_ok_and_rows(self):
        out = _load({
            "records": [
                {"eventId": "sr:match:1", "preview_status": "searched",
                 "previews_found": 3, "preview_note": None,
                 "previews": [{"title": "A"}]},
                {"eventId": "sr:match:2",
                 "preview_status": "not-attempted-credit",
                 "previews_found": None,
                 "preview_note": "Not publicly available",
                 "previews": []}],
            "previews": {"sr:match:1": [{"title": "A"}]},
            "searched_ok": {"sr:match:1": 3}})
        self.assertEqual(out["sr:match:1"]["count"], 3)
        self.assertEqual(out["sr:match:1"]["status"], "searched")
        self.assertEqual(out["sr:match:2"]["status"],
                         "not-attempted-credit")
        self.assertIsNone(out["sr:match:2"]["count"])
        self.assertEqual(out["sr:match:2"]["note"],
                         "Not publicly available")

    def test_invalid_count_never_clobbers_valid(self):
        out = _load({
            "previews": {"sr:match:1": [{"title": "A"}]},
            "searched_ok": {"sr:match:1": "3", "sr:match:2": True,
                            "sr:match:3": -2}})
        self.assertEqual(out["sr:match:1"]["count"], 1)
        self.assertNotIn("sr:match:2", out)
        self.assertNotIn("sr:match:3", out)


STORY = {
    "sr:match:1": {"eventId": "sr:match:1", "previews_found": 3,
                   "preview_status": "searched", "preview_note": None},
    "sr:match:2": {"eventId": "sr:match:2", "previews_found": 0,
                   "preview_status": "searched",
                   "preview_note": "no further previews exist"},
    "sr:match:3": {"eventId": "sr:match:3", "previews_found": None,
                   "preview_status": "not-attempted",
                   "preview_note": "Not publicly available"},
}


def _verdicts():
    return [
        {"eventId": "sr:match:1", "verdict": "NO_BET",
         "previews_found": 0},
        {"eventId": "sr:match:2", "verdict": "SELECTION",
         "early_pass_done": True, "previews_found": 5},
        {"eventId": "sr:match:3", "verdict": "SELECTION",
         "previews_found": 0},
        {"eventId": "sr:match:9", "verdict": "NO_BET",
         "previews_found": 0},
    ]


class TestPropagatePreviewRecord(unittest.TestCase):
    def test_every_verdict_kind_carries(self):
        vs = _verdicts()
        counts = gm.propagate_preview_record(vs, STORY)
        # NO_BET: batch zero corrected to the searched count.
        self.assertEqual(vs[0]["previews_found"], 3)
        self.assertEqual(vs[0]["preview_status"], "searched")
        # Early: searched zero wins over a stale positive.
        self.assertEqual(vs[1]["previews_found"], 0)
        self.assertEqual(vs[1]["preview_note"],
                         "no further previews exist")
        # Not attempted: None, never a claimed absence.
        self.assertIsNone(vs[2]["previews_found"])
        self.assertEqual(vs[2]["preview_status"], "not-attempted")
        # No story record: untouched, counted.
        self.assertEqual(vs[3]["previews_found"], 0)
        self.assertNotIn("preview_status", vs[3])
        self.assertEqual(counts["propagated"], 3)
        self.assertEqual(counts["corrected"], 3)
        self.assertEqual(counts["no_story"], 1)

    def test_apply_story_carries_without_decide_pick(self):
        vs = _verdicts()
        report = gm.apply_story_at_merge(
            vs, STORY, {}, decide_pick=None, final_story_flags=None)
        self.assertEqual(vs[0]["previews_found"], 3)
        self.assertEqual(
            report["counts"]["preview_record"]["propagated"], 3)

    def test_load_story_outer_preview_record_wins_over_handoff(self):
        # 19 Dec 2026 shipped shape: the outer story record carries
        # the preview stamp from the preview file, the story_verdict
        # handoff carries no status and a stale count. Loading must
        # not discard the outer stamp: 10 searched zeros shipped
        # unknown and one searched 3 shipped as 0, so previews_found
        # disagreed with searched_ok by exactly that fixture.
        doc = {"run_date": "2026-12-19", "generation_id": "g-test", "verdicts": [
            {"eventId": "sr:match:1", "previews_found": 0,
             "preview_status": "searched",
             "preview_note": "no further previews exist",
             "story_verdict": {"eventId": "sr:match:1",
                               "market": "Over/Under",
                               "outcome": "Over 2.5",
                               "previews_found": 0}},
            {"eventId": "sr:match:2", "previews_found": 3,
             "preview_status": "searched", "preview_note": None,
             "story_verdict": {"eventId": "sr:match:2",
                               "market": None, "outcome": None,
                               "previews_found": 0}},
        ]}
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "story_verdicts.json")
            with open(path, "w") as f:
                json.dump(doc, f)
            story, status = gm.load_story_verdicts(path)
        self.assertEqual(status, "ok")
        vs = [{"eventId": "sr:match:1", "verdict": "SELECTION",
               "previews_found": None, "preview_status": None},
              {"eventId": "sr:match:2", "verdict": "NO_BET",
               "previews_found": 0, "preview_status": None}]
        gm.propagate_preview_record(vs, story)
        self.assertEqual(vs[0]["previews_found"], 0)
        self.assertEqual(vs[0]["preview_status"], "searched")
        self.assertEqual(vs[0]["preview_note"],
                         "no further previews exist")
        self.assertEqual(vs[1]["previews_found"], 3)
        self.assertEqual(vs[1]["preview_status"], "searched")

    def test_count_without_status_still_carries(self):
        vs = [{"eventId": "a", "verdict": "NO_BET",
               "previews_found": 0}]
        gm.propagate_preview_record(
            vs, {"a": {"eventId": "a", "previews_found": 4}})
        self.assertEqual(vs[0]["previews_found"], 4)
        self.assertEqual(vs[0]["preview_status"], "searched")


if __name__ == "__main__":
    unittest.main()
