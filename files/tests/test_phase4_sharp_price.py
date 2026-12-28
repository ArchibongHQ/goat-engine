#!/usr/bin/env python3
"""Phase 4 sharp-price tests: Pinnacle close as a reference only.

Run from files/:
    python3 -m unittest tests.test_phase4_sharp_price -v

Phase 4 (plan section 6, step 5): the Pinnacle sharp price is
recorded as a reference for closing-line value -- it is never a
pick input. These tests pin the two Phase 4 proof-bar items that
belong to worker C:

  1. SHARP-PRICE TEST -- a leg whose sharp price disagrees with the
     pick does not change the pick. Two boards identical except for
     the sharp closes (one favouring the lowest-ranked leg, one
     disfavouring it) build identical slips; the attached records
     differ, the picks do not.
  2. GAP RECORDING -- where no Pinnacle close exists on disk, the
     leg records the gap honestly (``not_available`` with the reason
     "Pinnacle close unavailable -- December quota exhausted"),
     never zero, never another bookmaker's price. The gap recording
     applies ONLY when the Phase 4 flag is ON; flag OFF keeps the
     base behaviour exactly (no annotation when no closes are
     supplied), so flag-OFF boards are byte-identical to base.

Stdlib only; synthetic verdicts and hand-built closes throughout --
no live calls, no quota spend. December 2026 OddsPapi quota is
exhausted (250/250), so the 9 Dec sharp_closing.json holds 0 closes
and 10 Dec has none at all -- the gap path is the live path today.
"""
import copy
import os
import unittest

STAGE = os.path.dirname(os.path.abspath(__file__))
sys_path = STAGE
import sys
sys.path.insert(0, sys_path)

import sharp_edge
import slip_builder

FLAG_ENV = "GOAT_PHASE4_PRICE_BLIND_RANKING"
REGEN_TIME = "2026-12-03 08:00:00+01:00"

# Test-change-reason: strategy slips (17 Dec 2026) replaced the
# 13-slip board; audit 18 Dec 2026 adds 3 slips and PR #711
# restored three_odds first and PR #719 added
# three_odds_enhanced second, so the built board was the 21
# approved categories. Test-change-reason: approved P
# categories (19 Dec 2026) add single_pick, the three Slip
# Score slips, non_under_three and singles_basket after
# clean_sheet, for 27 categories in total.
APPROVED = ["three_odds", "three_odds_enhanced", "steady_2", "steady_5", "bold_10",
            "bold_20", "long_50",
            "long_100", "goal_rush", "corners_10", "halves_10",
            "value_picks", "banker_treble", "clean_sheet",
            "single_pick", "singles_basket", "ev_plus_six",
            "lottery_ticket", "xg_10", "nonsenior", "overnight",
            "oracle_best_40", "goat_best_40",
            "oracle_goat_best_40", "agreement_best_40",
            "arbiter_best_40"]
# Test-change-reason: Peter retired six categories on
# 23 Dec 2026 at 18:22 WAT, leaving twenty-one.
# Test-change-reason: Peter added five Best 40 categories
# 28 Dec 2026, twenty-six active, thirteen core and thirteen
# optional. Stale twenty-one count updated to the true 26.
# Retired categories must not build on a new board.

GAP_REASON = "Pinnacle close unavailable -- December quota exhausted"


