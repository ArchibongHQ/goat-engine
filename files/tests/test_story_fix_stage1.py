"""Targeted tests for FIX PLAN §3 Stage 1 (5 Dec 2026) + Amendment A1.

Covers, in story_selector.py only:
  §3(a) new story arms (DC / Goal Bounds / To Qualify / Result & Totals /
        2nd Half DC) from the same scoreline distribution;
  §6 step 5 (story part) cut removals as revised by Amendments A2 + A3
        (5 Dec 2026): BTTS / Team Over / H2 Over 0.5 RESTORED (kept
        families); only H1 Over 0.5 stays cut, with cards / shots /
        fouls / offsides legs + story types still retired; corners stay;
  A3 agreement mapping: an Excluded Number of Goals engine pick counts
        as AGREEING with a Goal Bounds story (no new story arm);
  §3(b) Stage 1 flag-only teeth (story_disagrees / story_pick /
        resolve_story_disagreement);
  §2(g) story-odds verification (single live-book read; "no odds recorded"
        fallback; stale-price correction);
  §3(c) concentration tripwire (40% flag, never a block);
  §3(d) corners — distance-line legs selectable, far-below lines excluded
        by the V-L1 rule (the investigation's finding, in test form);
  A1 story_verdict handoff (emit point, contract shape, near-tie rule).

Run: python3 -m unittest tests.test_story_fix_stage1 -v (from the
impl/story staging dir). Small and fast by design — no full board run.
"""
import copy
import importlib.util
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ss = _load("story_selector", os.path.join(PARENT, "story_selector.py"))


def _event_with_new_arms():
    """Synthetic event offering every new-arm market plus every cut
    market (so the test proves the cut ones build no legs)."""
    return {
        "eventId": "sr:match:50000001",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "outcomes": {
                "Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 1.5": 1.22, "Under 1.5": 4.20,
                "Over 2.5": 2.00, "Under 2.5": 1.85}},
            {"id": "20", "name": "Draw No Bet", "status": 0, "outcomes": {
                "Home": 1.40, "Away": 3.00}},
            {"id": "21", "name": "Asian Handicap", "status": 0,
             "outcomes": {"Home -0.5": 1.85, "Away +0.5": 2.00}},
            {"id": "22", "name": "Home To Win Either Half", "status": 0,
             "outcomes": {"Yes": 1.65, "No": 2.20}},
            {"id": "22", "name": "Away To Win Either Half", "status": 0,
             "outcomes": {"Yes": 2.90, "No": 1.40}},
            {"id": "25", "name": "Both Halves Under X.5", "status": 0,
             "outcomes": {"Yes": 2.60, "No": 1.50}},
            # --- kept markets restored by Amendment A2: BTTS, team
            # totals, 2nd-half total (H1 Over 0.5 stays cut) ---
            {"id": "19", "name": "Both Teams To Score", "status": 0,
             "outcomes": {"Yes": 1.80, "No": 2.00}},
            {"id": "26", "name": "Home O/U", "status": 0, "outcomes": {
                "Over 0.5": 1.15, "Under 0.5": 5.00,
                "Over 1.5": 2.10, "Under 1.5": 1.70}},
            {"id": "27", "name": "Away O/U", "status": 0, "outcomes": {
                "Over 0.5": 1.20, "Under 0.5": 4.50,
                "Over 1.5": 2.40, "Under 1.5": 1.60}},
            # Team-total markets under the names the indexer accepts
            # ("Home/Away Total Goals"); priced identically to the
            # Home/Away O/U markets above so the §2(g) book-odds check
            # reads the same price from either spelling.
            {"id": "28", "name": "Home Total Goals", "status": 0,
             "outcomes": {"Over 0.5": 1.15, "Under 0.5": 5.00,
                          "Over 1.5": 2.10, "Under 1.5": 1.70}},
            {"id": "29", "name": "Away Total Goals", "status": 0,
             "outcomes": {"Over 0.5": 1.20, "Under 0.5": 4.50,
                          "Over 1.5": 2.40, "Under 1.5": 1.60}},
            {"id": "23", "name": "1st Half - Over/Under", "status": 0,
             "outcomes": {"Over 0.5": 1.35, "Under 0.5": 3.10}},
            {"id": "24", "name": "2nd Half - Total", "status": 0,
             "outcomes": {"Over 0.5": 1.30, "Under 0.5": 3.40}},
            # --- cut markets: must build NO legs (H1 total is cut;
            # cards / shots / fouls / offsides stay retired) ---
            {"id": "30", "name": "Total Cards", "status": 0, "outcomes": {
                "Over 3.5": 1.95, "Under 3.5": 1.85}},
            {"id": "31", "name": "Total Shots", "status": 0, "outcomes": {
                "Over 24.5": 1.90, "Under 24.5": 1.90}},
            {"id": "32", "name": "Total Fouls", "status": 0, "outcomes": {
                "Over 22.5": 1.90, "Under 22.5": 1.90}},
            {"id": "33", "name": "Total Offsides", "status": 0,
             "outcomes": {"Over 3.5": 1.95, "Under 3.5": 1.85}},
            # --- new arms ---
            {"id": "40", "name": "Double Chance", "status": 0,
             "outcomes": {"Home or Draw": 1.30, "Home or Away": 1.15,
                          "Draw or Away": 1.45}},
            {"id": "41", "name": "Goal Bounds", "status": 0,
             "outcomes": {"0": 9.00, "1": 4.50, "2": 3.40, "3": 3.80,
                          "4": 5.00, "5+": 6.00, "1-3": 1.65, "2-4": 1.90,
                          "0-1": 3.00, "0-2": 2.00}},
            {"id": "42", "name": "To Qualify", "status": 0, "outcomes": {
                "Home": 1.50, "Away": 2.60}},
            {"id": "43", "name": "1X2 & Over/Under", "status": 0,
             "outcomes": {
                 "Home & Over 1.5": 2.10, "Draw & Over 1.5": 5.50,
                 "Away & Over 1.5": 6.00, "Home & Under 1.5": 3.20,
                 "Draw & Under 1.5": 4.00, "Away & Under 1.5": 7.00,
                 "Home & Over 2.5": 3.40, "Draw & Over 2.5": 9.00,
                 "Away & Over 2.5": 11.00, "Home & Under 2.5": 2.20,
                 "Draw & Under 2.5": 2.60, "Away & Under 2.5": 4.50}},
            {"id": "44", "name": "Home Team Or Over X.5", "status": 0,
             "desc": "Home Team Or Over 2.5",
             "outcomes": {"Yes": 1.45, "No": 2.70}},
            {"id": "45", "name": "2nd Half - Double Chance", "status": 0,
             "outcomes": {"Home or Draw": 1.25, "Home or Away": 1.12,
                          "Draw or Away": 1.40}},
            # --- corners stay ---
            {"id": "50", "name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 8.5": 1.90, "Under 8.5": 1.90,
                          "Over 9.5": 2.20, "Under 9.5": 1.70}},
            {"id": "51", "name": "Home Team Total Corners", "status": 0,
             "outcomes": {"Over 4.5": 1.95, "Under 4.5": 1.85,
                          "Over 3.5": 1.60, "Under 3.5": 2.30}},
            {"id": "52", "name": "Away Team Total Corners", "status": 0,
             "outcomes": {"Over 3.5": 2.00, "Under 3.5": 1.80,
                          "Over 4.5": 2.40, "Under 4.5": 1.55}},
        ]},
        "stats": {},
        "external": {},
    }


