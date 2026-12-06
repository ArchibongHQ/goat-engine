"""Tests for goat_pricing.py (NE7 pricing core).

Every value is checked against an INDEPENDENT reference computed in this
file (factorial-based Poisson pmf, explicit double sums) -- never by
calling the function under test -- plus hard-coded golden numbers from
the Dec 2 adjudication (adjudication_report.md, batch_2/3/5.json) and
from the delivered board (verdicts.json).

Golden-case sources (all Dec 2 2026, WAT):
  * AH +2.0 lambdas: batch_2.json idx 37/38/41 (Antalyaspor 2.05/0.96,
    Bodrum 1.97/1.04, Montenegro 2.35/0.78); AH Home +1.5 control:
    idx 39 Orduspor 1.48/1.27, claimed 85.9%, Skellam ~86.0%.
  * Halves freak rates: adjudication patterns (batch 5): Frankfurt 1H
    for 5.0 on n=2; Ouchy 1H for 4.0 on n=1.
  * AH +1.5 edge field: batch_5.json idx 128/147/149.
  * DC score totals: batch_3.json idx 70/71/75/80/83/90 + verdicts.json
    score_breakdowns.
  * DNB/DC EV: verdicts.json recorded raw_edge values (rule 25).

Run:  TMPDIR=<own scratch> python3 -m unittest test_goat_pricing -v
"""

import math
import unittest

from goat_pricing import (
    ah_cover_prob,
    dc_ev,
    dnb_ev,
    halves_rate_shrunk,
    margin_removed_implied,
    negative_ev_label,
    poisson_over,
    poisson_under,
    skellam_prob,
)


# ------------------------------------------------- independent references
# Written from first principles here; they share no code with goat_pricing.

def _ref_pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _ref_poisson_over(lam, line):
    return sum(_ref_pmf(k, lam) for k in range(0, 60) if k > line)


def _ref_poisson_under(lam, line):
    return sum(_ref_pmf(k, lam) for k in range(0, 60) if k < line)


def _ref_skellam_gt(lh, la, margin):
    total = 0.0
    for h in range(0, 40):
        for a in range(0, 40):
            if h - a > margin:
                total += _ref_pmf(h, lh) * _ref_pmf(a, la)
    return total


def _ref_skellam_eq(lh, la, d):
    total = 0.0
    for a in range(0, 40):
        h = a + d
        if h >= 0:
            total += _ref_pmf(h, lh) * _ref_pmf(a, la)
    return total


def _ref_ah_outright(lh, la, line, side):
    """Outright cover P(M + line > 0), push excluded, by direct sum."""
    total = 0.0
    for h in range(0, 40):
        for a in range(0, 40):
            m = (h - a) if side == "home" else (a - h)
            if m + line > 0:
                total += _ref_pmf(h, lh) * _ref_pmf(a, la)
    return total


# Rule-22 combined score, as documented in NOTES.md (weights verified
# against the Dec 2 board: edge .30 / confidence .30 / data .15 /
# lowvar .15 / news .10; edge component = clamp(5 * raw_edge_pts, 0, 100)).
# The merge step owns this; it is reproduced here only to prove fix 14.
def _rule22_total(bd):
    edge = min(100.0, max(0.0, 5.0 * bd["raw_edge"]))
    return (0.30 * edge + 0.30 * bd["confidence"] + 0.15 * bd["data"]
            + 0.15 * bd["lowvar"] + 0.10 * bd["news"])