def make_verdict(i, combined=60.0, edge=5.0):
    """One synthetic eligible 1X2 verdict (shape: test_d13)."""
    gv = {
        "action": "KEEP",
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        # Exact-leg audit stamp (Q4/Q17): the release gate
        # fails closed without a fresh SUPPORTED audit on this
        # market, specifier, outcome and price.
        "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": 65.0,
                           "audited_market": "1X2",
                           "audited_specifier": "",
                           "audited_outcome": "Home",
                           "audited_odds": 2.44},
        "reason": "synthetic",
    }
    return {
        "eventId": "E%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Test League", "level": "Senior",
        "kickoff_wat": "2026-12-03 12:00:00+01:00",
        "verdict": "SELECTION", "market": "1X2",
        "market_id": "1", "specifier": "",
        "outcome": "Home", "odds": 2.44,
        # Probability truth agrees (Q4/Q17): edge and EV are
        # derived from confidence 65 at 2.44, implied sits 8
        # points under confidence, odds age is recorded. The
        # edge parameter only feeds score_breakdown ranking.
        "raw_prob": 65.0, "combined_score": combined,
        "confidence": 65.0, "c_hat": 65.0, "lb_ev": 0.05,
        # Test-change-reason: value edge is confidence minus the
        # de-vigged implied probability. At confidence 65 and the
        # recorded edge below, the implied probability is 40.98,
        # not 57. The old pair disagreed by seventeen points and
        # the release gate quarantined every synthetic leg, so no
        # slip built at all.
        "implied_prob": 40.98, "ev_value": 58.6,
        "odds_age_hours": 1.0,
        "story_pick": {"market": "1X2", "outcome": "Home"},
        "story_disagrees": False,
        "value_edge": round(65.0 - 100.0 / 2.44, 2),
        "raw_edge": round(65.0 - 100.0 / 2.44, 2),
        "score_breakdown": {"edge": edge},
        "thin_data": False, "early_pass_done": False,
        "pivoted": False, "original_under_market": None,
        "goal_verifier": gv,
    }


def board_verdicts():
    # Combined scores descend 92 -> 4 so the ranking order is
    # deterministic; E12 is the lowest-ranked leg.
    return [make_verdict(i, combined=100.0 - 8.0 * i)
            for i in range(1, 13)]


def _close(odds, fair):
    return {
        "odds": odds, "fair_odds": fair,
        "bookmaker": "pinnacle", "provider": "oddspapi",
        "quality": "KICKOFF_PROXY",
        "source": "oddspapi:pinnacle:history",
    }


# E12 (lowest-ranked) has a +57% sharp edge at 2.44 vs fair 1.55,
# while E01 (top-ranked) has a -19% sharp edge (fair 3.00).
FAVOURS_LAST = {
    "E12": _close({"Home": 1.50, "Draw": 4.00, "Away": 7.00},
                  {"Home": 1.55, "Draw": 4.20, "Away": 7.40}),
    "E01": _close({"Home": 2.90, "Draw": 3.60, "Away": 2.50},
                  {"Home": 3.00, "Draw": 3.70, "Away": 2.60}),
}
# The reverse: E12 is disfavoured (-19%), E01 favoured (+57%).
FAVOURS_FIRST = {
    "E12": _close({"Home": 2.90, "Draw": 3.60, "Away": 2.50},
                  {"Home": 3.00, "Draw": 3.70, "Away": 2.60}),
    "E01": _close({"Home": 1.50, "Draw": 4.00, "Away": 7.00},
                  {"Home": 1.55, "Draw": 4.20, "Away": 7.40}),
}


def _slip_legs(built):
    return {name: [v["eventId"] for v in info["legs"]]
            for name, info in built.items()}


class _FlagMixin:
    def _set_flag(self, on):
        # Capture prev in the closure: a test may call _set_flag
        # twice, and each cleanup must restore the value that was
        # current at ITS call, not a shared attribute.
        prev = os.environ.pop(FLAG_ENV, None)
        if on:
            os.environ[FLAG_ENV] = "1"

        def _restore(prev=prev):
            if prev is None:
                os.environ.pop(FLAG_ENV, None)
            else:
                os.environ[FLAG_ENV] = prev

        self.addCleanup(_restore)


