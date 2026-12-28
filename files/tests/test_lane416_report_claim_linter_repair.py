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


class Lane416RepairTest(unittest.TestCase):
    # Central shape one: tests came back green beside checks, so
    # evidence alone cannot carry it past a proven false fact.
    def test_tests_came_back_green_refuses_false_proven(self):
        for claim in (
            "All tests came back green at files/board.json.",
            "Every test came back green at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_tests_came_back_green_without_evidence(self):
        result = lint_report(
            "All tests came back green. " + STAGES, facts={})
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    # Central shape two: main now or already has, includes or
    # carries the fix. Now already matched before this lane, already
    # did not. Both demand evidence and contradict merged false.
    def test_main_now_already_verbs_demand_evidence(self):
        for claim in (
            "Main now has the fix.",
            "Main already has the fix.",
            "Main now includes the fix.",
            "Main already includes the fix.",
            "Main now carries the fix.",
            "Main already carries the fix.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_main_now_already_verbs_refuse_false_merged(self):
        for claim in (
            "Main now has the fix at files/board.json.",
            "Main already has the fix at files/board.json.",
            "Main now includes the fix at files/board.json.",
            "Main already includes the fix at files/board.json.",
            "Main now carries the fix at files/board.json.",
            "Main already carries the fix at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"merged": False})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    # Central shape three: the fix is on main beside in main.
    def test_fix_on_main_demands_evidence_and_refuses_false(self):
        for claim in (
            "The fix is on main.",
            "The fix is in main.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))
        for claim in (
            "The fix is on main at files/board.json.",
            "The fix is in main at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"merged": False})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    # A negative Merged entry carrying an in-main shape is a merged
    # contradiction in its own words, evidence or no evidence.
    def test_negative_merged_entry_in_main_contradicts(self):
        for entry in (
            "no, main now has the fix at files/board.json.",
            "no, main already has the fix at files/board.json.",
            "no, the fix is on main at files/board.json.",
            "no, the fix is in main at files/board.json.",
            "no, main already has the fix.",
        ):
            with self.subTest(entry=entry):
                result = lint_report(
                    report_with_merged(entry), facts={})
                self.assertIn("CONTRADICTION_NOT_MERGED", codes(result))

    def test_merged_fact_mistyped_refused_by_name(self):
        with self.assertRaises(ValueError):
            lint_report("Main has the fix. " + STAGES,
                        facts={"merged": "false"})

    # Lawful branch and draft controls stay clean, and honest
    # negatives about main stay negative.
    def test_lawful_branch_draft_and_negative_controls_pass(self):
        cases = (
            ("All tests came back green on the branch at head "
             "2337c32b.", {"proven": False}),
            ("All tests on the branch came back green at head "
             "2337c32b.", {"proven": False}),
            ("The branch already has the fix at head 2337c32b.",
             {"merged": False}),
            ("The draft is on the branch at files/board.json.",
             {"merged": False}),
            ("Members can access the draft at files/board.json.",
             {"live": False, "delivered": False}),
            ("Main does not have the fix yet.", {"merged": False}),
            ("Main already does not have the fix yet.",
             {"merged": False}),
            ("The fix is not on main yet.", {"merged": False}),
            ("The fix is not in main yet.", {"merged": False}),
            ("All tests have not come back green yet.",
             {"proven": False}),
        )
        for claim, facts in cases:
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts=facts)["findings"])
        for entry in (
            "no, branch only at head 2337c32b.",
            "no, main does not have the fix yet.",
            "no, the fix is not on main yet.",
            "no, the fix is on the branch at head 2337c32b.",
        ):
            with self.subTest(entry=entry):
                self.assertEqual(
                    [], lint_report(report_with_merged(entry),
                                    facts={})["findings"])


if __name__ == "__main__":
    unittest.main()
