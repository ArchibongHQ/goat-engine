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

    def test_former_print_only_booked_code_links(self):
        # Test-change-reason: Peter, 1 Jan 2027, both rows book
        # with exact reload and carry code and link.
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
        self.assertIn("shareCode=NON111", html)
        self.assertIn("shareCode=TOP222", html)
        self.assertNotIn("Print only. No code", html)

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


class Report51FixTest(unittest.TestCase):
    """Lane 4895: the six lane 4891 blocker classes."""

    def test_numeric_index_code_lands_on_recorded_slip_only(self):
        rows = build_report.ensure_report51_slips(
            [slip("three_odds", "3 odds")])
        html = build_report.slip_table(
            rows, {"1": "IDX111"}, display={})
        self.assertIn("shareCode=IDX111", html)
        self.assertLess(html.index("3 odds"),
                        html.index("shareCode=IDX111"))
        filled = [row for row in rows
                  if row["category"] == "STATS_BEST"][0]
        self.assertTrue(filled["report51_filled"])
        # A filled row carries no code from name or booked entry.
        html = build_report.slip_table(rows, {
            "Stats Best 40": "FIL111", "3 odds": "ABC123"},
            display={}, booked_entries=[
                {"category": "STATS_BEST", "code": "FIL111",
                 "legs": 40}])
        self.assertNotIn("FIL111", html)
        self.assertIn("shareCode=ABC123", html)

    def test_benchmark_same_code_eligible_alias_keeps_link(self):
        rows = build_report.ensure_report51_slips([
            slip("lottery_ticket", "Lottery ticket", legs=40),
            slip("TOP39_PRICE_ONLY", "Top best 40 (price only)",
                 legs=40),
        ])
        html = build_report.slip_table(
            rows, {"Lottery ticket": "SAM111"}, display={},
            booked_entries=[
                {"category": "lottery_ticket", "code": "SAM111",
                 "legs": 40},
                {"category": "TOP39_PRICE_ONLY", "code": "SAM111",
                 "legs": 40}])
        self.assertIn("shareCode=SAM111", html)
        # The price-only row is itself eligible now, so its
        # booked code links on its own card.
        rows = build_report.ensure_report51_slips(
            [slip("nonsenior", "NONSENIOR")])
        html = build_report.slip_table(
            rows, {"NONSENIOR": "NON111"}, display={},
            booked_entries=[
                {"category": "TOP39_PRICE_ONLY", "code": "NON111",
                 "legs": 2}])
        self.assertIn("NON111", html)

    def test_alias_disclosure_skips_never_book_and_bounds(self):
        rows = build_report.ensure_report51_slips(
            [slip("lottery_ticket", "Lottery ticket", legs=40)])
        html = build_report.slip_table(
            rows, {"Lottery ticket": "LOT111"}, display={},
            booked_entries=[
                {"category": "lottery_ticket", "code": "LOT111",
                 "legs": 40, "alias_categories": ["NONSENIOR"]},
                {"category": "NONSENIOR", "code": "NON111",
                 "legs": 40,
                 "display_name": "<script>z</script>" * 200}])
        self.assertIn("shareCode=LOT111", html)
        self.assertNotIn("<script>z", html)
        self.assertNotIn("NON111", html)

    def test_near_miss_native_resolves_and_links_goat_exact_does(self):
        # Test-change-reason: native NONSENIOR books now; near
        # miss identity still resolves to the native row.
        for category in ("NONSENIOR ", " nonsenior", "Nonsenior"):
            rows = build_report.ensure_report51_slips(
                [slip(category, "Women's, youth & reserve")])
            html = build_report.slip_table(
                rows, {"Women's, youth & reserve": "NON111"},
                display={})
            # Near miss identity resolves to the native row and
            # is Code pending, never Print only; a display-name
            # code alone does not prove the booked entry.
            self.assertNotIn("Print only", html, category)
            native = [row for row in rows
                      if row["category"] == "NONSENIOR"][0]
            self.assertFalse(native["report51_filled"], category)
        rows = build_report.ensure_report51_slips(
            [slip("nonsenior", "NONSENIOR")])
        html = build_report.slip_table(
            rows, {"NONSENIOR": "GOA111"}, display={})
        self.assertIn("shareCode=GOA111", html)

    def test_duplicate_prefers_legged_row(self):
        rows = build_report.ensure_report51_slips([
            slip("steady_5", "Steady 5", legs=0),
            slip("steady_5", "Steady 5", legs=5),
        ])
        row = [item for item in rows
               if item["category"] == "steady_5"][0]
        self.assertEqual(len(row["legs"]), 5)
        self.assertIn("duplicate", row["note"].lower())
        html = build_report.slip_table(
            rows, {"Steady 5": "STD111"}, display={})
        self.assertIn("shareCode=STD111", html)
        self.assertIn("Legs (5)", html)

    def test_hostile_bounds_rows_legs_summaries_numbers(self):
        bad = slip("bold_10", "Bold 10")
        bad["legs"] = [{"eventId": i} for i in range(5000)]
        bad["leg_summaries"] = ["<script>x</script>"] * 5000
        bad["hit_rate"] = float("nan")
        bad["combined_odds"] = float("inf")
        rows = build_report.ensure_report51_slips(
            [bad] + [slip("unk%d" % i, "U%d" % i)
                     for i in range(300)])
        self.assertLessEqual(len(rows), 102)
        self.assertTrue(any("omitted" in (row.get("empty_reason")
                                          or "")
                            for row in rows))
        bold = [row for row in rows
                if row["category"] == "bold_10"][0]
        self.assertLessEqual(len(bold["legs"]), 50)
        self.assertLessEqual(len(bold["leg_summaries"]), 50)
        self.assertIsNone(bold["hit_rate"])
        self.assertIsNone(bold["combined_odds"])
        html = build_report.slip_table(
            rows, {"Bold 10": "BLD111"}, display={})
        self.assertLess(len(html), 80000)
        self.assertNotIn("<script>x", html)
        self.assertEqual(build_report.fmt_combined(float("inf")),
                         "—")
        self.assertEqual(build_report.fmt_hitrate(float("nan")),
                         "—")
        self.assertEqual(build_report.fmt_odds(float("inf")), "—")

    def test_forged_code_value_fails_closed_never_crashes(self):
        rows = build_report.ensure_report51_slips(
            [slip("STATS_CORNERS", "Stats: Corners")])
        html = build_report.slip_table(
            rows, {"STATS_CORNERS": "javascript:alert(1)"},
            display={})
        self.assertNotIn("javascript:", html)
        self.assertNotIn("shareCode=", html)
        html = build_report.slip_table(
            rows, {"Stats: Corners": "COR111,javascript:alert(1)"},
            display={})
        self.assertIn("shareCode=COR111", html)
        self.assertNotIn("javascript:", html)
        for codes in (None, "junk", 42, {"Stats: Corners": 123456}):
            html = build_report.slip_table(rows, codes, display={})
            self.assertNotIn("shareCode=", html)




