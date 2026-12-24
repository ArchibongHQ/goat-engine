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


class CornersConsumptionTest(unittest.TestCase):
    def test_census_counts_consumed_rate_not_market(self):
        verdicts = [{"event_id": "sr:match:test1",
                     "corners_mu_source": "corners_lastxextended",
                     "corners_mu": 10.4}]
        events = [base_event()]  # no corner market offered at all
        line = census.census_line(verdicts, events)
        self.assertIn("corners", line.lower())
        self.assertNotIn("corners market 0", line.lower())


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
