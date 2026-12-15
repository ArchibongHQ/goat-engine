"""B3 driver glue tests — synthetic run-root only, 14 Dec 2026.

Run targeted only:
  cd files && python3 -m unittest tests.test_b3_driver -v

Covers: daily PASS/FAIL(/1)/NO_FILE, ledger dedupe, early-only
never counts, settle idempotent, Goal Bounds ungradeable listed
(pending, never invented), PASS_SETTLED ledger line, adjacent
capture + closing_prices.gz + results merge, first-real checks,
and the clock day-1 criteria (only a main-file daily PASS after
the writer/settler/driver are live counts; /1, NO_FILE and
early-only days never do).
"""
import gzip
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from engine.b3_driver import (capture_paths, first_real_checks,
                              merged_closing_prices, merged_results,
                              run_daily, run_settle)

D = date(2026, 12, 20)
KO = "2026-12-20T19:00:00+00:00"
SEEN = "2026-12-20T18:40:00+00:00"


def leg(market, outcome, mid, family, spec=""):
    return {"market": market, "outcome": outcome, "market_id": mid,
            "family": family, "specifier": spec, "odds": 1.5,
            "chat": 55.0, "implied_prob": 60.0}


def half():
    return {"result": None, "closing_odds": None,
            "closing_implied_prob": None}


def row(event="ev1", target=None, shipped=None, action="SWAP",
        schema="b3_shadow/2"):
    return {"schema": schema, "event_id": event,
            "family": "double_chance", "would_have_swapped": True,
            "action_taken": action, "rule25_ev_pts": 1.0,
            "chat_gain_pts": 3.0,
            "target": target or leg("Double Chance", "Home or Draw",
                                    "10", "double_chance"),
            "shipped": shipped or leg("Goal Bounds", "1-3", "13",
                                      "goal_bounds"),
            "settlement": {"blocked": half(), "shipped": half()}}


def write_shadow(root, day, rows, prefix="", schema="b3_shadow/2"):
    run = os.path.join(root, day)
    os.makedirs(os.path.join(run, "closing_odds"), exist_ok=True)
    path = os.path.join(run, "%sb3_shadow_%s.jsonl" % (prefix, day))
    with open(path, "w") as fh:
        fh.write(json.dumps({"kind": "b3_shadow", "schema": schema,
                             "date": day, "rows": len(rows)}) + "\n")
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return path


def write_capture(root, day, caps):
    run = os.path.join(root, day, "closing_odds")
    os.makedirs(run, exist_ok=True)
    with open(os.path.join(run, day + ".jsonl"), "w") as fh:
        for eid, market, mid, outcome, odds in caps:
            fh.write(json.dumps(
                {"eventId": eid, "market": market, "market_id": mid,
                 "specifier": "", "outcome": outcome,
                 "odds_closing": odds, "usable": True,
                 "seen_at": SEEN, "kickoff_utc": KO}) + "\n")


DC_CAPS = [("ev1", "Double Chance", "10", o, v) for o, v in
           {"Home or Draw": 1.12, "Draw or Away": 1.22,
            "Home or Away": 3.00}.items()]
GB_CAPS = [("ev1", "Goal Bounds", "13", o, v) for o, v in
           {"0": 9.0, "1": 5.5, "2": 3.6, "3": 3.4, "4": 5.0,
            "5+": 8.0, "1-3": 1.50, "2-4": 1.80}.items()]
DNB_CAPS = [("ev1", "Draw No Bet", "11", o, v) for o, v in
            {"Home": 1.30, "Away": 3.40}.items()]


