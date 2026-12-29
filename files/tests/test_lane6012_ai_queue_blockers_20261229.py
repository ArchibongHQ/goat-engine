"""Lane 6012: AI queue blockers, template and referee producer.

Purpose: the expected goals queue template must ask for the
canonical metric kinds the validator judges, the exact competition
string the queue already knows, and source team pages on the
validator preferred domains. The referee queue producer must queue
the shared referee query when the card average is missing or zero,
and gap detection must never count a zero average as measured.
Unknown stays unknown, and no answer is edited by hand.

Lane 6022 adds the fresh blockers. A goals estimate answer with
null rates closes as explicit unavailable for measured expected
goals, while a measured answer keeps its kind. Unknown referee
names and unknown injuries queue in both producers, and both
producers agree on a numeric string card average.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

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
                "injuries": {
                    "home": {"status": "none_reported"},
                    "away": {"status": "none_reported"}}}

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


def _xg_answer(**over):
    row = {"team": "Hull City", "competition": "Championship",
           "season": "2026-2027", "matches_sample": 20,
           "xg_for_per_match": None, "xg_against_per_match": None,
           "xg_for_total": None, "xg_against_total": None,
           "metric_kind": "goals_estimate", "as_of": "2026-12-28",
           "source_urls": [
               "https://www.soccerway.com/teams/england/hull-city/"]}
    row.update(over)
    return row


class GoalsEstimateNullUnavailable(unittest.TestCase):
    """Null goals estimate closes unavailable, never quarantines."""

    def test_parser_closes_goals_estimate_null_as_unavailable(self):
        record, reasons = aimode_xg.parse_answer(
            json.dumps(_xg_answer()), "Hull City")
        self.assertIsNone(record)
        self.assertEqual(len(reasons), 1)
        self.assertTrue(reasons[0].startswith("unavailable"), reasons)
        self.assertIn("goals_estimate", reasons[0])

    def test_boundary_preserves_kind_and_names_unavailable(self):
        mapped, reasons, unavailable = google_ai_mode.canonical_xg_names(
            _xg_answer())
        self.assertTrue(unavailable)
        self.assertEqual(mapped["metric_kind"], "goals_estimate")
        self.assertEqual(reasons, [])
        payload, why = google_ai_mode.validated_xg_record(
            _xg_answer(), "Hull City", kickoff="2026-12-29",
            expected_competition="Championship",
            expected_season="2026-2027")
        self.assertIsNone(payload)
        self.assertEqual(
            why, ["explicit_unavailable:goals_estimate_no_measured_xg"])

    def test_validator_closes_goals_estimate_null_as_unavailable(self):
        result = aimode_validation.validate_xg_record(
            {"team": "Hull City", "competition": "Championship",
             "season": "2026-2027", "matches": 20,
             "xg_for": None, "xg_against": None,
             "metric_kind": "goals_estimate",
             "as_of": "2026-12-28",
             "source_urls": [
                 "https://www.soccerway.com/teams/england/hull-city/"]},
            expected_team="Hull City", competition="Championship",
            season="2026-2027", kickoff="2026-12-29")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(
            result["reasons"],
            ["explicit_unavailable:goals_estimate_no_measured_xg"])
        self.assertIsNone(result["payload"])
        self.assertEqual(result["audit"]["metric_kind"],
                         "goals_estimate")

    def test_goals_estimate_with_rates_still_quarantines(self):
        row = _xg_answer(xg_for_per_match=1.4,
                         xg_against_per_match=1.1)
        record, reasons = aimode_xg.parse_answer(row, "Hull City")
        self.assertIsNone(record)
        self.assertTrue(any("goals_estimate_not_measured_xg" in r
                            for r in reasons), reasons)
        payload, why = google_ai_mode.validated_xg_record(
            row, "Hull City", kickoff="2026-12-29",
            expected_competition="Championship",
            expected_season="2026-2027")
        self.assertIsNone(payload)
        self.assertIn("goals_estimate_not_measured_xg", why)

    def test_measured_xg_keeps_its_kind(self):
        row = _xg_answer(metric_kind="measured_xg",
                         xg_for_per_match=1.2,
                         xg_against_per_match=1.0)
        record, reasons = aimode_xg.parse_answer(row, "Hull City")
        self.assertEqual(reasons, [])
        self.assertEqual(record["metric_kind"], "measured_xg")
        payload, why = google_ai_mode.validated_xg_record(
            record, "Hull City", kickoff="2026-12-29",
            expected_competition="Championship",
            expected_season="2026-2027")
        self.assertIsNotNone(payload, why)
        self.assertEqual(payload["metric_kind"], "measured_xg")


class UnknownRefereeAndInjuriesQueue(unittest.TestCase):
    """Unknown names and injuries queue, producers agree."""

    def _event(self, referee=None, injuries=None):
        return {"eventId": "sr:match:1", "home": "A", "away": "B",
                "league": "League",
                "referee": ({"name": "Ref One",
                             "cards_per_match": 3.8}
                            if referee is None else referee),
                "injuries": ({
                    "home": {"status": "none_reported"},
                    "away": {"status": "none_reported"}}
                    if injuries is None else injuries)}

    def test_unknown_referee_names_queue_both_producers(self):
        for referee in (
                "Unknown", "not publicly announced",
                {"name": "Unknown", "cards_per_match": 3.8},
                {"name": "Not publicly announced",
                 "cards_per_match": "3.8"},
                {"cards_per_match": 3.8}):
            event = self._event(referee=referee)
            gap = google_ai_mode.referee_injuries_gap(event)
            self.assertTrue(gap["gap"], referee)
            self.assertIn("referee_missing", gap["reasons"], referee)
            self.assertEqual(
                aimode_gapfill.field_state("referee", event, {}),
                "missing", referee)

    def test_string_average_agrees_present_in_both_producers(self):
        event = self._event(referee={
            "name": "Ref One", "cards_per_match": "3.8"})
        self.assertFalse(
            google_ai_mode.referee_injuries_gap(event)["gap"])
        self.assertEqual(
            aimode_gapfill.field_state(
                "referee_card_avg", event, {}),
            "present")

    def test_unknown_injuries_queue_shared_producer(self):
        for injuries in (
                "Unknown", {"status": "unknown"},
                {"home": {"status": "unknown"},
                 "away": {"status": "unknown"}},
                {"home": "unknown", "away": "unknown"},
                {"home": [], "away": []}):
            event = self._event(injuries=injuries)
            gap = google_ai_mode.referee_injuries_gap(event)
            self.assertTrue(gap["gap"], injuries)
            self.assertIn("injuries_missing", gap["reasons"],
                          injuries)




class GoalsEstimateClosureGuards(unittest.TestCase):
    """Lane 6058: closure never beats team or stated figures."""

    def _boundary(self, **over):
        return google_ai_mode.validated_xg_record(
            _xg_answer(**over), "Hull City", kickoff="2026-12-29",
            expected_competition="Championship",
            expected_season="2026-2027")

    def test_wrong_team_never_closes_unavailable(self):
        payload, why = self._boundary(team="Leeds United")
        self.assertIsNone(payload)
        self.assertIn("wrong_team", why)
        self.assertFalse(any("unavailable" in r for r in why), why)

    def test_plain_unavailable_wrong_team_never_closes(self):
        payload, why = self._boundary(
            team="Leeds United", metric_kind="unavailable")
        self.assertIsNone(payload)
        self.assertIn("wrong_team", why)
        self.assertFalse(any("unavailable" in r for r in why), why)

    def test_string_rate_never_closes_unavailable(self):
        payload, why = self._boundary(xg_for_per_match="1.4")
        self.assertIsNone(payload)
        self.assertIn("xg_for_not_numeric", why)
        self.assertFalse(any("unavailable" in r for r in why), why)

    def test_alias_total_never_closes_unavailable(self):
        payload, why = self._boundary(xgf_total=28.0)
        self.assertIsNone(payload)
        self.assertFalse(any("unavailable" in r for r in why), why)
        result = aimode_validation.validate_xg_record(
            {"team": "Hull City", "competition": "Championship",
             "season": "2026-2027", "matches": 20,
             "xg_for": None, "xg_against": None,
             "xg_for_total": None, "xg_against_total": None,
             "xgf_total": 28.0, "metric_kind": "goals_estimate",
             "as_of": "2026-12-28",
             "source_urls": [
                 "https://www.soccerway.com/teams/england/hull-city/"]},
            expected_team="Hull City", competition="Championship",
            season="2026-2027", kickoff="2026-12-29")
        self.assertNotEqual(result["status"], "unavailable")
        self.assertFalse(any(
            "unavailable" in r for r in result["reasons"]), result)


class ParserClosureGuards(unittest.TestCase):
    """Lane 6058: parser and collect closure guards."""

    def _parse(self, **over):
        return aimode_xg.parse_answer(
            json.dumps(_xg_answer(**over)), "Hull City")

    def test_plain_unavailable_wrong_team_quarantines(self):
        record, why = self._parse(
            team="Leeds United", metric_kind="unavailable")
        self.assertIsNone(record)
        self.assertFalse(any(r.startswith("unavailable") for r in why), why)

    def test_plain_unavailable_stated_figure_quarantines(self):
        record, why = self._parse(
            metric_kind="unavailable", xg_for_per_match=1.4)
        self.assertIsNone(record)
        self.assertFalse(any(r.startswith("unavailable") for r in why), why)

    def test_plain_unavailable_flag_quarantines(self):
        record, why = self._parse(
            metric_kind="unavailable", identity_flag="slug mismatch")
        self.assertIsNone(record)
        self.assertFalse(any(r.startswith("unavailable") for r in why), why)

    def test_goals_null_flag_quarantines(self):
        for flag in ("source_flag", "note"):
            record, why = self._parse(**{flag: "check source"})
            self.assertIsNone(record)
            self.assertFalse(
                any(r.startswith("unavailable") for r in why), why)

    def test_collect_phrase_never_stamps_over_quarantine(self):
        out = google_ai_mode._xg_explicit_unavailable_reasons(
            "not publicly available", None,
            ["wrong_team: answer named Leeds United"])
        self.assertEqual(out, [])




class BoundaryCollectClosureGuards(unittest.TestCase):
    """Lane 6058: boundary stated figure, collect validator stamp."""

    def test_plain_unavailable_stated_figure_quarantines(self):
        for over in ({"xg_for_per_match": 1.4},
                     {"xg_for_total": 28.0}):
            payload, why = google_ai_mode.validated_xg_record(
                _xg_answer(metric_kind="unavailable", **over),
                "Hull City", kickoff="2026-12-29",
                expected_competition="Championship",
                expected_season="2026-2027")
            self.assertIsNone(payload)
            self.assertFalse(
                any("unavailable" in r for r in why), why)

    def test_collect_validator_quarantine_retracts_stamp(self):
        answer = _xg_answer(
            metric_kind="measured_xg", xg_for_per_match=1.4,
            xg_against_per_match=1.1, competition="Premier League",
            note="away figure not publicly available")
        with tempfile.TemporaryDirectory() as tmp:
            stats = google_ai_mode.collect_xg(
                ["Hull City"], {}, Path(tmp) / "cache.json",
                lambda query: json.dumps(answer), sleep_s=0,
                sleep=lambda seconds: None,
                team_scopes={"Hull City": ("Championship",
                                           "2026-2027")},
                date="2026-12-29")
        self.assertNotIn(
            "Hull City", stats.get("explicit_unavailable") or [])


if __name__ == "__main__":
    unittest.main()
