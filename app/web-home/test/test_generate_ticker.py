#!/usr/bin/env python3
"""Tests for generate_ticker.py. Run: python3 -m unittest -v
Also runs under pytest if it is installed. No third party packages.
"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from generate_ticker import Refused, build_ticker, hit_rate_percent

RAW_15DEC = (Path(__file__).resolve().parent / "fixtures"
             / "ticker-hits-2026-12-15.json")


def scores(wins=2, losses=1, pushes=1, half=0, date="2026-12-15"):
    hits = [{
        "fixture": f"Team {i} v Team {i + 10}",
        "league": "Test League",
        "market": "Handicap",
        "outcome": "Away (0)",
        "odds": 2.0,
        "result": "1-4",
    } for i in range(wins)]
    graded = wins + losses + pushes + half
    return {
        "date": date,
        "summary": {"n": graded + 4, "n_graded": graded, "n_win": wins,
                    "n_loss": losses, "n_push": pushes, "n_half": half},
        "hits": hits,
    }


class TestHitRate(unittest.TestCase):
    def test_15dec_rate(self):
        self.assertEqual(hit_rate_percent(36, 15), 70.6)

    def test_pushes_sit_outside_rate(self):
        ticker = build_ticker(scores(wins=3, losses=1, pushes=9),
                              "2026-12-15")
        self.assertEqual(ticker["hit_rate_text"], "75.0%")

    def test_rounds_half_up(self):
        self.assertEqual(hit_rate_percent(1, 15), 6.3)

    def test_no_decided_picks(self):
        self.assertIsNone(hit_rate_percent(0, 0))


class TestBuild(unittest.TestCase):
    def test_lead_chip_and_label_travel_together(self):
        ticker = build_ticker(scores(), "2026-12-15", today="2026-12-16")
        self.assertEqual(ticker["lead_text"],
                         "Yesterday's hits 2 \u00b7 15 Dec 2026 \u00b7 66.7%")
        self.assertEqual(ticker["chip_mobile_text"],
                         "Hits 2 \u00b7 15 Dec \u00b7 66.7%")
        self.assertIn("15 December 2026, 2 hits, 66.7 percent",
                      ticker["aria_label"])

    def test_stale_snapshot_does_not_say_yesterday(self):
        # 15 Dec read on 26 Dec is a dated snapshot, not yesterday.
        ticker = build_ticker(scores(), "2026-12-15", today="2026-12-26")
        self.assertEqual(ticker["lead_text"],
                         "Scored hits 2 \u00b7 15 Dec 2026 \u00b7 66.7%")
        self.assertNotIn("Yesterday", ticker["aria_label"])
        self.assertNotIn("Yesterday", ticker["markup"])
        fresh = build_ticker(scores(), "2026-12-15", today="2026-12-16")
        self.assertIn("Yesterday's hits 2", fresh["lead_text"])

    def test_odds_print_two_decimals(self):
        ticker = build_ticker(scores(), "2026-12-15")
        self.assertEqual(ticker["hits"][0]["odds_text"], "2.00")
        self.assertIn(">2.00<", ticker["markup"])
        self.assertIn(">FT 1-4<", ticker["markup"])

    def test_markup_duplicate_hidden_first_copy_readable(self):
        ticker = build_ticker(scores(wins=2), "2026-12-15")
        markup = ticker["markup"]
        self.assertEqual(markup.count('class="ht__item">'), 2)
        self.assertEqual(
            markup.count('class="ht__item" aria-hidden="true"'), 2)
        self.assertIn('<ul class="ht__list" '
                      'aria-hidden="true" inert>', markup)
        self.assertEqual(markup.count("Won: "), 4)

    def test_markup_escapes_fixture_text(self):
        data = scores(wins=1)
        data["hits"][0]["fixture"] = 'A <script>alert(1)</script> v B'
        markup = build_ticker(data, "2026-12-15")["markup"]
        self.assertNotIn("<script>alert", markup)
        self.assertIn("&lt;script&gt;", markup)

    def test_zero_wins_renders_nothing(self):
        ticker = build_ticker(scores(wins=0, losses=3, pushes=0),
                              "2026-12-15")
        self.assertFalse(ticker["render"])
        self.assertEqual(ticker["markup"], "")


class TestRefusals(unittest.TestCase):
    def test_wrong_date_refused(self):
        with self.assertRaises(Refused):
            build_ticker(scores(date="2026-12-14"), "2026-12-15")

    def test_missing_date_refused(self):
        data = scores()
        del data["date"]
        with self.assertRaises(Refused):
            build_ticker(data, "2026-12-15")

    def test_hits_length_mismatch_refused(self):
        data = scores()
        data["hits"].pop()
        with self.assertRaisesRegex(Refused, "count mismatch"):
            build_ticker(data, "2026-12-15")

    def test_graded_sum_mismatch_refused(self):
        data = scores()
        data["summary"]["n_graded"] += 1
        with self.assertRaisesRegex(Refused, "count mismatch"):
            build_ticker(data, "2026-12-15")

    def test_graded_over_picks_refused(self):
        data = scores()
        data["summary"]["n"] = data["summary"]["n_graded"] - 1
        with self.assertRaisesRegex(Refused, "count mismatch"):
            build_ticker(data, "2026-12-15")

    def test_stated_hit_rate_mismatch_refused(self):
        data = scores()
        data["summary"]["hit_rate"] = 0.99
        with self.assertRaisesRegex(Refused, "hit_rate"):
            build_ticker(data, "2026-12-15")


class TestMissingFields(unittest.TestCase):
    def test_missing_field_hit_dropped_and_flagged(self):
        data = scores(wins=3)
        del data["hits"][1]["odds"]
        ticker = build_ticker(data, "2026-12-15")
        self.assertEqual(ticker["win_count"], 3)
        self.assertEqual(ticker["rendered_count"], 2)
        self.assertEqual(ticker["dropped"], [{
            "index": 1,
            "fixture": "Team 1 v Team 11",
            "missing_fields": ["odds"],
        }])

    def test_empty_and_invalid_fields_dropped(self):
        data = scores(wins=3)
        data["hits"][0]["fixture"] = "  "
        data["hits"][2]["odds"] = "1.58"
        ticker = build_ticker(data, "2026-12-15")
        self.assertEqual(ticker["rendered_count"], 1)
        self.assertEqual([d["missing_fields"] for d in ticker["dropped"]],
                         [["fixture"], ["odds"]])

    def test_all_hits_dropped_refused(self):
        data = scores(wins=1)
        del data["hits"][0]["result"]
        with self.assertRaises(Refused):
            build_ticker(data, "2026-12-15")


class TestCli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable,
             str(Path(__file__).resolve().parents[1] / "tools" / "generate_ticker.py"), *args],
            capture_output=True, text=True)

    def test_missing_file_refused_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "ticker.json"
            proc = self.run_cli(str(Path(tmp) / "nope.json"),
                                "--expected-date", "2026-12-15",
                                "--out", str(out))
            self.assertEqual(proc.returncode, 2)
            self.assertIn("REFUSED", proc.stderr)
            self.assertFalse(out.exists())

    def test_cli_writes_json_and_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "scores.json"
            out = Path(tmp) / "ticker.json"
            markup = Path(tmp) / "ticker.html"
            src.write_text(json.dumps(scores()), encoding="utf-8")
            proc = self.run_cli(str(src), "--expected-date", "2026-12-15",
                                "--out", str(out),
                                "--markup-out", str(markup))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(out.read_text())["win_count"], 2)
            self.assertIn("hits-ticker", markup.read_text())


@unittest.skipUnless(RAW_15DEC.exists(), "15 Dec fixture not present")
class TestReal15Dec(unittest.TestCase):
    def test_36_real_hits_70_point_6(self):
        data = json.loads(RAW_15DEC.read_text(encoding="utf-8"))
        ticker = build_ticker(copy.deepcopy(data), "2026-12-15",
                              today="2026-12-16")
        self.assertEqual(ticker["win_count"], 36)
        self.assertEqual(ticker["rendered_count"], 36)
        self.assertEqual(ticker["loss_count"], 15)
        self.assertEqual(ticker["push_count"], 1)
        self.assertEqual(ticker["graded_count"], 52)
        self.assertEqual(ticker["pick_count"], 56)
        self.assertEqual(ticker["hit_rate_text"], "70.6%")
        self.assertEqual(ticker["dropped"], [])
        self.assertEqual(
            ticker["lead_text"],
            "Yesterday's hits 36 \u00b7 15 Dec 2026 \u00b7 70.6%")
        vizela = [h for h in ticker["hits"]
                  if h["fixture"].startswith("FC Vizela")][0]
        self.assertEqual(vizela["odds_text"], "2.00")
        self.assertTrue(all(len(h["odds_text"].split(".")[1]) == 2
                            for h in ticker["hits"]))


if __name__ == "__main__":
    unittest.main()
