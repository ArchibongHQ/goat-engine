#!/usr/bin/env python3
"""NE16 regression tests — bug B11: merge margin removal for overlapping
market families (Goal Bounds ranges, Double Chance).

The pre-fix goat_merge.normalise_verdict de-vigged every pick over its
market's own outcomes. That is wrong for the two overlapping families:
Goal Bounds ranges share exact totals and Double Chance outcomes overlap,
so plain de-vig rewrote every recorded implied_prob to a wrong value
(e.g. Goal Bounds 1-4 @1.28: recorded 72.3 -> 8.1; Double Chance Home or
Away @1.05: recorded 87.5 -> 43.8) and corrupted value_edge/raw_edge
with it. The fix routes normalise_verdict through the market-aware
goat_scoring.margin_removed_implied_for_market() (exact-total partition
for Goal Bounds, sum/2 overlap correction for Double Chance), falling
back to plain de-vig when the market-aware path cannot derive a value.

Market odds and verdict fields below are copied verbatim from the real
2 Dec 2026 data: events.json (sr:match:73497160, sr:match:77318094) and
regen-batch2/batch_2.json. Run standalone from this directory:

    python3 -m unittest test_ne16_merge_margin -v
    # or: python3 test_ne16_merge_margin.py
"""
import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # the patched staging goat_merge.py lives here

import goat_merge as gm  # noqa: E402

# Real Goal Bounds market, sr:match:73497160 (NK Mladost Zdralovi v
# NK Slaven Belupo), from events.json — exact totals AND ranges in one
# market entry.
GB_EVENT = {
    "eventId": "sr:match:73497160",
    "home": "NK Mladost Zdralovi", "away": "NK Slaven Belupo",
    "odds": {"markets": [
        {"name": "1X2", "outcomes": {"Home": 1.65, "Draw": 3.90, "Away": 5.20}},
        {"name": "Goal Bounds", "outcomes": {
            "0": 9.77, "0-1": 4.46, "0-2": 2.28, "0-3": 1.53, "0-4": 1.20,
            "1": 5.64, "1-2": 2.56, "1-3": 1.65, "1-4": 1.28, "1-5+": 1.02,
            "2": 3.85, "2-3": 2.10, "2-4": 1.53, "2-5+": 1.17,
            "3": 3.84, "3-4": 2.29, "3-5+": 1.56,
            "4": 4.53, "4-5+": 2.35, "5+": 4.00}},
    ]},
}

# Real Double Chance market, sr:match:77318094 (FK Jedinstvo Bijelo
# Polje v FK Berane), from events.json.
DC_EVENT = {
    "eventId": "sr:match:77318094",
    "home": "FK Jedinstvo Bijelo Polje", "away": "FK Berane",
    "odds": {"markets": [
        {"name": "1X2", "outcomes": {"Home": 1.10, "Draw": 7.10, "Away": 21.00}},
        {"name": "Double Chance", "outcomes": {
            "Home or Draw": 1.02, "Home or Away": 1.05, "Draw or Away": 4.10}},
    ]},
}


def _verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
         "league": "Test League", "kickoff_wat": "2026-12-02T15:00",
         "verdict": "SELECTION", "market": "1X2", "specifier": "",
         "outcome": "Home", "odds": 2.00, "confidence": 55.0,
         "implied_prob": 50.0, "value_edge": 5.0, "raw_edge": 5.0,
         "raw_prob": 55.0, "edge_basis": "implied",
         "rationale": "Model H 55% vs implied 50%.",
         "bookAs": {}, "flag_for_oddsportal": False,
         "market_family": "1x2", "pivoted": False,
         "evaluated_families": {
             "1x2": {"combined_score": 70.0, "selected": True},
             "totals": {"combined_score": 60.0, "selected": False}},
         }
    v.update(kw)
    return v


def _has_implied_correction(res):
    return any(": implied_prob " in c for c in res["corrections"])


class TestGoalBoundsKeepsRecordedImplied(unittest.TestCase):
    """(a) Real failing example: sr:match:73497160 Goal Bounds 1-4 @1.28,
    recorded implied 72.3, raw_prob 77.9, raw_edge 5.6. Plain de-vig
    gives 8.1; the merge must NOT rewrite the recorded values."""

    def test_plain_devig_is_wrong_here(self):
        outs, _ = gm.find_market_outcomes(GB_EVENT, {"market": "Goal Bounds",
                                                     "outcome": "1-4"})
        plain = gm.margin_removed_implied(1.28, outs)
        self.assertAlmostEqual(plain, 8.1, places=1)

    def test_implied_and_edges_unchanged(self):
        v = _verdict(eventId="sr:match:73497160",
                     home="NK Mladost Zdralovi", away="NK Slaven Belupo",
                     market="Goal Bounds", market_family="goal_bounds",
                     outcome="1-4", odds=1.28, confidence=60.9,
                     implied_prob=72.3, value_edge=-11.4, raw_prob=77.9,
                     raw_edge=5.6,
                     rationale="Goal Bounds 1-4 @ 1.28: raw 77.9% vs "
                               "margin-removed implied 72.3%.",
                     evaluated_families={
                         "goal_bounds": {"combined_score": 70.0,
                                         "selected": True},
                         "totals": {"combined_score": 60.0,
                                    "selected": False}})
        res = gm.normalise_verdict(v, GB_EVENT, None)
        self.assertEqual(res["problems"], [])
        self.assertFalse(_has_implied_correction(res),
                         "merge rewrote implied_prob: %s" % res["corrections"])
        self.assertEqual(v["implied_prob"], 72.3)
        self.assertEqual(v["raw_edge"], 5.6)      # NOT 69.8 (77.9 - 8.1)
        self.assertEqual(v["value_edge"], -11.4)  # NOT -52.8 (60.9 - 8.1)


