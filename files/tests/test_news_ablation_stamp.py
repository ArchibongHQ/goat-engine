#!/usr/bin/env python3
"""Verdict stamping for the news ablation (14 Dec 2026).

The first wired shadow run (PR #297) scored rank changes on
fallback weights with candidates_scored=0 on every row: verdicts
carried neither stamped weights nor a candidates list, so
pick_changed was vacuous. These tests pin stamp_verdicts():
weights are stamped only when the breakdown's own total proves
which legal weight set produced it, scored candidates are stamped
slim from every batch shape, the argmax window keeps pick_changed
exact, and no pick/score field is ever touched.

Run targeted only:
  cd files && python3 -m unittest tests.test_news_ablation_stamp -v
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import news_ablation as na

OFF = {"edge": 0.40, "confidence": 0.20, "data": 0.15,
       "lowvar": 0.15, "news": 0.10}
ON = dict(OFF, lowvar=0.0)


def _bd(weights, news=50.0, edge=50.0, lowvar=80.0):
    bd = {"edge": edge, "confidence": 60.0, "data": 50.0,
          "lowvar": lowvar, "news": news}
    bd["total"] = round(sum(weights[k] * bd[k] for k in na.COMPONENTS), 2)
    return bd


def _verdict(eid="a", bd=None):
    return {"verdict": "SELECTION", "eventId": eid, "home": "H",
            "away": "A", "market": "1X2", "outcome": "Home",
            "combined_score": 55.0,
            "score_breakdown": bd if bd is not None else _bd(OFF)}


class TestInferWeights(unittest.TestCase):
    def test_off_total_proves_off_weights(self):
        self.assertEqual(na.infer_weights(_bd(OFF)), OFF)

    def test_on_total_proves_on_weights(self):
        self.assertEqual(na.infer_weights(_bd(ON)), ON)

    def test_stamped_weights_win(self):
        bd = _bd(ON)
        bd["weights"] = dict(OFF)
        self.assertEqual(na.infer_weights(bd), OFF)

    def test_neither_match_is_unproven(self):
        bd = _bd(OFF)
        bd["total"] += 3.0
        self.assertIsNone(na.infer_weights(bd))

    def test_both_match_is_ambiguous(self):
        # lowvar 0: the two sets are indistinguishable from the total.
        self.assertIsNone(na.infer_weights(_bd(OFF, lowvar=0.0)))

    def test_missing_total_or_component_is_unproven(self):
        bd = _bd(OFF)
        del bd["total"]
        self.assertIsNone(na.infer_weights(bd))
        bd = _bd(OFF)
        bd["news"] = None
        self.assertIsNone(na.infer_weights(bd))
        self.assertIsNone(na.infer_weights(None))


class TestStampVerdicts(unittest.TestCase):
    def test_stamps_weights_and_candidates_all_batch_shapes(self):
        verdicts = [_verdict("a"), _verdict("b", _bd(ON)),
                    _verdict("c"), _verdict("d")]
        cand = {
            # batches 1-3: score.breakdown
            "a": {"cands": [{"market_name": "1X2", "outcome": "Home",
                             "specifier": "",
                             "score": {"breakdown": _bd(ON)}}]},
            # batch 4: ref{} wrapper
            "b": {"cands": [{"market": "1X2", "outcome": "Home",
                             "ref": {"market_name": "1X2",
                                     "outcome": "Home", "specifier": "",
                                     "score": {"breakdown": _bd(ON)}}}]},
            # batches 5-6: top-level score_breakdown
            "c": {"cands": [{"market": "Over/Under",
                             "outcome": "Over 2.5",
                             "specifier": "total=2.5",
                             "score_breakdown": _bd(ON, news=70.0)}]},
            # d: no candidate record at all
        }
        rep = na.stamp_verdicts(verdicts, cand)
        self.assertEqual(rep["verdicts"], 4)
        self.assertEqual(rep["weights_stamped"], 4)
        self.assertEqual(rep["weights_unproven"], 0)
        self.assertEqual(rep["candidates_stamped"], 3)
        self.assertEqual(rep["candidates_total"], 3)
        self.assertEqual(rep["errors"], 0)
        self.assertEqual(verdicts[0]["score_breakdown"]["weights"], OFF)
        self.assertEqual(verdicts[1]["score_breakdown"]["weights"], ON)
        self.assertEqual(
            verdicts[2]["candidates"][0]["score_breakdown"]["weights"], ON)
        self.assertEqual(verdicts[2]["candidates"][0]["specifier"],
                         "total=2.5")
        self.assertNotIn("candidates", verdicts[3])

    def test_unproven_weights_left_unstamped(self):
        bd = _bd(OFF)
        bd["total"] += 3.0
        verdicts = [_verdict("a", bd)]
        rep = na.stamp_verdicts(verdicts, {})
        self.assertEqual(rep["weights_stamped"], 0)
        self.assertEqual(rep["weights_unproven"], 1)
        self.assertNotIn("weights", verdicts[0]["score_breakdown"])

    def test_never_overwrites_existing_stamp_or_candidates(self):
        bd = _bd(ON)
        bd["weights"] = dict(OFF)
        v = _verdict("a", bd)
        v["candidates"] = [{"market": "X", "outcome": "Y"}]
        before = copy.deepcopy(v)
        na.stamp_verdicts([v], {"a": {"cands": [
            {"market": "1X2", "outcome": "Home",
             "score_breakdown": _bd(ON)}]}})
        self.assertEqual(v, before)

    def test_no_pick_or_score_field_touched(self):
        verdicts = [_verdict("a"), _verdict("b", _bd(ON))]
        before = copy.deepcopy(verdicts)
        cand = {eid: {"cands": [{"market": "1X2", "outcome": "Home",
                                 "score_breakdown": _bd(ON)}]}
                for eid in ("a", "b")}
        na.stamp_verdicts(verdicts, cand)
        for old, new in zip(before, verdicts):
            for key, val in old.items():
                if key == "score_breakdown":
                    self.assertEqual(
                        {k: v for k, v in new[key].items()
                         if k != "weights"}, val)
                else:
                    self.assertEqual(new[key], val, key)

    def test_fail_open_on_garbage(self):
        verdicts = [_verdict("a"), {"verdict": "NO_BET", "eventId": "x"},
                    "junk", None]
        rep = na.stamp_verdicts(verdicts, {"a": {"cands": [
            None, 42, {"ref": "junk"}, {"score_breakdown": "junk"},
            {"market": "1X2", "outcome": "Home",
             "score_breakdown": _bd(ON)}]}})
        self.assertEqual(rep["errors"], 0)
        self.assertEqual(rep["candidates_total"], 1)
        self.assertEqual(na.stamp_verdicts(None, None)["verdicts"], 0)


class TestPickChangedReal(unittest.TestCase):
    def test_news_varying_candidates_flip_pick(self):
        # Candidate X wins only because its news is 100; neutralised
        # to 50 it loses to Y (news already neutral).
        verdicts = [_verdict("a", _bd(ON, news=100.0))]
        cand = {"a": {"cands": [
            {"market": "Over/Under", "outcome": "Over 2.5",
             "specifier": "total=2.5",
             "score_breakdown": _bd(ON, news=100.0, edge=50.0)},
            {"market": "Over/Under", "outcome": "Over 3.5",
             "specifier": "total=3.5",
             "score_breakdown": _bd(ON, news=50.0, edge=56.0)},
            # Far below the window: can never win either way.
            {"market": "1X2", "outcome": "Away", "specifier": "",
             "score_breakdown": _bd(ON, news=100.0, edge=0.0)},
        ]}}
        na.stamp_verdicts(verdicts, cand)
        self.assertEqual(len(verdicts[0]["candidates"]), 2)
        rec = na.ablate(verdicts)
        row = rec["rows"][0]
        self.assertEqual(row["candidates_scored"], 2)
        self.assertEqual(row["weights_source"], "stamped")
        self.assertTrue(row["pick_changed_without_news"])
        self.assertIn("total=2.5", row["pick_with_news"])
        self.assertIn("total=3.5", row["pick_without_news"])
        self.assertEqual(rec["pick_changed"], 1)


class TestMergeMainWiring(unittest.TestCase):
    def test_stamp_runs_before_shadow_before_write(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "merge_main.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        stamp = src.index("stamp_verdicts(verdicts, _cand)")
        shadow = src.index("run_shadow(RUN, verdicts)")
        verdicts_write = src.index("os.path.join(RUN, 'verdicts.json')")
        self.assertLess(stamp, shadow)
        self.assertLess(shadow, verdicts_write)


if __name__ == "__main__":
    unittest.main()
