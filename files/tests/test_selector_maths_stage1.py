"""Stage one selector maths extraction tests.

The extracted module must stay pure, the selector must re-export the
same function objects, and known outputs must not change. The run
folder staging list and gate manifest must carry the new module, or
a staged selector would fail on import.
"""
import ast
import importlib.util
import json
import math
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


selector_maths = _load(
    "selector_maths_stage1_test", os.path.join(FILES, "selector_maths.py"))
story_selector = _load(
    "story_selector_stage1_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage1_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "norm_cdf", "poisson_pmf", "binom_pmf", "nb_pmf", "clip",
    "time_weight", "devig_proportional", "devig_power", "devig_shin",
    "legacy_devig_market", "implied_prob",
)


class TestSelectorMathsStage1(unittest.TestCase):
    def test_selector_reexports_extracted_functions(self):
        loaded = story_selector._selector_maths
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(os.path.join(FILES, "selector_maths.py")),
        )
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name),
                getattr(loaded, name),
                name,
            )
        self.assertEqual(story_selector.SHIN_Z_MAX, selector_maths.SHIN_Z_MAX)
        self.assertEqual(
            story_selector.TIME_DECAY_XI, selector_maths.TIME_DECAY_XI)

    def test_extracted_module_is_pure(self):
        path = os.path.join(FILES, "selector_maths.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module)
        self.assertEqual(imports, ["math"])
        defined = {
            node.name for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertEqual(defined, set(EXTRACTED))

    def test_known_outputs_are_unchanged(self):
        self.assertEqual(selector_maths.norm_cdf(0.0), 0.5)
        self.assertAlmostEqual(
            selector_maths.poisson_pmf(0, 1.0), math.exp(-1), places=12)
        self.assertAlmostEqual(
            selector_maths.binom_pmf(1, 2, 0.5), 0.5, places=12)
        self.assertEqual(selector_maths.clip(5, 0, 3), 3)
        self.assertEqual(selector_maths.time_weight(None), 1.0)
        self.assertAlmostEqual(selector_maths.time_weight(347), 0.5, places=2)
        self.assertEqual(selector_maths.implied_prob(2.0), 0.5)
        self.assertIsNone(selector_maths.implied_prob(0))
        total = sum(selector_maths.nb_pmf(k, 2.5, 1.2) for k in range(60))
        self.assertAlmostEqual(total, 1.0, places=9)

    def test_devig_outputs_are_unchanged(self):
        cases = (
            [1.85, 1.95],
            [1.40, 4.20, 9.00],
            [1.05, 1.50, 100.0],
            [2.10, 3.40, 3.60, 8.00],
        )
        for odds in cases:
            for name in (
                    "devig_proportional", "devig_power", "devig_shin",
                    "legacy_devig_market"):
                got = getattr(selector_maths, name)(odds)
                self.assertAlmostEqual(sum(got), 1.0, places=9, msg=name)
                self.assertTrue(all(0.0 < p < 1.0 for p in got), name)
        self.assertIsNone(selector_maths.legacy_devig_market([1.0, 2.0]))
        self.assertIsNone(selector_maths.legacy_devig_market([]))

    def test_run_folder_wiring_carries_selector_maths(self):
        self.assertIn("selector_maths.py", stage_run_chain.STAGE_FILES)
        manifest_path = os.path.join(FILES, "gate_modules_manifest.json")
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn("selector_maths.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
