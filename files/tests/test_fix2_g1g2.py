#!/usr/bin/env python3
"""Tests for the G1a pivot-fallback value floor (review round 2, 5 Dec 2026).

The rule-18 pivot fallback landing must clear the D-a slip value floor
on its CALIBRATED edge: PIVOT_FALLBACK_VALUE_FLOOR = -5.0, defined once
in goat_scoring.py and used in all three drivers. Run 2 landed 7 pivots
on 1.01-1.05 lines with calibrated edges -5.6 to -14.9; the floor blocks
each of those landings.

How these tests reach the code: the pivot blocks are inline in the
drivers' per-fixture loops (not callable functions), and the drivers
execute a full batch on import, so the fallback cannot be invoked
through the drivers directly. The behavioural tests below run through a
small harness that reproduces the filter logic EXACTLY as written in
each driver (same pool predicate, same calibrated-edge accessor, same
>= floor comparison, same combined-score sort within the filtered
pool, same blocked-record shape), driven by the REAL constant imported
from the staging goat_scoring module by explicit file path. The
source-pin test ties the harness to the driver text: it fails if any
driver's filter expression, combined-score sort/max, blocked reason,
or blocked-record key set drifts from what the harness reproduces.
"""
import importlib.util
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

# Load the REAL staging goat_scoring by explicit path (staging-first:
# a bare `import goat_scoring` can resolve to the live files dir).
_spec = importlib.util.spec_from_file_location(
    "goat_scoring_fix2", os.path.join(STAGE, "goat_scoring.py"))
gs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gs)


