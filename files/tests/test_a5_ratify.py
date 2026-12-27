#!/usr/bin/env python3
"""Ratification tests for A5 (ORACLE import item 5) — staged, 1 Dec 2026.

Run: python3 -m unittest discover -s tests -v   (from the goal files dir)
or:  python3 tests/test_a5_ratify.py

These tests pin the A5 ratification findings. Several FAIL on the live
code as staged and PASS only after the staged patches are applied —
that is deliberate (prove-it-can-go-red):
  * TestSlipVerdictPending — patch_01 (live code grades an unplayed
    slip "L" and a half-decided slip "W").
  * TestDocstringsTellTheTruth — patch_03 (live docstrings still state
    the C3 falsehood and the stale _stamp_odds_open claim).
  * TestLearningOddsOpenStamped — patch_02 (live code ignores the
    stamped odds_open on the verdict).
  * TestHealthCheckNewBands — patch_04 (live code mislabels an
    uncomputable Brier skill as "worse than the market").
The quarter-line matrix test (TestQuarterLineFirstPrinciples) is a
mutation killer: it re-derives every letter from first principles
(split + average the stake fractions), so any mutation of
quarter_split / _combine / grade_asian_total breaks it.
"""

import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import claimed_probability as cp
import grading
import learning
import learning_health_check as lhc
import oracle_grading as og
import scoring

LETTER = og.RESULT_LETTER


# --------------------------------------------------------------------------
# Patch 01 — slip verdict "pending"
# --------------------------------------------------------------------------

class TestSlipVerdictPending(unittest.TestCase):
    def _leg(self, eid, outcome="Home", odds=2.0):
        return {"eventId": eid, "market": "1X2", "market_family": "1x2",
                "outcome": outcome, "odds": odds}

    def test_all_unsettled_slip_is_pending_not_loss(self):
        slips = {"S": {"legs": [self._leg("sr:match:1"), self._leg("sr:match:2")]}}
        out = scoring.score_slips(slips, {})
        self.assertEqual(out["S"]["stats"]["slip_verdict"], "pending")
        self.assertEqual(out["S"]["stats"]["n_unsettled"], 2)
        self.assertEqual(out["S"]["stats"]["n_graded"], 0)

    def test_half_decided_slip_is_pending_not_win(self):
        # One leg won, one still unplayed: the acca cannot have won yet.
        res = {"sr:match:1": {"home_score": 2, "away_score": 0,
                              "ht_home": 1, "ht_away": 0, "source": "gismo"}}
        slips = {"S": {"legs": [self._leg("sr:match:1"), self._leg("sr:match:2")]}}
        out = scoring.score_slips(slips, res)
        self.assertEqual(out["S"]["stats"]["slip_verdict"], "pending")
        self.assertEqual(out["S"]["stats"]["n_unsettled"], 1)

    def test_settled_loser_still_kills_a_pending_slip(self):
        res = {"sr:match:1": {"home_score": 0, "away_score": 3,
                              "ht_home": 0, "ht_away": 1, "source": "gismo"}}
        slips = {"S": {"legs": [self._leg("sr:match:1"), self._leg("sr:match:2")]}}
        out = scoring.score_slips(slips, res)
        self.assertEqual(out["S"]["stats"]["slip_verdict"], "L")

    def test_all_push_and_all_win_unchanged(self):
        res = {"sr:match:1": {"home_score": 1, "away_score": 1,
                              "ht_home": 0, "ht_away": 0, "source": "gismo"},
               "sr:match:2": {"home_score": 0, "away_score": 0,
                              "ht_home": 0, "ht_away": 0, "source": "gismo"}}
        dnb = {"S": {"legs": [
            {"eventId": "sr:match:1", "market": "Draw No Bet",
             "market_family": "draw_no_bet", "outcome": "Home", "odds": 1.70},
            {"eventId": "sr:match:2", "market": "Draw No Bet",
             "market_family": "draw_no_bet", "outcome": "Away", "odds": 1.80}]}}
        self.assertEqual(scoring.score_slips(dnb, res)["S"]["stats"]["slip_verdict"], "P")
        res_w = {"sr:match:1": {"home_score": 2, "away_score": 0,
                                "ht_home": 1, "ht_away": 0, "source": "gismo"}}
        slips = {"S": {"legs": [self._leg("sr:match:1")]}}
        self.assertEqual(scoring.score_slips(slips, res_w)["S"]["stats"]["slip_verdict"], "W")

    def test_empty_slip_is_pending(self):
        out = scoring.score_slips({"S": {"legs": []}}, {})
        self.assertEqual(out["S"]["stats"]["slip_verdict"], "pending")


