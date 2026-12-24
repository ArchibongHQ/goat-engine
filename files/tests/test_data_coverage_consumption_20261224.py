import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import goat_merge
import slip_builder
import pi_ratings
import producer_health
import run_checklist
import scored_share
import verify_football_data_uses as fd_verify
import weather_metnorway


class WeatherStampTests(unittest.TestCase):
    def test_successful_met_weather_stamps_terms_acceptance(self):
        event = {
            "eventId": "sr:match:1", "home": "A", "away": "B",
            "kickoff_wat": "2026-12-24 12:00:00+01:00",
            "stats": {"stadium": {
                "name": "Ground", "city": "Lagos", "country": "Nigeria",
                "googlecoords": "6.5,3.4"}},
        }

        def fetcher(url, timeout=25, headers=None):
            return 200, {
                "geometry": {"coordinates": [3.4, 6.5, 10]},
                "properties": {"timeseries": [{
                    "time": "2026-12-24T11:00:00Z",
                    "data": {
                        "instant": {"details": {
                            "air_temperature": 30.0,
                            "wind_speed": 2.0,
                            "relative_humidity": 70.0}},
                        "next_1_hours": {"details": {
                            "precipitation_amount": 0.0}},
                    }}]},
            }, {}

        summary = weather_metnorway.attach_weather(
            [event], fetcher=fetcher, contact="ops@example.com",
            terms_accepted=True, retrieved_at="2026-12-24T08:00:00Z")
        self.assertEqual(summary["with_weather"], 1)
        self.assertIs(event["weather"]["terms_accepted"], True)
        self.assertIs(event["weather"]["contact_configured"], True)
        self.assertEqual(event["weather"]["licence"], "CC BY 4.0")


class StoryConsumptionPropagationTests(unittest.TestCase):
    def test_fixture_data_record_survives_merge(self):
        verdict = {"eventId": "sr:match:1", "verdict": "SELECTION",
                   "weather": None, "xg_source": "none"}
        story = {"sr:match:1": {
            "weather": {"present": True, "temperature_c": 30.0,
                        "source": "met-norway", "weight": 0.0},
            "xg_kind": "none", "xg_source": "none", "xg_w_used": 0.0,
            "elo_home": 1500.0, "elo_away": 1400.0, "elo_w": 0.2,
            "elo_missing_reason": None,
            "livescore": {"present": True, "status": "Partial"},
            "data_citations": ["Weather recorded, zero weight."],
        }}
        counts = goat_merge.propagate_data_consumption_record(
            [verdict], story)
        self.assertEqual(counts["propagated"], 1)
        self.assertTrue(verdict["weather"]["present"])
        self.assertEqual(verdict["elo_w"], 0.2)
        self.assertTrue(verdict["livescore"]["present"])
        self.assertEqual(verdict["data_citations"],
                         ["Weather recorded, zero weight."])

    def test_story_gap_does_not_erase_final_data_record(self):
        verdict = {"eventId": "sr:match:1",
                   "weather": {"present": True},
                   "data_citations": ["Weather recorded."]}
        story = {"sr:match:1": {"weather": None,
                                "data_citations": [],
                                "xg_source": "none"}}
        goat_merge.propagate_data_consumption_record([verdict], story)
        self.assertTrue(verdict["weather"]["present"])
        self.assertEqual(verdict["data_citations"], ["Weather recorded."])
        self.assertEqual(verdict["xg_source"], "none")

    def test_xg_stamp_copies_atomically_never_mixes_records(self):
        stamp = {"xg_pair_complete": True, "xg_kind": "real",
                 "xg_src": "backfill_xg", "xg_source": "backfill_xg",
                 "xg_home_pg": 1.6, "xg_home_conc_pg": 1.0,
                 "xg_away_pg": 1.2, "xg_away_conc_pg": 1.4,
                 "xg_home_sample": 10, "xg_away_sample": 10,
                 "xg_home_source": "backfill_xg",
                 "xg_away_source": "backfill_xg"}
        verdict = dict(stamp, eventId="sr:match:1")
        story_stamp = dict(stamp, xg_pair_complete=False,
                           xg_home_pg=1.9, xg_away_pg=None)
        goat_merge.propagate_data_consumption_record(
            [verdict], {"sr:match:1": story_stamp})
        self.assertIsNone(verdict["xg_away_pg"])
        self.assertFalse(slip_builder.has_xg(verdict))


