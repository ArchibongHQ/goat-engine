"""Acceptance temp fallback: 17 Dec 2026 strategy acceptance failed
mutant-red on a short /tmp and checklist-final then died ENOSPC copying
into the same short /tmp. Steps 4-5 must share one resolved temp root,
falling back beside the run folder when the system temp is short, and
must fail closed (never copy) when no root has room.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import acceptance  # noqa: E402


class _Usage:
    def __init__(self, free_mb):
        self.free = free_mb * 1024 * 1024


class ResolveTempRootTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="acc_tmp_test_")
        self.run = os.path.join(self.td, "2026-12-18")
        os.makedirs(self.run)

    def test_short_system_temp_falls_back_beside_run_folder(self):
        def usage(path):
            return _Usage(44 if path == "/tmp" else 50000)
        with mock.patch.object(acceptance.tempfile, "gettempdir",
                               return_value="/tmp"), \
                mock.patch.object(acceptance.shutil, "disk_usage", usage):
            ok, free_mb, root, fell_back = acceptance.resolve_temp_root(self.run)
        self.assertTrue(ok)
        self.assertTrue(fell_back)
        self.assertEqual(os.path.dirname(root), self.td)
        self.assertTrue(os.path.isdir(root))
        # Run folder itself is never written to.
        self.assertEqual(os.listdir(self.run), [])

    def test_roomy_system_temp_is_used_as_is(self):
        with mock.patch.object(acceptance.tempfile, "gettempdir",
                               return_value="/tmp"), \
                mock.patch.object(acceptance.shutil, "disk_usage",
                                  lambda p: _Usage(50000)):
            ok, free_mb, root, fell_back = acceptance.resolve_temp_root(self.run)
        self.assertTrue(ok)
        self.assertFalse(fell_back)
        self.assertEqual(root, "/tmp")

    def test_no_room_anywhere_fails_closed(self):
        with mock.patch.object(acceptance.tempfile, "gettempdir",
                               return_value="/tmp"), \
                mock.patch.object(acceptance.shutil, "disk_usage",
                                  lambda p: _Usage(10)):
            ok, free_mb, root, fell_back = acceptance.resolve_temp_root(self.run)
        self.assertFalse(ok)

    def test_checklist_step_is_gated_on_temp_space(self):
        src = open(os.path.join(os.path.dirname(__file__), "..",
                                "acceptance.py"), encoding="utf-8").read()
        # Both temp steps must use the resolved root, not bare /tmp.
        self.assertEqual(src.count('TemporaryDirectory(prefix="acceptance_'),
                         src.count("dir=_tmp_root)"))


if __name__ == "__main__":
    unittest.main()
