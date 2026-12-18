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
    # Evidence binding (18 Dec 2026): an unbound SUPPORTED audit
    # downgrades to UNVERIFIABLE on the board face. Stamp the
    # fixture audit to the final selection it describes, unless a
    # test supplied a malformed or missing verifier on purpose.
    gv = v.get("goal_verifier")
    if isinstance(gv, dict):
        audit = gv.get("evidence_audit")
        if isinstance(audit, dict) and "audited_market" not in audit:
            audit.update({
                "audited_market": v.get("market"),
                "audited_outcome": v.get("outcome"),
                "audited_specifier": v.get("specifier") or "",
                "audited_odds": v.get("odds")})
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


class TestReviewFindings1To9(unittest.TestCase):
    """Independent review of a3a77b2, findings 1-9."""

    def _board(self):
        return TestDirectionMonitorBoardFace()._board()

    def test_1_plus_line_cap_basis_is_all_selections(self):
        # direction_caps caps plus-line at 35% of ALL legs, so the
        # monitor must print that basis, not handicap-only alone.
        line = br.evidence_direction_monitor_line(self._board())
        self.assertIn("plus-line handicap 1/2 (50.0%)", line)
        self.assertIn("1/4 (25.0%) of all selections", line)
        self.assertIn("cap 35%", line)

    def test_2_opposite_and_family_caps_named(self):
        line = br.evidence_direction_monitor_line(self._board())
        self.assertIn("opposite cap 50%", line)
        self.assertIn("family cap 35%", line)

    def test_3_stale_stamps_do_not_override_classify(self):
        # Outcome says minus line and favourite is home, so neither
        # opposite nor plus, whatever stale stamps claim.
        v = _sel(outcome="Home (-1.5)", favourite_side="home",
                 opposite_favourite=True, plus_line=True)
        line = br.evidence_direction_monitor_line([v])
        self.assertIn("opposite-favourite 0/1 (0.0%)", line)
        self.assertIn("plus-line handicap 0/1 (0.0%)", line)

    def test_4_malformed_audit_and_family_do_not_crash(self):
        for bad in ({"goal_verifier": "oops"},
                    {"goal_verifier": {"evidence_audit": "oops"}},
                    {"market_family": ["asian_handicap"]}):
            line = br.evidence_direction_monitor_line([_sel(**bad)])
            self.assertIn("monitor", line)

    def test_5_supported_denominator_shows_unaudited(self):
        board = [_sel(eventId="1"),
                 _sel(eventId="2", goal_verifier=None)]
        line = br.evidence_direction_monitor_line(board)
        self.assertIn("SUPPORTED 1/2 (50.0%)", line)
        self.assertIn("audited 1/2", line)
        self.assertIn("unaudited 1", line)

    def test_6_xg_line_once_and_unknown_kind_is_goals_only(self):
        html = br.ad_wiring_section(self._board(), [], [])
        self.assertEqual(html.count("goals-only on"), 1, html)
        line = br.xg_truth_line(
            [_sel(xg_kind="unknown", xg_source=""),
             _sel(eventId="2", xg_kind="missing", xg_source="")],
            run_dir="/nonexistent")
        self.assertIn("engine xG 0/2", line)
        self.assertIn("goals-only on 2/2", line)

    def test_7_validator_numeric_coercion_holes(self):
        cases = [
            _sel(news_delta_pts="2.5", news_rows_verified=0),
            _sel(news_delta_pts=float("nan"), news_rows_verified=0),
            _sel(news_delta_pts=2.5, news_rows_verified="0"),
            _sel(news_delta_pts=2.5, news_rows_verified=-1),
            _sel(news_delta_pts=True, news_rows_verified=0),
        ]
        for v in cases:
            self.assertTrue(vb.evidence_floor_failures([v]), v)

    def test_8_preview_formats_and_missing_field(self):
        for rationale in ("Previews found 7. Form holds.",
                          "7 previews found. Form holds.",
                          "Preview count: 7. Form holds."):
            fails = vb.evidence_floor_failures(
                [_sel(previews_found=3, rationale=rationale)])
            self.assertTrue(any("preview" in f for f in fails),
                            rationale)
        fails = vb.evidence_floor_failures(
            [_sel(previews_found=None,
                  rationale="Previews: 7 found. Form holds.")])
        self.assertTrue(any("preview" in f for f in fails), fails)
        fails = vb.evidence_floor_failures(
            [_sel(previews_found=3,
                  rationale="previews found: Not publicly "
                            "available. Form holds.")])
        self.assertTrue(any("preview" in f for f in fails), fails)

    def test_9_no_bet_verdicts_also_floored(self):
        v = _sel(verdict="NO_BET", news_delta_pts=2.5,
                 news_rows_verified=0, previews_found=0,
                 rationale="Previews: 7 found. No bet.")
        fails = vb.evidence_floor_failures([v])
        self.assertTrue(any("news" in f for f in fails), fails)
        self.assertTrue(any("preview" in f for f in fails), fails)


if __name__ == "__main__":
    unittest.main()
