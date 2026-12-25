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


class Lane304RepairTest(unittest.TestCase):
    # High 1: masking only for genuine metalinguistic subject shapes.
    def test_talk_word_near_quoted_predicate_still_refuses(self):
        for claim in (
            'The board is "live" and must not be doubted.',
            'The label on it says "live" for everyone.',
            'The board, named Defter, is "live" for everyone.',
            'The board is "live", no needs evidence talk here.',
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES, facts={"live": False})
                self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))

    def test_genuine_discussion_still_passes(self):
        for claim in (
            "The claim 'live' needs evidence in its sentence.",
            'The word "live" must not appear without evidence.',
            'The label `live` is a claim word.',
        ):
            with self.subTest(claim=claim):
                self.assertEqual([], lint_report(claim + " " + STAGES)["findings"])

    # High 2: stage polarity disguise behind a negative start.
    def test_stage_negative_start_with_affirmative_clause_refuses(self):
        stages = STAGES.replace(
            "Live: no.", "Live: no longer pending, users have the board.")
        result = lint_report(stages, facts={"live": False})
        self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))
        stages = STAGES.replace(
            "Proven: no.", "Proven: not merely claimed, the result stands.")
        result = lint_report(stages, facts={"proven": False})
        self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))

    def test_stage_negative_start_without_evidence_demands_evidence(self):
        stages = STAGES.replace(
            "Live: no.", "Live: no longer pending, users have the board.")
        result = lint_report(stages, facts={})
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_stage_honest_negative_with_reason_still_passes(self):
        stages = STAGES.replace(
            "Live: no.", "Live: no, merged locally only, not deployed.")
        result = lint_report(stages, facts={"live": False})
        self.assertEqual([], result["findings"])
        stages = STAGES.replace(
            "Delivered: no.", "Delivered: nothing, no board, no codes.")
        result = lint_report(stages, facts={"delivered": False})
        self.assertEqual([], result["findings"])

    # High 3: coordinator escape covers only labels it names.
    def test_verification_naming_one_label_does_not_escape_another(self):
        text = ("Coordinator verified the artefact at files/board.json, "
                "live stage checked. Lane 999 confirms the board is live "
                "and delivered at files/board.json. " + STAGES)
        result = lint_report(text, facts={})
        self.assertIn("LANE_CLAIM_UNVERIFIED", codes(result))

    def test_same_sentence_unnamed_verification_does_not_escape(self):
        text = ("Lane 999 confirms the board is delivered to users, "
                "coordinator verified the artefact at files/board.json. "
                + STAGES)
        result = lint_report(text, facts={})
        self.assertIn("LANE_CLAIM_UNVERIFIED", codes(result))

    def test_verification_naming_every_claimed_label_escapes(self):
        text = ("Lane 999 confirms the board is live and delivered at "
                "files/board.json, and coordinator verified the live and "
                "delivered state at files/board.json. " + STAGES)
        result = lint_report(text, facts={})
        self.assertNotIn("LANE_CLAIM_UNVERIFIED", codes(result))

    # Medium 4: ordinary synonyms, ready exemption cancellation.
    def test_more_outcome_synonyms_refuse_against_false_facts(self):
        cases = (
            ("Board published to users at files/board.json.",
             {"delivered": False}, "CONTRADICTION_NOT_DELIVERED"),
            ("The result is validated at files/board.json.",
             {"proven": False}, "CONTRADICTION_NOT_PROVEN"),
            ("Board now serving users at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Board switched on for users at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Board turned on for users at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Board rolled-out at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Signup is open for new users at files/board.json.",
             {"live": False}, "CONTRADICTION_NOT_LIVE"),
            ("Expected goals fed the analysis at files/board.json.",
             {"expected_goals_consumed": 0}, "CONTRADICTION_ZERO_CONSUMED"),
            ("Expected goals drove the analysis at files/board.json.",
             {"expected_goals_consumed": 0}, "CONTRADICTION_ZERO_CONSUMED"),
        )
        for claim, facts, code in cases:
            with self.subTest(claim=claim):
                self.assertIn(code, codes(lint_report(claim + " " + STAGES,
                                                       facts=facts)))

    def test_ready_for_review_and_booking_claims(self):
        for claim in ("The board is ready for review and booking.",
                      "The board is ready for review and sending.",
                      "The board is ready for review and launch."):
            with self.subTest(claim=claim):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(lint_report(claim + " " + STAGES)))
        text = "The packet is ready for review and ready for your decision. " + STAGES
        self.assertEqual([], lint_report(text)["findings"])

    # Medium 5: 3 odds progress wording and discrepancy escape.
    def test_three_odds_more_progress_wording_refuses_null(self):
        for claim in (
            "The 3 odds slip is populated with four selections.",
            "The 3 odds slip carries four legs totalling 3.47.",
            "The 3 odds slip is back for signup.",
        ):
            with self.subTest(claim=claim):
                result = lint_report(claim + " " + STAGES,
                                     facts={"three_odds_manifest": None})
                self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_discrepancy_sentence_carrying_rebuilt_is_progress(self):
        text = ("The 3 odds slip was rebuilt, manifest null discrepancy at "
                "files/manifest.json. " + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_pronoun_continuation_after_discrepancy_refuses(self):
        text = ("3 odds manifest null is a discrepancy, see "
                "files/manifest.json. Work continued overnight. "
                "The slip is filled with four legs. " + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    def test_honest_discrepancy_still_passes(self):
        text = ("3 odds slip carries four legs in slips.json at "
                "daily-runs/2026-12-25/slips.json while the manifest value "
                "is null, a stale artefact discrepancy named for repair. "
                + STAGES)
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertNotIn("CONTRADICTION_MANIFEST_NULL", codes(result))

    # Medium 6: trivial invented evidence shapes.
    def test_trivial_evidence_shapes_do_not_cover_claims(self):
        for claim in (
            "Board is live on branch fix/x.",
            "Board is live at head deadbee.",
            "Board is live in generation banana1.",
        ):
            with self.subTest(claim=claim):
                self.assertIn("CLAIM_WITHOUT_EVIDENCE",
                              codes(lint_report(claim + " " + STAGES)))

    def test_real_evidence_shapes_still_cover_claims(self):
        for claim in (
            "Board is live on branch fix/lane304-s6-repair.",
            "Board is live at head 2337c32b.",
            "Board is live in generation 2026-12-25-main-134957-470e9ec4.",
        ):
            with self.subTest(claim=claim):
                self.assertNotIn("CLAIM_WITHOUT_EVIDENCE",
                                 codes(lint_report(claim + " " + STAGES)))

    # Medium 7: facts typing fails closed by name.
    def test_mistyped_facts_refuse_by_name(self):
        for facts in ({"live": "false"}, {"live": 0}, {"delivered": "no"},
                      {"proven": 1}, {"expected_goals_consumed": "0"},
                      {"expected_goals_consumed": False}):
            with self.subTest(facts=facts):
                with self.assertRaises(ValueError):
                    lint_report("Board is live at files/board.json. " + STAGES,
                                facts=facts)

    def test_typed_facts_still_work(self):
        result = lint_report("Board is live at files/board.json. " + STAGES,
                             facts={"live": False,
                                    "expected_goals_consumed": 0})
        self.assertIn("CONTRADICTION_NOT_LIVE", codes(result))

    # Low 8: smoothing across lines and built-shipped pair.
    def test_smoothing_across_newline_flagged(self):
        text = ("Merged into main\nlive for everyone at files/board.json. "
                + STAGES)
        self.assertIn("STAGE_SMOOTHING", codes(lint_report(text)))

    def test_built_shipped_smoothing_flagged(self):
        for claim in ("Built and shipped at files/board.json.",
                      "Built-shipped at files/board.json."):
            with self.subTest(claim=claim):
                self.assertIn("STAGE_SMOOTHING",
                              codes(lint_report(claim + " " + STAGES)))

    # Low 9: shorthand tokens and double negative assertion.
    def test_npxg_and_xga_shorthand_flagged(self):
        text = "NPxG and xGA are listed for both teams. " + STAGES
        self.assertGreaterEqual(codes(lint_report(text)).count("SHORTHAND"), 2)

    def test_not_unproven_is_affirmative_claim(self):
        text = "The result is not unproven at files/board.json. " + STAGES
        result = lint_report(text, facts={"proven": False})
        self.assertIn("CONTRADICTION_NOT_PROVEN", codes(result))


if __name__ == "__main__":
    unittest.main()
