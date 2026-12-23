"""Slice AZ: Telegram headline pool parity with the report pool.

AX fixed build_report.headline_pool to positive gate proof only.
The Telegram builder kept the old rule (not explicitly ineligible),
so an unstamped watchlist pick could headline Strongest 5 on
Telegram while the report excluded it. Same shared helper now:
board_presentation.gate_pass, with build time so started and
stale-odds picks drop out too.
"""
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def _load(name):
    # Repo copies by path: other tests import the live builder
    # under its plain name, and a plain import here would reuse
    # that cached live module instead of the code under change.
    spec = importlib.util.spec_from_file_location(
        name + "_az_repo", os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


br = _load("build_report")
bcm = _load("build_telegram_codes_message")

NOW = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)


def pick(home, **kw):
    v = {"eventId": "e-" + home, "home": home, "away": "Away",
         "league": "League", "verdict": "SELECTION",
         "market": "Over/Under", "outcome": "Over", "specifier": "1.5",
         "odds": 1.80, "confidence": 65.0, "implied_prob": 52.0,
         "value_edge": 13.0, "raw_edge": 15.0, "lb_ev": -0.05,
         "combined_score": 50.0,
         "kickoff_wat": "2026-12-19T15:00:00+01:00",
         "odds_retrieved_at": "2026-12-19T05:30:00+00:00",
         "evidence_audit_accepted_verdict": "SUPPORTED",
         "story_aligned": True, "rationale": "story"}
    v.update(kw)
    return v


def board():
    good = pick("Good", combined_score=90.0)
    watch_neg = pick("WatchNeg", confidence=40.0, odds=2.0,
                     value_edge=5.0, combined_score=99.0)
    del watch_neg["evidence_audit_accepted_verdict"]
    del watch_neg["story_aligned"]
    bare = pick("Bare", combined_score=98.0)
    del bare["evidence_audit_accepted_verdict"], bare["story_aligned"]
    stamped_neg = pick("StampedNeg", confidence=40.0, odds=2.0,
                       slip_eligible=True, lb_ev=-0.10,
                       gate_labels=["negative_ev"],
                       combined_score=80.0)
    started = pick("Started", combined_score=97.0,
                   kickoff_wat="2026-12-19T06:30:00+01:00")
    stale = pick("Stale", combined_score=96.0,
                 odds_retrieved_at="2026-12-19T00:30:00+00:00")
    repriced = pick("Repriced", combined_score=85.0,
                    odds_retrieved_at="2026-12-19T00:30:00+00:00",
                    repriced_at_booking=True)
    under = pick("UnderGate", outcome="Under 1.5",
                 slip_eligible=True, combined_score=95.0)
    return [watch_neg, bare, started, stale, under, good,
            repriced, stamped_neg]


def test_telegram_pool_positive_proof_only():
    pool = bcm.headline_pool(board(), NOW)
    assert [v["home"] for v in pool] == [
        "Good", "Repriced", "StampedNeg"]


def test_telegram_pool_matches_report_pool_minus_under():
    rows = board()
    report = [v["home"] for v in br.headline_pool(rows, NOW)]
    telegram = [v["home"] for v in bcm.headline_pool(rows, NOW)]
    assert telegram == [h for h in report if h != "UnderGate"]


def test_strongest_five_never_headlines_watchlist():
    rows = board()
    stored = {"strongest_5": [v["eventId"] for v in rows]}
    chosen = bcm.strongest_five(stored, rows, NOW)
    assert [v["home"] for v in chosen] == [
        "Good", "Repriced", "StampedNeg"]


def test_pool_line_claim_is_truthful_and_sums():
    rows = board()
    line = bcm.headline_pool_line(rows, NOW)
    assert "headline pool: 3 of 8 selections" in line
    assert "positive gate proof" in line
    # Excluded buckets are mutually exclusive and cover all 5
    # selections outside the pool exactly once: 1 Under-direction,
    # 2 not bookable at build or stale (Started, Stale),
    # 2 watchlist with no positive gate proof (WatchNeg, Bare).
    assert "1 Under-direction" in line
    assert "2 not bookable at build or stale odds" in line
    assert "2 watchlist with no positive gate proof" in line
    assert "WatchNeg" not in line
    assert "Good" in line


def test_build_uses_build_time_for_started_and_stale(tmp_path):
    rows = board()
    for name, data in (
            ("codes.json", {"date": "2026-12-19", "codes": {}}),
            ("slips.json", {"date": "2026-12-19", "slips": []}),
            ("verdicts.json", {"date": "2026-12-19",
                               "verdicts": rows,
                               "strongest_5": [v["eventId"]
                                               for v in rows]})):
        (tmp_path / name).write_text(json.dumps(data))
    text = bcm.build(str(tmp_path), "2026-12-19", now=NOW)
    # Test-change-reason: Telegram heading count matches listed
    # picks and the internal pool line no longer reaches readers.
    strongest = text.split("Strongest 3")[1].split("Booked slips")[0]
    assert "Good v Away" in strongest
    assert "WatchNeg" not in strongest
    assert "Started" not in strongest
    assert "Stale" not in strongest
    assert "Only 3 of 8 selections passed every headline check." in strongest
    assert "headline pool" not in text


def test_board_presentation_syncs_with_gate_set():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "gate_modules_manifest.json"),
              encoding="utf-8") as f:
        manifest = json.load(f)
    assert "board_presentation.py" in (
        manifest["modules"] + manifest["import_closure"])
