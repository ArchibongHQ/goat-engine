#!/usr/bin/env python3
"""Recorded-fixture tests for msport.py / early_msport.py (Item G,
GET-only route). No network. Run:
  python3 -m unittest tests.test_msport_fetch -v
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import msport as mf  # noqa: E402
import early_msport  # noqa: E402


def load(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


def fake_transport(body, http_code=200):
    def t(eid):
        return http_code, body if isinstance(body, str) else json.dumps(body), 0
    return t


class TestExtract(unittest.TestCase):
    def test_1x2_live_upcoming(self):
        js = load("fixture_live_brentford_mancity.json")
        x12 = mf.extract_1x2(js["data"])
        self.assertEqual(x12, {"Home": "3.24", "Draw": "3.95", "Away": "2.13"})

    def test_1x2_recorded_finished(self):
        js = load("fixture_recorded_finished.json")
        x12 = mf.extract_1x2(js["data"])
        self.assertIsNotNone(x12)
        self.assertEqual(set(x12), {"Home", "Draw", "Away"})
        for v in x12.values():
            self.assertGreater(float(v), 1.0)

    def test_wider_market_set(self):
        js = load("fixture_live_brentford_mancity.json")
        mkts = mf.extract_markets(js["data"])
        self.assertEqual(len(mkts), 491)
        names = {m["name"] for m in mkts}
        self.assertIn("1x2", names)
        self.assertIn("Over/Under", names)
        ou = [m for m in mkts if m["name"] == "Over/Under"][0]
        self.assertTrue(all(o["odds"] for o in ou["outcomes"]))

    def test_finished_match_zero_markets(self):
        # Live probe on sr:match:72149938 after FT: bizCode 10000, 0 markets.
        rec = mf.record_for("sr:match:72149938",
                            {"bizCode": 10000, "data": {"markets": []}}, None)
        self.assertIsNone(rec["msport_1x2"])
        self.assertEqual(rec["markets_count"], 0)
        self.assertIn("0 markets", rec.get("note", ""))

    def test_event_not_found(self):
        js = load("fixture_recorded_notfound.json")
        rec = mf.record_for("sr:match:111111114276402", js, "bizCode 10000")
        # record_for only treats bizCode 10000 with data as priced; an empty
        # data dict yields no 1X2 and no crash.
        self.assertIsNone(rec["msport_1x2"])

    def test_post403_body_is_not_usable(self):
        js = load("fixture_recorded_post403.json")
        self.assertEqual(js["bizCode"], 19003)
        rec = mf.record_for("sr:match:72221460", js, "bizCode 19003 (HTTP 403): Forbidden")
        self.assertIsNone(rec["msport_1x2"])
        self.assertIn("19003", rec["error"])


class TestFetchEvent(unittest.TestCase):
    def test_success_first_try_no_retry(self):
        calls = []
        body = json.dumps(load("fixture_live_brentford_mancity.json"))

        def t(eid):
            calls.append(eid)
            return 200, body, 0

        js, err = mf.fetch_event("sr:match:72221460", transport=t, sleep=lambda s: None)
        self.assertIsNone(err)
        self.assertEqual(js["bizCode"], 10000)
        self.assertEqual(len(calls), 1)

    def test_429_then_success_backoff(self):
        sleeps = []
        seq = [(429, ""), (200, json.dumps(load("fixture_live_brentford_mancity.json")))]

        def t(eid):
            code, body = seq.pop(0)
            return code, body, 0

        js, err = mf.fetch_event("sr:match:72221460", transport=t,
                                 sleep=lambda s: sleeps.append(s))
        self.assertIsNone(err)
        self.assertEqual(js["bizCode"], 10000)
        self.assertEqual(sleeps, [1.0])  # growing backoff, first step

    def test_403_forbidden_exhausts_attempts(self):
        sleeps = []
        js, err = mf.fetch_event(
            "sr:match:72221460",
            transport=fake_transport(load("fixture_recorded_post403.json"), 403),
            sleep=lambda s: sleeps.append(s))
        self.assertIsNone(js)
        self.assertIn("19003", err)
        self.assertEqual(len(sleeps), 2)  # 3 attempts, 2 backoffs

    def test_non_json_exhausts_attempts(self):
        js, err = mf.fetch_event("sr:match:72221460",
                                 transport=fake_transport("<html>cf</html>", 403),
                                 sleep=lambda s: None)
        self.assertIsNone(js)
        self.assertIn("non-JSON", err)


class TestFetchAll(unittest.TestCase):
    def test_writes_only_inside_out_dir(self):
        body = json.dumps(load("fixture_live_brentford_mancity.json"))
        with tempfile.TemporaryDirectory() as d:
            out = mf.fetch_all(["sr:match:72221460"], out_dir=d,
                               transport=fake_transport(body),
                               sleep=lambda s: None)
            self.assertEqual(out["sr:match:72221460"]["msport_1x2"],
                             {"Home": "3.24", "Draw": "3.95", "Away": "2.13"})
            self.assertTrue(os.path.exists(os.path.join(d, "msport_comparison.json")))
            self.assertTrue(os.path.exists(
                os.path.join(d, "raw", "msport", "sr_match_72221460.json")))
            # cache hit on second run: transport must not be called again
            calls = []
            out2 = mf.fetch_all(["sr:match:72221460"], out_dir=d,
                                transport=lambda e: (calls.append(e), (200, "{}", 0))[1],
                                sleep=lambda s: None)
            self.assertEqual(calls, [])
            self.assertEqual(out2["sr:match:72221460"]["msport_1x2"],
                             {"Home": "3.24", "Draw": "3.95", "Away": "2.13"})

    def test_no_out_dir_no_writes(self):
        body = json.dumps(load("fixture_live_brentford_mancity.json"))
        out = mf.fetch_all(["sr:match:72221460"], out_dir=None,
                           transport=fake_transport(body), sleep=lambda s: None)
        self.assertEqual(out["sr:match:72221460"]["markets_count"], 491)

    def test_per_fixture_failure_never_raises(self):
        out = mf.fetch_all(["sr:match:72221460", "sr:match:1"], out_dir=None,
                           transport=fake_transport(
                               load("fixture_recorded_post403.json"), 403),
                           sleep=lambda s: None)
        self.assertTrue(all(v["msport_1x2"] is None for v in out.values()))
        self.assertTrue(all("error" in v for v in out.values()))


class TestPassParameterisation(unittest.TestCase):
    """The two pass scripts share the implementation and differ only in
    their run-folder defaults — the same split as the originals."""

    def test_main_pass_defaults(self):
        self.assertEqual(mf.EVENTS_FILE, "fixtures.json")
        self.assertEqual(mf.OUT_NAME, "msport_comparison.json")
        self.assertEqual(mf.LABEL, "msport")

    def test_early_pass_defaults(self):
        self.assertEqual(early_msport.EVENTS_FILE, "early_events.json")
        self.assertEqual(early_msport.OUT_NAME, "early_msport_comparison.json")
        self.assertEqual(early_msport.LABEL, "early_msport")

    def test_fetch_all_honours_out_name(self):
        body = json.dumps(load("fixture_live_brentford_mancity.json"))
        with tempfile.TemporaryDirectory() as d:
            out = mf.fetch_all(["sr:match:72221460"], out_dir=d,
                               out_name="early_msport_comparison.json",
                               transport=fake_transport(body),
                               sleep=lambda s: None)
            self.assertEqual(out["sr:match:72221460"]["msport_1x2"],
                             {"Home": "3.24", "Draw": "3.95", "Away": "2.13"})
            self.assertTrue(os.path.exists(
                os.path.join(d, "early_msport_comparison.json")))
            self.assertFalse(os.path.exists(
                os.path.join(d, "msport_comparison.json")))

    def test_main_defaults_run_from_run_folder(self):
        # No-arg contract: `python3 msport.py` in a run folder reads
        # ./fixtures.json and writes ./msport_comparison.json.
        body = json.dumps(load("fixture_live_brentford_mancity.json"))
        with tempfile.TemporaryDirectory() as d:
            events_path = os.path.join(d, "fixtures.json")
            with open(events_path, "w") as f:
                json.dump([{"eventId": "sr:match:72221460",
                            "home": "Brentford", "away": "Man City"}], f)
            cwd = os.getcwd()
            os.chdir(d)
            try:
                import msport as m2
                real_fetch = m2.fetch_event
                m2.fetch_event = lambda eid, transport=m2.curl_get, sleep=__import__("time").sleep: (json.loads(body), None)
                try:
                    self.assertEqual(m2.main([]), 0)
                finally:
                    m2.fetch_event = real_fetch
            finally:
                os.chdir(cwd)
            self.assertTrue(os.path.exists(
                os.path.join(d, "msport_comparison.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
