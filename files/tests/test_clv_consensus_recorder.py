#!/usr/bin/env python3
"""Per-pick consensus CLV recorder (14 Dec 2026).

Gap: CLV hierarchy usable coverage 0.2534 with
football_data_consensus/soft_close = 0 rows -- no per-pick consensus
CLV was recorded in scores.json. Causes pinned here:
  1. consensus was fallback-only (never recorded beside a bookie close);
  2. load_fd_consensus_index read parsed.json only, while the acquired
     feed is often parsed.json.gz only;
  3. scoring read the scored run's own pre-match parsed.json, which by
     construction cannot contain that day's closing rows (they publish
     in the next refresh, landing in a later run folder).
Reference-only doctrine: consensus never becomes a pick input and the
headline CLV precedence (bookie close first) is unchanged.
"""
import gzip
import json
import math
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clv as clv_mod
import delta_readings as dr
import scoring

DATE = "2026-12-13"
FD_ROW = {"Date": DATE, "HomeTeam": "Arsenal", "AwayTeam": "Bournemouth",
          "AvgCH": 1.80, "AvgCD": 3.60, "AvgCA": 4.20,
          "MaxCH": 1.85, "MaxCD": 3.70, "MaxCA": 4.40,
          "BFECH": 1.82, "BFECD": 3.65, "BFECA": 4.30,
          "AvgC>2.5": 1.90, "AvgC<2.5": 1.95}
BLOCK = {"eventId": "sr:match:1", "covered": True, "division": "E0",
         "home_team": {"football_data_name": "Arsenal"},
         "away_team": {"football_data_name": "Bournemouth"},
         "data_through": "2026-12-06"}
VERDICT = {"eventId": "sr:match:1", "verdict": "SELECTION",
           "home": "Arsenal", "away": "Bournemouth",
           "league": "Premier League", "kickoff_wat": "2026-12-13T17:30:00+01:00",
           "market": "1X2", "market_family": "1x2", "market_id": "1",
           "specifier": "", "outcome": "Home", "odds": 2.00,
           "confidence": 0.6, "slip_eligible": True}
RESULTS = {"sr:match:1": {"home_score": 2, "away_score": 0,
                          "ht_home": 1, "ht_away": 0}}
BOOKIE_CLOSE = {"sr:match:1": [{"market_id": "1", "specifier": "",
                                "outcome": "Home", "odds": 1.90,
                                "retrieved_at": "2026-12-13T16:25:00+00:00",
                                "reference": "bookie_close",
                                "source": "bookie:close", "usable": True}]}


def _fd(row=FD_ROW):
    index = {("E0", "Arsenal", "Bournemouth", DATE): row} if row else {}
    meta = {"generated_at": "2026-12-14T01:00:00",
            "latest_date_by_division": {"E0": DATE},
            "n_closing_rows": len(index)}
    return index, meta, {"sr:match:1": BLOCK}, DATE


class ConsensusRecorder(unittest.TestCase):
    def test_recorded_beside_bookie_close_headline_unchanged(self):
        rows, summary = scoring.score_board(
            [dict(VERDICT)], RESULTS, BOOKIE_CLOSE, fd=_fd())
        row = rows[0]
        # Headline stays the SportyBet close.
        self.assertEqual(row["clv"]["reference"], "bookie_close")
        self.assertAlmostEqual(row["clv"]["clv_log"],
                               round(math.log(2.00 / 1.90), 4))
        # Consensus is its own per-pick field beside it.
        cons = row["consensus_clv"]
        self.assertEqual(cons["consensus_clv"], "available")
        self.assertEqual(cons["reference"], "football_data_consensus")
        self.assertEqual(cons["closing_source_tier"], "soft")
        self.assertTrue(cons["reference_only"])
        self.assertAlmostEqual(cons["consensus_clv_log"],
                               round(math.log(2.00 / 1.80), 4))
        self.assertEqual(cons["consensus"]["AvgCH"], 1.80)
        block = summary["consensus_clv"]
        self.assertEqual(block["n_with_consensus_close"], 1)
        self.assertEqual(block["consensus_coverage"], 1.0)
        # Headline mean is still SportyBet-tier only.
        self.assertEqual(summary["clv"]["headline_n"], 1)

    def test_fallback_headline_and_side_field_agree(self):
        rows, _ = scoring.score_board([dict(VERDICT)], RESULTS, {}, fd=_fd())
        self.assertEqual(rows[0]["clv"]["reference"],
                         "football_data_consensus")
        self.assertEqual(rows[0]["consensus_clv"]["consensus_clv"],
                         "available")

    def test_missing_closing_row_is_not_available_with_reason(self):
        rows, summary = scoring.score_board(
            [dict(VERDICT)], RESULTS, BOOKIE_CLOSE, fd=_fd(row=None))
        cons = rows[0]["consensus_clv"]
        self.assertEqual(cons["consensus_clv"], "not_available")
        self.assertIn("not yet in the E0 CSVs", cons["reason"])
        self.assertEqual(summary["consensus_clv"]["consensus_coverage"], 0.0)
        self.assertIsNone(
            summary["consensus_clv"]["mean_consensus_clv_log"])

    def test_no_feed_loaded_records_reason_not_silence(self):
        rows, _ = scoring.score_board([dict(VERDICT)], RESULTS, BOOKIE_CLOSE)
        cons = rows[0]["consensus_clv"]
        self.assertEqual(cons["consensus_clv"], "not_available")
        self.assertIn("not loaded", cons["reason"])


