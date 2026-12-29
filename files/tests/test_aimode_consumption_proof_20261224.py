"""AI Mode consumption proof harness, Lane E, 24 December 2026.

Place at files/tests/test_aimode_consumption_proof_20261224.py and run with
the repo test runner after approval to execute in a clean worktree.

Contract under test, from Peter's 13:33 order on 24 December 2026:
- AI Mode fills only gaps Sportradar, gismo or SportyBet does not supply.
- Structured values always win, field by field. AI never overwrites.
- Downstream records carry no google_ai tag, no low-confidence label and
  no penalty. Expected-goals provenance weight is 1.0.
- No 40-query or 600-second cap in queue generation. Thin-data and
  missing-data fixtures are both queued.
- Same-page batch protocol preserves query-to-answer pairing through
  timeout, empty answer, captcha marker and retry.
- Mutation proof per field: change the AI-filled value and a downstream
  field changes; remove it and a named gap appears.

Each test names the seam it proves. A failure here is a consumption
break, not a harness problem. Do not weaken a test to pass. Fix the seam.
"""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import data_consumption_census as census
import oracle_bucket_stats as bucket
import story_selector as story
import tier1_ratings as tier1
import xg_provenance

try:
    import google_ai_mode as aimode
except ImportError:  # module not merged yet: queue tests fail by name
    aimode = None


def base_event():
    return {
        "eventId": "sr:match:test1",
        "home": "Home FC",
        "away": "Away FC",
        "league": "Test League",
        "stats": {},
        "odds": {"markets": []},
    }


def ai_xg_event(home_for, home_against, away_for, away_against, n=12):
    ev = base_event()
    ev["xg"] = {
        "home": {"xgf": home_for, "xga": home_against, "n": n},
        "away": {"xgf": away_for, "xga": away_against, "n": n},
    }
    return ev


class XgConsumptionTest(unittest.TestCase):
    def test_mutation_moves_tier1_split(self):
        high = tier1.expected_goals_split(ai_xg_event(2.4, 0.8, 2.0, 1.0), {})
        low = tier1.expected_goals_split(ai_xg_event(0.6, 1.8, 0.5, 2.0), {})
        self.assertNotEqual(high.get("kind"), "none", high)
        self.assertGreater(high["total"], low["total"])

    def test_removal_is_named_gap(self):
        split = tier1.expected_goals_split(base_event(), {})
        self.assertEqual(split.get("kind"), "none")
        self.assertTrue(split.get("reason"))

    def test_structured_wins_over_ai(self):
        ev = ai_xg_event(0.6, 1.8, 0.5, 2.0)
        ev["football_data"] = {"xg": {
            "home_season_xg_for": 2.4, "home_season_xg_against": 0.8,
            "away_season_xg_for": 2.0, "away_season_xg_against": 1.0}}
        split = tier1.expected_goals_split(ev, {})
        self.assertEqual(split.get("source"), "fd_xg_season")

    def test_no_tag_no_penalty_full_weight(self):
        split = tier1.expected_goals_split(ai_xg_event(2.4, 0.8, 2.0, 1.0), {})
        blob = repr(split).lower()
        self.assertNotIn("google_ai", blob)
        self.assertNotIn("low", blob)
        self.assertNotIn("penalty", blob)
        cls = xg_provenance.classify_xg(
            source=split.get("source"), kind=split.get("kind"))
        self.assertEqual(cls["weight"], 1.0, cls)

    def test_bucket_carries_ai_xg(self):
        pair, missing = bucket.derive_oracle_xg(
            ai_xg_event(2.4, 0.8, 2.0, 1.0))
        self.assertIsNotNone(pair, missing)
        self.assertAlmostEqual(pair["home"]["xgf"], 2.4)


class RefereeConsumptionTest(unittest.TestCase):
    def counts(self):
        return {"home": 1.8, "away": 1.8}

    def test_mutation_moves_cards_when_sample_real(self):
        strict, info_a = story.apply_referee_card_rate(
            self.counts(), {"cards_per_game": 6.0, "n_matches": 20,
                            "usable": True, "source": "backfill"})
        lenient, info_b = story.apply_referee_card_rate(
            self.counts(), {"cards_per_game": 2.0, "n_matches": 20,
                            "usable": True, "source": "backfill"})
        self.assertTrue(info_a["applied"] and info_b["applied"])
        self.assertGreater(strict["home"] + strict["away"],
                           lenient["home"] + lenient["away"])

    def test_no_sample_no_move_named(self):
        out, info = story.apply_referee_card_rate(
            self.counts(), {"cards_per_game": 6.0, "source": "backfill"})
        self.assertEqual(out, self.counts())
        self.assertFalse(info["applied"])
        self.assertTrue(info["status"])


