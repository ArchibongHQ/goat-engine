"""Report and Feeling Lucky entrypoints must sync with the gate set.

23 Dec 2026: build_report.py was executed from the run folder but
sat outside the manifest, so a merged report fix never reached
live or the run folder and the fresh board crashed on old code.
"""
import json
import os
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestManifestEntrypoints(unittest.TestCase):
    def test_report_and_feeling_lucky_entrypoints_listed(self):
        with open(os.path.join(STAGE, "gate_modules_manifest.json"),
                  encoding="utf-8") as f:
            manifest = json.load(f)
        names = set(manifest["modules"]) | set(
            manifest["import_closure"])
        for name in ("build_report.py", "build_feeling_lucky.py",
                     "book_feeling_lucky.py",
                     "send_feeling_lucky.py"):
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
