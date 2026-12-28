#!/usr/bin/env python3
"""Inventory widening: full-market detail for every fixture (F-325).

Audit 11 Dec 2026: corners markets existed on only 23/189 fixtures,
median detail inventory 75 markets vs median listing totalMarketSize
84. The binding constraint is mostly the book's own catalogue: low
fixtures are offered Main/Goals/Half/Combo only (~67 markets), and
corners/bookings/players groups appear only on large-catalogue
fixtures. Widening therefore cannot invent offered markets. What it
must guarantee, and what was missing:

1. Every fixture gets the full detail fetch (factsCenter/event), not
   listing-level markets (the sweep listing carries 9 market ids and
   never corners).
2. A fixture whose detail came back empty or far below its listing
   size is re-fetched once, paced and budget-capped, and the union of
   markets is kept -- a truncated/rate-limited first read must not
   silently narrow the priced pool.
3. The largest-catalogue fixtures with no Corners group get one
   capped, paced re-fetch probe, whatever their listing size. The
   old rule only probed listings of 250 markets or more, so on
   24 Dec 2026 (largest listing 229, corners on one of fifty-six
   fixtures) nothing was probed and thin catalogue was recorded as
   a finding. Catalogue size alone does not prove the book offered
   no corners: on 23 Dec corners appeared on fixtures listing 203
   to 209 markets. A fixture is ``no_corners_unconfirmed`` until a
   probe re-fetch still shows no Corners group; only then is it
   ``not_offered_confirmed``. Unprobed fixtures stay unconfirmed,
   named as such, never priced from invented lines.
4. Coverage is accounted per fixture and per board: detail vs listing
   counts, groups present, corners market offered or not, and
   corner statistics present or not, printed side by side. Corner
   statistics without a corner market cannot become a bookable
   leg, and the board face must show that distinction instead of
   leaving it to be discovered by audit.

Rate budget: Stage 1 already spends one event call per fixture.
Widening adds at most ``GOAT_INVENTORY_WIDEN_BUDGET`` extra calls
(default 80) at ``GOAT_INVENTORY_WIDEN_PACE_S`` seconds apart
(default 1.0; prep_snapshot_odds evidence: 1s pace on a 599-fixture
bulk pass hit bizCode 19411 on ~30%, 3s pace cleared it -- widening
is a small tail pass after Stage 1, so 1s with the 19411 backoff
below is proportionate; raise the pace env on big days). A 19411
body is never merged as odds; it backs off and the fixture keeps its
Stage-1 inventory, named in the report.

CLI (recorded run folder, fail-open per fixture):
    python3 inventory_widening.py <run-dir> [--dry-run]
reads events.json, re-fetches widening candidates, merges markets,
rewrites events.json and writes inventory_coverage.json.
"""
import json
import os
import stat
import statistics
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

SB = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={}&productId=3"
SB_BIZCODE_OK = 10000
SB_BIZCODE_RATE_LIMIT = 19411
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"

# How many of the largest-catalogue no-corners fixtures get one
# probe re-fetch per widening pass (env
# GOAT_INVENTORY_CORNERS_PROBE_BUDGET overrides). There is no
# listing-size threshold any more: the 250-market gate probed
# nothing on 24 Dec 2026 and recorded an assumption as a finding.
# The probe set is capped and paced like the rest of widening, and
# fixtures outside it stay no_corners_unconfirmed.
CORNERS_PROBE_TOP_N = 10
THIN_RATIO = 0.5
THIN_MIN_LISTING = 40

__all__ = ["classify_fixture", "widening_plan", "merge_markets",
           "coverage_report", "widen_events", "flatten_markets"]


def _markets(ev):
    return ((ev.get("odds") or {}).get("markets")) or []


def _listing(ev):
    v = ev.get("marketCount_listing")
    if v is None:
        v = ev.get("markets")
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _has_corners(markets):
    return any("corner" in (m.get("name") or "").lower()
               or (m.get("group") or "") == "Corners" for m in markets)


_CORNER_STAT_KEYS = ("corner_kicks", "corners_for", "corners_against",
                     "corner_lambda", "corners_lambda",
                     "avg_corners", "corners_per_match")


