#!/usr/bin/env python3
"""Targeted tests: Phase 4 price-blind pattern score — goat_scoring.py
piece (10 Dec 2026, IMPLEMENTATION-PLAN.md §6, as revised ~19:35;
slip list ADOPTED by Peter 10 Dec 19:50 WAT).

This piece defines, behind the GOAT_PHASE4_PRICE_BLIND_RANKING env
flag (default OFF), the price-blind pattern score for one leg and
records it on decide_pick's returned decision as evidence only:

  pattern_score = 0.40 * (data_tier / 100)
                + 0.30 * strength_pct
                + 0.20 * stats_chance
                + 0.10 * consistency

where strength_pct is the leg's story strength judged RELATIVE to
the other lines for the same fixture — the HFPTS shape
(tools/hfpts_story_market.py::normalise_strengths: each leg's
strength becomes its percentile among its peers, (below +
0.5 * ties) / n; a lone leg scores the mid-scale 0.5). The four
inputs are data tier, story strength, stats chance and
consistency. There is NO odds term, NO edge term, NO price term
anywhere in its inputs: the adopted ordering key (calibrated edge
for top-N slips, story conviction for odds-target slips, D-23) is
what ranks the slips — the pattern score does NOT become the slip
rank key. It is evidence the board can print.

Flag OFF = today's behaviour exactly: decide_pick's decision
carries no pattern_score key at all. Flag ON = the decision
carries pattern_score (a float 0..1, or None when no leg / no
story inputs to form one honestly — never a zero-filled guess).
The score never changes the pick, the slip order, or eligibility.

Run: python3 -m unittest tests.test_phase4_pattern_score -v (from files/)
Stdlib only; synthetic candidates throughout.
"""
import inspect
import os
import sys
import unittest

import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
sys.path.insert(0, STAGE)

# Load goat_scoring from THIS staging dir by explicit path, not by a
# plain import: test_goat_scoring_v4 inserts the goals pipeline dir
# (~/workspace/goals/daily-oracle-report-pipeline/files) at
# sys.path[0], so in a combined in-process run a plain
# ``import goat_scoring`` binds that live copy — which has Phase 3
# but not this phase's code — and this module would see a stale
# module without pattern_score. Same staging-first pattern as
# goat_scoring._goat_merge_sibling (the mirror hazard). Loaded
# under its own name so no other suite's binding is disturbed;
# the module is stdlib-only and self-contained.
_SPEC = importlib.util.spec_from_file_location(
    "goat_scoring_phase4_under_test",
    os.path.join(STAGE, "goat_scoring.py"))
gs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gs)

FLAG = "GOAT_PHASE4_PRICE_BLIND_RANKING"


def _cand(edge, raw_prob, market="Over/Under", outcome="Over 2.5",
          eligible=True, label=None):
    return {"edge": edge, "raw_prob": raw_prob, "eligible": eligible,
            "market": market, "outcome": outcome,
            "label": label or ("%s %s" % (market, outcome))}


def _story_verdict(data_100=80, scores=None, markets=None, story="GOALS",
                   market="Over/Under", outcome="Over 2.5"):
    return {"market": market, "outcome": outcome, "story": story,
            "data_100": data_100,
            "story_scores": scores if scores is not None else {
                "GOALS": {"strength": 0.7, "consistency": 0.8,
                          "score": 0.56},
                "BTTS": {"strength": 0.7, "consistency": 0.6,
                         "score": 0.42}},
            "story_markets": markets if markets is not None else [
                {"story": "GOALS", "market": "Over/Under",
                 "outcome": "Over 2.5"}]}


