"""Pi-ratings events attach write must not follow a planted name.

Purpose: prove attach_to_events stores the updated events list
through an exclusive temp inode, so a hardlink or symlink planted
at the old fixed .pi_tmp name, or at events.json itself, never
truncates an outside file, and the written JSON bytes stay
exactly as before.
Inputs: temporary run and football-data folders per test, empty
ratings so every fixture block is the honest uncovered fallback.
Outputs: assertions only.
Failure behaviour: a failed replace keeps the old events.json,
removes only its own temp, and returns ((0, 0), []) under the
existing contract. A missing events.json creates nothing.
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
import pi_ratings as pr

EVENTS = [{"eventId": "ev1", "home": "A", "away": "B"}]


class AttachToEventsTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.run_dir = self.root / "run"
        self.fd_dir = self.root / "fd"
        self.run_dir.mkdir()
        self.fd_dir.mkdir()
        self.target = self.run_dir / "events.json"

    def write_events(self, events=EVENTS):
        self.target.write_text(json.dumps(events), encoding="utf-8")

    def attach(self):
        return pr.attach_to_events(str(self.run_dir), {},
                                   str(self.fd_dir), "2026-12-28")

    def expected_bytes(self):
        events = json.loads(json.dumps(EVENTS))
        for ev in events:
            ev["pi_ratings"] = pr.build_fixture_block(
                {}, None, None, None, "2026-12-28")
        return json.dumps(events).encode("utf-8")

    def test_planted_hardlink_at_old_fixed_name_untouched(self):
        self.write_events()
        outside = self.root / "outside.txt"
        outside.write_text("keep me", encoding="utf-8")
        os.link(outside, self.run_dir / "events.json.pi_tmp")
        result, blocks = self.attach()
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")
        self.assertEqual(result, (1, 0))
        self.assertEqual(len(blocks), 1)
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self.root / "outside.txt"
        outside.write_text(json.dumps(EVENTS), encoding="utf-8")
        os.symlink(outside, self.target)
        result, _blocks = self.attach()
        self.assertEqual(outside.read_text(encoding="utf-8"),
                         json.dumps(EVENTS))
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(result, (1, 0))
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_existing_mode_preserved_special_bits_masked(self):
        self.write_events()
        os.chmod(self.target, 0o4751)
        self.attach()
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o751)

    def test_symlink_target_gets_mode_0644(self):
        outside = self.root / "outside.txt"
        outside.write_text(json.dumps(EVENTS), encoding="utf-8")
        os.chmod(outside, 0o600)
        os.symlink(outside, self.target)
        self.attach()
        self.assertEqual(
            stat.S_IMODE(os.lstat(self.target).st_mode), 0o644)

    def test_failed_replace_keeps_old_target_and_cleans_temp(self):
        self.write_events()
        old = self.target.read_bytes()
        with mock.patch.object(pr.os, "replace",
                               side_effect=OSError("boom")):
            result, blocks = self.attach()
        self.assertEqual(result, (0, 0))
        self.assertEqual(blocks, [])
        self.assertEqual(self.target.read_bytes(), old)
        names = sorted(p.name for p in self.run_dir.iterdir())
        self.assertEqual(names, ["events.json"])

    def test_bytes_exact(self):
        self.write_events()
        self.attach()
        self.assertEqual(self.target.read_bytes(), self.expected_bytes())

    def test_missing_events_creates_nothing(self):
        result, blocks = self.attach()
        self.assertEqual(result, (0, 0))
        self.assertEqual(blocks, [])
        self.assertEqual(list(self.run_dir.iterdir()), [])

    def test_no_fixed_temp_line_left(self):
        source = (Path(__file__).resolve().parents[1]
                  / "pi_ratings.py").read_text(encoding="utf-8")
        found = [line for line in source.splitlines()
                 if fixed_temp_census.is_fixed_temp_line(line)]
        self.assertEqual(found, [])

    def test_census_ratchet_shrunk(self):
        self.assertNotIn("pi_ratings.py",
                         fixed_temp_census.FROZEN_COUNTS)
        self.assertEqual(
            sum(fixed_temp_census.FROZEN_COUNTS.values()), 33)


if __name__ == "__main__":
    unittest.main()
