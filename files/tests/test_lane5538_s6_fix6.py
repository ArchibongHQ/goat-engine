"""Lane 5538 failing-first tests for lane 5519 blockers.

Inline judged vocabulary in the reserved audience set, a
configured name beside a sentence dot with no following space,
and exact plain types for the profile and facts keys. Honest
names and honest plain shapes stay unchanged.
"""

import os
import sys
import time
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


class InlineVocabularyReservedTest(unittest.TestCase):
    # Lane 5519 blocker 1: vocabulary judged inline in
    # lint_report, the three odds shapes and the shorthand
    # tokens, sat outside the derived reserved set, so a
    # supplied name that was an inline word folded that word
    # to the recipient token and erased the claim.
    ERASE = (
        ("filled", "The 3 odds slip is filled."),
        ("rebuilt", "The 3 odds slip was rebuilt."),
        ("populated", "The 3 odds slip is populated."),
        ("legs", "The 3 odds carries 4 legs."),
        ("combined", "The 3 odds legs combined."),
        ("slip", "The 3 odds filled slip stands."),
        ("trial", "The 3 odds free trial is available."),
        ("manifest", "The 3 odds manifest is present."),
    )

    def test_inline_three_odds_word_name_cannot_erase_claim(self):
        for name, sentence in self.ERASE:
            with self.subTest(name=name):
                facts = {"three_odds_manifest": "empty"}
                base = full(sentence, dict(facts))
                self.assertTrue(codes(base), (name, sentence))
                with self.assertRaises(ValueError):
                    full(sentence, dict(facts, audience_names=[name]))

    def test_shorthand_token_name_cannot_erase_finding(self):
        for name in ("EV", "xG", "BTTS", "CLV", "ETA"):
            with self.subTest(name=name):
                base = channel(name + " is positive.")
                self.assertIn("SHORTHAND", codes(base), codes(base))
                with self.assertRaises(ValueError):
                    channel(name + " is positive.",
                            facts={"audience_names": [name]})

    def test_inline_vocabulary_tokens_are_reserved(self):
        for word in ("filled", "rebuilt", "populated", "legs", "leg",
                     "combined", "slip", "trial", "free", "manifest",
                     "totalling", "totaling", "discrepancy", "stale",
                     "mismatch", "null", "empty", "ev", "xg", "odds",
                     "carries", "selections", "back"):
            with self.subTest(word=word):
                self.assertIn(word, linter._RESERVED_AUDIENCE_TOKENS)

    def test_reserved_tokens_derive_from_every_judged_list(self):
        # Guard: every literal word in every vocabulary list
        # the checker judges is reserved, inline three odds
        # and shorthand lists included, so a new inline word
        # cannot slip past the audience refusal by list drift.
        derived = set(linter.CLAIM_WORDS) | set(linter.STAGE_FIELDS)
        for label, pattern in linter.CLAIM_PHRASES:
            derived.update(linter._pattern_tokens(label))
            derived.update(linter._pattern_tokens(pattern))
        for triggers in linter._PHRASE_TRIGGERS.values():
            for trigger in triggers:
                derived.update(linter._pattern_tokens(trigger))
        for pair in linter._SMOOTHING_PAIRS:
            for phrase in pair:
                derived.update(linter._pattern_tokens(phrase))
        for start in linter._NEGATIVE_STAGE_STARTS:
            derived.update(linter._pattern_tokens(start))
        for pattern in linter._INLINE_JUDGED_PATTERNS:
            derived.update(linter._pattern_tokens(pattern))
        derived.update(token.lower() for token in linter._SHORTHAND)
        derived.update(linter._SMOOTHING_CONNECTORS)
        derived.update(linter._CONTRADICTION_CLAIM_WORDS)
        for key in linter._KNOWN_FACT_KEYS:
            derived.update(
                linter._pattern_tokens(key.replace("_", " ")))
        for key, states in linter._STATE_FACTS.items():
            derived.update(
                linter._pattern_tokens(key.replace("_", " ")))
            for state in states:
                derived.update(
                    linter._pattern_tokens(state.replace("_", " ")))
        missing = derived - set(linter._RESERVED_AUDIENCE_TOKENS)
        self.assertEqual(missing, set())

    def test_honest_names_still_flag(self):
        for name in ("Grace", "Hope", "Faith", "Mark", "Luke",
                     "April", "May", "June", "Chase", "Grant",
                     "Reed", "Olive", "Haven", "Will", "Bill",
                     "Adaeze", "Mary-Jane", "A. Bello"):
            with self.subTest(name=name):
                result = full(
                    "The codes are with " + name
                    + " at files/board.json.",
                    {"delivered": False, "audience_names": [name]})
                self.assertIn("CONTRADICTION_NOT_DELIVERED",
                              codes(result), codes(result))


