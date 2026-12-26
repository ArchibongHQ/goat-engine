"""Lane 315: lane 288 re-review repairs on the rate path.

High 1 consumed credit only where the accepted value is the source
the reader picks. High 2 derived binding generalised to halves,
clean sheets, both-teams-to-score rate and splits. Medium 3 manifest
team and counts exact, matches tied to confirmed. Medium 4 dedupe
identity carries competition and season. Medium 5 missing kickoff
consistent collect to apply with named quarantine reason. Medium 6
consumed units labelled, side count beside fixture count, shots and
big chances trace joined not consumed. Low 7 event_sides read first.
Low 8 recent mirror and lambda block agree on one governing source.
Group C: C1 allowlist named domains only after per-domain terms,
quarantine measured first live. C2 corrected: equal rates alone
trigger exact-copy quarantine and one requery, repeated equal
accepts. C3 both-zero sample ten or more kept.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as gapfill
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


def sot_entry(value=None):
    return {"field": "shots_on_target_for_against", "side": "home",
            "status": "accepted", "value": value or answer()}


def per_match_rows(n, value=9.0, usable=True, excluded=None):
    return [{"usable": usable, "shots_on_target_for": value,
             "shots_on_target_against": value,
             "corners_for": value, "corners_against": value,
             "excluded_families": excluded or []}
            for _ in range(n)]


class ConsumedReaderSourceTest(unittest.TestCase):
    def test_earlier_own_block_different_rates_updates_reader(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "shots_on_target_lastxextended": {
                "for_avg": 9.9, "against_avg": 8.8, "for_n": 12,
                "against_n": 12, "source": gapfill.SOURCE}}}}
        trace = gapfill.apply_gapfill(event, [sot_entry()])
        block = event["enrichment"]["non_goal_rates"]["home"][
            "shots_on_target_lastxextended"]
        # Either the reader updates to the accepted value and
        # consumed is true, or consumed is false. Never consumed
        # true while the lambda still reads the old rates.
        if trace[0]["consumed"]:
            self.assertEqual(block["for_avg"], 4.5, trace)
        self.assertEqual(block["for_avg"], 4.5, trace)
        self.assertTrue(trace[0]["consumed"], trace)

    def test_partial_beside_usable_per_match_not_consumed(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "per_match": per_match_rows(5),
            "shots_on_target_lastxextended": {
                "for_avg": 9.9, "against_avg": 8.8,
                "for_n": 9, "against_n": 1}}}}
        ngr_before = copy.deepcopy(
            event["enrichment"]["non_goal_rates"])
        ngr_before["away"] = {"per_match": per_match_rows(5, 3.0)}
        lam_before, prov_before = gs.non_goal_lambda(
            ngr_before, "shots_on_target", 4.0)
        trace = gapfill.apply_gapfill(event, [sot_entry()])
        ngr_after = copy.deepcopy(
            event["enrichment"]["non_goal_rates"])
        ngr_after["away"] = {"per_match": per_match_rows(5, 3.0)}
        lam_after, prov_after = gs.non_goal_lambda(
            ngr_after, "shots_on_target", 4.0)
        self.assertEqual(prov_before["home"], "per_match_last5")
        self.assertEqual(lam_before, lam_after)
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertEqual(trace[0]["reader_shape"],
                         "already_present_structured")

    def test_unusable_per_match_rows_do_not_block_accepted(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "per_match": per_match_rows(5, usable=False)}}}
        trace = gapfill.apply_gapfill(event, [sot_entry()])
        self.assertTrue(trace[0]["consumed"], trace)
        ngr = copy.deepcopy(event["enrichment"]["non_goal_rates"])
        ngr["away"] = {"shots_on_target_lastxextended": {
            "for_avg": 3.0, "against_avg": 5.0,
            "for_n": 12, "against_n": 12}}
        lam, prov = gs.non_goal_lambda(ngr, "shots_on_target", 4.0)
        self.assertIsNotNone(lam, prov)
        self.assertEqual(prov["home"],
                         "shots_on_target_lastxextended")

    def test_excluded_corners_rows_do_not_block_accepted(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "per_match": per_match_rows(5, excluded=["corners"])}}}
        entry = {"field": "corners_for_against", "side": "home",
                 "status": "accepted", "value": answer(
                     for_per_match=5.5, against_per_match=4.5)}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["consumed"], trace)

    def test_halves_beside_present_structured_not_consumed(self):
        event = dict(EVENT)
        structured = {"avg_1h_goals_for": 0.8,
                      "avg_1h_goals_against": 0.6,
                      "avg_2h_goals_for": 0.9,
                      "avg_2h_goals_against": 0.7, "matches": 12,
                      "source": "structured"}
        event["enrichment"] = {"goal_timing_halves": {
            "home": dict(structured)}}
        event["oracle_stats"] = {"seasonHalves": {
            "home": dict(structured)}}
        entry = {"field": "halves", "side": "home",
                 "status": "accepted",
                 "value": {"avg_1h_goals_for": 1.4,
                           "avg_1h_goals_against": 0.2,
                           "avg_2h_goals_for": 1.1,
                           "avg_2h_goals_against": 0.3,
                           "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertEqual(
            event["enrichment"]["goal_timing_halves"]["home"],
            structured)
        self.assertNotIn("home",
                         (event.get("gapfill") or {}).get(
                             "halves") or {})

    def test_recent_mirror_structured_governs_both_readers(self):
        event = dict(EVENT)
        event["oracle_stats"] = {"recentShotsOnTarget": {"home": {
            "for": 6.0, "against": 2.0, "matches": 12,
            "source": "structured"}}}
        trace = gapfill.apply_gapfill(event, [sot_entry()])
        self.assertFalse(trace[0]["consumed"], trace)
        ngr = (event.get("enrichment") or {}).get(
            "non_goal_rates") or {}
        self.assertNotIn("shots_on_target_lastxextended",
                         ngr.get("home") or {})

    def test_shots_trace_joined_not_consumed(self):
        event = dict(EVENT)
        entry = {"field": "shots_for_against", "side": "home",
                 "status": "accepted", "value": answer(
                     for_per_match=12.0, against_per_match=9.0)}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertTrue(trace[0].get("joined"), trace)


def derived_entry(field, value, team="USM Alger", confirmed=9,
                  manifest_team=None, manifest_confirmed=None,
                  bind=True):
    truth = {"confirmed": confirmed, "conflict": 0}
    rows_hash = "a" * 64
    value_hash = gam._canonical_hash({
        "eventId": "sr:match:1", "field": field, "side": "home",
        "team": team, "value": value, "truth": truth,
        "rows_hash": rows_hash})
    entry = {"eventId": "sr:match:1", "field": field,
             "side": "home", "status": "accepted", "value": value,
             "truth": truth}
    manifest = {"entries": []}
    if bind:
        entry["team"] = team
        entry["derived"] = {
            "kind": "profile_truth_gate", "rows_hash": rows_hash,
            "confirmed": confirmed, "conflict": 0,
            "value_hash": value_hash}
        manifest["entries"].append({
            "eventId": "sr:match:1", "field": field, "side": "home",
            "team": manifest_team if manifest_team is not None
            else team,
            "status": "accepted",
            "derived_kind": "profile_truth_gate",
            "rows_hash": rows_hash,
            "confirmed": (manifest_confirmed
                          if manifest_confirmed is not None
                          else confirmed),
            "conflict": 0, "value_hash": value_hash})
    return entry, manifest


def apply_entries(entries, manifest=None, event=None):
    with tempfile.TemporaryDirectory() as run_dir:
        root = gam.cache_root(run_dir)
        (root / "aimode").mkdir(parents=True, exist_ok=True)
        gam.write_json_atomic(root / "gapfill_answers.json",
                              {"entries": entries})
        gam.write_json_atomic(
            root / "aimode" / "evidence_manifest_2026-12-26.json",
            manifest or {"entries": []})
        return gam.apply_backfill_to_events(
            [event or dict(EVENT)], "2026-12-26", run_dir)


class DerivedBindingTest(unittest.TestCase):
    FORGED = (
        ("halves", {"avg_1h_goals_for": 9, "avg_1h_goals_against": 9,
                    "avg_2h_goals_for": 9,
                    "avg_2h_goals_against": 9, "matches": 12}),
        ("clean_sheets", {"clean_sheet_rate": 0.99, "matches": 12}),
        ("btts_rate", {"btts_rate": 0.99, "matches": 12}),
        ("home_away_splits",
         {"home": {"gf": 9, "ga": 0, "matches": 6},
          "away": {"gf": 9, "ga": 0, "matches": 6},
          "matches": 12}),
    )

    def test_forged_truth_only_refused_per_field(self):
        for field, value in self.FORGED:
            entry, manifest = derived_entry(field, value, bind=False)
            applied = apply_entries([entry], manifest)
            self.assertEqual(
                applied["consumed"].get(field, 0), 0,
                (field, applied["consumed"]))

    def test_bound_derived_accepted_per_field(self):
        good = (
            ("halves", {"avg_1h_goals_for": 0.8,
                        "avg_1h_goals_against": 0.6,
                        "avg_2h_goals_for": 0.9,
                        "avg_2h_goals_against": 0.7, "matches": 9}),
            ("clean_sheets", {"clean_sheet_rate": 0.4,
                              "matches": 9}),
            ("btts_rate", {"btts_rate": 0.5, "matches": 9}),
            ("home_away_splits",
             {"home": {"gf": 1.8, "ga": 0.9, "matches": 5},
              "away": {"gf": 1.2, "ga": 1.4, "matches": 4},
              "matches": 9}),
        )
        for field, value in good:
            entry, manifest = derived_entry(field, value)
            applied = apply_entries([entry], manifest)
            self.assertEqual(
                applied["consumed"].get(field, 0), 1,
                (field, applied["consumed"]))

    def test_absurd_bound_value_refused_by_bounds(self):
        entry, manifest = derived_entry(
            "halves", {"avg_1h_goals_for": 9,
                       "avg_1h_goals_against": 0.6,
                       "avg_2h_goals_for": 0.9,
                       "avg_2h_goals_against": 0.7, "matches": 9})
        applied = apply_entries([entry], manifest)
        self.assertEqual(applied["consumed"].get("halves", 0), 0)

    def test_self_authored_manifest_mismatch_refused(self):
        # Lane 288 Medium 3 probe shape: manifest team and counts
        # mismatched, value matches far above confirmed.
        entry, manifest = derived_entry(
            "corners_for_against",
            {"for": 14.9, "against": 0.1, "matches": 100},
            confirmed=5, manifest_team="Someone Else",
            manifest_confirmed=999)
        applied = apply_entries([entry], manifest)
        self.assertEqual(applied["consumed"].get("corners", 0), 0,
                         applied["consumed"])


class DedupeCompetitionTest(unittest.TestCase):
    def test_league_and_cup_ask_separate_queries_both_accept(self):
        league = dict(EVENT)
        cup = {"eventId": "sr:match:9", "home": "CR Belouizdad",
               "away": "USM Alger", "league": "Algeria Cup",
               "season": "2025/26",
               "kickoff_wat": "2026-12-27T18:00:00+01:00"}
        asked = []

        def ask(query):
            asked.append(query)
            if "shots on target" not in query:
                return None
            if query.startswith("USM Alger") and "Algeria Cup" in query:
                return json.dumps(answer(competition="Algeria Cup"))
            if query.startswith("USM Alger"):
                return json.dumps(answer())
            team = query.split(" (")[0]
            return json.dumps(answer(
                team=team, for_per_match=3.0, against_per_match=5.0,
                competition=("Algeria Cup" if "Algeria Cup" in query
                             else "Ligue 1"),
                source_urls=["https://www.soccerway.com/teams/"
                             "algeria/other/5678/"]))

        events = [league, cup]
        with tempfile.TemporaryDirectory() as run_dir:
            result = gam.collect_rate_fields(
                events, "2026-12-26", run_dir,
                ask_routes=[("cloud", ask)])
            doc = json.loads((gam.cache_root(run_dir)
                              / "gapfill_answers.json").read_text())
        usm_queries = [q for q in asked
                       if q.startswith("USM Alger")
                       and "shots on target" in q]
        self.assertEqual(len(usm_queries), 2, usm_queries)
        usm = [e for e in doc["entries"]
               if e["field"] == "shots_on_target_for_against"
               and e["value"]["team"] == "USM Alger"]
        self.assertEqual(
            {(e["eventId"], e["side"]) for e in usm},
            {("sr:match:1", "home"), ("sr:match:9", "away")}, usm)
        self.assertEqual(result["units"]["queued"],
                         "deduped_queries")
        self.assertEqual(result["queued_deduped_queries"],
                         result["queued"])


class MissingKickoffTest(unittest.TestCase):
    def test_collect_then_apply_without_kickoff_fields(self):
        event = {"eventId": "sr:match:1", "home": "USM Alger",
                 "away": "MC Alger", "league": "Ligue 1",
                 "season": "2025/26"}

        def ask(query):
            if "shots on target" not in query:
                return None
            team = query.split(" (")[0]
            slug = team.lower().replace(" ", "-")
            return json.dumps(answer(
                team=team,
                source_urls=["https://www.soccerway.com/teams/"
                             "algeria/%s/1234/" % slug]))

        with tempfile.TemporaryDirectory() as run_dir:
            gam.collect_rate_fields([dict(event)], "2026-12-26",
                                    run_dir,
                                    ask_routes=[("cloud", ask)])
            applied = gam.apply_backfill_to_events(
                [dict(event)], "2026-12-26", run_dir)
        row = applied["events"][0]
        trace = [t for t in row.get("gapfill_trace") or []
                 if t["field"] == "shots_on_target_for_against"]
        self.assertTrue(trace, row.get("gapfill_trace"))
        self.assertTrue(all(t["consumed"] for t in trace), trace)
        self.assertEqual(
            applied["consumed"]["shots_on_target_for_against"], 1)

    def test_quarantine_trace_names_reason(self):
        event = dict(EVENT)
        entry = sot_entry(answer(as_of="2020-01-01"))
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertEqual(trace[0]["status"], "quarantined")
        self.assertTrue(trace[0].get("quarantine_reasons"), trace)


class UnitsTest(unittest.TestCase):
    def test_census_one_side_landed_lambda_none_not_consumed(self):
        event = dict(EVENT)
        gapfill.apply_gapfill(event, [sot_entry()])
        event["backfill_fields"] = ["shots_on_target_for_against"]
        census = gam.census_fields([event])
        gap = census["gap_fields"]["shots_on_target_for_against"]
        self.assertEqual(gap["joined"], 1, gap)
        self.assertEqual(gap["consumed"], 0, gap)
        self.assertEqual(gap["consumed_sides"], 1, gap)
        self.assertIn("consumed", gap["units"], gap)

    def test_census_both_sides_consumed_fixture(self):
        event = dict(EVENT)
        away = {"field": "shots_on_target_for_against",
                "side": "away", "status": "accepted",
                "value": answer(
                    team="MC Alger", for_per_match=3.0,
                    against_per_match=5.0,
                    source_urls=["https://www.soccerway.com/teams/"
                                 "algeria/mc-alger/5678/"])}
        gapfill.apply_gapfill(event, [sot_entry(), away])
        event["backfill_fields"] = ["shots_on_target_for_against"]
        census = gam.census_fields([event])
        gap = census["gap_fields"]["shots_on_target_for_against"]
        self.assertEqual(gap["consumed"], 1, gap)
        self.assertEqual(gap["consumed_sides"], 2, gap)

    def test_apply_side_count_beside_fixture_count(self):
        entries = []
        for side, team in (("home", "USM Alger"),
                           ("away", "MC Alger")):
            entry, manifest = derived_entry(
                "corners_for_against",
                {"for": 5.5, "against": 4.5, "matches": 9},
                team=team)
            entry["side"] = side
            entry["derived"]["value_hash"] = gam._canonical_hash({
                "eventId": "sr:match:1",
                "field": "corners_for_against", "side": side,
                "team": team, "value": entry["value"],
                "truth": entry["truth"],
                "rows_hash": entry["derived"]["rows_hash"]})
            manifest["entries"][0]["side"] = side
            manifest["entries"][0]["team"] = team
            manifest["entries"][0]["value_hash"] = \
                entry["derived"]["value_hash"]
            entries.append(entry)
            if side == "home":
                full_manifest = manifest
            else:
                full_manifest["entries"] += manifest["entries"]
        applied = apply_entries(entries, full_manifest)
        self.assertEqual(applied["consumed"]["corners"], 1)
        self.assertEqual(
            applied["consumed_sides"]["corners"], 2, applied)


class AmbiguousSideTest(unittest.TestCase):
    def test_event_sides_wins_over_ambiguous_name(self):
        event = {"eventId": "sr:match:1", "home": "Alger",
                 "away": "USM Alger", "league": "Ligue 1",
                 "season": "2025/26",
                 "kickoff_wat": "2026-12-26T18:00:00+01:00"}

        def ask(query):
            if "shots on target" not in query:
                return None
            team = query.split(" (")[0]
            slug = team.lower().replace(" ", "-")
            return json.dumps(answer(
                team=team,
                source_urls=["https://www.soccerway.com/teams/"
                             "algeria/%s/1234/" % slug]))

        with tempfile.TemporaryDirectory() as run_dir:
            gam.collect_rate_fields([dict(event)], "2026-12-26",
                                    run_dir,
                                    ask_routes=[("cloud", ask)])
            doc = json.loads((gam.cache_root(run_dir)
                              / "gapfill_answers.json").read_text())
        usm = [e for e in doc["entries"]
               if e["field"] == "shots_on_target_for_against"
               and e["value"]["team"] == "USM Alger"]
        self.assertEqual([(e["eventId"], e["side"]) for e in usm],
                         [("sr:match:1", "away")], usm)


class EqualCopyRequeryTest(unittest.TestCase):
    """Coordinator correction 15:35 WAT, lane 323 item C2: equal
    for and against rates alone trigger exact-copy quarantine and
    one requery. Repeated equal with allowlisted identity and
    exact team, competition and season accepts. Totals are not
    required before the guard runs."""

    def _collect(self, answers):
        event = dict(EVENT)
        calls = []

        def ask(query):
            if "shots on target" not in query:
                return None
            if "USM Alger" not in query:
                return json.dumps(answer(
                    team="MC Alger", for_per_match=3.0,
                    against_per_match=5.0,
                    source_urls=["https://www.soccerway.com/teams/"
                                 "algeria/mc-alger/5678/"]))
            calls.append(query)
            return json.dumps(answers[min(len(calls) - 1,
                                           len(answers) - 1)])

        with tempfile.TemporaryDirectory() as run_dir:
            result = gam.collect_rate_fields(
                [dict(event)], "2026-12-26", run_dir,
                ask_routes=[("cloud", ask)])
            doc = json.loads((gam.cache_root(run_dir)
                              / "gapfill_answers.json").read_text())
            applied = gam.apply_backfill_to_events(
                [dict(event)], "2026-12-26", run_dir)
        return result, doc, applied, calls

    def test_equal_rates_alone_quarantine_first_sight(self):
        import aimode_validation as val
        verdict = val.validate_rate_record(
            answer(for_per_match=4.5, against_per_match=4.5),
            field="shots_on_target_for_against",
            expected_team="USM Alger", competition="Ligue 1",
            season="2025/26", kickoff="2026-12-26")
        self.assertEqual(verdict["status"], "quarantined", verdict)
        self.assertIn("equal_for_against_exact_copy_requery",
                      verdict["reasons"], verdict)

    def test_repeated_equal_after_one_requery_accepts(self):
        equal = answer(for_per_match=4.5, against_per_match=4.5)
        result, doc, applied, calls = self._collect([equal, equal])
        self.assertEqual(len(calls), 2, calls)
        self.assertEqual(result.get("requeried"), 1, result)
        usm = [e for e in doc["entries"]
               if e["field"] == "shots_on_target_for_against"
               and e["side"] == "home"]
        self.assertEqual(len(usm), 1, doc)
        self.assertTrue(
            usm[0]["audit"].get("equal_copy_requery_confirmed"),
            usm)
        trace = [t for t in applied["events"][0].get(
            "gapfill_trace") or []
            if t["field"] == "shots_on_target_for_against"
            and t["side"] == "home"]
        self.assertTrue(trace and trace[0]["consumed"], trace)

    def test_equal_then_unrepeated_shape_stays_quarantined(self):
        equal = answer(for_per_match=4.5, against_per_match=4.5)
        broken = answer(for_per_match=4.5, against_per_match=4.5,
                        competition="Algeria Cup")
        result, doc, applied, calls = self._collect(
            [equal, broken])
        self.assertEqual(len(calls), 2, calls)
        usm = [e for e in doc["entries"]
               if e["field"] == "shots_on_target_for_against"
               and e["side"] == "home"]
        self.assertEqual(usm, [], doc)
        reasons = [r for row in result.get("quarantine_reasons")
                   or [] for r in row["reasons"]]
        self.assertIn("competition_mismatch", reasons, result)

    def test_both_zero_boundary_sample_ten_kept(self):
        import aimode_validation as val
        verdict = val.validate_rate_record(
            answer(for_per_match=0, against_per_match=0,
                   matches_sample=10),
            field="shots_on_target_for_against",
            expected_team="USM Alger", competition="Ligue 1",
            season="2025/26", kickoff="2026-12-26",
            equal_copy_requery_confirmed=True)
        self.assertEqual(verdict["status"], "quarantined", verdict)
        self.assertIn("zero_rates_implausible_sample",
                      verdict["reasons"], verdict)


if __name__ == "__main__":
    unittest.main()