def _corner_stats_in(obj, depth=0):
    """Bounded search for actual corner statistic values. The odds
    subtree and the match_info coverage flags are not statistics:
    a cornersonly coverage flag with no corner counts behind it
    must not count as corner data present."""
    if depth > 7 or obj is None:
        return False
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = str(k).lower()
            if key in ("odds", "match_info"):
                continue
            if any(tok in key for tok in _CORNER_STAT_KEYS) and \
                    isinstance(v, (int, float, dict, list)) and v:
                return True
            if key == "non_goal_rates" and isinstance(v, dict):
                for side in v.values():
                    if isinstance(side, dict) and side.get("corners"):
                        return True
            if _corner_stats_in(v, depth + 1):
                return True
        return False
    if isinstance(obj, list):
        return any(_corner_stats_in(x, depth + 1) for x in obj[:50])
    return False


def _has_corner_stats(ev):
    for key in ("stats", "enrichment", "non_goal_rates",
                "corners_lambda", "corner_stats", "external"):
        if _corner_stats_in(ev.get(key)):
            return True
    return False


def classify_fixture(ev):
    """Inventory status for one fixture record (events.json shape or
    acquire.py Stage-1 shape). Pure; no fetching."""
    markets = _markets(ev)
    detail = len(markets)
    listing = _listing(ev)
    corners = _has_corners(markets)
    groups = sorted({m.get("group") for m in markets if m.get("group")})
    if detail == 0 and listing > 0:
        status = "missing_detail"          # refetch candidate, first
    elif listing >= THIN_MIN_LISTING and detail < THIN_RATIO * listing:
        status = "thin_detail"             # refetch candidate
    elif corners:
        status = "full_with_corners"
    else:
        # No Corners group in the acquired inventory. That is an
        # observation about this payload, not proof the book
        # offered none: only a probe re-fetch confirms absence.
        status = "no_corners_unconfirmed"
    return {"eventId": ev.get("eventId"), "home": ev.get("home"),
            "away": ev.get("away"), "league": ev.get("league"),
            "detail_markets": detail, "listing_markets": listing,
            "corners_offered": corners,
            "corners_stats_present": _has_corner_stats(ev),
            "groups": groups,
            "status": status}


_PRIORITY = {"missing_detail": 0, "thin_detail": 1, "corners_probe": 2}


def widening_plan(events, budget=None, probe_budget=None):
    """Ordered refetch candidates, capped at budget (default env/80).
    Missing and thin detail come first. Then one capped probe set:
    the largest-catalogue no-corners fixtures, whatever their
    listing size, so absence is tested instead of assumed. The
    rest stay no_corners_unconfirmed. Returns (plan,
    deferred_count); deferred are counted, never dropped silently."""
    if budget is None:
        budget = int(os.environ.get("GOAT_INVENTORY_WIDEN_BUDGET", "80"))
    if probe_budget is None:
        probe_budget = int(os.environ.get(
            "GOAT_INVENTORY_CORNERS_PROBE_BUDGET",
            str(CORNERS_PROBE_TOP_N)))
    rows = [classify_fixture(e) for e in events]
    cands = [c for c in rows if c["status"] in _PRIORITY]
    cands.sort(key=lambda c: (_PRIORITY[c["status"]],
                              -c["listing_markets"]))
    probes = [c for c in rows
              if c["status"] == "no_corners_unconfirmed"]
    probes.sort(key=lambda c: (-c["listing_markets"],
                               -c["detail_markets"]))
    for rank, cand in enumerate(probes[:max(0, probe_budget)], 1):
        probe = dict(cand, status="corners_probe", probe_rank=rank)
        cands.append(probe)
    return cands[:budget], max(0, len(cands) - budget)


def _market_key(m):
    # F-353: specifier is part of market identity; without it distinct
    # lines collapsed and widening destroyed markets (357 on 13 Dec).
    from market_flatten import market_key
    return market_key(m)


def merge_markets(existing, fetched):
    """Union by (id, name, desc, specifier); fetched row wins
    (fresher odds). Returns (merged, added_count)."""
    by_key = {_market_key(m): m for m in existing}
    added = 0
    for m in fetched:
        k = _market_key(m)
        if k not in by_key:
            added += 1
        by_key[k] = m
    return list(by_key.values()), added