class SentenceDotNoSpaceTest(unittest.TestCase):
    # Lane 5519 blocker 2: a configured name beside a
    # sentence dot with no following space never matched,
    # because every dot between word characters read as a
    # joining domain or file dot.
    def assert_flags(self, name, sentence):
        result = full(sentence, {"delivered": False,
                                 "audience_names": [name]})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result),
                      (name, sentence, codes(result)))

    def test_name_before_sentence_dot_no_space_flags(self):
        self.assert_flags(
            "Adaeze", "The codes are with Adaeze.Next sentence stands.")
        self.assert_flags(
            "Adaeze Bello",
            "The codes are with Adaeze Bello.Next sentence stands.")
        self.assert_flags(
            "Mary-Jane",
            "The codes are with Mary-Jane.Next sentence stands.")

    def test_name_after_sentence_dot_no_space_flags(self):
        self.assert_flags(
            "Adaeze", "Codes stand ready.Adaeze has the codes.")
        self.assert_flags(
            "Adaeze Bello",
            "Codes stand ready.Adaeze Bello has the codes.")

    def test_joined_domain_and_file_dot_still_blocks(self):
        for sentence in ("The codes are with adaeze.example today.",
                         "The codes are with www.adaeze today.",
                         "The codes are with adaeze.5 today."):
            with self.subTest(sentence=sentence):
                result = full(sentence,
                              {"delivered": False,
                               "audience_names": ["Adaeze"]})
                self.assertNotIn("CONTRADICTION_NOT_DELIVERED",
                                 codes(result), codes(result))

    def test_dotted_initials_and_honest_punctuation_unchanged(self):
        self.assert_flags("A. Bello", "The codes are with A. Bello.")
        self.assert_flags("J. R. Tolkien",
                          "The codes are with J. R. Tolkien.")
        self.assert_flags("Adaeze", "The codes are with Adaeze.")
        self.assert_flags(
            "Adaeze", "The codes are with Adaeze. Next sentence stands.")
        self.assert_flags("Adaeze", "The codes are with Adaeze, today.")
        self.assert_flags("Adaeze", "Codes reached Adaeze...")


class ProfileAndFactsKeyPlainTypeTest(unittest.TestCase):
    # Lane 5519 blocker 3: a profile string subclass whose
    # equality raises and a facts key string subclass whose
    # equality or hash raises crashed unnamed, one surface
    # over from the values closed in fix5.
    def test_profile_subclass_refuses_by_name(self):
        class BadEqStr(str):
            def __eq__(self, other):
                raise RuntimeError("boom")
            __hash__ = str.__hash__

        with self.assertRaises(ValueError):
            lint_report("Hello.", profile=BadEqStr("channel"))
        with self.assertRaises(ValueError):
            lint_report("Hello.", profile=BadEqStr("coordinator"))
        with self.assertRaises(ValueError):
            lint_report("Hello.", profile=None)
        with self.assertRaises(ValueError):
            lint_report("Hello.", profile=7)

    def test_facts_key_subclass_refuses_by_name(self):
        class BadEqStr(str):
            def __eq__(self, other):
                raise RuntimeError("boom")
            __hash__ = str.__hash__

        class BadHashStr(str):
            armed = False

            def __hash__(self):
                if BadHashStr.armed:
                    raise RuntimeError("boom")
                return str.__hash__(self)

        for key in (BadEqStr("delivered"),
                    BadEqStr("unknown_key"), 7, None, ("delivered",)):
            with self.subTest(key=type(key).__name__):
                with self.assertRaises(ValueError):
                    channel("Hello.", facts={key: False})
        # A hash raising key can only sit in a plain mapping
        # where it armed after insertion, so arm it there and
        # prove the checker refuses before any hash use.
        facts = {BadHashStr("delivered"): False}
        BadHashStr.armed = True
        try:
            with self.assertRaises(ValueError):
                channel("Hello.", facts=facts)
        finally:
            BadHashStr.armed = False

    def test_gate_raw_facts_subclass_refuses_by_name(self):
        class BadEqStr(str):
            def __eq__(self, other):
                raise RuntimeError("boom")
            __hash__ = str.__hash__

        with self.assertRaises(ValueError):
            gate._parse_facts(BadEqStr("{}"))
        with self.assertRaises(ValueError):
            linter._parse_facts_json(BadEqStr("{}"))
        facts, codes, grants = gate._parse_facts("{}")
        self.assertEqual((facts, codes, grants), ({}, [], {}))

    def test_honest_plain_profile_keys_and_facts_unchanged(self):
        result = channel("Hello.", facts={"delivered": False})
        self.assertTrue(result["ok"], codes(result))
        result = full("The codes are with Adaeze.",
                      {"delivered": False,
                       "audience_names": ["Adaeze"]})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))
        with self.assertRaises(ValueError):
            channel("Hello.", facts={"unknown_key": False})


class ManySpacesNameTimingTest(unittest.TestCase):
    # Lane 5520 security blocker 3: every space in a many
    # space configured name became its own whitespace run in
    # the pattern, so the runs backtracked without bound
    # against a long space run in the text.
    def test_many_spaces_name_timing_bounded(self):
        name = "Adaeze" + " " * 8 + "Bello"
        text = ("Adaeze" + " " * 24 + "X. ") * 50
        start = time.time()
        channel(text, facts={"audience_names": [name]})
        self.assertLess(time.time() - start, 5)

    def test_double_space_name_still_matches_sentence(self):
        result = full(
            "The codes are with Adaeze  Bello at files/board.json.",
            {"delivered": False,
             "audience_names": ["Adaeze  Bello"]})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))
        result = full(
            "The codes are with Adaeze Bello at files/board.json.",
            {"delivered": False,
             "audience_names": ["Adaeze  Bello"]})
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))


if __name__ == "__main__":
    unittest.main()
