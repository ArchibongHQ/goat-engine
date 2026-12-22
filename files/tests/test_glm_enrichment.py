"""Tests for GLM enrichment verification joining plumbing.

The copied Google AI Mode and gap filling routes stay byte identical
under their hash manifest. Enriched values carry provenance, source
agreement state, and a named decision weight. Missing data stays
honestly missing, and unverified values never enter as fact.
"""

import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import glm_enrichment
from trinity_router import MockTransport, TrinityRouter


def observation(source, value):
    return {"source": source, "value": value,
            "retrieved_at": "2026-12-21T12:51:00+01:00",
            "route": "google_ai_mode"}


class VerifyValueTests(unittest.TestCase):
    def test_two_agreeing_sources_accept_with_named_weight(self):
        record = glm_enrichment.verify_value("referee_yellow_cards", [
            observation("google_ai_mode", 4.2),
            observation("structured_referee_feed", 4.2),
        ])
        self.assertTrue(record["accepted"])
        self.assertEqual(record["value"], 4.2)
        self.assertEqual(record["agreement_state"],
                         "multi_source_agreement")
        self.assertEqual(record["decision_weight"],
                         glm_enrichment.ENRICHMENT_DECISION_WEIGHT)
        self.assertGreater(record["decision_weight"], 0)
        self.assertEqual(
            [row["source"] for row in record["provenance"]],
            ["google_ai_mode", "structured_referee_feed"])

    def test_single_source_is_unverified_with_zero_weight(self):
        record = glm_enrichment.verify_value("expected_goals_home", [
            observation("google_ai_mode", 1.8),
        ])
        self.assertFalse(record["accepted"])
        self.assertIsNone(record["value"])
        self.assertEqual(record["agreement_state"], "unverified")
        self.assertEqual(record["decision_weight"], 0.0)
        self.assertEqual(record["candidate_values"], [1.8])

    def test_same_source_twice_is_not_agreement(self):
        record = glm_enrichment.verify_value("expected_goals_home", [
            observation("google_ai_mode", 1.8),
            observation("google_ai_mode", 1.8),
        ])
        self.assertFalse(record["accepted"])
        self.assertEqual(record["decision_weight"], 0.0)

    def test_conflicting_sources_are_unverified(self):
        record = glm_enrichment.verify_value("injury_count", [
            observation("google_ai_mode", 2),
            observation("structured_injury_feed", 3),
        ])
        self.assertFalse(record["accepted"])
        self.assertIsNone(record["value"])
        self.assertEqual(record["agreement_state"], "conflicting")
        self.assertEqual(record["decision_weight"], 0.0)

    def test_no_observation_stays_honestly_missing(self):
        record = glm_enrichment.verify_value("player_shots", [])
        self.assertFalse(record["accepted"])
        self.assertIsNone(record["value"])
        self.assertEqual(record["agreement_state"], "missing")
        self.assertEqual(record["decision_weight"], 0.0)


class EnrichMissingTests(unittest.TestCase):
    def test_only_missing_fields_are_enriched(self):
        result = glm_enrichment.enrich_missing(
            {"present_stat": 7, "missing_stat": None},
            {"present_stat": [observation("google_ai_mode", 9),
                              observation("other_source", 9)],
             "missing_stat": [observation("google_ai_mode", 3),
                              observation("other_source", 3)],
             "absent_stat": [observation("google_ai_mode", 5)]})
        self.assertEqual(result["values"]["present_stat"], 7)
        self.assertEqual(result["values"]["missing_stat"], 3)
        self.assertIsNone(result["values"]["absent_stat"])
        self.assertNotIn("present_stat", result["records"])
        self.assertTrue(result["records"]["missing_stat"]["accepted"])
        self.assertEqual(
            result["records"]["absent_stat"]["agreement_state"],
            "unverified")


class RouterAndCopiedRouteTests(unittest.TestCase):
    def test_router_names_enrichment_job_with_glm_default(self):
        router = TrinityRouter(transport=MockTransport())
        classification = router.classify(
            {"job_type": "glm_enrichment_verification"})
        self.assertEqual(classification["model"], "glm-5.3")
        self.assertEqual(classification["budget_category"], "board")
        self.assertEqual(classification["fallback_kind"], "deterministic")

    def test_router_fallback_is_deterministic_and_spends_nothing(self):
        router = TrinityRouter(
            transport=MockTransport(failures={"glm-5.3": "cap"}))
        result = router.route(
            {"job_type": "glm_enrichment_verification",
             "prompt": "Verify the acquired statistics."})
        self.assertFalse(result["model_ran"])
        self.assertEqual(result["fallback_kind"], "deterministic")
        self.assertFalse(result["paid_fallback_used"])

    def test_copied_routes_match_hash_manifest(self):
        self.assertEqual(glm_enrichment.verify_copied_routes(), [])

    def test_terms_risk_is_named_and_code_is_not_disabled(self):
        risk = glm_enrichment.TERMS_RISK
        self.assertIn("Google AI Mode", risk["exact_source"])
        self.assertIn("terms", risk["exact_risk"])
        self.assertEqual(risk["decision_owner"], "Peter")
        self.assertFalse(risk["copied_code_disabled"])


if __name__ == "__main__":
    unittest.main()
