#!/usr/bin/env python3
"""Tests for livescore_join.py (the enrich join — THE critical piece).

The prep file under test is built from REAL Phase A output: the referee
row is distilled from the saved a26 referee_seasonstats payload (Hooper,
n=4, 23Y/2R/3 pens) with the real Phase A parser, and the top-cards
block from the saved a23 payload with the real Phase A parser. The join
must carry those real values into a packet record.

Run from the staging dir:
  python3 -m unittest tests.test_livescore_join -v
No network.
"""

import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_STAGING = os.path.dirname(_HERE)
if _STAGING not in sys.path:
    sys.path.insert(0, _STAGING)

from livescore_referee import (  # noqa: E402 — real Phase A parsers
    parse_referee_seasonstats, parse_topcards,
)
from livescore_join import (  # noqa: E402
    join_into_record, load_livescore_packet, load_livescore_prep,
    phaseb_block_for, prep_block_for, referee_averages_cell,
    season_top_cards_cell, summarize_join,
)

FIXTURES = os.path.join(_HERE, "fixtures")
DATE = "2026-12-05"
GOLDEN = "sr:match:72221462"
SEASON = 140756


def _load(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f)


def _real_prep():
    """A prep file built from the real a26 + a23 evidence payloads."""
    ref_row = parse_referee_seasonstats(
        _load("a26_referee_seasonstats.json"), 79902, SEASON)
    ref_row["fetched_at"] = "2026-12-05T22:05:00+01:00"
    ref_row["source"] = "stats.fn.sportradar.com/sportybet referee_seasonstats/79902/140756"
    topcards = parse_topcards(_load("a23_topcards_s_t.json"), SEASON)
    topcards["fetched_at"] = "2026-12-05T22:05:00+01:00"
    topcards["source"] = "stats.fn.sportradar.com/sportybet stats_season_topcards/140756"
    return {
        "schema_version": 1, "step": "prep", "date": DATE,
        "generated_at_wat": "2026-12-05T22:05:00+01:00",
        "families": ["referee", "topcards"],
        "counts": {"fixtures": 2},
        "livescore": {
            "referee_avg": {
                GOLDEN: dict(ref_row, event_id=GOLDEN, resolution="gismo_id",
                             season_source="match_info.data.season._id"),
                "sr:match:99999999": {
                    "event_id": "sr:match:99999999",
                    "coverage": "season_unknown",
                    "reason": "no season id from match_info or the day-list"},
            },
            "season_topcards": {str(SEASON): topcards},
        },
        "notes": [],
    }


class RefereeCellTests(unittest.TestCase):
    def test_hooper_real_row_is_weak_prior_not_driver(self):
        prep = _real_prep()
        row = prep["livescore"]["referee_avg"][GOLDEN]
        cell = referee_averages_cell(row, DATE)
        self.assertEqual(cell["value"], 6.25)  # 25 cards / 4 matches
        self.assertEqual(cell["status"], "Insufficient sample")  # n=4 < 10
        self.assertIn("weak prior", cell["note"])
        self.assertIn("23 yellow", cell["note"])
        self.assertEqual(cell["retrieved_at"], "2026-12-05T22:05:00+01:00")

    def test_usable_row_is_verified(self):
        row = {"referee_id": 1, "season_id": 2, "n_matches": 12,
               "yellow": 40, "red": 2, "penalties": 3, "totalcards": 42,
               "cards_per_game": 3.5, "weak_prior": False, "usable": True,
               "fetched_at": "2026-12-05T22:05:00+01:00"}
        cell = referee_averages_cell(row, DATE)
        self.assertEqual(cell["value"], 3.5)
        self.assertEqual(cell["status"], "Verified")

    def test_coverage_row_is_npa_with_reason(self):
        prep = _real_prep()
        row = prep["livescore"]["referee_avg"]["sr:match:99999999"]
        cell = referee_averages_cell(row, DATE)
        self.assertIsNone(cell["value"])
        self.assertEqual(cell["status"], "Not publicly available")
        self.assertIn("season", cell["note"])

    def test_no_prep_row_is_npa(self):
        cell = referee_averages_cell(None, DATE)
        self.assertIsNone(cell["value"])
        self.assertEqual(cell["status"], "Not publicly available")


