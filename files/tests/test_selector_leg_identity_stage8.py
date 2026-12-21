"""Stage eight selector leg identity extraction tests.

The extracted module must import nothing, the selector must
re-export the same objects, and known specifier and market identity
outputs must not change. The run folder staging list and gate
manifest must carry the new module, or a staged selector would fail
on import.
"""
import ast
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


selector_leg_identity = _load(
    "selector_leg_identity_stage8_test",
    os.path.join(FILES, "selector_leg_identity.py"))
story_selector = _load(
    "story_selector_stage8_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage8_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "specifier_for",
    "_is_half_total_market",
    "_is_both_halves_under_market",
)


class TestSelectorLegIdentityStage8(unittest.TestCase):
    def test_selector_reexports_extracted_names(self):
        loaded = story_selector._selector_leg_identity
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(
                os.path.join(FILES, "selector_leg_identity.py")))
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name), getattr(loaded, name), name)

    def test_extracted_module_imports_nothing(self):
        path = os.path.join(FILES, "selector_leg_identity.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = [node for node in tree.body
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])

    def test_known_outputs_unchanged(self):
        identity = selector_leg_identity
        self.assertEqual(identity.specifier_for("Over/Under", 2.5), "total=2.5")
        self.assertEqual(identity.specifier_for("Over/Under", 1.0), "total=1")
        self.assertEqual(
            identity.specifier_for("Asian Handicap", -0.5), "hcp=-0.5")
        self.assertEqual(identity.specifier_for("AH", 0.25), "hcp=0.25")
        self.assertEqual(identity.specifier_for("1X2", None), "")
        self.assertEqual(identity.specifier_for("Goal Bounds", "1-3"), "")
        self.assertEqual(identity.specifier_for("Excluded Goals", 2), "")
        self.assertTrue(identity._is_half_total_market("2nd Half - Total"))
        self.assertTrue(identity._is_half_total_market("1st Half - Over/Under"))
        self.assertFalse(
            identity._is_half_total_market("2nd Half - Home Team Total"))
        self.assertFalse(
            identity._is_half_total_market("1st Half - Total Corners"))
        self.assertTrue(identity._is_half_total_market("Over/Under"))
        self.assertFalse(identity._is_half_total_market("1X2"))
        self.assertFalse(identity._is_half_total_market(None))
        self.assertTrue(
            identity._is_both_halves_under_market("Both Halves Under 1.5"))
        self.assertFalse(
            identity._is_both_halves_under_market(
                "Home To Score In Both Halves"))
        self.assertFalse(
            identity._is_both_halves_under_market("Away To Win Both Halves"))
        self.assertFalse(identity._is_both_halves_under_market(None))

    def test_staging_and_manifest_carry_module(self):
        self.assertIn("selector_leg_identity.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn(
            "selector_leg_identity.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