class Driver(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        for d in ("2026-12-18", "2026-12-19", "2026-12-20",
                  "2026-12-21", "2026-12-22"):
            os.makedirs(os.path.join(self.root, d, "closing_odds"))

    def ledger(self):
        path = os.path.join(self.root, "b3_clock_ledger.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def test_daily_pass_counts_clock_once(self):
        write_shadow(self.root, "2026-12-20", [row()])
        report = run_daily(self.root, D)
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(report["clock_day_counted"])
        # Goal Bounds shipped leg is a listed grader gap, report-only.
        gaps = report["first_real_checks"]["grader_gap_legs"]
        self.assertEqual([(g["family"], g["pending_grade"])
                          for g in gaps], [("goal_bounds", True)])
        again = run_daily(self.root, D)
        self.assertFalse(again["clock_day_counted"])
        lines = self.ledger()
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["date"], lines[0]["phase"],
                          lines[0]["counted"]),
                         ("2026-12-20", "daily_pass", 1))
        self.assertTrue(os.path.exists(os.path.join(
            self.root, "2026-12-20",
            "b3_driver_report_2026-12-20_daily.json")))

    def test_daily_fail_v1_never_counts(self):
        write_shadow(self.root, "2026-12-19",
                     [row(schema="b3_shadow/1")],
                     schema="b3_shadow/1")
        report = run_daily(self.root, date(2026, 12, 19))
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(self.ledger(), [])

    def test_no_file_never_counts(self):
        report = run_daily(self.root, date(2026, 12, 18))
        self.assertEqual(report["verdict"], "NO_FILE")
        self.assertEqual(self.ledger(), [])

    def test_early_only_never_counts(self):
        write_shadow(self.root, "2026-12-20", [row()],
                     prefix="early_")
        report = run_daily(self.root, D)
        self.assertEqual(report["files"]["early_"]["verdict"],
                         "PASS")
        self.assertEqual(report["verdict"], "NO_FILE")
        self.assertEqual(self.ledger(), [])

    def test_clock_day1_only_first_main_pass(self):
        # NO_FILE day, /1 FAIL day and early-only day count nothing;
        # the first main-file PASS is clock day 1, exactly one line.
        self.assertEqual(
            run_daily(self.root, date(2026, 12, 18))["verdict"],
            "NO_FILE")
        write_shadow(self.root, "2026-12-19",
                     [row(schema="b3_shadow/1")],
                     schema="b3_shadow/1")
        self.assertEqual(
            run_daily(self.root, date(2026, 12, 19))["verdict"],
            "FAIL")
        write_shadow(self.root, "2026-12-20", [row()],
                     prefix="early_")
        self.assertEqual(run_daily(self.root, D)["verdict"],
                         "NO_FILE")
        self.assertEqual(self.ledger(), [])
        write_shadow(self.root, "2026-12-20", [row()])
        self.assertEqual(run_daily(self.root, D)["verdict"], "PASS")
        lines = self.ledger()
        self.assertEqual([(l["date"], l["phase"]) for l in lines],
                         [("2026-12-20", "daily_pass")])

    def test_settle_adjacent_gb_pending_listed_idempotent(self):
        write_shadow(self.root, "2026-12-20", [row()])
        # DC block in D-1 adjacent, GB block in D+1 adjacent.
        write_capture(self.root, "2026-12-19", DC_CAPS)
        write_capture(self.root, "2026-12-21", GB_CAPS)
        with open(os.path.join(self.root, "2026-12-21",
                               "results.json"), "w") as fh:
            json.dump({"fixtures": [{"eventId": "ev1",
                                     "status": "ended",
                                     "home_score": 2,
                                     "away_score": 1}]}, fh)
        self.assertEqual(len(capture_paths(self.root, D)), 2)
        report = run_settle(self.root, D)
        self.assertEqual(report["verdict"], "NOT_SETTLED")
        main = report["files"]["main"]
        self.assertEqual(main["adapter_report"]["explicit_ok"], 2)
        ungradeable = main["settler_report"]["ungradeable"]
        self.assertEqual([u["family"] for u in ungradeable],
                         ["goal_bounds"])
        self.assertTrue(os.path.exists(os.path.join(
            self.root, "2026-12-20",
            "b3_driver_report_2026-12-20_settle.json")))
        # No settled_pass line while a shipped leg is ungradeable.
        self.assertEqual(self.ledger(), [])
        # Idempotent re-run: same verdict, nothing rewritten.
        self.assertEqual(run_settle(self.root, D)["verdict"],
                         "NOT_SETTLED")
        self.assertEqual(self.ledger(), [])

    def test_settle_pass_settled_ledger_deduped(self):
        shipped = leg("Draw No Bet", "Home", "11", "draw_no_bet")
        write_shadow(self.root, "2026-12-20",
                     [row(shipped=shipped)])
        write_capture(self.root, "2026-12-20", DC_CAPS + DNB_CAPS)
        with open(os.path.join(self.root, "2026-12-20",
                               "results.json"), "w") as fh:
            json.dump({"fixtures": [{"eventId": "ev1",
                                     "status": "ended",
                                     "home_score": 2,
                                     "away_score": 1}]}, fh)
        report = run_settle(self.root, D)
        self.assertEqual(report["verdict"], "PASS_SETTLED")
        lines = self.ledger()
        self.assertEqual([(l["date"], l["phase"], l["counted"])
                          for l in lines],
                         [("2026-12-20", "settled_pass", 1)])
        self.assertEqual(run_settle(self.root, D)["verdict"],
                         "PASS_SETTLED")
        self.assertEqual(len(self.ledger()), 1)

    def test_closing_prices_gz_and_results_merge(self):
        prices = {"prices": {"ev1": [{"market_id": "10"}]}}
        with gzip.open(os.path.join(self.root, "2026-12-19",
                                    "closing_prices.json.gz"),
                       "wt") as fh:
            json.dump(prices, fh)
        merged = merged_closing_prices(self.root, D)
        self.assertEqual(merged["prices"]["ev1"],
                         [{"market_id": "10"}])
        # Later ended result beats an earlier pending one; held
        # disputed ids are unioned for the adapter to hold pending.
        with open(os.path.join(self.root, "2026-12-20",
                               "results.json"), "w") as fh:
            json.dump({"fixtures": [{"eventId": "ev1",
                                     "status": "notstarted"}],
                       "disputed": ["ev9"]}, fh)
        with open(os.path.join(self.root, "2026-12-22",
                               "results.json"), "w") as fh:
            json.dump({"fixtures": [{"eventId": "ev1",
                                     "status": "ended",
                                     "home_score": 1,
                                     "away_score": 0}]}, fh)
        results = merged_results(self.root, D)
        self.assertEqual(results["fixtures"][0]["status"], "ended")
        self.assertEqual(results["disputed"], ["ev9"])

    def test_first_real_checks_dc_names_and_keep_implied(self):
        bad_dc = row(target=leg("Double Chance", "1X or Bust",
                                "10", "double_chance"))
        keep = row(event="ev2", action="KEEP_LABELLED",
                   shipped=leg("Draw No Bet", "Home", "11",
                               "draw_no_bet"))
        keep["shipped"]["implied_prob"] = None
        checks = first_real_checks([bad_dc, keep])
        self.assertEqual([c["outcome"]
                          for c in checks["dc_bad_names"]],
                         ["1X or Bust"])
        self.assertEqual(checks["keep_shipped_implied_missing"],
                         ["ev2"])


if __name__ == "__main__":
    unittest.main()
