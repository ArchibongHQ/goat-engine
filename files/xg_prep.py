#!/usr/bin/env python3
"""22:00 prep driver: fetch recent-form xG for tomorrow's candidate teams.

F12 (8 Dec 2026): the xG fetcher landed in the repo (PR #13) but no
daily run ever called it. This script is the prep half of the wiring,
called from the ``daily-oracle-prep`` 22:00 job (new step 8, Phase C):

1. TEAM SELECTION — reads tomorrow's ``fixtures.json`` (the prep
   sweep's output) and picks the candidate teams: home + away of every
   fixture in a top league, deduplicated, first-seen order, capped at
   ``MAX_TEAMS_PER_RUN`` (40 — the fetcher's hard refusal above this;
   the full board is out of scope). Top-leagues-only is the free-tier
   rule (Peter, 8 Dec 2026): the free Firecrawl tier is 1,000
   credits/month and a cold 40-team FootyStats run costs ~440, so the
   board's long tail of lower leagues is skipped, recorded, and never
   silently fetched. The league list is a module constant with a
   ``--leagues`` override; the selection is recorded in the manifest.
2. TEAM-URL MAP — FootyStats club pages live at
   ``footystats.org/clubs/<slug>-<id>`` and the numeric id cannot be
   guessed from the name. The durable map (``xg_team_urls.json`` next
   to this script — club URLs are stable across days, so it is NOT
   per-run) records discovered URLs. Teams missing from the map are
   discovered once via Firecrawl search (2 credits each, bounded by
   ``DISCOVERY_BUDGET``); a team that cannot be discovered is skipped
   and recorded, never guessed.
3. FETCH — invokes ``xg_fetcher_cli.py`` in team mode, FootyStats
   primary only by default (``--sources`` may add FotMob as a separate
   cross-check field — the no-mix rule: never averaged). The team list
   is split into chunks sized so each chunk's cold-start estimate fits
   the run budget (the CLI refuses a chunk over budget); the shared
   cache makes later chunks cheap. The match-row cache lives in a
   DURABLE directory (default ``<files>/cache``), not the daily run
   folder — finished matches' xG never changes, so rows fetched once
   are reused forever and the daily cost is only newly finished
   matches.
4. MANIFEST — writes ``xg_prep_<date>.json`` into the run folder:
   run date, teams requested/selected/skipped/without-URL, discovered
   URLs, sources, budget, credit before/after, stopped_early, rows and
   dropped counts, status ``ok``/``partial``/``refused``/``failed``.
   The morning join (``xg_join.py``) trusts ONLY this manifest for
   freshness: a missing/stale manifest fails the xG step loudly.
   D-56 (10 Dec 2026): the manifest is written at the START of the
   run (status ``started``) and rewritten after every chunk, so a run
   killed mid-fetch still leaves a manifest recording how far it got
   instead of nothing at all; a SIGTERM/SIGINT during the chunk loop
   writes a ``failed`` manifest naming the kill before exiting. A
   missing manifest must mean "the prep never started", never "the
   prep died halfway".

Exit codes: 0 = fetched (partial coverage is reported, not fatal);
2 = refused (every chunk refused over budget/credits — no rows file
written, so nothing stale can be joined); 1 = unexpected failure
(fixtures missing/unparseable, CLI crash). A refused/failed prep
never writes a rows file for today.

Free tier only. No purchase, no subscription, ever.
"""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import xg_fetcher as xf

FILES_DIR = os.path.dirname(os.path.abspath(__file__))
CLI_PATH = os.path.join(FILES_DIR, "xg_fetcher_cli.py")
DEFAULT_MAP_PATH = os.path.join(FILES_DIR, "xg_team_urls.json")
DEFAULT_CACHE_DIR = os.path.join(FILES_DIR, "cache")

# Top leagues only (free-tier rule). SportyBet league names as seen in
# fixtures.json; variants of the same league are both listed because
# the source spelling varies. The list is the operator-tunable surface:
# --leagues overrides it for one run, and the manifest records what
# was actually used.
TOP_LEAGUES = (
    "Premier League",
    "Championship",
    "La Liga", "LaLiga",
    "Serie A",
    "Bundesliga",
    "Ligue 1",
    "Eredivisie",
    "Primeira Liga",
    "Scottish Premiership",
    "Belgian Pro League", "Jupiler Pro League",
    "Super Lig",
    "UEFA Champions League",
    "UEFA Europa League",
    "UEFA Conference League",
)

