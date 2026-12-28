#!/usr/bin/env python3
"""Integration tests: D8 honesty diagnostics inside slip_builder.

Run from the slice staging dir:
    python3 -m unittest test_slip_builder_honesty -v
Stdlib only; synthetic verdicts throughout — no live files, no booking.
The staging dir holds COPIES of the live modules; nothing here touches
~/workspace/goals/daily-oracle-report-pipeline/files/ or any run folder.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.abspath(__file__))
# Load the repository modules by their real directory, never a
# stale copy another test may have left on the path.
sys.path.insert(0, os.path.dirname(STAGE))

import slip_builder

CONFIG = os.path.join(os.path.dirname(STAGE), "slips_config.json")
# Integration layout: slips_config.json lives in the files dir (the
# parent of tests/), not beside this test file as in the slice staging
# dir. The file is byte-identical to live; same config, adapted path.
REGEN_TIME = "2026-12-03 08:00:00+01:00"

# Test-change-reason: strategy slips (17 Dec 2026) replaced the
# 13-slip board. Audit slips (18 Dec 2026) added ev_plus_six,
# verified_three and plus_line_away_five. PR #711 restored
# three_odds first and PR #719 added three_odds_enhanced
# second, so the built board was the 21 approved categories.
# Test-change-reason: the approved P categories (19 Dec 2026)
# add single_pick, the three Slip Score slips, non_under_three
# and singles_basket after clean_sheet, so the built board is
# the 27 approved categories in board order.
APPROVED = ["three_odds", "three_odds_enhanced", "steady_2", "steady_5", "bold_10",
            "bold_20", "long_50",
            "long_100", "goal_rush", "corners_10", "halves_10",
            "value_picks", "banker_treble", "clean_sheet",
            "single_pick", "singles_basket", "ev_plus_six",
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

FAKE_CONSENSUS = {
    "fixtures": {
        "E01": {"n_books": 5,
                "fair_probs": {"Home": 0.50, "Draw": 0.25,
                               "Away": 0.25},
                "fair_odds": {"Home": 2.00, "Draw": 4.00,
                              "Away": 4.00}},
    },
    "method": "test", "source": "test", "date": "2026-12-03",
    "min_books": 2,
}


def make_verdict(i, market="Over/Under", outcome="Over 1.5", odds=1.30,
                 raw_prob=70.0, combined=60.0, edge=5.0, thin=False,
                 early=False, action="KEEP", audit="SUPPORTED",
                 agree=True, kickoff="12:00", confidence=None,
                 market_id="5"):
    # Probability truth consistent by construction: confidence
    # is the implied chance plus the claimed edge, so value_edge
    # and ev_value agree with confidence and odds and the
    # release gate quarantine judges honesty, not arithmetic.
    if confidence is None:
        confidence = round(100.0 / odds + edge, 2)
    raw_prob = confidence
    gv = {
        "action": action,
        "agreement": {"agree": agree, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        # Exact-leg audit stamp (Q4/Q17): fresh SUPPORTED audit
        # on this market, specifier, outcome and price, or the
        # release gate drops the leg fail-closed.
        "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": raw_prob,
                           "audited_market": market,
                           "audited_specifier": "",
                           "audited_outcome": outcome,
                           "audited_odds": odds},
        "reason": "synthetic",
    }
    return {
        "eventId": "E%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Test League", "level": "Senior",
        "kickoff_wat": "2026-12-03 %s:00+01:00" % kickoff,
        "verdict": "SELECTION", "market": market,
        "market_id": market_id, "specifier": "",
        "outcome": outcome, "odds": odds,
        "raw_prob": raw_prob, "combined_score": combined,
        "confidence": confidence, "c_hat": confidence,
        "lb_ev": 0.05,
        # Frozen edge definition: value edge is confidence
        # minus implied probability and raw edge is raw
        # probability minus implied probability.
        "value_edge": round(confidence - 100.0 / odds, 2),
        "raw_edge": round(raw_prob - 100.0 / odds, 2),
        "implied_prob": round(100.0 / odds, 2),
        "odds_age_hours": 1.0,
        "story_pick": {"market": market, "outcome": outcome},
        "story_disagrees": False,
        "ev_value": round(confidence * odds - 100.0, 1),
        "score_breakdown": {"edge": edge},
        "thin_data": thin, "early_pass_done": early,
        "pivoted": False, "original_under_market": None,
        "goal_verifier": gv,
    }


def board_verdicts(n=60):
    # Sixty fixtures, not twelve: coverage first overlap
    # priority spends the first fixture appearances on the long
    # and bold slips under the cap of three, so a twelve
    # fixture board starves every smaller slip. The honesty
    # assertions are unchanged in kind.
    verdicts = [make_verdict(i) for i in range(1, n + 1)]
    # F10 (9 Dec 2026): the board must NOT be degenerate for Opp-1
    # exact-duplicate dedup. With all 12 legs uniform, the live v2.0
    # twenty_thousand_odds (pool union: strongest_5 + top_3 +
    # best_value_5 + top_10_singles) holds exactly the same 10 legs
    # as defensible_10 (top 10 by combined score), so Opp-1 empties
    # defensible_10 as a duplicate and the acca-gap test has no legs
    # to check. One leg with a HIGH value edge but a LOW combined
    # score separates the pools: best_value_5 (ranked by edge) takes
    # it, top_10_singles (ranked by combined score) does not, so the
    # union holds 11 legs and defensible_10 keeps its own 10. The
    # leg itself never enters defensible_10 (combined 10.0 ranks
    # 11th), so the acca-gap numbers the test pins are unchanged.
    verdicts[10]["combined_score"] = 10.0
    # A 20 point edge is the consistent high edge here: a 50
    # point claim at these odds is quarantined as implausible
    # by the release gate and could never ship on a slip.
    verdicts[10]["value_edge"] = 20.0
    verdicts[10]["confidence"] = round(100.0 / 1.30 + 20.0, 2)
    verdicts[10]["c_hat"] = verdicts[10]["confidence"]
    verdicts[10]["raw_prob"] = verdicts[10]["confidence"]
    verdicts[10]["ev_value"] = round(
        verdicts[10]["confidence"] * 1.30 - 100.0, 1)
    verdicts[10]["implied_prob"] = round(100.0 / 1.30, 2)
    verdicts[10]["raw_edge"] = 20.0
    verdicts[10]["score_breakdown"] = {"edge": 20.0}
    return verdicts


class TestHonestyAttached(unittest.TestCase):
    def test_every_slip_carries_honesty(self):
        cfg = slip_builder.load_config(CONFIG)
        slips = slip_builder.build_slips(board_verdicts(), None, cfg,
                                         regen_time=REGEN_TIME)
        self.assertEqual(list(slips), APPROVED)
        for name, info in slips.items():
            self.assertIn("honesty", info, name)
            hon = info["honesty"]
            self.assertIn("acca_gap", hon, name)
            self.assertIn("robust_edge", hon, name)
            self.assertIn("consensus", hon, name)
            self.assertIn("flags", hon, name)

    def test_honesty_never_removes_a_leg(self):
        # The same verdicts must build the same legs with honesty on
        # as the pre-D8 shape would: leg counts per slip are a pure
        # function of eligibility + config, and honesty is computed
        # after the legs are fixed. Spot-check the counts are sane
        # and every leg keeps its eventId.
        cfg = slip_builder.load_config(CONFIG)
        slips = slip_builder.build_slips(board_verdicts(), None, cfg,
                                         regen_time=REGEN_TIME)
        for name, info in slips.items():
            ids = [v["eventId"] for v in info["legs"]]
            self.assertEqual(len(ids), len(set(ids)), name)
            self.assertLessEqual(len(ids), info["category"]["max_legs"])

    def test_build_board_summary(self):
        cfg = slip_builder.load_config(CONFIG)
        board = slip_builder.build_board(board_verdicts(), cfg,
                                         regen_time=REGEN_TIME)
        self.assertIn("honesty", board)
        self.assertIn("flagged_slips", board["honesty"])
        self.assertIn("n_flagged", board["honesty"])
        # no consensus passed: every slip reports no_consensus
        for info in board["slips"].values():
            self.assertEqual(info["honesty"]["consensus"]["status"],
                             "no_consensus")

    def test_acca_gap_numbers_on_a_real_slip(self):
        cfg = slip_builder.load_config(CONFIG)
        slips = slip_builder.build_slips(board_verdicts(), None, cfg,
                                         regen_time=REGEN_TIME)
        target = slips["value_picks"]
        self.assertTrue(target["legs"])
        gap = target["honesty"]["acca_gap"]
        self.assertEqual(gap["n_legs"], len(target["legs"]))
        self.assertIsNotNone(gap["claimed"])
        self.assertIsNotNone(gap["honest"])
        self.assertIsNotNone(gap["implied_prob"])
        self.assertAlmostEqual(
            gap["implied_prob"], 1.0 / target["combined_odds"])

    def test_dominated_slip_flags(self):
        # one leg with a 20pt edge among 1pt legs: the slip holding
        # it must flag edge_dominated. Test-change-reason: a 50pt
        # edge claim is quarantined as implausible by the release
        # gate (25 point cap) and can never ship, so the shipped
        # dominated leg carries the largest consistent edge.
        verdicts = [make_verdict(1, edge=20.0)] + \
                   [make_verdict(i, edge=1.0) for i in range(2, 13)]
        cfg = slip_builder.load_config(CONFIG)
        board = slip_builder.build_board(verdicts, cfg,
                                         regen_time=REGEN_TIME)
        flagged = [name for name, flags in
                   board["honesty"]["flagged_slips"].items()
                   if "edge_dominated" in flags]
        self.assertTrue(flagged,
                        "no slip flagged edge_dominated: %r"
                        % (board["honesty"],))

    def test_consensus_outlier_flagged_on_board(self):
        # a 1X2 Home leg at 2.30 vs consensus fair 2.00 (+15%)
        verdicts = [make_verdict(1, market="1X2", outcome="Home",
                                 odds=2.30, market_id="1")] + \
                   [make_verdict(i) for i in range(2, 13)]
        cfg = slip_builder.load_config(CONFIG)
        board = slip_builder.build_board(verdicts, cfg,
                                         regen_time=REGEN_TIME,
                                         consensus=FAKE_CONSENSUS)
        found = []
        for name, info in board["slips"].items():
            for leg in info["honesty"]["consensus"]["legs"]:
                if leg.get("eventId") == "E01" and \
                        leg.get("verdict") == "above_consensus":
                    found.append(name)
        self.assertTrue(found, "E01 never flagged above_consensus")
        self.assertIn("consensus_outlier_above",
                      board["honesty"]["flagged_slips"][found[0]])

    def test_consensus_as_path(self):
        path = os.path.join(STAGE, "test_consensus.json")
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(FAKE_CONSENSUS, f)
            verdicts = [make_verdict(1, market="1X2", outcome="Home",
                                     odds=2.30, market_id="1")] + \
                       [make_verdict(i) for i in range(2, 13)]
            cfg = slip_builder.load_config(CONFIG)
            board = slip_builder.build_board(verdicts, cfg,
                                             regen_time=REGEN_TIME,
                                             consensus=path)
            statuses = {info["honesty"]["consensus"]["status"]
                        for info in board["slips"].values()}
            self.assertEqual(statuses, {"loaded"})
        finally:
            if os.path.exists(path):
                os.remove(path)


class TestEdgeWinsorizedRankKey(unittest.TestCase):
    def test_config_accepts_edge_winsorized(self):
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["categories"][5]["rank_key"] = "edge_winsorized"
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as f:
            json.dump(cfg, f)
            tmp = f.name
        try:
            loaded = slip_builder.load_config(tmp)
            self.assertEqual(loaded["categories"][5]["rank_key"],
                             "edge_winsorized")
            slips = slip_builder.build_slips(board_verdicts(), None,
                                             loaded,
                                             regen_time=REGEN_TIME)
            self.assertEqual(list(slips), APPROVED)
        finally:
            os.remove(tmp)

    def test_config_still_rejects_unknown_rank_key(self):
        with open(CONFIG, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["categories"][5]["rank_key"] = "not_a_rank_key"
        with tempfile.NamedTemporaryFile("w", suffix=".json",
                                        delete=False) as f:
            json.dump(cfg, f)
            tmp = f.name
        try:
            with self.assertRaises(slip_builder.SlipConfigError):
                slip_builder.load_config(tmp)
        finally:
            os.remove(tmp)


if __name__ == "__main__":
    unittest.main()
