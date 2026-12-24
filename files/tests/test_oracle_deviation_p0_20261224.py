import json
import os
import subprocess
import sys
import tempfile
from unittest import mock
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources
import oracle_bucket_stats
import oracle_native_plumbing as plumbing
import oracle_views
import restored_endpoint_families as restored


def native_event(markets=250):
    return {
        "eventId": "sr:match:1", "home": "Home", "away": "Away",
        "league": "League", "kickoff_utc": "2026-12-24T18:00:00Z",
        "weather": {"temp_c": 20, "source": "met"},
        "referee": {"name": "Ref One", "avg_yellow": 3.5},
        "liveInjuries": {"home": [{"name": "Out One"}],
                         "away": []},
        "xg": {"home": {"xgf": 1.4, "xga": 1.1, "n": 10,
                        "src": "fotmob"},
               "away": {"xgf": 1.2, "xga": 1.3, "n": 10,
                        "src": "fotmob"}},
        "oracle_fd_row": {"home_xg": 1.4},
        "oracle_stats": {
            "recentCorners": {"home": [5, 6], "away": [4, 3]},
            "recentCornersAgainst": {"home": [3], "away": [6]},
            "specialsRecent": {"home": []},
            "recentMatchDetails_long": {
                "home": [{"cf": 5, "ca": 3}], "away": []}},
        "odds": {"markets": [
            {"id": str(i), "name": "Market %d" % i,
             "specifier": "total=2.5",
             "outcomes": [{"desc": "Over", "odds": 1.9}]}
            for i in range(markets)]},
    }


class TestNativePlumbing(unittest.TestCase):
    def test_atomic_shim_and_bytecode_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "a.tmp")
            dst = os.path.join(tmp, "a.json")
            with open(src, "w") as handle:
                handle.write("{}")
            sys.path.insert(0, plumbing.SHIM_DIR)
            try:
                from atomic_io import atomic_replace_with_retry
                atomic_replace_with_retry(src, dst)
            finally:
                sys.path.remove(plumbing.SHIM_DIR)
            self.assertTrue(os.path.exists(dst))
            env = plumbing.oracle_env(os.path.join(tmp, "pycache"))
            self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
            self.assertTrue(env["PYTHONPYCACHEPREFIX"].endswith(
                "pycache"))
            self.assertTrue(env["PYTHONPATH"].startswith(
                plumbing.SHIM_DIR))

    def test_imported_aimode_imports_with_shim(self):
        proc = subprocess.run(
            [sys.executable, "-c",
             "from tools.fetch_injuries_aimode import LiveAsker; "
             "from tools.hfpts_engine_v6 import run_pipeline_v6; "
             "print('verbatim imports ok')"],
            capture_output=True, text=True, timeout=60,
            cwd=plumbing.ORACLE_ROOT,
            env=plumbing.oracle_env(tempfile.mkdtemp()))
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
        self.assertIn("verbatim imports ok", proc.stdout)

    def test_freeze_sidecar_byte_equal(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "sidecar.json")
            dst = os.path.join(tmp, "frozen", "sidecar.json")
            payload = b'{"events": [1, 2, 3]}\n'
            with open(src, "wb") as handle:
                handle.write(payload)
            proof = plumbing.freeze_sidecar(src, dst)
            self.assertTrue(proof["equal"])
            self.assertEqual(proof["sha256"], proof["frozen_sha256"])
            with open(dst, "rb") as handle:
                self.assertEqual(handle.read(), payload)

    def test_native_carry_no_truncation_with_proof(self):
        event = native_event(250)
        native, proof = plumbing.carry_native_event(
            event, oracle_stats=event["oracle_stats"],
            oracle_xg=event["xg"])
        self.assertEqual(len(native["odds"]["allMarkets"]), 250)
        for block in ("weather", "referee", "liveInjuries", "xg",
                      "oracle_fd_row", "stats"):
            self.assertTrue(proof[block]["present"], block)
            self.assertTrue(proof[block]["equal_to_source"], block)
        self.assertEqual(proof["allMarkets"]["count"], 250)
        census = plumbing.native_block_census(
            [{"oracle_native_event": native}])
        self.assertEqual(census["weather"], 1)
        self.assertEqual(census["referee"], 1)
        self.assertEqual(census["corners_history"], 1)
        self.assertEqual(census["allMarkets"], 1)

    def test_goat_markets_shape_translated_prices_unchanged(self):
        event = {"eventId": "sr:match:9", "home": "H", "away": "A",
                 "kickoff_wat": "2026-12-24T19:00:00+01:00",
                 "odds": {"markets": [
                     {"name": "Over/Under", "specifier": "total=2.5",
                      "outcomes": {"Over": "2.10", "Under": 1.70}},
                     {"name": "Broken", "specifier": "",
                      "outcomes": {"Yes": "bad"}}]}}
        native, proof = plumbing.carry_native_event(event)
        self.assertEqual(native["kickoff_utc"],
                         "2026-12-24T19:00:00+01:00")
        markets = native["odds"]["allMarkets"]
        self.assertEqual(len(markets), 1)
        self.assertEqual(markets[0]["id"], "")
        self.assertEqual(markets[0]["desc"], "Over/Under")
        self.assertEqual(markets[0]["outcomes"],
                         [{"desc": "Over", "odds": 2.10},
                          {"desc": "Under", "odds": 1.70}])
        self.assertIn("shape translated", proof["allMarkets"]["source"])

    def test_stale_sidecar_never_freezes_as_acquisition(self):
        with tempfile.TemporaryDirectory() as tmp:
            frozen = os.path.join(tmp, "sidecar.json")
            with open(frozen + ".acquired", "w") as handle:
                json.dump({"date": "2026-12-24", "events": []}, handle)
            fake = mock.Mock(returncode=0, stdout="ok", stderr="")
            with mock.patch.object(plumbing.subprocess, "run",
                                   return_value=fake):
                result = plumbing.run_imported_acquisition(
                    "2026-12-24", frozen, os.path.join(tmp, "pyc"))
            self.assertEqual(result["status"],
                             "blocked_acquisition_failed")
            self.assertFalse(os.path.exists(frozen))

    def test_missing_imports_named_exactly(self):
        report = {row["path"]: row
                  for row in plumbing.missing_import_report()}
        for path in ("tools/atomic_io.py",
                     "contract/slate.schema.json",
                     "tools/build_xg_table.py",
                     "tools/remerge_sidecar_gaps.py",
                     "tools/acquire_daily.py"):
            self.assertIn(path, report)
            self.assertFalse(report[path]["present"], path)
            self.assertEqual(report[path]["status"],
                             "blocked_missing_import")

    def test_readback_absent_is_honest(self):
        with tempfile.TemporaryDirectory() as tmp:
            readback = plumbing._readback(tmp, "2026-12-24", None)
            self.assertFalse(readback["slate_present"])
            self.assertFalse(readback["method_present"])
            self.assertFalse(readback["census"]["slate_present"])