def _legs_by_story(verdict):
    out = {}
    for leg in verdict.get("legs") or []:
        out.setdefault(leg.get("story"), []).append(leg)
    return out


class TestNewArms(unittest.TestCase):
    def test_all_five_arms_build_legs_from_book_odds(self):
        v = ss._select_fixture_impl(_event_with_new_arms(), {}, {}, {})
        self.assertFalse(v.get("no_bet"), v.get("no_bet_reason_code"))
        by_story = _legs_by_story(v)
        for story in ("DOUBLE_CHANCE", "GOAL_BOUNDS", "TO_QUALIFY",
                      "RESULT_TOTALS", "H2_DOUBLE_CHANCE"):
            self.assertIn(story, by_story, "no %s legs" % story)
            for leg in by_story[story]:
                self.assertGreater(leg["odds"], 1.0)
                # Odds are live book odds: each leg's odds must match
                # the book price for its market+outcome.
                self.assertEqual(leg["odds"],
                                 ss.book_odds_for_leg(
                                     _event_with_new_arms(), leg),
                                 "leg odds != book odds for %s %s"
                                 % (leg["market"], leg.get("outcome")))
        # DC: all three unions priced; fair probs overlap-de-vigged
        # (sum to 2, not 1).
        dc = {l.get("outcome"): l for l in by_story["DOUBLE_CHANCE"]}
        self.assertEqual(set(dc), {"Home or Draw", "Home or Away",
                                   "Draw or Away"})
        self.assertAlmostEqual(
            sum(l["p_fair"] for l in dc.values()), 2.0, places=6)
        # Goal Bounds: lawful ranges and exact counts price; low
        # shapes stay banned (24 Dec 2026 pricing arms B).
        gb = {l.get("outcome") for l in by_story["GOAL_BOUNDS"]}
        self.assertEqual(gb, {"1", "2", "3", "4", "5+", "1-3", "2-4"})
        for leg in by_story["GOAL_BOUNDS"]:
            self.assertEqual(ss.specifier_for(leg["market"],
                                              leg["line"]), "")
        # To Qualify is labelled cup-tie/aggregate-derived.
        tq = by_story["TO_QUALIFY"]
        self.assertTrue(all(l.get("cup_tie_derived") for l in tq))
        self.assertEqual({l.get("outcome") for l in tq},
                         {"Home", "Away"})
        # Result & Totals: AND-combos + the OR market, Over-side only.
        rt = by_story["RESULT_TOTALS"]
        self.assertTrue(any(l["market"] == "1X2 & Over/Under"
                            for l in rt))
        self.assertTrue(any(l.get("or_market") for l in rt))
        self.assertTrue(all(l.get("direction") == "over" for l in rt))
        # 2nd Half DC: all three unions, from the half tensor.
        h2dc = {l.get("outcome")
                for l in by_story["H2_DOUBLE_CHANCE"]}
        self.assertEqual(h2dc, {"Home or Draw", "Home or Away",
                                "Draw or Away"})

    def test_new_story_scores_present_retired_absent(self):
        v = ss._select_fixture_impl(_event_with_new_arms(), {}, {}, {})
        scores = v.get("story_scores") or {}
        for story in ("DOUBLE_CHANCE", "GOAL_BOUNDS", "TO_QUALIFY",
                      "RESULT_TOTALS", "H2_DOUBLE_CHANCE"):
            self.assertIn(story, scores)
            self.assertIsNotNone(scores[story].get("score"))
        # A2 restores BTTS / TEAM_GOALS: their scores are present again.
        # TEAM_GOALS scores from the central estimate (always present);
        # BTTS scores from xG when present, else from the central
        # mu pair (16 Dec 2026: unscored BTTS never entered the
        # arbitration order, so GG/NG was never chosen).
        self.assertIn("TEAM_GOALS", scores)
        self.assertIsNotNone(scores["TEAM_GOALS"].get("score"))
        self.assertIn("BTTS", scores)
        self.assertIsNotNone(scores["BTTS"].get("score"))
        for story in ("CARDS", "SHOTS", "FOULS", "OFFSIDES"):
            self.assertNotIn(story, scores,
                             "%s story type was retired" % story)
        self.assertIn("CORNERS", scores)

    def test_dc_fair_sums_to_two_and_rejects_bad_odds(self):
        fair = ss._dc_fair({"Home or Draw": 1.30, "Home or Away": 1.15,
                            "Draw or Away": 1.45})
        self.assertAlmostEqual(sum(fair.values()), 2.0, places=9)
        self.assertIsNone(ss._dc_fair({"Home or Draw": 1.30}))
        self.assertIsNone(ss._dc_fair({"Home or Draw": 1.30,
                                       "Home or Away": 1.15,
                                       "Draw or Away": 0.5}))

    def test_grid_joint_matches_grid_regions(self):
        grid = [[0.0] * 11 for _ in range(11)]
        grid[2][0] = 0.5  # home 2-0
        grid[0][0] = 0.5  # draw 0-0
        self.assertAlmostEqual(ss._grid_joint(grid, "Home", 1.5), 0.5)
        self.assertAlmostEqual(ss._grid_joint(grid, "Draw", 1.5), 0.0)
        self.assertAlmostEqual(ss._grid_joint(grid, "Home", 1.5,
                                              over=False), 0.0)


