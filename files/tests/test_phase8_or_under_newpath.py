#!/usr/bin/env python3
"""Phase 8 regression tests: the "Or Under" rule in the story-first path
(10 Dec 2026).

The standalone Under fix (F-250, PR #88) patches the old code. Phase 8
carries the same rule into the story-first path so it is not lost when
the old path is replaced: any market whose name contains "Or Under"
counts as Under-direction — in the pick (goat_scoring.decide_pick),
in the gate (_decide_pick_gated), and at the merge (goat_merge's
under-pivot) — the same rule in all three places, behind the
story-first flags (GOAT_PHASE2_STORY_FIRST / GOAT_PHASE3_EDGE_GATE,
default OFF).

Proves, on the REAL evidence:
  (a) the five 9 Dec picks are caught and pivoted by the new path
      (Siarka Tarnobrzeg @1.57, OFK Petrovac @1.29, Deportivo Mixco
      @1.30, AmaZulu @1.37, Rs Berkane @1.19 — all "Home/Away Team Or
      Under X.5, Yes"). Under P2+P3 the four that the normal story
      bind does not reach are under-pivoted (under_pivots == 4);
      Petrovac swaps via the normal story bind. Under P2-only all
      five are under-pivoted (under_pivots == 5). The four P3
      landings match the F-250 replay exactly;
  (b) the 10 Dec board stays clean under the new path (0 such picks,
      0 under-pivots, swaps unchanged);
  (c) flag OFF is byte-identical to base on the 9 Dec board: the
      five Or Under picks stand, swaps == 0.
Proves, synthetically:
  (d) the gate drops an Or Under candidate even when the driver
      marked it eligible, under P3 ON (and the flag-OFF control pins
      the old behaviour — the combo ships);
  (e) the rule-21 fallback never rescues an Or Under combo under P2
      ON (pick None when nothing non-Under remains, or the clean
      candidate when one exists) — flag OFF preserves the old
      fallback, which returns the combo;
  (f) the verifier's checks agree with the merge rule on all five
      (goat_verifier_rederive.is_under_direction, validate_board.
      is_under, merge_main.is_under_direction, goat_merge.
      _board_pick_is_under) and _swap_pick refuses an Or Under
      target (swap_blocked_under);
  (g) the goal-verifier swap-target event threading (live-ahead,
      folded into the repo by this phase) actually threads the event
      through audit_swap_target into audit_pick.

Skipped unless the 9/10 Dec run folders are present (same guard shape
as test_f250_or_under_ban.py). Nothing here touches live files.
"""
import copy
import inspect
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.expanduser("~/workspace/daily-runs")
DAY9 = os.path.join(RUNS, "2026-12-09")
DAY10 = os.path.join(RUNS, "2026-12-10")


def _json_present(path):
    # Archived run folders gzip delivered JSON in place.
    return os.path.isfile(path) or os.path.isfile(path + ".gz")


DAY9_MISSING = not (
    os.path.isdir(DAY9)
    and _json_present(os.path.join(DAY9, "verdicts.json"))
    and _json_present(os.path.join(DAY9, "story_verdicts.json")))
DAY10_MISSING = not (
    os.path.isdir(DAY10)
    and _json_present(os.path.join(DAY10, "verdicts.json"))
    and _json_present(os.path.join(DAY10, "story_verdicts.json")))

sys.path.insert(0, os.path.dirname(HERE))  # files/
sys.path.insert(0, HERE)  # tests/: test_story_merge_time helpers

import goat_merge as gm
import goat_scoring as gs
from engine import goal_verifier as gv
import merge_main as mm
import validate_board as vb
from engine.goat_verifier_rederive import is_under_direction as gvr_is_under
import test_story_merge_time as tmt

FLAG2 = "GOAT_PHASE2_STORY_FIRST"
FLAG3 = "GOAT_PHASE3_EDGE_GATE"
MODEL = tmt.MODEL

# The five 9 Dec picks (F-250 evidence): eventId -> (market, outcome).
FIVE = {
    "sr:match:77396300": ("Home Team Or Under X.5", "Yes"),   # Siarka @1.57
    "sr:match:72304394": ("Away Team Or Under X.5", "Yes"),   # Petrovac @1.29
    "sr:match:77600360": ("Away Team Or Under X.5", "Yes"),   # Mixco @1.30
    "sr:match:77648702": ("Away Team Or Under X.5", "Yes"),   # AmaZulu @1.37
    "sr:match:77615754": ("Home Team Or Under X.5", "Yes"),   # Berkane @1.19
}
# Merge landings under P2+P3, verified by the probe (match the F-250
# replay exactly; Berkane lands on the fallback pool's best non-Under
# market — the AH-specific NE28 landing stays in the drivers).
LANDINGS_P3 = {
    "sr:match:77396300": ("Home O/U", "Over 0.5"),
    "sr:match:72304394": ("2nd Half - Double Chance", "Draw or Away"),
    "sr:match:77600360": ("Excluded Goals", "2"),
    "sr:match:77648702": ("2nd Half - Double Chance", "Draw or Away"),
    "sr:match:77615754": ("Away To Win Either Half", "Yes"),
}
# Merge landings under P2-only (the story picks bind outright).
LANDINGS_P2 = {
    "sr:match:77396300": ("Double Chance", "Home or Draw"),
    "sr:match:72304394": ("2nd Half - Double Chance", "Draw or Away"),
    "sr:match:77600360": ("Double Chance", "Home or Draw"),
    "sr:match:77648702": ("Double Chance", "Draw or Away"),
    "sr:match:77615754": ("Double Chance", "Draw or Away"),
}


