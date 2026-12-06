#!/usr/bin/env python3
"""Regression tests for closing_snapshot_driver.py (E3 driver).

Covers the M2 fix (security review 2 Dec 2026): the shared .t30m.lock
tick lock, atomic closing_prices.json writes, and quarantine (never
silent reset) of a corrupt existing file. Also guards the parent's
01:57 WAT fix: a missing main board means "extra verdicts only".
"""

import fcntl
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import closing_snapshot_driver as d

NOW = datetime(2026, 12, 2, 2, 30, tzinfo=timezone.utc)
KO = "2026-12-02T03:00:00+00:00"  # 30 min after NOW: inside T-25..35


def _verdicts(path, event="sr:match:1"):
    doc = {"verdicts": [{"verdict": "SELECTION", "eventId": event,
                         "kickoff_utc": KO, "market": "1X2",
                         "outcome": "Home", "odds": 1.5}]}
    with open(path, "w") as f:
        json.dump(doc, f)


def _fake_fetch(event_id):
    return {"eventId": event_id, "matchStatus": "Not start",
            "estimateStartTime": 1796166000000,
            "markets": [{"id": "1", "name": "1X2", "specifier": "",
                         "outcomes": [{"desc": "Home", "odds": 1.5,
                                       "isActive": True},
                                      {"desc": "Draw", "odds": 4.0,
                                       "isActive": True},
                                      {"desc": "Away", "odds": 6.0,
                                       "isActive": True}]}]}


class TestDriverLockAndWrite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = self.tmp.name
        self.out = os.path.join(self.run_dir, "closing_prices.json")

    def test_lock_held_main_exits_quietly(self):
        fd = os.open(os.path.join(self.run_dir, ".t30m.lock"),
                     os.O_CREAT | os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            rc = d.main(["--run-dir", self.run_dir,
                         "--now", "2026-12-02T02:30:00Z"])
        finally:
            os.close(fd)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(self.out))

    def test_corrupt_existing_file_is_quarantined_not_reset(self):
        with open(self.out, "w") as f:
            f.write("{not json")
        _verdicts(os.path.join(self.run_dir, "verdicts.json"))
        doc, n_events, n_entries, _absorbed = d.run(
            self.run_dir, os.path.join(self.run_dir, "verdicts.json"),
            [], NOW, 25.0, 35.0, fetch=_fake_fetch)
        # Fix round 3 slice C: full-book capture -- 1X2 payload, 3 outcomes.
        self.assertEqual(n_entries, 3)
        quarantined = [f for f in os.listdir(self.run_dir)
                       if f.startswith("closing_prices.json.corrupt-")]
        self.assertEqual(len(quarantined), 1)
        with open(os.path.join(self.run_dir, quarantined[0])) as f:
            self.assertEqual(f.read(), "{not json")

    def test_atomic_write_leaves_no_tmp(self):
        _verdicts(os.path.join(self.run_dir, "verdicts.json"))
        doc, _, _, _ = d.run(
            self.run_dir, os.path.join(self.run_dir, "verdicts.json"),
            [], NOW, 25.0, 35.0, fetch=_fake_fetch)
        d._write_prices_doc(self.out, doc)
        self.assertEqual([f for f in os.listdir(self.run_dir)
                          if ".tmp-" in f], [])
        with open(self.out) as f:
            self.assertEqual(json.load(f)["prices"], doc["prices"])

    def test_missing_board_extras_alone_suffice(self):
        # Parent's 01:57 WAT fix: no verdicts.json + --extra-verdicts
        # still captures the extra fixtures.
        extra = os.path.join(self.run_dir, "early_verdicts.json")
        _verdicts(extra)
        doc, n_events, n_entries, _absorbed = d.run(
            self.run_dir, os.path.join(self.run_dir, "verdicts.json"),
            [extra], NOW, 25.0, 35.0, fetch=_fake_fetch)
        self.assertEqual(n_events, 1)
        # Fix round 3 slice C: full-book capture -- 1X2 payload, 3 outcomes.
        self.assertEqual(n_entries, 3)


if __name__ == "__main__":
    unittest.main()
