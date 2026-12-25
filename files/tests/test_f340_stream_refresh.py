"""F-340: strict streaming, sha256-bound slim index, odds refresh.

Offline only: fetch is injected, no network, no run-folder scripts.
"""
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fixture_stream
import refresh_selection_odds as refresh_mod


def _event(i):
    return {
        "eventId": "sr:match:%d" % (1000 + i),
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Test League",
        "odds": {"markets": [
            {"name": "1X2", "outcomes": {"Home": 2.0}},
            {"name": "Over/Under", "outcomes": {"Over": 1.8}}]},
        "statscoverage": {"odds": True},
        "stats": {"stats_season_goals": True,
                  "h2h": [{"data": {"matches": [1, 2]}}]},
    }


class _TmpDir(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def write_json(self, name, doc):
        return self.write(name, json.dumps(doc))


class StrictArrayTest(_TmpDir):
    def test_valid_strict_and_default(self):
        path = self.write("a.json", '[{"a": 1}, {"b": 2}] \n')
        self.assertEqual(list(fixture_stream.iter_json_array(path, strict=True)),
                         [{"a": 1}, {"b": 2}])
        self.assertEqual(list(fixture_stream.iter_json_array(path)),
                         [{"a": 1}, {"b": 2}])
        empty = self.write("empty.json", " [ ] ")
        self.assertEqual(list(fixture_stream.iter_json_array(empty, strict=True)),
                         [])

    def test_truncated_element_strict_raises_default_stops(self):
        path = self.write("a.json", '[{"a": 1}, {"b": ')
        with self.assertRaises(ValueError):
            list(fixture_stream.iter_json_array(path, strict=True))
        self.assertEqual(list(fixture_stream.iter_json_array(path)), [{"a": 1}])

    def test_missing_closer_strict_raises_default_stops(self):
        path = self.write("a.json", '[{"a": 1}, {"b": 2}')
        with self.assertRaises(ValueError):
            list(fixture_stream.iter_json_array(path, strict=True))
        self.assertEqual(list(fixture_stream.iter_json_array(path)),
                         [{"a": 1}, {"b": 2}])

    def test_trailing_garbage_strict_raises_default_ignores(self):
        path = self.write("a.json", '[{"a": 1}] garbage')
        with self.assertRaises(ValueError):
            list(fixture_stream.iter_json_array(path, strict=True))
        self.assertEqual(list(fixture_stream.iter_json_array(path)), [{"a": 1}])

    def test_trailing_comma_and_missing_separator_strict_raise(self):
        for text in ('[{"a": 1},]', '[{"a": 1} {"b": 2}]', '[,{"a": 1}]'):
            path = self.write("a.json", text)
            with self.assertRaises(ValueError, msg=text):
                list(fixture_stream.iter_json_array(path, strict=True))

    def test_missing_empty_wrong_opener_strict_raise_default_empty(self):
        missing = os.path.join(self.dir, "nope.json")
        with self.assertRaises(ValueError):
            list(fixture_stream.iter_json_array(missing, strict=True))
        self.assertEqual(list(fixture_stream.iter_json_array(missing)), [])
        for text in ("", "  ", '{"a": 1}', "garbage"):
            path = self.write("a.json", text)
            with self.assertRaises(ValueError, msg=text):
                list(fixture_stream.iter_json_array(path, strict=True))
            self.assertEqual(list(fixture_stream.iter_json_array(path)), [])

    def test_strict_across_chunk_boundaries(self):
        doc = [_event(i) for i in range(20)]
        path = self.write_json("a.json", doc)
        old = fixture_stream._CHUNK
        fixture_stream._CHUNK = 64
        try:
            self.assertEqual(
                list(fixture_stream.iter_json_array(path, strict=True)), doc)
            bad = self.write("bad.json", json.dumps(doc) + "x")
            with self.assertRaises(ValueError):
                list(fixture_stream.iter_json_array(bad, strict=True))
        finally:
            fixture_stream._CHUNK = old

    def test_gz_sibling_strict(self):
        path = os.path.join(self.dir, "a.json")
        with gzip.open(path + ".gz", "wt", encoding="utf-8") as f:
            f.write('[{"a": 1}]')
        self.assertEqual(list(fixture_stream.iter_json_array(path, strict=True)),
                         [{"a": 1}])
        with gzip.open(path + ".gz", "wt", encoding="utf-8") as f:
            f.write('[{"a": 1}] junk')
        with self.assertRaises(ValueError):
            list(fixture_stream.iter_json_array(path, strict=True))


class StrictObjectTest(_TmpDir):
    def test_valid_strict_and_default(self):
        path = self.write("o.json", '{"x": 1, "y": {"z": 2}}')
        self.assertEqual(list(fixture_stream.iter_json_object(path, strict=True)),
                         [("x", 1), ("y", {"z": 2})])
        self.assertEqual(list(fixture_stream.iter_json_object(path)),
                         [("x", 1), ("y", {"z": 2})])

    def test_truncated_missing_closer_trailing_strict_raise(self):
        for text in ('{"x": ', '{"x": 1', '{"x": 1} junk',
                     '{"x" 1}', '{"x": 1,}', '{1: 2}'):
            path = self.write("o.json", text)
            with self.assertRaises(ValueError, msg=text):
                list(fixture_stream.iter_json_object(path, strict=True))

    def test_default_unchanged_on_corrupt(self):
        path = self.write("o.json", '{"x": 1} junk')
        self.assertEqual(list(fixture_stream.iter_json_object(path)),
                         [("x", 1)])
        path = self.write("o.json", '{"x": 1')
        self.assertEqual(list(fixture_stream.iter_json_object(path)),
                         [("x", 1)])


class StrictLoadersTest(_TmpDir):
    def test_gate_events_strict_valid_and_wrapper(self):
        path = self.write_json("events.json", [_event(1), _event(2)])
        rows = fixture_stream.load_gate_events(path, strict=True)
        self.assertEqual([r["eventId"] for r in rows],
                         ["sr:match:1001", "sr:match:1002"])
        self.assertEqual(rows[0]["odds"]["markets"],
                         [{"name": "1X2"}, {"name": "Over/Under"}])
        wrapped = self.write_json(
            "wrapped.json", {"events": [_event(3)], "meta": {"n": 1}})
        rows = fixture_stream.load_gate_events(wrapped, strict=True)
        self.assertEqual([r["eventId"] for r in rows], ["sr:match:1003"])

    def test_gate_events_strict_raises_default_degrades(self):
        cases = {
            "truncated": '[{"eventId": "sr:match:1"}, {"eventId": ',
            "missing_closer": '[{"eventId": "sr:match:1"}',
            "trailing": '[{"eventId": "sr:match:1"}] garbage',
            "wrapper_trailing": '{"events": [{"eventId": "sr:match:1"}]} junk',
            "empty": "",
        }
        for label, text in cases.items():
            path = self.write("events.json", text)
            with self.assertRaises(ValueError, msg=label):
                fixture_stream.load_gate_events(path, strict=True)
        # Default behaviour is exactly the historical degradation.
        path = self.write("events.json", cases["truncated"])
        self.assertEqual(fixture_stream.load_gate_events(path), [])
        path = self.write("events.json", cases["trailing"])
        self.assertEqual(len(fixture_stream.load_gate_events(path)), 1)
        missing = os.path.join(self.dir, "nope.json")
        with self.assertRaises(ValueError):
            fixture_stream.load_gate_events(missing, strict=True)
        self.assertEqual(fixture_stream.load_gate_events(missing), [])

    def test_slim_fixtures_strict(self):
        path = self.write_json("fixtures.json", [_event(1)])
        rows = fixture_stream.load_slim_fixtures(path, strict=True)
        self.assertEqual(rows[0]["eventId"], "sr:match:1001")
        self.assertNotIn("odds", rows[0])
        for text in ('[{"eventId": "sr:match:1"}, {"eventId": ',
                     '[{"eventId": "sr:match:1"}',
                     '[{"eventId": "sr:match:1"}] garbage'):
            bad = self.write("fixtures.json", text)
            with self.assertRaises(ValueError, msg=text):
                fixture_stream.load_slim_fixtures(bad, strict=True)
        # Default fast path still returns rows despite trailing garbage.
        bad = self.write("fixtures.json",
                         '[{"eventId": "sr:match:1", "home": "A"}] garbage')
        self.assertEqual(
            fixture_stream.load_slim_fixtures(bad)[0]["eventId"],
            "sr:match:1")


class SlimIndexTest(_TmpDir):
    def test_roundtrip_manifest_and_default_path(self):
        events = self.write_json("events.json", [_event(1), _event(2)])
        manifest = fixture_stream.write_slim_index(events)
        index_path = events + ".slim.json"
        self.assertTrue(os.path.exists(index_path))
        self.assertEqual(manifest["index_path"], index_path)
        with open(events, "rb") as f:
            raw = f.read()
        self.assertEqual(manifest["source_sha256"],
                         hashlib.sha256(raw).hexdigest())
        self.assertEqual(manifest["source_size"], len(raw))
        self.assertEqual(manifest["rows"], 2)
        self.assertTrue(manifest["generated_at"].endswith("Z"))
        rows = fixture_stream.load_slim_index(events)
        self.assertEqual(rows, fixture_stream.load_gate_events(events))
        # No temp leftovers from the atomic write.
        self.assertEqual([n for n in os.listdir(self.dir)
                          if n.endswith(".tmp")], [])

    def test_explicit_index_path(self):
        events = self.write_json("events.json", [_event(1)])
        index = os.path.join(self.dir, "custom-index.json")
        fixture_stream.write_slim_index(events, index)
        self.assertEqual(len(fixture_stream.load_slim_index(events, index)), 1)
        self.assertIsNone(fixture_stream.load_slim_index(events))

    def test_mismatch_missing_corrupt_return_none(self):
        events = self.write_json("events.json", [_event(1)])
        self.assertIsNone(fixture_stream.load_slim_index(events))
        fixture_stream.write_slim_index(events)
        # Source changes after indexing: hash bound, so no stale rows.
        self.write_json("events.json", [_event(1), _event(2)])
        self.assertIsNone(fixture_stream.load_slim_index(events))
        # Same size, different bytes: size alone must not pass.
        fixture_stream.write_slim_index(events)
        with open(events, encoding="utf-8") as f:
            text = f.read()
        self.write("events.json", text.replace("Home 1", "Home 9"))
        self.assertIsNone(fixture_stream.load_slim_index(events))
        # Corrupt index and missing source fall back, never raise.
        fixture_stream.write_slim_index(events)
        self.write("events.json.slim.json", "{not json")
        self.assertIsNone(fixture_stream.load_slim_index(events))
        os.unlink(events)
        self.assertIsNone(fixture_stream.load_slim_index(events))

    def test_tampered_row_count_returns_none(self):
        events = self.write_json("events.json", [_event(1)])
        fixture_stream.write_slim_index(events)
        with open(events + ".slim.json", encoding="utf-8") as f:
            payload = json.load(f)
        payload["rows"] = []
        self.write_json("events.json.slim.json", payload)
        self.assertIsNone(fixture_stream.load_slim_index(events))

    def test_write_corrupt_source_raises_and_writes_nothing(self):
        events = self.write("events.json", '[{"eventId": "sr:match:1"}, {')
        with self.assertRaises(ValueError):
            fixture_stream.write_slim_index(events)
        self.assertFalse(os.path.exists(events + ".slim.json"))
        with self.assertRaises(OSError):
            fixture_stream.write_slim_index(
                os.path.join(self.dir, "nope.json"))


def _payload(price=1.95, market_id="18", specifier="total=1.5",
             desc="Over", biz_code=10000):
    return {"bizCode": biz_code, "data": {"markets": [
        {"id": market_id, "name": "Over/Under",
         "specifier": specifier, "outcomes": [
            {"desc": desc, "odds": str(price)},
            {"desc": "Under", "odds": "1.85"}]}]}}


def _selection(event_id="sr:match:42"):
    return {
        "eventId": event_id, "verdict": "SELECTION",
        "market": "Over/Under", "outcome": "Over 1.5", "odds": 1.80,
        "confidence": 70.0, "value_edge": 5.0, "raw_edge": 4.0,
        "implied_prob": 55.0, "combined_score": 80.0,
        "market_id": "18", "market_family": "totals",
        "specifier": "total=1.5",
        "bookAs": {"market_id": 18, "specifier": "total=1.5",
                   "selection_desc": "Over"},
        "odds_check": {"story_odds": 1.80},
        "evaluated_families": {"totals": {"selected": True}},
    }


class FindPriceTest(unittest.TestCase):
    def test_exact_match_int_and_str_market_id(self):
        self.assertEqual(
            refresh_mod.find_price(_payload(), _selection()["bookAs"]), 1.95)
        self.assertEqual(
            refresh_mod.find_price(_payload()["data"]["markets"],
                                   _selection()["bookAs"]), 1.95)

    def test_mismatches_are_gone(self):
        book_as = _selection()["bookAs"]
        self.assertIsNone(refresh_mod.find_price(
            _payload(market_id="19"), book_as))
        self.assertIsNone(refresh_mod.find_price(
            _payload(specifier="total=2.5"), book_as))
        self.assertIsNone(refresh_mod.find_price(
            _payload(desc="Over 1.5"), book_as))
        self.assertIsNone(refresh_mod.find_price(None, book_as))
        self.assertIsNone(refresh_mod.find_price({}, book_as))
        self.assertIsNone(refresh_mod.find_price(_payload(price="x"), book_as))


class MarkGoneTest(unittest.TestCase):
    def test_truthful_gate_labelling(self):
        verdict = refresh_mod.mark_gone(_selection())
        self.assertEqual(verdict["verdict"], "NO_BET")
        self.assertEqual(verdict["no_bet_reason_code"], "no_markets")
        self.assertEqual(verdict["no_bet_bucket"], "no_value")
        self.assertIn("no_markets", verdict["no_bet_reason"])
        self.assertEqual(verdict["gated_original_pick"],
                         {"market": "Over/Under", "outcome": "Over 1.5",
                          "odds": 1.80})
        for key in ("market", "outcome", "odds", "confidence", "bookAs"):
            self.assertIsNone(verdict[key], key)
        self.assertEqual(verdict["specifier"], "")
        self.assertFalse(verdict["evaluated_families"]["totals"]["selected"])


class RefreshTest(unittest.TestCase):
    def test_ok_gone_failed_counts(self):
        ok = _selection("sr:match:1")
        gone = _selection("sr:match:2")
        failed = _selection("sr:match:3")
        no_bet = {"eventId": "sr:match:4", "verdict": "NO_BET"}
        verdicts = [ok, gone, failed, no_bet]

        def fetch(event_id):
            if event_id == "sr:match:1":
                return _payload(price=2.05)
            if event_id == "sr:match:2":
                return _payload(market_id="99")
            raise RuntimeError("network down")

        stats = refresh_mod.refresh(
            verdicts, fetch, date="2030-01-02",
            now_fn=lambda: "2030-01-02T00:00:00Z")
        self.assertTrue(stats.pop("snapshot_id").startswith("snap-"))
        self.assertEqual(stats, {"selections": 3, "needs_odds_refresh": 0,
                                 "candidates": 0, "ok": 1, "gone": 1,
                                 "candidate_gone": 0, "rescued": 0,
                                 "failed": 1,
                                 "rate_limited": 0, "http_429": 0,
                                 "stopped_429": False,
                                 "dc_pending": 0,
                                 "pending_needs": 1,
                                 "order": ["sr:match:1", "sr:match:2",
                                           "sr:match:3"]})
        self.assertEqual(ok["odds"], 2.05)
        self.assertEqual(ok["odds_check"]["book_odds"], 2.05)
        self.assertEqual(ok["odds_check"]["story_odds"], 1.80)
        self.assertEqual(ok["odds_check"]["odds_source"],
                         "book_fresh_2030-01-02")
        self.assertEqual(ok["odds_retrieved_at"], "2030-01-02T00:00:00Z")
        self.assertEqual(ok["odds_age_hours"], 0.0)
        self.assertEqual(gone["verdict"], "NO_BET")
        self.assertEqual(gone["no_bet_reason_code"], "no_markets")
        # Fetch failure leaves the pick exactly as shipped.
        self.assertEqual(failed["verdict"], "SELECTION")
        self.assertEqual(failed["odds"], 1.80)
        self.assertEqual(no_bet, {"eventId": "sr:match:4",
                                  "verdict": "NO_BET"})

    def test_unusable_payloads_count_failed_not_gone(self):
        # An explicit empty markets list under an OK bizCode is a
        # gone answer, not unusable (16 Dec 2026 R32); it is
        # covered in test_board_repair_16dec.
        for payload in (None, {}, {"bizCode": 19411, "data": {}},
                        {"bizCode": 10000, "data": {}},
                        {"bizCode": 10000, "data": ["not", "a", "dict"]}):
            verdict = _selection()
            stats = refresh_mod.refresh([verdict], lambda eid: payload)
            self.assertEqual(stats["failed"], 1, payload)
            self.assertEqual(verdict["verdict"], "SELECTION")

    def test_pace_sleeps_between_selections_only(self):
        sleeps = []
        verdicts = [_selection("sr:match:1"), _selection("sr:match:2")]
        refresh_mod.refresh(verdicts, lambda eid: _payload(), pace=0.25,
                            sleep_fn=sleeps.append)
        self.assertEqual(sleeps, [0.25])


class _FakeResponse:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FetchEventTest(_TmpDir):
    def test_rate_limit_retry_with_capped_backoff_and_ua(self):
        responses = [_payload(biz_code=19411), _payload(biz_code=19411),
                     _payload(biz_code=19411), _payload(price=2.10)]
        requests = []

        def urlopen(request, timeout=None):
            requests.append(request)
            return _FakeResponse(responses.pop(0))

        sleeps = []
        cache_dir = os.path.join(self.dir, "raw", "odds")
        payload, _retrieved = refresh_mod.fetch_event(
            "sr:match:42", cache_dir, urlopen_fn=urlopen,
            sleep_fn=sleeps.append, backoff_base=60.0, backoff_cap=90.0)
        self.assertEqual(refresh_mod.find_price(payload,
                                                _selection()["bookAs"]), 2.10)
        self.assertEqual(sleeps, [60.0, 90.0, 90.0])
        self.assertEqual(len(requests), 4)
        self.assertEqual(requests[0].get_header("User-agent"),
                         refresh_mod.USER_AGENT)
        self.assertIn("sr%3Amatch%3A42", requests[0].full_url)
        # Usable payload was cached for the next call.
        self.assertTrue(os.path.exists(os.path.join(cache_dir, "42.json")))

    def test_fresh_cache_skips_network_stale_cache_refetches(self):
        cache_dir = os.path.join(self.dir, "odds")
        os.makedirs(cache_dir)
        with open(os.path.join(cache_dir, "42.json"), "w") as f:
            json.dump(_payload(price=1.50), f)

        def forbidden(request, timeout=None):
            raise AssertionError("network must not be touched")

        payload, _retrieved = refresh_mod.fetch_event(
            "sr:match:42", cache_dir, cache_max_age=3600,
            urlopen_fn=forbidden)
        self.assertEqual(refresh_mod.find_price(payload,
                                                _selection()["bookAs"]), 1.50)
        payload, _retrieved = refresh_mod.fetch_event(
            "sr:match:42", cache_dir, cache_max_age=0,
            urlopen_fn=lambda req, timeout=None: _FakeResponse(
                _payload(price=2.20)))
        self.assertEqual(refresh_mod.find_price(payload,
                                                _selection()["bookAs"]), 2.20)

    def test_dry_run_writes_no_cache(self):
        cache_dir = os.path.join(self.dir, "odds")
        payload, _retrieved = refresh_mod.fetch_event(
            "sr:match:42", cache_dir, dry_run=True,
            urlopen_fn=lambda req, timeout=None: _FakeResponse(_payload()))
        self.assertIsNotNone(payload)
        self.assertFalse(os.path.exists(os.path.join(cache_dir, "42.json")))


class MainTest(_TmpDir):
    def test_main_swapped_restore_atomic_write(self):
        self.write_json("verdicts.json",
                        {"date": "x", "verdicts": [_selection("sr:match:9")]})
        self.write_json("swapped.json", {"verdicts": [_selection()]})
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--date", "2030-01-02",
             "--swapped", "swapped.json", "--pace", "0", "--no-regate"],
            fetch_fn=lambda eid: _payload(price=2.30))
        self.assertEqual(code, 0)
        with open(os.path.join(self.dir, "verdicts.json")) as f:
            doc = json.load(f)
        self.assertEqual(doc["date"], "x")
        self.assertEqual(doc["verdicts"][0]["eventId"], "sr:match:42")
        self.assertEqual(doc["verdicts"][0]["odds"], 2.30)
        self.assertEqual([n for n in os.listdir(self.dir)
                          if n.endswith(".tmp")], [])

    def test_main_dry_run_writes_nothing_and_gone_code(self):
        path = self.write_json("verdicts.json",
                               {"verdicts": [_selection()]})
        with open(path) as f:
            before = f.read()
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--pace", "0", "--dry-run"],
            fetch_fn=lambda eid: _payload(market_id="99"))
        self.assertEqual(code, 0)
        with open(path) as f:
            self.assertEqual(f.read(), before)
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--pace", "0"],
            fetch_fn=lambda eid: _payload(market_id="99"))
        self.assertEqual(code, 0)
        with open(path) as f:
            verdict = json.load(f)["verdicts"][0]
        self.assertEqual(verdict["no_bet_reason_code"], "no_markets")
        self.assertEqual(verdict["no_bet_bucket"], "no_value")

    def test_main_missing_verdicts_and_required_run_dir(self):
        self.assertEqual(
            refresh_mod.main(["--run-dir", self.dir],
                             fetch_fn=lambda eid: None), 2)
        with self.assertRaises(SystemExit):
            refresh_mod.main([], fetch_fn=lambda eid: None)


