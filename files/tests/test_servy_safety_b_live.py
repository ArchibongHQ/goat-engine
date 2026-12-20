#!/usr/bin/env python3
"""Servy safety B live wiring drills.

Gate before booking, lock token, heartbeat verdicts, rerun
once, credential alarm receipt rule, settlement write once
through the CLI, closing sweep state through the CLI.
Seeded faults only. No secret, no booking, no stake.
Run: python3 -m pytest files/tests/test_servy_safety_b_live.py
"""
import json
import os
import subprocess
import sys
import tempfile

FILES = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, FILES)


def run_cli(script, *args):
    return subprocess.run(
        [sys.executable, os.path.join(FILES, script)] + list(args),
        capture_output=True, text=True, timeout=60)


def write_json(path, doc):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    return path


def test_gate_missing_qc_withholds_and_booking_refused():
    state = tempfile.mkdtemp()
    out = run_cli("worker_sequencer.py", "gate", "--state-dir", state,
                  "--run-date", "2026-12-20",
                  "--qc-path", os.path.join(state, "nope.json"))
    assert out.returncode == 4
    hb = json.load(open(os.path.join(state, "heartbeat.json")))
    assert hb["verdict"] == "withheld"
    out = run_cli("worker_sequencer.py", "require-gate",
                  "--state-dir", state, "--run-date", "2026-12-20")
    assert out.returncode == 4


def test_gate_pass_receipt_then_qc_change_refuses_booking():
    state = tempfile.mkdtemp()
    qc = write_json(os.path.join(state, "qc.json"), {"status": "pass"})
    out = run_cli("worker_sequencer.py", "gate", "--state-dir", state,
                  "--run-date", "2026-12-20", "--qc-path", qc)
    assert out.returncode == 0, out.stderr
    out = run_cli("worker_sequencer.py", "require-gate",
                  "--state-dir", state, "--run-date", "2026-12-20")
    assert out.returncode == 0
    write_json(qc, {"status": "pass", "edited": True})
    out = run_cli("worker_sequencer.py", "require-gate",
                  "--state-dir", state, "--run-date", "2026-12-20")
    assert out.returncode == 4


def test_lock_token_release_and_duplicate_refused():
    state = tempfile.mkdtemp()
    first = run_cli("worker_sequencer.py", "acquire",
                    "--state-dir", state, "--run-date", "2026-12-20")
    assert first.returncode == 0, first.stderr
    token = json.loads(first.stdout)["owner"]
    second = run_cli("worker_sequencer.py", "acquire",
                     "--state-dir", state, "--run-date", "2026-12-20")
    assert second.returncode == 3
    wrong = run_cli("worker_sequencer.py", "release",
                    "--state-dir", state, "--run-date", "2026-12-20",
                    "--token", "wrong")
    assert wrong.returncode == 3
    done = run_cli("worker_sequencer.py", "release",
                   "--state-dir", state, "--run-date", "2026-12-20",
                   "--token", token)
    assert done.returncode == 0


def test_verdicts_and_rerun_once():
    state = tempfile.mkdtemp()
    out = run_cli("worker_sequencer.py", "verdict",
                  "--state-dir", state, "--run-date", "2026-12-20",
                  "--ledger-receipt-hash", "abc",
                  "--board-hash", "abc")
    assert out.returncode == 0
    assert json.loads(out.stdout)["verdict"] == "delivered"
    out = run_cli("worker_sequencer.py", "verdict",
                  "--state-dir", state, "--run-date", "2026-12-20",
                  "--ledger-receipt-hash", "sent",
                  "--board-hash", "abc")
    assert out.returncode == 2
    assert json.loads(out.stdout)["verdict"] == "missing"
    out = run_cli("worker_sequencer.py", "verdict",
                  "--state-dir", state, "--run-date", "2026-12-20",
                  "--withheld-delivered")
    assert json.loads(out.stdout)["verdict"] == "withheld"
    one = run_cli("worker_sequencer.py", "rerun-claim",
                  "--state-dir", state, "--run-date", "2026-12-20")
    two = run_cli("worker_sequencer.py", "rerun-claim",
                  "--state-dir", state, "--run-date", "2026-12-20")
    assert one.returncode == 0 and two.returncode == 2


