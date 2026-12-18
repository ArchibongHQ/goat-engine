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


class ValueRestampAfterRecompute(unittest.TestCase):
    def assert_identities(self, v):
        self.assertAlmostEqual(
            v["ev_value"],
            v["c_hat"] * v["odds"] + v["p_push_pct"] - 100,
            delta=0.25)
        self.assertAlmostEqual(
            v["lb_ev"],
            v["lb_chance"] * v["odds"] + v["p_push"] - 1,
            delta=0.002)
        self.assertEqual(v["negative_ev"], v["ev_value"] < 0)

    def test_ev_value_restamped_after_pick_change(self):
        import coherence_gate
        v = verdict(ev_value=99.0, lb_chance=0.99, lb_ev=0.99,
                    negative_ev=False)
        v.update(market="2nd Half - Total", outcome="Over 0.5",
                 market_family="second_half_goals", odds=1.43,
                 raw_prob=68.3, implied_prob=65.38)
        coherence_gate.normalise(v)
        self.assert_identities(v)
        self.assertNotEqual(v["ev_value"], 99.0)
        self.assertNotEqual(v["lb_ev"], 0.99)

    def test_push_market_restamp_includes_push(self):
        import coherence_gate
        v = verdict(market="Draw No Bet", outcome="Home",
                    market_family="draw_no_bet", odds=1.8,
                    raw_prob=60.0, implied_prob=55.0,
                    p_win=0.48, p_draw=0.20, p_push=0.20,
                    ev_value=99.0, lb_chance=0.99, lb_ev=0.99)
        coherence_gate.normalise(v)
        self.assertGreater(v["p_push"], 0)
        self.assert_identities(v)
        self.assertGreater(
            abs(v["lb_ev"] - (v["lb_chance"] * v["odds"] - 1)), 0.1)

    def test_unpriceable_pick_clears_stamps(self):
        import coherence_gate
        v = verdict(odds=1.0, ev_value=99.0,
                    lb_chance=0.99, lb_ev=0.99)
        coherence_gate.normalise(v)
        self.assertIsNone(v["lb_chance"])
        self.assertIsNone(v["lb_ev"])


class BandCapProduct(unittest.TestCase):
    @staticmethod
    def product(legs):
        out = 1.0
        for item in legs:
            out *= item["odds"]
        return out

    def test_band_slip_product_stays_in_band_after_cap(self):
        import doctrine
        cases = [
            (100, 200,
             [leg("h%d" % i, "asian_handicap", 1.65)
              for i in range(6)]
             + [leg("t%d" % i, "totals", 1.4, "Over 2.5")
                for i in range(6)],
             [leg("big", "btts", 2.5, "Yes"),
              leg("fit", "btts", 1.6, "Yes"),
              leg("fit2", "team_totals", 1.59, "Over 1.5")]),
            (1000, 2000,
             [leg("h%d" % i, "asian_handicap", 1.55)
              for i in range(10)]
             + [leg("t%d" % i, "totals", 1.35, "Over 2.5")
                for i in range(10)],
             [leg("big", "btts", 3.0, "Yes")]
             + [leg("fit%d" % i, "btts", 1.5, "Yes")
                for i in range(3)]),
        ]
        for floor, ceiling, legs, alts in cases:
            with self.subTest(band=(floor, ceiling)):
                self.assertGreaterEqual(self.product(legs), floor)
                self.assertLess(self.product(legs), ceiling)
                out, rec = doctrine.apply_handicap_cap(
                    legs, alts, preserve_count=True)
                self.assertEqual(len(out), len(legs))
                self.assertGreaterEqual(self.product(out), floor)
                self.assertLess(self.product(out), ceiling)
                self.assertNotIn(
                    "big", [item["eventId"] for item in out])
                self.assertTrue(rec["cap_met"])

    def test_band_cap_unmet_is_labelled_not_overshot(self):
        import doctrine
        legs = [leg("h%d" % i, "asian_handicap", 1.65)
                for i in range(6)]
        legs += [leg("t%d" % i, "totals", 1.4, "Over 2.5")
                 for i in range(6)]
        before = self.product(legs)
        out, rec = doctrine.apply_handicap_cap(
            legs, [leg("big", "btts", 2.5, "Yes")],
            preserve_count=True)
        self.assertEqual(self.product(out), before)
        self.assertEqual(len(out), len(legs))
        self.assertFalse(rec["cap_met"])
        self.assertIn("UNMET", doctrine.cap_note("band", rec))


def stamped_leg(event_id="e1", odds=2.0):
    return {"eventId": event_id, "verdict": "SELECTION",
            "market": "Draw No Bet", "outcome": "Home",
            "odds": odds, "c_hat": 45.0, "ev_value": 10.0,
            "lb_chance": 0.40, "lb_ev": 0.0,
            "p_push": 0.20, "p_push_pct": 20.0}