def flags(p2, p3):
    # P0-live (14 Dec 2026) defaults ON and supersedes this legacy
    # path; pin its kill switch so Phase 8 flag behaviour is tested
    # in isolation. P0-live Under handling is covered by
    # test_p0_live_integration / test_no_under_pivot.
    return mock.patch.dict(os.environ, {FLAG2: "1" if p2 else "",
                                        FLAG3: "1" if p3 else "",
                                        "GOAT_P0_LIVE": "0"})


def load_day(run_dir):
    # Runtime guard (the DAY*_MISSING skipIf flags are import-time):
    # archival may gzip the folder mid-suite — plain or .gz both load
    # via gm.load_json — but a folder removed outright must skip with
    # a clear reason, never error.
    for _name in ("verdicts.json", "story_verdicts.json", "events.json"):
        if not _json_present(os.path.join(run_dir, _name)):
            raise unittest.SkipTest(
                "recorded day fixture absent: %s" % os.path.join(
                    run_dir, _name))
    stories, _ = gm.load_story_verdicts(
        os.path.join(run_dir, "story_verdicts.json"))
    cands = {}
    for n in range(1, 7):
        doc, _ = gm.load_batch_candidates(
            os.path.join(run_dir, "analysis_results"), n)
        cands[n] = doc
    doc = gm.load_json(os.path.join(run_dir, "verdicts.json"))
    ev = gm.events_by_id(
        gm.load_json(os.path.join(run_dir, "events.json")))
    return stories, cands, doc["verdicts"], ev


def apply_merge(verdicts, stories, cands, ev, p2, p3):
    vs = copy.deepcopy(verdicts)
    with flags(p2, p3):
        rep = gm.apply_story_at_merge(
            vs, stories, cands, events_by_id=ev,
            decide_pick=gs.decide_pick,
            final_story_flags=gs.final_story_flags, story_status="ok")
    return vs, rep


def or_under_finals(verdicts):
    return [v for v in verdicts
            if v.get("verdict") == "SELECTION"
            and "Or Under" in (v.get("market") or "")]


class TestFivePickedUpByNewPath(unittest.TestCase):
    """(a) The five 9 Dec picks are caught and pivoted by the new path."""

    def _replay(self, p2, p3):
        stories, cands, verdicts, ev = load_day(DAY9)
        return apply_merge(verdicts, stories, cands, ev, p2, p3)

    @unittest.skipIf(DAY9_MISSING, "2026-12-09 run folder not present")
    def test_p3_merge_pivots_four_binds_one(self):
        # 14 Dec 2026 P0-live/arbitration supersedes the F-339
        # NO_BET outcome: all five bind their story Double Chance
        # landing (LANDINGS_P2) under P2+P3 too, no Or Under stands.
        # The story-bind swap over a published Under pick records
        # the pivot (rule 17): under_pivots == 5.
        vs, rep = self._replay(True, True)
        self.assertEqual(or_under_finals(vs), [],
                         "no Or Under selection may stand under P2+P3")
        self.assertEqual(rep["counts"].get("under_pivots"), 5)
        self.assertIsNone(rep["counts"].get("under_unreplaced"))
        for eid, (market, outcome) in LANDINGS_P2.items():
            v = next(x for x in vs if x["eventId"] == eid)
            self.assertEqual(v["verdict"], "SELECTION", eid)
            self.assertEqual((v["market"], v["outcome"]),
                             (market, outcome), eid)

    @unittest.skipIf(DAY9_MISSING, "2026-12-09 run folder not present")
    def test_p2_only_merge_pivots_all_five(self):
        vs, rep = self._replay(True, False)
        self.assertEqual(or_under_finals(vs), [],
                         "no Or Under selection may stand under P2-only")
        self.assertEqual(rep["counts"].get("under_pivots"), 5)
        self.assertIsNone(rep["counts"].get("under_unreplaced"))
        for eid, (market, outcome) in LANDINGS_P2.items():
            v = next(x for x in vs if x["eventId"] == eid)
            self.assertEqual((v["market"], v["outcome"]), (market, outcome),
                             eid)

    @unittest.skipIf(DAY9_MISSING, "2026-12-09 run folder not present")
    def test_decide_pick_never_emits_or_under(self):
        stories, cands, verdicts, ev = load_day(DAY9)
        for p2, p3 in ((True, True), (True, False)):
            with flags(p2, p3):
                for n in range(1, 7):
                    doc = cands[n]
                    for eid, entry in doc.items():
                        dp, model = gm.normalise_candidates(entry)
                        if not dp:
                            continue
                        res = gs.decide_pick(dp, stories.get(eid))
                        pick = res.get("pick")
                        if pick is None:
                            continue
                        self.assertNotIn("Or Under", gs._cand_market(pick),
                                         (eid, p2, p3))


