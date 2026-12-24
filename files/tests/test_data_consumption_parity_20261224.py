"""Data consumption parity regressions (24 Dec 2026 probe).

Attack rating constant 1.0 while enrichment goals-scored present,
expected-goals split none slate-wide, corner widening threshold 250
above the day's largest listing, weather values hidden behind
attached blocks, referee field absent, census counting attachments.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import data_consumption_census as dcc
import inventory_widening as iw
import tier1_ratings as t1


def enrichment(h_gs=2.0, a_gs=1.0, h_gc=1.0, a_gc=2.0):
    def v(x):
        return {"value": x, "source": "test"}
    return {"enrichment": {
        "attacking": {"home": {"goals_scored_per_match": v(h_gs)},
                      "away": {"goals_scored_per_match": v(a_gs)}},
        "defensive": {"home": {"goals_conceded_per_match": v(h_gc)},
                      "away": {"goals_conceded_per_match": v(a_gc)}},
    }}


class AttackParityTests(unittest.TestCase):
    def test_attack_reads_enrichment_goals_scored(self):
        comps = t1.team_components({}, enrichment(), 2.6, None)
        home = comps[("home", "home")]
        away = comps[("away", "away")]
        self.assertEqual(home["attack_source"], "goals_scored_enrichment")
        self.assertEqual(away["attack_source"], "goals_scored_enrichment")
        self.assertGreater(home["attack"], 1.0)
        self.assertLess(away["attack"], 1.0)
        self.assertNotEqual(home["attack"], away["attack"])

    def test_attack_absent_stays_league_mean_named(self):
        comps = t1.team_components({}, {"enrichment": {}}, 2.6, None)
        home = comps[("home", "home")]
        self.assertEqual(home["attack"], 1.0)
        self.assertEqual(home["attack_source"], "league_mean")
        self.assertTrue(any("attack: no xg/goals" in f
                            for f in home["fallbacks"]))

    def test_split_from_enrichment_rates_labelled_estimate(self):
        split = t1.expected_goals_split({}, enrichment())
        self.assertEqual(split["kind"], "goals_estimate")
        self.assertEqual(split["source"], "enrichment_goals_rates")
        self.assertEqual(split["home"], 2.0)
        self.assertEqual(split["away"], 1.0)
        self.assertEqual(split["total"], 3.0)

    def test_split_none_plain_reason_no_invented_xg(self):
        split = t1.expected_goals_split({}, {"enrichment": {}})
        self.assertEqual(split["kind"], "none")
        self.assertIsNone(split["total"])
        self.assertIn("no expected-goals split", split["reason"])

    def test_combined_xg_uses_enrichment_before_league_prior(self):
        val, band, src = t1.combined_xg({}, enrichment(), 2.6)
        self.assertEqual(src, "enrichment_goals_rates")
        self.assertEqual(val, 3.0)
        self.assertEqual(band, "strong")


def ev(eid, listing, detail=100, corners=False):
    markets = [{"name": "1X2", "group": "Main"}] * detail
    if corners:
        markets = markets + [{"name": "Total Corners",
                              "group": "Corners"}]
    return {"eventId": eid, "home": "H", "away": "A", "league": "L",
            "marketCount_listing": listing,
            "odds": {"markets": markets}}


class CornerProbeTests(unittest.TestCase):
    def test_listing_203_no_corners_is_refetch_candidate(self):
        # 23 Dec corners appeared at listings 203-209; 250 gate missed.
        # Unified with corners lane: no listing threshold, absence is
        # unconfirmed until a probe re-fetch; widening_plan probes the
        # largest catalogues first (test below).
        self.assertEqual(iw.classify_fixture(ev("e1", 203, detail=180))["status"],
                         "no_corners_unconfirmed")

    def test_largest_no_corners_probed_below_threshold(self):
        events = [ev("e%d" % i, 150 - i) for i in range(15)]
        plan, deferred = iw.widening_plan(events, budget=80)
        probes = [c for c in plan if c["status"] == "corners_probe"]
        self.assertEqual(len(probes), iw.CORNERS_PROBE_TOP_N)
        self.assertEqual(probes[0]["listing_markets"], 150)
        self.assertEqual(deferred, 0)

    def test_probe_outcome_not_offered_confirmed(self):
        events = [ev("e1", 229, detail=180)]
        report = iw.widen_events(
            events, pace_s=0,
            fetcher=lambda eid: ([{"name": "1X2", "group": "Main"}],
                                 "ok"))
        self.assertEqual(report["results"][0]["outcome"],
                         "not_offered_confirmed")
        self.assertFalse(report["results"][0]["corners_after"])


class CensusTests(unittest.TestCase):
    def test_attached_null_weather_counts_absent(self):
        rows = [{"weather": {"precipitation_mm": None,
                             "wind_speed_kmh": None,
                             "temperature_c": None,
                             "source": "met-norway", "present": False}},
                {"weather": {"precipitation_mm": 0.0,
                             "wind_speed_kmh": 12.6,
                             "temperature_c": 11.4,
                             "source": "met-norway", "present": True}}]
        census = dcc.consumption_census(rows)
        self.assertEqual(census["weather_values"]["present"], 1)
        self.assertEqual(census["weather_values"]["absent"], 1)

    def test_constant_and_absent_alarms_named(self):
        rows = [{"attack_home": 1.0, "attack_home_source": "goals",
                 "xg_kind": "none"} for _ in range(4)]
        census = dcc.consumption_census(rows)
        alarms = dcc.census_alarms(census)
        self.assertTrue(any("attack_goals constant" in a for a in alarms))
        self.assertTrue(any("expected_goals_split absent" in a
                            for a in alarms))
        self.assertTrue(any("referee absent" in a for a in alarms))

    def test_corner_market_from_events(self):
        events = [ev("e1", 229, corners=True), ev("e2", 200)]
        census = dcc.consumption_census([{}, {}], events)
        self.assertEqual(census["corner_market"]["present"], 1)
        self.assertEqual(census["corner_market"]["of"], 2)


class StoryConsumptionTests(unittest.TestCase):
    def test_weather_fallback_and_referee_field(self):
        import story_selector as ss
        enr = {"enrichment": {
            "match_context": {"weather": {
                "value": {"precipitation_mm": 0.0,
                          "wind_speed_kmh": 9.0,
                          "temperature_c": 14.0, "venue": "X"},
                "source": "met-norway", "retrieved_at": "t"}},
            "referee": {"referee": {"value": "A Referee",
                                    "source": "gismo"}}}}
        feats = ss.build_features({"eventId": "e1", "home": "H",
                                   "away": "A"}, enrichment=enr)
        self.assertTrue(feats["weather"]["present"])
        self.assertEqual(feats["weather"]["temperature_c"], 14.0)
        self.assertEqual(feats["referee"]["name"], "A Referee")
        self.assertTrue(feats["referee"]["present"])

    def test_referee_absent_plain_reason(self):
        import story_selector as ss
        feats = ss.build_features({"eventId": "e1", "home": "H",
                                   "away": "A"}, enrichment={})
        self.assertFalse(feats["referee"]["present"])
        self.assertIn("not publicly available",
                      feats["referee"]["reason"])


if __name__ == "__main__":
    unittest.main()
