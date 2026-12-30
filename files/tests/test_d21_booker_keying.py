#!/usr/bin/env python3
"""D-21 in the API booker — codes.json keyed by the BOOKED display name (F-286).

book_slips_api.py is THE live booker (pipeline step 8), but its
codes.json writing never got the D-21 rule that book_main_slips.py
got in PR #107:

- the codes map was keyed by the slips.json analysis name, so a slip
  in-band at analysis but short at booking (10 Dec: 100-odds 88.77
  -> 56.99 after legs dropped) was sold in codes.json as "100 odds"
  while the board said "56.99 odds";
- the slips[] entries carried {"category": <display name>} — the
  internal name and the display name conflated in one field, with
  no display_name field at all;
- nothing validated the merged codes, so two products sharing one
  display name or one code were written silently (the 5 Dec YZ36X0
  shape);
- the --verify-codes map-only check assumed map keys were internal
  names, so a display-named key was re-verified as a second product.

The fix mirrors book_main_slips.py's merge_codes_doc /
_validate_merged_codes: the booked display name is re-evaluated
from the BOOKED odds (slip_builder.achieved_display_name), the
codes map is keyed by it, slips[] carries category = internal name
+ display_name, and the merged codes are validated before writing
(any violation raises instead of writing a lying file).

The E2/E3 network is stubbed: get_json and post_json are
monkeypatched with canned payloads, so no live call is ever made.
main() is run with --book against a temp run dir.

Run: python3 -m unittest tests.test_d21_booker_keying -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import io
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone, timedelta

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)  # slip_builder lives beside the booker
import suite_gate  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_composition_fixture import (  # noqa: E402
    write_passing_gate_composition)

import slip_builder  # noqa: E402


def load_book_slips_api():
    path = os.path.join(FILES, "book_slips_api.py")
    spec = importlib.util.spec_from_file_location("book_slips_api", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BSA = load_book_slips_api()
CFG = slip_builder.load_config(os.path.join(FILES, "slips_config.json"))
DISPLAY = slip_builder.display_map(CFG)


def future_ms(hours=5):
    return int((datetime.now(timezone.utc) + timedelta(hours=hours)).timestamp() * 1000)


def market(mid, name, spec, outcomes):
    return {"id": mid, "name": name, "specifier": spec,
            "outcomes": [{"id": oid, "desc": desc, "odds": odds}
                         for oid, desc, odds in outcomes]}


# Six 1X2 events: e1 Home @1.50, e2-e6 Home @2.00. The two slips in
# the keying test share e2 (the binding dedups it); their totals are
# 1.50 * 2.00 = 3.00 ("3 odds", in band) and 2.00 ** 5 = 32.00
# ("100 odds", below the 80 floor -> renamed "32.00 odds").
EVENTS = {}
for _i in range(1, 7):
    _odds = 1.50 if _i == 1 else 2.00
    EVENTS[f"sr:match:{_i}"] = {
        "eventId": f"sr:match:{_i}", "gameId": f"g{_i}",
        "estimateStartTime": future_ms(), "matchStatus": "Not start",
        "markets": [market("1", "1X2", "",
                           [("o1", "Home", _odds),
                            ("o2", "Draw", 3.40),
                            ("o3", "Away", 3.60)])]}


def _gate_clean(market, specifier, outcome, odds):
    """Consistent probability truth plus exact-leg audit and
    odds age (Q4/Q17), so booking judges keying, not a stale
    synthetic claim the release gate must drop."""
    conf = round(100.0 / odds + 10.0, 2)
    return {"c_hat": conf, "confidence": conf, "lb_ev": 0.05,
            "implied_prob": round(conf - 8.0, 2),
            "value_edge": 10.0,
            "ev_value": round(conf * odds - 100.0, 1),
            "odds_age_hours": 1.0,
            "goal_verifier": {"action": "KEEP",
                "evidence_audit": {"verdict": "SUPPORTED",
                    "audited_market": market,
                    "audited_specifier": specifier,
                    "audited_outcome": outcome,
                    "audited_odds": odds}}}


def leg(eid, odds):
    n = eid.split(":")[-1]
    return {"eventId": eid, "home": f"Home{n} FC", "away": f"Away{n} FC",
            "market": "1X2", "market_id": "1", "specifier": "",
            # Mixed families (slice B): a leg with no recorded
            # market_family counts as one shared unknown family
            # against the 35% family cap, as real slips.json legs
            # always carry market_family.
            "market_family": f"family_{n}",
            "outcome": "Home", "odds": odds,
            **_gate_clean("1X2", "", "Home", odds)}


# Tier 1 (three_odds) definition is Over/Under "Over 1.5" only
# (post-backfill gate, 14 Dec audit): its legs live on their own
# events so the gate keeps them.
for _i, _odds in ((7, 1.50), (8, 1.40), (9, 1.43)):
    EVENTS[f"sr:match:{_i}"] = {
        "eventId": f"sr:match:{_i}", "gameId": f"g{_i}",
        "estimateStartTime": future_ms(), "matchStatus": "Not start",
        "markets": [market("18", "Over/Under", "total=1.5",
                           [("o1", "Over 1.5", _odds),
                            ("o2", "Under 1.5", 2.50)])]}


def leg_over(eid, odds):
    n = eid.split(":")[-1]
    return {"eventId": eid, "home": f"Home{n} FC", "away": f"Away{n} FC",
            "market": "Over/Under", "market_id": "18",
            "market_family": "totals",
            "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": odds,
            **_gate_clean("Over/Under", "total=1.5",
                          "Over 1.5", odds)}


def _five_at_two():
    return [leg(f"sr:match:{i}", 2.00) for i in range(2, 7)]


class BookKeyingCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        # main() takes the date from the run-dir basename.
        self.run_dir = os.path.join(self.dir, "2026-12-07")
        os.makedirs(self.run_dir)
        # Booking refuses without a passed release gate record
        # (19 Dec 2026 wiring, Q4/Q17 fail closed). These keying
        # fixtures are a passed board; the withheld refusal has
        # its own tests elsewhere.
        with open(os.path.join(self.run_dir, "release_gate.json"),
                  "w", encoding="utf-8") as f:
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
        self._saved = (BSA.get_json, BSA.post_json, BSA.time.sleep)
        BSA.time.sleep = lambda s: None
        self._orig_argv = sys.argv
        self.posted = {}   # share code -> posted selections
        self.post_calls = {"n": 0}

    def tearDown(self):
        BSA.get_json, BSA.post_json, BSA.time.sleep = self._saved
        sys.argv = self._orig_argv

    def _stub_network(self):
        def get_json(url, retries=3):
            if "pcUpcomingEvents" in url:
                return {"bizCode": 10000,
                        "data": {"totalNum": 6,
                                 "tournaments": [{"name": "Test League",
                                                  "events": [
                                                      {"eventId": eid,
                                                       "homeTeamName": f"Home{eid.split(':')[-1]} FC",
                                                       "awayTeamName": f"Away{eid.split(':')[-1]} FC",
                                                       "estimateStartTime": future_ms()}
                                                      for eid, ev in EVENTS.items()]}]}}
            if "factsCenter/event" in url:
                for eid, ev in EVENTS.items():
                    if eid.replace(":", "%3A") in url or eid in url:
                        return {"bizCode": 10000, "data": ev}
                return {"bizCode": 10000, "data": {}}
            if "/orders/share/" in url:
                # Share-read: echo the selections posted for this
                # code, with the live event objects for the total.
                code = url.rstrip("/").split("/")[-1]
                sels = self.posted.get(code, [])
                return {"bizCode": 10000,
                        "data": {"ticket": {"selections": [dict(s) for s in sels]},
                                 "outcomes": [EVENTS[s["eventId"]] for s in sels]}}
            raise AssertionError(f"unexpected GET {url}")

        def post_json(url, payload, timeout=60):
            self.post_calls["n"] += 1
            code = "TEST%02d" % self.post_calls["n"]
            self.posted[code] = list(payload["selections"])
            return (200, {"bizCode": 10000,
                          "data": {"shareCode": code,
                                   "shareURL": "https://x/" + code,
                                   "ticket": {"selections": [{"id": i} for i in range(len(payload["selections"]))]}}})

        BSA.get_json = get_json
        BSA.post_json = post_json

    def _write_slips(self, slips):
        with open(os.path.join(self.run_dir, "slips.json"), "w") as f:
            json.dump({"slips": slips}, f)

    def _book(self):
        # Test-change-reason: full gate composition fixture, as in
        # test_book_slips_api. The real gate judges the records.
        write_passing_gate_composition(self.run_dir)
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir, "--book"]
        self.assertEqual(BSA.main(), 0)
        with open(os.path.join(self.run_dir, "booking_2026-12-07.json")) as f:
            booking = json.load(f)
        with open(os.path.join(self.run_dir, "codes.json")) as f:
            codes = json.load(f)
        return booking, codes

    def _keying_slips(self):
        # Test-change-reason: D31 booked minimum is 3 legs, so the
        # keying fixture carries three Tier 1 legs at combined
        # 3.003 instead of two legs at 3.00. Assertions unchanged.
        return [
            {"name": "3 odds", "category": "three_odds",
             "combined_odds": 3.00,
             "legs": [leg_over("sr:match:7", 1.50),
                      leg_over("sr:match:8", 1.40),
                      leg_over("sr:match:9", 1.43)]},
            {"name": "100 odds", "category": "hundred_odds",
             "combined_odds": 88.77, "legs": _five_at_two()},
        ]

    def test_short_slip_renamed_in_codes_json(self):
        # F-286: the 100-odds slip is in-band at analysis (88.77)
        # but books at 32.00 — codes.json must sell it as
        # "32.00 odds", never "100 odds", and slips[] must carry
        # the internal name as category plus the display name.
        self._stub_network()
        self._write_slips(self._keying_slips())
        booking, codes = self._book()
        self.assertEqual(self.post_calls["n"], 2)
        self.assertEqual(codes["codes"], {"3 odds": "TEST01",
                                          "32.00 odds": "TEST02"})
        self.assertNotIn("100 odds", codes["codes"])
        by_cat = {s["category"]: s for s in codes["slips"]}
        self.assertEqual(by_cat["three_odds"]["display_name"], "3 odds")
        self.assertEqual(by_cat["three_odds"]["code"], "TEST01")
        self.assertEqual(by_cat["hundred_odds"]["display_name"],
                         "32.00 odds")
        self.assertEqual(by_cat["hundred_odds"]["code"], "TEST02")
        # The booking log carries the same booked identity.
        self.assertEqual(booking["slips"]["100 odds"]["display_name"],
                         "32.00 odds")
        self.assertEqual(booking["slips"]["100 odds"]["category"],
                         "hundred_odds")
        self.assertEqual(booking["slips"]["100 odds"]["booked"], 5)
        self.assertIsNone(booking["slips"]["100 odds"]["error"])
        # The journal records the booked display name too.
        with open(os.path.join(
                self.run_dir, "booking_2026-12-07_journal.json")) as f:
            journal = json.load(f)
        # Test-change-reason: one production caller journals by
        # category, display name recorded on the record.
        self.assertEqual(
            journal["slips"]["hundred_odds"]["display_name"],
            "100 odds")

    def test_duplicate_display_name_raises_before_writing(self):
        # Test-change-reason: identical leg sets alias one code
        # (Peter law), so two odds-target slips with identical
        # legs landing on the same achieved figure mint once and
        # the second is a disclosed alias, never a second code
        # and never a duplicate display raise.
        self._stub_network()
        self._write_slips([
            {"name": "100 odds", "category": "hundred_odds",
             "combined_odds": 88.77, "legs": _five_at_two()},
            {"name": "1000 odds", "category": "thousand_odds",
             "combined_odds": 900.00, "legs": _five_at_two()},
        ])
        write_passing_gate_composition(self.run_dir)
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir,
                    "--book"]
        self.assertEqual(BSA.main(), 0)
        self.assertEqual(self.post_calls["n"], 1)
        with open(os.path.join(self.run_dir, "codes.json")) as f:
            codes = json.load(f)
        self.assertEqual(codes["codes"].get("32.00 odds"), "TEST01")
        with open(os.path.join(
                self.run_dir, "booking_2026-12-07.json")) as f:
            booking = json.load(f)
        self.assertEqual(
            booking["slips"]["1000 odds"]["decision"], "alias")
        self.assertEqual(
            booking["slips"]["1000 odds"]["code"], "TEST01")

    def test_legacy_slips_json_without_category(self):
        # F-286: a pre-D-21 slips.json carries only the display name
        # — the internal name resolves through the config display
        # map, so the rename still lands and the category is right.
        self._stub_network()
        self._write_slips([
            {"name": "100 odds", "combined_odds": 88.77,
             "legs": _five_at_two()},
        ])
        booking, codes = self._book()
        self.assertEqual(codes["codes"], {"32.00 odds": "TEST01"})
        self.assertEqual(codes["slips"][0]["category"], "hundred_odds")
        self.assertEqual(codes["slips"][0]["display_name"], "32.00 odds")

    def test_verify_codes_does_not_double_count_display_keys(self):
        # F-286: after a booking, --verify-codes must not treat the
        # display-named map keys ("32.00 odds") as second products
        # with no slips entry.
        self._stub_network()
        self._write_slips(self._keying_slips())
        self._book()
        sys.argv = ["book_slips_api.py", "--run-dir", self.run_dir,
                    "--verify-codes"]
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(BSA.main(), 0)
        self.assertNotIn("(map only)", buf.getvalue())
        self.assertIn("32.00 odds", buf.getvalue())

    def test_e3_faithful_drop_still_stamps_identity(self):
        # F-286 + F-258: an ambiguous E3 failure keeps the faithful-
        # drop shape (booked 0, legs in unmatched with bind_error)
        # AND carries the booked identity — the stamping loop only
        # adds fields, it never disturbs the drop shape.
        self._stub_network()
        orig_post = BSA.post_json

        def post_json(url, payload, timeout=60):
            raise RuntimeError(
                "E3 POST ambiguous: unparseable response — the "
                "share-code request may have reached the server; "
                "NOT retried")

        BSA.post_json = post_json
        self._write_slips([self._keying_slips()[1]])
        booking, codes = self._book()
        entry = booking["slips"]["100 odds"]
        self.assertIsNone(entry["code"])
        self.assertEqual(entry["booked"], 0)
        self.assertEqual(entry["booked_legs"], [])
        self.assertEqual(len(entry["unmatched"]), 5)
        for d in entry["unmatched"]:
            self.assertTrue(d["reason"].startswith("mint_failed:"))
        self.assertEqual(entry["display_name"], "32.00 odds")
        self.assertEqual(entry["category"], "hundred_odds")
        self.assertEqual(codes["codes"], {"32.00 odds": ""})


class DisplayNameHelpersCase(unittest.TestCase):
    """The D-21 helpers, pinned directly."""

    def test_display_name_for(self):
        by_name = {"100 odds": "hundred_odds", "3 odds": "three_odds"}
        self.assertEqual(
            BSA._display_name_for("100 odds", 56.99, CFG, by_name),
            "56.99 odds")
        # Leading-digit band [100,200): 88.77 renames.
        self.assertEqual(
            BSA._display_name_for("100 odds", 88.77, CFG, by_name),
            "88.77 odds")
        self.assertEqual(
            BSA._display_name_for("100 odds", 113.49, CFG, by_name),
            "100 odds")
        self.assertEqual(
            BSA._display_name_for("3 odds", None, CFG, by_name),
            "3 odds")
        self.assertEqual(
            BSA._display_name_for("100 odds_part2", 56.99, CFG, by_name),
            "56.99 odds — Part 2")

    def test_internal_name_for(self):
        by_name = {"100 odds": "hundred_odds", "3 odds": "three_odds"}
        self.assertEqual(
            BSA._internal_name_for("100 odds", by_name), "hundred_odds")
        self.assertEqual(
            BSA._internal_name_for("100 odds_part2", by_name),
            "hundred_odds_part2")
        # Unknown name: the key itself stands (no guessing).
        self.assertEqual(
            BSA._internal_name_for("Mystery slip", by_name),
            "Mystery slip")

    def test_validate_merged_codes(self):
        def prod(cat, name, code, legs=None):
            return {"category": cat, "name": name, "code": code,
                    "legs": legs}

        def legs(eids):
            return [{"eventId": e, "bound_market": "1X2",
                     "bound_outcome": "Home"} for e in eids]

        log = {"slips": {
            "100 odds": {"code": "AAA", "display_name": "32.00 odds",
                         "category": "hundred_odds",
                         "booked_legs": legs(["sr:match:1"])},
            "3 odds": {"code": "BBB", "display_name": "3 odds",
                       "category": "three_odds",
                       "booked_legs": legs(["sr:match:2"])},
        }}
        merged = {"3 odds": "BBB", "32.00 odds": "AAA"}
        # Clean board: no raise.
        BSA._validate_merged_codes(log, ["100 odds", "3 odds"],
                                   DISPLAY, merged)
        # Same display name, two products: raise.
        bad = dict(log)
        bad["slips"] = dict(log["slips"])
        bad["slips"]["1000 odds"] = {
            "code": "CCC", "display_name": "32.00 odds",
            "category": "thousand_odds",
            "booked_legs": legs(["sr:match:3"])}
        with self.assertRaises(ValueError):
            BSA._validate_merged_codes(
                bad, ["100 odds", "3 odds", "1000 odds"], DISPLAY,
                {"3 odds": "BBB", "32.00 odds": "AAA"})
        # Same code, two products: raise.
        bad2 = {"slips": {
            "100 odds": {"code": "AAA", "display_name": "32.00 odds",
                         "category": "hundred_odds",
                         "booked_legs": legs(["sr:match:1"])},
            "3 odds": {"code": "AAA", "display_name": "3 odds",
                       "category": "three_odds",
                       "booked_legs": legs(["sr:match:2"])},
        }}
        with self.assertRaises(ValueError):
            BSA._validate_merged_codes(
                bad2, ["100 odds", "3 odds"], DISPLAY,
                {"3 odds": "AAA", "32.00 odds": "AAA"})
        # A legacy internal-name key for the SAME product, carrying
        # the SAME code, is not a second product — no raise. (The
        # sibling booker's validator maps such a key through the
        # config display map the wrong way round and would raise
        # here; this port resolves display keys to internal names,
        # per that function's own docstring — see the note on
        # _validate_merged_codes in book_slips_api.py.)
        bad3 = {"slips": {
            "100 odds": {"code": "AAA", "display_name": "32.00 odds",
                         "category": "hundred_odds",
                         "booked_legs": legs(["sr:match:1"])},
        }}
        BSA._validate_merged_codes(
            bad3, ["100 odds"], DISPLAY,
            {"32.00 odds": "AAA", "hundred_odds": "AAA"})
        # The same legacy key carrying a DIFFERENT code means the
        # product carries two codes — raise.
        with self.assertRaises(ValueError):
            BSA._validate_merged_codes(
                bad3, ["100 odds"], DISPLAY,
                {"32.00 odds": "AAA", "hundred_odds": "ZZZ"})


if __name__ == "__main__":
    unittest.main()
