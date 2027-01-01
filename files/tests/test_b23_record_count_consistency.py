#!/usr/bin/env python3
"""B23: preview, xG join and APWin records count one population.

L13 evidence shape, scaled down: xg_join denominator 159 raw rows,
honesty denominator 158 unique fixtures, APWin audit 5/164 prep
fixtures against honesty 0/158 verdict fixtures, and a searched_ok
preview zero losing its searched status. Every record must name
its denominator basis and reconcile to unique eventIds.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import apwin_xg
import board_honesty as bh
import goat_merge as gm
import preview_search as ps
import story_selector as ss
import xg_join


def _verdict(eid, **kw):
    v = {"eventId": eid, "home": "Alpha", "away": "Beta",
         "league": "Test League",
         "verdict": "SELECTION", "previews_found": 0,
         "preview_status": "searched"}
    v.update(kw)
    return v


def _shadow():
    # Prep population: 4 fixtures, 2 with both teams. Verdict
    # population below holds only 2 of them, 1 with both teams.
    def row(both):
        # Identity provenance rides every shadow side since
        # 1 Jan 2027: slug and page title must name the team.
        h = {"apwin_xg": 1.4, "apwin_xga": 1.1, "source": "APWin",
             "slug": "alpha-fc", "page_title": "Alpha Standings",
             "identity": "verified", "season": "2026/27", "matches_played": 14,
             "performance": "Test League 2026/27",
             "as_of": "2026-12-19"}
        a = {"apwin_xg": 1.0, "apwin_xga": 1.3, "source": "APWin",
             "slug": "beta-fc", "page_title": "Beta Standings",
             "identity": "verified", "season": "2026/27", "matches_played": 14,
             "performance": "Test League 2026/27",
             "as_of": "2026-12-19"}
        r = {"home_team": "Alpha", "away_team": "Beta",
             "league": "Test League",
             "home": h, "away": a if both else None}
        if both:
            r["shadow_lambda_home"] = 1.35
            r["shadow_lambda_away"] = 1.05
        return r
    return {"status": "ok",
            "coverage": {"fixtures": 4, "fixtures_both_teams": 2,
                         "fixtures_any_team": 3},
            "fixtures": {"sr:match:1": row(True),
                         "sr:match:2": row(False),
                         "sr:match:3": row(True),
                         "sr:match:4": row(False)}}


class PreviewZeroTest(unittest.TestCase):
    def test_story_projection_carries_searched_zero_status(self):
        verdict = {"eventId": "sr:match:1", "no_bet": True,
                   "previews_found": 0, "preview_status": "searched",
                   "preview_note": "no further previews exist"}
        out = ss.emit_story_verdict(verdict)
        self.assertEqual(out["previews_found"], 0)
        self.assertEqual(out["preview_status"], "searched")
        self.assertEqual(out["preview_note"],
                         "no further previews exist")

    def test_selection_projection_carries_searched_zero_status(self):
        # 19 Dec 2026 shipped board: 11/549 verdicts had unknown
        # preview_status. Every one was a searched zero (or a stale
        # zero) whose status the selection handoff dropped, while
        # the no-bet handoff carried it. Both paths must carry it.
        verdict = {"eventId": "sr:match:1", "no_bet": False,
                   "previews_found": 0, "preview_status": "searched",
                   "preview_note": "no further previews exist",
                   "selection": {"story": "GOALS",
                                 "market": "Over/Under", "line": 2.5,
                                 "odds": 1.9, "p_fair": 0.55,
                                 "eligible": True},
                   "runner_up": None, "odds_check": {}}
        out = ss.emit_story_verdict(verdict)
        self.assertEqual(out["previews_found"], 0)
        self.assertEqual(out["preview_status"], "searched")
        self.assertEqual(out["preview_note"],
                         "no further previews exist")

    def test_unproven_zero_never_ships_as_searched_zero(self):
        vs = [_verdict("sr:match:1", preview_status=None)]
        story = {"sr:match:1": {"eventId": "sr:match:1",
                                "previews_found": 0}}
        gm.propagate_preview_record(vs, story)
        self.assertIsNone(vs[0]["previews_found"])
        self.assertFalse(vs[0].get("preview_status"))

    def test_preview_coverage_counts_unique_fixtures(self):
        vs = [_verdict("sr:match:1"), _verdict("sr:match:1"),
              _verdict("sr:match:2", previews_found=3)]
        cov = ps.coverage_summary(vs)
        self.assertEqual(cov["fixtures"], 2)
        self.assertEqual(cov["raw_rows"], 3)
        self.assertEqual(cov["duplicate_rows"], 1)
        self.assertEqual(cov["zero_searched"], 1)
        self.assertEqual(cov["denominator_basis"], "unique_event_id")


class XgDenominatorTest(unittest.TestCase):
    def test_join_and_honesty_share_unique_denominator(self):
        vs = [_verdict("sr:match:1"), _verdict("sr:match:1"),
              _verdict("sr:match:2", verdict="NO_BET")]
        cov = xg_join.join_xg(vs, [])
        self.assertEqual(cov["verdicts"], 2)
        self.assertEqual(cov["verdict_rows_raw"], 3)
        self.assertEqual(cov["duplicate_verdict_rows"], 1)
        self.assertEqual(cov["selections"], 1)
        fr = bh.xg_found_rate(vs)
        self.assertEqual(fr["fixtures"], 2)
        self.assertEqual(fr["raw_rows"], 3)
        self.assertEqual(fr["duplicate_rows"], 1)
        self.assertEqual(fr["denominator_basis"], "unique_event_id")


class ApwinReconciliationTest(unittest.TestCase):
    def test_stamp_and_reconcile_full_against_verdicts(self):
        vs = [_verdict("sr:match:1"), _verdict("sr:match:1"),
              _verdict("sr:match:2", verdict="NO_BET")]
        rec = apwin_xg.stamp_shadow_on_verdicts(vs, _shadow())
        self.assertEqual(rec["full_fixtures"], 4)
        self.assertEqual(rec["full_both_teams"], 2)
        self.assertEqual(rec["verdict_fixtures"], 2)
        self.assertEqual(rec["verdict_both_teams"], 1)
        self.assertEqual(rec["full_not_in_verdicts"], 2)
        self.assertEqual(rec["both_not_in_verdicts"], 1)
        self.assertEqual(rec["denominator_basis"], "unique_event_id")
        fr = bh.xg_found_rate(vs)
        self.assertEqual(fr["apwin_shadow"]["found"], 1)
        self.assertEqual(fr["apwin_shadow"]["fixtures"], 2)
        # Shadow never pools into real xG.
        self.assertEqual(fr["real"]["found"], 0)

    def test_xg_join_report_carries_reconciliation(self):
        with tempfile.TemporaryDirectory() as td:
            date = "2026-12-18"
            vs = [_verdict("sr:match:1"), _verdict("sr:match:1"),
                  _verdict("sr:match:2", verdict="NO_BET")]
            with open(os.path.join(td, "verdicts.json"), "w") as f:
                json.dump(vs, f)
            with open(os.path.join(
                    td, "apwin_xg_shadow.json"), "w") as f:
                json.dump(_shadow(), f)
            with open(os.path.join(
                    td, "xg_prep_%s.json" % date), "w") as f:
                json.dump({"run_date": date, "status": "ok",
                           "teams_requested": 0,
                           "teams_with_rows": 0}, f)
            with open(os.path.join(
                    td, "xg_rows_%s.json" % date), "w") as f:
                json.dump({"rows": []}, f)
            code, report = xg_join.run(td, date)
            self.assertEqual(code, 0)
            cov = report["coverage"]
            self.assertEqual(cov["verdicts"], 2)
            shadow = cov["apwin_shadow"]
            self.assertEqual(shadow["fixtures"], 4)
            self.assertEqual(shadow["fixtures_both_teams"], 2)
            rec = shadow["reconciliation"]
            self.assertEqual(rec["verdict_fixtures"], 2)
            self.assertEqual(rec["verdict_both_teams"], 1)
            self.assertEqual(rec["both_not_in_verdicts"], 1)
            with open(os.path.join(td, "verdicts.json")) as f:
                stamped = json.load(f)
            fr = bh.xg_found_rate(stamped)
            self.assertEqual(fr["apwin_shadow"]["found"], 1)
            self.assertEqual(fr["fixtures"], 2)


if __name__ == "__main__":
    unittest.main()
