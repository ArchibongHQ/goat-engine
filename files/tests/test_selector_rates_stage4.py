"""Stage four selector rates extraction tests.

The extracted module must stay pure, the selector must re-export the
same function objects, and known outputs must not change. The run
folder staging list and gate manifest must carry the new module, or
a staged selector would fail on import.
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


selector_rates = _load(
    "selector_rates_stage4_test", os.path.join(FILES, "selector_rates.py"))
story_selector = _load(
    "story_selector_stage4_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage4_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "count_lambda", "elo_weight", "elo_weight_rd",
    "_youth_reserve_marker", "elo_effective_weight", "elo_implied_1x2",
    "availability_factor", "availability_opponent_factor", "lowvar_score",
)


class TestSelectorRatesStage4(unittest.TestCase):
    def test_selector_reexports_extracted_functions(self):
        loaded = story_selector._selector_rates
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(os.path.join(FILES, "selector_rates.py")))
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name), getattr(loaded, name), name)
        self.assertEqual(story_selector.ELO_MIN_N, selector_rates.ELO_MIN_N)
        self.assertEqual(story_selector.ELO_RD_MAX, selector_rates.ELO_RD_MAX)
        self.assertEqual(
            story_selector.LOWVAR_MAX_ODDS, selector_rates.LOWVAR_MAX_ODDS)
        self.assertEqual(
            story_selector.LOWVAR_MIN_PROB, selector_rates.LOWVAR_MIN_PROB)
        self.assertEqual(story_selector.W_LOWVAR, selector_rates.LOWVAR_WEIGHT)

    def test_extracted_module_is_pure(self):
        path = os.path.join(FILES, "selector_rates.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = [node for node in tree.body
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])

    def test_known_outputs_unchanged(self):
        self.assertEqual(selector_rates.count_lambda(1.2, 0.9, 1.0), 1.08)
        self.assertEqual(selector_rates.count_lambda(0.01, 0.01, 1.0), 0.05)
        self.assertEqual(selector_rates.elo_weight(4, 20), 0.0)
        self.assertAlmostEqual(selector_rates.elo_weight(10, 20), 0.125)
        self.assertEqual(selector_rates.elo_weight_rd(None, 50), 0.0)
        self.assertEqual(selector_rates.elo_weight_rd(160, 50), 0.0)
        self.assertAlmostEqual(selector_rates.elo_weight_rd(80, 40), 0.125)
        self.assertEqual(
            selector_rates._youth_reserve_marker("Arsenal U21"), "u21")
        self.assertIsNone(selector_rates._youth_reserve_marker("Arsenal"))
        weight, basis, reason = selector_rates.elo_effective_weight(
            {"elo_present": False, "elo_home": None, "elo_away": 1500})
        self.assertEqual((weight, basis), (0.0, None))
        self.assertIn("home", reason)
        implied = selector_rates.elo_implied_1x2(1600, 1600)
        self.assertAlmostEqual(sum(implied), 1.0)
        self.assertAlmostEqual(implied[0], implied[2])
        self.assertIsNone(selector_rates.elo_implied_1x2(None, 1600))
        factor, why = selector_rates.availability_factor(True, 4)
        self.assertAlmostEqual(factor, 0.94 * 0.98 ** 2)
        self.assertIn("top scorer", why)
        self.assertEqual(
            selector_rates.availability_factor(None, None),
            (1.0, "no data (neutral)"))
        self.assertAlmostEqual(
            selector_rates.availability_opponent_factor(4, True), 1.015 ** 2)
        self.assertEqual(selector_rates.lowvar_score(1.50, 0.70), 17.5)
        self.assertLess(selector_rates.lowvar_score(3.00, 0.40), 17.5)

    def test_staging_and_manifest_carry_module(self):
        self.assertIn("selector_rates.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn("selector_rates.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
