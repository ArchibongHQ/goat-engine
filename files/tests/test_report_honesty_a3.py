"""A3/A4/C1/C2/D4/D5 report honesty tests (18 Dec 2026 audit).

Stubs slip_builder/booking_links so build_report imports in staging
without the rest of the engine. Run from a3-report/:
  python3 -m unittest tests.test_report_honesty_a3 -v
"""
import importlib.util
import os
import sys
import types
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location(
    "build_report", os.path.join(HERE, "build_report.py"))
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


def pick(home, conf=70.0, odds=1.5, edge=2.0, ev=5.0, **kw):
    v = {"eventId": "sr:match:" + home, "home": home, "away": "Away",
         "league": "League", "kickoff_wat": "2026-12-18 20:00",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Over 1.5", "specifier": "total=1.5",
         "odds": odds, "confidence": conf, "implied_prob": conf - edge,
         "value_edge": edge, "ev_value": ev, "lb_ev": -0.18,
         "lb_chance": 0.55, "slip_eligible": True, "thin_data": False,
         "xg_kind": "none", "xg_source": "none", "rationale": "r",
         "goal_verifier": {"evidence_audit": {"verdict": "SUPPORTED"}}}
    v.update(kw)
    return v


BOARD = [
    pick("ThinBest", conf=60.0, odds=5.0, edge=38.0, ev=190.0,
         thin_data=True, data_score_published=33.0),
    pick("NotSupported", conf=95.0, edge=20.0, ev=50.0,
         goal_verifier={"evidence_audit": {"verdict": "NOT_SUPPORTED"}}),
    pick("Ineligible", conf=94.0, edge=19.0, ev=49.0,
         slip_eligible=False),
    pick("CleanA", conf=80.0, edge=3.0, ev=10.0),
    pick("CleanB", conf=75.0, edge=9.0, ev=-4.9),
    pick("CleanC", conf=72.0, edge=1.0, ev=2.0, xg_kind="real",
         xg_source="fotmob", xg_label="xG real (source fotmob)"),
    {"eventId": "sr:match:nb", "home": "NoBet", "away": "Away",
     "league": "League", "kickoff_wat": "2026-12-18 21:00",
     "verdict": "NO_BET", "market": None, "outcome": None,
     "no_bet_reason_code": "nonsenior_thin"},
]


class TestHeadlinePool(unittest.TestCase):
    def test_pool_excludes_thin_not_supported_ineligible(self):
        homes = [v["home"] for v in br.headline_pool(BOARD)]
        self.assertEqual(homes, ["CleanA", "CleanB", "CleanC"])

    def test_strongest_best_value_top10_from_pool(self):
        h = br.headline_picks(BOARD)
        self.assertEqual(h["strongest"][0]["home"], "CleanA")
        # Best value is by EV, not edge: CleanB has the bigger edge
        # but negative EV, so it must not be crowned.
        self.assertEqual(h["best_value"]["home"], "CleanA")
        self.assertEqual([v["home"] for v in h["top10"]],
                         ["CleanB", "CleanA", "CleanC"])
        self.assertEqual(h["excluded"],
                         {"thin": 1, "not_supported": 1,
                          "slip_ineligible": 1, "no_gate_proof": 0})

    def test_dashboard_ev_headline_and_edge_line(self):
        html = br.dashboard_honesty_html(BOARD)
        # Test-change-reason: dashboard now uses plain words and
        # headings carry the true count, never Strongest 5 for 3.
        self.assertIn("Picks priced better than fair value: 6 of 6", html)
        self.assertIn("A better price can still lose", html)
        self.assertIn("Strongest 3", html)
        self.assertIn("Best value picks (3)", html)
        self.assertNotIn("Strongest 5", html)
        self.assertNotIn("Top 10", html)
        self.assertNotIn("ThinBest", html)
        self.assertNotIn("NotSupported", html)
        for label in ("AGREE", "MODIFY"):
            self.assertNotIn(label, html)


