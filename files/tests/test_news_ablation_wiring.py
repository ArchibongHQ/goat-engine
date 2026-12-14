#!/usr/bin/env python3
"""News ablation shadow wiring (14 Dec 2026, issue #296).

PR #290 landed news_ablation.py as a shadow CLI with no board-path
caller. These tests pin the wiring contract: merge_main calls
run_shadow() after the live picks settle, the sidecar lands in the
run folder, the kill switch suppresses it, inputs are never mutated,
and a shadow failure is captured (exception type only) instead of
blocking delivery.

Run targeted only:
  cd files && python3 -m unittest tests.test_news_ablation_wiring -v
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import news_ablation as na


def _bd(news, edge=50.0):
    return {"edge": edge, "confidence": 60.0, "data": 50.0,
            "lowvar": 50.0, "news": news,
            "weights": {"edge": 0.4, "confidence": 0.2, "data": 0.15,
                        "lowvar": 0.15, "news": 0.1}}


def _verdicts():
    return [
        {"verdict": "SELECTION", "eventId": "a", "home": "Ha",
         "away": "Aa", "market": "Over/Under", "outcome": "Over 2.5",
         "score_breakdown": _bd(100.0)},
        {"verdict": "SELECTION", "eventId": "b", "home": "Hb",
         "away": "Ab", "market": "1X2", "outcome": "Home",
         "score_breakdown": _bd(0.0)},
        {"verdict": "SELECTION", "eventId": "c", "score_breakdown": {}},
        {"verdict": "NO_BET", "eventId": "d"},
    ]


class TestKillSwitch(unittest.TestCase):
    def test_default_on(self):
        self.assertTrue(na.shadow_enabled({}))
        self.assertTrue(na.shadow_enabled({"GOAT_NEWS_ABLATION_SHADOW": "1"}))

    def test_off_values(self):
        for val in ("0", "off", "OFF", "false", "no", "", " 0 "):
            self.assertFalse(
                na.shadow_enabled({"GOAT_NEWS_ABLATION_SHADOW": val}), val)

    def test_kill_switch_writes_no_sidecar(self):
        verdicts = _verdicts()
        before = copy.deepcopy(verdicts)
        with tempfile.TemporaryDirectory() as run:
            rep = na.run_shadow(run, verdicts,
                                env={"GOAT_NEWS_ABLATION_SHADOW": "0"})
            self.assertEqual(rep, {"enabled": False, "path": None,
                                   "error": None})
            self.assertFalse(os.path.exists(
                os.path.join(run, na.SIDECAR_NAME)))
        self.assertEqual(verdicts, before)


class TestRunShadow(unittest.TestCase):
    def test_writes_sidecar_and_never_mutates_input(self):
        verdicts = _verdicts()
        before = copy.deepcopy(verdicts)
        with tempfile.TemporaryDirectory() as run:
            rep = na.run_shadow(run, verdicts, top_n=1, env={})
            self.assertTrue(rep["enabled"])
            self.assertIsNone(rep["error"])
            self.assertEqual(rep["selections_scored"], 2)
            self.assertEqual(rep["selections_skipped"], 1)
            path = os.path.join(run, "news_ablation_shadow.json")
            self.assertEqual(rep["path"], path)
            with open(path, encoding="utf-8") as fh:
                record = json.load(fh)
            self.assertTrue(record["shadow_only"])
            self.assertEqual(record["kind"], "news_ablation_shadow")
            self.assertEqual(record["selections_scored"], 2)
            # No tmp file left behind by the atomic write.
            self.assertFalse(os.path.exists(path + ".tmp"))
        self.assertEqual(verdicts, before)

    def test_input_safe_even_if_ablate_mutated_its_argument(self):
        verdicts = _verdicts()
        before = copy.deepcopy(verdicts)
        record = {"selections_scored": 0, "selections_skipped": 0,
                  "rank_changed": 0, "topn_changed": 0,
                  "pick_changed": 0}

        def mutating_ablate(rows, top_n=20):
            rows[0]["market"] = "MUTATED"
            rows.clear()
            return record

        with tempfile.TemporaryDirectory() as run:
            with mock.patch.object(na, "ablate", mutating_ablate):
                rep = na.run_shadow(run, verdicts, env={})
            self.assertIsNone(rep["error"])
        self.assertEqual(verdicts, before)

    def test_fail_open_on_unwritable_run_dir(self):
        verdicts = _verdicts()
        before = copy.deepcopy(verdicts)
        with tempfile.TemporaryDirectory() as run:
            missing = os.path.join(run, "no-such-dir")
            rep = na.run_shadow(missing, verdicts, env={})
            self.assertTrue(rep["enabled"])
            self.assertIsNone(rep["path"])
            self.assertEqual(rep["error"], "FileNotFoundError")
        self.assertEqual(verdicts, before)

    def test_fail_open_records_type_only_never_message(self):
        verdicts = _verdicts()
        with tempfile.TemporaryDirectory() as run:
            with mock.patch.object(
                    na, "ablate",
                    side_effect=RuntimeError("secret-token-xyz")):
                rep = na.run_shadow(run, verdicts, env={})
            self.assertEqual(rep["error"], "RuntimeError")
            self.assertNotIn("secret-token-xyz", str(rep))
            self.assertFalse(os.path.exists(
                os.path.join(run, na.SIDECAR_NAME)))


class TestMergeMainWiring(unittest.TestCase):
    def test_merge_main_calls_run_shadow_after_p1_before_write(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "merge_main.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        p1 = src.index("run_p1_shadows")
        shadow = src.index("run_shadow(RUN, verdicts)")
        verdicts_write = src.index("os.path.join(RUN, 'verdicts.json')")
        # After p0/P1 settled the shipped picks, before verdicts.json.
        self.assertLess(p1, shadow)
        self.assertLess(shadow, verdicts_write)
        self.assertIn("GOAT_NEWS_ABLATION_SHADOW=0", src)


class TestCliUnchanged(unittest.TestCase):
    def test_cli_writes_beside_input_even_with_kill_switch_set(self):
        with tempfile.TemporaryDirectory() as run:
            src = os.path.join(run, "verdicts.json")
            with open(src, "w", encoding="utf-8") as fh:
                json.dump({"verdicts": _verdicts()}, fh)
            with mock.patch.dict(
                    os.environ, {"GOAT_NEWS_ABLATION_SHADOW": "0"}):
                self.assertEqual(na.main([src]), 0)
            self.assertTrue(os.path.exists(
                os.path.join(run, "news_ablation_shadow.json")))


if __name__ == "__main__":
    unittest.main()
