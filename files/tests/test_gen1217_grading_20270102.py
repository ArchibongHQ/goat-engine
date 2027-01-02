"""Slice B, 2 Jan 2027: validator, Best 40 carry, grading routing.

Oracle settlement grades a Clean Sheet or Win to Nil No as the
complement of Yes, a Double Chance and Total leg as the
intersection of both parts, and a team Goal Bounds 1-3+ leg as
that team scoring at least once. The branches exist in GOAT
grading; the routing to them was wrong when the family stamp
was missing or named only the first part of the market. The
validator also read a Best 40 slip name carrying its leg count
as a different category, and the generic Best 40 leg dropped
its market family, lower bound chance and parity record.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import best40_builder  # noqa: E402
import grading  # noqa: E402
import slip_builder  # noqa: E402
import validate_board  # noqa: E402


def _res(home, away, ht_home=0, ht_away=0):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "test"}


def _pick(family, market, outcome, specifier=""):
    return {"market_family": family, "market": market,
            "outcome": outcome, "specifier": specifier,
            "odds": 1.80, "eventId": "e1"}


class ValidatorBest40NameTest(unittest.TestCase):
    def _check(self, name, engine):
        record = {"market": "Over/Under", "market_id": "18",
                  "specifier": "total=1.5", "outcome": "Over 1.5",
                  "probability": 0.80}
        verdict = {
            "eventId": "e1", "home": "Home FC", "away": "Away FC",
            "verdict": "SELECTION", "raw_prob": 80.0,
            "arbiter": {"chosen_engine": "oracle",
                        "engine_legs": {"oracle": dict(record),
                                        "goat": dict(record)}}}
        leg = {"eventId": "e1", "market": "Over/Under",
               "market_id": "18", "specifier": "total=1.5",
               "outcome": "Over 1.5", "raw_prob": 80.0,
               "sourced_from": "best40:%s" % engine,
               "engine_origin": engine}
        fails = []
        validate_board._check_slip_leg(
            name, leg, {"e1": verdict}, fails.append)
        return fails

    def test_leg_count_suffix_still_binds_category(self):
        self.assertEqual(
            self._check("Oracle only Best 40 (37 legs)", "oracle"),
            [])
        self.assertEqual(
            self._check("oracle_best_40 (1 leg)", "oracle"), [])

    def test_wrong_engine_still_fails_with_suffix(self):
        fails = self._check("Oracle only Best 40 (37 legs)", "goat")
        self.assertTrue(
            any("category engine mismatch" in f for f in fails),
            fails)


class Best40GenericCarryTest(unittest.TestCase):
    def _leg(self, **kw):
        leg = {"engine": "oracle", "event_id": "e1",
               "market": "Goal Bounds - Home", "specifier": "",
               "outcome": "1-3+", "market_id": "900",
               "odds": 1.50, "probability": 0.80,
               "implied_prob": 0.75, "lower_bound_ev": -0.05,
               "lb_basis": "push_included_v2", "p_push": 0.0,
               "market_family": "goal_bounds",
               "lb_chance": 0.6333,
               "parity": {"ok": True, "reasons": [],
                          "lb_ev": -0.05}}
        leg.update(kw)
        return leg

    def test_generic_leg_carries_family_lb_chance_parity(self):
        out = slip_builder._best40_generic_leg(self._leg(), {})
        self.assertEqual(out["market_family"], "goal_bounds")
        self.assertEqual(out["lb_chance"], 0.6333)
        self.assertEqual(out["parity"]["ok"], True)
        # A copy, never the input record itself.
        self.assertIsNot(out["parity"], self._leg()["parity"])

    def test_exact_verdict_supplies_carry_when_leg_lacks_it(self):
        leg = self._leg()
        for key in ("market_family", "lb_chance", "parity"):
            del leg[key]
        verdict = {"eventId": "e1", "home": "H", "away": "A",
                   "market": "Goal Bounds - Home", "specifier": "",
                   "outcome": "1-3+", "market_family": "goal_bounds",
                   "lb_chance": 0.6333,
                   "parity": {"ok": True, "reasons": []}}
        out = slip_builder._best40_generic_leg(
            leg, {"e1": verdict})
        self.assertEqual(out["market_family"], "goal_bounds")
        self.assertEqual(out["lb_chance"], 0.6333)
        self.assertEqual(out["parity"], {"ok": True, "reasons": []})

    def test_other_identity_verdict_never_lends_carry(self):
        leg = self._leg()
        for key in ("market_family", "lb_chance", "parity"):
            del leg[key]
        verdict = {"eventId": "e1", "home": "H", "away": "A",
                   "market": "Over/Under", "specifier": "total=1.5",
                   "outcome": "Over 1.5", "market_family": "totals",
                   "lb_chance": 0.50,
                   "parity": {"ok": True, "reasons": []}}
        out = slip_builder._best40_generic_leg(
            leg, {"e1": verdict})
        self.assertNotIn("market_family", out)
        self.assertNotIn("lb_chance", out)
        self.assertNotIn("parity", out)


class Best40CleanerCarryTest(unittest.TestCase):
    def test_clean_leg_keeps_family_lb_chance_parity(self):
        # The cleaner rebuilds from an allowlist. Dropping
        # these three there starved the generic leg builder
        # even after it learned to carry them.
        leg = {"engine": "oracle", "event_id": "e1",
               "market": "Goal Bounds - Home", "specifier": "",
               "outcome": "1-3+", "odds": 1.50,
               "probability": 0.80, "implied_prob": 0.75,
               "lower_bound_ev": -0.05,
               "lb_basis": "push_included_v2", "p_push": 0.0,
               "market_family": "goal_bounds",
               "lb_chance": 0.6333,
               "parity": {"ok": True, "reasons": [],
                          "lb_ev": -0.05,
                          "hostile_extra": "x" * 500}}
        out = best40_builder._clean_leg(
            leg, "oracle",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        self.assertIsNotNone(out)
        self.assertEqual(out["market_family"], "goal_bounds")
        self.assertEqual(out["lb_chance"], 0.6333)
        self.assertEqual(out["parity"]["ok"], True)
        self.assertEqual(out["parity"]["reasons"], [])
        self.assertNotIn("hostile_extra", out["parity"])


class GradingRoutingTest(unittest.TestCase):
    def test_goal_bounds_team_resolves_from_market_name(self):
        for family in (None, "totals", "unknown"):
            home = _pick(family, "Goal Bounds - Home", "1-3+")
            self.assertEqual(
                grading.market_grade_key(home), "goal_bounds")
            # At least one home goal wins, however many follow.
            self.assertEqual(
                grading.grade_goat_pick(home, _res(1, 3))["outcome"],
                "W")
            self.assertEqual(
                grading.grade_goat_pick(home, _res(4, 0))["outcome"],
                "W")
            self.assertEqual(
                grading.grade_goat_pick(home, _res(0, 2))["outcome"],
                "L")
            away = _pick(family, "Goal Bounds - Away", "1-3+")
            self.assertEqual(
                grading.grade_goat_pick(away, _res(3, 1))["outcome"],
                "W")
            self.assertEqual(
                grading.grade_goat_pick(away, _res(2, 0))["outcome"],
                "L")

    def test_double_chance_and_total_resolves_from_name(self):
        for family in (None, "double_chance", "totals"):
            pick = _pick(family, "Double Chance & Total",
                         "Home/Away & Over 1.5", "total=1.5")
            self.assertEqual(
                grading.market_grade_key(pick),
                "result_and_totals:dc_and")
            # Intersection: a winner and at least two goals.
            self.assertEqual(
                grading.grade_goat_pick(pick, _res(2, 0))["outcome"],
                "W")
            self.assertEqual(
                grading.grade_goat_pick(pick, _res(1, 1))["outcome"],
                "L")  # draw kills Home/Away
            self.assertEqual(
                grading.grade_goat_pick(pick, _res(1, 0))["outcome"],
                "L")  # one goal kills Over 1.5

    def test_clean_sheet_no_is_complement(self):
        pick = _pick("clean_sheet", "Home Team Clean Sheet", "No")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 1))["outcome"], "W")
        got = grading.grade_goat_pick(pick, _res(2, 0))
        self.assertEqual(got["outcome"], "L")
        self.assertEqual(got["profit_fraction"], -1.0)
        away = _pick(None, "Away Team Clean Sheet", "No")
        self.assertEqual(
            grading.grade_goat_pick(away, _res(1, 1))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(away, _res(0, 1))["outcome"], "L")

    def test_win_to_nil_no_is_complement(self):
        pick = _pick("clean_sheet", "Home to Win to Nil Yes/No", "No")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 1))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(1, 1))["outcome"], "W")
        got = grading.grade_goat_pick(pick, _res(2, 0))
        self.assertEqual(got["outcome"], "L")
        self.assertEqual(got["profit_fraction"], -1.0)
        half = _pick("clean_sheet", "HT Home to Win to Nil Yes/No",
                     "No")
        self.assertEqual(
            grading.grade_goat_pick(
                half, _res(1, 1, ht_home=1, ht_away=1))["outcome"],
            "W")
        self.assertEqual(
            grading.grade_goat_pick(
                half, _res(1, 0, ht_home=1, ht_away=0))["outcome"],
            "L")

    def test_clean_sheet_unknown_outcome_still_refuses(self):
        pick = _pick("clean_sheet", "Home Team Clean Sheet", "Maybe")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 0))["outcome"],
            "not_gradeable")


if __name__ == "__main__":
    unittest.main()
