"""Exact pricing arms for halves, result-and-totals and combos.

Settlement is proved on named half-score cells before any board
replay. A variant with uncertain settlement returns None. Shadow
combos are priced for proof and stay ineligible for selection.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import market_pricing_arms as arms  # noqa: E402
import market_manifest as mm
import market_register as mr  # noqa: E402
import story_selector as ss  # noqa: E402


# Cells are (home first half, away first half, home second half,
# away second half). Weights sum to one.
TENSOR = {
    (1, 0, 1, 1): 0.30,  # HT home, 2H draw, FT home 2-1, BTTS
    (0, 0, 0, 0): 0.20,  # all draw, no goals
    (0, 1, 2, 0): 0.25,  # HT away, 2H home, FT home 2-1, BTTS
    (2, 1, 0, 1): 0.25,  # HT home, 2H away, FT draw 2-2, BTTS
}


def price(market, outcome, specifier="", desc=""):
    return arms.price_exact_outcome(
        TENSOR, market, outcome, specifier=specifier, desc=desc)


class SettlementPredicateTest(unittest.TestCase):
    def test_half_result_dnb_and_double_chance(self):
        self.assertAlmostEqual(
            price("1st Half - 1X2", "Home")["p_win"], 0.55)
        self.assertAlmostEqual(
            price("2nd Half - 1X2", "Draw")["p_win"], 0.50)
        dnb = price("1st Half - Draw No Bet", "Home")
        self.assertAlmostEqual(dnb["p_win"], 0.55)
        self.assertAlmostEqual(dnb["p_push"], 0.20)
        self.assertAlmostEqual(dnb["p_loss"], 0.25)
        self.assertAlmostEqual(
            price("1st Half - Double Chance", "Home or Draw")["p_win"],
            0.75)
        self.assertAlmostEqual(
            price("2nd Half - Double Chance", "Draw or Away")["p_win"],
            0.75)

    def test_half_totals_integer_push_and_quarter_half_settlement(self):
        over_one = price("1st Half - Over/Under", "Over 1",
                         "total=1")
        self.assertAlmostEqual(over_one["p_win"], 0.25)
        self.assertAlmostEqual(over_one["p_push"], 0.55)
        self.assertAlmostEqual(over_one["p_loss"], 0.20)
        over_quarter = price("2nd Half - Total", "Over 1.25",
                             "total=1.25")
        # Second-half totals are 2, 0, 2 and 1. Quarter line is
        # half Over 1 and half Over 1.5: win, loss, win, half loss.
        self.assertAlmostEqual(over_quarter["p_win"], 0.55)
        self.assertAlmostEqual(over_quarter["p_half_loss"], 0.25)
        self.assertAlmostEqual(over_quarter["p_loss"], 0.20)
        self.assertAlmostEqual(sum(
            over_quarter[k] for k in (
                "p_win", "p_half_win", "p_push", "p_half_loss",
                "p_loss")), 1.0)

    def test_highest_scoring_half_and_team_variants(self):
        self.assertAlmostEqual(
            price("Highest Scoring Half", "1st half")["p_win"], 0.25)
        self.assertAlmostEqual(
            price("Highest Scoring Half", "2nd half")["p_win"], 0.55)
        self.assertAlmostEqual(
            price("Highest Scoring Half", "Equal")["p_win"], 0.20)
        self.assertAlmostEqual(
            price("Home Highest Scoring Half", "1st half")["p_win"],
            0.25)
        self.assertAlmostEqual(
            price("Away Highest Scoring Half", "Equal")["p_win"], 0.45)

    def test_result_and_totals_all_result_sides_and_lines(self):
        self.assertAlmostEqual(
            price("1X2 & Over/Under", "Draw & Over 3.5",
                  "total=3.5")["p_win"], 0.25)
        self.assertAlmostEqual(
            price("1X2 & Over/Under", "Home & Over 7.5",
                  "total=7.5")["p_win"], 0.0)
        self.assertAlmostEqual(
            price("Double Chance & Total", "Home/Draw & Over 2.5",
                  "total=2.5")["p_win"], 0.80)
        self.assertAlmostEqual(
            price("Over/Under & GG/NG", "Over 2.5 & Yes",
                  "total=2.5")["p_win"], 0.80)

    def test_half_scoped_combos_use_half_not_full_time(self):
        # HT double chance plus first-half total, proved by the
        # imported settlement rule for this exact market name.
        self.assertAlmostEqual(
            price("HT DC and Over/Under", "Home/Draw & Over 1.5",
                  "total=1.5")["p_win"], 0.25)
        self.assertAlmostEqual(
            price("2nd Half DC and Over/Under",
                  "Home/Draw & Over 1.5", "total=1.5")["p_win"], 0.55)
        self.assertAlmostEqual(
            price("1st Half - 1X2 & Total", "Away & Over 0.5",
                  "total=0.5")["p_win"], 0.25)
        self.assertAlmostEqual(
            price("2nd Half - 1X2 & Total", "Home & Over 1.5",
                  "total=1.5")["p_win"], 0.25)

    def test_or_markets_and_banned_complements(self):
        self.assertAlmostEqual(
            price("Home Team Or Over X.5", "Yes", "total=2.5",
                  "Home Team or Over 2.5")["p_win"], 0.80)
        self.assertAlmostEqual(
            price("Home Team Or Over X.5", "No", "total=2.5",
                  "Home Team or Over 2.5")["p_win"], 0.20)
        self.assertTrue(mr.is_under_direction(
            "Home Team Or Over X.5", "No", "result_and_totals"))
        self.assertAlmostEqual(
            price("Away Team Or GG/NG", "Yes")["p_win"], 0.80)
        self.assertTrue(mr.is_under_direction(
            "Away Team Or GG/NG", "No", "result_and_totals"))

    def test_shadow_combo_semantics(self):
        self.assertAlmostEqual(
            price("1X2 & GG/NG", "Draw & yes")["p_win"], 0.25)
        self.assertAlmostEqual(
            price("Double Chance & GG/NG", "Home/Draw & Yes")["p_win"],
            0.80)
        self.assertAlmostEqual(
            price("1st Half - 1X2 & GG/NG", "Home & yes")["p_win"],
            0.25)
        self.assertAlmostEqual(
            price("2nd Half - DC & GG/NG", "Draw/Away & Yes")["p_win"],
            0.30)
        # Full-time double chance and first-half BTTS are different
        # scopes. Only the 2-2 cell satisfies both parts here.
        self.assertAlmostEqual(
            price("DC & 1st Half Both Teams Score",
                  "Draw/Away & Yes")["p_win"], 0.25)
        self.assertAlmostEqual(
            price("DC & 2nd Half Both Teams Score",
                  "Home/Draw & Yes")["p_win"], 0.30)

    def test_uncertain_or_mismatched_identity_returns_none(self):
        # 1st H Res Or Match Res is proved by the payload
        # marketGuide for Sportradar market 1179 and priced in
        # test_1st_h_res_or_match_res_20261224. A specifier on
        # that identity stays unproved.
        self.assertIsNone(price("1st H Res Or Match Res", "Home",
                                "total=1.5"))
        self.assertIsNone(price(
            "1X2 & Over/Under", "Home & Over 2.5", "total=3.5"))
        self.assertIsNone(price(
            "Home Team Or Over X.5", "Yes", "total=2.5",
            "Home Team or Over 3.5"))
        self.assertIsNone(price("1st Half - Over/Under", "Over 1.5",
                                "total=2.5"))
        self.assertIsNone(price("Nonsense", "Yes"))


def _event():
    def market(mid, name, outcomes, specifier="", desc=""):
        return {"id": mid, "name": name, "desc": desc or name,
                "specifier": specifier, "status": 0,
                "outcomes": outcomes}

    return {"eventId": "sr:match:pricing-a", "home": "H", "away": "A",
            "odds": {"markets": [
                market("1", "1X2", {"Home": 2.0, "Draw": 3.2,
                                    "Away": 3.6}),
                market("2", "Over/Under", {"Over 2.5": 2.0,
                                           "Under 2.5": 1.85},
                       "total=2.5"),
                market("3", "1st Half - 1X2",
                       {"Home": 2.4, "Draw": 2.1, "Away": 3.8}),
                market("4", "1st Half - Draw No Bet",
                       {"Home": 1.7, "Away": 2.1}),
                market("5", "Highest Scoring Half",
                       {"1st half": 2.8, "2nd half": 2.0,
                        "Equal": 3.4}),
                market("6", "1st Half - Over/Under",
                       {"Over 1": 2.6, "Under 1": 1.5}, "total=1"),
                market("7", "1X2 & Over/Under", {
                    "Home & Over 2.5": 3.0, "Draw & Over 2.5": 8.0,
                    "Away & Over 2.5": 9.0, "Home & Under 2.5": 3.2,
                    "Draw & Under 2.5": 4.0, "Away & Under 2.5": 5.0},
                    "total=2.5"),
                market("8", "1X2 & Over/Under", {
                    "Home & Over 3.5": 5.0, "Draw & Over 3.5": 12.0,
                    "Away & Over 3.5": 14.0, "Home & Under 3.5": 2.2,
                    "Draw & Under 3.5": 3.0, "Away & Under 3.5": 3.4},
                    "total=3.5"),
                market("9", "Double Chance & Total", {
                    "Home/Draw & Over 2.5": 2.2,
                    "Home/Away & Over 2.5": 2.1,
                    "Draw/Away & Over 2.5": 3.0,
                    "Home/Draw & Under 2.5": 2.4,
                    "Home/Away & Under 2.5": 2.6,
                    "Draw/Away & Under 2.5": 2.0}, "total=2.5"),
                market("10", "HT DC and Over/Under", {
                    "Home/Draw & Over 1.5": 3.4,
                    "Home/Away & Over 1.5": 3.1,
                    "Draw/Away & Over 1.5": 4.2,
                    "Home/Draw & Under 1.5": 1.8,
                    "Home/Away & Under 1.5": 1.9,
                    "Draw/Away & Under 1.5": 1.6}, "total=1.5"),
                market("11", "Over/Under & GG/NG", {
                    "Over 2.5 & Yes": 2.4, "Over 2.5 & No": 5.0,
                    "Under 2.5 & Yes": 4.0, "Under 2.5 & No": 3.0},
                    "total=2.5"),
                market("12", "Home Team Or GG/NG",
                       {"Yes": 1.4, "No": 2.9}),
                market("13", "1X2 & GG/NG", {
                    "Home & yes": 2.8, "Draw & yes": 7.0,
                    "Away & yes": 8.0, "Home & No": 3.4,
                    "Draw & No": 4.2, "Away & No": 4.8}),
                market("14", "1st H Res Or Match Res",
                       {"Home": 1.5, "Draw": 2.4, "Away": 4.0}),
            ]}}


class BuildLegsIntegrationTest(unittest.TestCase):
    def _build(self):
        event = _event()
        idx = ss.index_inventory(event)
        grid, _ = ss.dc_grid(1.6, 1.1)
        tensor = ss.half_tensor(grid, 0.45)
        half = ss.half_probs_from_tensor(tensor)
        central = {"mu_total": 2.7, "mu_home": 1.6, "mu_away": 1.1,
                   "goal_diff": 0.5}
        feats = {"counts": {"corners": {
            "home": 5.5, "away": 4.5, "n_home": 10, "n_away": 10}}}
        legs, ens, _notes = ss.build_legs(
            event, feats, central, grid, half, idx,
            {"1x2_fair": [0.48, 0.28, 0.24]}, half_tensor=tensor)
        return legs, ens

    def test_exact_identities_priced_and_shadow_not_selectable(self):
        legs, ens = self._build()
        by_identity = {
            (leg.get("market_name"), leg.get("specifier"),
             leg.get("outcome")): leg for leg in legs}
        for identity in (
                ("1st Half - 1X2", "", "Draw"),
                ("1st Half - Draw No Bet", "", "Away"),
                ("Highest Scoring Half", "", "Equal"),
                ("1st Half - Over/Under", "total=1", "Over 1"),
                ("1X2 & Over/Under", "total=2.5", "Draw & Over 2.5"),
                ("1X2 & Over/Under", "total=3.5", "Draw & Over 3.5"),
                ("Double Chance & Total", "total=2.5",
                 "Draw/Away & Over 2.5"),
                ("HT DC and Over/Under", "total=1.5",
                 "Draw/Away & Over 1.5"),
                ("Over/Under & GG/NG", "total=2.5", "Over 2.5 & Yes"),
                ("Home Team Or GG/NG", "", "Yes")):
            self.assertIn(identity, by_identity)
            self.assertTrue(by_identity[identity]["eligible"], identity)
        shadow = by_identity[("1X2 & GG/NG", "", "Draw & yes")]
        self.assertFalse(shadow["eligible"])
        self.assertTrue(shadow["shadow"])
        self.assertEqual(shadow["family"], "combos")
        self.assertFalse(ss._leg_selectable(shadow))

        # Double-chance total outcomes overlap. Fair probabilities
        # sum to two, not one.
        dc_total = [leg for leg in legs
                    if leg.get("market_name") == "Double Chance & Total"
                    and leg.get("outcome", "").endswith("& Over 2.5")]
        self.assertEqual(len(dc_total), 3)
        # The three Over outcomes are only half of the six-outcome
        # overlapping book. Their fair mass is P(total over) x 2.
        self.assertGreater(sum(leg["p_fair"] for leg in dc_total), 0.8)

        banned = {(row.get("market_name"), row.get("specifier"),
                   row.get("outcome")) for row in ens}
        self.assertIn(("Home Team Or GG/NG", "", "No"), banned)
        self.assertIn(("1X2 & GG/NG", "", "Home & No"), banned)
        self.assertIn(("1st H Res Or Match Res", "", "Home"),
                      by_identity)
        self.assertTrue(by_identity[
            ("1st H Res Or Match Res", "", "Home")]["eligible"])

        manifest = mm.build_manifest(_event(), legs, ens)
        states = {(row.get("market"), row.get("specifier"),
                   row.get("outcome")): row.get("disposition")
                  for row in manifest["rows"]}
        self.assertEqual(
            states[("1X2 & GG/NG", "", "Draw & yes")], "priced_shadow")
        self.assertEqual(
            states[("Home Team Or GG/NG", "", "No")],
            "banned_direction")
        self.assertEqual(
            states[("1st Half - 1X2", "", "Draw")],
            "priced_selectable")
        self.assertEqual(
            states[("1st H Res Or Match Res", "", "Home")],
            "priced_selectable")


if __name__ == "__main__":
    unittest.main()
