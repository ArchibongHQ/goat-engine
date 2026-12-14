"""A8 ratification tests — landed, run against the live model_core.py.

Run from the goal files dir:
    python3 -m unittest tests.test_a8_ratification -v

Covers the Patch 1 additions to model_core.py (HFPTS blend, candidate
choice, per-league helpers) AND the mutation tests the task requires:
  - the calibration gate (C13) can go red: a mutant with the Brier
    condition removed must be caught by the gate tests;
  - P(Under 2.5) can never surface as a selection: a mutant that renames
    the internal key to a bare selectable key must be caught, and the live
    source must contain no bare Under key at all;
  - the NO-FLIP minN gate can go red: a mutant with minN lowered must be
    caught.

Stdlib unittest only. The live model_core.py (Patch 1 landed 1 Dec
2026) is imported from the goal files dir; the mutation harness loads
mutants of the same live source.
"""

import importlib.util
import math
import os
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.dirname(HERE)
sys.path.insert(0, LIVE)

# /tmp is a 512M tmpfs and is full in this environment; keep mutant
# scratch under ~/workspace/scratch (regenerable, never shipped).
# Honours TMPDIR when the suite sets one.
tempfile.tempdir = os.environ.get(
    "TMPDIR", os.path.expanduser("~/workspace/scratch/integration/a8-mutants"))
os.makedirs(tempfile.tempdir, exist_ok=True)

import model_core as mc

LIVE_MODEL_CORE = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files/model_core.py")
# Patch 1 is landed, so the live file IS the patched file.
STAGED_MODEL_CORE = LIVE_MODEL_CORE


def load_mutant(replacements, module_name, source_path=None):
    """Load a mutant of a model_core.py source.

    replacements: list of (old, new) exact strings; each old must occur
    exactly once in the source. source_path defaults to the LIVE file;
    pass STAGED_MODEL_CORE for mutants of Patch 1 additions (the live
    file does not contain them yet). Returns the loaded module.
    """
    with open(source_path or LIVE_MODEL_CORE) as f:
        src = f.read()
    for old, new in replacements:
        assert src.count(old) == 1, "mutant anchor not unique: %r" % old[:80]
        src = src.replace(old, new)
    with tempfile.TemporaryDirectory(prefix="a8_mutant_") as tmp:
        path = os.path.join(tmp, module_name + ".py")
        with open(path, "w") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location(module_name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


class TestHfptsBlend(unittest.TestCase):
    def test_formula_hand_computed(self):
        # p_comb = (3*0.4 + 3*0.6) / (3+3) = 3.0/6 = 0.5.
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 3.0), 0.5)
        # W = 6, A = 3: (1.2 + 3.6) / 9 = 0.53333...
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 6.0), 0.5333333333)
        # W = 1.5: (1.2 + 0.9) / 4.5 = 0.46666...
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 1.5), 0.4666666667)

    def test_w_zero_is_market(self):
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 0.0), 0.4)
        self.assertAlmostEqual(mc.hfpts_blend(0.7, 0.1, 0.0), 0.7)

    def test_large_w_tends_to_stats(self):
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 3000.0), 0.6, places=3)

    def test_a_market_default_is_three(self):
        self.assertEqual(mc.A_MARKET, 3.0)
        # Explicit a_market must match the default.
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 3.0, a_market=3.0),
                               mc.hfpts_blend(0.4, 0.6, 3.0))

    def test_validation(self):
        with self.assertRaises(ValueError):
            mc.hfpts_blend(1.2, 0.6, 3.0)       # p_mkt > 1
        with self.assertRaises(ValueError):
            mc.hfpts_blend(0.4, -0.1, 3.0)      # p_stats < 0
        with self.assertRaises(ValueError):
            mc.hfpts_blend(0.4, 0.6, -1.0)      # W < 0
        with self.assertRaises(ValueError):
            mc.hfpts_blend(0.4, 0.6, 3.0, a_market=0.0)

    def test_edge_ceiling(self):
        self.assertEqual(mc.HFPTS_EDGE_CEIL, 0.08)
        # 0.6 vs market 0.4: clipped to 0.48.
        self.assertAlmostEqual(mc.hfpts_edge_ceiling(0.6, 0.4), 0.48)
        # No clip when the gap is inside the ceiling.
        self.assertAlmostEqual(mc.hfpts_edge_ceiling(0.45, 0.4), 0.45)
        # A stats probability BELOW the market is never raised.
        self.assertAlmostEqual(mc.hfpts_edge_ceiling(0.3, 0.4), 0.3)
        with self.assertRaises(ValueError):
            mc.hfpts_edge_ceiling(0.6, 0.4, ceiling=-0.1)

    def test_reliability(self):
        self.assertEqual(mc.HFPTS_REL_K, 8.0)
        self.assertAlmostEqual(mc.hfpts_reliability(0), 0.0)
        self.assertAlmostEqual(mc.hfpts_reliability(8), 0.5)
        self.assertAlmostEqual(mc.hfpts_reliability(24), 0.75)
        with self.assertRaises(ValueError):
            mc.hfpts_reliability(-1)

    def test_blend_with_ceilinged_stats(self):
        # Pipeline order: ceiling first (step 5), blend second (step 6).
        p_stats = mc.hfpts_edge_ceiling(0.6, 0.4)  # 0.48
        out = mc.hfpts_blend(0.4, p_stats, 3.0)
        self.assertAlmostEqual(out, (3 * 0.4 + 3 * 0.48) / 6)


