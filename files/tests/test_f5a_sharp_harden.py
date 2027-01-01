#!/usr/bin/env python3
"""Tests for the F5a Pinnacle-feed hardening (December 2026).

Covers the three F5a changes, all with stubbed network — no key is in
this environment and no live call is ever made:
  * the pull ALWAYS writes sharp_closing.json + sharp_closing_stats.json,
    even with an empty scope (3 Dec 2026: scope 0 wrote nothing, so "no
    1X2 picks" was indistinguishable from "the pull never ran");
  * a day with settled 1X2 picks but zero closes is a named WARN
    (SHARP_WARN F5a-SHARP-EMPTY) in the log and the stats, with a
    per-fixture failure reason (transport / no_history /
    no_pre_kickoff_point / shape / unmatched) instead of one lumped
    "failed";
  * scoring.py NEVER live-samples a settled fixture (the December 2026
    quota exhaustion: ~232 unbudgeted, unrecorded quota calls from
    live-sampling settled picks in score_board). Live sampling is
    pre-kickoff only, budgeted by SharpQuotaTracker and recorded on a
    CallCounter (discovery kind "discovery" + board kind "live").
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scoring
import sharp_closing as sharp
import sharp_history_pull as pull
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



KO = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)  # 21:00 WAT

PICK_1X2 = {"eventId": "sr:match:111", "home": "Coventry City",
            "away": "Ipswich Town", "league": "Championship",
            "kickoff_wat": "2026-12-01 21:00:00+01:00",
            "verdict": "SELECTION", "market": "1X2", "market_family": "1x2",
            "market_id": "1", "specifier": "", "outcome": "Home",
            "odds": 2.44, "confidence": 68, "raw_prob": 80, "raw_edge": -0.2,
            "combined_score": 60.0, "pivoted": False, "thin_data": False}

VERDICTS = [dict(PICK_1X2)]
RESULTS = {"results": [
    {"event_id": "sr:match:111", "home": "Coventry City",
     "away": "Ipswich Town", "home_goals": 1, "away_goals": 1}]}

STUB_FIXTURES = [{"fixtureId": "id1000189274695564",
                  "participant1Name": "Coventry City",
                  "participant2Name": "Ipswich Town",
                  "startTime": "2026-12-01T00:00:00Z",
                  "trueStartTime": "2026-12-01T20:00:00Z", "statusId": 2}]


def _history_doc(points_by_outcome):
    outcomes = {}
    for oid, label in (("101", "Home"), ("102", "Draw"), ("103", "Away")):
        outcomes[oid] = {"players": {"0": [
            {"createdAt": ts, "price": pr, "active": True}
            for ts, pr in points_by_outcome[label]]}}
    return {"bookmakers": {"pinnacle": {"markets": {"101": {"outcomes": outcomes}}}}}


def _stream(doc):
    return io.BytesIO(json.dumps(doc).encode())


def _points_around_kickoff():
    return _history_doc({
        "Home": [("2026-12-01T18:30:00Z", 2.50),
                 ("2026-12-01T19:55:00Z", 2.40),
                 ("2026-12-01T20:30:00Z", 1.80)],
        "Draw": [("2026-12-01T18:30:00Z", 3.50),
                 ("2026-12-01T19:55:00Z", 3.60),
                 ("2026-12-01T20:30:00Z", 3.80)],
        "Away": [("2026-12-01T18:30:00Z", 2.95),
                 ("2026-12-01T19:55:00Z", 3.10),
                 ("2026-12-01T20:30:00Z", 4.50)],
    })


def _points_in_play_only():
    # Every point at or after kickoff (20:00 UTC): no pre-kickoff close.
    return _history_doc({
        "Home": [("2026-12-01T20:00:00Z", 2.35),
                 ("2026-12-01T20:30:00Z", 1.80)],
        "Draw": [("2026-12-01T20:00:00Z", 3.65),
                 ("2026-12-01T20:30:00Z", 3.80)],
        "Away": [("2026-12-01T20:00:00Z", 3.15),
                 ("2026-12-01T20:30:00Z", 4.50)],
    })


def _live_point(price):
    return {"price": price, "changedAt": "2026-12-01T19:55:00.000Z",
            "active": True}


STUB_LIVE_BOARD = {"bookmakerOdds": {"pinnacle": {"markets": {"101": {
    "outcomes": {"101": {"players": {"0": _live_point(2.40)}},
                 "102": {"players": {"0": _live_point(3.60)}},
                 "103": {"players": {"0": _live_point(3.10)}}}}}}}}


def _fake_helper_script(docs):
    """Source for a fake oddspapi.py serving docs per endpoint.

    F-287: the counting boundary is the real transport, so a test
    that asserts a call is recorded must drive the real transport at
    a fake helper — a stub fetch double is not a call and is not
    counted."""
    lines = ["import json, sys",
             "endpoint = sys.argv[1] if len(sys.argv) > 1 else ''"]
    for endpoint, doc in docs.items():
        lines.append("if endpoint == %r:" % endpoint)
        lines.append("    print(json.dumps(%r))" % (doc,))
        lines.append("    sys.exit(0)")
    lines.append("print(json.dumps({}))")
    return "\n".join(lines) + "\n"


class _FakeHelper:
    """A fake oddspapi.py on disk + transport patching to reach it.

    Patches sharp_closing.fetch_via_helper / open_stream_via_helper
    to delegate to the real transports with helper=<fake>. The real
    transports guard and count (F-287); the fake serves canned docs.
    Restores both functions on close (call via addCleanup)."""

    def __init__(self, test, docs):
        self.tmp = tempfile.mkdtemp(prefix="goat_fake_helper_")
        test.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = os.path.join(self.tmp, "oddspapi.py")
        with open(self.path, "w") as f:
            f.write(_fake_helper_script(docs))
        self._real_fetch = sharp.fetch_via_helper
        self._real_stream = sharp.open_stream_via_helper
        fake_path = self.path
        sharp.fetch_via_helper = (
            lambda url, **kw: self._real_fetch(
                url, helper=fake_path, **kw))
        sharp.open_stream_via_helper = (
            lambda url, **kw: self._real_stream(
                url, helper=fake_path, **kw))
        test.addCleanup(self.close)

    def close(self):
        sharp.fetch_via_helper = self._real_fetch
        sharp.open_stream_via_helper = self._real_stream
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPullAlwaysWritesFiles(unittest.TestCase):
    def test_empty_scope_writes_empty_closes_and_stats(self):
        # The 3 Dec 2026 shape: selections exist, none is 1X2.
        verdicts = [{"eventId": "sr:match:999", "home": "A", "away": "B",
                     "market": "Double Chance", "market_family": "double_chance",
                     "verdict": "SELECTION",
                     "kickoff_wat": "2026-12-03 15:00:00+01:00"}]
        results = {"results": [{"event_id": "sr:match:999", "home_goals": 1,
                                "away_goals": 0}]}
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-03")
            os.makedirs(run_dir)
            with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
                json.dump(verdicts, f)
            with open(os.path.join(run_dir, "results.json"), "w") as f:
                json.dump(results, f)
            rc = pull.main(["--run-dir", run_dir])
            self.assertEqual(rc, 0)
            with open(os.path.join(run_dir, "sharp_closing.json")) as f:
                self.assertEqual(json.load(f), {})
            with open(os.path.join(run_dir, "sharp_closing_stats.json")) as f:
                stats = json.load(f)["stats"]
            self.assertEqual(stats["scoped"], 0)
            self.assertEqual(stats["with_close"], 0)
            self.assertIn("no settled 1X2", stats["reason"])
            # An empty scope is informational, not a WARN.
            self.assertIsNone(stats["warn"])


class TestPullQuotaRefusal(unittest.TestCase):
    def test_quota_refusal_writes_empty_outputs_and_warn(self):
        # /review Finding 1 (F5a Phase C): with the December quota
        # exhausted the guard raises on the first history call; main()
        # must write empty outputs + the named WARN, not exit with a
        # traceback and no files. The refusal is forced by raising the
        # genuine guard error (a counter at the 250 cap refuses a
        # quota-free history call) — no live call is made.
        real_pull = pull.pull_sharp_history

        def _refused(*args, **kwargs):
            counter = CallCounter("2026-12-01", month_to_date=250)
            counter.check_before_quota_call(
                "oddspapi", "/v4/historical-odds", quota_cost=0)

        pull.pull_sharp_history = _refused
        try:
            with tempfile.TemporaryDirectory() as tmp:
                run_dir = os.path.join(tmp, "2026-12-01")
                os.makedirs(run_dir)
                with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
                    json.dump(VERDICTS, f)
                with open(os.path.join(run_dir, "results.json"), "w") as f:
                    json.dump(RESULTS, f)
                rc = pull.main(["--run-dir", run_dir])
                self.assertEqual(rc, 0)
                with open(os.path.join(run_dir, "sharp_closing.json")) as f:
                    self.assertEqual(json.load(f), {})
                with open(os.path.join(run_dir, "sharp_closing_stats.json")) as f:
                    stats = json.load(f)["stats"]
                self.assertEqual(stats["scoped"], 1)
                self.assertEqual(stats["with_close"], 0)
                self.assertEqual(stats["discovery"], "refused")
                self.assertIn("quota refused", stats["reason"])
                self.assertEqual(stats["failures"], [
                    {"eventId": "sr:match:111", "reason": "quota_refused"}])
                warn = stats["warn"]
                self.assertIsNotNone(warn)
                self.assertEqual(warn["code"], "F5a-SHARP-EMPTY")
        finally:
            pull.pull_sharp_history = real_pull


class TestPullFailureReasons(unittest.TestCase):
    def _scope(self):
        return pull.load_scope(VERDICTS, RESULTS)

    def test_transport_reason_when_stream_is_none(self):
        closes, stats = pull.pull_sharp_history(
            self._scope(), "2026-12-01",
            fetch=lambda url: STUB_FIXTURES,
            open_stream=lambda url: None, sleep=lambda s: None)
        self.assertEqual(closes, {})
        self.assertEqual(stats["no_close"], 1)
        self.assertEqual(stats["failures"],
                         [{"eventId": "sr:match:111", "reason": "transport"}])

    def test_no_history_reason_when_no_pinnacle_section(self):
        closes, stats = pull.pull_sharp_history(
            self._scope(), "2026-12-01",
            fetch=lambda url: STUB_FIXTURES,
            open_stream=lambda url: _stream({}), sleep=lambda s: None)
        self.assertEqual(closes, {})
        self.assertEqual(stats["failures"][0]["reason"], "no_history")

    def test_no_pre_kickoff_point_when_history_is_in_play_only(self):
        closes, stats = pull.pull_sharp_history(
            self._scope(), "2026-12-01",
            fetch=lambda url: STUB_FIXTURES,
            open_stream=lambda url: _stream(_points_in_play_only()),
            sleep=lambda s: None)
        self.assertEqual(closes, {})
        self.assertEqual(stats["failures"][0]["reason"],
                         "no_pre_kickoff_point")

    def test_unmatched_reason_when_discovery_has_no_match(self):
        other = [{"fixtureId": "id1", "participant1Name": "Other",
                  "participant2Name": "Team",
                  "startTime": "2026-12-01T00:00:00Z",
                  "trueStartTime": "2026-12-01T20:00:00Z", "statusId": 2}]
        closes, stats = pull.pull_sharp_history(
            self._scope(), "2026-12-01",
            fetch=lambda url: other,
            open_stream=lambda url: _stream(_points_around_kickoff()),
            sleep=lambda s: None)
        self.assertEqual(closes, {})
        self.assertEqual(stats["unmatched"], 1)
        self.assertEqual(stats["failures"][0]["reason"], "unmatched")

    def test_success_records_no_failures_and_market_fields(self):
        closes, stats = pull.pull_sharp_history(
            self._scope(), "2026-12-01",
            fetch=lambda url: STUB_FIXTURES,
            open_stream=lambda url: _stream(_points_around_kickoff()),
            sleep=lambda s: None)
        self.assertEqual(stats["failures"], [])
        self.assertEqual(stats["pulled"], 1)
        close = closes["sr:match:111"]
        self.assertEqual(close["odds"], {"Home": 2.40, "Draw": 3.60,
                                         "Away": 3.10})
        # F5a groundwork: the close names its market and carries the
        # (empty, for now) per-market extension point for F5b.
        self.assertEqual(close["market"], "1X2")
        self.assertEqual(close["market_id"], "101")
        self.assertEqual(close["markets"], {})

    def test_empty_warn_when_scope_but_no_closes(self):
        stats = {"scoped": 3, "with_close": 0, "discovery": "failed",
                 "reason": "fixture discovery returned nothing",
                 "failures": []}
        warn = pull._empty_warn(stats)
        self.assertIsNotNone(warn)
        self.assertEqual(warn["code"], "F5a-SHARP-EMPTY")
        stats_ok = dict(stats, with_close=1)
        self.assertIsNone(pull._empty_warn(stats_ok))
        stats_empty = dict(stats, scoped=0)
        self.assertIsNone(pull._empty_warn(stats_empty))


class TestDetailedHistoryFetch(unittest.TestCase):
    def test_detailed_ok_and_transport(self):
        cfg = {"provider": "oddspapi", "pinnacle_confirmed": True,
               "key_source": "oddspapi_helper"}
        close, reason = sharp.fetch_sharp_history_detailed(
            cfg, "id1000189274695564", KO,
            open_stream=lambda url: _stream(_points_around_kickoff()))
        self.assertEqual(reason, "ok")
        self.assertEqual(close["odds"]["Home"], 2.40)
        close, reason = sharp.fetch_sharp_history_detailed(
            cfg, "id1000189274695564", KO,
            open_stream=lambda url: None)
        self.assertIsNone(close)
        self.assertEqual(reason, "transport")

    def test_plain_fetch_still_returns_close_only(self):
        cfg = {"provider": "oddspapi", "pinnacle_confirmed": True,
               "key_source": "oddspapi_helper"}
        close = sharp.fetch_sharp_history(
            cfg, "id1000189274695564", KO,
            open_stream=lambda url: _stream(_points_around_kickoff()))
        self.assertEqual(close["odds"]["Away"], 3.10)


class TestScoringNeverSamplesSettled(unittest.TestCase):
    def test_settled_pick_makes_no_live_call(self):
        cfg = {"provider": "oddspapi", "pinnacle_confirmed": True,
               "key_source": "oddspapi_helper"}

        def _forbidden_fetch(url):
            raise AssertionError(
                "live fetch must not be called for a settled pick: %s" % url)

        rows, summary = scoring.score_board(
            [dict(PICK_1X2)], {}, {}, sharp_config=cfg,
            sharp_fetch=_forbidden_fetch, sharp_history=None)
        row = rows[0]["sharp_clv"]
        self.assertEqual(row["sharp_clv"], "not_available")
        self.assertIn("settled", row["reason"])
        # The same condition is the named WARN in scores.json.
        warn = summary["sharp_clv"].get("warn")
        self.assertIsNotNone(warn)
        self.assertEqual(warn["code"], "F5a-SHARP-EMPTY")

    def test_history_close_still_flows_for_settled_pick(self):
        # The kickoff guard must not break the history path: a settled
        # pick WITH a history close still gets its sharp CLV.
        sharp_history = {"sr:match:111": {
            "odds": {"Home": 2.40, "Draw": 3.60, "Away": 3.10},
            "fair_odds": {"Home": 2.56, "Draw": 3.84, "Away": 3.31},
            "provider": "oddspapi", "bookmaker": "pinnacle",
            "quality": "KICKOFF_PROXY", "source": "oddspapi:pinnacle:history"}}
        cfg = {"provider": "oddspapi", "pinnacle_confirmed": True,
               "key_source": "oddspapi_helper"}

        def _forbidden_fetch(url):
            raise AssertionError("no live fetch when history exists")

        rows, summary = scoring.score_board(
            [dict(PICK_1X2)], {}, {}, sharp_config=cfg,
            sharp_fetch=_forbidden_fetch, sharp_history=sharp_history)
        self.assertEqual(rows[0]["sharp_clv"]["sharp_clv"], "available")
        self.assertIsNone(summary["sharp_clv"].get("warn"))

    def test_future_pick_samples_live_and_records_both_calls(self):
        # A pre-kickoff pick IS live-sampled in helper mode, through
        # the real transports at a fake helper — so both quota calls
        # (discovery + live board) are counted. F-287: a stub fetch
        # double is not a call and is not counted, so the old
        # key-value-mode shape of this test no longer proves counting.
        ko = datetime.now(timezone.utc) + timedelta(days=2)
        pick = dict(PICK_1X2,
                    kickoff_wat=ko.strftime("%Y-%m-%d %H:%M:%S+00:00"))
        fixtures = [{"fixtureId": "id1000189274695564",
                     "participant1Name": "Coventry City",
                     "participant2Name": "Ipswich Town",
                     "startTime": ko.strftime("%Y-%m-%dT00:00:00Z"),
                     "trueStartTime": ko.strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "statusId": 2}]

        cfg = dict(sharp.HELPER_MODE_CONFIG)
        with tempfile.TemporaryDirectory() as tmp:
            _FakeHelper(self, {"/v4/fixtures": {"fixtures": fixtures},
                               "/v4/odds": STUB_LIVE_BOARD})
            tracker = sharp.SharpQuotaTracker(
                os.path.join(tmp, "sharp_quota.json"))
            counter = CallCounter("2026-12-01", month_to_date=0)
            rows, summary = scoring.score_board(
                [pick], {}, {}, sharp_config=cfg, sharp_fetch=None,
                sharp_history=None, sharp_quota=tracker,
                sharp_counter=counter,
                sharp_date_iso=ko.date().isoformat())
        self.assertEqual(rows[0]["sharp_clv"]["sharp_clv"], "available")
        self.assertEqual(rows[0]["sharp_clv"]["source"],
                         "oddspapi:pinnacle:live")
        # BOTH quota calls are recorded now: discovery + live board.
        kinds = [(r["endpoint"], r["kind"], r["quota_cost"], r["status"])
                 for r in counter.records]
        self.assertIn(("/v4/fixtures", "discovery", 1, "ok"), kinds)
        self.assertIn(("/v4/odds", "live", 1, "ok"), kinds)
        self.assertEqual(tracker.live_remaining(ko.date().isoformat()), 6)


if __name__ == "__main__":
    unittest.main()
