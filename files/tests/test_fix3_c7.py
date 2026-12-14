#!/usr/bin/env python3
"""Fix round 3 slice C (C7): closing-line value measurable on re-run picks.

Diagnosis (recomputed from impl/proof-rerun3, 5 Dec 2026): the 4 Dec
capture wrote exactly ONE shape per fixture -- the delivered pick's
shape (0 of 215 jsonl events and 0 of 196 closing_prices.json events
carry more than one distinct shape). The fixed engine re-picks 105 of
110 fixtures onto a different shape, so per-fixture matching found a
closing price for only 5 of 110 picks -- and all 5 were published
usable=False (no partner concept for their families), so mean CLV
counted 0 of 110. The fix has three parts, all tested here:

  1. Full-book capture: capture_due() and snapshot_event() resolve
     EVERY outcome of every market on the fetched book, not just the
     due pick (the fetch already returns the whole payload).
  2. Corroboration for the families the engine picks: complement
     pairs (Over/Under, Yes/No), the Goal Bounds subset ordering
     (ranges overlap, so no partition sum exists), and partitions
     for Handicap 3-way / result & totals combos / 2nd Half DC.
     Asian Handicap keeps NO partner concept (pinned) and Excluded
     Goals has no block-internal check (known gap).
  3. Name-preferred block lookup: (specifier, outcome) alone is
     ambiguous on a real book (DNB "Home" shares both with 1X2
     "Home"); the pick's own market name now wins, with the old
     first-match fallback for unnamed picks.

The 4 Dec board itself stays unmeasurable -- the prices were never
recorded, and no code can conjure them. The end-to-end test below
proves the FIXED path measures CLV on re-run-shaped picks from a
fresh full-book capture instead.
"""

import contextlib
import io
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import closing_odds as co_mod
import closing_snapshot_driver as drv_mod
import clv as clv_mod
import scoring as scoring_mod

# Real Goal Bounds block (sr:match:72478746, 4 Dec opening odds).
# Ordering-validated: 9,061 nested pairs across 221 blocks on the
# 4 Dec book, 0 subset-ordering violations.
GB_BLOCK = {"0": 7.3, "0-1": 3.04, "0-2": 1.7, "0-3": 1.26, "0-4": 1.08,
            "1": 4.14, "1-2": 2.0, "1-3": 1.42, "1-4": 1.19, "1-5+": 1.06,
            "2": 3.31, "2-3": 1.96, "2-4": 1.55, "2-5+": 1.33, "3": 3.98,
            "3-4": 2.6, "3-5+": 2.03, "4": 5.55, "4-5+": 3.5, "5+": 6.47}


def _m(mid, name, spec, outcomes):
    """One live-shape market row: outcomes as a list of dicts."""
    return {"id": mid, "name": name, "desc": name, "specifier": spec,
            "outcomes": [{"desc": o, "odds": v, "isActive": True}
                         for o, v in outcomes.items()]}


