#!/usr/bin/env python3
"""Slice B truth fix-all (15 Dec 2026).

Grounding from the 15 Dec morning board (105 verdicts, all SELECTION):
previews 37/105 zero, max 6, none >=10, preview_status recorded on
0/105; one corners SELECTION (Away Team Total Corners Over 3.5) while
the corners flag is OFF; xg_kind none on 105/105 while APWin shadow
teams coverage is 40.2% (86/214, fixtures both teams 32.7%); story
exact flag 88, story_aligned_fallthrough flag 92, story_disagrees 13
(88 + 92 cannot both be additive counts); harm pending feed held
8 synthetic rows (sr:match:90000001..) labelled source=live while the
harm report is INSUFFICIENT with 0 live paired units of the 30 needed.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import board_gate
import data_honesty
import goals_rich_harm_monitor as harm
import metric_definitions
import paired_settlement
import preview_search
import run_checklist
import story_gate


def sel(**kw):
    v = {"eventId": "sr:match:76365926", "home": "Home", "away": "Away",
         "league": "Premier League", "level": "Senior",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Over 1.5", "market_family": "totals",
         "specifier": "total=1.5", "odds": 1.40, "confidence": 70.0,
         "raw_prob": 72.0, "implied_prob": 68.0, "raw_edge": 4.0,
         "value_edge": 2.0, "ev_value": 2.0, "p_push": 0.0,
         "thin_data": False, "data_score_published": 80.0,
         "story_data_100": 80.0, "verdict_data_score": 80.0,
         "previews_found": 3, "xg_kind": "none", "xg_source": "none",
         "story_pick": {"market": "Over/Under", "outcome": "Over 1.5",
                        "family": "totals"},
         "story_exact_match": True, "story_aligned_fallthrough": False,
         "story_disagrees": False, "pivoted": False}
    v.update(kw)
    return v


class TestStoryPivotSingleSource(unittest.TestCase):
    def test_counts_recomputed_not_flag_sums(self):
        exact = sel(story_aligned_fallthrough=True,  # stale additive flag
                    story_fallthrough=[{"market": "Over/Under",
                                        "outcome": "Over 1.5",
                                        "chosen": True, "matched": True}])
        fall = sel(eventId="sr:match:76365927", market="Double Chance",
                   outcome="Home or Draw", market_family="double_chance",
                   story_exact_match=False,
                   story_fallthrough=[{"market": "Double Chance",
                                       "outcome": "Home or Draw",
                                       "chosen": True, "matched": True}],
                   pivoted=True,
                   original_under_market="Over/Under Under 2.5")
        unaligned = sel(eventId="sr:match:76365928", market="1X2",
                        outcome="Away", market_family="1x2",
                        story_exact_match=True,  # stale flag lies
                        story_disagrees=False, pivoted=True)
        rates = metric_definitions.story_rates([exact, fall, unaligned])
        self.assertEqual(rates["selections"], 3)
        self.assertEqual(rates["story_exact_match"], 1)
        self.assertEqual(rates["story_aligned"], 2)
        self.assertEqual(rates["story_fallthrough_only"], 1)
        self.assertEqual(rates["story_disagrees"], 1)
        self.assertEqual(rates["pivoted"], 2)
        self.assertEqual(rates["pivoted_unrecorded"], 1)
        # Every surface reads the same numbers.
        self.assertEqual(story_gate.board_rates([exact, fall, unaligned])
                         ["story_aligned"], 2)
        self.assertEqual(data_honesty.board_rates([exact, fall, unaligned])
                         ["pivoted"], 2)

    def test_gate_stamps_fallthrough_only_flag(self):
        v = sel(story_fallthrough=[{"market": "Over/Under",
                                    "outcome": "Over 1.5",
                                    "chosen": True, "matched": True}],
                story_aligned_fallthrough=True)
        board_gate.apply_board_gate([v])
        self.assertTrue(v["story_exact_match"])
        self.assertFalse(v["story_aligned_fallthrough"])
        self.assertFalse(v["story_disagrees"])


class TestCornersVerdictLeak(unittest.TestCase):
    def setUp(self):
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT made
        # corners default ON; the flag-OFF leak guard is pinned
        # with the explicit kill switch.
        self._old = os.environ.get("GOAT_BATCHC_CORNERS_NB")
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        else:
            os.environ["GOAT_BATCHC_CORNERS_NB"] = self._old

    def test_corners_selection_replaced_by_non_corners(self):
        v = sel(market="Away Team Total Corners", outcome="Over 3.5",
                market_family="corners", specifier="total=3.5",
                story_pick={"market": "Away Team Total Corners",
                            "outcome": "Over 3.5", "family": "corners"})
        cands = [{"market": "Over/Under", "outcome": "Over 1.5",
                  "family": "totals", "odds": 1.40, "confidence": 70.0,
                  "raw_prob": 72.0, "implied_prob": 68.0,
                  "raw_edge": 4.0, "value_edge": 2.0,
                  "specifier": "total=1.5", "market_id": "18",
                  "story_aligned": True}]
        board_gate.apply_board_gate(
            [v], candidates_by_id={v["eventId"]: {"cands": cands}})
        self.assertNotIn("corner", v["market"].lower())
        self.assertEqual(v["verdict"], "SELECTION")

    def test_corners_only_is_shadow_labelled_not_plain_selection(self):
        v = sel(market="Away Team Total Corners", outcome="Over 3.5",
                market_family="corners", specifier="total=3.5",
                story_pick={"market": "Away Team Total Corners",
                            "outcome": "Over 3.5", "family": "corners"})
        board_gate.apply_board_gate([v])
        self.assertTrue(v.get("corners_shadow"))
        self.assertIn("corners_flag_off_shadow", v.get("gate_labels") or [])

    def test_fallthrough_pool_excludes_corners_flag_off(self):
        v = sel()
        cands = [{"market": "Corners", "outcome": "Over 9.5",
                  "family": "corners", "odds": 1.90, "confidence": 70.0,
                  "raw_prob": 60.0, "implied_prob": 50.0,
                  "raw_edge": 10.0, "value_edge": 5.0,
                  "specifier": "total=9.5", "market_id": "x",
                  "story_aligned": True}]
        pool = board_gate.fallthrough_candidates(v, {"cands": cands})
        self.assertEqual(pool, [])
        reasons = [r for rec in v.get("fallthrough_rejections") or []
                   for r in rec["reasons"]]
        self.assertIn("corners_flag_off", reasons)


class TestPreviewTruth(unittest.TestCase):
    def test_coverage_and_retry_queue(self):
        verdicts = [sel(eventId="sr:match:7636592%d" % i,
                        previews_found=(0 if i < 37 else 6))
                    for i in range(105)]
        cov = preview_search.coverage_summary(verdicts)
        self.assertEqual(cov["fixtures"], 105)
        self.assertEqual(cov["zero"], 37)
        self.assertEqual(cov["ge10"], 0)
        self.assertEqual(cov["status_unknown"], 105)
        queue = preview_search.retry_queue(verdicts)
        self.assertEqual(len(queue), 105)  # zero + unknown + top<10
        self.assertTrue(all(q["reason"] for q in queue))

    def test_apply_records_never_fakes_zero(self):
        verdicts = [sel(previews_found=0)]
        preview_search.apply_preview_records(verdicts, [{
            "eventId": verdicts[0]["eventId"],
            "preview_status": "not-attempted-credit",
            "previews_found": None,
            "preview_note": "Not publicly available"}])
        self.assertIsNone(verdicts[0]["previews_found"])
        self.assertEqual(verdicts[0]["preview_status"],
                         "not-attempted-credit")

    def test_pass_summary_counts_zero_and_ge10(self):
        fixtures = [{"eventId": "a", "query": "a"},
                    {"eventId": "b", "query": "b"}]
        out = preview_search.run_preview_pass(
            fixtures, lambda q, limit: [], credit_fn=lambda: 1000)
        self.assertEqual(out["summary"]["zero"], 2)
        self.assertEqual(out["summary"]["ge10"], 0)
        self.assertEqual(len(out["retry_queue"]), 2)


class TestXgTruth(unittest.TestCase):
    def test_apwin_is_shadow_not_engine(self):
        v = sel(xg_kind="apwin", xg_source="APWin")
        data_honesty.reconcile(v)
        self.assertIn("shadow", v["xg_basis"].lower())
        self.assertIn("not an engine input", v["xg_basis"])
        self.assertNotIn("engine xG: apwin", v["xg_basis"])

    def test_board_xg_line_separates_shadow_coverage(self):
        import build_report
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "apwin_xg_shadow.json"), "w") as f:
                json.dump({"shadow": True, "affects_selections": False,
                           "coverage": {"fixtures": 107,
                                        "fixtures_both_teams": 35,
                                        "fixtures_both_pct": 32.7,
                                        "teams": 214, "teams_covered": 86,
                                        "teams_pct": 40.2}}, f)
            line = build_report.xg_truth_line([sel()], run_dir=td)
        self.assertIn("engine xG 0/1", line)
        self.assertIn("APWin shadow only", line)
        self.assertIn("40.2% of teams", line)
        self.assertIn("32.7% of prep fixtures with both teams (35/107 prep fixtures", line)
        self.assertIn("affects selections: no", line)


class TestHarmSyntheticQuarantine(unittest.TestCase):
    def test_synthetic_rows_never_enter_primary(self):
        rows = [{"category": "three_odds", "source": "live",
                 "profit_with": 0.3, "profit_without": 0.3,
                 "with": {"eventId": "sr:match:90000001"},
                 "without": {"eventId": "sr:match:90000001"}}
                for _ in range(40)]
        rep = harm.monitor(rows)
        self.assertEqual(rep["status"], "INSUFFICIENT")
        self.assertEqual(rep["n_live_paired_units"], 0)
        self.assertEqual(rep["n_quarantined_synthetic"], 40)

    def test_record_pending_quarantines_synthetic_legs(self):
        with tempfile.TemporaryDirectory() as td:
            legs = [{"eventId": "sr:match:90000001", "odds": 1.3,
                     "market": "Over/Under", "outcome": "Over 1.5",
                     "specifier": "total=1.5"}]
            rec = paired_settlement.record_pending(
                td, "2026-12-15", "three_odds", legs, legs)
            self.assertEqual(rec["paired"], 0)
            self.assertEqual(rec["quarantined_synthetic"], 1)
            path = os.path.join(td, paired_settlement.PENDING_NAME)
            rows = [json.loads(l) for l in open(path) if l.strip()] \
                if os.path.exists(path) else []
            self.assertEqual(rows, [])

    def test_checklist_synthetic_only_is_warn_insufficient_0_30(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(
                    td, "goals_rich_paired_pending.jsonl"), "w") as f:
                for cat in ("three_odds", "goal_rush"):
                    f.write(json.dumps({
                        "category": cat, "date": "2026-12-15",
                        "source": "live", "status": "pending",
                        "with": {"eventId": "sr:match:90000001"},
                        "without": {"eventId": "sr:match:90000001"}}) + "\n")
            sdata = {"slips": [
                {"category": c, "note": "goals-rich promoted"}
                for c in ("three_odds", "goal_rush")]}
            status, evidence = run_checklist.paired_feed_status(sdata, td)
        self.assertEqual(status, "WARN")
        self.assertIn("INSUFFICIENT 0/30", evidence)
        self.assertIn("synthetic", evidence.lower())


if __name__ == "__main__":
    unittest.main()
