#!/usr/bin/env python3
"""preview_status stamp on every verdict (17 Dec 2026 gap).

83/83 verdicts shipped with no preview_status: the preview pass had
no production caller stamping verdicts, load_previews_file dropped
the status, and the selector stamped previews_found only. A zero
then reads as a searched absence when the truth may be not
attempted. These tests pin the stamp shut. No preview is invented:
not attempted stays Not publicly available.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import preview_search as ps
import story_selector as ss


def _event():
    return {"eventId": "sr:match:1", "home": "Atalanta",
            "away": "Genoa", "league": "Serie A",
            "odds": {"markets": []}, "stats": {}, "external": {}}


class TestApplyStampsEveryVerdict(unittest.TestCase):
    def test_unmatched_verdict_stamped_not_attempted(self):
        verdicts = [{"eventId": "a", "previews_found": 0},
                    {"eventId": "b", "previews_found": 0}]
        ps.apply_preview_records(verdicts, [{
            "eventId": "a", "preview_status": "searched",
            "previews_found": 3, "vetted_preview_count": 3,
            "preview_note": None}])
        self.assertEqual(verdicts[0]["preview_status"], "searched")
        self.assertEqual(verdicts[1]["preview_status"], "not-attempted")
        self.assertIsNone(verdicts[1]["previews_found"])
        self.assertEqual(verdicts[1]["preview_note"],
                         "Not publicly available")

    def test_no_records_at_all_still_stamps(self):
        verdicts = [{"eventId": "a"}, {"eventId": "b",
                                        "previews_found": 5}]
        cov = ps.apply_preview_records(verdicts, [])
        self.assertEqual(cov["status_unknown"], 0)
        self.assertEqual(verdicts[0]["preview_status"], "not-attempted")
        # A recorded count is itself evidence a search happened.
        self.assertEqual(verdicts[1]["preview_status"], "searched")
        self.assertEqual(verdicts[1]["previews_found"], 5)

    def test_malformed_record_without_status_still_stamps(self):
        # A matched record with no preview_status is malformed: it
        # must not stamp None over the verdict. Treat it as
        # unmatched, so the verdict evidence decides the stamp.
        verdicts = [{"eventId": "a", "previews_found": 0},
                    {"eventId": "b", "previews_found": 5},
                    {"eventId": "c", "previews_found": 0}]
        cov = ps.apply_preview_records(verdicts, [
            {"eventId": "a", "previews_found": 0},
            {"eventId": "b", "previews_found": None},
            {"eventId": "c",
             "preview_status": "not-attempted-credit",
             "previews_found": 0, "vetted_preview_count": 0,
             "preview_note": "Not publicly available"}])
        self.assertEqual(cov["status_unknown"], 0)
        self.assertEqual(verdicts[0]["preview_status"], "not-attempted")
        self.assertIsNone(verdicts[0]["previews_found"])
        self.assertEqual(verdicts[0]["preview_note"],
                         "Not publicly available")
        self.assertEqual(verdicts[1]["preview_status"], "searched")
        self.assertEqual(verdicts[1]["previews_found"], 5)
        # A not-attempted record never leaves a zero behind.
        self.assertIsNone(verdicts[2]["previews_found"])
        self.assertIsNone(verdicts[2]["vetted_preview_count"])


class TestLoadPreviewsFileCarriesStatus(unittest.TestCase):
    def _load(self, doc):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "preview_search_2026-12-17.json")
            with open(path, "w") as f:
                json.dump(doc, f)
            return ss.load_previews_file(path)

    def test_records_shape_from_preview_pass(self):
        out = self._load({"records": [
            {"eventId": "sr:match:1", "preview_status": "searched",
             "previews_found": 0, "preview_note":
             "no further previews exist", "previews": []},
            {"eventId": "sr:match:2",
             "preview_status": "not-attempted-credit",
             "previews_found": None,
             "preview_note": "Not publicly available",
             "previews": []}]})
        self.assertEqual(out["sr:match:1"]["status"], "searched")
        self.assertEqual(out["sr:match:1"]["count"], 0)
        self.assertEqual(out["sr:match:2"]["status"],
                         "not-attempted-credit")
        # None stays None: 0 would claim a searched absence.
        self.assertIsNone(out["sr:match:2"]["count"])
        self.assertEqual(out["sr:match:2"]["note"],
                         "Not publicly available")

    def test_searched_ok_zero_is_a_searched_zero(self):
        out = self._load({"searched_ok": {"sr:match:1": 0}})
        self.assertEqual(out["sr:match:1"]["status"], "searched")
        self.assertEqual(out["sr:match:1"]["count"], 0)


class TestSelectorVerdictStamp(unittest.TestCase):
    def test_no_previews_stamped_not_attempted(self):
        v = ss._select_fixture_impl(_event())
        self.assertEqual(v["preview_status"], "not-attempted")
        # None, never 0: no search ran, so no searched absence.
        self.assertIsNone(v["previews_found"])
        self.assertEqual(v["preview_note"], "Not publicly available")

    def test_not_attempted_credit_none_count_preserved(self):
        v = ss._select_fixture_impl(_event(), enrichment={
            "previews": [], "previews_found": None,
            "preview_status": "not-attempted-credit",
            "preview_note": "Not publicly available"})
        self.assertEqual(v["preview_status"], "not-attempted-credit")
        self.assertIsNone(v["previews_found"])

    def test_count_stamped_searched(self):
        v = ss._select_fixture_impl(_event(), enrichment={
            "previews": [], "previews_found": 12})
        self.assertEqual(v["previews_found"], 12)
        self.assertEqual(v["preview_status"], "searched")

    def test_explicit_status_wins_over_count(self):
        v = ss._select_fixture_impl(_event(), enrichment={
            "previews": [], "previews_found": 0,
            "preview_status": "searched",
            "preview_note": "no further previews exist"})
        self.assertEqual(v["preview_status"], "searched")
        self.assertEqual(v["preview_note"],
                         "no further previews exist")


if __name__ == "__main__":
    unittest.main()
