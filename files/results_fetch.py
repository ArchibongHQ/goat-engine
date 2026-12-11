#!/usr/bin/env python3
"""Fetch final scores for a run date's fixtures (ORACLE import item 5a).

Adapted from ORACLE `tools/fetch_results.py` (HEAD 184ce80d, verbatim copy
in oracle_fetch_results.py in this directory). The chain is followed
exactly:

  match_info/<N> -> team {uid, _id} -> stats_team_lastxextended/<uid>
  (entry whose _id == <N>; FT from periods.ft, HT from periods.p1)
  -> match_details/<N> for the fixture's OWN counts (cards FT+1H,
  yellow/red splits, offsides, fouls, shots, SOT, 1H corners).

Matched by sr:match: id ONLY, never by team name. Gismo base is the same
host G.O.A.T. already uses. Transport: curl via subprocess with retries
(pipeline rule: curl, not urllib) and the Chrome/125 UA (a bare request
gets HTTP 403 from Akamai -- verified live 1 Dec 2026).

SECOND SOURCE (owner decision D7, 2026-11-30, copied verbatim):
BetExplorer day-results page (keyless scrape, 2s pace). Reconcile rules:
  - gismo + BetExplorer agree -> kept, tagged confirmed_by: "betexplorer"
  - gismo silent + BetExplorer has one -> row written source: "betexplorer"
    (FT+HT only; counts ABSENT, never zero-filled). A later run retries
    gismo so the richer counts can still arrive.
  - DISAGREE -> DISPUTED: no result written (ungraded), both scores logged
    + listed in header.disputed; a rerun keeps it held.
  Only plain 90-minute d:d rows count; postponed/cancelled/abandoned/
  awarded and ET/penalty rows are skipped, never read as 0-0.
  Women's/youth sides match only their own kind.
  Disable with GOAT_RESULTS_SECOND_SOURCE=off (ORACLE: ORACLE_RESULTS_SECOND_SOURCE=off).

VOID RULE (copied verbatim): void/cancel is an EXPLICIT FEED SIGNAL ONLY,
never inferred from absence; postponed/abandoned/ET rows are skipped, never
read as 0-0; missing => null + documented, zero is not missing; an invalid
line (not x0.25) => None, never guessed (grading side).

A match_details failure leaves counts ABSENT, never zero-filled, and the
score still counts as resolved.

RERUNS ARE PROGRESSIVE: resolved ids are carried over without a fetch;
deferred ids (header.deferred) are tried first next run; an all-error run
never clobbers an existing non-empty file; exit 0 even with resolved=0.
8 workers, 480s deadline, stop after 8 consecutive fetch failures.

CORRECTION (from the probe): settle_daily.py does NOT cross-check scores --
its readers are first-hit-wins (sidecar -> gismo -> recorded). Agreement is
enforced UPSTREAM here, in this fetcher. This module is that upstream.

Output: <run-dir>/results.json with BOTH shapes:
  - "fixtures": G.O.A.T. shape scoring.py reads (home_score, ht_home, ...,
    counts, source, confirmed_by, matched_by)
  - "results": ORACLE "recorded" shape (event_id, home_goals, ...,
    source, matched_by)
  - "header": {deferred, disputed}
  - "missing": [{eventId, reason, ...}] -- never fabricated.

Usage:
  python3 results_fetch.py --run-dir <run folder> [--date YYYY-MM-DD]
      [--events-file events.json] [--include-events early_events.json]
      [--out results.json] [--limit N]
      [--workers 8] [--no-cache] [--no-second-source]

The fetch input is events.json plus every --include-events file, merged
by eventId (F-238): the 01:00 sweep drops already-kicked-off fixtures
from events.json as "early-pass owned", so without the merge their legs
stay no_result forever.
"""

import argparse
import gzip
import html as _html
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

GISMO = "https://stats.fn.sportradar.com/sportybet/en/Etc:UTC/gismo/{}"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
BE_URL = "https://www.betexplorer.com/football/results/?year={y}&month={m}&day={d}"
BE_USER_AGENT = "ORACLE-results-crosscheck/1.0 (personal football research; low-volume, 2+ s between requests)"
BE_PACE_SEC = 2.0
BE_TIMEOUT_SEC = 20
SOURCE = "gismo-lastx"
SECOND_SOURCE = "betexplorer"
MAX_CONSECUTIVE_ERRORS = 8
DEADLINE_SEC = 480
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"
_NOT_PLAYED_STATUS = ("abandon", "cancel", "postpone", "walkover", "walk over")

# Global pacing: >=0.15s between gismo calls across all workers.
_pace_lock = threading.Lock()
_last_call = [0.0]


def ts_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _pace():
    with _pace_lock:
        dt = time.time() - _last_call[0]
        if dt < 0.15:
            time.sleep(0.15 - dt)
        _last_call[0] = time.time()


