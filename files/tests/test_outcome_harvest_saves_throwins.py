"""Tests for the saves and throw-ins outcome harvest, lane 4454 slice 1.

Each test name carries one bound from lane 4446 slice 1, so a failure
names the exact promise that broke.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from outcome_harvest_saves_throwins import (  # noqa: E402
    harvest_match_rows,
    harvest_player_saves,
)


def _row(match_id, side, **kw):
    row = {"match_id": match_id, "team_side": side, "excluded_families": [],
           "league": "L1", "day": "2026-12-28",
           "saves_for": 3, "saves_against": 2,
           "throw_ins_for": 20, "throw_ins_against": 18}
    row.update(kw)
    return row


class MatchHarvestTest(unittest.TestCase):
    def test_duplicate_match_rows_form_one_total(self):
        rows = [_row(1, "home"), _row(1, "away", saves_for=2, saves_against=3,
                                      throw_ins_for=18, throw_ins_against=20),
                _row(1, "home")]
        out = harvest_match_rows(rows)
        self.assertEqual(len(out["matches"]), 1)
        match = out["matches"][0]
        self.assertEqual(match["throw_ins"]["total"], 38)
        self.assertEqual(match["throw_ins"]["home"], 20)
        self.assertEqual(match["throw_ins"]["away"], 18)
        self.assertEqual(match["saves"]["total"], 5)
        self.assertEqual(out["coverage"]["duplicate_rows"], 1)

    def test_missing_count_stays_missing_and_never_zero(self):
        rows = [_row(1, "home", saves_for=None, throw_ins_for=None)]
        out = harvest_match_rows(rows)
        match = out["matches"][0]
        self.assertIsNone(match["saves"]["home"])
        self.assertIsNone(match["saves"]["total"])
        self.assertIsNone(match["throw_ins"]["home"])
        self.assertIsNone(match["throw_ins"]["total"])
        self.assertEqual(out["coverage"]["missing"]["saves"]["home"], 1)

    def test_suspect_family_excluded_by_name(self):
        rows = [_row(1, "home", excluded_families=["saves"])]
        out = harvest_match_rows(rows)
        match = out["matches"][0]
        self.assertIsNone(match["saves"]["home"])
        self.assertEqual(match["excluded"], {"saves": "suspect_excluded"})
        self.assertEqual(out["coverage"]["suspect_excluded"]["saves"], 1)
        self.assertEqual(match["throw_ins"]["home"], 20)

    def test_simulated_fixture_excluded_and_counted(self):
        rows = [_row(1, "home"), _row(2, "home", simulated=True)]
        out = harvest_match_rows(rows)
        self.assertEqual([m["match_id"] for m in out["matches"]], [1])
        self.assertEqual(out["coverage"]["simulated_excluded"], 1)
        self.assertEqual(out["coverage"]["simulated_kept"], 0)

    def test_coverage_counts_per_family_scope_league_and_day(self):
        rows = [_row(1, "home"), _row(2, "home", league="L2", day="2026-12-27")]
        out = harvest_match_rows(rows)
        cov = out["coverage"]
        self.assertEqual(cov["throw_ins"]["total"]["present"], 2)
        self.assertEqual(cov["saves"]["home"]["present"], 2)
        self.assertEqual(cov["by_league"]["L1"]["matches"], 1)
        self.assertEqual(cov["by_league"]["L2"]["matches"], 1)
        self.assertEqual(cov["by_day"]["2026-12-27"]["matches"], 1)

    def test_saves_identity_mismatch_rate_printed_and_stops_past_bound(self):
        ok = _row(1, "home", goals_conceded_for=1, shots_on_target_against=4)
        bad = _row(2, "home", goals_conceded_for=0, shots_on_target_against=9)
        out = harvest_match_rows([ok, bad], saves_identity_bound_rate=0.4)
        ident = out["identity"]["saves"]
        self.assertEqual(ident["checked"], 2)
        self.assertEqual(ident["mismatched"], 1)
        self.assertEqual(ident["mismatch_rate"], 0.5)
        self.assertTrue(ident["measurement_stopped"])
        self.assertEqual(ident["stop_reason"], "saves_identity_mismatch_past_bound")

    def test_throw_ins_identity_disagreement_count_printed(self):
        agree = _row(1, "home", throw_ins_total_feed=38)
        disagree = _row(2, "home", throw_ins_total_feed=40)
        out = harvest_match_rows([agree, disagree])
        ident = out["identity"]["throw_ins"]
        self.assertEqual(ident["checked"], 2)
        self.assertEqual(ident["disagreed"], 1)

    def test_input_rows_never_mutated(self):
        rows = [_row(1, "home", excluded_families=["saves"])]
        before = copy.deepcopy(rows)
        harvest_match_rows(rows)
        self.assertEqual(rows, before)


class PlayerSavesTest(unittest.TestCase):
    def _prow(self, **kw):
        row = {"match_id": 1, "player": "Keeper A", "team_side": "home",
               "saves": 4, "minutes": 90, "starting": True,
               "league": "L1", "day": "2026-12-28"}
        row.update(kw)
        return row

    def test_player_saves_without_minutes_or_starting_flag_excluded_by_name(self):
        rows = [self._prow(), self._prow(player="Keeper B", minutes=None),
                self._prow(player="Keeper C", starting=None)]
        out = harvest_player_saves(rows)
        self.assertEqual(len(out["primary"]), 1)
        self.assertEqual(out["coverage"]["excluded"]["minutes_missing"], 1)
        self.assertEqual(out["coverage"]["excluded"]["starting_flag_missing"], 1)

    def test_keeper_replaced_mid_match_excluded_from_primary_with_count(self):
        rows = [self._prow(), self._prow(player="Keeper B", minutes=60,
                                         replaced=True)]
        out = harvest_player_saves(rows)
        self.assertEqual([r["player"] for r in out["primary"]], ["Keeper A"])
        self.assertEqual(out["coverage"]["excluded"]["keeper_replaced"], 1)

    def test_non_starter_and_missing_saves_named_never_zero(self):
        rows = [self._prow(starting=False), self._prow(player="Keeper B",
                                                       saves=None)]
        out = harvest_player_saves(rows)
        self.assertEqual(out["primary"], [])
        self.assertEqual(out["coverage"]["excluded"]["not_starting"], 1)
        self.assertEqual(out["coverage"]["excluded"]["saves_missing"], 1)


if __name__ == "__main__":
    unittest.main()
