"""Lane 5630 failing-first tests for the lane 5589 blocker.

Double negative un compound claim words judged as one token
sat outside the derived reserved audience set, so a supplied
name that was a compound, unlive, undelivered, unmerged and
their kin, folded that word to the recipient token and erased
the claim. Honest names and substring names stay lawful.
"""

import os
import re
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

# The 28 shapes probed in lane 5589, each flagging plain
# against a false fact and passing clean with the compound
# supplied as a name before this fix.
PROBED = (
    "unlive", "undelivered", "unmerged", "undeployed",
    "unlaunched", "unreleased", "unpublished", "unvalidated",
    "unverified", "unconfirmed", "unadopted", "unconsumed",
    "unintegrated", "unwired", "unclosed", "unlanded",
    "unsent", "unavailable", "unenabled", "uncleared",
    "unoperational", "unpermanent", "undone", "unshipped",
    "unfixed", "unresolved", "unsorted", "unhandled",
)

FACTS = {"live": False, "delivered": False, "proven": False,
         "merged": False}


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def channel(text, **kwargs):
    return lint_report(text, profile="channel", **kwargs)


def derived_compounds():
    """Un compounds the double negative shapes judge, derived
    in the test from the same pattern lists the checker
    judges, independently of the production token scan, so a
    new compound word in a pattern fails loud here if the
    reserved derivation ever stops reserving it."""
    patterns = [pattern for _label, pattern in linter.CLAIM_PHRASES]
    patterns += list(linter._INLINE_JUDGED_PATTERNS)
    compounds = set()
    for pattern in patterns:
        for group in re.findall(r"un\(\?:([^)]*)\)", pattern):
            for word in group.split("|"):
                word = word.strip().lower()
                if word.endswith("?"):
                    # completed? judges complete and completed.
                    compounds.add("un" + word[:-1])
                    compounds.add("un" + word[:-2])
                elif word.isalpha():
                    compounds.add("un" + word)
    return compounds


class UnCompoundReservedTest(unittest.TestCase):
    def test_probed_compound_name_cannot_erase_claim(self):
        for name in PROBED:
            with self.subTest(name=name):
                sentence = "The board is not " + name + " today."
                base = lint_report(sentence + " " + STAGES,
                                   facts=dict(FACTS))
                self.assertTrue(codes(base), (name, sentence))
                with self.assertRaises(ValueError):
                    lint_report(sentence + " " + STAGES,
                                facts=dict(FACTS,
                                           audience_names=[name]))

    def test_every_derived_compound_is_reserved(self):
        compounds = derived_compounds()
        # The derivation must actually find the class, the
        # probed shapes and the unproven kin included.
        self.assertTrue(set(PROBED) <= compounds, compounds)
        self.assertIn("unproven", compounds)
        missing = compounds - set(linter._RESERVED_AUDIENCE_TOKENS)
        self.assertEqual(missing, set())

    def test_guard_derives_compounds_beside_tokens(self):
        # Guard: the production pattern token scan itself
        # returns the compounds beside the split tokens, so
        # the reserved derivation and the lane 5538 guard test
        # deriving through it cannot drift from the checker.
        patterns = [pattern for _label, pattern
                    in linter.CLAIM_PHRASES]
        patterns += list(linter._INLINE_JUDGED_PATTERNS)
        derived = set()
        for pattern in patterns:
            derived.update(linter._pattern_tokens(pattern))
        missing = derived_compounds() - derived
        self.assertEqual(missing, set())

    def test_compound_inside_supplied_name_refuses(self):
        for name in ("Adaeze Unlive", "Unlive Bello",
                     "Mary-Unlive", "Unlive. Bello"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    channel("Codes reached " + name + " today.",
                            facts={"audience_names": [name],
                                   "delivered": False})

    def test_honest_names_still_flag(self):
        for name in ("Grace", "Hope", "Faith", "Mark", "April",
                     "May", "June", "Chase", "Grant", "Olive",
                     "Haven", "Will", "Adaeze Bello",
                     "Mary O'Brien", "Mary-Jane", "A. Bello"):
            with self.subTest(name=name):
                result = channel(
                    "Codes reached " + name + " today.",
                    facts={"audience_names": [name],
                           "delivered": False})
                self.assertTrue(codes(result), (name, codes(result)))

    def test_substring_of_compound_stays_lawful(self):
        # A name that is only a substring of a compound is
        # not vocabulary and stays accepted and flagging.
        for name in ("Unliv", "Unlivea", "Liv", "Undelivera"):
            with self.subTest(name=name):
                self.assertNotIn(
                    name.lower(), linter._RESERVED_AUDIENCE_TOKENS)
                result = channel(
                    "Codes reached " + name + " today.",
                    facts={"audience_names": [name],
                           "delivered": False})
                self.assertTrue(codes(result), (name, codes(result)))


if __name__ == "__main__":
    unittest.main()