def _read(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


# --- harnesses: the fallback logic exactly as written in each driver ---

def _batch4_fallback(scored, pick):
    """Mirror of analyse_batch4.py rule-18 fallback (G1a)."""
    alt = [c for c in scored
           if c["not_lose"] >= 0.50
           and c["family"] != "asian_handicap"]
    alt_ok = [c for c in alt
              if c["score"]["value_edge"] >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
    if alt_ok:
        # Phase 7 (10 Dec 2026): flag ON ranks by calibrated edge
        # (raw not-lose as tie-break), flag OFF keeps the combined
        # score — exactly the conditional sort in analyse_batch4.py.
        alt_ok.sort(key=lambda c: ((c["score"]["value_edge"],
                                    c["not_lose"])
                                   if gs.phase7_objective() else
                                   c["score"]["total"]), reverse=True)
        return alt_ok[0], True, None
    if alt:
        _blocked = max(alt, key=lambda c: ((c["score"]["value_edge"],
                                            c["not_lose"])
                                           if gs.phase7_objective() else
                                           c["score"]["total"]))
        return pick, False, {
            "pivot_blocked": True,
            "blocked_reason": "fallback_below_floor",
            "blocked_candidate": {
                "label": _blocked["label"],
                "odds": _blocked["odds"],
                "value_edge": round(_blocked["score"]["value_edge"], 1),
            },
        }
    return pick, False, None


def _batch5_fallback(sel, pick_c):
    """Mirror of build_batch5.py rule-18 fallback (G1a)."""
    alt = [c for c in sel
           if c["direction"] != "under" and c["raw_pct"] >= 50.0
           and not (" Or " in (c.get("market") or "")
                    and c.get("outcome") == "No")]
    alt_ok = [c for c in alt
              if c["value_edge"] >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
    if alt_ok:
        # Phase 7 (10 Dec 2026): flag ON ranks by calibrated edge
        # (raw_pct as tie-break), flag OFF keeps the combined score —
        # exactly the conditional sort in build_batch5.py.
        alt_ok.sort(key=lambda c: ((c["value_edge"], c["raw_pct"])
                                   if gs.phase7_objective() else
                                   c["combined_score"]), reverse=True)
        return alt_ok[0], True, None
    if alt:
        _blocked = max(alt, key=lambda c: ((c["value_edge"], c["raw_pct"])
                                           if gs.phase7_objective() else
                                           c["combined_score"]))
        return pick_c, False, {
            "pivot_blocked": True,
            "blocked_reason": "fallback_below_floor",
            "blocked_candidate": {
                "label": "%s %s" % (_blocked["market"],
                                    _blocked["outcome"]),
                "odds": _blocked["odds"],
                "value_edge": round(_blocked["value_edge"], 1),
            },
        }
    return pick_c, False, None


def _batch6_fallback(cands, pick):
    """Mirror of analyze_batch6.py rule-18 fallback (G1a)."""
    _fb = [c for c in cands
           if not c['under'] and c['raw'] >= 50.0
           and not (' Or ' in (c.get('market') or '')
                    and c.get('outcome') == 'No')]
    _fb_ok = [c for c in _fb
              if c['value_edge'] >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
    if _fb_ok:
        # Phase 7 (10 Dec 2026): flag ON takes the max-calibrated-edge
        # line (raw as tie-break), flag OFF keeps the combined max —
        # exactly the conditional max in analyze_batch6.py.
        return max(_fb_ok, key=lambda x: ((x['value_edge'], x['raw'])
                                          if gs.phase7_objective() else
                                          x['combined'])), True, None
    if _fb:
        _blocked = max(_fb, key=lambda x: ((x['value_edge'], x['raw'])
                                           if gs.phase7_objective() else
                                           x['combined']))
        return pick, False, {
            "pivot_blocked": True,
            "blocked_reason": "fallback_below_floor",
            "blocked_candidate": {
                "label": "%s %s" % (_blocked['market'],
                                    _blocked['outcome']),
                "odds": _blocked['odds'],
                "value_edge": round(_blocked['value_edge'], 1),
            },
        }
    return pick, False, None


# --- synthetic pools (run-2 numbers where the proof gives them) ---

def _b4_pool():
    # Short line: run-2 Over 0.5 @1.03, ve -8.1, combined 60.74
    # (sr:match:72302242, REVIEW2 arithmetic). Clearing line: a
    # Goal Bounds 1-3 line at ve -3.2 with a LOWER combined score.
    short = {"label": "Over/Under Over 0.5", "odds": 1.03,
             "not_lose": 0.97, "family": "totals",
             "score": {"value_edge": -8.1, "total": 60.74}}
    clearing = {"label": "Goal Bounds 1-3", "odds": 1.64,
                "not_lose": 0.61, "family": "goal_bounds",
                "score": {"value_edge": -3.2, "total": 55.73}}
    return [short, clearing]


def _b5_pool():
    short = {"market": "Over/Under", "outcome": "Over 0.5", "odds": 1.03,
             "direction": "over", "raw_pct": 97.0,
             "value_edge": -8.1, "combined_score": 60.74}
    clearing = {"market": "Goal Bounds", "outcome": "1-3", "odds": 1.64,
                "direction": "over", "raw_pct": 61.0,
                "value_edge": -3.2, "combined_score": 55.73}
    return [short, clearing]


def _b6_pool():
    short = {"market": "Over/Under", "outcome": "Over 0.5", "odds": 1.03,
             "under": False, "raw": 97.0,
             "value_edge": -8.1, "combined": 60.74}
    clearing = {"market": "Goal Bounds", "outcome": "1-3", "odds": 1.64,
                "under": False, "raw": 61.0,
                "value_edge": -3.2, "combined": 55.73}
    return [short, clearing]


class TestPivotFallbackValueFloor(unittest.TestCase):
    def test_constant_equals_minus_five(self):
        self.assertEqual(gs.PIVOT_FALLBACK_VALUE_FLOOR, -5.0)

    def test_drivers_use_the_constant(self):
        # Source pin: each driver filters its fallback pool on the
        # calibrated edge against the shared constant — not a local
        # -5.0 literal, and not the raw edge — and picks the landing
        # by combined score WITHIN the filtered pool (S2, 5 Dec 2026:
        # a sort-key change must fail here, not silently desync the
        # harness mirror from the driver).
        self.assertRegex(
            _read("analyse_batch4.py"),
            r'c\["score"\]\["value_edge"\]\s*>=\s*'
            r'gs\.PIVOT_FALLBACK_VALUE_FLOOR')
        self.assertRegex(
            _read("build_batch5.py"),
            r'c\["value_edge"\]\s*>=\s*gs\.PIVOT_FALLBACK_VALUE_FLOOR')
        self.assertRegex(
            _read("analyze_batch6.py"),
            r"c\['value_edge'\]\s*>=\s*gs\.PIVOT_FALLBACK_VALUE_FLOOR")
        # Sort/max pin (S2, as amended by Phase 7, 10 Dec 2026): each
        # driver sorts the filtered pool by a flag-conditional key —
        # flag ON: max calibrated edge (raw probability tie-break);
        # flag OFF: the combined score as before. The harness mirrors
        # each exactly.
        self.assertRegex(
            _read("analyse_batch4.py"),
            r'alt_ok\.sort\(key=lambda c: \(\(c\["score"\]\["value_edge"\],\s*'
            r'c\["not_lose"\]\)\s*if gs\.phase7_objective\(\) else\s*'
            r'c\["score"\]\["total"\]\),\s*reverse=True\)')
        self.assertRegex(
            _read("build_batch5.py"),
            r'alt_ok\.sort\(key=lambda c: \(\(c\["value_edge"\], c\["raw_pct"\]\)\s*'
            r'if gs\.phase7_objective\(\) else\s*'
            r'c\["combined_score"\]\),\s*reverse=True\)')
        self.assertRegex(
            _read("analyze_batch6.py"),
            r"max\(_fb_ok, key=lambda x: \(\(x\['value_edge'\], x\['raw'\]\)\s*"
            r"if gs\.phase7_objective\(\) else\s*"
            r"x\['combined'\]\)\)")
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            src = _read(name)
            self.assertIn('"blocked_reason": "fallback_below_floor"', src,
                          name)
            self.assertIn('"pivot_blocked": True', src, name)
            # Blocked-record key set (S2): the blocked record carries
            # the same keys in every driver, so a dropped key fails
            # here rather than surfacing only in the next proof run.
            for key in ('"original_under_market":', '"dominant_team":',
                        '"ah_considered":', '"pivot_target": None',
                        '"pivot_target_family": None',
                        '"blocked_candidate": {'):
                self.assertIn(key, src, "%s: %s" % (name, key))

    def test_fallback_lands_on_clearing_line_not_short_line(self):
        # (a) The short line wins on combined score but is below the
        # floor; the clearing line has the lower combined score and
        # still wins the landing — the floor, not the sort, decides.
        pick4 = {"label": "decide_pick pick", "odds": 2.10}
        landed, pivoted, _rec = _batch4_fallback(_b4_pool(), pick4)
        self.assertTrue(pivoted)
        self.assertEqual(landed["label"], "Goal Bounds 1-3")
        self.assertEqual(landed["odds"], 1.64)

        pick5 = {"market": "decide_pick", "outcome": "pick", "odds": 2.10}
        landed, pivoted, _rec = _batch5_fallback(_b5_pool(), pick5)
        self.assertTrue(pivoted)
        self.assertEqual(landed["market"], "Goal Bounds")
        self.assertEqual(landed["odds"], 1.64)

        pick6 = {"market": "decide_pick", "outcome": "pick", "odds": 2.10}
        landed, pivoted, _rec = _batch6_fallback(_b6_pool(), pick6)
        self.assertTrue(pivoted)
        self.assertEqual(landed["market"], "Goal Bounds")
        self.assertEqual(landed["odds"], 1.64)

    def test_fallback_blocked_when_nothing_clears(self):
        # (b) Every fallback candidate is below -5: no pivot, the
        # decide_pick pick stands, and the blocked attempt names the
        # best blocked candidate (by combined score) with the reason.
        pool4 = [
            {"label": "Over/Under Over 0.5", "odds": 1.03,
             "not_lose": 0.97, "family": "totals",
             "score": {"value_edge": -8.1, "total": 60.74}},
            {"label": "Excluded Goals 0", "odds": 1.01,
             "not_lose": 0.99, "family": "excluded_number_of_goals",
             "score": {"value_edge": -14.3, "total": 65.0}},
        ]
        pick4 = {"label": "decide_pick pick", "odds": 2.10}
        landed, pivoted, rec = _batch4_fallback(pool4, pick4)
        self.assertFalse(pivoted)
        self.assertIs(landed, pick4)
        self.assertTrue(rec["pivot_blocked"])
        self.assertEqual(rec["blocked_reason"], "fallback_below_floor")
        self.assertEqual(rec["blocked_candidate"]["label"],
                         "Excluded Goals 0")
        self.assertEqual(rec["blocked_candidate"]["odds"], 1.01)
        self.assertEqual(rec["blocked_candidate"]["value_edge"], -14.3)

        pool5 = [
            {"market": "Over/Under", "outcome": "Over 0.5", "odds": 1.03,
             "direction": "over", "raw_pct": 97.0,
             "value_edge": -8.1, "combined_score": 60.74},
            {"market": "Excluded Goals", "outcome": "0", "odds": 1.01,
             "direction": "over", "raw_pct": 99.0,
             "value_edge": -14.3, "combined_score": 65.0},
        ]
        pick5 = {"market": "decide_pick", "outcome": "pick", "odds": 2.10}
        landed, pivoted, rec = _batch5_fallback(pool5, pick5)
        self.assertFalse(pivoted)
        self.assertIs(landed, pick5)
        self.assertEqual(rec["blocked_reason"], "fallback_below_floor")
        self.assertEqual(rec["blocked_candidate"]["label"],
                         "Excluded Goals 0")
        self.assertEqual(rec["blocked_candidate"]["value_edge"], -14.3)

        pool6 = [
            {"market": "Over/Under", "outcome": "Over 0.5", "odds": 1.03,
             "under": False, "raw": 97.0,
             "value_edge": -8.1, "combined": 60.74},
            {"market": "Excluded Goals", "outcome": "0", "odds": 1.01,
             "under": False, "raw": 99.0,
             "value_edge": -14.3, "combined": 65.0},
        ]
        pick6 = {"market": "decide_pick", "outcome": "pick", "odds": 2.10}
        landed, pivoted, rec = _batch6_fallback(pool6, pick6)
        self.assertFalse(pivoted)
        self.assertIs(landed, pick6)
        self.assertEqual(rec["blocked_reason"], "fallback_below_floor")
        self.assertEqual(rec["blocked_candidate"]["label"],
                         "Excluded Goals 0")
        self.assertEqual(rec["blocked_candidate"]["value_edge"], -14.3)

    def test_edge_exactly_at_floor_clears(self):
        # The floor is inclusive: a landing at exactly -5.0 clears it.
        pool4 = [{"label": "Goal Bounds 1-3", "odds": 1.64,
                  "not_lose": 0.61, "family": "goal_bounds",
                  "score": {"value_edge": -5.0, "total": 55.73}}]
        landed, pivoted, _rec = _batch4_fallback(
            pool4, {"label": "decide_pick pick", "odds": 2.10})
        self.assertTrue(pivoted)
        self.assertEqual(landed["label"], "Goal Bounds 1-3")

    def test_flag_on_ranks_by_edge_not_combined(self):
        # Phase 7 (10 Dec 2026): with the flag ON the landing is the
        # max-calibrated-edge line even when another clearing line
        # has the higher combined score; flag OFF keeps the combined
        # winner. Both candidates clear the -5.0 floor, so the sort —
        # not the floor — decides.
        pool4 = [
            {"label": "Over/Under Over 0.5", "odds": 1.03,
             "not_lose": 0.97, "family": "totals",
             "score": {"value_edge": -1.0, "total": 70.0}},
            {"label": "Goal Bounds 1-3", "odds": 1.64,
             "not_lose": 0.61, "family": "goal_bounds",
             "score": {"value_edge": -0.5, "total": 50.0}},
        ]
        pool5 = [
            {"market": "Over/Under", "outcome": "Over 0.5", "odds": 1.03,
             "direction": "over", "raw_pct": 97.0,
             "value_edge": -1.0, "combined_score": 70.0},
            {"market": "Goal Bounds", "outcome": "1-3", "odds": 1.64,
             "direction": "over", "raw_pct": 61.0,
             "value_edge": -0.5, "combined_score": 50.0},
        ]
        pool6 = [
            {"market": "Over/Under", "outcome": "Over 0.5", "odds": 1.03,
             "under": False, "raw": 97.0,
             "value_edge": -1.0, "combined": 70.0},
            {"market": "Goal Bounds", "outcome": "1-3", "odds": 1.64,
             "under": False, "raw": 61.0,
             "value_edge": -0.5, "combined": 50.0},
        ]
        # Flag OFF: the combined-score winner lands.
        landed, pivoted, _rec = _batch4_fallback(
            pool4, {"label": "decide_pick pick", "odds": 2.10})
        self.assertTrue(pivoted)
        self.assertEqual(landed["label"], "Over/Under Over 0.5")
        landed, pivoted, _rec = _batch5_fallback(
            pool5, {"market": "decide_pick", "outcome": "pick",
                    "odds": 2.10})
        self.assertTrue(pivoted)
        self.assertEqual(landed["outcome"], "Over 0.5")
        landed, pivoted, _rec = _batch6_fallback(
            pool6, {"market": "decide_pick", "outcome": "pick",
                    "odds": 2.10})
        self.assertTrue(pivoted)
        self.assertEqual(landed["outcome"], "Over 0.5")
        # Flag ON: the max-edge line lands in every harness.
        prev = os.environ.get("GOAT_PHASE7_OBJECTIVE")
        os.environ["GOAT_PHASE7_OBJECTIVE"] = "1"
        try:
            landed, pivoted, _rec = _batch4_fallback(
                pool4, {"label": "decide_pick pick", "odds": 2.10})
            self.assertTrue(pivoted)
            self.assertEqual(landed["label"], "Goal Bounds 1-3")
            landed, pivoted, _rec = _batch5_fallback(
                pool5, {"market": "decide_pick", "outcome": "pick",
                        "odds": 2.10})
            self.assertTrue(pivoted)
            self.assertEqual(landed["outcome"], "1-3")
            landed, pivoted, _rec = _batch6_fallback(
                pool6, {"market": "decide_pick", "outcome": "pick",
                        "odds": 2.10})
            self.assertTrue(pivoted)
            self.assertEqual(landed["outcome"], "1-3")
        finally:
            if prev is None:
                os.environ.pop("GOAT_PHASE7_OBJECTIVE", None)
            else:
                os.environ["GOAT_PHASE7_OBJECTIVE"] = prev


if __name__ == "__main__":
    unittest.main()
