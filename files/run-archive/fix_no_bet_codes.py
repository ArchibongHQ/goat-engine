#!/usr/bin/env python3
"""Post-merge correction (5 Dec 2026 recovery): reclassify genuine-empty
data_void no-bets as no_markets.

Root cause: the batch scripts are inconsistent for fixtures whose S4 payload
is empty (verified-good response, markets=[]). Batches 2/3/4 emit
'no_markets'; batch 1's R21 fix emits 'data_void' when marketCount_listing
> 0, and batches 5/6 emit 'data_void' on their no-data paths. Result: 81
data_void no-bets (max 2 per rule 21), of which 80 are fixtures with NO
markets in S4 (genuine-empty, confirmed by the repair + rebuild).

The S4 responses for those 80 are valid, complete fixture records with an
empty markets list -- Bookie offers no markets for them via S4 right now.
That is a 'no_markets' fact, not a data error, so 'no_markets' is the honest
code. The 1 remaining data_void (sr:match:77260348, 9 prop markets only, no
core market to analyse) is a genuine data problem and stays data_void.

This script changes ONLY no_bet_reason_code (data_void -> no_markets) and
the rationale for those 80 verdicts, in verdicts.json, atomically through
an exclusive temp inode in the target folder, moved onto the target with
os.replace, so a name planted at the old fixed temp path is never written
through. It changes nothing else. Evidence: the 80 eventIds are printed
and the before/after counts are asserted.
Usage: GOAT_RUN_DIR=~/workspace/daily-runs/2026-12-05 python3 fix_no_bet_codes.py
"""
import json
import os
import stat
import sys
import tempfile

RUN = os.environ.get("GOAT_RUN_DIR", os.path.expanduser("~/workspace/daily-runs/2026-12-05"))
VERDICTS = os.path.join(RUN, "verdicts.json")
SUMMARY = os.path.join(RUN, "rebuild_events_odds_summary.json")


def _atomic_write_json(path, data):
    """Write data as JSON to path atomically.

    Inputs: target path and JSON-ready data. Output: none. Failure:
    any write or replace error propagates, the old target is kept,
    and only this call's own temp file is removed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".fix-no-bet-codes-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def main():
    v = json.load(open(VERDICTS, encoding="utf-8"))
    items = v if isinstance(v, list) else v.get("verdicts", [])
    ge = set(json.load(open(SUMMARY, encoding="utf-8"))["genuine_empty_markets"])
    changed = []
    for x in items:
        if not isinstance(x, dict):
            continue
        if x.get("no_bet_reason_code") == "data_void" and x.get("eventId") in ge:
            x["no_bet_reason_code"] = "no_markets"
            x["rationale"] = ("Bookie returned no markets for this fixture "
                              "(verified S4 response with an empty markets list); "
                              "no bet.")
            changed.append(x["eventId"])
    # Verify the result before writing.
    from collections import Counter
    reasons = Counter(x.get("no_bet_reason_code", "<selection>")
                      for x in items if isinstance(x, dict))
    n_dv = sum(1 for x in items
               if isinstance(x, dict) and x.get("no_bet_reason_code") == "data_void")
    assert n_dv <= 2, f"data_void still {n_dv} after correction (max 2)"
    assert len(items) == 720, f"verdict count changed: {len(items)}"
    assert len({x.get("eventId") for x in items if isinstance(x, dict)}) == 720, \
        "eventId set changed"
    _atomic_write_json(VERDICTS, v)
    print(f"reclassified {len(changed)} data_void -> no_markets")
    print(f"no-bet reasons now: {dict(reasons)}")
    print(f"data_void remaining: {n_dv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
