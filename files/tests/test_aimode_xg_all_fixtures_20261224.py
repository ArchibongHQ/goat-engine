#!/usr/bin/env python3
"""AI Mode expected goals for every fixture, consumption traces.

Peter directive 24 Dec 2026 13:33 WAT: both teams every daily
fixture where structured xG is absent, no cap, gap-fill only,
and proof analysis actually consumes the data. Provenance law
since the 1 January 2027 trace: filled sides carry the
google_ai proxy label at weight 0.5, never measured real.
"""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import aimode_xg as ax
import oracle_bucket_stats
import story_selector
import tier1_ratings as t1


def event(home="Alpha FC", away="Beta FC", **over):
    ev = {"eventId": "sr:match:1", "home": home, "away": away,
          "league": "Premier League",
          "kickoff_wat": "2026-12-24 19:00:00+01:00",
          "marketCount_listing": 200, "odds": {"markets": []}}
    ev.update(over)
    return ev


def answer(team="Alpha FC", xgf=1.8, xga=0.9, n=12, **over):
    obj = {"team": team, "competition": "Premier League",
           "season": "2026/27", "matches_sample": n,
           "xg_for_per_match": xgf, "xg_against_per_match": xga,
           "xg_basis": "expected_goals", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha"]}
    obj.update(over)
    return obj


def cache_for(events, specs):
    queue = ax.build_team_queue(events)
    answers = {}
    for team, league, obj in specs:
        answers[ax.cache_key(team, league)] = obj
    cache, report = ax.ingest_answers(answers, queue)
    return cache, report


class Queue(unittest.TestCase):
    def test_complete_deduplicated_no_cap_both_teams(self):
        events = [event(), event(home="Alpha FC", away="Gamma FC",
                                 eventId="sr:match:2")]
        queue = ax.build_team_queue(events)
        self.assertEqual([q["team"] for q in queue],
                         ["Alpha FC", "Beta FC", "Gamma FC"])
        alpha = queue[0]
        self.assertEqual(len(alpha["fixtures"]), 2)
        self.assertIn("expected goals", alpha["query"])
        self.assertIn("Do not estimate", alpha["query"])
        pack = ax.query_pack(events, agents=2)
        self.assertIsNone(pack["cap"])
        self.assertEqual(pack["batch_plan"]["queries_total"], 3)
        self.assertEqual(sum(len(s) for s in
                             pack["batch_plan"]["shards"]), 3)

    def test_measured_side_never_queued(self):
        ev = event(external={"fotmob": {
            "xg_home": {"xg": 20.0, "xg_conceded": 10.0,
                        "played": 12}}})
        queue = ax.build_team_queue([ev])
        self.assertEqual([q["team"] for q in queue], ["Beta FC"])


class Parser(unittest.TestCase):
    def test_valid_record_clean_no_tag_no_confidence(self):
        record, reasons = ax.parse_answer(
            json.dumps(answer()), "Alpha FC")
        self.assertEqual(reasons, [])
        self.assertEqual(record["xgf"], 1.8)
        self.assertNotIn("google_ai", json.dumps(record))
        self.assertNotIn("confidence", record)
        self.assertNotIn("src", record)

    def test_batch1_alias_schema_accepted(self):
        obj = {"team": "Sharjah FC", "competition": "UAE Pro League",
               "matches": 10, "xgf_per_match": 1.64,
               "xga_per_match": 1.15,
               "source": "https://footystats.org/clubs/al-sharjah"}
        record, reasons = ax.parse_answer(obj, "Sharjah FC")
        self.assertEqual(reasons, [])
        self.assertEqual(record["n"], 10)

    def test_rejections_named(self):
        cases = [
            (answer(xg_basis="goals_scored"), "not expected_goals"),
            (answer(team="Other FC"), "wrong_team"),
            (answer(xgf=9.9), "outside plausible"),
            (answer(n=2), "below minimum"),
            (answer(source_urls=[]), "no source url"),
            (answer(xg_for_total=30.0), "disagrees"),
            (answer(identity_flag="source slug fc-masr does not "
                                  "match Zed FC"),
             "identity_quarantine"),
        ]
        for obj, needle in cases:
            record, reasons = ax.parse_answer(obj, "Alpha FC")
            self.assertIsNone(record, obj)
            self.assertTrue(any(needle in r for r in reasons),
                            (needle, reasons))

    def test_unavailable_and_null_are_honest_missing(self):
        record, reasons = ax.parse_answer(
            answer(xg_basis="unavailable", xg_for_per_match=None,
                   xg_against_per_match=None), "Alpha FC")
        self.assertIsNone(record)
        self.assertTrue(reasons[0].startswith("unavailable"))
        record, reasons = ax.parse_answer(
            {"team": "Eskisehirspor", "competition": "3. Lig",
             "matches": 17, "xgf_per_match": None,
             "xga_per_match": None,
             "source": "https://footystats.org/clubs/eskisehirspor"},
            "Eskisehirspor")
        self.assertIsNone(record)
        self.assertTrue(any("missing" in r for r in reasons))

    def test_totals_derive_rates(self):
        record, reasons = ax.parse_answer(answer(
            xg_for_per_match=None, xg_against_per_match=None,
            xg_for_total=21.6, xg_against_total=10.8), "Alpha FC")
        self.assertEqual(reasons, [])
        self.assertEqual((record["xgf"], record["xga"]), (1.8, 0.9))


class ApplyAndConsume(unittest.TestCase):
    def filled(self, home_xgf=1.8, away_xgf=1.2):
        ev = event()
        cache, report = cache_for([ev], [
            ("Alpha FC", "Premier League",
             answer(xgf=home_xgf, xga=0.9)),
            ("Beta FC", "Premier League",
             answer(team="Beta FC", xgf=away_xgf, xga=1.4)),
        ])
        self.assertEqual(len(report["accepted"]), 2)
        census = ax.apply_to_events([ev], cache)
        return ev, census

    def test_apply_gap_fill_census_and_bucket(self):
        ev, census = self.filled()
        self.assertEqual(census["sides_filled"], 2)
        self.assertEqual(census["fixtures_both_sides"], 1)
        self.assertEqual(ev["xg"]["home"]["xgf"], 1.8)
        pair, missing = oracle_bucket_stats.derive_oracle_xg(ev)
        self.assertEqual(missing, [])
        self.assertEqual(pair["away"]["xga"], 1.4)

    def test_measured_side_never_overwritten(self):
        ev = event(xg={"home": {"xgf": 2.2, "xga": 0.7, "n": 15,
                                "src": "fotmob"}})
        cache, _ = cache_for([ev], [
            ("Beta FC", "Premier League",
             answer(team="Beta FC", xgf=1.2, xga=1.4))])
        ax.apply_to_events([ev], cache)
        self.assertEqual(ev["xg"]["home"]["xgf"], 2.2)
        self.assertEqual(ev["xg"]["away"]["xgf"], 1.2)

    def test_absent_stays_named_unavailable(self):
        ev = event()
        census = ax.apply_to_events([ev], {})
        self.assertEqual(census["sides_filled"], 0)
        self.assertEqual(len(census["still_missing"]), 2)
        self.assertIn("not publicly available",
                      census["still_missing"][0]["reason"])
        split = t1.expected_goals_split(ev, None)
        self.assertEqual(split["kind"], "none")

    def test_tier1_split_and_rating_trace(self):
        low, _ = self.filled(home_xgf=0.8, away_xgf=0.7)
        high, _ = self.filled(home_xgf=2.4, away_xgf=2.1)
        split_low = t1.expected_goals_split(low, None)
        split_high = t1.expected_goals_split(high, None)
        self.assertEqual(split_low["kind"], "proxy")
        self.assertEqual(split_low["source"], "google_ai")
        self.assertLess(split_low["total"], split_high["total"])
        rate_low = t1.rate_fixture(low, {}, None, None)
        rate_high = t1.rate_fixture(high, {}, None, None)
        self.assertEqual(rate_low["attack_home_source"], "google_ai")
        self.assertEqual(rate_low["xg_source"], "google_ai")
        self.assertLess(rate_low["lam_total"], rate_high["lam_total"])
        self.assertLess(rate_low["p_model_pct"],
                        rate_high["p_model_pct"])
        self.assertLess(rate_low["combined_xg"],
                        rate_high["combined_xg"])

    def test_story_features_trace_proxy_weight(self):
        low, _ = self.filled(home_xgf=0.8, away_xgf=0.7)
        high, _ = self.filled(home_xgf=2.4, away_xgf=2.1)
        feats_low = story_selector.build_features(copy.deepcopy(low))
        feats_high = story_selector.build_features(
            copy.deepcopy(high))
        self.assertEqual(feats_low["xg_home_pg"], 0.8)
        self.assertEqual(feats_high["xg_home_pg"], 2.4)
        self.assertEqual(feats_high["xg_w_home"], 0.5)
        self.assertEqual(feats_high["xg_w_away"], 0.5)
        self.assertEqual(feats_high["xg_kind"], "proxy")
        self.assertEqual(feats_high["xg_source"], "google_ai")
        self.assertTrue(feats_high["xg_pair_complete"])
        lam_low = story_selector.stats_lambdas(feats_low)
        lam_high = story_selector.stats_lambdas(feats_high)
        self.assertLess(sum(lam_low), sum(lam_high))

    def test_partial_pair_single_side_consumed_split_named(self):
        ev = event()
        cache, _ = cache_for([ev], [
            ("Alpha FC", "Premier League", answer())])
        census = ax.apply_to_events([ev], cache)
        self.assertEqual(census["sides_filled"], 1)
        split = t1.expected_goals_split(ev, None)
        self.assertIn("home only", split["reason"])
        feats = story_selector.build_features(copy.deepcopy(ev))
        self.assertEqual(feats["xg_home_pg"], 1.8)
        self.assertFalse(feats["xg_pair_complete"])

    def test_live_batches_24dec_counts(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "fixtures",
                            "cloud_xg_batches_2026-12-24.json")
        with open(path) as f:
            batches = json.load(f)["batches"]
        answers, events = {}, []
        for batch in batches:
            for fx in batch["fixtures"]:
                home, away = fx["teams"][0]["team"], fx["teams"][1]["team"]
                events.append(event(home=home, away=away,
                                    eventId=fx["fixture"]))
                for t in fx["teams"]:
                    answers[ax.cache_key(t["team"],
                                         "Premier League")] = t
        # League key is uniform here only to exercise the parser;
        # production keys carry each fixture league.
        queue = [{"cache_key": k, "team": v["team"], "query": ""}
                 for k, v in answers.items()]
        cache, report = ax.ingest_answers(answers, queue)
        self.assertEqual(len(answers), 24)
        self.assertEqual(len(report["accepted"]), 22)
        rejected = " ".join(
            r for rs in report["rejected"].values() for r in rs)
        self.assertIn("identity_quarantine", rejected)
        self.assertIn("missing", rejected)
        for entry in cache.values():
            self.assertNotIn("google_ai",
                             json.dumps(entry["record"]))

    def test_refused_overwrite(self):
        ev = event()
        queue = ax.build_team_queue([ev])
        key = ax.cache_key("Alpha FC", "Premier League")
        cache, _ = ax.ingest_answers({key: answer()}, queue)
        cache2, report = ax.ingest_answers(
            {key: answer(xgf=2.9)}, queue, cache)
        self.assertEqual(report["refused_overwrite"], [key])
        self.assertEqual(cache2[key]["record"]["xgf"], 1.8)


if __name__ == "__main__":
    unittest.main()
