#!/usr/bin/env python3
"""Issue #489: verify_football_data_uses.py must live in the repo, be
staged into every run folder, and acquire.py must fail loudly (FD-USE
FAIL lines, checklist-visible) when it is absent instead of a quiet note.
"""
import os
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestFdProof489(unittest.TestCase):
    def test_verify_script_landed_in_repo(self):
        self.assertTrue(
            os.path.isfile(os.path.join(FILES, "verify_football_data_uses.py")),
            "verify_football_data_uses.py missing from files/")

    def test_verify_script_in_stage_list(self):
        with open(os.path.join(FILES, "stage_run_chain.py")) as fh:
            src = fh.read()
        self.assertIn('"verify_football_data_uses.py"', src)

    def test_acquire_fails_loudly_when_script_absent(self):
        with open(os.path.join(FILES, "acquire.py")) as fh:
            src = fh.read()
        idx = src.find("not beside acquire.py")
        self.assertGreater(idx, 0)
        window = src[max(0, idx - 600):idx + 600]
        self.assertIn("FD-USE", window)
        self.assertIn("FAIL", window)


if __name__ == "__main__":
    unittest.main()
