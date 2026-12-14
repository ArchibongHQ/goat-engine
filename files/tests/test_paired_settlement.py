"""Goals-rich paired feed + shadow settlement wiring (P0-6 follow-up).

Covers: slot pairing + unpaired tails, idempotent record_pending,
kill switch, settlement via grade lookup and via final-score totals
fallback, still-pending honesty, cumulative carry-forward across run
folders, harm report written, shadow_books settled + evaluated.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..")))

import paired_settlement as ps


def _leg(eid, odds=1.30):
    return {"eventId": eid, "ft_over15_odds": odds}


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def _run(tmp, date="2026-12-14"):
    run = os.path.join(tmp, date)
    os.makedirs(run)
    return run


class TestRecordPending(unittest.TestCase):
    def test_pairs_by_slot_and_counts_unpaired(self):
        rows, uw, uwo = ps.paired_rows(
            "2026-12-14", "three_odds",
            [_leg("sr:match:1"), _leg("sr:match:2"), _leg("sr:match:3")],
            [_leg("sr:match:1"), _leg("sr:match:4")])
        self.assertEqual(len(rows), 2)
        self.assertEqual((uw, uwo), (1, 0))
        self.assertEqual(rows[1]["with"]["eventId"], "sr:match:2")
        self.assertEqual(rows[1]["without"]["eventId"], "sr:match:4")
        self.assertEqual(rows[0]["with"]["outcome"], "Over 1.5")

    def test_record_is_idempotent_per_date_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            ps.record_pending(run, "2026-12-14", "three_odds",
                              [_leg("sr:match:1")], [_leg("sr:match:2")])
            ps.record_pending(run, "2026-12-14", "goal_rush",
                              [_leg("sr:match:1")], [_leg("sr:match:2")])
            ps.record_pending(run, "2026-12-14", "three_odds",
                              [_leg("sr:match:9")], [_leg("sr:match:8")])
            rows = ps._read_jsonl(os.path.join(run, ps.PENDING_NAME))
            self.assertEqual(len(rows), 2)
            three = [r for r in rows if r["category"] == "three_odds"]
            self.assertEqual(three[0]["with"]["eventId"], "sr:match:9")

    def test_kill_switch_and_category_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            self.assertIsNone(ps.record_pending(
                run, "2026-12-14", "three_odds", [_leg("sr:match:1")],
                [_leg("sr:match:2")],
                env={"GOAT_PAIRED_SETTLEMENT": "0"}))
            self.assertIsNone(ps.record_pending(
                run, "2026-12-14", "top_5", [_leg("sr:match:1")],
                [_leg("sr:match:2")]))
            self.assertFalse(os.path.exists(
                os.path.join(run, ps.PENDING_NAME)))


class TestSettleRun(unittest.TestCase):
    def _fixture(self, tmp):
        run = _run(tmp)
        # slot0: with wins (score 2-1 via totals fallback: pick was a
        # different market), without loses (grade lookup).
        # slot1: both graded in scores. slot2: no result -> pending.
        ps.record_pending(
            run, "2026-12-14", "three_odds",
            [_leg("sr:match:1", 1.30), _leg("sr:match:3", 1.40),
             _leg("sr:match:5", 1.20)],
            [_leg("sr:match:2", 1.25), _leg("sr:match:4", 1.50),
             _leg("sr:match:6", 1.20)])
        _write(os.path.join(run, "scores.json"), {"picks": [
            {"eventId": "sr:match:1", "market": "1X2", "outcome": "Home",
             "result": "2-1",
             "grade": {"outcome": "W", "profit_units": 0.8},
             "clv": {"closing_odds": 1.75}},
            {"eventId": "sr:match:2", "market": "Over/Under",
             "outcome": "Over 1.5", "result": "1-0",
             "grade": {"outcome": "L", "profit_units": -1.0},
             "clv": {}},
            {"eventId": "sr:match:3", "market": "Over/Under",
             "outcome": "Over 1.5", "result": "0-0",
             "grade": {"outcome": "L", "profit_units": -1.0},
             "clv": {}},
            {"eventId": "sr:match:4", "market": "Over/Under",
             "outcome": "Over 1.5", "result": "3-1",
             "grade": {"outcome": "W", "profit_units": 0.5},
             "clv": {"closing_odds": 1.45}},
        ]})
        ps._write_jsonl(os.path.join(run, "shadow_books.jsonl"), [
            {"book": "global_argmax", "fixture_id": "sr:match:2",
             "date": "2026-12-14", "status": "recorded",
             "shadow": {"market": "Over/Under", "outcome": "Over 1.5",
                        "specifier": "total=1.5", "odds": 1.25,
                        "model_p": 0.7, "family": "totals"},
             "live": {"market": "Over/Under", "outcome": "Over 1.5",
                      "specifier": "total=1.5", "odds": 1.25,
                      "model_p": 0.7, "family": "totals"},
             "same_as_live": True, "settleable": True}])
        return run

    def test_settles_paired_harm_and_shadow(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self._fixture(tmp)
            summary = ps.settle_run(run, "2026-12-14")
            self.assertEqual(summary["settled_today"], 2)
            self.assertEqual(summary["still_pending"], 1)
            self.assertEqual(summary["cumulative_paired"], 2)
            rows = ps._read_jsonl(os.path.join(run, ps.PAIRED_NAME))
            self.assertAlmostEqual(rows[0]["profit_with"], 0.30)
            self.assertAlmostEqual(rows[0]["profit_without"], -1.0)
            self.assertAlmostEqual(rows[1]["profit_with"], -1.0)
            self.assertAlmostEqual(rows[1]["profit_without"], 0.5)
            with open(summary["harm_path"], encoding="utf-8") as f:
                harm = json.load(f)
            self.assertEqual(harm["primary_pooled"]["n"], 2)
            self.assertEqual(harm["status"], "INSUFFICIENT")
            self.assertEqual(summary["shadow"]["settled_paired"], 1)
            self.assertTrue(os.path.exists(os.path.join(
                run, "shadow_books_evaluation.json")))

    def test_cumulative_carry_forward_and_kill_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self._fixture(tmp)
            ps.settle_run(run, "2026-12-14")
            run2 = _run(tmp, "2026-12-15")
            _write(os.path.join(run2, "scores.json"), {"picks": []})
            summary = ps.settle_run(run2, "2026-12-15")
            self.assertEqual(summary["settled_today"], 0)
            self.assertEqual(summary["cumulative_paired"], 2)
            killed = ps.settle_run(
                run2, "2026-12-15",
                env={"GOAT_PAIRED_SETTLEMENT": "off"})
            self.assertEqual(killed, {"enabled": False})


if __name__ == "__main__":
    unittest.main(verbosity=2)
