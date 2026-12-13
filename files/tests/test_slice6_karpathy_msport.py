#!/usr/bin/env python3
"""Slice 6 (13 Dec 2026): Karpathy re-pin disposition, evaluator v1.1
reporting layer, H7 conditional_temperature, hypothesis queue, program.md
current rules, and the MSport run-folder path fix.

These tests are hermetic: synthetic picks only, no DB, no network.
"""
import importlib.util
import json
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOOP = os.path.join(FILES, "karpathy-loop", "d-evaluator-loop")
sys.path.insert(0, LOOP)
sys.path.insert(0, FILES)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pick(date, family="totals", p=0.7, odds=1.5, outcome=1, **kw):
    d = {"date": date, "eventId": f"sr:match:{abs(hash((date, family, p, outcome))) % 10**8}",
         "family": family, "market_type": family, "odds": odds,
         "fair": 1.0 / odds, "p_raw": p, "p_cal": p, "outcome": outcome,
         "thin_data": 0, "pivoted": 0, "combined_score": 60.0,
         "clv_log": None}
    d.update(kw)
    return d


PICKS = [
    pick("2026-12-03", "totals", 0.8, 1.3, 1),
    pick("2026-12-03", "corners", 0.6, 1.8, 0),
    pick("2026-12-08", "totals", 0.75, 1.4, 1, clv_log=0.02),
    pick("2026-12-08", "halves", 0.65, 1.6, 0, thin_data=1, clv_log=-0.01),
    pick("2026-12-12", "1x2", 0.55, 2.0, 1, pivoted=1),
    pick("2026-12-12", "1x2", 0.55, 2.0, "push"),
]


class TestMsportPath(unittest.TestCase):
    def test_no_hardcoded_run_date(self):
        for f in ("msport.py", "early_msport.py"):
            src = open(os.path.join(FILES, f)).read()
            self.assertNotIn("daily-runs/2026-12-06", src, f)
            self.assertNotIn('WORK = "/home/hatch/workspace/daily-runs/', src, f)

    def test_resolve_work_dir_env_wins_then_script_dir(self):
        for f in ("msport.py", "early_msport.py"):
            mod = _load(f[:-3] + "_slice6", os.path.join(FILES, f))
            self.assertEqual(
                mod.resolve_work_dir({"GOAT_RUN_DIR": "/tmp/run-x"}),
                "/tmp/run-x")
            self.assertEqual(mod.resolve_work_dir({}), FILES)

    def test_import_does_not_execute(self):
        # Importing must not fetch or write: main() is guarded.
        for f in ("msport.py", "early_msport.py"):
            src = open(os.path.join(FILES, f)).read()
            self.assertIn('if __name__ == "__main__":', src, f)


