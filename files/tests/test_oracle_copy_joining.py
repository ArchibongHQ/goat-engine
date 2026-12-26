"""Copied Oracle code as is: hash proof and decision change proof.

The owner ordered his Oracle consensus, prediction, and language
model source code copied verbatim with joining work only around it.
These tests prove every copied file matches the hash manifest and
that a copied tool output record changes a leg decision through the
named decision weights.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import decision_sources
import oracle_copy_joining


class CopiedFilesHashTest(unittest.TestCase):
    def test_every_copied_file_matches_manifest(self):
        self.assertEqual(oracle_copy_joining.verify_copied_files(), [])

    def test_discarded_plumbing_stays_out(self):
        names = [name for group in
                 oracle_copy_joining.COPIED_FILES.values()
                 for name in group]
        self.assertNotIn("tools/fetch_apify_stats.py", names)
        self.assertFalse(any("openclaw" in name for name in names))
        self.assertFalse(any("openweather" in name.lower()
                             for name in names))


class CopiedOutputDecisionTest(unittest.TestCase):
    def test_gemini_odds_estimate_refused_audit_only(self):
        # Lane 1192 law: provenance audit only. A model odds estimate
        # refuses by name at the bridge and never votes, because odds
        # reach analysis through bookmaker prices only.
        events = [{"eventId": "sr:match:1", "home": "Home",
                   "away": "Away"}]
        refusals = []
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "gemini_odds_estimates.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"sr:match:1": {
                    "market": "1X2", "outcome": "Home",
                    "odds_estimate_probability": 0.9}}, handle)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, events, "2026-12-21T06:47:00+01:00",
                refusals=refusals)
        self.assertNotIn("gemini_odds_gap_fill", records)
        self.assertTrue(any("odds" in r for r in refusals), refusals)

    def test_outside_fixture_universe_is_dropped(self):
        events = [{"eventId": "sr:match:1", "home": "Home",
                   "away": "Away"}]
        with tempfile.TemporaryDirectory() as work:
            with open(os.path.join(work, "live_odds_consensus.json"),
                      "w", encoding="utf-8") as handle:
                json.dump({"sr:match:999": {
                    "market": "1X2",
                    "fair_probs": {"Home": 0.8}}}, handle)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, events, "2026-12-21T06:47:00+01:00")
        self.assertEqual(records, {})


EVENTS = [{"eventId": "sr:match:1", "home": "Alpha FC",
           "away": "Beta United"},
          {"eventId": "sr:match:2", "home": "Gamma",
           "away": "Delta"}]
RETRIEVED = "2026-12-26T01:29:00+01:00"


def write(work, name, payload):
    with open(os.path.join(work, name), "w",
              encoding="utf-8") as handle:
        if isinstance(payload, str):
            handle.write(payload)
        else:
            json.dump(payload, handle)


class LlmWriterBridgeTest(unittest.TestCase):
    def read(self, files, events=None):
        refusals = []
        with tempfile.TemporaryDirectory() as work:
            for name, payload in files.items():
                write(work, name, payload)
            records = oracle_copy_joining.records_from_copied_outputs(
                work, events or EVENTS, RETRIEVED,
                refusals=refusals)
        return records, refusals

    def test_perplexity_slug_cache_becomes_audit_record(self):
        records, refusals = self.read({
            "platform_predictions.json": {
                "alpha_fc|beta_united": [
                    {"platform": "Forebet", "pred1x2": "H",
                     "ou25Lean": "over", "bttsLean": "yes",
                     "dataFacts": ["fact"]},
                    {"platform": "PredictZ", "pred1x2": "D",
                     "ou25Lean": None, "bttsLean": "no",
                     "dataFacts": []}]}})
        self.assertEqual(refusals, [])
        rows = records["perplexity_platform_predictions"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["eventId"], "sr:match:1")
        value = rows[0]["value"]
        self.assertEqual(value["platform_count"], 2)
        self.assertEqual(value["pred1x2_counts"],
                         {"H": 1, "D": 1, "A": 0})
        for banned in ("lean", "score", "probability", "odds",
                       "xg_home"):
            self.assertNotIn(banned, value)
        context = {"perplexity_platform_predictions": {
            "status": "present", "source": rows[0]["source"],
            "value": value}}
        self.assertEqual(
            decision_sources.votes_from_context(context), [])

    def test_perplexity_refusals_named(self):
        cases = [
            ({"unknown_fc|beta_united": [
                {"platform": "Forebet", "pred1x2": "H"}]},
             "outside"),
            ({"alpha_fc|beta_united": [
                {"platform": "Forebet", "pred1x2": "H",
                 "odds": 2.1}]}, "odds"),
            ({"alpha_fc|beta_united": [
                {"platform": "Forebet", "pred1x2": "H",
                 "xg_home": 1.4}]}, "expected goals"),
            ({"alpha_fc|beta_united": [{"pred1x2": "H"}]},
             "malformed"),
            ({"alpha_fc|beta_united": "nope"}, "malformed"),
        ]
        for payload, needle in cases:
            records, refusals = self.read(
                {"platform_predictions.json": payload})
            self.assertNotIn(
                "perplexity_platform_predictions", records, payload)
            self.assertTrue(
                any(needle in r for r in refusals),
                (payload, refusals))

    def test_perplexity_stale_wrapper_refused(self):
        records, refusals = self.read({
            "platform_predictions.json": {
                "date": "2026-12-25",
                "predictions": {"alpha_fc|beta_united": [
                    {"platform": "Forebet", "pred1x2": "H"}]}}})
        self.assertNotIn("perplexity_platform_predictions", records)
        self.assertTrue(any("stale" in r for r in refusals),
                        refusals)

    def test_perplexity_ambiguous_slug_refused(self):
        events = EVENTS + [{"eventId": "sr:match:3",
                            "home": "Alpha FC",
                            "away": "Beta United"}]
        records, refusals = self.read({
            "platform_predictions.json": {
                "alpha_fc|beta_united": [
                    {"platform": "Forebet", "pred1x2": "H"}]}},
            events=events)
        self.assertNotIn("perplexity_platform_predictions", records)
        self.assertTrue(any("ambiguous" in r for r in refusals),
                        refusals)

    def test_gemini_context_record_audit_only(self):
        records, refusals = self.read({
            "gemini_odds_estimates.json": {
                "sr:match:1": {"sources": ["book a", "book b"],
                               "confidence": 0.8,
                               "briefing": "two sources agree"}}})
        self.assertEqual(refusals, [])
        rows = records["gemini_odds_gap_fill"]
        self.assertEqual(rows[0]["value"]["sources"],
                         ["book a", "book b"])
        context = {"gemini_odds_gap_fill": {
            "status": "present", "source": rows[0]["source"],
            "value": rows[0]["value"]}}
        self.assertEqual(
            decision_sources.votes_from_context(context), [])

    def test_gemini_refusals_named(self):
        cases = [
            ({"sr:match:999": {"sources": ["a"]}}, "outside"),
            ({"sr:match:1": {"home": 2.1, "draw": 3.2,
                             "away": 3.4}}, "odds"),
            ({"sr:match:1": {"xg_home": 1.2, "xg_away": 0.9}},
             "expected goals"),
            ({"sr:match:1": {"sources": ["a"],
                             "date": "2026-12-25"}}, "stale"),
            ({"sr:match:1": "nope"}, "malformed"),
            ({"sr:match:1": {}}, "malformed"),
        ]
        for payload, needle in cases:
            records, refusals = self.read(
                {"gemini_odds_estimates.json": payload})
            self.assertNotIn("gemini_odds_gap_fill", records,
                             payload)
            self.assertTrue(
                any(needle in r for r in refusals),
                (payload, refusals))

    def test_perplexity_unhashable_pick_refused_lawful_lands(self):
        # Lane 1205: a list or record pick crashed the counts
        # membership test and lost the whole restored block.
        for pick in (["H"], {"pick": "H"}):
            records, refusals = self.read({
                "platform_predictions.json": {
                    "alpha_fc|beta_united": [
                        {"platform": "Forebet", "pred1x2": pick}],
                    "gamma|delta": [
                        {"platform": "PredictZ", "pred1x2": "A"}]}})
            rows = records["perplexity_platform_predictions"]
            self.assertEqual([r["eventId"] for r in rows],
                             ["sr:match:2"], pick)
            self.assertTrue(
                any("malformed prediction row" in r
                    for r in refusals), (pick, refusals))

    def test_refusal_echo_bounded_with_full_length(self):
        # Lane 1205: long slug keys and identifiers echoed whole
        # into refusals that acquisition notes verbatim.
        long_slug = "x" * 5000
        records, refusals = self.read({
            "platform_predictions.json": {
                long_slug: [{"platform": "Forebet",
                             "pred1x2": "H"}]}})
        self.assertEqual(records, {})
        self.assertEqual(len(refusals), 1)
        self.assertLess(len(refusals[0]), 300)
        self.assertIn("5000", refusals[0])
        long_id = "y" * 5000
        records, refusals = self.read({
            "gemini_odds_estimates.json": {
                long_id: {"sources": ["a"]}}})
        self.assertEqual(records, {})
        self.assertEqual(len(refusals), 1)
        self.assertLess(len(refusals[0]), 300)
        self.assertIn("5000", refusals[0])

    def test_unreadable_and_zero_honest_missing(self):
        records, refusals = self.read(
            {"platform_predictions.json": "{not json",
             "gemini_odds_estimates.json": {}})
        self.assertEqual(records, {})
        self.assertTrue(any("unreadable" in r for r in refusals),
                        refusals)
        records, refusals = self.read({})
        self.assertEqual((records, refusals), ({}, []))


if __name__ == "__main__":
    unittest.main()