class TestXgJoin(unittest.TestCase):
    def test_season_totals_become_per_game_with_sample_source(self):
        event = {"external": {"fotmob": {
            "xg_home": {"xg": 28.0, "xg_conceded": 14.0,
                        "played": 14,
                        "source": "fotmob:team_table_xg"},
            "xg_away": {"xg": 20.0, "xg_conceded": 30.0,
                        "played": 10,
                        "source": "fotmob:team_table_xg"}}}}
        pair, missing = oracle_bucket_stats.derive_oracle_xg(event)
        self.assertEqual(missing, [])
        self.assertEqual(pair["home"]["xgf"], 2.0)
        self.assertEqual(pair["home"]["xga"], 1.0)
        self.assertEqual(pair["home"]["n"], 14)
        self.assertEqual(pair["home"]["src"], "fotmob:team_table_xg")
        self.assertEqual(pair["away"]["xgf"], 2.0)
        self.assertEqual(pair["away"]["xga"], 3.0)


class TestSubstitutesRetired(unittest.TestCase):
    def test_no_substitute_decision_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            enrichment = {"sr:match:1": {
                "previews": [{"title": "preview"}],
                "preview_lean": "home",
                "injuries": {"home_count": 0, "away_count": 4},
                "referee": {"name": "Ref"},
                "xg": {"home": 1.4, "away": 1.2}}}
            with open(os.path.join(tmp, "enrichment_v2.json"),
                      "w") as handle:
                json.dump(enrichment, handle)
            events = [{"eventId": "sr:match:1", "home": "Home",
                       "away": "Away"}]
            records = decision_sources.records_from_run_files(
                tmp, events, "2026-12-24T00:00:00Z")
            self.assertIn("fixture_intel_panel", records)
            for family in ("perplexity_platform_predictions",
                           "google_ai_mode", "gemini_odds_gap_fill"):
                self.assertNotIn(family, records)

    def test_thirteen_families_discarded_removed(self):
        self.assertEqual(len(restored.REGISTRY), 13)
        for family in ("apify_flashscore_actor",
                       "openweather_dead_config", "openclaw_gateway"):
            self.assertNotIn(family, restored.REGISTRY)
        counts = {}
        for spec in restored.REGISTRY.values():
            counts[spec["group"]] = counts.get(spec["group"], 0) + 1
        self.assertEqual(counts, restored.EXPECTED_GROUPS)

    def test_oracle_views_claim_retired(self):
        verdicts = [{
            "eventId": "sr:match:%d" % i, "home": "H%d" % i,
            "away": "A%d" % i, "league": "League",
            "verdict": "SELECTION", "market": "Over/Under",
            "outcome": "Over 1.5", "specifier": "total=1.5",
            "odds": 1.5, "confidence": 70 - i, "lb_ev": -0.1,
            "kickoff_wat": "2026-12-24 %02d:00" % (12 + i)}
            for i in range(3)]
        views = oracle_views.build_oracle_views(verdicts)
        entry = views["oracle_stats_best"]
        self.assertFalse(entry["oracle_view"])
        self.assertTrue(entry["goat_mirrored_view"])
        self.assertIn("GOAT View", entry["display_name"])
        self.assertIn("not an Oracle native slip",
                      entry["notes"][0])


if __name__ == "__main__":
    unittest.main()