def full_payload():
    """Live-shape payload carrying every re-run pick shape."""
    return {"markets": [
        _m("1", "1X2", None, {"Home": 2.50, "Draw": 3.50, "Away": 2.90}),
        _m("18", "Over/Under", "total=2.5", {"Over 2.5": 1.63, "Under 2.5": 2.20}),
        _m("90", "2nd Half - Total", "total=0.5", {"Over 0.5": 1.18, "Under 0.5": 4.20}),
        _m("90", "2nd Half - Total", "total=1.5", {"Over 1.5": 1.85, "Under 1.5": 1.82}),
        _m("450001", "Goal Bounds", None, dict(GB_BLOCK)),
        _m("59", "Both Halves Under X.5", "total=1.5", {"Yes": 2.90, "No": 1.42}),
        _m("50", "Home To Win Either Half", None, {"Yes": 2.50, "No": 1.47}),
        _m("51", "Away To Win Either Half", None, {"Yes": 2.30, "No": 1.55}),
        _m("19", "Home O/U", "total=0.5", {"Over 0.5": 1.10, "Under 0.5": 6.50}),
        _m("20", "Away O/U", "total=0.5", {"Over 0.5": 1.05, "Under 0.5": 8.00}),
        _m("900300", "Home Team Total Corners", "total=3.5", {"Over 3.5": 1.60, "Under 3.5": 2.25}),
        _m("14", "Handicap", "hcp=0:2", {"Home (0:2)": 4.80, "Draw (0:2)": 4.75, "Away (0:2)": 1.30}),
        _m("16", "Handicap", "hcp=-1.5", {"Home (-1.5)": 2.60, "Away (+1.5)": 1.46}),
        _m("856", "Draw Or Over X.5", "total=2.5", {"Yes": 1.30, "No": 3.30}),
        _m("37", "1X2 & Over/Under", "total=1.5",
           {"Home & Under 1.5": 8.50, "Home & Over 1.5": 1.80,
            "Draw & Under 1.5": 9.60, "Draw & Over 1.5": 4.70,
            "Away & Under 1.5": 11.00, "Away & Over 1.5": 5.70}),
        _m("547", "Double Chance & Total", "total=1.5",
           {"Home/Draw & Under 1.5": 4.00, "Home/Away & Under 1.5": 4.30,
            "Draw/Away & Under 1.5": 5.10, "Home/Draw & Over 1.5": 1.64,
            "Home/Away & Over 1.5": 1.73, "Draw/Away & Over 1.5": 2.60}),
        _m("810002", "Excluded Goals - 1st Half", None,
           {"0": 1.06, "1": 1.19, "2": 1.29, "3+": 1.21}),
        _m("85", "2nd Half - Double Chance", None,
           {"Home or Draw": 1.24, "Home or Away": 1.50, "Draw or Away": 1.57}),
        _m("10", "Double Chance", None,
           {"Home or Draw": 1.35, "Home or Away": 1.25, "Draw or Away": 1.55}),
        _m("11", "Draw No Bet", None, {"Home": 1.85, "Away": 1.95}),
        _m("29", "GG/NG", None, {"Yes": 1.70, "No": 2.10}),
    ]}


def _prices():
    return co_mod.book_prices(full_payload())


class TestCorroborationPairs(unittest.TestCase):
    def test_second_half_total_pair_corrobates(self):
        pick = {"market_family": "second_half_goals", "market": "2nd Half - Total",
                "outcome": "Over 0.5", "specifier": "total=0.5"}
        odds, usable, why = co_mod.closing_quote_for(pick, _prices())
        self.assertEqual(odds, 1.18)
        self.assertTrue(usable, why)

    def test_both_halves_and_weh_pairs_corrobate(self):
        for fam, market, outcome in [
                ("both_halves", "Both Halves Under X.5", "No"),
                ("halves", "Home To Win Either Half", "Yes"),
                ("halves", "Away To Win Either Half", "Yes")]:
            pick = {"market_family": fam, "market": market,
                    "outcome": outcome, "specifier": "total=1.5" if fam == "both_halves" else ""}
            odds, usable, why = co_mod.closing_quote_for(pick, _prices())
            self.assertTrue(usable, (fam, market, why))

    def test_corners_and_team_totals_pairs_corrobate(self):
        cases = [
            ({"market_family": "corners", "market": "Home Team Total Corners",
              "outcome": "Over 3.5", "specifier": "total=3.5"}, 1.60),
            ({"market_family": "team_totals", "market": "Home O/U",
              "outcome": "Over 0.5", "specifier": "total=0.5"}, 1.10),
            ({"market_family": "team_totals", "market": "Away O/U",
              "outcome": "Over 0.5", "specifier": "total=0.5"}, 1.05),
        ]
        for pick, want in cases:
            odds, usable, why = co_mod.closing_quote_for(pick, _prices())
            self.assertEqual(odds, want)
            self.assertTrue(usable, why)

    def test_or_market_pair_corrobates(self):
        pick = {"market_family": "result_and_totals", "market": "Draw Or Over X.5",
                "outcome": "Yes", "specifier": "total=2.5"}
        odds, usable, why = co_mod.closing_quote_for(pick, _prices())
        self.assertEqual(odds, 1.30)
        self.assertTrue(usable, why)

    def test_pair_partner_absent_stays_unusable(self):
        pick = {"market_family": "corners", "market": "Home Team Total Corners",
                "outcome": "Over 3.5", "specifier": "total=3.5"}
        prices = {("Home Team Total Corners", "total=3.5"): {"Over 3.5": 1.60}}
        _, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertFalse(usable)
        self.assertIn("partner", why)

    def test_pair_flat_no_overround_stays_unusable(self):
        pick = {"market_family": "second_half_goals", "market": "2nd Half - Total",
                "outcome": "Over 0.5", "specifier": "total=0.5"}
        prices = {("2nd Half - Total", "total=0.5"): {"Over 0.5": 2.10, "Under 0.5": 2.10}}
        _, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertFalse(usable)
        self.assertIn("overround", why)