class TestCutRemovals(unittest.TestCase):
    def test_no_cut_family_legs_h1_only_cut(self):
        # A2/A3 revision: only H1 Over 0.5 stays cut (plus the count
        # families). BTTS, Team Over and H2 Over 0.5 are kept and must
        # build legs again.
        v = ss._select_fixture_impl(_event_with_new_arms(), {}, {}, {})
        markets = {(l.get("market")) for l in v.get("legs") or []}
        for cut in ("Total Cards", "Total Shots", "Total Fouls",
                    "Total Offsides", "Team Home Cards", "Team Away Cards",
                    "Team Home Shots", "Team Away Shots",
                    "Team Home Fouls", "Team Away Fouls",
                    "Team Home Offsides", "Team Away Offsides"):
            self.assertNotIn(cut, markets, "cut leg built: %s" % cut)
        stories = {l.get("story") for l in v.get("legs") or []}
        for cut in ("CARDS", "SHOTS", "FOULS", "OFFSIDES"):
            self.assertNotIn(cut, stories)
        # Restored families build legs.
        self.assertIn("BTTS", markets)
        self.assertIn("Team Over", markets)
        self.assertIn("H2 Over 0.5", markets)
        # Test-change-reason: H1 Over 0.5 cut lifted 16 Dec 2026.
        self.assertIn("H1 Over 0.5", markets)
        self.assertIn("BTTS", stories)
        self.assertIn("TEAM_GOALS", stories)
        # Corners stay; Win Either Half + Both Halves No stay.
        self.assertIn("CORNERS", stories)
        self.assertIn("HALVES", stories)
        self.assertTrue(any(l["market"] == "Win Either Half"
                            for l in v.get("legs") or []))

    def test_engine_market_map_has_no_cut_entries(self):
        for cut in ("Total Cards", "Total Shots", "Total Fouls",
                    "Total Offsides", "Team Home Cards", "Team Away Cards",
                    "Team Home Shots", "Team Away Shots",
                    "Team Home Fouls", "Team Away Fouls",
                    "Team Home Offsides", "Team Away Offsides"):
            self.assertNotIn(cut, ss.ENGINE_MARKET_FOR_STORY)
        for kept in ("BTTS", "Team Over", "H2 Over 0.5",
                     "Double Chance", "Goal Bounds", "To Qualify",
                     "1X2 & Over/Under", "2nd Half - Double Chance",
                     "Total Corners", "Team Home Corners",
                     "Team Away Corners"):
            self.assertIn(kept, ss.ENGINE_MARKET_FOR_STORY)


