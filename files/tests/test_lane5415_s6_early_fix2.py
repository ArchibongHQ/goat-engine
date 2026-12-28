"""Lane 5415 failing-first tests for the six lane 5400 blockers.

Every hostile shape here passed, crashed, or escaped on head
94f26616. Honest shapes stay clean.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import report_claim_linter as linter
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


class DefaultIgnorableClassTest(unittest.TestCase):
    # Blocker 1: one complete default ignorable class serves the
    # scan copy and the hostile format refusal.
    SHAPES = (
        "\u17b4", "\u17b5", "\u115f", "\u1160", "\u3164", "\uffa0",
        "\u180f", "\ufff0", "\ufff8", "\u2065",
        "\u2800", "\ufffc",
    )

    def test_split_claim_word_detected_or_refused(self):
        for char in self.SHAPES:
            with self.subTest(codepoint=hex(ord(char))):
                found = codes(channel("Board is li" + char + "ve."))
                self.assertTrue(
                    "CLAIM_WITHOUT_EVIDENCE" in found
                    or "CONTROL_OR_FORMAT_CHARACTERS" in found,
                    found)

    def test_honest_accented_decomposed_emoji_clean(self):
        result = channel(
            "Cafe\u0301 note for the family "
            "\U0001f468\u200d\U0001f469\u200d\U0001f467 today.")
        self.assertTrue(result["ok"], codes(result))


class DuplicateVerificationTest(unittest.TestCase):
    # Blocker 2: a duplicated verification sentence must not name
    # its own lane claim.
    SENTENCE = ("Lane 9 reports fixed, coordinator verified the "
                "artefact at head abcdef1234.")

    def test_duplicate_does_not_self_name(self):
        single = lint_report(STAGES + " " + self.SENTENCE, facts={},
                             profile="coordinator")
        double = lint_report(
            STAGES + " " + self.SENTENCE + " " + self.SENTENCE,
            facts={}, profile="coordinator")
        self.assertIn("LANE_CLAIM_UNVERIFIED", codes(single))
        self.assertIn("LANE_CLAIM_UNVERIFIED", codes(double))

    def test_distinct_verification_still_escapes(self):
        text = (STAGES + " Lane 9 reports fixed. Coordinator "
                "verified fixed in the artefact at head abcdef1234.")
        result = lint_report(text, facts={}, profile="coordinator")
        self.assertNotIn("LANE_CLAIM_UNVERIFIED", codes(result))


class HostileFactShapeTest(unittest.TestCase):
    # Blocker 3: hostile fact shapes refuse by name, bounded.
    def test_huge_integer_key_refuses_by_name(self):
        with self.assertRaises(ValueError) as caught:
            channel("Hello.", facts={10 ** 5000: 1})
        self.assertIn("unknown", str(caught.exception))
        self.assertLess(len(str(caught.exception)), 300)

    def test_huge_container_state_refuses_bounded(self):
        with self.assertRaises(ValueError) as caught:
            channel("Hello.",
                    facts={"merged_scope": list(range(200000))})
        self.assertIn("merged_scope", str(caught.exception))
        self.assertLess(len(str(caught.exception)), 300)

    def test_honest_mistyped_fact_still_refuses_by_name(self):
        with self.assertRaises(ValueError) as caught:
            channel("Hello.", facts={"merged_scope": "Local"})
        self.assertIn("merged_scope", str(caught.exception))


class ExactCodeBoundaryTest(unittest.TestCase):
    # Blocker 4: blank, filler and object neighbours join the token.
    def test_joined_shapes_not_preserved(self):
        for char in ("\u2800", "\ufffc", "\u3164", "\u17b4",
                     "\u115f", "\uffa0"):
            with self.subTest(codepoint=hex(ord(char))):
                result = channel("Code ABC123" + char + "XYZ.",
                                 expected_codes=["ABC123"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED",
                              codes(result))

    def test_honest_punctuation_boundary_clean(self):
        result = channel("Code (ABC123).", expected_codes=["ABC123"])
        self.assertNotIn("EXACT_CODE_NOT_PRESERVED", codes(result))


class DashLookalikeTest(unittest.TestCase):
    # Blocker 5: the reader dash class is complete.
    def test_dash_lookalikes_refused(self):
        for char in ("\u2e17", "\u2017", "\u203e", "\uff3f"):
            with self.subTest(codepoint=hex(ord(char))):
                self.assertIn("BANNED_DASH",
                              codes(channel("Word" + char + "word.")))

    def test_hyphen_minus_lawful(self):
        result = channel("A well-known word.")
        self.assertNotIn("BANNED_DASH", codes(result))


class CacheByteBoundTest(unittest.TestCase):
    # Blocker 6: caches retain only sentences under a size bound.
    def test_long_sentences_not_retained(self):
        linter._mask_quoted.cache_clear()
        linter._claimed_labels.cache_clear()
        long_sentence = "word " * 4000 + "live."
        linter._mask_quoted(long_sentence)
        linter._claimed_labels(long_sentence)
        self.assertEqual(linter._mask_quoted.cache_info().currsize, 0)
        self.assertEqual(
            linter._claimed_labels.cache_info().currsize, 0)

    def test_short_sentences_still_cached_and_same_verdict(self):
        linter._claimed_labels.cache_clear()
        first = linter._claimed_labels("Board is live.")
        second = linter._claimed_labels("Board is live.")
        self.assertEqual(first, second)
        self.assertEqual(
            linter._claimed_labels.cache_info().currsize, 1)


if __name__ == "__main__":
    unittest.main()
