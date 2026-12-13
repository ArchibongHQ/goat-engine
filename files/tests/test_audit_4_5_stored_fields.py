#!/usr/bin/env python3
"""Audit fixes 4-5 (13 Dec 2026): use-or-drop stored-not-used fields and
orphaned season families.

Fix 4: the book's own outcome `probability` gets a devig cross-check,
`lastOddsChangeTime` gets a staleness signal, favourite/farNearOdds
main-line flags and earlyPayoutMarkets are stored + surfaced, and the
listing identity fields (tournament/category/team ids, venue,
bookingStatus, eventSource) are kept in fixtures/events instead of
name-only joins. Odds `retrieved_at` is the true fetch time (raw cache
mtime), not flatten time.

Fix 5: stats_season_referees + stats_season_topcards join SEASON_QUERIES
(they were orphaned dead cache from a warm step); the referees payload
is identity-only (verified 13 Dec: _id/name/birthdate/nationality, no
cards/game), so the distil keeps the roster + whether the match referee
is on it, and topcards distils the season card leaders. The stale
"no gismo query returns referee averages" note is corrected (averages
come from the livescore prep join; gismo referees are identity-only).
Funfacts typed facts[] are kept typed.

Run: cd files && python3 -m unittest tests.test_audit_4_5_stored_fields -v
"""
import os
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    with open(os.path.join(STAGE, name), encoding="utf-8") as fh:
        return fh.read()


class TestBookProbabilityCrosscheck(unittest.TestCase):
    def test_consistent_market_not_flagged(self):
        from book_signals import book_probability_crosscheck
        markets = [{"name": "1X2", "desc": "1X2",
                    "outcomes": {"Home": 2.0, "Draw": 3.0, "Away": 4.0},
                    "outcomes_probability": {"Home": 0.462, "Draw": 0.308,
                                             "Away": 0.231}}]
        out = book_probability_crosscheck(markets)
        self.assertEqual(out["markets_checked"], 1)
        self.assertEqual(out["flagged_markets"], 0)
        # book margin: probabilities sum to ~1.001 -> margin ~0
        self.assertAlmostEqual(out["median_book_margin"], 0.001, places=3)

    def test_inconsistent_market_flagged(self):
        from book_signals import book_probability_crosscheck
        markets = [{"name": "1X2", "desc": "1X2",
                    "outcomes": {"Home": 2.0, "Away": 2.0},
                    "outcomes_probability": {"Home": 0.80, "Away": 0.20}}]
        out = book_probability_crosscheck(markets)
        self.assertEqual(out["flagged_markets"], 1)
        self.assertGreater(out["max_deviation"], 0.10)
        self.assertEqual(out["worst_market"], "1X2")

    def test_no_probabilities_returns_none(self):
        from book_signals import book_probability_crosscheck
        self.assertIsNone(book_probability_crosscheck(
            [{"name": "1X2", "outcomes": {"Home": 2.0}}]))
        self.assertIsNone(book_probability_crosscheck([]))


class TestOddsStaleness(unittest.TestCase):
    def test_fresh_and_stale_buckets(self):
        from book_signals import odds_staleness
        # retrieved 2026-12-13T02:49:00Z; changed 10 min before -> fresh/steam
        fresh = odds_staleness(1797129540000, "2026-12-13T02:49:00Z")
        self.assertEqual(fresh["bucket"], "fresh")
        self.assertTrue(fresh["recently_moved"])
        # changed 12h before retrieval -> stale
        stale = odds_staleness(1797129540000 - 12 * 3600 * 1000,
                               "2026-12-13T02:49:00Z")
        self.assertEqual(stale["bucket"], "stale")
        self.assertFalse(stale["recently_moved"])
        self.assertAlmostEqual(stale["age_hours_at_retrieval"], 12.17, places=1)

    def test_missing_inputs_none(self):
        from book_signals import odds_staleness
        self.assertIsNone(odds_staleness(None, "2026-12-13T02:49:00Z"))
        self.assertIsNone(odds_staleness(1797129540000, None))


