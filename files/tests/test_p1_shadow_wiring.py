#!/usr/bin/env python3
"""P1/P3 shadow wiring: sidecars record, never decide, never block."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import p1_shadow_wiring as wiring  # noqa: E402
import preflight  # noqa: E402


def _inputs():
    verdicts = [{"eventId": "sr:match:1", "market": "1X2", "outcome": "Home",
                 "thin_data": False, "verdict_data_score": 70}]
    candidates = {"sr:match:1": {"model": {"lh": 1.6, "la": 1.1}, "cands": [
        {"market": "1X2", "outcome": "Home", "family": "1x2", "odds": 2.0,
         "raw": 0.55, "imp": 0.48,
         "score_breakdown": {"edge": 60, "confidence": 55, "data": 70,
                             "lowvar": 90, "news": 50}},
        {"market": "Total", "outcome": "Under 2.5", "family": "totals",
         "odds": 1.9, "raw": 0.60, "imp": 0.50,
         "score_breakdown": {"edge": 70, "confidence": 60, "data": 70,
                             "lowvar": 90, "news": 50}},
    ]}}
    events = {"sr:match:1": {"odds": {"markets": [
        {"name": "Corners - Over/Under", "specifier": "total=9.5",
         "outcomes": {"Over 9.5": 1.9, "Under 9.5": 1.9}},
        {"name": "Home Team Total Corners", "specifier": "total=4.5",
         "outcomes": {"Over 4.5": 2.0, "Under 4.5": 1.8}},
    ]}}}
    story = {"sr:match:1": {"league": "Test League", "lambda_home": 1.6,
                            "lambda_away": 1.1, "mu_corners_home": 5.4,
                            "mu_corners_away": 4.6,
                            "count_serial_rho": {"CORNERS": 0.12}}}
    return verdicts, candidates, events, story


class TestP1ShadowWiring(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "information_test.json"), "w") as fh:
            json.dump({"n_primary": 872, "days_primary": 9, "w_hat": 0.0,
                       "overall": {"w_hat": 0.0, "w_hat_prior": 0.077},
                       "by_family": {"1x2": {"n": 68, "days": 7},
                                     "totals": {"n": 350, "days": 9}}}, fh)

    def _run(self, env=None):
        v, c, e, s = _inputs()
        return wiring.run_p1_shadows(self.dir, v, c, e, s, "2026-12-14",
                                     env=env or {})

    def test_sidecars_written_and_record_only(self):
        rep = self._run()
        self.assertEqual(rep["errors"], {})
        for name in ("nb_corners_shadow.jsonl", "dixon_coles_shadow.jsonl",
                     "p1_selector_shadow.jsonl", "p1_shadow_report.json"):
            self.assertTrue(os.path.exists(os.path.join(self.dir, name)), name)
        nb = [json.loads(x) for x in open(os.path.join(
            self.dir, "nb_corners_shadow.jsonl"))]
        self.assertTrue(nb[0]["header"])
        self.assertFalse(nb[1]["decides"])
        self.assertTrue(all(not r["selectable"] for r in nb[1]["rows"]))
        self.assertGreater(len(nb[1]["rows"]), 0)
        dc = [json.loads(x) for x in open(os.path.join(
            self.dir, "dixon_coles_shadow.jsonl"))]
        self.assertFalse(dc[1]["decides"])
        self.assertIn("1x2", dc[1]["derived"])

    def test_lb_shadow_never_picks_under(self):
        self._run()
        row = json.loads(open(os.path.join(
            self.dir, "p1_selector_shadow.jsonl")).readline())
        pick = row["lower_bound"]["shadow_pick"]
        self.assertNotIn("Under", pick["outcome"])
        self.assertTrue(row["lower_bound"]["excluded_under"])

    def test_calibration_and_p3_records(self):
        rep = self._run()
        cal = rep["slices"]["calibration_ladder"]
        self.assertEqual(cal["n_primary"], 872)
        self.assertEqual(cal["families"]["1x2"]["rung"], "identity_only")
        self.assertEqual(cal["families"]["totals"]["rung"],
                         "beta_platt_eligible")
        self.assertFalse(cal["families"]["totals"]["venn_abers_eligible"])
        self.assertEqual(cal["learned_blend_weight"]["w_hat"], 0.0)
        self.assertFalse(cal["learned_blend_weight"]["applied_live"])
        p3 = rep["slices"]["p3_conditional_dependence"]
        self.assertIsNotNone(p3["mean_draw_prob_shift_vs_independent"])
        self.assertEqual(rep["r22"]["status"], "BLOCKED")

    def test_master_kill_switch(self):
        rep = self._run(env={"GOAT_P1_SHADOW_WIRING": "0"})
        self.assertEqual(rep["slices"], {})
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "nb_corners_shadow.jsonl")))

    def test_fail_open_on_garbage_inputs(self):
        rep = wiring.run_p1_shadows(self.dir, None, {"x": "junk"},
                                    None, {"y": {"lambda_home": "bad"}},
                                    "2026-12-14", env={})
        self.assertIsInstance(rep, dict)  # never raises, board stands
        self.assertTrue(os.path.exists(
            os.path.join(self.dir, "p1_shadow_report.json")))

    def test_verdicts_not_mutated(self):
        v, c, e, s = _inputs()
        before = json.dumps(v, sort_keys=True)
        wiring.run_p1_shadows(self.dir, v, c, e, s, "2026-12-14", env={})
        self.assertEqual(json.dumps(v, sort_keys=True), before)

    def test_preflight_registry_check(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        check = preflight.check_hypothesis_registry(here, here)
        self.assertIn(check.status, ("PASS", "SKIP"))
        bad = tempfile.mkdtemp()
        os.makedirs(os.path.join(bad, "karpathy-loop"))
        with open(os.path.join(bad, "karpathy-loop",
                               "hypothesis_registry.json"), "w") as fh:
            json.dump({"hypotheses": [{"id": "H1"}]}, fh)
        self.assertEqual(
            preflight.check_hypothesis_registry(bad, bad).status, "FAIL")

    def test_board_footnote_renders_sample_size(self):
        self._run()
        import build_report
        html = build_report.p1_shadow_section(run_dir=self.dir)
        self.assertIn("872 picks over 9 days", html)
        # Test-change-reason (lane 119): the calibration
        # rung prints in full words in the producer panel.
        self.assertIn("identity only", html)
        self.assertNotIn("identity_only", html)
        # Test-change-reason (lane 119): the flag state and
        # the negative binomial corners model print in full
        # words, restoring the model name lane 114 dropped.
        self.assertIn("corners flag stays off", html)
        self.assertIn("negative binomial corners model", html)
        self.assertEqual(build_report.p1_shadow_section(
            run_dir=tempfile.mkdtemp()), "")


if __name__ == "__main__":
    unittest.main()
