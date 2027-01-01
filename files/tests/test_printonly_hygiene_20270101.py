"""Slice A dead print-only hygiene plus manifest correction.

Peter decision 1 Jan 2027 1:41am Nigerian time wired NONSENIOR
and TOP39_PRICE_ONLY to book with exact reload, no print-only
rows. The print-only table is the empty named contract, so the
two caller row mappers carry no live print_only branch. A forged
or legacy print_only row falls through with decision print_only,
bookable False, and delivery refuses it as unknown by name.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import booking_delivery_caller as delivery_caller  # noqa: E402
import booking_production_caller as production  # noqa: E402
import oracle_native_booking as native_booking  # noqa: E402
import oracle_native_caller as native_caller  # noqa: E402
import oracle_native_slips as native  # noqa: E402

HISTORICAL_NOTE = (
    "Oracle native booking resolver (28 Dec 2026 lane 4788, "
    "slice B of the 51 order, restacked lane 5933 onto landed "
    "slice A): oracle_native_booking.py resolves journal and "
    "reload evidence per native family, 23 booking eligible "
    "kinds, NONSENIOR print only under A5, price benchmark "
    "never books, identical sets alias to one code. It must "
    "sync with the gate set or the native booking path fails "
    "closed on import in the run folder. Recount by name: 54 "
    "core plus 351 import closure equals 405 unique names.")


def forged_row(kind):
    return {
        "category": kind, "name": kind, "state": "print_only",
        "code": "FORGED1", "sportybet_link": "https://example.invalid/x",
        "reload_verified": True, "bookmaker": "SportyBet",
        "reason": "forged legacy row",
    }


def leg(event="E1"):
    return {
        "eventId": event, "fixture": "Home v Away",
        "key": "Over 1.5|total=1.5|Over", "odds": 1.9,
        "book_as": {"market_name": "Over 1.5",
                    "specifier": "total=1.5",
                    "selection_desc": "Over"},
    }


class DeadPrintOnlyBranchTests(unittest.TestCase):
    def test_forged_top39_print_only_never_benchmark(self):
        for mapper in (native_caller._output_row,
                       delivery_caller._output_row):
            row = mapper({}, forged_row("TOP39_PRICE_ONLY"),
                         {"slips": {}}, {})
            self.assertEqual(row["decision"], "print_only", mapper)
            self.assertNotEqual(row["decision"], "benchmark", mapper)
            self.assertFalse(row["bookable"], mapper)

    def test_forged_nonsenior_print_only_refused(self):
        for mapper in (native_caller._output_row,
                       delivery_caller._output_row):
            row = mapper({}, forged_row("NONSENIOR"),
                         {"slips": {}}, {})
            self.assertEqual(row["decision"], "print_only", mapper)
            self.assertFalse(row["bookable"], mapper)

    def test_delivery_mapper_strips_forged_code_and_link(self):
        row = delivery_caller._output_row(
            {}, forged_row("TOP39_PRICE_ONLY"), {"slips": {}}, {})
        self.assertIsNone(row["code"])
        self.assertIsNone(row["sportybet_link"])
        self.assertIsNone(row["loadUrl"])
        self.assertFalse(row["reload_verified"])

    def test_delivery_gate_refuses_print_only_as_unknown(self):
        reasons = production.delivery_gate([{
            "category": "TOP39_PRICE_ONLY",
            "decision": "print_only"}])
        self.assertTrue(any(
            "unknown decision 'print_only'" in reason
            for reason in reasons), reasons)

    def test_lawful_rows_still_book_exact_reload(self):
        for kind, code in (("NONSENIOR", "NSN123"),
                           ("TOP39_PRICE_ONLY", "TOP123")):
            entry = {"category": kind,
                     "name": native.DISPLAY.get(kind, kind),
                     "legs": [leg()], "empty_reason": None}
            rows = native_booking.resolve_native_booking(
                [entry], {"slips": {}})
            self.assertEqual(rows[0]["state"], "ready_to_book", kind)
            record = native_booking.journal_record_for(entry, code)
            rows = native_booking.resolve_native_booking(
                [entry], {"slips": {kind: record}},
                reload_legs={code: [{
                    "eventId": "E1", "market": "Over 1.5",
                    "specifier": "total=1.5", "outcome": "Over",
                    "odds": 1.85}]})
            self.assertEqual(rows[0]["state"], "booked_verified", kind)
            self.assertEqual(rows[0]["code"], code)
            self.assertTrue(rows[0]["reload_verified"])

    def test_empty_contracts_stay_count_zero(self):
        self.assertEqual(native_booking.PRINT_ONLY, {})
        self.assertEqual(production.PRINT_ONLY_NATIVE, frozenset())
        self.assertEqual(len(native_booking.BOOKING_ELIGIBLE), 25)


class ManifestCorrectionNoteTests(unittest.TestCase):
    def manifest(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "gate_modules_manifest.json")
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_latest_note_states_25_eligible_no_print_only(self):
        latest = self.manifest()["notes"][-1]
        self.assertIn("25 Oracle native kinds", latest)
        self.assertIn("booking eligible", latest)
        self.assertIn("empty named contract with count zero", latest)
        self.assertIn("no native kind is print only", latest)

    def test_historical_note_present_once_byte_identical(self):
        notes = self.manifest()["notes"]
        self.assertEqual(notes.count(HISTORICAL_NOTE), 1)
        stale = [note for note in notes
                 if "23 booking eligible kinds" in note]
        self.assertEqual(stale, [HISTORICAL_NOTE])

    def test_correction_recount_recomputed_by_name(self):
        manifest = self.manifest()
        core = manifest["modules"]
        closure = manifest["import_closure"]
        self.assertEqual(len(core), len(set(core)))
        self.assertEqual(len(closure), len(set(closure)))
        self.assertEqual(set(core) & set(closure), set())
        latest = manifest["notes"][-1]
        self.assertIn(
            "%d core plus %d import closure equals %d unique names"
            % (len(core), len(closure), len(set(core) | set(closure))),
            latest)
        self.assertIn("overlap zero, duplicates zero", latest)


if __name__ == "__main__":
    unittest.main()
