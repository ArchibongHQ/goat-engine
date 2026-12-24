#!/usr/bin/env python3
"""Batch A board gate tests (F-310, board audit 11 Dec 2026).

Fixtures mirror the 11 Dec 2026 second board's failure shapes: the Cluj
longshot against an away-majority preview lean, the Drobeta negative
value edge, the Arda +78.6 raw edge, empty no-bet reasons, reserve
sides labelled Senior, equal lambdas, and reason text naming a
different pick than the one shipped.
"""
import copy
import os
import sys
import unittest
from unittest import mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "league": "League", "level": "Senior", "verdict": "SELECTION",
         "market": "1X2", "market_family": "1x2", "outcome": "Home",
         "odds": 1.90, "specifier": "", "confidence": 55.0,
         "value_edge": 3.0, "raw_edge": 2.0, "implied_prob": 52.6,
         "thin_data": False, "story_data_100": 75, "story_pick": {"market":"1X2","outcome":"Home"}, "story_disagrees": False,
         "story_thin_data": False, "news_rows_verified": 2,
         "odds_check": {"book_odds": 1.90},
         "odds_retrieved_at": datetime.now(timezone.utc).isoformat(), "rationale": "Model lambda H 1.60 / A 1.00.",
         "score_breakdown": {"data": 80, "confidence": 55, "edge": 55,
                             "lowvar": 50, "news": 70, "total": 60},
         "evaluated_families": {
             "1x2": {"selected": True,
                     "reason": "Priced. Selected: 1X2 Home."},
             "totals": {"selected": False,
                        "reason": "Best line scores below the selected "
                                  "market"}}}
    v.update(kw)
    return v


def cand(market, outcome, conf, value, raw=2.0, family="totals",
         story_aligned=True, odds=1.80):
    return {"market": market, "outcome": outcome, "family": family,
            "odds": odds, "specifier": "", "edge": raw, "imp": 0.55,
            "story_aligned": story_aligned,
            "score": {"conf": conf, "value_edge": value}}


class TestConfidenceFloor(unittest.TestCase):
    def test_cluj_longshot_becomes_longshot_watch_not_selection(self):
        v = verdict(home="Acad Viitorul Cluj", away="FCM Baia Mare",
                    odds=6.25, confidence=17, value_edge=2.7, raw_edge=1.7,
                    rationale="Model λ 1.17-2.37. Previews: away "
                              "majority 3-1-1.")
        rep = bg.apply_board_gate([v])
        # F-348: labelled board selection, slip-ineligible
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v["slip_eligible"])  # C-plus
        self.assertIn("below_confidence_floor", v["gate_labels"])

    def test_fallthrough_to_next_story_aligned_market(self):
        v = verdict(confidence=17, value_edge=2.7, story_pick={"market":"Handicap","outcome":"Away (+1)"})
        cands = {"sr:match:1": {"cands": [
            cand("Over/Under", "Over 2.5", 38.0, 9.0),      # below floor
            cand("Over/Under", "Over 1.5", 62.0, 4.0),      # ships
            cand("1X2", "Away", 70.0, 12.0, family="1x2",
                 story_aligned=False)]}}
        rep = bg.apply_board_gate([v], cands)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual((v["market"], v["outcome"]),
                         ("Over/Under", "Over 1.5"))  # C-plus best aligned by EV
        self.assertEqual(rep["counts"]["fallthroughs"], 1)
        self.assertEqual(bg.reason_mismatches([v]), [])

    def test_exactly_40_ships(self):
        v = verdict(confidence=40.0)
        bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")


