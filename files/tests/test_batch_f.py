"""Batch F: calibration sample hygiene, quota budget, FotMob landed-row
verification, WAL policy, register drift and DB/pin agreement."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import calibration_sample as cs
import db_health
import settlement_backlog
import sharp_closing as sharp


def day(date, sel, graded, win=0, loss=0, board="delivered board"):
    return {"date": date, "board": board,
            "picks": {"selections": sel, "graded": graded,
                      "win": win, "loss": loss, "push": graded - win - loss,
                      "no_result": sel - graded, "not_gradeable": 0},
            "brier_primary": {"model": 0.24, "market": 0.21}}


TRACKER = {"days": [day("2026-12-04", 228, 200, 161, 38),
                    day("2026-12-05", 615, 546, 450, 94),
                    day("2026-12-06", 612, 353, 202, 151),
                    day("2026-12-07", 109, 56, 31, 24),
                    day("2026-12-08", 166, 157, 100, 56),
                    day("2026-12-09", 142, 140, 91, 49),
                    day("2026-12-10", 100, 99, 60, 38)]}


class TestCalibrationSample(unittest.TestCase):
    def test_non_comparable_marked_and_excluded(self):
        marked, counts = cs.mark_tracker_rows(TRACKER)
        by_date = {d["date"]: d for d in marked["days"]}
        self.assertFalse(by_date["2026-12-05"]["comparable"])
        self.assertFalse(by_date["2026-12-06"]["calibration_eligible"])
        self.assertTrue(by_date["2026-12-07"]["calibration_eligible"])
        self.assertEqual(counts["before"]["days"], 7)
        self.assertEqual(counts["after"]["days"], 5)
        self.assertEqual(counts["excluded_dates"],
                         ["2026-12-05", "2026-12-06"])
        self.assertEqual(counts["after"]["graded"], 200 + 56 + 157 + 140 + 99)

    def test_heldout_split_disjoint_and_delivered_only(self):
        fit, held = cs.split_fit_heldout(TRACKER["days"])
        fit_dates = {d["date"] for d in fit}
        held_dates = {d["date"] for d in held}
        self.assertFalse(fit_dates & held_dates)
        self.assertNotIn("2026-12-05", fit_dates | held_dates)
        self.assertTrue(held_dates)
        self.assertLess(max(fit_dates), min(held_dates))

    def test_backlog_counts_259_and_53(self):
        now = datetime(2026, 12, 11, 13, 4, tzinfo=timezone.utc)
        backlog = cs.settlement_backlog(TRACKER["days"], now=now)
        by_date = {r["date"]: r["ungraded"] for r in backlog["rows"]}
        self.assertEqual(by_date["2026-12-06"], 259)
        self.assertEqual(by_date["2026-12-07"], 53)
        self.assertNotIn("2026-12-10", by_date)  # under 48h old

    def test_sweep_default_read_only(self):
        out = settlement_backlog.sweep(TRACKER)
        self.assertFalse(out["executed"])
        self.assertEqual(out["results"], [])

    def test_band_overconfidence_and_brier_skill(self):
        bands = cs.band_overconfidence(
            [{"band": "70-80%", "claimed": 0.75, "hit_rate": 0.61,
              "n_graded": 10}])
        self.assertAlmostEqual(bands[0]["overconfidence_gap"], 0.14)
        skill = cs.brier_skill_vs_market(TRACKER["days"])
        self.assertAlmostEqual(skill["brier_skill_vs_market"],
                               1 - 0.24 / 0.21)
        self.assertNotIn("2026-12-06", skill["days"])


class TestQuotaBudget(unittest.TestCase):
    def test_budget_file_split_sums_to_quota(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "oddspapi_quota_budget.json")
        budget = json.load(open(path))
        self.assertEqual(budget["discovery_budget"]
                         + budget["closing_reserve"],
                         budget["monthly_quota"])
        self.assertEqual(budget["month"], sharp.QUOTA_BUDGET_MONTH)

    def test_discovery_cannot_borrow_closing_reserve(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = sharp.SharpQuotaTracker(os.path.join(tmp, "q.json"))
            for _ in range(sharp.DISCOVERY_BUDGET):
                self.assertTrue(tracker.record_discovery("2027-01"))
            self.assertFalse(tracker.record_discovery("2027-01"))
            summary = tracker.monthly_summary("2027-01")
            self.assertEqual(summary["closing_reserve"], 200)
            self.assertEqual(summary["discovery_remaining"], 0)


class TestDbHealth(unittest.TestCase):
    def test_wal_policy_and_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "h.db")
            con = db_health.configure_loader_connection(sqlite3.connect(db))
            con.execute("CREATE TABLE t (x)")
            con.execute("INSERT INTO t VALUES (1)")
            con.commit()
            limit = con.execute("PRAGMA journal_size_limit").fetchone()[0]
            self.assertEqual(limit, db_health.JOURNAL_SIZE_LIMIT)
            busy, _frames, _done = db_health.wal_checkpoint_truncate(con)
            self.assertEqual(busy, 0)
            con.close()
            report = db_health.wal_report(db)
            self.assertEqual(report["wal_bytes"], 0)

    def test_register_drift_exact_remaining(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a.md"), os.path.join(tmp, "b.md")
            open(a, "w").write("### F-001 — x\nbody\n### F-002 — y\nsame\n")
            open(b, "w").write("### F-002 — y\nsame\n### F-003 — z\nbody\n")
            drift = db_health.register_drift(a, b)
            self.assertEqual(drift["only_in_a"], ["F-001"])
            self.assertEqual(drift["only_in_b"], ["F-003"])
            self.assertFalse(drift["clean"])

    def test_db_pin_agreement(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            manifest = {"master_version": "v6",
                        "frozen_gate_status": {"board_hash": "abc"}}
            mpath = os.path.join(tmp, "manifest.json")
            blob = json.dumps(manifest).encode()
            open(mpath, "wb").write(blob)
            db = os.path.join(tmp, "h.db")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE golden_master (master_version TEXT,"
                        " board_hash TEXT, manifest_sha256 TEXT)")
            con.execute("INSERT INTO golden_master VALUES (?,?,?)",
                        ("v6", "abc", hashlib.sha256(blob).hexdigest()))
            con.execute("INSERT INTO golden_master VALUES ('v5','abc','old')")
            con.commit(); con.close()
            verdict = db_health.db_pin_check(db, mpath)
            self.assertTrue(verdict["agree"])
            self.assertEqual(verdict["stale_rows"], ["v5"])


class TestFotmobVerification(unittest.TestCase):
    def test_verify_rows_landed_counts_on_disk(self):
        import fotmob_xg_refresh as fxr
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rows.json")
            json.dump({"rows": [{"team": "Arsenal"}, {"team": "Chelsea"}]},
                      open(path, "w"))
            landed, total = fxr.verify_rows_landed(path, ["Arsenal", "Leeds"])
            self.assertEqual((landed, total), (1, 2))
            self.assertTrue(fxr._has_401("HTTP 401 unauthorised"))
            self.assertFalse(fxr._has_401("ok", None))


if __name__ == "__main__":
    unittest.main()