class TestCompareCandidates(unittest.TestCase):
    def _rows(self, n=400):
        outcomes = [i % 2 for i in range(n)]
        return outcomes

    def test_insufficient_data_below_min_n(self):
        outcomes = self._rows(299)
        grid = [0.9 if o == 1 else 0.1 for o in outcomes]
        blend = [0.6 if o == 1 else 0.4 for o in outcomes]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "insufficient-data")
        self.assertIsNone(out["winner"])
        self.assertEqual(out["n"], 299)

    def test_grid_wins_when_only_grid_beats_market(self):
        outcomes = self._rows(400)
        grid = [0.9 if o == 1 else 0.1 for o in outcomes]    # Brier 0.01
        blend = [0.6 if o == 1 else 0.4 for o in outcomes]   # Brier 0.16
        market = [0.6 if o == 1 else 0.4 for o in outcomes]  # Brier 0.16
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "grid")
        self.assertEqual(out["winner"], "grid")
        self.assertAlmostEqual(out["grid_brier"], 0.01)
        self.assertAlmostEqual(out["market_brier"], 0.16)

    def test_blend_wins_when_only_blend_beats_market(self):
        outcomes = self._rows(400)
        grid = [0.6 if o == 1 else 0.4 for o in outcomes]
        blend = [0.9 if o == 1 else 0.1 for o in outcomes]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "blend")
        self.assertEqual(out["winner"], "blend")

    def test_both_win_lower_brier_wins(self):
        outcomes = self._rows(400)
        grid = [0.9 if o == 1 else 0.1 for o in outcomes]    # 0.01
        blend = [0.8 if o == 1 else 0.2 for o in outcomes]   # 0.04
        market = [0.6 if o == 1 else 0.4 for o in outcomes]  # 0.16
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "grid")
        self.assertAlmostEqual(out["brier_gap_candidates"], 0.03)

    def test_both_win_but_gap_below_floor_is_tie(self):
        outcomes = self._rows(400)
        grid = [0.9 if o == 1 else 0.1 for o in outcomes]      # 0.01
        blend = [0.899 if o == 1 else 0.101 for o in outcomes]  # 0.010201
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "tie")
        self.assertIsNone(out["winner"])
        self.assertLess(out["brier_gap_candidates"], 0.002)

    def test_no_flip_when_neither_beats_market(self):
        outcomes = self._rows(400)
        grid = [0.6 if o == 1 else 0.4 for o in outcomes]
        blend = [0.55 if o == 1 else 0.45 for o in outcomes]
        market = [0.9 if o == 1 else 0.1 for o in outcomes]
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "no-flip")
        self.assertIsNone(out["winner"])

    def test_no_flip_when_not_held_out(self):
        outcomes = self._rows(400)
        grid = [0.9 if o == 1 else 0.1 for o in outcomes]
        blend = [0.6 if o == 1 else 0.4 for o in outcomes]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        out = mc.compare_candidates(grid, blend, market, outcomes, held_out=False)
        self.assertEqual(out["verdict"], "no-flip")
        self.assertIsNone(out["winner"])
        # The numbers still show the grid winning — the verdict, not the
        # arithmetic, is what held-out status changes.
        self.assertGreater(out["market_brier"] - out["grid_brier"], 0.002)

    def test_length_mismatch_raises(self):
        with self.assertRaises(ValueError):
            mc.compare_candidates([0.5] * 400, [0.5] * 400, [0.5] * 399,
                                  [1] * 400, held_out=True)


