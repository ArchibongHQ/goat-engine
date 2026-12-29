#!/usr/bin/env python3
"""PR1154 selector stamp alone must never read as consumed."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sky_sports_consumption as mod
from family_census_fixtures import present_row, with_row, context_verdict
class StampNotConsumed(unittest.TestCase):
    def test_stamp_without_reader_marker_not_consumed(self):
        row=present_row(); ev=with_row(row, mod.FAMILY)
        verdict=context_verdict(ev["eventId"], mod.FAMILY, row)
        del verdict["endpoint_family_reads"]
        result=mod.census([ev], {ev["eventId"]: verdict})
        self.assertEqual(result["counts"]["present"],1)
        self.assertEqual(result["counts"]["consumed"],0)
    def test_reader_marker_consumed(self):
        row=present_row(); ev=with_row(row, mod.FAMILY)
        verdict=context_verdict(ev["eventId"], mod.FAMILY, row)
        result=mod.census([ev], {ev["eventId"]: verdict})
        self.assertEqual(result["counts"]["consumed"],1)
if __name__=="__main__": unittest.main()
