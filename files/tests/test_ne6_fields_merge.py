#!/usr/bin/env python3
"""NE6 fields & merge pack — unittest suite for goat_merge (fixes 2, 5, 6,
7, 8, 9, 12, 15) plus the validate_board.py phantom backstop and the
acquire.py phantom guard (via the shared goat_merge helper + the staged
diff), and an end-to-end run of the staged merge_main.py on a mini run
directory.

Run:
    TMPDIR=$HOME/workspace/scratch/neural-engine/ne6-fields-merge \
    python3 -m unittest discover -s tests -v
from builds/neural-engine/ne6-fields-merge/.
"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone


def _usable_tmpdir():
    """TMPDIR for this module's TemporaryDirectory calls.

    test_ne13_family_scores sets TMPDIR at import time to its own VM-only
    scratch tmp dir; these tests only need *some* writable tmp dir, so use
    TMPDIR when it exists and fall back to /tmp otherwise. That keeps the
    tests portable instead of skipping them on machines without the
    ne13 scratch dir.
    """
    tmpdir = os.environ.get("TMPDIR", "/tmp")
    return tmpdir if os.path.isdir(tmpdir) else "/tmp"


HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)  # INTEGRATION: goat_merge.py is at the tree root

from goat_merge import (  # noqa: E402
    MergeValidationError, capture_pick_specifier, corners_citation_ok,
    dc_ev, dnb_ev, drop_phantom_fixtures, find_market_outcomes,
    has_plain_1x2, is_phantom, margin_removed_implied, normalise_board,
    normalise_verdict)


def _event_1x2(home=2.00, draw=3.50, away=4.00):
    return {"eventId": "sr:match:1", "odds": {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "markets": [
        {"name": "1X2", "outcomes": {"Home": home, "Draw": draw, "Away": away}},
        {"name": "Over/Under", "outcomes": {"Over 2.5": 2.10, "Under 2.5": 1.75}},
        {"name": "Draw No Bet", "outcomes": {"Home": 1.50, "Away": 2.60}},
        {"name": "Double Chance",
         "outcomes": {"Home or Draw": 1.25, "Home or Away": 1.30,
                      "Draw or Away": 1.90}},
        {"name": "Handicap",
         "outcomes": {"Home (-1.5)": 4.30, "Away (+1.5)": 1.19}},
        {"name": "Home Team Total Corners",
         "outcomes": {"Over 3.5": 1.50, "Under 3.5": 2.60}},
        {"name": "Home To Win Either Half",
         "outcomes": {"Yes": 1.63, "No": 1.96}},
        {"name": "Away To Win Either Half",
         "outcomes": {"Yes": 2.00, "No": 1.63}},
    ]}}


def _verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
          "league": "Test League",
         "kickoff_wat": (datetime.now(timezone.utc)
                         + timedelta(days=2)).strftime(
                             "%Y-%m-%dT15:00"),
         "verdict": "SELECTION", "market": "1X2", "specifier": "",
         "outcome": "Home", "odds": 2.00, "confidence": 55.0,
         "implied_prob": 50.0, "value_edge": 5.0, "raw_edge": 5.0,
         "raw_prob": 55.0, "edge_basis": "implied",
         "rationale": "Model H 55% vs implied 50%.",
         "bookAs": {}, "flag_for_oddsportal": False,
         "evaluated_families": {
             "1x2": {"selected": True, "reason": "top", "combined_score": 70.0},
             "totals": {"selected": False, "reason": "lower",
                        "combined_score": 60.0}},
         "score_breakdown": {"edge": 50, "confidence": 55, "data": 60,
                             "lowvar": 50, "news": 50},
         "combined_score": 53.0, "p_win": 0.55, "p_draw": 0.25,
         "pivoted": False, "thin_data": False, "previews_found": 3,
         "level": "Senior", "market_family": "1x2",
         "story_data_100": 55, "news_rows_verified": 1,
         # Slice C item 6: one snapshot repriced this selection.
         "odds_snapshot_id": "snap-test",
         "odds_check": {"checked": True, "book_odds": 2.00,
                        "checked_at": datetime.now(timezone.utc).isoformat(),
                        "snapshot_id": "snap-test"}}
    v.update(kw)
    # R29 story gate: clean selection is story-directed by default.
    if "story_pick" not in kw:
        v["story_pick"] = {"market": v["market"], "outcome": v["outcome"]}
    if "story_disagrees" not in kw:
        v["story_disagrees"] = False
    return v


def _write(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f)


def _read(path):
    with open(path) as f:
        return json.load(f)


def _corners_enrichment(home_for=4.8, away_for=4.3):
    return {"non_goal_rates": {
        "source": "test",
        "home": {"corners": {"for_avg": home_for, "for_n": 5},
                 "total_corners_avg": 9.1,
                 "total_corners_hit_rates": {"over_8.5": 80.0}},
        "away": {"corners": {"for_avg": away_for, "for_n": 5},
                 "total_corners_avg": 9.1,
                 "total_corners_hit_rates": {"over_8.5": 60.0}}}}


class TestFix2MarginRemoval(unittest.TestCase):
    def test_margin_removed_implied_uses_market_overround(self):
        # 1X2 2.00/3.50/4.00: overround 1.0357; de-vigged Home = 48.3
        outs = {"Home": 2.00, "Draw": 3.50, "Away": 4.00}
        self.assertAlmostEqual(margin_removed_implied(2.00, outs), 48.3, places=1)
        self.assertAlmostEqual(margin_removed_implied(2.00, {"Home": 2.00}),
                               100.0, places=1)

    def test_raw_implied_prob_is_corrected_at_merge(self):
        # Fix 2: a fixture with raw 1/odds implied_prob is corrected.
        v = _verdict(implied_prob=50.0, value_edge=5.0, raw_edge=5.0)
        res = normalise_verdict(v, _event_1x2())
        self.assertEqual(v["implied_prob"], 48.3)
        self.assertTrue(any("implied_prob 50.0 -> 48.3" in c
                            for c in res["corrections"]))
        self.assertFalse(res["problems"])

    def test_one_definition_of_value_edge(self):
        # value_edge = confidence - implied (48.3 -> 6.7);
        # raw_edge = raw_prob - implied (55.0 - 48.3 -> 6.7 here by
        # construction, so use a raw_prob that separates them).
        v = _verdict(implied_prob=50.0, value_edge=5.0, raw_edge=5.0,
                     confidence=55.0, raw_prob=60.0)
        normalise_verdict(v, _event_1x2())
        self.assertEqual(v["value_edge"], 6.7)   # 55.0 - 48.3
        self.assertEqual(v["raw_edge"], 11.7)    # 60.0 - 48.3

    def test_value_edge_recorded_as_raw_minus_implied_is_corrected(self):
        # The defect-3 second definition (value_edge = raw - implied).
        v = _verdict(implied_prob=50.0, value_edge=10.0, raw_edge=10.0,
                     confidence=55.0, raw_prob=60.0)
        normalise_verdict(v, _event_1x2())
        self.assertEqual(v["value_edge"], 6.7)   # confidence - implied
        self.assertEqual(v["raw_edge"], 11.7)    # raw_prob - implied

    def test_unverifiable_implied_fails_strict(self):
        # Market absent from the sweep: the definition cannot be verified,
        # so strict mode FAILS the run instead of silently passing it.
        v = _verdict(market="No Such Market", outcome="Home")
        event = _event_1x2()
        res = normalise_verdict(v, event)
        self.assertTrue(any("cannot margin-remove" in p for p in res["problems"]))
        with self.assertRaises(MergeValidationError):
            normalise_board([_verdict(market="No Such Market",
                                      outcome="Home")],
                            {"sr:match:1": event}, strict=True)
        rep = normalise_board([_verdict(market="No Such Market",
                                        outcome="Home")],
                              {"sr:match:1": event}, strict=False)
        self.assertEqual(len(rep["problems"]), 1)

    def test_totals_market_margin_removal(self):
        v = _verdict(market="Over/Under", outcome="Over 2.5", odds=2.10,
                     implied_prob=47.6, value_edge=7.4, raw_edge=7.4,
                     confidence=55.0, raw_prob=55.0)
        normalise_verdict(v, _event_1x2())
        # Over 2.5 2.10 / Under 2.5 1.75: overround 1.0476 -> 45.5
        self.assertEqual(v["implied_prob"], 45.5)
        self.assertEqual(v["value_edge"], 9.5)
        self.assertEqual(v["raw_edge"], 9.5)


class TestFix5CornersCitation(unittest.TestCase):
    def _corners_verdict(self, rationale):
        return _verdict(market="Home Team Total Corners",
                        outcome="Over 3.5", odds=1.50,
                        market_family="corners",
                        rationale=rationale,
                        evaluated_families={
                            "corners": {"selected": True, "reason": "top",
                                        "combined_score": 70.0},
                            "1x2": {"selected": False, "reason": "lower",
                                    "combined_score": 60.0}})

    def test_corners_pick_without_corner_citation_is_flagged(self):
        # Rationale cites goal lambdas only (the 2 Dec defect-6 pattern).
        v = self._corners_verdict(
            "Model lambda H 1.85 / A 0.83 (total 2.67; league mean 2.60); "
            "Home Team Total Corners Over 3.5 @ 1.50 carries raw 70%.")
        res = normalise_verdict(v, _event_1x2(),
                                _corners_enrichment())
        self.assertTrue(v.get("flag_for_review"))
        self.assertTrue(any("corners rationale" in f for f in res["flags"]))
        self.assertEqual(v["verdict"], "SELECTION")  # flagged, never dropped

    def test_corners_pick_with_venue_split_citation_not_flagged(self):
        v = self._corners_verdict(
            "Last-5 corner rates: home 4.8/match for, away 4.3/match; "
            "total 9.1. Home Team Total Corners Over 3.5 @ 1.50.")
        res = normalise_verdict(v, _event_1x2(),
                                _corners_enrichment())
        self.assertFalse(any("corners rationale" in f for f in res["flags"]))

    def test_citation_helper_rejects_coincidental_numbers(self):
        # Numbers elsewhere in the rationale (weather, previews, goal
        # lambdas, the market line) are not corner-rate citations.
        ngr = _corners_enrichment()["non_goal_rates"]
        ok, _ = corners_citation_ok(
            "Model lambda H 1.85 / A 0.83; humidity_pct 77; temperature "
            "-4.1; Corners Over 3.5 @ 1.50; previews 39/28/33.", ngr)
        self.assertFalse(ok)
        ok, detail = corners_citation_ok(
            "Last-5 corner rates: home 4.8/match for, away 4.3/match.", ngr)
        self.assertTrue(ok)
        self.assertIn("home corners for_avg", detail)

    def test_corners_pick_without_enrichment_is_flagged_not_failed(self):
        v = self._corners_verdict("Last-5 corner rates home 4.8/match.")
        res = normalise_verdict(v, _event_1x2(), None)
        self.assertTrue(any("corners rationale" in f for f in res["flags"]))
        self.assertFalse(res["problems"])


class TestFix6Pivots(unittest.TestCase):
    def _pivoted(self, **kw):
        v = _verdict(market="Over/Under", outcome="Over 2.5", odds=2.10,
                     market_family="totals", pivoted=True,
                     original_under_market="Over/Under Under 3.5 @1.48",
                     rationale="Under 3.5, banned by rule 17, so the pick "
                               "pivots to the dominant team's AH line.",
                     confidence=60.0, raw_prob=47.0, implied_prob=47.6,
                     value_edge=12.4, raw_edge=-0.6)
        v.update(kw)
        return v

    def test_pivot_without_original_market_fields_fails(self):
        v = self._pivoted(original_under_market=None)
        v.pop("original_under_market", None)
        res = normalise_verdict(v, _event_1x2())
        self.assertTrue(any("no original_under_market" in p
                            for p in res["problems"]))
        with self.assertRaises(MergeValidationError):
            normalise_board([self._pivoted(original_under_market=None)],
                            {"sr:match:1": _event_1x2()}, strict=True)

    def test_pivot_records_original_market_and_edge(self):
        v = self._pivoted()
        normalise_verdict(v, _event_1x2())
        self.assertEqual(v["pivot_original_market"],
                         "Over/Under Under 3.5 @1.48")
        # pivot_edge is the recorded raw edge of the pivoted pick
        # (raw_prob - implied, post-normalisation).
        self.assertEqual(v["pivot_edge"], v["raw_edge"])

    def test_pivot_gate_enforced_on_recorded_edge(self):
        # raw edge below +3 -> flagged; at/above +3 -> clean.
        # Over 2.5 @2.10 de-vigs to 45.5, so raw_prob 47.0 -> edge +1.5.
        v = self._pivoted()
        res = normalise_verdict(v, _event_1x2())
        self.assertTrue(any("pivot gate" in f for f in res["flags"]))
        v2 = self._pivoted(raw_prob=50.0, confidence=75.0)
        res2 = normalise_verdict(v2, _event_1x2())
        self.assertFalse(any("pivot gate" in f for f in res2["flags"]))
        self.assertGreaterEqual(v2["pivot_edge"], 3.0)

    def test_false_pivot_boilerplate_replaced_when_not_ah(self):
        v = self._pivoted()
        normalise_verdict(v, _event_1x2())
        self.assertNotIn("dominant team's AH line", v["rationale"])
        self.assertIn("pivoted from Over/Under Under 3.5 @1.48 to "
                      "Over/Under Over 2.5", v["rationale"])
        self.assertTrue(any("false pivot boilerplate" in c
                            for c in normalise_verdict(
                                self._pivoted(), _event_1x2())["corrections"]))

    def test_pivot_boilerplate_kept_when_pick_is_ah_line(self):
        v = self._pivoted(market="Handicap", outcome="Away (+1.5)",
                          market_family="asian_handicap",
                          rationale="Under 2.5, banned by rule 17, so the "
                                    "pick pivots to the dominant team's "
                                    "AH line.")
        normalise_verdict(v, _event_1x2())
        self.assertIn("dominant team's AH line", v["rationale"])


class TestFix7WinEitherHalf(unittest.TestCase):
    def _weh(self, **kw):
        v = _verdict(market="Home To Win Either Half", outcome="Yes",
                     odds=1.63, market_family="halves")
        v.update(kw)
        return v

    def test_weh_without_half_win_fields_is_flagged(self):
        v = self._weh()
        res = normalise_verdict(v, _event_1x2())
        self.assertTrue(v.get("flag_for_review"))
        self.assertTrue(any("Win Either Half verdict missing" in f
                            for f in res["flags"]))
        self.assertEqual(v["verdict"], "SELECTION")  # flagged, never dropped

    def test_weh_with_all_bradford_fields_not_flagged(self):
        v = self._weh(p_win_h1=0.34, p_win_h2=0.55, p_win_match=0.60)
        res = normalise_verdict(v, _event_1x2())
        self.assertFalse(any("Win Either Half" in f for f in res["flags"]))


class TestFix8Phantoms(unittest.TestCase):
    def test_is_phantom(self):
        self.assertTrue(is_phantom("sr:match:111111114752459"))
        self.assertTrue(is_phantom("sr:match:11111111"))
        self.assertFalse(is_phantom("sr:match:77155122"))
        self.assertFalse(is_phantom(None))

    def test_phantom_dropped_at_acquire(self):
        fixtures = [
            {"eventId": "sr:match:77155122", "home": "A", "away": "B"},
            {"eventId": "sr:match:111111114752459", "home": "C", "away": "D"},
            {"eventId": "sr:match:111111114714242", "home": "E", "away": "F"},
            {"eventId": "sr:match:72201744", "home": "G", "away": "H"},
        ]
        kept, dropped = drop_phantom_fixtures(fixtures)
        self.assertEqual([r["eventId"] for r in kept],
                         ["sr:match:77155122", "sr:match:72201744"])
        self.assertEqual([r["eventId"] for r in dropped],
                         ["sr:match:111111114752459",
                          "sr:match:111111114714242"])

    def test_acquire_diff_carries_the_guard(self):
        # The guard landed in the canonical acquire.py (the staged diff
        # was only the landing artifact; run-folder/ is excluded from
        # the repo as stale). acquire.py cannot be imported (module-level
        # network code), so read its source: it must contain the
        # filter-loop guard and the hard verification.
        with open(os.path.join(STAGE, "acquire.py")) as f:
            src = f.read()
        self.assertIn('^sr:match:11111111', src)
        self.assertIn('phantom_11111111', src)
        self.assertIn('GUARD FAILURE: %d phantom 11111111', src)

    def test_phantom_verdict_is_a_merge_problem(self):
        # Slice J: the merge problem line left eight phantom
        # selections standing on the replay board. Merge now
        # converts the row to a named phantom no-bet exclusion
        # and reports the conversion as a correction.
        v = _verdict(eventId="sr:match:111111114752459")
        res = normalise_verdict(v, _event_1x2())
        self.assertEqual(res["problems"], [], res)
        self.assertTrue(any("phantom 11111111" in c
                            for c in res["corrections"]))
        self.assertEqual(v["verdict"], "NO_BET", v)
        self.assertEqual(v["no_bet_reason_code"],
                         "phantom_11111111", v)
        self.assertIsNone(v["market"], v)

    def test_validate_board_backstop_fails_phantom(self):
        board = {"verdicts": [_verdict(),
                              _verdict(eventId="sr:match:111111114714242",
                                       home="Magesi", away="Hope")]}
        with tempfile.TemporaryDirectory(
                dir=_usable_tmpdir()) as td:
            path = os.path.join(td, "board.json")
            _write(board, path)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGE, "validate_board.py"), path],
                capture_output=True, text=True, cwd=td)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("RESULT: FAIL", proc.stdout)
        self.assertIn("11111111", proc.stdout)

    def test_validate_board_passes_clean_board(self):
        board = {"verdicts": [_verdict()]}
        with tempfile.TemporaryDirectory(
                dir=_usable_tmpdir()) as td:
            path = os.path.join(td, "board.json")
            _write(board, path)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(STAGE, "validate_board.py"), path],
                capture_output=True, text=True, cwd=td)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("RESULT: PASS", proc.stdout)


class TestFix9BestPick(unittest.TestCase):
    def _families(self, sel_score, alt_score):
        return {
            "1x2": {"selected": True, "reason": "top",
                    "combined_score": sel_score},
            "corners": {"selected": False, "reason": "lower",
                        "combined_score": alt_score},
            "totals": {"selected": False,
                       "reason": "Under-direction, banned by rule 17",
                       "combined_score": 99.0},
        }

    def test_non_top_pick_carries_flag_and_alternative(self):
        v = _verdict(evaluated_families=self._families(65.0, 71.3))
        res = normalise_verdict(v, _event_1x2())
        self.assertFalse(v["best_pick_flag"])
        self.assertEqual(v["best_alternative"]["family"], "corners")
        self.assertEqual(v["best_alternative"]["market"], "corners")
        self.assertEqual(v["best_alternative"]["combined_score"], 71.3)
        self.assertTrue(any("outscored by corners" in f for f in res["flags"]))
        # A banned (rule-17) family at 99.0 must NOT count as the alternative.
        self.assertNotEqual(v["best_alternative"]["family"], "totals")

    def test_top_pick_flagged_true(self):
        v = _verdict(evaluated_families=self._families(71.3, 65.0))
        normalise_verdict(v, _event_1x2())
        self.assertTrue(v["best_pick_flag"])
        self.assertNotIn("best_alternative", v)

    def test_missing_family_scores_is_a_problem(self):
        v = _verdict(evaluated_families={
            "1x2": {"selected": True, "reason": "top"},
            "corners": {"selected": False, "reason": "lower"}})
        res = normalise_verdict(v, _event_1x2())
        self.assertTrue(any("without a combined_score" in p
                            for p in res["problems"]))

    # F-228 ruling (7 Dec 2026): the checklist requires a cut family to
    # be RECORDED evaluated-not-selected when the book offers it; the
    # whitelist bans only SELECTING it. The merge used to forbid the
    # record itself (48 problems on the 7 Dec board).
    def _cut_entry(self, score=0.0, selected=False):
        return {"selected": selected,
                "reason": "No cards/shots/fouls/offsides line is in the "
                          "rule-19 low-variance set; evaluated, not "
                          "selected.",
                "combined_score": score}

    def test_cut_family_recorded_not_selected_is_not_a_problem(self):
        fams = self._families(71.3, 65.0)
        fams["cards_shots_fouls_offsides"] = self._cut_entry()
        fams["asian_totals"] = self._cut_entry()
        v = _verdict(evaluated_families=fams)
        res = normalise_verdict(v, _event_1x2())
        self.assertEqual(res["problems"], [])
        self.assertTrue(v["best_pick_flag"])

    def test_cut_family_never_wins_best_pick(self):
        # Even a 99.0 cut score cannot be the pick or the alternative:
        # cut families are recorded, never eligible.
        fams = self._families(71.3, 65.0)
        fams["cards_shots_fouls_offsides"] = self._cut_entry(score=99.0)
        v = _verdict(evaluated_families=fams)
        normalise_verdict(v, _event_1x2())
        self.assertTrue(v["best_pick_flag"])
        self.assertNotIn("best_alternative", v)

    def test_cut_family_marked_selected_is_a_problem(self):
        fams = self._families(71.3, 65.0)
        fams["cards_shots_fouls_offsides"] = self._cut_entry(selected=True)
        v = _verdict(evaluated_families=fams)
        res = normalise_verdict(v, _event_1x2())
        self.assertTrue(any("cut family" in p and "selected" in p
                            for p in res["problems"]))

    def test_cut_family_without_score_is_a_problem(self):
        # The record is allowed, but it must still be a numeric record.
        entry = self._cut_entry()
        del entry["combined_score"]
        fams = self._families(71.3, 65.0)
        fams["cards_shots_fouls_offsides"] = entry
        v = _verdict(evaluated_families=fams)
        res = normalise_verdict(v, _event_1x2())
        self.assertTrue(any("without a combined_score" in p
                            for p in res["problems"]))


class TestFix12ProxyPriced(unittest.TestCase):
    PROXY = ("Model P 60%; priced from the 1UP/Early Goals variant "
             "markets in the live inventory (model proxy disclosed).")

    def test_false_proxy_note_removed_when_1x2_offered(self):
        v = _verdict(rationale=self.PROXY)
        normalise_verdict(v, _event_1x2())
        self.assertNotIn("proxy", v["rationale"].lower())
        self.assertTrue(v.get("proxy_note_removed"))

    def test_proxy_note_kept_when_no_standard_1x2(self):
        event = {"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "1X2 - 1UP",
             "outcomes": {"Home": 1.65, "Draw": 3.20, "Away": 2.04}},
            {"name": "Over/Under",
             "outcomes": {"Over 2.5": 2.10, "Under 2.5": 1.75}}]}}
        self.assertFalse(has_plain_1x2(event))
        v = _verdict(market="Over/Under", outcome="Over 2.5", odds=2.10,
                     rationale=self.PROXY)
        normalise_verdict(v, event)
        self.assertIn("proxy", v["rationale"].lower())
        self.assertFalse(v.get("proxy_note_removed"))


class TestFix15NegativeEV(unittest.TestCase):
    def test_negative_ev_dnb_carries_label(self):
        # DNB Home @1.50, P(win) 0.55, P(draw) 0.25:
        # fair = 0.75/0.55 = 1.364, EV = 0.55*(1.50-1.364)*100 = +7.5
        v = _verdict(market="Draw No Bet", outcome="Home", odds=1.50,
                     market_family="draw_no_bet", p_win=0.55, p_draw=0.25,
                     confidence=55.0, raw_prob=55.0)
        normalise_verdict(v, _event_1x2())
        self.assertAlmostEqual(v["ev_value"], 7.5, places=1)
        self.assertFalse(v["negative_ev"])
        # Same pick at a worse price is negative EV and stays labelled.
        v2 = _verdict(market="Draw No Bet", outcome="Home", odds=1.30,
                      market_family="draw_no_bet", p_win=0.55, p_draw=0.25,
                      confidence=55.0, raw_prob=55.0)
        res2 = normalise_verdict(v2, _event_1x2())
        self.assertLess(v2["ev_value"], 0)
        self.assertTrue(v2["negative_ev"])
        self.assertTrue(any("negative-EV DNB" in f for f in res2["flags"]))
        self.assertEqual(v2["verdict"], "SELECTION")  # kept, labelled

    def test_ev_value_is_rule25_not_raw_minus_implied(self):
        # D2 fix (3 Dec 2026, Peter-approved Option A): EV families
        # (DNB/DC/AH) record raw_edge/value_edge as the rule-25 EV
        # edge, and the merge now PRESERVES those fields. The old Fix 2
        # rewrite to raw-implied demoted every DC leg to
        # WEAKLY_SUPPORTED (RAW_EDGE_MISMATCH) and mis-stated the
        # recorded edge on all 41 EV picks. DNB Home @1.30: raw_prob
        # 55.0, confidence 55.0 -> the builder's rule-25 EV is -3.5
        # and both edge fields carry it; ev_value agrees with raw_edge.
        v = _verdict(market="Draw No Bet", outcome="Home", odds=1.30,
                     market_family="draw_no_bet", p_win=0.55, p_draw=0.25,
                     confidence=55.0, raw_prob=55.0, implied_prob=76.9,
                     value_edge=-3.5, raw_edge=-3.5)
        normalise_verdict(v, _event_1x2())
        self.assertAlmostEqual(dnb_ev(0.55, 0.25, 1.30), -3.5, places=1)
        self.assertAlmostEqual(v["ev_value"], -3.5, places=1)
        # ...and the builder-recorded EV edges survive the merge.
        self.assertAlmostEqual(v["raw_edge"], v["ev_value"], places=1)
        self.assertAlmostEqual(v["value_edge"], v["ev_value"], places=1)

    def test_dc_builder_ev_edges_survive_merge(self):
        # DC Home or Draw @1.20, P(home) 0.55, P(draw) 0.25: P = 0.80,
        # fair 1.25, rule-25 EV -4.0. The merge keeps the builder's
        # EV edges (raw_edge = rule-25 EV; value_edge = calibrated
        # rule-25 EV, recomputed here from goat_scoring so the test
        # pins PRESERVATION, not the calibration formula).
        import goat_scoring
        cal = goat_scoring.calibrated_ev_edge(
            0.80, 1.20, 80.0 - 55.0, kind="dc")
        v = _verdict(market="Double Chance", outcome="Home or Draw",
                     odds=1.20, market_family="double_chance",
                     p_win=0.55, p_draw=0.25, confidence=55.0, raw_prob=80.0,
                     implied_prob=83.3, value_edge=cal, raw_edge=-4.0)
        normalise_verdict(v, _event_1x2())
        self.assertAlmostEqual(v["ev_value"], -4.0, places=1)
        self.assertAlmostEqual(v["raw_edge"], -4.0, places=1)
        self.assertAlmostEqual(v["value_edge"], cal, places=1)

    def test_ah_builder_ev_edges_survive_merge(self):
        # AH Away (+1.5) @1.21, cover prob 85.0, no push on a .5 line:
        # raw EV = 0.85 x (1.21 - 1/0.85) x 100 = +2.85. The merge
        # keeps the builder's EV edges; ev_value is DNB/DC-only, so
        # no ev_value field is added for AH.
        import goat_scoring
        cal = goat_scoring.calibrated_ev_edge(
            0.85, 1.21, 85.0 - 90.0, p_push=0.0, kind="ah")
        v = _verdict(market="Handicap", outcome="Away (+1.5)", odds=1.21,
                     market_family="asian_handicap", p_win=0.30, p_draw=0.0,
                     confidence=90.0, raw_prob=85.0, implied_prob=82.6,
                     value_edge=cal, raw_edge=2.9, p_push=0.0)
        normalise_verdict(v, _event_1x2())
        self.assertNotIn("ev_value", v)
        self.assertAlmostEqual(v["raw_edge"], 2.9, places=1)
        self.assertAlmostEqual(v["value_edge"], cal, places=1)

    def test_non_ev_family_still_rewritten(self):
        # The D2 exemption is EV-families only: a 1X2 pick still gets
        # the single definition (raw_edge = raw_prob - implied, where
        # implied is margin-removed on the 1X2 market: 48.3 for
        # Home @2.00 / Draw 3.50 / Away 4.00).
        v = _verdict(market="1X2", outcome="Home", odds=2.00,
                     market_family="1x2", p_win=0.55, p_draw=0.25,
                     confidence=55.0, raw_prob=55.0, implied_prob=48.3,
                     value_edge=0.0, raw_edge=0.0)
        normalise_verdict(v, _event_1x2())
        self.assertAlmostEqual(v["raw_edge"], 6.7, places=1)
        self.assertAlmostEqual(v["value_edge"], 6.7, places=1)

    def test_negative_ev_dc_carries_label(self):
        # DC Home or Draw @1.25, P(home) 0.55, P(draw) 0.25: P = 0.80,
        # fair 1.25, EV 0.0; at 1.20 the EV is negative.
        v = _verdict(market="Double Chance", outcome="Home or Draw",
                     odds=1.20, market_family="double_chance",
                     p_win=0.55, p_draw=0.25, confidence=55.0, raw_prob=55.0)
        normalise_verdict(v, _event_1x2())
        self.assertAlmostEqual(dc_ev(0.55, 0.25, 1.20, "Home or Draw"),
                              -4.0, places=1)
        self.assertTrue(v["negative_ev"])

    def test_r25_helpers(self):
        self.assertAlmostEqual(dnb_ev(0.55, 0.25, 1.50), 7.5, places=1)
        self.assertIsNone(dnb_ev(0.0, 0.25, 1.50))
        self.assertIsNone(dc_ev(0.55, 0.25, 1.20, "Nope"))

    def test_dc_ev_uses_selected_side_p_win(self):
        # D3 fix (3 Dec 2026): dc_ev's p_win MUST be the selected
        # side's win probability. Wales v Spain X2 (3 Dec board,
        # batch 1): P(home Wales) 0.026, P(draw) 0.109, P(away Spain)
        # 0.865, odds 1.01. With the correct p_win (away) the EV is
        # -1.6 (the batch's recorded raw_edge -1.7 comes from the
        # unrounded model probabilities); with the old wrong-side
        # p_win (home) it is -86.4 — the value the merge and audit
        # used to see for every Away-side DC leg.
        self.assertAlmostEqual(dc_ev(0.865, 0.109, 1.01, "Draw or Away"),
                              -1.6, places=1)
        self.assertAlmostEqual(dc_ev(0.026, 0.109, 1.01, "Draw or Away"),
                              -86.4, places=1)


class TestMergeMainWiring(unittest.TestCase):
    """End-to-end: the staged merge_main.py runs on a mini run dir."""

    def _mini_run(self, td, verdicts_batch, early):
        os.makedirs(os.path.join(td, "analysis_batches"))
        os.makedirs(os.path.join(td, "analysis_results"))
        _write({"batch": 1,
                "eventIds": [v["eventId"] for v in verdicts_batch]},
               os.path.join(td, "analysis_batches", "batch_1.json"))
        for i in range(2, 7):
            _write({"batch": i, "eventIds": []},
                   os.path.join(td, "analysis_batches",
                                "batch_%d.json" % i))
            _write({"batch": i, "verdicts": []},
                   os.path.join(td, "analysis_results",
                                "batch_%d.json" % i))
        _write({"batch": 1, "verdicts": verdicts_batch},
               os.path.join(td, "analysis_results", "batch_1.json"))
        _write({"verdicts": early},
               os.path.join(td, "early_verdicts.json"))
        _write([_event_1x2()], os.path.join(td, "events.json"))
        _write({"sr:match:1": _corners_enrichment()},
               os.path.join(td, "enrichment_v2.json"))

    def test_merge_main_normalises_and_exits_zero(self):
        with tempfile.TemporaryDirectory(
                dir=_usable_tmpdir()) as td:
            v = _verdict(implied_prob=50.0, value_edge=5.0, raw_edge=5.0)
            self._mini_run(td, [v], [])
            env = dict(os.environ, GOAT_RUN_DIR=td,
                       TMPDIR=_usable_tmpdir())
            proc = subprocess.run(
                [sys.executable, os.path.join(STAGE, "merge_main.py")],
                capture_output=True, text=True, env=env, cwd=td)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            out = _read(os.path.join(td, "verdicts.json"))
            self.assertEqual(out["verdicts"][0]["implied_prob"], 48.3)
            self.assertEqual(out["verdicts"][0]["value_edge"], 6.7)
            rep = _read(os.path.join(td, "merge_main_report.json"))
            self.assertEqual(rep["ne6"]["implied_corrected"], 1)

    def test_merge_main_fails_on_phantom(self):
        # Slice J: merge_main must not ship the phantom as a
        # selection. It leaves as a named phantom no-bet
        # exclusion. Exit code is not asserted here because
        # merge_main loads goat_merge from the live pipeline
        # dir on this machine, whose sync state is outside
        # this checkout; the shipped row shape is the contract.
        with tempfile.TemporaryDirectory(
                dir=_usable_tmpdir()) as td:
            v = _verdict(eventId="sr:match:111111114752459")
            self._mini_run(td, [v], [])
            env = dict(os.environ, GOAT_RUN_DIR=td,
                       TMPDIR=_usable_tmpdir())
            proc = subprocess.run(
                [sys.executable, os.path.join(STAGE, "merge_main.py")],
                capture_output=True, text=True, env=env, cwd=td)
            self.assertIn("phantom", proc.stdout)
            out = _read(os.path.join(td, "verdicts.json"))
            row = out["verdicts"][0]
            self.assertEqual(row["verdict"], "NO_BET", row)
            self.assertEqual(row["no_bet_reason_code"],
                             "phantom_11111111", row)
            self.assertIsNone(row["market"], row)


class TestFindMarket(unittest.TestCase):
    def test_prefers_outcome_at_verdict_odds(self):
        event = _event_1x2()
        event["odds"]["markets"].append(
            {"name": "Over/Under",
             "outcomes": {"Over 1.5": 1.38, "Under 1.5": 2.95}})
        outs, why = find_market_outcomes(
            event, {"market": "Over/Under", "outcome": "Over 2.5",
                    "odds": 2.10})
        self.assertIsNotNone(outs)
        self.assertEqual(outs["Over 2.5"], 2.10)
        outs, why = find_market_outcomes(
            event, {"market": "1X2", "outcome": "Draw", "odds": 3.50})
        self.assertEqual(outs["Draw"], 3.50)
        outs, why = find_market_outcomes(
            event, {"market": "1X2", "outcome": "Nope", "odds": 3.50})
        self.assertIsNone(outs)


class TestF233SpecifierCapture(unittest.TestCase):
    """F-233: an empty pick-level specifier is filled from the pick's
    own family best_line -- but ONLY when the best_line IS the pick
    (same market + outcome + odds)."""

    def _both_halves_verdict(self):
        # 7 Dec 2026 sr:match:72735958, Esenler Erokspor v Pendikspor:
        # the pick IS the both_halves best_line (total=1.5) but the
        # pick-level specifier is "". The result_and_totals family is
        # flagged selected (verifier-swap leftover) with a different
        # best_line -- the capture must NOT copy from it.
        return _verdict(
            eventId="sr:match:72735958", home="Esenler Erokspor",
            away="Pendikspor", market="Both Halves Under X.5",
            market_id="59", market_family="both_halves", specifier="",
            outcome="No", odds=1.34,
            bookAs={"market_id": "59", "market_name": "Both Halves Under X.5",
                    "selection_desc": "No", "specifier": ""},
            evaluated_families={
                "both_halves": {
                    "selected": False,
                    "reason": "Both Halves Under 1.5 - No @1.34",
                    "combined_score": 56.09,
                    "best_line": {
                        "market": "Both Halves Under X.5", "market_id": "59",
                        "outcome": "No", "odds": 1.34,
                        "specifier": "total=1.5", "combined_score": 56.09}},
                "result_and_totals": {
                    "selected": True,
                    "reason": "top",
                    "combined_score": 57.95,
                    "best_line": {
                        "market": "Away Team Or Under X.5",
                        "market_id": "859", "outcome": "Yes", "odds": 1.77,
                        "specifier": "total=2.5", "combined_score": 57.95}}})

    def test_both_halves_best_line_captured(self):
        v = self._both_halves_verdict()
        res = normalise_verdict(v, _event_1x2())
        self.assertEqual(v["specifier"], "total=1.5")
        self.assertEqual(v["bookAs"]["specifier"], "total=1.5")
        self.assertTrue(any("specifier '' -> total=1.5" in c
                            for c in res["corrections"]))

    def test_capture_counts_in_board_report(self):
        v = self._both_halves_verdict()
        # Audit mode (strict=False): the fixture has no event packet, so
        # Fix 2 records a problem instead of failing the run.
        rep = normalise_board([v], {}, {}, strict=False)
        self.assertEqual(v["specifier"], "total=1.5")
        self.assertEqual(rep["counts"]["specifier_captured"], 1)

    def test_dc_pick_not_mislabelled_by_other_line(self):
        # 7 Dec 2026 sr:match:72735948, Igdir FK v Sivasspor: the pick
        # is a 2nd Half DC leg (Draw or Away @1.95) while the halves
        # best_line is a 2H Total line (Over 0.5 @1.18). A blind copy
        # would stamp total=0.5 onto a DC pick; the gated copy must
        # leave the specifier empty.
        v = _verdict(
            eventId="sr:match:72735948", home="Igdir FK", away="Sivasspor",
            market="2nd Half - Double Chance", market_id="85",
            market_family="halves", specifier="", outcome="Draw or Away",
            odds=1.95,
            bookAs={"market_id": "85",
                    "market_name": "2nd Half - Double Chance",
                    "selection_desc": "Draw or Away", "specifier": ""},
            evaluated_families={
                "halves": {
                    "selected": True, "reason": "top",
                    "combined_score": 60.82,
                    "best_line": {
                        "market": "2nd Half - Total", "market_id": "85",
                        "outcome": "Over 0.5", "odds": 1.18,
                        "specifier": "total=0.5", "combined_score": 60.82}}})
        normalise_verdict(v, _event_1x2())
        self.assertEqual(v["specifier"], "")
        self.assertEqual(v["bookAs"]["specifier"], "")

    def test_market14_best_line_captured(self):
        # Market 14 Handicap 3-way: best_line hcp=0:2 matches the pick.
        v = _verdict(
            eventId="sr:match:72814334", home="FC Dinamo City",
            away="Vllaznia Shkoder", market="Handicap", market_id="14",
            market_family="handicap_3way", specifier="", outcome="Away (0:2)",
            odds=1.16,
            bookAs={"market_id": "14", "market_name": "Handicap",
                    "selection_desc": "Away (0:2)", "specifier": ""},
            evaluated_families={
                "handicap_3way": {
                    "selected": True, "reason": "top",
                    "combined_score": 76.4,
                    "best_line": {
                        "market": "Handicap", "market_id": "14",
                        "outcome": "Away (0:2)", "odds": 1.16,
                        "specifier": "hcp=0:2", "combined_score": 76.4}}})
        normalise_verdict(v, _event_1x2())
        self.assertEqual(v["specifier"], "hcp=0:2")
        self.assertEqual(v["bookAs"]["specifier"], "hcp=0:2")

    def test_nonempty_specifier_never_overwritten(self):
        v = self._both_halves_verdict()
        v["specifier"] = "total=2.5"
        v["bookAs"]["specifier"] = "total=2.5"
        self.assertIsNone(capture_pick_specifier(v))
        self.assertEqual(v["specifier"], "total=2.5")

    def test_empty_best_line_specifier_captures_nothing(self):
        v = self._both_halves_verdict()
        v["evaluated_families"]["both_halves"]["best_line"]["specifier"] = ""
        self.assertIsNone(capture_pick_specifier(v))
        self.assertEqual(v["specifier"], "")

    def test_stale_bookas_left_alone(self):
        # bookAs describes a different market than the pick: the
        # top-level capture still fires, but the stale bookAs is not
        # rewritten (that is a different defect, not this fix's).
        v = self._both_halves_verdict()
        v["bookAs"]["market_name"] = "Away Team Or Under X.5"
        v["bookAs"]["selection_desc"] = "Yes"
        normalise_verdict(v, _event_1x2())
        self.assertEqual(v["specifier"], "total=1.5")
        self.assertEqual(v["bookAs"]["specifier"], "")


if __name__ == "__main__":
    unittest.main()