# --------------------------------------------------------------------------
# 5b grader at the ADAPTER level (existing tests cover oracle_grading
# directly; these cover grade_goat_pick dispatch for quarter lines)
# --------------------------------------------------------------------------

class TestAdapterQuarterLines(unittest.TestCase):
    def test_over_225_at_exactly_2_is_half_loss_via_adapter(self):
        pick = {"market_family": "totals", "market": "Over/Under",
                "outcome": "Over 2.25", "specifier": "total=2.25", "odds": 1.95}
        res = {"home_score": 1, "away_score": 1, "ht_home": 0, "ht_away": 0,
               "source": "gismo:match_info"}
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "U")
        self.assertAlmostEqual(
            grading.grade_goat_pick(pick, res)["profit_units"], -0.5)

    def test_under_225_at_exactly_2_is_half_win_via_adapter(self):
        pick = {"market_family": "totals", "market": "Over/Under",
                "outcome": "Under 2.25", "specifier": "total=2.25", "odds": 1.95}
        res = {"home_score": 1, "away_score": 1, "ht_home": 0, "ht_away": 0,
               "source": "gismo:match_info"}
        grade = grading.grade_goat_pick(pick, res)
        self.assertEqual(grade["outcome"], "V")
        self.assertAlmostEqual(grade["profit_units"], 0.5 * (1.95 - 1.0))

    def test_ah_minus_125_at_1_0_is_half_loss_via_adapter(self):
        pick = {"market_family": "asian_handicap", "market": "Asian Handicap",
                "outcome": "Home (-1.25)", "specifier": "hcp=-1.25", "odds": 1.90}
        res = {"home_score": 1, "away_score": 0, "ht_home": 1, "ht_away": 0,
               "source": "gismo:match_info"}
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "U")

    def test_team_total_quarter_line_via_adapter(self):
        pick = {"market_family": "team_totals", "market": "Home O/U",
                "outcome": "Over 1.25", "specifier": "total=1.25", "odds": 2.10}
        res = {"home_score": 1, "away_score": 0, "ht_home": 1, "ht_away": 0,
               "source": "gismo:match_info"}
        self.assertEqual(grading.grade_goat_pick(pick, res)["outcome"], "U")


# --------------------------------------------------------------------------
# Mutation killer: first-principles quarter-line matrix
# --------------------------------------------------------------------------

def _first_principles_total(total_goals, line, side):
    """Independent re-derivation: split the quarter line, grade each
    half-line, average the stake fractions. No oracle_grading calls."""
    frac = {"win": 1.0, "half-win": 0.5, "push": 0.0,
            "half-loss": -0.5, "loss": -1.0}

    def single(margin):
        if margin > 0:
            return "win"
        if margin < 0:
            return "loss"
        return "push"

    def combine(a, b):
        mean = (frac[a] + frac[b]) / 2.0
        for name, f in frac.items():
            if abs(f - mean) < 1e-9:
                return name
        raise AssertionError("unreachable quarter combination %s+%s" % (a, b))

    lo, hi = line - 0.25, line + 0.25
    out = combine(single(total_goals - lo), single(total_goals - hi))
    if side == "under":
        flip = {"win": "loss", "half-win": "half-loss", "push": "push",
                "half-loss": "half-win", "loss": "win"}
        out = flip[out]
    return LETTER[out]


