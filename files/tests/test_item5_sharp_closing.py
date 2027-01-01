#!/usr/bin/env python3
"""Tests for the Pinnacle sharp-closing tier (ORACLE import item 5a).

Run: python3 -m unittest discover -s tests -v   (from builds/item5/)
or:  python3 tests/test_item5_sharp_closing.py

All live behaviour is exercised through STUBBED responses -- no key is
in this environment and no live call is ever made. Covers:
  * provider selection follows priority 1 -> 2 -> 3 (Bookie close
    always used when no sharp tier is available; OddsPapi history/live
    before The Odds API fallback);
  * the OddsPapi tier stays inert until BOTH the key is configured AND
    pinnacle_confirmed is true;
  * the history path: strict-before-Bookie-kickoff filter drops
    in-play points; fixture discovery uses from/to windows (not date);
    streaming parse never holds a whole board in memory;
  * the live-sampling quota guard refuses an 8th fixture in a day when
    the budget is 7;
  * the minor-league degrade-to-Bookie-close case (no Pinnacle price
    -> sharp_clv not_available, Bookie CLV untouched);
  * the OddsPapi bookmakers catalogue check (Pinnacle Sports, slug
    pinnacle) and soccer sportId 10.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clv as clv_mod
import scoring
import sharp_closing as sharp
from call_counter import CallCounter

# Test-change-reason: January 2027 quota freeze judges the real
# current month, so December-dated counting fixtures would refuse as
# frozen. These tests prove counting, not the freeze, so the module
# substitutes a complete release record for the real current month
# and restores the production budget path on teardown. Freeze
# behaviour itself is proven in test_oddspapi_quota_freeze_20270101.
import call_counter as _cc_freeze_fixture
_FREEZE_FIXTURE_OLD = None
_FREEZE_FIXTURE_PATH = None


def setUpModule():
    global _FREEZE_FIXTURE_OLD, _FREEZE_FIXTURE_PATH
    if _FREEZE_FIXTURE_PATH:
        return
    month = datetime.now(timezone.utc).astimezone(
        _cc_freeze_fixture.WAT).strftime("%Y-%m")
    doc = {"provider": "oddspapi", "month": month,
           "monthly_quota": 250, "discovery_budget": 50,
           "closing_reserve": 200,
           "quota_freeze": {
               "provider": "oddspapi", "month": month,
               "frozen": False,
               "reason": "test fixture complete release",
               "release_conditions": {
                   "board_proof": {"evidence_pointer": "fixture"},
                   "lawful_sharp_producer": {
                       "evidence_pointer": "fixture"}},
               "governing_daily_allowance": 250,
               "released_by": "test fixture",
               "released_at": "2026-01-01T00:00:00+01:00"},
           "rules": []}
    fd, _FREEZE_FIXTURE_PATH = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh)
    _FREEZE_FIXTURE_OLD = _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH
    _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH = _FREEZE_FIXTURE_PATH


def tearDownModule():
    global _FREEZE_FIXTURE_OLD, _FREEZE_FIXTURE_PATH
    if not _FREEZE_FIXTURE_PATH:
        return
    _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH = _FREEZE_FIXTURE_OLD
    os.unlink(_FREEZE_FIXTURE_PATH)
    _FREEZE_FIXTURE_OLD = None
    _FREEZE_FIXTURE_PATH = None



KO = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)  # Coventry v Ipswich, 21:00 WAT
PICK_1X2 = {"eventId": "sr:match:111", "home": "Coventry City", "away": "Ipswich Town",
            "league": "Championship", "kickoff_wat": "2026-12-01 21:00:00+01:00",
            "verdict": "SELECTION", "market": "1X2", "market_family": "1x2",
            "market_id": "1", "specifier": "", "outcome": "Home", "odds": 2.44,
            "confidence": 68, "raw_prob": 80, "raw_edge": -0.2, "combined_score": 60.0,
            "pivoted": False, "thin_data": False}
PICK_TOTALS = dict(PICK_1X2, market="Over/Under", market_family="totals",
                   market_id="18", specifier="total=1.5", outcome="Over 1.5", odds=1.21)

# Stubbed OddsPapi fixtures window (from/to) + live board.
# Real OddsPapi fixture shape (E2, verified live): participant1Name /
# participant2Name (plain strings), fixtureId (string), startTime
# (unreliable hour) + trueStartTime (real kickoff when present).
STUB_FIXTURES = [{"fixtureId": "id1000189274695564",
                  "participant1Name": "Coventry City",
                  "participant2Name": "Ipswich Town",
                  "startTime": "2026-12-01T00:00:00Z",
                  "trueStartTime": "2026-12-01T20:00:00Z", "statusId": 2}]
# Real /v4/odds live-board shape (E2): bookmakerOdds.pinnacle.markets
# ."101".outcomes."101"|"102"|"103".players."0" = ONE point object.
def _live_point(price):
    return {"price": price, "changedAt": "2026-12-01T19:55:00.000Z",
            "active": True}


STUB_LIVE_BOARD = {"bookmakerOdds": {"pinnacle": {"markets": {"101": {
    "outcomes": {"101": {"players": {"0": _live_point(2.40)}},
                 "102": {"players": {"0": _live_point(3.60)}},
                 "103": {"players": {"0": _live_point(3.10)}}}}}}}}
STUB_ODDS_API = [{"home_team": "Coventry City", "away_team": "Ipswich Town",
                  "commence_time": "2026-12-01T20:00:00Z",
                  "bookmakers": [{"key": "pinnacle", "markets": [
                      {"key": "h2h", "outcomes": [
                          {"name": "Home", "price": 2.42},
                          {"name": "Draw", "price": 3.55},
                          {"name": "Away", "price": 3.05}]}]}]}]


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
    """A stubbed /v4/historical-odds response as a chunked byte stream.

    `doc` is a real-shape history doc (see _history_doc). The stream
    yields in small reads so the streaming parser is genuinely
    exercised (never a whole-board json.load)."""
    body = json.dumps(doc).encode()
    return io.BytesIO(body)


def history_points():
    """Market-101 points around kickoff (20:00 UTC), plus an in-play tail.
    Closing must be the 19:55 point; the 20:00 (at kickoff) and 20:30
    (in-play) points drop under the strict-before-kickoff filter."""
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


class TestProviderSelection(unittest.TestCase):
    def test_no_key_tier_inert(self):
        cfg = sharp.load_sharp_config({})
        self.assertEqual(cfg, {})
        self.assertIsNone(sharp.fetch_sharp_close(cfg, PICK_1X2, fetch=lambda u: None))

    def test_oddspapi_inert_until_coverage_confirmed(self):
        # Key present but pinnacle_confirmed missing -> inert.
        cfg = sharp.load_sharp_config({"oddspapi_key": "fake-key"})
        self.assertEqual(cfg, {})
        # Explicit provider without confirmation -> inert.
        cfg = sharp.load_sharp_config({"sharp_provider": "oddspapi",
                                       "oddspapi_key": "fake-key"})
        self.assertEqual(cfg, {})
        # Both key AND confirmation -> active.
        cfg = sharp.load_sharp_config({"sharp_provider": "oddspapi",
                                       "oddspapi_key": "fake-key",
                                       "pinnacle_confirmed": True})
        self.assertEqual(cfg["provider"], "oddspapi")

    def test_priority_oddspapi_before_odds_api(self):
        # Both keys present, OddsPapi confirmed -> OddsPapi wins (priority 2).
        cfg = sharp.load_sharp_config({"oddspapi_key": "fake-op",
                                       "odds_api_key": "fake-oa",
                                       "pinnacle_confirmed": True})
        self.assertEqual(cfg["provider"], "oddspapi")
        # OddsPapi key present but UNconfirmed -> falls back to The Odds API
        # (priority 3), it does not silently activate OddsPapi.
        cfg = sharp.load_sharp_config({"oddspapi_key": "fake-op",
                                       "odds_api_key": "fake-oa"})
        self.assertEqual(cfg["provider"], "odds_api")
        # Only The Odds API key -> fallback provider.
        cfg = sharp.load_sharp_config({"odds_api_key": "fake-oa"})
        self.assertEqual(cfg["provider"], "odds_api")

    def test_bookie_close_always_used_when_no_sharp_tier(self):
        # Priority 1: with no sharp config, scoring still computes the
        # Bookie-own CLV and records sharp_clv as not_available.
        closing = {"sr:match:111": [{"market_id": "1", "specifier": "",
                                     "outcome": "Home", "odds": 2.40,
                                     "reference": "bookie_close",
                                     "source": "bookie:close",
                                     "retrieved_at": "2026-12-01T19:55:00Z",
                                     "usable": True}]}
        rows, summary = scoring.score_board([PICK_1X2], {}, closing)
        self.assertEqual(rows[0]["clv"]["clv"], "available")
        self.assertAlmostEqual(rows[0]["clv"]["clv_log"], 0.0165, places=4)
        self.assertEqual(rows[0]["sharp_clv"]["sharp_clv"], "not_available")
        self.assertEqual(summary["sharp_clv"]["n_with_sharp_price"], 0)


class TestHistoryPath(unittest.TestCase):
    def test_strict_before_kickoff_filter(self):
        close = sharp.sharp_close_from_history_stream(
            history_stream(history_points()), KO)
        self.assertIsNotNone(close)
        # Last point STRICTLY before 20:00 UTC is 19:55, not 20:00 or 20:30.
        self.assertEqual(close["odds"], {"Home": 2.40, "Draw": 3.60, "Away": 3.10})
        # created_at / n_points_before_kickoff are per-outcome dicts in
        # the merged module (E2); millis timestamps per _iso_millis.
        self.assertEqual(close["created_at"],
                         {"Home": "2026-12-01T19:55:00.000Z",
                          "Draw": "2026-12-01T19:55:00.000Z",
                          "Away": "2026-12-01T19:55:00.000Z"})
        self.assertEqual(close["n_points_before_kickoff"],
                         {"Home": 2, "Draw": 2, "Away": 2})
        self.assertEqual(close["source"], "oddspapi:pinnacle:history")
        self.assertEqual(close["quality"], "KICKOFF_PROXY")

    def test_no_pre_kickoff_point_degrades(self):
        doc = _history_doc({
            "Home": [("2026-12-01T20:30:00Z", 1.80)],
            "Draw": [("2026-12-01T20:30:00Z", 3.80)],
            "Away": [("2026-12-01T20:30:00Z", 4.50)]})
        self.assertIsNone(
            sharp.sharp_close_from_history_stream(history_stream(doc), KO))

    def test_fixture_discovery_uses_from_to_windows(self):
        url = sharp.oddspapi_fixtures_url("2026-11-30", "2026-12-02")
        self.assertIn("from=2026-11-30", url)
        self.assertIn("to=2026-12-02", url)
        self.assertIn("sportId=10", url)
        self.assertNotIn("date=", url)

    def test_streaming_parse_never_loads_whole_board(self):
        # A 2000-point-per-outcome synthetic history: the parser must
        # yield the right close while reading in 64 KB chunks. The
        # stream records the largest single read: it must never exceed
        # the chunk size.
        series = {}
        for label, base in (("Home", 2.40), ("Draw", 3.60), ("Away", 3.10)):
            pts = [(f"2026-12-01T{10 + (i // 3600) % 9:02d}:{i % 60:02d}:00Z",
                    round(base + (i % 5) * 0.01, 2)) for i in range(2000)]
            pts.append(("2026-12-01T19:59:00Z", round(base + 0.01, 2)))
            series[label] = pts
        body = json.dumps(_history_doc(series)).encode()

        class ChunkedStream(io.RawIOBase):
            def __init__(self, data):
                self._data = data
                self.pos = 0
                self.max_read = 0

            def read(self, n=-1):
                if n is None or n < 0:
                    n = len(self._data) - self.pos
                self.max_read = max(self.max_read, n)
                chunk = self._data[self.pos:self.pos + n]
                self.pos += len(chunk)
                return chunk

        stream = ChunkedStream(body)
        close = sharp.sharp_close_from_history_stream(stream, KO)
        self.assertIsNotNone(close)
        self.assertEqual(close["odds"]["Home"], 2.41)
        self.assertLessEqual(stream.max_read, 65536)

    def test_history_close_flows_into_scoring(self):
        sharp_history = {"sr:match:111": {
            "odds": {"Home": 2.40, "Draw": 3.60, "Away": 3.10},
            "provider": "oddspapi", "bookmaker": "pinnacle",
            "quality": "KICKOFF_PROXY", "source": "oddspapi:pinnacle:history"}}
        rows, summary = scoring.score_board(
            [PICK_1X2], {}, {}, sharp_history=sharp_history)
        row = rows[0]["sharp_clv"]
        self.assertEqual(row["sharp_clv"], "available")
        self.assertEqual(row["clvSourceQuality"], "KICKOFF_PROXY")
        self.assertEqual(row["provider"], "oddspapi")
        # log(2.44/2.40) = +0.0165.
        self.assertAlmostEqual(row["sharp_clv_log"], 0.0165, places=4)
        self.assertEqual(summary["sharp_clv"]["n_with_sharp_price"], 1)
        # The Bookie-own CLV is a SEPARATE field, untouched by sharp.
        self.assertEqual(rows[0]["clv"]["clv"], "not_available")


class TestLiveSamplingQuota(unittest.TestCase):
    def test_quota_guard_refuses_8th_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = sharp.SharpQuotaTracker(os.path.join(tmp, "quota.json"))
            for i in range(7):
                self.assertTrue(tracker.allow_live_sample("2026-12-01", f"sr:match:{i}"))
            self.assertEqual(tracker.live_remaining("2026-12-01"), 0)
            self.assertFalse(tracker.allow_live_sample("2026-12-01", "sr:match:7"))
            # A re-poll of an already-counted fixture is free.
            self.assertTrue(tracker.allow_live_sample("2026-12-01", "sr:match:0"))
            # Next day resets.
            self.assertTrue(tracker.allow_live_sample("2026-12-02", "sr:match:7"))

    def test_live_fetch_uses_from_to_discovery_and_quota(self):
        cfg = sharp.load_sharp_config({"sharp_provider": "oddspapi",
                                       "oddspapi_key": "fake-key",
                                       "pinnacle_confirmed": True})
        seen_urls = []

        def stub_fetch(url):
            seen_urls.append(url)
            if "/v4/fixtures" in url:
                return STUB_FIXTURES
            if "/v4/odds" in url:
                return STUB_LIVE_BOARD
            return None

        with tempfile.TemporaryDirectory() as tmp:
            tracker = sharp.SharpQuotaTracker(os.path.join(tmp, "quota.json"))
            close = sharp.fetch_sharp_close(cfg, PICK_1X2, fetch=stub_fetch,
                                            quota=tracker, date_iso="2026-12-01")
        self.assertIsNotNone(close)
        self.assertEqual(close["odds"], {"Home": 2.40, "Draw": 3.60, "Away": 3.10})
        self.assertEqual(close["source"], "oddspapi:pinnacle:live")
        # Discovery used a from/to window, not a date param.
        self.assertTrue(any("from=" in u and "to=" in u for u in seen_urls))
        self.assertFalse(any("date=2026-12-01" in u for u in seen_urls))

    def test_live_fetch_refused_when_quota_exhausted(self):
        cfg = sharp.load_sharp_config({"sharp_provider": "oddspapi",
                                       "oddspapi_key": "fake-key",
                                       "pinnacle_confirmed": True})
        with tempfile.TemporaryDirectory() as tmp:
            tracker = sharp.SharpQuotaTracker(os.path.join(tmp, "quota.json"))
            for i in range(7):
                tracker.allow_live_sample("2026-12-01", f"sr:match:{i}")
            calls = []
            close = sharp.fetch_sharp_close(cfg, PICK_1X2,
                                            fetch=lambda u: calls.append(u) or STUB_FIXTURES,
                                            quota=tracker, date_iso="2026-12-01")
        self.assertIsNone(close)
        self.assertEqual(calls, [])  # no network at all once refused

    def test_monthly_quota_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = sharp.SharpQuotaTracker(os.path.join(tmp, "quota.json"))
            tracker.record_discovery("2026-12")
            summary = tracker.monthly_summary("2026-12")
        self.assertEqual(summary["monthly_quota"], 250)
        self.assertEqual(summary["already_spent_december"], 8)
        # 8 already spent + 1 discovery = 241 remaining for December.
        self.assertEqual(summary["remaining_december"], 241)


class TestOddsApiFallback(unittest.TestCase):
    def test_odds_api_fallback_only_with_key(self):
        cfg = sharp.load_sharp_config({"sharp_provider": "odds_api",
                                       "odds_api_key": "fake-oa"})
        self.assertEqual(cfg["provider"], "odds_api")

        def stub_fetch(url):
            self.assertIn("bookmakers=pinnacle", url)
            return STUB_ODDS_API

        close = sharp.fetch_sharp_close(cfg, PICK_1X2, fetch=stub_fetch)
        self.assertIsNotNone(close)
        self.assertEqual(close["odds"], {"Home": 2.42, "Draw": 3.55, "Away": 3.05})
        self.assertEqual(close["source"], "the-odds-api:pinnacle")
        # Non-1X2 picks never get a sharp price from either provider.
        self.assertIsNone(sharp.fetch_sharp_close(cfg, PICK_TOTALS, fetch=stub_fetch))


class TestMinorLeagueDegrade(unittest.TestCase):
    def test_no_pinnacle_price_degrades_to_bookie_close(self):
        # Jamaica Premier League (untested Pinnacle coverage, likely
        # absent): the history stream has no market-101 points, so the
        # sharp close is None and scoring records sharp_clv
        # not_available while the Bookie-own CLV still works.
        jamaica = dict(PICK_1X2, eventId="sr:match:74695564",
                       home="Arnett Gardens FC", away="Chapelton Maroons FC",
                       league="Premier League", odds=1.63,
                       kickoff_wat="2026-12-01 02:00:00+01:00")
        close = sharp.sharp_close_from_history_stream(
            history_stream({"bookmakers": {"other": {"markets": {}}}}),
            datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc))
        self.assertIsNone(close)
        closing = {"sr:match:74695564": [{"market_id": "1", "specifier": "",
                                          "outcome": "Home", "odds": 1.60,
                                          "reference": "bookie_close",
                                          "source": "bookie:close",
                                          "retrieved_at": "2026-12-01T00:55:00Z",
                                          "usable": True}]}
        rows, _ = scoring.score_board([jamaica], {}, closing)
        self.assertEqual(rows[0]["clv"]["clv"], "available")
        self.assertEqual(rows[0]["sharp_clv"]["sharp_clv"], "not_available")

    def test_bookmakers_catalogue_check(self):
        doc = [{"id": 1, "name": "Pinnacle Sports", "slug": "pinnacle", "liveOdds": True},
               {"id": 2, "name": "Bet365", "slug": "bet365", "liveOdds": True}]
        self.assertTrue(sharp.parse_oddspapi_bookmakers(doc))
        self.assertFalse(sharp.parse_oddspapi_bookmakers(
            [{"id": 2, "name": "Bet365", "slug": "bet365"}]))
        self.assertEqual(sharp.ODDSPAPI_SOCCER_SPORT_ID, 10)


class TestHelperModePlumbing(unittest.TestCase):
    """Build review H3 (1 Dec 2026): the OddsPapi key is vaulted and is
    NEVER a value in this code. Production calls go through the connector
    helper CLI (oddspapi.py), which resolves the credential itself. These
    tests prove the helper-mode config, the key-free URLs, and the helper
    route -- with a FAKE helper script, never the real one or the network.
    """

    def test_production_sharp_config_is_helper_mode(self):
        # Exercise both branches portably instead of skipping when the
        # helper is absent: the helper CLI lives outside the repo and
        # is absent on the GitHub runner, so point the module at a temp
        # file (helper present) and a missing path (helper absent).
        with tempfile.TemporaryDirectory() as td:
            present = os.path.join(td, "oddspapi.py")
            open(present, "w").close()
            with mock.patch.object(sharp, "ODDSPAPI_HELPER", present):
                cfg = sharp.production_sharp_config()
            self.assertEqual(cfg["provider"], "oddspapi")
            self.assertTrue(cfg["pinnacle_confirmed"])
            self.assertEqual(cfg["key_source"], "oddspapi_helper")
            self.assertNotIn("api_key", cfg)
            with mock.patch.object(sharp, "ODDSPAPI_HELPER",
                                   os.path.join(td, "missing.py")):
                self.assertEqual(sharp.production_sharp_config(), {})

    def test_helper_mode_live_fetch_carries_no_key(self):
        # Use the module's helper-mode config literal, not the live
        # production_sharp_config(): the helper CLI lives outside the
        # repo and is absent on the GitHub runner, but the behaviour
        # under test (key-free URLs) is identical either way.
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        seen = []

        def stub_fetch(url):
            seen.append(url)
            return STUB_FIXTURES if "/v4/fixtures" in url else STUB_LIVE_BOARD

        def stub_stream(url):
            # Helper mode streams the live board (never holds ~63 MB);
            # pass it explicitly so no real helper/network is touched.
            seen.append(url)
            return io.BytesIO(json.dumps(STUB_LIVE_BOARD).encode())

        close = sharp.fetch_sharp_close(cfg, PICK_1X2, fetch=stub_fetch,
                                        open_stream=stub_stream)
        self.assertIsNotNone(close)
        self.assertEqual(close["odds"]["Home"], 2.40)
        for url in seen:
            self.assertNotIn("apikey", url.lower())

    def test_helper_mode_history_carries_no_key(self):
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        seen = []

        def stub_stream(url):
            seen.append(url)
            return history_stream(history_points())

        close = sharp.fetch_sharp_history(cfg, 98765, KO, open_stream=stub_stream)
        self.assertIsNotNone(close)
        # Closing is the 19:55 point (last strictly before 20:00 kickoff).
        self.assertEqual(close["odds"]["Home"], 2.40)
        for url in seen:
            self.assertNotIn("apiKey", url)

    def test_helper_mode_defaults_to_helper_fetchers(self):
        # fetch=None / open_stream=None in helper mode must default to the
        # helper fetchers, not raise the old RuntimeError. Monkeypatch the
        # helper fetchers so no network or real helper is touched.
        # F-287: the patched doubles take the counter through (**kw) —
        # they ARE the transport in this test, so nothing is recorded.
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        real_fetch = sharp.fetch_via_helper
        real_stream = sharp.open_stream_via_helper
        try:
            sharp.fetch_via_helper = lambda u, **kw: (
                STUB_FIXTURES if "/v4/fixtures" in u else STUB_LIVE_BOARD)

            def _patched_stream(u, **kw):
                # /v4/odds (live board) streams the board doc; history
                # endpoints stream the history doc.
                if "/v4/odds" in u:
                    return io.BytesIO(json.dumps(STUB_LIVE_BOARD).encode())
                return history_stream(history_points())

            sharp.open_stream_via_helper = _patched_stream
            counter = CallCounter("2026-12-01", month_to_date=0)
            close = sharp.fetch_sharp_close(cfg, PICK_1X2, fetch=None,
                                            counter=counter)
            self.assertIsNotNone(close)
            self.assertEqual(close["odds"]["Home"], 2.40)
            hist = sharp.fetch_sharp_history(cfg, 98765, KO, open_stream=None,
                                             counter=counter)
            self.assertIsNotNone(hist)
            self.assertEqual(hist["odds"]["Home"], 2.40)
        finally:
            sharp.fetch_via_helper = real_fetch
            sharp.open_stream_via_helper = real_stream

    def test_fetch_via_helper_drops_apikey_and_calls_helper(self):
        tmp = tempfile.mkdtemp(prefix="goat_fake_helper_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            argv_log = os.path.join(tmp, "argv.json")
            fake = os.path.join(tmp, "oddspapi.py")
            with open(fake, "w") as f:
                f.write(
                    "import json, sys\n"
                    "with open(%r, 'w') as fh:\n"
                    "    json.dump(sys.argv[1:], fh)\n"
                    "print(json.dumps([{'id': 1, 'name': 'Pinnacle Sports',"
                    " 'slug': 'pinnacle'}]))\n" % argv_log)
            # F-287: the real transport refuses without a counter, so
            # the call carries one — and the call is recorded once.
            counter = CallCounter("2026-12-01", month_to_date=0)
            doc = sharp.fetch_via_helper(
                "https://api.oddspapi.io/v4/fixtures?sportId=10"
                "&from=2026-11-30&to=2026-12-02&apiKey=secret-test-key",
                helper=fake, counter=counter)
            self.assertEqual(doc[0]["slug"], "pinnacle")
            self.assertEqual(len(counter.records), 1)
            self.assertEqual(counter.records[0]["endpoint"], "/v4/fixtures")
            self.assertEqual(counter.records[0]["kind"], "discovery")
            self.assertEqual(counter.records[0]["status"], "ok")
            argv = json.load(open(argv_log))
            self.assertEqual(argv[0], "/v4/fixtures")
            joined = " ".join(argv)
            self.assertNotIn("secret-test-key", joined)
            self.assertNotIn("apiKey", joined)
            self.assertIn("sportId=10", joined)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


    def test_key_value_mode_without_fetch_degrades_to_none(self):
        # M4 (security review 2 Dec 2026): in key-value mode a missing
        # fetch/open_stream degrades to None (loud warning) instead of
        # raising RuntimeError — scoring.py calls with fetch=None and
        # the sharp tier must never crash the morning.
        cfg = {"provider": "oddspapi", "api_key": "test-key-123",
               "pinnacle_confirmed": True}
        self.assertIsNone(sharp.fetch_sharp_close(cfg, PICK_1X2,
                                                  fetch=None))
        self.assertIsNone(sharp.fetch_sharp_history(cfg, 98765, KO,
                                                    open_stream=None))

    def test_odds_api_key_is_url_encoded(self):
        # M4: the key substituted into the Odds API URL must be
        # percent-encoded, never raw.
        seen = []

        def _fetch(url):
            seen.append(url)
            return []
        cfg = {"provider": "odds_api", "api_key": "a+b/c=d&e",
               "pinnacle_confirmed": True}
        self.assertIsNone(sharp.fetch_sharp_close(cfg, PICK_1X2,
                                                  fetch=_fetch))
        self.assertTrue(seen)
        self.assertNotIn("a+b/c=d&e", seen[0])
        self.assertIn("a%2Bb%2Fc%3Dd%26e", seen[0])

    def test_fetch_via_helper_refuses_account_endpoint(self):
        # H2 (security review 2 Dec 2026): /v4/account is refused at
        # the transport boundary — the helper (and its credential) is
        # never invoked, in any spelling.
        tmp = tempfile.mkdtemp(prefix="goat_fake_helper_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            argv_log = os.path.join(tmp, "argv.json")
            fake = os.path.join(tmp, "oddspapi.py")
            with open(fake, "w") as f:
                f.write(
                    "import json, sys\n"
                    "with open(%r, 'w') as fh:\n"
                    "    json.dump(sys.argv[1:], fh)\n"
                    "print('{}')\n" % argv_log)
            for url in (
                    "https://api.oddspapi.io/v4/account",
                    "https://api.oddspapi.io/V4/ACCOUNT",
                    "https://api.oddspapi.io/v4/account/",
                    "https://api.oddspapi.io/v4/account/123",
                    "https://api.oddspapi.io/v4/./account"):
                self.assertIsNone(sharp.fetch_via_helper(url, helper=fake))
                self.assertIsNone(
                    sharp.open_stream_via_helper(url, helper=fake))
            self.assertFalse(os.path.exists(argv_log))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
