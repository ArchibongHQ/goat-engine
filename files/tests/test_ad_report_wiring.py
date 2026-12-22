"""A-D report wiring: build_report uses slip_eligibility v2 and
renders eligibility/honesty/coverage/family-distribution sections."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build_report


def _verdict(i, family="1x2"):
    return {"eventId": f"sr:match:{i}", "home": f"H{i}", "away": f"A{i}",
            "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
            "market_family": family, "odds": 1.5, "confidence": 70.0,
            "implied_prob": 66.7, "value_edge": 3.3,
            "score_breakdown": {"data": 80}, "previews_found": 5,
            "evaluated_families": {"1x2": {"best_line": {}}}}


class TestAdWiringSection(unittest.TestCase):
    def test_section_renders_all_blocks(self):
        verdicts = [_verdict(1), _verdict(2, "corners")]
        slips = [{"name": "Defensible 10", "category": "defensible_10",
                  "legs": [{"eventId": "sr:match:1"}],
                  "combined_odds": 1.5}]
        events = [{"eventId": "sr:match:1",
                   "odds": {"retrieved_at": "2026-12-11T08:36:00+00:00",
                            "markets": [{"name": "1X2", "status": 0},
                                        {"name": "Corners - Over/Under",
                                         "status": 0}]}}]
        build_report.LAST_ELIGIBILITY_LINES = [
            "Slip eligibility: 2 eligible, 0 ineligible"]
        html = build_report.ad_wiring_section(verdicts, slips, events)
        for needle in ("Slip eligibility", "2 eligible",
                       
                       "Board honesty", "Coherence:", "Odds retrieved:",
                       "Defensible 10: 1 legs",
                       "Market pricing coverage",
                       "Data lines:", "Per-fixture data lines (2)",
                       # Test-change-reason: Q15 coverage tier
                       # replaces the Data score headline. Rich
                       # preview data with a Data 80 score reads
                       # partial, not thin, when xG and Elo are
                       # missing, and quality caps at 65, so the
                       # fixture renders capped, never as 80.
                       "Coverage tier: partial",
                       "Quality 65 (capped: core input missing)",
                       "previews 5"):
            self.assertIn(needle, html)

    def test_build_slips_populates_eligibility_lines(self):
        # Regression: PR169 rendered the section but build_slips never
        # called build_slips_v2, so LAST_ELIGIBILITY_LINES stayed empty
        # and the board printed "summary unavailable".
        build_report.LAST_ELIGIBILITY_LINES = []
        verdicts = [_verdict(1), _verdict(2)]
        for v in verdicts:
            v["kickoff_wat"] = "2026-12-11 20:00"
        build_report.build_slips(verdicts, {"date": "2026-12-11"})
        self.assertTrue(build_report.LAST_ELIGIBILITY_LINES)
        self.assertIn("Slip eligibility:",
                      build_report.LAST_ELIGIBILITY_LINES[0])
        html = build_report.ad_wiring_section(verdicts, [], [])
        self.assertNotIn("summary unavailable", html)

    def test_section_fail_open_empty(self):
        build_report.LAST_ELIGIBILITY_LINES = []
        html = build_report.ad_wiring_section([], [], [])
        self.assertIn("unavailable", html)


if __name__ == "__main__":
    unittest.main()
