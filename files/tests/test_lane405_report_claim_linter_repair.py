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


class Lane405RepairTest(unittest.TestCase):
    # High 1: the talk remainder judge knows this product own
    # places and audience, so an applied remainder in the WhatsApp
    # thread, the app, the website, the service, members, an inbox
    # or truth and reality wording stays visible as a claim.
    def test_talk_remainder_central_places_refuse(self):
        cases = (
            ('The label "delivered" is a claim word in the WhatsApp '
             'thread today.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ('The label "delivered" is a claim word visible in the '
             'app today.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ('The term "live" is a claim word on the website now.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The term "live" is a claim word, now true of the '
             'service.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The term "live" is a claim word that became true at '
             'dawn.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The label "delivered" is a claim word for members '
             'today.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ('The word "live" is banned in reports, yet it matches '
             'reality today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The label "delivered" is a claim word in his inbox '
             'this morning.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ('The label "delivered" is a claim word after this '
             'morning send.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts=facts)
                self.assertIn(code, codes(result))

    def test_talk_channel_reports_discussion_still_passes(self):
        for claim in (
            'The word "live" is banned in WhatsApp reports.',
            "The word live is banned in WhatsApp reports.",
            'The label "delivered" is a claim word in reports.',
            'The word "live" is banned in board reports.',
            'The word "live" must not appear in WhatsApp reports '
            'without evidence.',
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES)["findings"])

    # High 2: ordinary state synonyms in the one shared list, so
    # standalone, stage polarity and contradiction paths agree.
    def test_green_and_passed_synonyms_refuse_false_proven(self):
        for claim in (
            "All checks came back green at files/board.json.",
            "Every test is green at files/board.json.",
            "The suite is green at files/board.json.",
            "The gate is green at files/board.json.",
            "Everything passed at files/board.json.",
            "CI passed at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"proven": False})
                self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_member_access_synonyms_refuse_false_live_delivered(self):
        for claim in (
            "The board is accessible to members at files/board.json.",
            "Members can access the board at files/board.json.",
            "Subscribers have access to the board at "
            "files/board.json.",
            "Anyone with the link can view the board at "
            "files/board.json.",
        ):
            for fact, code in (
                    ("live", "CONTRADICTION_NOT_LIVE"),
                    ("delivered", "CONTRADICTION_NOT_DELIVERED")):
                with self.subTest(claim=claim, fact=fact):
                    result = lint_report(
                        claim + " " + STAGES, facts={fact: False})
                    self.assertIn(code, codes(result))

    def test_code_synonyms_refuse_false_delivered(self):
        for claim in (
            "The codes sit with the recipient at files/board.json.",
            "The recipient got the codes at files/board.json.",
            "The codes reached the recipient at files/board.json.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES, facts={"delivered": False})
                self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_main_synonyms_demand_evidence(self):
        for claim in (
            "Main has the fix.",
            "Main includes the fix.",
            "Main carries the fix.",
            "The fix reached main.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_synonyms_without_evidence_demand_evidence(self):
        for claim in (
            "All checks came back green.",
            "Members can access the board.",
            "The recipient got the codes.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_four_negative_stages_report_refuses(self):
        report = (
            "Recorded: yes, in "
            "[record](sandbox://workspace/scratch/record.md). "
            "Built: yes, branch fix/example at head 2337c32b. "
            "Merged: no, main has the fix. "
            "Live: no, members can access the board. "
            "Delivered: no, The recipient got the codes. "
            "Proven: no, all checks came back green."
        )
        result = lint_report(
            report,
            facts={"live": False, "delivered": False,
                   "proven": False})
        found = codes(result)
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", found)
        self.assertIn("CONTRADICTION_NOT_LIVE", found)
        self.assertIn("CONTRADICTION_NOT_DELIVERED", found)
        self.assertIn("CONTRADICTION_NOT_PROVEN", found)

    def test_state_synonym_lawful_controls_pass(self):
        cases = (
            ("Checks on the branch came back green at head "
             "2337c32b.", {"proven": False}),
            ("The suite on the branch is green at head 2337c32b.",
             {"proven": False}),
            ("The suite is green on the branch at head 2337c32b.",
             {"proven": False}),
            ("The draft is accessible to reviewers at "
             "files/board.json.",
             {"live": False, "delivered": False}),
            ("Members can access the draft at files/board.json.",
             {"live": False, "delivered": False}),
            ("The codes sit with the booker pending journal.",
             {"delivered": False}),
            ("The board is not accessible to members yet.",
             {"live": False}),
            ("Members cannot access the board yet.",
             {"live": False, "delivered": False}),
            ("Subscribers do not have access to the board yet.",
             {"live": False, "delivered": False}),
            ("The recipient has not got the codes yet.",
             {"delivered": False}),
            ("The codes have not reached the recipient yet.",
             {"delivered": False}),
            ("Main does not have the fix yet.", {}),
            ("The fix has not reached main yet.", {}),
            ("Everything has not passed yet.", {"proven": False}),
            ("CI has not passed yet.", {"proven": False}),
        )
        for claim, facts in cases:
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts=facts)["findings"])

    # Low: green negation agrees across checks, suite and gate.
    def test_green_negation_agrees(self):
        for claim in (
            "Checks are not green yet.",
            "The suite is not green yet.",
            "The gate is not green yet.",
            "Every test is not green yet.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES,
                                    facts={"proven": False})["findings"])


if __name__ == "__main__":
    unittest.main()
