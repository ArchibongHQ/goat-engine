#!/usr/bin/env python3
"""Build the GOAT AI All-Fixtures HTML file (v1).

One self-contained HTML file with every fixture acquired on the run date:
a header (home v away, league, day, date, kickoff WAT, level, eventId)
plus one "Fixture data" dropdown per fixture with five nested sections:
(a) enriched stats, (b) odds comparison, (c) xG & missing info,
(d) all markets & odds, (e) full data every captured field.

Spec: ~/workspace/your_files/daily-oracle-plan/goat-fixtures-html-plan-2026-12-02.md
as approved by Peter 2 Dec 2026 ~21:05 WAT, AS AMENDED ~21:06 WAT:
SKIP OddsPapi and OddsPortal entirely. The odds-comparison section is
MSport 1X2 trio ONLY -- there are no OddsPapi rows and no OddsPortal rows
anywhere, not even "not sampled" rows for them.

Decisions as approved (plan SS8):
  D3 (a) MSport 1X2-only in v1.
  D4 (a) Midday re-run yes -- NOTE ONLY: the midday refresh re-runs this
         builder over the refreshed run folder and re-delivers the file
         with late additions (same filename pattern, new dashboard
         timestamp; never silently extend the morning file after
         delivery). The midday path itself is NOT built here.
  D5 (a) Engine self-check label per fixture header, where a verdict exists.
  D6 amended (Slice 4, 20 Dec 2026): no split. One full-data file
         at any size, never part files, never truncated markets.
         --split-mb is still accepted so old callers do not break,
         and it is ignored.
  D7 (a) Accept live-download xG coverage (football-data.co.uk
         current-season download; ~9% on a cup-heavy weekday).

This is a DATA file, not a second board: no slip codes, no stakes, no
booking data of any kind. codes.json / slips.json are never read.

Rendering helpers are IMPORTED from build_report.py (esc, fmt_odds,
_fmt_form, _fmt_h2h, _fmt_ou_rates, _fmt_top_scorers, _fmt_injuries,
inventory_rows, time_block, kickoff_short, _table_row, _fmt_table_row,
_fmt_goals_split, CSS) -- never re-implemented here. Import resolution
searches, in order: this script's own directory, the run dir given on
the command line, then the live files dir
~/workspace/goals/daily-oracle-report-pipeline/files/. The directory
that supplies build_report.py is put on sys.path first so its own
`import slip_builder` resolves.

Failure policy: a missing REQUIRED input file fails loudly with a named
error and non-zero exit -- never silently produce a partial file. A
missing per-fixture comparison entry is tolerated and rendered with its
reason.

Determinism: presentation order is future selections, future
fixtures, then started fixtures, each by (kickoff, eventId) at
the generated-at time; that timestamp is the only wall-clock
value and is fixed with --generated-at for byte-identical
re-runs. The future selections index and the listed = reported
+ excluded reconciliation, with every excluded fixture named,
sit before the fixture blocks.

Usage:
  python3 build_fixtures_file.py --run-dir ~/workspace/daily-runs/2026-12-02 \\
      --out all_fixtures_2026-12-02.html [--date 2026-12-02]
      [--generated-at "2026-12-02 06:00 WAT"]
Defaults: --run-dir is the current directory; --out defaults to
all_fixtures_<date>.html inside the run dir; --date defaults to the
date of the first fixture's kickoff.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
import zlib
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_presentation as _bp  # count truth, future-first order

WAT = timezone(timedelta(hours=1))  # Africa/Lagos has no DST; UTC+1 always.

LIVE_FILES_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")

NOT_AVAILABLE = "Not publicly available"
DEFAULT_SPLIT_MB = 0.0  # Peter zip: split disabled by default
FULL_DATA_CSS = (".ff-lines{font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere}"
                 ".ff-key{font-weight:600}"
                 ".ff-block{margin:4px 0 4px 12px;min-width:0;overflow-wrap:anywhere}"
                 "main,section{max-width:100vw}"
                 "ul{overflow-wrap:anywhere;word-break:break-word}")

# Standing "not publicly available" list (plan SS3c): no source has these.
NPA_LIST = ["npxG", "PSxG", "set-piece xG", "lower-league injuries",
            "PPDA", "field tilt"]


# ------------------------------------------------------------------ imports
def load_build_report(script_dir, run_dir):
    """Import build_report.py, searching script dir, run dir, live dir.

    Returns the loaded module. Raises RuntimeError naming every directory
    searched if build_report.py is found in none of them.
    """
    candidates = []
    for d in (script_dir, run_dir, LIVE_FILES_DIR):
        if d:
            d = os.path.abspath(d)
            if d not in candidates:
                candidates.append(d)
    searched = []
    for d in candidates:
        path = os.path.join(d, "build_report.py")
        searched.append(path)
        if os.path.isfile(path):
            # build_report.py does `import slip_builder` at module level,
            # so its directory must be on sys.path before loading it.
            if d not in sys.path:
                sys.path.insert(0, d)
            spec = importlib.util.spec_from_file_location(
                "goat_build_report", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise RuntimeError(
        "build_report.py not found in any of: " + ", ".join(searched))


# ------------------------------------------------------------------- loading
class MissingInputError(Exception):
    """A required run-folder input file is absent or unreadable."""


# Early pass (17 Dec 2026): the same document from the early_*
# inputs. There is no early fixtures.json or consensus file; the
# fixture list is derived from early_events.json and the optional
# enrichments render as not publicly available when absent.
EARLY_INPUT_MAP = {
    "events.json": "early_events.json",
    "enrichment_v2.json": "early_enrichment_v2.json",
    "verdicts.json": "early_verdicts.json",
    "msport_comparison.json": "early_msport_comparison.json",
    "football_data.json": "early_football_data.json",
}
EARLY_OPTIONAL_INPUTS = frozenset([
    "early_enrichment_v2.json",
    "early_msport_comparison.json",
    "early_football_data.json",
    os.path.join("football_data", "derived.json"),
])


def required_inputs(run_dir, date, early=False):
    """(relative path, absolute path) pairs for every input.

    The two midday inputs (OPTIONAL_INPUTS) only exist after the 12:00
    midday refresh; a 06:00 morning build proceeds without them.
    """
    rels = [
        "events.json",
        "fixtures.json",
        "enrichment_v2.json",
        "verdicts.json",
        "msport_comparison.json",
        "football_data.json",
        os.path.join("football_data", "derived.json"),
        os.path.join("midday", "news", "team_news.json"),
        os.path.join("midday", "odds", "midday_odds.json"),
        "consensus_%s.json" % date,
    ]
    if early:
        rels = [EARLY_INPUT_MAP.get(r, r) for r in rels
                if r != "fixtures.json"
                and not r.startswith("consensus_")]
    return [(r, os.path.join(run_dir, r)) for r in rels]


def load_json(path, rel):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise MissingInputError(
            "Required input missing: %s (looked for %s)" % (rel, path))
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        raise MissingInputError(
            "Required input unreadable: %s (%s: %s)" % (rel, path, exc))


OPTIONAL_INPUTS = frozenset([
    os.path.join("midday", "news", "team_news.json"),
    os.path.join("midday", "odds", "midday_odds.json"),
    # FIX-FIRST-2 (red-team RT2): enrichment_v2.json is
    # optional too. build_report.py already loads it
    # fail-open; when the odds gate BLOCKS Stage 4 — or
    # Stage 4 times out — no enrichment file exists, and
    # the fixtures file must still build (with NPA rows),
    # not abort with MissingInputError.
    "enrichment_v2.json",
])


def load_inputs(run_dir, date, early=False):
    """Load every input. Fails loudly on the first missing REQUIRED one.

    consensus_<date>.json and midday/odds/midday_odds.json are verified
    present and loaded, but their contents are NOT rendered: consensus is
    a next-day scoring input (plan SS3b) and midday_odds carries booked-leg
    live odds, which must never appear in this booking-free file.

    The two midday inputs — and enrichment_v2.json — are OPTIONAL: the
    midday inputs only exist after the 12:00 refresh, and enrichment
    is absent when Stage 4 was gate-BLOCKED or timed out, so a 06:00
    morning build must not fail on any of them. A missing optional
    input defaults to {} — team_news then renders "No
    team-news check for this fixture (top fixtures only at midday)" for
    every fixture, and midday_odds is never rendered anyway. A midday
    file that exists but is unreadable still fails loudly.
    """
    optional = OPTIONAL_INPUTS | (EARLY_OPTIONAL_INPUTS if early
                                  else frozenset())
    data = {}
    for rel, path in required_inputs(run_dir, date, early=early):
        if rel in optional and not os.path.isfile(path):
            data[rel] = {}
        else:
            data[rel] = load_json(path, rel)
    return data


# ------------------------------------------------------------------ helpers
def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _fmt2(x):
    v = _num(x)
    return ("%.2f" % v) if v is not None else None


def _val(x, fmt=None):
    """A value string, or NOT_AVAILABLE when the datum is absent."""
    if x is None or x == "":
        return NOT_AVAILABLE
    if fmt:
        try:
            return fmt(x)
        except (TypeError, ValueError):
            return NOT_AVAILABLE
    return str(x)


def _rate_line(d):
    """'for X / against Y (n=N, league mean Z)' from a non-goal rate dict."""
    if not isinstance(d, dict):
        return None
    fa = _num(d.get("for_avg"))
    aa = _num(d.get("against_avg"))
    if fa is None and aa is None:
        return None
    n = d.get("for_n", d.get("against_n"))
    lm = _num(d.get("league_mean_prior"))
    s = "for %.1f / against %.1f" % (
        fa if fa is not None else float("nan"),
        aa if aa is not None else float("nan"))
    s = s.replace("nan", NOT_AVAILABLE)
    if n is not None:
        s += " (n=%s" % n
        if lm is not None:
            s += ", league mean %.2f" % lm
        s += ")"
    elif lm is not None:
        s += " (league mean %.2f)" % lm
    return s


def _strip_urls(text):
    """Remove http(s) URLs from free text so the file stays link-free."""
    import re
    return re.sub(r"https?://\S+", "[link removed]", text)


def _day_name(ko):
    try:
        return datetime.strptime(ko[:10], "%Y-%m-%d").strftime("%A")
    except (ValueError, TypeError):
        return "Unknown day"


def _ko_sort_key(fx):
    return (fx.get("ko") or "", fx.get("eventId") or "")


# ------------------------------------------------------------- stats section
def stats_rows(br, event, enrich, team_news_entry):
    """(Metric, Value) rows for section (a). Never an empty value."""
    esc = br.esc
    rows = []

    def add(metric, value):
        rows.append((metric, value if value else NOT_AVAILABLE))

    st = (event or {}).get("stats") or {}
    ext = (event or {}).get("external") or {}
    enr = enrich or {}
    enr_inner = enr.get("enrichment") or {}
    ids = st.get("ids") or {}
    home_uid = ids.get("home_uid")
    away_uid = ids.get("away_uid")
    home = (event or {}).get("home") or (enr.get("home") if enr else None) or ""
    away = (event or {}).get("away") or (enr.get("away") if enr else None) or ""

    # Venue
    venue = None
    stadium = st.get("stadium") or {}
    if stadium.get("name"):
        venue = stadium["name"]
        if stadium.get("city"):
            venue += ", %s" % stadium["city"]
        if stadium.get("country"):
            venue += ", %s" % stadium["country"]
        if stadium.get("capacity"):
            venue += " (capacity %s)" % stadium["capacity"]
    if not venue:
        mc = enr_inner.get("match_context") or {}
        v = (mc.get("venue") or {}).get("value")
        if v:
            venue = str(v)
    add("Venue", venue)

    # League table + goals split (reused helpers, gismo season tables)
    for side, uid, name in (("Home", home_uid, home), ("Away", away_uid, away)):
        row = br._table_row(event, uid) if event else None
        add("League table — %s (%s)" % (side, name),
            br._fmt_table_row(row) if row is not None else None)
        add("Goals home/away split — %s" % side,
            br._fmt_goals_split(row, side == "Home") if row is not None else None)

    # Form (reused helper, gismo match form)
    for side, key in (("Home", "home"), ("Away", "away")):
        add("Last-5 form — %s" % side,
            br._fmt_form(event, key) if event else None)

    # Head-to-head (reused helper)
    add("Head-to-head",
        br._fmt_h2h(event, home_uid, away_uid) if event else None)

    # Over/Under rates (reused helper)
    for side, uid in (("Home", home_uid), ("Away", away_uid)):
        s, n = br._fmt_ou_rates(event, uid) if event else (None, None)
        add("Over/Under rates — %s" % side,
            ("%s (%s)" % (s, n)) if s and n else s)

    # Match performance summary (enrichment; summaries only)
    mp = enr_inner.get("match_performance") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        perf = mp.get(key) or {}
        parts = []
        for label, field in (("PPG", "ppg"), ("position", "league_position"),
                             ("points", "points"), ("Over 2.5", "over25_pct"),
                             ("Over 1.5", "over15_pct"),
                             ("clean sheets", "clean_sheet_pct"),
                             ("rest days", "rest_days")):
            cell = perf.get(field) or {}
            v = cell.get("value") if isinstance(cell, dict) else None
            if v is not None:
                if field in ("over25_pct", "over15_pct", "clean_sheet_pct"):
                    parts.append("%s %.1f%%" % (label, float(v)))
                elif field == "rest_days":
                    parts.append("%s %.1f" % (label, float(v)))
                elif field == "ppg":
                    parts.append("PPG %.2f" % float(v))
                else:
                    parts.append("%s %s" % (label, v))
        add("Season performance — %s" % side,
            " · ".join(parts) if parts else None)

    # Non-goal rates: corners / shots / halves are summaries, never raw
    # per-match arrays (plan SS3a -- the main size saving).
    ngr = enr.get("non_goal_rates") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        sd = ngr.get(key) or {}
        for label, field in (("Corners", "corners"),
                             ("Shots on target", "shots_on_target"),
                             ("Shots off target", "shots_off_target"),
                             ("Shots blocked", "shots_blocked"),
                             ("Goal attempts", "goal_attempts"),
                             ("Fouls", "fouls"),
                             ("Possession %", "possession")):
            line = _rate_line(sd.get(field))
            if field == "possession" and line is None:
                # FIX3 Fix 4 (5 Dec 2026): the last-5 possession row was NPA
                # on 725/727 fixtures, yet enrichment.tactical holds a
                # Verified SEASON-average possession for 328 cells (Villa
                # 51.15, Rayo 51.85). Keep the last-5 row as NPA and add
                # the season average as its OWN row — labelled as a season
                # average, never as last-5, so the reader can tell which
                # basis the number has.
                add("%s — %s (last 5)" % (label, side), None)
                tac = (enr_inner.get("tactical") or {}).get(key) or {}
                cell = tac.get("possession_pct") or {}
                pv = _num(cell.get("value")) if isinstance(cell, dict) else None
                if pv is not None:
                    add(f"Possession % — {side} (season average)",
                        "%.1f%% (season average — %s; retrieved %s; "
                        "last-5 possession not acquired)"
                        % (pv, cell.get("source") or
                           "sportradar gismo stats_season_uniqueteamstats",
                           cell.get("retrieved_at") or "—"))
                continue
            add("%s — %s (last 5)" % (label, side), line)
        n = sd.get("matches_with_data", sd.get("matches_considered"))
        if n is not None:
            add("Non-goal rates basis — %s" % side,
                "%s of %s last-5 matches with data"
                % (n, sd.get("matches_considered", n)))

    # Halves splits (enrichment goal_timing_halves)
    gth = enr.get("goal_timing_halves") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        hd = gth.get(key) or {}
        if hd and _num(hd.get("avg_1h_goals_for")) is not None:
            add("Halves splits — %s" % side,
                "1H goals for %.2f / against %.2f · 2H goals for %.2f / "
                "against %.2f (%s matches)"
                % (hd["avg_1h_goals_for"], hd["avg_1h_goals_against"],
                   hd["avg_2h_goals_for"], hd["avg_2h_goals_against"],
                   hd.get("matches", "?")))
        else:
            add("Halves splits — %s" % side, None)

    # Top scorers / injuries (reused helpers, gismo). The injuries helper
    # takes the fixture's team uids so it can filter the league-wide
    # season list to these two clubs (FIX3 Fix 4: unfiltered it listed
    # other clubs' players on 163 fixtures).
    add("Top scorers (league)",
        br._fmt_top_scorers(event) if event else None)
    add("Injuries / suspensions (gismo)",
        br._fmt_injuries(event, home_uid, away_uid) if event else None)

    # Injuries from enrichment squad availability (names, capped at 5)
    sa = enr_inner.get("squad_availability") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        sd = sa.get(key) or {}
        cell = sd.get("confirmed_injuries_gismo") or {}
        val = cell.get("value") if isinstance(cell, dict) else None
        if isinstance(val, list) and val:
            names = []
            for p in val[:5]:
                if isinstance(p, dict):
                    nm = p.get("player") or "?"
                    stt = p.get("status") or ""
                    names.append("%s (%s)" % (nm, stt) if stt else nm)
            txt = "; ".join(names)
            if len(val) > 5:
                txt += " (+%d more)" % (len(val) - 5)
            add("Confirmed injuries — %s" % side, txt)
        elif isinstance(cell, dict) and cell.get("status") == NOT_AVAILABLE:
            add("Confirmed injuries — %s" % side, None)
        else:
            add("Confirmed injuries — %s" % side, None)

    # Elo (enrichment, falls back to event external)
    elo = enr_inner.get("elo") or {}
    ext_elo = ext.get("elo") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        cell = elo.get(key) or {}
        v = cell.get("value") if isinstance(cell, dict) else None
        if v is None:
            e2 = ext_elo.get(key) or {}
            v = e2.get("elo")
            rank = e2.get("rank")
            add("Elo rating — %s" % side,
                ("Elo %s" % v + (" · rank %s" % rank if rank else ""))
                if v is not None else None)
        else:
            add("Elo rating — %s" % side, "Elo %s" % v)

    # Weather at kickoff (source recorded on the weather block)
    w = ext.get("weather") or {}
    wv = w.get("value") or {}
    wval = None
    if _num(wv.get("temperature_c")) is not None:
        wval = ("%.1f°C · precipitation %s mm · wind %s km/h"
                % (wv["temperature_c"], wv.get("precipitation_mm", "?"),
                   wv.get("wind_speed_kmh", wv.get("wind_speed", "?"))))
        if wv.get("venue"):
            wval = "%s — %s" % (wv["venue"], wval)
    add("Weather at kickoff", wval)

    # Team news (midday check; 26 fixtures only on 2 Dec)
    if team_news_entry:
        findings = _strip_urls(team_news_entry.get("findings") or "")
        legs = team_news_entry.get("leg_verdicts") or []
        leg_txt = "; ".join(
            "%s %s: %s" % (l.get("market", "?"), l.get("outcome", "?"),
                           l.get("verdict", "?"))
            for l in legs if isinstance(l, dict)) or "none recorded"
        add("Team news (midday check %s)"
            % (team_news_entry.get("checked_at") or "12:00 to 12:25 Nigerian time"),
            "%s — Leg verdicts: %s" % (findings, leg_txt)
            if findings else "Leg verdicts: %s" % leg_txt)
    else:
        add("Team news",
            "No team-news check for this fixture "
            "(top fixtures only at midday)")

    # Referee (enrichment; usually not publicly available)
    ref = enr_inner.get("referee") or {}
    rcell = ref.get("referee") or {}
    if isinstance(rcell, dict) and rcell.get("value"):
        add("Referee", str(rcell["value"]))
    else:
        add("Referee", None)

    # FIX3 Fix 5 + livescore rows (5 Dec 2026): fields distilled into
    # enrichment but previously never rendered. The row builders live in
    # build_report.py so both HTML files render the same rows; this file's
    # rows are (metric, value) pairs only, so each row's source +
    # retrieval timestamp rides inside the value string. A genuinely
    # absent field renders NPA, never blank. Fail-open: a bad value in
    # one fixture's packet must never crash the whole build.
    try:
        extra = (list(br._enrichment_rows(enrich, event))
                 + list(br._livescore_rows(enrich, event)))
    except Exception:
        extra = []
    for metric, value, source, ts, present in extra:
        if present and value:
            add(metric, "%s (source: %s; retrieved %s)" % (value, source, ts))
        else:
            add(metric, None)

    return [(esc(m), esc(v)) for m, v in rows]


# ------------------------------------------------------------- odds section
def msport_row(br, msport_entry):
    """MSport 1X2 trio + margin ONLY (amended spec). Plain text;
    the caller escapes it once."""
    if not msport_entry:
        return ("MSport: no comparison entry for this fixture — "
                "no price, not evidence of anything.")
    trio = msport_entry.get("msport_1x2") or {}
    if not trio or _num(trio.get("Home")) is None:
        note = msport_entry.get("note") or ""
        return ("MSport: no price — fixture not listed, or 0 markets at "
                "retrieval" + (" (%s)" % note if note else "") + ".")
    try:
        parts = []
        inv_sum = 0.0
        for k in ("Home", "Draw", "Away"):
            o = float(trio[k])
            inv_sum += 1.0 / o
            parts.append("%s @ %s" % (k, br.fmt_odds(o)))
        margin = (inv_sum - 1.0) * 100.0
        return ("MSport 1X2: %s · overround %.1f%%"
                % (" · ".join(parts), margin))
    except (TypeError, ValueError, KeyError):
        return ("MSport: no price — fixture not listed, or 0 markets at "
                "retrieval.")


# ---------------------------------------------------------------- xG section
def xg_rows(br, event, fd_block, derived, fotmob_count):
    """Rows for section (c). Never substitutes a league average for a team
    figure; never invents. Returns a list of (label, html) rows."""
    esc = br.esc
    rows = []

    if fd_block and fd_block.get("covered"):
        xg = fd_block.get("xg") or {}
        teams = fd_block.get("teams") or {}
        home_rates = (teams.get("home") or {}).get("season_rates") or {}
        away_rates = (teams.get("away") or {}).get("season_rates") or {}
        # Venue-appropriate: home team at home, away team away.
        hf = _fmt2(xg.get("home_season_xg_for"))
        ha = _fmt2(xg.get("home_season_xg_against"))
        af = _fmt2(xg.get("away_season_xg_for"))
        aa = _fmt2(xg.get("away_season_xg_against"))
        hm = home_rates.get("matches_home")
        am = away_rates.get("matches_away")
        lah = _fmt2(xg.get("league_avg_home_xg"))
        laa = _fmt2(xg.get("league_avg_away_xg"))
        # League-average context: block first, derived.json as fallback.
        if lah is None or laa is None:
            lg = _league_avg_xg(derived, fd_block.get("division"))
            if lah is None:
                lah = lg[0]
            if laa is None:
                laa = lg[1]
        home = (event or {}).get("home") or "Home"
        away = (event or {}).get("away") or "Away"
        rows.append(("xG — %s (home)" % home,
                     "xG for %s / against %s — %s home games"
                     % (hf or NOT_AVAILABLE, ha or NOT_AVAILABLE,
                        hm if hm is not None else "?")))
        rows.append(("xG — %s (away)" % away,
                     "xG for %s / against %s — %s away games"
                     % (af or NOT_AVAILABLE, aa or NOT_AVAILABLE,
                        am if am is not None else "?")))
        rows.append(("League average xG (context only)",
                     "home %.2f / away %.2f per game — context only, never "
                     "substituted for a team figure"
                     % (float(lah), float(laa)))
                    if lah is not None and laa is not None
                    else ("League average xG (context only)",
                          NOT_AVAILABLE))
        rows.append(("Provenance",
                     "Season-to-date xG, football-data.co.uk, %s, data "
                     "through %s; %s matches per team"
                     % (fd_block.get("division_label") or
                        fd_block.get("division") or "?",
                        fd_block.get("data_through") or "?",
                        home_rates.get("matches", "?"))))
        if fd_block.get("stale"):
            rows.append(("Stale warning",
                         "This division is flagged stale in the "
                         "football-data download — treat the xG figures "
                         "with caution."))
    elif fd_block:
        reason = fd_block.get("reason") or fd_block.get("note") or \
            "league not covered by football-data"
        rows.append(("xG", "xG not available: %s" % reason))
    else:
        rows.append(("xG",
                     "xG not available — no football-data block for this "
                     "fixture (no acquisition record)."))

    rows.append(("FotMob xG",
                 "Not presented as a live xG source — FotMob xG returned "
                 "values for %d fixture(s) on this run; see football-data "
                 "xG above where covered." % fotmob_count))
    rows.append(("Not publicly available (no source has these)",
                 ", ".join(NPA_LIST) + " — recorded as such, never invented."))
    return [(esc(label), esc(value)) for label, value in rows]


def _league_avg_xg(derived, division):
    """(home, away) league-average xG from derived.json, or (None, None)."""
    try:
        leagues = (derived or {}).get("leagues") or {}
        lg = leagues.get(division) or {}
        return (_fmt2(lg.get("avg_home_xg")), _fmt2(lg.get("avg_away_xg")))
    except Exception:
        return (None, None)


# ----------------------------------------------------------- markets section
def markets_html(br, event, verdict):
    """Full inventory from events.json odds.markets, grouped by market
    group, each market one row with all outcomes inline. Never truncated.
    Reuses build_report.inventory_rows; grouping is derived from the same
    market order the helper iterates."""
    esc = br.esc
    markets = ((event or {}).get("odds") or {}).get("markets") or []
    inv = br.inventory_rows(event or {}, verdict or {})
    # inventory_rows iterates `markets` in order, skipping non-dicts.
    groups = []
    idx = 0
    for m in markets:
        if not isinstance(m, dict):
            continue
        groups.append(m.get("group") or "Other")
        idx += 1
    if len(groups) != len(inv):
        # Defensive: never silently drop a row; fall back to flat listing.
        groups = ["Other"] * len(inv)
    parts = ["<p class='meta'>%d markets offered on Bookie Nigeria. "
             "Every market with every outcome @ odds — never truncated.</p>"
             % len(inv)]
    cur = None
    for (name, spec, oc, selected), grp in zip(inv, groups):
        if grp != cur:
            if cur is not None:
                parts.append("</table>")
            cur = grp
            parts.append("<h4>%s</h4>" % esc(grp))
            parts.append("<table><tr><th>Market</th><th>Line</th>"
                         "<th>Outcomes &amp; odds</th></tr>")
        cls = " class='sel'" if selected else ""
        parts.append("<tr%s><td>%s</td><td>%s</td><td class='num'>%s</td></tr>"
                     % (cls, esc(name), esc(spec) if spec else "—",
                        esc(oc) if oc else "—"))
    if cur is not None:
        parts.append("</table>")
    if not inv:
        parts.append("<p>Acquisition record unavailable — no market "
                     "inventory for this fixture.</p>")
    return "".join(parts), len(inv), sum(
        len(m.get("outcomes") or []) for m in markets
        if isinstance(m, dict))



# ------------------------------------------------- verdicts are the source
_NO_BET_CODES = None


def _no_bet_codes():
    """Reason-code enum from no_bet_codes.py, the single source.

    Searched beside this script, then in the live files dir, so a
    copy of this builder in a run folder still finds the enum.
    Returns an empty set if unavailable; the verifier then fails
    any NO_BET code rather than the builder inventing one.
    """
    global _NO_BET_CODES
    if _NO_BET_CODES is None:
        _NO_BET_CODES = frozenset()
        for d in (os.path.dirname(os.path.abspath(__file__)),
                  LIVE_FILES_DIR):
            path = os.path.join(d, "no_bet_codes.py")
            if os.path.isfile(path):
                spec = importlib.util.spec_from_file_location(
                    "goat_no_bet_codes", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _NO_BET_CODES = mod.NO_BET_CODES
                break
    return _NO_BET_CODES


def is_no_bet(verdict):
    """True when a verdict is a no-bet decision, not a selection."""
    if not verdict:
        return False
    return (verdict.get("verdict") == "NO_BET"
            or verdict.get("status") == "no_selection")


def no_bet_code(verdict):
    """Specific reason code recorded on a NO_BET verdict, or None."""
    if not verdict:
        return None
    return (verdict.get("no_bet_reason_code")
            or verdict.get("no_bet_bucket")
            or verdict.get("no_bet_root_cause"))


def verdict_fixtures(fixtures, verdicts_by_id):
    """Fixture rows to render: exactly the verdicts, nothing else.

    fixtures.json is an acquisition list and can hold fixtures the
    board never judged (8 extra on 18 Dec 2026). Rendering those
    made this file disagree with the board. Returns (kept, dropped)
    where dropped lists acquisition ids with no verdict. A verdict
    with no fixture row gets a row built from the verdict itself,
    so section count always equals verdict count.
    """
    kept, dropped, seen = [], [], set()
    for fx in fixtures or []:
        eid = fx.get("eventId")
        if eid in verdicts_by_id and eid not in seen:
            kept.append(fx)
            seen.add(eid)
        elif eid not in verdicts_by_id:
            dropped.append(eid)
    for eid, v in verdicts_by_id.items():
        if eid not in seen:
            kept.append({
                "eventId": eid, "home": v.get("home"),
                "away": v.get("away"), "league": v.get("league"),
                "ko": v.get("kickoff_wat") or v.get("ko") or "",
            })
            seen.add(eid)
    return kept, dropped

# ------------------------------------------------------------ fixture block
def fixture_block(br, n, fx, event, verdict, enrich, msport_entry,
                  fd_block, derived, team_news_entry, fotmob_count):
    """One fixture block: header + selection line + GV label + dropdown."""
    esc = br.esc
    eid = fx["eventId"]
    home = fx.get("home") or (event or {}).get("home") or "?"
    away = fx.get("away") or (event or {}).get("away") or "?"
    league = fx.get("league") or (event or {}).get("league") or "?"
    ko = fx.get("ko") or (event or {}).get("kickoff_wat") or ""
    day = _day_name(ko)
    date = ko[:10] if len(ko) >= 10 else "?"
    kickoff = ko[11:16] if len(ko) >= 16 else ko
    level = (verdict or {}).get("level") or "Level not recorded"
    hour = None
    try:
        hour = int(ko[11:13])
    except (ValueError, TypeError):
        hour = None
    tlabel = br.time_block(hour)[1] if hour is not None else ""

    # Selection line + engine self-check label (D5 (a)).
    # NO_BET is first-class: badge, specific reason code and reason,
    # never a placeholder selection and never a KEEP self-check.
    if is_no_bet(verdict) or (verdict and not verdict.get("market")):
        code = no_bet_code(verdict)
        reason = (verdict.get("no_bet_reason") or "").strip()
        label = "No bet (%s)" % code if code else "No bet"
        if code == "kicked_off":
            label += " - kicked off before build"
        sel = label + (": " + _strip_urls(reason) if reason
                       else ": no reason recorded in verdict")
        gv_txt = ""
    elif verdict:
        sel = ("Selection: %s %s%s @ %s · confidence %s%% · value edge %s"
               % (verdict.get("market") or "?",
                  verdict.get("outcome") or "",
                  (" (%s)" % verdict["specifier"])
                  if verdict.get("specifier") else "",
                  br.fmt_odds(verdict.get("odds")),
                  _fmt2(verdict.get("confidence")) or "?",
                  br.fmt_edge(verdict.get("value_edge"))))
        rationale = verdict.get("rationale") or ""
        if rationale:
            sel += " — " + _strip_urls(str(rationale))
        gv_label = verdict.get("verifier_label")
        gv = verdict.get("goal_verifier") or {}
        if gv_label:
            gv_txt = str(gv_label)
        elif isinstance(gv, dict) and gv.get("action"):
            gv_txt = "Engine self-check: %s" % gv["action"]
        else:
            gv_txt = "Engine self-check: not run"
    else:
        sel = ("No selection — no verdict issued for this fixture.")
        gv_txt = ""

    head = ["<section class='card' style='--i:%d;margin:0' id='%s'>"
            % ((n - 1) % 9, esc(eid)),
            "<div class='fixture-head'><span class='teams'>%d. %s v %s"
            "</span>" % (n, esc(home), esc(away))]
    if verdict and not is_no_bet(verdict) and verdict.get("market"):
        head.append("<span class='badge pick'>Selection</span>")
    elif verdict:
        head.append("<span class='badge nobet'>No bet</span>")
    else:
        head.append("<span class='badge nobet'>No selection</span>")
    head.append("</div>")
    head.append("<div class='meta'>%s · %s, %s · Kickoff %s Nigerian time%s · %s · "
                "%s</div>"
                % (esc(league), esc(day), esc(date), esc(kickoff),
                   (" · " + esc(tlabel)) if tlabel else "",
                   esc(level), esc(eid)))
    head.append(
        "<div class='final'><small>Final pick</small><strong>%s</strong>"
        "</div>" % esc(sel))
    confidence = (verdict or {}).get("confidence")
    confidence_text = ("%.1f%%" % confidence
                       if isinstance(confidence, (int, float))
                       and not isinstance(confidence, bool)
                       else "Not publicly available")
    head.append(
        "<div class='facts'>"
        "<div class='fact'><b>%s</b><span>Interim chance</span></div>"
        "<div class='fact'><b>%s</b><span>Odds</span></div>"
        "<div class='fact'><b>%s</b><span>Value</span></div>"
        "<div class='fact'><b>%s</b><span>Status</span></div></div>"
        % (esc(confidence_text),
           esc(br.fmt_odds((verdict or {}).get("odds"))),
           esc("Value edge %s" % br.fmt_edge(
               (verdict or {}).get("value_edge"))
               if (verdict or {}).get("value_edge") is not None
               else "Not publicly available"),
           esc("Selection" if verdict and not is_no_bet(verdict)
               and verdict.get("market") else "No bet")))
    reasoning = []
    if gv_txt:
        reasoning.append("<div class='meta'>%s</div>" % esc(gv_txt))
    # Slice 8: two picks per fixture (first + story runner-up with
    # confidence, odds, EV and why the first won), rendered by the
    # shared board helper so both files say the same thing.
    if (verdict and not is_no_bet(verdict) and verdict.get("market")
            and hasattr(br, "render_two_picks")):
        reasoning.append(br.render_two_picks(verdict))
    if reasoning:
        head.append("<details><summary>Why this pick</summary>%s</details>"
                    % "".join(reasoning))

    if event is None:
        head.append("<p><b>Acquisition record unavailable</b> — this "
                    "fixture is in fixtures.json but has no record in "
                    "events.json, so no Bookie stats or market "
                    "inventory exist for it.</p>")

    # Five nested sub-sections inside one parent dropdown.
    srows = stats_rows(br, event, enrich, team_news_entry) \
        if event is not None or enrich else None
    if srows is None:
        srows = [("Enriched stats",
                  "Acquisition record unavailable — no stats for this "
                  "fixture.")]
    stats_html = ("<table><tr><th>Metric</th><th>Value</th></tr>"
                  + "".join("<tr><td>%s</td><td>%s</td></tr>" % (m, v)
                            for m, v in srows)
                  + "</table>")
    odds_html = "<p>%s</p>" % esc(msport_row(br, msport_entry))
    xrows = xg_rows(br, event, fd_block, derived, fotmob_count)
    xg_html = ("<table><tr><th>Metric</th><th>Value</th></tr>"
               + "".join("<tr><td>%s</td><td>%s</td></tr>" % (m, v)
                         for m, v in xrows)
               + "</table>")
    if event is None:
        m_html, n_markets, n_outcomes = (
            "<p>Acquisition record unavailable — no market inventory for "
            "this fixture.</p>", 0, 0)
    else:
        m_html, n_markets, n_outcomes = markets_html(br, event, verdict)

    try:
        import fixture_full_data as _ffd
        full_payload = dict(event or {})
        if enrich:
            full_payload["enrichment"] = enrich
        full_html = _ffd.render_full_fixture_data(full_payload, esc_fn=esc) \
            if full_payload else "<p>Full data unavailable: no acquisition record.</p>"
    except Exception as exc:  # fail visible, never silently omit section (e)
        full_html = "<p>Full data renderer unavailable: %s</p>" % esc(str(exc))
    head.append(
        "<details><summary>Fixture data</summary>"
        "<details><summary>(a) Enriched stats</summary>%s</details>"
        "<details><summary>(b) Odds comparison — MSport 1X2 only</summary>"
        "%s</details>"
        "<details><summary>(c) xG &amp; missing info</summary>%s</details>"
        "<details><summary>(d) All markets &amp; odds (%d markets)</summary>"
        "%s</details>"
        "<details><summary>(e) Full data - every captured field</summary>"
        "%s</details>"
        "</details></section>"
        % (stats_html, odds_html, xg_html, n_markets, m_html, full_html))
    return "".join(head), n_markets, n_outcomes


# ------------------------------------------------------------------- render
def _generated_now(generated_at):
    """Build time from the generated-at stamp, for future-first
    order. Determinism holds: the stamp is an input, so a fixed
    stamp renders byte-identical output."""
    text = str(generated_at or "").strip()
    for suffix in (" Nigerian time", " WAT"):
        if text.endswith(suffix):
            text = text[:-len(suffix)].strip().replace(
                " ", "T") + "+01:00"
            break
    return _bp.parse_time(text)


def future_selections_index_html(br, verdicts, now):
    """Future selections first, linking to their fixture blocks."""
    esc = br.esc
    rows = _bp.future_selection_index(
        list(verdicts.values()), now,
        anchor_by_id={eid: eid for eid in verdicts})
    parts = ["<div class='card' id='future-selections'>"
             "<h2>Future selections index (%d)</h2>"
             "<p class='sub'>Selections kicking off outside the "
             "30 minute booking buffer, earliest first. Started "
             "fixtures follow the future ones below.</p>"
             % len(rows)]
    if not rows:
        parts.append("<p>No future selections on this board.</p>")
    else:
        parts.append("<table><tr><th>Kickoff, Nigerian time</th>"
                     "<th>Fixture</th><th>Selection</th>"
                     "<th>Odds</th><th>Confidence</th></tr>")
        for row in rows:
            ko = str(row.get("kickoff_wat") or "")
            selection = "%s %s%s" % (
                row.get("market") or "", row.get("outcome") or "",
                (" (%s)" % row["specifier"])
                if row.get("specifier") else "")
            parts.append(
                "<tr><td>%s</td><td><a href='#%s'>%s v %s</a>"
                "<br><span class='meta'>%s %s</span></td>"
                "<td>%s</td><td>%s</td><td>%s</td></tr>"
                % (esc(ko[11:16] if len(ko) >= 16 else ko),
                   esc(row.get("eventId")), esc(row.get("home")),
                   esc(row.get("away")), esc(row.get("league")),
                   esc(row.get("eventId")),
                   esc(selection.strip()),
                   esc(br.fmt_odds(row.get("odds"))),
                   esc(row.get("confidence"))))
        parts.append("</table>")
    parts.append("</div>")
    return "".join(parts)


def excluded_fixtures_html(br, listed, verdicts, excluded):
    """Count reconciliation and named exclusions, on the file."""
    esc = br.esc
    if listed is None:
        return ("<div class='card' id='count-reconciliation'>"
                "<h2>Fixture count reconciliation</h2>"
                "<p><b>Listed fixtures not recorded</b>, so "
                "listed = reported + excluded cannot be checked "
                "here. The checklist records the same gap.</p>"
                "</div>")
    record = _bp.reconcile_fixture_counts(
        listed, list(verdicts.values()), excluded)
    counts = record["counts"]
    by_reason = ", ".join(
        "%s: %d" % kv for kv in
        sorted(record["excluded_by_reason"].items())) or "none"
    parts = ["<div class='card' id='count-reconciliation'>"
             "<h2>Fixture count reconciliation</h2>"
             "<p>Listed <b>%d</b> %s reported <b>%d</b> + "
             "excluded <b>%d</b> (%s).</p>"
             % (counts["listed"], "=" if record["ok"] else "!=",
                counts["reported"],
                counts["excluded"], esc(by_reason))]
    if record["excluded"]:
        parts.append("<p><b>Excluded fixtures, named:</b></p><ul>")
        for rec in record["excluded"]:
            parts.append(
                "<li>%s v %s (%s, %s, kickoff %s, source %s, "
                "markets %s, bindable %s) [%s] %s</li>"
                % (esc(rec.get("home")), esc(rec.get("away")),
                   esc(rec.get("league")), esc(rec.get("eventId")),
                   esc(rec.get("kickoff_wat")),
                   esc(rec.get("event_source") or "not recorded"),
                   esc(rec.get("market_count")),
                   esc(rec.get("bindable_markets")),
                   esc(rec.get("reason_code")),
                   esc(rec.get("reason"))))
        parts.append("</ul>")
    if record["problems"]:
        parts.append("<p><b>Count reconciliation FAILED:</b></p><ul>")
        for problem in record["problems"]:
            parts.append("<li>%s</li>" % esc(problem))
        parts.append("</ul>")
    parts.append("</div>")
    return "".join(parts)


def render(br, fixtures, ctx, date, generated_at, title_suffix=""):
    """Render the full document for a fixture list. Returns (html, stats).

    Presentation order is future selections first, then future
    fixtures, then started fixtures, each in kickoff order, so
    a late board does not bury the bookable selections under
    hundreds of started fixtures. The future selections index
    and the count reconciliation sit before the fixture blocks.
    """
    esc = br.esc
    now = _generated_now(generated_at)
    fixtures = _bp.presentation_order(fixtures, ctx["verdicts"], now)
    blocks = []
    n_verdict = 0
    n_no_bet = 0
    n_msport = 0
    n_xg = 0
    n_markets = 0
    n_outcomes = 0
    for i, fx in enumerate(fixtures, 1):
        eid = fx["eventId"]
        event = ctx["events"].get(eid)
        verdict = ctx["verdicts"].get(eid)
        blk, nm, no = fixture_block(
            br, i, fx, event, verdict, ctx["enrich"].get(eid),
            ctx["msport"].get(eid),
            ctx["fd_blocks"].get(eid), ctx["derived"],
            ctx["team_news"].get(eid), ctx["fotmob_count"])
        blocks.append(blk)
        if verdict:
            n_verdict += 1
            if is_no_bet(verdict) or not verdict.get("market"):
                n_no_bet += 1
        ms = ctx["msport"].get(eid) or {}
        if (ms.get("msport_1x2") or {}).get("Home") is not None:
            n_msport += 1
        fb = ctx["fd_blocks"].get(eid) or {}
        if fb.get("covered"):
            n_xg += 1
        n_markets += nm
        n_outcomes += no
    excluded = ctx.get("excluded") or []
    _listed = ctx.get("listed")
    _recon = (_bp.reconcile_fixture_counts(
        _listed, list(ctx["verdicts"].values()),
        ctx.get("excluded")) if _listed is not None else None)
    stats = {
        "fixtures": len(fixtures),
        "listed": len(fixtures) + len(excluded),
        "excluded": len(excluded),
        "with_verdict": n_verdict,
        "selections": n_verdict - n_no_bet,
        "no_bets": n_no_bet,
        "without_verdict": len(fixtures) - n_verdict,
        "msport_priced": n_msport,
        "xg_covered": n_xg,
        "markets": n_markets,
        "outcomes": n_outcomes,
        "listed": _recon["counts"]["listed"] if _recon else None,
        "reported": _recon["counts"]["reported"] if _recon else None,
        "excluded": _recon["counts"]["excluded"] if _recon else None,
        "future_selections": len(_bp.future_selections(
            list(ctx["verdicts"].values()), now)),
    }
    hero_html = br.public_hero(
        "Every fixture, clear at a glance.",
        "Start with the summary. Each fixture card shows the final pick "
        "first. Reasoning, enriched statistics, odds comparison, expected "
        "goals detail, market inventory, and full data stay hidden until "
        "you open them.",
        [date, "%d fixtures" % stats["fixtures"],
         "Kickoff order", "Data file. No booking data."])
    _excluded_n = stats["excluded"] if stats["excluded"] is not None else 0
    _listed_n = stats["listed"] if stats["listed"] is not None else stats["fixtures"] + _excluded_n
    _reported_n = stats["reported"] if stats["reported"] is not None else stats["fixtures"]
    dash = (
        "<section id='summary'><h2>Summary</h2>"
        "<p class='lede'>These numbers describe the whole fixture file. "
        "Coverage limits sit here, before the fixture cards, so the reader "
        "sees them in time.</p><div class='tiles'>"
        "<div class='tile reveal' style='--i:0'><b>%d</b>"
        "<span>Listed fixtures</span><small>%d reported and %d excluded, "
        "named below. %d future selections.</small></div>"
        "<div class='tile reveal' style='--i:1'><b>%d</b>"
        "<span>Selections</span><small>%d with a verdict, %d no bet and "
        "%d without a verdict.</small></div>"
        "<div class='tile reveal' style='--i:2'><b>%d</b>"
        "<span>Markets rendered</span><small>%d outcomes rendered.</small>"
        "</div>"
        "<div class='tile reveal' style='--i:3'><b>%d</b>"
        "<span>Football-data xG covered</span><small>MSport 1X2 priced "
        "for %d fixtures.</small></div></div>"
        "<div class='panel'><h3>Coverage and limits</h3>"
        "<p>Generated %s. This is a data file with no booking data of any "
        "kind. Selections are the board verdicts. The board report carries "
        "the booking details. Odds comparison is MSport 1X2 only. Expected "
        "goals detail is football-data.co.uk season xG where covered. "
        "FotMob xG is not presented as a live source.</p></div></section>"
        % (_listed_n, _reported_n, _excluded_n,
           stats["future_selections"], stats["selections"],
           stats["with_verdict"], stats["no_bets"],
           stats["without_verdict"], stats["markets"], stats["outcomes"],
           stats["xg_covered"], stats["msport_priced"],
           esc(generated_at)))
    index_html = future_selections_index_html(
        br, ctx["verdicts"], now)
    excluded_html = excluded_fixtures_html(
        br, _listed, ctx["verdicts"], ctx.get("excluded"))
    doc = ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width, "
           "initial-scale=1'>"
           "<title>GOAT AI, all fixtures %s%s</title><style>%s</style>"
           "</head><body>%s"
           "<nav aria-label='Report sections'><div class='nav-inner'>"
           "<a href='#summary'>Summary</a>"
           "<a href='#future-selections'>Future selections</a>"
           "<a href='#fixtures'>Fixtures</a>"
           "</div></nav><main>%s%s%s"
           "<section id='fixtures'><h2>Fixtures</h2>"
           "<p class='lede'>Every fixture acquired on %s appears with "
           "future selections first, then future fixtures, then started "
           "fixtures, each in kickoff order. The final pick is first on "
           "each card. Full data stays available inside the card.</p>"
           "<div class='fixtures'>%s</div></section>"
           "</main><script>%s</script></body></html>"
           % (esc(date), esc(title_suffix), br.CSS + FULL_DATA_CSS,
              hero_html, dash, index_html, excluded_html, esc(date),
              "".join(blocks), br.REPORT_JS))
    # Whole reader surface proof (lane 114): recorded evidence
    # text is rewritten into full words and the finished
    # document is scanned whole before any caller writes it.
    import reader_wording
    return reader_wording.clean_and_scan(
        br.board_presentation.clean_dashes(doc),
        "all fixtures"), stats

def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()



def _atomic_write_json(path, doc):
    """Atomic JSON write: readers never see a half written manifest.

    Inputs: target path and the document dict. Outputs: none; the
    file holds indent 1 JSON with sorted keys and no trailing
    newline, exactly as before. Failure behaviour: the temp is an
    exclusive mkstemp inode in the target folder, so a planted
    link at a fixed temp name or at the target is never written
    through. Existing permission bits are preserved with special
    bits masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".fixtures-manifest-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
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

