"""Lane 423: lane 418 re-review Medium grouping repair.

The Google apply gate accepts entries through the shared
present-key identifier reader. Grouping accepted entries and
finding their row must use that same reader, so event_id only,
exact 0, exact false, string and numeric zero, and None or
blank beside a valid spelling all land on their row instead
of crashing or consuming nothing. Conflicting dual spellings
on entry, row or manifest still consume nothing.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as gapfill
import google_ai_mode as gam

URL = "https://www.soccerway.com/teams/algeria/usm-alger/1234/"
EVENT = {"home": "USM Alger", "away": "MC Alger",
         "league": "Ligue 1", "season": "2025/26",
         "kickoff_wat": "2026-12-26T18:00:00+01:00"}
CANONICAL = {"eventId": "sr:match:1"}


def derived_entry(id_fields):
    value = {"for": 5.5, "against": 5.5, "matches": 9}
    truth = {"confirmed": 9, "conflict": 0}
    rows_hash = "a" * 64
    canonical = gapfill.event_identifier(id_fields)
    if not isinstance(canonical, str):
        canonical = "sr:match:1"
    value_hash = gapfill._canonical_hash({
        "eventId": canonical,
        "field": "corners_for_against", "side": "home",
        "team": "USM Alger", "value": value, "truth": truth,
        "rows_hash": rows_hash})
    entry = dict(id_fields,
                 field="corners_for_against", side="home",
                 status="accepted", team="USM Alger",
                 value=value, truth=truth,
                 derived={"kind": "profile_truth_gate",
                          "rows_hash": rows_hash,
                          "confirmed": 9, "conflict": 0,
                          "value_hash": value_hash})
    manifest_row = dict(id_fields,
                        field="corners_for_against", side="home",
                        team="USM Alger", status="accepted",
                        derived_kind="profile_truth_gate",
                        rows_hash=rows_hash, confirmed=9,
                        conflict=0, value_hash=value_hash)
    return entry, manifest_row


def rate_entry(id_fields):
    value = {"team": "USM Alger", "competition": "Ligue 1",
             "season": "2025/26", "matches_sample": 12,
             "for_per_match": 4.5, "against_per_match": 3.1,
             "basis": "measured", "as_of": "2026-12-24",
             "source_urls": [URL]}
    return dict(id_fields,
                field="shots_on_target_for_against", side="home",
                status="accepted", value=value,
                audit={"validator": "accepted",
                       "source_urls": [URL]})


def apply_case(entry, manifest_row, row_id_fields):
    event = dict(EVENT, **row_id_fields)
    with tempfile.TemporaryDirectory() as run_dir:
        root = gam.cache_root(run_dir)
        (root / "aimode").mkdir(parents=True, exist_ok=True)
        gam.write_json_atomic(root / "gapfill_answers.json",
                              {"entries": [entry]})
        if manifest_row is not None:
            gam.write_json_atomic(
                root / "aimode"
                / "evidence_manifest_2026-12-26.json",
                {"entries": [manifest_row]})
        return gam.apply_backfill_to_events(
            [event], "2026-12-26", run_dir)


LAWFUL = [
    ("canonical", CANONICAL, CANONICAL),
    ("entry event_id only", {"event_id": "sr:match:1"}, CANONICAL),
    ("row event_id only", CANONICAL, {"event_id": "sr:match:1"}),
    ("exact 0", {"eventId": 0}, {"eventId": 0}),
    ("exact false", {"eventId": False}, {"eventId": False}),
    ("entry string 0 row numeric 0",
     {"eventId": "0"}, {"eventId": 0}),
    ("entry numeric 0 row string 0",
     {"eventId": 0}, {"eventId": "0"}),
    ("entry event_id 0 row eventId 0",
     {"event_id": 0}, {"eventId": 0}),
    ("entry None beside valid",
     {"eventId": None, "event_id": "sr:match:1"}, CANONICAL),
    ("entry blank beside valid",
     {"eventId": "", "event_id": "sr:match:1"}, CANONICAL),
    ("row None beside valid", CANONICAL,
     {"eventId": None, "event_id": "sr:match:1"}),
    ("row blank beside valid", CANONICAL,
     {"eventId": "", "event_id": "sr:match:1"}),
]


class GoogleApplyGroupingTest(unittest.TestCase):
    def test_derived_lawful_shapes_consume(self):
        for name, entry_ids, row_ids in LAWFUL:
            with self.subTest(shape=name):
                entry, manifest_row = derived_entry(entry_ids)
                applied = apply_case(entry, manifest_row, row_ids)
                # One landed side is side consumption; fixture
                # consumption needs both sides readable.
                self.assertEqual(
                    applied["consumed_sides"].get("corners", 0), 1,
                    applied["consumed_sides"])
                self.assertEqual(
                    applied["consumed"].get("corners", 0), 0)

    def test_rate_lawful_shapes_consume(self):
        for name, entry_ids, row_ids in LAWFUL:
            with self.subTest(shape=name):
                applied = apply_case(
                    rate_entry(entry_ids), None, row_ids)
                self.assertEqual(
                    applied["consumed"].get(
                        "shots_on_target_for_against", 0), 1,
                    applied["consumed"])

    def test_conflicting_dual_controls_consume_nothing(self):
        dual = {"eventId": "sr:match:1",
                "event_id": "sr:match:999"}
        for name, entry_ids, row_ids, manifest_ids in (
                ("entry dual", dual, CANONICAL, CANONICAL),
                ("row dual", CANONICAL, dual, CANONICAL),
                ("manifest dual", CANONICAL, CANONICAL, dual)):
            with self.subTest(shape=name, kind="derived"):
                entry, manifest_row = derived_entry(entry_ids)
                if manifest_ids is not entry_ids:
                    _entry, manifest_row = derived_entry(
                        manifest_ids)
                applied = apply_case(entry, manifest_row, row_ids)
                self.assertEqual(
                    applied["consumed"].get("corners", 0), 0,
                    applied["consumed"])
        for name, entry_ids, row_ids in (
                ("entry dual", dual, CANONICAL),
                ("row dual", CANONICAL, dual)):
            with self.subTest(shape=name, kind="rate"):
                applied = apply_case(
                    rate_entry(entry_ids), None, row_ids)
                self.assertEqual(
                    applied["consumed"].get(
                        "shots_on_target_for_against", 0), 0,
                    applied["consumed"])


if __name__ == "__main__":
    unittest.main()
