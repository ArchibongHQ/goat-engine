#!/usr/bin/env python3
"""Delta first-readings runner tests. Record-only: readings come from
scored rows on disk, missing gold/feed data reads not_available with
the exact gap, kill switch writes nothing. No live calls."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import delta_readings as dr

OFF = {"GOAT_DELTA_MEASUREMENT": "0"}


def _fixture(root):
    day = os.path.join(root, "2026-12-13")
    os.makedirs(day)
    picks = [
        {"eventId": "sr:match:1", "result": "1-1",
         "clv": {"clv": "available", "reference": "sportybet_close",
                 "clv_log": 0.02, "usable": True},
         "sharp_clv": {"sharp_clv": "available", "sharp_clv_log": 0.01,
                       "clvSourceQuality": "KICKOFF_PROXY"}},
        {"eventId": "sr:match:2", "result": "2-0",
         "clv": {"clv": "not_available"},
         "sharp_clv": {"sharp_clv": "not_available"}},
        {"eventId": "sr:match:3", "result": "",
         "clv": {"clv": "available", "reference": "bookie_close",
                 "clv_log": -0.03, "usable": False},
         "sharp_clv": {"sharp_clv": "not_available"}},
    ]
    with open(os.path.join(day, "scores.json"), "w") as fh:
        json.dump({"picks": picks}, fh)
    verdicts = [
        {"eventId": "sr:match:1", "p_draw": 0.30, "market": "1X2",
         "outcome": "Draw",
         "evaluated_families": {"1x2": {
             "reason": "Model H 40.0% / D 30.0% / A 30.0% vs implied."}}},
        {"eventId": "sr:match:2", "p_draw": 0.20, "market": "1X2",
         "outcome": "Home", "evaluated_families": {}},
        {"eventId": "sr:match:3", "p_draw": 0.25, "market": "1X2",
         "outcome": "Home", "evaluated_families": {}},
    ]
    with open(os.path.join(day, "verdicts.json"), "w") as fh:
        json.dump({"verdicts": verdicts}, fh)
    out = os.path.join(root, "2026-12-14")
    os.makedirs(out)
    with open(os.path.join(out, "coverage.json"), "w") as fh:
        json.dump({"date": "2026-12-14", "events_after_filters": 10,
                   "xg_share": 0.0, "elo_share": 0.5,
                   "weather_share": 0.75}, fh)
    return out


class DeltaReadings(unittest.TestCase):
    def test_readings_from_scored_rows(self):
        with tempfile.TemporaryDirectory() as root:
            out = _fixture(root)
            report = dr.write_readings(root, out)
            self.assertTrue(report["enabled"])
            self.assertFalse(report["doctrine_change"])
            draw = report["draw_prior_diagnostic"]
            self.assertEqual(draw["n"], 2)  # third pick has no result
            self.assertEqual(draw["draw_base_rate"], 0.5)
            self.assertEqual(draw["draw_picked"], 1)
            self.assertEqual(report["audit"]["draw_no_result"], 1)
            clv = report["clv_hierarchy"]
            self.assertEqual(clv["n_picks"], 3)
            # pick 1 covered at sportybet_close; pick 3's only row is
            # unusable; pick 2 has no reference -> 1 of 3 covered.
            self.assertEqual(clv["hierarchy_coverage"], round(1 / 3, 4))
            tiers = {t["tier"]: t for t in clv["tiers"]}
            self.assertEqual(tiers["sharp_close"]["n_rows"], 1)
            self.assertEqual(
                tiers["football_data_consensus"]["n_rows"], 0)
            identity = report["identity_precision_recall"]
            self.assertEqual(identity["status"], "not_available")
            self.assertIn("no gold identity pairs", identity["gap"])
            voi = report["voi"]["ranking"]
            self.assertEqual([r["source"] for r in voi],
                             ["xg", "elo", "weather"])
            self.assertTrue(os.path.isfile(
                os.path.join(out, dr.REPORT_JSON)))
            with open(os.path.join(out, dr.REPORT_MD)) as fh:
                self.assertIn("shadow, record-only", fh.read())

    def test_gold_file_reads_precision_recall(self):
        with tempfile.TemporaryDirectory() as root:
            out = _fixture(root)
            with open(os.path.join(out, "identity_gold.json"), "w") as fh:
                json.dump({"gold": [["a", "sr:match:1"],
                                    ["b", "sr:match:2"]],
                           "predicted": [["a", "sr:match:1"]]}, fh)
            identity = dr.build_readings(root, out)[
                "identity_precision_recall"]
            self.assertEqual(identity["status"], "ok")
            self.assertEqual(identity["precision"], 1.0)
            self.assertEqual(identity["recall"], 0.5)

    def test_kill_switch_writes_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            out = _fixture(root)
            report = dr.write_readings(root, out, env=OFF)
            self.assertFalse(report["enabled"])
            self.assertFalse(os.path.exists(
                os.path.join(out, dr.REPORT_JSON)))


if __name__ == "__main__":
    unittest.main()