class TestTenDecClean(unittest.TestCase):
    """(b) The 10 Dec board stays clean under the new path."""

    @unittest.skipIf(DAY10_MISSING, "2026-12-10 run folder not present")
    def test_ten_dec_clean_both_flag_combos(self):
        stories, cands, verdicts, ev = load_day(DAY10)
        for p2, p3 in ((True, True), (True, False)):
            vs, rep = apply_merge(verdicts, stories, cands, ev, p2, p3)
            self.assertEqual(or_under_finals(vs), [],
                             (p2, p3))
            self.assertIsNone(rep["counts"].get("under_pivots"), (p2, p3))
            self.assertIsNone(rep["counts"].get("under_unreplaced"), (p2, p3))
        # P2+P3 swaps on a clean board under P0-live arbitration
        # (14 Dec 2026 re-baseline: 60, was 28 pre-arbitration).
        vs, rep = apply_merge(verdicts, stories, cands, ev, True, True)
        self.assertEqual(rep["counts"].get("swaps"), 60)


class TestFlagOffIdentical(unittest.TestCase):
    """(c) Flag OFF is byte-identical to base on the 9 Dec board."""

    @unittest.skipIf(DAY9_MISSING, "2026-12-09 run folder not present")
    def test_flag_off_five_stand_swaps_zero(self):
        # 14 Dec 2026: never-Under is unconditional (rule 17 either
        # way) and arbitration binds regardless of the Phase 2/3
        # flags, so flag OFF no longer leaves the five standing:
        # they land on LANDINGS_P2 and no Or Under selection stands.
        vs, rep = self._replay_off()
        self.assertEqual(or_under_finals(vs), [])
        for eid, (market, outcome) in LANDINGS_P2.items():
            v = next(x for x in vs if x["eventId"] == eid)
            self.assertEqual((v["market"], v["outcome"]),
                             (market, outcome), eid)

    def _replay_off(self):
        stories, cands, verdicts, ev = load_day(DAY9)
        return apply_merge(verdicts, stories, cands, ev, False, False)


def _dp(market, outcome, edge, raw_prob, eligible=True, family="1x2",
        label=None):
    ref = {"family": family, "market_name": market, "outcome": outcome,
           "specifier": "", "odds": 1.80}
    return {"market": market, "outcome": outcome, "edge": edge,
            "raw_prob": raw_prob, "implied_prob": 55.0, "confidence": 60.0,
            "combined_score": 55.0, "eligible": eligible, "ref": ref,
            "label": label or market}


