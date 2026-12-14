"""P1-1/P1-2 shadow golden tests: one-space identities, quarter-line
splits, partial pooling, NB vs Poisson held-out sanity, kill switches,
record-only contract. No live pick is touched by either module."""
import json
import math
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import dixon_coles_shadow as dc  # noqa: E402
import nb_corners_shadow as nb  # noqa: E402

LAMBDAS = [(1.4, 1.1), (2.2, 0.7), (0.8, 0.9), (3.0, 2.0), (1.0, 1.0)]


class TestDixonColesGolden(unittest.TestCase):
    def test_matrix_sums_to_1_and_rho_direction(self):
        for lh, la in LAMBDAS:
            m = dc.scoreline_matrix(lh, la, rho=-0.10)
            self.assertAlmostEqual(sum(m.values()), 1.0, places=10)
            self.assertTrue(all(p >= 0 for p in m.values()))
        # Negative rho lifts low draws vs independence.
        m_dc = dc.scoreline_matrix(1.3, 1.1, rho=-0.10)
        m_in = dc.scoreline_matrix(1.3, 1.1, rho=0.0)
        self.assertGreater(m_dc[(0, 0)] + m_dc[(1, 1)],
                           m_in[(0, 0)] + m_in[(1, 1)])

    def test_dc_equals_sum_of_1x2_parts(self):
        for lh, la in LAMBDAS:
            d = dc.derive_all(lh, la)
            x = d["1x2"]
            self.assertAlmostEqual(
                d["double_chance"]["1X"][0],
                x["home"][0] + x["draw"][0], places=12)
            self.assertAlmostEqual(
                d["double_chance"]["X2"][0],
                x["draw"][0] + x["away"][0], places=12)
            self.assertAlmostEqual(
                d["double_chance"]["12"][0],
                x["home"][0] + x["away"][0], places=12)
            self.assertAlmostEqual(
                x["home"][0] + x["draw"][0] + x["away"][0], 1.0, places=12)

    def test_dnb_push_equals_draw_prob(self):
        for lh, la in LAMBDAS:
            d = dc.derive_all(lh, la)
            for side in ("home", "away"):
                win, push, lose = d["dnb"][side]
                self.assertAlmostEqual(push, d["1x2"]["draw"][0], places=12)
                self.assertAlmostEqual(win + push + lose, 1.0, places=12)
            self.assertAlmostEqual(d["dnb"]["home"][0],
                                   d["1x2"]["home"][0], places=12)
            self.assertAlmostEqual(d["dnb"]["away"][0],
                                   d["1x2"]["away"][0], places=12)

    def test_quarter_line_is_mean_of_adjacent(self):
        # AH -0.25 = half AH 0.0 + half AH -0.5, every fraction.
        d = dc.derive_all(1.6, 1.0, ah_lines=(-0.5, -0.25, 0.0, 0.25, 0.5),
                          total_lines=(2.25, 2.5, 2.75, 3.0))
        ah = d["asian_handicap"]["home"]
        for i in range(3):
            self.assertAlmostEqual(
                ah["-0.25"][i], (ah["-0.5"][i] + ah["0.0"][i]) / 2,
                places=12)
            self.assertAlmostEqual(
                ah["0.25"][i], (ah["0.0"][i] + ah["0.5"][i]) / 2,
                places=12)
        tot = d["totals"]
        for i in range(3):
            self.assertAlmostEqual(
                tot["2.25"]["over"][i],
                (tot["2.5"]["over"][i] + dc.derive_all(
                    1.6, 1.0, total_lines=(2.0,))["totals"]["2.0"]
                 ["over"][i]) / 2, places=12)
        # AH 0.0 is DNB; AH -0.5 home win is 1X2 home.
        for i in range(3):
            self.assertAlmostEqual(ah["0.0"][i], d["dnb"]["home"][i], places=12)
        self.assertAlmostEqual(ah["-0.5"][0], d["1x2"]["home"][0],
                               places=12)
        self.assertAlmostEqual(ah["-0.5"][1], 0.0, places=12)

    def test_all_families_sum_to_1_and_btts_complements(self):
        d = dc.derive_all(1.8, 1.2, total_lines=(1.5, 2.0, 2.5, 3.25),
                          team_lines=(0.5, 1.0, 1.5),
                          ah_lines=(-1.25, -0.75, 0.75, 1.0))
        triples = [d["btts"]["yes"], d["btts"]["no"]]
        for book in d["totals"].values():
            triples += [book["over"], book["under"]]
        for side in d["team_totals"].values():
            for book in side.values():
                triples += [book["over"], book["under"]]
        for side in d["asian_handicap"].values():
            triples += list(side.values())
        for t in triples:
            self.assertAlmostEqual(sum(t), 1.0, places=10)
        self.assertAlmostEqual(d["btts"]["yes"][0] + d["btts"]["no"][0],
                               1.0, places=12)
        # Whole total line carries push; half line does not.
        self.assertGreater(d["totals"]["2.0"]["over"][1], 0.0)
        self.assertEqual(d["totals"]["2.5"]["over"][1], 0.0)

    def test_invalid_inputs_fail_loudly(self):
        with self.assertRaises(ValueError):
            dc.scoreline_matrix(0, 1.0)
        with self.assertRaises(ValueError):
            dc.scoreline_matrix(3.5, 3.5, rho=0.2)  # tau(0,0) <= 0

    def test_record_only_and_kill_switch(self):
        rec = dc.shadow_record({"event_id": 1, "lam_home": 1.4,
                                "lam_away": 1.1})
        self.assertFalse(rec["decides"])
        self.assertFalse(rec["selectable"])
        self.assertIsNone(dc.shadow_record({"event_id": 2}))
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, dc.LOG_NAME)
            os.environ["GOAT_DIXON_COLES_SHADOW"] = "0"
            try:
                self.assertEqual(dc.write_shadow_log(
                    [{"lam_home": 1.4, "lam_away": 1.1}], out), 0)
                self.assertFalse(os.path.exists(out))
            finally:
                del os.environ["GOAT_DIXON_COLES_SHADOW"]
            self.assertEqual(dc.write_shadow_log(
                [{"lam_home": 1.4, "lam_away": 1.1}], out), 1)
            lines = open(out).read().strip().split("\n")
            self.assertEqual(json.loads(lines[0])["prereg_hash"],
                             dc.PREREG_HASH)