class ProducerHealthTests(unittest.TestCase):
    def test_international_is_named_ineligible_not_dead(self):
        fixtures = [{"eventId": "sr:match:1"}]
        verdicts = [{"eventId": "sr:match:1", "xg_kind": "none",
                     "xg_source": "none", "previews_found": 3,
                     "preview_status": "searched"}]
        events = [{
            "eventId": "sr:match:1", "placeholder_id": True,
            "external": {
                "weather": {"source": "met-norway",
                            "terms_accepted": True,
                            "attribution": "MET Norway CC BY 4.0",
                            "value": {"temperature_c": 30.0}},
                "elo": {"home": {"elo": 1500, "is_ranked": True},
                        "away": {"elo": 1400, "is_ranked": False}}},
            "football_data": {"covered": False},
            "pi_ratings": {"covered": False},
            "football_charts": {"covered": True, "stale": True,
                                "coverage_level": "league_only"},
        }]
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "football_data.json"), "w") as fh:
                json.dump({"blocks": {"sr:match:1": {
                    "covered": False,
                    "reason": "no country field (national team / "
                              "international fixture)"}}}, fh)
            with open(os.path.join(run, "coverage_v2.json"), "w") as fh:
                json.dump({"livescore_calls": {
                               "fetched": 0, "cache_hit": 1,
                               "failed": 0, "blocked": False},
                           "families": {
                    "goal_timing_bands_15min": {"count": 1},
                    "injuries_fotmob_or_gismo": {"count_any_team": 0},
                    "missing_fields_shadow": {
                        "count_commentary": 1,
                        "route_by_row": {
                            "goal_minutes": {"needed": 2, "cache_hit": 2},
                            "injuries": {"needed": 2, "cache_hit": 2},
                            "match_insights": {"needed": 1,
                                               "cache_hit": 1}}}}}, fh)
            with open(os.path.join(
                    run, "livescore_diff_2026-12-24.json"), "w") as fh:
                json.dump({"date": "2026-12-24", "counts": {
                    "daylist_matches": 2, "sweep_fixtures": 1,
                    "in_both": 1, "livescore_only": 1,
                    "sweep_only": 0, "sweep_miss_bookable": 1,
                    "event_check_failed": 0,
                    "queued_to_midday": 1}}, fh)
            with open(os.path.join(
                    run, "livescore_packet_2026-12-24.json"), "w") as fh:
                json.dump({"date": "2026-12-24", "counts": {
                    "morning": {"fixtures": 1, "squads_ok": 0,
                                "squads_no_lineup_coverage": 1,
                                "fetch_errors": 0}}}, fh)
            with open(os.path.join(run, "scores.json"), "w") as fh:
                json.dump({"summary": {"clv": {
                    "n_picks": 28, "n_with_closing_price": 11,
                    "n_available_but_unusable": 16,
                    "n_without_close": 1}}}, fh)
            with open(os.path.join(run, "scoring_artifact.json"), "w") as fh:
                json.dump({"closing_coverage": {
                    "covered": 73, "total": 82}}, fh)
            with open(os.path.join(
                    run, "closing_sweep_summary.json"), "w") as fh:
                json.dump({"scored_candidates": 86,
                           "scored_with_close": 81}, fh)
            report = producer_health.build_report(
                run, "2026-12-24", fixtures=fixtures,
                verdicts=verdicts, events=events)
        fd = [s for s in report["sources"]
              if s["name"] == "Football data"][0]
        self.assertEqual(fd["status"], "named_unavailable")
        self.assertEqual(fd["eligible_total"], 0)
        self.assertEqual(fd["unavailable_named"], 1)
        table = report["data_consumption"]
        self.assertEqual(table["placeholder_fixtures"]["covered"], 1)
        self.assertEqual(table["weather"]["lawful"], 1)
        self.assertEqual(table["elo"]["both_ranked"], 0)
        self.assertEqual(table["elo"]["any_ranked"], 1)
        self.assertEqual(table["football_charts"]["stale_league_only"], 1)
        self.assertEqual(table["goal_minutes"]["route_cache_hit"], 2)
        self.assertEqual(table["goal_minutes"]["parsed_fixtures"], 1)
        self.assertEqual(table["injuries"]["listed_fixtures"], 0)
        self.assertEqual(table["match_insights"]["commentary_fixtures"], 1)
        self.assertEqual(table["livescore"]["route_cache_hit"], 1)
        self.assertEqual(table["livescore"]["crosscheck"]["in_both"], 1)
        self.assertEqual(table["livescore"]["crosscheck"]["queued_to_midday"], 1)
        self.assertEqual(table["livescore"]["squads"]["fixtures"], 1)
        self.assertEqual(table["livescore"]["squads"]["fetch_errors"], 0)
        closing = report["closing_reconciliation"]
        self.assertEqual(closing["headline_usable"], {"covered": 11,
                                                       "total": 28})
        self.assertEqual(closing["headline_available_unusable"], 16)
        self.assertEqual(closing["selection_capture"],
                         {"covered": 73, "total": 82})
        self.assertEqual(closing["fixture_sweep"],
                         {"covered": 81, "total": 86})

    def test_same_run_weather_summary_proves_lawful_legacy_rows(self):
        fixtures = [{"eventId": "sr:match:1"}]
        verdicts = [{"eventId": "sr:match:1", "xg_kind": "none",
                     "xg_source": "none"}]
        events = [{"eventId": "sr:match:1", "external": {"weather": {
            "source": "met-norway",
            "attribution": "MET Norway CC BY 4.0",
            "value": {"temperature_c": 30.0}}}}]
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "coverage.json"), "w") as fh:
                json.dump({"date": "2026-12-24", "weather_summary": {
                    "provider": "met-norway", "status": "ok",
                    "terms_accepted": True,
                    "contact_configured": True,
                    "licence": "CC BY 4.0",
                    "attribution": "MET Norway CC BY 4.0"}}, fh)
            report = producer_health.build_report(
                run, "2026-12-24", fixtures=fixtures,
                verdicts=verdicts, events=events)
            stale = producer_health.build_report(
                run, "2026-12-25", fixtures=fixtures,
                verdicts=verdicts, events=events)
        self.assertEqual(report["data_consumption"]["weather"]["lawful"], 1)
        self.assertEqual(
            stale["data_consumption"]["weather"]["present_not_lawful"], 1)


