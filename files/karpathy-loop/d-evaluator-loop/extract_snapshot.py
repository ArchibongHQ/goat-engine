#!/usr/bin/env python3
"""Extract the staging scored-picks snapshot from canonical run folders (READ-ONLY).

Source of truth for the dry run until the historical DB (Slice C,
~/workspace/scratch/karpathy-loop-phase1-2026-12-03/goat_history.db) lands.
This script NEVER writes outside the staging directory and NEVER modifies a
live file. When the DB lands, the evaluator reads the DB instead and this
snapshot is re-verified row-for-row against it (numbers must match).

Canonical sources (read-only):
  - ~/workspace/daily-runs/<YYYY-MM-DD>/outcomes.jsonl(.gz), one per scored
    day, discovered from the run folders (1–5 Dec at v1.2.0; 4 Dec reads
    the .gz — the plain file was compressed during the 6 Dec board-blocker
    work)
  - ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/calibration_tracker.json
    (published scoreboard: log-loss / Brier / CLV / calibration edges)
  - ~/workspace/daily-runs/<YYYY-MM-DD>/scores.json (hit rate / ROI summaries)

Output: scored_picks_snapshot.json in this staging directory, with provenance
(sha256 of every source file read) and the extraction rules recorded.
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import sys

STAGING = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.expanduser("~/workspace/daily-runs")
TRACKER = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/hidden_files/calibration_tracker.json"
)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


DATES_FALLBACK = ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05")


def discover_scored_days(runs_dir=RUNS):
    """Scored days, derived from the run folders (review fix 6 Dec 2026).

    A day is included iff its run folder holds outcomes.jsonl or
    outcomes.jsonl.gz — the file this script reads. The hardcoded DATES
    tuple was the same staleness failure mode discover_run_days() fixed in
    the loader: the next scored day needed a hand edit here, and the
    snapshot and the DB silently diverged until someone remembered. Falls
    back to the explicit tuple only when discovery finds nothing.
    """
    days = []
    try:
        names = sorted(os.listdir(runs_dir))
    except OSError:
        return DATES_FALLBACK
    for name in names:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", name):
            continue
        base = os.path.join(runs_dir, name, "outcomes.jsonl")
        if os.path.exists(base) or os.path.exists(base + ".gz"):
            days.append(name)
    return tuple(days) if days else DATES_FALLBACK


DATES = discover_scored_days()


def open_outcomes(path):
    """Plain outcomes.jsonl, or outcomes.jsonl.gz when only the compressed
    copy exists (4 Dec: the run folder carries outcomes.jsonl.gz only —
    the plain file was compressed during the 6 Dec board-blocker work).
    Read-only either way; the provenance hash is of the file actually read."""
    if os.path.exists(path):
        return open(path)
    gz = path + ".gz"
    if os.path.exists(gz):
        return gzip.open(gz, "rt")
    raise FileNotFoundError(f"neither {path} nor {gz} exists")


def main():
    provenance = {}
    picks = []
    for date in DATES:
        path = os.path.join(RUNS, date, "outcomes.jsonl")
        read_path = path if os.path.exists(path) else path + ".gz"
        provenance[read_path] = sha256(read_path)
        with open_outcomes(path) as f:
            for line in f:
                r = json.loads(line)
                if not r.get("is_pick"):
                    continue
                picks.append(
                    {
                        "date": r["date"],
                        "eventId": r["eventId"],
                        "market_type": r["market_type"],
                        "family": r["family"],
                        "odds": r["odds"],
                        "fair": r["fair"],  # raw implied 1/odds (panel.py note)
                        "p_raw": r.get("p_raw"),  # model raw prob; None on 1 Dec
                        "p_cal": r.get("p_cal"),  # calibrated prob (confidence/100-ish)
                        "outcome": r.get("outcome"),  # 1 / 0 / 'push' / None
                        "closing_odds": r.get("closing_odds"),
                        "clv_log": r.get("clv_log"),
                        "combined_score": r.get("combined_score"),
                        "thin_data": r.get("thin_data"),
                        "pivoted": r.get("pivoted"),
                    }
                )
    provenance[TRACKER] = sha256(TRACKER)
    for date in DATES:
        p = os.path.join(RUNS, date, "scores.json")
        provenance[p] = sha256(p) if os.path.exists(p) else "missing"

    snapshot = {
        "snapshot_version": "1.2.0",
        "created": "2026-12-06 (WAT) by the Karpathy Loop restart re-pin (v1.0.5) — regenerated from the v1.1.0 snapshot with 4 Dec (from outcomes.jsonl.gz) + 5 Dec added",
        "purpose": (
            "Pre-DB staging snapshot. The evaluator reads ONLY the historical DB "
            "once Slice C seeds it; until then this snapshot is the dry-run input, "
            "extracted read-only from canonical run folders. On DB landing the "
            "baseline is re-computed from the DB and must match these numbers."
        ),
        "rules": [
            "Only is_pick rows from outcomes.jsonl are included (candidates excluded).",
            "Decisive rows are outcome 1 (win) or 0 (loss). 'push' and None are excluded "
            "from log-loss/Brier, exactly as oracle_panel.calibration_block does.",
            "Model probability p = p_raw. fair = 1/odds (raw implied, NOT de-vigged), "
            "per panel.py ledger_row_for_pick.",
            "1 Dec has p_raw None on all 129 picks, so 1 Dec contributes 0 decisive "
            "rows to the log-loss baseline (matches plan §2.1: 'n=0 decisive by its "
            "field definition'). 1 Dec p_cal is retained for reference only.",
            "Known 1-row gap: 2 Dec scores.json records 125 selections but outcomes.jsonl "
            "carries 124 is_pick rows (tracker learning_rows note: 993 outcome rows "
            "written, 992 inserted, 1-row difference unexplained, minor). "
            "Same 1-row gap on 3 Dec (125 selections, 124 is_pick rows).",
            "3 Dec added at v1.1.0 (cumulative-held-out landing): 124 is_pick "
            "rows, 87 decisive (76 W / 11 L), all with p_raw — decisive count "
            "matches the DB exactly; the snapshot/DB difference is non-decisive "
            "rows only (snapshot 377 picks vs DB 384).",
            "4 Dec added at v1.2.0 (restart re-pin v1.0.5): read from "
            "outcomes.jsonl.gz (the run folder carries no plain outcomes.jsonl) — "
            "220 is_pick rows, 199 decisive (161 W / 38 L), all with p_raw; "
            "decisive count matches the DB exactly.",
            "5 Dec added at v1.2.0 (restart re-pin v1.0.5): 601 is_pick rows, "
            "544 decisive (450 W / 94 L), all with p_raw — decisive count matches "
            "the DB exactly. Snapshot 1198 picks vs DB 1227: the 29-row difference "
            "is no_result rows only (5 on 1 Dec, 1 on 2 Dec, 1 on 3 Dec, 8 on "
            "4 Dec, 14 on 5 Dec), which outcomes.jsonl does not carry as is_pick.",
        ],
        "provenance_sha256": provenance,
        "n_picks": len(picks),
        "picks": picks,
    }
    out = os.path.join(STAGING, "scored_picks_snapshot.json")
    tmp = out + f".tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(snapshot, f, indent=1)
    # Review fix (6 Dec 2026, red-team LOW): the snapshot used to be
    # overwritten in place — a kill mid-write destroyed the only copy
    # (unlike baseline.json, whose v1.0.4 is preserved). Keep the previous
    # version as .prev.json, then publish atomically (tmp + rename).
    if os.path.exists(out):
        shutil.copyfile(out, out + ".prev.json")
    os.replace(tmp, out)
    print(f"wrote {out}: {len(picks)} picks")
    for date in DATES:
        day = [p for p in picks if p["date"] == date]
        dec = [p for p in day if p["outcome"] in (1, 0)]
        print(f"  {date}: {len(day)} picks, {len(dec)} decisive, "
              f"p_raw present: {sum(1 for p in day if p['p_raw'] is not None)}")


if __name__ == "__main__":
    main()
