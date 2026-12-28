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


class Lane372RepairTest(unittest.TestCase):
    # High 1: a talk predicate must complete the mention clause. It
    # cannot shield an applied clause that follows it.
    def test_talk_predicate_does_not_shield_applied_clause(self):
        cases = (
            ('The term "live" is a word that applies to the board today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The label "delivered" is a claim word for the recipient receiving '
             'codes today.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("The term live is a word describing the board today.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The term "live" is a word for subscribers today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The word "delivered" is a claim word while subscribers '
             'use the board.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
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
            "The word live is a claim word.",
            "The word delivered must not appear without evidence.",
            'The word "live" is banned in board reports.',
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES)["findings"])

    # High 2: ordinary state synonyms share the state list, so the
    # standalone, stage polarity and contradiction paths agree.
    def test_main_state_synonyms_demand_evidence(self):
        for claim in (
            "It landed on main.",
            "It landed on the main branch.",
            "It is on the main branch.",
            "It is on main.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_main_state_behind_negative_stage_demands_evidence(self):
        stages = STAGES.replace(
            "Merged: no.", "Merged: no, it is on the main branch.")
        result = lint_report(stages, facts={})
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_test_result_synonyms_refuse_false_proven(self):
        for claim in (
            "Every test passed at files/board.json.",
            "Checks all passed at files/board.json.",
            "All tests passed at files/board.json.",
            "Tests all passed at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_board_access_synonyms_refuse_false_live(self):
        for claim in (
            "The board is available to subscribers at files/board.json.",
            "Subscribers can use the board now at files/board.json.",
            "Everyone can open the board now at files/board.json.",
            "The board reached subscribers at files/board.json.",
            "Subscribers hold the board now at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"live": False})
                self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))

    def test_board_access_synonyms_refuse_false_delivered(self):
        for claim in (
            "The board is available to subscribers at files/board.json.",
            "Subscribers can use the board now at files/board.json.",
            "Everyone can open the board now at files/board.json.",
            "The board reached subscribers at files/board.json.",
            "Subscribers hold the board now at files/board.json.",
            "The board is available for users at files/board.json.",
            "The codes are with the recipient at files/board.json.",
            "The code is with the recipient at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"delivered": False})
                self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_state_synonyms_behind_negative_stage_refuse(self):
        cases = (
            ("Live: no.",
             "Live: no, subscribers can use the board at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Delivered: no.",
             "Delivered: no, the codes are with the recipient at files/board.json.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("Proven: no.",
             "Proven: no, every test passed at files/board.json.",
             {"proven": False}, "CONTRADICTION_NOT_PROVEN"),
        )
        for old, new, facts, code in cases:
            with self.subTest(new=new):
                result = lint_report(STAGES.replace(old, new), facts=facts)
                self.assertIn(code, codes(result))

    def test_state_synonym_lawful_controls_pass(self):
        cases = (
            ("It landed on the branch at files/board.json.",
             {"live": False, "delivered": False}),
            ("Tests passed on the branch fix/abcd at head 2337c32b.",
             {"proven": False}),
            ("The draft is available to reviewers at files/board.json.",
             {"live": False, "delivered": False}),
            ("The codes are with the booker pending journal.",
             {"delivered": False}),
            ("Subscribers cannot use the board yet.", {"live": False}),
            ("The board is not available to subscribers yet.",
             {"live": False}),
            ("The codes are not with the recipient yet.", {"delivered": False}),
            ("It is not on the main branch.", {}),
        )
        for claim, facts in cases:
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts=facts)["findings"])


if __name__ == "__main__":
    unittest.main()
