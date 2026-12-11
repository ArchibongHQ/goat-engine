"""tests/test_item2_ratify.py — ratification + follow-up tests for ORACLE
import item 2 (RunManifest + typed error taxonomy + idempotency).

Covers the two gaps found by the 1 Dec 2026 ratification probe (see
../patch_01_combined_odds_null.patch and
../patch_02_cap_breach_manifest.patch), plus the mutation tests proving a
cap breach and a bad manifest go red.

Run from the staging dir:
    python3 -m unittest tests.test_item2_ratify -v
or:
    python3 tests/test_item2_ratify.py

Stdlib only. Nothing is written into the live run folder or the live goal
files dir.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.dirname(HERE)

sys.path.insert(0, STAGING)

from run_manifest import (  # noqa: E402
    CostCapExceededError, build_manifest, validate_manifest,
    write_manifest_atomic,
)

# run_checklist.py loaded the same way tests/test_run_checklist.py does
# (importlib from the staging dir, so it picks up the patched
# run_manifest.py beside it).
_spec = importlib.util.spec_from_file_location(
    "run_checklist", os.path.join(STAGING, "run_checklist.py"))
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)


def _verdicts():
    return [
        {"eventId": "sr:match:1", "verdict": "SELECTION",
         "market": "Over/Under", "odds": 1.50},
        {"eventId": "sr:match:2", "verdict": "SELECTION",
         "market": "1X2", "odds": 2.00},
    ]


class TestGap1CombinedOddsNull(unittest.TestCase):
    """GAP 1 (ratification probe): a slip whose legs carry no odds used
    to produce NO combined_odds_by_slip entry, so validate_manifest
    refused the whole manifest and the run shipped with no manifest.json.
    The fix records an explicit null for that slip."""

    def test_string_legs_get_null_combined_odds_and_validate(self):
        s = {"top_10": {"legs": ["sr:match:1", "sr:match:2"]}}
        m = build_manifest("/tmp", _verdicts(), s, None,
                           run_date="2026-12-02")
        self.assertEqual(m["totals"]["combined_odds_by_slip"],
                         {"top_10": None})
        self.assertEqual(validate_manifest(m), [])

    def test_string_legs_manifest_writes(self):
        s = {"top_10": {"legs": ["sr:match:1", "sr:match:2"]}}
        m = build_manifest("/tmp", _verdicts(), s, None,
                           run_date="2026-12-02")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "manifest.json")
            write_manifest_atomic(out, m)
            with open(out, encoding="utf-8") as f:
                reloaded = json.load(f)
        self.assertIsNone(
            reloaded["totals"]["combined_odds_by_slip"]["top_10"])

    def test_dict_legs_without_odds_get_null_too(self):
        s = {"top_10": {"legs": [{"eventId": "sr:match:1"},
                                 {"eventId": "sr:match:2"}]}}
        m = build_manifest("/tmp", _verdicts(), s, None,
                           run_date="2026-12-02")
        self.assertEqual(m["totals"]["combined_odds_by_slip"],
                         {"top_10": None})
        self.assertEqual(validate_manifest(m), [])

    def test_mixed_slips_only_the_oddless_one_is_null(self):
        s = {"top_10": {"legs": [{"eventId": "sr:match:1", "odds": 1.50}]},
             "top_40": {"legs": ["sr:match:2"]}}
        m = build_manifest("/tmp", _verdicts(), s, None,
                           run_date="2026-12-02")
        self.assertEqual(m["totals"]["combined_odds_by_slip"],
                         {"top_10": 1.50, "top_40": None})
        self.assertEqual(validate_manifest(m), [])

    def test_non_numeric_combined_odds_value_is_caught(self):
        m = build_manifest("/tmp", _verdicts(),
                           {"top_10": {"legs": [
                               {"eventId": "sr:match:1", "odds": 1.50}]}},
                           None, run_date="2026-12-02")
        m["totals"]["combined_odds_by_slip"]["top_10"] = "1.50"
        problems = validate_manifest(m)
        self.assertTrue(any("combined_odds_by_slip" in p for p in problems))


class TestGap2CapBreachManifest(unittest.TestCase):
    """GAP 2 (ratification probe): on a cap breach build_manifest raised
    before any manifest object existed, so the breached run got NO
    manifest.json. With on_cap_breach="record" the breach is recorded as
    a typed error and the manifest IS written; the caller still FAILs."""

    BREACH_COST = {"oddspapi_calls": 100,
                   "oddspapi_calls_month_to_date": 200}

    def test_default_still_raises(self):
        with self.assertRaises(CostCapExceededError):
            build_manifest("/tmp", [], {}, None, cost=self.BREACH_COST,
                           run_date="2026-12-02")

    def test_record_mode_builds_manifest_with_breach_recorded(self):
        m = build_manifest("/tmp", _verdicts(), {}, None,
                           cost=self.BREACH_COST, run_date="2026-12-02",
                           on_cap_breach="record")
        self.assertEqual(m["cost"]["oddspapi"]["status"], "over_cap")
        self.assertEqual(m["cost"]["oddspapi"]["projected_month_total"],
                         300)
        self.assertEqual(m["cost"]["oddspapi"]["remaining_after_run"], -50)
        self.assertEqual(
            [(e["code"], e["subtype"]) for e in m["errors"]],
            [("CONFIG_ERROR", "oddspapi_monthly_cap")])
        self.assertEqual(validate_manifest(m), [])

    def test_record_mode_manifest_writes(self):
        m = build_manifest("/tmp", _verdicts(), {}, None,
                           cost=self.BREACH_COST, run_date="2026-12-02",
                           on_cap_breach="record")
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "manifest.json")
            write_manifest_atomic(out, m)
            self.assertTrue(os.path.exists(out))

    def test_unrecorded_over_cap_is_still_invalid(self):
        m = build_manifest("/tmp", _verdicts(), {}, None,
                           run_date="2026-12-02")
        m["cost"]["oddspapi"] = {
            "calls_this_run": 100, "calls_month_to_date_before_run": 200,
            "projected_month_total": 300, "monthly_cap": 250,
            "remaining_after_run": -50, "within_cap": False,
            "status": "over_cap",
        }
        problems = validate_manifest(m)
        self.assertTrue(any("cap" in p for p in problems))

    def test_bad_on_cap_breach_value_is_rejected(self):
        with self.assertRaises(ValueError):
            build_manifest("/tmp", [], {}, None, run_date="2026-12-02",
                           on_cap_breach="ignore")

    def test_cli_record_mode_writes_manifest_and_exits_1(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            cost_path = os.path.join(run_dir, "cost.json")
            with open(cost_path, "w", encoding="utf-8") as f:
                json.dump(self.BREACH_COST, f)
            proc = subprocess.run(
                [sys.executable, "run_manifest.py", run_dir,
                 "--cost", "cost.json", "--on-cap-breach", "record"],
                cwd=STAGING, capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("COST CAP EXCEEDED", proc.stdout)
            manifest_path = os.path.join(run_dir, "manifest.json")
            self.assertTrue(os.path.exists(manifest_path))
            with open(manifest_path, encoding="utf-8") as f:
                m = json.load(f)
            self.assertEqual(m["cost"]["oddspapi"]["status"], "over_cap")
            self.assertEqual(validate_manifest(m), [])

    def test_cli_default_mode_still_refuses_and_exits_1(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            cost_path = os.path.join(run_dir, "cost.json")
            with open(cost_path, "w", encoding="utf-8") as f:
                json.dump(self.BREACH_COST, f)
            proc = subprocess.run(
                [sys.executable, "run_manifest.py", run_dir,
                 "--cost", "cost.json"],
                cwd=STAGING, capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 1)
            self.assertFalse(os.path.exists(
                os.path.join(run_dir, "manifest.json")))


class ChecklistMutationCase(unittest.TestCase):
    """Mutation tests through run_checklist.py (the patched consumer):
    a cap breach goes red, a bad manifest goes red (WARN, never a crash),
    and the same board with/without the feed differs ONLY in rep-calib
    and the cost block."""

    def _write_board(self, run_dir, cost=None, cost_raw=None):
        vs = [{"eventId": "sr:match:1", "home": "Home FC",
               "away": "Away FC", "league": "Premier League",
               "level": "Senior",
               "kickoff_wat": "2026-12-02 18:00:00+01:00",
               "verdict": "SELECTION", "market": "Over/Under",
               "market_family": "totals", "market_id": "5",
               "specifier": "", "outcome": "Over 1.5", "odds": 1.30,
               "raw_prob": 80, "raw_edge": 5.0, "confidence": 70,
               "implied_prob": 0.77, "combined_score": 70.0,
               "previews_found": 10, "thin_data": False,
               "score_breakdown": {"edge": 70, "confidence": 70,
                                   "data": 70, "lowvar": 70, "news": 70},
               "evaluated_families": {}, "pivoted": False}]
        ev = [{"eventId": "sr:match:1", "home": "Home FC",
               "away": "Away FC", "league": "Premier League",
               "kickoff_wat": "2026-12-02 18:00:00+01:00",
               "marketCount_listing": 5,
               "odds": {"markets": [{"name": "1X2"},
                                    {"name": "Over/Under"}]},
               "stats": {"stats_season_goals": True,
                         "stats_season_fixtures": True, "h2h": []},
               "statscoverage": {"odds_present": True, "xg_present": True,
                                 "weather_present": True,
                                 "elo_present": True}}]
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump(vs, f)
        with open(os.path.join(run_dir, "events.json"), "w") as f:
            json.dump(ev, f)
        with open(os.path.join(run_dir, "coverage.json"), "w") as f:
            json.dump({"odds_present_share": 1.0,
                       "stats_present_share": 1.0, "xg_share": 1.0,
                       "weather_share": 1.0, "elo_share": 1.0,
                       "leagues_total": 1}, f)
        with open(os.path.join(run_dir, "slips.json"), "w") as f:
            json.dump({"top_10": {"legs": [dict(vs[0])]}}, f)
        if cost is not None:
            with open(os.path.join(run_dir, "cost.json"), "w") as f:
                json.dump(cost, f)
        if cost_raw is not None:
            with open(os.path.join(run_dir, "cost.json"), "w") as f:
                f.write(cost_raw)

    def _run_checklist(self, run_dir, extra=None):
        args = ["run_checklist.py", run_dir, "--verdicts", "verdicts.json",
                "--slips", "slips.json", "--report", "no_such_report.html"]
        if extra:
            args += extra
        old = sys.argv
        sys.argv = args
        try:
            code = rc.main()
        finally:
            sys.argv = old
        with open(os.path.join(run_dir, "checklist.json")) as f:
            out = json.load(f)
        manifest_path = os.path.join(run_dir, "manifest.json")
        manifest = None
        if os.path.exists(manifest_path):
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
        return code, {i["id"]: i for i in out["items"]}, manifest

    def test_cap_breach_warns_and_is_recorded_on_final(self):
        """MUTATION: cost.json projecting 260/250 → rep-calib WARN
        (spend control is not board correctness and must not
        withhold a correct board, 11 Dec 2026), and manifest.json
        EXISTS with the breach recorded (the whole point of
        Patch 2)."""
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            self._write_board(run_dir, cost={
                "oddspapi_calls": 20,
                "oddspapi_calls_month_to_date": 240})
            code, items, manifest = self._run_checklist(
                run_dir, extra=["--final"])
            self.assertEqual(items["rep-calib"]["status"], "WARN")
            self.assertIn("260", items["rep-calib"]["evidence"])
            self.assertIsNotNone(manifest,
                                 "breached run must still get manifest.json")
            self.assertEqual(manifest["cost"]["oddspapi"]["status"],
                             "over_cap")
            self.assertEqual(
                manifest["cost"]["oddspapi"]["projected_month_total"], 260)
            self.assertIn("oddspapi_monthly_cap",
                          [e["subtype"] for e in manifest["errors"]])
            self.assertEqual(validate_manifest(manifest), [])

    def test_same_board_without_feed_is_not_red(self):
        """CONTROL for the mutation above: the identical board with no
        cost.json → rep-calib N/A (no yesterday results), manifest cost
        block not_available. Only the feed differs."""
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            self._write_board(run_dir)
            code, items, manifest = self._run_checklist(run_dir)
            self.assertEqual(items["rep-calib"]["status"], "N/A")
            self.assertIsNotNone(manifest)
            self.assertEqual(manifest["cost"]["oddspapi"]["status"],
                             "not_available")

    def test_feed_within_cap_reports_ok(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            self._write_board(run_dir, cost={
                "schema_version": 1, "run_date": "2026-12-02",
                "month": "2026-12", "oddspapi_calls": 12,
                "oddspapi_calls_month_to_date": 8,
                "bookie_calls": 183, "msport_calls": 180,
                "updated_at_utc": "2026-12-02T04:31:00Z"})
            code, items, manifest = self._run_checklist(run_dir)
            self.assertEqual(items["rep-calib"]["status"], "N/A")
            od = manifest["cost"]["oddspapi"]
            self.assertEqual(od["status"], "ok")
            self.assertEqual(od["projected_month_total"], 20)
            self.assertEqual(od["remaining_after_run"], 230)
            self.assertEqual(manifest["cost"]["bookie_calls"], 183)

    def test_corrupt_cost_json_warns_and_continues(self):
        """MUTATION: a corrupt cost.json must WARN on rep-calib, report
        not_available, and never break the checklist."""
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            self._write_board(run_dir, cost_raw="{not json")
            code, items, manifest = self._run_checklist(run_dir)
            self.assertEqual(items["rep-calib"]["status"], "WARN")
            self.assertIn("unreadable", items["rep-calib"]["evidence"])
            self.assertIsNotNone(manifest)
            self.assertEqual(manifest["cost"]["oddspapi"]["status"],
                             "not_available")

    def test_manifest_failure_only_warns_never_breaks_checklist(self):
        """MUTATION: if manifest building itself throws, rep-calib WARNs,
        checklist.json is still written, and no manifest.json appears —
        the checklist never crashes on a manifest failure."""
        with tempfile.TemporaryDirectory() as d:
            run_dir = os.path.join(d, "2026-12-02")
            os.mkdir(run_dir)
            self._write_board(run_dir)
            real_build = rc.build_manifest

            def _boom(*a, **k):
                raise RuntimeError("simulated manifest crash")

            rc.build_manifest = _boom
            try:
                code, items, manifest = self._run_checklist(run_dir)
            finally:
                rc.build_manifest = real_build
            self.assertEqual(items["rep-calib"]["status"], "WARN")
            self.assertIn("manifest not written",
                          items["rep-calib"]["evidence"])
            self.assertTrue(os.path.exists(
                os.path.join(run_dir, "checklist.json")))
            self.assertIsNone(manifest)


if __name__ == "__main__":
    unittest.main(verbosity=2)
