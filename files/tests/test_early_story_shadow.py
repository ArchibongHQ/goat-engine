"""Early story shadow: record-only contract + Batch A gate unchanged."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import early_story_shadow as sh


def story(market="Draw Or Over X.5", outcome="Yes", conf_adj=0.585,
          p_fair=0.50, raw=6.6):
    return {"eventId": "sr:match:1", "selection": {
        "story": "RESULT_TOTALS", "market": market, "outcome": outcome,
        "specifier": "total=2.5", "odds": 1.43, "p_fair": p_fair,
        "raw_edge_pts": raw, "eligible": True,
        "score": {"confidence_adj": conf_adj}}}


EARLY = [{"eventId": "sr:match:1", "home": "A", "away": "B",
          "market": "Draw No Bet", "outcome": "Home", "odds": 1.65,
          "value_edge": 30.0, "raw_edge": 20.0, "confidence": 65.0}]


class TestEarlyStoryShadow(unittest.TestCase):
    def test_would_swap_when_story_differs_and_gate_passes(self):
        rows = sh.shadow_rows(EARLY, {"sr:match:1": story()})
        self.assertTrue(rows[0]["record_only"])
        self.assertTrue(rows[0]["would_swap"])
        self.assertAlmostEqual(
            rows[0]["story_pick"]["calibrated_edge"], 8.5)

    def test_gate_unchanged_floor_cap_edge(self):
        for kw, reason in [
                ({"conf_adj": 0.39}, "below_confidence_floor"),
                ({"raw": 26.0}, "raw_edge_quarantine"),
                ({"conf_adj": 0.49}, "no_positive_calibrated_edge")]:
            rows = sh.shadow_rows(EARLY, {"sr:match:1": story(**kw)})
            self.assertFalse(rows[0]["story_gate_pass"])
            self.assertIn(reason, rows[0]["story_gate_reasons"])
            self.assertFalse(rows[0]["would_swap"])
        self.assertEqual(sh.CONFIDENCE_FLOOR, 40.0)
        self.assertEqual(sh.RAW_EDGE_CAP, 25.0)

    def test_no_story_pick_counted_not_invented(self):
        rows = sh.shadow_rows(EARLY, {})
        self.assertIsNone(rows[0]["story_pick"])
        self.assertEqual(rows[0]["story_gate_reasons"], ["no_story_pick"])

    def test_run_writes_shadow_files_fail_open_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(sh.run(d)["status"], "inputs_missing")
            json.dump({"verdicts": EARLY},
                      open(os.path.join(d, "early_verdicts.json"), "w"))
            json.dump({"verdicts": [story()]},
                      open(os.path.join(d, "story_verdicts.json"), "w"))
            s = sh.run(d)
            self.assertEqual(s["status"], "ok")
            self.assertEqual(s["would_swap"], 1)
            self.assertTrue(os.path.exists(
                os.path.join(d, "early_story_shadow.jsonl")))

    def test_no_driver_imports_shadow(self):
        here = os.path.dirname(__file__)
        for name in os.listdir(os.path.join(here, "..")):
            if name.endswith(".py") and name != "early_story_shadow.py":
                src = open(os.path.join(here, "..", name),
                           encoding="utf-8", errors="ignore").read()
                self.assertNotIn("early_story_shadow", src, name)


if __name__ == "__main__":
    unittest.main()
