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
                    "as_of": "2026-12-28",
                    "source_urls": ["https://footystats.org/clubs/team-a"]}
            else:
                records[task["task_id"]] = {
                    "status": "unavailable", "season": "2026/27",
                    "referee": None,
                    "referee_yellow_cards_per_match": None,
                    "home_unavailable": None,
                    "away_unavailable": None,
                    "as_of": "2026-12-28", "source_urls": []}
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(
                    run_dir, "aimode_bundle_evidence_shard1.json"),
                    "w") as h:
                json.dump({"board_date": "2026-12-29",
                           "generation_id": "gen1",
                           "bundles": {"sr:match:1": json.dumps(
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
        dated = {"kickoff_wat": "2026-12-29 20:30",
                 "board_date": "2026-12-29"}
        items = [dict(dated, dedupe_key="h", field="halves",
                      team="Team A", league="League"),
                 dict(dated, dedupe_key="s",
                      field="home_away_splits",
                      team="Team A", league="League")]
        records = {
            "h": {"team": "Team A", "competition": "League",
                  "season": "2026/27", "basis": "unavailable",
                  "first_half_goals_for_per_match": None,
                  "first_half_goals_against_per_match": None,
                  "second_half_goals_for_per_match": None,
                  "second_half_goals_against_per_match": None,
                  "as_of": "2026-12-28", "source_urls": []},
            "s": {"team": "Team A", "competition": "League",
                  "season": "2026/27", "matches_sample": 20,
                  "basis": "measured", "home_goals_for_per_match": 1.0,
                  "as_of": "2026-12-28",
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
        dated = {"kickoff_wat": "2026-12-29 20:30",
                 "board_date": "2026-12-29"}
        items = [dict(dated, dedupe_key="l",
                      field="lineups_availability"),
                 dict(dated, dedupe_key="r", field="injuries")]
        records = {
            "l": {"status": "partial", "season": "2026/27",
                  "home_days_rest": 3,
                  "away_days_rest": 3,
                  "home_matches_last_14_days": 2,
                  "away_matches_last_14_days": 3,
                  "home_lineup_news": None, "away_lineup_news": None,
                  "as_of": "2026-12-28",
                  "source_urls": ["https://thenpl.co.uk/fixtures"]},
            "r": {"status": "unavailable", "season": "2026/27",
                  "referee": None,
                  "home_unavailable": None, "away_unavailable": None,
                  "as_of": "2026-12-28",
                  "source_urls": [
                      "https://besoccer.com/competition/league",
                      "https://besoccer.com/competition/league"]}}
        verdicts = validate_split_detail(records, items)
        self.assertEqual(verdicts["l"]["status"], "accepted")
        self.assertIn("unavailable_subfield:home_lineup_news",
                      verdicts["l"]["problems"])
        self.assertEqual(verdicts["r"]["status"], "unavailable")
        self.assertIsNone(verdicts["r"]["record"]["home_unavailable"])
        self.assertEqual(verdicts["r"]["record"]["source_urls"],
                         ["https://besoccer.com/competition/league"])


class BundleShapeCensusTest(unittest.TestCase):
    """Saved agent bundle shapes unwrap deterministically."""

    def test_wrapper_shapes(self):
        """Sample/source/data, null, nested splits, suffix team."""
        from aimode_fixture_bundle import (
            normalise_record, split_bundle, validate_split_detail)
        items = [
            {"dedupe_key": "xg|norwich city|championship|",
             "field": "xg", "team": "Norwich City",
             "league": "Championship", "as_of": "2026-12-29",
             "kickoff_wat": "2026-12-30 20:30"},
            {"dedupe_key": "corners_for_against|norwich city|"
                           "championship|",
             "field": "corners_for_against", "team": "Norwich City",
             "league": "Championship", "as_of": "2026-12-29",
             "kickoff_wat": "2026-12-30 20:30"},
            {"dedupe_key": "home_away_splits|burnley|championship|",
             "field": "home_away_splits", "team": "Burnley",
             "league": "Championship", "as_of": "2026-12-29",
             "kickoff_wat": "2026-12-30 20:30"},
            {"dedupe_key": "referee_injuries|sr:match:1",
             "field": "referee_injuries", "home": "Norwich City",
             "away": "Charlton Athletic", "as_of": "2026-12-29",
             "kickoff_wat": "2026-12-30 20:30"}]
        bundle = {"records": {
            "xg|norwich city|championship": {
                "status": "measured", "team": "Norwich City",
                "competition": "Championship", "season": "2026/27",
                "sample": 23, "basis": "23 matches through Dec",
                "as_of": "2026-12-29",
                "source": "https://footystats.org/clubs/norwich-city",
                "data": {"for_per_match": 1.48,
                         "against_per_match": 1.42,
                         "for_total": 34.0, "against_total": 32.6,
                         "xg_basis": "expected_goals"}},
            "corners_for_against|norwich city|championship": {
                "team": "Norwich City", "competition": "Championship",
                "season": "2026/27", "matches_sample": None,
                "basis": "unavailable", "for_per_match": None,
                "against_per_match": None, "as_of": "2026-12-29",
                "source_urls": []},
            "home_away_splits|burnley|championship": {
                "team": "Burnley", "competition": "Championship",
                "season": "2026/27",
                "sample": 23, "basis": "measured",
                "as_of": "2026-12-28",
                "source": "https://footystats.org/clubs/burnley",
                "data": {"home": "0-8-3 GF14 GA18",
                         "away": "2-3-7 GF17 GA27"}},
            "referee_injuries|event": {
                "basis": "measured", "season": "2026/27",
                "as_of": "2026-12-28",
                "source": "https://efl.com/referees/appointments",
                "data": {"referee": "James Bell",
                         "norwich_city_out": ["Josh Sargent:groin"],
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


class SecurityBlockerTest(unittest.TestCase):
    """Fresh security review blockers 1 to 5, failing first."""

    def test_no_identity_basis_invention(self):
        """Missing team, season, xg_basis quarantines, never filled."""
        from aimode_fixture_bundle import validate_split_detail
        items = [{"dedupe_key": "x", "field": "xg", "team": "Hull City",
                  "league": "Championship", "as_of": "2026-12-29"}]
        records = {"x": {"competition": "Championship",
                         "matches_sample": 23,
                         "xg_for_per_match": 1.4,
                         "xg_against_per_match": 1.2,
                         "as_of": "2026-12-29",
                         "source_urls": ["https://example.com/anything"]}}
        verdict = validate_split_detail(records, items)["x"]
        self.assertEqual(verdict["status"], "quarantined")
        self.assertNotEqual(verdict["record"].get("team"), "Hull City")
        self.assertNotEqual(verdict["record"].get("season"), "2026/27")
        self.assertNotEqual(verdict["record"].get("xg_basis"),
                            "expected_goals")
        # Long basis text with no measured status is not upgraded.
        items2 = [{"dedupe_key": "c", "field": "corners_for_against",
                   "team": "Hull City", "league": "Championship"}]
        records2 = {"c": {"team": "Hull City",
                          "competition": "Championship",
                          "season": "2026/27", "matches_sample": 23,
                          "basis": "23 matches through December",
                          "for_per_match": 5.0, "against_per_match": 4.0,
                          "as_of": "2026-12-29",
                          "source_urls": [
                              "https://footystats.org/clubs/hull-city"]}}
        verdict2 = validate_split_detail(records2, items2)["c"]
        self.assertEqual(verdict2["status"], "quarantined")
        self.assertNotEqual(verdict2["record"].get("basis"), "measured")

    def test_structural_empty_measured_quarantines(self):
        """Empty halves and null injuries from any source quarantine."""
        from aimode_fixture_bundle import validate_split_detail
        items = [{"dedupe_key": "h", "field": "halves",
                  "team": "Hull City", "league": "Championship"},
                 {"dedupe_key": "r", "field": "injuries",
                  "home": "Hull City", "away": "Leeds United"}]
        records = {
            "h": {"team": "Hull City", "competition": "Championship",
                  "season": "2026/27", "matches_sample": 23,
                  "basis": "measured",
                  "source_urls": ["https://evil.example/x"]},
            "r": {"status": "measured", "season": "2026/27",
                  "referee": None, "home_unavailable": None,
                  "away_unavailable": None,
                  "source_urls": ["https://evil.example/x"]}}
        verdicts = validate_split_detail(records, items)
        self.assertEqual(verdicts["h"]["status"], "quarantined")
        self.assertEqual(verdicts["r"]["status"], "quarantined")

    def test_structural_impossible_figures_quarantine(self):
        """Impossible counts, rates, goals and dates quarantine.

        Fresh re-review residual: each shape below was accepted
        on head a592d75f with stated identity, season, sample
        and an allowlisted team-page source. Figures are never
        clamped or repaired; the task is re-asked.
        """
        from aimode_fixture_bundle import validate_split_detail
        base = {"team": "Hull City", "competition": "Championship",
                "season": "2026/27", "basis": "measured",
                "as_of": "2026-12-28",
                "source_urls": [
                    "https://footystats.org/clubs/hull-city-fc"]}
        cases = [
            ("clean_sheets", dict(base, matches_sample=1,
                                  clean_sheets=999,
                                  clean_sheet_rate=99)),
            ("btts_rate", dict(base, matches_sample=23,
                               btts_count=999, btts_rate=99)),
            ("home_away_splits", dict(
                base, matches_sample=23,
                home_goals_for_per_match=-5,
                home_goals_against_per_match=99,
                away_goals_for_per_match=99,
                away_goals_against_per_match=-1)),
            ("halves", dict(
                base, matches_sample=23,
                first_half_goals_for_per_match=-2,
                first_half_goals_against_per_match=50,
                second_half_goals_for_per_match=50,
                second_half_goals_against_per_match=-2)),
            ("recent_results", dict(
                base, matches_sample=999, matches=[{
                    "date": "2020-01-01", "opponent": "Leeds United",
                    "venue": "H", "goals_for": 99,
                    "goals_against": 0}])),
            # Rate inside 0 to 1 but incoherent with count/sample.
            ("clean_sheets", dict(base, matches_sample=23,
                                  clean_sheets=1,
                                  clean_sheet_rate=0.99)),
            # Recent match after kickoff, and negative goals.
            ("recent_results", dict(
                base, matches_sample=1, matches=[{
                    "date": "2027-01-05", "opponent": "Leeds United",
                    "venue": "H", "goals_for": -1,
                    "goals_against": 0}])),
        ]
        for field, record in cases:
            item = {"dedupe_key": "k", "field": field,
                    "team": "Hull City", "league": "Championship",
                    "kickoff_wat": "2026-12-29 20:45",
                    "as_of": "2026-12-29"}
            verdict = validate_split_detail({"k": record}, [item])["k"]
            self.assertEqual(verdict["status"], "quarantined",
                             (field, record, verdict))
            self.assertTrue(verdict["problems"], (field, verdict))
        # Coherent figures still accept, rounding included.
        good = [
            ("clean_sheets", dict(base, matches_sample=23,
                                  clean_sheets=7,
                                  clean_sheet_rate=0.3)),
            ("btts_rate", dict(base, matches_sample=23,
                               btts_count=12, btts_rate=0.52)),
            ("home_away_splits", dict(
                base, matches_sample=23,
                home_goals_for_per_match=1.27,
                home_goals_against_per_match=1.64,
                away_goals_for_per_match=0.92,
                away_goals_against_per_match=1.75)),
            ("halves", dict(
                base, matches_sample=23,
                first_half_goals_for_per_match=0.48,
                first_half_goals_against_per_match=0.83,
                second_half_goals_for_per_match=0.61,
                second_half_goals_against_per_match=0.91)),
            ("recent_results", dict(
                base, matches_sample=2, matches=[
                    {"date": "2026-12-26", "opponent": "Leeds United",
                     "venue": "H", "goals_for": 2, "goals_against": 1},
                    {"date": "2026-12-20", "opponent": "Derby County",
                     "venue": "A", "goals_for": 0,
                     "goals_against": 0}])),
        ]
        for field, record in good:
            item = {"dedupe_key": "k", "field": field,
                    "team": "Hull City", "league": "Championship",
                    "kickoff_wat": "2026-12-29 20:45",
                    "as_of": "2026-12-29"}
            verdict = validate_split_detail({"k": record}, [item])["k"]
            self.assertEqual(verdict["status"], "accepted",
                             (field, record, verdict))

    def test_recent_results_coherence_quarantines(self):
        """Previous season, W+D+L over sample, aggregate goals.

        Fresh re-review residual on head 6db37dc4: each shape
        below was accepted with stated identity, season, sample
        and an allowlisted team-page source. Quarantine and
        re-ask, never clamp or repair.
        """
        from aimode_fixture_bundle import validate_split_detail
        base = {"team": "Hull City", "competition": "Championship",
                "season": "2026/27", "basis": "measured",
                "as_of": "2026-12-28",
                "source_urls": [
                    "https://footystats.org/clubs/hull-city-fc"]}
        listed = [
            {"date": "2026-12-26", "opponent": "Leeds United",
             "venue": "H", "goals_for": 2, "goals_against": 1},
            {"date": "2026-12-20", "opponent": "Derby County",
             "venue": "A", "goals_for": 0, "goals_against": 0}]
        cases = [
            # Previous-season match inside the old window.
            dict(base, matches_sample=2, matches=[
                dict(listed[0], date="2026-02-01"), listed[1]]),
            # Six results stated on a two-match sample.
            dict(base, matches_sample=2, matches=listed,
                 wins=2, draws=2, losses=2),
            # Same overflow through the short alias keys.
            dict(base, matches_sample=2, matches=listed,
                 W=2, D=2, L=2),
            # Impossible aggregate goals beside coherent matches.
            dict(base, matches_sample=2, matches=listed,
                 goals_for=999, goals_against=-5),
            # Aggregate goals above sample times one-match bound.
            dict(base, matches_sample=2, matches=listed,
                 goals_for=41, goals_against=3),
        ]
        item = {"dedupe_key": "k", "field": "recent_results",
                "team": "Hull City", "league": "Championship",
                "kickoff_wat": "2026-12-29 20:45",
                "as_of": "2026-12-29"}
        for record in cases:
            verdict = validate_split_detail({"k": record}, [item])["k"]
            self.assertEqual(verdict["status"], "quarantined",
                             (record, verdict))
            self.assertTrue(verdict["problems"], verdict)
        # Coherent recent form still accepts.
        good = dict(base, matches_sample=10, matches=listed,
                    wins=4, draws=3, losses=3,
                    goals_for=15, goals_against=11)
        verdict = validate_split_detail({"k": good}, [item])["k"]
        self.assertEqual(verdict["status"], "accepted",
                         (good, verdict))

    def test_contradictory_unavailable_quarantines(self):
        """Wrong team or figures beside unavailable never terminal."""
        from aimode_fixture_bundle import validate_split_detail
        items = [{"dedupe_key": "x", "field": "xg", "team": "Hull City",
                  "league": "Championship", "as_of": "2026-12-29"}]
        records = {"x": {"team": "Leeds United",
                         "competition": "Championship",
                         "season": "2026/27", "matches_sample": 23,
                         "xg_for_per_match": 1.4,
                         "xg_against_per_match": 1.2,
                         "xg_basis": "unavailable",
                         "basis": "unavailable",
                         "as_of": "2026-12-29", "source_urls": []}}
        verdict = validate_split_detail(records, items)["x"]
        self.assertEqual(verdict["status"], "quarantined")

    def test_split_binds_event_and_full_team(self):
        """Wrong event and prefix team token match nothing."""
        from aimode_fixture_bundle import split_bundle
        items = [{"dedupe_key": "xg|hull city|championship|",
                  "field": "xg", "team": "Hull City",
                  "event_id": "sr:match:1"}]
        bundle = {"event_id": "sr:match:999", "records": {
            "xg|hu|championship": {"team": "Hull City"}}}
        matched, problems = split_bundle(bundle, items)
        self.assertEqual(matched, {})
        self.assertTrue(any("event_id_mismatch" in p
                            for p in problems))
        bundle2 = {"event_id": "sr:match:1", "records": {
            "xg|hu|championship": {"team": "Hull City"}}}
        matched2, _problems2 = split_bundle(bundle2, items)
        self.assertEqual(matched2, {})

    def test_duplicate_record_quarantines_task(self):
        """Exact plus alias duplicate removes the task record."""
        from aimode_fixture_bundle import split_bundle
        items = [{"dedupe_key": "xg|hull city|championship|",
                  "field": "xg", "team": "Hull City",
                  "event_id": "sr:match:1"}]
        bundle = {"event_id": "sr:match:1", "records": {
            "xg|hull city|championship|": {"team": "Hull City"},
            "xg|hull city fc|championship": {"team": "Hull City FC"}}}
        matched, problems = split_bundle(bundle, items)
        self.assertEqual(matched, {})
        self.assertTrue(any("duplicate" in p for p in problems))

    def test_owner_unavailable_needs_validator_verdict(self):
        """Shard unavailable-shaped wrong-team answer stays pending."""
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(run_dir, "events.json"), "w") as h:
                json.dump({"events": [{
                    "eventId": "sr:match:1", "home": "Team A",
                    "away": "Team B", "league": "League"}]}, h)
            evidence = {
                "q xg a": json.dumps({
                    "team": "Wrong Team", "competition": "League",
                    "season": "2026/27", "matches_sample": 20,
                    "xg_for_per_match": 1.5,
                    "xg_against_per_match": 1.1,
                    "xg_basis": "unavailable", "basis": "unavailable",
                    "as_of": "2026-12-29", "source_urls": []}),
                "q ref": json.dumps({
                    "status": "unavailable", "referee": "Named Ref",
                    "home_unavailable": [], "away_unavailable": [],
                    "as_of": "2026-12-29", "source_urls": []})}
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1", pack(), None,
                evidence=evidence, now=1000.0)
            self.assertEqual(result["census"]["unavailable"], 0)
            self.assertEqual(result["census"]["consumed"], 0)
            self.assertEqual(result["exit_code"], 2)
            with open(os.path.join(
                    run_dir, "aimode_owner_job.json")) as h:
                job = json.load(h)
            states = [t["state"] for t in job["tasks"]]
            self.assertNotIn("unavailable_named", states)
            self.assertNotIn("consumed", states)

    def test_bundle_evidence_per_shard_bound_identity(self):
        """Stale generation shard file refused and named in census."""
        from aimode_owner_pipeline import tasks_from_tiers
        tasks = tasks_from_tiers(pack())
        records = {t["task_id"]: {"status": "unavailable"}
                   for t in tasks}
        with tempfile.TemporaryDirectory() as run_dir:
            with open(os.path.join(
                    run_dir, "aimode_bundle_evidence_shard1.json"),
                    "w") as h:
                json.dump({"board_date": "2026-12-28",
                           "generation_id": "oldgen",
                           "bundles": {"sr:match:1": json.dumps(
                               {"event_id": "sr:match:1",
                                "records": records})}}, h)
            result = run_enrichment_owner(
                run_dir, "2026-12-29", "gen1", pack(), None,
                evidence={}, now=1000.0)
            self.assertEqual(result["census"]["pending"], 2)
            problems = result["census"].get("bundle_problems") or []
            self.assertTrue(any("identity_mismatch" in p
                                for p in problems))
        manifest = build_dispatch(tasks, "2026-12-29", "gen1", None,
                                  shard_count=2)
        files = [s["evidence_file"] for s in manifest["shards"]]
        self.assertEqual(len(set(files)), len(files))
        self.assertNotIn("aimode_bundle_evidence.json", files)


class PromptValidatorDriftTest(unittest.TestCase):
    """Prompt shape and validator must not drift, lane 6085 fix.

    Packet verification on head 7a5fb020: clean_sheets and
    btts_rate shared the splits shape, which never asks for
    clean_sheet_rate or btts_count, so a faithful reply was
    guaranteed to quarantine. The prompt source rule said
    preferring eight domains with no https, team-path or only
    rule, and omitted fbref and understat. The prompt never
    stated the as_of value, and structural and event fields
    had no as_of-before-kickoff fence.
    """

    FIXTURE = {"event_id": "sr:match:1", "home": "Hull City",
               "away": "Leeds United", "league": "Championship",
               "kickoff_wat": "2026-12-29 20:30",
               "board_date": "2026-12-29"}

    def _item(self, field, team="Hull City"):
        return {"dedupe_key": "k", "field": field, "team": team,
                "league": "Championship", "home": "Hull City",
                "away": "Leeds United",
                "kickoff_wat": "2026-12-29 20:30",
                "as_of": "2026-12-29"}

    def test_clean_and_btts_own_schemas_faithful_accept(self):
        """Own schemas ask count plus rate; faithful reply accepts."""
        from aimode_fixture_bundle import SCHEMAS, validate_split_detail
        self.assertIn("clean_sheets", SCHEMAS["clean_sheets"])
        self.assertIn("clean_sheet_rate", SCHEMAS["clean_sheets"])
        self.assertIn("btts_count", SCHEMAS["btts_rate"])
        self.assertIn("btts_rate", SCHEMAS["btts_rate"])
        self.assertIn("as_of", SCHEMAS["recent_results"])
        self.assertIn("season", SCHEMAS["recent_results"])
        base = {"team": "Hull City", "competition": "Championship",
                "season": "2026/27", "matches_sample": 23,
                "basis": "measured", "as_of": "2026-12-28",
                "source_urls": [
                    "https://footystats.org/clubs/hull-city-fc"]}
        cases = [
            ("clean_sheets", dict(base, clean_sheets=7,
                                  clean_sheet_rate=0.3)),
            ("btts_rate", dict(base, btts_count=12, btts_rate=0.52)),
            ("recent_results", dict(base, matches_sample=2, matches=[
                {"date": "2026-12-26", "opponent": "Leeds United",
                 "venue": "H", "goals_for": 2, "goals_against": 1},
                {"date": "2026-12-20", "opponent": "Derby County",
                 "venue": "A", "goals_for": 0, "goals_against": 0}])),
        ]
        for field, record in cases:
            verdict = validate_split_detail(
                {"k": record}, [self._item(field)])["k"]
            self.assertEqual(verdict["status"], "accepted",
                             (field, verdict))

    def test_prompt_source_rule_split_and_cutoff(self):
        """Full allowlist for team fields, https page for events."""
        from aimode_fixture_bundle import build_bundle_prompt
        from aimode_validation import ALLOWED_SOURCE_DOMAINS
        items = [dict(self._item("xg"), dedupe_key="xg|hull"),
                 dict(self._item("clean_sheets"),
                      dedupe_key="clean_sheets|hull"),
                 dict(self._item("injuries", team=None),
                      dedupe_key="referee_injuries|sr:match:1")]
        prompt = build_bundle_prompt(self.FIXTURE, items)
        for domain in ALLOWED_SOURCE_DOMAINS:
            self.assertIn(domain, prompt)
        self.assertIn("fbref.com", prompt)
        self.assertIn("understat.com", prompt)
        self.assertIn("only https", prompt)
        self.assertIn("path must name that exact team", prompt)
        self.assertIn("bare domain", prompt)
        self.assertIn("any https page", prompt)
        self.assertNotIn("preferring", prompt)
        # Cutoff: day before kickoff, exclude this fixture.
        self.assertIn('"as_of": "2026-12-28"', prompt)
        self.assertIn("exclude this fixture", prompt)
        self.assertIn("before kickoff", prompt)
        self.assertIn("clean_sheet_rate", prompt)

    def test_as_of_fence_structural_and_event(self):
        """Missing, kickoff-day and after-kickoff as_of quarantine."""
        from aimode_fixture_bundle import validate_split_detail
        halves = {"team": "Hull City", "competition": "Championship",
                  "season": "2026/27", "matches_sample": 23,
                  "basis": "measured",
                  "first_half_goals_for_per_match": 0.48,
                  "first_half_goals_against_per_match": 0.83,
                  "second_half_goals_for_per_match": 0.61,
                  "second_half_goals_against_per_match": 0.91,
                  "source_urls": [
                      "https://footystats.org/clubs/hull-city-fc"]}
        injuries = {"status": "measured", "season": "2026/27",
                    "referee": "Example Referee",
                    "referee_yellow_cards_per_match": 4.1,
                    "home_unavailable": [], "away_unavailable": [],
                    "source_urls": [
                        "https://www.bbc.co.uk/sport/football/123"]}
        lineups = {"status": "measured", "season": "2026/27",
                   "home_days_rest": 3, "away_days_rest": 4,
                   "home_matches_last_14_days": 2,
                   "away_matches_last_14_days": 2,
                   "home_lineup_news": "News text here",
                   "away_lineup_news": "Other news text",
                   "source_urls": [
                       "https://www.bbc.co.uk/sport/football/123"]}
        for field, record in (("halves", halves),
                              ("injuries", injuries),
                              ("lineups_availability", lineups)):
            for as_of in (None, "2026-12-29", "2026-12-30",
                          "not-a-date"):
                bad = dict(record)
                if as_of is None:
                    bad.pop("as_of", None)
                else:
                    bad["as_of"] = as_of
                verdict = validate_split_detail(
                    {"k": bad}, [self._item(field)])["k"]
                self.assertEqual(verdict["status"], "quarantined",
                                 (field, as_of, verdict))
                self.assertTrue(any("as_of" in p for p in
                                    verdict["problems"]),
                                (field, as_of, verdict))
            good = dict(record, as_of="2026-12-28")
            verdict = validate_split_detail(
                {"k": good}, [self._item(field)])["k"]
            self.assertEqual(verdict["status"], "accepted",
                             (field, verdict))

    def test_as_of_lower_bound_strict_fail_closed(self):
        """Stale, pre-season, junk and dateless items quarantine.

        Fresh re-review residual on head ee70cf21: a measured
        clean-sheets record with as_of 2020-01-01 labelled
        2026/27 accepted, 2026-12-28junk accepted by slicing,
        and with no kickoff or board date a 2027 as_of
        accepted. The fence needs a season lower bound, the
        rate-field staleness bar, strict full-date parsing and
        fail-closed kickoff and board dates.
        """
        from aimode_fixture_bundle import validate_split_detail
        record = {"team": "Hull City",
                  "competition": "Championship",
                  "season": "2026/27", "matches_sample": 23,
                  "basis": "measured", "clean_sheets": 7,
                  "clean_sheet_rate": 0.3,
                  "source_urls": [
                      "https://footystats.org/clubs/hull-city-fc"]}
        item = self._item("clean_sheets")
        # Pre-season and stale beyond the 14-day rate bar.
        for as_of, problem in (
                ("2020-01-01", "as_of_before_season_window"),
                ("2026-06-30", "as_of_before_season_window"),
                ("2026-12-14", "as_of_stale")):
            verdict = validate_split_detail(
                {"k": dict(record, as_of=as_of)}, [item])["k"]
            self.assertEqual(verdict["status"], "quarantined",
                             (as_of, verdict))
            self.assertIn(problem, verdict["problems"],
                          (as_of, verdict))
        # Exactly 14 days before kickoff is inside the bar.
        verdict = validate_split_detail(
            {"k": dict(record, as_of="2026-12-15")}, [item])["k"]
        self.assertEqual(verdict["status"], "accepted", verdict)
        # Strict full date only: no slicing junk or timestamps.
        for as_of in ("2026-12-28junk", "2026-12-28T00:00:00",
                      "2026-12-28 00:00", "28-12-2026", 20261228):
            verdict = validate_split_detail(
                {"k": dict(record, as_of=as_of)}, [item])["k"]
            self.assertEqual(verdict["status"], "quarantined",
                             (as_of, verdict))
            self.assertIn("as_of_invalid", verdict["problems"],
                          (as_of, verdict))
        # Fail closed when kickoff or board date is missing or
        # unparseable: freshness cannot be judged by omission.
        good = dict(record, as_of="2026-12-28")
        for changes, problem in (
                ({"kickoff_wat": None}, "kickoff_missing"),
                ({"kickoff_wat": "kickoff not stated in pack"},
                 "kickoff_invalid"),
                ({"kickoff_wat": "2026-12-29junk"},
                 "kickoff_invalid"),
                ({"as_of": None}, "board_date_missing"),
                ({"as_of": "2026-12-29junk"},
                 "board_date_invalid")):
            bad_item = dict(item, **changes)
            verdict = validate_split_detail(
                {"k": good}, [bad_item])["k"]
            self.assertEqual(verdict["status"], "quarantined",
                             (changes, verdict))
            self.assertIn(problem, verdict["problems"],
                          (changes, verdict))
        # No kickoff and no board: a future as_of never accepts.
        dateless = {k: v for k, v in item.items()
                    if k not in ("kickoff_wat", "as_of")}
        verdict = validate_split_detail(
            {"k": dict(record, as_of="2027-01-05")},
            [dateless])["k"]
        self.assertEqual(verdict["status"], "quarantined", verdict)
        # After board date but before a later kickoff.
        later = dict(item, kickoff_wat="2027-01-05 20:30",
                     board_date="2026-12-29")
        later.pop("as_of", None)
        verdict = validate_split_detail(
            {"k": dict(record, as_of="2026-12-30")}, [later])["k"]
        self.assertEqual(verdict["status"], "quarantined", verdict)
        self.assertIn("as_of_after_board_date",
                      verdict["problems"], verdict)

    def test_task_verdict_passes_board_date(self):
        """Owner route judges as_of against the board date."""
        from aimode_enrichment_owner import _task_verdict
        task = {"task_id": "k", "field": "clean_sheets",
                "team": "Hull City", "league": "Championship",
                "home": "Hull City", "away": "Leeds United",
                "kickoff_utc": "2027-01-05T19:30:00Z"}
        record = {"team": "Hull City",
                  "competition": "Championship",
                  "season": "2026/27", "matches_sample": 23,
                  "basis": "measured", "clean_sheets": 7,
                  "clean_sheet_rate": 0.3, "as_of": "2026-12-30",
                  "source_urls": [
                      "https://footystats.org/clubs/hull-city-fc"]}
        status, _value, problems = _task_verdict(
            task, {}, {}, record, board_date="2026-12-29")
        self.assertEqual(status, "quarantined", problems)
        self.assertIn("as_of_after_board_date", problems)

class CupScopeAlignmentTest(unittest.TestCase):
    """Cup fixture, league-scope data: item league alignment.

    Bashundhara Kings v Pwd SC is a Federation Cup fixture, so
    the dedupe key and item league name the cup, while every
    team figure must be Bangladesh Football League scope. A
    faithful reply stating the league scope quarantined as
    competition_mismatch, and a cup-scope reply accepted: the
    exact inversion of the prompt rule.
    """

    ITEM = {"dedupe_key": "xg|bashundhara kings|federation cup|",
            "field": "xg", "team": "Bashundhara Kings",
            "league": "Federation Cup",
            "data_league": "Bangladesh Football League",
            "home": "Bashundhara Kings", "away": "Pwd SC",
            "kickoff_wat": "2026-12-29 09:30",
            "board_date": "2026-12-29", "as_of": "2026-12-29"}
    RECORD = {"team": "Bashundhara Kings",
              "competition": "Federation Cup",
              "scope": "Bangladesh Football League",
              "season": "2026/27", "matches_sample": 10,
              "xg_for_per_match": 1.8, "xg_against_per_match": 0.9,
              "xg_for_total": 18.0, "xg_against_total": 9.0,
              "xg_basis": "expected_goals", "as_of": "2026-12-28",
              "source_urls": [
                  "https://footystats.org/clubs/bashundhara-kings"]}

    def test_cup_fixture_league_scope_accepts(self):
        """Scope league stated beside cup competition accepts."""
        from aimode_fixture_bundle import validate_split_detail
        for record in (self.RECORD,
                       dict(self.RECORD,
                            competition="Bangladesh Football League")):
            verdict = validate_split_detail(
                {self.ITEM["dedupe_key"]: record}, [self.ITEM])[
                    self.ITEM["dedupe_key"]]
            self.assertEqual(verdict["status"], "accepted", verdict)
            self.assertEqual(verdict["record"]["competition"],
                             "Bangladesh Football League")

    def test_cup_scope_and_wrong_scope_quarantine(self):
        """Cup figures and a third league never accept."""
        from aimode_fixture_bundle import validate_split_detail
        for record in (
                dict(self.RECORD, scope="Federation Cup"),
                {k: v for k, v in self.RECORD.items()
                 if k != "scope"},
                dict(self.RECORD, scope="Premier League")):
            verdict = validate_split_detail(
                {self.ITEM["dedupe_key"]: record}, [self.ITEM])[
                    self.ITEM["dedupe_key"]]
            self.assertEqual(verdict["status"], "quarantined", verdict)

    def test_rate_field_and_stated_scope_only(self):
        """Rate validator judges scope league, data league or not."""
        from aimode_fixture_bundle import validate_split_detail
        item = dict(self.ITEM, field="corners_for_against",
                    dedupe_key="corners|bashundhara|federation cup|")
        record = {"team": "Bashundhara Kings",
                  "competition": "Federation Cup",
                  "scope": "Bangladesh Football League",
                  "season": "2026/27", "matches_sample": 10,
                  "for_per_match": 5.0, "against_per_match": 4.0,
                  "basis": "measured", "as_of": "2026-12-28",
                  "source_urls": [
                      "https://footystats.org/clubs/bashundhara-kings"]}
        for candidate in (item, {k: v for k, v in item.items()
                                 if k != "data_league"}):
            verdict = validate_split_detail(
                {item["dedupe_key"]: record}, [candidate])[
                    item["dedupe_key"]]
            self.assertEqual(verdict["status"], "accepted", verdict)

    def test_prompt_and_owner_carry_data_league(self):
        """Prompt names the data league; pack plumbing keeps it."""
        from aimode_fixture_bundle import build_bundle_prompt
        from aimode_owner_pipeline import tasks_from_tiers
        fixture = {"event_id": "sr:match:111111114467020",
                   "home": "Bashundhara Kings", "away": "Pwd SC",
                   "league": "Federation Cup",
                   "kickoff_wat": "2026-12-29 09:30",
                   "board_date": "2026-12-29"}
        prompt = build_bundle_prompt(fixture, [self.ITEM])
        self.assertIn("Bangladesh Football League", prompt)
        self.assertIn('"scope"', prompt)
        pack = {"tiers": [{"tier": "xg_all_fixtures", "entries": [
            {"eventId": fixture["event_id"], "home": fixture["home"],
             "away": fixture["away"], "league": "Federation Cup",
             "data_league": "Bangladesh Football League",
             "kickoff_utc": "2026-12-29T08:30:00Z",
             "query": "q", "field": "xg", "side": "home",
             "team": "Bashundhara Kings"}]}]}
        tasks = tasks_from_tiers(pack)
        self.assertEqual(tasks[0]["data_league"],
                         "Bangladesh Football League")
        manifest = build_dispatch(tasks, "2026-12-29", "gen1", None)
        bundle = manifest["shards"][0]["bundles"][0]
        self.assertIn("Bangladesh Football League", bundle["prompt"])


class Wave2ShapeTest(unittest.TestCase):
    """Wave2 records-list and data-map shapes, 29 Dec 2026.

    Browser groups returned alias fields as a records list with
    per-team injuries, lineups and rest, and as a flat data map
    with a separate sources map. Split matched zero and every
    field quarantined. Normalisation may transcribe only what
    the reply states: identity, season and as_of come from the
    entry or the reply envelope, never from the pending item.
    Summary-only returns never terminalise.
    """

    def items(self):
        """Pending tasks for one Hull City v Leeds United fixture."""
        base = {"event_id": "sr:match:1", "home": "Hull City",
                "away": "Leeds United", "league": "Championship",
                "kickoff_wat": "2026-12-29 20:30",
                "board_date": "2026-12-29"}
        rows = [
            ("xg|hull city|championship|", "xg", "Hull City"),
            ("corners_for_against|hull city|championship|",
             "corners_for_against", "Hull City"),
            ("clean_sheets|hull city|championship|",
             "clean_sheets", "Hull City"),
            ("btts_rate|hull city|championship|",
             "btts_rate", "Hull City"),
            ("home_away_splits|hull city|championship|",
             "home_away_splits", "Hull City"),
            ("halves|hull city|championship|", "halves", "Hull City"),
            ("recent_results|hull city|championship|",
             "recent_results", "Hull City"),
            ("referee_injuries|sr:match:1", "injuries", None),
            ("lineups_availability|sr:match:1",
             "lineups_availability", None),
            ("rest_congestion|sr:match:1", "rest_congestion", None),
        ]
        return [dict(base, dedupe_key=k, field=f, team=t)
                for k, f, t in rows]

    def verdicts(self, bundle):
        """Split then validate a wave2 bundle reply."""
        from aimode_fixture_bundle import (
            split_bundle, validate_split_detail)
        items = self.items()
        records, problems = split_bundle(
            bundle, items, expected_event_id="sr:match:1")
        return records, problems, validate_split_detail(records, items)

    def test_records_list_alias_and_per_team_event(self):
        """Alias list entries merge into canonical dedupe records."""
        bundle = {
            "event_id": "sr:match:1", "fixture": "Hull City v Leeds",
            "league": "Championship", "season": "2026/27",
            "as_of": "2026-12-28",
            "records": [
                {"key": "xg|Hull City|Championship", "field": "xg",
                 "team": "Hull City", "league": "Championship",
                 "value": None, "sample": None, "source": None},
                {"key": "corners|Hull City|Championship",
                 "field": "corners", "team": "Hull City",
                 "league": "Championship", "value": None,
                 "sample": None, "source": None},
                {"key": "clean_sheets|Hull City|Championship",
                 "field": "clean_sheets", "team": "Hull City",
                 "league": "Championship", "value": 7,
                 "sample": "Championship 2026/27, n=20, all",
                 "source": "https://footystats.org/clubs/hull-city"},
                {"key": "btts|Hull City|Championship",
                 "field": "btts", "team": "Hull City",
                 "league": "Championship", "value": 11,
                 "sample": "Championship 2026/27, n=20, all",
                 "source": "https://footystats.org/clubs/hull-city"},
                {"key": "splits|Hull City|Championship",
                 "field": "splits", "team": "Hull City",
                 "league": "Championship",
                 "value": {"home": {"played": 10, "wins": 5,
                                    "draws": 2, "losses": 3,
                                    "goals_for": 15,
                                    "goals_against": 10},
                           "away": {"played": 10, "wins": 3,
                                    "draws": 3, "losses": 4,
                                    "goals_for": 10,
                                    "goals_against": 12}},
                 "sample": "Championship 2026/27, n=20, home/away",
                 "source": "https://footystats.org/clubs/hull-city"},
                {"key": "halves|Hull City|Championship",
                 "field": "halves", "team": "Hull City",
                 "league": "Championship",
                 "value": {"first_half_goals_for": 10,
                           "first_half_goals_against": 8,
                           "second_half_goals_for": 15,
                           "second_half_goals_against": 14},
                 "sample": "Championship 2026/27, n=20, all",
                 "source": "https://footystats.org/clubs/hull-city"},
                {"key": "recent_form|Hull City|Championship",
                 "field": "recent_form", "team": "Hull City",
                 "league": "Championship", "value": "WWDLW",
                 "sample": "last 5, n=5",
                 "source": "https://footystats.org/clubs/hull-city"},
                {"key": "injuries|Hull City|Championship",
                 "field": "injuries", "team": "Hull City",
                 "value": [{"player": "A Player", "status": "Injured"}],
                 "sample": "as of 2026-12-28",
                 "source": "https://example.com/hull-leeds-news"},
                {"key": "injuries|Leeds United|Championship",
                 "field": "injuries", "team": "Leeds United",
                 "value": [], "sample": "as of 2026-12-28",
                 "source": "https://example.com/hull-leeds-news"},
                {"key": "referee|both|Championship",
                 "field": "referee", "team": "both", "value": None,
                 "sample": None, "source": None},
                {"key": "lineups|Hull City|Championship",
                 "field": "lineups", "team": "Hull City",
                 "value": {"status": "predicted",
                           "players": ["Keeper", "Back"]},
                 "source": "https://example.com/hull-leeds-news"},
                {"key": "lineups|Leeds United|Championship",
                 "field": "lineups", "team": "Leeds United",
                 "value": None, "source": None},
                {"key": "rest|Hull City|Championship",
                 "field": "rest", "team": "Hull City",
                 "value": {"last_match_date": "2026-12-26",
                           "rest_days": 3},
                 "source": "https://example.com/hull-leeds-news"},
                {"key": "rest|Leeds United|Championship",
                 "field": "rest", "team": "Leeds United",
                 "value": {"last_match_date": "2026-12-26",
                           "rest_days": 3},
                 "source": "https://example.com/hull-leeds-news"},
            ]}
        records, problems, verdicts = self.verdicts(bundle)
        self.assertEqual(problems, [], problems)
        status = {k: v["status"] for k, v in verdicts.items()}
        self.assertEqual(status["xg|hull city|championship|"],
                         "unavailable", verdicts)
        self.assertEqual(
            status["corners_for_against|hull city|championship|"],
            "unavailable", verdicts)
        self.assertEqual(status["clean_sheets|hull city|championship|"],
                         "accepted", verdicts)
        self.assertEqual(status["btts_rate|hull city|championship|"],
                         "accepted", verdicts)
        self.assertEqual(
            status["home_away_splits|hull city|championship|"],
            "accepted", verdicts)
        self.assertEqual(status["halves|hull city|championship|"],
                         "accepted", verdicts)
        # A form string states no dated matches: never fabricated.
        self.assertEqual(
            status["recent_results|hull city|championship|"],
            "quarantined", verdicts)
        self.assertEqual(status["referee_injuries|sr:match:1"],
                         "accepted", verdicts)
        self.assertEqual(status["lineups_availability|sr:match:1"],
                         "accepted", verdicts)
        self.assertEqual(status["rest_congestion|sr:match:1"],
                         "accepted", verdicts)
        self.assertEqual(
            records["referee_injuries|sr:match:1"]["home_unavailable"],
            [{"player": "A Player", "status": "Injured"}])

    def test_data_map_sources_map(self):
        """Flat data map plus sources map splits and validates."""
        bundle = {
            "event_id": "sr:match:1", "as_of": "2026-12-28",
            "season": "2026/27", "league": "Championship",
            "home": "Hull City", "away": "Leeds United",
            "sample": {"home": {"matches": 20,
                                "dates": ["2026-12-26"]},
                       "away": {"matches": 20, "dates": []}},
            "data": {
                "xg|Hull City|Championship|2026/27": None,
                "corners|Hull City|Championship|2026/27": 3,
                "clean_sheets|Hull City|Championship|2026/27": 7,
                "btts|Hull City|Championship|2026/27": 11,
                "halves|Hull City|Championship|2026/27": {
                    "1h_gf": 10, "1h_ga": 8, "2h_gf": 15,
                    "2h_ga": 14},
                "injuries|Hull City|Championship|2026/27": None,
                "injuries|Leeds United|Championship|2026/27": None,
                "referee|Hull City|Championship|2026/27": None,
                "lineups|Hull City|Championship|2026/27": None,
                "lineups|Leeds United|Championship|2026/27": None,
                "rest_days|Hull City|Championship|2026/27": 3,
                "rest_days|Leeds United|Championship|2026/27": 3,
            },
            "sources": {
                "clean_sheets|Hull City|Championship|2026/27":
                    "https://footystats.org/clubs/hull-city",
                "btts|Hull City|Championship|2026/27":
                    "https://footystats.org/clubs/hull-city",
                "halves|Hull City|Championship|2026/27":
                    "https://footystats.org/clubs/hull-city",
                "rest_days|Hull City|Championship|2026/27":
                    "https://example.com/hull-leeds-news",
            }}
        _records, _problems, verdicts = self.verdicts(bundle)
        status = {k: v["status"] for k, v in verdicts.items()}
        self.assertEqual(status["xg|hull city|championship|"],
                         "unavailable", verdicts)
        # A bare scalar corners value does not state for/against
        # or per-match: ambiguous, quarantines, never guessed.
        self.assertEqual(
            status["corners_for_against|hull city|championship|"],
            "quarantined", verdicts)
        self.assertEqual(status["clean_sheets|hull city|championship|"],
                         "accepted", verdicts)
        self.assertEqual(status["btts_rate|hull city|championship|"],
                         "accepted", verdicts)
        self.assertEqual(status["halves|hull city|championship|"],
                         "accepted", verdicts)
        self.assertEqual(status["referee_injuries|sr:match:1"],
                         "unavailable", verdicts)
        # Lineups stated null for both teams beside stated
        # rest is unavailable lineups, never accepted on days
        # rest alone.
        self.assertEqual(status["lineups_availability|sr:match:1"],
                         "unavailable", verdicts)
        self.assertEqual(status["rest_congestion|sr:match:1"],
                         "accepted", verdicts)

    def test_wave2_truth_quarantines(self):
        """Wrong identity, season, as_of and source never accept."""
        def bundle(**changes):
            base = {
                "event_id": "sr:match:1", "league": "Championship",
                "season": "2026/27", "as_of": "2026-12-28",
                "records": [
                    {"key": "clean_sheets|Hull City|Championship",
                     "field": "clean_sheets", "team": "Hull City",
                     "league": "Championship", "value": 7,
                     "sample": "n=20",
                     "source":
                         "https://footystats.org/clubs/hull-city"}]}
            base.update(changes)
            return base
        key = "clean_sheets|hull city|championship|"
        for bad, why in (
                (bundle(season="2025/26"), "season"),
                (bundle(as_of="2026-12-29"), "kickoff as_of"),
                (bundle(as_of=None), "missing as_of"),
                (bundle(season=None), "missing season")):
            _r, _p, verdicts = self.verdicts(bad)
            self.assertEqual(verdicts[key]["status"], "quarantined",
                             (why, verdicts[key]))
        wrong_team = bundle()
        wrong_team["records"][0]["team"] = "Norwich City"
        wrong_team["records"][0]["key"] = \
            "clean_sheets|Norwich City|Championship"
        _r, _p, verdicts = self.verdicts(wrong_team)
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        bare = bundle()
        bare["records"][0]["source"] = "footystats.org"
        _r, _p, verdicts = self.verdicts(bare)
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        wrong_page = bundle()
        wrong_page["records"][0]["source"] = \
            "https://footystats.org/clubs/norwich-city"
        _r, _p, verdicts = self.verdicts(wrong_page)
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        # Identity stated nowhere: pending item never fills it.
        anonymous = {"event_id": "sr:match:1", "records": [
            {"field": "clean_sheets", "value": None}]}
        _r, _p, verdicts = self.verdicts(anonymous)
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])

    def test_summary_only_never_terminalises(self):
        """A claimed-completed summary is missing, never an answer."""
        for summary in (
                {"event_id": "sr:match:1",
                 "completed": ["sr:match:1"], "pending": []},
                {"event_id": "sr:match:1",
                 "summary": "8 of 8 completed, pending none"},
                "Completed 8/8 bundles. Pending: none."):
            records, problems, verdicts = self.verdicts(summary)
            self.assertEqual(records, {}, summary)
            self.assertTrue(problems, summary)
            self.assertTrue(all(
                v["status"] == "quarantined"
                for v in verdicts.values()), verdicts)
    def test_canonical_key_figures_wrapper(self):
        """Identity stated in the reply key, figures wrapper unwrap."""
        bundle = {"event_id": "sr:match:1", "records": {
            "clean_sheets|Hull City|Championship|": {
                "season": "2026/27", "as_of": "2026-12-28",
                "status": "measured", "sample": 20,
                "figures": {"clean_sheets": 7,
                            "clean_sheet_rate": 0.35},
                "source_urls": [
                    "https://footystats.org/clubs/hull-city"]},
            "xg|Hull City|Championship|": {
                "season": "2026/27", "as_of": "2026-12-28",
                "status": "unavailable", "sample": None,
                "figures": None, "source_urls": []}}}
        _r, _p, verdicts = self.verdicts(bundle)
        self.assertEqual(
            verdicts["clean_sheets|hull city|championship|"]["status"],
            "accepted", verdicts)
        self.assertEqual(
            verdicts["xg|hull city|championship|"]["status"],
            "unavailable", verdicts)
    def test_league_qualifier_named_mismatch_not_missing(self):
        """Country-qualified league reaches validator by name."""
        bundle = {"event_id": "sr:match:1", "league": "Championship",
                  "season": "2026/27", "as_of": "2026-12-28",
                  "records": [
                      {"key": "clean_sheets|Hull City|"
                              "English Championship",
                       "field": "clean_sheets", "team": "Hull City",
                       "league": "English Championship", "value": 7,
                       "sample": "n=20",
                       "source":
                           "https://footystats.org/clubs/hull-city"}]}
        _r, problems, verdicts = self.verdicts(bundle)
        key = "clean_sheets|hull city|championship|"
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        self.assertIn("competition_mismatch",
                      verdicts[key]["problems"], verdicts[key])
        self.assertNotIn("missing:%s" % key, problems)
    def test_duplicate_wave2_entries_block(self):
        """Two entries for one task block, never first-wins."""
        entry = {"key": "clean_sheets|Hull City|Championship",
                 "field": "clean_sheets", "team": "Hull City",
                 "league": "Championship", "value": 7,
                 "sample": "n=20",
                 "source": "https://footystats.org/clubs/hull-city"}
        bundle = {"event_id": "sr:match:1", "season": "2026/27",
                  "as_of": "2026-12-28",
                  "records": [entry, dict(entry, value=9)]}
        _r, problems, verdicts = self.verdicts(bundle)
        key = "clean_sheets|hull city|championship|"
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        self.assertTrue(any(p.startswith("duplicate:")
                            for p in problems), problems)

    def _event_bundle(self, records, **envelope):
        """Wave2 bundle envelope for event-entry blocker probes."""
        bundle = {"event_id": "sr:match:1", "league": "Championship",
                  "season": "2026/27", "as_of": "2026-12-28",
                  "records": records}
        bundle.update(envelope)
        return bundle

    def test_duplicate_event_entries_block(self):
        """Duplicate per-team event entries never last-wins.

        Fresh security review of a091ee22: two Hull City
        injuries entries merged with the second silently
        replacing the first, and two rest entries accepted
        with the second days value. Both event tasks must
        quarantine by name.
        """
        src = "https://example.com/hull-leeds-news"
        bundle = self._event_bundle([
            {"field": "injuries", "team": "Hull City",
             "value": [{"player": "A Player", "status": "Injured"}],
             "source": src},
            {"field": "injuries", "team": "Hull City",
             "value": [{"player": "B Player", "status": "Injured"}],
             "source": src},
            {"field": "injuries", "team": "Leeds United",
             "value": [], "source": src},
            {"field": "rest", "team": "Hull City",
             "value": {"rest_days": 3}, "source": src},
            {"field": "rest", "team": "Hull City",
             "value": {"rest_days": 9}, "source": src},
            {"field": "rest", "team": "Leeds United",
             "value": {"rest_days": 3}, "source": src},
        ])
        _r, _p, verdicts = self.verdicts(bundle)
        for key in ("referee_injuries|sr:match:1",
                    "rest_congestion|sr:match:1"):
            self.assertEqual(verdicts[key]["status"], "quarantined",
                             verdicts[key])
            self.assertTrue(any(
                p.startswith("duplicate_wave2_event:")
                for p in verdicts[key]["problems"]), verdicts[key])

    def test_rest_only_never_terminalises_lineups(self):
        """Rest entries alone create no lineups answer.

        Fresh security review of a091ee22: a rest-only reply
        produced accepted lineups_availability carrying only
        days rest, closing a task never answered.
        """
        src = "https://example.com/hull-leeds-news"
        bundle = self._event_bundle([
            {"field": "rest", "team": "Hull City",
             "value": {"rest_days": 3}, "source": src},
            {"field": "rest", "team": "Leeds United",
             "value": {"rest_days": 4}, "source": src},
        ])
        records, _p, verdicts = self.verdicts(bundle)
        self.assertNotIn("lineups_availability|sr:match:1", records)
        self.assertEqual(
            verdicts["lineups_availability|sr:match:1"]["status"],
            "quarantined", verdicts)
        self.assertEqual(
            verdicts["rest_congestion|sr:match:1"]["status"],
            "accepted", verdicts)

    def test_mixed_season_event_entries_quarantine(self):
        """Merged event entries never overwrite season or as_of.

        Fresh security review of a091ee22: home injuries
        stated 2025/26 beside away 2026/27 merged into one
        accepted record stamped 2026/27, later season wins.
        """
        src = "https://example.com/hull-leeds-news"
        bundle = self._event_bundle([
            {"field": "injuries", "team": "Hull City",
             "season": "2025/26", "as_of": "2026-12-27",
             "value": [{"player": "A Player", "status": "Injured"}],
             "source": src},
            {"field": "injuries", "team": "Leeds United",
             "season": "2026/27", "as_of": "2026-12-28",
             "value": [], "source": src},
        ])
        _r, _p, verdicts = self.verdicts(bundle)
        verdict = verdicts["referee_injuries|sr:match:1"]
        self.assertEqual(verdict["status"], "quarantined", verdict)
        self.assertTrue(any(p.startswith("season_conflict:")
                            for p in verdict["problems"]), verdict)
        self.assertTrue(any(p.startswith("as_of_conflict:")
                            for p in verdict["problems"]), verdict)

    def test_xg_basis_never_invented(self):
        """Unstated expected-goals basis quarantines by name.

        Fresh security review of a091ee22: the adapter set
        xg_basis expected_goals by default on dict and scalar
        routes, accepting figures whose basis was never
        stated. A stated basis still transcribes.
        """
        entry = {"field": "xg", "team": "Hull City",
                 "league": "Championship",
                 "value": {"xg_for_per_match": 1.2,
                           "xg_against_per_match": 0.9},
                 "sample": "n=20",
                 "source": "https://footystats.org/clubs/hull-city"}
        key = "xg|hull city|championship|"
        _r, _p, verdicts = self.verdicts(
            self._event_bundle([entry]))
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        self.assertIn("xg_basis_missing_or_unrecognised",
                      verdicts[key]["problems"], verdicts[key])
        stated = dict(entry, value=dict(
            entry["value"], xg_basis="expected_goals"))
        _r, _p, verdicts = self.verdicts(
            self._event_bundle([stated]))
        self.assertNotIn("xg_basis_missing_or_unrecognised",
                         verdicts[key]["problems"], verdicts[key])

    def test_wrong_team_event_entry_named(self):
        """A third-team event entry is never silently dropped.

        Fresh security review of a091ee22: an Arsenal
        injuries entry beside Hull City and Leeds United
        empty entries terminalised unavailable, ignored.
        """
        src = "https://example.com/hull-leeds-news"
        bundle = self._event_bundle([
            {"field": "injuries", "team": "Hull City",
             "value": [], "source": src},
            {"field": "injuries", "team": "Leeds United",
             "value": [], "source": src},
            {"field": "injuries", "team": "Arsenal",
             "value": [{"player": "C Player", "status": "Injured"}],
             "source": src},
        ])
        _r, _p, verdicts = self.verdicts(bundle)
        verdict = verdicts["referee_injuries|sr:match:1"]
        self.assertEqual(verdict["status"], "quarantined", verdict)
        self.assertTrue(any(
            p.startswith("wrong_team_event_entry:")
            for p in verdict["problems"]), verdict)

    def test_wave2_identity_conflicts_named(self):
        """Envelope, entry and value identity never silently win.

        Residual review of 8a93d679: an entry season beside a
        different envelope season, a value dict restating team
        or season, and a second source field beside the first
        were each picked silently, so a conflicting reply
        could still accept.
        """
        entry = {"field": "clean_sheets", "team": "Hull City",
                 "league": "Championship", "value": 7,
                 "sample": "n=20",
                 "source": "https://footystats.org/clubs/hull-city"}
        key = "clean_sheets|hull city|championship|"
        cases = (
            dict(entry, season="2025/26"),
            dict(entry, value={"clean_sheets": 7,
                               "clean_sheet_rate": 0.35,
                               "season": "2025/26"}),
            dict(entry, matches_sample=99),
        )
        for bad in cases:
            _r, _p, verdicts = self.verdicts(
                self._event_bundle([bad]))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", verdicts[key])
            self.assertTrue(any(
                "conflict" in p
                for p in verdicts[key]["problems"]),
                verdicts[key])
        # A second source field merges instead of being
        # dropped: the bare domain quarantines beside the
        # good team page.
        _r, _p, verdicts = self.verdicts(self._event_bundle([
            dict(entry, source_urls=["footystats.org"])]))
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])

    def test_wave2_marker_conflict_never_dropped(self):
        """Stated marker contradicting the value quarantines.

        Residual review of 8a93d679: status unavailable beside
        stated figures accepted as measured, and status
        measured beside a null value terminalised unavailable.
        """
        base = {"field": "clean_sheets", "team": "Hull City",
                "league": "Championship", "sample": "n=20",
                "source": "https://footystats.org/clubs/hull-city"}
        key = "clean_sheets|hull city|championship|"
        for bad in (dict(base, value=7, status="unavailable"),
                    dict(base, value=None, status="measured"),
                    dict(base, value=7, status="partial"),
                    dict(base, value=None,
                         figures={"clean_sheets": 7})):
            _r, _p, verdicts = self.verdicts(
                self._event_bundle([bad]))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", verdicts[key])

    def test_wave2_untranscribable_event_never_unavailable(self):
        """Anonymous or unshaped event content never drops.

        Residual review of 8a93d679: injuries content with no
        team, both-team injuries content, and dict-shaped
        injuries content were ignored and the task
        terminalised unavailable.
        """
        src = "https://example.com/hull-leeds-news"
        player = [{"player": "A Player", "status": "Injured"}]
        for bad in (
                {"field": "injuries", "value": player,
                 "source": src},
                {"field": "injuries", "team": "both",
                 "value": player, "source": src},
                {"field": "injuries", "team": "Hull City",
                 "value": {"players": player}, "source": src},
                {"field": "injuries", "team": "Hull City",
                 "value": player, "status": "unavailable",
                 "source": src}):
            bundle = self._event_bundle([
                bad,
                {"field": "injuries", "team": "Leeds United",
                 "value": [], "source": src}])
            _r, _p, verdicts = self.verdicts(bundle)
            verdict = verdicts["referee_injuries|sr:match:1"]
            self.assertEqual(verdict["status"], "quarantined",
                             verdict)

    def test_null_lineups_beside_rest_never_accept_lineups(self):
        """Null lineups plus rest is unavailable, never accepted.

        Residual review of 8a93d679: lineups entries stated
        null for both teams beside stated rest accepted as
        lineups_availability on days rest alone.
        """
        src = "https://example.com/hull-leeds-news"
        bundle = self._event_bundle([
            {"field": "lineups", "team": "Hull City",
             "value": None, "source": None},
            {"field": "lineups", "team": "Leeds United",
             "value": None, "source": None},
            {"field": "rest", "team": "Hull City",
             "value": {"rest_days": 3}, "source": src},
            {"field": "rest", "team": "Leeds United",
             "value": {"rest_days": 4}, "source": src},
        ])
        _r, _p, verdicts = self.verdicts(bundle)
        self.assertEqual(
            verdicts["lineups_availability|sr:match:1"]["status"],
            "unavailable", verdicts)
        self.assertEqual(
            verdicts["rest_congestion|sr:match:1"]["status"],
            "accepted", verdicts)

    def test_swapped_envelope_sides_quarantine_event(self):
        """Envelope home and away swapped never swaps sides.

        Residual review of 8a93d679: a reply envelope naming
        Leeds United as home and Hull City as away merged
        per-team injuries onto the wrong sides and accepted.
        """
        src = "https://example.com/hull-leeds-news"
        bundle = self._event_bundle([
            {"field": "injuries", "team": "Hull City",
             "value": [{"player": "A Player",
                        "status": "Injured"}], "source": src},
            {"field": "injuries", "team": "Leeds United",
             "value": [], "source": src},
        ], home="Leeds United", away="Hull City")
        _r, _p, verdicts = self.verdicts(bundle)
        verdict = verdicts["referee_injuries|sr:match:1"]
        self.assertEqual(verdict["status"], "quarantined",
                         verdict)
        self.assertTrue(any(
            p.startswith("envelope_side_conflict")
            for p in verdict["problems"]), verdict)

    def test_stale_as_of_unavailable_never_terminalises(self):
        """Restack proof: pre-season as_of quarantines.

        The wave2 branch was based on ee70cf21, where an
        unavailable record with as_of 2020-01-01 still
        terminalised. Restacked on fb1bc4f1 the as-of fence
        from 21a9b9be must quarantine it.
        """
        bundle = self._event_bundle([
            {"field": "xg", "team": "Hull City",
             "league": "Championship", "value": None,
             "sample": None, "source": None},
        ], as_of="2020-01-01")
        _r, _p, verdicts = self.verdicts(bundle)
        verdict = verdicts["xg|hull city|championship|"]
        self.assertEqual(verdict["status"], "quarantined", verdict)
        self.assertIn("as_of_before_season_window",
                      verdict["problems"], verdict)

    def test_wave2_league_and_key_conflicts_named(self):
        """League stated in key, value or envelope never drops.

        Review of 01c05155: a key naming another field, team
        or league, a value dict naming another league, entry
        competition beside a different entry league, and an
        envelope league naming neither the fixture league
        nor the data league all accepted silently.
        """
        entry = {"field": "clean_sheets", "team": "Hull City",
                 "league": "Championship", "value": 7,
                 "sample": "n=20",
                 "source": "https://footystats.org/clubs/hull-city"}
        key = "clean_sheets|hull city|championship|"
        cases = (
            (dict(entry, key="clean_sheets|Hull City|Premier League"),
             {}),
            (dict(entry, key="clean_sheets|Norwich City|Championship"),
             {}),
            (dict(entry, key="btts|Hull City|Championship"), {}),
            (dict(entry, key="clean_sheets|Hull City|Championship|"
                             "2025/26"), {}),
            (dict(entry, competition="Championship",
                  league="Premier League"), {}),
            (dict(entry, value={"clean_sheets": 7,
                                "clean_sheet_rate": 0.35,
                                "league": "Premier League"}), {}),
            (entry, {"league": "Premier League"}),
            (entry, {"identity": {"league": "Premier League"}}),
        )
        for bad, envelope in cases:
            _r, _p, verdicts = self.verdicts(
                self._event_bundle([bad], **envelope))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", verdicts[key])
            self.assertTrue(any(
                "conflict" in p
                for p in verdicts[key]["problems"]),
                verdicts[key])

    def test_wave2_event_value_and_referee_conflicts_named(self):
        """Event value facts and referee names never last-win.

        Review of 01c05155: referee entries stated for each
        side with different names accepted the second, and
        season, as_of, team, source and marker facts inside
        an event value dict were dropped.
        """
        src = "https://example.com/hull-leeds-news"
        player = [{"player": "A Player", "status": "Injured"}]
        bundles = (
            [{"field": "injuries", "team": "Hull City",
              "value": [], "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src},
             {"field": "referee", "team": "Hull City",
              "value": "Ref A", "source": src},
             {"field": "referee", "team": "Leeds United",
              "value": "Ref B", "source": src}],
            [{"field": "rest", "team": "Hull City",
              "value": {"rest_days": 3, "season": "2025/26"},
              "source": src},
             {"field": "rest", "team": "Leeds United",
              "value": 3, "source": src}],
            [{"field": "rest", "team": "Hull City",
              "value": {"rest_days": 3, "as_of": "2026-12-29"},
              "source": src},
             {"field": "rest", "team": "Leeds United",
              "value": 3, "source": src}],
            [{"field": "rest", "team": "Hull City",
              "value": {"rest_days": 3, "team": "Norwich City"},
              "source": src},
             {"field": "rest", "team": "Leeds United",
              "value": 3, "source": src}],
            [{"field": "lineups", "team": "Hull City",
              "value": {"players": ["A"], "source": "example.com"},
              "source": src},
             {"field": "lineups", "team": "Leeds United",
              "value": ["B"], "source": src}],
            [{"field": "injuries", "team": "Hull City",
              "league": "Premier League", "value": player,
              "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src}],
            [{"field": "injuries", "team": "Hull City",
              "key": "injuries|Norwich City|Premier League",
              "value": player, "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src}],
        )
        keys = ("referee_injuries|sr:match:1",
                "rest_congestion|sr:match:1",
                "rest_congestion|sr:match:1",
                "rest_congestion|sr:match:1",
                "lineups_availability|sr:match:1",
                "referee_injuries|sr:match:1",
                "referee_injuries|sr:match:1")
        for records, key in zip(bundles, keys):
            _r, _p, verdicts = self.verdicts(
                self._event_bundle(records))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", verdicts[key])

    def test_wave2_markers_never_upgraded_or_dropped(self):
        """Unknown, synonym and event markers are judged.

        Review of 01c05155: status available or estimated
        beside figures accepted as measured, not_available
        beside figures accepted, partial or none-reported
        event entries accepted as measured, unavailable
        beside an empty injuries list terminalised, and
        measured empty injuries with no source terminalised
        unavailable instead of quarantining.
        """
        src = "https://example.com/hull-leeds-news"
        base = {"field": "clean_sheets", "team": "Hull City",
                "league": "Championship", "sample": "n=20",
                "source": "https://footystats.org/clubs/hull-city"}
        key = "clean_sheets|hull city|championship|"
        for bad in (dict(base, value=7, status="available"),
                    dict(base, value=7, status="estimated"),
                    dict(base, value=7, status="not_available"),
                    dict(base, value=7, basis="estimated"),
                    dict(base, value=None, status="available")):
            _r, _p, verdicts = self.verdicts(
                self._event_bundle([bad]))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", verdicts[key])
        # A stated unavailable synonym beside a null value is
        # an unavailable answer, transcribed not dropped.
        _r, _p, verdicts = self.verdicts(self._event_bundle([
            dict(base, value=None, status="not_available")]))
        self.assertEqual(verdicts[key]["status"], "unavailable",
                         verdicts[key])
        player = [{"player": "A Player", "status": "Injured"}]
        event_cases = (
            [{"field": "injuries", "team": "Hull City",
              "value": player, "status": "partial", "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src}],
            [{"field": "injuries", "team": "Hull City",
              "value": player, "status": "none_reported",
              "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src}],
            [{"field": "injuries", "team": "Hull City",
              "value": [], "status": "unavailable", "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src}],
            [{"field": "injuries", "team": "Hull City",
              "value": [], "status": "measured"},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "status": "measured"}],
            [{"field": "referee", "team": "both",
              "value": {"name": "Ref A", "status": "unavailable"},
              "source": src},
             {"field": "injuries", "team": "Hull City",
              "value": [], "source": src},
             {"field": "injuries", "team": "Leeds United",
              "value": [], "source": src}],
        )
        for records in event_cases:
            _r, _p, verdicts = self.verdicts(
                self._event_bundle(records))
            verdict = verdicts["referee_injuries|sr:match:1"]
            self.assertEqual(verdict["status"], "quarantined",
                             verdict)

    def test_wave2_envelope_conflicts_named(self):
        """Envelope facts beside the records are never ignored.

        Review of 01c05155: envelope status unavailable,
        a bare envelope source, a conflicting envelope
        sample, nested identity naming another event or
        sides, and a records dict beside a conflicting data
        map all accepted the records silently.
        """
        entry = {"field": "clean_sheets", "team": "Hull City",
                 "league": "Championship", "value": 7,
                 "sample": "n=20",
                 "source": "https://footystats.org/clubs/hull-city"}
        key = "clean_sheets|hull city|championship|"
        for envelope in (
                {"status": "unavailable"},
                {"status": "estimated"},
                {"source_urls": ["footystats.org"]},
                {"sample": "n=99"},
                {"identity": {"event_id": "sr:match:999"}},
                {"identity": {"home": "Norwich City",
                              "away": "Arsenal"}},
                {"identity": {"season": "2025/26"}},
                {"data": {"clean_sheets|Hull City|Championship|"
                          "2026/27": None},
                 "home": "Hull City", "away": "Leeds United"}):
            _r, _p, verdicts = self.verdicts(
                self._event_bundle([entry], **envelope))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", (envelope, verdicts[key]))
        bundle = {
            "event_id": "sr:match:1", "season": "2026/27",
            "as_of": "2026-12-28", "league": "Championship",
            "records": {"clean_sheets|Hull City|Championship|": {
                "team": "Hull City", "competition": "Championship",
                "season": "2026/27", "as_of": "2026-12-28",
                "status": "measured", "matches_sample": 20,
                "clean_sheets": 7, "clean_sheet_rate": 0.35,
                "source_urls": [
                    "https://footystats.org/clubs/hull-city"]}},
            "data": {"clean_sheets|Hull City|Championship|"
                     "2026/27": None}}
        _r, _p, verdicts = self.verdicts(bundle)
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])

    def test_rest_enriching_lineups_conflicts_named(self):
        """Rest enriching stated lineups is judged with it.

        Review of 18de43f8: stated lineups enriched with rest
        days accepted even when the contributing rest entries
        duplicated with different days (last wins), stated a
        stale season, carried an unavailable marker, added a
        wrong-team entry, or cited a bare source, while the
        rest target quarantined by name. A days-rest figure
        stated inside the lineups value was silently replaced
        by the rest entry. Enrichment must never launder a
        conflicting rest fact into an accepted lineups record.
        """
        src = "https://example.com/hull-leeds-news"
        lineups = [
            {"field": "lineups", "team": "Hull City",
             "value": {"players": ["Keeper"]}, "source": src},
            {"field": "lineups", "team": "Leeds United",
             "value": {"players": ["Goalie"]}, "source": src}]
        rest = [
            {"field": "rest", "team": "Hull City",
             "value": {"rest_days": 3}, "source": src},
            {"field": "rest", "team": "Leeds United",
             "value": {"rest_days": 3}, "source": src}]
        key = "lineups_availability|sr:match:1"
        # Clean enrichment still accepts, rest source travels
        # with the figure it proves.
        records, _p, verdicts = self.verdicts(
            self._event_bundle(lineups + [
                dict(rest[0],
                     source="https://example.com/hull-rest"),
                rest[1]]))
        self.assertEqual(verdicts[key]["status"], "accepted",
                         verdicts[key])
        self.assertEqual(records[key]["home_days_rest"], 3)
        self.assertIn("https://example.com/hull-rest",
                      records[key]["source_urls"])
        bad_rest_sets = (
            # Duplicate home rest, different days: last wins.
            rest + [{"field": "rest", "team": "Hull City",
                     "value": {"rest_days": 9}, "source": src}],
            # Stale season on the contributing rest entry.
            [dict(rest[0], value={"rest_days": 3,
                                  "season": "2025/26"}), rest[1]],
            # Unavailable marker beside a stated rest value.
            [dict(rest[0], status="unavailable"), rest[1]],
            # Wrong-team rest entry beside the enriching pair.
            rest + [{"field": "rest", "team": "Norwich City",
                     "value": {"rest_days": 7}, "source": src}],
            # Bare source proving the enriched figure.
            [dict(rest[0], source="example.com"), rest[1]],
            # League conflict on the contributing rest entry.
            [dict(rest[0], league="Premier League"), rest[1]],
        )
        for bad_rest in bad_rest_sets:
            _r, _p, verdicts = self.verdicts(
                self._event_bundle(lineups + bad_rest))
            self.assertEqual(verdicts[key]["status"],
                             "quarantined", (bad_rest, verdicts[key]))
        # Days rest stated inside the lineups value conflicts
        # with the rest entry: named, never replaced.
        own_days = [dict(lineups[0], value={"players": ["Keeper"],
                                            "rest_days": 3}),
                    lineups[1]]
        clash = [dict(rest[0], value={"rest_days": 9}), rest[1]]
        _r, _p, verdicts = self.verdicts(
            self._event_bundle(own_days + clash))
        self.assertEqual(verdicts[key]["status"], "quarantined",
                         verdicts[key])
        self.assertTrue(any("days_rest_conflict" in problem
                            for problem in
                            verdicts[key]["problems"]),
                        verdicts[key])
        # Agreeing own days accepts and is transcribed even
        # with no rest entry for that side.
        records, _p, verdicts = self.verdicts(
            self._event_bundle(own_days + [rest[1]]))
        self.assertEqual(verdicts[key]["status"], "accepted",
                         verdicts[key])
        self.assertEqual(records[key]["home_days_rest"], 3)
