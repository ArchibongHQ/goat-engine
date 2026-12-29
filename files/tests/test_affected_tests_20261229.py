"""Affected-test selector: draft CI runs less, never blind."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import affected_tests


class AffectedTests(unittest.TestCase):
    def test_docs_only_selects_nothing(self):
        self.assertEqual(affected_tests.select(["docs/X.md", "README.md"]), [])

    def test_changed_test_selects_itself(self):
        self.assertEqual(
            affected_tests.select(["files/tests/test_suite_shard.py"]),
            ["test_suite_shard"])

    def test_unmapped_production_selects_all(self):
        self.assertEqual(
            affected_tests.select(["files/zzz_unmapped_module.py"]),
            affected_tests.all_modules())

    def test_stem_match_selects_related(self):
        hits = affected_tests.select(["files/suite_shard.py"])
        self.assertIn("test_suite_shard", hits)


if __name__ == "__main__":
    unittest.main()
