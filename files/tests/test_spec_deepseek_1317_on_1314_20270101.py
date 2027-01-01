"""Regression tests for the pre-resolved 1317 onto 1314 branch.

Purpose: pin the conflict resolution map from the DeepSeek directive
of 1 January 2027 so a later restack cannot silently drop either pull
request's rule: both constant blocks, one identity function carrying
canonicalisation and the allowlist, raw then normalised then sound
census, nonsenior all conditions, family 1 ruled band plus 1317
additions, and Top 20 from the Stats Best pool with the clean filter.

Inputs: constructed in-memory legs only. Outputs: unittest assertions.
Failures: any regression fails the test by name. No booking, sending
or writing.
"""
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import oracle_native_slips as native  # noqa: E402


def leg(event, story="GOALS", odds=1.80, chance=0.7,
        market="Total Goals", outcome="Over 2.5", specifier="total=2.5",
        **kw):
    row = {
        "eventId": event, "fixture": "Home %s v Away %s" % (event, event),
        "home": "Home %s" % event, "away": "Away %s" % event,
        "league": "League", "ko": "2027-01-01T16:00:00+01:00",
        "odds": odds, "mid": "18", "story": story,
        "key": "%s|%s|%s" % (market, specifier, outcome),
        "p_stats": chance, "p_stats_win": chance,
        "p_stats_push": 0.0, "delta_p": 0.05, "data_tier": 0,
        "story_strength": chance, "played_min": 10,
        "senior": True, "thin": False,
        "book_as": {"market_name": market, "specifier": specifier,
                    "selection_desc": outcome},
        "chance_provenance": native.NATIVE_CHANCE_PROVENANCE,
    }
    row.update(kw)
    return row


def build(chosen, legs_all=None, nonsenior_chosen=None):
    return {e["category"]: e for e in native.build_native_categories(
        chosen, legs_all=legs_all or [], cfg={},
        nonsenior_chosen=nonsenior_chosen,
        population_provenance=native.NATIVE_CHANCE_PROVENANCE)}


class ResolutionMapTests(unittest.TestCase):
    def test_both_constant_blocks_survive(self):
        self.assertIn("STATS_BEST", native.FAMILY12_ROWS)
        self.assertEqual(native.STATS_BEST_STEP_FLOOR, 1.19)
        self.assertEqual(native.NATIVE_ROW["STATS_TOP20"], 19)
        self.assertIn("CARDS", native.BASIS_STORIES)
        self.assertEqual(native.CLEAN_EV_FLOOR, -0.218)

    def test_one_identity_function_canonicalises_and_allowlist_remains(self):
        source = leg("e1")
        canonical = native._identity([source])
        self.assertIsInstance(canonical, tuple)
        self.assertIn("e1", canonical[0])
        self.assertTrue(native._identity_allowlisted(
            "Total Goals", "Over 2.5", "total=2.5", "GOALS"))
        self.assertFalse(native._identity_allowlisted(
            "Over/Under", "Under 2.5", "total=2.5", "GOALS"))

    def test_census_reads_raw_before_sound_filter(self):
        raw = leg("e1")
        raw["p_stats_win"] = None
        entries = build([raw])
        self.assertEqual(entries["STATS_GOALS"]["census"]["selected"], 1)
        self.assertEqual(entries["STATS_GOALS"]["census"]["bookable"], 0)

    def test_nonsenior_keeps_all_conditions(self):
        good = leg("ns1", story="GOALS")
        good["senior"] = False
        no_event = leg(None)
        no_event["senior"] = False
        no_event["eventId"] = None
        thin = leg("ns2")
        thin["senior"] = False
        thin["thin"] = True
        banned = leg("ns3", story="GOALS", outcome="Under 2.5")
        banned["senior"] = False
        entries = build([], nonsenior_chosen=[good, no_event, thin, banned])
        ids = [leg["eventId"] for leg in entries["NONSENIOR"]["legs"]]
        self.assertEqual(ids, ["ns1"])

    def test_family_one_ruled_band_plus_1317_additions(self):
        high = leg("e1", story="CORRECT_SCORE", odds=8.00, chance=0.20,
                   market="Correct Score", outcome="2:1", specifier="")
        low = leg("e2", story="GOALS", odds=1.05, outcome="Over 0.5",
                  specifier="total=0.5")
        player = leg("e3", story="PLAYER_SHOTS", market="Player Shots",
                     outcome="Over 0.5")
        cards = leg("e4", story="CARDS", market="Cards",
                    outcome="Over 3.5")
        cs_entries = build([high])
        self.assertTrue(cs_entries["STATS_CORRECT_SCORE"]["legs"])
        entries = build([low, player, cards])
        self.assertTrue(entries["STATS_GOALS"]["legs"])
        self.assertIn("census-only", entries["STATS_PLAYER_SHOTS"]["empty_reason"])
        self.assertEqual(entries["STATS_CARDS"]["legs"], [])
        self.assertIn("pricing basis", entries["STATS_CARDS"]["empty_reason"])

    def test_top20_uses_stats_best_pool_with_clean_filter(self):
        clean = leg("e1", lower_bound_ev=0.05)
        dirty = leg("e2", lower_bound_ev=-0.50)
        entries = build([clean, dirty], legs_all=[clean, dirty])
        top20_ids = [l["eventId"] for l in entries["STATS_TOP20"]["legs"]]
        self.assertIn("e1", top20_ids)
        self.assertNotIn("e2", top20_ids)


if __name__ == "__main__":
    unittest.main()
