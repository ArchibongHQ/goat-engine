#!/usr/bin/env python3
"""Regression: 23 Dec 2026 early pass for 2026-12-24.

Recorded shapes: Liga Deportiva Alajuelense v CS Cartagines,
Home O/U (market_id 19, specifier total=0.5) Over 0.5 priced 1.34
from the fresh snapshot (odds_source book_fresh_2026-12-24), while
early_events_enriched.json still carried 1.32. The first verifier
run compared 1.34 against the stale payload, D8 disagreed, and
1/2 hard legs tripped HARD_INTEGRITY_SYSTEMIC. The second run,
pointed at events_fresh, was clean (PASS_LABELLED) but promotion
read the stale unprefixed verifier_result WITHHELD and refused, so
goal_verifier blocks never reached early_verdicts.json and the
slip rebuild reported both selections no_goal_verifier.

Honest eligibility does not change: KEEP+UNVERIFIABLE and
KEEP_LABELLED+WEAKLY_SUPPORTED are both ineligible under the
supported-only contract. Only the reasons become truthful.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import engine_selfcheck  # noqa: E402
import merge_early  # noqa: E402
from engine import goal_verifier as gv  # noqa: E402

DATE = "2026-12-24"


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


class EarlyEventsRedirectTest(unittest.TestCase):
    def test_early_default_events_point_at_fresh_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = os.path.join(tmp, "events_fresh_%s.json" % DATE)
            _write(fresh, [])
            for name in ("events.json", "early_events.json",
                         "early_events_enriched.json"):
                argv, snapshot = engine_selfcheck.resolve_events_arg([
                    "--date", DATE, "--run-dir", tmp,
                    "--events", os.path.join(tmp, name)])
                self.assertEqual(snapshot, fresh, name)
                self.assertEqual(argv[argv.index("--events") + 1], fresh)

    def test_custom_events_name_is_never_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, "events_fresh_%s.json" % DATE), [])
            custom = os.path.join(tmp, "operator_payload.json")
            argv, snapshot = engine_selfcheck.resolve_events_arg([
                "--date", DATE, "--run-dir", tmp, "--events", custom])
            self.assertIsNone(snapshot)
            self.assertEqual(argv[argv.index("--events") + 1], custom)


class EarlyPromoteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="early-promote-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        _write(os.path.join(self.dir, "early_verdicts.json"),
               {"date": DATE, "run": "early_pass",
                "verdicts": [{"eventId": "sr:match:78100636",
                              "market": "Home O/U"}]})
        _write(os.path.join(self.dir, "early_slips.json"),
               {"date": DATE, "slips": [{"name": "old"}]})
        _write(os.path.join(self.dir, "swapped_verdicts_%s.json" % DATE),
               [{"eventId": "sr:match:78100636", "market": "Home O/U",
                 "goal_verifier": {"action": "KEEP_LABELLED",
                                   "evidence_audit": {
                                       "verdict": "WEAKLY_SUPPORTED"}}}])
        _write(os.path.join(self.dir, "swapped_slips_%s.json" % DATE),
               {"date": DATE, "slips": [{"name": "new"}]})

    def _load(self, name):
        with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
            return json.load(fh)

    def test_early_pass_promotes_despite_stale_main_withheld(self):
        _write(os.path.join(self.dir, "verifier_result_%s.json" % DATE),
               {"verdict": "WITHHELD", "exit_code": 2})
        _write(os.path.join(
            self.dir, "early_verifier_result_%s.json" % DATE),
            {"verdict": "PASS_LABELLED", "exit_code": 0})
        out = gv.promote_swapped_board(self.dir, DATE, prefix="early_")
        promoted = self._load("early_verdicts.json")
        self.assertEqual(promoted["run"], "early_pass")
        self.assertEqual(
            promoted["verdicts"][0]["goal_verifier"]["action"],
            "KEEP_LABELLED")
        self.assertEqual(
            self._load("early_slips.json")["slips"][0]["name"], "new")
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "verdicts.json")))
        self.assertEqual(out["backed_up"],
                         ["early_verdicts.json", "early_slips.json"])

    def test_early_withheld_refuses_despite_main_pass(self):
        _write(os.path.join(self.dir, "verifier_result_%s.json" % DATE),
               {"verdict": "PASS", "exit_code": 0})
        _write(os.path.join(
            self.dir, "early_verifier_result_%s.json" % DATE),
            {"verdict": "WITHHELD", "exit_code": 2})
        with self.assertRaises(RuntimeError):
            gv.promote_swapped_board(self.dir, DATE, prefix="early_")
        self.assertNotIn(
            "goal_verifier",
            self._load("early_verdicts.json")["verdicts"][0])

    def test_unknown_prefix_refuses(self):
        with self.assertRaises(RuntimeError):
            gv.promote_swapped_board(self.dir, DATE, prefix="../")


class SupportedDefinitionTest(unittest.TestCase):
    def _v(self, action=None, audit=None):
        v = {"verdict": "SELECTION", "eventId": "sr:match:1"}
        if action is not None:
            v["goal_verifier"] = {
                "action": action,
                "evidence_audit": {"verdict": audit}}
        return v

    def test_recorded_shapes_stay_ineligible_with_true_reasons(self):
        self.assertEqual(
            merge_early.eligible(self._v("KEEP", "UNVERIFIABLE")),
            (False, "audit_UNVERIFIABLE"))
        ok, reason = merge_early.eligible(
            self._v("KEEP_LABELLED", "WEAKLY_SUPPORTED"))
        self.assertFalse(ok)
        self.assertTrue(reason.startswith("keep_labelled:"), reason)

    def test_supported_and_missing_block(self):
        self.assertEqual(
            merge_early.eligible(self._v("KEEP", "SUPPORTED")),
            (True, "eligible"))
        self.assertEqual(merge_early.eligible(self._v()),
                         (False, "no_goal_verifier"))


if __name__ == "__main__":
    unittest.main()