class TestGoalBoundsSubset(unittest.TestCase):
    def test_real_block_corrobates_every_range(self):
        prices = {("Goal Bounds", ""): dict(GB_BLOCK)}
        for outcome in GB_BLOCK:
            pick = {"market_family": "goal_bounds", "market": "Goal Bounds",
                    "outcome": outcome, "specifier": ""}
            odds, usable, why = co_mod.closing_quote_for(pick, prices)
            self.assertEqual(odds, GB_BLOCK[outcome])
            self.assertTrue(usable, (outcome, why))

    def test_swapped_price_violating_order_is_unusable(self):
        # 1-3 @1.10 is SHORTER than its containing range 1-4 @1.19:
        # a subset event cannot be more likely than its superset.
        block = dict(GB_BLOCK)
        block["1-3"] = 1.10
        prices = {("Goal Bounds", ""): block}
        pick = {"market_family": "goal_bounds", "market": "Goal Bounds",
                "outcome": "1-3", "specifier": ""}
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 1.10)
        self.assertFalse(usable)
        self.assertIn("subset ordering", why)

    def test_single_range_block_has_no_comparable(self):
        prices = {("Goal Bounds", ""): {"1-3": 1.42}}
        pick = {"market_family": "goal_bounds", "market": "Goal Bounds",
                "outcome": "1-3", "specifier": ""}
        _, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertFalse(usable)
        self.assertIn("no comparable", why)


class TestPartitionsAndPins(unittest.TestCase):
    def test_handicap_3way_trio_corrobates(self):
        pick = {"market_family": "handicap_3way", "market": "Handicap",
                "outcome": "Away (0:2)", "specifier": "hcp=0:2"}
        odds, usable, why = co_mod.closing_quote_for(pick, _prices())
        self.assertEqual(odds, 1.30)
        self.assertTrue(usable, why)

    def test_combos_partition_corrobates(self):
        for fam, market, outcome, want in [
                ("result_and_totals", "1X2 & Over/Under", "Away & Over 1.5", 5.70),
                ("result_and_totals", "Double Chance & Total", "Home/Draw & Over 1.5", 1.64)]:
            pick = {"market_family": fam, "market": market,
                    "outcome": outcome, "specifier": "total=1.5"}
            odds, usable, why = co_mod.closing_quote_for(pick, _prices())
            self.assertEqual(odds, want)
            self.assertTrue(usable, (market, why))

    def test_second_half_dc_trio_corrobates(self):
        pick = {"market_family": "halves", "market": "2nd Half - Double Chance",
                "outcome": "Draw or Away", "specifier": ""}
        odds, usable, why = co_mod.closing_quote_for(pick, _prices())
        self.assertEqual(odds, 1.57)
        self.assertTrue(usable, why)

    def test_asian_handicap_still_has_no_partner_concept(self):
        # PINNED: a two-sided AH ladder block stays unusable.
        pick = {"market_family": "asian_handicap", "market": "Handicap",
                "outcome": "Home (-1.5)", "specifier": "hcp=-1.5"}
        odds, usable, why = co_mod.closing_quote_for(pick, _prices())
        self.assertEqual(odds, 2.60)
        self.assertFalse(usable)

    def test_excluded_goals_stays_unusable_known_gap(self):
        # Its outcomes are overlapping "not exactly N" events with no
        # subset relation, so no block-internal check exists.
        pick = {"market_family": "excluded_number_of_goals",
                "market": "Excluded Goals - 1st Half",
                "outcome": "3+", "specifier": ""}
        odds, usable, why = co_mod.closing_quote_for(pick, _prices())
        self.assertEqual(odds, 1.21)
        self.assertFalse(usable)

    def test_incomplete_trio_never_rescued(self):
        pick = {"market_family": "1x2", "market": "1X2",
                "outcome": "Home", "specifier": ""}
        prices = {("1X2", ""): {"Home": 2.44, "Draw": 3.59}}
        _, usable, why = co_mod.closing_quote_for(pick, prices)
        self.assertFalse(usable)
        self.assertIn("incomplete", why)


