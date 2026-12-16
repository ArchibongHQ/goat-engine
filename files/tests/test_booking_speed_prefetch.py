"""Booking speed: paced parallel event prefetch (16 Dec 2026).

187 legs bound sequentially with a 2.0s sleep after every event
fetch, a 25s curl timeout, 5 read retries and a 5/10/20/40s
rate-limit ladder took 23+ minutes against a 4-6 minute design.
These tests pin the fix: one deduped fetch per event across legs
and slips, bounded parallelism behind a paced token bucket that
slows down on bizCode 19411, a short read retry ladder with no
trailing sleep, progress with elapsed and ETA from the measured
rate, a soft per-slip prefetch budget (on-demand fetch still
binds, nothing is dropped for budget), and backfill candidates
reusing the pre-bound event cache.

They also pin the Oracle exact-bind identity in code and header:
identity is the exact (market name, specifier, outcome) triple,
marketId is an output of the bind, a reassigned id still binds,
and two exact triples drop as ambiguous even when one of them
carries the slip's analysis-time market_id.

No live network: every fetch is stubbed.
"""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import book_slips_api as BSA


def payload(markets, start_ms=4102444800000):
    return {"bizCode": 10000, "data": {
        "gameId": "1", "matchStatus": "Not start",
        "estimateStartTime": start_ms, "markets": markets}}


OU = {"id": "999", "name": "Over/Under", "specifier": "total=2.5",
      "status": 0, "outcomes": [
          {"id": "12", "desc": "Over 2.5", "odds": "1.90"},
          {"id": "13", "desc": "Under 2.5", "odds": "1.90"}]}


def ou_leg(**kw):
    out = {"eventId": "sr:match:1", "home": "A", "away": "B",
           "market": "Over/Under", "outcome": "Over 2.5",
           "market_id": "18", "specifier": "total=2.5", "odds": 1.90}
    out.update(kw)
    return out


class TestPacer(unittest.TestCase):
    def test_starts_are_spaced_by_interval(self):
        sleeps = []
        pacer = BSA.Pacer(0.5, clock=lambda: 100.0,
                          sleep=sleeps.append)
        pacer.acquire()
        pacer.acquire()
        pacer.acquire()
        self.assertEqual(sleeps, [0.5, 1.0])

    def test_rate_limit_doubles_interval_to_cap(self):
        pacer = BSA.Pacer(0.5, max_interval=2.0,
                          clock=lambda: 0.0, sleep=lambda s: None)
        pacer.note_rate_limited()
        self.assertEqual(pacer.interval, 1.0)
        pacer.note_rate_limited()
        pacer.note_rate_limited()
        self.assertEqual(pacer.interval, 2.0)


