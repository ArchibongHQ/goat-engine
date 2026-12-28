"""Lane 5495 failing-first tests for lane 5491 and 5490 blockers.

Reserved audience vocabulary derived from the claim lists, exact
plain types on the facts and code surfaces, and a configured name
at sentence end. Honest shapes stay clean.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import coordinator_report_gate as gate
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


def full(sentence, facts):
    return lint_report(sentence + " " + STAGES, facts=facts)


class ReservedVocabularyTest(unittest.TestCase):
    # Lane 5491 blocker 1 and lane 5490 fresh blocker: a state
    # shape or claim phrase word supplied as an audience name
    # folded that word to the recipient token and erased the
    # claim it should judge.
    ERASE = (
        ("access", "Subscribers have access to the board.",
         {"delivered": False}),
        ("holds", "The recipient holds codes.", {"delivered": False}),
        ("hold", "Subscribers hold the board.", {"delivered": False}),
        ("contains", "Main contains the fix.", {"merged": False}),
        ("open", "The board is open to the public.",
         {"delivered": False}),
        ("using", "Subscribers are using the board.",
         {"delivered": False}),
        ("received", "Subscribers received the board.",
         {"delivered": False}),
        ("reached", "Codes reached the recipient.",
         {"delivered": False}),
        ("part", "The fix is part of main.", {"merged": False}),
        ("can", "Subscribers can use the board.", {"delivered": False}),
        ("have", "Subscribers have the board.", {"delivered": False}),
        ("has", "Main has the fix.", {"merged": False}),
        ("got", "The recipient got the codes.", {"delivered": False}),
        ("link", "Anyone with the link can view the board.",
         {"delivered": False}),
        ("accessible", "The board is accessible to subscribers.",
         {"delivered": False}),
        ("everything", "Everything passed.", {"proven": False}),
        ("includes", "Main includes the fix.", {"merged": False}),
        ("carries", "Main carries the fix.", {"merged": False}),
        ("sit", "Codes sit with the recipient.", {"delivered": False}),
        ("sits", "The fix sits in main.", {"merged": False}),
        ("view", "Anyone with the link can view the board.",
         {"delivered": False}),
        ("use", "Subscribers can use the board.", {"delivered": False}),
        ("holding", "The recipient is holding the codes.",
         {"delivered": False}),
        ("passed", "Everything passed.", {"proven": False}),
        ("build", "The build is green.", {"proven": False}),
        ("green", "The build is green.", {"proven": False}),
        ("ci", "CI passed.", {"proven": False}),
        ("signup", "Signup is open.", {"live": False}),
        ("serving", "Serving users now.", {"live": False}),
        ("switched", "It is switched on.", {"live": False}),
        ("rolled", "It rolled out.", {"live": False}),
        ("branch", "Main branch contains the fix.", {"merged": False}),
        ("check", "Every check passed.", {"proven": False}),
        ("test", "Every test passed.", {"proven": False}),
        ("the", "The board is open to the public.",
         {"delivered": False}),
        ("is", "The board is up.", {"live": False}),
        ("to", "The board is open to the public.",
         {"delivered": False}),
        ("with", "The codes are with the recipient.",
         {"delivered": False}),
        ("in", "The fix sits in main.", {"merged": False}),
        ("of", "The fix is part of main.", {"merged": False}),
        ("on", "It is switched on.", {"live": False}),
        ("now", "Subscribers now have the board.",
         {"delivered": False}),
        ("already", "Main already has the fix.", {"merged": False}),
        ("Adaeze access", "Subscribers have access to the board.",
         {"delivered": False}),
        ("acc\u00e9ss", "Subscribers have access to the board.",
         {"delivered": False}),
    )

    def test_state_shape_word_name_cannot_erase_claim(self):
        for name, sentence, facts in self.ERASE:
            with self.subTest(name=name):
                base = full(sentence, dict(facts))
                self.assertTrue(codes(base), (name, sentence))
                with self.assertRaises(ValueError):
                    full(sentence, dict(facts, audience_names=[name]))

    def test_reserved_tokens_derive_from_claim_lists(self):
        # Guard: every literal word in a claim phrase label or
        # pattern is reserved, so a new claim phrase word cannot
        # slip past the audience refusal by list drift.
        derived = set()
        for label, pattern in linter.CLAIM_PHRASES:
            derived.update(linter._pattern_tokens(label))
            derived.update(linter._pattern_tokens(pattern))
        derived.update(linter.CLAIM_WORDS)
        derived.update(linter.STAGE_FIELDS)
        missing = derived - set(linter._RESERVED_AUDIENCE_TOKENS)
        self.assertEqual(missing, set())

    def test_honest_names_still_flag_and_substring_lawful(self):
        for name, sentence in (
                ("Adaeze", "The codes are with Adaeze at files/board.json."),
                ("Ren\u00e9e", "The codes are with Ren\u00e9e at files/board.json."),
                ("Mary-Jane",
                 "The codes are with Mary-Jane at files/board.json."),
                ("O'Brien", "The codes are with O'Brien at files/board.json."),
                ("A. Bello", "The codes are with A. Bello at files/board.json."),
                ("Adaeze Bello",
                 "The codes are with Adaeze Bello at files/board.json.")):
            with self.subTest(name=name):
                result = full(sentence, {"delivered": False,
                                         "audience_names": [name]})
                self.assertIn("CONTRADICTION_NOT_DELIVERED",
                              codes(result), codes(result))
        result = full("The board is live.",
                      {"live": False, "audience_names": ["Olive"]})
        self.assertTrue(codes(result), codes(result))
        result = full("Subscribers have the board.",
                      {"delivered": False, "audience_names": ["Haven"]})
        self.assertTrue(codes(result), codes(result))


class SentenceEndNameTest(unittest.TestCase):
    # Lane 5490 fresh blocker: the edge bound dot neighbour on
    # either side meant a sentence-final full stop blocked a
    # configured name at sentence end.
    def assert_end_flags(self, name, sentence):
        result = full(sentence, {"delivered": False,
                                 "audience_names": [name]})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result),
                      (name, sentence, codes(result)))

    def test_name_at_sentence_end_flags(self):
        self.assert_end_flags("Adaeze", "The codes are with Adaeze.")
        self.assert_end_flags("Adaeze Bello",
                              "The codes are with Adaeze Bello.")
        self.assert_end_flags("A. Bello", "The codes are with A. Bello.")
        self.assert_end_flags("Mary-Jane",
                              "The codes are with Mary-Jane.")
        self.assert_end_flags("Adaeze", "Codes reached Adaeze.")
        self.assert_end_flags("Adaeze", "The board reached Adaeze.")
        self.assert_end_flags("J.", "The codes are with J.")
        self.assert_end_flags("Adaeze", "The codes are with Adaeze")
        self.assert_end_flags("Adaeze", "The codes are with Adaeze, today.")

    def test_dot_joining_word_characters_still_blocks(self):
        # A dot joining word characters makes a different token:
        # a domain or file shape carrying the name is not the
        # recipient standing alone.
        for sentence in ("The codes are with adaeze.example today.",
                         "The codes are with www.adaeze today.",
                         "The codes are with adaeze2 today.",
                         "The codes are with xadaeze today."):
            with self.subTest(sentence=sentence):
                result = full(sentence, {"delivered": False,
                                         "audience_names": ["Adaeze"]})
                self.assertNotIn("CONTRADICTION_NOT_DELIVERED",
                                 codes(result), codes(result))


class BadStr(str):
    def strip(self, *args):
        raise RuntimeError("boom")


class BadList(list):
    def __len__(self):
        raise RuntimeError("boom")


class BadTuple(tuple):
    def __len__(self):
        raise RuntimeError("boom")


class BadDict(dict):
    def __contains__(self, key):
        raise RuntimeError("boom")

    def get(self, *args):
        raise RuntimeError("boom")


class BadCodeStr(str):
    def __len__(self):
        raise RuntimeError("boom")


class BadFloat(float):
    def __lt__(self, other):
        raise RuntimeError("boom")


class SubclassSurfaceTest(unittest.TestCase):
    # Lane 5491 blocker 2: subclass shapes on the facts and
    # code surfaces crashed unnamed instead of refusing by name.
    def test_subclass_shapes_refuse_by_name(self):
        calls = (
            ("facts dict subclass", lambda: channel(
                "Hello.", facts=BadDict(delivered=False))),
            ("codes list subclass", lambda: channel(
                "Code ABC123 here.", expected_codes=BadList(["ABC123"]))),
            ("codes tuple subclass", lambda: channel(
                "Code ABC123 here.", expected_codes=BadTuple(["ABC123"]))),
            ("code str subclass", lambda: channel(
                "Code ABC123 here.",
                expected_codes=[BadCodeStr("ABC123")])),
            ("text str subclass", lambda: channel(BadStr("Hello."))),
            ("state str subclass", lambda: channel(
                "Hello.", facts={"merged_scope": BadStr("local")})),
            ("number subclass", lambda: channel(
                "Hello.",
                facts={"expected_goals_consumed": BadFloat(1.5)})),
            ("gate codes list subclass", lambda: gate._check_codes(
                BadList(["ABC123"]))),
            ("gate codes tuple subclass", lambda: gate._check_codes(
                BadTuple(["ABC123"]))),
            ("gate code str subclass", lambda: gate._check_codes(
                [BadCodeStr("ABC123")])),
        )
        for label, call in calls:
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    call()

    def test_honest_plain_shapes_unchanged(self):
        result = channel("Code ABC123 here.", facts={"delivered": False},
                         expected_codes=["ABC123"])
        self.assertNotIn("EXACT_CODE_NOT_PRESERVED", codes(result))
        result = channel("Code ABC123 here.", facts={},
                         expected_codes=("ABC123",))
        self.assertNotIn("EXACT_CODE_NOT_PRESERVED", codes(result))
        gate._check_codes(["ABC123"])
        gate._check_codes(("ABC123",))
        result = channel(
            "Hello.", facts={"merged_scope": "local",
                             "expected_goals_consumed": 1.5})
        self.assertIsInstance(result["findings"], list)


if __name__ == "__main__":
    unittest.main()