class FootballDataProofTests(unittest.TestCase):
    def test_all_named_ineligible_is_unavailable_not_failed(self):
        doc = {"status": "ok", "blocks": {
            "a": {"covered": False,
                  "reason": "league not in the 21 divisions (Cup)"},
            "b": {"covered": False,
                  "reason": "no country field (national team / "
                            "international fixture)"}}}
        for check in (fd_verify.check_use2, fd_verify.check_use3,
                      fd_verify.check_use4):
            status, detail, counts = check(doc)
            self.assertEqual(status, "UNAVAILABLE", detail)
            self.assertEqual(counts["eligible"], 0)
            self.assertEqual(counts["named_ineligible"], 2)

    def test_use1_unavailable_still_requires_packet_attachment(self):
        with tempfile.TemporaryDirectory() as run:
            fd_dir = os.path.join(run, "football_data")
            os.makedirs(fd_dir)
            with open(os.path.join(fd_dir, "dryrun_2026-12-24.json"), "w") as fh:
                json.dump({"run_date": "2026-12-24",
                           "blocks": [{"eventId": "a"}]}, fh)
            doc = {"status": "ok", "blocks": {"a": {
                "covered": False,
                "reason": "league not in the 21 divisions (Cup)"}}}
            status, detail, _ = fd_verify.check_use1(
                run, fd_dir, "2026-12-24", doc, [{}])
            self.assertEqual(status, "FAIL")
            self.assertIn("only 0/1 events", detail)
            status, detail, counts = fd_verify.check_use1(
                run, fd_dir, "2026-12-24", doc,
                [{"football_data": {"covered": False}}])
            self.assertEqual(status, "UNAVAILABLE", detail)
            self.assertEqual(counts["events_with_fd_block"], 1)

    def test_pi_proof_reads_ratings_and_names_missing_history(self):
        with tempfile.TemporaryDirectory() as run:
            ratings = {"E0": {"Team %d" % i: {} for i in range(120)}}
            with open(os.path.join(run, "pi_ratings.json"), "w") as fh:
                json.dump({"as_of": "2026-12-24", "seasons": ["2627"],
                           "matches_replayed": 3200,
                           "ratings": ratings,
                           "load_stats": {
                               "files_read": 21,
                               "files_missing": ["2122/E0.csv"]}}, fh)
            with open(os.path.join(
                    run, "pi_ratings_coverage.json"), "w") as fh:
                json.dump({"coverage": {
                    "teams_rated": 120,
                    "fixtures": {"total": 2, "covered": 0,
                                 "covered_one_thin": 0}}}, fh)
            events = [{"pi_ratings": {"covered": False}},
                      {"pi_ratings": {"covered": False}}]
            status, detail, counts = fd_verify.check_use7(
                run, "2026-12-24", events)
        self.assertEqual(status, "UNAVAILABLE", detail)
        self.assertEqual(counts["teams_rated"], 120)
        self.assertEqual(counts["fixtures_covered"], 0)
        self.assertIn("historical corpus incomplete", detail)

    def test_pi_payload_carries_proof_fields(self):
        payload = pi_ratings.build_payload(
            "2026-12-24", ("2122", "2627"), {"lambda": 0.035},
            {"E0": {"A": {}, "B": {}}}, {"E0": 10},
            {"files_read": 1, "files_missing": ["2122/E0.csv"]},
            "2026-12-24T01:00:00")
        self.assertEqual(payload["teams_rated"], 2)
        self.assertEqual(payload["matches_replayed"], 10)
        self.assertEqual(payload["status"], "degraded")
        self.assertEqual(payload["load_stats"]["files_missing"],
                         ["2122/E0.csv"])