class NamedValueBandCapCheck(unittest.TestCase):
    categories = {
        "steady_5": {"name": "steady_5", "display": "Steady 5",
                     "build": {"target": 5, "ceiling": 10}},
        "lottery_ticket": {"name": "lottery_ticket",
                           "display": "Lottery ticket",
                           "build": {"kind": "top_n", "n": 40}},
    }

    def status(self, verdicts, slips):
        import run_checklist
        return run_checklist.value_bandcap_status(
            verdicts, {"slips": slips}, self.categories)

    def test_pass_counts_stamped_rows_legs_bands_and_no_bet(self):
        verdicts = [stamped_leg(),
                    {"eventId": "e2", "verdict": "NO_BET",
                     "market": None, "outcome": None, "odds": 1.9}]
        slips = [
            {"name": "Steady 5", "category": "steady_5",
             "legs": [stamped_leg("e1", 2.0),
                      stamped_leg("e3", 3.0)],
             "combined_odds": 6.0},
            {"name": "Lottery ticket", "category": "lottery_ticket",
             "legs": [stamped_leg("e1", 2.0)],
             "combined_odds": 2.0},
        ]
        # The second leg needs stamps that match its own odds.
        slips[0]["legs"][1].update(ev_value=55.0, lb_ev=0.4)
        status, evidence = self.status(verdicts, slips)
        self.assertEqual(status, "PASS", evidence)
        self.assertIn("1 stamped selections", evidence)
        self.assertIn("lb breaks 0", evidence)
        self.assertIn("ev breaks 0", evidence)
        self.assertIn("1 NO_BET unstamped", evidence)
        self.assertIn("slip legs checked 3", evidence)
        self.assertIn("band slips in band 1 of 1", evidence)
        self.assertIn("lottery reported 1", evidence)

    def test_stale_or_missing_stamps_fail(self):
        stale = stamped_leg()
        stale["ev_value"] = 99.0
        status, evidence = self.status([stale], [])
        self.assertEqual(status, "FAIL")
        self.assertIn("ev breaks 1", evidence)

        missing = stamped_leg()
        missing["lb_ev"] = None
        status, evidence = self.status([missing], [])
        self.assertEqual(status, "FAIL")
        self.assertIn("missing stamps 1", evidence)

        missing_push = stamped_leg()
        missing_push.update(p_push=None, p_push_pct=None)
        status, evidence = self.status([missing_push], [])
        self.assertEqual(status, "FAIL")
        self.assertIn("missing stamps 1", evidence)

    def test_no_push_market_needs_no_push_stamp(self):
        row = stamped_leg()
        row.update(market="Over/Under", outcome="Over 1.5",
                   market_family="totals", ev_value=-10.0,
                   lb_ev=-0.2, p_push=None, p_push_pct=None)
        status, evidence = self.status([row], [])
        self.assertEqual(status, "PASS", evidence)

    def test_band_overshoot_and_unlabelled_short_fail(self):
        leg_row = stamped_leg("e1", 11.0)
        leg_row.update(ev_value=415.0, lb_ev=3.6)
        slips = [{"name": "Steady 5", "category": "steady_5",
                  "legs": [leg_row], "combined_odds": 11.0}]
        status, evidence = self.status([stamped_leg()], slips)
        self.assertEqual(status, "FAIL")
        self.assertIn("band breaks 1", evidence)

        slips = [{"name": "Steady 5", "category": "steady_5",
                  "legs": [stamped_leg("e1", 2.0)],
                  "combined_odds": 2.0}]
        status, evidence = self.status([stamped_leg()], slips)
        self.assertEqual(status, "FAIL")
        self.assertIn("band breaks 1", evidence)

    def test_achieved_short_is_reported_not_failed(self):
        slips = [{"name": "Steady 5 (achieved 2.00 odds)",
                  "category": "steady_5",
                  "legs": [stamped_leg("e1", 2.0)],
                  "combined_odds": 2.0,
                  "note": "renamed from 'Steady 5': achieved 2.00, "
                          "below the 5 floor"}]
        status, evidence = self.status([stamped_leg()], slips)
        self.assertEqual(status, "PASS", evidence)
        self.assertIn("achieved-short reported 1", evidence)

    def test_template_and_classification_register_blocking_check(self):
        import checklist_classification
        import json
        with open(os.path.join(FILES, "run_checklist.json")) as f:
            template = json.load(f)
        item = next(i for i in template["items"]
                    if i["id"] == "an-value-bandcap")
        self.assertTrue(item["blocking"])
        self.assertEqual(item["stage"], "B. Analysis correctness")
        self.assertEqual(checklist_classification.check_sync(), [])


if __name__ == "__main__":
    unittest.main()