class TestCoverageManifest(unittest.TestCase):
    COV = {"events_after_filters": 158, "odds_present_share": 1.0,
           "stats_present_share": 1.0, "xg_share": 0.0,
           "weather_share": 0.6582, "elo_share": 0.3228,
           "leagues_total": 63, "per_source_failures": {"fotmob": 1}}
    CENSUS = {"markets_scored": 8161, "markets_offered": 23915,
              "scored_share": 8161 / 23915, "floor": 0.95}

    def test_manifest_denominators(self):
        m = br.coverage_manifest(self.COV, self.CENSUS, BOARD)
        text = br.coverage_manifest_text(m)
        self.assertIn("8,161 of 23,915 markets offered", text)
        self.assertIn("34.1%", text)
        self.assertIn("expected goals data 0.0% of 158 fixtures", text)
        self.assertIn("weather 65.8% of 158 fixtures", text)
        self.assertIn("team strength ratings 32.3% of 158 fixtures", text)

    def test_notes_same_source_and_formulas(self):
        m = br.coverage_manifest(self.COV, self.CENSUS, BOARD)
        html = br.notes_html(m, BOARD, notes=["run note"])
        self.assertIn(br.coverage_manifest_text(m), html)
        self.assertNotIn("26.7%", html)
        self.assertIn("de-vigged fair", html)
        self.assertIn("EV (points per 100 staked)", html)
        self.assertIn("lower-bound EV", html)
        # No-bet rule text must not claim the contradicted rule.
        self.assertNotIn("at least 5 points below", html)
        self.assertIn("not by itself a no-bet rule", html)
        self.assertIn("nonsenior_thin", html)


class TestFixtureCard(unittest.TestCase):
    SLIPS = [{"name": "Steady 5", "legs": [
        {"eventId": "sr:match:CleanA", "market": "Over/Under",
         "outcome": "Over 1.5", "specifier": "total=1.5", "odds": 1.5},
        {"eventId": "sr:match:CleanB", "market": "Corners",
         "outcome": "Over 8.5", "specifier": "total=8.5", "odds": 1.8}]}]

    def card(self, v):
        return br.fixture_card(1, v, {}, None,
                               membership=br.slip_membership(self.SLIPS))

    def test_ev_lb_goals_only_and_slips(self):
        html = self.card(BOARD[3])  # CleanA, xG none
        self.assertIn("Value margin +20.0", html)
        self.assertIn("Cautious value margin -18.0", html)
        self.assertIn("Not publicly available weight 0.00", html)  # canonical label, parity
        self.assertIn("In slips: Steady 5", html)

    def test_alt_leg_printed_against_board_pick(self):
        html = self.card(BOARD[4])  # CleanB, slip leg is Corners
        self.assertIn("Board pick:", html)
        self.assertIn("Slip leg in Steady 5: Corners", html)
        self.assertIn("different from the board pick", html)

    def test_slip_card_prints_board_pick_beside_alt_leg(self):
        # B2: disclosure on the fixture card is not enough. The slip
        # card itself must name the board pick beside every leg that
        # differs from it, and stay silent on legs that match.
        slip = {"name": "Goal Rush", "category": "goal_rush",
                "note": "", "combined_odds": 2.7, "hit_rate": 0.4,
                "legs": [
                    {"eventId": "sr:match:CleanA",
                     "market": "Over/Under", "outcome": "Over 1.5",
                     "specifier": "total=1.5", "odds": 1.5},
                    {"eventId": "sr:match:CleanB",
                     "market": "Corners", "outcome": "Over 8.5",
                     "specifier": "total=8.5", "odds": 1.8}],
                "leg_summaries": [
                    "CleanA v Away, Over/Under Over 1.5 @ 1.50 (80%)",
                    "CleanB v Away, Corners Over 8.5 @ 1.80 (75%)"]}
        html = br.slip_table([slip], {}, display={}, verdicts=BOARD)
        self.assertEqual(html.count("Board pick:"), 1)
        self.assertIn("Board pick: Over/Under Over 1.5 (total=1.5)",
                      html)
        self.assertIn("different from this slip leg", html)

    def test_thin_speculative_and_real_xg_no_goals_only(self):
        self.assertIn("Thin data: analysis only, not for slips",
                      self.card(BOARD[0]))
        self.assertNotIn("Goals data only", self.card(BOARD[5]))

    def test_no_slips_says_so(self):
        self.assertIn("In slips: none", self.card(BOARD[5]))


class TestOddsAge(unittest.TestCase):
    def test_stale_disclosure(self):
        vs = [pick("A", odds_retrieved_at="2026-12-18T01:05:32Z"),
              pick("B", odds_retrieved_at="2026-12-18T01:05:36Z")]
        now = datetime(2026, 12, 18, 5, 28, tzinfo=timezone.utc)
        line = br.odds_age_line(vs, [], now=now)
        self.assertIn("4h 22m", line)
        self.assertIn("over 4 hours old", line)
        self.assertIn("Booking checks live odds again", line)

    def test_missing_time_disclosed_not_invented(self):
        line = br.odds_age_line([pick("A")], [],
                                now=datetime(2026, 12, 18,
                                             tzinfo=timezone.utc))
        self.assertIn("not recorded", line)


if __name__ == "__main__":
    unittest.main()
