"""Lane 5482 failing-first tests for lane 5477 and 5478 blockers.

Audience folding, exact code separator neighbours and exact code
shape inside the expected code. Honest shapes stay clean.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import coordinator_report_gate as gate
from report_claim_linter import lint_report


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def channel(text, **kwargs):
    return lint_report(text, profile="channel", **kwargs)


class AudienceFoldingTest(unittest.TestCase):
    # Lane 5477 blocker and lane 5478 blocker 1: the audience
    # pattern was built from the raw name against the normalised
    # scan copy, claim words supplied as names erased claims,
    # dotted initials never matched and subclass shapes crashed.
    def assert_named_flags(self, name, sentence):
        result = lint_report(
            sentence + " " + STAGES,
            facts={"delivered": False, "audience_names": [name]})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result),
                      (name, sentence, codes(result)))

    def test_accented_name_flags_accented_and_plain_text(self):
        self.assert_named_flags(
            "Ren\u00e9e", "The codes are with Ren\u00e9e at files/board.json.")
        self.assert_named_flags(
            "Ren\u00e9e", "The codes are with Renee at files/board.json.")
        self.assert_named_flags(
            "Renee", "The codes are with Ren\u00e9e at files/board.json.")

    def test_apostrophe_name_flags_both_apostrophe_shapes(self):
        self.assert_named_flags(
            "O'Brien", "The codes are with O\u2019Brien at files/board.json.")
        self.assert_named_flags(
            "O\u2019Brien", "The codes are with O'Brien at files/board.json.")

    def test_honest_name_shapes_flag(self):
        for name, sentence in (
                ("Adaeze", "The codes are with Adaeze at files/board.json."),
                ("Mary-Jane",
                 "The codes are with Mary-Jane at files/board.json."),
                ("Adaeze Bello",
                 "The codes are with Adaeze  Bello at files/board.json."),
                ("A. Bello",
                 "The codes are with A. Bello at files/board.json."),
                ("J.", "The codes are with J. at files/board.json.")):
            with self.subTest(name=name):
                self.assert_named_flags(name, sentence)

    def test_vocabulary_names_refuse_by_name(self):
        for name in ("live", "delivered", "codes", "board", "recipient",
                     "owner", "merged", "proven", "ready", "main",
                     "Live.", "board is live", "Adaeze live"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    channel("Hello.", facts={"audience_names": [name]})

    def test_claim_word_name_cannot_erase_claim(self):
        with self.assertRaises(ValueError):
            channel("The board is live.",
                    facts={"live": False, "audience_names": ["live"]})

    def test_subclass_shapes_refuse_by_name(self):
        class BadStr(str):
            def strip(self, *args):
                raise RuntimeError("boom")

        class BadList(list):
            def __len__(self):
                raise RuntimeError("boom")

        for names in ([BadStr("Adaeze")], BadList(["Adaeze"])):
            with self.subTest(names=type(names).__name__):
                with self.assertRaises(ValueError):
                    channel("Hello.", facts={"audience_names": names})

    def test_generic_recipient_unchanged(self):
        result = lint_report(
            "The codes are with the recipient at files/board.json. "
            + STAGES, facts={"delivered": False})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_exact_code_reads_original_text(self):
        result = channel(
            "Code ABC123 here.",
            facts={"audience_names": ["Adaeze"]},
            expected_codes=["ABC123"])
        self.assertNotIn("EXACT_CODE_NOT_PRESERVED", codes(result))


class CodeBoundaryTest(unittest.TestCase):
    # Lane 5478 blocker 2: separator neighbours beside the
    # middle dot shapes counted a joined code as preserved.
    SEPARATORS = ("\u2022", "\u22c5", "\u2219", "\u2024",
                  "\u2e31", "\u2e33", "\u16eb")

    def test_separator_joined_code_not_preserved(self):
        for char in self.SEPARATORS:
            with self.subTest(codepoint=hex(ord(char))):
                result = channel(
                    "Code ABC123" + char + "XYZ printed.",
                    expected_codes=["ABC123"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))

    def test_separator_before_code_not_preserved(self):
        for char in self.SEPARATORS:
            with self.subTest(codepoint=hex(ord(char))):
                result = channel(
                    "Code XYZ" + char + "ABC123 printed.",
                    expected_codes=["ABC123"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))

    def test_honest_boundaries_clean(self):
        for text in ("Code (ABC123).", 'Code "ABC123".',
                     "Code ABC123, printed.", "Code ABC123\nNext.",
                     "Code ABC123. Next sentence."):
            with self.subTest(text=text):
                result = channel(text, expected_codes=["ABC123"])
                self.assertNotIn("EXACT_CODE_NOT_PRESERVED",
                                 codes(result))


class CodeShapeTest(unittest.TestCase):
    # Lane 5478 blocker 2: whitespace, combining mark, banned
    # dash and bullet shapes inside the expected code itself
    # read as a lawful code shape at checker and gate.
    HOSTILE = ("AB CD", "AB\u00a0CD", "AB\u0301CD", "AB\u2014CD",
               "AB\u2013CD", "AB\u2022CD", "AB\ufe0fCD", "AB\tCD")

    def test_hostile_code_shape_refuses_checker(self):
        for code in self.HOSTILE:
            with self.subTest(code=ascii(code)):
                with self.assertRaises(ValueError):
                    channel("Code printed.", expected_codes=[code])

    def test_hostile_code_shape_refuses_gate(self):
        for code in self.HOSTILE:
            with self.subTest(code=ascii(code)):
                with self.assertRaises(ValueError):
                    gate._check_codes([code])

    def test_honest_code_shapes_clean(self):
        for code in ("ABC123", "ABC-123", "ABC_123"):
            with self.subTest(code=code):
                result = channel("Code " + code + " printed.",
                                 expected_codes=[code])
                self.assertNotIn("EXACT_CODE_NOT_PRESERVED",
                                 codes(result))
                gate._check_codes([code])


if __name__ == "__main__":
    unittest.main()
