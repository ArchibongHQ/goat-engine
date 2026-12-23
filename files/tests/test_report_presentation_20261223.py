import os
import sys
import unittest
import json
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_presentation as bp
import build_report
import revised_board
import build_telegram_codes_message as telegram


BANNED_MAIN = (
    "headline pool", "NOT_SUPPORTED", "prod(p_model)", "overlap cap",
    "guardrails", "pool exhausted", "band ceiling", "cap-blocked",
    "joint prod", "book test failed", "(conf ",
)


def slip(name, category, legs, odds, empty_reason=""):
    return {
        "name": name,
        "category": category,
        "legs": legs,
        "leg_summaries": [
            "%s v %s, Over 1.5 at 1.50" % (leg["home"], leg["away"])
            for leg in legs
        ],
        "combined_odds": odds,
        "hit_rate": 0.5 if legs else None,
        "note": "",
        "empty_reason": empty_reason,
    }


def leg(event_id="sr:match:1"):
    return {
        "eventId": event_id, "home": "Home", "away": "Away",
        "market": "Over/Under", "outcome": "Over 1.5",
        "specifier": "1.5", "odds": 1.50, "confidence": 70.0,
    }


class PresentationHelpersTests(unittest.TestCase):
    def test_strongest_heading_matches_count(self):
        self.assertEqual(bp.strongest_heading(2), "Strongest 2")
        self.assertEqual(bp.strongest_heading(5), "Strongest 5")
        self.assertIn("none", bp.strongest_heading(0).lower())

    def test_long_one_leg_is_clearly_short(self):
        heading = bp.plain_slip_heading(
            "Long 50 (achieved 1.31 odds)", legs=1, odds=1.31)
        self.assertTrue(heading.startswith("Short today:"))
        self.assertIn("Long 50 target", heading)
        self.assertIn("1 leg", heading)
        self.assertIn("1.31 odds", heading)
        self.assertNotIn("achieved", heading)

    def test_empty_reasons_are_plain(self):
        cases = [
            "7 qualified leg(s) but 0 shipped: overlap cap 3 removed "
            "every leg; pool cannot refill under the guardrails",
            "no slip: book test failed - band unreachable: no clean "
            "2 to 5 leg combination in band",
            "0/76 fixtures with xG values; below the 3-leg coverage "
            "threshold",
            "empty: no eligible leg in the pool",
        ]
        for reason in cases:
            plain = bp.plain_empty_reason(reason)
            self.assertTrue(plain.startswith("No code."))
            for banned in BANNED_MAIN:
                self.assertNotIn(banned, plain)

    def test_presentation_checker_names_jargon(self):
        found = bp.presentation_violations(
            "headline pool, overlap cap, NOT_SUPPORTED")
        self.assertEqual(
            set(found),
            {"headline pool", "overlap cap", "NOT_SUPPORTED"})


class ReportPresentationTests(unittest.TestCase):
    def test_booked_before_empty_and_empty_grouped_plain(self):
        slips = [
            slip("Halves 10", "halves_10", [], None,
                 "overlap cap 3 removed every leg; pool cannot "
                 "refill under the guardrails"),
            slip("Long 50 (achieved 1.31 odds)", "long_50",
                 [leg()], 1.31),
            slip("Banker Treble", "banker_treble",
                 [leg("sr:match:2"), leg("sr:match:3"),
                  leg("sr:match:4")], 1.92),
            slip("3 odds", "three_odds", [], None,
                 "book test failed - band unreachable"),
        ]
        html = build_report.slip_table(
            slips,
            {"Long 50 (achieved 1.31 odds)": "HBJNKC",
             "Banker Treble": "G7M09M"},
            display={})
        self.assertLess(html.index("Booked slips"),
                        html.index("No code today"))
        self.assertLess(html.index("Banker Treble"),
                        html.index("Short today: Long 50 target"))
        self.assertLess(html.index("HBJNKC"),
                        html.index("No code today"))
        self.assertIn("3 odds", html.split("No code today", 1)[1])
        self.assertNotIn("<b>-</b>", html)
        self.assertEqual(bp.plain_slip_heading("xG 10"), "Expected Goals 10")
        self.assertEqual(bp.plain_slip_heading("NONSENIOR"),
                         "Lower Level Fixtures")
        self.assertIn("Halves 10", html.split("No code today", 1)[1])
        for banned in BANNED_MAIN:
            self.assertNotIn(banned, html)

    def test_dashboard_strongest_count_and_plain_words(self):
        verdicts = []
        for index in range(2):
            verdicts.append({
                "eventId": "sr:match:%d" % index,
                "home": "Home %d" % index, "away": "Away %d" % index,
                "verdict": "SELECTION", "market": "Over/Under",
                "outcome": "Over 1.5", "specifier": "1.5",
                "odds": 1.60, "confidence": 70.0 - index,
                "value_edge": 3.0, "combined_score": 90 - index,
                "slip_eligible": True, "gate_pass": True,
                "headline_pass": True,
                "audit": {"label": "SUPPORTED"},
            })
        # The dashboard reads headline_pass through the shared truth
        # layer. If these minimal rows do not pass that gate, the
        # heading must still never claim five.
        html = build_report.dashboard_honesty_html(verdicts)
        self.assertNotIn("Strongest 5", html)
        self.assertNotIn("Top 10", html)
        for banned in BANNED_MAIN:
            self.assertNotIn(banned, html)

    def test_fixture_card_hierarchy_without_event_id_first_view(self):
        verdict = {
            "eventId": "sr:match:99", "home": "Home", "away": "Away",
            "league": "Test League",
            "kickoff_wat": "2026-12-23 20:00",
            "verdict": "SELECTION", "market": "Over/Under",
            "outcome": "Over 1.5", "specifier": "1.5",
            "odds": 1.50, "confidence": 70.0, "value_edge": 3.0,
            "rationale": "The home side creates steady chances.",
            "level": "Senior",
        }
        html = build_report.fixture_card(1, verdict, {}, None,
                                         membership={})
        first_view = html.split("<details>", 1)[0]
        self.assertNotIn("sr:match:99", first_view)
        self.assertLess(html.index("Home v Away"),
                        html.index("Final pick"))
        self.assertLess(html.index("Final pick"),
                        html.index("Estimated chance"))
        self.assertIn("Why this pick", html)
        self.assertLess(
            html.index("The home side creates steady chances."),
            html.index("Audit detail"))

    def test_anchor_landing_is_not_smooth_scrolled_blank(self):
        self.assertIn("scroll-margin-top:76px", build_report.CSS)
        self.assertIn("scroll-behavior:auto", build_report.CSS)
        self.assertNotIn("from{opacity:0", build_report.CSS)

    def test_revised_banner_is_compact_and_collapsed(self):
        pairs = [("3 odds", "OLD111"), ("Goal Rush", "OLD222")]
        note = revised_board.revised_note("Wednesday 23 Dec 2026", pairs)
        self.assertTrue(note.startswith("REVISED / FRESH BOARD"))
        self.assertIn("Use only the codes below.", note)
        self.assertIn("Do not place", note)
        self.assertLess(note.index("Use only the codes below."),
                        note.index("OLD111"))
        banner = revised_board.revised_banner_html(
            "Wednesday 23 Dec 2026", pairs)
        self.assertIn("<details>", banner)
        self.assertIn("Cancelled morning codes (2)", banner)
        self.assertLess(banner.index("Use only the codes below."),
                        banner.index("<details>"))


