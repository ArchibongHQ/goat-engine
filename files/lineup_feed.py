#!/usr/bin/env python3
"""lineup_feed.py — F13 lineup / team-news feed into the F5c re-price ONLY.

Acquires confirmed lineups / team news in the pre-kickoff window and
turns them into a D20-shrunk lambda adjustment for the re-price.
Morning board UNCHANGED: lineups land 60-75 min pre-kickoff and
cannot feed the 06:00 board. This module feeds the re-price only.

Sources (free tier only — no purchase, no subscription, ever):
  1. Livescore squads (IN-PIPELINE, first choice). The pipeline
     already fetches match_squads for gated fixtures (morning 03:00
     attempt + midday fill) into `livescore_packet_<date>.json`.
     No key, no extra calls. Coverage is thin: on 7 Dec the morning
     attempt gated 4 of 106 fixtures (squads_ok 3) and the midday
     fill gated 7 of 107 (squads_ok 4); 99 fixtures carried
     coverage "no_lineup_coverage". `lineups_from_livescore_packet()`
     reads that packet; a fixture without coverage yields None with
     the reason — never an invented XI.
  2. API-Football free tier (LEADING external candidate, needs a
     free key). Free plan: 100 requests/day, all endpoints and
     competitions, no card. `GET /fixtures/lineups?fixture=<id>`
     returns formation, coach, starting XI + substitutes per side;
     lineups are usually confirmed ~1h before kickoff. At 100/day
     the feed covers booked legs only (~40 calls/day: 1 day-list
     call + 1 lineup call per booked fixture), never the whole
     board. Key registration is PETER'S step through the approved
     secure flow — this module never asks for, handles, or stores a
     key outside that flow; without a key the adapter reports
     "not_configured" and the re-price proceeds without lineups.
     Verified from the provider docs + two independent comparisons
     (8 Dec 2026); no live call was made (no key exists).
  3. FotMob via Firecrawl Local (FALLBACK, probed live 8 Dec 2026).
     A live scrape of a FotMob match page just now returned the full
     starting XI, formation and substitutes with no block (Boca
     Juniors vs Gimnasia LP, 29 Nov fixture). Two renderings exist:
     a table ("#### Team (4-3-3)" + rows) and a prose line ("Team
     (4-3-3): player - player, ..."); `parse_fotmob_lineups()`
     handles both. Open piece: match-URL discovery (FotMob team
     pages link match URLs — the xG fetcher already extracts them).
  4. TheSportsDB free key (NOT VIABLE on the free tier — probed
     live 8 Dec 2026). The documented `lookuplineup.php?id=<event>`
     on the public free key `123` returned exactly 5 rows for the
     docs' own example event (1032723) — the free tier silently caps
     arrays at 5 rows, so a full XI never arrives. Parser kept for
     completeness; it flags `truncated: True` whenever a side has
     fewer than 11 starters. Do not build on this source.

What a lineup becomes (AI Mode 0.15-0.35 xG, through the D20 guard):
  nominal shift: 1 missing core starter -> 0.15 xG; 2 -> 0.25;
  3+ or heavy rotation -> 0.35 (the AI Mode range, Loop-tunable).
  net shift: `shrink_lineup_adjustment(nominal)` — the D20 guard
  keeps 10% (LINEUP_KEEP_FRACTION = 0.10). A 0.15-0.35 deduction
  therefore becomes 0.015-0.035 goals. THE OPEN TENSION, stated
  not smoothed over: at 10% keep, the adjustment moves a pick's
  probability by roughly 0.3-0.7 points — below any decision
  threshold on its own. The re-price uses the net shift as a
  drop-condition input (adverse lineup + any shortening drops the
  leg; see `reprice.py`), and the paper trade measures the effect
  honestly. This module does NOT silently override D20: either the
  nominal deduction is sized knowing the shrink (it is — the
  mapping above), or revisiting D20 goes to Peter as a decision.
  The keeper feature (`keeper_lambda_shift`) applies at full
  strength per the module — it is the one usable lineup feature.

Stdlib only. No I/O except the API-Football adapter's single HTTPS
GET (urllib, no key in code) and the packet reader's file read.
"""

import json
import os
import re
import urllib.request

