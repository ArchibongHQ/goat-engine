#!/usr/bin/env python3
"""Synthetic tests for skip_register_truth mechanical register check."""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import skip_register_truth as truth

AS_OF = date(2026, 12, 28)
SKIP_GUARD = (
    "@" + "unittest.skipUnless(False, \"synthetic fixture absent\")")
CODE = ("import unittest\n\n" + SKIP_GUARD
        + "\ndef test_one():\n    pass\n")
SITE = "files/tests/test_sample.py:3"
HEADER = """# Skipped test register

| Skip site | Reason found by scan | Owner | Expiry | Unskip condition |
|---|---|---|---|---|
"""
ROW = ("| %s | synthetic fixture absent | Peter Archibong | "
       "2027-01-23 | The synthetic fixture is present, so the check "
       "runs instead of skipping |\n" % SITE)


def make_repo(root, code=CODE, rows=(ROW,), extra=""):
    tests = Path(root) / "files" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_sample.py").write_text(code, encoding="utf-8")
    docs = Path(root) / "docs"
    docs.mkdir(parents=True)
    (docs / "qa-skip-register.md").write_text(
        HEADER + "".join(rows) + extra, encoding="utf-8")


class SkipRegisterTruthTest(unittest.TestCase):
    def check(self, code=CODE, rows=(ROW,), extra=""):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp, code=code, rows=rows, extra=extra)
            return truth.check_register(tmp, as_of=AS_OF)

    def test_clean_register_passes_all_counts(self):
        report = self.check()
        self.assertTrue(report["clean"], report["violations"])
        counts = report["counts"]
        self.assertEqual(counts["sites"], 1)
        self.assertEqual(counts["register_rows"], 1)
        self.assertEqual(counts["matched_sites"], 1)
        self.assertEqual(counts["unknown_owner"], 0)
        self.assertEqual(counts["unknown_expiry"], 0)
        self.assertEqual(counts["unknown_condition"], 0)

    def test_missing_row_for_code_site_is_named(self):
        report = self.check(rows=())
        kinds = [v["kind"] for v in report["violations"]]
        self.assertEqual(kinds, ["missing_register_row"])
        self.assertFalse(report["clean"])
        self.assertEqual(report["counts"]["missing_rows"], 1)

    def test_stale_row_after_site_moves_is_named(self):
        moved = "import unittest\n\n\n" + CODE
        report = self.check(code=moved)
        kinds = sorted(v["kind"] for v in report["violations"])
        self.assertEqual(kinds, ["missing_register_row",
                                 "stale_register_row"])
        self.assertEqual(report["counts"]["stale_rows"], 1)

    def test_duplicate_row_is_refused(self):
        report = self.check(rows=(ROW, ROW))
        kinds = [v["kind"] for v in report["violations"]]
        self.assertEqual(kinds, ["duplicate_register_row"])
        self.assertFalse(report["clean"])

    def test_unknown_owner_expiry_condition_fail_by_name(self):
        row = ("| %s | synthetic fixture absent | UNKNOWN | UNKNOWN | "
               "UNKNOWN: name the condition that unskips it |\n" % SITE)
        report = self.check(rows=(row,))
        kinds = sorted(v["kind"] for v in report["violations"])
        self.assertEqual(kinds, ["unknown_condition", "unknown_expiry",
                                 "unknown_owner"])
        counts = report["counts"]
        self.assertEqual(counts["unknown_owner"], 1)
        self.assertEqual(counts["unknown_expiry"], 1)
        self.assertEqual(counts["unknown_condition"], 1)

    def test_bad_expired_and_too_far_expiry_fail(self):
        for value, kind in (("23/01/2027", "bad_expiry"),
                            ("2027-02-30", "bad_expiry"),
                            ("2026-12-27", "expired"),
                            ("2027-12-01", "expiry_too_far")):
            row = ("| %s | synthetic fixture absent | Peter Archibong | "
                   "%s | The synthetic fixture is present, so the check "
                   "runs instead of skipping |\n" % (SITE, value))
            report = self.check(rows=(row,))
            kinds = [v["kind"] for v in report["violations"]]
            self.assertEqual(kinds, [kind], value)

    def test_condition_not_grounded_in_code_fails(self):
        row = ("| %s | synthetic fixture absent | Peter Archibong | "
               "2027-01-23 | The moon is made of green cheese, so the "
               "check runs instead of skipping |\n" % SITE)
        report = self.check(rows=(row,))
        kinds = [v["kind"] for v in report["violations"]]
        self.assertEqual(kinds, ["ungrounded_condition"])
        self.assertFalse(report["clean"])

    def test_malformed_row_is_named(self):
        extra = "| only one cell |\n"
        report = self.check(extra=extra)
        kinds = sorted(v["kind"] for v in report["violations"])
        self.assertEqual(kinds, ["malformed_register_row"])

    def test_javascript_skip_sites_are_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp)
            app = Path(tmp) / "app" / "tests"
            app.mkdir(parents=True)
            (app / "sample.test.mjs").write_text(
                "test.skip('not on path', () => {});\n", encoding="utf-8")
            report = truth.check_register(tmp, as_of=AS_OF)
            markers = [v["marker"] for v in report["violations"]
                       if v["kind"] == "missing_register_row"]
            self.assertEqual(markers, ["app/tests/sample.test.mjs:1"])

    def test_missing_register_file_reports_every_site_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_repo(tmp)
            report = truth.check_register(
                tmp, register_rel="docs/absent.md", as_of=AS_OF)
            self.assertEqual(report["counts"]["missing_rows"], 1)
            self.assertFalse(report["clean"])


if __name__ == "__main__":
    unittest.main()