class TestNamePreferredLookup(unittest.TestCase):
    def test_dnb_home_resolves_to_dnb_not_1x2(self):
        # Both share specifier "" and outcome "Home"; the old
        # name-blind lookup took whichever block came first.
        pick = {"market_family": "draw_no_bet", "market": "Draw No Bet",
                "outcome": "Home", "specifier": ""}
        prices = {("1X2", ""): {"Home": 2.50, "Draw": 3.50, "Away": 2.90},
                  ("Draw No Bet", ""): {"Home": 1.85, "Away": 1.95}}
        odds, usable, _ = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 1.85)
        self.assertTrue(usable)

    def test_home_ou_resolves_to_its_own_block_not_ft_ou(self):
        pick = {"market_family": "team_totals", "market": "Home O/U",
                "outcome": "Over 0.5", "specifier": "total=0.5"}
        prices = {("Over/Under", "total=0.5"): {"Over 0.5": 1.03, "Under 0.5": 10.00},
                  ("Home O/U", "total=0.5"): {"Over 0.5": 1.10, "Under 0.5": 6.50}}
        odds, usable, _ = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 1.10)
        self.assertTrue(usable)

    def test_unnamed_pick_keeps_first_match_fallback(self):
        pick = {"market_family": "totals", "outcome": "Over 2.5",
                "specifier": "total=2.5"}
        prices = {("Over/Under", "total=2.5"): {"Over 2.5": 1.63, "Under 2.5": 2.20}}
        odds, usable, _ = co_mod.closing_quote_for(pick, prices)
        self.assertEqual(odds, 1.63)
        self.assertTrue(usable)


class TestFamilyForMarket(unittest.TestCase):
    def test_handicap_id_disambiguates_3way_vs_ah(self):
        self.assertEqual(co_mod.family_for_market("Handicap", "14"), "handicap_3way")
        self.assertEqual(co_mod.family_for_market("Handicap", "16"), "asian_handicap")
        self.assertEqual(co_mod.family_for_market("Asian Handicap", "16"), "asian_handicap")

    def test_dnb_live_id_11(self):
        self.assertEqual(co_mod.family_for_market("Draw No Bet", "11"), "draw_no_bet")

    def test_re_run_shapes(self):
        cases = {
            ("Goal Bounds", "450001"): "goal_bounds",
            ("Both Halves Under X.5", "59"): "both_halves",
            ("Home To Win Either Half", "50"): "halves",
            ("2nd Half - Double Chance", "85"): "halves",
            ("1st Half - Over/Under", "68"): "halves",
            ("2nd Half - Total", "90"): "second_half_goals",
            ("Home Team Total Corners", "900300"): "corners",
            ("Home O/U", "19"): "team_totals",
            ("Away O/U", "20"): "team_totals",
            ("Draw Or Over X.5", "856"): "result_and_totals",
            ("Home Team Or Under X.5", "855"): "result_and_totals",
            ("Away Team Or Over X.5", None): "result_and_totals",
            ("1X2 & Over/Under", "37"): "result_and_totals",
            ("Double Chance & Total", "547"): "result_and_totals",
            ("Excluded Goals - 1st Half", "810002"): "excluded_number_of_goals",
            ("Excluded Goals", None): "excluded_number_of_goals",
        }
        for (name, mid), want in cases.items():
            self.assertEqual(co_mod.family_for_market(name, mid), want, (name, mid))

    def test_unknown_market_is_none_never_guessed(self):
        self.assertIsNone(co_mod.family_for_market("Correct Score", "7"))
        self.assertIsNone(co_mod.family_for_market("To Qualify", "999"))


