"""B3 settler + daily checker tests — fake rows only, 14 Dec 2026.

Run targeted only:
  cd files && python3 -m unittest tests.test_b3_settler_checker -v
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from engine.b3_settler import (devig_prob_points, grade_leg, settle_file,
                               settle_rows)
from engine.b3_daily_check import check_rows

AT = "2026-12-16T10:49+01:00"


def leg(market, outcome, odds, spec, mid, fam, chat=70.0):
    return {"market": market, "outcome": outcome, "odds": odds,
            "specifier": spec, "market_id": mid, "family": fam,
            "implied_prob": 60.0, "edge": -1.0, "chat": chat}


def row(eid, target, shipped, schema="b3_shadow/2", counted=True):
    return {"schema": schema, "event_id": eid, "target": target,
            "shipped": shipped, "original": shipped,
            "family": target["family"], "rule25_ev_pts": -9.2,
            "chat_gain_pts": 28.8, "would_have_swapped": counted,
            "action_taken": "SWAP",
            "settlement": {"status": "pending", "home_goals": None,
                           "away_goals": None,
                           "blocked": {"result": None,
                                       "closing_odds": None,
                                       "closing_implied_prob": None},
                           "shipped": {"result": None,
                                       "closing_odds": None,
                                       "closing_implied_prob": None},
                           "settled_at": None}}


DNB_HOME = leg("Draw No Bet", "Home", 1.05, "", "11", "draw_no_bet", 88.8)
OU_OVER = leg("Over/Under", "Over 2.5", 2.0, "total=2.5", "18", "totals", 60.0)
X12_HOME = leg("1X2", "Home", 1.4, "", "1", "1x2", 73.0)
DC_1X = leg("Double Chance", "1X", 1.2, "", "10", "double_chance", 80.0)

CLOSING = {
    "sr:match:9001": [
        {"market_id": "11", "specifier": "",
         "outcomes": {"Home": 1.10, "Away": 7.0}},
        {"market_id": "18", "specifier": "total=2.5",
         "outcomes": {"Over 2.5": 1.95, "Under 2.5": 1.95}}],
    "sr:match:9002": [
        {"market_id": "11", "specifier": "",
         "outcomes": {"Home": 1.10, "Away": 7.0}},
        {"market_id": "1", "specifier": "",
         "outcomes": {"Home": 1.45, "Draw": 4.2, "Away": 7.5}}],
}


class Devig(unittest.TestCase):
    def test_devig_sums_to_100_and_below_raw(self):
        outcomes = {"Home": 1.45, "Draw": 4.2, "Away": 7.5}
        probs = [devig_prob_points(outcomes, o) for o in outcomes]
        self.assertAlmostEqual(sum(probs), 100.0, places=3)
        self.assertLess(probs[0], 100.0 / 1.45)  # never 100/odds

    def test_single_outcome_cannot_devig(self):
        self.assertIsNone(devig_prob_points({"Home": 1.10}, "Home"))

    def test_bad_odds_cannot_devig(self):
        self.assertIsNone(devig_prob_points(
            {"Home": 1.0, "Away": 7.0}, "Home"))
        self.assertIsNone(devig_prob_points(
            {"Home": "x", "Away": 7.0}, "Home"))


class Grade(unittest.TestCase):
    def test_dnb_refund_on_draw(self):
        self.assertEqual(grade_leg(DNB_HOME, 1, 1), "refund")
        self.assertEqual(grade_leg(DNB_HOME, 2, 1), "win")
        self.assertEqual(grade_leg(DNB_HOME, 0, 1), "loss")

    def test_double_chance(self):
        self.assertEqual(grade_leg(DC_1X, 0, 0), "win")
        self.assertEqual(grade_leg(DC_1X, 0, 2), "loss")

    def test_totals_push_refund(self):
        over3 = leg("Over/Under", "Over 3", 2.1, "total=3", "18", "totals")
        self.assertEqual(grade_leg(over3, 2, 1), "refund")
        self.assertEqual(grade_leg(OU_OVER, 2, 1), "win")

    def test_asian_handicap_refund_and_quarter_ungradeable(self):
        ah = leg("Asian Handicap", "Home -1", 1.9, "hcp=-1", "16",
                 "asian_handicap")
        self.assertEqual(grade_leg(ah, 2, 1), "refund")
        quarter = leg("Asian Handicap", "Home -0.25", 1.9, "hcp=-0.25",
                      "16", "asian_handicap")
        self.assertIsNone(grade_leg(quarter, 1, 1))

    def test_unknown_family_ungradeable(self):
        weird = leg("Win Either Half", "Home", 1.5, "", "99",
                    "win_either_half")
        self.assertIsNone(grade_leg(weird, 2, 0))


class Settle(unittest.TestCase):
    def test_both_halves_settled_with_devigged_closing(self):
        rows = [row("sr:match:9001", DNB_HOME, OU_OVER),
                row("sr:match:9002", DNB_HOME, X12_HOME)]
        results = {"sr:match:9001": {"status": "finished",
                                     "home_goals": 1, "away_goals": 1},
                   "sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, rep = settle_rows(rows, results, CLOSING, AT)
        self.assertEqual(rep["settled"], 2)
        s1 = out[0]["settlement"]
        self.assertEqual(s1["blocked"]["result"], "refund")   # DNB draw
        self.assertEqual(s1["shipped"]["result"], "loss")     # Over 2.5, 2 goals
        self.assertEqual(s1["status"], "settled")
        self.assertEqual(s1["blocked"]["closing_odds"], 1.10)
        self.assertLess(s1["blocked"]["closing_implied_prob"],
                        100.0 / 1.10)
        self.assertEqual(out[1]["settlement"]["shipped"]["result"], "win")

    def test_idempotent_rerun_and_conflict_kept(self):
        rows = [row("sr:match:9002", DNB_HOME, X12_HOME)]
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, _ = settle_rows(rows, results, CLOSING, AT)
        again, rep = settle_rows(out, results, CLOSING, AT)
        self.assertEqual(again, out)
        self.assertEqual(rep["already_settled"], 1)
        flipped = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 0, "away_goals": 3}}
        kept, rep2 = settle_rows(out, flipped, CLOSING, AT)
        self.assertEqual(kept, out)  # never silently rewritten
        self.assertTrue(rep2["conflicts"])

    def test_v1_row_skipped_never_counted(self):
        old = row("sr:match:9001", DNB_HOME, OU_OVER,
                  schema="b3_shadow/1")
        results = {"sr:match:9001": {"status": "finished",
                                     "home_goals": 1, "away_goals": 1}}
        out, rep = settle_rows([old], results, CLOSING, AT)
        self.assertEqual(out[0], old)
        self.assertEqual(rep["skipped_not_v2"], 1)
        self.assertEqual(rep["settled"], 0)

    def test_duplicate_key_settled_once(self):
        r = row("sr:match:9002", DNB_HOME, X12_HOME)
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, rep = settle_rows([r, copy.deepcopy(r)], results, CLOSING, AT)
        self.assertEqual(rep["settled"], 1)
        self.assertEqual(len(rep["dupes"]), 1)
        self.assertEqual(out[1]["settlement"]["status"], "pending")

    def test_missing_result_stays_pending_fail_open(self):
        rows = [row("sr:match:9001", DNB_HOME, OU_OVER),
                row("sr:match:9999", DNB_HOME, X12_HOME)]
        results = {"sr:match:9001": {"status": "finished",
                                     "home_goals": 3, "away_goals": 0}}
        out, rep = settle_rows(rows, results, CLOSING, AT)
        self.assertEqual(rep["settled"], 1)
        self.assertEqual(rep["pending"], ["sr:match:9999"])
        self.assertEqual(out[1]["settlement"]["status"], "pending")

    def test_void_refunds_both_halves(self):
        rows = [row("sr:match:9001", DNB_HOME, OU_OVER)]
        out, rep = settle_rows(rows, {"sr:match:9001":
                                      {"status": "void"}}, CLOSING, AT)
        s = out[0]["settlement"]
        self.assertEqual((s["blocked"]["result"], s["shipped"]["result"]),
                         ("refund", "refund"))
        self.assertEqual(s["status"], "settled")

    def test_missing_closing_is_coverage_miss_not_backfill(self):
        rows = [row("sr:match:9002", DNB_HOME, X12_HOME)]
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, rep = settle_rows(rows, results, {}, AT)
        s = out[0]["settlement"]
        self.assertEqual(s["status"], "settled")  # result still settles
        self.assertIsNone(s["blocked"]["closing_implied_prob"])
        self.assertEqual(len(rep["closing_missing"]), 2)

    def test_ungradeable_half_blocks_settled_status(self):
        weird = leg("Win Either Half", "Home", 1.5, "", "99",
                    "win_either_half")
        rows = [row("sr:match:9002", DNB_HOME, weird)]
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, rep = settle_rows(rows, results, CLOSING, AT)
        self.assertEqual(out[0]["settlement"]["status"], "pending")
        self.assertEqual(out[0]["settlement"]["blocked"]["result"], "win")
        self.assertEqual(len(rep["ungradeable"]), 1)

    def test_bad_row_fail_open(self):
        rows = [{"schema": "b3_shadow/2", "event_id": "sr:match:9001",
                 "target": "not-a-dict", "shipped": OU_OVER,
                 "settlement": {}},
                row("sr:match:9002", DNB_HOME, X12_HOME)]
        results = {"sr:match:9001": {"status": "finished",
                                     "home_goals": 1, "away_goals": 0},
                   "sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, rep = settle_rows(rows, results, CLOSING, AT)
        self.assertEqual(rep["settled"], 1)  # good row still settles
        self.assertTrue(rep["errors"] or rep["ungradeable"])

    def test_settle_file_atomic_and_v1_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "b3_shadow_2026-12-14.jsonl")
            header = {"kind": "b3_shadow", "schema": "b3_shadow/2",
                      "rows": 1}
            with open(path, "w") as fh:
                fh.write(json.dumps(header) + "\n")
                fh.write(json.dumps(row("sr:match:9002", DNB_HOME,
                                        X12_HOME)) + "\n")
            results = {"sr:match:9002": {"status": "finished",
                                         "home_goals": 2,
                                         "away_goals": 0}}
            rep = settle_file(path, results, CLOSING, AT)
            self.assertEqual(rep["settled"], 1)
            lines = [json.loads(l) for l in open(path)]
            self.assertEqual(lines[1]["settlement"]["status"], "settled")
            rep2 = settle_file(path, results, CLOSING, AT)
            self.assertEqual(rep2["already_settled"], 1)
            # /1 file untouched
            header["schema"] = "b3_shadow/1"
            with open(path, "w") as fh:
                fh.write(json.dumps(header) + "\n")
                fh.write(json.dumps(row("sr:match:9002", DNB_HOME,
                                        X12_HOME,
                                        schema="b3_shadow/1")) + "\n")
            before = open(path).read()
            rep3 = settle_file(path, results, CLOSING, AT)
            self.assertEqual(open(path).read(), before)
            self.assertEqual(rep3["skipped_not_v2"], 1)


def header(n, schema="b3_shadow/2"):
    return {"kind": "b3_shadow", "schema": schema, "rows": n}


class Checker(unittest.TestCase):
    def test_daily_pass_pending_rows(self):
        rows = [row("sr:match:9001", DNB_HOME, OU_OVER),
                row("sr:match:9002", DNB_HOME, X12_HOME)]
        res = check_rows(header(2), rows, "daily")
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual((res["counted"], res["dnb"]), (2, 2))

    def test_v1_anywhere_fails(self):
        rows = [row("sr:match:9001", DNB_HOME, OU_OVER,
                    schema="b3_shadow/1")]
        self.assertEqual(check_rows(header(1), rows)["verdict"], "FAIL")
        rows2 = [row("sr:match:9001", DNB_HOME, OU_OVER)]
        self.assertEqual(check_rows(header(1, "b3_shadow/1"),
                                    rows2)["verdict"], "FAIL")

    def test_missing_shipped_fails(self):
        r = row("sr:match:9002", DNB_HOME, X12_HOME)
        r["shipped"] = None
        self.assertEqual(check_rows(header(1), [r])["verdict"], "FAIL")

    def test_duplicate_key_fails(self):
        r = row("sr:match:9002", DNB_HOME, X12_HOME)
        res = check_rows(header(2), [r, copy.deepcopy(r)])
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["dupes"], 1)

    def test_settled_phase_requires_both_halves(self):
        rows = [row("sr:match:9002", DNB_HOME, X12_HOME)]
        res = check_rows(header(1), rows, "settled")
        self.assertEqual(res["verdict"], "NOT_SETTLED")
        self.assertEqual(res["unsettled"], ["sr:match:9002"])
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, _ = settle_rows(rows, results, CLOSING, AT)
        res2 = check_rows(header(1), out, "settled")
        self.assertEqual(res2["verdict"], "PASS_SETTLED")
        self.assertEqual(res2["closing_coverage"], (2, 2))
        # one half wiped -> not settled, listed
        out[0]["settlement"]["shipped"]["result"] = None
        res3 = check_rows(header(1), out, "settled")
        self.assertEqual(res3["verdict"], "NOT_SETTLED")

    def test_closing_missing_is_coverage_not_fail(self):
        rows = [row("sr:match:9002", DNB_HOME, X12_HOME)]
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, _ = settle_rows(rows, results, {}, AT)
        res = check_rows(header(1), out, "settled")
        self.assertEqual(res["verdict"], "PASS_SETTLED")
        self.assertEqual(res["closing_coverage"], (0, 2))
        self.assertEqual(len(res["closing_missing"]), 2)

    def test_vigged_closing_implied_flagged_suspect(self):
        rows = [row("sr:match:9002", DNB_HOME, X12_HOME)]
        results = {"sr:match:9002": {"status": "finished",
                                     "home_goals": 2, "away_goals": 0}}
        out, _ = settle_rows(rows, results, CLOSING, AT)
        half = out[0]["settlement"]["blocked"]
        half["closing_implied_prob"] = 100.0 / half["closing_odds"] + 2
        res = check_rows(header(1), out, "settled")
        self.assertTrue(res["suspects"])


if __name__ == "__main__":
    unittest.main()
