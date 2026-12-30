"""D32: split/form bonus narrowed, combined ranking cap 2."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
import three_odds_optimizer as opt


# rule-map: D32 effect=rank lines=3
def leg(eid="A", thin_data=False, slip_eligible=True,
        home_over15_rate=90.0, away_over15_rate=90.0,
        recent_goals_per_match=3.5):
    # rule-map: D32 effect=rank lines=12
    return {
        "eventId": eid,
        "ft_over15_odds": 1.45,
        "odds": 1.45,
        "c_hat": 80.0,
        "confidence": 80.0,
        "p_model_pct": 80.0,
        "p_market_pct": 66.0,
        "home_over15_rate": home_over15_rate,
        "away_over15_rate": away_over15_rate,
        "recent_goals_per_match": recent_goals_per_match,
        "thin_data": thin_data,
        "slip_eligible": slip_eligible,
    }


class SplitFormBonusTest(unittest.TestCase):
    def test_agreement_plus_split_form_capped_at_two_total(self):
        cfg = dict(opt.DEFAULTS)
        plain = leg(home_over15_rate=None, away_over15_rate=None,
                    recent_goals_per_match=None)
        base, _ = opt._leg_score(plain, cfg, set(), None, None)
        split_only, _ = opt._leg_score(leg(), cfg, set(), None, None)
        agreement_only, _ = opt._leg_score(
            plain, cfg, {"A"}, None, None)
        both, _ = opt._leg_score(leg(), cfg, {"A"}, None, None)
        self.assertEqual(split_only - base, 2.0)
        self.assertEqual(agreement_only - base, 2.0)
        self.assertEqual(both - base, 2.0)

    def test_bonus_never_changes_probability_odds_or_joint(self):
        pool = [leg("A"), leg("B"), leg("C")]
        before = copy.deepcopy(pool)
        result = opt.optimize(pool, {}, agreement_ids={"A", "B", "C"})
        self.assertTrue(result["book"], result)
        self.assertEqual(pool, before)
        self.assertAlmostEqual(result["product"], 1.45 ** 3)
        self.assertAlmostEqual(result["joint"], 0.8 ** 3)
        for row in result["legs"]:
            self.assertEqual(row["c_hat"], 80.0)
            self.assertEqual(row["p_model_pct"], 80.0)
            self.assertEqual(row["odds"], 1.45)

    def test_bonus_never_rescues_ineligible_leg(self):
        cfg = dict(opt.DEFAULTS)
        # rule-map: D32 effect=rank lines=6
        self.assertEqual(
            opt.leg_reject_reason(leg(thin_data=True), cfg),
            "thin_data")
        self.assertEqual(
            opt.leg_reject_reason(leg(slip_eligible=False), cfg),
            "gate_blocked")


if __name__ == "__main__":
    unittest.main()