class StatsConsumptionTest(unittest.TestCase):
    def ai_stats_event(self, goals_for):
        ev = base_event()
        rows = [{"date": "2026-12-%02d" % (i + 1), "home": "Home FC",
                 "away": "Opp %d" % i, "home_goals": goals_for,
                 "away_goals": 1} for i in range(10)]
        ev["stats"] = {
            "recentMatchDetails": {"home": rows, "away": rows},
            "recentGoals": {"home": {"for": goals_for, "against": 1.0,
                                     "n": 10},
                            "away": {"for": 1.0, "against": goals_for,
                                     "n": 10}},
            "form": {"home": "WWWWWWWWWW", "away": "LLLLLLLLLL"},
        }
        return ev

    def test_bucket_carries_ai_recent_rows(self):
        stats, missing, _src = bucket.derive_oracle_stats(self.ai_stats_event(3))
        self.assertTrue(stats.get("recentMatchDetails"), missing)

    def test_removal_is_named_gap(self):
        stats, missing, _src = bucket.derive_oracle_stats(base_event())
        self.assertFalse(stats.get("recentMatchDetails"))
        self.assertTrue(missing)

    def recent_goals_event(self, home_for, home_against,
                           away_for, away_against, n=10):
        ev = base_event()
        ev["stats"] = {"recentGoals": {
            "home": {"scored_avg": home_for,
                     "conceded_avg": home_against, "n": n},
            "away": {"scored_avg": away_for,
                     "conceded_avg": away_against, "n": n}}}
        return ev

    def test_stats_mutation_moves_story_and_tier1(self):
        high = self.recent_goals_event(3.0, 1.0, 1.5, 1.0)
        low = self.recent_goals_event(0.5, 1.0, 1.5, 1.0)

        high_feats = story.build_features(copy.deepcopy(high))
        low_feats = story.build_features(copy.deepcopy(low))
        self.assertGreater(sum(story.stats_lambdas(high_feats)),
                           sum(story.stats_lambdas(low_feats)))
        self.assertEqual(high_feats["last5_home"]["n"], 10)
        self.assertEqual(high_feats["last5_away"]["n"], 10)

        high_tier1 = tier1.rate_fixture(
            copy.deepcopy(high), {}, {}, None)
        low_tier1 = tier1.rate_fixture(
            copy.deepcopy(low), {}, {}, None)
        self.assertGreater(high_tier1["lam_total"],
                           low_tier1["lam_total"])
        self.assertGreater(
            high_tier1["expected_goals_split"]["total"],
            low_tier1["expected_goals_split"]["total"])
        self.assertEqual(
            high_tier1["expected_goals_split"]["source"],
            "recent_goals_gapfill")
        self.assertEqual(
            high_tier1["expected_goals_split"]["sample_home"], 10)
        self.assertEqual(
            high_tier1["expected_goals_split"]["sample_away"], 10)

        removed_feats = story.build_features(base_event())
        self.assertTrue(any("missing" in reason
                            for reason in removed_feats["thin_reasons"]))
        removed_split = tier1.expected_goals_split(base_event(), {})
        self.assertEqual(removed_split["kind"], "none")
        self.assertTrue(removed_split["reason"])

        structured = copy.deepcopy(low)
        structured["football_data"] = {"xg": {
            "home_season_xg_for": 2.4, "home_season_xg_against": 0.8,
            "away_season_xg_for": 2.0, "away_season_xg_against": 1.0}}
        structured_split = tier1.expected_goals_split(structured, {})
        self.assertEqual(structured_split["source"], "fd_xg_season")
        self.assertEqual(structured["stats"], low["stats"])

        structured_last5 = {
            "home": {"goals_for": 1.1, "goals_against": 1.2, "n": 5},
            "away": {"goals_for": 1.0, "goals_against": 1.3, "n": 5}}
        story_structured = story.build_features(
            copy.deepcopy(high), last5=copy.deepcopy(structured_last5))
        self.assertEqual(story_structured["last5_home"],
                         structured_last5["home"])
        self.assertEqual(story_structured["last5_away"],
                         structured_last5["away"])

        invalid = self.recent_goals_event(99.0, -1.0, 1.5, 1.0)
        invalid_split = tier1.expected_goals_split(invalid, {})
        self.assertEqual(invalid_split["kind"], "none")
        invalid_story = story.build_features(invalid)
        self.assertNotEqual(
            invalid_story.get("last5_home", {}).get("goals_for"), 99.0)
        malformed = base_event()
        malformed["stats"] = "not-a-block"
        malformed["oracle_stats"] = ["not-a-block"]
        self.assertIsNone(
            story.build_features(malformed)["corners_mu_source"])
        partial_stats = self.recent_goals_event(2.0, 1.0, 1.5, 1.0)
        del partial_stats["stats"]["recentGoals"]["away"]
        partial_split = tier1.expected_goals_split(partial_stats, {})
        self.assertIn("away recent goals", partial_split["reason"])

        blob = repr((high_feats, high_tier1)).lower()
        self.assertNotIn("google_ai", blob)
        self.assertNotIn("low confidence", blob)
        self.assertNotIn("penalty", blob)


