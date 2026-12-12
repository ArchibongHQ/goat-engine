#!/usr/bin/env python3
"""Targeted tests for the 5 Dec 2026 engine fix (plan §2, D-b/B2,
D-c/C1, Amendment A1) — Slice 1 ENGINE SCORING.

Covers: (1) signed Edge mapping, (2) rule-22 weights + pick rule +
LowVar estimate-uncertainty formula + decide_pick near-tie, (3) P(win)
conf basis is a driver-level change (asserted here only via the
story/decision contract — the driver conf-basis change is covered by
the static checks below and the batch drivers' own tests), (5) the
16-key whitelist (Amendments A2/A3: team_totals, btts, handicap_3way,
second_half_goals, excluded_number_of_goals restored/added; only
asian_totals + cards_shots_fouls_offsides cut) + H1 Over 0.5 cut,
(6) 2nd Half DC pricing present in all three batch drivers, (8) the
RTG/WEH representative-line fix (family judged on the best
non-Under line).
"""
import importlib.util
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

# goat_scoring by explicit file path, not bare import (review F14,
# same hazard as test_fix_dec5_review: another test module can pull
# in tier1_ratings first, which puts the LIVE files dir first on
# sys.path, and a bare `import goat_scoring` would then resolve to
# the live pre-fix module depending on run order).
_spec = importlib.util.spec_from_file_location(
    "goat_scoring_engine_fix", os.path.join(STAGE, "goat_scoring.py"))
gs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gs)

# Phase 1 (10 Dec 2026): the 22-key union — the 21 whitelist keys
# D-27 (10 Dec 2026): 22 keys — clean_sheet joins the whitelist, so
# the union is 21 whitelist keys + the ONE cut family.
# plus the ONE cut family (cards_shots_fouls_offsides), which the
# drivers now RECORD as evaluated-not-selected (F-228 ruling). Cut
# still means never priced and never selected.
TWENTY_TWO = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
              "totals", "team_totals", "btts", "both_halves", "halves",
              "result_and_totals", "goal_bounds", "to_qualify", "corners",
              "second_half_goals", "excluded_number_of_goals", "asian_totals",
              "anytime_goalscorer", "shots_on_target", "draw_or_btts",
              "clean_sheet",
              "cards_shots_fouls_offsides"]


def _read(name):
    with open(os.path.join(STAGE, name)) as f:
        return f.read()


def _cand(edge, raw_prob, market="Over/Under", outcome="Over 2.5",
          eligible=True, label=None):
    return {"edge": edge, "raw_prob": raw_prob, "eligible": eligible,
            "market": market, "outcome": outcome,
            "label": label or "%s %s" % (market, outcome)}


class TestSignedEdge(unittest.TestCase):
    def test_mapping(self):
        # §2(a): [-20,+20] -> [0,100] linearly; 0 edge = 50.
        self.assertEqual(gs.edge_component(-20.0), 0.0)
        self.assertEqual(gs.edge_component(-10.0), 25.0)
        self.assertEqual(gs.edge_component(0.0), 50.0)
        self.assertEqual(gs.edge_component(10.0), 75.0)
        self.assertEqual(gs.edge_component(20.0), 100.0)

    def test_clips_beyond_range(self):
        self.assertEqual(gs.edge_component(-82.5), 0.0)
        self.assertEqual(gs.edge_component(25.0), 100.0)

    def test_negative_value_loses_points(self):
        # A -5 edge scores 37.5 — well below the 50 of a zero edge.
        self.assertLess(gs.edge_component(-5.0), gs.edge_component(0.0))
        self.assertEqual(gs.edge_component(-5.0), 37.5)


class TestWeights(unittest.TestCase):
    def test_worked_total(self):
        # §2(b): 0.40 Edge / 0.20 Confidence / 0.15 Data / 0.15 LowVar /
        # 0.10 News. Edge 0 -> 50.
        total, _ = gs.combined_score(0.0, 60.0, 80, 90, 70)
        self.assertEqual(total, 64.5)
        # Edge now matters most: +10 edge (+25 component pts) is worth
        # 10 total points, more than +10 confidence (2 pts).
        t_hi, _ = gs.combined_score(10.0, 60.0, 80, 90, 70)
        self.assertEqual(t_hi, 74.5)


