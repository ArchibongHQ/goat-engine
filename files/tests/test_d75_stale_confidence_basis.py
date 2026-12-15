#!/usr/bin/env python3
"""D-75 (F-283): the evidence audit must re-derive confidence from the
probability the confidence was actually computed from (conf_basis),
not always from raw_prob.

The 9 Dec 2026 board carried 11 legs flagged CONF_FORMULA_MISMATCH.
Six were genuinely stale (confidence matched the old interim band map,
not the fitted one); five were false flags — Double Chance legs built
by batches 5-6 whose confidence is computed from P(win) of the
favoured side (5 Dec 2026 §2(c)), which the audit never knew about.
Batches now record conf_basis (points) on each pick, the merge carries
it through (including story swaps), and the audit re-derives from it
(falling back to raw_prob for older verdicts).

Run from the pipeline files dir:
    python3 -m unittest tests.test_d75_stale_confidence_basis -v
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # pipeline files dir

import goat_scoring as gs  # noqa: E402
from engine import goal_verifier_evidence as ge  # noqa: E402
from engine.goal_verifier_evidence import _check_arithmetic  # noqa: E402
import goat_merge  # noqa: E402

# The 11 real 9 Dec 2026 legs, from
# ~/workspace/daily-runs/2026-12-09/verifier_result_2026-12-09.json
# (07:18 UTC pre-fix run) and verdicts.json. Fields: eventId, family,
# odds, raw_prob (not-lose, points), implied_prob (points), recorded
# confidence, thin_data, P(win) of the favoured side (DC legs only),
# re-checked fitted confidence.
#
# Cluster 1 — genuinely stale: recorded confidence matches the old
# interim (PLAN_BANDS) recomputation; the re-checked value is the
# fitted recomputation from raw_prob.
CLUSTER1 = [
    ("sr:match:77435270", "1x2", 2.20, 74.8, 42.5, 64.0, False, None, 75.1),
    ("sr:match:77435268", "corners", 1.91, 79.5, 48.4, 64.0, False, None, 75.8),
    ("sr:match:77119262", "1x2", 2.15, 66.6, 41.2, 56.0, False, None, 66.9),
    ("sr:match:76652342", "asian_handicap", 2.20, 62.0, 40.9, 51.0, False, None, 62.3),
    ("sr:match:76652344", "1x2", 2.10, 57.0, 42.4, 46.0, False, None, 57.3),
    ("sr:match:72339080", "asian_handicap", 1.64, 64.5, 54.8, 54.0, False, None, 66.5),
]
# Cluster 2 — false flags: Double Chance legs whose confidence is
# computed from P(win), not the not-lose probability. The re-checked
# value is the fitted recomputation from P(win).
CLUSTER2 = [
    ("sr:match:73737094", "double_chance", 2.15, 54.5, 42.6, 33.0, False, 32.4, 32.7),
    ("sr:match:73774640", "double_chance", 1.31, 68.3, 70.8, 40.0, True, 41.6, 40.4),
    ("sr:match:77441710", "double_chance", 1.43, 65.1, 64.1, 36.2, True, 38.2, 36.2),
    ("sr:match:77475062", "double_chance", 1.68, 60.9, 54.5, 31.7, True, 34.7, 31.7),
    ("sr:match:77185008", "double_chance", 2.05, 53.6, 44.4, 25.0, True, 29.9, 25.2),
]


def _verdict(row, confidence, conf_basis=None):
    eid, family, odds, raw, imp, _rec, thin, _pw, _fit = row
    v = {"eventId": eid, "odds": odds, "raw_prob": raw,
         "implied_prob": imp, "confidence": confidence,
         "thin_data": thin,
         "score_breakdown": {"confidence": confidence}}
    if conf_basis is not None:
        v["conf_basis"] = conf_basis
    return v, family


def _conf_flags(row, confidence, conf_basis=None):
    v, family = _verdict(row, confidence, conf_basis)
    flags, _notes = _check_arithmetic(v, row[3], family, None, None)
    return flags


class D75Cluster1Case(unittest.TestCase):
    """Genuinely stale legs: the audit must still catch the stale
    recorded confidence, and must pass the re-checked one."""

    def test_rechecked_confidence_passes_with_raw_basis(self):
        for row in CLUSTER1:
            with self.subTest(event=row[0]):
                flags = _conf_flags(row, row[8], conf_basis=row[3])
                self.assertNotIn("CONF_FORMULA_MISMATCH", flags)

    def test_stale_recorded_confidence_still_flags(self):
        for row in CLUSTER1:
            with self.subTest(event=row[0]):
                flags = _conf_flags(row, row[5], conf_basis=row[3])
                self.assertIn("CONF_FORMULA_MISMATCH", flags)

    def test_rechecked_value_matches_goat_scoring(self):
        # The re-checked confidences in the table above are the fitted
        # recomputation from raw_prob; pin them to the live module so
        # a future band flip fails loudly here instead of silently.
        # The table is the flag-OFF basis (corners leg includes the
        # -4 corner discount), so pin hermetically: with
        # GOAT_PHASE2_STORY_FIRST leaked/set, sr:match:77435268 reads
        # 80.378 instead of 76.378 and this pin false-fails.
        saved = os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
        try:
            for row in CLUSTER1:
                with self.subTest(event=row[0]):
                    _eid, fam, _o, raw, imp, _r, thin, _pw, fit = row
                    got = gs.confidence_from_raw(
                        raw, imp, corner=(fam == "corners"), thin=thin)
                    self.assertAlmostEqual(got, fit, delta=0.6)
        finally:
            if saved is not None:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = saved


class D75Cluster2Case(unittest.TestCase):
    """DC legs: confidence is computed from P(win); the audit must
    re-derive from conf_basis, not raw_prob."""

    def test_recorded_confidence_passes_with_pwin_basis(self):
        for row in CLUSTER2:
            with self.subTest(event=row[0]):
                flags = _conf_flags(row, row[5], conf_basis=row[7])
                self.assertNotIn("CONF_FORMULA_MISMATCH", flags)
                self.assertNotIn("THIN_DISCOUNT_INCONSISTENT", flags)

    def test_recorded_confidence_flags_without_basis(self):
        # Without conf_basis the audit falls back to raw_prob — the
        # pre-fix behaviour that false-flagged these legs.
        for row in CLUSTER2:
            with self.subTest(event=row[0]):
                flags = _conf_flags(row, row[5])
                self.assertIn("CONF_FORMULA_MISMATCH", flags)

    def test_rechecked_value_matches_goat_scoring(self):
        for row in CLUSTER2:
            with self.subTest(event=row[0]):
                _eid, _fam, _o, _raw, imp, _r, thin, pwin, fit = row
                got = gs.confidence_from_raw(pwin, imp, thin=thin)
                self.assertAlmostEqual(got, fit, delta=0.6)


class D75SyntheticCase(unittest.TestCase):
    """DNB and 2nd-half DC use the same P(win) basis rule."""

    def _basis_verdict(self, raw, imp, pwin, thin=False, corners=False):
        conf = gs.confidence_from_raw(pwin, imp, corner=corners, thin=thin)
        v = {"eventId": "sr:match:1", "odds": 1.80, "raw_prob": raw,
             "implied_prob": imp, "confidence": round(conf, 1),
             "thin_data": thin, "conf_basis": pwin,
             "score_breakdown": {"confidence": round(conf, 1)}}
        return v

    def test_dnb_pwin_basis_passes(self):
        # DNB: raw is the push-adjusted win prob (74.0), confidence
        # from the outright win prob (62.0).
        v = self._basis_verdict(raw=74.0, imp=55.0, pwin=62.0)
        flags, _ = _check_arithmetic(v, 74.0, "draw_no_bet", None, None)
        self.assertNotIn("CONF_FORMULA_MISMATCH", flags)

    def test_second_half_dc_pwin_basis_passes(self):
        # 2nd-half DC: confidence from the 2nd-half win prob (48.0),
        # raw is the 2nd-half not-lose probability (71.0).
        v = self._basis_verdict(raw=71.0, imp=50.0, pwin=48.0)
        flags, _ = _check_arithmetic(v, 71.0, "double_chance", None, None)
        self.assertNotIn("CONF_FORMULA_MISMATCH", flags)

    def test_no_basis_falls_back_to_raw(self):
        # A verdict without conf_basis is audited exactly as before
        # the fix: a confidence built from P(win) flags, one built
        # from raw passes.
        conf_pwin = gs.confidence_from_raw(62.0, 55.0)
        v = {"eventId": "sr:match:1", "odds": 1.80, "raw_prob": 74.0,
             "implied_prob": 55.0, "confidence": round(conf_pwin, 1),
             "thin_data": False,
             "score_breakdown": {"confidence": round(conf_pwin, 1)}}
        flags, _ = _check_arithmetic(v, 74.0, "draw_no_bet", None, None)
        self.assertIn("CONF_FORMULA_MISMATCH", flags)
        conf_raw = gs.confidence_from_raw(74.0, 55.0)
        v["confidence"] = round(conf_raw, 1)
        v["score_breakdown"] = {"confidence": round(conf_raw, 1)}
        flags, _ = _check_arithmetic(v, 74.0, "draw_no_bet", None, None)
        self.assertNotIn("CONF_FORMULA_MISMATCH", flags)


class D75MergeCarryCase(unittest.TestCase):
    """The merge's normalised candidate carries conf_basis in all
    three persisted shapes, so the story-swap path can copy it."""

    def test_score_shape(self):
        c = {"market": "1X2", "outcome": "Home", "odds": 2.20,
             "not_lose": 0.748, "imp": 0.425,
             "score": {"value_edge": 30.0, "total": 80.0,
                       "breakdown": {}, "conf": 75.1,
                       "conf_basis": 74.8},
             "family": "1x2", "specifier": "", "edge": 32.3, "ev": False}
        d = goat_merge._raw_to_dp(c)
        self.assertEqual(d["conf_basis"], 74.8)

    def test_combined_shape(self):
        c = {"market": "Double Chance", "outcome": "Home or Draw",
             "odds": 2.15, "raw": 54.5, "imp": 0.426, "combined": 70.0,
             "score_breakdown": {}, "conf": 33, "value_edge": 17.7,
             "edge": 17.2, "ev": True, "conf_basis": 32.4,
             "family": "double_chance", "specifier": ""}
        d = goat_merge._raw_to_dp(c)
        self.assertEqual(d["conf_basis"], 32.4)

    def test_combined_score_shape(self):
        c = {"market": "1X2", "outcome": "Home", "odds": 2.10,
             "raw_pct": 57.0, "imp_pct": 42.4, "combined_score": 65.0,
             "score_breakdown": {}, "conf": 57.3, "value_edge": 14.9,
             "raw_edge": 14.6, "is_ev": False, "conf_basis": 57.0,
             "family": "1x2", "specifier": ""}
        d = goat_merge._raw_to_dp(c)
        self.assertEqual(d["conf_basis"], 57.0)

    def test_missing_basis_stays_missing(self):
        # Old candidates without conf_basis must not gain a bogus one.
        c = {"market": "1X2", "outcome": "Home", "odds": 2.20,
             "not_lose": 0.748, "imp": 0.425,
             "score": {"value_edge": 30.0, "total": 80.0,
                       "breakdown": {}, "conf": 75.1},
             "family": "1x2", "specifier": "", "edge": 32.3, "ev": False}
        d = goat_merge._raw_to_dp(c)
        self.assertIsNone(d["conf_basis"])


if __name__ == "__main__":
    unittest.main()
