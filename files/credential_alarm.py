#!/usr/bin/env python3
"""Credential alarm (GOAT v2 Phase 1 slice 5).

A revoked or expired credential on one channel alarms through
another channel, naming the channel and the fault class only.
Secret values never enter code, files, logs or alerts. An alarm
counts as sent only on a delivery receipt. A failed send stays
unsent and tries the next channel. No silent fallback to health.
"""
import argparse
import json
import os
import sys

from worker_sequencer import AlertDedupe, atomic_write_json, now_wat

FAULT_CLASSES = ("revoked", "expired", "missing", "rejected",
                 "rate_limited", "unknown")
FORBIDDEN_KEYS = ("value", "token", "secret", "password", "key",
                  "credential_value", "bearer", "cookie")


def _reject_secret_fields(record):
    for field in record:
        lowered = field.lower()
        if any(bad in lowered for bad in FORBIDDEN_KEYS) and \
                lowered not in ("credential_name",):
            raise ValueError(
                "field %s may carry a secret value; names and fault "
                "classes only" % field)


def alarm_message(channel, fault_class, run_date):
    if fault_class not in FAULT_CLASSES:
        raise ValueError("unknown fault class %s" % fault_class)
    return ("Credential alarm %s WAT: channel %s, fault %s. "
            "Heartbeat continues on the other channel. "
            "No secret value is included."
            % (run_date, channel, fault_class))


def raise_alarm(failed_channel, fault_class, channels, senders,
                state_dir, run_date, heartbeat_sender=None):
    """senders: channel -> callable(message) -> receipt or None.

    The failed channel is never used for its own alarm. Returns a
    record with sent True only when a receipt came back.
    """
    _reject_secret_fields({"channel": failed_channel,
                           "fault_class": fault_class})
    message = alarm_message(failed_channel, fault_class, run_date)
    dedupe = AlertDedupe(state_dir)
    problem = "credential:%s:%s" % (failed_channel, fault_class)
    if not dedupe.peek(run_date, problem):
        return {"sent": False, "reason": "duplicate alarm suppressed",
                "channel": failed_channel, "fault_class": fault_class}
    tried = []
    for channel in channels:
        if channel == failed_channel:
            continue
        sender = senders.get(channel)
        if sender is None:
            continue
        tried.append(channel)
        try:
            receipt = sender(message)
        except Exception:
            receipt = None
        if receipt:
            heartbeat_ok = None
            if heartbeat_sender is not None:
                try:
                    heartbeat_ok = bool(heartbeat_sender(
                        "Heartbeat %s WAT: credential fault on %s, "
                        "alarm delivered via %s"
                        % (run_date, failed_channel, channel)))
                except Exception:
                    heartbeat_ok = False
            dedupe.mark_sent(run_date, problem)
            record = {"sent": True, "via": channel, "receipt": receipt,
                      "channel": failed_channel,
                      "fault_class": fault_class,
                      "heartbeat_sent": heartbeat_ok,
                      "written_wat": now_wat().isoformat()}
            atomic_write_json(os.path.join(
                state_dir, "credential-alarm-%s.json" % run_date), record)
            return record
    # Every other channel failed: unsent, named, never called healthy.
    return {"sent": False, "reason": "no channel delivered a receipt",
            "tried": tried, "channel": failed_channel,
            "fault_class": fault_class, "verdict": "withheld"}


def main(argv=None):
    """Live CLI for the cron agent.

    Prints the alarm for the other channel and records it as
    pending. It counts as sent only when the agent comes back
    with a delivery receipt through --record-receipt. No secret
    value is accepted or printed. Exit 2 means not yet sent.
    """
    ap = argparse.ArgumentParser(description="Credential alarm, live")
    ap.add_argument("--failed-channel", required=True)
    ap.add_argument("--fault-class", required=True,
                    choices=FAULT_CLASSES)
    ap.add_argument("--run-date", required=True)
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--record-receipt",
                    help="receipt id from the other channel")
    ap.add_argument("--via", help="channel that delivered")
    args = ap.parse_args(argv)
    if args.via and args.via == args.failed_channel:
        print("alarm must use another channel", file=sys.stderr)
        return 2
    message = alarm_message(args.failed_channel, args.fault_class,
                            args.run_date)
    from worker_sequencer import AlertDedupe
    dedupe = AlertDedupe(args.state_dir)
    problem = "credential:%s:%s" % (args.failed_channel,
                                    args.fault_class)
    if args.record_receipt:
        if not args.via:
            print("--via is required with --record-receipt",
                  file=sys.stderr)
            return 2
        dedupe.mark_sent(args.run_date, problem)
        record = {"sent": True, "via": args.via,
                  "receipt": args.record_receipt,
                  "channel": args.failed_channel,
                  "fault_class": args.fault_class,
                  "written_wat": now_wat().isoformat()}
        atomic_write_json(os.path.join(
            args.state_dir,
            "credential-alarm-%s.json" % args.run_date), record)
        print(json.dumps(record, sort_keys=True))
        return 0
    if not dedupe.peek(args.run_date, problem):
        print(json.dumps({"sent": False,
                          "reason": "duplicate alarm suppressed"}))
        return 0
    pending = {"sent": False, "verdict": "withheld",
               "channel": args.failed_channel,
               "fault_class": args.fault_class,
               "message": message,
               "written_wat": now_wat().isoformat()}
    atomic_write_json(os.path.join(
        args.state_dir,
        "credential-alarm-pending-%s.json" % args.run_date), pending)
    print(json.dumps(pending, sort_keys=True))
    return 2


if __name__ == "__main__":
    sys.exit(main())
