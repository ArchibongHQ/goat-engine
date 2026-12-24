"""Validator R31/R33 root causes, 24 Dec 2026 validate_pre.

Three hard failures on the 00:26 WAT board, one cause each:

1. Dodoma FC v Young Africans SC shipped on the Lottery ticket
   with confidence 96.5 against implied 64.66, a 31.8 point gap
   over the 25 point coherence quarantine.
2. FK Karvan Yevlakh v Sabail FK shipped on the Lottery ticket
   with confidence 49.9, under the 50 percent Lottery fence.
   Both legs entered through the fixture coverage booking
   safety fallback in slip_builder, which relaxed confidence
   to 20 and the coherence gap to 40 while the slip note and
   validator R31 keep confidence at least 50 and coherence
   quarantine blocking on every slip, Lottery included. The
   fallback may relax pool membership and contract labels; it
   must never relax the parity fences the validator judges.
3. FC Dinamo City v KF Tirana printed EV -6.1 in dc_basis
   against a push-aware EV of -5.4. The pick had moved from
   Double Chance Draw or Away (55.9 percent, -6.1) to Draw Or
   Any Clean Sheet Yes (70.1 percent, -5.4), and the stale
   dc_basis text survived because coherence normalise only
   stamps dc_basis for Double Chance or Draw No Bet and never
   clears it, and never stamps ev_printed_pts. The executing
   refresh sweep that night also repaired Double Chance rows
   only, so the non-Double-Chance row was skipped. Printed
   claims must be restamped or cleared at every normalise,
   and the refresh sweep must judge every shipped pick.
"""
import copy
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import coherence_gate  # noqa: E402
import leg_parity  # noqa: E402
import refresh_selection_odds  # noqa: E402
import slip_builder  # noqa: E402


def _leg(event_id, **over):
    leg = {
        "eventId": str(event_id), "verdict": "SELECTION",
        "level": "Senior", "market": "Over/Under",
        "market_family": "totals", "outcome": "Over 1.5",
        "odds": 1.5, "confidence": 60.0, "c_hat": 60.0,
        "confidence_calibrated": 60.0, "raw_prob": 60.0,
        "implied_prob": 55.0, "p_push_pct": 0.0,
        "ev_value": -10.0, "ev_printed_pts": -10.0,
        "thin_data": False, "lb_ev": -0.1, "lb_chance": 0.6,
        "lb_basis": "push_included_v2", "push_split_known": True,
        "kickoff_wat": "2026-12-24 20:00:00+01:00",
        "home": "Home %s" % event_id, "away": "Away",
        "league": "League",
    }
    leg.update(over)
    return leg


def _dodoma():
    return _leg(
        "dodoma", home="Dodoma FC", away="Young Africans SC",
        market="Handicap", market_family="handicap_3way",
        outcome="Home (3:0)", odds=1.38, confidence=96.5,
        c_hat=96.5, confidence_calibrated=96.5, raw_prob=96.5,
        implied_prob=64.66, ev_value=33.2, ev_printed_pts=33.2,
        lb_ev=0.142, lb_chance=0.8358)


def _karvan():
    return _leg(
        "karvan", home="FK Karvan Yevlakh", away="Sabail FK",
        outcome="Over 2.5", odds=1.84, confidence=49.9,
        c_hat=49.9, confidence_calibrated=49.9, raw_prob=49.9,
        implied_prob=49.86, ev_value=-8.2, ev_printed_pts=-8.2,
        lb_ev=-0.292, lb_chance=0.3846)


def _coverage(verdicts):
    built = {"lottery_ticket": {"legs": [], "notes": []}}
    slip_builder._complete_fixture_coverage(
        built, verdicts, [], [], slip_builder.load_config(),
        regen_time="2026-12-24 00:26:00+01:00")
    return built["lottery_ticket"]


class LotteryFallbackFenceTest(unittest.TestCase):
    def test_tonight_quarantine_and_fence_legs_never_enter(self):
        verdicts = [_leg(i) for i in range(38)]
        verdicts += [_dodoma(), _karvan()]
        lottery = _coverage(verdicts)
        shipped = {leg["eventId"] for leg in lottery["legs"]}
        self.assertEqual(len(shipped), 38)
        self.assertNotIn("dodoma", shipped)
        self.assertNotIn("karvan", shipped)
        uncovered = {row["eventId"]: row["reason"]
                     for row in
                     lottery["fixture_coverage"]["uncovered"]}
        self.assertIn("dodoma", uncovered)
        self.assertIn("karvan", uncovered)
        # The shipped ticket passes the same parity audit the
        # validator runs, at the same strength.
        slips = [{"name": "Lottery ticket",
                  "category": "lottery_ticket",
                  "legs": lottery["legs"], "notes": []}]
        self.assertEqual(
            leg_parity.audit_shipped_legs(slips, verdicts), [])

    def test_fallback_boundaries_are_exact(self):
        # Confidence exactly 50 and a coherence gap of exactly
        # 25 points admit; either side past the fence blocks.
        cases = [
            ("at_both_fences",
             dict(confidence=50.0, c_hat=50.0,
                  confidence_calibrated=50.0, raw_prob=50.0,
                  implied_prob=25.0, odds=1.9, ev_value=-5.0,
                  ev_printed_pts=-5.0), True),
            ("confidence_below_50",
             dict(confidence=49.9, c_hat=49.9,
                  confidence_calibrated=49.9, raw_prob=49.9,
                  implied_prob=49.86, odds=1.84, ev_value=-8.2,
                  ev_printed_pts=-8.2), False),
            ("gap_past_25",
             dict(confidence=75.1, c_hat=75.1,
                  confidence_calibrated=75.1, raw_prob=75.1,
                  implied_prob=50.0, odds=1.5, ev_value=12.7,
                  ev_printed_pts=12.7), False),
            ("implied_missing_unproven",
             dict(implied_prob=None), False),
            ("lb_ev_below_lottery_floor",
             dict(lb_ev=-0.36), False),
            ("odds_outside_lottery_band",
             dict(odds=2.6), False),
        ]
        for name, over, admitted in cases:
            with self.subTest(name=name):
                verdicts = [_leg(i) for i in range(39)]
                verdicts.append(_leg("candidate", **over))
                lottery = _coverage(verdicts)
                shipped = {leg["eventId"]
                           for leg in lottery["legs"]}
                self.assertEqual("candidate" in shipped, admitted)
                self.assertEqual(len(shipped),
                                 40 if admitted else 39)


