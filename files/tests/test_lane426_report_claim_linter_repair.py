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


class Lane426RepairTest(unittest.TestCase):
    # Central shape one: the article in all the tests and all the
    # checks is ordinary wording for the lane 416 claim.
    def test_all_the_tests_checks_green_refuses_false_proven(self):
        for claim in (
            "All the tests came back green at files/board.json.",
            "All the checks came back green at files/board.json.",
            "Every the test came back green at files/board.json.",
            "Every the check came back green at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_all_the_tests_checks_green_without_evidence(self):
        for claim in (
            "All the tests came back green.",
            "All the checks came back green.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    # Central shape two: branch after main is ordinary wording for
    # the same in-main claim, with or without now or already.
    def test_main_branch_verbs_demand_evidence(self):
        for claim in (
            "Main branch has the fix.",
            "Main branch already has the fix.",
            "The main branch now has the fix.",
            "Main branch contains the fix.",
            "Main branch now includes the fix.",
            "The main branch already carries the fix.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_main_branch_verbs_refuse_false_merged(self):
        for claim in (
            "Main branch has the fix at files/board.json.",
            "Main branch already has the fix at files/board.json.",
            "The main branch now has the fix at files/board.json.",
            "Main branch contains the fix at files/board.json.",
            "Main branch now includes the fix at files/board.json.",
            "The main branch already carries the fix at "
            "files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"merged": False})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    def test_negative_merged_entry_main_branch_contradicts(self):
        for entry in (
            "no, main branch has the fix at files/board.json.",
            "no, the main branch now has the fix.",
            "no, main branch already contains the fix.",
        ):
            with self.subTest(entry=entry):
                result = lint_report(
                    report_with_merged(entry), facts={})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    # Lawful branch and draft controls, honest green negation and
    # honest main negatives stay clean. A second affirmative green
    # claim after the negation still refuses.
    def test_lawful_controls_pass(self):
        cases = (
            ("All the tests came back green on the branch at head "
             "2337c32b.", {"proven": False}),
            ("All the checks came back green on the branch at head "
             "2337c32b.", {"proven": False}),
            ("All the tests have not come back green yet.",
             {"proven": False}),
            ("The branch already has the fix at head 2337c32b.",
             {"merged": False}),
            ("Members can access the draft at files/board.json.",
             {"live": False, "delivered": False}),
            ("Main branch does not have the fix yet.",
             {"merged": False}),
            ("The main branch does not contain the fix yet.",
             {"merged": False}),
            ("The fix is not on the main branch yet.",
             {"merged": False}),
        )
        for claim, facts in cases:
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts=facts)["findings"])
        for entry in (
            "no, branch only at head 2337c32b.",
            "no, main branch does not have the fix yet.",
            "no, the fix is not on the main branch yet.",
        ):
            with self.subTest(entry=entry):
                self.assertEqual(
                    [], lint_report(report_with_merged(entry),
                                    facts={})["findings"])

    def test_second_affirmative_green_claim_refuses(self):
        claim = (
            "All the tests have not come back green yet, "
            "all the checks came back green at files/board.json."
        )
        result = lint_report(claim + " " + STAGES,
                             facts={"proven": False})
        self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))


if __name__ == "__main__":
    unittest.main()
