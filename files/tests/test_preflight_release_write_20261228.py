"""Lane 4496: record_release must never truncate through a planted link.

record_release writes release_sha.json in the live folder. Plain open
for write follows a planted symlink or hardlink at that name and
truncates the outside file. The write must go through an exclusive
temp file in the live folder plus replace, so the planted entry is
replaced itself and the outside file is never touched.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import preflight  # noqa: E402


class RecordReleaseWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.repo = os.path.join(root, "repo")
        self.live = os.path.join(root, "live")
        self.outside = os.path.join(root, "outside.txt")
        for d in (self.repo, self.live):
            os.makedirs(d)
            with open(os.path.join(d, "gate_modules_manifest.json"), "w") as f:
                json.dump({"modules": ["a.py"], "import_closure": []}, f)
            with open(os.path.join(d, "a.py"), "w") as f:
                f.write("x = 1\n")
        with open(self.outside, "w") as f:
            f.write("outside bytes\n")

    def tearDown(self):
        self.tmp.cleanup()

    def _outside_intact(self):
        with open(self.outside) as f:
            self.assertEqual(f.read(), "outside bytes\n")

    def _record_on_disk(self):
        path = os.path.join(self.live, "release_sha.json")
        self.assertFalse(os.path.islink(path))
        with open(path) as f:
            return json.load(f)

    def test_planted_hardlink_outside_untouched(self):
        os.link(self.outside, os.path.join(self.live, "release_sha.json"))
        path, record = preflight.record_release(self.repo, self.live)
        self._outside_intact()
        self.assertEqual(self._record_on_disk(), record)
        self.assertEqual(os.path.basename(path), "release_sha.json")

    def test_planted_symlink_outside_untouched(self):
        os.symlink(self.outside, os.path.join(self.live, "release_sha.json"))
        path, record = preflight.record_release(self.repo, self.live)
        self._outside_intact()
        self.assertEqual(self._record_on_disk(), record)

    def test_lawful_write_record_shape_and_no_temp_left(self):
        path, record = preflight.record_release(self.repo, self.live)
        self.assertEqual(sorted(record),
                         ["manifest_digest", "recorded_at", "sha"])
        with open(path) as f:
            text = f.read()
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(json.loads(text), record)
        self.assertEqual(sorted(os.listdir(self.live)),
                         ["a.py", "gate_modules_manifest.json",
                          "release_sha.json"])

    def test_mode_preserved_new_0644_and_link_mode_not_lent(self):
        if os.name == "nt":
            return
        path = os.path.join(self.live, "release_sha.json")
        preflight.record_release(self.repo, self.live)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o644)
        os.chmod(path, 0o640)
        preflight.record_release(self.repo, self.live)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o640)
        os.unlink(path)
        os.chmod(self.outside, 0o777)
        os.symlink(self.outside, path)
        preflight.record_release(self.repo, self.live)
        self._outside_intact()
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o644)

    def test_no_plain_open_for_write_on_release_path(self):
        src_path = os.path.join(os.path.dirname(__file__), "..",
                                "preflight.py")
        with open(src_path) as f:
            src = f.read()
        self.assertNotIn('open(path, "w"', src)


if __name__ == "__main__":
    unittest.main()
