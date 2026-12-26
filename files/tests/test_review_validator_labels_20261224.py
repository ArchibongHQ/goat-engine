#!/usr/bin/env python3
"""Review findings 8-12 and 15: validator facts, labels, readers."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_consumption_census as dcc  # noqa: E402
import google_ai_mode as gam  # noqa: E402
import story_selector  # noqa: E402
import tier1_ratings as t1  # noqa: E402
import xg_provenance  # noqa: E402

DATE = "2026-12-24"


def event(**over):
    ev = {"eventId": "sr:match:1", "home": "Alpha FC",
          "away": "Beta FC", "league": "Test League",
          "season": "2026/27",
          "kickoff_wat": DATE + "T20:00:00+01:00",
          "marketCount_listing": 100, "stats": {}}
    ev.update(over)
    return ev


def record(team="Alpha FC", **over):
    row = {"team": team, "xgf": 1.6, "xga": 1.0, "matches": 12,
           "competition": "Test League", "season": "2026/27",
           "metric_kind": "measured_xg", "as_of": "2026-12-23",
           "source_urls": ["https://footystats.org/clubs/alpha-fc"]}
    row.update(over)
    return row


class ValidatorFacts(unittest.TestCase):
    def validate(self, row, **kw):
        kw.setdefault("competition", "Test League")
        kw.setdefault("season", "2026/27")
        return gam.validated_xg_record(
            row, "Alpha FC", kickoff=DATE, **kw)

    def test_named_team_season_competition_source_asof_required(self):
        cases = [
            (record(team=None), "wrong_team"),
            (record(season=None), "season_missing"),
            (record(competition=None), "competition_missing"),
            (record(as_of=None), "as_of_missing"),
            (record(source_urls=[
                "https://footystats.org/clubs/fc-masr"]),
             "source_identity_mismatch"),
        ]
        for row, reason in cases:
            payload, why = self.validate(row)
            self.assertIsNone(payload, row)
            self.assertIn(reason, why)

    def test_retrieval_dated_current_season_evidence_accepted(self):
        # Peter directive 24 Dec 2026: use the data. Evidence
        # retrieved on a named day from a current-season club page
        # is as of that day, and unstated season means the expected
        # current season. A stated prior season still quarantines
        # in the next test.
        payload, why = self.validate(record(
            season=None, as_of=None, fetched_at=DATE))
        self.assertIsNotNone(payload, why)
        self.assertEqual(payload["season"], "2026/27")
        self.assertEqual(payload["as_of"], DATE)

    def test_prior_season_and_stale_asof_quarantine(self):
        payload, why = self.validate(record(season="2025/26"))
        self.assertIsNone(payload)
        self.assertIn("season_mismatch", why)
        payload, why = self.validate(record(
            as_of="2026-11-24", fetched_at=DATE))
        self.assertIsNone(payload)
        self.assertIn("as_of_stale", why)

    def test_existing_reference_aliases_passed(self):
        payload, why = self.validate(
            record(team="Alpha"), aliases=["Alpha"],
            existing={"xgf": 1.5, "xga": 1.0})
        self.assertIsNone(payload)
        self.assertEqual(why, ["not_needed_existing"])
        payload, why = self.validate(
            record(team="Alpha", xgf=2.6), aliases=["Alpha"],
            reference={"goals_for": 0.8, "goals_against": 1.0})
        self.assertIsNone(payload)
        self.assertIn("contradicts_gismo_goals_for", why)


class CacheAndEligibility(unittest.TestCase):
    def test_structured_label_cache_always_validates(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "google_ai_mode" / "xg"
            cache.mkdir(parents=True)
            (cache / "ai_mode_xg.json").write_text(json.dumps({
                "alpha fc": {"team": "Alpha FC", "xgf": 9.9,
                             "xga": 9.9, "src": "fotmob"}}))
            applied = gam.apply_backfill_to_events(
                [event()], DATE, tmp)
        self.assertNotIn("home", applied["events"][0].get("xg") or {})
        self.assertEqual(applied["consumed"]["xg_teams"], 0)
        self.assertTrue(applied["consumed"]["xg_quarantined"])

    def test_supplied_structured_side_not_backfill_consumed(self):
        structured = {"alpha fc": {
            "team": "Alpha FC", "xgf": 1.7, "xga": 0.9, "n": 12,
            "src": "fotmob", "competition": "Test League",
            "season": "2026/27"}}
        with tempfile.TemporaryDirectory() as tmp:
            applied = gam.apply_backfill_to_events(
                [event()], DATE, tmp, structured_xg=structured)
        row = applied["events"][0]
        self.assertEqual(row["xg"]["home"]["xgf"], 1.7)
        self.assertEqual(row["xg"]["home"]["src"], "fotmob")
        self.assertEqual(applied["consumed"]["xg_teams"], 0)
        self.assertNotIn("xg", row.get("backfill_fields") or [])

    def test_pack_women_youth_reserve_in_simulated_named_out(self):
        events = [
            event(eventId="sr:match:1", home="Alpha Women",
                  away="Beta U21", league="Women League"),
            event(eventId="sr:match:2", home="Gamma Reserves",
                  away="Delta B", league="Reserve League"),
            event(eventId="sr:match:3", home="Alpha Srl",
                  away="Beta Srl", league="SRL"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            pack = gam.build_cloud_query_pack(events, DATE, tmp)
        shared = pack["tiers"][1]["entries"]
        stats = pack["tiers"][0]["entries"]
        self.assertEqual({e["eventId"] for e in shared},
                         {"sr:match:1", "sr:match:2"})
        self.assertEqual({e["eventId"] for e in stats},
                         {"sr:match:1", "sr:match:2"})
        self.assertEqual(pack["excluded_fixtures"], [{
            "eventId": "sr:match:3", "reason": "srl_simulated"}])


class StoryReader(unittest.TestCase):
    def test_fotmob_total_without_played_never_divides_by_backfill_n(self):
        ev = event(
            external={"fotmob": {"xg_home": {
                "xg": 20.0, "xg_conceded": 10.0}}},
            xg={"home": {"xgf": 1.2, "xga": 0.8, "n": 10,
                         "src": "backfill_xg"}})
        feats = story_selector.build_features(copy.deepcopy(ev))
        self.assertEqual(feats["xg_home_pg"], 1.2)
        self.assertEqual(feats["xg_home_source"], "backfill_xg")
        self.assertEqual(feats["xg_home_sample"], 10)
        self.assertEqual(feats["ah_src"], "backfill_xg")
        priced = story_selector.pool_price(
            story_selector.index_inventory(ev), feats)
        self.assertNotIn("fotmob-xg", json.dumps(priced))

    def test_mixed_fd_and_backfill_pair_weight_is_weaker_side(self):
        ev = event(
            football_data={"xg": {
                "home_season_xg_for": 1.8,
                "home_season_xg_against": 0.9}},
            xg={"away": {"xgf": 1.1, "xga": 1.4, "n": 9,
                         "src": "backfill_xg"}})
        feats = story_selector.build_features(copy.deepcopy(ev))
        self.assertEqual(feats["xg_w_home"], 0.5)
        self.assertEqual(feats["xg_w_away"], 1.0)
        self.assertEqual(feats["xg_w_used"], 0.5)
        self.assertEqual(feats["xg_home_source"], "football-data")
        self.assertEqual(feats["xg_away_source"], "backfill_xg")
        self.assertEqual(feats["xg_away_sample"], 9)
        # No venue count on the football-data row means the
        # sample stays missing. It is never invented as eight.
        self.assertIsNone(feats["xg_home_sample"])

    def test_event_block_without_source_is_not_stamped_trusted(self):
        ev = event(xg={
            "home": {"xgf": 1.6, "xga": 1.0, "n": 10},
            "away": {"xgf": 1.2, "xga": 1.4, "n": 10}})
        feats = story_selector.build_features(copy.deepcopy(ev))
        self.assertEqual(feats["xg_home_source"], "none")
        self.assertEqual(feats["xg_away_source"], "none")


class Tier1AndLabels(unittest.TestCase):
    def enrichment(self):
        return {"enrichment": {
            "attacking": {
                "home": {"goals_scored_per_match": {"value": 1.0}},
                "away": {"goals_scored_per_match": {"value": 1.0}}},
            "defensive": {
                "home": {"goals_conceded_per_match": {"value": 1.0}},
                "away": {"goals_conceded_per_match": {"value": 1.0}}}}}

    def test_backfill_xg_before_enrichment_goals_mutation_moves(self):
        base = event()
        low = event(xg={"home": {"xgf": 0.6, "xga": 1.8, "n": 12,
                                 "src": "backfill_xg"}})
        high = event(xg={"home": {"xgf": 2.4, "xga": 0.7, "n": 12,
                                  "src": "backfill_xg"}})
        comp = lambda ev: t1.team_components(  # noqa: E731
            ev, self.enrichment(), 2.6, {"home": 1.3, "away": 1.3}
            )[("home", "home")]
        self.assertEqual(comp(base)["attack_source"],
                         "goals_scored_enrichment")
        self.assertEqual(comp(low)["attack_source"], "backfill_xg")
        self.assertEqual(comp(low)["defence_source"], "backfill_xg")
        self.assertLess(comp(low)["attack"], comp(high)["attack"])
        self.assertGreater(comp(low)["defence"],
                           comp(high)["defence"])

    def test_canonical_labels_defined_once_no_downstream_tag(self):
        self.assertEqual(xg_provenance.BACKFILL_XG_LABEL,
                         "backfill_xg")
        self.assertEqual(xg_provenance.BACKFILL_LABEL, "backfill")
        ev = event(xg={
            "home": {"xgf": 1.6, "xga": 1.0, "n": 12,
                     "src": "backfill_xg"},
            "away": {"xgf": 1.2, "xga": 1.4, "n": 11,
                     "src": "backfill_xg"}})
        feats = story_selector.build_features(copy.deepcopy(ev))
        split = t1.expected_goals_split(ev, {})
        self.assertEqual(feats["xg_source"], "backfill_xg")
        self.assertEqual(feats["ah_src"], "backfill_xg")
        self.assertEqual(split["source"], "backfill_xg")
        blob = json.dumps({"event": ev, "feats": feats,
                           "split": split}).lower()
        for banned in ("google_ai", "low-confidence",
                       "low confidence", "penalty"):
            self.assertNotIn(banned, blob)

    def test_census_injuries_label_only_when_backfill_marked(self):
        verdict = {"injuries": {
            "home": {"status": "listed"},
            "away": {"status": "none_reported"}}}
        census = dcc.consumption_census([verdict])
        self.assertNotEqual(
            census["injuries"]["sources"], ["backfill"])
        verdict["backfill_fields"] = ["injuries"]
        census = dcc.consumption_census([verdict])
        self.assertEqual(census["injuries"]["sources"], {"backfill": 1})


if __name__ == "__main__":
    unittest.main()
