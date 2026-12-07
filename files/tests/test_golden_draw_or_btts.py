"""Golden test for draw_or_btts, the 18th whitelist family.

Landed 7 Dec 2026 (closeout/market-unlock, issue #3). Priced by the
wide engine (batch 6) only; the narrow drivers record it as not priced
there. Staged proof (unlock-core, 118 fixtures): 136 candidates, edge
range +/-19.1, 1 pick.

Arms:
  A. Union formula: P(Draw ∪ BTTS) = P(Draw) + P(BTTS) − P(Draw ∩ BTTS)
     over a Poisson grid; Yes + No = 1; the union is a probability.
  B. Verifier re-derivation: rederive_probability("draw_or_btts", ...)
     returns the same grid union from the verifier's own lambdas, for
     Yes and No, and refuses a non-Yes/No outcome.
  C. Merge mapping: _infer_family("Draw Or GG/NG", ...) is draw_or_btts
     (not btts, not result_and_totals); normalise_verdict derives it
     for a null-family selection with no cut problem.
  D. Under-direction: a Draw Or GG/NG "No" is Under-direction (BTTS No
     is an Under-direction outcome, rule 17); "Yes" is not.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import goat_merge as gm  # noqa: E402
import goat_verifier_rederive as gvr  # noqa: E402


def _poisson_pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _grid_union(lam_h, lam_a, max_goals=12):
    """P(Draw) + P(BTTS) - P(Draw and BTTS) over a Poisson grid."""
    pd_grid = btts = joint = 0.0
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            p = _poisson_pmf(h, lam_h) * _poisson_pmf(a, lam_a)
            if h == a:
                pd_grid += p
            if h >= 1 and a >= 1:
                btts += p
                if h == a:
                    joint += p
    return pd_grid, btts, joint, pd_grid + btts - joint


def _record():
    """Synthetic enrichment record with halves data (n=5, no xG)."""
    return {
        "league": "Test League",
        "goal_timing_halves": {
            "home": {"avg_1h_goals_for": 0.7, "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_for": 0.8, "avg_2h_goals_against": 0.6,
                     "matches": 5},
            "away": {"avg_1h_goals_for": 0.6, "avg_1h_goals_against": 0.7,
                     "avg_2h_goals_for": 0.5, "avg_2h_goals_against": 0.8,
                     "matches": 5},
        },
    }


_LEAGUE_MEANS = {"__global__": (0.7, 0.7), "Test League": (0.7, 0.7)}


class TestGoldenDrawOrBtts(unittest.TestCase):
    def test_union_formula(self):
        for lam_h, lam_a in ((1.4, 1.1), (0.8, 0.8), (2.2, 0.9)):
            pd_grid, btts, joint, p_yes = _grid_union(lam_h, lam_a)
            self.assertGreater(pd_grid, 0.0)
            self.assertGreater(btts, 0.0)
            self.assertGreaterEqual(joint, 0.0)
            self.assertLessEqual(joint, min(pd_grid, btts))
            self.assertGreater(p_yes, 0.0)
            self.assertLess(p_yes, 1.0)
            # Yes + No = 1 by construction.
            self.assertAlmostEqual(p_yes + (1.0 - p_yes), 1.0)
            # The union exceeds each part and is below their sum.
            self.assertGreater(p_yes, pd_grid)
            self.assertGreater(p_yes, btts)
            self.assertLess(p_yes, pd_grid + btts)

    def test_verifier_rederives_grid_union(self):
        rec = _record()
        totals = gvr.total_lambdas(rec, _LEAGUE_MEANS)
        self.assertIsNotNone(totals, "synthetic record must yield lambdas")
        lam_h, lam_a, _source, _n = totals
        _pd, _b, _j, p_yes = _grid_union(lam_h, lam_a)
        p, desc = gvr.rederive_probability(
            "draw_or_btts", "Draw Or GG/NG", "Yes", "", None, rec,
            _LEAGUE_MEANS, 10.0, "Home", "Away")
        self.assertIsNotNone(p, desc)
        self.assertAlmostEqual(p, p_yes, delta=0.001,
                               msg="verifier Yes must equal the grid union")
        p_no, _ = gvr.rederive_probability(
            "draw_or_btts", "Draw Or GG/NG", "No", "", None, rec,
            _LEAGUE_MEANS, 10.0, "Home", "Away")
        self.assertAlmostEqual(p_no, 1.0 - p_yes, delta=0.001)
        p_bad, why = gvr.rederive_probability(
            "draw_or_btts", "Draw Or GG/NG", "Maybe", "", None, rec,
            _LEAGUE_MEANS, 10.0, "Home", "Away")
        self.assertIsNone(p_bad)
        self.assertIn("not Yes/No", why)

    def test_verifier_infer_family(self):
        self.assertEqual(gvr.infer_family("Draw Or GG/NG"), "draw_or_btts")
        self.assertEqual(gvr.infer_family("Draw Or GG/NG", "Yes"),
                         "draw_or_btts")
        # The neighbouring OR markets still map to result_and_totals.
        self.assertEqual(gvr.infer_family("Home Team Or GG/NG"),
                         "result_and_totals")
        self.assertEqual(gvr.infer_family("GG/NG"), "btts")

    def test_merge_infer_family(self):
        self.assertEqual(gm._infer_family("Draw Or GG/NG", "Yes"),
                         "draw_or_btts")
        self.assertEqual(gm._infer_family("Draw Or GG/NG", "No"),
                         "draw_or_btts")
        self.assertEqual(gm._infer_family("GG/NG", "Yes"), "btts")

    def test_merge_derives_draw_or_btts(self):
        ef = {f: {"combined_score": 10.0, "selected": f == "draw_or_btts"}
              for f in sorted(gm.WHITELIST_FAMILIES)}
        v = {
            "eventId": "sr:match:1", "home": "A", "away": "B",
            "verdict": "SELECTION", "market": "Draw Or GG/NG",
            "outcome": "Yes", "odds": 1.9, "market_family": None,
            "confidence": 60.0, "raw_prob": 55.0,
            "implied_prob": 50.0, "value_edge": 10.0, "raw_edge": 5.0,
            "evaluated_families": ef,
        }
        ev = {"eventId": "sr:match:1",
              "odds": {"markets": [{"name": "Draw Or GG/NG",
                                    "outcomes": {"Yes": 1.9, "No": 1.9}}]}}
        res = gm.normalise_verdict(v, ev, {})
        self.assertEqual(v.get("market_family"), "draw_or_btts")
        self.assertEqual([p for p in res["problems"] if "cut family" in p], [])

    def test_under_direction(self):
        self.assertTrue(gvr.is_under_direction(
            "draw_or_btts", "Draw Or GG/NG", "No"))
        self.assertFalse(gvr.is_under_direction(
            "draw_or_btts", "Draw Or GG/NG", "Yes"))


if __name__ == "__main__":
    unittest.main()