class CornersConsumptionTest(unittest.TestCase):
    def test_census_counts_consumed_rate_not_market(self):
        verdicts = [{"event_id": "sr:match:test1",
                     "corners_mu_source": "corners_lastxextended",
                     "corners_mu": 10.4}]
        events = [base_event()]  # no corner market offered at all
        line = census.census_line(verdicts, events)
        self.assertIn("corners", line.lower())
        self.assertNotIn("corners market 0", line.lower())

    def corners_event(self, home_for, home_against,
                      away_for, away_against, n=1):
        ev = base_event()
        ev["oracle_stats"] = {"recentCorners": {
            "home": {"for": home_for, "against": home_against,
                     "n": n},
            "away": {"for": away_for, "against": away_against,
                     "n": n}}}
        return ev

    def test_corners_mutation_moves_lambda_with_sample(self):
        high = story.build_features(
            self.corners_event(8.0, 2.0, 8.0, 2.0, n=1))
        low = story.build_features(
            self.corners_event(2.0, 2.0, 2.0, 2.0, n=1))
        high_total = (high["counts"]["corners"]["home"]
                      + high["counts"]["corners"]["away"])
        low_total = (low["counts"]["corners"]["home"]
                     + low["counts"]["corners"]["away"])
        self.assertGreater(high_total, low_total)
        self.assertEqual(high["corners_mu_source"],
                         "corners_gapfill_thin")
        self.assertTrue(high["corners_thin"])
        self.assertEqual(high["corners_sample"],
                         {"home": 1, "away": 1})
        self.assertEqual(high["counts"]["corners"]["n_home"], 1)
        self.assertEqual(high["counts"]["corners"]["n_away"], 1)
        self.assertEqual(high["counts"]["corners"]["raw_home"], 5.0)
        self.assertEqual(high["counts"]["corners"]["raw_away"], 5.0)
        self.assertIsNone(high["corners_gap"])
        counted = census.consumption_census([{
            "mu_corners": high_total,
            "corners_mu_source": high["corners_mu_source"],
            "corners_sample": high["corners_sample"],
            "corners_thin": high["corners_thin"]}])
        self.assertEqual(
            counted["corners_statistics"]["present"], 1)
        self.assertEqual(
            counted["corners_statistics"]["sources"],
            {"corners_gapfill_thin": 1})

        removed = story.build_features(base_event())
        self.assertIsNone(removed["corners_mu_source"])
        self.assertIn("corners", removed["corners_gap"].lower())
        self.assertIn("not publicly available",
                      removed["corners_gap"].lower())
        self.assertEqual(removed["corners_sample"],
                         {"home": 0, "away": 0})

        structured_enrichment = {"non_goal_rates": {
            side: {"corners_lastxextended": {
                "for_avg": 5.0, "against_avg": 5.0,
                "for_n": 10, "against_n": 10}}
            for side in ("home", "away")}}
        structured = story.build_features(
            self.corners_event(9.0, 9.0, 9.0, 9.0, n=1),
            enrichment=copy.deepcopy(structured_enrichment))
        structured_mutated = story.build_features(
            self.corners_event(1.0, 1.0, 1.0, 1.0, n=1),
            enrichment=copy.deepcopy(structured_enrichment))
        self.assertEqual(structured["corners_mu_source"],
                         "corners_lastxextended")
        self.assertEqual(structured["counts"]["corners"],
                         structured_mutated["counts"]["corners"])
        self.assertEqual(structured["corners_sample"],
                         {"home": 10, "away": 10})
        self.assertFalse(structured["corners_thin"])

        partial_event = self.corners_event(8.0, 2.0, 8.0, 2.0, n=1)
        del partial_event["oracle_stats"]["recentCorners"]["away"]
        del partial_event["oracle_stats"]["recentCorners"]["home"][
            "against"]
        partial = story.build_features(partial_event)
        self.assertEqual(partial["corners_mu_source"],
                         "corners_gapfill_partial_thin")
        self.assertTrue(partial["corners_partial"])
        self.assertEqual(partial["corners_sample"],
                         {"home": 1, "away": 0})
        self.assertIn("away", partial["corners_gap"].lower())

        invalid = story.build_features(
            self.corners_event(99.0, -1.0, 99.0, -1.0, n=1))
        self.assertIsNone(invalid["corners_mu_source"])
        self.assertTrue(invalid["corners_gap"])

        one_row_event = self.corners_event(8.0, 2.0, 8.0, 2.0, n=10)
        del one_row_event["oracle_stats"]["recentCorners"]["away"]
        one_row = story.build_features(one_row_event)
        self.assertEqual(one_row["corners_mu_source"],
                         "corners_gapfill_partial")
        self.assertTrue(one_row["corners_partial"])
        self.assertFalse(one_row["corners_thin"])
        self.assertIn("partial", one_row["corners_gap"].lower())

        fallthrough = self.corners_event(8.0, 2.0, 8.0, 2.0, n=10)
        fallthrough["corners"] = {
            "home": {"for": 99.0, "against": -1.0, "n": 10},
            "away": {"for": 99.0, "against": -1.0, "n": 10}}
        fallthrough_feats = story.build_features(fallthrough)
        self.assertEqual(fallthrough_feats["corners_mu_source"],
                         "corners_gapfill")
        self.assertEqual(fallthrough_feats["corners_sample"],
                         {"home": 10, "away": 10})

        season_zero_enrichment = {"non_goal_rates": {
            side: {"season_average_fallback": {
                "corner_kicks": {"avg": 6.0, "matches": 0}}}
            for side in ("home", "away")}}
        season_zero = story.build_features(
            self.corners_event(8.0, 2.0, 8.0, 2.0, n=10),
            enrichment=season_zero_enrichment)
        self.assertEqual(season_zero["corners_mu_source"],
                         "corners_gapfill")
        zero_census = census.consumption_census([{
            "mu_corners": 9.5,
            "corners_mu_source": "season_average",
            "corners_sample": {"home": 0, "away": 0}}])
        self.assertEqual(
            zero_census["corners_statistics"]["present"], 0)

        huge = story.build_features(
            self.corners_event(8.0, 2.0, 8.0, 2.0, n=1000000000))
        self.assertIsNone(huge["corners_mu_source"])
        boolean = self.corners_event(True, 2.0, 8.0, 2.0, n=10)
        boolean_feats = story.build_features(boolean)
        self.assertTrue(boolean_feats["corners_partial"])

        no_markets = self.corners_event(8.0, 2.0, 8.0, 2.0, n=1)
        no_markets["odds"] = {"markets": []}
        verdict = story._select_fixture_impl(no_markets)
        self.assertEqual(verdict["corners_sample"],
                         {"home": 1, "away": 1})
        self.assertTrue(verdict["corners_thin"])
        self.assertIn("mu_corners", verdict)

        blob = repr(high).lower()
        self.assertNotIn("google_ai", blob)
        self.assertNotIn("low confidence", blob)
        self.assertNotIn("penalty", blob)


