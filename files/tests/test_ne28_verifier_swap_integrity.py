#!/usr/bin/env python3
"""NE28 regression tests — verifier swap integrity + probability definitions.

GOAT Neural Engine, NE28 (approved by Peter 2 Dec 2026 ~15:19 WAT).
The 2 Dec 2026 full-board verification found 9 NOT SUPPORTED selections
(125 fixtures, 43 supported or better); 5 were Goal Verifier swaps priced
with the WRONG probability family (GG/NG 2+ and No Draw BTTS Yes priced
with totals-scale probabilities — Ouchy 94.8% vs ~18.9%), and the swap
shipped anyway because its target audit returned UNVERIFIABLE and the M1
gate only blocked NOT_SUPPORTED targets. These tests pin the fixes:

  F1  an UNVERIFIABLE (or WEAKLY/NOT_SUPPORTED) swap target never ships
      — the M1 gate blocks every non-SUPPORTED target audit;
  F2  the verifier re-derives both-teams markets with a joint Poisson
      (GG/NG 2+ parses the "2+" line; No Draw BTTS applies H != A) and
      quarantines n<3 halves samples (season/league-mean prior);
  F3  DNB is the push-adjusted win probability p_win/(1-p_draw),
      everywhere (engine, audit recompute, swap candidates); DC X2 is
      p_draw + p_away, never p_home + p_draw;
  F4  the thin-data -5 lives in exactly one code path
      (goat_scoring.confidence_from_raw) and the audit requires it;
  F7  (NE28) slip eligibility excluded gate-failing legs (sub-65% 1X2,
      raw edge < +3) even when the pick was otherwise SUPPORTED.
      NE31 (Peter, 2 Dec 2026 ~16:24 WAT: "No cap or gating anything")
      REMOVED that gate entirely — slip eligibility is now supported-only
      + the verifier's swap rules; legs rank by combined score. These
      tests now pin the removal: a SUPPORTED leg is eligible whatever
      its raw edge or (1X2) raw probability.

Run from the pipeline files dir:
    python3 -m unittest tests.test_ne28_verifier_swap_integrity -v
"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

import goat_scoring as gs
import goal_verifier_evidence as ge
from goal_verifier_evidence import audit_pick, recompute_dnb_dc
from goat_verifier_rederive import (
    league_half_means,
    rederive_probability,
)
from goal_verifier import _swap_target_gate_blocks, audit_swap_target
from slip_builder import eligibility


def _ouchy_verdict():
    """The Ouchy v Sion record as the board carried it (2 Dec 2026):
    the engine's original pick is Both Halves Under X.5 No @1.32."""
    return {
        "eventId": "sr:match:75763094",
        "home": "FC Stade Lausanne Ouchy", "away": "FC Sion",
        "league": "Schweizer Cup", "kickoff_wat": "2026-12-02 19:00",
        "verdict": "SELECTION", "market": "Both Halves Under X.5",
        "market_id": "999", "specifier": "total=1.5", "outcome": "No",
        "odds": 1.32, "confidence": 68.0, "implied_prob": 71.4,
        "raw_prob": 83.2, "value_edge": -3.4, "raw_edge": 11.8,
        "edge_basis": "implied",
        "rationale": ("Model lambda H 1.18 / A 1.92 (total 3.10; "
                      "book-implied total 2.90 where available; league mean "
                      "2.60) from Bookie Nigeria 1X2 de-vigged H 33.0%/D "
                      "24.0%/A 43.0% and gismo season data."),
        "bookAs": {"market_name": "Both Halves Under X.5",
                   "specifier": "total=1.5", "selection_desc": "No",
                   "market_id": "999"},
        "evaluated_families": {},
        "score_breakdown": {"edge": 59.0, "confidence": 68.0, "data": 65,
                            "lowvar": 100, "news": 70, "total": 72.0},
        "combined_score": 72.0, "p_win": 0.33, "p_draw": 0.24,
        "pivoted": False, "thin_data": False, "previews_found": 3,
        "level": "Senior", "market_family": "both_halves",
        "original_under_market": None,
    }


