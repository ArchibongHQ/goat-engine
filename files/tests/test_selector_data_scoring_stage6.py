"""Stage six selector data scoring extraction tests.

The extracted module must stay pure at module level, the selector
must re-export the same objects, and known data scoring outputs
must not change. The run folder staging list and gate manifest
must carry the new module, or a staged selector would fail on
import.
"""
import ast
import importlib.util
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


selector_data_scoring = _load(
    "selector_data_scoring_stage6_test",
    os.path.join(FILES, "selector_data_scoring.py"))
story_selector = _load(
    "story_selector_stage6_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage6_test", os.path.join(FILES, "stage_run_chain.py"))

EXTRACTED = (
    "MIN_VENUE_N",
    "BAND_DISCOUNT",
    "band_discount",
    "data_score_components",
    "data_score_100",
    "data_citations",
    "news_score",
)


class TestSelectorDataScoringStage6(unittest.TestCase):
    def test_selector_reexports_extracted_names(self):
        loaded = story_selector._selector_data_scoring
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(
                os.path.join(FILES, "selector_data_scoring.py")))
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name), getattr(loaded, name), name)

    def test_extracted_module_is_pure(self):
        path = os.path.join(FILES, "selector_data_scoring.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = [node for node in tree.body
                   if isinstance(node, (ast.Import, ast.ImportFrom))]
        self.assertEqual(imports, [])

    def test_known_outputs_unchanged(self):
        scoring = selector_data_scoring
        self.assertEqual(scoring.MIN_VENUE_N, 5)
        self.assertEqual(scoring.BAND_DISCOUNT[0], (0.10, 0.33))
        self.assertEqual(scoring.BAND_DISCOUNT[-1], (1.01, 0.12))
        with mock.patch.dict(
                os.environ, {"GOAT_MONOTONE_BAND_MAP": "0"}):
            self.assertEqual(scoring.band_discount(0.05), 0.33)
            self.assertEqual(scoring.band_discount(0.65), 0.09)
            self.assertEqual(scoring.band_discount(0.95), 0.12)
        full = {
            "xg_present": True, "fd_covered": True,
            "last5_present": True, "venue_n": 5, "h2h": True,
            "stats_present": True, "corners_rates_verified": True,
        }
        self.assertEqual(
            scoring.data_score_components(full),
            {"xg": 25.0, "fd": 20.0, "last5": 20.0, "venue": 15.0,
             "h2h": 10.0, "stats": 10.0, "corners_rates": 10.0})
        self.assertEqual(scoring.data_score_100(full), 100)
        self.assertEqual(
            scoring.data_score_components({"venue_n": 2})["venue"], 6.0)
        thin = {"fd_covered": True, "last5_present": True,
                "thin_data": True}
        self.assertEqual(scoring.data_score_100(thin), 39)
        self.assertEqual(scoring.data_citations({}), [])
        elo = scoring.data_citations({
            "elo_home": 1800, "elo_away": 1700, "elo_w": 0.25,
            "elo_w_basis": "games", "elo_retrieved_at": "2026-12-20",
        })
        self.assertEqual(len(elo), 1)
        self.assertIn("blended at weight 0.250", elo[0])
        self.assertEqual(scoring.news_score({}), 0.5)
        self.assertEqual(
            scoring.news_score({"previews_found": 2}), 0.7)
        self.assertEqual(
            scoring.news_score({
                "injuries": {"home": {"top_scorer_out": True}}}),
            0.3)

    def test_staging_and_manifest_carry_module(self):
        self.assertIn("selector_data_scoring.py", stage_run_chain.STAGE_FILES)
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn(
            "selector_data_scoring.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
