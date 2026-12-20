#!/usr/bin/env python3
"""Slice 3 step 4: missing screenshot fields plus 13 gismo route rows.

Display or shadow only. No pricing promotion. Route shapes are the
plan section 4 templates on the same gismo host and prefix the engine
already calls. Payload parsers accept only shapes verified in this
repo or named in the plan, and fail explicit on anything else.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import gismo_missing_fields as gmf  # noqa: E402


def _match(mid, home_uid, away_uid, ft, p1, uts=1000, date="2026-12-01"):
    return {"_id": mid, "_seasonid": 140756, "_tid": 1, "_utid": 17,
            "teams": {"home": {"uid": home_uid}, "away": {"uid": away_uid}},
            "periods": {"ft": {"home": ft[0], "away": ft[1]},
                        "p1": {"home": p1[0], "away": p1[1]}},
            "result": {"home": ft[0], "away": ft[1],
                       "winner": "home" if ft[0] > ft[1] else
                       "away" if ft[1] > ft[0] else "draw"},
            "time": {"uts": uts, "date": date}}


class RouteRegistryTest(unittest.TestCase):
    def test_thirteen_rows_fifteen_templates_all_shadow_display(self):
        self.assertEqual(len(gmf.ROUTE_ROWS), 13)
        templates = gmf.route_templates()
        self.assertEqual(len(templates), 15)
        self.assertEqual(len(set(templates)), 15)
        for row in gmf.ROUTE_ROWS:
            self.assertTrue(row["shadow_only"], row)
            self.assertTrue(row["display_only"], row)
            self.assertEqual(row["pricing_promotion"], "none", row)
        for expected in (
                "stats_season_teampositionhistory/{season}/{uid}",
                "stats_season_teamscoringconceding/{season}/{uid}/10",
                "stats_season_teamdisciplinary/{season}/{uid}",
                "stats_season_leaguesummary/{season}",
                "stats_formtable/{season}/2",
                "stats_season_meta/{season}",
                "match_insights/{match}",
                "stats_match_stats/{match}",
                "stats_match_goalminutes/{match}",
                "stats_season_goalminutes/{season}",
                "stats_match_lineup/{match}",
                "stats_team_squad/{uid}",
                "stats_team_transfers/{uid}",
                "stats_team_injuries/{uid}",
                "stats_season_injurylist/{season}"):
            self.assertIn(expected, templates)

    def test_jobs_dedupe_by_query_and_skip_invalid_ids_explicit(self):
        fixtures = [
            {"event_id": "sr:match:1", "match_id": 1, "season_id": 10,
             "home_uid": 30, "away_uid": 32, "prev_match_ids": [900, 901]},
            {"event_id": "sr:match:2", "match_id": 2, "season_id": 10,
             "home_uid": 30, "away_uid": 44, "prev_match_ids": [900]},
            {"event_id": "bad", "match_id": None, "season_id": None,
             "home_uid": None, "away_uid": "x", "prev_match_ids": []},
        ]
        jobs, skipped = gmf.build_jobs(fixtures)
        queries = [j["query"] for j in jobs]
        self.assertEqual(len(queries), len(set(queries)))
        self.assertIn("stats_season_teampositionhistory/10/30", queries)
        self.assertEqual(
            queries.count("stats_season_teampositionhistory/10/30"), 1)
        self.assertIn("match_insights/1", queries)
        self.assertIn("stats_match_stats/900", queries)
        self.assertIn("stats_season_meta/10", queries)
        self.assertGreater(skipped, 0)
        for job in jobs:
            self.assertTrue(job["cache_kind"])
            self.assertTrue(job["cache_key"])
            self.assertNotIn("{", job["query"])

    def test_fetch_memo_cache_and_fail_explicit(self):
        jobs, _ = gmf.build_jobs([
            {"event_id": "e1", "match_id": 1, "season_id": 10,
             "home_uid": 30, "away_uid": 32, "prev_match_ids": []}])
        calls = []

        def fetch_one(job):
            calls.append(job["query"])
            if job["row"] == "match_insights":
                return None, "failed"
            if job["row"] == "season_meta":
                return None, "exception"
            if job["row"] == "league_summary":
                return {"name": "League"}, "cache_hit"
            return {"rounds": [3, 4]}, "fetched"

        # Duplicate job input must not refetch: memo by query.
        results, counters, totals = gmf.fetch_jobs(jobs + jobs[:2], fetch_one)
        self.assertEqual(len(calls), len(jobs))
        self.assertEqual(results["match_insights/1"]["status"], "failed")
        self.assertEqual(results["stats_season_meta/10"]["status"],
                         "exception")
        self.assertEqual(
            results["stats_season_leaguesummary/10"]["outcome"], "cache_hit")
        self.assertEqual(totals["needed"], len(jobs))
        self.assertEqual(
            totals["fetched"] + totals["cache_hit"] + totals["failed"]
            + totals["exception"], totals["needed"])
        self.assertEqual(counters["match_insights"]["failed"], 1)

    def test_parse_route_payload_empty_and_unparsed_explicit(self):
        self.assertEqual(
            gmf.parse_route_payload("season_meta", None)["status"], "empty")
        self.assertEqual(
            gmf.parse_route_payload("season_meta", {})["status"], "empty")
        exc = gmf.parse_route_payload(
            "injuries", {"_doc": "exception", "code": 404,
                         "message": "not found"})
        self.assertEqual(exc["status"], "exception")
        odd = gmf.parse_route_payload("position_history", {"mystery": 1})
        self.assertEqual(odd["status"], "unparsed_shape")
        self.assertEqual(odd["keys"], ["mystery"])
        ok = gmf.parse_route_payload(
            "position_history", {"rounds": [{"position": 5}, {"position": 4}]})
        self.assertEqual(ok["status"], "ok")
        self.assertEqual(ok["value"]["current"], 4)


class MissingFieldsTest(unittest.TestCase):
    def test_position_history_plan_shape_and_garbage(self):
        got = gmf.parse_position_history(
            {"rounds": [{"position": 8}, {"position": 6}, {"position": 4}],
             "tableSize": 20})
        self.assertEqual(got["current"], 4)
        self.assertEqual(got["best"], 4)
        self.assertEqual(got["worst"], 8)
        self.assertEqual(got["trend"], -4)
        self.assertEqual(got["rounds"], [8, 6, 4])
        self.assertEqual(got["table_size"], 20)
        self.assertIsNone(gmf.parse_position_history({"rounds": []}))
        self.assertIsNone(gmf.parse_position_history("nope"))
        self.assertIsNone(gmf.parse_position_history({"rounds": ["x"]}))
        # Verified live shape, Brighton 20 Dec 2026.
        live = gmf.parse_position_history({
            "teamcount": 20, "roundcount": 38,
            "currentseason": {"30": [
                {"round": 2, "position": 6, "seasonid": 140756},
                {"round": 1, "position": 8, "seasonid": 140756},
                {"round": 3, "position": 4, "seasonid": 140756}]},
            "previousseason": {"30": {"round": 38, "position": 8}}}, uid=30)
        self.assertEqual(live["rounds"], [8, 6, 4])
        self.assertEqual(live["round_numbers"], [1, 2, 3])
        self.assertEqual(live["table_size"], 20)
        self.assertEqual(live["previous_season_position"], 8)

    def test_conversion_guarded_denominator_and_definition_label(self):
        entry = {"goals_scored": {"total": 30, "average": 2.0, "matches": 15},
                 "shots_on_goal": {"total": 80, "matches": 15},
                 "shots_off_goal": {"total": 70, "matches": 15},
                 "shots_blocked": {"total": 37, "matches": 15}}
        got = gmf.conversion_pct(entry)
        self.assertEqual(got["pct"], 16.0)
        self.assertEqual(got["goals"], 30)
        self.assertEqual(got["shots"], 187)
        self.assertEqual(got["matches"], 15)
        self.assertIn("definition", got["note"])
        self.assertTrue(got["shadow_only"])
        self.assertIsNone(gmf.conversion_pct({}))
        self.assertIsNone(gmf.conversion_pct(
            {"goals_scored": {"total": 1},
             "shots_on_goal": {"total": 0}}))
        # Averages only: ratio still honest, totals not invented.
        avg_only = gmf.conversion_pct({
            "goals_scored": {"average": 1.6, "matches": 10},
            "shots_on_goal": {"average": 4.0, "matches": 10},
            "shots_off_goal": {"average": 4.0, "matches": 10},
            "shots_blocked": {"average": 2.0, "matches": 10}})
        self.assertEqual(avg_only["pct"], 16.0)
        self.assertIsNone(avg_only["goals"])

    def test_ht_venue_splits_from_season_fixture_shape(self):
        matches = [
            _match(1, 30, 32, (2, 0), (1, 0), uts=100),
            _match(2, 30, 44, (0, 0), (0, 0), uts=200),
            _match(3, 32, 30, (1, 2), (1, 0), uts=300),
            _match(4, 44, 30, (3, 0), (2, 0), uts=400),
            _match(5, 30, 32, (9, 9), (9, 9), uts=9999),  # after kickoff
        ]
        got = gmf.venue_result_splits(matches, 30, ko_uts=1000)
        self.assertEqual(got["all"]["n"], 4)
        self.assertEqual(got["home"]["n"], 2)
        self.assertEqual(got["away"]["n"], 2)
        self.assertEqual(got["home"]["ht_win_pct"], 50.0)
        self.assertEqual(got["home"]["failed_to_score_pct"], 50.0)
        self.assertEqual(got["home"]["clean_sheet_pct"], 100.0)
        self.assertEqual(got["away"]["ht_win_pct"], 0.0)
        self.assertEqual(got["all"]["ht_over05_pct"], 75.0)
        self.assertEqual(got["all"]["btts_pct"], 25.0)
        self.assertIsNone(gmf.venue_result_splits([], 30))
        self.assertIsNone(gmf.venue_result_splits(matches, 999))

    def test_highest_win_both_verified_h2h_shapes(self):
        raw = [_match(1, 30, 32, (3, 0), (1, 0), date="2013-01-01"),
               _match(2, 32, 30, (0, 2), (0, 1), date="2014-09-16"),
               _match(3, 30, 32, (0, 4), (0, 2), date="2015-01-01")]
        got = gmf.highest_win(raw, 30)
        self.assertEqual(got["score"], "3:0")
        self.assertEqual(got["date"], "2013-01-01")
        self.assertEqual(got["margin"], 3)
        stored = [{"home_uid": 32, "away_uid": 30, "home_goals": 0,
                   "away_goals": 2, "date": "2014-09-16"}]
        self.assertEqual(gmf.highest_win(stored, 30)["score"], "2:0")
        self.assertIsNone(gmf.highest_win(raw, 999))
        self.assertIsNone(gmf.highest_win([], 30))

    def test_manager_country_only_when_present(self):
        self.assertEqual(gmf.manager_country(
            {"manager": {"fullname": "A", "nationality": {"name": "Germany"}}}),
            "Germany")
        self.assertEqual(gmf.manager_country(
            {"manager": {"name": "B", "country": {"name": "England"}}}),
            "England")
        self.assertEqual(gmf.manager_country(
            {"manager": {"name": "C", "country": "Wales"}}), "Wales")
        self.assertIsNone(gmf.manager_country({"manager": {"name": "D"}}))
        self.assertIsNone(gmf.manager_country({}))

    def test_usual_lineup_avg_squad_then_team_squad_fallback(self):
        avg = {"formation": "4-2-3-1", "players": [
            {"fullname": "P%d" % i, "position": {"shortname": "MF"},
             "shirtnumber": i + 1} for i in range(13)]}
        got = gmf.usual_lineup(avg)
        self.assertEqual(len(got["players"]), 11)
        self.assertEqual(got["players"][0]["number"], 1)
        self.assertEqual(got["state"], "usual_not_confirmed")
        self.assertEqual(got["source"],
                         "sportradar gismo stats_team_averagesquad")
        squad = {"players": [{"name": "Q1", "position": {"shortname": "GK"},
                              "shirtnumber": "1"}]}
        got2 = gmf.usual_lineup({"players": []}, squad)
        self.assertEqual(got2["players"][0]["name"], "Q1")
        self.assertEqual(got2["players"][0]["number"], 1)
        self.assertEqual(got2["state"], "squad_list_not_usual")
        self.assertEqual(got2["source"],
                         "sportradar gismo stats_team_squad")
        self.assertIsNone(gmf.usual_lineup({}, {}))

    def test_commentary_funfacts_first_insights_fallback_labelled(self):
        got = gmf.commentary_facts(["fact one"], {"insights": ["other"]})
        self.assertEqual(got["facts"], ["fact one"])
        self.assertEqual(got["source"], "sportradar gismo match_funfacts")
        got2 = gmf.commentary_facts([], {"insights": ["insight one"]})
        self.assertEqual(got2["facts"], ["insight one"])
        # Verified live shape: message markup plus competitor placeholders.
        live = gmf.commentary_facts([], {"insights": [
            {"message": "[h1]{away_competitor}[/h1] have conceded 19",
             "relevancy": 34.9},
            {"message": "low relevance", "relevancy": 1.0}]},
            home_name="Brighton", away_name="Ipswich")
        self.assertEqual(live["facts"][0], "Ipswich have conceded 19")
        self.assertEqual(got2["source"], "sportradar gismo match_insights")
        self.assertIn("selected", got2["note"])
        self.assertIsNone(gmf.commentary_facts([], {"insights": [{"x": 1}]}))
        self.assertIsNone(gmf.commentary_facts([], None))


class EnrichWiringPinTest(unittest.TestCase):
    def _src(self, name):
        path = os.path.join(os.path.dirname(__file__), "..", name)
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_enrich_wires_shadow_block_and_memo_query(self):
        src = self._src("enrich_v2.py")
        self.assertIn("gismo_missing_fields", src)
        self.assertIn("missing_fields_shadow", src)
        self.assertIn("missing_fields_gismo", src)
        self.assertIn("GOAT_MISSING_FIELDS_GISMO", src)
        self.assertIn("def gismo_cached(kind, mid, counters, query=None)",
                      src)
        for key in ("position_history", "conversion_pct", "ht_venue_splits",
                    "highest_win", "manager_country", "usual_lineup",
                    "commentary_facts"):
            self.assertIn(key, src)

    def test_no_pricing_module_reads_new_keys(self):
        base = os.path.join(os.path.dirname(__file__), "..")
        for name in ("model_core.py", "goat_pricing.py", "goat_scoring.py",
                     "corners_pricing.py", "ladder.py", "story_selector.py",
                     "one_engine.py", "slip_builder.py"):
            path = os.path.join(base, name)
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            for key in ("missing_fields_shadow", "position_history",
                        "conversion_pct", "ht_venue_splits",
                        "commentary_facts"):
                self.assertNotIn(key, src, "%s reads %s" % (name, key))


class EnrichEndToEndCacheTest(unittest.TestCase):
    """Seeded raw cache: assembly fills shadow fields, no network
    for the 13 rows. Other enrich fetches degrade explicit."""

    def test_seeded_cache_assembly(self):
        stage = os.path.join(os.path.dirname(__file__), "..")
        root = tempfile.mkdtemp(prefix="missing-fields-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        run_dir = os.path.join(root, "2026-12-20")
        gismo_dir = os.path.join(run_dir, "raw", "gismo")
        os.makedirs(gismo_dir)
        season_match = _match(900, 30, 32, (2, 0), (1, 0), uts=1000)
        fixture = {
            "eventId": "sr:match:72221502", "home": "Brighton",
            "away": "Ipswich", "league": "Premier League",
            "kickoff_wat": "2026-12-20 15:00:00+01:00",
            "odds": {"markets": []},
            "stats": {
                "ids": {"season_id": 140756, "home_uid": 30,
                        "away_uid": 32},
                "stats_season_fixtures": [{"data": {
                    "matches": [season_match]}}],
                "stats_season_uniqueteamstats": [{"data": {"stats": {
                    "uniqueteams": {
                        "h": {"uniqueteam": {"_id": 30},
                              "goals_scored": {"total": 30,
                                               "average": 2.0,
                                               "matches": 15},
                              "goals_conceded": {"average": 1.0},
                              "shots_on_goal": {"total": 80},
                              "shots_off_goal": {"total": 70},
                              "shots_blocked": {"total": 37}},
                        "a": {"uniqueteam": {"_id": 32},
                              "goals_scored": {"total": 10,
                                               "average": 0.7,
                                               "matches": 15},
                              "goals_conceded": {"average": 2.0},
                              "shots_on_goal": {"total": 40},
                              "shots_off_goal": {"total": 40},
                              "shots_blocked": {"total": 20}},
                    }}}}],
                "h2h": [{"data": {"matches": [season_match]}}],
                "funfacts": [{"data": {"funfacts": ["selected fact"]}}],
                "team_info_home": [{"data": {"manager": {
                    "fullname": "Hurzeler, Fabian",
                    "nationality": {"name": "Germany"}}}}],
                "team_info_away": [{"data": {"manager": {
                    "fullname": "O'Neil, Gary",
                    "nationality": {"name": "England"}}}}],
                "avg_squad_home": [{"data": {"formation": "4-2-3-1",
                    "players": [{"fullname": "P%d" % i,
                                 "position": {"shortname": "MF"},
                                 "shirtnumber": str(i + 1)}
                                for i in range(11)]}}],
                "avg_squad_away": [{"data": {"formation": "4-2-3-1",
                    "players": []}}],
            },
        }
        with open(os.path.join(run_dir, "events.json"), "w") as fh:
            json.dump([fixture], fh)
        jobs, _ = gmf.build_jobs([{
            "event_id": fixture["eventId"], "match_id": 72221502,
            "season_id": 140756, "home_uid": 30, "away_uid": 32,
            "prev_match_ids": [900]}])
        for job in jobs:
            if job["row"] == "position_history":
                uid = job["params"]["uid"]
                data = {"teamcount": 20, "currentseason": {str(uid): [
                    {"round": 1, "position": 8},
                    {"round": 2, "position": 4}]},
                    "previousseason": {str(uid): {"position": 9}}}
            elif job["row"] == "match_insights":
                data = {"insights": [{"message": "insight",
                                      "relevancy": 2.0}]}
            elif job["row"] == "team_squad":
                data = {"players": [{"name": "Q1",
                                     "position": {"shortname": "GK"},
                                     "shirtnumber": "1"}]}
            elif job["row"] in ("scoring_conceding", "disciplinary"):
                data = {"stats": {"totalmatches": {"total": 10}}}
            else:
                data = {"name": job["row"]}
            path = os.path.join(
                gismo_dir, "%s_%s.json" % (job["cache_kind"],
                                           job["cache_key"]))
            with open(path, "w") as fh:
                json.dump({"doc": [{"data": data}]}, fh)
        env = dict(os.environ)
        env["GOAT_RUN_DIR"] = run_dir
        env["TMPDIR"] = root
        proc = subprocess.run(
            [sys.executable, os.path.join(stage, "enrich_v2.py")],
            cwd=stage, env=env, capture_output=True, text=True,
            timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        with open(os.path.join(run_dir, "enrichment_v2.json")) as fh:
            rec = json.load(fh)["sr:match:72221502"]
        block = rec["missing_fields_shadow"]
        self.assertTrue(block["shadow_only"])
        self.assertEqual(block["pricing_promotion"], "none")
        self.assertEqual(block["home"]["position_history"]["current"], 4)
        self.assertEqual(block["home"]["conversion_pct"]["pct"], 16.0)
        self.assertEqual(
            block["home"]["ht_venue_splits"]["home"]["ht_win_pct"], 100.0)
        self.assertEqual(block["home"]["highest_win"]["score"], "2:0")
        self.assertEqual(block["home"]["manager_country"], "Germany")
        self.assertEqual(len(block["home"]["usual_lineup"]["players"]), 11)
        self.assertEqual(block["away"]["usual_lineup"]["state"],
                         "squad_list_not_usual")
        self.assertEqual(block["commentary_facts"]["facts"],
                         ["selected fact"])
        self.assertEqual(len(block["routes"]), 13)
        with open(os.path.join(run_dir,
                               "enrichment_summary.json")) as fh:
            summary = json.load(fh)
        steps = {step["name"]: step for step in summary["steps"]}
        self.assertIn("missing_fields_gismo", steps)
        totals = steps["missing_fields_gismo"]["detail"]["totals"]
        self.assertEqual(totals["cache_hit"], totals["needed"])
        self.assertGreater(totals["needed"], 0)


if __name__ == "__main__":
    unittest.main()
