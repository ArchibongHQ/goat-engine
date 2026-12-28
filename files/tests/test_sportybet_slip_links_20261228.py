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
import build_telegram_codes_message as tg  # noqa: E402
import revised_board  # noqa: E402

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

    def test_alias_beside_canonical_one_copy_link_on_both(self):
        # Lane 5956: the alias disclosure links the canonical
        # code like every booked category, but exactly one
        # copy control and one canonical code claim stand in
        # the whole table, whichever card renders first.
        canonical = slip("Lottery ticket", "lottery_ticket")
        alias = slip("Arbiter Best 40", "arbiter_best_40")
        entries = [
            {"category": "lottery_ticket", "code": "ALIAS1",
             "code_claim": True,
             "alias_categories": ["arbiter_best_40"],
             "legs": 2, "combined_odds": 2.5},
            {"category": "arbiter_best_40", "code": "ALIAS1",
             "code_claim": False, "alias_of": "lottery_ticket",
             "alias_disclosure":
                 "Identical leg set as Lottery ticket.",
             "legs": 2, "combined_odds": 2.5},
        ]
        for slips in ([canonical, alias], [alias, canonical]):
            html = build_report.slip_table(
                slips, {"Lottery ticket": "ALIAS1"}, display={},
                booked_entries=entries)
            self.assertEqual(html.count("data-copy='ALIAS1'"), 1)
            self.assertEqual(
                html.count(
                    "Load: https://www.sportybet.com/ng/"
                    "?shareCode=ALIAS1"), 2)
            self.assertIn(
                "Identical leg set as Lottery ticket.", html)

    def test_basket_alias_beside_single_one_copy_link_on_both(self):
        # Lane 5956: a Singles Basket alias of Single Pick
        # links the canonical code on the basket card too,
        # with one copy control in the whole table.
        slips = [slip("Single Pick", "single_pick", legs=1),
                 slip("Singles Basket", "singles_basket", legs=1)]
        entries = [
            {"category": "single_pick", "code": "SAME11",
             "code_claim": True,
             "alias_categories": ["singles_basket_01"],
             "legs": 1, "combined_odds": 1.9},
            {"category": "singles_basket_01", "code": "SAME11",
             "code_claim": False, "alias_of": "single_pick",
             "alias_disclosure": "Same single.",
             "legs": 1, "combined_odds": 1.9},
        ]
        html = build_report.slip_table(
            slips, {"Single Pick": "SAME11"}, display={},
            booked_entries=entries)
        self.assertEqual(html.count("data-copy='SAME11'"), 1)
        self.assertEqual(
            html.count(
                "Load: https://www.sportybet.com/ng/"
                "?shareCode=SAME11"), 2)
        self.assertIn("Same single.", html)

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
        # Test-change-reason (lane 5969): strict six grammar
        # refuses a lowercase code, so the first valid spelling
        # is the uppercase one and the lowercase variant is the
        # duplicate that must not render a second link.
        html = self._alias_html("BBB222, AAA111, bbb222")
        self.assertIn("shareCode=BBB222", html)
        self.assertNotIn("shareCode=bbb222", html)
        self.assertLess(html.index("shareCode=BBB222"),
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

    def _telegram_text(self, codes, slips, booking=None,
                       codes_slips=None):
        import json
        import tempfile
        from datetime import datetime, timezone
        tmp = tempfile.mkdtemp()
        run = os.path.join(tmp, "2026-12-02")
        os.makedirs(run)
        verdicts = {"date": "2026-12-02", "verdicts": [
            {"eventId": "sr:match:%d" % i, "home": "Home%d" % i,
             "away": "Away%d" % i, "verdict": "SELECTION",
             "market": "1X2", "outcome": "Home", "odds": 1.9,
             "confidence": 80, "combined_score": 90 - i,
             "slip_eligible": True, "lb_ev": -0.05,
             "kickoff_wat": "2026-12-02T20:00:00+01:00",
             "odds_retrieved_at": "2026-12-02T05:30:00+00:00"}
            for i in range(1, 6)], "strongest_5": [
                "sr:match:%d" % i for i in range(1, 6)]}
        codes_doc = {"date": "2026-12-02", "codes": codes}
        if codes_slips is not None:
            codes_doc["slips"] = codes_slips
        docs = {"codes.json": codes_doc,
                "slips.json": {"date": "2026-12-02", "slips": slips},
                "verdicts.json": verdicts}
        if booking is not None:
            docs["booking_2026-12-02.json"] = {
                "date": "2026-12-02", "slips": booking}
        for name, doc in docs.items():
            with open(os.path.join(run, name), "w",
                      encoding="utf-8") as f:
                json.dump(doc, f)
        return tg.build(run, "2026-12-02", now=datetime(
            2026, 12, 2, 6, 0, tzinfo=timezone.utc))

    def _tg_slip(self, name, category, legs=2):
        return {"name": name, "category": category,
                "legs": ["sr:match:%d" % i
                         for i in range(1, legs + 1)],
                "combined_odds": 2.5, "hit_rate": 0.4}

    def test_telegram_booked_case_variant_duplicates_render_once(self):
        # Lane 4751 blocker: telegram raw-split rendered one code
        # in two cases as two code lines with two links.
        text = self._telegram_text(
            {"Steady 5": "AAA111, aaa111"},
            [self._tg_slip("Steady 5", "steady_5")])
        self.assertEqual(text.count("SportyBet code: AAA111"), 1)
        self.assertNotIn("aaa111", text)
        self.assertEqual(text.count("shareCode=AAA111"), 1)

    def test_telegram_basket_case_variant_count_is_one(self):
        text = self._telegram_text(
            {"Singles Basket (separate codes)": "SAME11, same11"},
            [self._tg_slip("Singles Basket (separate codes)",
                           "singles_basket", legs=1)])
        self.assertIn("1 separate codes", text)
        self.assertNotIn("2 separate codes", text)
        self.assertEqual(text.count("SportyBet code: SAME11"), 1)
        self.assertNotIn("same11", text)

    def test_telegram_alias_case_variant_suppressed(self):
        # Second category carrying the same code in another case
        # is the same code: never emitted again.
        text = self._telegram_text(
            {"Steady 5": "AAA111", "Bold 10": "aaa111"},
            [self._tg_slip("Steady 5", "steady_5"),
             self._tg_slip("Bold 10", "bold_10")])
        self.assertEqual(text.count("SportyBet code: AAA111"), 1)
        self.assertNotIn("aaa111", text)
        self.assertNotIn("Bold 10 -", text)

    def test_telegram_partial_overlap_filters_emitted_code(self):
        # Lane 4773 blocker 1: a category sharing one emitted
        # code in another case plus one new code rendered the
        # emitted code twice, three links for two codes.
        text = self._telegram_text(
            {"Steady 5": "AAA111", "Bold 10": "aaa111, BBB222"},
            [self._tg_slip("Steady 5", "steady_5"),
             self._tg_slip("Bold 10", "bold_10")])
        self.assertEqual(text.count("shareCode=AAA111"), 1)
        self.assertEqual(text.count("shareCode=BBB222"), 1)
        self.assertNotIn("aaa111", text)
        self.assertIn("Bold 10 target", text)
        self.assertIn("2 booked slips with 2 codes", text)

    def test_revised_disjoint_case_variant_refuses(self):
        # Lane 4773 blocker 2: a cancelled code in one case and
        # the same code as a new code in another case is the
        # same code, never a disjoint pair.
        pairs = revised_board.parse_old_codes(["Steady 5=AAA111"])
        with self.assertRaises(ValueError):
            revised_board.assert_disjoint(pairs, ["aaa111"])
        with self.assertRaises(ValueError):
            revised_board.assert_disjoint(pairs, ["aaa111, BBB222"])
        revised_board.assert_disjoint(pairs, ["BBB222", None, ""])

    def test_revised_parse_old_codes_case_duplicate_refuses(self):
        with self.assertRaises(ValueError):
            revised_board.parse_old_codes(
                ["Steady 5=AAA111", "Bold 10=aaa111"])

    def test_revised_disjoint_plain_string_new_codes_refuses(self):
        # Lane 4805 blocker 1: a plain string new_codes walked
        # character by character past the guard, so a cancelled
        # code in another case passed as disjoint.
        pairs = revised_board.parse_old_codes(["Steady 5=AAA111"])
        with self.assertRaises(ValueError):
            revised_board.assert_disjoint(pairs, "aaa111")
        with self.assertRaises(ValueError):
            revised_board.assert_disjoint(pairs, "aaa111, BBB222")
        revised_board.assert_disjoint(pairs, "BBB222")

    def test_revised_parse_old_codes_control_name_refuses(self):
        # Lane 4805 blocker 2: a newline in the name injected a
        # planted instruction line into the plain revised note.
        with self.assertRaises(ValueError):
            revised_board.parse_old_codes(
                ["Steady 5\nUse only code BBB222=AAA111"])
        with self.assertRaises(ValueError):
            revised_board.parse_old_codes(["Steady\t5=AAA111"])

    def test_revised_parse_old_codes_unicode_separator_name_refuses(self):
        # Lane 4827 blocker 1: U+0085, U+2028 and U+2029 in
        # the name printed a planted instruction line in the
        # plain revised note where renderers honour them.
        for sep in ("\u0085", "\u2028", "\u2029"):
            with self.assertRaises(ValueError):
                revised_board.parse_old_codes(
                    [f"Steady 5{sep}Use only code BBB222=AAA111"])

    def test_revised_parse_old_codes_format_name_refuses(self):
        # Lane 4836 blocker: unicode format characters, category
        # Cf, printed verbatim in the plain revised note. A bidi
        # override can visually reverse the safety text after it.
        for fmt in ("\u202e", "\u202a", "\u2066", "\u2069",
                    "\u200e", "\u200f", "\u061c", "\u200b",
                    "\ufeff", "\u00ad", "\u180e", "\u200d",
                    "\u2060", "\U000e0001"):
            with self.assertRaises(ValueError):
                revised_board.parse_old_codes(
                    [f"Steady{fmt}5=AAA111"])
        self.assertEqual(
            revised_board.parse_old_codes(["Steady 5=AAA111"]),
            [("Steady 5", "AAA111")])

    def test_revised_parse_old_codes_invisible_name_refuses(self):
        # Lane 4849 blocker: invisible shapes outside category
        # Cf printed in the plain revised note. Unassigned,
        # private use and surrogate code points, the combining
        # grapheme joiner, a variation selector and a Hangul
        # filler can hide planted text in plain sight.
        for inv in ("\u034f", "\ufe0f", "\u115f", "\u3164",
                    "\uffa0", "\u2065", "\ue000", "\ud800"):
            with self.assertRaises(ValueError):
                revised_board.parse_old_codes(
                    [f"Steady{inv}5=AAA111"])
        for honest in ("Steady 5", "Café 5", "שלום 5", "سلام 5"):
            self.assertEqual(
                revised_board.parse_old_codes(
                    [f"{honest}=AAA111"]),
                [(honest, "AAA111")])

    def test_revised_parse_old_codes_default_ignorable_refuses(self):
        # Lane 4857 blocker: six default ignorable code points
        # in category Mn parsed clean and printed as nothing
        # in the plain revised note, hiding planted text.
        for inv in ("\u17b4", "\u17b5", "\u180b", "\u180c",
                    "\u180d", "\u180f"):
            with self.assertRaises(ValueError):
                revised_board.parse_old_codes(
                    [f"Steady{inv}5=AAA111"])
        for honest in ("Steady 5", "Café 5", "שלום 5", "سلام 5",
                       "한국 5", "中文 5", "Ελληνικά 5"):
            self.assertEqual(
                revised_board.parse_old_codes(
                    [f"{honest}=AAA111"]),
                [(honest, "AAA111")])

    def test_revised_disjoint_non_string_new_codes_refuses(self):
        # Lane 4827 blocker 2: bytes and a nested list walked
        # past the guard unseen, so a cancelled code passed
        # as disjoint. None and empty stay lawful.
        pairs = revised_board.parse_old_codes(["Steady 5=AAA111"])
        for bad in (b"aaa111", [["aaa111"]], [b"aaa111"], [123]):
            with self.assertRaises(ValueError):
                revised_board.assert_disjoint(pairs, bad)
        revised_board.assert_disjoint(pairs, ["BBB222", None, ""])
        revised_board.assert_disjoint(pairs, None)

    def test_telegram_booking_file_code_case_variant_matches(self):
        # Lower finding lane 4751: booking file code in another
        # case is the same code, not a stale mismatch.
        text = self._telegram_text(
            {"Steady 5": "AAA111"},
            [self._tg_slip("Steady 5", "steady_5")],
            booking={"steady_5": {"booked": 2, "code": "aaa111"}})
        self.assertEqual(text.count("SportyBet code: AAA111"), 1)

    def test_corrupt_booked_code_never_crashes_or_links(self):
        # Lane 4956 blocker 1: corrupt non-alias booked code
        # crashed the whole report through codes_html.
        slips = [slip("Steady 5", "steady_5"),
                 slip("Bold 10", "bold_10")]
        html = build_report.slip_table(
            slips, {"Steady 5": '"><script>x</script>',
                    "Bold 10": "GOOD10"}, display={})
        self.assertNotIn("<script>", html)
        self.assertIn("not a valid booking code", html)
        self.assertIn("shareCode=GOOD10", html)

    def test_mixed_booked_codes_keep_valid_link(self):
        slips = [slip("Steady 5", "steady_5")]
        html = build_report.slip_table(
            slips, {"Steady 5": "GOOD11, BAD CODE!"}, display={})
        self.assertIn("shareCode=GOOD11", html)
        self.assertIn("data-copy='GOOD11'", html)
        self.assertNotIn("BAD CODE!", html)
        self.assertIn("not a valid booking code", html)

    def test_telegram_corrupt_code_named_not_linked(self):
        text = self._telegram_text(
            {"Steady 5": "BAD CODE!", "Bold 10": "GOOD10"},
            [self._tg_slip("Steady 5", "steady_5"),
             self._tg_slip("Bold 10", "bold_10")])
        self.assertNotIn("BAD CODE!", text)
        self.assertIn("not a valid booking code", text)
        self.assertIn("shareCode=GOOD10", text)

    def test_telegram_mixed_codes_keep_valid_link(self):
        text = self._telegram_text(
            {"Steady 5": "GOOD11, BAD CODE!"},
            [self._tg_slip("Steady 5", "steady_5")])
        self.assertIn("shareCode=GOOD11", text)
        self.assertNotIn("BAD CODE!", text)
        self.assertIn("not a valid booking code", text)

    def test_numbered_basket_codes_numeric_order(self):
        # Lane 4956 blocker 2: lexical order put 10, 11, 12
        # before 2 in copy buttons and links.
        import re
        slips = [slip("Singles Basket", "singles_basket", legs=12)]
        codes = {"Singles Basket %d" % i: "BK%04d" % i
                 for i in range(1, 13)}
        html = build_report.slip_table(slips, codes, display={})
        order = re.findall(r"data-copy='(BK\d+)'", html)
        self.assertEqual(order, ["BK%04d" % i for i in range(1, 13)])

    def test_telegram_numbered_basket_numeric_order(self):
        import re
        codes = {"Singles Basket %d" % i: "BK%04d" % i
                 for i in range(1, 13)}
        text = self._telegram_text(
            codes, [self._tg_slip("Singles Basket", "singles_basket",
                                  legs=12)])
        order = re.findall(r"SportyBet code: (BK\d+)", text)
        self.assertEqual(order, ["BK%04d" % i for i in range(1, 13)])

    def _corrupt_basket_codes(self):
        # Lane 4983 blocker: a superscript tail passes isdigit
        # but int refuses it, and a 5,000 digit tail passes the
        # Python int conversion limit. Both crashed the whole
        # report and telegram message through the basket helper.
        codes = {"Singles Basket %d" % i: "BK%04d" % i
                 for i in range(1, 13)}
        codes["Singles Basket \u00b2"] = "EVIL01"
        codes["Singles Basket " + "9" * 5000] = "EVIL02"
        codes["singles_basket_\u00b2"] = "EVIL03"
        codes["singles_basket_" + "9" * 5000] = "EVIL04"
        return codes

    def test_corrupt_basket_key_tails_never_crash_report(self):
        import re
        slips = [slip("Singles Basket", "singles_basket", legs=12)]
        html = build_report.slip_table(
            slips, self._corrupt_basket_codes(), display={})
        order = re.findall(r"data-copy='(BK\d+)'", html)
        self.assertEqual(order, ["BK%04d" % i for i in range(1, 13)])
        for evil in ("EVIL01", "EVIL02", "EVIL03", "EVIL04"):
            self.assertNotIn(evil, html)

    def test_corrupt_basket_key_tails_never_crash_telegram(self):
        import re
        text = self._telegram_text(
            self._corrupt_basket_codes(),
            [self._tg_slip("Singles Basket", "singles_basket",
                           legs=12)])
        order = re.findall(r"shareCode=(BK\d+)", text)
        self.assertEqual(order, ["BK%04d" % i for i in range(1, 13)])
        # Extra recorded codes survive by design, so no code is
        # lost, but a corrupt huge category name never echoes
        # into the message and bloats it past one telegram text.
        for evil in ("EVIL01", "EVIL02", "EVIL03", "EVIL04"):
            self.assertIn(evil, text)
        self.assertNotIn("9" * 100, text)
        self.assertLess(len(text), 4096)

    def test_telegram_huge_alias_name_never_echoed(self):
        # Lane 5011 blocker: a recorded alias display_name of
        # 5,000 characters echoed verbatim in the alias
        # disclosure line and bloated the one telegram message.
        # The code and its link still survive.
        text = self._telegram_text(
            {"Steady 5": "AAA111"},
            [self._tg_slip("Steady 5", "steady_5")],
            codes_slips=[
                {"category": "steady_5", "code": "AAA111",
                 "display_name": "Steady 5", "legs": 2,
                 "alias_categories": ["alias_cat"]},
                {"category": "alias_cat", "code": "AAA111",
                 "code_claim": False,
                 "display_name": "Z" * 5000,
                 "alias_disclosure": "D" * 5000}])
        self.assertNotIn("Z" * 200, text)
        self.assertNotIn("D" * 200, text)
        self.assertIn("shareCode=AAA111", text)
        self.assertLess(len(text), 4096)

    def test_telegram_honest_alias_disclosure_unchanged(self):
        text = self._telegram_text(
            {"Steady 5": "AAA111"},
            [self._tg_slip("Steady 5", "steady_5")],
            codes_slips=[
                {"category": "steady_5", "code": "AAA111",
                 "display_name": "Steady 5", "legs": 2,
                 "alias_categories": ["alias_cat"]},
                {"category": "alias_cat", "code": "AAA111",
                 "code_claim": False,
                 "display_name": "Bold 10",
                 "alias_disclosure":
                     "Alias of Steady 5: identical leg set and "
                     "same code AAA111. This is not a separate "
                     "category claim."}])
        self.assertIn(
            "Alias disclosure: Bold 10 has the identical leg "
            "set and same code AAA111.", text)

    def test_telegram_huge_alias_slip_never_echoed(self):
        # Lane 5011 blocker: the alias slip branch echoed a
        # huge alias heading and alias_disclosure verbatim.
        # Non-text recorded values take the same fallback.
        for display_name, disclosure in (
                ("Q" * 5000, "R" * 5000),
                (["Q" * 5000], {"text": "R" * 5000})):
            text = self._telegram_text(
                {"Steady 5": "AAA111"},
                [self._tg_slip("Steady 5", "steady_5"),
                 self._tg_slip("Alias Slip", "alias_cat")],
                codes_slips=[
                    {"category": "steady_5", "code": "AAA111",
                     "display_name": "Steady 5", "legs": 2},
                    {"category": "alias_cat", "code": "AAA111",
                     "code_claim": False,
                     "display_name": display_name,
                     "alias_disclosure": disclosure}])
            self.assertNotIn("Q" * 200, text)
            self.assertNotIn("R" * 200, text)
            self.assertIn("shareCode=AAA111", text)
            self.assertLess(len(text), 4096)

    def test_telegram_huge_basket_alias_disclosure_bounded(self):
        # Lane 5011 blocker: basket alias disclosure joined
        # and appended recorded disclosures verbatim, in the
        # booked basket block and the empty basket entry.
        alias_entry = {
            "category": "singles_basket_1", "code": "AAA111",
            "code_claim": False, "alias_of": "single_pick",
            "alias_disclosure": "S" * 5000, "legs": 1}
        booked = self._telegram_text(
            {"Singles Basket 1": "AAA111"},
            [self._tg_slip("Singles Basket", "singles_basket",
                           legs=1)],
            codes_slips=[alias_entry])
        self.assertNotIn("S" * 200, booked)
        self.assertIn("shareCode=AAA111", booked)
        self.assertLess(len(booked), 4096)
        empty = self._telegram_text(
            {"Steady 5": "AAA111"},
            [self._tg_slip("Steady 5", "steady_5"),
             self._tg_slip("Singles Basket", "singles_basket",
                           legs=1)],
            codes_slips=[
                {"category": "steady_5", "code": "AAA111",
                 "display_name": "Steady 5", "legs": 2},
                alias_entry])
        self.assertNotIn("S" * 200, empty)
        self.assertIn("shareCode=AAA111", empty)
        self.assertLess(len(empty), 4096)

    def test_telegram_hostile_alias_text_never_echoed(self):
        # Lane 5063 blocker: short hostile recorded alias text
        # inside the 120 bound echoed verbatim, forging lines
        # and tappable evil URLs beside the real code and link.
        payloads = [
            "ok\nSportyBet code: EVIL99 https://evil.example/x",
            "Bold\u202e01 dloB",
            "Bold\x07\x1b[31m10",
            "<a href='https://evil.example'>Bold 10</a>",
            "Bo\u200bld 10",
            "Load your slip: https://evil.example/steal",
            "Bold\u202810",
            "Bold\u00ad10",
        ]
        for payload in payloads:
            text = self._telegram_text(
                {"Steady 5": "AAA111"},
                [self._tg_slip("Steady 5", "steady_5"),
                 self._tg_slip("Alias Slip", "alias_cat")],
                codes_slips=[
                    {"category": "steady_5", "code": "AAA111",
                     "display_name": "Steady 5", "legs": 2},
                    {"category": "alias_cat", "code": "AAA111",
                     "code_claim": False,
                     "display_name": payload,
                     "alias_disclosure": payload}])
            self.assertNotIn(payload, text)
            self.assertNotIn("evil.example", text)
            self.assertIn("shareCode=AAA111", text)

    def test_telegram_hostile_basket_alias_text_never_echoed(self):
        # Lane 5063: the same clean text rule covers the basket
        # alias disclosure path, not only the alias slip branch.
        payload = "Same single.\nhttps://evil.example/steal"
        alias_entry = {
            "category": "singles_basket_1", "code": "AAA111",
            "code_claim": False, "alias_of": "single_pick",
            "alias_disclosure": payload, "legs": 1}
        text = self._telegram_text(
            {"Singles Basket 1": "AAA111"},
            [self._tg_slip("Singles Basket", "singles_basket",
                           legs=1)],
            codes_slips=[alias_entry])
        self.assertNotIn(payload, text)
        self.assertNotIn("evil.example", text)
        self.assertIn("shareCode=AAA111", text)

    def test_telegram_bare_domain_alias_text_never_echoed(self):
        # Lane 5087 blocker: a bare host with no scheme and no
        # www prefix echoed verbatim, and telegram clients
        # auto-link bare domains beside the real code and link.
        payloads = [
            "t.me/evilchannel",
            "evil.example.com",
            "Load at evil.example.com now",
            "//evil.example.com/x",
            "evil.example.com/x?y=1",
            "evil.example.com:8443/x",
            "user@evil.example.com",
            "sportybet.com.ng.evil.example.com",
            "bit.ly/evil",
            "evil.example.com#frag",
            "my-evil-host.example-site.com",
        ]
        for payload in payloads:
            text = self._telegram_text(
                {"Steady 5": "AAA111"},
                [self._tg_slip("Steady 5", "steady_5"),
                 self._tg_slip("Alias Slip", "alias_cat")],
                codes_slips=[
                    {"category": "steady_5", "code": "AAA111",
                     "display_name": "Steady 5", "legs": 2},
                    {"category": "alias_cat", "code": "AAA111",
                     "code_claim": False,
                     "display_name": payload,
                     "alias_disclosure": payload}])
            self.assertNotIn(payload, text)
            self.assertNotIn("evil", text)
            self.assertNotIn("bit.ly", text)
            self.assertNotIn("t.me", text)
            self.assertIn("shareCode=AAA111", text)

    def test_telegram_bare_domain_basket_alias_never_echoed(self):
        # Lane 5087: the bare host rule covers the basket alias
        # disclosure path, not only the alias slip branch.
        payload = "Same single, see evil.example.com/x"
        alias_entry = {
            "category": "singles_basket_1", "code": "AAA111",
            "code_claim": False, "alias_of": "single_pick",
            "alias_disclosure": payload, "legs": 1}
        text = self._telegram_text(
            {"Singles Basket 1": "AAA111"},
            [self._tg_slip("Singles Basket", "singles_basket",
                           legs=1)],
            codes_slips=[alias_entry])
        self.assertNotIn(payload, text)
        self.assertNotIn("evil.example.com", text)
        self.assertIn("shareCode=AAA111", text)

    def test_telegram_prefixed_bare_domain_never_echoed(self):
        # Lane 5122 blocker: one prefix character evaded the
        # bare host refusal, so the host still rode verbatim
        # for a client linkifier to find inside the token.
        payloads = [
            "_evil.example.com",
            "-evil.example.com",
            ".evil.example.com",
            "_127.0.0.1/evil",
            "-127.0.0.1/evil",
            ".127.0.0.1/evil",
        ]
        for payload in payloads:
            text = self._telegram_text(
                {"Steady 5": "AAA111"},
                [self._tg_slip("Steady 5", "steady_5"),
                 self._tg_slip("Alias Slip", "alias_cat")],
                codes_slips=[
                    {"category": "steady_5", "code": "AAA111",
                     "display_name": "Steady 5", "legs": 2},
                    {"category": "alias_cat", "code": "AAA111",
                     "code_claim": False,
                     "display_name": payload,
                     "alias_disclosure": payload}])
            self.assertNotIn(payload, text)
            self.assertNotIn("evil", text)
            self.assertNotIn("127.0.0.1", text)
            self.assertIn("shareCode=AAA111", text)

    def test_telegram_honest_dotted_alias_unchanged(self):
        # Lane 5087: honest dotted names stay kept. A decimal,
        # a period and space, and a thousands comma are not a
        # bare host shape.
        for name in ("3.0 Odds Enhanced", "Over 1.5 goals ladder",
                     "St. Johnstone", "1,000 odds target",
                     "e.g. Steady 5", "U.S.A. 10"):
            text = self._telegram_text(
                {"Steady 5": "AAA111"},
                [self._tg_slip("Steady 5", "steady_5")],
                codes_slips=[
                    {"category": "steady_5", "code": "AAA111",
                     "display_name": "Steady 5", "legs": 2,
                     "alias_categories": ["alias_cat"]},
                    {"category": "alias_cat", "code": "AAA111",
                     "code_claim": False,
                     "display_name": name,
                     "alias_disclosure":
                         "Alias of Steady 5: identical leg set "
                         "and same code AAA111. This is not a "
                         "separate category claim."}])
            self.assertIn(name, text)
            self.assertIn("shareCode=AAA111", text)

    def test_telegram_honest_ampersand_accent_alias_unchanged(self):
        # Lane 5063: honest names stay unchanged, including
        # ampersand and accented text, composed or decomposed.
        for name in ("Handicap & DNB", "Caf\u00e9 10",
                     "Cafe\u0301 10"):
            text = self._telegram_text(
                {"Steady 5": "AAA111"},
                [self._tg_slip("Steady 5", "steady_5")],
                codes_slips=[
                    {"category": "steady_5", "code": "AAA111",
                     "display_name": "Steady 5", "legs": 2,
                     "alias_categories": ["alias_cat"]},
                    {"category": "alias_cat", "code": "AAA111",
                     "code_claim": False,
                     "display_name": name,
                     "alias_disclosure":
                         "Alias of Steady 5: identical leg set "
                         "and same code AAA111. This is not a "
                         "separate category claim."}])
            self.assertIn(name, text)
            self.assertIn("shareCode=AAA111", text)


if __name__ == "__main__":
    unittest.main()