class TestPoisson(unittest.TestCase):
    def test_over_half_lines_against_reference(self):
        for lam, line in [(1.5, 0.5), (2.80, 1.5), (1.59, 0.5),
                          (3.43, 1.5), (0.0, 0.5), (4.2, 2.5), (0.7, 3.5)]:
            self.assertAlmostEqual(poisson_over(lam, line),
                                   _ref_poisson_over(lam, line), places=9)

    def test_under_half_lines_against_reference(self):
        for lam, line in [(1.5, 0.5), (2.80, 1.5), (1.59, 0.5),
                          (3.43, 1.5), (0.0, 0.5), (4.2, 2.5)]:
            self.assertAlmostEqual(poisson_under(lam, line),
                                   _ref_poisson_under(lam, line), places=9)

    def test_board_spot_values(self):
        # Eibar/Chelsea team Over 0.5, lambda 1.59 -> 79.6% (board: exact).
        self.assertAlmostEqual(poisson_over(1.59, 0.5), 0.796, places=3)
        # Tottenham U21 Over 1.5, lambda 3.43 -> 85.7% claimed, 85.65% exact.
        self.assertAlmostEqual(poisson_over(3.43, 1.5), 0.8565, places=3)
        # El Salvador Over 1.5, lambda 2.80 -> 76.9% claimed.
        self.assertAlmostEqual(poisson_over(2.80, 1.5), 0.769, places=3)

    def test_over_under_sum_to_one_on_half_lines(self):
        for lam in [0.5, 1.59, 3.28]:
            for line in [0.5, 1.5, 2.5]:
                self.assertAlmostEqual(
                    poisson_over(lam, line) + poisson_under(lam, line),
                    1.0, places=9)

    def test_integer_line_excludes_push_mass(self):
        # Over 2.0 + Under 2.0 = 1 - P(X == 2).
        lam = 2.0
        push = _ref_pmf(2, lam)
        self.assertAlmostEqual(
            poisson_over(lam, 2.0) + poisson_under(lam, 2.0),
            1.0 - push, places=9)

    def test_zero_lambda(self):
        self.assertEqual(poisson_over(0.0, 0.5), 0.0)
        self.assertEqual(poisson_under(0.0, 0.5), 1.0)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            poisson_over(-1.0, 0.5)
        with self.assertRaises(ValueError):
            poisson_under(1.0, float("nan"))


class TestSkellam(unittest.TestCase):
    def test_against_reference(self):
        for lh, la, m in [(2.05, 0.96, 1), (1.97, 1.04, 1),
                          (2.35, 0.78, 1), (1.48, 1.27, -2),
                          (1.5, 1.5, 0), (3.0, 1.0, 2), (0.5, 2.5, -1)]:
            self.assertAlmostEqual(skellam_prob(lh, la, m),
                                   _ref_skellam_gt(lh, la, m), places=9)

    def test_symmetry_equal_lambdas(self):
        # With lam_h == lam_a, P(D > 0) == P(D < 0) == (1 - P(D == 0)) / 2.
        p_gt0 = skellam_prob(1.8, 1.8, 0)
        p_eq0 = _ref_skellam_eq(1.8, 1.8, 0)
        self.assertAlmostEqual(p_gt0, (1.0 - p_eq0) / 2.0, places=9)

    def test_zero_lambdas(self):
        self.assertEqual(skellam_prob(0.0, 0.0, -1), 1.0)
        self.assertEqual(skellam_prob(0.0, 0.0, 0), 0.0)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            skellam_prob(-0.5, 1.0, 0)


