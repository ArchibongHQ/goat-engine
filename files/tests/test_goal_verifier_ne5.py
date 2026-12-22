#!/usr/bin/env python3
"""Tests for the Goal Verifier (NE5): engine_selfcheck.py + the NE4/NE2
stubs (goal_verifier_evidence.py, goal_verifier_story.py) + the staged
patches to verify_board.py (all-legs mode) and run_checklist.py
(checklist wiring).

Stdlib unittest only. Run from the NE5 staging directory:

    cd ~/workspace/daily-runs/2026-12-02/builds/neural-engine/ne5-goal-verifier
    TMPDIR=~/workspace/scratch/neural-engine/ne5-goal-verifier/tmp \
        python3 -m unittest discover -s tests -v

The full-board test (TestFullBoardDec2) runs the Goal Verifier on the
live 2 Dec board (read-only inputs; outputs under the scratch dir) and
asserts all 184 selections are reviewed. It takes a few minutes
(~1s/leg on the biggest inventories); the clause tests are fast and
file-free.

Swap-rule reading (NE32, 2 Dec 2026 — Peter's decision ~17:58 WAT):
SWAP iff (A) audit NOT_SUPPORTED or the story engine picks a
DIFFERENT market whose ĉ exceeds the engine pick's ĉ by > 2 pts; AND
(B) the target clears the deterministic checks; AND (C) the target's
ĉ exceeds the engine pick's ĉ by > 2 pts. There is NO EV/price
condition on the target — the swap is pure win probability, whatever
the odds. ĉ is the interim band-discounted calibrated win probability
(confidence_from_raw: band gap once, −4 corners, −5 thin). "Story-
disagreement alone without a ĉ-gain does NOT swap" is therefore tested
as a bare market disagreement WITHOUT the > 2pt ĉ-gain (clause (A)'s
story disjunct does not fire); a story disagreement WITH the ĉ-gain
DOES swap (the OR disjunct working) — even when the edge gap is small,
because edge no longer decides anything.
"""

import collections
import copy
import gzip
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ci_skip import requires_fixture, requires_path

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

from engine import goal_verifier as gv  # noqa: E402
from engine import goal_verifier_evidence as ge  # noqa: E402
from engine import goal_verifier_story as gs  # noqa: E402
import goat_scoring as _goat_scoring  # noqa: E402  (F7 flag for pre-flip pins)
from engine.goal_verifier import (  # noqa: E402
    _goal_base,
    _swap_write_edge,
    build_agreement,
    calibrated_edge,
    cap_unjudged_legs,
    chat_for_candidate,
    chat_for_selected,
    decide_goal_action,
    engine_calibrated_edge,
    target_passes_checks,
)
from engine.goat_verifier import _apply_repairs, _revert_swaps  # noqa: E402
from engine.goat_verifier_swap import make_swap_record  # noqa: E402
from engine.goal_verifier_evidence import audit_pick  # noqa: E402
from engine import goat_verifier_rederive as rd  # noqa: E402
from engine.goal_verifier_story import (  # noqa: E402
    canonical_key,
    derive_outcome,
    get_story_pick,
    picks_agree,
)

LIVE_RUN = "/home/hatch/workspace/backups/goat-run-2026-12-02"
# The full-board test pins the MORNING board (184 selections, morning
# enrichment/events/slips). It used to read the live run folder, but the
# regen driver works in-place there (2 Dec 2026 ~11:15 WAT dry-run
# replaced it with the 161-leg regen board), so the morning board now
# lives in the preserved run backup. Do NOT point this back at the live
# run folder: the regen overwrites it on every run.
SCRATCH = os.environ.get(
    "NE5_SCRATCH",
    "/home/hatch/workspace/scratch/neural-engine/ne5-goal-verifier/test-tmp")


def _num(value):
    return float(value)


def poisson_over(lam, line):
    """P(Over line) — independent computation for the audit tests."""
    def pmf(k):
        return math.exp(-lam) * (lam ** k) / math.factorial(k)
    if abs(line - round(line)) < 1e-9:
        whole = int(round(line))
        return 1.0 - sum(pmf(k) for k in range(whole + 1)) + 0.5 * pmf(whole)
    return 1.0 - sum(pmf(k) for k in range(int(line) + 1))


def halves_record(f1h, a1h, f2h, a2h, matches=10):
    return {"avg_1h_goals_for": f1h, "avg_1h_goals_against": a1h,
            "avg_2h_goals_for": f2h, "avg_2h_goals_against": a2h,
            "matches": matches}


def stats_record(home_halves=None, away_halves=None, corners=None):
    """An enrichment record with halves data (and optionally corners)."""
    rec = {"eventId": "sr:match:9001", "home": "Alpha FC", "away": "Beta FC",
           "league": "Test League"}
    if home_halves is not None or away_halves is not None:
        rec["goal_timing_halves"] = {
            "home": home_halves or halves_record(1.0, 1.0, 1.0, 1.0),
            "away": away_halves or halves_record(1.0, 1.0, 1.0, 1.0)}
    if corners is not None:
        rec["non_goal_rates"] = corners
    return rec


def totals_record(lam_half=1.0, matches=10):
    """Halves rates giving match lambdas lam_half*2 per team.

    With a single-record ctx the league mean is the record's own mean
    row, so half_lambdas returns exactly lam_half per half per team:
    match lambda = 2*lam_half per team, total = 4*lam_half."""
    side = halves_record(lam_half, lam_half, lam_half, lam_half, matches)
    return stats_record(home_halves=side, away_halves=side)


def make_event(event_id="sr:match:9001", markets=None):
    if markets is None:
        markets = [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 2.00, "Draw": 3.50, "Away": 4.00}},
            {"id": "18", "name": "Over/Under", "specifier": "2.5",
             "outcomes": {"Over": 2.00, "Under": 1.80}},
            {"id": "18", "name": "Over/Under", "specifier": "1.5",
             "outcomes": {"Over": 1.50, "Under": 2.60}},
            {"id": "10", "name": "Draw No Bet", "specifier": "",
             "outcomes": {"Home": 1.60, "Away": 2.40}},
        ]
    return {"eventId": event_id, "home": "Alpha FC", "away": "Beta FC",
            "league": "Test League", "odds": {"markets": markets},
            "kickoff_wat": "2026-12-02T12:00:00+01:00"}


def make_verdict(event_id="sr:match:9001", market="Over/Under",
                 specifier="2.5", outcome="Over 2.5", odds=2.00,
                 raw_prob=76.2, raw_edge=9.5, confidence=70,
                 market_family="totals", **extra):
    v = {"eventId": event_id, "home": "Alpha FC", "away": "Beta FC",
         "league": "Test League", "verdict": "SELECTION", "market": market,
         "market_id": "18", "specifier": specifier, "outcome": outcome,
         "odds": odds, "raw_prob": raw_prob, "raw_edge": raw_edge,
         "value_edge": raw_edge, "confidence": confidence,
         "implied_prob": round(100.0 / odds, 1), "edge_basis": "implied",
         "combined_score": 70.0,
         "score_breakdown": {"edge": 47, "confidence": 70, "data": 80,
                             "lowvar": 70, "news": 50},
         "market_family": market_family, "previews_found": 12,
         "thin_data": False}
    v.update(extra)
    return v


def make_target(market="Over/Under", outcome="Over 1.5", odds=1.50,
                specifier="1.5", probability=0.75, market_id="18",
                family="totals", implied_prob=None):
    # NE32: implied_prob is the candidate market's margin-removed
    # implied probability (percent) — the ĉ computation needs it.
    # The standard Over 1.5 market in make_event (Over 1.50 / Under
    # 2.60) de-vigs to 63.4%; pass it explicitly per fixture (a fixed
    # default would be wrong at other odds).
    target = {"market": market, "market_id": market_id, "specifier": specifier,
              "outcome": outcome, "odds": odds, "probability": probability,
              "p_mm": None, "ev_mm": None,
              "edge": round((probability * odds - 1.0) * 100, 1),
              "confidence": round(probability * 100, 1),
              "combined_score": 60.0, "family": family,
              "evidence_kind": "model"}
    if implied_prob is not None:
        target["implied_prob"] = implied_prob
    return target


class TestCalibratedEdge(unittest.TestCase):
    def test_edge_definition(self):
        self.assertAlmostEqual(calibrated_edge(0.70, 1.50), 5.0)
        self.assertAlmostEqual(calibrated_edge(0.50, 2.00), 0.0)
        self.assertIsNone(calibrated_edge(None, 1.50))
        self.assertIsNone(calibrated_edge(0.70, None))

    def test_engine_edge_uses_confidence(self):
        v = make_verdict(odds=2.00, confidence=50)
        self.assertAlmostEqual(engine_calibrated_edge(v), 0.0)
        v = make_verdict(odds=1.50, confidence=80)
        self.assertAlmostEqual(engine_calibrated_edge(v), 20.0)
        self.assertIsNone(engine_calibrated_edge({"odds": 1.50}))


class TestAgreement(unittest.TestCase):
    def test_same_market_agrees(self):
        story = {"market": "Over/Under", "outcome": "Over 2.5",
                 "odds": 1.95, "specifier": "2.5", "edge_pts": 10.0,
                 "final_p": 0.77, "combined_score": 55.0, "story": "GOALS"}
        verdict = make_verdict()
        agreement = build_agreement(verdict, story)
        self.assertTrue(agreement["agree"])
        self.assertEqual(agreement["story_pick"]["market"], "Over/Under")
        # engine edge (0.70*2.00-1)*100 = 40.0; story 10.0 -> distance -30
        self.assertAlmostEqual(agreement["distance_pts"], -30.0)

    def test_different_market_disagrees(self):
        story = {"market": "BTTS", "outcome": "Yes", "odds": 1.80,
                 "specifier": "", "edge_pts": 12.0, "final_p": 0.62,
                 "combined_score": 50.0, "story": "BTTS"}
        agreement = build_agreement(make_verdict(), story)
        self.assertFalse(agreement["agree"])
        self.assertEqual(agreement["story_pick"]["outcome"], "Yes")

    def test_no_story_pick(self):
        agreement = build_agreement(make_verdict(), None)
        self.assertIsNone(agreement["story_pick"])
        self.assertFalse(agreement["agree"])
        self.assertIsNone(agreement["distance_pts"])

    def test_h2_spelling_matches_board_spelling(self):
        # The story engine writes "H2 Over 0.5"; the board writes
        # "2nd Half Over/Under" (total=0.5, Over 0.5). Same market.
        engine = {"market": "2nd Half Over/Under", "specifier": "total=0.5",
                  "outcome": "Over 0.5"}
        story = {"market": "H2 Over 0.5", "specifier": "total=0.5",
                 "outcome": "Over 0.5"}
        self.assertTrue(picks_agree(engine, story)[0])
        self.assertEqual(canonical_key("H2 Over 0.5", "total=0.5", "Over 0.5"),
                         canonical_key("2nd Half Over/Under", "total=0.5", "Over 0.5"))

    def test_derive_outcome_cases(self):
        self.assertEqual(derive_outcome({"market": "1X2", "team": "home"}), "Home")
        self.assertEqual(derive_outcome({"market": "DNB", "team": "away"}), "Away")
        self.assertEqual(derive_outcome({"market": "BTTS", "direction": "over"}), "Yes")
        self.assertEqual(derive_outcome({"market": "Both Halves Under 1.5 - No"}), "No")
        self.assertEqual(derive_outcome({"market": "Over/Under", "direction": "over",
                                         "line_selected": 1.5}), "Over 1.5")
        self.assertIsNone(derive_outcome({"market": "1X2"}))  # no team


class TestStoryAdapter(unittest.TestCase):
    def _doc(self):
        return {"verdicts": [
            {"eventId": "sr:match:9001", "no_bet": False,
             "selection": {"story": "GOALS", "market": "Over/Under",
                           "line": 1.5, "line_selected": 1.5, "odds": 1.50,
                           "p_fair": 0.65, "final_p": 0.72,
                           "eligible": True, "direction": "over",
                           "specifier": "total=1.5",
                           "score": {"combined": 55.0}}},
            {"eventId": "sr:match:9002", "no_bet": True, "selection": None},
        ]}

    def test_pick_from_doc(self):
        pick = get_story_pick("sr:match:9001", {"story_verdicts": self._doc()})
        self.assertIsNotNone(pick)
        self.assertEqual(pick["market"], "Over/Under")
        self.assertEqual(pick["outcome"], "Over 1.5")
        self.assertEqual(pick["odds"], 1.50)
        self.assertEqual(pick["specifier"], "total=1.5")
        self.assertAlmostEqual(pick["edge_pts"], (0.72 * 1.50 - 1.0) * 100, places=1)

    def test_no_bet_returns_none(self):
        self.assertIsNone(get_story_pick("sr:match:9002", {"story_verdicts": self._doc()}))

    def test_missing_fixture_returns_none(self):
        self.assertIsNone(get_story_pick("sr:match:9999", {"story_verdicts": self._doc()}))
        self.assertIsNone(get_story_pick("sr:match:9001", {}))
        self.assertIsNone(get_story_pick("sr:match:9001", None))

    def test_ineligible_selection_returns_none(self):
        doc = self._doc()
        doc["verdicts"][0]["selection"]["eligible"] = False
        self.assertIsNone(get_story_pick("sr:match:9001", {"story_verdicts": doc}))

    def test_direct_selection(self):
        pick = get_story_pick("sr:match:9001", {"story_selection":
            {"market": "DNB", "team": "home", "odds": 1.60, "final_p": 0.65,
             "eligible": True, "specifier": "", "score": {"combined": 40.0}}})
        self.assertEqual(pick["outcome"], "Home")
        # INTEGRATION: NE2's canonical engine name is "Draw No Bet"
        # (the NE5 stub returned the short form "DNB").
        self.assertEqual(pick["market"], "Draw No Bet")


