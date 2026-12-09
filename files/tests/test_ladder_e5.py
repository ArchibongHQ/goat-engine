"""test_ladder.py — staged tests for E5 ladder-aware de-vig.

Run standalone from this staging dir:  python3 test_ladder.py
(uses only the stdlib; no live files, no network, no booking.)

Coverage:
  * literature anchors for power / Shin / proportional / OO-EPC;
  * classification (cumulative / partition-shaped input / unknown /
    not_a_ladder / refusal on non-monotone rungs);
  * fair_cumulative conditional shares are NOT probabilities;
  * ladder-aware pricing on the real 1 Dec Holstein Kiel corners
    ladder (naive 0.282 vs correct 0.675);
  * MUTATION tests: a ladder priced the naive way must be flagged
    wrong, and priced the ladder-aware way must be right; removing
    the anchor must refuse absolute probabilities.
"""
import json
import math
import random
import sys
import unittest
from ci_skip import requires_fixture
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Live layout: ladder.py lives in files/ (the parent of tests/), not beside
# this test file as in the E5 staging dir.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ladder  # noqa: E402
from ladder import (  # noqa: E402
    anchor_fair_two_way, b1_method_for, booksum, classify_ladder,
    compare_devig_logloss, detect_ladder_groups, devig_ladder_market,
    devig_logloss, devig_market, devig_oo_epc, devig_power,
    devig_proportional, devig_shin, fair_cumulative, fit_fl_glm,
    fl_glm_gate, fl_glm_probabilities, ladder_levels,
    legacy_b1_method_for, naive_ladder_fair, parse_over_under_label,
)

# Real 1 Dec 2026 Bookie Nigeria prices, Holstein Kiel v Cologne,
# Corners - Over/Under (events.json, sr:match:76314458).
KIEL_CORNERS = [
    {"line": 8.5, "over_odds": 1.37, "under_odds": 2.85},
    {"line": 9.5, "over_odds": 1.60, "under_odds": 2.20},
    {"line": 10.5, "over_odds": 1.95, "under_odds": 1.76},
    {"line": 11.5, "over_odds": 2.45, "under_odds": 1.49},
    {"line": 12.5, "over_odds": 3.20, "under_odds": 1.31},
]
KIEL_OVER_RUNGS = [{"line": d["line"], "odds": d["over_odds"]}
                   for d in KIEL_CORNERS]


