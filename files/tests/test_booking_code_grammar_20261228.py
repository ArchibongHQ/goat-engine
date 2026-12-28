"""Lane 4927: strict six uppercase SportyBet code grammar.

Option B from the lane 4920 audit. Census evidence: 352 of
352 real codes are exactly six uppercase alphanumeric, 72
all letter, none all digit, none lowercase, hyphen or
underscore. The dashboard CODE_SHAPE and this module share
one grammar, so report and dashboard never disagree.

Grammar is a shape fence only. A six letter word and a six
digit number pass, and a test below names that limit.
Proof of booking stays journal, reload identity and the
fresh board link click.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import booking_links  # noqa: E402

REFUSED = [
    "ABC_12",  # underscore
    "ABC-12",  # hyphen
    "abc123",  # lowercase
    "AbC123",  # mixed case
    "AB12",  # four characters
    "ABC1234",  # seven characters
    "A" * 32,  # 32 characters
    "____",  # four underscores
    "----",  # four hyphens
    "1234",  # four digits
    "STEADY5",  # seven character fake code shape
]


class BookingCodeGrammarTest(unittest.TestCase):
    def test_non_grammar_shapes_refuse_by_shape_only(self):
        for shape in REFUSED:
            with self.assertRaises(ValueError) as caught:
                booking_links.validate_share_code(shape)
            # Refusal names the shape class, never the value.
            self.assertNotIn(shape, str(caught.exception))
            with self.assertRaises(ValueError):
                booking_links.load_url(shape)

    def test_six_mixed_and_all_letter_still_book_exact_link(self):
        for shape in ("ABC123", "VKJLYH", "TEST40", "A1B2C3"):
            self.assertEqual(
                booking_links.validate_share_code(shape), shape)
            self.assertEqual(
                booking_links.load_url(shape),
                "https://www.sportybet.com/ng/?shareCode=" + shape)

    def test_named_limit_six_digit_and_six_letter_word_pass(self):
        # Grammar never proves a code was booked.
        self.assertEqual(
            booking_links.validate_share_code("123456"), "123456")
        self.assertEqual(
            booking_links.validate_share_code("FAILED"), "FAILED")

    def test_trailing_newline_and_carriage_return_refuse(self):
        # Lane 4962: Python dollar matches before a trailing
        # newline, so match with a dollar anchor let a code
        # plus newline validate and build a quoted link.
        # fullmatch closes it. Whitespace refuses, as the
        # docstring has always claimed.
        for shape in ("ABC123\n", "ABC123\r", "ABC123\r\n",
                      "\nABC123", "ABC123 ", " ABC123"):
            with self.assertRaises(ValueError):
                booking_links.validate_share_code(shape)
            with self.assertRaises(ValueError):
                booking_links.load_url(shape)
            with self.assertRaises(ValueError):
                booking_links.validated_code_info(
                    {"shareCode": shape})

    def test_mint_response_outside_grammar_stores_no_code(self):
        # A share response outside the grammar raises by shape
        # only, so validated_code_info returns no code to store.
        for shape in REFUSED:
            with self.assertRaises(ValueError) as caught:
                booking_links.validated_code_info(
                    {"shareCode": shape,
                     "shareURL": "https://www.sportybet.com/ng/"
                                 "?shareCode=" + shape})
            self.assertNotIn(shape, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
