#!/usr/bin/env python3
"""Tests for livescore_phaseb.py (Phase B: squads, player stats, H2H, match-get).

Evidence fixtures (copies, read-only, from the probe):
  tests/fixtures/a07_match_squads.json — Chelsea-Liverpool 72221462 squads
  tests/fixtures/a03_stats_match_stats.json — same fixture player stats
  tests/fixtures/g01_stats_h2h_versus_38_44_72221462.json — H2H
  tests/fixtures/a09_stats_match_get.json — same fixture match-get

Run from the staging dir:
  python3 -m unittest tests.test_livescore_phaseb -v
No network: every live path is exercised through injected fetchers.
"""

import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_STAGING = os.path.dirname(_HERE)
if _STAGING not in sys.path:
    sys.path.insert(0, _STAGING)

from livescore_phaseb import (  # noqa: E402
    PhaseBMismatchError, PhaseBParseError, bank_append, fetch_h2h_versus,
    fetch_match_get, fetch_match_squads, fetch_match_stats, lineup_gate,
    load_packet, parse_h2h_versus, parse_match_get, parse_match_stats,
    parse_match_squads, run_midday_fill, run_morning, run_prep_phaseb,
    save_packet,
)

FIXTURES = os.path.join(_HERE, "fixtures")
GOLDEN = 72221462


def _load(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f)


def _daylist_doc(matches):
    """Minimal unified_sport_matches envelope for the given match rows."""
    return {"doc": [{"event": "unified_sport_matches", "data": {"sport": {
        "realcategories": [{"cc": {"name": "England"}, "tournaments": [
            {"name": "Premier League", "matches": matches}]}]}}} ]}


def _daylist_match(mid, lineup, uts, home_uid=38, away_uid=44):
    return {"_id": mid, "_doctype": "soccer",
            "_dt": {"time": "12:30", "date": "05/12/26", "tz": "UTC",
                    "tzoffset": 0, "uts": uts},
            "teams": {"home": {"name": "Chelsea", "uid": home_uid},
                      "away": {"name": "Liverpool", "uid": away_uid}},
            "coverage": {"lineup": lineup}, "statscoverage": {},
            "status": {"name": "Ended"}, "result": {"home": 3, "away": 0}}


def _fixtures_file(tmp, rows):
    path = os.path.join(tmp, "fixtures.json")
    with open(path, "w") as f:
        json.dump(rows, f)
    return path


class ParseSquadsTests(unittest.TestCase):
    def test_golden_fixture(self):
        row = parse_match_squads(_load("a07_match_squads.json"), GOLDEN)
        self.assertEqual(row["match_id"], GOLDEN)
        self.assertEqual(row["status"], "ok")
        self.assertIsNone(row["coverage"])
        self.assertEqual(row["coverage_lineup"], 2)
        self.assertEqual(row["home"]["formation"], "4-2-3-1")
        self.assertEqual(row["away"]["formation"], "4-2-3-1")
        self.assertEqual(len(row["home"]["xi"]), 11)
        self.assertEqual(len(row["away"]["xi"]), 11)
        self.assertEqual(len(row["home"]["substitutes"]), 9)
        self.assertEqual(len(row["away"]["substitutes"]), 9)
        # Structural fields usable directly.
        gk = row["home"]["xi"][0]
        self.assertEqual(gk["player_id"], 158263)
        self.assertEqual(gk["pos"], "G")
        self.assertEqual(gk["matchpos"], "G")
        self.assertEqual(gk["shirtnumber"], "1")
        self.assertEqual(gk["role"], "Goalie")
        # Names are quarantined, never plain.
        self.assertEqual(gk["player_name_quarantined"], "Martinez, Emiliano")
        self.assertNotIn("playername", gk)
        self.assertEqual(row["home"]["manager_name_quarantined"], "Alonso, Xabi")
        self.assertEqual(row["away"]["manager_name_quarantined"], "Iraola, Andoni")
        self.assertEqual(len(row["home"]["substitutions"]), 4)
        self.assertEqual(len(row["away"]["substitutions"]), 5)
        # Card events keyed by player id, minutes only.
        self.assertIn(1407379, row["card_events"])
        self.assertEqual(row["card_events"][1407379][0]["minute"], 13)

    def test_empty_shell_is_no_coverage_not_error(self):
        doc = {"doc": [{"event": "match_squads", "data": {
            "match": {"_id": 123, "coverage": {"lineup": 0}},
            "home": {"startinglineup": {"formation": None, "players": []},
                     "substitutes": []},
            "away": {"startinglineup": {"formation": None, "players": []},
                     "substitutes": []}}}]}
        row = parse_match_squads(doc, 123)
        self.assertEqual(row["status"], "empty_no_coverage")
        self.assertEqual(row["coverage"], "no_coverage")
        self.assertEqual(row["home"]["xi"], [])

    def test_mismatch_raises(self):
        with self.assertRaises(PhaseBMismatchError):
            parse_match_squads(_load("a07_match_squads.json"), 999)

    def test_wrong_event_raises(self):
        with self.assertRaises(PhaseBParseError):
            parse_match_squads({"doc": [{"event": "nope", "data": {}}]}, 1)