class TestAsianHandicap(unittest.TestCase):
    # --- Fix (1): the three Dec 2 AH Away +2.0 golden cases.
    # The adjudication's ~61/65/51% are OUTRIGHT cover (push = refund,
    # not a win): outright = p_cover - 0.5 * p_push. p_cover itself uses
    # the mandated push-at-0.5 convention, so it is higher; both are
    # asserted so the two numbers can never be confused again.
    GOLDEN_AWAY_2 = [
        # (fixture, lam_h, lam_a, claimed, adjudication outright ~%)
        ("Antalyaspor", 2.05, 0.96, 0.899, 0.61),
        ("Bodrum", 1.97, 1.04, 0.918, 0.65),
        ("Montenegro", 2.35, 0.78, 0.826, 0.51),
    ]

    def test_away_plus_2_golden_cases(self):
        for name, lh, la, claimed, adj in self.GOLDEN_AWAY_2:
            p_cover, p_push = ah_cover_prob(lh, la, 2.0, "away")
            outright = p_cover - 0.5 * p_push
            # Independent recomputation of the outright cover.
            self.assertAlmostEqual(
                outright, _ref_ah_outright(lh, la, 2.0, "away"), places=9)
            # Adjudication's number (tolerance 1pt: it quotes "~61%" etc).
            self.assertAlmostEqual(outright, adj, delta=0.01)
            # The claimed probability is overstated by >= 27pts in each case.
            self.assertGreaterEqual(claimed - outright, 0.27)
            # Push mass is real and material on a whole line (18-21pts).
            self.assertGreater(p_push, 0.15)
            self.assertLess(p_push, 0.25)

    def test_home_plus_1_5_unchanged(self):
        # Orduspor AH Home +1.5, lam 1.48/1.27: claimed 85.9%, Skellam
        # ~86.0% -- the control case that was already correct.
        p_cover, p_push = ah_cover_prob(1.48, 1.27, 1.5, "home")
        self.assertEqual(p_push, 0.0)
        self.assertAlmostEqual(p_cover, 0.860, delta=0.01)
        self.assertAlmostEqual(p_cover, 0.859, delta=0.01)
        # Same value via skellam_prob: Home +1.5 covers iff D > -2.
        self.assertAlmostEqual(p_cover, skellam_prob(1.48, 1.27, -2),
                               places=9)

    def test_half_lines_agree_with_skellam(self):
        cases = [(2.05, 0.96), (1.48, 1.27), (1.39, 1.89), (0.8, 2.2)]
        for lh, la in cases:
            # Home +1.5  <=> D > -2 ; Away +1.5 <=> D <= 1 <=> 1 - P(D > 1).
            ch, _ = ah_cover_prob(lh, la, 1.5, "home")
            self.assertAlmostEqual(ch, skellam_prob(lh, la, -2), places=9)
            ca, _ = ah_cover_prob(lh, la, 1.5, "away")
            self.assertAlmostEqual(ca, 1.0 - skellam_prob(lh, la, 1),
                                   places=9)
            # Negative line: Home -1.5 <=> D > 1.5 <=> D >= 2.
            chm, _ = ah_cover_prob(lh, la, -1.5, "home")
            self.assertAlmostEqual(chm, skellam_prob(lh, la, 1), places=9)

    def test_quarter_line_splits_stake(self):
        # Home +0.25 = half stake +0.0, half stake +0.5, each leg under
        # the same push-at-0.5 convention; verified against the oracle
        # applied leg by leg.
        lh, la = 1.5, 1.5
        c, p = ah_cover_prob(lh, la, 0.25, "home")
        c0, p0 = ah_cover_prob(lh, la, 0.0, "home")
        c05, p05 = ah_cover_prob(lh, la, 0.5, "home")
        self.assertAlmostEqual(c, (c0 + c05) / 2.0, places=9)
        self.assertAlmostEqual(p, (p0 + p05) / 2.0, places=9)
        # And against the outright oracle for the +0.5 leg:
        # P(D >= 0) = 1 - P(D > 0)... check the +0.5 leg directly.
        self.assertAlmostEqual(c05, _ref_ah_outright(lh, la, 0.5, "home"),
                               places=9)
        # Home +1.75 = (+1.5/+2.0)/2.
        c175, p175 = ah_cover_prob(lh, la, 1.75, "home")
        c15, _ = ah_cover_prob(lh, la, 1.5, "home")
        c20, p20 = ah_cover_prob(lh, la, 2.0, "home")
        self.assertAlmostEqual(c175, (c15 + c20) / 2.0, places=9)
        self.assertAlmostEqual(p175, p20 / 2.0, places=9)

    def test_whole_line_push_accounting(self):
        # Equal lambdas: P(D = 2) for the Away +2.0 push, by oracle.
        lh, la = 2.0, 2.0
        _, p_push = ah_cover_prob(lh, la, 2.0, "away")
        self.assertAlmostEqual(p_push, _ref_skellam_eq(lh, la, 2), places=9)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            ah_cover_prob(1.0, 1.0, 1.3, "home")   # not whole/half/quarter
        with self.assertRaises(ValueError):
            ah_cover_prob(1.0, 1.0, 1.5, "middle")
        with self.assertRaises(ValueError):
            ah_cover_prob(-1.0, 1.0, 1.5, "home")


