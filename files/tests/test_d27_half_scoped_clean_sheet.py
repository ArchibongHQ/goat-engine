#!/usr/bin/env python3
"""D-27 (10 Dec 2026): half-scoped markets + Clean Sheet / Win to Nil.

Peter decided "Adopt in order": Excluded Goals (already live, no code
needed), then half-scoped markets (1H/2H 1X2, 1H Double Chance, half
team totals), then Clean Sheet / Win to Nil as one new family — each
landing with its grading rule (D-12: a family without a grading rule
fails scoring loudly with exit 2).

What this proves:
  1. every new shape has a grading key and grades (win/loss on a
     known scoreline), missing half-time scores grade not_gradeable
     (never a loud failure), and an unknown clean-sheet shape has no
     key — so grade_goat_pick raises NoGradingRuleError (D-12).
  2. the register, family maps and per-driver key lists all carry
     clean_sheet (21 whitelist families — Phase 1 merged,
     so the 17th family is in).
  3. the batch 4 driver prices zero D-27 candidates with the rollout
     flag off and prices them with the flag on (subprocess, hermetic
     stub run dir — the driver cannot be imported).

Run: python3 -m unittest tests.test_d27_half_scoped_clean_sheet (from files/)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import grading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ci_skip import has_path, materialize_archived_run  # noqa: E402
from hard_gate_fixture import write_ready_gate  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
RUN2 = "/home/hatch/workspace/daily-runs/2026-12-02"
STUB_FIXTURE = "sr:match:76314460"  # Kaiserslautern v Freiburg, 2 Dec

# Batches 1-3 share one FAM_KEYS order (no second_half_goals);
# batches 4-6 share the other. clean_sheet sits immediately before
# the cut family in both, the same convention Phase 1 used.
FAM_KEYS_123 = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
                "handicap_3way", "totals", "asian_totals", "team_totals",
                "btts", "both_halves", "halves", "result_and_totals",
                "goal_bounds", "excluded_number_of_goals", "to_qualify",
                "corners", "second_half_goals", "anytime_goalscorer",
                "shots_on_target", "draw_or_btts", "clean_sheet",
                "cards_shots_fouls_offsides"]
FAM_KEYS_456 = ["1x2", "double_chance", "draw_no_bet", "asian_handicap",
                "handicap_3way", "totals", "team_totals", "btts",
                "both_halves", "halves", "result_and_totals", "goal_bounds",
                "to_qualify", "corners", "second_half_goals",
                "excluded_number_of_goals", "asian_totals",
                "anytime_goalscorer", "shots_on_target", "draw_or_btts",
                "clean_sheet", "cards_shots_fouls_offsides"]

CLEAN_SHEET_MARKETS = [
    "Home Team Clean Sheet", "Away Team Clean Sheet",
    "Home Team Win To Nil", "Away Team Win To Nil",
    "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
    "Away Or Any Clean Sheet", "1st Half - Home Clean Sheet",
    "1st Half - Away Clean Sheet", "2nd Half - Home Clean Sheet",
    "2nd Half - Away Clean Sheet", "HT Home to Win to Nil Yes/No",
    "HT Away to Win to Nil Yes/No",
    "2nd Half Home to Win to Nil Y/N",
    "2nd Half Away to Win to Nil Y/N",
]


def _read(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


def _keys_list(src, pattern):
    m = re.search(pattern, src, re.S)
    assert m is not None, pattern
    return re.findall(r"[\"']([a-z0-9_]+)[\"']", m.group(1))


def _pick(fam, market, outcome, spec="", odds=2.0):
    return {"market_family": fam, "market": market, "outcome": outcome,
            "specifier": spec, "odds": odds, "eventId": "sr:match:1"}


class TestD27GradingKeys(unittest.TestCase):
    def test_half_and_clean_sheet_keys(self):
        cases = [
            (_pick("halves", "1st Half - 1X2", "Home"), "halves:1x2:fh"),
            (_pick("halves", "2nd Half - 1X2", "Draw"), "halves:1x2:sh"),
            (_pick("halves", "1st Half - Double Chance", "Home or Draw"),
             "halves:dc:fh"),
            (_pick("team_totals", "1st Half - Home O/U", "Over 0.5",
                   "total=0.5"), "team_totals:fh"),
            (_pick("team_totals", "2nd Half - Away Team Total", "Over 1.5",
                   "total=1.5"), "team_totals:sh"),
            (_pick("team_totals", "Home O/U", "Over 0.5", "total=0.5"),
             "team_totals"),
            (_pick("clean_sheet", "Home Team Clean Sheet", "Yes"),
             "clean_sheet:team"),
            (_pick("clean_sheet", "Away Team Win To Nil", "Yes"),
             "clean_sheet:win_to_nil"),
            (_pick("clean_sheet", "HT Home to Win to Nil Yes/No", "Yes"),
             "clean_sheet:win_to_nil:fh"),
            (_pick("clean_sheet", "2nd Half Away to Win to Nil Y/N", "Yes"),
             "clean_sheet:win_to_nil:sh"),
            (_pick("clean_sheet", "1st Half - Home Clean Sheet", "Yes"),
             "clean_sheet:team:fh"),
            (_pick("clean_sheet", "2nd Half - Away Clean Sheet", "Yes"),
             "clean_sheet:team:sh"),
            (_pick("clean_sheet", "Home Or Any Clean Sheet", "Yes"),
             "clean_sheet:or_any"),
            (_pick("clean_sheet", "Draw Or Any Clean Sheet", "Yes"),
             "clean_sheet:or_any"),
        ]
        for pick, want in cases:
            self.assertEqual(grading.market_grade_key(pick), want, pick)

    def test_unknown_clean_sheet_shape_has_no_key(self):
        # D-12: no key -> the grader fails loudly downstream, never a
        # silent ungradeable. "Home Shutout" is a clean-sheet market in
        # a spelling the arm does not know, so it has no key.
        self.assertIsNone(grading.market_grade_key(
            _pick("clean_sheet", "Home Shutout", "Yes")))


class TestD27Grades(unittest.TestCase):
    # FT 2-0, HT 1-0.
    ROW = {"home_score": 2, "away_score": 0, "ht_home": 1, "ht_away": 0,
           "counts": {}}

    def test_half_and_clean_sheet_grades(self):
        cases = [
            (_pick("halves", "1st Half - 1X2", "Home"), "W"),
            (_pick("halves", "1st Half - 1X2", "Away"), "L"),
            (_pick("halves", "2nd Half - 1X2", "Home"), "W"),
            (_pick("halves", "2nd Half - 1X2", "Draw"), "L"),
            (_pick("halves", "1st Half - Double Chance", "Home or Draw"), "W"),
            (_pick("team_totals", "1st Half - Home O/U", "Over 0.5",
                   "total=0.5"), "W"),
            (_pick("team_totals", "1st Half - Away O/U", "Over 0.5",
                   "total=0.5"), "L"),
            (_pick("team_totals", "2nd Half - Home Team Total", "Over 0.5",
                   "total=0.5"), "W"),
            (_pick("clean_sheet", "Home Team Clean Sheet", "Yes"), "W"),
            (_pick("clean_sheet", "Away Team Clean Sheet", "Yes"), "L"),
            (_pick("clean_sheet", "Home Team Win To Nil", "Yes"), "W"),
            (_pick("clean_sheet", "Away Team Win To Nil", "Yes"), "L"),
            (_pick("clean_sheet", "HT Home to Win to Nil Yes/No", "Yes"), "W"),
            (_pick("clean_sheet", "1st Half - Home Clean Sheet", "Yes"), "W"),
            (_pick("clean_sheet", "2nd Half - Away Clean Sheet", "Yes"), "L"),
            (_pick("clean_sheet", "Home Or Any Clean Sheet", "Yes"), "W"),
            (_pick("clean_sheet", "Draw Or Any Clean Sheet", "Yes"), "W"),
            (_pick("clean_sheet", "Away Or Any Clean Sheet", "Yes"), "W"),
        ]
        for pick, want in cases:
            g = grading.grade_goat_pick(pick, self.ROW)
            self.assertEqual(g["outcome"], want, pick)

    def test_missing_half_time_score_is_not_gradeable(self):
        row = {"home_score": 2, "away_score": 0, "counts": {}}
        for pick in (
                _pick("halves", "1st Half - 1X2", "Home"),
                _pick("team_totals", "1st Half - Home O/U", "Over 0.5",
                      "total=0.5"),
                _pick("clean_sheet", "HT Home to Win to Nil Yes/No", "Yes")):
            g = grading.grade_goat_pick(pick, row)
            self.assertEqual(g["outcome"], "not_gradeable", pick)

    def test_unknown_clean_sheet_shape_fails_loudly(self):
        with self.assertRaises(grading.NoGradingRuleError):
            grading.grade_goat_pick(
                _pick("clean_sheet", "Home Shutout", "Yes"), self.ROW)


class TestD27RegisterAndMaps(unittest.TestCase):
    def test_whitelist_register_has_clean_sheet(self):
        src = _read("goat_merge.py")
        m = re.search(r"WHITELIST_FAMILIES = frozenset\(\{(.*?)\}\)", src, re.S)
        self.assertIsNotNone(m)
        fams = re.findall(r"\"([a-z0-9_]+)\"", m.group(1))
        self.assertIn("clean_sheet", fams)
        # 21 whitelist families: 16 F-226 keys + Phase 1's four
        # (anytime_goalscorer, shots_on_target, draw_or_btts,
        # asian_totals — PR #95 merged 10 Dec 2026, 02e6f47) +
        # clean_sheet (D-27). Cut is only
        # cards_shots_fouls_offsides now.
        self.assertEqual(len(fams), 21)

    def test_merge_infer_family_files_clean_sheet_and_half_totals(self):
        src = _read("goat_merge.py")
        m = re.search(r"def _infer_family\(.*?\n(?=def )", src, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        # Clean-sheet arm sits before the half arm (normalized names).
        self.assertIn('if "clean sheet" in m or "win to nil" in m:', body)
        self.assertIn('return "clean_sheet"', body)
        # 1H DC files under halves (was double_chance before D-27).
        self.assertIn('if ("1st half" in m or "2nd half" in m) '
                      'and "double chance" in m:', body)
        # Half team totals file under team_totals (2H Home used to fall
        # through to second_half_goals).
        self.assertIn('"away team total" in m', body)
        self.assertIn('return "team_totals"', body)

    def test_driver_key_lists_carry_clean_sheet(self):
        for b in (1, 2, 3):
            src = _read("analyse_batch%d.py" % b)
            self.assertEqual(
                _keys_list(src, r"FAM_KEYS = \[(.*?)\]"), FAM_KEYS_123,
                "batch%d" % b)
        for name, want in (("analyse_batch4.py", FAM_KEYS_456),
                           ("build_batch5.py", FAM_KEYS_456)):
            src = _read(name)
            self.assertEqual(
                _keys_list(src, r"FAM_KEYS = \[(.*?)\]"), want, name)
        src = _read("analyze_batch6.py")
        self.assertEqual(
            _keys_list(src, r"FAMS = \[(.*?)\]"), FAM_KEYS_456, "batch6")

    def test_batch5_family_markets_carry_new_markets(self):
        src = _read("build_batch5.py")
        for name in ("1st Half - 1X2", "2nd Half - 1X2",
                     "1st Half - Double Chance", "1st Half - Home O/U",
                     "1st Half - Away O/U", "2nd Half - Home Team Total",
                     "2nd Half - Away Team Total"):
            self.assertIn('"%s"' % name, src)
        for name in CLEAN_SHEET_MARKETS:
            self.assertIn('"%s"' % name, src)

    def test_batch6_fam_of_files_new_markets(self):
        src = _read("analyze_batch6.py")
        self.assertIn("if 'Clean Sheet' in n or 'Win to Nil' in n "
                      "or 'Win To Nil' in n: return 'clean_sheet'", src)
        self.assertIn("'1st Half - Home O/U', '1st Half - Away O/U',",
                      src)
        self.assertIn("'2nd Half - Home Team Total', "
                      "'2nd Half - Away Team Total'): return 'team_totals'",
                      src)

    def test_early_label_maps_carry_new_labels(self):
        # Labels live in early_label_map.py (single home, imported
        # by build_early_analysis); the driver keeps the parsers.
        src = _read("early_label_map.py") + _read(
            "build_early_analysis.py")
        for label in ("1H Home Team Total Over 0.5",
                      "2H Away Team Total Over 1.5",
                      "1H 1X2 Home", "2H 1X2 Draw", "1H DC 1X",
                      "Clean Sheet Home", "Win To Nil Away",
                      "Or Any Clean Sheet Draw",
                      "1H Clean Sheet Home", "2H Win To Nil Away"):
            self.assertIn('"%s"' % label, src)
        self.assertIn('if s.startswith(("Clean Sheet ", "Win To Nil ", '
                      '"Or Any Clean Sheet ",', src)
        self.assertIn('if s.startswith(("1H Home Team Total ", '
                      '"1H Away Team Total ",', src)
        self.assertIn('F["clean_sheet"] = fam("clean_sheet", False,', src)

    def test_story_map_carry_new_labels(self):
        # Selector extraction stage five moved the market mapping into
        # selector_market_mapping.py beside story_selector.py, so the
        # labels are pinned across both files.
        src = _read("story_selector.py") + _read(
            "selector_market_mapping.py")
        for key in ("Clean Sheet", "Win To Nil", "1st Half - Double Chance",
                    "1st Half - 1X2", "2nd Half - 1X2",
                    "1st Half - Home O/U", "2nd Half - Home Team Total"):
            self.assertIn('"%s"' % key, src)

    def test_packet_extractor_keeps_clean_sheet_markets(self):
        src = _read("extract_batch6.py")
        for name in CLEAN_SHEET_MARKETS:
            self.assertIn('"%s"' % name, src)

    def test_canonical_sets_carry_clean_sheet(self):
        # NOTE: convert_families.py is deliberately NOT here — it is
        # the frozen 2 Dec migration script and stays at 18 keys
        # (Phase 1 ruling, test_convert_canonical_stays_eighteen).
        src = _read("tests/golden_check.py")
        self.assertIn("clean_sheet",
                      _keys_list(src, r"CANONICAL = \[(.*?)\]"),
                      "tests/golden_check.py")
        # run_checklist.py no longer hardcodes a CANONICAL literal
        # (11 Dec 2026): it derives the register from goat_merge.py
        # WHITELIST_FAMILIES + CUT_FAMILIES, the single source. Pin
        # that source instead of a copy that can stale.
        checklist = _read("run_checklist.py")
        self.assertIn("CANONICAL = _family_register()", checklist)
        merge_src = _read("goat_merge.py")
        register = []
        for var in ("WHITELIST_FAMILIES", "CUT_FAMILIES"):
            register += _keys_list(
                merge_src, var + r" = frozenset\(\{(.*?)\}\)")
        self.assertIn("clean_sheet", register, "goat_merge register")
        for fam in ("anytime_goalscorer", "shots_on_target",
                    "draw_or_btts"):
            self.assertIn(fam, register, "goat_merge register")
        src = _read("merge_early.py")
        self.assertIn("clean_sheet",
                      _keys_list(src, r"FAMILIES = \[(.*?)\]"))
        src = _read("shadow.py")
        shadow_keys = _keys_list(src, r"CANONICAL_FAMILIES = \((.*?)\)")
        self.assertIn("clean_sheet", shadow_keys)
        # D-27 rebase follow-up: Phase 1's four families are adopted
        # on main, so the live registry carries them too.
        for fam in ("anytime_goalscorer", "shots_on_target",
                    "draw_or_btts", "asian_totals"):
            self.assertIn(fam, shadow_keys)


class TestD27FlagGating(unittest.TestCase):
    """Batch 4 driver, subprocess, hermetic stub run dir (the driver
    cannot be imported). One 2 Dec fixture; flag off must price zero
    D-27 candidates, flag on must price some — including a clean_sheet
    line — with every raw_prob in [0, 100] (the driver stores raw_prob
    as a percentage). Candidates carry no family key, so D-27 lines
    are detected by market name."""

    D27_MARKETS = {"1st Half - 1X2", "2nd Half - 1X2",
                   "1st Half - Double Chance", "1st Half - Home O/U",
                   "1st Half - Away O/U", "2nd Half - Home Team Total",
                   "2nd Half - Away Team Total"}

    def _run_driver(self, stub, flag_on):
        env = dict(os.environ)
        env["GOAT_RUN_DIR"] = stub
        # Test-change-reason: default ON since Peter 16 Dec 2026;
        # flag-off is now the explicit kill switch, not unset.
        env["GOAT_D27_NEW_MARKETS"] = "1" if flag_on else "0"
        r = subprocess.run(
            [sys.executable, os.path.join(STAGE, "analyse_batch4.py")],
            env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        with open(os.path.join(
                stub, "analysis_results", "batch_4_candidates.json")) as f:
            return json.load(f)

    def _d27_candidates(self, cands):
        out, bad = [], []
        for eid, clist in cands.items():
            cl = clist["cands"] if isinstance(clist, dict) else clist
            for c in cl:
                market = c.get("market") or ""
                if ("Clean Sheet" in market or "Win To Nil" in market
                        or market in self.D27_MARKETS):
                    out.append(c)
                raw = c.get("raw_prob")
                if raw is not None and not (0.0 <= raw <= 100.0):
                    bad.append(c)
        return out, bad

    def test_flag_off_prices_nothing_flag_on_prices_d27(self):
        if not has_path(os.path.join(RUN2, "events.json")):
            self.skipTest("2 Dec run folder not present")
        with open(os.path.join(
                RUN2, "analysis_batches", "batch_4.json")) as f:
            batch4 = json.load(f)
        fx = [f for f in batch4["fixtures"]
              if f["eventId"] == STUB_FIXTURE]
        self.assertEqual(len(fx), 1)
        with tempfile.TemporaryDirectory() as stub:
            os.makedirs(os.path.join(stub, "analysis_batches"))
            os.makedirs(os.path.join(stub, "analysis_results"))
            # Driver opens plain names; archived .json.gz siblings
            # are decompressed into the stub, source untouched.
            materialize_archived_run(
                RUN2, stub,
                names=("events.json", "enrichment_v2.json",
                       "football_data.json", "msport_comparison.json"))
            # Batch drivers fail closed without a ready AI Mode
            # enrichment census in the run folder; the stub carries
            # the shared ready fixture for the 2 Dec board, exactly
            # as golden_check stages it. Gate itself unchanged.
            write_ready_gate(stub, board_date="2026-12-02",
                             generation_id="gen1")
            with open(os.path.join(stub, "analysis_batches",
                                   "batch_4.json"), "w") as f:
                json.dump({"batch": 4, "eventIds": [STUB_FIXTURE],
                           "fixtures": fx}, f)
            off = self._run_driver(stub, flag_on=False)
            d27_off, _ = self._d27_candidates(off)
            self.assertEqual(d27_off, [])
            on = self._run_driver(stub, flag_on=True)
            d27_on, bad = self._d27_candidates(on)
            self.assertEqual(bad, [])
            self.assertGreater(len(d27_on), 0)
            self.assertTrue(any("Clean Sheet" in (c.get("market") or "")
                                or "Win To Nil" in (c.get("market") or "")
                                for c in d27_on),
                            "flag-on run priced no clean_sheet candidate")


if __name__ == "__main__":
    unittest.main()