class ParsePlayerStatsTests(unittest.TestCase):
    def test_golden_fixture(self):
        row = parse_match_stats(_load("a03_stats_match_stats.json"), GOLDEN)
        self.assertEqual(row["status"], "ok")
        self.assertIsNone(row["coverage"])
        self.assertEqual(len(row["home"]["players"]), 20)
        self.assertEqual(len(row["away"]["players"]), 20)
        by_id = {p["player_id"]: p for p in row["home"]["players"]}
        welbeck = by_id[33902]
        self.assertEqual(welbeck["minutes"], 61)
        self.assertEqual(welbeck["starting"], 1)
        self.assertEqual(welbeck["player_name_quarantined"], "Welbeck, Danny")
        martinez = by_id[158263]
        self.assertEqual(martinez["saves"], 2)
        self.assertEqual(martinez["save_pct"], 1.0)
        neto = by_id[1115761]
        self.assertEqual(neto["assists"], 1)
        # Scorer comment is quarantined as a unit.
        self.assertIn("Caicedo", row["comment_quarantined"])
        self.assertNotIn("comment", [k for k in row if k != "comment_quarantined"])

    def test_empty_shell(self):
        doc = {"doc": [{"event": "stats_match_stats", "data": {
            "match": {"_id": 5, "teams": {
                "home": {"uid": 1, "players": {}},
                "away": {"uid": 2, "players": {}}}}}}]}
        row = parse_match_stats(doc, 5)
        self.assertEqual(row["coverage"], "no_coverage")


class ParseH2HTests(unittest.TestCase):
    def test_golden_fixture(self):
        row = parse_h2h_versus(
            _load("g01_stats_h2h_versus_38_44_72221462.json"), GOLDEN, 38, 44)
        self.assertEqual(row["status"], "ok")
        self.assertEqual(len(row["last_matches_between_teams"]), 6)
        self.assertEqual(len(row["last_matches_between_teams_on_venue"]), 6)
        totals = row["versus_totals"]["38"]
        self.assertEqual(totals["total_matches"]["total"], 93)
        self.assertEqual(totals["team_wins"]["total"], 34)
        self.assertEqual(totals["team_loses"]["total"], 34)
        self.assertEqual(totals["team_draws"]["total"], 25)
        self.assertAlmostEqual(totals["average_goals"]["total"], 1.5053763440860215)
        self.assertEqual(totals["oldest_match_date"], "1993")
        first = row["last_matches_between_teams"][0]
        self.assertEqual(first["match_id"], GOLDEN)
        self.assertEqual(first["kickoff_uts"], 1796473800)

    def test_first_meeting_is_no_coverage(self):
        doc = {"doc": [{"event": "stats_h2h_versus", "data": {
            "match": {"_id": 7},
            "lastmatchesbetweenteams": [],
            "lastmatchesbetweenteamsonvenue": [],
            "versusmatchstats": {}}}]}
        row = parse_h2h_versus(doc, 7, 1, 2)
        self.assertEqual(row["coverage"], "no_h2h_first_meeting")
        self.assertEqual(row["status"], "empty_no_coverage")


class ParseMatchGetTests(unittest.TestCase):
    def test_golden_fixture(self):
        row = parse_match_get(_load("a09_stats_match_get.json"), GOLDEN)
        self.assertEqual(row["status"], "ok")
        self.assertIn("Caicedo", row["comment_quarantined"])
        self.assertEqual(row["history"]["previous"], 74791408)
        self.assertEqual(row["teamhistory"]["38"]["previous"], 72221442)
        self.assertEqual(row["teamhistory"]["44"]["previous"], 72221448)
        self.assertEqual(row["team_uids"], {"home": 38, "away": 44})
        self.assertEqual(row["manager_name_quarantined"]["home"], "Alonso, Xabi")
        self.assertTrue(row["statscoverage"].get("lineups"))


class GateTests(unittest.TestCase):
    def test_lineup_gate(self):
        self.assertTrue(lineup_gate({"coverage": {"lineup": 2}}))
        self.assertFalse(lineup_gate({"coverage": {"lineup": 0}}))
        self.assertFalse(lineup_gate({"coverage": {}}))
        self.assertFalse(lineup_gate({}))


