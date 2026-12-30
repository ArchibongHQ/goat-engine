#!/usr/bin/env python3
"""Issue 7: real scored bundle producer.

The historical guard demands a validator-shaped bundle, but nothing
live could produce one from real records. These tests pin the safe
route: every tracker day plus the edition day must carry a real
scores.json or scores.json.gz, any missing file refuses by name,
synthetic markers refuse, and the emitted bundle validates clean
with latest_scored_date at the edition and scored_days reconciled
to the tracker after one insertion.
"""
import gzip
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import historical_scoring_guard as guard  # noqa: E402
import scored_bundle_producer as producer  # noqa: E402


def pick(outcome, confidence=60.0, odds=1.5, clv_usable=False):
    row = {
        "home": "Home FC", "away": "Away FC", "league": "Test League",
        "market": "Over 1.5 goals", "outcome": "Over", "odds": odds,
        "confidence": confidence, "in_slip": True, "labelled": False,
        "grade": {"outcome": outcome},
    }
    if clv_usable:
        row["clv"] = {"clv": "available", "usable": True,
                      "clv_pct": 2.0, "closing_source_tier": "sportybet"}
    return row


def scores_doc(date_iso, picks):
    wins = sum(1 for p in picks
               if p["grade"]["outcome"] in ("W", "V"))
    losses = sum(1 for p in picks
                 if p["grade"]["outcome"] in ("L", "U"))
    graded = sum(1 for p in picks
                 if p["grade"]["outcome"] in ("W", "L", "P", "V", "U"))
    return {
        "date": date_iso, "picks": picks,
        "summary": {"overall": {
            "n": len(picks), "n_graded": graded, "n_win": wins,
            "n_loss": losses,
            "n_push": sum(1 for p in picks
                          if p["grade"]["outcome"] == "P"),
            "n_half": sum(1 for p in picks
                          if p["grade"]["outcome"] in ("V", "U"))}},
        "by_confidence_band": [
            {"band": "60-70", "n_win": wins, "n_loss": losses}],
    }


class ProducerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = os.path.join(self.tmp.name, "runs")
        os.makedirs(self.runs)
        self.tracker = os.path.join(self.tmp.name, "tracker.json")

    def tearDown(self):
        self.tmp.cleanup()

    def write_day(self, date_iso, picks, gz=False):
        folder = os.path.join(self.runs, date_iso)
        os.makedirs(folder, exist_ok=True)
        raw = json.dumps(scores_doc(date_iso, picks)).encode()
        if gz:
            with gzip.open(os.path.join(folder, "scores.json.gz"),
                           "wb") as fh:
                fh.write(raw)
        else:
            with open(os.path.join(folder, "scores.json"), "wb") as fh:
                fh.write(raw)

    def write_tracker(self, dates):
        with open(self.tracker, "w") as fh:
            json.dump({"days": [{"date": d} for d in dates]}, fh)

    def build(self, edition="2026-12-24"):
        return producer.build_bundle(
            tracker_path=self.tracker, runs_dir=self.runs,
            edition_date=edition,
            generation_ids=["gen-2026-12-24"],
            generated_at_wat="2026-12-30T08:00:00+01:00",
            signed_at_wat="2026-12-30T08:05:00+01:00",
            scoring_owner_role="Scoring Owner",
            evaluator_role="Independent Evaluator")

    def seed(self):
        self.write_tracker(["2026-12-22", "2026-12-23"])
        self.write_day("2026-12-22", [pick("W"), pick("L")])
        self.write_day("2026-12-23", [pick("W"), pick("P")], gz=True)
        self.write_day("2026-12-24",
                       [pick("W"), pick("W"), pick("L"), pick("V")])

    def test_bundle_validates_and_reconciles(self):
        self.seed()
        bundle = self.build()
        raw = json.dumps(bundle).encode()
        sr = guard.load_scored_record()
        result = sr.validate_bundle(raw)
        self.assertEqual(result["exit"], 0, result.get("refusals"))
        self.assertEqual(bundle["latest_scored_date"], "2026-12-24")
        # Tracker 2 days plus edition insertion = 3 scored days.
        self.assertEqual(bundle["calibration"]["scored_days"], 3)
        # Decisive excludes push and half: W,L / W / W,W,L = 6.
        self.assertEqual(bundle["calibration"]["decisive_picks"], 6)
        self.assertEqual(bundle["calibration"]["wins"], 4)
        self.assertEqual(bundle["calibration"]["losses"], 2)
        # Edition summary disjoint: win 2, loss 1, push 0, half 1.
        self.assertEqual(bundle["edition"]["summary"],
                         {"n": 4, "n_graded": 4, "n_win": 2,
                          "n_loss": 1, "n_push": 0, "n_half": 1})
        self.assertEqual(len(bundle["edition"]["hits"]), 2)
        self.assertFalse(bundle["claims_policy"]["publishable"])
        self.assertNotIn("synthetic",
                         json.dumps(bundle).lower())

    def test_missing_scores_refuses_by_name(self):
        self.write_tracker(["2026-12-22", "2026-12-23"])
        self.write_day("2026-12-22", [pick("W")])
        self.write_day("2026-12-24", [pick("W")])
        with self.assertRaises(producer.ProducerRefusal) as ctx:
            self.build()
        self.assertIn("2026-12-23", str(ctx.exception))
        self.assertIn("scores.json", str(ctx.exception))

    def test_missing_edition_scores_refuses(self):
        self.write_tracker(["2026-12-22"])
        self.write_day("2026-12-22", [pick("W")])
        with self.assertRaises(producer.ProducerRefusal) as ctx:
            self.build()
        self.assertIn("2026-12-24", str(ctx.exception))

    def test_synthetic_marker_refuses(self):
        self.seed()
        folder = os.path.join(self.runs, "2026-12-24")
        doc = scores_doc("2026-12-24", [pick("W")])
        doc["producer_command"] = "synthetic bundle producer fixture"
        with open(os.path.join(folder, "scores.json"), "w") as fh:
            json.dump(doc, fh)
        with self.assertRaises(producer.ProducerRefusal) as ctx:
            self.build()
        self.assertIn("synthetic", str(ctx.exception).lower())

    def test_summary_mismatch_refuses(self):
        self.seed()
        folder = os.path.join(self.runs, "2026-12-24")
        doc = scores_doc("2026-12-24", [pick("W"), pick("L")])
        doc["summary"]["overall"]["n_win"] = 9
        with open(os.path.join(folder, "scores.json"), "w") as fh:
            json.dump(doc, fh)
        with self.assertRaises(producer.ProducerRefusal):
            self.build()

    def test_duplicate_tracker_date_refuses(self):
        self.write_tracker(["2026-12-23", "2026-12-23"])
        self.write_day("2026-12-23", [pick("W")])
        self.write_day("2026-12-24", [pick("W")])
        with self.assertRaises(producer.ProducerRefusal):
            self.build()

    def test_edition_already_in_tracker_counts_once(self):
        self.write_tracker(["2026-12-22", "2026-12-24"])
        self.write_day("2026-12-22", [pick("W")])
        self.write_day("2026-12-24", [pick("W"), pick("L")])
        bundle = self.build()
        self.assertEqual(bundle["calibration"]["scored_days"], 2)


