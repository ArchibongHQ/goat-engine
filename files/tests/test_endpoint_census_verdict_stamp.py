#!/usr/bin/env python3
"""Verdict carries the restored endpoint context block it read.

Synthetic fixtures only. Proves arrival is not confused with use: the
selector verdict records the same block under restored_endpoint_context
so the per-family census can bind verdict evidence to the event row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import story_selector as ss

EVENT = {
    "eventId": "sr:match:700001",
    "home": "Alpha", "away": "Beta", "league": "Test League",
    "kickoff_wat": "2026-12-28T15:00:00+00:00",
    "odds": {"markets": [{
        "name": "1X2",
        "outcomes": {"Home": 2.1, "Draw": 3.4, "Away": 3.6}}]},
}
BLOCK = {
    "espn_fixture_discovery": {
        "status": "present",
        "value": {"news_count": 1},
        "source": "public ESPN soccer news feed already wired",
        "retrieved_at": "2026-12-28T06:00:00+00:00",
    },
}


class TestEndpointCensusVerdictStamp(unittest.TestCase):
    def test_selector_stamps_restored_context_on_verdict(self):
        verdict = ss.select_fixture(
            dict(EVENT), None, None,
            {"restored_endpoint_context": BLOCK}, mode="shadow")
        self.assertIn("restored_endpoint_context", verdict)
        self.assertEqual(
            verdict["restored_endpoint_context"], BLOCK)

    def test_no_context_block_means_no_stamp(self):
        verdict = ss.select_fixture(
            dict(EVENT), None, None, {}, mode="shadow")
        self.assertNotIn("restored_endpoint_context", verdict)


if __name__ == "__main__":
    unittest.main()