class TestStandardDevig(unittest.TestCase):
    def test_proportional_sums_to_one(self):
        p = devig_proportional([1.5, 4.2, 6.5])
        self.assertAlmostEqual(sum(p), 1.0, places=9)
        self.assertEqual([round(x, 3) for x in p], [0.63, 0.225, 0.145])

    def test_power_matches_published_values(self):
        # Statometrics worked example: 1.50/4.20/6.50 -> k=1.068,
        # 64.9% / 21.6% / 13.5%.
        p = devig_power([1.5, 4.2, 6.5])
        self.assertEqual([round(x, 3) for x in p], [0.649, 0.216, 0.135])
        self.assertAlmostEqual(sum(p), 1.0, places=9)

    def test_shin_matches_published_values(self):
        # Statometrics worked example: 1.50/4.20/7.00, z=0.0241 ->
        # 64.71% / 22.34% / 12.95%.
        p = devig_shin([1.5, 4.2, 7.0])
        for got, want in zip(p, (0.6471, 0.2234, 0.1295)):
            self.assertAlmostEqual(got, want, delta=0.001)
        self.assertAlmostEqual(sum(p), 1.0, places=9)

    def test_shin_is_single_winner_only(self):
        self.assertIsNone(devig_shin([1.25, 1.4, 2.0], k=2))
        res = devig_market([1.25, 1.4, 2.0], method="shin", k=2)
        self.assertEqual(res["method"], "proportional")
        self.assertEqual(res["fallback"], "shin-undefined-for-k!=1")

    def test_double_chance_sums_to_two(self):
        # The ORACLE-measured DC x2 trap: DC fairs sum to 2, never 1.
        p = devig_proportional([1.25, 2.0, 3.0], k=2)
        self.assertAlmostEqual(sum(p), 2.0, places=9)

    def test_b1_method_mapping(self):
        # D2 (approved 3 Dec 2026): power is the default everywhere;
        # OO-EPC is the shadow trial, not the live default. The legacy
        # mapping is the comparison arm / per-family fallback.
        self.assertEqual(b1_method_for(2), "power")
        self.assertEqual(b1_method_for(3), "power")
        self.assertEqual(b1_method_for(5), "power")
        self.assertEqual(b1_method_for(3, k=2), "power")
        self.assertEqual(legacy_b1_method_for(2), "proportional")
        self.assertEqual(legacy_b1_method_for(3), "shin")
        self.assertEqual(legacy_b1_method_for(5), "power")
        self.assertEqual(legacy_b1_method_for(3, k=2), "proportional")

    def test_default_devig_is_power(self):
        # D2 (approved 3 Dec 2026): the default de-vig is power
        # (was OO-EPC under P3).
        res = devig_market([1.5, 4.2, 6.5])
        self.assertEqual(res["method"], "power")
        self.assertEqual([round(x, 3) for x in res["probabilities"]],
                         [0.649, 0.216, 0.135])
        self.assertAlmostEqual(sum(res["probabilities"]), 1.0, places=9)

    def test_oo_epc_matches_hand_computation(self):
        # Goto et al. 2026 Algorithm 5 on 1.50/4.20/6.50:
        # sigma = sqrt(1-pi); z = (S-1)/sum(sigma); p = pi - z*sigma.
        probs, fb = devig_oo_epc([1.5, 4.2, 6.5])
        self.assertFalse(fb)
        self.assertAlmostEqual(sum(probs), 1.0, places=9)
        inv = [1 / 1.5, 1 / 4.2, 1 / 6.5]
        sig = [math.sqrt(1 - v) for v in inv]
        z = (sum(inv) - 1) / sum(sig)
        self.assertEqual([round(x, 4) for x in probs],
                         [round(v - z * s, 4) for v, s in zip(inv, sig)])

    def test_oo_epc_falls_back_to_proportional(self):
        # Heavy overround + deep longshot breaks the paper's
        # constraint (z > pi/sigma for the longshot) -> proportional
        # fallback, flagged. Verified by hand: pi=[0.952,0.667,0.01],
        # z=0.351 > pi/sigma=0.010 for the longshot.
        probs, fb = devig_oo_epc([1.05, 1.5, 100.0])
        self.assertTrue(fb)
        self.assertEqual(probs, devig_proportional([1.05, 1.5, 100.0]))

    def test_invalid_odds_rejected(self):
        for bad in ([], [1.0], [0.0], [-2.0], [float("nan")], ["x"]):
            with self.assertRaises(ValueError, msg=str(bad)):
                devig_proportional(bad)


class TestClassification(unittest.TestCase):
    def test_kiel_corners_is_cumulative(self):
        cls = classify_ladder(KIEL_OVER_RUNGS)
        self.assertEqual(cls["kind"], "cumulative")
        self.assertAlmostEqual(cls["booksum"], 2.588, places=3)
        self.assertTrue(cls["nested"] and cls["monotonic"])
        self.assertFalse(cls["refused"])

    def test_booksum_in_oracle_measured_range(self):
        # Plan E5: nested cards/corners ladders measured 2.29-3.28.
        cls = classify_ladder(KIEL_OVER_RUNGS)
        self.assertGreaterEqual(cls["booksum"], 2.29)
        self.assertLessEqual(cls["booksum"], 3.28)

    def test_single_rung_is_not_a_ladder(self):
        cls = classify_ladder([{"line": 9.5, "odds": 1.6}])
        self.assertEqual(cls["kind"], "not_a_ladder")

    def test_non_monotone_rungs_are_unknown_and_refused(self):
        # A deeper rung priced SHORTER than a shallower one: impossible
        # nesting (stale / corrupt feed). Must refuse, never price.
        rungs = [{"line": 8.5, "odds": 1.37},
                 {"line": 9.5, "odds": 1.30},
                 {"line": 10.5, "odds": 1.95}]
        cls = classify_ladder(rungs)
        self.assertEqual(cls["kind"], "unknown")
        self.assertTrue(cls["refused"])
        self.assertEqual(fair_cumulative(rungs)["absolute_probability"], False)
        self.assertIn("error", fair_cumulative(rungs))

    def test_under_side_nests_the_other_way(self):
        rungs = [{"line": 8.5, "odds": 2.85},
                 {"line": 9.5, "odds": 2.20},
                 {"line": 10.5, "odds": 1.76}]
        cls = classify_ladder(rungs, side="Under")
        self.assertEqual(cls["kind"], "cumulative")
        self.assertTrue(cls["monotonic"])

    def test_parse_labels(self):
        self.assertEqual(parse_over_under_label("Over 8.5"),
                         {"side": "Over", "line": 8.5})
        self.assertEqual(parse_over_under_label("Under 2.5"),
                         {"side": "Under", "line": 2.5})
        self.assertIsNone(parse_over_under_label("Home"))
        self.assertIsNone(parse_over_under_label("0-8"))
        self.assertIsNone(parse_over_under_label("Home (-0.5)"))