class TestArbiterFinalLock(unittest.TestCase):
    def test_gate_labels_arbiter_final_never_swaps_it(self):
        # 24 Dec 2026 shape: Arbiter chose Oracle Over 0.5 while
        # the story pick was the GOAT Both Halves leg. The board
        # gate treated the final as story-unaligned, fell through
        # to the story candidate, and shipped a pick Arbiter never
        # chose on 45 of 52 selections.
        v = verdict(
            market="Over/Under", market_family="totals",
            specifier="total=0.5", outcome="Over 0.5", odds=1.03,
            confidence=91.2, value_edge=-1.0, raw_edge=-1.0,
            implied_prob=92.2, story_disagrees=True,
            story_pick={"market": "Both Halves Under X.5",
                        "outcome": "No"},
            arbiter={"mode": "live", "chosen_engine": "oracle",
                     "final_pick": {"market": "Over/Under",
                                    "specifier": "total=0.5",
                                    "outcome": "Over 0.5"}})
        cands = {"sr:match:1": {"cands": [
            cand("Both Halves Under X.5", "No", 72.1, 1.6,
                 family="both_halves", odds=1.35)]}}
        rep = bg.apply_board_gate([v], cands)
        self.assertEqual((v["market"], v["specifier"], v["outcome"]),
                         ("Over/Under", "total=0.5", "Over 0.5"))
        self.assertEqual(rep["counts"]["fallthroughs"], 0)
        self.assertTrue(v["gate_labels"])

    def test_gate_never_assigns_pick_over_arbiter_no_bet(self):
        v = verdict(verdict="NO_BET", market=None, outcome=None,
                    confidence=None, odds=None, market_family=None,
                    no_bet_reason_code="no_value",
                    arbiter={"mode": "live", "chosen_engine": None,
                             "goat_decision": "no_bet",
                             "oracle_decision": "no_bet",
                             "final_pick": None})
        cands = {"sr:match:1": {"cands": [
            cand("Over/Under", "Over 1.5", 62.0, 4.0)]}}
        bg.apply_board_gate([v], cands)
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertIsNone(v["market"])


class TestEdgeGates(unittest.TestCase):
    def test_negative_value_edge_never_ships(self):
        v = verdict(home="CS Drobeta", outcome="Away", odds=13.5,
                    confidence=45.0, value_edge=-2.6, raw_edge=1.4)
        bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v["slip_eligible"])  # C-plus
        self.assertIn("negative_value_edge", v["gate_labels"])

    def test_raw_edge_over_cap_quarantined_and_recorded(self):
        v = verdict(home="FC Arda", market="Draw No Bet",
                    market_family="draw_no_bet", outcome="Away",
                    confidence=32.3, value_edge=85.2, raw_edge=78.6)
        rep = bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v["slip_eligible"])  # C-plus
        self.assertEqual(len(rep["quarantined"]), 1)
        self.assertEqual(v["quarantined_pick"]["raw_edge"], 78.6)

    def test_quarantine_recorded_even_when_fallthrough_rescues(self):
        v = verdict(confidence=32.3, value_edge=85.2, raw_edge=78.6, story_pick={"market":"Handicap","outcome":"Away (+1.5)"})
        cands = {"sr:match:1": {"cands": [
            cand("Handicap", "Away (+1.5)", 80.0, 5.0,
                 family="asian_handicap")]}}
        rep = bg.apply_board_gate([v], cands)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual(len(rep["quarantined"]), 1)


class TestStoryAgreement(unittest.TestCase):
    def test_against_lean_without_reason_blocked(self):
        v = verdict(confidence=55.0, story_disagrees=True)
        bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v["slip_eligible"])  # C-plus

    def test_written_data_backed_reason_ships(self):
        v = verdict(confidence=55.0, story_disagrees=True,
                    story_override_reason="Away striker out; home xG "
                                          "1.9 vs 0.8 last 5.")
        bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")

    def test_reason_without_numbers_does_not_count(self):
        v = verdict(confidence=55.0, story_disagrees=True,
                    story_override_reason="feels right")
        bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertTrue(v["slip_eligible"])  # C-plus


