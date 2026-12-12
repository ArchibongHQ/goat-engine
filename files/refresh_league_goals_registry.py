#!/usr/bin/env python3
"""Validate / refresh league_goals_registry.json (F-352).

Weekly: add the newest season row per league (two independent
sources, disagreements recorded in the row notes), then run this
with --write to recompute dynamic metrics, tiers (only for leagues
with >=2 season rows, so a single verified season never silently
demotes a plan tier), version bump and hash. Without --write it
validates structure and hash only. Never invents a metric: missing
over15/btts/sample stay null (Not publicly available)."""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goals_rich as gr  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--path", default=gr.REGISTRY_PATH)
    args = ap.parse_args()
    with open(args.path, encoding="utf-8") as f:
        reg = json.load(f)
    problems = []
    keys = set()
    for e in reg["leagues"]:
        if e["key"] in keys:
            problems.append("duplicate key " + e["key"])
        keys.add(e["key"])
        if e["tier"] not in ("A", "B", "watch", "non-senior"):
            problems.append("bad tier " + e["key"])
        if not e["seasons"] or not e["seasons"][0].get("source"):
            problems.append("no sourced season " + e["key"])
    expect = hashlib.sha256(json.dumps(
        reg["leagues"], sort_keys=True).encode()).hexdigest()[:16]
    if expect != reg.get("hash"):
        problems.append("hash mismatch (registry edited outside refresh)")
    if problems:
        print("INVALID: " + "; ".join(problems))
        return 1
    print("valid: %d leagues, version %s, hash %s"
          % (len(reg["leagues"]), reg["version"], reg["hash"]))
    if args.write:
        for e in reg["leagues"]:
            if len(e["seasons"]) >= 2 and e["seniority"] == "senior":
                m = gr.dynamic_metrics(e["seasons"])
                e["metrics"].update(m)
                e["tier"] = gr.tier_for(m)
        reg["hash"] = hashlib.sha256(json.dumps(
            reg["leagues"], sort_keys=True).encode()).hexdigest()[:16]
        with open(args.path, "w", encoding="utf-8") as f:
            json.dump(reg, f, indent=1)
            f.write("\n")
        print("refreshed, new hash " + reg["hash"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