class TestCumulativeShares(unittest.TestCase):
    def test_shares_are_conditional_not_probabilities(self):
        res = fair_cumulative(KIEL_OVER_RUNGS)
        self.assertFalse(res["absolute_probability"])
        self.assertEqual(res["margin_source"], "ladder-cumulative")
        # Deepest rung's conditional share is 1.0 BY CONSTRUCTION — the
        # signature that this is not a probability.
        self.assertAlmostEqual(res["shares"][-1]["conditional_share"], 1.0)
        # First share equals the naive normalised value, by construction.
        self.assertAlmostEqual(res["shares"][0]["conditional_share"],
                               naive_ladder_fair(KIEL_OVER_RUNGS)[0]["p_naive"])
        # Shares do not sum to 1 (they are nested conditionals).
        self.assertNotAlmostEqual(
            sum(s["conditional_share"] for s in res["shares"]), 1.0, places=1)

    def test_deepest_rung_refused_without_anchor(self):
        # ORACLE ladder_fair: refuse the deepest rung unless anchored.
        # Here the module-level equivalent is ladder_levels with no
        # anchor: no absolute probability is produced at all.
        res = ladder_levels(KIEL_OVER_RUNGS, anchor_line=99.5,
                            anchor_p_over=0.5)
        self.assertIn("error", res)


