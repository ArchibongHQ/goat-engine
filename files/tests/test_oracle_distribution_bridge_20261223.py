"""Oracle distribution bridge, 23 Dec 2026.

Oracle fills each slip by scanning the whole candidate pool at
accept time, keeps a coverage slip for fixtures no other slip took,
and adds standing-pool legs until a planned odds target is first
reached. The current builder can lose legs in later fence passes
and never revisit the pool. These tests pin the final rescue pass:
no eligible fixture is silently absent when a lawful slip has room,
planned odds are topped up from the category pool when possible,
and nothing is padded past a cap, ceiling or fence.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder  # noqa: E402


def leg(event_id, odds=1.5, score=80):
    confidence = min(95.0, 105.0 / odds)
    return {
        "eventId": str(event_id),
        "home": "Home %s" % event_id,
        "away": "Away %s" % event_id,
        "league": "League",
        "level": "Senior",
        "kickoff_wat": "2026-12-24 12:00:00+01:00",
        "verdict": "SELECTION",
        "market": "Over/Under",
        "market_family": "totals",
        "market_id": "18",
        "specifier": "total=1.5",
        "outcome": "Over 1.5",
        "odds": odds,
        "confidence": confidence,
        "raw_prob": confidence,
        "c_hat": confidence,
        "confidence_calibrated": confidence,
        "lb_ev": 0.05,
        "lb_chance": confidence / 100.0,
        "implied_prob": 100.0 / odds,
        "odds_age_hours": 1.0,
        "gate_labels": [],
        "ranking_penalty_pts": 0.0,
        "story_pick": {"market": "Over/Under",
                       "outcome": "Over 1.5"},
        "story_disagrees": False,
        "goal_verifier": {
            "action": "KEEP",
            "agreement": {"agree": True},
            "evidence_audit": {
                "verdict": "SUPPORTED",
                "audited_market": "Over/Under",
                "audited_specifier": "total=1.5",
                "audited_outcome": "Over 1.5",
                "audited_odds": odds},
            "reason": "no strong disagreement", "swap": None},
        "combined_score": score,
        "value_edge": round(confidence - 100.0 / odds, 2),
        "ev_value": round(confidence * odds - 100.0, 2),
        "score_breakdown": {"edge": score},
        "thin_data": False,
        "early_pass_done": False,
        "bookAs": {"market_id": "18", "market_name": "Over/Under",
                   "specifier": "total=1.5",
                   "selection_desc": "Over 1.5"},
    }


def cfg():
    return {
        "global": {"overlap_cap": {"cap": 3}},
        "categories": [
            {"name": "long_100", "max_legs": 3,
             "build": {"kind": "accumulate", "pool": "eligible",
                       "min_legs": 2, "cap": 3, "target": 100,
                       "ceiling": None}},
            {"name": "value_picks", "max_legs": 3,
             "build": {"kind": "top_n", "pool": "eligible", "n": 3}},
            {"name": "lottery_ticket", "max_legs": 40,
             "build": {"kind": "top_n", "pool": "eligible", "n": 40}},
        ],
    }


class OracleDistributionBridgeTest(unittest.TestCase):
    def test_final_pass_tops_up_planned_odds_and_covers_fixture(self):
        eligible = [leg(1, 2.0, 90), leg(2, 2.0, 89),
                    leg(3, 30.0, 88), leg(4, 1.5, 87)]
        built = {
            # A later fence left Long 100 at 4 odds with room to
            # reach its planned target from its own pool.
            "long_100": {"legs": [eligible[0], eligible[1]],
                         "combined_odds": 4.0, "notes": []},
            "value_picks": {"legs": [eligible[0]], "notes": []},
            "lottery_ticket": {"legs": [eligible[0], eligible[1]],
                               "notes": []},
        }
        report = slip_builder.apply_oracle_distribution_bridge(
            built, cfg(), eligible=eligible, verdicts=eligible)
        self.assertGreaterEqual(
            slip_builder.combined_odds(built["long_100"]["legs"]), 100)
        covered = {item["eventId"] for info in built.values()
                   for item in info["legs"]}
        self.assertEqual(covered, {"1", "2", "3", "4"})
        self.assertEqual(report["uncovered"], [])
        self.assertIn("4", report["rescued"])

    def test_cap_bound_target_swaps_only_without_losing_coverage(self):
        eligible = [leg(1, 2.0, 90), leg(2, 2.0, 89),
                    leg(3, 30.0, 88)]
        built = {
            "long_100": {"legs": [eligible[0], eligible[1],
                                  leg(9, 2.0, 70)],
                         "combined_odds": 8.0, "notes": []},
            # Fixture 9 is covered elsewhere, so a swap cannot make
            # it vanish from the board.
            "value_picks": {"legs": [leg(9, 2.0, 70)], "notes": []},
            "lottery_ticket": {"legs": [eligible[0]], "notes": []},
        }
        slip_builder.apply_oracle_distribution_bridge(
            built, cfg(), eligible=eligible, verdicts=eligible)
        self.assertGreaterEqual(
            slip_builder.combined_odds(built["long_100"]["legs"]), 100)
        covered = {item["eventId"] for info in built.values()
                   for item in info["legs"]}
        self.assertTrue({"1", "2", "3", "9"}.issubset(covered))

    def test_no_padding_past_ceiling_or_into_blocked_leg(self):
        blocked = leg(3, 30.0, 88)
        blocked["slip_eligible"] = False
        eligible = [leg(1, 2.0, 90), leg(2, 2.0, 89), blocked]
        config = cfg()
        config["categories"][0]["build"]["ceiling"] = 50
        built = {
            "long_100": {"legs": [eligible[0], eligible[1]],
                         "combined_odds": 4.0, "notes": []},
            "value_picks": {"legs": [], "notes": []},
            "lottery_ticket": {"legs": [], "notes": []},
        }
        report = slip_builder.apply_oracle_distribution_bridge(
            built, config, eligible=eligible, verdicts=eligible)
        self.assertLess(
            slip_builder.combined_odds(built["long_100"]["legs"]), 100)
        self.assertNotIn("3", {item["eventId"]
                               for info in built.values()
                               for item in info["legs"]})
        self.assertIn("3", report["uncovered"])


if __name__ == "__main__":
    unittest.main()
