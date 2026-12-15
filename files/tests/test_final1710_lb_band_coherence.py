"""Final-1710 audit (15 Dec 2026): stale lb/direction stamps and
band overshoot from cap replacements.

Board evidence: 38/40 stamped selections had lb_ev != lb_chance*odds-1
(5 falsely positive, e.g. El Qanah +0.0528 at 1.43 with lb_chance
0.5455; Halesowen -0.4592 at 2.20 with lb_chance 0.4507), 2 nonsenior
selections had no lb stamp, direction/shrink stamps described the
pre-swap pick, and 100 odds (472.06, band [100,200)) / 1000 odds
(5001.20, band [1000,2000)) overshot after handicap-cap replacements
preserved leg count with higher-odds alternatives.
"""
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)


def verdict(**kw):
    v = {"verdict": "SELECTION", "eventId": "e1", "home": "H",
         "away": "A", "market": "Handicap", "outcome": "Away (0:1)",
         "market_family": "handicap_3way", "odds": 2.2,
         "raw_prob": 44.7, "implied_prob": 40.31, "c_hat": 44.7,
         "confidence": 44.7, "thin_data": False,
         "verdict_data_score": 65.0, "favourite_side": "home",
         "side": None, "opposite_favourite": None, "plus_line": None,
         "lb_chance": 0.4507, "lb_ev": -0.4592,
         "confidence_market_shrunk_pct": 83.3,
         "calibration_effective_w": 0.0}
    v.update(kw)
    return v


class RestampOnNormalise(unittest.TestCase):
    def test_normalise_restamps_lb_direction_and_shrink(self):
        import coherence_gate
        v = verdict()
        coherence_gate.normalise(v)
        self.assertAlmostEqual(v["lb_ev"],
                               v["lb_chance"] * v["odds"] - 1,
                               places=3)
        self.assertNotEqual(v["lb_ev"], -0.4592)
        self.assertEqual(v["side"], "away")
        self.assertTrue(v["opposite_favourite"])
        self.assertTrue(v["plus_line"])
        self.assertAlmostEqual(v["confidence_market_shrunk_pct"],
                               v["implied_prob"], places=2)

    def test_stale_positive_lb_becomes_negative(self):
        import coherence_gate
        v = verdict(market="2nd Half - Total", outcome="Over 0.5",
                    market_family="second_half_goals", odds=1.43,
                    raw_prob=68.3, implied_prob=65.38, c_hat=68.3,
                    lb_chance=0.5455, lb_ev=0.0528)
        coherence_gate.normalise(v)
        self.assertLess(v["lb_ev"], 0)
        self.assertAlmostEqual(v["lb_ev"],
                               v["lb_chance"] * v["odds"] - 1,
                               places=3)

    def test_missing_lb_is_stamped_not_left_missing(self):
        import coherence_gate
        v = verdict(market="Excluded Goals", outcome="2",
                    market_family="excluded_number_of_goals",
                    odds=1.22, raw_prob=79.6, implied_prob=78.6,
                    lb_chance=None, lb_ev=None)
        coherence_gate.normalise(v)
        self.assertIsNotNone(v["lb_ev"])
        self.assertAlmostEqual(v["lb_ev"],
                               v["lb_chance"] * v["odds"] - 1,
                               places=3)


def leg(eid, family, odds, outcome="Away (+1.5)"):
    return {"eventId": eid, "market_family": family,
            "market": "Handicap" if "handicap" in family else family,
            "outcome": outcome, "favourite_side": "home",
            "odds": odds, "story_exact_match": True}


class CapReplacementsRespectBand(unittest.TestCase):
    def test_handicap_cap_preserve_count_never_raises_product(self):
        import doctrine
        legs = [leg(str(i), "asian_handicap", 1.5) for i in range(6)]
        legs += [leg("n%d" % i, "totals", 1.4, "Over 2.5")
                 for i in range(6)]
        alts = [leg("big", "team_totals", 1.97, "Over 1.5"),
                leg("fit", "btts", 1.45, "Yes")]
        out, rec = doctrine.apply_handicap_cap(
            legs, alts, preserve_count=True)
        prod = 1.0
        for l in out:
            prod *= l["odds"]
        before = 1.5 ** 6 * 1.4 ** 6
        self.assertLessEqual(prod, before + 1e-9)
        self.assertNotIn("big", [l["eventId"] for l in out])

    def test_direction_cap_preserve_count_never_raises_product(self):
        import direction_caps as dc
        legs = [leg(str(i), "asian_handicap", 1.5) for i in range(6)]
        alts = [leg("big", "1x2", 3.9, "Home"),
                leg("fit", "draw_no_bet", 1.45, "Home"),
                leg("fit2", "double_chance", 1.4, "Home or Draw"),
                leg("fit3", "team_totals", 1.35, "Over 0.5"),
                leg("fit4", "totals", 1.3, "Over 2.5"),
                leg("fit5", "btts", 1.25, "Yes")]
        out, rec = dc.apply_direction_caps(
            legs, alts, preserve_count=True)
        prod = 1.0
        for l in out:
            prod *= l["odds"]
        self.assertLessEqual(prod, 1.5 ** 6 + 1e-9)
        self.assertNotIn("big", [l["eventId"] for l in out])


if __name__ == "__main__":
    unittest.main()