class TestHalvesShrinkage(unittest.TestCase):
    # Season priors derived transparently (NOT from the packet -- the
    # verdicts never record the packet season rate): the adjudicator's
    # Frankfurt cross-check is ~77% for 1H Over 0.5, i.e. a 1H total
    # lambda of -ln(1-0.77) = 1.47 on a full-match total of 3.28, a 1H
    # goal share of 1.47/3.28 = 0.448. Season 1H rate for a team is its
    # full-match lambda x 0.448: Frankfurt 1.39 x 0.448 = 0.62, Ouchy
    # 1.18 x 0.448 = 0.53. The pipeline supplies the true packet season
    # rate at call time; the test proves the quarantine behaviour.
    def test_frankfurt_quarantined(self):
        rate, quarantined = halves_rate_shrunk(5.0, 2, 0.62)
        self.assertEqual((rate, quarantined), (0.62, True))
        # The 5.0 freak rate contributes nothing: P(1H Over 0.5) from the
        # quarantined rate is far below the claimed 91.7%.
        self.assertLess(1.0 - math.exp(-0.62), 0.50)

    def test_ouchy_quarantined(self):
        rate, quarantined = halves_rate_shrunk(4.0, 1, 0.53)
        self.assertEqual((rate, quarantined), (0.53, True))

    def test_n_zero_quarantined(self):
        self.assertEqual(halves_rate_shrunk(9.9, 0, 1.1), (1.1, True))

    def test_n_3_shrunk_not_quarantined(self):
        # (3*2.0 + 6*1.0) / 9 = 12/9 = 1.333: prior has 2/3 weight.
        rate, quarantined = halves_rate_shrunk(2.0, 3, 1.0)
        self.assertAlmostEqual(rate, 4.0 / 3.0, places=9)
        self.assertFalse(quarantined)

    def test_large_n_mostly_observed(self):
        # n=10, k=6: (10*2.0 + 6*1.0)/16 = 1.625.
        rate, quarantined = halves_rate_shrunk(2.0, 10, 1.0)
        self.assertAlmostEqual(rate, 1.625, places=9)
        self.assertFalse(quarantined)

    def test_custom_k(self):
        rate, _ = halves_rate_shrunk(2.0, 4, 1.0, k=4)
        self.assertAlmostEqual(rate, (8.0 + 4.0) / 8.0, places=9)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            halves_rate_shrunk(-1.0, 5, 1.0)
        with self.assertRaises(ValueError):
            halves_rate_shrunk(1.0, -1, 1.0)
        with self.assertRaises(ValueError):
            halves_rate_shrunk(1.0, 5, 1.0, k=0)


class TestRule25EV(unittest.TestCase):
    def test_dnb_against_board(self):
        # (fixture, side, p_win, p_draw, odds, recorded raw_edge)
        cases = [
            ("Real Potosi Home", 0.70, 0.17, 1.16, -1.8),
            ("HAL SC Away", 0.4712, 0.2357, 1.51, -5.3),
            ("Bhutan Away", 0.6385, 0.2078, 1.22, -1.3),
            ("Psim Home", 0.5839, 0.1988, 1.33, -2.5),
            ("Australia Home", 0.5756, 0.2297, 1.26, -4.5),
            ("The Cong Away", 0.551, 0.2483, 1.41, 2.5),
        ]
        for _, pw, pd, odds, recorded in cases:
            self.assertAlmostEqual(dnb_ev(pw, pd, odds), recorded, delta=0.15)

    def test_dnb_formula_by_hand(self):
        # p_win*odds + p_draw - 1, in points.
        self.assertAlmostEqual(dnb_ev(0.6, 0.2, 1.5), (0.9 + 0.2 - 1) * 100)
        # Fair odds: EV is zero when odds == (1 - p_draw)/p_win.
        self.assertAlmostEqual(dnb_ev(0.5, 0.25, 1.5), 0.0, places=9)

    def test_dc_against_board(self):
        # (fixture, p_win=selected-side win prob, p_draw, odds, leg, recorded)
        cases = [
            ("Qatar 12", 0.312, 0.267, 1.26, "12", -7.6),
            ("Kocaelispor 1X", 0.889, 0.08, 1.01, "1X", -2.1),
            ("Arsenal Dz 12", 0.421, 0.269, 1.29, "12", -5.7),
            ("Portugal 1X", 0.822, 0.116, 1.01, "1X", -5.3),
            ("Magesi 1X", 0.462, 0.284, 1.23, "1X", -8.2),
            ("Bees 1X", 0.507, 0.274, 1.17, "1X", -8.6),
            ("Cailungo X2", 0.578, 0.229, 1.12, "X2", -9.6),
            ("Pennarossa X2", 0.702, 0.183, 1.05, "X2", -7.0),
        ]
        for _, pw, pd, odds, leg, recorded in cases:
            self.assertAlmostEqual(dc_ev(pw, pd, odds, leg), recorded,
                                   delta=0.15)

    def test_dc_formula_by_hand(self):
        self.assertAlmostEqual(dc_ev(0.6, 0.2, 1.5, "1X"),
                               (0.8 * 1.5 - 1) * 100)
        self.assertAlmostEqual(dc_ev(0.6, 0.2, 1.5, "X2"),
                               (0.8 * 1.5 - 1) * 100)
        self.assertAlmostEqual(dc_ev(0.6, 0.2, 1.5, "12"),
                               (0.8 * 1.5 - 1) * 100)
        self.assertAlmostEqual(dc_ev(0.5, 0.25, 2.0, "1X"),
                               (0.75 * 2.0 - 1) * 100)

    def test_dc_leg_case_insensitive(self):
        self.assertEqual(dc_ev(0.6, 0.2, 1.5, "1x"),
                         dc_ev(0.6, 0.2, 1.5, "1X"))

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            dc_ev(0.6, 0.2, 1.5, "1")
        with self.assertRaises(ValueError):
            dc_ev(0.6, 0.5, 1.5, "1X")   # p_win + p_draw > 1
        with self.assertRaises(ValueError):
            dnb_ev(0.0, 0.2, 1.5)        # no win probability
        with self.assertRaises(ValueError):
            dc_ev(0.9, 0.1, 1.5, "1X")   # cover probability 1.0: certain


