"""Regression tests for the 20 Dec 2026 final nightly failures.

Two causes, both in plain-function test modules:

1. A module-level registration loop leaves its loop variable bound
   to the TestCase class itself, so the unittest loader finds the
   same class under two names and runs every test in the module
   twice. The flags-on nightly showed this as two identical
   test_today_board_recompute errors.
2. test_today_board_recompute read the recorded 18 Dec 2026
   verdicts by plain path only. Daily archival gzips that file in
   place, so the plain path vanished and the test errored with
   FileNotFoundError instead of reading the archived form.
"""
import gzip
import importlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

PLAIN_MODULES = ("test_a2_verifier", "test_new_slips_spec",
                 "test_slip_blocking")


class PlainRegistrationTest(unittest.TestCase):
    def test_each_plain_module_registers_each_test_once(self):
        loader = unittest.TestLoader()
        for name in PLAIN_MODULES:
            module = importlib.import_module(name)
            aliases = [key for key, value in vars(module).items()
                       if value is module._PlainFunctionTests]
            self.assertEqual(
                aliases, ["_PlainFunctionTests"],
                "%s exposes its TestCase under %r, so the loader "
                "runs every test once per alias" % (name, aliases))
            plain = [key for key, value in vars(module).items()
                     if key.startswith("test_") and callable(value)
                     and getattr(value, "__module__", None) == name]
            suite = loader.loadTestsFromModule(module)
            self.assertEqual(
                suite.countTestCases(), len(plain),
                "%s loader count %d, plain tests %d"
                % (name, suite.countTestCases(), len(plain)))


class ArchivedVerdictsTest(unittest.TestCase):
    def test_verdicts_load_from_archived_gzip_only(self):
        module = importlib.import_module("test_new_slips_spec")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "verdicts.json")
            with gzip.open(path + ".gz", "wt", encoding="utf-8") as fh:
                json.dump({"verdicts": [{"eventId": "sr:match:1"}]}, fh)
            self.assertFalse(os.path.exists(path))
            # The merged fix reads through ci_skip.load_json_file,
            # imported into the spec module. Pin that exact reader.
            verdicts = module.load_json_file(path)["verdicts"]
            self.assertEqual(verdicts, [{"eventId": "sr:match:1"}])


if __name__ == "__main__":
    unittest.main()
