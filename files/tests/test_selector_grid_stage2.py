"""Stage two selector grid extraction tests.

The extracted module must stay free of engine state, the selector must
re-export the same function objects, and grid pricing outputs must not
change. The run-folder staging list and gate manifest must carry the
new module, or a staged selector would fail on import.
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


selector_grid = _load(
    "selector_grid_stage2_test", os.path.join(FILES, "selector_grid.py"))
story_selector = _load(
    "story_selector_stage2_test", os.path.join(FILES, "story_selector.py"))
stage_run_chain = _load(
    "stage_run_chain_stage2_test", os.path.join(FILES, "stage_run_chain.py"))
model_core = _load(
    "model_core_stage2_test", os.path.join(FILES, "model_core.py"))

EXTRACTED = (
    "shrunk_rate", "dixon_coles_tau", "dc_grid", "half_tensor",
    "half_probs_from_tensor", "raw_half_rates_from_timeline",
    "_split_quarter", "price_total_over_under", "price_team_total",
    "_grid_joint", "_dc_fair", "price_1x2", "price_ah", "count_means",
    "serial_correlation", "fit_variance_ratio", "geometric_poisson_pmf",
    "count_distribution", "blend_corners_with_market",
    "compare_count_models", "price_count_over_under",
    # Exact-count variant pricing, 24 Dec 2026 all-markets arms B.
    "goal_count_scope", "goal_count_distribution",
    "goal_count_outcome_probability",
)


class TestSelectorGridStage2(unittest.TestCase):
    def test_selector_reexports_extracted_functions(self):
        loaded = story_selector._selector_grid
        self.assertEqual(
            os.path.realpath(loaded.__file__),
            os.path.realpath(os.path.join(FILES, "selector_grid.py")),
        )
        for name in EXTRACTED:
            self.assertIs(
                getattr(story_selector, name),
                getattr(loaded, name),
                name,
            )
        for name in (
                "SHRINK_K", "H1_SHARE", "RHO_M0", "GRID_MAX_GOALS",
                "LEAGUE_DEFAULTS", "COUNT_VARIANCE_RATIO", "COUNT_MODEL",
                "CORNERS_VR_START", "CORNERS_MARKET_BLEND_W"):
            self.assertEqual(
                getattr(story_selector, name),
                getattr(selector_grid, name),
                name,
            )
        self.assertIs(
            story_selector.LEAGUE_DEFAULTS, loaded.LEAGUE_DEFAULTS)
        self.assertIs(
            story_selector.COUNT_VARIANCE_RATIO,
            loaded.COUNT_VARIANCE_RATIO)

    def test_extracted_module_has_no_engine_state(self):
        path = os.path.join(FILES, "selector_grid.py")
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imports = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.append(node.module)
        self.assertEqual(
            imports, ["hashlib", "math", "os", "sys"])
        defined = {
            node.name for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }
        self.assertEqual(
            defined, set(EXTRACTED) | {"_load_selector_maths"})

    def test_grid_outputs_are_unchanged(self):
        grid, version = selector_grid.dc_grid(1.6, 1.1)
        self.assertEqual(version, "M0")
        self.assertEqual(len(grid), 11)
        self.assertTrue(all(len(row) == 11 for row in grid))
        self.assertAlmostEqual(
            sum(sum(row) for row in grid), 1.0, places=12)
        tensor = selector_grid.half_tensor(grid, 0.45)
        self.assertAlmostEqual(
            sum(tensor.values()), 1.0, places=12)
        half = selector_grid.half_probs_from_tensor(tensor)
        self.assertAlmostEqual(
            half["p_1h_over05"] + (1.0 - half["p_1h_over05"]), 1.0, places=12)
        home, draw, away = selector_grid.price_1x2(grid)
        self.assertAlmostEqual(home + draw + away, 1.0, places=12)
        over, push = selector_grid.price_total_over_under(grid, 2.5, "over")
        under, under_push = selector_grid.price_total_over_under(
            grid, 2.5, "under")
        self.assertAlmostEqual(over + under, 1.0, places=12)
        self.assertEqual((push, under_push), (0.0, 0.0))
        ah_win, ah_push = selector_grid.price_ah(grid, -0.25, "home")
        self.assertTrue(0.0 < ah_win < 1.0)
        self.assertTrue(0.0 <= ah_push < 1.0)

    def test_grid_matches_model_core(self):
        grid, _ = selector_grid.dc_grid(1.6, 1.1, rho=-0.13)
        core = model_core.scoreline_grid(1.6, 1.1, rho=-0.13)
        for h in range(11):
            for a in range(11):
                self.assertAlmostEqual(
                    grid[h][a], core[(h, a)], places=6)

    def test_count_pricing_outputs_are_unchanged(self):
        feats = {"counts": {"corners": {
            "home": 6.0, "away": 4.0, "n_home": 5, "n_away": 5,
            "seq_home": [4, 5, 6, 7, 8], "seq_away": [2, 3, 4, 5, 6],
        }}}
        mu_home, mu_away = selector_grid.count_means(feats, "corners")
        self.assertTrue(mu_home > 0.05)
        self.assertTrue(mu_away > 0.05)
        for model in ("nb", "poisson", "geo_poisson"):
            dist = selector_grid.count_distribution(
                5.0, 4.5, "corners", model=model)
            self.assertAlmostEqual(sum(dist), 1.0, places=12, msg=model)
            win, push = selector_grid.price_count_over_under(
                dist, 9.5, "over")
            lose, lose_push = selector_grid.price_count_over_under(
                dist, 9.5, "under")
            self.assertAlmostEqual(win + lose, 1.0, places=12, msg=model)
            self.assertEqual((push, lose_push), (0.0, 0.0), msg=model)
        blended, record = selector_grid.blend_corners_with_market(9.0, 10.0)
        self.assertAlmostEqual(blended, 9.2, places=12)
        self.assertEqual(record["w"], 0.20)
        self.assertEqual(
            selector_grid._split_quarter(2.25), (2.0, 2.5))
        self.assertEqual(
            selector_grid._split_quarter(2.75), (2.5, 3.0))

    def test_run_folder_wiring_carries_selector_grid(self):
        self.assertIn("selector_grid.py", stage_run_chain.STAGE_FILES)
        manifest_path = os.path.join(FILES, "gate_modules_manifest.json")
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertIn("selector_grid.py", manifest["import_closure"])


if __name__ == "__main__":
    unittest.main()
