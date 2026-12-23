"""QA-014: flag modes must not claim distinct flag-on proof.

The suite runner strips rollout flags before discovery, so the two
flag modes run the same canonical suite. The labels must say that in
plain words, and a flag audit must list, flag by flag, which flags
have tests that pin the flag internally.
"""
import importlib.util
import io
import os
import unittest
from contextlib import redirect_stdout

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load(name, rel):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FlagModeHonestyTests(unittest.TestCase):
    def test_on_label_says_same_suite_not_distinct_proof(self):
        proof = load("qa_proof", ".qa/qa_proof.py")
        label = proof.flag_mode_label("on").lower()
        self.assertIn("stripped", label)
        self.assertIn("same", label)
        self.assertNotIn("flag-on proof", label.replace(
            "not distinct flag-on proof", ""))

    def test_run_check_output_uses_honest_label(self):
        qa = load("qa_enforcement", ".qa/qa_enforcement.py")

        class Result:
            returncode = 0

        out = io.StringIO()
        with redirect_stdout(out):
            qa.run_check(ROOT, flag_mode="on",
                         runner=lambda *a, **k: Result())
        text = out.getvalue()
        self.assertIn("stripped", text)
        self.assertNotIn("flags on", text)

    def test_flag_audit_covers_every_configured_flag(self):
        proof = load("qa_proof", ".qa/qa_proof.py")
        audit = proof.flag_audit(ROOT)
        self.assertEqual(
            sorted(audit),
            sorted(["GOAT_PHASE1_NEW_FAMILIES",
                    "GOAT_PHASE2_STORY_FIRST",
                    "GOAT_PHASE4_PRICE_BLIND_RANKING",
                    "GOAT_PHASE5_VERIFIER_FOLDIN",
                    "GOAT_PHASE7_OBJECTIVE",
                    "GOAT_BATCHC_CORNERS_NB"]))
        for flag, row in audit.items():
            self.assertIn("pinned_refs", row, flag)
            self.assertIn("test_files", row, flag)
            self.assertGreaterEqual(row["pinned_refs"], 0, flag)

    def test_doc_names_every_flag_and_the_honest_claim(self):
        with open(os.path.join(ROOT, "docs/qa-flag-modes.md"),
                  encoding="utf-8") as fh:
            doc = fh.read()
        self.assertIn("same canonical suite", doc)
        for flag in ("GOAT_PHASE1_NEW_FAMILIES", "GOAT_PHASE2_STORY_FIRST",
                     "GOAT_PHASE4_PRICE_BLIND_RANKING",
                     "GOAT_PHASE5_VERIFIER_FOLDIN",
                     "GOAT_PHASE7_OBJECTIVE", "GOAT_BATCHC_CORNERS_NB"):
            self.assertIn(flag, doc)


if __name__ == "__main__":
    unittest.main()
