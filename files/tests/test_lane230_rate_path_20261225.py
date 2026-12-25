"""Lane 230: rate-field production path repairs (lane 224 review).

High 1 no production answer path, High 2 no analysis consumer,
Medium 3 writer trusts status, Medium 4 partial sample overclaim,
Low 5 empty league query, Low 6 preferred source domains.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as gapfill
import aimode_validation as val
import goat_scoring as gs
import google_ai_mode as gam

URL = "https://www.soccerway.com/teams/algeria/usm-alger/1234/"
EVENT = {"eventId": "sr:match:1", "home": "USM Alger",
         "away": "MC Alger", "league": "Ligue 1",
         "season": "2025/26",
         "kickoff_wat": "2026-12-26T18:00:00+01:00"}


def answer(**over):
    rec = {"team": "USM Alger", "competition": "Ligue 1",
           "season": "2025/26", "matches_sample": 12,
           "for_per_match": 4.5, "against_per_match": 3.1,
           "basis": "measured", "as_of": "2026-12-24",
           "source_urls": [URL]}
    rec.update(over)
    return rec


class RateValidatorTest(unittest.TestCase):
    def check(self, rec, field="shots_on_target_for_against"):
        return val.validate_rate_record(
            rec, field=field, expected_team="USM Alger",
            competition="Ligue 1", season="2025/26",
            kickoff="2026-12-26")

    def test_valid_answer_accepted_clean_payload(self):
        out = self.check(answer())
        self.assertEqual(out["status"], "accepted", out)
        self.assertEqual(out["payload"]["for_per_match"], 4.5)
        self.assertNotIn("source_urls", out["payload"])

    def test_each_proof_failure_quarantines(self):
        cases = [
            answer(team="MC Alger"),
            answer(competition="Premier League"),
            answer(season="2024/25"),
            answer(matches_sample=2),
            answer(for_per_match=-3),
            answer(against_per_match=999),
            answer(basis="estimated"),
            answer(as_of="2026-11-01"),
            answer(as_of="2026-12-27"),
            answer(source_urls=["https://example.com/usm-alger/x"]),
            answer(source_urls=[
                "https://www.soccerway.com/teams/other/other/9/"]),
            answer(source_urls=[]),
        ]
        for rec in cases:
            out = self.check(rec)
            self.assertEqual(out["status"], "quarantined", rec)
            self.assertTrue(out["reasons"], rec)

    def test_unavailable_is_named_not_accepted(self):
        out = self.check(answer(basis="unavailable",
                                for_per_match=None,
                                against_per_match=None))
        self.assertEqual(out["status"], "unavailable")
        self.assertIsNone(out["payload"])

    def test_parse_answer_extracts_json_and_rejects_prose(self):
        text = "Here is the data.\n```json\n%s\n```" % json.dumps(answer())
        out = val.parse_rate_answer(
            text, field="shots_on_target_for_against",
            expected_team="USM Alger", competition="Ligue 1",
            season="2025/26", kickoff="2026-12-26")
        self.assertEqual(out["status"], "accepted", out)
        prose = val.parse_rate_answer(
            "USM Alger average 4.5 shots on target.",
            field="shots_on_target_for_against",
            expected_team="USM Alger")
        self.assertEqual(prose["status"], "quarantined")


class ProductionPathTest(unittest.TestCase):
    def test_pack_has_rate_field_tier(self):
        with tempfile.TemporaryDirectory() as run_dir:
            pack = gam.build_cloud_query_pack(
                [dict(EVENT)], "2026-12-26", run_dir)
        tiers = {t["tier"]: t for t in pack["tiers"]}
        self.assertIn("rate_fields", tiers)
        fields = {e["field"] for e in tiers["rate_fields"]["entries"]}
        self.assertEqual(fields, {"corners_for_against",
                                  "shots_for_against",
                                  "shots_on_target_for_against",
                                  "big_chances_for_against"})
        for entry in tiers["rate_fields"]["entries"]:
            self.assertIn("soccerway.com", entry["query"])

    def test_collector_to_apply_to_lambda_end_to_end(self):
        event = dict(EVENT)
        away = answer(team="MC Alger", for_per_match=3.0,
                      against_per_match=5.0, source_urls=[
                          "https://www.soccerway.com/teams/"
                          "algeria/mc-alger/5678/"])

        def ask(query):
            if "shots on target" not in query:
                return None
            return json.dumps(away if "MC Alger" in query.split("(")[0]
                              else answer())

        with tempfile.TemporaryDirectory() as run_dir:
            root = gam.cache_root(run_dir)
            root.mkdir(parents=True, exist_ok=True)
            result = gam.collect_rate_fields(
                [event], "2026-12-26", run_dir,
                ask_routes=[("cloud", ask)])
            self.assertEqual(result["accepted"], 2, result)
            applied = gam.apply_backfill_to_events(
                [event], "2026-12-26", run_dir)
        row = applied["events"][0]
        self.assertEqual(
            applied["consumed"]["shots_on_target_for_against"], 1)
        ngr = row["enrichment"]["non_goal_rates"]
        lam, prov = gs.non_goal_lambda(ngr, "shots_on_target", 4.0)
        self.assertIsNotNone(lam, prov)
        self.assertEqual(prov["home"], "shots_on_target_lastxextended")
        # Mutation: removing the written block empties the lambda.
        bare = {"home": {}, "away": ngr["away"]}
        lam2, _ = gs.non_goal_lambda(bare, "shots_on_target", 4.0)
        self.assertIsNone(lam2)
        # Source addresses stay audit side, never in reader shapes.
        self.assertNotIn("soccerway", json.dumps(row.get("oracle_stats")))
        self.assertNotIn("source_urls",
                         json.dumps(row.get("gapfill") or {}))

    def test_apply_gate_revalidates_and_refuses_junk_entry(self):
        junk = {"eventId": "sr:match:1",
                "field": "shots_on_target_for_against", "side": "home",
                "status": "accepted",
                "value": answer(team="Wrong Team", matches_sample=0,
                                for_per_match=-3,
                                against_per_match=999,
                                basis="unavailable"),
                "audit": {"source_urls": ["https://example.com/x/y"],
                          "validator": "accepted"}}
        with tempfile.TemporaryDirectory() as run_dir:
            root = gam.cache_root(run_dir)
            root.mkdir(parents=True, exist_ok=True)
            gam.write_json_atomic(root / "gapfill_answers.json",
                                  {"entries": [junk]})
            applied = gam.apply_backfill_to_events(
                [dict(EVENT)], "2026-12-26", run_dir)
        row = applied["events"][0]
        self.assertNotIn("recentShotsOnTarget",
                         row.get("oracle_stats") or {})
        self.assertEqual(
            applied["consumed"].get("shots_on_target_for_against", 0), 0)

    def test_census_names_new_fields_honestly(self):
        census = gam.census_fields([dict(EVENT, backfill_fields=[
            "shots_for_against", "big_chances_for_against",
            "shots_on_target_for_against"])])
        gap = census["gap_fields"]
        for field in ("shots_for_against",
                      "shots_on_target_for_against",
                      "big_chances_for_against"):
            self.assertIn(field, gap)
        # No lambda caller exists for shots or big chances, so the
        # census must not dress joined as consumed.
        for field in ("shots_for_against", "big_chances_for_against"):
            self.assertEqual(gap[field]["consumed"], 0, field)
            self.assertEqual(gap[field]["joined"], 1, field)
            self.assertIn("not_consumed", gap[field]["status"])
        self.assertEqual(
            gap["shots_on_target_for_against"]["consumed"], 1)


class WriterDefenceTest(unittest.TestCase):
    def test_writer_refuses_unvalidated_probe(self):
        event = dict(EVENT)
        entry = {"field": "shots_on_target_for_against", "side": "home",
                 "status": "accepted",
                 "value": answer(team="Wrong Team", matches_sample=0,
                                 for_per_match=-3,
                                 against_per_match=999,
                                 basis="unavailable",
                                 source_urls=[
                                     "https://example.com/x/y"])}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertEqual(trace[0]["written_to"], [])
        self.assertNotIn("recentShotsOnTarget",
                         event.get("oracle_stats") or {})

    def test_writer_strips_source_urls_from_stored_value(self):
        event = dict(EVENT)
        entry = {"field": "shots_on_target_for_against", "side": "home",
                 "status": "accepted", "value": answer()}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["written_to"])
        self.assertNotIn("soccerway",
                         json.dumps(event.get("oracle_stats")))
        self.assertNotIn("source_urls",
                         json.dumps(event.get("gapfill")))

    def test_partial_sample_is_partial_not_present(self):
        enrich = {"non_goal_rates": {"home": {
            "shots_on_target_lastxextended": {
                "for_avg": 4.5, "against_avg": 3.1,
                "for_n": 9, "against_n": 1}}}}
        self.assertEqual(gapfill.field_state(
            "shots_on_target_for_against", dict(EVENT), enrich, "home"),
            "partial")
        enrich["non_goal_rates"]["home"][
            "shots_on_target_lastxextended"]["against_n"] = 9
        self.assertEqual(gapfill.field_state(
            "shots_on_target_for_against", dict(EVENT), enrich, "home"),
            "present")

    def test_empty_league_query_has_fallback_and_preferred_domains(self):
        event = {"home": "USM Alger", "away": "MC Alger", "league": ""}
        query = gapfill._query("corners_for_against", event, "home")
        self.assertNotIn("()", query)
        self.assertIn("their league", query)
        self.assertIn("soccerway.com", query)


class LambdaConsumerTest(unittest.TestCase):
    def test_sot_lastxextended_moves_lambda_corners_still_work(self):
        ngr = {side: {"shots_on_target_lastxextended": {
            "for_avg": f, "against_avg": a, "for_n": 12,
            "against_n": 12}}
            for side, f, a in (("home", 6.0, 2.0), ("away", 2.0, 6.0))}
        lam, prov = gs.non_goal_lambda(ngr, "shots_on_target", 4.0)
        self.assertIsNotNone(lam)
        self.assertGreater(lam[0], lam[1])
        self.assertEqual(prov["home"], "shots_on_target_lastxextended")
        corners = {side: {"corners_lastxextended": {
            "for_avg": 6.0, "against_avg": 4.0, "for_n": 12,
            "against_n": 12}} for side in ("home", "away")}
        lam, prov = gs.non_goal_lambda(corners, "corners", 4.75)
        self.assertIsNotNone(lam)
        self.assertEqual(prov["home"], "corners_lastxextended")

    def test_implausible_block_never_moves_lambda(self):
        ngr = {side: {"shots_on_target_lastxextended": {
            "for_avg": 999.0, "against_avg": -3.0, "for_n": 12,
            "against_n": 12}} for side in ("home", "away")}
        lam, _ = gs.non_goal_lambda(ngr, "shots_on_target", 4.0)
        self.assertIsNone(lam)


if __name__ == "__main__":
    unittest.main()