try:
    from lineup_shrinkage import (LINEUP_KEEP_FRACTION,
                                  apply_lineup_news,
                                  keeper_lambda_shift,
                                  shrink_lineup_adjustment)
except ImportError:  # pragma: no cover - direct-script fallback
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lineup_shrinkage import (LINEUP_KEEP_FRACTION,
                                  apply_lineup_news,
                                  keeper_lambda_shift,
                                  shrink_lineup_adjustment)

# AI Mode nominal deductions (xG), Loop-tunable parameters.
NOMINAL_SHIFT_ONE_MISSING = 0.15
NOMINAL_SHIFT_TWO_MISSING = 0.25
NOMINAL_SHIFT_HEAVY_ROTATION = 0.35

APIFOOTBALL_BASE = "https://v3.football.api-sports.io"
APIFOOTBALL_ENV_KEY = "APIFOOTBALL_KEY"


def nominal_lineup_shift(missing_core_starters=0, heavy_rotation=False):
    """Nominal lambda deduction (xG) for missing structure.

    0 missing -> 0.0 (no adjustment invented). 1 -> 0.15, 2 -> 0.25,
    3+ or heavy rotation -> 0.35 (the AI Mode 0.15-0.35 range).
    Returns a POSITIVE magnitude; the caller applies the sign
    (a deduction from the weakened side's lambda).
    """
    try:
        n = int(missing_core_starters or 0)
    except (TypeError, ValueError):
        raise ValueError("nominal_lineup_shift: missing_core_starters "
                         "must be a number, got %r"
                         % (missing_core_starters,))
    if n < 0:
        raise ValueError("nominal_lineup_shift: missing_core_starters "
                         "must be >= 0, got %r" % (n,))
    if heavy_rotation or n >= 3:
        return NOMINAL_SHIFT_HEAVY_ROTATION
    if n == 2:
        return NOMINAL_SHIFT_TWO_MISSING
    if n == 1:
        return NOMINAL_SHIFT_ONE_MISSING
    return 0.0


def net_lineup_shift(missing_core_starters=0, heavy_rotation=False):
    """Nominal -> net shift through the D20 guard, with full provenance.

    Returns {"nominal": ..., "net": ..., "keep_fraction": 0.10,
    "rule": "D20/Q11", ...}. The net is what enters the re-price;
    the nominal is kept beside it so the shrink is auditable, never
    hidden. A 0.15 nominal becomes 0.015 net — report both numbers.
    """
    nominal = nominal_lineup_shift(missing_core_starters, heavy_rotation)
    net = shrink_lineup_adjustment(nominal)
    return {
        "nominal": round(nominal, 4),
        "net": round(net, 4),
        "keep_fraction": LINEUP_KEEP_FRACTION,
        "missing_core_starters": int(missing_core_starters or 0),
        "heavy_rotation": bool(heavy_rotation),
        "rule": ("D20/Q11: line-ups do not improve score prediction — "
                 "shrunk toward zero until our own scored data shows "
                 "they help"),
    }


def lineup_shift_against_pick(net_shift_home, net_shift_away, pick_side):
    """Signed shrunk lambda shift against the picked side (goals).

    net_shift_home/away are the POSITIVE deduction magnitudes for
    each side (0.0 when nothing is missing). pick_side: "home" /
    "away" for a side pick, "over" for an Over-direction totals pick
    (either side weakened cuts total goals — the more adverse side
    governs), "under" is never a pick (rule 17). Returns a NEGATIVE
    number when the pick is adversely affected, 0.0 otherwise.
    """
    try:
        home = float(net_shift_home or 0.0)
        away = float(net_shift_away or 0.0)
    except (TypeError, ValueError):
        raise ValueError("lineup_shift_against_pick: shifts must be "
                         "numbers, got %r / %r"
                         % (net_shift_home, net_shift_away))
    side = str(pick_side or "").strip().lower()
    if side == "home":
        return -home
    if side == "away":
        return -away
    if side in ("over", "total", "totals"):
        return -max(home, away)
    raise ValueError("lineup_shift_against_pick: pick_side must be "
                     "'home', 'away' or 'over', got %r" % (pick_side,))