def _ouchy_target():
    """The broken swap target the verifier proposed for Ouchy:
    GG/NG 2+ Yes @4.27 with the fabricated 94.8% probability."""
    return {
        "market": "GG/NG 2+", "market_id": "18", "specifier": "",
        "outcome": "Yes", "odds": 4.27, "probability": 0.9478,
        "confidence": 62.5, "edge": 304.7, "calibrated_edge": 304.7,
        "combined_score": 90.0, "implied_prob": 23.4, "family": "btts",
        "p_mm": 0.94, "ev_mm": 3.0, "score_gain": 18.0, "pmm_gain_pp": 5.0,
    }


def _enrichment_with_halves():
    """A non-empty enrichment packet: adequate (n>=5) halves records
    for the league means, plus Ouchy's own n=2 halves sample carrying
    the extreme observed rates (4.0/3.5 goals per half) that poisoned
    the old re-derivation."""
    def halves(n, f1, f2):
        return {"home": {"matches": n, "avg_1h_goals_for": f1,
                         "avg_2h_goals_for": f2,
                         "avg_1h_goals_against": 0.5,
                         "avg_2h_goals_against": 0.6},
                "away": {"matches": n, "avg_1h_goals_for": 0.6,
                         "avg_2h_goals_for": 0.7,
                         "avg_1h_goals_against": 0.5,
                         "avg_2h_goals_against": 0.6}}
    sane = {}
    for i in range(4):
        sane["sr:match:9000000%d" % i] = {
            "league": "Schweizer Cup",
            "goal_timing_halves": halves(10, 0.6, 0.7)}
    ouchy = {"league": "Schweizer Cup",
             "goal_timing_halves": {
                 "home": {"matches": 2, "avg_1h_goals_for": 4.0,
                          "avg_2h_goals_for": 1.5,
                          "avg_1h_goals_against": 0.0,
                          "avg_2h_goals_against": 0.5},
                 "away": {"matches": 2, "avg_1h_goals_for": 0.5,
                          "avg_2h_goals_for": 3.5,
                          "avg_1h_goals_against": 0.0,
                          "avg_2h_goals_against": 0.5}}}
    return sane, ouchy


class TestF1UnverifiableSwapBlock(unittest.TestCase):
    def test_ouchy_gg_ng_2plus_rederives_to_joint_poisson(self):
        # F2 (restored under A2: btts is a kept family again): the
        # GG/NG 2+ target re-derives to the joint-Poisson probability
        # that both teams score 2+ — ~13.9% from the halves lambdas
        # (H=1.30, A=1.30) — not the fabricated 94.8% the old branch
        # returned by pricing every btts outcome as plain BTTS.
        sane, ouchy = _enrichment_with_halves()
        lm = league_half_means(dict(sane, **{"sr:match:75763094": ouchy}))
        prob, basis = rederive_probability(
            "btts", "GG/NG 2+", "Yes", "", None, ouchy, lm, 4.6,
            "FC Stade Lausanne Ouchy", "FC Sion")
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, 0.139, places=2)
        self.assertIn("both>=2", basis)

    def test_ouchy_swap_target_audits_not_supported(self):
        # F1/F2: the swap target's own evidence audit now recomputes
        # the btts probability (18.9% vs claimed 94.8%) and returns
        # NOT_SUPPORTED — it no longer comes back UNVERIFIABLE with no
        # basis, which is what let the swap ship.
        _, ouchy = _enrichment_with_halves()
        audit = audit_swap_target(_ouchy_verdict(), _ouchy_target(), ouchy)
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertIsNotNone(audit["recomputed_prob"])
        self.assertAlmostEqual(audit["recomputed_prob"], 18.9, delta=1.0)

    def test_gate_blocks_every_non_supported_target_audit(self):
        # F1: the M1 gate predicate blocks UNVERIFIABLE, NOT_SUPPORTED
        # and WEAKLY_SUPPORTED targets (and a missing audit), and only
        # lets a SUPPORTED target through.
        for verdict in ("UNVERIFIABLE", "NOT_SUPPORTED", "WEAKLY_SUPPORTED"):
            self.assertTrue(
                _swap_target_gate_blocks({"verdict": verdict}),
                "gate must block %s" % verdict)
        self.assertTrue(_swap_target_gate_blocks(None))
        self.assertTrue(_swap_target_gate_blocks("not-a-dict"))
        self.assertFalse(
            _swap_target_gate_blocks({"verdict": "SUPPORTED"}))


