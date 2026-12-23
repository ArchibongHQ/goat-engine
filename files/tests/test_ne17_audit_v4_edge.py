#!/usr/bin/env python3
"""NE17 (B14) tests: the Goal Verifier evidence audit's SCORE_EDGE check
is definition-tolerant (v3 raw-edge vs v4 calibrated-edge), and the
merge refreshes score_breakdown["edge"] when fix 2 corrects implied_prob.

Run from this staging dir (the modules under test live beside tests/):
    TMPDIR=~/workspace/scratch/neural-engine/ne17-audit-v4-edge \\
        python3 -m unittest tests.test_ne17_audit_v4_edge -v

The board tests read the Dec 2 run files read-only; nothing is written
outside the staging/scratch dirs.
"""

import copy
import json
import os
import sys
import unittest
from ci_skip import load_json_file, requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # staging dir: patched modules

from engine import goal_verifier_evidence as ge  # noqa: E402
from engine.goal_verifier_evidence import _check_arithmetic, audit_board  # noqa: E402
import goat_scoring as gs  # noqa: E402
from goat_merge import normalise_verdict  # noqa: E402

RUN_DIR = os.path.expanduser("~/workspace/daily-runs/2026-12-02")
BACKUP_DIR = os.path.expanduser("~/workspace/backups/goat-run-2026-12-02")

W = (0.30, 0.30, 0.15, 0.15, 0.10)


def _total(edge, conf, data, lowvar, news):
    return round(W[0] * edge + W[1] * conf + W[2] * data + W[3] * lowvar
                 + W[4] * news, 2)


# FIX 5 Dec 2026 (D-c/C1): rule-22 weights changed to .40 Edge /
# .20 Confidence / .15 Data / .15 LowVar / .10 News.
W_NEW = (0.40, 0.20, 0.15, 0.15, 0.10)


def _total_new(edge, conf, data, lowvar, news):
    return round(W_NEW[0] * edge + W_NEW[1] * conf + W_NEW[2] * data
                 + W_NEW[3] * lowvar + W_NEW[4] * news, 2)


def _base_verdict(**kw):
    """A clean totals verdict: every arithmetic check passes except the
    score Edge, which the caller sets. odds 2.00, raw 70.0, conf 59.0
    (= 70 - band gap 11 at implied 45.0), implied 45.0, value_edge
    14.0, raw_edge 25.0. v3 edge = 100.0; v4 edge = 70.0."""
    edge = kw.pop("edge", 70.0)
    v = {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
         "verdict": "SELECTION", "market": "Over/Under", "specifier": "",
         "outcome": "Over 2.5", "odds": 2.00, "confidence": 59.0,
         "implied_prob": 45.0, "value_edge": 14.0, "raw_edge": 25.0,
         "raw_prob": 70.0, "edge_basis": "implied",
         "rationale": "Model total 2.90; Over 2.5 @2.00.",
         "evaluated_families": {
             "totals": {"selected": True, "reason": "top",
                        "combined_score": 65.95}},
         "score_breakdown": {"edge": edge, "confidence": 59.0, "data": 50,
                             "lowvar": 85, "news": 70,
                             "total": _total(edge, 59.0, 50, 85, 70)},
         "combined_score": _total(edge, 59.0, 50, 85, 70),
         "market_family": "totals"}
    v.update(kw)
    return v


def _arith(v, family=None):
    family = family or v.get("market_family")
    return _check_arithmetic(v, v.get("raw_prob"), family, None, None)


