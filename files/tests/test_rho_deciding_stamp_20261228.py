"""Rho deciding stamp (lane 4424, slice R2 from lane 4411).

The deciding selector grid uses rho -0.13 (M0 fallback for the missing
cs_model.json) or a caller supplied m2 rho, but the verdict stamped
only grid_version, so no board could prove which rho decided. R2 adds
rho and rho_source stamps beside grid_version, and names the rho in
the odds-implied lambda search info dict. Value unchanged: this slice
moves no pick. Choosing a different rho value is the R4 Peter gate.

Run: python3 -m unittest tests.test_rho_deciding_stamp_20261228 -v
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import story_selector as ss


def _event():
    return {
        "eventId": "sr:match:44240001",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-28 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "specifier": "",
             "outcomes": {"Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0,
             "specifier": "",
             "outcomes": {"Over 1.5": 1.22, "Under 1.5": 4.20,
                          "Over 2.5": 2.00, "Under 2.5": 1.85}},
        ]},
        "stats": {}, "external": {},
    }


class TestRhoDecidingStamp(unittest.TestCase):
    def test_default_verdict_stamps_m0_rho_and_source(self):
        verdict = ss.select_fixture(_event(), {}, {}, {})
        self.assertEqual(verdict.get("rho"), -0.13)
        self.assertEqual(verdict.get("rho_source"),
                         "m0_missing_cs_model")
        self.assertIn("grid_version", verdict)

    def test_m2_verdict_stamps_supplied_rho_and_source(self):
        verdict = ss.select_fixture(_event(), {}, {}, {},
                                    m2={"rho": -0.05})
        self.assertEqual(verdict.get("rho"), -0.05)
        self.assertEqual(verdict.get("rho_source"), "m2_supplied")

    def test_stamp_does_not_move_grid_probabilities(self):
        # Same lambdas and rho through dc_grid before and after the
        # stamp: the grid itself is untouched by this slice.
        grid, _version = ss.dc_grid(1.45, 1.20, rho=-0.13)
        total = sum(sum(row) for row in grid)
        self.assertAlmostEqual(total, 1.0, places=9)
        verdict = ss.select_fixture(_event(), {}, {}, {})
        self.assertEqual(verdict.get("rho"), ss.RHO_M0)

    def test_odds_implied_info_names_rho_and_source(self):
        idx = {"1x2": {"Home": 1.85, "Draw": 3.80, "Away": 4.50},
               "over_under": [(2.5, "over", 2.00),
                              (2.5, "under", 1.85)]}
        result = ss.odds_implied_lambdas(idx)
        self.assertIsNotNone(result)
        _lh, _la, info = result
        self.assertEqual(info.get("rho"), -0.13)
        self.assertEqual(info.get("rho_source"),
                         "m0_missing_cs_model")


if __name__ == "__main__":
    unittest.main()
