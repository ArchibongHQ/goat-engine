"""Post-backfill slip gate (14 Dec 2026 board audit, slip slice).

Goal Rush backfill broke the Over-1.5 definition, three slips
booked requested+1 legs, Defensible shipped as an exact subset of
other slips, and checklist PASS wording overclaimed. Mocked binder
only -- no live booking calls.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))


def leg(eid, odds=1.25, market="Over/Under", outcome="Over 1.5",
        family="totals", market_id="18", specifier="total=1.5"):
    return {"eventId": eid, "home": f"H{eid}", "away": f"A{eid}",
            "market": market, "market_family": family,
            "market_id": market_id, "specifier": specifier,
            "outcome": outcome, "odds": odds,
            "kickoff_wat": "2027-12-12T21:00:00+01:00",
            "ranking_penalty_pts": 0.0, "value_edge": 1.0,
            "c_hat": 90.0, "confidence": 90.0, "implied_prob": 85.0,
            "story_pick": {"market": market, "outcome": outcome},
            "story_disagrees": False, "lb_ev": 0.05,
            "ev_value": round(90.0 * odds - 100.0, 1)} # ev_value stamp: clean gate needs point EV > 0 (16 Dec soften)


def ah_leg(eid, odds=1.43):
    return leg(eid, odds=odds, market="Handicap",
               outcome="Away (+2.0)", family="asian_handicap",
               market_id="16", specifier="hcp=-2")


def sel(l):
    return {"eventId": l["eventId"], "odds": l["odds"],
            "_match": f"{l['home']} v {l['away']}",
            "_market": l["market"], "_outcome": l["outcome"],
            "_market_id": str(l["market_id"]),
            "_kickoff_wat": l["kickoff_wat"]}


class TestDefinition(unittest.TestCase):
    def test_goal_rush_rejects_handicap_leg(self):
        self.assertFalse(slip_gate.leg_definition_ok(
            "goal_rush", ah_leg("e9"), CFG))
        self.assertTrue(slip_gate.leg_definition_ok(
            "goal_rush", leg("e1"), CFG))
        self.assertFalse(slip_gate.leg_definition_ok(
            "three_odds", leg("e2", outcome="Over 2.5",
                               specifier="total=2.5"), CFG))

    def test_family_and_corners_definitions(self):
        self.assertFalse(slip_gate.leg_definition_ok(
            "match_result_10", ah_leg("e1"), CFG))
        self.assertTrue(slip_gate.leg_definition_ok(
            "match_result_10",
            leg("e2", market="Draw No Bet", outcome="Home",
                family="draw_no_bet"), CFG))
        self.assertFalse(slip_gate.leg_definition_ok(
            "defensible_10",
            leg("e3", market="Corners", outcome="Over 9.5",
                family="corners"), CFG))


class TestGate(unittest.TestCase):
    def test_validate_catches_goal_rush_ah_and_overfill(self):
        legs = [leg(f"e{i}") for i in range(4)] + [ah_leg("e9")]
        rec = slip_gate.validate_post_backfill(
            "goal_rush", legs, requested=4, cfg=CFG)
        self.assertFalse(rec["ok"])
        text = "; ".join(rec["violations"])
        self.assertIn("overfill: 5 legs booked vs 4 requested", text)
        self.assertIn("definition: Handicap", text)

    def test_enforce_removes_ah_and_renames_below_band(self):
        pairs = [(leg(f"e{i}", odds=1.1), sel(leg(f"e{i}", odds=1.1)))
                 for i in range(4)]
        pairs.append((ah_leg("e9"), sel(ah_leg("e9"))))
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "steady_2", pairs, requested=4, cfg=CFG)
        self.assertEqual(len(kept), 4)
        self.assertTrue(rec["ok"])
        # Below the 2.0 floor: renamed, never padded to band.
        # Test-change-reason: steady_2 is the approved P2
        # Double Pick (19 Dec 2026), so the achieved rename
        # carries that display name.
        self.assertTrue(rec["renamed_name"].startswith(
            "Double Pick (achieved "), rec)

    def test_family_cap_hook_only_when_configured(self):
        # Slice 3 (15 Dec 2026): the 35% family/handicap cap is now
        # the default on general slips, configured or not.
        legs = [ah_leg(f"e{i}") for i in range(8)] + [leg("e9"), leg("e10")]
        rec = slip_gate.validate_post_backfill(
            "defensible_10", legs, requested=10, cfg=CFG)
        self.assertFalse(rec["ok"])
        cfg = json.loads(json.dumps(CFG))
        cfg["global"]["family_cap"] = {"asian_handicap": 0.5}
        rec = slip_gate.validate_post_backfill(
            "defensible_10", legs, requested=10, cfg=cfg)
        self.assertFalse(rec["ok"])
        self.assertIn("family cap", "; ".join(rec["violations"]))
        kept, removed, rec = slip_gate.enforce_post_backfill(
            "defensible_10", legs, requested=10, cfg=cfg)
        self.assertTrue(rec["ok"], rec)
        self.assertTrue(removed)
        self.assertEqual({r for _l, r in removed}, {"handicap_cap"})

class TestOverlap(unittest.TestCase):
    def test_defensible_subset_violates_and_trims_to_cap(self):
        # Test-change-reason: Peter 11:22 WAT 24 Dec 2026
        # discarded the overlap cap as a fence. Overlap is
        # report only and removes nothing, even when one slip
        # is an exact subset of two others. Exact duplicate
        # selection identity is still counted exactly.
        defensible = [leg(f"e{i}", market_id=str(i)) for i in range(10)]
        slips = {"value_picks": defensible,
                 "long_100": defensible + [leg("x1")],
                 "lottery_ticket": defensible + [leg("x2")]}
        self.assertEqual(slip_gate.validate_overlap(slips), [])
        report = slip_gate.overlap_report(slips)
        self.assertEqual(report["value_picks"]["legs"], 10)
        self.assertEqual(
            report["value_picks"]["shared_with"],
            {"long_100": 10, "lottery_ticket": 10})
        self.assertEqual(report["value_picks"]["removals"], 0)
        self.assertFalse(report["value_picks"]["fence"])
        self.assertEqual(
            slip_gate.overlap_sharing(defensible, slips["long_100"]),
            (1.0, 10))
        kept, removed = slip_gate.enforce_overlap(slips)
        self.assertEqual(len(kept), 10)
        self.assertEqual(removed, [])


class TestRefillGate(unittest.TestCase):
    def test_refill_never_exceeds_requested_to_reach_band(self):
        current = [(leg(f"e{i}", odds=1.2), sel(leg(f"e{i}", odds=1.2)))
                   for i in range(4)]
        pool = [leg("e9", odds=1.43)]
        out = booker.refill_slip(
            current, pool, lambda l: (sel(l), None, {}),
            want_legs=4, max_legs=50, floor=3.0, ceiling=None,
            rank_mode="calibrated_p")
        self.assertEqual(len(out["legs"]), 4)
        self.assertEqual(out["added"], [])
        self.assertIn("renamed", out["shortfall"])

    def test_refill_skips_definition_violators(self):
        current = [(leg(f"e{i}"), sel(leg(f"e{i}"))) for i in range(3)]
        pool = [ah_leg("e8"), leg("e9")]
        out = booker.refill_slip(
            current, pool, lambda l: (sel(l), None, {}),
            want_legs=4, max_legs=50, floor=3.0,
            leg_ok=booker._definition_predicate("goal_rush", CFG))
        self.assertEqual([l["eventId"] for l in out["added"]], ["e9"])

    def test_goal_rush_pool_is_tier1_over_1_5_only(self):
        verdicts = []
        for i in range(3):
            v = leg(f"e{i}")
            v.update({"verdict": "SELECTION", "level": "Senior",
                      "thin_data": False, "confidence": 70.0,
                      "goal_verifier": {"evidence_audit":
                                        {"verdict":
                                         "WEAKLY_SUPPORTED"}},
                      "evaluated_families": {"totals": {
                          "best_line": {
                              "market": "Over/Under",
                              "market_id": "18",
                              "specifier": "total=1.5",
                              "outcome": "Over 1.5", "odds": 1.25,
                              "confidence": 95.0, "c_hat": 95.0,
                              "confidence_calibrated": 95.0,
                              "ev_value": 18.75, "raw_prob": 95.0,
                              "implied_prob": 85.0,
                              "value_edge": 1.0, "raw_edge": 1.0,
                              "p_model": 0.8}}}})
            verdicts.append(v)
        pool = booker.backfill_pool_for_category(
            "goal_rush", verdicts, CFG)
        self.assertTrue(pool)
        for cand in pool:
            self.assertTrue(slip_gate.leg_definition_ok(
                "goal_rush", cand, CFG), cand)


class TestApplyGate(unittest.TestCase):
    def test_apply_gate_removes_ah_and_records_drop(self):
        pairs = [(leg(f"e{i}"), sel(leg(f"e{i}"))) for i in range(4)]
        pairs.append((ah_leg("e9"), sel(ah_leg("e9"))))
        final = {"Goal Rush": pairs}
        info = {"Goal Rush": {"added": [ah_leg("e9")], "drops": [],
                              "original_count": 4, "shortfall": None}}
        slips = [{"name": "Goal Rush", "category": "goal_rush",
                  "legs": [leg(f"e{i}") for i in range(4)]}]
        extra = booker.apply_post_backfill_gate(
            final, info, slips, {"Goal Rush": "goal_rush"}, CFG)
        self.assertEqual(len(final["Goal Rush"]), 4)
        self.assertEqual(extra[0]["reason"], "slip_definition")
        self.assertEqual(extra[0]["stage"], "post_backfill_gate")
        self.assertTrue(info["Goal Rush"]["gate"]["ok"])


if __name__ == "__main__":
    unittest.main()
