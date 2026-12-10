#!/usr/bin/env python3
"""F3 verifier completion tests (8 Dec 2026, Phase A).

Covers the three approved F3 verifier items:

* Or-Clean-Sheet recompute arm (new): the exact-grid union is judged
  for Yes/No on all three sides; NO_BASIS is kept only when no
  lambdas are cited. Expected values are computed by an INDEPENDENT
  0-20 Poisson grid written in this file -- never the verifier's own
  helpers -- so the test checks the math, not the spelling.
* Planted DNB reason-text defect (the batch 1-4 defect, replayed):
  audit_priced_lines flags a wrong DNB P under both wrong bases
  (bare win prob / not-lose); the correct push-adjusted P passes;
  audit_board_priced_lines surfaces it board-wide (the wired run
  path, goal_verifier.py run_goal_verifier).
* Selected-leg coverage: synthetic 1X2 / DNB / handicap-3way picks
  audit through audit_pick WITH a recompute (no NO_BASIS for lack of
  one). The 3 Dec board carries none of these families as picks, so
  the arms are proven synthetically here; the board-level proof lives
  in the staging probe (audit_probe_f3.py).

Run from the pipeline files dir:
  python3 -m unittest tests.test_f3_verifier_completion -v
"""

import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

from engine import goal_verifier_evidence as ge  # noqa: E402
from engine.goal_verifier_evidence import (  # noqa: E402
    audit_board_priced_lines,
    audit_pick,
    audit_priced_lines,
    recompute_result_and_totals,
)

LH, LA = 1.50, 1.20  # fixed lambdas for every synthetic verdict


# ------------------------------------------------------- independent grid
# Own 0-20 Poisson grid (first principles, not the verifier's helpers).

