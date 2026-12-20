#!/usr/bin/env python3
"""Heartbeat arrival proof with rerun once and one alert.

GOAT v2 Phase 1 slice 4, decisions D17A and D34A. Sent
means received and hash matched on the surface the owner
reads. Verdicts are delivered, withheld or missing. A hash
mismatch is withheld, never delivered. A missing board
reruns once under a duplicate lock, then alerts once for
the day. It never reruns until delivered and never mints
a duplicate board: an already delivered hash is refused
a rerun outright.

The rerun callable is injected by the caller. In production
that callable is the worker sequencer entrypoint, never a
second private rerun route. The live CLI claims the one
rerun through the worker sequencer rerun guard and exits 3,
so the cron agent reruns the pipeline once under the run
lock, then checks arrival again. Attempts land in an append
hash ledger so both attempts stay visible (D30A).
"""
import argparse
import json
import os
import sys
import time

from alert_dedupe import AlertDedupe, AppendHashStore


class HeartbeatFault(RuntimeError):
    """Named fault. Callers stop and report, never guess."""


class HeartbeatArrival:
    def __init__(self, state_path, alert_store_path):
        self.ledger = AppendHashStore(state_path)
        self.alerts = AlertDedupe(alert_store_path)
        self.lock_path = state_path + ".rerun.lock"

    def attempts(self):
        return self.ledger.records()

    def _rerun_already_claimed(self, date, expected_hash):
        return any(r.get("kind") == "rerun"
                   and r.get("date") == date
                   and r.get("expected_hash") == expected_hash
                   for r in self.ledger.records())

    def _claim_rerun_lock(self, date, expected_hash):
        """One rerun claim per date and hash, across processes."""
        if self._rerun_already_claimed(date, expected_hash):
            return False
        folder = os.path.dirname(os.path.abspath(self.lock_path))
        os.makedirs(folder, exist_ok=True)
        try:
            fd = os.open(self.lock_path,
                         os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            # Another worker holds the claim. Check the ledger
            # again: a recorded rerun means this date is done.
            return False
        try:
            os.write(fd, ("%s %s pid=%d expires=%d" % (
                date, expected_hash, os.getpid(),
                int(time.time()) + 3600)).encode("utf-8"))
        finally:
            os.close(fd)
        try:
            if self._rerun_already_claimed(date, expected_hash):
                return False
            self.ledger.append({"kind": "rerun", "date": date,
                                "expected_hash": expected_hash})
            return True
        finally:
            try:
                os.unlink(self.lock_path)
            except OSError:
                pass

    @staticmethod
    def _verdict(arrival, date, expected_hash):
        if not arrival:
            return "missing"
        if arrival.get("date") != date:
            return "withheld"
        if arrival.get("hash") != expected_hash:
            return "withheld"
        if arrival.get("verdict") == "withheld":
            return "withheld"
        return "delivered"

    def check_and_rerun(self, date, expected_hash, arrival, rerun):
        if not date or not expected_hash:
            raise HeartbeatFault(
                "heartbeat needs a date and an expected hash")
        verdict = self._verdict(arrival(), date, expected_hash)
        self.ledger.append({"kind": "check_" + verdict, "date": date,
                            "expected_hash": expected_hash})
        if verdict == "delivered":
            healed = self.alerts.decide(date, "board_missing",
                                         "healed")
            return {"verdict": "delivered", "reruns": 0,
                    "alert": healed}
        if verdict == "withheld":
            alert = self.alerts.decide(date, "board_withheld",
                                        "alert")
            return {"verdict": "withheld", "reruns": 0,
                    "alert": alert}
        # Missing. Rerun once, then stop whatever happens.
        if not self._claim_rerun_lock(date, expected_hash):
            alert = self.alerts.decide(date, "board_missing", "alert")
            return {"verdict": "missing", "reruns": 0,
                    "alert": alert}
        try:
            rerun()
        except Exception as exc:  # rerun fault stays named
            self.ledger.append({"kind": "rerun_fault", "date": date,
                                "expected_hash": expected_hash,
                                "error": type(exc).__name__})
            alert = self.alerts.decide(date, "board_missing", "alert")
            return {"verdict": "missing", "reruns": 1,
                    "alert": alert}
        verdict = self._verdict(arrival(), date, expected_hash)
        self.ledger.append({"kind": "check_after_rerun_" + verdict,
                            "date": date,
                            "expected_hash": expected_hash})
        if verdict == "delivered":
            healed = self.alerts.decide(date, "board_missing",
                                         "healed")
            return {"verdict": "delivered", "reruns": 1,
                    "alert": healed}
        alert = self.alerts.decide(date, "board_missing", "alert")
        return {"verdict": verdict, "reruns": 1, "alert": alert}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Heartbeat arrival check, live")
    ap.add_argument("--date", required=True)
    ap.add_argument("--expected-hash", required=True)
    ap.add_argument("--arrival", required=True,
                    help="JSON file with date, hash, verdict")
    ap.add_argument("--state", required=True)
    ap.add_argument("--alert-store", required=True)
    ap.add_argument("--rerun-state-dir",
                    help="worker sequencer state dir. On a missing "
                         "board, claim the one rerun there and "
                         "exit 3 so the caller reruns once.")
    args = ap.parse_args(argv)
    try:
        with open(args.arrival, encoding="utf-8") as fh:
            arrival_doc = json.load(fh)
    except (OSError, ValueError) as exc:
        print("heartbeat_arrival: %s" % exc, file=sys.stderr)
        return 1
    hb = HeartbeatArrival(args.state, args.alert_store)
    if args.rerun_state_dir:
        verdict = hb._verdict(arrival_doc, args.date,
                              args.expected_hash)
        hb.ledger.append({"kind": "check_" + verdict,
                          "date": args.date,
                          "expected_hash": args.expected_hash})
        if verdict == "missing":
            from worker_sequencer import RerunGuard
            claimed = RerunGuard(args.rerun_state_dir).claim(
                args.date)
            if claimed:
                hb.ledger.append(
                    {"kind": "rerun", "date": args.date,
                     "expected_hash": args.expected_hash,
                     "via": "worker_sequencer"})
                print(json.dumps(
                    {"verdict": "missing", "rerun_claimed": True,
                     "action": "rerun pipeline once under the "
                               "run lock, then check again"},
                    sort_keys=True))
                return 3
            alert = hb.alerts.decide(args.date, "board_missing",
                                     "alert")
            print(json.dumps({"verdict": "missing",
                              "rerun_claimed": False,
                              "alert": alert}, sort_keys=True))
            return 2
        result = hb.check_and_rerun(
            args.date, args.expected_hash, lambda: arrival_doc,
            lambda: None)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["verdict"] == "delivered" else 2

    def no_rerun():
        raise HeartbeatFault(
            "no rerun state dir wired: pass --rerun-state-dir")

    result = hb.check_and_rerun(args.date, args.expected_hash,
                                lambda: arrival_doc, no_rerun)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["verdict"] == "delivered" else 2


if __name__ == "__main__":
    sys.exit(main())