class TestPerLeagueHelpers(unittest.TestCase):
    def test_calibration_by_league_groups_rows(self):
        rows = ([{"model_prob": 0.55, "outcome": 1, "league": "E0"}] * 6
                + [{"model_prob": 0.55, "outcome": 0, "league": "E0"}] * 4
                + [{"model_prob": 0.9, "outcome": 1, "league": "SC1"}] * 2)
        out = mc.calibration_by_league(rows)
        self.assertEqual(sorted(out.keys()), ["E0", "SC1"])
        e0 = next(c for c in out["E0"] if c["band"] == "50-60%")
        self.assertEqual(e0["n"], 10)
        self.assertAlmostEqual(e0["actual_rate"], 0.6)
        sc1 = next(c for c in out["SC1"] if c["band"] == "80%+")
        self.assertEqual(sc1["n"], 2)
        self.assertAlmostEqual(sc1["actual_rate"], 1.0)

    def test_calibration_by_league_missing_league_raises(self):
        with self.assertRaises(ValueError):
            mc.calibration_by_league([{"model_prob": 0.5, "outcome": 1}])

    def test_calibration_by_league_banding_on_market(self):
        rows = [{"market_prob": 0.25, "outcome": 1, "league": "E0"}] * 3
        out = mc.calibration_by_league(rows, band_on="market_prob")
        cell = next(c for c in out["E0"] if c["band"] == "20-30%")
        self.assertEqual(cell["n"], 3)

    def test_fit_rho_by_league(self):
        matches = {
            "E0": [{"home_goals": 0, "away_goals": 0,
                    "lambda_home": 1.0, "lambda_away": 1.0}] * 40,
            "SC1": [{"home_goals": 1, "away_goals": 0,
                     "lambda_home": 1.0, "lambda_away": 1.0}] * 10,
        }
        out = mc.fit_rho_by_league(matches)
        self.assertEqual(sorted(out.keys()), ["E0", "SC1"])
        self.assertEqual(out["E0"]["status"], "fitted")
        self.assertEqual(out["E0"]["rho"], -0.5)
        self.assertEqual(out["SC1"]["status"], "insufficient-data")
        self.assertEqual(out["SC1"]["rho"], 0.0)

    def test_fit_rho_by_league_rejects_non_dict(self):
        with self.assertRaises(ValueError):
            mc.fit_rho_by_league([{"home_goals": 0, "away_goals": 0,
                                   "lambda_home": 1.0, "lambda_away": 1.0}])


class TestMutationCalibrationGateCanGoRed(unittest.TestCase):
    """C13: the calibration gate must reject when Brier does NOT improve,
    even when the factor is inside [0.7, 1.0]. Prove the test can go red:
    a mutant with the Brier condition removed must be CAUGHT — i.e. the
    mutant accepts a case the real gate rejects."""

    def test_real_gate_rejects_same_brier(self):
        ok, _ = mc.calibration_factor_accepted(0.9, 0.24, 0.24)
        self.assertFalse(ok)

    @requires_fixture("live_files")
    def test_mutant_without_brier_condition_accepts_same_brier(self):
        mutant = load_mutant([
            ('''    if brier_after >= brier_before:
        return False, ("Brier did not improve (before %.4f, after %.4f)"
                       % (brier_before, brier_after))''',
             '''    if False:
        return False, "unreachable"'''),
        ], "model_core_mutant_nobrier")
        ok, _ = mutant.calibration_factor_accepted(0.9, 0.24, 0.24)
        # The mutant accepts what the real gate rejects: the test
        # discriminates the Brier half of C13. If this assertion ever
        # fails, the gate test has lost its power.
        self.assertTrue(ok)
        # And the real gate still rejects the same input.
        real_ok, _ = mc.calibration_factor_accepted(0.9, 0.24, 0.24)
        self.assertFalse(real_ok)


