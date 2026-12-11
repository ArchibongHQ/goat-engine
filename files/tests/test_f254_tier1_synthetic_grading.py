#!/usr/bin/env python3
"""F-254 (10 Dec 2026): Tier-1 "3 odds" slip (and composite-slip copies
of its legs) stay "pending" in scores.json although every result is
known — synthetic legs carry market_family null, so the grader returns
not_gradeable.

The 9 Dec board, verbatim from the finding (slips.json vs results.json):
  "3 odds" legs (all market "Over/Under", outcome "Over 1.5",
  specifier "total=1.5", market_id "18", sourced_from
  "tier1_calibrated_pool", market_family null):
    sr:match:74166082 Lens v Bodoe/Glimt        4-0  -> W
    sr:match:72340150 Southampton v Burnley     1-1  -> W
    sr:match:75911702 Bengaluru Utd v Shillong  1-0  -> L (the killer)
    sr:match:73577212 Psim Yogyakarta v Sleman  2-1  -> W
    sr:match:73093216 Palermo v Cremonese       2-2  -> W
  Expected: "3 odds" 4W/1L, slip verdict L (not pending).
  The same three legs copied into "1000 odds" (Lens, Southampton,
  Bengaluru: W, W, L) make its true tally 13W/9L of 22, verdict L.
  Headline numbers are unaffected (overall picks grade from verdicts,
  91W/49L) — this test pins the slip tallies only.

Two fixes, either of which closes the finding; both landed:
  (a) _tier1_synthetic_leg now stamps market_family "totals" on the
      leg at slip-build time, so the existing totals branch grades it;
  (b) grade_goat_pick falls back to totals for a null-family leg on
      market 18 with an Over/Under X.5 outcome, so already-written
      boards (like 9 Dec) grade on re-score too. The fallback never
      guesses any other family.

Run targeted only:
    cd files && python3 -m unittest tests.test_f254_tier1_synthetic_grading -v
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

import grading
import scoring
from slip_builder import _tier1_synthetic_leg

# The 9 Dec "3 odds" legs, as slips.json wrote them (market_family null).
TIER1 = [
    ("sr:match:74166082", "Lens", "Bodoe/Glimt", 4, 0, "W"),
    ("sr:match:72340150", "Southampton", "Burnley", 1, 1, "W"),
    ("sr:match:75911702", "FC Bengaluru United", "Shillong Lajong FC", 1, 0, "L"),
    ("sr:match:73577212", "Psim Yogyakarta", "PSS Sleman", 2, 1, "W"),
    ("sr:match:73093216", "Palermo FC", "US Cremonese", 2, 2, "W"),
]


def _as_written_leg(event_id, home, away):
    """A Tier-1 synthetic leg exactly as the 9 Dec slips.json wrote it."""
    return {"eventId": event_id, "home": home, "away": away,
            "league": "Test League", "market": "Over/Under",
            "market_id": "18", "market_family": None,
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.30, "sourced_from": "tier1_calibrated_pool"}


def _result(event_id, home, away, hg, ag):
    return {"eventId": event_id, "home": home, "away": away,
            "league": "Test League",
            "kickoff_wat": "2026-12-09T15:00:00Z",
            "home_score": hg, "away_score": ag,
            "ht_home": None, "ht_away": None,
            "status": "Ended", "counts": {}}


def _results_by_id():
    return {eid: _result(eid, h, a, hg, ag)
            for eid, h, a, hg, ag, _ in TIER1}


class TestTier1SyntheticLegFamily(unittest.TestCase):
    def test_builder_stamps_totals_family(self):
        v = {"evaluated_families": {"totals": {"combined_score": 70.0}},
             "level": "Senior", "kickoff_wat": "2026-12-09 15:00:00+01:00",
             "early_pass_done": False}
        r = {"eventId": "sr:match:74166082", "home": "Lens",
             "away": "Bodoe/Glimt", "league": "Test League",
             "p_model_pct": 87.9, "p_market_pct": 75.0, "c_hat": 75.9,
             "band_gap": -3.8, "band_label": "70-80",
             "lam_h": 1.8, "lam_a": 1.1, "lam_book": 1.5,
             "combined_xg": 3.0, "xg_band": "high", "xg_source": "test",
             "market_band": "A", "over25_odds": 1.9,
             "disagree": False, "disagree_pts": 0.0, "shape_pass": True,
             "league_status": "ok", "league_over15_prior": 0.75,
             "ft_over15_odds": 1.30}
        leg = _tier1_synthetic_leg(v, r)
        self.assertEqual(leg["market_family"], "totals")
        self.assertEqual(leg["market_id"], "18")
        self.assertEqual(leg["specifier"], "total=1.5")
        self.assertEqual(leg["outcome"], "Over 1.5")


class TestTier1Grading9Dec(unittest.TestCase):
    def test_as_written_null_family_legs_grade(self):
        # The fallback: null family + market 18 + Over 1.5 grades as totals.
        results = _results_by_id()
        for eid, h, a, hg, ag, expected in TIER1:
            grade = grading.grade_goat_pick(
                _as_written_leg(eid, h, a), results[eid])
            self.assertEqual(grade["outcome"], expected,
                             (eid, grade))

    def test_as_built_totals_family_legs_grade(self):
        results = _results_by_id()
        for eid, h, a, hg, ag, expected in TIER1:
            leg = dict(_as_written_leg(eid, h, a), market_family="totals")
            grade = grading.grade_goat_pick(leg, results[eid])
            self.assertEqual(grade["outcome"], expected, (eid, grade))

    def test_null_family_exact_name_market_grades(self):
        # Exact-name resolver (11 Dec settlement): a null-family 1X2
        # leg resolves by exact market name and grades. Unknown
        # tagless markets still raise NoGradingRuleError (D-12).
        graded = grading.grade_goat_pick(
            {"eventId": "sr:match:74166082", "market": "1X2",
             "market_id": "1", "market_family": None,
             "specifier": "", "outcome": "Home", "odds": 1.30},
            _results_by_id()["sr:match:74166082"])
        self.assertIn(graded["outcome"], ("W", "L", "P"))
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                {"eventId": "sr:match:74166082", "market": "Something",
                 "market_id": "999", "market_family": None,
                 "specifier": "", "outcome": "Home", "odds": 1.30},
                _results_by_id()["sr:match:74166082"])


class TestTier1SlipTallies9Dec(unittest.TestCase):
    def test_three_odds_4w_1l_verdict_L(self):
        legs = [_as_written_leg(eid, h, a) for eid, h, a, _, _, _ in TIER1]
        doc = {"slips": [{"name": "3 odds", "legs": legs}]}
        out = scoring.score_slips(doc, _results_by_id())
        stats = out["3 odds"]["stats"]
        self.assertEqual(stats["n_graded"], 5)
        self.assertEqual(stats["n_win"], 4)
        self.assertEqual(stats["n_loss"], 1)
        self.assertEqual(stats["slip_verdict"], "L")

    def test_thousand_odds_13w_9l_verdict_L(self):
        # The 3 synthetic legs copied into 1000 odds (W, W, L) plus
        # 19 settled 1X2 legs (11 W, 8 L) = 22 graded, 13W/9L.
        legs = [_as_written_leg(eid, h, a)
                for eid, h, a, _, _, _ in TIER1[:3]]
        results = _results_by_id()
        for i in range(19):
            eid = "sr:match:900%03d" % i
            home_wins = i < 11
            legs.append({"eventId": eid, "home": "H%d" % i, "away": "A%d" % i,
                         "league": "Test League", "market": "1X2",
                         "market_id": "1", "market_family": "1x2",
                         "specifier": "", "outcome": "Home", "odds": 1.50})
            results[eid] = _result(eid, "H%d" % i, "A%d" % i,
                                   2 if home_wins else 0, 0 if home_wins else 1)
        doc = {"slips": [{"name": "1000 odds", "legs": legs}]}
        out = scoring.score_slips(doc, results)
        stats = out["1000 odds"]["stats"]
        self.assertEqual(stats["n_graded"], 22)
        self.assertEqual(stats["n_win"], 13)
        self.assertEqual(stats["n_loss"], 9)
        self.assertEqual(stats["slip_verdict"], "L")
