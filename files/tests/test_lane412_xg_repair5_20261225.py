"""Lane 412: lane 396 re-review Medium and Low binding repairs.

A bound equal or derived entry must name the exact event it is
applied to. Identifier 0 and false are real identifiers, blank
or missing event identifiers refuse, and the event_id spelling
binds through the same shared reader as eventId.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_gapfill as gapfill

URL = "https://www.soccerway.com/teams/algeria/usm-alger/1234/"
EVENT = {"eventId": "sr:match:1", "home": "USM Alger",
         "away": "MC Alger", "league": "Ligue 1",
         "season": "2025/26",
         "kickoff_wat": "2026-12-26T18:00:00+01:00"}


def equal_entry(identifier="sr:match:1", key="eventId"):
    value = {"team": "USM Alger", "competition": "Ligue 1",
             "season": "2025/26", "matches_sample": 12,
             "for_per_match": 4.5, "against_per_match": 4.5,
             "basis": "measured", "as_of": "2026-12-24",
             "source_urls": [URL]}
    record = gapfill.equal_copy_requery_record(
        identifier, "shots_on_target_for_against", "home",
        value, "a" * 64, "b" * 64)
    return {key: identifier,
            "field": "shots_on_target_for_against",
            "side": "home", "status": "accepted",
            "value": value,
            "audit": {
                "answer_hash": "b" * 64,
                "equal_copy_requery_confirmed": True,
                "equal_copy_first_answer_hash": "a" * 64,
                "equal_copy_requery": record}}


def derived_entry(identifier="sr:match:1", key="eventId"):
    value = {"for": 5.5, "against": 5.5, "matches": 9}
    truth = {"confirmed": 9, "conflict": 0}
    rows_hash = "a" * 64
    value_hash = gapfill._canonical_hash({
        "eventId": str(identifier),
        "field": "corners_for_against", "side": "home",
        "team": "USM Alger", "value": value, "truth": truth,
        "rows_hash": rows_hash})
    return {key: identifier,
            "field": "corners_for_against", "side": "home",
            "status": "accepted", "team": "USM Alger",
            "value": value, "truth": truth,
            "derived": {"kind": "profile_truth_gate",
                        "rows_hash": rows_hash,
                        "confirmed": 9, "conflict": 0,
                        "value_hash": value_hash}}


def event_with(identifier="sr:match:1", key="eventId"):
    event = dict(EVENT)
    event.pop("eventId", None)
    if key is not None:
        event[key] = identifier
    return event


class BoundEntryEventIdentityTest(unittest.TestCase):
    def assert_quarantined(self, event, entry):
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertEqual(trace[0]["status"], "quarantined", trace)
        self.assertIn("equal_for_against_binding_missing",
                      trace[0].get("quarantine_reasons") or [])
        self.assertFalse(trace[0]["consumed"], trace)

    def assert_consumed(self, event, entry):
        trace = gapfill.apply_gapfill(event, [entry])
        self.assertTrue(trace[0]["consumed"], trace)

    def test_bound_entries_refuse_zero_blank_and_missing_event(self):
        for make in (equal_entry, derived_entry):
            for event in (event_with(0), event_with(""),
                          event_with("   "), event_with(key=None)):
                with self.subTest(make=make.__name__, event=event):
                    self.assert_quarantined(event, make())

    def test_bound_entries_consume_on_exact_zero_and_false(self):
        for make in (equal_entry, derived_entry):
            for identifier in (0, False):
                with self.subTest(make=make.__name__,
                                  identifier=identifier):
                    self.assert_consumed(
                        event_with(identifier), make(identifier))

    def test_event_id_spelling_binds_like_event_id(self):
        for make in (equal_entry, derived_entry):
            with self.subTest(make=make.__name__):
                self.assert_consumed(
                    event_with(key="event_id"),
                    make(key="event_id"))
                self.assert_consumed(
                    event_with(0, key="event_id"),
                    make(0, key="event_id"))

    def test_conflicting_dual_and_whitespace_identifiers_refuse(self):
        for make in (equal_entry, derived_entry):
            entry = make()
            entry["event_id"] = "sr:match:999"
            with self.subTest(make=make.__name__, shape="entry dual"):
                self.assert_quarantined(event_with(), entry)

            event = event_with()
            event["event_id"] = "sr:match:999"
            with self.subTest(make=make.__name__, shape="event dual"):
                self.assert_quarantined(event, make())

            with self.subTest(make=make.__name__,
                              shape="entry whitespace"):
                self.assert_quarantined(
                    event_with(), make(" sr:match:1 "))

            with self.subTest(make=make.__name__,
                              shape="event whitespace"):
                self.assert_quarantined(
                    event_with(" sr:match:1 "), make())

            for bad in (float("nan"), float("inf")):
                with self.subTest(make=make.__name__,
                                  shape="non-finite", bad=bad):
                    self.assert_quarantined(
                        event_with(bad), make(bad))


if __name__ == "__main__":
    unittest.main()
