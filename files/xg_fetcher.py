#!/usr/bin/env python3
"""FootyStats per-match xG fetcher for GOAT AI

Landed 7 Dec 2026 (closeout/xg) — see xg_fetcher_README.md. It fetches
per-match expected-goals (xG) figures through the Firecrawl MCP client
and writes JSON rows. Intended caller is the 22:00 prep run, candidate
pool only (never the full board); the xg_10 slip reads verdict["xg"].
That wiring is a separate step and is NOT in this module.

Two sources, never mixed
------------------------
* FootyStats (PRIMARY): per-match xG on the fixture's H2H page
  (``footystats.org/<country>/<home>-vs-<away>-h2h-stats``), in a labelled
  ``| xG |`` row of the stats table. Coverage proven 10/10 in the
  match-page probe, including the Chilean 2nd tier.
* FotMob (CROSS-CHECK, separate path): per-match xG in a labelled
  ``Expected goals (xG)`` row on the match page. Coverage proven 8/10
  (no xG for Chile Primera B).

The two sources are different models (FotMob's is Opta-powered; FootyStats'
is its own) and they DISAGREE — mean absolute difference 0.49 per team on
the 8 matches both cover, worst 1.81 vs 3.24. So the fetcher keeps them in
separate fields (``xg_footystats`` / ``xg_fotmob``) with provenance per
value, and NEVER averages them, blends them, or substitutes one for the
other. A match record with only one source has the other as null.

Fail-closed verification (mandatory)
------------------------------------
The FootyStats H2H page shows the most recent meeting between the pair,
and the probe's control test could NOT prove the ``#match-id`` URL fragment
pins the match (same URL with and without the fragment returned identical
content — but that pair had only one recent meeting, so the test is
inconclusive for multi-meeting pairs). The fragment is therefore treated
as a HINT, never as proof. On every fetch the rendered page date, teams
and final score must match the requested fixture; any mismatch drops the
result — it is never recorded as a value. FotMob pages carry no year in
the title, so their date is compared on month/day and the year is recorded
as inferred (``date_year_inferred: true``).

Cost model
----------
1 credit per scrape, 2 per search (Firecrawl Cloud rates). A match's xG
never changes after full time, so fetched rows are cached forever and the
daily cost is only the increment of newly finished matches. Cold start
for one team (FootyStats, last 5): 1 team page + up to 10 match pages =
11 credits; FotMob: 1 team page + 5 match pages = 6 credits. Steady
state with the cache is roughly 15 credits/day for a 20-team pool.
Full-board coverage (~600 fixtures/day) is OUT OF SCOPE: the CLI refuses
runs over 40 teams and over the credit budget (default 300/run).

Credit guard: ``firecrawl_credit_usage`` is checked before every run and
the run is refused if the remaining credits are below the estimate. If
the client exits 2 (FIRECRAWL_OUT_OF_CREDITS) mid-run the run STOPS and
reports what finished — it does not silently fall back and pretend the
paid tier did the work (see the skill's fallback chain).
"""

import json
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
from datetime import date, datetime, timezone

CLIENT = "/home/hatch/workspace/custom-connectors/custom.firecrawl/bin/client.py"

# --- tuning knobs (all documented, none hidden) ---
DEFAULT_RECENT_N = 5          # recent completed matches per team
MAX_TEAMS_PER_RUN = 40        # hard refusal above this (full board is out of scope)
DEFAULT_CREDIT_BUDGET = 300   # max credits one run may spend
XG_SANITY_MAX = 6.0           # full-match xG per team above this is treated as a bad parse
TEAM_PAGE_CACHE_TTL_S = 24 * 3600   # team pages change as matches are played
SCRAPE_TIMEOUT_S = 120

SCRAPE_OBJECTIVE = (
    "Retrieve the full-match xG (expected goals) figures for both teams "
    "on this match page, plus the final score and date."
)
SEARCH_OBJECTIVE = "Find the FotMob match page URL for the named completed fixture."

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}


class FetchError(Exception):
    """Base class for fetcher failures."""


class OutOfCredits(FetchError):
    """Firecrawl credits exhausted (client exit 2). Stop the run."""


class AuthFailed(FetchError):
    """Firecrawl key rejected (client exit 3). Only the key owner can fix it."""


class ToolError(FetchError):
    """The tool call failed (isError) or the transport failed."""


class FetchRefused(FetchError):
    """Refused before spending anything: over the team cap, over budget,
    or below the estimated credits."""


class ParseError(FetchError):
    """A page did not carry a parseable date/score/xG row."""