class ParsedFeedResolution(unittest.TestCase):
    def _write_parsed(self, fd_dir, gz=False, generated="2026-12-14T01:00:00"):
        os.makedirs(fd_dir, exist_ok=True)
        doc = {"generated_at": generated,
               "divisions": {"E0": {"rows": [FD_ROW]}}}
        path = os.path.join(fd_dir, "parsed.json" + (".gz" if gz else ""))
        opener = gzip.open if gz else open
        with opener(path, "wt", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    def test_gz_only_feed_is_indexed(self):
        with tempfile.TemporaryDirectory() as root:
            fd_dir = os.path.join(root, "football_data")
            self._write_parsed(fd_dir, gz=True)
            index, meta = clv_mod.load_fd_consensus_index(
                os.path.join(fd_dir, "parsed.json"))
            self.assertTrue(meta["exists"])
            self.assertTrue(meta["parsed_json"].endswith(".gz"))
            self.assertEqual(meta["n_closing_rows"], 1)
            entry, reason = clv_mod.closing_price_from_football_data(
                VERDICT, index, meta, BLOCK, DATE)
            self.assertIsNone(reason)
            self.assertEqual(entry["odds"], 1.80)

    def test_newest_parsed_across_run_folders_wins(self):
        with tempfile.TemporaryDirectory() as root:
            old_dir = os.path.join(root, DATE, "football_data")
            new_dir = os.path.join(root, "2026-12-14", "football_data")
            old = self._write_parsed(old_dir, gz=True)
            time.sleep(0.02)
            new = self._write_parsed(new_dir)
            self.assertEqual(
                scoring.newest_fd_parsed(old_dir, root), new)
            self.assertNotEqual(old, new)


class DeltaReadingsConsensus(unittest.TestCase):
    def test_hierarchy_reads_consensus_field_without_double_count(self):
        with tempfile.TemporaryDirectory() as root:
            day = os.path.join(root, DATE)
            os.makedirs(day)
            picks = [
                {"eventId": "sr:match:1", "result": "2-0",
                 "clv": {"clv": "available", "reference": "bookie_close",
                         "clv_log": 0.05, "usable": True},
                 "consensus_clv": {"consensus_clv": "available",
                                   "consensus_clv_log": 0.10,
                                   "usable": True},
                 "sharp_clv": {"sharp_clv": "not_available"}},
                {"eventId": "sr:match:2", "result": "1-1",
                 "clv": {"clv": "available",
                         "reference": "football_data_consensus",
                         "clv_log": 0.02, "usable": True},
                 "consensus_clv": {"consensus_clv": "available",
                                   "consensus_clv_log": 0.02,
                                   "usable": True},
                 "sharp_clv": {"sharp_clv": "not_available"}},
            ]
            with open(os.path.join(day, "scores.json"), "w") as fh:
                json.dump({"picks": picks}, fh)
            _draw, clv_rows, audit = dr.collect(root)
            cons = [r for r in clv_rows
                    if r["tier"] == "football_data_consensus"]
            # Pick 1 side field + pick 2 headline; pick 2 side field
            # must not double-count.
            self.assertEqual(len(cons), 2)
            self.assertEqual(audit["clv_picks_no_reference"], 0)


if __name__ == "__main__":
    unittest.main()