class TestSharpPriceNeverPicks(_FlagMixin, unittest.TestCase):
    def test_same_pick_when_sharp_price_disagrees(self):
        # Two boards identical except the sharp closes: one favours
        # the lowest-ranked leg (+57%), the other disfavours it
        # (-19%). The picks must be identical in both builds.
        self._set_flag(False)
        cfg = slip_builder.load_config()
        with_favours_last = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=copy.deepcopy(FAVOURS_LAST))
        with_favours_first = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=copy.deepcopy(FAVOURS_FIRST))
        self.assertEqual(list(with_favours_last), APPROVED)
        self.assertEqual(_slip_legs(with_favours_last),
                         _slip_legs(with_favours_first))
        # The test is not vacuous: the attached records DO differ.
        e12_last = next(
            v for s in with_favours_last.values() for v in s["legs"]
            if v["eventId"] == "E12")
        e12_first = next(
            v for s in with_favours_first.values() for v in s["legs"]
            if v["eventId"] == "E12")
        self.assertGreater(
            e12_last["sharp_edge"]["sharp_edge_pct"], 50.0)
        self.assertLess(e12_first["sharp_edge"]["sharp_edge_pct"], 0.0)

    def test_two_legs_identical_except_sharp_price(self):
        # The plan's sharp-price test, literally: two legs identical
        # except for the sharp price assert the same pick.
        self._set_flag(False)
        cfg = slip_builder.load_config()
        favoured = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=copy.deepcopy(FAVOURS_LAST))
        disfavoured = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=copy.deepcopy(FAVOURS_FIRST))
        for name in APPROVED:
            self.assertEqual(
                [v["eventId"] for v in favoured[name]["legs"]],
                [v["eventId"] for v in disfavoured[name]["legs"]],
                name)


