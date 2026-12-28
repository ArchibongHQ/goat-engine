"""Lane 4624: suite gate writers must not follow planted links.

Purpose: record_suite_result and rebind_suite_record wrote the
suite record through the fixed suite_result.json plus .tmp name.
A planted hardlink or symlink at that name truncated an outside
file. Both writers now go through one exclusive mkstemp inode in
the run folder plus os.replace.

Inputs: temp run folders with planted links and a stubbed board
generation seam. Outputs: assertions on the outside file, the
record bytes and modes, and the census ratchet. Failure
behaviour: any regression fails by name here.
"""

import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census as census
import suite_gate


class SuiteGateTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run = self.root / "2026-12-28"
        self.run.mkdir()
        self.log = self.run / "main_suite.log"
        self.log.write_text(
            "Ran 10 tests in 1.0s\n\nOK\n", encoding="utf-8")
        self.now = datetime.now(timezone.utc)
        bg = suite_gate.board_generation
        self._saved = []
        patches = {
            "resolve_from_files": lambda *a, **k: "gen-1",
            "begin_generation": lambda *a, **k: "gen-1",
            "load_json_doc": lambda path: {"generation_id": "gen-1"},
            "board_content_fingerprint_files":
                lambda *a, **k: "fingerprint-1",
        }
        for name, value in patches.items():
            self._saved.append((bg, name, getattr(bg, name)))
            setattr(bg, name, value)
        self._saved.append(
            (suite_gate, "suite_provenance",
             suite_gate.suite_provenance))
        suite_gate.suite_provenance = lambda suite_dir: {
            "repo_head": "head-1", "manifest_digest": "digest-1"}

    def tearDown(self):
        for obj, name, value in reversed(self._saved):
            setattr(obj, name, value)
        self.tmp.cleanup()

    def plant_hardlink(self):
        outside = self.root / "outside.txt"
        outside.write_text("do not touch", encoding="utf-8")
        fixed = self.run / (suite_gate.SUITE_RECORD_NAME + ".tmp")
        os.link(outside, fixed)
        return outside

    def record(self):
        return suite_gate.record_suite_result(
            str(self.run), str(self.log), 0, str(self.root),
            now=self.now)

    def expected_bytes(self, rec):
        return (json.dumps(rec, indent=2, sort_keys=True)
                + "\n").encode("utf-8")

    def test_record_never_writes_through_planted_hardlink(self):
        outside = self.plant_hardlink()
        rec = self.record()
        self.assertEqual(
            outside.read_text(encoding="utf-8"), "do not touch")
        target = self.run / suite_gate.SUITE_RECORD_NAME
        self.assertEqual(target.read_bytes(),
                         self.expected_bytes(rec))

    def test_rebind_never_writes_through_planted_hardlink(self):
        rec = self.record()
        outside = self.plant_hardlink()
        rebound, reasons = suite_gate.rebind_suite_record(
            str(self.run), now=self.now)
        self.assertEqual(reasons, [])
        self.assertEqual(
            outside.read_text(encoding="utf-8"), "do not touch")
        self.assertEqual(rebound["board_content_fingerprint"],
                         "fingerprint-1")
        target = self.run / suite_gate.SUITE_RECORD_NAME
        self.assertEqual(target.read_bytes(),
                         self.expected_bytes(rebound))
        self.assertEqual(rebound["recorded_at_utc"],
                         rec["recorded_at_utc"])

    def test_symlink_at_target_is_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text('{"suite_log_sha256": "other"}',
                           encoding="utf-8")
        target = self.run / suite_gate.SUITE_RECORD_NAME
        os.symlink(outside, target)
        self.record()
        self.assertEqual(outside.read_text(encoding="utf-8"),
                         '{"suite_log_sha256": "other"}')
        self.assertFalse(target.is_symlink())

    def test_mode_preserved_and_new_file_0644(self):
        target = self.run / suite_gate.SUITE_RECORD_NAME
        target.write_text('{"suite_log_sha256": "other"}',
                          encoding="utf-8")
        os.chmod(target, 0o640)
        self.record()
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)
        fresh_run = self.root / "2026-12-29"
        fresh_run.mkdir()
        fresh_log = fresh_run / "main_suite.log"
        fresh_log.write_text(
            "Ran 10 tests in 1.0s\n\nOK\n", encoding="utf-8")
        suite_gate.record_suite_result(
            str(fresh_run), str(fresh_log), 0, str(self.root),
            now=self.now)
        fresh = fresh_run / suite_gate.SUITE_RECORD_NAME
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o644)

    def test_failure_keeps_old_target_and_leaves_no_temp(self):
        target = self.run / suite_gate.SUITE_RECORD_NAME
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(TypeError):
            suite_gate._write_record_exclusive(
                str(target), {"bad": object()})
        self.assertEqual(target.read_text(encoding="utf-8"), "old")
        leftovers = [p.name for p in self.run.iterdir()
                     if p.name not in (target.name, self.log.name)]
        self.assertEqual(leftovers, [])

    def test_census_entry_removed_and_total_89(self):
        self.assertNotIn("suite_gate.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 89)

    def test_log_hash_fixture_is_real(self):
        digest = hashlib.sha256(self.log.read_bytes()).hexdigest()
        rec = self.record()
        self.assertEqual(rec["suite_log_sha256"], digest)
        self.assertEqual(rec["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
