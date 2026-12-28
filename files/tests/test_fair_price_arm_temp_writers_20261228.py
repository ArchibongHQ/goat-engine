"""Lane 5109: fair price report writer must not follow planted links.

Purpose: main wrote the nightly report JSON through a fixed output
path plus .tmp name, so a planted hardlink or symlink at that name
truncated an outside file. The write now goes through an exclusive
mkstemp inode in the target folder plus os.replace.

Inputs: temp folders with planted links and one valid arm row.
fair_price_arm.py is import safe behind a main guard, so the test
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

import fair_price_arm as fair
import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]
ROW = {
    "date": "2026-12-27",
    "market": "1X2",
    "specifier": "",
    "outcome_name": "Home",
    "live_prob": 0.55,
    "model_prob": 0.52,
    "blend_prob": 0.54,
    "fair_odds": 1.9,
    "outcome": 1,
}


class FairPriceArmTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.rows = self.root / "rows.json"
        self.rows.write_text(json.dumps([ROW]), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, target):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fair.main(["--rows", str(self.rows),
                              "--out", str(target)])
        return code, out.getvalue()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        target = self.root / "report.json"
        os.link(self.outside, str(target) + ".tmp")
        code, _printed = self.run_main(target)
        self.assertEqual(code, 0)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        report = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(report["kind"], "fair_price_arm_nightly")

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "report.json"
        os.symlink(self.outside, target)
        code, _printed = self.run_main(target)
        self.assertEqual(code, 0)
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "report.json"
        target.write_text("{}", encoding="utf-8")
        os.chmod(target, 0o4640)
        fair._write_report_atomic(str(target), "{}\n")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "report.json"
        fair._write_report_atomic(str(target), "{}\n")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["report.json", "rows.json",
                                 "outside.txt"]))

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "report.json"
        target.write_text("{}", encoding="utf-8")
        with mock.patch.object(fair.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                fair._write_report_atomic(str(target), "{}\n")
        self.assertEqual(target.read_text(encoding="utf-8"), "{}")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["report.json", "rows.json",
                                 "outside.txt"]))

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "report.json"
        with self.assertRaises(OSError):
            fair._write_report_atomic(str(target), "{}\n")
        self.assertFalse((self.root / "missing").exists())

    def test_byte_format_unchanged(self):
        target = self.root / "report.json"
        code, printed = self.run_main(target)
        self.assertEqual(code, 0)
        self.assertEqual(target.read_bytes(),
                         printed.encode("utf-8"))
        self.assertTrue(printed.endswith("}\n"))
        self.assertFalse(printed.endswith("}\n\n"))

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = (FILES / "fair_price_arm.py").read_text(
            encoding="utf-8")
        for line in source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("fair_price_arm.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 48)


if __name__ == "__main__":
    unittest.main()