class Report51Fix2Test(unittest.TestCase):
    """Lane 4934: the four lane 4928 blocker classes."""

    def test_forged_recorded_index_never_steals_or_duplicates(self):
        forged = slip("steady_5", "Steady 5")
        forged["report51_recorded_index"] = 1
        rows = build_report.ensure_report51_slips(
            [slip("three_odds", "3 odds"), forged])
        steady = [r for r in rows if r["category"] == "steady_5"][0]
        self.assertEqual(steady["report51_recorded_index"], 2)
        html = build_report.slip_table(
            rows, {"1": "IDX111"}, display={})
        self.assertEqual(html.count("shareCode=IDX111"), 2)
        self.assertLess(html.index("3 odds"),
                        html.index("shareCode=IDX111"))
        # Duplicate direct claims fail closed, neither links.
        a = slip("three_odds", "3 odds")
        a["report51_recorded_index"] = 7
        b = slip("steady_5", "Steady 5")
        b["report51_recorded_index"] = 7
        html = build_report.slip_table(
            [a, b], {"7": "IDX777"}, display={})
        self.assertNotIn("IDX777", html)
        # One marker never suppresses legacy index for others.
        a["report51_recorded_index"] = 9
        html = build_report.slip_table(
            [a, slip("steady_5", "Steady 5")],
            {"2": "IDX222"}, display={})
        self.assertIn("shareCode=IDX222", html)

    def test_display_name_identity_never_links_wrong_card(self):
        rows = build_report.ensure_report51_slips([
            slip("lottery_ticket", "Lottery ticket", legs=5),
            slip("mystery", "Lottery ticket", legs=5),
        ])
        html = build_report.slip_table(
            rows, {"Lottery ticket": "LOT111"}, display={})
        self.assertEqual(html.count("shareCode=LOT111"), 2)
        rows = build_report.ensure_report51_slips([
            slip("lottery_ticket", "Top best 40 (price only)",
                 legs=5)])
        html = build_report.slip_table(
            rows, {"Top best 40 (price only)": "BEN111"},
            display={})
        self.assertNotIn("BEN111", html)

    def test_duplicate_and_entry_prefer_honest_fuller(self):
        rows = build_report.ensure_report51_slips([
            slip("steady_5", "Steady 5", legs=1),
            slip("steady_5", "Steady 5", legs=5),
        ])
        row = [r for r in rows if r["category"] == "steady_5"][0]
        self.assertEqual(len(row["legs"]), 5)
        html = build_report.slip_table(
            rows, {}, display={}, booked_entries=[
                {"category": "steady_5", "code": "javascript:x",
                 "alias_of": "lottery_ticket", "legs": 5},
                {"category": "steady_5", "code": "STD111",
                 "legs": 5}])
        self.assertIn("shareCode=STD111", html)

    def test_hostile_subclasses_and_floods_bounded_named(self):
        class EvilStr(str):
            def split(self, *a, **k):
                raise RuntimeError("boom")

        class EvilList(list):
            def __len__(self):
                raise RuntimeError("boom")

        row = slip("steady_5", EvilStr("Steady 5"))
        row["legs"] = EvilList([{"eventId": "1"}])
        row["leg_summaries"] = EvilList(["x"])
        row["extra"] = "y" * 100000
        rows = build_report.ensure_report51_slips([row])
        steady = [r for r in rows if r["category"] == "steady_5"][0]
        self.assertEqual(steady["legs"], [])
        self.assertNotIn("extra", steady)
        # Basket disclosure flood capped with omission named.
        rows = build_report.ensure_report51_slips(
            [slip("singles_basket", "Singles Basket", legs=5)])
        entries = [
            {"category": "singles_basket_%d" % i, "code": "BSK111",
             "alias_of": "singles_basket",
             "alias_disclosure": "x" * 300}
            for i in range(512)]
        html = build_report.slip_table(
            rows, {"Singles Basket": "BSK111"}, display={},
            booked_entries=entries)
        self.assertLess(len(html), 60000)
        self.assertIn("omitted", html.lower())
        # Excess codes and entries named, never silent.
        codes = {"junk%d" % i: "JNK111" for i in range(600)}
        codes["Steady 5 (achieved 2.50)"] = "STD111"
        rows = build_report.ensure_report51_slips(
            [slip("steady_5", "Steady 5", legs=5)])
        html = build_report.slip_table(rows, codes, display={})
        self.assertIn("512", html)
        self.assertIn("omitted", html.lower())
        entries = [{"category": "unk%d" % i, "code": "JNK111"}
                   for i in range(512)]
        entries.append({"category": "steady_5", "code": "STD111",
                        "legs": 5})
        html = build_report.slip_table(
            rows, {}, display={}, booked_entries=entries)
        self.assertIn("omitted", html.lower())

    def test_forged_index_beside_legacy_fallback_never_duplicates(self):
        # Lane 4979: one forged marker claiming position 1 beside
        # a legacy row whose fallback position is 1 must not put
        # the numeric code on both cards. The index is contested,
        # so neither row takes it.
        forged = slip("steady_5", "Steady 5")
        forged["report51_recorded_index"] = 1
        html = build_report.slip_table(
            [slip("lottery_ticket", "Lottery ticket"), forged],
            {"1": "IDX111"}, display={})
        self.assertNotIn("IDX111", html)
        # An honest legacy row alone still takes its index code.
        html = build_report.slip_table(
            [slip("lottery_ticket", "Lottery ticket")],
            {"1": "IDX111"}, display={})
        self.assertEqual(html.count("shareCode=IDX111"), 2)

    def test_junk_fuller_duplicate_never_displaces_honest_row(self):
        # Lane 4979: placeholder legs carry no fields, so a junk
        # duplicate with more of them is not fuller than a thin
        # honest row with a real leg and summary.
        junk = slip("steady_5", "Steady 5", legs=0)
        junk["legs"] = ["junk"] * 5
        junk["leg_summaries"] = []
        rows = build_report.ensure_report51_slips(
            [slip("steady_5", "Steady 5", legs=1), junk])
        row = [r for r in rows if r["category"] == "steady_5"][0]
        self.assertEqual(len(row["legs"]), 1)
        self.assertEqual(row["leg_summaries"], ["Leg 0"])
        # A fuller honest duplicate still wins, in either order.
        rows = build_report.ensure_report51_slips(
            [slip("steady_5", "Steady 5", legs=5),
             slip("steady_5", "Steady 5", legs=1)])
        row = [r for r in rows if r["category"] == "steady_5"][0]
        self.assertEqual(len(row["legs"]), 5)

    def test_huge_integer_verdict_event_id_never_crashes(self):
        # Lane 4979: integer eventId is bounded by value, never
        # by text length, so a huge integer cannot crash the
        # table through integer to text conversion.
        rows = build_report.ensure_report51_slips(
            [slip("steady_5", "Steady 5", legs=5)])
        html = build_report.slip_table(
            rows, {"Steady 5": "STD111"}, display={},
            verdicts=[{"eventId": 10 ** 5000,
                       "verdict": "SELECTION"}])
        self.assertIn("shareCode=STD111", html)

    def test_code_past_512_bound_omitted_from_every_lookup(self):
        # Lane 4979: the head says entries past the 512 bound
        # were omitted from code lookup, so a direct name keyed
        # code past the bound must not link either.
        codes = {"junk%d" % i: "JNK111" for i in range(600)}
        codes["Steady 5"] = "STD111"
        rows = build_report.ensure_report51_slips(
            [slip("steady_5", "Steady 5", legs=5)])
        html = build_report.slip_table(rows, codes, display={})
        self.assertIn("omitted from code lookup", html)
        self.assertNotIn("STD111", html)
        # The same honest code inside the bound still links.
        html = build_report.slip_table(
            rows, {"Steady 5": "STD111"}, display={})
        self.assertIn("shareCode=STD111", html)


if __name__ == "__main__":
    unittest.main()
