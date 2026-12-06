#!/usr/bin/env python3
"""Football-data step for the G.O.A.T. 2 Dec 2026 early pass.

Runs football_data_loader.load_football_data for run date 2026-12-05
against early_events_enriched.json, writes early_football_data.json,
and attaches each fixture's block into early_events_enriched.json
(ev["football_data"]). Never fails the run: a refresh failure is
logged and the v2 outputs stand.
Run: python3 early_football_data.py
"""
import json, os, sys
from datetime import datetime

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"
sys.path.insert(0, WORK)
from football_data_loader import run_refresh

RUN_DATE = "2026-12-06"
result = run_refresh(RUN_DATE, WORK, fd_dir=os.path.join(WORK, "football_data"),
                     timeout=900,
                     events_path=os.path.join(WORK, "early_events_enriched.json"))
if result.get("status") != "ok":
    print(f"loader status: {result.get('status')}: {result.get('reason')}", flush=True)
else:
    print(f"loader status ok; blocks: {len(result.get('blocks', {}))}; "
          f"coverage: {result.get('coverage')}", flush=True)

payload = {
    "generated_at": datetime.now().isoformat(timespec="seconds"),
    "run_date": RUN_DATE,
    "run": "early_pass",
    "status": result.get("status"),
    "reason": result.get("reason"),
    "coverage": result.get("coverage"),
    "blocks": result.get("blocks", {}),
}
with open(os.path.join(WORK, "early_football_data.json"), "w") as f:
    json.dump(payload, f, indent=1)

# attach blocks into early_events_enriched.json (same contract as the
# loader's attach_to_events, but against the early events file)
events_path = os.path.join(WORK, "early_events_enriched.json")
events = json.load(open(events_path))
blocks = result.get("blocks", {}) if result.get("status") == "ok" else {}
attached = covered = 0
for ev in events:
    block = blocks.get(ev.get("eventId"))
    if block is None:
        block = {"source": "football-data.co.uk", "covered": False,
                 "reason": f"no football-data block for this fixture (loader status: {result.get('status')})"}
    ev["football_data"] = block
    attached += 1
    if block.get("covered"):
        covered += 1
tmp = events_path + ".fd_tmp"
with open(tmp, "w") as f:
    json.dump(events, f, ensure_ascii=False, indent=1)
os.replace(tmp, events_path)
print(f"attached {attached} blocks into early_events_enriched.json "
      f"({covered} covered)", flush=True)
print("DONE early_football_data", flush=True)
