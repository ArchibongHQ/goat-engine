"""Regression tests for validate_board.py (plan §6 rules 11/13/17/19/21/22/24/25/26).

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "validate_board", os.path.join(FILES, "validate_board.py"))
vb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vb)


def verdict(**kw):
    v = {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
         "league": "Premier League", "level": "Senior",
         "kickoff_wat": "2026-12-02 18:00:00+01:00",
         "verdict": "SELECTION", "market": "Over/Under", "market_family": "totals",
         "market_id": "18", "specifier": "total=1.5", "outcome": "Over 1.5", "odds": 1.30,
         "raw_prob": 88, "raw_edge": 5.0, "confidence": 85, "implied_prob": 0.77,
         "combined_score": 70.0,
         "score_breakdown": {"edge": 70, "confidence": 70, "data": 70, "lowvar": 70, "news": 70},
         "evaluated_families": {"1x2": "Margin-removed 1X2: H 45.0 / D 25.0 / A 30.0"},
         "pivoted": False,
         # Slice C item 6: one snapshot repriced this selection.
         "odds_snapshot_id": "snap-test",
         "odds_check": {"checked": True, "book_odds": 1.30,
                        "checked_at": "2026-12-02T00:20:00Z",
                        "snapshot_id": "snap-test"}}
    v.update(kw)
    # R29 story gate: a clean selection is story-directed. Default the
    # story pick to the shipped leg unless a test overrides it, so each
    # rule test exercises its own rule, not the story gate.
    if "story_pick" not in kw:
        v["story_pick"] = {"market": v["market"], "outcome": v["outcome"]}
    if "story_disagrees" not in kw:
        v["story_disagrees"] = False

    # Slice A proof fields: a clean shipped leg carries one
    # probability truth. Derive them from the final confidence/odds
    # unless a test sets them explicitly, so each rule test exercises
    # its own rule, not the proof gate.
    _conf, _odds = v.get("confidence"), v.get("odds")
    if v.get("verdict") == "SELECTION" \
            and isinstance(_conf, (int, float)) \
            and isinstance(_odds, (int, float)) and _odds > 1:
        v.setdefault("c_hat", float(_conf))
        v.setdefault("confidence_calibrated", float(_conf))
        v.setdefault("ev_value", round(float(_conf) * _odds - 100, 4))
        _lb = min(0.99, max(float(_conf) / 100 - 0.05, 1 / _odds + 0.02))
        v.setdefault("lb_chance", round(_lb, 4))
        v.setdefault("lb_ev", round(_lb * _odds - 1, 4))
    return v


def run_validator(verdicts, slips=None, events=None):
    """Run validate_board.main() on the given objects; return (exit, stdout)."""
    with tempfile.TemporaryDirectory() as d:
        vp = os.path.join(d, "verdicts.json")
        with open(vp, "w") as f:
            json.dump(verdicts, f)
        argv = ["validate_board.py", vp]
        if slips is not None:
            sp = os.path.join(d, "slips.json")
            with open(sp, "w") as f:
                json.dump(slips, f)
            argv += ["--slips", sp]
        if events is not None:
            ep = os.path.join(d, "events.json")
            with open(ep, "w") as f:
                json.dump(events, f)
            argv += ["--events", ep]
        old = sys.argv
        sys.argv = argv
        buf = StringIO()
        try:
            with redirect_stdout(buf):
                code = vb.main()
        finally:
            sys.argv = old
        return code, buf.getvalue()


class TestCleanBoard(unittest.TestCase):
    def test_clean_board_passes(self):
        v = verdict()
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: PASS", out)


class TestR17(unittest.TestCase):
    # Rule 17 HARD (preserved 14 Dec 2026): every Under-direction
    # shape below FAILs R17, exit 1, labelled or not.
    def test_second_half_total_under_is_under(self):
        v = verdict(market="2nd Half - Total", market_family="totals", outcome="Under 2.5")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)
        self.assertIn("rule 17", out)

    def test_second_half_away_team_total_under_is_under(self):
        v = verdict(market="2nd Half - Away Team Total", market_family="team_totals",
                    outcome="Under 1.5")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)
        self.assertIn("rule 17", out)

    def test_both_halves_over_no_is_under(self):
        v = verdict(market="Both Halves Over 1.5", market_family="both_halves", outcome="No")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)
        self.assertIn("rule 17", out)

    def test_double_chance_and_total_under_is_under(self):
        v = verdict(market="Double Chance & Total", market_family="totals",
                    outcome="1X & Under 2.5")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)
        self.assertIn("rule 17", out)

    def test_over_is_not_under(self):
        v = verdict(market="Over/Under", outcome="Over 2.5")
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_goal_bounds_0_3_is_not_under(self):
        # Upper bound 3 covers the modal outcome; not Under-direction.
        v = verdict(market="Goal Bounds", market_family="goal_bounds", outcome="0-3")
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_goal_bounds_team_variant_low_range_is_under(self):
        # Team Goal Bounds variants carry the same low ranges ("Goal Bounds
        # - Away 0-2", "Goal Bounds - Home 0-1") — Under-direction per
        # rule 17, not just the bare "Goal Bounds" market.
        for market, outcome in [("Goal Bounds - Away", "0-2"),
                                ("Goal Bounds - Home", "0-1"),
                                ("Goal Bounds", "0-2")]:
            with self.subTest(market=market, outcome=outcome):
                v = verdict(market=market, market_family="goal_bounds", outcome=outcome)
                code, out = run_validator([v])
                self.assertEqual(code, 1, out)
                self.assertIn("FAIL R17", out)
                self.assertIn("rule 17", out)

    def test_goal_bounds_team_variant_goals_happen_is_not_under(self):
        v = verdict(market="Goal Bounds - Away", market_family="goal_bounds", outcome="2-3+")
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_to_score_in_both_halves_no_is_under(self):
        # "No" on scoring in both halves = a scoreless half for that team —
        # a low-goals (Under-direction) outcome.
        v = verdict(market="Away To Score In Both Halves", market_family="halves",
                    outcome="No")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)
        self.assertIn("rule 17", out)

    def test_to_score_in_both_halves_yes_is_not_under(self):
        v = verdict(market="Home To Score In Both Halves", market_family="halves",
                    outcome="Yes")
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_goal_bounds_0_2_is_under(self):
        v = verdict(market="Goal Bounds", market_family="goal_bounds", outcome="0-2")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL R17", out)

    GG_NG_VARIANTS = [
        ("1st Half - GG/NG", "No"),
        ("2nd Half - GG/NG", "No"),
        ("Home Team Or GG/NG", "No"),
        ("Away Team Or GG/NG", "No"),
        ("Draw Or GG/NG", "No"),
        ("GG/NG 2+", "No"),
        ("No Draw Both Teams To Score Y/N", "No"),
        ("Over/Under & GG/NG", "Over 2.5 & No"),
        ("1X2 & GG/NG", "Home & No"),
        ("1st Half - 1X2 & GG/NG", "Home & No"),
        ("DC & GG/NG", "Home/Draw & No"),
        ("Double Chance & GG/NG", "Home/Draw & No"),
        ("DC & 1st Half Both Teams Score", "Home/Draw & No"),
    ]

    def test_gg_ng_variant_names_with_no_outcome_are_under(self):
        # Every GG/NG-variant market name in the live inventory, with the
        # No side of the outcome, is Under-direction by family semantics.
        for market, outcome in self.GG_NG_VARIANTS:
            with self.subTest(market=market, outcome=outcome):
                v = verdict(market=market, market_family="btts", outcome=outcome)
                code, out = run_validator([v])
                self.assertEqual(code, 1, out)
                self.assertIn("FAIL R17", out)
                self.assertIn("rule 17", out)

    def test_gg_ng_variant_names_with_yes_outcome_are_not_under(self):
        # R17 predicate, asserted directly: the Yes side of a GG/NG
        # variant is not Under-direction. A2: btts is a kept family
        # again, so the board passes — no R23 and no R17.
        for market, outcome in [
                ("1st Half - GG/NG", "Yes"),
                ("GG/NG", "Yes"),
                ("Over/Under & GG/NG", "Over 2.5 & Yes"),
                ("1X2 & GG/NG", "Home & Yes"),
                ("DC & 1st Half Both Teams Score", "Home/Draw & Yes"),
        ]:
            with self.subTest(market=market, outcome=outcome):
                v = verdict(market=market, market_family="btts", outcome=outcome)
                self.assertFalse(vb.is_under(v))
                code, out = run_validator([v])
                self.assertEqual(code, 0, out)
                self.assertNotIn("R23", out)
                self.assertNotIn("R17", out)

    def test_half_gg_ng_mixed_outcomes_are_not_under(self):
        # "Yes/No" / "No/Yes" on a half GG/NG market: one half is NG, so
        # the selection is a judgment call, not a pure No — deliberately
        # not flagged as Under-direction (R17 predicate, asserted
        # directly; A2: btts is kept, so the board passes).
        for outcome in ("Yes/No", "No/Yes"):
            with self.subTest(outcome=outcome):
                v = verdict(market="1st/2nd Half GG/NG", market_family="btts", outcome=outcome)
                self.assertFalse(vb.is_under(v))
                code, out = run_validator([v])
                self.assertEqual(code, 0, out)
                self.assertNotIn("R23", out)
                self.assertNotIn("R17", out)


class TestR25DNB(unittest.TestCase):
    def _dnb(self, pw=0.60, pd=0.20, odds=1.98, raw_edge=None):
        # EV edge = 0.60 * (1.98 - (1-0.20)/0.60) * 100 = 0.60 * (1.98-1.333) * 100 = 38.8
        # NE6: the EV edge lives in ev_value; raw_edge follows the single
        # confidence/raw definition and stays under the Batch A 25-point
        # sanity cap (F-310), so the fixture records both separately.
        ev = round(0.60 * (odds - (1 - 0.20) / 0.60) * 100, 1)
        if raw_edge is None:
            raw_edge = 5.0
        return verdict(market="Draw No Bet", market_family="draw_no_bet", outcome="Home",
                       odds=odds, p_win=pw, p_draw=pd, raw_edge=raw_edge,
                       confidence=pw * 100,
                       ev_value=ev if raw_edge == 5.0 else raw_edge)

    def test_dnb_correct_ev_edge_passes(self):
        code, out = run_validator([self._dnb()])
        self.assertEqual(code, 0, out)

    def test_dnb_not_lose_edge_fails(self):
        # The old not-lose edge: (0.60+0.20) - 1/1.98 = 0.80 - 0.505 = 29.5
        v = self._dnb(raw_edge=29.5)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R25", out)

    def test_dnb_missing_fields_fail_in_slip(self):
        v = verdict(market="Draw No Bet", market_family="draw_no_bet", outcome="Home",
                    c_hat=None, confidence_calibrated=None,
                    ev_value=None, lb_chance=None, lb_ev=None)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R25", out)

    def test_dnb_missing_fields_warn_out_of_slip(self):
        v = verdict(market="Draw No Bet", market_family="draw_no_bet", outcome="Home",
                    c_hat=None, confidence_calibrated=None,
                    ev_value=None, lb_chance=None, lb_ev=None)
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)
        self.assertIn("WARN R25", out)

    def test_dnb_p_win_zero_does_not_crash(self):
        v = self._dnb(pw=0.0, raw_edge=0.0)
        code, out = run_validator([v])
        self.assertIn("RESULT:", out)
        self.assertIn("R25", out)


class TestR25DC(unittest.TestCase):
    def _dc(self, outcome, pw=0.70, pd=0.20, odds=1.30, raw_edge=None):
        # F-326 re-pin: odds 1.25 made 12 exactly break-even (raw_edge
        # 0.0), which the coherence gate now hard-blocks; 1.30 keeps a
        # genuinely positive edge. 1X: P = 0.90, fair = 1.111.
        p = 0.90 if outcome in ("Home or Draw", "Draw or Away") else 1 - 0.20
        if raw_edge is None:
            raw_edge = round(p * (odds - 1 / p) * 100, 1)
        return verdict(market="Double Chance", market_family="double_chance",
                       outcome=outcome, odds=odds, p_win=pw, p_draw=pd, raw_edge=raw_edge)

    def test_dc_1x_correct_edge_passes(self):
        # F-351: raw_edge 17 > 10 carries raw_edge_quarantine label
        # (ranking penalty, never a block); labelled board passes.
        v = self._dc("Home or Draw")
        v["gate_labels"] = ["raw_edge_quarantine"]
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_dc_12_correct_edge_passes(self):
        code, out = run_validator([self._dc("Home or Away")])
        self.assertEqual(code, 0, out)

    def test_dc_missing_fields_fail_in_slip(self):
        v = verdict(market="Double Chance", market_family="double_chance",
                    outcome="Home or Draw", odds=1.05, raw_edge=4.8)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R25", out)

    def test_dc_certainty_is_invalid(self):
        # P = 1.00 (p_win + p_draw = 1.00) treats the selection as certain.
        v = self._dc("Home or Draw", pw=0.80, pd=0.20, raw_edge=5.0)
        code, out = run_validator([v])
        self.assertIn("R25", out)
        self.assertIn("certain", out)


class TestR13(unittest.TestCase):
    def _halves(self, p1=0.62, p2=0.62, pm=0.71, **kw):
        v = verdict(market="Away To Win Either Half", market_family="halves",
                    outcome="Yes", p_win_h1=p1, p_win_h2=p2, p_win_match=pm, **kw)
        return v

    def test_halves_sound_rates_pass(self):
        code, out = run_validator([self._halves()])
        self.assertEqual(code, 0, out)

    def test_halves_implied_far_above_1x2_fails(self):
        # H1 34% / H2 55% imply ~41% vs a 1X2 of 28.7% (the Bradford error).
        v = self._halves(p1=0.34, p2=0.55, pm=0.287)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R13", out)

    def test_halves_implied_below_1x2_passes_one_sided(self):
        # Implied below the 1X2 win is conservative, not wrong.
        v = self._halves(p1=0.20, p2=0.35, pm=0.287)
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)

    def test_halves_side_aware_parse(self):
        # "H 45.5 / D 25.8 / A 28.7" for an Away market returns 28.7, not 45.5.
        v = self._halves(p1=0.34, p2=0.55, pm=None)
        v["evaluated_families"] = {"1x2": "Margin-removed 1X2: H 45.5 / D 25.8 / A 28.7"}
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        # The side-aware parse returns the Away number (28.7, shown as 29%),
        # not the Home number (45.5, which would show as 46%).
        self.assertIn("1X2's 29%", out)

    def test_halves_missing_rates_warn_out_of_slip(self):
        v = verdict(market="Home To Win Either Half", market_family="halves", outcome="Yes")
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)
        self.assertIn("WARN R13", out)

    def test_halves_rates_but_no_1x2_number(self):
        v = self._halves(pm=None)
        v["evaluated_families"] = {"1x2": "no numbers here"}
        code, out = run_validator([v])
        self.assertIn("cannot cross-check", out)

    def test_halves_percent_p_win_match_fails(self):
        # p_win_match recorded as a percent (28.7, not 0.287) used to make
        # the 1X2 win 2870%, so the gap could never exceed 10 pts and the
        # check could never fail. A value outside [0, 1] is a finding.
        v = self._halves(p1=0.34, p2=0.55, pm=28.7)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R13", out)
        self.assertIn("out of range", out)

    def test_halves_percent_p_win_h1_fails(self):
        v = self._halves(p1=62, p2=0.62, pm=0.71)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R13", out)
        self.assertIn("out of range", out)

    def test_halves_list_form_evaluated_families_cannot_cross_check(self):
        # List-form evaluated_families (the shape the 1 Dec batches
        # produced) must return "cannot cross-check", not a misleading
        # R26 "validator error" FAIL.
        v = self._halves(pm=None)
        v["evaluated_families"] = [{"family": "1x2", "selected": True, "reason": "x"}]
        code, out = run_validator([v])
        self.assertIn("cannot cross-check", out)
        self.assertNotIn("validator error", out)


class TestR22(unittest.TestCase):
    def test_missing_breakdown_is_a_finding(self):
        v = verdict()
        del v["score_breakdown"]
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R22", out)

    def test_component_out_of_range_is_a_finding(self):
        v = verdict()
        v["score_breakdown"] = {"edge": 150, "confidence": 70, "data": 70, "lowvar": 70, "news": 70}
        code, out = run_validator([v])
        self.assertIn("R22", out)

    def test_recompute_mismatch_fails(self):
        v = verdict(combined_score=10.0)
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R22", out)


class TestR19(unittest.TestCase):
    def test_missing_raw_prob_fails_closed(self):
        v = verdict(raw_prob=None)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)

    def test_pivot_without_original_fails(self):
        v = verdict(pivoted=True, raw_prob=50)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("original Under market", out)

    def test_pivot_with_non_under_original_fails(self):
        v = verdict(pivoted=True, raw_prob=50, original_under_market="Over/Under Over 2.5 @1.60")
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)

    def test_pivot_with_valid_under_original_passes(self):
        v = verdict(pivoted=True, raw_prob=50, original_under_market="Over/Under Under 2.5 @2.05")
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 0, out)

    GG_NG_VARIANT_ORIGINALS = [
        "1st Half - GG/NG No @1.90",
        "2nd Half - GG/NG No @1.85",
        "Home Team Or GG/NG No @1.70",
        "Away Team Or GG/NG No @1.70",
        "Draw Or GG/NG No @1.80",
        "GG/NG 2+ No @1.95",
        "No Draw Both Teams To Score Y/N No @1.60",
        "Over/Under & GG/NG Over 2.5 & No @2.10",
        "1X2 & GG/NG Home & No @1.90",
        "1st Half - 1X2 & GG/NG Home & No @1.90",
        "DC & GG/NG Home/Draw & No @1.55",
        "Double Chance & GG/NG Home/Draw & No @1.55",
        "DC & 1st Half Both Teams Score Home/Draw & No @1.60",
    ]

    def test_pivot_with_gg_ng_variant_original_passes(self):
        # A pivot whose original is a GG/NG-variant combo with a No
        # component is a legitimate Under original — is_under_text()
        # recognises it by family semantics, not by the literal
        # "GG/NG No" substring (which "1X2 & GG/NG Home & No" lacks).
        for orig in self.GG_NG_VARIANT_ORIGINALS:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 0, out)

    def test_pivot_with_gg_ng_variant_yes_original_fails(self):
        # The same variants with a Yes outcome are NOT Under-direction.
        for orig in [
                "1st Half - GG/NG Yes @1.90",
                "GG/NG Yes @1.46",
                "Over/Under & GG/NG Over 2.5 & Yes @2.10",
                "1X2 & GG/NG Home & Yes @1.90",
                "DC & 1st Half Both Teams Score Home/Draw & Yes @1.60",
        ]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 1, out)
                self.assertIn("R19", out)
                self.assertIn("not Under-direction", out)

    def test_pivot_with_half_gg_ng_mixed_original_fails(self):
        # "Yes/No" / "No/Yes" on a half GG/NG market: one half is NG, so
        # the original is a judgment call, not a pure No — deliberately
        # not recognised (same call as is_under()). Note "No/Yes" used
        # to pass via the literal "GG/NG No" substring; that was wrong.
        for orig in ["1st Half - GG/NG Yes/No @1.90", "1st Half - GG/NG No/Yes @1.90"]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 1, out)
                self.assertIn("R19", out)

    def test_pivot_with_totals_originals_still_pass(self):
        # Representative totals originals from the 1 Dec corrected board
        # (and the plain GG/NG / BTTS forms) still verify as Under.
        for orig in [
                "Over/Under Under 2.5 @2.05",
                "1st Half - Over/Under Under 1.5 @1.52",
                "Home O/U Under 2.5 @1.58",
                "Away Team Total Corners Under 4.5 @1.96",
                "Both Halves Under 1.5 Yes @1.78",
                "GG/NG No @1.46",
                "BTTS No @1.50",
        ]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 0, out)

    def test_pivot_with_both_halves_no_original_with_odds_suffix_passes(self):
        # The Both Halves branches used to test the string with the odds
        # suffix still attached, so "Both Halves Over 1.5 No @1.78" never
        # matched endswith("No") and failed the pivot check.
        for orig in [
                "Both Halves Over 1.5 No @1.78",
                "Both Halves Under 1.5 Yes @1.78",
                "Both Halves Over 2.5 No @2.10",
        ]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 0, out)

    def test_pivot_with_goal_bounds_team_variant_original_passes(self):
        # Team Goal Bounds low ranges ("Goal Bounds - Away 0-2") are
        # Under-direction originals (2 Dec board: batch 1 pivots).
        for orig in [
                "Goal Bounds - Away 0-2 @1.31",
                "Goal Bounds - Home 0-1 @1.21",
                "Goal Bounds 0-2 @1.40",
        ]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 0, out)

    def test_pivot_with_goal_bounds_goals_happen_original_fails(self):
        # Goals-happen ranges are NOT Under-direction originals.
        for orig in ["Goal Bounds 1-3 @1.40", "Goal Bounds - Away 2-3+ @1.31"]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 1, out)
                self.assertIn("R19", out)

    def test_pivot_with_to_score_in_both_halves_no_original_passes(self):
        # "To Score In Both Halves No" is an Under-direction original
        # (2 Dec board: batch 1 pivots).
        for orig in [
                "Away To Score In Both Halves No @1.90",
                "Home To Score In Both Halves No @1.75",
        ]:
            with self.subTest(original=orig):
                v = verdict(pivoted=True, raw_prob=50, original_under_market=orig)
                code, out = run_validator([v], {"top_10": {"legs": [v]}})
                self.assertEqual(code, 0, out)

    def test_pivot_with_to_score_in_both_halves_yes_original_fails(self):
        v = verdict(pivoted=True, raw_prob=50,
                    original_under_market="Home To Score In Both Halves Yes @1.90")
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)

    @unittest.skipUnless(
        os.path.exists("/home/hatch/workspace/daily-runs/2026-12-01/verdicts_v6_corrected.json"),
        "1 Dec corrected board not present")
    def test_all_real_originals_on_corrected_board_verify(self):
        # Every pivoted verdict's original_under_market on the real
        # 1 Dec corrected board (45 verdicts, 43 distinct strings) must
        # still verify as Under-direction after the is_under_text() change.
        with open("/home/hatch/workspace/daily-runs/2026-12-01/verdicts_v6_corrected.json") as f:
            vs = json.load(f)
        origs = [v["original_under_market"] for v in vs
                 if v.get("pivoted") and v.get("original_under_market")]
        self.assertEqual(len(origs), 45)
        bad = [o for o in origs if not vb.is_under_text(o)]
        self.assertEqual(bad, [])

    def test_verdict_missing_raw_prob_fails_even_when_leg_has_one(self):
        # The leg's copy cannot be verified against a silent verdict.
        v = verdict(raw_prob=None)
        leg = dict(v, raw_prob=80)
        code, out = run_validator([v], {"top_10": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)
        self.assertIn("verdict", out)

    def test_leg_raw_prob_must_match_verdict(self):
        v = verdict(raw_prob=80)
        leg = dict(v, raw_prob=60)
        code, out = run_validator([v], {"top_10": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)


class TestR21(unittest.TestCase):
    def _nobet(self, **kw):
        v = verdict(verdict="NO_BET", market=None, market_family=None, outcome=None, confidence=None)
        v.update(kw)
        return v

    def test_invalid_code_fails(self):
        # "no_value" became a valid Batch A bucket code (F-310); a code
        # outside the enum must still fail.
        v = self._nobet(no_bet_reason_code="not_a_code",
                        no_bet_reason="no value", confidence=None)
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R21", out)

    def test_odds_refresh_failed_code_fails(self):
        # Provider refresh failure is not a fixture fact. It must
        # never be laundered into a No bet verdict.
        v = self._nobet(no_bet_reason_code="odds_refresh_failed",
                        no_bet_reason="odds refresh failed")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R21", out)
        self.assertIn("odds_refresh_failed", out)

    def test_missing_code_fails(self):
        # From the 2 Dec run a missing code is a FAIL, not a WARN — the
        # 1 Dec board predates codes and was the last board the WARN
        # migration path covered.
        v = self._nobet(no_bet_reason="Data void — no season stats")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R21", out)
        self.assertIn("no_bet_reason_code", out)

    def test_missing_code_with_bad_reason_fails(self):
        v = self._nobet(no_bet_reason="Home win lean only, no value")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)

    def test_three_data_voids_warn_cplus(self):
        vs = [self._nobet(eventId=f"sr:match:{i}", no_bet_reason_code="data_void",
                          no_bet_reason="data void") for i in range(3)]
        code, out = run_validator(vs)
        self.assertEqual(code, 0, out)  # C-plus: warn, truthful no-data
        self.assertIn("data-void", out)

    def test_reason_prefix_must_match_code(self):
        v = self._nobet(
            no_bet_reason_code="no_markets",
            no_bet_reason="No bet (no_data): Data score 0, markets offered 16.")
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R21", out)
        self.assertIn("does not match", out)

    def test_no_markets_cross_check(self):
        v = self._nobet(no_bet_reason_code="no_markets", no_bet_reason="no markets")
        ev = [{"eventId": "sr:match:100", "league": "Premier League", "home": "Home FC",
               "away": "Away FC", "kickoff_wat": "2026-12-02 18:00:00+01:00",
               "marketCount_listing": 12, "odds": {"markets": [{"name": "1X2"}]}}]
        code, out = run_validator([v], events=ev)
        self.assertEqual(code, 1, out)
        self.assertIn("no_markets", out)


class TestR24R26(unittest.TestCase):
    def test_specifier_none_fails_on_slip_leg(self):
        v = verdict(specifier="")
        leg = dict(v, specifier=None)
        code, out = run_validator([v], {"top_10": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R24", out)

    def test_specifier_empty_string_passes(self):
        # Empty specifier is lawful identity for a market with no
        # line. A totals pick with an empty specifier is a
        # malformed grading record under rule thirty-four, so this
        # parity case uses a match result pick.
        v = verdict(market="1X2", market_family="1x2",
                    market_id="1", specifier="", outcome="Home",
                    odds=2.00)
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 0, out)

    def test_triple_mismatch_fails(self):
        v = verdict()
        leg = dict(v, outcome="Over 2.5")
        code, out = run_validator([v], {"top_10": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R26", out)

    def test_leg_not_a_selection_fails(self):
        v = verdict(verdict="NO_BET", no_bet_reason="Data void")
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R26", out)


class TestR19R26BestLine(unittest.TestCase):
    """NE25: a best-line-sourced slip leg is checked against the
    verdict's recorded totals best_line, not against the selection."""

    def _line(self, **over):
        line = {"market": "Over/Under", "market_id": "18",
                "specifier": "total=1.5", "outcome": "Over 1.5",
                "odds": 1.30, "raw_prob": 72.0, "combined_score": 63.0,
                "confidence": 70}
        line.update(over)
        return line

    def _v(self, line, pick_raw=70.0):
        # The SELECTED pick is 1X2 Home; the totals best line is Over 1.5.
        return verdict(market="1X2", market_family="1x2", market_id="5",
                       specifier="", outcome="Home", odds=2.00,
                       raw_prob=pick_raw,
                       evaluated_families={
                           "totals": {"best_line": line,
                                      "combined_score": line["combined_score"],
                                      "selected": False}})

    def _leg(self, line, **over):
        leg = {"eventId": "sr:match:100", "home": "Home FC",
               "away": "Away FC", "market": line["market"],
               "market_id": line["market_id"],
               "specifier": line["specifier"], "outcome": line["outcome"],
               "odds": line["odds"], "raw_prob": line["raw_prob"],
               "combined_score": line["combined_score"],
               "confidence": line["confidence"],
               "sourced_from": "totals_best_line",
               "implied_prob": 72.0,
               "c_hat": 70.0, "confidence_calibrated": 70.0,
               "ev_value": -9.0, "lb_chance": 0.8077, "lb_ev": 0.05,
               "parity": {"ok": True, "reasons": []},
               "evaluated_not_selected": True,
               "h2h_check": "unavailable"}
        leg.update(over)
        return leg

    def test_best_line_leg_passes_against_recorded_line(self):
        line = self._line()
        v = self._v(line)
        code, out = run_validator([v], {"three_odds": {"legs": [self._leg(line)]}})
        self.assertEqual(code, 0, out)

    def test_best_line_leg_fails_when_triple_differs_from_line(self):
        line = self._line()
        v = self._v(line)
        leg = self._leg(line, specifier="total=2.5")
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R26", out)
        self.assertIn("best_line", out)

    def test_best_line_leg_fails_when_no_line_recorded(self):
        v = verdict(market="1X2", market_family="1x2", market_id="5",
                    specifier="", outcome="Home", odds=2.00, raw_prob=70.0,
                    evaluated_families={"totals": {"selected": False,
                                                   "combined_score": 0.0}})
        leg = self._leg(self._line())
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R26", out)

    def test_best_line_leg_passes_when_line_raw_below_65(self):
        # NE31: the 65% bar is removed — a best-line leg whose LINE
        # raw_prob is 60.0 passes R19 (the leg's raw matches the line's).
        # The pick's raw is also 60.0, so the line's sub-65 value is the
        # only one in play; the pass proves there is no bar on the line.
        line = self._line(raw_prob=60.0)
        v = self._v(line, pick_raw=60.0)
        code, out = run_validator([v], {"three_odds": {"legs": [self._leg(line)]}})
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: PASS", out)

    def test_best_line_leg_fails_when_raw_mismatches_line(self):
        line = self._line()
        v = self._v(line)
        leg = self._leg(line, raw_prob=75.0)
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)

    def test_best_line_leg_passes_when_pick_raw_below_65(self):
        # R19 reads the LINE's raw_prob, not the selection's: a pick
        # with raw 50 does not fail its fixture's Over 1.5 leg (raw 72).
        line = self._line()
        v = self._v(line, pick_raw=50.0)
        code, out = run_validator([v], {"three_odds": {"legs": [self._leg(line)]}})
        self.assertEqual(code, 0, out)


