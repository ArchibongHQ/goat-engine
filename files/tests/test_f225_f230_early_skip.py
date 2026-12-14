#!/usr/bin/env python3
"""Tests for the F-225/F-230 early-pass verifier skip (Commit 3).

The main-run Goal Verifier must not re-audit legs already booked in the
early pass. The skip basis is the early booking JOURNAL
(early_booking_journal.json: slips with status "booked" and their
booked_legs), NOT the early_pass_done flag and NOT the slip name:

- On 7 Dec the early pass produced 11 SELECTIONs, but only 3 legs were
  actually booked (journal slip "Overnight", code HSNQC4). Skipping on
  early_pass_done would have let 8 never-booked legs escape audit.
- The main run re-audited all 11 early legs anyway: all MISMATCH, 10
  KEEP_LABELLED — the two booked legs that drew a label were already
  playing, so the label could only confuse the board.
- A kicked-off-but-unbooked leg is still audited (D7 marks it
  unbookable; it was never booked, so the audit is not moot).

The skipped leg's record mirrors the no-bet branch shape, so coverage
stays legs_reviewed == legs_total and it is never counted as unjudged.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)
sys.path.insert(0, os.path.join(STAGE, "tests"))

from engine import goal_verifier as gv  # noqa: E402
from test_goal_verifier_ne5 import (  # noqa: E402
    make_event,
    make_verdict,
    totals_record,
)

DATE = "2026-12-02"
PARAMS = os.path.join(STAGE, "verifier_params.json")

E1, E2, E3 = "sr:match:9001", "sr:match:9002", "sr:match:9003"


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


class LoadEarlyBookedLegsCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="f225-skip-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _journal(self, obj):
        path = os.path.join(self.dir, "early_booking_journal.json")
        _write(path, obj)
        return path

    def test_booked_slip_yields_ids_and_slip_code(self):
        path = self._journal({
            "date": DATE,
            "slips": {"Overnight": {"code": "HSNQC4", "status": "booked",
                                     "booked_legs": [{"eventId": E1},
                                                     {"eventId": E2}]}}})
        booked, by_event = gv.load_early_booked_legs(path)
        self.assertEqual(booked, {E1, E2})
        self.assertEqual(by_event[E1], ("Overnight", "HSNQC4"))

    def test_non_booked_slip_is_ignored(self):
        path = self._journal({
            "date": DATE,
            "slips": {"Overnight": {"code": "PENDING", "status": "pending",
                                     "booked_legs": [{"eventId": E1}]},
                      "Top 10": {"code": None, "status": "booked",
                                 "booked_legs": [{"eventId": E3}]}}})
        booked, _by = gv.load_early_booked_legs(path)
        self.assertEqual(booked, {E3})

    def test_missing_file_fails_open(self):
        booked, by_event = gv.load_early_booked_legs(
            os.path.join(self.dir, "does-not-exist.json"))
        self.assertEqual(booked, set())
        self.assertEqual(by_event, {})

    def test_malformed_json_fails_open(self):
        path = os.path.join(self.dir, "early_booking_journal.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        booked, by_event = gv.load_early_booked_legs(path)
        self.assertEqual(booked, set())
        self.assertEqual(by_event, {})

    def test_older_journal_shape_legs_key_with_count(self):
        # The 2 Dec writer stores a COUNT under "booked_legs" and the
        # legs under "legs" — both shapes must be accepted.
        path = self._journal({
            "date": DATE,
            "slips": {"all_early": {"code": "KWTDBC", "status": "booked",
                                     "booked_legs": 2,
                                     "legs": [{"eventId": E1},
                                              {"eventId": E2}]}}})
        booked, by_event = gv.load_early_booked_legs(path)
        self.assertEqual(booked, {E1, E2})
        self.assertEqual(by_event[E2], ("all_early", "KWTDBC"))

    def test_wrong_shape_fails_open(self):
        for doc in ({"date": DATE}, {"slips": [E1]}, {"slips": {"Overnight": "booked"}},
                    {"slips": {"Overnight": {"code": "X", "status": "booked",
                                              "booked_legs": 3}}}):
            path = self._journal(doc)
            booked, by_event = gv.load_early_booked_legs(path)
            self.assertEqual(booked, set())
            self.assertEqual(by_event, {})

    def test_leg_without_event_id_ignored(self):
        path = self._journal({
            "date": DATE,
            "slips": {"Overnight": {"code": "X", "status": "booked",
                                     "booked_legs": [{"market": "Over/Under"},
                                                     {"eventId": E1}]}}})
        booked, _by = gv.load_early_booked_legs(path)
        self.assertEqual(booked, {E1})


class EarlySkipEndToEndCase(unittest.TestCase):
    """Full run: 2 early SELECTIONs (1 journaled as booked) + 1 main
    SELECTION. The journaled leg is SKIPPED; the unbooked early leg
    and the main leg are still audited; coverage stays 3/3; exit 0."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="f225-skip-e2e-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_journaled_leg_skipped_unbooked_legs_audited(self):
        d = self.dir
        _write(os.path.join(d, "verdicts.json"),
               {"date": DATE, "run": "test",
                "generated_at_utc": "2026-12-02T03:15:00+00:00",
                "verdicts": [make_verdict(E1, early_pass_done=True),
                             make_verdict(E2, early_pass_done=True),
                             make_verdict(E3)]})
        _write(os.path.join(d, "slips.json"),
               {"date": DATE, "generated_at": DATE,
                "note": "Leg lists for booking.",
                "slips": [
                    {"name": "Overnight",
                     "legs": [{"eventId": E1, "market": "Over/Under",
                               "specifier": "2.5", "outcome": "Over", "odds": 2.0},
                              {"eventId": E2, "market": "Over/Under",
                               "specifier": "2.5", "outcome": "Over", "odds": 2.0}]},
                    {"name": "Top 10 singles",
                     "legs": [{"eventId": E3, "market": "Over/Under",
                               "specifier": "2.5", "outcome": "Over", "odds": 2.0}]},
                ]})
        _write(os.path.join(d, "events.json"),
               {"events": [make_event(E1), make_event(E2), make_event(E3)]})
        _write(os.path.join(d, "enrichment_v2.json"),
               {E1: totals_record(), E2: totals_record(), E3: totals_record()})
        _write(os.path.join(d, "early_booking_journal.json"),
               {"date": DATE,
                "slips": {"Overnight": {"code": "TEST01", "status": "booked",
                                         "booked_legs": [{"eventId": E1,
                                                          "market": "Over/Under"}]}}})

        rc = gv.main(["--run-dir", d, "--date", DATE,
                      "--verifier-params", PARAMS,
                      "--verdicts", os.path.join(d, "verdicts.json"),
                      "--slips", os.path.join(d, "slips.json"),
                      "--events", os.path.join(d, "events.json"),
                      "--enrichment", os.path.join(d, "enrichment_v2.json"),
                      "--out-dir", d,
                      "--fixed-timestamp", "2026-12-02T03:15:00+00:00"])
        self.assertEqual(rc, 0)

        with open(os.path.join(d, "verifier_result_%s.json" % DATE),
                  encoding="utf-8") as fh:
            res = json.load(fh)
        self.assertEqual(res["coverage"]["legs_reviewed"], 3)
        self.assertEqual(res["coverage"]["legs_total"], 3)
        self.assertEqual(res["coverage"]["unreviewed"], [])
        self.assertEqual(res["summary"]["skipped"], 1)
        self.assertEqual(res["summary"]["unjudged_legs"], 0)

        by_id = {r["eventId"]: r for r in res["legs"]}
        booked = by_id[E1]
        self.assertEqual(booked["verdict"], "SKIPPED")
        block = booked["goal_verifier"]
        self.assertEqual(block["action"], "KEEP")
        self.assertIsNone(block["swap"])
        self.assertTrue(block["skipped"])
        self.assertEqual(block["skip_basis"], "early_booking_journal")
        self.assertIn("TEST01", block["reason"])
        # The unbooked early leg and the main leg were still audited —
        # the skip is per-leg from the journal, never per slip or flag.
        self.assertNotEqual(by_id[E2]["verdict"], "SKIPPED")
        self.assertNotEqual(by_id[E3]["verdict"], "SKIPPED")

        # The skipped leg ships exactly as booked: no swap, no label.
        with open(os.path.join(d, "swapped_verdicts_%s.json" % DATE),
                  encoding="utf-8") as fh:
            swapped = json.load(fh)
        shipped = {v["eventId"]: v for v in swapped}[E1]
        self.assertEqual(shipped["market"], "Over/Under")
        self.assertNotIn("verifier_swap_id", shipped)
        self.assertNotIn("verifier_label", shipped)


if __name__ == "__main__":
    unittest.main()
