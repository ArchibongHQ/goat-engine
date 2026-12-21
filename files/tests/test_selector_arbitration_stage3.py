"""Stage three selector arbitration extraction tests.

The extracted module must stay pure, the selector must re-export the
same function objects, and known outputs must not change. The run
folder staging list and gate manifest must carry the new module, or
a staged selector would fail on import. This is the story
arbitration inside the GOAT selector. It is not the Arbiter, whose
job is only to fact-check and verify, then choose between the GOAT
pick and the Oracle pick whichever aligns best with the data, at
whatever odds GOAT or Oracle chose.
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


selector_arbitration = _load(
    "selector_arbitration_stage3_test",
    os.path.join(FILES, "selector_arbitration.py"))
story_selector = _load(
    "story_selector_stage3_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage3_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "arbitrate", "family_of_market", "arbitration_score",
    "rank_story_legs",
)


class TestSelectorArbitrationStage3(unittest.TestCase):
    def test_selector_reexports_extracted_functions(self):
        loaded = story_selector._selector_arbitration
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(os.path.join(FILES, "selector_arbitration.py")),
        )
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name),
                getattr(loaded, name),
                name,
            )
        self.assertEqual(
            story_selector.ARBITRATION_LEAD,
            selector_arbitration.ARBITRATION_LEAD)
        self.assertEqual(
            story_selector.ARBITRATION_COMBINED_W,
            selector_arbitration.ARBITRATION_COMBINED_W)
        self.assertEqual(
            story_selector.ARBITRATION_STORY_W,
            selector_arbitration.ARBITRATION_STORY_W)
        self.assertIs(
            story_selector.STORY_FAMILY, loaded.STORY_FAMILY)
        self.assertIs(
            story_selector._MARKET_FAMILY_RULES,
            loaded._MARKET_FAMILY_RULES)

    def test_extracted_module_is_pure(self):
        path = os.path.join(FILES, "selector_arbitration.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module)
        self.assertEqual(imports, [])
        defined = {
            node.name for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertEqual(defined, set(EXTRACTED))

    def test_arbitrate_known_outputs_are_unchanged(self):
        scores = {
            "GOALS": {"score": 0.80},
            "BTTS": {"score": 0.75},
            "CORNERS": {"score": None},
        }
        # The lead is five points, which is inside the ten point
        # close call window, and the second story has the larger
        # best line delta, so the second story goes first.
        self.assertEqual(
            selector_arbitration.arbitrate(
                scores, {"GOALS": 0.01, "BTTS": 0.05}),
            ["BTTS", "GOALS"])
        # The same close call keeps the first story first when its
        # best line delta is not smaller.
        self.assertEqual(
            selector_arbitration.arbitrate(
                scores, {"GOALS": 0.05, "BTTS": 0.01}),
            ["GOALS", "BTTS"])
        # A lead outside the close call window never swaps.
        wide = {"GOALS": {"score": 0.95}, "BTTS": {"score": 0.70}}
        self.assertEqual(
            selector_arbitration.arbitrate(
                wide, {"GOALS": 0.0, "BTTS": 0.50}),
            ["GOALS", "BTTS"])

    def test_family_of_market_known_outputs_are_unchanged(self):
        self.assertEqual(
            selector_arbitration.family_of_market("GG/NG"), "btts")
        self.assertEqual(
            selector_arbitration.family_of_market("Draw or GG/NG"),
            "draw_or_btts")
        self.assertEqual(
            selector_arbitration.family_of_market("Asian Total"),
            "asian_totals")
        self.assertEqual(
            selector_arbitration.family_of_market(
                "Excluded Number of Goals"),
            "excluded_number_of_goals")
        self.assertEqual(
            selector_arbitration.family_of_market(
                "Total Corners", story="CORNERS"),
            "corners")
        self.assertIsNone(selector_arbitration.family_of_market(""))

    def test_arbitration_score_and_ranking_are_unchanged(self):
        leg = {"story": "GOALS", "score": {"combined": 80.0}}
        scores = {"GOALS": {"score": 0.8}}
        # Seventy five percent of eighty is sixty, twenty five
        # times nought point eight is twenty, and the order bonus
        # at rank zero is twelve, giving ninety two in total.
        self.assertEqual(
            selector_arbitration.arbitration_score(
                leg, scores, {"GOALS": 0}),
            92.0)
        weak = {"story": "BTTS", "score": {"combined": 40.0}}
        ranked = selector_arbitration.rank_story_legs(
            [weak, leg], {"GOALS": {"score": 0.8},
                          "BTTS": {"score": 0.4}},
            ["GOALS", "BTTS"])
        self.assertEqual([item["story"] for item in ranked],
                         ["GOALS", "BTTS"])

    def test_staging_and_gate_manifest_carry_the_module(self):
        self.assertIn(
            "selector_arbitration.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn(
            "selector_arbitration.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
