"""Peter directive 16 Dec 2026 19:48 WAT: every fixture analysed one
by one; market selected from all offered markets that the story
narrative (repeated patterns, trends, expected outcome) strongly
supports. Acceptance pinned here: offered/priced/selectable/
story-aligned counts with record-only reasons, story pattern shown,
calibrated confidence, value fall-through inside the leading story
only (shadow until tomorrow board proof), clean sheet selectable.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import story_selector as ss


def _event():
    return {
        "eventId": "e1", "home": "Home", "away": "Away",
        "odds": {"markets": [
            {"name": "1X2", "status": 0,
             "outcomes": {"Home": 1.8, "Draw": 3.4, "Away": 4.2}},
            {"name": "Over/Under", "status": 0,
             "outcomes": {"Over 2.5": 1.9, "Under 2.5": 1.9}},
            {"name": "GG/NG", "status": 0,
             "outcomes": {"Yes": 1.8, "No": 2.0}},
            {"name": "Home Team Clean Sheet", "status": 0,
             "outcomes": {"Yes": 2.4, "No": 1.5}},
            {"name": "Anytime Goalscorer", "status": 0,
             "outcomes": {"Player A": 2.5, "Player B": 3.0}},
            {"name": "Mystery Market XYZ", "status": 0,
             "outcomes": {"Yes": 2.0, "No": 1.8}},
            {"name": "Suspended", "status": 1,
             "outcomes": {"Yes": 2.0}},
        ]},
    }


class TestCoverageCounts(unittest.TestCase):
    def test_every_offered_market_accounted(self):
        legs = [
            {"story": "GOALS", "market": "Over/Under", "eligible": True},
            {"story": "BTTS", "market": "BTTS", "eligible": True},
            {"story": "CLEAN_SHEET", "market": "Clean Sheet",
             "eligible": True},
        ]
        ens = [{"story": "GOALS", "market": "Over/Under",
                "direction": "under", "eligible": False}]
        cov = ss.market_coverage_counts(_event(), legs, ens)
        self.assertEqual(cov["offered_markets"], 6)
        self.assertEqual(cov["offered_outcomes"], 13)
        self.assertEqual(cov["priced_legs"], 4)
        self.assertEqual(cov["selectable_legs"], 3)
        self.assertEqual(cov["story_aligned_legs"], 3)
        self.assertEqual(cov["record_only_markets"], 2)
        reasons = " ".join(cov["record_only_reasons"].values())
        self.assertIn("player", reasons)
        self.assertIn("unmapped", reasons)
        # Selectable-family markets with no priced leg are a named gap,
        # never silently counted as priced.
        self.assertIn("1x2", cov["unpriced_selectable_families"])


class TestStoryPatternAndFallthrough(unittest.TestCase):
    def test_pattern_names_signals_and_central(self):
        scores = {"GOALS": {"score": 0.4, "strength": 0.8,
                            "consistency": 0.5,
                            "signals": {"combined_mu": 1.2,
                                        "shot_pace": 1.1}}}
        text = ss.story_pattern_text("GOALS", scores,
                                     {"mu_total": 3.1, "mu_home": 1.9,
                                      "mu_away": 1.2, "mu_corners": 10.4})
        self.assertIn("GOALS", text)
        self.assertIn("combined_mu", text)
        self.assertIn("3.10", text)

    def test_fallthrough_stays_in_leading_story(self):
        legs = [
            {"story": "GOALS", "market": "Over/Under", "line": 2.5,
             "odds": 1.9, "eligible": True, "delta_p": 0.02,
             "ev": 0.01, "final_p": 0.60,
             "score": {"combined": 70, "confidence_adj": 0.55}},
            {"story": "GOALS", "market": "Asian Total", "line": 2.75,
             "odds": 2.1, "eligible": True, "delta_p": 0.09,
             "ev": 0.12, "final_p": 0.62,
             "score": {"combined": 68, "confidence_adj": 0.57}},
            {"story": "CORNERS", "market": "Corners - Over/Under",
             "line": 6.5, "odds": 1.7, "eligible": True,
             "delta_p": 0.20, "ev": 0.30, "final_p": 0.70,
             "score": {"combined": 80, "confidence_adj": 0.65}},
            {"story": "GOALS", "market": "Over/Under", "line": 3.5,
             "odds": 3.0, "eligible": False, "delta_p": 0.30,
             "ev": 0.40, "final_p": 0.50, "score": {}},
        ]
        shadow = ss.value_fallthrough_shadow(legs, ["GOALS", "CORNERS"],
                                             legs[0])
        self.assertEqual(shadow["story"], "GOALS")
        self.assertEqual(shadow["market"], "Asian Total")
        self.assertTrue(shadow["differs_from_selection"])
        self.assertEqual(shadow["calibrated_confidence"], 0.57)
        self.assertEqual(shadow["mode"], "shadow")


class TestCleanSheetSelectable(unittest.TestCase):
    def test_clean_sheet_story_scored(self):
        feats = {"counts": {"corners": {"home": 5, "away": 5},
                            "shots": {"home": 12, "away": 10}}}
        central = {"mu_total": 2.6, "mu_home": 1.8, "mu_away": 0.8,
                   "mu_corners": 10.0, "goal_diff": 1.0}
        grid, _ = ss.dc_grid(1.8, 0.8)
        half = ss.half_probs_from_tensor(ss.half_tensor(grid))
        scores = ss.story_scores(feats, central, grid, half)
        self.assertIn("CLEAN_SHEET", scores)
        self.assertIsNotNone(scores["CLEAN_SHEET"]["score"])


if __name__ == "__main__":
    unittest.main()


class TestWinToNilAndBoardCounts(unittest.TestCase):
    def test_win_to_nil_indexed_and_priced(self):
        ev = _event()
        ev["odds"]["markets"].append(
            {"name": "Home Team Win To Nil", "status": 0,
             "outcomes": {"Yes": 3.1, "No": 1.33}})
        idx = ss.index_inventory(ev)
        self.assertIn("home", idx.get("win_to_nil") or {})

    def test_summarise_board_coverage(self):
        verdicts = [
            {"story": "GOALS", "market_coverage": {
                "offered_markets": 59, "offered_outcomes": 235,
                "priced_legs": 26, "selectable_legs": 22,
                "story_aligned_legs": 22, "record_only_markets": 20}},
            {"story": "BTTS", "market_coverage": {
                "offered_markets": 41, "offered_outcomes": 165,
                "priced_legs": 20, "selectable_legs": 18,
                "story_aligned_legs": 18, "record_only_markets": 15}},
        ]
        cov = ss.summarise_board(verdicts)["market_coverage"]
        self.assertEqual(cov["offered_outcomes_total"], 400)
        self.assertEqual(cov["priced_legs_total"], 46)
        self.assertEqual(cov["median_offered_markets"], 50)


class TestCandidateLogCounts(unittest.TestCase):
    def test_rows_classified_with_reasons(self):
        import candidate_log as cl
        rows, _extra = cl.build_rows([_event()], [], [], "2026-12-16")
        by_market = {r["market"]: r for r in rows}
        self.assertEqual(
            by_market["Anytime Goalscorer"]["register_stage"],
            "record_only")
        self.assertIn("player",
                      by_market["Anytime Goalscorer"]["record_reason"])
        summary = cl.summarise(rows)
        self.assertEqual(summary["offered_rows"], 13)
        self.assertEqual(summary["record_only_rows"], 4)
        self.assertIn("selectable_rows", summary)
        self.assertIn("story_aligned_rows", summary)


class TestGgNoNeverCandidate(unittest.TestCase):
    def test_gg_no_is_banned_direction(self):
        import goat_scoring as gs
        self.assertTrue(gs._is_under_candidate(
            {"market": "GG/NG", "outcome": "No", "family": "btts"}))
        self.assertFalse(gs._is_under_candidate(
            {"market": "GG/NG", "outcome": "Yes", "family": "btts"}))


class TestCleanSheetDirection(unittest.TestCase):
    def _scores(self, lh, la):
        feats = {"counts": {"corners": {"home": 5, "away": 5},
                            "shots": {"home": 12, "away": 10}}}
        central = {"mu_total": lh + la, "mu_home": lh, "mu_away": la,
                   "mu_corners": 10.0, "goal_diff": lh - la}
        grid, _ = ss.dc_grid(lh, la)
        half = ss.half_probs_from_tensor(ss.half_tensor(grid))
        return ss.story_scores(feats, central, grid, half)

    def test_shootout_does_not_lead_clean_sheet(self):
        scores = self._scores(2.0, 1.9)
        order = ss.arbitrate(scores, {})
        self.assertNotIn(order[0], ("CLEAN_SHEET", "WIN_TO_NIL"))

    def test_strong_favourite_clean_sheet_scores_higher(self):
        shootout = self._scores(2.0, 1.9)["CLEAN_SHEET"]["score"]
        favourite = self._scores(2.4, 0.5)["CLEAN_SHEET"]["score"]
        self.assertGreater(favourite, shootout)
