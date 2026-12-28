"""Lane 4401 tests: Smart Combo one predicate, joint pricing."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import smart_combo as sc

# Joint grid, rows home goals, columns away goals. Mass sums to 1.
GRID = [[0.10, 0.10, 0.05],
        [0.15, 0.20, 0.10],
        [0.10, 0.10, 0.10]]


def row(**kw):
    base = {"family": "combos", "market": "Smart Combo",
            "specifier": "total=1.5", "outcome": "Home / Over 1.5 / GG",
            "odds": 3.4, "grid": GRID}
    base.update(kw)
    return base


class SmartComboTest(unittest.TestCase):
    def test_joint_price_is_cell_sum_not_product(self):
        # Home and over 1.5 and GG wins only at 2:1 in this grid.
        out = sc.selectable_rows([row()])
        self.assertTrue(out[0]["selectable"])
        self.assertAlmostEqual(out[0]["prob"], 0.10)
        self.assertEqual(out[0]["joint_basis"], "score_grid")
        self.assertNotIn("devig_prob", out[0])

    def test_predicate_is_settlement_truth(self):
        self.assertTrue(sc.smart_combo_wins(
            "Home / Over 1.5 / GG", 2, 1))
        self.assertFalse(sc.smart_combo_wins(
            "Home / Over 1.5 / GG", 1, 0))
        self.assertFalse(sc.smart_combo_wins(
            "Home / Over 1.5 / GG", 2, 0))

    def test_double_chance_token_survives_slash_split(self):
        self.assertTrue(sc.smart_combo_wins(
            "Home/Draw / Over 1.5", 1, 1))
        self.assertFalse(sc.smart_combo_wins(
            "Home/Draw / Over 1.5", 0, 2))
        out = sc.selectable_rows([row(outcome="1X / GG")])
        self.assertTrue(out[0]["selectable"])

    def test_unknown_token_named_unpriced_never_partial(self):
        for outcome in ("Home / Corners Over 8.5", "Home / Player To Score",
                        "Home / Over 1.5 / Penalty"):
            out = sc.selectable_rows([row(outcome=outcome)])
            self.assertFalse(out[0]["selectable"], outcome)
            self.assertEqual(out[0]["refusal"],
                             "smart_combo_token_unproven", outcome)
            self.assertIsNone(out[0]["prob"], outcome)

    def test_banned_part_priced_for_census_never_selectable(self):
        for outcome in ("Home / Under 3.5", "Draw / NG", "Away / No"):
            out = sc.selectable_rows([row(outcome=outcome)])
            self.assertFalse(out[0]["selectable"], outcome)
            self.assertEqual(out[0]["refusal"], "banned_direction",
                             outcome)
            self.assertIsNotNone(out[0]["prob"], outcome)

    def test_half_scope_needs_matching_half_grid(self):
        out = sc.selectable_rows([row(market="1st Half Smart Combo")])
        self.assertFalse(out[0]["selectable"])
        self.assertEqual(out[0]["refusal"], "half_grid_missing")
        out = sc.selectable_rows([row(
            market="1st Half Smart Combo", grid=None, half_grid=GRID)])
        self.assertTrue(out[0]["selectable"])
        self.assertEqual(out[0]["scope"], "h1")

    def test_bad_grid_and_bad_triple_refuse_by_name(self):
        cases = [
            (row(grid=[[0.5]]), "grid_mass_unproven"),
            (row(grid=None), "grid_missing"),
            (row(specifier=None), "identity_incomplete"),
            (row(odds=1.0), "odds_unproven"),
            (row(market="Result & Total"), "not_smart_combo"),
            (row(family="corners"), "family_not_combos"),
        ]
        for r, reason in cases:
            out = sc.selectable_rows([r])
            self.assertFalse(out[0]["selectable"], reason)
            self.assertEqual(out[0]["refusal"], reason)

    def test_census_offered_equals_considered(self):
        rows = [row(), row(outcome="Home / Under 3.5"),
                row(outcome="Home / Corners Over 8.5"), row(grid=None)]
        out = sc.selectable_rows(rows)
        self.assertEqual(len(out), len(rows))
        self.assertEqual([r["outcome"] for r in out],
                         [r["outcome"] for r in rows])
        self.assertEqual(sum(1 for r in out if r["selectable"]), 1)


if __name__ == "__main__":
    unittest.main()
