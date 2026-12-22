"""22 Dec 2026 resume: three causes behind the validation withhold.

The re-audit repair ran in memory only, so the self check still saw
the audit stub and fallthroughs changed forty six picks. A D-42
nonsenior_thin no-bet was resurrected by the re-gate because the gate
only recognised d42-prefixed codes. The calibration freeze was never
wired into the run chain, so validation failed on the missing file.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate  # noqa: E402
import build_report  # noqa: E402
import stage_run_chain  # noqa: E402


class BoardResumeCausesTest(unittest.TestCase):
    def test_nonsenior_thin_no_bet_stays_gated(self):
        v = {"verdict": "NO_BET", "no_bet_reason_code": "nonsenior_thin",
             "home": "Barnet FC", "away": "Leicester",
             "league": "EFL Trophy",
             "level": "Senior", "thin_data": True,
             "data_score_published": 39.0,
             "score_breakdown": {"data": 39.0}, "market": None}
        self.assertEqual(board_gate._no_market_or_data(v),
                         "nonsenior_thin")

    def test_repaired_verdicts_are_written_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = {"date": "2026-12-22", "verdicts": []}
            verdicts = [{"eventId": "sr:match:1", "verdict": "SELECTION",
                         "goal_verifier": {"evidence_audit": {
                             "verdict": "SUPPORTED"}}}]
            stats = {"reaudited": 1, "downgraded": 0, "stale": 0,
                     "no_audit": 0, "reaudit_failed": 0}
            wrote = build_report.persist_repaired_verdicts(
                doc, verdicts, stats, base=tmp)
            self.assertTrue(wrote)
            saved = json.load(open(os.path.join(tmp, "verdicts.json")))
            self.assertEqual(saved["verdicts"][0]["goal_verifier"]
                             ["evidence_audit"]["verdict"], "SUPPORTED")

    def test_unchanged_verdicts_are_not_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats = {"reaudited": 0, "downgraded": 0, "stale": 0,
                     "no_audit": 0, "reaudit_failed": 0}
            wrote = build_report.persist_repaired_verdicts(
                {"verdicts": []}, [], stats, base=tmp)
            self.assertFalse(wrote)
            self.assertFalse(os.path.exists(
                os.path.join(tmp, "verdicts.json")))

    def test_stage_chain_freezes_calibration(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-22")
            os.makedirs(run_dir)
            result = stage_run_chain.freeze_calibration_for_run(run_dir)
            self.assertIsNotNone(result)
            path, created = result
            self.assertTrue(created)
            self.assertTrue(os.path.isfile(path))
            again = stage_run_chain.freeze_calibration_for_run(run_dir)
            self.assertFalse(again[1])


if __name__ == "__main__":
    unittest.main()