class ScoredShareTests(unittest.TestCase):
    def test_specifier_identity_and_stage_counts(self):
        events = [{"eventId": "e1", "odds": {"markets": [
            {"name": "Handicap", "specifier": "hcp=0:1",
             "outcomes": {"Home": 2.0, "Away": 2.0}},
            {"name": "Handicap", "specifier": "hcp=1:0",
             "outcomes": {"Home": 2.0, "Away": 2.0}},
            {"name": "Odd/Even", "specifier": "",
             "outcomes": {"Odd": 2.0, "Even": 2.0}},
        ]}}]
        verdicts = [{"eventId": "e1"}]
        census = scored_share.compute_scored_share(
            "/tmp", events=events, verdicts=verdicts,
            scored_lines={("e1", "Handicap", "hcp=0:1", "Home"),
                          ("e1", "Handicap", "", "Away")})
        self.assertEqual(census["markets_offered"], 3)
        self.assertEqual(census["markets_scored"], 1)
        self.assertEqual(census["ambiguous_candidate_lines"], 1)
        self.assertEqual(
            census["by_stage"]["selectable"]["offered"], 2)
        self.assertEqual(
            census["by_stage"]["shadow"]["logged_only"], 1)


class ErrorInjectionTests(unittest.TestCase):
    def test_eligible_or_unnamed_football_data_gap_still_fails(self):
        for reason in ("download failed for E0", "", None):
            doc = {"status": "ok", "blocks": {
                "a": {"covered": False, "reason": reason}}}
            status, detail, counts = fd_verify.check_use2(doc)
            self.assertEqual(status, "FAIL", detail)
            self.assertEqual(counts["eligible_failed"], 1)

    def test_checklist_includes_use7_and_names_unavailable(self):
        proof = {"run_date": "2026-12-24", "uses": {
            "use%d" % n: {"status": "PASS"} for n in range(1, 7)}}
        proof["uses"]["use7"] = {
            "status": "UNAVAILABLE",
            "detail": "historical corpus incomplete"}
        status, evidence = run_checklist.football_data_proof_status(proof)
        self.assertEqual(status, "WARN")
        self.assertIn("use7", evidence)
        self.assertIn("not proved live", evidence)
        proof["uses"]["use7"] = {"status": "FAIL"}
        status, evidence = run_checklist.football_data_proof_status(proof)
        self.assertEqual(status, "FAIL")
        self.assertIn("use7", evidence)

    def test_checklist_rejects_corrupt_or_unknown_proof(self):
        status, _ = run_checklist.football_data_proof_status(
            None, "bad json")
        self.assertEqual(status, "FAIL")
        proof = {"uses": {"use%d" % n: {"status": "PASS"}
                          for n in range(1, 7)}}
        proof["uses"]["use3"] = {"status": "MAYBE"}
        status, evidence = run_checklist.football_data_proof_status(proof)
        self.assertEqual(status, "FAIL")
        self.assertIn("use3", evidence)

    def test_pi_stale_corrupt_and_unattached_still_fail(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "pi_ratings.json"), "w") as fh:
                fh.write("{not json")
            status, detail, _ = fd_verify.check_use7(
                run, "2026-12-24", [])
            self.assertEqual(status, "FAIL")
            self.assertIn("pi_ratings.json", detail)
            ratings = {"E0": {"Team %d" % i: {} for i in range(120)}}
            with open(os.path.join(run, "pi_ratings.json"), "w") as fh:
                json.dump({"as_of": "2026-12-23", "seasons": ["2627"],
                           "matches_replayed": 20000,
                           "ratings": ratings, "load_stats": {}}, fh)
            with open(os.path.join(
                    run, "pi_ratings_coverage.json"), "w") as fh:
                json.dump({"coverage": {"teams_rated": 120,
                    "fixtures": {"total": 1, "covered": 0,
                                 "covered_one_thin": 0}}}, fh)
            status, detail, _ = fd_verify.check_use7(
                run, "2026-12-24", [{"pi_ratings": {"covered": False}}])
            self.assertEqual(status, "FAIL")
            self.assertIn("as_of", detail)
            with open(os.path.join(run, "pi_ratings.json"), "w") as fh:
                json.dump({"as_of": "2026-12-24", "seasons": ["2627"],
                           "matches_replayed": 20000,
                           "ratings": ratings, "load_stats": {}}, fh)
            status, detail, _ = fd_verify.check_use7(run, "2026-12-24", [{}])
            self.assertEqual(status, "FAIL")
            self.assertIn("only 0/1 events", detail)

    def test_unmatched_scored_line_is_counted_not_credited(self):
        events = [{"eventId": "e1", "odds": {"markets": [
            {"name": "1X2", "specifier": "",
             "outcomes": {"Home": 2.0, "Away": 2.0}}]}}]
        census = scored_share.compute_scored_share(
            "/tmp", events=events, verdicts=[{"eventId": "e1"}],
            scored_lines={("e1", "1X2", "wrong", "Home"),
                          ("missing", "1X2", "", "Home")})
        self.assertEqual(census["markets_scored"], 0)
        self.assertEqual(census["unmatched_candidate_lines"], 2)


if __name__ == "__main__":
    unittest.main()
