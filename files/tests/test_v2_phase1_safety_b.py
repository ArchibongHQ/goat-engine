#!/usr/bin/env python3
"""GOAT v2 Phase 1 slices 5 to 8 drills.

Credential alarm, settlement write once, closing sweep restart,
worker sequencer locks, atomic heartbeat, bounded restart, gate
before booking. Seeded faults only, no live secret, no booking.
Run: python3 -m pytest files/tests/test_v2_phase1_safety_b.py
"""
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from closing_sweep_state import ClosingSweep
from credential_alarm import alarm_message, raise_alarm
from settlement_slot import SettlementStore, slot_due
from worker_sequencer import (
    BACKOFF_SECONDS, BoundedRestart, CorruptState, LockHeld, RerunGuard,
    RunLock, Step, heartbeat_verdict, order_steps, read_json, run_chain,
    startup_dump, update_json_locked, EXIT_LOCK_HELD, EXIT_WITHHELD)

WAT = timezone(timedelta(hours=1))


def tmp():
    return tempfile.mkdtemp()


# Slice 8: sequencer

def test_gate_failure_mints_zero_and_withholds():
    minted = []
    steps = [Step("gate", lambda: 1, delivery_path=True),
             Step("book", lambda: minted.append(1) or 0,
                  depends_on=("gate",), idempotent=False)]
    code, hb = run_chain(steps, tmp(), "2026-12-19")
    assert code == EXIT_WITHHELD
    assert hb["verdict"] == "withheld"
    assert minted == []


def test_book_without_gate_is_refused():
    try:
        order_steps([Step("book", lambda: 0)])
        assert False, "book without gate must refuse"
    except ValueError:
        pass


def test_missing_qc_withholds():
    code, hb = run_chain([Step("gate", lambda: 0)], tmp(),
                         "2026-12-19", qc_path="/nonexistent/qc.json")
    assert code == EXIT_WITHHELD and "WITHHELD" in hb["fault"]


def test_duplicate_lock_blocks_second_run():
    folder = tmp()
    first = RunLock(folder, "2026-12-19")
    first.acquire()
    try:
        RunLock(folder, "2026-12-19").acquire()
        assert False
    except LockHeld:
        pass
    # Release by a non-owner does nothing.
    assert RunLock(folder, "2026-12-19").release() is False
    assert first.release() is True


def test_expired_lease_takeover_records_owner():
    folder = tmp()
    past = datetime(2026, 12, 19, 1, 0, tzinfo=WAT)
    old = RunLock(folder, "2026-12-19", lease_seconds=60, now=past)
    old.acquire()
    later = past + timedelta(minutes=30)
    new = RunLock(folder, "2026-12-19", now=later)
    payload = new.acquire()
    assert payload["took_over_from"] == old.token


def test_corrupt_state_is_named_fault_not_fresh_start():
    folder = tmp()
    with open(os.path.join(folder, "run-state.json"), "w") as fh:
        fh.write("{not json")
    code, hb = run_chain([Step("gate", lambda: 0)], folder, "2026-12-19")
    assert code != 0 and hb["verdict"] == "withheld"
    assert "corrupt" in hb["fault"]


def test_atomic_locked_update_keeps_keys():
    path = os.path.join(tmp(), "heartbeat.json")
    update_json_locked(path, lambda d: {**d, "poll": "ok"})
    update_json_locked(path, lambda d: {**d, "send": "ok"})
    assert read_json(path) == {"poll": "ok", "send": "ok"}


def test_bounded_restart_stops_at_cap_and_pages():
    policy = BoundedRestart()
    delays = []
    for i in range(5):
        out = policy.record_crash(i * 60)
        assert out["action"] == "restart"
        delays.append(out["delay_seconds"])
    assert delays == list(BACKOFF_SECONDS)
    out = policy.record_crash(400)
    assert out["action"] == "stop" and out["page"] is True
    # A clean 30 minute run resets the count.
    out = policy.record_crash(5000, clean_run_seconds=1800)
    assert out["action"] == "restart" and out["delay_seconds"] == 5


def test_rerun_once_only():
    guard = RerunGuard(tmp())
    assert guard.claim("2026-12-19") is True
    assert guard.claim("2026-12-19") is False


def test_heartbeat_verdict_needs_receipt_hash():
    assert heartbeat_verdict("abc", "abc", False) == "delivered"
    assert heartbeat_verdict(None, "abc", False) == "missing"
    assert heartbeat_verdict("sent", "abc", False) == "missing"
    assert heartbeat_verdict(None, "abc", True) == "withheld"


def test_stale_build_refuses_and_dump_has_hash():
    steps = [Step("gate", lambda: 0)]
    dump = startup_dump({"timezone": "Africa/Lagos"}, steps, "h1", "h1")
    assert dump["config_hash"] and dump["steps"] == ["gate"]
    try:
        startup_dump({}, steps, "old", "new")
        assert False
    except CorruptState:
        pass


def test_non_idempotent_step_not_repeated_without_ledger_proof():
    folder = tmp()
    calls = []
    steps = [Step("gate", lambda: 0),
             Step("book", lambda: calls.append(1) or 1,
                  depends_on=("gate",), idempotent=False)]
    run_chain(steps, folder, "2026-12-19")
    code, hb = run_chain(steps, folder, "2026-12-19",
                         ledger_codes_minted=None)
    assert code == EXIT_WITHHELD and len(calls) == 1