class TestF3DnbAndDc(unittest.TestCase):
    def test_dnb_is_push_adjusted_not_not_lose(self):
        # F3: DNB = p_win/(1-p_draw). With p_win 0.60 and p_draw 0.25
        # the push-adjusted value is 80.0% — not P(not lose) 85.0%.
        verdict = {"outcome": "Home", "p_win": 0.60, "p_draw": 0.25,
                   "raw_prob": 80.0, "market": "Draw No Bet"}
        value, basis, flags = recompute_dnb_dc(verdict, None, None,
                                               "draw_no_bet")
        self.assertAlmostEqual(value, 80.0, delta=0.1)
        self.assertNotIn("DNB_RAW_IS_NOT_LOSE", flags)

    def test_dnb_raw_matching_not_lose_is_flagged(self):
        # F3: a recorded raw that matches P(not lose) instead of the
        # push-adjusted value is flagged, not silently verified.
        verdict = {"outcome": "Home", "p_win": 0.60, "p_draw": 0.25,
                   "raw_prob": 85.0, "market": "Draw No Bet"}
        _, _, flags = recompute_dnb_dc(verdict, None, None, "draw_no_bet")
        self.assertIn("DNB_RAW_IS_NOT_LOSE", flags)

    def test_dnb_rederive_is_push_adjusted(self):
        # F3: the re-derivation conditions on no draw. A 1X2 of
        # Home 2.00 / Draw 3.50 / Away 4.00 de-vigs to roughly
        # H 0.48 / D 0.27 / A 0.25; DNB Home is ~0.48/0.73 = ~0.66,
        # never P(not lose) ~0.75.
        event = {"odds": {"markets": [
            {"id": "1", "name": "1X2",
             "outcomes": {"Home": 2.00, "Draw": 3.50, "Away": 4.00}}]}}
        prob, _ = rederive_probability(
            "draw_no_bet", "Draw No Bet", "Home", "", event, None, {}, 4.6,
            "Home", "Away")
        self.assertIsNotNone(prob)
        self.assertLess(prob, 0.72)
        self.assertGreater(prob, 0.60)

    def test_dc_x2_uses_away_not_home(self):
        # F3: DC X2 = p_draw + p_away. The Cailungo numbers (p_win home
        # 0.193, p_draw 0.229) give X2 80.7% — the old auditor computed
        # 42.2% by adding the HOME win probability instead.
        verdict = {"outcome": "Draw or Away", "p_win": 0.193,
                   "p_draw": 0.229, "raw_prob": 80.7,
                   "market": "Double Chance"}
        value, _, _ = recompute_dnb_dc(verdict, None, None, "double_chance")
        self.assertAlmostEqual(value, 80.7, delta=0.5)

    def test_dc_short_forms_resolve(self):
        # F3: the short outcome forms ("X2", "1X", "12") resolve to the
        # correct side instead of defaulting to the home probability.
        base = {"p_win": 0.193, "p_draw": 0.229, "raw_prob": 80.7,
                "market": "Double Chance"}
        for outcome, expected in (("X2", 80.7), ("1X", 42.2), ("12", 77.1)):
            verdict = dict(base, outcome=outcome)
            value, _, _ = recompute_dnb_dc(verdict, None, None,
                                           "double_chance")
            self.assertAlmostEqual(value, expected, delta=0.5,
                                   msg="DC %s" % outcome)


