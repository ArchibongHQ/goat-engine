#!/usr/bin/env python3
"""Targeted tests: P2 joint honesty + xG-fallback/APWin (shadow/labelled)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                ".."))
import p2_joint_xg as p2


def leg(eid, conf=80, odds=1.40):
    return {"eventId": eid, "confidence": conf, "odds": odds,
            "market": "Over/Under", "outcome": "Over 1.5"}


class JointTest(unittest.TestCase):
    def test_trio_ordering_and_labels(self):
        j = p2.joint_honesty("top_5", [leg("E%d" % i) for i in range(5)])
        self.assertAlmostEqual(j["naive_joint"], 0.8 ** 5, places=6)
        self.assertLess(j["dependence_adjusted_joint"], j["naive_joint"])
        self.assertLessEqual(j["conservative_lower_bound_joint"],
                             j["dependence_adjusted_joint"])
        self.assertEqual(j["rho_source"], "interim_unfitted")
        self.assertFalse(j["lottery"])
        self.assertIn("naive", p2.joint_line(j))

    def test_measured_rho_used_and_labelled(self):
        de = {"status": "measured", "rho": 0.12, "day_sd": 0.09,
              "n_rows": 500, "n_days": 10}
        j = p2.joint_honesty("top_5", [leg("E1"), leg("E2")],
                             day_effect=de)
        self.assertEqual((j["rho"], j["rho_source"]),
                         (0.12, "measured_day_effect"))

    def test_lottery_labelling(self):
        legs = [leg("E%d" % i, conf=70, odds=1.4) for i in range(20)]
        j = p2.joint_honesty("hundred_odds", legs)
        self.assertTrue(j["lottery"])
        self.assertIn("Lottery ticket", j["lottery_label"])
        self.assertIn("%", j["lottery_label"])

    def test_kill_switch(self):
        self.assertIsNone(p2.joint_honesty(
            "top_5", [leg("E1")], env={"GOAT_P2_JOINT_HONESTY": "0"}))

    def test_day_effect_measured_and_insufficient(self):
        rows = []
        for d in range(6):
            for i in range(20):
                rows.append({"date": "2026-12-%02d" % (d + 1), "p": 0.6,
                             "y": 1 if (i + d) % 3 else 0})
        de = p2.estimate_day_effect(rows)
        self.assertEqual(de["status"], "measured")
        self.assertGreaterEqual(de["rho"], 0.0)
        self.assertEqual(p2.estimate_day_effect(rows[:5])["status"],
                         "insufficient")

    def test_overlap_jaccard_and_cap_warn_only(self):
        rush = [leg("E%d" % i) for i in range(22)]
        three = [leg("E%d" % i) for i in range(5)]
        ov = p2.slip_overlap(rush, three)
        self.assertAlmostEqual(ov["jaccard"], 5 / 22, places=4)
        self.assertEqual(ov["leg_sharing"], 1.0)
        self.assertTrue(ov["cap_exceeded"])
        self.assertEqual(ov["action"], "warn_only_no_rebuild")
        self.assertIn("sanctioned duplicate", ov["decision"])
        self.assertIn("Jaccard", p2.overlap_line(ov))
        ok = p2.slip_overlap([leg("A"), leg("B")], [leg("C"), leg("D")])
        self.assertFalse(ok["cap_exceeded"])


class XgFallbackTest(unittest.TestCase):
    def test_bucket_coverage_label(self):
        verdicts = [{"xg_kind": "none"}] * 9 + [{"xg_kind": "real"}]
        cov = p2.xg_coverage(verdicts)
        self.assertTrue(cov["low_coverage"])
        self.assertEqual(cov["real_share"], 0.1)
        self.assertIn("xG-fallback", p2.xg_fallback_label(
            {"xg_kind": "none"}, cov))
        self.assertIsNone(p2.xg_fallback_label({"xg_kind": "real"}, cov))
        # APWin-only cover is still fallback (never blended as real).
        self.assertEqual(p2.xg_bucket({"xg_kind": "apwin"}),
                         "xg_fallback")

    def test_separate_calibration_never_pooled(self):
        rows = ([{"p": 0.8, "y": 1, "xg_kind": "real"}] * 10
                + [{"p": 0.8, "y": 0, "xg_kind": "none"}] * 10)
        cal = p2.separate_calibration(rows)
        self.assertFalse(cal["pooled"])
        self.assertEqual(cal["buckets"]["xg_real"]["hit_rate"], 1.0)
        self.assertEqual(cal["buckets"]["xg_fallback"]["hit_rate"], 0.0)

    def test_fallback_lambda_shadow_widened(self):
        sot = p2.fallback_lambda({"sot_for": 5})
        self.assertEqual(sot["basis"], "shots_on_target")
        self.assertTrue(sot["shadow"])
        self.assertFalse(sot["affects_selections"])
        self.assertGreater(sot["sd"], sot["lambda"] ** 0.5)
        corners = p2.fallback_lambda({"corners_for": 6})
        self.assertEqual(corners["sd_widening_factor"], 2.0)
        self.assertIsNone(p2.fallback_lambda({}))
        self.assertIsNone(p2.fallback_lambda(
            {"shots_for": 10}, env={"GOAT_P2_XG_FALLBACK": "off"}))


class ApwinTest(unittest.TestCase):
    def _rows(self):
        fixtures = [{"eventId": "E%d" % i, "league": "L",
                     "level": "Senior" if i < 10 else "U21"}
                    for i in range(20)]
        doc = {"fixtures": {
            "E%d" % i: {"home": {"apwin_xg": 1.5},
                        "away": {"apwin_xg": 1.1},
                        "shadow_lambda_home": 1.4}
            for i in list(range(5)) + list(range(10, 19))}}
        return p2.apwin_rows(fixtures, doc)

    def test_missingness_and_ipw(self):
        rows = self._rows()
        miss = p2.apwin_missingness(rows)
        self.assertEqual(miss["overall"]["present"], 14)
        self.assertEqual(miss["by_level"]["Senior"]["coverage"], 0.5)
        ipw = p2.apwin_ipw(rows)
        self.assertEqual(ipw["status"], "ok")
        self.assertIn("selection_gap", ipw)

    def test_placebo_insufficient_without_settled(self):
        self.assertEqual(p2.apwin_placebo([])["status"], "insufficient")

    def test_placebo_detects_real_signal(self):
        rows = [{"p_base": 0.5, "p_apwin": 0.9 if i % 2 else 0.1,
                 "y": i % 2} for i in range(60)]
        out = p2.apwin_placebo(rows, n_perm=50)
        self.assertEqual(out["status"], "ok")
        self.assertGreater(out["actual_logloss_gain"],
                           out["placebo_mean_gain"])
        self.assertLess(out["p_value"], 0.1)



class RefitTest(unittest.TestCase):
    def _runs(self, root, days=6, per_day=20):
        for d in range(days):
            run = os.path.join(root, "2026-12-%02d" % (d + 1))
            os.makedirs(run)
            picks = [{"confidence": 60,
                      "grade": {"outcome_word":
                                "win" if (i + d) % 3 else "loss"}}
                     for i in range(per_day)]
            with open(os.path.join(run, "scores.json"), "w") as fh:
                json.dump({"date": "2026-12-%02d" % (d + 1),
                           "picks": picks}, fh)

    def test_refit_writes_measured_and_preserves_sections(self):
        with tempfile.TemporaryDirectory() as td:
            self._runs(td)
            out = os.path.join(td, "p2_day_effect.json")
            with open(out, "w") as fh:
                json.dump({"xg_coverage": {"n": 7},
                           "day_effect": {"status": "measured",
                                          "rho": 0.0458}}, fh)
            r = p2.refit_day_effect(td, out, now="2026-12-14T06:45:00+01:00")
            self.assertEqual(r["status"], "measured")
            self.assertEqual((r["n_rows"], r["n_days"]), (120, 6))
            doc = json.load(open(out))
            self.assertEqual(doc["xg_coverage"], {"n": 7})
            self.assertEqual(doc["day_effect"]["status"], "measured")
            self.assertEqual(doc["refit"]["scores_files"], 6)
            self.assertFalse(os.path.exists(out + ".tmp"))

    def test_insufficient_refit_keeps_previous_measured(self):
        with tempfile.TemporaryDirectory() as td:
            self._runs(td, days=1, per_day=5)
            out = os.path.join(td, "p2_day_effect.json")
            with open(out, "w") as fh:
                json.dump({"day_effect": {"status": "measured",
                                          "rho": 0.0458,
                                          "day_sd": 0.1075}}, fh)
            r = p2.refit_day_effect(td, out)
            self.assertEqual(r["status"], "kept_previous")
            self.assertEqual(r["rho"], 0.0458)
            self.assertEqual(json.load(open(out))["day_effect"]["rho"],
                             0.0458)

    def test_refit_kill_switch_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "p2_day_effect.json")
            r = p2.refit_day_effect(td, out,
                                    env={"GOAT_P2_JOINT_HONESTY": "0"})
            self.assertFalse(r["enabled"])
            self.assertFalse(os.path.exists(out))

    def test_refit_cli(self):
        with tempfile.TemporaryDirectory() as td:
            self._runs(td)
            out = os.path.join(td, "p2_day_effect.json")
            self.assertEqual(p2.main(["--refit", "--runs-root", td,
                                      "--out", out]), 0)
            self.assertEqual(json.load(open(out))["day_effect"]["status"],
                             "measured")

if __name__ == "__main__":
    unittest.main()