def test_unknown_flag_fails_loudly():
    here = os.path.dirname(os.path.abspath(__file__))
    out = subprocess.run(
        [sys.executable, os.path.join(here, "..", "worker_sequencer.py"),
         "--state-dir", tmp(), "--run-date", "2026-12-19", "--bogus"],
        capture_output=True, text=True)
    assert out.returncode != 0


def test_supervisor_has_no_unbounded_loop():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "..", "scripts",
                        "localhost-supervisor.sh")
    with open(path) as fh:
        text = fh.read()
    assert "while true" not in text
    assert "RESTART_CAP=5" in text and "PAGE" in text


# Slice 5: credential alarm

def test_credential_alarm_uses_other_channel_no_secret():
    folder = tmp()
    sent = {}
    record = raise_alarm(
        "telegram", "revoked", ["telegram", "whatsapp"],
        {"telegram": lambda m: "should-not-be-used",
         "whatsapp": lambda m: sent.setdefault("m", m) or "receipt-1"},
        folder, "2026-12-19",
        heartbeat_sender=lambda m: "hb-receipt")
    assert record["sent"] is True and record["via"] == "whatsapp"
    assert record["heartbeat_sent"] is True
    assert "telegram" in sent["m"] and "revoked" in sent["m"]


def test_credential_alarm_unsent_when_no_receipt():
    record = raise_alarm(
        "telegram", "expired", ["telegram", "whatsapp"],
        {"whatsapp": lambda m: None}, tmp(), "2026-12-19")
    assert record["sent"] is False
    assert record["verdict"] == "withheld"


def test_credential_alarm_dedupes():
    folder = tmp()
    senders = {"whatsapp": lambda m: "r"}
    first = raise_alarm("telegram", "revoked", ["whatsapp"], senders,
                        folder, "2026-12-19")
    second = raise_alarm("telegram", "revoked", ["whatsapp"], senders,
                         folder, "2026-12-19")
    assert first["sent"] is True and second["sent"] is False


# Slice 6: settlement slot

def leg(fid, status, family="goals"):
    return {"fixture_id": fid, "market": "Over/Under", "specifier": "2.5",
            "outcome": "Over", "status": status, "family": family}


def test_settlement_write_once_second_grade_refused():
    store = SettlementStore(os.path.join(tmp(), "settlement.json"))
    out = store.settle([leg("f1", "won")], "2026-12-19")
    assert out["breakdown"]["goals"]["settled"] == 1
    out = store.settle([leg("f1", "lost")], "2026-12-20")
    assert out["refused_second_grade"]
    assert store._load()["f1|Over/Under|2.5|Over"]["grade"] == "won"


def test_settlement_retry_undecided_only_and_policy():
    store = SettlementStore(os.path.join(tmp(), "settlement.json"))
    out = store.settle([leg("f1", "won"), leg("f2", "postponed"),
                        leg("f3", "abandoned"), leg("f4", "void")],
                       "2026-12-19")
    b = out["breakdown"]["goals"]
    assert b["settled"] == 3 and b["not_gradeable"] == 3
    assert "settlement breakdown" in out["line"]
    out = store.retry_undecided(
        [leg("f1", "lost"), leg("f2", "lost")], "2026-12-20")
    assert out["breakdown"]["goals"]["settled"] == 1
    assert store._load()["f2|Over/Under|2.5|Over"]["grade"] == "lost"


def test_settlement_slot_time():
    moment = datetime(2026, 12, 19, 23, 59, tzinfo=WAT)
    assert slot_due(moment, "2026-12-18") is True
    assert slot_due(moment, "2026-12-19") is False


# Slice 7: closing sweep

def fixture(fid, minutes, now):
    return {"fixture_id": fid, "kickoff": now + timedelta(minutes=minutes)}


def test_closing_sweep_restart_due_set_same_and_dedupe():
    now = datetime(2026, 12, 19, 14, 32, tzinfo=WAT)
    fixtures = [fixture("a", 28, now), fixture("b", 30, now),
                fixture("c", 90, now)]
    path = os.path.join(tmp(), "closing.json")
    sweep = ClosingSweep(path)
    assert sweep.due_after_restart(fixtures, now) == ["a", "b"]
    calls = []
    sweep.tick(fixtures, now,
               lambda f: calls.append(f["fixture_id"]) or 1.90)
    # Duplicate tick captures nothing twice. Restart sees same state.
    again = ClosingSweep(path)
    assert again.due_after_restart(fixtures, now) == []
    again.tick(fixtures, now,
               lambda f: calls.append(f["fixture_id"]) or 1.90)
    assert calls == ["a", "b"]


def test_closing_coverage_alarm_and_missed_reason():
    now = datetime(2026, 12, 19, 14, 32, tzinfo=WAT)
    fixtures = [fixture("a", 28, now), fixture("b", 10, now)]
    sweep = ClosingSweep(os.path.join(tmp(), "closing.json"))
    sweep.tick(fixtures, now, lambda f: None)
    cov = sweep.coverage(fixtures)
    assert cov["alarm"] is True
    assert "a" in cov["missed"] and "b" in cov["missed"]