DEFAULT_MAX_TEAMS = xf.MAX_TEAMS_PER_RUN  # 40; the fetcher refuses more
DEFAULT_BUDGET = xf.DEFAULT_CREDIT_BUDGET  # 300 credits per chunk
DISCOVERY_BUDGET = 80  # max search credits per run (2 per team)
# Longest one CLI chunk may run (D-56, 10 Dec 2026). The 22:00 prep job
# itself times out at 3600 s for the WHOLE job; a chunk that produces
# nothing in 25 minutes is hung, not slow (9 Dec 2026: chunk 0 ate
# ~50 min with no output and the job SIGTERM killed the run at ~65 min
# with no manifest and no rows file). A timed-out chunk is recorded as
# a chunk error and the remaining chunks still run, so one hung chunk
# can no longer eat the whole prep window.
CHUNK_TIMEOUT_SECS = 1500
CLUB_URL_RE = re.compile(r"footystats\.org/clubs/[a-z0-9\-]+-\d+", re.I)


def select_teams(fixtures, leagues=TOP_LEAGUES, max_teams=DEFAULT_MAX_TEAMS):
    """Pick candidate teams from fixtures.json rows.

    Returns (selected, skipped): ``selected`` is the deduplicated team
    names (first-seen order, capped at ``max_teams``); ``skipped`` is
    a list of {"team", "league", "reason"} for teams left out —
    non-top-league, or past the cap. A team is deduplicated by
    normalised name; the first-seen display spelling is kept.
    """
    league_set = {xf.norm_name(lg) for lg in leagues}
    selected, seen = [], set()
    skipped, skipped_seen = [], set()
    for fx in fixtures:
        league = fx.get("league") or ""
        top = xf.norm_name(league) in league_set
        for key in ("home", "away"):
            name = fx.get(key)
            if not isinstance(name, str) or not name.strip():
                continue
            norm = xf.norm_name(name)
            if norm in seen:
                continue
            if not top:
                # Cup-first ordering (F12 review finding): a top-league
                # team whose first fixture is a non-top-league cup tie
                # must NOT be marked seen here, or its later league
                # fixture can never select it. Record the skip once,
                # and let the league fixture supersede it below.
                if norm not in skipped_seen:
                    skipped_seen.add(norm)
                    skipped.append({"team": name, "league": league,
                                    "reason": "non_top_league"})
                continue
            seen.add(norm)
            if len(selected) >= max_teams:
                skipped.append({"team": name, "league": league,
                                "reason": "over_team_cap"})
                continue
            selected.append(name)
    # A team first skipped as non-top-league and later selected keeps
    # no stale skip record (wrong skip reason in the manifest).
    selected_norms = {xf.norm_name(n) for n in selected}
    skipped = [s for s in skipped
               if xf.norm_name(s["team"]) not in selected_norms]
    return selected, skipped


