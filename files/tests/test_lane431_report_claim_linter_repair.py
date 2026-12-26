import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from report_claim_linter import lint_report


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def report_with_merged(entry):
    return (
        "Recorded: yes, in "
        "[record](sandbox://workspace/scratch/record.md). "
        "Built: yes, branch fix/example at head 2337c32b. "
        "Merged: " + entry + " "
        "Live: no. Delivered: no. Proven: no."
    )


class Lane431RepairTest(unittest.TestCase):
    # A hyphen between the exact central words is punctuation, not
    # a different claim. Shared state matching reads it as a space.
    def test_hyphenated_green_refuses_false_proven(self):
        for claim in (
            "All-the-tests came back green at files/board.json.",
            "All the tests came-back green at files/board.json.",
            "All-the-checks came-back green at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_hyphenated_green_without_evidence(self):
        for claim in (
            "All-the-tests came back green.",
            "All the tests came-back green.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_hyphenated_main_refuses_false_merged(self):
        for claim in (
            "Main-branch has the fix at files/board.json.",
            "Main-branch already has the fix at files/board.json.",
            "Main branch has-the-fix at files/board.json.",
            "Main-branch already has-the-fix at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"merged": False})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    def test_hyphenated_main_without_evidence(self):
        for claim in (
            "Main-branch has the fix.",
            "Main-branch already has the fix.",
            "Main branch has-the-fix.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_negative_merged_entry_hyphenated_main_contradicts(self):
        for entry in (
            "no, main-branch already has the fix at "
            "files/board.json.",
            "no, main branch has-the-fix.",
        ):
            with self.subTest(entry=entry):
                result = lint_report(
                    report_with_merged(entry), facts={})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    # Lawful hyphenated branch scope, honest negation, draft access
    # and honest main negatives stay clean.
    def test_lawful_controls_pass(self):
        cases = (
            ("All-the-tests came-back green on the branch "
             "fix/s6-hyphen-check at head 2337c32b.",
             {"proven": False}),
            ("All-the-tests have not come back green yet.",
             {"proven": False}),
            ("Members can access the draft at files/board.json.",
             {"live": False, "delivered": False}),
            ("Main-branch does not have the fix yet.",
             {"merged": False}),
            ("The branch fix/main-branch-check has the fix at head "
             "2337c32b.", {"merged": False}),
        )
        for claim, facts in cases:
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts=facts)["findings"])
        self.assertEqual(
            [], lint_report(
                report_with_merged(
                    "no, main-branch does not have the fix yet."),
                facts={})["findings"])

    def test_second_affirmative_hyphenated_green_refuses(self):
        claim = (
            "All-the-tests have not come back green yet, "
            "all-the-checks came-back green at files/board.json."
        )
        result = lint_report(claim + " " + STAGES,
                             facts={"proven": False})
        self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    # Wider word order stays the named exit limit, not a new chase.
    def test_wider_rewordings_stay_named_limit(self):
        for claim in (
            "Tests all came back green at files/board.json.",
            "All of the tests came back green at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertNotIn(
                    "CONTRADICTION_NOT_PROVEN", codes(result))


if __name__ == "__main__":
    unittest.main()
