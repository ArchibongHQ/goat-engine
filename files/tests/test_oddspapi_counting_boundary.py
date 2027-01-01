#!/usr/bin/env python3
"""Tests for the OddsPapi counting boundary (F-287).

December 2026 the quota (250/month) was exhausted without warning:
~232 unbudgeted, unrecorded quota calls from live-sampling settled
picks in score_board (test_f5a_sharp_harden.py header). The calls
went through the helper CLI (oddspapi.py) directly while CallCounter
counting was optional at every call site — a caller that forgot the
counter (or a function that had no counter parameter at all, like
fetch_sharp_history) made a real, quota-consuming call that no ledger
ever saw.

The fix: the ONLY code that invokes the helper CLI — the two
transports in sharp_closing.py (fetch_via_helper,
open_stream_via_helper) — counts the call on a CallCounter, and
REFUSES the call when no counter is supplied. Every production path
(fetch_sharp_close, fetch_sharp_history*, capture_fixture_ids,
sharp_history_pull) routes through those two transports. A call can
no longer happen without being counted exactly once.

All tests use a fake helper script (no network, no key, no live API
call — the December quota is exhausted). The fake appends its argv to
a log file so a test can prove the helper was (or was not) invoked.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import capture_fixture_ids as capture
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

FIXTURES_DOC = [{"fixtureId": "id1000189274695564",
                 "participant1Name": "Coventry City",
                 "participant2Name": "Ipswich Town",
                 "startTime": "2026-12-01T00:00:00Z",
                 "trueStartTime": "2026-12-01T20:00:00Z", "statusId": 2}]


def _live_point(price):
    return {"price": price, "changedAt": "2026-12-01T19:55:00.000Z",
            "active": True}


LIVE_BOARD_DOC = {"bookmakerOdds": {"pinnacle": {"markets": {"101": {
    "outcomes": {"101": {"players": {"0": _live_point(2.40)}},
                 "102": {"players": {"0": _live_point(3.60)}},
                 "103": {"players": {"0": _live_point(3.10)}}}}}}}}


def _history_doc():
    outcomes = {}
    for oid, label, price in (("101", "Home", 2.40), ("102", "Draw", 3.60),
                              ("103", "Away", 3.10)):
        outcomes[oid] = {"players": {"0": [
            {"createdAt": "2026-12-01T18:30:00Z", "price": price + 0.10,
             "active": True},
            {"createdAt": "2026-12-01T19:55:00Z", "price": price,
             "active": True},
            {"createdAt": "2026-12-01T20:30:00Z", "price": price - 0.60,
             "active": True}]}}
    return {"bookmakers": {"pinnacle": {"markets": {"101": {
        "outcomes": outcomes}}}}}


FAKE_HELPER_SRC = (
    "import json, os, sys\n"
    "log = os.environ.get('FAKE_HELPER_ARGV_LOG', '')\n"
    "if log:\n"
    "    with open(log, 'a') as fh:\n"
    "        fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
    "if os.environ.get('FAKE_HELPER_FAIL') == '1':\n"
    "    print('boom', file=sys.stderr)\n"
    "    sys.exit(1)\n"
    "endpoint = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "if endpoint == '/v4/fixtures':\n"
    "    print(json.dumps(%r))\n"
    "elif endpoint == '/v4/odds':\n"
    "    print(json.dumps(%r))\n"
    "elif endpoint == '/v4/historical-odds':\n"
    "    print(json.dumps(%r))\n"
    "else:\n"
    "    print(json.dumps({}))\n"
    % (FIXTURES_DOC, LIVE_BOARD_DOC, _history_doc()))


class _FakeHelper:
    """A fake oddspapi.py: serves canned docs per endpoint, logs argv."""

    def __init__(self, test):
        self.tmp = tempfile.mkdtemp(prefix="goat_fake_helper_")
        test.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = os.path.join(self.tmp, "oddspapi.py")
        with open(self.path, "w") as f:
            f.write(FAKE_HELPER_SRC)
        self.argv_log = os.path.join(self.tmp, "argv.log")
        self._old_env = dict(os.environ)
        os.environ["FAKE_HELPER_ARGV_LOG"] = self.argv_log
        os.environ.pop("FAKE_HELPER_FAIL", None)
        test.addCleanup(self.close)

    def close(self):
        os.environ.clear()
        os.environ.update(self._old_env)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def invocations(self):
        if not os.path.exists(self.argv_log):
            return []
        with open(self.argv_log) as f:
            return [json.loads(line) for line in f if line.strip()]

    def fail_next(self):
        os.environ["FAKE_HELPER_FAIL"] = "1"


def _counter(month_to_date=0):
    return CallCounter("2026-12-01", month_to_date=month_to_date)


class TestTransportCounts(unittest.TestCase):
    def test_fetch_via_helper_counts_one_call(self):
        fake = _FakeHelper(self)
        counter = _counter()
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10"
            "&from=2026-11-30&to=2026-12-02",
            helper=fake.path, counter=counter)
        self.assertEqual(doc, FIXTURES_DOC)
        self.assertEqual(len(counter.records), 1)
        rec = counter.records[0]
        self.assertEqual(rec["provider"], "oddspapi")
        self.assertEqual(rec["endpoint"], "/v4/fixtures")
        self.assertEqual(rec["kind"], "discovery")
        self.assertEqual(rec["quota_cost"], 1)
        self.assertEqual(rec["status"], "ok")
        # A second call through the same path is counted again.
        sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10"
            "&from=2026-11-30&to=2026-12-02",
            helper=fake.path, counter=counter)
        self.assertEqual(len(counter.records), 2)
        self.assertEqual(len(fake.invocations()), 2)

    def test_fetch_via_helper_refuses_without_counter(self):
        # THE bypass, closed: no counter, no call — the helper is never
        # invoked, so no quota can be burned uncounted.
        fake = _FakeHelper(self)
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10"
            "&from=2026-11-30&to=2026-12-02",
            helper=fake.path, counter=None)
        self.assertIsNone(doc)
        self.assertEqual(fake.invocations(), [])

    def test_fetch_via_helper_failed_call_still_counts(self):
        # A failed attempt still consumed quota: it is recorded with
        # status "failed", never silently dropped.
        fake = _FakeHelper(self)
        fake.fail_next()
        counter = _counter()
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10"
            "&from=2026-11-30&to=2026-12-02",
            helper=fake.path, counter=counter)
        self.assertIsNone(doc)
        self.assertEqual(len(counter.records), 1)
        self.assertEqual(counter.records[0]["status"], "failed")
        self.assertEqual(counter.records[0]["quota_cost"], 1)

    def test_fetch_via_helper_spawn_failure_not_counted(self):
        # The helper binary missing means the call never left the
        # machine: nothing is recorded (a phantom record would inflate
        # the quota the other way).
        counter = _counter()
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10",
            helper="/nonexistent/oddspapi.py", counter=counter)
        self.assertIsNone(doc)
        self.assertEqual(counter.records, [])

    def test_fetch_via_helper_quota_refusal_makes_no_call(self):
        # At the 250 cap the guard refuses BEFORE the helper runs.
        fake = _FakeHelper(self)
        counter = _counter(month_to_date=250)
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10",
            helper=fake.path, counter=counter)
        self.assertIsNone(doc)
        self.assertEqual(fake.invocations(), [])
        self.assertEqual(counter.records, [])

    def test_fetch_via_helper_quota_cap_enforced_same_as_before(self):
        # The cap itself is unchanged (250/month): at 249 used, one
        # more call fits and the next one is refused, helper untouched.
        fake = _FakeHelper(self)
        counter = _counter(month_to_date=249)
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10",
            helper=fake.path, counter=counter)
        self.assertIsNotNone(doc)
        self.assertEqual(len(counter.records), 1)
        doc = sharp.fetch_via_helper(
            "https://api.oddspapi.io/v4/fixtures?sportId=10",
            helper=fake.path, counter=counter)
        self.assertIsNone(doc)
        self.assertEqual(len(fake.invocations()), 1)
        self.assertEqual(len(counter.records), 1)

    def test_open_stream_counts_one_call(self):
        fake = _FakeHelper(self)
        counter = _counter()
        stream = sharp.open_stream_via_helper(
            "https://api.oddspapi.io/v4/historical-odds"
            "?fixtureId=id1000189274695564&bookmakers=pinnacle",
            helper=fake.path, counter=counter)
        self.assertIsNotNone(stream)
        try:
            self.assertEqual(json.load(stream), _history_doc())
        finally:
            stream.close()
        self.assertEqual(len(counter.records), 1)
        rec = counter.records[0]
        self.assertEqual(rec["endpoint"], "/v4/historical-odds")
        self.assertEqual(rec["kind"], "history")
        self.assertEqual(rec["quota_cost"], 0)
        self.assertEqual(rec["status"], "ok")

    def test_open_stream_refuses_without_counter(self):
        fake = _FakeHelper(self)
        stream = sharp.open_stream_via_helper(
            "https://api.oddspapi.io/v4/historical-odds"
            "?fixtureId=id1000189274695564&bookmakers=pinnacle",
            helper=fake.path, counter=None)
        self.assertIsNone(stream)
        self.assertEqual(fake.invocations(), [])

    def test_open_stream_quota_refusal_at_cap(self):
        # History is quota-free but refused once the quota is used up
        # (OddsPapi FAQ) — the guard applies here too.
        fake = _FakeHelper(self)
        counter = _counter(month_to_date=250)
        stream = sharp.open_stream_via_helper(
            "https://api.oddspapi.io/v4/historical-odds"
            "?fixtureId=id1000189274695564&bookmakers=pinnacle",
            helper=fake.path, counter=counter)
        self.assertIsNone(stream)
        self.assertEqual(fake.invocations(), [])
        self.assertEqual(counter.records, [])


class TestCallSitesRouteThroughBoundary(unittest.TestCase):
    def _patch_transports_to_fake(self, fake):
        """Route the real transports at the fake helper (the transports
        take an explicit helper path; the call sites use the module
        default, so patch the functions to delegate with the fake)."""
        real_fetch = sharp.fetch_via_helper
        real_stream = sharp.open_stream_via_helper
        sharp.fetch_via_helper = (
            lambda url, **kw: real_fetch(url, helper=fake.path, **kw))
        sharp.open_stream_via_helper = (
            lambda url, **kw: real_stream(url, helper=fake.path, **kw))
        self.addCleanup(lambda: (
            setattr(sharp, "fetch_via_helper", real_fetch),
            setattr(sharp, "open_stream_via_helper", real_stream)))

    def test_fetch_sharp_close_without_counter_refuses_live_call(self):
        # Previously-bypassing path #1: fetch_sharp_close with no
        # counter made TWO real calls (discovery + board) and recorded
        # neither. Now the first refused transport stops the chain.
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        close = sharp.fetch_sharp_close(cfg, dict(PICK_1X2),
                                        fetch=None, counter=None)
        self.assertIsNone(close)
        self.assertEqual(fake.invocations(), [])

    def test_fetch_sharp_close_with_counter_counts_both_calls(self):
        # The same path with a counter: discovery + live board, each
        # counted exactly once (the December shape was 2 calls/pick).
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        counter = _counter()
        close = sharp.fetch_sharp_close(cfg, dict(PICK_1X2),
                                        fetch=None, counter=counter)
        self.assertIsNotNone(close)
        self.assertEqual(close["odds"]["Home"], 2.40)
        kinds = [(r["endpoint"], r["kind"], r["quota_cost"], r["status"])
                 for r in counter.records]
        self.assertEqual(kinds, [("/v4/fixtures", "discovery", 1, "ok"),
                                 ("/v4/odds", "live", 1, "ok")])
        self.assertEqual(len(fake.invocations()), 2)

    def test_fetch_sharp_history_without_counter_refused(self):
        # Previously-bypassing path #2: fetch_sharp_history had NO
        # counter parameter at all, so a history pull could never be
        # counted. Now the transport refuses without one.
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        close, reason = sharp.fetch_sharp_history_detailed(
            cfg, "id1000189274695564", KO, open_stream=None, counter=None)
        self.assertIsNone(close)
        self.assertEqual(reason, "transport")
        self.assertEqual(fake.invocations(), [])

    def test_fetch_sharp_history_with_counter_counts_once(self):
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        cfg = dict(sharp.HELPER_MODE_CONFIG)
        counter = _counter()
        close, reason = sharp.fetch_sharp_history_detailed(
            cfg, "id1000189274695564", KO, open_stream=None,
            counter=counter, event_id="sr:match:111")
        self.assertEqual(reason, "ok")
        self.assertEqual(close["odds"]["Home"], 2.40)
        self.assertEqual(len(counter.records), 1)
        rec = counter.records[0]
        self.assertEqual(rec["endpoint"], "/v4/historical-odds")
        self.assertEqual(rec["kind"], "history")
        self.assertEqual(rec["quota_cost"], 0)
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["event_id"], "sr:match:111")
        self.assertEqual(rec["fixture_id"], "id1000189274695564")

    def test_capture_without_counter_refused(self):
        # Previously-bypassing path #3: capture_fixture_ids ran its
        # OWN subprocess to the helper (fetch_fixtures_window), never
        # touching sharp_closing at all. Now capture routes through
        # the same transport, which refuses without a counter.
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        if hasattr(capture, "fetch_fixtures_window"):
            # Pre-fix shape only: point the duplicate transport at the
            # fake so the bypass is observable on old code.
            real_ffw = capture.fetch_fixtures_window
            capture.fetch_fixtures_window = (
                lambda d, **kw: real_ffw(d, helper=fake.path, **kw))
            self.addCleanup(lambda: setattr(
                capture, "fetch_fixtures_window", real_ffw))
        fixtures = [{"eventId": "sr:match:111", "home": "Coventry City",
                     "away": "Ipswich Town", "kickoff_utc": KO}]
        mapping, stats = capture.capture(fixtures, "2026-12-01",
                                         fetch=None, counter=None)
        self.assertEqual(mapping, {})
        self.assertEqual(stats["discovery"], "failed")
        self.assertEqual(fake.invocations(), [])

    def test_capture_with_counter_counts_discovery_once(self):
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        fixtures = [{"eventId": "sr:match:111", "home": "Coventry City",
                     "away": "Ipswich Town", "kickoff_utc": KO}]
        counter = _counter()
        mapping, stats = capture.capture(fixtures, "2026-12-01",
                                         fetch=None, counter=counter)
        self.assertEqual(mapping["sr:match:111"]["fixtureId"],
                         "id1000189274695564")
        self.assertEqual(len(counter.records), 1)
        self.assertEqual(counter.records[0]["kind"], "discovery")
        self.assertEqual(counter.records[0]["quota_cost"], 1)
        # A second capture through the same path is counted again.
        capture.capture(fixtures, "2026-12-01",
                        fetch=None, counter=counter)
        self.assertEqual(len(counter.records), 2)

    def test_pull_history_with_counter_counts_once(self):
        # Previously-bypassing path #4: the pull recorded the history
        # call itself, AFTER the fetch — so a fetch_sharp_history
        # caller that never passed a counter (and the history fetch's
        # own lack of a counter parameter) left the call uncounted.
        # Now the transport counts it, once, with the fixture ids.
        fake = _FakeHelper(self)
        self._patch_transports_to_fake(fake)
        # F-287: the pull ALSO probes the real helper file through
        # production_sharp_config() (the tier-inert gate) — patching
        # the transports alone does not make the tier live. The
        # vaulted helper exists on the dev VM but NOT on the CI
        # runner, so unpatched the gate returns {} there and the pull
        # short-circuits with pulled 0 (CI run #116, the only failure
        # in the run). Patch the probe to the helper-mode config:
        # this test proves the pull counts once through the boundary,
        # not the inert gate (that path has its own test below).
        real_config = sharp.production_sharp_config
        sharp.production_sharp_config = (
            lambda: dict(sharp.HELPER_MODE_CONFIG))
        self.addCleanup(lambda: setattr(
            sharp, "production_sharp_config", real_config))
        scope = [{"eventId": "sr:match:111", "home": "Coventry City",
                  "away": "Ipswich Town", "kickoff_utc": KO}]
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, "2026-12-01")
            os.makedirs(run_dir)
            with open(os.path.join(
                    run_dir, "oddspapi_fixture_ids.json"), "w") as f:
                json.dump({"mapping": {
                    "sr:match:111": {
                        "fixtureId": "id1000189274695564"}}}, f)
            counter = _counter()
            closes, stats = pull.pull_sharp_history(
                scope, "2026-12-01", run_dir=run_dir, counter=counter,
                sleep=lambda s: None)
        self.assertEqual(stats["pulled"], 1)
        self.assertEqual(closes["sr:match:111"]["odds"]["Home"], 2.40)
        self.assertEqual(len(counter.records), 1)
        rec = counter.records[0]
        self.assertEqual(rec["endpoint"], "/v4/historical-odds")
        self.assertEqual(rec["kind"], "history")
        self.assertEqual(rec["quota_cost"], 0)
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["event_id"], "sr:match:111")
        self.assertEqual(rec["fixture_id"], "id1000189274695564")

    def test_pull_history_helper_missing_tier_inert(self):
        # The gate the sibling test patches away, pinned: with no
        # vaulted helper the tier is inert and the pull returns no
        # closes with pulled 0 — it never reaches the transports, so
        # nothing is counted and nothing is fetched. This is the
        # production behaviour the CI-only failure exposed; the
        # counting boundary is only exercised once the tier is live.
        real_config = sharp.production_sharp_config
        sharp.production_sharp_config = lambda: {}
        self.addCleanup(lambda: setattr(
            sharp, "production_sharp_config", real_config))
        scope = [{"eventId": "sr:match:111", "home": "Coventry City",
                  "away": "Ipswich Town", "kickoff_utc": KO}]
        counter = _counter()
        closes, stats = pull.pull_sharp_history(
            scope, "2026-12-01", counter=counter, sleep=lambda s: None)
        self.assertEqual(closes, {})
        self.assertEqual(stats["pulled"], 0)
        self.assertEqual(stats["discovery"], "failed")
        self.assertEqual(stats["reason"], "sharp tier inert (helper missing)")
        self.assertEqual(counter.records, [])


if __name__ == "__main__":
    unittest.main()
