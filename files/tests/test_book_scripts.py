"""Regression tests for the book scripts (book_v6_corrected.py,
book_over15_3odds.py) — the binder fallbacks and the E3 safety rules.

The E2/E3 network is stubbed: get_json and subprocess.run are monkeypatched
with canned payloads, so no live call is ever made.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from ci_skip import require_fixture_or_skip
from datetime import datetime, timezone, timedelta

require_fixture_or_skip("runs_2026_12_01")

RUN = "/home/hatch/workspace/daily-runs/2026-12-01"
FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_book(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


V6 = load_book("book_v6", os.path.join(RUN, "v6_work", "book_v6_corrected.py"))
O15 = load_book("book_o15", os.path.join(RUN, "book_over15_3odds.py"))


def future_ms(hours=5):
    return int((datetime.now(timezone.utc) + timedelta(hours=hours)).timestamp() * 1000)


def past_ms(hours=1):
    return int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp() * 1000)


def canned(biz, est, status, markets):
    return {"bizCode": biz,
            "data": {"gameId": "g1", "estimateStartTime": est,
                     "matchStatus": status, "markets": markets} if biz == 10000 else None}


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": f"o{i}", "desc": d, "odds": 1.50 + 0.01 * i}
                         for i, d in enumerate(outcomes)]}


def leg(**kw):
    x = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "market": "Over/Under", "market_id": "m1", "specifier": "",
         "outcome": "Over 1.5", "odds": 1.50}
    x.update(kw)
    return x


class BinderCase(unittest.TestCase):
    def setUp(self):
        self._orig_sleep = V6.time.sleep
        V6.time.sleep = lambda s: None
        self._orig_get_json = V6.get_json

    def tearDown(self):
        V6.time.sleep = self._orig_sleep
        V6.get_json = self._orig_get_json

    def bind(self, module, leg_dict, payloads):
        """Bind one leg against a sequence of canned E2 payloads."""
        seq = list(payloads)
        module.get_json = lambda url: seq.pop(0)
        return module.bind_live(leg_dict, {})


class TestBinderFallbacks(BinderCase):
    def test_exact_match(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(10000, future_ms(), "Not start",
                   [market("m1", "Over/Under", "", ["Over 1.5", "Under 1.5"])])])
        self.assertIsNotNone(sel)
        self.assertIsNone(fb)
        self.assertEqual(sel["marketId"], "m1")

    def test_outcome_prefix_fallback(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(10000, future_ms(), "Not start",
                   [market("m1", "Over/Under", "", ["Over 1.5 (2nd Half)", "Under 1.5"])])])
        self.assertIsNotNone(sel)
        self.assertEqual(fb, "outcome_prefix")

    def test_market_id_fallback_when_name_is_a_desc(self):
        # The batch recorded the market DESC ('Asian Handicap') as the name;
        # the live name is 'Handicap'. The (id, specifier) pair is exact.
        sel, reason, fb = self.bind(V6, leg(market="Asian Handicap", market_id="m7",
                                            specifier="+1.5", outcome="Home"), [
            canned(10000, future_ms(), "Not start",
                   [market("m7", "Handicap", "+1.5", ["Home", "Away"])])])
        self.assertIsNotNone(sel)
        self.assertEqual(fb, "market_id")

    def test_market_id_outcome_only_when_unique(self):
        # Two live lines share the outcome desc: the (id, outcome) pair is
        # ambiguous, so the market-id-outcome fallback must NOT fire.
        sel, reason, fb = self.bind(V6, leg(market="Both Halves Under 1.5", market_id="m9",
                                            specifier="WRONG", outcome="No"), [
            canned(10000, future_ms(), "Not start",
                   [market("m9", "Both Halves Under X.5", "1.5", ["Yes", "No"]),
                    market("m9", "Both Halves Under X.5", "2.5", ["Yes", "No"])])])
        self.assertIsNone(sel)
        self.assertEqual(reason, "BOOK_AS_NOT_OFFERED")

    def test_specifier_tolerant_only_when_outcome_carries_the_line(self):
        # A totals outcome carries its line, so a specifier mismatch is safe.
        # (market_id is deliberately non-matching so the market-id fallbacks
        # cannot fire first.)
        sel, reason, fb = self.bind(V6, leg(specifier="WRONG", market_id="mZZ"), [
            canned(10000, future_ms(), "Not start",
                   [market("m1", "Over/Under", "", ["Over 1.5", "Under 1.5"])])])
        self.assertIsNotNone(sel)
        self.assertEqual(fb, "specifier_tolerant")
        # An AH outcome is a bare Home/Away: the specifier IS the line, so
        # the specifier-tolerant fallback must never fire there.
        sel, reason, fb = self.bind(V6, leg(market="Handicap", market_id="mZZ",
                                            specifier="WRONG", outcome="Home"), [
            canned(10000, future_ms(), "Not start",
                   [market("m7", "Handicap", "+1.5", ["Home", "Away"])])])
        self.assertIsNone(sel)
        self.assertEqual(reason, "BOOK_AS_NOT_OFFERED")

    def test_name_normalised_fallback(self):
        # Punctuation-only difference: "1st Half - Over/Under" vs
        # "1st Half Over/Under" normalises to the same name.
        sel, reason, fb = self.bind(V6, leg(market="1st Half - Over/Under",
                                            market_id="mZZ"), [
            canned(10000, future_ms(), "Not start",
                   [market("m9", "1st Half Over/Under", "", ["Over 1.5", "Under 1.5"])])])
        self.assertIsNotNone(sel)
        self.assertEqual(fb, "name_fallback")

    def test_genuinely_different_market_does_not_bind(self):
        # A full-time Over/Under leg must never bind to a 1st-half market,
        # even when the market id happens to be free: the names differ.
        sel, reason, fb = self.bind(V6, leg(market_id="mZZ"), [
            canned(10000, future_ms(), "Not start",
                   [market("m9", "1st Half Over/Under", "", ["Over 1.5", "Under 1.5"])])])
        self.assertIsNone(sel)
        self.assertEqual(reason, "BOOK_AS_NOT_OFFERED")

    def test_kickoff_too_close(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(10000, int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp() * 1000),
                   "Not start", [market("m1", "Over/Under", "", ["Over 1.5"])])])
        self.assertIsNone(sel)
        self.assertEqual(reason, "kickoff_too_close")

    def test_kickoff_unknown_when_no_estimate(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(10000, None, "Not start", [market("m1", "Over/Under", "", ["Over 1.5"])])])
        self.assertIsNone(sel)
        self.assertEqual(reason, "kickoff_unknown")

    def test_already_started(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(10000, future_ms(), "1st Half",
                   [market("m1", "Over/Under", "", ["Over 1.5"])])])
        self.assertIsNone(sel)
        self.assertTrue(reason.startswith("already_started:"))

    def test_fetch_failed_retries_once_then_binds(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(500, future_ms(), "Not start", []),
            canned(10000, future_ms(), "Not start",
                   [market("m1", "Over/Under", "", ["Over 1.5"])])])
        self.assertIsNotNone(sel)

    def test_fetch_failed_after_two_bad_responses(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(500, future_ms(), "Not start", []),
            canned(503, future_ms(), "Not start", [])])
        self.assertIsNone(sel)
        self.assertTrue(reason.startswith("fetch_failed:"))

    def test_book_as_not_offered(self):
        sel, reason, fb = self.bind(V6, leg(), [
            canned(10000, future_ms(), "Not start",
                   [market("m1", "Over/Under", "", ["Over 2.5", "Under 2.5"])])])
        self.assertIsNone(sel)
        self.assertEqual(reason, "BOOK_AS_NOT_OFFERED")


class TestPostJson(unittest.TestCase):
    def setUp(self):
        self._orig_run = subprocess.run
        self._orig_sleep = V6.time.sleep
        V6.time.sleep = lambda s: None

    def tearDown(self):
        subprocess.run = self._orig_run
        V6.time.sleep = self._orig_sleep

    def _module_with_fake_curl(self, module, results):
        calls = {"n": 0}

        class FakeOut:
            def __init__(self, rc, out):
                self.returncode, self.stdout, self.stderr = rc, out, b""

        def fake_run(*a, **k):
            calls["n"] += 1
            rc, out = results.pop(0)
            return FakeOut(rc, out)

        module.subprocess.run = fake_run
        return calls

    def test_timeout_is_not_retried(self):
        calls = self._module_with_fake_curl(V6, [(28, b"")])
        with self.assertRaises(RuntimeError) as cm:
            V6.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(calls["n"], 1)
        self.assertIn("NOT retried", str(cm.exception))

    def test_dns_and_connect_are_retried(self):
        calls = self._module_with_fake_curl(V6, [(7, b""), (6, b""), (7, b"")])
        with self.assertRaises(RuntimeError):
            V6.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(calls["n"], 3)

    def test_unparseable_response_is_not_retried(self):
        calls = self._module_with_fake_curl(V6, [(0, b"not json")])
        with self.assertRaises(RuntimeError) as cm:
            V6.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(calls["n"], 1)
        self.assertIn("NOT retried", str(cm.exception))

    def test_timeout_expired_exception_is_not_retried(self):
        calls = {"n": 0}

        def fake_run(*a, **k):
            calls["n"] += 1
            raise subprocess.TimeoutExpired(cmd="curl", timeout=70)

        V6.subprocess.run = fake_run
        with self.assertRaises(RuntimeError):
            V6.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(calls["n"], 1)

    def test_success_returns_parsed_json(self):
        self._module_with_fake_curl(V6, [(0, b'{"bizCode": 10000, "data": {"shareCode": "ABC123"}}')])
        status, resp = V6.post_json("https://example.invalid/x", {"a": 1}, timeout=1)
        self.assertEqual(resp["data"]["shareCode"], "ABC123")


class TestBookSlip(unittest.TestCase):
    def setUp(self):
        self._orig_post = V6.post_json
        self._orig_get = V6.get_json

    def tearDown(self):
        V6.post_json = self._orig_post
        V6.get_json = self._orig_get

    def test_one_leg_bind_error_does_not_crash_the_slip(self):
        V6.get_json = lambda url: canned(10000, "not-a-number", "Not start",
                                         [market("m1", "Over/Under", "", ["Over 1.5"])])
        rec = V6.book_slip("probe", [leg(), leg(eventId="sr:match:2", home="Other FC")], {})
        self.assertEqual(rec["error"], "no legs bound")
        self.assertTrue(all(u["reason"].startswith("bind_error:") for u in rec["unmatched"]))

    def test_ticket_legs_mismatch_is_an_error(self):
        V6.get_json = lambda url: canned(10000, future_ms(), "Not start",
                                         [market("m1", "Over/Under", "", ["Over 1.5"])])
        V6.post_json = lambda url, payload, timeout=60: (
            200, {"bizCode": 10000,
                  "data": {"shareCode": "ABC123", "shareURL": "https://x/ABC123",
                           "ticket": {"selections": []}}})  # ticket has 0 legs, booked 1
        rec = V6.book_slip("probe", [leg()], {})
        self.assertEqual(rec["code"], "ABC123")
        self.assertIsNotNone(rec["error"])
        self.assertIn("ticket legs 0 != booked 1", rec["error"])
        self.assertIsNone(rec["totalOdds"])

    def test_booked_legs_record_bound_market_id_and_specifier(self):
        V6.get_json = lambda url: canned(10000, future_ms(), "Not start",
                                         [market("m1", "Over/Under", "", ["Over 1.5"])])
        V6.post_json = lambda url, payload, timeout=60: (
            200, {"bizCode": 10000,
                  "data": {"shareCode": "ABC123", "shareURL": "https://x/ABC123",
                           "ticket": {"selections": [{"id": 1}]}}})
        rec = V6.book_slip("probe", [leg()], {})
        self.assertIsNone(rec["error"])
        self.assertEqual(rec["booked_legs"][0]["bound_market_id"], "m1")
        self.assertEqual(rec["booked_legs"][0]["bound_specifier"], "")
        self.assertEqual(rec["ticket_legs"], 1)


class TestOver15Legs(unittest.TestCase):
    def test_legs_are_resolved_by_event_id(self):
        vs = json.load(open(os.path.join(RUN, "verdicts_v6_corrected.json")))
        byid = {x.get("eventId"): x for x in vs}
        for eid, market_name, outcome in O15.LEGS:
            x = byid.get(eid)
            self.assertIsNotNone(x, eid)
            self.assertEqual(x.get("market"), market_name)
            self.assertEqual(x.get("outcome"), outcome)
            self.assertEqual(x.get("verdict"), "SELECTION")
        self.assertEqual(len(O15.LEGS), 3)


class TestMainJournal(unittest.TestCase):
    """main() journal behaviour (findings 9 and 11c). main() is run against
    a temp RUN dir with canned E2/E3 payloads, so no live call is ever made.
    A corrupt journal must abort before any E3 call; a second run with a
    valid journal must skip the journaled slips (no second E3 call)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self._saved = {}
        for mod in (V6, O15):
            self._saved[mod] = (mod.RUN, mod.get_json, mod.post_json,
                                mod.time.sleep)
            mod.time.sleep = lambda s: None
        self._orig_argv = sys.argv
        self.post_calls = {"n": 0}

    def tearDown(self):
        for mod, (run, gj, pj, sl) in self._saved.items():
            mod.RUN, mod.get_json, mod.post_json, mod.time.sleep = run, gj, pj, sl
        sys.argv = self._orig_argv

    def _canned_e2(self, module):
        module.get_json = lambda url: canned(
            10000, future_ms(), "Not start",
            [market("m1", "Over/Under", "", ["Over 1.5", "Under 1.5"])])

    def _canned_e3(self, module):
        def post(url, payload, timeout=60):
            self.post_calls["n"] += 1
            n = len(payload["selections"])
            code = f"C{self.post_calls['n']}"
            return (200, {"bizCode": 10000,
                          "data": {"shareCode": code,
                                   "shareURL": f"https://x/{code}",
                                   "ticket": {"selections": [{"id": i}
                                                             for i in range(n)]}}})
        module.post_json = post

    def _v6_slips(self):
        with open(os.path.join(self.dir, "slips_v6_corrected.json"), "w") as f:
            json.dump({"ranking": "test",
                       "top_10": {"legs": [leg()]},
                       "top_40": {"legs": [leg(eventId="sr:match:2",
                                               home="Other FC")]}}, f)

    def _o15_verdicts(self):
        vs = []
        for eid, home in (("sr:match:76161582", "FK Radnik Bijeljina"),
                          ("sr:match:72221444", "Coventry City"),
                          ("sr:match:77107396", "CD Numancia")):
            vs.append({"eventId": eid, "home": home, "away": "Away FC",
                       "verdict": "SELECTION", "market": "Over/Under",
                       "outcome": "Over 1.5", "odds": 1.30})
        with open(os.path.join(self.dir, "verdicts_v6_corrected.json"), "w") as f:
            json.dump(vs, f)

    def _write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def test_corrupt_journal_aborts_v6_no_e3_call(self):
        self._v6_slips()
        V6.RUN = self.dir
        self._canned_e2(V6)
        self._canned_e3(V6)
        self._write("booking_v6_corrected_journal.json",
                    '{"top_10": {"code": "ABC123", "booked": 1')
        sys.argv = ["book_v6_corrected.py"]
        with self.assertRaises(SystemExit) as cm:
            V6.main()
        self.assertIn("REFUSING TO BOOK", str(cm.exception))
        self.assertEqual(self.post_calls["n"], 0)

    def test_wrong_shape_journal_aborts_v6_no_e3_call(self):
        self._v6_slips()
        V6.RUN = self.dir
        self._canned_e2(V6)
        self._canned_e3(V6)
        self._write("booking_v6_corrected_journal.json", '["top_10"]')
        sys.argv = ["book_v6_corrected.py"]
        with self.assertRaises(SystemExit) as cm:
            V6.main()
        self.assertIn("REFUSING TO BOOK", str(cm.exception))
        self.assertIn("not a JSON object", str(cm.exception))
        self.assertEqual(self.post_calls["n"], 0)

    def test_corrupt_journal_aborts_o15_no_e3_call(self):
        self._o15_verdicts()
        O15.RUN = self.dir
        self._canned_e2(O15)
        self._canned_e3(O15)
        self._write("booking_over15_3odds_journal.json",
                    '{"over15_3odds": {"code": "U2TF86"')
        sys.argv = ["book_over15_3odds.py"]
        with self.assertRaises(SystemExit) as cm:
            O15.main()
        self.assertIn("REFUSING TO BOOK", str(cm.exception))
        self.assertEqual(self.post_calls["n"], 0)

    def test_force_overrides_corrupt_journal_v6(self):
        self._v6_slips()
        V6.RUN = self.dir
        self._canned_e2(V6)
        self._canned_e3(V6)
        self._write("booking_v6_corrected_journal.json",
                    '{"top_10": {"code": "ABC123", "booked": 1')
        sys.argv = ["book_v6_corrected.py", "--force"]
        self.assertEqual(V6.main(), 0)
        self.assertEqual(self.post_calls["n"], 2)
        # The corrupt file is replaced by a valid journal holding both codes.
        journal = json.load(open(os.path.join(
            self.dir, "booking_v6_corrected_journal.json")))
        self.assertEqual({k: v["code"] for k, v in journal.items()},
                         {"top_10": "C1", "top_40": "C2"})

    def test_rerun_skips_journaled_slips_v6(self):
        self._v6_slips()
        V6.RUN = self.dir
        self._canned_e2(V6)
        self._canned_e3(V6)
        sys.argv = ["book_v6_corrected.py"]
        self.assertEqual(V6.main(), 0)
        self.assertEqual(self.post_calls["n"], 2)
        first = json.load(open(os.path.join(self.dir, "codes_v6_corrected.json")))
        # Second run: the journal holds both codes, so both slips are
        # skipped and no second E3 call is made.
        self.assertEqual(V6.main(), 0)
        self.assertEqual(self.post_calls["n"], 2)
        second = json.load(open(os.path.join(self.dir, "codes_v6_corrected.json")))
        self.assertEqual([s["code"] for s in first["slips"]],
                         [s["code"] for s in second["slips"]])

    def test_rerun_skips_journaled_slip_o15(self):
        self._o15_verdicts()
        O15.RUN = self.dir
        self._canned_e2(O15)
        self._canned_e3(O15)
        sys.argv = ["book_over15_3odds.py"]
        self.assertEqual(O15.main(), 0)
        self.assertEqual(self.post_calls["n"], 1)
        first = json.load(open(os.path.join(self.dir, "codes_over15_3odds.json")))
        self.assertEqual(O15.main(), 0)
        self.assertEqual(self.post_calls["n"], 1)
        second = json.load(open(os.path.join(self.dir, "codes_over15_3odds.json")))
        self.assertEqual(first["slips"][0]["code"], second["slips"][0]["code"])


if __name__ == "__main__":
    unittest.main()
