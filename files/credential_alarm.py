#!/usr/bin/env python3
"""Credential alarm (GOAT v2 Phase 1 slice 5).

A revoked or expired credential on one channel alarms through
another channel, naming the channel and the fault class only.
Secret values never enter code, files, logs or alerts. An alarm
counts as sent only on a delivery receipt. A failed send stays
unsent and tries the next channel. No silent fallback to health.
"""
import os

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
    if not dedupe.should_send(run_date, problem):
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