def apply_lineup_to_lambdas(lambda_home, lambda_away,
                            nominal_shift_home=0.0, nominal_shift_away=0.0,
                            keeper_shift_home=None, keeper_shift_away=None):
    """Adjusted (lambda_home, lambda_away, report) via the D20 guard.

    Thin wrapper over `lineup_shrinkage.apply_lineup_news` for the
    paper trade and for a future pre-kickoff re-analysis step. The
    nominal shifts here are POSITIVE deduction magnitudes (from
    `nominal_lineup_shift`); this wrapper negates them into the
    signed shifts the guard expects and lets the guard do the
    single shrink. Do NOT pass net (already-shrunk) shifts here:
    double-shrinking to 1% is a bug. The re-price path uses
    `net_lineup_shift` + `lineup_shift_against_pick` directly and
    does not call this.
    """
    return apply_lineup_news(
        lambda_home, lambda_away,
        lineup_shift_home=-(float(nominal_shift_home or 0.0)),
        lineup_shift_away=-(float(nominal_shift_away or 0.0)),
        keeper_shift_home=keeper_shift_home,
        keeper_shift_away=keeper_shift_away)


# ---------------------------------------------------------------- parsers

_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_PROSE_XI_RE = re.compile(
    r"^(.+?)\s*\((\d-\d-\d)\)\s*:\s*(.+)$")


def _clean_player_name(text):
    name = re.sub(r"\s+", " ", str(text or "")).strip()
    # FotMob prose lines carry a trailing period after the last XI name.
    return name.rstrip(".").strip()


def _parse_fotmob_prose_xi(line):
    """One prose XI line -> (team, formation, [names]) or None.

    Shape: "Boca Juniors (4-3-3): [Montero](...) - [Lozano](...),
    ... - ... - ..." — position groups separated by " - ".
    """
    m = _PROSE_XI_RE.match(line.strip())
    if not m:
        return None
    team, formation, rest = m.group(1), m.group(2), m.group(3)
    names = [_clean_player_name(n) for n in _LINK_RE.findall(rest)]
    names = [n for n in names if n]
    if len(names) < 11:
        return None
    return team.strip(), formation, names


def parse_fotmob_lineups(markdown):
    """Parse FotMob match-page markdown -> lineups per side.

    Handles both renderings seen live: the table form (repo fixture
    29 Nov: "#### Team (4-3-3)" + "| num | Name | rating |" rows,
    then a "Substitutes" table) and the prose form (live scrape 8 Dec
    2026: "Team (4-3-3): [player](...) - ..."). Returns
    {"home": {...}, "away": {...}, "source": "fotmob"} with each side
    {"team", "formation", "xi": [11 names], "substitutes": [names]}
    or {"status": "not_available", "reason": ...} when no XI parses.
    Order in the document is home first, away second.
    """
    text = markdown or ""
    sides = []
    # Prose form first: each XI is one line.
    for line in text.splitlines():
        parsed = _parse_fotmob_prose_xi(line)
        if parsed is not None:
            team, formation, names = parsed
            sides.append({"team": team, "formation": formation,
                          "xi": names[:11], "substitutes": []})
    if len(sides) >= 2:
        return {"home": sides[0], "away": sides[1], "source": "fotmob",
                "format": "prose"}
    # Table form: "#### Team (4-3-3)" sections with player rows.
    table_sides = []
    current = None
    in_subs = False
    for line in text.splitlines():
        head = re.match(r"^#{3,4}\s+(.+?)\s*\((\d-\d-\d)\)\s*$", line.strip())
        if head:
            current = {"team": head.group(1).strip(),
                       "formation": head.group(2),
                       "xi": [], "substitutes": []}
            table_sides.append(current)
            in_subs = False
            continue
        if current is None:
            continue
        if line.strip().lower().startswith("substitutes"):
            in_subs = True
            continue
        row = re.match(r"^\|\s*\d+\s*\|\s*([^|]+?)\s*\|\s*[^|]*\|\s*$",
                       line.strip())
        if row:
            name = _clean_player_name(row.group(1))
            # Strip FotMob inline markers: "(C)", cards, minute marks.
            name = re.sub(r"\s*\(C\)\s*", "", name).strip()
            name = re.sub(r"\s*\(\d+'\)\s*", "", name).strip()
            name = re.sub(r"\s*[🟨🟥⚽]\s*", "", name).strip()
            if not name or set(name) <= set("- "):
                continue
            (current["substitutes"] if in_subs
             else current["xi"]).append(name)
    table_sides = [s for s in table_sides if len(s["xi"]) >= 11]
    if len(table_sides) >= 2:
        return {"home": table_sides[0], "away": table_sides[1],
                "source": "fotmob", "format": "table"}
    return {"status": "not_available",
            "reason": ("fotmob: no full XI parsed (need 11 starters per "
                       "side; got %d side(s))" % len(table_sides or sides))}


