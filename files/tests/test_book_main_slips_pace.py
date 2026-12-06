"""Regression tests for the live book_main_slips.py pacing fix (F-198).

F-198 (4 Dec 2026): SportyBet rate-limits the E2 event endpoint with
bizCode 19411 after ~30-40 rapid requests. The 4 Dec morning run paced
binds at 0.15s and dropped 117 legs on it; the paced re-book (2s +
120s escalating backoff, max 5 retries) recovered every flare (16/16)
and lost 0 legs to 19411. These tests pin the fix on the LIVE copy
(files/book_main_slips.py, rescued from the 4 Dec operative copy):

- PACE >= 2.0s between E2 fetches.
- bind_live retries a 19411 body (evict cache, 120s escalating backoff,
  max 5 retries) and binds once the limit lifts.
- After 5 retries of 19411 it gives up with fetch_failed:bizCode_19411.
- Any other non-10000 bizCode is NOT retried.
- The event cache still serves a good body without a re-fetch.
- The E3 retry rule is unchanged: curl 6/7 only, never on ambiguity.

The E2/E3 network is stubbed: get_json and subprocess.run are
monkeypatched with canned payloads, so no live call is ever made.
time.sleep is stubbed and its arguments recorded, so the 120s+ backoffs
cost no wall time.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timezone, timedelta

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_book(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MAIN = load_book("book_main_slips_live",
                 os.path.join(FILES, "book_main_slips.py"))


def future_ms(hours=5):
    return int((datetime.now(timezone.utc) + timedelta(hours=hours)).timestamp() * 1000)


def canned(biz, est, status, markets):
    return {"bizCode": biz,
            "data": {"gameId": "g1", "estimateStartTime": est,
                     "matchStatus": status, "markets": markets} if biz == 10000 else None}


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": f"o{i}", "desc": d, "odds": 1.50 + 0.01 * i}
                         for i, d in enumerate(outcomes)]}


def good_payload():
    return canned(10000, future_ms(), "Not start",
                  [market("m1", "Over/Under", "", ["Over 1.5"])])


def leg(**kw):
    x = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "market": "Over/Under", "market_id": "m1", "specifier": "",
         "outcome": "Over 1.5", "odds": 1.50}
    x.update(kw)
    return x


class PaceCase(unittest.TestCase):
    def setUp(self):
        self._orig_sleep = MAIN.time.sleep
        self._orig_get_json = MAIN.get_json
        self.sleeps = []
        MAIN.time.sleep = self.sleeps.append

    def tearDown(self):
        MAIN.time.sleep = self._orig_sleep
        MAIN.get_json = self._orig_get_json

    def bind_with(self, payloads, cache=None):
        """Bind one leg against a sequence of canned E2 payloads."""
        seq = list(payloads)
        calls = {"n": 0}

        def fake_get(url):
            calls["n"] += 1
            return seq.pop(0)

        MAIN.get_json = fake_get
        result = MAIN.bind_live(leg(), cache if cache is not None else {})
        return result, calls["n"]


class TestPaceFloor(PaceCase):
    def test_pace_is_at_least_two_seconds(self):
        self.assertGreaterEqual(MAIN.PACE, 2.0)

    def test_backoff_constants(self):
        self.assertEqual(MAIN.BIND_19411_MAX_RETRIES, 5)
        self.assertEqual(MAIN.BIND_19411_BASE_BACKOFF_S, 120)


class TestBind19411Retry(PaceCase):
    def test_19411_retried_then_binds(self):
        (sel, reason), n = self.bind_with(
            [canned(19411, None, None, None),
             canned(19411, None, None, None),
             good_payload()])
        self.assertIsNotNone(sel, reason)
        self.assertIsNone(reason)
        self.assertEqual(sel["eventId"], "sr:match:1")
        self.assertEqual(sel["odds"], 1.50)
        self.assertEqual(n, 3)
        # Backoffs escalate 120, 240 between the three fetches.
        backoffs = [s for s in self.sleeps if s >= 120]
        self.assertEqual(backoffs, [120, 240])
        # Every fetch is still followed by the PACE sleep.
        self.assertEqual([s for s in self.sleeps if s == MAIN.PACE],
                         [MAIN.PACE] * 3)

    def test_19411_exhausted_after_five_retries(self):
        (sel, reason), n = self.bind_with(
            [canned(19411, None, None, None)] * 6)
        self.assertIsNone(sel)
        self.assertEqual(reason, "fetch_failed:bizCode_19411")
        self.assertEqual(n, 6)  # initial fetch + 5 retries, no more
        backoffs = [s for s in self.sleeps if s >= 120]
        self.assertEqual(backoffs, [120, 240, 360, 480, 600])

    def test_other_bizcode_is_not_retried(self):
        (sel, reason), n = self.bind_with(
            [canned(19003, None, None, None)])
        self.assertIsNone(sel)
        self.assertEqual(reason, "fetch_failed:bizCode_19003")
        self.assertEqual(n, 1)
        self.assertEqual(self.sleeps, [MAIN.PACE])

    def test_cached_good_body_is_not_refetched(self):
        cache = {}
        (sel1, _), n1 = self.bind_with([good_payload()], cache)
        self.assertIsNotNone(sel1)
        (sel2, _), n2 = self.bind_with([], cache)
        self.assertIsNotNone(sel2)
        self.assertEqual(n1, 1)
        self.assertEqual(n2, 0)  # second bind served from the cache
        self.assertEqual(self.sleeps, [MAIN.PACE])


class TestE3RuleUnchanged(unittest.TestCase):
    """The F-198 fix touches binds only: E3 still retries ONLY on curl
    exit 6/7, max 3, and never on an ambiguous failure."""

    def setUp(self):
        self._orig_run = subprocess.run
        self._orig_sleep = MAIN.time.sleep
        MAIN.time.sleep = lambda s: None

    def tearDown(self):
        subprocess.run = self._orig_run
        MAIN.time.sleep = self._orig_sleep

    def _module_with_fake_curl(self, results):
        calls = {"n": 0}

        class FakeOut:
            def __init__(self, rc, out):
                self.returncode, self.stdout, self.stderr = rc, out, b""

        def fake_run(*a, **k):
            calls["n"] += 1
            rc, out = results.pop(0)
            return FakeOut(rc, out)

        MAIN.subprocess.run = fake_run
        return calls

    def test_dns_and_connect_are_retried_then_success(self):
        calls = self._module_with_fake_curl([
            (7, b""),
            (0, b'{"bizCode": 10000, "data": {"shareCode": "ABC123"}}')])
        status, resp = MAIN.post_json("https://example.invalid/x", {"a": 1},
                                      timeout=1)
        self.assertEqual(resp["data"]["shareCode"], "ABC123")
        self.assertEqual(calls["n"], 2)

    def test_timeout_is_not_retried(self):
        calls = self._module_with_fake_curl([(28, b"")])
        with self.assertRaises(RuntimeError) as cm:
            MAIN.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(calls["n"], 1)
        self.assertIn("NOT retried", str(cm.exception))

    def test_unparseable_response_is_not_retried(self):
        calls = self._module_with_fake_curl([(0, b"not json")])
        with self.assertRaises(RuntimeError) as cm:
            MAIN.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(calls["n"], 1)
        self.assertIn("NOT retried", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