def curl_json(url, retries=3, timeout=25):
    """GET url with curl; returns (status, parsed_json_or_None, error_str)."""
    last_err = None
    for attempt in range(1, retries + 1):
        _pace()
        try:
            proc = subprocess.run(
                ["curl", "-sS", "--max-time", str(timeout),
                 "-H", f"User-Agent: {UA}", "-H", "Accept: application/json", url],
                capture_output=True, text=True, timeout=timeout + 10,
            )
        except subprocess.TimeoutExpired as exc:
            last_err = f"curl timeout: {exc}"
            time.sleep(1.5 * attempt)
            continue
        except OSError as exc:
            last_err = f"curl failed to run: {exc}"
            break
        body = proc.stdout or ""
        if proc.returncode != 0:
            last_err = f"curl exit {proc.returncode}: {(proc.stderr or '').strip()[:200]}"
            time.sleep(1.5 * attempt)
            continue
        try:
            return 200, json.loads(body), None
        except ValueError:
            last_err = f"non-JSON response ({len(body)} bytes): {body[:200]!r}"
            return 0, None, last_err
    return 0, None, last_err or "curl failed"


def _is_synthetic_id(n):
    return len(n) < 7 or n.startswith("1111")


def _int(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _pair(d):
    if not isinstance(d, dict):
        return None
    h, a = _int(d.get("home")), _int(d.get("away"))
    return {"home": h, "away": a} if h is not None and a is not None else None


# ---------------------------------------------------------------- gismo chain
def _gismo_doc(query, cache_dir, use_cache=True):
    """One gismo query (curl). Raw responses cached under cache_dir."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", query)
    cache_path = os.path.join(cache_dir, f"{safe}.json") if cache_dir else None
    if use_cache and cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    _, payload, err = curl_json(GISMO.format(query))
    if payload is None:
        raise RuntimeError(f"gismo {query} failed: {err}")
    if cache_path:
        try:
            with open(cache_path, "w") as f:
                json.dump(payload, f)
        except OSError:
            pass
    return payload


def _match_info_ids(numeric, cache_dir, use_cache=True):
    """{home: {uid, id}, away: {uid, id}} from match_info/<N>, or None."""
    doc = _gismo_doc(f"match_info/{numeric}", cache_dir, use_cache)
    teams = ((doc or {}).get("doc") or [{}])[0].get("data", {}).get("match", {}).get("teams") or {}
    # gismo doc shape: {"doc": [{"data": {"match": {...}}}]}; tolerate a bare dict.
    if not teams and isinstance(doc, dict):
        teams = (doc.get("match") or {}).get("teams") or {}
    out = {}
    for side in ("home", "away"):
        t = teams.get(side) or {}
        uid, tid = t.get("uid"), t.get("_id")
        out[side] = {"uid": int(uid) if str(uid).isdigit() else None,
                     "id": int(tid) if str(tid).isdigit() else None}
    if not any(out[s]["uid"] is not None or out[s]["id"] is not None for s in out):
        return None
    return out


def _find_match(doc, numeric):
    for m in ((doc or {}).get("doc") or [{}])[0].get("data", {}).get("matches") or []:
        if isinstance(m, dict) and str(m.get("_id") or m.get("id") or "") == numeric:
            return m
    return None


def _result_from_match(m):
    """FT/HT scores + corners (+ SOT) from one lastx matches[] entry, or None.

    VOID RULE: walkover / cancelled / postponed / abandoned entries carry a
    placeholder score that must never be graded -- they return None.
    FT from periods.ft, falling back to result ONLY when period == "nt"
    (a result with period ot/ap is extra time / penalties, not 90 minutes).
    """
    if any(m.get(k) for k in ("canceled", "cancelled", "postponed", "walkover")):
        return None
    status = m.get("status")
    status = status.get("name") if isinstance(status, dict) else status
    if isinstance(status, str) and any(w in status.lower() for w in _NOT_PLAYED_STATUS):
        return None
    ft = _pair((m.get("periods") or {}).get("ft"))
    if ft is None:
        res = m.get("result")
        if isinstance(res, dict) and res.get("period") == "nt":
            ft = _pair(res)
    if ft is None:
        return None
    ht = _pair((m.get("periods") or {}).get("p1"))
    return {
        "home_goals": ft["home"], "away_goals": ft["away"],
        "home_goals_ht": ht["home"] if ht else None,
        "away_goals_ht": ht["away"] if ht else None,
        "corners": _pair(m.get("corners")),
        "shots_on_target": _pair(m.get("shotsontarget")),
    }


# match_details values are keyed by numeric type id; map the ones grading reads.
_MD_BY_NAME = {
    "Yellow cards": "yellow", "Yellow/red cards": "yellow_red", "Red cards": "red",
    "Offsides": "offsides", "Corner kicks": "corners", "Shots on target": "sot",
    "Shots off target": "shots_off", "Shots blocked": "shots_blocked",
    "Fouls": "fouls", "Goal attempts": "shots_total",
}


def _parse_match_details_counts(doc):
    """Parsed per-match counts from a match_details doc, or {}.

    A stat the feed did not supply is OMITTED, never zero-filled. 1H splits
    are not carried by this feed (values are full-time only), so corners_1h
    and cards_1h stay absent -- a 1H count market is unsettleable, not 0.
    """
    try:
        values = doc["doc"][0]["data"]["values"]
    except (KeyError, IndexError, TypeError):
        return {}
    out = {}
    for entry in values.values():
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        key = _MD_BY_NAME.get(name)
        val = entry.get("value") or {}
        pair = _pair(val)
        if key is None or pair is None:
            continue
        out[key] = pair
    # Derived shapes grading reads:
    if "corners" in out:
        out["corners_pair"] = out["corners"]
    if "yellow" in out and "red" in out:
        # cards = yellow + red combined; yellow EXCLUDES the second yellow,
        # red INCLUDES yellow/red dismissals (ORACLE grading.bookings_counts).
        y, r = out["yellow"], out["red"]
        out["cards"] = {"home": y["home"] + r["home"], "away": y["away"] + r["away"]}
        out["yellow"] = {"home": y["home"], "away": y["away"]}
        out["red"] = {"home": r["home"], "away": r["away"]}
    if "sot" in out:
        out["sot"] = out["sot"]
    if all(k in out for k in ("sot", "shots_off", "shots_blocked")):
        out["shots"] = {"home": out["sot"]["home"] + out["shots_off"]["home"] + out["shots_blocked"]["home"],
                        "away": out["sot"]["away"] + out["shots_off"]["away"] + out["shots_blocked"]["away"]}
    return out


def _specials_fields(numeric, cache_dir, use_cache=True):
    """Recorded specials fields for match <N>, or {} on ANY failure.

    Non-fatal by construction: the score is already resolved and MUST still
    be written when match_details is unreachable or malformed.
    """
    try:
        doc = _gismo_doc(f"match_details/{numeric}", cache_dir, use_cache)
        raw = _parse_match_details_counts(doc)
    except Exception as exc:  # noqa: BLE001 (a counts failure must never lose a score)
        print(f"[results_fetch] match_details {numeric} failed: {exc}", file=sys.stderr)
        return {}
    out = {}
    if "corners_pair" in raw:
        out["corners"] = raw["corners_pair"]
    for stat in ("offsides", "fouls", "shots", "sot"):
        if stat in raw:
            out[stat] = raw[stat]
    if "cards" in raw:
        block = dict(raw["cards"])
        if "yellow" in raw:
            block["yellow"] = raw["yellow"]
        if "red" in raw:
            block["red"] = raw["red"]
        out["cards"] = block
    return out


def _fetch_one_gismo(ev, cache_dir, use_cache=True):
    """One fixture via the gismo chain. Returns (row_or_None, kind, reason).

    kind: resolved | unplayed | error. row is the G.O.A.T.-shaped fixture row.
    """
    event_id = ev.get("eventId")
    numeric = event_id.split(":")[-1]
    try:
        ids = _match_info_ids(numeric, cache_dir, use_cache)
    except RuntimeError as exc:
        if _is_synthetic_id(numeric):
            return None, "unplayed", f"match_info unavailable for synthetic id: {exc}"
        return None, "error", f"match_info fetch failed: {exc}"
    if ids is None:
        return None, "unplayed", "match_info returned no team ids (match unknown to gismo)"
    result = None
    read_any = False
    last_err = None
    for side in ("home", "away"):
        uid = ids[side]["uid"]
        if uid is None:
            continue
        try:
            doc = _gismo_doc(f"stats_team_lastxextended/{uid}", cache_dir, use_cache)
        except RuntimeError as exc:
            # One side's doc failing must not lose the fixture while the
            # other side's doc is still unread -- try it before erroring.
            last_err = f"lastxextended fetch failed: {exc}"
            continue
        read_any = True
        entry = _find_match(doc, numeric)
        if entry is not None:
            result = _result_from_match(entry)
            break
    if result is None:
        if not read_any:
            return None, "error", last_err or "lastxextended fetch failed"
        return None, "unplayed", "no played result in either team's lastxextended (not played / postponed)"
    counts = _specials_fields(numeric, cache_dir, use_cache)
    if result.get("corners") is not None:
        counts.setdefault("corners", result["corners"])
    if result.get("shots_on_target") is not None:
        counts.setdefault("sot", result["shots_on_target"])
    row = {
        "eventId": event_id, "home": ev.get("home"), "away": ev.get("away"),
        "league": ev.get("league"), "kickoff_wat": ev.get("kickoff_wat"),
        "home_score": result["home_goals"], "away_score": result["away_goals"],
        "ht_home": result["home_goals_ht"], "ht_away": result["away_goals_ht"],
        "status": "Ended", "winner": ("home" if result["home_goals"] > result["away_goals"]
                                      else ("away" if result["away_goals"] > result["home_goals"] else "draw")),
        "source": SOURCE, "matched_by": "sr:match id",
        "counts": counts,
    }
    return row, "resolved", None


# ---------------------------------------------------------------- BetExplorer
_BE_TR = re.compile(r"<tr\b([^>]*)>(.*?)</tr>", re.S)
_BE_DT = re.compile(r'data-dt="(\d{1,2}),(\d{1,2}),(\d{4})')
_BE_TT = re.compile(r'class="table-main__tt">.*?<a href="[^"]*">(.*?)</a>', re.S)
_BE_RES = re.compile(r'class="table-main__result">(.*?)</td>', re.S)
_BE_PART = re.compile(r'class="table-main__partial"[^>]*>(.*?)</td>', re.S)
_BE_TOURN = re.compile(r'class="table-main__tournament"[^>]*>(.*?)</a>', re.S)
_BE_SCORE = re.compile(r"(\d{1,2}):(\d{1,2})")
_KIND_MARKERS = frozenset({"w", "women", "ladies", "fem", "u17", "u18", "u19", "u20", "u21", "u23",
                           "ii", "iii", "b", "res", "reserves", "youth"})
_NAME_STOP = frozenset({
    "fc", "cf", "sc", "ac", "cd", "ca", "club", "de", "afc", "fk", "sk", "if", "bk", "the", "rj", "sp", "rs",
    "mg", "pr", "sv", "vfl", "vfb", "tsg", "fsv", "as", "us", "ss", "ud", "rcd", "real", "atletico", "sporting",
    "deportivo", "united", "city", "utd", "al", "el", "fbc", "calcio", "ec", "se", "cr", "aa", "ad", "cs", "csd",
    "rc", "sd", "ue", "nk", "hnk", "jk"})


def _strip_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()


def parse_betexplorer_day(page):
    """Finished plain-score rows of a BetExplorer day-results page.

    Only a bare d:d result counts: POSTP./CAN./ABN./AWA. and AET/AfP
    (extra time / penalties) are skipped, so they can never be read as 0-0
    or graded. (Copied regexes from oracle_fetch_results.py.)
    """
    rows = []
    league = ""
    for attrs, body in _BE_TR.findall(page):
        tm = _BE_TOURN.search(body)
        if tm:
            league = _html.unescape(_strip_tags(tm.group(1)))
            continue
        dt, tt, res = _BE_DT.search(attrs), _BE_TT.search(body), _BE_RES.search(body)
        if not (dt and tt and res):
            continue
        sm = _BE_SCORE.fullmatch(_strip_tags(res.group(1)))
        if not sm:
            continue
        row = {"teams": _html.unescape(_strip_tags(tt.group(1))), "league": league,
               "date": f"{dt.group(3)}-{int(dt.group(2)):02d}-{int(dt.group(1)):02d}",
               "hg": int(sm.group(1)), "ag": int(sm.group(2)), "hg_ht": None, "ag_ht": None}
        pm = _BE_PART.search(body)
        hm = re.match(r"\((\d{1,2}):(\d{1,2})", _strip_tags(pm.group(1))) if pm else None
        if hm:
            row["hg_ht"], row["ag_ht"] = int(hm.group(1)), int(hm.group(2))
        rows.append(row)
    return rows


def _name_tokens(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", s)


def _same_team(a, b):
    """Same club: identity tokens contain each other; kind markers must agree."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    if {t for t in ta if t in _KIND_MARKERS} != {t for t in tb if t in _KIND_MARKERS}:
        return False
    ia = {t for t in ta if t not in _NAME_STOP and t not in _KIND_MARKERS and len(t) > 1}
    ib = {t for t in tb if t not in _NAME_STOP and t not in _KIND_MARKERS and len(t) > 1}
    return bool(ia and ib and (ia <= ib or ib <= ia))


#: League tier/kind qualifiers: if one side has one and the other does not,
#: the competitions differ -- even when the remaining tokens nest
#: ("Bundesliga" vs "Bundesliga 2", "Premier League" vs "Premier League
#: Cup", "Serie A" vs "Serie A Women" / "Serie B"). Country qualifiers
#: ("Jamaica", "Spain") are NOT in this set: those are why subset
#: matching exists at all.
_LEAGUE_TIER_TOKENS = frozenset({
    "2", "3", "ii", "iii", "iv", "a", "b", "c", "d",
    "women", "ladies", "fem", "youth",
    "u17", "u18", "u19", "u20", "u21", "u23",
    "res", "reserves", "cup",
    "north", "south", "east", "west",
    "northern", "southern", "eastern", "western", "central",
})


def _league_tokens(s):
    """League-name tokens: NFKD/ascii/lower like _name_tokens, plus a
    camelCase split so a concatenated name ("LaLiga") tokenises as the
    words it is ("la", "liga") and matches "Spain La Liga"."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    tokens = []
    for word in re.findall(r"[A-Za-z0-9]+", s):
        # Split camelCase humps: LaLiga -> La, Liga; UEFA stays one token.
        tokens.extend(re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+|\d+", word))
    return [t.lower() for t in tokens]


def _same_league(a, b):
    """Same competition: normalized identity tokens contain each other.

    BetExplorer tournament names and SportyBet league names differ in
    prefixes/suffixes ("Jamaica Premier League" vs "Premier League"), so
    exact equality is too strict; token-subset matching is the
    discriminator. Tier/kind qualifiers must AGREE on both sides (see
    _LEAGUE_TIER_TOKENS): "UEFA Youth League" and "UEFA Champions
    League" share {uefa, league} but differ on {youth} vs {champions},
    and must never match -- on 8 Dec 2026 the same pairing played in
    both on one day and the teams+date-only matcher took the wrong row.
    Single-letter tokens are kept, so "Serie A" never matches "Serie B".
    """
    ta = {t for t in _league_tokens(a) if t not in _NAME_STOP}
    tb = {t for t in _league_tokens(b) if t not in _NAME_STOP}
    if not (ta and tb):
        return False
    if ({t for t in ta if t in _LEAGUE_TIER_TOKENS}
            != {t for t in tb if t in _LEAGUE_TIER_TOKENS}):
        return False
    return ta <= tb or tb <= ta


def _day_gap(a, b):
    try:
        return abs((datetime.strptime(a, "%Y-%m-%d") - datetime.strptime(b, "%Y-%m-%d")).days)
    except (TypeError, ValueError):
        return None


def find_betexplorer_row(rows, home, away, day, league=None):
    """The BetExplorer row for home v away on day (+-1 day), or None.

    The nearest date wins; two different scores for the same pairing on the
    nearest date is ambiguous and yields None (never guess). When `league`
    is given, only rows from the same competition are candidates: the same
    pairing can play twice in one day (UEFA Youth League midday, UEFA
    Champions League 21:00 on 8 Dec 2026), and the league is the only
    discriminator -- BE day-page rows carry no kickoff time.
    """
    hits = []
    for r in rows:
        gap = _day_gap(r.get("date", ""), day)
        if gap is None or gap > 1:
            continue
        parts = str(r.get("teams") or "").split(" - ")
        if any(_same_team(" - ".join(parts[:i]), home) and _same_team(" - ".join(parts[i:]), away)
               for i in range(1, len(parts))):
            hits.append((gap, r))
    if not hits:
        return None
    best = min(g for g, _ in hits)
    near = [r for g, r in hits if g == best]
    if league:
        near = [r for r in near if _same_league(r.get("league", ""), league)]
        if not near:
            return None
    if len({(r["hg"], r["ag"]) for r in near}) > 1:
        return None
    return near[0]


def _fetch_betexplorer_day(day):
    y, m, d = day.split("-")
    proc = subprocess.run(
        ["curl", "-sS", "--max-time", str(BE_TIMEOUT_SEC),
         "-H", f"User-Agent: {BE_USER_AGENT}", BE_URL.format(y=int(y), m=int(m), d=int(d))],
        capture_output=True, text=True, timeout=BE_TIMEOUT_SEC + 10)
    if proc.returncode != 0:
        raise RuntimeError(f"betexplorer curl exit {proc.returncode}: {(proc.stderr or '').strip()[:200]}")
    return proc.stdout


def betexplorer_rows(days):
    """Parsed finished rows for each requested day page, best effort."""
    out, seen = [], set()
    for i, day in enumerate(sorted(set(days))):
        if i:
            time.sleep(BE_PACE_SEC)
        try:
            page_rows = parse_betexplorer_day(_fetch_betexplorer_day(day))
        except Exception as exc:  # noqa: BLE001 (second source must never break the first)
            print(f"[results_fetch] betexplorer {day} failed: {exc}", file=sys.stderr)
            continue
        for r in page_rows:
            key = (r["date"], r["teams"], r["hg"], r["ag"])
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out


def second_source_enabled():
    return (os.environ.get("GOAT_RESULTS_SECOND_SOURCE")
            or os.environ.get("ORACLE_RESULTS_SECOND_SOURCE", "on")).strip().lower() != "off"


def _record_day(ev, default):
    ko = str(ev.get("kickoff_wat") or "")
    m = re.match(r"(\d{4}-\d{2}-\d{2})", ko)
    return m.group(1) if m else default


def apply_second_source(events, fixtures, be_rows, date, kinds, now, prior_disputed=None):
    """Reconcile gismo fixtures with BetExplorer rows (D7, verbatim rules).

    Returns (fixtures, disputed, delta). kinds[eventId] is gismo's outcome
    (resolved | unplayed | error | deferred). Pure: no network.
    """
    by_id = {str(r.get("eventId")): r for r in fixtures}
    prior_disputed = prior_disputed or {}
    delta = {"confirmed": 0, "filled": 0, "disputed": 0, "resolved": 0, "unplayed": 0, "errors": 0}
    disputed, held, checked = [], set(), set()
    for ev in events:
        eid = str(ev.get("eventId"))
        ko = str(ev.get("kickoff_wat") or "")
        try:
            kdt = datetime.fromisoformat(ko.replace("Z", "+00:00"))
            if kdt.tzinfo is None:
                kdt = kdt.replace(tzinfo=timezone.utc)
            if kdt > now:
                continue
        except ValueError:
            pass
        row = by_id.get(eid)
        hit = find_betexplorer_row(be_rows, str(ev.get("home") or ""), str(ev.get("away") or ""),
                                   _record_day(ev, date),
                                   league=ev.get("league")) if be_rows else None
        if hit is None:
            continue
        checked.add(eid)
        be = [hit["hg"], hit["ag"]]
        if row is None:
            if kinds.get(eid) not in ("unplayed", "error"):
                continue  # deferred (not attempted): gismo gets its turn next run
            new = {"eventId": eid, "home": ev.get("home"), "away": ev.get("away"),
                   "league": ev.get("league"), "kickoff_wat": ev.get("kickoff_wat"),
                   "home_score": hit["hg"], "away_score": hit["ag"],
                   "ht_home": hit["hg_ht"], "ht_away": hit["ag_ht"],
                   "status": "Ended",
                   "winner": ("home" if hit["hg"] > hit["ag"] else ("away" if hit["ag"] > hit["hg"] else "draw")),
                   "source": SECOND_SOURCE, "matched_by": "team names + date",
                   "counts": {}}
            fixtures.append(new)
            by_id[eid] = new
            delta["filled"] += 1
            delta["resolved"] += 1
            delta["unplayed" if kinds.get(eid) == "unplayed" else "errors"] -= 1
            kinds[eid] = "filled"
        elif [row.get("home_score"), row.get("away_score")] == be:
            row["confirmed_by"] = SECOND_SOURCE
            delta["confirmed"] += 1
        else:
            gs = [row.get("home_score"), row.get("away_score")]
            print(f"[results_fetch] DISPUTED {eid} {ev.get('home')} v {ev.get('away')}: "
                  f"{row.get('source') or SOURCE} {gs[0]}-{gs[1]} vs {SECOND_SOURCE} {be[0]}-{be[1]} "
                  f"({hit['teams']}) - held ungraded", file=sys.stderr)
            disputed.append({"eventId": eid, "home": ev.get("home"), "away": ev.get("away"),
                             "gismo_score": gs, "betexplorer_score": be,
                             "betexplorer_teams": hit["teams"]})
            held.add(eid)
            delta["disputed"] += 1
            delta["resolved"] -= 1
    for eid, d in prior_disputed.items():
        row = by_id.get(eid)
        if eid in checked or row is None or eid in held:
            continue
        if [row.get("home_score"), row.get("away_score")] == d.get("gismo_score"):
            disputed.append(d)
            held.add(eid)
            delta["disputed"] += 1
            delta["resolved"] -= 1
    return [r for r in fixtures if str(r.get("eventId")) not in held], disputed, delta


# ---------------------------------------------------------------- driver
def is_srl(event):
    text = " ".join([str(event.get("league") or ""), str(event.get("home") or ""),
                     str(event.get("away") or "")]).lower()
    return "srl" in text or "simulated" in text


def to_recorded(fixtures):
    """ORACLE 'recorded' shape for settle_daily-style readers."""
    out = []
    for r in fixtures:
        counts = r.get("counts") or {}
        cards = counts.get("cards") or {}
        out.append({
            "event_id": r["eventId"], "home": r.get("home"), "away": r.get("away"),
            "home_goals": r.get("home_score"), "away_goals": r.get("away_score"),
            "home_goals_ht": r.get("ht_home"), "away_goals_ht": r.get("ht_away"),
            "corners": counts.get("corners"),
            "shots_on_target": counts.get("sot"),
            "cards": cards or None,
            "offsides": counts.get("offsides"), "fouls": counts.get("fouls"),
            "shots": counts.get("shots"),
            "source": r.get("source"), "matched_by": r.get("matched_by"),
            **({"confirmed_by": r["confirmed_by"]} if r.get("confirmed_by") else {}),
        })
    return out


def fetch_all(events, run_dir, date, workers=8, limit=None, use_cache=True,
              use_second_source=True):
    """Full fetch with progressive reruns. Returns (doc, counts)."""
    raw_dir = os.path.join(run_dir, "raw", "gismo_results")
    os.makedirs(raw_dir, exist_ok=True)
    out_path = os.path.join(run_dir, "results.json")
    prior = {}
    if os.path.exists(out_path):
        try:
            with open(out_path) as f:
                prior = json.load(f)
        except (OSError, ValueError):
            prior = {}
    # Carried over without a fetch (never a betexplorer-filled row: gismo is
    # retried so the richer counts can still arrive).
    have = {str(r["eventId"]): r for r in prior.get("fixtures") or []
            if isinstance(r, dict) and r.get("eventId") and r.get("source") != SECOND_SOURCE}
    prior_disputed = {str(d["eventId"]): d for d in (prior.get("header") or {}).get("disputed") or []
                      if isinstance(d, dict) and d.get("eventId")}
    deferred_first = {str(e) for e in ((prior.get("header") or {}).get("deferred") or [])}

    todo, kinds, missing = [], {}, {}
    for ev in events:
        eid = str(ev.get("eventId") or "")
        if not eid:
            continue
        if is_srl(ev):
            kinds[eid] = "srl"
            missing[eid] = {"eventId": eid, "home": ev.get("home"), "away": ev.get("away"),
                            "reason": "srl_simulated -- SRL fixtures are never acquired (standing guard)"}
            continue
        if eid in have:
            kinds[eid] = "resolved"
            continue
        todo.append(ev)
    # Deferred first; then the rest in file order.
    todo.sort(key=lambda ev: (0 if str(ev.get("eventId")) in deferred_first else 1))
    if limit is not None:
        todo = todo[:limit]

    fixtures = [have[eid] for eid in have]
    counts = {"resolved": len(fixtures), "unplayed": 0, "errors": 0, "deferred": 0}
    deadline = time.time() + DEADLINE_SEC
    consecutive_errors = [0]
    stop = threading.Event()

    def work(ev):
        if stop.is_set() or time.time() > deadline:
            return ev, None, "deferred", "deadline reached before attempt"
        row, kind, reason = _fetch_one_gismo(ev, raw_dir, use_cache)
        return ev, row, kind, reason

    with ThreadPoolExecutor(max_workers=max(1, min(8, workers))) as pool:
        futures = {pool.submit(work, ev): ev for ev in todo}
        for fut in as_completed(futures):
            ev = futures[fut]
            eid = str(ev.get("eventId"))
            try:
                _, row, kind, reason = fut.result()
            except Exception as exc:  # noqa: BLE001 (one fixture must never kill the run)
                kind, reason, row = "error", f"worker exception: {exc}", None
            kinds[eid] = kind
            if kind == "resolved":
                fixtures.append(row)
                counts["resolved"] += 1
                consecutive_errors[0] = 0
            elif kind == "unplayed":
                counts["unplayed"] += 1
                consecutive_errors[0] = 0
                missing[eid] = {"eventId": eid, "home": ev.get("home"), "away": ev.get("away"),
                                "reason": reason or "not_finished"}
            elif kind == "deferred":
                counts["deferred"] += 1
                missing[eid] = {"eventId": eid, "home": ev.get("home"), "away": ev.get("away"),
                                "reason": reason or "deferred"}
            else:
                counts["errors"] += 1
                consecutive_errors[0] += 1
                missing[eid] = {"eventId": eid, "home": ev.get("home"), "away": ev.get("away"),
                                "reason": reason or "error"}
                if consecutive_errors[0] >= MAX_CONSECUTIVE_ERRORS:
                    stop.set()

    # Second source (best effort; its failure never changes the flow).
    disputed = []
    delta = {}
    if use_second_source and second_source_enabled():
        try:
            # ORACLE parity (oracle_fetch_results.py): one day page per
            # distinct kickoff day in the slate, not just the run date --
            # a fixture kicking off across the WAT midnight boundary (or
            # a folder holding two dates' fixtures) lives on another
            # page, and the +-1-day tolerance in find_betexplorer_row
            # can only match rows from pages actually fetched.
            be_days = sorted({_record_day(ev, date) for ev in events} | {date})
            be_rows = betexplorer_rows(be_days)
        except Exception as exc:  # noqa: BLE001
            print(f"[results_fetch] betexplorer disabled by failure: {exc}", file=sys.stderr)
            be_rows = []
        if be_rows:
            fixtures, disputed, delta = apply_second_source(
                events, fixtures, be_rows, date, kinds,
                datetime.now(timezone.utc), prior_disputed)
            counts["resolved"] += delta.get("resolved", 0)
            counts["unplayed"] += delta.get("unplayed", 0)
            counts["errors"] += delta.get("errors", 0)
            # A BetExplorer fill moves the fixture OUT of missing.
            have_ids = {str(r.get("eventId")) for r in fixtures}
            for eid in [e for e in missing if e in have_ids]:
                del missing[eid]
            for d in disputed:
                missing[d["eventId"]] = {"eventId": d["eventId"], "home": d.get("home"),
                                         "away": d.get("away"),
                                         "reason": "DISPUTED",
                                         "gismo_score": d.get("gismo_score"),
                                         "betexplorer_score": d.get("betexplorer_score")}
    else:
        for eid, d in prior_disputed.items():
            disputed.append(d)

    deferred = [eid for eid, k in kinds.items() if k == "deferred"]
    doc = {
        "date": date,
        "source": SOURCE,
        "second_source": SECOND_SOURCE if (use_second_source and second_source_enabled()) else "off",
        "source_note": "gismo chain match_info -> stats_team_lastxextended -> match_details; "
                       "BetExplorer day page second source (D7). Agreement enforced upstream here; "
                       "settle readers are first-hit-wins and do NOT re-check.",
        "fetched_at": ts_now(),
        "fixtures_total": len(events),
        "fixtures_with_result": len(fixtures),
        "missing_count": len(missing),
        "counts": counts,
        "second_source_delta": delta,
        "fixtures": fixtures,
        "results": to_recorded(fixtures),
        "missing": [missing[eid] for eid in missing],
        "header": {"deferred": deferred, "disputed": disputed},
    }
    return doc, counts


def _load_event_list(path):
    """Load an event list file (bare list, or a dict with events/fixtures)."""
    if not os.path.exists(path) and os.path.exists(path + ".gz"):
        path = path + ".gz"
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt") as f:
        doc = json.load(f)
    if isinstance(doc, dict):
        return doc.get("events") or doc.get("fixtures") or []
    return doc


def merge_event_lists(primary, *extras):
    """Union event lists by eventId (F-238 late settlement).

    The morning fetch used to read events.json only, so fixtures the
    01:00 sweep had dropped as "already kicked off (early-pass owned)"
    were never in the fetch input and their legs stayed no_result forever
    (7 Dec 2026: 9 of the 10 no-result legs). Extras (e.g. the run's
    early_events.json) only ADD fixtures the primary list lacks; on an
    id clash the primary entry wins, so the merged list can never
    silently replace a fixture the main sweep acquired. Returns
    (merged_list, n_added). Entries without an eventId are skipped.
    """
    merged = list(primary)
    seen = {str(ev.get("eventId") or "") for ev in merged
            if isinstance(ev, dict)}
    added = 0
    for extra in extras:
        for ev in extra or []:
            if not isinstance(ev, dict):
                continue
            eid = str(ev.get("eventId") or "")
            if not eid or eid in seen:
                continue
            seen.add(eid)
            merged.append(ev)
            added += 1
    return merged, added


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fetch final scores for a run date (gismo chain + BetExplorer).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--date", default=None)
    ap.add_argument("--events-file", default=None)
    ap.add_argument("--include-events", action="append", default=None,
                    help="extra event-list file merged into the fetch input "
                         "by eventId (repeatable; e.g. early_events.json -- "
                         "F-238: fixtures the 01:00 sweep dropped from "
                         "events.json as early-pass owned)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--no-second-source", action="store_true")
    args = ap.parse_args(argv)

    events_path = args.events_file or os.path.join(args.run_dir, "events.json")
    out_path = args.out or os.path.join(args.run_dir, "results.json")
    date = args.date or os.path.basename(os.path.normpath(args.run_dir))
    events = _load_event_list(events_path)
    for extra_path in args.include_events or []:
        events, added = merge_event_lists(events, _load_event_list(extra_path))
        print(f"results: merged {added} extra fixtures from {extra_path} "
              f"(total input {len(events)})")
    doc, counts = fetch_all(events, args.run_dir, date, workers=args.workers,
                            limit=args.limit, use_cache=not args.no_cache,
                            use_second_source=not args.no_second_source)
    # Never clobber an existing non-empty file with an all-error run.
    if doc["fixtures_with_result"] == 0 and os.path.exists(out_path):
        try:
            with open(out_path) as f:
                prev = json.load(f)
            if prev.get("fixtures"):
                print(f"results: all-error run -- keeping existing {out_path} "
                      f"({len(prev['fixtures'])} results), not clobbering")
                return 0
        except (OSError, ValueError):
            pass
    with open(out_path, "w") as f:
        json.dump(doc, f, indent=1)
    print(f"results: {doc['fixtures_with_result']} with result, "
          f"{doc['missing_count']} missing, of {len(events)} "
          f"(confirmed {doc['second_source_delta'].get('confirmed', 0)}, "
          f"filled {doc['second_source_delta'].get('filled', 0)}, "
          f"disputed {len(doc['header']['disputed'])}) -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
