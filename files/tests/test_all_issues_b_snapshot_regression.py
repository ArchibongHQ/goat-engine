#!/usr/bin/env python3
"""All-issues package B: snapshot selection and slips regression guards.

Purpose: failing-first regression tests for appendix HL. Proves one
snapshot selection home prefers events_fresh_<date>.json and refuses the
stale events.json fallback while a fresh snapshot exists, freshness
monotonicity in data_honesty.reconcile, the promote_and_gate coverage
regression guard, and fail closed judged artefact hashes.

Inputs: temporary fixtures only. No live board, booking or network.
Exit: unittest/pytest status.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402
import data_honesty as dh  # noqa: E402
import engine_selfcheck as esc  # noqa: E402
import generation_producers as gp  # noqa: E402


FRESH_TS = "2026-12-31T09:26:00+00:00"
STALE_TS = "2026-12-30T21:12:00+00:00"


def _verdict(ts=FRESH_TS, odds=1.90, book_odds=1.90):
    return {
        "eventId": "sr:match:1", "home": "A", "away": "B",
        "league": "League", "level": "Senior", "verdict": "SELECTION",
        "market": "1X2", "market_family": "1x2", "outcome": "Home",
        "odds": odds, "specifier": "", "confidence": 55.0,
        "value_edge": 3.0, "raw_edge": 2.0, "implied_prob": 52.6,
        "thin_data": False, "story_data_100": 75,
        "odds_check": {"book_odds": book_odds, "checked_at": ts,
                       "checked": True},
        "odds_retrieved_at": ts,
        "rationale": "Model lambda H 1.60 / A 1.00.",
        "score_breakdown": {"data": 80, "confidence": 55, "edge": 55,
                            "lowvar": 50, "news": 70, "total": 60},
        "evaluated_families": {
            "1x2": {"selected": True,
                    "reason": "Priced. Selected: 1X2 Home."}}}


def _event(ts):
    return {"eventId": "sr:match:1", "home": "A", "away": "B",
            "odds": {"retrieved_at": ts, "markets": [
                {"name": "1X2", "specifier": "",
                 "outcomes": {"Home": 1.90, "Draw": 3.4,
                              "Away": 4.2}}]}}


class SnapshotSelectionTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        with open(os.path.join(self.dir, "events.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"events": [_event(STALE_TS)]}, f)

    def _write_fresh(self):
        with open(os.path.join(
                self.dir, "events_fresh_2026-12-31.json"), "w",
                encoding="utf-8") as f:
            json.dump({"events": [_event(FRESH_TS)]}, f)

    def test_fresh_snapshot_is_only_inventory_source(self):
        self._write_fresh()
        events = bg._load_events(self.dir)
        self.assertEqual(events["sr:match:1"]["odds"]["retrieved_at"],
                         FRESH_TS)

    def test_stale_events_fallback_refused_while_fresh_exists(self):
        self._write_fresh()
        with self.assertRaises(Exception) as caught:
            bg._load_events(self.dir, requested="events.json")
        self.assertIn("snapshot", str(caught.exception).lower())

    def test_no_fresh_snapshot_keeps_events_path(self):
        events = bg._load_events(self.dir)
        self.assertEqual(events["sr:match:1"]["odds"]["retrieved_at"],
                         STALE_TS)

    def test_gate_does_not_move_fresh_stamp_backwards(self):
        self._write_fresh()
        path = os.path.join(self.dir, "verdicts.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"verdicts": [_verdict()]}, f)
        bg.gate_board_file(path, run_dir=self.dir)
        with open(path, encoding="utf-8") as f:
            v = json.load(f)["verdicts"][0]
        self.assertEqual(v["odds_retrieved_at"], FRESH_TS)
        self.assertEqual(v["odds_check"]["checked_at"], FRESH_TS)


class FreshnessMonotonicityTests(unittest.TestCase):
    def test_reconcile_keeps_fresher_proven_stamp(self):
        v = _verdict()
        dh.reconcile(v, event=_event(STALE_TS))
        self.assertEqual(v["odds_retrieved_at"], FRESH_TS)
        self.assertEqual(v["odds_check"]["checked_at"], FRESH_TS)

    def test_stale_price_swap_does_not_borrow_fresh_stamp(self):
        v = _verdict(ts=STALE_TS, odds=2.10, book_odds=2.10)
        dh.reconcile(v, event=_event(FRESH_TS))
        self.assertEqual(v["odds_retrieved_at"], STALE_TS)
        self.assertTrue(v.get("needs_odds_refresh"))


class CoverageRegressionGuardTests(unittest.TestCase):
    def setUp(self):
        from test_selfcheck_swap_gate import swapped_board
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.date = "2026-12-11"
        leg = {"eventId": "sr:match:9", "market": "1X2",
               "outcome": "Home", "specifier": ""}
        with open(os.path.join(self.dir, "verdicts.json"), "w") as f:
            json.dump({"verdicts": [_verdict(ts=datetime.now(
                timezone.utc).isoformat())]}, f)
        with open(os.path.join(self.dir, "slips.json"), "w") as f:
            json.dump({"slips": [{"category": "fresh", "legs": [leg]}]}, f)
        with open(os.path.join(
                self.dir, "verifier_result_%s.json" % self.date), "w") as f:
            json.dump({"verdict": "PASS_WITH_SWAPS", "exit_code": 0}, f)
        with open(os.path.join(
                self.dir, "swapped_verdicts_%s.json" % self.date),
                "w") as f:
            json.dump(swapped_board(), f)
        with open(os.path.join(
                self.dir, "swapped_slips_%s.json" % self.date), "w") as f:
            json.dump({"slips": [{"category": "swapped",
                                  "legs": [leg]}]}, f)
        with open(os.path.join(self.dir, "build_report.py"), "w") as f:
            f.write("import json\n"
                    "json.dump({'slips': [{'category': 'rebuilt',"
                    " 'legs': []}]}, open('slips.json', 'w'))\n")

    def test_forced_empty_rebuild_quarantines_and_names_stage(self):
        with self.assertRaises(RuntimeError) as caught:
            esc.promote_and_gate(self.dir, self.date)
        msg = str(caught.exception)
        self.assertIn("coverage regression", msg)
        self.assertIn("slips rebuild", msg)
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "slips.json")))
        self.assertTrue(os.path.exists(os.path.join(
            self.dir, "slips.json.pre-gate-stale")))


class JudgedHashBindingTests(unittest.TestCase):
    def _artefacts(self):
        verdicts = json.dumps({"verdicts": []}).encode("utf-8")
        slips = json.dumps({"slips": []}).encode("utf-8")
        return {"verdicts": verdicts, "slips": slips,
                "report": b"<html></html>",
                "quality_control": b"{}"}

    def test_null_judged_fingerprint_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = os.path.join(folder, gp.LEDGER_NAME)
            with self.assertRaises(ValueError) as caught:
                gp.record_gate_at_source(
                    "validator", {"status": "pass"},
                    generation_id="gen-1", ledger_path=ledger,
                    producer=gp.PRODUCERS["validator"])
            self.assertIn("fingerprint", str(caught.exception).lower())

    def test_empty_judged_artefact_hashes_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            ledger = os.path.join(folder, gp.LEDGER_NAME)
            with self.assertRaises(ValueError) as caught:
                gp.record_gate_at_source(
                    "validator", {"status": "pass"},
                    generation_id="gen-1", ledger_path=ledger,
                    producer=gp.PRODUCERS["validator"],
                    judged_board_fingerprint_sha256="f" * 64,
                    judged_artefact_sha256={})
            self.assertIn("judged", str(caught.exception).lower())
            self.assertIn("fail closed", str(caught.exception).lower())


if __name__ == "__main__":
    unittest.main()
