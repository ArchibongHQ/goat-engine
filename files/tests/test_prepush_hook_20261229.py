"""Regression tests for the pre-push affected-test selector."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
import prepush_affected as hook


class PrepushHookTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(hook, "dirty_tracked", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_docs_only_fast_path(self):
        self.assertTrue(hook.is_docs_only(["docs/X.md", "README.md"]))
        self.assertFalse(hook.is_docs_only(["docs/X.md", "files/a.py"]))
        self.assertFalse(hook.is_docs_only([]))
        self.assertFalse(hook.is_docs_only(["requirements.txt"]))
        self.assertFalse(hook.is_docs_only(["docs/registry.json"]))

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
            self.assertEqual(hook.main(["origin/main"], stdin_text=""), 0)

    def test_unmapped_code_fails_closed(self):
        with mock.patch.object(hook, "changed_files",
                               return_value=["files/orphan_module.py"]), \
             mock.patch.object(hook, "list_files", return_value=[]):
            self.assertEqual(hook.main(["origin/main"], stdin_text=""), 2)

    def test_load_ceiling_refuses(self):
        with mock.patch.object(hook, "changed_files",
                               return_value=["files/tests/test_foo.py"]), \
             mock.patch.object(hook, "list_files", return_value=[]), \
             mock.patch.object(hook, "load_average", return_value=12.0):
            self.assertEqual(hook.main(["origin/main"], stdin_text=""), 2)

    def test_override_skips(self):
        with mock.patch.dict(os.environ, {"GOAT_PREPUSH_SKIP": "1"}):
            self.assertEqual(hook.main(["origin/main"], stdin_text=""), 0)

    def test_non_code_unmapped_fails_closed(self):
        with mock.patch.object(hook, "changed_files",
                               return_value=["files/x.json",
                                             "files/tests/test_foo.py"]), \
             mock.patch.object(hook, "list_files", return_value=[]):
            self.assertEqual(hook.main(["origin/main"], stdin_text=""), 2)

    def test_parse_push_refs_and_self_mapping(self):
        refs = hook.parse_push_refs(
            "refs/heads/a abc refs/heads/a def\n")
        self.assertEqual(refs, [("abc", "def")])
        modules, unmapped = hook.map_python_tests(
            ["scripts/prepush_affected.py"],
            ["files/tests/test_prepush_hook_20261229.py"])
        self.assertEqual(modules, ["test_prepush_hook_20261229"])
        self.assertEqual(unmapped, [])

    def test_false_mapping_and_multi_ref_refuse(self):
        modules, unmapped = hook.map_python_tests(
            ["files/book.py"], ["files/tests/test_booking.py"])
        self.assertEqual(modules, [])
        self.assertEqual(unmapped, ["files/book.py"])
        self.assertEqual(hook.main(
            ["origin/main"],
            stdin_text="r a r b\nr c r d\n"), 2)
        self.assertFalse(hook.is_docs_only(["files/tests/fixture.md"]))

    def test_bad_base_fails_closed(self):
        import subprocess
        with mock.patch.object(
                hook, "changed_files",
                side_effect=subprocess.CalledProcessError(1, "git")):
            self.assertEqual(hook.main(["nope"], stdin_text=""), 2)


if __name__ == "__main__":
    unittest.main()

