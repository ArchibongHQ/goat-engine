"""Venn-Abers bin freeze (P3-2, 14 Dec 2026): frozen bins, digest,
eligibility counter. Shadow only: eligibility never promotes."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import hypothesis_registry as hr
import information_test
import p1_selector_shadow as p1
import venn_abers_bins as vb


def _row(family="totals", confidence=65, date="2026-12-14", y=1):
    return {"family": family, "confidence": confidence, "date": date,
            "y": y}


class FrozenDefinitionTests(unittest.TestCase):
    def test_bins_are_the_frozen_five(self):
        self.assertEqual(vb.EDGES, [0.0, 0.5, 0.6, 0.7, 0.8, 1.0])
        self.assertEqual(vb.LABELS, ["[0.00,0.50)", "[0.50,0.60)",
                                     "[0.60,0.70)", "[0.70,0.80)",
                                     "[0.80,1.00]"])
        self.assertEqual(vb.MIN_PER_BIN, 300)
        self.assertEqual(vb.FROZEN_AT, "2026-12-14")
        self.assertEqual(
            vb.BIN_DEFINITION["digest"],
            "887567a04144aa22c53d21666bcbd42f72ddb157fd9c6b61ece811f20b23167a")

    def test_bin_index_boundaries(self):
        self.assertEqual(vb.bin_index(0.0), 0)
        self.assertEqual(vb.bin_index(0.4999), 0)
        self.assertEqual(vb.bin_index(0.5), 1)
        self.assertEqual(vb.bin_index(0.6), 2)
        self.assertEqual(vb.bin_index(0.7), 3)
        self.assertEqual(vb.bin_index(0.8), 4)
        self.assertEqual(vb.bin_index(1.0), 4)
        self.assertIsNone(vb.bin_index(1.01))
        self.assertIsNone(vb.bin_index(-0.1))
        self.assertIsNone(vb.bin_index(None))

    def test_registry_entry_matches_code_and_validates(self):
        reg = hr.load()
        self.assertEqual(hr.validate(reg), [])
        cal = [e for e in reg["hypotheses"]
               if e["id"] == "H-2026-12-14-CAL"][0]
        self.assertEqual(cal["bin_definition"], vb.BIN_DEFINITION)
        # No new hypothesis was added to freeze the bins: still at cap.
        self.assertEqual(len(reg["hypotheses"]), 3)

    def test_tampered_bins_fail_validation(self):
        reg = copy.deepcopy(hr.load())
        cal = [e for e in reg["hypotheses"]
               if e["id"] == "H-2026-12-14-CAL"][0]
        cal["bin_definition"]["edges"] = [0.0, 0.55, 0.65, 0.75, 1.0]
        cal["bin_definition"]["labels"] = cal["bin_definition"]["labels"][:4]
        errors = hr.validate(reg)
        self.assertTrue(any("bin_definition digest" in e for e in errors),
                        errors)


class CounterTests(unittest.TestCase):
    def test_counts_per_family_bin_and_shortfall(self):
        rows = ([_row(confidence=55) for _ in range(300)]
                + [_row(confidence=75) for _ in range(120)]
                + [_row(family="1x2", confidence=85) for _ in range(300)])
        out = vb.eligibility_counter(rows)
        totals = out["families"]["totals"]
        self.assertEqual(totals["bin_counts"], [0, 300, 0, 120, 0])
        self.assertEqual(totals["shortfall_per_bin"], [0, 0, 0, 180, 0])
        self.assertEqual(totals["total_shortfall"], 180)
        self.assertFalse(totals["eligible"])
        # Empty bins never block: one occupied bin at 300 is eligible.
        self.assertTrue(out["families"]["1x2"]["eligible"])
        self.assertEqual(out["eligible_families"], ["1x2"])
        self.assertEqual(out["bin_definition"]["digest"],
                         vb.BIN_DEFINITION["digest"])

    def test_window_and_exclusions(self):
        rows = [
            _row(date="2026-12-13"),          # before freeze
            _row(date=None),                  # no date
            {"family": "totals", "confidence": 65,
             "date": "2026-12-14", "grade": {"outcome": "P"}},  # push
            {"family": "totals", "date": "2026-12-14", "y": 1,
             "raw_prob": 65},                 # no printed confidence
            _row(),                           # the one counted row
        ]
        out = vb.eligibility_counter(rows)
        self.assertEqual(out["families"]["totals"]["n_counted"], 1)
        self.assertEqual(out["excluded"], {
            "before_freeze": 1, "no_date": 1, "not_decisive": 1,
            "no_printed_confidence": 1})
        self.assertFalse(out["families"]["totals"]["eligible"])

    def test_confidence_points_and_fraction_agree(self):
        out = vb.eligibility_counter(
            [_row(confidence=65), _row(confidence=0.65),
             {"family": "totals", "grade": {"outcome": "L"},
              "confidence": 45, "date": "2026-12-20"}])
        self.assertEqual(out["families"]["totals"]["bin_counts"],
                         [1, 0, 2, 0, 0])

    def test_count_runs_reads_scores_json(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for date, conf in (("2026-12-13", 65), ("2026-12-14", 65)):
            os.makedirs(os.path.join(root, date))
            with open(os.path.join(root, date, "scores.json"), "w") as fh:
                json.dump({"picks": [{
                    "market_family": "totals", "confidence": conf,
                    "grade": {"outcome": "W"}}]}, fh)
        out = vb.count_runs(root)
        self.assertEqual(out["families"]["totals"]["n_counted"], 1)
        self.assertEqual(out["excluded"], {"before_freeze": 1})


class WiringTests(unittest.TestCase):
    def test_calibration_shadow_uses_frozen_bins_not_deciles(self):
        rows = ([{"family": "f", "p": 0.55, "y": i % 2}
                 for i in range(300)]
                + [{"family": "f", "p": 0.85, "y": i % 2}
                   for i in range(10)])
        out = p1.calibration_shadow(rows, env={})
        fam = out["families"]["f"]
        self.assertEqual(fam["bin_counts"], [0, 300, 0, 0, 10])
        self.assertEqual(fam["bin_labels"], vb.LABELS)
        self.assertFalse(fam["venn_abers_eligible"])  # 10 < 300 occupied
        self.assertEqual(fam["venn_abers_shortfall"], 290)
        self.assertEqual(out["venn_abers_bin_definition"]["digest"],
                         vb.BIN_DEFINITION["digest"])

    def test_information_test_report_carries_counter(self):
        rows = [dict(_row(), p_engine=0.6, p_market=0.55, tier="mid",
                     league="x", clv_log=None, profit_units=None)
                for _ in range(5)]
        report = information_test.build_report(rows, {}, resamples=10)
        self.assertEqual(
            report["venn_abers"]["families"]["totals"]["bin_counts"],
            [0, 0, 5, 0, 0])
        self.assertEqual(
            report["by_family"]["totals"]["venn_abers"]["n_counted"], 5)
        self.assertEqual(report["venn_abers"]["eligible_families"], [])


if __name__ == "__main__":
    unittest.main()