class TestQuarterLineFirstPrinciples(unittest.TestCase):
    def test_total_matrix_matches_first_principles(self):
        for line in (0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25, 3.75):
            for total in range(0, 7):
                for side in ("over", "under"):
                    got = LETTER[og.grade_asian_total(total, line, side)]
                    want = _first_principles_total(total, line, side)
                    self.assertEqual(got, want,
                                     f"total {line} {side} at {total} goals")

    def test_ah_matrix_matches_first_principles(self):
        # AH: adjusted difference d + line, same split rule.
        frac = {"win": 1.0, "half-win": 0.5, "push": 0.0,
                "half-loss": -0.5, "loss": -1.0}

        def single(margin):
            return "win" if margin > 0 else ("loss" if margin < 0 else "push")

        for line in (-1.75, -1.25, -0.75, -0.25, 0.25, 0.75, 1.25):
            for hg in range(0, 5):
                for ag in range(0, 5):
                    d = hg - ag
                    a, b = single(d + line - 0.25), single(d + line + 0.25)
                    mean = (frac[a] + frac[b]) / 2.0
                    want = LETTER[[k for k, v in frac.items()
                                   if abs(v - mean) < 1e-9][0]]
                    got = LETTER[og.grade_asian_handicap(hg, ag, line)]
                    self.assertEqual(got, want,
                                     f"AH {line} at {hg}-{ag}")


# --------------------------------------------------------------------------
# Patch 03 — docstrings must tell the truth (fail on live code)
# --------------------------------------------------------------------------

class TestDocstringsTellTheTruth(unittest.TestCase):
    def test_grade_asian_total_docstring_states_half_loss(self):
        doc = og.grade_asian_total.__doc__ or ""
        self.assertNotIn("half-wins at", doc)
        self.assertIn("half-LOSES", doc)

    def test_closing_odds_docstring_no_longer_claims_stamper_missing(self):
        import closing_odds as co_mod
        doc = co_mod.__doc__ or ""
        self.assertNotIn("could NOT be located", doc)
        self.assertIn("run.py:960", doc)
        self.assertIn("HISTORY", doc)  # 4-tier priority, not the stale 3-tier

    def test_learning_docstring_no_longer_promises_devigged_fair(self):
        doc = learning.__doc__ or ""
        self.assertNotIn("de-vigged fair where derivable", doc)
        self.assertIn("1/odds (raw implied", doc)


# --------------------------------------------------------------------------
# Patch 02 — stamped odds_open preferred
# --------------------------------------------------------------------------

class TestLearningOddsOpenStamped(unittest.TestCase):
    def _setup(self, stamped):
        verdicts = [{"eventId": "sr:match:1", "home": "A", "away": "B",
                     "league": "Test", "kickoff_wat": "2026-12-01 15:00:00+01:00",
                     "verdict": "SELECTION", "market": "1X2",
                     "market_family": "1x2", "market_id": "1", "specifier": "",
                     "outcome": "Home", "odds": 2.00, "confidence": 70,
                     "raw_prob": 72, "raw_edge": 5.0, "combined_score": 60.0,
                     "pivoted": False, "thin_data": False}]
        if stamped is not None:
            verdicts[0]["odds_open"] = stamped
        results = {"sr:match:1": {"home_score": 2, "away_score": 0,
                                  "ht_home": 1, "ht_away": 0, "source": "gismo"}}
        events = {"sr:match:1": {"eventId": "sr:match:1",
                                 "odds": {"markets": [
                                     {"id": "1", "outcomes": {"Home": 1.90,
                                                             "Draw": 3.40,
                                                             "Away": 4.20}}]}}}
        return verdicts, results, events

    def test_stamped_odds_open_wins_over_events_lookup(self):
        verdicts, results, events = self._setup(stamped=2.10)
        rows, _ = learning.build_rows(verdicts, results, "2026-12-01",
                                      events_by_id=events)
        picked = [r for r in rows if r["is_pick"]]
        self.assertEqual(len(picked), 1)
        self.assertAlmostEqual(picked[0]["odds_open"], 2.10)

    def test_no_stamp_falls_back_to_events_lookup(self):
        verdicts, results, events = self._setup(stamped=None)
        rows, _ = learning.build_rows(verdicts, results, "2026-12-01",
                                      events_by_id=events)
        picked = [r for r in rows if r["is_pick"]]
        self.assertAlmostEqual(picked[0]["odds_open"], 1.90)

    def test_upsert_keeps_first_seen_odds_open_when_new_is_none(self):
        row = {"date": "2026-12-01", "eventId": "sr:match:1",
               "type_key": "1x2_home", "odds_open": 2.10, "odds": 2.00,
               "outcome": 1, "closing_odds": None, "clv": None,
               "clv_log": None, "movement": None}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "outcomes.jsonl")
            learning.upsert_rows([row], path)
            row2 = dict(row, odds_open=None, closing_odds=1.80)
            learning.upsert_rows([row2], path)
            kept = learning.load_outcomes(path)
        self.assertEqual(len(kept), 1)
        self.assertAlmostEqual(kept[0]["odds_open"], 2.10)


