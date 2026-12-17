"""Slice D (17 Dec 2026): preflight drift, early flags, inventory widening.

Root causes pinned here:
- live grading.py synced from a merged PR while the repo checkout was
  stale: preflight blamed drift, and --record-release-sha happily
  blessed the drifted live tree against the stale HEAD.
- prep sweep wrote fixtures.json before early_events.json existed, so
  early_pass_done stayed False until a manual re-sweep.
- inventory_widening.py (and merge_early_pass.py) were absent from the
  gate manifest, so sync never copied them and acquire fail-opened.
- booking PENDING with no booking file is correct pre-booking state;
  --final already blocks on it (covered in run_checklist tests).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import merge_early_pass  # noqa: E402
import preflight  # noqa: E402


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class ManifestClosureTest(unittest.TestCase):
    def test_acquisition_modules_named_in_manifest(self):
        manifest = json.load(open(os.path.join(
            FILES, "gate_modules_manifest.json"), encoding="utf-8"))
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        for mod in ("inventory_widening.py", "merge_early_pass.py",
                    "sidecar_archive.py", "football_data_loader.py"):
            self.assertIn(mod, names)


class _TreeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo", "files")
        self.live = os.path.join(self.tmp.name, "live")
        self.run = os.path.join(self.tmp.name, "run")
        for d in (self.repo, self.live, self.run):
            os.makedirs(d)
        manifest = {"modules": ["a.py"], "import_closure": ["b.py"]}
        for d in (self.repo, self.live):
            _write(os.path.join(d, "gate_modules_manifest.json"),
                   json.dumps(manifest))
            _write(os.path.join(d, "a.py"), "A = 1\n")
            _write(os.path.join(d, "b.py"), "B = 1\n")


class RecordReleaseTest(_TreeCase):
    def test_record_release_refuses_drifted_live(self):
        _write(os.path.join(self.live, "b.py"), "B = 2  # live-only fix\n")
        with self.assertRaises(ValueError):
            preflight.record_release(self.repo, self.live)
        self.assertFalse(os.path.exists(
            os.path.join(self.live, "release_sha.json")))

    def test_record_release_ok_when_identical(self):
        path, record = preflight.record_release(self.repo, self.live)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(record["manifest_digest"],
                         preflight.manifest_digest(self.repo, self.repo))

    def test_release_gate_catches_repo_digest_drift(self):
        # Recorded digest matches live, repo tree differs: still drift.
        _write(os.path.join(self.repo, "b.py"), "B = 2\n")
        digest = preflight.manifest_digest(self.live, self.repo)
        _write(os.path.join(self.live, "release_sha.json"),
               json.dumps({"manifest_digest": digest}))
        c = preflight.check_release_sha(
            self.repo, self.live, env={"GOAT_SHA_GATE": "refuse"})
        self.assertEqual(c.status, "FAIL")
        self.assertTrue(any("repo" in n for n in c.notes), c.notes)


class RunFolderCompletenessTest(_TreeCase):
    def test_partial_sync_missing_module_fails(self):
        _write(os.path.join(self.run, "a.py"), "A = 1\n")
        c = preflight.check_run_folder_manifest(
            self.repo, self.live, self.run)
        self.assertEqual(c.status, "FAIL")
        self.assertTrue(any("b.py" in n for n in c.notes), c.notes)

    def test_stale_run_folder_copy_fails(self):
        _write(os.path.join(self.run, "a.py"), "A = 1\n")
        _write(os.path.join(self.run, "b.py"), "B = 0  # stale\n")
        c = preflight.check_run_folder_manifest(
            self.repo, self.live, self.run)
        self.assertEqual(c.status, "FAIL")

    def test_unsynced_run_folder_skips(self):
        c = preflight.check_run_folder_manifest(
            self.repo, self.live, self.run)
        self.assertEqual(c.status, "SKIP")

    def test_complete_run_folder_passes(self):
        for name in ("a.py", "b.py"):
            _write(os.path.join(self.run, name),
                   open(os.path.join(self.live, name)).read())
        c = preflight.check_run_folder_manifest(
            self.repo, self.live, self.run)
        self.assertEqual(c.status, "PASS")


class StaleCheckoutTest(_TreeCase):
    def _git(self, *args):
        subprocess.run(["git", "-C", os.path.dirname(self.repo)] + list(args),
                       check=True, capture_output=True, text=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t",
                            "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "t",
                            "GIT_COMMITTER_EMAIL": "t@t"})

    def test_behind_origin_main_named_stale(self):
        root = os.path.dirname(self.repo)
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-qm", "one")
        _write(os.path.join(root, "new.txt"), "x\n")
        self._git("add", "-A")
        self._git("commit", "-qm", "two")
        self._git("update-ref", "refs/remotes/origin/main", "HEAD")
        self._git("reset", "-q", "--hard", "HEAD~1")
        c = preflight.check_drift(self.repo, self.live)
        self.assertEqual(c.status, "FAIL")
        self.assertTrue(any("stale" in n.lower() for n in c.notes),
                        c.notes)


class StampEarlyFlagsTest(unittest.TestCase):
    def test_stamp_sets_done_from_cache(self):
        with tempfile.TemporaryDirectory() as work:
            os.makedirs(os.path.join(work, "raw"))
            _write(os.path.join(work, "raw", "early_odds_111.json"), "{}")
            _write(os.path.join(work, "early_events.json"), json.dumps(
                [{"eventId": "sr:match:111"}, {"eventId": "sr:match:222"}]))
            _write(os.path.join(work, "fixtures.json"), json.dumps([
                {"eventId": "sr:match:111", "early_pass_done": False},
                {"eventId": "sr:match:222", "early_pass_done": False},
                {"eventId": "sr:match:333", "early_pass_done": False}]))
            stamped = merge_early_pass.stamp_fixtures_early_flags(work)
            rows = {r["eventId"]: r for r in json.load(
                open(os.path.join(work, "fixtures.json")))}
            self.assertTrue(rows["sr:match:111"]["early_pass_done"])
            self.assertTrue(rows["sr:match:111"]["early_pass_window"])
            # No odds cache: flag stays False so acquire live-fetches.
            self.assertFalse(rows["sr:match:222"]["early_pass_done"])
            self.assertFalse(rows["sr:match:333"]["early_pass_done"])
            self.assertEqual(stamped, 1)

    def test_stamp_no_fixtures_is_noop(self):
        with tempfile.TemporaryDirectory() as work:
            self.assertEqual(
                merge_early_pass.stamp_fixtures_early_flags(work), 0)


class FailClosedSourceTest(unittest.TestCase):
    """Deployment faults must not fail-open; data faults still may."""

    def test_acquire_missing_widening_module_fails_closed(self):
        src = open(os.path.join(FILES, "acquire.py"),
                   encoding="utf-8").read()
        self.assertIn("except ModuleNotFoundError", src)

    def test_sweep_missing_merge_module_with_early_events_fails(self):
        src = open(os.path.join(FILES, "sweep.py"),
                   encoding="utf-8").read()
        self.assertIn("early_events.json present but merge_early_pass",
                      src)

    def test_early_acquire_stamps_fixtures(self):
        src = open(os.path.join(FILES, "early_acquire.py"),
                   encoding="utf-8").read()
        self.assertIn("stamp_fixtures_early_flags", src)


class ManifestImportClosureTest(unittest.TestCase):
    """18 Dec 2026 early pass: board_gate and validate_board import
    market_register, corners_pricing and xg_provenance, but none were
    in the gate manifest, so a synced run folder failed closed at
    merge and validation until the files were copied in by hand."""

    def test_gate_imports_are_in_manifest(self):
        manifest = json.load(open(os.path.join(
            FILES, "gate_modules_manifest.json")))
        names = set(manifest["modules"]) | set(
            manifest["import_closure"])
        for name in ("market_register.py", "corners_pricing.py",
                     "xg_provenance.py"):
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