class TestLadderPricing(unittest.TestCase):
    def _kiel_group(self):
        return {"event_id": "sr:match:76314458", "market_id": "166",
                "market_name": "Corners - Over/Under",
                "lines": [dict(d) for d in KIEL_CORNERS]}

    def test_per_line_anchor_beats_naive(self):
        priced = devig_ladder_market(self._kiel_group())
        by_line = {ln["line"]: ln for ln in priced["lines"]}
        # Over 8.5: naive 0.282 vs correct 0.698 (power default on the
        # per-line book 1.37/2.85, booksum 1.081 — D2, approved
        # 3 Dec 2026). Legacy proportional value is 0.675 — same
        # conclusion, different method.
        self.assertAlmostEqual(by_line[8.5]["p_naive_over"], 0.282, places=3)
        self.assertAlmostEqual(by_line[8.5]["p_fair_over"], 0.698, places=3)
        self.assertAlmostEqual(by_line[8.5]["per_line_booksum"], 1.081, places=3)
        self.assertEqual(by_line[8.5]["method"], "power")
        self.assertEqual(by_line[8.5]["margin_source"],
                         "ladder-per-line-anchor")
        self.assertTrue(by_line[8.5]["absolute_probability"])
        # Every rung: fair over+under sums to 1; fair is monotone.
        fairs = [by_line[ln]["p_fair_over"] for ln in (8.5, 9.5, 10.5, 11.5, 12.5)]
        self.assertTrue(all(fairs[i] > fairs[i + 1] for i in range(4)))
        for ln in (8.5, 9.5, 10.5, 11.5, 12.5):
            row = by_line[ln]
            self.assertAlmostEqual(row["p_fair_over"] + row["p_fair_under"],
                                   1.0, places=9)
            self.assertAlmostEqual(row["fair_odds_over"],
                                   1.0 / row["p_fair_over"], places=9)

    def test_ratio_chain_matches_per_line_anchor(self):
        # Remove the Under side from one rung: it must be recovered by
        # ratio-chaining from an anchored line, close to the true value.
        g = self._kiel_group()
        g["lines"][2]["under_odds"] = None  # Over 10.5 loses its anchor
        priced = devig_ladder_market(g)
        row = {ln["line"]: ln for ln in priced["lines"]}[10.5]
        self.assertEqual(row["margin_source"], "ladder-ratio-anchored")
        self.assertTrue(row["absolute_probability"])
        # True OO-EPC per-line value was 0.471; ratio-chain from the
        # 9.5 anchor must land within 2pp.
        self.assertAlmostEqual(row["p_fair_over"], 0.471, delta=0.02)

    def test_gap_in_lines_does_not_refuse_anchored_path(self):
        # Deviation D-E5-1: Bookie bookings ladders skip lines
        # (Over 1.5/2.5/3.5/5.5). The anchored path must still price.
        g = {"event_id": "sr:match:x", "market_id": "139",
             "market_name": "Bookings - Over/Under",
             "lines": [
                 {"line": 1.5, "over_odds": 1.10, "under_odds": 5.80},
                 {"line": 2.5, "over_odds": 1.35, "under_odds": 2.95},
                 {"line": 3.5, "over_odds": 1.84, "under_odds": 1.86},
                 {"line": 5.5, "over_odds": 4.60, "under_odds": 1.16}]}
        priced = devig_ladder_market(g)
        self.assertEqual(priced["classification_over"]["kind"], "cumulative")
        for row in priced["lines"]:
            self.assertTrue(row["absolute_probability"])
            self.assertAlmostEqual(row["p_fair_over"] + row["p_fair_under"],
                                   1.0, places=9)

    def test_unanchored_ladder_refuses_absolute_probabilities(self):
        g = {"event_id": "sr:match:x", "market_id": "166",
             "market_name": "Corners - Over/Under",
             "lines": [{"line": ln, "over_odds": o, "under_odds": None}
                       for ln, o in [(8.5, 1.37), (9.5, 1.6), (10.5, 1.95)]]}
        priced = devig_ladder_market(g)
        for row in priced["lines"]:
            self.assertIsNone(row["p_fair_over"])
            self.assertFalse(row["absolute_probability"])
            self.assertEqual(row["margin_source"], "ladder-conditional-only")
        self.assertIsNotNone(priced["conditional_shares_over"])

    def test_unusable_odds_dropped_not_fatal(self):
        # 0.0 placeholder odds (suspended line) must not crash the run.
        g = self._kiel_group()
        g["lines"].append({"line": 13.5, "over_odds": 0.0, "under_odds": 0.0})
        priced = devig_ladder_market(g)
        self.assertEqual(len(priced["lines"]), 5)
        self.assertGreaterEqual(priced["dropped_unusable_sides"], 2)

    def test_anchor_fair_two_way(self):
        # D2 (approved 3 Dec 2026): the anchor default is power now
        # (was OO-EPC); p_over is 0.698 under both at 3dp.
        a = anchor_fair_two_way(1.37, 2.85)
        self.assertEqual(a["method"], "power")
        self.assertAlmostEqual(a["p_over"], 0.698, places=3)
        self.assertAlmostEqual(a["booksum"], 1.081, places=3)
        legacy = anchor_fair_two_way(1.37, 2.85, method="proportional")
        self.assertAlmostEqual(legacy["p_over"], 0.675, places=3)