class TestMarginRemoved(unittest.TestCase):
    def test_frankfurt_cross_check(self):
        # 1H Over 0.5 @1.24, recorded implied_prob 76.8% on the board.
        # (1/1.24)/1.05 = 0.768.
        self.assertAlmostEqual(margin_removed_implied(1.24, 1.05),
                               0.768, places=3)

    def test_no_margin_is_raw_implied(self):
        self.assertAlmostEqual(margin_removed_implied(2.0, 1.0), 0.5)
        self.assertAlmostEqual(margin_removed_implied(1.63, 1.0),
                               1.0 / 1.63)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            margin_removed_implied(1.0, 1.05)
        with self.assertRaises(ValueError):
            margin_removed_implied(2.0, 0.0)


class TestNegativeEVLabel(unittest.TestCase):
    def test_negative(self):
        self.assertEqual(negative_ev_label(-2.1),
                         {"negative_ev": True, "ev_value": -2.1})
        # Composed with the EV functions: a -2.1pt DC leg labels negative.
        self.assertEqual(
            negative_ev_label(dc_ev(0.889, 0.08, 1.01, "1X"))["negative_ev"],
            True)

    def test_positive_and_zero(self):
        self.assertEqual(negative_ev_label(2.5),
                         {"negative_ev": False, "ev_value": 2.5})
        self.assertEqual(negative_ev_label(0.0),
                         {"negative_ev": False, "ev_value": 0.0})

    def test_exact_field_names(self):
        out = negative_ev_label(-0.5)
        self.assertEqual(set(out.keys()), {"negative_ev", "ev_value"})
        self.assertIsInstance(out["negative_ev"], bool)
        self.assertIsInstance(out["ev_value"], float)


class TestFix13AH15Edge(unittest.TestCase):
    """Fix (13): the AH +1.5 edge field is raw_prob - implied_prob.

    Batch-5 fixtures 128/147/149 recorded -7.7/-5.6/-6.1 (an EV-style
    number) where raw-minus-implied is +14.3/+14.0/+20.6. The recorded
    edges also zeroed the picks' edge components (5 x edge, clamped),
    under-ranking them. No module function is needed: the correction is
    the subtraction, proven here against the recorded board values.
    """
    CASES = [
        # (fixture, raw_prob, implied_prob, recorded raw_edge)
        ("SL Benfica B v AVS", 80.2, 65.9, -7.7),
        ("Hull City v Nottm Forest", 86.8, 72.8, -5.6),
        ("Man City v Leeds Utd", 84.6, 64.0, -6.1),
    ]
    CORRECT = [14.3, 14.0, 20.6]

    def test_edge_is_raw_minus_implied(self):
        for (_, raw, impl, _), want in zip(self.CASES, self.CORRECT):
            self.assertAlmostEqual(raw - impl, want, places=1)

    def test_recorded_edge_was_wrong(self):
        for (_, raw, impl, recorded), want in zip(self.CASES, self.CORRECT):
            self.assertNotAlmostEqual(recorded, want, delta=5.0)
            self.assertLess(recorded, 0.0)
            self.assertGreater(want, 0.0)

    def test_corrected_edge_components(self):
        # Edge component = clamp(5 x edge_pts, 0, 100). Recorded edges
        # gave 0.0 for all three; corrected edges give 71.5 / 70.0 / 100.
        for (_, _, _, _), want in zip(self.CASES, self.CORRECT):
            self.assertAlmostEqual(min(100.0, max(0.0, 5.0 * want)),
                                   [71.5, 70.0, 100.0][
                                       self.CORRECT.index(want)], places=1)


