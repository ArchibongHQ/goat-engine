"""Deterministic fixture-bundle owner wiring tests, lane 6085.

Purpose: Peter 29 Dec 2026, the one-request-per-fixture fix must
apply in deterministic Python too. Proves dispatch bundles every
pending field of a fixture into one prompt, a verbatim bundle
reply splits through the existing owner ingest, and a no-agent
run names pending and blocks instead of fabricating answers.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aimode_enrichment_owner import build_dispatch, run_enrichment_owner


def pack():
    """One fixture, xg home plus referee injuries pending."""
    base = {"eventId": "sr:match:1", "home": "Team A",
            "away": "Team B", "league": "League",
            "kickoff_utc": "2026-12-29T19:30:00Z"}
    return {"tiers": [
        {"tier": "xg_all_fixtures", "entries": [
            dict(base, query="q xg a", field="xg", side="home",
                 team="Team A")]},
        {"tier": "referee_injuries_shared", "entries": [
            dict(base, query="q ref", field="referee")]}]}


class DeterministicBundleTest(unittest.TestCase):
    """Bundle dispatch, ingest and no-agent boundary behaviour."""

    def test_dispatch_one_bundle_per_fixture(self):
        """Two pending fields become one request, not two queries."""
        from aimode_owner_pipeline import tasks_from_tiers
        manifest = build_dispatch(tasks_from_tiers(pack()),
                                  "2026-12-29", "gen1", None)
        self.assertEqual(manifest["query_count"], 2)
        self.assertEqual(manifest["bundle_count"], 1)
        self.assertEqual(manifest["request_count"], 1)
        bundle = manifest["shards"][0]["bundles"][0]
        self.assertEqual(sorted(bundle["fields"]),
                         ["injuries", "xg"])
        self.assertIn("Team A vs Team B", bundle["prompt"])
        self.assertIn("2026/27", bundle["prompt"])
        for task_id in bundle["task_ids"]:
            self.assertIn(task_id, bundle["prompt"])

    def test_no_agent_names_pending_and_blocks(self):
        """Deterministic alone: dispatch named, gate blocks, no fake."""
        with tempfile.TemporaryDirectory() as run_dir:
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1", pack(), None,
                evidence={}, now=1000.0)
            self.assertEqual(result["exit_code"], 2)
            self.assertEqual(result["census"]["pending"], 2)
            self.assertEqual(result["census"]["consumed"], 0)
            self.assertEqual(result["census"]["answered"], 0)
            with open(os.path.join(
                    run_dir, "aimode_enrichment_dispatch.json")) as h:
                manifest = json.load(h)
            self.assertEqual(manifest["driver_mode"], "deterministic")
            self.assertEqual(manifest["request_count"], 1)
            self.assertEqual(
                manifest["agent_needed"]["status"],
                "unavailable_named")

    def test_bundle_reply_splits_and_ingests(self):
        """Recorded bundle reply reaches owner evidence per task."""
        from aimode_owner_pipeline import tasks_from_tiers
        tasks = tasks_from_tiers(pack())
        records = {}
        for task in tasks:
            if task["field"] == "xg":
                records[task["task_id"]] = {
                    "team": "Team A", "competition": "League",
                    "season": "2026/27", "matches_sample": 20,
                    "xg_for_per_match": 1.5,
                    "xg_against_per_match": 1.1,
                    "xg_for_total": 30.0, "xg_against_total": 22.0,
                    "xg_basis": "expected_goals",
                    "as_of": "2026-12-29",
                    "source_urls": ["https://footystats.org/x"]}
            else:
                records[task["task_id"]] = {
                    "status": "unavailable", "referee": None,
                    "referee_yellow_cards_per_match": None,
                    "home_unavailable": [], "away_unavailable": [],
                    "as_of": "2026-12-29", "source_urls": []}
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(
                    run_dir, "aimode_bundle_evidence.json"), "w") as h:
                json.dump({"bundles": {"sr:match:1": json.dumps(
                    {"event_id": "sr:match:1",
                     "records": records})}}, h)
            with open(os.path.join(run_dir, "events.json"), "w") as h:
                json.dump({"events": [{
                    "eventId": "sr:match:1", "home": "Team A",
                    "away": "Team B", "league": "League"}]}, h)
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1", pack(), None,
                evidence={}, now=1000.0)
            self.assertEqual(result["census"]["answered"], 2)
            self.assertEqual(result["census"]["pending"], 0)
            with open(os.path.join(
                    run_dir, "aimode_owner_evidence.json")) as h:
                evidence = json.load(h)
            self.assertEqual(sorted(evidence), ["q ref", "q xg a"])


if __name__ == "__main__":
    unittest.main()


class BundleAdapterTest(unittest.TestCase):
    """Leek bundle adapter fixes, lane 6087."""

    def test_rate_alias_and_conflict(self):
        """Alias fills canonical only when absent; conflict quarantines."""
        from aimode_fixture_bundle import normalise_record
        record, problems = normalise_record(
            "corners_for_against",
            {"corners_for_per_match": 5.0,
             "corners_against_per_match": 4.0, "basis": "measured",
             "source_urls": ["https://footystats.org/team/x"]})
        self.assertEqual(problems, [])
        self.assertEqual(record["for_per_match"], 5.0)
        _record, problems = normalise_record(
            "corners_for_against",
            {"corners_for_per_match": 5.0, "for_per_match": 6.0,
             "basis": "measured",
             "source_urls": ["https://footystats.org/team/x"]})
        self.assertIn("alias_conflict:for_per_match", problems)

    def test_basis_structural_and_bare_domain(self):
        """Basis read beside status; bare-domain measured quarantines."""
        from aimode_fixture_bundle import validate_split_detail
        items = [{"dedupe_key": "h", "field": "halves", "team": "A"},
                 {"dedupe_key": "s", "field": "home_away_splits",
                  "team": "A"}]
        records = {
            "h": {"basis": "unavailable", "source_urls": []},
            "s": {"basis": "measured", "home_goals_for_per_match": 1.0,
                  "source_urls": ["https://footystats.org",
                                  "https://footystats.org"]}}
        verdicts = validate_split_detail(records, items)
        self.assertEqual(verdicts["h"]["status"], "unavailable")
        self.assertEqual(verdicts["s"]["status"], "quarantined")
        self.assertIn("bare_domain_source_only",
                      verdicts["s"]["problems"])
        self.assertEqual(verdicts["s"]["record"]["source_urls"],
                         ["https://footystats.org"])

    def test_lineups_partial_and_referee_unknown(self):
        """Partial lineups accept numeric; null lists stay unknown."""
        from aimode_fixture_bundle import validate_split_detail
        items = [{"dedupe_key": "l", "field": "lineups_availability"},
                 {"dedupe_key": "r", "field": "injuries"}]
        records = {
            "l": {"status": "partial", "home_days_rest": 3,
                  "away_days_rest": 3,
                  "home_matches_last_14_days": 2,
                  "away_matches_last_14_days": 3,
                  "home_lineup_news": None, "away_lineup_news": None,
                  "source_urls": ["https://thenpl.co.uk"]},
            "r": {"status": "unavailable", "referee": None,
                  "home_unavailable": None, "away_unavailable": None,
                  "source_urls": ["https://besoccer.com",
                                  "https://besoccer.com"]}}
        verdicts = validate_split_detail(records, items)
        self.assertEqual(verdicts["l"]["status"], "accepted")
        self.assertIn("unavailable_subfield:home_lineup_news",
                      verdicts["l"]["problems"])
        self.assertEqual(verdicts["r"]["status"], "unavailable")
        self.assertIsNone(verdicts["r"]["record"]["home_unavailable"])
        self.assertEqual(verdicts["r"]["record"]["source_urls"],
                         ["https://besoccer.com"])


class BundleShapeCensusTest(unittest.TestCase):
    """Saved agent bundle shapes unwrap deterministically."""

    def test_wrapper_shapes(self):
        """Sample/source/data, null, nested splits, suffix team."""
        from aimode_fixture_bundle import (
            normalise_record, split_bundle, validate_split_detail)
        items = [
            {"dedupe_key": "xg|norwich city|championship|",
             "field": "xg", "team": "Norwich City",
             "league": "Championship", "as_of": "2026-12-29"},
            {"dedupe_key": "corners_for_against|norwich city|"
                           "championship|",
             "field": "corners_for_against", "team": "Norwich City",
             "league": "Championship", "as_of": "2026-12-29"},
            {"dedupe_key": "home_away_splits|burnley|championship|",
             "field": "home_away_splits", "team": "Burnley",
             "league": "Championship", "as_of": "2026-12-29"},
            {"dedupe_key": "referee_injuries|sr:match:1",
             "field": "referee_injuries", "home": "Norwich City",
             "away": "Charlton Athletic", "as_of": "2026-12-29"}]
        bundle = {"records": {
            "xg|norwich|championship": {
                "status": "measured", "team": "Norwich",
                "competition": "Championship", "season": "2026/27",
                "sample": 23, "basis": "23 matches through Dec",
                "as_of": "2026-12-29",
                "source": "https://footystats.org/clubs/norwich",
                "data": {"for_per_match": 1.48,
                         "against_per_match": 1.42,
                         "for_total": 34.0, "against_total": 32.6,
                         "xg_basis": "expected_goals"}},
            "corners_for_against|norwich|championship": None,
            "home_away_splits|burnley|championship": {
                "sample": 23, "basis": "measured",
                "source": "Statz https://www.statz.ai/teams/burnley",
                "data": {"home": "0-8-3 GF14 GA18",
                         "away": "2-3-7 GF17 GA27"}},
            "referee_injuries|event": {
                "basis": "measured", "source": "https://efl.com/referees",
                "data": {"referee": "James Bell",
                         "norwich_out": ["Josh Sargent:groin"],
                         "charlton_athletic_doubtful": [
                             "Miles Leaburn (doubtful - knee)"]}}}}
        matched, problems = split_bundle(bundle, items)
        self.assertEqual(problems, [])
        verdicts = validate_split_detail(matched, items)
        statuses = [verdicts[i["dedupe_key"]]["status"]
                    for i in items]
        self.assertEqual(statuses, ["accepted", "unavailable",
                                    "accepted", "accepted"])
        splits = verdicts[items[2]["dedupe_key"]]["record"]
        self.assertAlmostEqual(splits["home_goals_for_per_match"],
                               14 / 11, places=3)
        self.assertIn("_raw", splits)
