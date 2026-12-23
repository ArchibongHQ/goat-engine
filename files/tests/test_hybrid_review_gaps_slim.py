"""Hybrid PR881 review-gap tests: manifest/stage stats modules,
acquire grafts, record_problem strict wrapper, cron slim lines."""
import glob
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)


class ManifestStage(unittest.TestCase):
    def test_manifest_and_stage_list_stats_modules(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        for m in ("slim_events.py", "stats_extras.py",
                  "fixture_full_data.py", "consumption_ledger.py",
                  "promotion_bars.json", "gismo_missing_fields.py"):
            self.assertIn(m, manifest["import_closure"])
        with open(os.path.join(FILES, "stage_run_chain.py"),
                  encoding="utf-8") as fh:
            stage = fh.read()
        for m in ("slim_events.py", "stats_extras.py",
                  "fixture_full_data.py", "consumption_ledger.py"):
            self.assertIn(m, stage)


class AcquireGrafts(unittest.TestCase):
    def test_stadium_id_and_weather_unavailable(self):
        with open(os.path.join(FILES, "acquire.py"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"_id": stadium.get("_id")', src)
        self.assertIn("weather_unavailable_count", src)
        self.assertIn("weather_unavailable_examples", src)
        self.assertIn("weather_unavailable:", src)


class RecordProblemWrapper(unittest.TestCase):
    def test_strict_recorder_called_when_present(self):
        import pipeline_health as ph
        calls = []
        _orig_recorder = getattr(ph, "record_health_event", None)
        ph.record_health_event = lambda rd, code, detail="": calls.append(
            (rd, code, detail))
        try:
            with tempfile.TemporaryDirectory() as td:
                self.assertTrue(ph.record_problem(td, "x_code", "detail"))
                doc = ph.load_stage_results(td)
                self.assertEqual(doc["problems"][0]["code"], "x_code")
            self.assertEqual(calls[0][1], "x_code")
        finally:
            # Restore, never delete: deleting the shared recorder
            # broke later expected goals tests in the same suite
            # process (23 Dec 2026).
            if _orig_recorder is None:
                del ph.record_health_event
            else:
                ph.record_health_event = _orig_recorder


class CronSlimLines(unittest.TestCase):
    def test_three_crons_slim_then_preflight(self):
        for pat in ("daily-oracle-pipeline__*.md",
                    "daily-oracle-early-pass__*.md",
                    "daily-oracle-midday-refresh__*.md"):
            paths = glob.glob(os.path.join(ROOT, "crons", "daily", pat))
            self.assertTrue(paths, pat)
            with open(paths[0], encoding="utf-8") as fh:
                body = fh.read()
            self.assertIn("slim_events.py", body, pat)
            self.assertIn("preflight-story", body, pat)
            self.assertIn("no fallback to", body, pat)


if __name__ == "__main__":
    unittest.main()