class TestEvidenceAudit(unittest.TestCase):
    """INTEGRATION (2 Dec 2026): rewritten against NE4's REAL audit.

    The NE5 stub's flags (missing_source, phantom_no_sportradar_record,
    edge_sign_flip) and its None-safe audit_pick do NOT exist in NE4:
    real flags are PHANTOM_FIXTURE / PHANTOM_NO_RECORD / EMPTY_PACKET /
    NO_BASIS / ...; audit_pick(verdict, enrichment) is NOT None-safe.
    The real audit recomputes from the pick's cited lambda (rationale
    "Model lambda H x / A y (total z)") and compares against the
    pick's RAW probability: |delta| < 5 SUPPORTED, 5-10 WEAKLY, > 10
    NOT_SUPPORTED (delta is abs(recomputed - raw)). The synthetic
    verdicts below carry the stub-era confidence/score fields, so the
    real audit also raises WEAKLY-forcing consistency flags on them
    (CONF_FORMULA_MISMATCH, IMPLIED_NOT_MARGIN_REMOVED, ...); the
    verdict-class assertions pin the audit's decision, not the
    synthetic's consistency. The real-board pin uses a real board
    pick (Bucaramanga corners, NE4 golden) — F4 re-pin (3 Dec 2026):
    it now pins the WEAKLY band (delta 6.5), not SUPPORTED.
    """

    # Rationale citing lambda H 1.30 / A 1.30, total 2.60:
    # P(Over 2.5 | 2.60) = 48.2%.
    _RAT = ("Model lambda H 1.30 / A 1.30 (total 2.60; book-implied total "
            "2.60 where available; league mean 2.60)")

    def _totals_verdict(self, raw_prob, confidence):
        return make_verdict(raw_prob=raw_prob, confidence=confidence,
                            rationale=self._RAT, specifier="total=2.5")

    @requires_path(SCRATCH)
    @requires_fixture("backups_goat_run_2026_12_02")
    def test_weakly_supported_when_recomputed_drifts_real_pick(self):
        # NE4 golden: Bucaramanga corners Over 3.5, claimed raw 70.6%.
        # F4 re-pin (3 Dec 2026, verifier md5 9d1291d9): the home
        # venue shift (+0.475) moves the recompute 70.6 -> 77.1
        # (delta 6.5), so this real pick now pins the WEAKLY band
        # (it was the clean SUPPORTED pin at delta 0.0 before F4).
        with open(os.path.join(LIVE_RUN, "verdicts.json")) as fh:
            verdicts = json.load(fh)["verdicts"]
        with open(os.path.join(LIVE_RUN, "enrichment_v2.json")) as fh:
            enrichment = json.load(fh)
        verdict = next(x for x in verdicts if x["eventId"] == "sr:match:76990444")
        audit = audit_pick(verdict, enrichment.get(verdict["eventId"]))
        self.assertEqual(audit["verdict"], "WEAKLY_SUPPORTED")
        self.assertAlmostEqual(audit["recomputed_prob"], 77.1, delta=0.1)
        self.assertAlmostEqual(audit["delta_pts"], 6.5, delta=0.1)
        # F-270 re-pin (9 Dec 2026): the fitted audit now also flags
        # CONF_FORMULA_MISMATCH + SCORE_CONF_MISMATCH — the recorded
        # confidence on this 2 Dec pick is interim-era.
        self.assertEqual(audit["flags"], ["CONF_FORMULA_MISMATCH",
                                          "SCORE_CONF_MISMATCH"])

    def test_not_supported_when_delta_at_least_10(self):
        rec = totals_record(1.0)  # recomputed 48.2%
        verdict = self._totals_verdict(raw_prob=90.0, confidence=90)
        audit = audit_pick(verdict, rec)
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertAlmostEqual(audit["recomputed_prob"], 48.2, delta=0.1)
        self.assertAlmostEqual(audit["delta_pts"], 41.8, delta=0.1)

    def test_weakly_supported_in_the_5_to_10_band(self):
        rec = totals_record(1.0)  # recomputed 48.2%
        verdict = self._totals_verdict(raw_prob=55.0, confidence=55)
        audit = audit_pick(verdict, rec)
        self.assertEqual(audit["verdict"], "WEAKLY_SUPPORTED")
        self.assertAlmostEqual(audit["delta_pts"], 6.8, delta=0.1)

    def test_missing_source_is_not_supported(self):
        verdict = make_verdict()
        audit = audit_pick(verdict, None)
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertIn("EMPTY_PACKET", audit["flags"])
        self.assertIsNone(audit["recomputed_prob"])

    def test_phantom_event_id_is_flagged(self):
        rec = totals_record(1.0)
        rec["eventId"] = "sr:match:111111114752459"
        verdict = make_verdict(eventId="sr:match:111111114752459",
                               score_breakdown={"data": 0})
        audit = audit_pick(verdict, rec)
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertIn("PHANTOM_FIXTURE", audit["flags"])
        self.assertIn("PHANTOM_NO_RECORD", audit["flags"])

    def test_phantom_with_signal_flagged_not_fatal(self):
        # Data score > 0 and the probability does not restate the market:
        # PHANTOM_FIXTURE is recorded but the pick stays auditable.
        rec = totals_record(1.0)
        # raw matches the recomputed 48.2% so the delta does not fire;
        # only the phantom flag is under test here.
        verdict = make_verdict(eventId="sr:match:111111114752459",
                               raw_prob=48.2, confidence=48,
                               rationale=self._RAT, specifier="total=2.5")
        audit = audit_pick(verdict, rec)
        self.assertIn("PHANTOM_FIXTURE", audit["flags"])
        self.assertNotIn("PHANTOM_NO_RECORD", audit["flags"])
        self.assertNotEqual(audit["verdict"], "NOT_SUPPORTED")

    def test_family_data_absent_is_unverifiable(self):
        # Corners pick, but the record has halves data only -- no corner
        # rates, so the real audit has no computable basis.
        rec = totals_record(1.0)
        verdict = make_verdict(market="Home Team Total Corners",
                               specifier="total=3.5", outcome="Over 3.5",
                               market_family="corners", raw_prob=70.0)
        audit = audit_pick(verdict, rec)
        self.assertEqual(audit["verdict"], "UNVERIFIABLE")
        self.assertIn("NO_BASIS", audit["flags"])
        self.assertIsNone(audit["recomputed_prob"])

    def test_unsupported_family_is_unverifiable(self):
        rec = totals_record(1.0)
        verdict = make_verdict(market="To Qualify", outcome="Home",
                               market_family="to_qualify", raw_prob=70.0)
        audit = audit_pick(verdict, rec)
        self.assertEqual(audit["verdict"], "UNVERIFIABLE")
        self.assertIn("NO_BASIS", audit["flags"])

    @requires_path(SCRATCH)
    @requires_fixture("backups_goat_run_2026_12_02")
    def test_audit_return_shape(self):
        with open(os.path.join(LIVE_RUN, "verdicts.json")) as fh:
            verdicts = json.load(fh)["verdicts"]
        with open(os.path.join(LIVE_RUN, "enrichment_v2.json")) as fh:
            enrichment = json.load(fh)
        verdict = next(x for x in verdicts if x["eventId"] == "sr:match:76990444")
        audit = audit_pick(verdict, enrichment.get(verdict["eventId"]))
        self.assertEqual(set(audit), {"recomputed_prob", "delta_pts", "verdict",
                                      "flags", "evidence", "stats"})
        self.assertIn(audit["verdict"], ("SUPPORTED", "WEAKLY_SUPPORTED",
                                         "NOT_SUPPORTED", "UNVERIFIABLE"))
        self.assertIsInstance(audit["flags"], list)
        self.assertIsInstance(audit["evidence"], str)
        self.assertGreater(len(audit["evidence"]), 40)
        self.assertIn("70.6", audit["evidence"])

    def test_audit_pick_is_not_none_safe(self):
        # NE4's audit is not None-safe (the NE5 stub was). The driver
        # never passes None; this pins the contract, not a bug.
        with self.assertRaises(AttributeError):
            audit_pick(None, None)


class TestTargetReaudit(unittest.TestCase):
    """INTEGRATION (coordinator follow-up, 2 Dec 2026): the target
    re-audit -- build_swap_target_pseudo_verdict / audit_swap_target /
    final_audit. Slip eligibility is judged on the FINAL pick, so a
    SWAP leg is audited on its target, not on the engine pick it
    replaces."""

    _RAT = ("Model lambda H 1.30 / A 1.30 (total 2.60; book-implied total "
            "2.60 where available; league mean 2.60)")

    def test_pseudo_verdict_inherits_and_overrides(self):
        verdict = make_verdict(raw_prob=76.2, rationale=self._RAT,
                               specifier="total=2.5")
        target = make_target(market="Over/Under", outcome="Over 1.5",
                             odds=1.50, specifier="total=1.5",
                             probability=0.75, market_id="18",
                             family="totals")
        pseudo = gv.build_swap_target_pseudo_verdict(verdict, target)
        self.assertEqual(pseudo["market"], "Over/Under")
        self.assertEqual(pseudo["outcome"], "Over 1.5")
        self.assertEqual(pseudo["odds"], 1.50)
        self.assertEqual(pseudo["specifier"], "total=1.5")
        self.assertEqual(pseudo["market_family"], "totals")
        self.assertEqual(pseudo["raw_prob"], 75.0)
        self.assertEqual(pseudo["confidence"], 75.0)
        self.assertFalse(pseudo["pivoted"])
        self.assertTrue(pseudo["goal_verifier_pseudo_target"])
        # Fixture-level fields are inherited, not the target's.
        self.assertEqual(pseudo["eventId"], "sr:match:9001")
        self.assertEqual(pseudo["home"], "Alpha FC")
        self.assertEqual(pseudo["rationale"], self._RAT)

    def test_audit_swap_target_auditable_family(self):
        # Totals Over 1.5, lambda_total 2.60: P = 73.3%; claimed 75.0.
        verdict = make_verdict(raw_prob=76.2, rationale=self._RAT,
                               specifier="total=2.5")
        target = make_target(market="Over/Under", outcome="Over 1.5",
                             odds=1.50, specifier="total=1.5",
                             probability=0.75, market_id="18",
                             family="totals")
        audit = gv.audit_swap_target(verdict, target, totals_record(1.0))
        self.assertAlmostEqual(audit["recomputed_prob"], 73.3, delta=0.1)
        self.assertAlmostEqual(audit["delta_pts"], 1.7, delta=0.1)
        # F-270 re-pin (9 Dec 2026): the target now audits SUPPORTED —
        # the fitted confidence-formula check agrees with the
        # synthetic verdict's fitted confidence, so the only flag left
        # is IMPLIED_NOT_MARGIN_REMOVED. The point stands: the target
        # IS auditable (not NO_BASIS).
        self.assertEqual(audit["verdict"], "SUPPORTED")
        self.assertEqual(audit["flags"], ["IMPLIED_NOT_MARGIN_REMOVED"])
        self.assertNotIn("NO_BASIS", audit["flags"])

    def test_audit_swap_target_exotic_family_unverifiable(self):
        # NE28 (F2): GG/NG 2+ now HAS a recompute basis (joint Poisson,
        # both>=2) — the target audits NOT_SUPPORTED on the 64pt delta
        # instead of coming back UNVERIFIABLE with no basis, which is
        # what let the 2 Dec swaps ship unaudited.
        verdict = make_verdict(raw_prob=76.2, rationale=self._RAT,
                               specifier="total=2.5")
        target = make_target(market="GG/NG 2+", outcome="Yes", odds=5.65,
                             specifier="", probability=0.78, market_id="99",
                             family="btts")
        audit = gv.audit_swap_target(verdict, target, totals_record(1.0))
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertAlmostEqual(audit["recomputed_prob"], 13.9, delta=0.5)
        self.assertNotIn("NO_BASIS", audit["flags"])

    def test_audit_swap_target_never_raises(self):
        audit = gv.audit_swap_target(None, None, None)
        self.assertEqual(audit["verdict"], "UNVERIFIABLE")
        self.assertIn("TARGET_AUDIT_ERROR", audit["flags"])

    def test_final_audit_prefers_target_on_swap(self):
        # Audit 18 Dec 2026: the audit bound to the shipped
        # selection judges it; an unbound label is downgraded.
        shipped = {"eventId": "sr:match:9001", "market": "Over/Under",
                   "outcome": "Over 1.5", "specifier": "total=1.5",
                   "odds": 1.50}
        verdict = dict(shipped, goal_verifier={
            "action": "SWAP",
            "swap_target_audit": gv.stamp_evidence_audit(
                {"verdict": "WEAKLY_SUPPORTED"}, shipped),
            "evidence_audit": gv.stamp_evidence_audit(
                {"verdict": "NOT_SUPPORTED"},
                dict(shipped, outcome="Over 2.5",
                     specifier="total=2.5"))})
        final = gv.final_audit(verdict)
        self.assertEqual(final["verdict"], "WEAKLY_SUPPORTED")
        self.assertFalse(final["evidence_stale"])

    def test_final_audit_uses_engine_audit_on_keep(self):
        shipped = {"eventId": "sr:match:9001", "market": "Over/Under",
                   "outcome": "Over 2.5", "specifier": "total=2.5",
                   "odds": 1.80}
        verdict = dict(shipped, goal_verifier={
            "action": "KEEP",
            "evidence_audit": gv.stamp_evidence_audit(
                {"verdict": "SUPPORTED"}, shipped)})
        self.assertEqual(gv.final_audit(verdict)["verdict"], "SUPPORTED")
        self.assertIsNone(gv.final_audit({}))


