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


class TestBetfairClaimHonesty(unittest.TestCase):
    # Lane 1152, 26 Dec 2026. Two written claims said football-data
    # Betfair Exchange columns were already wired into this family.
    # No code adds a betfair_exchange record: the columns exist only
    # on past played matches in parsed rows, with no Sportradar
    # event identifier and no upcoming fixture row. The claims must
    # stay honest until a real producer exists.
    def test_registry_names_missing_betfair_producer(self):
        route = ref.REGISTRY["betfair_exchange"]["lawful_route"]
        self.assertNotIn("already wired", route.lower())
        self.assertIn("no producer", route.lower())

    def test_decision_sources_docstring_names_missing_producer(self):
        import decision_sources as ds
        doc = ds.records_from_run_files.__doc__ or ""
        self.assertNotIn("reads exchange columns", doc)
        self.assertIn("Betfair", doc)
        self.assertIn("no producer", doc)

    def test_football_data_columns_yield_no_betfair_record(self):
        # Synthetic run folder: a football data file carrying
        # Betfair Exchange columns for a past match must not become
        # a present record for an upcoming fixture. Identity cannot
        # be proven, so the family stays missing.
        import json
        import tempfile
        import decision_sources as ds
        with tempfile.TemporaryDirectory() as work_dir:
            with open(os.path.join(work_dir, "football_data.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"blocks": {"sr:match:12345678": {
                    "BFEH": 2.0, "BFED": 3.4, "BFEA": 3.8,
                    "BFECH": 1.95, "BFECD": 3.5, "BFECA": 4.0}}},
                    handle)
            records = ds.records_from_run_files(
                work_dir, [event()], NOW)
        self.assertNotIn("betfair_exchange", records)


if __name__ == "__main__":
    unittest.main()
