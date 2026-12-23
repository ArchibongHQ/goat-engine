"""Slip structure under strategy slips (17 Dec 2026).

Test-change-reason: Tier 1 calibrated pool, composite and Top 5
structure tests encoded the retired board. Band, family and
guardrail behaviour is covered in test_strategy_slips.py; this file
pins structure: order, bands, family definitions, rename.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder as sb


def make_verdict(i, market="Over/Under", outcome="Over 1.5", odds=1.30,
                 raw_prob=70.0, combined=60.0, edge=5.0, thin=False,
                 early=False, action="KEEP", audit="SUPPORTED",
                 agree=True, kickoff="12:00"):
    """One synthetic supported, eligible verdict (shared helper).

    Restored after the strategy-slips rewrite of this file dropped
    it and broke test_ne27_report_codes at import. Kickoff is a
    future date so date-reading gates do not rot it.
    """
    gv = {
        "action": action,
        "agreement": {"agree": agree, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": raw_prob},
        "reason": "no strong disagreement",
        "swap": None,
    }
    return {
        "eventId": "sr:match:900000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2027-12-02 %s:00+01:00" % kickoff,
        "verdict": "SELECTION", "market": market, "outcome": outcome,
        "odds": odds, "raw_prob": raw_prob, "combined_score": combined,
        "confidence": 92, "c_hat": 92.0, "lb_ev": 0.05,
        "ev_value": round(92.0 * odds - 100.0, 1),
        # Option A fence (17 Dec 2026): de-vigged implied near
        # confidence and story proof on the synthetic selection.
        "implied_prob": 84.0,
        "story_pick": {"market": market, "outcome": outcome},
        "story_disagrees": False,
        "score_breakdown": {"edge": edge, "confidence": 65, "data": 70,
                            "lowvar": 85, "news": 70, "total": combined},
        "value_edge": edge, "thin_data": thin, "early_pass_done": early,
        "pivoted": False, "specifier": "total=1.5",
        "goal_verifier": gv,
    }

class TestStructure(unittest.TestCase):
    def setUp(self):
        self.cfg = sb.load_config()
        self.cats = {c["name"]: c for c in self.cfg["categories"]}

    def test_board_order_matches_approved(self):
        self.assertEqual(self.cfg["global"]["board_order"],
                         self.cfg["approved_slips"])

    def test_bands(self):
        # Test-change-reason: Steady 2 is exactly 2 legs (18 Dec
        # 2026 audit), so min_legs and cap are both 2.
        want = {"steady_2": (2.0, 3.0, 2, 2),
                "steady_5": (5.0, 10.0, 5, 8),
                "bold_10": (10.0, 20.0, 8, 12),
                "bold_20": (20.0, 50.0, 10, 16),
                "long_50": (50.0, 100.0, 14, 20),
                "long_100": (100.0, None, 18, 30)}
        for name, (floor, ceil, min_legs, cap) in want.items():
            b = self.cats[name]["build"]
            self.assertEqual(b["target"], floor, name)
            self.assertEqual(b["ceiling"], ceil, name)
            self.assertEqual(b["min_legs"], min_legs, name)
            self.assertEqual(b["cap"], cap, name)
            self.assertTrue(b["exclude_thin_data"], name)
        self.assertEqual(self.cats["steady_2"]["build"]["exact_legs"], 2)
        self.assertEqual(self.cats["steady_2"]["max_legs"], 2)

    def test_family_definitions(self):
        self.assertEqual(self.cats["corners_10"]["build"]["family"],
                         "corners")
        self.assertEqual(self.cats["halves_10"]["build"]["family"],
                         "halves_goals")
        self.assertEqual(self.cats["clean_sheet"]["build"]["family"],
                         "clean_sheet")
        self.assertEqual(self.cats["goal_rush"]["build"]["n"], 8)

    def test_overnight_early_pass(self):
        self.assertEqual(self.cats["overnight"].get("source"),
                         "early_pass")
        self.assertTrue(self.cats["overnight"].get("never_rebook"))

    def test_rename_achieved(self):
        disp, renamed, _ = sb.achieved_display_name(
            "long_50", 4.73, self.cfg, n_legs=6)
        self.assertTrue(renamed)
        self.assertEqual(disp, "Long 50 (achieved 4.73 odds)")
        disp, renamed, _ = sb.achieved_display_name(
            "corners_10", 9.0, self.cfg, n_legs=4)
        # Display renamed Corners Rush 10 on 23 Dec 2026.
        self.assertEqual(disp, "Corners Rush 10 (4 legs)")

    def test_overlap_cap_config(self):
        self.assertEqual(
            self.cfg["global"]["overlap_cap"]["cap"], 3)

if __name__ == "__main__":
    unittest.main()
