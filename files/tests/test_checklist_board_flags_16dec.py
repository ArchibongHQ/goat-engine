"""16 Dec 2026 checklist FAILs: board flags must travel with the board.

Root cause: the replacement board was built with the rollout flags
ON (Phase 4 price-blind ranking, Phase 7 objective, LowVar weight
0.00), but the final checklist ran in a shell without those flags.
R22 recomputed combined_score with LowVar 0.15 for the 96 verdicts
whose breakdown carried no stamped weights, slip-build verified
lottery_ticket against the legacy combined_score order, and
slip-validate reported do-not-book. The board was right; the
checker read the shell, not the board.

Fix contract:
- board_gate._label_selection stamps the weights it recomputed
  with into the breakdown (F-354 stamp, completed).
- goat_merge._refresh_score_edge stamps the weights likewise.
- slip_builder.slips_document stamps build_flags.
- run_checklist.apply_board_flags applies a slips build_flags
  stamp over the shell env, so validator and rank checks judge
  the board under the flags it was built with. No stamp, no
  change: legacy boards keep shell behaviour (rollback intact).
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import board_gate  # noqa: E402
import goat_merge  # noqa: E402
import goat_scoring  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402

ON_WEIGHTS = {"edge": 0.4, "confidence": 0.2, "data": 0.15,
              "lowvar": 0.0, "news": 0.1}


def _verdict():
    # Celta v Oviedo shape, 16 Dec: total 48.31 under ON weights,
    # 55.81 under OFF weights (LowVar 50 x 0.15 = 7.50 gap).
    return {
        "verdict": "SELECTION", "eventId": "sr:match:72882696",
        "home": "RC Celta de Vigo", "away": "Real Oviedo",
        "market": "Handicap", "outcome": "Away (+2.5)",
        "odds": 1.55, "confidence": 62.7, "value_edge": 3.5,
        "ev_value": -2.8, "combined_score": 48.31,
        "score_breakdown": {"edge": 58.8, "confidence": 62.7,
                            "data": 55.0, "lowvar": 50.0,
                            "news": 40.0, "total": 48.31},
    }


class TestWeightsStampedOnRecompute(unittest.TestCase):
    def test_label_selection_stamps_weights_used(self):
        v = _verdict()
        with mock.patch.dict(os.environ,
                             {"GOAT_PHASE7_OBJECTIVE": "1"}):
            board_gate._label_selection(v, ["negative_ev"])
        self.assertEqual(v["score_breakdown"].get("weights"),
                         ON_WEIGHTS)
        self.assertEqual(v["combined_score"], 48.31)

    def test_refresh_score_edge_stamps_weights_used(self):
        # Non-EV family; recorded edge matches the old implied, so
        # the refresh fires and recomputes the total.
        conf = 62.7
        old_implied = 59.2
        recorded = goat_scoring.edge_component(
            goat_scoring.calibrated_edge(conf, old_implied))
        v = _verdict()
        v["market_family"] = "totals"
        v["score_breakdown"] = {"edge": recorded, "confidence": conf,
                                "data": 55.0, "lowvar": 50.0,
                                "news": 40.0, "total": 48.31}
        with mock.patch.dict(os.environ,
                             {"GOAT_PHASE7_OBJECTIVE": "1"}):
            out = goat_merge._refresh_score_edge(v, old_implied, 50.0)
        self.assertIsNotNone(out)
        self.assertEqual(v["score_breakdown"].get("weights"),
                         ON_WEIGHTS)


class TestBuildFlagsStamp(unittest.TestCase):
    def test_slips_document_stamps_build_flags(self):
        built = {"lottery_ticket": {"legs": [],
                                    "combined_odds": None,
                                    "notes": []}}
        with mock.patch.dict(
                os.environ,
                {"GOAT_PHASE4_PRICE_BLIND_RANKING": "1",
                 "GOAT_PHASE7_OBJECTIVE": "1"}):
            doc = slip_builder.slips_document(built)
        self.assertEqual(
            doc.get("build_flags"),
            {"GOAT_PHASE4_PRICE_BLIND_RANKING": True,
             "GOAT_PHASE7_OBJECTIVE": True})

    def test_apply_board_flags_overrides_shell(self):
        sdata = {"build_flags": {
            "GOAT_PHASE4_PRICE_BLIND_RANKING": True,
            "GOAT_PHASE7_OBJECTIVE": True}, "slips": []}
        with mock.patch.dict(os.environ, {}, clear=True):
            applied = run_checklist.apply_board_flags(sdata)
            self.assertEqual(
                os.environ.get("GOAT_PHASE4_PRICE_BLIND_RANKING"),
                "1")
            self.assertEqual(
                os.environ.get("GOAT_PHASE7_OBJECTIVE"), "1")
        self.assertTrue(applied)

    def test_apply_board_flags_no_stamp_no_change(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            applied = run_checklist.apply_board_flags({"slips": []})
            self.assertNotIn("GOAT_PHASE4_PRICE_BLIND_RANKING",
                             os.environ)
        self.assertFalse(applied)

    def test_apply_board_flags_off_stamp_clears_shell(self):
        sdata = {"build_flags": {
            "GOAT_PHASE4_PRICE_BLIND_RANKING": False,
            "GOAT_PHASE7_OBJECTIVE": False}, "slips": []}
        with mock.patch.dict(
                os.environ,
                {"GOAT_PHASE4_PRICE_BLIND_RANKING": "1",
                 "GOAT_PHASE7_OBJECTIVE": "1"}):
            run_checklist.apply_board_flags(sdata)
            self.assertEqual(
                os.environ.get("GOAT_PHASE4_PRICE_BLIND_RANKING"),
                "0")
            self.assertEqual(
                os.environ.get("GOAT_PHASE7_OBJECTIVE"), "0")


if __name__ == "__main__":
    unittest.main()
