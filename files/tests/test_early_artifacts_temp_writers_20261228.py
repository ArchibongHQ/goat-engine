"""Lane 4980: early report writer must not follow planted links.

Purpose: build_early_report wrote early_report.html through a fixed
report path plus .tmp name, so a planted hardlink or symlink at that
name truncated an outside file, and the failure path unlinked that
fixed name whether this run created it or not. The write now goes
through an exclusive mkstemp inode in the run folder plus os.replace,
and a failed build still removes the stale report.

Inputs: temp run folders with minimal early verdicts and slips and
planted links. Outputs: assertions on the outside file, the report,
modes and the census ratchet. Failure behaviour: any regression
fails by name here.
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import early_artifacts
import fixed_temp_census as census

FILES = Path(__file__).resolve().parents[1]
DATE = "2026-12-28"
GENERATION = "2026-12-28-early-test"


def write_board(run_dir):
    """Write the minimal governed early board the report reads."""
    verdicts = {
        "date": DATE,
        "generation_id": GENERATION,
        "verdicts": [{
            "eventId": 1, "home": "Café FC", "away": "Away FC",
            "verdict": "NO_BET", "no_bet_reason": "Thin data.",
            "kickoff_wat": "2026-12-28 09:00",
        }],
    }
    slips = {
        "date": DATE,
        "generation_id": GENERATION,
        "slips": [{"name": "3 odds", "legs": [],
                   "empty_reason": "No leg reached this slip."}],
    }
    (run_dir / "early_verdicts.json").write_text(
        json.dumps(verdicts), encoding="utf-8")
    (run_dir / "early_slips.json").write_text(
        json.dumps(slips), encoding="utf-8")


class EarlyArtifactsTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        write_board(self.root)
        self.report = self.root / "early_report.html"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        return early_artifacts.build_early_report(
            str(self.root), DATE)

    def test_planted_hardlink_at_fixed_name_untouched(self):
        os.link(self.outside, str(self.report) + ".tmp")
        result = self.build()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertIn("Early board report",
                      self.report.read_text(encoding="utf-8"))

    def test_symlink_at_report_replaced_not_followed(self):
        os.symlink(self.outside, self.report)
        self.build()
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(self.report.is_symlink())
        self.assertEqual(stat.S_IMODE(self.report.stat().st_mode),
                         0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        self.report.write_text("stale", encoding="utf-8")
        os.chmod(self.report, 0o4755)
        self.build()
        self.assertEqual(stat.S_IMODE(self.report.stat().st_mode),
                         0o755)

    def test_new_report_mode_0644_no_temp_left(self):
        self.build()
        self.assertEqual(stat.S_IMODE(self.report.stat().st_mode),
                         0o644)
        self.assertEqual(
            sorted(p.name for p in self.root.iterdir()),
            sorted(["early_verdicts.json", "early_slips.json",
                    "early_report.html", "outside.txt"]))

    def test_failure_removes_stale_report_keeps_planted_file(self):
        self.report.write_text("stale report", encoding="utf-8")
        planted = Path(str(self.report) + ".tmp")
        os.link(self.outside, planted)
        (self.root / "early_slips.json").write_text(
            json.dumps({"date": DATE, "generation_id": "other",
                        "slips": [{"name": "x", "legs": []}]}),
            encoding="utf-8")
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.report.exists())
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertTrue(planted.exists())

    def test_page_bytes_unchanged_shape(self):
        self.build()
        page = self.report.read_bytes()
        self.assertTrue(page.startswith(b"<!DOCTYPE html>\n"))
        self.assertTrue(page.endswith(b"</body></html>\n"))
        self.assertIn("Café FC".encode("utf-8"), page)

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = (FILES / "early_artifacts.py").read_text(
            encoding="utf-8")
        for line in source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("early_artifacts.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 56)


if __name__ == "__main__":
    unittest.main()