class TestBookIndex(unittest.TestCase):
    def test_int_zero_is_active_drops_suspended_leg(self):
        # Live payload shape: isActive is INT 1/0, and `0 is False`
        # is False in CPython, so the old check let suspended legs
        # survive as live prices.
        payload = {"markets": [
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": [{"desc": "Over 2.5", "odds": 1.63, "isActive": 1},
                          {"desc": "Under 2.5", "odds": 2.20, "isActive": 0}]},
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": [{"desc": "Home", "odds": 2.50, "isActive": 1},
                          {"desc": "Draw", "odds": 3.50},  # absent: kept
                          {"desc": "Away", "odds": 2.90, "isActive": False}]},
        ]}
        prices = co_mod.book_prices(payload)
        self.assertEqual(prices[("Over/Under", "total=2.5")], {"Over 2.5": 1.63})
        self.assertEqual(prices[("1X2", "")], {"Home": 2.50, "Draw": 3.50})

    def test_iter_book_outcomes_yields_each_outcome_once(self):
        payload = {"markets": [
            {"id": "18", "name": "Over/Under", "desc": "Over/Under Total",
             "specifier": "total=2.5",
             "outcomes": [{"desc": "Over 2.5", "odds": 1.63, "isActive": True},
                          {"desc": "Under 2.5", "odds": 2.20, "isActive": True}]},
        ]}
        got = list(co_mod.iter_book_outcomes(payload))
        self.assertEqual(len(got), 2)  # name/desc double key must not duplicate
        self.assertEqual({g[3] for g in got}, {"Over 2.5", "Under 2.5"})


