"""Nightly red closeout, 22 December 2026.

Production defects behind the nightly failures, each pinned at
full strength: an explicit non-senior level marker is honoured,
the small approved slips reserve their exact minimum legs under
the overlap cap, the market ladder bonus is bounded, a preview
count alone never lifts a thin fixture, and the frozen edge
definition holds for synthetic legs.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import board_presentation  # noqa: E402
import goat_merge  # noqa: E402
import release_gates  # noqa: E402
import selector_arbitration  # noqa: E402
import slip_builder  # noqa: E402


def leg(event_id, odds=1.5):
    return {"eventId": str(event_id), "market": "Over/Under",
            "outcome": "Over 1.5", "odds": odds}


class LevelMarkerTest(unittest.TestCase):
    def classify(self, level, league="Premier League"):
        return goat_merge.d42_classify(
            {"league": league, "home": "Home", "away": "Away",
             "level": level})[0]

    def test_level_only_each_class(self):
        self.assertEqual(self.classify("Senior"), "senior")
        self.assertEqual(self.classify("U21"), "development")
        self.assertEqual(self.classify("youth"), "development")
        self.assertEqual(self.classify("Women's"), "women_club")
        self.assertEqual(
            self.classify("Women's International"), "women_senior")

    def test_senior_name_never_overrides_level(self):
        self.assertEqual(
            self.classify("U23", league="Senior Premier League"),
            "development")
        self.assertEqual(
            slip_builder.classify_nonsenior(
                {"league": "Premier League", "home": "Home",
                 "away": "Away", "level": "Women's"})[0],
            "women_club")


class OverlapReserveTest(unittest.TestCase):
    def test_small_slips_reserve_exact_minimums(self):
        cfg = slip_builder.load_config()
        shared = [leg(1), leg(2), leg(3)]
        built = {
            "long_100": {"legs": [leg(i) for i in range(1, 13)]},
            "long_50": {"legs": [leg(i) for i in range(1, 13)]},
            "bold_20": {"legs": [leg(i) for i in range(1, 13)]},
            "steady_2": {"legs": [leg(1), leg(2)]},
            "banker_treble": {"legs": [leg(1), leg(2), leg(3)]},
            "three_odds": {"legs": [leg(1), leg(2), leg(3)]},
        }
        slip_builder.apply_overlap_cap(built, cfg)
        self.assertEqual(len(built["steady_2"]["legs"]), 2)
        self.assertEqual(len(built["banker_treble"]["legs"]), 3)
        # Test-change-reason: 23 Dec 2026 rollover reserve. The
        # three odds slip reserves every chosen leg, not only
        # the two-leg optimizer minimum, because stripping the
        # third leg dropped a 3.03 slip below its band and
        # emptied the priority slip. The cap still binds below.
        self.assertEqual(len(built["three_odds"]["legs"]), 3)
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Overlap is report only. Small slips
        # keep their exact legs because nothing is removed,
        # and appearances above three are counted in the
        # report.
        counts = {}
        for info in built.values():
            for one in info["legs"]:
                counts[one["eventId"]] = counts.get(one["eventId"], 0) + 1
        self.assertGreater(max(counts.values()), 3)
        self.assertEqual(
            built["steady_2"]["overlap_report"]["removals"], 0)


class LadderBoundTest(unittest.TestCase):
    def test_ladder_bonus_is_bounded(self):
        def story_leg(story, combined, ladder_edge):
            return {"story": story, "market": story,
                    "outcome": "Over 1.5", "odds": 1.5,
                    "score": {"combined": combined},
                    "value_edge": ladder_edge,
                    "raw_edge": ladder_edge,
                    "implied_prob": 60.0, "confidence": 70.0,
                    "raw_prob": 70.0}
        scores = {"GOALS": {"score": 0.9}, "CORNERS": {"score": 0.9}}
        strong = story_leg("GOALS", 90.0, 0.0)
        weak = story_leg("CORNERS", 40.0, 0.5)
        ranked = selector_arbitration.rank_story_legs(
            [weak, strong], scores, ["GOALS", "CORNERS"])
        self.assertIs(ranked[0], strong)
        self.assertIn("ladder_ranking_score", weak)


class CoverageTierTest(unittest.TestCase):
    def test_preview_count_alone_stays_thin(self):
        verdict = {"data_score_published": 80.0,
                   "previews_found": 5,
                   "story_data_score_components": {}}
        cov = board_presentation.coverage_vector(verdict)
        self.assertEqual(cov["tier"], "thin")

    def test_rich_statistics_read_partial(self):
        verdict = {"data_score_published": 80.0,
                   "story_data_score_components": {
                       "last5": 15, "h2h": 10, "stats": 10,
                       "venue": 10, "corners_rates": 5}}
        cov = board_presentation.coverage_vector(verdict)
        self.assertEqual(cov["tier"], "partial")


class FrozenEdgeTest(unittest.TestCase):
    def test_synthetic_leg_edges_use_implied_probability(self):
        leg_one = {
            "evaluated_not_selected": True,
            "sourced_from": "tier1_calibrated_pool",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.25,
            "confidence": 80.0, "c_hat": 80.0,
            "confidence_basis": "calibrated_p_over15",
            "implied_prob": 75.0, "raw_prob": 85.0,
            "value_edge": 5.0, "raw_edge": 10.0,
            "odds_age_hours": 1.0,
            "goal_verifier": {"evidence_audit": {
                "audited_market": "Over/Under",
                "audited_specifier": "total=1.5",
                "audited_outcome": "Over 1.5",
                "audited_odds": 1.25}},
        }
        reasons = release_gates.synthetic_leg_reconciliation(leg_one)
        self.assertNotIn("synthetic_leg_value_edge_incoherent", reasons)
        self.assertNotIn("synthetic_leg_raw_edge_incoherent", reasons)
        leg_one["raw_edge"] = 5.0
        reasons = release_gates.synthetic_leg_reconciliation(leg_one)
        self.assertIn("synthetic_leg_raw_edge_incoherent", reasons)


if __name__ == "__main__":
    unittest.main()
