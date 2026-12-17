"""F-308 (11 Dec 2026): Or-Over dominance — story order must not
beat calibrated edge, and the report must show market diversity.

On 11 Dec result_and_totals ("Draw/Home/Away Or Over X.5") was
37/139 selections and 28/31 Lottery legs. Causes pinned here:
(1) the Phase 3 walk stopped at the FIRST gated story market in
arbitration order instead of the max-edge story-aligned market;
(2) no diversity evidence/guard existed in the report. Slip-pool
starvation (the other cause) is F-305.

Run: python3 -m unittest tests.test_market_diversity_f308 -v (files/)
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import build_report
import goat_scoring as gs


def _cand(market, outcome, edge, raw_prob=60.0):
    return {"market": market, "outcome": outcome, "edge": edge,
            "raw_prob": raw_prob, "eligible": True,
            "label": "%s %s" % (market, outcome), "ref": None}


class MaxEdgeStoryAlignedTests(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get("GOAT_PHASE3_EDGE_GATE")
        os.environ["GOAT_PHASE3_EDGE_GATE"] = "1"

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("GOAT_PHASE3_EDGE_GATE", None)
        else:
            os.environ["GOAT_PHASE3_EDGE_GATE"] = self._saved

    def test_later_higher_edge_story_market_wins_over_or_over(self):
        # F-351: C-plus exact story pick binds when priced; the
        # F-308 max-edge-among-aligned rule is superseded (max-EDGE
        # assignment deleted F-350). Or-Over concentration is now
        # carried by labels/penalty ranking + diversity reporting,
        # not by overriding the story selector.
        cands = [_cand("Draw Or Over X.5", "Yes", 2.0, 76.0),
                 _cand("Over/Under", "Over 2.5", 7.0, 58.0),
                 _cand("1X2", "Home", 9.0, 55.0)]
        sm = [{"story": "RESULT_TOTALS", "market": "Draw Or Over X.5",
               "outcome": "Yes"},
              {"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"}]
        d = gs.decide_pick(cands, {"market": "Draw Or Over X.5",
                                   "outcome": "Yes",
                                   "story_markets": sm})
        self.assertIs(d["pick"], cands[0])
        self.assertEqual(len(d["story_fallthrough"]), 2)
        self.assertTrue(all(e["matched"]
                            for e in d["story_fallthrough"]))
        chosen = [e for e in d["story_fallthrough"] if e.get("chosen")]
        self.assertEqual(len(chosen), 1)
        self.assertEqual(chosen[0]["market"], "Draw Or Over X.5")
        self.assertFalse(d["story_disagrees"])

    def test_story_order_breaks_exact_ties_only(self):
        cands = [_cand("Draw Or Over X.5", "Yes", 5.0, 76.0),
                 _cand("Over/Under", "Over 2.5", 5.0, 76.0)]
        sm = [{"story": "RESULT_TOTALS", "market": "Draw Or Over X.5",
               "outcome": "Yes"},
              {"story": "GOALS", "market": "Over/Under",
               "outcome": "Over 2.5"}]
        d = gs.decide_pick(cands, {"market": "Draw Or Over X.5",
                                   "outcome": "Yes",
                                   "story_markets": sm})
        self.assertIs(d["pick"], cands[0])

    def test_non_story_max_edge_does_not_hijack(self):
        # Max edge among STORY-ALIGNED only: an unaligned +20 must
        # not win while a story market is gated.
        cands = [_cand("Draw Or Over X.5", "Yes", 2.0, 76.0),
                 _cand("Corners", "Over 9.5", 20.0, 60.0)]
        sm = [{"story": "RESULT_TOTALS", "market": "Draw Or Over X.5",
               "outcome": "Yes"}]
        d = gs.decide_pick(cands, {"market": "Draw Or Over X.5",
                                   "outcome": "Yes",
                                   "story_markets": sm})
        self.assertIs(d["pick"], cands[0])


def _verdict(family):
    return {"verdict": "SELECTION", "market_family": family,
            "evaluated_families": {
                family: {"best_line": {"market": "M"}},
                "totals": {"best_line": {"market": "Over/Under"}}}}


class DiversityGuardTests(unittest.TestCase):
    def test_distribution_counts_and_shares(self):
        vs = [_verdict("result_and_totals")] * 3 + [_verdict("1x2")]
        d = build_report.market_diversity(vs, events=[
            {"odds": {"markets": [{}] * 90}},
            {"odds": {"markets": [{}] * 80}}])
        self.assertEqual(d["selections"], 4)
        self.assertEqual(d["counts"]["result_and_totals"], 3)
        self.assertAlmostEqual(d["shares"]["result_and_totals"], 0.75)
        self.assertEqual(d["median_offered_markets"], 90)
        self.assertEqual(d["priced_coverage"]["totals"], 4)

    def test_flag_over_threshold_requires_reason_in_report(self):
        vs = [_verdict("result_and_totals")] * 8 + [_verdict("1x2")] * 2
        d = build_report.market_diversity(vs)
        self.assertEqual([f for f, _ in d["flagged"]],
                         ["result_and_totals"])
        html = build_report.market_diversity_section(vs)
        self.assertIn("Diversity flag", html)
        self.assertIn("Reason required", html)
        self.assertIn("catalogue-only", html)

    def test_no_flag_at_historical_shares(self):
        # 11 Dec top share was 27.3%; guard is 35%.
        vs = [_verdict("1x2")] * 27 + [_verdict("totals")] * 25 \
            + [_verdict("halves")] * 25 + [_verdict("corners")] * 23
        self.assertEqual(build_report.market_diversity(vs)["flagged"],
                         [])


if __name__ == "__main__":
    unittest.main()


class OddsBandTests(unittest.TestCase):
    """Strategy bands (17 Dec 2026): target to ceiling per category."""

    def test_accumulate_skips_breaching_leg_tries_later(self):
        import slip_builder
        ranked = [{"odds": 2.0}, {"odds": 2.5}, {"odds": 1.6}]
        legs, prod, stopped, _ = slip_builder._accumulate_take(
            ranked, target=3.0, cap=5, ceiling=4.0)
        self.assertEqual([l["odds"] for l in legs], [2.0, 1.6])
        self.assertAlmostEqual(prod, 3.2)
        self.assertTrue(stopped)

    def test_band_unreachable_ships_below_floor_never_over(self):
        import slip_builder
        ranked = [{"odds": 2.0}, {"odds": 2.5}]
        legs, prod, stopped, _ = slip_builder._accumulate_take(
            ranked, target=3.0, cap=5, ceiling=4.0)
        self.assertLess(prod, 3.0)
        self.assertTrue(stopped)

    def test_config_bands(self):
        import json
        import slip_builder
        cfg = json.load(open(os.path.join(PARENT, "slips_config.json")))
        cats = {c["name"]: c for c in cfg["categories"]}
        # Test-change-reason: strategy slips replaced the
        # leading-digit bands with target/ceiling bands.
        self.assertEqual(slip_builder.odds_target_band(
            cats["steady_2"]), (2.0, 3.0))
        self.assertEqual(slip_builder.odds_target_band(
            cats["steady_5"]), (5.0, 10.0))
        self.assertEqual(slip_builder.odds_target_band(
            cats["bold_10"]), (10.0, 20.0))
        self.assertEqual(slip_builder.odds_target_band(
            cats["long_100"]), (100.0, None))


class CornersTotalMappingTests(unittest.TestCase):
    def test_story_total_corners_maps_to_engine_market(self):
        import story_selector
        leg = {"market": "Total Corners", "line": 8.5}
        self.assertEqual(story_selector.engine_market_for_leg(leg),
                         "Corners - Over/Under")
        self.assertEqual(story_selector.outcome_for_leg(leg), "Over 8.5")