class TestDoubleChanceKeepsRecordedImplied(unittest.TestCase):
    """(b) Real example: sr:match:77318094 Double Chance Home or Away
    @1.05, recorded implied 87.5, raw_prob 83.1, raw_edge -4.4. Plain
    de-vig gives 43.8; the merge must NOT rewrite the recorded values."""

    def test_plain_devig_is_wrong_here(self):
        outs, _ = gm.find_market_outcomes(DC_EVENT, {"market": "Double Chance",
                                                     "outcome": "Home or Away"})
        plain = gm.margin_removed_implied(1.05, outs)
        self.assertAlmostEqual(plain, 43.8, places=1)

    def test_implied_and_edges_unchanged(self):
        v = _verdict(eventId="sr:match:77318094",
                     home="FK Jedinstvo Bijelo Polje", away="FK Berane",
                     market="Double Chance", market_family="double_chance",
                     outcome="Home or Away", odds=1.05, confidence=66.1,
                     implied_prob=87.5, value_edge=-21.4, raw_prob=83.1,
                     raw_edge=-4.4, p_win=0.72, p_draw=0.17,
                     ev_value=-12.7, negative_ev=True,
                     rationale="Double Chance Home or Away @ 1.05: raw "
                               "83.1% vs margin-removed implied 87.5%.",
                     evaluated_families={
                         "double_chance": {"combined_score": 49.78,
                                           "selected": True},
                         "1x2": {"combined_score": 44.32,
                                 "selected": False}})
        res = gm.normalise_verdict(v, DC_EVENT, None)
        self.assertEqual(res["problems"], [])
        self.assertFalse(_has_implied_correction(res),
                         "merge rewrote implied_prob: %s" % res["corrections"])
        self.assertEqual(v["implied_prob"], 87.5)  # NOT 43.8
        self.assertEqual(v["raw_edge"], -4.4)
        self.assertEqual(v["value_edge"], -21.4)


class TestPlain1x2Unchanged(unittest.TestCase):
    """(c) A plain 1X2 pick normalises exactly as before: the
    market-aware path must give the same number as plain de-vig."""

    def test_market_aware_equals_plain_for_1x2(self):
        event = {"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "1X2",
             "outcomes": {"Home": 2.00, "Draw": 3.50, "Away": 4.00}}]}}
        v = _verdict()
        market, outs, why = gm.find_market_entry(event, v)
        self.assertIsNone(why)
        aware = gm._market_aware_implied(market, v, 2.00, outs)
        plain = gm.margin_removed_implied(2.00, outs)
        self.assertAlmostEqual(aware, plain, places=9)
        self.assertAlmostEqual(plain, 48.3, places=1)

    def test_1x2_verdict_unchanged(self):
        event = {"eventId": "sr:match:1", "odds": {"markets": [
            {"name": "1X2",
             "outcomes": {"Home": 2.00, "Draw": 3.50, "Away": 4.00}}]}}
        v = _verdict(implied_prob=48.3, value_edge=6.7, raw_edge=6.7)
        res = gm.normalise_verdict(v, event, None)
        self.assertEqual(res["problems"], [])
        self.assertFalse(_has_implied_correction(res))
        self.assertEqual(v["implied_prob"], 48.3)
        self.assertEqual(v["raw_edge"], 6.7)
        self.assertEqual(v["value_edge"], 6.7)