# --------------------------------------------------------------------------
# Patch 04 + health-check bands (closing <50% fails; Brier skill >0.5 warns)
# --------------------------------------------------------------------------

class TestHealthCheckNewBands(unittest.TestCase):
    def _scores_doc(self, picks, outcomes_cov=1.0, close_cov=1.0,
                    mean_clv_pct=1.5):
        return {"date": "2026-12-01",
                "summary": {"overall": {"n": len(picks),
                                        "n_graded": sum(
                                            1 for p in picks
                                            if p["grade"]["outcome"] in
                                            ("W", "L", "P", "V", "U")),
                                        "roi": 0.05},
                            "coverage": {"outcomes_coverage": outcomes_cov},
                            "clv": {"closing_price_coverage": close_cov,
                                    "mean_clv_pct": mean_clv_pct}},
                "picks": picks}

    _pick_counter = [0]

    def _pick(self, outcome, profit, raw_prob=70, odds=1.5):
        # Test-change-reason: claimed probability is the only
        # forecast source for Brier and log-loss; raw_prob never
        # substitutes, so the fixture carries a signed claimed
        # fraction on exact identity.
        self._pick_counter[0] += 1
        ident = {"event_id": "sr:match:%d" % self._pick_counter[0],
                 "market": "Over/Under", "specifier": "2.5",
                 "outcome": "Over"}
        return {"eventId": ident["event_id"], "market": "Over/Under",
                "specifier": "2.5", "outcome": "Over",
                "chosen_engine": "goat",
                "grade": {"outcome": outcome, "profit_units": profit},
                "raw_prob": raw_prob, "odds": odds,
                "claimed_probability": cp.build_claimed_probability(
                    probability_fraction=raw_prob / 100.0,
                    chosen_engine="goat", identity=ident,
                    board_date="2026-12-01", generation_id="gen-1",
                    generation_binding_limit=None,
                    signed_at_wat="2026-12-01T01:00:00+01:00",
                    source_card_field="clean.probability",
                    probability_source="verdict")}

    def _run(self, doc):
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                         delete=False) as f:
            json.dump(doc, f)
            path = f.name
        try:
            return lhc.run_health(path)
        finally:
            os.unlink(path)

    def test_closing_coverage_below_50_fails(self):
        picks = [self._pick("W", 0.5), self._pick("L", -1.0),
                 self._pick("W", 0.5)]
        report = self._run(self._scores_doc(picks, close_cov=0.40))
        statuses = {c["name"]: c["status"] for c in report["checks"]}
        self.assertEqual(statuses["closing_price_coverage"], "fail")
        self.assertEqual(report["exit_code"], 2)

    def test_brier_skill_above_half_warns_suspicious(self):
        # Forecasts far better than the market reference: skill ~+1.0.
        picks = [self._pick("W", 0.9, raw_prob=99, odds=2.0)
                 for _ in range(5)]
        report = self._run(self._scores_doc(picks))
        statuses = {c["name"]: c["status"] for c in report["checks"]}
        self.assertEqual(statuses["brier_skill"], "warn")
        detail = [c["detail"] for c in report["checks"]
                  if c["name"] == "brier_skill"][0]
        self.assertIn("SUSPICIOUS", detail)

    def test_brier_skill_unavailable_says_so_not_worse(self):
        # q = 1/odds = 1.0 with y = 1 gives a zero market Brier, so the
        # skill is uncomputable (None) — the report must say that, not
        # claim our probabilities are worse than the market's.
        picks = [self._pick("W", 0.0, raw_prob=70, odds=1.0)
                 for _ in range(3)]
        report = self._run(self._scores_doc(picks))
        statuses = {c["name"]: c["status"] for c in report["checks"]}
        self.assertEqual(statuses["brier_skill"], "warn")
        detail = [c["detail"] for c in report["checks"]
                  if c["name"] == "brier_skill"][0]
        self.assertIn("skill unavailable", detail)
        self.assertNotIn("worse than the market", detail)


if __name__ == "__main__":
    unittest.main()
