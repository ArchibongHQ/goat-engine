#!/usr/bin/env python3
"""CLI for the FootyStats per-match xG fetcher.

Landed 7 Dec 2026 (closeout/xg). Candidate-pool only; never the full
board.

Two modes (pick one):
  --teams teams.json       team mode: for each team, fetch its N most
                           recent completed matches per source.
                           teams.json: [{name, footystats_team_url?,
                           fotmob_team_url?}]
  --fixtures fixtures.json fixture mode: explicit fixtures, verified
                           against the rendered page.
                           fixtures.json: [{home, away, date: "YYYY-MM-DD",
                           score_home?, score_away?,
                           footystats_url?, fotmob_url?,
                           footystats_country?, home_slug?, away_slug?,
                           name_variants?}]

Options:
  --n 5                    recent matches per team (team mode)
  --sources footystats,fotmob
  --out out.json           output JSON (rows + merged + dropped + costs)
  --cache-dir cache        match rows cached forever; team pages 24h
  --budget 300             max credits this run may spend (hard cap 1000)
  --dry-run                estimate + credit check only, fetch nothing

Refusals (exit 2): more than 40 teams; estimate over budget; estimate
over remaining credits. A 402 mid-run (OutOfCredits) stops the run and
still writes the partial output with what finished.
"""

import argparse
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import xg_fetcher as xf

HARD_BUDGET_CAP = 1000  # Free tier is 1000 credits/month; never exceed in one run.


def _parse_date(text):
    y, m, d = (int(p) for p in text.split("-"))
    return date(y, m, d)


def run_teams(teams, n, sources, cache):
    rows, dropped = [], []
    for team in teams:
        name = team.get("name")
        if "footystats" in sources and team.get("footystats_team_url"):
            r, d = xf.fetch_team_recent_footystats(
                team["footystats_team_url"], n=n, cache=cache, team=name)
            rows.extend(r)
            dropped.extend(d)
        if "fotmob" in sources and team.get("fotmob_team_url"):
            r, d = xf.fetch_team_recent_fotmob(
                team["fotmob_team_url"], n=n, cache=cache, team=name)
            rows.extend(r)
            dropped.extend(d)
    return rows, dropped


def run_fixtures(fixtures, sources, cache):
    rows, dropped = [], []
    for fx in fixtures:
        wanted = {
            "home": fx["home"], "away": fx["away"],
            "fixture_date": _parse_date(fx["date"]),
            "score_home": fx.get("score_home"),
            "score_away": fx.get("score_away"),
            "name_variants": fx.get("name_variants"),
        }
        if "footystats" in sources:
            url = fx.get("footystats_url")
            if url is None and fx.get("footystats_country"):
                url = xf.footystats_h2h_url(
                    fx["footystats_country"],
                    xf.slugify(fx.get("home_slug") or fx["home"]),
                    xf.slugify(fx.get("away_slug") or fx["away"]))
            if url:
                cached = cache.get_match("footystats", url) if cache else None
                if cached is not None:
                    rows.append(cached)
                else:
                    try:
                        row, drop = xf.fetch_match(
                            "footystats", url, wanted=wanted)
                    except (xf.ParseError, xf.ToolError) as e:
                        row, drop = None, {"url": url, "reason": str(e)[:120]}
                    if row is not None:
                        rows.append(row)
                        if cache is not None:
                            cache.put_match("footystats", url, row)
                    elif drop is not None:
                        dropped.append(drop)
        if "fotmob" in sources and fx.get("fotmob_url"):
            url = fx["fotmob_url"]
            cached = cache.get_match("fotmob", url) if cache else None
            if cached is not None:
                rows.append(cached)
            else:
                try:
                    row, drop = xf.fetch_match("fotmob", url, wanted=wanted)
                except (xf.ParseError, xf.ToolError) as e:
                    row, drop = None, {"url": url, "reason": str(e)[:120]}
                if row is not None:
                    rows.append(row)
                    if cache is not None:
                        cache.put_match("fotmob", url, row)
                elif drop is not None:
                    dropped.append(drop)
    return rows, dropped


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--teams", help="JSON list of teams (team mode)")
    group.add_argument("--fixtures", help="JSON list of fixtures (fixture mode)")
    ap.add_argument("--n", type=int, default=xf.DEFAULT_RECENT_N)
    ap.add_argument("--sources", default="footystats",
                    help="comma list: footystats,fotmob (default: footystats)")
    ap.add_argument("--out", required=True, help="output JSON path")
    ap.add_argument("--cache-dir", default="cache")
    ap.add_argument("--budget", type=int, default=xf.DEFAULT_CREDIT_BUDGET)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    for s in sources:
        if s not in ("footystats", "fotmob"):
            ap.error(f"unknown source: {s}")
    if args.budget > HARD_BUDGET_CAP:
        ap.error(f"--budget {args.budget} exceeds the hard cap {HARD_BUDGET_CAP}")

    if args.teams:
        with open(args.teams) as f:
            targets = json.load(f)
        n_teams = len(targets)
        if n_teams > xf.MAX_TEAMS_PER_RUN:
            print(f"REFUSED: {n_teams} teams exceeds the {xf.MAX_TEAMS_PER_RUN} "
                  f"team cap for one run (full-board coverage is out of "
                  f"scope). Split the run.", file=sys.stderr)
            return 2
        estimate = xf.estimate_cost(n_teams, n=args.n, sources=sources)
        mode = "teams"
    else:
        with open(args.fixtures) as f:
            targets = json.load(f)
        n_teams = 0
        estimate = xf.estimate_cost(0, sources=sources,
                                    n_fixtures=len(targets))
        mode = "fixtures"

    try:
        usage_before = xf.credit_guard(estimate, budget=args.budget)
    except xf.FetchRefused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    except (xf.OutOfCredits, xf.AuthFailed) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2

    print(f"credit check: remaining={usage_before.get('remainingCredits')} "
          f"plan={usage_before.get('planCredits')} estimate={estimate}")
    if args.dry_run:
        print("dry-run: fetched nothing.")
        return 0

    cache = xf.Cache(os.path.join(args.cache_dir, "xg_cache.json"))
    rows, dropped = [], []
    stopped_early = None
    try:
        if mode == "teams":
            rows, dropped = run_teams(targets, args.n, sources, cache)
        else:
            rows, dropped = run_fixtures(targets, sources, cache)
    except xf.OutOfCredits as e:
        stopped_early = str(e)
        print(f"STOPPED MID-RUN: {e}", file=sys.stderr)
    except xf.AuthFailed as e:
        stopped_early = str(e)
        print(f"STOPPED MID-RUN: {e}", file=sys.stderr)
    finally:
        cache.save()

    try:
        usage_after = xf.credit_usage()
    except Exception as e:  # noqa: BLE001 - the balance meter is unreliable anyway
        usage_after = {"error": str(e)[:120]}

    output = {
        "mode": mode,
        "sources": sources,
        "recent_n": args.n,
        "estimate_credits": estimate,
        "credit_before": usage_before,
        "credit_after": usage_after,
        "stopped_early": stopped_early,
        "rows": rows,
        "merged": xf.merge_rows(rows),
        "dropped": dropped,
    }
    with open(args.out, "w") as f:
        json.dump(output, f, indent=1)
    print(f"wrote {args.out}: {len(rows)} rows, "
          f"{len(output['merged'])} merged matches, {len(dropped)} dropped")
    return 0 if stopped_early is None else 2


if __name__ == "__main__":
    raise SystemExit(main())
