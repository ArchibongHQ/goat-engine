#!/usr/bin/env python3
"""Focused tests for D8 slip honesty (slip_honesty.py).

Run from the slice staging dir:
    python3 -m unittest test_slip_honesty -v
Stdlib only; synthetic legs throughout — no live files, no booking.
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_honesty as h


def leg(event, confidence=None, raw_prob=None, odds=1.50, edge=5.0,
        market="Over/Under", outcome="Over 1.5", market_id="5",
        combined_score=60.0):
    out = {"eventId": event, "market": market, "outcome": outcome,
           "odds": odds, "market_id": market_id,
           "kickoff_wat": "2026-12-03 12:00:00+01:00",
           "combined_score": combined_score}
    if confidence is not None:
        out["confidence"] = confidence
    if raw_prob is not None:
        out["raw_prob"] = raw_prob
    out["score_breakdown"] = {"edge": edge}
    return out


FAKE_CONSENSUS = {
    "fixtures": {
        "E1": {"n_books": 5,
               "fair_probs": {"Home": 0.50, "Draw": 0.25, "Away": 0.25},
               "fair_odds": {"Home": 2.00, "Draw": 4.00, "Away": 4.00}},
        "E2": {"n_books": 5,
               "fair_probs": {"Home": 0.50, "Draw": 0.25, "Away": 0.25},
               "fair_odds": {"Home": 2.00, "Draw": 4.00, "Away": 4.00}},
    },
    "method": "test", "source": "test", "date": "2026-12-03",
    "min_books": 2,
}


class TestLegClaimedProb(unittest.TestCase):
    def test_confidence_preferred_over_raw_prob(self):
        self.assertAlmostEqual(h.leg_claimed_prob(
            leg("E1", confidence=70.0, raw_prob=80.0)), 0.70)

    def test_raw_prob_fallback(self):
        self.assertAlmostEqual(h.leg_claimed_prob(
            leg("E1", raw_prob=65.0)), 0.65)

    def test_unpriced_when_neither(self):
        self.assertIsNone(h.leg_claimed_prob(leg("E1")))
        self.assertIsNone(h.leg_claimed_prob({}))

    def test_out_of_range_is_unpriced(self):
        self.assertIsNone(h.leg_claimed_prob(leg("E1", confidence=0.0)))
        self.assertIsNone(h.leg_claimed_prob(leg("E1", confidence=101.0)))


class TestNormalMachinery(unittest.TestCase):
    def test_phi_known_values(self):
        self.assertAlmostEqual(h._phi(0.0), 0.5)
        self.assertAlmostEqual(h._phi(1.96), 0.975, places=3)
        self.assertAlmostEqual(h._phi(-1.96), 0.025, places=3)

    def test_phi_inv_known_values(self):
        self.assertAlmostEqual(h._phi_inv(0.5), 0.0, places=6)
        self.assertAlmostEqual(h._phi_inv(0.975), 1.96, places=2)
        self.assertAlmostEqual(h._phi_inv(0.025), -1.96, places=2)
        self.assertAlmostEqual(h._phi_inv(0.70), 0.5244, places=3)

    def test_phi_inv_roundtrip(self):
        for p in (0.05, 0.2, 0.5, 0.8, 0.95, 0.99):
            # Acklam's approximation carries ~1e-6 error at the tails.
            self.assertAlmostEqual(h._phi(h._phi_inv(p)), p, places=5)


class TestCopula(unittest.TestCase):
    def test_rho_zero_is_product(self):
        probs = [0.7, 0.65, 0.8]
        expected = 0.7 * 0.65 * 0.8
        self.assertAlmostEqual(h.copula_all_win(probs, 0.0), expected,
                               places=9)

    def test_positive_rho_raises_joint_for_high_probs(self):
        probs = [0.7, 0.7, 0.7]
        prod = 0.7 ** 3
        joint = h.copula_all_win(probs, 0.05)
        self.assertGreater(joint, prod)

    def test_single_leg_is_itself(self):
        self.assertAlmostEqual(h.copula_all_win([0.7], 0.05), 0.7,
                               places=4)
        self.assertAlmostEqual(h.copula_all_win([0.7], 0.0), 0.7)

    def test_empty_is_none(self):
        self.assertIsNone(h.copula_all_win([], 0.05))


class TestHonestHitRate(unittest.TestCase):
    def test_claimed_is_independence_product(self):
        legs = [leg("E1", confidence=70.0), leg("E2", confidence=80.0)]
        est = h.honest_hit_rate(legs, shrink=0.0, haircut_per_leg=0.0,
                                rho=0.0)
        self.assertAlmostEqual(est["claimed"], 0.56)
        self.assertAlmostEqual(est["honest"], 0.56)
        self.assertEqual(est["n_priced"], 2)
        self.assertEqual(est["n_unpriced"], 0)

    def test_honest_below_claimed_without_correlation(self):
        # With rho = 0 the shrink is the only correction and honest
        # must sit below claimed.
        legs = [leg(f"E{i}", confidence=70.0, odds=1.45) for i in range(5)]
        est = h.honest_hit_rate(legs, rho=0.0)
        self.assertLess(est["honest"], est["claimed"])
        self.assertLess(est["honest"], est["shrunk_product"])

    def test_correlation_lifts_honest_for_short_odds_legs(self):
        # Documented direction: positive correlation RAISES P(all win)
        # for p > 0.5 legs, so with the default rho the honest estimate
        # can exceed the independence-product claim even though the
        # shrink pulls each leg down. The flag is driven by the
        # overconfidence shrink + haircut, not by correlation.
        legs = [leg(f"E{i}", confidence=70.0, odds=1.45) for i in range(5)]
        est = h.honest_hit_rate(legs)
        self.assertGreater(est["honest"], est["claimed"])
        self.assertGreater(est["shrunk_product"], 0.70 ** 5)

    def test_haircut_grows_with_leg_count(self):
        one = [leg("E1", confidence=70.0, odds=1.45)]
        five = [leg(f"E{i}", confidence=70.0, odds=1.45)
                for i in range(5)]
        e1 = h.honest_hit_rate(one, shrink=0.0, rho=0.0)
        e5 = h.honest_hit_rate(five, shrink=0.0, rho=0.0)
        # haircut is (1-h)^(n-1): five legs lose ~4x the one-leg rate
        self.assertAlmostEqual(e1["honest"], 0.70, places=6)
        self.assertAlmostEqual(e5["honest"],
                               0.70 ** 5 * (1 - 0.005) ** 4, places=6)

    def test_shrink_pulls_toward_market_anchor(self):
        # claim 90% at odds 2.00 (market anchor 50%): shrink must pull
        # the leg well below its claim
        legs = [leg("E1", confidence=90.0, odds=2.00)]
        est = h.honest_hit_rate(legs, shrink=0.2, haircut_per_leg=0.0,
                                rho=0.0)
        self.assertAlmostEqual(est["honest"], 0.8 * 0.9 + 0.2 * 0.5)

    def test_unpriced_legs_counted_not_guessed(self):
        legs = [leg("E1", confidence=70.0), leg("E2"),
                leg("E3", raw_prob=80.0)]
        est = h.honest_hit_rate(legs, shrink=0.0, haircut_per_leg=0.0,
                                rho=0.0)
        self.assertEqual(est["n_priced"], 2)
        self.assertEqual(est["n_unpriced"], 1)
        self.assertAlmostEqual(est["claimed"], 0.56)

    def test_all_unpriced_is_unpriced(self):
        est = h.honest_hit_rate([leg("E1"), leg("E2")])
        self.assertIsNone(est["claimed"])
        self.assertIsNone(est["honest"])
        self.assertEqual(est["status"], "unpriced")

    def test_empty_slip(self):
        est = h.honest_hit_rate([])
        self.assertIsNone(est["claimed"])
        self.assertEqual(est["n_legs"], 0)


class TestAccaGap(unittest.TestCase):
    def test_honest_slip_does_not_flag(self):
        legs = [leg(f"E{i}", confidence=70.0, odds=1.45)
                for i in range(5)]
        gap = h.acca_gap(legs, combined_odds=1.45 ** 5)
        self.assertFalse(gap["flag"])
        # With the default rho the honest estimate exceeds the claim
        # (correlation lift), so the ratio sits below 1 here.
        self.assertLess(gap["ratio"], 1.5)

    def test_wildly_overconfident_slip_flags(self):
        # claims of 90% at odds 2.00 across 5 legs: claimed/honest
        # must clear the 1.5 flag ratio
        legs = [leg(f"E{i}", confidence=90.0, odds=2.00)
                for i in range(5)]
        gap = h.acca_gap(legs, combined_odds=2.00 ** 5)
        self.assertTrue(gap["flag"])
        self.assertGreaterEqual(gap["ratio"], 1.5)

    def test_implied_gap_reported(self):
        legs = [leg("E1", confidence=70.0, odds=1.45),
                leg("E2", confidence=80.0, odds=1.30)]
        gap = h.acca_gap(legs, combined_odds=1.45 * 1.30)
        self.assertAlmostEqual(gap["implied_prob"], 1.0 / (1.45 * 1.30))
        self.assertAlmostEqual(gap["implied_gap_pp"],
                               (0.56 - gap["implied_prob"]) * 100)

    def test_unpriced_gap_never_flags(self):
        gap = h.acca_gap([leg("E1"), leg("E2")])
        self.assertFalse(gap["flag"])
        self.assertIsNone(gap["ratio"])


class TestWinsorize(unittest.TestCase):
    def test_extreme_edge_capped(self):
        edges = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 100.0]
        capped, lo, hi = h.winsorize_edges(edges)
        self.assertLess(capped[-1], 100.0)
        self.assertEqual(capped[-1], hi)
        # two-sided winsorization also lifts the low tail to the
        # 5th-percentile cap
        self.assertEqual(capped[0], lo)
        self.assertGreater(lo, 1.0)

    def test_small_lists_unchanged_shape(self):
        capped, lo, hi = h.winsorize_edges([5.0])
        self.assertEqual(capped, [5.0])
        self.assertIsNone(lo)

    def test_percentile_interpolation(self):
        self.assertAlmostEqual(h._percentile([0.0, 10.0], 50), 5.0)
        self.assertAlmostEqual(h._percentile([0.0, 10.0, 20.0], 25), 5.0)


class TestRobustSlipEdge(unittest.TestCase):
    def test_one_leg_dominates(self):
        legs = [leg("E1", edge=50.0)] + [leg(f"E{i}", edge=1.0)
                                         for i in range(2, 6)]
        out = h.robust_slip_edge(legs)
        self.assertTrue(out["dominated"])
        self.assertAlmostEqual(out["top_leg_share"], 50.0 / 54.0)
        self.assertLess(out["loo_mean_edge"], out["mean_edge"])
        self.assertEqual(out["top_leg"]["eventId"], "E1")

    def test_balanced_slip_not_dominated(self):
        legs = [leg(f"E{i}", edge=5.0) for i in range(5)]
        out = h.robust_slip_edge(legs)
        self.assertFalse(out["dominated"])
        self.assertAlmostEqual(out["top_leg_share"], 0.2)
        self.assertAlmostEqual(out["mean_edge"], 5.0)
        self.assertAlmostEqual(out["winsorized_mean_edge"], 5.0)

    def test_winsorized_mean_below_raw_mean_with_outlier(self):
        legs = [leg("E1", edge=100.0)] + [leg(f"E{i}", edge=2.0)
                                          for i in range(2, 11)]
        out = h.robust_slip_edge(legs)
        self.assertLess(out["winsorized_mean_edge"], out["mean_edge"])

    def test_empty_slip(self):
        out = h.robust_slip_edge([])
        self.assertIsNone(out["mean_edge"])
        self.assertFalse(out["dominated"])

    def test_single_leg_never_dominated(self):
        out = h.robust_slip_edge([leg("E1", edge=50.0)])
        self.assertFalse(out["dominated"])
        self.assertIsNone(out["loo_mean_edge"])


class TestRankEdgeWinsorized(unittest.TestCase):
    def test_extreme_leg_still_first_but_capped(self):
        legs = [leg("E1", edge=100.0, combined_score=10.0)] + \
               [leg(f"E{i}", edge=5.0, combined_score=90.0)
                for i in range(2, 6)]
        ranked = h.rank_edge_winsorized(legs)
        # the 100-edge leg is capped to the 95th percentile of this
        # pool, which is still above 5, so it stays first — but its
        # margin over the pack is the cap, not 100
        self.assertEqual(ranked[0]["eventId"], "E1")
        capped, _lo, hi = h.winsorize_edges([100.0, 5.0, 5.0, 5.0, 5.0])
        self.assertLess(hi, 100.0)

    def test_tie_break_by_combined_score(self):
        a = leg("EA", edge=5.0, combined_score=80.0)
        b = leg("EB", edge=5.0, combined_score=90.0)
        ranked = h.rank_edge_winsorized([a, b])
        self.assertEqual(ranked[0]["eventId"], "EB")


class TestConsensusScreen(unittest.TestCase):
    def test_above_consensus_flagged(self):
        # fair Home 2.00; SportyBet 2.30 is +15% -> above threshold
        legs = [leg("E1", odds=2.30, market="1X2", outcome="Home",
                    market_id="1")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["n_above_consensus"], 1)
        self.assertEqual(out["legs"][0]["verdict"], "above_consensus")
        self.assertAlmostEqual(out["legs"][0]["edge"], 0.15)

    def test_below_consensus_flagged(self):
        # fair Home 2.00; SportyBet 1.70 is -15% -> below threshold
        legs = [leg("E1", odds=1.70, market="1X2", outcome="Home",
                    market_id="1")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["n_below_consensus"], 1)
        self.assertEqual(out["legs"][0]["verdict"], "below_consensus")

    def test_in_line_not_flagged(self):
        legs = [leg("E1", odds=2.05, market="1X2", outcome="Home",
                    market_id="1")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["legs"][0]["verdict"], "in_line")
        self.assertEqual(out["n_above_consensus"], 0)
        self.assertEqual(out["n_below_consensus"], 0)

    def test_non_1x2_family_unscreened(self):
        legs = [leg("E1", odds=1.30, market="Over/Under",
                    outcome="Over 1.5", market_id="5")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["legs"][0]["verdict"], "unscreened")
        self.assertEqual(out["legs"][0]["reason"],
                         "no_consensus_mapping")

    def test_half_time_market_rejected_by_id_guard(self):
        # same 1X2 name shape but a non-full-time market id: the P8
        # guard must refuse, not screen
        legs = [leg("E1", odds=2.90, market="1X2", outcome="Home",
                    market_id="7")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["legs"][0]["verdict"], "unscreened")
        self.assertFalse(out["legs"][0]["screen_ran"])

    def test_missing_fixture_unscreened(self):
        legs = [leg("E9", odds=2.30, market="1X2", outcome="Home",
                    market_id="1")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["legs"][0]["reason"], "no_consensus_entry")

    def test_no_consensus_never_blocks(self):
        legs = [leg("E1", odds=2.30, market="1X2", outcome="Home",
                    market_id="1")]
        out = h.screen_slip_consensus(legs, None)
        self.assertEqual(out["status"], "no_consensus")
        self.assertEqual(out["legs"][0]["verdict"], "unscreened")

    def test_dnb_uses_derived_fair_odds(self):
        # DNB Home fair = (pH+pA)/pH = (0.5+0.25)/0.5 = 1.50;
        # SportyBet 1.80 is +20% -> above
        legs = [leg("E1", odds=1.80, market="Draw No Bet",
                    outcome="Home", market_id="10")]
        out = h.screen_slip_consensus(legs, FAKE_CONSENSUS)
        self.assertEqual(out["legs"][0]["verdict"], "above_consensus")
        self.assertAlmostEqual(
            out["legs"][0]["consensus_fair_odds"], 1.50)


class TestHonestyForSlip(unittest.TestCase):
    def test_flags_combined(self):
        # E1 is a consensus outlier above (2.30 vs fair 2.00) as well
        # as overconfident (90% at 2.30) and edge-dominant.
        legs = [leg("E1", confidence=90.0, odds=2.30, edge=50.0,
                    market="1X2", outcome="Home", market_id="1")] + \
               [leg(f"E{i}", confidence=90.0, odds=2.00, edge=1.0)
                for i in range(2, 6)]
        out = h.honesty_for_slip("test_slip", legs,
                                 combined_odds=2.30 * 2.00 ** 4,
                                 consensus=FAKE_CONSENSUS)
        self.assertIn("acca_gap", out["flags"])
        self.assertIn("edge_dominated", out["flags"])
        self.assertIn("consensus_outlier_above", out["flags"])
        self.assertIn("acca_gap", out)
        self.assertIn("robust_edge", out)
        self.assertIn("consensus", out)

    def test_clean_slip_no_flags(self):
        legs = [leg(f"E{i}", confidence=70.0, odds=1.45, edge=5.0)
                for i in range(1, 6)]
        out = h.honesty_for_slip("clean", legs,
                                 combined_odds=1.45 ** 5,
                                 consensus=None)
        self.assertEqual(out["flags"], [])
        self.assertEqual(out["consensus"]["status"], "no_consensus")


if __name__ == "__main__":
    unittest.main()