class TestEventFetcher(unittest.TestCase):
    def _fetcher(self, fetch, cache=None, interval=0.01):
        return BSA.EventFetcher(
            cache if cache is not None else {},
            fetch=fetch,
            pacer=BSA.Pacer(interval, max_interval=2.0))

    def test_prefetch_dedupes_and_overlaps_latency(self):
        calls = []
        lock = threading.Lock()

        def fetch(eid):
            with lock:
                calls.append(eid)
            time.sleep(0.2)
            return payload([OU])

        cache = {}
        fetcher = self._fetcher(fetch, cache)
        eids = [f"sr:match:{i}" for i in range(12)]
        lines = []
        t0 = time.monotonic()
        stats = fetcher.prefetch(eids + eids[:5], label="bind",
                                 progress=lines.append)
        elapsed = time.monotonic() - t0
        self.assertEqual(sorted(calls), sorted(eids))
        self.assertEqual(len(cache), 12)
        self.assertEqual(stats["fetched"], 12)
        self.assertEqual(stats["cached"], 0)
        # Sequential would be 12 x 0.2 = 2.4s of latency alone.
        self.assertLess(elapsed, 1.2)
        self.assertTrue(any("eta" in ln for ln in lines), lines)
        # Second prefetch is all cache hits: no new fetches.
        stats = fetcher.prefetch(eids, label="bind",
                                 progress=lines.append)
        self.assertEqual(stats["fetched"], 0)
        self.assertEqual(stats["cached"], 12)
        self.assertEqual(len(calls), 12)

    def test_singleflight_same_event_one_fetch(self):
        calls = []

        def fetch(eid):
            calls.append(eid)
            time.sleep(0.1)
            return payload([OU])

        fetcher = self._fetcher(fetch)
        threads = [threading.Thread(
            target=fetcher.get, args=("sr:match:1",))
            for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(calls, ["sr:match:1"])

    def test_error_is_raised_once_then_refetched(self):
        attempts = []

        def fetch(eid):
            attempts.append(eid)
            if len(attempts) == 1:
                raise RuntimeError("curl rc=28")
            return payload([OU])

        fetcher = self._fetcher(fetch)
        fetcher.prefetch(["sr:match:1"], progress=lambda ln: None)
        with self.assertRaises(RuntimeError):
            fetcher.get("sr:match:1")
        # The bind fetch-retry must be a real refetch, not a replay.
        self.assertEqual(fetcher.get("sr:match:1")["bizCode"], 10000)
        self.assertEqual(len(attempts), 2)

    def test_force_refetch_for_not_offered_recheck(self):
        attempts = []

        def fetch(eid):
            attempts.append(eid)
            return payload([OU])

        fetcher = self._fetcher(fetch)
        fetcher.get("sr:match:1")
        fetcher.get("sr:match:1")
        self.assertEqual(len(attempts), 1)
        fetcher.get("sr:match:1", force=True)
        self.assertEqual(len(attempts), 2)

    def test_rate_limited_response_slows_pacer(self):
        fetcher = self._fetcher(
            lambda eid: {"bizCode": 19411}, interval=0.5)
        fetcher.get("sr:match:1")
        self.assertEqual(fetcher.pacer.interval, 1.0)

    def test_budget_is_soft_on_demand_still_binds(self):
        cache = {}
        fetcher = self._fetcher(lambda eid: payload([OU]), cache)
        stats = fetcher.prefetch(
            ["sr:match:1", "sr:match:2"], label="backfill Test",
            deadline=time.monotonic() - 1,
            progress=lambda ln: None)
        self.assertEqual(stats["skipped_budget"], 2)
        self.assertEqual(cache, {})
        # Nothing drops for budget: the leg fetches on demand.
        sel, reason, _audit = BSA.bind_leg(
            ou_leg(), cache, {}, fetcher=fetcher)
        self.assertIsNone(reason)
        self.assertEqual(sel["marketId"], "999")


class TestReadLadder(unittest.TestCase):
    def setUp(self):
        self._run = BSA.subprocess.run
        self._sleep = BSA.time.sleep
        self.sleeps = []
        BSA.time.sleep = self.sleeps.append
        self.calls = []

    def tearDown(self):
        BSA.subprocess.run = self._run
        BSA.time.sleep = self._sleep

    def _stub(self, stdout=b"", rc=0):
        class Out:
            pass

        def run(args, capture_output=True, timeout=None):
            self.calls.append(args)
            out = Out()
            out.returncode = rc
            out.stdout = stdout
            out.stderr = b""
            return out
        BSA.subprocess.run = run

    def test_transport_ladder_short_no_trailing_sleep(self):
        self._stub(rc=28)
        with self.assertRaises(RuntimeError):
            BSA.get_json("https://x/factsCenter/event?eventId=1")
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.sleeps, [0.5, 1.5])
        # Read timeout is 10s, not 25s.
        args = self.calls[0]
        self.assertEqual(args[args.index("-m") + 1], "10")

    def test_rate_limit_ladder_short(self):
        self._stub(stdout=b'{"bizCode": 19411}')
        resp = BSA.get_json("https://x/factsCenter/event?eventId=1")
        self.assertEqual(resp["bizCode"], 19411)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.sleeps, [3, 8])

    def test_listing_keeps_longer_timeout(self):
        self._stub(stdout=b'{"bizCode": 10000, "data": {}}')
        BSA.get_json("https://x/factsCenter/pcUpcomingEvents?pageNum=1")
        args = self.calls[0]
        self.assertEqual(args[args.index("-m") + 1], "25")


class TestExactTripleIdentity(unittest.TestCase):
    def test_reassigned_market_id_still_binds_by_triple(self):
        sel, reason, audit = BSA.bind_leg(
            ou_leg(), {"sr:match:1": payload([OU])}, {})
        self.assertIsNone(reason)
        self.assertEqual(sel["marketId"], "999")
        self.assertEqual(audit.get("market_id_corrected_from"), "18")

    def test_ambiguous_triple_drops_even_with_slip_id_present(self):
        slip_id_twin = dict(OU, id="18")
        sel, reason, _audit = BSA.bind_leg(
            ou_leg(), {"sr:match:1": payload([slip_id_twin, OU])}, {})
        self.assertIsNone(sel)
        self.assertEqual(reason, "ambiguous")

    def test_header_states_triple_rule_not_market_id_rule(self):
        doc = BSA.__doc__ or ""
        self.assertNotIn("bind by marketId, NOT by market name", doc)
        self.assertIn("market name", doc)
        self.assertIn("specifier", doc)
        self.assertIn("outcome", doc)

    def test_leg_key_is_the_triple_not_the_id(self):
        a = ou_leg()
        b = ou_leg(market_id="999")
        c = ou_leg(outcome="Under 2.5")
        self.assertEqual(BSA._leg_key(a), BSA._leg_key(b))
        self.assertNotEqual(BSA._leg_key(a), BSA._leg_key(c))

    def test_cache_hit_bind_fetches_and_sleeps_nothing(self):
        saved_get, saved_sleep = BSA.get_json, BSA.time.sleep
        sleeps = []
        BSA.get_json = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("cache hit must not fetch"))
        BSA.time.sleep = sleeps.append
        try:
            sel, reason, _audit = BSA.bind_leg(
                ou_leg(), {"sr:match:1": payload([OU])}, {})
        finally:
            BSA.get_json, BSA.time.sleep = saved_get, saved_sleep
        self.assertIsNone(reason)
        self.assertEqual(sleeps, [])

    def test_kickoff_buffer_still_drops_bound_triple(self):
        soon_ms = int((time.time() + 10 * 60) * 1000)
        sel, reason, audit = BSA.bind_leg(
            ou_leg(), {"sr:match:1": payload([OU], soon_ms)}, {})
        self.assertIsNone(sel)
        self.assertEqual(reason, "kickoff_too_close")
        self.assertTrue(audit["market_bound"])


