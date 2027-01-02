#!/usr/bin/env python3
"""F-256 (10 Dec 2026): acquire.py Stage 1 ignores the valid
early-pass odds cache when fixtures.json marks early_pass_done=false
— two 01:30 fixtures end with market_count 0 in events.json.

The main sweep writes early_pass_done=false for ALL fixtures,
including the 6 the 22:00 early pass completed, so Stage 1 live-fetches
them. After kickoff the event endpoint returns no markets, and the
fixture lands with market_count 0 even though the early pass cached a
valid body (223/225 markets for the two 10 Dec DIMAYOR fixtures,
sr:match:77435264 / sr:match:77435266).

The fix (ported verbatim from live acquire.py): when the live fetch
yields no usable odds (no body, rejected bizCode, or 0 markets) and a
valid early-pass cache exists, fall back to that cache. The live fetch
is still tried first; the cache is only a fallback for a fixture the
early pass completed.

acquire.py is a script (importing it would run the whole pipeline), so
these tests exec only _has_markets + _stage1_odds out of the source —
the same pattern as test_fix2_f8._helpers — with stubbed transport.

Run targeted only:
    cd files && python3 -m unittest tests.test_f256_early_odds_fallback -v
"""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

SB_BIZCODE_OK = 10000


def _load_stage1():
    """Exec _has_markets + _stage1_odds from acquire.py with stubbed
    globals; returns (namespace, state) where state records notes and
    the stubbed transport/cache."""
    with open(os.path.join(STAGE, "acquire.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    state = {"notes": [], "live_body": None, "cache": {},
             "max_age_s": []}

    def load_raw_json(path):
        return state["cache"].get(path)

    # Test-change-reason: Stage 1 odds fetches carry the 4 hour
    # cached body age limit from 2 Jan 2027, so the stub transport
    # accepts and records max_age_s exactly as acquire.py passes it.
    def curl_get_json(url, out_path, source="bookie:event",
                      max_age_s=None):
        state["max_age_s"].append(max_age_s)
        body = state["live_body"]
        if isinstance(body, list):  # sequence: one body per call
            return body.pop(0) if body else None
        return body

    def note(source, msg):
        state["notes"].append((source, msg))

    from datetime import datetime, timezone
    # F-353 audit fix 7: _stage1_odds now calls listing_market_count
    # (listing_snapshot.py) for the empty-detail retry. Inject the real
    # helper, exactly as acquire.py imports it — not a stub.
    import sys
    if STAGE not in sys.path:
        sys.path.insert(0, STAGE)
    from listing_snapshot import listing_market_count
    ns = {"os": os, "SB_BIZCODE_OK": SB_BIZCODE_OK,
          "listing_market_count": listing_market_count,
          "datetime": datetime, "timezone": timezone,
          "RAW": "/tmp/f256-raw",
          "EARLY_IDS": {"sr:match:early"},
          "load_raw_json": load_raw_json,
          "curl_get_json": curl_get_json,
          "ODDS_CACHE_MAX_AGE_S": 4 * 3600,
          "note": note}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in (
                "_has_markets", "_odds_fetched_at", "_stage1_odds"):
            code = ast.Module(body=[node], type_ignores=[])
            exec(compile(code, "acquire.py", "exec"), ns)
    return ns, state


def _markets_body(n):
    return {"bizCode": 10000,
            "data": {"markets": [{"id": i} for i in range(n)]}}


class TestStage1EarlyFallback(unittest.TestCase):
    def setUp(self):
        self.ns, self.state = _load_stage1()
        self.ev = {"eventId": "sr:match:77435264"}

    def _call(self):
        return self.ns["_stage1_odds"](self.ev, "77435264", "http://x", "/tmp/raw")

    def test_live_zero_markets_falls_back_to_early_cache(self):
        # The 10 Dec DIMAYOR shape: live fetch after kickoff, 0 markets;
        # early cache holds 223 markets.
        self.state["live_body"] = _markets_body(0)
        self.state["cache"]["/tmp/f256-raw/early_odds_77435264.json"] = \
            _markets_body(223)
        js, st, _fetched_at = self._call()
        self.assertEqual(st, 200)
        self.assertEqual(len(js["data"]["markets"]), 223)
        self.assertTrue(any("early-pass cache" in m for _, m in self.state["notes"]))

    def test_live_with_markets_never_uses_cache(self):
        self.state["live_body"] = _markets_body(186)
        self.state["cache"]["/tmp/f256-raw/early_odds_77435264.json"] = \
            _markets_body(223)
        js, st, _fetched_at = self._call()
        self.assertEqual(len(js["data"]["markets"]), 186)
        self.assertFalse(any("early-pass cache" in m for _, m in self.state["notes"]))

    def test_live_no_body_falls_back_to_early_cache(self):
        self.state["live_body"] = None
        self.state["cache"]["/tmp/f256-raw/early_odds_77435264.json"] = \
            _markets_body(225)
        js, st, _fetched_at = self._call()
        self.assertEqual(st, 200)
        self.assertEqual(len(js["data"]["markets"]), 225)

    def test_live_zero_markets_without_cache_returns_live_body(self):
        self.state["live_body"] = _markets_body(0)
        js, st, _fetched_at = self._call()
        self.assertEqual(st, 200)
        self.assertEqual(js["data"]["markets"], [])

    def test_poisoned_early_cache_is_not_used_as_fallback(self):
        # A 19411 cache body is not usable odds, even as a fallback.
        self.state["live_body"] = _markets_body(0)
        self.state["cache"]["/tmp/f256-raw/early_odds_77435264.json"] = \
            {"bizCode": 19411, "data": {"markets": [{"id": 1}]}}
        js, st, _fetched_at = self._call()
        self.assertEqual(js["data"]["markets"], [])

    def test_empty_detail_with_listing_count_retries_once(self):
        # F-353 audit fix 7: listing priced the fixture (markets=186 in
        # fixtures.json shape) but detail returned empty — one live retry
        # must fire and its body win over the early cache fallback.
        self.state["live_body"] = [_markets_body(0), _markets_body(186)]
        self.state["cache"]["/tmp/f256-raw/early_odds_77435264.json"] = \
            _markets_body(223)
        self.ev["markets"] = 186
        js, st, _fetched_at = self._call()
        self.assertEqual(len(js["data"]["markets"]), 186)
        self.assertTrue(any("retrying once" in m
                            for _, m in self.state["notes"]))

    def test_early_pass_fixture_still_uses_cache_directly(self):
        self.state["live_body"] = _markets_body(186)
        self.state["cache"]["/tmp/f256-raw/early_odds_77435264.json"] = \
            _markets_body(223)
        ev = {"eventId": "sr:match:early"}
        js, st, _fetched_at = self.ns["_stage1_odds"](ev, "77435264", "http://x", "/tmp/raw")
        self.assertEqual(len(js["data"]["markets"]), 223)