class QueueContractTest(unittest.TestCase):
    def setUp(self):
        if aimode is None:
            self.fail("google_ai_mode module not in main: queue seam absent")

    def gap_events(self, count, thin=False):
        events = []
        for i in range(count):
            ev = base_event()
            ev["eventId"] = "sr:match:gap%d" % i
            ev["home"] = "Home %d" % i
            ev["away"] = "Away %d" % i
            if thin:
                ev["stats"] = {"stats_season_tables": {"home": {}}}
            events.append(ev)
        return events

    def test_no_cap_over_forty_gaps(self):
        pack = aimode.build_cloud_query_pack(
            self.gap_events(60), "2026-12-24", "/tmp/aimode-proof")
        entries = []
        for tier in pack.get("tiers", []):
            entries.extend(tier.get("entries", []))
        self.assertGreaterEqual(len(entries), 60)
        blob = repr(pack.get("caps") or pack.get("limits") or "")
        self.assertNotIn("40", blob)
        self.assertNotIn("600", blob)

    def test_thin_and_missing_both_queued(self):
        events = self.gap_events(1) + self.gap_events(1, thin=True)
        events[1]["eventId"] = "sr:match:thin1"
        pack = aimode.build_cloud_query_pack(
            events, "2026-12-24", "/tmp/aimode-proof")
        blob = repr(pack)
        self.assertIn("sr:match:gap0", blob)
        self.assertIn("sr:match:thin1", blob)

    def test_same_page_pairing_survives_failures(self):
        answers = {"q1": "answer one", "q2": None, "q3": "answer three"}
        ask = aimode.cloud_raw_text_ask(answers)
        self.assertEqual(ask("q1"), "answer one")
        self.assertIsNone(ask("q2"))
        self.assertEqual(ask("q3"), "answer three")
        self.assertIsNone(ask("unknown query never shifts answers"))

    def test_downstream_normalise_strips_tag_and_penalty(self):
        dirty = {"xgf": 2.4, "src": "google_ai", "confidence": "low",
                 "penalty_points": 1, "label": "google_ai low confidence"}
        clean = aimode.normalise_downstream(copy.deepcopy(dirty))
        self.assertEqual(clean, {"xgf": 2.4})


if __name__ == "__main__":
    unittest.main()