def parse_thesportsdb_lineup(payload):
    """Parse a TheSportsDB lookuplineup payload -> lineups per side.

    Shape: {"lineup": [{strPlayer, strPosition, strHome "Yes"/"No",
    strSubstitute "Yes"/"No", ...}]}. Returns the same side shape as
    `parse_fotmob_lineups` plus "truncated": True whenever a side has
    fewer than 11 starters — the free tier silently caps arrays at 5
    rows (probed live 8 Dec 2026 on the docs' own example event),
    so a truncated result must never be treated as a full XI.
    """
    rows = (payload or {}).get("lineup") or []
    if not isinstance(rows, list):
        return {"status": "not_available",
                "reason": "thesportsdb: payload has no lineup list"}
    home = {"team": None, "formation": None, "xi": [], "substitutes": []}
    away = {"team": None, "formation": None, "xi": [], "substitutes": []}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = _clean_player_name(row.get("strPlayer"))
        if not name:
            continue
        side = home if str(row.get("strHome")).strip().lower() == "yes" \
            else away
        if side["team"] is None and row.get("strTeam"):
            side["team"] = str(row.get("strTeam"))
        if str(row.get("strSubstitute")).strip().lower() == "yes":
            side["substitutes"].append(name)
        else:
            side["xi"].append(name)
    truncated = len(home["xi"]) < 11 or len(away["xi"]) < 11
    return {"home": home, "away": away, "source": "thesportsdb",
            "truncated": truncated,
            "note": ("free tier caps arrays at 5 rows — a truncated XI "
                     "is not a full XI") if truncated else None}


def missing_from_xi(confirmed_xi, expected_xi):
    """Players in the expected XI who are NOT in the confirmed XI.

    The "missing core starter" determination needs a baseline: the
    expected XI (previous match's XI, a predicted lineup, or the
    squad list from the feed). This diff is the pure step; building
    the baseline is the pre-kickoff pass's job (Phase C follow-up —
    the morning pipeline carries no expected-XI baseline today).
    Names are matched case-insensitively on the surname-inclusive
    normalised form; returns the expected-XI names that are absent.
    """
    def _norm(name):
        return re.sub(r"\s+", " ", str(name or "")).strip().lower()

    confirmed = {_norm(n) for n in (confirmed_xi or [])}
    return [n for n in (expected_xi or [])
            if _norm(n) and _norm(n) not in confirmed]


def lineups_from_livescore_packet(packet, event_id):
    """Lineups for one fixture from the in-pipeline livescore packet.

    packet: the parsed `livescore_packet_<date>.json` dict; event_id:
    "sr:match:<digits>". Returns {"home": {...}, "away": {...},
    "source": "livescore_squads", "status": "ok"} on a real XI, or
    {"status": "not_available", "reason": ...} when the packet has no
    squads for the fixture (no_lineup_coverage / not_yet_published /
    absent) — never an invented XI.
    """
    live = (packet or {}).get("livescore") or {}
    entry = live.get(str(event_id)) or {}
    squads = entry.get("squads") or {}
    if not squads:
        return {"status": "not_available",
                "reason": "livescore: no squads block for this fixture"}
    if squads.get("status") == "empty_no_coverage" or \
            squads.get("coverage") in ("no_coverage", "no_lineup_coverage"):
        return {"status": "not_available",
                "reason": ("livescore: %s"
                           % (squads.get("reason")
                              or squads.get("coverage")
                              or "no lineup coverage"))}
    home = squads.get("home") or {}
    away = squads.get("away") or {}

    def _names(side):
        out = []
        for player in side.get("xi") or []:
            if isinstance(player, dict):
                # F-288 (D-66, 10 Dec 2026): livescore_phaseb writes
                # player names ONLY under "player_name_quarantined"
                # (the quarantine rule — player names are quarantined
                # data, never "playername"/"name"). The stored packet
                # is the contract; read it first and keep the legacy
                # keys only as fallbacks. Names are kept as stored
                # ("Surname, Firstname"); never reformat them — the
                # D-66 baseline and the confirmed XI both come from
                # this reader, so the diff stays in one form.
                name = (player.get("player_name_quarantined")
                        or player.get("playername")
                        or player.get("name"))
            else:
                name = player
            name = _clean_player_name(name)
            if name:
                out.append(name)
        return out

    home_xi, away_xi = _names(home), _names(away)
    if len(home_xi) < 11 or len(away_xi) < 11:
        return {"status": "not_available",
                "reason": ("livescore: squads present but XI incomplete "
                           "(home %d, away %d starters)"
                           % (len(home_xi), len(away_xi)))}
    return {"home": {"team": None, "formation": home.get("formation"),
                     "xi": home_xi,
                     "substitutes": _names(
                         {"xi": home.get("substitutes") or []})},
            "away": {"team": None, "formation": away.get("formation"),
                     "xi": away_xi,
                     "substitutes": _names(
                         {"xi": away.get("substitutes") or []})},
            "source": "livescore_squads", "status": "ok"}