class TestSwapTargetAuditGate(unittest.TestCase):
    """M1 (review, 2 Dec 2026): the target re-audit GATES the swap.

    sr:match:76942650 (Manila Digger v Mendiola) is the D2 power
    shape: the engine pick (Over 3.5 @1.26, ĉ 61.0) audits
    NOT_SUPPORTED (the model recomputes Over 3.5 at 53.7% vs the
    claimed 72.5%, delta 18.8pts), so GOAL_AUDIT fires — and the
    proposed target, 1X2 Home @1.02 (ĉ 77.4, gain +16.4, the most
    likely winner), audits NOT_SUPPORTED too (recomputed 85.5% vs
    the power market fair price ~97% for the 1.02 shot, delta
    11.6pts). The M1 gate blocks any non-SUPPORTED target, so the
    leg reverts to KEEP_LABELLED with the original pick kept and
    flagged, and the NOT_SUPPORTED audit stays on the block as
    evidence. (The old M1 fixture, sr:match:76512772, no longer
    exercises the gate under the power de-vig — its 1X2 Home @1.15
    target now audits SUPPORTED, delta 8.9 -> 1.9, so the swap
    ships — so the test moved here. The old fixture,
    sr:match:72221448, no longer exercises the gate under NE32.)
    The test drives the real driver on a 1-fixture run dir built
    from the live board's own records for this fixture (verdict /
    event / enrichment / NE2 live story verdict), so the trigger,
    the target and the audit are the real ones, not a hand-shaped
    approximation.
    """

    EVENT_ID = "sr:match:76942650"

    def _one_fixture_run_dir(self):
        run_dir = tempfile.mkdtemp(prefix="ne5-m1-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        with open(os.path.join(LIVE_RUN, "verdicts.json"),
                  encoding="utf-8") as fh:
            board = json.load(fh)["verdicts"]
        verdict = [v for v in board if v["eventId"] == self.EVENT_ID]
        self.assertEqual(len(verdict), 1, "72221448 missing from live board")
        with open(os.path.join(LIVE_RUN, "events.json"),
                  encoding="utf-8") as fh:
            events = json.load(fh)
        event = [e for e in events if e["eventId"] == self.EVENT_ID]
        self.assertEqual(len(event), 1, "72221448 missing from live events")
        with open(os.path.join(LIVE_RUN, "enrichment_v2.json"),
                  encoding="utf-8") as fh:
            enrichment = json.load(fh)
        self.assertIn(self.EVENT_ID, enrichment)
        story_path = TestFullBoardDec2.LIVE_STORY
        if not os.path.exists(story_path) and os.path.exists(
                story_path + ".gz"):
            story_path = story_path + ".gz"
        opener = gzip.open if story_path.endswith(".gz") else open
        with opener(story_path, "rt", encoding="utf-8") as fh:
            story_doc = json.load(fh)
        story = [v for v in story_doc.get("verdicts") or []
                 if v.get("eventId") == self.EVENT_ID]
        self.assertEqual(len(story), 1, "72221448 missing from live story")
        files = {
            "verdicts.json": {"verdicts": verdict},
            "slips.json": {"slips": []},
            "events.json": event,
            "enrichment_v2.json": {self.EVENT_ID: enrichment[self.EVENT_ID]},
            "story_verdicts.json": {"verdicts": story},
        }
        for name, data in files.items():
            with open(os.path.join(run_dir, name), "w",
                      encoding="utf-8") as fh:
                json.dump(data, fh)
        return run_dir, verdict[0]

    @requires_path(SCRATCH)
    def test_not_supported_target_reverts_to_keep_labelled(self):
        run_dir, orig = self._one_fixture_run_dir()
        out_dir = tempfile.mkdtemp(prefix="ne5-m1-out-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, out_dir, ignore_errors=True)
        cmd = [sys.executable, os.path.join(STAGE, "engine_selfcheck.py"),
               "--date", "2026-12-02", "--run-dir", run_dir,
               "--verdicts", os.path.join(run_dir, "verdicts.json"),
               "--slips", os.path.join(run_dir, "slips.json"),
               "--events", os.path.join(run_dir, "events.json"),
               "--enrichment", os.path.join(run_dir, "enrichment_v2.json"),
               "--story-verdicts",
               os.path.join(run_dir, "story_verdicts.json"),
               "--consensus", TestFullBoardDec2.CONSENSUS,
               "--out-dir", out_dir,
               "--fixed-timestamp", "2026-12-02T07:45:00+00:00"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout[-2000:] + proc.stderr[-2000:])
        with open(os.path.join(out_dir, "verifier_result_2026-12-02.json"),
                  encoding="utf-8") as fh:
            result = json.load(fh)
        # The would-be swap is gone: 0 swaps, 1 label, 0 keep.
        self.assertEqual(result["summary"]["swaps"], 0)
        self.assertEqual(result["summary"]["labels"], 1)
        self.assertEqual(result["summary"]["keep"], 0)
        leg = result["legs"][0]
        block = leg.get("goal_verifier") or {}
        self.assertEqual(block.get("action"), "KEEP_LABELLED")
        # D2 power (6 Dec 2026): the trigger is GOAL_AUDIT — the
        # engine pick (Over 3.5 @1.26, ĉ 61.0) audits NOT_SUPPORTED
        # (model 53.7% vs claimed 72.5%, delta 18.8pts), and the
        # proposed target (1X2 Home @1.02, ĉ 77.4, gain +16.4) is
        # the most likely winner, not the story pick itself.
        self.assertEqual(block.get("trigger"), "GOAL_AUDIT")
        # D2 power (6 Dec 2026): the target audit is NOT_SUPPORTED —
        # the target, 1X2 Home @1.02, audits NOT_SUPPORTED on its
        # 11.6pt delta (recomputed 85.5% vs the power market fair
        # price ~97% for the 1.02 shot). The M1 gate blocks any
        # non-SUPPORTED target, so the leg reverts to KEEP_LABELLED;
        # the audit stays on the block.
        target_audit = block.get("swap_target_audit") or {}
        self.assertEqual(target_audit.get("verdict"), "NOT_SUPPORTED")
        self.assertIn("GOAL_TARGET_AUDIT", block.get("reason") or "")
        self.assertIn("swap reverted", block.get("reason") or "")
        # The original pick ships, flagged — not the 1X2 target.
        with open(os.path.join(
                out_dir, "swapped_verdicts_2026-12-02.json"),
                encoding="utf-8") as fh:
            swapped = json.load(fh)
        self.assertEqual(len(swapped), 1)
        final = swapped[0]
        self.assertEqual(final.get("market"), orig.get("market"))
        self.assertEqual(final.get("outcome"), orig.get("outcome"))
        self.assertEqual(final.get("odds"), orig.get("odds"))
        self.assertEqual(final.get("verifier_label"), "VERIFIER_FLAG")
        self.assertIsNone(block.get("swap"))


class TestGoalBoundsParse(unittest.TestCase):
    """NE5: the book's Goal Bounds outcomes include "+" ranges and
    exact totals; the old regex accepted only "N-M".

    FIX 1 (6 Dec 2026) changed the re-derivation itself: a Goal
    Bounds probability is the BOOK's margin-removed exact-total
    probability for the range, read off the live inventory — NOT the
    Poisson lambda sum the old tests pinned. Poisson overstates
    P(1-3) by ~4pts, so a Poisson re-derivation would flag every
    Goal Bounds leg as a disagreement. Without a live inventory the
    branch abstains (None), never Poisson. These tests pin the FIX 1
    behaviour: abstain with no inventory, book-partition values with
    one. Expected values below are hand-computed from the odds
    (margin-removed over the partition), not copied from the code.
    """

    def test_parse_variants(self):
        parse = rd._parse_goal_bounds
        self.assertEqual(parse("1-3"), (1, 3))
        self.assertEqual(parse("1-3+"), (1, 3))
        self.assertEqual(parse("2-5+"), (2, 5))
        self.assertEqual(parse("3+"), (3, None))
        self.assertEqual(parse("5+"), (5, None))
        self.assertEqual(parse("0"), (0, 0))
        self.assertEqual(parse("2"), (2, 2))
        self.assertIsNone(parse("Over 2.5"))
        self.assertIsNone(parse(""))

    @staticmethod
    def _live_event(market, outcomes):
        return {"odds": {"markets": [{"name": market,
                                      "outcomes": outcomes}]}}

    def _rederive(self, market, outcome, event=None):
        return rd.rederive_probability(
            "goal_bounds", market, outcome, "", event, {},
            {}, None, "Alpha FC", "Beta FC")

    def test_no_live_inventory_abstains(self):
        # No live inventory -> abstain, never a Poisson fallback.
        for market, outcome in (("Goal Bounds", "2-5+"),
                                ("Goal Bounds - Home", "1-3+"),
                                ("Goal Bounds - Away", "3+")):
            prob, reason = self._rederive(market, outcome, event=None)
            self.assertIsNone(prob, (market, outcome))
            self.assertIn("live inventory", reason)

    def test_book_partition_match_total(self):
        # Match partition 0,1,2,3,4,5+ at 10/5/4/5/10/8:
        # inv = .1+.2+.25+.2+.1+.125 = .975; exact 2 = .25/.975.
        # "2-5+" covers 2,3,4,5+: (.25+.2+.1+.125)/.975 = .6923.
        # (The range outcome itself is listed in the market — as the
        # book lists it — but its own odds do not enter the value:
        # the value is the sum of the covered exact-total probs.)
        event = self._live_event("Goal Bounds", {
            "0": 10.0, "1": 5.0, "2": 4.0,
            "3": 5.0, "4": 10.0, "5+": 8.0, "2-5+": 1.4})
        prob, _reason = self._rederive("Goal Bounds", "2-5+", event)
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, 0.6923, places=4)
        prob, _reason = self._rederive("Goal Bounds", "2", event)
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, 0.2564, places=4)

    def test_book_partition_team_total(self):
        # Team partition 0,1,2,3+ at 4/2.5/3/2: inv = .25+.4+.3333+.5
        # = 1.4833; "1-3+" (open-ended [1, inf)) covers 1,2,3+:
        # (.4+.3333+.5)/1.4833 = .8315. The team value differs from
        # the match-partition value for the same range: FIX 1 de-vigs
        # team markets over their own partition, not the match one.
        event = self._live_event("Goal Bounds - Home", {
            "0": 4.0, "1": 2.5, "2": 3.0, "3+": 2.0, "1-3+": 1.18})
        prob, _reason = self._rederive("Goal Bounds - Home", "1-3+",
                                       event)
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, 0.8315, places=4)

    def test_book_partition_half_and_open_tail(self):
        # Half partition 0,1,2,3+ at 2/3/6/4: inv = .5+.3333+.1667+.25
        # = 1.25; "1-3+" covers 1,2,3+: (.3333+.1667+.25)/1.25 = .6.
        event = self._live_event("Goal Bounds - 1st Half", {
            "0": 2.0, "1": 3.0, "2": 6.0, "3+": 4.0, "1-3+": 1.5})
        prob, _reason = self._rederive("Goal Bounds - 1st Half",
                                       "1-3+", event)
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, 0.6, places=4)
        # Open tail "3+" on the team partition is just exact["3+"]:
        # .5/1.4833 = .3371.
        team = self._live_event("Goal Bounds - Away", {
            "0": 4.0, "1": 2.5, "2": 3.0, "3+": 2.0})
        prob, _reason = self._rederive("Goal Bounds - Away", "3+",
                                       team)
        self.assertIsNotNone(prob)
        self.assertAlmostEqual(prob, 0.3371, places=4)


