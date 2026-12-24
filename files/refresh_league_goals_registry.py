#!/usr/bin/env python3
"""Validate league_goals_registry.json: Peter's named list only.

Peter correction 24 Dec 2026 07:25 WAT: he gave a specific
goal-rich league list for the slip builder only. Nobody asked for
leagues to be demoted or moved to a watchlist, and measured
history must never add, promote, demote or watchlist a league.
Simulated Reality fixtures are banned and must never appear.

This tool therefore only validates: exactly the eleven named
leagues plus the Austrian Bundesliga neutral exception and
Premier League 2 non-senior, correct tiers, sourced seasons, and
the registry hash. There is no history expansion and no tier
recomputation. Changing the named list is Peter's decision after
online research on whether a league is goal-rich.
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goals_rich as gr  # noqa: E402

EXPECTED = {}
for _key in gr.NAMED_TIER_A:
    EXPECTED[_key] = "A"
for _key in gr.NAMED_TIER_B:
    EXPECTED[_key] = "B"
EXPECTED["Austria|Bundesliga|senior"] = "neutral"
EXPECTED["England|Premier League 2|non-senior"] = "non-senior"


def validate(reg):
    problems = []
    keys = [e.get("key") for e in reg.get("leagues") or []]
    if sorted(keys) != sorted(EXPECTED):
        problems.append(
            "registry must hold exactly Peter's named list plus "
            "the Austria neutral exception and Premier League 2; "
            "extra=%s missing=%s"
            % (sorted(set(keys) - set(EXPECTED)),
               sorted(set(EXPECTED) - set(keys))))
    blob = json.dumps(reg.get("leagues")).lower()
    if "simulated" in blob or "srl" in blob:
        problems.append("Simulated Reality entry present: banned, "
                        "never added to the registry")
    for e in reg.get("leagues") or []:
        if EXPECTED.get(e.get("key")) not in (None, e.get("tier")):
            problems.append("tier changed without Peter approval: "
                            + str(e.get("key")))
        if e.get("tier") == "watch":
            problems.append("watchlist tier is not permitted: "
                            + str(e.get("key")))
        if not e.get("seasons") or not e["seasons"][0].get("source"):
            problems.append("no sourced season " + str(e.get("key")))
    expect = hashlib.sha256(json.dumps(
        reg.get("leagues"), sort_keys=True).encode()).hexdigest()[:16]
    if expect != reg.get("hash"):
        problems.append("hash mismatch (registry edited outside "
                        "the named-list correction)")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="rejected: tiers are Peter's named list, "
                         "never recomputed")
    ap.add_argument("--path", default=gr.REGISTRY_PATH)
    ap.add_argument("--from-history-db", default=None,
                    help="rejected: measured history must not add "
                         "or demote leagues")
    ap.add_argument("--min-sample", type=int, default=100)
    args = ap.parse_args()
    if args.write or args.from_history_db:
        print("INVALID: measured history and tier recomputation "
              "are not permitted. Peter named the goal-rich list "
              "for the slip builder only; no league is added, "
              "demoted or watchlisted by code. A change needs "
              "online goal-rich research and Peter approval.")
        return 1
    with open(args.path, encoding="utf-8") as f:
        reg = json.load(f)
    problems = validate(reg)
    if problems:
        print("INVALID: " + "; ".join(problems))
        return 1
    print("valid: %d leagues, version %s, hash %s"
          % (len(reg["leagues"]), reg["version"], reg["hash"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
