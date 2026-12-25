import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import booking_links  # noqa: E402
import build_report  # noqa: E402
import build_scorecard  # noqa: E402
import build_telegram_codes_message  # noqa: E402
import create_whatsapp_jobs  # noqa: E402
import revised_board  # noqa: E402
import send_feeling_lucky  # noqa: E402
import telegram_agent  # noqa: E402


class BookingLinksTest(unittest.TestCase):
    def test_helper_labels_sportybet_and_builds_verified_url(self):

        self.assertEqual(
            booking_links.load_url("VKJLYH"),
            "https://www.sportybet.com/ng/?shareCode=VKJLYH",
        )
        self.assertEqual(
            booking_links.code_text("VKJLYH"),
            "SportyBet code: VKJLYH - Load: "
            "https://www.sportybet.com/ng/?shareCode=VKJLYH",
        )
        # A recorded shareURL is used only when it is the same
        # SportyBet Nigeria code; anything else is rebuilt, never
        # trusted into a delivered board.
        self.assertEqual(
            booking_links.load_url(
                "VKJLYH",
                "https://www.sportybet.com/ng/?shareCode=VKJLYH"),
            "https://www.sportybet.com/ng/?shareCode=VKJLYH",
        )
        self.assertEqual(
            booking_links.load_url("VKJLYH", "https://example.com/x"),
            "https://www.sportybet.com/ng/?shareCode=VKJLYH",
        )

    def _run_dir(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        run = td.name
        codes = {
            "codes": {"3 odds": "VKJLYH", "100 odds": "ABC123,DEF456"},
            "slips": [
                {"category": "three_odds", "display_name": "3 odds",
                 "code": "VKJLYH", "legs": 3, "combined_odds": 3.1,
                 "loadUrl": "https://www.sportybet.com/ng/?shareCode=VKJLYH"},
                {"category": "hundred_odds", "display_name": "100 odds",
                 "code": "ABC123,DEF456", "legs": 8,
                 "combined_odds": 120.0},
            ],
        }
        slips = {"slips": [
            {"name": "3 odds", "category": "three_odds",
             "legs": [1, 2, 3], "combined_odds": 3.1, "hit_rate": 0.3},
            {"name": "100 odds", "category": "hundred_odds",
             "legs": list(range(8)), "combined_odds": 120.0,
             "hit_rate": 0.01},
        ]}
        verdicts = {"verdicts": [
            {"eventId": "1", "verdict": "SELECTION", "home": "A",
             "away": "B", "market": "1X2", "outcome": "Home",
             "odds": 1.5, "confidence": 70, "combined_score": 80},
        ]}
        for name, doc in (("codes.json", codes), ("slips.json", slips),
                          ("verdicts.json", verdicts)):
            with open(os.path.join(run, name), "w", encoding="utf-8") as f:
                json.dump(doc, f)
        return run

    def test_telegram_and_whatsapp_and_main_package_carry_links(self):

        run = self._run_dir()
        telegram = build_telegram_codes_message.build(run, "2026-12-15")
        # Test-change-reason: the Telegram message cleans dashes to
        # plain hyphens at its output boundary. WhatsApp text below
        # keeps its own wording.
        self.assertIn(
            "Booked slips (2) - SportyBet load link beside each code",
            telegram)
        self.assertLess(
            telegram.index("Summary"), telegram.index("Booked slips (2)"))
        self.assertLess(
            telegram.index("Booked slips (2)"),
            telegram.index("No code today"))
        self.assertIn(
            "SportyBet code: VKJLYH - Load: "
            "https://www.sportybet.com/ng/?shareCode=VKJLYH", telegram)
        self.assertIn(
            "SportyBet code: ABC123 - Load: "
            "https://www.sportybet.com/ng/?shareCode=ABC123", telegram)
        self.assertIn(
            "SportyBet code: DEF456 - Load: "
            "https://www.sportybet.com/ng/?shareCode=DEF456", telegram)

        whatsapp = "\n".join(
            create_whatsapp_jobs.slip_lines(run, "2026-12-15"))
        self.assertIn("SportyBet code: VKJLYH - Load:", whatsapp)
        body = create_whatsapp_jobs.build_board_payload(
            run, "2026-12-15", corrected=False)["delivery_text"]
        self.assertIn("https://www.sportybet.com/ng/?shareCode=VKJLYH", body)
        pkg_path = create_whatsapp_jobs.write_main_chat_package(
            run, "2026-12-15", corrected=False)
        with open(pkg_path, encoding="utf-8") as f:
            package = f.read()
        self.assertIn("SportyBet code: VKJLYH - Load:", package)

    def test_report_table_links_each_code_and_labels_sportybet(self):

        slips = [{
            "name": "3 odds", "category": "three_odds",
            "legs": [1, 2, 3], "combined_odds": 3.1, "hit_rate": 0.3,
            "note": "", "leg_summaries": [],
        }, {
            "name": "Overnight", "category": "overnight", "legs": [],
            "combined_odds": None, "hit_rate": None, "note": "",
            "leg_summaries": [], "standing_code": True,
        }]
        html = build_report.slip_table(
            slips, {"3 odds": "VKJLYH", "Overnight": "ABC123"},
            display={})
        # Test-change-reason: the public report design replaces the slip
        # table with slip cards, so this pins the card grid, the copy
        # button, and the same SportyBet code and load link at equal
        # strength.
        self.assertIn("class='slips'", html)
        self.assertIn("class='slip reveal'", html)
        self.assertIn("data-copy='VKJLYH'", html)
        self.assertIn("SportyBet code: VKJLYH", html)
        self.assertIn(
            '<a href="https://www.sportybet.com/ng/?shareCode=VKJLYH">'
            "Load: https://www.sportybet.com/ng/?shareCode=VKJLYH</a>",
            html)
        self.assertIn("SportyBet code: <b>ABC123</b>", html)
        self.assertIn("shareCode=ABC123", html)

    def test_feeling_lucky_and_scorecard_and_telegram_agent(self):

        msg = send_feeling_lucky.build_message(
            {"date": "2026-12-15", "legs": [{
                "home": "A", "away": "B", "market": "1X2",
                "outcome": "Home", "odds": 1.5, "value_edge": 9,
                "confidence": 75, "reason": "form"}],
             "total_odds": 1.5},
            {"code": "VKJLYH", "totalOdds": 1.5, "booked": 1,
             "requested": 1})
        self.assertIn(
            "SportyBet code: VKJLYH\nLoad: "
            "https://www.sportybet.com/ng/?shareCode=VKJLYH", msg)

        run = self._run_dir()
        answer = telegram_agent.answer_code(run, "2026-12-15", None)
        self.assertIn("SportyBet code: VKJLYH - Load:", answer)

        rendered = build_scorecard.code_html("VKJLYH")
        self.assertIn("SportyBet code: VKJLYH", rendered)
        self.assertIn(
            '<a href="https://www.sportybet.com/ng/?shareCode=VKJLYH">',
            rendered)
        self.assertEqual(build_scorecard.code_html("WhatsApp only"),
                         "WhatsApp only")

    def test_revised_old_codes_labelled_but_not_linked(self):

        # Test-change-reason (lane 119): the revised note
        # label carries a colon, so hand written copies are
        # recognised as code occurrences too.
        note = revised_board.revised_note(
            "Tuesday 15 Dec 2026", [("3 odds", "OLD123")])
        self.assertIn("SportyBet code: OLD123", note)
        self.assertIn(
            "Use only the codes below. This morning's codes are "
            "cancelled. Do not place them.", note)
        self.assertIn(
            "Cancelled morning codes (1), do not place:\n"
            "3 odds SportyBet code: OLD123", note)
        self.assertNotIn("shareCode=OLD123", note)


if __name__ == "__main__":
    unittest.main()
