"""Closing sweeps yield to an active booking run. closing sweeps yield to an active booking run.

Run: python3 -m unittest files.tests.test_booking_yield
No network: every fetch is a fake.
"""
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import closing_odds as co
import closing_snapshot_driver as snap

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def verdict(eid, mins, shipped=True):
    return {"eventId": eid,
            "verdict": "SELECTION" if shipped else "NO_BET",
            "kickoff_wat": (NOW + timedelta(minutes=mins)).isoformat(),
            "market_id": "1", "specifier": "", "outcome": "Home",
            "odds": 1.5}


def fixture(eid, mins):
    return {"eventId": eid,
            "kickoff_wat": (NOW + timedelta(minutes=mins)).isoformat()}


class BookingActiveProbe(unittest.TestCase):
    def test_missing_lock_file_is_not_booking_and_not_created(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(co.booking_active(d))
            # Probe must never create or take the lock: a booker starting
            # at that instant uses LOCK_EX|LOCK_NB and exits minting
            # nothing if anything else holds it.
            self.assertFalse(os.path.exists(os.path.join(d, "booking.lock")))

    def test_own_open_fd_is_not_booking(self):
        with tempfile.TemporaryDirectory() as d:
            fd = os.open(os.path.join(d, "booking.lock"),
                         os.O_CREAT | os.O_RDWR, 0o600)
            try:
                self.assertFalse(co.booking_active(d))
            finally:
                os.close(fd)

    def test_holder_process_is_booking_until_it_exits(self):
        with tempfile.TemporaryDirectory() as d:
            lock = os.path.join(d, "booking.lock")
            holder = subprocess.Popen(
                [sys.executable, "-c",
                 "import fcntl,os,sys,time;"
                 "fd=os.open(sys.argv[1],os.O_CREAT|os.O_RDWR,0o600);"
                 "fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);"
                 "print('held',flush=True);time.sleep(30)", lock],
                stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(holder.stdout.readline().strip(), "held")
                self.assertTrue(co.booking_active(d))
            finally:
                holder.terminate()
                holder.wait(timeout=10)
            self.assertFalse(co.booking_active(d))


class CaptureDueYield(unittest.TestCase):
    def run_capture(self, booking_check):
        fetched, attempted, deferred = [], [], []

        def fake_fetch(eid):
            fetched.append(eid)
            return {}

        verdicts = [verdict("urgent-shipped", 4), verdict("later-shipped", 15)]
        fixtures = [fixture("urgent-shipped", 4), fixture("later-shipped", 15),
                    fixture("urgent-unshipped", 3)]
        co.capture_due(verdicts, NOW, fetch=fake_fetch, fixtures=fixtures,
                       attempted_out=attempted, booking_check=booking_check,
                       deferred_out=deferred)
        return fetched, attempted, deferred

    def test_booking_active_defers_all_but_urgent_shipped(self):
        fetched, attempted, deferred = self.run_capture(lambda: True)
        self.assertEqual(fetched, ["urgent-shipped"])
        self.assertEqual(attempted, ["urgent-shipped"])
        self.assertEqual(sorted(deferred),
                         ["later-shipped", "urgent-unshipped"])

    def test_no_booking_fetches_everything(self):
        fetched, _a, deferred = self.run_capture(lambda: False)
        self.assertEqual(sorted(fetched),
                         ["later-shipped", "urgent-shipped", "urgent-unshipped"])
        self.assertEqual(deferred, [])

    def test_booking_starting_mid_tick_stops_later_fetches(self):
        # Shipped first, most urgent first: urgent-shipped, later-shipped,
        # then unshipped. Booking starts after the first fetch.
        state = iter([False, True, True])
        fetched, _a, deferred = self.run_capture(lambda: next(state))
        self.assertEqual(fetched, ["urgent-shipped"])
        self.assertEqual(sorted(deferred),
                         ["later-shipped", "urgent-unshipped"])

    def test_default_no_booking_check_keeps_old_behaviour(self):
        fetched = []
        co.capture_due([verdict("a", 10)], NOW,
                       fetch=lambda eid: fetched.append(eid) or {})
        self.assertEqual(fetched, ["a"])


class SnapshotYield(unittest.TestCase):
    def test_booking_active_defers_whole_t30_tick(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump([verdict("a", 30), verdict("b", 28)], f)
            fetched, summary = [], {}
            _doc, n_att, _n, _abs = snap.run(
                d, os.path.join(d, "verdicts.json"), [], NOW, 25, 35,
                fetch=lambda eid: fetched.append(eid) or {},
                tick_summary=summary, booking_check=lambda: True)
            self.assertEqual(fetched, [])
            self.assertEqual(n_att, 0)
            self.assertEqual(summary["attempted_events"], 0)
            self.assertEqual(sorted(summary["deferred_booking_event_ids"]),
                             ["a", "b"])
            self.assertEqual(sorted(summary["missed_event_ids"]), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