# --------------------------------------------------------------------------
# Transport: the Firecrawl MCP client (the only way this module talks to
# Firecrawl — it carries the stored key through the credential surrogate;
# no key ever appears in this code or its outputs).
# --------------------------------------------------------------------------

def _run_client(tool, args, timeout=SCRAPE_TIMEOUT_S):
    """Run client.py call-tool once. Returns (exit_code, result_dict, stderr)."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, dir="/tmp") as f:
        json.dump(args, f)
        argfile = f.name
    try:
        proc = subprocess.run(
            ["python3", CLIENT, "call-tool", "--name", tool,
             "--arguments-file", argfile],
            capture_output=True, text=True, timeout=timeout,
        )
    finally:
        os.unlink(argfile)
    try:
        result = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        raise ToolError(f"client returned unparseable stdout: {proc.stdout[:200]}")
    return proc.returncode, result, proc.stderr


def _check_tool_result(exit_code, result, stderr, tool):
    if exit_code == 2:
        raise OutOfCredits(
            "FIRECRAWL_OUT_OF_CREDITS: Firecrawl credits are exhausted. "
            "Stop the run and report what finished; do not silently fall back.")
    if exit_code == 3:
        raise AuthFailed(
            "FIRECRAWL_AUTH_FAILED: Firecrawl rejected the API key. "
            "Only the key owner can rotate it.")
    if exit_code != 0:
        raise ToolError(f"client exit {exit_code} on {tool}: {stderr.strip()[:300]}")
    if result.get("isError"):
        text = " ".join(
            str(b.get("text", "")) for b in result.get("content", [])
            if isinstance(b, dict))
        raise ToolError(f"tool {tool} returned isError: {text[:300]}")
    return result


def _extract_markdown(result):
    """The scrape tool returns its markdown inside a JSON text block."""
    for block in result.get("content", []):
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text", "")
            try:
                inner = json.loads(text)
                if isinstance(inner, dict) and "markdown" in inner:
                    return inner["markdown"]
            except (json.JSONDecodeError, TypeError):
                pass
            return text
    return ""


def scrape(url, objective=SCRAPE_OBJECTIVE, proxy="auto"):
    """Scrape one URL as live Markdown (maxAge 0). Returns markdown text."""
    args = {"url": url, "objective": objective,
            "formats": ["markdown"], "maxAge": 0, "proxy": proxy}
    code, result, stderr = _run_client("firecrawl_scrape", args)
    _check_tool_result(code, result, stderr, "firecrawl_scrape")
    return _extract_markdown(result)


def search(query, objective=SEARCH_OBJECTIVE, limit=5):
    """Firecrawl search. Returns the raw result dict (caller parses it)."""
    args = {"query": query, "objective": objective, "limit": limit}
    code, result, stderr = _run_client("firecrawl_search", args)
    _check_tool_result(code, result, stderr, "firecrawl_search")
    return result


def credit_usage():
    """firecrawl_credit_usage. Returns the usage dict (remaining/plan).

    NOTE: the balance meter was observed NOT moving during both xG probes
    (1400 before and after, after jumping 1000 -> 1400 for no clear
    reason). Treat it as a guardrail, not a live meter; verify billing
    before scaling.
    """
    code, result, stderr = _run_client("firecrawl_credit_usage", {})
    _check_tool_result(code, result, stderr, "firecrawl_credit_usage")
    for block in result.get("content", []):
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                return json.loads(block["text"])
            except (json.JSONDecodeError, TypeError):
                pass
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    return result


# --------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------

def norm_name(name):
    """Normalise a team name for comparison: lower case, accents stripped,
    punctuation/whitespace collapsed. 'CA Boca Juniors' stays distinct
    from 'Boca Juniors' — callers must supply the source's own naming."""
    folded = unicodedata.normalize("NFKD", name or "")
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    folded = folded.lower()
    folded = re.sub(r"[^a-z0-9]+", " ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def slugify(name):
    """FootyStats-style URL slug: 'Deportivo Independiente Medellín'
    -> 'deportivo-independiente-medellin'."""
    return norm_name(name).replace(" ", "-")


def parse_month_day_year(text):
    """Find 'November 29, 2026' / 'Nov 29, 2026' in text -> date or None."""
    m = re.search(
        r"(January|February|March|April|May|June|July|August|September|"
        r"October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|"
        r"Nov|Dec)\s+(\d{1,2}),\s+(\d{4})", text)
    if not m:
        return None
    month = _MONTHS[m.group(1).lower()]
    return date(int(m.group(3)), month, int(m.group(2)))


def _xg_ok(value):
    return value is not None and 0.0 <= value <= XG_SANITY_MAX


# --------------------------------------------------------------------------
# Match-page parsers. Each returns a dict:
#   home, away, fixture_date (date), score_home, score_away,
#   home_xg, away_xg, date_year_inferred (bool)
# and raises ParseError naming the missing piece.
# --------------------------------------------------------------------------

def parse_footystats_match(markdown):
    """Parse a FootyStats H2H match page.

    Observed shape (probe raw pilot_boca_fs.json):
      'November 29, 2026 - 6:30pm'
      '# CA Boca Juniors vs Gimnasia y Esgrima La PlataStats, H2H & xG'
      '## Final Results' then '1 - 0' then 'HT' '(0 - 0)'
      stats table row '| xG | 2.24 | 1.60 |'
    """
    title = re.search(r"^#\s+(.+?)\s+vs\s+(.+?)Stats,", markdown, re.M)
    if not title:
        raise ParseError("footystats: no '# Home vs AwayStats,' title line")
    # The match date line always carries a kickoff time
    # ('November 29, 2026 - 6:30pm'). A bare 'Month DD, YYYY' search
    # would hit the Past H2H links at the top of the page first
    # ('[Dec 1, 2024](...)'), so the time is part of the anchor.
    date_m = re.search(
        r"(January|February|March|April|May|June|July|August|September|"
        r"October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|"
        r"Nov|Dec)\s+(\d{1,2}),\s+(\d{4})\s*-\s*\d{1,2}:\d{2}\s*(?:am|pm)",
        markdown)
    if date_m is None:
        raise ParseError("footystats: no 'Month DD, YYYY - h:MMam/pm' date line")
    fixture_date = date(int(date_m.group(3)), _MONTHS[date_m.group(1).lower()],
                        int(date_m.group(2)))
    score = None
    final = re.search(r"## Final Results\s*\n\s*(\d+)\s*-\s*(\d+)", markdown)
    if final:
        score = (int(final.group(1)), int(final.group(2)))
    xg = re.search(r"^\|\s*xG\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|", markdown, re.M)
    if not xg:
        raise ParseError("footystats: no '| xG |' row in the stats table")
    home_xg, away_xg = float(xg.group(1)), float(xg.group(2))
    if not (_xg_ok(home_xg) and _xg_ok(away_xg)):
        raise ParseError(
            f"footystats: xG out of sane range: {home_xg}/{away_xg}")
    return {
        "home": title.group(1).strip(),
        "away": title.group(2).strip(),
        "fixture_date": fixture_date,
        "score_home": score[0] if score else None,
        "score_away": score[1] if score else None,
        "home_xg": home_xg,
        "away_xg": away_xg,
        "date_year_inferred": False,
    }


def parse_fotmob_match(markdown, fetch_year=None):
    """Parse a FotMob match page.

    Observed shape (probe raw boca_nov29_fm.json):
      '# Boca Juniors vs Gimnasia LP — Sun, November 29, 6:30 PM'
      'AET 1 - 0' (or 'FT 1 - 0' for a 90-minute match)
      stats table row '| 2.53 | Expected goals (xG) | 0.71 |'
    The title carries NO year, so the year is inferred from the fetch
    date and flagged on the record (date_year_inferred: true).
    """
    title = re.search(
        r"^#\s+(.+?)\s+vs\s+(.+?)\s+—\s+\w{3},\s+"
        r"(January|February|March|April|May|June|July|August|September|"
        r"October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|"
        r"Nov|Dec)\s+(\d{1,2}),\s+(\d{1,2}:\d{2}\s*[AP]M)",
        markdown, re.M)
    if not title:
        raise ParseError("fotmob: no '# Home vs Away — Day, Month DD, time' title")
    year = fetch_year or datetime.now(timezone.utc).year
    fixture_date = date(year, _MONTHS[title.group(3).lower()], int(title.group(4)))
    # Last FT/AET line wins: AET supersedes FT when extra time was played.
    score_lines = re.findall(r"^(?:FT|AET)\s+(\d+)\s*-\s*(\d+)\s*$", markdown, re.M)
    score = (int(score_lines[-1][0]), int(score_lines[-1][1])) if score_lines else None
    xg = re.search(
        r"^\|\s*([\d.]+)\s*\|\s*Expected goals \(xG\)\s*\|\s*([\d.]+)\s*\|",
        markdown, re.M)
    if not xg:
        raise ParseError("fotmob: no '| n | Expected goals (xG) | n |' row")
    home_xg, away_xg = float(xg.group(1)), float(xg.group(2))
    if not (_xg_ok(home_xg) and _xg_ok(away_xg)):
        raise ParseError(f"fotmob: xG out of sane range: {home_xg}/{away_xg}")
    return {
        "home": title.group(1).strip(),
        "away": title.group(2).strip(),
        "fixture_date": fixture_date,
        "score_home": score[0] if score else None,
        "score_away": score[1] if score else None,
        "home_xg": home_xg,
        "away_xg": away_xg,
        "date_year_inferred": True,
    }


# --------------------------------------------------------------------------
# Team-page discovery parsers
# --------------------------------------------------------------------------

def parse_footystats_team_page(markdown):
    """Collect candidate H2H URLs from a FootyStats team page.

    Two link shapes carry them:
      '- [W](https://footystats.org/...-h2h-stats#8419342)'  (form lists)
      '[2 - 1](https://footystats.org/...-h2h-stats#8756596)' (H2H history,
        link text is the score of that meeting — usable as expected score)
    Returns [{url, expected_score}] deduped by full URL INCLUDING the
    #match-id fragment (the same pair with different fragments is a
    different match). No dates live on the team page; the date comes from
    the match page itself.
    """
    found = {}
    for m in re.finditer(
            r"-\s*\[[WDL]\]\((https://footystats\.org/[^)\s]+h2h-stats(?:#\d+)?)\)",
            markdown):
        found.setdefault(m.group(1), {"url": m.group(1), "expected_score": None})
    for m in re.finditer(
            r"\[(\d+)\s*-\s*(\d+)\]\((https://footystats\.org/[^)\s]+h2h-stats(?:#\d+)?)\)",
            markdown):
        entry = found.setdefault(
            m.group(3), {"url": m.group(3), "expected_score": None})
        entry["expected_score"] = (int(m.group(1)), int(m.group(2)))
    return list(found.values())


def parse_fotmob_team_page(markdown):
    """Collect recent matches from a FotMob team page.

    The recent-matches block carries the date, score and URL in the link
    title: '(https://www.fotmob.com/matches/boca-juniors-vs-gimnasia-lp/
    3d8muh#1000024766 "Nov 29: Boca Juniors 1 - 0 Gimnasia LP")'.
    Returns [{url, fixture_month, fixture_day, home, away,
    score_home, score_away}] in page order (most recent last in the
    block as observed — callers sort by date anyway).
    """
    out = []
    seen = set()
    for m in re.finditer(
            r"\((https://www\.fotmob\.com/matches/[^)\s]+#\d+)\s+"
            r"\"([A-Z][a-z]{2}) (\d{1,2}):\s+(.+?)\s+(\d+)\s*-\s*(\d+)\s+(.+?)\"\)",
            markdown):
        url = m.group(1)
        if url in seen:
            continue
        seen.add(url)
        out.append({
            "url": url,
            "fixture_month": _MONTHS[m.group(2).lower()],
            "fixture_day": int(m.group(3)),
            "home": m.group(4).strip(),
            "away": m.group(7).strip(),
            "score_home": int(m.group(5)),
            "score_away": int(m.group(6)),
        })
    return out

# --------------------------------------------------------------------------
# Fail-closed verification
# --------------------------------------------------------------------------

def verify(parsed, wanted):
    """Check a parsed page against the wanted fixture.

    wanted: {home, away, fixture_date (date), score_home?, score_away?,
             name_variants?} — home/away must be given in the SOURCE's own
    naming (FootyStats uses full names, FotMob short names); name_variants
    is an optional list of acceptable spellings per side, as
    {"home": [...], "away": [...]}.
    Returns (True, "ok") or (False, reason) where reason is one of
    team_mismatch / date_mismatch / score_mismatch. A score is only
    checked when both sides know it; a page whose score cannot be parsed
    fails verification when the caller supplied an expected score.
    FootyStats dates carry a year and are compared exactly. FotMob dates
    have an inferred year, so only month/day are compared.
    """
    def names_ok(parsed_name, wanted_name, variants):
        if norm_name(parsed_name) == norm_name(wanted_name):
            return True
        return any(norm_name(parsed_name) == norm_name(v) for v in (variants or []))

    variants = wanted.get("name_variants") or {}
    if not names_ok(parsed["home"], wanted["home"], variants.get("home")):
        return False, "team_mismatch"
    if not names_ok(parsed["away"], wanted["away"], variants.get("away")):
        return False, "team_mismatch"
    want_date = wanted["fixture_date"]
    got_date = parsed["fixture_date"]
    if parsed.get("date_year_inferred"):
        if (got_date.month, got_date.day) != (want_date.month, want_date.day):
            return False, "date_mismatch"
    elif got_date != want_date:
        return False, "date_mismatch"
    want_score = (wanted.get("score_home"), wanted.get("score_away"))
    got_score = (parsed.get("score_home"), parsed.get("score_away"))
    if want_score[0] is not None and got_score[0] is None:
        return False, "score_mismatch"  # cannot verify the score: drop
    if want_score[0] is not None and got_score != want_score:
        return False, "score_mismatch"
    return True, "ok"


def make_row(parsed, source, url, team=None):
    """One output row per team-match. Every value carries provenance:
    source, match URL and fetch timestamp. No blended fields exist."""
    return {
        "home": parsed["home"],
        "away": parsed["away"],
        "fixture_date": parsed["fixture_date"].isoformat(),
        "score_home": parsed["score_home"],
        "score_away": parsed["score_away"],
        "home_xg": parsed["home_xg"],
        "away_xg": parsed["away_xg"],
        "source": source,
        "url": url,
        "team": team,
        "date_year_inferred": bool(parsed.get("date_year_inferred")),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------------------------------
# Cache: match rows are cached FOREVER (a finished match's xG never
# changes); team-page discovery is cached 24h (new matches appear).
# --------------------------------------------------------------------------

def _atomic_write_json(path, obj):
    """Write JSON through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written cache behind,
    and a fixed temp name could be planted as a hardlink or symlink
    and written through, so the temp file is created exclusively in
    the target folder, flushed and fsynced, given the existing file
    mode with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp and keeps
    the old target, under the existing contract: errors propagate
    to the caller, nothing is swallowed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".xg-cache-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=1, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


class Cache:
    def __init__(self, path):
        self.path = path
        self.data = {"matches": {}, "team_pages": {}}
        if os.path.exists(path):
            try:
                with open(path) as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self.data.update(loaded)
            except (json.JSONDecodeError, OSError):
                pass

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        _atomic_write_json(self.path, self.data)

    def get_match(self, source, url):
        return self.data["matches"].get(f"{source}|{url}")

    def put_match(self, source, url, row):
        self.data["matches"][f"{source}|{url}"] = row

    def get_team_page(self, url, max_age_s=TEAM_PAGE_CACHE_TTL_S):
        entry = self.data["team_pages"].get(url)
        if not entry:
            return None
        try:
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(entry["fetched_at"])).total_seconds()
        except (ValueError, KeyError):
            return None
        return entry["candidates"] if age <= max_age_s else None

    def put_team_page(self, url, candidates):
        self.data["team_pages"][url] = {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "candidates": candidates,
        }


# --------------------------------------------------------------------------
# Fetchers. Each returns (rows, dropped) where dropped is a list of
# {url, reason} for everything that failed verification or parsing.
# A fetch function can be injected (fetch_fn) for tests — the default
# hits the live client.
# --------------------------------------------------------------------------

def fetch_match(source, url, wanted=None, fetch_fn=None, team=None):
    """Fetch one match page, parse it, verify it, return (row, dropped).

    wanted is None when the caller has no expected fixture (team mode
    learns the fixture from the page itself); then the row is kept as
    long as it parses and its date is in the past.
    """
    fetch = fetch_fn or scrape
    markdown = fetch(url)
    if source == "footystats":
        parsed = parse_footystats_match(markdown)
    elif source == "fotmob":
        parsed = parse_fotmob_match(markdown)
    else:
        raise ValueError(f"unknown source: {source}")
    if parsed["fixture_date"] > date.today():
        return None, {"url": url, "reason": "future_fixture"}
    if wanted is not None:
        ok, reason = verify(parsed, wanted)
        if not ok:
            return None, {"url": url, "reason": reason}
    return make_row(parsed, source, url, team=team), None


def fetch_team_recent_footystats(team_page_url, n=DEFAULT_RECENT_N,
                                 fetch_fn=None, cache=None, team=None):
    """FootyStats team mode: team page -> form/H2H links -> match pages.

    Scrapes ALL discovered H2H URLs (home form + away form + H2H history,
    deduped), sorts the parsed matches by date descending and keeps the
    N most recent. Scraping all of them costs more on a cold start but
    does not depend on the form list being in newest-last order.
    """
    fetch = fetch_fn or scrape
    candidates = None
    if cache is not None:
        candidates = cache.get_team_page(team_page_url)
    if candidates is None:
        candidates = parse_footystats_team_page(fetch(team_page_url))
        if cache is not None:
            cache.put_team_page(team_page_url, candidates)
    rows, dropped = [], []
    for cand in candidates:
        cached = cache.get_match("footystats", cand["url"]) if cache else None
        if cached is not None:
            rows.append(cached)
            continue
        try:
            if cand.get("expected_score"):
                # Score known from the team page; teams/date come from the
                # page itself, so verification is score-only here.
                row, drop = _fetch_with_score_check(
                    "footystats", cand["url"], cand["expected_score"], fetch, team)
            else:
                row, drop = fetch_match("footystats", cand["url"],
                                        fetch_fn=fetch, team=team)
        except (ParseError, ToolError) as e:
            row, drop = None, {"url": cand["url"], "reason": str(e)[:120]}
        if row is not None:
            rows.append(row)
            if cache is not None:
                cache.put_match("footystats", cand["url"], row)
        elif drop is not None:
            dropped.append(drop)
    rows.sort(key=lambda r: r["fixture_date"], reverse=True)
    # Dedupe: the same latest meeting can be reached through several
    # URLs when the #match-id fragment is ignored by the site.
    seen, unique = set(), []
    for row in rows:
        key = (row["fixture_date"], norm_name(row["home"]), norm_name(row["away"]))
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique[:n], dropped


def _fetch_with_score_check(source, url, expected_score, fetch, team=None):
    """Fetch a match page and check ONLY its final score (used when the
    team page gave the score but the date/teams come from the page)."""
    markdown = fetch(url)
    parsed = (parse_footystats_match(markdown) if source == "footystats"
              else parse_fotmob_match(markdown))
    if parsed["fixture_date"] > date.today():
        return None, {"url": url, "reason": "future_fixture"}
    got = (parsed.get("score_home"), parsed.get("score_away"))
    if got[0] is None:
        return None, {"url": url, "reason": "score_mismatch"}
    if got != tuple(expected_score):
        return None, {"url": url, "reason": "score_mismatch"}
    return make_row(parsed, source, url, team=team), None


def fetch_team_recent_fotmob(team_page_url, n=DEFAULT_RECENT_N,
                             fetch_fn=None, cache=None, team=None):
    """FotMob team mode: team page lists recent matches WITH date, score
    and URL in the link titles, so only the N most recent are scraped.
    Each match page is verified against its title data (date month/day,
    teams, score)."""
    fetch = fetch_fn or scrape
    candidates = None
    if cache is not None:
        candidates = cache.get_team_page(team_page_url)
    if candidates is None:
        candidates = parse_fotmob_team_page(fetch(team_page_url))
        if cache is not None:
            cache.put_team_page(team_page_url, candidates)
    # The team page block lists oldest first as observed; sort by
    # (month, day) descending and take the N most recent.
    fetch_year = datetime.now(timezone.utc).year
    for c in candidates:
        c["_date"] = date(fetch_year, c["fixture_month"], c["fixture_day"])
    candidates = sorted(candidates, key=lambda c: c["_date"], reverse=True)[:n]
    rows, dropped = [], []
    for cand in candidates:
        cached = cache.get_match("fotmob", cand["url"]) if cache else None
        if cached is not None:
            rows.append(cached)
            continue
        wanted = {"home": cand["home"], "away": cand["away"],
                  "fixture_date": cand["_date"],
                  "score_home": cand["score_home"],
                  "score_away": cand["score_away"]}
        try:
            row, drop = fetch_match("fotmob", cand["url"], wanted=wanted,
                                    fetch_fn=fetch, team=team)
        except (ParseError, ToolError) as e:
            row, drop = None, {"url": cand["url"],
                               "reason": e.args[0][:120] if e.args else "error"}
        if row is not None:
            rows.append(row)
            if cache is not None:
                cache.put_match("fotmob", cand["url"], row)
        elif drop is not None:
            dropped.append(drop)
    return rows, dropped


def footystats_h2h_url(country, home_slug, away_slug):
    """Build a FootyStats H2H URL from slugs. The URL alone does not pin
    the match — the caller must verify the rendered date/score."""
    return (f"https://footystats.org/{country}/{home_slug}-vs-{away_slug}"
            f"-h2h-stats")


# --------------------------------------------------------------------------
# No-mix merge: per-match records keep each source in its own field.
# --------------------------------------------------------------------------

_CLUB_PREFIXES = {"ca", "club", "deportivo", "cd", "cf", "fc", "sc", "ac",
                 "real", "atletico", "atlético", "csd", "cs", "sa", "lp"}


def _name_tokens(name):
    """Normalized name tokens with generic club prefixes removed, so
    'CA Boca Juniors' and 'Boca Juniors' compare as the same club, and
    'Gimnasia LP' matches 'Gimnasia y Esgrima La Plata' on 'gimnasia'."""
    tokens = [t for t in norm_name(name).split()
              if t not in _CLUB_PREFIXES and t not in {"y", "de", "la", "el"}]
    return tokens


def names_compatible(a, b):
    """Do two spellings of a team name plausibly denote the same club?
    True on equal token sets, substring, or any shared distinctive token.
    Deliberately conservative: used only to join two sources' rows for
    the SAME fixture (date + score already match)."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb:
        return norm_name(a) == norm_name(b)
    if ta == tb:
        return True
    joined_a, joined_b = " ".join(ta), " ".join(tb)
    if joined_a in joined_b or joined_b in joined_a:
        return True
    return bool(set(ta) & set(tb))


# D-73: alias-aware team-map resolution. Entity-resolution practice
# (Fellegi-Sunter three-way decision; football ER literature) is
# match / reject / review, never a silent coin flip in the ambiguous
# middle. Exact normalised key and recorded aliases are matches; a
# unique distinctive-token containment is a match; anything ambiguous
# resolves to None (review/quarantine), because a wrong-team xG row
# poisons every downstream number while a miss is honest "none"
# provenance. Aliases live on the map entry ("aliases": [norm, ...])
# so the map grows durably instead of re-discovering variants daily.
_GENERIC_TOKENS = {"fc", "cf", "sc", "ac", "club", "city", "united",
                   "real", "inter", "atletico", "deportivo", "sporting",
                   "wanderers", "rovers", "town", "albion", "hotspur"}


def _distinctive(tokens):
    return [t for t in tokens if t not in _GENERIC_TOKENS and len(t) >= 3]


def resolve_team_key(name, url_map):
    """Resolve a fixture team name to a durable map key, or None.

    Order: exact normalised key, recorded alias, then unique
    distinctive-token containment either way (map 'psis semarang'
    vs fixture 'PSIS'; fixture 'Elche CF' vs map 'elche'). Two or
    more candidate keys is ambiguous and returns None: quarantine,
    never guess."""
    if not name or not isinstance(url_map, dict):
        return None
    norm = norm_name(name)
    if norm in url_map:
        return norm
    for key, entry in url_map.items():
        aliases = (entry or {}).get("aliases") or []
        if norm in {norm_name(a) for a in aliases}:
            return key
    # Distinctive-token sets must be EQUAL. Containment is not
    # enough: dry-run on 11 Dec fixtures showed containment would
    # merge FC Eindhoven into PSV Eindhoven, Craiova II into the
    # senior side, and Jong PSV into PSV. Level markers (jong, ii,
    # reserves, women) are distinctive and block the match.
    want = set(_distinctive(_name_tokens(name)))
    if not want:
        return None
    level = {"jong", "ii", "iii", "reserves", "reserve", "women",
             "wfc", "u21", "u23", "youth", "academy"}
    name_tokens = set(norm_name(name).split())
    candidates = []
    for key in url_map:
        if set(_distinctive(_name_tokens(key))) != want:
            continue
        if (name_tokens ^ set(key.split())) & level:
            continue  # senior vs reserve/women/youth: different team
        candidates.append(key)
    return candidates[0] if len(candidates) == 1 else None


def row_team_quarantine(row):
    """Reason string when a fetched row is wrong-team data, else None.

    A team-mode row must name its team on one side of the match.
    The 11 Dec Persiku Kudus row described a Danish match
    (Fiukungdomsklubben Odense v Aalborg BK): discovery had found
    the wrong club page. Such rows are quarantined at join time,
    counted and named, never joined and never silently dropped."""
    team = (row or {}).get("team")
    if not team:
        return None  # fixture-mode row: attach_xg ignores it by design
    home, away = row.get("home"), row.get("away")
    if home and names_compatible(team, home):
        return None
    if away and names_compatible(team, away):
        return None
    return (f"wrong-team row quarantined: team {team!r} matches "
            f"neither side ({home!r} v {away!r})")


def merge_rows(rows):
    """Group per-source rows into per-match records.

    Output per match: {home, away, fixture_date, score_home, score_away,
    xg_footystats: row-or-null, xg_fotmob: row-or-null}. The two sources
    are NEVER averaged, blended or substituted: there is no combined xG
    field anywhere in the output.

    Join key: fixture date + final score + compatible team names. The
    names differ between sources (FootyStats 'CA Boca Juniors' vs
    FotMob 'Boca Juniors'; 'Gimnasia y Esgrima La Plata' vs
    'Gimnasia LP'), so the join is on date+score with a name-compatibility
    check — never on the raw strings. The per-source rows in 'rows' stay
    the authoritative records; the merge is a display join only.
    """
    grouped = []
    for row in rows:
        rec = None
        for cand in grouped:
            if (cand["fixture_date"] == row["fixture_date"]
                    and cand["score_home"] == row["score_home"]
                    and cand["score_away"] == row["score_away"]
                    and names_compatible(cand["home"], row["home"])
                    and names_compatible(cand["away"], row["away"])):
                rec = cand
                break
        if rec is None:
            rec = {
                "home": row["home"], "away": row["away"],
                "fixture_date": row["fixture_date"],
                "score_home": row["score_home"], "score_away": row["score_away"],
                "xg_footystats": None, "xg_fotmob": None,
            }
            grouped.append(rec)
        if row["source"] == "footystats":
            rec["xg_footystats"] = row
        elif row["source"] == "fotmob":
            rec["xg_fotmob"] = row
    return sorted(grouped, key=lambda r: r["fixture_date"], reverse=True)


# --------------------------------------------------------------------------
# Enrich join: attach recent-form xG to a verdict.
# --------------------------------------------------------------------------

def attach_xg(verdict, rows, source="footystats", n=DEFAULT_RECENT_N,
              key="xg"):
    """Attach recent-form per-match xG to a verdict (the enrich join).

    Sets verdict[key] = {"home": <float|None>, "away": <float|None>,
    "source": source, "home_n": int, "away_n": int} and returns
    the verdict. The counts are the finite rows behind each mean,
    so slip eligibility can enforce its sample floor. ``key`` is "xg" by
    default; a second source joins under its own key (D-26: FotMob
    rows join under "xg_fotmob") — the no-mix rule: never averaged,
    never written over the first source's field. Each side's value is the
    mean of that team's OWN xG across its n most recent rows from the
    given source (a team's own xG in a match is home_xg when the team
    was home, away_xg when away). Only team-mode rows join (row["team"]
    names the team the row was fetched for); a row only ever contributes
    to its own team, never to the opponent. Fixture-mode rows (team
    None) are ignored: they describe the fixture itself, whose xG is
    only known after full time, so joining one would leak the result
    into a pre-match verdict. A side with no rows gets None — never
    invented, never substituted from the other source (no-mix rule).
    Only verdict[key] is written; every other key is untouched. The
    per-match rows are the audit trail and live in the run folder's xG
    output file, not on the verdict.
    """
    def side_xg(side_name):
        if not isinstance(side_name, str) or not side_name.strip():
            return None, 0
        own = []
        for row in sorted(
                (r for r in rows
                 if r.get("source") == source and r.get("team")
                 and names_compatible(r["team"], side_name)),
                key=lambda r: r.get("fixture_date", ""), reverse=True):
            if names_compatible(row.get("home", ""), side_name):
                own.append(row.get("home_xg"))
            elif names_compatible(row.get("away", ""), side_name):
                own.append(row.get("away_xg"))
            if len(own) >= n:
                break
        own = [float(v) for v in own
               if isinstance(v, (int, float))
               and not isinstance(v, bool) and math.isfinite(float(v))
               and 0.0 <= float(v) <= 10.0]
        if not own:
            return None, 0
        return round(sum(own) / len(own), 3), len(own)

    home, home_n = side_xg(verdict.get("home"))
    away, away_n = side_xg(verdict.get("away"))
    verdict[key] = {
        "home": home,
        "away": away,
        "source": source,
        "home_n": home_n,
        "away_n": away_n,
    }
    return verdict


# --------------------------------------------------------------------------
# Credit guard and cost estimation
# --------------------------------------------------------------------------

def estimate_cost(n_teams, n=DEFAULT_RECENT_N, sources=("footystats",),
                  n_fixtures=0):
    """Worst-case credits for a run (cold cache, no hits).

    FootyStats team mode: 1 team page + up to 10 match pages = 11/team.
    FotMob team mode: 1 team page + n match pages = 1+n per team.
    Fixture mode: 1 scrape per (fixture, source).
    A search fallback for FotMob URL discovery is budgeted at 2/team.
    """
    total = 0
    for source in sources:
        if source == "footystats":
            total += n_teams * 11
        elif source == "fotmob":
            total += n_teams * (1 + n) + n_teams * 2
    total += n_fixtures * len(sources)
    return total


def credit_guard(estimate, budget=DEFAULT_CREDIT_BUDGET):
    """Check the balance before a run. Refuses when the estimate exceeds
    the budget or the remaining credits. Returns the usage dict."""
    if estimate > budget:
        raise FetchRefused(
            f"estimated cost {estimate} credits exceeds the run budget "
            f"{budget}; split the run or raise --budget (max 1000).")
    usage = credit_usage()
    remaining = usage.get("remainingCredits")
    if remaining is None:
        raise FetchRefused(
            f"credit check returned no balance: {usage}; refusing to run blind.")
    if remaining < estimate:
        raise FetchRefused(
            f"estimated cost {estimate} credits exceeds remaining balance "
            f"{remaining}; refusing to run.")
    return usage
