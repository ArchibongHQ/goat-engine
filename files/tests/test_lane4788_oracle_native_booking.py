"""Lane 4788: Oracle native booking journal and reload resolver.

Slice B of the 51 order. Twenty three native entries are booking
eligible in shape, NONSENIOR prints only under A5, and the price
benchmark never books. A code is claimed only when the journal leg
set hash matches the current legs exactly and reload legs match the
same identity set. Nothing here mints a code or calls a bookmaker.
"""
import os
import sys
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), ".."))

import booking_journal  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import oracle_native_slips as native  # noqa: E402


def leg(event="E1", market="Shots on Target", specifier="total=4.5",
        outcome="Over", odds=1.9):
    return {
        "eventId": event,
        "fixture": "Home v Away",
        "key": "%s|%s|%s" % (market, specifier, outcome),
        "odds": odds,
        "book_as": {"market_name": market, "specifier": specifier,
                    "selection_desc": outcome},
    }


def entry(kind, legs, reason=None):
    return {"category": kind, "name": native.DISPLAY.get(kind, kind),
            "legs": legs, "empty_reason": reason,
            "booked_surface": False, "booking_eligible": False}


class VocabularyTests(unittest.TestCase):
    def test_twenty_three_eligible_a5_and_benchmark_print_only(self):
        self.assertEqual(len(native.DISPLAY), 25)
        self.assertEqual(len(native_booking.BOOKING_ELIGIBLE), 23)
        self.assertNotIn("NONSENIOR", native_booking.BOOKING_ELIGIBLE)
        self.assertNotIn("TOP39_PRICE_ONLY",
                         native_booking.BOOKING_ELIGIBLE)
        self.assertIn("STATS_SHOTS", native_booking.BOOKING_ELIGIBLE)


