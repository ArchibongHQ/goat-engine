"""Lane 433: Issue 1 repair round 6, lane 430 finding.

Halt held. Nothing here books, sends or generates a shippable
board. The register judge normalises the market name, so its
GG-No arm must judge that same normalised form. A hyphenated
or double-spaced Both Teams To Score No leg must ban with no
family recorded, as the board gate calls it, and with family
recorded, as acceptance and Feeling Lucky call it. Exact-goal
outcomes judge by token form, so No-goal and No goals ban like
No goal. GG Yes, Goal Bounds 0-3, the Under-market No
complement and Peter's Both Halves Under 1.5 No exception stay
lawful. Mixed Yes/No stays unflagged in the register by its
docstring, and B.T.T.S. No stays a named limit in both judges.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import market_register
import oracle_native_slips as native


BANNED_GG_NO_FAMILY = [
    ("Both-Teams-To-Score", "No"),
    ("Both  Teams  To  Score", "No"),
    ("GG-NG", "No"),
    ("GG NG", "No"),
    ("Both-Teams-To-Score", "N/G"),
    ("Both_Teams_To_Score", "No."),
    ("GG/NG", "No"),
    ("Both Teams To Score", "No"),
    ("GG/NG", "No (GG No)"),
    ("1X2 & GG-NG", "Home & GG No"),
]

BANNED_EXACT = [
    ("Exact-Goals", "No-goal"),
    ("Multigoals", "No goals"),
    ("Exact Goals", "No  goal"),
    ("Exact Goals", "No-goals"),
    ("Goal Range", "No goals"),
    ("Exact Goals", "0"),
    ("Exact Goals", "No goal"),
    ("Exact Goals", "0 goals"),
    ("Multigoals", "Zero goals"),
]

LAWFUL = [
    ("GG/NG", "Yes"),
    ("Both-Teams-To-Score", "Yes"),
    ("Both  Teams  To  Score", "Yes."),
    ("Goal Bounds", "0-3"),
    ("Under 2.5 Goals", "No"),
    ("Both-Halves Under 1.5", "No"),
    ("Both Halves - Under 1.5", "No"),
    ("Correct Score", "0:0 or 1:1"),
    ("Correct Score", "1:1 or 0:0"),
    ("Exact Goals", "1 goal"),
    ("Exact Goals", "2 goals"),
    ("Exact Goals", "No goal or 1 goal"),
    ("Draw No Bet", "Home"),
    ("Over/Under", "Over 1.5"),
]


class GgArmNormalisedMarketTest(unittest.TestCase):
    def test_gg_no_variants_ban_with_no_family(self):
        for market, outcome in BANNED_GG_NO_FAMILY:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))
                self.assertTrue(
                    market_register.is_gg_no(market, outcome))
                self.assertTrue(native.banned_direction(market, outcome))

    def test_gg_no_variants_ban_with_family(self):
        for family in ("btts", "gg_ng", "both_teams_to_score"):
            for market, outcome in BANNED_GG_NO_FAMILY:
                with self.subTest(family=family, market=market,
                                  outcome=outcome):
                    self.assertTrue(market_register.is_under_direction(
                        market, outcome, family))
                    self.assertTrue(market_register.is_gg_no(
                        market, outcome, family))

    def test_exact_outcome_token_forms_ban(self):
        for market, outcome in BANNED_EXACT:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))

    def test_lawful_controls_stay_lawful_in_both(self):
        for market, outcome in LAWFUL:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(
                    market_register.is_under_direction(market, outcome))
                self.assertFalse(native.banned_direction(market, outcome))

    def test_named_divergence_and_limit_unchanged(self):
        # Mixed half GG outcomes stay unflagged in the register
        # by its docstring. Native bans the No token. That
        # divergence is intentional and not changed here.
        self.assertFalse(market_register.is_under_direction(
            "Both Teams To Score", "Yes/No"))
        self.assertFalse(market_register.is_gg_no(
            "Both-Teams-To-Score", "Yes/No"))
        self.assertFalse(market_register.is_gg_no(
            "Both-Teams-To-Score", "No/Yes"))
        # Dotted initials pass both judges: named shape limit.
        self.assertFalse(market_register.is_under_direction(
            "B.T.T.S.", "No"))
        self.assertFalse(native.banned_direction("B.T.T.S.", "No"))


if __name__ == "__main__":
    unittest.main()