def _pmf(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _skellam(lh, la):
    ph = pd = pa = 0.0
    for h in range(21):
        for a in range(21):
            p = _pmf(lh, h) * _pmf(la, a)
            if h > a:
                ph += p
            elif h == a:
                pd += p
            else:
                pa += p
    return ph, pd, pa


def _p_clean_sheet(lh, la):
    return sum(_pmf(lh, h) * _pmf(la, a)
               for h in range(21) for a in range(21)
               if h == 0 or a == 0)


def _p_cs_joint(lh, la, side):
    tot = 0.0
    for h in range(21):
        for a in range(21):
            if h == 0 or a == 0:
                if h > a:
                    s = "home"
                elif h < a:
                    s = "away"
                else:
                    s = "draw"
                if s == side:
                    tot += _pmf(lh, h) * _pmf(la, a)
    return tot


def _p_hcap3way(lh, la, shift, side):
    tot = {"home": 0.0, "draw": 0.0, "away": 0.0}
    for h in range(21):
        for a in range(21):
            d = h - a + shift
            key = "home" if d > 0 else ("draw" if d == 0 else "away")
            tot[key] += _pmf(lh, h) * _pmf(la, a)
    return tot[side] * 100.0


def _or_cs_union(lh, la, side):
    ph, pd, pa = _skellam(lh, la)
    p_side = {"home": ph, "draw": pd, "away": pa}[side]
    return (p_side + _p_clean_sheet(lh, la)
            - _p_cs_joint(lh, la, side)) * 100.0


def _base_verdict(market, outcome, raw_prob, odds=1.50):
    """A synthetic verdict whose cited lambdas are (LH, LA).

    The totals reason cites lambda_total = LH+LA and the 1x2 reason
    cites the Skellam triple from the same lambdas, so
    resolve_lambdas inverts back to ~(LH, LA) instead of falling
    back to the rationale pair.
    """
    ph, pd, pa = _skellam(LH, LA)
    # Self-consistent arithmetic fields, so _check_arithmetic does not
    # flag the fixture itself: implied is the margin-removed implied
    # for the odds (overround 1.08, inside the 1.00-1.15 band and not
    # equal to raw 1/odds); edges are raw - implied; confidence is
    # the verifier's own no-thin formula value for (raw, implied).
    implied = round(100.0 / odds / 1.08, 1)
    _with_thin, without_thin = ge._confidence_recompute(
        raw_prob, implied, False, False)
    return {
        "eventId": "sr:match:99999997", "home": "Alpha", "away": "Beta",
        "market": market, "market_family": None, "outcome": outcome,
        "specifier": "", "odds": odds, "raw_prob": raw_prob,
        "implied_prob": implied,
        "confidence": round(without_thin, 1),
        "raw_edge": round(raw_prob - implied, 1),
        "value_edge": round(raw_prob - implied, 1),
        "p_win": round(ph, 3), "p_draw": round(pd, 3),
        "rationale": "Model lambda H %.2f / A %.2f (total %.2f)."
                     % (LH, LA, LH + LA),
        "evaluated_families": {
            "1x2": {"reason": (
                "Priced: 1X2 Home @1.60 P %.1f%% imp 58.0%%; "
                "1X2 Draw @3.80 P %.1f%% imp 24.0%%; "
                "1X2 Away @4.50 P %.1f%% imp 18.0%%."
                % (ph * 100, pd * 100, pa * 100))},
            "totals": {"reason": (
                "Poisson lambda_total %.2f (book-implied %.2f where "
                "available, league mean 2.60). Over 1.5 @1.40 P 70.0%% "
                "imp 65.0%%." % (LH + LA, LH + LA))},
        },
        "score_breakdown": {"data": 25},
    }


ENRICHMENT = {"non_goal_rates": {"home": {}, "away": {}}}


class OrCleanSheetCase(unittest.TestCase):
    """The new Or-Clean-Sheet arm judges instead of NO_BASIS."""

    def _verdict(self, market, outcome):
        v = _base_verdict(market, outcome, 50.0)
        return v

    def test_home_yes_judged_on_exact_grid(self):
        v = self._verdict("Home Or Any Clean Sheet", "Yes")
        prob, basis, flags = recompute_result_and_totals(v, LH, LA)
        self.assertEqual(flags, [])
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, _or_cs_union(LH, LA, "home"),
                               delta=0.5)
        self.assertIn("Any Clean Sheet", basis)

    def test_away_yes_judged_on_exact_grid(self):
        v = self._verdict("Away Or Any Clean Sheet", "Yes")
        prob, _basis, flags = recompute_result_and_totals(v, LH, LA)
        self.assertEqual(flags, [])
        self.assertAlmostEqual(prob, _or_cs_union(LH, LA, "away"),
                               delta=0.5)

    def test_draw_yes_judged_on_exact_grid(self):
        # Draw AND a clean sheet is only 0-0; the grid handles it.
        v = self._verdict("Draw Or Any Clean Sheet", "Yes")
        prob, _basis, flags = recompute_result_and_totals(v, LH, LA)
        self.assertEqual(flags, [])
        self.assertAlmostEqual(prob, _or_cs_union(LH, LA, "draw"),
                               delta=0.5)

    def test_no_is_complement_of_yes(self):
        v_yes = self._verdict("Home Or Any Clean Sheet", "Yes")
        v_no = self._verdict("Home Or Any Clean Sheet", "No")
        p_yes, _, _ = recompute_result_and_totals(v_yes, LH, LA)
        p_no, _, flags = recompute_result_and_totals(v_no, LH, LA)
        self.assertEqual(flags, [])
        self.assertAlmostEqual(p_yes + p_no, 100.0, delta=0.5)

    def test_no_basis_kept_without_lambdas(self):
        v = self._verdict("Home Or Any Clean Sheet", "Yes")
        prob, _basis, flags = recompute_result_and_totals(v, None, None)
        self.assertIsNone(prob)
        self.assertIn("NO_BASIS", flags)

    def test_audit_pick_judges_or_clean_sheet_pick(self):
        # End to end through audit_pick: a would-be Or-Clean-Sheet
        # pick is judged, not UNVERIFIABLE for lack of a recompute.
        expected = _or_cs_union(LH, LA, "home")
        v = _base_verdict("Home Or Any Clean Sheet", "Yes", expected)
        result = audit_pick(v, ENRICHMENT)
        self.assertNotIn("NO_BASIS", result["flags"])
        self.assertIsNotNone(result["recomputed_prob"])
        self.assertAlmostEqual(result["recomputed_prob"], expected,
                               delta=1.0)


