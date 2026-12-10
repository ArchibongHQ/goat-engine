#!/usr/bin/env python3
"""D-27 catalogue regeneration tests (10 Dec 2026): the catalogue
files/market_catalogue.json must carry the D-27 dispositions — the 15
clean-sheet markets priced under clean_sheet, the 3 half markets
priced under halves, the 4 half team totals priced under team_totals
(incl. "2nd Half - Home Team Total" re-filed out of
second_half_goals) — and its family count must agree with the code
register (21 whitelist families, 1 cut family; asian_totals is the
one whitelist family with no offered market in-window, so it has no
row). Fails on the pre-D-27 catalogue: the clean-sheet rows were
evaluated-not-selected with "No clean-sheet model" reasons, the half
markets were mapped-not-priced, and _meta said 20.
"""
import json
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)

from goat_merge import WHITELIST_FAMILIES, CUT_FAMILIES

CATALOGUE = os.path.join(FILES, "market_catalogue.json")

# market -> family, every one priced (D-27).
D27_PRICED = {
    # Clean Sheet / Win to Nil — the 21st family (15 markets).
    "Home Team Clean Sheet": "clean_sheet",
    "Away Team Clean Sheet": "clean_sheet",
    "Home Team Win To Nil": "clean_sheet",
    "Away Team Win To Nil": "clean_sheet",
    "Home Or Any Clean Sheet": "clean_sheet",
    "Draw Or Any Clean Sheet": "clean_sheet",
    "Away Or Any Clean Sheet": "clean_sheet",
    "1st Half - Home Clean Sheet": "clean_sheet",
    "1st Half - Away Clean Sheet": "clean_sheet",
    "2nd Half - Home Clean Sheet": "clean_sheet",
    "2nd Half - Away Clean Sheet": "clean_sheet",
    "HT Home to Win to Nil Yes/No": "clean_sheet",
    "HT Away to Win to Nil Yes/No": "clean_sheet",
    "2nd Half Home to Win to Nil Y/N": "clean_sheet",
    "2nd Half Away to Win to Nil Y/N": "clean_sheet",
    # Half-scoped markets (3).
    "1st Half - 1X2": "halves",
    "2nd Half - 1X2": "halves",
    "1st Half - Double Chance": "halves",
    # Half team totals (4).
    "1st Half - Home O/U": "team_totals",
    "1st Half - Away O/U": "team_totals",
    "2nd Half - Home Team Total": "team_totals",
    "2nd Half - Away Team Total": "team_totals",
}

# The three TIER_C reasons the D-27 generator removed — no row may
# carry them any more.
REMOVED_REASONS = (
    "No clean-sheet model",
    "No win-to-nil model",
    "No joint model for result-or-clean-sheet combos",
)


def _load():
    with open(CATALOGUE) as f:
        return json.load(f)


class TestD27Catalogue(unittest.TestCase):
    def test_meta_whitelist_count_agrees_with_register(self):
        cat = _load()
        self.assertEqual(cat["_meta"]["families_whitelist"], 21)
        self.assertEqual(cat["_meta"]["families_whitelist"],
                         len(WHITELIST_FAMILIES))
        self.assertIn("clean_sheet", WHITELIST_FAMILIES)

    def test_row_family_set_agrees_with_register(self):
        cat = _load()
        fams = {r["family"] for r in cat["rows"] if r["family"]}
        # asian_totals is a whitelist family with no offered market
        # in-window, so it has no row; every other whitelist family
        # plus the cut family must appear.
        self.assertEqual(fams,
                         (set(WHITELIST_FAMILIES) - {"asian_totals"})
                         | set(CUT_FAMILIES))
        self.assertNotIn("asian_totals", fams)

    def test_row_count_stable(self):
        cat = _load()
        self.assertEqual(len(cat["rows"]), 320)

    def test_d27_markets_priced_under_the_right_family(self):
        cat = _load()
        rows = {r["market"]: r for r in cat["rows"]}
        self.assertEqual(len(D27_PRICED), 22)
        for name, fam in D27_PRICED.items():
            self.assertIn(name, rows, name)
            self.assertEqual(rows[name]["family"], fam, name)
            self.assertEqual(rows[name]["status"], "priced", name)
            self.assertTrue(rows[name]["reason"].strip(), name)

    def test_no_non_priced_d27_rows(self):
        cat = _load()
        rows = {r["market"]: r for r in cat["rows"]}
        bad = [n for n in D27_PRICED if rows[n]["status"] != "priced"]
        self.assertEqual(bad, [])

    def test_second_half_home_team_total_re_filed(self):
        # The headline mis-filing: it sat under second_half_goals.
        cat = _load()
        rows = {r["market"]: r for r in cat["rows"]}
        self.assertEqual(rows["2nd Half - Home Team Total"]["family"],
                         "team_totals")

    def test_no_stale_clean_sheet_reasons(self):
        cat = _load()
        bad = [(r["market"], r["reason"]) for r in cat["rows"]
               if any(t in r["reason"] for t in REMOVED_REASONS)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
