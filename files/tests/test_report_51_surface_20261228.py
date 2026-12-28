"""Report 51 surface tests, lane 4867, 28 December 2026.

Slice F of the 51 live plan: the report shows all 51 slip
categories, booked rows carry code plus exact SportyBet link,
short and empty rows print a plain reason with no link, and
print only and benchmark rows never carry a code or link.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import build_report  # noqa: E402


def slip(category, name, legs=2):
    return {
        "category": category,
        "name": name,
        "legs": [{"eventId": str(i)} for i in range(legs)],
        "leg_summaries": ["Leg %d" % i for i in range(legs)],
        "hit_rate": 0.5,
        "combined_odds": 2.5,
        "empty_reason": None,
        "note": "",
    }


class Report51SurfaceTest(unittest.TestCase):
    def test_contract_is_51_in_layer_order(self):
        contract = build_report.REPORT51_CONTRACT
        self.assertEqual(len(contract), 51)
        layers = [row[2] for row in contract]
        self.assertEqual(layers.count("oracle_native"), 25)
        self.assertEqual(layers.count("goat_core"), 13)
        self.assertEqual(layers.count("goat_optional"), 8)
        self.assertEqual(layers.count("best_40"), 5)
        categories = [row[0] for row in contract]
        self.assertEqual(len(set(categories)), 51)
        self.assertEqual(categories[0], "STATS_BEST")
        self.assertIn("NONSENIOR", categories)
        self.assertIn("nonsenior", categories)
        self.assertEqual(categories[-1], "arbiter_best_40")

    def test_missing_categories_fill_empty_with_reason_no_link(self):
        rows = build_report.ensure_report51_slips(
            [slip("three_odds", "3 odds")])
        self.assertEqual(len(rows), 51)
        html = build_report.slip_table(
            rows, {"3 odds": "ABC123"}, display={})
        self.assertIn("Stats Best 40", html)
        self.assertIn("Oracle only Best 40", html)
        self.assertIn("Arbiter Best 40", html)
        self.assertIn("shareCode=ABC123", html)
        self.assertEqual(html.count("shareCode=ABC123"), 2)
        self.assertIn("No code", html)

    def test_booked_oracle_and_best40_rows_link_exact(self):
        rows = build_report.ensure_report51_slips([
            slip("STATS_CORNERS", "Stats: Corners"),
            slip("oracle_best_40", "Oracle only Best 40", legs=40),
            slip("agreement_best_40",
                 "Oracle and GOAT Agreement 40", legs=3),
        ])
        html = build_report.slip_table(rows, {
            "Stats: Corners": "COR111",
            "Oracle only Best 40": "ORA222",
            "Oracle and GOAT Agreement 40": "AGR333",
        }, display={})
        for code in ("COR111", "ORA222", "AGR333"):
            self.assertIn(
                "https://www.sportybet.com/ng/?shareCode=" + code,
                html)

    def test_print_only_and_benchmark_planted_code_never_links(self):
        rows = build_report.ensure_report51_slips([
            slip("NONSENIOR", "Women's, youth & reserve"),
            slip("TOP39_PRICE_ONLY", "Top best 40 (price only)"),
        ])
        html = build_report.slip_table(rows, {
            "Women's, youth & reserve": "NON111",
            "Top best 40 (price only)": "TOP222",
            "NONSENIOR": "NON111",
            "TOP39_PRICE_ONLY": "TOP222",
        }, display={}, booked_entries=[
            {"category": "NONSENIOR", "code": "NON111", "legs": 2},
            {"category": "TOP39_PRICE_ONLY", "code": "TOP222",
             "legs": 2},
        ])
        self.assertNotIn("NON111", html)
        self.assertNotIn("TOP222", html)
        self.assertNotIn("shareCode=", html)
        self.assertIn("Print only", html)
        self.assertIn("benchmark", html.lower())

    def test_alias_row_keeps_canonical_code_and_link(self):
        rows = build_report.ensure_report51_slips([
            slip("lottery_ticket", "Lottery ticket", legs=40),
            slip("arbiter_best_40", "Arbiter Best 40", legs=40),
        ])
        html = build_report.slip_table(
            rows, {"Lottery ticket": "LOT111"}, display={},
            booked_entries=[
                {"category": "lottery_ticket", "code": "LOT111",
                 "legs": 40,
                 "alias_categories": ["arbiter_best_40"]},
                {"category": "arbiter_best_40", "code": "LOT111",
                 "legs": 40, "code_claim": False,
                 "alias_of": "lottery_ticket",
                 "alias_disclosure": "Identical leg set as "
                                     "Lottery ticket."},
            ])
        self.assertIn("shareCode=LOT111", html)
        self.assertIn("Identical leg set", html)

    def test_unknown_kept_duplicate_named_once_hostile_safe(self):
        rows = build_report.ensure_report51_slips([
            slip("three_odds", "3 odds"),
            slip("three_odds", "3 odds again"),
            slip("mystery_slip", "<script>alert(1)</script>"),
            {"category": ["bad"], "name": "x" * 5000},
            "not a row",
            None,
        ])
        categories = [row["category"] for row in rows]
        self.assertEqual(categories.count("three_odds"), 1)
        self.assertIn("mystery_slip", categories)
        html = build_report.slip_table(rows, {}, display={})
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("x" * 500, html)
        self.assertIn("duplicate", html.lower())

    def test_non_list_slips_still_shows_51(self):
        for bad in (None, "junk", 42, {"category": "three_odds"}):
            rows = build_report.ensure_report51_slips(bad)
            self.assertEqual(len(rows), 51)


if __name__ == "__main__":
    unittest.main()