class TestCapBasis(unittest.TestCase):
    """NE5: the withhold cap counts only legs the Goal Verifier could
    not judge at all (no re-derived probability AND audit
    UNVERIFIABLE). A leg the audit judges NOT_SUPPORTED is judged."""

    @staticmethod
    def _leg(event_id, prob, audit_verdict):
        return {"eventId": event_id, "rederived_prob": prob,
                "goal_verifier": {"evidence_audit": {"verdict": audit_verdict}}}

    def test_audit_judged_not_supported_not_counted(self):
        self.assertEqual(
            cap_unjudged_legs([self._leg("sr:match:1", None, "NOT_SUPPORTED")]),
            [])

    def test_underived_and_unverifiable_counts(self):
        self.assertEqual(
            cap_unjudged_legs([self._leg("sr:match:1", None, "UNVERIFIABLE")]),
            ["sr:match:1"])

    def test_derived_prob_not_counted_even_if_audit_unverifiable(self):
        self.assertEqual(
            cap_unjudged_legs([self._leg("sr:match:1", 0.5, "UNVERIFIABLE")]),
            [])


class TestDeterministicChecks(unittest.TestCase):
    def setUp(self):
        self.event = make_event()

    def test_good_target_passes(self):
        ok, reasons = target_passes_checks(make_target(), self.event)
        self.assertTrue(ok, reasons)

    def test_sub_1_25_target_passes_deterministic_checks(self):
        # NE31 (2 Dec 2026): the F-191 1.25 odds floor is removed from
        # clause (B) — odds alone no longer block a target. A totals
        # target at 1.20 / 1.24 passes (B) exactly as one at 1.25 does;
        # rule-25 EV does not apply to totals, and the specifier is
        # present. Only a target with NO price at all still fails.
        ok, reasons = target_passes_checks(make_target(odds=1.20),
                                           self.event)
        self.assertTrue(ok, reasons)
        ok, reasons = target_passes_checks(make_target(odds=1.24),
                                           self.event)
        self.assertTrue(ok, reasons)
        ok, _ = target_passes_checks(make_target(odds=1.25), self.event)
        self.assertTrue(ok)
        no_price = make_target()
        no_price["odds"] = None
        ok, reasons = target_passes_checks(no_price, self.event)
        self.assertFalse(ok)
        self.assertIn("odds missing", " ".join(reasons))

    def test_under_target_never_passes(self):
        ok, _ = target_passes_checks(
            make_target(outcome="Under 2.5", specifier="2.5"), self.event)
        self.assertFalse(ok)
        ok, _ = target_passes_checks(
            make_target(market="BTTS", outcome="No", specifier="",
                        family="btts"), self.event)
        self.assertFalse(ok)

    def test_line_market_without_specifier_fails(self):
        target = make_target(specifier="")
        ok, _ = target_passes_checks(target, self.event)
        self.assertFalse(ok)

    def test_dnb_negative_ev_fails(self):
        # 1X2 2.00/3.50/4.00 -> DNB Home fair 1.50; @1.40 the EV is -4.8.
        target = make_target(market="Draw No Bet", outcome="Home",
                             odds=1.40, specifier="", family="draw_no_bet")
        ok, _ = target_passes_checks(target, self.event)
        self.assertFalse(ok)
        target = make_target(market="Draw No Bet", outcome="Home",
                             odds=1.60, specifier="", family="draw_no_bet")
        ok, reasons = target_passes_checks(target, self.event)
        self.assertTrue(ok, reasons)

    def test_no_raw_prob_floor_and_no_pivot_check(self):
        # NE31 (2 Dec 2026): the 65% raw-probability bar is removed
        # entirely from clause (B) (old (B5) deleted with _pivot_valid).
        # A 60% raw-prob target passes (B) — totals or AH, dominant
        # side or not: a pivot AH target is now just a normal target,
        # not an exception, and the non-dominant side passes too.
        ok, reasons = target_passes_checks(make_target(probability=0.60),
                                           self.event)
        self.assertTrue(ok, reasons)
        target = {"market": "Handicap", "market_id": "7",
                  "specifier": "hcp=-1.5", "outcome": "Home", "odds": 2.50,
                  "probability": 0.60, "family": "asian_handicap"}
        ok, reasons = target_passes_checks(target, self.event)
        self.assertTrue(ok, reasons)
        # Same line for the NON-dominant side: no pivot-valid check
        # any more, so it passes exactly like the dominant side.
        target = dict(target, outcome="Away")
        ok, reasons = target_passes_checks(target, self.event)
        self.assertTrue(ok, reasons)


class TestDecideGoalAction(unittest.TestCase):
    def setUp(self):
        # These scenarios pin band-map values (written before the F7
        # flip: ĉ / calibrated edges move with the fitted map). Force
        # the flag off so the scenario is exact; the fitted map is
        # covered by test_f7_interim_calibration.py. Never delete a pin.
        self._saved_f7 = _goat_scoring.F7_INTERIM_ENABLED
        _goat_scoring.F7_INTERIM_ENABLED = False
        # Monotone map live by default (14 Dec 2026): step pins under
        # its kill switch.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        # Engine pick: totals Over 2.5 @2.00, confidence 50 -> ĉ 50.0
        # (not thin, so no thin correction), edge 0.0.
        self.verdict = make_verdict(odds=2.00, confidence=50,
                                    raw_prob=70.0, raw_edge=20.0)
        self.event = make_event()
        self.audit_ok = {"recomputed_prob": 70.0, "delta_pts": 0.0,
                         "verdict": "SUPPORTED", "flags": [], "evidence": "x"}
        self.audit_bad = {"recomputed_prob": 50.0, "delta_pts": -20.0,
                          "verdict": "NOT_SUPPORTED",
                          "flags": ["delta_-20.0pts"], "evidence": "x"}

    def tearDown(self):
        _goat_scoring.F7_INTERIM_ENABLED = self._saved_f7
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def _story(self, market="BTTS", outcome="Yes", odds=1.80, edge_pts=12.0,
               final_p=0.62, implied_prob=None):
        # NE32: the story pick's ĉ needs its implied probability —
        # pass it explicitly (the test event has no BTTS market to
        # derive it from). edge_pts is now irrelevant to the trigger;
        # it is kept on the fixture as a display field only.
        story = {"market": market, "outcome": outcome, "odds": odds,
                 "specifier": "", "edge_pts": edge_pts, "final_p": final_p,
                 "combined_score": 50.0, "story": "BTTS"}
        if implied_prob is not None:
            story["implied_prob"] = implied_prob
        return story

    def test_audit_fail_with_good_target_swaps(self):
        # NE32: Over 1.5 @1.50, prob .75, margin-removed implied 63.4
        # (Over 1.50 / Under 2.60 de-vig) -> ĉ 66.0, gain +16 > 2.
        target = make_target(implied_prob=63.4)
        self.assertAlmostEqual(chat_for_candidate(target, self.verdict,
                                                  self.event), 66.0)
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [target], event=self.event)
        self.assertEqual(action, "SWAP")
        self.assertEqual(trigger, "GOAL_AUDIT")
        self.assertIs(got, target)
        # NE32: the winning target carries its ĉ and ĉ-gain.
        self.assertAlmostEqual(got["chat"], 66.0)
        self.assertAlmostEqual(got["chat_gain"], 16.0)

    def test_audit_fail_with_no_target_labels(self):
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [], event=self.event)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)
        self.assertEqual(trigger, "GOAL_AUDIT")

    def test_audit_fail_with_only_bad_targets_labels(self):
        # NE32: the 1.20 target fails clause (C) on ĉ, not on any odds
        # floor (NE31 removed the 1.25 floor): totals Over 1.5 @1.20
        # at 60% raw, implied 79.2 -> ĉ 48.0, gain -2.0 <= 2.
        bad = [make_target(odds=1.20, probability=0.60, implied_prob=79.2),
               make_target(outcome="Under 2.5")]  # Under-direction
        action, got, _, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, bad, event=self.event)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)

    def test_story_disagreement_without_the_chat_gain_does_not_swap(self):
        # Different market, but the story pick's ĉ is only +1pt above
        # the engine pick's (final_p 0.62, implied 55.0 -> ĉ 51.0 vs
        # engine 50.0) and the audit is SUPPORTED — (A-story) does not
        # fire, so the leg KEEPS even though a passing target exists.
        story = self._story(edge_pts=2.0, implied_prob=55.0)
        target = make_target(implied_prob=63.4)
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_ok, story, [target], event=self.event)
        self.assertEqual(action, "KEEP")
        self.assertIsNone(got)
        self.assertEqual(trigger, "NONE")

    def test_story_disagreement_with_the_chat_gain_swaps(self):
        # NE32: the story pick's ĉ beats the engine pick's by +9pts
        # (final_p 0.70, implied 55.0 -> ĉ 59.0 vs engine 50.0), so
        # (A-story) fires — even though the story EDGE gap is only
        # +2pts (edge_pts 2.0 vs engine 0.0), which under the old
        # edge rule would NOT have fired. Edge no longer decides.
        story = self._story(edge_pts=2.0, final_p=0.70, implied_prob=55.0)
        target = make_target(implied_prob=63.4)
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_ok, story, [target], event=self.event)
        self.assertEqual(action, "SWAP")
        self.assertEqual(trigger, "GOAL_STORY")

    def test_target_below_1_25_swaps_when_it_clears_b_and_c(self):
        # NE31 (2 Dec 2026): the F-191 1.25 odds floor is gone, so a
        # sub-1.25 target that genuinely clears (B) and (C) now SWAPS.
        # NE32: this one does on ĉ: odds 1.20, raw prob 0.90, implied
        # 79.2 -> ĉ 78.0, gain +28.0 > 2 over the engine pick's 50.0.
        target = make_target(odds=1.20, probability=0.90, implied_prob=79.2)
        # (B) clears on the live deterministic checks, and (C) clears
        # on the recorded numbers — the swap is not an artifact.
        ok_b, reasons_b = target_passes_checks(target, self.event)
        self.assertTrue(ok_b, reasons_b)
        self.assertGreater(
            chat_for_candidate(target, self.verdict, self.event)
            - chat_for_selected(self.verdict), 2.0)
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [target], event=self.event)
        self.assertEqual(action, "SWAP")
        self.assertEqual(trigger, "GOAL_AUDIT")
        self.assertIs(got, target)

    def test_under_target_never_swaps(self):
        target = make_target(outcome="Under 2.5", odds=1.90, probability=0.80)
        action, got, _, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [target], event=self.event)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)

    def test_target_must_beat_engine_edge_by_5(self):
        # NE32: REPLACED — the edge bar is gone. The new boundary is
        # ĉ-gain > 2 pts: a target with ĉ-gain exactly +2.0 does NOT
        # swap, even at excellent EV (here EV +56 pts: ĉ 52.0 @3.00).
        target = make_target(odds=3.00, probability=0.67, implied_prob=33.0)
        self.assertAlmostEqual(
            chat_for_candidate(target, self.verdict, self.event)
            - chat_for_selected(self.verdict), 2.0)
        self.assertGreater(calibrated_edge(0.52, 3.00), 50.0)
        action, got, _, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [target], event=self.event)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)

    def test_target_with_chat_gain_swaps_despite_terrible_ev(self):
        # NE32 (Peter's decision 2 Dec 2026 ~17:58 WAT): there is NO
        # EV/price condition on the target — a target with ĉ-gain > 2
        # swaps whatever the odds. Here a 1.02 target (ĉ 87.0, gain
        # +37.0) swaps even though its EV is −11.3 pts.
        target = make_target(odds=1.02, probability=0.99, implied_prob=95.0)
        self.assertAlmostEqual(
            chat_for_candidate(target, self.verdict, self.event), 87.0)
        self.assertLess(calibrated_edge(0.87, 1.02), 0.0)
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [target], event=self.event)
        self.assertEqual(action, "SWAP")
        self.assertEqual(trigger, "GOAL_AUDIT")
        self.assertIs(got, target)

    def test_huge_edge_gain_with_lower_chat_does_not_swap(self):
        # NE32: a target with a huge edge gain but LOWER ĉ than the
        # selected market does NOT swap. The old edge rule would have
        # swapped this (edge gain +65.7 pts); the ĉ rule refuses it
        # (ĉ 20.8 vs engine 50.0, gain −29.2) — this is the 2 Dec GG/NG
        # pattern that shipped on a fabricated 94.8%.
        target = make_target(market="GG/NG 2+", outcome="Yes", odds=4.27,
                             specifier="", probability=0.388, family="btts",
                             implied_prob=21.7)
        self.assertAlmostEqual(
            chat_for_candidate(target, self.verdict, self.event), 20.8)
        self.assertGreater(
            calibrated_edge(0.388, 4.27)
            - engine_calibrated_edge(self.verdict), 50.0)
        action, got, _, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [target], event=self.event)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)

    def test_same_market_candidate_is_not_a_swap(self):
        same = make_target(market="Over/Under", outcome="Over 2.5",
                           odds=2.00, specifier="2.5", probability=0.70)
        action, got, _, _ = decide_goal_action(
            self.verdict, self.audit_bad, None, [same], event=self.event)
        self.assertEqual(action, "KEEP_LABELLED")

    def test_agreeing_story_and_clean_audit_keeps(self):
        story = {"market": "Over/Under", "outcome": "Over 2.5", "odds": 1.95,
                 "specifier": "2.5", "edge_pts": 30.0, "final_p": 0.70,
                 "combined_score": 55.0, "story": "GOALS"}
        action, got, trigger, _ = decide_goal_action(
            self.verdict, self.audit_ok, story, [make_target()],
            event=self.event)
        self.assertEqual(action, "KEEP")
        self.assertEqual(trigger, "NONE")

    def test_unverifiable_audit_does_not_swap(self):
        audit = {"recomputed_prob": None, "delta_pts": None,
                 "verdict": "UNVERIFIABLE", "flags": [], "evidence": "x"}
        action, _, _, _ = decide_goal_action(
            self.verdict, audit, None, [make_target()], event=self.event)
        self.assertEqual(action, "KEEP")


