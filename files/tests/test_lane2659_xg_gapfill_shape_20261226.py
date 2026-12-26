"""Lane 2659: parser answer shape must reach the xg consumer.

The expected goals parser answer carries xg_for_per_match,
xg_against_per_match and matches_sample. An accepted gapfill entry
in that shape must write event.xg and event.oracle_xg, the places
analysis reads, not the gapfill bucket alone.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as agf  # noqa: E402


def _event():
    return {"eventId": "sr:match:2659001", "home": "Alpha FC",
            "away": "Beta FC", "league": "Synthetic League",
            "kickoff_wat": "2026-12-26T18:00:00+01:00", "stats": {}}


class ParserShapeTest(unittest.TestCase):
    def test_parser_answer_shape_writes_oracle_xg(self):
        ev = _event()
        trace = agf.apply_gapfill(ev, [
            {"field": "xg", "side": "home", "status": "accepted",
             "value": {"team": "Alpha FC",
                       "xg_for_per_match": 1.62,
                       "xg_against_per_match": 0.94,
                       "matches_sample": 12}},
            {"field": "xg", "side": "away", "status": "accepted",
             "value": {"team": "Beta FC",
                       "xg_for_per_match": 1.21,
                       "xg_against_per_match": 1.35,
                       "matches_sample": 12}},
        ])
        self.assertEqual(ev["xg"]["home"]["xgf"], 1.62)
        self.assertEqual(ev["xg"]["home"]["xga"], 0.94)
        self.assertEqual(ev["xg"]["home"]["n"], 12)
        self.assertEqual(ev["oracle_xg"]["away"]["xgf"], 1.21)
        self.assertTrue(ev["statscoverage"]["xg_present"])
        self.assertTrue(all("event.oracle_xg" in t["written_to"]
                            or "event.xg." + t["side"] in t["written_to"]
                            for t in trace))

    def test_record_shape_unchanged(self):
        ev = _event()
        agf.apply_gapfill(ev, [
            {"field": "xg", "side": "home", "status": "accepted",
             "value": {"xgf": 1.6, "xga": 1.0, "n": 16}},
            {"field": "xg", "side": "away", "status": "accepted",
             "value": {"xgf": 1.2, "xga": 1.4, "n": 16}},
        ])
        self.assertEqual(ev["oracle_xg"]["home"]["xgf"], 1.6)
        self.assertEqual(ev["oracle_xg"]["away"]["n"], 16)


if __name__ == "__main__":
    unittest.main()
