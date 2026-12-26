"""Lane 262: lane 244 review repairs on the rate-field path.

High 1 deduped team side flips across fixtures, High 2 partial
structured block counted consumed while the lambda reads none,
Medium 3 legacy corners trusts a self-asserted truth block,
Low 4 zero rates, as-of without kickoff, preferred domain drift.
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
HOME_FIRST = {"eventId": "sr:match:1", "home": "USM Alger",
              "away": "MC Alger", "league": "Ligue 1",
              "season": "2025/26",
              "kickoff_wat": "2026-12-26T18:00:00+01:00"}
AWAY_SECOND = {"eventId": "sr:match:2", "home": "CR Belouizdad",
               "away": "USM Alger", "league": "Ligue 1",
               "season": "2025/26",
               "kickoff_wat": "2026-12-27T18:00:00+01:00"}


def answer(**over):
    rec = {"team": "USM Alger", "competition": "Ligue 1",
           "season": "2025/26", "matches_sample": 12,
           "for_per_match": 4.5, "against_per_match": 3.1,
           "basis": "measured", "as_of": "2026-12-24",
           "source_urls": [URL]}
    rec.update(over)
    return rec


class DedupeSideTest(unittest.TestCase):
    def test_same_team_home_then_away_both_land_correct_side(self):
        def ask(query):
            if "shots on target" not in query:
                return None
            if query.startswith("USM Alger"):
                return json.dumps(answer())
            if query.startswith("MC Alger"):
                return json.dumps(answer(
                    team="MC Alger", for_per_match=3.0,
                    against_per_match=5.0, source_urls=[
                        "https://www.soccerway.com/teams/algeria/"
                        "mc-alger/5678/"]))
            return json.dumps(answer(
                team="CR Belouizdad", for_per_match=3.5,
                against_per_match=4.0, source_urls=[
                    "https://www.soccerway.com/teams/algeria/"
                    "cr-belouizdad/9999/"]))

        events = [dict(HOME_FIRST), dict(AWAY_SECOND)]
        with tempfile.TemporaryDirectory() as run_dir:
            result = gam.collect_rate_fields(
                events, "2026-12-26", run_dir,
                ask_routes=[("cloud", ask)])
            root = gam.cache_root(run_dir)
            doc = json.loads(
                (root / "gapfill_answers.json").read_text())
            usm = [e for e in doc["entries"]
                   if e["field"] == "shots_on_target_for_against"
                   and e["value"]["team"] == "USM Alger"]
            self.assertEqual(
                {(e["eventId"], e["side"]) for e in usm},
                {("sr:match:1", "home"), ("sr:match:2", "away")},
                usm)
            applied = gam.apply_backfill_to_events(
                events, "2026-12-26", run_dir)
        for row in applied["events"]:
            self.assertEqual(
                applied["consumed"]["shots_on_target_for_against"], 2)
            ngr = row["enrichment"]["non_goal_rates"]
            side = "home" if row["eventId"] == "sr:match:1" else "away"
            self.assertEqual(
                ngr[side]["shots_on_target_lastxextended"]["for_avg"],
                4.5)
        # Funnel units are labelled, never mixed silently.
        self.assertEqual(result["units"]["gap"], "fixture_sides")
        self.assertEqual(result["units"]["queried"],
                         "deduped_queries")
        self.assertEqual(result["units"]["accepted"],
                         "event_entries")
        self.assertEqual(result["gap_fixture_sides"], result["gap"])
        self.assertEqual(result["accepted_event_entries"],
                         result["accepted"])

    def test_pack_rate_entry_carries_event_sides(self):
        with tempfile.TemporaryDirectory() as run_dir:
            pack = gam.build_cloud_query_pack(
                [dict(HOME_FIRST), dict(AWAY_SECOND)],
                "2026-12-26", run_dir)
        tiers = {t["tier"]: t for t in pack["tiers"]}
        usm = [e for e in tiers["rate_fields"]["entries"]
               if e.get("team") == "USM Alger"
               and e["field"] == "shots_on_target_for_against"]
        self.assertEqual(len(usm), 1, usm)
        self.assertEqual(usm[0]["event_sides"],
                         {"sr:match:1": "home",
                          "sr:match:2": "away"})


class PartialBlockTest(unittest.TestCase):
    def _event_with_partial(self):
        event = dict(HOME_FIRST)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "shots_on_target_lastxextended": {
                "for_avg": 9.9, "against_avg": 8.8,
                "for_n": 9, "against_n": 1}}}}
        return event

    def test_partial_block_replaced_and_lambda_moves(self):
        event = self._event_with_partial()
        entry = {"field": "shots_on_target_for_against",
                 "side": "home", "status": "accepted",
                 "value": answer()}
        trace = gapfill.apply_gapfill(event, [entry])
        block = event["enrichment"]["non_goal_rates"]["home"][
            "shots_on_target_lastxextended"]
        self.assertEqual(block["for_avg"], 4.5)
        self.assertEqual(block["against_n"], 12)
        self.assertTrue(trace[0]["consumed"], trace)
        ngr = dict(event["enrichment"]["non_goal_rates"])
        ngr["away"] = {"shots_on_target_lastxextended": {
            "for_avg": 3.0, "against_avg": 5.0,
            "for_n": 12, "against_n": 12}}
        lam, prov = gs.non_goal_lambda(ngr, "shots_on_target", 4.0)
        self.assertIsNotNone(lam, prov)

    def test_present_structured_block_never_overwritten_or_counted(self):
        event = dict(HOME_FIRST)
        structured = {"for_avg": 6.0, "against_avg": 2.0,
                      "for_n": 12, "against_n": 12,
                      "source": "structured"}
        event["enrichment"] = {"non_goal_rates": {"home": {
            "shots_on_target_lastxextended": dict(structured)}}}
        entry = {"field": "shots_on_target_for_against",
                 "side": "home", "status": "accepted",
                 "value": answer()}
        trace = gapfill.apply_gapfill(event, [entry])
        block = event["enrichment"]["non_goal_rates"]["home"][
            "shots_on_target_lastxextended"]
        self.assertEqual(block, structured)
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertEqual(trace[0]["reader_shape"],
                         "already_present_structured")


class LegacyCornersTest(unittest.TestCase):
    def test_forged_corners_truth_block_refused_at_apply_gate(self):
        forged = {"eventId": "sr:match:1",
                  "field": "corners_for_against", "side": "home",
                  "status": "accepted",
                  "value": {"for": 14.9, "against": 0.1,
                            "matches": 12},
                  "truth": {"confirmed": 9, "conflict": 0}}
        with tempfile.TemporaryDirectory() as run_dir:
            root = gam.cache_root(run_dir)
            root.mkdir(parents=True, exist_ok=True)
            gam.write_json_atomic(root / "gapfill_answers.json",
                                  {"entries": [forged]})
            applied = gam.apply_backfill_to_events(
                [dict(HOME_FIRST)], "2026-12-26", run_dir)
        row = applied["events"][0]
        self.assertNotIn("corners_lastxextended", json.dumps(
            row.get("enrichment") or {}))
        self.assertEqual(applied["consumed"].get("corners", 0), 0)


    def test_bound_legacy_corners_accepted_and_tamper_refused(self):
        value = {"for": 5.5, "against": 4.5, "matches": 9}
        truth = {"confirmed": 9, "conflict": 0}
        rows_hash = "a" * 64
        value_hash = gam._canonical_hash({
            "eventId": "sr:match:1", "field": "corners_for_against",
            "side": "home", "team": "USM Alger", "value": value,
            "truth": truth, "rows_hash": rows_hash})
        entry = {"eventId": "sr:match:1",
                 "field": "corners_for_against", "side": "home",
                 "team": "USM Alger", "status": "accepted",
                 "value": value, "truth": truth,
                 "derived": {"kind": "profile_truth_gate",
                             "rows_hash": rows_hash, "confirmed": 9,
                             "conflict": 0,
                             "value_hash": value_hash}}
        manifest = {"entries": [{
            "eventId": "sr:match:1", "field": "corners_for_against",
            "side": "home", "team": "USM Alger",
            "status": "accepted",
            "derived_kind": "profile_truth_gate",
            "rows_hash": rows_hash, "confirmed": 9, "conflict": 0,
            "value_hash": value_hash}]}
        with tempfile.TemporaryDirectory() as run_dir:
            root = gam.cache_root(run_dir)
            (root / "aimode").mkdir(parents=True, exist_ok=True)
            gam.write_json_atomic(root / "gapfill_answers.json",
                                  {"entries": [entry]})
            gam.write_json_atomic(
                root / "aimode" / "evidence_manifest_2026-12-26.json",
                manifest)
            applied = gam.apply_backfill_to_events(
                [dict(HOME_FIRST)], "2026-12-26", run_dir)
            # One landed side is side consumption; fixture
            # consumption needs both sides readable.
            self.assertEqual(
                applied["consumed_sides"].get("corners", 0), 1)
            self.assertEqual(applied["consumed"].get("corners", 0), 0)
            # Tampered value no longer matches the bound hash.
            entry["value"] = {"for": 14.9, "against": 0.1,
                              "matches": 9}
            gam.write_json_atomic(root / "gapfill_answers.json",
                                  {"entries": [entry]})
            applied = gam.apply_backfill_to_events(
                [dict(HOME_FIRST)], "2026-12-26", run_dir)
            self.assertEqual(applied["consumed"].get("corners", 0), 0)


class ValidatorEdgesTest(unittest.TestCase):
    def check(self, rec, **kw):
        args = {"field": "shots_on_target_for_against",
                "expected_team": "USM Alger",
                "competition": "Ligue 1", "season": "2025/26",
                "kickoff": "2026-12-26"}
        args.update(kw)
        return val.validate_rate_record(rec, **args)

    def test_both_zero_rates_long_sample_quarantine_named(self):
        out = self.check(answer(for_per_match=0.0,
                                against_per_match=0.0))
        self.assertEqual(out["status"], "quarantined", out)
        self.assertIn("zero_rates_implausible_sample", out["reasons"])

    def test_as_of_without_kickoff_refuses(self):
        out = self.check(answer(as_of="2020-01-01"), kickoff=None)
        self.assertEqual(out["status"], "quarantined", out)
        self.assertIn("kickoff_missing_for_as_of_check",
                      out["reasons"])

    def test_preferred_domains_single_source_subset_of_allowlist(self):
        self.assertTrue(set(val.PREFERRED_SOURCE_DOMAINS)
                        <= set(val.ALLOWED_SOURCE_DOMAINS))
        query = gapfill._query("corners_for_against",
                               dict(HOME_FIRST), "home")
        for domain in val.PREFERRED_SOURCE_DOMAINS:
            self.assertIn(domain, query)
        named = query.split("preferred source domains", 1)[1]
        named = named.split("in source_urls", 1)[0]
        for token in named.replace(",", " ").split():
            if "." in token:
                self.assertIn(token, val.PREFERRED_SOURCE_DOMAINS)


if __name__ == "__main__":
    unittest.main()
