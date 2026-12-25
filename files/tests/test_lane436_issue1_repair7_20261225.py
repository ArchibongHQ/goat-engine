"""Lane 436: Issue 1 repair round 7, lane 435 findings.

Halt held. Nothing here books, sends or generates a shippable
board. A code-first annotated GG No outcome bans like the
plain No side, with no family and with family, while mixed
GG No/Yes and GG No or GG Yes stay register-unflagged by the
register docstring. Exact zero goal outcomes judge by token
list without depending on the market spelling, so Multi-Goals
and Total Goals ban like Exact Goals. Bare 0 stays scoped to
exact and multigoals markets. Singular 0 goal and Zero goal
judge in the register. GG Yes, Goal Bounds 0-3, the Under
market No complement, Peter's Both Halves Under 1.5 No
exception and correct-score combos stay lawful.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import market_register
import oracle_native_slips as native


BANNED_CODE_FIRST = [
    ("GG/NG", "GG No (annotation)"),
    ("GG/NG", "GG-No (annotation)"),
    ("BTTS", "BTTS No (annotation)"),
    ("Both Teams To Score", "GG No (annotation)"),
]

BANNED_EXACT_ANY_MARKET = [
    ("Multi-Goals", "No goals"),
    ("Total Goals", "No goals"),
    ("Multi-Goals", "No goal"),
    ("Total Goals", "0 goals"),
    ("Multi-Goals", "Zero goals"),
    ("Exact Goals", "0 goal"),
    ("Exact Goals", "Zero goal"),
    ("Multi-Goals", "0 goal"),
    ("Total Goals", "Zero goal"),
]

LAWFUL_BOTH = [
    ("GG/NG", "Yes"),
    ("Both-Teams-To-Score", "Yes"),
    ("Goal Bounds", "0-3"),
    ("Under 2.5 Goals", "No"),
    ("Both Halves Under 1.5", "No"),
    ("Both-Halves Under 1.5", "No"),
    ("Correct Score", "0:0 or 1:1"),
    ("Correct Score", "1:1 or 0:0"),
    ("Exact Goals", "No goal or 1 goal"),
    ("Total Goals", "0"),
    ("Multi-Goals", "0"),
]


class CodeFirstAnnotatedGgNoTest(unittest.TestCase):
    def test_code_first_annotated_no_bans_with_no_family(self):
        for market, outcome in BANNED_CODE_FIRST:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    market_register.is_gg_no(market, outcome))
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))
                self.assertTrue(native.banned_direction(market, outcome))

    def test_code_first_annotated_no_bans_with_family(self):
        for family in ("btts", "gg_ng", "both_teams_to_score"):
            for market, outcome in BANNED_CODE_FIRST:
                with self.subTest(family=family, market=market,
                                  outcome=outcome):
                    self.assertTrue(market_register.is_gg_no(
                        market, outcome, family))
                    self.assertTrue(market_register.is_under_direction(
                        market, outcome, family))

    def test_mixed_code_first_stays_register_unflagged(self):
        for outcome in ("GG No/Yes", "GG No or GG Yes",
                        "BTTS No/Yes", "BTTS No or BTTS Yes"):
            with self.subTest(outcome=outcome):
                self.assertFalse(
                    market_register.is_gg_no("GG/NG", outcome))
                self.assertFalse(market_register.is_under_direction(
                    "GG/NG", outcome))


class ExactZeroAnyMarketTest(unittest.TestCase):
    def test_exact_zero_token_lists_ban_on_any_market_spelling(self):
        for market, outcome in BANNED_EXACT_ANY_MARKET:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))

    def test_native_agrees_on_plural_exact_zero_forms(self):
        for market, outcome in (
                ("Multi-Goals", "No goals"),
                ("Total Goals", "No goals"),
                ("Multi-Goals", "No goal"),
                ("Total Goals", "0 goals"),
                ("Multi-Goals", "Zero goals")):
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(native.banned_direction(market, outcome))

    def test_lawful_controls_stay_lawful_in_both(self):
        for market, outcome in LAWFUL_BOTH:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(
                    market_register.is_under_direction(market, outcome))
                self.assertFalse(native.banned_direction(market, outcome))

    def test_named_limits_unchanged(self):
        # Dotted initials pass both judges: named shape limit.
        self.assertFalse(market_register.is_under_direction(
            "B.T.T.S.", "No"))
        self.assertFalse(native.banned_direction("B.T.T.S.", "No"))
        # Annotated exact zero passes both: existing annotation
        # limit, not widened in this bounded round.
        self.assertFalse(market_register.is_under_direction(
            "Exact Goals", "No goals (annotation)"))
        self.assertFalse(native.banned_direction(
            "Exact Goals", "No goals (annotation)"))


if __name__ == "__main__":
    unittest.main()
