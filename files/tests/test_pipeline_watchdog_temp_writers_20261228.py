"""Pipeline watchdog fixed temp writers, lane 4611.

Purpose: prove the state, alert and atomic JSON writers in
pipeline_watchdog.py use exclusive temp inodes, so planted hardlinks
or symlinks at the old fixed temp names or at the target name are
never written through, existing target modes are preserved, failure
leaves no temp and keeps the old target, and the lane 4530 census
ratchet shrank in the same change.
"""

import json
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path

if "fcntl" not in sys.modules:
    try:
        import fcntl  # noqa: F401
    except ImportError:
        _stub = types.ModuleType("fcntl")
        _stub.LOCK_EX = 2
        _stub.LOCK_SH = 1
        _stub.LOCK_UN = 8
        _stub.flock = lambda *a, **k: None
        _stub.lockf = lambda *a, **k: None
        sys.modules["fcntl"] = _stub

FILES = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FILES))
SOURCE = (FILES / "pipeline_watchdog.py").read_text(encoding="utf-8")

import fixed_temp_census as census  # noqa: E402
import pipeline_watchdog as watchdog  # noqa: E402

RECORD = {
    "run_date": "2026-12-28",
    "stage": "acquire",
    "detected_at_utc": "2026-12-28T04:00:00Z",
    "status": "ok",
}


def alert_path(alerts_dir):
    return os.path.join(
        alerts_dir,
        "alert_2026-12-28_acquire_20261228T040000Z.json")


class PipelineWatchdogTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.run_dir = os.path.join(self.dir, "run")
        self.alerts_dir = os.path.join(self.dir, "alerts")
        self.other_dir = os.path.join(self.dir, "other")
        os.makedirs(self.run_dir)
        os.makedirs(self.alerts_dir)
        os.makedirs(self.other_dir)

    def _cases(self, payload):
        return [
            ("save_state",
             os.path.join(self.run_dir, watchdog.STATE_FILENAME),
             lambda: watchdog.save_state(self.run_dir, payload)),
            ("write_alert", alert_path(self.alerts_dir),
             lambda: watchdog.write_alert(
                 self.run_dir, self.alerts_dir, payload)),
            ("_write_json_atomic",
             os.path.join(self.other_dir, "record.json"),
             lambda: watchdog._write_json_atomic(
                 os.path.join(self.other_dir, "record.json"), payload)),
        ]

    def _planted_outside(self, name):
        outside = os.path.join(self.dir, name)
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("keep me")
        return outside

    def _assert_outside_kept(self, outside):
        with open(outside, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "keep me")

    def _assert_output_exact(self, path, payload):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(json.loads(text), payload)
        self.assertEqual(
            text, json.dumps(payload, indent=2, sort_keys=True))

    def test_planted_hardlinks_at_old_fixed_names_untouched(self):
        for index, (label, path, call) in enumerate(self._cases(RECORD)):
            outside = self._planted_outside("outside_%d.txt" % index)
            os.link(outside, path + ".tmp")
            call()
            self._assert_outside_kept(outside)
            self._assert_output_exact(path, RECORD)

    def test_symlink_at_target_replaced_not_followed(self):
        for index, (label, path, call) in enumerate(self._cases(RECORD)):
            outside = self._planted_outside("link_outside_%d.txt" % index)
            try:
                os.symlink(outside, path)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(
                    "symlink creation unavailable on this host: %s" % exc)
            call()
            self._assert_outside_kept(outside)
            self.assertFalse(os.path.islink(path))
            self._assert_output_exact(path, RECORD)

    def test_mode_preserved_and_new_file_mode(self):
        new_mode = 0o666 if os.name == "nt" else 0o644
        for label, path, call in self._cases(RECORD):
            call()
            self.assertEqual(
                stat.S_IMODE(os.stat(path).st_mode), new_mode)
            os.chmod(path, 0o600)
            existing = stat.S_IMODE(os.stat(path).st_mode)
            call()
            self.assertEqual(
                stat.S_IMODE(os.stat(path).st_mode), existing)

    def test_symlink_target_mode_not_inherited(self):
        # Lane 4687 probe: DeepSeek head inherited 0o777 from the
        # outside file through os.stat. The islink guard gives 0o644.
        for index, (label, path, call) in enumerate(self._cases(RECORD)):
            outside = self._planted_outside("mode_outside_%d.txt" % index)
            os.chmod(outside, 0o777)
            try:
                os.symlink(outside, path)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(
                    "symlink creation unavailable on this host: %s" % exc)
            call()
            self._assert_outside_kept(outside)
            self.assertFalse(os.path.islink(path), label)
            expected = 0o666 if os.name == "nt" else 0o644
            self.assertEqual(
                stat.S_IMODE(os.stat(path).st_mode), expected, label)

    def test_failure_leaves_no_temp_and_keeps_old_target(self):
        bad = dict(RECORD, state={"bad": {1, 2}})
        for index, (label, path, call) in enumerate(self._cases(RECORD)):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("old record")
            with self.assertRaises(TypeError):
                watchdog.save_state(self.run_dir, bad) if \
                    label == "save_state" else (
                        watchdog.write_alert(
                            self.run_dir, self.alerts_dir, bad)
                        if label == "write_alert" else
                        watchdog._write_json_atomic(path, bad))
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "old record")
            folder = os.path.dirname(path)
            leftovers = [name for name in os.listdir(folder)
                         if name != os.path.basename(path)]
            self.assertEqual(leftovers, [], label)

    def test_special_mode_bits_not_preserved(self):
        # Lane 4705 probe: a planted regular target at 4755 kept
        # setuid through the write because S_IMODE keeps special
        # bits. Preserved mode must be permission bits only.
        if os.name == "nt":
            self.skipTest("special mode bits are POSIX only")
        for special in (0o4755, 0o2755, 0o1755):
            for label, path, call in self._cases(RECORD):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("planted")
                os.chmod(path, special)
                if stat.S_IMODE(os.stat(path).st_mode) != special:
                    self.skipTest(
                        "host drops special bits on chmod: %o" % special)
                call()
                self.assertEqual(
                    stat.S_IMODE(os.stat(path).st_mode), 0o755,
                    "%s %o" % (label, special))
                self._assert_output_exact(path, RECORD)

    def test_no_fixed_temp_writer_remains_and_census_shrunk(self):
        self.assertNotIn('tmp = path + ".tmp"', SOURCE)
        self.assertIn("mkstemp", SOURCE)
        self.assertNotIn("pipeline_watchdog.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 95)


if __name__ == "__main__":
    unittest.main()
