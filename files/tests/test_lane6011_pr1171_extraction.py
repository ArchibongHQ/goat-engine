"""Lane 6011 extraction blockers for PR 1171.

Injected seams only. Nothing here books, mints a real code, logs
in or stakes.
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

import booking_journal  # noqa: E402
import oracle_native_caller as caller  # noqa: E402
from test_lane4788_oracle_native_caller import entry, leg, reload_leg  # noqa: E402


class Lane6011Test(unittest.TestCase):
    def journal(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        return td.name, os.path.join(td.name, "journal.json")

    def read(self, path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_bind_refusal_pre_mint_retryable_named(self):
        _run, path = self.journal()
        rows = [entry("STATS_SHOTS", [leg(
            2, "Shots on Target", "total=4.5", "Over", 1.90)])]
        created = []

        def bind(_leg):
            return None, "BOOK_AS_NOT_OFFERED", {}

        mint = caller.make_booker_mint(
            bind, create_code=lambda sels: created.append(sels))
        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(created, [])
        row = result["rows"][0]
        self.assertEqual(row["decision"], "bind_refused_retryable")
        self.assertIn("BOOK_AS_NOT_OFFERED", row["reason"])
        self.assertIsNone(row["code"])
        record = self.read(path)["slips"]["STATS_SHOTS"]
        self.assertEqual(record["status"], "failed")
        self.assertTrue(record["retryable"])
        self.assertTrue(record["leg_set_hash"])
        booking_journal.validate_journal_entry("STATS_SHOTS", dict(record))
        # Retry with a working bind mints once and verifies.
        good = caller.make_booker_mint(
            lambda _leg: ({"eventId": "sr:match:2"}, None, {}),
            create_code=lambda sels: ({"code": "RETRY1",
                                       "loadUrl": None}, {}))
        again = caller.book_native_entries(
            rows, path, mint=good,
            reload=lambda code: {"legs": [reload_leg(rows[0]["legs"][0])]})
        self.assertEqual(again["rows"][0]["decision"], "booked")
        self.assertEqual(again["rows"][0]["code"], "RETRY1")

    def test_partial_bind_never_mints(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1), leg(2)])]
        created = []
        binds = iter([({"eventId": "sr:match:1"}, None, {}),
                      (None, "suspended", {})])
        mint = caller.make_booker_mint(
            lambda _leg: next(binds),
            create_code=lambda sels: created.append(sels))
        result = caller.book_native_entries(rows, path, mint=mint)
        self.assertEqual(created, [])
        self.assertEqual(result["rows"][0]["decision"],
                         "bind_refused_retryable")
        self.assertIn("suspended", result["rows"][0]["reason"])

    def test_failed_mint_retry_sound_record(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        first = caller.book_native_entries(
            rows, path,
            mint=lambda legs, cat: {"code": None, "error": "mint refused"})
        self.assertEqual(first["rows"][0]["decision"], "mint_failed")
        record = self.read(path)["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "failed")
        self.assertTrue(record["retryable"])
        self.assertTrue(record["leg_identity_hash"])
        self.assertTrue(record["leg_set_hash"])
        booking_journal.validate_journal_entry("STATS_GOALS", dict(record))
        second = caller.book_native_entries(
            rows, path,
            mint=lambda legs, cat: {"code": "SOUND1", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(leg(1))]})
        self.assertEqual(second["rows"][0]["decision"], "booked")
        self.assertEqual(second["minted"], 1)

    def test_intent_journal_before_mint_code_before_reload(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]
        seen = {}

        def mint(legs, cat):
            seen["at_mint"] = self.read(path)["slips"]["STATS_GOALS"]
            return {"code": "INTENT", "loadUrl": None}

        def reload(code):
            seen["at_reload"] = self.read(path)["slips"]["STATS_GOALS"]
            return {"legs": [reload_leg(leg(1), odds=1.61)]}

        result = caller.book_native_entries(
            rows, path, mint=mint, reload=reload)
        self.assertEqual(seen["at_mint"]["status"], "intent")
        self.assertIsNone(seen["at_mint"]["code"])
        self.assertTrue(seen["at_mint"]["leg_set_hash"])
        self.assertEqual(seen["at_reload"]["status"], "booked")
        self.assertEqual(seen["at_reload"]["code"], "INTENT")
        self.assertEqual(result["rows"][0]["decision"], "booked")
        self.assertEqual(len(result["rows"][0]["reload_drift"]), 1)

    def test_ambiguous_after_intent_never_retries(self):
        _run, path = self.journal()
        rows = [entry("STATS_GOALS", [leg(1)])]

        def boom(legs, cat):
            raise RuntimeError("timeout after post")

        first = caller.book_native_entries(rows, path, mint=boom)
        self.assertEqual(first["rows"][0]["decision"], "mint_ambiguous")
        record = self.read(path)["slips"]["STATS_GOALS"]
        self.assertEqual(record["status"], "ambiguous")
        calls = []
        second = caller.book_native_entries(
            rows, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "AGAIN1", "loadUrl": None})
        self.assertEqual(calls, [])
        self.assertEqual(second["rows"][0]["decision"],
                         "blocked_ambiguous")

    def test_alias_identical_sets_one_mint_specials_exact(self):
        _run, path = self.journal()
        special = leg(2, "Shots on Target", "total=4.5", "Over", 1.90)
        rows = [entry("STATS_SHOTS", [special]),
                entry("STATS_BEST", [dict(special)])]
        calls = []
        result = caller.book_native_entries(
            rows, path,
            mint=lambda legs, cat: calls.append(cat) or {
                "code": "ALIAS1", "loadUrl": None},
            reload=lambda code: {"legs": [reload_leg(special)]})
        self.assertEqual(len(calls), 1)
        by = {r["category"]: r for r in result["rows"]}
        self.assertEqual(by["STATS_SHOTS"]["code"], "ALIAS1")
        self.assertEqual(by["STATS_BEST"]["code"], "ALIAS1")
        self.assertEqual(by["STATS_BEST"]["alias_of"], "STATS_SHOTS")

    def test_daily_wiring_named_blocker_and_live_bind(self):
        run, path = self.journal()
        # No native artefact: named blocker, no journal, no mint.
        result = caller.book_oracle_native_daily(
            run, path, bind=lambda _leg: ({}, None, {}),
            create_code=lambda sels: ({"code": "NOPE12"}, {}),
            share_read=lambda code: {"legs": []})
        self.assertEqual(result["decision"], "native_population_absent")
        self.assertIn("oracle_native_categories.json", result["reason"])
        self.assertFalse(os.path.exists(path))
        # Mapped population: A7 blocker rows, still no mint.
        mapped = entry(
            "STATS_GOALS",
            [leg(1, provenance=caller.MAPPED_PROVENANCE_PREFIX)],
            chance_provenance=caller.MAPPED_PROVENANCE_PREFIX)
        with open(os.path.join(run, "oracle_native_categories.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"entries": [mapped]}, fh)
        result = caller.book_oracle_native_daily(
            run, path, bind=lambda _leg: ({}, None, {}),
            create_code=lambda sels: ({"code": "NOPE12"}, {}),
            share_read=lambda code: {"legs": []})
        self.assertEqual(result["rows"][0]["decision"], "awaiting_a7")
        self.assertEqual(result["minted"], 0)
        # Native chosen population: live bind seam books and
        # reloads. Lane 6031: present artefact stamp and present
        # current generation must agree exactly to book.
        native_entry = entry("STATS_GOALS", [leg(1)],
                             population="native_chosen")
        stamp = "2026-12-29-main-010000-bbbbbbbb"
        with open(os.path.join(run, "oracle_native_categories.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"entries": [native_entry],
                       "generation_id": stamp}, fh)
        bound = []

        def bind(bound_leg):
            bound.append(bound_leg)
            return {"eventId": bound_leg["eventId"]}, None, {}

        result = caller.book_oracle_native_daily(
            run, path, bind=bind,
            create_code=lambda sels: ({"code": "DAILY1",
                                       "loadUrl": None}, {}),
            share_read=lambda code: {"legs": [reload_leg(leg(1))]},
            generation_id=stamp)
        self.assertEqual(result["rows"][0]["decision"], "booked")
        self.assertEqual(bound[0]["market"], "Draw No Bet")
        self.assertEqual(bound[0]["outcome"], "Home")

    def test_manifest_and_daily_caller_wiring(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        names = set(manifest["modules"]) | set(manifest["import_closure"])
        self.assertIn("oracle_native_caller.py", names)
        with open(os.path.join(FILES, "book_slips_api.py"),
                  encoding="utf-8") as fh:
            source = fh.read()
        # Test-change-reason: native daily call replaced by the
        # one production caller in the booking serial slot.
        self.assertIn("run_production_booking", source)
        self.assertNotIn("book_oracle_native_daily", source)
        self.assertIn("bind_leg", source)


if __name__ == "__main__":
    unittest.main()