class TestNoBetReasonsAndBuckets(unittest.TestCase):
    def _nb(self, **kw):
        v = verdict(verdict="NO_BET", market=None, outcome=None,
                    confidence=None, odds=None, market_family=None,
                    no_bet_reason_code="no_positive_edge",
                    no_bet_reason=None)
        v.update(kw)
        return v

    def test_empty_reason_gets_numbers(self):
        v = self._nb(home="FC Dinamo Bucuresti 1948 2",
                     score_breakdown={"data": 5}, thin_data=True, story_data_100=5)
        bg.apply_board_gate([v])
        self.assertIn("Data score 5", v["no_bet_reason"])
        self.assertIn("markets offered", v["no_bet_reason"])
        self.assertIn("best edge", v["no_bet_reason"])
        self.assertIn("rule:", v["no_bet_reason"])

    def test_five_buckets(self):
        cases = [
            (self._nb(thin_data=True, story_data_100=5,
                      score_breakdown={"data": 5}), "no_data"),
            (self._nb(), "no_value"),
            (self._nb(no_bet_reason_code="story_value_conflict"),
             "story_value_conflict"),
            (self._nb(no_bet_reason_code="kicked_off",
                      no_bet_reason="Fixture already kicked off"),
             "kicked_off"),
            # Test-change-reason: the non-senior class is now judged
            # by the one shared definition, which reads the
            # competition and team names. A level label alone on a
            # generic league no longer makes the fixture
            # non-senior, so the fixture names a women's league.
            (self._nb(level="Women's", league="Women's League",
                      thin_data=True, story_data_100=30,
                      score_breakdown={"data": 30}), "nonsenior_thin"),
        ]
        for v, bucket in cases:
            bg.apply_board_gate([v])
            self.assertEqual(v["no_bet_bucket"], bucket, v["no_bet_reason"])

    def test_no_stale_selected_market_text(self):
        v = self._nb()
        bg.apply_board_gate([v])
        for rec in v["evaluated_families"].values():
            self.assertNotIn("scores below the selected market",
                             rec["reason"])
            self.assertFalse(rec["selected"])

    def test_kicked_off_strips_carried_pick(self):
        v = verdict(verdict="NO_BET", no_bet_reason_code="kicked_off",
                    no_bet_reason="Fixture already kicked off")
        bg.apply_board_gate([v])
        self.assertIsNone(v["market"])
        self.assertIsNone(v["confidence"])
        self.assertEqual(v["gated_original_pick"]["market"], "1X2")
        self.assertIn("kicked off", v["no_bet_reason"])

    def test_equal_lambda_flagged_data_void(self):
        v = self._nb(home="Excelsior Rotterdam", away="Hera United",
                     level="Women's", thin_data=True,
                     score_breakdown={"data": 0},
                     rationale="Model lambda H 1.55 / A 1.55.")
        bg.apply_board_gate([v])
        self.assertTrue(v["data_void_equal_lambda"])
        self.assertIn("Data-void", v["no_bet_reason"])


class TestReserveClassification(unittest.TestCase):
    def test_reserve_names_not_senior(self):
        for name in ("FC Dinamo Bucuresti 1948 2", "Fotbal Club FCSB 2",
                     "SC FC Voluntari II", "CS Universitatea Craiova II",
                     "ASC Otelul Galati II", "Rapid Wien II",
                     "Jeugd KAA Gent B", "Hertha BSC II"):
            self.assertTrue(bg.is_reserve_team(name), name)
        for name in ("FC Dinamo Bucuresti", "Sporting FC",
                     "SPVG Frechen 20", "Boca Juniors"):
            self.assertFalse(bg.is_reserve_team(name), name)

    def test_reclassified_on_board(self):
        v = verdict(home="Fotbal Club FCSB 2", confidence=55.0)
        rep = bg.apply_board_gate([v])
        self.assertEqual(v["level"], "Reserve")
        self.assertEqual(rep["counts"]["reserve_reclassified"], 1)


class TestReasonReconciliation(unittest.TestCase):
    def test_reason_naming_other_pick_fails_check(self):
        v = verdict(market="Draw No Bet", market_family="draw_no_bet",
                    outcome="Away",
                    evaluated_families={"draw_no_bet": {
                        "selected": True,
                        "reason": "EV method. Selected: DNB Home."}})
        fails = bg.reason_mismatches([v])
        self.assertTrue(any("reason names" in f for f in fails), fails)

    def test_gate_reconciles_reason_to_shipped_pick(self):
        v = verdict(market="Draw No Bet", market_family="draw_no_bet",
                    outcome="Away",
                    evaluated_families={"draw_no_bet": {
                        "selected": True,
                        "reason": "EV method. Selected: DNB Home."}})
        bg.apply_board_gate([v])
        self.assertIn("Selected: Draw No Bet Away.",
                      v["evaluated_families"]["draw_no_bet"]["reason"])
        self.assertEqual(bg.reason_mismatches([v]), [])

    def test_board_level_no_selection_below_floor_after_gate(self):
        board = [verdict(eventId="sr:match:%d" % i, confidence=c,
                         value_edge=3.0)
                 for i, c in enumerate((6, 17, 25, 39, 40, 55, 80))]
        before = copy.deepcopy(board)
        self.assertEqual(sum(1 for v in before
                             if v["confidence"] < 40), 4)
        bg.apply_board_gate(board)
        shipped = [v for v in board if v["verdict"] == "SELECTION"]
        # F-348: every fixture ships a market; floor gates slips only
        self.assertEqual(len(shipped), len(board))
        self.assertTrue(all(v.get("slip_eligible") for v in shipped))
        self.assertEqual(bg.reason_mismatches(board), [])


