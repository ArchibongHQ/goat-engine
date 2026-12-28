"""WhatsApp jobs fixed temp writers, lane 4551.

Purpose: prove every fixed temp write in create_whatsapp_jobs.py goes
through an exclusive temp inode, so a planted hardlink or symlink at
the old fixed temp name or at the target name is never written
through, and the lane 4530 census ratchet shrank in the same change.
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
SOURCE = (FILES / "create_whatsapp_jobs.py").read_text(encoding="utf-8")

import create_whatsapp_jobs as jobs  # noqa: E402
import fixed_temp_census as census  # noqa: E402


class WhatsappJobsTempWritersTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def _planted_outside(self, target):
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("keep me")
        os.link(outside, target + ".tmp")
        return outside

    def _assert_outside_kept(self, outside):
        with open(outside, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "keep me")

    def test_write_job_planted_hardlink_untouched(self):
        crons = os.path.join(self.dir, "runonce")
        os.makedirs(crons)
        target = jobs.job_file(crons, "job-a", "2026-12-28T06:10:00")
        outside = self._planted_outside(target)
        path = jobs.write_job(crons, "job-a", "2026-12-28T06:10:00",
                              "Title", "Body text", force=False)
        self.assertEqual(path, target)
        self._assert_outside_kept(outside)
        with open(target, encoding="utf-8") as fh:
            self.assertIn("Body text", fh.read())

    def test_write_job_specs_planted_hardlink_untouched(self):
        target = os.path.join(self.dir, "whatsapp_job_specs.json")
        outside = self._planted_outside(target)
        path = jobs.write_job_specs(
            self.dir, "2026-12-28", [{"id": "job-a"}])
        self.assertEqual(path, target)
        self._assert_outside_kept(outside)
        with open(target, encoding="utf-8") as fh:
            text = fh.read()
        doc = json.loads(text)
        self.assertEqual(doc["jobs"], [{"id": "job-a"}])
        self.assertFalse(doc["registered"])
        # Bytes unchanged from the old writer: indent 1, no newline added.
        self.assertEqual(text, json.dumps(doc, indent=1))

    def test_helper_symlink_at_target_replaced_not_followed(self):
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("keep me")
        target = os.path.join(self.dir, "main_chat_board_delivery.txt")
        os.symlink(outside, target)
        jobs._atomic_write_text(target, "fresh text\n")
        self._assert_outside_kept(outside)
        self.assertFalse(os.path.islink(target))
        with open(target, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "fresh text\n")

    def test_helper_preserves_mode_and_new_file_mode(self):
        target = os.path.join(self.dir, "feeling_lucky_message.txt")
        jobs._atomic_write_text(target, "one\n")
        mode = stat.S_IMODE(os.stat(target).st_mode)
        self.assertEqual(mode, 0o644)
        os.chmod(target, 0o600)
        jobs._atomic_write_text(target, "two\n")
        mode = stat.S_IMODE(os.stat(target).st_mode)
        self.assertEqual(mode, 0o600)

    def test_no_fixed_temp_writer_remains_and_census_shrunk(self):
        self.assertNotIn('tmp = path + ".tmp"', SOURCE)
        self.assertEqual(SOURCE.count("_atomic_write_text("), 5)
        self.assertNotIn("create_whatsapp_jobs.py",
                         census.FROZEN_COUNTS)
        self.assertLessEqual(sum(census.FROZEN_COUNTS.values()), 95)


if __name__ == "__main__":
    unittest.main()
