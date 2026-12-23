"""23 Dec 2026: Long/Lottery booking drops must leave a reserve.

The morning board built Long 100+ with 16 legs (7 handicap,
5 excluded-goals) from a 17-leg admitted pool and Lottery with
21 legs (12 handicap) from a 21-leg pool. The booking gate then
trimmed cap excess and backfill had no reserve left, so Long
booked 13/16 and Lottery 12/21. The builder must ship the
cap-clean composition the gate will keep, leaving the excess
pool legs as booking backfill reserve.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import book_slips_api as booker  # noqa: E402
import slip_builder as sb  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(HERE, "slips_config.json")))


def leg(eid, family, odds=1.25):
    market = "Handicap" if family == "asian_handicap" else "Over/Under"
    return {"eventId": eid, "home": "H" + eid, "away": "A" + eid,
            "market": market, "market_family": family,
            "market_id": "16" if market == "Handicap" else "18",
            "specifier": "", "outcome": "Away (+1.0)"
            if market == "Handicap" else "Over 1.5",
            "odds": odds, "confidence": 88.0, "lb_ev": 0.1,
            "implied_prob": 80.0, "thin_data": False,
            "odds_age_hours": 1.0, "value_edge": 8.0,
            "ev_value": 10.0, "c_hat": 88.0,
            "confidence_calibrated": 88.0,
            "story_disagrees": False,
            "story_pick": {"market": market,
                           "outcome": "Away (+1.0)"
                           if market == "Handicap" else "Over 1.5"},
            "kickoff_wat": "2099-01-01T00:00:00Z",
            "goal_verifier": {"action": "KEEP", "evidence_audit": {
                "verdict": "SUPPORTED", "audited_market": market,
                "audited_specifier": "",
                "audited_outcome": "Away (+1.0)"
                if market == "Handicap" else "Over 1.5",
                "audited_odds": odds}}}


def shape(prefix, counts):
    legs = []
    for family, n in counts:
        legs.extend(leg(f"{prefix}-{family}-{i}", family)
                    for i in range(n))
    return legs


class CapCleanBuildLeavesReserve(unittest.TestCase):
    def test_long_shape_ships_gate_clean_with_reserve(self):
        legs = shape("long", [("asian_handicap", 7),
                              ("excluded_number_of_goals", 5),
                              ("team_totals", 1),
                              ("second_half_goals", 1),
                              ("result_and_totals", 1),
                              ("draw_no_bet", 1)])
        pool = legs + [leg("long-reserve", "second_half_goals")]
        out, notes = sb.apply_booking_cap_reserve(
            "long_100", legs, pool, CFG)
        rec = slip_gate.validate_post_backfill(
            "long_100", out, len(out), CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(len(out), 15)
        reserve = {l["eventId"] for l in pool} - {
            l["eventId"] for l in out}
        self.assertGreaterEqual(len(reserve), 2)
        self.assertTrue(any("reserve" in n for n in notes), notes)

    def test_lottery_shape_ships_gate_clean_with_reserve(self):
        legs = shape("lot", [("asian_handicap", 12),
                             ("team_totals", 5),
                             ("second_half_goals", 2),
                             ("both_halves", 1), ("halves", 1)])
        out, _notes = sb.apply_booking_cap_reserve(
            "lottery_ticket", legs, list(legs), CFG)
        rec = slip_gate.validate_post_backfill(
            "lottery_ticket", out, len(out), CFG)
        self.assertTrue(rec["ok"], rec)
        # Test-change-reason: Lottery is exempt from family,
        # handicap, halves and direction concentration caps so
        # it can fill toward forty fixtures. The cap reserve
        # must not trim it to twelve legs.
        self.assertEqual(len(out), 21)
        self.assertEqual(len(legs) - len(out), 0)

    def test_trim_refills_from_pool_to_requested_count(self):
        legs = shape("fill", [("fam_a", 5), ("fam_b", 3),
                              ("fam_c", 2)])
        pool = legs + shape("fillx", [("fam_d", 2), ("fam_e", 2)])
        out, _notes = sb.apply_booking_cap_reserve(
            "long_50", legs, pool, CFG)
        rec = slip_gate.validate_post_backfill(
            "long_50", out, len(out), CFG)
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(len(out), 10)

    def test_refill_shortfall_names_cap_blocked_candidates(self):
        current_legs = shape("cur", [("asian_handicap", 4),
                                     ("excluded_number_of_goals", 4),
                                     ("team_totals", 2),
                                     ("draw_no_bet", 2)])
        current = [(l, {"odds": l["odds"]}) for l in current_legs]
        pool = shape("cand", [("asian_handicap", 2),
                              ("excluded_number_of_goals", 2)])
        out = booker.refill_slip(
            current, pool, lambda c: ({"odds": c["odds"]}, None, {}),
            want_legs=16, max_legs=16, category="long_100", cfg=CFG)
        self.assertEqual(out["added"], [])
        self.assertIn("cap-blocked", out["shortfall"])
        self.assertEqual(out["cap_blocked_candidates"], 4)


if __name__ == "__main__":
    unittest.main()