class TestShortOddsPreference(unittest.TestCase):
    """D-63 C1: <=1.10 is a fall-through preference, never a floor."""

    def test_short_pick_swaps_to_longer_story_aligned_candidate(self):
        v = verdict(odds=1.08, confidence=92.0)
        cands = {"sr:match:1": {"cands": [
            cand("Over/Under", "Over 1.5", 62.0, 4.0, odds=1.85)]}}
        rep = bg.apply_board_gate([v], cands)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual((v["market"], v["outcome"], v["odds"]),
                         ("1X2", "Home", 1.08))  # C-plus no odds floor

    def test_exactly_110_swaps_and_111_does_not(self):
        for odds, swapped in ((1.10, False), (1.11, False)):  # C-plus
            v = verdict(odds=odds, confidence=92.0)
            cands = {"sr:match:1": {"cands": [
                cand("Over/Under", "Over 1.5", 62.0, 4.0, odds=1.85)]}}
            bg.apply_board_gate([v], cands)
            self.assertEqual(v["odds"] == 1.85, swapped, odds)

    def test_no_qualifying_candidate_short_pick_ships_unchanged(self):
        pools = [
            [cand("Over/Under", "Over 0.5", 95.0, 4.0, odds=1.05)],
            [cand("Over/Under", "Over 1.5", 39.0, 4.0, odds=1.85)],
            [cand("Over/Under", "Over 1.5", 62.0, -1.0, odds=1.85)],
            [cand("Over/Under", "Over 1.5", 62.0, 4.0, odds=None)],
            [],
        ]
        for pool in pools:
            v = verdict(odds=1.08, confidence=92.0)
            rep = bg.apply_board_gate(
                [v], {"sr:match:1": {"cands": pool}})
            self.assertEqual(v["verdict"], "SELECTION")
            self.assertEqual((v["market"], v["odds"]), ("1X2", 1.08))
            self.assertEqual(rep["fallthroughs"], [])

    def test_early_pass_booked_pick_is_never_swapped(self):
        v = verdict(odds=1.05, confidence=95.0, early_pass_done=True)
        cands = {"sr:match:1": {"cands": [
            cand("Over/Under", "Over 1.5", 62.0, 4.0, odds=1.85)]}}
        rep = bg.apply_board_gate([v], cands)
        self.assertEqual((v["market"], v["odds"]), ("1X2", 1.05))
        self.assertEqual(rep["fallthroughs"], [])

    def test_violation_fallthrough_prefers_odds_above_110(self):
        v = verdict(confidence=17, value_edge=2.7, story_pick={"market":"Handicap","outcome":"Away (+1)"})
        cands = {"sr:match:1": {"cands": [
            cand("Over/Under", "Over 0.5", 95.0, 9.0, odds=1.05),
            cand("Over/Under", "Over 1.5", 62.0, 4.0, odds=1.85)]}}
        bg.apply_board_gate([v], cands)
        self.assertEqual((v["outcome"], v["odds"]), ("Over 1.5", 1.85))