class TestProgressAndE3(unittest.TestCase):
    def test_progress_eta_from_measured_rate(self):
        line = BSA.format_progress("bind", 50, 100, 10.0)
        self.assertIn("50/100", line)
        self.assertIn("elapsed 10.0s", line)
        self.assertIn("eta 10.0s", line)

    def test_e3_ambiguous_failure_never_retried(self):
        saved_run, saved_sleep = BSA.subprocess.run, BSA.time.sleep
        calls = []

        class Out:
            returncode = 28
            stdout = b""
            stderr = b""

        def run(args, capture_output=True, timeout=None):
            calls.append(args)
            return Out()

        BSA.subprocess.run = run
        BSA.time.sleep = lambda s: None
        try:
            with self.assertRaises(RuntimeError):
                BSA.post_json("https://x/orders/share",
                              {"selections": []})
        finally:
            BSA.subprocess.run, BSA.time.sleep = saved_run, saved_sleep
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()


class TestMainWiring(unittest.TestCase):
    def test_main_prefetches_each_event_once_across_slips(self):
        import contextlib
        import io
        import json
        import shutil
        import tempfile
        from datetime import datetime, timedelta, timezone

        def future_ms():
            return int((datetime.now(timezone.utc)
                        + timedelta(hours=5)).timestamp() * 1000)

        events = {
            "sr:match:1": {"eventId": "sr:match:1", "gameId": "g1",
                           "estimateStartTime": future_ms(),
                           "matchStatus": "Not start",
                           "markets": [dict(OU, id="18")]},
            "sr:match:2": {"eventId": "sr:match:2", "gameId": "g2",
                           "estimateStartTime": future_ms(),
                           "matchStatus": "Not start",
                           "markets": [dict(OU, id="18")]},
        }
        event_gets = []

        def get_json(url, retries=3):
            if "pcUpcomingEvents" in url:
                return {"bizCode": 10000, "data": {
                    "totalNum": 2, "tournaments": [{
                        "name": "Test League", "events": [
                            {"eventId": eid,
                             "homeTeamName": "Home FC",
                             "awayTeamName": "Away FC",
                             "estimateStartTime": future_ms()}
                            for eid in events]}]}}
            if "factsCenter/event" in url:
                for eid, ev in events.items():
                    if eid.replace(":", "%3A") in url:
                        event_gets.append(eid)
                        return {"bizCode": 10000, "data": ev}
            raise AssertionError(f"unexpected GET {url}")

        def leg(eid):
            return {"eventId": eid, "home": "Home FC",
                    "away": "Away FC", "market": "Over/Under",
                    "market_id": "18", "specifier": "total=2.5",
                    "outcome": "Over 2.5", "odds": 1.90,
                    "c_hat": 92.0, "confidence": 92.0,
                    "lb_ev": 0.05, "implied_prob": 66.7}

        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        run_dir = os.path.join(tmp, "2026-12-16")
        os.makedirs(run_dir)
        slips = [{"name": f"Slip {i}",
                  "legs": [leg("sr:match:1"), leg("sr:match:2")]}
                 for i in range(3)]
        with open(os.path.join(run_dir, "slips.json"), "w") as f:
            json.dump({"slips": slips}, f)
        saved = (BSA.get_json, BSA.time.sleep, sys.argv)
        BSA.get_json = get_json
        BSA.time.sleep = lambda s: None
        sys.argv = ["book_slips_api.py", "--run-dir", run_dir,
                    "--dry-run"]
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = BSA.main()
        finally:
            BSA.get_json, BSA.time.sleep, sys.argv = saved
        self.assertEqual(rc, 0)
        # 6 leg instances, 2 unique triples, 2 events, 2 fetches.
        self.assertEqual(sorted(event_gets),
                         ["sr:match:1", "sr:match:2"])
        text = out.getvalue()
        self.assertIn("bind prefetch", text)
        self.assertIn("eta", text)
        self.assertIn("unique legs to bind: 2", text)
