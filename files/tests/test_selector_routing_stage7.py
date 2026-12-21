"""Stage seven selector routing extraction tests.

The extracted module must import only the standard regular
expression module, the selector must re-export the same objects,
and known classification and routing outputs must not change. The
run folder staging list and gate manifest must carry the new
module, or a staged selector would fail on import.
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


selector_routing = _load(
    "selector_routing_stage7_test",
    os.path.join(FILES, "selector_routing.py"))
story_selector = _load(
    "story_selector_stage7_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage7_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "classify_fixture",
    "slip_routing",
)


class TestSelectorRoutingStage7(unittest.TestCase):
    def test_selector_reexports_extracted_names(self):
        loaded = story_selector._selector_routing
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(
                os.path.join(FILES, "selector_routing.py")))
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name), getattr(loaded, name), name)

    def test_extracted_module_imports_only_re(self):
        path = os.path.join(FILES, "selector_routing.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = [node for node in tree.body
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(len(imports), 1)
        self.assertIsInstance(imports[0], ast.Import)
        self.assertEqual([alias.name for alias in imports[0].names], ["re"])

    def test_known_outputs_unchanged(self):
        routing = selector_routing
        senior = routing.classify_fixture({
            "league": "Premier League", "home": "Arsenal",
            "away": "Chelsea"})
        self.assertEqual(
            senior, {"class": "senior", "reason": "senior competition"})
        # Whole word matching only: the marker inside a longer team
        # name must not misclassify the fixture as development.
        juniors = routing.classify_fixture({
            "league": "Primera Division", "home": "Boca Juniors",
            "away": "River Plate"})
        self.assertEqual(juniors["class"], "senior")
        development = routing.classify_fixture({
            "league": "Premier League 2", "home": "Arsenal U21",
            "away": "Chelsea U21"})
        self.assertEqual(development["class"], "development")
        women_intl = routing.classify_fixture({
            "league": "Women International Friendly", "home": "Nigeria",
            "away": "Ghana"})
        self.assertEqual(women_intl["class"], "women_senior")
        women_club = routing.classify_fixture({
            "league": "Women Premier League", "home": "Arsenal Women",
            "away": "Chelsea Women"})
        self.assertEqual(women_club["class"], "women_club")
        self.assertEqual(
            routing.slip_routing(senior, 10),
            {"senior_eligible": True, "slips": ["all"],
             "reason": "senior fixture"})
        self.assertEqual(
            routing.slip_routing(women_intl, 40)["senior_eligible"], True)
        self.assertEqual(
            routing.slip_routing(women_intl, 39)["slips"], ["Non-senior"])
        # Unknown data fails closed to the Non-senior slip only.
        self.assertEqual(
            routing.slip_routing(women_intl, None)["senior_eligible"],
            False)
        self.assertEqual(
            routing.slip_routing(development, 100),
            {"senior_eligible": False, "slips": ["Non-senior"],
             "reason": "development fixture -> Non-senior slip only "
                       "(max 40)"})

    def test_staging_and_manifest_carry_module(self):
        self.assertIn("selector_routing.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn(
            "selector_routing.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
