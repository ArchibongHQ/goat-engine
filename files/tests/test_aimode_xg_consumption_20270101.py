#!/usr/bin/env python3
"""Google AI Mode expected goals must reach analysis, labelled.

Trace record XG-CONSUMPTION-TRACE-1036.md, 1 January 2027: one
usable AI Mode pair was written to a side file no reader opens,
counted consumed by the writer, and carried no provenance label,
so it would have entered as measured real at full weight. These
tests pin the smallest fix: stamp google_ai proxy provenance,
join into the analysis input filling missing sides only, stamp
consumed only after readback, and stamp reader consumed only
from a same-generation verdict carrying google_ai. The Auckland
shape is a synthetic fixture, never the stale generation reused
as fresh proof. Withheld replay after merge and deploy is the
merge owner test and is not claimed here.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_xg
import story_selector
import xg_provenance
from aimode_consumption_census import _xg_reader_consumed
from aimode_consumed_producer import derive_consumed


def cache_for(home="Auckland FC", away="Adelaide United FC",
              league="A-League"):
    """Accepted AI Mode cache for both sides, Auckland shape."""
    return {
        aimode_xg.cache_key(home, league): {"record": {
            "xgf": 1.41, "xga": 1.45, "n": 9,
            "competition": league, "season": "2026/27",
            "source_urls": ["https://footystats.org/clubs/auckland"]}},
        aimode_xg.cache_key(away, league): {"record": {
            "xgf": 1.79, "xga": 1.60, "n": 9,
            "competition": league, "season": "2026/27",
            "source_urls": ["https://footystats.org/clubs/adelaide"]}},
    }


def event(**extra):
    """One fixture with no structured expected goals."""
    row = {"eventId": "sr:match:1", "home": "Auckland FC",
           "away": "Adelaide United FC", "league": "A-League"}
    row.update(extra)
    return row


class AimodeXgConsumptionTest(unittest.TestCase):
    """The eight code tests from the trace specification."""

    def test_auckland_shape_end_to_end(self):
        """Owner apply, join and story features carry google_ai."""
        from aimode_enrichment_owner import _validate_apply
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(run_dir, "events.json"), "w") as h:
                json.dump([event(
                    kickoff_wat="2027-01-01T20:00:00")], h)
            entries = []
            evidence = {}
            for side, team in (("home", "Auckland FC"),
                               ("away", "Adelaide United FC")):
                query = "q " + side
                entries.append({
                    "eventId": "sr:match:1", "query": query,
                    "field": "xg", "side": side, "team": team,
                    "league": "A-League"})
                evidence[query] = json.dumps({
                    "team": team, "competition": "A-League",
                    "season": "2026/27", "matches_sample": 9,
                    "xg_for_per_match": 1.41 if side == "home" else 1.79,
                    "xg_against_per_match":
                        1.45 if side == "home" else 1.60,
                    "xg_for_total": 12.69 if side == "home" else 16.11,
                    "xg_against_total":
                        13.05 if side == "home" else 14.4,
                    "metric_kind": "measured_xg",
                    "xg_basis": "expected_goals",
                    "as_of": "2026-12-31",
                    "source_urls": [
                        "https://footystats.org/clubs/"
                        + team.lower().replace(" ", "-")]})
            pack = {"tiers": [{"tier": "xg", "entries": entries}]}
            accepted, joined, consumed, _unavailable = _validate_apply(
                run_dir, pack, evidence, "2027-01-01")
            self.assertEqual(len(accepted), 2)
            self.assertEqual(len(joined), 2)
            self.assertEqual(len(consumed), 2)
            with open(os.path.join(run_dir, "events.json")) as h:
                joined_event = json.load(h)[0]
            self.assertEqual(
                joined_event["xg"]["home"]["src"], "google_ai")
            self.assertTrue(
                joined_event["statscoverage"]["xg_present"])
            self.assertEqual(
                joined_event["oracle_xg"]["away"]["src"], "google_ai")
            feats = story_selector.build_features(joined_event)
            self.assertEqual(feats["xg_source"], "google_ai")
            self.assertEqual(feats["xg_kind"], "proxy")
            self.assertEqual(feats["xg_w_used"], 0.5)
            self.assertFalse(feats["xg_measured_pair"])
            self.assertTrue(feats["xg_low_confidence"])

    def test_provenance_never_upgrades(self):
        """Stamped pair never classifies real or above weight 0.5."""
        rows = [event()]
        aimode_xg.apply_to_events(rows, cache_for())
        for side in ("home", "away"):
            block = rows[0]["xg"][side]
            self.assertEqual(block["src"], "google_ai")
            self.assertEqual(block["kind"], "proxy")
            self.assertEqual(block["weight"], 0.5)
            self.assertIs(block["measured"], False)
            self.assertIs(block["low_confidence"], True)
            cls = xg_provenance.classify_xg(
                source=block.get("src"), kind=block.get("kind"))
            self.assertEqual(cls["kind"], "proxy")
            self.assertLessEqual(cls["weight"], 0.5)
            self.assertFalse(cls["measured"])
        feats = story_selector.build_features(rows[0])
        self.assertNotEqual(feats["xg_kind"], "real")
        self.assertLessEqual(feats["xg_w_used"], 0.5)

    def test_measured_side_wins(self):
        """Football-data pair keeps source and values unchanged."""
        measured = {
            "home": {"xgf": 1.2, "xga": 1.0, "n": 11,
                     "src": "football-data", "kind": "real"},
            "away": {"xgf": 1.3, "xga": 1.1, "n": 11,
                     "src": "football-data", "kind": "real"}}
        rows = [event(xg=json.loads(json.dumps(measured)))]
        aimode_xg.apply_to_events(rows, cache_for())
        self.assertEqual(rows[0]["xg"], measured)
        joined = [event(xg=json.loads(json.dumps(measured)))]
        counts = aimode_xg.join_applied_xg(joined, rows)
        self.assertEqual(counts["sides_filled"], 0)
        self.assertEqual(joined[0]["xg"], measured)

    def test_one_side_only_weaker_pair(self):
        """AI Mode fills missing side beside a measured side."""
        rows = [event(xg={"home": {
            "xgf": 1.2, "xga": 1.0, "n": 11,
            "src": "football-data", "kind": "real"}})]
        aimode_xg.apply_to_events(rows, cache_for())
        self.assertEqual(rows[0]["xg"]["home"]["src"], "football-data")
        self.assertEqual(rows[0]["xg"]["away"]["src"], "google_ai")
        feats = story_selector.build_features(rows[0])
        self.assertEqual(feats["xg_home_source"], "football-data")
        self.assertEqual(feats["xg_away_source"], "google_ai")
        self.assertEqual(feats["xg_kind"], "proxy")
        self.assertEqual(feats["xg_w_used"],
                         min(feats["xg_w_home"], feats["xg_w_away"]))
        self.assertFalse(feats["xg_measured_pair"])

    def test_consumed_needs_readback(self):
        """Consumed claim without joined side refuses by name."""
        tasks = [{"task_id": "t1", "event_id": "sr:match:1",
                  "field": "xg", "side": "home", "query": "q home"}]
        records = [{"field": "xg", "eventId": "sr:match:1",
                    "side": "home", "accepted": 1,
                    "joined_bucket": 1, "consumed": 1,
                    "still_missing": 0}]
        with self.assertRaises(ValueError) as caught:
            derive_consumed(tasks, {"q home": "verbatim"}, records,
                            joined_events=[event()])
        self.assertIn("readback", str(caught.exception))
        joined = [event(xg={"home": {
            "xgf": 1.41, "xga": 1.45, "src": "google_ai",
            "kind": "proxy", "weight": 0.5, "measured": False}})]
        derived = derive_consumed(
            tasks, {"q home": "verbatim"}, records,
            joined_events=joined)
        self.assertEqual(derived["consumed"], ["t1"])

    def test_consumed_readback_has_no_opt_out(self):
        """Missing joined input and census writer claim refuse."""
        tasks = [{"task_id": "t1", "event_id": "sr:match:1",
                  "field": "xg", "side": "home", "query": "q home"}]
        records = [{"field": "xg", "eventId": "sr:match:1",
                    "side": "home", "accepted": 1,
                    "joined_bucket": 1, "consumed": 1,
                    "still_missing": 0}]
        with self.assertRaises(ValueError):
            derive_consumed(tasks, {"q home": "verbatim"}, records)
        from aimode_consumption_census import build_aimode_consumption_census
        census = build_aimode_consumption_census(records=
            [{"field": "expected_goals", "team": "Auckland FC",
              "eventId": "sr:match:1", "denominator": 1,
              "queried": 1, "answered": 1, "accepted": 1,
              "joined_bucket": 1, "consumed": 1}],
            events=[event()], verdicts=[])
        row = [f for f in census["fields"]
               if f["field"] == "expected_goals"][0]
        self.assertEqual(row["consumed"], 0)
        census2 = build_aimode_consumption_census(records=
            [{"field": "expected_goals", "team": "Auckland FC",
              "eventId": "sr:match:1", "denominator": 1,
              "queried": 1, "answered": 1, "accepted": 1,
              "joined_bucket": 1, "consumed": 1,
              "consumed_verdict": 1, "consumed_arbiter": 1}],
            events=[event()], verdicts=[])
        row2 = [f for f in census2["fields"]
                if f["field"] == "expected_goals"][0]
        self.assertEqual(row2["consumed"], 0)
        self.assertEqual(row2["consumed_verdict"], 0)
        self.assertEqual(row2["consumed_arbiter"], 0)

    def test_join_normalises_forged_stamp_and_duplicates(self):
        """Forged kind and weight never ride into analysis."""
        applied = [event(xg={
            "home": {"xgf": 1.41, "xga": 1.45, "n": 9,
                     "src": "google_ai", "kind": "real",
                     "weight": 1.0, "measured": True,
                     "extra": "ride along", "source_urls": ["https://example.com/x"]},
            "away": {"xgf": 1.79, "xga": 1.60, "n": 9,
                     "src": "google_ai",
                     "source_urls": ["https://example.com/y"]}})]
        rows = [event()]
        aimode_xg.join_applied_xg(rows, applied)
        block = rows[0]["xg"]["home"]
        self.assertEqual(block["kind"], "proxy")
        self.assertEqual(block["weight"], 0.5)
        self.assertIs(block["measured"], False)
        self.assertNotIn("extra", block)
        with self.assertRaises(ValueError):
            aimode_xg.join_applied_xg([event()], applied + applied)

    def test_reader_stamp_needs_same_generation(self):
        """Other-generation google_ai verdict stamps nothing."""
        record = {"team": "Auckland FC", "generation_id": "gen1"}
        verdict = {"home": "Auckland FC",
                   "away": "Adelaide United FC",
                   "xg_kind": "proxy", "xg_source": "google_ai",
                   "xg_home_source": "google_ai",
                   "xg_away_source": "google_ai",
                   "xg_w_home": 0.5, "xg_w_away": 0.5,
                   "generation_id": "gen2"}
        self.assertFalse(
            _xg_reader_consumed(verdict, record, "expected_goals"))
        verdict["generation_id"] = "gen1"
        self.assertTrue(
            _xg_reader_consumed(verdict, record, "expected_goals"))

    def test_pending_stays_named_gap(self):
        """Pending side is a named gap at weight zero."""
        rows = [event()]
        census = aimode_xg.apply_to_events(rows, {})
        self.assertEqual(census["sides_filled"], 0)
        self.assertEqual(len(census["still_missing"]), 2)
        for gap in census["still_missing"]:
            self.assertIn("not publicly available", gap["reason"])
        feats = story_selector.build_features(rows[0])
        self.assertEqual(feats["xg_kind"], "none")
        self.assertEqual(feats["xg_w_used"], 0.0)
        self.assertFalse(feats["xg_present"])

    def test_count_reconciliation_by_name(self):
        """32 verdict, 29 oracle and 3 refusals reconcile."""
        refused = ["AFC Wimbledon v Peterborough United",
                   "Wigan Athletic v Bradford City FC",
                   "Colchester United v Rotherham United"]
        oracle = ["Fixture %02d" % i for i in range(29)]
        verdict = oracle + refused
        result = aimode_xg.reconcile_xg_counts(
            verdict, oracle, refused)
        self.assertEqual(result["verdict_football_data"], 32)
        self.assertEqual(result["oracle_applied"], 29)
        self.assertEqual(result["generic_word_refused"], refused)
        with self.assertRaises(ValueError):
            aimode_xg.reconcile_xg_counts(
                verdict, oracle, refused[:2])


if __name__ == "__main__":
    unittest.main()
