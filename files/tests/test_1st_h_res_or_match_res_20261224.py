"""1st H Res Or Match Res settlement and pricing proof.

Primary evidence, 24 December 2026 raw SportyBet payload, market
id 1179, desc "1st Half Result or Match Result", group Combo, no
specifier, outcomes Home, Draw, Away, voidProbability zero. The
payload marketGuide states: "Predict the winning outcome of the
1st Half or Full Time. Only one prediction has to occur for the
bet to be a winner." Sportradar developer documentation lists
Unified Odds Feed market 1179 as "1st Half Result or Match
Result". The predicate is therefore exact: outcome X wins when
the half-time result is X or the full-time result is X. There is
no push case in normal settlement. Outcomes overlap, so the
three win probabilities sum to one plus the probability that
the half-time and full-time results differ.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import grading  # noqa: E402
import market_pricing_arms as arms  # noqa: E402
import market_register as mr  # noqa: E402
import story_selector as ss  # noqa: E402

MARKET = "1st H Res Or Match Res"
DESC = "1st Half Result or Match Result"

# Cells are (home first half, away first half, home second half,
# away second half). Weights sum to one.
TENSOR = {
    (1, 0, 1, 1): 0.30,  # HT home, FT home
    (0, 0, 0, 0): 0.20,  # HT draw, FT draw
    (0, 1, 2, 0): 0.25,  # HT away, FT home
    (2, 1, 0, 1): 0.25,  # HT home, FT draw
}

# One cell for every half-time result by full-time result pair.
# (ht_home, ht_away, ft_home, ft_away) realised as a tensor cell.
PAIRS = {
    ("home", "home"): (1, 0, 0, 0),
    ("home", "draw"): (1, 0, 0, 1),
    ("home", "away"): (1, 0, 0, 2),
    ("draw", "home"): (0, 0, 1, 0),
    ("draw", "draw"): (0, 0, 0, 0),
    ("draw", "away"): (0, 0, 0, 1),
    ("away", "home"): (0, 1, 2, 0),
    ("away", "draw"): (0, 1, 1, 0),
    ("away", "away"): (0, 1, 0, 0),
}


def price(outcome, specifier="", market=MARKET, desc=DESC):
    return arms.price_exact_outcome(
        TENSOR, market, outcome, specifier=specifier, desc=desc)


class PredicateTest(unittest.TestCase):
    def test_every_ht_ft_pair(self):
        for (ht, ft), cell in PAIRS.items():
            for outcome in ("Home", "Draw", "Away"):
                expected = ("win" if outcome.lower() in (ht, ft)
                            else "loss")
                self.assertEqual(
                    arms.settlement_outcome(cell, MARKET, outcome),
                    expected, (ht, ft, outcome))

    def test_desc_spelling_same_predicate(self):
        self.assertEqual(
            arms.settlement_outcome((0, 0, 1, 0), DESC, "Draw"),
            "win")
        self.assertEqual(
            arms.settlement_outcome((0, 0, 1, 0), DESC, "Away"),
            "loss")

    def test_probabilities_overlap_and_no_push(self):
        home = price("Home")
        draw = price("Draw")
        away = price("Away")
        self.assertAlmostEqual(home["p_win"], 0.80)
        self.assertAlmostEqual(draw["p_win"], 0.45)
        self.assertAlmostEqual(away["p_win"], 0.25)
        # Sum is 1 + P(HT result differs from FT result) = 1.50.
        self.assertAlmostEqual(
            home["p_win"] + draw["p_win"] + away["p_win"], 1.50)
        for vector in (home, draw, away):
            self.assertEqual(vector["p_push"], 0.0)
            self.assertEqual(vector["p_half_win"], 0.0)
            self.assertEqual(vector["p_half_loss"], 0.0)
            self.assertAlmostEqual(
                vector["p_win"] + vector["p_loss"], 1.0)
            self.assertIsNone(vector["line"])

    def test_unproved_identity_shapes_return_none(self):
        # Offered identity carries no specifier. A specifier, a
        # double-chance cover or a Yes/No label is a different,
        # unproved variant and must stay unmodelled.
        self.assertIsNone(price("Home", specifier="total=1.5"))
        self.assertIsNone(price("Home/Draw"))
        self.assertIsNone(price("Yes"))
        self.assertIsNone(price("1"))
        self.assertIsNone(arms.settlement_outcome(
            (1, 0, 0, 0), MARKET, "Home", specifier="hcp=0"))

    def test_register_family_selectable_halves(self):
        classified = mr.classify_market(MARKET, DESC)
        self.assertEqual(classified["family"], "halves")
        self.assertEqual(classified["stage"], "selectable")
        for outcome in ("Home", "Draw", "Away"):
            self.assertFalse(mr.is_under_direction(
                MARKET, outcome, "halves"))


class BuildLegsFairTest(unittest.TestCase):
    def test_legs_priced_eligible_fair_sums_to_overlap(self):
        event = {
            "eventId": "sr:match:ht-or-ft", "home": "H", "away": "A",
            "odds": {"markets": [
                {"id": "1", "name": "1X2", "desc": "1X2",
                 "specifier": "", "status": 0,
                 "outcomes": {"Home": 2.0, "Draw": 3.2,
                              "Away": 3.6}},
                {"id": "1179", "name": MARKET, "desc": DESC,
                 "specifier": "", "status": 0,
                 "outcomes": {"Home": 1.70, "Draw": 1.61,
                              "Away": 2.55}},
            ]}}
        idx = ss.index_inventory(event)
        grid, _ = ss.dc_grid(1.6, 1.1)
        tensor = ss.half_tensor(grid, 0.45)
        half = ss.half_probs_from_tensor(tensor)
        central = {"mu_total": 2.7, "mu_home": 1.6, "mu_away": 1.1,
                   "goal_diff": 0.5}
        feats = {"counts": {"corners": {
            "home": 5.5, "away": 4.5, "n_home": 10, "n_away": 10}}}
        legs, _ens, _notes = ss.build_legs(
            event, feats, central, grid, half, idx,
            {"1x2_fair": [0.48, 0.28, 0.24]}, half_tensor=tensor)
        ours = [leg for leg in legs
                if leg.get("market_name") == MARKET]
        self.assertEqual(
            sorted(leg["outcome"] for leg in ours),
            ["Away", "Draw", "Home"])
        for leg in ours:
            self.assertTrue(leg["eligible"], leg)
            self.assertEqual(leg["family"], "halves")
            self.assertGreater(leg["p_win"], 0.0)
            self.assertLess(leg["p_win"], 1.0)
        # Fair probabilities are overlapping-book probabilities.
        # Their sum equals the model expected number of winning
        # outcomes, one plus P(HT result differs from FT result),
        # which is strictly between one and two. A plain de-vig
        # to one would understate every fair probability.
        model_sum = sum(leg["p_win"] for leg in ours)
        fair_sum = sum(leg["p_fair"] for leg in ours)
        self.assertGreater(model_sum, 1.0)
        self.assertLess(model_sum, 2.0)
        self.assertAlmostEqual(fair_sum, model_sum, places=6)


class GradingTest(unittest.TestCase):
    def _pick(self, outcome):
        return {"market_family": "halves", "market": MARKET,
                "outcome": outcome, "specifier": "", "odds": 1.70}

    def test_grade_key(self):
        self.assertEqual(
            grading.market_grade_key(self._pick("Home")),
            "halves:ht_or_ft")
        tagless = {"market": MARKET, "outcome": "Draw",
                   "specifier": "", "odds": 1.61}
        self.assertEqual(
            grading.market_grade_key(tagless), "halves:ht_or_ft")

    def test_grades_ht_or_ft(self):
        # HT draw, FT home: Draw and Home both win, Away loses.
        res = {"home_score": 1, "away_score": 0,
               "ht_home": 0, "ht_away": 0, "source": "test"}
        self.assertEqual(grading.grade_goat_pick(
            self._pick("Draw"), res)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("Home"), res)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("Away"), res)["outcome"], "L")
        # HT away, FT draw: Away and Draw win, Home loses. This
        # separates the rule from win-either-half, where the home
        # side won the second half 1-0.
        res = {"home_score": 1, "away_score": 1,
               "ht_home": 0, "ht_away": 1, "source": "test"}
        self.assertEqual(grading.grade_goat_pick(
            self._pick("Away"), res)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("Draw"), res)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("Home"), res)["outcome"], "L")

    def test_missing_or_corrupt_ht_not_gradeable(self):
        res = {"home_score": 1, "away_score": 0, "source": "test"}
        graded = grading.grade_goat_pick(self._pick("Home"), res)
        self.assertEqual(graded["outcome"], "not_gradeable")
        corrupt = {"home_score": 1, "away_score": 0,
                   "ht_home": 2, "ht_away": 0, "source": "test"}
        graded = grading.grade_goat_pick(self._pick("Home"), corrupt)
        self.assertEqual(graded["outcome"], "not_gradeable")


if __name__ == "__main__":
    unittest.main()
