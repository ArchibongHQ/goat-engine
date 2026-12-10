#!/usr/bin/env python3
"""Tests for item 5b grading.py (ORACLE import item 5).

Run: python3 -m unittest discover -s tests -v   (from builds/item5/)
or:  python3 tests/test_item5_grading.py

Covers: quarter-line half-win/half-loss (-0.75, +0.25, -1.25) via
ORACLE's verbatim grade_asian_handicap / grade_asian_total, whole-line
pushes, half lines cannot push, invalid line refused, the TS-bug case
(Over 2.25 at exactly 2 goals is a HALF-LOSS, not a push -- and Under
2.25 at exactly 2 is a half-win), DC de-vig x2 trap, DNB/DC EV
arithmetic (rule 25), grade_goat_pick dispatch across the 16 canonical
families, and the profit_units conversion.

ORACLE letters (verbatim, do not rename): W win, V half-win, P push,
U half-loss, L loss.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
import oracle_grading as og

# grade_asian_handicap(goals_for, goals_against, line) -> word
# grade_asian_total(total_goals, line, side) -> word
LETTER = og.RESULT_LETTER


def ah_line(line, hg, ag, side="home"):
    """ORACLE letter for an AH line, from the home side's perspective."""
    if side == "home":
        word = og.grade_asian_handicap(hg, ag, line)
    else:
        word = og.grade_asian_handicap(ag, hg, line)
    return LETTER[word]


def total_line(line, total, side):
    return LETTER[og.grade_asian_total(total, line, side)]


class TestQuarterLines(unittest.TestCase):
    def test_ah_minus_075_half_win(self):
        # Home -0.75, home wins 1-0: -1.0 line pushes, -0.5 line wins -> V.
        self.assertEqual(ah_line(-0.75, 1, 0), "V")

    def test_ah_minus_075_full_win(self):
        self.assertEqual(ah_line(-0.75, 2, 0), "W")

    def test_ah_minus_075_full_loss(self):
        # 0-0 draw: both split lines lose -> L.
        self.assertEqual(ah_line(-0.75, 0, 0), "L")

    def test_ah_plus_025_half_win(self):
        # Away +0.25, away draws 1-1: +0.5 line wins, 0.0 line pushes -> V.
        self.assertEqual(ah_line(0.25, 1, 1, side="away"), "V")

    def test_ah_plus_025_full_loss(self):
        # Away +0.25, away loses 0-1: both split lines lose -> L.
        self.assertEqual(ah_line(0.25, 1, 0, side="away"), "L")

    def test_ah_plus_025_full_win(self):
        # Away +0.25, away wins 1-0: both split lines win -> W.
        self.assertEqual(ah_line(0.25, 0, 1, side="away"), "W")

    def test_ah_minus_125_half_loss(self):
        # Home -1.25, home wins 1-0: -1.0 pushes, -1.5 loses -> U.
        self.assertEqual(ah_line(-1.25, 1, 0), "U")

    def test_ah_minus_125_full_win(self):
        self.assertEqual(ah_line(-1.25, 2, 0), "W")

    def test_total_275_half_win(self):
        # Over 2.75, 3 goals: 2.5 wins, 3.0 pushes -> V.
        self.assertEqual(total_line(2.75, 3, "over"), "V")

    def test_total_275_half_loss(self):
        # Under 2.75, 3 goals: 2.5 loses, 3.0 pushes -> U.
        self.assertEqual(total_line(2.75, 3, "under"), "U")

    def test_total_225_both_sides(self):
        # Over 2.25, 3 goals: both split lines win -> W.
        self.assertEqual(total_line(2.25, 3, "over"), "W")
        # Over 2.25, 2 goals: 2.0 pushes, 2.5 loses -> U.
        self.assertEqual(total_line(2.25, 2, "over"), "U")
        # Under 2.25, 2 goals: 2.0 pushes, 2.5 wins -> V.
        self.assertEqual(total_line(2.25, 2, "under"), "V")

    def test_team_total_quarter(self):
        self.assertEqual(total_line(1.25, 1, "over"), "U")
        self.assertEqual(total_line(1.25, 2, "over"), "W")


class TestTsBugCase(unittest.TestCase):
    def test_over_225_at_exactly_2_is_half_loss_not_push(self):
        """The TS calibrationFeed.settlePick bug: it graded Over 2.25 at
        exactly 2 goals as a PUSH. It is a half-loss (U): the 2.0 split
        pushes and the 2.5 split loses. ORACLE's grade_asian_total gets
        this right; this test fails if the TS logic is ever used."""
        self.assertEqual(total_line(2.25, 2, "over"), "U")
        self.assertNotEqual(total_line(2.25, 2, "over"), "P")

    def test_under_225_at_exactly_2_is_half_win_not_push(self):
        self.assertEqual(total_line(2.25, 2, "under"), "V")
        self.assertNotEqual(total_line(2.25, 2, "under"), "P")


