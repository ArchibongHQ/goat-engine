#!/usr/bin/env python3
"""Lane 104: Multiscores grading and known-family census.

On 25 December 2026 the yesterday scoring chain stopped because a
24 December Multiscores pick, outcome "0:1, 0:2 or 0:3" on event
sr:match:77867122, had no grading rule in the GOAT adapter even though
the imported Oracle grading module already carried the exact rule.
Scoring wrote no scores file, so learning, settlement and health then
failed on the missing file.

This file pins the exact incident shape first, then the neighbouring
correct-score shapes, then one representative offered shape for every
family in the market register. A known family must either grade from
the result data or return not_gradeable with a named missing-data or
unproven-semantics reason. It must not raise NoGradingRuleError and
stop the whole scoring chain. A genuinely unmapped market still
raises, because grading must never guess a new market's meaning.

Run: python3 -m unittest tests.test_lane104_multiscores_grading_20261225
(from files/)
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
import market_register


def _pick(market_family, market, outcome, specifier="", odds=2.0,
          eventId="sr:match:1"):
    return {"eventId": eventId, "market_family": market_family,
            "market": market, "outcome": outcome,
            "specifier": specifier, "odds": odds}


def _res(home=2, away=1, ht_home=1, ht_away=0):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "gismo:match_info"}


class TestMultiscoresIncidentShape(unittest.TestCase):
    def test_exact_24_december_shape_grades(self):
        pick = _pick(
            "correct_score", "Multiscores", "0:1, 0:2 or 0:3",
            eventId="sr:match:77867122")
        self.assertEqual(
            grading.market_grade_key(pick), "correct_score:multiscores")
        for home, away, expected in (
                (0, 1, "W"), (0, 2, "W"), (0, 3, "W"),
                (0, 4, "L"), (1, 1, "L"), (1, 0, "L")):
            with self.subTest(home=home, away=away):
                got = grading.grade_goat_pick(
                    pick, _res(home, away, 0, 0))
                self.assertEqual(got["outcome"], expected)
                self.assertEqual(
                    got["outcome_word"],
                    "win" if expected == "W" else "loss")

    def test_all_eleven_multiscores_labels_partition_scores(self):
        labels = (
            "1:0, 2:0 or 3:0", "0:1, 0:2 or 0:3",
            "4:0, 5:0 or 6:0", "0:4, 0:5 or 0:6",
            "2:1, 3:1 or 4:1", "1:2, 1:3 or 1:4",
            "3:2, 4:2, 4:3 or 5:1", "2:3, 2:4, 3:4 or 1:5",
            "Other Homewin", "Other Awaywin", "Draw")
        for home in range(9):
            for away in range(9):
                winners = []
                for label in labels:
                    got = grading.grade_goat_pick(
                        _pick("correct_score", "Multiscores", label),
                        _res(home, away, 0, 0))
                    if got["outcome"] == "W":
                        winners.append(label)
                    else:
                        self.assertEqual(got["outcome"], "L")
                self.assertEqual(
                    len(winners), 1,
                    "score %d:%d winners %r" % (home, away, winners))

    def test_tagless_and_unknown_multiscores_resolve_by_market_name(self):
        for family in (None, "unknown", "unmapped", "multiscores"):
            with self.subTest(family=family):
                pick = _pick(
                    family, "Multiscores", "0:1, 0:2 or 0:3",
                    eventId="sr:match:77867122")
                self.assertEqual(
                    grading.grade_goat_pick(
                        pick, _res(0, 2, 0, 1))["outcome"], "W")

    def test_unreadable_multiscores_label_is_not_gradeable(self):
        got = grading.grade_goat_pick(
            _pick("correct_score", "Multiscores", "Away by a few"),
            _res(0, 2, 0, 1))
        self.assertEqual(got["outcome"], "not_gradeable")
        self.assertIn("Multiscores", got["reason"])


class TestCorrectScoreNeighbourShapes(unittest.TestCase):
    def test_full_time_correct_score_and_other(self):
        pick = _pick("correct_score", "Correct Score", "0:1")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(0, 1, 0, 0))["outcome"],
            "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(0, 2, 0, 1))["outcome"],
            "L")
        other = _pick("correct_score", "Correct Score", "Other")
        # The offered full-time ladder names every score from 0:0 to
        # 4:4, so Other starts only outside that square.
        self.assertEqual(
            grading.grade_goat_pick(other, _res(4, 4, 2, 2))["outcome"],
            "L")
        self.assertEqual(
            grading.grade_goat_pick(other, _res(5, 4, 2, 2))["outcome"],
            "W")

    def test_half_correct_score_uses_half_score_and_other_ladder(self):
        first = _pick(
            "correct_score", "1st Half - Correct Score", "1:0")
        self.assertEqual(
            grading.grade_goat_pick(first, _res(2, 1, 1, 0))["outcome"],
            "W")
        second_other = _pick(
            "correct_score", "2nd Half - Correct Score", "Other")
        # Second half 1:1 is named on the offered half ladder.
        self.assertEqual(
            grading.grade_goat_pick(
                second_other, _res(2, 1, 1, 0))["outcome"], "L")
        # Second half 3:0 is not named on that ladder.
        self.assertEqual(
            grading.grade_goat_pick(
                second_other, _res(4, 0, 1, 0))["outcome"], "W")
        missing = grading.grade_goat_pick(
            first, _res(2, 1, None, None))
        self.assertEqual(missing["outcome"], "not_gradeable")
        self.assertIn("half-time", missing["reason"])

    def test_half_time_full_time_correct_score_exact_pair(self):
        pick = _pick(
            "correct_score", "Halftime/fulltime correct score",
            "1:0 2:1")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 1, 1, 0))["outcome"],
            "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 1, 0, 0))["outcome"],
            "L")

    def test_half_time_full_time_correct_score_top_band_not_guessed(self):
        got = grading.grade_goat_pick(
            _pick("correct_score", "Halftime/fulltime correct score",
                  "0:0 4+"),
            _res(4, 0, 0, 0))
        self.assertEqual(got["outcome"], "not_gradeable")
        self.assertIn("4+", got["reason"])


class TestKnownFamilyCensus(unittest.TestCase):
    # One representative offered shape per market-register family.
    # The result is full time 2:1, half time 1:0, with no count data.
    REPRESENTATIVES = {
        "1x2": (_pick("1x2", "1X2", "Home"), "W"),
        "double_chance": (
            _pick("double_chance", "Double Chance", "Home or Draw"),
            "W"),
        "draw_no_bet": (
            _pick("draw_no_bet", "Draw No Bet", "Home"), "W"),
        "asian_handicap": (
            _pick("asian_handicap", "Asian Handicap", "Home (-1.5)",
                  "hcp=-1.5"), "L"),
        "handicap_3way": (
            _pick("handicap_3way", "Handicap", "Home (0:1)"), "L"),
        "totals": (
            _pick("totals", "Over/Under", "Over 2.5", "total=2.5"),
            "W"),
        "asian_totals": (
            _pick("asian_totals", "Asian Total", "Over 2.5",
                  "total=2.5"), "W"),
        "team_totals": (
            _pick("team_totals", "Home O/U", "Over 1.5", "total=1.5"),
            "W"),
        "btts": (_pick("btts", "GG/NG", "Yes"), "W"),
        "both_halves": (
            _pick("both_halves", "Both Halves Over 1.5", "Yes",
                  "total=1.5"), "L"),
        "halves": (
            _pick("halves", "1st Half - Over/Under", "Over 0.5",
                  "total=0.5"), "W"),
        "second_half_goals": (
            _pick("second_half_goals", "2nd Half - Total", "Over 0.5",
                  "total=0.5"), "W"),
        "result_and_totals": (
            _pick("result_and_totals", "Result & Total Goals",
                  "Home & Over 2.5"), "W"),
        "goal_bounds": (
            _pick("goal_bounds", "Goal Bounds", "1-3"), "W"),
        "excluded_number_of_goals": (
            _pick("excluded_number_of_goals", "Excluded Goals", "2"),
            "W"),
        "draw_or_btts": (
            _pick("draw_or_btts", "Draw Or GG/NG", "Yes"), "W"),
        "to_qualify": (
            _pick("to_qualify", "To Qualify", "Home"),
            "not_gradeable"),
        "corners": (
            _pick("corners", "Home Team Total Corners", "Over 3.5",
                  "total=3.5"), "not_gradeable"),
        "clean_sheet": (
            _pick("clean_sheet", "Home Team Clean Sheet", "Yes"),
            "L"),
        "win_to_nil": (
            _pick("win_to_nil", "Home Team Win To Nil", "Yes"), "L"),
        "exact_goals": (
            _pick("exact_goals", "Exact Goals", "3"), "W"),
        "winning_margin": (
            _pick("winning_margin", "Winning Margin", "Home by 1"),
            "W"),
        "odd_even": (_pick("odd_even", "Odd/Even", "Odd"), "W"),
        "which_team_to_score": (
            _pick("which_team_to_score", "Which Team To Score",
                  "Both teams"), "W"),
        "shots_on_target": (
            _pick("shots_on_target", "Shots on Target Over/Under",
                  "Over 8.5", "total=8.5"), "not_gradeable"),
        "combos": (
            _pick("combos", "Smart Combo", "Home / Over 1.5 / GG"),
            "W"),
        "correct_score": (
            _pick("correct_score", "Multiscores", "2:1, 3:1 or 4:1"),
            "W"),
        "ht_ft": (
            _pick("ht_ft", "Halftime/Fulltime", "Home/Home"), "W"),
        "player_props": (
            _pick("player_props", "Player Shots", "Over 1.5",
                  "total=1.5"), "not_gradeable"),
        "anytime_goalscorer": (
            _pick("anytime_goalscorer", "Anytime Goalscorer",
                  "Some Player"), "not_gradeable"),
        "cards_shots_fouls_offsides": (
            _pick("cards_shots_fouls_offsides", "Total Throw-ins",
                  "Over 9.5", "total=9.5"), "not_gradeable"),
        "bookings": (
            _pick("bookings", "Bookings Over/Under", "Over 3.5",
                  "total=3.5"), "not_gradeable"),
        "timing": (
            _pick("timing", "Next Goal", "Home"), "not_gradeable"),
        "specials": (
            _pick("specials", "Penalty Awarded", "Yes"),
            "not_gradeable"),
        "winning_method": (
            _pick("winning_method", "Winning Method",
                  "Home in regular time"), "W"),
        "consecutive_goals": (
            _pick("consecutive_goals", "Home 3 Goals In A Row",
                  "Yes"), "not_gradeable"),
        "gg_ng_2plus": (
            _pick("gg_ng_2plus", "GG/NG 2+", "Yes"), "L"),
        "early_up": (
            _pick("early_up", "1X2 - 1UP", "Home"), "not_gradeable"),
    }

    def test_census_covers_every_register_family_except_unmapped(self):
        self.assertEqual(
            set(self.REPRESENTATIVES),
            set(market_register._FAMILY_STAGE) - {"unmapped"})

    def test_every_known_family_grades_or_refuses_with_reason(self):
        for family, (pick, expected) in sorted(
                self.REPRESENTATIVES.items()):
            with self.subTest(family=family, market=pick["market"]):
                self.assertIsNotNone(grading.market_grade_key(pick))
                got = grading.grade_goat_pick(pick, _res())
                self.assertEqual(got["outcome"], expected, got)
                if expected == "not_gradeable":
                    self.assertTrue(got["reason"], got)

    def test_unmapped_market_still_fails_loudly(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("unmapped", "Something New", "Home"), _res())


class TestShadowFamilyNeighbourShapes(unittest.TestCase):
    def test_exact_goals_scopes(self):
        cases = (
            (_pick("exact_goals", "Multigoals", "1-3"), _res(), "W"),
            (_pick("exact_goals", "Home Team Exact Goals", "2"),
             _res(), "W"),
            (_pick("exact_goals", "Away Team Multigoals", "No goal"),
             _res(), "L"),
            (_pick("exact_goals", "1st Half - Exact Goals", "1"),
             _res(), "W"),
            (_pick("exact_goals", "2nd Half - Multigoals", "1-2"),
             _res(), "W"),
            (_pick("exact_goals", "Exact Goals", "6+"), _res(), "L"),
        )
        for pick, result, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_odd_even_scopes(self):
        cases = (
            (_pick("odd_even", "Home Team Odd/Even", "Even"), "W"),
            (_pick("odd_even", "Away Team Odd/Even", "Odd"), "W"),
            (_pick("odd_even", "1st Half - Odd/Even", "Odd"), "W"),
            (_pick("odd_even", "2nd Half Away Total Odd/Even", "Odd"),
             "W"),
            (_pick("odd_even", "HT Home Total Odd/Even", "Odd"), "W"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, _res())["outcome"],
                    expected)

    def test_winning_margin_and_which_team(self):
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("winning_margin", "Winning Margin", "Home by 2"),
                _res())["outcome"], "L")
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("winning_margin", "Winning Margin", "Draw"),
                _res(1, 1, 0, 0))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("which_team_to_score", "Which Team To Score",
                      "Only Home"), _res(2, 0, 1, 0))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("which_team_to_score", "Which Team To Score",
                      "None"), _res(0, 0, 0, 0))["outcome"], "W")

    def test_combo_shapes(self):
        cases = (
            (_pick("combos", "Smart Combo", "Away / Under 2.5"), "L"),
            (_pick("combos", "1st Half - 1X2 & GG/NG", "Home & no"),
             "W"),
            (_pick("combos", "DC & 1st Half Both Teams Score",
                   "Home/Draw & No"), "W"),
            (_pick("combos", "2nd Half - 1X2 & GG/NG", "Draw & yes"),
             "W"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, _res())["outcome"],
                    expected)

    def test_unknown_combo_semantics_refuse_without_stopping_chain(self):
        got = grading.grade_goat_pick(
            _pick("combos", "Smart Combo", "Home / First Corner"),
            _res())
        self.assertEqual(got["outcome"], "not_gradeable")
        self.assertIn("semantics", got["reason"])


class TestOfferedShapeAuditNeighbours(unittest.TestCase):
    """Shapes found beside Multiscores in the offered-market census.

    Each one either raised for a missing key or graded on the wrong
    period before lane 104. The result is full time 2:1 and half
    time 1:0 unless a case names another result.
    """

    def test_result_and_totals_offered_shapes(self):
        cases = (
            (_pick("result_and_totals", "Home Team Or GG/NG", "Yes"),
             "W"),
            (_pick("result_and_totals", "Away Team Or GG/NG", "No"),
             "L"),
            (_pick("result_and_totals", "Home Or Any Clean Sheet",
                   "Yes"), "W"),
            (_pick("result_and_totals", "Draw Or Any Clean Sheet",
                   "No"), "W"),
            (_pick("result_and_totals", "Over/Under & GG/NG",
                   "Over 2.5 & No"), "L"),
            (_pick("result_and_totals", "Halftime/Fulltime & Total",
                   "Home/Home & Over 1.5"), "W"),
            (_pick("result_and_totals", "HT/FT & 1st Half Total",
                   "Home/Home & Over 1.5"), "L"),
            (_pick("result_and_totals", "HT DC and Over/Under",
                   "Home/Draw & Over 1.5"), "L"),
            (_pick("result_and_totals", "1st Half - 1X2 & Total",
                   "Home & Over 0.5"), "W"),
            (_pick("result_and_totals", "2nd Half - 1X2 & Total",
                   "Draw & Over 1.5"), "W"),
            (_pick("result_and_totals",
                   "2nd Half - Double Chance & Total",
                   "Home/Draw & Over 1.5"), "W"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertIsNotNone(grading.market_grade_key(pick))
                self.assertEqual(
                    grading.grade_goat_pick(pick, _res())["outcome"],
                    expected)

    def test_goal_bounds_scopes(self):
        cases = (
            (_pick("goal_bounds", "Goal Bounds - 1st Half", "1"),
             "W"),
            (_pick("goal_bounds", "Goal Bounds - 1st Half", "1-3+"),
             "W"),
            (_pick("goal_bounds", "Goal Bounds - Home", "2"), "W"),
            (_pick("goal_bounds", "Goal Bounds - Away", "0"), "L"),
            (_pick("goal_bounds", "Goal Bounds", "3+"), "W"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, _res())["outcome"],
                    expected)

    def test_half_offered_shapes(self):
        cases = (
            (_pick("halves", "Highest Scoring Half", "2nd half"),
             "W"),
            (_pick("halves", "Home Highest Scoring Half", "Equal"),
             "W"),
            (_pick("halves", "Away Highest Scoring Half", "2nd half"),
             "W"),
            (_pick("both_halves", "Home To Score In Both Halves",
                   "Yes"), "W"),
            (_pick("both_halves", "Away To Score In Both Halves",
                   "Yes"), "L"),
            (_pick("halves", "1st Half - Draw No Bet", "Home"), "W"),
            (_pick("halves", "2nd Half - Draw No Bet", "Home"), "P"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertIsNotNone(grading.market_grade_key(pick))
                self.assertEqual(
                    grading.grade_goat_pick(pick, _res())["outcome"],
                    expected)

    def test_corner_count_shapes_use_corner_counts(self):
        result = _res()
        result["counts"] = {
            "corners": {"home": 6, "away": 3},
            "corners_1h": {"home": 4, "away": 1},
        }
        cases = (
            (_pick("corners", "Odd/Even Corners", "Odd"), "W"),
            (_pick("corners", "1st Half - Odd/Even Corners", "Odd"),
             "W"),
            (_pick("corners", "Corner Handicap", "Home (-2.5)"), "W"),
            (_pick("corners", "Corner Handicap", "Away (+2.5)"), "L"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_no_bet_and_unmapped_known_names(self):
        cases = (
            (_pick("double_chance", "Home No Bet", "Draw"),
             _res(1, 1, 0, 0), "W"),
            (_pick("double_chance", "Home No Bet", "Away"),
             _res(2, 1, 1, 0), "P"),
            (_pick("double_chance", "Away No Bet", "Home"),
             _res(2, 1, 1, 0), "W"),
            (_pick("double_chance", "Away No Bet", "Draw"),
             _res(1, 2, 0, 1), "P"),
            (_pick("unmapped", "Over/Under - Early Goals", "Over 1.5",
                   "total=1.5"), _res(), "not_gradeable"),
            (_pick("unmapped", "1X2 - 1UP", "Home"), _res(),
             "not_gradeable"),
        )
        for pick, result, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_no_bet_both_stamps_losses_and_invalid_outcome(self):
        cases = (
            (_pick("draw_no_bet", "Home No Bet", "Away"),
             _res(1, 1, 0, 0), "L"),
            (_pick("draw_no_bet", "Home No Bet", "Draw"),
             _res(2, 1, 1, 0), "P"),
            (_pick("draw_no_bet", "Away No Bet", "Home"),
             _res(1, 1, 0, 0), "L"),
            (_pick(None, "Home No Bet", "Away"),
             _res(0, 1, 0, 0), "W"),
            (_pick("double_chance", "Home No Bet", "Home"),
             _res(2, 1, 1, 0), "not_gradeable"),
            (_pick("double_chance", "Away No Bet", "Away"),
             _res(1, 2, 0, 1), "not_gradeable"),
        )
        for pick, result, expected in cases:
            with self.subTest(family=pick["market_family"],
                              market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_half_count_totals_never_grade_on_full_time(self):
        result = _res()
        result["counts"] = {
            "corners": {"home": 6, "away": 3},
            "corners_1h": {"home": 1, "away": 1},
            "cards": {"home": 3, "away": 2},
            "fouls": {"home": 12, "away": 10},
            "offsides": {"home": 3, "away": 2},
            "sot": {"home": 6, "away": 4},
        }
        cases = (
            # First-half corners total two, full time nine.
            (_pick("halves", "1st Half - Total Corners", "Over 3.5",
                   "total=3.5"), "L"),
            (_pick("corners", "1st Half - Home Total Corners",
                   "Over 1.5", "total=1.5"), "L"),
            # Second-half corners total seven.
            (_pick("corners", "2nd Half - Total Corners", "Over 5.5",
                   "total=5.5"), "W"),
            (_pick("corners", "2nd Half - Odd/Even Corners", "Odd"),
             "W"),
            (_pick("corners", "1st Half - Corner 1X2", "Draw"), "W"),
            (_pick("corners", "Corner Range", "8-10"), "W"),
            (_pick("corners", "Last Corner", "Home"),
             "not_gradeable"),
            (_pick("corners", "Corner Handicap", "Home (-3.25)"),
             "U"),
            (_pick("corners", "Corner Handicap", "Home (2.5)"),
             "not_gradeable"),
            # No half pair in the feed for these stats: refuse,
            # never grade the half market on the full-time count.
            (_pick("cards_shots_fouls_offsides",
                   "1st Half - Total Fouls", "Over 5.5",
                   "total=5.5"), "not_gradeable"),
            (_pick("cards_shots_fouls_offsides",
                   "1st Half - Total Offsides", "Over 1.5",
                   "total=1.5"), "not_gradeable"),
            (_pick("shots_on_target",
                   "1st Half - Shots on Target Over/Under",
                   "Over 3.5", "total=3.5"), "not_gradeable"),
            (_pick("halves", "1st Half - Home Total Bookings",
                   "Over 1.5", "total=1.5"), "not_gradeable"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_tagless_known_names_and_half_period_guards(self):
        cases = (
            (_pick(None, "Odd/Even Corners", "Odd"), "not_gradeable"),
            (_pick(None, "Highest Scoring Half", "2nd half"), "W"),
            (_pick(None, "Home To Score In Both Halves", "Yes"), "W"),
            (_pick("winning_margin", "1st Half - Winning Margin",
                   "Home by 1"), "W"),
            (_pick("which_team_to_score",
                   "2nd Half - Which Team To Score", "Both teams"),
                   "W"),
            (_pick("correct_score", "Correct Score", "Draw"),
             "not_gradeable"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, _res())["outcome"],
                    expected)
        # Full time 2:1 with half time 1:1: both teams scored in
        # the match, but not in the second half alone.
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("combos", "1X2 & Both Teams Score",
                      "Home & Yes"),
                _res(2, 1, 1, 1))["outcome"], "W")

    def test_catalogue_stamps_settle_by_market_name(self):
        cases = (
            # Half shapes stamped halves or draw no bet in the
            # catalogue still settle in their half.
            (_pick("halves", "1st Half - Correct Score", "1:0"),
             _res(), "W"),
            # Home won the first half 1:0 and drew the second 1:1,
            # so win both halves loses.
            (_pick("both_halves", "Home To Win Both Halves", "Yes"),
             _res(), "L"),
            (_pick("halves", "1st Half - Multigoals", "1"),
             _res(), "W"),
            (_pick("halves", "1st Half - Odd/Even", "Odd"),
             _res(), "W"),
            (_pick("draw_no_bet", "1st Half - Draw No Bet", "Home"),
             _res(2, 1, 0, 0), "P"),
            # Timing and path-dependent shapes refuse under their
            # catalogue stamps, exactly as they do unmapped.
            (_pick("totals", "Over/Under - Early Goals", "Over 1.5",
                   "total=1.5"), _res(), "not_gradeable"),
            (_pick("double_chance", "Double Chance - 1UP",
                   "Home or Draw"), _res(), "not_gradeable"),
            # Non-goal count totals stamped halves refuse for the
            # missing count, never grade on half goals.
            (_pick("halves", "1st Half Goal Kicks Over/Under",
                   "Over 2.5", "total=2.5"), _res(), "not_gradeable"),
            (_pick("halves", "1st Half - Total Throw-ins",
                   "Over 9.5", "total=9.5"), _res(), "not_gradeable"),
            (_pick("cards_shots_fouls_offsides",
                   "1st H Home Shots on Target O/U", "Over 1.5",
                   "total=1.5"), _res(), "not_gradeable"),
            # Player counts refuse for missing player data.
            (_pick("cards_shots_fouls_offsides", "Player Shots",
                   "Over 1.5", "total=1.5"), _res(), "not_gradeable"),
        )
        for pick, result, expected in cases:
            with self.subTest(family=pick["market_family"],
                              market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_bookings_and_booking_points_use_card_weighting(self):
        result = _res()
        # Two yellow cards and one red card in total: plain cards
        # three, bookings four, booking points forty-five.
        result["counts"] = {"cards": {
            "home": 2, "away": 1,
            "yellow": {"home": 1, "away": 1},
            "red": {"home": 1, "away": 0}}}
        cases = (
            (_pick("cards_shots_fouls_offsides",
                   "Total Bookings", "Over 3.5", "total=3.5"), "W"),
            (_pick("cards_shots_fouls_offsides",
                   "Total Booking Points", "Over 35.5",
                   "total=35.5"), "W"),
            (_pick("bookings", "Home Bookings", "Over 2.5",
                   "total=2.5"), "W"),
            (_pick("halves", "1st Half - Home Total Bookings",
                   "Over 1.5", "total=1.5"), "not_gradeable"),
            (_pick("cards_shots_fouls_offsides",
                   "Total Cards", "Over 3.5", "total=3.5"), "L"),
        )
        for pick, expected in cases:
            with self.subTest(market=pick["market"],
                              outcome=pick["outcome"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, result)["outcome"],
                    expected)

    def test_win_halves_no_complement_and_union_catalogue_stamp(self):
        # Home won the first half 1:0 and drew the second 1:1.
        got = grading.grade_goat_pick(
            _pick("both_halves", "Home To Win Both Halves", "No",
                  odds=3.0), _res())
        self.assertEqual(got["outcome"], "W")
        self.assertEqual(got["outcome_word"], "win")
        self.assertEqual(got["profit_fraction"], 1.0)
        self.assertEqual(got["profit_units"], 2.0)
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("halves", "Home Win Either Half", "No"),
                _res())["outcome"], "L")
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("halves", "Home Win Either Half", "Maybe"),
                _res())["outcome"], "not_gradeable")
        # Catalogue both-teams-to-score stamp on the union shape:
        # a 2:0 home win wins Home Team Or GG/NG Yes even though
        # the away team did not score.
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("btts", "Home Team Or GG/NG", "Yes"),
                _res(2, 0, 1, 0))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("btts", "Away Team Or GG/NG", "Yes"),
                _res(2, 0, 1, 0))["outcome"], "L")
        # Draw Or GG/NG keeps its established family and key, and
        # an invalid outcome refuses instead of raising.
        draw_pick = _pick("draw_or_btts", "Draw Or GG/NG", "Yes")
        self.assertEqual(
            grading.market_grade_key(draw_pick), "draw_or_btts")
        self.assertEqual(
            grading.grade_goat_pick(
                _pick("draw_or_btts", "Draw Or GG/NG", "Maybe"),
                _res())["outcome"], "not_gradeable")

    def test_ht_ft_exact_goals_combo_is_not_guessed(self):
        got = grading.grade_goat_pick(
            _pick("combos", "HT/FT & Exact Goals", "Draw/Away & Yes"),
            _res())
        self.assertEqual(got["outcome"], "not_gradeable")
        self.assertIn("semantics", got["reason"])


if __name__ == "__main__":
    unittest.main()
