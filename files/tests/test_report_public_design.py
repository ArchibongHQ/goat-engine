import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import build_fixtures_file
import build_report


def slip():
    return {
        "name": "Single Pick",
        "category": "single_pick",
        "legs": [{
            "eventId": "sr:match:1",
            "home": "Home",
            "away": "Away",
            "market": "Over/Under",
            "outcome": "Over 1.5",
            "specifier": "1.5",
            "odds": 1.50,
            "confidence": 70.0,
        }],
        "leg_summaries": ["Home v Away, Over 1.5 at 1.50"],
        "combined_odds": 1.50,
        "hit_rate": 0.70,
        "note": "",
        "empty_reason": "",
    }


def verdict():
    return {
        "eventId": "sr:match:1",
        "home": "Home",
        "away": "Away",
        "league": "Test League",
        "kickoff_wat": "2026-12-20 20:00",
        "verdict": "SELECTION",
        "market": "Over/Under",
        "outcome": "Over 1.5",
        "specifier": "1.5",
        "odds": 1.50,
        "confidence": 70.0,
        "value_edge": 3.0,
        "rationale": "The home side creates steady chances.",
        "level": "Senior",
    }


class PublicReportDesignTests(unittest.TestCase):
    def test_slip_cards_have_copy_ready_code_before_legs(self):
        html = build_report.slip_table(
            [slip()], {"Single Pick": "ABC123"}, display={})
        self.assertIn("class='slips'", html)
        self.assertIn("class='slip reveal'", html)
        self.assertIn("data-copy='ABC123'", html)
        self.assertIn("Copy code", html)
        self.assertIn("Load: https://www.sportybet.com/ng/?shareCode=ABC123", html)
        self.assertLess(html.index("ABC123"), html.index("Legs (1)"))

    def test_fixture_card_final_pick_before_hidden_reasoning(self):
        html = build_report.fixture_card(
            1, verdict(), {}, None, membership={})
        self.assertIn("class='fixture reveal'", html)
        self.assertIn("<small>Final pick</small>", html)
        self.assertLess(
            html.index("Final pick"),
            html.index("<summary>Why this pick</summary>"))
        self.assertLess(
            html.index("Final pick"),
            html.index("The home side creates steady chances."))

    def test_all_fixtures_summary_before_cards_and_final_pick_first(self):
        fixture = {
            "eventId": "sr:match:1",
            "home": "Home",
            "away": "Away",
            "league": "Test League",
            "ko": "2026-12-20 20:00",
        }
        context = {
            "events": {"sr:match:1": {}},
            "verdicts": {"sr:match:1": verdict()},
            "enrich": {},
            "msport": {},
            "fd_blocks": {},
            "derived": {},
            "team_news": {},
            "fotmob_count": 0,
            "excluded": [],
        }
        html, stats = build_fixtures_file.render(
            build_report, [fixture], context,
            "2026-12-20", "2026-12-20 18:00 WAT")
        self.assertEqual(stats["fixtures"], 1)
        self.assertLess(html.index("id='summary'"), html.index("id='fixtures'"))
        self.assertLess(html.index("Final pick"), html.index("Fixture data"))
        self.assertIn("id='pauseMotion'", html)
        self.assertIn("Pause motion", html)
        self.assertIn("IntersectionObserver", html)
        self.assertIn("body.paused", html)
        self.assertNotIn("\u2014", html)
        self.assertNotIn("\u2013", html)

    def test_brand_and_motion_contract(self):
        self.assertIn("--black:#05070a", build_report.CSS)
        self.assertIn("--sky:#2e96ff", build_report.CSS)
        self.assertIn("--white:#fff", build_report.CSS)
        self.assertIn("animation:rise", build_report.CSS)
        self.assertIn("prefers-reduced-motion", build_report.CSS)
        hero = build_report.public_hero(
            "Title", "Intro", ["Sunday 20 December 2026"])
        self.assertIn("aria-pressed='false'", hero)
        self.assertIn("Pause motion", hero)


if __name__ == "__main__":
    unittest.main()
