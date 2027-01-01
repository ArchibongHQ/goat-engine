#!/usr/bin/env python3
"""Review findings 1-4 and 22: census truth and release gate."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_consumption_census as acc  # noqa: E402
import build_report  # noqa: E402
import google_ai_mode as gam  # noqa: E402


def codes(census):
    return [a["code"] for a in census["alarms"]]


class CensusTruthTest(unittest.TestCase):
    def test_partial_consumption_alarms_on_defect_count(self):
        for joined, consumed in ((1, 1), (50, 1)):
            census = acc.build_aimode_consumption_census(summary={
                "xg": {"teams": 50, "gap": 50, "queried": 50,
                       "answered": 50, "parsed": 50, "accepted": 50,
                       "joined": joined, "consumed": consumed}})
            self.assertFalse(census["passed"], census)
            self.assertTrue(codes(census), census["alarms"])
            field = census["fields"][0]
            self.assertGreater(field["defect_missing"], 0)

    def test_lawful_reason_explains_partial_without_silence(self):
        records = [
            {"field": "expected_goals", "unit_id": "A", "eventId": "1",
             "denominator_type": "teams", "gap_before": 1, "queried": 1,
             "answered": 1, "parsed": 1, "accepted": 1,
             "joined_bucket": 1, "consumed": 1},
            {"field": "expected_goals", "unit_id": "B", "eventId": "1",
             "denominator_type": "teams", "gap_before": 1, "queried": 1,
             "answered": 1, "parsed": 1, "accepted": 1,
             "joined_bucket": 1, "consumed": 1},
            {"field": "expected_goals", "unit_id": "C", "eventId": "2",
             "denominator_type": "teams", "gap_before": 1, "queried": 1,
             "answered": 1, "parsed": 1, "accepted": 1,
             "joined_bucket": 0, "consumed": 0,
             "lawful_not_joined_reason": "truth_quarantine",
             "lawful_not_joined_count": 1},
        ]
        proof = [{"eventId": "1", "home": "A", "away": "B",
                  "xg": {side: {"xgf": 1.4, "xga": 1.1,
                                "src": "google_ai",
                                "kind": "proxy", "weight": 0.5,
                                "measured": False}
                         for side in ("home", "away")}}]
        census = acc.build_aimode_consumption_census(
            records=records, events=proof)
        self.assertTrue(census["passed"], census["alarms"])
        field = census["fields"][0]
        self.assertEqual(field["lawful_missing"], 1)
        self.assertEqual(field["defect_missing"], 0)
        self.assertIn("truth_quarantine",
                      field["still_missing_reasons"])

    def test_explicit_subset_cannot_hide_collector_summary(self):
        records = [{"field": "expected_goals", "unit_id": "A",
                    "eventId": "1", "denominator_type": "teams",
                    "gap_before": 1, "queried": 1, "answered": 1,
                    "parsed": 1, "accepted": 1, "joined_bucket": 1,
                    "consumed": 1}]
        census = acc.build_aimode_consumption_census(
            records=records,
            summary={"consumption_records": records,
                     "xg": {"teams": 10, "gap": 10, "queried": 10,
                            "answered": 10, "parsed": 10,
                            "accepted": 10, "joined": 10,
                            "consumed": 0}})
        self.assertFalse(census["passed"])
        self.assertIn("aimode_summary_records_mismatch", codes(census))

    def test_all_gap_fields_and_explicit_denominators(self):
        summary = {"census": {}}
        expected = {
            "corners": ("corners", "teams", 20),
            "halves": ("halves", "sides", 18),
            "clean_sheet": ("clean_sheet", "sides", 16),
            "btts": ("btts", "fixtures", 9),
            "home_away_splits": ("home_away_splits", "sides", 14),
            "rest_congestion": ("rest_congestion", "sides", 12),
            "lineups_availability": (
                "lineups_availability", "fixtures", 8),
        }
        for key, (_field, denominator_type, denominator) in \
                expected.items():
            summary["census"]["aimode_" + key] = {
                "denominator": denominator,
                "denominator_type": denominator_type,
                "gap_before": denominator, "queried": 1,
                "answered": 1, "parsed": 1, "accepted": 1,
                "joined": 1, "consumed": 1}
        census = acc.build_aimode_consumption_census(summary=summary)
        by_field = {f["field"]: f for f in census["fields"]}
        self.assertEqual(set(by_field),
                         {v[0] for v in expected.values()})
        for field, denominator_type, denominator in expected.values():
            self.assertEqual(by_field[field]["denominator"], denominator)
            self.assertEqual(by_field[field]["denominator_type"],
                             denominator_type)
        self.assertTrue(census["passed"], census["alarms"])

    def test_corners_summary_and_missing_denominator_alarm(self):
        census = acc.build_aimode_consumption_census(summary={
            "census": {"aimode_corners": {
                "denominator": 20, "denominator_type": "teams",
                "gap_before": 20, "queried": 10, "answered": 10,
                "parsed": 10, "accepted": 10, "joined": 10,
                "consumed": 0}}})
        self.assertFalse(census["passed"])
        self.assertIn("aimode_answered_not_consumed", codes(census))

        missing = acc.build_aimode_consumption_census(summary={
            "census": {"aimode_corners": {
                "gap_before": 10, "queried": 10, "answered": 10,
                "parsed": 10, "accepted": 10, "joined": 10,
                "consumed": 10}}})
        self.assertFalse(missing["passed"])
        self.assertIn("aimode_denominator_missing", codes(missing))
        self.assertEqual(missing["fields"][0]["denominator"], 0)

    def test_xg_denominator_is_summary_sides_not_unique_names(self):
        verdicts = [{"eventId": "1", "home": "A", "away": "B"},
                    {"eventId": "2", "home": "A", "away": "B"}]
        census = acc.build_aimode_consumption_census(
            verdicts=verdicts,
            summary={"xg": {"teams": 112, "gap": 112, "queried": 1,
                            "answered": 1, "parsed": 1, "accepted": 1,
                            "joined": 1, "consumed": 1}})
        self.assertEqual(census["fields"][0]["denominator"], 112)


class StampTruthTest(unittest.TestCase):
    def test_landed_referee_and_none_injuries_are_not_consumed(self):
        records = [
            {"field": "referee", "eventId": "1", "unit_id": "1",
             "accepted": 1, "value": "Ref One"},
            {"field": "injuries", "eventId": "1", "unit_id": "1",
             "accepted": 1, "value": "none_reported"},
            {"field": "expected_goals", "eventId": "1",
             "unit_id": "Alpha", "team": "Alpha", "accepted": 1},
        ]
        events = [{"eventId": "1", "home": "Alpha", "away": "Beta",
                   "backfill_fields": ["referee", "injuries", "xg"],
                   "referee": {"name": "Ref One"},
                   "injuries": {"status": "none_reported",
                                "home": {"missing_usual_starters": None},
                                "away": {"missing_usual_starters": None}},
                   "xg": {"home": {"xgf": 1.6, "xga": 1.0, "src": "google_ai", "kind": "proxy", "weight": 0.5, "measured": False}}}]
        stamped = gam.stamp_consumption_records(records, events)
        by_field = {r["field"]: r for r in stamped}
        self.assertEqual(by_field["referee"]["joined_bucket"], 1)
        self.assertEqual(by_field["referee"]["consumed"], 0)
        self.assertEqual(by_field["referee"]["identity_present"], 1)
        self.assertEqual(by_field["referee"]["card_rate_consumed"], 0)
        self.assertEqual(by_field["injuries"]["joined_bucket"], 1)
        self.assertEqual(by_field["injuries"]["consumed"], 0)
        self.assertEqual(by_field["injuries"]["availability_consumed"], 0)
        self.assertIn("evidence_only",
                      by_field["injuries"]["lawful_not_consumed_reason"])
        self.assertEqual(by_field["expected_goals"]["joined_bucket"], 1)
        self.assertEqual(by_field["expected_goals"]["consumed"], 0)

    def test_reader_stamp_is_the_consumption_proof(self):
        records = [{"field": "expected_goals", "eventId": "1",
                    "unit_id": "Alpha", "team": "Alpha", "accepted": 1,
                    "generation_id": "g1"}]
        events = [{"eventId": "1", "home": "Alpha", "away": "Beta",
                   "backfill_fields": ["xg"],
                   "xg": {"home": {"xgf": 1.6, "xga": 1.0,
                                   "src": "google_ai",
                                   "kind": "proxy", "weight": 0.5,
                                   "measured": False}}}]
        verdicts = [{"eventId": "1", "generation_id": "g1",
                     "xg_kind": "proxy", "xg_src": "google_ai",
                     "xg_home_source": "google_ai",
                     "xg_w_home": 0.5}]
        stamped = gam.stamp_consumption_records(
            records, events, verdicts=verdicts)
        self.assertEqual(stamped[0]["consumed"], 1)
        self.assertEqual(stamped[0]["consumed_verdict"], 1)


class RealCallerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_base = build_report.BASE
        build_report.BASE = self.tmp.name
        self.addCleanup(setattr, build_report, "BASE", self.old_base)

    def write(self, name, payload):
        with open(os.path.join(self.tmp.name, name), "w",
                  encoding="utf-8") as fh:
            if isinstance(payload, str):
                fh.write(payload)
            else:
                json.dump(payload, fh)

    def test_real_caller_answered10_accepted10_consumed0_fails(self):
        self.write("google_ai_mode.json", {
            "xg": {"teams": 10, "gap": 10, "queried": 10,
                   "answered": 10, "parsed": 10, "accepted": 10,
                   "joined": 10, "consumed": 0},
            "consumption_records": []})
        self.write("events_backfilled.json", [])
        with self.assertRaises(SystemExit) as ctx:
            build_report._run_release_gate(
                [{"eventId": "1", "home": "A", "away": "B",
                  "verdict": "NO_BET"}], [])
        self.assertIn("aimode_consumption_census", str(ctx.exception))
        with open(os.path.join(self.tmp.name, "release_gate.json"),
                  encoding="utf-8") as fh:
            gate = json.load(fh)
        check = gate["checks"]["aimode_consumption_census"]
        self.assertFalse(check["passed"])
        self.assertTrue(any("aimode_answered_not_consumed" in f
                            for f in check["failures"]), check)

    def test_real_caller_corrupt_summary_fails_closed(self):
        self.write("google_ai_mode.json", "{not json")
        self.write("events_backfilled.json", [
            {"eventId": "1", "backfill_fields": ["xg"]}])
        with self.assertRaises(SystemExit) as ctx:
            build_report._run_release_gate(
                [{"eventId": "1", "home": "A", "away": "B",
                  "verdict": "NO_BET"}], [])
        self.assertIn("aimode_consumption_census", str(ctx.exception))

    def test_real_caller_backfill_claim_without_summary_fails(self):
        self.write("events_backfilled.json", [
            {"eventId": "1", "backfill_fields": ["xg"]}])
        with self.assertRaises(SystemExit) as ctx:
            build_report._run_release_gate(
                [{"eventId": "1", "home": "A", "away": "B",
                  "verdict": "NO_BET"}], [])
        self.assertIn("aimode_consumption_census", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
