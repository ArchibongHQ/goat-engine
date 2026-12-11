"""Regression tests: 11 Dec 2026 fresh-board checklist 5 FAILs.

acq-count (non-board empty inventory), an-scored-share (D-20 flag),
slip-build ranking (leg value_edge projection), rep-fixtures check 1
(empty-inventory unavailable set), st-story-rules (corners Phase 2
exemption mirror), booker post-verify (category code resolution +
alternative-market legs).
Run (from files/): python3 -m pytest tests/test_checklist_fresh_fails.py
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class T(unittest.TestCase):
    def test_leg_projection_carries_rank_fields(self):
        import build_report
        for f in ("value_edge", "c_hat", "bookAs", "level", "score_breakdown"):
            assert f in build_report._LEG_FIELDS, f
        import slip_builder
        assert "c_hat" in slip_builder.LEG_FIELDS
        assert "value_edge" in slip_builder.LEG_FIELDS


    def test_family_leg_rank_uses_leg_edge_not_verdict(self):
        import run_checklist as rc
        leg = {"sourced_from": "family_best_line:1x2", "value_edge": 3.5,
               "combined_score": 50, "raw_prob": 0.5, "kickoff_wat": "2026-12-11 20:00"}
        verdict = {"value_edge": 23.8, "combined_score": 60}
        key = rc.leg_rank_key("edge", leg, verdict)
        assert key[0] == -3.5
        # Old slip without leg edge: unverifiable, never verdict's number.
        leg2 = dict(leg); leg2.pop("value_edge")
        assert rc.leg_rank_key("edge", leg2, verdict) is None


    def test_corners_phase2_exemption_warns_not_fails(self):
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
        from story_validator import check_story_rules
        v = {"eventId": "sr:match:1", "story": "CORNERS",
             "selection": {"story": "CORNERS", "market": "Team Corners",
                           "line": 2.5, "line_selected": 2.5,
                           "line_distance": 4.5, "step_down_reason": None},
             "legs": [{"story": "CORNERS", "market": "Team Corners", "line": 2.5},
                      {"story": "CORNERS", "market": "Team Corners", "line": 4.5}]}
        fails, warns = check_story_rules([v])
        assert not [f for f in fails if f.startswith(("V-L1", "V-L2"))], fails
        assert [w for w in warns if w.startswith(("V-L1", "V-L2"))], warns
        os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
        fails, _ = check_story_rules([v])
        assert [f for f in fails if f.startswith(("V-L1", "V-L2"))], fails


    def test_verify_booked_codes_category_and_alt_legs(self):
        from engine_selfcheck import verify_booked_codes
        run = tempfile.mkdtemp()
        json.dump({"codes": {"9.59 odds": "ABC123"},
                   "slips": [{"category": "hundred_odds",
                              "display_name": "9.59 odds", "code": "ABC123"}]},
                  open(os.path.join(run, "codes.json"), "w"))
        json.dump({"slips": [{"name": "100 odds", "category": "hundred_odds",
                              "legs": [
                                  {"eventId": "sr:match:1", "market": "1X2",
                                   "outcome": "Home",
                                   "sourced_from": "family_best_line:1x2"},
                                  {"eventId": "sr:match:2", "market": "Over/Under",
                                   "outcome": "Over 1.5",
                                   "sourced_from": "tier1_calibrated_pool"}]}]},
                  open(os.path.join(run, "slips.json"), "w"))
        json.dump([{"eventId": "sr:match:1", "market": "Corners",
                    "outcome": "Over 3.5",
                    "evaluated_families": {"1x2": {"best_line":
                        {"market": "1X2", "outcome": "Home"}}}},
                   {"eventId": "sr:match:2", "market": "Corners",
                    "outcome": "Over 3.5"}],
                  open(os.path.join(run, "verdicts.json"), "w"))
        ok, problems, _ = verify_booked_codes(run, "2026-12-11")
        assert ok, problems


if __name__ == "__main__":
    unittest.main()