class TestNbCornersGolden(unittest.TestCase):
    def test_partial_pooling_shrinks_to_prior(self):
        self.assertEqual(nb.pooled_vr([])["vr_pooled"], nb.PRIOR_VR)
        wild = [4, 16] * 3  # raw VR ~4.3, tiny n
        row = nb.pooled_vr(wild)
        self.assertGreater(row["vr_raw"], 4.0)
        self.assertLess(row["vr_pooled"], 1.9)  # pooled toward prior
        many = [4, 16] * 200
        self.assertGreater(nb.pooled_vr(many)["vr_pooled"],
                           nb.pooled_vr(wild)["vr_pooled"])
        fit = nb.fit_dispersion({"A": [8, 10, 12, 9, 11] * 10,
                                 "B": [9, 10]})
        self.assertIn("_global", fit)
        self.assertEqual(nb.vr_for_league(fit, "unknown"),
                         fit["_global"]["vr_pooled"])

    def test_one_space_all_lines_sum_and_total_coherence(self):
        markets = {
            "Corners - Over/Under": {"Over 9.5": 1.9, "Under 9.5": 1.9,
                                     "Over 10": 2.2, "Under 10": 1.65},
            "Home Team Total Corners": {"Over 4.5": 1.8, "Under 4.5": 2.0},
            "Away Team Total Corners": {"Over 3.5": 1.85,
                                        "Under 3.5": 1.95},
        }
        rows = nb.price_space(5.4, 4.6, 1.19, markets)
        self.assertEqual(len(rows), 8)  # every offered line, both sides
        by = {(r["scope"], r["line"], r["direction"]): r for r in rows}
        for scope, line in (("total", 9.5), ("total", 10.0),
                            ("home", 4.5), ("away", 3.5)):
            over = by[(scope, line, "Over")]
            under = by[(scope, line, "Under")]
            self.assertAlmostEqual(over["p"] + over["p_push"] + under["p"],
                                   1.0, places=10)
            self.assertFalse(over["decides"] or over["selectable"])
            self.assertTrue(under["under_direction"])
            self.assertFalse(under["selectable"])  # never ship Under
        self.assertGreater(by[("total", 10.0, "Over")]["p_push"], 0.0)
        self.assertEqual(by[("total", 9.5, "Over")]["p_push"], 0.0)
        # Total mu is exactly home+away in the same space.
        self.assertAlmostEqual(by[("total", 9.5, "Over")]["mu"], 10.0)

    def test_nb_wider_than_poisson_and_collapses_at_vr1(self):
        # Overdispersion: more mass in both tails than Poisson.
        p_nb, _, _ = nb.line_probs(10.0, 1.35, 12.5)
        p_po, _, _ = nb.line_probs(10.0, 1.0, 12.5)
        self.assertGreater(p_nb, p_po)
        _, _, u_nb = nb.line_probs(10.0, 1.35, 7.5)
        _, _, u_po = nb.line_probs(10.0, 1.0, 7.5)
        self.assertGreater(u_nb, u_po)
        self.assertAlmostEqual(sum(nb.nb_pmf_list(10.0, 1.19)), 1.0,
                               places=9)

    def test_nb_beats_poisson_on_overdispersed_heldout(self):
        # Synthetic held-out sanity (real corners history DB is empty;
        # evaluator is the same one the promotion bar consumes).
        # Counts drawn NB(mu=10, VR=1.35) via gamma-Poisson mixture,
        # fixed seed; VR fitted on train half only.
        rng = random.Random(20261214)
        mu, vr = 10.0, 1.35
        r = mu / (vr - 1.0)
        counts = []
        for _ in range(4000):
            lam = rng.gammavariate(r, mu / r)
            # Knuth Poisson, lam ~ 10.
            limit, k, p = math.exp(-lam), 0, 1.0
            while True:
                p *= rng.random()
                if p <= limit:
                    break
                k += 1
            counts.append(k)
        fit = nb.pooled_vr(counts[:2000])
        self.assertGreater(fit["vr_pooled"], 1.1)
        rows = []
        for c in counts[2000:]:
            for line in (8.5, 9.5, 10.5, 11.5):
                rows.append({
                    "p": nb.line_probs(mu, fit["vr_pooled"], line)[0],
                    "p_poisson": nb.line_probs(mu, 1.0, line)[0],
                    "outcome": 1 if c > line else 0})
        ev = nb.evaluate(rows)
        self.assertEqual(ev["n"], 8000)
        self.assertLess(ev["logloss_diff"], 0.0)
        self.assertLess(ev["brier_diff"], 0.0)

    def test_record_only_and_kill_switch(self):
        rec = nb.shadow_record({"event_id": 1, "league": "X",
                                "mu_home": 5.0, "mu_away": 4.5,
                                "markets": {}})
        self.assertFalse(rec["decides"])
        self.assertEqual(rec["vr"], nb.PRIOR_VR)
        self.assertIsNone(nb.shadow_record({"event_id": 2}))
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, nb.LOG_NAME)
            os.environ["GOAT_NB_CORNERS_SHADOW"] = "off"
            try:
                self.assertEqual(nb.write_shadow_log(
                    [{"mu_home": 5.0, "mu_away": 4.5}], out), 0)
                self.assertFalse(os.path.exists(out))
            finally:
                del os.environ["GOAT_NB_CORNERS_SHADOW"]
            self.assertEqual(nb.write_shadow_log(
                [{"mu_home": 5.0, "mu_away": 4.5}], out), 1)


if __name__ == "__main__":
    unittest.main()
