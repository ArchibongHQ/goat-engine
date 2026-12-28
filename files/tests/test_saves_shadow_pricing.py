"""Tests for saves shadow pricing. Shadow only: nothing is selectable."""

import unittest

from saves_shadow_pricing import price_saves_rows

BASE = dict(
    goalkeeper_name="Alfonso Pastor",
    goalkeeper_state="starter",
    team_saves_for_rate=3.0,
    sample_matches=5,
    league_mean=2.01,
)


def row(outcome, market="Player Saves", specifier="playerprops:1", odds=1.43):
    return {"market_name": market, "specifier": specifier,
            "outcome": outcome, "odds": odds}


class SavesShadowTests(unittest.TestCase):
    def test_offered_equals_considered_and_nothing_selectable(self):
        rows = [row("Alfonso Pastor (Maritimo) 3+"),
                row("Yes", market="Each GK 1+ Save in Each Half"),
                row("Alfonso Pastor", market="H2H Player Saves"),
                row("Something Else")]
        out = price_saves_rows(rows, **BASE)
        self.assertEqual(len(out), len(rows))
        self.assertTrue(all(r["selectable"] is False for r in out))
        for r, src in zip(out, rows):
            self.assertEqual(r["market_name"], src["market_name"])
            self.assertEqual(r["specifier"], src["specifier"])
            self.assertEqual(r["outcome"], src["outcome"])

    def test_player_saves_priced_in_open_interval(self):
        out = price_saves_rows([row("Alfonso Pastor (Maritimo) 3+")], **BASE)
        self.assertEqual(out[0]["status"], "priced_shadow")
        self.assertGreater(out[0]["probability"], 0.0)
        self.assertLess(out[0]["probability"], 1.0)
        self.assertFalse(out[0]["selectable"])

    def test_higher_line_lower_probability(self):
        out = price_saves_rows([row("Alfonso Pastor (Maritimo) 2+"),
                                row("Alfonso Pastor (Maritimo) 5+")], **BASE)
        self.assertGreater(out[0]["probability"], out[1]["probability"])

    def test_goalkeeper_mismatch_refused_by_name(self):
        out = price_saves_rows([row("Other Keeper (Maritimo) 3+")], **BASE)
        self.assertEqual(out[0]["status"], "refused")
        self.assertEqual(out[0]["reason"], "goalkeeper_identity_mismatch")
        self.assertIsNone(out[0]["probability"])

    def test_goalkeeper_change_quarantines(self):
        kw = dict(BASE, goalkeeper_state="changed")
        out = price_saves_rows([row("Alfonso Pastor (Maritimo) 3+")], **kw)
        self.assertEqual(out[0]["reason"], "goalkeeper_change_quarantine")

    def test_bench_quarantines(self):
        kw = dict(BASE, goalkeeper_state="bench")
        out = price_saves_rows([row("Alfonso Pastor (Maritimo) 3+")], **kw)
        self.assertEqual(out[0]["reason"], "goalkeeper_not_starter")

    def test_missing_rate_not_publicly_available(self):
        kw = dict(BASE, team_saves_for_rate=None)
        out = price_saves_rows([row("Alfonso Pastor (Maritimo) 3+")], **kw)
        self.assertEqual(out[0]["reason"], "not_publicly_available")

    def test_thin_sample_quarantined(self):
        kw = dict(BASE, sample_matches=3)
        out = price_saves_rows([row("Alfonso Pastor (Maritimo) 3+")], **kw)
        self.assertEqual(out[0]["reason"], "thin_sample_quarantine")

    def test_each_half_named_unpriced(self):
        out = price_saves_rows(
            [row("Yes", market="Each GK 1+ Save in Each Half")], **BASE)
        self.assertEqual(out[0]["status"], "unpriced")
        self.assertEqual(out[0]["reason"], "half_split_basis_missing")

    def test_h2h_named_unpriced_never_product(self):
        out = price_saves_rows(
            [row("Alfonso Pastor", market="H2H Player Saves")], **BASE)
        self.assertEqual(out[0]["status"], "unpriced")
        self.assertEqual(out[0]["reason"], "joint_basis_missing")

    def test_unknown_spelling_refused(self):
        out = price_saves_rows([row("Whatever", market="Saves Deluxe")], **BASE)
        self.assertEqual(out[0]["reason"], "market_spelling_unmapped")

    def test_no_odds_gate(self):
        out = price_saves_rows(
            [row("Alfonso Pastor (Maritimo) 3+", odds=9.5)], **BASE)
        self.assertEqual(out[0]["status"], "priced_shadow")


if __name__ == "__main__":
    unittest.main()
