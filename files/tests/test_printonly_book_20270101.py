"""Peter decision 1 Jan 2027 1:41am Nigerian time: wire NONSENIOR
and TOP39_PRICE_ONLY to book with exact reload, no print-only rows.
Supersedes decision A5 print-only and the price benchmark never
books rule for these two rows. Every other gate stands: exact
identity, journal hash, exact reload, alias one code, banned
directions, empty never books.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build_report  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import booking_production_caller as production  # noqa: E402
import oracle_native_slips as native  # noqa: E402


def leg(event="E1", odds=1.9):
    return {
        "eventId": event, "fixture": "Home v Away",
        "key": "Over 1.5|total=1.5|Over", "odds": odds,
        "book_as": {"market_name": "Over 1.5",
                    "specifier": "total=1.5",
                    "selection_desc": "Over"},
    }


def entry(kind, legs):
    # Genuine native entries always carry a state label.
    # A bookable entry carries booking_eligible true from
    # the builder; false beside bookable refuses since
    # 2 Jan 2027 review.
    return {"category": kind, "name": native.DISPLAY.get(kind, kind),
            "state": "bookable",
            "legs": legs, "empty_reason": None,
            "booked_surface": False, "booking_eligible": True}


class PrintOnlyBookTests(unittest.TestCase):
    def test_24_native_kinds_booking_eligible_player_exception(self):
        self.assertEqual(len(native.DISPLAY), 25)
        self.assertEqual(len(native_booking.BOOKING_ELIGIBLE), 24)
        self.assertNotIn("STATS_PLAYER_SHOTS",
                         native_booking.BOOKING_ELIGIBLE)
        self.assertIn("NONSENIOR", native_booking.BOOKING_ELIGIBLE)
        self.assertIn("TOP39_PRICE_ONLY",
                      native_booking.BOOKING_ELIGIBLE)
        self.assertEqual(native_booking.PRINT_ONLY, {})

    def test_both_rows_ready_then_booked_verified_exact_reload(self):
        for kind, code in (("NONSENIOR", "NSN123"),
                           ("TOP39_PRICE_ONLY", "TOP123")):
            row_entry = entry(kind, [leg()])
            rows = native_booking.resolve_native_booking(
                [row_entry], {"slips": {}})
            self.assertEqual(rows[0]["state"], "ready_to_book", kind)
            record = native_booking.journal_record_for(
                row_entry, code)
            reload_legs = {code: [{
                "eventId": "E1", "market": "Over 1.5",
                "specifier": "total=1.5", "outcome": "Over",
                "odds": 1.85}]}
            rows = native_booking.resolve_native_booking(
                [row_entry], {"slips": {kind: record}},
                reload_legs=reload_legs)
            self.assertEqual(rows[0]["state"], "booked_verified", kind)
            self.assertEqual(rows[0]["code"], code)
            self.assertTrue(rows[0]["reload_verified"])
            self.assertIn(code, rows[0]["sportybet_link"])

    def test_reload_mismatch_never_verified(self):
        row_entry = entry("TOP39_PRICE_ONLY", [leg()])
        record = native_booking.journal_record_for(row_entry, "TOP123")
        rows = native_booking.resolve_native_booking(
            [row_entry], {"slips": {"TOP39_PRICE_ONLY": record}},
            reload_legs={"TOP123": [{
                "eventId": "E9", "market": "Over 1.5",
                "specifier": "total=1.5", "outcome": "Over",
                "odds": 1.85}]})
        self.assertNotEqual(rows[0]["state"], "booked_verified")
        self.assertFalse(rows[0]["reload_verified"])

    def test_identical_set_aliases_one_code(self):
        first = entry("STATS_BEST", [leg()])
        second = entry("TOP39_PRICE_ONLY", [leg()])
        record = native_booking.journal_record_for(first, "BST123")
        reload_legs = {"BST123": [{
            "eventId": "E1", "market": "Over 1.5",
            "specifier": "total=1.5", "outcome": "Over",
            "odds": 1.9}]}
        rows = native_booking.resolve_native_booking(
            [first, second], {"slips": {"STATS_BEST": record}},
            reload_legs=reload_legs)
        self.assertEqual(rows[1]["state"], "alias")
        self.assertEqual(rows[1]["code"], "BST123")
        self.assertEqual(rows[1]["alias_of"], "STATS_BEST")

    def test_report_contract_both_eligible(self):
        contract = {row[0]: row[3]
                    for row in build_report.REPORT51_CONTRACT}
        self.assertEqual(contract["NONSENIOR"], "eligible")
        self.assertEqual(contract["TOP39_PRICE_ONLY"], "eligible")
        self.assertIsNone(build_report._report51_never_book_state(
            "NONSENIOR", "Women's, youth & reserve"))
        self.assertIsNone(build_report._report51_never_book_state(
            "TOP39_PRICE_ONLY", "Top best 40 (price only)"))


class LawfulEmptyNativeTest(unittest.TestCase):
    """Empty native rows ship short; they never refuse the
    population and never count as mintable."""

    def test_empty_native_beside_goat_no_problem(self):
        goat = [{"category": "singles", "legs": [leg()]}]
        native_rows = [entry("NONSENIOR", []),
                       entry("TOP39_PRICE_ONLY", [])]
        self.assertEqual(
            production._population_problems(goat, native_rows), [])

    def test_only_empty_native_refuses_no_mintable(self):
        problems = production._population_problems(
            [], [entry("NONSENIOR", [])])
        self.assertTrue(any("no mintable" in p for p in problems))

    def test_goat_empty_still_refused(self):
        problems = production._population_problems(
            [{"category": "singles", "legs": []}],
            [entry("NONSENIOR", [leg()])])
        self.assertTrue(any("GOAT entry 0 carries no legs" in p
                            for p in problems))

    def test_empty_row_does_not_block_delivery(self):
        rows = [
            {"decision": "booked", "name": "Stats Best",
             "reload_verified": True, "code": "ABC123",
             "loadUrl": "https://www.sportybet.com/ng/?shareCode=ABC123"},
            {"decision": "empty", "name": "Nonsenior"}]
        self.assertEqual(production.delivery_gate(rows), [])

    def test_unknown_decision_still_blocks_delivery(self):
        rows = [
            {"decision": "booked", "name": "Stats Best",
             "reload_verified": True, "code": "ABC123",
             "loadUrl": "https://www.sportybet.com/ng/?shareCode=ABC123"},
            {"decision": "print_only", "name": "Nonsenior"}]
        reasons = production.delivery_gate(rows)
        self.assertTrue(any("unknown decision" in r for r in reasons))

    def test_native_missing_legs_still_refused(self):
        problems = production._population_problems(
            [{"category": "singles", "legs": [leg()]}],
            [{"category": "NONSENIOR"}])
        self.assertTrue(any("Oracle native entry 0" in p
                            for p in problems))


if __name__ == "__main__":
    unittest.main()
