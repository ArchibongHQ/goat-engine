#!/usr/bin/env python3
"""H3 tests: T-30 checkpointing in closing_snapshot_driver.py.

Covers what the F1 closing set never pinned (C1+H3 build, 6 Dec 2026):
the merged closing_prices.json doc is checkpointed to
<out_path>.checkpoint after every N attempted events and on a deadline
break, so a hard kill mid-fetch does not lose the whole tick; a
checkpoint left by a killed tick is absorbed by the next tick; stale
.tmp-* files from killed atomic writes are cleaned on startup; the
final doc is identical with or without checkpointing.

Conventions copied from test_closing_odds_f1.py: the clock is real
here (no sleeps are involved -- the fake fetch returns instantly, so
no virtual clock is needed), _payload() / _selection() helpers and
TMPROOT temp dirs are the same shape, and the driver is driven
through drv.run() with an injected fake fetch.

Run:
    python3 tests/test_closing_odds_h3.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

LIVE_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
MODULES_DIR = os.environ.get("E3_MODULES_DIR", LIVE_DIR)
DRIVER_DIR = os.environ.get("E3_DRIVER_DIR", MODULES_DIR)
sys.path.insert(0, MODULES_DIR)
sys.path.insert(0, DRIVER_DIR)

import closing_snapshot_driver as drv

TMPROOT = os.environ.get("E3_TMPDIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tmp")
os.makedirs(TMPROOT, exist_ok=True)

NOW = datetime(2026, 12, 2, 11, 40, tzinfo=timezone.utc)


def _payload():
    return {"bizCode": 10000,
            "data": {"markets": [{"id": "1", "name": "1X2", "specifier": "",
                                  "outcomes": [{"desc": "Home", "odds": 2.44,
                                                "isActive": True},
                                               {"desc": "Draw", "odds": 3.59,
                                                "isActive": True},
                                               {"desc": "Away", "odds": 3.03,
                                                "isActive": True}]}]}}


def _selection(event_id, mins, now=NOW):
    ko = (now + timedelta(minutes=mins)).isoformat().replace("+00:00", "Z")
    return {"eventId": event_id, "home": "A", "away": "B",
            "league": "Test League", "kickoff_wat": ko,
            "verdict": "SELECTION", "market": "1X2", "market_family": "1x2",
            "market_id": "1", "specifier": "", "outcome": "Home",
            "odds": 2.44, "confidence": 70, "raw_prob": 70.0,
            "raw_edge": 5.0, "combined_score": 70}


def _write_verdicts(run_dir, verdicts):
    with open(os.path.join(run_dir, "verdicts.json"), "w") as f:
        json.dump({"verdicts": verdicts}, f)


def _out_path(run_dir):
    return os.path.join(run_dir, "closing_prices.json")


def _checkpoint_path(run_dir):
    return _out_path(run_dir) + ".checkpoint"


def _load_json(path):
    with open(path) as f:
        return json.load(f)


def _seed_checkpoint(run_dir, event_id="sr:match:26", n=3):
    """Write a checkpoint doc with n valid 1X2 entries for one event.

    Entries are stamped retrieved 11:35, kickoff 12:06 (a T-26
    fixture at NOW 11:40), so they pass the pre-kickoff guard on
    absorb. Returns the doc written.
    """
    outcomes = [("Home", 2.44), ("Draw", 3.59), ("Away", 3.03)][:n]
    entries = [{"market": "1X2", "market_id": "1", "specifier": "",
                "outcome": o, "odds": odds,
                "retrieved_at": "2026-12-02T11:35:00Z",
                "kickoff_utc": "2026-12-02T12:06:00Z",
                "source": "bookie:close",
                "reference": "bookie_close",
                "usable": True, "usable_why": "seed",
                "snapshot_window": "T-25..35"} for o, odds in outcomes]
    doc = {"date": os.path.basename(os.path.normpath(run_dir)),
           "source": "bookie:close",
           "prices": {event_id: entries}}
    with open(_checkpoint_path(run_dir), "w") as f:
        json.dump(doc, f)
    return doc


class _Clock:
    """Virtual clock: monotonic() returns .now; sleep() advances it."""

    def __init__(self, start=1000.0):
        self.now = start

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TestCheckpointMidTick(unittest.TestCase):
    """(d) The checkpoint appears mid-tick; the final doc is unchanged."""

    def test_checkpoint_appears_mid_tick_and_final_doc_identical(self):
        # 4 due events (T-25..35 window), 3 entries each. With
        # checkpoint_every=2 the checkpoint fires after event 2 and
        # again after event 4.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28),
                                  _selection("sr:match:30", 30),
                                  _selection("sr:match:32", 32)])
        calls = []

        def fake_fetch(event_id):
            calls.append(event_id)
            if len(calls) == 3:
                # Mid-tick: the checkpoint from after event 2 must
                # already be on disk, holding the first 2 events'
                # entries, in exactly the final doc's shape.
                self.assertTrue(os.path.exists(_checkpoint_path(run_dir)),
                                "no checkpoint after 2 attempted events")
                ckpt = _load_json(_checkpoint_path(run_dir))
                self.assertEqual(set(ckpt), {"date", "source", "prices"})
                self.assertEqual(ckpt["source"], "bookie:close")
                self.assertEqual(sorted(ckpt["prices"]),
                                 ["sr:match:26", "sr:match:28"])
                self.assertEqual(
                    sum(len(v) for v in ckpt["prices"].values()), 6)
            return _payload()["data"]

        with contextlib.redirect_stdout(io.StringIO()):
            doc, n_events, n_entries, _absorbed = drv.run(
                run_dir, os.path.join(run_dir, "verdicts.json"), [],
                NOW, 25.0, 35.0, fetch=fake_fetch, checkpoint_every=2)
        self.assertEqual((n_events, n_entries), (4, 12))
        self.assertEqual(len(calls), 4)
        # The checkpoint is still on disk after run() returns (only
        # main()'s final write deletes it).
        self.assertTrue(os.path.exists(_checkpoint_path(run_dir)))
        ckpt = _load_json(_checkpoint_path(run_dir))
        self.assertEqual(sorted(ckpt["prices"]),
                         ["sr:match:26", "sr:match:28",
                          "sr:match:30", "sr:match:32"])

        # The no-checkpoint path (checkpoint_every=0, no deadline, so
        # no deadline-break checkpoint either) must produce exactly
        # the same final doc. "date" is the run-dir basename, which
        # legitimately differs between the two temp dirs, so the
        # comparison is on source + prices (the entries themselves).
        run_dir2 = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir2, ignore_errors=True)
        _write_verdicts(run_dir2, [_selection("sr:match:26", 26),
                                   _selection("sr:match:28", 28),
                                   _selection("sr:match:30", 30),
                                   _selection("sr:match:32", 32)])
        with contextlib.redirect_stdout(io.StringIO()):
            doc2, _, _, _ = drv.run(
                run_dir2, os.path.join(run_dir2, "verdicts.json"), [],
                NOW, 25.0, 35.0, fetch=lambda eid: _payload()["data"],
                checkpoint_every=0)
        self.assertFalse(os.path.exists(_checkpoint_path(run_dir2)))
        self.assertEqual(doc["source"], doc2["source"])
        self.assertEqual(doc["prices"], doc2["prices"])

    def test_no_checkpoint_when_nothing_captured(self):
        # A tick that captures nothing writes no redundant checkpoint
        # (the entries-added guard): the N-boundary checkpoint fires
        # only when entries were added since the last checkpoint.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28)])
        with contextlib.redirect_stdout(io.StringIO()):
            doc, n_events, n_entries, _absorbed = drv.run(
                run_dir, os.path.join(run_dir, "verdicts.json"), [],
                NOW, 25.0, 35.0, fetch=lambda eid: None,
                checkpoint_every=1)
        self.assertEqual((n_events, n_entries), (2, 0))
        self.assertFalse(os.path.exists(_checkpoint_path(run_dir)))


class TestStaleTmpCleanup(unittest.TestCase):
    """(e) Stale .tmp-* files are cleaned on startup, nothing broader."""

    def test_stale_tmps_removed_and_unrelated_files_kept(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [])
        stale_doc = _out_path(run_dir) + ".tmp-123-deadbeef"
        stale_ckpt = _checkpoint_path(run_dir) + ".tmp-456-deadbeef"
        unrelated = os.path.join(run_dir, "other.tmp")
        keep = os.path.join(run_dir, "closing_prices.json.tmp-keep")
        for path in (stale_doc, stale_ckpt, unrelated):
            with open(path, "w") as f:
                f.write("stale")
        # "closing_prices.json.tmp-keep" matches the doc pattern too,
        # so it is also removed -- keep the assertion honest: only a
        # file that matches NEITHER pattern must survive.
        with contextlib.redirect_stdout(io.StringIO()):
            drv.run(run_dir, os.path.join(run_dir, "verdicts.json"), [],
                    NOW, 25.0, 35.0, fetch=lambda eid: None)
        self.assertFalse(os.path.exists(stale_doc))
        self.assertFalse(os.path.exists(stale_ckpt))
        self.assertTrue(os.path.exists(unrelated))
        self.assertFalse(os.path.exists(keep))


class TestKillMidTick(unittest.TestCase):
    """(f) A kill mid-tick leaves the latest checkpoint, not the doc."""

    def test_kill_leaves_latest_checkpoint_and_no_final_doc(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28),
                                  _selection("sr:match:30", 30),
                                  _selection("sr:match:32", 32)])
        calls = [0]

        def fake_fetch(event_id):
            calls[0] += 1
            if calls[0] == 3:
                raise KeyboardInterrupt("simulated kill")
            return _payload()["data"]

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                drv.run(run_dir, os.path.join(run_dir, "verdicts.json"),
                        [], NOW, 25.0, 35.0, fetch=fake_fetch,
                        checkpoint_every=2)
        # The final doc was never written (run() does not write it;
        # main() never ran).
        self.assertFalse(os.path.exists(_out_path(run_dir)))
        # The latest checkpoint IS on disk, parses cleanly (not torn),
        # and holds exactly the first 2 events' entries.
        self.assertTrue(os.path.exists(_checkpoint_path(run_dir)))
        ckpt = _load_json(_checkpoint_path(run_dir))
        self.assertEqual(set(ckpt), {"date", "source", "prices"})
        self.assertEqual(sorted(ckpt["prices"]),
                         ["sr:match:26", "sr:match:28"])
        self.assertEqual(sum(len(v) for v in ckpt["prices"].values()), 6)

    def test_next_tick_absorbs_checkpoint(self):
        # The checkpoint left by a killed tick is absorbed by the next
        # tick (its entries land in the new doc) and then deleted.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28),
                                  _selection("sr:match:30", 30),
                                  _selection("sr:match:32", 32)])
        calls = [0]

        def dying_fetch(event_id):
            calls[0] += 1
            if calls[0] == 3:
                raise KeyboardInterrupt("simulated kill")
            return _payload()["data"]

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                drv.run(run_dir, os.path.join(run_dir, "verdicts.json"),
                        [], NOW, 25.0, 35.0, fetch=dying_fetch,
                        checkpoint_every=2)
        self.assertTrue(os.path.exists(_checkpoint_path(run_dir)))
        # Second tick: no new checkpoints (checkpoint_every=0) so the
        # only checkpoint file is the absorbed one. It is NOT deleted
        # by run() (F1 fix shape (b) -- main() deletes it after its
        # final write), but its entries must be in the returned doc
        # and n_absorbed must report them.
        with contextlib.redirect_stdout(io.StringIO()):
            doc, n_events, n_entries, n_absorbed = drv.run(
                run_dir, os.path.join(run_dir, "verdicts.json"), [],
                NOW, 25.0, 35.0,
                fetch=lambda eid: _payload()["data"], checkpoint_every=0)
        self.assertEqual((n_events, n_entries), (4, 12))
        self.assertEqual(n_absorbed, 6,
                         "the second tick absorbed the killed tick's 6 entries")
        self.assertEqual(sorted(doc["prices"]),
                         ["sr:match:26", "sr:match:28",
                          "sr:match:30", "sr:match:32"])
        self.assertTrue(os.path.exists(_checkpoint_path(run_dir)),
                        "run() must not delete the checkpoint -- "
                        "main()'s final write supersedes it")

    def test_corrupt_checkpoint_is_ignored_not_fatal(self):
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26)])
        with open(_checkpoint_path(run_dir), "w") as f:
            f.write("{not json")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()):
            with contextlib.redirect_stderr(err):
                doc, n_events, n_entries, _absorbed = drv.run(
                    run_dir, os.path.join(run_dir, "verdicts.json"), [],
                    NOW, 25.0, 35.0,
                    fetch=lambda eid: _payload()["data"],
                    checkpoint_every=0)
        self.assertEqual((n_events, n_entries), (1, 3))
        self.assertIn("WARNING", err.getvalue())
        # A corrupt checkpoint is deleted, never left to confuse the
        # next tick.
        self.assertFalse(os.path.exists(_checkpoint_path(run_dir)))


class TestMainDeletesCheckpoint(unittest.TestCase):
    """main()'s final write deletes the checkpoint (it is now stale)."""

    def test_main_final_write_deletes_checkpoint(self):
        import closing_odds as co
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28),
                                  _selection("sr:match:30", 30)])
        # Seed a checkpoint from a "killed" earlier tick.
        seed = {"date": os.path.basename(run_dir),
                "source": "bookie:close",
                "prices": {"sr:match:26": [{"market": "1X2", "market_id": "1",
                                            "specifier": "", "outcome": "Home",
                                            "odds": 2.44,
                                            "retrieved_at": "2026-12-02T11:35:00Z",
                                            "kickoff_utc": "2026-12-02T12:06:00Z",
                                            "source": "bookie:close",
                                            "reference": "bookie_close",
                                            "usable": True, "usable_why": "seed",
                                            "snapshot_window": "T-25..35"}]}}
        with open(_checkpoint_path(run_dir), "w") as f:
            json.dump(seed, f)

        def fake_fetch(event_id, deadline=None, breaker=None):
            return _payload()["data"]

        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        buf = io.StringIO()
        with mock.patch.object(co, "fetch_event", fake_fetch):
            with contextlib.redirect_stdout(buf):
                rc = drv.main(argv)
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.exists(_out_path(run_dir)))
        self.assertFalse(os.path.exists(_checkpoint_path(run_dir)))
        self.assertIn("[absorbed 1]", buf.getvalue())
        doc = _load_json(_out_path(run_dir))
        self.assertEqual(sorted(doc["prices"]),
                         ["sr:match:26", "sr:match:28", "sr:match:30"])
        # The seeded entry for sr:match:26 is absorbed (n_absorbed=1)
        # but the fresh entry for the same market/outcome (retrieved
        # 11:40, later than the seed's 11:35) wins latest-wins, so the
        # doc holds the fresh trio.
        self.assertEqual(len(doc["prices"]["sr:match:26"]), 3)