class TestGapRecording(_FlagMixin, unittest.TestCase):
    def test_flag_on_no_closes_records_gap_on_every_leg(self):
        # The live December case: no sharp_closing.json supplied.
        # Flag ON: every built leg records the gap honestly.
        self._set_flag(True)
        cfg = slip_builder.load_config()
        built = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=None)
        legs = [v for s in built.values() for v in s["legs"]]
        self.assertTrue(legs, "no legs built -- test is vacuous")
        for leg in legs:
            rec = leg.get("sharp_edge")
            self.assertIsNotNone(rec, leg["eventId"])
            self.assertEqual(rec["sharp_edge"], "not_available")
            self.assertEqual(rec["reason"], GAP_REASON)
            # Missing is never zero, never another bookmaker's price.
            self.assertIsNone(rec["sharp_edge_linear"])
            self.assertIsNone(rec["sharp_edge_pct"])
            self.assertIsNone(rec["fair_odds"])

    def test_flag_on_empty_closes_records_gap(self):
        # 9 Dec case: sharp_closing.json exists but holds 0 closes.
        self._set_flag(True)
        cfg = slip_builder.load_config()
        built = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes={})
        legs = [v for s in built.values() for v in s["legs"]]
        self.assertTrue(legs, "no legs built -- test is vacuous")
        for leg in legs:
            rec = leg.get("sharp_edge")
            self.assertIsNotNone(rec, leg["eventId"])
            self.assertEqual(rec["sharp_edge"], "not_available")
            self.assertEqual(rec["reason"], GAP_REASON)
            self.assertIsNone(rec["fair_odds"])

    def test_flag_on_gap_note_on_slips(self):
        # The board says so too: every slip's notes record the gap
        # instead of silently building without a sharp reference.
        self._set_flag(True)
        cfg = slip_builder.load_config()
        built = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=None)
        for name, info in built.items():
            notes = " ".join(info.get("notes") or [])
            self.assertIn("Pinnacle close unavailable", notes, name)
            self.assertIn("0/", notes, name)

    def test_flag_off_no_closes_is_inert(self):
        # Flag OFF keeps base behaviour exactly: no annotation when
        # no closes are supplied (byte-identical boards).
        self._set_flag(False)
        cfg = slip_builder.load_config()
        built = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=None)
        for slip in built.values():
            for leg in slip["legs"]:
                self.assertNotIn("sharp_edge", leg)
        for info in built.values():
            self.assertFalse(any("Pinnacle close unavailable" in n
                                 for n in info.get("notes") or []))

    def test_flag_off_empty_closes_keeps_generic_reason(self):
        # Flag OFF + {} keeps the base generic reason, not the
        # Phase 4 gap string.
        self._set_flag(False)
        legs = board_verdicts()
        sharp_edge.attach_sharp_edges(legs, {})
        for leg in legs:
            self.assertEqual(leg["sharp_edge"]["sharp_edge"],
                             "not_available")
            self.assertEqual(leg["sharp_edge"]["reason"],
                             "no Pinnacle close for this fixture")

    def test_attach_gap_reason_never_zero(self):
        # Unit level: a missing close with a gap reason records the
        # reason and no number at all.
        legs = board_verdicts()
        sharp_edge.attach_sharp_edges(legs, {}, missing_reason=GAP_REASON)
        for leg in legs:
            rec = leg["sharp_edge"]
            self.assertEqual(rec["reason"], GAP_REASON)
            self.assertIsNone(rec["sharp_edge_linear"])
            self.assertIsNone(rec["fair_odds"])
            self.assertNotIn("closing_odds", rec)

    def test_flag_on_with_closes_carries_raw_close(self):
        # Flag ON + a real close: the leg carries the Pinnacle
        # closing odds (raw) beside the fair odds, as a reference.
        self._set_flag(True)
        cfg = slip_builder.load_config()
        built = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=copy.deepcopy(FAVOURS_LAST))
        e12 = next(v for s in built.values() for v in s["legs"]
                   if v["eventId"] == "E12")
        rec = e12["sharp_edge"]
        self.assertEqual(rec["sharp_edge"], "available")
        self.assertEqual(rec["fair_odds"], 1.55)
        self.assertEqual(rec["closing_odds"], 1.50)
        # ... and the extra reference field still does not move a pick:
        # the same board with the closes reversed (E01 favoured, E12
        # disfavoured) builds identical slips under the flag. (Not an
        # ON-vs-OFF comparison: the flag toggles the whole Phase 4 —
        # Top 5, rank keys, dedup — so ON and OFF boards differ by
        # design; the pick-invariance check is two flag-ON boards
        # differing only in the closes.)
        plain = slip_builder.build_slips(
            board_verdicts(), None, cfg, regen_time=REGEN_TIME,
            sharp_closes=copy.deepcopy(FAVOURS_FIRST))
        self.assertEqual(_slip_legs(built), _slip_legs(plain))

    def test_synthetic_legs_record_gap_under_flag(self):
        # The synthetic totals / Tier 1 legs get the same gap record
        # as selected legs when the flag is ON and no closes exist.
        self._set_flag(True)
        v = make_verdict(1)
        line = {"market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.36, "raw_prob": 75.0, "combined_score": 62.0,
                "confidence": 70}
        leg = slip_builder._synthetic_leg(
            v, line, sharp_closes={},
            sharp_missing_reason=GAP_REASON)
        self.assertEqual(leg["sharp_edge"]["sharp_edge"], "not_available")
        self.assertEqual(leg["sharp_edge"]["reason"], GAP_REASON)
        r = {"eventId": "E01", "home": "Home 1", "away": "Away 1",
             "league": "Synthetic League", "ft_over15_odds": 1.30,
             "p_model_pct": 80.0, "p_market_pct": 76.9, "c_hat": 75.0}
        leg2 = slip_builder._tier1_synthetic_leg(
            v, r, sharp_closes={},
            sharp_missing_reason=GAP_REASON)
        self.assertEqual(leg2["sharp_edge"]["sharp_edge"], "not_available")
        self.assertEqual(leg2["sharp_edge"]["reason"], GAP_REASON)


if __name__ == "__main__":
    unittest.main()
