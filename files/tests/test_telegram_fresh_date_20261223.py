"""Fresh run date labels must build the Telegram codes message."""
import json
import os
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import build_telegram_codes_message  # noqa: E402


class TestTelegramFreshDate(unittest.TestCase):
    def test_fresh_suffix_builds(self):
        with tempfile.TemporaryDirectory() as run:
            docs = {
                "codes.json": {
                    "date": "2026-12-23-fresh",
                    "codes": {"3 odds": "VKJLYH"},
                    "slips": [{"category": "three_odds",
                               "display_name": "3 odds",
                               "code": "VKJLYH", "legs": 1,
                               "combined_odds": 1.5}]},
                "slips.json": {
                    "date": "2026-12-23-fresh",
                    "slips": [{"name": "3 odds",
                               "category": "three_odds",
                               "legs": [1], "combined_odds": 1.5,
                               "hit_rate": 0.5}]},
                "verdicts.json": {
                    "date": "2026-12-23-fresh",
                    "verdicts": [{"eventId": "1",
                                  "verdict": "SELECTION",
                                  "home": "A", "away": "B",
                                  "market": "1X2",
                                  "outcome": "Home", "odds": 1.5,
                                  "confidence": 70,
                                  "combined_score": 80}]},
            }
            for name, doc in docs.items():
                with open(os.path.join(run, name), "w",
                          encoding="utf-8") as f:
                    json.dump(doc, f)
            text = build_telegram_codes_message.build(
                run, "2026-12-23-fresh")
            self.assertIn("23 Dec 2026", text)


if __name__ == "__main__":
    unittest.main()
