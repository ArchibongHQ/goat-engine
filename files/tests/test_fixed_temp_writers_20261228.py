"""Lane 4483 slice B: fixed temp writers must not write through links.

A planted hardlink or symlink at the old fixed .tmp name, or at the
target name itself, must never truncate the outside file it points
at. Every write goes through an exclusive temp plus replace.
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(FILES, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FixedTempWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.outside = os.path.join(self.tmp.name, "outside.txt")
        with open(self.outside, "w", encoding="utf-8") as f:
            f.write("outside original")

    def assert_outside_untouched(self):
        with open(self.outside, encoding="utf-8") as f:
            self.assertEqual(f.read(), "outside original")

    def test_emit_withheld_json_planted_tmp_hardlink(self):
        mod = _load("emit_withheld")
        target = os.path.join(self.tmp.name, "withheld_2026-12-28.json")
        os.link(self.outside, target + ".tmp")
        mod._atomic_write_json(target, {"fixed": False})
        self.assert_outside_untouched()
        with open(target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"fixed": False})

    def test_emit_withheld_page_planted_symlink(self):
        mod = _load("emit_withheld")
        target = os.path.join(self.tmp.name, "withheld.html")
        os.symlink(self.outside, target)
        mod._atomic_write_bytes(target, b"<html>page</html>")
        self.assert_outside_untouched()
        with open(target, "rb") as f:
            self.assertEqual(f.read(), b"<html>page</html>")
        self.assertFalse(os.path.islink(target))

    def test_withheld_page_planted_symlink(self):
        mod = _load("withheld_page")
        run_dir = os.path.join(self.tmp.name, "2026-12-28")
        os.makedirs(run_dir)
        checklist = {"items": [{
            "id": "gate", "title": "Gate", "status": "FAIL",
            "blocking": True, "evidence": "red"}]}
        with open(os.path.join(run_dir, "checklist.json"), "w",
                  encoding="utf-8") as f:
            json.dump(checklist, f)
        os.symlink(self.outside, os.path.join(run_dir, "withheld.html"))
        out, fails = mod.build_withheld_page(run_dir)
        self.assert_outside_untouched()
        self.assertGreaterEqual(fails, 1)
        self.assertFalse(os.path.islink(out))
        with open(out, encoding="utf-8") as f:
            self.assertIn("2026-12-28", f.read())

    def test_sync_saved_crons_planted_tmp_hardlink(self):
        mod = _load("sync_saved_crons")
        saved = os.path.join(self.tmp.name, "saved.md")
        frontmatter = "---\nname: test\nenabled: true\n---\n"
        with open(saved, "w", encoding="utf-8") as f:
            f.write(frontmatter + "old body\n")
        os.link(self.outside, saved + ".tmp")
        new_text = frontmatter + "new body\n"
        row = {"action": "update", "name": "test",
               "saved_path": saved, "new_text": new_text,
               "_saved_frontmatter": frontmatter,
               "repo_body_sha256": mod._sha("new body\n"),
               "saved_enabled": "true", "saved_schedule": None}
        applied = mod.apply_sync([row])
        self.assert_outside_untouched()
        self.assertEqual(applied, ["test"])
        with open(saved, encoding="utf-8") as f:
            self.assertEqual(f.read(), new_text)

    def test_existing_mode_preserved(self):
        mod = _load("withheld_page")
        target = os.path.join(self.tmp.name, "page.html")
        with open(target, "w", encoding="utf-8") as f:
            f.write("old")
        os.chmod(target, 0o640)
        mod._atomic_write_bytes(target, b"new")
        self.assertEqual(os.stat(target).st_mode & 0o777, 0o640)

    def test_symlink_target_mode_and_setuid_never_carry(self):
        # Fresh review 30 Dec 2026: mode must come from lstat of a
        # regular target only. A symlink to a 0o777 outside file and
        # a setuid existing target must not widen the written file.
        for name in ("emit_withheld", "withheld_page",
                     "sync_saved_crons"):
            mod = _load(name)
            os.chmod(self.outside, 0o777)
            target = os.path.join(self.tmp.name, name + ".out")
            os.symlink(self.outside, target)
            mod._atomic_write_bytes(target, b"new")
            self.assertEqual(os.stat(target).st_mode & 0o7777, 0o644, name)
            os.chmod(target, 0o4644)
            mod._atomic_write_bytes(target, b"newer")
            self.assertEqual(os.stat(target).st_mode & 0o7777, 0o644, name)
        self.assert_outside_untouched()

    def test_no_fixed_tmp_open_in_writers(self):
        for name in ("emit_withheld", "withheld_page",
                     "sync_saved_crons"):
            with open(os.path.join(FILES, name + ".py"),
                      encoding="utf-8") as f:
                src = f.read()
            self.assertNotIn('+ ".tmp"', src, name)
            self.assertIsNone(
                re.search(r'(?<!fd)open\([^)]*,\s*"(?:w|wb|a|ab)"', src),
                name)


if __name__ == "__main__":
    unittest.main()
