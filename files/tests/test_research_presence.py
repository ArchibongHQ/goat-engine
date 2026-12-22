import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from research_presence import (  # noqa: E402
    REGISTRY,
    audit_research_presence,
    validate_registry,
)

MAKER = {"id": "maker-1", "model": "glm"}
CHECKER = {"id": "checker-1", "model": "kimi"}


class ResearchPresenceTests(unittest.TestCase):
    def test_registry_names_source_and_reference(self):
        validate_registry(REGISTRY)
        self.assertGreaterEqual(len(REGISTRY), 5)
        for entry in REGISTRY:
            self.assertTrue(entry["source"])
            self.assertTrue(entry["reference"])
            self.assertTrue(entry["evidence_keys"])

    def test_present_recommendation_is_not_an_issue(self):
        entry = REGISTRY[0]
        result = audit_research_presence(
            {"fixture_id": "fx-1", "board_date": "2026-12-21",
             "evidence_keys": list(entry["evidence_keys"]),
             "evidence_ids": ["ev-1"]},
            registry=[entry], maker=MAKER, checker=CHECKER)
        self.assertEqual(result["rows"][0]["presence"], "present")
        self.assertEqual(result["issues"], [])

    def test_missing_recommendation_becomes_issue_with_reference(self):
        entry = REGISTRY[0]
        result = audit_research_presence(
            {"fixture_id": "fx-1", "board_date": "2026-12-21",
             "evidence_keys": [], "evidence_ids": ["ev-1"]},
            registry=[entry], maker=MAKER, checker=CHECKER)
        self.assertEqual(result["rows"][0]["presence"], "absent")
        self.assertEqual(len(result["issues"]), 1)
        issue = result["issues"][0]
        self.assertIn(entry["reference"], issue["detail"])
        self.assertIn(entry["source"], issue["detail"])
        self.assertNotEqual(issue["handoff"]["maker"]["id"],
                            issue["handoff"]["checker"]["id"])

    def test_unknown_when_analysis_carries_no_evidence_keys(self):
        result = audit_research_presence(
            {"fixture_id": "fx-1", "evidence_ids": ["ev-1"]},
            registry=[REGISTRY[0]], maker=MAKER, checker=CHECKER)
        self.assertEqual(result["rows"][0]["presence"], "unknown")
        self.assertEqual(len(result["issues"]), 1)

    def test_summary_counts(self):
        result = audit_research_presence(
            {"fixture_id": "fx-1", "evidence_keys": [],
             "evidence_ids": ["ev-1"]},
            maker=MAKER, checker=CHECKER)
        self.assertEqual(result["summary"]["absent"], len(REGISTRY))
        self.assertEqual(result["summary"]["present"], 0)


if __name__ == "__main__":
    unittest.main()
