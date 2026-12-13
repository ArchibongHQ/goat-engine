"""Audit fixes 6-7 (13 Dec 2026 data-completeness audit).

6: avg-squad formation feeds story formation honestly (present-only,
   unconfirmed half prior, provenance); player markets explicit
   non-goal; avg-squad players[] distilled/surfaced, never priced.
7: listing odds snapshot kept + freshness cross-check vs detail;
   Stage-1 retry key reads the fixtures.json shape (``markets``).
"""
import os
import sys
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)


def _src(name):
    with open(os.path.join(FILES, name), encoding="utf-8") as f:
        return f.read()


class TestFormationProvenance(unittest.TestCase):
    def test_lineups_source_carried(self):
        from formation_input import formation_from_lineups
        out = formation_from_lineups({
            "home": {"formation": "4-3-3", "confirmed": False,
                     "source": "sportradar gismo stats_team_averagesquad"},
            "away": {"formation": "5-3-2", "confirmed": True,
                     "source": "confirmed XI"}})
        self.assertEqual(out["home"]["source"],
                         "sportradar gismo stats_team_averagesquad")
        # unconfirmed -> half prior: offensive corners 1.04 -> 1.02
        self.assertEqual(out["home"]["corners_mult"], 1.02)
        self.assertEqual(out["away"]["corners_mult"], 0.97)
        self.assertFalse(out["home"]["missing"])

    def test_missing_stays_league_mean(self):
        from formation_input import formation_from_lineups
        out = formation_from_lineups({"home": {"formation": None}})
        self.assertTrue(out["home"]["missing"])
        self.assertEqual(out["home"]["goals_mult"], 1.0)


class TestAdapterFormation(unittest.TestCase):
    def test_avg_squad_formation_becomes_unconfirmed_lineups(self):
        from ne2_packet_adapter import enrichment_for
        enr = enrichment_for({
            "distill_additions": {"formation": {"home": "4-3-3",
                                                "away": None}},
            "enrichment": {}})
        lu = enr["lineups"]
        self.assertEqual(lu["home"]["formation"], "4-3-3")
        self.assertFalse(lu["home"]["confirmed"])
        self.assertIn("averagesquad", lu["home"]["source"])
        self.assertNotIn("away", lu)  # absent stays absent, never invented

    def test_existing_lineups_win_over_avg_squad(self):
        from ne2_packet_adapter import enrichment_for
        enr = enrichment_for({
            "lineups": {"home": {"formation": "3-5-2", "confirmed": True,
                                 "source": "confirmed XI"}},
            "distill_additions": {"formation": {"home": "4-3-3",
                                                "away": "4-4-2"}},
            "enrichment": {}})
        self.assertEqual(enr["lineups"]["home"]["formation"], "3-5-2")
        self.assertTrue(enr["lineups"]["home"]["confirmed"])
        self.assertEqual(enr["lineups"]["away"]["formation"], "4-4-2")

    def test_no_formation_no_lineups(self):
        from ne2_packet_adapter import enrichment_for
        enr = enrichment_for({"distill_additions": {"formation": {}},
                              "enrichment": {}})
        self.assertIsNone(enr["lineups"])


class TestStoryFormationFallback(unittest.TestCase):
    def test_build_features_uses_distill_formation(self):
        import story_selector as ss
        feats = ss.build_features(
            {"home": "A", "away": "B", "odds": {"markets": []}},
            enrichment={"distill_additions":
                        {"formation": {"home": "4-3-3", "away": "5-4-1"}}})
        form = feats["formation"]
        self.assertFalse(form["home"]["missing"])
        self.assertEqual(form["home"]["corners_mult"], 1.02)  # half prior
        self.assertIn("averagesquad", form["home"]["source"])
        self.assertFalse(feats["formation_thin"])


