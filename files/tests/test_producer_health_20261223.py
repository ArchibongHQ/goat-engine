"""Producer health roots, 23 Dec 2026.

Weather read zero although the accepted MET Norway config sat in the
canonical project .env, because goat_env only looked beside the copied
script. Real xG read zero although football-data xG was consumed on
one fixture and APWin shadow covered both teams on others, because
the coverage rows were hand built. Football-data read as plain ok at
seven of eighty six with no eligible denominator. Learning health
failed with the closing reason naming only football-data, hiding the
missing bookmaker closing capture, and compressed closing rows were
not read back at all.
"""
import gzip
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import goat_env
import producer_health
import scoring


class GoatEnvCanonicalTest(unittest.TestCase):
    def test_copied_script_finds_canonical_env(self):
        with tempfile.TemporaryDirectory() as td:
            canonical = os.path.join(td, "canonical.env")
            with open(canonical, "w") as fh:
                fh.write("GOAT_WEATHER_CONTACT=github.com/a/b\n")
            missing = os.path.join(td, "run-folder", ".env")
            self.assertEqual(
                goat_env._find_env_file(
                    default=missing, canonical=canonical),
                canonical)

    def test_explicit_and_relative_win_over_canonical(self):
        with tempfile.TemporaryDirectory() as td:
            canonical = os.path.join(td, "canonical.env")
            relative = os.path.join(td, ".env")
            for path in (canonical, relative):
                with open(path, "w") as fh:
                    fh.write("X=1\n")
            self.assertEqual(
                goat_env._find_env_file(
                    default=relative, canonical=canonical),
                relative)
            self.assertEqual(
                goat_env._find_env_file(
                    explicit=canonical, default=relative,
                    canonical=relative),
                canonical)


def _write(run, name, doc):
    with open(os.path.join(run, name), "w") as fh:
        json.dump(doc, fh)


class ProducerHealthTest(unittest.TestCase):
    def _run(self, td):
        _write(td, "fixtures.json", [
            {"eventId": "sr:match:1"}, {"eventId": "sr:match:2"},
            {"eventId": "sr:match:3"}])
        _write(td, "football_data.json", {"blocks": {
            "sr:match:1": {"covered": True, "division": "G1",
                           "xg": {"home_season_xg_for": 1.4,
                                  "away_season_xg_for": 1.1}},
            "sr:match:2": {"covered": False,
                           "reason": "league not in the 21 divisions"},
            "sr:match:3": {"covered": False,
                           "reason": "league not in the 21 divisions"}}})
        _write(td, "apwin_xg_shadow.json", {
            "shadow": True, "affects_selections": False,
            "coverage": {"fixtures_both_teams": 2,
                         "fixtures_any_team": 2}})
        _write(td, "xg_prep_2026-12-23.json", {
            "status": "refused",
            "failure": "every CLI chunk refused, balance 0"})
        _write(td, "events.json", [
            {"eventId": "sr:match:1",
             "external": {"weather": {"value": {"temp_c": 20}}}},
            {"eventId": "sr:match:2",
             "external": {"weather": {"value": None,
                                      "error": "no stadium coords"}}},
            {"eventId": "sr:match:3",
             "external": {"weather": {"value": None,
                                      "error": "no stadium coords"}}}])
        _write(td, "verdicts.json", {"verdicts": [
            {"eventId": "sr:match:1", "xg_source": "football-data",
             "xg_kind": "real", "apwin_xg": {"home": 1}},
            {"eventId": "sr:match:2", "xg_source": "none",
             "xg_kind": "none", "apwin_xg": {"home": 1}},
            {"eventId": "sr:match:3", "xg_source": "none",
             "xg_kind": "none"}]})
        _write(td, "scores.json", {"summary": {"clv": {
            "closing_price_coverage": 0.0, "n_picks": 2,
            "n_with_closing_price": 0}}})

    def test_counts_lawful_xg_and_names_unavailable(self):
        with tempfile.TemporaryDirectory() as td:
            self._run(td)
            report = producer_health.build_report(td, "2026-12-23")
            by_name = {s["name"]: s for s in report["sources"]}
            xg = by_name["Real expected goals"]
            self.assertEqual(xg["fixtures_covered"], 1)
            self.assertEqual(xg["status"], "named_unavailable")
            self.assertIn("football-data", xg["unavailable_reason"])
            self.assertIn("APWin shadow both teams 2",
                          xg["unavailable_reason"])
            self.assertIn("balance 0", xg["unavailable_reason"])
            fd = by_name["Football data"]
            self.assertEqual(fd["fixtures_covered"], 1)
            self.assertEqual(fd["eligible_total"], 1)
            self.assertEqual(fd["unavailable_named"], 2)
            self.assertEqual(fd["status"], "named_unavailable")
            wx = by_name["Weather"]
            self.assertEqual(wx["fixtures_covered"], 1)
            self.assertEqual(wx["unavailable_named"], 2)
            learn = by_name["Learning closing prices"]
            self.assertEqual(learn["status"], "dead")
            self.assertIn("closing capture", learn["error"])
            proof = report["consumption_proof"]
            self.assertEqual(
                proof["verdicts_xg_source"]["football-data"], 1)
            self.assertEqual(proof["verdicts_apwin_shadow"], 2)
            self.assertEqual(proof["events_weather_value"], 1)


class ClosingReadbackTest(unittest.TestCase):
    def test_compressed_closing_rows_are_read(self):
        with tempfile.TemporaryDirectory() as td:
            os.makedirs(os.path.join(td, "closing_odds"))
            path = os.path.join(
                td, "closing_odds", "2026-12-22.jsonl.gz")
            with gzip.open(path, "wt") as fh:
                fh.write(json.dumps({"eventId": "sr:match:1"}) + "\n")
            rows = scoring.load_closing_rows(td, "2026-12-22")
            self.assertEqual(len(rows), 1)

    def test_missing_close_reason_names_bookmaker_first(self):
        pick = {"verdict": "SELECTION", "eventId": "sr:match:1",
                "odds": 2.0, "kickoff_wat": "2026-12-22 17:00:00+01:00"}
        rows, _summary = scoring.score_board(
            [pick], {}, {}, [],
            fd=({}, {}, {}, "2026-12-22"))
        reason = rows[0]["clv"]["reason"]
        self.assertIn("bookmaker closing capture", reason)
        self.assertLess(reason.index("bookmaker"),
                        reason.index("football-data"))


if __name__ == "__main__":
    unittest.main()
