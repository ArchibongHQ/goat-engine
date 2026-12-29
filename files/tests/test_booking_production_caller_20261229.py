"""Booking production caller prep: check mode mints nothing.

Every artefact here is synthetic and local. No bookmaker call,
no code, no send, no journal write may happen in check mode.
"""
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

if sys.platform == "win32":
    _fcntl = types.ModuleType("fcntl")
    _fcntl.LOCK_EX = 2
    _fcntl.LOCK_NB = 4
    _fcntl.LOCK_UN = 8
    _fcntl.flock = lambda fd, op: None
    sys.modules.setdefault("fcntl", _fcntl)

import booking_production_caller as prod  # noqa: E402

GEN = "2026-12-29-main-000001-abcd1234"
DATE = "2026-12-29"


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


def census(**overrides):
    row = {
        "board_date": DATE,
        "generation_id": GEN,
        "queried": 4,
        "answered": 3,
        "accepted": 3,
        "joined": 3,
        "consumed": 3,
        "rejected": 0,
        "pending": 0,
        "unavailable": 1,
        "expired": 0,
        "reader_stamped": 3,
        "by_field": {},
        "owner": "agent",
        "lease_expires_at": None,
        "stop_reason": None,
        "fixture_event_ids": ["sr:match:1", "sr:match:2"],
        "enrichment_run_completed": True,
        "gaps_named": True,
    }
    row.update(overrides)
    return row


def goat_entry():
    return {"category": "three_odds", "name": "3 odds", "legs": [{
        "eventId": "sr:match:1", "fixture": "H1 v A1",
        "home": "H1", "away": "A1", "odds": 1.5,
        "book_as": {"market_name": "Draw No Bet", "specifier": "",
                    "selection_desc": "Home"}}]}


class ProductionCallerCheckTest(unittest.TestCase):
    def run_dir(self, with_census=True, with_native=True):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        if with_census:
            write_json(os.path.join(
                td.name, "aimode_enrichment_census.json"), census())
        write_json(os.path.join(td.name, "slips.json"),
                   {"slips": [goat_entry()]})
        if with_native:
            write_json(os.path.join(
                td.name, "oracle_native_categories.json"),
                {"entries": [{"category": "STATS_GOALS",
                              "name": "Stats Goals",
                              "legs": goat_entry()["legs"]}]})
        return td.name

    def test_check_assembles_entries_and_refuses_at_mint_seam(self):
        run_dir = self.run_dir()
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertEqual(plan["goat_entries"], 1)
        self.assertEqual(plan["native_entries"], 1)
        self.assertIsNone(plan["native_blocker"])
        self.assertEqual(plan["minted"], 0)
        self.assertTrue(plan["refused"])
        self.assertTrue(any("mint seam" in reason
                            for reason in plan["reasons"]),
                        plan["reasons"])
        self.assertFalse(os.path.exists(plan["journal_path"]))

    def test_missing_census_refuses_before_seam_check(self):
        run_dir = self.run_dir(with_census=False)
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertEqual(plan["minted"], 0)
        self.assertTrue(plan["refused"])
        self.assertFalse(any("mint seam" in reason
                             for reason in plan["reasons"]),
                         plan["reasons"])
        self.assertFalse(os.path.exists(plan["journal_path"]))

    def test_absent_native_artefact_is_named_not_invented(self):
        run_dir = self.run_dir(with_native=False)
        plan = prod.check_production_booking(
            run_dir, board_date=DATE, generation_id=GEN)
        self.assertEqual(plan["native_entries"], 0)
        self.assertIn("oracle_native_categories.json absent",
                      plan["native_blocker"])
        self.assertEqual(plan["minted"], 0)

    def test_absent_slips_refuses_by_name(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        with self.assertRaises(prod.ArtefactRefused) as caught:
            prod.load_goat_entries(td.name)
        self.assertIn("slips.json absent", str(caught.exception))

    def test_book_flag_refuses_and_mints_nothing(self):
        run_dir = self.run_dir()
        code = prod.main(["--run-dir", run_dir, "--board-date",
                          DATE, "--generation-id", GEN, "--book"])
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(
            os.path.join(run_dir, prod.JOURNAL_NAME)))

    def test_manifest_carries_production_caller_recounted(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as fh:
            manifest = json.load(fh)
        core = manifest["modules"]
        closure = manifest["import_closure"]
        self.assertIn("booking_production_caller.py", core)
        self.assertEqual(len(core), 57)
        self.assertEqual(len(closure), 365)
        self.assertEqual(len(set(core + closure)), 422)
        self.assertTrue(any(
            "57 core plus 365 import closure equals 422" in note
            for note in manifest["notes"]))


if __name__ == "__main__":
    unittest.main()
