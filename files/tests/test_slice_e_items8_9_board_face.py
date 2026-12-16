#!/usr/bin/env python3
"""Slice E items 8-9 (16 Dec 2026 board review): evidence floors and
direction monitor on the board face.

Item 8: xG missing labelled goals-only on the board face; shipped
artefact fails when news delta is nonzero with zero verified news
rows, or when the rationale preview count disagrees with the
previews_found field (one field, one truth).
Item 9: opposite-favourite share, plus-line handicap share and
family share printed on every board face, with denominators.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import build_report as br  # noqa: E402
import validate_board as vb  # noqa: E402


def _sel(**kw):
    v = {"eventId": "sr:match:1", "home": "A", "away": "B",
         "league": "England Premier League", "level": "Senior",
         "verdict": "SELECTION", "market": "Asian Handicap",
         "market_family": "asian_handicap", "outcome": "Home (+1.5)",
         "odds": 1.40, "confidence": 70.0, "c_hat": 70.0,
         "previews_found": 3, "news_rows_verified": 0,
         "news_delta_pts": 0.0, "xg_kind": "none",
         "xg_source": "none", "opposite_favourite": True,
         "plus_line": True,
         "rationale": "Previews: 3 found. Form holds.",
         "goal_verifier": {"evidence_audit": {"verdict": "SUPPORTED"}}}
    v.update(kw)
    return v


class TestGoalsOnlyLabel(unittest.TestCase):
    def test_xg_missing_labelled_goals_only(self):
        line = br.xg_truth_line([_sel(), _sel(eventId="sr:match:2")],
                                run_dir="/nonexistent")
        self.assertIn("goals-only", line)
        self.assertIn("0/2", line)

    def test_xg_present_not_labelled_goals_only_for_all(self):
        line = br.xg_truth_line(
            [_sel(xg_kind="real", xg_source="fotmob")],
            run_dir="/nonexistent")
        self.assertIn("1/1", line)
        self.assertNotIn("goals-only on 1/1", line)


class TestDirectionMonitorBoardFace(unittest.TestCase):
    def _board(self):
        return [
            _sel(eventId="1"),
            _sel(eventId="2", outcome="Away (-1.5)", plus_line=False,
                 opposite_favourite=False),
            _sel(eventId="3", market="Over/Under",
                 market_family="totals", outcome="Over 2.5",
                 plus_line=False, opposite_favourite=None,
                 goal_verifier={"evidence_audit":
                                {"verdict": "WEAKLY_SUPPORTED"}}),
            _sel(eventId="4", market="Over/Under",
                 market_family="totals", outcome="Over 1.5",
                 plus_line=False, opposite_favourite=True),
            {"verdict": "NO_BET", "eventId": "5"},
        ]

    def test_monitor_shares_with_denominators(self):
        line = br.evidence_direction_monitor_line(self._board())
        # SUPPORTED 3/4 selections
        self.assertIn("SUPPORTED 3/4 (75.0%)", line)
        # opposite favourite 2/3 classifiable
        self.assertIn("opposite-favourite 2/3 (66.7%)", line)
        # plus-line 1/2 handicap selections, cap 35% named
        self.assertIn("plus-line handicap 1/2 (50.0%)", line)
        self.assertIn("35%", line)
        # largest family share printed
        self.assertIn("family asian_handicap 2/4 (50.0%)", line)
        self.assertIn("totals 2/4 (50.0%)", line)
        # xG missing goals-only
        self.assertIn("goals-only", line)

    def test_monitor_on_board_face_section(self):
        html = br.ad_wiring_section(self._board(), [], [])
        self.assertIn("opposite-favourite 2/3 (66.7%)", html)
        self.assertIn("plus-line handicap 1/2 (50.0%)", html)

    def test_monitor_empty_board_honest(self):
        line = br.evidence_direction_monitor_line([])
        self.assertIn("0 selections", line)


class TestEvidenceFloorValidator(unittest.TestCase):
    def test_news_delta_nonzero_unverified_fails(self):
        fails = vb.evidence_floor_failures(
            [_sel(news_delta_pts=2.5, news_rows_verified=0)])
        self.assertTrue(any("news" in f for f in fails), fails)

    def test_news_delta_verified_or_zero_passes(self):
        self.assertEqual(vb.evidence_floor_failures(
            [_sel(news_delta_pts=2.5, news_rows_verified=2)]), [])
        self.assertEqual(vb.evidence_floor_failures([_sel()]), [])

    def test_preview_rationale_mismatch_fails(self):
        fails = vb.evidence_floor_failures(
            [_sel(previews_found=0,
                  rationale="Previews: 7 found. Form holds.")])
        self.assertTrue(any("preview" in f for f in fails), fails)

    def test_preview_colon_format_mismatch_fails(self):
        fails = vb.evidence_floor_failures(
            [_sel(previews_found=4,
                  rationale="previews found: 0. Form holds.")])
        self.assertTrue(any("preview" in f for f in fails), fails)

    def test_preview_rationale_match_passes(self):
        self.assertEqual(vb.evidence_floor_failures([_sel()]), [])


if __name__ == "__main__":
    unittest.main()
