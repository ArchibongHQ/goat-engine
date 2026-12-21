"""Stage five selector market mapping extraction tests.

The extracted module must stay pure, the selector must re-export the
same objects, and known mapping outputs must not change. The run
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


selector_market_mapping = _load(
    "selector_market_mapping_stage5_test",
    os.path.join(FILES, "selector_market_mapping.py"))
story_selector = _load(
    "story_selector_stage5_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage5_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "ENGINE_MARKET_FOR_STORY",
    "GOAL_BOUNDS_AGREEING_ENGINE_MARKETS",
    "BTTS_AGREEING_ENGINE_MARKETS",
    "TOTALS_AGREEING_ENGINE_MARKETS",
    "_COUNT_FAMILIES",
    "markets_agree", "_fmt_line", "engine_market_for_leg",
    "outcome_for_leg",
)


class TestSelectorMarketMappingStage5(unittest.TestCase):
    def test_selector_reexports_extracted_names(self):
        loaded = story_selector._selector_market_mapping
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(
                os.path.join(FILES, "selector_market_mapping.py")))
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name), getattr(loaded, name), name)

    def test_extracted_module_is_pure(self):
        path = os.path.join(FILES, "selector_market_mapping.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = [node for node in tree.body
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])

    def test_known_outputs_unchanged(self):
        mapping = selector_market_mapping
        self.assertEqual(
            mapping.ENGINE_MARKET_FOR_STORY["BTTS"], "GG/NG")
        self.assertEqual(
            mapping.ENGINE_MARKET_FOR_STORY["Total Corners"],
            "Corners - Over/Under")
        self.assertIsNone(mapping.ENGINE_MARKET_FOR_STORY["Team Over"])
        self.assertTrue(mapping.markets_agree("GG/NG", "GG/NG"))
        self.assertTrue(
            mapping.markets_agree("Goal Bounds", "Excluded Goals - Home"))
        self.assertTrue(mapping.markets_agree("GG/NG", "Draw Or GG/NG"))
        self.assertTrue(mapping.markets_agree("Over/Under", "Asian Total"))
        self.assertFalse(mapping.markets_agree("Goal Bounds", "1X2"))
        self.assertFalse(mapping.markets_agree(None, "1X2"))
        self.assertEqual(mapping._fmt_line(2.5), "2.5")
        self.assertEqual(mapping._fmt_line(1.0), "1")
        self.assertEqual(mapping._fmt_line("1-3"), "1-3")
        self.assertIsNone(mapping._fmt_line(None))
        self.assertEqual(
            mapping.engine_market_for_leg(
                {"market": "Team Over", "team": "home"}), "Home O/U")
        self.assertEqual(
            mapping.engine_market_for_leg(
                {"market": "Clean Sheet", "team": "away"}),
            "Away Team Clean Sheet")
        self.assertEqual(
            mapping.engine_market_for_leg({"market": "BTTS"}), "GG/NG")
        self.assertIsNone(mapping.engine_market_for_leg({}))
        self.assertEqual(
            mapping.outcome_for_leg(
                {"market": "Over/Under", "line": 2.5}), "Over 2.5")
        self.assertEqual(
            mapping.outcome_for_leg({"market": "BTTS"}), "Yes")
        self.assertEqual(
            mapping.outcome_for_leg(
                {"market": "1X2", "team": "draw"}), "Draw")
        self.assertEqual(
            mapping.outcome_for_leg(
                {"market": "Both Halves Under 1.5 - No"}), "No")
        self.assertEqual(
            mapping.outcome_for_leg(
                {"market": "AH", "team": "away", "line": 1.0}),
            "Away (+1)")
        self.assertIsNone(mapping.outcome_for_leg({}))
        self.assertIsNone(mapping.outcome_for_leg(None))

    def test_staging_and_manifest_carry_module(self):
        self.assertIn("selector_market_mapping.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn(
            "selector_market_mapping.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