class TopCardsCellTests(unittest.TestCase):
    def test_top_cards_filtered_by_team_uid_no_names(self):
        prep = _real_prep()
        # a23 is the two-param sample (season 140756, team uid 17):
        # 12 players, all with team_uids [17].
        cell = season_top_cards_cell(prep, SEASON, 17, 999, DATE)
        self.assertEqual(cell["status"], "Verified")
        self.assertEqual(len(cell["value"]["home"]), 5)  # top 5, limit
        self.assertEqual(cell["value"]["away"], [])  # uid 999: no players
        for p in cell["value"]["home"]:
            self.assertNotIn("player_name_quarantined", p)
            self.assertNotIn("name", p)
            self.assertIn("player_id", p)
            self.assertIn("total_cards", p)
        # Sorted by total cards descending (parse_topcards sorts).
        totals = [p["total_cards"] for p in cell["value"]["home"]]
        self.assertEqual(totals, sorted(totals, reverse=True))

    def test_unknown_season_is_npa(self):
        prep = _real_prep()
        cell = season_top_cards_cell(prep, 12345, 17, 18, DATE)
        self.assertIsNone(cell["value"])
        self.assertEqual(cell["status"], "Not publicly available")


class BlockTests(unittest.TestCase):
    def test_prep_block_carries_row_and_season_block(self):
        prep = _real_prep()
        block = prep_block_for(prep, GOLDEN, SEASON, 38, 44, DATE)
        self.assertEqual(block["status"], "ok")
        self.assertEqual(block["referee_avg"]["cards_per_game"], 6.25)
        self.assertEqual(block["season_topcards"]["season_id"], SEASON)

    def test_prep_block_no_prep_file(self):
        block = prep_block_for(None, GOLDEN, SEASON, 38, 44, DATE)
        self.assertEqual(block["status"], "no_livescore_prep")
        self.assertIsNone(block["referee_avg"])

    def test_prep_block_carries_h2h_from_prep_file_not_packet(self):
        # Found by the live join proof (5 Dec): H2H lives in the prep
        # file (run_prep_phaseb merges it there); the packet has no h2h
        # key, so the phaseb block can never carry it. It is surfaced
        # here, in the prep block.
        prep = _real_prep()
        prep["livescore"]["h2h"] = {
            GOLDEN: {"match_id": 72221462, "home_uid": 38, "away_uid": 44,
                     "last_matches_between_teams": [
                         {"match_id": 72221462, "kickoff_uts": 1796473800,
                          "home_uid": 38, "away_uid": 44,
                          "result": {"home": 3, "away": 0, "winner": "home"}}],
                     "versus_totals": {"totalmatches": 93}},
            "sr:match:111111114287365": {
                "event_id": "sr:match:111111114287365",
                "coverage": "no_team_uids",
                "reason": "home/away uid not in the day-list"},
        }
        block = prep_block_for(prep, GOLDEN, SEASON, 38, 44, DATE)
        self.assertEqual(block["h2h"]["match_id"], 72221462)
        self.assertEqual(len(block["h2h"]["last_matches_between_teams"]), 1)
        phantom = prep_block_for(prep, "sr:match:111111114287365",
                                 SEASON, None, None, DATE)
        self.assertEqual(phantom["h2h"]["coverage"], "no_team_uids")
        # summarize counts only real H2H rows, never coverage rows.
        enrichment = {}
        for eid in (GOLDEN, "sr:match:111111114287365"):
            rec = {"eventId": eid, "enrichment": {"referee": {}}}
            join_into_record(rec, rec["enrichment"]["referee"], eid, SEASON,
                             38, 44, {}, prep, None, DATE)
            enrichment[eid] = rec
        counts = summarize_join(enrichment, prep, None)
        self.assertEqual(counts["phaseb_h2h_ok"], 1)

    def test_phaseb_block_formation_vs_usual(self):
        packet = {"generated_at_wat": "2026-12-05T12:05:00+01:00",
                  "livescore": {GOLDEN: {
                      "event_id": GOLDEN,
                      "squads": {"status": "ok",
                                 "home": {"formation": "4-2-3-1"},
                                 "away": {"formation": "4-2-3-1"}},
                      "h2h": {"status": "ok"},
                      "match_get": {"status": "ok"}}}}
        block = phaseb_block_for(packet, GOLDEN,
                                 {"home": "4-4-2", "away": "4-2-3-1"}, DATE)
        self.assertEqual(block["status"], "ok")
        self.assertEqual(block["formation_vs_usual"],
                         {"home": "changed", "away": "same"})

    def test_phaseb_block_no_packet(self):
        block = phaseb_block_for(None, GOLDEN, {}, DATE)
        self.assertEqual(block["status"], "no_livescore_packet")


