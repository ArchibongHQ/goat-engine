#!/usr/bin/env python3
"""B3 shadow log (option A prep, 14 Dec 2026): record-only logging
of would-be swaps clause (B3) blocks. B3 stays; no action changes.
Schema b3_shadow/2 (writer fix): every row is a complete pair --
blocked target vs shipped leg (winner on SWAP, original on
KEEP_LABELLED), settlement halves for both legs.

Run targeted only:
  cd files && python3 -m unittest tests.test_b3_shadow_log -v
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from engine import goal_verifier as gv

EVENT = {"odds": {"markets": [
    {"id": "1", "name": "1X2", "specifier": "",
     "outcomes": {"Home": 1.50, "Draw": 4.00, "Away": 7.00}}]}}
AUDIT_FAIL = {"verdict": "NOT_SUPPORTED"}


def verdict(**kw):
    v = {"eventId": "sr:match:9001", "home": "Alpha FC",
         "away": "Beta FC", "league": "Test League",
         "kickoff_wat": "2026-12-14 20:00",
         "market": "Over/Under", "outcome": "Over 2.5",
         "market_id": "18", "specifier": "total=2.5",
         "confidence": 60.0, "odds": 2.0}
    v.update(kw)
    return v


def dnb_target(**kw):
    # DNB Home @1.05 vs the EVENT 1X2: rule-25 EV about -9.2 pts,
    # chat 88.8 vs engine 60.0 -- clears (C), blocked only by (B3).
    t = {"market": "Draw No Bet", "outcome": "Home", "specifier": "",
         "odds": 1.05, "family": "draw_no_bet", "market_id": "11",
         "probability": 0.85, "implied_prob": 80.0, "edge": -9.2,
         "confidence": 85.0, "combined_score": 50.0}
    t.update(kw)
    return t


def decide(cands, sink, event=EVENT, v=None):
    return gv.decide_goal_action(
        v or verdict(), AUDIT_FAIL, None, cands, event=event,
        b3_shadow_sink=sink)


def assert_pair_complete(case, rec):
    """The decision bar's pair: both legs fully identified, both
    settlement halves present. Fake-row proof for KEEP and SWAP."""
    case.assertEqual(rec["schema"], "b3_shadow/2")
    case.assertTrue(rec["event_id"])
    case.assertIsNotNone(rec["chat_gain_pts"])
    case.assertIsNotNone(rec["rule25_ev_pts"])
    for leg_name in ("target", "shipped"):
        leg = rec[leg_name]
        case.assertIsNotNone(leg, leg_name)
        for field in ("market", "outcome", "specifier",
                      "market_id", "family", "implied_prob", "edge"):
            case.assertIn(field, leg, (leg_name, field))
        for field in ("market", "outcome", "specifier",
                      "market_id", "family"):
            case.assertIn(field, leg, (leg_name, field))
            case.assertIsNotNone(leg[field], (leg_name, field))
        case.assertGreater(leg["odds"], 1.0, leg_name)
        case.assertIsNotNone(leg["chat"], leg_name)
    settle = rec["settlement"]
    case.assertEqual(settle["status"], "pending")
    for half in ("blocked", "shipped"):
        case.assertEqual(
            set(settle[half]),
            {"result", "closing_odds", "closing_implied_prob"}, half)
        case.assertIsNone(settle[half]["result"], half)
        case.assertIsNone(settle[half]["closing_odds"], half)
        case.assertIsNone(settle[half]["closing_implied_prob"], half)


class TestB3ShadowRecord(unittest.TestCase):
    def test_blocked_dnb_recorded_action_unchanged(self):
        sink = []
        action, target, _trig, _reason = decide([dnb_target()], sink)
        self.assertEqual(action, "KEEP_LABELLED")  # B3 still blocks
        self.assertIsNone(target)
        self.assertEqual(len(sink), 1)
        rec = sink[0]
        self.assertTrue(rec["record_only"])
        self.assertFalse(rec["decides"])
        self.assertEqual(rec["clause"], "B3")
        self.assertEqual(rec["family"], "draw_no_bet")
        self.assertEqual(rec["event_id"], "sr:match:9001")
        self.assertEqual(rec["kickoff_wat"], "2026-12-14 20:00")
        self.assertEqual(rec["target"]["market"], "Draw No Bet")
        self.assertEqual(rec["target"]["odds"], 1.05)
        self.assertGreater(rec["chat_gain_pts"], 2.0)
        self.assertLess(rec["rule25_ev_pts"], 0)
        self.assertEqual(rec["action_taken"], "KEEP_LABELLED")
        self.assertTrue(rec["would_have_swapped"])
        self.assertEqual(rec["settlement"]["status"], "pending")
        self.assertNotIn("result", rec["settlement"])  # /2: per-leg
        self.assertNotIn("closing_odds", rec["settlement"])
        # KEEP_LABELLED: shipped leg is the original pick, copied.
        self.assertEqual(rec["shipped"]["market"], "Over/Under")
        self.assertEqual(rec["shipped"]["outcome"], "Over 2.5")
        self.assertEqual(rec["shipped"]["odds"], 2.0)
        self.assertEqual(rec["shipped"]["chat"],
                         rec["original"]["chat"])
        self.assertIsNot(rec["shipped"], rec["original"])
        assert_pair_complete(self, rec)

    def test_blocked_double_chance_recorded(self):
        sink = []
        dc = dnb_target(market="Double Chance", outcome="Home or Draw",
                        family="double_chance", market_id="10")
        self.assertLess(gv._rule25_ev(dc, EVENT), 0)
        action, _t, _trig, _r = decide([dc], sink)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertEqual([r["family"] for r in sink],
                         ["double_chance"])
        assert_pair_complete(self, sink[0])

    def test_no_sink_default_records_nothing_and_same_action(self):
        action, target, _trig, _r = gv.decide_goal_action(
            verdict(), AUDIT_FAIL, None, [dnb_target()], event=EVENT)
        self.assertEqual((action, target), ("KEEP_LABELLED", None))

    def test_gain_at_or_below_bar_not_recorded(self):
        sink = []
        # chat barely above engine: clause (C) blocks it anyway.
        weak = dnb_target(probability=0.55, implied_prob=50.0)
        self.assertFalse(gv.swap_gain_ok(
            gv.chat_for_candidate(weak, verdict(), EVENT), 60.0))
        decide([weak], sink)
        self.assertEqual(sink, [])

    def test_unverifiable_ev_not_recorded_still_blocked(self):
        sink = []
        action, _t, _trig, _r = decide([dnb_target()], sink, event=None)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertEqual(sink, [])  # fail-close, not the B3 question

    def test_other_b_failure_too_not_recorded(self):
        sink = []
        decide([dnb_target(specifier=None)], sink)
        self.assertEqual(sink, [])  # removing B3 alone would not swap

    def test_positive_ev_target_swaps_and_records_nothing(self):
        sink = []
        good = dnb_target(odds=1.60)
        self.assertGreaterEqual(gv._rule25_ev(good, EVENT), 0)
        action, target, _trig, _r = decide([good], sink)
        self.assertEqual(action, "SWAP")
        self.assertIs(target, good)
        self.assertEqual(sink, [])

    def test_would_have_swapped_vs_shipped_winner(self):
        winner = {"market": "1X2", "outcome": "Home", "market_id": "1",
                  "specifier": "", "odds": 1.40, "probability": 0.70,
                  "implied_prob": 65.0, "edge": 0.0, "family": "1x2",
                  "confidence": 70.0, "combined_score": 50.0}
        sink = []
        action, target, _trig, _r = decide([dnb_target(), winner], sink)
        self.assertEqual(action, "SWAP")
        self.assertIs(target, winner)
        self.assertEqual(len(sink), 1)
        # Blocked gain (~28.8) beats the shipped winner's gain.
        self.assertTrue(sink[0]["would_have_swapped"])
        self.assertLess(sink[0]["winner_chat_gain_pts"],
                        sink[0]["chat_gain_pts"])
        # SWAP: shipped leg is the winner, not the original.
        shipped = sink[0]["shipped"]
        self.assertEqual(shipped["market"], "1X2")
        self.assertEqual(shipped["outcome"], "Home")
        self.assertEqual(shipped["odds"], 1.40)
        self.assertEqual(shipped["market_id"], "1")
        self.assertEqual(shipped["implied_prob"], 65.0)
        self.assertEqual(shipped["chat"], winner["chat"])
        self.assertNotEqual(shipped["market"],
                            sink[0]["original"]["market"])
        assert_pair_complete(self, sink[0])

    def test_under_pivot_block_recorded(self):
        sink = []
        v = verdict(outcome="Under 2.5", market_family="totals")
        action, _t, trigger, _r = decide([dnb_target()], sink, v=v)
        self.assertEqual((action, trigger), ("KEEP_LABELLED", "S5"))
        self.assertEqual(len(sink), 1)
        self.assertTrue(sink[0]["under_pivot"])


class TestB3ShadowFinalize(unittest.TestCase):
    def _swap_sink(self):
        winner = {"market": "1X2", "outcome": "Home", "market_id": "1",
                  "specifier": "", "odds": 1.40, "probability": 0.70,
                  "implied_prob": 65.0, "edge": 0.0, "family": "1x2",
                  "confidence": 70.0, "combined_score": 50.0}
        sink = []
        action, target, _t, _r = decide([dnb_target(), winner], sink)
        self.assertEqual(action, "SWAP")
        return sink, target

    def test_reverted_swap_restamps_shipped_to_original(self):
        # Target-audit / pool gate reverts: original shipped.
        sink, _target = self._swap_sink()
        would = sink[0]["would_have_swapped"]
        gv._finalize_b3_shadow(sink, "KEEP_LABELLED", None)
        rec = sink[0]
        self.assertEqual(rec["action_taken"], "KEEP_LABELLED")
        self.assertTrue(rec["swap_reverted"])
        self.assertEqual(rec["shipped"]["market"], "Over/Under")
        self.assertEqual(rec["shipped"]["odds"], 2.0)
        # Ranking counterfactual untouched by the revert.
        self.assertEqual(rec["would_have_swapped"], would)
        assert_pair_complete(self, rec)

    def test_confirmed_swap_finalize_keeps_winner(self):
        sink, target = self._swap_sink()
        gv._finalize_b3_shadow(sink, "SWAP", target)
        rec = sink[0]
        self.assertEqual(rec["action_taken"], "SWAP")
        self.assertFalse(rec["swap_reverted"])
        self.assertEqual(rec["shipped"]["market"], "1X2")
        self.assertEqual(rec["shipped"]["chat"], target["chat"])
        assert_pair_complete(self, rec)


class TestB3ShadowKillSwitchAndFailOpen(unittest.TestCase):
    def test_kill_switch_records_nothing(self):
        sink = []
        with mock.patch.dict(os.environ, {"GOAT_B3_SHADOW": "0"}):
            action, _t, _trig, _r = decide([dnb_target()], sink)
            self.assertFalse(gv.b3_shadow_enabled())
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertEqual(sink, [])

    def test_raising_sink_never_changes_action(self):
        def boom(_rec):
            raise RuntimeError("sink down")
        action, target, _trig, _r = decide([dnb_target()], boom)
        self.assertEqual((action, target), ("KEEP_LABELLED", None))


class TestB3ShadowWriter(unittest.TestCase):
    def _records(self):
        sink = []
        decide([dnb_target()], sink)
        return sink

    def test_write_header_rows_and_overwrite(self):
        records = self._records()
        with tempfile.TemporaryDirectory() as tmp:
            path = gv.write_b3_shadow_log(
                records, tmp, "2026-12-14", timestamp="2026-12-14T08:00")
            self.assertEqual(os.path.basename(path),
                             "b3_shadow_2026-12-14.jsonl")
            gv.write_b3_shadow_log(records, tmp, "2026-12-14",
                                   timestamp="2026-12-14T08:05")
            with open(path) as fh:
                lines = [json.loads(x) for x in fh]
        self.assertEqual(len(lines), 2)  # header + 1 row, no append
        self.assertEqual(lines[0]["kind"], "b3_shadow")
        self.assertEqual(lines[0]["schema"], "b3_shadow/2")
        self.assertEqual(lines[0]["rows"], 1)
        self.assertEqual(lines[1]["schema"], "b3_shadow/2")
        self.assertEqual(lines[1]["run_date"], "2026-12-14")
        self.assertEqual(lines[1]["settlement"]["status"], "pending")
        assert_pair_complete(self, lines[1])

    def test_early_prefix_and_empty_and_kill_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(gv.write_b3_shadow_log(
                [], tmp, "2026-12-14"))
            path = gv.write_b3_shadow_log(
                self._records(), tmp, "2026-12-14", prefix="early_")
            self.assertEqual(os.path.basename(path),
                             "early_b3_shadow_2026-12-14.jsonl")
            with mock.patch.dict(os.environ, {"GOAT_B3_SHADOW": "off"}):
                self.assertIsNone(gv.write_b3_shadow_log(
                    self._records(), tmp, "2026-12-14"))

    def test_write_failure_is_fail_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope", "deeper")
            self.assertIsNone(gv.write_b3_shadow_log(
                self._records(), missing, "2026-12-14"))


if __name__ == "__main__":
    unittest.main()