class TestR19R26Tier1CalibratedPool(unittest.TestCase):
    """Tier 1 calibrated pool (C2/C5, 4 Dec 2026): a
    tier1_calibrated_pool slip leg is checked against its OWN
    recorded fields, never against the verdict's selection and never
    against a totals best_line — it books FT Over 1.5 on the
    independent Dixon-Coles model, not the verdict's selection. R26:
    the triple is fixed (market_id 18 / total=1.5 / Over 1.5). R19:
    the leg's raw_prob IS its p_model, so it is a self-consistency
    check against the leg's own p_model_pct (tolerance 0.01), failing
    closed when either field is missing. No totals best_line is ever
    required — whole days record none. The selection here is 1X2
    Home, so a leg checked against the selection would fail on both
    the triple and the raw_prob."""

    def _leg(self, **over):
        leg = {"eventId": "sr:match:100", "home": "Home FC",
               "away": "Away FC", "market": "Over/Under",
               "market_id": "18", "specifier": "total=1.5",
               "outcome": "Over 1.5", "odds": 1.30, "raw_prob": 72.0,
               "combined_score": 63.0, "confidence": 60,
               "sourced_from": "tier1_calibrated_pool",
               "evaluated_not_selected": True,
               "h2h_check": "unavailable",
               # Tier 1 calibrated-pool fields
               # (slip_builder._tier1_synthetic_leg): the leg's
               # raw_prob is its Dixon-Coles p_model.
               "p_model_pct": 72.0, "implied_prob": 72.0,
               "c_hat": 60.0,
               "confidence_calibrated": 60.0, "ev_value": -22.0,
               "lb_chance": 0.8077, "lb_ev": 0.05,
               "parity": {"ok": True, "reasons": []},
               "combined_xg": 2.60, "xg_band": "acceptable",
               "market_band": "C"}
        leg.update(over)
        return leg

    def _v(self, pick_raw=70.0, **over):
        # The SELECTED pick is 1X2 Home. The fixture records NO
        # totals best_line — a Tier 1 leg needs none.
        v = verdict(market="1X2", market_family="1x2", market_id="5",
                    specifier="", outcome="Home", odds=2.00,
                    raw_prob=pick_raw)
        v.update(over)
        return v

    def test_tier1_leg_passes_without_recorded_best_line(self):
        v = self._v()
        code, out = run_validator([v], {"three_odds": {"legs": [self._leg()]}})
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: PASS", out)

    def test_tier1_leg_fails_when_triple_differs(self):
        v = self._v()
        leg = self._leg(specifier="total=2.5")
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R26", out)
        self.assertIn("Tier 1 triple", out)

    def test_tier1_leg_fails_when_no_p_model_recorded(self):
        # No p_model_pct on the leg: R19 cannot verify the raw_prob
        # against anything, so the leg fails closed (the old
        # "no totals best_line" failure is gone — a missing best_line
        # is no longer a failure at all).
        v = self._v()
        leg = self._leg()
        del leg["p_model_pct"]
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)
        self.assertIn("p_model_pct", out)

    def test_tier1_leg_passes_when_p_model_below_65(self):
        # Self-consistency, not a bar: a leg whose raw_prob equals
        # its p_model at 60.0 passes R19 (the 65% bar is gone, and
        # the verdict's pick raw is irrelevant here).
        v = self._v()
        leg = self._leg(raw_prob=60.0, p_model_pct=60.0)
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: PASS", out)

    def test_tier1_leg_fails_when_raw_mismatches_p_model(self):
        v = self._v()
        leg = self._leg(raw_prob=75.0)
        code, out = run_validator([v], {"three_odds": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)
        # The reference is the leg's own p_model (72.0), not the pick
        # (70.0) and not any best_line.
        self.assertIn("p_model_pct", out)

    def test_tier1_leg_passes_when_pick_raw_below_65(self):
        # R19 reads the leg's own p_model, not the selection's: a pick
        # with raw 50 does not fail its fixture's Tier 1 leg (raw 72
        # == p_model 72).
        v = self._v(pick_raw=50.0)
        code, out = run_validator([v], {"three_odds": {"legs": [self._leg()]}})
        self.assertEqual(code, 0, out)

    def test_tier1_leg_on_no_bet_verdict_passes(self):
        # A Tier 1 leg on a NO_BET verdict is exempt from the "leg is
        # not a selection" failure — it is checked only as a
        # well-formed Tier 1 leg. The verdict itself carries a valid
        # no-bet reason code, so no other rule fails it.
        v = self._v(verdict="NO_BET", no_bet_reason_code="no_markets",
                    no_bet_reason="no markets offered", market=None,
                    confidence=None)
        code, out = run_validator([v], {"three_odds": {"legs": [self._leg()]}})
        self.assertEqual(code, 0, out)
        self.assertIn("RESULT: PASS", out)


class TestIdentityAndShapes(unittest.TestCase):
    def test_duplicate_event_ids_fail(self):
        vs = [verdict(), verdict(home="Other FC")]
        code, out = run_validator(vs)
        self.assertEqual(code, 1, out)
        self.assertIn("R11", out)

    def test_missing_event_id_fails(self):
        v = verdict()
        del v["eventId"]
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R11", out)

    def test_verdict_field_missing_fails(self):
        v = verdict()
        del v["verdict"]
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)

    def test_third_category_is_gated(self):
        # B1: a leg in a category other than top_10/top_40 is still checked.
        # NE31: a sub-65% raw_prob alone no longer fails R19, so the gate
        # is pinned with a still-live check — the leg's raw_prob (60)
        # mismatches its verdict's (80).
        v = verdict(raw_prob=80)
        leg = dict(v, raw_prob=60)
        code, out = run_validator([v], {"Goals": {"legs": [leg]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)

    def test_daily_slips_shape_is_gated(self):
        # NE31: a sub-65% raw_prob alone no longer fails R19, so the gate
        # on the daily {date, slips: [{name, legs}]} shape is pinned with
        # a still-live check — the string leg resolves to a pivoted
        # verdict that records no original Under market.
        v = verdict(pivoted=True, raw_prob=50)
        slips = {"date": "2026-12-02", "slips": [{"name": "Goals", "legs": ["sr:match:100"]}]}
        code, out = run_validator([v], slips)
        self.assertEqual(code, 1, out)
        self.assertIn("R19", out)

    def test_malformed_slip_entry_fails(self):
        v = verdict()
        code, out = run_validator([v], {"top_10": {"legs": [v]}, "weird": {"no_legs": True}})
        self.assertEqual(code, 1, out)
        self.assertIn("malformed", out)

    def test_mixed_legs_list_fails(self):
        # A category whose bare legs list mixes leg dicts and
        # non-sr:match: strings is a corrupted legs list, not metadata —
        # it must FAIL, not be skipped.
        vs = [verdict(), verdict(eventId="sr:match:200", home="Other FC")]
        slips = {"Goals": [dict(vs[0]), "a free-text note"]}
        code, out = run_validator(vs, slips)
        self.assertEqual(code, 1, out)
        self.assertIn("malformed", out)

    def test_free_text_metadata_list_is_skipped(self):
        # A list of free-text notes (e.g. corrections_applied) is run
        # metadata, not a slip — it must not FAIL the board.
        v = verdict()
        slips = {"top_10": {"legs": [v]},
                 "corrections_applied": ["recomputed DNB edges", "dropped Bradford"]}
        code, out = run_validator([v], slips)
        self.assertEqual(code, 0, out)

    def test_corrupt_verdicts_file_fails(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        vp = os.path.join(d, "verdicts.json")
        with open(vp, "w") as f:
            f.write('[{"eventId": "sr:match:1", "verdict": "SELE')
        old = sys.argv
        sys.argv = ["validate_board.py", vp]
        buf = StringIO()
        try:
            with redirect_stdout(buf):
                code = vb.main()
        finally:
            sys.argv = old
        self.assertEqual(code, 1)
        self.assertIn("RESULT: FAIL", buf.getvalue())

    def test_empty_verdicts_file_fails(self):
        code, out = run_validator([])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: FAIL", out)


class TestR27UnverifiedStoryOdds(unittest.TestCase):
    """D-63 C1: a shipped selection with odds_check book_odds=None
    (story price never verified against the book) must FAIL R27."""

    def test_book_odds_none_fails_even_out_of_slip(self):
        v = verdict(value_edge=3.0, odds_check={
            "checked": True, "story_odds": 1.30, "book_odds": None,
            "odds_source": "no odds recorded", "match": False})
        code, out = run_validator([v])
        self.assertEqual(code, 1, out)
        self.assertIn("R27", out)
        self.assertIn("unverified story odds", out)

    def test_book_odds_present_passes(self):
        v = verdict(value_edge=3.0, odds_check={
            "checked": True, "story_odds": 1.30, "book_odds": 1.30,
            "odds_source": "book", "match": True,
            "checked_at": "2026-12-02T00:20:00Z",
            "snapshot_id": "snap-test"})
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 0, out)

    def test_no_odds_check_field_fails_snapshot_gate(self):
        # Slice C item 6 supersedes the legacy pass: no odds_check
        # means no proof one snapshot repriced the selection.
        v = verdict(value_edge=3.0)
        del v["odds_check"]
        del v["odds_snapshot_id"]
        code, out = run_validator([v], {"top_10": {"legs": [v]}})
        self.assertEqual(code, 1, out)
        self.assertIn("R32", out)

    def test_no_bet_with_unverified_odds_check_does_not_fail(self):
        v = verdict(verdict="NO_BET", market=None, outcome=None,
                    confidence=None, odds=None, market_family=None,
                    no_bet_reason_code="data_void",
                    no_bet_reason="No bet (data_void): Data score 80, "
                                  "markets offered 10, best edge -1 "
                                  "pts; rule: no value.",
                    no_bet_bucket="no_value",
                    odds_check={"checked": False, "story_odds": None,
                                "book_odds": None,
                                "odds_source": "no odds recorded"})
        code, out = run_validator([v])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()


class TestWinEitherHalfNoUnder(unittest.TestCase):
    """14 Dec 2026 R19: batch-6 pivot original 'Home To Win Either
    Half No' is Under-direction (team wins neither half); the
    validator classifier lagged the driver and FAILed the pivot."""

    def test_is_under_text(self):
        self.assertTrue(vb.is_under_text("Home To Win Either Half No"))
        self.assertTrue(vb.is_under_text("Away To Win Either Half No @1.85"))
        self.assertFalse(vb.is_under_text("Home To Win Either Half Yes"))

    def test_is_under(self):
        self.assertTrue(vb.is_under(
            {"market": "Home To Win Either Half", "outcome": "No",
             "market_family": "halves"}))
        self.assertFalse(vb.is_under(
            {"market": "Home To Win Either Half", "outcome": "Yes",
             "market_family": "halves"}))