class PlantedDnbCase(unittest.TestCase):
    """The batch 1-4 DNB text defect, replayed as a planted error."""

    def _verdict(self, dnb_home_claimed, dnb_away_claimed=None):
        # Blended triple H 60.0 / D 25.0 / A 15.0: push-adjusted DNB
        # Home is 60/(1-0.25) = 80.0%, DNB Away 15/75 = 20.0%.
        v = _base_verdict("1X2", "Home", 60.0)
        v["evaluated_families"]["1x2"] = {
            "reason": ("Priced: 1X2 Home @1.60 P 60.0% imp 58.0%; "
                       "1X2 Draw @3.80 P 25.0% imp 24.0%; "
                       "1X2 Away @4.50 P 15.0% imp 18.0%.")}
        away_txt = ("DNB Away @4.50 P %.1f%% imp 18.0%%"
                    % (dnb_away_claimed
                       if dnb_away_claimed is not None else 20.0))
        v["evaluated_families"]["draw_no_bet"] = {
            "reason": ("Priced: DNB Home @1.60 P %.1f%% imp 58.0%%; %s. "
                       "EV method (rule 25); in set only on a strong "
                       "favourite." % (dnb_home_claimed, away_txt))}
        return v

    def _dnb_lines(self, verdict):
        return [r for r in audit_priced_lines(verdict)
                if r["family"] == "draw_no_bet"]

    def test_win_prob_basis_flagged(self):
        # Claimed 60.0% is the bare win prob, not push-adjusted 80.0%.
        lines = self._dnb_lines(self._verdict(60.0))
        home = next(r for r in lines if r["label"] == "DNB Home")
        self.assertAlmostEqual(home["recomputed_pct"], 80.0, delta=0.5)
        self.assertAlmostEqual(home["delta_pts"], -20.0, delta=0.5)
        self.assertIn("PRICED_LINE_MISMATCH", home["flags"])
        self.assertIn("PRICED_DNB_IS_WIN_PROB", home["flags"])

    def test_not_lose_basis_flagged(self):
        # Claimed 85.0% is p_win + p_draw, the other pre-fix basis.
        lines = self._dnb_lines(self._verdict(85.0))
        home = next(r for r in lines if r["label"] == "DNB Home")
        self.assertAlmostEqual(home["recomputed_pct"], 80.0, delta=0.5)
        self.assertIn("PRICED_LINE_MISMATCH", home["flags"])
        self.assertIn("PRICED_DNB_IS_NOT_LOSE", home["flags"])

    def test_correct_push_adjusted_text_passes(self):
        lines = self._dnb_lines(self._verdict(80.0))
        home = next(r for r in lines if r["label"] == "DNB Home")
        self.assertAlmostEqual(home["recomputed_pct"], 80.0, delta=0.5)
        self.assertAlmostEqual(home["delta_pts"], 0.0, delta=0.5)
        self.assertEqual(home["flags"], [])

    def test_board_priced_lines_surfaces_planted_dnb(self):
        # The wired run-path function flags it board-wide.
        board = [self._verdict(60.0)]
        out = audit_board_priced_lines(board)
        self.assertEqual(len(out), 1)
        home = next(r for r in out[0]["priced_lines"]
                    if r["label"] == "DNB Home")
        self.assertIn("PRICED_LINE_MISMATCH", home["flags"])
        self.assertIn("PRICED_DNB_IS_WIN_PROB", home["flags"])


class SelectedLegCoverageCase(unittest.TestCase):
    """1X2 / DNB / handicap-3way picks audit WITH a recompute."""

    def test_selected_1x2_has_recompute(self):
        ph, _pd, _pa = _skellam(LH, LA)
        v = _base_verdict("1X2", "Home", round(ph * 100, 1))
        result = audit_pick(v, ENRICHMENT)
        self.assertNotIn("NO_BASIS", result["flags"])
        self.assertIsNotNone(result["recomputed_prob"])
        self.assertEqual(result["verdict"], "SUPPORTED")

    def test_selected_dnb_has_recompute(self):
        import goat_pricing
        ph, pd, _pa = _skellam(LH, LA)
        push_adj = ph / (1.0 - pd) * 100.0
        # Odds 2.00 so the rule-25 EV is positive (a negative-EV pick
        # is WEAKLY at best); raw_edge/value_edge must record that
        # rule-25 EV, not raw - implied, for a DNB pick.
        v = _base_verdict("Draw No Bet", "Home", round(push_adj, 1),
                          odds=2.00)
        v["p_win"] = round(ph, 3)
        v["p_draw"] = round(pd, 3)
        ev = goat_pricing.dnb_ev(round(ph, 3), round(pd, 3), 2.00)
        v["raw_edge"] = round(ev, 1)
        v["value_edge"] = round(ev, 1)
        result = audit_pick(v, ENRICHMENT)
        self.assertNotIn("NO_BASIS", result["flags"])
        self.assertIsNotNone(result["recomputed_prob"])
        self.assertEqual(result["verdict"], "SUPPORTED")

    def test_selected_handicap_3way_has_recompute(self):
        expected = _p_hcap3way(LH, LA, +1, "home")
        v = _base_verdict("Handicap", "Home (1:0)", round(expected, 1))
        result = audit_pick(v, ENRICHMENT)
        self.assertNotIn("NO_BASIS", result["flags"])
        self.assertIsNotNone(result["recomputed_prob"])
        self.assertAlmostEqual(result["recomputed_prob"], expected,
                               delta=1.0)
        self.assertEqual(result["verdict"], "SUPPORTED")


if __name__ == "__main__":
    unittest.main()