# ---------------------------------------------------------------- API-Football

def fetch_apifootball_lineups(fixture_id, api_key=None, timeout=25):
    """Fetch one fixture's lineups from API-Football (free tier).

    fixture_id: the API-Football fixture id (NOT the Sportradar
    sr:match: id — mapping fixture ids is the caller's job; the
    day-list call `GET /fixtures?date=<date>` returns them).
    api_key: the free-tier key, from the environment
    (`APIFOOTBALL_KEY`) or passed in — NEVER hardcoded, never
    requested by this module. Without a key returns
    {"status": "not_configured", ...} and makes no call. With a key
    returns the parsed lineups (same side shape as the other
    parsers) or {"status": "not_available", "reason": ...} on any
    failure — a feed failure never blocks the re-price.
    No purchase: the free tier is 100 requests/day; the caller must
    stay inside it (booked legs only, ~1 call per leg).
    """
    key = api_key or os.environ.get(APIFOOTBALL_ENV_KEY)
    if not key:
        return {"status": "not_configured",
                "reason": ("apifootball: no API key (free-key registration "
                           "is Peter's step through the secure flow; "
                           "re-price proceeds without lineups)")}
    try:
        fid = int(fixture_id)
    except (TypeError, ValueError):
        return {"status": "not_available",
                "reason": "apifootball: fixture_id must be numeric, got %r"
                          % (fixture_id,)}
    url = ("%s/fixtures/lineups?fixture=%d" % (APIFOOTBALL_BASE, fid))
    req = urllib.request.Request(
        url, headers={"x-apisports-key": str(key),
                      "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.load(resp)
    except Exception as e:  # noqa: BLE001 - feed failure is not_available
        return {"status": "not_available",
                "reason": "apifootball: fetch failed (%s: %s)"
                          % (type(e).__name__, e)}
    rows = (payload or {}).get("response") or []
    if not isinstance(rows, list) or len(rows) < 2:
        return {"status": "not_available",
                "reason": "apifootball: no lineups in response "
                          "(not yet published?)",
                "response": payload}

    def _side(row):
        team = (row or {}).get("team") or {}

        def _names(entries):
            out = []
            for p in entries or []:
                if not isinstance(p, dict):
                    continue
                name = (p.get("player") or {}).get("name")
                name = _clean_player_name(name)
                if name:
                    out.append(name)
            return out

        return {
            "team": team.get("name"),
            "formation": row.get("formation"),
            "xi": _names(row.get("startXI")),
            "substitutes": _names(row.get("substitutes")),
            "coach": ((row.get("coach") or {}).get("name")),
        }

    # Response order is home first, away second (provider docs).
    out = {"home": _side(rows[0]), "away": _side(rows[1]),
           "source": "apifootball", "status": "ok"}
    if len(out["home"]["xi"]) < 11 or len(out["away"]["xi"]) < 11:
        out["status"] = "not_available"
        out["reason"] = ("apifootball: XI incomplete (home %d, away %d)"
                         % (len(out["home"]["xi"]), len(out["away"]["xi"])))
    return out
