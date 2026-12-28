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


class Lane328RepairTest(unittest.TestCase):
    # High 1: masking only where the after-span text is a talk
    # predicate, whatever stands before the span.
    def test_applied_predicate_after_talk_word_refuses(self):
        cases = (
            ('The term "live" applies to the board today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The term "live" describes the board today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The label "live" fits the board today.',
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ('The phrase "delivered" describes the recipient receiving codes.',
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("The word live describes the board today.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts=facts)
                self.assertIn(code, codes(result))

    def test_genuine_discussion_still_passes(self):
        for claim in (
            "The claim 'live' needs evidence in its sentence.",
            'The word "live" must not appear without evidence.',
            'The label `live` is a claim word.',
            'The word "live" is banned without evidence.',
            "The word fixed must not appear without evidence.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES)["findings"])

    # High 2: possession, result and in-main shapes, stage and
    # standalone sharing one shape list.
    def test_state_shapes_behind_negative_stage_start_refuse(self):
        cases = (
            ("Live: no.", "Live: not yet, subscribers are using it.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Delivered: no.",
             "Delivered: nothing held back, The recipient has the codes.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("Proven: no.", "Proven: no doubt remains, every check passed.",
             {"proven": False}, "CONTRADICTION_NOT_PROVEN"),
        )
        for old, new, facts, code in cases:
            with self.subTest(new=new):
                result = lint_report(STAGES.replace(old, new), facts=facts)
                self.assertIn(code, codes(result))

    def test_in_main_behind_negative_stage_demands_evidence(self):
        stages = STAGES.replace(
            "Merged: no.", "Merged: no longer on a branch, it sits in main.")
        result = lint_report(stages, facts={})
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_state_shapes_standalone_refuse_false_facts(self):
        cases = (
            ("Users have the board at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Customers are using the board at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("The recipient has the codes at files/board.json.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("The checks passed at files/board.json.",
             {"proven": False}, "CONTRADICTION_NOT_PROVEN"),
            ("The board is open to the public at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("The board is up at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("The board is in subscribers' hands at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Subscribers are using it at files/board.json.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts=facts)
                self.assertIn(code, codes(result))

    def test_state_shapes_without_evidence_demand_evidence(self):
        for claim in (
            "Users have the board.",
            "It is in main now.",
            "The board is up.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_state_lawful_controls_pass(self):
        for claim in (
            "Users have the draft record.",
            "The recipient has the record.",
            "Checks passed on branch fix/abcd at head 2337c32b.",
            "The board report sits in main chat.",
            "Users do not have the board.",
            "The recipient has no codes.",
            "The board is not up.",
            "It is not in main.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES)["findings"])

    def test_state_honest_negative_stage_still_passes(self):
        stages = STAGES.replace(
            "Live: no.", "Live: no, users do not have the board.")
        result = lint_report(stages, facts={"live": False})
        self.assertEqual([], result["findings"])
        stages = STAGES.replace(
            "Merged: no.", "Merged: no, it is not in main.")
        result = lint_report(stages, facts={})
        self.assertEqual([], result["findings"])

    # Medium 3: ready exemption cancelled by a later booking,
    # sending, launch or delivery word in the same sentence.
    def test_ready_review_sequence_shapes_claim(self):
        for claim in (
            "The board is ready for review, then booking.",
            "The board is ready for review and then launch.",
            "The board is ready for review before sending.",
            "The board is ready for your decision, then delivery.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_ready_pure_review_and_decision_still_pass(self):
        for claim in (
            "The packet is ready for review.",
            "The packet is ready for your decision.",
            "The packet is ready for review. Booking stays halted.",
        ):
            with self.subTest(claim=claim):
                self.assertEqual(
                    [], lint_report(claim + " " + STAGES)["findings"])

    # Medium 4: 3 odds holds, contains and has a code against null.
    def test_three_odds_holds_contains_has_refuse_null(self):
        for claim in (
            "The 3 odds slip holds four selections.",
            "The 3 odds slip contains four legs.",
            "The 3 odds slip has a code.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(
                    claim + " " + STAGES,
                    facts={"three_odds_manifest": None})
                self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_three_odds_descriptive_discrepancy_still_passes(self):
        claim = ("The 3 odds slip holds four legs while the manifest "
                 "value is null, a stale artefact discrepancy at "
                 "files/manifest.json.")
        result = lint_report(claim + " " + STAGES,
                             facts={"three_odds_manifest": None})
        self.assertNotIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_three_odds_has_no_code_is_honest(self):
        claim = "The 3 odds slip has no code."
        result = lint_report(claim + " " + STAGES,
                             facts={"three_odds_manifest": None})
        self.assertNotIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    # Low 5: branch suffix period is not a suffix character.
    def test_branch_suffix_period_does_not_count(self):
        claim = "Board is live on branch fix/abc."
        result = lint_report(claim + " " + STAGES, facts={})
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))
        claim = "Board is live on branch fix/abcd."
        result = lint_report(claim + " " + STAGES, facts={})
        self.assertNotIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    # Low 6: shorthand tails and double-negative outcome shapes.
    def test_more_shorthand_flags_unexpanded(self):
        for claim in ("PSxG rose for the home side.",
                      "The xA figure rose for the home side."):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={})
                self.assertIn("SHORTHAND", codes(result))
        claim = "Post-shot expected goals, PSxG, rose for the home side."
        result = lint_report(claim + " " + STAGES, facts={})
        self.assertNotIn("SHORTHAND", codes(result))

    def test_double_negative_tails_are_affirmative(self):
        cases = (
            ("The board is not unshipped at files/board.json.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("The result is never unproven at files/board.json.",
             {"proven": False}, "CONTRADICTION_NOT_PROVEN"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts=facts)
                self.assertIn(code, codes(result))


if __name__ == "__main__":
    unittest.main()
