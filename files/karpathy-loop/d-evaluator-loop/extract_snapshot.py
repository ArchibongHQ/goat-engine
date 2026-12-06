#!/usr/bin/env python3
"""Extract the staging scored-picks snapshot from canonical run folders (READ-ONLY).

Source of truth for the dry run until the historical DB (Slice C,
~/workspace/scratch/karpathy-loop-phase1-2026-12-03/goat_history.db) lands.
This script NEVER writes outside the staging directory and NEVER modifies a
live file. When the DB lands, the evaluator reads the DB instead and this
snapshot is re-verified row-for-row against it (numbers must match).

Canonical sources (read-only):
  - ~/workspace/daily-runs/2026-12-01/outcomes.jsonl  (1,368 rows)
  - ~/workspace/daily-runs/2026-12-02/outcomes.jsonl  (992 rows)
  - ~/workspace/goals/daily-oracle-report-pipeline/hidden_files/calibration_tracker.json
    (published scoreboard: log-loss / Brier / CLV / calibration edges)
  - ~/workspace/daily-runs/2026-12-0{1,2}/scores.json (hit rate / ROI summaries)

Output: scored_picks_snapshot.json in this staging directory, with provenance
(sha256 of every source file read) and the extraction rules recorded.
"""
import hashlib
import json
import os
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


def main():
    provenance = {}
    picks = []
    for date in ("2026-12-01", "2026-12-02", "2026-12-03"):
        path = os.path.join(RUNS, date, "outcomes.jsonl")
        provenance[path] = sha256(path)
        with open(path) as f:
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
    for date in ("2026-12-01", "2026-12-02", "2026-12-03"):
        p = os.path.join(RUNS, date, "scores.json")
        provenance[p] = sha256(p)

    snapshot = {
        "snapshot_version": "1.1.0",
        "created": "2026-12-04 (WAT) by the cumulative-held-out landing (v1.0.4) — regenerated from the v1.0.0 snapshot with 3 Dec added",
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
        ],
        "provenance_sha256": provenance,
        "n_picks": len(picks),
        "picks": picks,
    }
    out = os.path.join(STAGING, "scored_picks_snapshot.json")
    with open(out, "w") as f:
        json.dump(snapshot, f, indent=1)
    print(f"wrote {out}: {len(picks)} picks")
    for date in ("2026-12-01", "2026-12-02", "2026-12-03"):
        day = [p for p in picks if p["date"] == date]
        dec = [p for p in day if p["outcome"] in (1, 0)]
        print(f"  {date}: {len(day)} picks, {len(dec)} decisive, "
              f"p_raw present: {sum(1 for p in day if p['p_raw'] is not None)}")


if __name__ == "__main__":
    main()
