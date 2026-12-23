"""QA-019 and QA-020: matrix honesty proof.

Error injected cases: a matrix missing required coverage, a row
claiming Proven with no evidence, and a row with no plain status.
The real matrices must pass and must still say Not proven, because
designing a matrix is not executing it.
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


def read_doc(name):
    with open(os.path.join(ROOT, "docs", name), encoding="utf-8") as fh:
        return fh.read()


class MatrixValidatorTests(unittest.TestCase):
    def test_missing_coverage_is_named(self):
        proof = load_proof()
        problems = proof.validate_matrix(
            "| Field | Status |\n|---|---|\n| Email | Not proven |\n",
            ["oversized"], ROOT)
        self.assertTrue(any("oversized" in p for p in problems))

    def test_proven_without_evidence_is_named(self):
        proof = load_proof()
        text = ("| Field | Status | Evidence |\n|---|---|---|\n"
                "| Email | Proven | trust me |\n")
        problems = proof.validate_matrix(text, [], ROOT)
        self.assertTrue(any("Proven" in p for p in problems))

    def test_proven_with_existing_evidence_passes(self):
        proof = load_proof()
        text = ("| Field | Status | Evidence |\n|---|---|---|\n"
                "| Email | Proven | `docs/qa-input-matrix.md` |\n")
        self.assertEqual(proof.validate_matrix(text, [], ROOT), [])

    def test_row_without_status_is_named(self):
        proof = load_proof()
        text = ("| Field | Status |\n|---|---|\n"
                "| Email | probably fine |\n")
        problems = proof.validate_matrix(text, [], ROOT)
        self.assertTrue(any("no plain status" in p for p in problems))


class RealMatrixTests(unittest.TestCase):
    def test_input_matrix_covers_required_classes_honestly(self):
        proof = load_proof()
        doc = read_doc("qa-input-matrix.md")
        required = ["empty", "oversized", "malformed", "unicode",
                    "boundary", "currency", "time zone"]
        self.assertEqual(
            proof.validate_matrix(doc, required, ROOT), [])
        self.assertIn("Not proven", doc)
        self.assertNotIn("| Proven |", doc)

    def test_browser_matrix_covers_required_dimensions_honestly(self):
        proof = load_proof()
        doc = read_doc("qa-browser-matrix.md")
        required = ["keyboard", "small phone", "Chrome", "Safari",
                    "Firefox", "screen reader"]
        self.assertEqual(
            proof.validate_matrix(doc, required, ROOT), [])
        self.assertIn("Not proven", doc)
        self.assertNotIn("| Proven |", doc)


if __name__ == "__main__":
    unittest.main()
