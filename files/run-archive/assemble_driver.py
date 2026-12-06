#!/usr/bin/env python3
"""Assemble the 5 Dec 2026 early driver: splice the per-group MODEL / META /
PICK_META dicts (from group_*_fragments.py, written from the analysis
subagents' results) into build_early_analysis.py, replacing the 4 Dec
entries, and set ORDER (kickoff order) + empty H1/H2_LAM overrides.
Run: python3 assemble_driver.py ; then py_compile + run the driver.
"""
import re, sys

RUN = "/home/hatch/workspace/daily-runs/2026-12-05"
sys.path.insert(0, RUN)

MODEL_ALL, META_ALL, PICK_ALL = {}, {}, {}
for g in ("a", "b", "c"):
    mod = __import__(f"group_{g}_fragments")
    MODEL_ALL.update(mod.MODEL_FRAG)
    META_ALL.update(mod.META_FRAG)
    PICK_ALL.update(mod.PICK_META_FRAG)

ORDER = sorted(MODEL_ALL, key=lambda eid: META_ALL[eid]["kickoff"])
print(f"fixtures: {len(MODEL_ALL)}")
for eid in ORDER:
    print(f"  {META_ALL[eid]['kickoff']} {eid} {META_ALL[eid]['home']} v {META_ALL[eid]['away']} -> "
          f"{PICK_ALL[eid]['market']} {PICK_ALL[eid]['outcome']}")

def fmt_dict(name, d):
    lines = [f"{name} = {{"]
    for eid, v in d.items():
        lines.append(f' "{eid}": dict(')
        items = list(v.items())
        for i, (k, val) in enumerate(items):
            comma = "," if i < len(items) - 1 else ""
            lines.append(f"    {k}={val!r}{comma}")
        lines.append(" ),")
    lines.append("}")
    return "\n".join(lines)

path = f"{RUN}/build_early_analysis.py"
s = open(path, encoding="utf-8").read()

def replace_block(text, start_re, end_marker, new_block):
    m = re.search(start_re, text)
    assert m, f"start not found: {start_re}"
    start = m.start()
    end = text.index(end_marker, start)
    return text[:start] + new_block + "\n" + text[end:]

s = replace_block(s, r"MODEL = \{", "# 1H total lambda override",
                  fmt_dict("MODEL", MODEL_ALL))
s = replace_block(s, r"META = \{", "results = {}",
                  fmt_dict("META", META_ALL))
s = replace_block(s, r"PICK_META = \{", "# NE13 (fix 9)",
                  fmt_dict("PICK_META", PICK_ALL))
s = re.sub(r'ORDER = \[[^\]]*\]',
           "ORDER = [" + ",\n         ".join(f'"{e}"' for e in ORDER) + "]",
           s, count=1)
s = re.sub(r'H1_LAM = \{[^\}]*\}', "H1_LAM = {}", s, count=1)
s = re.sub(r'H2_LAM = \{[^\}]*\}', "H2_LAM = {}", s, count=1)
open(path, "w", encoding="utf-8").write(s)
print("assembled build_early_analysis.py")
