#!/usr/bin/env python3
"""codeIssuedAt origin: the per-slip booked_at_utc mint stamp must
survive journal -> log -> codes.json, verbatim.

Merge and never-rebook paths keep the original stamp. A legacy
entry without the stamp stays without it. Document level times
never stand in for a slip stamp.

Run: python3 -m unittest tests.test_code_issued_at_origin -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES)


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(FILES, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BSA = load("book_slips_api")
BMS = load("book_main_slips")
STAMP = "2026-12-19T04:00:00+00:00"
OLD_STAMP = "2026-12-18T22:00:00+00:00"


def log_entry(**kw):
    entry = {"code": "TESTCODE", "loadUrl": None, "booked": 2,
             "requested": 2, "totalOdds": 2.4,
             "booked_legs": [{"bound_odds": 1.5},
                             {"bound_odds": 1.6}],
             "unmatched": [], "error": None}
    entry.update(kw)
    return entry


class CodesSlipEntryStamp(unittest.TestCase):
    def test_carries_booked_at_utc(self):
        out = BSA.codes_slip_entry(
            log_entry(booked_at_utc=STAMP), "steady_2", "Steady 2")
        self.assertEqual(out["booked_at_utc"], STAMP)

    def test_legacy_absent_stays_absent(self):
        out = BSA.codes_slip_entry(
            log_entry(), "steady_2", "Steady 2")
        self.assertNotIn("booked_at_utc", out)

    def test_hostile_stamp_stays_absent(self):
        for stamp in ("2026-02-31T04:00:00Z", "2026-12-19T04:00:00",
                      "2026-12-19T04:00:00+13:60",
                      "2026-12-19T04:00:00-11:60",
                      {"x": 1}, "x" * 200):
            out = BSA.codes_slip_entry(
                log_entry(booked_at_utc=stamp), "steady_2", "Steady 2")
            self.assertNotIn("booked_at_utc", out)


class StampForCode(unittest.TestCase):
    def test_stamp_bound_to_exact_code(self):
        for mod in (BSA, BMS):
            self.assertEqual(mod.stamp_for_code(
                {"code": "ABC123", "booked_at_utc": STAMP}, "ABC123"), STAMP)
            self.assertIsNone(mod.stamp_for_code(
                {"code": "XYZ789", "booked_at_utc": STAMP}, "ABC123"))
            self.assertIsNone(mod.stamp_for_code(
                {"booked_at_utc": STAMP}, "ABC123"))
            for stamp in ("2026-12-19T04:00:00+13:60",
                          "2026-12-19T04:00:00-11:60",
                          "2026-12-19T04:00:00+00:60"):
                self.assertIsNone(mod.stamp_for_code(
                    {"code": "ABC123", "booked_at_utc": stamp},
                    "ABC123"))
            for stamp in ("2026-12-19T04:00:00+13:59",
                          "2026-12-19T04:00:00+14:00",
                          "2026-12-19T04:00:00-12:00"):
                self.assertEqual(mod.stamp_for_code(
                    {"code": "ABC123", "booked_at_utc": stamp},
                    "ABC123"), stamp)


class MergeCodesDocStamp(unittest.TestCase):
    def _merge(self, log, existing_slips):
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "codes.json"), "w") as f:
            json.dump({"date": "2026-12-19",
                       "generated_at_utc": STAMP,
                       "codes": {}, "slips": existing_slips}, f)
        doc, _path, _had = BMS.merge_codes_doc(
            log, list(log["slips"]),
            {"steady_2": "Steady 2", "overnight": "Overnight"},
            {}, None, [], "2026-12-19", tmp, tmp, {"overnight"})
        return {s["category"]: s for s in doc["slips"]}

    def test_new_entry_carries_stamp(self):
        slips = self._merge(
            {"slips": {"steady_2": log_entry(booked_at_utc=STAMP)}},
            [])
        self.assertEqual(slips["steady_2"]["booked_at_utc"], STAMP)

    def test_legacy_entry_stays_absent(self):
        slips = self._merge({"slips": {"steady_2": log_entry()}}, [])
        self.assertNotIn("booked_at_utc", slips["steady_2"])

    def test_merge_writer_emits_leg_detail(self):
        entry = log_entry(booked_at_utc=STAMP, booked_legs=[{
            "eventId": "sr:match:1", "match": "H v A", "home": "H",
            "away": "A", "bound_market": "Over/Under",
            "bound_specifier": "total=1.5", "bound_outcome": "Over 1.5",
            "bound_odds": 1.4, "analysed_odds": 1.35, "c_hat": 80.0}])
        slips = self._merge({"slips": {"steady_2": entry}}, [])
        self.assertEqual(slips["steady_2"]["leg_count"], 1)
        self.assertEqual(slips["steady_2"]["legs"][0]["confidencePct"], 80.0)
        self.assertEqual(slips["steady_2"]["leg_detail"],
                         slips["steady_2"]["legs"])

    def test_never_rebook_keeps_original_stamp(self):
        existing = [{"category": "overnight",
                     "display_name": "Overnight", "code": "OLDCODE",
                     "status": "booked", "legs": 3,
                     "combined_odds": 3.1,
                     "booked_at_utc": OLD_STAMP}]
        log = {"slips": {"overnight": log_entry(
            code="OLDCODE", booked_at_utc=STAMP)}}
        slips = self._merge(log, existing)
        self.assertEqual(slips["overnight"]["booked_at_utc"],
                         OLD_STAMP)


if __name__ == "__main__":
    unittest.main()
