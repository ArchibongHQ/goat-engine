"""Lane 6012: AI queue blockers, template and referee producer.

Purpose: the expected goals queue template must ask for the
canonical metric kinds the validator judges, the exact competition
string the queue already knows, and source team pages on the
validator preferred domains. The referee queue producer must queue
the shared referee query when the card average is missing or zero,
and gap detection must never count a zero average as measured.
Unknown stays unknown, and no answer is edited by hand.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill
import aimode_validation
import aimode_xg
import google_ai_mode


class TemplateCanonicalKinds(unittest.TestCase):
    """The template states canonical kinds, never a legacy spelling."""

    def test_template_asks_canonical_metric_kind(self):
        query = aimode_xg.QUERY_TEMPLATE.format(
            team="Hull City", league="Championship")
        self.assertIn('"metric_kind": "measured_xg"', query)
        self.assertIn('"goals_estimate"', query)
        self.assertIn('"unavailable"', query)
        self.assertNotIn('"xg_basis": "expected_goals"', query)

    def test_template_demands_exact_competition_and_sources(self):
        query = aimode_xg.QUERY_TEMPLATE.format(
            team="Hull City", league="Championship")
        self.assertIn('"competition": "Championship"', query)
        for domain in aimode_validation.PREFERRED_SOURCE_DOMAINS:
            self.assertIn(domain, query)


class RefereeCardAverageQueue(unittest.TestCase):
    """Card average missing or zero queues the shared query."""

    def _event(self, referee):
        return {"eventId": "sr:match:1", "home": "A", "away": "B",
                "league": "League", "referee": referee,
                "injuries": {"home": [], "away": []}}

    def test_name_present_average_missing_queues(self):
        gap = google_ai_mode.referee_injuries_gap(
            self._event({"name": "Ref One"}))
        self.assertTrue(gap["gap"])
        self.assertIn("referee_card_avg_missing", gap["reasons"])

    def test_average_zero_queues(self):
        gap = google_ai_mode.referee_injuries_gap(
            self._event({"name": "Ref One", "cards_per_match": 0}))
        self.assertTrue(gap["gap"])
        self.assertIn("referee_card_avg_missing", gap["reasons"])

    def test_average_present_does_not_queue(self):
        gap = google_ai_mode.referee_injuries_gap(
            self._event({"name": "Ref One", "cards_per_match": 3.8}))
        self.assertFalse(gap["gap"])

    def test_gapfill_zero_average_is_missing(self):
        event = self._event({"name": "Ref One", "cards_per_match": 0})
        self.assertEqual(
            aimode_gapfill.field_state(
                "referee_card_avg", event, {}),
            "partial")


if __name__ == "__main__":
    unittest.main()