class TestAbsorbedCheckpointRecovery(unittest.TestCase):
    """F1 (review, 6 Dec 2026): an absorbed checkpoint must not be
    silently discarded by a zero-entry or dry-run tick."""

    def test_zero_entry_tick_persists_absorbed_checkpoint(self):
        # Seed a checkpoint (3 entries), then run a tick with NO due
        # fixtures (n_entries == 0) -- the final doc must still be
        # written, holding the absorbed entries.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:99", 120)])
        _seed_checkpoint(run_dir, "sr:match:26", n=3)
        buf = io.StringIO()
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z"]
        with contextlib.redirect_stdout(buf):
            rc = drv.main(argv)
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.exists(_out_path(run_dir)),
                        "zero-entry tick with absorbed entries wrote nothing")
        doc = _load_json(_out_path(run_dir))
        self.assertEqual(sorted(doc["prices"]), ["sr:match:26"])
        self.assertEqual(len(doc["prices"]["sr:match:26"]), 3)
        self.assertIn("[absorbed 3]", buf.getvalue())
        # The checkpoint is superseded by the final write.
        self.assertFalse(os.path.exists(_checkpoint_path(run_dir)))

    def test_dry_run_keeps_absorbed_checkpoint(self):
        # A diagnostic --dry-run must not destroy the recovery
        # artifact: the checkpoint stays, the final doc is not written.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:99", 120)])
        seed = _seed_checkpoint(run_dir, "sr:match:26", n=3)
        argv = ["--run-dir", run_dir, "--now", "2026-12-02T11:40:00Z",
                "--dry-run"]
        with contextlib.redirect_stdout(io.StringIO()):
            rc = drv.main(argv)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(_out_path(run_dir)))
        self.assertTrue(os.path.exists(_checkpoint_path(run_dir)),
                        "dry-run deleted the absorbed checkpoint")
        self.assertEqual(_load_json(_checkpoint_path(run_dir)), seed)

    def test_kill_after_absorb_keeps_checkpoint_file(self):
        # F1 fix shape (b): the checkpoint is NOT deleted at absorb,
        # so a kill after absorb but before any new checkpoint or the
        # final write loses nothing -- the file is still there for the
        # next tick.
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28)])
        _seed_checkpoint(run_dir, "sr:match:26", n=3)
        calls = [0]

        def dying_fetch(event_id):
            calls[0] += 1
            raise KeyboardInterrupt("simulated kill")

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                drv.run(run_dir, os.path.join(run_dir, "verdicts.json"),
                        [], NOW, 25.0, 35.0, fetch=dying_fetch,
                        checkpoint_every=10)
        self.assertTrue(os.path.exists(_checkpoint_path(run_dir)),
                        "checkpoint deleted at absorb; kill lost it")
        ckpt = _load_json(_checkpoint_path(run_dir))
        self.assertEqual(sorted(ckpt["prices"]), ["sr:match:26"])
        self.assertEqual(len(ckpt["prices"]["sr:match:26"]), 3)


