"""Regression test for the pre-resolved 1325 onto basket branch.

Purpose: pin the combined gate manifest closure recount after the
seven-file pair conflict is resolved. Inputs: the checked-in
gate_modules_manifest.json. Outputs: unittest assertions. Failures:
any dropped module, duplicate, overlap or stale count fails by name.
No booking, sending or writing.
"""
import json
import os
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(FILES, "gate_modules_manifest.json")


class CombinedClosureRecountTest(unittest.TestCase):
    def test_core_plus_closure_equals_unique_total(self):
        with open(MANIFEST, encoding="utf-8") as handle:
            manifest = json.load(handle)
        core = manifest["modules"]
        closure = manifest["import_closure"]
        self.assertEqual(len(core), 64)
        self.assertEqual(len(closure), 857)
        self.assertEqual(len(closure), len(set(closure)))
        self.assertEqual(len(set(core) & set(closure)), 0)
        self.assertEqual(len(set(core + closure)), 921)

    def test_every_combined_added_module_is_named(self):
        with open(MANIFEST, encoding="utf-8") as handle:
            manifest = json.load(handle)
        closure = set(manifest["import_closure"])
        for name in ("basket_contract.py", "board_emit63.py",
                     "board_emit_delivery.py", "board_owner_freeze.py",
                     "frozen_booking_receipt.py"):
            self.assertIn(name, closure)

    def test_combined_note_is_last_and_states_recount(self):
        with open(MANIFEST, encoding="utf-8") as handle:
            manifest = json.load(handle)
        note = manifest["notes"][-1]
        self.assertTrue(note.startswith("Basket link contract"))
        self.assertIn("857 import closure", note)
        self.assertIn("921 unique names", note)


if __name__ == "__main__":
    unittest.main()