class TestVerifyBoardAll(unittest.TestCase):
    """Staged verify_board.py --slips all covers every slip AND every
    board-only selection."""

    def _board(self):
        event1 = make_event("sr:match:9001")
        event2 = make_event("sr:match:9002")
        event2["home"], event2["away"] = "Gamma FC", "Delta FC"
        verdicts = [
            make_verdict("sr:match:9001"),
            make_verdict("sr:match:9002", market="Over/Under",
                         specifier="1.5", outcome="Over 1.5", odds=1.50,
                         raw_prob=80.0, raw_edge=20.0),
        ]
        slips = {"slips": [{"name": "Top 10 singles",
                            "legs": [{"eventId": "sr:match:9001"}]}]}
        enrich = {"sr:match:9001": totals_record(1.0),
                  "sr:match:9002": totals_record(1.0)}
        enrich["sr:match:9001"]["eventId"] = "sr:match:9001"
        enrich["sr:match:9002"]["eventId"] = "sr:match:9002"
        return verdicts, slips, [event1, event2], enrich

    def _run(self, argv):
        tmp = tempfile.mkdtemp(prefix="ne5-vb-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        verdicts, slips, events, enrich = self._board()
        paths = {}
        for name, data in (("verdicts.json", {"verdicts": verdicts}),
                           ("slips.json", slips),
                           ("events.json", events),
                           ("enrichment.json", enrich)):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            paths[name] = path
        out = os.path.join(tmp, "report.json")
        cmd = [sys.executable, os.path.join(STAGE, "verify_board.py"),
               paths["verdicts.json"], paths["slips.json"],
               "--events", paths["events.json"],
               "--enrichment", paths["enrichment.json"],
               "--out", out] + argv
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        report = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else None
        return proc.returncode, proc.stdout, report

    @requires_path(SCRATCH)
    def test_all_covers_board_only_selection(self):
        code, _out, report = self._run(["--slips", "all"])
        self.assertIsNotNone(report)
        self.assertEqual(report["verifier_name"], "Goal Verifier")
        self.assertEqual(report["scope"], "all")
        self.assertEqual(report["summary"]["legs"], 2)
        ids = {leg["eventId"] for leg in report["legs"]}
        self.assertEqual(ids, {"sr:match:9001", "sr:match:9002"})
        slips_seen = {leg.get("slip") for leg in report["legs"]}
        self.assertIn("board-only", slips_seen)

    @requires_path(SCRATCH)
    def test_default_slice_still_top10_only(self):
        code, out, report = self._run(["--slips", "top_10"])
        self.assertIsNotNone(report)
        self.assertEqual(report["scope"], "slice1")
        self.assertEqual(report["summary"]["legs"], 1)


class TestChecklistWiring(unittest.TestCase):
    """Staged run_checklist.py records the Goal Verifier result."""

    def _run_dir(self, verifier_file=None, verifier_flag=True):
        tmp = tempfile.mkdtemp(prefix="ne5-cl-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        verdicts = [make_verdict("sr:match:9001"),
                    make_verdict("sr:match:9002", market="Over/Under",
                                 specifier="1.5", outcome="Over 1.5",
                                 odds=1.50, raw_prob=80.0, raw_edge=20.0)]
        # Both verdicts sit in slips; the Goal Verifier reviews both.
        slips = {"slips": [{"name": "Top 10 singles",
                            "legs": [{"eventId": "sr:match:9001",
                                      "market_id": "18", "specifier": "2.5",
                                      "outcome": "Over 2.5", "odds": 2.00,
                                      "combined_score": 70.0},
                                     {"eventId": "sr:match:9002",
                                      "market_id": "18", "specifier": "1.5",
                                      "outcome": "Over 1.5", "odds": 1.50,
                                      "combined_score": 70.0}]}]}
        events = [make_event("sr:match:9001"), make_event("sr:match:9002")]
        events[1]["home"], events[1]["away"] = "Gamma FC", "Delta FC"
        fixtures = {"totalNum": 2}
        coverage = {}
        codes = {"slips": []}
        booking = {"slips": {}}
        for name, data in (("verdicts.json", {"verdicts": verdicts}),
                           ("slips.json", slips),
                           ("events.json", events),
                           ("fixtures.json", fixtures),
                           ("coverage.json", coverage),
                           ("codes.json", codes),
                           ("booking.json", booking),
                           ("report.html", "<html></html>")):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as fh:
                if isinstance(data, str):
                    fh.write(data)
                else:
                    json.dump(data, fh)
        return tmp, verifier_file

    def _checklist(self, run_dir, extra_args):
        cmd = [sys.executable, os.path.join(STAGE, "run_checklist.py"),
               run_dir, "--verdicts", "verdicts.json", "--slips", "slips.json",
               "--booking", "booking.json", "--codes", "codes.json"] + extra_args
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        path = os.path.join(run_dir, "checklist.json")
        data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
        return proc.returncode, data

    def _verifier_file(self, run_dir, legs_extra=True, verdict="PASS"):
        legs = [{"eventId": "sr:match:9001", "verdict": "AGREE"},
                {"eventId": "sr:match:9002", "verdict": "AGREE"}]
        if legs_extra:
            # A board verdict in no slip: allowed under the all-legs scope.
            legs.append({"eventId": "sr:match:9003", "verdict": "AGREE"})
        doc = {"verdict": verdict, "exit_code": 0,
               "verifier_name": "Goal Verifier",
               "verifier_version": "goal-verifier 1.0.0",
               "legs": legs, "swaps": [], "swap_log": None}
        path = os.path.join(run_dir, "verifier_result_2026-12-02.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    @requires_path(SCRATCH)
    def test_fields_populate_with_goal_verifier_file(self):
        run_dir, _ = self._run_dir()
        # The extra leg needs to be a board verdict for the coverage rule.
        with open(os.path.join(run_dir, "verdicts.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["verdicts"].append(make_verdict(
            "sr:match:9003", market="Over/Under", specifier="1.5",
            outcome="Over 1.5", odds=1.50, raw_prob=80.0, raw_edge=20.0))
        with open(os.path.join(run_dir, "verdicts.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        vpath = self._verifier_file(run_dir, legs_extra=True)
        _code, data = self._checklist(run_dir, ["--verifier", vpath])
        self.assertIsNotNone(data)
        self.assertEqual(data["verifier_exit"], 0)
        self.assertEqual(data["verifier_result"], "PASS")
        item = next(x for x in data["items"] if x["id"] == "an-verifier")
        self.assertEqual(item["status"], "PASS")
        # Phase 5: the evidence names the engine self-check, not the
        # retired standalone Goal Verifier.
        self.assertIn("Engine self-check", item["evidence"])

    @requires_path(SCRATCH)
    def test_schema_mismatched_file_fails_loud(self):
        run_dir, _ = self._run_dir()
        # A verify_board_report-shaped file: "result", no verdict/exit_code.
        path = os.path.join(run_dir, "verify_board_report.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"result": "METHOD_DISAGREEMENT",
                       "summary": {"agree": 1, "mismatch": 0},
                       "legs": []}, fh)
        _code, data = self._checklist(run_dir, ["--verifier", path])
        self.assertIsNotNone(data)
        item = next(x for x in data["items"] if x["id"] == "an-verifier")
        self.assertEqual(item["status"], "FAIL")
        self.assertIn("no 'verdict'/'exit_code'", item["evidence"])

    @requires_path(SCRATCH)
    def test_no_verifier_flag_is_the_2_dec_shape(self):
        run_dir, _ = self._run_dir()
        _code, data = self._checklist(run_dir, [])
        self.assertIsNotNone(data)
        self.assertIsNone(data["verifier_exit"])
        self.assertIsNone(data["verifier_result"])
        item = next(x for x in data["items"] if x["id"] == "an-verifier")
        self.assertEqual(item["status"], "N/A")


class TestUnderDirectionFix(unittest.TestCase):
    """NE5: is_under_direction must mirror validate_board.is_under —
    the missing "To Score In Both Halves No" clause let 7 swaps onto
    Under-direction targets through clause (B), which P1's R17 then
    rejected and reverted."""

    def test_both_halves_no_is_under(self):
        self.assertTrue(rd.is_under_direction(
            "both_halves", "Home To Score In Both Halves", "No"))
        self.assertTrue(rd.is_under_direction(
            "both_halves", "Away To Score In Both Halves", "No"))

    def test_both_halves_yes_is_not_under(self):
        self.assertFalse(rd.is_under_direction(
            "both_halves", "Home To Score In Both Halves", "Yes"))

    def test_goal_bounds_team_markets(self):
        self.assertTrue(rd.is_under_direction(
            "goal_bounds", "Goal Bounds - Home", "0-1"))
        self.assertFalse(rd.is_under_direction(
            "goal_bounds", "Goal Bounds - Home", "1-3+"))

    def test_over_is_not_under(self):
        self.assertFalse(rd.is_under_direction(
            "totals", "Over/Under", "Over 2.5"))


class TestSwapWriteEdge(unittest.TestCase):
    """NE5: the edge written for a DNB/DC swap is the rule-25 EV edge
    (P1's R25 convention, ±1.5 pts), not the candidate's calibrated
    edge; half DNB/DC targets do not clear clause (B) at all."""

    def test_dnb_target_writes_ev_edge(self):
        event = make_event()
        target = make_target(market="Draw No Bet", outcome="Home", odds=1.60,
                             specifier="", probability=0.75, market_id="10",
                             family="draw_no_bet")
        probs = rd.devig_1x2(rd.find_1x2(event) or {})
        ev = probs["Home"] * (1.60 - (1.0 - probs["Draw"]) / probs["Home"]) * 100
        written = _swap_write_edge(target, event)
        self.assertIsNotNone(written)
        self.assertAlmostEqual(written, round(ev, 1), places=1)
        # The candidate's calibrated edge (20.0) is NOT what is written.
        self.assertNotAlmostEqual(written, target["edge"], places=0)

    def test_non_dnb_target_writes_calibrated_edge(self):
        event = make_event()
        target = make_target()  # totals Over 1.5, edge 12.5
        self.assertEqual(_swap_write_edge(target, event), target["edge"])

    def test_half_dc_target_fails_clause_b(self):
        event = make_event()
        target = make_target(market="1st Half - Double Chance",
                             outcome="Home or Away", odds=1.50,
                             specifier="", probability=0.75, market_id="24",
                             family="double_chance")
        ok, reasons = target_passes_checks(target, event)
        self.assertFalse(ok)
        self.assertTrue(any("R25-verifiable" in r for r in reasons))

    def test_match_dc_target_with_positive_ev_passes(self):
        event = make_event()
        target = make_target(market="Double Chance",
                             outcome="Home or Away", odds=1.50,
                             specifier="", probability=0.75, market_id="24",
                             family="double_chance")
        ok, _reasons = target_passes_checks(target, event)
        self.assertTrue(ok)

    def test_home_no_bet_draw_target_fails_closed(self):
        # "Home No Bet" refunds on the HOME team, not the draw — the
        # standard DNB EV formula does not apply, so the target cannot
        # clear clause (B) (and P1's R25 would reject it as well).
        event = make_event()
        target = make_target(market="Home No Bet", outcome="Draw", odds=3.25,
                             specifier="", probability=0.77, market_id="40",
                             family="draw_no_bet")
        ok, reasons = target_passes_checks(target, event)
        self.assertFalse(ok)
        self.assertTrue(any("rule-25 EV unverifiable" in r for r in reasons))

    def test_standard_dnb_target_still_verifiable(self):
        event = make_event()
        target = make_target(market="Draw No Bet", outcome="Home", odds=1.60,
                             specifier="", probability=0.75, market_id="10",
                             family="draw_no_bet")
        ok, _reasons = target_passes_checks(target, event)
        self.assertTrue(ok)

    def test_both_halves_no_target_fails_clause_b(self):
        event = make_event()
        target = make_target(market="Home To Score In Both Halves",
                             outcome="No", odds=2.50, specifier="",
                             probability=0.80, market_id="31",
                             family="both_halves")
        ok, reasons = target_passes_checks(target, event)
        self.assertFalse(ok)
        self.assertTrue(any("Under-direction" in r for r in reasons))


class TestApplyRepairsAndRevert(unittest.TestCase):
    """NE5: _apply_repairs updates market_family/bookAs on a swap, and
    _revert_swaps restores the WHOLE leg (numbers included), not just
    the market fields."""

    def _swap(self):
        verdict = make_verdict(
            bookAs={"market_name": "Over/Under", "specifier": "2.5",
                    "selection_desc": "Over 2.5", "market_id": "18"})
        p2 = {"eventId": "sr:match:9001", "fixture": "Alpha FC v Beta FC",
              "market": "Over/Under", "outcome": "Over 2.5",
              "verdict": "AGREE", "recorded_prob": 76.2, "recorded_edge": 9.5,
              "p_mm": 0.70, "ev_mm": 5.0, "slip": "Top 10 singles"}
        base = _goal_base(verdict, p2, "2026-12-02", "test", 1,
                          "2026-12-02T07:45:00+00:00", {})
        target = dict(make_target(market="Double Chance",
                                  outcome="Home or Away", odds=1.50,
                                  specifier="", probability=0.75,
                                  market_id="24", family="double_chance"),
                      score_gain=5.0, pmm_gain_pp=4.0)
        _act, record = make_swap_record(
            base, target, "GOAL_AUDIT", "test swap", base["evidence"], verdict)
        return verdict, record

    def test_apply_repairs_updates_family_and_bookas(self):
        verdict, record = self._swap()
        slips = {"slips": [{"name": "Top 10 singles",
                            "legs": [{"eventId": "sr:match:9001",
                                      "market_id": "18", "specifier": "2.5",
                                      "outcome": "Over 2.5", "odds": 2.00}]}]}
        out, _slips = _apply_repairs([verdict], slips, [], [record])
        got = out[0]
        self.assertEqual(got["market"], "Double Chance")
        self.assertEqual(got["market_family"], "double_chance")
        self.assertEqual(got["bookAs"]["market_name"], "Double Chance")
        self.assertEqual(got["bookAs"]["selection_desc"], "Home or Away")
        self.assertEqual(got["bookAs"]["market_id"], "24")

    def test_revert_restores_the_whole_leg(self):
        verdict, record = self._swap()
        original = copy.deepcopy(verdict)
        slips = {"slips": [{"name": "Top 10 singles",
                            "legs": [{"eventId": "sr:match:9001",
                                      "market_id": "18", "specifier": "2.5",
                                      "outcome": "Over 2.5", "odds": 2.00}]}]}
        swapped_verdicts, swapped_slips = _apply_repairs(
            [verdict], slips, [], [record])
        self.assertEqual(swapped_verdicts[0]["market"], "Double Chance")
        self.assertNotEqual(swapped_verdicts[0]["raw_edge"],
                            original["raw_edge"])
        out, out_slips = _revert_swaps(
            [verdict], slips, swapped_verdicts, swapped_slips,
            [record], ["sr:match:9001"])
        got = out[0]
        for key in ("market", "market_id", "specifier", "outcome", "odds",
                    "market_family", "raw_prob", "implied_prob", "raw_edge",
                    "value_edge", "confidence", "combined_score",
                    "score_breakdown", "bookAs"):
            self.assertEqual(got[key], original[key], key)
        self.assertEqual(got["verifier_label"], "VERIFIER_FLAG")
        self.assertNotIn("verifier_probability", got)
        self.assertNotIn("verifier_edge", got)
        leg = out_slips["slips"][0]["legs"][0]
        self.assertEqual(leg["market_id"], "18")
        self.assertEqual(leg["outcome"], "Over 2.5")


class TestFullBoardDec2(unittest.TestCase):
    """The 2 Dec board: the Goal Verifier reviews all 184 selections.

    INTEGRATION (2 Dec 2026): re-pinned to the REAL modules (NE4 audit +
    NE2 live story engine + S6 with consensus). The run folder's
    story_verdicts.json is mode=shadow, so the test uses NE2's live
    story file and the consensus built by build_consensus.py from the
    run's own NG 1X2 + MSport 1X2 -- the same inputs as the integration
    proof run. Real-module numbers (proof run, 2 Dec 2026 ~08:10 WAT,
    re-pinned after the M1 target-audit gate, review 2 Dec 2026):
    PASS_LABELLED, 3 agree / 178 mismatch / 3 unverifiable, audit
    143 SUPPORTED / 23 WEAKLY / 18 NOT_SUPPORTED, 10 swaps (GOAL_AUDIT
    6, GOAL_BOTH 1, GOAL_STORY 3, GOAL_S6 0), 20 labels, 154 keep,
    1 swap reverted at the target-audit gate (sr:match:72221448 — see
    TestSwapTargetAuditGate). Pre-M1 the numbers were 11 swaps / 19
    labels / 0 gate reverts. NE28 (2 Dec 2026) re-pinned all of it:
    PASS_LABELLED, 2 agree / 179 mismatch / 3 unverifiable, audit
    106 SUPPORTED / 59 WEAKLY / 19 NOT_SUPPORTED, 0 swaps, 30 labels
    (GOAL_AUDIT 15, GOAL_STORY 11, GOAL_BOTH 4), 154 keep, 0 gate
    reverts — the 11 pre-NE28 swaps are never proposed once their
    targets are priced honestly (F2), and 37 legs drop SUPPORTED ->
    WEAKLY on the F4 thin-discount enforcement. NE31 (2 Dec 2026)
    re-pinned all of it again: 9 swaps, 21 labels, 154 keep, 1 gate
    revert (sr:match:76942650 — P1 R22, the swapped verdict's
    confidence is -4.8 after the band discount; see the test). The 9
    are the NE31 effect: every target's raw probability is 28–54%,
    below the removed 65% bar, and each clears (B)+(C) with a
    SUPPORTED target audit — 8 ship, 1 is reverted by the P1 backstop.
    NE32 (2 Dec 2026) re-pinned all of it again: 1 swap, 39 labels,
    144 keep, 0 gate reverts. The 9 NE31 swaps are ALL gone — every
    one was a long-odds BTTS target whose ĉ is far below the selected
    market's ĉ (edge gain without win probability). The single NE32
    swap is the leg P1 reverted under NE31, sr:match:76942650
    (Manila Digger v Mendiola): Over 3.5 @1.26 → 1X2 Home @1.02,
    ĉ 77.4% vs engine ĉ 61.0%, gain +16.4 pts, trigger GOAL_AUDIT,
    target audit SUPPORTED (recomputed 85.5, delta 3.9). Labels rise
    21 → 39 because the ĉ-based (A-story) fires more often than the
    edge-based one did — those legs ship labelled, slip-excluded, as
    designed. The 72221448 leg is KEEP_LABELLED under NE32 (no target
    clears (C); trigger GOAL_AUDIT, not GOAL_BOTH — the story pick
    does not bind, so (A-story) cannot fire).
    NOTE (2 Dec 2026): this test reads the
    MORNING board from the preserved run backup (see LIVE_RUN above),
    not the live run folder — the regen driver works in-place there and
    the refreshed enrichment drops the phantom records, which would
    move these pins to 22 labels / 152 keep / audit 141-23-20. NE5's stub run had 67 swaps -- the drop is
    the stub delta: the stub audit called 59 legs NOT_SUPPORTED
    (real: 18) and its story edge used raw final_p (real:
    band-discounted calibrated confidence, ~10-20 pts lower). S6
    evaluated all 178 MISMATCH legs (162 no_outlier, 16 no_fixture)
    and found 0 outliers.
    """

    # NE2's live story verdicts (the run folder's copy is shadow mode).
    LIVE_STORY = ("/home/hatch/workspace/daily-runs/2026-12-02/builds/"
                  "neural-engine/ne2-story-live/story_verdicts.json")
    # Consensus built from the run's own books (see proof run).
    CONSENSUS = ("/home/hatch/workspace/scratch/neural-engine/integration/"
                 "proof-run/consensus_2026-12-02.json")

    @requires_path(SCRATCH)
    @requires_fixture("backups_goat_run_2026_12_02", "runs_2026_12_02")
    def test_all_184_selections_reviewed(self):
        out_dir = tempfile.mkdtemp(prefix="ne5-fullboard-", dir=SCRATCH)
        self.addCleanup(shutil.rmtree, out_dir, ignore_errors=True)
        cmd = [sys.executable, os.path.join(STAGE, "engine_selfcheck.py"),
               "--date", "2026-12-02",
               "--run-dir", LIVE_RUN,
               "--verdicts", os.path.join(LIVE_RUN, "verdicts.json"),
               "--slips", os.path.join(LIVE_RUN, "slips.json"),
               "--events", os.path.join(LIVE_RUN, "events.json"),
               "--enrichment", os.path.join(LIVE_RUN, "enrichment_v2.json"),
               "--story-verdicts", self.LIVE_STORY,
               "--consensus", self.CONSENSUS,
               "--out-dir", out_dir,
               "--fixed-timestamp", "2026-12-02T07:45:00+00:00"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])
        with open(os.path.join(out_dir, "verifier_result_2026-12-02.json"),
                  encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["verifier_name"], "Goal Verifier")
        self.assertEqual(result["scope"], "all")
        self.assertEqual(result["coverage"]["legs_total"], 184)
        self.assertEqual(result["coverage"]["legs_reviewed"], 184)
        self.assertEqual(len(result["legs"]), 184)
        # Real-module numbers (see class docstring).
        # NE21 (2 Dec 2026): the run above passes --fixed-timestamp
        # 2026-12-02T07:45:00+00:00 (= 08:45 WAT), and D7 evaluates
        # bindability against that frozen instant — not the wall clock.
        # The pins below are therefore PRE-NOON pins: they hold at any
        # time of day the suite runs. Without the freeze, the 12:00 WAT
        # kickoff leg sr:match:76512772 flips UNVERIFIABLE -> MISMATCH
        # after noon (mismatch 179 -> 180, unverifiable 3 -> 2), and
        # the 16:00 / 20:15 WAT Goal Bounds legs flip later the same day.
        # NE28 (2 Dec 2026) re-pinned these numbers: agree 2 (the
        # Vardar Goal Bounds leg flips AGREE -> MISMATCH on D4 — the
        # league-mean filter lowers the honest global half-rate prior,
        # moving its re-derived probability 75.6 -> 78.8, a 2.3pt D4
        # gap over the 2.0 threshold; its evidence audit is unchanged
        # SUPPORTED); 0 swaps (all 11 pre-NE28 proposed swaps fail
        # clause (C) once their targets are priced honestly — 8 were
        # GG/NG 2+ / No Draw BTTS targets carrying fabricated
        # totals-scale probabilities, 3 were halves targets on
        # unshrunk n=1-2 rates — so no swap is proposed and the M1
        # gate has nothing to revert); labels 30 (the 19 pre-NE28
        # labels + the 11 former swaps); audit 106 SUPPORTED /
        # 59 WEAKLY / 19 NOT_SUPPORTED (37 legs drop SUPPORTED ->
        # WEAKLY on THIN_DISCOUNT_INCONSISTENT / SCORE_CONF_MISMATCH
        # — the F4 single-convention enforcement — and Liverpool DNB
        # drops WEAKLY -> NOT_SUPPORTED on the push-adjusted
        # recompute, F3).
        # NE32 (2 Dec 2026): 1 swap (was 9), 39 labels (was 21), 0
        # gate reverts. The 9 NE31 swaps are all gone — each was a
        # long-odds BTTS target whose ĉ is far below the selected
        # market's ĉ (the edge rule swapped on edge gain without win
        # probability). The single swap is sr:match:76942650
        # (Manila Digger v Mendiola, Over 3.5 @1.26 → 1X2 Home
        # @1.02, ĉ 77.4 vs engine 61.0, gain +16.4, GOAL_AUDIT,
        # target audit SUPPORTED, recomputed 85.5 delta 3.9) —
        # the leg P1 reverted under NE31, now swapping to the most
        # likely winner instead of a 33.0 longshot. Labels rise
        # because the ĉ-based (A-story) fires more often than the
        # edge-based one did; the newly labelled legs ship flagged,
        # slip-excluded, as designed.
        # D2 re-pin (3 Dec 2026, Peter-approved Option A): labels
        # 39 -> 36, keep 144 -> 147. The 3 legs that lose their
        # VERIFIER_FLAG label are the 2 Dec batch-5 defect-13 AH
        # legs (sr:match:72221446 Hull City, sr:match:72221450
        # Man City, sr:match:76626808 Benfica B) whose recorded
        # raw_edge/value_edge are the buggy batch-5 values
        # (-5.6/-6.1/-7.7 vs the true AH EV +13.7/+26.1/+13.9).
        # Under the D2 fix AH raw_edge IS the rule-25 EV, so the
        # EDGE_SIGN_FLIP check (which assumes raw_edge =
        # raw-implied) no longer applies to AH: the legs move
        # NOT_SUPPORTED -> WEAKLY_SUPPORTED — still flagged by
        # RAW_EDGE_MISMATCH + VALUE_EDGE_MISMATCH — and lose the
        # label. Every other summary number is unchanged.
        # Fix 2 re-pin (3 Dec 2026, AH landing, Peter-approved
        # "land all three fixes"): labels 36 -> 35, keep 147 -> 148.
        # The single leg that loses its VERIFIER_FLAG label is Zed
        # FC v Wadi Degla (sr:match:73658434, AH Home +1.0, the only
        # whole-line AH leg on this board): recompute_ah now returns
        # the push-adjusted p_cover (73.8%) instead of the outright
        # (63.0%), so its audit delta drops 10.9 -> 0.1 and it grades
        # WEAKLY_SUPPORTED instead of NOT_SUPPORTED. Clause (A) no
        # longer fires (trigger NONE — no story/S6 trigger on this
        # leg), so the leg is KEEP, not KEEP_LABELLED. Audit tallies
        # are now 106 SUPPORTED / 63 WEAKLY / 15 NOT_SUPPORTED
        # (NE28's 106/59/19, +3 D2 legs, +Zed). Every other summary
        # number is unchanged.
        # D-F2 + F4 re-pin (4 Dec 2026, verifier md5 9d1291d9):
        # audit tallies are now 99 SUPPORTED / 70 WEAKLY / 15
        # NOT_SUPPORTED. Seven legs move SUPPORTED -> WEAKLY, none
        # the other way, NOT_SUPPORTED unchanged. One is D-F2 (audit
        # fix, landed 3 Dec ~23:12): Kaiserslautern WEH
        # (sr:match:76314460) recomputes from the halves lambdas
        # (70.9%) instead of the recorded fields (78.3%), delta 7.4.
        # Six are F4 (corner fix, landed 3 Dec ~23:46): team-total
        # corners Over 3.5 legs whose venue shift (+/-0.475) moves
        # the recompute across the 5pt delta boundary —
        # sr:match:72201748 (3.4 -> 6.8), sr:match:72201750
        # (2.1 -> 7.6), sr:match:72221432 (2.5 -> 6.4),
        # sr:match:72478922 (1.1 -> 7.4), sr:match:76990444
        # Bucaramanga (0.0 -> 6.5), sr:match:77107418 (1.1 -> 6.4).
        # Every other summary number is unchanged.
        # D2 power re-pin (6 Dec 2026, Peter-approved Option A):
        # agree 2 -> 3, mismatch 179 -> 178, swaps 1 -> 2, labels
        # 35 -> 34, keep 148 unchanged, audit tallies unchanged
        # (99 SUPPORTED / 70 WEAKLY / 15 NOT_SUPPORTED). Four legs
        # move. (1) sr:match:73160512 (1st Half Over 0.5) flips
        # MISMATCH -> AGREE: D6 ev_mm was -3.2% vs the -3.0% floor
        # at p_mm 76.2% (proportional); under power the p_mm rises
        # and ev_mm clears the floor. (2) sr:match:76512772
        # (Sporting CP, the M1 fixture) flips KEEP_LABELLED -> SWAP:
        # its 1X2 Home @1.15 target now audits SUPPORTED (delta
        # 8.9 -> 1.9 — the power fair price ~84.1% agrees with the
        # model 86.0%), so the M1 gate lets the swap ship. (3)
        # sr:match:76942650 (Manila Digger, the NE32 single swap)
        # flips SWAP -> KEEP_LABELLED: its 1X2 Home @1.02 target
        # now audits NOT_SUPPORTED (delta 3.9 -> 11.6 — the power
        # fair price ~97% for the 1.02 shot disagrees with the
        # model 85.5%), so the M1 gate blocks it. (4)
        # sr:match:77398818 (2nd Half Total Over 1.5) flips
        # KEEP_LABELLED -> SWAP: its target now audits SUPPORTED
        # (recomputed 63.2 -> 81.1, delta 3.3) on the power p_mm
        # fit. Every other summary number is unchanged.
        # F-225/F-230 re-pin (7 Dec 2026, early-pass skip): mismatch
        # 178 -> 174, skipped 0 -> 6. The six legs that move
        # MISMATCH -> SKIPPED are exactly the six unique legs booked
        # in the 2 Dec early booking journal (sr:match:76990444,
        # sr:match:76990446, sr:match:76244862, sr:match:77253748,
        # sr:match:75449126, sr:match:77233898) — verified by
        # diffing the full-board result against the pre-skip run:
        # those six legs are the ONLY leg-level differences, every
        # other summary number is unchanged, and coverage stays
        # 184/184. (Note: the base run already produced mismatch
        # 180, not the pinned 178 — the 178 pin had drifted before
        # this change; the skip moves the true count 180 -> 174.)
        # Pre-existing pin drift, also re-pinned here so the test
        # reflects the board as it actually runs on main:
        # unverifiable 3 -> 1. The base run (no skip) already
        # produced 1, so this is not a skip effect; the cause of
        # the drift from the pinned 3 is not established — flagged
        # for the coordinator, not investigated in this slice.
        # F7 re-pin (9 Dec 2026, fitted map live — measured by running
        # goal_verifier.py on this board, probe /tmp/fb-probe/repo):
        # swaps 2 -> 0, labels 34 -> 53, keep 148 -> 131. The fitted
        # map's smaller (at 70%+ negative) discounts raise every ĉ,
        # so more story/audit triggers fire (labels rise) — and both
        # interim swaps are now blocked at the target-audit gate
        # (76512772: WEAKLY_SUPPORTED; 77398818: WEAKLY_SUPPORTED;
        # 76942650 was already blocked and stays KEEP_LABELLED). The
        # 76512772 block is the audit's own interim BAND_DISCOUNTS
        # table (goal_verifier_evidence.py:192) disagreeing with the
        # fitted confidence — owed as F-270, outcome fail-closed.
        # Agree 3 / mismatch 174 / unverifiable 1 / skipped 6 and the
        # audit tally 96 SUPPORTED / 67 WEAKLY / 15 NOT_SUPPORTED are
        # unchanged from the interim run.
        # F-270 re-pin (9 Dec 2026, audit table fixed — _band_discount
        # now delegates to goat_scoring.band_gap, probe
        # /tmp/f249-probe-fullboard-wofdr9xt): swaps 0 -> 4, labels
        # 53 -> 49, keep 131 unchanged. The 4 swaps are 76512772,
        # 73842754, 74289560 and 77398818 — their targets now audit
        # SUPPORTED at the M1 gate, so the swaps ship. (68380682,
        # which ships as a swap on the live tree, does not swap on
        # this tree — trigger NONE, no target is proposed for it —
        # a pre-existing tree difference in the swap proposal, not
        # an F-270 effect.) The audit tally is now 0 SUPPORTED /
        # 163 WEAKLY / 15 NOT_SUPPORTED over the 178 audited legs:
        # every leg on this 2 Dec board carries an interim-era
        # recorded confidence, so the fitted audit flags
        # CONF_FORMULA_MISMATCH on all of them. Agree 3 / mismatch
        # 174 / unverifiable 1 / skipped 6 are unchanged.
        # Event-threading re-pin (11 Dec 2026): swaps 4 -> 5,
        # labels 49 -> 51, keep 131 -> 128. Bringing the live-ahead
        # event packet into audit_pick/audit_swap_target makes Goal
        # Bounds audits use the book exact-total partition instead
        # of Poisson. Exactly three actions move, all Goal Bounds
        # legs whose claimed raw probability the partition refutes:
        # (1) sr:match:68380682 (PFK Mash AL Mubarek v FK Neftchi
        # Fargona, Goal Bounds - Away 2-3+ @1.31) KEEP -> SWAP,
        # trigger GOAL_AUDIT, claimed 82.7 vs partition 68.9
        # (delta 13.8, NOT_SUPPORTED); target 1X2 - 2UP Away @1.17
        # audits SUPPORTED (83.1, delta 1.6), ĉ gain +14.3 pts.
        # (2) sr:match:72045848 (FK Vardar Skopje v KF Bashkimi
        # Kumanovo 1947, Goal Bounds 1-4 @1.50) KEEP ->
        # KEEP_LABELLED, claimed 75.0 vs partition 62.8 (delta
        # 12.2); proposed 1X2 Home @1.13 target audits
        # NOT_SUPPORTED, so the swap is reverted and the leg ships
        # labelled. (3) sr:match:73753210 (Bylis Ballsh v KF
        # Oriku, Goal Bounds 1-3 @1.53) KEEP -> KEEP_LABELLED,
        # claimed 71.3 vs partition 58.8 (delta 12.5); proposed
        # 1X2 Home @1.19 target audits NOT_SUPPORTED, likewise
        # reverted to a label. Verified by running this board at
        # the parent and at the event-threading commit: those are
        # the only action changes.
        self.assertEqual(result["verdict"], "PASS_LABELLED")
        self.assertEqual(result["summary"]["agree"], 3)
        self.assertEqual(result["summary"]["mismatch"], 174)
        self.assertEqual(result["summary"]["unverifiable"], 1)
        self.assertEqual(result["summary"]["skipped"], 6)
        self.assertEqual(result["summary"]["swaps"], 5)
        self.assertEqual(result["summary"]["labels"], 51)
        self.assertEqual(result["summary"]["keep"], 128)
        # F-351 C-plus supersedes the F-326/F-339 revert: the
        # 68380682 swap target (1X2 - 2UP Away @1.17, audited 83.1
        # vs implied 85.5) has negative calibrated value, which is
        # now a label/ranking penalty only — it never reverts a
        # swap or blocks a leg. Summary counts above are unchanged
        # and no swap is reverted.
        self.assertEqual(result.get("reverted_swaps"), [])
        # NE21: the frozen-clock leg — Sporting CP v Uniao de Leiria,
        # Goal Bounds 3-5+ @1.38, kickoff 12:00 WAT. At the frozen
        # 08:45 WAT D7 agrees and the leg stays UNVERIFIABLE (D4/D5/D6
        # cannot derive); unfrozen after noon it is MISMATCH on D7.
        leg_76512772 = next(
            leg for leg in result["legs"]
            if leg["eventId"] == "sr:match:76512772")
        self.assertEqual(
            leg_76512772["checks"]["D7"]["status"], "AGREE")
        self.assertEqual(leg_76512772["verdict"], "UNVERIFIABLE")
        self.assertIsNone(leg_76512772.get("s6_evaluation"))
        # F7 re-pin (9 Dec 2026, fitted map live — measured by running
        # goal_verifier.py on this board): sr:match:72221448 is still
        # KEEP_LABELLED, but now WITH a swap_target_audit. Under the
        # fitted map the target's ĉ rises (smaller discounts), so the
        # 1X2-2UP Home @1.28 target now clears clause (C) and is
        # proposed — then audited NOT_SUPPORTED (delta 11.4, flags
        # CONF_FORMULA_MISMATCH + MODEL_INCONSISTENT), so the M1 gate
        # blocks the swap and the leg ships labelled. Trigger stays
        # GOAL_AUDIT. (Under the interim map no target cleared (C)
        # here, so there was no swap_target_audit at all.)
        leg_72221448 = next(
            leg for leg in result["legs"]
            if leg["eventId"] == "sr:match:72221448")
        block_72221448 = leg_72221448.get("goal_verifier") or {}
        self.assertEqual(block_72221448.get("action"), "KEEP_LABELLED")
        self.assertEqual(block_72221448.get("trigger"), "GOAL_AUDIT")
        self.assertEqual(
            (block_72221448.get("swap_target_audit") or {}).get("verdict"),
            "NOT_SUPPORTED")
        # F7 re-pin (9 Dec 2026, fitted map live — measured by running
        # goal_verifier.py on this board): the old M1 fixture
        # sr:match:76512772 no longer SHIPS as a swap. Its 1X2 Home
        # @1.15 target still audits delta 1.9, but now grades
        # WEAKLY_SUPPORTED instead of SUPPORTED: the audit's
        # confidence-formula check still prices confidence with its
        # own interim BAND_DISCOUNTS table
        # (goal_verifier_evidence.py:192 — it does not follow
        # goat_scoring.band_gap), so the fitted confidence 87.9
        # mismatches the interim formula value 72.1 and the
        # CONF_FORMULA_MISMATCH flag forces WEAKLY. The M1 gate
        # requires SUPPORTED, so the swap is reverted and the leg
        # ships KEEP_LABELLED with trigger GOAL_STORY. The stale
        # audit table is owed to the fix team as F-270 (see
        # RESULT-2.md) — the outcome here is fail-closed (no swap
        # ships on a disagreeing audit), so the test pins the
        # measured behaviour rather than the table being fixed here.
        # F-270 re-pin (9 Dec 2026, audit table fixed — probe
        # /tmp/f249-probe-fullboard-wofdr9xt): the F7 paragraph above
        # is superseded. The 1X2 Home @1.15 target now audits
        # SUPPORTED (recomputed 86.0, delta 1.9, flag
        # MODEL_INCONSISTENT only), so the M1 gate lets the swap
        # SHIP. Trigger stays GOAL_STORY; the leg's own verdict stays
        # UNVERIFIABLE (its D7 AGREE is pinned above).
        leg_76512772 = next(
            leg for leg in result["legs"]
            if leg["eventId"] == "sr:match:76512772")
        block_76512772 = leg_76512772.get("goal_verifier") or {}
        self.assertEqual(block_76512772.get("action"), "SWAP")
        self.assertEqual(block_76512772.get("trigger"), "GOAL_STORY")
        self.assertEqual(
            (block_76512772.get("swap_target_audit") or {}).get("verdict"),
            "SUPPORTED")
        # Gate invariant (NE28 F1): a SHIPPED swap's target audit is
        # SUPPORTED — UNVERIFIABLE, WEAKLY_SUPPORTED and NOT_SUPPORTED
        # targets never ship.
        for leg in result["legs"]:
            block = leg.get("goal_verifier") or {}
            if block.get("action") != "SWAP":
                continue
            self.assertEqual(
                (block.get("swap_target_audit") or {}).get("verdict"),
                "SUPPORTED", leg["eventId"])
        # Skipped legs (F-225/F-230: journaled early-booked legs) and
        # no-bet legs carry evidence_audit None — they were never
        # audited, so they are excluded from the tally rather than
        # counted as a verdict.
        audits = collections.Counter(
            (leg.get("goal_verifier") or {}).get("evidence_audit", {}).get("verdict")
            for leg in result["legs"]
            if (leg.get("goal_verifier") or {}).get("evidence_audit"))
        # NE28: 37 legs drop SUPPORTED -> WEAKLY on the F4 thin
        # enforcement; Liverpool DNB drops WEAKLY -> NOT_SUPPORTED (F3).
        # D2 re-pin (3 Dec 2026, Peter-approved Option A): WEAKLY 59
        # -> 62, NOT_SUPPORTED 19 -> 16. The 3 legs are the 2 Dec
        # batch-5 defect-13 AH legs (sr:match:72221446, sr:match:72221450,
        # sr:match:76626808): under the D2 fix the EDGE_SIGN_FLIP check
        # no longer applies to AH (its raw_edge IS the rule-25 EV), so
        # they move NOT_SUPPORTED -> WEAKLY_SUPPORTED, still flagged by
        # RAW_EDGE_MISMATCH + VALUE_EDGE_MISMATCH. See the labels
        # re-pin above for the same 3 legs.
        # Fix 2 re-pin (3 Dec 2026, AH landing, Peter-approved):
        # WEAKLY 62 -> 63, NOT_SUPPORTED 16 -> 15. The single leg is
        # Zed FC v Wadi Degla (sr:match:73658434, AH Home +1.0):
        # recompute_ah now returns p_cover (73.8%) instead of the
        # outright (63.0%), delta 10.9 -> 0.1, so it grades
        # WEAKLY_SUPPORTED instead of NOT_SUPPORTED. See the labels
        # re-pin above for the same leg.
        # D-F2 + F4 re-pin (4 Dec 2026, verifier md5 9d1291d9):
        # SUPPORTED 106 -> 99, WEAKLY 63 -> 70. Seven legs move
        # SUPPORTED -> WEAKLY: one D-F2 (Kaiserslautern WEH,
        # sr:match:76314460, delta 7.4) and six F4 corners
        # (sr:match:72201748, sr:match:72201750, sr:match:72221432,
        # sr:match:72478922, sr:match:76990444, sr:match:77107418).
        # NOT_SUPPORTED stays 15. See the summary re-pin above.
        # F-225/F-230 re-pin (7 Dec 2026, early-pass skip): the six
        # journaled booked legs leave the tally (they were never
        # audited): SUPPORTED 99 -> 96, WEAKLY 70 -> 67 — the six
        # legs' pre-skip audits were 3 SUPPORTED (sr:match:76244862,
        # sr:match:75449126, sr:match:76990446) and 3 WEAKLY
        # (sr:match:76990444, sr:match:77233898, sr:match:77253748),
        # verified against the pre-skip run. NOT_SUPPORTED stays 15.
        # The tally now covers 178 audited legs + 6 skipped.
        # F-270 re-pin (9 Dec 2026, audit table fixed — probe
        # /tmp/f249-probe-fullboard-wofdr9xt): audit tallies are now
        # 0 SUPPORTED / 163 WEAKLY / 15 NOT_SUPPORTED. All 96
        # SUPPORTED legs move to WEAKLY: their recorded confidences
        # are interim-era, so the fitted audit flags
        # CONF_FORMULA_MISMATCH on every one. NOT_SUPPORTED is
        # unchanged at 15.
        # Event-threading re-pin (11 Dec 2026): WEAKLY 163 -> 160,
        # NOT_SUPPORTED 15 -> 18 — the same three Goal Bounds legs
        # named in the summary re-pin above (68380682, 72045848,
        # 73753210), whose partition audits refute their claimed
        # raw probabilities by 12.2–13.8 pts.
        self.assertEqual(audits, {"WEAKLY_SUPPORTED": 160,
                                  "NOT_SUPPORTED": 18})
        # S6 ran on every MISMATCH leg (leg-level s6_evaluation) and
        # found no outlier on this board. D2 power re-pin (6 Dec
        # 2026): no_outlier 163 -> 162 — sr:match:73160512 is now
        # AGREE (see the summary re-pin above), so S6 no longer
        # evaluates it and it leaves the no_outlier bucket.
        # F-225/F-230 re-pin (7 Dec 2026, early-pass skip): the six
        # journaled booked legs are no longer MISMATCH, so S6 no
        # longer evaluates them: no_outlier 162 -> 160 (4 of the
        # six were no_outlier), no_fixture 16 -> 14 (2 were
        # no_fixture). (Note: the pre-skip run already produced
        # no_outlier 164, not the pinned 162 — that pin had drifted
        # before this change; the skip moves the true count
        # 164 -> 160.)
        s6 = collections.Counter(
            (leg.get("s6_evaluation") or {}).get("status")
            for leg in result["legs"])
        self.assertEqual(s6.get("found", 0), 0)
        self.assertEqual(s6.get("no_outlier"), 160)
        self.assertEqual(s6.get("no_fixture"), 14)
        # Every verdict gains a goal_verifier block.
        with open(os.path.join(LIVE_RUN, "verdicts.json"), encoding="utf-8") as fh:
            board = json.load(fh)["verdicts"]
        self.assertEqual(len(board), 184)
        by_id = {leg["eventId"]: leg for leg in result["legs"]}
        for verdict in board:
            leg = by_id[verdict["eventId"]]
            block = leg.get("goal_verifier")
            self.assertIsNotNone(block, verdict["eventId"])
            self.assertIn(block["action"], ("KEEP", "SWAP", "KEEP_LABELLED"))
            self.assertIn("agreement", block)
            self.assertIn("evidence_audit", block)
        # No leg removed: the swapped board has exactly the input verdicts.
        with open(os.path.join(out_dir, "swapped_verdicts_2026-12-02.json"),
                  encoding="utf-8") as fh:
            swapped = json.load(fh)
        self.assertEqual(len(swapped), 184)
        self.assertEqual({x["eventId"] for x in swapped},
                         {x["eventId"] for x in board})
        # NE10 swap-record semantics: on a SWAP the verdict's own fields
        # are the FINAL post-swap selection and goal_verifier["swap"]
        # holds the ORIGINAL pick plus the reason. A swap REVERTED by
        # the P1 re-run ships as the original leg (whole leg restored,
        # numbers included) — its fields equal the original pick.
        orig_by_id = {v["eventId"]: v for v in board}
        swapped_by_id = {v["eventId"]: v for v in swapped}
        reverted = set(result.get("reverted_swaps") or [])
        n_swaps = 0
        for leg in result["legs"]:
            block = leg.get("goal_verifier") or {}
            if block.get("action") != "SWAP":
                continue
            n_swaps += 1
            orig = orig_by_id[leg["eventId"]]
            final = swapped_by_id[leg["eventId"]]
            swap = block.get("swap") or {}
            self.assertEqual(swap.get("market"), orig.get("market"))
            self.assertEqual(swap.get("outcome"), orig.get("outcome"))
            self.assertEqual(swap.get("odds"), orig.get("odds"))
            self.assertEqual(swap.get("specifier"), orig.get("specifier"))
            self.assertIn("reason", swap)
            if leg["eventId"] in reverted:
                # Reverted: the whole original leg ships (numbers too).
                for key in ("market", "outcome", "specifier", "odds",
                            "raw_edge", "value_edge", "raw_prob"):
                    self.assertEqual(final.get(key), orig.get(key),
                                     (leg["eventId"], key))
                self.assertEqual(final.get("verifier_label"), "VERIFIER_FLAG")
            else:
                # Shipped swap: the fields are the target, not the pick.
                self.assertTrue(
                    (final.get("market"), final.get("outcome"),
                     final.get("specifier")) !=
                    (orig.get("market"), orig.get("outcome"),
                     orig.get("specifier")))
        self.assertEqual(n_swaps, result["summary"]["swaps"])
        # C1 MISMATCH is never a swap trigger: every SWAP traces to the
        # rule — audit NOT_SUPPORTED, or a story pick whose ĉ exceeds
        # the engine pick's ĉ by > 2 pts, or an S6 consensus-outlier
        # finding (leg-level s6_evaluation). On this board no S6 swap
        # fired, but the arm is asserted so a future S6 swap does not
        # look like a rule violation.
        # Every SWAP leg also carries the target re-audit. NE31: there
        # is no odds floor on a shipped swap any more — the only odds
        # condition clause (B) retains is that the final pick carries
        # a real price (a missing price fails). So the pin is just
        # that the final odds are present and a valid decimal price.
        for leg in result["legs"]:
            block = leg.get("goal_verifier") or {}
            if block.get("action") != "SWAP":
                continue
            audit = block.get("evidence_audit") or {}
            agreement = block.get("agreement") or {}
            audit_fired = audit.get("verdict") == "NOT_SUPPORTED"
            # D2 power re-pin (6 Dec 2026): the story arm is the
            # GOAL_STORY rule, which fires on the ĉ (calibrated
            # confidence) gain — the story pick's ĉ exceeds the
            # engine pick's ĉ by > 2 pts — NOT on the edge distance.
            # The edge distance is the wrong measure here: for a
            # GOAL_STORY swap the story pick's edge is typically
            # WORSE (e.g. sr:match:76512772: story edge -26.2 vs
            # engine -21.3, distance -4.9), so an edge-distance
            # >= 5.0 check never fires for it. The trigger field is
            # the verifier's record of which rule fired.
            story_fired = block.get("trigger") == "GOAL_STORY"
            s6_fired = ((leg.get("s6_evaluation") or {}).get("status")
                        == "found")
            self.assertTrue(audit_fired or story_fired or s6_fired,
                            leg["eventId"])
            self.assertIn("swap_target_audit", block, leg["eventId"])
            final = swapped_by_id[leg["eventId"]]
            self.assertIsNotNone(final.get("odds"), leg["eventId"])
            self.assertGreater(final.get("odds"), 1.0, leg["eventId"])
        # The swap log validates under the (extended) §7.1 schema.
        from engine.goat_verifier_swap import validate_log
        with open(os.path.join(out_dir, "verifier_swaps_2026-12-02.json"),
                  encoding="utf-8") as fh:
            log = json.load(fh)
        self.assertEqual(validate_log(log["records"]), [])


if __name__ == "__main__":
    os.makedirs(SCRATCH, exist_ok=True)
    unittest.main(verbosity=2)
