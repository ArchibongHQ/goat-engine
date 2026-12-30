"""Regression tests for book_slips_api.py — F-224.

The main-run booker recorded bound_market_id / bound_market /
bound_outcome / bound_odds per booked leg but never bound_specifier
(or bound_outcome_id). run_checklist.py book-verify (C9 triple check)
compares (bound_market_id, bound_specifier) against the slip leg's
(market_id, specifier); a missing bound_specifier reads as "", so
every non-empty-specifier leg FAILed. The early-pass booker
(book_early_slips.py) records both fields — this booker must too.

The E2/E3 network is stubbed: get_json and post_json are
monkeypatched with canned payloads, so no live call is ever made.
main() is run with --book against a temp run dir.

Run: python3 -m unittest tests.test_book_slips_api -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import suite_gate  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_composition_fixture import (  # noqa: E402
    write_passing_gate_composition)


def load_book_slips_api():
    path = os.path.join(FILES, "book_slips_api.py")
    spec = importlib.util.spec_from_file_location("book_slips_api", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BSA = load_book_slips_api()


def future_ms(hours=5):
    return int((datetime.now(timezone.utc) + timedelta(hours=hours)).timestamp() * 1000)


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": oid, "desc": desc, "odds": odds}
                         for oid, desc, odds in outcomes]}


EVENTS = {
    "sr:match:1": {"eventId": "sr:match:1", "gameId": "g1",
                   "estimateStartTime": future_ms(), "matchStatus": "Not start",
                   "markets": [market("18", "Over/Under", "total=1.5",
                                      [("o1", "Over 1.5", 1.50),
                                       ("o2", "Under 1.5", 2.50)])]},
    "sr:match:2": {"eventId": "sr:match:2", "gameId": "g2",
                   "estimateStartTime": future_ms(), "matchStatus": "Not start",
                   "markets": [market("1", "1X2", "",
                                      [("o1", "Home", 2.00),
                                       ("o2", "Draw", 3.40),
                                       ("o3", "Away", 3.60)])]},
}


def leg(**kw):
    x = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "market": "Over/Under", "market_id": "18", "specifier": "total=1.5",
         "outcome": "Over 1.5", "odds": 1.50,
         # Clean-slip lb_ev fields (15 Dec 2026): every
         # non-Lottery slip excludes negative/missing lb_ev, so a
         # bookable synthetic leg carries them.
         "c_hat": 88.0, "confidence": 88.0, "lb_ev": 0.05,
         # De-vigged implied near confidence: coherent leg
         # (Option A coherence quarantine, 17 Dec 2026).
         "implied_prob": 80.0, "odds_age_hours": 1.0}
    x.update(kw)
    # Gate-clean under the armed release gate (19 Dec 2026):
    # consistent edge and a fresh audit stamp on the exact leg.
    # value_edge is confidence minus de-vigged implied (20 Dec
    # 2026 release gate correction), not minus raw 100/odds.
    x.setdefault("value_edge",
                 round(x["confidence"] - x["implied_prob"], 2))
    x.setdefault("goal_verifier", {"evidence_audit": {
        "verdict": "SUPPORTED",
        "audited_market": x["market"],
        "audited_specifier": x["specifier"],
        "audited_outcome": x["outcome"],
        "audited_odds": x["odds"]}})
    return x


class BookSlipsApiCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        # main() takes the date from the run-dir basename.
        self.run_dir = os.path.join(self.dir, "2026-12-07")
        os.makedirs(self.run_dir)
        self._saved = (BSA.get_json, BSA.post_json, BSA.time.sleep)
        BSA.time.sleep = lambda s: None
        self._orig_argv = sys.argv
        self.post_calls = {"n": 0}

    def tearDown(self):
        BSA.get_json, BSA.post_json, BSA.time.sleep = self._saved
        sys.argv = self._orig_argv

    def _stub_network(self):
        def get_json(url, retries=3):
            if "pcUpcomingEvents" in url:
                return {"bizCode": 10000,
                        "data": {"totalNum": 2,
                                 "tournaments": [{"name": "Test League",
                                                  "events": [
                                                      {"eventId": "sr:match:1",
                                                       "homeTeamName": "Home FC",
                                                       "awayTeamName": "Away FC",
                                                       "estimateStartTime": future_ms()},
                                                      {"eventId": "sr:match:2",
                                                       "homeTeamName": "Other FC",
                                                       "awayTeamName": "Third FC",
                                                       "estimateStartTime": future_ms()},
                                                  ]}]}}
            if "factsCenter/event" in url:
                for eid, ev in EVENTS.items():
                    if eid.replace(":", "%3A") in url or eid in url:
                        return {"bizCode": 10000, "data": ev}
                return {"bizCode": 10000, "data": {}}
            if "/orders/share/" in url:
                # Reload echoes the selections actually posted,
                # as the real share read does.
                posted = getattr(self, "_posted_selections", None) or [
                    {"eventId": "sr:match:1", "marketId": "18",
                     "specifier": "total=1.5", "outcomeId": "o1"},
                    {"eventId": "sr:match:2", "marketId": "1",
                     "specifier": "", "outcomeId": "o1"}]
                return {"bizCode": 10000,
                        "data": {"ticket": {"selections": posted},
                                  "outcomes": [dict(EVENTS["sr:match:1"]),
                                               dict(EVENTS["sr:match:2"])]}}
            raise AssertionError(f"unexpected GET {url}")

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            self._posted_selections = [
                {"eventId": sel.get("eventId"),
                 "marketId": sel.get("marketId"),
                 "specifier": sel.get("specifier") or "",
                 "outcomeId": sel.get("outcomeId")}
                for sel in payload["selections"]]
            n = len(payload["selections"])
            return (200, {"bizCode": 10000,
                          "data": {"shareCode": "TEST01",
                                   "shareURL": "https://x/TEST01",
                                   "ticket": {"selections": [{"id": i}
                                                             for i in range(n)]}}})

        BSA.get_json = get_json
        BSA.post_json = post_json

    def _write_slips(self, slips):
        with open(os.path.join(self.run_dir, "slips.json"), "w") as f:
            json.dump({"slips": slips}, f)
        # Release gate wiring (19 Dec 2026): booking refuses
        # without a passed gate record beside slips.json.
        with open(os.path.join(self.run_dir, "release_gate.json"),
                  "w") as f:
            json.dump({"passed": True}, f)
        # Suite stop rule (23 Dec 2026): the pipeline booker
        # also refuses --book without a fresh green suite
        # record, so the fixture carries the record a real
        # run folder holds after the recorded repo suite.
        # The gate itself is pinned in
        # test_pipeline_booker_suite_gate_20261223.py.
        with open(os.path.join(self.run_dir, "main_suite.log"),
                  "w", encoding="utf-8") as _lf:  # bound suite log
            _lf.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
        with open(os.path.join(self.run_dir,
                               "suite_result.json"),
                  "w", encoding="utf-8") as f:
            json.dump({
                "status": "PASS", "exit_code": 0,
                "run_date": "2026-12-07",
                "suite_dir": FILES,
                **suite_gate.suite_provenance(FILES),
                "suite_log_sha256": hashlib.sha256(
                    b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest(),
                "log": "main_suite.log",
                "result_line": "OK (skipped=35)",
                "recorded_at_utc":
                    datetime.now(timezone.utc).isoformat()}, f)

    def _book(self):
        # Test-change-reason: booking authority is the full gate
        # composition on one generation since 25 Dec 2026, so the
        # fixture writes every governing record passing on this
        # board and the real gate judges them. No bypass.
        write_passing_gate_composition(self.run_dir)
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir, "--book"]
        self.assertEqual(BSA.main(), 0)
        with open(os.path.join(self.run_dir, "booking_2026-12-07.json")) as f:
            return json.load(f)

    def test_booked_legs_record_bound_specifier_and_outcome_id(self):
        # F-224: a non-empty-specifier leg must record the specifier
        # it was bound to, and the live outcome id — the C9 triple
        # check compares (bound_market_id, bound_specifier) against
        # the slip leg, and the early-pass booker records both.
        self._stub_network()
        self._write_slips([{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}])
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self.assertIsNone(entry["error"])
        self.assertEqual(entry["booked"], 2)
        self.assertEqual(self.post_calls["n"], 1)
        legs = entry["booked_legs"]
        self.assertEqual(len(legs), 2)
        # Non-empty specifier leg: specifier and outcome id recorded.
        self.assertEqual(legs[0]["bound_market_id"], "18")
        self.assertEqual(legs[0]["bound_specifier"], "total=1.5")
        self.assertEqual(legs[0]["bound_outcome_id"], "o1")
        # Empty-specifier leg: the keys exist and record "" / the id,
        # so the C9 check compares "" against "" instead of a missing key.
        self.assertEqual(legs[1]["bound_market_id"], "1")
        self.assertEqual(legs[1]["bound_specifier"], "")
        self.assertEqual(legs[1]["bound_outcome_id"], "o1")
        # The recorded triple matches the slip leg, as C9 requires.
        with open(os.path.join(self.run_dir, "slips.json")) as f:
            slips = json.load(f)["slips"]
        slip_legs = {l["eventId"]: l for l in slips[0]["legs"]}
        for bl in legs:
            sl = slip_legs[bl["eventId"]]
            self.assertEqual(str(bl["bound_market_id"]), str(sl["market_id"]))
            self.assertEqual(str(bl["bound_specifier"] or ""),
                             str(sl["specifier"] or ""))


    def test_withheld_board_refuses_before_any_booking_call(self):
        # Negative gate proof beside the passing composition
        # fixture: a withheld board refuses with exit 2 and no
        # booking call is made, even with every governing record
        # passing on the same generation.
        self._stub_network()
        self._write_slips([{"name": "Test slip", "legs": [leg()]}])
        write_passing_gate_composition(self.run_dir)
        with open(os.path.join(self.run_dir,
                               "withheld_release_gate.txt"),
                  "w", encoding="utf-8") as f:
            f.write("WITHHELD fixture board\n")
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir,
                    "--book"]
        with self.assertRaises(SystemExit) as caught:
            BSA.main()
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(self.post_calls["n"], 0)


class BookSlipsApiAlreadyBookedCase(BookSlipsApiCase):
    """F-244 / F-259: an already-booked slip keeps its recorded legs.

    A journal-skipped slip's legs come from the existing booking file
    (the journal holds code/odds only); a NEVER_REBOOK (Overnight)
    slip's legs come from early_booking.json. Both write error None
    with a note — the booking is faithful, it was simply made earlier.
    For a carried slip, requested is the early code's leg count, not
    the slips.json entry's (F-259: 1 requested / 10 booked failed
    book-verify's shortfall line).
    """

    def _write(self, name, doc):
        with open(os.path.join(self.run_dir, name), "w") as f:
            json.dump(doc, f)

    def _early_leg(self, eid, odds=2.00):
        return {"eventId": eid, "match": "Early FC v Night FC",
                "bound_market": "1X2", "bound_market_id": "1",
                "bound_specifier": "", "bound_outcome": "Home",
                "bound_outcome_id": "o1", "bound_odds": odds,
                "analysed_odds": odds, "reprice": None}

    def test_journal_skipped_slip_keeps_recorded_legs(self):
        # F-244: the slip already has a journaled code; the existing
        # booking file holds its 2 bound legs. The re-run must not
        # re-book (no E3 POST) and must not write booked_legs [].
        self._stub_network()
        self._write_slips([{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}])
        prev_legs = [dict(self._early_leg("sr:match:1", 1.50),
                          bound_market="Over/Under",
                          bound_market_id="18",
                          bound_specifier="total=1.5",
                          bound_outcome="Over 1.5"),
                     self._early_leg("sr:match:2", 2.00)]
        self._write("booking_2026-12-07_journal.json",
                    {"slips": {"Test slip": {
                        "code": "JRN001",
                        "loadUrl": "https://x/JRN001",
                        "booked": 2, "totalOdds": 3.00}}})
        self._write("booking_2026-12-07.json",
                    {"date": "2026-12-07", "slips": {"Test slip": {
                        "code": "JRN001", "requested": 2, "booked": 2,
                        "totalOdds": 3.00, "booked_legs": prev_legs,
                        "unmatched": [], "error": None}}})
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self.assertEqual(self.post_calls["n"], 0)
        self.assertEqual(entry["code"], "JRN001")
        self.assertEqual(entry["booked_legs"], prev_legs)
        self.assertEqual(entry["unmatched"], [])
        self.assertIsNone(entry["error"])
        self.assertIn("already journaled", entry["note"])

    def test_overnight_carry_uses_early_legs_and_count(self):
        # F-244 + F-259: slips.json Overnight has 1 leg (the rest
        # kicked off) but the early code KHEXJ6 carries 3. requested
        # must be 3 (the carried slip's legs), not 1, and the booked
        # legs are the early pass's, copied verbatim.
        self._stub_network()
        self._write_slips([{"name": "Overnight", "legs": [
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}])
        self._write("early_codes.json",
                    {"slips": [{"category": "Overnight", "code": "KHEXJ6",
                                "loadUrl": "https://x/KHEXJ6", "legs": 3,
                                "combined_odds": 8.00}]})
        early_legs = [self._early_leg("sr:match:9000001"),
                      self._early_leg("sr:match:9000002"),
                      self._early_leg("sr:match:9000003")]
        self._write("early_booking.json",
                    {"slips": {"Overnight": {"booked_legs": early_legs,
                                             "unmatched": []}}})
        booking = self._book()
        entry = booking["slips"]["Overnight"]
        self.assertEqual(self.post_calls["n"], 0)
        self.assertEqual(entry["code"], "KHEXJ6")
        self.assertEqual(entry["requested"], 3)
        self.assertEqual(entry["booked"], 3)
        self.assertEqual(entry["booked_legs"], early_legs)
        self.assertEqual(entry["totalOdds"], 8.00)
        # Security review high 8: the stub reload returns 2 legs
        # for a 3-leg early code, so identity is unproven and
        # the entry ships unverified with the reason named,
        # never trusted on the early file alone.
        self.assertFalse(entry["verified"])
        self.assertIn("identity unproven", entry["error"])
        self.assertIn("early pass", entry["note"])

    def test_overnight_carry_without_early_booking_keeps_error_shape(self):
        # F-244 fallback: no early booking record exists, so the entry
        # keeps the error shape — the checklist must fail honestly
        # rather than claim legs it never saw.
        self._stub_network()
        self._write_slips([{"name": "Overnight", "legs": [
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}])
        self._write("early_codes.json",
                    {"slips": [{"category": "Overnight", "code": "KHEXJ6",
                                "loadUrl": "https://x/KHEXJ6", "legs": 1,
                                "combined_odds": 2.00}]})
        booking = self._book()
        entry = booking["slips"]["Overnight"]
        self.assertEqual(entry["code"], "KHEXJ6")
        self.assertEqual(entry["booked_legs"], [])
        self.assertEqual(entry["error"],
                         "already booked by early pass — not re-booked")

    def test_unmappable_slip_is_a_faithful_drop(self):
        # F-245: the slip's only leg is no longer offered, so nothing
        # binds. The entry is a faithful drop — booked 0, the leg in
        # unmatched with its allowed reason, no code, no error — not a
        # booking failure.
        self._stub_network()
        self._write_slips([{"name": "Gone slip", "legs": [
            leg(market="1X2", market_id="1", specifier="",
                outcome="Home", odds=2.00)]}])
        booking = self._book()
        entry = booking["slips"]["Gone slip"]
        self.assertEqual(self.post_calls["n"], 0)
        self.assertIsNone(entry["code"])
        self.assertEqual(entry["requested"], 1)
        self.assertEqual(entry["booked"], 0)
        self.assertIsNone(entry["totalOdds"])
        self.assertEqual(entry["booked_legs"], [])
        self.assertEqual(len(entry["unmatched"]), 1)
        self.assertEqual(entry["unmatched"][0]["reason"],
                         "BOOK_AS_NOT_OFFERED")
        self.assertIsNone(entry["error"])
        self.assertIn("dropped", entry["note"])


class BookSlipsApiE3FailureCase(BookSlipsApiCase):
    """F-258: an ambiguous E3 failure is a faithful drop, not a booked slip.

    The submitted chunk was never confirmed, so booked is 0 and the
    chunk legs go into unmatched with the bind_error reason; the error
    is kept as the reason for the drop and the POST is never retried.
    """

    def _two_leg_slip(self):
        return [{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}]

    def _assert_faithful_drop(self, entry):
        self.assertEqual(self.post_calls["n"], 3)
        self.assertIsNone(entry["code"])
        self.assertEqual(entry["requested"], 2)
        self.assertEqual(entry["booked"], 0)
        self.assertIsNone(entry["totalOdds"])
        self.assertEqual(len(entry["unmatched"]), 2)
        self.assertEqual(
            {u["eventId"] for u in entry["unmatched"]},
            {"sr:match:1", "sr:match:2"})
        for u in entry["unmatched"]:
            self.assertEqual(
                u["reason"], "mint_failed: E3 POST ambiguous after 3 attempts")
        self.assertEqual(entry["unmatched"][0]["market"], "Over/Under")
        self.assertEqual(entry["unmatched"][0]["market_id"], "18")
        self.assertEqual(entry["unmatched"][1]["market"], "1X2")
        self.assertEqual(entry["unmatched"][1]["market_id"], "1")

    def test_e3_exception_is_a_faithful_drop(self):
        self._stub_network()

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            raise RuntimeError(
                "E3 POST ambiguous: unparseable response — the "
                "share-code request may have reached the server; "
                "NOT retried")

        BSA.post_json = post_json
        self._write_slips(self._two_leg_slip())
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self._assert_faithful_drop(entry)
        self.assertTrue(entry["error"].startswith(
            "RuntimeError: E3 POST ambiguous"))

    def test_e3_none_code_is_a_faithful_drop(self):
        self._stub_network()

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            return (200, {"bizCode": 19411, "data": {}})

        BSA.post_json = post_json
        self._write_slips(self._two_leg_slip())
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self._assert_faithful_drop(entry)
        self.assertIn("19411", entry["error"])

    def test_ambiguous_then_success_books_code(self):
        self._stub_network()
        calls = {"n": 0}
        def post_json(url, payload, timeout=60):
            calls["n"] += 1
            self.post_calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError(
                    "E3 POST ambiguous: curl rc=28 timeout")
            return (200, {"bizCode": 10000, "data": {
                "shareCode": "RETRY1",
                "ticket": {"selections": [1, 2]}}})
        BSA.post_json = post_json
        self._write_slips(self._two_leg_slip())
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self.assertEqual(calls["n"], 2)
        self.assertEqual(entry["code"], "RETRY1")
        self.assertEqual(entry["booked"], 2)

    def test_rate_limit_then_success_books_code(self):
        self._stub_network()
        calls = {"n": 0}
        def post_json(url, payload, timeout=60):
            calls["n"] += 1
            self.post_calls["n"] += 1
            if calls["n"] == 1:
                return (200, {"bizCode": 19411, "data": {}})
            return (200, {"bizCode": 10000, "data": {
                "shareCode": "RETRY2",
                "ticket": {"selections": [1, 2]}}})
        BSA.post_json = post_json
        self._write_slips(self._two_leg_slip())
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self.assertEqual(calls["n"], 2)
        self.assertEqual(entry["code"], "RETRY2")
        self.assertEqual(entry["booked"], 2)


class TestMergeBookingSlips(unittest.TestCase):
    """F-252: a re-booked slip REPLACES its earlier booking entry.

    Proved on synthetic booking files, no network: the 9 Dec merged
    file held both the 03:06 display-name entry and the re-book's
    normalized-name entry for the same slip, and the checklist read
    the stale one first.
    """

    def _entry(self, code, legs=2):
        return {"code": code, "requested": legs, "booked": legs,
                "totalOdds": 3.00, "booked_legs": [],
                "unmatched": [], "error": None}

    def test_rebook_replaces_stale_entry_in_either_spelling(self):
        # Existing file: the 03:06 run's entries under BOTH spellings
        # (the legacy booker's normalized keys + this booker's display
        # keys). The re-book writes fresh display-keyed entries.
        existing = {"3 odds": self._entry("OLD001"),
                    "three_odds": self._entry("OLD001"),
                    "100 odds": self._entry("OLD100")}
        new = {"3 odds": self._entry("NEW001"),
               "100 odds": self._entry("NEW100")}
        merged = BSA._merge_booking_slips(existing, new, BSA.NEVER_REBOOK)
        self.assertEqual(sorted(merged), ["100 odds", "3 odds"])
        self.assertEqual(merged["3 odds"]["code"], "NEW001")
        self.assertEqual(merged["100 odds"]["code"], "NEW100")

    def test_rebook_replaces_normalized_existing_entry(self):
        # Existing file keyed normalized only (legacy booker); the
        # re-book is display-keyed. One entry per slip survives.
        existing = {"three_odds": self._entry("OLD001")}
        merged = BSA._merge_booking_slips(
            existing, {"3 odds": self._entry("NEW001")}, BSA.NEVER_REBOOK)
        self.assertEqual(list(merged), ["3 odds"])
        self.assertEqual(merged["3 odds"]["code"], "NEW001")

    def test_never_rebook_existing_entry_stands_verbatim(self):
        # Overnight's early-pass record is never replaced — in either
        # spelling of the existing key.
        for existing_key in ("Overnight", "overnight"):
            existing = {existing_key: self._entry("KHEXJ6", legs=10)}
            merged = BSA._merge_booking_slips(
                existing, {"Overnight": self._entry("OTHER", legs=10)},
                BSA.NEVER_REBOOK)
            self.assertEqual(list(merged), [existing_key])
            self.assertEqual(merged[existing_key]["code"], "KHEXJ6")

    def test_untouched_slips_survive(self):
        existing = {"3 odds": self._entry("OLD001"),
                    "100 odds": self._entry("OLD100")}
        merged = BSA._merge_booking_slips(
            existing, {"3 odds": self._entry("NEW001")}, BSA.NEVER_REBOOK)
        self.assertEqual(merged["100 odds"]["code"], "OLD100")


class BookSlipsApiRepriceCase(BookSlipsApiCase):
    """F5c: bind_leg re-prices against morning + Pinnacle fair close.

    Reuses the stubbed network from BookSlipsApiCase (no live call).
    """

    def _ctx(self, fair_closes=None, shifts=None):
        return {"fair_closes": fair_closes or {},
                "lineup_shifts": shifts or {},
                "lineup_status": {}}

    def test_bind_drops_leg_below_fair_close(self):
        self._stub_network()
        listing = BSA.fetch_listing()
        # 1X2 Home leg: morning 2.00, live 2.00, fair close 2.20 —
        # live below fair -> drop, booking decision, not a gate.
        sel, reason, audit = BSA.bind_leg(
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0),
            {}, listing,
            self._ctx({"sr:match:2": {"Home": 2.20}}))
        self.assertIsNone(sel)
        self.assertEqual(reason, "repriced_below_fair_close")
        self.assertEqual(audit["reprice"]["action"], "drop")

    def test_bind_records_reprice_without_dropping(self):
        self._stub_network()
        listing = BSA.fetch_listing()
        # Morning 2.10, live 2.00, fair 1.90: shortened toward the
        # close but still above fair -> binds, record attached.
        sel, reason, audit = BSA.bind_leg(
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.10),
            {}, listing,
            self._ctx({"sr:match:2": {"Home": 1.90}}))
        self.assertIsNotNone(sel)
        self.assertIsNone(reason)
        self.assertEqual(sel["_reprice"]["action"], "reprice")
        self.assertEqual(sel["odds"], 2.00)

    def test_bind_without_context_books_at_live_as_before(self):
        self._stub_network()
        listing = BSA.fetch_listing()
        sel, reason, audit = BSA.bind_leg(
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0),
            {}, listing)
        self.assertIsNotNone(sel)
        self.assertIsNone(reason)
        self.assertNotIn("_reprice", sel)

    def test_bind_drops_on_adverse_lineup_plus_shortening(self):
        self._stub_network()
        listing = BSA.fetch_listing()
        # No fair close; adverse lineup (-0.015 = one missing core
        # starter, shrunk) + live shortened 2.10 -> 2.00 -> drop.
        sel, reason, audit = BSA.bind_leg(
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.10),
            {}, listing,
            self._ctx(shifts={"sr:match:2": -0.015}))
        self.assertIsNone(sel)
        self.assertEqual(reason, "repriced_lineup_adverse")

    def test_book_with_fair_close_file_drops_below_fair_leg(self):
        # main() loads sharp_closing.json from the run dir; a 1X2 leg
        # below its fair close is unmatched with the re-price reason
        # and the re-price record, while the other leg still books.
        self._stub_network()
        with open(os.path.join(self.run_dir, "sharp_closing.json"),
                  "w") as f:
            json.dump({"sr:match:2": {
                "fair_odds": {"Home": 2.20, "Draw": 3.40,
                              "Away": 3.60},
                "bookmaker": "pinnacle",
                "source": "oddspapi:pinnacle:history"}}, f)
        self._write_slips([{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}])
        booking = self._book()
        entry = booking["slips"]["Test slip"]
        self.assertEqual(entry["booked"], 1)
        self.assertEqual(len(entry["unmatched"]), 1)
        self.assertEqual(entry["unmatched"][0]["reason"],
                         "repriced_below_fair_close")
        self.assertEqual(entry["unmatched"][0]["reprice"]["action"],
                         "drop")
        # NOTE: the stubbed share-read always returns both legs, so
        # the 1-leg code reloads as "trimmed" and the entry carries
        # no booked_legs (a stub artifact, not a re-price finding).
        # The drop itself is proven above: bound 1/2, unmatched
        # reason + re-price record.

class BookSlipsApiE3Case(BookSlipsApiCase):
    """F-258: an ambiguous E3 failure is a faithful drop, not a
    booked slip. The submitted chunk was never confirmed booked, so
    the entry must read booked 0 with the chunk legs in unmatched
    (reason bind_error:), no code, no total odds — never
    booked: len(chunk) with the legs in limbo."""

    def _stub_e3_exception(self):
        self._stub_network()
        orig_post = BSA.post_json

        def post_json(url, payload, timeout=60):
            raise RuntimeError(
                "E3 POST ambiguous: unparseable response — the "
                "share-code request may have reached the server; "
                "NOT retried")

        BSA.post_json = post_json

    def _stub_e3_none(self):
        self._stub_network()

        def post_json(url, payload, timeout=60):
            return (200, {"bizCode": 12345, "data": {}})

        BSA.post_json = post_json

    def _two_leg_slip(self):
        self._write_slips([{"name": "Test slip", "legs": [
            leg(),
            leg(eventId="sr:match:2", home="Other FC", away="Third FC",
                market="1X2", market_id="1", specifier="", outcome="Home",
                odds=2.00, confidence=70.0, c_hat=70.0,
                implied_prob=62.0)]}])

    def _assert_faithful_drop(self, entry, error_substr):
        self.assertIsNone(entry["code"])
        self.assertIsNone(entry["totalOdds"])
        self.assertEqual(entry["requested"], 2)
        self.assertEqual(entry["booked"], 0)
        self.assertEqual(entry["booked_legs"], [])
        self.assertIn(error_substr, entry["error"])
        dropped = entry["unmatched"]
        self.assertEqual(len(dropped), 2)
        self.assertEqual({d["eventId"] for d in dropped},
                         {"sr:match:1", "sr:match:2"})
        for d in dropped:
            self.assertTrue(
                d["reason"].startswith("mint_failed:"),
                f"drop reason must be mint_failed:, got {d['reason']!r}")
        # The dropped legs name what was bound, so the shortfall is
        # accountable in slip-merge.
        self.assertEqual(dropped[0]["match"], "Home FC v Away FC")
        self.assertEqual(dropped[0]["market"], "Over/Under")
        self.assertEqual(dropped[0]["outcome"], "Over 1.5")
        self.assertEqual(dropped[0]["market_id"], "18")

    def test_e3_exception_is_faithful_drop(self):
        self._stub_e3_exception()
        self._two_leg_slip()
        booking = self._book()
        self._assert_faithful_drop(
            booking["slips"]["Test slip"], "E3 POST ambiguous")

    def test_e3_none_code_is_faithful_drop(self):
        self._stub_e3_none()
        self._two_leg_slip()
        booking = self._book()
        self._assert_faithful_drop(
            booking["slips"]["Test slip"], "12345")


class ListingFetchFallbackTest(unittest.TestCase):
    """16 Dec 2026 suite failure: the regen e2e dry-run aborted at
    the book step when the live listing fetch returned an
    unparseable body. A dry run posts nothing, so it proceeds on an
    empty listing (legs bind by slip eventId, unlisted). Live
    booking keeps the hard failure: never book unverified."""

    def test_dry_run_listing_failure_proceeds_empty(self):
        def boom():
            raise RuntimeError("listing fetch failed page 1")
        listing, error = BSA.fetch_listing_or_error(boom, dry_run=True)
        self.assertEqual(listing, {})
        self.assertIn("listing fetch failed", error)

    def test_live_listing_failure_is_fatal(self):
        def boom():
            raise RuntimeError("listing fetch failed page 1")
        listing, error = BSA.fetch_listing_or_error(boom, dry_run=False)
        self.assertIsNone(listing)
        self.assertIn("listing fetch failed", error)

    def test_listing_success_passes_through(self):
        listing, error = BSA.fetch_listing_or_error(
            lambda: {"sr:match:1": {}}, dry_run=False)
        self.assertEqual(listing, {"sr:match:1": {}})
        self.assertIsNone(error)


if __name__ == "__main__":
    unittest.main()
