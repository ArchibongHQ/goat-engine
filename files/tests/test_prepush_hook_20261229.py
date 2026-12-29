"""Regression tests for the pre-push affected-test selector."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
import prepush_affected as hook


class PrepushHookTest(unittest.TestCase):
    def test_docs_only_fast_path(self):
        self.assertTrue(hook.is_docs_only(["docs/X.md", "README.md"]))
        self.assertFalse(hook.is_docs_only(["docs/X.md", "files/a.py"]))
        self.assertFalse(hook.is_docs_only([]))

    def test_python_mapping(self):
        modules, unmapped = hook.map_python_tests(
            ["files/booking_caller.py", "files/tests/test_foo.py",
             "files/orphan_module.py"],
            ["files/tests/test_booking_caller.py"])
        self.assertEqual(modules, ["test_booking_caller", "test_foo"])
        self.assertEqual(unmapped, ["files/orphan_module.py"])

    def test_js_mapping(self):
        tests, unmapped = hook.map_js_tests(
            ["app/dashboard.js", "app/orphan.js"],
            ["app/dashboard.test.mjs"])
        self.assertEqual(tests, ["app/dashboard.test.mjs"])
        self.assertEqual(unmapped, ["app/orphan.js"])

    def test_docs_only_main_passes_without_tests(self):
        with mock.patch.object(hook, "changed_files",
                               return_value=["docs/X.md"]):
            self.assertEqual(hook.main(["origin/main"]), 0)

    def test_unmapped_code_fails_closed(self):
        with mock.patch.object(hook, "changed_files",
                               return_value=["files/orphan_module.py"]), \
             mock.patch.object(hook, "list_files", return_value=[]):
            self.assertEqual(hook.main(["origin/main"]), 2)

    def test_load_ceiling_refuses(self):
        with mock.patch.object(hook, "changed_files",
                               return_value=["files/tests/test_foo.py"]), \
             mock.patch.object(hook, "list_files", return_value=[]), \
             mock.patch.object(hook, "load_average", return_value=12.0):
            self.assertEqual(hook.main(["origin/main"]), 2)

    def test_override_skips(self):
        with mock.patch.dict(os.environ, {"GOAT_PREPUSH_SKIP": "1"}):
            self.assertEqual(hook.main(["origin/main"]), 0)

    def test_bad_base_fails_closed(self):
        import subprocess
        with mock.patch.object(
                hook, "changed_files",
                side_effect=subprocess.CalledProcessError(1, "git")):
            self.assertEqual(hook.main(["nope"]), 2)


if __name__ == "__main__":
    unittest.main()