class AuditV4EdgeCase(unittest.TestCase):
    """(i)-(iii): the SCORE_EDGE check accepts either definition."""

    # These scenarios pin band-map values (written before the F7 flip).
    # Force the flag off so the scenario is exact; the fitted map is
    # covered by test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved

    def test_v4_only_edge_audits_clean(self):
        # (i) Edge 70.0 matches ONLY the v4 formula (5 x calibrated
        # edge 14.0); v3 wants 100.0. No SCORE_EDGE_MISMATCH.
        v = _base_verdict(edge=70.0)
        flags, notes = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)
        self.assertTrue(any("v4" in n for n in notes),
                        "note should state the v4 definition matched: %s"
                        % notes)

    def test_v3_only_edge_still_audits_clean(self):
        # (ii) Edge 100.0 matches ONLY the v3 formula (5 x raw edge
        # 25.0); v4 wants 70.0. The morning board must keep passing.
        v = _base_verdict(edge=100.0)
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)

    def test_neither_definition_still_flags(self):
        # (iii) Edge 50.0 matches neither v3 (100.0) nor v4 (70.0).
        v = _base_verdict(edge=50.0)
        flags, notes = _arith(v)
        self.assertIn("SCORE_EDGE_MISMATCH", flags)
        note = " ".join(notes)
        self.assertIn("100.0", note)  # v3 value stated
        self.assertIn("70.0", note)   # v4 value stated

    def test_both_definitions_match_is_clean(self):
        # A leg where v3 and v4 agree (raw edge == calibrated edge)
        # is clean under both.
        v = _base_verdict(edge=70.0, raw_edge=14.0, value_edge=14.0)
        # raw_edge 14.0 -> v3 edge 70.0 == v4 edge 70.0. (The raw_edge
        # field then disagrees with raw-implied 25.0 and flags
        # RAW_EDGE_MISMATCH -- out of scope here; only the score edge
        # is asserted.)
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)

    def test_new_weights_total_audits_clean(self):
        # FIX 5 Dec 2026 (D-c/C1): rule-22 weights changed to
        # .40/.20/.15/.15/.10. A total built under the NEW weights
        # must audit clean (the Edge here, 85.0, is the signed map of
        # calibrated edge 14.0, so the edge check passes too), and a
        # total matching NEITHER weight set must still flag.
        v = _base_verdict(edge=85.0)
        total_new = _total_new(85.0, 59.0, 50, 85, 70)
        v["score_breakdown"]["total"] = total_new
        v["combined_score"] = total_new
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_TOTAL_MISMATCH", flags)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)
        v2 = _base_verdict(edge=85.0)
        v2["score_breakdown"]["total"] = 10.0
        flags2, _ = _arith(v2)
        self.assertIn("SCORE_TOTAL_MISMATCH", flags2)

    def test_ah_edge_uses_ev_formula(self):
        # Brabrand (regen board, batch 2): the recorded AH Edge 85.8
        # matches NEITHER 5 x raw edge (100.0) NOR 5 x (conf - implied)
        # (61.5). It matches the v4 AH EV edge: calibrated_ev_edge
        # with p_win = raw (the outright win probability) and p_push 0.
        v = _base_verdict(
            market="Handicap", outcome="Home (+1.5)", odds=1.92,
            raw_prob=72.0, confidence=61.0, implied_prob=48.7,
            value_edge=12.3, raw_edge=23.3, p_win=0.27, p_draw=0.23,
            p_push=0.0, market_family="asian_handicap",
            evaluated_families={
                "asian_handicap": {"selected": True, "reason": "top",
                                   "combined_score": 73.54}},
            score_breakdown={"edge": 85.8, "confidence": 61.0, "data": 50,
                             "lowvar": 100, "news": 70,
                             "total": _total(85.8, 61.0, 50, 100, 70)},
            combined_score=_total(85.8, 61.0, 50, 100, 70))
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)

    def test_dc_calibrated_ev_value_edge_audits_clean(self):
        # D2 fix (3 Dec 2026, Peter-approved Option A): the builders
        # record a DC pick's value_edge as the CALIBRATED rule-25 EV
        # edge and raw_edge as the rule-25 EV edge, and the merge now
        # preserves both. Wales v Spain X2 (3 Dec board, batch 1):
        # odds 1.01, raw (not-lose) 97.4, conf 80.4, implied 90.4,
        # p_win 0.865 = the AWAY win prob (D3 fix — the old recorded
        # p_win 0.026 was the home win prob), p_draw 0.109. Neither
        # edge field may flag.
        # The real leg is thin_data: 97.4 − 12 (band gap at implied
        # 90.4) − 5 (thin) = 80.4 exactly, so the round-3 DC discount
        # (band_gap + thin) is 17 and value_edge −18.8 is correct
        # under both the old and the new recorded_calibrated_edge.
        v = _base_verdict(
            market="Double Chance", outcome="Draw or Away", odds=1.01,
            raw_prob=97.4, confidence=80.4, implied_prob=90.4,
            value_edge=-18.8, raw_edge=-1.7, p_win=0.865, p_draw=0.109,
            thin_data=True,
            market_family="double_chance",
            evaluated_families={
                "double_chance": {"selected": True, "reason": "top",
                                  "combined_score": 78.0}},
            score_breakdown={"edge": 70.0, "confidence": 80.4, "data": 50,
                             "lowvar": 85, "news": 70,
                             "total": _total(70.0, 80.4, 50, 85, 70)},
            combined_score=_total(70.0, 80.4, 50, 85, 70))
        flags, _ = _arith(v)
        self.assertNotIn("VALUE_EDGE_MISMATCH", flags)
        self.assertNotIn("RAW_EDGE_MISMATCH", flags)
        # Negative controls: the pre-D3 wrong-side EV (-86.4, computed
        # with p_win = the home win prob 0.026) matches no accepted
        # definition and must flag; a value_edge matching nothing
        # must flag too.
        v2 = dict(v, raw_edge=-86.4)
        flags2, _ = _arith(v2)
        self.assertIn("RAW_EDGE_MISMATCH", flags2)
        v3 = dict(v, value_edge=50.0)
        flags3, _ = _arith(v3)
        self.assertIn("VALUE_EDGE_MISMATCH", flags3)

    def test_ah_ev_raw_edge_audits_clean(self):
        # D2 fix: an AH pick's raw_edge is the rule-25 AH EV edge and
        # its value_edge the calibrated AH EV edge (both computed from
        # raw_prob + odds + p_push). Brabrand numbers (regen board,
        # batch 2): Home (+1.5) @1.92, raw 72.0, conf 61.0, implied
        # 48.7, p_push 0.0. The old batch-5 bug value (-5.6) must
        # still flag.
        import goat_scoring
        raw_ev = (72.0 / 100.0) * (1.92 - 1.0 / (72.0 / 100.0)) * 100
        cal_ev = goat_scoring.calibrated_ev_edge(
            0.72, 1.92, 72.0 - 61.0, p_push=0.0, kind="ah")
        v = _base_verdict(
            market="Handicap", outcome="Home (+1.5)", odds=1.92,
            raw_prob=72.0, confidence=61.0, implied_prob=48.7,
            value_edge=round(cal_ev, 1), raw_edge=round(raw_ev, 1),
            p_win=0.27, p_draw=0.23,
            p_push=0.0, market_family="asian_handicap",
            evaluated_families={
                "asian_handicap": {"selected": True, "reason": "top",
                                   "combined_score": 73.54}},
            score_breakdown={"edge": round(5 * cal_ev, 1), "confidence": 61.0,
                             "data": 50, "lowvar": 100, "news": 70,
                             "total": _total(round(5 * cal_ev, 1), 61.0, 50, 100, 70)},
            combined_score=_total(round(5 * cal_ev, 1), 61.0, 50, 100, 70))
        flags, _ = _arith(v)
        self.assertNotIn("VALUE_EDGE_MISMATCH", flags)
        self.assertNotIn("RAW_EDGE_MISMATCH", flags)
        v2 = dict(v, raw_edge=-5.6)
        flags2, _ = _arith(v2)
        self.assertIn("RAW_EDGE_MISMATCH", flags2)

    def test_or_market_maps_to_result_and_totals(self):
        # D5 fix (3 Dec 2026): an OR-market pick ("Away Team Or Over
        # X.5", Yes) is a result_and_totals pick — the audit must name
        # the family, never "unknown". The audit still has no
        # independent recompute for result-or-goals combos, so the
        # recompute returns NO_BASIS with the gap named (on a real
        # board, with an enrichment packet, the pick audits
        # UNVERIFIABLE, not wrong).
        v = _base_verdict(
            market="Away Team Or Over X.5", outcome="Yes", odds=1.10,
            raw_prob=89.5, confidence=76.0, implied_prob=85.0,
            value_edge=-9.0, raw_edge=4.5,
            market_family="result_and_totals")
        self.assertEqual(ge.normalise_family(v), "result_and_totals")
        prob, basis, flags = ge._recompute(
            v, None, "result_and_totals", None, None, None)
        self.assertIsNone(prob)
        self.assertIn("result_and_totals", basis)
        self.assertNotIn("unknown", basis)
        self.assertIn("NO_BASIS", flags)
        # The & Over combo market name maps the same way.
        v2 = dict(v, market="1X2 & Over/Under", market_family="")
        self.assertEqual(ge.normalise_family(v2), "result_and_totals")

    def test_dnb_edge_uses_ev_formula(self):
        # DNB: the recorded Edge is 5 x the rule-25 EV edge with the
        # band-discounted win probability (90.5), not 5 x raw edge
        # (100.0). p_win 0.60, p_draw 0.25, odds 1.90, raw (not-lose)
        # 85.0, conf 74.0, implied 50.0.
        v = _base_verdict(
            market="Draw No Bet", outcome="Home", odds=1.90,
            raw_prob=85.0, confidence=74.0, implied_prob=50.0,
            value_edge=39.0, raw_edge=39.0, p_win=0.60, p_draw=0.25,
            market_family="draw_no_bet",
            evaluated_families={
                "draw_no_bet": {"selected": True, "reason": "top",
                                "combined_score": 78.85}},
            score_breakdown={"edge": 90.5, "confidence": 74.0, "data": 50,
                             "lowvar": 100, "news": 70,
                             "total": _total(90.5, 74.0, 50, 100, 70)},
            combined_score=_total(90.5, 74.0, 50, 100, 70))
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)

    def test_corners_edge_uses_breakdown_confidence(self):
        # Falkirk (regen board): the recorded Edge 31.1 matches the v4
        # formula from the BREAKDOWN's confidence (75.5), not the
        # top-level confidence (76.0, which gives 33.5 -- 2.4pts off,
        # outside tolerance). v3 wants 96.0.
        v = _base_verdict(
            market="Away Team Total Corners", outcome="Over 3.5",
            odds=1.35, raw_prob=88.5, confidence=76.0,
            implied_prob=69.3, value_edge=6.2, raw_edge=19.2,
            market_family="corners",
            evaluated_families={
                "corners": {"selected": True, "reason": "top",
                            "combined_score": 71.98}},
            score_breakdown={"edge": 31.1, "confidence": 75.5,
                             "data": 100, "lowvar": 100, "news": 100,
                             "total": _total(31.1, 75.5, 100, 100, 100)},
            combined_score=_total(31.1, 75.5, 100, 100, 100))
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)