class BankTests(unittest.TestCase):
    def test_append_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = [{"player_id": 11, "minutes": 90, "goals": 1,
                     "shots_on_goal": 2, "shots_off_goal": 1, "assists": 0,
                     "yellow_cards": 0},
                    {"player_id": 12, "minutes": 61, "goals": 0,
                     "shots_on_goal": 0, "shots_off_goal": 3, "assists": 1,
                     "yellow_cards": 1}]
            out = bank_append(tmp, rows, 100, "2026-12-05")
            self.assertEqual(out, {11: 1, 12: 1})
            out2 = bank_append(tmp, rows, 100, "2026-12-05")
            self.assertEqual(out2, {11: 1, 12: 1})  # no duplicate rows
            out3 = bank_append(tmp, rows, 101, "2026-12-05")
            self.assertEqual(out3, {11: 2, 12: 2})


class FetcherTests(unittest.TestCase):
    def _fake(self, mapping):
        def fetcher(feed_path):
            for prefix, doc in mapping.items():
                if feed_path.startswith(prefix):
                    return doc
            raise AssertionError("unexpected feed %r" % feed_path)
        return fetcher

    def test_fetch_squads_injected_and_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _load("a07_match_squads.json")
            row, info = fetch_match_squads(
                GOLDEN, tmp, fetcher=self._fake({"match_squads": doc}))
            self.assertEqual(row["home"]["formation"], "4-2-3-1")
            self.assertTrue(row["fetched_at"])
            self.assertIn("match_squads", row["source"])
            # Second call: cache hit, fetcher must not be called.
            def _boom(_feed):
                raise AssertionError("cache should have been used")
            row2, info2 = fetch_match_squads(GOLDEN, tmp, fetcher=_boom)
            self.assertTrue(info2["cached"])
            self.assertEqual(row2["home"]["formation"], "4-2-3-1")

    def test_fetch_h2h_sorts_uids_ascending(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = []
            def fetcher(feed_path):
                seen.append(feed_path)
                return _load("g01_stats_h2h_versus_38_44_72221462.json")
            row, _info = fetch_h2h_versus(44, 38, GOLDEN, tmp, fetcher=fetcher)
            self.assertEqual(seen, ["stats_h2h_versus/38/44/72221462"])
            self.assertEqual(row["versus_totals"]["38"]["total_matches"]["total"], 93)


class StepTests(unittest.TestCase):
    def _fake(self, mapping):
        def fetcher(feed_path):
            for prefix, doc in mapping.items():
                if feed_path.startswith(prefix):
                    return doc
            raise AssertionError("unexpected feed %r" % feed_path)
        return fetcher

    def test_prep_phaseb_merges_into_prep_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = _fixtures_file(tmp, [
                {"eventId": "sr:match:72221462", "ko": "2026-12-05 13:30:00+01:00",
                 "league": "Premier League", "home": "Chelsea", "away": "Liverpool"}])
            # A Phase A prep file already exists.
            prep_path = os.path.join(tmp, "livescore_prep_2026-12-05.json")
            with open(prep_path, "w") as f:
                json.dump({"schema_version": 1, "step": "prep",
                           "date": "2026-12-05", "families": ["referee", "topcards"],
                           "counts": {}, "livescore": {"referee_avg": {}},
                           "notes": []}, f)
            dl = _daylist_doc([_daylist_match(GOLDEN, 2, 1796473800)])
            packet, gate, path = run_prep_phaseb(
                "2026-12-05", tmp, fx,
                fetcher=self._fake({
                    "stats_h2h_versus": _load("g01_stats_h2h_versus_38_44_72221462.json"),
                    "stats_match_get": _load("a09_stats_match_get.json")}),
                daylist_fetcher=lambda _d: dl)
            self.assertEqual(gate, "prep_ok")
            self.assertIn("h2h", packet["families"])
            self.assertIn("match_get", packet["families"])
            self.assertIn("referee", packet["families"])  # Phase A families kept
            h2h = packet["livescore"]["h2h"]["sr:match:72221462"]
            self.assertEqual(h2h["versus_totals"]["38"]["total_matches"]["total"], 93)
            mg = packet["livescore"]["match_get"]["sr:match:72221462"]
            self.assertEqual(mg["teamhistory"]["38"]["previous"], 72221442)

    def test_morning_gated_and_ungated(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = _fixtures_file(tmp, [
                {"eventId": "sr:match:72221462", "ko": "2026-12-05 13:30:00+01:00",
                 "league": "Premier League", "home": "Chelsea", "away": "Liverpool"},
                {"eventId": "sr:match:99999999", "ko": "2026-12-05 15:00:00+01:00",
                 "league": "Lower League", "home": "A", "away": "B"}])
            dl = _daylist_doc([
                _daylist_match(GOLDEN, 2, 1796473800),
                _daylist_match(99999999, 0, 1796479200, 900, 901)])
            packet, gate, _path = run_morning(
                "2026-12-05", tmp, fx,
                fetcher=self._fake({"match_squads": _load("a07_match_squads.json")}),
                daylist_fetcher=lambda _d: dl)
            self.assertEqual(gate, "morning_ok")
            rows = packet["livescore"]
            self.assertEqual(rows["sr:match:72221462"]["squads"]["status"], "ok")
            self.assertEqual(rows["sr:match:99999999"]["squads"]["coverage"],
                             "no_lineup_coverage")
            self.assertEqual(packet["counts"]["morning"]["gated"], 1)

    def test_morning_empty_shell_future_kickoff_is_not_yet_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = _fixtures_file(tmp, [
                {"eventId": "sr:match:72221462", "ko": "2026-12-06 20:00:00+01:00",
                 "league": "Premier League", "home": "Chelsea", "away": "Liverpool"}])
            empty = {"doc": [{"event": "match_squads", "data": {
                "match": {"_id": GOLDEN, "coverage": {"lineup": 2}},
                "home": {"startinglineup": {"formation": None, "players": []},
                         "substitutes": []},
                "away": {"startinglineup": {"formation": None, "players": []},
                         "substitutes": []}}}]}
            dl = _daylist_doc([_daylist_match(GOLDEN, 2, 1796565600)])
            # Pin "now" to the run date (2026-12-05 03:00 UTC): the
            # not_yet_published call is relative to the wall clock,
            # so without the pin this test goes red once the 6 Dec
            # kickoff passes.
            packet, _gate, _path = run_morning(
                "2026-12-05", tmp, fx,
                fetcher=self._fake({"match_squads": empty}),
                daylist_fetcher=lambda _d: dl, now_uts=1796439600)
            sq = packet["livescore"]["sr:match:72221462"]["squads"]
            self.assertEqual(sq["coverage"], "not_yet_published")

    def test_midday_fill_squads_plus_prev_stats_and_bank(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = _fixtures_file(tmp, [
                {"eventId": "sr:match:72221462", "ko": "2026-12-05 13:30:00+01:00",
                 "league": "Premier League", "home": "Chelsea", "away": "Liverpool"}])
            # Midday day-list file as the diff step would have written it.
            dl = _daylist_doc([_daylist_match(GOLDEN, 2, 1796473800)])
            os.makedirs(os.path.join(tmp, "raw", "livescore"), exist_ok=True)
            with open(os.path.join(tmp, "raw", "livescore",
                                   "daylist_2026-12-05.json"), "w") as f:
                json.dump(dl, f)
            # Prev-match ids 72221442/72221448: serve the golden player
            # stats doc for both, re-keyed to the requested match id
            # (shape proof, not value proof).
            stats_doc = _load("a03_stats_match_stats.json")

            def _fetcher(feed_path):
                import copy
                if feed_path.startswith("match_squads"):
                    return _load("a07_match_squads.json")
                if feed_path.startswith("stats_match_get"):
                    return _load("a09_stats_match_get.json")
                if feed_path.startswith("stats_match_stats"):
                    mid = int(feed_path.rsplit("/", 1)[1])
                    doc = copy.deepcopy(stats_doc)
                    doc["doc"][0]["data"]["match"]["_id"] = mid
                    return doc
                raise AssertionError("unexpected feed %r" % feed_path)

            packet, gate, _path = run_midday_fill(
                "2026-12-05", tmp, fx, fetcher=_fetcher)
            self.assertEqual(gate, "midday_fill_ok")
            row = packet["livescore"]["sr:match:72221462"]
            self.assertEqual(row["squads"]["status"], "ok")
            prev = row["player_stats_prev"]
            self.assertEqual(prev["home"]["status"], "ok")
            self.assertEqual(prev["away"]["status"], "ok")
            self.assertIn("m2_bank_n", prev["home"])
            # Bank files exist: each of the 40 players banked once per
            # prev match (2 prev matches) = 2 rows each, 80 appends.
            bank_file = os.path.join(tmp, "bank", "player_33902.json")
            with open(bank_file) as f:
                banked = json.load(f)
            self.assertEqual(len(banked), 2)
            self.assertEqual(banked[0]["minutes"], 61)
            self.assertEqual(packet["counts"]["midday_fill"]["bank_players_appended"], 80)

    def test_packet_merge_keeps_other_steps_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            packet = load_packet(tmp, "2026-12-05")
            packet["livescore"]["sr:match:1"] = {"event_id": "sr:match:1",
                                                 "squads": {"status": "ok"}}
            save_packet(tmp, "2026-12-05", packet)
            again = load_packet(tmp, "2026-12-05")
            self.assertEqual(again["livescore"]["sr:match:1"]["squads"]["status"], "ok")


if __name__ == "__main__":
    unittest.main()
