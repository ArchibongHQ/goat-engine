"""Tests for the P8 Kaunitz consensus-outlier screen (swap trigger S6).

Stdlib unittest only — same style as the C1 suite (tests/run_tests.py
discovers this file alongside test_goat_verifier.py). Run with:

    python3 tests/run_tests.py

from the P8 staging directory.

Coverage:
  * Unit: kaunitz_screen flag/no-flag boundaries (incl. the exact
    10% threshold), derive_fair_odds hand-computed DNB/DC values,
    screen_outcome no-mapping families, load_consensus (good file,
    <min_books dropped, malformed entries skipped, missing/unreadable,
    non-finite values, stale date, oversize file, skipped-list cap,
    params min-books floor, probs/odds coherence).
  * _s6_params validation: defaults, invalid mode fails closed to
    shadow, out-of-range numbers fall back to defaults with problems
    recorded, custom threshold moves the S6 decision. NE31: min_odds
    is removed entirely — a stale s6.min_odds is recorded, never
    honoured, and no odds floor applies on any route.
  * Integration (decide_swap on synthetic boards, future kickoffs so
    D7 agrees): S6 fires to the outlier DNB; S6 does not fire when
    the original is already an outlier; S6 does not fire with no
    consensus data; shadow mode logs S6_SHADOW and never swaps; a
    1.23 outlier that clears the margin now swaps via S6 (NE31: the
    F-191 1.25 floor is removed); S6 never swaps to Under (candidate
    pool + screen mapping); S1 precedence over S6 (S3 is gone with
    D11, NE31); an S6 exception falls through to the label path and
    is recorded as s6_error; the original is screened at its live
    inventory price; the market-id guard falls back verdict -> leg
    -> fail-closed.
  * Real-board regression (1 Dec corrected board): Coventry City v
    Ipswich Town and Arnett Gardens v Chapelton Maroons screen
    negative on every 1X2-family outcome (real Bookie prices vs
    the real 3-book / 2-book consensus) and evaluate_s6 returns
    no_outlier for the real Coventry leg.
  * Full gate: the s6 summary block appears in the verdict file and
    the S6 swap lands in the difference log; the no-removal invariant
    holds (S6 never removes a leg); missing/stale consensus files
    report their status; WITHHELD verdicts carry a minimal s6 block.
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ci_skip import has_path, load_json_file  # noqa: E402

import goat_scoring as _goat_scoring  # noqa: E402  (F7 flag for pre-flip pins)
from engine import goat_verifier
from engine import goat_verifier_market_model as mm
from engine import goat_verifier_rederive as rd
from engine.goat_verifier_p8 import (
    KAUNITZ_DEFAULT_THRESHOLD, _s6_params, derive_fair_odds, evaluate_s6,
    kaunitz_screen, load_consensus, screen_outcome, try_s6_swap,
)
from engine.goat_verifier_swap import decide_swap, evaluate_candidates

DATE = "2026-12-02"
# NE21 (2 Dec 2026): FIXED_TS is the frozen D7 clock — 04:00 WAT, before
# the fixtures' 12:00 WAT kickoffs. Every gate run in this file passes
# it as --fixed-timestamp, so D7 evaluates bindability at 04:00 WAT
# whatever time of day the suite actually runs. Do not move it past
# 11:50 WAT (the 10-minute kickoff buffer) or the pins below drift.
FIXED_TS = "2026-12-02T04:00:00+01:00"
NOW = datetime(2026, 12, 2, 8, 0, tzinfo=ZoneInfo("Africa/Lagos"))
STAGING = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN_DIR = os.path.join(os.path.expanduser("~"), "workspace", "daily-runs",
                       "2026-12-01")
CONSENSUS_FIXTURE = os.path.join(STAGING, "tests", "fixtures",
                                 "consensus_2026-12-01.json")

PARAMS = json.load(open(os.path.join(STAGING, "verifier_params.json")))
# NE3 (2 Dec 2026): the staged params file now ships s6.mode "live"
# (Peter's order ~07:39 WAT, F-191 approved). These tests pin the S6
# swap MECHANISM, which only runs in live mode, so they run against
# this live-mode file; shadow mode itself is pinned by
# test_s6_shadow_mode_logs_and_never_swaps (explicit shadow params)
# and by test_gate_shadow_mode_logs_shadow_and_keeps_disagreement.
assert PARAMS["s6"]["mode"] == "live", "NE3 staging: s6.mode must be live"


# ---------------------------------------------------------------------------
# Fixture builders (copied from the C1 suite's shape, adapted for S6)
# ---------------------------------------------------------------------------

def make_event(event_id, home, away, league, markets):
    """markets: list of dicts {id, name, specifier, outcomes:{outcome: odds}}.

    Shape mirrors the real Bookie sweep packet: markets live under
    event["odds"]["markets"; kickoff is a fixed 2026-12-02 noon WAT
    and D7 agrees because the gate runs with the frozen --fixed-timestamp
    (FIXED_TS, 04:00 WAT — NE21), not because the suite runs pre-noon."""
    return {"eventId": event_id, "home": home, "away": away, "league": league,
            "odds": {"markets": markets},
            "kickoff_wat": "2026-12-02T12:00:00+01:00"}


def halves_record(f1h, a1h, f2h, a2h, matches=10):
    return {"avg_1h_goals_for": f1h, "avg_1h_goals_against": a1h,
            "avg_2h_goals_for": f2h, "avg_2h_goals_against": a2h,
            "matches": matches}


def make_verdict(event_id, home, away, league, market, market_id, specifier,
                 outcome, odds, raw_prob, raw_edge,
                 previews_found=12, sources_checked=1, **extra):
    """Combined score from the same breakdown the plan's rule 22 uses.
    previews_found=12 with sources_checked=1 makes D10 disagree via the
    no-second-source branch (the edge is unproven, not wrong) while
    keeping the rule-16 preview count clean for the P1 gate."""
    breakdown = {
        "edge": round(min(100.0, max(0.0, 5.0 * raw_edge)), 1),
        "confidence": int(round(raw_prob)),
        "data": 80, "lowvar": 70, "news": 50,
    }
    combined = (0.30 * breakdown["edge"] + 0.30 * breakdown["confidence"]
                + 0.15 * breakdown["data"] + 0.15 * breakdown["lowvar"]
                + 0.10 * breakdown["news"])
    v = {"eventId": event_id, "home": home, "away": away, "league": league,
         "verdict": "SELECTION", "market": market,
         "market_id": str(market_id), "specifier": specifier,
         "outcome": outcome, "odds": odds,
         "confidence": int(round(raw_prob)), "raw_prob": round(raw_prob, 1),
         "raw_edge": round(raw_edge, 1), "value_edge": round(raw_edge, 1),
         "implied_prob": round(raw_prob, 1),
         "combined_score": round(combined, 2),
         "score_breakdown": breakdown,
         "previews_found": previews_found, "sources_checked": sources_checked,
         "second_source": False,
         "rationale": "S6 test fixture", "evaluated_families": ["1x2"],
         "thin_data": False}
    v.update(extra)
    return v


def make_enrichment(event_id):
    return {event_id: {
        "league": "Test League",
        "goal_timing_halves": {
            "home": halves_record(0.55, 0.45, 0.65, 0.50),
            "away": halves_record(0.45, 0.55, 0.50, 0.65)},
    }}


def consensus_for(event_id, fair_probs, n_books=3):
    return {"date": DATE, "method": "proportional", "min_books": 2,
            "fixtures": {event_id: {
                "home": "Alpha FC", "away": "Beta FC",
                "method": "proportional", "n_books": n_books,
                "books": ["bookie_ng", "pinnacle", "msport"],
                "fair_probs": fair_probs,
                "fair_odds": {k: round(1.0 / p, 4)
                              for k, p in fair_probs.items()}}}}


def fire_fixture():
    """The S6 fire case (numbers verified against the staged verifier):
    original 1X2 Home @1.90 (55%, +4.5 edge) is NOT an outlier
    (consensus fair 2.00, edge -5.0%); DNB Home @1.70 IS one
    (consensus fair 1.48, edge +14.9%) and clears the improvement
    margin (score +0.1 pts, p_mm +17.9 pp). The leg is MISMATCH only
    on D10 (label-only), so S1-S5 all pass through and S6 fires.
    DC 1X/12 are eligible via p_mm but NOT outliers — the screen
    filters them, which is part of what this fixture pins."""
    ev = make_event("sr:match:2001", "Alpha FC", "Beta FC", "Test League", [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 1.90, "Draw": 3.90, "Away": 4.50}},
        {"id": "10", "name": "Draw No Bet", "specifier": "",
         "outcomes": {"Home": 1.70, "Away": 2.30}},
        {"id": "11", "name": "Double Chance", "specifier": "",
         "outcomes": {"Home or Draw": 1.30, "Home or Away": 1.35,
                      "Draw or Away": 2.20}},
        {"id": "18", "name": "Over/Under", "specifier": "2.5",
         "outcomes": {"Over": 2.10, "Under": 1.75}},
    ])
    v = make_verdict("sr:match:2001", "Alpha FC", "Beta FC", "Test League",
                     "1X2", "1", "", "Home", 1.90, 55.0, 4.5,
                     p_win=0.55, p_draw=0.255)
    consensus = consensus_for("sr:match:2001",
                              {"Home": 0.50, "Draw": 0.26, "Away": 0.24})
    return ev, v, consensus


def clean_fixture():
    """A leg that passes everything (C1 good-board F2 shape): 1X2 Home
    @1.43 recorded from the de-vigged 1X2, full evidence trail."""
    ev = make_event("sr:match:2002", "Gamma FC", "Delta FC", "Test League", [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 1.43, "Draw": 5.00, "Away": 8.00}},
        {"id": "10", "name": "Draw No Bet", "specifier": "",
         "outcomes": {"Home": 1.25, "Away": 3.80}},
        {"id": "18", "name": "Over/Under", "specifier": "2.5",
         "outcomes": {"Over": 1.80, "Under": 2.00}},
    ])
    p = mm.devig_proportional_list([1.43, 5.00, 8.00])
    v = make_verdict("sr:match:2002", "Gamma FC", "Delta FC", "Test League",
                     "1X2", "1", "", "Home", 1.43, p[0] * 100,
                     (p[0] * 1.43 - 1.0) * 100,
                     previews_found=12, sources_checked=2,
                     p_win=round(p[0], 4), p_draw=round(p[1], 4))
    v["second_source"] = True
    return ev, v


def s6_context(ev, enrichment, consensus):
    return {"league_means": rd.league_half_means(enrichment),
            "corner_mean": rd.league_corner_mean(enrichment),
            "events_by_id": {ev["eventId"]: ev},
            "consensus": consensus}


def leg_from_verdict(v):
    return {"eventId": v["eventId"], "market": v["market"],
            "market_id": v["market_id"], "specifier": v["specifier"],
            "outcome": v["outcome"], "odds": v["odds"]}


def rederive(ev, v, enrichment, consensus, params=None, slip_name="40 best"):
    ctx = s6_context(ev, enrichment, consensus)
    return rd.rederive_leg(v, leg_from_verdict(v), ev,
                           enrichment[ev["eventId"]], ctx,
                           params or PARAMS, now_wat=NOW,
                           slip_name=slip_name, slip_rank=1), ctx


def decide(ev, v, enrichment, consensus, red, params=None):
    ctx = s6_context(ev, enrichment, consensus)
    return decide_swap(v, leg_from_verdict(v), ev,
                       enrichment[ev["eventId"]], ctx,
                       params or PARAMS, red, DATE, "run-1", 1,
                       "goat-verifier 1.1.0", FIXED_TS)


def floor_fixture():
    """The former F-191 floor case (numbers verified against the staged
    verifier): strong home side. DC "Home or Draw" @1.23 IS an
    outlier (consensus fair 1.111, edge +10.7%) and clears the margin
    (score +5.4 pts, p_mm +17.2 pp). NE31 (2 Dec 2026): the F-191
    1.25 floor is removed entirely, so the 1.23 candidate now enters
    the pool and S6 swaps to it — this fixture is the proof that no
    odds floor applies on any route."""
    # D2 (3 Dec 2026): raw_edge re-tuned -6.4 -> -3.0 for the power
    # de-vig — the power p_mm (0.7495) vs proportional imp_mr (0.7226)
    # puts the re-derived edge at +2.7, and the D4 gap (0.30 x edge
    # delta) needs the recorded edge at -3.0 to stay inside 2.0.
    ev = make_event("sr:match:2003", "Alpha FC", "Beta FC", "Test League", [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 1.30, "Draw": 5.00, "Away": 10.50}},
        {"id": "10", "name": "Draw No Bet", "specifier": "",
         "outcomes": {"Home": 1.18, "Away": 5.50}},
        {"id": "11", "name": "Double Chance", "specifier": "",
         "outcomes": {"Home or Draw": 1.23, "Home or Away": 1.15,
                      "Draw or Away": 3.20}},
        {"id": "18", "name": "Over/Under", "specifier": "2.5",
         "outcomes": {"Over": 1.90, "Under": 1.95}},
    ])
    v = make_verdict("sr:match:2003", "Alpha FC", "Beta FC", "Test League",
                     "1X2", "1", "", "Home", 1.30, 72.0, -3.0,
                     p_win=0.72, p_draw=0.189)
    consensus = consensus_for("sr:match:2003",
                              {"Home": 0.70, "Draw": 0.20, "Away": 0.10})
    return ev, v, consensus


# ---------------------------------------------------------------------------
# Unit: the screen itself
# ---------------------------------------------------------------------------

class TestKaunitzScreen(unittest.TestCase):
    def test_flag_above_threshold(self):
        s = kaunitz_screen(2.20, {"fair_odds": {"Home": 2.00}}, "Home")
        self.assertTrue(s["flag"])
        self.assertAlmostEqual(s["edge"], 0.10, places=9)

    def test_flag_at_exact_threshold(self):
        # edge == threshold flags (>= in D1's contract).
        s = kaunitz_screen(1.10, {"fair_odds": {"Home": 1.00}}, "Home")
        self.assertTrue(s["flag"])

    def test_no_flag_below_threshold(self):
        s = kaunitz_screen(1.09, {"fair_odds": {"Home": 1.00}}, "Home")
        self.assertFalse(s["flag"])
        self.assertAlmostEqual(s["edge"], 0.09, places=9)

    def test_no_flag_when_shorter_than_consensus(self):
        s = kaunitz_screen(1.90, {"fair_odds": {"Home": 2.00}}, "Home")
        self.assertFalse(s["flag"])
        self.assertAlmostEqual(s["edge"], -0.05, places=9)

    def test_missing_consensus_price_is_not_a_flag(self):
        s = kaunitz_screen(1.90, {"fair_odds": {}}, "Home")
        self.assertFalse(s["flag"])
        self.assertIsNone(s["consensus_fair_odds"])

    def test_missing_offered_price_is_not_a_flag(self):
        s = kaunitz_screen(None, {"fair_odds": {"Home": 2.00}}, "Home")
        self.assertFalse(s["flag"])

    def test_default_threshold_is_d1_value(self):
        self.assertEqual(KAUNITZ_DEFAULT_THRESHOLD, 0.10)

    def test_derive_fair_odds_1x2(self):
        probs = {"Home": 0.50, "Draw": 0.26, "Away": 0.24}
        self.assertAlmostEqual(derive_fair_odds(probs, "1x2", "Home"), 2.0)
        self.assertAlmostEqual(derive_fair_odds(probs, "1x2", "Draw"),
                               1.0 / 0.26, places=4)
        self.assertAlmostEqual(derive_fair_odds(probs, "1x2", "Away"),
                               1.0 / 0.24, places=4)

    def test_derive_fair_odds_dnb_dc_hand_computed(self):
        # Same formulas as rederive_probability's D2/D3.
        probs = {"Home": 0.50, "Draw": 0.26, "Away": 0.24}
        self.assertAlmostEqual(
            derive_fair_odds(probs, "draw_no_bet", "Home"), 1.48, places=4)
        self.assertAlmostEqual(
            derive_fair_odds(probs, "draw_no_bet", "Away"),
            (0.50 + 0.24) / 0.24, places=4)
        self.assertAlmostEqual(
            derive_fair_odds(probs, "double_chance", "Home or Draw"),
            1.0 / (0.50 + 0.26), places=4)
        self.assertAlmostEqual(
            derive_fair_odds(probs, "double_chance", "Home or Away"),
            1.0 / (0.50 + 0.24), places=4)
        self.assertAlmostEqual(
            derive_fair_odds(probs, "double_chance", "Draw or Away"),
            1.0 / (0.26 + 0.24), places=4)

    def test_derive_fair_odds_unmapped_outcomes_are_none(self):
        # DNB has no Draw, DC has no single Draw, totals has no mapping
        # at all — the screen cannot run, and the caller must see None
        # (not a fabricated fair price).
        probs = {"Home": 0.50, "Draw": 0.26, "Away": 0.24}
        self.assertIsNone(derive_fair_odds(probs, "draw_no_bet", "Draw"))
        self.assertIsNone(derive_fair_odds(probs, "double_chance", "Draw"))
        self.assertIsNone(derive_fair_odds(probs, "totals", "Over"))
        self.assertIsNone(derive_fair_odds(probs, "totals", "Under"))
        self.assertIsNone(derive_fair_odds(probs, "1x2", "Home or Draw"))

    def test_kaunitz_screen_reports_screen_ran(self):
        # RT-5: "screen could not run" must be distinguishable from
        # "screened, not an outlier" — both have flag False.
        ran = kaunitz_screen(1.90, {"fair_odds": {"Home": 2.00}}, "Home")
        self.assertTrue(ran["screen_ran"])
        self.assertFalse(ran["flag"])
        no_consensus = kaunitz_screen(1.90, None, "Home")
        self.assertFalse(no_consensus["flag"])
        self.assertFalse(no_consensus["screen_ran"])
        no_price = kaunitz_screen(1.90, {"fair_odds": {}}, "Home")
        self.assertFalse(no_price["flag"])
        self.assertFalse(no_price["screen_ran"])

    def test_screen_outcome_reports_screen_ran(self):
        probs = {"Home": 0.50, "Draw": 0.26, "Away": 0.24}
        ran = screen_outcome(1.90, probs, "1x2", "Home", 0.10)
        self.assertTrue(ran["screen_ran"])
        unscreenable = screen_outcome(2.10, probs, "totals", "Over", 0.10)
        self.assertFalse(unscreenable["flag"])
        self.assertFalse(unscreenable["screen_ran"])
        guarded = screen_outcome(2.90, probs, "1x2", "Home", 0.10,
                                 market_id="63")
        self.assertFalse(guarded["flag"])
        self.assertFalse(guarded["screen_ran"])

    def test_screen_outcome_no_mapping_for_totals(self):
        probs = {"Home": 0.50, "Draw": 0.26, "Away": 0.24}
        s = screen_outcome(2.40, probs, "totals", "Under", 0.10)
        self.assertFalse(s["flag"])
        self.assertIsNone(s["consensus_fair_odds"])
        self.assertIn("No consensus mapping", s["note"])

    def test_screen_outcome_rejects_non_fulltime_market_ids(self):
        # The real-board regression case: "1st Half - Double Chance"
        # Home or Away @1.56 (market id 63) reads +13.3% against the
        # FULL-TIME DC-12 fair 1.376 — a false outlier, because a
        # first-half market's fair price is not the full-time fair
        # price. The market-id guard rejects it.
        probs = {"Home": 0.50, "Draw": 0.26, "Away": 0.24}
        s = screen_outcome(1.56, probs, "double_chance", "Home or Away",
                           0.10, market_id="63")
        self.assertFalse(s["flag"])
        self.assertIsNone(s["consensus_fair_odds"])
        self.assertIn("not a full-time", s["note"])
        # The same price at the full-time DC id screens normally.
        # (Fair DC-12 here is 1/(0.50+0.24) = 1.3514, so 1.56 reads
        # +15.4% — the +13.3% figure in the module docstring is the
        # real Coventry leg, whose consensus fair is 1.3765.)
        s = screen_outcome(1.56, probs, "double_chance", "Home or Away",
                           0.10, market_id="11")
        self.assertTrue(s["flag"])
        self.assertAlmostEqual(s["edge"], 0.1544, places=3)
        # market_id omitted (legacy callers): no guard, screens normally.
        s = screen_outcome(1.56, probs, "double_chance", "Home or Away", 0.10)
        self.assertTrue(s["flag"])


class TestLoadConsensus(unittest.TestCase):
    def test_real_fixture_file_loads(self):
        consensus, status = load_consensus(CONSENSUS_FIXTURE)
        self.assertEqual(status, "loaded")
        self.assertEqual(len(consensus["fixtures"]), 2)
        self.assertEqual(consensus["skipped"], [])
        self.assertEqual(consensus["fixtures"]["sr:match:72221444"]["n_books"], 3)
        self.assertEqual(consensus["fixtures"]["sr:match:74695564"]["n_books"], 2)

    def test_entry_below_min_books_is_skipped_not_fatal(self):
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": {
                    "sr:match:9001": {"n_books": 1, "method": "proportional",
                                      "fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2}},
                    "sr:match:9002": {"n_books": 2, "method": "proportional",
                                      "fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2}}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as fh:
            json.dump(data, fh)
            path = fh.name
        try:
            consensus, status = load_consensus(path)
            self.assertEqual(status, "loaded")
            self.assertNotIn("sr:match:9001", consensus["fixtures"])
            self.assertIn("sr:match:9002", consensus["fixtures"])
            self.assertIn("sr:match:9001", consensus["skipped"])
        finally:
            os.unlink(path)

    def test_malformed_entry_is_skipped_not_fatal(self):
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": {
                    "sr:match:9001": {"n_books": 3, "method": "proportional"},
                    "sr:match:9002": {"n_books": 3, "method": "proportional",
                                      "fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2}}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as fh:
            json.dump(data, fh)
            path = fh.name
        try:
            consensus, status = load_consensus(path)
            self.assertEqual(status, "loaded")
            self.assertNotIn("sr:match:9001", consensus["fixtures"])
            self.assertIn("sr:match:9002", consensus["fixtures"])
            self.assertIn("sr:match:9001", consensus["skipped"])
        finally:
            os.unlink(path)

    def test_missing_file(self):
        consensus, status = load_consensus("/nonexistent/consensus.json")
        self.assertIsNone(consensus)
        self.assertEqual(status, "missing_file")

    def test_unreadable_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as fh:
            fh.write("{not json")
            path = fh.name
        try:
            consensus, status = load_consensus(path)
            self.assertIsNone(consensus)
            self.assertEqual(status, "unreadable")
        finally:
            os.unlink(path)

    # -- review fixes: load_consensus must never crash on bad input --
    def _load_data(self, data, **kwargs):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as fh:
            json.dump(data, fh)
            path = fh.name
        try:
            return load_consensus(path, **kwargs)
        finally:
            os.unlink(path)

    def _load_text(self, text, **kwargs):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as fh:
            fh.write(text)
            path = fh.name
        try:
            return load_consensus(path, **kwargs)
        finally:
            os.unlink(path)

    def _good_entry(self, **over):
        entry = {"n_books": 3, "method": "proportional",
                 "fair_probs": {"Home": 0.5, "Draw": 0.3, "Away": 0.2}}
        entry.update(over)
        return entry

    def test_no_usable_fixtures_branches(self):
        # Empty fixtures, a list, a missing key, and a non-dict file
        # are all "no_usable_fixtures" (or "unreadable" for the
        # non-dict file) — never a crash, never a silent empty load.
        for fixtures in ({}, [], None):
            data = {"date": DATE, "method": "proportional", "min_books": 2}
            if fixtures is not None:
                data["fixtures"] = fixtures
            consensus, status = self._load_data(data)
            self.assertIsNone(consensus)
            self.assertEqual(status, "no_usable_fixtures",
                             "fixtures=%r" % (fixtures,))
        consensus, status = self._load_text("[1, 2, 3]")
        self.assertIsNone(consensus)
        self.assertEqual(status, "unreadable")

    def test_probs_only_and_odds_only_derive(self):
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": {
                    "sr:match:9101": self._good_entry(),
                    "sr:match:9102": {"n_books": 3,
                                      "fair_odds": {"Home": 2.0, "Draw": 3.3333,
                                                    "Away": 5.0}}}}
        consensus, status = self._load_data(data)
        self.assertEqual(status, "loaded")
        self.assertAlmostEqual(
            consensus["fixtures"]["sr:match:9101"]["fair_odds"]["Home"], 2.0)
        self.assertAlmostEqual(
            consensus["fixtures"]["sr:match:9102"]["fair_probs"]["Home"], 0.5)

    def test_nonfinite_n_books_is_skipped_not_a_crash(self):
        # json.load parses Infinity/NaN; the old _num let them through
        # and int() then raised OverflowError/ValueError, aborting the
        # whole run. Both must be skipped, the good entry kept.
        text = ('{"date": "%s", "method": "proportional", "min_books": 2, '
                '"fixtures": {'
                '"sr:match:9201": {"n_books": Infinity, "fair_probs": '
                '{"Home": 0.5, "Draw": 0.3, "Away": 0.2}}, '
                '"sr:match:9202": {"n_books": NaN, "fair_probs": '
                '{"Home": 0.5, "Draw": 0.3, "Away": 0.2}}, '
                '"sr:match:9203": {"n_books": 3, "fair_probs": '
                '{"Home": 0.5, "Draw": 0.3, "Away": 0.2}}}}' % DATE)
        consensus, status = self._load_text(text)
        self.assertEqual(status, "loaded")
        self.assertNotIn("sr:match:9201", consensus["fixtures"])
        self.assertNotIn("sr:match:9202", consensus["fixtures"])
        self.assertIn("sr:match:9203", consensus["fixtures"])
        self.assertIn("sr:match:9201", consensus["skipped"])
        self.assertIn("sr:match:9202", consensus["skipped"])

    def test_nondict_probs_or_odds_is_skipped_not_a_crash(self):
        # One dict + one list/str used to reach .get() and raise
        # AttributeError, withholding the whole board (VERIFIER_CRASH).
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": {
                    "sr:match:9301": {"n_books": 3,
                                      "fair_probs": [0.5, 0.3, 0.2],
                                      "fair_odds": {"Home": 2.0, "Draw": 3.3333,
                                                    "Away": 5.0}},
                    "sr:match:9302": {"n_books": 3,
                                      "fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2},
                                      "fair_odds": "2.0/3.3/5.0"},
                    "sr:match:9303": self._good_entry()}}
        consensus, status = self._load_data(data)
        self.assertEqual(status, "loaded")
        self.assertNotIn("sr:match:9301", consensus["fixtures"])
        self.assertNotIn("sr:match:9302", consensus["fixtures"])
        self.assertIn("sr:match:9303", consensus["fixtures"])

    def test_missing_n_books_is_skipped(self):
        # n_books is REQUIRED: without it the min-books gate cannot be
        # verified, so the entry is malformed — it must not be
        # grandfathered in with n_books None.
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": {
                    "sr:match:9401": {"fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2}},
                    "sr:match:9402": self._good_entry()}}
        consensus, status = self._load_data(data)
        self.assertEqual(status, "loaded")
        self.assertNotIn("sr:match:9401", consensus["fixtures"])
        self.assertIn("sr:match:9402", consensus["fixtures"])
        self.assertIn("sr:match:9401", consensus["skipped"])

    def test_incoherent_probs_and_odds_is_skipped(self):
        # When BOTH sides are supplied they must agree (|1/p - o|
        # within 0.02): a corrupt file must not make kaunitz_screen
        # (reads fair_odds) and screen_outcome (derives from
        # fair_probs) disagree about the same outcome.
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": {
                    "sr:match:9501": {"n_books": 3,
                                      "fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2},
                                      "fair_odds": {"Home": 3.0, "Draw": 3.3333,
                                                    "Away": 5.0}},
                    "sr:match:9502": {"n_books": 3,
                                      "fair_probs": {"Home": 0.5, "Draw": 0.3,
                                                     "Away": 0.2},
                                      "fair_odds": {"Home": 2.0, "Draw": 3.3333,
                                                    "Away": 5.0}}}}
        consensus, status = self._load_data(data)
        self.assertEqual(status, "loaded")
        self.assertNotIn("sr:match:9501", consensus["fixtures"])
        self.assertIn("sr:match:9502", consensus["fixtures"])

    def test_min_books_floor_is_the_params_floor(self):
        # RT-1: the effective gate is max(params floor, file
        # min_books) — the file never lowers its own gate.
        data = {"date": DATE, "method": "proportional", "min_books": 1,
                "fixtures": {
                    "sr:match:9601": self._good_entry(n_books=1),
                    "sr:match:9602": self._good_entry(n_books=2)}}
        consensus, status = self._load_data(data, min_books_floor=2)
        self.assertEqual(status, "loaded")
        self.assertNotIn("sr:match:9601", consensus["fixtures"])
        self.assertIn("sr:match:9602", consensus["fixtures"])
        self.assertEqual(consensus["min_books"], 2)
        # A stricter file still governs: file 3, floor 2 -> gate 3.
        data = {"date": DATE, "method": "proportional", "min_books": 3,
                "fixtures": {
                    "sr:match:9601": self._good_entry(n_books=1),
                    "sr:match:9602": self._good_entry(n_books=2),
                    "sr:match:9603": self._good_entry(n_books=3)}}
        consensus, status = self._load_data(data, min_books_floor=2)
        self.assertEqual(status, "loaded")
        self.assertNotIn("sr:match:9601", consensus["fixtures"])
        self.assertNotIn("sr:match:9602", consensus["fixtures"])
        self.assertIn("sr:match:9603", consensus["fixtures"])
        self.assertEqual(consensus["min_books"], 3)

    def test_stale_date_is_refused(self):
        # RT-10: a file whose date differs from the run date is a
        # stale file reused after a D1 failure — refuse it, never
        # screen silently against yesterday's fair odds.
        data = {"date": "2026-12-01", "method": "proportional",
                "min_books": 2,
                "fixtures": {"sr:match:9701": self._good_entry()}}
        consensus, status = self._load_data(data, expected_date=DATE)
        self.assertIsNone(consensus)
        self.assertEqual(status, "consensus_stale")
        # Matching date loads; a file with no date cannot be
        # freshness-checked and is accepted (the producer should
        # write one).
        data["date"] = DATE
        consensus, status = self._load_data(data, expected_date=DATE)
        self.assertEqual(status, "loaded")
        del data["date"]
        consensus, status = self._load_data(data, expected_date=DATE)
        self.assertEqual(status, "loaded")

    def test_oversize_file_is_refused(self):
        # RT-11: a >5 MB consensus file is refused rather than parsed
        # into the verdict (bounded untrusted input).
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as fh:
            fh.write('{"date": "%s", "fixtures": {' % DATE)
            fh.write('"sr:match:9801": %s' % json.dumps(self._good_entry()))
            fh.write(', "sr:match:9802": {"n_books": 3, "note": "'
                     + ("x" * 6_000_000) + '"}}')
            path = fh.name
        try:
            consensus, status = load_consensus(path)
            self.assertIsNone(consensus)
            self.assertEqual(status, "consensus_too_large")
        finally:
            os.unlink(path)

    def test_skipped_list_is_capped_with_count(self):
        # RT-11: the verdict copies the skipped list, so it is capped
        # at 50 entries with the full count recorded.
        fixtures = {"sr:match:%d" % n: {"n_books": 3}
                    for n in range(9900, 9960)}
        fixtures["sr:match:9999"] = self._good_entry()
        data = {"date": DATE, "method": "proportional", "min_books": 2,
                "fixtures": fixtures}
        consensus, status = self._load_data(data)
        self.assertEqual(status, "loaded")
        self.assertEqual(len(consensus["skipped"]), 50)
        self.assertEqual(consensus["skipped_count"], 60)
        self.assertIn("sr:match:9999", consensus["fixtures"])


# ---------------------------------------------------------------------------
# Integration: S6 inside decide_swap
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# _s6_params validation (review fixes: never raises, fails closed)
# ---------------------------------------------------------------------------

class TestS6Params(unittest.TestCase):
    def test_defaults_when_s6_block_missing(self):
        cfg = _s6_params({})
        self.assertEqual(cfg["threshold"], 0.10)
        # NE31: min_odds is gone entirely — no floor key in the config.
        self.assertNotIn("min_odds", cfg)
        self.assertEqual(cfg["min_books"], 2)
        self.assertEqual(cfg["mode"], "live")
        self.assertEqual(cfg["problems"], [])

    def test_nondict_s6_block_falls_back_with_problem(self):
        cfg = _s6_params({"s6": "live"})
        self.assertEqual(cfg["mode"], "live")
        self.assertEqual(cfg["threshold"], 0.10)
        self.assertEqual(len(cfg["problems"]), 1)

    def test_invalid_mode_fails_closed_to_shadow(self):
        # An unknown mode must never behave as live: fail closed.
        cfg = _s6_params({"s6": {"mode": "bogus"}})
        self.assertEqual(cfg["mode"], "shadow")
        self.assertEqual(len(cfg["problems"]), 1)
        self.assertIn("shadow", cfg["problems"][0])

    def test_mode_is_case_insensitive(self):
        self.assertEqual(_s6_params({"s6": {"mode": "SHADOW"}})["mode"],
                         "shadow")
        self.assertEqual(_s6_params({"s6": {"mode": " Live "}})["mode"],
                         "live")

    def test_invalid_threshold_falls_back(self):
        # NaN never fires (edge >= NaN is False); a negative threshold
        # makes nearly everything an outlier (mass swaps); > 1 can
        # never fire. All three fall back to the 0.10 default.
        for bad in (float("nan"), -0.5, 0.0, 2.0, "ten"):
            cfg = _s6_params({"s6": {"threshold": bad}})
            self.assertEqual(cfg["threshold"], 0.10, "threshold=%r" % (bad,))
            self.assertEqual(len(cfg["problems"]), 1, "threshold=%r" % (bad,))

    def test_stale_min_odds_is_ignored_with_problem(self):
        # NE31: min_odds is removed entirely. A stale min_odds in the
        # config is recorded (one problem), never honoured, and the
        # resolved config carries no min_odds key at all.
        for bad in (float("nan"), 0.9, 1.0, "low"):
            cfg = _s6_params({"s6": {"min_odds": bad}})
            self.assertNotIn("min_odds", cfg, "min_odds=%r" % (bad,))
            self.assertEqual(len(cfg["problems"]), 1, "min_odds=%r" % (bad,))
            self.assertIn("removed (NE31)", cfg["problems"][0])

    def test_invalid_min_books_falls_back(self):
        for bad in (float("nan"), 1, 0, "two"):
            cfg = _s6_params({"s6": {"min_books": bad}})
            self.assertEqual(cfg["min_books"], 2, "min_books=%r" % (bad,))
            self.assertEqual(len(cfg["problems"]), 1, "min_books=%r" % (bad,))

    def test_custom_threshold_moves_the_decision(self):
        # The fire fixture's DNB edge is +14.86%: it fires at the
        # 0.10 default but not at a 0.20 threshold.
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        params = copy.deepcopy(PARAMS)
        params["s6"] = dict(params["s6"], threshold=0.20)
        red, ctx = rederive(ev, v, enrichment, consensus, params)
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]], ctx, params, red)
        self.assertEqual(ev6["status"], "no_outlier")
        self.assertEqual(ev6["threshold"], 0.20)

    def test_configured_min_odds_is_ignored_and_floor_fixture_swaps(self):
        # NE31: the F-191 floor is removed entirely. A configured
        # min_odds (any value) is ignored — one problem recorded, no
        # min_odds key in the resolved config — and the floor fixture's
        # DC 1X @1.23 now SWAPS via S6 instead of being refused.
        ev, v, consensus = floor_fixture()
        enrichment = make_enrichment(ev["eventId"])
        for low in (1.01, 1.10, 1.20):
            params = copy.deepcopy(PARAMS)
            params["s6"] = dict(params["s6"], min_odds=low)
            cfg = _s6_params(params)
            self.assertNotIn("min_odds", cfg, "min_odds=%r" % (low,))
            self.assertEqual(len(cfg["problems"]), 1, "min_odds=%r" % (low,))
            self.assertIn("removed (NE31)", cfg["problems"][0])
            red, _ctx = rederive(ev, v, enrichment, consensus, params)
            action, rec = decide(ev, v, enrichment, consensus, red, params)
            self.assertEqual(action, "swap", "min_odds=%r" % (low,))
            self.assertEqual(rec.get("trigger"), "S6", "min_odds=%r" % (low,))


class TestS6Swap(unittest.TestCase):
    # These scenarios pin band-map values (written before the F7 flip:
    # candidate score_gain moves with the fitted map). Force the flag
    # off so the scenario is exact; the fitted map is covered by
    # test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        self._saved = _goat_scoring.F7_INTERIM_ENABLED
        _goat_scoring.F7_INTERIM_ENABLED = False
        # Monotone map live by default (14 Dec 2026): step pins under
        # its kill switch.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"

    def tearDown(self):
        _goat_scoring.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_s6_fires_to_the_outlier(self):
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus)
        self.assertEqual(red["verdict"], "MISMATCH")
        # Only the label-only D10 disagrees: S1-S5 have nothing to repair.
        disagree = [k for k, c in red["checks"].items()
                    if c["status"] == "DISAGREE"]
        self.assertEqual(disagree, ["D10"])
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec["kind"], "swap")
        self.assertEqual(rec["trigger"], "S6")
        self.assertEqual(rec["swapped"]["market"], "Draw No Bet")
        self.assertEqual(rec["swapped"]["outcome"], "Home")
        self.assertEqual(rec["swapped"]["odds"], 1.70)
        # The difference-log evidence carries the screen, both sides.
        s6ev = rec["evidence"]["s6_screen"]
        self.assertFalse(s6ev["original_flag"])
        self.assertTrue(s6ev["candidate_flag"])
        self.assertAlmostEqual(s6ev["candidate_edge"], 0.1486, places=3)
        self.assertAlmostEqual(s6ev["original_edge"], -0.05, places=4)
        self.assertEqual(s6ev["threshold"], 0.10)
        # NE31: the s6_screen evidence carries no min_odds (floor gone).
        self.assertNotIn("min_odds", s6ev)
        self.assertEqual(s6ev["n_books"], 3)
        # Pool-weight gate does not apply to a consensus of live prices.
        self.assertEqual(rec["pool_weight_status"], "not_applicable")
        # The evaluation is attached to the rederived result for the
        # 06:30 review to score S6 swaps against counterfactuals.
        ev6 = red["s6_evaluation"]
        self.assertEqual(ev6["status"], "found")
        self.assertEqual(ev6["target"]["market"], "Draw No Bet")
        # INTEGRATION (v4 re-pin, NE1): DNB target score_gain 0.1
        # under the v4 combined score (was 6.0 pre-v4).
        self.assertAlmostEqual(ev6["target"]["score_gain"], 0.1, places=1)
        self.assertAlmostEqual(ev6["target"]["pmm_gain_pp"], 17.9, places=1)
        # Eligible-but-not-outlier DC candidates were screened and dropped.
        screened = {(c["market"], c["outcome"]): c["screen_flag"]
                    for c in ev6["candidates_screened"]}
        self.assertFalse(screened[("Double Chance", "Home or Draw")])
        self.assertFalse(screened[("Double Chance", "Home or Away")])
        self.assertTrue(screened[("Draw No Bet", "Home")])

    def test_s6_no_fire_when_original_is_already_an_outlier(self):
        # Original 1X2 Home @2.20 vs consensus fair 2.00: edge +10.0%,
        # exactly at the threshold, so the screen endorses the original.
        # DNB Home @1.70 is still an outlier AND still eligible via
        # p_mm — the endorsement rule (not the margin) must block it.
        ev = make_event("sr:match:2002", "Alpha FC", "Beta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 2.20, "Draw": 3.90, "Away": 4.50}},
            {"id": "10", "name": "Draw No Bet", "specifier": "",
             "outcomes": {"Home": 1.70, "Away": 2.30}},
            {"id": "11", "name": "Double Chance", "specifier": "",
             "outcomes": {"Home or Draw": 1.30, "Home or Away": 1.35,
                          "Draw or Away": 2.20}},
            {"id": "18", "name": "Over/Under", "specifier": "2.5",
             "outcomes": {"Over": 2.10, "Under": 1.75}},
        ])
        # INTEGRATION (v4): D4 re-derives the edge on the
        # margin-removed implied, so a recorded raw_edge of 10.0 on a
        # leg whose model agrees with the market is a -3.0pt D4 gap
        # and S2 fires -- masking the S6 endorsement under test. The
        # engine's own edge here IS ~0 (model agrees with the market);
        # the +10% is the CONSENSUS edge, which the S6 screen
        # computes itself from odds vs consensus fair 2.00. Record
        # raw_edge 0.0 so D4 agrees and only D10 disagrees.
        v = make_verdict("sr:match:2002", "Alpha FC", "Beta FC", "Test League",
                         "1X2", "1", "", "Home", 2.20, 50.0, 0.0,
                         p_win=0.50, p_draw=0.275)
        consensus = consensus_for("sr:match:2002",
                                  {"Home": 0.50, "Draw": 0.26, "Away": 0.24})
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        self.assertEqual(red["verdict"], "MISMATCH")
        # Prove the candidate WOULD have been eligible: DNB Home clears
        # the p_mm margin (+18 pp).
        cands = evaluate_candidates(v, leg_from_verdict(v), ev,
                                    enrichment[ev["eventId"]], ctx, PARAMS, red)
        dnb = [c for c in cands if c["market"] == "Draw No Bet"
               and c["outcome"] == "Home"]
        self.assertEqual(len(dnb), 1)
        self.assertGreaterEqual(dnb[0]["pmm_gain_pp"], 4.0)
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]], ctx, PARAMS, red)
        self.assertEqual(ev6["status"], "no_outlier")
        self.assertTrue(ev6["original_screen"]["flag"])
        self.assertAlmostEqual(ev6["original_screen"]["edge"], 0.10, places=6)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "label")
        self.assertNotEqual(rec.get("trigger"), "S6")

    def test_s6_no_fire_without_consensus(self):
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus)
        # No consensus file at all: S6 cannot run, the leg labels.
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]],
                          s6_context(ev, enrichment, None), PARAMS, red)
        self.assertEqual(ev6["status"], "no_consensus")
        action, rec = decide(ev, v, enrichment, None, red)
        self.assertEqual(action, "label")
        self.assertNotEqual(rec.get("trigger"), "S6")

    def test_s6_no_fire_when_fixture_has_no_consensus_entry(self):
        ev, v, _consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, None)
        other = consensus_for("sr:match:9999",
                              {"Home": 0.50, "Draw": 0.26, "Away": 0.24})
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]],
                          s6_context(ev, enrichment, other), PARAMS, red)
        self.assertEqual(ev6["status"], "no_fixture")
        action, _rec = decide(ev, v, enrichment, other, red)
        self.assertEqual(action, "label")

    def test_s6_shadow_mode_logs_and_never_swaps(self):
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        params = copy.deepcopy(PARAMS)
        params["s6"] = dict(params["s6"], mode="shadow")
        red, _ctx = rederive(ev, v, enrichment, consensus, params)
        action, rec = decide(ev, v, enrichment, consensus, red, params)
        self.assertEqual(action, "label")
        self.assertEqual(rec["kind"], "label")
        self.assertEqual(rec["trigger"], "S6")
        self.assertEqual(rec["label"], "S6_SHADOW")
        # The would-be target is recorded, the original ships.
        self.assertEqual(rec["s6_would_swap"]["market"], "Draw No Bet")
        self.assertEqual(rec["s6_would_swap"]["outcome"], "Home")
        self.assertEqual(rec["s6_would_swap"]["odds"], 1.70)
        self.assertNotIn("swapped", rec)
        # RT-8: the shadow record must not overwrite the underlying
        # disagreement — the leg reached S6 only because P2 disagreed
        # (D10 here), and the 06:30 review counts labels by trigger.
        self.assertEqual(rec["disagree_checks"], ["D10"])
        self.assertIn("D10", rec["reason"])

    def test_s6_swaps_low_odds_outlier_now(self):
        # NE31: the F-191 floor is removed, so the 1.23 outlier that
        # the old test pinned as floor-blocked now swaps via S6.
        ev, v, consensus = floor_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        self.assertEqual(red["verdict"], "MISMATCH")
        # D2 review (6 Dec 2026): pin the power-era re-derived edge
        # shift. The power p_mm (0.7495) vs proportional imp_mr
        # (0.7226) puts the re-derived edge at +2.8, so the D4 edge
        # delta is +5.8 (recorded -3.0) and the gap is +1.7 — inside
        # the 2.0 threshold, so D4 AGREEs and S6 (not S2) fires. If a
        # future de-vig change moves this edge, the pin fails loudly
        # instead of the raw_edge re-tune silently absorbing it.
        d4 = (red.get("checks") or {}).get("D4") or {}
        self.assertEqual(d4.get("status"), "AGREE")
        self.assertAlmostEqual(d4.get("gap_pts"), 1.7, places=1)
        self.assertIn("edge delta +5.8", d4.get("detail") or "")
        # Step 1: the candidate clears the p_mm margin (+17.2 pp; the
        # score margin is NOT cleared under the v4 combined score,
        # score_gain -2.1 pts) and now ENTERS the pool — no floor
        # blocks it on either route. (M3, review 2 Dec 2026: the old
        # comment here said the candidate cleared the score margin
        # (+5.4 pts); that was the pre-v4 number — the assertion below
        # pins -2.7.)
        cands = evaluate_candidates(v, leg_from_verdict(v), ev,
                                    enrichment[ev["eventId"]], ctx, PARAMS, red)
        dc1x = [c for c in cands if c["market"] == "Double Chance"
                and c["outcome"] == "Home or Draw"]
        self.assertEqual(len(dc1x), 1)
        self.assertEqual(dc1x[0]["odds"], 1.23)
        self.assertAlmostEqual(dc1x[0]["score_gain"], -2.1, places=1)
        self.assertGreaterEqual(dc1x[0]["pmm_gain_pp"], 4.0)
        # Step 2: the screen DOES flag it as an outlier.
        scr = screen_outcome(1.23, {"Home": 0.70, "Draw": 0.20, "Away": 0.10},
                             "double_chance", "Home or Draw", 0.10)
        self.assertTrue(scr["flag"])
        self.assertAlmostEqual(scr["edge"], 0.107, places=3)
        # Step 3: S6 finds it and swaps to it.
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]], ctx, PARAMS, red)
        self.assertEqual(ev6["status"], "found")
        self.assertEqual(ev6["target"]["market"], "Double Chance")
        self.assertEqual(ev6["target"]["outcome"], "Home or Draw")
        self.assertEqual(ev6["target"]["odds"], 1.23)
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec.get("trigger"), "S6")
        self.assertEqual(rec["swapped"]["market"], "Double Chance")
        self.assertEqual(rec["swapped"]["outcome"], "Home or Draw")
        self.assertEqual(rec["swapped"]["odds"], 1.23)

    def test_s6_never_swaps_to_under(self):
        # Under 2.5 is the cheapest market in the book here and the
        # 1X2-family candidates are all non-outliers, so the only
        # "value" on the board is Under — S6 must still never swap
        # to it: the candidate pool excludes Under-direction outcomes
        # and the screen has no totals mapping.
        ev = make_event("sr:match:2004", "Alpha FC", "Beta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.90, "Draw": 3.90, "Away": 4.50}},
            {"id": "10", "name": "Draw No Bet", "specifier": "",
             "outcomes": {"Home": 1.42, "Away": 2.30}},
            {"id": "11", "name": "Double Chance", "specifier": "",
             "outcomes": {"Home or Draw": 1.30, "Home or Away": 1.35,
                          "Draw or Away": 2.20}},
            {"id": "18", "name": "Over/Under", "specifier": "2.5",
             "outcomes": {"Over": 1.95, "Under": 1.85}},
        ])
        v = make_verdict("sr:match:2004", "Alpha FC", "Beta FC", "Test League",
                         "1X2", "1", "", "Home", 1.90, 55.0, 4.5,
                         p_win=0.55, p_draw=0.255)
        consensus = consensus_for("sr:match:2004",
                                  {"Home": 0.50, "Draw": 0.26, "Away": 0.24})
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        self.assertEqual(red["verdict"], "MISMATCH")
        cands = evaluate_candidates(v, leg_from_verdict(v), ev,
                                    enrichment[ev["eventId"]], ctx, PARAMS, red)
        # Guard 1: no Under-direction outcome ever reaches the pool,
        # even though other candidates are present.
        self.assertGreater(len(cands), 0)
        for c in cands:
            self.assertFalse(
                (c.get("family") == "totals"
                 and str(c.get("outcome")).startswith("Under")),
                "Under candidate leaked into the pool: %r" % (c,))
        # Guard 2: the screen cannot run on totals at all.
        scr = screen_outcome(1.85, {"Home": 0.50, "Draw": 0.26, "Away": 0.24},
                             "totals", "Under", 0.10)
        self.assertFalse(scr["flag"])
        self.assertIsNone(scr["consensus_fair_odds"])
        # Integration: no swap, the leg labels.
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "label")
        self.assertNotEqual(rec.get("trigger"), "S6")
        # Note (review): the +30%-plus model edge on a hypothetical
        # Under @2.40 price (formerly a standalone test) is folded
        # here — the S6 path can never select an Under outcome,
        # because the candidate pool excludes Under-direction outcomes
        # and the screen has no totals mapping. A test that only
        # priced a hypothetical market proved nothing about S6.

    def test_s1_beats_s6(self):
        # S6 fires ONLY after S1–S5. Force the S1 condition
        # (model-unproven edge: D5 gap + D6 ev below the floor, no
        # confirmed web fact) on the fire fixture: the leg must swap
        # on S1 and S6 must never run (no s6_evaluation attached).
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus)
        red["checks"]["D5"] = {"status": "DISAGREE", "gap_pp": 25.0}
        red["checks"]["D6"] = {"status": "DISAGREE", "ev_mm": -12.0}
        red["web_fact_confirmed"] = False
        # Pin S1-before-S6 precedence itself: the R23 lower-bound
        # gate (14 Dec audit-live, pinned in test_audit_live_wiring)
        # would block this fixture's S1 target on EV lower bound.
        with mock.patch.dict(os.environ,
                             {"GOAT_AUDIT_VERIFIER_LB": "0"}):
            action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec["trigger"], "S1")
        self.assertNotIn("s6_evaluation", red)

    def test_s3_gone_s6_fires(self):
        # NE31: S3 is gone with the D11 low-variance check (the fire
        # original on a low-variance slip no longer breaches anything —
        # D11 always agrees). The leg now reaches S6, which fires to
        # the outlier exactly as it does without the slip name.
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus,
                             slip_name="Top 10 singles")
        self.assertEqual(red["checks"]["D11"]["status"], "AGREE")
        disagree = [k for k, c in red["checks"].items()
                    if c["status"] == "DISAGREE"]
        self.assertEqual(disagree, ["D10"])
        action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "swap")
        self.assertEqual(rec["trigger"], "S6")
        self.assertIn("s6_evaluation", red)

    def test_s6_exception_falls_through_to_label_and_is_recorded(self):
        # RT-3: an S6 failure must be visible in the verdict (as
        # s6_error on the rederived result, counted by the verdict
        # block) — not a stdout print only. The leg still labels.
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, _ctx = rederive(ev, v, enrichment, consensus)
        with mock.patch("engine.goat_verifier_p8.try_s6_swap",
                        side_effect=RuntimeError("boom")):
            action, rec = decide(ev, v, enrichment, consensus, red)
        self.assertEqual(action, "label")
        self.assertEqual(rec["label"], "EDGE_UNPROVEN")
        self.assertEqual(red.get("s6_error"), "RuntimeError: boom")

    def test_multi_outlier_tie_break_takes_first_ranked(self):
        # RT-12: DNB Home (+14.9%) AND DC 12 (+14.7%) are both
        # outliers here. S6 must take the FIRST-ranked OUTLIER
        # survivor from evaluate_candidates' tie-break (same family,
        # then higher re-derived probability, then lower odds), NOT
        # the largest screen edge — the screen is a gate, not a
        # ranking. DC 1X ranks first overall (highest probability,
        # 0.76) but is not an outlier, so it is filtered out; the
        # first surviving outlier is DC 12, whose edge (14.7%) is
        # SMALLER than DNB's (14.9%) — the conservative preference
        # (shortest-priced, highest-probability survivor) is real
        # and is documented, not edge-aware.
        ev, v, consensus = fire_fixture()
        ev["odds"]["markets"][2]["outcomes"]["Home or Away"] = 1.55
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        cands = evaluate_candidates(v, leg_from_verdict(v), ev,
                                    enrichment[ev["eventId"]], ctx, PARAMS, red)
        first = cands[0]
        self.assertEqual((first["market"], first["outcome"]),
                         ("Double Chance", "Home or Draw"))
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]], ctx, PARAMS, red)
        self.assertEqual(ev6["status"], "found")
        screened = {(c["market"], c["outcome"]): c["screen_flag"]
                    for c in ev6["candidates_screened"]}
        self.assertTrue(screened[("Draw No Bet", "Home")])
        self.assertTrue(screened[("Double Chance", "Home or Away")])
        self.assertFalse(screened[("Double Chance", "Home or Draw")])
        self.assertEqual((ev6["target"]["market"], ev6["target"]["outcome"]),
                         ("Double Chance", "Home or Away"))
        # The target is NOT the largest edge: DNB's edge is bigger.
        dnb = [c for c in ev6["candidates_screened"]
               if c["market"] == "Draw No Bet"][0]
        self.assertGreater(dnb["screen_edge"],
                           ev6["candidate_screen"]["edge"])

    def test_original_screen_uses_live_price_not_recorded(self):
        # RT-4: the original is screened at its LIVE inventory price
        # (same source as the candidates), not its recorded board
        # odds. Two sub-cases:
        # (a) recorded 2.20 (an outlier) but live 1.90 (not) -> the
        # screen clears the original and S6 fires;
        # (b) recorded 1.90 (not) but live 2.20 (an outlier) -> the
        # screen endorses nothing and S6 is blocked.
        # (a)
        ev = make_event("sr:match:2002", "Alpha FC", "Beta FC", "Test League", [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.90, "Draw": 3.90, "Away": 4.50}},
            {"id": "10", "name": "Draw No Bet", "specifier": "",
             "outcomes": {"Home": 1.70, "Away": 2.30}},
            {"id": "11", "name": "Double Chance", "specifier": "",
             "outcomes": {"Home or Draw": 1.30, "Home or Away": 1.35,
                          "Draw or Away": 2.20}},
            {"id": "18", "name": "Over/Under", "specifier": "2.5",
             "outcomes": {"Over": 2.10, "Under": 1.75}},
        ])
        v = make_verdict("sr:match:2002", "Alpha FC", "Beta FC", "Test League",
                         "1X2", "1", "", "Home", 2.20, 50.0, 10.0,
                         p_win=0.50, p_draw=0.275)
        consensus = consensus_for("sr:match:2002",
                                  {"Home": 0.50, "Draw": 0.26, "Away": 0.24})
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        self.assertEqual(red["verdict"], "MISMATCH")
        ev6 = evaluate_s6(v, leg_from_verdict(v), ev,
                          enrichment[ev["eventId"]], ctx, PARAMS, red)
        self.assertEqual(ev6["status"], "found")
        self.assertEqual(ev6["original_odds_source"], "live")
        self.assertAlmostEqual(ev6["original_screen"]["edge"], -0.05,
                               places=4)
        # (b)
        ev2, v2, consensus2 = fire_fixture()
        ev2["odds"]["markets"][0]["outcomes"]["Home"] = 2.20
        enrichment2 = make_enrichment(ev2["eventId"])
        red2, ctx2 = rederive(ev2, v2, enrichment2, consensus2)
        ev6b = evaluate_s6(v2, leg_from_verdict(v2), ev2,
                           enrichment2[ev2["eventId"]], ctx2, PARAMS, red2)
        self.assertEqual(ev6b["status"], "no_outlier")
        self.assertEqual(ev6b["original_odds_source"], "live")
        self.assertTrue(ev6b["original_screen"]["flag"])
        self.assertAlmostEqual(ev6b["original_screen"]["edge"], 0.10,
                               places=6)

    def test_original_screen_market_id_falls_back_to_leg(self):
        # RT-6: the full-time guard must run even when the verdict has
        # no market_id — fall back to the leg's; fail closed when both
        # are missing (never guard-skip).
        ev, v, consensus = fire_fixture()
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, v, enrichment, consensus)
        v2 = copy.deepcopy(v)
        del v2["market_id"]
        leg = {"eventId": v2["eventId"], "market": v2["market"],
               "market_id": "63", "specifier": v2["specifier"],
               "outcome": v2["outcome"], "odds": v2["odds"]}
        ev6 = evaluate_s6(v2, leg, ev, enrichment[ev["eventId"]], ctx,
                          PARAMS, red)
        self.assertFalse(ev6["original_screen"]["flag"])
        self.assertFalse(ev6["original_screen"]["screen_ran"])
        leg2 = dict(leg)
        del leg2["market_id"]
        ev6b = evaluate_s6(v2, leg2, ev, enrichment[ev["eventId"]], ctx,
                           PARAMS, red)
        self.assertFalse(ev6b["original_screen"]["screen_ran"])

    def test_totals_original_screen_cannot_run(self):
        # RT-5: a non-1X2 original is unscreenable (no mapping) —
        # flag False with screen_ran False, not "endorsed". S6 may
        # still upgrade it by design; the record must say so.
        ev, _v, consensus = fire_fixture()
        vt = make_verdict("sr:match:2001", "Alpha FC", "Beta FC",
                          "Test League", "Over/Under", "18", "2.5", "Over",
                          2.10, 55.0, 4.5, p_win=0.55, p_draw=0.255)
        enrichment = make_enrichment(ev["eventId"])
        red, ctx = rederive(ev, vt, enrichment, consensus)
        ev6 = evaluate_s6(vt, leg_from_verdict(vt), ev,
                          enrichment[ev["eventId"]], ctx, PARAMS, red)
        self.assertFalse(ev6["original_screen"]["flag"])
        self.assertFalse(ev6["original_screen"]["screen_ran"])


# ---------------------------------------------------------------------------
# Real-board regression: the 1 Dec corrected board
# ---------------------------------------------------------------------------

@unittest.skipUnless(has_path(os.path.join(RUN_DIR, "events.json")),
                     "1 Dec run folder not present")
class TestS6RealBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Archived .json.gz sibling resolves through load_json_file.
        cls.events = {e["eventId"]: e for e in
                      load_json_file(os.path.join(RUN_DIR, "events.json"))}
        cls.consensus, cls.status = load_consensus(CONSENSUS_FIXTURE)

    def test_coventry_and_arnett_screen_negative_everywhere(self):
        # Real Bookie offered prices (events.json sweep) vs the real
        # consensus (3 books Coventry, 2 books Arnett). Bookie NG
        # has the lowest margin of the books, so it stands BELOW the
        # consensus fair price on every 1X2-family outcome: no outlier,
        # no S6 swap — the screen's no-fire case on real data.
        self.assertEqual(self.status, "loaded")
        for eid in ("sr:match:72221444", "sr:match:74695564"):
            ev = self.events[eid]
            fx = self.consensus["fixtures"][eid]
            for m in ev["odds"]["markets"]:
                if m["id"] not in ("1", "10", "11"):
                    continue
                for outcome, odds in m["outcomes"].items():
                    fam = rd.infer_family(m["name"], outcome)
                    s = screen_outcome(odds, fx["fair_probs"], fam, outcome,
                                       0.10)
                    self.assertFalse(
                        s["flag"],
                        "%s %s %s @%s flagged outlier (edge %s)"
                        % (eid, m["name"], outcome, odds, s["edge"]))
                    self.assertLess(s["edge"], 0.0)
        # Pin the headline numbers (tolerance: the sweep price may move).
        cov = self.consensus["fixtures"]["sr:match:72221444"]
        s = screen_outcome(2.44, cov["fair_probs"], "1x2", "Home", 0.10)
        self.assertAlmostEqual(s["edge"], -0.0181, places=3)
        arn = self.consensus["fixtures"]["sr:match:74695564"]
        s = screen_outcome(1.64, arn["fair_probs"], "1x2", "Home", 0.10)
        self.assertAlmostEqual(s["edge"], -0.0628, places=3)

    def test_coventry_halftime_markets_are_not_screened(self):
        # The false-outlier guard, on the real event: these three
        # markets WOULD flag against the full-time consensus if the
        # market-id guard were absent (1st Half DC 12 @1.56 +13.3%,
        # 1st Half 1X2 Home @2.90 +16.7%, 1X2 - Never Down Home
        # @2.75 +10.7%). With their real market ids they must not.
        ev = self.events["sr:match:72221444"]
        fx = self.consensus["fixtures"]["sr:match:72221444"]
        seen = set()
        for m in ev["odds"]["markets"]:
            if m["name"] in ("1st Half - Double Chance", "1st Half - 1X2",
                             "1X2 - Never Down"):
                for outcome, odds in m["outcomes"].items():
                    fam = rd.infer_family(m["name"], outcome)
                    s = screen_outcome(odds, fx["fair_probs"], fam, outcome,
                                       0.10, market_id=m["id"])
                    self.assertFalse(
                        s["flag"],
                        "%s %s @%s flagged (edge %s) — full-time guard failed"
                        % (m["name"], outcome, odds, s["edge"]))
                    seen.add((m["name"], outcome))
        self.assertGreaterEqual(len(seen), 3,
                                "expected half-time/exotic markets on the "
                                "real Coventry event: %s" % (seen,))

    def test_coventry_leg_evaluates_no_outlier(self):
        # The real Coventry verdict (Over 1.5 @1.21) through evaluate_s6
        # with the real event, real enrichment and real consensus:
        # S6 evaluates and finds no outlier — no S6 swap on the real
        # corrected board. D7 disagrees when re-run today (stale
        # specifier binding + kickoff passed), which is why this test
        # calls evaluate_s6 directly instead of asserting a full-gate
        # verdict on yesterday's board.
        # Test-change-reason: 31 Dec 2026, enrichment_v2.json
        # was archived to its .json.gz sibling; load_json_file
        # resolves the archive, plain json.load errored.
        verdicts = load_json_file(os.path.join(
            RUN_DIR, "verdicts_v6_corrected.json"))
        verdict = next(v for v in verdicts
                       if v["eventId"] == "sr:match:72221444")
        enrichment = load_json_file(os.path.join(
            RUN_DIR, "enrichment_v2.json"))
        ev = self.events["sr:match:72221444"]
        ctx = {"league_means": rd.league_half_means(enrichment),
               "corner_mean": rd.league_corner_mean(enrichment),
               "events_by_id": {"sr:match:72221444": ev},
               "consensus": self.consensus}
        leg = leg_from_verdict(verdict)
        red = rd.rederive_leg(
            verdict, leg, ev, enrichment["sr:match:72221444"], ctx, PARAMS,
            now_wat=datetime(2026, 12, 1, 18, 0, tzinfo=ZoneInfo("Africa/Lagos")),
            slip_name="40 best", slip_rank=1)
        ev6 = evaluate_s6(verdict, leg, ev,
                          enrichment["sr:match:72221444"], ctx, PARAMS, red)
        self.assertEqual(ev6["status"], "no_outlier")
        self.assertFalse(ev6["original_screen"]["flag"])
        self.assertNotIn("target", ev6)


# ---------------------------------------------------------------------------
# Full gate: s6 block in the verdict file, S6 swap in the difference log
# ---------------------------------------------------------------------------

class TestS6Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.validator_path = os.path.join(
            os.path.expanduser("~"), "workspace", "goals",
            "daily-oracle-report-pipeline", "files", "validate_board.py")

    def tearDown(self):
        self.tmp.cleanup()

    def test_gate_reports_s6_and_logs_the_swap(self):
        fire_ev, fire_v, consensus = fire_fixture()
        clean_ev, clean_v = clean_fixture()
        enrichment = {}
        enrichment.update(make_enrichment(fire_ev["eventId"]))
        enrichment.update(make_enrichment(clean_ev["eventId"]))
        board = {"events": [fire_ev, clean_ev], "enrichment": enrichment,
                 "verdicts": [fire_v, clean_v],
                 "slips": [{"name": "40 best",
                            "legs": [fire_v["eventId"], clean_v["eventId"]]}]}
        for name, data in (("events.json", board["events"]),
                           ("enrichment_v2.json", board["enrichment"]),
                           ("verdicts.json", board["verdicts"]),
                           ("slips.json", board["slips"])):
            with open(os.path.join(self.dir, name), "w") as fh:
                json.dump(data, fh)
        consensus_path = os.path.join(self.dir, "consensus.json")
        with open(consensus_path, "w") as fh:
            json.dump(consensus, fh)
        out = os.path.join(self.dir, "out")
        # Mechanism test: run the gate against an explicit live-mode
        # params file (NE3: the staged file is live; the copy here
        # keeps the test independent of the file's mode).
        live_params_path = os.path.join(self.dir, "verifier_params.json")
        with open(live_params_path, "w") as fh:
            json.dump(PARAMS, fh)
        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment_v2.json"),
                "--scope", "slice1", "--out-dir", out,
                "--verifier-params", live_params_path,
                "--validator", self.validator_path,
                "--consensus", consensus_path,
                "--fixed-timestamp", FIXED_TS]
        code = goat_verifier.main(argv)
        result_path = os.path.join(out, "verifier_result_%s.json" % DATE)
        self.assertTrue(os.path.exists(result_path), "no verdict file")
        with open(result_path) as fh:
            result = json.load(fh)
        self.assertEqual(code, 0, json.dumps(result, indent=1)[:2000])
        # The s6 summary block is present and counts the swap.
        s6 = result["s6"]
        self.assertEqual(s6["status"], "loaded")
        self.assertEqual(s6["s6_version"], "p8-kaunitz 1.0.0")
        self.assertEqual(s6["mode"], "live")
        self.assertAlmostEqual(s6["threshold"], 0.10)
        # NE31: the s6 summary carries no min_odds (floor gone).
        self.assertNotIn("min_odds", s6)
        self.assertEqual(s6["min_books"], 2)
        self.assertEqual(s6["params_problems"], [])
        self.assertEqual(s6["fixtures_with_consensus"], 1)
        self.assertEqual(s6["legs_evaluated"], 1)
        self.assertEqual(s6["swaps"], 1)
        self.assertEqual(s6["shadow_evaluations"], 0)
        self.assertEqual(s6["s6_errors"], 0)
        self.assertIsNone(s6["s6_first_error"])
        # NE21: D7 is frozen at FIXED_TS (04:00 WAT, pre-kickoff), so the
        # clean leg's only check outcome is AGREE — it is not S6-evaluated
        # and the fire leg disagrees on D10 only, not D7.
        legs_by_id = {l["eventId"]: l for l in result["legs"]}
        self.assertEqual(
            legs_by_id["sr:match:2002"]["checks"]["D7"]["status"], "AGREE")
        self.assertEqual(
            legs_by_id["sr:match:2001"]["checks"]["D7"]["status"], "AGREE")
        self.assertEqual(
            legs_by_id["sr:match:2001"]["checks"]["D10"]["status"], "DISAGREE")
        # The S6 swap is in the difference log with its screen evidence.
        swap_path = result.get("swap_log")
        self.assertTrue(swap_path and os.path.exists(swap_path))
        with open(swap_path) as fh:
            records = json.load(fh)["records"]
        s6_recs = [r for r in records if r.get("trigger") == "S6"]
        self.assertEqual(len(s6_recs), 1)
        self.assertEqual(s6_recs[0]["kind"], "swap")
        self.assertEqual(s6_recs[0]["swapped"]["market"], "Draw No Bet")
        self.assertIn("s6_screen", s6_recs[0]["evidence"])
        # No-removal invariant: both fixtures still on the board.
        self.assertEqual(len(result["legs"]), 2)
        self.assertEqual({l["eventId"] for l in result["legs"]},
                         {"sr:match:2001", "sr:match:2002"})

    def test_gate_without_consensus_reports_s6_disabled(self):
        fire_ev, fire_v, _consensus = fire_fixture()
        clean_ev, clean_v = clean_fixture()
        enrichment = {}
        enrichment.update(make_enrichment(fire_ev["eventId"]))
        enrichment.update(make_enrichment(clean_ev["eventId"]))
        board = {"events": [fire_ev, clean_ev], "enrichment": enrichment,
                 "verdicts": [fire_v, clean_v],
                 "slips": [{"name": "40 best",
                            "legs": [fire_v["eventId"], clean_v["eventId"]]}]}
        for name, data in (("events.json", board["events"]),
                           ("enrichment_v2.json", board["enrichment"]),
                           ("verdicts.json", board["verdicts"]),
                           ("slips.json", board["slips"])):
            with open(os.path.join(self.dir, name), "w") as fh:
                json.dump(data, fh)
        out = os.path.join(self.dir, "out")
        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment_v2.json"),
                "--scope", "slice1", "--out-dir", out,
                "--verifier-params", os.path.join(STAGING, "verifier_params.json"),
                "--validator", self.validator_path,
                "--fixed-timestamp", FIXED_TS]
        code = goat_verifier.main(argv)
        result_path = os.path.join(out, "verifier_result_%s.json" % DATE)
        with open(result_path) as fh:
            result = json.load(fh)
        self.assertEqual(code, 0)
        self.assertEqual(result["s6"]["status"], "consensus_not_provided")
        self.assertEqual(result["s6"]["swaps"], 0)
        self.assertEqual(result["s6"]["legs_evaluated"], 0)

    # -- review fixes: gate-level s6 status cases --
    def _write_board(self, events, verdicts, enrichment, slips,
                     consensus=None, params=None):
        for name, data in (("events.json", events),
                           ("enrichment_v2.json", enrichment),
                           ("verdicts.json", verdicts),
                           ("slips.json", slips)):
            with open(os.path.join(self.dir, name), "w") as fh:
                json.dump(data, fh)
        consensus_path = None
        if consensus is not None:
            consensus_path = os.path.join(self.dir, "consensus.json")
            with open(consensus_path, "w") as fh:
                json.dump(consensus, fh)
        params_path = os.path.join(STAGING, "verifier_params.json")
        if params is not None:
            params_path = os.path.join(self.dir, "verifier_params.json")
            with open(params_path, "w") as fh:
                json.dump(params, fh)
        return consensus_path, params_path

    def _run_gate(self, consensus_path=None, params_path=None):
        out = os.path.join(self.dir, "out")
        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment_v2.json"),
                "--scope", "slice1", "--out-dir", out,
                "--verifier-params",
                params_path or os.path.join(STAGING, "verifier_params.json"),
                "--validator", self.validator_path,
                "--fixed-timestamp", FIXED_TS]
        if consensus_path:
            argv += ["--consensus", consensus_path]
        code = goat_verifier.main(argv)
        with open(os.path.join(out, "verifier_result_%s.json" % DATE)) as fh:
            return code, json.load(fh), out

    def _fire_board(self):
        fire_ev, fire_v, consensus = fire_fixture()
        clean_ev, clean_v = clean_fixture()
        enrichment = {}
        enrichment.update(make_enrichment(fire_ev["eventId"]))
        enrichment.update(make_enrichment(clean_ev["eventId"]))
        return ([fire_ev, clean_ev], [fire_v, clean_v], enrichment,
                [{"name": "40 best",
                  "legs": [fire_v["eventId"], clean_v["eventId"]]}],
                consensus)

    def test_gate_missing_consensus_file_reports_status(self):
        events, verdicts, enrichment, slips, _c = self._fire_board()
        self._write_board(events, verdicts, enrichment, slips)
        code, result, _out = self._run_gate(
            consensus_path=os.path.join(self.dir, "no_such_consensus.json"))
        self.assertEqual(code, 0)
        self.assertEqual(result["s6"]["status"], "missing_file")
        self.assertEqual(result["s6"]["swaps"], 0)
        self.assertEqual(result["s6"]["legs_evaluated"], 0)

    def test_gate_stale_consensus_reports_status(self):
        events, verdicts, enrichment, slips, consensus = self._fire_board()
        # Yesterday's consensus file reused for today's run: the
        # freshness check refuses it, S6 stays disabled, the board
        # still verifies.
        consensus = copy.deepcopy(consensus)
        consensus["date"] = "2026-12-01"
        cpath, _pp = self._write_board(events, verdicts, enrichment, slips,
                                       consensus=consensus)
        code, result, _out = self._run_gate(consensus_path=cpath)
        self.assertEqual(code, 0)
        self.assertEqual(result["s6"]["status"], "consensus_stale")
        self.assertEqual(result["s6"]["swaps"], 0)
        self.assertEqual(result["s6"]["legs_evaluated"], 0)

    def test_gate_shadow_mode_logs_shadow_and_keeps_disagreement(self):
        events, verdicts, enrichment, slips, consensus = self._fire_board()
        params = copy.deepcopy(PARAMS)
        params["s6"] = dict(params["s6"], mode="shadow")
        cpath, ppath = self._write_board(events, verdicts, enrichment, slips,
                                         consensus=consensus, params=params)
        code, result, _out = self._run_gate(consensus_path=cpath,
                                            params_path=ppath)
        self.assertEqual(code, 0)
        s6 = result["s6"]
        self.assertEqual(s6["status"], "loaded")
        self.assertEqual(s6["mode"], "shadow")
        self.assertEqual(s6["swaps"], 0)
        self.assertEqual(s6["shadow_evaluations"], 1)
        swap_path = result.get("swap_log")
        with open(swap_path) as fh:
            records = json.load(fh)["records"]
        shadow = [r for r in records if r.get("label") == "S6_SHADOW"]
        self.assertEqual(len(shadow), 1)
        # RT-8: the shadow record keeps the underlying P2 disagreement.
        # NE21: D7 is frozen at FIXED_TS (04:00 WAT, pre-kickoff), so the
        # fire leg disagrees on D10 only — a post-noon wall clock would
        # add D7 here and this pin would drift.
        self.assertEqual(shadow[0]["disagree_checks"], ["D10"])
        self.assertIn("D10", shadow[0]["reason"])

    def test_gate_withheld_carries_minimal_s6_block(self):
        # M9 shape: zero verdicts -> WITHHELD, exit 2. The s6 block
        # is present with its effective config and zero counts, so
        # consumers can rely on its shape on every verdict file.
        fire_ev, _fire_v, _c = fire_fixture()
        enrichment = make_enrichment(fire_ev["eventId"])
        # Mechanism test: the withheld block must carry the effective
        # (live-mode) config — pass an explicit live-mode params file
        # (NE3: the staged file is live; the copy here keeps the test
        # independent of the file's mode).
        _cpath, ppath = self._write_board(
            [fire_ev], [], enrichment,
            [{"name": "40 best", "legs": [fire_ev["eventId"]]}],
            params=copy.deepcopy(PARAMS))
        code, result, _out = self._run_gate(params_path=ppath)
        self.assertEqual(code, 2)
        self.assertEqual(result["verdict"], "WITHHELD")
        s6 = result["s6"]
        self.assertEqual(s6["status"], "withheld")
        self.assertEqual(s6["s6_version"], "p8-kaunitz 1.0.0")
        self.assertEqual(s6["mode"], "live")
        self.assertAlmostEqual(s6["threshold"], 0.10)
        # NE31: the withheld s6 block carries no min_odds (floor gone).
        self.assertNotIn("min_odds", s6)
        self.assertEqual(s6["swaps"], 0)
        self.assertEqual(s6["legs_evaluated"], 0)
        self.assertEqual(s6["s6_errors"], 0)


if __name__ == "__main__":
    unittest.main()