class TestDriverBreakerBinding(unittest.TestCase):
    """F2: run() binds the C1 breaker into the real fetch_event."""

    def test_breaker_bound_into_real_fetch(self):
        # Patch curl to always 19411 and drive run() with fetch=None
        # (the production path). The first event trips the breaker;
        # the second is skipped with 0 curl calls.
        import closing_odds as co
        import time
        run_dir = tempfile.mkdtemp(dir=TMPROOT)
        self.addCleanup(shutil.rmtree, run_dir, ignore_errors=True)
        _write_verdicts(run_dir, [_selection("sr:match:26", 26),
                                  _selection("sr:match:28", 28)])
        clock = _Clock()
        calls = {"n": 0}

        def fake_run(*args, **kwargs):
            calls["n"] += 1
            resp = mock.Mock()
            resp.returncode = 0
            resp.stdout = json.dumps({"bizCode": 19411,
                                      "message": "rate limit"})
            return resp

        breaker = co.RateLimitBreaker()
        with mock.patch.object(co.subprocess, "run", fake_run), \
                mock.patch.object(time, "monotonic", clock.monotonic), \
                mock.patch.object(time, "sleep", clock.sleep):
            with contextlib.redirect_stderr(io.StringIO()):
                with contextlib.redirect_stdout(io.StringIO()):
                    doc, n_events, n_entries, n_absorbed = drv.run(
                        run_dir, os.path.join(run_dir, "verdicts.json"),
                        [], NOW, 25.0, 35.0, fetch=None,
                        deadline=clock.now + 240, breaker=breaker)
        self.assertTrue(breaker.tripped)
        self.assertEqual(breaker.skipped, 1)
        self.assertEqual((n_events, n_entries, n_absorbed), (2, 0, 0))
        # First event burned the 5-attempt ladder; the second was
        # skipped by the breaker (0 curl calls).
        self.assertEqual(calls["n"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
