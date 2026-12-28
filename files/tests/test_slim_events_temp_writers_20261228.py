"""Slim events fixed temp writers, lane 4576.

Purpose: prove both fixed temp writes in slim_events.py main go
through exclusive temp inodes, so a planted hardlink or symlink at
the old fixed temp names or at the target name is never written
through, output bytes stay unchanged, and the lane 4530 census
ratchet shrank in the same change.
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

FILES = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FILES))
SOURCE = (FILES / "slim_events.py").read_text(encoding="utf-8")

import fixed_temp_census as census  # noqa: E402
import slim_events  # noqa: E402

EVENTS = {
    "date": "2026-12-28",
    "events": [
        {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "league": "Test League", "odds": {"1": 2.0},
         "gismo_raw": {"drop": "me"},
         "stats": {"form": ["W"], "season_docs": {"drop": "me"}}},
        {"eventId": "sr:match:2", "home": "Second FC",
         "away": "Third FC", "league": "Test League",
         "stats": {"h2h": []}},
    ],
}
EXPECTED = {
    "date": "2026-12-28",
    "events": [
        {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "league": "Test League", "odds": {"1": 2.0},
         "stats": {"form": ["W"]}},
        {"eventId": "sr:match:2", "home": "Second FC",
         "away": "Third FC", "league": "Test League",
         "stats": {"h2h": []}},
    ],
}


class SlimEventsTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, "events.json")
        self.dst = os.path.join(self.dir, "events_story.json")
        with open(self.src, "w", encoding="utf-8") as fh:
            json.dump(EVENTS, fh)

    def _run(self):
        with contextlib.redirect_stdout(io.StringIO()):
            slim_events.main([self.src, self.dst])

    def _planted_outside(self, name):
        outside = os.path.join(self.dir, name)
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("keep me")
        return outside

    def _assert_outside_kept(self, outside):
        with open(outside, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "keep me")

    def _assert_output_exact(self):
        with open(self.dst, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(json.loads(text), EXPECTED)
        # Bytes unchanged from the old writer: compact separators,
        # date wrapper first, no trailing newline added.
        body = ",".join(
            json.dumps(row, ensure_ascii=False, separators=(",", ":"))
            for row in EXPECTED["events"])
        self.assertEqual(
            text, '{"date":"2026-12-28","events":[' + body + "]}")

    def test_planted_hardlinks_at_old_fixed_names_untouched(self):
        body_outside = self._planted_outside("body_outside.txt")
        os.link(body_outside, self.dst + ".body.tmp")
        tmp_outside = self._planted_outside("tmp_outside.txt")
        os.link(tmp_outside, self.dst + ".tmp")
        self._run()
        self._assert_outside_kept(body_outside)
        self._assert_outside_kept(tmp_outside)
        self._assert_output_exact()

    def test_symlink_at_target_replaced_not_followed(self):
        outside = self._planted_outside("outside.txt")
        os.symlink(outside, self.dst)
        self._run()
        self._assert_outside_kept(outside)
        self.assertFalse(os.path.islink(self.dst))
        self._assert_output_exact()

    def test_mode_preserved_and_new_file_mode(self):
        self._run()
        mode = stat.S_IMODE(os.stat(self.dst).st_mode)
        self.assertEqual(mode, 0o644)
        os.chmod(self.dst, 0o600)
        self._run()
        mode = stat.S_IMODE(os.stat(self.dst).st_mode)
        self.assertEqual(mode, 0o600)

    def test_failure_leaves_no_temp_and_keeps_old_target(self):
        with open(self.dst, "w", encoding="utf-8") as fh:
            fh.write("old board")
        with open(self.src, "w", encoding="utf-8") as fh:
            fh.write('{"date":"2026-12-28","events":[{"eventId":')
        with self.assertRaises(ValueError):
            self._run()
        with open(self.dst, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "old board")
        leftovers = [name for name in os.listdir(self.dir)
                     if name not in ("events.json", "events_story.json")]
        self.assertEqual(leftovers, [])

    def test_no_fixed_temp_writer_remains_and_census_shrunk(self):
        self.assertNotIn('dst + ".body.tmp"', SOURCE)
        self.assertNotIn('dst + ".tmp"', SOURCE)
        self.assertIn("mkstemp", SOURCE)
        self.assertNotIn("slim_events.py", census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 95)


if __name__ == "__main__":
    unittest.main()
