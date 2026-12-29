"""Lane 6021 bind exception regression.

Injected seams only. Nothing here books, mints a real code, logs
in or stakes. A bind that raises before any mint request is a
retryable refusal, never an ambiguous mint. A create_code that
raises stays ambiguous and never retries.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)
sys.path.insert(0, HERE)

import book_slips_api  # noqa: E402
import booking_journal  # noqa: E402
import oracle_native_caller as caller  # noqa: E402
from oracle_native_slips import DISPLAY  # noqa: E402
from test_lane4788_oracle_native_caller import entry, leg, reload_leg  # noqa: E402


class Lane6021Test(unittest.TestCase):
    def journal(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return os.path.join(td.name, "journal.json")

    def read(self, path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_bind_exception_failed_retryable_later_success(self):
        path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        created = []

        def bind(_leg):
            raise RuntimeError("market suspended " + "x" * 500)

        mint = caller.make_booker_mint(
            bind, create_code=lambda sels: created.append(sels))
        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(created, [])
        row = result["rows"][0]
        self.assertEqual(row["decision"], "bind_refused_retryable")
        self.assertIsNone(row["code"])
        self.assertLessEqual(len(row["reason"]), 220)
        record = self.read(path)["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "failed")
        self.assertTrue(record["retryable"])
        self.assertLessEqual(len(record["error"]), 220)
        booking_journal.validate_journal_entry(
            "STATS_GOALS", dict(record))
        # Later run with a working bind mints once and verifies.
        good = caller.make_booker_mint(
            lambda _leg: ({"eventId": "sr:match:1"}, None, {}),
            create_code=lambda sels: ({"code": "RETRY2",
                                       "loadUrl": None}, {}))
        again = caller.book_native_entries(
            rows, path, mint=good,
            reload=lambda code: {"legs": [reload_leg(leg(1))]})
        self.assertEqual(again["rows"][0]["decision"], "booked")
        self.assertEqual(again["rows"][0]["code"], "RETRY2")
        self.assertEqual(again["minted"], 1)

    def test_create_code_exception_stays_ambiguous(self):
        path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]

        def create_code(_sels):
            raise RuntimeError("timeout after post")

        mint = caller.make_booker_mint(
            lambda _leg: ({"eventId": "sr:match:1"}, None, {}),
            create_code=create_code)
        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(result["rows"][0]["decision"],
                         "mint_ambiguous")
        record = self.read(path)["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "ambiguous")
        calls = []
        second = caller.book_native_entries(
            rows, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "AGAIN2", "loadUrl": None})
        self.assertEqual(calls, [])
        self.assertEqual(second["rows"][0]["decision"],
                         "blocked_ambiguous")


    def daily(self, doc, generation_id):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        run = td.name
        path = os.path.join(run, "journal.json")
        with open(os.path.join(run, "oracle_native_categories.json"),
                  "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        created = []
        result = caller.book_oracle_native_daily(
            run, path,
            bind=lambda _leg: ({"eventId": "sr:match:1"}, None, {}),
            create_code=lambda sels: created.append(sels) or (
                {"code": "GEN001", "loadUrl": None}, {}),
            share_read=lambda code: {"legs": [reload_leg(leg(1))]},
            generation_id=generation_id)
        return result, created, path

    def native_doc(self, stamp):
        native_entry = entry("STATS_GOALS", [leg(1)],
                             population="native_chosen")
        doc = {"entries": [native_entry]}
        if stamp is not None:
            doc["generation_id"] = stamp
        return doc

    def test_stale_generation_holds_mints_nothing(self):
        result, created, path = self.daily(
            self.native_doc("2026-12-28-main-010000-aaaaaaaa"),
            "2026-12-29-main-010000-bbbbbbbb")
        self.assertEqual(created, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["decision"],
                         "native_generation_mismatch")
        self.assertFalse(os.path.exists(path))

    def test_absent_stamp_under_new_board_holds(self):
        result, created, path = self.daily(
            self.native_doc(None),
            "2026-12-29-main-010000-bbbbbbbb")
        self.assertEqual(created, [])
        self.assertEqual(result["minted"], 0)
        self.assertEqual(result["decision"],
                         "native_generation_mismatch")
        self.assertFalse(os.path.exists(path))

    def test_matching_generation_books(self):
        stamp = "2026-12-29-main-010000-bbbbbbbb"
        result, created, _path = self.daily(
            self.native_doc(stamp), stamp)
        self.assertEqual(len(created), 1)
        self.assertEqual(result["rows"][0]["decision"], "booked")

    def test_native_name_map_preserves_all_categories(self):
        for category, display in DISPLAY.items():
            self.assertEqual(
                book_slips_api._internal_name_for(display, {}),
                category, display)
            self.assertEqual(
                book_slips_api._display_name_for(
                    display, 2.5, None, {}),
                display, display)


if __name__ == "__main__":
    unittest.main()
