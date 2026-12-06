#!/usr/bin/env python3
"""Tests for the Pinnacle history-pull driver (ORACLE import item 5a).

Build review H3 (1 Dec 2026): the history pull is the PRIMARY sharp
close, but no driver existed to produce the sharp_closing.json that
scoring.py --sharp-history consumes. All network behaviour is stubbed --
no key is in this environment and no live call is ever made. Covers:
  * scope: only 1X2 SELECTION verdicts with a final score are pulled;
  * discovery uses the 3-day from/to window and matches by team names +
    kickoff date; unmatched fixtures are counted, never invented;
  * the history close is the last market-101 point STRICTLY before the
    SportyBet kickoff (in-play points dropped);
  * history calls are paced at 1 per 5s;
  * a failed discovery yields empty closes + a loud stats reason, not a
    crash (the sharp tier is an enhancement; SportyBet close is default).
"""

import io
import json
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sharp_history_pull as pull
import sharp_closing as sharp

KO = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)  # 21:00 WAT

VERDICTS = [
    {"eventId": "sr:match:111", "home": "Coventry City",
     "away": "Ipswich Town", "market_family": "1x2", "verdict": "SELECTION",
     "kickoff_wat": "2026-12-01 21:00:00+01:00"},
    {"eventId": "sr:match:222", "home": "Arnett Gardens FC",
     "away": "Chapelton Maroons FC", "market_family": "1x2",
     "verdict": "SELECTION", "kickoff_wat": "2026-12-01 02:00:00+01:00"},
    {"eventId": "sr:match:333", "home": "Team A", "away": "Team B",
     "market_family": "totals", "verdict": "SELECTION",
     "kickoff_wat": "2026-12-01 21:00:00+01:00"},
    {"eventId": "sr:match:444", "home": "Team C", "away": "Team D",
     "market_family": "1x2", "verdict": "NO_BET",
     "kickoff_wat": "2026-12-01 21:00:00+01:00"},
]

RESULTS = {"results": [
    {"event_id": "sr:match:111", "home": "Coventry City",
     "away": "Ipswich Town", "home_goals": 1, "away_goals": 1},
    {"event_id": "sr:match:222", "home": "Arnett Gardens FC",
     "away": "Chapelton Maroons FC", "home_goals": 2, "away_goals": 0},
    {"event_id": "sr:match:333", "home": "Team A", "away": "Team B",
     "home_goals": 3, "away_goals": 1},
    # sr:match:444 has no result row: not yet played.
]}

# Real OddsPapi fixture shape (E2): participant1Name/participant2Name,
# fixtureId, startTime + trueStartTime.
STUB_FIXTURES = [{"fixtureId": "id1000189274695564",
                  "participant1Name": "Coventry City",
                  "participant2Name": "Ipswich Town",
                  "startTime": "2026-12-01T00:00:00Z",
                  "trueStartTime": "2026-12-01T20:00:00Z", "statusId": 2}]


def _history_doc(points_by_outcome):
    """Real-shape /v4/historical-odds doc from {label: [(createdAt, price)]}.

    bookmakers.pinnacle.markets."101".outcomes."101"|"102"|"103"
    .players."0" = list of {createdAt, price, active} (E2, verified live)."""
    outcomes = {}
    for oid, label in (("101", "Home"), ("102", "Draw"), ("103", "Away")):
        outcomes[oid] = {"players": {"0": [
            {"createdAt": ts, "price": pr, "active": True}
            for ts, pr in points_by_outcome[label]]}}
    return {"bookmakers": {"pinnacle": {"markets": {"101": {"outcomes": outcomes}}}}}


def history_stream(doc):
    return io.BytesIO(json.dumps(doc).encode())


def history_points():
    """Market-101 points around kickoff (20:00 UTC), plus an in-play tail.
    Closing must be the 19:55 point."""
    return _history_doc({
        "Home": [("2026-12-01T18:30:00Z", 2.50),
                 ("2026-12-01T19:55:00Z", 2.40),
                 ("2026-12-01T20:00:00Z", 2.35),
                 ("2026-12-01T20:30:00Z", 1.80)],
        "Draw": [("2026-12-01T18:30:00Z", 3.50),
                 ("2026-12-01T19:55:00Z", 3.60),
                 ("2026-12-01T20:00:00Z", 3.65),
                 ("2026-12-01T20:30:00Z", 3.80)],
        "Away": [("2026-12-01T18:30:00Z", 2.95),
                 ("2026-12-01T19:55:00Z", 3.10),
                 ("2026-12-01T20:00:00Z", 3.15),
                 ("2026-12-01T20:30:00Z", 4.50)],
    })