class TestWholeAndHalfLines(unittest.TestCase):
    def test_whole_line_push_ah(self):
        self.assertEqual(ah_line(-1.0, 1, 0), "P")
        self.assertEqual(ah_line(2.0, 2, 0, side="away"), "P")

    def test_whole_line_push_total(self):
        self.assertEqual(total_line(2.0, 2, "over"), "P")
        self.assertEqual(total_line(3.0, 3, "under"), "P")

    def test_half_line_cannot_push(self):
        for line in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5):
            for hg in range(0, 4):
                for ag in range(0, 4):
                    self.assertNotEqual(ah_line(line, hg, ag), "P", f"AH {line} {hg}-{ag} pushed")
                    self.assertNotEqual(total_line(line, hg + ag, "over"), "P",
                                        f"total {line} {hg}-{ag} pushed")

    def test_quarter_line_never_full_push(self):
        for line in (-1.75, -0.75, -0.25, 0.25, 1.25, 2.75):
            for hg in range(0, 4):
                for ag in range(0, 4):
                    self.assertNotEqual(ah_line(line, hg, ag), "P", f"AH {line} {hg}-{ag} pushed")


class TestInvalidLinesRefused(unittest.TestCase):
    def test_non_quarter_refused(self):
        for bad in (0.1, 0.3, 1.1, 2.2, -0.6):
            self.assertFalse(og.is_settleable_line(bad), f"line {bad} accepted")
            with self.assertRaises(ValueError, msg=f"line {bad}"):
                grading.parse_line(bad)

    def test_non_numeric_refused(self):
        for bad in ("1.5x", None, float("nan"), float("inf")):
            with self.assertRaises(ValueError, msg=f"line {bad!r}"):
                grading.parse_line(bad)

    def test_grade_goat_pick_refuses_invalid_line(self):
        # AH pick with a non-quarter line -> not_gradeable, never guessed.
        pick = {"market_family": "asian_handicap", "market": "Asian Handicap",
                "specifier": "hcp=-0.6", "outcome": "Home (-0.6)", "odds": 1.90}
        result = {"home_score": 1, "away_score": 0, "source": "gismo:match_info"}
        grade = grading.grade_goat_pick(pick, result)
        self.assertEqual(grade["outcome"], "not_gradeable")
        self.assertIn("refusing to guess", grade["reason"])


