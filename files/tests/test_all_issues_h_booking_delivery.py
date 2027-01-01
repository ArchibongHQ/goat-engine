"""Failing-first regressions for H booking and delivery guards.

Fake booker and fake senders only. Duplicate booking is refused by the
existing manifest, an alias set mints one code with no second call,
exact reload refuses a mismatched leg set, and delivery receipts bind
one generation and refuse a conflicting second sent receipt.
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_booking as booking
import booking_delivery_caller as caller
import delivery_receipts


NOW = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)


def leg(i, **over):
    row = {
        "source": "arbiter_final", "event_id": "ev%d" % i,
        "eventId": "ev%d" % i, "home": "Home FC", "away": "Away FC",
        "market": "Over/Under", "specifier": "2.5", "outcome": "Over",
        "odds": 1.50, "probability": 0.70,
        "kickoff": (NOW + timedelta(hours=5)).isoformat(),
    }
    row.update(over)
    return row


def slip(key, legs):
    return {"key": key, "slip_key": "arbiter-v2:" + key, "display": key,
            "bookable": True, "legs": legs}


def board(**over):
    base = {"board_id": "2026-12-31", "gate_passed": True,
            "withheld": False, "built_at": NOW.isoformat()}
    base.update(over)
    return base


def lookup_for(legs):
    by_id = {(l["event_id"], l["market"], l["specifier"], l["outcome"]): l
             for l in legs}

    def lookup(identity):
        return by_id.get(tuple(identity))
    return lookup


class DuplicateBookingGuardTests(unittest.TestCase):
    def test_second_run_with_existing_manifest_mints_nothing(self):
        legs = [leg(1), leg(2)]
        slips = [slip("single_pick", [legs[0]])]
        calls = []

        def mint(chunk):
            calls.append(chunk)
            return "CODE01"
        first = booking.book_final_slips(
            slips, board(), lookup_for(legs), mint, now=NOW)
        self.assertEqual(first["status"], "booked")
        self.assertEqual(len(calls), 1)
        again = booking.book_final_slips(
            slips, board(), lookup_for(legs), mint, now=NOW,
            existing_manifest=first["manifest"])
        self.assertEqual(again["status"], "already_booked")
        self.assertFalse(again["minted"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(again["codes"], first["codes"])

    def test_alias_identical_leg_set_mints_one_code(self):
        shared = leg(1)
        slips = [slip("single_pick", [shared]),
                 slip("steady_2", [dict(shared)])]
        calls = []

        def mint(chunk):
            calls.append(chunk)
            return "CODE%02d" % len(calls)
        result = booking.book_final_slips(
            slips, board(), lookup_for([shared]), mint, now=NOW)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(result["codes"]), 1)
        self.assertEqual(result["codes"][0]["alias_categories"],
                         ["steady_2"])

    def test_withheld_board_mints_zero_codes(self):
        legs = [leg(1)]
        calls = []
        result = booking.book_final_slips(
            [slip("single_pick", legs)], board(withheld=True),
            lookup_for(legs), lambda chunk: calls.append(1) or "X",
            now=NOW)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["codes"], [])
        self.assertEqual(calls, [])


class ExactReloadFailureTests(unittest.TestCase):
    def test_mismatched_reload_leg_set_refused(self):
        expected = [leg(1)]
        supplied = [leg(2)]
        ok, reason, drift = caller._goat_reload_check(
            expected, "CODE1", supplied)
        self.assertFalse(ok)
        self.assertIn("does not match", reason)
        self.assertEqual(drift, [])

    def test_missing_reload_proof_refused(self):
        ok, reason, _ = caller._goat_reload_check(
            [leg(1)], "CODE1", None)
        self.assertFalse(ok)
        self.assertIn("reload proof missing", reason)

    def test_matching_reload_passes_and_records_drift(self):
        expected = [leg(1)]
        supplied = [leg(1, odds=1.65)]
        ok, reason, drift = caller._goat_reload_check(
            expected, "CODE1", supplied)
        self.assertTrue(ok, reason)
        self.assertEqual(len(drift), 1)


class ReceiptBindingTests(unittest.TestCase):
    def test_sent_receipts_bind_and_conflict_raises(self):
        with tempfile.TemporaryDirectory() as run_dir:
            delivery_receipts.declare_correction(
                run_dir, correction_id="c1")
            delivery_receipts.record_receipt(
                run_dir, channel="telegram", kind="board",
                message_id=501, text="board text c1")
            delivery_receipts.record_receipt(
                run_dir, channel="whatsapp", kind="board",
                message_id=502, text="board text c1")
            delivery_receipts.record_receipt(
                run_dir, channel="main", kind="board",
                message_id=503, text="board text c1")
            with self.assertRaises(delivery_receipts.ReceiptError):
                delivery_receipts.record_receipt(
                    run_dir, channel="telegram", kind="board",
                    message_id=999, text="other board text")
            doc = delivery_receipts.load_delivery_receipts(
                os.path.join(run_dir, "delivery_receipts.json"))
            sent = [r for r in doc["receipts"] if r["status"] == "sent"]
            self.assertEqual(len(sent), 3)
            self.assertEqual({r["correction_id"] for r in sent}, {"c1"})

    def test_feeling_lucky_text_is_never_stored(self):
        with tempfile.TemporaryDirectory() as run_dir:
            delivery_receipts.declare_correction(
                run_dir, correction_id="c1")
            for channel, mid in (("telegram", 1), ("whatsapp", 2),
                                 ("main", 3)):
                delivery_receipts.record_receipt(
                    run_dir, channel=channel, kind="board",
                    message_id=mid, text="board text")
            receipt = delivery_receipts.record_receipt(
                run_dir, channel="whatsapp", kind="feeling_lucky",
                message_id=7, text="secret lucky slip text")
            self.assertNotIn("secret lucky slip text", repr(receipt))


if __name__ == "__main__":
    unittest.main()