class ResolverTests(unittest.TestCase):
    def test_specials_entry_ready_to_book_exact_identity(self):
        rows = native_booking.resolve_native_booking(
            [entry("STATS_SHOTS", [leg()])], {"slips": {}})
        self.assertEqual(rows[0]["state"], "ready_to_book")
        self.assertIsNone(rows[0]["code"])
        self.assertIsNone(rows[0]["sportybet_link"])
        self.assertEqual(rows[0]["leg_identities"],
                         [["E1", "Shots on Target", "total=4.5",
                           "Over"]])

    def test_journal_plus_exact_reload_books_verified_with_link(self):
        shots = entry("STATS_SHOTS", [leg(), leg("E2", odds=2.1)])
        record = native_booking.journal_record_for(shots, "ABC123")
        journal = {"slips": {"STATS_SHOTS": record}}
        reload_legs = {"ABC123": [
            {"eventId": "E2", "market": "Shots on Target",
             "specifier": "total=4.5", "outcome": "Over",
             "odds": 2.05},
            {"eventId": "E1", "market": "Shots on Target",
             "specifier": "total=4.5", "outcome": "Over",
             "odds": 1.95}]}
        rows = native_booking.resolve_native_booking(
            [shots], journal, reload_legs=reload_legs)
        self.assertEqual(rows[0]["state"], "booked_verified")
        self.assertEqual(rows[0]["code"], "ABC123")
        self.assertEqual(
            rows[0]["sportybet_link"],
            "https://www.sportybet.com/ng/?shareCode=ABC123")
        self.assertTrue(rows[0]["reload_verified"])
        # Odds drift on reload is recorded, never a drop.
        self.assertEqual(len(rows[0]["reload_drift"]), 2)

    def test_a5_and_benchmark_never_code_or_link(self):
        for kind in ("NONSENIOR", "TOP39_PRICE_ONLY"):
            planted = entry(kind, [leg()])
            with self.assertRaises(ValueError):
                native_booking.journal_record_for(planted, "ABC123")
            journal = {"slips": {kind: {
                "status": "booked", "code": "ABC123", "booked": 1,
                "totalOdds": 1.9,
                "leg_set_hash": booking_journal.leg_set_hash(
                    [native_booking.journal_leg(leg())], kind)}}}
            rows = native_booking.resolve_native_booking(
                [planted], journal,
                reload_legs={"ABC123": [leg()]})
            self.assertEqual(rows[0]["state"], "print_only", kind)
            self.assertIsNone(rows[0]["code"], kind)
            self.assertIsNone(rows[0]["sportybet_link"], kind)

    def test_hash_mismatch_and_tombstone_and_corrupt_hold(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        other = entry("STATS_SHOTS", [leg("E9")])
        rows = native_booking.resolve_native_booking(
            [other], {"slips": {"STATS_SHOTS": record}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertIsNone(rows[0]["code"])

        journal = {"slips": {},
                   "cancelled_tombstones": [{
                       "code_hash": booking_journal.code_hash("ZZZ999"),
                       "category": "STATS_SHOTS",
                       "generation_id": None,
                       "leg_set_hash": booking_journal.leg_set_hash(
                           [native_booking.journal_leg(leg())],
                           "STATS_SHOTS"),
                       "cancelled_at_utc":
                           "2026-12-28T05:00:00+00:00",
                       "reason": "cancelled in test"}]}
        rows = native_booking.resolve_native_booking([shots], journal)
        self.assertEqual(rows[0]["state"], "held")
        self.assertIn("tombstone", rows[0]["reason"])

        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": {"status": "booked"}}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertIsNone(rows[0]["code"])

    def test_identical_sets_alias_to_one_code(self):
        best = entry("STATS_BEST", [leg()])
        top20 = entry("STATS_TOP20", [leg()])
        record = native_booking.journal_record_for(best, "ABC123")
        rows = native_booking.resolve_native_booking(
            [best, top20], {"slips": {"STATS_BEST": record}},
            reload_legs={"ABC123": [leg()]})
        self.assertEqual(rows[0]["state"], "booked_verified")
        self.assertEqual(rows[1]["state"], "alias")
        self.assertEqual(rows[1]["alias_of"], "STATS_BEST")
        self.assertEqual(rows[1]["code"], "ABC123")

    def test_reload_mismatch_unverified_named(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}},
            reload_legs={"ABC123": [leg("E7")]})
        self.assertEqual(rows[0]["state"], "booked_unverified")
        self.assertFalse(rows[0]["reload_verified"])
        self.assertIn("reload", rows[0]["reason"])

    def test_banned_missing_identity_and_unknown_kind_hold(self):
        banned = entry("STATS_GOALS", [leg(
            market="Over/Under", specifier="total=2.5",
            outcome="Under")])
        rows = native_booking.resolve_native_booking(
            [banned], {"slips": {}})
        self.assertEqual(rows[0]["state"], "held")

        missing = entry("STATS_SHOTS", [{"eventId": "E1",
                                         "odds": 1.9}])
        rows = native_booking.resolve_native_booking(
            [missing], {"slips": {}})
        self.assertEqual(rows[0]["state"], "held")

        rows = native_booking.resolve_native_booking(
            [entry("SECRET999", [leg()])], {"slips": {}})
        self.assertEqual(rows[0]["state"], "held")
        self.assertNotIn("SECRET999", rows[0]["reason"])
        self.assertIsNone(rows[0]["code"])

    def test_empty_and_forged_link_rebuilt(self):
        rows = native_booking.resolve_native_booking(
            [entry("STATS_CARDS", [], "no qualified legs")],
            {"slips": {}})
        self.assertEqual(rows[0]["state"], "empty")
        self.assertEqual(rows[0]["reason"], "no qualified legs")

        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(shots, "ABC123")
        record["loadUrl"] = "https://evil.example/?shareCode=ABC123"
        rows = native_booking.resolve_native_booking(
            [shots], {"slips": {"STATS_SHOTS": record}},
            reload_legs={"ABC123": [leg()]})
        self.assertEqual(
            rows[0]["sportybet_link"],
            "https://www.sportybet.com/ng/?shareCode=ABC123")

    def test_journal_record_validates_in_existing_schema(self):
        shots = entry("STATS_SHOTS", [leg()])
        record = native_booking.journal_record_for(
            shots, "ABC123", reload_verified=True)
        checked = booking_journal.validate_journal_entry(
            "STATS_SHOTS", dict(record))
        self.assertEqual(checked["code"], "ABC123")
        self.assertTrue(checked["verified"])
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(shots, "bad code!")
        with self.assertRaises(ValueError):
            native_booking.journal_record_for(
                entry("STATS_SHOTS", []), "ABC123")


if __name__ == "__main__":
    unittest.main()
