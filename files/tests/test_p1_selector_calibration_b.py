"""P1 selector/calibration B shadow (slice 5/7, #268): lower-bound
selector, weights experiment, calibration ladder, hypothesis registry.
Shadow only: no live mutation, never Under, kill switches work."""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import hypothesis_registry as hr
import p1_selector_shadow as p1

CANDS = [
    {"market": "Over/Under", "outcome": "Over 2.5", "family": "totals",
     "chance": 0.62, "sd": 0.05, "odds": 1.9, "fair_prob": 0.55, "n": 100,
     "edge": 7, "confidence": 62, "data": 80, "lowvar": 60, "news": 50},
    {"market": "Over/Under", "outcome": "Under 2.5", "family": "totals",
     "chance": 0.95, "sd": 0.01, "odds": 1.1, "fair_prob": 0.9,
     "edge": 5, "confidence": 95, "data": 90, "lowvar": 90, "news": 90},
    {"market": "1X2", "outcome": "Home", "family": "1x2",
     "chance": 0.70, "sd": 0.20, "odds": 1.6, "fair_prob": 0.60,
     "thin": True, "edge": 10, "confidence": 70, "data": 30,
     "lowvar": 40, "news": 50},
]
LIVE = {"market": "1X2", "outcome": "Home"}


class LowerBoundTests(unittest.TestCase):
    def test_never_under_and_lb_ranking(self):
        row = p1.lower_bound_shadow(CANDS, LIVE, env={})
        self.assertEqual(row["shadow_pick"]["outcome"], "Over 2.5")
        self.assertEqual([e["outcome"] for e in row["excluded_under"]],
                         ["Under 2.5"])
        self.assertFalse(row["agrees_with_live"])
        pick = row["shadow_pick"]
        self.assertLess(pick["chance_lb"], pick["chance_shrunk"])
        self.assertLess(pick["chance_shrunk"], pick["chance"])  # market shrink
        self.assertAlmostEqual(pick["ev_lb"],
                               round(pick["chance_lb"] * 1.9 - 1, 4), places=3)

    def test_thin_is_penalty_not_exclusion(self):
        row = p1.lower_bound_shadow(CANDS, LIVE, env={})
        home = [r for r in row["ranking"] if r["outcome"] == "Home"][0]
        self.assertTrue(home["thin"])
        self.assertEqual(home["thin_penalty"], 0.03)

    def test_kill_switch_and_no_mutation(self):
        before = copy.deepcopy(CANDS)
        self.assertIsNone(p1.lower_bound_shadow(
            CANDS, LIVE, env={p1.LB_ENV: "off"}))
        p1.lower_bound_shadow(CANDS, LIVE, env={})
        self.assertEqual(CANDS, before)


class WeightsTests(unittest.TestCase):
    def test_schemes_and_rankings(self):
        row = p1.weights_shadow(CANDS, LIVE, env={})
        self.assertEqual(row["schemes"]["current"],
                         [0.30, 0.30, 0.15, 0.15, 0.10])
        self.assertAlmostEqual(sum(row["schemes"]["shrunk"]), 1.0)
        for ranking in row["rankings"].values():
            self.assertNotIn("Over/Under|Under 2.5", ranking)
            self.assertEqual(len(ranking), 2)
        self.assertIsNone(p1.weights_shadow(CANDS, env={p1.WEIGHTS_ENV: "0"}))


def _rows(family, n, p=0.7, win_rate=0.55):
    wins = int(n * win_rate)
    return [{"family": family, "p": p, "y": 1 if i < wins else 0}
            for i in range(n)]


