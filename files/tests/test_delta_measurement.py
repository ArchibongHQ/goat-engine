#!/usr/bin/env python3
"""Delta slice C measurement tests (#279). Record-only: every tool
must prove it changes no doctrine, honours the kill switch, and
reports missing data as not_available, never zero. No live calls."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import delta_measurement as dm

OFF = {"GOAT_DELTA_MEASUREMENT": "0"}


class DrawDiagnostic(unittest.TestCase):
    def rows(self):
        # 4 draws in 10; model pd tracks the outcome better than prior.
        out = []
        for i in range(10):
            draw = i < 4
            out.append({"ph": 0.4, "pd": 0.45 if draw else 0.15,
                        "pa": 0.15 if draw else 0.45,
                        "result": "D" if draw else "H",
                        "picked": "Draw" if draw else "Home"})
        return out

    def test_numbers_and_bar(self):
        r = dm.draw_prior_diagnostic(self.rows())
        self.assertEqual(r["n"], 10)
        self.assertEqual(r["draw_base_rate"], 0.4)
        self.assertGreater(r["logloss_gain_nats"], 0)
        self.assertEqual(r["draw_picked"], 4)
        self.assertFalse(r["promotion_bar"]["met"])  # n below bar
        self.assertFalse(r["doctrine_change"])

    def test_empty_and_kill_switch(self):
        self.assertEqual(dm.draw_prior_diagnostic([])["status"],
                         "not_available")
        self.assertFalse(dm.draw_prior_diagnostic(self.rows(), env=OFF)
                         ["enabled"])


class ClvHierarchy(unittest.TestCase):
    def test_ranking_and_cumulative_coverage(self):
        rows = [
            {"pick_id": 1, "tier": "sportybet_close", "clv_log": 0.02},
            {"pick_id": 1, "tier": "football_data_consensus",
             "clv_log": 0.05},
            {"pick_id": 2, "tier": "football_data_consensus",
             "clv_log": -0.01},
            {"pick_id": 3, "tier": "soft_close", "clv_log": 0.0,
             "usable": False},
        ]
        r = dm.clv_hierarchy_report(rows)
        tiers = {t["tier"]: t for t in r["tiers"]}
        self.assertEqual(tiers["sportybet_close"]["rank"], 1)
        self.assertEqual(tiers["sportybet_close"]
                         ["picks_best_at_this_tier"], 1)
        # pick 1 counted once at its best tier; pick 2 at consensus;
        # pick 3 unusable -> hierarchy covers 2 of 3 picks (the
        # denominator is picks, not the 4 reference rows).
        self.assertEqual(tiers["football_data_consensus"]
                         ["picks_best_at_this_tier"], 1)
        self.assertEqual(r["n_picks"], 3)
        self.assertEqual(r["hierarchy_coverage"], round(2 / 3, 4))
        self.assertEqual(r["headline_tier"], "sportybet_close")
        self.assertFalse(dm.clv_hierarchy_report(rows, env=OFF)["enabled"])


class BoardSnapshot(unittest.TestCase):
    def test_hashes_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "model.py"), "w") as f:
                f.write("x = 1\n")
            r = dm.board_snapshot(d, code_files=["model.py", "gone.py"],
                                  data_files=[], as_of="2026-12-14T00:00:00Z")
            self.assertEqual(r["data_as_of"], "2026-12-14T00:00:00Z")
            self.assertEqual(len(r["code_files"]["model.py"]["sha256"]), 64)
            self.assertEqual(r["code_files"]["gone.py"], "not_available")
            self.assertEqual(len(r["model_hash"]), 64)
            r2 = dm.board_snapshot(d, code_files=["model.py"])
            self.assertEqual(r["model_hash"], r2["model_hash"])


class Voi(unittest.TestCase):
    def test_ranking_by_gap_weight_cost(self):
        r = dm.voi_ranking({
            "xg": {"share": 0.0, "weight": 2.0},
            "weather": {"share": 0.75},
            "elo": {"covered": 25, "total": 100, "cost": 2.0},
            "odds": {"share": 1.0},
        })
        order = [x["source"] for x in r["ranking"]]
        self.assertEqual(order, ["xg", "elo", "weather", "odds"])
        self.assertEqual(r["ranking"][-1]["voi_score"], 0.0)

    def test_from_coverage_shape(self):
        r = dm.voi_from_coverage({"date": "2026-12-14",
                                  "events_after_filters": 107,
                                  "xg_share": 0.0, "odds_present_share": 1.0})
        self.assertEqual(r["ranking"][0]["source"], "xg")
        self.assertEqual(r["events_after_filters"], 107)


class Identity(unittest.TestCase):
    def test_precision_recall_and_bar(self):
        gold = [(str(i), f"sr:match:{i}") for i in range(300)]
        pred = gold[:290] + [("x", "sr:match:999")]
        r = dm.identity_precision_recall(pred, gold)
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (290, 1, 10))
        self.assertAlmostEqual(r["precision"], 290 / 291, places=4)
        self.assertAlmostEqual(r["recall"], 290 / 300, places=4)
        self.assertTrue(r["promotion_bar"]["met"])
        small = dm.identity_precision_recall(gold[:10], gold[:10])
        self.assertFalse(small["promotion_bar"]["met"])  # gold too small


class OddsAge(unittest.TestCase):
    def test_age_summary_and_missing(self):
        rows = [
            {"odds_acquired_at": "2026-12-14T00:00:00Z",
             "odds_used_at": "2026-12-14T06:30:00Z"},
            {"odds_acquired_at": None, "odds_used_at": "2026-12-14T06:30:00Z"},
            {"odds_acquired_at": "2026-12-14T07:00:00Z",
             "odds_used_at": "2026-12-14T06:30:00Z"},
        ]
        r = dm.annotate_odds_age(rows)
        self.assertEqual(rows[0]["odds_age_min"], 390.0)
        self.assertIsNone(rows[1]["odds_age_min"])
        self.assertEqual(r["n_missing"], 1)
        self.assertEqual(r["n_negative_clock_skew"], 1)
        self.assertEqual(r["share_over_6h"], 0.5)

    def test_kill_switch_leaves_rows_untouched(self):
        rows = [{"odds_acquired_at": "2026-12-14T00:00:00Z",
                 "odds_used_at": "2026-12-14T01:00:00Z"}]
        r = dm.annotate_odds_age(rows, env=OFF)
        self.assertFalse(r["enabled"])
        self.assertNotIn("odds_age_min", rows[0])


class ManifestAndCandidateWiring(unittest.TestCase):
    def test_manifest_carries_snapshot_and_still_validates(self):
        import run_manifest
        with tempfile.TemporaryDirectory() as d:
            m = run_manifest.build_manifest(
                d, verdicts=[], slips=None, booking=None,
                run_date="2026-12-14")
            self.assertIn("delta_snapshot", m)
            self.assertEqual(m["delta_snapshot"]["mode"],
                             "shadow_record_only")
            self.assertEqual(run_manifest.validate_manifest(m), [])

    def test_candidate_rows_carry_odds_age(self):
        import candidate_log
        events = [{"eventId": "sr:match:1", "odds": {
            "retrieved_at": "2026-12-14T00:00:00Z",
            "lastOddsChangeTime": "2026-12-13T23:00:00Z",
            "markets": [{"name": "1X2", "id": 1, "status": 0,
                         "outcomes": {"Home": 2.0, "Draw": 3.2,
                                      "Away": 3.6}}]}}]
        rows, extra = candidate_log.build_rows(
            events, [], [], run_date="2026-12-14",
            used_at="2026-12-14T03:00:00Z")
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["odds_age_min"] == 180.0 for r in rows))
        self.assertEqual(extra["odds_age"]["n_measured"], 3)
        self.assertEqual(candidate_log.validate_rows(rows, events), [])


if __name__ == "__main__":
    unittest.main()