class JoinTests(unittest.TestCase):
    def test_join_into_record_carries_averages_and_top_cards(self):
        prep = _real_prep()
        rec = {"eventId": GOLDEN}
        fam_referee = {}
        prep_status, phaseb_status = join_into_record(
            rec, fam_referee, GOLDEN, SEASON, 38, 44,
            {"home": "4-4-2", "away": "4-2-3-1"}, prep, None, DATE)
        self.assertEqual(prep_status, "ok")
        self.assertEqual(phaseb_status, "no_livescore_packet")
        self.assertEqual(fam_referee["referee_averages"]["value"], 6.25)
        self.assertEqual(fam_referee["season_top_cards"]["status"], "Verified")
        self.assertEqual(rec["livescore_prep"]["referee_avg"]["n_matches"], 4)
        # Top-cards cell used team uid 17 in the a23 sample; with the
        # fixture's real uids (38/44) the value is empty lists — the
        # join still attaches the block, honestly empty.
        self.assertEqual(rec["livescore_prep"]["season_topcards"]["season_id"],
                         SEASON)

    def test_join_with_missing_files_is_fail_closed(self):
        rec = {"eventId": GOLDEN}
        fam_referee = {}
        prep_status, phaseb_status = join_into_record(
            rec, fam_referee, GOLDEN, SEASON, 38, 44, {}, None, None, DATE)
        self.assertEqual(prep_status, "no_livescore_prep")
        self.assertEqual(phaseb_status, "no_livescore_packet")
        self.assertEqual(fam_referee["referee_averages"]["status"],
                         "Not publicly available")
        self.assertEqual(fam_referee["season_top_cards"]["status"],
                         "Not publicly available")

    def test_loaders(self):
        with tempfile.TemporaryDirectory() as tmp:
            prep = _real_prep()
            with open(os.path.join(tmp, "livescore_prep_%s.json" % DATE), "w") as f:
                json.dump(prep, f)
            loaded, note = load_livescore_prep(tmp, DATE)
            self.assertIsNone(note)
            self.assertEqual(loaded["date"], DATE)
            missing, note2 = load_livescore_packet(tmp, DATE)
            self.assertIsNone(missing)
            self.assertIn("missing", note2)

    def test_summarize_join(self):
        prep = _real_prep()
        enrichment = {}
        for eid in (GOLDEN, "sr:match:99999999"):
            rec = {"eventId": eid, "enrichment": {"referee": {}}}
            join_into_record(rec, rec["enrichment"]["referee"], eid, SEASON,
                             38, 44, {}, prep, None, DATE)
            enrichment[eid] = rec
        counts = summarize_join(enrichment, prep, None)
        self.assertEqual(counts["fixtures"], 2)
        self.assertEqual(counts["referee_avg_valued"], 1)
        self.assertEqual(counts["referee_avg_weak_prior"], 1)
        self.assertEqual(counts["referee_avg_usable"], 0)
        self.assertEqual(counts["top_cards_valued"], 2)
        self.assertEqual(counts["prep_ok"], 2)


if __name__ == "__main__":
    unittest.main()
