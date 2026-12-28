"""Lane 4396 tests: goal-only combos selectable, rest named."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goal_combo_selectable as gcs


def row(**kw):
    base = {"family": "combos", "market": "1X2 & Both Teams Score",
            "specifier": "", "outcome": "Home & Yes", "odds": 3.2,
            "prob": 0.31, "joint_basis": "half_tensor"}
    base.update(kw)
    return base


class GoalComboSelectableTest(unittest.TestCase):
    def test_goal_only_and_selectable(self):
        out = gcs.selectable_rows([row()])
        self.assertTrue(out[0]["selectable"])
        self.assertEqual(out[0]["shape"], "goal_only_and")
        self.assertEqual(out[0]["proof_bar"], "combos")

    def test_goal_only_or_selectable_no_devig(self):
        out = gcs.selectable_rows([row(
            market="Home Team Or Over 2.5", outcome="Yes",
            joint_basis="score_grid")])
        self.assertTrue(out[0]["selectable"])
        self.assertNotIn("devig_prob", out[0])

    def test_banned_component_never_selectable(self):
        for r in (row(outcome="Home & No"),
                  row(market="Home Team Or Under 2.5", outcome="Yes")):
            out = gcs.selectable_rows([r])
            self.assertFalse(out[0]["selectable"])
            self.assertEqual(out[0]["refusal"], "banned_direction")

    def test_product_and_interval_refused(self):
        for basis in ("product_of_marginals", "frechet_interval", None):
            out = gcs.selectable_rows([row(joint_basis=basis)])
            self.assertFalse(out[0]["selectable"])
            self.assertEqual(out[0]["refusal"], "joint_basis_unproven")

    def test_later_shapes_refused_by_name(self):
        cases = [
            (row(market="Smart Combo", outcome="Home / GG"),
             "smart_combo_later_slice"),
            (row(market="Result & Corners Over", outcome="Home & Over"),
             "count_combo_later_slice"),
            (row(market="Player To Score & Result", outcome="Yes"),
             "player_combo_later_slice"),
        ]
        for r, reason in cases:
            out = gcs.selectable_rows([r])
            self.assertFalse(out[0]["selectable"])
            self.assertEqual(out[0]["refusal"], reason)

    def test_census_offered_equals_considered(self):
        rows = [row(), row(prob=None), row(odds=1.0),
                row(family="specials"), row(market="")]
        out = gcs.selectable_rows(rows)
        self.assertEqual(len(out), len(rows))
        self.assertTrue(all(r["selectable"] or r["refusal"]
                            for r in out))


if __name__ == "__main__":
    unittest.main()
