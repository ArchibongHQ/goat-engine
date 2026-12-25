"""Lane 414: Issue 1 repair round 4, lane 406 finding.

Halt held. Nothing here books, sends or generates a shippable
board. The register judge token-judges the both-halves and
either-half arms and judges Correct Score 0:0, so it agrees
with the native judge on ordinary punctuation variants. The
lawful Both Halves Under 1.5 No exception and lawful correct
scores stay lawful in both judges.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import market_register
import oracle_native_slips as native


BANNED = [
    # Both Halves Under Yes, punctuation and trailing words.
    ("Both Halves Under 1.5", "Yes."),
    ("Both Halves Under 1.5", "Yes - both halves"),
    ("Both Halves Under X.5", "Yes!"),
    ("Both Halves Under 1.5", "(Yes)"),
    # Both Halves Over No is the Under complement.
    ("Both Halves Over 1.5", "No."),
    ("Both Halves Over 1.5", "No - both halves"),
    # Win Either Half No, with and without the "to".
    ("Win Either Half", "No - Home"),
    ("Home To Win Either Half", "No."),
    ("Away To Win Either Half", "No - away"),
    ("Home To Score In Both Halves", "No."),
    ("Home To Score In Both Halves", "No - neither half"),
    # Correct Score exact zero, every separator spelling.
    ("Correct Score", "0:0"),
    ("Correct Score", "0-0"),
    ("Correct Score", "0 - 0"),
    ("Correct Score", "Nil-Nil"),
]

LAWFUL = [
    # Peter's named exception, plain, dashed and template.
    ("Both Halves Under 1.5", "No"),
    ("Both Halves Under 1.5", "No."),
    ("Both Halves Under 1.5", "No - both halves"),
    ("Both Halves Under X.5", "No"),
    ("Both Halves Over 1.5", "Yes"),
    ("Both Halves Over 1.5", "Yes."),
    ("Win Either Half", "Home"),
    ("Home To Win Either Half", "Yes"),
    ("Home To Score In Both Halves", "Yes."),
    # Lawful correct scores, including one-sided zero.
    ("Correct Score", "1:0"),
    ("Correct Score", "0:1"),
    ("Correct Score", "1-1"),
    ("Correct Score", "2:1"),
    ("Correct Score", "10:0"),
    # Standing lawful controls from earlier rounds.
    ("Draw No Bet", "Home"),
    ("Total Goals", "Over 2.5"),
    ("Over/Under", "Over 1.5"),
    ("Both Teams To Score", "Yes"),
    ("Under 2.5 Goals", "No"),
]


class RegisterNativeAgreementTest(unittest.TestCase):
    def test_banned_variants_ban_in_register(self):
        for market, outcome in BANNED:
            with self.subTest(market=market, outcome=outcome):
                self.assertTrue(
                    market_register.is_under_direction(market, outcome))

    def test_banned_variants_agree_with_native_where_native_judges(self):
        # Native judges both-halves-under Yes, either-half No and
        # correct score zero. Both Halves Over No and To Score In
        # Both Halves No are register arms native does not carry;
        # the register banning them is the stricter fence and is
        # asserted above, never a disagreement that ships a leg.
        for market, outcome in BANNED:
            if "Over" in market or "Score In Both" in market:
                continue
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
