"""F-358 Slice 5 P1 family calibration (13 Dec 2026 board audit).

Scored evidence (594 graded of 598 kicked off <=19:45 WAT):
team_totals 65-66 ROI -13.8% conf55.1 hit49.6 (Away 95/131,
Away Over1.5 20/48 ROI -15.6%); both_halves 19-15 ROI -14.4%
conf60.5 hit55.9; double_chance 14-10 ROI -20.0% conf65.6
hit58.3, evidence WEAK 25/26; draw_no_bet ROI -4.4%, evidence
WEAK 58/58 (confidence push-adjusted, gap not comparable);
Draw Or Over 2.5 19-8 ROI -11.5% conf74.4 hit70.4.

Haircuts are ranking-only (C-plus: labels/haircuts rank, never
block; probability/EV/confidence untouched).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import family_calibration as fc
import slip_builder as sb


def leg(fam, market=None, outcome=None, **kw):
    v = {"market_family": fam, "value_edge": 8.0, "raw_edge": 3.0}
    if market:
        v["market"] = market
    if outcome:
        v["outcome"] = outcome
        v["outcome_pick"] = outcome
    v.update(kw)
    return v


class PooledEvidenceTest(unittest.TestCase):
    def test_partial_pooling_formula(self):
        # gap * n/(n+100), the F-333 shrinkage already in use.
        self.assertAlmostEqual(fc.pooled_haircut(8.8, 139), 5.12, places=2)
        self.assertEqual(fc.pooled_haircut(-3.0, 500), 0.0)

    def test_combined_prior_plus_scored_no_relax(self):
        # team_totals: prior gap8.8 n139 + 13Dec gap5.5 n131 ->
        # combined gap7.20 N270 -> pooled 5.26 -> 5.3 (was 5.1).
        self.assertEqual(fc.FAMILY_HAIRCUT_PTS["team_totals"], 5.3)
        # double_chance: prior 0.9/145 + 7.3/24 -> 1.81/169 -> 1.1.
        self.assertEqual(fc.FAMILY_HAIRCUT_PTS["double_chance"], 1.1)
        # both_halves combined pools to 6.0 < existing 6.1: one
        # scored day never relaxes a haircut.
        self.assertEqual(fc.FAMILY_HAIRCUT_PTS["both_halves"], 6.1)
        # DNB gap not comparable (push-adjusted conf): keep 1.4.
        self.assertEqual(fc.FAMILY_HAIRCUT_PTS["draw_no_bet"], 1.4)
        # Untouched families keep F-333 values.
        self.assertEqual(fc.FAMILY_HAIRCUT_PTS["corners"], 12.6)
        self.assertEqual(fc.FAMILY_HAIRCUT_PTS["halves"], 6.1)

    def test_evidence_table_carries_scored_rows(self):
        ev = fc.SCORED_EVIDENCE_2026_12_13
        self.assertEqual(ev["team_totals"]["n"], 131)
        self.assertEqual(ev["away_over_1_5"]["wins"], 20)
        self.assertEqual(ev["draw_or_over_2_5"]["n"], 27)
        self.assertEqual(ev["double_chance"]["weak"], "25/26")
        self.assertEqual(ev["draw_no_bet"]["weak"], "58/58")


class AwayTeamTotalsTest(unittest.TestCase):
    def test_away_over_15_surcharge(self):
        away = leg("team_totals", "Away O/U", "Over 1.5")
        home = leg("team_totals", "Home O/U", "Over 1.5")
        self.assertAlmostEqual(sb.family_haircut_pts(away), 5.3 + 1.6)
        self.assertAlmostEqual(sb.family_haircut_pts(home), 5.3)

    def test_away_over_05_half_surcharge(self):
        away = leg("team_totals", "Away O/U", "Over 0.5")
        self.assertAlmostEqual(sb.family_haircut_pts(away), 5.3 + 0.7)

    def test_away_line_from_specifier(self):
        away = leg("team_totals", "Away O/U", "Over",
                   specifier="total=1.5")
        self.assertAlmostEqual(sb.family_haircut_pts(away), 5.3 + 1.6)


class BothHalvesDataTest(unittest.TestCase):
    def test_full_measured_data_no_surcharge(self):
        v = leg("both_halves", "Both Halves Under X.5", "No",
                both_halves_n_home=10, both_halves_n_away=10,
                both_halves_rate=0.8,
                both_halves_source="goal-timing halves (last 10)")
        self.assertAlmostEqual(sb.family_haircut_pts(v), 6.1)

    def test_missing_halves_data_max_surcharge(self):
        v = leg("both_halves", "Both Halves Under X.5", "No")
        self.assertAlmostEqual(sb.family_haircut_pts(v), 6.1 + 3.0)

    def test_thin_halves_data_shrinks_by_sample(self):
        v = leg("both_halves", "Both Halves Under X.5", "No",
                both_halves_n_home=6, both_halves_n_away=9,
                both_halves_rate=0.8, both_halves_source="x")
        # (10 - min_n) * 0.3 = 1.2
        self.assertAlmostEqual(sb.family_haircut_pts(v), 6.1 + 1.2)

    def test_below_min_n_is_missing(self):
        v = leg("both_halves", "Both Halves Under X.5", "No",
                both_halves_n_home=4, both_halves_n_away=10,
                both_halves_rate=0.8, both_halves_source="x")
        self.assertAlmostEqual(sb.family_haircut_pts(v), 6.1 + 3.0)


class WeakDcDnbTest(unittest.TestCase):
    def _weak(self, fam):
        return leg(fam, goal_verifier={
            "evidence_audit": {"verdict": "WEAKLY_SUPPORTED"}})

    def test_weak_dc_surcharge(self):
        self.assertAlmostEqual(
            sb.family_haircut_pts(self._weak("double_chance")),
            1.1 + 1.6)
        self.assertAlmostEqual(
            sb.family_haircut_pts(leg("double_chance")), 1.1)

    def test_weak_dnb_surcharge(self):
        self.assertAlmostEqual(
            sb.family_haircut_pts(self._weak("draw_no_bet")),
            1.4 + 0.8)
        self.assertAlmostEqual(
            sb.family_haircut_pts(leg("draw_no_bet")), 1.4)

    def test_supported_no_surcharge(self):
        v = leg("double_chance", goal_verifier={
            "evidence_audit": {"verdict": "SUPPORTED"}})
        self.assertAlmostEqual(sb.family_haircut_pts(v), 1.1)


class DrawOrOverTest(unittest.TestCase):
    def test_draw_or_over_pooled_plus_overconfidence(self):
        v = leg("result_and_totals", "Draw Or Over X.5", "Yes",
                specifier="total=2.5", confidence=74.4)
        # pooled 0.9 + (74.4-70)*0.15 = 0.66 -> 1.56
        self.assertAlmostEqual(sb.family_haircut_pts(v), 1.56, places=2)

    def test_draw_or_over_calm_confidence(self):
        v = leg("result_and_totals", "Draw Or Over X.5", "Yes",
                specifier="total=2.5", confidence=65.0)
        self.assertAlmostEqual(sb.family_haircut_pts(v), 0.9)

    def test_other_result_and_totals_unchanged(self):
        v = leg("result_and_totals", "Home Team Or Over X.5", "Yes",
                confidence=80.0)
        self.assertAlmostEqual(sb.family_haircut_pts(v), 0.0)


class RankingOnlyTest(unittest.TestCase):
    def test_haircut_copy_ranking_only_original_untouched(self):
        v = leg("team_totals", "Away O/U", "Over 1.5",
                confidence=46.5, raw_prob=46.5)
        c = sb.haircut_copy(v)
        self.assertAlmostEqual(c["ranking_edge"], 8.0 - 6.9)
        self.assertEqual(c["value_edge"], 8.0)
        self.assertEqual(c["confidence"], 46.5)
        self.assertNotIn("ranking_edge", v)
        self.assertAlmostEqual(c["family_haircut"]["pts"], 6.9)

    def test_breakdown_names_each_component(self):
        v = leg("both_halves", "Both Halves Under X.5", "No")
        parts = fc.haircut_breakdown(v)
        self.assertAlmostEqual(parts["base"], 6.1)
        self.assertAlmostEqual(parts["both_halves_data"], 3.0)
        self.assertAlmostEqual(parts["total"], 9.1)


if __name__ == "__main__":
    unittest.main()
