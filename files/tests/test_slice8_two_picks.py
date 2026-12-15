"""Slice 8: all-fixtures two picks (first + story runner-up).

Every fixture carries two picks: the shipped first pick and the
story-aligned runner-up, each with confidence, odds and EV, plus why
the first won. The runner-up faces the same gates (labels, clean flag)
and is never auto-promoted over a standing first pick. Promotion is
allowed only when the first market is gone, the runner-up is clean
under the same gates, and its live booking price verifies.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate
import build_fixtures_file
import build_report
import goat_merge
import story_selector


def runner(**kw):
    r = {"market": "Over/Under", "outcome": "Over 2.5",
         "family": "totals", "story": "GOALS", "line": 2.5,
         "specifier": "total=2.5", "odds": 2.10, "confidence": 55.0,
         "value_edge": 7.4, "ev_value": 15.5, "raw_edge": 9.0,
         "raw_prob": 58.0, "implied_prob": 47.6,
         "arbitration_score": 61.25, "story_aligned": True}
    r.update(kw)
    return r


def verdict(**kw):
    v = {"eventId": "sr:match:8", "home": "A", "away": "B",
         "league": "Test League", "kickoff_wat": "2026-12-15 18:00",
         "level": "Senior", "verdict": "SELECTION",
         "market": "Handicap", "outcome": "Home (-0.5)",
         "market_family": "asian_handicap", "specifier": "hcp=-0.5",
         "odds": 1.95, "confidence": 58.0, "raw_prob": 60.0,
         "implied_prob": 51.3, "raw_edge": 8.7, "value_edge": 6.7,
         "ev_value": 13.1, "data_score_published": 65.0,
         "story_data_100": 65.0, "verdict_data_score": 65.0,
         "thin_data": False, "story_thin_data": False,
         "gate_labels": [], "rationale": "lambda H 1.80 / A 1.10",
         "story_pick": {"market": "Handicap", "outcome": "Home (-0.5)",
                        "family": "asian_handicap",
                        "story": "RESULT_HANDICAP", "odds": 1.95,
                        "confidence": 58.0, "ev_value": 13.1,
                        "arbitration_score": 70.5},
         "story_runner_up": runner(),
         "story_exact_match": True, "story_disagrees": False,
         "story_aligned_fallthrough": False, "bookAs": {}}
    v.update(kw)
    return v


class EmitCarriesRunnerUp(unittest.TestCase):
    def test_emit_includes_runner_metrics(self):
        leg = {"story": "GOALS", "market": "Over/Under", "line": 2.5,
               "odds": 2.10, "final_p": 0.58, "ev": 0.155,
               "arbitration_score": 61.25, "family": "totals",
               "specifier": "total=2.5", "direction": "over",
               "score": {"confidence_adj": 0.55, "combined": 66.0}}
        sel = dict(leg, story="RESULT_HANDICAP", market="AH", line=-0.5,
                   team="home", outcome_label="Home (-0.5)", odds=1.95,
                   ev=0.131, arbitration_score=70.5,
                   family="asian_handicap", specifier="hcp=-0.5",
                   score={"confidence_adj": 0.58, "combined": 72.0})
        sv = story_selector.emit_story_verdict(
            {"eventId": "sr:match:8", "selection": sel,
             "runner_up": leg, "odds_check": {}})
        ru = sv["runner_up"]
        self.assertEqual(ru["market"], "Over/Under")
        self.assertEqual(ru["outcome"], "Over 2.5")
        self.assertEqual(ru["confidence"], 55.0)
        self.assertEqual(ru["odds"], 2.10)
        self.assertAlmostEqual(ru["ev_value"], 15.5)
        self.assertEqual(ru["arbitration_score"], 61.25)
        self.assertTrue(ru["story_aligned"])
        self.assertAlmostEqual(sv["ev_value"], 13.1)
        self.assertEqual(sv["arbitration_score"], 70.5)


class PropagateCarriesRunnerUp(unittest.TestCase):
    def test_propagate_stamps_metrics_not_just_market(self):
        v = verdict(story_runner_up=None, story_pick=None)
        sv = {"market": "Handicap", "outcome": "Home (-0.5)",
              "story": "RESULT_HANDICAP", "odds": 1.95,
              "confidence": 58.0, "ev_value": 13.1,
              "arbitration_score": 70.5,
              "runner_up": runner()}
        goat_merge.propagate_story_data(
            [v], {"sr:match:8": sv})
        ru = v["story_runner_up"]
        self.assertEqual(ru["confidence"], 55.0)
        self.assertEqual(ru["odds"], 2.10)
        self.assertEqual(ru["ev_value"], 15.5)
        self.assertEqual(ru["arbitration_score"], 61.25)
        self.assertTrue(ru["story_aligned"])


    def test_propagate_raw_leg_derives_outcome_and_market(self):
        # Recorded story files carry the raw runner leg (no outcome,
        # story market spelling); merge must still produce a pick.
        v = verdict(story_runner_up=None, story_pick=None)
        sv = {"market": "Handicap", "outcome": "Home (-0.5)",
              "runner_up": {"market": "DNB", "team": "away",
                            "line": None, "odds": 1.80,
                            "final_p": 0.60, "ev": 0.08,
                            "arbitration_score": 55.0,
                            "story": "RESULT_HANDICAP"}}
        goat_merge.propagate_story_data([v], {"sr:match:8": sv})
        ru = v["story_runner_up"]
        self.assertEqual(ru["market"], "Draw No Bet")
        self.assertEqual(ru["outcome"], "Away")
        self.assertEqual(ru["confidence"], 60.0)
        self.assertEqual(ru["ev_value"], 8.0)


class StampTwoPicks(unittest.TestCase):
    def test_first_runner_why_and_clean(self):
        v = verdict()
        board_gate.stamp_two_picks(v)
        tp = v["two_picks"]
        self.assertEqual(tp["first"]["market"], "Handicap")
        self.assertEqual(tp["first"]["confidence"], 58.0)
        self.assertEqual(tp["first"]["odds"], 1.95)
        self.assertEqual(tp["first"]["ev_value"], 13.1)
        self.assertEqual(tp["runner_up"]["market"], "Over/Under")
        self.assertEqual(tp["runner_up"]["confidence"], 55.0)
        self.assertEqual(tp["runner_up"]["odds"], 2.10)
        self.assertEqual(tp["runner_up"]["ev_value"], 15.5)
        self.assertTrue(tp["runner_up"]["story_aligned"])
        self.assertTrue(tp["runner_up"]["clean"])
        self.assertEqual(tp["runner_up"]["gate_labels"], [])
        self.assertIn("arbitration", tp["why_first_won"])
        self.assertIn("70.5", tp["why_first_won"])
        self.assertIn("61.25", tp["why_first_won"])
        self.assertFalse(tp["auto_promote"])

    def test_runner_same_gates_labelled_not_clean(self):
        v = verdict(story_runner_up=runner(
            confidence=35.0, value_edge=-2.0, ev_value=-20.0,
            raw_edge=-1.0, raw_prob=40.0))
        board_gate.stamp_two_picks(v)
        ru = v["two_picks"]["runner_up"]
        self.assertFalse(ru["clean"])
        self.assertIn("below_confidence_floor", ru["gate_labels"])
        self.assertIn("negative_value_edge", ru["gate_labels"])

    def test_under_runner_never_clean(self):
        v = verdict(story_runner_up=runner(
            outcome="Under 2.5", direction="under"))
        board_gate.stamp_two_picks(v)
        ru = v["two_picks"]["runner_up"]
        self.assertFalse(ru["clean"])
        self.assertIn("under_direction", ru["gate_labels"])

    def test_duplicate_runner_is_no_runner(self):
        v = verdict(story_runner_up=runner(
            market="Handicap", outcome="Home (-0.5)"))
        board_gate.stamp_two_picks(v)
        self.assertIsNone(v["two_picks"]["runner_up"])
        self.assertIn("same market", v["two_picks"]["runner_up_reason"])

    def test_no_bet_fixture_still_stamped(self):
        v = verdict(verdict="NO_BET", market=None, outcome=None,
                    odds=None, confidence=None, ev_value=None,
                    no_bet_reason="No bet: no data.")
        board_gate.stamp_two_picks(v)
        self.assertIsNone(v["two_picks"]["first"])
        self.assertIsNotNone(v["two_picks"]["runner_up"])
        self.assertFalse(v["two_picks"]["auto_promote"])

    def test_apply_board_gate_stamps_every_fixture(self):
        vs = [verdict(), verdict(eventId="sr:match:9")]
        board_gate.apply_board_gate(vs)
        for v in vs:
            self.assertIn("two_picks", v)
            self.assertIsNotNone(v["two_picks"]["runner_up"])


def gone_verdict(**kw):
    """SELECTION whose market vanished; runner priced in best_lines."""
    v = verdict()
    v["evaluated_families"] = {"totals": {"best_line": {
        "market": "Over/Under", "outcome": "Over 2.5",
        "market_id": "18", "specifier": "total=2.5", "odds": 2.10,
        "confidence": 55.0, "implied_prob": 47.6, "raw_prob": 58.0,
        "raw_edge": 9.0, "value_edge": 7.4, "combined_score": 60.0}}}
    v.update(kw)
    return v


class PromotionGuard(unittest.TestCase):
    def test_never_promote_over_standing_first(self):
        v = gone_verdict()
        ok = board_gate.assign_replacement(
            v, price_fn=lambda c: (2.10, 47.6))
        self.assertFalse(ok)
        self.assertEqual(v["market"], "Handicap")

    def test_promote_only_when_gone_clean_and_price_passes(self):
        v = gone_verdict()
        ok = board_gate.assign_replacement(
            v, price_fn=lambda c: (2.05, 48.8), market_gone=True)
        self.assertTrue(ok)
        self.assertEqual(v["market"], "Over/Under")
        self.assertEqual(v["outcome"], "Over 2.5")
        self.assertEqual(v["odds"], 2.05)
        self.assertEqual(v["two_picks"]["promoted_runner_up"], True)

    def test_no_promotion_when_booking_price_fails(self):
        v = gone_verdict()
        v["evaluated_families"] = {"totals": {"best_line": {
            "market": "Over/Under", "outcome": "Over 2.5",
            "market_id": "18", "specifier": "total=2.5", "odds": 2.10,
            "confidence": 55.0, "implied_prob": 47.6, "raw_prob": 58.0,
            "raw_edge": 9.0, "value_edge": 7.4, "combined_score": 60.0}}}
        ok = board_gate.assign_replacement(
            v, price_fn=lambda c: None, market_gone=True)
        self.assertFalse(ok)
        self.assertEqual(v["market"], "Handicap")

    def test_no_promotion_without_price_check(self):
        v = gone_verdict()
        ok = board_gate.assign_replacement(v, market_gone=True)
        self.assertFalse(ok)
        self.assertEqual(v["market"], "Handicap")

    def test_no_promotion_when_runner_not_clean(self):
        v = gone_verdict(story_runner_up=runner(
            confidence=35.0, value_edge=-2.0, ev_value=-20.0))
        ok = board_gate.assign_replacement(
            v, price_fn=lambda c: (2.05, 48.8), market_gone=True)
        self.assertFalse(ok)
        self.assertEqual(v["market"], "Handicap")


class Rendering(unittest.TestCase):
    def test_board_card_shows_two_picks(self):
        v = verdict()
        board_gate.stamp_two_picks(v)
        html = build_report.render_two_picks(v)
        self.assertIn("First pick", html)
        self.assertIn("Runner-up", html)
        self.assertIn("Over 2.5", html)
        self.assertIn("55", html)
        self.assertIn("2.10", html)
        self.assertIn("EV", html)
        self.assertIn("Why the first pick won", html)
        self.assertIn("never auto-promoted", html)

    def test_all_fixtures_block_shows_two_picks(self):
        v = verdict()
        board_gate.stamp_two_picks(v)
        fx = {"eventId": "sr:match:8", "home": "A", "away": "B",
              "league": "Test League", "ko": "2026-12-15 18:00"}
        html, _nm, _no = build_fixtures_file.fixture_block(
            build_report, 1, fx, None, v, None, None, None, None,
            None, 0)
        self.assertIn("Runner-up", html)
        self.assertIn("Why the first pick won", html)


if __name__ == "__main__":
    unittest.main()
