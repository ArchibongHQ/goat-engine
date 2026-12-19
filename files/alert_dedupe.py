#!/usr/bin/env python3
"""One alert per problem per day, plus one healed note.

GOAT v2 Phase 1 slice 4, decision D17A. The store is an
append only JSONL file with a hash chain (decision D30A).
A corrupt store is a named fault. It is never treated as a
fresh start, because a fresh start would resend old alerts.

An alert counts as sent only when a receipt is recorded
(decision D34A). Secret values never enter this module.
Callers pass a problem name and a receipt id only.
"""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))


class AlertFault(RuntimeError):
    """Named fault. Callers stop and report, never guess."""


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def record_hash(record):
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


class AppendHashStore:
    """Append only JSONL records, each chained to the last."""

    def __init__(self, path):
        self.path = path

    def records(self):
        if not os.path.exists(self.path):
            return []
        out = []
        prev = ""
        with open(self.path, encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError as exc:
                    raise AlertFault(
                        "corrupt store %s line %d: %s"
                        % (self.path, lineno, exc))
                if not isinstance(rec, dict) or "hash" not in rec:
                    raise AlertFault(
                        "corrupt store %s line %d: no hash"
                        % (self.path, lineno))
                if rec.get("prev_hash", "") != prev:
                    raise AlertFault(
                        "corrupt store %s line %d: chain broken"
                        % (self.path, lineno))
                if record_hash(rec) != rec["hash"]:
                    raise AlertFault(
                        "corrupt store %s line %d: hash mismatch"
                        % (self.path, lineno))
                prev = rec["hash"]
                out.append(rec)
        return out

    def append(self, record):
        existing = self.records()
        rec = dict(record)
        rec["prev_hash"] = existing[-1]["hash"] if existing else ""
        rec.setdefault("at_wat", datetime.now(WAT).isoformat())
        rec["hash"] = record_hash(rec)
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(_canonical(rec) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        return rec


class AlertDedupe:
    """Decide send or suppress for one problem on one date."""

    def __init__(self, store_path):
        self.store = AppendHashStore(store_path)

    def decide(self, date, problem, status):
        if status not in ("alert", "healed"):
            raise AlertFault("unknown alert status: %r" % (status,))
        if not date or not problem:
            raise AlertFault("alert needs a date and a problem name")
        records = self.store.records()
        same = [r for r in records
                if r.get("date") == date and r.get("problem") == problem]
        prior_alert = any(r.get("kind") == "alert" for r in same)
        prior_healed = any(r.get("kind") == "healed" for r in same)
        repeats = sum(1 for r in same if r.get("kind") == "repeat")
        if status == "alert" and prior_alert:
            self.store.append({"kind": "repeat", "date": date,
                               "problem": problem})
            return {"action": "suppress", "date": date,
                    "problem": problem, "repeat_count": repeats + 1}
        if status == "healed" and (prior_healed or not prior_alert):
            return {"action": "suppress", "date": date,
                    "problem": problem, "repeat_count": repeats}
        rec = self.store.append({"kind": status, "date": date,
                                 "problem": problem, "sent": False})
        return {"action": "send", "date": date, "problem": problem,
                "id": rec["hash"], "repeat_count": repeats}

    def mark_sent(self, alert_id, receipt):
        if not receipt:
            raise AlertFault(
                "alert counts as sent only on receipt (D34A)")
        records = self.store.records()
        if not any(r.get("hash") == alert_id for r in records):
            raise AlertFault("unknown alert id: %r" % (alert_id,))
        return self.store.append({"kind": "receipt",
                                  "alert_id": alert_id,
                                  "receipt": str(receipt)})

    def is_sent(self, alert_id):
        return any(r.get("kind") == "receipt"
                   and r.get("alert_id") == alert_id
                   for r in self.store.records())
