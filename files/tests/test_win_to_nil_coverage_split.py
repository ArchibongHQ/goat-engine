"""Win to nil coverage split (lane 4420, from lane 4416).

win_to_nil is selectable in the register but was folded into the
clean_sheet coverage entry, so the funnel could not prove win_to_nil
offered, priced, candidate and selectable on its own. These tests pin
the split: own row in all three coverage maps, names disjoint from
clean_sheet with the union preserved, stages agreeing with the
register, and the funnel proving the family alone. No pricing change:
both families stay selectable, price stage partial.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import market_coverage as mc  # noqa: E402
import market_register as mr  # noqa: E402

WIN_TO_NIL_NAMES = {
    "Home Team Win To Nil", "Away Team Win To Nil",
    "HT Home to Win to Nil Yes/No", "HT Away to Win to Nil Yes/No",
    "2nd Half Home to Win to Nil Y/N",
    "2nd Half Away to Win to Nil Y/N",
}

CLEAN_SHEET_NAMES = {
    "Home Team Clean Sheet", "Away Team Clean Sheet",
    "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
    "Away Or Any Clean Sheet", "1st Half - Home Clean Sheet",
    "1st Half - Away Clean Sheet", "2nd Half - Home Clean Sheet",
    "2nd Half - Away Clean Sheet",
}


class WinToNilSplitTest(unittest.TestCase):
    def test_own_row_in_all_three_maps(self):
        self.assertIn("win_to_nil", mc.FAMILY_MARKETS)
        self.assertIn("win_to_nil", mc.FAMILY_STAGE)
        self.assertIn("win_to_nil", mc.FAMILY_REGISTER_STAGE)
        self.assertEqual(set(mc.FAMILY_MARKETS), set(mc.FAMILY_STAGE))
        self.assertEqual(set(mc.FAMILY_MARKETS),
                         set(mc.FAMILY_REGISTER_STAGE))

    def test_names_disjoint_union_preserved(self):
        self.assertEqual(set(mc.FAMILY_MARKETS["win_to_nil"]),
                         WIN_TO_NIL_NAMES)
        self.assertEqual(set(mc.FAMILY_MARKETS["clean_sheet"]),
                         CLEAN_SHEET_NAMES)
        self.assertFalse(WIN_TO_NIL_NAMES & CLEAN_SHEET_NAMES)

    def test_stages_agree_with_register(self):
        self.assertEqual(mc.FAMILY_REGISTER_STAGE["win_to_nil"],
                         "selectable")
        self.assertEqual(mc.FAMILY_STAGE["win_to_nil"], "partial")
        self.assertIn("win_to_nil", mc.SELECTABLE_FAMILIES)
        self.assertIn("win_to_nil", mr.SELECTABLE_FAMILIES)
        for name in WIN_TO_NIL_NAMES:
            self.assertEqual(mr.classify_market(name)["family"],
                             "win_to_nil", name)
            self.assertEqual(mr.classify_market(name)["stage"],
                             "selectable", name)

    def test_funnel_proves_win_to_nil_alone(self):
        cov = mc.fixture_coverage(
            ["Home Team Win To Nil"],
            {"win_to_nil": {"best_line": {
                "market": "Home Team Win To Nil", "outcome": "Yes",
                "odds": 2.4}}})
        row = cov["win_to_nil"]
        self.assertTrue(row["offered"])
        self.assertTrue(row["priced"])
        self.assertTrue(row["candidate"])
        self.assertTrue(row["selectable"])
        # The clean sheet row must not claim the win to nil offer.
        self.assertFalse(cov["clean_sheet"]["offered"])

    def test_offered_not_priced_is_honest_not_contradiction(self):
        board = mc.board_coverage([{
            "markets_offered": ["Away Team Win To Nil"],
            "evaluated_families": {},
        }])
        row = board["families"]["win_to_nil"]
        self.assertEqual(row["offered"], 1)
        self.assertEqual(row["priced"], 0)
        self.assertEqual(row["offered_not_priced"], 1)
        self.assertFalse(any("win_to_nil" in c
                             for c in board["contradictions"]))


if __name__ == "__main__":
    unittest.main()
