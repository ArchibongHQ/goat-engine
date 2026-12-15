"""Test ids use real-format Sportradar ids: short synthetic ids are quarantined from the live paired feed (15 Dec 2026 truth slice).

Goals-rich paired feed + shadow settlement wiring (P0-6 follow-up).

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
            [_leg("sr:match:76365921"), _leg("sr:match:76365922"), _leg("sr:match:76365923")],
            [_leg("sr:match:76365921"), _leg("sr:match:76365924")])
        self.assertEqual(len(rows), 2)
        self.assertEqual((uw, uwo), (1, 0))
        self.assertEqual(rows[1]["with"]["eventId"], "sr:match:76365922")
        self.assertEqual(rows[1]["without"]["eventId"], "sr:match:76365924")
        self.assertEqual(rows[0]["with"]["outcome"], "Over 1.5")

    def test_record_is_idempotent_per_date_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            ps.record_pending(run, "2026-12-14", "three_odds",
                              [_leg("sr:match:76365921")], [_leg("sr:match:76365922")])
            ps.record_pending(run, "2026-12-14", "goal_rush",
                              [_leg("sr:match:76365921")], [_leg("sr:match:76365922")])
            ps.record_pending(run, "2026-12-14", "three_odds",
                              [_leg("sr:match:76365929")], [_leg("sr:match:76365928")])
            rows = ps._read_jsonl(os.path.join(run, ps.PENDING_NAME))
            self.assertEqual(len(rows), 2)
            three = [r for r in rows if r["category"] == "three_odds"]
            self.assertEqual(three[0]["with"]["eventId"], "sr:match:76365929")

    def test_kill_switch_and_category_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            self.assertIsNone(ps.record_pending(
                run, "2026-12-14", "three_odds", [_leg("sr:match:76365921")],
                [_leg("sr:match:76365922")],
                env={"GOAT_PAIRED_SETTLEMENT": "0"}))
            self.assertIsNone(ps.record_pending(
                run, "2026-12-14", "top_5", [_leg("sr:match:76365921")],
                [_leg("sr:match:76365922")]))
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
            [_leg("sr:match:76365921", 1.30), _leg("sr:match:76365923", 1.40),
             _leg("sr:match:76365925", 1.20)],
            [_leg("sr:match:76365922", 1.25), _leg("sr:match:76365924", 1.50),
             _leg("sr:match:76365926", 1.20)])
        _write(os.path.join(run, "scores.json"), {"picks": [
            {"eventId": "sr:match:76365921", "market": "1X2", "outcome": "Home",
             "result": "2-1",
             "grade": {"outcome": "W", "profit_units": 0.8},
             "clv": {"closing_odds": 1.75}},
            {"eventId": "sr:match:76365922", "market": "Over/Under",
             "outcome": "Over 1.5", "result": "1-0",
             "grade": {"outcome": "L", "profit_units": -1.0},
             "clv": {}},
            {"eventId": "sr:match:76365923", "market": "Over/Under",
             "outcome": "Over 1.5", "result": "0-0",
             "grade": {"outcome": "L", "profit_units": -1.0},
             "clv": {}},
            {"eventId": "sr:match:76365924", "market": "Over/Under",
             "outcome": "Over 1.5", "result": "3-1",
             "grade": {"outcome": "W", "profit_units": 0.5},
             "clv": {"closing_odds": 1.45}},
        ]})
        ps._write_jsonl(os.path.join(run, "shadow_books.jsonl"), [
            {"book": "global_argmax", "fixture_id": "sr:match:76365922",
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


class TestShadowSlipsAndFlag(unittest.TestCase):
    def test_shadow_slip_parity_and_no_booking(self):
        # Same pool minus bonus: shadow legs are exactly the
        # pre-bonus accumulate legs handed in; record-only by
        # construction, no code can be minted from the record.
        live = [_leg("sr:match:76365921", 1.30), _leg("sr:match:76365922", 1.25)]
        without = [_leg("sr:match:76365921", 1.30), _leg("sr:match:76365923", 1.40)]
        rec = ps.shadow_slip_record("2026-12-14", "three_odds",
                                    live, without)
        self.assertEqual([l["eventId"] for l in rec["shadow_legs"]],
                         ["sr:match:76365921", "sr:match:76365923"])
        self.assertFalse(rec["same_legs"])
        self.assertTrue(rec["record_only"])
        self.assertFalse(rec["bookable"])
        self.assertIsNone(rec["booking_code"])
        self.assertAlmostEqual(rec["shadow_combined_odds"], 1.30 * 1.40)
        # No booker reads the shadow file.
        here = os.path.dirname(os.path.abspath(__file__))
        for name in ("book_slips_api.py", "book_main_slips.py",
                     "book_early_slips.py"):
            path = os.path.join(here, "..", name)
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    self.assertNotIn("goals_rich_shadow_slips",
                                     f.read(), name)

    def test_identity_first_pairing(self):
        rows, uw, uwo = ps.paired_rows(
            "2026-12-14", "goal_rush",
            [_leg("sr:match:76365922"), _leg("sr:match:76365921")],
            [_leg("sr:match:76365921"), _leg("sr:match:76365923")])
        self.assertEqual((uw, uwo), (0, 0))
        by_with = {r["with"]["eventId"]: r["without"]["eventId"]
                   for r in rows}
        self.assertEqual(by_with["sr:match:76365921"], "sr:match:76365921")
        self.assertEqual(by_with["sr:match:76365922"], "sr:match:76365923")
        self.assertTrue(all(r["source"] == "live" for r in rows))

    def test_shadow_slip_settles_leg_by_leg(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            ps.record_shadow_slip(
                run, "2026-12-14", "three_odds",
                [_leg("sr:match:76365921", 1.30), _leg("sr:match:76365922", 1.25)],
                [_leg("sr:match:76365921", 1.30), _leg("sr:match:76365923", 1.40)])
            _write(os.path.join(run, "scores.json"), {"picks": [
                {"eventId": "sr:match:76365921", "market": "Over/Under",
                 "outcome": "Over 1.5", "result": "2-1",
                 "grade": {"outcome": "W", "profit_units": 0.30},
                 "clv": {}},
                {"eventId": "sr:match:76365922", "market": "Over/Under",
                 "outcome": "Over 1.5", "result": "1-0",
                 "grade": {"outcome": "L", "profit_units": -1.0},
                 "clv": {}},
                {"eventId": "sr:match:76365923", "market": "1X2",
                 "outcome": "Home", "result": "3-1",
                 "grade": {"outcome": "W", "profit_units": 0.9},
                 "clv": {}},
            ]})
            summary = ps.settle_shadow_slips(run)
            self.assertEqual(summary["slips_settled"], 1)
            settled = ps._read_jsonl(
                os.path.join(run, ps.SHADOW_SETTLED_NAME))[0]
            self.assertAlmostEqual(settled["live_profit_units"], -0.70)
            self.assertAlmostEqual(settled["shadow_profit_units"],
                                   0.30 + 0.40)
            self.assertIsNone(settled["booking_code"])

    def test_harm_flag_same_day_human_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp)
            report = {"status": "HARM",
                      "primary_pooled": {"n": 40,
                                         "mean_diff_per_unit": -0.5,
                                         "cs_lo": -0.9, "cs_hi": -0.1},
                      "delta_harm_per_unit": 0.02,
                      "recommendation": "flag SAME DAY"}
            path = ps.write_harm_flag(run, "2026-12-14", report)
            self.assertTrue(os.path.exists(path))
            with open(path, encoding="utf-8") as f:
                flag = json.load(f)
            self.assertTrue(flag["flagged_same_day"])
            self.assertFalse(flag["kill_switch_flipped"])
            self.assertTrue(flag["kill_switch_human_only"])
            self.assertFalse(flag["decides"])
            self.assertIsNone(ps.write_harm_flag(
                run, "2026-12-14", {"status": "OK"}))


class TestReconstruct(unittest.TestCase):
    def _slips(self, run, note, legs, cat="three_odds"):
        _write(os.path.join(run, "slips.json"),
               {"date": "2026-12-13", "slips": [
                   {"category": cat, "note": note, "legs": legs}]})

    def test_shadow_mode_reconstruction_labelled_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, "2026-12-13")
            legs = [{"eventId": "sr:match:76365921", "market": "Over/Under",
                     "outcome": "Over 1.5", "odds": 1.20},
                    {"eventId": "sr:match:76365922", "market": "Over/Under",
                     "outcome": "Over 1.5", "odds": 1.25}]
            self._slips(run, "goals-rich shadow (F-352): pool 10, "
                        "bonused 3; would-be three_odds legs "
                        "['sr:match:76365921', 'sr:match:76365929']; ranking-only",
                        legs)
            _write(os.path.join(run, "outcome_rows.json"), {"rows": [
                {"eventId": "sr:match:76365921", "market": "Over/Under",
                 "outcome": "Over 1.5", "grade": "W",
                 "profit_units": 0.20, "result": "2-0"},
                {"eventId": "sr:match:76365922", "market": "Over/Under",
                 "outcome": "Over 1.5", "grade": "W",
                 "profit_units": 0.25, "result": "3-0"},
                {"eventId": "sr:match:76365929", "market": "Away O/U",
                 "outcome": "Over 1.5", "grade": "L",
                 "profit_units": -1.0, "result": "0-0"},
            ]})
            out = ps.reconstruct_pairs(run, "2026-12-13")
            self.assertEqual(out["reconstructed"], 2)
            self.assertEqual(out["settled"], 2)
            rows = ps._read_jsonl(
                os.path.join(run, ps.RECONSTRUCTED_NAME))
            self.assertTrue(all(r["source"] == "reconstructed"
                                for r in rows))
            diffs = sorted(r["profit_with"] - r["profit_without"]
                           for r in rows)
            self.assertEqual(diffs, [-1.25, 0.0])
            # never written into the live feed
            self.assertFalse(os.path.exists(
                os.path.join(run, ps.PAIRED_NAME)))

    def test_promoted_bonused_not_reconstructable(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, "2026-12-13")
            self._slips(run, "goals-rich promoted (F-352): pool 10, "
                        "bonused 2; would-be three_odds legs "
                        "['sr:match:76365921']; ranking-only",
                        [{"eventId": "sr:match:76365921", "odds": 1.20}])
            out = ps.reconstruct_pairs(run, "2026-12-13")
            self.assertEqual(out["reconstructed"], 0)
            self.assertEqual(out["not_reconstructable"], 1)

    def test_promoted_zero_bonus_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _run(tmp, "2026-12-14")
            self._slips(run, "goals-rich promoted (F-352): pool 22, "
                        "bonused 0; would-be three_odds legs "
                        "['sr:match:76365921']; ranking-only",
                        [{"eventId": "sr:match:76365921", "odds": 1.20}])
            out = ps.reconstruct_pairs(run, "2026-12-14")
            self.assertEqual(out["reconstructed"], 1)
            self.assertEqual(out["pending"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
