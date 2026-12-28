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

    def _alias_html(self, code):
        slips = [slip("Arbiter Best 40", "arbiter_best_40")]
        entries = [{
            "category": "arbiter_best_40", "code": code,
            "code_claim": False, "alias_of": "lottery_ticket",
            "alias_disclosure": "Identical leg set as Lottery ticket.",
            "legs": 2, "combined_odds": 2.5,
        }]
        return build_report.slip_table(
            slips, {}, display={}, booked_entries=entries)

    def _basket_html(self, codes):
        slips = [slip("Singles Basket", "singles_basket", legs=3)]
        entries = [{
            "category": "singles_basket_%d" % (i + 1), "code": code,
            "code_claim": False, "alias_of": "single_pick",
            "alias_disclosure": "Same single.",
            "legs": 1, "combined_odds": 1.9,
        } for i, code in enumerate(codes)]
        return build_report.slip_table(
            slips, {}, display={}, booked_entries=entries)

    def test_corrupt_alias_code_never_crashes_or_links(self):
        # Lane 4699 blocker 1: one corrupt alias code must not
        # kill the whole report table.
        for bad in ('"><script>x</script>', "EVIL?shareCode=HACK1",
                    "AB1", "BAD CODE!"):
            html = self._alias_html(bad)
            self.assertIn("Identical leg set as Lottery ticket.", html)
            self.assertNotIn("shareCode=", html, bad)
            self.assertNotIn(bad, html, bad)
            self.assertIn("not a valid booking code", html, bad)

    def test_corrupt_basket_alias_code_never_crashes_or_links(self):
        html = self._basket_html(["BAD CODE!"])
        self.assertNotIn("shareCode=", html)
        self.assertNotIn("BAD CODE!", html)
        self.assertIn("not a valid booking code", html)

    def test_mixed_alias_codes_keep_valid_link(self):
        html = self._alias_html("GOOD11, AB1")
        self.assertIn("shareCode=GOOD11", html)
        self.assertIn("data-copy='GOOD11'", html)
        self.assertIn("not a valid booking code", html)

    def test_basket_alias_duplicates_render_once(self):
        # Lane 4699 blocker 2: one exact code, one claim.
        html = self._basket_html(["SAME11", "SAME11", "SAME11"])
        self.assertEqual(html.count("shareCode=SAME11"), 2)
        self.assertEqual(html.count("data-copy='SAME11'"), 1)
        self.assertIn("<b>1</b>", html)
        self.assertNotIn("<b>3</b>", html)

    def test_alias_case_variant_duplicates_render_once(self):
        # Lane 4724 blocker: same code in two cases is one code,
        # first spelling kept, one anchor, one copy button.
        html = self._alias_html("AAA111, aaa111, AaA111")
        self.assertEqual(html.count("shareCode=AAA111"), 2)
        self.assertNotIn("shareCode=aaa111", html)
        self.assertNotIn("shareCode=AaA111", html)
        self.assertEqual(html.count("data-copy='AAA111'"), 1)
        self.assertIn("SportyBet code: AAA111", html)

    def test_basket_case_variant_duplicates_render_once(self):
        html = self._basket_html(["SAME11", "same11", "Same11"])
        self.assertEqual(html.count("shareCode=SAME11"), 2)
        self.assertNotIn("shareCode=same11", html)
        self.assertNotIn("shareCode=Same11", html)
        self.assertEqual(html.count("data-copy='SAME11'"), 1)
        self.assertIn("<b>1</b>", html)
        self.assertNotIn("<b>3</b>", html)

    def test_case_variant_first_spelling_and_order_kept(self):
        html = self._alias_html("bbb222, AAA111, BBB222")
        self.assertIn("shareCode=bbb222", html)
        self.assertNotIn("shareCode=BBB222", html)
        self.assertLess(html.index("shareCode=bbb222"),
                        html.index("shareCode=AAA111"))


    def test_booked_card_case_variant_duplicates_render_once(self):
        # Lane 4737 blocker: non-alias booked path, same code in
        # two cases is one code, one link, one copy button.
        slips = [slip("Steady 5", "steady_5")]
        html = build_report.slip_table(
            slips, {"Steady 5": "AAA111, aaa111"}, display={})
        self.assertEqual(html.count("shareCode=AAA111"), 2)
        self.assertNotIn("shareCode=aaa111", html)
        self.assertEqual(html.count("data-copy='AAA111'"), 1)
        self.assertNotIn("data-copy='aaa111'", html)

    def test_booked_card_exact_duplicates_render_once(self):
        slips = [slip("Steady 5", "steady_5")]
        html = build_report.slip_table(
            slips, {"Steady 5": "AAA111, AAA111"}, display={})
        self.assertEqual(html.count("shareCode=AAA111"), 2)
        self.assertEqual(html.count("data-copy='AAA111'"), 1)

    def test_booked_entry_case_variant_duplicates_render_once(self):
        slips = [slip("Steady 5", "steady_5")]
        entries = [{
            "category": "steady_5", "code": "AAA111, aaa111",
            "legs": 2, "combined_odds": 2.5,
        }]
        html = build_report.slip_table(
            slips, {"Steady 5": "AAA111"}, display={},
            booked_entries=entries)
        self.assertEqual(html.count("shareCode=AAA111"), 2)
        self.assertNotIn("shareCode=aaa111", html)
        self.assertEqual(html.count("data-copy='AAA111'"), 1)

    def test_numbered_basket_case_variant_duplicates_render_once(self):
        slips = [slip("Singles Basket", "singles_basket", legs=2)]
        codes = {"Singles Basket 1": "SAME11",
                 "Singles Basket 2": "same11"}
        html = build_report.slip_table(slips, codes, display={})
        self.assertEqual(html.count("shareCode=SAME11"), 2)
        self.assertNotIn("shareCode=same11", html)
        self.assertEqual(html.count("data-copy='SAME11'"), 1)
        self.assertIn("<b>1</b>", html)

    def test_split_codes_dedupes_case_insensitively(self):
        # Root fix: every split_codes caller (report links, copy
        # buttons, basket metric, telegram, whatsapp, feeling
        # lucky) sees one code once, first spelling and order.
        split = build_report.booking_links.split_codes
        self.assertEqual(split("AAA111, aaa111, BBB222, AAA111"),
                         ["AAA111", "BBB222"])
        self.assertEqual(split("bbb222, AAA111, BBB222"),
                         ["bbb222", "AAA111"])
        self.assertEqual(split(""), [])
        self.assertEqual(split(None), [])
        self.assertEqual(split("AAA111, AAA112"),
                         ["AAA111", "AAA112"])


if __name__ == "__main__":
    unittest.main()