class TestEvaluatorV11(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v11 = _load("evaluator_v11", os.path.join(LOOP, "evaluator_v11.py"))

    def test_version_and_gate_unchanged(self):
        self.assertTrue(self.v11.EVALUATOR_V11_VERSION.startswith("evaluator-v1.1"))
        rep = self.v11.build_report(PICKS)
        self.assertEqual(rep["gate_metric"], "log_loss")
        self.assertEqual(rep["overall"]["n_decisive"], 5)  # push excluded

    def test_regime_family_story_shadow_splits(self):
        rep = self.v11.build_report(PICKS)
        self.assertEqual(rep["by_regime"]["legacy_pre_story"]["n_decisive"], 2)
        self.assertEqual(rep["by_regime"]["story_first"]["n_decisive"], 2)
        self.assertEqual(rep["by_regime"]["cplus_every_fixture"]["n_decisive"], 1)
        self.assertEqual(rep["by_family"]["totals"]["n_decisive"], 2)
        self.assertEqual(rep["by_story"]["pivoted"]["n_decisive"], 1)
        self.assertEqual(rep["by_shadow"]["thin_data"]["n_decisive"], 1)
        self.assertEqual(rep["by_shadow"]["clean"]["n_decisive"], 4)

    def test_clv_coverage_honest(self):
        rep = self.v11.build_report(PICKS)
        self.assertEqual(rep["clv"]["n_with_clv"], 2)
        self.assertAlmostEqual(rep["clv"]["mean_log"], 0.005, places=6)
        rep2 = self.v11.build_report([pick("2026-12-08", clv_log=None)])
        self.assertIsNone(rep2["clv"]["mean_log"])
        self.assertEqual(rep2["clv"]["coverage"], 0.0)

    def test_rps_binary_equals_brier_and_is_labelled(self):
        rep = self.v11.build_report(PICKS)
        self.assertAlmostEqual(rep["rps"]["model"], rep["overall"]["brier_model"],
                               places=6)
        self.assertIn("binary", rep["rps"]["note"])

    def test_counterfactual_temp_shrink(self):
        cf = self.v11.counterfactual(
            PICKS, {"transform": "temp_shrink", "params": {"T": 1.5, "alpha": 0.5}})
        self.assertEqual(cf["n_decisive"], 5)
        self.assertIn("delta_logloss", cf)
        self.assertLessEqual(cf["bootstrap_ci"][0], cf["bootstrap_ci"][1])


class TestConditionalTemperature(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tr = _load("transforms_slice6", os.path.join(LOOP, "transforms.py"))

    def test_allowlisted(self):
        self.assertIn("conditional_temperature", self.tr.ALLOWED_TRANSFORMS)

    def test_map_uses_prior_day_only_no_same_day_leakage(self):
        picks = ([pick("2026-12-02", p=0.5, outcome=1)] * 40
                 + [pick("2026-12-03", p=0.5, outcome=0)] * 40)
        m = self.tr.conditional_temperature_map(picks)
        # 2 Dec: no prior day -> T=1. 3 Dec: prior gap +0.5 shrunk -> T<1.
        self.assertEqual(m["2026-12-02"], 1.0)
        self.assertLess(m["2026-12-03"], 1.0)
        # Flipping 3 Dec outcomes must not move 3 Dec's T.
        picks2 = ([pick("2026-12-02", p=0.5, outcome=1)] * 40
                  + [pick("2026-12-03", p=0.5, outcome=1)] * 40)
        self.assertEqual(self.tr.conditional_temperature_map(picks2)["2026-12-03"],
                         m["2026-12-03"])

    def test_apply_uses_date_map_default_one(self):
        spec = {"transform": "conditional_temperature",
                "params": {"temperature_by_date": {"2026-12-03": 1.5}}}
        p = pick("2026-12-03", p=0.8)
        self.assertLess(self.tr.apply_transform(p, spec), 0.8)
        p2 = pick("2026-12-04", p=0.8)
        self.assertAlmostEqual(self.tr.apply_transform(p2, spec), 0.8, places=6)


class TestProgramAndQueue(unittest.TestCase):
    def test_program_current_rules(self):
        src = open(os.path.join(LOOP, "program.md")).read()
        for needle in ("C-plus", "every fixture", "stale-odds",
                       "evaluator v1.1", "P2-201", "hypothesis_queue.json",
                       "13 Dec 2026"):
            self.assertIn(needle, src)

    def test_hypothesis_queue_shape_and_dispositions(self):
        q = json.load(open(os.path.join(LOOP, "hypothesis_queue.json")))
        ids = {e["id"] for e in q["queue"]}
        self.assertIn("P2-201", ids)
        self.assertIn("H7-RT01", ids)
        self.assertIn("H7-RT02", ids)
        for e in q["queue"]:
            self.assertTrue(e["status"], e["id"])
            self.assertTrue(e["falsifier"], e["id"])
            self.assertTrue(e["next_step"], e["id"])
        by_id = {e["id"]: e for e in q["queue"]}
        self.assertIn("HELD", by_id["P2-201"]["status"])
        self.assertIn("DROP", by_id["H7-RT02"]["status"])


if __name__ == "__main__":
    unittest.main()