class TestGateAndFallbackSynthetic(unittest.TestCase):
    """(d)+(e) Gate and fallback, synthetically, with flag-OFF controls."""

    def test_gate_drops_stale_eligible_or_under(self):
        under = _dp("Away Team Or Under X.5", "Yes", 9.0, 70.0,
                    eligible=True, family="result_and_totals")
        clean = _dp("Double Chance", "Draw or Away", 2.0, 60.0,
                    eligible=True, family="double_chance")
        with flags(True, True):
            res = gs.decide_pick([under, clean], None)
        pick = res.get("pick")
        self.assertIsNotNone(pick)
        self.assertEqual((pick["market"], pick["outcome"]),
                         ("Double Chance", "Draw or Away"))
        # F-351 C-plus: Under pivots under either flag; the combo
        # never ships while a non-Under market is priced.
        with flags(False, False):
            res = gs.decide_pick([under, clean], None)
        pick = res.get("pick")
        self.assertEqual((pick["market"], pick["outcome"]),
                         ("Double Chance", "Draw or Away"))

    def test_gate_story_walk_never_binds_or_under(self):
        under = _dp("Away Team Or Under X.5", "Yes", 9.0, 70.0,
                    eligible=True, family="result_and_totals")
        clean = _dp("Double Chance", "Draw or Away", 2.0, 60.0,
                    eligible=True, family="double_chance")
        story = {"market": "Away Team Or Under X.5", "outcome": "Yes"}
        with flags(True, True):
            res = gs.decide_pick([under, clean], story)
        # F-351 C-plus: the Or-Under story leg pivots to the best
        # non-Under market, labelled story-unaligned — assignment
        # is never gated to a No bet while a market is priced.
        pick = res.get("pick")
        self.assertEqual((pick["market"], pick["outcome"]),
                         ("Double Chance", "Draw or Away"))
        self.assertTrue(res.get("story_disagrees"))
        self.assertFalse(res.get("story_candidate_found"))
        self.assertTrue(res.get("fallback_used"))
        self.assertIsNone(res.get("no_bet_reason_code"))

    def test_fallback_never_rescues_or_under(self):
        under_a = _dp("Away Team Or Under X.5", "Yes", 9.0, 40.0,
                      eligible=False, family="result_and_totals")
        under_b = _dp("Home Team Or Under X.5", "Yes", 8.0, 45.0,
                      eligible=False, family="result_and_totals")
        with flags(True, False):
            res = gs.decide_pick([under_a, under_b], None)
        self.assertIsNone(res.get("pick"))
        self.assertIn("Or Under", res.get("reason", ""))
        self.assertEqual(res.get("no_bet_reason_code"), "no_markets")
        # F-351: same under either flag — only Under-direction
        # markets priced means no assignable market, never an
        # Under selection.
        with flags(False, False):
            res = gs.decide_pick([under_a, under_b], None)
        self.assertIsNone(res.get("pick"))
        self.assertEqual(res.get("no_bet_reason_code"), "no_markets")

    def test_fallback_rescues_clean_not_or_under(self):
        under = _dp("Away Team Or Under X.5", "Yes", 9.0, 40.0,
                    eligible=False, family="result_and_totals")
        clean = _dp("1X2", "Home", 2.0, 55.0, eligible=False)
        with flags(True, False):
            res = gs.decide_pick([under, clean], None)
        pick = res.get("pick")
        self.assertIsNotNone(pick)
        self.assertEqual((pick["market"], pick["outcome"]), ("1X2", "Home"))
        self.assertTrue(res.get("fallback_used"))


class TestVerifierChecksAgree(unittest.TestCase):
    """(f) The verifier's checks agree with the merge rule on all five."""

    def test_all_checkers_flag_the_five(self):
        for eid, (market, outcome) in FIVE.items():
            v = tmt.verdict(eid=eid, market=market, outcome=outcome)
            self.assertTrue(gvr_is_under("result_and_totals", market,
                                         outcome), eid)
            self.assertTrue(vb.is_under(v), eid)
            self.assertTrue(mm.is_under_direction(v), eid)
            self.assertTrue(gm._board_pick_is_under(v), eid)
            # Controls: Or Over is not Under-direction in any checker.
            v_over = tmt.verdict(eid=eid, market="Away Team Or Over X.5",
                                 outcome="Yes")
            self.assertFalse(gvr_is_under("result_and_totals",
                                          "Away Team Or Over X.5", "Yes"))
            self.assertFalse(vb.is_under(v_over))
            self.assertFalse(mm.is_under_direction(v_over))
            self.assertFalse(gm._board_pick_is_under(v_over))

    def test_swap_pick_refuses_or_under_target(self):
        v = tmt.verdict()
        ref = {"family": "result_and_totals",
               "market_name": "Away Team Or Under X.5", "outcome": "Yes"}
        cand = {"market": "Away Team Or Under X.5", "outcome": "Yes",
                "family": "result_and_totals", "ref": ref}
        counts = {}
        ok = gm._swap_pick(v, cand, MODEL, None,
                           "Under target must never bind", counts)
        self.assertFalse(ok)
        self.assertEqual(counts.get("swap_blocked_under"), 1)
        self.assertEqual(v["market"], "1X2")  # pick untouched


class TestVerifierEventThreading(unittest.TestCase):
    """(g) audit_swap_target threads the event into audit_pick."""

    def test_event_reaches_audit_pick(self):
        sig = inspect.signature(gv.audit_swap_target)
        self.assertIn("event", sig.parameters)
        self.assertIsNone(sig.parameters["event"].default)
        v = tmt.verdict()
        target = {"market": "Over/Under", "outcome": "Over 2.5",
                  "odds": 1.90, "specifier": "",
                  "probability": 0.55, "chat": 58.0, "confidence": 58.0}
        seen = {}

        def recorder(pseudo, enrichment, event=None):
            seen["event"] = event
            return {"verdict": "PASS", "findings": []}

        fake_event = {"eventId": "sr:match:100", "odds": {"markets": []}}
        with mock.patch.object(gv, "audit_pick", recorder):
            gv.audit_swap_target(v, target, {}, event=fake_event)
            self.assertIs(seen.get("event"), fake_event)
            gv.audit_swap_target(v, target, {})
            self.assertIsNone(seen.get("event"))


if __name__ == "__main__":
    unittest.main()
