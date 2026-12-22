#!/usr/bin/env python3
"""The acquisition kickoff filter must follow the run date.

The filter once hard coded an old run date, so a later board run
excluded every fixture for its own day. These tests pin the cause:
the filter takes the run date as a parameter, accepts a kickoff on
that date, rejects a kickoff off that date, names the run date in
the drop reason, and leaves no stale date literal in the filter or
in the coverage summary date field.
"""
import ast
import os
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACQUIRE = os.path.join(FILES, "acquire.py")


def load_helpers():
    """Return the date filter helpers without running the script.

    The acquisition file is a script that runs stages at import, so
    the test lifts only the two helper definitions out of its syntax
    tree and runs those definitions alone.
    """
    with open(ACQUIRE) as fh:
        source = fh.read()
    tree = ast.parse(source)
    wanted = {"kickoff_on_run_date", "kickoff_drop_reason"}
    nodes = [node for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name in wanted]
    namespace = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), ACQUIRE, "exec"),
         namespace)
    return source, namespace


class TestAcquisitionDateFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.helpers = load_helpers()

    def test_helpers_exist(self):
        self.assertIn("kickoff_on_run_date", self.helpers)
        self.assertIn("kickoff_drop_reason", self.helpers)

    def test_accepts_kickoff_on_a_different_run_date(self):
        on_date = self.helpers["kickoff_on_run_date"]
        self.assertTrue(on_date("2027-03-04 18:30", "2027-03-04"))
        self.assertTrue(on_date("2026-12-21T09:00:00", "2026-12-21"))

    def test_rejects_kickoff_off_the_run_date(self):
        on_date = self.helpers["kickoff_on_run_date"]
        self.assertFalse(on_date("2026-12-06 18:30", "2027-03-04"))
        self.assertFalse(on_date("2027-03-05 00:30", "2027-03-04"))
        self.assertFalse(on_date("", "2027-03-04"))
        self.assertFalse(on_date(None, "2027-03-04"))

    def test_drop_reason_names_the_run_date_dynamically(self):
        drop_reason = self.helpers["kickoff_drop_reason"]
        code, reason = drop_reason("2027-03-04")
        self.assertEqual(code, "kickoff_not_2027-03-04")
        self.assertIn("2027-03-04", reason)
        code, reason = drop_reason("2026-12-21")
        self.assertEqual(code, "kickoff_not_2026-12-21")
        self.assertIn("2026-12-21", reason)

    def test_no_stale_date_literal_in_filter_or_summary(self):
        self.assertNotIn('startswith("2026-12-06")', self.source)
        self.assertNotIn("kickoff_not_2026-12-06", self.source)
        self.assertNotIn('"date": "2026-12-06"', self.source)

    def test_filter_and_summary_derive_from_run_date(self):
        self.assertIn("kickoff_on_run_date(ko, RUN_DATE)", self.source)
        self.assertIn("kickoff_drop_reason(RUN_DATE)", self.source)
        self.assertIn('"date": RUN_DATE', self.source)


if __name__ == "__main__":
    unittest.main()
