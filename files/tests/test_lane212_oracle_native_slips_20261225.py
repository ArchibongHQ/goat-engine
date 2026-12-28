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


    def test_corrupt_finals_excluded_by_name_not_crash(self):
        # Lane 1901 blocks: a huge integer odds or confidence
        # raised OverflowError out of the number reader, and a
        # non-record bookAs raised AttributeError. One corrupt
        # record must never kill board building.
        huge = 10 ** 400
        for label, mutate in (
                ("huge odds", {"odds": huge}),
                ("huge confidence", {"confidence_calibrated": huge}),
                ("negative huge odds", {"odds": -huge})):
            with self.subTest(label):
                verdict = _verdict(1)
                verdict.update(mutate)
                chosen, excluded = native.chosen_from_arbiter_finals(
                    [verdict])
                self.assertEqual(chosen, [])
                self.assertEqual(len(excluded), 1)
                self.assertIn("unpriced or no confidence",
                              excluded[0]["reason"])

    def test_non_record_book_as_treated_as_absent(self):
        for label, book in (("list", ["Draw No Bet"]),
                            ("string", "Draw No Bet"),
                            ("number", 7)):
            with self.subTest(label):
                verdict = _verdict(1)
                verdict["bookAs"] = book
                verdict["market"] = "Draw No Bet"
                verdict["outcome"] = "Home"
                chosen, excluded = native.chosen_from_arbiter_finals(
                    [verdict])
                self.assertEqual(excluded, [])
                self.assertEqual(len(chosen), 1)
                self.assertEqual(chosen[0]["key"],
                                 "Draw No Bet||Home")

    def test_push_probability_range_excluded_by_name(self):
        for label, extra in (
                ("negative", {"p_push": -5}),
                ("above 100", {"p_push": 500}),
                ("ambiguous percent", {"p_push": 50}),
                ("boolean", {"p_push": True}),
                ("not a number", {"p_push": float("nan")})):
            with self.subTest(label):
                verdict = _verdict(1); verdict.update(extra)
                chosen, excluded = native.chosen_from_arbiter_finals([verdict])
                self.assertEqual(chosen, [])
                self.assertEqual(len(excluded), 1)
                self.assertIn("p_push", excluded[0]["reason"])
        verdict = _verdict(1); verdict["p_push"] = 0.2
        chosen, excluded = native.chosen_from_arbiter_finals([verdict])
        self.assertEqual(excluded, [])
        self.assertEqual(chosen[0]["p_stats_push"], 0.2)
        verdict = _verdict(1)
        verdict.update({"p_push": 20, "p_push_unit": "percent"})
        chosen, excluded = native.chosen_from_arbiter_finals([verdict])
        self.assertEqual(excluded, [])
        self.assertEqual(chosen[0]["p_stats_push"], 0.2)

    def test_specials_exact_booking_identity(self):
        # Lane 4321: shots on target and other specials carry
        # the exact triple market, specifier, outcome.
        verdict = _verdict(1, family="shots_on_target",
                           market="Team Shots on Target",
                           outcome="Over 4.5")
        verdict["bookAs"]["specifier"] = "total=4.5"
        chosen, excluded = native.chosen_from_arbiter_finals([verdict])
        self.assertEqual(excluded, [])
        self.assertEqual(chosen[0]["story"], "SHOTS")
        self.assertEqual(chosen[0]["booking_identity"], {
            "market_name": "Team Shots on Target",
            "specifier": "total=4.5",
            "selection_desc": "Over 4.5"})
        self.assertEqual(
            chosen[0]["key"],
            "Team Shots on Target|total=4.5|Over 4.5")

    def test_missing_booking_identity_excluded_by_name(self):
        verdict = _verdict(1, market="", outcome="")
        chosen, excluded = native.chosen_from_arbiter_finals([verdict])
        self.assertEqual(chosen, [])
        self.assertIn("missing exact booking identity",
                      excluded[0]["reason"])

if __name__ == "__main__":
    unittest.main()