class TestLowVar(unittest.TestCase):
    def test_identical_lambdas(self):
        self.assertEqual(
            gs.lowvar_component(None, engine_lam=2.5, market_lam=2.5),
            100.0)

    def test_spread_penalty(self):
        # Engine 2.5 vs market 2.75: mean 2.625, spread 0.25/2.625
        # = 9.52% -> penalty 9.5 -> 90.5.
        self.assertEqual(
            gs.lowvar_component(None, engine_lam=2.5, market_lam=2.75),
            90.5)

    def test_thin_penalty(self):
        self.assertEqual(
            gs.lowvar_component(None, engine_lam=2.5, market_lam=2.5,
                                thin=True), 95.0)

    def test_penalty_capped_at_60(self):
        # Engine 1.0 vs market 3.0: spread 100% -> penalty capped 60.
        self.assertEqual(
            gs.lowvar_component(None, engine_lam=1.0, market_lam=3.0),
            40.0)

    def test_legacy_fallback_with_no_lambdas(self):
        # No lambda anywhere: the old raw_pct step bands still apply.
        self.assertEqual(gs.lowvar_component(80), 100)
        self.assertEqual(gs.lowvar_component(72), 85)
        self.assertEqual(gs.lowvar_component(55), 25)

    def test_story_lam_ready(self):
        # The story lambda participates when supplied (A1 handoff
        # does not carry one yet, so this is the ready-to-thread path).
        self.assertEqual(
            gs.lowvar_component(None, engine_lam=2.5, story_lam=2.5,
                                market_lam=2.5), 100.0)


class TestDecidePick(unittest.TestCase):
    def test_max_edge_no_story(self):
        # F-351 penalty rank: with no story, an unlabelled candidate
        # outranks a labelled (ineligible) one whatever its edge;
        # among unlabelled candidates max edge wins.
        d = gs.decide_pick([
            _cand(8.0, 60.0), _cand(12.0, 55.0, outcome="Over 3.5"),
            # raw < 50: labelled, even with the highest edge.
            _cand(20.0, 40.0, outcome="Over 4.5", eligible=False)])
        self.assertEqual(d["pick"]["outcome"], "Over 3.5")
        self.assertEqual(d["pre_story_pick"]["outcome"], "Over 3.5")
        self.assertFalse(d["story_applied"])
        self.assertFalse(d["story_disagrees"])
        self.assertFalse(d["fallback_used"])

    def test_story_within_5_wins(self):
        story = {"market": "Over/Under", "outcome": "Over 2.5",
                 "confidence": 60, "findings": [], "disagrees": True}
        d = gs.decide_pick([_cand(12.0, 60.0, outcome="Over 3.5"),
                            _cand(8.0, 62.0)], story)
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")
        self.assertTrue(d["story_applied"])
        self.assertEqual(d["pre_story_pick"]["outcome"], "Over 3.5")
        self.assertFalse(d["story_disagrees"])  # consumed: pick IS story

    def test_story_more_than_5_behind_still_binds(self):
        # F-351 C-plus: the 5-point cap never blocks assignment
        # under either flag; the story pick binds.
        _prev = os.environ.get("GOAT_PHASE2_STORY_FIRST")
        try:
            os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            story = {"market": "Over/Under", "outcome": "Over 2.5",
                     "confidence": 60, "findings": [], "disagrees": True}
            d = gs.decide_pick([_cand(12.0, 60.0, outcome="Over 3.5"),
                                _cand(6.0, 62.0)], story)
            self.assertEqual(d["pick"]["outcome"], "Over 2.5")
            self.assertTrue(d["story_applied"])
            self.assertFalse(d["story_disagrees"])
            os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
            d = gs.decide_pick([_cand(12.0, 60.0, outcome="Over 3.5"),
                                _cand(6.0, 62.0)], story)
            self.assertEqual(d["pick"]["outcome"], "Over 2.5")
            self.assertTrue(d["story_applied"])
            self.assertEqual(d["pre_story_pick"]["outcome"], "Over 3.5")
            self.assertFalse(d["story_disagrees"])  # consumed: pick IS story
        finally:
            if _prev is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _prev

    def test_story_market_ineligible_binds_labelled(self):
        # F-351 C-plus: a labelled story market (raw < 50) binds;
        # eligibility is a ranking penalty, never a blocker.
        story = {"market": "Over/Under", "outcome": "Over 2.5",
                 "confidence": 60, "findings": [], "disagrees": True}
        d = gs.decide_pick([_cand(12.0, 60.0, outcome="Over 3.5"),
                            _cand(11.0, 40.0, eligible=False)], story)
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")
        self.assertTrue(d["story_applied"])
        self.assertFalse(d["story_disagrees"])

    def test_no_eligible_falls_back_rule21(self):
        # F-351: only labelled candidates priced — assignment still
        # happens (fallback pool), never a gated No bet.
        d = gs.decide_pick([_cand(5.0, 40.0, eligible=False),
                            _cand(9.0, 45.0, outcome="Over 3.5",
                                  eligible=False)])
        self.assertTrue(d["fallback_used"])
        self.assertEqual(d["pick"]["outcome"], "Over 3.5")

    def test_empty_candidates(self):
        d = gs.decide_pick([])
        self.assertIsNone(d["pick"])

    def test_under_never_eligible(self):
        # Drivers mark Under candidates ineligible; decide_pick honours
        # the eligible flag it is given.
        d = gs.decide_pick([_cand(15.0, 70.0, outcome="Under 2.5",
                                  eligible=False),
                            _cand(5.0, 60.0)])
        self.assertEqual(d["pick"]["outcome"], "Over 2.5")