def test_credential_alarm_sent_only_on_receipt_and_retryable():
    from credential_alarm import raise_alarm
    state = tempfile.mkdtemp()
    failed = raise_alarm("telegram", "revoked", ["whatsapp"],
                         {"whatsapp": lambda m: None},
                         state, "2026-12-20")
    assert failed["sent"] is False
    # A failed send must not suppress the retry.
    retried = raise_alarm("telegram", "revoked", ["whatsapp"],
                          {"whatsapp": lambda m: "receipt-9"},
                          state, "2026-12-20")
    assert retried["sent"] is True
    out = run_cli("credential_alarm.py", "--failed-channel",
                  "whatsapp", "--fault-class", "expired",
                  "--run-date", "2026-12-20", "--state-dir", state)
    assert out.returncode == 2
    assert "expired" in out.stdout
    out = run_cli("credential_alarm.py", "--failed-channel",
                  "whatsapp", "--fault-class", "expired",
                  "--run-date", "2026-12-20", "--state-dir", state,
                  "--record-receipt", "r1", "--via", "telegram")
    assert out.returncode == 0
    assert json.loads(out.stdout)["sent"] is True


def test_settlement_cli_write_once_and_retry_undecided():
    folder = tempfile.mkdtemp()
    legs = write_json(os.path.join(folder, "legs.json"), [
        {"fixture_id": "f1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over", "status": "won",
         "family": "goals"},
        {"fixture_id": "f2", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over",
         "status": "postponed", "family": "goals"}])
    store = os.path.join(folder, "store.json")
    out = run_cli("settlement_slot.py", "--legs", legs,
                  "--store", store, "--run-date", "2026-12-20")
    assert out.returncode == 0, out.stderr
    assert "settled=1" in out.stdout
    legs2 = write_json(os.path.join(folder, "legs2.json"), [
        {"fixture_id": "f1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over", "status": "lost",
         "family": "goals"},
        {"fixture_id": "f2", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over", "status": "won",
         "family": "goals"}])
    out = run_cli("settlement_slot.py", "--legs", legs2,
                  "--store", store, "--run-date", "2026-12-20",
                  "--retry")
    assert out.returncode == 0, out.stderr
    saved = json.load(open(store))
    assert saved["f1|Over/Under|2.5|Over"]["grade"] == "won"
    assert saved["f2|Over/Under|2.5|Over"]["grade"] == "won"


def test_closing_sweep_cli_restart_safe_and_alarm():
    folder = tempfile.mkdtemp()
    fixtures = write_json(os.path.join(folder, "fixtures.json"), [
        {"fixture_id": "f1",
         "kickoff": "2026-12-20T12:30:00+01:00"},
        {"fixture_id": "f2",
         "kickoff": "2026-12-20T12:30:00+01:00"}])
    captured = write_json(os.path.join(folder, "captured.json"),
                          ["f1"])
    state = os.path.join(folder, "state.json")
    out = run_cli("closing_sweep_state.py", "--fixtures", fixtures,
                  "--captured", captured, "--state", state,
                  "--now", "2026-12-20T12:00:00+01:00")
    assert out.returncode == 0, out.stderr
    doc = json.loads(out.stdout)
    assert doc["due_after_restart"] == ["f2"]
    # Window passes with f2 uncaptured: named miss, alarm exit 2.
    out = run_cli("closing_sweep_state.py", "--fixtures", fixtures,
                  "--captured", captured, "--state", state,
                  "--now", "2026-12-20T12:20:00+01:00")
    assert out.returncode == 2
    doc = json.loads(out.stdout)
    assert doc["coverage"]["alarm"] is True
    assert "f2" in doc["coverage"]["missed"]


def test_cron_wiring_names_live_commands():
    root = os.path.join(FILES, "..")
    checks = {
        "crons/daily/daily-oracle-pipeline__daily@01:00:00.md":
            "worker_sequencer.py acquire",
        "crons/daily/daily-oracle-nightly-scorecard__daily@23:59:00.md":
            "settlement_slot.py",
        "crons/minutely/goat-closing-sweep-t20__interval@5m.md":
            "closing_sweep_state.py",
        "crons/daily/goat-pipeline-health-check__daily@06:05:00.md":
            "rerun-claim",
    }
    for rel, needle in checks.items():
        text = open(os.path.join(root, rel), encoding="utf-8").read()
        assert needle in text, rel
        assert "no shadow" in text, rel