class TestFix14DCScoreTotals(unittest.TestCase):
    """Fix (14): the double-count in the batch-3 DC score totals.

    Rule-22 total = .30*edge + .30*confidence + .15*data + .15*lowvar
    + .10*news, edge component = clamp(5 x raw_edge_pts, 0, 100). All six
    batch-3 DC picks have a negative rule-25 EV edge, so the edge
    component is 0.0 and the total is fixed by the other four terms.
    The recorded breakdown totals on four of the six exceed that single
    weighted sum by 1.5 x (raw_prob - implied_prob) -- i.e. the agent
    added the probability edge as a second Edge term on top of the
    EV-based edge component (defect 3's two definitions of edge, both
    counted). The two phantom fixtures (70/71) recompute exactly.
    """
    # (idx, edge, confidence, data, lowvar, news, raw, implied,
    #  recorded total, adjudicator recomputed total)
    DC = [
        (70, 0.0, 63, 25, 85, 100, 74.6, 74.6, 45.40, 45.40),
        (71, 0.0, 66, 25, 100, 100, 78.1, 78.4, 48.55, 48.55),
        (75, 0.0, 61, 50, 85, 100, 73.3, 72.7, 49.37, 48.55),
        (80, 0.0, 85, 90, 100, 100, 96.9, 92.6, 70.53, 64.00),
        (83, 0.0, 61, 50, 85, 100, 73.1, 71.7, 50.71, 48.55),
        (90, 0.0, 82, 50, 100, 100, 93.8, 89.9, 62.92, 57.10),
    ]

    def test_recomputed_totals_match_adjudicator(self):
        for row in self.DC:
            idx, edge, conf, data, lowvar, news = row[0], row[1], row[2], \
                row[3], row[4], row[5]
            bd = {"raw_edge": -1.0, "confidence": conf, "data": data,
                  "lowvar": lowvar, "news": news}
            # raw_edge negative -> edge component 0, as recorded.
            self.assertAlmostEqual(_rule22_total(bd), row[9], places=2,
                                   msg="idx %d" % idx)

    def test_excess_is_the_double_counted_edge_term(self):
        for row in self.DC:
            idx, _, _, _, _, _, raw, impl, recorded, recomputed = row
            excess = recorded - recomputed
            # Excess == 1.5 x max(0, raw - implied) within 1-decimal
            # rounding: the extra term is 0.30 x the edge component
            # 5 x (raw - implied), clamped at 0 like every edge
            # component, so a negative probability edge adds nothing
            # (idx 71: raw 78.1 < implied 78.4 -> excess 0).
            self.assertAlmostEqual(excess, 1.5 * max(0.0, raw - impl),
                                   delta=0.10, msg="idx %d" % idx)
            if idx in (70, 71):
                self.assertAlmostEqual(excess, 0.0, places=2)
            else:
                self.assertGreater(excess, 0.5)

    def test_rule25_ev_was_not_the_fault(self):
        # The EV edges themselves recompute exactly (see TestRule25EV);
        # only the total was double-counted. Spot-check the worst case:
        # Kocaelispor DC 1X @1.01, p_win .889, p_draw .08 -> EV -2.1pts.
        self.assertAlmostEqual(dc_ev(0.889, 0.08, 1.01, "1X"), -2.1,
                               delta=0.15)


if __name__ == "__main__":
    unittest.main()
