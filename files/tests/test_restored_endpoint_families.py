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
        # Lane 1235: attachment is not consumption. A context
        # record present and attached proves no decision use.
        self.assertEqual(entry["present"], 1)
        self.assertEqual(entry["attached"], 1)
        self.assertFalse(entry["consumed"])
        self.assertEqual(entry["consumed_count"], 0)
        self.assertFalse(entry["affected"])
        self.assertEqual(entry["affected_count"], 0)
        self.assertIn("attached only", entry["honest_gap"])

    def test_empty_votes_present_never_consumed(self):
        events = [event()]
        out = ref.attach_restored_context(
            events,
            record("perplexity_platform_predictions",
                   value={"votes": [], "count": 0}),
            retrieved_at=NOW)
        entry = [e for e in out["consumption_ledger"] if e[
            "family"] == "perplexity_platform_predictions"][0]
        self.assertEqual(entry["present"], 1)
        self.assertEqual(entry["attached"], 1)
        self.assertFalse(entry["consumed"])
        self.assertFalse(entry["affected"])
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["contributions"], [])
        self.assertFalse(signal["affects_selections"])
        self.assertEqual(signal["score"], 0.0)

    def test_real_lean_consumed_and_affected(self):
        events = [event()]
        out = ref.attach_restored_context(
            events,
            record("perplexity_platform_predictions",
                   value={"lean": "home"}),
            retrieved_at=NOW)
        entry = [e for e in out["consumption_ledger"] if e[
            "family"] == "perplexity_platform_predictions"][0]
        self.assertTrue(entry["consumed"])
        self.assertEqual(entry["consumed_count"], 1)
        self.assertTrue(entry["affected"])
        self.assertEqual(entry["affected_count"], 1)
        self.assertIsNone(entry["honest_gap"])

    def test_zero_score_consumed_not_affected(self):
        events = [event()]
        out = ref.attach_restored_context(
            events,
            record("google_ai_mode", value={"score": 0.0}),
            retrieved_at=NOW)
        entry = [e for e in out["consumption_ledger"]
                 if e["family"] == "google_ai_mode"][0]
        self.assertTrue(entry["consumed"])
        self.assertFalse(entry["affected"])
        signal = events[0]["restored_decision_signal"]
        self.assertFalse(signal["affects_selections"])

    def test_non_finite_score_never_consumed(self):
        # Lane 1250: NaN and infinities, numeric or string, in
        # score or lean_score must not clamp into a maximum lean.
        bad_values = (float("nan"), float("inf"), float("-inf"),
                      "nan", "inf", "-inf", "Infinity")
        for field in ("score", "lean_score"):
            for bad in bad_values:
                with self.subTest(field=field, bad=repr(bad)):
                    events = [event()]
                    out = ref.attach_restored_context(
                        events,
                        record("google_ai_mode",
                               value={field: bad}),
                        retrieved_at=NOW)
                    entry = [e for e in out["consumption_ledger"]
                             if e["family"] == "google_ai_mode"][0]
                    self.assertEqual(entry["present"], 1)
                    self.assertEqual(entry["attached"], 1)
                    self.assertFalse(entry["consumed"])
                    self.assertEqual(entry["consumed_count"], 0)
                    self.assertFalse(entry["affected"])
                    self.assertEqual(entry["affected_count"], 0)
                    self.assertIn("attached only",
                                  entry["honest_gap"])
                    signal = events[0]["restored_decision_signal"]
                    self.assertEqual(signal["contributions"], [])
                    self.assertFalse(signal["affects_selections"])
                    self.assertEqual(signal["score"], 0.0)

    def test_huge_integer_score_never_consumed(self):
        # Lane 1269: a huge integer overflows float conversion.
        # It must refuse like a non-finite value, never crash
        # and never clamp into a maximum lean.
        for field in ("score", "lean_score"):
            for bad in (10 ** 400, -(10 ** 400)):
                with self.subTest(field=field, bad=bad > 0):
                    events = [event()]
                    out = ref.attach_restored_context(
                        events,
                        record("google_ai_mode",
                               value={field: bad}),
                        retrieved_at=NOW)
                    entry = [e for e in out["consumption_ledger"]
                             if e["family"] == "google_ai_mode"][0]
                    self.assertEqual(entry["present"], 1)
                    self.assertEqual(entry["attached"], 1)
                    self.assertFalse(entry["consumed"])
                    self.assertEqual(entry["consumed_count"], 0)
                    self.assertFalse(entry["affected"])
                    self.assertEqual(entry["affected_count"], 0)
                    self.assertIn("attached only",
                                  entry["honest_gap"])
                    signal = events[0]["restored_decision_signal"]
                    self.assertEqual(signal["contributions"], [])
                    self.assertFalse(signal["affects_selections"])
                    self.assertEqual(signal["score"], 0.0)

    def test_valid_alternate_score_lands_invalid_named(self):
        # Lane 1291: score and lean_score are alternate
        # spellings of one decision input. A malformed one
        # must not erase a valid recorded magnitude, and the
        # invalid field is named on the contribution.
        cases = (
            ({"score": 10 ** 400, "lean_score": 0.5}, ["score"]),
            ({"score": 0.5, "lean_score": 10 ** 400},
             ["lean_score"]),
            ({"score": float("nan"), "lean_score": 0.5},
             ["score"]),
            ({"score": "junk", "lean_score": 0.5}, ["score"]),
            ({"score": True, "lean_score": 0.5}, ["score"]),
            ({"score": None, "lean_score": 0.5}, []),
        )
        for value, ignored in cases:
            with self.subTest(value=repr(value)):
                events = [event()]
                out = ref.attach_restored_context(
                    events,
                    record("google_ai_mode", value=value),
                    retrieved_at=NOW)
                entry = [e for e in out["consumption_ledger"]
                         if e["family"] == "google_ai_mode"][0]
                self.assertTrue(entry["consumed"])
                self.assertTrue(entry["affected"])
                signal = events[0]["restored_decision_signal"]
                self.assertEqual(len(signal["contributions"]), 1)
                contribution = signal["contributions"][0]
                self.assertEqual(contribution["raw_lean"], 0.5)
                if ignored:
                    self.assertEqual(
                        contribution["ignored_invalid_fields"],
                        ignored)
                else:
                    self.assertNotIn("ignored_invalid_fields",
                                     contribution)

    def test_both_valid_scores_keep_score_precedence(self):
        events = [event()]
        ref.attach_restored_context(
            events,
            record("google_ai_mode",
                   value={"score": 0.5, "lean_score": -0.5}),
            retrieved_at=NOW)
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(
            signal["contributions"][0]["raw_lean"], 0.5)
        self.assertNotIn("ignored_invalid_fields",
                         signal["contributions"][0])

    def test_invalid_numeric_blocks_invented_lean(self):
        # A malformed numeric field beside a lean word must
        # not fall through to an invented maximum lean.
        events = [event()]
        out = ref.attach_restored_context(
            events,
            record("google_ai_mode",
                   value={"score": 10 ** 400, "lean": "home"}),
            retrieved_at=NOW)
        entry = [e for e in out["consumption_ledger"]
                 if e["family"] == "google_ai_mode"][0]
        self.assertFalse(entry["consumed"])
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["contributions"], [])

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


if __name__ == "__main__":
    unittest.main()