class TestMutationUnderNeverSurfaces(unittest.TestCase):
    """L3 / rule 17: P(Under 2.5) is MODEL-INTERNAL ONLY. Prove the
    labelling can go red: a mutant that renames the internal key to a
    bare selectable key must be CAUGHT by the source scan and the
    output-shape assertions."""

    @requires_fixture("live_files")
    def test_live_source_has_no_bare_under_key(self):
        with open(LIVE_MODEL_CORE) as f:
            src = f.read()
        self.assertNotIn('"p_under_2_5"', src)
        self.assertNotIn("'p_under_2_5'", src)
        # The only Under key in the module is the internal one.
        self.assertIn("p_under_2_5_internal", src)

    def test_live_output_carries_only_internal_under(self):
        m = mc.match_probabilities(1.5, 1.0)
        self.assertNotIn("p_under_2_5", m)
        self.assertIn("p_under_2_5_internal", m)
        self.assertTrue(m["under_2_5_is_internal_only"])
        self.assertIn("MODEL-INTERNAL ONLY", m["p_under_2_5_internal_note"])
        self.assertIn("rule 17", m["p_under_2_5_internal_note"])
        # No output key anywhere in the dict is selection-shaped.
        for key in m:
            self.assertNotIn("selection", key)
            self.assertNotIn("select", key)

    @requires_fixture("live_files")
    def test_mutant_with_bare_under_key_is_caught(self):
        mutant = load_mutant([
            ('"p_under_2_5_internal": 1.0 - p_over_2_5,',
             '"p_under_2_5": 1.0 - p_over_2_5,'),
        ], "model_core_mutant_bareunder")
        m = mutant.match_probabilities(1.5, 1.0)
        # The mutant DOES emit the bare key: the scan above must catch
        # exactly this. Assert the mutant differs from live, so a test
        # that only checked values (not key names) would still fail.
        self.assertIn("p_under_2_5", m)
        self.assertNotIn("p_under_2_5_internal", m)
        live = mc.match_probabilities(1.5, 1.0)
        self.assertNotIn("p_under_2_5", live)

    def test_no_public_function_can_emit_an_under_selection(self):
        # Every public function name in the module: none is a selector,
        # and none mentions Under as something it returns.
        public = [n for n in dir(mc) if not n.startswith("_")]
        self.assertNotIn("select_under", public)
        self.assertNotIn("under_selection", public)
        for name in public:
            self.assertFalse(name.startswith("select_"), name)


class TestMutationNoFlipGateCanGoRed(unittest.TestCase):
    """The NO-FLIP minN gate must be able to go red: a mutant with minN
    lowered to 10 must ship on 263 rows where the real gate refuses."""

    def _rows(self, n=263):
        outcomes = [i % 2 for i in range(n)]
        model = [0.9 if o == 1 else 0.1 for o in outcomes]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        return model, market, outcomes

    def test_real_gate_refuses_263_rows(self):
        model, market, outcomes = self._rows(263)
        out = mc.evaluate_vs_market(model, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "insufficient-data")
        self.assertFalse(out["ship"])

    @requires_fixture("live_files")
    def test_mutant_with_minn_10_ships_on_263_rows(self):
        mutant = load_mutant([
            ("MIN_N_GATE = 300", "MIN_N_GATE = 10"),
        ], "model_core_mutant_minn10")
        model, market, outcomes = self._rows(263)
        out = mutant.evaluate_vs_market(model, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "ship")
        self.assertTrue(out["ship"])


class TestMutationBlendCanGoRed(unittest.TestCase):
    """The HFPTS blend tests must discriminate: a mutant that swaps the
    market and stats weights must fail the hand-computed values."""

    @requires_fixture("live_files")
    def test_mutant_swapped_weights_fails_hand_computed(self):
        # The blend lives only in the PATCHED source, so the mutant is
        # built from the staged copy, not the live file.
        mutant = load_mutant([
            ("return (a_market * p_mkt + w_stats * p_stats) / (a_market + w_stats)",
             "return (a_market * p_stats + w_stats * p_mkt) / (a_market + w_stats)"),
        ], "model_core_mutant_blendswap", source_path=STAGED_MODEL_CORE)
        # Hand-computed live value: (3*0.4 + 3*0.6)/6 = 0.5.
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 3.0), 0.5)
        # The mutant returns (3*0.6 + 3*0.4)/6 = 0.5 too (symmetric at
        # W == A), so use an asymmetric case: W=1.5 -> live 0.4667,
        # mutant (3*0.6 + 1.5*0.4)/4.5 = 0.5333.
        self.assertAlmostEqual(mc.hfpts_blend(0.4, 0.6, 1.5), 0.4666666667)
        self.assertAlmostEqual(mutant.hfpts_blend(0.4, 0.6, 1.5), 0.5333333333)
        self.assertNotAlmostEqual(mutant.hfpts_blend(0.4, 0.6, 1.5),
                                  0.4666666667)


