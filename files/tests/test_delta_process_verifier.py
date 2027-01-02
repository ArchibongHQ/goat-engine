#!/usr/bin/env python3
"""Delta slice D (14 Dec 2026): process/verifier omitted items.

Covers: news ablation shadow record, midday information-only drops,
verifier >2pt pure-win-probability swap rule (no EV condition),
seeded mutation harness kill rate, and 9 named board regressions
(board01..board09) from audit/board defects.

Run targeted only:
  cd files && python3 -m unittest tests.test_delta_process_verifier -v
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import board_gate
import build_telegram_codes_message as tg
import midday_value_gate as mvg
import mutation_harness
import news_ablation as na
import run_checklist as rc
import slip_builder
import story_gate
from engine import goal_verifier as gv
from engine.goat_verifier_rederive import is_under_direction

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=WAT)


def _bd(news, edge=50.0):
    return {"edge": edge, "confidence": 60.0, "data": 50.0,
            "lowvar": 50.0, "news": news,
            "weights": {"edge": 0.4, "confidence": 0.2, "data": 0.15,
                        "lowvar": 0.15, "news": 0.1}}


def _sel(eid, news, **kw):
    v = {"verdict": "SELECTION", "eventId": eid, "home": "H" + eid,
         "away": "A" + eid, "market": "Over/Under",
         "outcome": "Over 2.5", "score_breakdown": _bd(news)}
    v.update(kw)
    return v


class TestNewsAblation(unittest.TestCase):
    def test_shadow_record_ranks_picks_and_no_mutation(self):
        verdicts = [
            _sel("a", 100.0, candidates=[
                {"market": "Over/Under", "outcome": "Over 2.5",
                 "score_breakdown": _bd(100.0, edge=40.0)},
                {"market": "1X2", "outcome": "Home",
                 "score_breakdown": _bd(0.0, edge=55.0)}]),
            _sel("b", 0.0),
            {"verdict": "SELECTION", "eventId": "c",
             "score_breakdown": {}},
            {"verdict": "NO_BET", "eventId": "d"},
        ]
        before = copy.deepcopy(verdicts)
        rec = na.ablate(verdicts, top_n=1)
        self.assertEqual(verdicts, before)  # shadow: never mutates
        self.assertTrue(rec["shadow_only"])
        self.assertEqual(rec["selections_scored"], 2)
        self.assertEqual(rec["selections_skipped"], 1)
        self.assertEqual(rec["skipped"][0]["eventId"], "c")
        rows = {r["eventId"]: r for r in rec["rows"]}
        # news 100 at weight .1 vs neutral 50: +5.0 attributable.
        self.assertEqual(rows["a"]["news_delta"], 5.0)
        self.assertEqual(rows["b"]["news_delta"], -5.0)
        self.assertEqual(rows["a"]["rank_with_news"], 1)
        # Candidate pick flips without news (edge-55 candidate wins
        # once the news-100 candidate is neutralised).
        self.assertTrue(rows["a"]["pick_changed_without_news"])
        self.assertEqual(rec["pick_changed"], 1)


class TestMiddayInformationOnlyDrops(unittest.TestCase):
    LEG = {"eventId": "e1", "market_id": "18", "specifier": "total=2.5",
           "outcome": "Over 2.5", "market": "Over/Under",
           "kickoff_wat": "2026-12-14T20:00:00+01:00",
           "analysed_odds": 2.0, "raw_prob": 70.0, "raw_edge": 10.0}
    # Test-change-reason: Oracle identity needs the market name.
    LIVE = {"markets": [{"id": "18", "name": "Over/Under",
                         "specifier": "total=2.5",
                         "outcomes": {"Over 2.5": 1.4,
                                      "Under 2.5": 3.0}}]}

    def test_price_only_edge_loss_flags_never_drops(self):
        row = mvg.gate_leg(dict(self.LEG), {}, self.LIVE, False,
                           {}, {}, NOW)
        self.assertEqual(row["status"], "edge_below_gate_live")
        self.assertEqual(row["action"], "FLAG_ONLY")

    def test_news_invalidation_drops(self):
        row = mvg.gate_leg(dict(self.LEG), {}, self.LIVE, True,
                           {}, {}, NOW)
        self.assertEqual((row["status"], row["action"]),
                         ("news_invalidates", "DROP"))

    def test_market_gone_drops(self):
        row = mvg.gate_leg(dict(self.LEG), {}, {"markets": []}, False,
                           {}, {}, NOW)
        self.assertEqual((row["status"], row["action"]),
                         ("market_no_longer_offered", "DROP"))

    def test_guard_rejects_price_only_drop(self):
        with self.assertRaises(ValueError):
            mvg.assert_information_only_drops(
                [{"eventId": "e1", "status": "edge_below_gate_live",
                  "action": "DROP"}])
        # Information drops pass the guard.
        mvg.assert_information_only_drops(
            [{"eventId": "e1", "status": "news_invalidates",
              "action": "DROP"}])


class TestVerifierSwapRule(unittest.TestCase):
    def test_swap_gain_boundary_is_strictly_over_2pts(self):
        self.assertFalse(gv.swap_gain_ok(72.0, 70.0))   # exactly +2
        self.assertTrue(gv.swap_gain_ok(72.1, 70.0))
        self.assertFalse(gv.swap_gain_ok(None, 70.0))
        self.assertFalse(gv.swap_gain_ok(90.0, None))

    def test_clause_b3_ev_gate_documented_not_clause_c(self):
        # Clause (C) swap_gain_ok has no EV input at all (above).
        # Clause (B3) still gates DNB/DC targets on rule-25 EV>=0:
        # removing it jumped frozen-board swaps 5->18 in this slice,
        # so it stays pending Peter's standing-rule call (documented
        # in goal_verifier). Pin current behaviour either way.
        event = {"odds": {"markets": [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 1.50, "Draw": 4.00, "Away": 7.00}}]}}
        target = {"market": "Draw No Bet", "outcome": "Home",
                  "specifier": "", "odds": 1.05,
                  "family": "draw_no_bet"}
        self.assertLess(gv._rule25_ev(target, event), 0)
        ok, reasons = gv.target_passes_checks(target, event, {})
        self.assertFalse(ok)
        self.assertTrue(any("rule-25 EV" in r and "< 0" in r
                            for r in reasons), reasons)
        ok2, reasons2 = gv.target_passes_checks(target, None, {})
        self.assertFalse(ok2)
        self.assertTrue(any("unverifiable" in r for r in reasons2))

    def test_decide_swaps_on_chat_gain_despite_negative_edge(self):
        verdict = {"market": "Over/Under", "outcome": "Over 2.5",
                   "market_id": "18", "specifier": "total=2.5",
                   "confidence": 60.0, "odds": 2.0}
        cand = {"market": "1X2", "outcome": "Home", "market_id": "1",
                "specifier": "", "odds": 1.30, "probability": 0.85,
                "implied_prob": 75.0, "edge": -5.0,
                "family": "1x2", "confidence": 80.0,
                "combined_score": 50.0}
        self.assertGreater(gv.chat_for_candidate(cand, verdict), 62.0)
        action, target, _trig, _reason = gv.decide_goal_action(
            verdict, {"verdict": "NOT_SUPPORTED"}, None, [cand])
        self.assertEqual(action, "SWAP")
        self.assertIs(target, cand)


class TestMutationHarness(unittest.TestCase):
    def test_seeded_mutants_all_killed(self):
        report = mutation_harness.run(seed=0)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["survived"], [])
        self.assertEqual(report["harness_errors"], 0)
        self.assertEqual(report["retired"], 0)
        self.assertEqual(report["killed"] + report["survived_count"]
                         + report["harness_errors"] + report["retired"],
                         report["specified"])
        self.assertEqual(report["kill_rate"], 1.0)
        self.assertEqual(report["exit_code"], 0)
        self.assertGreaterEqual(report["specified"], 12)


def _telegram_build(codes, slips, verdicts=None):
    with tempfile.TemporaryDirectory(prefix="goat-tg-") as tmp:
        for name, obj in (("codes.json", codes), ("slips.json", slips),
                          ("verdicts.json",
                           verdicts or {"verdicts": []})):
            with open(os.path.join(tmp, name), "w") as fh:
                json.dump(obj, fh)
        return tg.build(tmp, "2026-12-14")


class TestBoardRegressions(unittest.TestCase):
    """9 named board regressions (audit/board defects)."""

    def test_board01_story_stamp_repaired_to_truth(self):
        v = {"verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "confidence": 70.0, "value_edge": 5.0, "raw_edge": 5.0,
             "story_pick": {"market": "1X2", "outcome": "Away"},
             "story_disagrees": False, "story_exact_match": True}
        board_gate.selection_violations(v)
        self.assertTrue(v["story_disagrees"])
        self.assertFalse(v["story_exact_match"])

    def test_board02_under_pivot_win_either_half_no(self):
        self.assertTrue(is_under_direction(
            "halves", "Home To Win Either Half", "No"))
        self.assertFalse(is_under_direction(
            "halves", "Home To Win Either Half", "Yes"))
        self.assertTrue(tg.is_under_direction(
            {"market": "Home To Win Either Half", "outcome": "No"}))

    def test_board03_duplicate_telegram_line_code_once(self):
        text = _telegram_build(
            {"codes": {"1000 odds": "ABC123", "800.17 odds": "ABC123"}},
            {"slips": [{"name": "800.17 odds",
                        "category": "thousand_odds",
                        "combined_odds": 800.17, "hit_rate": 0.5,
                        "legs": [{"eventId": "e1"}, {"eventId": "e2"}]}]})
        # One line: labelled code plus its load link (code twice).
        self.assertEqual(text.count("SportyBet code: ABC123"), 1)

    def test_board04_bookkeeping_no_code(self):
        # Legs but no code and no unbooked marker: refuse, never
        # print a booked-looking line.
        with self.assertRaises(SystemExit):
            _telegram_build(
                {"codes": {}},
                {"slips": [{"name": "3 odds", "category": "three_odds",
                            "legs": [{"eventId": "e1"}]}]})
        # Explicit unbooked: renders reason, invents no code.
        text = _telegram_build(
            {"slips": [{"category": "3 odds", "status": "unbooked",
                        "reason": "thin day"}]},
            {"slips": [{"name": "3 odds", "category": "three_odds",
                        "legs": [{"eventId": "e1"}]}]})
        # Test-change-reason: Telegram text cleans dashes to hyphens.
        self.assertRegex(
            text, r"No code today \(\d+ slips\)\n- 3 odds: Thin day\.")
        self.assertNotIn("SportyBet code:", text)

    def test_board05_checklist_env_determinism(self):
        table = {"1": True, "true": True, " TRUE ": True, "yes": True,
                 "0": False, "false": False, "": False, "on": False,
                 "2": False}
        for value, expected in table.items():
            with mock.patch.dict(os.environ, {"GOAT_PROBE_FLAG": value}):
                self.assertEqual(rc._env_flag("GOAT_PROBE_FLAG"),
                                 expected, value)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(rc._env_flag("GOAT_PROBE_FLAG"))

    def test_board06_srl_never_analysed(self):
        self.assertTrue(rc.is_srl({"league": "SRL League",
                                   "home": "A", "away": "B"}))
        self.assertTrue(rc.is_srl({"league": "L", "home": "A SRL",
                                   "away": "B"}))
        self.assertFalse(rc.is_srl({"league": "Premier League",
                                    "home": "Arsenal",
                                    "away": "Chelsea"}))

    def test_board07_odds_target_shortfall_renamed_honestly(self):
        cfg = {"categories": [{"name": "thousand_odds",
                               "display": "1000 odds",
                               "build": {"kind": "first_reach",
                                         "floor": 800, "ceiling": 1250}}]}
        name, renamed, _ = slip_builder.achieved_display_name(
            "thousand_odds", 99.59, cfg)
        self.assertEqual((name, renamed), ("99.59 odds", True))
        name, renamed, _ = slip_builder.achieved_display_name(
            "thousand_odds", 1000.0, cfg)
        self.assertEqual((name, renamed), ("1000 odds", False))

    def test_board08_one_name_one_code_identity(self):
        leg = {"eventId": "e1", "market_id": "1", "specifier": "",
               "outcome": "Home"}
        problems = slip_builder.validate_product_identity([
            {"category": "a", "name": "3 odds", "code": "XYZ",
             "legs": [leg]},
            {"category": "b", "name": "5 odds", "code": "XYZ",
             "legs": [dict(leg, eventId="e2")]}])
        self.assertTrue(problems)

    def test_board09_story_rates_truthful(self):
        verdicts = [
            {"verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "story_pick": {"market": "1X2", "outcome": "Home"}},
            {"verdict": "SELECTION", "market": "1X2", "outcome": "Away",
             "story_pick": {"market": "1X2", "outcome": "Home"}},
            {"verdict": "NO_BET", "market": "1X2", "outcome": "Draw"},
        ]
        rates = story_gate.board_rates(verdicts)
        self.assertEqual(rates["selections"], 2)
        self.assertEqual(rates["story_exact_match_rate"], 0.5)
        self.assertEqual(rates["story_aligned_rate"], 0.5)


if __name__ == "__main__":
    unittest.main()
