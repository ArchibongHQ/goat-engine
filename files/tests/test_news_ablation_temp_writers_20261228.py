"""Shadow sidecar write must not follow a planted temp name.

Purpose: prove _write_record stores news_ablation_shadow.json
through an exclusive temp inode, so a hardlink or symlink planted
at the old fixed .tmp name, or at the target itself, never
truncates an outside file.
Inputs: temporary folders with a record per test.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old target, removes
only its own temp, and re-raises.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fixed_temp_census
import news_ablation


def record():
    return {"kind": "news_ablation_shadow", "home": "café",
            "selections_scored": 1}


class NewsAblationTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.target = self.root / "news_ablation_shadow.json"

    def written(self):
        rows = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual(rows["selections_scored"], 1)

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.root / "news_ablation_shadow.json.tmp")
        news_ablation._write_record(record(), str(self.target))
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.written()

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.symlink(outside, self.target)
        news_ablation._write_record(record(), str(self.target))
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.target.is_symlink())
        self.written()

    def test_existing_mode_preserved_special_bits_masked(self):
        self.target.write_text("{}", encoding="utf-8")
        os.chmod(self.target, 0o4751)
        news_ablation._write_record(record(), str(self.target))
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_new_file_mode_0644(self):
        news_ablation._write_record(record(), str(self.target))
        self.assertEqual(stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.target.write_text("old", encoding="utf-8")
        with mock.patch.object(news_ablation.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                news_ablation._write_record(record(), str(self.target))
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old")
        names = sorted(p.name for p in self.root.iterdir())
        self.assertEqual(names, ["news_ablation_shadow.json"])

    def test_bytes_exact_no_trailing_newline(self):
        news_ablation._write_record(record(), str(self.target))
        expected = json.dumps(record(), indent=1,
                              sort_keys=True).encode("utf-8")
        self.assertEqual(self.target.read_bytes(), expected)

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "news_ablation.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("news_ablation.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(sum(fixed_temp_census.FROZEN_COUNTS.values()), 39)


if __name__ == "__main__":
    unittest.main()