class TestLoadScope(unittest.TestCase):
    def test_only_settled_1x2_selections(self):
        scope = pull.load_scope(VERDICTS, RESULTS)
        ids = [s["eventId"] for s in scope]
        # 111: 1X2 + settled. 222: 1X2 + settled (Jamaica -- will be
        # unmatched at discovery, but it IS in scope). 333 is totals,
        # 444 is NO_BET and unsettled: both out.
        self.assertEqual(ids, ["sr:match:111", "sr:match:222"])
        self.assertEqual(scope[0]["kickoff_utc"], KO)

    def test_unsettled_1x2_excluded(self):
        results = {"results": []}
        self.assertEqual(pull.load_scope(VERDICTS, results), [])


class TestPullSharpHistory(unittest.TestCase):
    def test_pull_matched_and_counts_unmatched(self):
        sleeps = []

        def stub_fetch(url):
            return STUB_FIXTURES

        def stub_stream(url):
            return history_stream(history_points())

        scope = pull.load_scope(VERDICTS, RESULTS)
        closes, stats = pull.pull_sharp_history(
            scope, "2026-12-01", fetch=stub_fetch, open_stream=stub_stream,
            sleep=lambda s: sleeps.append(s))
        # Coventry matched and pulled (19:55 close); Jamaica unmatched.
        self.assertEqual(list(closes), ["sr:match:111"])
        self.assertEqual(closes["sr:match:111"]["odds"]["Home"], 2.40)
        self.assertEqual(stats["scoped"], 2)
        self.assertEqual(stats["matched"], 1)
        self.assertEqual(stats["pulled"], 1)
        self.assertEqual(stats["unmatched"], 1)
        self.assertEqual(stats["no_close"], 0)

    def test_history_calls_are_paced(self):
        # Two evening fixtures (both 21:00 WAT kickoffs, so the same
        # stubbed history points close before both) -- one 5s pace
        # between the two pulls, none before the first.
        fixtures = [{"fixtureId": "id1000189274695564",
                     "participant1Name": "Coventry City",
                     "participant2Name": "Ipswich Town",
                     "startTime": "2026-12-01T00:00:00Z", "statusId": 2},
                    {"fixtureId": "id1000189274695565",
                     "participant1Name": "Team E",
                     "participant2Name": "Team F",
                     "startTime": "2026-12-01T00:00:00Z", "statusId": 2}]
        scope = [
            {"eventId": "sr:match:111", "home": "Coventry City",
             "away": "Ipswich Town", "kickoff_utc": KO},
            {"eventId": "sr:match:555", "home": "Team E", "away": "Team F",
             "kickoff_utc": KO},
        ]
        sleeps = []
        closes, stats = pull.pull_sharp_history(
            scope, "2026-12-01",
            fetch=lambda u: fixtures,
            open_stream=lambda u: history_stream(history_points()),
            sleep=lambda s: sleeps.append(s))
        self.assertEqual(stats["pulled"], 2)
        self.assertEqual(list(closes), ["sr:match:111", "sr:match:555"])
        # One 5s pace between the two pulls (not before the first).
        self.assertEqual(sleeps, [sharp.HISTORY_RATE_LIMIT_SECONDS])

    def test_discovery_failure_is_empty_not_a_crash(self):
        scope = pull.load_scope(VERDICTS, RESULTS)
        closes, stats = pull.pull_sharp_history(
            scope, "2026-12-01", fetch=lambda u: None,
            open_stream=lambda u: None, sleep=lambda s: None)
        self.assertEqual(closes, {})
        self.assertEqual(stats["discovery"], "failed")
        self.assertIn("discovery", stats["reason"])

    def test_discovery_uses_three_day_window(self):
        seen = []

        def stub_fetch(url):
            seen.append(url)
            return STUB_FIXTURES

        scope = pull.load_scope(VERDICTS, RESULTS)
        pull.pull_sharp_history(
            scope, "2026-12-01", fetch=stub_fetch,
            open_stream=lambda u: history_stream(history_points()),
            sleep=lambda s: None)
        self.assertEqual(len(seen), 1)
        self.assertIn("from=2026-11-30", seen[0])
        self.assertIn("to=2026-12-02", seen[0])
        self.assertNotIn("date=", seen[0])


if __name__ == "__main__":
    unittest.main()
