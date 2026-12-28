"""Specials exact-identity booking gate tests (lane 4329)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from specials_booking_identity import resolve_special_leg, resolve_special_slip

OFFERED = [
    {"market_name": "Team Shots on Target", "specifier": "total=3.5", "selection_desc": "Over"},
    {"market_name": "Player Shots", "specifier": "player=A. Striker|total=1.5", "selection_desc": "Over"},
    {"market_name": "Total Fouls", "specifier": "total=21.5", "selection_desc": "Over"},
    {"market_name": "Total Offsides", "specifier": "total=2.5", "selection_desc": "Over"},
    {"market_name": "Total Cards", "specifier": "total=3.5", "selection_desc": "Over"},
    {"market_name": "Correct Score", "specifier": "", "selection_desc": "2:1"},
    {"market_name": "Both Halves Under 1.5", "specifier": "", "selection_desc": "No"},
]

def leg(market, spec, outcome):
    return {"book_as": {"market_name": market, "specifier": spec, "selection_desc": outcome}}

class SpecialsIdentity(unittest.TestCase):
    def test_all_special_families_resolve_exact(self):
        for row in OFFERED:
            got = resolve_special_leg(leg(row["market_name"], row["specifier"], row["selection_desc"]), OFFERED)
            self.assertTrue(got["ok"], row)
            self.assertEqual(got["identity"], (row["market_name"], row["specifier"], row["selection_desc"]))

    def test_missing_triple_refused_named(self):
        got = resolve_special_leg(leg("Team Shots on Target", "total=9.5", "Over"), OFFERED)
        self.assertFalse(got["ok"]); self.assertEqual(got["reason"], "not_offered")

    def test_ambiguous_triple_refused(self):
        got = resolve_special_leg(leg("Total Cards", "total=3.5", "Over"), OFFERED + [dict(OFFERED[4])])
        self.assertFalse(got["ok"]); self.assertEqual(got["reason"], "ambiguous")

    def test_banned_under_and_gg_no_refused(self):
        for market, outcome in [("Total Fouls", "Under"), ("Both Teams To Score", "No"), ("Both Halves Under 1.5", "Yes")]:
            got = resolve_special_leg(leg(market, "total=1.5", outcome), OFFERED)
            self.assertFalse(got["ok"], market); self.assertEqual(got["reason"], "banned_direction")

    def test_incomplete_identity_refused(self):
        got = resolve_special_leg({"market": "Total Cards"}, OFFERED)
        self.assertFalse(got["ok"]); self.assertEqual(got["reason"], "incomplete_identity")

    def test_combo_partial_refuses_whole_slip(self):
        legs = [leg("Total Cards", "total=3.5", "Over"), leg("Total Fouls", "total=99.5", "Over")]
        got = resolve_special_slip(legs, OFFERED)
        self.assertFalse(got["ok"]); self.assertEqual(got["reason"], "partial_combo_refused")
        self.assertEqual(len(got["exceptions"]), 1)

    def test_combo_all_exact_ok(self):
        legs = [leg(r["market_name"], r["specifier"], r["selection_desc"]) for r in OFFERED]
        got = resolve_special_slip(legs, OFFERED)
        self.assertTrue(got["ok"]); self.assertEqual(len(got["identities"]), len(OFFERED))

if __name__ == "__main__":
    unittest.main()
