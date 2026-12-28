#!/usr/bin/env python3
"""Lane 5475: public record artifact writes use exclusive temp inodes.

The dated JSON and markdown artifacts must never be written through a
name planted at the old fixed temp path, a symlink target must be
replaced rather than followed, existing permissions must survive with
special bits masked, new files must land 0o644, and a failed replace
must keep the old target, clean only its own temp, and re-raise.
"""
import json
import os
import stat
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# Stub the feed so only the writer is exercised. The artifact shape is
# the shape calibration_website_feed.build returns to this module.
_feed = types.ModuleType("calibration_website_feed")


def _feed_build(runs_dir):
    return {
        "decisive_picks": 3,
        "wins": 2,
        "hit_rate_pct": 66.7,
        "claimed_confidence_pct": 65.0,
        "mean_clv_pct": 1.5,
        "clv_coverage_pct": 90.0,
        "latest_scored_date": "2026-12-16",
        "status": "thin",
        "claim": "No proven edge yet, caf\u00e9 record.",
        "scored_days": 1,
        "scored_shipped_days": 1,
        "summary_fallback_days": 0,
        "clv_record": {},
        "clv_rolling": {},
        "source": "lane5475 fixture",
    }


_feed.build = _feed_build
sys.modules["calibration_website_feed"] = _feed

import fixed_temp_census as census
import public_record_artifact as pra

JSON_NAME = "public-record-2026-12-16.json"
MD_NAME = "public-record-2026-12-16.md"


class TestPublicRecordArtifactTempWriters(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.runs = os.path.join(self.root, "runs")
        self.out = os.path.join(self.root, "out")
        os.makedirs(self.runs)
        os.makedirs(self.out)
        self.json_path = os.path.join(self.out, JSON_NAME)
        self.md_path = os.path.join(self.out, MD_NAME)
        self._umask = os.umask(0o077)
        self.addCleanup(os.umask, self._umask)

    def _mode(self, path):
        return stat.S_IMODE(os.lstat(path).st_mode)

    def test_planted_hardlinks_at_fixed_temp_names_untouched(self):
        victims = []
        for name in (JSON_NAME, MD_NAME):
            victim = os.path.join(self.root, "victim-" + name)
            with open(victim, "w", encoding="utf-8") as f:
                f.write("victim " + name)
            os.link(victim, os.path.join(self.out, name + ".tmp"))
            victims.append(victim)
        artifact, paths = pra.write(self.runs, self.out)
        self.assertEqual(paths, [self.json_path, self.md_path])
        for victim, name in zip(victims, (JSON_NAME, MD_NAME)):
            with open(victim, encoding="utf-8") as f:
                self.assertEqual(f.read(), "victim " + name)
        with open(self.json_path, "rb") as f:
            self.assertEqual(
                f.read(),
                (json.dumps(artifact, indent=2) + "\n").encode("utf-8"))
        with open(self.md_path, "rb") as f:
            self.assertEqual(
                f.read(), pra.render_markdown(artifact).encode("utf-8"))

    def test_symlink_targets_replaced_not_followed_mode_0644(self):
        victims = []
        for path in (self.json_path, self.md_path):
            victim = path + ".victim"
            with open(victim, "w", encoding="utf-8") as f:
                f.write("victim")
            os.symlink(victim, path)
            victims.append(victim)
        pra.write(self.runs, self.out)
        for victim, path in zip(victims, (self.json_path, self.md_path)):
            with open(victim, encoding="utf-8") as f:
                self.assertEqual(f.read(), "victim")
            self.assertFalse(os.path.islink(path))
            self.assertEqual(self._mode(path), 0o644)

    def test_existing_modes_preserved_special_bits_masked(self):
        for path, mode in ((self.json_path, 0o4751), (self.md_path, 0o640)):
            with open(path, "w", encoding="utf-8") as f:
                f.write("old")
            os.chmod(path, mode)
        pra.write(self.runs, self.out)
        self.assertEqual(self._mode(self.json_path), 0o751)
        self.assertEqual(self._mode(self.md_path), 0o640)

    def test_new_files_mode_0644_under_restrictive_umask(self):
        pra.write(self.runs, self.out)
        self.assertEqual(self._mode(self.json_path), 0o644)
        self.assertEqual(self._mode(self.md_path), 0o644)
        self.assertEqual(sorted(os.listdir(self.out)), [JSON_NAME, MD_NAME])

    def test_failed_replace_keeps_old_target_cleans_own_temp_reraises(self):
        for path in (self.json_path, self.md_path):
            with open(path, "w", encoding="utf-8") as f:
                f.write("old " + os.path.basename(path))
        real_replace = os.replace
        calls = []

        def flaky_replace(src, dst):
            calls.append(dst)
            if len(calls) == 2:
                raise OSError("replace refused")
            return real_replace(src, dst)

        with mock.patch.object(pra.os, "replace", flaky_replace):
            with self.assertRaises(OSError):
                pra.write(self.runs, self.out)
        with open(self.md_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "old " + MD_NAME)
        self.assertEqual(sorted(os.listdir(self.out)), [JSON_NAME, MD_NAME])

    def test_publish_surface_refusal_and_census_ratchet(self):
        with self.assertRaises(ValueError):
            pra.write(self.runs, os.path.join(self.root, "app", "web-home"))
        self.assertNotIn("public_record_artifact.py", census.FROZEN_COUNTS)
        self.assertEqual(sum(census.FROZEN_COUNTS.values()), 27)
        self.assertEqual(sorted(census.FROZEN_COUNTS)[0], "rebook_commit.py")
        with open(pra.__file__, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(
            [line for line in lines if census.is_fixed_temp_line(line)], [])


if __name__ == "__main__":
    unittest.main()