class TestMutationSkellamCanGoRed(unittest.TestCase):
    """The Skellam cross-check must discriminate: a mutant with a broken
    Bessel series must fail the grid comparison."""

    @requires_fixture("live_files")
    def test_mutant_bessel_fails_cross_check(self):
        mutant = load_mutant([
            ("term = (half ** (2 * m + n)) / (",
             "term = (half ** (2 * m)) / ("),
        ], "model_core_mutant_bessel")
        grid = mutant.scoreline_grid(1.5, 1.0, max_goals=10)
        diff = {}
        for (h, a), p in grid.items():
            diff[h - a] = diff.get(h - a, 0.0) + p
        # Live: Skellam matches the grid diff to ~1e-6. Mutant: off by
        # orders of magnitude on at least one k.
        live_err = max(abs(mc.skellam_pmf(k, 1.5, 1.0) - diff[k])
                       for k in range(-5, 6))
        self.assertLess(live_err, 1e-5)
        mutant_err = max(abs(mutant.skellam_pmf(k, 1.5, 1.0) - diff[k])
                         for k in range(-5, 6))
        self.assertGreater(mutant_err, 1e-3)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestLogPoolWeight(unittest.TestCase):
    """P1 (approved): the log-opinion-pool weight of a model vs the market
    (Pitcan 2026). w = 0.000 means the model adds nothing to the market."""

    def _alt(self, n=400):
        return [i % 2 for i in range(n)]

    def test_weight_zero_when_model_equals_market(self):
        outcomes = self._alt()
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        out = mc.log_pool_weight(market, market, outcomes)
        self.assertEqual(out["weight"], 0.0)
        self.assertAlmostEqual(out["improvement_vs_market"], 0.0)

    def test_weight_one_when_model_clearly_better(self):
        outcomes = self._alt()
        model = [0.9 if o == 1 else 0.1 for o in outcomes]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        out = mc.log_pool_weight(model, market, outcomes)
        self.assertEqual(out["weight"], 1.0)
        self.assertAlmostEqual(out["log_loss_pooled"], out["log_loss_model"])
        self.assertGreater(out["improvement_vs_market"], 0.2)

    def test_weight_zero_when_model_worse(self):
        outcomes = self._alt()
        model = [0.6 if o == 1 else 0.4 for o in outcomes]
        market = [0.9 if o == 1 else 0.1 for o in outcomes]
        out = mc.log_pool_weight(model, market, outcomes)
        self.assertEqual(out["weight"], 0.0)

    def test_interior_weight_when_model_wins_half_the_rows(self):
        # Model wins on o=1 rows (0.9 vs market 0.6) but loses on o=0
        # rows (0.45 vs market 0.3): neither dominates, so the pool must
        # sit strictly between. (Verified: w = 0.75, pooled log-loss
        # 0.3443 beats market 0.4338 and model 0.3516.)
        outcomes = self._alt()
        model, market = [], []
        for o in outcomes:
            if o == 1:
                model.append(0.9)
                market.append(0.6)
            else:
                model.append(0.45)
                market.append(0.3)
        out = mc.log_pool_weight(model, market, outcomes)
        self.assertAlmostEqual(out["weight"], 0.75)
        self.assertLess(out["log_loss_pooled"], out["log_loss_market"])
        self.assertLess(out["log_loss_pooled"], out["log_loss_model"])

    def test_validation(self):
        with self.assertRaises(ValueError):
            mc.log_pool_weight([0.5], [0.5], [1, 0])
        with self.assertRaises(ValueError):
            mc.log_pool_weight([0.5], [0.5], [2])


