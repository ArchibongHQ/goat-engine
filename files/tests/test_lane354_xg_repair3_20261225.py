"""Lane 354: lane 345 re-review Medium 1 to 3 repairs.

Medium 1 writer per-match mirror matches lambda sample and
against-average quarantine. Medium 2 structured governing clean
sheets and both-teams-to-score rate earn no credit and write no
split mirror. Medium 3 equal rate figures need a bound requery
record or bound derived record at apply; legacy equal and a
self-asserted flag alone quarantine by name.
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


def rows(for_vals, against_vals, stem="shots_on_target"):
    out = []
    for i in range(max(len(for_vals), len(against_vals))):
        row = {"usable": True, "excluded_families": []}
        if i < len(for_vals):
            row[stem + "_for"] = for_vals[i]
        if i < len(against_vals):
            row[stem + "_against"] = against_vals[i]
        out.append(row)
    return out


class PerMatchMirrorTest(unittest.TestCase):
    def test_for_five_against_one_falls_through_to_accepted(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "per_match": rows([9.0] * 5, [9.0])}}}
        lam_before, prov_before = gs.non_goal_lambda(
            {"home": event["enrichment"]["non_goal_rates"]["home"],
             "away": {"per_match": rows([3.0] * 5, [3.0] * 5)}},
            "shots_on_target", 4.0)
        self.assertIsNone(lam_before, prov_before)
        entry = {"field": "shots_on_target_for_against",
                 "side": "home", "status": "accepted",
                 "value": answer()}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["consumed"], trace)
        self.assertTrue(trace[0]["joined"], trace)
        ngr = copy.deepcopy(event["enrichment"]["non_goal_rates"])
        ngr["away"] = {"per_match": rows([3.0] * 5, [3.0] * 5)}
        lam, prov = gs.non_goal_lambda(ngr, "shots_on_target", 4.0)
        self.assertIsNotNone(lam, prov)
        self.assertEqual(prov["home"],
                         "shots_on_target_lastxextended")

    def test_corners_against_average_above_15_quarantines_source(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "per_match": rows([5.0] * 5, [20.0] * 5,
                              stem="corners")}}}
        entry = {"field": "corners_for_against", "side": "home",
                 "status": "accepted",
                 "value": answer(for_per_match=5.5,
                                 against_per_match=4.5)}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["consumed"], trace)
        ngr = copy.deepcopy(event["enrichment"]["non_goal_rates"])
        ngr["away"] = {"corners_lastxextended": {
            "for_avg": 4.0, "against_avg": 6.0,
            "for_n": 12, "against_n": 12}}
        lam, prov = gs.non_goal_lambda(ngr, "corners", 5.0)
        self.assertIsNotNone(lam, prov)
        self.assertEqual(prov["home"], "corners_lastxextended")

    def test_balanced_per_match_still_governs(self):
        event = dict(EVENT)
        event["enrichment"] = {"non_goal_rates": {"home": {
            "per_match": rows([9.0] * 5, [8.0] * 5)}}}
        entry = {"field": "shots_on_target_for_against",
                 "side": "home", "status": "accepted",
                 "value": answer()}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertEqual(trace[0]["reader_shape"],
                         "already_present_structured")


class StructuredGoverningRateTest(unittest.TestCase):
    def test_clean_sheets_structured_rate_no_credit_no_mirror(self):
        event = dict(EVENT)
        event["oracle_stats"] = {"scoringConceding": {"home": {
            "clean_sheet_rate": 0.9}}}
        entry = {"field": "clean_sheets", "side": "home",
                 "status": "accepted",
                 "value": {"clean_sheet_rate": 0.2, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertFalse(trace[0]["joined"], trace)
        self.assertEqual(trace[0]["written_to"], [], trace)
        self.assertEqual(
            trace[0].get("governing_reader"),
            "oracle_stats.scoringConceding.home.clean_sheet_rate")
        self.assertEqual(event["oracle_stats"]["scoringConceding"]
                         ["home"], {"clean_sheet_rate": 0.9})
        self.assertNotIn("clean_sheets",
                         event.get("enrichment") or {})
        self.assertNotIn("home", (event.get("gapfill") or {})
                         .get("clean_sheets") or {})

    def test_btts_scoring_structured_no_overunder_split(self):
        event = dict(EVENT)
        event["oracle_stats"] = {"scoringConceding": {"home": {
            "btts_rate": 0.9, "matches": 10}}}
        entry = {"field": "btts_rate", "side": "home",
                 "status": "accepted",
                 "value": {"btts_rate": 0.2, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertFalse(trace[0]["joined"], trace)
        self.assertEqual(trace[0]["written_to"], [], trace)
        self.assertEqual(
            trace[0].get("governing_reader"),
            "oracle_stats.scoringConceding.home.btts_rate")
        self.assertNotIn("home", event["oracle_stats"]
                         .get("overunder") or {})
        self.assertNotIn("btts_rate", event.get("enrichment") or {})

    def test_btts_overunder_structured_governs(self):
        event = dict(EVENT)
        event["oracle_stats"] = {"overunder": {"home": {
            "btts_rate": 0.9, "matches": 10}}}
        entry = {"field": "btts_rate", "side": "home",
                 "status": "accepted",
                 "value": {"btts_rate": 0.2, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertFalse(trace[0]["consumed"], trace)
        self.assertEqual(
            trace[0].get("governing_reader"),
            "oracle_stats.overunder.home.btts_rate")
        self.assertNotIn("home", event["oracle_stats"]
                         .get("scoringConceding") or {})
        self.assertNotIn("btts_rate", event.get("enrichment") or {})

    def test_btts_own_mirrors_update_together(self):
        event = dict(EVENT)
        own = {"btts_rate": 0.9, "matches": 10,
               "source": gapfill.SOURCE}
        event["oracle_stats"] = {
            "scoringConceding": {"home": dict(own)},
            "overunder": {"home": dict(own)}}
        event["enrichment"] = {"btts_rate": {"home": dict(own)}}
        entry = {"field": "btts_rate", "side": "home",
                 "status": "accepted",
                 "value": {"btts_rate": 0.2, "matches": 12}}
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["consumed"], trace)
        for block in (event["oracle_stats"]["scoringConceding"]
                      ["home"],
                      event["oracle_stats"]["overunder"]["home"],
                      event["enrichment"]["btts_rate"]["home"]):
            self.assertEqual(block["btts_rate"], 0.2, block)
            self.assertEqual(block["matches"], 12, block)


class EqualBindingTest(unittest.TestCase):
    def _entry(self, value, audit=None):
        entry = {"eventId": "sr:match:1",
                 "field": "shots_on_target_for_against",
                 "side": "home", "status": "accepted",
                 "value": value}
        if audit is not None:
            entry["audit"] = audit
        return entry

    def test_legacy_equal_absent_binding_quarantines(self):
        event = dict(EVENT)
        value = {"team": "USM Alger", "matches_sample": 12,
                 "for_per_match": 4.5, "against_per_match": 4.5,
                 "basis": "measured"}
        trace = gapfill.apply_gapfill(event, [self._entry(value)])
        self.assertEqual(trace[0]["status"], "quarantined", trace)
        self.assertIn("equal_for_against_binding_missing",
                      trace[0].get("quarantine_reasons") or [])
        self.assertFalse(trace[0]["consumed"], trace)

    def test_proof_flag_without_first_hash_quarantines(self):
        event = dict(EVENT)
        value = answer(for_per_match=4.5, against_per_match=4.5)
        audit = {"validator": "accepted", "source_urls": [URL],
                 "equal_copy_requery_confirmed": True}
        trace = gapfill.apply_gapfill(
            event, [self._entry(value, audit)])
        self.assertEqual(trace[0]["status"], "quarantined", trace)
        self.assertIn("equal_for_against_binding_missing",
                      trace[0].get("quarantine_reasons") or [])

    def test_flag_and_first_hash_without_record_quarantines(self):
        event = dict(EVENT)
        value = answer(for_per_match=4.5, against_per_match=4.5)
        audit = {"validator": "accepted", "source_urls": [URL],
                 "answer_hash": "b" * 64,
                 "equal_copy_requery_confirmed": True,
                 "equal_copy_first_answer_hash": "a" * 64}
        trace = gapfill.apply_gapfill(
            event, [self._entry(value, audit)])
        self.assertEqual(trace[0]["status"], "quarantined", trace)
        self.assertIn("equal_for_against_binding_missing",
                      trace[0].get("quarantine_reasons") or [])

    def test_collector_bound_repeated_equal_consumes(self):
        event = dict(EVENT)
        equal = answer(for_per_match=4.5, against_per_match=4.5)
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
            return json.dumps(equal)

        with tempfile.TemporaryDirectory() as run_dir:
            gam.collect_rate_fields([dict(event)], "2026-12-26",
                                    run_dir,
                                    ask_routes=[("cloud", ask)])
            doc = json.loads((gam.cache_root(run_dir)
                              / "gapfill_answers.json").read_text())
            applied = gam.apply_backfill_to_events(
                [dict(event)], "2026-12-26", run_dir)
        usm = [e for e in doc["entries"]
               if e["field"] == "shots_on_target_for_against"
               and e["side"] == "home"]
        self.assertEqual(len(usm), 1, doc)
        record = usm[0]["audit"].get("equal_copy_requery") or {}
        self.assertEqual(record.get("kind"), "equal_copy_requery",
                         usm)
        self.assertEqual(len(record.get("first_answer_hash") or ""),
                         64, usm)
        self.assertEqual(len(record.get("value_hash") or ""), 64,
                         usm)
        trace = [t for t in applied["events"][0].get(
            "gapfill_trace") or []
            if t["field"] == "shots_on_target_for_against"
            and t["side"] == "home"]
        self.assertTrue(trace and trace[0]["consumed"], trace)

    def test_derived_equal_with_binding_consumes(self):
        value = {"for": 5.5, "against": 5.5, "matches": 9}
        truth = {"confirmed": 9, "conflict": 0}
        rows_hash = "a" * 64
        value_hash = gam._canonical_hash({
            "eventId": "sr:match:1",
            "field": "corners_for_against", "side": "home",
            "team": "USM Alger", "value": value, "truth": truth,
            "rows_hash": rows_hash})
        entry = {"eventId": "sr:match:1",
                 "field": "corners_for_against", "side": "home",
                 "status": "accepted", "team": "USM Alger",
                 "value": value, "truth": truth,
                 "derived": {"kind": "profile_truth_gate",
                             "rows_hash": rows_hash,
                             "confirmed": 9, "conflict": 0,
                             "value_hash": value_hash}}
        manifest = {"entries": [{
            "eventId": "sr:match:1",
            "field": "corners_for_against", "side": "home",
            "team": "USM Alger", "status": "accepted",
            "derived_kind": "profile_truth_gate",
            "rows_hash": rows_hash, "confirmed": 9,
            "conflict": 0, "value_hash": value_hash}]}
        with tempfile.TemporaryDirectory() as run_dir:
            root = gam.cache_root(run_dir)
            (root / "aimode").mkdir(parents=True, exist_ok=True)
            gam.write_json_atomic(root / "gapfill_answers.json",
                                  {"entries": [entry]})
            gam.write_json_atomic(
                root / "aimode"
                / "evidence_manifest_2026-12-26.json", manifest)
            applied = gam.apply_backfill_to_events(
                [dict(EVENT)], "2026-12-26", run_dir)
        # One landed side is side consumption; fixture
        # consumption needs both sides readable.
        self.assertEqual(
            applied["consumed_sides"].get("corners", 0), 1,
            applied["consumed_sides"])
        self.assertEqual(applied["consumed"].get("corners", 0), 0)


if __name__ == "__main__":
    unittest.main()
