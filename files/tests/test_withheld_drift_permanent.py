"""23 Dec 2026 withheld recurrence: drifted live gate entrypoints were
outside the manifest, no repo-to-live sync step existed in the cron
bodies, and early empty slips carried no named empty reason, so the
early checklist final gate failed slip-build on honest empty slips.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
REPO = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import merge_early  # noqa: E402
import run_checklist  # noqa: E402


class EarlyEmptyReason(unittest.TestCase):
    def test_empty_early_slips_name_the_reason(self):
        slips = [
            merge_early.slip_doc(
                "Overnight", "Overnight", [], qualified=0,
                empty_detail="no senior early selection was eligible"),
            merge_early.slip_doc(
                "NONSENIOR", "NONSENIOR", [], qualified=2,
                empty_detail="clean gate removed every leg"),
        ]
        for slip in slips:
            self.assertTrue(slip["empty_reason"], slip)
        self.assertIn("0 qualified", slips[0]["empty_reason"])
        self.assertIn("2 qualified", slips[1]["empty_reason"])
        status, evidence = run_checklist.empty_slip_check({"slips": slips})
        self.assertNotEqual(status, "FAIL", evidence)
        fails, _warns, _notes = run_checklist.empty_slip_gate(slips)
        self.assertEqual(fails, [])


class EarlyRunDir(unittest.TestCase):
    def test_run_dir_comes_from_env_or_date_folder(self):
        run, date = merge_early.resolve_run_dir(
            {"GOAT_RUN_DIR": "/tmp/daily-runs/2026-12-23"}, "/elsewhere")
        self.assertEqual(run, "/tmp/daily-runs/2026-12-23")
        self.assertEqual(date, "2026-12-23")
        run, date = merge_early.resolve_run_dir(
            {}, "/tmp/daily-runs/2026-12-24")
        self.assertEqual((run, date),
                         ("/tmp/daily-runs/2026-12-24", "2026-12-24"))


class ManifestEntrypoints(unittest.TestCase):
    def test_gate_entrypoints_are_in_manifest(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        for name in ("preflight.py", "sync_run_folder.py",
                     "sync_live_from_repo.py", "merge_early.py",
                     "emit_withheld.py", "gate_modules_manifest.json",
                     "pipeline_health.py",
                     "calibration_freeze.py",
                     "generate_checklist_template.py",
                     "hypothesis_registry.py",
                     "early_integrity_shadow.py",
                     "book_early_slips.py",
                     "closing_sweep_state.py",
                     "backup_to_r2.py",
                     "backup_to_dropbox.py"):
            self.assertIn(name, names)


class SyncLiveFromRepo(unittest.TestCase):
    def test_sync_backs_up_drift_then_records_release(self):
        import sync_live_from_repo as sync_live

        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "repo", "files")
            live = os.path.join(td, "live")
            os.makedirs(repo)
            os.makedirs(live)
            manifest = {"modules": ["gate.py"], "import_closure": []}
            with open(os.path.join(repo, "gate_modules_manifest.json"),
                      "w", encoding="utf-8") as fh:
                json.dump(manifest, fh)
            with open(os.path.join(repo, "gate.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("VALUE = 'repo'\n")
            with open(os.path.join(live, "gate.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("VALUE = 'live only'\n")
            with open(os.path.join(live, "keep.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write("live only file stays\n")

            ok, failures, report = sync_live.sync_live(
                repo, live, check_repo_state=False)
            self.assertTrue(ok, failures)
            with open(os.path.join(live, "gate.py"),
                      encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "VALUE = 'repo'\n")
            self.assertTrue(os.path.isfile(os.path.join(live, "keep.txt")))
            backup = os.path.join(report["backup_dir"], "gate.py")
            with open(backup, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "VALUE = 'live only'\n")
            with open(os.path.join(live, "release_sha.json"),
                      encoding="utf-8") as fh:
                record = json.load(fh)
            self.assertTrue(record["manifest_digest"])


class CronWiring(unittest.TestCase):
    def test_live_sync_precedes_run_sync_and_preflight(self):
        for name in ("daily-oracle-early-pass__daily@22:00:00.md",
                     "daily-oracle-pipeline__daily@01:00:00.md"):
            with self.subTest(cron=name):
                with open(os.path.join(REPO, "crons", "daily", name),
                          encoding="utf-8") as fh:
                    text = fh.read()
                self.assertLess(text.index("sync_live_from_repo.py"),
                                text.index("sync_run_folder.py"))
                self.assertLess(text.index("sync_run_folder.py"),
                                text.index("GOAT_SHA_GATE=refuse"))


if __name__ == "__main__":
    unittest.main()