class TestTemperature(unittest.TestCase):
    """P5 (approved): 1-parameter temperature scaling on logit(p)."""

    def test_apply_hand_values(self):
        # logit(0.9) = ln 9 = 2.1972; /2 = 1.0986; sigmoid = 0.75.
        self.assertAlmostEqual(mc.apply_temperature(0.9, 2.0), 0.75, places=9)
        self.assertAlmostEqual(mc.apply_temperature(0.9, 1.0), 0.9)
        # Temperature cannot move the base rate: 0.5 stays 0.5.
        for t in (0.5, 1.0, 2.0, 5.0):
            self.assertAlmostEqual(mc.apply_temperature(0.5, t), 0.5)
        # T > 1 softens toward 0.5; T < 1 sharpens away from it.
        self.assertLess(mc.apply_temperature(0.9, 2.0), 0.9)
        self.assertGreater(mc.apply_temperature(0.9, 0.5), 0.9)
        with self.assertRaises(ValueError):
            mc.apply_temperature(0.9, 0.0)

    def test_fit_softens_overconfident_forecasts(self):
        probs = [0.9] * 200 + [0.1] * 200
        outcomes = [1] * 100 + [0] * 100 + [1] * 100 + [0] * 100
        out = mc.fit_temperature(probs, outcomes)
        self.assertGreater(out["temperature"], 1.0)
        self.assertGreater(out["improvement"], 0.0)
        self.assertLess(out["log_loss_after"], out["log_loss_before"])

    def test_fit_stays_at_one_on_calibrated_forecasts(self):
        # Every forecast 0.6, outcomes 60% ones: T = 1 is already optimal.
        probs = [0.6] * 400
        outcomes = [1] * 240 + [0] * 160
        out = mc.fit_temperature(probs, outcomes)
        self.assertAlmostEqual(out["temperature"], 1.0)
        self.assertAlmostEqual(out["improvement"], 0.0, places=9)


class TestPlatt(unittest.TestCase):
    """P5 (approved): Platt (a, b) — fitted separately, used ONLY if a
    base-rate bias is shown."""

    def test_apply_hand_values(self):
        self.assertAlmostEqual(mc.apply_platt(0.7, 1.0, 0.0), 0.7)
        self.assertAlmostEqual(mc.apply_platt(0.5, 1.0, 0.0), 0.5)
        # b = 1 at p = 0.5: sigmoid(1) = 0.73106.
        self.assertAlmostEqual(mc.apply_platt(0.5, 1.0, 1.0), 0.7310585786,
                               places=9)
        with self.assertRaises(ValueError):
            mc.apply_platt(0.7, 1.0, float("inf"))

    def test_fit_finds_negative_intercept_on_biased_forecasts(self):
        # Forecast 0.7 always, outcomes 50/50: the intercept must pull
        # the forecast down toward 0.5.
        probs = [0.7] * 400
        outcomes = [i % 2 for i in range(400)]
        out = mc.fit_platt(probs, outcomes)
        self.assertLess(out["b"], 0.0)
        self.assertGreater(out["improvement"], 0.0)
        self.assertLess(out["log_loss_after"], out["log_loss_before"])

    def test_fit_stays_at_identity_on_calibrated_forecasts(self):
        probs = [0.6] * 400
        outcomes = [1] * 240 + [0] * 160
        out = mc.fit_platt(probs, outcomes)
        self.assertAlmostEqual(out["a"], 1.0)
        self.assertAlmostEqual(out["b"], 0.0)
        self.assertAlmostEqual(out["improvement"], 0.0, places=9)


class TestDirichlet(unittest.TestCase):
    """P5 (approved): Dirichlet calibration for 3-class 1X2 (Kull 2019)."""

    def test_apply_identity(self):
        W = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        out = mc.apply_dirichlet((0.5, 0.3, 0.2), W, [0, 0, 0])
        self.assertAlmostEqual(out[0], 0.5)
        self.assertAlmostEqual(out[1], 0.3)
        self.assertAlmostEqual(out[2], 0.2)
        self.assertAlmostEqual(sum(out), 1.0)

    def test_apply_dict_input(self):
        W = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        out = mc.apply_dirichlet(
            {"p_home": 0.5, "p_draw": 0.3, "p_away": 0.2}, W, [0, 0, 0])
        self.assertAlmostEqual(out[0], 0.5)

    def test_fit_stays_at_identity_on_calibrated_triples(self):
        triples = [(0.5, 0.3, 0.2)] * 300
        outcomes = [0] * 150 + [1] * 90 + [2] * 60
        out = mc.fit_dirichlet(triples, outcomes, max_evals=100)
        self.assertAlmostEqual(out["improvement"], 0.0, places=9)
        for k in range(3):
            for j in range(3):
                self.assertAlmostEqual(out["W"][k][j],
                                       1.0 if k == j else 0.0)

    def test_fit_improves_miscalibrated_triples(self):
        triples = [(0.7, 0.2, 0.1)] * 300
        outcomes = [0] * 150 + [1] * 90 + [2] * 60
        out = mc.fit_dirichlet(triples, outcomes, max_evals=200)
        self.assertGreater(out["improvement"], 0.0)
        self.assertLess(out["log_loss_after"], out["log_loss_before"])


