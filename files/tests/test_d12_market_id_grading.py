#!/usr/bin/env python3
"""D-12 regression: grade by market id, not family.

On 8 Dec 2026, 51 legs came back not_gradeable because whole families
had no grading branch (halves-DC, handicap_3way, second_half_goals,
excluded_number_of_goals, halves 0.5-line legs, result-and-totals
OR/DC combos). PR #82 added the branches; D-12 makes the rule travel
with the market's own id/line, so a market with no rule fails loudly
(NoGradingRuleError) instead of going silently ungradeable.

The fixture is the 51 legs reproduced from the re-scored 8 Dec run
(daily-runs/2026-12-08/scores.json, re-scored 9 Dec 2026): pick +
FT/HT result + expected grade per leg. 37W / 14L, in the exact
composition of the original gap: halves-DC 14, handicap_3way 10,
second_half_goals 8, excluded_number_of_goals 7, halves-0.5 6,
result-and-totals OR/DC 6.

Run: python3 -m unittest tests.test_d12_market_id_grading (from files/)
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
import scoring

FIXTURE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "fixtures", "d12_8dec_51_legs.json")


def _pick(market_family, market, outcome, specifier="", odds=1.50,
          eventId="sr:match:1"):
    return {"eventId": eventId, "market_family": market_family,
            "market": market, "outcome": outcome,
            "specifier": specifier, "odds": odds}


def _res(home=2, away=1, ht_home=1, ht_away=0):
    return {"home_score": home, "away_score": away,
            "ht_home": ht_home, "ht_away": ht_away,
            "source": "gismo:match_info"}


class TestD12EightDecFiftyOne(unittest.TestCase):
    def test_fixture_loads_and_composition_matches_the_gap(self):
        with open(FIXTURE) as f:
            data = json.load(f)
        legs = data["legs"]
        self.assertEqual(len(legs), 51)
        shapes = {}
        for leg in legs:
            shapes[leg["shape"]] = shapes.get(leg["shape"], 0) + 1
        self.assertEqual(shapes, {
            "halves-DC": 14, "handicap_3way": 10,
            "second_half_goals": 8, "excluded_number_of_goals": 7,
            "halves-0.5": 6, "result_and_totals-OR/DC": 6})
        expected = [leg["expected"] for leg in legs]
        self.assertEqual(expected.count("W"), 37)
        self.assertEqual(expected.count("L"), 14)

    def test_all_51_legs_now_grade_with_the_expected_outcome(self):
        with open(FIXTURE) as f:
            legs = json.load(f)["legs"]
        for leg in legs:
            with self.subTest(event=leg["eventId"], shape=leg["shape"],
                              market=leg["market"], outcome=leg["outcome"]):
                ft = leg["result"].split("-")
                ht = (leg["ht_result"].split("-")
                      if leg.get("ht_result") else (None, None))
                row = {"home_score": int(ft[0]), "away_score": int(ft[1]),
                       "ht_home": int(ht[0]) if ht[0] is not None else None,
                       "ht_away": int(ht[1]) if ht[1] is not None else None,
                       "source": "gismo:match_info"}
                pick = {"eventId": leg["eventId"],
                        "market_family": leg["market_family"],
                        "market": leg["market"], "outcome": leg["outcome"],
                        "specifier": leg.get("specifier", ""),
                        "odds": leg.get("odds")}
                got = grading.grade_goat_pick(pick, row)
                self.assertNotEqual(got["outcome"], "not_gradeable",
                                    (leg, got))
                self.assertEqual(got["outcome"], leg["expected"],
                                 (leg, got))


class TestMarketGradeKey(unittest.TestCase):
    def test_plain_families_key_is_the_family(self):
        for fam in ("1x2", "double_chance", "draw_no_bet", "asian_handicap",
                    "totals", "asian_totals", "team_totals", "btts",
                    "second_half_goals", "goal_bounds", "handicap_3way",
                    "to_qualify", "corners"):
            self.assertEqual(
                grading.market_grade_key(_pick(fam, "M", "Home")), fam)

    def test_halves_key_carries_shape_and_half(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "halves", "Home Win Either Half", "Home")), "halves:weh")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "halves", "1st Half - Double Chance", "Home or Draw")),
            "halves:dc:fh")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "halves", "2nd Half - Double Chance", "Home or Draw")),
            "halves:dc:sh")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "halves", "1st Half - Total", "Over 0.5",
                specifier="total=0.5")), "halves:totals:fh")
        # A halves market naming no half has no rule to apply.
        self.assertIsNone(grading.market_grade_key(_pick(
            "halves", "Double Chance", "Home or Draw")))
        self.assertIsNone(grading.market_grade_key(_pick(
            "halves", "Total", "Over 0.5", specifier="total=0.5")))

    def test_both_halves_key_carries_direction(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "both_halves", "Both Halves Under 1.5", "Yes")),
            "both_halves:under")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "both_halves", "Both Halves Over 1.5", "Yes")),
            "both_halves:over")
        self.assertIsNone(grading.market_grade_key(_pick(
            "both_halves", "Both Halves 1.5", "Yes")))

    def test_count_key_carries_the_stat(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "cards_shots_fouls_offsides", "Total Cards", "Over 3.5")),
            "count:cards")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "cards_shots_fouls_offsides",
                "Home Shots on Target", "Over 4.5")), "count:sot")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "cards_shots_fouls_offsides", "Total Shots", "Over 9.5")),
            "count:shots")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "cards_shots_fouls_offsides", "Total Fouls", "Over 9.5")),
            "count:fouls")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "cards_shots_fouls_offsides",
                "Total Offsides", "Over 2.5")), "count:offsides")
        # Lane 104: a known count family whose stat is absent from
        # the result feed carries an unavailable key and refuses by
        # name, instead of stopping scoring for the whole board.
        self.assertEqual(grading.market_grade_key(_pick(
            "cards_shots_fouls_offsides", "Total Throw-ins", "Over 9.5")),
            "count:unavailable")

    def test_excluded_key_carries_the_scope(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "excluded_number_of_goals", "Excluded Goals", "2")),
            "excluded:match")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "excluded_number_of_goals", "Excluded Goals - Home", "2")),
            "excluded:home")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "excluded_number_of_goals", "Excluded Goals - Away", "2")),
            "excluded:away")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "excluded_number_of_goals",
                "Excluded Goals - 1st Half", "1")), "excluded:first_half")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "excluded_number_of_goals",
                "Excluded Goals - 2nd Half", "1")), "excluded:second_half")
        self.assertIsNone(grading.market_grade_key(_pick(
            "excluded_number_of_goals", "Excluded Goals - Extra Time", "1")))

    def test_result_and_totals_key_carries_the_shape(self):
        self.assertEqual(
            grading.market_grade_key(_pick(
                "result_and_totals", "Home Team Or Over X.5", "Yes")),
            "result_and_totals:or")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "result_and_totals", "Result & Total Goals",
                "Home/Draw & Over 2.5")), "result_and_totals:dc_and")
        self.assertEqual(
            grading.market_grade_key(_pick(
                "result_and_totals", "Result & Total Goals",
                "Home & Over 2.5")), "result_and_totals:and")
        self.assertIsNone(grading.market_grade_key(_pick(
            "result_and_totals", "Result & Total Goals", "Garbage")))

    def test_tagless_full_time_over_under_is_totals(self):
        # Tier 1 calibrated-pool slip legs carry market_family=None;
        # the full-time Over/Under market is unambiguously totals
        # (10 Dec 2026: the "3 odds" slip's 5 legs blocked scoring).
        self.assertEqual(
            grading.market_grade_key(_pick(
                None, "Over/Under", "Over 1.5", specifier="total=1.5")),
            "totals")
        # Anything else tag-less still has no rule.
        self.assertIsNone(grading.market_grade_key(_pick(
            None, "Something Else", "Home")))

    def test_unknown_family_has_no_key(self):
        # shots_on_target used to be the live example here; Phase 1
        # landed its rule (see test_phase1_grading_rules), so the
        # unknown example is now a family nobody has wired in.
        self.assertIsNone(grading.market_grade_key(_pick(
            "brand_new_family", "Something", "Home")))


class TestTaglessOverUnderGrades(unittest.TestCase):
    def test_tagless_over_1_5_grades_from_the_scoreline(self):
        pick = _pick(None, "Over/Under", "Over 1.5", specifier="total=1.5")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 1))["outcome"], "W")
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(1, 0))["outcome"], "L")

    def test_tagless_half_over_under_grades_via_exact_name(self):
        # Exact-name resolver (11 Dec settlement): tagless half totals
        # resolve to the halves family and grade; unknown tagless
        # markets still fail loudly (D-12).
        graded = grading.grade_goat_pick(
            _pick(None, "1st Half - Over/Under", "Over 0.5",
                  specifier="total=0.5"), _res())
        self.assertIn(graded["outcome"], ("W", "L", "P"))
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick(None, "Something Else", "Home"), _res())


class TestLoudFailure(unittest.TestCase):
    def test_unknown_family_raises(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("brand_new_family", "Something", "Home"), _res())

    def test_unavailable_count_stat_refuses_by_name(self):
        # Lane 104: throw-ins are a known offered count shape, but
        # the result feed carries no throw-in count. The pick is
        # not_gradeable with the reason; it does not raise and stop
        # scoring, learning, settlement and health for the board.
        got = grading.grade_goat_pick(
            _pick("cards_shots_fouls_offsides", "Total Throw-ins",
                  "Over 9.5", specifier="total=9.5"), _res())
        self.assertEqual(got["outcome"], "not_gradeable")
        self.assertIn("does not carry", got["reason"])

    def test_unrecognised_excluded_scope_raises(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("excluded_number_of_goals",
                      "Excluded Goals - Extra Time", "1"), _res())

    def test_both_halves_without_direction_raises(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("both_halves", "Both Halves 1.5", "Yes",
                      specifier="total=1.5"), _res())

    def test_halves_without_a_half_raises(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("halves", "Double Chance", "Home or Draw"), _res())
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("halves", "Total", "Over 0.5",
                      specifier="total=0.5"), _res())

    def test_result_and_totals_garbage_outcome_raises(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("result_and_totals", "Result & Total Goals",
                      "Garbage"), _res())

    def test_oracle_market_type_with_no_rule_raises(self):
        # Second layer: a market type the oracle itself has no rule for
        # (not just a GOAT AI family/shape gap) also fails loudly.
        import oracle_grading as og
        mr = og.MatchResult(home_goals=2, away_goals=1,
                            home_goals_ht=1, away_goals_ht=0,
                            source="gismo:match_info")
        with self.assertRaises(grading.NoGradingRuleError) as ctx:
            grading._grade_via_leg("no_such_market_xyz", mr, 1.50)
        self.assertIn("no_such_market_xyz", str(ctx.exception))

    def test_error_names_the_market(self):
        with self.assertRaises(grading.NoGradingRuleError) as ctx:
            grading.grade_goat_pick(
                _pick("brand_new_family", "Something", "Home",
                      eventId="sr:match:999"), _res())
        msg = str(ctx.exception)
        self.assertIn("brand_new_family", msg)
        self.assertIn("sr:match:999", msg)


class TestDataRefusalsStillNotGradeable(unittest.TestCase):
    # The boundary of D-12: a market WITH a rule but missing or
    # unparseable data is still a refusal, not a loud failure.
    def test_totals_without_specifier_is_not_gradeable(self):
        got = grading.grade_goat_pick(
            _pick("totals", "Over/Under", "Over 2.5"), _res())
        self.assertEqual(got["outcome"], "not_gradeable")

    def test_to_qualify_is_not_gradeable(self):
        got = grading.grade_goat_pick(
            _pick("to_qualify", "To Qualify", "Home"), _res())
        self.assertEqual(got["outcome"], "not_gradeable")

    def test_second_half_goals_without_half_time_is_not_gradeable(self):
        got = grading.grade_goat_pick(
            _pick("second_half_goals", "2nd Half - Total", "Over 0.5",
                  specifier="total=0.5"),
            _res(ht_home=None, ht_away=None))
        self.assertEqual(got["outcome"], "not_gradeable")

    def test_corners_without_counts_is_not_gradeable(self):
        got = grading.grade_goat_pick(
            _pick("corners", "Away Team Total Corners", "Over 3.5",
                  specifier="total=3.5"), _res())
        self.assertEqual(got["outcome"], "not_gradeable")

    def test_halves_dc_with_unparseable_outcome_is_not_gradeable(self):
        # Rule exists (halves:dc:fh); the outcome text is bad data.
        got = grading.grade_goat_pick(
            _pick("halves", "1st Half - Double Chance", "Garbage"), _res())
        self.assertEqual(got["outcome"], "not_gradeable")


class TestScoringFailsLoud(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _write_board(self, market_family, market, outcome, specifier):
        verdicts = [{
            "eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
            "league": "Test", "kickoff_wat": "2026-12-01 15:00:00+01:00",
            "verdict": "SELECTION", "market": market,
            "market_family": market_family, "market_id": "99",
            "specifier": specifier, "outcome": outcome, "odds": 1.90,
            "confidence": 65, "raw_prob": 68, "raw_edge": 4.0,
            "combined_score": 55.0, "pivoted": False, "thin_data": False}]
        results = {
            "date": "2026-12-01", "source": "gismo:match_info",
            "fixtures_total": 1, "fixtures_with_result": 1,
            "missing_count": 0,
            "fixtures": [{
                "eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
                "home_score": 2, "away_score": 1,
                "ht_home": 1, "ht_away": 0,
                "status": "Ended", "source": "gismo:match_info"}]}
        with open(os.path.join(self.run_dir, "verdicts.json"), "w") as f:
            json.dump(verdicts, f)
        with open(os.path.join(self.run_dir, "results.json"), "w") as f:
            json.dump(results, f)

    def test_board_with_a_ruleless_market_raises_and_writes_nothing(self):
        self._write_board("brand_new_family", "Something",
                          "Home", "")
        with self.assertRaises(grading.NoGradingRuleError):
            scoring.main(["--run-dir", self.run_dir])
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "scores.json")))
        self.assertFalse(os.path.exists(
            os.path.join(self.run_dir, "outcome_rows.json")))

    def test_board_with_a_ruled_market_still_scores(self):
        self._write_board("totals", "Over/Under", "Over 2.5", "total=2.5")
        rc = scoring.main(["--run-dir", self.run_dir])
        self.assertEqual(rc, 0)


class TestUnknownFamilyResolvesByMarketName(unittest.TestCase):
    """13 Dec 2026: Overnight slip legs carried market_family="unknown"
    (their verdicts carried the real family) and nightly scoring
    exited 2 on a Goal Bounds leg. "unknown" is a missing family:
    resolve from the market name/id as for null; a name with no rule
    still fails loudly."""

    def test_unknown_goal_bounds_grades(self):
        got = grading.grade_goat_pick(
            _pick("unknown", "Goal Bounds", "1-3"), _res(2, 1))
        self.assertEqual(got["outcome"], "W")
        got = grading.grade_goat_pick(
            _pick("unknown", "Goal Bounds", "1-3"), _res(0, 0))
        self.assertEqual(got["outcome"], "L")

    def test_unknown_other_overnight_shapes_grade(self):
        cases = [
            (_pick("unknown", "Away O/U", "Over 1.5",
                   specifier="total=1.5"), _res(0, 2), "W"),
            (_pick("unknown", "Home O/U", "Over 1.5",
                   specifier="total=1.5"), _res(2, 0), "W"),
            (_pick("unknown", "1st Half - Over/Under", "Over 0.5",
                   specifier="total=0.5"), _res(2, 1, 1, 0), "W"),
            (_pick("unknown", "Both Halves Under X.5", "No",
                   specifier="total=1.5"), _res(2, 1, 1, 0), "W"),
        ]
        for pick, res, expected in cases:
            with self.subTest(market=pick["market"]):
                self.assertEqual(
                    grading.grade_goat_pick(pick, res)["outcome"], expected)

    def test_unknown_totals_market_18_grades(self):
        pick = _pick("unknown", "Over/Under", "Over 1.5",
                     specifier="total=1.5")
        pick["market_id"] = "18"
        self.assertEqual(
            grading.grade_goat_pick(pick, _res(2, 1))["outcome"], "W")

    def test_unknown_with_ruleless_name_still_fails_loud(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("unknown", "Something New", "Home"), _res())


if __name__ == "__main__":
    unittest.main()