class TelegramPresentationTests(unittest.TestCase):
    def test_summary_booked_empty_grouped_and_singles_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            slips = [
                slip("Halves 10", "halves_10", [], None,
                     "overlap cap 3 removed every leg; pool cannot "
                     "refill under the guardrails"),
                slip("Long 50 (achieved 1.31 odds)", "long_50",
                     [leg()], 1.31),
                slip("Banker Treble", "banker_treble",
                     [leg("sr:match:2"), leg("sr:match:3"),
                      leg("sr:match:4")], 1.92),
                slip("Singles Basket (separate codes)",
                     "singles_basket",
                     [leg("sr:match:%d" % i) for i in range(10)],
                     None),
                slip("3 odds", "three_odds", [], None,
                     "book test failed - band unreachable"),
            ]
            codes = {
                "date": "2026-12-23",
                "codes": {
                    "Long 50 (achieved 1.31 odds)": "HBJNKC",
                    "Banker Treble": "G7M09M",
                    "Singles Basket (separate codes) 01": "AAAAAA",
                    "Singles Basket (separate codes) 02": "BBBBBB",
                    "Singles Basket (separate codes) 03": "CCCCCC",
                    "Singles Basket (separate codes) 04": "DDDDDD",
                    "Singles Basket (separate codes) 05": "EEEEEE",
                    "Singles Basket (separate codes) 06": "FFFFFF",
                    "Singles Basket (separate codes) 07": "GGGGGG",
                    "Singles Basket (separate codes) 08": "HHHHHH",
                    "Singles Basket (separate codes) 09": "",
                    "Singles Basket (separate codes) 10": "JJJJJJ",
                },
                "slips": [
                    {"category": "long_50",
                     "display_name": "Long 50 (achieved 1.31 odds)",
                     "code": "HBJNKC", "legs": 1,
                     "shortfall": "pool exhausted, band ceiling"},
                    {"category": "banker_treble",
                     "display_name": "Banker Treble",
                     "code": "G7M09M", "legs": 3},
                ],
            }
            for name, data in (
                    ("codes.json", codes),
                    ("slips.json", {"date": "2026-12-23",
                                    "slips": slips}),
                    ("verdicts.json", {"date": "2026-12-23",
                                       "verdicts": []})):
                with open(os.path.join(tmp, name), "w",
                          encoding="utf-8") as fh:
                    json.dump(data, fh)
            text = telegram.build(
                tmp, "2026-12-23",
                now=datetime(2026, 12, 23, 12, 0,
                             tzinfo=timezone.utc))
        self.assertLess(text.index("Summary"),
                        text.index("Booked slips"))
        self.assertLess(text.index("Banker Treble"),
                        text.index("Short today: Long 50 target"))
        self.assertLess(text.index("HBJNKC"),
                        text.index("No code today"))
        self.assertIn("Singles Basket (separate codes) - 9 separate codes", text)
        self.assertIn("Count check: 9 codes are listed", text)
        self.assertIn("1. SportyBet code: AAAAAA", text)
        self.assertIn("9. SportyBet code: JJJJJJ", text)
        empty = text.split("No code today", 1)[1]
        self.assertIn("3 odds", empty)
        self.assertIn("Halves 10", empty)
        self.assertNotIn("Strongest 5", text)
        for banned in BANNED_MAIN:
            self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
