"""Tests for Oracle native statistics acquisition into the bucket.

Doctrine under test, in Peter's words from 20 Dec 2026: Oracle
works the way it was imported, with no modifications and nothing
changed. The only work around Oracle is the joining work that makes
it work with GOAT as a whole. This lane wires Oracle native
statistics acquisition into the frozen bucket, so Oracle exactly
as imported receives the native inputs it needs from the same
bucket GOAT uses. Missing features are named honestly rather than
invented.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producers as producers
import oracle_adapter as adapter
import oracle_bucket_stats as bucket_stats

NOW = 1797762000  # 2026-12-20 09:00 West Africa Time
KICKOFF_UTS = 1797775200  # 2026-12-20 14:00 UTC


def _match(uid_home, uid_away, home_goals, away_goals, uts,
           home_ht=1, away_ht=0):
    return {
        "teams": {"home": {"uid": uid_home, "name": "Home FC"},
                  "away": {"uid": uid_away, "name": "Away FC"}},
        "periods": {"ft": {"home": home_goals, "away": away_goals},
                    "p1": {"home": home_ht, "away": away_ht}},
        "time": {"date": "01/12/26", "uts": uts},
    }


def _season_matches():
    matches = []
    for index in range(12):
        matches.append(_match(30, 90 + index, 2, 1,
                              KICKOFF_UTS - (index + 2) * 86400))
        matches.append(_match(80 + index, 32, 1, 2,
                              KICKOFF_UTS - (index + 2) * 86400,
                              home_ht=0, away_ht=1))
    # A match after kickoff must never leak into Oracle.
    matches.append(_match(30, 32, 9, 9, KICKOFF_UTS + 86400))
    return matches


def _ou_row(matches, scored_avg, conceded_avg, cleans, scored_in):
    return {
        "matches": matches,
        "goalsscored": {
            "ft": {"total": scored_avg * matches,
                   "average": scored_avg,
                   "atleastonegoal": scored_in, "matches": matches},
            "p1": {"total": matches, "average": 1.0,
                   "atleastonegoal": matches - 2, "matches": matches},
            "p2": {"total": matches, "average": 1.0,
                   "atleastonegoal": matches - 2, "matches": matches}},
        "conceded": {
            "ft": {"total": conceded_avg * matches,
                   "average": conceded_avg, "cleansheets": cleans,
                   "matches": matches}},
        "total": {
            "ft": {"1.5": {"over": 0.8}, "2.5": {"over": 0.6},
                   "3.5": {"over": 0.3}},
            "p1": {"0.5": {"over": 0.7}}},
    }


def _unique_row(corners, sot):
    def avg(value):
        return {"average": value, "total": value * 12, "matches": 12}
    return {"matches": avg(1), "corner_kicks": avg(corners),
            "shots_on_goal": avg(sot), "shots_off_goal": avg(4.0),
            "shots_blocked": avg(2.0), "freekicks": avg(10.0),
            "yellow_cards": avg(2.0), "red_cards": avg(0.1),
            "offside": avg(2.0)}


def _table_row(uid, pos, gf, ga):
    return {"pos": pos, "total": 12, "home": 6, "away": 6,
            "goalsForTotal": gf, "goalsAgainstTotal": ga,
            "goalsForHome": gf // 2, "goalsAgainstHome": ga // 2,
            "goalsForAway": gf - gf // 2,
            "goalsAgainstAway": ga - ga // 2,
            "pointsTotal": 22, "pointsHome": 14, "pointsAway": 8,
            "goalDiffTotal": gf - ga,
            "team": {"uid": uid, "name": "Team %s" % uid}}


def acquired_event():
    """One event in the shape GOAT acquisition writes."""
    stats = {
        "retrieved_at": "2026-12-20T07:00:00Z", "source": "gismo",
        "ids": {"season_id": 1, "home_uid": 30, "away_uid": 32},
        "form": [{"data": {"teams": {
            "home": {"form": [{"type": "W"}, {"type": "W"},
                              {"type": "D"}]},
            "away": {"form": [{"type": "L"}, {"type": "L"},
                              {"type": "D"}]}}}}],
        "h2h": [{"data": {"matches": [
            _match(30, 32, 2, 1, KICKOFF_UTS - 300 * 86400),
            _match(32, 30, 0, 2, KICKOFF_UTS - 200 * 86400),
            _match(30, 32, 3, 1, KICKOFF_UTS - 100 * 86400)]}}],
        "stats_season_fixtures": [{"data": {
            "matches": _season_matches()}}],
        "stats_season_overunder": [{"data": {
            "stats": {"30": _ou_row(12, 2.0, 1.0, 4, 11),
                      "32": _ou_row(12, 1.0, 2.0, 1, 8)},
            "league": {
                "totals": {"matches": 120, "goalsscored": {
                    "ft": {"average": 2.7, "total": 324},
                    "p1": {"average": 1.2, "total": 144}}},
                "home": {"goalsscored": {"ft": {"average": 1.5}}},
                "away": {"goalsscored": {"ft": {"average": 1.2}}}}}}],
        "stats_season_tables": [{"data": {"tables": [
            {"tablerows": [_table_row(30, 2, 24, 12),
                           _table_row(32, 18, 12, 24)]}]}}],
        "stats_season_uniqueteamstats": [{"data": {"stats": {
            "uniqueteams": {"30": _unique_row(6.0, 5.0),
                            "32": _unique_row(4.0, 3.0)}}}}],
    }
    markets = [
        {"id": "1", "name": "1X2", "desc": "1X2", "specifier": None,
         "outcomes": [{"desc": "Home", "odds": 1.9},
                      {"desc": "Draw", "odds": 3.4},
                      {"desc": "Away", "odds": 4.2}]},
        {"id": "18", "name": "Over/Under", "desc": "Over/Under",
         "specifier": "total=2.5",
         "outcomes": [{"desc": "Over", "odds": 2.1},
                      {"desc": "Under", "odds": 1.7}]},
        {"id": "18", "name": "Over/Under", "desc": "Over/Under",
         "specifier": "total=1.5",
         "outcomes": [{"desc": "Over", "odds": 1.35},
                      {"desc": "Under", "odds": 3.1}]},
        {"id": "29", "name": "GG/NG", "desc": "GG/NG",
         "specifier": None,
         "outcomes": [{"desc": "Yes", "odds": 1.85},
                      {"desc": "No", "odds": 1.9}]},
        {"id": "10", "name": "Double Chance", "desc": "Double Chance",
         "specifier": None,
         "outcomes": [{"desc": "1X", "odds": 1.25},
                      {"desc": "12", "odds": 1.32},
                      {"desc": "X2", "odds": 1.95}]},
    ]
    return {
        "eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
        "league": "Test League",
        "kickoff_wat": "2026-12-20T15:00:00+01:00",
        "odds": {"markets": markets, "allMarkets": markets},
        "stats": stats,
        "external": {"fotmob": {"xg_home": None, "xg_away": None}},
    }


class Translation(unittest.TestCase):
    def test_native_blocks_come_from_the_acquired_documents(self):
        blocks, missing, sources = bucket_stats.derive_oracle_stats(
            acquired_event())
        for name in ("recentMatchDetails", "scoringConceding",
                     "overunder", "standings", "form",
                     "possessionValue", "disciplinary",
                     "recentCorners", "congestion", "league",
                     "seasonHalves", "h2h"):
            self.assertIn(name, blocks, name)
            self.assertIn(name, sources, name)
        home_rows = blocks["recentMatchDetails"]["home"]
        self.assertEqual(len(home_rows), 5)
        self.assertTrue(all(row["gf"] == 2 for row in home_rows))
        self.assertEqual(blocks["scoringConceding"]["home"]["gf"], 2.0)
        self.assertEqual(blocks["league"]["goals_ft_avg"], 2.7)
        self.assertEqual(blocks["league"]["corners_avg"], 10.0)
        self.assertEqual(blocks["form"]["home"]["form"], "WWD")
        self.assertEqual(blocks["standings"]["away"]["pos"], 18)

    def test_a_future_match_never_leaks_into_oracle(self):
        blocks, _missing, _sources = bucket_stats.derive_oracle_stats(
            acquired_event())
        every = (blocks["recentMatchDetails"]["home"]
                 + blocks["recentMatchDetails_goals_long"]["home"])
        self.assertTrue(all(row["gf"] != 9 for row in every))

    def test_missing_blocks_are_named_not_invented(self):
        blocks, missing, _sources = bucket_stats.derive_oracle_stats(
            acquired_event())
        joined = " ".join(missing)
        self.assertIn("corner rows are missing", joined)
        self.assertIn("counts against each team are missing", joined)
        self.assertNotIn("specialsRecent", blocks)
        xg, xg_missing = bucket_stats.derive_oracle_xg(
            acquired_event())
        self.assertIsNone(xg)
        self.assertIn("expected goals pair is missing",
                      " ".join(xg_missing))

    def test_an_empty_event_names_everything_missing(self):
        blocks, missing, sources = bucket_stats.derive_oracle_stats(
            {"eventId": "sr:match:2"})
        self.assertEqual(blocks, {})
        self.assertEqual(sources, {})
        self.assertTrue(any("no acquired" in row for row in missing))

    def test_carried_native_statistics_travel_unchanged(self):
        carried = {"recentMatchDetails": {"home": [], "away": []}}
        blocks, missing, _sources = bucket_stats.derive_oracle_stats(
            {"oracle_stats": carried, "stats": {"ids": {}}})
        self.assertIs(blocks, carried)
        self.assertEqual(missing, [])


class BucketWiring(unittest.TestCase):
    def _packet(self):
        verdict = {
            "eventId": "sr:match:1",
            "selection": {"market_name": "Over/Under",
                          "specifier": "total=1.5",
                          "outcome": "Over", "odds": 1.35},
            "confidence": 70.0, "slip_eligible": True,
        }
        return producers.build_bucket(
            [acquired_event()], [verdict], "2026-12-20T08:00:00Z")

    def test_the_frozen_bucket_carries_oracle_native_inputs(self):
        packet = self._packet()
        fixture = packet["fixtures"][0]
        self.assertTrue(fixture["oracle_stats"])
        self.assertIn("recentMatchDetails", fixture["oracle_stats"])
        self.assertTrue(fixture["oracle_stats_sources"])
        joined = " ".join(fixture["oracle_missing_features"])
        self.assertIn("football-data row is missing", joined)
        self.assertIn("expected goals pair is missing", joined)
        evidence_kinds = {row["kind"] for row in fixture["evidence"]}
        self.assertIn("oracle_stats", evidence_kinds)

    def test_oracle_as_imported_chooses_from_the_same_bucket(self):
        packet = self._packet()
        fixture = packet["fixtures"][0]
        result = adapter.run_oracle(fixture, NOW)
        self.assertEqual(result["status"], "pick",
                         result.get("no_bet_reason")
                         or result.get("reason"))
        self.assertTrue(result["chosen"].get("book_as"))
        self.assertTrue(any("football-data row is missing" in row
                            for row in result["missing_features"]))


if __name__ == "__main__":
    unittest.main()