class TestWhitelistStatic(unittest.TestCase):
    """(5) 20-key whitelist, only cards cut, H1 Over 0.5
    cut (H2 Over 0.5 kept under second_half_goals); A3 Excluded Number
    of Goals priced in all three drivers; (6) 2nd Half DC priced in
    all three drivers; (8) RTG/WEH fix. F-226: the cut family is
    still cut (never priced, never selected) but is now RECORDED as
    evaluated-not-selected, so the key lists carry 22 keys."""

    def test_fam_keys_twenty_two(self):
        for name in ("analyse_batch4.py", "build_batch5.py"):
            src = _read(name)
            m = re.search(r"FAM_KEYS = \[(.*?)\]", src, re.S)
            self.assertIsNotNone(m, name)
            keys = re.findall(r"[\"']([a-z0-9_]+)[\"']", m.group(1))
            self.assertEqual(keys, TWENTY_TWO, name)
        src = _read("analyze_batch6.py")
        m = re.search(r"FAMS = \[(.*?)\]", src, re.S)
        self.assertIsNotNone(m)
        keys = re.findall(r"[\"']([a-z0-9_]+)[\"']", m.group(1))
        self.assertEqual(keys, TWENTY_TWO)

    def test_no_cut_family_candidate_builders(self):
        # Amendments A2/A3 (5 Dec 2026): the ONLY cut key is
        # cards_shots_fouls_offsides. team_totals, btts,
        # handicap_3way are KEPT (restored); second_half_goals and
        # excluded_number_of_goals are NEW kept keys. Phase 1
        # (10 Dec 2026): asian_totals moved CUT -> WHITELIST (it HAS
        # a candidate builder now), and anytime_goalscorer,
        # shots_on_target and draw_or_btts are kept keys too.
        # F-226 (7 Dec 2026): cut still means NO candidate builders
        # (nothing prices a cut-family line) — but the cut key IS
        # now in the family-key lists as an evaluated-not-selected
        # record (F-228 ruling). Record != build.
        cut = ("cards_shots_fouls_offsides",)
        kept = ("team_totals", "btts", "handicap_3way",
                "second_half_goals", "excluded_number_of_goals",
                "asian_totals", "anytime_goalscorer", "shots_on_target",
                "draw_or_btts")
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            src = _read(name)
            for key in cut:
                # Candidate builders: add/cand calls with the family.
                self.assertNotRegex(
                    src, r"(?:add|cand)\(\s*['\"]%s['\"]" % key, name)
            # The cut keys ARE in the family-key lists now (records).
            lst = re.search(r"(?:FAM_KEYS|FAMS) = \[(.*?)\]",
                            src, re.S).group(1)
            for key in cut:
                self.assertIn(key, lst, name)
            for key in kept:
                self.assertIn(key, lst, name)

    def test_h1_over_05_cut_h2_over_05_kept(self):
        # Amendment A2: only the H1 Over 0.5 legs are cut. H2 Over 0.5
        # is back in, priced under the NEW family second_half_goals.
        b4 = _read("analyse_batch4.py")
        self.assertNotIn('"1H Over 0.5"', b4)
        self.assertIn('"2H Over', b4)
        self.assertIn('"second_half_goals"', b4)
        b5 = _read("build_batch5.py")
        self.assertIn("for line in [1.5]:", b5)  # H1 loop: 1.5 only
        self.assertIn('"second_half_goals", "2nd Half - Total"', b5)
        b6 = _read("analyze_batch6.py")
        self.assertIn("if over and line == 0.5 and fam == 'halves': continue", b6)
        self.assertIn("'second_half_goals'", b6)

    def test_excluded_number_of_goals_priced(self):
        # Amendment A3: all four variants priced as candidates in
        # every batch driver, from the scoreline matrix (1 - P(exactly
        # N)); live market name is "Excluded Goals".
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            src = _read(name)
            self.assertIn("excluded_number_of_goals", src, name)
            self.assertIn("Excluded Goals", src, name)
            for variant in ("Excluded Goals - Home",
                            "Excluded Goals - Away",
                            "Excluded Goals - 1st Half"):
                self.assertIn(variant, src, name)
        # Early records the family in its evaluated_families.
        early = _read("build_early_analysis.py")
        self.assertIn("excluded_number_of_goals", early)
        self.assertIn("Excluded Goals", early)
        # FIX 5 Dec 2026 (Slice 5 Part A, gs): the drivers' Excluded
        # implieds must come from the shared K-1 de-vig, not the
        # partition ti() (a 1.03 shot showed 18.7% implied instead
        # of 88.8% and carried a phantom +53pt edge).
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            src = _read(name)
            self.assertIn("gs.margin_removed_implied_for_market",
                          src, name)
        self.assertNotIn("_tis[_i]", _read("analyse_batch4.py"))
        self.assertNotIn("_tis = ti(", _read("build_batch5.py"))
        self.assertIn("fam == 'excluded_number_of_goals'",
                      _read("analyze_batch6.py"))

    def test_second_half_dc_priced_everywhere(self):
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            src = _read(name)
            self.assertIn("2nd Half - Double Chance", src, name)
        # §2(c) conf basis rides on the 2H win prob: p_win_side in
        # batch4/6; batch5 expresses it as conf_basis=pwside*100.
        self.assertIn("p_win_side", _read("analyse_batch4.py"))
        self.assertIn("p_win_side", _read("analyze_batch6.py"))
        self.assertIn("conf_basis=pwside * 100", _read("build_batch5.py"))

    def test_rtg_weh_judged_on_non_under_line(self):
        # (8) batch5: family judged on the best non-Under line.
        b5 = _read("build_batch5.py")
        self.assertIn("All priced lines are Under-direction", b5)
        self.assertIn('non_under = [c for c in cs if c["direction"]'
                      ' != "under"]', b5)
        # batch6: reason names the best non-Under line, not the
        # overall max (which could be an Under combo).
        b6 = _read("analyze_batch6.py")
        self.assertIn("Best non-Under in family", b6)
        self.assertIn("bc = max([c for c in fc if not c['under']]",
                      b6)

    def test_early_build_families_twenty_two_keys(self):
        early = _read("build_early_analysis.py")
        m = re.search(r"return \{k: F\[k\] for k in \((.*?)\)\}",
                      early, re.S)
        self.assertIsNotNone(m)
        keys = re.findall(r'"([a-z0-9_]+)"', m.group(1))
        self.assertEqual(keys, TWENTY_TWO)
        m = re.search(r"want = \[(.*?)\]", early, re.S)
        self.assertIsNotNone(m)
        keys = re.findall(r'"([a-z0-9_]+)"', m.group(1))
        self.assertEqual(keys, TWENTY_TWO)
        # The 76990446 team-total pick maps to a KEPT family again —
        # no KNOWN_EXCEPTIONS carve-out is needed any more (A2).
        self.assertNotIn("KNOWN_EXCEPTIONS", early)

    def test_story_loader_present_in_all_drivers(self):
        for name in ("analyse_batch4.py", "build_batch5.py",
                     "analyze_batch6.py"):
            src = _read(name)
            self.assertIn("_load_story_verdicts", src, name)
            self.assertIn("STORY_VERDICTS", src, name)
            self.assertIn("decide_pick", src, name)


if __name__ == "__main__":
    unittest.main()
