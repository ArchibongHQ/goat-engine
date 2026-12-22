"""Corners pressure-index shadow logging: record-only contract.

Fail-before: corners_pressure_shadow does not exist; the pressure
signal that improved held-out Brier/ROI (hunt 11 Dec) is recorded
nowhere, so the January >=7-held-day retest would have no data.
"""
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import corners_pressure_shadow as sh


def ngr(n=5, home_press=(4.0, 12.0, 20.0), away_press=(2.0, 8.0, 16.0)):
    def side(corners_f, corners_a, press):
        blocked, attempts, throws = press
        return {"matches_with_data": n,
                "per_match": [{"corners_for": corners_f,
                               "corners_against": corners_a,
                               "shots_blocked_for": blocked,
                               "goal_attempts_for": attempts,
                               "throw_ins_for": throws}
                              for _ in range(n)]}
    return {"home": side(6, 4, home_press),
            "away": side(5, 6, away_press)}


MARKETS = {
    "Home Team Total Corners": {"Over 4.5": 1.90, "Under 4.5": 1.90},
    "Away Team Total Corners": {"Over 3.5": 2.00, "Under 3.5": 1.80},
    "Corners - Over/Under": {"Over 8.5": 1.95, "Under 8.5": 1.85,
                             "Over 9.5": 2.40, "Under 9.5": 1.55},
}


class PressureIndexTest(unittest.TestCase):
    def test_formula(self):
        # 4.0 + 0.25*12 + 0.10*20 = 9.0
        self.assertAlmostEqual(sh.pressure_index(ngr(), "home"), 9.0)
        self.assertAlmostEqual(sh.pressure_index(ngr(), "away"), 5.6)

    def test_missing_blocked_is_none_never_invented(self):
        bare = {"home": {"per_match": [{"corners_for": 5}]},
                "away": {"per_match": []}}
        self.assertIsNone(sh.pressure_index(bare, "home"))
        self.assertIsNone(sh.pressure_index(bare, "away"))
        self.assertIsNone(sh.pressure_index(None, "home"))


class ShadowRowsTest(unittest.TestCase):
    def test_rows_record_only_no_selection_fields(self):
        rows = sh.shadow_rows("sr:match:1", MARKETS, ngr())
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertTrue(row["record_only"])
            for banned in ("in_set", "confidence", "calibrated_edge",
                           "selectable", "label", "family"):
                self.assertNotIn(banned, row)

    def test_pressure_moves_mu_toward_pressure_side(self):
        rows = sh.shadow_rows("sr:match:1", MARKETS, ngr())
        home = [r for r in rows
                if r["market"] == "Home Team Total Corners"][0]
        away = [r for r in rows
                if r["market"] == "Away Team Total Corners"][0]
        # home pressure 9.0 > baseline 6.2832 => mu scaled up pre-blend;
        # away 5.6 < baseline => scaled down. Bookie blend dampens but
        # must not reverse the direction.
        self.assertGreater(home["pressure_mu"], home["base_mu"])
        self.assertGreater(home["pressure_raw"], home["base_raw"])
        self.assertLess(away["pressure_mu"], away["base_mu"])
        self.assertLess(away["pressure_raw"], away["base_raw"])

    def test_beta_zero_pressure_equals_base(self):
        rows = sh.shadow_rows("sr:match:1", MARKETS, ngr(), beta=0.0)
        for row in rows:
            self.assertAlmostEqual(row["pressure_mu"], row["base_mu"])
            self.assertAlmostEqual(row["pressure_raw"], row["base_raw"])

    def test_quarantine_and_missing_pressure_empty(self):
        self.assertEqual(sh.shadow_rows("sr:match:1", MARKETS,
                                        ngr(n=2)), [])
        bare = ngr()
        for side in bare.values():
            for row in side["per_match"]:
                del row["shots_blocked_for"]
        self.assertEqual(sh.shadow_rows("sr:match:1", MARKETS, bare), [])
        self.assertEqual(sh.shadow_rows("sr:match:1", {}, ngr()), [])

    def test_dead_leg_fails_closed(self):
        markets = {"Corners - Over/Under": {"Over 8.5": 1.95}}
        self.assertEqual(sh.shadow_rows("sr:match:1", markets, ngr()), [])


class ShadowLogTest(unittest.TestCase):
    def test_write_overwrites_with_meta_header(self):
        rows = sh.shadow_rows("sr:match:1", MARKETS, ngr())
        with tempfile.TemporaryDirectory() as tmp:
            path = sh.write_shadow_log(tmp, rows, date="2026-12-11")
            sh.write_shadow_log(tmp, rows[:1], date="2026-12-11")
            lines = [json.loads(x) for x in open(path)]
        self.assertEqual(lines[0]["kind"], "corners_pressure_shadow")
        self.assertTrue(lines[0]["record_only"])
        self.assertEqual(lines[0]["rows"], 1)  # overwrite, no double
        self.assertEqual(len(lines), 2)


class CornersMarketsTest(unittest.TestCase):
    def test_events_dict_shape_one_entry_per_line(self):
        event = {"odds": {"markets": [
            {"name": "Corners - Over/Under",
             "outcomes": {"Over 8.5": 1.75, "Under 8.5": 2.05}},
            {"name": "Corners - Over/Under",
             "outcomes": {"Over 9.5": 2.40, "Under 9.5": 1.55}},
            {"name": "1X2", "outcomes": {"Home": 2.0}}]}}
        self.assertEqual(
            sh._corners_markets(event),
            {"Corners - Over/Under": {"Over 8.5": 1.75, "Under 8.5": 2.05,
                                      "Over 9.5": 2.40, "Under 9.5": 1.55}})


class RecordOnlyWiringTest(unittest.TestCase):
    def test_only_sidecar_runner_and_staging_name_shadow(self):
        # Live measurement sidecars approved on 20 December 2026 write
        # corners pressure records beside the board and change no
        # pick. Only the merge sidecar runner may call the module,
        # and only the staging list may name its file. Every analysis
        # and selection driver must stay clear of it, so the signal
        # can never reach a pick, a rank, a slip or a booking.
        files_dir = os.path.join(os.path.dirname(__file__), "..")
        allowed = {"corners_pressure_shadow.py", "merge_main.py",
                   "stage_run_chain.py"}
        for name in os.listdir(files_dir):
            if name.endswith(".py") and name not in allowed:
                with open(os.path.join(files_dir, name)) as fh:
                    self.assertNotIn("corners_pressure_shadow", fh.read(),
                                     name)
        with open(os.path.join(files_dir, "merge_main.py")) as fh:
            merge_src = fh.read()
        runner = merge_src.split(
            "def run_live_measurement_sidecars", 1)[1].split(
                "\ndef main", 1)[0]
        self.assertIn("corners_pressure_shadow", runner)
        self.assertEqual(
            merge_src.count("corners_pressure_shadow"),
            runner.count("corners_pressure_shadow"),
            "shadow module named outside the sidecar runner")


if __name__ == "__main__":
    unittest.main()