class TestRestoredFamilies(unittest.TestCase):
    """Amendment A2: BTTS / Team Over / H2 Over 0.5 build legs again,
    from live book odds; only H1 Over 0.5 stays cut."""

    def test_btts_leg_built_from_book_odds(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        btts = [l for l in v.get("legs") or []
                if l.get("story") == "BTTS"]
        self.assertEqual(len(btts), 1)
        leg = btts[0]
        self.assertEqual(leg["market"], "BTTS")
        self.assertEqual(leg["odds"], 1.80)
        self.assertEqual(ss.book_odds_for_leg(event, leg), 1.80)
        # FIX (review F5, 5 Dec 2026): the story's "BTTS" maps to the
        # engine's "GG/NG" (Bookie's market name), so the story pick
        # can match the engine's GG/NG candidate.
        self.assertEqual(ss.engine_market_for_leg(leg), "GG/NG")
        self.assertEqual(ss.outcome_for_leg(leg), "Yes")
        # BTTS-No is recorded evaluated-not-selected (rule 17), never
        # a leg.
        ens = [e for e in v.get("evaluated_not_selected") or []
               if e.get("story") == "BTTS"]
        self.assertTrue(any(e.get("direction") == "no" for e in ens))

    def test_team_over_legs_built_for_both_sides_and_lines(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        team = [l for l in v.get("legs") or []
                if l.get("story") == "TEAM_GOALS"]
        self.assertEqual(
            {(l.get("team"), l.get("line")) for l in team},
            {("home", 0.5), ("home", 1.5),
             ("away", 0.5), ("away", 1.5)})
        for leg in team:
            self.assertEqual(leg["market"], "Team Over")
            self.assertEqual(ss.book_odds_for_leg(event, leg),
                             leg["odds"])
            self.assertIn(ss.engine_market_for_leg(leg),
                          ("Home O/U", "Away O/U"))
            self.assertTrue(
                ss.outcome_for_leg(leg).startswith("Over "))

    def test_h2_over_leg_built_h1_cut(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        h2 = [l for l in v.get("legs") or []
              if l.get("market") == "H2 Over 0.5"]
        self.assertEqual(len(h2), 1)
        self.assertEqual(h2[0]["odds"], 1.30)
        self.assertEqual(h2[0].get("source_market"), "2nd Half - Total")
        self.assertEqual(ss.book_odds_for_leg(event, h2[0]), 1.30)
        self.assertEqual(ss.engine_market_for_leg(h2[0]),
                         "2nd Half - Total")
        h1 = [l for l in v.get("legs") or []
              if l.get("market") == "H1 Over 0.5"]
        self.assertEqual(len(h1), 1)  # cut lifted 16 Dec 2026


class TestGoalBoundsExcludedAgreement(unittest.TestCase):
    """Amendment A3: an Excluded Number of Goals engine pick counts as
    AGREEING with a Goal Bounds story — no new story arm, no flag-storm.
    The family wins most of the time, so it is judged on value, not hit
    rate alone (no hit-rate assertion here)."""

    def _gb_verdict(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        gb = [l for l in v.get("legs") or []
              if l.get("story") == "GOAL_BOUNDS"]
        self.assertTrue(gb, "no Goal Bounds legs on the fixture")
        v = dict(v)
        v["selection"] = gb[0]
        return v

    def test_all_four_variants_agree_with_goal_bounds(self):
        for variant in ("Excluded Goals", "Excluded Goals - Home",
                        "Excluded Goals - Away",
                        "Excluded Goals - 1st Half"):
            self.assertTrue(
                ss.markets_agree("Goal Bounds", variant),
                "%s should agree with a Goal Bounds story" % variant)
            self.assertIn(
                variant, ss.GOAL_BOUNDS_AGREEING_ENGINE_MARKETS)
        # Other markets still disagree with a Goal Bounds story.
        for other in ("Over/Under", "Double Chance", "BTTS",
                      "1X2", "Asian Handicap"):
            self.assertFalse(ss.markets_agree("Goal Bounds", other))

    def test_emit_disagrees_false_for_excluded_pick(self):
        v = self._gb_verdict()
        cands = [
            {"market": "Excluded Goals", "outcome": "1",
             "value_edge": 5.0, "raw_prob": 80.0},
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": 1.0, "raw_prob": 70.0},
        ]
        sv = ss.emit_story_verdict(v, engine_candidates=cands)
        self.assertEqual(sv["market"], "Goal Bounds")
        self.assertFalse(sv["disagrees"])
        self.assertEqual(sv["disagrees_basis"], "pre_story_max_edge")
        # And vs a final pick in the family (engine_pick path).
        sv2 = ss.emit_story_verdict(
            v, engine_pick={"market": "Excluded Goals - Home",
                            "outcome": "1"})
        self.assertFalse(sv2["disagrees"])
        self.assertEqual(sv2["disagrees_basis"], "engine_pick")

    def test_flag_does_not_fire_for_excluded_pick(self):
        v = self._gb_verdict()
        v["story_verdict"] = ss.emit_story_verdict(v)
        rec = ss.flag_story_disagreement(
            v, {"market": "Excluded Goals - Away", "outcome": "2"})
        self.assertFalse(v.get("story_disagrees"))
        self.assertFalse(rec.get("blocks_booking"))
        self.assertEqual(v.get("story_pick"), "Goal Bounds")
        # A genuinely different final market still flags.
        rec2 = ss.flag_story_disagreement(
            v, {"market": "Over/Under", "outcome": "Over 2.5"})
        self.assertTrue(v.get("story_disagrees"))
        self.assertTrue(rec2.get("blocks_booking"))

    def test_excluded_goals_is_not_a_story_name(self):
        # A3 adds NO story arm and NO story-names entry: the story
        # produces Goal Bounds, never an excluded-goals story.
        self.assertNotIn("EXCLUDED_GOALS", ss.SELECTABLE_STORIES)
        self.assertNotIn("EXCLUDED_NUMBER_OF_GOALS",
                         ss.SELECTABLE_STORIES)
        v = ss._select_fixture_impl(_event_with_new_arms(), {}, {}, {})
        stories = {l.get("story") for l in v.get("legs") or []}
        self.assertNotIn("EXCLUDED_GOALS", stories)
        self.assertNotIn("EXCLUDED_NUMBER_OF_GOALS", stories)


class TestStoryOdds(unittest.TestCase):
    def test_book_odds_for_leg_reads_live_inventory(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        for leg in v.get("legs") or []:
            self.assertEqual(ss.book_odds_for_leg(event, leg),
                             leg["odds"])
        # Unknown market/outcome -> None ("no odds recorded").
        self.assertIsNone(ss.book_odds_for_leg(
            event, {"market": "Double Chance", "line": None,
                    "outcome": "No Such Outcome"}))
        self.assertIsNone(ss.book_odds_for_leg(
            event, {"market": "No Such Market", "line": None}))

    def test_verify_story_odds_match_on_synthetic_board(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        oc = v.get("odds_check") or {}
        self.assertTrue(oc.get("checked"))
        self.assertEqual(oc.get("odds_source"), "book")
        self.assertTrue(oc.get("match"))
        self.assertAlmostEqual(oc.get("ratio"), 1.0, places=6)
        self.assertFalse(oc.get("corrected"))
        # story_fair_odds is recorded ALONGSIDE book odds, never
        # compared to it: it is 1/p_fair of the selection.
        sel = v["selection"]
        self.assertAlmostEqual(oc.get("story_fair_odds"),
                               1.0 / sel["p_fair"], places=6)

    def test_stale_story_odds_are_corrected_to_book(self):
        # The 2/3 Dec defect shape: a leg carrying another market's
        # odds (here a tampered H2-style price) is corrected in place.
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        sel = dict(v["selection"])
        sel["odds"] = 1.99  # tampered: not the book price
        tampered = dict(v)
        tampered["selection"] = sel
        oc = ss.verify_story_odds(event, tampered)
        self.assertTrue(oc.get("corrected"))
        self.assertEqual(tampered["selection"]["odds"],
                         oc.get("book_odds"))
        self.assertTrue(tampered["selection"].get("odds_corrected"))

    def test_no_live_price_records_no_odds_recorded(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        sel = dict(v["selection"])
        sel["market"] = "No Such Market"
        sel.pop("outcome", None)
        ghost = dict(v)
        ghost["selection"] = sel
        oc = ss.verify_story_odds(event, ghost)
        self.assertIsNone(oc.get("book_odds"))
        self.assertEqual(oc.get("odds_source"), "no odds recorded")
        self.assertFalse(oc.get("corrected"))


class TestFlagAndResolve(unittest.TestCase):
    def _flagged_verdict(self):
        event = _event_with_new_arms()
        cands = [
            {"market": "Double Chance", "outcome": "Home or Draw",
             "value_edge": 2.0, "raw_prob": 85.0},
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": -4.0, "raw_prob": 60.0},
        ]
        v = ss._select_fixture_impl(event, {}, {}, {},
                              engine_candidates=cands)
        sv = v.get("story_verdict") or {}
        # Final pick differs from the story market: surviving
        # disagreement (A1).
        final = {"market": "Over/Under", "outcome": "Over 2.5"}
        if sv.get("market") == "Over/Under":
            final = {"market": "Double Chance",
                     "outcome": "Home or Draw"}
        ss.flag_story_disagreement(v, final)
        return v, sv, final

    def test_flag_sets_story_disagrees_and_story_pick(self):
        v, sv, _final = self._flagged_verdict()
        self.assertTrue(v.get("story_disagrees"))
        self.assertEqual(v.get("story_pick"), sv.get("market"))
        self.assertTrue(v.get("story_disagreement", {}).get(
            "blocks_booking"))

    def test_flag_clear_when_final_pick_is_story_market(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        sv = v.get("story_verdict") or {}
        ss.flag_story_disagreement(
            v, {"market": sv.get("market"), "outcome": sv.get("outcome")})
        self.assertFalse(v.get("story_disagrees"))

    def test_resolve_engine_stands(self):
        v, _sv, _final = self._flagged_verdict()
        before = copy.deepcopy(v)
        out = ss.resolve_story_disagreement(
            v, "engine_stands",
            reason="story market is a near-certain DC leg with no edge")
        self.assertEqual(v, before, "input verdict must be untouched")
        self.assertEqual(
            out.get("story_resolution"),
            "engine_stands:story market is a near-certain DC leg "
            "with no edge")
        self.assertFalse(out.get("story_disagrees"))
        self.assertTrue(out.get("story_resolved"))
        self.assertEqual(out.get("selection"), before.get("selection"))

    def test_resolve_engine_stands_requires_reason(self):
        v, _sv, _final = self._flagged_verdict()
        with self.assertRaises(ValueError):
            ss.resolve_story_disagreement(v, "engine_stands")
        with self.assertRaises(ValueError):
            ss.resolve_story_disagreement(v, "engine_stands", reason=" ")

    def test_resolve_moved_to_story(self):
        v, sv, _final = self._flagged_verdict()
        out = ss.resolve_story_disagreement(v, "moved_to_story")
        self.assertEqual(out.get("story_resolution"), "moved_to_story")
        self.assertFalse(out.get("story_disagrees"))
        self.assertEqual(ss.engine_market_for_leg(out["selection"]),
                         sv.get("market"))
        self.assertEqual(ss.outcome_for_leg(out["selection"]),
                         sv.get("outcome"))

    def test_resolve_rejects_unknown_resolution(self):
        v, _sv, _final = self._flagged_verdict()
        with self.assertRaises(ValueError):
            ss.resolve_story_disagreement(v, "binding_repick")


class TestStoryVerdictHandoff(unittest.TestCase):
    def test_emit_shape_matches_contract(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        sv = v.get("story_verdict")
        self.assertIsNotNone(sv, "select_fixture must emit story_verdict")
        for key in ("market", "outcome", "confidence", "findings",
                    "disagrees"):
            self.assertIn(key, sv, "missing handoff key: %s" % key)
        self.assertIsInstance(sv["findings"], list)
        self.assertTrue(sv["findings"])
        for f in sv["findings"]:
            self.assertIn("finding", f)
            self.assertIn("evidence", f)
            self.assertIn("source", f)
        self.assertIsInstance(sv["confidence"], float)
        self.assertGreaterEqual(sv["confidence"], 0.0)
        self.assertLessEqual(sv["confidence"], 100.0)
        # No engine candidates supplied: disagrees False, basis noted.
        self.assertFalse(sv["disagrees"])
        self.assertEqual(sv["disagrees_basis"], "no_engine_candidates")

    def test_disagrees_vs_pre_story_max_edge_candidate(self):
        event = _event_with_new_arms()
        story_first = ss._select_fixture_impl(event, {}, {}, {})
        story_market = (story_first.get("story_verdict") or {}).get(
            "market")
        # Engine candidates: max-EDGE candidate is a different market.
        other = ("Over/Under" if story_market != "Over/Under"
                 else "Double Chance")
        cands = [
            {"market": other, "outcome": "Over 2.5",
             "value_edge": 5.0, "raw_prob": 70.0},
            {"market": story_market, "outcome": "X",
             "value_edge": -2.0, "raw_prob": 80.0},
            # Below the 50% floor: must not become the max-EDGE pick.
            {"market": "Goal Bounds", "outcome": "1-3",
             "value_edge": 99.0, "raw_prob": 20.0},
        ]
        v = ss._select_fixture_impl(event, {}, {}, {}, engine_candidates=cands)
        self.assertTrue(v["story_verdict"]["disagrees"])
        self.assertEqual(v["story_verdict"]["disagrees_basis"],
                         "pre_story_max_edge")
        # Same market as the max-EDGE candidate: no disagreement.
        cands2 = [
            {"market": story_market, "outcome": "X",
             "value_edge": 5.0, "raw_prob": 70.0},
            {"market": other, "outcome": "Over 2.5",
             "value_edge": 1.0, "raw_prob": 70.0},
        ]
        v2 = ss._select_fixture_impl(event, {}, {}, {},
                               engine_candidates=cands2)
        self.assertFalse(v2["story_verdict"]["disagrees"])

    def test_near_tie_rule(self):
        # Flag OFF (the pre-Phase-2 rule): the 5-pt near-tie cap applies.
        _saved_flag = os.environ.get("GOAT_PHASE2_STORY_FIRST")

        def _restore_flag():
            if _saved_flag is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _saved_flag
        self.addCleanup(_restore_flag)
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "0"
        cands = [
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": 4.0, "raw_prob": 60.0},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "value_edge": 0.0, "raw_prob": 85.0},
        ]
        # Story market 4 pts behind max-EDGE: within 5 -> story wins.
        winner, expl = ss.apply_story_verdict_to_candidates(
            cands, {"market": "Double Chance",
                    "outcome": "Home or Draw"})
        self.assertEqual(winner["market"], "Double Chance")
        self.assertEqual(expl["rule"], "story_near_tie")
        # Story market 6 pts behind: outside the window -> max-EDGE wins.
        cands2 = [
            {"market": "Over/Under", "outcome": "Over 2.5",
             "value_edge": 6.0, "raw_prob": 60.0},
            {"market": "Double Chance", "outcome": "Home or Draw",
             "value_edge": 0.0, "raw_prob": 85.0},
        ]
        winner2, expl2 = ss.apply_story_verdict_to_candidates(
            cands2, {"market": "Double Chance",
                     "outcome": "Home or Draw"})
        self.assertEqual(winner2["market"], "Over/Under")
        self.assertEqual(expl2["rule"], "max_edge")
        # Story market IS the max-EDGE candidate: max-EDGE, agrees.
        winner3, expl3 = ss.apply_story_verdict_to_candidates(
            cands, {"market": "Over/Under", "outcome": "Over 2.5"})
        self.assertEqual(winner3["market"], "Over/Under")
        self.assertTrue(expl3.get("story_agrees"))
        # No eligible candidate (all raw_prob < 50): no winner.
        winner4, expl4 = ss.apply_story_verdict_to_candidates(
            [{"market": "Goal Bounds", "outcome": "1-3",
              "value_edge": 9.0, "raw_prob": 20.0}],
            {"market": "Double Chance", "outcome": "Home or Draw"})
        self.assertIsNone(winner4)
        self.assertEqual(expl4["rule"], "no_eligible_candidate")
        # Phase 2 story-first (flag ON): the 5-pt cap is gone -- a story
        # market 6 pts behind max-EDGE now wins outright.
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
        winner_on, expl_on = ss.apply_story_verdict_to_candidates(
            cands2, {"market": "Double Chance",
                     "outcome": "Home or Draw"})
        self.assertEqual(winner_on["market"], "Double Chance")
        self.assertEqual(expl_on["rule"], "story_pick")

    def test_pick_carries_handoff_and_book_odds(self):
        event = _event_with_new_arms()
        pick = ss._get_story_pick_impl("sr:match:50000001", event)
        # Test-change-reason: Q8 one-engine record carries the
        # handoff fields at top level; the legacy nested
        # story_verdict key is gone by design, so assert the flat
        # shape with the same market and book-odds strength.
        self.assertNotIn("story_verdict", pick)
        self.assertIsNotNone(pick.get("market"))
        self.assertIsNotNone(pick.get("story_market"))
        self.assertEqual(pick.get("odds_source"), "book")
        self.assertEqual(pick.get("book_odds"), pick.get("odds"))
        self.assertIsNotNone(pick.get("story_fair_odds"))


class TestConcentrationTripwire(unittest.TestCase):
    def test_over_forty_percent_flags(self):
        picks = [{"market": "Double Chance", "outcome": "Home or Draw",
                  "no_bet": False}] * 5
        picks += [{"market": "Over/Under", "outcome": "Over 2.5",
                   "no_bet": False}] * 4
        flag = ss.check_story_concentration(picks)
        self.assertIsNotNone(flag)
        self.assertTrue(flag["flagged"])
        self.assertEqual(flag["market"], "Double Chance")
        self.assertEqual(flag["outcome"], "Home or Draw")
        self.assertAlmostEqual(flag["share"], 5 / 9, places=4)
        self.assertEqual(flag["threshold"], 0.40)
        self.assertIn("not a block", flag["action"])

    def test_at_or_below_forty_percent_no_flag(self):
        picks = [{"market": "Double Chance", "outcome": "Home or Draw",
                  "no_bet": False}] * 4
        picks += [{"market": "Over/Under", "outcome": "Over 2.5",
                   "no_bet": False}] * 3
        picks += [{"market": "Draw No Bet", "outcome": "Home",
                   "no_bet": False}] * 3
        # Largest share is exactly 40% — at the limit, no flag.
        self.assertIsNone(ss.check_story_concentration(picks))
        self.assertIsNone(ss.check_story_concentration([]))

    def test_summarise_board_carries_tripwire(self):
        event = _event_with_new_arms()
        v = ss._select_fixture_impl(event, {}, {}, {})
        summary = ss.summarise_board([v])
        self.assertIn("story_concentration", summary)
        # One fixture cannot trip 40% (single pick = 100% of picks?
        # yes — one pick IS 100% of a one-pick board, so it flags).
        self.assertTrue(summary["story_concentration"]["flagged"])
        self.assertEqual(summary["story_concentration"]["share"], 1.0)


class TestCornersInvestigation(unittest.TestCase):
    def test_corner_legs_still_built_and_distance_line_selectable(self):
        v = ss._select_fixture_impl(_event_with_new_arms(), {}, {}, {})
        corners = [l for l in v.get("legs") or []
                   if l.get("story") == "CORNERS"]
        self.assertTrue(corners, "corner legs must still be built")
        self.assertTrue(any(l["market"] == "Total Corners"
                            for l in corners))
        self.assertTrue(any(l["market"].startswith("Team ")
                            for l in corners))
        # The distance-line corner leg is selectable (V-L1 passes).
        dist = [l for l in corners
                if l.get("line") == l.get("line_distance")]
        self.assertTrue(dist)
        self.assertTrue(all(ss._line_rules_selectable(l, v["legs"])
                            for l in dist))

    def test_far_below_distance_corner_line_excluded(self):
        # §3(d) finding in test form: a corner line two rungs below its
        # distance line is excluded by the V-L1 rule even when its
        # combined score is the highest on the fixture — that exclusion
        # is the rule doing its job (near-certain short-odds lines),
        # not a defect in the corner arm. Flag OFF (the pre-Phase-2
        # rule); Phase 2 story-first (flag ON) removes the rule for
        # corners, so the same legs are selectable then (asserted below).
        _saved_flag = os.environ.get("GOAT_PHASE2_STORY_FIRST")

        def _restore_flag():
            if _saved_flag is None:
                os.environ.pop("GOAT_PHASE2_STORY_FIRST", None)
            else:
                os.environ["GOAT_PHASE2_STORY_FIRST"] = _saved_flag
        self.addCleanup(_restore_flag)
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "0"
        v = ss._select_fixture_impl(_event_with_new_arms(), {}, {}, {})
        corners = [l for l in v.get("legs") or []
                   if l.get("story") == "CORNERS"]
        # Any corner leg off its distance line is excluded by the V-L1
        # rule (it differs from the distance line with no step-down
        # reason recorded — the rule as documented).
        below = [l for l in corners
                 if isinstance(l.get("line"), (int, float))
                 and isinstance(l.get("line_distance"), (int, float))
                 and l["line"] != l["line_distance"]]
        self.assertTrue(below, "expected an off-distance corner leg")
        for leg in below:
            self.assertFalse(ss._line_rules_selectable(leg, v["legs"]))
        # Flag ON: the distance-line rule no longer applies to corners.
        os.environ["GOAT_PHASE2_STORY_FIRST"] = "1"
        for leg in below:
            self.assertTrue(ss._line_rules_selectable(leg, v["legs"]))

    def test_corner_discount_is_the_only_corner_specific_penalty(self):
        # No thin-data subtraction exists in combined_score: thin data
        # caps the Data component for EVERY story, not corners alone.
        self.assertEqual(ss.CORNER_COMBINED_DISCOUNT, 4.0)


class TestMiscStage1(unittest.TestCase):
    def test_goal_bounds_specifier_and_fmt_line(self):
        self.assertEqual(ss.specifier_for("Goal Bounds", "1-3"), "")
        self.assertEqual(ss._fmt_line("1-3"), "1-3")
        self.assertEqual(ss._fmt_line(2.5), "2.5")

    def test_no_bet_verdict_still_emits_handoff(self):
        event = {"eventId": "sr:match:50000002", "home": "A",
                 "away": "B", "league": "X", "odds": {"markets": []}}
        v = ss._select_fixture_impl(event, {}, {}, {})
        self.assertTrue(v.get("no_bet"))
        sv = v.get("story_verdict")
        self.assertIsNotNone(sv)
        self.assertIsNone(sv["market"])
        self.assertFalse(sv["disagrees"])
        self.assertEqual(sv["disagrees_basis"], "no_pick")
        self.assertIn("odds_check", v)


if __name__ == "__main__":
    unittest.main()
