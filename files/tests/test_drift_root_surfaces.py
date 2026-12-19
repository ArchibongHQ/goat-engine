"""Root-surface drift guard (19 Dec 2026 suite failures).

Suite tests read repo-root files mirrored in the live goal tree.
drift_report only compared files/, so stale or missing live root
copies failed 11 tests while drift looked clean.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import drift_report  # noqa: E402


class RootSurfaceDriftTests(unittest.TestCase):
    def _trees(self, td):
        live_root = Path(td) / "live-root"
        repo_root = Path(td) / "repo-root"
        (live_root / "files").mkdir(parents=True)
        (repo_root / "files").mkdir(parents=True)
        return live_root, repo_root

    def test_missing_and_differing_root_surfaces_are_drift(self):
        with tempfile.TemporaryDirectory() as td:
            live_root, repo_root = self._trees(td)
            (repo_root / "SECURITY.md").write_text("policy")
            (repo_root / ".gitleaks.toml").write_text("new")
            (live_root / ".gitleaks.toml").write_text("stale")
            result = drift_report.drift(
                live_root / "files", repo_root / "files")
            self.assertIn("SECURITY.md (missing live)",
                          result["root_drift"])
            self.assertIn(".gitleaks.toml (differs)",
                          result["root_drift"])
            self.assertEqual(result["drift"], 2)

    def test_identical_root_surfaces_are_clean(self):
        with tempfile.TemporaryDirectory() as td:
            live_root, repo_root = self._trees(td)
            for root in (live_root, repo_root):
                (root / "SECURITY.md").write_text("policy")
            result = drift_report.drift(
                live_root / "files", repo_root / "files")
            self.assertEqual(result["root_drift"], [])
            self.assertEqual(result["drift"], 0)


if __name__ == "__main__":
    unittest.main()