class TestGradeGoatPickDispatch(unittest.TestCase):
    def setUp(self):
        self.res_21 = {"home_score": 2, "away_score": 1, "ht_home": 1, "ht_away": 0,
                       "source": "gismo:match_info"}
        self.res_11 = {"home_score": 1, "away_score": 1, "ht_home": 0, "ht_away": 0,
                       "source": "gismo:match_info"}

    def _pick(self, fam, market, outcome, spec="", odds=1.80):
        return {"market_family": fam, "market": market, "outcome": outcome,
                "specifier": spec, "odds": odds}

    def test_1x2_dnb_dc_btts(self):
        self.assertEqual(grading.grade_goat_pick(
            self._pick("1x2", "1X2", "Home"), self.res_21)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("1x2", "1X2", "Draw"), self.res_21)["outcome"], "L")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("draw_no_bet", "Draw No Bet", "Home"), self.res_11)["outcome"], "P")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("double_chance", "Double Chance", "Home or Draw"), self.res_21)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("double_chance", "Double Chance", "Home or Away"), self.res_11)["outcome"], "L")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("btts", "Both Teams To Score", "Yes"), self.res_21)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("btts", "Both Teams To Score", "No"), self.res_21)["outcome"], "L")

    def test_totals_and_ah_and_team_totals(self):
        self.assertEqual(grading.grade_goat_pick(
            self._pick("totals", "Over/Under", "Over 2.5", "total=2.5"), self.res_21)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("asian_handicap", "Asian Handicap", "Home (-0.75)", "hcp=-0.75", 1.90),
            self.res_21)["outcome"], "V")  # 2-1: -1.0 pushes (1-goal win), -0.5 wins -> half-win
        self.assertEqual(grading.grade_goat_pick(
            self._pick("team_totals", "Home O/U", "Over 1.5", "total=1.5"), self.res_21)["outcome"], "W")
        self.assertEqual(grading.grade_goat_pick(
            self._pick("team_totals", "Away O/U", "Under 1.5", "total=1.5"), self.res_21)["outcome"], "W")

    def test_win_either_half_uses_oracle_definition(self):
        # Home wins H1 1-0, loses H2 0-1 -> W (outscored in a half).
        # The legacy "led at HT or FT" rule would also say W here, so use
        # the discriminating case: home LOSES H1 0-1, WINS H2 1-0, draws
        # the match 1-1 -> W under ORACLE (won a half), L under legacy.
        res = {"home_score": 1, "away_score": 1, "ht_home": 0, "ht_away": 1,
               "source": "gismo:match_info"}
        pick = {"market_family": "halves", "market": "Home Win Either Half",
                "outcome": "Home", "specifier": "", "odds": 1.50}
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "W")

    def test_result_and_totals_dc_sides(self):
        # F-234: "Double Chance & Total" legs. The side is a DC pair
        # (Home/Draw = 1X, Home/Away = 12, Draw/Away = X2) AND the total
        # must land. All three legs are the 7 Dec 2026 board's DC-side
        # picks, graded against their delivered final scores.
        cases = [
            # (outcome, home, away, expected)
            ("Draw/Away & Over 1.5", 0, 2, "W"),   # Plymouth 0-2: X2 + total 2
            ("Home/Away & Over 1.5", 1, 2, "W"),   # Sheff Utd U21 1-2: 12 + total 3
            ("Home/Draw & Over 1.5", 6, 1, "W"),   # Molynes 6-1: 1X + total 7
            ("Home/Away & Over 1.5", 1, 1, "L"),   # draw kills 12
            ("Draw/Away & Over 1.5", 0, 0, "L"),   # total 0 kills Over
            ("Draw/Away & Under 1.5", 2, 0, "L"),  # home win kills X2
            ("Home/Draw & Under 1.5", 0, 0, "W"),  # 1X + total 0
        ]
        for outcome, hg, ag, expected in cases:
            res = {"home_score": hg, "away_score": ag,
                   "ht_home": 0, "ht_away": 0, "source": "gismo:match_info"}
            pick = self._pick("result_and_totals", "Double Chance & Total",
                              outcome, "total=1.5")
            self.assertEqual(
                grading.grade_goat_pick(pick, res)["outcome"], expected,
                f"{outcome} {hg}-{ag}")

    def test_result_and_totals_plain_side_still_grades(self):
        # Guard: the plain-side AND path is unchanged by the DC extension.
        res = {"home_score": 2, "away_score": 1,
               "ht_home": 1, "ht_away": 0, "source": "gismo:match_info"}
        pick = self._pick("result_and_totals", "Result & Total Goals",
                          "Home & Over 2.5", "total=2.5")
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "W")
        res = {"home_score": 1, "away_score": 1,
               "ht_home": 0, "ht_away": 0, "source": "gismo:match_info"}
        pick = self._pick("result_and_totals", "Result & Total Goals",
                          "Home & Over 1.5", "total=1.5")
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "L")
    def test_handicap_3way_grades_from_outcome_label(self):
        # F-235: 3-way handicap (market 14 "Handicap"). The (h:a) in the
        # outcome label is a starting score added to the FT scoreline;
        # Draw (h:a) is a payable outcome, not a push. All 8 legs are the
        # 7 Dec 2026 board's handicap_3way picks, graded here against
        # their delivered final scores.
        cases = [
            # (outcome, specifier, home, away, expected)
            ("Away (0:2)", "", 3, 0, "L"),   # Dinamo City 3-0: adj 3-2 Home
            ("Away (0:2)", "", 3, 1, "L"),   # Netanya 3-1: adj 3-3 Draw
            ("Away (0:2)", "", 2, 0, "L"),   # Viborg 2-0: adj 2-2 Draw
            ("Away (0:2)", "", 3, 0, "L"),   # Dinamo Bucuresti 3-0: adj 3-2 Home
            ("Home (3:0)", "hcp=3:0", 1, 6, "L"),  # Als Omonia 1-6: adj 4-6 Away
            ("Home (3:0)", "", 2, 3, "W"),   # Anorthosis 2-3: adj 5-3 Home
            ("Home (2:0)", "", 3, 1, "W"),   # Jong Utrecht 3-1: adj 5-1 Home
            ("Home (2:0)", "", 3, 1, "W"),   # Jong PSV 3-1: adj 5-1 Home
        ]
        for outcome, spec, hg, ag, expected in cases:
            res = {"home_score": hg, "away_score": ag,
                   "ht_home": 0, "ht_away": 0, "source": "gismo:match_info"}
            pick = self._pick("handicap_3way", "Handicap", outcome, spec)
            self.assertEqual(
                grading.grade_goat_pick(pick, res)["outcome"], expected,
                f"{outcome} {spec} {hg}-{ag}")

    def test_handicap_3way_draw_and_refusals(self):
        # Draw (0:2) wins exactly when the adjusted score is level.
        res = {"home_score": 2, "away_score": 0,
               "ht_home": 0, "ht_away": 0, "source": "gismo:match_info"}
        pick = self._pick("handicap_3way", "Handicap", "Draw (0:2)")
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "W")
        # A specifier that disagrees with the outcome label is a
        # contradictory record: refuse, never guess which one is right.
        pick = self._pick("handicap_3way", "Handicap", "Home (3:0)", "hcp=0:2")
        grade = grading.grade_goat_pick(pick, res)
        self.assertEqual(grade["outcome"], "not_gradeable")
        self.assertIn("disagrees", grade["reason"])
        # An outcome without the (h:a) handicap cannot be graded.
        pick = self._pick("handicap_3way", "Handicap", "Away")
        grade = grading.grade_goat_pick(pick, res)
        self.assertEqual(grade["outcome"], "not_gradeable")
        self.assertIn("unparseable handicap_3way outcome", grade["reason"])

    def test_to_qualify_not_gradeable(self):
        pick = self._pick("to_qualify", "To Qualify", "Home")
        grade = grading.grade_goat_pick(pick, self.res_21)
        self.assertEqual(grade["outcome"], "not_gradeable")
        self.assertIn("tie outcome", grade["reason"])

    def test_no_result(self):
        pick = self._pick("1x2", "1X2", "Home")
        grade = grading.grade_goat_pick(pick, None)
        self.assertEqual(grade["outcome"], "no_result")

    def test_corners_without_counts_not_gradeable(self):
        # match_details counts absent -> not_gradeable, never zero-filled.
        pick = self._pick("corners", "Total Corners", "Over 3.5", "total=3.5")
        grade = grading.grade_goat_pick(pick, self.res_21)
        self.assertEqual(grade["outcome"], "not_gradeable")

    def test_corners_with_counts_grade(self):
        res = dict(self.res_21, counts={"corners": {"home": 4, "away": 0}})
        pick = self._pick("corners", "Total Corners", "Over 3.5", "total=3.5")
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "W")


