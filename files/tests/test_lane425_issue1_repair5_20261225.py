"""Lane 425: Issue 1 repair round 5, lane 420 finding.

Halt held. Nothing here books, sends or generates a shippable
board. Market-name punctuation and extra spaces must not let a
banned either-half or both-halves leg past the register judge
that the board gate, acceptance and Feeling Lucky fences read.
Correct Score exact zero with a trailing annotation, and the
00:00 spelling, judge as exact zero. A 0:0 or 1:1 combo is not
exact zero only and stays lawful, as does Peter's named
Both Halves Under 1.5 No exception in hyphenated spellings.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import market_register
import oracle_native_slips as native


BANNED_REGISTER = [
    # Either-half market punctuation and spacing variants.
    ("Win-Either-Half", "No"),
    ("Win  Either  Half", "No"),
    ("Home To Win Either-Half", "No."),
    ("Away-To-Win-Either-Half", "No - away"),
    # Register-stricter arms, hyphenated and double-spaced.
    ("Both-Halves Over 1.5", "No"),
    ("Home To Score In Both-Halves", "No"),
    ("Home  To  Score  In  Both  Halves", "No."),
    # Both Halves Under Yes in hyphenated market spellings.
    ("Both-Halves Under 1.5", "Yes"),
    ("Both Halves - Under 1.5", "Yes."),
    # Correct Score exact zero, annotation and 00:00 spellings.
    ("Correct Score", "0:0 draw"),
    ("Correct Score", "Nil-Nil (no goals)"),
    ("Correct-Score", "0:0"),
    ("Correct Score", "00:00"),
    ("Correct Score", "0:0 (no goals)"),
]

# Native judges either-half No, both-halves-under Yes and
# correct score zero. Both Halves Over No and To Score In Both
# Halves No are register arms native does not carry.
BANNED_NATIVE = [
    pair for pair in BANNED_REGISTER
    if "over" not in pair[0].lower()
    and "score" not in pair[0].lower().replace("-", " ").split()
    or "correct" in pair[0].lower()
]

LAWFUL = [
    # Peter's named exception, hyphenated market spellings.
    ("Both-Halves Under 1.5", "No"),
    ("Both Halves - Under 1.5", "No"),
    ("Both-Halves Under X.5", "No."),
    ("Both-Halves Over 1.5", "Yes"),
    ("Win-Either-Half", "Home"),
    ("Home To Win Either-Half", "Yes"),
    ("Home To Score In Both-Halves", "Yes"),
    # A combo naming 0:0 beside another score is not exact
    # zero only and must not be swept in.
    ("Correct Score", "0:0 or 1:1"),
    ("Correct Score", "1:1 or 0:0"),
    # Lawful correct scores, including one-sided zero.
    ("Correct Score", "1:0"),
    ("Correct Score", "0:1"),
    ("Correct Score", "1-1 draw"),
    ("Correct Score", "10:0"),
    # Standing lawful controls.
    ("Draw No Bet", "Home"),
    ("Over/Under", "Over 1.5"),
    ("Both Teams To Score", "Yes"),
    ("Under 2.5 Goals", "No"),
]


class MarketNameNormalisationTest(unittest.TestCase):
    def test_banned_variants_ban_in_register(self):
        for market, outcome in BANNED_REGISTER:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))

    def test_banned_variants_agree_with_native_where_native_judges(self):
        for market, outcome in BANNED_NATIVE:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(native.banned_direction(market, outcome))
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))

    def test_lawful_controls_stay_lawful_in_both(self):
        for market, outcome in LAWFUL:
            with self.subTest(market=market, outcome=outcome):
                self.assertFalse(
                    market_register.is_under_direction(market, outcome))
                self.assertFalse(native.banned_direction(market, outcome))


if __name__ == "__main__":
    unittest.main()