if __name__ == "__main__":
    unittest.main()


class ProducerReviewBlockTests(ProducerTests):
    def test_clv_soft_tier_never_pools_or_names_sportybet(self):
        self.write_tracker(["2026-12-23"])
        rows = [pick("W") for _ in range(5)] + [pick("L")]
        for row in rows[:5]:
            row["clv"] = {"clv": "not_available", "usable": True,
                          "clv_pct": 2.0, "clv_log": 0.02,
                          "closing_source_tier": "soft"}
        self.write_day("2026-12-23", [pick("W")])
        self.write_day("2026-12-24", rows)
        bundle = self.build()
        self.assertEqual(bundle["calibration"]["clv_n"], 0)
        self.assertIsNone(bundle["calibration"]["mean_clv_pct"])
        self.assertIsNone(bundle["claims_policy"]["close_source"])

    def test_traversal_tracker_date_refuses(self):
        self.write_tracker(["../outside"])
        self.write_day("2026-12-24", [pick("W")])
        with self.assertRaises(producer.ProducerRefusal):
            self.build()

    def test_malformed_tracker_entry_refuses(self):
        with open(self.tracker, "w") as fh:
            json.dump({"days": [{"date": "2026-12-23"}, "junk", None]}, fh)
        self.write_day("2026-12-23", [pick("W")])
        self.write_day("2026-12-24", [pick("W")])
        with self.assertRaises(producer.ProducerRefusal):
            self.build()

    def test_synthetic_generation_id_refuses(self):
        self.seed()
        with self.assertRaises(producer.ProducerRefusal):
            producer.build_bundle(
                tracker_path=self.tracker, runs_dir=self.runs,
                edition_date="2026-12-24",
                generation_ids=["synthetic-fixture-1"],
                generated_at_wat="2026-12-30T08:00:00+01:00",
                signed_at_wat="2026-12-30T08:05:00+01:00",
                scoring_owner_role="Scoring Owner",
                evaluator_role="Independent Evaluator")

    def test_plain_and_gz_divergence_refuses(self):
        self.seed()
        folder = os.path.join(self.runs, "2026-12-24")
        doc = scores_doc("2026-12-24", [pick("L")])
        with gzip.open(os.path.join(folder, "scores.json.gz"),
                       "wb") as fh:
            fh.write(json.dumps(doc).encode())
        with self.assertRaises(producer.ProducerRefusal):
            self.build()

    def test_tracker_later_than_edition_refuses_by_name(self):
        self.write_tracker(["2026-12-27"])
        self.write_day("2026-12-27", [pick("W")])
        self.write_day("2026-12-24", [pick("W")])
        with self.assertRaises(producer.ProducerRefusal) as ctx:
            self.build()
        self.assertIn("2026-12-27", str(ctx.exception))

    def test_empty_confidence_bin_reports_zero_per_bin_minimum(self):
        self.seed()
        bundle = self.build()
        self.assertEqual(
            bundle["calibration"]["per_bin_min_resolved"], 0)

    def test_symlinked_scores_file_outside_runs_refuses(self):
        self.seed()
        folder = os.path.join(self.runs, "2026-12-24")
        os.remove(os.path.join(folder, "scores.json"))
        outside = os.path.join(self.tmp.name, "outside.json")
        with open(outside, "w") as fh:
            json.dump(scores_doc("2026-12-24", [pick("W")]), fh)
        os.symlink(outside, os.path.join(folder, "scores.json"))
        with self.assertRaises(producer.ProducerRefusal) as ctx:
            self.build()
        self.assertIn("outside the runs directory", str(ctx.exception))
