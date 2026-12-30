#!/usr/bin/env python3
"""Issue 7: producer to consumer scored bundle adapter.

Producer (files/scored_bundle_producer.py, merged PR 1200) emits the
validator shape. Homepage consumer
(app/web-home/tools/scored_bundle_consumer.py) demands a different
closed shape with total pushes and an HMAC signature, which the
producer bundle does not carry. The adapter must bridge them from
real records only: pushes recomputed from scores rows, wins and
losses cross-checked, metrics unavailable below their bars, and any
mismatch refused by name instead of printed.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "app" / "web-home" / "tools"))
import scored_bundle_adapter as adapter  # noqa: E402
import scored_bundle_consumer as consumer  # noqa: E402
import scored_bundle_producer as producer  # noqa: E402
from test_scored_bundle_producer import pick, scores_doc  # noqa: E402

KEY = b"adapter-test-key-not-a-secret"
NOW = datetime(2026, 12, 30, 9, 0, tzinfo=timezone(timedelta(hours=1)))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = os.path.join(self.tmp.name, "runs")
        os.makedirs(self.runs)
        self.tracker = os.path.join(self.tmp.name, "tracker.json")
        with open(self.tracker, "w") as fh:
            json.dump({"days": [{"date": "2026-12-22"},
                                {"date": "2026-12-23"}]}, fh)
        self.write_day("2026-12-22", [pick("W"), pick("L"), pick("P")])
        self.write_day("2026-12-23", [pick("W"), pick("P")])
        self.write_day("2026-12-24",
                       [pick("W"), pick("W"), pick("L"), pick("V")])

    def tearDown(self):
        self.tmp.cleanup()

    def write_day(self, date_iso, picks):
        folder = os.path.join(self.runs, date_iso)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "scores.json"), "w") as fh:
            json.dump(scores_doc(date_iso, picks), fh)

    def produced(self):
        return producer.build_bundle(
            tracker_path=self.tracker, runs_dir=self.runs,
            edition_date="2026-12-24",
            generation_ids=["gen-2026-12-24"],
            generated_at_wat="2026-12-30T08:00:00+01:00",
            signed_at_wat="2026-12-30T08:05:00+01:00",
            scoring_owner_role="Scoring Owner",
            evaluator_role="Independent Evaluator")

    def adapt(self, bundle=None):
        return adapter.adapt_bundle(
            bundle if bundle is not None else self.produced(),
            tracker_path=self.tracker, runs_dir=self.runs, key=KEY)

    def test_adapter_output_loads_in_consumer(self):
        out = self.adapt()
        loaded = consumer.load_bundle(out, key=KEY, now=NOW)
        self.assertEqual(loaded["latest_scored_date"], "2026-12-24")
        self.assertEqual(loaded["scored_days"], 3)
        self.assertEqual(loaded["target_days"], 30)
        # Wins 4, losses 2 from producer; pushes 2 recomputed from
        # scores rows (one on 22 Dec, one on 23 Dec, none on 24 Dec).
        self.assertEqual((loaded["wins"], loaded["losses"],
                          loaded["pushes"]), (4, 2, 2))
        self.assertFalse(loaded["synthetic"])
        html = consumer.render_section(loaded)
        self.assertIn("4 won, 2 lost, 2 push", html)

    def test_metrics_unavailable_below_bars_never_zero(self):
        out = self.adapt()
        for name in consumer.METRICS:
            metric = out["metrics"][name]
            self.assertEqual(metric["status"], "unavailable", name)
            self.assertIsNone(metric["value"], name)
            self.assertIsNone(metric["denominator"], name)
            self.assertEqual(metric["reason"],
                             "not publicly available", name)
        self.assertEqual(out["claims_evidence"]["per_bin_min_resolved"], 0)
        self.assertIsNone(out["claims_evidence"]["hit_rate_ci95_pct"])

    def test_tampered_producer_bundle_refused(self):
        bundle = self.produced()
        bundle["calibration"]["wins"] = 99
        with self.assertRaises(adapter.AdapterRefusal):
            self.adapt(bundle)

    def test_scores_disagreeing_with_bundle_refused(self):
        bundle = self.produced()
        # Rewrite a scored day after production: rows no longer prove
        # the bundle counts, so the adapter refuses by name.
        self.write_day("2026-12-22", [pick("W"), pick("W"), pick("P")])
        with self.assertRaises(adapter.AdapterRefusal) as ctx:
            self.adapt(bundle)
        self.assertIn("disagree", str(ctx.exception))

    def test_missing_scores_refused_by_name(self):
        bundle = self.produced()
        os.remove(os.path.join(self.runs, "2026-12-23", "scores.json"))
        with self.assertRaises(adapter.AdapterRefusal) as ctx:
            self.adapt(bundle)
        self.assertIn("2026-12-23", str(ctx.exception))

    def test_no_key_refused(self):
        with self.assertRaises(adapter.AdapterRefusal):
            adapter.adapt_bundle(self.produced(),
                                 tracker_path=self.tracker,
                                 runs_dir=self.runs, key=b"")


if __name__ == "__main__":
    unittest.main()