class TestMainLineAndEarlyPayout(unittest.TestCase):
    def test_main_line_markets_from_flags(self):
        from book_signals import main_line_markets
        markets = [
            {"name": "Over/Under", "desc": "Over/Under", "favourite": 1,
             "farNearOdds": 1, "outcomes": {"Over 2.5": 1.9}},
            {"name": "Over/Under", "desc": "Over/Under", "favourite": 0,
             "farNearOdds": -1, "outcomes": {"Over 4.5": 5.0}},
        ]
        out = main_line_markets(markets)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["outcomes"], ["Over 2.5"])

    def test_early_payout_summary_supported_only(self):
        from book_signals import early_payout_summary
        raw = [{"name": "1X2", "earlyPayoutMarkets": [
            {"name": "2UP", "mappedMarketId": "60100", "supported": True},
            {"name": "1UP", "mappedMarketId": "60200", "supported": False}]},
               {"name": "Over/Under", "earlyPayoutMarkets": []}]
        out = early_payout_summary(raw)
        self.assertEqual(out["markets_with_early_payout"], 1)
        self.assertEqual(out["supported"], [{"market": "1X2", "name": "2UP",
                                             "mapped_market_id": "60100"}])

    def test_listing_identity(self):
        from book_signals import listing_identity
        tourn = {"id": "sr:tournament:17", "name": "Premier League",
                 "categoryId": "sr:category:1", "categoryName": "England"}
        ev = {"homeTeamId": "sr:competitor:42", "awayTeamId": "sr:competitor:60",
              "gameId": "22830", "fixtureVenue": {"name": "Emirates Stadium"},
              "bookingStatus": "Booked", "topTeam": True,
              "eventSource": {"preMatchSource": {"sourceType": "BET_RADAR"}}}
        out = listing_identity(tourn, ev)
        self.assertEqual(out["tournament_id"], "sr:tournament:17")
        self.assertEqual(out["category_id"], "sr:category:1")
        self.assertEqual(out["home_team_id"], "sr:competitor:42")
        self.assertEqual(out["venue"], "Emirates Stadium")
        self.assertEqual(out["booking_status"], "Booked")
        self.assertEqual(out["event_source"], "BET_RADAR")


class TestSeasonDistil(unittest.TestCase):
    def test_referees_roster_identity_only(self):
        from book_signals import distil_season_referees
        doc = [{"data": {"referees": {
            "67998": {"_id": 67998, "name": "Rodak Karsic, Sanja",
                      "nationality": {"name": "Croatia"}},
            "70551": {"_id": 70551, "name": "Projkovska, Ivana"}}}}]
        out = distil_season_referees(doc, match_referee_id=67998)
        self.assertEqual(out["roster_size"], 2)
        self.assertTrue(out["match_referee_in_roster"])
        self.assertEqual(out["match_referee"]["name"], "Rodak Karsic, Sanja")
        # identity-only payload: no cards/game may be invented
        self.assertNotIn("cards_per_game", out)

    def test_topcards_leaders(self):
        from book_signals import distil_season_topcards
        doc = [{"data": {"players": [
            {"player": {"name": "Bright, Yannick"},
             "total": {"yellow_cards": 5, "red_cards": 2, "matches": 27}},
            {"player": {"name": "Other, Player"},
             "total": {"yellow_cards": 8, "red_cards": 0, "matches": 20}}]}}]
        out = distil_season_topcards(doc)
        self.assertEqual(out[0]["name"], "Other, Player")
        self.assertEqual(out[0]["cards_per_match"], 0.4)

    def test_funfacts_typed_kept(self):
        from book_signals import distil_funfacts_typed
        doc = [{"data": {"funfacts": ["A sentence."],
                         "facts": [{"_id": 1, "_typeid": 24,
                                    "sentence": "A sentence."}]}}]
        self.assertEqual(distil_funfacts_typed(doc),
                         [{"type_id": 24, "sentence": "A sentence."}])


class TestWiring(unittest.TestCase):
    def test_season_queries_include_orphans(self):
        for name in ("acquire.py", "early_acquire_stats.py"):
            src = _read(name)
            self.assertIn('"stats_season_referees"', src, name)
            self.assertIn('"stats_season_topcards"', src, name)

    def test_sweep_keeps_listing_identity(self):
        src = _read("sweep.py")
        self.assertIn("listing_identity", src)

    def test_enrich_consumes_signals_and_drops_stale_note(self):
        src = _read("enrich_v2.py")
        self.assertIn("book_probability_crosscheck", src)
        self.assertIn("odds_staleness", src)
        self.assertIn("funfacts_typed", src)
        self.assertNotIn("No gismo query returns per-referee card averages",
                         src)
        self.assertNotIn("no gismo query returns them", src)

    def test_acquire_true_fetch_timestamp(self):
        src = _read("acquire.py")
        self.assertIn("_odds_fetched_at", src)


if __name__ == "__main__":
    unittest.main()