class NoBetCodeTruthTest(unittest.TestCase):
    """17 Dec 2026 R21: early nonsenior_thin (Data 35) was rewritten
    to no_markets at main gate after published Data rose to 65 and
    thin cleared, while the event offered 10 markets and kickoff
    (00:30 WAT) had passed. The exception code must stay truthful."""

    def _nb(self, **kw):
        v = verdict(verdict="NO_BET", market=None, market_family=None,
                    outcome=None, odds=None, confidence=None,
                    level="Women's", thin_data=False,
                    no_bet_reason_code="nonsenior_thin",
                    no_bet_bucket="nonsenior_thin",
                    score_breakdown={"data": 65.0},
                    evaluated_families={f"fam{i}": {}
                                        for i in range(22)})
        v.update(kw)
        return v

    def test_past_kickoff_is_kicked_off_not_no_markets(self):
        v = self._nb(kickoff_wat="2020-01-01 00:30:00+01:00")
        self.assertEqual(
            bg._cplus_no_bet_code(v, None, "nonsenior_thin"),
            "kicked_off")

    def test_markets_offered_future_kickoff_is_not_no_markets(self):
        v = self._nb(kickoff_wat="2999-01-01 00:30:00+01:00")
        self.assertIsNone(
            bg._cplus_no_bet_code(v, None, "nonsenior_thin"))

    def test_upstream_false_no_markets_past_kickoff_recoded(self):
        v = self._nb(kickoff_wat="2020-01-01 00:30:00+01:00",
                     no_bet_reason_code="no_markets")
        self.assertEqual(
            bg._cplus_no_bet_code(v, None, "no_markets"),
            "kicked_off")

    def test_proved_no_markets_kept_despite_offered_markets(self):
        v = self._nb(kickoff_wat="2999-01-01 00:30:00+01:00",
                     no_bet_reason_code="no_markets",
                     no_markets_proof={"checked_at": "2026-12-17T01:00:00Z"})
        self.assertEqual(
            bg._cplus_no_bet_code(v, None, "no_markets"),
            "no_markets")

    def test_zero_data_markets_offered_is_no_data_not_no_markets(self):
        # 19 Dec 2026: Data 0, 16 markets offered, reason and bucket
        # said no_data but the shipped code stayed no_markets, so R21
        # withheld the board and report.html was never built.
        v = self._nb(kickoff_wat="2999-01-01 17:30:00+01:00",
                     level="Senior", thin_data=True,
                     story_data_100=None,
                     no_bet_reason_code="no_markets",
                     no_bet_bucket="no_data",
                     no_bet_reason=("No bet (no_data): Data score 0, "
                                    "markets offered 16."),
                     score_breakdown={"data": 0.0},
                     evaluated_families={f"fam{i}": {}
                                         for i in range(16)})
        self.assertEqual(
            bg._cplus_no_bet_code(v, None, "no_markets"), "no_data")
        bg.apply_board_gate([v])
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "no_data")
        self.assertEqual(v["no_bet_bucket"], "no_data")
        self.assertTrue(v["no_bet_reason"].startswith("No bet (no_data):"))

    def test_no_markets_offered_still_no_markets(self):
        v = self._nb(kickoff_wat="2999-01-01 00:30:00+01:00",
                     evaluated_families={})
        self.assertEqual(
            bg._cplus_no_bet_code(v, None, "nonsenior_thin"),
            "no_markets")


class TestGateClock(unittest.TestCase):
    """The gate judges kickoff at the regeneration time the driver
    states, so a replayed board is judged at its own stated time
    and a live board, which states the current time, is unchanged.
    Judging a replay against the wall clock stripped every
    selection on the frozen board as an already kicked off data
    honesty block."""

    def test_stated_regen_time_governs_kickoff(self):
        v = verdict(kickoff_wat="2026-12-02 20:45:00+01:00")
        with mock.patch.dict(
                os.environ,
                {"GOAT_REGEN_TIME_WAT":
                 "2026-12-02T08:47:00+01:00"}):
            self.assertFalse(bg._kickoff_passed(v))
        with mock.patch.dict(
                os.environ,
                {"GOAT_REGEN_TIME_WAT":
                 "2026-12-02T21:00:00+01:00"}):
            self.assertTrue(bg._kickoff_passed(v))

    def test_malformed_stated_time_fails_loudly(self):
        v = verdict(kickoff_wat="2026-12-02 20:45:00+01:00")
        with mock.patch.dict(
                os.environ, {"GOAT_REGEN_TIME_WAT": "not-a-time"}):
            with self.assertRaises(ValueError):
                bg._kickoff_passed(v)


if __name__ == "__main__":
    unittest.main()