class CalibrationTests(unittest.TestCase):
    def test_ladder_rungs_and_bars(self):
        out = p1.calibration_shadow(
            _rows("small", 50) + _rows("mid", 150) + _rows("big", 400),
            env={})
        f = out["families"]
        self.assertEqual(f["small"]["rung"], "identity_only")
        self.assertIsNone(f["small"]["beta"])
        self.assertEqual(f["mid"]["rung"], "beta_shrunk")
        self.assertIsNotNone(f["mid"]["beta"])
        self.assertIsNone(f["mid"]["platt"])
        self.assertEqual(f["big"]["rung"], "beta_platt_eligible")
        self.assertIsNotNone(f["big"]["platt"])
        # overconfident p=0.7, wins 55%: calibrated beats identity in-sample
        self.assertLess(f["big"]["beta"]["logloss"],
                        f["big"]["identity"]["logloss"])
        # single occupied bin with 400 >= 300: eligible by the per-bin bar
        self.assertTrue(f["big"]["venn_abers_eligible"])
        self.assertFalse(f["mid"]["venn_abers_eligible"])

    def test_venn_abers_needs_300_per_bin(self):
        rows = ([{"family": "f", "p": 0.55, "y": i % 2} for i in range(300)]
                + [{"family": "f", "p": 0.75, "y": i % 2} for i in range(300)])
        out = p1.calibration_shadow(rows, env={})
        self.assertTrue(out["families"]["f"]["venn_abers_eligible"])
        report = p1.sample_size_report(rows)
        self.assertIn("ELIGIBLE", report)
        self.assertIsNone(p1.calibration_shadow(rows, env={p1.CAL_ENV: "no"}))


def _entry(eid, day="2026-12-14", status="registered"):
    return {"id": eid, "title": "t", "hypothesis": "h", "falsifier": "f",
            "status": status, "registered_at": day,
            "primary_metric": "logloss",
            "multiplicity": {"method": "holm", "family_id": "fam",
                             "alpha": 0.05, "p_value": None,
                             "adjusted_p": None},
            "holdout": {"frozen": False, "window": None, "n": None,
                        "source": None, "digest": None,
                        "untouched_until": None},
            "decision": "rejected: CI included zero" if status == "rejected" else None}


class RegistryTests(unittest.TestCase):
    def test_seed_registry_valid_and_at_cap(self):
        reg = hr.load()
        self.assertEqual(hr.validate(reg), [])
        self.assertEqual(len(reg["hypotheses"]), 3)
        with self.assertRaises(ValueError):  # 4th this week breaches cap
            hr.add(copy.deepcopy(reg), _entry("H-extra"))

    def test_rejected_kept_and_decision_required(self):
        reg = {"hypotheses": [_entry("H-1", status="rejected")]}
        self.assertEqual(hr.validate(reg), [])
        bad = _entry("H-2", status="rejected")
        bad["decision"] = None
        self.assertTrue(hr.validate({"hypotheses": [bad]}))

    def test_frozen_holdout_immutable(self):
        e = _entry("H-1")
        hr.freeze_holdout(e, "2026-12-15..2027-01-11", 3000, "settled",
                          "2027-01-12")
        self.assertEqual(hr.validate({"hypotheses": [e]}), [])
        with self.assertRaises(ValueError):
            hr.freeze_holdout(e, "other", 1, "x", "2027-01-12")
        e["holdout"]["n"] = 999  # tamper after freeze
        self.assertTrue(any("digest" in err
                            for err in hr.validate({"hypotheses": [e]})))

    def test_holm_and_bh(self):
        self.assertEqual([round(x, 3) for x in hr.holm_adjust([0.01, 0.04])],
                         [0.02, 0.04])
        self.assertEqual([round(x, 3) for x in hr.bh_adjust([0.01, 0.04])],
                         [0.02, 0.04])
        reg = {"hypotheses": [_entry("H-1"), _entry("H-2", "2026-12-15")]}
        reg["hypotheses"][0]["multiplicity"]["p_value"] = 0.01
        reg["hypotheses"][1]["multiplicity"]["p_value"] = 0.04
        hr.adjust_family(reg, "fam")
        self.assertEqual(reg["hypotheses"][0]["multiplicity"]["adjusted_p"],
                         0.02)


class BoardShadowTests(unittest.TestCase):
    def test_shadow_log_for_board(self):
        rows = p1.shadow_log_for_board(
            [{"eventId": "sr:match:1", "candidates": CANDS,
              "live_pick": LIVE}], env={})
        self.assertEqual(len(rows), 1)
        self.assertIn("lower_bound", rows[0])
        self.assertIn("weights", rows[0])
        killed = p1.shadow_log_for_board(
            [{"eventId": "sr:match:1", "candidates": CANDS}],
            env={p1.LB_ENV: "off", p1.WEIGHTS_ENV: "off"})
        self.assertEqual(killed, [])


if __name__ == "__main__":
    unittest.main()
