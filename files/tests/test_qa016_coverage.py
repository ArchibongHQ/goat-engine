"""QA-016: coverage must be measured, never estimated.

The coverage check runs named tests under a line tracer and reports
executed lines over executable lines for named source roots. Branch
coverage is not measured by the standard library tracer and the
report must say so. No floor is enforced here: a floor number is an
owner decision, so the check only measures and reports.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load_proof():
    spec = importlib.util.spec_from_file_location(
        "qa_proof", os.path.join(ROOT, ".qa/qa_proof.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CoverageMeasureTests(unittest.TestCase):
    def test_measured_lines_and_missed_lines_are_real(self):
        proof = load_proof()
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "sample_mod.py")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write("def pick(flag):\n"
                         "    if flag:\n"
                         "        return 'yes'\n"
                         "    return 'no'\n")
            sys.path.insert(0, tmp)
            try:
                import sample_mod

                def run():
                    self.assertEqual(sample_mod.pick(True), "yes")

                report = proof.measure_coverage([tmp], run)
            finally:
                sys.path.remove(tmp)
                sys.modules.pop("sample_mod", None)
        row = report["files"]["sample_mod.py"]
        self.assertGreater(row["executable"], 0)
        self.assertGreater(row["executed"], 0)
        self.assertLess(row["executed"], row["executable"])
        self.assertIn(4, row["missed_lines"])
        self.assertEqual(report["branch"], "not measured")
        self.assertGreater(report["percent"], 0)
        self.assertLess(report["percent"], 100)

    def test_source_root_under_a_tests_prefix_is_measured(self):
        # Regression: the suite temp folder sits under files/tests/tmp,
        # so a source root there carries a tests part in its absolute
        # prefix. That prefix must not drop the named source.
        proof = load_proof()
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "files", "tests", "tmp", "case")
            os.makedirs(root)
            with open(os.path.join(root, "sample_mod.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("def pick(flag):\n"
                         "    if flag:\n"
                         "        return 'yes'\n"
                         "    return 'no'\n")
            sys.path.insert(0, root)
            try:
                import sample_mod

                def run():
                    self.assertEqual(sample_mod.pick(True), "yes")

                report = proof.measure_coverage([root], run)
            finally:
                sys.path.remove(root)
                sys.modules.pop("sample_mod", None)
        row = report["files"]["sample_mod.py"]
        self.assertGreater(row["executed"], 0)
        self.assertLess(row["executed"], row["executable"])
        self.assertIn(4, row["missed_lines"])

    def test_test_folders_inside_the_measured_tree_stay_excluded(self):
        # The other half of the rule: a tests folder inside the named
        # source tree, at the top or nested, is still not measured
        # source, and neither is a test module by name.
        proof = load_proof()
        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("src/mod.py", "src/test_mod.py",
                        "files/tests/helper.py",
                        "src/tests/nested_helper.py",
                        "src/__pycache__/cached.py"):
                path = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("VALUE = 1\n")
            report = proof.measure_coverage([tmp], lambda: None)
        self.assertEqual(sorted(report["files"]), ["src/mod.py"])

    def test_report_is_json_serialisable_with_scope_named(self):
        proof = load_proof()
        report = proof.measure_coverage(
            [os.path.join(ROOT, ".qa")], lambda: None,
            scope_label="unit test scope")
        text = json.dumps(report)
        self.assertIn("unit test scope", text)
        self.assertIn("qa_proof.py", report["files"])

    def test_doc_states_measured_number_and_no_enforced_floor(self):
        with open(os.path.join(ROOT, "docs/qa-coverage.md"),
                  encoding="utf-8") as fh:
            doc = fh.read()
        self.assertIn("Measured", doc)
        self.assertIn("branch coverage is not measured", doc)
        self.assertIn("No floor is enforced", doc)
        self.assertIn("qa_proof.py coverage", doc)


if __name__ == "__main__":
    unittest.main()
