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
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goals_rich as gr  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--path", default=gr.REGISTRY_PATH)
    ap.add_argument("--from-history-db", default=None,
                    help="settled-results DB: add measured senior "
                         "leagues (sample>=100) not already registered")
    ap.add_argument("--min-sample", type=int, default=100)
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
    if args.from_history_db:
        # Measured expansion (Peter 15 Dec 2026): the 13-league
        # curated registry left most board leagues unmeasured, so
        # priority never fired. Settled history classifies them.
        conn = sqlite3.connect("file:%s?mode=ro" % args.from_history_db,
                               uri=True)
        rows = conn.execute(
            "SELECT f.country, f.league, COUNT(*), "
            "AVG(r.ft_home + r.ft_away), "
            "100.0 * AVG(r.ft_home + r.ft_away >= 3), "
            "100.0 * AVG(r.ft_home + r.ft_away >= 2) "
            "FROM fixtures f JOIN results r "
            "ON r.fixture_id = f.fixture_id AND r.run_date = f.run_date "
            "WHERE r.ft_home IS NOT NULL AND f.country IS NOT NULL "
            "AND f.league IS NOT NULL "
            "GROUP BY f.country, f.league HAVING COUNT(*) >= ?",
            (args.min_sample,)).fetchall()
        conn.close()
        bad = ("u17", "u18", "u19", "u20", "u21", "u23", "youth",
               "reserve", "women", "cup", "trophy", "friendly")
        have = {(e["country"].lower(), a.lower())
                for e in reg["leagues"] for a in e["aliases"]}
        added = 0
        for country, league, n, gpm, o25, o15 in rows:
            low = league.lower()
            if any(b in low for b in bad):
                continue
            if (country.lower(), low) in have:
                continue
            season = {"season": "history-to-2026-12-15",
                      "goals_per_match": round(gpm, 3),
                      "over25_pct": round(o25, 1),
                      "over15_pct": round(o15, 1),
                      "btts_pct": None, "sample": int(n),
                      "source": "goat_history.db settled results"}
            metrics = gr.dynamic_metrics([season])
            metrics["over15_pct"] = round(o15, 1)
            reg["leagues"].append({
                "key": "%s|%s|senior" % (country, league),
                "competition": league, "country": country,
                "seniority": "senior", "aliases": [league],
                "tier": gr.tier_for(metrics), "seasons": [season],
                "metrics": metrics,
                "notes": "Measured from settled history, sample %d; "
                         "shrunk toward global mean." % n})
            have.add((country.lower(), low))
            added += 1
        reg["version"] = "2026-12-15.1"
        print("history expansion: +%d measured leagues" % added)
    if args.write or args.from_history_db:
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
