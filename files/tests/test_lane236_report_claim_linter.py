import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from report_claim_linter import COORDINATOR_CHECKLIST, lint_report


STAGES = (
    "Recorded: yes, in [record](sandbox://workspace/scratch/record.md). "
    "Built: yes, branch fix/example at head 2337c32b. "
    "Merged: no. Live: no. Delivered: no. Proven: no."
)


def codes(result):
    return [finding["code"] for finding in result["findings"]]


class ReportClaimLinterTest(unittest.TestCase):
    def test_replay_three_odds_rebuilt_beside_manifest_null_fails(self):
        text = "3 odds rebuilt with four legs at combined odds 3.47 and is fixed. " + STAGES
        result = lint_report(text, facts={"three_odds_manifest": None})
        self.assertFalse(result["ok"])
        self.assertIn("CONTRADICTION_MANIFEST_NULL", codes(result))
        self.assertIn("CLAIM_WITHOUT_EVIDENCE", codes(result))

    def test_replay_merged_local_beside_live_fails(self):
        text = "The fix is merged locally and live. " + STAGES
        result = lint_report(text, facts={"merged_scope": "local"})
        self.assertIn("STAGE_SMOOTHING", codes(result))
        self.assertIn("CONTRADICTION_LOCAL_NOT_LIVE", codes(result))

    def test_replay_present_oracle_views_beside_adopted_fails(self):
        text = "Oracle views are present and adopted. " + STAGES
        result = lint_report(text, facts={"oracle_views": "present_not_consumed"})
        self.assertIn("STAGE_SMOOTHING", codes(result))
        self.assertIn("CONTRADICTION_PRESENT_NOT_ADOPTED", codes(result))

    def test_replay_expected_goals_acquired_beside_consumed_fails(self):
        text = "Expected goals were acquired and consumed. " + STAGES
        result = lint_report(text, facts={"expected_goals_consumed": 0})
        self.assertIn("STAGE_SMOOTHING", codes(result))
        self.assertIn("CONTRADICTION_ZERO_CONSUMED", codes(result))

    def test_mandatory_stage_fields_are_separate(self):
        result = lint_report("Recorded and built: yes. Merged/live: yes. Delivered: no.")
        self.assertIn("MISSING_STAGE_FIELD", codes(result))
        self.assertIn("STAGE_SMOOTHING", codes(result))

    def test_lane_claim_forwarded_as_fact_is_flagged(self):
        text = "Lane 212 reports the issue is fixed and done. " + STAGES
        result = lint_report(text)
        self.assertIn("LANE_CLAIM_UNVERIFIED", codes(result))

    def test_shorthand_and_banned_dash_are_flagged(self):
        text = "The xG and EV+ view is ready \u2014 see the card. " + STAGES
        result = lint_report(text)
        self.assertIn("SHORTHAND", codes(result))
        self.assertIn("BANNED_DASH", codes(result))

    def test_exact_code_must_be_preserved_byte_for_byte(self):
        text = "Booking code AB12-CD34 is printed exactly. " + STAGES
        self.assertTrue(lint_report(text, expected_codes=["AB12-CD34"])["ok"])
        changed = lint_report(text, expected_codes=["AB12CD34"])
        self.assertIn("EXACT_CODE_NOT_PRESERVED", codes(changed))

    def test_compliant_staged_report_with_evidence_passes(self):
        text = (
            "The checker is fixed in the isolated branch, proven by targeted test output "
            "9 tests passed at head 2337c32b in files/tests/test_lane236_report_claim_linter.py. "
            "Recorded: yes, in [record](sandbox://workspace/scratch/lane236.md). "
            "Built: yes, branch fix/lane236 at head 2337c32b. Merged: no. Live: no. "
            "Delivered: no board and no codes. Proven: targeted tests only, "
            "9 tests passed in the named test file. "
            "Oracle native categories are not adopted. Expected goals were not consumed. "
            "Booking code AB12-CD34 is preserved exactly."
        )
        result = lint_report(text, expected_codes=["AB12-CD34"])
        self.assertEqual([], result["findings"])
        self.assertTrue(result["ok"])

    def test_coordinator_checklist_names_artefact_verification(self):
        joined = " ".join(COORDINATOR_CHECKLIST).lower()
        self.assertIn("artefact", joined)
        self.assertIn("generation", joined)
        self.assertIn("head", joined)
        self.assertIn("lane claim", joined)


if __name__ == "__main__":
    unittest.main()
