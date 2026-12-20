import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from sportybet_stats_shadow import derive_shadow_record


PACKET = {
    "event_id": "sr:match:test",
    "kickoff": "2026-12-20",
    "league": {
        "venue_rates": {"home": {"btts": 0.5, "clean_sheet": 0.3}},
        "count_rates": {"home": {"corners_for": 5.0}},
    },
    "home": {
        "venue_rates": {
            "home": {
                "btts": {"hits": 4, "n": 6},
                "clean_sheet": {"hits": 4, "n": 6},
                "ht_win": {"hits": 4, "n": 6},
            }
        },
        "count_rates": {"home": {"corners_for": {"total": 36, "n": 6}}},
        "standings_trajectory": [
            {"round": 1, "position": 10},
            {"round": 2, "position": 7},
            {"round": 3, "position": 4},
        ],
        "upcoming_dates": ["2026-12-27", "2027-01-03"],
        "usual_xi": ["A"] * 11,
        "formation": "4-2-3-1",
        "top_scorer_goals": 5,
        "team_goals": 20,
    },
    "away": {},
    "h2h": [
        {"date": "2025-01-01", "same_competition": True, "home_goals": 2, "away_goals": 1},
        {"date": "2025-06-01", "same_competition": True, "home_goals": 1, "away_goals": 1},
        {"date": "2026-01-01", "same_competition": True, "home_goals": 3, "away_goals": 0},
        {"date": "2020-01-01", "same_competition": True, "home_goals": 5, "away_goals": 5},
    ],
}


class ShadowTests(unittest.TestCase):
    def test_record_only_and_input_not_mutated(self):
        packet = copy.deepcopy(PACKET)
        before = copy.deepcopy(packet)
        row = derive_shadow_record(packet)
        self.assertEqual(packet, before)
        self.assertTrue(row["record_only"])
        self.assertEqual(row["live_effect"], "none")

    def test_rates_shrink_toward_league(self):
        row = derive_shadow_record(PACKET)
        btts = row["teams"]["home"]["venue_rates"]["home"]["btts"]
        self.assertEqual(btts["status"], "usable")
        self.assertLess(btts["shrunk_rate"], btts["rate"])
        self.assertGreater(btts["shrunk_rate"], 0.5)

    def test_missing_and_thin_are_honest(self):
        packet = copy.deepcopy(PACKET)
        packet["home"]["venue_rates"]["home"]["btts"] = {"hits": 1, "n": 2}
        row = derive_shadow_record(packet)
        self.assertEqual(
            row["teams"]["home"]["venue_rates"]["home"]["btts"]["status"],
            "thin_sample",
        )
        self.assertEqual(
            row["teams"]["away"]["venue_rates"]["away"]["btts"]["status"],
            "not_publicly_available",
        )

    def test_inconsistent_rate_rejected(self):
        packet = copy.deepcopy(PACKET)
        packet["home"]["venue_rates"]["home"]["btts"] = {"hits": 7, "n": 6}
        row = derive_shadow_record(packet)
        self.assertEqual(
            row["teams"]["home"]["venue_rates"]["home"]["btts"]["status"],
            "not_publicly_available",
        )

    def test_h2h_d25_limits(self):
        row = derive_shadow_record(PACKET)
        self.assertEqual(row["h2h_d25"]["qualifying_meetings"], 3)
        self.assertEqual(row["h2h_d25"]["max_total_move_pct"], 10)
        packet = copy.deepcopy(PACKET)
        packet["h2h"] = packet["h2h"][:2]
        self.assertFalse(derive_shadow_record(packet)["h2h_d25"]["usable_for_total"])

    def test_bool_and_negative_goals_rejected(self):
        packet = copy.deepcopy(PACKET)
        packet["home"]["venue_rates"]["home"]["btts"] = {"hits": True, "n": 6}
        packet["h2h"][0]["home_goals"] = -1
        row = derive_shadow_record(packet)
        self.assertEqual(
            row["teams"]["home"]["venue_rates"]["home"]["btts"]["status"],
            "not_publicly_available",
        )
        self.assertEqual(row["h2h_d25"]["qualifying_meetings"], 2)
        self.assertFalse(row["h2h_d25"]["usable_for_total"])

    def test_no_live_caller_in_engine_files(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        offenders = []
        for name in os.listdir(root):
            if not name.endswith(".py") or name == "sportybet_stats_shadow.py":
                continue
            with open(os.path.join(root, name), encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
                # The ledger naming this file display only is tracing,
                # not a caller. Any import of it anywhere still fails.
                if "import sportybet_stats_shadow" in text or (
                    name != "consumption_ledger.py"
                    and "sportybet_stats_shadow" in text
                ):
                    offenders.append(name)
        self.assertEqual(offenders, [])

    def test_quarantine(self):
        row = derive_shadow_record(PACKET)
        self.assertEqual(
            row["quarantined"]["win_probability"],
            "odds_derived_not_independent",
        )


if __name__ == "__main__":
    unittest.main()
