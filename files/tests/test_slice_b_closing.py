#!/usr/bin/env python3
"""Slice B item 8 tests: closing-capture fall-through, re-derivation,
snapshot-book fallback, snapshot-parser fixes.

Runs against the repo copies in files/ (never the live ones).
Usage: python3 tests/test_slice_b_closing.py
Exit 0 = all pass.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import clv as clv_mod  # noqa: E402
import closing_odds as co_mod  # noqa: E402
import scoring  # noqa: E402
# Load the STAGING copy explicitly (importlib, same pattern as
# test_fix3_c7.py): a plain `import closing_odds_snapshot` reuses
# whichever copy an earlier suite module cached in sys.modules, and
# test_e2_real_shape imports the LIVE copy (which predates the
# list-outcomes fix and crashes on list-shaped outcomes). This file
# passed targeted but failed 2 tests in the full suite on exactly
# that stale copy (weekly-review fix round, 8 Dec 2026).
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "closing_odds_snapshot_staging",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                 "closing_odds_snapshot.py"))
snap_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(snap_mod)

KO = "2026-12-05T16:00:00Z"  # kickoff (UTC)


def pick(**kw):
    base = {"eventId": "sr:match:1", "verdict": "SELECTION",
            "market": "Double Chance",
            "market_family": "double_chance", "market_id": "10",
            "specifier": "", "outcome": "Home or Draw", "odds": 1.20,
            "kickoff_wat": KO}
    base.update(kw)
    return base


def cp_entry(odds, usable, seen="2026-12-05T15:30:00Z", **kw):
    e = {"market": "Double Chance", "market_id": "10", "specifier": "",
         "outcome": "Home or Draw", "odds": odds, "retrieved_at": seen,
         "kickoff_utc": KO, "source": "bookie:close",
         "reference": "bookie_close", "usable": usable,
         "usable_why": "test"}
    e.update(kw)
    return e


class TestFallThrough(unittest.TestCase):
    def test_usable_cp_entry_wins(self):
        entry, kind = scoring.closing_entry_for_pick(
            pick(), {"sr:match:1": [cp_entry(1.25, True)]}, [])
        self.assertEqual(entry["odds"], 1.25)
        self.assertTrue(entry["usable"])

    def test_unusable_cp_falls_through_to_usable_jsonl(self):
        # cp says unusable (old stamp); the jsonl row for the same pick
        # is usable -> the usable jsonl price wins.
        jl = [{"eventId": "sr:match:1", "market": "Double Chance",
               "market_id": "10", "specifier": "", "outcome": "Home or Draw",
               "odds_closing": 1.30, "seen_at": "2026-12-05T15:45:00Z",
               "kickoff_utc": KO, "usable": True, "usable_why": "trio"}]
        entry, _ = scoring.closing_entry_for_pick(
            pick(), {"sr:match:1": [cp_entry(1.25, False)]}, jl)
        self.assertEqual(entry["odds"], 1.30)
        self.assertTrue(entry["usable"])

    def test_unusable_cp_with_no_other_source_is_preserved(self):
        # Nothing else to fall through to: the unusable price is still
        # returned (audit trail), never silently dropped.
        entry, _ = scoring.closing_entry_for_pick(
            pick(), {"sr:match:1": [cp_entry(1.25, False)]}, [])
        self.assertEqual(entry["odds"], 1.25)
        self.assertFalse(entry["usable"])

    def test_no_close_anywhere_returns_none(self):
        entry, kind = scoring.closing_entry_for_pick(pick(), {}, [])
        self.assertIsNone(entry)
        self.assertIsNone(kind)


class TestRederivation(unittest.TestCase):
    def _book(self):
        # Full-book jsonl rows for a team-totals pick: Home O/U Over 0.5
        # @1.14 with its Under 0.5 partner @5.50 -> pair overround > 1.
        return [
            {"eventId": "sr:match:2", "market": "Home O/U", "market_id": "19",
             "specifier": "total=0.5", "outcome": "Over 0.5",
             "odds_closing": 1.14, "seen_at": "2026-12-05T15:30:00Z",
             "kickoff_utc": KO, "usable": False,
             "usable_why": "no partner concept for family 'team_totals'"},
            {"eventId": "sr:match:2", "market": "Home O/U", "market_id": "19",
             "specifier": "total=0.5", "outcome": "Under 0.5",
             "odds_closing": 5.50, "seen_at": "2026-12-05T15:30:00Z",
             "kickoff_utc": KO, "usable": False, "usable_why": "x"},
        ]

    def test_team_total_rederived_usable_from_book(self):
        p = pick(eventId="sr:match:2", market="Home O/U",
                 market_family="team_totals", market_id="19",
                 specifier="total=0.5", outcome="Over 0.5", odds=1.10)
        book = scoring._event_book_rows(
            {}, self._book(), "sr:match:2", clv_mod.parse_utc(KO))
        red = scoring._rederive_usable(p, book)
        self.assertIsNotNone(red)
        self.assertTrue(red["usable"])
        self.assertEqual(red["odds"], 1.14)
        self.assertIn("re-derived", red["usable_why"])

    def test_rederivation_needs_the_partner_leg(self):
        # Only the pick's own price, no partner: no book, no rescue.
        rows = [self._book()[0]]
        p = pick(eventId="sr:match:2", market="Home O/U",
                 market_family="team_totals", market_id="19",
                 specifier="total=0.5", outcome="Over 0.5", odds=1.10)
        book = scoring._event_book_rows(
            {}, rows, "sr:match:2", clv_mod.parse_utc(KO))
        self.assertIsNone(scoring._rederive_usable(p, book))

    @unittest.skip("AH pin lift (Decision 1) pending Peter's ruling "
                    "-- review I7; the pin stands, so these tests must not "
                    "land as passing assertions")
    def test_ah_rescued_by_rederivation(self):
        # Decision 1 (AH pin lifted, 6 Dec 2026): an AH line pair in
        # the book DOES make the pick usable here. Home (+1.5) @ 1.40
        # with Away (-1.5) @ 3.20 sums to overround 1.027 > 1.
        rows = [
            {"eventId": "sr:match:3", "market": "Handicap", "market_id": "16",
             "specifier": "hcp=1.5", "outcome": "Home (+1.5)",
             "odds_closing": 1.40, "seen_at": "2026-12-05T15:30:00Z",
             "kickoff_utc": KO, "usable": False, "usable_why": "no partner"},
            {"eventId": "sr:match:3", "market": "Handicap", "market_id": "16",
             "specifier": "hcp=1.5", "outcome": "Away (-1.5)",
             "odds_closing": 3.20, "seen_at": "2026-12-05T15:30:00Z",
             "kickoff_utc": KO, "usable": False, "usable_why": "no partner"},
        ]
        p = pick(eventId="sr:match:3", market="Handicap",
                 market_family="asian_handicap", market_id="16",
                 specifier="hcp=1.5", outcome="Home (+1.5)", odds=1.35)
        book = scoring._event_book_rows(
            {}, rows, "sr:match:3", clv_mod.parse_utc(KO))
        red = scoring._rederive_usable(p, book)
        self.assertIsNotNone(red)
        self.assertTrue(red["usable"])
        self.assertEqual(red["odds"], 1.40)
        self.assertIn("re-derived", red["usable_why"])

    @unittest.skip("AH pin lift (Decision 1) pending Peter's ruling "
                    "-- review I7; the pin stands, so these tests must not "
                    "land as passing assertions")
    def test_ah_pair_usable_at_capture(self):
        # Decision 1: closing_quote_for corroborates an AH line pair.
        # Home (-1.5) @ 2.60 with Away (+1.5) @ 1.46 (the live
        # test_fix3_c7.py fixture pair) sums to overround 1.070 > 1.
        prices = {("Handicap", "hcp=-1.5"):
                  {"Home (-1.5)": 2.60, "Away (+1.5)": 1.46}}
        p = pick(eventId="sr:match:3", market="Handicap",
                 market_family="asian_handicap", market_id="16",
                 specifier="hcp=-1.5", outcome="Home (-1.5)", odds=2.50)
        odds, usable, why = co_mod.closing_quote_for(p, prices)
        self.assertEqual(odds, 2.60)
        self.assertTrue(usable, why)
        self.assertIn("AH pair complete", why)

    @unittest.skip("AH pin lift (Decision 1) pending Peter's ruling "
                    "-- review I7; the pin stands, so these tests must not "
                    "land as passing assertions")
    def test_ah_single_side_stays_unusable(self):
        # Decision 1: an AH line with only one side present has no
        # partner and stays unusable (fail-closed).
        prices = {("Handicap", "hcp=-1.5"): {"Home (-1.5)": 2.60}}
        p = pick(eventId="sr:match:3", market="Handicap",
                 market_family="asian_handicap", market_id="16",
                 specifier="hcp=-1.5", outcome="Home (-1.5)", odds=2.50)
        odds, usable, why = co_mod.closing_quote_for(p, prices)
        self.assertEqual(odds, 2.60)
        self.assertFalse(usable)
        self.assertIn("partner absent", why)

    def test_full_chain_rederives_then_returns(self):
        cp = {"sr:match:2": [dict(self._book()[0], odds=1.14,
                                  retrieved_at="2026-12-05T15:30:00Z")]}
        p = pick(eventId="sr:match:2", market="Home O/U",
                 market_family="team_totals", market_id="19",
                 specifier="total=0.5", outcome="Over 0.5", odds=1.10)
        entry, _ = scoring.closing_entry_for_pick(p, cp, self._book())
        self.assertTrue(entry["usable"])
        self.assertEqual(entry["odds"], 1.14)


class TestScoreBoardFallThrough(unittest.TestCase):
    def test_unusable_bookie_then_fd_consensus(self):
        # Stub the fd boundary: consensus HAS a price. The unusable
        # Bookie entry must not block it.
        p = pick()
        cp = {"sr:match:1": [cp_entry(1.25, False)]}
        real = clv_mod.closing_price_from_football_data

        def fake_fd(pick_, index, meta, block, date):
            return ({"odds": 1.22, "reference": "football_data_close",
                     "source": "football-data", "usable": True}, None)

        clv_mod.closing_price_from_football_data = fake_fd
        try:
            rows, _ = scoring.score_board(
                [p], {}, cp, closing_rows=[],
                fd=({}, {}, {}, "2026-12-05"))
        finally:
            clv_mod.closing_price_from_football_data = real
        self.assertEqual(rows[0]["clv"]["reference"], "football_data_close")
        self.assertEqual(rows[0]["clv"]["closing_odds"], 1.22)

    def test_unusable_bookie_no_fd_keeps_audit_trail(self):
        p = pick()
        cp = {"sr:match:1": [cp_entry(1.25, False)]}
        rows, _ = scoring.score_board([p], {}, cp, closing_rows=[], fd=None)
        self.assertEqual(rows[0]["clv"]["clv"], "available")
        self.assertFalse(rows[0]["clv"]["usable"])
        self.assertEqual(rows[0]["clv"]["closing_odds"], 1.25)


class TestSnapshotBooks(unittest.TestCase):
    def test_snapshot_book_resolves_a_pick(self):
        snap = {"eventId": "sr:match:1", "retrieved_at": "2026-12-05T15:30:00Z",
                "kickoff_utc": KO,
                "book": [
                    {"id": "10", "name": "Double Chance", "desc": "Double Chance",
                     "specifier": "",
                     "outcomes": {"Home or Draw": 1.25, "Home or Away": 1.40,
                                  "Draw or Away": 1.90}},
                    {"id": "1", "name": "1X2", "desc": "1X2", "specifier": "",
                     "outcomes": {"Home": 2.10, "Draw": 3.40, "Away": 3.60}},
                ]}
        entry, _ = scoring.closing_entry_for_pick(
            pick(), {}, [], snapshot_books=[snap])
        self.assertIsNotNone(entry)
        self.assertEqual(entry["odds"], 1.25)
        self.assertTrue(entry["usable"])

    def test_post_kickoff_snapshot_is_ignored(self):
        snap = {"eventId": "sr:match:1", "retrieved_at": "2026-12-05T16:05:00Z",
                "kickoff_utc": KO,
                "book": [{"id": "10", "name": "Double Chance",
                          "desc": "Double Chance", "specifier": "",
                          "outcomes": {"Home or Draw": 1.25, "Home or Away": 1.40,
                                       "Draw or Away": 1.90}}]}
        entry, _ = scoring.closing_entry_for_pick(
            pick(), {}, [], snapshot_books=[snap])
        self.assertIsNone(entry)

    def test_load_snapshot_books_tolerates_corrupt_files(self):
        with tempfile.TemporaryDirectory() as d:
            snap_dir = os.path.join(d, "closing_snapshots")
            os.makedirs(snap_dir)
            with open(os.path.join(snap_dir, "snapshot_bad.json"), "w") as f:
                f.write("{not json")
            with open(os.path.join(snap_dir, "snapshot_ok.json"), "w") as f:
                json.dump({"snapshots": [{"eventId": "sr:match:9",
                                          "book": []}]}, f)
            books = scoring.load_snapshot_books(d)
            self.assertEqual(len(books), 1)
            self.assertEqual(books[0]["eventId"], "sr:match:9")


class TestSnapshotParser(unittest.TestCase):
    def test_list_outcomes_shape_parses(self):
        # Live payload shape: outcomes as a LIST of {desc, odds, isActive}.
        data = {"markets": [
            {"id": "1", "name": "1X2", "desc": "1X2",
             "outcomes": [{"desc": "Home", "odds": 2.10, "isActive": 1},
                          {"desc": "Draw", "odds": 3.40, "isActive": 1},
                          {"desc": "Away", "odds": 3.60, "isActive": 1}]},
            {"id": "11", "name": "Draw No Bet", "desc": "Draw No Bet",
             "outcomes": [{"desc": "Home", "odds": 1.50, "isActive": 1},
                          {"desc": "Away", "odds": 2.60, "isActive": 1}]},
            {"id": "20", "name": "Away O/U", "desc": "Away O/U",
             "outcomes": [{"desc": "Over 0.5", "odds": 1.10, "isActive": 1}]},
        ]}
        snap = snap_mod.parse_odds_snapshot(data)
        self.assertEqual(snap["1x2"], {"Home": 2.10, "Draw": 3.40, "Away": 3.60})
        # DNB resolves from id 11, NOT from id 20 (Away O/U).
        self.assertEqual(snap["dnb"], {"Home": 1.50, "Away": 2.60})

    def test_inactive_list_outcomes_dropped(self):
        data = {"markets": [
            {"id": "1", "name": "1X2", "desc": "1X2",
             "outcomes": [{"desc": "Home", "odds": 2.10, "isActive": 1},
                          {"desc": "Draw", "odds": 3.40, "isActive": 0},
                          {"desc": "Away", "odds": 3.60, "isActive": 1}]},
        ]}
        snap = snap_mod.parse_odds_snapshot(data)
        self.assertEqual(snap["1x2"], {"Home": 2.10, "Away": 3.60})

    def test_dict_outcomes_shape_still_parses(self):
        data = {"markets": [
            {"id": "1", "name": "1X2", "desc": "1X2",
             "outcomes": {"Home": 2.10, "Draw": 3.40, "Away": 3.60}},
        ]}
        self.assertEqual(snap_mod.parse_odds_snapshot(data)["1x2"],
                         {"Home": 2.10, "Draw": 3.40, "Away": 3.60})


if __name__ == "__main__":
    unittest.main(verbosity=2)
