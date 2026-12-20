#!/usr/bin/env python3
"""Servy safety A live wiring drills.

Scoring date guard, live fair price arm, coverage manifest
header, heartbeat delivered withheld missing with rerun
claimed once through the worker sequencer. Seeded faults
only. No secret, no booking, no stake.
Run: python3 -m pytest files/tests/test_servy_safety_a_live.py
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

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


def test_scoring_caller_refuses_wrong_date_no_artifact():
    run_dir = tempfile.mkdtemp()
    write_json(os.path.join(run_dir, "manifest.json"),
               {"run_date": "2026-12-19"})
    write_json(os.path.join(run_dir, "verdicts.json"), [])
    out = run_cli("scoring_caller.py", "--date", "2026-12-20",
                  "--run-dir", run_dir)
    assert out.returncode == 1
    assert not os.path.exists(
        os.path.join(run_dir, "scoring_artifact.json"))


def test_fair_price_arm_is_live_and_published_nightly():
    from fair_price_arm import log_arm_rows, nightly_report
    rows = [{"date": "2026-12-19", "market": "Over/Under",
             "specifier": "2.5", "outcome_name": "Over",
             "live_prob": 0.6, "model_prob": 0.62,
             "blend_prob": 0.61, "fair_odds": 1.8, "outcome": 1}]
    logged = log_arm_rows(rows)
    assert logged[0]["live"] is True
    assert logged[0]["mode"] == "live_scored_arm"
    assert logged[0]["publish"] == "nightly"
    report = nightly_report(rows)
    assert report["live"] is True
    assert report["arms"]["fair_price"]["n"] == 1


def test_coverage_manifest_header_names_dead_and_stale():
    folder = tempfile.mkdtemp()
    now = datetime.now(timezone(timedelta(hours=1))).isoformat()
    sources = write_json(os.path.join(folder, "sources.json"), [
        {"name": "odds", "rows": 10, "fixtures_covered": 10,
         "fetched_at": now},
        {"name": "weather_feed", "rows": 0, "fixtures_covered": 0,
         "fetched_at": now}])
    out_path = os.path.join(folder, "coverage_manifest.json")
    out = run_cli("coverage_manifest.py", "--sources", sources,
                  "--fixtures-total", "10", "--out", out_path)
    assert out.returncode == 2
    assert "dead source: weather_feed" in out.stdout
    manifest = json.load(open(out_path))
    assert manifest["header"] in out.stdout


def heartbeat_args(folder, arrival):
    return ("heartbeat_arrival.py", "--date", "2026-12-20",
            "--expected-hash", "abc", "--arrival", arrival,
            "--state", os.path.join(folder, "arrival.jsonl"),
            "--alert-store", os.path.join(folder, "alerts.jsonl"),
            "--rerun-state-dir", os.path.join(folder, "servy"))


def test_heartbeat_delivered_withheld_missing_rerun_once():
    folder = tempfile.mkdtemp()
    delivered = write_json(os.path.join(folder, "a.json"),
                           {"date": "2026-12-20", "hash": "abc"})
    out = run_cli(*heartbeat_args(folder, delivered))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout)["verdict"] == "delivered"

    folder = tempfile.mkdtemp()
    mismatch = write_json(os.path.join(folder, "a.json"),
                          {"date": "2026-12-20", "hash": "other"})
    out = run_cli(*heartbeat_args(folder, mismatch))
    assert out.returncode == 2
    assert json.loads(out.stdout)["verdict"] == "withheld"

    folder = tempfile.mkdtemp()
    missing = write_json(os.path.join(folder, "a.json"), {})
    first = run_cli(*heartbeat_args(folder, missing))
    assert first.returncode == 3, first.stderr
    assert json.loads(first.stdout)["rerun_claimed"] is True
    second = run_cli(*heartbeat_args(folder, missing))
    assert second.returncode == 2
    assert json.loads(second.stdout)["rerun_claimed"] is False


def test_cron_wiring_names_live_commands():
    root = os.path.join(FILES, "..")
    checks = {
        "crons/daily/daily-oracle-pipeline__daily@01:00:00.md":
            "coverage_manifest.py",
        "crons/daily/daily-oracle-morning-scoring__daily@06:45:00.md":
            "scoring_caller.py",
        "crons/daily/daily-oracle-nightly-scorecard__daily@23:59:00.md":
            "fair_price_arm.py",
    }
    for rel, needle in checks.items():
        text = open(os.path.join(root, rel), encoding="utf-8").read()
        assert needle in text, rel
    pipeline = open(os.path.join(
        root, "crons/daily/daily-oracle-pipeline__daily@01:00:00.md"),
        encoding="utf-8").read()
    assert "heartbeat_arrival.py" in pipeline
    assert "--rerun-state-dir" in pipeline