def flatten_markets(mkts):
    """Shared flattener (market_flatten.py, F-353): specifier kept,
    inactive outcomes excluded from priced outcomes."""
    from market_flatten import flatten_markets as _flat
    return _flat(mkts)


def _fetch_event(event_id, timeout=30):
    """One paced-by-caller detail fetch. Returns (flat_markets, note);
    flat_markets is None on any failure -- a 19411 or other rejected
    bizCode body is never returned as odds."""
    url = SB.format(quote(event_id, safe=""))
    try:
        r = subprocess.run(["curl", "-s", "-m", str(timeout), "-A", UA, url],
                           capture_output=True, text=True, timeout=timeout + 10)
    except Exception as e:  # transport failure: keep Stage-1 inventory
        return None, f"curl exception: {type(e).__name__}"
    if r.returncode != 0:
        return None, f"curl exit={r.returncode}"
    try:
        js = json.loads(r.stdout)
    except ValueError:
        return None, "unparseable JSON"
    biz = js.get("bizCode") if isinstance(js, dict) else None
    if biz not in (None, SB_BIZCODE_OK):
        return None, f"bizCode={biz} rejected"
    markets = ((js.get("data") or {}).get("markets")) or []
    return flatten_markets(markets), "ok"


def widen_events(events, budget=None, pace_s=None, fetcher=None,
                 sleep=time.sleep, probe_budget=None):
    """Refetch widening candidates and merge markets in place.
    Fail-open per fixture. Returns the widening report dict."""
    if pace_s is None:
        pace_s = float(os.environ.get("GOAT_INVENTORY_WIDEN_PACE_S", "1.0"))
    fetcher = fetcher or _fetch_event
    no_corners_before = sum(
        1 for e in events
        if classify_fixture(e)["status"] == "no_corners_unconfirmed")
    plan, deferred = widening_plan(
        events, budget=budget, probe_budget=probe_budget)
    by_id = {e.get("eventId"): e for e in events}
    results = []
    for i, cand in enumerate(plan):
        ev = by_id.get(cand["eventId"])
        if ev is None:
            continue
        if i:
            sleep(pace_s)
        fetched, note = fetcher(cand["eventId"])
        rec = {"eventId": cand["eventId"], "status_before": cand["status"],
               "detail_before": cand["detail_markets"],
               "listing_markets": cand["listing_markets"],
               "corners_stats_present": cand.get(
                   "corners_stats_present", False),
               "note": note}
        if fetched is None:
            rec["outcome"] = "refetch_failed_kept_stage1"
        else:
            merged, added = merge_markets(_markets(ev), fetched)
            odds = ev.setdefault("odds", {})
            odds["markets"] = merged
            odds["market_count"] = len(merged)
            odds["market_names"] = [m.get("name") for m in merged]
            odds["inventory_widened"] = True
            rec["detail_after"] = len(merged)
            rec["markets_added"] = added
            rec["corners_after"] = _has_corners(merged)
            if cand["status"] in ("corners_probe",
                                  "large_no_corners") \
                    and not rec["corners_after"]:
                # Confirmed only now, after the probe re-fetch.
                # Unprobed fixtures keep no such stamp.
                odds["corners_not_offered_confirmed"] = True
                rec["outcome"] = "not_offered_confirmed"
            elif rec["corners_after"]:
                odds.pop("corners_not_offered_confirmed", None)
                rec["outcome"] = "widened" if added else \
                    "refetched_corners_present"
            elif added:
                rec["outcome"] = "widened"
            else:
                rec["outcome"] = "refetched_no_new_markets"
        results.append(rec)
    probes = [r for r in results
              if r["status_before"] == "corners_probe"]
    return {"candidates": len(plan) + deferred, "attempted": len(results),
            "deferred_over_budget": deferred, "pace_s": pace_s,
            "corners_probe": {
                "no_corners_unconfirmed_before": no_corners_before,
                "probe_attempted": len(probes),
                "confirmed_not_offered": sum(
                    1 for r in probes
                    if r["outcome"] == "not_offered_confirmed"),
                "corners_found_on_probe": sum(
                    1 for r in probes if r.get("corners_after")),
                "probe_failed": sum(
                    1 for r in probes
                    if r["outcome"] == "refetch_failed_kept_stage1"),
                "unprobed_no_corners": max(
                    0, no_corners_before - len(probes)),
            },
            "results": results}


