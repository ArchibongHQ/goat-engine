#!/usr/bin/env python3
"""14 Dec 2026 board-fix regressions (validator FAIL at 12:15 WAT).

1. Kampala DC 12: stale DNB p_push priced a Double Chance leg
   (EV +4.4 vs validator -4.9) and overlapping-outcome de-vig
   corrupted implied_prob (35.79% at odds 1.28).
2. FC Volendam: shipped market gone at odds refresh stranded the
   fixture as NO_BET odds_check_gate, not a C-plus exception.
3. Corners flag OFF yet 29 corners legs shipped in slips.

Offline, synthetic verdicts only.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import board_gate
import coherence_gate
import refresh_selection_odds as refresh_mod
import slip_builder


def _dc_verdict():
    return {
        "eventId": "sr:match:73961820",
        "home": "Kampala Capital City Authority FC",
        "away": "Entebbe UPPC FC", "league": "Premier League",
        "level": "Senior", "kickoff_wat": "2026-12-14 14:00:00+01:00",
        "verdict": "SELECTION", "market": "Double Chance",
        "market_family": "double_chance", "market_id": "10",
        "specifier": "", "outcome": "Home or Away", "odds": 1.28,
        "raw_prob": 74.3, "implied_prob": 35.79,
        "p_win": 0.6145, "p_draw": 0.257, "p_push": 0.257,
        "confidence": 60.8, "value_edge": 37.9, "raw_edge": 38.5,
        "combined_score": 40.93,
        "score_breakdown": {"edge": 31.5, "confidence": 72.9,
                            "data": 65.0, "lowvar": 85.0, "news": 40.0,
                            "total": 40.93},
        "evaluated_families": {"double_chance": {"best_line": {
            "market": "Double Chance", "outcome": "Home or Away",
            "market_id": "10", "specifier": "", "odds": 1.27,
            "raw_prob": 74.3, "implied_prob": 72.3,
            "confidence": 72.9, "value_edge": -7.4,
            "raw_edge": -5.6, "combined_score": 37.41}}},
    }


def _gone_verdict():
    return {
        "eventId": "sr:match:77507964",
        "home": "FC Volendam", "away": "FC Eindhoven",
        "league": "Eerste Divisie", "level": "Senior",
        "kickoff_wat": "2026-12-14 20:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "market_family": "totals", "market_id": "18",
        "specifier": "total=0.5", "outcome": "Over 0.5", "odds": 1.01,
        "raw_prob": 97.4, "implied_prob": 93.3, "confidence": 99.0,
        "value_edge": 5.7, "raw_edge": 4.2, "combined_score": 56.53,
        "p_win": 0.506, "p_draw": 0.218, "p_push": 0.0,
        "bookAs": {"market_id": "18", "market_name": "Over/Under",
                   "specifier": "total=0.5",
                   "selection_desc": "Over 0.5"},
        "score_breakdown": {"edge": 64.3, "confidence": 99.0,
                            "data": 65.0, "lowvar": 99.6, "news": 40.0,
                            "total": 56.52},
        "story_pick": {"market": "Excluded Goals", "outcome": "1",
                       "family": "excluded_number_of_goals"},
        "story_fallthrough": [{
            "story": "DOUBLE_CHANCE", "market": "Double Chance",
            "outcome": "Home or Away", "matched": True, "edge": 0.8}],
        "evaluated_families": {
            "totals": {"best_line": {
                "market": "Over/Under", "outcome": "Over 0.5",
                "market_id": "18", "specifier": "total=0.5",
                "odds": 1.01, "raw_prob": 97.4, "implied_prob": 93.3,
                "confidence": 99, "value_edge": 5.7, "raw_edge": 4.2,
                "combined_score": 56.53}},
            "double_chance": {"best_line": {
                "market": "Double Chance", "outcome": "Home or Away",
                "market_id": "10", "specifier": "", "odds": 1.23,
                "raw_prob": 78.2, "implied_prob": 76.0,
                "confidence": 54, "value_edge": 0.8, "raw_edge": -3.8,
                "combined_score": 42.72}},
            "corners": {"best_line": {
                "market": "Corners - Over/Under", "outcome": "Over 6.5",
                "market_id": "166", "specifier": "total=6.5",
                "odds": 1.90, "raw_prob": 60.0, "implied_prob": 50.0,
                "confidence": 60, "value_edge": 10.0, "raw_edge": 10.0,
                "combined_score": 60.0}},
            "team_totals": {"best_line": {
                "market": "Home O/U", "outcome": "Under 4.5",
                "market_id": "19", "specifier": "total=4.5",
                "odds": 1.05, "raw_prob": 97.0, "implied_prob": 90.0,
                "confidence": 97, "value_edge": 7.0, "raw_edge": 7.0,
                "combined_score": 59.5}},
        },
    }


class DcEvBasisTest(unittest.TestCase):
    def test_dc_has_no_push_and_implied_repairs(self):
        v = _dc_verdict()
        coherence_gate.normalise(v)
        self.assertEqual(v["p_push"], 0.0)
        self.assertEqual(v["ev_value"], -4.9)
        self.assertAlmostEqual(v["implied_prob"], 71.74, places=2)
        self.assertIn("implied_prob_repaired", v)
        self.assertLess(abs(v["value_edge"]), 10)

    def test_overlapping_devig_returns_none(self):
        payload = {"bizCode": 10000, "data": {"markets": [{
            "id": "10", "specifier": "", "outcomes": [
                {"desc": "Home or Draw", "odds": 1.18},
                {"desc": "Home or Away", "odds": 1.28},
                {"desc": "Draw or Away", "odds": 1.84}]}]}}
        book_as = {"market_id": "10", "specifier": "",
                   "selection_desc": "Home or Away"}
        self.assertIsNone(
            refresh_mod.find_market_implied(payload, book_as))
        self.assertEqual(
            refresh_mod.find_price(payload, book_as), 1.28)

    def test_partition_devig_still_works(self):
        payload = {"bizCode": 10000, "data": {"markets": [{
            "id": "18", "specifier": "total=2.5", "outcomes": [
                {"desc": "Over 2.5", "odds": 2.0},
                {"desc": "Under 2.5", "odds": 1.8}]}]}}
        book_as = {"market_id": "18", "specifier": "total=2.5",
                   "selection_desc": "Over 2.5"}
        self.assertAlmostEqual(
            refresh_mod.find_market_implied(payload, book_as),
            47.37, places=2)


class GoneMarketReplacementTest(unittest.TestCase):
    def setUp(self):
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT made
        # corners default ON; flag-OFF behaviour is pinned with
        # the explicit kill switch, not by unsetting the env.
        self._old = os.environ.get("GOAT_BATCHC_CORNERS_NB")
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        else:
            os.environ["GOAT_BATCHC_CORNERS_NB"] = self._old

    def test_refresh_gone_assigns_replacement_never_under(self):
        v = _gone_verdict()
        payload = {"bizCode": 10000, "data": {"markets": [
            {"id": "10", "name": "Double Chance", "specifier": "", "outcomes": [
                {"desc": "Home or Draw", "odds": 1.30},
                {"desc": "Home or Away", "odds": 1.21},
                {"desc": "Draw or Away", "odds": 1.90}]},
            {"id": "166", "name": "Corners Over/Under", "specifier": "total=6.5", "outcomes": [
                {"desc": "Over 6.5", "odds": 1.90},
                {"desc": "Under 6.5", "odds": 1.90}]},
        ]}}
        stats = refresh_mod.refresh(
            [v], lambda eid: payload,
            now_fn=lambda: "2026-12-14T11:15:00Z")
        self.assertEqual(stats["gone"], 1)
        self.assertEqual(stats["rescued"], 1)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual(v["market"], "Double Chance")
        self.assertEqual(v["outcome"], "Home or Away")
        self.assertEqual(v["odds"], 1.21)
        self.assertNotIn("corner", v["market"].lower())
        self.assertFalse(v["outcome"].lower().startswith("under"))
        # R19 (15 Dec): a gone non-Under market is a replacement,
        # not an Under pivot. No pivot_record may be stamped, or
        # the validator fails a truthful board.
        self.assertFalse(v["pivoted"])
        self.assertNotIn("pivot_record", v)
        self.assertEqual(v["replacement_record"]["original_market"],
                         "Over/Under Over 0.5")
        self.assertIsNone(v["no_bet_reason_code"])
        # R25-verifiable structured basis carried from the fixture.
        self.assertEqual(v["p_win"], 0.506)
        self.assertEqual(v["p_draw"], 0.218)

    def test_regate_rescues_legacy_odds_check_gate_no_bet(self):
        v = _gone_verdict()
        # Test-change-reason: the gate now stamps kicked_off when
        # kickoff has passed (17 Dec 2026), and this scenario is a
        # pre-kickoff rescue. Pin kickoff ahead of the run date so
        # the calendar cannot turn it into a kicked-off fixture;
        # assertions unchanged.
        from datetime import datetime, timedelta, timezone
        v["kickoff_wat"] = (datetime.now(timezone.utc)
                            + timedelta(days=1)).isoformat()
        refresh_mod.mark_gone(v)
        self.assertEqual(v["no_bet_reason_code"], "no_markets")
        v["no_bet_reason_code"] = "odds_check_gate"  # legacy record
        report = board_gate.apply_board_gate(
            [v], {}, {}, defer_odds_refresh=False)
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertEqual(v["market"], "Double Chance")
        self.assertIsNone(v["no_bet_reason_code"])
        self.assertEqual(
            report["counts"].get("replacement_assignments"), 1)

    def test_mark_gone_never_creates_odds_check_gate(self):
        v = _gone_verdict()
        v["evaluated_families"] = {}
        refresh_mod.mark_gone(v)
        self.assertEqual(v["verdict"], "NO_BET")
        self.assertEqual(v["no_bet_reason_code"], "no_markets")


class CornersFlagOffSlipsTest(unittest.TestCase):
    def setUp(self):
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT made
        # corners default ON; flag-OFF behaviour is pinned with
        # the explicit kill switch, not by unsetting the env.
        self._old = os.environ.get("GOAT_BATCHC_CORNERS_NB")
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "0"
        self.cfg = slip_builder.load_config()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
        else:
            os.environ["GOAT_BATCHC_CORNERS_NB"] = self._old

    def _verdict(self, i, market, outcome, family, odds=1.50):
        return {
            "eventId": "sr:match:%d" % (9000 + i),
            "home": "Home %d" % i, "away": "Away %d" % i,
            "league": "Test League", "level": "Senior",
            "kickoff_wat": "2026-12-14 20:00:00+01:00",
            "verdict": "SELECTION", "market": market,
            "market_family": family, "market_id": "18",
            "specifier": "total=1.5", "outcome": outcome,
            "odds": odds, "raw_prob": 70.0, "implied_prob": 63.0,
            "confidence": 70.0, "value_edge": 7.0, "raw_edge": 7.0,
            "combined_score": 60.0 + i,
            "score_breakdown": {"edge": 50.0, "confidence": 70.0,
                                "data": 65.0, "lowvar": 90.0,
                                "news": 50.0, "total": 60.0 + i},
            "thin_data": False, "early_pass_done": False,
            "bookAs": {"market_id": "18", "market_name": market,
                       "specifier": "total=1.5",
                       "selection_desc": outcome},
            "evaluated_families": {"corners": {"best_line": {
                "market": "Corners - Over/Under",
                "outcome": "Over 6.5", "market_id": "166",
                "specifier": "total=6.5", "odds": 1.90,
                "raw_prob": 60.0, "implied_prob": 50.0,
                "confidence": 60, "value_edge": 10.0,
                "raw_edge": 10.0, "combined_score": 60.0}}},
        }

    def test_flag_off_zero_corners_legs(self):
        verdicts = [self._verdict(i, "Over/Under", "Over 1.5",
                                  "totals") for i in range(15)]
        verdicts += [self._verdict(100 + i, "Corners - Over/Under",
                                   "Over 6.5", "corners", odds=1.90)
                     for i in range(5)]
        built = slip_builder.build_slips(verdicts, cfg=self.cfg)
        corners = [leg for info in built.values()
                   for leg in info["legs"]
                   if slip_builder.is_corners_leg(leg)]
        self.assertEqual(corners, [])
        self.assertEqual(built["corners_10"]["legs"], [])
        self.assertIn("corners flag OFF",
                      built["corners_10"]["empty_reason"])

    def test_flag_off_eligibility_and_flag_on_release(self):
        v = self._verdict(1, "Corners - Over/Under", "Over 6.5",
                          "corners", odds=1.90)
        self.assertEqual(slip_builder.eligibility(v, self.cfg),
                         (False, "corners_flag_off"))
        # Test-change-reason: Peter 16 Dec 2026 09:23 WAT: flag ON
        # alone releases corners (booked); no proof record needed.
        # Unset env is default ON too.
        os.environ["GOAT_BATCHC_CORNERS_NB"] = "1"
        try:
            self.assertTrue(
                slip_builder.eligibility(v, self.cfg)[0])
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
            self.assertTrue(
                slip_builder.eligibility(v, self.cfg)[0])
        finally:
            os.environ.pop("GOAT_BATCHC_CORNERS_NB", None)
            os.environ.pop("GOAT_CORNERS_PROOF_FILE", None)


if __name__ == "__main__":
    unittest.main()