class TestDevigTrapAndEv(unittest.TestCase):
    def test_dc_devig_x2_trap(self):
        """ORACLE-measured trap: de-vigging the DC ladder a second time.

        Coventry v Ipswich 1X2 2.44/3.59/3.03. Correct: de-vig the 1X2
        ONCE, then fair 12 = 1 / (1 - P(draw)). Buggy: take the book's DC
        12 odds (1.32) and divide its implied probability by the 1X2
        booksum AGAIN -- that removes the margin twice and understates
        the fair odds (1.344 vs the correct 1.376). Our function must
        return the correct value, not the double-de-vigged one.
        """
        p_home, p_draw, p_away = grading.devig_1x2(2.44, 3.59, 3.03)
        self.assertAlmostEqual(p_home + p_draw + p_away, 1.0, places=9)
        fair = grading.dc_fair_odds_from_1x2(p_home, p_draw, p_away)
        self.assertAlmostEqual(fair["12"], 1.376, delta=0.005)
        self.assertAlmostEqual(fair["1X"], 1.0 / (p_home + p_draw), places=9)
        self.assertAlmostEqual(fair["X2"], 1.0 / (p_draw + p_away), places=9)
        booksum = 1 / 2.44 + 1 / 3.59 + 1 / 3.03
        buggy_p12 = (1 / 1.32) / booksum
        buggy_fair_12 = 1.0 / buggy_p12
        self.assertAlmostEqual(buggy_fair_12, 1.344, delta=0.005)
        self.assertNotAlmostEqual(fair["12"], buggy_fair_12, delta=0.01)

    def test_dnb_fair_and_ev(self):
        """Rule 25 worked example: Vizela v Braga, P(win) 39%, P(draw) 25%."""
        fair = grading.dnb_fair_odds(0.39, 0.25)
        self.assertAlmostEqual(fair, 1.92, delta=0.01)
        edge = grading.ev_edge(0.39, 2.05, fair)
        self.assertAlmostEqual(edge, 5.0, delta=0.2)
        # The not-lose method would claim +19.6 -- the EV method must not.
        self.assertLess(edge, 10.0)

    def test_ev_edge_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            grading.ev_edge(1.2, 2.0, 1.9)
        with self.assertRaises(ValueError):
            grading.dnb_fair_odds(0.6, 0.5)  # sums > 1

    def test_profit_units(self):
        self.assertAlmostEqual(grading.profit_units(1.0, 1.69), 0.69)
        self.assertAlmostEqual(grading.profit_units(0.5, 1.69), 0.345)
        self.assertAlmostEqual(grading.profit_units(0.0, 1.69), 0.0)
        self.assertAlmostEqual(grading.profit_units(-0.5, 1.69), -0.5)
        self.assertAlmostEqual(grading.profit_units(-1.0, 1.69), -1.0)
        with self.assertRaises(ValueError):
            grading.profit_units(1.0, 1.0)


