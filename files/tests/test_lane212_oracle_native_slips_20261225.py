"""Lane 212: imported Oracle slip builders invoked verbatim.

The mirror in oracle_views.py must never be reported as Oracle
slips. This adapter calls hfpts_slips_stats and hfpts_slips_v6 as
imported, keeps GOAT hard rules, suppresses identical leg sets
under two names, and keeps the price-only benchmark unbooked.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import oracle_native_slips as native


def _verdict(i, family="double_chance", market="Draw No Bet",
             outcome="Home", odds=1.30, conf=72.0, ko="2026-12-25 15:00"):
    return {"verdict": "SELECTION", "arbiter_final": True,
            "eventId": "sr:match:%d" % i, "home": "H%d" % i,
            "away": "A%d" % i, "league": "Ligue 2", "level": "Senior",
            "family": family, "market_family": family,
            "market_id": "11", "odds": odds,
            "confidence_calibrated": conf, "kickoff_wat": ko,
            "thin_data": False, "played_min": 10,
            "data_tier": 1, "story_strength": 0.7,
            "bookAs": {"market_name": market, "specifier": "",
                       "selection_desc": outcome}}


class OracleNativeSlipsTest(unittest.TestCase):
    def test_banned_direction_never_enters(self):
        verdicts = [_verdict(1),
                    _verdict(2, family="totals",
                             market="Over/Under", outcome="Under 2.5"),
                    _verdict(3, family="btts",
                             market="Both Teams To Score",
                             outcome="No")]
        chosen, excluded = native.chosen_from_arbiter_finals(verdicts)
        self.assertEqual(len(chosen), 1)
        self.assertEqual(len(excluded), 2)
        self.assertTrue(all("banned" in e["reason"]
                            for e in excluded))

    def test_native_categories_populate_and_empty_reasons_print(self):
        verdicts = [_verdict(i, odds=1.30 + i * 0.05,
                             conf=80.0 - i,
                             ko="2026-12-25 %02d:00" % (13 + i % 6))
                    for i in range(1, 13)]
        verdicts.append(_verdict(
            20, family="totals", market="Over/Under",
            outcome="Over 1.5", odds=1.40, conf=78.0))
        chosen, excluded = native.chosen_from_arbiter_finals(verdicts)
        self.assertEqual(excluded, [])
        entries = native.build_native_categories(
            chosen, ruling={"live_stories": list(native.STORIES),
                            "nonsenior_booked": False,
                            "source": "recorded test ruling"})
        by_kind = {e["category"]: e for e in entries}
        self.assertEqual(len(by_kind["STATS_BEST"]["legs"]), 13)
        self.assertEqual(
            len(by_kind["STATS_RESULT_HANDICAP"]["legs"]), 12)
        self.assertEqual(len(by_kind["STATS_GOALS"]["legs"]), 1)
        self.assertTrue(by_kind["STATS_CORNERS"]["empty_reason"])
        self.assertFalse(by_kind["TOP39_PRICE_ONLY"]["booked_surface"])
        self.assertTrue(all(
            e["population"].startswith("imported Oracle builder")
            or "sliced in plumbing" in e["population"]
            for e in entries))
        # No identical leg set ships under two booked names.
        seen = {}
        for e in entries:
            if not e["legs"] or not e["booked_surface"]:
                continue
            identity = frozenset(
                (str(l["eventId"]), l.get("key")) for l in e["legs"])
            self.assertNotIn(identity, seen, e["category"])
            seen[identity] = e["category"]


if __name__ == "__main__":
    unittest.main()