def load_team_url_map(path):
    """Load the durable {norm_name: {footystats_team_url, ...}} map."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    teams = data.get("teams")
    return teams if isinstance(teams, dict) else {}


def save_team_url_map(path, mapping):
    with open(path, "w") as f:
        json.dump({"teams": mapping}, f, indent=1, sort_keys=True)


def extract_club_url(search_result):
    """Find a footystats.org/clubs/<slug>-<id> URL in a raw search result.

    The search tool returns an untyped dict; walk it for any string
    matching the club-URL pattern. Returns the URL (with https scheme)
    or None. No URL is ever guessed from a team name.
    """
    found = []

    def walk(node):
        if isinstance(node, str):
            for m in CLUB_URL_RE.finditer(node):
                found.append("https://" + m.group(0).lower())
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(search_result)
    return found[0] if found else None


def discover_team_url(team_name, search_fn=None):
    """Discover one team's FootyStats club URL via search (2 credits).

    Returns the URL or None. Any search failure is a skip, never a
    crash: discovery must not fail the prep run.
    """
    search = search_fn or xf.search
    try:
        result = search(f"FootyStats {team_name} club",
                        objective=xf.SEARCH_OBJECTIVE, limit=5)
    except Exception:  # noqa: BLE001 - discovery is best-effort by design
        return None
    return extract_club_url(result)


def refusal_balance(err):
    """Remaining credit balance parsed from a CLI refusal, or None.

    12 Dec 2026: chunks estimated at 297/143 credits were refused
    against a remaining balance of 22 and the whole prep died, even
    though a 2-team chunk would have fitted. The balance is in the
    refusal text; parse it so the caller can shrink and retry.
    """
    m = re.search(r"remaining balance\s+(\d+)", err or "")
    return int(m.group(1)) if m else None


def refusal_estimate(err):
    m = re.search(r"estimated cost\s+(\d+)\s+credits", err or "")
    return int(m.group(1)) if m else None


def shrunk_chunk_size(n_teams, estimated_cost, balance):
    """Largest team count whose pro-rata estimate fits ``balance``.

    0 when even one team does not fit (caller stops, truthfully
    refused). Never returns more than n_teams - 1 when shrinking a
    refused chunk, so a retry always makes progress.
    """
    if not n_teams or not estimated_cost or balance is None:
        return 0
    per_team = estimated_cost / float(n_teams)
    fit = int(balance // per_team) if per_team > 0 else 0
    return max(0, min(fit, n_teams - 1)) if n_teams > 1 else 0


def _chunk_size(sources, n, budget):
    """Largest team count whose cold-start estimate fits the budget."""
    per_team = xf.estimate_cost(1, n=n, sources=sources)
    if per_team <= 0:
        return DEFAULT_MAX_TEAMS
    return max(1, budget // per_team)


def _run_cli_chunk(cli_path, teams_file, n, sources, out_path, cache_dir,
                   budget):
    """Run one CLI chunk. Returns (returncode, output dict or None)."""
    cmd = [sys.executable, cli_path, "--teams", teams_file,
           "--n", str(n), "--sources", ",".join(sources),
           "--out", out_path, "--cache-dir", cache_dir,
           "--budget", str(budget)]
    # D-56: bounded by CHUNK_TIMEOUT_SECS, not 3600 — the whole prep job
    # times out at 3600 s, so one chunk must never be allowed to eat it.
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=CHUNK_TIMEOUT_SECS)
    output = None
    try:
        with open(out_path) as f:
            output = json.load(f)
    except (OSError, ValueError):
        output = None
    return proc.returncode, proc.stdout, proc.stderr, output


def _write_manifest(manifest_path, manifest):
    """Write the prep manifest atomically through an exclusive temp.

    A plain open("w") truncates the existing manifest before the new
    JSON lands, so a concurrent reader (the morning join, or a test
    polling for the "started" manifest) can observe an empty/partial
    file and die on JSONDecodeError. Writing a temp file in the same
    directory and renaming it over the manifest means readers only
    ever see a complete old or complete new manifest. A fixed temp
    name could be planted as a hardlink or symlink and written
    through, so the temp file is created exclusively in the target
    folder, flushed and fsynced, given the existing file mode with
    special bits masked (0o644 for a new file or a symlink target),
    then moved over the target with os.replace. The byte format is
    unchanged: indent 1, key order kept, default ascii escaping, no
    trailing newline. A failure removes only this temp and keeps the
    old target, under the existing contract: errors propagate to
    callers, nothing is swallowed.
    """
    folder = os.path.dirname(os.path.abspath(manifest_path))
    try:
        mode = stat.S_IMODE(os.lstat(manifest_path).st_mode) & 0o777
        if os.path.islink(manifest_path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".xg-prep-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, manifest_path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


# --- D-56: kill handling -------------------------------------------------
# The chunk loop is the long phase (tens of minutes); the prep job's own
# timeout kills the process with SIGTERM when it overruns. Without a
# handler the process dies instantly and no manifest is ever written,
# so the morning join can only report "manifest missing" (9 Dec 2026).
# The handler records the kill in the manifest and exits 1, so the
# failure is named, not silent. State lives in this module global so
# the handler can reach the in-progress manifest; run() updates the
# progress counters after every chunk.
_KILL_STATE = {"manifest_path": None, "manifest": None,
               "chunks_done": 0, "rows": 0}
_KILL_OLD_HANDLERS = {}


def _handle_kill(signum, frame):
    """SIGTERM/SIGINT during the chunk loop: record the kill, exit 1."""
    import signal as _signal
    state = _KILL_STATE
    manifest = state.get("manifest")
    if manifest is not None and state.get("manifest_path"):
        manifest["status"] = "failed"
        manifest["failure"] = (
            "killed by %s mid-run after %d chunk(s), %d rows collected; "
            "no rows file written" % (
                _signal.Signals(signum).name, state.get("chunks_done", 0),
                state.get("rows", 0)))
        try:
            _write_manifest(state["manifest_path"], manifest)
        except OSError:
            pass
    raise SystemExit(1)


def _install_kill_handlers(manifest_path, manifest):
    """Install SIGTERM/SIGINT handlers for the chunk loop. No-op when
    not on the main thread (signal.signal raises ValueError there)."""
    import signal as _signal
    _KILL_STATE.update({"manifest_path": manifest_path,
                        "manifest": manifest, "chunks_done": 0, "rows": 0})
    try:
        for sig in (_signal.SIGTERM, _signal.SIGINT):
            _KILL_OLD_HANDLERS[sig] = _signal.getsignal(sig)
            _signal.signal(sig, _handle_kill)
    except (ValueError, OSError, RuntimeError):
        pass


def _restore_kill_handlers():
    """Restore the signal handlers saved by _install_kill_handlers."""
    import signal as _signal
    for sig, old in _KILL_OLD_HANDLERS.items():
        try:
            _signal.signal(sig, old)
        except (ValueError, OSError, RuntimeError):
            pass
    _KILL_OLD_HANDLERS.clear()
    _KILL_STATE.update({"manifest_path": None, "manifest": None,
                        "chunks_done": 0, "rows": 0})


def run(run_dir, run_date, fixtures_path=None, team_urls_path=None,
        cache_dir=None, sources=("footystats",), n=5,
        budget=DEFAULT_BUDGET, max_teams=DEFAULT_MAX_TEAMS,
        leagues=TOP_LEAGUES, discover=True, cli_path=CLI_PATH):
    """Run the prep fetch. Returns (exit_code, manifest dict)."""
    fixtures_path = fixtures_path or os.path.join(run_dir, "fixtures.json")
    team_urls_path = team_urls_path or DEFAULT_MAP_PATH
    cache_dir = cache_dir or DEFAULT_CACHE_DIR
    rows_path = os.path.join(run_dir, f"xg_rows_{run_date}.json")
    manifest_path = os.path.join(run_dir, f"xg_prep_{run_date}.json")
    teams_path = os.path.join(run_dir, f"xg_teams_{run_date}.json")

    manifest = {
        "date": run_date,
        "run_date": run_date,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z"),
        "sources": list(sources),
        "recent_n": n,
        "budget": budget,
        "leagues": list(leagues),
        # D-56: "started" until the run proves otherwise — the manifest
        # is written at start (below), so a killed run still leaves a
        # manifest; every failure path below sets "failed"/"refused".
        "status": "started",
    }
    try:
        with open(fixtures_path) as f:
            fixtures = json.load(f)
        if isinstance(fixtures, dict):
            fixtures = fixtures.get("fixtures", [])
    except (OSError, ValueError) as e:
        manifest["status"] = "failed"
        manifest["failure"] = f"fixtures unreadable: {e}"
        _write_manifest(manifest_path, manifest)
        print(f"XG_PREP FAILED: {manifest['failure']}")
        return 1, manifest
    if not isinstance(fixtures, list):
        manifest["status"] = "failed"
        manifest["failure"] = "fixtures.json is not a list"
        _write_manifest(manifest_path, manifest)
        print(f"XG_PREP FAILED: {manifest['failure']}")
        return 1, manifest

    selected, skipped = select_teams(fixtures, leagues=leagues,
                                     max_teams=max_teams)
    url_map = load_team_url_map(team_urls_path)
    teams, without_url, discovered = [], [], []
    search_spend = 0
    for name in selected:
        key = xf.resolve_team_key(name, url_map)
        entry = url_map.get(key) or {} if key else {}
        url = entry.get("footystats_team_url")
        if not url and discover and search_spend + 2 <= DISCOVERY_BUDGET:
            url = discover_team_url(name)
            search_spend += 2
            if url:
                merged_entry = dict(entry)
                merged_entry.update({
                    "footystats_team_url": url,
                    "discovered": run_date, "via": "search"})
                url_map[key or xf.norm_name(name)] = merged_entry
                discovered.append(name)
        if url and "footystats" in sources:
            teams.append({"name": name, "footystats_team_url": url})
        elif url:
            teams.append({"name": name})
        else:
            without_url.append(name)
            teams.append({"name": name})
    if discovered:
        save_team_url_map(team_urls_path, url_map)
    with open(teams_path, "w") as f:
        json.dump(teams, f, indent=1)

    manifest.update({
        "teams_requested": len(selected),
        "teams_selected": len(selected),
        "teams_skipped": skipped,
        "teams_without_url": without_url,
        "discovered_urls": discovered,
        "discovery_search_credits": search_spend,
    })
    # D-56: the manifest lands NOW, before the long fetch — a run
    # killed mid-fetch (9 Dec 2026) still leaves a manifest saying
    # "started" with the teams it was fetching, instead of nothing.
    _write_manifest(manifest_path, manifest)

    if not teams:
        manifest["status"] = "failed"
        manifest["failure"] = "no candidate teams selected"
        _write_manifest(manifest_path, manifest)
        print("XG_PREP FAILED: no candidate teams selected")
        return 1, manifest

    size = _chunk_size(sources, n, budget)
    # Work queue, not a fixed chunk list: a balance refusal shrinks
    # the chunk and re-queues the remainder (F-351 xG recovery), so
    # a low remaining balance degrades coverage instead of zeroing it.
    chunks = [teams[i:i + size] for i in range(0, len(teams), size)]
    planned_chunks = len(chunks)
    all_rows, all_dropped, all_merged = [], [], []
    credit_before = credit_after = None
    stopped_early = None
    refused_chunks = 0
    # D-56: kill handlers live only for the chunk loop (the long phase);
    # a SIGTERM here records the kill in the manifest instead of
    # leaving nothing behind (9 Dec 2026).
    _install_kill_handlers(manifest_path, manifest)
    try:
        ci = -1
        while chunks:
            ci += 1
            chunk = chunks.pop(0)
            chunk_teams = os.path.join(
                run_dir, f"xg_teams_{run_date}_chunk{ci}.json")
            chunk_out = os.path.join(
                run_dir, f"xg_rows_{run_date}_chunk{ci}.json")
            with open(chunk_teams, "w") as f:
                json.dump(chunk, f, indent=1)
            try:
                code, _out, err, output = _run_cli_chunk(
                    cli_path, chunk_teams, n, sources, chunk_out, cache_dir,
                    budget)
            except subprocess.TimeoutExpired as e:
                # D-56: a hung chunk (no output in CHUNK_TIMEOUT_SECS)
                # is a recorded chunk error, not a dead run — the
                # remaining chunks still run and the manifest lands.
                code, err, output = 1, (
                    "chunk %d timed out after %ds (hung, no output)"
                    % (ci, CHUNK_TIMEOUT_SECS)), None
            except Exception as e:  # noqa: BLE001 - a crashed chunk is recorded
                code, err, output = 1, str(e)[:200], None
            if output is None:
                _bal = refusal_balance(err)
                _est = refusal_estimate(err)
                _fit = shrunk_chunk_size(len(chunk), _est, _bal)
                if _fit >= 1:
                    # Backfill path: fetch what the balance affords
                    # now; re-queue the rest (it will shrink again or
                    # refuse truthfully at one team).
                    manifest.setdefault("chunk_errors", []).append(
                        f"chunk {ci}: refused ({err.strip()[:120]}); "
                        f"shrinking to {_fit} team(s) and re-queueing "
                        f"{len(chunk) - _fit}")
                    chunks.insert(0, chunk[_fit:])
                    chunks.insert(0, chunk[:_fit])
                    for _p in (chunk_teams, chunk_out):
                        try:
                            os.remove(_p)
                        except OSError:
                            pass
                    continue
                refused_chunks += 1
                manifest.setdefault("chunk_errors", []).append(
                    f"chunk {ci}: CLI exit {code} with no output ({err.strip()[:120]})")
            else:
                if credit_before is None:
                    credit_before = output.get("credit_before")
                credit_after = output.get("credit_after")
                if output.get("stopped_early") is not None:
                    stopped_early = output.get("stopped_early")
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
            # D-56: rewrite the manifest after every chunk, so a kill
            # between chunks still leaves progress on disk.
            _KILL_STATE["chunks_done"] = ci + 1
            _KILL_STATE["rows"] = len(all_rows)
            manifest.update({
                "teams_with_rows": len({xf.norm_name(r.get("team") or "")
                                        for r in all_rows if r.get("team")}),
                "rows": len(all_rows),
                "chunks_done": ci + 1,
                "chunks": planned_chunks,
                "refused_chunks": refused_chunks,
            })
            _write_manifest(manifest_path, manifest)
    finally:
        _restore_kill_handlers()

    teams_with_rows = len({xf.norm_name(r.get("team") or "")
                           for r in all_rows if r.get("team")})
    manifest.update({
        "teams_with_rows": teams_with_rows,
        "rows": len(all_rows),
        "dropped": len(all_dropped),
        "credit_before": credit_before,
        "credit_after": credit_after,
        "stopped_early": stopped_early,
        "chunks": planned_chunks,
        "refused_chunks": refused_chunks,
    })
    if not all_rows and refused_chunks >= planned_chunks:
        manifest["status"] = "refused"
        manifest["failure"] = ("every CLI chunk refused (over budget or "
                               "credits); no rows file written")
        _write_manifest(manifest_path, manifest)
        print(f"XG_PREP REFUSED: {manifest['failure']}")
        return 2, manifest

    output = {
        "mode": "teams",
        "sources": list(sources),
        "recent_n": n,
        "run_date": run_date,
        "generated_at_utc": manifest["generated_at_utc"],
        "estimate_credits": None,
        "credit_before": credit_before,
        "credit_after": credit_after,
        "stopped_early": stopped_early,
        "rows": all_rows,
        "merged": all_merged,
        "dropped": all_dropped,
    }
    with open(rows_path, "w") as f:
        json.dump(output, f, indent=1)
    manifest["status"] = "partial" if refused_chunks else "ok"
    _write_manifest(manifest_path, manifest)
    print(f"XG_PREP {manifest['status']}: {len(all_rows)} rows, "
          f"{teams_with_rows}/{len(selected)} teams with rows, "
          f"{len(without_url)} without URL, {len(skipped)} skipped "
          f"({len([s for s in skipped if s['reason'] == 'non_top_league'])} "
          f"non-top-league); stopped_early={stopped_early!r}")
    print(f"wrote {rows_path} and {manifest_path}")
    return 0, manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True,
                    help="tomorrow's run folder (fixtures.json in, "
                         "xg_rows_<date>.json + xg_prep_<date>.json out)")
    ap.add_argument("--date", default=None,
                    help="run date YYYY-MM-DD (default: run folder basename)")
    ap.add_argument("--fixtures", default=None,
                    help="fixtures.json path (default: <run-dir>/fixtures.json)")
    ap.add_argument("--team-urls", default=None,
                    help="durable team-URL map path (default: "
                         "xg_team_urls.json beside this script)")
    ap.add_argument("--cache-dir", default=None,
                    help="durable xG cache dir (default: <files>/cache)")
    ap.add_argument("--sources", default="footystats",
                    help="comma list: footystats,fotmob (default: footystats)")
    ap.add_argument("--n", type=int, default=xf.DEFAULT_RECENT_N)
    ap.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                    help="max credits per CLI chunk (default: 300; hard cap 1000)")
    ap.add_argument("--max-teams", type=int, default=DEFAULT_MAX_TEAMS)
    ap.add_argument("--leagues", default=None,
                    help="comma list overriding the top-leagues list")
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
    leagues = ([s.strip() for s in args.leagues.split(",") if s.strip()]
               if args.leagues else TOP_LEAGUES)
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    for s in sources:
        if s not in ("footystats", "fotmob"):
            ap.error(f"unknown source: {s}")
    code, _manifest = run(
        args.run_dir, run_date, fixtures_path=args.fixtures,
        team_urls_path=args.team_urls, cache_dir=args.cache_dir,
        sources=tuple(sources), n=args.n, budget=args.budget,
        max_teams=args.max_teams, leagues=tuple(leagues),
        discover=not args.no_discover)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
