#!/usr/bin/env python3
"""No-shadow label truth (Peter, 20 Dec 2026).

Live booked slips must not wear shadow or draft labels. Renamed
measurement files must still read rows recorded under the old
names, so history settles with no migration step.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import paired_settlement as ps  # noqa: E402
import three_odds_enhanced as enh  # noqa: E402
import three_odds_shadow as shim  # noqa: E402


def leg(eid, odds=1.30):
    return {"eventId": eid, "home": eid, "away": "x",
            "odds": odds, "ft_over15_odds": odds,
            "outcome": "Over 1.5", "market": "Over/Under",
            "c_hat": 70.0, "p_market_pct": 72.0,
            "p_model_pct": 71.0,
            "kickoff_wat": "2026-12-21 20:00:00+01:00"}


class TestConfigTruth(unittest.TestCase):
    def test_live_booked_slips_not_shadow_or_draft(self):
        with open(os.path.join(FILES, "slips_config.json")) as f:
            cfg = json.load(f)
        cats = {c["name"]: c for c in cfg["categories"]}
        for name in ("xg_10", "nonsenior"):
            self.assertIs(cats[name]["shadow"], False, name)
            self.assertEqual(cats[name]["trial"]["status"],
                             "approved-trial", name)
        self.assertEqual(
            cats["three_odds_enhanced"]["trial"]["status"],
            "approved-trial")
        # APWin is excluded from the xG pool in code; the note must
        # say so, not list APWin as a pool source.
        self.assertIn("APWin is not an xG source",
                      cats["xg_10"]["note"])
        self.assertNotIn("xG 10 and NONSENIOR shadow", cfg["source"])
        gr = cfg["global"]["goals_rich"]
        self.assertIs(gr["shadow"], False)
        self.assertEqual(gr["promoted_categories"],
                         ["three_odds", "three_odds_enhanced", "goal_rush"])  # Peter 24 Dec: named-list bonus in these three slips only
        self.assertNotIn("shadow_scored_days",
                         json.dumps(gr["promotion"]))


class TestEnhancedRename(unittest.TestCase):
    def test_header_says_live_booked(self):
        self.assertIn("ships live and booked", enh.__doc__)
        self.assertNotIn("Never books", enh.__doc__)

    def test_shim_reexports_live_module(self):
        self.assertIs(shim.record_shadow, enh.record_shadow)
        self.assertEqual(shim.PENDING_NAME, enh.PENDING_NAME)

    def test_legacy_pending_rows_carry_forward(self):
        with tempfile.TemporaryDirectory() as run:
            legacy = os.path.join(run, enh.LEGACY_PENDING_NAME)
            with open(legacy, "w") as f:
                f.write(json.dumps(
                    {"date": "2026-12-19", "eventId": "old1",
                     "in_live": True, "in_shadow": True,
                     "result": None}) + "\n")
            enh.record_paired(run, "2026-12-20",
                              [leg("new1")], [leg("new1")])
            with open(os.path.join(run, enh.PENDING_NAME)) as f:
                rows = [json.loads(line) for line in f]
            self.assertIn("old1", {r["eventId"] for r in rows})
            self.assertIn("new1", {r["eventId"] for r in rows})
            report = enh.write_report(run)
            self.assertEqual(report["pending_rows"], 2)
            self.assertTrue(os.path.exists(
                os.path.join(run, enh.REPORT_NAME)))


class TestCounterfactualRename(unittest.TestCase):
    def test_legacy_counterfactual_rows_settle(self):
        with tempfile.TemporaryDirectory() as run:
            rec = ps.counterfactual_slip_record(
                "2026-12-19", "goal_rush",
                [leg("a")], [leg("b")])
            ps._write_jsonl(
                os.path.join(run, ps.LEGACY_SHADOW_SLIPS_NAME),
                [rec])
            summary = ps.settle_counterfactual_slips(
                run, lookup={}, scores_by_id={
                    "a": {"home_score": 2, "away_score": 0},
                    "b": {"home_score": 1, "away_score": 0}})
            self.assertEqual(summary["slips"], 1)
            settled = ps._read_jsonl(os.path.join(
                run, ps.COUNTERFACTUAL_SETTLED_NAME))
            self.assertEqual(len(settled), 1)
            self.assertIsNone(settled[0]["booking_code"])


class TestCronTitles(unittest.TestCase):
    def test_b3_titles_not_shadow(self):
        crons = os.path.join(os.path.dirname(FILES), "crons",
                             "daily")
        for name in os.listdir(crons):
            if name.startswith("goat-b3-"):
                with open(os.path.join(crons, name)) as f:
                    title = [line for line in f
                             if line.startswith("title:")][0]
                self.assertNotIn("shadow", title.lower(), name)


if __name__ == "__main__":
    unittest.main()
