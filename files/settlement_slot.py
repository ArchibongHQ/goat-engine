#!/usr/bin/env python3
"""Settlement slot (GOAT v2 Phase 1 slice 6).

23:59 WAT write once, 00:09 WAT retry for undecided legs only.
A second grade for a decided leg is refused, never overwritten.
Policy: void, postponed and abandoned legs are not gradeable as
win or loss. Postponed stays undecided for the retry while its
fixture may still be played; void and abandoned close as void.
Every run prints settled, skipped, not gradeable, by family.
"""
import argparse
import json
import os
import sys
from datetime import time

from worker_sequencer import atomic_write_json, read_json

SLOT_TIME = time(23, 59)
RETRY_TIME = time(0, 9)
DECIDED = ("won", "lost", "void")
NOT_GRADEABLE = ("void", "postponed", "abandoned")


def leg_identity(leg):
    """Booking identity: exact market name, specifier, outcome."""
    return (leg["fixture_id"], leg["market"], leg.get("specifier", ""),
            leg["outcome"])


def grade_for(status):
    if status in ("won", "lost"):
        return status
    if status in ("void", "abandoned"):
        return "void"
    if status == "postponed":
        return None  # undecided, retry may still settle it
    if status in ("pending", "undecided", None):
        return None
    raise ValueError("unknown leg status %s" % status)


class SettlementStore:
    """Append only, write once per decided leg identity."""

    def __init__(self, path):
        self.path = path

    def _load(self):
        return read_json(self.path, {})

    def settle(self, legs, run_date):
        store = self._load()
        breakdown = {}
        refused = []
        for leg in legs:
            family = leg.get("family", "unknown")
            bucket = breakdown.setdefault(
                family, {"settled": 0, "skipped": 0, "not_gradeable": 0})
            key = "|".join(str(p) for p in leg_identity(leg))
            grade = grade_for(leg.get("status"))
            if key in store:
                refused.append(key)
                bucket["skipped"] += 1
                continue
            if grade is None:
                bucket["skipped"] += 1
                if leg.get("status") in NOT_GRADEABLE:
                    bucket["not_gradeable"] += 1
                continue
            store[key] = {"grade": grade, "family": family,
                          "run_date": run_date,
                          "status": leg.get("status")}
            bucket["settled"] += 1
            if leg.get("status") in NOT_GRADEABLE:
                bucket["not_gradeable"] += 1
        atomic_write_json(self.path, store)
        return {"breakdown": breakdown, "refused_second_grade": refused,
                "line": breakdown_line(breakdown)}

    def retry_undecided(self, legs, run_date):
        """00:09 retry: only legs with no stored grade are touched."""
        store = self._load()
        fresh = [leg for leg in legs
                 if "|".join(str(p) for p in leg_identity(leg))
                 not in store]
        return self.settle(fresh, run_date)


def breakdown_line(breakdown):
    parts = []
    for family in sorted(breakdown):
        b = breakdown[family]
        parts.append("%s settled=%d skipped=%d not_gradeable=%d"
                     % (family, b["settled"], b["skipped"],
                        b["not_gradeable"]))
    return "settlement breakdown: " + ("; ".join(parts) or "no legs")


def slot_due(moment_wat, last_run_date):
    """True at or after 23:59 WAT when today has not settled yet."""
    today = moment_wat.date().isoformat()
    return moment_wat.time() >= SLOT_TIME and last_run_date != today


def main(argv=None):
    """Live CLI. Write once per decided leg, retry undecided only."""
    ap = argparse.ArgumentParser(description="Settlement slot, live")
    ap.add_argument("--legs", required=True,
                    help="JSON list of legs with status")
    ap.add_argument("--store", required=True)
    ap.add_argument("--run-date", required=True)
    ap.add_argument("--retry", action="store_true",
                    help="00:09 WAT retry, undecided legs only")
    args = ap.parse_args(argv)
    try:
        with open(args.legs, encoding="utf-8") as fh:
            legs = json.load(fh)
        if isinstance(legs, dict):
            legs = legs.get("legs") or []
        store = SettlementStore(args.store)
        out = (store.retry_undecided(legs, args.run_date)
               if args.retry else store.settle(legs, args.run_date))
    except (OSError, ValueError, KeyError) as exc:
        print("settlement_slot: %s" % exc, file=sys.stderr)
        return 1
    print(out["line"])
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