def _arbiter_selection(event_id="sr:match:42"):
    verdict = _selection(event_id)
    verdict.update({
        "arbiter_final": True,
        "slip_eligible": True,
        "odds_retrieved_at": "2026-12-24T21:04:19Z",
        "rationale": "Arbiter final: Over/Under (total=1.5) "
                     "Over 1.5 at odds 1.80. Chosen engine: goat.",
        "arbiter": {
            "mode": "live",
            "chosen_engine": "goat",
            "slip_eligible": True,
            "odds_retrieved_at": "2026-12-24T21:04:19Z",
            "odds_snapshot_id": "snap-old",
            "odds_source": "book_old",
            "final_pick": {
                "event_id": event_id,
                "market": "Over/Under",
                "specifier": "total=1.5",
                "outcome": "Over 1.5",
                "odds": 1.80,
                "odds_retrieved_at": "2026-12-24T21:04:19Z",
                "odds_snapshot_id": "snap-old",
                "odds_source": "book_old",
            },
        },
    })
    verdict["bookAs"]["market_name"] = "Over/Under"
    return verdict


class ArbiterFinalRefreshTest(_TmpDir):
    """Lane 185: refresh exact Arbiter finals, never rescue them.

    Odds drift alone never drops, swaps, refills or withholds a
    final while its exact market remains offered. A gone exact
    market is a named exception for that leg only. Listing
    absence is uncertainty for the per-event exact read, never
    proof that the market is gone.
    """

    def test_drift_refreshes_exact_final_and_records_built_odds(self):
        verdict = _arbiter_selection()
        stats = refresh_mod.refresh(
            [verdict], lambda eid: _payload(price=2.40),
            date="2026-12-25", arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(stats["rescued"], 0)
        self.assertEqual(
            (verdict["verdict"], verdict["market"],
             verdict["specifier"], verdict["outcome"],
             verdict["odds"], verdict["slip_eligible"]),
            ("SELECTION", "Over/Under", "total=1.5",
             "Over 1.5", 2.40, True))
        record = verdict["arbiter_odds_refresh"]
        self.assertEqual(record["built_odds"], 1.80)
        self.assertEqual(record["refreshed_odds"], 2.40)
        self.assertAlmostEqual(record["drift"], 0.60)
        self.assertEqual(record["odds_retrieved_at"],
                         "2026-12-25T10:15:00Z")
        self.assertEqual(record["snapshot_id"],
                         verdict["odds_snapshot_id"])
        final = verdict["arbiter"]["final_pick"]
        self.assertEqual(final["odds"], 2.40)
        self.assertEqual(final["built_odds"], 1.80)
        self.assertEqual(final["odds_snapshot_id"],
                         verdict["odds_snapshot_id"])
        self.assertIn("at odds 2.40", verdict["rationale"])
        self.assertNotIn("at odds 1.80", verdict["rationale"])

    def test_gone_exact_market_is_named_exception_no_rescue(self):
        verdict = _arbiter_selection()
        calls = []
        original = refresh_mod._rescue_gone
        refresh_mod._rescue_gone = lambda *a, **k: calls.append(a) or True
        try:
            stats = refresh_mod.refresh(
                [verdict],
                lambda eid: _payload(market_id="99"),
                date="2026-12-25", arbiter_final=True,
                now_fn=lambda: "2026-12-25T10:15:00Z")
        finally:
            refresh_mod._rescue_gone = original
        self.assertEqual(calls, [])
        self.assertEqual(stats["gone"], 1)
        self.assertEqual(stats["rescued"], 0)
        self.assertEqual(verdict["verdict"], "NO_BET")
        self.assertEqual(verdict["no_bet_reason_code"],
                         "no_markets")
        self.assertFalse(verdict["arbiter_final"])
        self.assertFalse(verdict["slip_eligible"])
        self.assertFalse(verdict["arbiter"]["slip_eligible"])
        exception = verdict["arbiter_exception"]
        self.assertEqual(exception["code"], "market_gone")
        self.assertEqual(exception["market"], "Over/Under")
        self.assertEqual(exception["specifier"], "total=1.5")
        self.assertEqual(exception["outcome"], "Over 1.5")
        self.assertEqual(exception["built_odds"], 1.80)
        self.assertEqual(
            verdict["gated_original_pick"]["specifier"],
            "total=1.5")
        self.assertEqual(
            verdict["gated_original_pick"]["bookAs"]["market_id"],
            18)

    def test_batch_listing_absence_waits_for_exact_event_read(self):
        verdict = _arbiter_selection()
        payload = _payload(market_id="99")

        def batch_fn(market_ids, log_fn=None):
            return ({verdict["eventId"]:
                     (payload, "2026-12-25T10:15:00Z")}, 1)

        stats = refresh_mod.batch_refresh(
            [verdict], date="2026-12-25", batch_fn=batch_fn,
            arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["batch_gone"], 0)
        self.assertEqual(stats["batch_unresolved"], 1)
        self.assertEqual(verdict["verdict"], "SELECTION")
        self.assertTrue(verdict["needs_odds_refresh"])
        self.assertEqual(verdict["odds"], 1.80)

    def test_main_invalidates_priced_board_and_stamps_snapshot(self):
        verdict = _arbiter_selection()
        self.write_json("verdicts.json", {
            "arbiter_promoted": True, "verdicts": [verdict]})
        self.write_json("events.json", {"events": [{
            "eventId": verdict["eventId"], "home": "Home",
            "away": "Away", "odds": {"markets": []}}]})
        for name in ("slips.json", "checklist.json",
                     "report.html"):
            self.write(name, "stale priced artefact")
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--date", "2026-12-25",
             "--pace", "0", "--arbiter-final",
             "--invalidate-priced-board",
             "--buffer-minutes", "30",
             "--now", "2026-12-25T10:15:00Z"],
            fetch_fn=lambda eid: (
                _payload(price=2.10),
                "2026-12-25T10:15:00Z"))
        self.assertEqual(code, 0)
        for name in ("slips.json", "checklist.json",
                     "report.html"):
            self.assertFalse(os.path.exists(
                os.path.join(self.dir, name)), name)
            self.assertTrue(any(
                item.startswith(name + ".pre-refresh-")
                for item in os.listdir(self.dir)), name)
        with open(os.path.join(self.dir, "verdicts.json")) as fh:
            refreshed = json.load(fh)["verdicts"][0]
        with open(os.path.join(
                self.dir, "events_fresh_2026-12-25.json")) as fh:
            snapshot = json.load(fh)
        self.assertEqual(refreshed["odds"], 2.10)
        self.assertEqual(snapshot[0]["snapshot_id"],
                         refreshed["odds_snapshot_id"])
        self.assertEqual(
            snapshot[0]["odds"]["snapshot_id"],
            refreshed["odds_snapshot_id"])
        self.assertEqual(snapshot[0]["snapshot_retrieved_at"],
                         refreshed["odds_retrieved_at"])

    def test_main_arbiter_mode_refuses_non_final_selection(self):
        self.write_json("verdicts.json", {
            "arbiter_promoted": True,
            "verdicts": [_selection()]})
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--date", "2026-12-25",
             "--pace", "0", "--arbiter-final"],
            fetch_fn=lambda eid: _payload(price=2.10))
        self.assertEqual(code, 4)
        with open(os.path.join(self.dir, "verdicts.json")) as fh:
            verdict = json.load(fh)["verdicts"][0]
        self.assertEqual(verdict["odds"], 1.80)

    def test_main_preserves_early_booked_artefacts_byte_identical(self):
        # Lane 187, lane 186 finding 2: the early pass board is
        # already booked and nothing in regeneration rebuilds
        # it, so Arbiter final refresh must leave every early
        # artefact byte-identical while main priced artefacts
        # are renamed aside for rebuild.
        verdict = _arbiter_selection()
        self.write_json("verdicts.json", {
            "arbiter_promoted": True, "verdicts": [verdict]})
        self.write_json("events.json", {"events": [{
            "eventId": verdict["eventId"], "home": "Home",
            "away": "Away", "odds": {"markets": []}}]})
        for name in ("slips.json", "checklist.json",
                     "report.html"):
            self.write(name, "stale priced artefact")
        early = {
            "early_slips.json": '{"slips": [{"category": '
                                '"nonsenior", "legs": [1]}]}\n',
            "early_codes.json": '{"nonsenior": "EARLY1"}\n',
            "early_booking.json": '{"booked": ["nonsenior"]}\n',
        }
        for name, text in early.items():
            self.write(name, text)
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--date", "2026-12-25",
             "--pace", "0", "--arbiter-final",
             "--invalidate-priced-board",
             "--buffer-minutes", "30",
             "--now", "2026-12-25T10:15:00Z"],
            fetch_fn=lambda eid: (
                _payload(price=2.10), "2026-12-25T10:15:00Z"))
        self.assertEqual(code, 0)
        for name, text in early.items():
            with open(os.path.join(self.dir, name),
                      encoding="utf-8") as fh:
                self.assertEqual(fh.read(), text, name)
            self.assertFalse(any(
                item.startswith(name + ".pre-refresh-")
                for item in os.listdir(self.dir)), name)
        self.assertNotIn("early_slips.json",
                         refresh_mod.PRICED_ARTEFACTS)

    def test_ordinary_refresh_refuses_early_booked_codes(self):
        # Outside Arbiter final mode there is no standing-row
        # contract, so early booked codes protect the folder
        # exactly as main booked codes do.
        self.write_json("verdicts.json",
                        {"verdicts": [_selection()]})
        self.write("early_codes.json", '{"nonsenior": "E1"}\n')
        code = refresh_mod.main(
            ["--run-dir", self.dir, "--date", "2026-12-25",
             "--pace", "0", "--no-regate",
             "--invalidate-priced-board"],
            fetch_fn=lambda eid: _payload(price=2.10))
        self.assertEqual(code, 4)
        with open(os.path.join(self.dir, "verdicts.json")) as fh:
            self.assertEqual(
                json.load(fh)["verdicts"][0]["odds"], 1.80)
        with open(os.path.join(self.dir, "early_codes.json")) as fh:
            self.assertEqual(fh.read(), '{"nonsenior": "E1"}\n')

    def test_divergence_sentence_and_field_refresh_odds(self):
        # Lane 187, lane 186 finding 5: every Arbiter final
        # odds claim moves to the refreshed price, while the
        # written headline odds stay as written.
        verdict = _arbiter_selection()
        divergence = (
            "Written analysis headline differed from the "
            "Arbiter final. Written headline: Over/Under "
            "Over 2.5 at odds 1.95. Arbiter final: Over/Under "
            "(total=1.5) Over 1.5 at odds 1.80. The Arbiter "
            "final is the headline.")
        verdict["rationale"] += " " + divergence
        verdict["headline_divergence"] = divergence
        stats = refresh_mod.refresh(
            [verdict], lambda eid: _payload(price=2.40),
            date="2026-12-25", arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(
            verdict["rationale"].count("at odds 2.40"), 2)
        self.assertNotIn("Over 1.5 at odds 1.80",
                         verdict["rationale"])
        self.assertIn("Over 2.5 at odds 1.95",
                      verdict["rationale"])
        self.assertIn("Over 1.5 at odds 2.40",
                      verdict["headline_divergence"])
        self.assertNotIn("at odds 1.80",
                         verdict["headline_divergence"])

    def test_period_bearing_outcome_refreshes_final_odds(self):
        # Lane 189, lane 188 finding B: an abbreviation full
        # stop inside the outcome name must not block the
        # rewrite. Every Arbiter final odds claim moves to
        # the refreshed price, while the written headline
        # odds and a later unrelated odds claim stay as
        # written.
        verdict = _arbiter_selection()
        verdict["odds"] = 1.30
        divergence = (
            "Written analysis headline differed from the "
            "Arbiter final. Written headline: Over/Under "
            "Over 2.5 at odds 1.95. Arbiter final: Team Total "
            "St. Pauli Over at odds 1.30. The Arbiter final "
            "is the headline.")
        verdict["rationale"] = (
            "Arbiter final: Team Total St. Pauli Over at odds "
            "1.30. Chosen engine: goat. " + divergence
            + " Market note: another leg at odds 9.99.")
        verdict["headline_divergence"] = divergence
        stats = refresh_mod.refresh(
            [verdict], lambda eid: _payload(price=1.35),
            date="2026-12-25", arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(verdict["odds"], 1.35)
        self.assertEqual(
            verdict["rationale"].count(
                "St. Pauli Over at odds 1.35"), 2)
        self.assertNotIn("at odds 1.30", verdict["rationale"])
        self.assertIn("Over 2.5 at odds 1.95",
                      verdict["rationale"])
        self.assertIn("another leg at odds 9.99",
                      verdict["rationale"])
        self.assertIn("St. Pauli Over at odds 1.35",
                      verdict["headline_divergence"])
        self.assertNotIn("at odds 1.30",
                         verdict["headline_divergence"])
        self.assertIn("Over 2.5 at odds 1.95",
                      verdict["headline_divergence"])

    def _dc_selection(self, suppressed=False):
        note = ("The win and draw split is missing for this "
                "Double Chance selection. Only the combined "
                "cover chance is recorded, and the producer "
                "repair to record the split is queued.")
        divergence = (
            "Written analysis headline differed from the "
            "Arbiter final. Written headline: Over/Under "
            "Over 2.5 at odds 1.95. Arbiter final: Double "
            "Chance Home or Draw at odds 1.30. The Arbiter "
            "final is the headline.")
        verdict = {
            "eventId": "sr:match:77", "verdict": "SELECTION",
            "market": "Double Chance", "outcome": "Home or Draw",
            "specifier": "", "odds": 1.30,
            "market_id": "10", "market_family": "double_chance",
            "confidence": 72.0, "c_hat": 72.0,
            "raw_prob": 72.0, "implied_prob": 68.0,
            "p_win_pct": 72.0, "p_push_pct": 0.0,
            "p_lose_pct": 28.0, "ev_value": -6.4,
            "ev_printed_pts": -6.4, "raw_edge": 4.0,
            "value_edge": 4.0, "edge_live_pts": 4.0,
            "claimed_raw_edge_pts": 4.0,
            "edge_suppressed": False,
            "edge_suppressed_reason": None,
            "slip_eligible": True, "slip_ineligible_reason": None,
            "arbiter_final": True,
            "odds_snapshot_id": "snap-old",
            "odds_retrieved_at": "2026-12-24T21:04:19Z",
            "rationale": "Arbiter final: Double Chance "
                         "Home or Draw at odds 1.30. "
                         + divergence + " " + note,
            "headline_divergence": divergence,
            "bookAs": {"market_id": 10, "specifier": "",
                       "selection_desc": "Home or Draw",
                       "market_name": "Double Chance"},
            "odds_check": {"story_odds": 1.30},
            "double_chance_cover": {
                "event_id": "sr:match:77",
                "market": "Double Chance", "specifier": "",
                "outcome": "Home or Draw",
                "chosen_engine": "oracle",
                "source": "book_old",
                "snapshot_id": "snap-old",
                "binding": "snapshot_interim_no_generation_identity",
                "cover_pct": 72.0, "odds": 1.30,
                "split_status": "missing",
                "lone_split_field_cleared": None,
                "missing_split_note": note,
                "producer_split_repair": "queued"},
            "arbiter": {
                "mode": "live", "chosen_engine": "oracle",
                "slip_eligible": True,
                "odds_snapshot_id": "snap-old",
                "odds_source": "book_old",
                "final_pick": {
                    "event_id": "sr:match:77",
                    "market": "Double Chance", "specifier": "",
                    "outcome": "Home or Draw", "odds": 1.30,
                    "probability": 0.72,
                    "chosen_engine": "oracle",
                    "odds_snapshot_id": "snap-old",
                    "odds_source": "book_old"}},
        }
        if suppressed:
            verdict.update({
                "edge_suppressed": True,
                "edge_suppressed_reason": "dc_no_actual_triple",
                "ev_value": None, "ev_printed_pts": None,
                "raw_edge": None, "value_edge": None,
                "edge_live_pts": None,
                "claimed_raw_edge_pts": None,
                "slip_eligible": False,
                "slip_ineligible_reason":
                    "edge suppressed: dc_no_actual_triple"})
            verdict["arbiter"]["slip_eligible"] = False
        return verdict

    def _dc_payload(self, outcomes):
        return {"bizCode": 10000, "data": {"markets": [{
            "id": "10", "name": "Double Chance",
            "specifier": "",
            "outcomes": [{"desc": desc, "odds": str(odds)}
                         for desc, odds in outcomes]}]}}

    def test_dc_complete_triple_restores_suppressed_final(self):
        # Lane 187, lane 186 finding 3, mirror direction: a
        # final suppressed for want of a triple prices from
        # the complete refreshed triple and eligibility is
        # recomputed from that priced state.
        verdict = self._dc_selection(suppressed=True)
        payload = self._dc_payload([
            ("Home or Draw", 1.35), ("Home or Away", 1.20),
            ("Draw or Away", 2.60)])
        stats = refresh_mod.refresh(
            [verdict], lambda eid: payload,
            date="2026-12-25", arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["ok"], 1)
        self.assertEqual(verdict["odds"], 1.35)
        self.assertFalse(verdict["edge_suppressed"])
        self.assertTrue(verdict["slip_eligible"])
        self.assertTrue(verdict["arbiter"]["slip_eligible"])
        self.assertIsNone(verdict["slip_ineligible_reason"])
        self.assertAlmostEqual(verdict["ev_value"], -2.8)
        self.assertEqual(verdict["devig_method_live"],
                         "dc_margin_removed")
        self.assertEqual(verdict["dc_odds"],
                         {"1X": 1.35, "12": 1.20, "X2": 2.60})
        cover = verdict["double_chance_cover"]
        self.assertEqual(cover["odds"], 1.35)
        self.assertEqual(cover["cover_pct"], 72.0)
        self.assertEqual(cover["split_status"], "missing")
        self.assertEqual(cover["snapshot_id"],
                         verdict["odds_snapshot_id"])
        self.assertIn(cover["missing_split_note"],
                      verdict["rationale"])
        self.assertNotIn("p_win", verdict)
        self.assertNotIn("p_draw", verdict)
        self.assertEqual(
            (verdict["market"], verdict["outcome"],
             verdict["specifier"]),
            ("Double Chance", "Home or Draw", ""))
        self.assertIn("at odds 1.35",
                      verdict["headline_divergence"])
        self.assertNotIn("at odds 1.30",
                         verdict["headline_divergence"])

    def test_dc_incomplete_triple_pending_never_ineligible(self):
        # Exact outcome offered at 1.35 with no complete
        # triple: uncertainty pending the exact read, named,
        # never edge suppression or slip ineligibility for
        # drift while the market stands offered.
        verdict = self._dc_selection()
        payload = self._dc_payload([("Home or Draw", 1.35)])
        stats = refresh_mod.refresh(
            [verdict], lambda eid: payload,
            date="2026-12-25", arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["ok"], 0)
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["pending_needs"], 1)
        self.assertEqual(stats["dc_pending"], 1)
        self.assertEqual(verdict["verdict"], "SELECTION")
        self.assertEqual(verdict["odds"], 1.30)
        self.assertTrue(verdict["slip_eligible"])
        self.assertFalse(verdict["edge_suppressed"])
        self.assertTrue(verdict["needs_odds_refresh"])
        self.assertEqual(
            verdict["arbiter_refresh_pending_reason"],
            "dc_triple_incomplete_pending_exact_read")
        self.assertEqual(
            verdict["double_chance_cover"]["odds"], 1.30)
        self.assertNotIn("odds_snapshot_id", verdict)

    def test_dc_invalid_exact_odds_fail_closed_named(self):
        for bad in ("1.00", "x"):
            verdict = self._dc_selection()
            payload = self._dc_payload([
                ("Home or Draw", bad), ("Home or Away", 1.20),
                ("Draw or Away", 2.60)])
            stats = refresh_mod.refresh(
                [verdict], lambda eid: payload,
                date="2026-12-25", arbiter_final=True,
                now_fn=lambda: "2026-12-25T10:15:00Z")
            self.assertEqual(stats["ok"], 0, bad)
            self.assertEqual(stats["pending_needs"], 1, bad)
            self.assertEqual(verdict["odds"], 1.30, bad)
            self.assertTrue(verdict["slip_eligible"], bad)
            self.assertEqual(
                verdict["arbiter_refresh_pending_reason"],
                "dc_exact_outcome_invalid_odds", bad)

    def test_dc_partial_split_contradiction_fails_closed(self):
        verdict = self._dc_selection()
        verdict["p_win"] = 0.55
        payload = self._dc_payload([
            ("Home or Draw", 1.35), ("Home or Away", 1.20),
            ("Draw or Away", 2.60)])
        stats = refresh_mod.refresh(
            [verdict], lambda eid: payload,
            date="2026-12-25", arbiter_final=True,
            now_fn=lambda: "2026-12-25T10:15:00Z")
        self.assertEqual(stats["ok"], 0)
        self.assertEqual(stats["pending_needs"], 1)
        self.assertEqual(verdict["odds"], 1.30)
        self.assertNotIn("p_draw", verdict)
        self.assertEqual(
            verdict["arbiter_refresh_pending_reason"],
            "dc_partial_split_contradiction")


class ExactIdentityCopyRefreshTest(unittest.TestCase):
    def test_exact_identity_evaluated_copies_refresh_with_signed_row(self):
        verdict = {
            "eventId": "sr:match:677", "verdict": "SELECTION",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.55,
            "implied_prob": 64.516, "value_edge": 5.484,
            "raw_edge": 7.484, "claimed_raw_edge_pts": 7.5,
            "ev_value": 8.5, "odds_age_hours": 0.5,
            "odds_retrieved_at": "2026-12-25T12:00:00+01:00",
            "odds_snapshot_id": "snap-677",
            "arbiter_final": True,
            "bookAs": {"market_id": "18",
                       "market_name": "Over/Under",
                       "specifier": "total=1.5",
                       "selection_desc": "Over 1.5"},
            "goal_verifier": {"evidence_audit": {
                "verdict": "SUPPORTED", "audited_odds": 1.50}},
            "evaluated_families": {"totals": {
                "best_line": {
                    "market": "Over/Under", "market_id": "18",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5", "odds": 1.52,
                    "implied_prob": 65.789, "value_edge": 4.211,
                    "raw_edge": 6.211, "ev_value": 6.4,
                    "odds_age_hours": 9.0,
                    "goal_verifier": {"evidence_audit": {
                        "verdict": "SUPPORTED",
                        "audited_odds": 1.52}}},
                "priced_legs": [{
                    "market": "Over/Under", "market_id": "18",
                    "specifier": "total=2.5",
                    "outcome": "Over 2.5", "odds": 2.10}]}},
        }
        refresh_mod._stamp_arbiter_refresh(verdict, 1.52, "test")
        line = verdict["evaluated_families"]["totals"]["best_line"]
        self.assertEqual(line["odds"], 1.55)
        self.assertEqual(line["implied_prob"], 64.516)
        self.assertEqual(line["value_edge"], 5.484)
        self.assertEqual(line["raw_edge"], 7.484)
        self.assertEqual(line["ev_value"], 8.5)
        self.assertEqual(line["odds_age_hours"], 0.5)
        self.assertEqual(line["odds_snapshot_id"], "snap-677")
        self.assertEqual(
            line["goal_verifier"]["evidence_audit"]["audited_odds"],
            1.50)
        other = verdict["evaluated_families"]["totals"]["priced_legs"][0]
        self.assertEqual(other["odds"], 2.10)



if __name__ == "__main__":
    unittest.main()
