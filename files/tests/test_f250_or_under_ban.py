#!/usr/bin/env python3
"""F-250 regression: "Or Under" combos escape every Under-direction check.

On the 9 Dec 2026 board the engine picked five result_and_totals
"Home/Away Team Or Under X.5" / Yes selections. The combo wins on the
Under leg alone (a 1-1 draw wins "Home or Under 2.5"), so it is
Under-direction in substance — but no Under-direction check looked at
"Or Under" in the MARKET NAME: the outcome is just "Yes", so the
family/outcome arms in validate_board.is_under (R17),
goat_verifier_rederive.is_under_direction (verifier S5 + swap gates),
merge_main.is_under_direction (merge gate) and
goat_merge._is_under_candidate (pick eligibility) all missed them, and
the batch-4 driver marked them eligible (its "never creates
Under-direction candidates" claim was true for pure Under lines, false
for Or Under combos).

The fix: any market whose name contains "Or Under" counts as
Under-direction in all of those checks; the merge recomputes
eligibility for ref-shaped (batch-4) candidates instead of trusting
the driver flag; the batch-4 driver excludes Or Under combos from the
pick pool, the family _pick_pool and the NE28 pivot fallback pool.

Run from the pipeline files dir:
  python3 -m unittest tests.test_f250_or_under_ban -v
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

import goat_merge as gm  # noqa: E402
import goat_scoring as gs  # noqa: E402
from engine import goat_verifier_rederive as gvr  # noqa: E402
import merge_main as mm  # noqa: E402
import validate_board as vb  # noqa: E402

# The five 9 Dec 2026 picks, exactly as shipped in verdicts.json
# (market_family=result_and_totals, outcome="Yes", pivoted=False).
FIVE = [
    ("Siarka Tarnobrzeg", "ZKS Stal Rzeszow",
     "Home Team Or Under X.5", "Yes", 1.57, "sr:match:77396300"),
    ("OFK Petrovac", "FK Bokelj Kotor",
     "Away Team Or Under X.5", "Yes", 1.29, "sr:match:72304394"),
    ("Deportivo Mixco", "CSD Municipal",
     "Away Team Or Under X.5", "Yes", 1.30, "sr:match:77600360"),
    ("AmaZulu FC", "Milford FC",
     "Away Team Or Under X.5", "Yes", 1.37, "sr:match:77648702"),
    ("Rs Berkane", "AS Far Rabat",
     "Home Team Or Under X.5", "Yes", 1.19, "sr:match:77615754"),
]
EVENT_IDS = {v[5]: (v[0], v[2]) for v in FIVE}

RUN_9DEC = os.path.expanduser("~/workspace/daily-runs/2026-12-09")
RUN_10DEC = os.path.expanduser("~/workspace/daily-runs/2026-12-10")
CANDS_9DEC = os.path.join(RUN_9DEC, "analysis_results",
                          "batch_4_candidates.json")


def _verdict(market, outcome, family="result_and_totals"):
    return {"market": market, "outcome": outcome, "market_family": family}


def _is_or_under_pick(market, outcome):
    return " Or Under " in (market or "") and outcome == "Yes"


class TestF250OrUnderBan(unittest.TestCase):
    def test_five_picks_flagged_by_board_r17(self):
        for home, _, market, outcome, _, _ in FIVE:
            self.assertTrue(
                vb.is_under(_verdict(market, outcome)), home)

    def test_five_picks_flagged_by_verifier_rederive(self):
        for home, _, market, outcome, _, _ in FIVE:
            self.assertTrue(
                gvr.is_under_direction("result_and_totals", market,
                                       outcome), home)

    def test_five_picks_flagged_by_merge_gate(self):
        for home, _, market, outcome, _, _ in FIVE:
            self.assertTrue(
                mm.is_under_direction(_verdict(market, outcome)), home)

    def test_or_under_candidate_ineligible_at_pick(self):
        # The raw candidate shape the merge sees (family + market_name +
        # outcome, no direction flag): raw_prob is the shipped value.
        raw_probs = [63.6, 76.8, 75.3, 73.6, 80.7]
        for (_, _, market, outcome, _, _), rp in zip(FIVE, raw_probs):
            cand = {"family": "result_and_totals",
                    "market_name": market, "outcome": outcome}
            self.assertTrue(gm._is_under_candidate(cand), market)
            self.assertFalse(gm._dp_eligible(rp, cand), market)

    def test_negative_controls_not_under(self):
        # "Or Over" is the mirror image and must NOT be flagged; nor
        # must a plain Over, a Both-Halves-Under "No" (an Over-direction
        # outcome), or a plain 1X2 pick.
        controls = [
            ("Home Team Or Over X.5", "Yes", "result_and_totals"),
            ("Over/Under", "Over 2.5", "totals"),
            ("Both Halves Under X.5", "No", "both_halves"),
            ("1X2", "Home", "1x2"),
            ("Home O/U", "Over 0.5", "team_totals"),
        ]
        for market, outcome, family in controls:
            v = _verdict(market, outcome, family)
            self.assertFalse(vb.is_under(v), (market, outcome))
            self.assertFalse(
                gvr.is_under_direction(family, market, outcome),
                (market, outcome))
            self.assertFalse(mm.is_under_direction(v), (market, outcome))
            self.assertFalse(gm._is_under_candidate(
                {"family": family, "market_name": market,
                 "outcome": outcome}), (market, outcome))

    @unittest.skipUnless(
        os.path.exists(os.path.join(RUN_9DEC, "verdicts.json")),
        "VM-only: 9 Dec 2026 run folder absent")
    def test_nine_dec_verdicts_carry_exactly_five(self):
        with open(os.path.join(RUN_9DEC, "verdicts.json")) as f:
            data = json.load(f)
        found = []
        for v in data["verdicts"]:
            if v.get("verdict") == "SELECTION" and _is_or_under_pick(
                    v.get("market"), v.get("outcome")):
                found.append(v)
        self.assertEqual(len(found), 5)
        self.assertEqual(
            {v["eventId"] for v in found}, set(EVENT_IDS))
        for v in found:
            self.assertTrue(vb.is_under(v), v["home"])
            self.assertTrue(gvr.is_under_direction(
                v.get("market_family"), v.get("market"),
                v.get("outcome")), v["home"])
            self.assertTrue(mm.is_under_direction(v), v["home"])

    @unittest.skipUnless(
        os.path.exists(CANDS_9DEC),
        "VM-only: 9 Dec 2026 batch-4 candidates absent")
    def test_nine_dec_replay_repicks_all_five(self):
        """decide_pick over the persisted batch-4 candidates.

        BEFORE (the persisted driver eligible flags, as shipped) the
        pick is the Or Under combo for all five fixtures; AFTER (the
        fixed merge recompute) the pick is a non-Under market and the
        pool is non-empty (no rule-21 fallback onto the combo).
        """
        with open(CANDS_9DEC) as f:
            data = json.load(f)
        for eid, (home, market) in EVENT_IDS.items():
            entry = data[eid]
            dp, _ = gm.normalise_candidates(entry)
            cands = entry["cands"]
            self.assertEqual(len(dp), len(cands))
            before = [dict(d) for d in dp]
            for d, c in zip(before, cands):
                d["eligible"] = bool(c.get("eligible"))
            pick_before = gs.decide_pick(before, None)["pick"]
            self.assertEqual(pick_before["market"], market, home)
            self.assertEqual(pick_before["outcome"], "Yes", home)
            res_after = gs.decide_pick(dp, None)
            pick_after = res_after["pick"]
            self.assertFalse(res_after["fallback_used"], home)
            self.assertNotIn(" Or Under ",
                             pick_after.get("market") or "", home)
            self.assertFalse(vb.is_under(_verdict(
                pick_after.get("market"), pick_after.get("outcome"),
                (pick_after.get("ref") or {}).get("family"))), home)

    @unittest.skipUnless(
        os.path.exists(CANDS_9DEC),
        "VM-only: 9 Dec 2026 batch-4 candidates absent")
    def test_nine_dec_replay_changes_only_or_under_picks(self):
        """Blast radius: recomputing eligibility for ref-shaped
        candidates changes a pick only where the max-edge eligible
        candidate was an Or Under combo. Six fixtures change: the five
        shipped picks, plus Holywell Town v Llandudno FC
        (sr:match:77471098), whose combo was max-edge eligible but
        whose shipped pick was Goal Bounds 2-4 — the story input at
        merge time had already selected it, so the hole was masked on
        the shipped board but present in the eligible pool.
        """
        with open(CANDS_9DEC) as f:
            data = json.load(f)
        changed = {}
        for eid, entry in data.items():
            dp, _ = gm.normalise_candidates(entry)
            cands = entry["cands"]
            before = [dict(d) for d in dp]
            for d, c in zip(before, cands):
                d["eligible"] = bool(c.get("eligible"))
            pick_before = gs.decide_pick(before, None)["pick"]
            pick_after = gs.decide_pick(dp, None)["pick"]
            if (pick_before["market"], pick_before["outcome"]) != (
                    pick_after["market"], pick_after["outcome"]):
                changed[eid] = (pick_before, pick_after)
        self.assertEqual(set(changed),
                         set(EVENT_IDS) | {"sr:match:77471098"})
        for eid, (pick_before, pick_after) in changed.items():
            self.assertIn(" Or Under ",
                          pick_before.get("market") or "", eid)
            self.assertEqual(pick_before.get("outcome"), "Yes", eid)
            self.assertNotIn(" Or Under ",
                             pick_after.get("market") or "", eid)

    @unittest.skipUnless(
        os.path.exists(os.path.join(RUN_10DEC, "verdicts.json")),
        "VM-only: 10 Dec 2026 run folder absent")
    def test_ten_dec_board_carries_zero_and_passes_r17(self):
        with open(os.path.join(RUN_10DEC, "verdicts.json")) as f:
            data = json.load(f)
        picks = [v for v in data["verdicts"]
                 if v.get("verdict") == "SELECTION"]
        or_under = [v for v in picks
                    if _is_or_under_pick(v.get("market"),
                                         v.get("outcome"))]
        self.assertEqual(or_under, [])
        for v in picks:
            self.assertFalse(vb.is_under(v),
                             (v.get("home"), v.get("market"),
                              v.get("outcome")))


if __name__ == "__main__":
    unittest.main()