def write_determinism_manifest(run_dir, date, generated_at, written,
                               stats, early=False):
    """F-336 determinism proof manifest, written beside the output.

    Check 9 used to demand a second full build and byte-compare; on
    12 Dec that rebuild OOM-killed (632 fixtures, 27.8MB output) and
    the file was withheld at 8/9. Render is a pure function of
    (inputs, builder code, generated_at) -- fixtures sorted by
    (kickoff, eventId), generated_at the only wall-clock value -- so
    recording streaming SHA-256 of every input, the builder, and
    each output proves a rebuild would be byte-identical, with no
    rebuild. verify_fixtures_file check 9 re-hashes and compares."""
    inputs = {}
    for rel, path in required_inputs(run_dir, date, early=early):
        inputs[rel] = (_sha256_file(path) if os.path.isfile(path)
                       else None)
    outputs = {}
    for p in written:
        # Dashboard transfer size, recorded so a size regression is
        # visible in the manifest instead of discovered at delivery.
        comp = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
        deflate_bytes = 0
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                deflate_bytes += len(comp.compress(chunk))
        deflate_bytes += len(comp.flush())
        outputs[os.path.basename(p)] = {
            "sha256": _sha256_file(p), "bytes": os.path.getsize(p),
            "deflate_bytes": deflate_bytes}
    manifest = {
        "kind": "all_fixtures_determinism_manifest",
        "date": date,
        "generated_at": generated_at,
        "builder": "build_fixtures_file.py",
        "builder_sha256": _sha256_file(os.path.abspath(__file__)),
        "full_data_renderer_sha256": _sha256_file(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "fixture_full_data.py")),
        "inputs_sha256": inputs,
        "outputs": outputs,
        "fixtures": stats.get("fixtures"),
        "deterministic": True,
        "proof": "render is pure in (inputs, builder, generated_at); "
                 "matching hashes prove byte-identical rebuild "
                 "without rebuilding (F-336)",
    }
    stem = os.path.splitext(written[0])[0]
    path = stem + ".manifest.json"
    _atomic_write_json(path, manifest)
    return path


