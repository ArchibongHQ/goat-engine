"""Lane 211: the league base-rate floor must not fence 3 odds.

Replay of 25 Dec 2026, generation 2026-12-25-main-134957-470e9ec4.
The admitted Tier 1 pool held three legs whose maximum combined
odds were 2.2491, so 3 odds and 3.0 Odds Enhanced shipped empty
and the Free Trial code did not exist. Two green-evidence legs
were excluded only because Algeria Ligue 2 carries a multi-season
Over 1.5 base rate of 68.6 percent against a 70 percent floor:
JS Djidjel against MO Bejaia, full-time Over 1.5 at 1.55 with
combined expected goals 2.50, itself an Arbiter final in that
exact market, and ESM Kolea against JSM Tiaret at 1.39 with
combined expected goals 3.04. With Al Zawraa against AL Karma
at 1.45 and combined expected goals 2.56 the lawful set combines
to 3.124, inside the 3.00 to below 4.00 band, joint model chance
41.4 percent. All three fixtures are senior, not thin data, and
priced in the fresh packet.

Peter rule: named Tier A and Tier B leagues are slip-builder
priority only, every other league is neutral, and no league is
demoted or excluded without goal-rich research and his approval.
A league base rate may penalty-rank a leg inside the pool and
print as a label. It must never fence the leg out.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import slip_builder as sb  # noqa: E402
import three_odds_optimizer as opt  # noqa: E402

BUILD = {"rollover_guard": True, "admit_band_c": True,
         "target": 3.0, "ceiling": 4.0, "cap": 5,
         "joint_floor": 0.25, "product_floor": 3.0,
         "fifth_key": "p_model_pct", "fifth_min": 70.0,
         "optimizer": {"min_legs": 2, "search_pool": 24,
                       "price_gap_max_pts": 25.0}}


def rated(eid, odds, p_model, league_status, xg_band="acceptable"):
    return {"eventId": eid, "home": "Home " + eid,
            "away": "Away " + eid, "league": "Ligue 2",
            "kickoff_wat": "2026-12-25T15:00:00+01:00",
            "ft_over15_odds": odds, "over25_odds": 2.40,
            "market_band": "C", "xg_band": xg_band,
            "league_status": league_status, "shape_pass": True,
            "c_hat": p_model + 2.8, "p_model_pct": p_model,
            "p_market_pct": round(100.0 / odds - 3.0, 1),
            "thin_data": False, "tier1_labels": [],
            "tier1_penalty_pts": 0.0}


# The three lawful legs from the 25 Dec 2026 fresh packet.
AL_ZAWRAA = rated("sr:match:77872564", 1.45, 72.9,
                  "no_rate_strict_tier")
JS_DJIDJEL = rated("sr:match:77973518", 1.55, 71.7,
                   "excluded_below_floor")
ESM_KOLEA = rated("sr:match:esm-kolea", 1.39, 79.2,
                  "excluded_below_floor", xg_band="strong")


class TestLeagueFloorRanksNeverFences(unittest.TestCase):
    def test_below_floor_league_leg_passes_gate_with_label(self):
        for leg in (JS_DJIDJEL, ESM_KOLEA):
            ok, why = sb._tier1_gates(
                dict(leg), BUILD, False, False, None, None)
            self.assertTrue(
                ok, "league floor fenced %s: %s"
                % (leg["eventId"], why))

    def test_below_floor_label_penalty_ranks_inside_pool(self):
        leg = dict(JS_DJIDJEL)
        ok, _why = sb._tier1_gates(
            leg, BUILD, False, False, None, None)
        self.assertTrue(ok)
        self.assertTrue(leg.get("league_below_floor_label"))
        self.assertGreater(leg.get("tier1_penalty_pts") or 0.0, 0.0)

    def test_today_lawful_set_reaches_band(self):
        pool = [dict(AL_ZAWRAA), dict(JS_DJIDJEL), dict(ESM_KOLEA)]
        for leg in pool:
            ok, why = sb._tier1_gates(
                leg, BUILD, False, False, None, None)
            self.assertTrue(ok, why)
        result = opt.optimize(pool, BUILD)
        self.assertTrue(result["book"], result)
        self.assertEqual(result["leg_count"], 3)
        self.assertAlmostEqual(result["product"], 3.124, places=3)
        self.assertGreaterEqual(result["product"], 3.0)
        self.assertLess(result["product"], 4.0)

    def test_green_evidence_gate_still_fences(self):
        # Combined expected goals below 2.5 is the green-flag
        # evidence definition and stays a gate. Only the league
        # demotion fence is removed.
        leg = rated("xg-reject", 1.55, 71.7,
                    "excluded_below_floor", xg_band="reject")
        ok, why = sb._tier1_gates(
            leg, BUILD, False, False, None, None)
        self.assertFalse(ok)
        self.assertEqual(why, "xg_reject")

    def test_thin_and_unpriced_still_fence(self):
        leg = dict(JS_DJIDJEL)
        ok, why = sb._tier1_gates(
            leg, BUILD, True, False, None, None)
        self.assertFalse(ok)
        self.assertEqual(why, "thin_data")
        leg = dict(JS_DJIDJEL, ft_over15_odds=None)
        ok, why = sb._tier1_gates(
            leg, BUILD, False, False, None, None)
        self.assertFalse(ok)
        self.assertEqual(why, "over15_unpriced")


if __name__ == "__main__":
    unittest.main()
