#!/usr/bin/env python3
"""Synthetic tests for the restored endpoint families.

Every payload here is synthetic and labelled as such. No network
call is made. Run from files with the unittest module naming this
test file.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import restored_endpoint_families as ref

NOW = "2026-12-21T05:30:00+00:00"


def event(**kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "league": "Synthetic League"}
    base.update(kw)
    return base


def record(family, **kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "retrieved_at": NOW,
            "source": "synthetic lawful route",
            "value": {"note": "synthetic context"}}
    base.update(kw)
    return {family: [base]}


class TestRegistry(unittest.TestCase):
    def test_thirteen_families_in_three_groups(self):
        # Deviation audit, 24 Dec 2026: Apify Flashscore, the
        # unused OpenWeather key and OpenClaw are discarded and do
        # not return renamed as substitutes.
        self.assertEqual(len(ref.REGISTRY), 13)
        for discarded in ("apify_flashscore_actor",
                          "openweather_dead_config",
                          "openclaw_gateway"):
            self.assertNotIn(discarded, ref.REGISTRY)
        counts = {}
        for spec in ref.REGISTRY.values():
            counts[spec["group"]] = counts.get(spec["group"], 0) + 1
            if spec["group"] in ref.DECISION_GROUPS:
                self.assertGreater(spec["weight"], 0.0)
                self.assertTrue(spec["affects_selections"])
                self.assertEqual(spec["role"], "decision_maker")
            else:
                self.assertEqual(spec["weight"], 0.0)
                self.assertFalse(spec["affects_selections"])
            self.assertTrue(spec["lawful_route"])
            self.assertTrue(spec["terms_blocker"])
            self.assertTrue(spec["consumer"])
        self.assertEqual(counts, ref.EXPECTED_GROUPS)


class TestAttach(unittest.TestCase):
    def test_present_record_consumed_with_provenance(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("espn_fixture_discovery"),
            retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(
            block["espn_fixture_discovery"]["status"], "present")
        self.assertEqual(
            block["espn_fixture_discovery"]["source"],
            "synthetic lawful route")
        self.assertEqual(
            out["coverage"]["espn_fixture_discovery"]["present"], 1)
        entry = [e for e in out["consumption_ledger"]
                 if e["family"] == "espn_fixture_discovery"][0]
        self.assertTrue(entry["consumed"])

    def test_missing_family_named_honestly(self):
        events = [event()]
        out = ref.attach_restored_context(events, {},
                                          retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"]
        self.assertEqual(len(block), 13)
        for row in block.values():
            self.assertEqual(row["status"], "missing")
            self.assertTrue(row["reason"])
            self.assertTrue(row["lawful_route"])
        self.assertEqual(len(out["consumption_ledger"]), 13)
        for entry in out["consumption_ledger"]:
            self.assertFalse(entry["consumed"])
            self.assertTrue(entry["honest_gap"])

    def test_identity_mismatch_never_attaches(self):
        events = [event()]
        bad = record("betfair_exchange", eventId="sr:match:999")
        ref.attach_restored_context(events, bad, retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "betfair_exchange"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("identity", row["reason"])

    def test_no_fixture_added_and_simulated_excluded(self):
        events = [event(), event(eventId="sr:match:2",
                                 league="SRL Simulated League")]
        out = ref.attach_restored_context(
            events, record("flashscore_fixture_discovery"),
            retrieved_at=NOW)
        self.assertEqual(len(events), 2)
        self.assertEqual(out["eligible_fixtures"], 1)
        self.assertEqual(
            events[1]["restored_endpoint_context"]["status"],
            "excluded_simulated_fixture")

    def test_language_model_context_unverified_and_no_price(self):
        events = [event()]
        ref.attach_restored_context(
            events, record("google_ai_mode"), retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"]["google_ai_mode"]
        self.assertTrue(row["unverified"])
        self.assertGreater(row["weight"], 0.0)
        events = [event()]
        priced = record("gemini_odds_gap_fill",
                        value={"odds": 1.9})
        ref.attach_restored_context(events, priced,
                                    retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "gemini_odds_gap_fill"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("model price refused", row["reason"])

    def test_decision_signal_contributes_capped(self):
        events = [event()]
        records = {}
        for family in ("betfair_exchange", "live_odds_consensus",
                       "perplexity_platform_predictions",
                       "fixture_intel_panel", "google_ai_mode",
                       "gemini_odds_gap_fill"):
            records.update(record(family, value={"lean": "home"}))
        ref.attach_restored_context(events, records,
                                    retrieved_at=NOW)
        signal = events[0]["restored_decision_signal"]
        self.assertTrue(signal["affects_selections"])
        self.assertEqual(len(signal["contributions"]), 6)
        self.assertLessEqual(signal["score"], ref.DECISION_SIGNAL_CAP)
        self.assertGreater(signal["score"], 0.0)

    def test_duplicate_records_first_wins_and_is_named(self):
        events = [event()]
        first = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                 "away": "Beta United", "retrieved_at": NOW,
                 "source": "first lawful source",
                 "value": {"market": "1X2",
                           "fair_probs": {"Home": 0.60}}}
        second = dict(first, source="second lawful source",
                      value={"market": "1X2",
                             "fair_probs": {"Home": 0.40}})
        summary = ref.attach_restored_context(
            events, {"live_odds_consensus": [first, second]},
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["source"], "first lawful source")
        self.assertEqual(row["value"]["fair_probs"]["Home"], 0.60)
        self.assertEqual(row["duplicate_records"], 1)
        self.assertEqual(row["duplicate_sources"],
                         ["second lawful source"])
        coverage = summary["coverage"]["live_odds_consensus"]
        self.assertEqual(coverage["duplicate_records"], 1)

    def test_list_event_identifier_refused_by_name(self):
        events = [event()]
        hostile = {"eventId": ["sr:match:12345678"],
                   "home": "Alpha FC", "away": "Beta United",
                   "retrieved_at": NOW, "source": "hostile source",
                   "value": {"note": "synthetic hostile"}}
        summary = ref.attach_restored_context(
            events, {"espn_fixture_discovery": [hostile]},
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("no lawful record", row["reason"])
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual(coverage["refused_records"], 1)
        self.assertIn("event identifier is not lawful text",
                      coverage["refused_reason"])

    def test_list_event_identifier_on_event_does_not_crash(self):
        events = [event(eventId=["sr:match:12345678"])]
        ref.attach_restored_context(
            events, record("espn_fixture_discovery"),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")

    def test_duplicate_source_copy_is_bounded(self):
        events = [event()]
        first = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                 "away": "Beta United", "retrieved_at": NOW,
                 "source": "first lawful source",
                 "value": {"note": "synthetic context"}}
        duplicates = [dict(first, source="x" * 5000)
                      for _ in range(149)]
        duplicates.append(dict(first, source=["y"] * 5000))
        summary = ref.attach_restored_context(
            events,
            {"live_odds_consensus": [first] + duplicates},
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["duplicate_records"], 150)
        self.assertLessEqual(len(row["duplicate_sources"]), 100)
        self.assertEqual(row["duplicate_sources_omitted"], 50)
        for source in row["duplicate_sources"]:
            self.assertIsInstance(source, str)
            self.assertLessEqual(len(source), 200)
        coverage = summary["coverage"]["live_odds_consensus"]
        self.assertEqual(coverage["duplicate_records"], 150)

    def test_first_source_huge_text_is_bounded_with_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("espn_fixture_discovery", source="x" * 100000),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["source"], "x" * 200)
        self.assertEqual(row["source_length"], 100000)
        self.assertTrue(row["source_truncated"])

    def test_first_source_huge_list_named_by_type_and_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("live_odds_consensus", source=["y"] * 100000,
                   value={"lean": "home"}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertIsInstance(row["source"], str)
        self.assertIn("list", row["source"])
        self.assertIn("100000", row["source"])
        self.assertLessEqual(len(row["source"]), 200)
        self.assertEqual(row["source_length"], 100000)
        contribution = events[0]["restored_decision_signal"][
            "contributions"][0]
        self.assertEqual(contribution["source"], row["source"])

    def test_first_source_non_text_named_on_problem_row(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("gemini_odds_gap_fill", source={"a": "b" * 5000},
                   value={"odds": 1.9}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "gemini_odds_gap_fill"]
        self.assertEqual(row["status"], "missing")
        self.assertIsInstance(row["source"], str)
        self.assertIn("dict", row["source"])
        self.assertLessEqual(len(row["source"]), 200)
        self.assertEqual(row["source_length"], 1)

    def test_first_source_lawful_and_exact_bound_unchanged(self):
        for source in ("synthetic lawful route", "z" * 200):
            events = [event()]
            ref.attach_restored_context(
                events,
                record("espn_fixture_discovery", source=source),
                retrieved_at=NOW)
            row = events[0]["restored_endpoint_context"][
                "espn_fixture_discovery"]
            self.assertEqual(row["source"], source)
            self.assertNotIn("source_length", row)
            self.assertNotIn("source_truncated", row)

    def test_retrieved_at_huge_text_is_bounded_with_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("espn_fixture_discovery",
                   retrieved_at="x" * 100000),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["retrieved_at"], "x" * 200)
        self.assertEqual(row["retrieved_at_length"], 100000)
        self.assertTrue(row["retrieved_at_truncated"])

    def test_retrieved_at_huge_list_named_by_type_and_length(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("espn_fixture_discovery",
                   retrieved_at=["y"] * 100000),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "present")
        self.assertIsInstance(row["retrieved_at"], str)
        self.assertIn("list", row["retrieved_at"])
        self.assertIn("100000", row["retrieved_at"])
        self.assertLessEqual(len(row["retrieved_at"]), 200)
        self.assertEqual(row["retrieved_at_length"], 100000)

    def test_retrieved_at_non_text_named_on_problem_row(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("gemini_odds_gap_fill",
                   retrieved_at={"a": "b" * 5000},
                   value={"odds": 1.9}),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "gemini_odds_gap_fill"]
        self.assertEqual(row["status"], "missing")
        self.assertIsInstance(row["retrieved_at"], str)
        self.assertIn("dict", row["retrieved_at"])
        self.assertLessEqual(len(row["retrieved_at"]), 200)
        self.assertEqual(row["retrieved_at_length"], 1)

    def test_caller_retrieved_at_huge_text_bounded_everywhere(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("live_odds_consensus",
                           value={"lean": "home"}),
            retrieved_at="x" * 100000)
        block = events[0]["restored_endpoint_context"]
        missing = block["espn_fixture_discovery"]
        self.assertEqual(missing["retrieved_at"], "x" * 200)
        self.assertEqual(missing["retrieved_at_length"], 100000)
        self.assertTrue(missing["retrieved_at_truncated"])
        for entry in out["consumption_ledger"]:
            self.assertEqual(entry["recorded_at"], "x" * 200)
            self.assertEqual(entry["recorded_at_length"], 100000)
            self.assertTrue(entry["recorded_at_truncated"])
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["recorded_at"], "x" * 200)
        self.assertEqual(signal["recorded_at_length"], 100000)
        self.assertTrue(signal["recorded_at_truncated"])
        self.assertEqual(out["retrieved_at"], "x" * 200)
        self.assertEqual(out["retrieved_at_length"], 100000)
        self.assertTrue(out["retrieved_at_truncated"])

    def test_retrieved_at_lawful_and_exact_bound_unchanged(self):
        for stamp in (NOW, "z" * 200):
            events = [event()]
            out = ref.attach_restored_context(
                events,
                record("espn_fixture_discovery",
                       retrieved_at=stamp),
                retrieved_at=stamp)
            row = events[0]["restored_endpoint_context"][
                "espn_fixture_discovery"]
            self.assertEqual(row["retrieved_at"], stamp)
            self.assertNotIn("retrieved_at_length", row)
            self.assertNotIn("retrieved_at_truncated", row)
            missing = events[0]["restored_endpoint_context"][
                "betfair_exchange"]
            self.assertEqual(missing["retrieved_at"], stamp)
            self.assertNotIn("retrieved_at_length", missing)
            self.assertEqual(out["retrieved_at"], stamp)
            self.assertNotIn("retrieved_at_length", out)
            for entry in out["consumption_ledger"]:
                self.assertEqual(entry["recorded_at"], stamp)
                self.assertNotIn("recorded_at_length", entry)
            signal = events[0]["restored_decision_signal"]
            self.assertEqual(signal["recorded_at"], stamp)
            self.assertNotIn("recorded_at_length", signal)

    def test_empty_identifier_never_matches(self):
        events = [event(eventId="")]
        summary = ref.attach_restored_context(
            events, record("espn_fixture_discovery", eventId=""),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual(coverage["refused_records"], 1)
        self.assertEqual(coverage["present"], 0)

    def test_refused_reason_not_repeated_per_missing_fixture(self):
        events = [event(), event(eventId="sr:match:2",
                                 home="Gamma FC", away="Delta FC")]
        lawful = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                  "away": "Beta United", "retrieved_at": NOW,
                  "source": "synthetic lawful route",
                  "value": {"note": "synthetic context"}}
        hostile = dict(lawful, eventId=["sr:match:2"])
        summary = ref.attach_restored_context(
            events, {"espn_fixture_discovery": [lawful, hostile]},
            retrieved_at=NOW)
        row = events[1]["restored_endpoint_context"][
            "espn_fixture_discovery"]
        self.assertEqual(row["status"], "missing")
        self.assertIn("identity mismatch", row["reason"])
        coverage = summary["coverage"]["espn_fixture_discovery"]
        self.assertEqual(coverage["refused_records"], 1)
        self.assertIn("not lawful text", coverage["refused_reason"])

    def test_duplicate_count_excludes_unknown_fixtures(self):
        events = [event()]
        first = {"eventId": "sr:match:12345678", "home": "Alpha FC",
                 "away": "Beta United", "retrieved_at": NOW,
                 "source": "first lawful source",
                 "value": {"note": "synthetic context"}}
        unknown = dict(first, eventId="sr:match:unknown",
                       source="unknown source")
        summary = ref.attach_restored_context(
            events,
            {"live_odds_consensus": [first, dict(first),
                                     unknown, dict(unknown),
                                     dict(unknown)]},
            retrieved_at=NOW)
        coverage = summary["coverage"]["live_odds_consensus"]
        self.assertEqual(coverage["duplicate_records"], 1)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["duplicate_records"], 1)

    def test_oversized_value_refused_not_echoed(self):
        for value in ({"note": "x" * 100000},
                      {"nested": [{"note": "y" * 5000}] * 20},
                      "z" * 100000):
            events = [event()]
            ref.attach_restored_context(
                events,
                record("live_odds_consensus", value=value),
                retrieved_at=NOW)
            row = events[0]["restored_endpoint_context"][
                "live_odds_consensus"]
            self.assertEqual(row["status"], "missing")
            self.assertIsNone(row["value"])
            self.assertIn("value exceeds", row["reason"])
            signal = events[0]["restored_decision_signal"]
            self.assertEqual(signal["contributions"], [])

    def test_lawful_value_unchanged(self):
        value = {"note": "synthetic context", "lean": "home",
                 "score": 0.5, "tags": ["a", "b"]}
        events = [event()]
        ref.attach_restored_context(
            events, record("live_odds_consensus", value=value),
            retrieved_at=NOW)
        row = events[0]["restored_endpoint_context"][
            "live_odds_consensus"]
        self.assertEqual(row["status"], "present")
        self.assertEqual(row["value"], value)


if __name__ == "__main__":
    unittest.main()
