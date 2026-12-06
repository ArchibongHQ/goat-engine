#!/usr/bin/env python3
"""Splice the 12 preview fragments (batch{N}{a,b}_frag.py) into the 6 batch
drivers for the 5 Dec 2026 main run, replacing the 4 Dec PREV/PV data.

Batches 1-4: PREV = {eid: dict(n, news, note)} + PREV_XG = {eid: (hxg, axg)}.
Batch 5:     PREV = {eid: dict(n, goals, home, away, low, news, note[, xg])}.
Batch 6:     PV   = {eid: (n, news, xg_or_None, note)}.

Coverage is enforced: every eventId in analysis_batches/batch_N.json must
have an entry, or the script exits 1 listing the missing ids (the drivers
do a direct dict lookup and would crash mid-run).
Run: GOAT_RUN_DIR=<run> python3 assemble_previews.py ; then py_compile the drivers.
"""
import importlib.util
import json
import os
import re
import sys

RUN = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-05")
PREV_DIR = os.path.join(RUN, "previews")
DRIVERS = {1: "analyse_batch1.py", 2: "analyse_batch2.py", 3: "analyse_batch3.py",
           4: "analyse_batch4.py", 5: "build_batch5.py", 6: "analyze_batch6.py"}


def load_frag(name):
    path = os.path.join(PREV_DIR, name)
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fmt_dict(name, d):
    lines = [f"{name} = {{"]
    for eid, v in d.items():
        lines.append(f' {eid!r}: {v!r},')
    lines.append("}")
    return "\n".join(lines)


def replace_block(text, start_re, new_block):
    m = re.search(start_re, text)
    assert m, f"start not found: {start_re}"
    start = m.start()
    # block ends at the first line starting with } (bare, or with a trailing comment)
    m2 = re.search(r"\n\}[^\n]*\n", text[start:])
    assert m2, f"closing brace not found for {start_re}"
    end = start + m2.end()
    return text[:start] + new_block + "\n" + text[end:]


failures = []
BATCHES = [int(x) for x in os.environ.get("BATCHES", "1,2,3,4,5,6").split(",") if x.strip()]
for n in BATCHES:
    batch = json.load(open(os.path.join(RUN, "analysis_batches", f"batch_{n}.json")))
    ids = batch["eventIds"]
    ma = load_frag(f"batch{n}a_frag.py")
    mb = load_frag(f"batch{n}b_frag.py")
    path = os.path.join(RUN, DRIVERS[n])
    s = open(path, encoding="utf-8").read()
    if n in (1, 2, 3, 4):
        prev = dict(getattr(ma, "PREV_FRAG"))
        prev.update(getattr(mb, "PREV_FRAG"))
        xg = dict(getattr(ma, "PREV_XG_FRAG", {}))
        xg.update(getattr(mb, "PREV_XG_FRAG", {}))
        missing = [e for e in ids if e not in prev]
        if missing:
            failures.append((n, missing))
            print(f"batch {n}: MISSING PREV for {len(missing)}: {missing[:5]}")
            continue
        s = replace_block(s, r"PREV = \{", fmt_dict("PREV", prev))
        s = replace_block(s, r"PREV_XG = \{", fmt_dict("PREV_XG", xg))
        print(f"batch {n}: PREV {len(prev)} entries, PREV_XG {len(xg)} entries")
    elif n == 5:
        prev = dict(getattr(ma, "PREV_FRAG"))
        prev.update(getattr(mb, "PREV_FRAG"))
        missing = [e for e in ids if e not in prev]
        if missing:
            failures.append((n, missing))
            print(f"batch {n}: MISSING PREV for {len(missing)}: {missing[:5]}")
            continue
        s = replace_block(s, r"PREV = \{", fmt_dict("PREV", prev))
        print(f"batch {n}: PREV {len(prev)} entries")
    else:
        pv = dict(getattr(ma, "PV_FRAG"))
        pv.update(getattr(mb, "PV_FRAG"))
        missing = [e for e in ids if e not in pv]
        if missing:
            failures.append((n, missing))
            print(f"batch {n}: MISSING PV for {len(missing)}: {missing[:5]}")
            continue
        s = replace_block(s, r"PV = \{", fmt_dict("PV", pv))
        print(f"batch {n}: PV {len(pv)} entries")
    open(path, "w", encoding="utf-8").write(s)

if failures:
    print("ASSEMBLE FAILED: missing preview entries in batches",
          [n for n, _ in failures])
    sys.exit(1)
print("assembled all 6 batch drivers")
