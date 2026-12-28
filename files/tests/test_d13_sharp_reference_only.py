#!/usr/bin/env python3
"""D-13 tests: Pinnacle sharp price as a closing-line-value reference.

Run from files/:
    python3 -m unittest tests.test_d13_sharp_reference_only -v

Decision D-13 (10 Dec 2026, "Adopt as a reference"): the Pinnacle
sharp price is a CLV reference ONLY, never a pick input -- it must
not enter the pick rule, the edge gate, or any selection logic.
Scope: 1X2 only. Source: the existing OddsPapi key (verified live
1 Dec 2026; the December quota is exhausted, so closes are 0 until
the monthly reset -- no new key is needed).

These tests pin the three load-bearing properties:
  1. No config can rank by sharp price (the "sharp_edge" rank key
     is locked out of VALID_RANK_KEYS).
  2. Attaching sharp-edge records to legs never changes a built
     slip, even when the sharp price strongly disagrees with the
     pick (the plan Phase 4 sharp-price test).
  3. A scored pick's sharp CLV row carries the source AND the
     close's timestamp, so the reference is auditable per pick.
Stdlib only; synthetic verdicts and hand-built closes throughout --
no live calls, no quota spend.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, STAGE)

import clv as clv_mod
import sharp_edge
import slip_builder

CONFIG = os.path.join(os.path.dirname(STAGE), "slips_config.json")
REGEN_TIME = "2026-12-03 08:00:00+01:00"

# Goal Rush joined 13 Dec 2026 (Peter 21:43 WAT, duplicate of
# three_odds, max 50): built board flag-OFF is 13 slips.
APPROVED = ["three_odds", "three_odds_enhanced", "steady_2", "steady_5", "bold_10",
            "bold_20",
            "long_50", "long_100", "goal_rush", "corners_10",
            "halves_10", "value_picks", "banker_treble",
            "clean_sheet", "single_pick", "singles_basket", "ev_plus_six",
            "lottery_ticket", "xg_10", "nonsenior", "overnight",
            "oracle_best_40", "goat_best_40",
            "oracle_goat_best_40", "agreement_best_40",
            "arbiter_best_40"]
# Test-change-reason: Peter retired six categories on
# 23 Dec 2026 at 18:22 WAT, leaving twenty-one.
# Test-change-reason: Peter added five Best 40 categories
# 28 Dec 2026, twenty-six active, thirteen core and thirteen
# optional. Stale twenty-one count updated to the true 26.
# Retired categories must not build on a new board.
# Audit 18 Dec 2026: ev_plus_six, verified_three and
# plus_line_away_five joined, taking the board to 19 categories.
# PR #711 then restored three_odds first, taking it to 20; PR #719 added
# three_odds_enhanced second, taking it to 21.
# Test-change-reason: approved P categories (19 Dec 2026) add
# single_pick, the three Slip Score slips, non_under_three and
# singles_basket after clean_sheet, for 27 in total.
# NOTE: "nonsenior" joined the board in D-17 (PR #94, merged just
# before this PR's merge). The D-13 test was written against the
# 11-slip board and went stale at merge time; the 12-slip list above
# is the board order in slips_config.json.


def make_verdict(i, combined=60.0, edge=5.0):
    """One synthetic eligible 1X2 verdict (shape: test_slip_builder_honesty)."""
    gv = {
        "action": "KEEP",
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        # Exact-leg audit stamp (Q4/Q17): the release gate
        # fails closed without a fresh SUPPORTED audit on this
        # market, specifier, outcome and price.
        "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": 65.0,
                           "audited_market": "1X2",
                           "audited_specifier": "",
                           "audited_outcome": "Home",
                           "audited_odds": 2.44},
        "reason": "synthetic",
    }
    return {
        "eventId": "E%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Test League", "level": "Senior",
        "kickoff_wat": "2026-12-03 12:00:00+01:00",
        "verdict": "SELECTION", "market": "1X2",
        "market_id": "1", "specifier": "",
        "outcome": "Home", "odds": 2.44,
        # Probability truth agrees (Q4/Q17): edge and EV are
        # derived from confidence 65 at 2.44, implied sits 8
        # points under confidence, odds age is recorded, so
        # legs actually ship and the pick comparison has teeth.
        # The edge parameter only feeds score_breakdown.
        "raw_prob": 65.0, "combined_score": combined,
        "confidence": 65.0, "c_hat": 65.0, "lb_ev": 0.05,
        "implied_prob": 57.0, "ev_value": 58.6,
        "odds_age_hours": 1.0,
        "value_edge": round(65.0 - 100.0 / 2.44, 2),
        "raw_edge": round(65.0 - 100.0 / 2.44, 2),
        "score_breakdown": {"edge": edge},
        "thin_data": False, "early_pass_done": False,
        "pivoted": False, "original_under_market": None,
        "goal_verifier": gv,
    }


def board_verdicts():
    # Combined scores descend 90 -> 10 so the ranking order is
    # deterministic; E12 is the lowest-ranked leg.
    return [make_verdict(i, combined=100.0 - 8.0 * i)
            for i in range(1, 13)]


def _close(odds, fair, created_at=None):
    close = {
        "odds": odds, "fair_odds": fair,
        "bookmaker": "pinnacle", "provider": "oddspapi",
        "quality": "KICKOFF_PROXY",
        "source": "oddspapi:pinnacle:history",
    }
    if created_at is not None:
        close["created_at"] = created_at
    return close


# The sharp price disagrees with the pick: E12 (lowest combined
# score, ranked last) has a +57% sharp edge at 2.44 vs fair 1.55,
# while E01 (top-ranked) has a -19% sharp edge (fair 3.00).
DISAGREEING_CLOSES = {
    "E12": _close({"Home": 1.50, "Draw": 4.00, "Away": 7.00},
                  {"Home": 1.55, "Draw": 4.20, "Away": 7.40},
                  created_at={"Home": "2026-12-01T00:55:10.447Z",
                              "Draw": "2026-12-01T00:55:10.447Z",
                              "Away": "2026-12-01T00:55:10.447Z"}),
    "E01": _close({"Home": 2.90, "Draw": 3.60, "Away": 2.50},
                  {"Home": 3.00, "Draw": 3.70, "Away": 2.60}),
}


class TestReferenceOnlyLock(unittest.TestCase):
    def test_pool_naming_sharp_edge_rejected(self):
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        pools = (cfg.get("global") or {}).get("pools") or {}
        pool_name = next(iter(pools))
        cfg["global"]["pools"][pool_name]["rank_key"] = "sharp_edge"
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as f:
            json.dump(cfg, f)
            tmp = f.name
        try:
            with self.assertRaises(slip_builder.SlipConfigError):
                slip_builder.load_config(tmp)
        finally:
            os.remove(tmp)

    def test_category_naming_sharp_edge_rejected(self):
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["categories"][0]["rank_key"] = "sharp_edge"
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as f:
            json.dump(cfg, f)
            tmp = f.name
        try:
            with self.assertRaises(slip_builder.SlipConfigError):
                slip_builder.load_config(tmp)
        finally:
            os.remove(tmp)

    def test_shipped_config_names_no_sharp_edge(self):
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        pools = (cfg.get("global") or {}).get("pools") or {}
        for name, pool in pools.items():
            if isinstance(pool, dict):
                self.assertNotEqual(pool.get("rank_key"), "sharp_edge",
                                    name)
        for cat in cfg.get("categories") or []:
            if isinstance(cat, dict):
                self.assertNotEqual(cat.get("rank_key"), "sharp_edge",
                                    cat.get("name"))


class TestPickUnchangedBySharp(unittest.TestCase):
    def test_slip_identical_with_and_without_sharp_records(self):
        # The plan Phase 4 sharp-price test: the sharp price
        # disagrees with the pick (E12's sharp edge is +57% while it
        # ranks last on combined score) and the pick does not change.
        cfg = slip_builder.load_config(CONFIG)
        plain = slip_builder.build_slips(board_verdicts(), None, cfg,
                                         regen_time=REGEN_TIME)
        self.assertEqual(list(plain), APPROVED)
        with_sharp = copy.deepcopy(board_verdicts())
        sharp_edge.attach_sharp_edges(with_sharp, DISAGREEING_CLOSES)
        # The record IS attached (the reference exists), and it
        # favours the lowest-ranked leg.
        e12 = next(v for v in with_sharp if v["eventId"] == "E12")
        self.assertEqual(e12["sharp_edge"]["sharp_edge"], "available")
        self.assertGreater(e12["sharp_edge"]["sharp_edge_pct"], 50.0)
        ranked = slip_builder.build_slips(with_sharp, None, cfg,
                                          regen_time=REGEN_TIME)
        self.assertEqual(list(ranked), APPROVED)
        for name in APPROVED:
            self.assertEqual(
                [v["eventId"] for v in ranked[name]["legs"]],
                [v["eventId"] for v in plain[name]["legs"]],
                name)


class TestReferenceRow(unittest.TestCase):
    def test_sharp_clv_row_carries_source_and_timestamp(self):
        leg = {"outcome": "Home", "odds": 2.44}
        close = DISAGREEING_CLOSES["E12"]
        row = clv_mod.sharp_clv_for_pick(leg, close)
        self.assertEqual(row["sharp_clv"], "available")
        self.assertEqual(row["reference"], "sharp_pinnacle")
        self.assertEqual(row["provider"], "oddspapi")
        self.assertEqual(row["bookmaker"], "pinnacle")
        self.assertEqual(row["source"], "oddspapi:pinnacle:history")
        self.assertEqual(row["closing_created_at"],
                         "2026-12-01T00:55:10.447Z")

    def test_old_close_without_created_at_still_available(self):
        leg = {"outcome": "Home", "odds": 2.44}
        close = DISAGREEING_CLOSES["E01"]
        row = clv_mod.sharp_clv_for_pick(leg, close)
        self.assertEqual(row["sharp_clv"], "available")
        self.assertIsNone(row["closing_created_at"])

    def test_missing_close_is_not_available_not_zero(self):
        leg = {"outcome": "Home", "odds": 2.44}
        row = clv_mod.sharp_clv_for_pick(leg, None)
        self.assertEqual(row["sharp_clv"], "not_available")
        self.assertIn("reason", row)


if __name__ == "__main__":
    unittest.main()
