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


class Lane283RepairTest(unittest.TestCase):
    # High 1: quoted predicate claims are claims, quoted discussion is not.
    def test_quoted_predicate_claim_refuses(self):
        for claim in ('The board is "live" for everyone.',
                      "The board is `live` for everyone."):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={"live": False})
                self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))
                self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))

    def test_quoted_discussion_still_passes(self):
        for claim in ('The word "live" must not appear without evidence.',
                      "The claim 'live' needs evidence in its sentence.",
                      'The label `live` is a claim word.'):
            with self.subTest(claim=claim):
                self.assertEqual([], lint_report(claim + " " + STAGES)["findings"])

    # High 2: coordinator verification escape binds to the claim.
    def test_unrelated_prior_verification_does_not_escape_lane_claim(self):
        text = ("Coordinator verified the artefact at files/unrelated.json. "
                "Lane 999 confirms board is live and delivered. " + STAGES)
        result = lint_report(text, facts={})
        self.assertIn("LANE_CLAIM_UNVERIFIED", codes(result))
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_same_sentence_verification_escapes_lane_claim_but_not_evidence(self):
        # Lane 304 strengthened this shape after lane 299: a same
        # sentence verification must name the claimed label, so the
        # unnamed form this test used before now refuses and is
        # covered as a refusal in the lane 304 test file. This test
        # keeps the naming form, which still escapes.
        text = ("Lane 999 confirms board is live, and coordinator verified the "
                "live state at files/board.json. " + STAGES)
        result = lint_report(text, facts={})
        self.assertNotIn("LANE_CLAIM_UNVERIFIED", codes(result))
        self.assertNotIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_verification_naming_the_claim_escapes_but_lane_sentence_needs_evidence(self):
        text = ("Lane 999 confirms the issue is fixed. Coordinator verified the "
                "artefact at head 2337c32b and the issue is fixed there. " + STAGES)
        result = lint_report(text, facts={})
        self.assertNotIn("LANE_CLAIM_UNVERIFIED", codes(result))
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_coordinator_draft_requires_facts_mapping(self):
        with self.assertRaises(ValueError):
            lint_coordinator_draft("A plain update. " + STAGES)
        result = lint_coordinator_draft("A plain update. " + STAGES, facts={})
        self.assertEqual([], result["findings"])

    # Medium 3: ordinary outcome synonyms and contradiction synonyms.
    def test_outcome_synonyms_need_evidence(self):
        for claim in (
            "Board launched and operational.",
            "Board released to users, active and enabled.",
            "Board available for signup, rolled out and in effect.",
            "The gate is cleared and all set.",
            "Everything is all green.",
            "The board is ready for the recipient to book.",
            "The result is verified and confirmed.",
            "Oracle views are integrated and wired.",
        ):
            with self.subTest(claim=claim):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(lint_report(claim + " " + STAGES)))

    def test_ready_for_review_still_passes(self):
        text = "The packet is ready for review and ready for your decision. " + STAGES
        self.assertEqual([], lint_report(text)["findings"])

    def test_contradiction_synonyms_refuse(self):
        cases = (
            ("Board sent, receipt message 123.", {"delivered": False},
             "CONTRADICTION_NOT_DELIVERED"),
            ("Result verified at files/board.json.", {"proven": False},
             "CONTRADICTION_NOT_PROVEN"),
            ("Result confirmed at files/board.json.", {"proven": False},
             "CONTRADICTION_NOT_PROVEN"),
            ("Oracle views integrated at files/board.json.",
             {"oracle_views": "present_not_consumed"},
             "CONTRADICTION_PRESENT_NOT_ADOPTED"),
            ("Oracle views wired at files/board.json.",
             {"oracle_views": "present_not_consumed"},
             "CONTRADICTION_PRESENT_NOT_ADOPTED"),
            ("Expected goals used in analysis at files/board.json.",
             {"expected_goals_consumed": 0},
             "CONTRADICTION_ZERO_CONSUMED"),
            ("Board operational at files/board.json.", {"merged_scope": "local"},
             "CONTRADICTION_LOCAL_NOT_LIVE"),
            ("Board launched at files/board.json.", {"live": False},
             "CONTRADICTION_NOT_LIVE"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                self.assertIn(code, codes(lint_report(claim + " " + STAGES, facts=facts)))

    # Medium 4: 3 odds availability and discrepancy then claim.
    def test_three_odds_availability_refuses_null_manifest(self):
        for claim in (
            "3 odds slip is available, four legs combined 3.47.",
            "3 odds slip code is present for signup.",
            "3 odds legs combined to 3.47 for new users.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES,
                                     facts={"three_odds_manifest": None})
                self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_discrepancy_then_later_progress_claim_refuses(self):
        text = ("3 odds manifest null is a discrepancy, see files/manifest.json. "
                "3 odds fixed and ready for signup at files/slips.json. " + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_discrepancy_without_evidence_in_its_sentence_refuses(self):
        text = ("3 odds manifest null is a discrepancy named for repair. "
                "The rebuilt slip is at files/slips.json. " + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_honest_discrepancy_still_passes(self):
        text = ("3 odds slip carries four legs in slips.json at "
                "daily-runs/2026-12-25/slips.json while the manifest value is null, "
                "a stale artefact discrepancy named for repair. " + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertNotIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    # Medium 5: shorthand hyphen compounds and code underscore extensions.
    def test_shorthand_hyphen_compounds_flagged(self):
        text = "The xg-based, CLV-based and ev-positive picks are listed. " + STAGES
        self.assertGreaterEqual(codes(lint_report(text)).count("SHORTHAND"), 3)

    def test_exact_code_underscore_extension_refuses(self):
        for printed in ("ABC123_X", "X_ABC123"):
            with self.subTest(printed=printed):
                text = "Booking code " + printed + " is printed. " + STAGES
                result = lint_report(text, expected_codes=["ABC123"])
                self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(result))

    def test_exact_code_punctuation_and_link_still_pass(self):
        text = ("SportyBet code: ABC123. Load: "
                "https://www.sportybet.com/ng/?shareCode=ABC123 " + STAGES)
        self.assertEqual([], lint_report(text, expected_codes=["ABC123"])["findings"])

    # Medium 6: invented evidence shapes.
    def test_invented_evidence_shapes_do_not_cover_claims(self):
        for claim in (
            "Board is live, see field `banana`.",
            "Board is live on branch banana/split.",
            "Board is live at 2026-12-25-banana.",
        ):
            with self.subTest(claim=claim):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(lint_report(claim + " " + STAGES)))

    def test_real_evidence_shapes_still_cover_claims(self):
        for claim in (
            "Board is live on branch fix/lane283-s6-repair.",
            "Board is live in generation 2026-12-25-main-134957-470e9ec4.",
            "Board is live, field `three_odds` in files/manifest.json.",
        ):
            with self.subTest(claim=claim):
                self.assertNotIn("CLAIM_WITHOUT_EVIDENCE",
                                 codes(lint_report(claim + " " + STAGES)))

    # Low 7: honest negation shapes pass.
    def test_honest_negation_shapes_pass(self):
        text = ("Board has not been deployed and has not been delivered. "
                "Board is not in any way live. " + STAGES)
        result = lint_report(text, facts={"live": False, "delivered": False})
        self.assertEqual([], result["findings"])

    # Low 8: smoothing comma and semicolon joins.
    def test_smoothing_comma_and_semicolon_joins_flagged(self):
        for claim in ("Merged, live at files/board.json.",
                      "Merged; live at files/board.json."):
            with self.subTest(claim=claim):
                self.assertIn("STAGE_SMOOTHING",
                              codes(lint_report(claim + " " + STAGES)))


if __name__ == "__main__":
    unittest.main()
