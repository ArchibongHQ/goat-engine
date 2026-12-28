"""Lane 5118: snapshot writer must not follow planted links.

Purpose: main wrote the preliminary snapshot JSON through a fixed
destination plus .tmp name, so a planted hardlink or symlink at that
name truncated an outside file. The write now goes through an
exclusive mkstemp inode in the target folder plus os.replace.

Inputs: temp run folders with planted links and a fixtures.json.
finalize_snapshot.py is import safe behind a main guard, so the test
imports the real module and drives main and the write helper
directly. Outputs: assertions on the outside file, bytes and modes,
and the census ratchet. Failure behaviour: any regression fails by
name here.
"""

import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import finalize_snapshot as fin
import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]
FIXTURES = [
    {"eventId": "sr:match:1", "ko": "2026-12-06T15:00:00Z",
     "league": "Test League", "home": "Home", "away": "Away",
     "early_pass_window": True},
    {"eventId": "sr:match:2", "ko": "2026-12-06T17:00:00Z",
     "league": "Test League", "home": "Café", "away": "Away"},
]


class FinalizeSnapshotTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.work = self.root / "run"
        self.work.mkdir()
        (self.work / "fixtures.json").write_text(
            json.dumps(FIXTURES), encoding="utf-8")
        self.dest = self.work / "snapshot_odds_2026-12-06.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self):
        out = io.StringIO()
        with mock.patch.object(fin, "WORK", str(self.work)), \
                mock.patch.object(sys, "argv", ["finalize_snapshot.py"]), \
                contextlib.redirect_stdout(out):
            code = fin.main()
        return code, out.getvalue()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        os.link(self.outside, str(self.dest) + ".tmp")
        code, printed = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        snapshot = json.loads(self.dest.read_text(encoding="utf-8"))
        self.assertTrue(snapshot["preliminary"])
        self.assertEqual(snapshot["totals"]["failed"], 1)
        self.assertEqual(snapshot["totals"]["skipped_early_pass_window"], 1)
        self.assertTrue(printed.startswith("wrote %s: " % self.dest))

    def test_symlink_at_target_replaced_not_followed(self):
        os.symlink(self.outside, self.dest)
        code, _printed = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(self.dest.is_symlink())
        self.assertEqual(stat.S_IMODE(self.dest.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "snapshot.json"
        target.write_text("{}", encoding="utf-8")
        os.chmod(target, 0o4640)
        fin._write_snapshot_atomic(str(target), "{}")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "snapshot.json"
        fin._write_snapshot_atomic(str(target), "{}")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["snapshot.json", "run", "outside.txt"]))

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "snapshot.json"
        target.write_text("{}", encoding="utf-8")
        with mock.patch.object(fin.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                fin._write_snapshot_atomic(str(target), "{}")
        self.assertEqual(target.read_text(encoding="utf-8"), "{}")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["snapshot.json", "run", "outside.txt"]))

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "snapshot.json"
        with self.assertRaises(OSError):
            fin._write_snapshot_atomic(str(target), "{}")
        self.assertFalse((self.root / "missing").exists())

    def test_byte_format_unchanged(self):
        code, _printed = self.run_main()
        self.assertEqual(code, 0)
        raw = self.dest.read_bytes()
        snapshot = json.loads(raw.decode("utf-8"))
        self.assertEqual(
            raw,
            json.dumps(snapshot, ensure_ascii=False,
                       indent=1).encode("utf-8"))
        self.assertFalse(raw.endswith(b"\n"))
        self.assertIn("Café".encode("utf-8"), raw)

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = (FILES / "finalize_snapshot.py").read_text(
            encoding="utf-8")
        for line in source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("finalize_snapshot.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 47)


if __name__ == "__main__":
    unittest.main()
