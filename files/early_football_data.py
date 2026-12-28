#!/usr/bin/env python3
"""Football-data step for the GOAT AI early pass.

Runs football_data_loader.run_refresh for the run date below
against early_events_enriched.json, writes early_football_data.json,
and attaches each fixture's block into early_events_enriched.json
(ev["football_data"]). Never fails the run: a refresh failure is
logged and the v2 outputs stand.
Run: python3 early_football_data.py
"""
import json, os, stat, sys, tempfile
from datetime import datetime


def atomic_write_json(path, data, ensure_ascii=True):
    """Write data as JSON to path through an exclusive temp inode.

    Inputs: target path, JSON serialisable data, and the ensure_ascii
    flag the caller used before. Outputs: none. Failure behaviour:
    data is serialised first, so unserialisable data raises before
    the target folder is touched. The temp is an exclusive mkstemp
    inode in the target folder, so a planted link at the old fixed
    temp name or at the target is never written through. Existing
    permission bits are preserved with special bits masked, a new
    file gets 0o644, and a failed write removes only its own temp,
    keeps the old target, and re-raises. No folder is created, so a
    missing target folder raises as the old open did. Bytes are
    json.dump with indent 1 and the given ensure_ascii, exactly as
    before.
    """
    text = json.dumps(data, ensure_ascii=ensure_ascii, indent=1)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".early-football-data-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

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
atomic_write_json(os.path.join(WORK, "early_football_data.json"), payload)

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
atomic_write_json(events_path, events, ensure_ascii=False)
print(f"attached {attached} blocks into early_events_enriched.json "
      f"({covered} covered)", flush=True)
print("DONE early_football_data", flush=True)