@requires_fixture("runs_2026_12_02", "backups_goat_run_2026_12_02")
class AuditBoardCase(unittest.TestCase):
    """The patched audit on the real boards (read-only)."""

    # The recorded board is a band-map-era board; the audit must run
    # under the band map to check consistency. Force the flag off;
    # the fitted map is covered by test_f7_interim_calibration.py.
    def setUp(self):
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(RUN_DIR, "verdicts.json")) as fh:
            cls.regen = json.load(fh)["verdicts"]
        cls.enrichment = load_json_file(
            os.path.join(RUN_DIR, "enrichment_v2.json"))
        with open(os.path.join(BACKUP_DIR, "verdicts.json")) as fh:
            cls.morning = json.load(fh)["verdicts"]

    def test_regen_board_has_no_score_edge_mismatch(self):
        # The B14 collapse was 135 SCORE_EDGE_MISMATCH legs on this
        # board. The definition-tolerant check must clear all of them:
        # every recorded Edge matches v3 or v4 (verified by candidate
        # enumeration before the patch landed).
        results = audit_board(self.regen, self.enrichment)
        bad = [r for r in results if "SCORE_EDGE_MISMATCH" in r["flags"]]
        self.assertEqual(bad, [])

    def test_morning_board_still_has_no_score_edge_mismatch(self):
        # The v3 board audited clean before the patch; it must still.
        results = audit_board(self.morning, {})
        bad = [r for r in results if "SCORE_EDGE_MISMATCH" in r["flags"]]
        self.assertEqual(bad, [])


