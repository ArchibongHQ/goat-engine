#!/usr/bin/env python3
"""Consensus fence, 28 December 2026.

Perplexity and Gemini are audit only at weight zero and stamped
audit_only. The governing total weight cap stays 0.35. The flat
registry presence rule that made every decision group family a
decision maker at one flat weight is retired; each family carries
an explicit role, weight and audit flag.

Synthetic inputs only. No network call is made.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import decision_sources as ds
import oracle_copy_joining
import restored_endpoint_families as ref

NOW = "2026-12-21T05:30:00+00:00"
AUDIT_ONLY = ("perplexity_platform_predictions", "gemini_odds_gap_fill")
VOTING = ("betfair_exchange", "live_odds_consensus",
          "fixture_intel_panel", "google_ai_mode")


def context(family, value):
    return {family: {"status": "present", "value": value,
                     "source": "test source", "retrieved_at": NOW,
                     "lawful_route": "lawful route",
                     "terms_blocker": "exact route blocker"}}


def leg(outcome="Home", p_stats=0.55):
    return {"market": "1X2", "outcome": outcome, "specifier": "",
            "p_stats": p_stats, "p_fair": 0.52, "odds": 1.90,
            "p_push": 0.0, "final_p": 0.526, "ev": 0.045}


def event():
    return {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "league": "Synthetic League"}


def record(family, **kw):
    base = {"eventId": "sr:match:12345678", "home": "Alpha FC",
            "away": "Beta United", "retrieved_at": NOW,
            "source": "synthetic lawful route",
            "value": {"lean": "home"}}
    base.update(kw)
    return {family: [base]}


class TestAuditOnlyWeights(unittest.TestCase):
    def test_audit_only_families_weigh_zero_and_cap_stays_035(self):
        for family in AUDIT_ONLY:
            self.assertEqual(ds.FAMILY_WEIGHTS[family], 0.0, family)
            self.assertIn(family, ds.AUDIT_ONLY_FAMILIES)
        self.assertEqual(ds.TOTAL_WEIGHT_CAP, 0.35)
        self.assertLessEqual(
            sum(ds.FAMILY_WEIGHTS[name] for name in VOTING), 0.35)

    def test_votes_are_stamped_audit_only_at_weight_zero(self):
        for family in AUDIT_ONLY:
            votes = ds.votes_from_context(context(
                family, {"market": "1X2", "outcome": "Home",
                         "probability": 0.9}))
            self.assertTrue(votes, family)
            for vote in votes:
                self.assertEqual(vote["weight"], 0.0, family)
                self.assertIs(vote["audit_only"], True, family)

    def test_forged_nonzero_weight_for_audit_family_still_audit_only(self):
        votes = [{"family": family, "weight": 0.25, "market": "1X2",
                  "specifier": "", "outcome": "Home",
                  "probability": 0.99, "source": "forged"}
                 for family in AUDIT_ONLY]
        rows = [leg()]
        contributions = ds.apply_votes_to_legs(rows, votes)
        self.assertEqual(contributions, [])
        self.assertEqual(rows[0]["p_stats"], 0.55)
        stamp = rows[0]["decision_sources"]
        self.assertFalse(stamp["affects_selections"])
        self.assertEqual(stamp["contributions"], [])
        self.assertEqual(
            sorted(row["family"] for row in stamp["audit_only"]),
            sorted(AUDIT_ONLY))
        for row in stamp["audit_only"]:
            self.assertEqual(row["weight"], 0.0)
            self.assertIs(row["audit_only"], True)
            self.assertEqual(row["role"], "audit_only")

    def test_audit_only_votes_never_move_a_leg(self):
        votes = []
        votes += ds.votes_from_context(context(
            "perplexity_platform_predictions",
            {"market": "1X2", "outcome": "Home", "probability": 0.95}))
        votes += ds.votes_from_context(context(
            "gemini_odds_gap_fill",
            {"market": "1X2", "outcome": "Home",
             "odds_estimate_probability": 0.80}))
        self.assertTrue(votes)
        rows = [leg()]
        contributions = ds.apply_votes_to_legs(rows, votes)
        self.assertEqual(contributions, [])
        self.assertEqual(rows[0]["p_stats"], 0.55)
        self.assertEqual(rows[0]["final_p"], 0.526)
        self.assertEqual(rows[0]["ev"], 0.045)
        stamp = rows[0]["decision_sources"]
        self.assertFalse(stamp["affects_selections"])
        self.assertEqual(stamp["contributions"], [])
        self.assertEqual(
            sorted(row["family"] for row in stamp["audit_only"]),
            sorted(AUDIT_ONLY))
        for row in stamp["audit_only"]:
            self.assertEqual(row["weight"], 0.0)
            self.assertIs(row["audit_only"], True)
            self.assertEqual(row["role"], "audit_only")

    def test_audit_only_votes_never_move_a_candidate(self):
        votes = ds.votes_from_context(context(
            "gemini_odds_gap_fill",
            {"market": "1X2", "outcome": "Home",
             "odds_estimate_probability": 0.80}))
        candidates = [{"market": "1X2", "outcome": "Home",
                       "specifier": "", "raw_prob": 0.55,
                       "confidence": 55.0}]
        contributions = ds.apply_votes_to_candidates(candidates, votes)
        self.assertEqual(contributions, [])
        self.assertEqual(candidates[0]["raw_prob"], 0.55)
        self.assertEqual(candidates[0]["confidence"], 55.0)
        stamp = candidates[0]["decision_sources"]
        self.assertFalse(stamp["affects_selections"])
        self.assertEqual(stamp["contributions"], [])
        self.assertEqual(len(stamp["audit_only"]), 1)
        self.assertEqual(stamp["audit_only"][0]["weight"], 0.0)
        self.assertIs(stamp["audit_only"][0]["audit_only"], True)

    def test_mixed_votes_only_voting_families_move(self):
        votes = []
        votes += ds.votes_from_context(context(
            "betfair_exchange",
            {"market": "1X2", "outcome": "Home", "probability": 0.9}))
        votes += ds.votes_from_context(context(
            "perplexity_platform_predictions",
            {"market": "1X2", "outcome": "Home", "probability": 0.95}))
        rows = [leg(p_stats=0.50)]
        contributions = ds.apply_votes_to_legs(rows, votes)
        self.assertEqual([row["family"] for row in contributions],
                         ["betfair_exchange"])
        self.assertAlmostEqual(rows[0]["p_stats"], 0.50 + 0.12 * 0.40)
        self.assertLessEqual(
            sum(row["weight"] for row in contributions), 0.35 + 1e-9)
        stamp = rows[0]["decision_sources"]
        self.assertTrue(stamp["affects_selections"])
        self.assertEqual(len(stamp["audit_only"]), 1)
        self.assertEqual(
            stamp["audit_only"][0]["family"],
            "perplexity_platform_predictions")
        self.assertEqual(stamp["audit_only"][0]["weight"], 0.0)

    def test_copied_gemini_output_is_audit_only_not_a_vote(self):
        events = [{"eventId": "sr:match:1", "home": "Home",
                   "away": "Away"}]
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "gemini_odds_estimates.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"sr:match:1": {
                    "market": "1X2", "outcome": "Home",
                    "odds_estimate_probability": 0.9}}, handle)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, events, "2026-12-21T06:47:00+01:00")
        row = records["gemini_odds_gap_fill"][0]
        context_block = {"gemini_odds_gap_fill": {
            "status": "present", "source": row["source"],
            "value": row["value"]}}
        votes = ds.votes_from_context(context_block)
        self.assertTrue(votes)
        self.assertTrue(all(vote["weight"] == 0.0 for vote in votes))
        self.assertTrue(all(vote["audit_only"] is True for vote in votes))
        rows = [{"market": "1X2", "outcome": "Home", "specifier": "",
                 "p_stats": 0.5, "odds": 2.0}]
        self.assertEqual(ds.apply_votes_to_legs(rows, votes), [])
        self.assertEqual(rows[0]["p_stats"], 0.5)
        self.assertEqual(rows[0]["decision_sources"]["contributions"], [])
        self.assertEqual(
            rows[0]["decision_sources"]["audit_only"][0]["family"],
            "gemini_odds_gap_fill")


class TestRegistryFence(unittest.TestCase):
    def test_registry_roles_weights_and_audit_flags_are_explicit(self):
        for family in AUDIT_ONLY:
            spec = ref.REGISTRY[family]
            self.assertEqual(spec["role"], "audit_only", family)
            self.assertEqual(spec["weight"], 0.0, family)
            self.assertFalse(spec["affects_selections"], family)
            self.assertIs(spec["audit_only"], True, family)
        for family in VOTING:
            spec = ref.REGISTRY[family]
            self.assertEqual(spec["role"], "decision_maker", family)
            self.assertGreater(spec["weight"], 0.0, family)
            self.assertLessEqual(spec["weight"],
                                 ref.DECISION_SIGNAL_CAP, family)
            self.assertTrue(spec["affects_selections"], family)
            self.assertIs(spec["audit_only"], False, family)
        self.assertLessEqual(
            sum(ref.REGISTRY[name]["weight"] for name in VOTING), 0.35)
        self.assertEqual(ref.DECISION_SIGNAL_CAP, 0.35)

    def test_registry_audit_only_family_is_stamped_everywhere(self):
        events = [event()]
        out = ref.attach_restored_context(
            events, record("perplexity_platform_predictions"),
            retrieved_at=NOW)
        block = events[0]["restored_endpoint_context"][
            "perplexity_platform_predictions"]
        self.assertEqual(block["role"], "audit_only")
        self.assertEqual(block["weight"], 0.0)
        self.assertFalse(block["affects_selections"])
        self.assertIs(block["audit_only"], True)
        coverage = out["coverage"]["perplexity_platform_predictions"]
        ledger = [row for row in out["consumption_ledger"]
                  if row["family"] == "perplexity_platform_predictions"][0]
        for row in (coverage, ledger):
            self.assertEqual(row["role"], "audit_only")
            self.assertEqual(row["weight"], 0.0)
            self.assertFalse(row["affects_selections"])
            self.assertIs(row["audit_only"], True)

    def test_only_audit_only_present_affects_nothing(self):
        events = [event()]
        records = {}
        records.update(record("perplexity_platform_predictions"))
        records.update(record("gemini_odds_gap_fill"))
        ref.attach_restored_context(events, records, retrieved_at=NOW)
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(signal["contributions"], [])
        self.assertEqual(signal["score"], 0.0)
        self.assertFalse(signal["affects_selections"])
        self.assertEqual(
            sorted(row["family"] for row in signal["audit_only"]),
            sorted(AUDIT_ONLY))
        for row in signal["audit_only"]:
            self.assertEqual(row["weight"], 0.0)
            self.assertFalse(row["affects_selections"])
            self.assertEqual(row["role"], "audit_only")

    def test_decision_signal_counts_only_voting_families_under_035(self):
        events = [event()]
        records = {}
        for family in AUDIT_ONLY + VOTING:
            records.update(record(family))
        ref.attach_restored_context(events, records, retrieved_at=NOW)
        signal = events[0]["restored_decision_signal"]
        self.assertEqual(
            sorted(row["family"] for row in signal["contributions"]),
            sorted(VOTING))
        self.assertEqual(
            sorted(row["family"] for row in signal["audit_only"]),
            sorted(AUDIT_ONLY))
        self.assertTrue(signal["affects_selections"])
        self.assertLessEqual(signal["score"], 0.35 + 1e-9)
        self.assertEqual(signal["cap"], 0.35)
        self.assertAlmostEqual(
            signal["score"],
            round(sum(ref.REGISTRY[name]["weight"] for name in VOTING), 4))


if __name__ == "__main__":
    unittest.main()