def _dinamo():
    return {
        "eventId": "sr:match:72814366", "verdict": "SELECTION",
        "home": "FC Dinamo City", "away": "KF Tirana",
        "market": "Draw Or Any Clean Sheet",
        "market_family": "clean_sheet", "outcome": "Yes",
        "odds": 1.35, "confidence": 70.1, "c_hat": 70.1,
        "confidence_calibrated": 70.1, "raw_prob": 70.1,
        "implied_prob": 68.24, "p_push_pct": 0.0,
        "ev_value": -5.4, "ev_printed_pts": -6.1,
        "dc_basis": ("unconditional EV: P(win)=55.9% "
                     "P(push)=0.0% P(lose)=44.1% "
                     "confidence=55.9% EV=-6.1 pts"),
        "p_win_dc": 55.9, "thin_data": False,
        "push_split_known": True,
    }


def _printed_ev(text):
    match = re.search(r"EV=([+-]?[0-9]+(?:\.[0-9]+)?) pts",
                      str(text or ""))
    return float(match.group(1)) if match else None


class PrintedEvRestampTest(unittest.TestCase):
    def test_normalise_clears_stale_dc_basis_off_dc_pick(self):
        verdict = _dinamo()
        coherence_gate.normalise(verdict)
        self.assertAlmostEqual(verdict["ev_value"], -5.4, places=1)
        self.assertAlmostEqual(
            verdict["ev_printed_pts"], verdict["ev_value"],
            places=1)
        printed = _printed_ev(verdict.get("dc_basis"))
        if printed is not None:
            self.assertAlmostEqual(
                printed, verdict["ev_value"], delta=0.15)
        self.assertNotEqual(verdict.get("p_win_dc"), 55.9)

    def test_normalise_restamps_push_market_printed_ev(self):
        verdict = {
            "eventId": "dnb", "verdict": "SELECTION",
            "home": "Home", "away": "Away",
            "market": "Draw No Bet",
            "market_family": "draw_no_bet", "outcome": "Home",
            "odds": 1.8, "confidence": 50.0, "c_hat": 50.0,
            "confidence_calibrated": 50.0, "raw_prob": 50.0,
            "implied_prob": 45.0, "p_win": 0.5, "p_draw": 0.3,
            "p_push_pct": 30.0, "ev_value": 99.0,
            "ev_printed_pts": 99.0,
            "dc_basis": ("unconditional EV: P(win)=55.9% "
                         "P(push)=0.0% P(lose)=44.1% "
                         "confidence=55.9% EV=-6.1 pts"),
            "thin_data": False, "push_split_known": True,
        }
        coherence_gate.normalise(verdict)
        # Push-aware: c_hat * odds + P(push) - 100.
        want = verdict["c_hat"] * verdict["odds"] \
            + verdict["p_push_pct"] - 100.0
        self.assertAlmostEqual(verdict["ev_value"], want,
                               delta=0.15)
        self.assertAlmostEqual(verdict["ev_printed_pts"], want,
                               delta=0.15)
        self.assertAlmostEqual(
            _printed_ev(verdict.get("dc_basis")), want,
            delta=0.15)

    def test_refresh_sweep_judges_non_dc_pick_too(self):
        verdict = _dinamo()
        priced, suppressed = \
            refresh_selection_odds._repair_dc_selections([verdict])
        self.assertEqual((priced, suppressed), (1, 0))
        self.assertAlmostEqual(verdict["ev_value"], -5.4,
                               delta=0.15)
        self.assertAlmostEqual(verdict["ev_printed_pts"], -5.4,
                               delta=0.15)
        printed = _printed_ev(verdict.get("dc_basis"))
        if printed is not None:
            self.assertAlmostEqual(printed, -5.4, delta=0.15)

    def test_repair_is_idempotent_on_tonight_shape(self):
        verdict = _dinamo()
        refresh_selection_odds._repair_dc_selections([verdict])
        once = copy.deepcopy(verdict)
        refresh_selection_odds._repair_dc_selections([verdict])
        self.assertEqual(verdict["dc_basis"], once["dc_basis"])
        self.assertEqual(verdict["ev_printed_pts"],
                         once["ev_printed_pts"])


if __name__ == "__main__":
    unittest.main()