class TestGradeGoatPickDec2026Gaps(unittest.TestCase):
    """8 Dec 2026 board legs that stayed not_gradeable (F-236/F-237/F-239).

    Every case is a real leg from the 8 Dec board, graded here against its
    delivered final score (FT/HT from scores.json). Expected outcomes were
    hand-verified from the scores, not copied from the investigation's
    summary: halves DC 10W/4L; fh_over5 5W; sh_over5 1L; second_half_goals
    3W/5L; handicap_3way 9W/1L; excluded 5W/2L; result_and_totals 5W/1L.
    """

    def _res(self, hg, ag, ht_hg=0, ht_ag=0):
        return {"home_score": hg, "away_score": ag,
                "ht_home": ht_hg, "ht_away": ht_ag,
                "source": "gismo:match_info"}

    def _pick(self, fam, market, outcome, spec="", odds=1.80):
        return {"market_family": fam, "market": market, "outcome": outcome,
                "specifier": spec, "odds": odds}

    def test_digits_line_zero_pads_half_lines(self):
        # Fix 2: the docstring promises 0.5 -> '05'; the code returned '5',
        # which oracle parse_total_line refuses (< 2 digits).
        self.assertEqual(grading._digits_line(0.5), "05")
        self.assertEqual(grading._digits_line(1.5), "15")
        self.assertEqual(grading._digits_line(2.0), "20")
        self.assertEqual(grading._digits_line(2.25), "225")

    def test_digits_line_zero_pads_quarter_lines(self):
        # Adversarial review (9 Dec 2026): sub-1.0 quarter lines
        # mis-encoded -- 0.25 -> '25' parses as 2.5 in the oracle.
        # The x100 branch is zero-padded to 3 digits so '025' parses
        # as 0.25 (oracle _digits_line: len 3 -> n/100).
        self.assertEqual(grading._digits_line(0.25), "025")
        self.assertEqual(grading._digits_line(0.75), "075")
        self.assertEqual(grading._digits_line(2.25), "225")
        self.assertEqual(grading._digits_line(1.5), "15")

    def test_halves_double_chance_8dec(self):
        # Fix 1: 2nd Half Double Chance has no total specifier; the halves
        # branch bailed before the DC logic. (FT, HT) -> SH score decides.
        cases = [
            # (outcome, ft_h, ft_a, ht_h, ht_a, expected)
            ("Draw or Away", 3, 0, 3, 0, "W"),   # SH 0-0 draw
            ("Home or Draw", 2, 2, 0, 0, "W"),   # SH 2-2 draw
            ("Home or Draw", 1, 0, 0, 0, "W"),   # SH 1-0 home
            ("Home or Draw", 3, 1, 1, 1, "W"),   # SH 2-0 home
            ("Home or Draw", 0, 4, 0, 2, "L"),   # SH 0-2 away
            ("Draw or Away", 3, 2, 2, 1, "W"),   # SH 1-1 draw
            ("Draw or Away", 2, 2, 1, 2, "L"),   # SH 1-0 home
            ("Draw or Away", 2, 2, 2, 0, "W"),   # SH 0-2 away
            ("Home or Draw", 2, 1, 2, 0, "L"),   # SH 0-1 away
            ("Home or Draw", 3, 0, 2, 0, "W"),   # SH 1-0 home
            ("Home or Draw", 1, 1, 1, 1, "W"),   # SH 0-0 draw
            ("Home or Draw", 3, 0, 0, 0, "W"),   # SH 3-0 home
            ("Home or Draw", 3, 2, 2, 1, "W"),   # SH 1-1 draw
            ("Draw or Away", 1, 0, 0, 0, "L"),   # SH 1-0 home
        ]
        for outcome, fh, fa, hh, ha, expected in cases:
            pick = self._pick("halves", "2nd Half - Double Chance", outcome)
            got = grading.grade_goat_pick(pick, self._res(fh, fa, hh, ha))
            self.assertEqual(got["outcome"], expected,
                             f"{outcome} FT {fh}-{fa} HT {hh}-{ha}: {got}")

    def test_first_half_over_05_8dec(self):
        # Fix 2: fh_over5 never parsed. All five 1st Half Over 0.5 legs won.
        cases = [(0, 1, 0, 1), (1, 0, 1, 0), (5, 2, 2, 2),
                 (1, 4, 0, 4), (0, 1, 0, 1)]
        for fh, fa, hh, ha in cases:
            pick = self._pick("halves", "1st Half - Over/Under",
                              "Over 0.5", "total=0.5")
            got = grading.grade_goat_pick(pick, self._res(fh, fa, hh, ha))
            self.assertEqual(got["outcome"], "W", f"FT {fh}-{fa} HT {hh}-{ha}")

    def test_second_half_over_05_8dec(self):
        # Fix 2, second half: FT 2-0, HT 2-0 -> SH 0-0, Over 0.5 loses.
        pick = self._pick("halves", "2nd Half - Total", "Over 0.5", "total=0.5")
        got = grading.grade_goat_pick(pick, self._res(2, 0, 2, 0))
        self.assertEqual(got["outcome"], "L")

    def test_second_half_goals_8dec(self):
        # Fix 3 (F-239): 2nd-half goals = FT - HT.
        cases = [
            # (outcome, spec, ft_h, ft_a, ht_h, ht_a, expected)
            ("Over 0.5", "total=0.5", 0, 0, 0, 0, "L"),  # SH 0
            ("Over 1.5", "total=1.5", 8, 0, 3, 0, "W"),  # SH 5
            ("Over 2", "total=2", 0, 1, 0, 1, "L"),      # SH 0
            ("Over 1.5", "total=1.5", 5, 1, 4, 1, "L"),  # SH 1
            ("Over 1.5", "total=1.5", 1, 1, 0, 1, "L"),  # SH 1
            ("Over 0.5", "total=0.5", 1, 6, 0, 2, "W"),  # SH 5
            ("Over 1.5", "total=1.5", 2, 1, 1, 0, "W"),  # SH 2
            ("Over 1.5", "total=1.5", 1, 1, 1, 0, "L"),  # SH 1
        ]
        for outcome, spec, fh, fa, hh, ha, expected in cases:
            pick = self._pick("second_half_goals", "2nd Half - Total",
                              outcome, spec)
            got = grading.grade_goat_pick(pick, self._res(fh, fa, hh, ha))
            self.assertEqual(got["outcome"], expected,
                             f"{outcome} FT {fh}-{fa} HT {hh}-{ha}: {got}")

    def test_second_half_goals_needs_half_time(self):
        # No HT score -> not_gradeable, never graded from FT alone.
        res = {"home_score": 2, "away_score": 1,
               "ht_home": None, "ht_away": None, "source": "gismo:match_info"}
        pick = self._pick("second_half_goals", "2nd Half - Total",
                          "Over 0.5", "total=0.5")
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"],
                         "not_gradeable")

    def test_second_half_goals_corrupt_half_time_refused(self):
        # Adversarial review (9 Dec 2026): HT must be plausible
        # (0 <= HT <= FT per side). FT 1-0 with HT 2-0 is impossible;
        # grading it off FT-HT arithmetic would silently mis-grade.
        res = {"home_score": 1, "away_score": 0,
               "ht_home": 2, "ht_away": 0, "source": "gismo:match_info"}
        pick = self._pick("second_half_goals", "2nd Half - Total",
                          "Under 0.5", "total=0.5")
        got = grading.grade_goat_pick(pick, res)
        self.assertEqual(got["outcome"], "not_gradeable", got)

    def test_handicap_3way_8dec(self):
        # Fix 4 (already in repo main via F-235): the 10 8 Dec legs.
        cases = [
            # (outcome, ft_h, ft_a, expected)
            ("Away (0:3)", 4, 2, "W"),   # adj 4-5 away
            ("Away (0:2)", 2, 2, "W"),   # adj 2-4 away
            ("Away (0:1)", 1, 0, "L"),   # adj 1-1 draw
            ("Away (0:3)", 3, 2, "W"),   # adj 3-5 away
            ("Home (2:0)", 1, 2, "W"),   # adj 3-2 home
            ("Away (0:2)", 2, 2, "W"),   # adj 2-4 away
            ("Away (0:2)", 0, 1, "W"),   # adj 0-3 away
            ("Away (0:2)", 2, 1, "W"),   # adj 2-3 away
            ("Away (0:2)", 1, 1, "W"),   # adj 1-3 away
            ("Away (0:2)", 1, 3, "W"),   # adj 1-5 away
        ]
        for outcome, fh, fa, expected in cases:
            pick = self._pick("handicap_3way", "Handicap", outcome)
            got = grading.grade_goat_pick(pick, self._res(fh, fa))
            self.assertEqual(got["outcome"], expected,
                             f"{outcome} FT {fh}-{fa}: {got}")

    def test_excluded_number_of_goals_8dec(self):
        # Fix 5 (F-236): "not k" from the engine's own pricing definition.
        # Bands are exhaustive: '3+' reads as 3 or more, confirmed from the
        # book's outcome ladder for the Koldingq leg (0/1/2/3+).
        cases = [
            # (market, outcome, ft_h, ft_a, expected)
            ("Excluded Goals", "2", 1, 0, "W"),        # total 1 != 2
            ("Excluded Goals", "3", 3, 2, "W"),        # total 5 != 3
            ("Excluded Goals - Away", "1", 3, 1, "L"), # away 1 == 1
            ("Excluded Goals - Away", "0", 4, 0, "L"), # away 0 == 0
            ("Excluded Goals - Away", "3+", 2, 0, "W"),  # away 0 < 3
            ("Excluded Goals - Away", "1", 4, 0, "W"), # away 0 != 1
            ("Excluded Goals - Home", "1", 2, 3, "W"), # home 2 != 1
        ]
        for market, outcome, fh, fa, expected in cases:
            pick = self._pick("excluded_number_of_goals", market, outcome)
            got = grading.grade_goat_pick(pick, self._res(fh, fa))
            self.assertEqual(got["outcome"], expected,
                             f"{market} {outcome} FT {fh}-{fa}: {got}")

    def test_excluded_band_top_is_three_or_more(self):
        # The '3+' band: away 3, 4, 5 goals all lose; away 2 wins.
        for away, expected in ((3, "L"), (4, "L"), (5, "L"), (2, "W")):
            pick = self._pick("excluded_number_of_goals",
                              "Excluded Goals - Away", "3+")
            got = grading.grade_goat_pick(pick, self._res(1, away))
            self.assertEqual(got["outcome"], expected, f"away {away}")

    def test_excluded_half_variants_grade_on_the_half_total(self):
        # Adversarial review (9 Dec 2026, CRITICAL): half variants must
        # grade on the HALF total, never the FT total. "Excluded Goals -
        # 1st Half" is a real priced market (analyse_batch4, build_batch5,
        # 8 Dec verdicts.json); the old code fell through to the match
        # total and silently mis-graded it.
        cases = [
            # (market, outcome, ft_h, ft_a, ht_h, ht_a, expected)
            ("Excluded Goals - 1st Half", "1", 1, 0, 0, 0, "W"),  # 1H 0 != 1
            ("Excluded Goals - 1st Half", "0", 1, 0, 0, 0, "L"),  # 1H 0 == 0
            ("Excluded Goals - 1st Half", "3+", 2, 1, 3, 0, "L"),  # 1H 3 >= 3
            ("Excluded Goals - 1st Half", "3+", 2, 1, 1, 0, "W"),  # 1H 1 < 3
            ("Excluded Goals - 2nd Half", "3", 2, 1, 1, 0, "W"),  # SH 2 != 3
            ("Excluded Goals - 2nd Half", "2", 2, 1, 1, 0, "L"),  # SH 2 == 2
            ("Excluded Number of Goals - First Half", "1", 1, 0, 0, 0, "W"),
        ]
        for market, outcome, fh, fa, hh, ha, expected in cases:
            pick = self._pick("excluded_number_of_goals", market, outcome)
            got = grading.grade_goat_pick(pick, self._res(fh, fa, hh, ha))
            self.assertEqual(got["outcome"], expected,
                             f"{market} {outcome} FT {fh}-{fa} HT {hh}-{ha}: {got}")

    def test_excluded_half_variant_without_half_time_is_not_gradeable(self):
        res = {"home_score": 1, "away_score": 0,
               "ht_home": None, "ht_away": None, "source": "gismo:match_info"}
        pick = self._pick("excluded_number_of_goals",
                          "Excluded Goals - 1st Half", "1")
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"],
                         "not_gradeable")

    def test_excluded_unknown_suffix_fails_closed(self):
        # An unrecognised market suffix must never default to the match
        # total. D-12: it is a market with no grading rule, so it fails
        # loudly (raises) instead of going silently not_gradeable.
        pick = self._pick("excluded_number_of_goals",
                          "Excluded Goals - Extra Time", "1")
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(pick, self._res(1, 0))

    def test_excluded_top_band_must_match_the_scope(self):
        # Top bands are per scope: match 5+, team/half 3+. A '+' outcome
        # that is not the scope's top band is not a real book band --
        # never guess it as one.
        pick = self._pick("excluded_number_of_goals", "Excluded Goals", "3+")
        got = grading.grade_goat_pick(pick, self._res(1, 0))
        self.assertEqual(got["outcome"], "not_gradeable", got)
        pick = self._pick("excluded_number_of_goals", "Excluded Goals", "5+")
        got = grading.grade_goat_pick(pick, self._res(3, 2))
        self.assertEqual(got["outcome"], "L", got)  # total 5 >= 5
        got = grading.grade_goat_pick(pick, self._res(2, 1))
        self.assertEqual(got["outcome"], "W", got)  # total 3 < 5

    def test_result_and_totals_or_markets_8dec(self):
        # Fix 6: "Team Or Over/Under X.5" Yes is a union (side wins OR
        # total clears); the 8 Dec legs, plus the DC+total leg (already
        # handled by the F-234 DC-AND path in repo main).
        cases = [
            # (market, outcome, spec, ft_h, ft_a, expected)
            ("Away Team Or Over X.5", "Yes", "total=2.5", 4, 2, "W"),
            ("Home Team Or Over X.5", "Yes", "total=2.5", 0, 2, "L"),
            ("Away Team Or Under X.5", "Yes", "total=2.5", 3, 5, "W"),
            ("Away Team Or Over X.5", "Yes", "total=2.5", 1, 2, "W"),
            ("Home Team Or Over X.5", "Yes", "total=2.5", 1, 0, "W"),
            ("Double Chance & Total", "Home/Away & Over 1.5",
             "total=1.5", 0, 3, "W"),
        ]
        for market, outcome, spec, fh, fa, expected in cases:
            pick = self._pick("result_and_totals", market, outcome, spec)
            got = grading.grade_goat_pick(pick, self._res(fh, fa, 1, 1))
            self.assertEqual(got["outcome"], expected,
                             f"{market} {outcome} FT {fh}-{fa}: {got}")

    def test_result_and_totals_or_under_union_is_not_over(self):
        # F-249: oracle _grade_full routed _or_under through the OVER
        # union. Home loses 0-1 with total 1 < 2.5: the Under union wins.
        pick = self._pick("result_and_totals", "Home Team Or Under X.5",
                          "Yes", "total=2.5")
        got = grading.grade_goat_pick(pick, self._res(0, 1, 0, 1))
        self.assertEqual(got["outcome"], "W", got)
        # And the complement: same scores, outcome No -> the union held,
        # so No loses.
        pick = self._pick("result_and_totals", "Home Team Or Under X.5",
                          "No", "total=2.5")
        got = grading.grade_goat_pick(pick, self._res(0, 1, 0, 1))
        self.assertEqual(got["outcome"], "L", got)
        # Over union, No: home loses and total stays under -> No wins.
        pick = self._pick("result_and_totals", "Home Team Or Over X.5",
                          "No", "total=2.5")
        got = grading.grade_goat_pick(pick, self._res(0, 2, 0, 1))
        self.assertEqual(got["outcome"], "W", got)

    def test_result_and_totals_draw_or_markets(self):
        # Adversarial review (9 Dec 2026): the Draw form has no "Team"
        # ("Draw Or Over X.5", build_batch5.py:1433) and the old regex
        # missed it, leaving the leg not_gradeable though the oracle
        # settles draw_or_over/draw_or_under.
        cases = [
            # (market, outcome, spec, ft_h, ft_a, expected)
            ("Draw Or Over X.5", "Yes", "total=2.5", 1, 1, "W"),  # draw
            ("Draw Or Over X.5", "No", "total=2.5", 1, 1, "L"),   # union held
            ("Draw Or Over X.5", "Yes", "total=2.5", 3, 0, "W"),  # total 3
            ("Draw Or Over X.5", "Yes", "total=2.5", 1, 0, "L"),  # neither
            ("Draw Or Under X.5", "Yes", "total=2.5", 0, 0, "W"),  # draw
            ("Draw Or Under X.5", "Yes", "total=2.5", 3, 0, "L"),  # neither
        ]
        for market, outcome, spec, fh, fa, expected in cases:
            pick = self._pick("result_and_totals", market, outcome, spec)
            got = grading.grade_goat_pick(pick, self._res(fh, fa, 1, 1))
            self.assertEqual(got["outcome"], expected,
                             f"{market} {outcome} FT {fh}-{fa}: {got}")

    def test_result_and_totals_or_whole_line_is_not_gradeable(self):
        # Adversarial review (9 Dec 2026): a union can only be strictly
        # W/L on a half line. On a whole line the total leg can push, so
        # the union/No settlement is undefined -- fail closed instead of
        # complementing a pushable union.
        pick = self._pick("result_and_totals", "Home Team Or Over X.5",
                          "Yes", "total=2.0")
        got = grading.grade_goat_pick(pick, self._res(0, 2, 0, 1))
        self.assertEqual(got["outcome"], "not_gradeable", got)
        pick = self._pick("result_and_totals", "Home Team Or Over X.5",
                          "No", "total=2.0")
        got = grading.grade_goat_pick(pick, self._res(0, 2, 0, 1))
        self.assertEqual(got["outcome"], "not_gradeable", got)


if __name__ == "__main__":
    unittest.main()
