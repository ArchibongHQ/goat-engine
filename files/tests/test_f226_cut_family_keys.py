#!/usr/bin/env python3
"""F-226 (7 Dec 2026), Phase 1 (10 Dec 2026): the batch 4/5/6 + early
builders record the ONE cut family (cards_shots_fouls_offsides) as
evaluated-not-selected, mirroring batches 1-3 (F-228 ruling: the
checklist requires the keys when the family is offered; the merge
used to forbid them). asian_totals moved CUT -> WHITELIST in Phase 1
(10 Dec 2026), so it is now a selectable whitelist family with a
priced builder in every driver — it is no longer asserted
unselectable anywhere here.

The four drivers cannot be imported (analyse_batch4.py /
analyze_batch6.py have no __main__ guard — importing them executes
the driver), so these are source-text checks in the same style as
test_fix_dec5_engine.py. Behavioural proof is the golden check
(check 4: every recorded family score == its eligible max, 0.0 for a
cut family with no priced lines) and the checklist on the 7 Dec board
once #32 (decisions, the F-228 _best_pick fix) has merged — until
then golden check 3 reports the known F-228 problems, not a new
failure from this change.

Cut still means cut: no driver prices a cut-family candidate and no
cut family is ever selected. The record carries selected=False and
combined_score 0.0 (batch 6's cards family is the exception: its
priced shots candidates give it the eligible max, as check 4
requires).
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

# Phase 1 (10 Dec 2026): 22 keys — the 18 F-226 keys plus
# anytime_goalscorer, shots_on_target and draw_or_btts. Order matches
# D-27 (10 Dec 2026): 22 keys — clean_sheet joins the whitelist.
# batch 4/5/6 + early (batches 1-3 list the same SET in a different
# order; the golden check compares sorted keys, so that is fine).
TWENTY_TWO = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
              "totals", "team_totals", "btts", "both_halves", "halves",
              "result_and_totals", "goal_bounds", "to_qualify", "corners",
              "second_half_goals", "excluded_number_of_goals", "asian_totals",
              "anytime_goalscorer", "shots_on_target", "draw_or_btts",
              "clean_sheet",
              "cards_shots_fouls_offsides"]

# The frozen 2 Dec migration script (convert_families.py) still pins
# the 18-key register — it converts the 2 Dec files, which have 18
# keys. Do not change it.
EIGHTEEN = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
            "totals", "team_totals", "btts", "both_halves", "halves",
            "result_and_totals", "goal_bounds", "to_qualify", "corners",
            "second_half_goals", "excluded_number_of_goals", "asian_totals",
            "cards_shots_fouls_offsides"]


def _read(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


def _keys_list(src, pattern):
    m = re.search(pattern, src, re.S)
    assert m is not None, pattern
    return re.findall(r"[\"']([a-z0-9_]+)[\"']", m.group(1))


class TestF226CutFamilyKeys(unittest.TestCase):
    def test_batch4_records_cut_key_and_whitelist_asian_totals(self):
        src = _read("analyse_batch4.py")
        self.assertEqual(
            _keys_list(src, r"FAM_KEYS = \[(.*?)\]"), TWENTY_TWO)
        # Phase 1: asian_totals is selectable now (the entry reflects
        # the pick); the D6 reason survives for the not-offered case.
        self.assertIn('fams["asian_totals"] = dict(selected=(pick and pick["family"] == "asian_totals"),',
                      src)
        self.assertIn("No distinct Asian Totals market offered "
                      "(Over/Under covers the lines).", src)
        self.assertIn('fams["cards_shots_fouls_offsides"] = dict(selected=False,',
                      src)
        self.assertIn("evaluated, not selected.", src)
        self.assertIn("Last-5 rates (min sample 5", src)

    def test_batch5_records_cut_key_and_whitelist_asian_totals(self):
        src = _read("build_batch5.py")
        self.assertEqual(
            _keys_list(src, r"FAM_KEYS = \[(.*?)\]"), TWENTY_TWO)
        # Phase 1: the asian_totals special case is gone — the generic
        # path handles it now it is whitelist (FAM_MARKETS carries it).
        self.assertNotIn('if k == "asian_totals":', src)
        self.assertIn('"asian_totals": ["Asian Total"]', src)
        self.assertIn('if k == "cards_shots_fouls_offsides":', src)
        self.assertIn("evaluated, not selected.", src)
        self.assertIn("Last-5 rates (min sample 5", src)

    def test_batch6_records_cut_key_and_whitelist_asian_totals(self):
        src = _read("analyze_batch6.py")
        self.assertEqual(
            _keys_list(src, r"FAMS = \[(.*?)\]"), TWENTY_TWO)
        # The loop writes the cards entry from the priced shots
        # candidates (fam_of maps them to the cut family); the
        # asian_totals D6 reason is corrected after the loop, but only
        # when no Asian Total market was offered (Phase 1: the market
        # is priced under its own family when offered).
        self.assertIn("if 'asian_totals' in fams and 'asian_totals' not in offered:", src)
        # The sentence is split across two source lines (string
        # continuation), so assert the two literal fragments.
        self.assertIn('"No distinct Asian Totals market offered '
                      '(Over/Under covers "', src)
        self.assertIn('"the lines). Not selected."', src)
        self.assertNotIn("no family entry any more", src)

    def test_early_records_cut_key_and_whitelist_asian_totals(self):
        src = _read("build_early_analysis.py")
        self.assertEqual(
            _keys_list(src, r"return \{k: F\[k\] for k in \((.*?)\)\}"),
            TWENTY_TWO)
        self.assertEqual(
            _keys_list(src, r"want = \[(.*?)\]"), TWENTY_TWO)
        self.assertIn('F["asian_totals"] = fam("asian_totals", False,',
                      src)
        self.assertIn("No distinct Asian Totals market offered "
                      "(Over/Under covers the lines). Not selected.", src)
        self.assertIn(
            'F["cards_shots_fouls_offsides"] = fam('
            '"cards_shots_fouls_offsides", False,', src)
        self.assertIn("evaluated, not selected.", src)

    def test_cut_family_never_selected_in_these_drivers(self):
        # The four drivers hard-code selected=False for the ONE cut
        # family (a cut family is never the pick). No "selected if
        # pick family" form may appear for it here. (Phase 1:
        # asian_totals IS selectable now, so it is not asserted here.)
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py", "build_early_analysis.py"):
            src = _read(name)
            self.assertNotIn(
                'pick["family"] == "cards_shots_fouls_offsides"',
                src, name)
            self.assertNotIn(
                "pick['family'] == 'cards_shots_fouls_offsides'",
                src, name)

    def test_golden_check_canonical_twenty_two(self):
        src = _read("tests/golden_check.py")
        self.assertEqual(
            _keys_list(src, r"CANONICAL = \[(.*?)\]"), TWENTY_TWO,
            "tests/golden_check.py")

    def test_convert_canonical_stays_eighteen(self):
        # convert_families.py is the frozen 2 Dec migration script: it
        # converts the 2 Dec files, which have 18 keys. Do not change
        # it to 21 — the 2 Dec files are frozen history.
        src = _read("convert_families.py")
        self.assertEqual(
            _keys_list(src, r"CANONICAL = \[(.*?)\]"), EIGHTEEN,
            "convert_families.py")


if __name__ == "__main__":
    unittest.main()
