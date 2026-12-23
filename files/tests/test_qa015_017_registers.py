"""QA-015 and QA-017: skip register and flake measurement proof.

Error injected cases: a skip site with no register row, a quarantine
row with no owner, an expired quarantine, and a test that passes and
fails on the same head. The flaky rate is measured from supplied
outcomes only; with no outcomes it must stay unknown.
"""
import importlib.util
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load_proof():
    spec = importlib.util.spec_from_file_location(
        "qa_proof", os.path.join(ROOT, ".qa/qa_proof.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SkipRegisterTests(unittest.TestCase):
    def test_every_scanned_site_has_a_register_row(self):
        proof = load_proof()
        sites = proof.scan_skip_sites(ROOT)
        self.assertGreater(len(sites), 0)
        with open(os.path.join(ROOT, "docs/qa-skip-register.md"),
                  encoding="utf-8") as fh:
            result = proof.check_skip_register(sites, fh.read())
        self.assertEqual(result["missing_rows"], [])

    def test_site_without_row_is_named(self):
        proof = load_proof()
        sites = [{"path": "files/tests/test_x.py", "line": 9,
                  "reason": "fixture absent"}]
        result = proof.check_skip_register(sites, "# empty\n")
        self.assertEqual(result["missing_rows"],
                         ["files/tests/test_x.py:9"])


class FlakeTests(unittest.TestCase):
    def test_pass_and_fail_on_same_head_is_flaky(self):
        proof = load_proof()
        outcomes = [
            {"test": "t.a", "outcome": "fail", "head": "abc"},
            {"test": "t.a", "outcome": "pass", "head": "abc"},
            {"test": "t.b", "outcome": "pass", "head": "abc"},
            {"test": "t.c", "outcome": "fail", "head": "abc"},
            {"test": "t.c", "outcome": "pass", "head": "def"},
        ]
        result = proof.analyse_flakes(outcomes)
        self.assertEqual(result["flaky_tests"], ["t.a"])
        self.assertEqual(result["distinct_tests"], 3)
        self.assertEqual(result["flaky_rate_percent"], 33.33)

    def test_no_outcomes_means_rate_unknown_not_zero(self):
        result = load_proof().analyse_flakes([])
        self.assertIsNone(result["flaky_rate_percent"])

    def test_expired_and_unknown_quarantine_rows_fail(self):
        proof = load_proof()
        text = ("| Test | Owner | Expiry | Cause class | Run |\n"
                "|---|---|---|---|---|\n"
                "| t.a | UNKNOWN | 2027-01-01 | timing | nightly |\n"
                "| t.b | owner name | 2026-01-01 | timing | nightly |\n")
        problems = proof.check_flake_register(text, "2026-12-23")
        self.assertEqual(len(problems), 2)

    def test_register_doc_states_rate_unknown(self):
        with open(os.path.join(ROOT, "docs/qa-flake-register.md"),
                  encoding="utf-8") as fh:
            doc = fh.read()
        self.assertIn("Flaky rate: unknown", doc)
        self.assertIn("flake-analyse", doc)


if __name__ == "__main__":
    unittest.main()