def coverage_report(events):
    """Board-level inventory accounting: counts, medians, groups,
    corners market coverage beside corner statistics coverage, and
    the status split that explains thin days. The two corners
    counts answer different questions: a fixture can carry corner
    statistics and still offer no corner market to book."""
    rows = [classify_fixture(e) for e in events]
    n = len(rows)
    statuses, groups = {}, {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
        for g in r["groups"]:
            groups[g] = groups.get(g, 0) + 1
    corners_market = sum(1 for r in rows if r["corners_offered"])
    corners_stats = sum(1 for r in rows if r["corners_stats_present"])
    return {
        "fixtures": n,
        "corners_offered_fixtures": corners_market,
        "corners_market_fixtures": corners_market,
        "corners_stats_fixtures": corners_stats,
        "corners_stats_without_market_fixtures": sum(
            1 for r in rows if r["corners_stats_present"]
            and not r["corners_offered"]),
        "median_detail_markets": (statistics.median(
            [r["detail_markets"] for r in rows]) if n else 0),
        "median_listing_markets": (statistics.median(
            [r["listing_markets"] for r in rows]) if n else 0),
        "fixtures_by_group": dict(sorted(groups.items())),
        "statuses": dict(sorted(statuses.items())),
        "rows": rows,
    }


def _write_events_atomic(path, data):
    """Write events bytes to path through an exclusive temp inode.

    Inputs: target path and the exact bytes to store. Outputs: none.
    Failure behaviour: the temp is an exclusive mkstemp inode in the
    target folder, so a planted link at the old fixed temp name or
    at the target is never written through. Existing permission
    bits are preserved with special bits masked, a new file gets
    0o644, and a failed write removes only its own temp, keeps the
    old target, and re-raises. No folder is created.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".inventory-widening-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    if not argv:
        print("usage: inventory_widening.py <run-dir> [--dry-run]")
        return 2
    run_dir = argv[0]
    with open(os.path.join(run_dir, "events.json"), encoding="utf-8") as f:
        events = json.load(f)
    before = coverage_report(events)
    plan, deferred = widening_plan(events)
    print(f"fixtures={before['fixtures']} corners_market="
          f"{before['corners_market_fixtures']}/{before['fixtures']} "
          f"corners_stats={before['corners_stats_fixtures']}/"
          f"{before['fixtures']} corners_stats_without_market="
          f"{before['corners_stats_without_market_fixtures']} "
          f"median_detail={before['median_detail_markets']} "
          f"median_listing={before['median_listing_markets']} "
          f"statuses={before['statuses']}")
    print(f"widening candidates={len(plan) + deferred} "
          f"attempting={0 if dry else len(plan)} deferred={deferred}")
    if dry:
        for c in plan:
            print(f"  {c['status']} {c['home']} v {c['away']} "
                  f"detail={c['detail_markets']} listing={c['listing_markets']}")
        return 0
    report = widen_events(events)
    data = json.dumps(events, ensure_ascii=False,
                      indent=1).encode("utf-8")
    _write_events_atomic(os.path.join(run_dir, "events.json"), data)
    after = coverage_report(events)
    out = {"before": {k: v for k, v in before.items() if k != "rows"},
           "widening": report,
           "after": {k: v for k, v in after.items() if k != "rows"}}
    with open(os.path.join(run_dir, "inventory_coverage.json"), "w",
              encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"after: corners_market={after['corners_market_fixtures']}/"
          f"{after['fixtures']} corners_stats="
          f"{after['corners_stats_fixtures']}/{after['fixtures']} "
          f"corners_stats_without_market="
          f"{after['corners_stats_without_market_fixtures']} "
          f"probe={report['corners_probe']} "
          f"median_detail={after['median_detail_markets']} "
          f"statuses={after['statuses']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
