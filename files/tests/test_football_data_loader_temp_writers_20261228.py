"""Lane 5130: events writer must not follow planted links.

Purpose: attach_to_events wrote events.json back through a fixed
events path plus .fd_tmp name, so a planted hardlink or symlink at
that name truncated an outside file. The write now goes through an
exclusive mkstemp inode in the target folder plus os.replace.

Inputs: temp run folders with planted links and an events.json.
football_data_loader.py is import safe behind a main guard, so the
test imports the real module and drives attach_to_events and the
write helper directly. Outputs: assertions on the outside file,
bytes, modes and return counts, and the census ratchet. Failure
behaviour: any regression fails by name here.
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

import fixed_temp_census as census
import football_data_loader as fd

FILES = Path(__file__).resolve().parents[1]
EVENTS = [
    {"eventId": "sr:match:1", "home": "Café", "away": "Away"},
    {"eventId": "sr:match:2", "home": "Home", "away": "Away"},
]
RESULT = {"status": "ok", "blocks": {
    "sr:match:1": {"source": "football-data.co.uk", "covered": True}}}


class FootballDataLoaderTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.outside = self.root / "outside.txt"
        self.outside.write_text("keep me\n", encoding="utf-8")
        self.run = self.root / "run"
        self.run.mkdir()
        self.events_path = self.run / "events.json"
        self.events_path.write_text(json.dumps(EVENTS), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_planted_hardlink_at_fixed_name_untouched(self):
        os.link(self.outside, str(self.events_path) + ".fd_tmp")
        attached, covered = fd.attach_to_events(str(self.run), RESULT)
        self.assertEqual((attached, covered), (2, 1))
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        events = json.loads(self.events_path.read_text(encoding="utf-8"))
        self.assertTrue(events[0]["football_data"]["covered"])
        self.assertFalse(events[1]["football_data"]["covered"])

    def test_symlink_at_target_replaced_not_followed(self):
        target = self.root / "events.json"
        os.symlink(self.outside, target)
        fd._write_events_atomic(str(target), "[]")
        self.assertEqual(self.outside.read_text(encoding="utf-8"),
                         "keep me\n")
        self.assertFalse(target.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

    def test_existing_mode_preserved_special_bits_masked(self):
        target = self.root / "events.json"
        target.write_text("[]", encoding="utf-8")
        os.chmod(target, 0o4640)
        fd._write_events_atomic(str(target), "[]")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

    def test_new_file_mode_0644_no_temp_left(self):
        target = self.root / "events.json"
        fd._write_events_atomic(str(target), "[]")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["events.json", "run", "outside.txt"]))

    def test_failure_keeps_old_target_and_cleans_temp(self):
        target = self.root / "events.json"
        target.write_text("[]", encoding="utf-8")
        with mock.patch.object(fd.os, "replace",
                               side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                fd._write_events_atomic(str(target), "[]")
        self.assertEqual(target.read_text(encoding="utf-8"), "[]")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),
                         sorted(["events.json", "run", "outside.txt"]))

    def test_attach_failure_returns_zero_zero_keeps_events(self):
        before = self.events_path.read_bytes()
        with mock.patch.object(fd.os, "replace",
                               side_effect=OSError("boom")):
            attached, covered = fd.attach_to_events(str(self.run), RESULT)
        self.assertEqual((attached, covered), (0, 0))
        self.assertEqual(self.events_path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.run.iterdir()),
                         ["events.json"])

    def test_missing_folder_raises_and_creates_nothing(self):
        target = self.root / "missing" / "events.json"
        with self.assertRaises(OSError):
            fd._write_events_atomic(str(target), "[]")
        self.assertFalse((self.root / "missing").exists())

    def test_byte_format_unchanged(self):
        attached, covered = fd.attach_to_events(str(self.run), RESULT)
        self.assertEqual((attached, covered), (2, 1))
        raw = self.events_path.read_bytes()
        events = json.loads(raw.decode("utf-8"))
        self.assertEqual(raw, json.dumps(events).encode("utf-8"))
        self.assertFalse(raw.endswith(b"\n"))

    def test_no_fixed_temp_line_and_census_shrunk(self):
        source = (FILES / "football_data_loader.py").read_text(
            encoding="utf-8")
        for line in source.splitlines():
            self.assertFalse(census.is_fixed_temp_line(line), line)
        self.assertNotIn("football_data_loader.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 46)


if __name__ == "__main__":
    unittest.main()
