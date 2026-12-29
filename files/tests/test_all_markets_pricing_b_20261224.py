"""All-markets pricing arms B regressions, 24 Dec 2026.

Goal Bounds and Excluded Goals are selectable families. Exact Goals,
Multigoals, Goal Range and Odd/Even are shadow families with one
canonical pricing source, shadow_market_pricing verdict rows. Every
exact variant offered on 24 December must be priced from the same
score grid and half tensor, with its own scope: full time or half,
total or one team. Shadow rows are priced and recorded, never
selectable, and no shadow leg enters the leg pool.
Low-count shapes that are Under by another name stay banned.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import selector_grid as sg
import story_selector as ss
from market_manifest import build_manifest, price_grid_market
from market_register import is_under_direction


def _mkt(name, outcomes, specifier=""):
    return {"id": name, "name": name, "desc": name, "specifier": specifier,
            "status": 0, "outcomes": outcomes}


def _event():
    return {
        "eventId": "sr:match:50000024",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-24 20:00",
        "odds": {"markets": [
            _mkt("1X2", {"Home": 1.85, "Draw": 3.80, "Away": 4.50}),
            _mkt("Over/Under", {"Over 1.5": 1.22, "Under 1.5": 4.20,
                                "Over 2.5": 2.00, "Under 2.5": 1.85}),
            _mkt("Goal Bounds", {
                "0": 12.0, "1": 4.5, "2": 3.4, "3": 3.8, "4": 6.5,
                "5+": 9.0, "0-1": 3.2, "0-2": 1.9, "0-3": 1.45,
                "0-4": 1.18, "1-2": 2.2, "1-3": 1.55, "1-4": 1.28,
                "1-5+": 1.08, "2-3": 2.0, "2-4": 1.6, "2-5+": 1.35,
                "3-4": 3.2, "3-5+": 2.1, "4-5+": 4.0}),
            _mkt("Goal Bounds - Home", {
                "0": 4.0, "1": 2.4, "2": 3.2, "3+": 5.0, "0-1": 1.7,
                "0-2": 1.25, "1-2": 1.9, "1-3+": 1.35, "2-3+": 2.6}),
            _mkt("Goal Bounds - 1st Half", {
                "0": 2.6, "1": 2.2, "2": 4.5, "3+": 11.0, "0-1": 1.35,
                "0-2": 1.1, "1-2": 2.1, "1-3+": 1.6, "2-3+": 3.8}),
            _mkt("Excluded Goals", {"0": 1.05, "1": 1.25, "2": 1.35,
                                    "3": 1.30, "4": 1.15, "5+": 1.10}),
            _mkt("Excluded Goals - Away", {"0": 1.35, "1": 1.7,
                                           "2": 1.25, "3+": 1.12}),
            _mkt("Excluded Goals - 1st Half", {"0": 1.65, "1": 1.9,
                                               "2": 1.3, "3+": 1.08}),
            _mkt("Exact Goals", {"0": 12.0, "1": 4.5, "2": 3.4,
                                 "3": 3.8, "4": 6.5, "5": 11.0,
                                 "6+": 21.0},
                 "variant=sr:exact_goals:6+"),
            _mkt("Home Team Exact Goals", {"0": 4.0, "1": 2.4,
                                           "2": 3.2, "3+": 5.0},
                 "variant=sr:exact_goals:3+"),
            _mkt("1st Half - Exact Goals", {"0": 2.6, "1": 2.2,
                                            "2": 4.5, "3+": 11.0},
                 "variant=sr:exact_goals:3+"),
            _mkt("Multigoals", {"1-2": 2.2, "1-3": 1.55, "2-3": 2.0,
                                "4+": 3.4, "No goal": 12.0}),
            _mkt("Away Team Multigoals", {"1-2": 2.0, "1-3": 1.7,
                                          "2-3": 3.4, "4+": 9.0,
                                          "No goal": 3.6}),
            _mkt("2nd Half - Multigoals", {"1-2": 2.1, "1-3": 1.6,
                                           "2-3": 3.2, "4+": 8.0,
                                           "No goal": 2.9}),
            _mkt("Goal Range", {"0-1": 3.2, "2-3": 2.0, "4-6": 3.6,
                                "7+": 26.0},
                 "variant=sr:goal_range:7+"),
            _mkt("Odd/Even", {"Odd": 1.95, "Even": 1.95}),
            _mkt("Home Team Odd/Even", {"Odd": 1.9, "Even": 2.0}),
            _mkt("1st Half - Odd/Even", {"Odd": 2.1, "Even": 1.8}),
            _mkt("2nd Half Away Total Odd/Even",
                 {"Odd": 2.4, "Even": 1.6}),
            _mkt("HT Home Total Odd/Even", {"Odd": 2.6, "Even": 1.55}),
        ]},
        "stats": {}, "external": {},
    }


class TestCountScopePredicate(unittest.TestCase):
    def setUp(self):
        self.grid, _ = sg.dc_grid(1.8, 1.1)

    def test_scope_names_period_and_side(self):
        self.assertEqual(sg.goal_count_scope("Goal Bounds"),
                         ("ft", "total"))
        self.assertEqual(sg.goal_count_scope("Goal Bounds - Away"),
                         ("ft", "away"))
        self.assertEqual(sg.goal_count_scope("1st Half - Exact Goals"),
                         ("h1", "total"))
        self.assertEqual(
            sg.goal_count_scope("2nd Half Away Total Odd/Even"),
            ("h2", "away"))
        self.assertEqual(sg.goal_count_scope("HT Home Total Odd/Even"),
                         ("h1", "home"))
        self.assertIsNone(sg.goal_count_scope("Odd/Even Corners"))

    def test_home_exact_is_home_marginal_not_total(self):
        dist = sg.goal_count_distribution(
            self.grid, "Home Team Exact Goals")
        manual = sum(self.grid[2][a] for a in range(len(self.grid[2])))
        self.assertAlmostEqual(dist[2], manual, places=12)
        p = sg.goal_count_outcome_probability(
            dist, "exact_goals", "2")
        self.assertAlmostEqual(p, manual, places=12)

    def test_half_distribution_uses_half_share(self):
        dist = sg.goal_count_distribution(
            self.grid, "1st Half - Exact Goals", h1_share=0.45)
        tensor = sg.half_tensor(self.grid, 0.45)
        manual = sum(p for (h1, a1, h2, a2), p in tensor.items()
                     if h1 + a1 == 0)
        self.assertAlmostEqual(dist[0], manual, places=12)
        self.assertAlmostEqual(sum(dist.values()), 1.0, places=12)

    def test_range_no_goal_and_excluded_tail(self):
        dist = sg.goal_count_distribution(self.grid, "Multigoals")
        self.assertAlmostEqual(
            sg.goal_count_outcome_probability(dist, "exact_goals",
                                              "No goal"),
            dist[0], places=12)
        self.assertAlmostEqual(
            sg.goal_count_outcome_probability(dist, "exact_goals",
                                              "1-5+"),
            1.0 - dist[0], places=12)
        self.assertAlmostEqual(
            sg.goal_count_outcome_probability(
                dist, "excluded_number_of_goals", "5+"),
            sum(p for k, p in dist.items() if k <= 4), places=12)
        self.assertAlmostEqual(
            sg.goal_count_outcome_probability(
                dist, "excluded_number_of_goals", "2"),
            1.0 - dist[2], places=12)
        self.assertIsNone(sg.goal_count_outcome_probability(
            dist, "exact_goals", "banana"))
        self.assertIsNone(sg.goal_count_outcome_probability(
            dist, "odd_even", "Maybe"))

    def test_odd_even_team_half_scope(self):
        dist = sg.goal_count_distribution(
            self.grid, "2nd Half Away Total Odd/Even", h1_share=0.45)
        tensor = sg.half_tensor(self.grid, 0.45)
        manual = sum(p for (h1, a1, h2, a2), p in tensor.items()
                     if a2 % 2 == 1)
        self.assertAlmostEqual(
            sg.goal_count_outcome_probability(dist, "odd_even", "Odd"),
            manual, places=12)


class TestBannedShapes(unittest.TestCase):
    def test_low_count_shapes_banned_lawful_shapes_allowed(self):
        banned = [
            ("Goal Bounds", "0"), ("Goal Bounds", "0-2"),
            ("Goal Bounds - Home", "1-2"),
            ("Exact Goals", "0"), ("Home Team Exact Goals", "0"),
            ("Multigoals", "No goal"), ("Multigoals", "1-2"),
            ("Goal Range", "0-1"),
            ("Excluded Goals", "5+"),
            ("Excluded Goals - Away", "3+"),
            ("Excluded Goals - 1st Half", "3+"),
        ]
        lawful = [
            ("Goal Bounds", "0-3"), ("Goal Bounds", "1"),
            ("Goal Bounds", "2-5+"),
            ("Exact Goals", "1"), ("Exact Goals", "6+"),
            ("Multigoals", "1-3"), ("Multigoals", "4+"),
            ("Goal Range", "2-3"), ("Goal Range", "7+"),
            ("Excluded Goals", "0"), ("Excluded Goals", "4"),
            ("Excluded Goals - Away", "2"),
            ("Odd/Even", "Even"), ("Odd/Even", "Odd"),
            ("Both Halves Under X.5", "No"),
        ]
        for market, outcome in banned:
            self.assertTrue(is_under_direction(market, outcome),
                            (market, outcome))
        for market, outcome in lawful:
            self.assertFalse(is_under_direction(market, outcome),
                             (market, outcome))
        self.assertTrue(is_under_direction(
            "Both Halves Under X.5", "Yes"))
        # Arbiter and validator copies carry the same shapes, so an
        # Oracle pick in a banned exact-count shape cannot ship.
        from arbiter_card import is_banned_leg
        import validate_board
        for market, outcome in banned:
            self.assertTrue(is_banned_leg(
                {"market_name": market, "outcome": outcome}),
                (market, outcome))
            self.assertTrue(validate_board.is_under(
                {"market": market, "outcome": outcome}),
                (market, outcome))
        for market, outcome in lawful:
            self.assertFalse(is_banned_leg(
                {"market_name": market, "outcome": outcome}),
                (market, outcome))
            self.assertFalse(validate_board.is_under(
                {"market": market, "outcome": outcome}),
                (market, outcome))


class TestManifestGridPredicateScope(unittest.TestCase):
    def setUp(self):
        self.grid, _ = sg.dc_grid(1.8, 1.1)

    def test_home_exact_and_excluded_tail(self):
        home = price_grid_market(
            self.grid, "exact_goals", "2",
            market_name="Home Team Exact Goals")
        manual = sum(self.grid[2][a] for a in range(len(self.grid[2])))
        self.assertAlmostEqual(home["p_win"], manual, places=12)
        self.assertEqual(home["p_push"], 0.0)
        excluded = price_grid_market(
            self.grid, "excluded_number_of_goals", "5+",
            market_name="Excluded Goals")
        dist = sg.goal_count_distribution(self.grid, "Excluded Goals")
        self.assertAlmostEqual(
            excluded["p_win"],
            sum(p for k, p in dist.items() if k <= 4), places=12)

    def test_half_variant_needs_half_basis(self):
        self.assertIsNone(price_grid_market(
            self.grid, "exact_goals", "0",
            market_name="1st Half - Exact Goals"))
        priced = price_grid_market(
            self.grid, "exact_goals", "0",
            market_name="1st Half - Exact Goals", h1_share=0.45)
        self.assertIsNotNone(priced)
        self.assertGreater(priced["p_win"], 0.0)
        self.assertAlmostEqual(
            priced["p_win"] + priced["p_loss"], 1.0, places=12)


class TestStoryArms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = _event()
        cls.verdict = ss._select_fixture_impl(cls.event, {}, {}, {})
        cls.legs = cls.verdict.get("legs") or []
        cls.ens = cls.verdict.get("evaluated_not_selected") or []

    def _leg(self, market, outcome):
        return next((l for l in self.legs
                     if l.get("market_name") == market
                     and l.get("outcome") == outcome), None)

    def test_every_variant_outcome_priced_or_banned(self):
        shadow_priced = [r for r in
                         self.verdict.get("shadow_market_rows") or []
                         if r.get("p") is not None]
        manifest = build_manifest(
            self.event, priced_legs=self.legs + shadow_priced,
            evaluated_legs=self.ens)
        rows = [r for r in manifest["rows"]
                if r["family"] in ("goal_bounds",
                                   "excluded_number_of_goals",
                                   "exact_goals", "odd_even")]
        self.assertTrue(rows)
        unmodeled = [r for r in rows
                     if r["disposition"] == "market_unmodeled"]
        self.assertEqual(unmodeled, [])
        by_disp = {}
        for row in rows:
            by_disp[row["disposition"]] = \
                by_disp.get(row["disposition"], 0) + 1
        self.assertGreater(by_disp.get("priced_selectable", 0), 0)
        self.assertGreater(by_disp.get("priced_shadow", 0), 0)
        self.assertGreater(by_disp.get("banned_direction", 0), 0)

    def test_selectable_variants_eligible_shadow_never(self):
        home_gb = self._leg("Goal Bounds - Home", "1-3+")
        self.assertIsNotNone(home_gb)
        self.assertTrue(home_gb["eligible"])
        self.assertEqual(home_gb["specifier"], "")
        excluded_away = self._leg("Excluded Goals - Away", "2")
        self.assertIsNotNone(excluded_away)
        self.assertTrue(excluded_away["eligible"])
        # Exact and odd or even have one canonical source, the
        # shadow verdict rows. No shadow leg enters the leg pool.
        shadow_rows = {(r.get("market"), r.get("outcome")): r
                       for r in
                       self.verdict.get("shadow_market_rows") or []}
        for market, outcome in (
                ("Exact Goals", "2"), ("Multigoals", "2-3"),
                ("Goal Range", "2-3"), ("Odd/Even", "Odd"),
                ("1st Half - Odd/Even", "Even")):
            self.assertIsNone(self._leg(market, outcome),
                              (market, outcome))
            row = shadow_rows.get((market, outcome))
            self.assertIsNotNone(row, (market, outcome))
            self.assertIsNotNone(row.get("p"), (market, outcome))
            self.assertFalse(row["selectable"], (market, outcome))
            self.assertEqual(row["track"], "shadow",
                             (market, outcome))
        exact = shadow_rows[("Exact Goals", "2")]
        self.assertEqual(exact["specifier"],
                         "variant=sr:exact_goals:6+")
        selection = self.verdict.get("selection") or {}
        self.assertNotIn(selection.get("market_name"),
                         {"Exact Goals", "Multigoals", "Goal Range",
                          "Odd/Even"})

    def test_banned_outcomes_recorded_not_legs(self):
        leg_keys = {(l.get("market_name"), l.get("outcome"))
                    for l in self.legs}
        ens_keys = {(l.get("market_name") or l.get("market"),
                     l.get("outcome")) for l in self.ens}
        for key in (("Goal Bounds", "1-2"), ("Goal Bounds", "0-2"),
                    ("Excluded Goals", "5+")):
            self.assertNotIn(key, leg_keys)
            self.assertIn(key, ens_keys)
        # Banned shadow shapes are banned shadow rows, never legs
        # and never evaluated story records from a second source.
        shadow_banned = {(r.get("market"), r.get("outcome"))
                         for r in
                         self.verdict.get("shadow_market_rows") or []
                         if r.get("banned_direction")}
        for key in (("Exact Goals", "0"), ("Multigoals", "No goal"),
                    ("Goal Range", "0-1")):
            self.assertNotIn(key, leg_keys)
            self.assertIn(key, shadow_banned)
        # Lawful 0-anchored wide range and exact outcomes now price.
        self.assertIsNotNone(self._leg("Goal Bounds", "0-3"))
        self.assertIsNotNone(self._leg("Goal Bounds", "2"))
        self.assertIsNotNone(self._leg("Excluded Goals", "0"))
        self.assertIsNotNone(self._leg("Excluded Goals", "4"))


if __name__ == "__main__":
    unittest.main()
