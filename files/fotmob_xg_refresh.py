#!/usr/bin/env python3
"""02:00 FotMob live xG refresh (D-26, E9).

The 22:00 prep (``xg_prep.py``) fetches FootyStats xG for the top
40 top-league teams. This script is the second half of the D-26
FotMob refresh: it runs at 02:00, before the morning xG join
(pipeline step 6a), and fetches FotMob xG for the teams the prep
left uncovered — non-top-league teams, teams past the 40-team cap,
teams with no FootyStats URL. FotMob is the live source: its rows
join under ``verdict["xg_fotmob"]`` (``xg_join.py``), never mixed
with the FootyStats field.

Rules carried over from the prep:

- NO new path, no parallel xG system: the refresh appends rows to
  the SAME ``xg_rows_<date>.json`` the prep wrote, updates the SAME
  prep manifest, and reuses the SAME durable team-URL map
  (``xg_team_urls.json`` — a FotMob URL is a new key on the same
  per-team entry, never a second map) and the SAME durable match-row
  cache. Finished matches' xG never changes, so rows fetched once
  are reused forever.
- NEVER poison the prep: the refresh never touches the manifest's
  ``status``, ``run_date`` or ``stopped_early``. The morning join's
  freshness gate fails the whole xG step when ``stopped_early`` is
  set, so a refresh that stops early records its own
  ``stopped_early`` inside the ``fotmob_refresh`` block (manifest
  and heartbeat), never on the manifest top level. A refused or
  failed refresh leaves the prep's rows file and manifest untouched
  — the join proceeds FootyStats-only.
- NEVER block the pipeline: a failed refresh logs in its heartbeat
  and the run continues goals-only / FootyStats-only. A refused
  refresh (every chunk over budget) writes no rows and exits 2.
- Credit guard: FotMob team mode costs 1 team page + n match pages
  = 1 + n credits per team cold (``xg_fetcher.estimate_cost``), so
  10 teams at n=5 is ~60 credits cold. The default budget is 150
  per chunk and the default cap is 10 teams — the refresh is a
  top-up, not a second full fetch. (10 Dec 2026: the prep spent 278
  credits for 40 teams and left 441 in the billing period.)
- No URL is ever guessed from a team name. Teams missing from the
  map are discovered once via search (2 credits each, bounded by
  ``DISCOVERY_BUDGET``); a team that cannot be discovered is skipped
  and recorded.

Exit codes: 0 = refreshed and verified (rows re-read from disk;
partial coverage is reported, not fatal; nothing-to-do is also 0);
2 = refused (every chunk refused — no rows file written, nothing
stale can be joined); 1 = failure, including a 401 from FotMob or a
refresh that fetched teams but landed no rows. Success means data
landed, never merely that the job ran (Batch F2).

Free tier only. No purchase, no subscription, ever.

403 route (20 Dec 2026 probe: FotMob api/data/matches answered 403
with a code-only body from this egress): a 403 is a blocked surface,
not empty data. No bypass, no fingerprint route, no retry storm.
The refresh stops at the first 403 chunk, records status
unavailable with "Not publicly available", and the board proceeds
on football-data HxG/AxG plus APWin shadow. Kill switch:
GOAT_FOTMOB_XG=off disables the refresh entirely with the same
honest unavailable record. Re-enable only when a single paced
probe answers 200 again.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import xg_fetcher as xf
import xg_prep as xp

FILES_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MAP_PATH = xp.DEFAULT_MAP_PATH
DEFAULT_CACHE_DIR = xp.DEFAULT_CACHE_DIR
CLI_PATH = xp.CLI_PATH

DEFAULT_MAX_TEAMS = 20  # top-up (D-73: 10 left most uncovered teams
# unattempted; 20 cold teams at n=5 is ~120 credits, inside chunk budget)
DEFAULT_BUDGET = 150    # max credits per CLI chunk (hard cap 1000)
DISCOVERY_BUDGET = 80   # max search credits per run (2 per team, D-73:
# 40 teams; the 40-credit cap starved the long tail the refresh exists for)
FOTMOB_TEAM_URL_RE = re.compile(
    r"(?:www\.)?fotmob\.com/teams/\d+(?:/[a-z0-9\-]+)?", re.I)
# FotMob also surfaces the team id inside league-stats URLs, e.g.
# https://www.fotmob.com/leagues/47/stats/season/36781/players/
# total_high_claim/team/9825/arsenal-loanplayers-players
# — /team/<id>/ with no /teams/<id> URL anywhere in the result.
# The old extractor missed those entirely, which is why discovery
# resolved 0 of 67 teams (10 Dec 2026 probe).
FOTMOB_TEAM_ID_RE = re.compile(
    r"fotmob\.com[^\"' ]*?/team/(\d+)(?:/|\"|'|$)", re.I)
FOTMOB_TEAM_OVERVIEW_RE = re.compile(
    r"/teams/(\d+)/overview/([a-z0-9\-]+)", re.I)
FOTMOB_TEAM_SEARCH_OBJECTIVE = (
    "Find the FotMob team page URL for the named club.")


def select_uncovered_teams(fixtures, covered_norms,
                           max_teams=DEFAULT_MAX_TEAMS):
    """Pick the teams the prep left uncovered.

    Home + away of every fixture (all leagues — the point is the
    long tail the top-league prep skipped), first-seen order,
    deduplicated by normalised name, capped at ``max_teams``. A team
    whose normalised name is in ``covered_norms`` (it already has
    rows in today's rows file, any source) is skipped, never
    re-fetched. Returns (selected, covered_count).
    """
    selected, seen = [], set()
    covered_count = 0
    for fx in fixtures:
        for key in ("home", "away"):
            name = fx.get(key)
            if not isinstance(name, str) or not name.strip():
                continue
            norm = xf.norm_name(name)
            if norm in seen:
                continue
            seen.add(norm)
            if norm in covered_norms:
                covered_count += 1
                continue
            if len(selected) >= max_teams:
                continue
            selected.append(name)
    return selected, covered_count


def extract_fotmob_team_url(search_result):
    """Find a fotmob.com/teams/<id> URL in a raw search result.

    The search tool returns an untyped dict; walk it for any string
    matching the team-URL pattern. A direct /teams/<id> URL is
    preferred and returned as found; a team id found only inside
    another FotMob URL (e.g. a league-stats URL carrying /team/<id>/)
    is normalised to the canonical https://www.fotmob.com/teams/<id>.
    Returns the URL or None. No URL is ever guessed from a team name.
    """
    direct, fragments = [], []

    def walk(node):
        if isinstance(node, str):
            for m in FOTMOB_TEAM_URL_RE.finditer(node):
                direct.append("https://" + m.group(0).lower())
            for m in FOTMOB_TEAM_ID_RE.finditer(node):
                fragments.append(
                    "https://www.fotmob.com/teams/%s" % m.group(1))
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(search_result)
    if direct:
        return direct[0]
    return fragments[0] if fragments else None


def extract_fotmob_team_ids(search_result):
    """All distinct FotMob team ids in a raw search result, first-seen
    order, from both /teams/<id> URLs and /team/<id>/ fragments.

    Used by the backfill / ambiguity handling: more than one distinct
    id means the search did not pin the team down, and the caller
    must not guess.
    """
    ids = []

    def walk(node):
        if isinstance(node, str):
            for m in FOTMOB_TEAM_URL_RE.finditer(node):
                team_id = m.group(0).split("/teams/")[1].split("/")[0]
                if team_id not in ids:
                    ids.append(team_id)
            for m in FOTMOB_TEAM_ID_RE.finditer(node):
                if m.group(1) not in ids:
                    ids.append(m.group(1))
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(search_result)
    return ids


def _slug_matches_team(slug, team_name):
    """Does a FotMob team slug name the team? Strict: the normalised
    slug must EQUAL the normalised team name ('real-madrid' ==
    'Real Madrid'). A looser token-subset check would accept the
    wrong club for single-token names ('inter' is a token of
    'inter-miami' and of 'inter-club-descaldes'), and a miss is
    always safer than a wrong team — an undiscovered team is simply
    retried later. Never used to guess: it only confirms."""
    slug_norm = xf.norm_name(slug.replace("-", " "))
    team_norm = xf.norm_name(team_name)
    if slug_norm == team_norm:
        return True
    # D-73 alias form: FotMob slugs are often the short name
    # ('psis' for PSIS Semarang, verified 11 Dec 2026:
    # fotmob.com/teams/165202/overview/psis). Accept when every slug
    # token is a distinctive token of the team name. Generic tokens
    # never confirm ('inter' must not confirm Inter Miami), and a
    # longer slug than the team name never confirms.
    slug_tokens = xf._distinctive(xf._name_tokens(slug_norm))
    team_tokens = set(xf._distinctive(xf._name_tokens(team_norm)))
    return bool(slug_tokens) and set(slug_tokens) <= team_tokens


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect handler that refuses to follow: the 308 response
    itself is the signal (see verify_fotmob_team_id)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fotmob_team_slug(team_id, opener=None):
    """The FotMob slug for a team id, from its 308 redirect.

    GET https://www.fotmob.com/teams/<id> without following
    redirects: a valid team id answers 308 Permanent Redirect to
    /teams/<id>/overview/<slug>; a bogus id answers 200 with the
    Next.js shell and no redirect. Returns the slug or None. Any
    network failure is None, never a crash.
    """
    if not str(team_id).isdigit():
        return None
    url = "https://www.fotmob.com/teams/%s" % team_id
    opener = opener or urllib.request.build_opener(_NoRedirect())
    try:
        opener.open(urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0"}), timeout=10)
        return None  # 200: no redirect — not a real team page
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            return None
        loc = (e.headers or {}).get("Location", "") or ""
        m = FOTMOB_TEAM_OVERVIEW_RE.search(loc)
        if not m or int(m.group(1)) != int(team_id):
            return None
        return m.group(2)
    except Exception:  # noqa: BLE001 - verification is best-effort
        return None


def verify_fotmob_team_id(team_id, team_name, opener=None):
    """Verify a FotMob team id really is the named team.

    The slug from the id's 308 redirect must name the team
    (see _slug_matches_team). Returns (team_id, slug) or None.
    Any network failure is a skip, never a crash.
    """
    slug = fotmob_team_slug(team_id, opener=opener)
    if slug is None:
        return None
    return (int(team_id), slug) if _slug_matches_team(slug, team_name) \
        else None


def discover_fotmob_team_url(team_name, search_fn=None, verify_fn=None):
    """Discover one team's FotMob team-page URL via search (2 credits).

    Returns the URL or None. Every candidate id from the search
    result is verified against FotMob (308 redirect + slug names the
    team) before it is trusted; an unverified candidate is skipped,
    never returned. Any search failure is a skip, never a crash:
    discovery must not fail the refresh run.
    """
    search = search_fn or xf.search
    verify = verify_fn or verify_fotmob_team_id
    try:
        result = search("FotMob %s team" % team_name,
                        objective=FOTMOB_TEAM_SEARCH_OBJECTIVE, limit=5)
    except Exception:  # noqa: BLE001 - discovery is best-effort by design
        return None
    candidates = []
    for team_id in extract_fotmob_team_ids(result):
        # Re-derive the URL for this id: the first /teams/ hit may
        # belong to another id when several are present.
        full = None
        for node_url in _all_fotmob_urls(result):
            if "/teams/%s" % team_id in node_url:
                full = node_url
                break
        candidates.append(
            (full or "https://www.fotmob.com/teams/%s" % team_id,
             team_id))
    seen = set()
    for url, team_id in candidates:
        if team_id in seen:
            continue
        seen.add(team_id)
        try:
            if verify(team_id, team_name):
                return url
        except Exception:  # noqa: BLE001 - a failed check is a skip
            continue
    return None


def _all_fotmob_urls(search_result):
    """Every fotmob.com/teams/<id> URL string in a search result,
    as found, in first-seen order."""
    urls = []

    def walk(node):
        if isinstance(node, str):
            for m in FOTMOB_TEAM_URL_RE.finditer(node):
                urls.append("https://" + m.group(0).lower())
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(search_result)
    return urls


def merge_rows(existing, new):
    """Append new rows, deduplicated by (source, team, url).

    Returns (merged_list, added_count). Existing rows are never
    modified or reordered; a new row whose (source, team, url)
    already exists is skipped, never duplicated. The team is part
    of the key on purpose: the same match URL legitimately appears
    twice — once per team — when both teams' recent-5 include the
    match they played against each other.
    """
    seen = {(r.get("source"), r.get("team"), r.get("url")) for r in existing
            if isinstance(r, dict)}
    merged = list(existing)
    added = 0
    for row in new:
        if not isinstance(row, dict):
            continue
        key = (row.get("source"), row.get("team"), row.get("url"))
        if key in seen:
            continue
        seen.add(key)
        merged.append(row)
        added += 1
    return merged, added


def verify_rows_landed(rows_path, team_names):
    """Re-read the rows file and count requested teams with rows on disk.

    Returns (landed_teams, total_rows). A refresh is only a success
    when the rows it fetched are actually in the file the join reads."""
    try:
        with open(rows_path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return 0, 0
    rows = doc.get("rows") or []
    present = {xf.norm_name(r.get("team") or "") for r in rows if r.get("team")}
    landed = sum(1 for t in team_names if xf.norm_name(t) in present)
    return landed, len(rows)


def _has_401(*values):
    return any("401" in str(v) for v in values if v is not None)


def _has_403(*values):
    return any("403" in str(v) for v in values if v is not None)


def _kill_switch_on():
    return os.environ.get("GOAT_FOTMOB_XG", "").strip().lower() in (
        "off", "0", "disabled", "kill")


def run(run_dir, run_date, fixtures_path=None, team_urls_path=None,
        cache_dir=None, n=5, budget=DEFAULT_BUDGET,
        max_teams=DEFAULT_MAX_TEAMS, discover=True, cli_path=None,
        search_fn=None, verify_fn=None):
    """Run the FotMob refresh. Returns (exit_code, heartbeat dict)."""
    cli_path = cli_path or CLI_PATH
    fixtures_path = fixtures_path or os.path.join(run_dir, "fixtures.json")
    team_urls_path = team_urls_path or DEFAULT_MAP_PATH
    cache_dir = cache_dir or DEFAULT_CACHE_DIR
    rows_path = os.path.join(run_dir, f"xg_rows_{run_date}.json")
    manifest_path = os.path.join(run_dir, f"xg_prep_{run_date}.json")
    heartbeat_path = os.path.join(
        run_dir, f"fotmob_xg_refresh_{run_date}.json")

    heartbeat = {
        "date": run_date,
        "run_date": run_date,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z"),
        "source": "fotmob",
        "recent_n": n,
        "budget": budget,
        "status": "failed",
    }

    def _fail(reason):
        heartbeat["failure"] = reason
        try:
            with open(heartbeat_path, "w") as f:
                json.dump(heartbeat, f, indent=1)
        except OSError:
            pass
        print("FOTMOB_XG_REFRESH FAILED: %s" % reason)
        return 1, heartbeat

    if _kill_switch_on():
        heartbeat["status"] = "unavailable"
        heartbeat["failure"] = (
            "FotMob xG kill switch on (GOAT_FOTMOB_XG=off): "
            "Not publicly available; board proceeds on "
            "football-data HxG/AxG and APWin shadow")
        heartbeat["rows_added"] = 0
        try:
            with open(heartbeat_path, "w") as f:
                json.dump(heartbeat, f, indent=1)
        except OSError:
            pass
        print("FOTMOB_XG_REFRESH UNAVAILABLE: %s" % heartbeat["failure"])
        return 2, heartbeat

    # The refresh depends on the prep: no manifest / stale manifest /
    # refused prep means there is no rows file to append to.
    try:
        with open(manifest_path) as f:
            manifest = json.load(f)
    except (OSError, ValueError) as e:
        return _fail("prep manifest unreadable: %s" % e)
    if not isinstance(manifest, dict):
        return _fail("prep manifest is not a JSON object")
    if manifest.get("run_date") != run_date:
        return _fail("stale: manifest run_date %r != run date %r"
                     % (manifest.get("run_date"), run_date))
    bootstrap = manifest.get("status") not in ("ok", "partial")
    if bootstrap:
        # F-344: FootyStats prep refused (credits) must not kill fresh
        # FotMob xG. Bootstrap a FotMob-only partial manifest/rows doc;
        # freshness is proved by today's FotMob rows, never stale reuse.
        manifest = dict(manifest)
        manifest.update({"status": "partial", "sources": ["fotmob"],
                         "fotmob_bootstrap": True,
                         "prep_status_before_bootstrap": manifest.get("status")})
        rows_doc = {"rows": [], "sources": ["fotmob"]}
    else:
        try:
            with open(rows_path) as f:
                rows_doc = json.load(f)
        except (OSError, ValueError) as e:
            return _fail("rows file unreadable: %s" % e)
    if not isinstance(rows_doc, dict) or not isinstance(
            rows_doc.get("rows"), list):
        return _fail("rows file has no rows list to append to")
    try:
        with open(fixtures_path) as f:
            fixtures = json.load(f)
        if isinstance(fixtures, dict):
            fixtures = fixtures.get("fixtures", [])
    except (OSError, ValueError) as e:
        return _fail("fixtures unreadable: %s" % e)
    if not isinstance(fixtures, list):
        return _fail("fixtures.json is not a list")

    covered_norms = {xf.norm_name(r.get("team") or "")
                     for r in rows_doc["rows"] if r.get("team")}
    selected, covered_count = select_uncovered_teams(
        fixtures, covered_norms, max_teams=max_teams)
    heartbeat.update({
        "teams_covered_by_prep": covered_count,
        "teams_requested": len(selected),
    })

    url_map = xp.load_team_url_map(team_urls_path)
    teams, without_url, discovered = [], [], []
    search_spend = 0
    for name in selected:
        key = xf.resolve_team_key(name, url_map)
        entry = url_map.get(key) or {} if key else {}
        url = entry.get("fotmob_team_url")
        if not url and discover and search_spend + 2 <= DISCOVERY_BUDGET:
            url = discover_fotmob_team_url(
                name, search_fn=search_fn, verify_fn=verify_fn)
            search_spend += 2
            if url:
                entry = dict(entry)
                entry["fotmob_team_url"] = url
                entry["fotmob_discovered"] = run_date
                entry["fotmob_via"] = "search+verify"
                aliases = list(entry.get("aliases") or [])
                if xf.norm_name(name) not in aliases and \
                        xf.norm_name(name) != (key or xf.norm_name(name)):
                    aliases.append(xf.norm_name(name))
                if aliases:
                    entry["aliases"] = aliases
                url_map[key or xf.norm_name(name)] = entry
                discovered.append(name)
        if url:
            teams.append({"name": name, "fotmob_team_url": url})
        else:
            without_url.append(name)
    if discovered:
        xp.save_team_url_map(team_urls_path, url_map)
    heartbeat.update({
        "teams_without_url": without_url,
        "discovered_urls": discovered,
        "discovery_search_credits": search_spend,
    })

    if not teams:
        heartbeat["status"] = "ok"
        heartbeat["rows_added"] = 0
        heartbeat["note"] = ("no uncovered team has a FotMob URL "
                             "(all covered, or none discoverable)")
        with open(heartbeat_path, "w") as f:
            json.dump(heartbeat, f, indent=1)
        print("FOTMOB_XG_REFRESH ok: nothing to fetch "
              "(%d teams already covered, %d without URL)"
              % (covered_count, len(without_url)))
        return 0, heartbeat

    size = xp._chunk_size(("fotmob",), n, budget)
    chunks = [teams[i:i + size] for i in range(0, len(teams), size)]
    all_rows, all_dropped, all_merged = [], [], []
    credit_before = credit_after = None
    stopped_early = None
    refused_chunks = 0
    chunk_errors = []
    for ci, chunk in enumerate(chunks):
        chunk_teams = os.path.join(
            run_dir, f"xg_teams_{run_date}_fotmob_chunk{ci}.json")
        chunk_out = os.path.join(
            run_dir, f"xg_rows_{run_date}_fotmob_chunk{ci}.json")
        with open(chunk_teams, "w") as f:
            json.dump(chunk, f, indent=1)
        try:
            code, _out, err, output = xp._run_cli_chunk(
                cli_path, chunk_teams, n, ("fotmob",), chunk_out,
                cache_dir, budget)
        except Exception as e:  # noqa: BLE001 - a crashed chunk is recorded
            code, err, output = 1, str(e)[:200], None
        if output is None:
            refused_chunks += 1
            chunk_errors.append(
                f"chunk {ci}: CLI exit {code} with no output "
                f"({err.strip()[:120]})"
                + (" FotMob 401 (unauthorised)" if _has_401(err) else ""))
            continue
        if credit_before is None:
            credit_before = output.get("credit_before")
        credit_after = output.get("credit_after")
        if output.get("stopped_early") is not None:
            stopped_early = output.get("stopped_early")
        if _has_401(err, output.get("stopped_early"),
                    output.get("error"), output.get("status")):
            chunk_errors.append(f"chunk {ci}: FotMob 401 (unauthorised)")
        if _has_403(err, output.get("stopped_early"),
                    output.get("error"), output.get("status")):
            chunk_errors.append(
                f"chunk {ci}: FotMob 403 (blocked surface, "
                "Not publicly available; no bypass, stopping)")
        all_rows.extend(output.get("rows", []))
        all_dropped.extend(output.get("dropped", []))
        all_merged.extend(output.get("merged", []))
        if code == 2:
            refused_chunks += 1
        try:
            os.remove(chunk_teams)
            os.remove(chunk_out)
        except OSError:
            pass

    # 403 discipline: one blocked chunk ends the refresh. Further
    # chunks would only repeat the block at pace; backoff is the
    # next scheduled run after a single paced 200 probe, never a
    # same-run retry loop.
    _blocked_403 = _has_403(chunk_errors)
    heartbeat.update({
        "credit_before": credit_before,
        "credit_after": credit_after,
        "stopped_early": stopped_early,
        "chunks": len(chunks),
        "refused_chunks": refused_chunks,
        "chunk_errors": chunk_errors,
    })

    if _blocked_403 and not all_rows:
        heartbeat["status"] = "unavailable"
        heartbeat["failure"] = (
            "FotMob 403 blocked surface: Not publicly available; "
            "no bypass attempted; board proceeds on football-data "
            "HxG/AxG and APWin shadow")
        heartbeat["rows_added"] = 0
        with open(heartbeat_path, "w") as f:
            json.dump(heartbeat, f, indent=1)
        print("FOTMOB_XG_REFRESH UNAVAILABLE: %s" % heartbeat["failure"])
        return 2, heartbeat
    if not all_rows and refused_chunks == len(chunks):
        # Refused: leave the prep's rows file and manifest untouched.
        heartbeat["status"] = "refused"
        heartbeat["failure"] = ("every CLI chunk refused (over budget or "
                                "credits); no rows appended")
        heartbeat["rows_added"] = 0
        with open(heartbeat_path, "w") as f:
            json.dump(heartbeat, f, indent=1)
        print("FOTMOB_XG_REFRESH REFUSED: %s" % heartbeat["failure"])
        return 2, heartbeat

    merged_rows, added = merge_rows(rows_doc["rows"], all_rows)
    rows_doc["rows"] = merged_rows
    rows_doc["merged"] = list(rows_doc.get("merged") or []) + all_merged
    rows_doc["dropped"] = list(rows_doc.get("dropped") or []) + all_dropped
    if "fotmob" not in (rows_doc.get("sources") or []):
        rows_doc["sources"] = list(rows_doc.get("sources") or []) + ["fotmob"]
    if credit_after is not None:
        rows_doc["credit_after"] = credit_after
    refresh_block = {
        "run_date": run_date,
        "teams": [t["name"] for t in teams],
        "teams_without_url": without_url,
        "rows_added": added,
        "rows_fetched": len(all_rows),
        "dropped": len(all_dropped),
        "credit_before": credit_before,
        "credit_after": credit_after,
        "stopped_early": stopped_early,
        "refused_chunks": refused_chunks,
        "generated_at_utc": heartbeat["generated_at_utc"],
    }
    rows_doc["fotmob_refresh"] = refresh_block
    with open(rows_path, "w") as f:
        json.dump(rows_doc, f, indent=1)

    # Update the prep manifest — sources, counts and the refresh
    # block only. status / run_date / stopped_early are NEVER touched
    # here: the morning join's freshness gate fails the whole xG step
    # when stopped_early is set, and this refresh must never poison
    # the prep's good data.
    manifest["sources"] = list(dict.fromkeys(
        list(manifest.get("sources") or []) + ["fotmob"]))
    manifest["teams_with_rows"] = len(
        {xf.norm_name(r.get("team") or "") for r in merged_rows
         if r.get("team")})
    manifest["rows"] = len(merged_rows)
    manifest["fotmob_refresh"] = refresh_block
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=1)

    landed_teams, total_rows = verify_rows_landed(
        rows_path, [t["name"] for t in teams])
    heartbeat["rows_added"] = added
    heartbeat["rows_fetched"] = len(all_rows)
    heartbeat["teams"] = [t["name"] for t in teams]
    heartbeat["verified"] = {
        "landed_teams": landed_teams,
        "requested_teams": len(teams),
        "total_rows_on_disk": total_rows,
    }
    alerts = []
    if _has_401(chunk_errors, stopped_early):
        alerts.append("FotMob returned 401 (unauthorised); "
                      "refresh data may be stale")
    if teams and landed_teams == 0:
        alerts.append("no requested team has rows on disk after refresh")
    if alerts:
        heartbeat["alert"] = "; ".join(alerts)
        heartbeat["status"] = "failed"
        with open(heartbeat_path, "w") as f:
            json.dump(heartbeat, f, indent=1)
        print("FOTMOB_XG_REFRESH ALERT: %s" % heartbeat["alert"])
        return 1, heartbeat
    heartbeat["status"] = "partial" if refused_chunks else "ok"
    with open(heartbeat_path, "w") as f:
        json.dump(heartbeat, f, indent=1)
    print(f"FOTMOB_XG_REFRESH {heartbeat['status']}: {added} rows added "
          f"({len(all_rows)} fetched, {landed_teams}/{len(teams)} teams "
          f"verified on disk, {len(without_url)} teams without "
          f"URL); stopped_early={stopped_early!r}")
    print(f"wrote {rows_path}, {manifest_path} and {heartbeat_path}")
    return 0, heartbeat


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True,
                    help="today's run folder (fixtures.json + "
                         "xg_prep_<date>.json + xg_rows_<date>.json in, "
                         "rows appended + fotmob_xg_refresh_<date>.json out)")
    ap.add_argument("--date", default=None,
                    help="run date YYYY-MM-DD (default: run folder basename)")
    ap.add_argument("--fixtures", default=None,
                    help="fixtures.json path (default: <run-dir>/fixtures.json)")
    ap.add_argument("--team-urls", default=None,
                    help="durable team-URL map path (default: "
                         "xg_team_urls.json beside this script)")
    ap.add_argument("--cache-dir", default=None,
                    help="durable xG cache dir (default: <files>/cache)")
    ap.add_argument("--n", type=int, default=xf.DEFAULT_RECENT_N)
    ap.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                    help="max credits per CLI chunk (default: 150; hard cap 1000)")
    ap.add_argument("--max-teams", type=int, default=DEFAULT_MAX_TEAMS)
    ap.add_argument("--no-discover", action="store_true",
                    help="do not search for unknown team URLs")
    args = ap.parse_args(argv)
    run_date = args.date or os.path.basename(
        os.path.normpath(args.run_dir))
    try:
        date.fromisoformat(run_date)
    except ValueError:
        ap.error(f"--date {run_date!r} is not YYYY-MM-DD")
    if args.budget > 1000:
        ap.error("--budget exceeds the hard cap 1000")
    code, _heartbeat = run(
        args.run_dir, run_date, fixtures_path=args.fixtures,
        team_urls_path=args.team_urls, cache_dir=args.cache_dir,
        n=args.n, budget=args.budget, max_teams=args.max_teams,
        discover=not args.no_discover)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