class TestMutation(unittest.TestCase):
    """Mutation tests: prove the naive path is caught and the fixed path
    is right, on the same ladder. If someone 'simplifies' the module
    back to cross-rung normalisation, these go red."""

    def test_mutation_naive_pricing_is_flagged_wrong(self):
        # MUTANT: price the Kiel ladder by cross-rung normalisation.
        naive = {r["line"]: r["p_naive"]
                 for r in naive_ladder_fair(KIEL_OVER_RUNGS)}
        correct = {ln["line"]: ln for ln in
                   devig_ladder_market(
                       {"event_id": "sr:match:76314458", "market_id": "166",
                        "market_name": "Corners - Over/Under",
                        "lines": [dict(d) for d in KIEL_CORNERS]})["lines"]}
        for line in (8.5, 9.5, 10.5, 11.5, 12.5):
            err_pp = abs(naive[line] - correct[line]["p_fair_over"]) * 100
            # The naive error is large on EVERY rung, not a rounding
            # difference: the test fails if any rung is within 5pp.
            self.assertGreater(err_pp, 5.0,
                               "naive price within 5pp of correct on line "
                               "%s — ladder detection is not biting" % line)
        # And the classifier itself must label the input cumulative.
        self.assertEqual(classify_ladder(KIEL_OVER_RUNGS)["kind"],
                         "cumulative")

    def test_mutation_ladder_without_ladder_awareness_is_wrong(self):
        # MUTANT: feed the ladder to the ORDINARY de-vig (as the live
        # pipeline does today for a rung list). The ordinary function
        # cannot know the rungs nest, so its output must NOT be used —
        # assert it differs from the ladder-aware price by > 20pp on
        # the shallowest rung, i.e. the gap this module exists to close.
        ordinary = devig_market([d["over_odds"] for d in KIEL_CORNERS],
                                method="proportional")
        aware = {ln["line"]: ln for ln in
                 devig_ladder_market(
                     {"event_id": "sr:match:76314458", "market_id": "166",
                      "market_name": "Corners - Over/Under",
                      "lines": [dict(d) for d in KIEL_CORNERS]})["lines"]}
        self.assertAlmostEqual(ordinary["probabilities"][0], 0.282, places=3)
        self.assertGreater(
            abs(ordinary["probabilities"][0]
                - aware[8.5]["p_fair_over"]) * 100, 20.0)

    def test_mutation_dropping_the_anchor_check_invents_probabilities(self):
        # MUTANT: if the unanchored path ever returned p_fair values,
        # this fails. The deepest rung's conditional share is 1.0 by
        # construction — returning it as a probability would claim a
        # certainty. Assert the module refuses instead.
        g = {"event_id": "sr:match:x", "market_id": "166",
             "market_name": "Corners - Over/Under",
             "lines": [{"line": ln, "over_odds": o, "under_odds": None}
                       for ln, o in [(8.5, 1.37), (9.5, 1.6), (10.5, 1.95)]]}
        priced = devig_ladder_market(g)
        self.assertTrue(all(row["p_fair_over"] is None
                            for row in priced["lines"]))
        shares = priced["conditional_shares_over"]["shares"]
        self.assertAlmostEqual(shares[-1]["conditional_share"], 1.0)
        self.assertFalse(priced["conditional_shares_over"]
                         ["absolute_probability"])


class TestDetectionOnRealBoard(unittest.TestCase):
    @requires_fixture("runs_2026_12_01")
    def test_detect_finds_kiel_corners_ladder(self):
        events = json.loads(
            (Path.home() / "workspace/daily-runs/2026-12-01/events.json"
             ).read_text())
        kiel = next(e for e in events
                    if e["eventId"] == "sr:match:76314458")
        groups = detect_ladder_groups(
            kiel["odds"]["markets"], event_id=kiel["eventId"])
        names = {(g["market_id"], g["market_name"]) for g in groups}
        self.assertIn(("166", "Corners - Over/Under"), names)
        self.assertIn(("18", "Over/Under"), names)
        corners = next(g for g in groups if g["market_id"] == "166")
        self.assertEqual(len(corners["lines"]), 5)

    def test_single_line_ou_is_not_a_ladder(self):
        # A market with one line is a plain two-way book.
        groups = detect_ladder_groups(
            [{"id": "18", "name": "Over/Under", "desc": "Over/Under",
              "outcomes": {"Over 2.5": 1.63, "Under 2.5": 2.20}}],
            event_id="sr:match:x")
        self.assertEqual(groups, [])