class TestFullBookCapture(unittest.TestCase):
    def _due(self, event="sr:match:500001"):
        return [{"verdict": "SELECTION", "eventId": event,
                 "kickoff_wat": "2026-12-02T12:00:00Z",
                 "market": "1X2", "market_id": "1", "specifier": "",
                 "outcome": "Home", "odds": 2.50, "market_family": "1x2"}]

    def test_capture_due_covers_every_outcome(self):
        now = datetime(2026, 12, 2, 11, 40, tzinfo=timezone.utc)
        rows = co_mod.capture_due(self._due(), now, fetch=lambda eid: full_payload())
        by_key = {(r["market_id"], r["specifier"], r["outcome"]): r for r in rows}
        # Every active outcome on the book gets a row.
        n_outcomes = sum(len(m["outcomes"]) for m in full_payload()["markets"])
        self.assertEqual(len(rows), n_outcomes)
        # Re-run shapes are present AND usable (the 4 Dec pick-only
        # capture recorded none of these for this fixture).
        for key in [("450001", "", "1-3"), ("59", "total=1.5", "No"),
                    ("90", "total=0.5", "Over 0.5"), ("50", "", "Yes"),
                    ("900300", "total=3.5", "Over 3.5"),
                    ("14", "hcp=0:2", "Away (0:2)")]:
            self.assertIn(key, by_key, key)
            self.assertTrue(by_key[key]["usable"], (key, by_key[key]["usable_why"]))
        # The due pick's own row still carries its taken odds.
        self.assertEqual(by_key[("1", "", "Home")]["odds_taken"], 2.50)
        # Non-pick rows carry no taken odds; AH stays unusable (pinned).
        self.assertIsNone(by_key[("450001", "", "1-3")]["odds_taken"])
        self.assertFalse(by_key[("16", "hcp=-1.5", "Home (-1.5)")]["usable"])
        self.assertFalse(by_key[("810002", "", "3+")]["usable"])

    def test_snapshot_event_full_book_round_trips_to_clv(self):
        now = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)
        ko = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
        picks = [(dict(self._due()[0]), ko, 30.0)]
        entries = drv_mod.snapshot_event(
            "sr:match:500001", picks, now, fetch=lambda eid: full_payload())
        n_outcomes = sum(len(m["outcomes"]) for m in full_payload()["markets"])
        self.assertEqual(len(entries), n_outcomes)
        # A re-run-shaped Goal Bounds pick matches its entry and the
        # CLV is available AND usable (on 4 Dec data it was neither).
        pick = {"eventId": "sr:match:500001", "market": "Goal Bounds",
                "market_id": "450001", "specifier": "", "outcome": "1-3",
                "odds": 1.47, "kickoff_wat": "2026-12-02T12:00:00Z"}
        matched = clv_mod.match_closing_price({"sr:match:500001": entries}, pick)
        self.assertIsNotNone(matched)
        row = clv_mod.clv_for_pick(pick, matched)
        self.assertEqual(row["clv"], "available")
        self.assertTrue(row["usable"])
        self.assertAlmostEqual(row["clv_log"], math.log(1.47 / 1.42), places=4)

    def test_main_dedupes_unchanged_rows(self):
        # main() derives the jsonl date from the run-dir basename.
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        run_dir = os.path.join(tmp, "2026-12-02")
        os.makedirs(run_dir)
        date = "2026-12-02"
        os.makedirs(os.path.join(run_dir, "closing_odds"), exist_ok=True)
        with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
            json.dump(self._due(), f)
        out_path = os.path.join(run_dir, "closing_odds", f"{date}.jsonl")
        # One outcome already captured at the same price.
        with open(out_path, "w") as f:
            f.write(json.dumps({
                "eventId": "sr:match:500001", "market": "1X2",
                "market_family": "1x2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds_closing": 2.50, "odds_taken": 2.50,
                "usable": True, "usable_why": "corroborated",
                "seen_at": "2026-12-02T11:35:00Z",
                "kickoff_utc": "2026-12-02T12:00:00Z", "minutes_to_ko": 25.0,
                "source": "bookie:close"}) + "\n")
        rows = co_mod.capture_due(
            self._due(), datetime(2026, 12, 2, 11, 40, tzinfo=timezone.utc),
            fetch=lambda eid: full_payload())
        orig_capture = co_mod.capture_due
        with mock.patch.object(co_mod, "capture_due", return_value=rows):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = co_mod.main(["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"])
        self.assertEqual(rc, 0)
        with open(out_path) as f:
            lines = [json.loads(l) for l in f if l.strip()]
        # The pre-existing Home @2.50 row is not re-appended.
        home = [r for r in lines if r["outcome"] == "Home" and r["market_id"] == "1"]
        self.assertEqual(len(home), 1)
        self.assertEqual(len(lines), 1 + len(rows) - 1)


