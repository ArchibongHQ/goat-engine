import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from report_claim_linter import lint_coordinator_draft, lint_report


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)


def codes(result):
    return [finding["code"] for finding in result["findings"]]


class Lane251RepairTest(unittest.TestCase):
    # High 1: stage affirmation without the word yes.
    def test_stage_true_values_need_evidence(self):
        text = ("Recorded: true. Built: true. Merged: true. "
                "Live: true. Delivered: true. Proven: true.")
        result = lint_report(text)
        self.assertEqual(6, codes(result).count("CLAIM_WITHOUT_EVIDENCE"))

    def test_stage_affirmative_prose_needs_evidence(self):
        text = ("Recorded: in the log. Built: branch exists. Merged: into main. "
                "Live: in production now. Delivered: board sent. Proven: targeted tests.")
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(lint_report(text)))

    def test_stage_negative_prose_passes_without_evidence(self):
        text = ("Recorded: no. Built: not started. Merged: never. Live: held. "
                "Delivered: nothing sent. Proven: unproven.")
        self.assertEqual([], lint_report(text)["findings"])

    # High 2: outcome synonyms.
    def test_outcome_synonyms_need_evidence(self):
        for claim in (
            "The issue is resolved and in production, working for subscribers.",
            "Issue closed, deployed and ready to ship.",
            "This change fixes the issue and completes the work.",
            "Merged into main, therefore in production.",
            "The problem is sorted, handled and landed.",
            "The suite is green.",
        ):
            with self.subTest(claim=claim):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(lint_report(claim + " " + STAGES)))

    def test_outcome_synonym_with_evidence_passes(self):
        text = ("The issue is resolved at head 2337c32b, 9 tests passed in "
                "files/tests/test_lane251_report_claim_linter_repair.py. " + STAGES)
        self.assertEqual([], lint_report(text)["findings"])

    # High 3: false negation.
    def test_not_merely_does_not_negate_later_live_claim(self):
        text = "It is not merely fixed, it is live for everyone. " + STAGES
        result = lint_report(text, facts={"live": False})
        self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_no_longer_broken_does_not_negate_live_and_delivered(self):
        text = "No longer broken, the board is live and delivered. " + STAGES
        result = lint_report(text, facts={"live": False, "delivered": False})
        self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))
        self.assertIn("CONTRADICTION_NOT_DELIVERED", codes(result))

    def test_direct_negation_still_passes(self):
        text = ("The board is not live, never delivered and not yet proven. "
                "Categories are not adopted. Expected goals were not consumed. " + STAGES)
        self.assertEqual([], lint_report(text, facts={"live": False, "delivered": False})["findings"])

    # Medium 4: evidence pointer shape.
    def test_weak_evidence_shapes_do_not_cover_claims(self):
        for claim in (
            "The issue is fixed, see unrelated_notes.md for the shopping list.",
            "The issue is fixed at head banana.",
            "The board is delivered, receipt mentioned in passing.",
            "The issue is fixed, generation identity named.",
        ):
            with self.subTest(claim=claim):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(lint_report(claim + " " + STAGES)))

    def test_strong_evidence_shapes_cover_claims(self):
        for claim in (
            "The issue is fixed at head 2337c32b.",
            "The board is delivered, receipt message 211 read back.",
            "The issue is fixed in files/report_claim_linter.py.",
        ):
            with self.subTest(claim=claim):
                self.assertNotIn("CLAIM_WITHOUT_EVIDENCE",
                                 codes(lint_report(claim + " " + STAGES)))

    # Medium 5: lane claim shapes.
    def test_lane_claim_synonym_shapes_flagged(self):
        for claim in (
            "Lane 212 confirms the issue is resolved.",
            "According to lane 212, the issue is fixed.",
            "Lane 212 completed the repair and the issue is closed.",
        ):
            with self.subTest(claim=claim):
                self.assertIn("LANE_CLAIM_UNVERIFIED",
                              codes(lint_report(claim + " " + STAGES)))

    def test_lane_claim_with_coordinator_verification_passes(self):
        text = ("Lane 212 reports the issue is fixed. Coordinator verified the artefact "
                "at head 2337c32b, 9 tests passed in files/tests/test_example.py, "
                "and the issue is fixed there. " + STAGES)
        self.assertNotIn("LANE_CLAIM_UNVERIFIED", codes(lint_report(text)))

    # Medium 6: duplicate contradictory stages.
    def test_duplicate_contradictory_stage_entries_refuse(self):
        text = STAGES + " Live: yes, see proof.md. Delivered: yes, see proof.md."
        result = lint_report(text)
        self.assertIn("DUPLICATE_STAGE_CONTRADICTION", codes(result))

    def test_duplicate_agreeing_stage_entries_pass(self):
        text = STAGES + " Live: no. Delivered: no."
        self.assertEqual([], lint_report(text)["findings"])

    # Medium 7: 3 odds suppression.
    def test_three_odds_empty_clause_does_not_suppress_contradiction(self):
        text = "3 odds manifest is empty but the rebuilt slip is filled and fixed. " + STAGES
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_three_odds_discrepancy_stated_with_evidence_passes(self):
        text = ("3 odds slip carries four legs in slips.json at "
                "daily-runs/2026-12-25/slips.json while the manifest value is null, "
                "a stale artefact discrepancy named for repair. " + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertNotIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    # Low 8: shorthand and dash variants.
    def test_lowercase_and_new_shorthand_flagged(self):
        text = "The xg, ev and btts view carries CLV and ROI numbers. " + STAGES
        result = lint_report(text)
        self.assertGreaterEqual(codes(result).count("SHORTHAND"), 5)

    def test_expanded_shorthand_passes(self):
        text = ("Expected goals (xg) and closing line value (CLV) are named in full. "
                + STAGES)
        self.assertNotIn("SHORTHAND", codes(lint_report(text)))

    def test_figure_dash_and_horizontal_bar_flagged(self):
        for dash in ("\u2012", "\u2015"):
            with self.subTest(dash=repr(dash)):
                text = "A plain sentence " + dash + " with a banned dash. " + STAGES
                self.assertIn("BANNED_DASH", codes(lint_report(text)))

    # Low 9: exact code token boundary.
    def test_exact_code_inside_longer_string_refuses(self):
        text = "Booking code XAB12-CD34Y is printed. " + STAGES
        result = lint_report(text, expected_codes=["AB12-CD34"])
        self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))

    def test_exact_code_in_load_link_passes(self):
        text = ("SportyBet code: AB12-CD34 - Load: "
                "https://www.sportybet.com/ng/?shareCode=AB12-CD34 " + STAGES)
        self.assertEqual([], lint_report(text, expected_codes=["AB12-CD34"])["findings"])

    # Low 10: quoted claim discussion.
    def test_quoted_claim_word_discussion_passes(self):
        text = 'The word fixed must not appear without evidence, and "live" is a claim word. ' + STAGES
        self.assertEqual([], lint_report(text)["findings"])

    # Coordinator pre-send boundary and channel profile.
    def test_coordinator_draft_boundary_refuses_smoothed_draft(self):
        draft = "Issue closed, deployed and ready to ship. Merged: into main. Live: true."
        result = lint_coordinator_draft(draft, facts={"live": False})
        self.assertFalse(result["ok"])
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))
        self.assertIn("MISSING_STAGE_FIELD", codes(result))

    def test_channel_profile_needs_no_stage_fields_but_checks_claims(self):
        clean = "Three odds slip carries four legs. Booking code AB12-CD34 is printed exactly."
        self.assertEqual([], lint_report(clean, profile="channel",
                                         expected_codes=["AB12-CD34"])["findings"])
        smoothed = "The board is live and delivered, issue resolved."
        result = lint_report(smoothed, profile="channel",
                             facts={"live": False, "delivered": False})
        self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))
        self.assertNotIn("MISSING_STAGE_FIELD", codes(result))


if __name__ == "__main__":
    unittest.main()
