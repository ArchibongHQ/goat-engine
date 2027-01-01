"""Regression test for the pre-resolved 1321 skip register merge.

Purpose: pin that both symlink skip sites from PR 1316 and PR 1321
survive exactly once in docs/qa-skip-register.md at their true merged
line numbers, with the PR 1327 moved ledger row retained. Inputs: the
checked-in register, the merged test file and skip_register_truth.
Outputs: unittest assertions.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
ROOT = os.path.dirname(FILES)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import skip_register_truth as truth


def register_text():
    with open(os.path.join(ROOT, "docs", "qa-skip-register.md"),
              encoding="utf-8") as handle:
        return handle.read()


class SkipRegisterMergeTest(unittest.TestCase):
    def test_both_oracle_symlink_rows_survive_once(self):
        rows = [line for line in register_text().splitlines()
                if "test_oracle_xg_plumbing.py:" in line]
        self.assertEqual(len(rows), 2, rows)
        first = [row for row in rows
                 if "football-data temp link refusal" in row]
        second = [row for row in rows
                  if "env interpreter symlink acceptance" in row]
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertTrue(first[0].startswith(
            "| files/tests/test_oracle_xg_plumbing.py:1109 |"))
        self.assertTrue(second[0].startswith(
            "| files/tests/test_oracle_xg_plumbing.py:1480 |"))
        for row in rows:
            self.assertIn("symlinks not supported here", row)
            self.assertIn("Peter Archibong", row)
            self.assertIn("2027-01-23", row)

    def test_1327_ledger_row_keeps_moved_line(self):
        rows = [line for line in register_text().splitlines()
                if "test_d30_append_only_ledger.py:" in line]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith(
            "| files/tests/test_d30_append_only_ledger.py:283 |"))

    def test_mechanically_clean_register(self):
        report = truth.check_register(ROOT)
        self.assertTrue(report["clean"], report["violations"])
        self.assertEqual(report["counts"]["missing_rows"], 0)
        self.assertEqual(report["counts"]["stale_rows"], 0)
        self.assertEqual(report["counts"]["other_violations"], 0)


if __name__ == "__main__":
    unittest.main()
