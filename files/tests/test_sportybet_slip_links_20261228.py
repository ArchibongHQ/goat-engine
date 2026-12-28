"""Report board SportyBet links for every slip category.

Peter, 28 December 2026: report board carries SportyBet slip
links users can click to book, all slip categories. Exact code
only, verified booking_links URL shape, cancelled never linked,
empty never invented.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import build_report  # noqa: E402

NAMES_51 = [
    "Stats Best 40", "Stats Best 40 Top 5", "Stats Best 40 Top 10",
    "Stats Goals", "Both teams to score", "Stats Team goals",
    "Stats Result and handicap", "Stats Halves", "Stats Correct score",
    "Stats Corners", "Stats Cards", "Stats Shots", "Stats Fouls",
    "Stats Offsides", "Stats Player shots", "Over 1.5 goals ladder",
    "Over 2.5 goals ladder", "Either team to win a half ladder",
    "Top 20", "100 odds target", "1000 odds target",
    "Morning kickoffs", "Evening kickoffs",
    "Women youth and reserve", "Top best 40 price only",
    "3 odds", "Lottery ticket", "Double Pick", "Steady 5",
    "Bold 10", "Bold 20", "Long 50", "Long 100+", "Goal Rush",
    "Corners Rush 10", "Banker Treble", "Single Pick",
    "Singles Basket", "3.0 Odds Enhanced", "Halves 10",
    "Value Picks", "Clean Sheet", "EV+ Six", "xG 10",
    "NONSENIOR", "Overnight", "Oracle only Best 40",
    "GOAT only Best 40", "Oracle and GOAT Best 40",
    "Oracle and GOAT Agreement 40", "Arbiter Best 40",
]


def slip(name, category=None, legs=2):
    return {"name": name, "category": category or name.lower().replace(
        " ", "_"), "legs": list(range(legs)),
        "combined_odds": 2.5, "hit_rate": 0.4, "note": "",
        "leg_summaries": []}


class SportyBetSlipLinksTest(unittest.TestCase):
    def test_every_category_card_links_exact_code(self):
        slips = [slip(name) for name in NAMES_51]
        codes = {name: "C%05d" % i for i, name in enumerate(NAMES_51)}
        html = build_report.slip_table(slips, codes, display={})
        for i, name in enumerate(NAMES_51):
            code = "C%05d" % i
            self.assertIn(
                '<a href="https://www.sportybet.com/ng/?shareCode=%s">'
                "Load: https://www.sportybet.com/ng/?shareCode=%s</a>"
                % (code, code), html, name)
            self.assertIn("data-copy='%s'" % code, html, name)

    def test_alias_card_links_canonical_exact_code(self):
        slips = [slip("Arbiter Best 40", "arbiter_best_40")]
        entries = [{
            "category": "arbiter_best_40", "code": "ALIAS1",
            "code_claim": False, "alias_of": "lottery_ticket",
            "alias_disclosure": "Identical leg set as Lottery ticket.",
            "legs": 2, "combined_odds": 2.5,
        }]
        html = build_report.slip_table(
            slips, {}, display={}, booked_entries=entries)
        self.assertIn("Identical leg set as Lottery ticket.", html)
        self.assertIn("SportyBet code: ALIAS1", html)
        self.assertIn(
            '<a href="https://www.sportybet.com/ng/?shareCode=ALIAS1">',
            html)
        self.assertIn("data-copy='ALIAS1'", html)

    def test_empty_and_cancelled_never_linked(self):
        slips = [slip("Empty Cat", "empty_cat", legs=0),
                 slip("Gone Cat", "gone_cat")]
        html = build_report.slip_table(
            slips, {"Gone Cat": "OLD123"}, display={},
            cancelled_codes=["OLD123"])
        self.assertNotIn("shareCode=", html)


if __name__ == "__main__":
    unittest.main()