def _event(markets):
    return {"eventId": "sr:match:1",
            "odds": {"markets": markets}}


class MergeRefreshCase(unittest.TestCase):
    """(iv): the merge refreshes the score Edge when fix 2 corrects
    implied_prob, and leaves it alone otherwise."""

    def test_implied_correction_refreshes_edge_and_total(self):
        # Fresh sweep: Over 2.5 @2.10 / Under 2.5 @1.75 -> implied
        # 45.5% (was 50.0 at batch time). The signed v4 Edge (FIX 5 Dec
        # 2026, D-c/C1) must move from 50 + 2.5 x (59.0 - 50.0) = 72.5
        # to 50 + 2.5 x (59.0 - 45.5) = 83.8, total 68.05 -> 72.55
        # (new rule-22 weights), combined_score likewise; confidence
        # (a model judgment) is untouched. The refreshed leg then
        # audits clean.
        event = _event([
            {"name": "1X2", "outcomes": {"Home": 2.00, "Draw": 3.50,
                                         "Away": 4.00}},
            {"name": "Over/Under",
             "outcomes": {"Over 2.5": 2.10, "Under 2.5": 1.75}}])
        v = _base_verdict(edge=72.5, implied_prob=50.0, value_edge=9.0,
                          raw_edge=20.0, odds=2.10)
        res = normalise_verdict(v, event)
        self.assertEqual(res["problems"], [])
        self.assertAlmostEqual(v["implied_prob"], 45.5, delta=0.05)
        self.assertAlmostEqual(v["value_edge"], 13.5, delta=0.05)
        self.assertAlmostEqual(v["raw_edge"], 24.5, delta=0.05)
        self.assertAlmostEqual(v["score_breakdown"]["edge"], 83.8,
                               delta=0.05)
        self.assertAlmostEqual(v["score_breakdown"]["total"], 72.55,
                               delta=0.05)
        self.assertAlmostEqual(v["combined_score"], 72.55, delta=0.05)
        self.assertEqual(v["confidence"], 59.0)
        self.assertTrue(any(": score edge " in c for c in res["corrections"]),
                        res["corrections"])
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)

    def test_fraction_scale_implied_still_refreshes(self):
        # 27 dry-run legs recorded implied_prob as a FRACTION (0.50
        # for 50.0%); the Edge was computed against the percent scale
        # all along. The refresh must compare on the percent scale, so
        # a genuine odds move on such a leg still refreshes.
        event = _event([
            {"name": "1X2", "outcomes": {"Home": 2.00, "Draw": 3.50,
                                         "Away": 4.00}},
            {"name": "Over/Under",
             "outcomes": {"Over 2.5": 2.10, "Under 2.5": 1.75}}])
        v = _base_verdict(edge=72.5, implied_prob=0.50, value_edge=9.0,
                          raw_edge=20.0, odds=2.10)
        res = normalise_verdict(v, event)
        self.assertEqual(res["problems"], [])
        self.assertAlmostEqual(v["implied_prob"], 45.5, delta=0.05)
        self.assertAlmostEqual(v["score_breakdown"]["edge"], 83.8,
                               delta=0.05)
        self.assertAlmostEqual(v["combined_score"], 72.55, delta=0.05)
        self.assertTrue(any(": score edge " in c for c in res["corrections"]),
                        res["corrections"])

    def test_unchanged_implied_is_a_noop(self):
        # Fresh sweep agrees with batch time (Over 2.5 @2.00 / Under
        # @2.00 -> implied 50.0): nothing about the score moves.
        event = _event([
            {"name": "1X2", "outcomes": {"Home": 2.00, "Draw": 3.50,
                                         "Away": 4.00}},
            {"name": "Over/Under",
             "outcomes": {"Over 2.5": 2.00, "Under 2.5": 2.00}}])
        v = _base_verdict(edge=45.0, implied_prob=50.0, value_edge=9.0,
                          raw_edge=20.0, odds=2.00)
        res = normalise_verdict(v, event)
        self.assertEqual(res["problems"], [])
        self.assertAlmostEqual(v["score_breakdown"]["edge"], 45.0,
                               delta=0.05)
        self.assertAlmostEqual(v["score_breakdown"]["total"], 58.45,
                               delta=0.05)
        self.assertAlmostEqual(v["combined_score"], 58.45, delta=0.05)
        self.assertFalse(any(": score edge " in c
                             for c in res["corrections"]),
                         res["corrections"])

    def test_ev_family_edge_is_untouched_by_implied_moves(self):
        # DNB: the Edge is an EV edge (90.5) that never depended on
        # implied. The fresh DNB market (Home 1.90 / Away 1.95) moves
        # the implied 60.0 -> 50.7, so value/raw edge move, but the
        # score Edge and total must not.
        event = _event([
            {"name": "1X2", "outcomes": {"Home": 2.00, "Draw": 3.50,
                                         "Away": 4.00}},
            {"name": "Draw No Bet",
             "outcomes": {"Home": 1.90, "Away": 1.95}}])
        v = _base_verdict(
            market="Draw No Bet", outcome="Home", odds=1.90,
            raw_prob=85.0, confidence=74.0, implied_prob=60.0,
            value_edge=14.0, raw_edge=25.0, p_win=0.60, p_draw=0.25,
            market_family="draw_no_bet",
            evaluated_families={
                "draw_no_bet": {"selected": True, "reason": "top",
                                "combined_score": 78.85}},
            score_breakdown={"edge": 90.5, "confidence": 74.0, "data": 50,
                             "lowvar": 100, "news": 70,
                             "total": _total(90.5, 74.0, 50, 100, 70)},
            combined_score=_total(90.5, 74.0, 50, 100, 70))
        res = normalise_verdict(v, event)
        self.assertEqual(res["problems"], [])
        self.assertNotAlmostEqual(v["implied_prob"], 60.0, delta=0.5)
        self.assertAlmostEqual(v["score_breakdown"]["edge"], 90.5,
                               delta=0.05)
        self.assertAlmostEqual(v["combined_score"],
                               _total(90.5, 74.0, 50, 100, 70), delta=0.05)
        self.assertFalse(any(": score edge " in c
                             for c in res["corrections"]),
                         res["corrections"])

    def test_corners_refresh_uses_breakdown_confidence(self):
        # Falkirk shape: top-level confidence 76.0, breakdown
        # confidence 75.5, stale implied 69.3, recorded Edge 65.5 (=
        # 50 + 2.5 x (75.5 - 69.3), the signed v4 map). Fresh corners
        # market (Over 3.5 @1.35 / Under 3.5 @3.20) gives implied
        # 70.3, so the Edge must refresh to 50 + 2.5 x (75.5 - 70.3)
        # = 63.0 -- from the breakdown confidence, not the top-level
        # one (which would give 66.8 and fail the no-op consistency
        # check).
        event = _event([
            {"name": "1X2", "outcomes": {"Home": 2.00, "Draw": 3.50,
                                         "Away": 4.00}},
            {"name": "Away Team Total Corners",
             "outcomes": {"Over 3.5": 1.35, "Under 3.5": 3.20}}])
        enrichment = {"non_goal_rates": {
            "away": {"corners": {"for_avg": 6.34},
                     "total_corners_avg": 11.0},
            "home": {"corners": {"for_avg": 5.10},
                     "total_corners_avg": 10.0}}}
        v = _base_verdict(
            market="Away Team Total Corners", outcome="Over 3.5",
            odds=1.35, raw_prob=88.5, confidence=76.0,
            implied_prob=69.3, value_edge=6.7, raw_edge=19.2,
            rationale=("Away corners avg 6.34 last-5 (venue-split); "
                       "Over 3.5 @1.35."),
            market_family="corners",
            evaluated_families={
                "corners": {"selected": True, "reason": "top",
                            "combined_score": 71.98}},
            score_breakdown={"edge": 65.5, "confidence": 75.5,
                             "data": 100, "lowvar": 100, "news": 100,
                             "total": _total_new(65.5, 75.5, 100, 100, 100)},
            combined_score=_total_new(65.5, 75.5, 100, 100, 100))
        res = normalise_verdict(v, event, enrichment)
        self.assertEqual(res["problems"], [])
        self.assertAlmostEqual(v["implied_prob"], 70.3, delta=0.05)
        self.assertAlmostEqual(v["score_breakdown"]["edge"], 63.0,
                               delta=0.05)
        self.assertAlmostEqual(v["score_breakdown"]["total"],
                               _total_new(63.0, 75.5, 100, 100, 100), delta=0.05)
        self.assertAlmostEqual(v["combined_score"],
                               _total_new(63.0, 75.5, 100, 100, 100), delta=0.05)
        self.assertEqual(v["confidence"], 76.0)
        flags, _ = _arith(v)
        self.assertNotIn("SCORE_EDGE_MISMATCH", flags)


if __name__ == "__main__":
    unittest.main()
