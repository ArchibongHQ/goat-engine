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


class Lane390RepairTest(unittest.TestCase):
    # High 1: the whole remainder after a talk predicate is judged.
    # Applied location, service, possession or governing wording
    # stays visible, so the quoted word is read as a claim.
    def test_talk_predicate_applied_remainder_refuses(self):
        cases = (
            ('The term "live" is a claim word attached to the board today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The term "live" is a claim word in today\'s board.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The label "delivered" is a claim word on the recipient\'s phone today.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ('The word "live" is banned in reports while the board '
             'serves subscribers.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The label "delivered" is a claim word beside the codes '
             'in the recipient\'s hand.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("The term live is a word governing today's board.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts=facts)
                self.assertIn(code, codes(result))

    def test_talk_predicate_discussion_controls_still_pass(self):
        for claim in (
            "The claim 'live' needs evidence in its sentence.",
            'The word "live" must not appear without evidence.',
            'The label `live` is a claim word.',
            'The word "live" is banned without evidence.',
            'The word "live" is banned in board reports.',
            "The word live is a claim word.",
            "The word delivered must not appear without evidence.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES)["findings"])

    # High 2: ordinary state synonyms in the one shared list, so
    # standalone, stage polarity and contradiction paths agree.
    def test_check_suite_gate_synonyms_refuse_false_proven(self):
        for claim in (
            "All checks are green at files/board.json.",
            "Every check is green at files/board.json.",
            "The test suite passed at files/board.json.",
            "The suite all passed at files/board.json.",
            "The gate passed at files/board.json.",
            "Checks are all green at files/board.json.",
            "All checks green at files/board.json.",
            "All gates passed at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_board_access_synonyms_refuse_false_live_and_delivered(self):
        for claim in (
            "The board is accessible to subscribers at files/board.json.",
            "Subscribers can access the board at files/board.json.",
            "The board is in use by subscribers at files/board.json.",
        ):
            for fact, code in (
                    ("live", "CONTRADICTION_NOT_LIVE"),
                    ("delivered", "CONTRADICTION_NOT_DELIVERED")):
                with self.subTest(claim=claim, fact=fact):
                    result = lint_report(
                        claim + " " + STAGES, facts={fact: False})
                    self.assertIn(code, codes(result))

    def test_code_possession_synonyms_refuse_false_delivered(self):
        for claim in (
            "The codes are in the recipient's hand at files/board.json.",
            "The recipient holds the codes at files/board.json.",
            "The recipient is holding the codes at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"delivered": False})
                self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_main_synonyms_demand_evidence(self):
        for claim in (
            "Main contains the fix.",
            "Main now contains the fix.",
            "It is now part of main.",
            "The fix is part of the main branch.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_state_synonyms_behind_negative_stage_refuse(self):
        cases = (
            ("Merged: no.",
             "Merged: no, main contains the fix.",
             {}, "CLAIM_WITHOUT_EVIDENCE"),
            ("Live: no.",
             "Live: no, subscribers can access the board "
             "at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Delivered: no.",
             "Delivered: no, The recipient holds the codes at files/board.json.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("Proven: no.",
             "Proven: no, the test suite passed at files/board.json.",
             {"proven": False}, "CONTRADICTION_NOT_PROVEN"),
        )
        for old, new, facts, code in cases:
            with self.subTest(new=new):
                result = lint_report(STAGES.replace(old, new), facts=facts)
                self.assertIn(code, codes(result))

    def test_state_synonym_lawful_controls_pass(self):
        cases = (
            ("Checks on the branch are green at head 2337c32b.",
             {"proven": False}),
            ("Checks on the branch are all green at head 2337c32b.",
             {"proven": False}),
            ("The draft is accessible to reviewers at files/board.json.",
             {"live": False, "delivered": False}),
            ("The codes are in the booker's hand pending journal.",
             {"delivered": False}),
            ("The board is not accessible yet.", {"live": False}),
            ("The test suite has not passed yet.", {"proven": False}),
            ("Subscribers cannot access the board yet.",
             {"live": False, "delivered": False}),
            ("The recipient does not hold the codes yet.", {"delivered": False}),
            ("It is not part of main yet.", {}),
            ("Main does not contain the fix yet.", {}),
        )
        for claim, facts in cases:
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts=facts)["findings"])


if __name__ == "__main__":
    unittest.main()
