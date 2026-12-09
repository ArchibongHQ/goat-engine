#!/usr/bin/env python3
"""F-226 (7 Dec 2026): the batch 4/5/6 + early builders record the two
cut families (asian_totals, cards_shots_fouls_offsides) as
evaluated-not-selected, mirroring batches 1-3 (F-228 ruling: the
checklist requires the keys when the family is offered; the merge
used to forbid them).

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
cut family is ever selected. The records carry selected=False and
combined_score 0.0 (batch 6's cards family is the exception: its
priced shots candidates give it the eligible max, as check 4
requires).
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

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
    def test_batch4_records_both_cut_keys(self):
        src = _read("analyse_batch4.py")
        self.assertEqual(
            _keys_list(src, r"FAM_KEYS = \[(.*?)\]"), EIGHTEEN)
        self.assertIn('fams["asian_totals"] = dict(selected=False,',
                      src)
        self.assertIn("No distinct Asian Totals market offered "
                      "(Over/Under covers the lines).", src)
        self.assertIn('fams["cards_shots_fouls_offsides"] = dict(selected=False,',
                      src)
        self.assertIn("evaluated, not selected.", src)
        self.assertIn("Last-5 rates (min sample 5", src)

    def test_batch5_records_both_cut_keys(self):
        src = _read("build_batch5.py")
        self.assertEqual(
            _keys_list(src, r"FAM_KEYS = \[(.*?)\]"), EIGHTEEN)
        self.assertIn('if k == "asian_totals":', src)
        self.assertIn("No distinct Asian Totals market offered "
                      "(Over/Under covers the lines). Not selected.", src)
        self.assertIn('if k == "cards_shots_fouls_offsides":', src)
        self.assertIn("evaluated, not selected.", src)
        self.assertIn("Last-5 rates (min sample 5", src)

    def test_batch6_records_both_cut_keys(self):
        src = _read("analyze_batch6.py")
        self.assertEqual(
            _keys_list(src, r"FAMS = \[(.*?)\]"), EIGHTEEN)
        # The loop writes the cards entry from the priced shots
        # candidates (fam_of maps them to the cut family); the
        # asian_totals reason is corrected after the loop because
        # fam_of maps every Over/Under line to "totals".
        self.assertIn("if 'asian_totals' in fams:", src)
        # The sentence is split across two source lines (string
        # continuation), so assert the two literal fragments.
        self.assertIn('"No distinct Asian Totals market offered '
                      '(Over/Under covers "', src)
        self.assertIn('"the lines). Not selected."', src)
        self.assertNotIn("no family entry any more", src)

    def test_early_records_both_cut_keys(self):
        src = _read("build_early_analysis.py")
        self.assertEqual(
            _keys_list(src, r"return \{k: F\[k\] for k in \((.*?)\)\}"),
            EIGHTEEN)
        self.assertEqual(
            _keys_list(src, r"want = \[(.*?)\]"), EIGHTEEN)
        self.assertIn('F["asian_totals"] = fam("asian_totals", False,',
                      src)
        self.assertIn("No distinct Asian Totals market offered "
                      "(Over/Under covers the lines). Not selected.", src)
        self.assertIn(
            'F["cards_shots_fouls_offsides"] = fam('
            '"cards_shots_fouls_offsides", False,', src)
        self.assertIn("evaluated, not selected.", src)

    def test_cut_families_never_selected_in_these_drivers(self):
        # The four drivers hard-code selected=False for both cut
        # families (a cut family is never the pick). No "selected if
        # pick family" form may appear for them here.
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py", "build_early_analysis.py"):
            src = _read(name)
            self.assertNotIn(
                'pick["family"] == "asian_totals"', src, name)
            self.assertNotIn(
                'pick["family"] == "cards_shots_fouls_offsides"',
                src, name)

    def test_golden_check_and_convert_canonical_eighteen(self):
        for name in ("tests/golden_check.py", "convert_families.py"):
            src = _read(name)
            self.assertEqual(
                _keys_list(src, r"CANONICAL = \[(.*?)\]"), EIGHTEEN,
                name)


if __name__ == "__main__":
    unittest.main()