class TestF4ThinDiscount(unittest.TestCase):
    def test_thin_discount_is_zero_in_the_one_place(self):
        # F4, retired premise (weekly review item 6, 6 Dec 2026):
        # confidence_from_raw is the ONE place the thin discount
        # lives, and it is now 0.0 — thin=True costs exactly 0 points
        # against thin=False, and the corner -4 still applies once
        # on top.
        raw, imp = 80.0, 40.0
        self.assertAlmostEqual(
            gs.confidence_from_raw(raw, imp, thin=True),
            gs.confidence_from_raw(raw, imp, thin=False), delta=1e-9)
        self.assertAlmostEqual(
            gs.confidence_from_raw(raw, imp, corner=True, thin=True),
            gs.confidence_from_raw(raw, imp, corner=True, thin=False),
            delta=1e-9)

    def test_audit_accepts_thin_pick_matching_the_formula(self):
        # F4, retired premise (weekly review item 6, 6 Dec 2026):
        # a thin pick with NO discount applied is now the correct
        # board — it is not flagged, because the engine applies no
        # thin discount (THIN_DISCOUNT = 0.0).
        gap = ge._band_discount(40.0)
        verdict = self._thin_totals_verdict(conf=80.0 - gap)
        audit = audit_pick(verdict, self._nonempty_enrichment())
        self.assertNotIn("THIN_DISCOUNT_INCONSISTENT", audit["flags"])
        self.assertNotIn("CONF_FORMULA_MISMATCH", audit["flags"])

    def test_audit_flags_pre_change_thin_pick_as_formula_mismatch(self):
        # A thin pick scored BEFORE the change (with the -5 applied)
        # now mismatches the current formula by 5pts, so it flags
        # CONF_FORMULA_MISMATCH — but NOT THIN_DISCOUNT_INCONSISTENT:
        # that flag's premise (the engine requires the discount) is
        # retired, and the two recompute variants are identical.
        gap = ge._band_discount(40.0)
        verdict = self._thin_totals_verdict(conf=80.0 - gap - 5.0)
        audit = audit_pick(verdict, self._nonempty_enrichment())
        self.assertNotIn("THIN_DISCOUNT_INCONSISTENT", audit["flags"])
        self.assertIn("CONF_FORMULA_MISMATCH", audit["flags"])

    @staticmethod
    def _thin_totals_verdict(conf):
        return {
            "eventId": "sr:match:90000001", "home": "Home FC",
            "away": "Away FC", "league": "Test League",
            "kickoff_wat": "2026-12-02 19:00", "verdict": "SELECTION",
            "market": "Over/Under", "market_id": "18",
            "specifier": "total=2.5", "outcome": "Over 2.5",
            "odds": 1.40, "confidence": conf, "implied_prob": 40.0,
            "raw_prob": 80.0, "value_edge": None, "raw_edge": None,
            "edge_basis": "implied",
            "rationale": "Model lambda H 1.20 / A 1.30 (total 2.50).",
            "bookAs": {"market_name": "Over/Under", "specifier": "total=2.5",
                       "selection_desc": "Over 2.5", "market_id": "18"},
            "evaluated_families": {}, "score_breakdown": {},
            "combined_score": 70.0, "p_win": 0.45, "p_draw": 0.25,
            "pivoted": False, "thin_data": True, "previews_found": 2,
            "level": "Senior", "market_family": "totals",
            "original_under_market": None,
        }

    @staticmethod
    def _nonempty_enrichment():
        return {"goal_timing_halves": {
            "home": {"matches": 10, "avg_1h_goals_for": 0.6,
                     "avg_2h_goals_for": 0.7,
                     "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_against": 0.6},
            "away": {"matches": 10, "avg_1h_goals_for": 0.6,
                     "avg_2h_goals_for": 0.7,
                     "avg_1h_goals_against": 0.5,
                     "avg_2h_goals_against": 0.6}}}


