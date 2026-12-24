"""Slip pool simplification regressions from the 24 December 2026 probes.

The numbers in these fixtures mirror the funnel Peter challenged:
Halves had eight candidates against twenty-two positive best lines,
Clean Sheet had one candidate against nineteen positive best lines,
EV+ Six filled three of six, Lottery filled twenty of forty, Double
Pick shipped 1.13 from an admitted pool of nineteen, and Goal Rush
shipped six of eight under the overlap cap. The fixtures prove the
pool now draws priced evaluated legs, labels judgement instead of
fencing it, and still fences Peter hard rules.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import leg_parity as lp  # noqa: E402
import slip_builder as sb  # noqa: E402

CFG = sb.load_config(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "slips_config.json"))


def category(name):
    return next(c for c in sb.all_categories(CFG) if c["name"] == name)


def line(market, outcome, specifier, market_id, odds, confidence,
         implied, value_edge=None, raw_prob=None, **extra):
    row = {
        "market": market,
        "outcome": outcome,
        "specifier": specifier,
        "market_id": str(market_id),
        "odds": odds,
        "confidence": confidence,
        "raw_prob": confidence if raw_prob is None else raw_prob,
        "implied_prob": implied,
        "value_edge": (confidence - implied
                       if value_edge is None else value_edge),
        "raw_edge": (confidence if raw_prob is None else raw_prob) - implied,
        "combined_score": 60.0,
        "ev_value": round(confidence * odds - 100.0, 3),
        "in_set": True,
    }
    row.update(extra)
    return row


def verdict(eid, audit="SUPPORTED", trigger="NONE", market="Draw No Bet",
            outcome="Home", family="draw_no_bet", odds=1.5,
            confidence=70.0, implied=63.0, evaluated=None,
            league="Premier League", story_disagrees=False,
            story_data=80):
    return {
        "eventId": eid,
        "home": "Home %s" % eid,
        "away": "Away %s" % eid,
        "league": league,
        "level": "Senior",
        "kickoff_wat": "2026-12-24 20:00",
        "verdict": "SELECTION",
        "market": market,
        "outcome": outcome,
        "specifier": "",
        "market_id": "10",
        "market_family": family,
        "odds": odds,
        "raw_prob": confidence,
        "confidence": confidence,
        "c_hat": confidence,
        "confidence_calibrated": confidence,
        "implied_prob": implied,
        "value_edge": confidence - implied,
        "ev_value": round(confidence * odds - 100.0, 3),
        "combined_score": 60.0,
        "thin_data": False,
        "early_pass_done": False,
        "gate_labels": [],
        "ranking_penalty_pts": 0.0,
        "story_disagrees": story_disagrees,
        "story_data_100": story_data,
        "goal_verifier": {
            "action": "KEEP",
            "trigger": trigger,
            "evidence_audit": {"verdict": audit},
        },
        "evaluated_families": evaluated or {},
    }


class TestPricedFamilyPools(unittest.TestCase):
    def test_halves_pool_uses_priced_leg_when_best_line_fails_floor(self):
        verdicts = []
        for eid in range(1, 23):
            failing_best = line(
                "1st Half - Over/Under", "Over 0.5", "total=0.5",
                100 + eid, 1.5, 55.0, 62.0)
            passing_priced = line(
                "2nd Half - Total", "Over 0.5", "total=0.5",
                200 + eid, 1.45, 72.0, 64.0)
            verdicts.append(verdict(eid, evaluated={
                "halves": {
                    "best_line": failing_best,
                    "priced_legs": [passing_priced],
                },
            }))
        pool, counts = sb._family_candidates(
            category("halves_10"), verdicts, verdicts, CFG)
        self.assertEqual(len(pool), 22)
        self.assertEqual(counts["priced_leg_candidates"], 22)
        self.assertEqual(counts["best_line_options"], 22)
        self.assertEqual(counts["priced_leg_options"], 22)
        self.assertTrue(all(
            leg["sourced_from"].startswith("family_priced_line")
            for leg in pool))

    def test_clean_sheet_weak_audit_pool_reaches_priced_count(self):
        verdicts = []
        for eid in range(1, 20):
            clean = line(
                "Clean Sheet - Home", "Yes", "", 300 + eid,
                1.43, 70.0, 65.0)
            verdicts.append(verdict(
                eid, audit="WEAKLY_SUPPORTED", evaluated={
                    "clean_sheet": {"best_line": clean},
                }))
        pool, counts = sb._family_candidates(
            category("clean_sheet"), verdicts, verdicts, CFG)
        self.assertEqual(len(pool), 19)
        self.assertEqual(counts["best_line_candidates"], 19)
        self.assertTrue(all(
            "audit_weakly_supported" in leg.get("gate_labels", [])
            for leg in pool))
        self.assertTrue(all(sb.penalty_pts(leg) > 0 for leg in pool))

    def test_corners_raw_edge_not_in_set_unverifiable_no_lambda(self):
        corners = line(
            "Away Team Total Corners", "Over 2.5", "total=2.5",
            166, 1.36, 68.8, 68.1, value_edge=-9.1,
            raw_prob=68.8, in_set=False)
        corners["ev_value"] = -6.4
        v = verdict(1, audit="UNVERIFIABLE", evaluated={
            "corners": {"best_line": None, "priced_legs": [corners]},
        })
        pool, counts = sb._family_candidates(
            category("corners_10"), [v], [v], CFG)
        self.assertEqual(len(pool), 1, counts)
        leg = pool[0]
        self.assertEqual(leg["raw_edge"], 0.7)
        self.assertFalse(leg["in_set"])
        for label in ("not_in_set", "audit_unverifiable",
                      "corners_lambda_unsourced"):
            self.assertIn(label, leg.get("gate_labels", []))
        self.assertGreater(sb.penalty_pts(leg), 0)

    def test_ev_plus_six_draws_priced_legs_without_audit_m1_fence(self):
        verdicts = []
        for eid in range(1, 7):
            priced = line(
                "Over/Under", "Over 1.5", "total=1.5", 18,
                1.45, 72.0, 64.0)
            verdicts.append(verdict(
                eid, audit="UNVERIFIABLE", trigger="M1",
                confidence=60.0, implied=63.0, evaluated={
                    "totals": {"priced_legs": [priced]},
                }))
        pool = sb._filtered_pool(category("ev_plus_six"), verdicts, CFG)
        self.assertEqual(len(pool), 6)
        self.assertTrue(all(leg["ev_value"] > 0 for leg in pool))
        self.assertTrue(all(
            leg["sourced_from"].startswith("family_priced_line")
            for leg in pool))

    def test_lottery_draws_priced_legs_toward_forty_fixtures(self):
        verdicts = []
        for eid in range(1, 41):
            priced = line(
                "Over/Under", "Over 1.5", "total=1.5", 18,
                1.5, 70.0, 63.0)
            verdicts.append(verdict(
                eid, odds=3.0, confidence=60.0, implied=32.0,
                evaluated={"totals": {"priced_legs": [priced]}}))
        pool = sb._filtered_pool(category("lottery_ticket"), verdicts, CFG)
        self.assertEqual(len(pool), 40)
        self.assertEqual(len({leg["eventId"] for leg in pool}), 40)
        self.assertTrue(all(
            leg["sourced_from"].startswith("family_priced_line")
            for leg in pool))


class TestAdmissionLabelsAndHardRules(unittest.TestCase):
    def test_judgement_labels_admit_and_penalty_rank(self):
        m1 = verdict(1, trigger="M1")
        story_weak = verdict(
            2, audit="UNVERIFIABLE", story_disagrees=True,
            story_data=30)
        corners = verdict(
            3, audit="WEAKLY_SUPPORTED", market="Corners - Over/Under",
            outcome="Over 7.5", family="corners")
        clean_sheet = verdict(
            4, audit="UNVERIFIABLE", market="Clean Sheet - Home",
            outcome="Yes", family="clean_sheet")
        for leg, cat in ((m1, "banker_treble"),
                         (story_weak, "banker_treble"),
                         (corners, "corners_10"),
                         (clean_sheet, "clean_sheet")):
            ok, reasons = sb.slip_admission(leg, CFG, cat)
            self.assertTrue(ok, (cat, reasons))
            self.assertTrue(sb.slip_ranking_labels(leg, CFG, cat))
        self.assertGreater(sb.penalty_pts(m1),
                           sb.penalty_pts(verdict(9)))
        self.assertGreater(sb.penalty_pts(story_weak),
                           sb.penalty_pts(verdict(10)))

    def test_hard_rules_still_fence(self):
        cases = [
            (verdict(1, audit="NOT_SUPPORTED"), "audit_not_supported"),
            (verdict(2, market="Over/Under", outcome="Under 2.5",
                     family="totals"), "under_direction"),
            (verdict(3, market="GG/NG", outcome="No",
                     family="btts"), "under_direction"),
            (verdict(4, market="Both Halves Under X.5", outcome="Yes",
                     family="both_halves"), "under_direction"),
            (verdict(5, league="Simulated Reality League"),
             "srl_simulated"),
        ]
        for leg, reason in cases:
            ok, reasons = sb.slip_admission(leg, CFG, "banker_treble")
            self.assertFalse(ok, (reason, reasons))
            self.assertIn(reason, reasons)

    def test_both_halves_under_no_is_allowed(self):
        leg = verdict(
            1, market="Both Halves Under X.5", outcome="No",
            family="both_halves")
        leg["specifier"] = "total=1.5"
        ok, reasons = sb.slip_admission(leg, CFG, "banker_treble")
        self.assertTrue(ok, reasons)

    def test_parity_direction_and_unverifiable_are_labels(self):
        v = verdict(1, audit="UNVERIFIABLE")
        leg = verdict(1, audit="UNVERIFIABLE", outcome="Away")
        leg["sourced_from"] = "family_priced_line:draw_no_bet"
        record = lp.stamp_parity(leg, v)
        self.assertTrue(record["ok"], record)
        self.assertIn("direction_disagrees_verdict", record["labels"])
        self.assertIn("audit_unverifiable", record["labels"])

        blocked = verdict(1, audit="NOT_SUPPORTED", outcome="Away")
        record = lp.stamp_parity(blocked, verdict(1, audit="NOT_SUPPORTED"))
        self.assertFalse(record["ok"])
        self.assertIn("evidence_floor", record["reasons"])


class TestRankingAndAllocation(unittest.TestCase):
    def test_plain_story_market_preference_is_penalty_not_fence(self):
        plain = verdict(1, value_edge=5.0) if False else verdict(1)
        plain.update({"value_edge": 5.0, "ev_value": 5.0})
        exotic = verdict(
            2, market="Goal Bounds", outcome="2-4",
            family="goal_bounds")
        exotic.update({"value_edge": 6.0, "ev_value": 5.0})
        ranked = sb._rank_edge([exotic, plain])
        self.assertEqual(ranked[0]["eventId"], 1)

        stronger_exotic = dict(exotic, value_edge=8.0)
        ranked = sb._rank_edge([plain, stronger_exotic])
        self.assertEqual(ranked[0]["eventId"], 2)

    def test_double_pick_searches_exact_pair_inside_band(self):
        verdicts = []
        for eid in range(1, 18):
            verdicts.append(verdict(
                eid, odds=1.06, confidence=85.0, implied=92.0))
        verdicts.append(verdict(
            18, odds=1.45, confidence=72.0, implied=64.0))
        verdicts.append(verdict(
            19, odds=1.45, confidence=71.0, implied=64.0))
        legs, qualified, shortfall, _notes = sb._build_accumulate(
            category("steady_2"), verdicts, CFG, verdicts=verdicts)
        self.assertEqual(qualified, 19)
        self.assertEqual({leg["eventId"] for leg in legs}, {18, 19})
        self.assertAlmostEqual(
            legs[0]["odds"] * legs[1]["odds"], 2.1025, places=4)
        self.assertIsNone(shortfall)

    def test_goal_rush_keeps_full_eight_overlap_report_only(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation.
        def legs(ids):
            out = []
            for eid in ids:
                leg = verdict(eid)
                leg["lb_ev"] = 0.0
                out.append(copy.deepcopy(leg))
            return out

        built = {
            "goal_rush": {"legs": legs(range(1, 9))},
            "steady_2": {"legs": legs(range(1, 3))},
            "banker_treble": {"legs": legs(range(1, 4))},
            "single_pick": {"legs": legs([1])},
            "steady_5": {"legs": legs(range(1, 6))},
            "bold_10": {"legs": legs(range(1, 9))},
            "long_50": {"legs": legs(range(1, 9))},
        }
        sb.apply_overlap_cap(built, CFG)
        self.assertEqual(len(built["goal_rush"]["legs"]), 8)
        appearances = {}
        for info in built.values():
            for leg in info["legs"]:
                appearances[leg["eventId"]] = (
                    appearances.get(leg["eventId"], 0) + 1)
        self.assertTrue(any(count > 3 for count in appearances.values()))
        self.assertEqual(
            built["goal_rush"]["overlap_report"]["removals"], 0)

    def test_achieved_shape_renaming(self):
        cases = [
            ("lottery_ticket", 12.5, 20, "Lottery ticket (20 legs)"),
            ("xg_10", 4.0, 3, "xG 10 (3 legs)"),
            ("goal_rush", 2.57, 6, "Goal Rush (6 legs)"),
            ("corners_10", 3.0, 4, "Corners Rush 10 (4 legs)"),
            ("ev_plus_six", 2.46, 3, "EV+ Six (3 legs)"),
            ("clean_sheet", 1.43, 1, "Clean Sheet (1 legs)"),
        ]
        for name, odds, n_legs, expected in cases:
            display, renamed, _note = sb.achieved_display_name(
                name, odds, CFG, n_legs=n_legs)
            self.assertTrue(renamed, name)
            self.assertEqual(display, expected)
        display, renamed, _note = sb.achieved_display_name(
            "steady_2", 1.13, CFG, n_legs=2)
        self.assertTrue(renamed)
        self.assertEqual(display, "Double Pick (achieved 1.13 odds)")


if __name__ == "__main__":
    unittest.main()
