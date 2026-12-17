#!/usr/bin/env python3
"""Weekly xG re-probe of the reachable SportyBet / Sportradar surface.

Gap 3, approved 17 Dec 2026. On 16 Dec 2026 every reachable endpoint
was probed and none carried real xG (0/152 fixtures; APWin shadow
20/152 is the fallback, labelled shadow, never pooled). Endpoints
change without notice, so the probe repeats weekly instead of
resting on one day's answer.

What it does, and only this:
- reuses the endpoint inventory the pipeline already calls
  (acquire.py gismo families + factsCenter event/sportList);
  no new host, no paid data, no key, no login;
- probes ONE sample fixture (deterministic pick from a run folder's
  events.json), one request per endpoint, sequentially, paced;
- scans each response for numeric expected-goals fields and records
  date (WAT), endpoints probed, xG found count and rate, source;
- fails closed: missing sample ids or a missing events file writes
  no record at all; a 429/403 stops the probe at once (no retry, no
  hammering) and the record says incomplete; if every request
  fails the found rate is null, never a claimed 0%;
- never invents xG: not found means "Not publicly available" on
  that endpoint that week, nothing more.

Usage:
  python3 xg_reprobe.py --events <run>/events.json \
      [--out xg_reprobe_latest.json] [--history xg_reprobe_history.jsonl] \
      [--pace-seconds 1.0] [--dry-run]

Exit codes: 0 complete probe (found or not), 2 fail-closed refusal
(no sample / no events), 3 incomplete probe (rate limited or all
requests failed; the record is still written, labelled incomplete).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    WAT = ZoneInfo("Africa/Lagos")
except Exception:  # pragma: no cover
    WAT = timezone(timedelta(hours=1), "WAT")

GISMO = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/{}"
FACTSCENTER = "https://www.sportybet.com/api/ng/factsCenter/{}"
SOURCE = ("Sportradar gismo (stats.fn.sportradar.com/sportybet) + "
          "SportyBet factsCenter, free logged-out surface already "
          "called by acquire.py")

# The gismo families acquire.py already calls, in its call order:
# per-match, per-team (home slot), then the season queries.
_GISMO_QUERIES = [
    ("match_info", "match_info/{match_no}"),
    ("stats_match_form", "stats_match_form/{match_no}"),
    ("match_funfacts", "match_funfacts/{match_no}"),
    ("stats_team_versusrecent",
     "stats_team_versusrecent/{home_uid}/{away_uid}"),
    ("stats_team_nextx", "stats_team_nextx/{home_uid}/5"),
    ("stats_team_info", "stats_team_info/{home_uid}"),
    ("stats_team_averagesquad",
     "stats_team_averagesquad/{home_uid}"),
    ("stats_season_tables", "stats_season_tables/{season_id}"),
    ("stats_season_goals", "stats_season_goals/{season_id}"),
    ("stats_season_overunder", "stats_season_overunder/{season_id}"),
    ("stats_season_fixtures", "stats_season_fixtures/{season_id}"),
    ("stats_season_uniqueteamstats",
     "stats_season_uniqueteamstats/{season_id}"),
    ("stats_season_topgoals", "stats_season_topgoals/{season_id}"),
    ("stats_season_topassists",
     "stats_season_topassists/{season_id}"),
    ("stats_season_injuries", "stats_season_injuries/{season_id}"),
    ("stats_season_referees", "stats_season_referees/{season_id}"),
    ("stats_season_topcards", "stats_season_topcards/{season_id}"),
]
_FACTSCENTER_QUERIES = [
    ("factscenter_event", "event?eventId={event_id}&productId=3"),
    ("factscenter_sport_list", "sportList?productId=3"),
]
_SAMPLE_KEYS = ("event_id", "match_no", "home_uid", "away_uid",
                "season_id")


class ProbeError(Exception):
    """Fail-closed refusal: no record may be written."""


def endpoint_inventory(sample):
    """Deterministic endpoint list for one sample fixture."""
    missing = [k for k in _SAMPLE_KEYS
               if sample.get(k) in (None, "")]
    if missing:
        raise ProbeError(
            "sample fixture lacks ids: " + ", ".join(missing))
    # Ids land in URLs on two fixed hosts; anything that is not a
    # plain id is refused, so a crafted events.json cannot steer
    # the probe to another path or host.
    for key in ("match_no", "home_uid", "away_uid", "season_id"):
        if not re.fullmatch(r"\d+", str(sample[key])):
            raise ProbeError(f"sample {key} is not numeric: "
                             f"{sample[key]!r}")
    if not re.fullmatch(r"sr:match:\d+", str(sample["event_id"])):
        raise ProbeError("sample event_id is not a Sportradar "
                         f"match id: {sample['event_id']!r}")
    inv = [{"name": name, "url": GISMO.format(q.format(**sample))}
           for name, q in _GISMO_QUERIES]
    inv += [{"name": name, "url": FACTSCENTER.format(q.format(**sample))}
            for name, q in _FACTSCENTER_QUERIES]
    return inv


def pick_sample(events):
    """First fixture by eventId carrying every id the probe needs."""
    candidates = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        ids = ((ev.get("stats") or {}).get("ids") or {})
        # events.json drops the internal _match_no before writing;
        # it is the numeric tail of the Sportradar eventId.
        match_no = ev.get("_match_no")
        if match_no in (None, ""):
            m = re.match(r"^sr:match:(\d+)$", str(ev.get("eventId")))
            match_no = m.group(1) if m else None
        sample = {
            "event_id": ev.get("eventId"),
            "match_no": match_no,
            "home_uid": ids.get("home_uid"),
            "away_uid": ids.get("away_uid"),
            "season_id": ids.get("season_id"),
        }
        if all(sample[k] not in (None, "") for k in _SAMPLE_KEYS):
            candidates.append(sample)
    if not candidates:
        raise ProbeError(
            "no fixture in events.json carries match_no, team uids "
            "and season_id; refusing to guess a sample")
    return sorted(candidates, key=lambda s: str(s["event_id"]))[0]


_XG_KEY = re.compile(
    r"^(xg|xga|hxg|axg|expected_?goals?(_for|_against)?|"
    r"expectedgoals(for|against)?)$", re.IGNORECASE)


def find_xg_keys(doc, _path=""):
    """Dotted paths of numeric expected-goals fields in a response.

    A key counts only when its name is an expected-goals name and
    its value (or a home/away child of it) is a number. A label
    mentioning xG is not xG data.
    """
    found = []
    if isinstance(doc, dict):
        for key in sorted(doc, key=str):
            value = doc[key]
            path = f"{_path}.{key}" if _path else str(key)
            if _XG_KEY.match(str(key).strip()):
                if isinstance(value, (int, float)) \
                        and not isinstance(value, bool):
                    found.append(path)
                    continue
                if isinstance(value, dict):
                    for side in ("home", "away"):
                        v = value.get(side)
                        if isinstance(v, (int, float)) \
                                and not isinstance(v, bool):
                            found.append(f"{path}.{side}")
                    continue
            found += find_xg_keys(value, path)
    elif isinstance(doc, list):
        for item in doc:
            found += find_xg_keys(item, _path)
    return found


def _fetch(url, timeout):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0",
                      "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            try:
                return resp.status, json.loads(body)
            except ValueError:
                return resp.status, None
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return None, None


def probe(sample, fetch=_fetch, pace_seconds=1.0, sleep=time.sleep,
          timeout=25, date=None):
    """Probe each endpoint once, sequentially. Returns the record."""
    inventory = endpoint_inventory(sample)
    rows, rate_limited = [], False
    for i, ep in enumerate(inventory):
        if i and pace_seconds:
            sleep(pace_seconds)
        status, doc = fetch(ep["url"], timeout)
        if status in (403, 429):
            rows.append({"endpoint": ep["name"], "url": ep["url"],
                         "http_status": status, "xg_found": False,
                         "xg_keys": []})
            rate_limited = True
            break
        keys = find_xg_keys(doc) if doc is not None else []
        rows.append({"endpoint": ep["name"], "url": ep["url"],
                     "http_status": status,
                     "xg_found": bool(keys), "xg_keys": keys})
    answered = [r for r in rows if r["http_status"] == 200]
    found = sum(1 for r in rows if r["xg_found"])
    if rate_limited:
        status = "rate_limited"
    elif not answered:
        status = "failed"
    else:
        status = "ok"
    return {
        "date": date or datetime.now(WAT).date().isoformat(),
        "source": SOURCE,
        "sample_event_id": sample["event_id"],
        "endpoints_in_inventory": len(inventory),
        "endpoints_probed": len(rows),
        "endpoints_answered": len(answered),
        "xg_found_count": found,
        # Rate is over endpoints that answered; null when none did,
        # so a dead network never reads as "0% xG exists".
        "xg_found_rate": (round(found / len(answered), 4)
                          if answered else None),
        "xg_found_endpoints": [r["endpoint"] for r in rows
                               if r["xg_found"]],
        "status": status,
        "complete": status == "ok" and len(rows) == len(inventory),
        "note": ("xG not found on an endpoint means Not publicly "
                 "available there this week; APWin shadow coverage "
                 "is counted separately on the board and is never "
                 "pooled into this rate."),
        "endpoints": rows,
    }


def _atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Weekly xG re-probe of the reachable "
                    "SportyBet/Sportradar endpoints.")
    ap.add_argument("--events", required=True,
                    help="run folder events.json for the sample ids")
    ap.add_argument("--out", default="xg_reprobe_latest.json")
    ap.add_argument("--history", default="xg_reprobe_history.jsonl")
    ap.add_argument("--pace-seconds", type=float, default=1.0)
    ap.add_argument("--dry-run", action="store_true",
                    help="print the inventory, make no requests, "
                         "write nothing")
    args = ap.parse_args(argv)
    try:
        with open(args.events) as f:
            doc = json.load(f)
        events = doc if isinstance(doc, list) else doc.get("events")
        sample = pick_sample(events)
        inventory = endpoint_inventory(sample)
    except (OSError, ValueError, ProbeError) as e:
        print(f"XG_REPROBE refused (fail closed): {e}",
              file=sys.stderr)
        return 2
    if args.dry_run:
        print(f"XG_REPROBE dry-run: {len(inventory)} endpoints, "
              f"sample {sample['event_id']}, no requests made")
        for ep in inventory:
            print(f"  {ep['name']}: {ep['url']}")
        return 0
    record = probe(sample, pace_seconds=args.pace_seconds)
    _atomic_write(args.out, json.dumps(record, indent=1) + "\n")
    with open(args.history, "a") as f:
        f.write(json.dumps({k: record[k] for k in (
            "date", "source", "endpoints_probed",
            "endpoints_answered", "xg_found_count", "xg_found_rate",
            "xg_found_endpoints", "status", "complete")}) + "\n")
    rate = record["xg_found_rate"]
    print(f"XG_REPROBE {record['date']}: xG found on "
          f"{record['xg_found_count']}/{record['endpoints_answered']} "
          f"answered endpoints "
          f"({'n/a' if rate is None else f'{rate:.1%}'}) "
          f"status={record['status']} complete={record['complete']}")
    return 0 if record["complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