class _FlagCase(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get(FLAG)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = self._saved

    def flag_off(self):
        os.environ.pop(FLAG, None)

    def flag_on(self):
        os.environ[FLAG] = "1"


class TestPhase4FlagHelper(_FlagCase):
    def test_default_off(self):
        self.flag_off()
        self.assertFalse(gs.phase4_price_blind_ranking())

    def test_on_values(self):
        for v in ("1", "true", "yes", "True", " YES "):
            os.environ[FLAG] = v
            self.assertTrue(gs.phase4_price_blind_ranking(), v)

    def test_off_values(self):
        for v in ("0", "false", "no", "", "maybe"):
            os.environ[FLAG] = v
            self.assertFalse(gs.phase4_price_blind_ranking(), v)


class TestPatternScorePure(unittest.TestCase):
    """The pure function: four price-blind inputs, deterministic,
    0..1, line-relative through the peer percentile."""

    def test_known_value_no_peers(self):
        # 0.40*0.80 + 0.30*0.70 + 0.20*0.65 + 0.10*0.80 = 0.74.
        # No peers: the raw strength stands (nothing to rank against).
        self.assertAlmostEqual(
            gs.pattern_score(80, 0.7, 0.65, 0.8), 0.74, places=4)

    def test_deterministic(self):
        a = gs.pattern_score(80, 0.7, 0.65, 0.8, peers=[0.3, 0.5, 0.9])
        b = gs.pattern_score(80, 0.7, 0.65, 0.8, peers=[0.3, 0.5, 0.9])
        self.assertEqual(a, b)

    def test_bounded_zero_to_one(self):
        self.assertEqual(gs.pattern_score(0, 0.0, 0.0, 0.0), 0.0)
        self.assertEqual(gs.pattern_score(100, 1.0, 1.0, 1.0), 1.0)
        self.assertEqual(gs.pattern_score(100, 1.0, 1.0, None), 0.95)

    def test_consistency_defaults_to_half(self):
        # Mirrors story_selector._strength_consistency: no shares
        # means consistency 0.5, never a zero-filled guess.
        self.assertAlmostEqual(
            gs.pattern_score(80, 0.7, 0.65, None),
            gs.pattern_score(80, 0.7, 0.65, 0.5), places=4)

    def test_line_relative_same_strength_different_peers(self):
        # Same raw strength 0.7, different peer sets: the score
        # moves, because the line is judged against the other lines
        # for the same fixture (HFPTS normalise_strengths shape).
        # Peers [0.3, 0.5, 0.7, 0.9]: pct = (2 + 0.5) / 4 = 0.625
        # -> 0.32 + 0.1875 + 0.13 + 0.08 = 0.7175.
        strong_pool = gs.pattern_score(80, 0.7, 0.65, 0.8,
                                       peers=[0.3, 0.5, 0.7, 0.9])
        self.assertAlmostEqual(strong_pool, 0.7175, places=4)
        # Peers [0.1, 0.2, 0.3, 0.7]: pct = (3 + 0.5) / 4 = 0.875
        # -> 0.32 + 0.2625 + 0.13 + 0.08 = 0.7925.
        weak_pool = gs.pattern_score(80, 0.7, 0.65, 0.8,
                                     peers=[0.1, 0.2, 0.3, 0.7])
        self.assertAlmostEqual(weak_pool, 0.7925, places=4)
        self.assertGreater(weak_pool, strong_pool)

    def test_lone_leg_scores_mid_scale(self):
        # One peer (itself): (0 + 0.5) / 1 = 0.5 — too few peers to
        # rank against, the HFPTS mid-scale.
        self.assertAlmostEqual(
            gs.pattern_score(80, 0.7, 0.65, 0.8, peers=[0.7]),
            0.68, places=4)

    def test_no_price_term_in_signature(self):
        # Structural guard: no odds / edge / price parameter exists
        # to smuggle a price term in through.
        params = inspect.signature(gs.pattern_score).parameters
        for banned in ("odds", "edge", "price", "implied", "ev", "fair"):
            self.assertNotIn(banned, params, banned)

    def test_non_numeric_input_raises(self):
        with self.assertRaises((TypeError, ValueError)):
            gs.pattern_score("high", 0.7, 0.65, 0.8)


class TestPatternScoreNoPriceTerm(_FlagCase):
    """Price does not move the order: two legs with the same pattern
    strength but different odds rank the same on pattern."""

    def _two_legs(self, edge_a, edge_b):
        # Identical story inputs; only the calibrated edge (the price
        # term) differs between the two boards.
        verdict = _story_verdict()
        dec_a = gs.decide_pick([_cand(edge_a, 65.0)], verdict)
        dec_b = gs.decide_pick([_cand(edge_b, 65.0)], verdict)
        return (gs.pattern_score_for_pick(dec_a["pick"], verdict,
                                          [_cand(edge_a, 65.0)]),
                gs.pattern_score_for_pick(dec_b["pick"], verdict,
                                          [_cand(edge_b, 65.0)]))

    def test_same_pattern_different_odds_same_score(self):
        for edge_a, edge_b in ((5.0, 15.0), (-14.9, 18.0), (0.1, 0.2)):
            a, b = self._two_legs(edge_a, edge_b)
            self.assertEqual(a, b, (edge_a, edge_b))

    def test_wide_edge_sweep_leaves_score_unchanged(self):
        verdict = _story_verdict()
        scores = set()
        for edge in (-14.9, -5.0, -0.1, 0.0, 0.1, 3.0, 8.0, 18.0, 20.0):
            cand = _cand(edge, 65.0)
            scores.add(gs.pattern_score_for_pick(cand, verdict, [cand]))
        self.assertEqual(len(scores), 1)
        self.assertEqual(scores.pop(), 0.68)

    def test_stronger_pattern_outranks_weaker_whatever_the_price(self):
        # Leg A: strong pattern (0.9), terrible edge (-5). Leg B:
        # weak pattern (0.3), great edge (+15). On pattern, A ranks
        # first — price never moves the pattern order.
        strong = gs.pattern_score(80, 0.9, 0.65, 0.8)
        weak = gs.pattern_score(80, 0.3, 0.65, 0.8)
        self.assertGreater(strong, weak)
        ranked = sorted([("B", weak), ("A", strong)],
                        key=lambda kv: -kv[1])
        self.assertEqual([k for k, _ in ranked], ["A", "B"])

    def test_ranking_ties_on_equal_pattern(self):
        # Two legs, same pattern strength, different odds: identical
        # pattern scores, so identical relative rank (a tie).
        a, b = self._two_legs(2.0, 17.5)
        self.assertEqual(a, b)
        legs = sorted([("leg_odds_1_26", a), ("leg_odds_4_50", b)],
                      key=lambda kv: -kv[1])
        self.assertEqual(legs[0][1], legs[1][1])


class TestPatternScoreForPick(_FlagCase):
    def test_single_candidate_known_value(self):
        # Lone leg: peer percentile 0.5 ->
        # 0.32 + 0.15 + 0.13 + 0.08 = 0.68.
        verdict = _story_verdict()
        cand = _cand(5.0, 65.0)
        self.assertAlmostEqual(
            gs.pattern_score_for_pick(cand, verdict, [cand]),
            0.68, places=4)

    def test_multi_candidate_line_relative(self):
        # GOALS 0.9 vs BTTS 0.7 as the fixture's two distinct story
        # strengths: the GOALS pick's percentile is (1 + 0.5) / 2
        # = 0.75 -> 0.32 + 0.225 + 0.13 + 0.08 = 0.755. The two
        # GOALS lines share one story strength (one pattern, two
        # lines) and count once.
        verdict = _story_verdict(
            scores={"GOALS": {"strength": 0.9, "consistency": 0.8,
                              "score": 0.72},
                    "BTTS": {"strength": 0.7, "consistency": 0.6,
                             "score": 0.42}},
            markets=[{"story": "GOALS", "market": "Over/Under",
                      "outcome": "Over 2.5"},
                     {"story": "GOALS", "market": "Over/Under",
                      "outcome": "Over 3.5"},
                     {"story": "BTTS", "market": "GG/NG",
                      "outcome": "Yes"}])
        cands = [_cand(5.0, 65.0, outcome="Over 2.5"),
                 _cand(8.0, 60.0, outcome="Over 3.5"),
                 _cand(3.0, 58.0, market="GG/NG", outcome="Yes")]
        self.assertAlmostEqual(
            gs.pattern_score_for_pick(cands[0], verdict, cands),
            0.755, places=4)

    def test_no_story_verdict_is_none_not_zero(self):
        cand = _cand(5.0, 65.0)
        self.assertIsNone(gs.pattern_score_for_pick(cand, None, [cand]))

    def test_no_pick_is_none(self):
        self.assertIsNone(
            gs.pattern_score_for_pick(None, _story_verdict(), []))

    def test_missing_story_scores_is_none(self):
        verdict = _story_verdict(scores={})
        cand = _cand(5.0, 65.0)
        self.assertIsNone(gs.pattern_score_for_pick(cand, verdict, [cand]))

    def test_missing_data_tier_is_none(self):
        verdict = _story_verdict()
        del verdict["data_100"]
        cand = _cand(5.0, 65.0)
        self.assertIsNone(gs.pattern_score_for_pick(cand, verdict, [cand]))

    def test_selection_score_data_tier_fallback(self):
        # Mirror slip_builder._story_conviction_of_leg: a verdict
        # whose data tier lives under selection.score.data_100.
        verdict = _story_verdict()
        del verdict["data_100"]
        verdict["selection"] = {"score": {"data_100": 80}}
        cand = _cand(5.0, 65.0)
        self.assertAlmostEqual(
            gs.pattern_score_for_pick(cand, verdict, [cand]),
            0.68, places=4)


class TestPhase4FlagRecording(_FlagCase):
    def test_flag_off_decision_carries_no_field(self):
        self.flag_off()
        dec = gs.decide_pick([_cand(5.0, 65.0)], _story_verdict())
        self.assertNotIn("pattern_score", dec)
        self.assertEqual(dec["pick"]["market"], "Over/Under")

    def test_flag_on_decision_records_score(self):
        self.flag_on()
        dec = gs.decide_pick([_cand(5.0, 65.0)], _story_verdict())
        self.assertIn("pattern_score", dec)
        self.assertAlmostEqual(dec["pattern_score"], 0.68, places=4)

    def test_flag_on_multi_candidate_records_line_relative(self):
        self.flag_on()
        verdict = _story_verdict(
            scores={"GOALS": {"strength": 0.9, "consistency": 0.8,
                              "score": 0.72},
                    "BTTS": {"strength": 0.7, "consistency": 0.6,
                             "score": 0.42}},
            markets=[{"story": "GOALS", "market": "Over/Under",
                      "outcome": "Over 2.5"},
                     {"story": "GOALS", "market": "Over/Under",
                      "outcome": "Over 3.5"},
                     {"story": "BTTS", "market": "GG/NG",
                      "outcome": "Yes"}])
        cands = [_cand(5.0, 65.0, outcome="Over 2.5"),
                 _cand(8.0, 60.0, outcome="Over 3.5"),
                 _cand(3.0, 58.0, market="GG/NG", outcome="Yes")]
        dec = gs.decide_pick(cands, verdict)
        self.assertEqual(dec["pick"]["outcome"], "Over 2.5")
        self.assertAlmostEqual(dec["pattern_score"], 0.755, places=4)

    def test_flag_on_no_story_records_none_not_crash(self):
        self.flag_on()
        dec = gs.decide_pick([_cand(5.0, 65.0)], None)
        self.assertIn("pattern_score", dec)
        self.assertIsNone(dec["pattern_score"])

    def test_flag_on_no_candidates_records_none(self):
        self.flag_on()
        dec = gs.decide_pick([], _story_verdict())
        self.assertIn("pattern_score", dec)
        self.assertIsNone(dec["pattern_score"])

    def test_flag_on_gated_path_records_score(self):
        # Phase 3 gate ON + Phase 4 ON: the gated path records too.
        self.flag_on()
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"
        try:
            dec = gs.decide_pick([_cand(5.0, 65.0)], _story_verdict())
            self.assertIn("pattern_score", dec)
            self.assertAlmostEqual(dec["pattern_score"], 0.68, places=4)
        finally:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)

    def test_flag_on_negative_edge_story_pick_still_assigned(self):
        # C-plus (F-350/F-351): negative EV never prevents
        # assignment; the story pick ships labelled.
        self.flag_on()
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"
        try:
            dec = gs.decide_pick([_cand(-5.0, 65.0)], _story_verdict())
            self.assertIsNotNone(dec["pick"])
            self.assertEqual(dec["pick"]["edge"], -5.0)
            self.assertIn("pattern_score", dec)
        finally:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)

    def test_flag_off_pick_unchanged(self):
        # The flag changes nothing about the pick itself: same pick
        # with the flag OFF as ON.
        cands = [_cand(5.0, 65.0, outcome="Over 2.5"),
                 _cand(8.0, 60.0, outcome="Over 3.5")]
        verdict = _story_verdict()
        self.flag_off()
        off = gs.decide_pick([dict(c) for c in cands], verdict)
        self.flag_on()
        on = gs.decide_pick([dict(c) for c in cands], verdict)
        self.assertEqual(on["pick"]["outcome"], off["pick"]["outcome"])
        self.assertEqual(on["pick"]["edge"], off["pick"]["edge"])


if __name__ == "__main__":
    unittest.main()