class TestMeanClvUnusableCount(unittest.TestCase):
    def test_available_but_unusable_counted_apart(self):
        rows = [{"clv": "available", "usable": False, "clv_log": 0.10},
                {"clv": "available", "usable": True, "clv_log": 0.20},
                {"clv": "not_available"}]
        m = clv_mod.mean_clv(rows)
        self.assertEqual(m["n_with_closing_price"], 1)
        self.assertEqual(m["n_available_but_unusable"], 1)
        self.assertEqual(m["mean_clv_log"], 0.20)

    def test_end_to_end_rerun_shaped_board_is_measurable(self):
        # Six re-run-shaped picks, full-book capture, scoring: every
        # pick gets a usable close and the mean is hand-computed.
        now = datetime(2026, 12, 2, 11, 30, tzinfo=timezone.utc)
        ko = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
        verdicts = [
            {"verdict": "SELECTION", "eventId": "sr:match:500001",
             "kickoff_wat": "2026-12-02T12:00:00Z", "market": "Goal Bounds",
             "market_id": "450001", "specifier": "", "outcome": "1-3",
             "odds": 1.47, "market_family": "goal_bounds"},
            {"verdict": "SELECTION", "eventId": "sr:match:500001",
             "kickoff_wat": "2026-12-02T12:00:00Z", "market": "2nd Half - Total",
             "market_id": "90", "specifier": "total=0.5", "outcome": "Over 0.5",
             "odds": 1.16, "market_family": "second_half_goals"},
            {"verdict": "SELECTION", "eventId": "sr:match:500001",
             "kickoff_wat": "2026-12-02T12:00:00Z", "market": "Both Halves Under X.5",
             "market_id": "59", "specifier": "total=1.5", "outcome": "No",
             "odds": 1.29, "market_family": "both_halves"},
            {"verdict": "SELECTION", "eventId": "sr:match:500001",
             "kickoff_wat": "2026-12-02T12:00:00Z", "market": "Home To Win Either Half",
             "market_id": "50", "specifier": "", "outcome": "Yes",
             "odds": 2.05, "market_family": "halves"},
            {"verdict": "SELECTION", "eventId": "sr:match:500001",
             "kickoff_wat": "2026-12-02T12:00:00Z", "market": "Home Team Total Corners",
             "market_id": "900300", "specifier": "total=3.5", "outcome": "Over 3.5",
             "odds": 1.81, "market_family": "corners"},
            {"verdict": "SELECTION", "eventId": "sr:match:500001",
             "kickoff_wat": "2026-12-02T12:00:00Z", "market": "Handicap",
             "market_id": "14", "specifier": "hcp=0:2", "outcome": "Away (0:2)",
             "odds": 1.51, "market_family": "handicap_3way"},
        ]
        # NOTE: score_board keys closing prices by eventId, so one
        # fixture can only carry one pick here; use one pick per
        # fixture by cloning the payload per event below instead.
        # (Kept simple: score each pick as its own single-fixture
        # board and pool the CLV rows.)
        closes = {"1-3": 1.42, "Over 0.5": 1.18, "No": 1.42,
                  "Yes": 2.50, "Over 3.5": 1.60, "Away (0:2)": 1.30}
        # Build the closing store the way the fixed snapshot driver
        # does: one full-book snapshot per event.
        prices_doc = {}
        for i, v in enumerate(verdicts):
            eid = "sr:match:500%03d" % (i + 1)
            v = dict(v, eventId=eid)
            verdicts[i] = v
            entries = drv_mod.snapshot_event(
                eid, [(v, ko, 30.0)], now, fetch=lambda e: full_payload())
            prices_doc[eid] = entries
        rows, summary = scoring_mod.score_board(verdicts, {}, prices_doc,
                                                closing_rows=[], fd=None)
        self.assertEqual(summary["clv"]["n_picks"], 6)
        self.assertEqual(summary["clv"]["n_with_closing_price"], 6)
        self.assertEqual(summary["clv"]["n_available_but_unusable"], 0)
        taken = [v["odds"] for v in verdicts]
        # clv_for_pick rounds each pick's log to 4dp before the mean,
        # so the hand-computed mean must round per pick too.
        expect = sum(round(math.log(t / closes[v["outcome"]]), 4)
                     for t, v in zip(taken, verdicts)) / 6
        self.assertAlmostEqual(summary["clv"]["mean_clv_log"], round(expect, 4), places=4)


class TestSnapshotGbField(unittest.TestCase):
    def test_parse_odds_snapshot_carries_goal_bounds(self):
        # Load the STAGING copy explicitly (importlib, same pattern as
        # test_fix3_c1.py): a plain `import closing_odds_snapshot`
        # reuses whichever copy an earlier suite module cached in
        # sys.modules, and test_e2_real_shape imports the LIVE copy
        # (which predates the gb() fix and always returns gb=None).
        import importlib.util
        _spec = importlib.util.spec_from_file_location(
            "closing_odds_snapshot_staging",
            os.path.join(os.path.dirname(HERE), "closing_odds_snapshot.py"))
        snap_mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(snap_mod)
        data = {"markets": [
            {"id": "450001", "name": "Goal Bounds",
             "outcomes": {"1-3": 1.42, "1-4": 1.19, "5+": 6.47}},
            {"id": "1", "name": "1X2",
             "outcomes": {"Home": 2.44, "Draw": 3.59, "Away": 3.03}},
        ]}
        snap = snap_mod.parse_odds_snapshot(data)
        self.assertEqual(snap["gb"], {"1-3": 1.42, "1-4": 1.19, "5+": 6.47})
        self.assertEqual(snap_mod.parse_odds_snapshot({"markets": []})["gb"], None)


if __name__ == "__main__":
    unittest.main()