class TestF1SwapShipPath(unittest.TestCase):
    def test_honest_target_audits_supported_and_passes_gate(self):
        # NE28 (F1/F2): the gate blocks unverified targets — it is not
        # a swap ban. A target whose probability matches the audit's
        # own recompute audits SUPPORTED and passes the M1 gate. (Before
        # the pseudo-verdict score_breakdown fix, the inherited
        # original-market breakdown capped every target at
        # WEAKLY_SUPPORTED via SCORE_CONF/EDGE_MISMATCH, so no swap
        # could ever have shipped.)
        verdict = _ouchy_verdict()
        _, ouchy = _enrichment_with_halves()
        # The audit recomputes Over 1.5 from the rationale lambdas
        # (1.18/1.92, total 3.10) as 81.5%; the honest target claims it.
        prob, imp = 0.815, 80.0
        gap = ge._band_discount(imp)
        target = {
            "market": "Over/Under", "market_id": "18",
            "specifier": "total=1.5", "outcome": "Over 1.5", "odds": 1.25,
            "probability": prob, "confidence": round(prob * 100 - gap, 1),
            "edge": round((prob * 1.25 - 1) * 100, 1),
            "calibrated_edge": round((prob * 1.25 - 1) * 100, 1),
            "combined_score": 70.0, "implied_prob": imp,
            "family": "totals",
        }
        audit = audit_swap_target(verdict, target, ouchy)
        self.assertEqual(audit["verdict"], "SUPPORTED")
        self.assertAlmostEqual(audit["recomputed_prob"], 81.5, delta=0.5)
        self.assertFalse(_swap_target_gate_blocks(audit))


class TestF7GateRemovedSlipEligibility(unittest.TestCase):
    # NE31 (2 Dec 2026, Peter: "No cap or gating anything"): the NE28
    # F7 hard gate (raw edge < +3, or 1X2 raw_prob < 65%) is REMOVED
    # ENTIRELY. Slip eligibility is supported-only + the verifier's
    # swap rules; legs rank by combined score. The M1 gate (F1) still
    # applies to swap-target audits and is pinned by the F1 tests above.
    def _verdict(self, market, family, raw_prob, raw_edge, action="KEEP",
                 audit="SUPPORTED", target_audit=None):
        # 5 Dec 2026 value fix: eligibility now reads the CALIBRATED
        # edge (value_edge), not raw_edge, and vetoes cut families
        # (D-b B2). These fixtures record a calibrated edge above the
        # -5 floor, so the NE31 assertions — no raw-edge gate, no 65%
        # bar — still hold under the new contract.
        gv = {"action": action,
              "evidence_audit": {"verdict": audit}}
        if target_audit is not None:
            gv["swap_target_audit"] = {"verdict": target_audit}
        return {"verdict": "SELECTION", "market": market,
                "market_family": family, "raw_prob": raw_prob,
                "raw_edge": raw_edge, "value_edge": raw_edge,
                "goal_verifier": gv}

    def test_supported_leg_with_edge_passes(self):
        ok, reason = eligibility(
            self._verdict("Over/Under", "totals", 80.0, 5.0), {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def test_supported_leg_with_raw_edge_below_3_is_now_eligible(self):
        # NE31: the F7 gate is removed — a SUPPORTED pick with raw edge
        # under +3 now reaches a slip; eligibility no longer looks at
        # raw edge at all.
        ok, reason = eligibility(
            self._verdict("Over/Under", "totals", 80.0, 2.9), {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def test_supported_1x2_below_65_is_now_eligible(self):
        # NE31: the 65% 1X2 raw-probability floor is removed entirely —
        # a SUPPORTED 1X2 pick at 60% raw_prob now reaches a slip.
        ok, reason = eligibility(
            self._verdict("1X2", "1x2", 60.0, 5.0), {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def test_1x2_floor_does_not_apply_to_other_families(self):
        # NE31: no probability floor exists for any family now; a
        # SUPPORTED totals pick at 60% raw_prob is eligible, as before.
        ok, reason = eligibility(
            self._verdict("Over/Under", "totals", 60.0, 5.0), {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

    def test_swap_leg_with_supported_target_and_low_raw_edge_is_now_eligible(self):
        # NE31: the F7 gate is removed from the FINAL pick too — a SWAP
        # whose target audits SUPPORTED is now eligible even with raw
        # edge 1.0; the M1 gate on the target audit still applies (F1).
        ok, reason = eligibility(
            self._verdict("GG/NG 2+", "btts", 55.0, 1.0,
                          action="SWAP", target_audit="SUPPORTED"), {})
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")


if __name__ == "__main__":
    unittest.main()