class TestGoalBoundsIncompletePartitionFallsBack(unittest.TestCase):
    """(d) A Goal Bounds market whose exact-total partition is incomplete
    in the sweep (keys '4' and '5+' missing) must fall back to plain
    de-vig without error — never fail the verdict on this."""

    def test_market_aware_returns_none(self):
        import goat_scoring as gs
        market = {"name": "Goal Bounds", "outcomes": {
            "0": 9.77, "1": 5.64, "2": 3.85, "3": 3.84,
            "1-3": 1.65, "0-2": 2.28}}
        self.assertIsNone(gs.margin_removed_implied_for_market(market, "1-3"))

    def test_fallback_to_plain_devig(self):
        event = {"eventId": "sr:match:9", "odds": {"markets": [
            {"name": "Goal Bounds", "outcomes": {
                "0": 9.77, "1": 5.64, "2": 3.85, "3": 3.84,
                "1-3": 1.65, "0-2": 2.28}}]}}
        outs, _ = gm.find_market_outcomes(
            event, {"market": "Goal Bounds", "outcome": "1-3"})
        want = round(gm.margin_removed_implied(1.65, outs), 1)
        v = _verdict(eventId="sr:match:9", market="Goal Bounds",
                     market_family="goal_bounds", outcome="1-3", odds=1.65,
                     confidence=60.0, implied_prob=99.9, raw_prob=70.0,
                     value_edge=-39.9, raw_edge=-29.9,
                     rationale="Goal Bounds 1-3 @ 1.65 (incomplete "
                               "exact-total partition in the sweep).",
                     evaluated_families={
                         "goal_bounds": {"combined_score": 70.0,
                                         "selected": True},
                         "totals": {"combined_score": 60.0,
                                    "selected": False}})
        res = gm.normalise_verdict(v, event, None)
        self.assertEqual(res["problems"], [])
        self.assertTrue(_has_implied_correction(res),
                        "expected a fallback correction to plain de-vig, "
                        "got: %s" % res["corrections"])
        self.assertEqual(v["implied_prob"], want)
        self.assertEqual(v["raw_edge"], round(70.0 - want, 1))


class TestFindMarketEntryContract(unittest.TestCase):
    """find_market_entry returns the entry + outcomes; the old
    find_market_outcomes wrapper keeps its (outcomes, why) contract."""

    def test_entry_and_outcomes_agree(self):
        v = {"market": "Goal Bounds", "outcome": "1-4", "odds": 1.28}
        market, outs, why = gm.find_market_entry(GB_EVENT, v)
        self.assertIsNone(why)
        self.assertEqual(market["name"], "Goal Bounds")
        self.assertEqual(outs["1-4"], 1.28)
        outs2, why2 = gm.find_market_outcomes(GB_EVENT, v)
        self.assertIsNone(why2)
        self.assertEqual(outs2, outs)

    def test_missing_market_still_reports(self):
        v = {"market": "No Such Market", "outcome": "Home"}
        market, outs, why = gm.find_market_entry(GB_EVENT, v)
        self.assertIsNone(market)
        self.assertIsNone(outs)
        self.assertIn("not in the sweep inventory", why)
        outs2, why2 = gm.find_market_outcomes(GB_EVENT, v)
        self.assertIsNone(outs2)
        self.assertEqual(why2, why)


class TestBatch2AllGbDcPicks(unittest.TestCase):
    """(e) Sweep check on the real regen batch-2 data: all 25 Goal
    Bounds / Double Chance picks keep their recorded implied_prob
    (within TOL_IMPLIED) through normalise_verdict on the real sweep.
    Skipped when the run-folder files are not present."""

    EVENTS_PATH = os.environ.get(
        "GOAT_NE16_EVENTS",
        "/home/hatch/workspace/daily-runs/2026-12-02/events.json")
    BATCH2_PATH = os.environ.get(
        "GOAT_NE16_BATCH2",
        "/home/hatch/workspace/daily-runs/2026-12-02/builds/"
        "neural-engine/regen-batch2/batch_2.json")

    def test_all_25_keep_recorded_implied(self):
        if not (os.path.exists(self.EVENTS_PATH)
                and os.path.exists(self.BATCH2_PATH)):
            self.skipTest("real run files not present")
        with open(self.EVENTS_PATH, encoding="utf-8") as f:
            events_doc = json.load(f)
        ev_list = (events_doc if isinstance(events_doc, list)
                   else events_doc.get("events", []))
        by_id = {e["eventId"]: e for e in ev_list}
        with open(self.BATCH2_PATH, encoding="utf-8") as f:
            b2 = json.load(f)
        verdicts = b2 if isinstance(b2, list) else b2.get("verdicts", [])
        picks = [v for v in verdicts
                 if "Goal Bounds" in (v.get("market") or "")
                 or "Double Chance" in (v.get("market") or "")]
        self.assertEqual(len(picks), 25)
        bad = []
        for v in picks:
            vv = copy.deepcopy(v)
            res = gm.normalise_verdict(vv, by_id.get(vv["eventId"]), None)
            if _has_implied_correction(res) or abs(
                    vv["implied_prob"] - v["implied_prob"]) > gm.TOL_IMPLIED:
                bad.append((v["eventId"], v["market"], v["outcome"],
                            v["implied_prob"], vv["implied_prob"],
                            res["corrections"]))
            if any("margin-remove" in p for p in res["problems"]):
                bad.append((v["eventId"], "PROBLEM", res["problems"]))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
