"""Pipeline watchdog fixed temp writers, lane 4589.

Purpose: prove all three fixed temp writes in pipeline_watchdog.py
(save_state, write_alert, _write_json_atomic) go through exclusive
temp inodes, so a planted hardlink or symlink at the old fixed temp
name or at the target name is never written through, JSON bytes stay
unchanged, and the lane 4530 census ratchet shrank in the same
change.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FILES))
SOURCE = (FILES / "pipeline_watchdog.py").read_text(encoding="utf-8")

import fixed_temp_census as census  # noqa: E402
import pipeline_watchdog as watchdog  # noqa: E402

STATE = {"sweep": {"run_date": "2026-12-28"}}
RECORD = {"run_date": "2026-12-28", "stage": "sweep",
          "detected_at_utc": "2026-12-28T04:00:00+00:00",
          "action_taken": "none"}


def expected_bytes(record):
    return json.dumps(record, indent=2, sort_keys=True)


class PipelineWatchdogTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _planted_outside(self, name):
        outside = os.path.join(self.dir, name)
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("keep me")
        return outside

    def _assert_outside_kept(self, outside):
        with open(outside, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "keep me")

    def _assert_file_exact(self, path, record):
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), expected_bytes(record))

    def test_planted_hardlinks_at_old_fixed_names_untouched(self):
        state_outside = self._planted_outside("state_outside.txt")
        state_path = os.path.join(self.dir, watchdog.STATE_FILENAME)
        os.link(state_outside, state_path + ".tmp")
        watchdog.save_state(self.dir, STATE)
        self._assert_outside_kept(state_outside)
        self._assert_file_exact(state_path, STATE)

        alerts_dir = os.path.join(self.dir, watchdog.ALERTS_DIRNAME)
        os.makedirs(alerts_dir)
        fname = "alert_{date}_{stage}_{ts}.json".format(
            date=RECORD["run_date"], stage=RECORD["stage"],
            ts=RECORD["detected_at_utc"].replace(":", "").replace("-", ""))
        alert_path = os.path.join(alerts_dir, fname)
        alert_outside = self._planted_outside("alert_outside.txt")
        os.link(alert_outside, alert_path + ".tmp")
        returned = watchdog.write_alert(self.dir, alerts_dir, RECORD)
        self.assertEqual(returned, alert_path)
        self._assert_outside_kept(alert_outside)
        self._assert_file_exact(alert_path, RECORD)

        atomic_path = os.path.join(self.dir, "semantic.json")
        atomic_outside = self._planted_outside("atomic_outside.txt")
        os.link(atomic_outside, atomic_path + ".tmp")
        watchdog._write_json_atomic(atomic_path, RECORD)
        self._assert_outside_kept(atomic_outside)
        self._assert_file_exact(atomic_path, RECORD)

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self._planted_outside("outside.txt")
        state_path = os.path.join(self.dir, watchdog.STATE_FILENAME)
        os.symlink(outside, state_path)
        watchdog.save_state(self.dir, STATE)
        self._assert_outside_kept(outside)
        self.assertFalse(os.path.islink(state_path))
        self._assert_file_exact(state_path, STATE)

    def test_mode_preserved_and_new_file_mode(self):
        path = os.path.join(self.dir, "semantic.json")
        watchdog._write_json_atomic(path, RECORD)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)
        os.chmod(path, 0o600)
        watchdog._write_json_atomic(path, RECORD)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_failure_leaves_no_temp_and_keeps_old_target(self):
        path = os.path.join(self.dir, "semantic.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("old record")
        with self.assertRaises(TypeError):
            watchdog._write_json_atomic(path, {"bad": object()})
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "old record")
        self.assertEqual(os.listdir(self.dir), ["semantic.json"])

    def test_no_fixed_temp_writer_remains_and_census_shrunk(self):
        self.assertNotIn('path + ".tmp"', SOURCE)
        self.assertIn("mkstemp", SOURCE)
        self.assertNotIn("pipeline_watchdog.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 95)


if __name__ == "__main__":
    unittest.main()