class TestPriorShiftNull(unittest.TestCase):
    """P5: the prior-shift NULL is a benchmark only. Shipping any
    prior-shift calibration is NOT approved — the functions must say so."""

    def test_apply_hand_values(self):
        self.assertAlmostEqual(mc.apply_prior_shift(0.7, 0.4, 0.5), 0.55)
        self.assertAlmostEqual(mc.apply_prior_shift(0.7, 0.4, 0.0), 0.7)
        self.assertAlmostEqual(mc.apply_prior_shift(0.7, 0.4, 1.0), 0.4)
        with self.assertRaises(ValueError):
            mc.apply_prior_shift(0.7, 0.4, 1.5)

    def test_fit_full_shift_when_base_rate_is_exact(self):
        probs = [0.7] * 400
        outcomes = [i % 2 for i in range(400)]
        out = mc.fit_prior_shift_strength(probs, outcomes, 0.5)
        self.assertAlmostEqual(out["strength"], 1.0)
        self.assertGreater(out["improvement"], 0.0)

    def test_fit_zero_shift_when_forecast_is_calibrated(self):
        probs = [0.6] * 400
        outcomes = [1] * 240 + [0] * 160
        out = mc.fit_prior_shift_strength(probs, outcomes, 0.6)
        self.assertAlmostEqual(out["strength"], 0.0)
        self.assertAlmostEqual(out["improvement"], 0.0, places=9)

    def test_labelled_benchmark_only_in_source(self):
        doc = " ".join(mc.apply_prior_shift.__doc__.split())
        self.assertIn("BENCHMARK ONLY", doc)
        self.assertIn("NOT approved", doc)
        # The "NULL BENCHMARK ONLY" label lives on the returned dict's
        # note, not the docstring.
        out = mc.fit_prior_shift_strength([0.6] * 10, [1] * 6 + [0] * 4, 0.6)
        self.assertIn("NULL BENCHMARK ONLY", out["note"])


class TestMutationTemperatureCanGoRed(unittest.TestCase):
    """A mutant that multiplies by T instead of dividing must be caught
    by the hand-computed temperature values."""

    @requires_fixture("live_files")
    def test_mutant_multiply_fails_hand_value(self):
        mutant = load_mutant([
            ("scaled = logit / temperature",
             "scaled = logit * temperature"),
        ], "model_core_mutant_temp", source_path=STAGED_MODEL_CORE)
        self.assertAlmostEqual(mc.apply_temperature(0.9, 2.0), 0.75, places=9)
        # Mutant: sigmoid(2 * 2.1972) = 0.987805, not 0.75.
        self.assertAlmostEqual(mutant.apply_temperature(0.9, 2.0),
                               0.987805, places=5)
        self.assertNotAlmostEqual(mutant.apply_temperature(0.9, 2.0),
                                  0.75, places=2)


class TestMutationPlattCanGoRed(unittest.TestCase):
    """A mutant that drops the Platt intercept must be caught: the
    intercept is the whole point of Platt over temperature."""

    @requires_fixture("live_files")
    def test_mutant_without_intercept_fails_hand_value(self):
        mutant = load_mutant([
            ("z = a * math.log(p / (1.0 - p)) + b",
             "z = a * math.log(p / (1.0 - p))"),
        ], "model_core_mutant_platt", source_path=STAGED_MODEL_CORE)
        self.assertAlmostEqual(mc.apply_platt(0.5, 1.0, 1.0), 0.7310585786,
                               places=9)
        # Mutant ignores b: sigmoid(0) = 0.5.
        self.assertAlmostEqual(mutant.apply_platt(0.5, 1.0, 1.0), 0.5)
        self.assertNotAlmostEqual(mutant.apply_platt(0.5, 1.0, 1.0),
                                  0.7310585786, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
