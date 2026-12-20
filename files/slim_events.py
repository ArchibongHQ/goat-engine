#!/usr/bin/env python3
"""Write events_story.json: the story selector's exact projection of
events.json. Pure copy. It reads the same values and drops the raw
gismo families the selector never reads (16 stored, 4 read, checked
against story_selector.py on 20 Dec 2026). It never edits events.json.

Why: on 20 Dec 2026 the story stage was killed by the kernel (rc 137)
loading the full events.json, where season documents repeat inside
every fixture of a league. The slim file keeps peak memory in line
with what the stage actually reads.

Usage: python3 slim_events.py events.json events_story.json
"""
import json
import os
import sys

STORY_EVENT_KEYS = (
    "eventId", "date", "kickoff", "kickoff_wat", "home", "away",
    "home_team", "away_team", "league", "odds", "football_data",
    "external", "pi_ratings", "crowd_regime", "referee_history",
    "referee_league_baseline", "statscoverage",
)
STORY_STATS_KEYS = ("form", "h2h", "stats_season_goals",
                    "stats_season_injuries")


def slim_for_story(events):
    events = events.get("events", events) if isinstance(events, dict) else events
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        row = {k: ev[k] for k in STORY_EVENT_KEYS if k in ev}
        st = ev.get("stats") or {}
        row["stats"] = {k: st[k] for k in STORY_STATS_KEYS if k in st}
        out.append(row)
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        raise SystemExit("usage: slim_events.py events.json events_story.json")
    src, dst = argv
    with open(src, encoding="utf-8") as f:
        events = json.load(f)
    slim = slim_for_story(events)
    tmp = dst + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"date": (events or {}).get("date") if isinstance(events, dict) else None,
                   "events": slim}, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, dst)
    print(f"slim_events: {len(slim)} fixtures -> {dst} "
          f"({os.path.getsize(dst) / 1e6:.1f} MB, "
          f"full {os.path.getsize(src) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