class TestPlayerNonGoal(unittest.TestCase):
    def test_register_explicit_non_goal(self):
        import market_register as mr
        self.assertIn("player_props", mr.NON_GOALS)
        self.assertIn("anytime_goalscorer", mr.NON_GOALS)
        for name in ("Player Shots", "Anytime Goalscorer"):
            row = mr.classify_market(name)
            self.assertEqual(row["stage"], "record_only", name)
            self.assertFalse(row["analysable"], name)

    def test_distill_players(self):
        # enrich_v2 is a script; import would run it. Source-level pin:
        # distill_additions must read players[] into avg_squad_players.
        for name in ("enrich_v2.py", "early_enrich_v2.py"):
            src = _src(name)
            self.assertIn("avg_squad_players", src, name)
            self.assertIn('aq.get("players")', src, name)

    def test_report_honesty_row(self):
        src = _src("build_report.py")
        self.assertIn("player markets not priced", src)
        self.assertIn("avg_squad_players", src)


class TestListingSnapshot(unittest.TestCase):
    EV = {"totalMarketSize": 1945, "markets": [
        {"id": "1", "name": "1X2", "desc": "1X2", "status": 0,
         "lastOddsChangeTime": 111,
         "outcomes": [{"desc": "Home", "odds": "1.69", "isActive": 1},
                      {"desc": "Draw", "odds": "4.16", "isActive": 1},
                      {"desc": "Away", "odds": "5.29", "isActive": 0}]},
        {"id": "18", "name": "Over/Under", "desc": "Over/Under",
         "specifier": "total=2.5", "status": 0,
         "outcomes": [{"desc": "Over 2.5", "odds": "1.90"},
                      {"desc": "Under 2.5", "odds": "1.90"}]}]}

    def test_flatten_keeps_specifier_and_active(self):
        from listing_snapshot import flatten_listing_markets
        snap = flatten_listing_markets(self.EV)
        self.assertEqual(len(snap), 2)
        self.assertEqual(snap[1]["specifier"], "total=2.5")
        self.assertEqual(snap[0]["outcomes"]["Home"], 1.69)
        self.assertEqual(snap[0]["inactive_outcomes"], ["Away"])

    def test_freshness_check_detects_move(self):
        from listing_snapshot import (flatten_listing_markets,
                                      listing_freshness_check)
        snap = flatten_listing_markets(self.EV)
        detail = [{"id": "1", "name": "1X2", "desc": "1X2",
                   "outcomes": {"Home": 1.80, "Draw": 4.16, "Away": 5.29}},
                  {"id": "18", "name": "Over/Under", "desc": "Over/Under",
                   "specifier": "total=2.5",
                   "outcomes": {"Over 2.5": 1.90, "Under 2.5": 1.90}}]
        chk = listing_freshness_check(snap, detail)
        self.assertEqual(chk["compared_outcomes"], 5)
        self.assertEqual(chk["moved_outcomes"], 1)
        self.assertTrue(chk["detail_differs_from_listing"])
        same = listing_freshness_check(snap, [
            dict(m, outcomes=dict(m["outcomes"])) for m in snap])
        self.assertEqual(same["moved_outcomes"], 0)
        self.assertFalse(same["detail_differs_from_listing"])

    def test_freshness_no_snapshot_is_none(self):
        from listing_snapshot import listing_freshness_check
        self.assertIsNone(listing_freshness_check(None, []))
        self.assertIsNone(listing_freshness_check([], []))

    def test_listing_count_reads_fixtures_shape(self):
        from listing_snapshot import listing_market_count
        self.assertEqual(listing_market_count({"markets": 1945}), 1945)
        self.assertEqual(
            listing_market_count({"marketCount_listing": 12}), 12)
        self.assertEqual(
            listing_market_count({"totalMarketSize": 9}), 9)
        self.assertEqual(listing_market_count({}), 0)
        self.assertEqual(listing_market_count({"markets": [1, 2]}), 0)

    def test_sweep_and_acquire_wired(self):
        sweep = _src("sweep.py")
        self.assertIn("listing_markets", sweep)
        self.assertIn("flatten_listing_markets", sweep)
        acq = _src("acquire.py")
        self.assertIn("listing_market_count", acq)
        self.assertIn("listing_freshness", acq)
        # dead key no longer the retry gate
        self.assertNotIn(
            'if not _has_markets(js) and (ev.get("marketCount_listing")',
            acq)


if __name__ == "__main__":
    unittest.main()