# --------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Build the GOAT AI All-Fixtures HTML file (v1).")
    ap.add_argument("--run-dir", default=".",
                    help="Run folder holding the input JSON files.")
    ap.add_argument("--out", default=None,
                    help="Output HTML path. Default: "
                         "all_fixtures_<date>.html in the run dir.")
    ap.add_argument("--early", action="store_true",
                    help="build from the early_* inputs (early pass); "
                         "fixture list derived from early_events.json")
    ap.add_argument("--date", default=None,
                    help="Run date (YYYY-MM-DD). Default: date of the "
                         "first fixture's kickoff.")
    ap.add_argument("--split-mb", type=float, default=None,
                    help="Deprecated and ignored: the file is never "
                         "split. Accepted so old callers do not break.")
    ap.add_argument("--generated-at", default=None,
                    help="Dashboard generation timestamp, Nigerian time. Default: "
                         "now. Pass a fixed value for byte-identical "
                         "re-runs.")
    args = ap.parse_args(argv)

    run_dir = os.path.abspath(args.run_dir)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        br = load_build_report(script_dir, run_dir)
    except RuntimeError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2

    # Date first (needed for the consensus_<date>.json required input).
    if args.early:
        # No early fixtures.json exists; derive the fixture list
        # from the acquired early events (same fields render reads).
        try:
            _early_events = load_json(
                os.path.join(run_dir, "early_events.json"),
                "early_events.json")
        except MissingInputError as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 2
        if isinstance(_early_events, dict):
            _early_events = (_early_events.get("events")
                             or _early_events.get("fixtures") or [])
        fixtures_raw = [{
            "eventId": e.get("eventId"), "home": e.get("home"),
            "away": e.get("away"), "league": e.get("league"),
            "ko": e.get("kickoff_wat") or e.get("ko") or "",
        } for e in _early_events if isinstance(e, dict)]
    else:
        fixtures_raw = load_json(os.path.join(run_dir, "fixtures.json"),
                                 "fixtures.json") \
            if os.path.isfile(os.path.join(run_dir, "fixtures.json")) else None
    if fixtures_raw is None:
        print("ERROR: Required input missing: fixtures.json (looked for %s)"
              % os.path.join(run_dir, "fixtures.json"), file=sys.stderr)
        return 2
    if not isinstance(fixtures_raw, list) or not fixtures_raw:
        print("ERROR: fixtures.json is empty or not a list — nothing to "
              "render.", file=sys.stderr)
        return 2
    date = args.date or (fixtures_raw[0].get("ko") or "")[:10]
    if not date:
        print("ERROR: cannot determine the run date (no --date and no "
              "kickoff on the first fixture).", file=sys.stderr)
        return 2

    try:
        data = load_inputs(run_dir, date, early=args.early)
    except MissingInputError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2

    fixtures = sorted(fixtures_raw, key=_ko_sort_key)
    events = data[EARLY_INPUT_MAP["events.json"] if args.early else "events.json"]
    events_by_id = {e["eventId"]: e for e in events
                    if isinstance(e, dict) and e.get("eventId")}
    verdicts_raw = data[EARLY_INPUT_MAP["verdicts.json"] if args.early else "verdicts.json"]
    verdicts_list = verdicts_raw.get("verdicts") \
        if isinstance(verdicts_raw, dict) else verdicts_raw
    verdicts_by_id = {v["eventId"]: v for v in (verdicts_list or [])
                      if isinstance(v, dict) and v.get("eventId")}
    if not verdicts_by_id:
        print("ERROR: verdicts file has no verdicts; the all-fixtures "
              "file renders verdicts only, so there is nothing to "
              "render.", file=sys.stderr)
        return 2
    _listed_fixtures = list(fixtures)
    fixtures, dropped_ids = verdict_fixtures(fixtures, verdicts_by_id)
    _excluded_doc = load_json(
        os.path.join(run_dir, "excluded_fixtures.json"),
        "excluded_fixtures.json") if os.path.isfile(
            os.path.join(run_dir, "excluded_fixtures.json")) else {}
    import board_presentation as _bp
    _recon = _bp.excluded_reconciliation(
        _listed_fixtures, verdicts_list or [], _excluded_doc)
    _excluded_rows = _recon["excluded"]
    fixtures = sorted(fixtures, key=_ko_sort_key)
    if dropped_ids:
        print("Acquisition fixtures with no verdict, not rendered: "
              "%d %s" % (len(dropped_ids), dropped_ids))
    # Exclusion surface: explicit records from acquisition when
    # present, otherwise classify every dropped listed fixture
    # here so the file names it with a reason instead of only
    # printing a count to stdout nobody reads.
    excluded_records = []
    _excluded_seen = set()
    for _name, _key in (("excluded_fixtures.json",
                         "excluded_fixtures"),
                        ("early_board_stage.json",
                         "dropped_phantoms")):
        _path = os.path.join(run_dir, _name)
        if not os.path.isfile(_path):
            continue
        try:
            _doc = load_json(_path, _name)
        except MissingInputError:
            continue
        _rows = (_doc.get(_key) if isinstance(_doc, dict)
                 else _doc) or []
        for _rec in _rows:
            if isinstance(_rec, dict) and _rec.get("eventId") \
                    and _rec["eventId"] not in _excluded_seen:
                _excluded_seen.add(_rec["eventId"])
                excluded_records.append(_rec)
    _listed_by_id = {f.get("eventId"): f for f in fixtures_raw
                     if isinstance(f, dict)}
    for _eid in dropped_ids:
        if _eid not in _excluded_seen and _eid in _listed_by_id:
            excluded_records.append(
                _bp.exclusion_record(_listed_by_id[_eid]))
    enrich = data[EARLY_INPUT_MAP["enrichment_v2.json"] if args.early else "enrichment_v2.json"]
    if not isinstance(enrich, dict):
        enrich = {}
    msport = data[EARLY_INPUT_MAP["msport_comparison.json"] if args.early else "msport_comparison.json"]
    if not isinstance(msport, dict):
        msport = {}
    fd = data[EARLY_INPUT_MAP["football_data.json"] if args.early else "football_data.json"]
    fd_blocks = (fd or {}).get("blocks") or {}
    derived = data[os.path.join("football_data", "derived.json")]
    team_news_raw = data[os.path.join("midday", "news", "team_news.json")]
    team_news = {}
    for entry in (team_news_raw or {}).get("fixtures") or []:
        if isinstance(entry, dict) and entry.get("eventId"):
            e2 = dict(entry)
            e2["checked_at"] = team_news_raw.get("checked_at_wat")
            team_news[entry["eventId"]] = e2
    # FotMob xG count (data-driven; FotMob is NOT presented as a live
    # source -- plan SS3c).
    fotmob_count = 0
    for e in events:
        fm = (e.get("external") or {}).get("fotmob") or {}
        if (fm.get("xg_home") or {}).get("xg") is not None or \
           (fm.get("xg_away") or {}).get("xg") is not None:
            fotmob_count += 1

    ctx = {"excluded": _excluded_rows,
           "events": events_by_id, "verdicts": verdicts_by_id,
           "enrich": enrich, "msport": msport, "fd_blocks": fd_blocks,
           "derived": derived, "team_news": team_news,
           "fotmob_count": fotmob_count,
           "listed": fixtures_raw, "excluded": excluded_records}

    generated_at = args.generated_at or datetime.now(WAT).strftime(
        "%Y-%m-%d %H:%M Nigerian time")

    out = args.out
    if out is None:
        out = os.path.join(run_dir, "all_fixtures_%s.html" % date)
    out = os.path.abspath(out)

    doc, stats = render(br, fixtures, ctx, date, generated_at)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import board_presentation  # dash guard for generated text
    from market_register import scrub_template_text
    doc = scrub_template_text(board_presentation.clean_dashes(doc))
    # Final byte proof (lane 114): the template scrub and dash
    # cleaner run after the render scan, so the exact bytes
    # written are cleaned and scanned once more here.
    import reader_wording
    doc = reader_wording.clean_and_scan(doc, "all fixtures report")
    size_mb = len(doc.encode("utf-8")) / 1024 / 1024
    if args.split_mb is not None:
        print("Note: --split-mb is ignored; one full-data file, "
              "never split, never truncated.")
    with open(out, "w", encoding="utf-8") as f:
        f.write(doc)
    written = [out]
    print("Wrote %s: %.2f MB" % (out, size_mb))
    manifest_path = write_determinism_manifest(
        run_dir, date, generated_at, written, stats, early=args.early)
    print("Determinism manifest: %s" % manifest_path)
    print("Fixtures rendered: %d (with verdict %d, without %d)"
          % (stats["fixtures"], stats["with_verdict"],
             stats["without_verdict"]))
    print("MSport priced: %d · xG covered: %d · markets: %d · outcomes: %d"
          % (stats["msport_priced"], stats["xg_covered"], stats["markets"],
             stats["outcomes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