class TestFlGlmAndLogloss(unittest.TestCase):
    """P3: FL-GLM fit (design now, fitted at the 30-day gate) + the
    per-family log-loss validation harness."""

    @staticmethod
    def _synthetic_rows(n, beta_true, seed=7, overround=1.05):
        """Scored rows whose book carries favourite-longshot bias beta.

        True probs are favourite-heavy; the book's implied probs are
        pi ∝ p**(1/beta), so p_true ∝ pi**beta — exactly the FL-GLM
        relation with the given beta. Winners are drawn from p_true
        with a seeded RNG, so the test is deterministic.
        """
        rng = random.Random(seed)
        rows = []
        for _ in range(n):
            a = rng.uniform(0.55, 0.80)
            b = rng.uniform(0.10, 0.25)
            c = max(0.03, 1.0 - a - b)
            tot = a + b + c
            p = [a / tot, b / tot, c / tot]
            w = [x ** (1.0 / beta_true) for x in p]
            s = sum(w)
            odds = [s / (x * overround) for x in w]
            r = rng.random()
            acc, winner = 0.0, 2
            for i, pr in enumerate(p):
                acc += pr
                if r < acc:
                    winner = i
                    break
            rows.append((odds, winner))
        return rows

    def test_fl_glm_beta_one_is_multiplicative(self):
        self.assertEqual(fl_glm_probabilities([1.5, 4.2, 6.5], 1.0),
                         devig_proportional([1.5, 4.2, 6.5]))
        with self.assertRaises(ValueError):
            fl_glm_probabilities([1.5, 4.2, 6.5], 0.0)

    def test_fit_recovers_known_beta(self):
        rows = self._synthetic_rows(600, beta_true=1.3, seed=11)
        fit = fit_fl_glm(rows, n_bootstrap=30, seed=7)
        self.assertEqual(fit["n"], 600)
        # Recovered beta must be clearly above 1 and near the truth.
        self.assertGreater(fit["beta"], 1.15)
        self.assertLess(fit["beta"], 1.45)
        self.assertGreater(fit["loglik_gain_per_row"], 0.0)

    def test_gate_refuses_no_bias_family(self):
        # beta_true = 1.0: no favourite-longshot bias. The fit must
        # come back near 1 and the gate must refuse the switch
        # (Cardozo caution: never import a beta with an assumed sign).
        rows = self._synthetic_rows(600, beta_true=1.0, seed=13)
        fit = fit_fl_glm(rows, n_bootstrap=30, seed=7)
        self.assertAlmostEqual(fit["beta"], 1.0, delta=0.15)
        gate = fl_glm_gate(fit)
        self.assertFalse(gate["switch"])
        self.assertTrue(any("includes 0" in r for r in gate["reasons"]))

    def test_gate_refuses_small_n_even_with_real_bias(self):
        rows = self._synthetic_rows(60, beta_true=1.3, seed=17)
        fit = fit_fl_glm(rows, n_bootstrap=30, seed=7)
        gate = fl_glm_gate(fit)
        self.assertFalse(gate["switch"])
        self.assertTrue(any("below min_n" in r for r in gate["reasons"]))

    def test_compare_logloss_runs_and_names_a_winner(self):
        rows = self._synthetic_rows(200, beta_true=1.3, seed=19)
        out = compare_devig_logloss(rows)
        self.assertEqual(out["n"], 200)
        for m in ("oo_epc", "proportional", "shin", "power"):
            self.assertIn(m, out)
        self.assertIn(out["winner"],
                      ("oo_epc", "proportional", "shin", "power"))

    def test_mutation_biased_devig_worsens_logloss(self):
        # MUTANT: a deliberately biased de-vig — anti-power, p ∝
        # pi**0.5, which inflates longshots (the wrong direction
        # under favourite-longshot bias). On longshot-heavy scored
        # books it must score measurably worse than OO-EPC.
        rows = self._synthetic_rows(800, beta_true=1.3, seed=23)
        oo = sum(devig_logloss(o, w, "oo_epc") for o, w in rows) / len(rows)

        def biased_logloss(odds, winner):
            inv = [1.0 / o for o in odds]
            w = [v ** 0.5 for v in inv]
            s = sum(w)
            return -math.log(max(w[winner] / s, 1e-12))

        biased = sum(biased_logloss(o, w) for o, w in rows) / len(rows)
        self.assertGreater(biased - oo, 0.01,
                           "biased de-vig did not worsen log-loss: "
                           "biased=%.4f oo_epc=%.4f" % (biased, oo))


if __name__ == "__main__":
    unittest.main(verbosity=2)
