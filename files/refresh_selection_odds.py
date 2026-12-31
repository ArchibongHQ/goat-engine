"""Refresh shipped selection odds from the book (F-340).

Repo-parameterised port of a one-off run-folder script: no run path
or date is baked in. For every SELECTION verdict, re-fetch the event
from the SportyBet Nigeria event endpoint (or a fresh-enough cached
copy under <run-dir>/raw/odds/), find the exact booked market /
specifier / outcome, and update the verdict odds in place. A shipped
market that is no longer offered is a pivot, not a no-bet (C-plus):
the best story-aligned / penalty-ranked replacement market still
offered in the fresh payload is assigned (board_gate
.assign_replacement, never Under, pivot recorded). Only when no
assignable replacement remains priced does the fixture become a
NO_BET, coded no_markets -- odds_check_gate is not a C-plus
exception and is never created (14 Dec 2026 board withheld).

The verdicts write is atomic (temp file in the same directory,
fsync, os.replace). Fetching uses curl --compressed with a browser
User-Agent (urllib truncates large bodies on this egress path);
bizCode 19411 (rate limited) is retried with capped backoff.

find_price / mark_gone / refresh are pure apart from the injected
fetch function, so they are unit-testable offline:

    stats = refresh(verdicts, fetch_fn)   # fetch_fn(event_id) -> dict | None

Usage:
    python3 refresh_selection_odds.py --run-dir <dir> [--date YYYY-MM-DD]
        [--verdicts verdicts.json] [--swapped swapped_verdicts_<date>.json]
        [--cache-max-age 3600] [--pace 0.4] [--dry-run]

--verdicts / --swapped relative paths resolve inside --run-dir.
--swapped, when given, restores that file's verdicts into the
verdicts envelope before refreshing. --date only labels the fresh
odds source (book_fresh_<date>); without it the label is book_fresh.
--dry-run fetches and reports counts but writes nothing (neither
verdicts nor odds cache).

--arbiter-final is the signed-final route used after Arbiter
promotion and before final slips. It reprices the exact fixture,
market, specifier and outcome only, records built odds, refreshed
odds, drift, retrieved time and snapshot, and disables rescue,
regate and candidate refresh. Odds drift alone never drops,
swaps, refills, watchlists or erases a final while the exact
market remains offered. A gone exact market, a kicked-off fixture
or a kickoff inside the named buffer becomes a named exception
for that leg only, with no invented replacement. A listing page
that does not show the exact market is uncertainty and waits for
the per-event exact read.

Snapshot coherence (14 Dec 2026 an-verifier HARD withhold): the
refresh atomically writes events_fresh_<date>.json -- the exact
payload markets it priced from, merged over the base events.json --
and engine_selfcheck points --events at that snapshot, so D7/D8
and the D2/D3 live 1X2 read the same snapshot the verdict odds
came from. Kicked-off / inside-buffer selections become NO_BET
(kicked_off / buffer, bucket kicked_off) before any refresh,
validator or self-check, so dead legs never inflate the systemic
share denominator. HTTP 429 stops the refresh queue; fixtures
already refreshed keep their coherent snapshot entry and the rest
keep their prior coherent entry (reuse, never a mixed comparator).
"""
import argparse
import copy
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
EVENT_URL = ("https://www.sportybet.com/api/ng/factsCenter/event"
             "?eventId={}&productId=3")
# F-346 batch listing: pcUpcomingEvents returns up to 100 events per
# page WITH the requested markets (verified live 12 Dec 2026: 6 market
# ids x 100 events = 1.74MB in 4.0s; 23 ids x 100 = HTTP 504, so ids
# are chunked). 451 per-event fetches become ~32 listing pages.
LISTING_URL = ("https://www.sportybet.com/api/ng/factsCenter/"
               "pcUpcomingEvents?sportId=sr%3Asport%3A1&marketId={}"
               "&pageSize={}&pageNum={}&todayGames=false&timeline=24")
LISTING_MARKET_CHUNK = 6
LISTING_PAGE_SIZE = 100
LISTING_PACE = 2.0  # 0.5s triggered 19411 on pages 2+ (6 Dec); 2s clean
GONE_CODE = "no_markets"
GONE_BUCKET = "no_value"
RATE_LIMIT_BIZ_CODE = 19411
OK_BIZ_CODES = (None, 10000)
# F-346: reuse the acquire inventory cache (raw/odds/<match>.json)
# for up to just under the 2h odds-age gate; checked_at carries the
# cache file's real mtime, never 'now', so reuse stays truthful.
DEFAULT_CACHE_MAX_AGE = 6900.0
DEFAULT_PACE = 0.4
MAX_ATTEMPTS = 4
RETRY_BACKOFF_BASE = 10.0  # F-346: slice-E flares cleared at 10s cooldown; 60s base serialised the queue
RETRY_BACKOFF_CAP = 40.0
FETCH_TIMEOUT = 30
KICKOFF_BUFFER_MINUTES = 10
# D2/D3 recompute from the live 1X2, so a batch listing refresh
# always carries market 1 alongside the selection markets --
# otherwise the DC/DNB price would be fresh and its 1X2 stale.
SNAPSHOT_ALWAYS_MARKET_IDS = ("1",)

_GONE_NULL_FIELDS = (
    "market", "outcome", "odds", "confidence", "value_edge",
    "raw_edge", "implied_prob", "combined_score", "bookAs",
    "market_id", "market_family", "p_fair_live", "edge_live_pts",
    "devig_method_live",
)


SNAPSHOT_WINDOW_SECONDS = 3600.0
# Main priced artefacts are renamed aside on invalidation and
# rebuilt by regeneration after the refresh. Early pass
# artefacts are never in this set: the early board is already
# booked, nothing in main regeneration rebuilds it, and the
# report carries its standing row and code from these files.
# Renaming early_slips.json aside made the booked early row
# vanish from the delivered board face (lane 186 finding 2).
PRICED_ARTEFACTS = ("slips.json", "checklist.json", "checklist.html",
                    "report.html")
EARLY_BOOKED_ARTEFACTS = ("early_slips.json",
                          "early_codes.json",
                          "early_booking.json")


def _new_snapshot_id(now_fn=None):
    stamp = (now_fn or _now_iso)().replace("-", "").replace(":", "")
    return "snap-%s-%s" % (stamp, uuid.uuid4().hex[:8])


def _canonical_specifier(specifier):
    """(kind, line) with the hcp=X:Y dialect folded to X-Y."""
    text = str(specifier or "").strip()
    m = re.match(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$", text)
    if m:
        return "hcp", float(int(m.group(1)) - int(m.group(2)))
    m = re.match(r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$", text)
    if m:
        return ("total" if m.group(1) in ("total", "line") else "hcp",
                float(m.group(2)))
    return (None, None) if text else ("", None)


def _specifier_matches(want, entry_specifier):
    if str(entry_specifier or "") == str(want or ""):
        return True
    want_kind, want_line = _canonical_specifier(want)
    entry_kind, entry_line = _canonical_specifier(entry_specifier)
    return (want_kind is not None and want_kind == entry_kind
            and want_line is not None and entry_line is not None
            and abs(want_line - entry_line) < 1e-9)


def _markets_of(payload):
    if isinstance(payload, dict):
        data = payload.get("data")
        return data.get("markets") or [] if isinstance(data, dict) else []
    return payload if isinstance(payload, list) else []


def _find_market(payload, book_as):
    """Inventory-exact market for a bookAs identity, or None.

    Tier 1: market_id + dialect-normalised specifier + outcome.
    Tier 2: the exact priced product (name + specifier + outcome)
    under a different id, unique -- 15 Dec Handicap 14/16, where
    the verdict carried market 16's Asian product under id 14 and
    exact-id matching dropped every such leg."""
    book_as = book_as or {}
    markets = [m for m in _markets_of(payload) if isinstance(m, dict)]
    desc = book_as.get("selection_desc")

    def has_outcome(m):
        return any(isinstance(o, dict) and o.get("desc") == desc
                   for o in m.get("outcomes") or [])

    # Market id is a GROUP id (864 clean-sheet variants, 92 team
    # totals): name is part of identity (Peter booking identity
    # rule). Id+specifier+outcome first-match priced Away Team
    # Clean Sheet Yes at Draw Or Any Clean Sheet's 1.24 on
    # 17 Dec 2026. Name-exact when a name is on record.
    want_name = str(book_as.get("market_name") or "")
    tier1 = [m for m in markets
             if str(m.get("id")) == str(book_as.get("market_id"))
             and (not want_name
                  or str(m.get("name") or "") == want_name)
             and _specifier_matches(book_as.get("specifier"),
                                    m.get("specifier"))
             and has_outcome(m)]
    if len(tier1) == 1:
        return tier1[0]
    if len(tier1) > 1:
        return None  # ambiguous identity fails closed, never first
    if _canonical_specifier(book_as.get("specifier"))[0] != "hcp":
        return None
    exact = [m for m in markets
             if str(m.get("name") or "")
             == str(book_as.get("market_name") or "")
             and str(m.get("specifier") or "")
             == str(book_as.get("specifier") or "")
             and has_outcome(m)]
    return exact[0] if len(exact) == 1 else None


def _now_iso():
    return (datetime.now(timezone.utc)
            .isoformat(timespec="seconds").replace("+00:00", "Z"))


def find_price(payload, book_as):
    """Exact booked price from an event payload, or None if gone.

    The market is the inventory-exact product for the bookAs
    identity (see _find_market): dialect specifiers normalise
    (hcp=-1 == hcp=0:1) and a wrong market_id is repaired to the
    exact product, never to a same-line different-settlement
    market."""
    market = _find_market(payload, book_as)
    if market is None:
        return None
    for outcome in market.get("outcomes") or []:
        if isinstance(outcome, dict) and outcome.get("desc") == \
                (book_as or {}).get("selection_desc"):
            try:
                return float(outcome["odds"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def find_market_implied(payload, book_as):
    """Margin-removed implied % for exact outcome, or None.

    Proportional de-vig across the exact market/specifier outcomes:
    (1/odds) / sum(1/odds_i). Refreshing odds without recomputing
    implied left value/EV judged at the stale price (F-345)."""
    market = _find_market(payload, book_as)
    if market is not None:
        inv = {}
        for outcome in market.get("outcomes") or []:
            if not isinstance(outcome, dict):
                continue
            try:
                odds = float(outcome["odds"])
            except (KeyError, TypeError, ValueError):
                continue
            if odds > 1:
                inv[outcome.get("desc")] = 1.0 / odds
        total = sum(inv.values())
        mine = inv.get(book_as.get("selection_desc"))
        # Overlapping outcomes are not a partition: Double Chance
        # 1X/12/X2 inverse odds sum to ~2.17, Excluded Goals to ~5.
        # Proportional de-vig across them understates implied by
        # 2-5x and manufactures value edge (14 Dec 2026: Kampala
        # DC 12 @1.28 implied recorded 35.79%). A partition book
        # overround sits near 1.0-1.3; above that the implied is
        # not derivable this way -- return None and keep the
        # analysis-stage implied (coherence_gate repairs any
        # already-corrupted record from the best_line basis).
        # This is the non-partition fallback (metric_definitions):
        # never a fabricated fair price from overlapping outcomes.
        if total > 1.30:
            return None
        return round(100.0 * mine / total, 2) if mine and total else None
    return None


def mark_gone(verdict):
    """Turn a SELECTION whose shipped market vanished into a NO_BET.

    Last resort only: callers first try assign_replacement against
    the fresh payload. The original pick is kept under
    gated_original_pick for audit; the shipped fields are nulled so
    no stale market/odds/confidence can be booked or displayed.
    Code no_markets (a C-plus exception): no assignable market
    remains priced for this fixture."""
    verdict["gated_original_pick"] = {
        "market": verdict.get("market"),
        "outcome": verdict.get("outcome"),
        "odds": verdict.get("odds"),
    }
    verdict["verdict"] = "NO_BET"
    for key in _GONE_NULL_FIELDS:
        verdict[key] = None
    verdict["specifier"] = ""
    verdict["no_bet_reason_code"] = GONE_CODE
    verdict["no_bet_bucket"] = GONE_BUCKET
    verdict.pop("needs_odds_refresh", None)
    verdict["no_bet_reason"] = (
        "No bet (%s): shipped market no longer offered at fresh "
        "odds check and no assignable replacement market remains "
        "priced." % GONE_CODE)
    # Fresh-payload proof: events.json is the morning inventory
    # and still lists the markets; R21 must judge this no-bet on
    # the fresh check, not the stale packet (15 Dec Barrow).
    verdict["no_markets_proof"] = {
        "checked_at": _now_iso(), "source": "fresh_event_payload"}
    evaluated = verdict.get("evaluated_families") or {}
    if isinstance(evaluated, dict):
        for family in evaluated.values():
            if isinstance(family, dict):
                family["selected"] = False
    return verdict


def _parse_kickoff(text):
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def convert_dead_to_no_bet(verdicts, now=None,
                           buffer_minutes=KICKOFF_BUFFER_MINUTES,
                           cutoff_now=None):
    """SELECTIONs kicked off / inside the booking buffer -> NO_BET.

    Fixture retained, selection removed, original pick kept under
    gated_original_pick. Two clocks govern the conversion and
    they must never be merged. The cutoff clock, cutoff_now,
    is the stated regeneration time when one is named: a
    kickoff at or before that time plus the buffer is
    excluded. The wall clock, now, sets the label: past
    kickoff codes kicked_off, a future kickoff inside the
    cutoff codes buffer, because the validator fails a future
    kicked_off and a fixture that has not kicked off must
    never be described as though it has. On 25 Dec 2026 the
    stated regeneration time was 12:15 Nigerian time and the
    wall clock read 11:53, so the 12:00 fixture is buffer,
    not kicked_off. Both codes carry bucket kicked_off.
    Returns the converted eventIds. Idempotent. A buffer
    NO_BET whose kickoff has since passed at the wall clock
    relabels kicked_off; other NO_BETs are untouched."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = cutoff_now or now
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=timezone.utc)
    converted = []
    for verdict in verdicts:
        if not isinstance(verdict, dict):
            continue
        stale_buffer = (
            verdict.get("verdict") == "NO_BET"
            and verdict.get("no_bet_reason_code") == "buffer")
        if verdict.get("verdict") != "SELECTION" \
                and not stale_buffer:
            continue
        kickoff = _parse_kickoff(verdict.get("kickoff_wat"))
        if kickoff is None:
            continue
        if stale_buffer and kickoff > now:
            continue
        if kickoff > cutoff + timedelta(minutes=buffer_minutes):
            continue
        code = "kicked_off" if kickoff <= now else "buffer"
        was_arbiter_final = _is_arbiter_final(verdict)
        arbiter_identity = {
            "eventId": verdict.get("eventId"),
            "market": verdict.get("market"),
            "specifier": verdict.get("specifier") or "",
            "outcome": verdict.get("outcome"),
            "bookAs": copy.deepcopy(verdict.get("bookAs")),
            "built_odds": verdict.get("odds"),
        }
        if not stale_buffer:
            verdict["gated_original_pick"] = {
                "market": verdict.get("market"),
                "specifier": verdict.get("specifier") or "",
                "outcome": verdict.get("outcome"),
                "odds": verdict.get("odds"),
                "bookAs": verdict.get("bookAs"),
            }
        verdict["verdict"] = "NO_BET"
        if was_arbiter_final:
            verdict["arbiter_final"] = False
            verdict["arbiter_exception"] = dict(
                arbiter_identity, code=code, reason_code=code,
                kickoff_wat=verdict.get("kickoff_wat"))
        # A hard No bet is never slip eligible. Leaving the
        # selection stamp true failed the board verifier as a
        # No bet stamped eligible on 24 December 2026.
        verdict["slip_eligible"] = False
        if isinstance(verdict.get("arbiter"), dict):
            verdict["arbiter"]["slip_eligible"] = False
        for key in _GONE_NULL_FIELDS:
            verdict[key] = None
        verdict["specifier"] = ""
        verdict["no_bet_reason_code"] = code
        verdict["no_bet_bucket"] = "kicked_off"
        # The named regeneration time travels on the row, so
        # the validator and the checklist judge the buffer
        # against the same cutoff that excluded the fixture,
        # while the kicked off label stays judged against
        # the wall clock.
        verdict["excluded_at_regen_time_wat"] = (
            cutoff.astimezone(
                timezone(timedelta(hours=1))).isoformat())
        verdict["excluded_wall_time_wat"] = (
            now.astimezone(
                timezone(timedelta(hours=1))).isoformat())
        if verdict.get("no_bet_root_cause") == "buffer":
            verdict["no_bet_root_cause"] = code
        verdict["no_bet_reason"] = (
            "No bet (%s): kickoff %s Nigerian time is %s; "
            "the stated regeneration time is %s Nigerian "
            "time and the wall clock is %s Nigerian time. "
            "Fixture retained on the board as a named No bet "
            "row, selection removed before booking." % (
                code, verdict.get("kickoff_wat"),
                "already passed at the wall clock"
                if code == "kicked_off"
                else "inside the %d minute bookable buffer "
                     "after the stated regeneration time"
                     % buffer_minutes,
                verdict["excluded_at_regen_time_wat"],
                verdict["excluded_wall_time_wat"]))
        evaluated = verdict.get("evaluated_families") or {}
        if isinstance(evaluated, dict):
            for family in evaluated.values():
                if isinstance(family, dict):
                    family["selected"] = False
        converted.append(verdict.get("eventId"))
    return converted


def _snapshot_market(market):
    """One fetched market in events.json shape, prices verbatim.

    The event endpoint carries outcomes as a list of
    {desc, odds, probability}; events.json carries a desc->odds
    dict. Conversion changes representation only -- id, name,
    desc, specifier and every price are copied exactly."""
    out = {k: copy.deepcopy(v) for k, v in market.items()
           if k != "outcomes"}
    outcomes = {}
    probability = {}
    inactive = []
    raw = market.get("outcomes")
    if isinstance(raw, dict):
        for desc, odds in raw.items():
            try:
                outcomes[desc] = float(odds)
            except (TypeError, ValueError):
                continue
    elif isinstance(raw, list):
        for outcome in raw:
            if not isinstance(outcome, dict) \
                    or outcome.get("desc") is None:
                continue
            try:
                outcomes[outcome["desc"]] = float(outcome["odds"])
            except (KeyError, TypeError, ValueError):
                continue
            try:
                probability[outcome["desc"]] = float(
                    outcome["probability"])
            except (KeyError, TypeError, ValueError):
                pass
            if outcome.get("isActive") in (0, False):
                inactive.append(outcome["desc"])
    out["outcomes"] = outcomes
    if probability:
        out["outcomes_probability"] = probability
    out.setdefault("specifier", market.get("specifier") or "")
    if inactive:
        out["outcomes_inactive"] = inactive
    return out


def build_fresh_snapshot(base_events, payloads, verdicts=None,
                         snapshot_id=None):
    """Events-format snapshot from the exact payloads priced from.

    base_events: the run's events.json list (may be empty).
    payloads: {eventId: (payload, retrieved_at_iso)} collected by
    refresh/batch_refresh -- only usable payloads actually applied.
    Each fetched market replaces the base market with the same
    (id, specifier) verbatim; unfetched markets/fixtures keep their
    base entry and its original retrieved_at, so every fixture's
    snapshot timestamp truthfully matches the odds_check.checked_at
    of the price taken from it. Fixtures with a payload but no base
    entry are synthesised from the verdict identity fields."""
    by_id = {}
    order = []
    for event in base_events or []:
        if isinstance(event, dict) and event.get("eventId"):
            # No deepcopy: base_events is freshly loaded by the
            # caller and not reused; copying a full-day inventory
            # (788MB on 20 Dec 2026) OOM-killed the refresh (rc137)
            # before verdicts were written.
            by_id[event["eventId"]] = event
            order.append(event["eventId"])
    verdict_by_id = {v.get("eventId"): v for v in verdicts or []
                     if isinstance(v, dict) and v.get("eventId")}
    for event_id, (payload, retrieved_at) in (payloads or {}).items():
        data = payload.get("data") if isinstance(payload, dict) else None
        markets = data.get("markets") if isinstance(data, dict) else None
        if not markets:
            continue
        event = by_id.get(event_id)
        if event is None:
            verdict = verdict_by_id.get(event_id) or {}
            event = {"eventId": event_id,
                     "home": verdict.get("home"),
                     "away": verdict.get("away"),
                     "league": verdict.get("league"),
                     "kickoff_wat": verdict.get("kickoff_wat"),
                     "odds": {"markets": []}}
            by_id[event_id] = event
            order.append(event_id)
        odds = event.get("odds")
        if not isinstance(odds, dict):
            odds = {}
            event["odds"] = odds
        merged = {}
        merged_order = []
        for market in odds.get("markets") or []:
            if not isinstance(market, dict):
                continue
            key = (str(market.get("id")), str(market.get("name") or ""), market.get("specifier") or "")
            if key not in merged:
                merged_order.append(key)
            merged[key] = market
        fresh_keys = []
        for market in markets:
            if not isinstance(market, dict) or market.get("id") is None:
                continue
            converted = _snapshot_market(market)
            key = (str(converted.get("id")),
                   str(converted.get("name") or ""),
                   converted.get("specifier") or "")
            if key not in merged:
                merged_order.append(key)
            merged[key] = converted
            fresh_keys.append("%s|%s|%s" % key)
        odds["markets"] = [merged[key] for key in merged_order]
        odds["market_count"] = len(odds["markets"])
        odds["retrieved_at"] = retrieved_at
        odds["source"] = "book_fresh_snapshot"
        if snapshot_id:
            odds["snapshot_id"] = snapshot_id
            event["snapshot_id"] = snapshot_id
        event["snapshot_retrieved_at"] = retrieved_at
        event["snapshot_fresh_markets"] = sorted(set(fresh_keys))
    return [by_id[event_id] for event_id in order]



def _payload_usable(payload):
    if not isinstance(payload, dict) \
            or payload.get("bizCode") not in OK_BIZ_CODES:
        return False
    data = payload.get("data")
    return isinstance(data, dict) and bool(data.get("markets"))


def _payload_empty_markets(payload):
    """True only for an explicit gone answer: OK bizCode, data
    dict, markets an empty list. A missing markets key, a rate
    limit or a transport failure is unknown, never gone (16 Dec
    2026: Nam Dinh v Bac Ninh returned bizCode 10000 with zero
    markets; counting it failed left the leg pending forever and
    withheld the board on R32)."""
    if not isinstance(payload, dict) \
            or payload.get("bizCode") not in OK_BIZ_CODES:
        return False
    data = payload.get("data")
    return isinstance(data, dict) and data.get("markets") == []


def _candidate_priority(v):
    edge = v.get("value_edge")
    edge = edge if isinstance(edge, (int, float)) else -999
    conf = v.get("confidence")
    conf = conf if isinstance(conf, (int, float)) else 0
    return (-edge, -conf, str(v.get("kickoff_wat") or ""))


def _book_as(verdict):
    """Exact booking identity, wherever the gate left it.

    Gated picks have top-level bookAs nulled; the identity survives
    under gated_original_pick.bookAs (F-346: candidate refresh used
    {} and counted every gated candidate 'gone')."""
    for src in (verdict, verdict.get("gated_original_pick") or {},
                verdict.get("story_pick") or {}):
        if isinstance(src, dict) and isinstance(src.get("bookAs"), dict) \
                and src["bookAs"].get("market_id") is not None:
            return src["bookAs"]
    return {}


def _is_arbiter_final(verdict):
    """True only for a signed Arbiter final selection row."""
    if not isinstance(verdict, dict):
        return False
    if verdict.get("arbiter_final") is False:
        return False
    arbiter = verdict.get("arbiter")
    return bool(
        verdict.get("arbiter_final") is True
        or verdict.get("source") == "arbiter_final"
        or ("arbiter_final" not in verdict
            and isinstance(arbiter, dict)
            and arbiter.get("mode") == "live"
            and isinstance(arbiter.get("final_pick"), dict)))


def _arbiter_identity(verdict):
    return {
        "eventId": verdict.get("eventId"),
        "market": verdict.get("market"),
        "specifier": verdict.get("specifier") or "",
        "outcome": verdict.get("outcome"),
        "bookAs": copy.deepcopy(_book_as(verdict)),
    }


def _numeric_odds(value):
    if isinstance(value, bool):
        return None
    try:
        odds = float(value)
    except (TypeError, ValueError):
        return None
    return odds if odds > 1 else None



def _sync_exact_identity_copies(verdict):
    """Refresh exact-identity evaluated copies with the signed row.

    Lane616 commit 6: exact identity copies inside evaluated
    lines refresh before build, so a family best line, priced
    line, or totals line naming the signed final can never
    carry the pre-refresh price into slip construction beside
    the refreshed verdict row. Copies on any other identity
    keep their own numbers. Audit audited odds bind from the
    signed row audit record, never from the refreshed price,
    so a moved price still reads stale until bound audit
    refresh clears it.
    """
    if not _is_arbiter_final(verdict):
        return 0
    refreshed = _numeric_odds(verdict.get("odds"))
    if refreshed is None:
        return 0
    identity = _arbiter_identity(verdict)
    book = identity.get("bookAs") or {}
    fields = ("odds", "implied_prob", "value_edge", "raw_edge",
              "claimed_raw_edge_pts", "ev_value",
              "odds_age_hours", "odds_retrieved_at",
              "odds_snapshot_id")
    audit = ((verdict.get("goal_verifier") or {})
             .get("evidence_audit") or {})
    audited = _numeric_odds(
        audit.get("audited_odds")) if isinstance(audit, dict) else None
    synced = 0

    def sync(row):
        nonlocal synced
        if not isinstance(row, dict):
            return
        if str(row.get("market") or "").strip() != str(
                identity["market"] or "").strip():
            return
        if str(row.get("specifier") or "").strip() != str(
                identity["specifier"] or "").strip():
            return
        if str(row.get("outcome") or "").strip() != str(
                identity["outcome"] or "").strip():
            return
        row_id = row.get("market_id")
        book_id = book.get("market_id")
        if row_id not in (None, "") and book_id not in (None, "") \
                and str(row_id) != str(book_id):
            return
        for field in fields:
            if verdict.get(field) is not None:
                row[field] = copy.deepcopy(verdict[field])
        row["odds"] = refreshed
        row_audit = ((row.get("goal_verifier") or {})
                     .get("evidence_audit") or {})
        if audited is not None and isinstance(row_audit, dict) \
                and row_audit:
            row_audit["audited_odds"] = audited
        synced += 1

    families = verdict.get("evaluated_families") or {}
    if isinstance(families, dict):
        for record in families.values():
            if not isinstance(record, dict):
                continue
            sync(record.get("best_line"))
            for key in ("priced_legs", "priced_lines",
                        "evaluated_lines", "lines", "candidates"):
                rows = record.get(key)
                if isinstance(rows, list):
                    for row in rows:
                        sync(row)
    rows = verdict.get("priced_legs")
    if isinstance(rows, list):
        for row in rows:
            sync(row)
    return synced

def _stamp_arbiter_refresh(verdict, built_odds, source):
    """Record one exact repricing of a signed final.

    Built odds stay on the record beside refreshed odds, drift,
    retrieved time and snapshot. The Arbiter record, its final
    pick and any Double Chance cover stamp move to the same
    refreshed price and snapshot, because those stamps bind the
    shipped selection. The market, specifier and outcome never
    move here.
    """
    refreshed = _numeric_odds(verdict.get("odds"))
    built = _numeric_odds(built_odds)
    identity = _arbiter_identity(verdict)
    record = {
        "built_odds": built,
        "refreshed_odds": refreshed,
        "drift": (round(refreshed - built, 4)
                  if built is not None and refreshed is not None
                  else None),
        "drift_fraction": (
            round((refreshed - built) / built, 6)
            if built is not None and refreshed is not None
            else None),
        "odds_retrieved_at": verdict.get("odds_retrieved_at"),
        "snapshot_id": verdict.get("odds_snapshot_id"),
        "odds_source": source,
        "market": identity["market"],
        "specifier": identity["specifier"],
        "outcome": identity["outcome"],
        "bookAs": identity["bookAs"],
    }
    # Audit separation, commit 5 finality: a fresh price is
    # not a fresh evidence audit. Odds refresh alone never
    # clears stale audit, even when refreshed odds land
    # exactly on audited odds; only the bound audit refresh
    # after this step may clear it. Refreshed odds leaving
    # audited odds, or an audit naming another identity,
    # stamps stale with its reason here so no later stage
    # reads the moved price as audited.
    record["audit_stale_cleared"] = False
    audit = ((verdict.get("goal_verifier") or {})
             .get("evidence_audit") or {})
    if isinstance(audit, dict) and audit:
        audited_odds = _numeric_odds(audit.get("audited_odds"))
        identity_mismatch = (
            (audit.get("audited_eventId") not in (None, "")
             and str(audit.get("audited_eventId"))
             != str(verdict.get("eventId")))
            or (audit.get("audited_market") not in (None, "")
                and str(audit.get("audited_market"))
                != str(identity["market"]))
            or (audit.get("audited_specifier") is not None
                and str(audit.get("audited_specifier"))
                != str(identity["specifier"] or ""))
            or (audit.get("audited_outcome") not in (None, "")
                and str(audit.get("audited_outcome"))
                != str(identity["outcome"])))
        if identity_mismatch:
            verdict["evidence_audit_stale"] = True
            audit["stale_reason"] = "audit_identity_mismatch"
            audit["bound_audit"] = False
        elif audited_odds is not None and refreshed is not None \
                and audited_odds != refreshed:
            verdict["evidence_audit_stale"] = True
            audit["stale_reason"] = \
                "audited_odds_mismatch_current"
            audit["bound_audit"] = False
        record["audit_stale_after_refresh"] = bool(
            verdict.get("evidence_audit_stale"))
    verdict["arbiter_odds_refresh"] = record
    record["exact_identity_copies_synced"] = \
        _sync_exact_identity_copies(verdict)
    arbiter = verdict.get("arbiter")
    if isinstance(arbiter, dict):
        arbiter["built_odds"] = built
        arbiter["refreshed_odds"] = refreshed
        arbiter["odds_drift"] = record["drift"]
        arbiter["odds_retrieved_at"] = (
            verdict.get("odds_retrieved_at"))
        arbiter["odds_snapshot_id"] = (
            verdict.get("odds_snapshot_id"))
        arbiter["odds_source"] = source
        final = arbiter.get("final_pick")
        if isinstance(final, dict):
            final["built_odds"] = built
            final["odds"] = refreshed
            final["odds_drift"] = record["drift"]
            final["odds_retrieved_at"] = (
                verdict.get("odds_retrieved_at"))
            final["odds_snapshot_id"] = (
                verdict.get("odds_snapshot_id"))
            final["odds_source"] = source
    cover = verdict.get("double_chance_cover")
    if isinstance(cover, dict):
        cover["built_odds"] = built
        cover["odds"] = refreshed
        cover["odds_drift"] = record["drift"]
        cover["odds_retrieved_at"] = (
            verdict.get("odds_retrieved_at"))
        cover["snapshot_id"] = verdict.get("odds_snapshot_id")
        cover["source"] = source
        # The exact refresh reprices a signed final inside
        # the same board generation. The cover stamp must
        # bind that generation beside the refreshed odds and
        # snapshot, never fall back to the interim snapshot
        # only binding the row generation already superseded
        # at promotion on 25 Dec 2026.
        generation = str(
            verdict.get("generation_id") or "").strip()
        if generation:
            cover["generation_id"] = generation
            cover["binding"] = "board_generation_and_snapshot"
    if refreshed is not None:
        # Every Arbiter final odds claim moves to the refreshed
        # price: the opening sentence, the headline divergence
        # sentence repeated later in the rationale, and the
        # separate headline divergence field. The written
        # headline odds are a different claim and stay as
        # written, because the pattern anchors on the Arbiter
        # final label (lane 186 finding 5). The match crosses
        # decimal points and abbreviation full stops inside a
        # market or outcome name, such as Team Total St. Pauli
        # Over, to the first at-odds claim after the label,
        # and it can never cross into the written headline
        # claim or the closing sentences (lane 188 finding B).
        for field in ("rationale", "headline_divergence"):
            text = verdict.get(field)
            if isinstance(text, str):
                verdict[field] = re.sub(
                    r"(Arbiter final: (?:"
                    r"(?!\bWritten headline\b"
                    r"|\bChosen engine\b"
                    r"|\bThe Arbiter final is\b)[^.]"
                    r"|\.(?=\d)|\.(?=\s[A-Z])|\.(?=[A-Z]))*?"
                    r" at odds )"
                    r"\d+(?:\.\d+)?",
                    r"\g<1>%.2f" % refreshed, text)
    cover = verdict.get("double_chance_cover")
    if isinstance(cover, dict):
        note = cover.get("missing_split_note")
        rationale = verdict.get("rationale")
        if isinstance(note, str) and note \
                and isinstance(rationale, str) \
                and note not in rationale:
            # The missing win and draw split stays printed in
            # full words beside the refreshed cover stamp. No
            # split is invented here.
            verdict["rationale"] = (rationale.rstrip()
                                    + " " + note).strip()
    return record


def _mark_arbiter_gone(verdict, checked_at=None,
                       snapshot_id=None):
    """Named lawful exception for one gone signed final.

    No replacement is assigned. The original exact identity and
    built odds stay in the audit record, the row becomes the
    existing no_markets no-bet shape, and every other final is
    untouched.
    """
    identity = _arbiter_identity(verdict)
    built_odds = _numeric_odds(verdict.get("odds"))
    mark_gone(verdict)
    gated = verdict.get("gated_original_pick")
    if isinstance(gated, dict):
        gated["specifier"] = identity["specifier"]
        gated["bookAs"] = identity["bookAs"]
    verdict["arbiter_final"] = False
    verdict["slip_eligible"] = False
    arbiter = verdict.get("arbiter")
    if isinstance(arbiter, dict):
        arbiter["slip_eligible"] = False
    proof = verdict.get("no_markets_proof")
    if isinstance(proof, dict) and checked_at:
        proof["checked_at"] = checked_at
    verdict["arbiter_exception"] = {
        "code": "market_gone",
        "reason_code": GONE_CODE,
        "eventId": identity["eventId"],
        "market": identity["market"],
        "specifier": identity["specifier"],
        "outcome": identity["outcome"],
        "bookAs": identity["bookAs"],
        "built_odds": built_odds,
        "checked_at": checked_at or (
            proof.get("checked_at")
            if isinstance(proof, dict) else None),
        "snapshot_id": snapshot_id,
    }
    return verdict


def _queue_priority(v):
    """Kickoff first (soonest dies first), then edge, then confidence."""
    edge = v.get("value_edge")
    edge = edge if isinstance(edge, (int, float)) else -999
    conf = v.get("confidence")
    conf = conf if isinstance(conf, (int, float)) else 0
    return (str(v.get("kickoff_wat") or "9999"), -edge, -conf)


def _age_hours(retrieved_iso, now_iso):
    try:
        a = datetime.fromisoformat(retrieved_iso.replace("Z", "+00:00"))
        b = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        return round(max(0.0, (b - a).total_seconds()) / 3600.0, 2)
    except (AttributeError, ValueError):
        return 0.0


def _stamp_fresh(verdict, now_fn):
    """True when the verdict price stamp is inside the snapshot window."""
    checked = verdict.get("odds_retrieved_at") or (
        verdict.get("odds_check") or {}).get("checked_at")
    if not checked or not verdict.get("odds_snapshot_id"):
        return False
    age = _age_hours(str(checked), now_fn())
    return 0.0 <= age <= SNAPSHOT_WINDOW_SECONDS / 3600.0


def _restamp_edge_labels(verdict):
    """Restamp edge gate labels after a repricing.

    Every refresh route that can move odds, value edge, raw
    edge or expected value ends here, pre-verify and Arbiter
    final alike. The board gate restamp adds the edge labels
    the refreshed values prove and removes the ones they no
    longer prove, preserving Arbiter and audit labels. It
    never changes the selection: a labelled final stands and
    ranks lower, which is Peter standing treatment. A missing
    board gate sibling leaves the labels as recorded, the same
    defensive shape the rescue route uses, and the validator
    then fails by name instead of the refresh crashing.
    """
    try:
        from board_gate import restamp_edge_gate_labels
        restamp_edge_gate_labels([verdict])
    except Exception:
        pass


def _apply_payload(verdict, payload, retrieved_at, source, now_fn,
                   snapshot_id=None):
    """Apply one usable payload; return 'ok' or 'gone'."""
    book_as = _book_as(verdict)
    price = find_price(payload, book_as)
    if price is None:
        return "gone"
    verdict["odds"] = price
    implied = find_market_implied(payload, book_as)
    if implied is not None:
        verdict["implied_prob"] = implied
    check = verdict.get("odds_check")
    check = dict(check) if isinstance(check, dict) else {}
    checked_at = retrieved_at or now_fn()
    check.update({
        "checked": True, "book_odds": price,
        "market": book_as.get("market_name") or verdict.get("market"),
        "outcome": book_as.get("selection_desc") or verdict.get("outcome"),
        "story_odds": check.get("story_odds") or price,
        "match": True, "odds_source": source,
        "checked_at": checked_at})
    if snapshot_id:
        check["snapshot_id"] = snapshot_id
        verdict["odds_snapshot_id"] = snapshot_id
    verdict["odds_check"] = check
    verdict["odds_retrieved_at"] = checked_at
    # Truthful age: cache/listing retrieval time, not application time.
    verdict["odds_age_hours"] = _age_hours(checked_at, now_fn())
    verdict.pop("needs_odds_refresh", None)
    verdict.pop("odds_snapshot_carried", None)
    try:
        import coherence_gate
        coherence_gate.normalise(verdict)
    except Exception:
        pass
    # Repricing must move ev_value with the price on its declared
    # basis (c_hat*odds + P(push) - 100, metric_definitions).
    # Normalise does this; restamp explicitly so a normalise
    # failure can never ship a stale ev_value at the new price
    # (validator R25, 16 Dec 2026).
    _c_hat = verdict.get("c_hat")
    if isinstance(_c_hat, (int, float)) and price:
        _push = verdict.get("p_push_pct")
        if not isinstance(_push, (int, float)):
            _pp = verdict.get("p_push")
            _push = _pp * 100.0 if isinstance(_pp, (int, float)) \
                and _pp <= 1 else 0.0
        verdict["ev_value"] = round(_c_hat * price + _push - 100.0, 1)
        verdict["negative_ev"] = bool(verdict["ev_value"] < 0)
        verdict["ev_basis"] = "c_hat_plus_push"
        # Printed claims must move with the repriced EV and raw edge.
        # Leaving the pre-refresh stamps shipped ev_printed_pts and
        # claimed_raw_edge_pts from the old price (validator R33,
        # 20 Dec 2026 Getafe v Levante).
        verdict["ev_printed_pts"] = verdict["ev_value"]
        # dc_basis carries a printed EV too. Restamp it from
        # the repriced pick on Double Chance and Draw No Bet,
        # and clear it on any other market, where it can only
        # describe a superseded pick (validator R33, 24 Dec
        # 2026 Dinamo City: dc_basis kept the old Double
        # Chance -6.1 after the pick moved markets).
        _fam_now = str(verdict.get("market_family")
                       or "").strip().lower()
        _market_now = str(verdict.get("market") or "").lower()
        if _fam_now in ("double_chance", "draw_no_bet") or (
                not _fam_now and ("double chance" in _market_now
                                  or "draw no bet"
                                  in _market_now)):
            verdict["dc_basis"] = (
                "unconditional EV: P(win)=%.1f%% "
                "P(push)=%.1f%% P(lose)=%.1f%% "
                "confidence=%.1f%% EV=%+.1f pts"
                % (float(_c_hat), float(_push),
                   max(0.0, 100.0 - float(_c_hat)
                       - float(_push)),
                   float(_c_hat), verdict["ev_value"]))
        else:
            verdict.pop("dc_basis", None)
            verdict.pop("p_win_dc", None)
        _raw = verdict.get("raw_prob")
        _implied = verdict.get("implied_prob")
        if isinstance(_raw, (int, float)) and isinstance(
                _implied, (int, float)):
            verdict["raw_edge"] = round(float(_raw) - float(_implied), 4)
            verdict["claimed_raw_edge_pts"] = verdict["raw_edge"]
    # Double Chance is non-partition, so find_market_implied
    # returns None and the branches below used to overwrite the
    # pricing stamp with analysis_implied_kept..., failing
    # validator R33 on every DC pick (20 Dec 2026 board). Price
    # DC from the fresh actual triple margin-removed instead,
    # through the one canonical repair.
    _fam = str(verdict.get("market_family") or "").strip().lower()
    if _fam == "double_chance" or (
            not _fam and "double chance"
            in str(verdict.get("market") or "").lower()):
        _keys = {"home or draw": "1X", "1x": "1X", "1 or x": "1X",
                 "home or away": "12", "12": "12", "1 or 2": "12",
                 "draw or away": "X2", "x2": "X2", "x or 2": "X2"}
        _market = _find_market(payload, book_as) or {}
        _triple = {}
        for _o in _market.get("outcomes") or []:
            if not isinstance(_o, dict):
                continue
            _k = _keys.get(str(_o.get("desc") or "").strip().lower())
            try:
                _odds = float(_o["odds"])
            except (KeyError, TypeError, ValueError):
                continue
            if _k and _odds > 1:
                _triple[_k] = _odds
        try:
            import goat_pricing
            verdict.update(goat_pricing.repair_verdict_pricing(
                verdict,
                dc_odds=_triple if len(_triple) == 3 else None))
            verdict.pop("devig_stale_cleared", None)
        except Exception:
            # Never ship a stale DC edge claim unpriced: suppress.
            verdict["edge_suppressed"] = True
            verdict["edge_suppressed_reason"] = "dc_refresh_unpriced"
            for _f in ("raw_edge", "value_edge", "edge_live_pts",
                       "claimed_raw_edge_pts", "ev_value",
                       "ev_printed_pts"):
                verdict[_f] = None
            verdict["slip_eligible"] = False
        # The Double Chance early return repriced every edge
        # field. Restamp the edge labels here, or an Arbiter
        # final crossing below zero ships unlabelled (25 Dec
        # 2026, Annaba and Blida).
        _restamp_edge_labels(verdict)
        return "ok"
    # Odds/implied just moved: live de-vig fields must describe
    # this price, not the pre-refresh pick (14 Dec audit).
    if implied is not None:
        verdict["p_fair_live"] = round(implied / 100.0, 6)
        verdict["devig_method_live"] = "proportional_refresh"
        verdict["edge_live_pts"] = verdict.get("raw_edge")
        verdict.pop("devig_stale_cleared", None)
    elif isinstance(verdict.get("implied_prob"), (int, float)):
        # Non-partition refresh: analysis-stage implied kept (see
        # find_market_implied); live fields describe that basis.
        verdict["p_fair_live"] = round(
            verdict["implied_prob"] / 100.0, 6)
        verdict["devig_method_live"] = \
            "analysis_implied_kept_non_partition_refresh"
        verdict["edge_live_pts"] = verdict.get("raw_edge")
        verdict.pop("devig_stale_cleared", None)
    else:
        verdict["p_fair_live"] = None
        verdict["edge_live_pts"] = None
        verdict["devig_method_live"] = None
        verdict["devig_stale_cleared"] = \
            "refresh could not reprice implied"
    _restamp_edge_labels(verdict)
    return "ok"


_DC_OUTCOME_KEYS = {
    "home or draw": "1X", "1x": "1X", "1 or x": "1X",
    "home or away": "12", "12": "12", "1 or 2": "12",
    "draw or away": "X2", "x2": "X2", "x or 2": "X2"}


def _is_double_chance(verdict):
    fam = str(verdict.get("market_family") or "").strip().lower()
    return fam == "double_chance" or (
        not fam and "double chance"
        in str(verdict.get("market") or "").lower())


def _dc_pending_reason(verdict, payload):
    """Named pending reason for a signed Double Chance final.

    A complete actual triple prices the final coherently. An
    exact outcome offered without the other two outcomes is
    uncertainty pending the per-event exact read, exactly as
    a listing absence is: the validator only accepts a Double
    Chance edge claim priced from the actual triple margin
    removed, or a suppressed claim on an ineligible pick, and
    drift alone must never make a signed final ineligible
    while its exact market stands offered. Invalid exact
    odds, a partial win and draw split, a cover claim that
    contradicts the claimed chance, and a contradictory
    triple all fail closed under their own names. Nothing is
    applied, swapped or erased on any of these paths, and no
    split is invented. Returns None when the payload prices
    the final, or when the exact market is absent and the
    gone path owns the decision.
    """
    if not _is_double_chance(verdict):
        return None
    split = [verdict.get("p_win"), verdict.get("p_draw")]
    numeric_split = [
        isinstance(value, (int, float))
        and not isinstance(value, bool) for value in split]
    if any(numeric_split) and not all(numeric_split):
        return "dc_partial_split_contradiction"
    cover = verdict.get("double_chance_cover")
    if isinstance(cover, dict):
        cover_pct = cover.get("cover_pct")
        if isinstance(cover_pct, (int, float)) \
                and not isinstance(cover_pct, bool):
            for claim in ("c_hat", "confidence"):
                claimed = verdict.get(claim)
                if isinstance(claimed, (int, float)) \
                        and not isinstance(claimed, bool) \
                        and abs(float(claimed)
                                - float(cover_pct)) > 0.6:
                    return "dc_cover_claim_contradiction"
    book_as = _book_as(verdict)
    market = _find_market(payload, book_as)
    if market is None:
        return None
    triple = {}
    for outcome in market.get("outcomes") or []:
        if not isinstance(outcome, dict):
            continue
        key = _DC_OUTCOME_KEYS.get(
            str(outcome.get("desc") or "").strip().lower())
        if not key:
            continue
        odds = _numeric_odds(outcome.get("odds"))
        if outcome.get("desc") == book_as.get("selection_desc") \
                and odds is None:
            return "dc_exact_outcome_invalid_odds"
        if odds is None:
            continue
        if key in triple and abs(triple[key] - odds) > 1e-9:
            return "dc_triple_contradiction"
        triple[key] = odds
    selected = _DC_OUTCOME_KEYS.get(
        str(verdict.get("outcome") or "").strip().lower())
    if selected is None or selected not in triple:
        return "dc_exact_outcome_invalid_odds"
    if len(triple) != 3:
        return "dc_triple_incomplete_pending_exact_read"
    return None


def _apply_payload_mode(verdict, payload, retrieved_at, source,
                        now_fn, snapshot_id=None,
                        arbiter_final=False):
    """Apply a payload, preserving a signed final exactly.

    Ordinary refresh keeps its existing behaviour. Arbiter final
    mode restores the signed identity after the exact price
    update, recomputes eligibility from the refreshed pricing
    state, then stamps built odds, refreshed odds, drift,
    retrieved time and snapshot. Odds drift alone never drops
    or fences the final while the exact market is offered. A
    Double Chance final whose payload cannot price it from a
    complete actual triple stays pending under a named reason
    with identity, built odds and eligibility untouched.
    """
    if not arbiter_final or not _is_arbiter_final(verdict):
        return _apply_payload(
            verdict, payload, retrieved_at, source, now_fn,
            snapshot_id=snapshot_id)
    identity = _arbiter_identity(verdict)
    prior_record = verdict.get("arbiter_odds_refresh")
    built_odds = (
        prior_record.get("built_odds")
        if isinstance(prior_record, dict)
        and _numeric_odds(prior_record.get("built_odds"))
        is not None else verdict.get("odds"))
    prior_eligible = verdict.get("slip_eligible")
    prior_suppressed = bool(verdict.get("edge_suppressed"))
    prior_ineligible_reason = str(
        verdict.get("slip_ineligible_reason") or "")
    arbiter = verdict.get("arbiter")
    prior_arbiter_eligible = (
        arbiter.get("slip_eligible")
        if isinstance(arbiter, dict) else None)
    pending_reason = _dc_pending_reason(verdict, payload)
    if pending_reason:
        verdict["needs_odds_refresh"] = True
        verdict["arbiter_refresh_pending_reason"] = pending_reason
        verdict.pop("odds_snapshot_id", None)
        verdict.pop("odds_snapshot_carried", None)
        return "pending"
    outcome = _apply_payload(
        verdict, payload, retrieved_at, source, now_fn,
        snapshot_id=snapshot_id)
    if outcome != "ok":
        return outcome
    # Pricing repair replaces nested records with its own
    # copy, so the Arbiter record is read again from the
    # verdict before eligibility is stamped on it.
    arbiter = verdict.get("arbiter")
    verdict.pop("arbiter_refresh_pending_reason", None)
    verdict["verdict"] = "SELECTION"
    verdict["market"] = identity["market"]
    verdict["specifier"] = identity["specifier"]
    verdict["outcome"] = identity["outcome"]
    if identity["bookAs"]:
        verdict["bookAs"] = identity["bookAs"]
    if verdict.get("edge_suppressed"):
        # A named suppression that still stands after exact
        # repricing keeps the pick out of slips honestly. The
        # reason is on the record, never drift alone.
        verdict["slip_eligible"] = False
        if isinstance(arbiter, dict):
            arbiter["slip_eligible"] = False
    elif prior_suppressed or prior_ineligible_reason.startswith(
            "edge suppressed"):
        # The refreshed state prices cleanly, so the prior
        # suppression stamp must not keep the final out of
        # slips. Eligibility is recomputed from the priced
        # state in both directions (lane 186 finding 3).
        verdict["slip_eligible"] = True
        verdict["slip_ineligible_reason"] = None
        if isinstance(arbiter, dict):
            arbiter["slip_eligible"] = True
    else:
        if prior_eligible is not None:
            verdict["slip_eligible"] = prior_eligible
        if isinstance(arbiter, dict) \
                and prior_arbiter_eligible is not None:
            arbiter["slip_eligible"] = prior_arbiter_eligible
    _stamp_arbiter_refresh(verdict, built_odds, source)
    return outcome


def _rescue_gone(verdict, payload, retrieved_at=None, source=None,
                 snapshot_id=None, now_fn=_now_iso):
    """Assign a replacement market still offered in the fresh
    payload; True when assigned. Board-gate import is lazy and
    defensive: a missing sibling falls back to mark_gone."""
    try:
        from board_gate import assign_replacement, reconcile_reasons
    except Exception:
        return False

    def price_fn(cand):
        book_as = {"market_id": cand.get("market_id"),
                   "specifier": cand.get("specifier") or "",
                   "selection_desc": cand.get("outcome"),
                   "market_name": cand.get("market")}
        price = find_price(payload, book_as)
        if price is None:
            return None
        return price, find_market_implied(payload, book_as)

    try:
        # Slice 8: this path runs only because the shipped market
        # is gone from the fresh payload; price_fn is the live
        # booking-price check a runner-up promotion must pass.
        assigned = bool(assign_replacement(
            verdict, price_fn=price_fn, market_gone=True))
        if assigned:
            # A rescued DC leg is priced from this payload's actual
            # triple, like _apply_payload; without it the final
            # sweep suppresses the edge and R30 FAILs the ineligible
            # selection (20 Dec 2026: Arnedo, Teungueth).
            _fam = str(verdict.get("market_family") or "").strip().lower()
            if _fam == "double_chance" or (
                    not _fam and "double chance"
                    in str(verdict.get("market") or "").lower()):
                _keys = {"home or draw": "1X", "1x": "1X",
                         "home or away": "12", "12": "12",
                         "draw or away": "X2", "x2": "X2"}
                _ba = {"market_id": verdict.get("market_id"),
                       "specifier": verdict.get("specifier") or "",
                       "selection_desc": verdict.get("outcome"),
                       "market_name": verdict.get("market")}
                _market = _find_market(payload, _ba) or {}
                _triple = {}
                for _o in _market.get("outcomes") or []:
                    if not isinstance(_o, dict):
                        continue
                    _k = _keys.get(
                        str(_o.get("desc") or "").strip().lower())
                    try:
                        _odds = float(_o["odds"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if _k and _odds > 1:
                        _triple[_k] = _odds
                try:
                    import goat_pricing
                    verdict.update(
                        goat_pricing.repair_verdict_pricing(
                            verdict,
                            dc_odds=_triple
                            if len(_triple) == 3 else None))
                    verdict.pop("devig_stale_cleared", None)
                except Exception:
                    pass
            # Reason text must name the shipped replacement, not
            # the gone pick (R27 structural FAIL, 20 Dec 2026).
            try:
                reconcile_reasons(verdict)
            except Exception:
                pass
            # The replacement was priced from this fresh payload:
            # stamp its odds check with this snapshot, never the
            # gone market's old checked_at (R32 span, 15 Dec).
            checked_at = retrieved_at or now_fn()
            check = verdict.get("odds_check")
            check = dict(check) if isinstance(check, dict) else {}
            check.update({
                "checked": True, "book_odds": verdict.get("odds"),
                "market": verdict.get("market"),
                "outcome": verdict.get("outcome"), "match": True,
                "odds_source": source or "book_fresh",
                "checked_at": checked_at})
            if snapshot_id:
                check["snapshot_id"] = snapshot_id
                verdict["odds_snapshot_id"] = snapshot_id
            verdict["odds_check"] = check
            verdict["odds_retrieved_at"] = checked_at
            verdict["odds_age_hours"] = _age_hours(checked_at,
                                                   now_fn())
            verdict.pop("needs_odds_refresh", None)
            verdict.pop("odds_snapshot_carried", None)
            # The replacement leg was priced from this payload,
            # so its edge labels restamp from the new values.
            _restamp_edge_labels(verdict)
        return assigned
    except Exception:
        return False


def refresh(verdicts, fetch_fn, *, date=None, pace=0.0,
            sleep_fn=time.sleep, now_fn=_now_iso,
            include_candidates=False, max_candidates=0,
            candidate_pace=None, force_all=False, snapshot=None,
            skip_event_ids=None, snapshot_id=None, pending_only=False,
            progress_fn=None, arbiter_final=False):
    """Refresh odds in priority tiers; return counts.

    Tier 1: SELECTION with needs_odds_refresh (post-gate provisional
    picks, F-345) -- these block slips/booking until refreshed and
    re-gated. Tier 2: other SELECTIONs. Tier 3 (opt-in): stale
    candidates, paced at candidate_pace (default max(pace, 1.0)s,
    the T-30 closing pace; SportyBet 19411 rate-limits faster
    candidate sweeps) with adaptive backoff on failure and decay
    back toward base pace on success. A candidate whose market is
    gone is counted, never mark_gone-d: it was never a selection.
    Success clears needs_odds_refresh, recomputes de-vigged implied
    and coherence value/EV at the fresh price. Failure leaves the
    flag set (pending) -- fail closed, never silently ship stale."""
    # One fresh snapshot per refresh run (15 Dec withheld): every
    # repriced verdict carries the same snapshot_id, and a verdict
    # already stamped by this snapshot (batch tier) is not fetched
    # again. validate_board R32 fails a board whose selection
    # prices span more than the snapshot window. Batch-refreshed
    # fixtures are also skipped by event id (snapshot coherence).
    snapshot_id = snapshot_id or _new_snapshot_id(now_fn)
    skip = set(skip_event_ids or ())
    if arbiter_final:
        include_candidates = False
    sels = [v for v in verdicts if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and (not arbiter_final or _is_arbiter_final(v))
            and v.get("eventId") not in skip
            and v.get("odds_snapshot_id") != snapshot_id]
    skipped_fresh = 0
    if pending_only:
        # Recovery mode: legs already stamped inside the snapshot
        # window keep their stamp and spend no rate budget. Only
        # pending or stale legs are fetched.
        kept = []
        for v in sels:
            if _stamp_fresh(v, now_fn) and not v.get(
                    "needs_odds_refresh"):
                skipped_fresh += 1
            else:
                kept.append(v)
        sels = kept
    needs = sorted((v for v in sels if v.get("needs_odds_refresh")),
                   key=_queue_priority)
    # Slice C item 6 (16 Dec 2026): every other selection is also
    # repriced from this snapshot. A fresh-looking checked_at used
    # to carry a selection into the new snapshot without a fetch,
    # so the stamp claimed a price the snapshot never gave.
    # force_all stays in the signature for callers; selections are
    # always all repriced now, batch-tier stamps excepted above.
    rest = sorted((v for v in sels
                   if not v.get("needs_odds_refresh")),
                  key=_queue_priority)
    candidates = []
    if include_candidates:
        candidates = [v for v in verdicts if isinstance(v, dict)
                      and v.get("verdict") != "SELECTION"
                      and _book_as(v)
                      and ((v.get("odds_age_hours") or 0) > 2
                           or v.get("needs_odds_refresh"))]
        candidates.sort(key=_candidate_priority)
        if max_candidates:
            candidates = candidates[:max_candidates]
    if candidate_pace is None:
        candidate_pace = max(pace, 1.0)
    tiers = [(needs, pace), (rest, pace), (candidates, candidate_pace)]
    stats = {"selections": len(sels), "needs_odds_refresh": len(needs),
             "candidates": len(candidates), "ok": 0, "gone": 0,
             "candidate_gone": 0, "rescued": 0, "failed": 0,
             "rate_limited": 0, "http_429": 0, "stopped_429": False,
             "dc_pending": 0,
             "pending_needs": 0, "order": [],
             "snapshot_id": snapshot_id}
    if pending_only:
        stats["skipped_fresh"] = skipped_fresh
    source = "book_fresh_%s" % date if date else "book_fresh"
    queue = [(v, base) for tier, base in tiers for v in tier]
    current_pace = queue[0][1] if queue else pace
    _started = time.monotonic()
    for index, (verdict, base_pace) in enumerate(queue):
        if base_pace > current_pace:
            current_pace = base_pace
        stats["order"].append(verdict.get("eventId"))
        payload = None
        retrieved_at = None
        if verdict.get("eventId"):
            try:
                got = fetch_fn(verdict.get("eventId"))
            except Exception:
                got = None
            if isinstance(got, tuple):  # (payload, retrieved_at_iso)
                payload, retrieved_at = got
            else:
                payload = got
        if isinstance(payload, dict) and payload.get(
                "bizCode") == RATE_LIMIT_BIZ_CODE:
            stats["rate_limited"] += 1
        if retrieved_at and _payload_usable(payload) \
                and _age_hours(str(retrieved_at), now_fn()) \
                > SNAPSHOT_WINDOW_SECONDS / 3600.0:
            # A cached payload retrieved outside the snapshot
            # window would price this leg off an old snapshot
            # (R32 span). Fail closed: pending, never stale.
            payload = None
            stats["stale_cache"] = stats.get("stale_cache", 0) + 1
        if isinstance(payload, dict) and payload.get("http_status") == 429:
            # Hard stop: no more requests to this provider in this
            # run. Every queued selection not yet repriced stays
            # pending and unstamped, so the board withholds instead
            # of shipping a part-old, part-new snapshot.
            stats["http_429"] += 1
            stats["rate_limited"] += 1
            stats["stopped_429"] = True
            stats["failed"] += 1
            for queued, _pace in queue[index:]:
                if queued.get("verdict") == "SELECTION" and not (
                        pending_only and _stamp_fresh(queued, now_fn)):
                    queued["needs_odds_refresh"] = True
                    queued.pop("odds_snapshot_id", None)
                    queued.pop("odds_snapshot_carried", None)
            break
        if _payload_empty_markets(payload):
            # Explicit zero-market payload: the fixture offers no
            # markets on the book. Rescue finds nothing priced in
            # an empty payload, so a selection becomes NO_BET
            # no_markets; a candidate is counted gone. Never
            # pending, never a rate-limit failure.
            if verdict.get("verdict") == "SELECTION":
                stats["gone"] += 1
                stats["empty_markets"] = \
                    stats.get("empty_markets", 0) + 1
                if arbiter_final and _is_arbiter_final(verdict):
                    _mark_arbiter_gone(
                        verdict,
                        checked_at=retrieved_at or now_fn(),
                        snapshot_id=snapshot_id)
                elif _rescue_gone(verdict, payload,
                                  retrieved_at=retrieved_at,
                                  source=source,
                                  snapshot_id=snapshot_id,
                                  now_fn=now_fn):
                    stats["rescued"] += 1
                else:
                    mark_gone(verdict)
            else:
                stats["candidate_gone"] += 1
        elif not _payload_usable(payload):
            stats["failed"] += 1
            if verdict.get("verdict") == "SELECTION":
                # A failed fetch must not leave a stale snapshot
                # stamp looking priced (R32 mixed snapshot, 15 Dec).
                # Recovery mode keeps a stamp still inside the
                # snapshot window: that price is fresh, only the
                # refetch failed.
                verdict["needs_odds_refresh"] = True
                if not (pending_only and _stamp_fresh(verdict, now_fn)):
                    verdict.pop("odds_snapshot_id", None)
                    verdict.pop("odds_snapshot_carried", None)
            if isinstance(payload, dict) and payload.get(
                    "bizCode") == RATE_LIMIT_BIZ_CODE:
                # Queue cooldown: pause at least 1s before the next
                # request, then decay slowly on success. Firing the
                # next leg at base pace is what kept the limit hot.
                current_pace = min(5.0, max(current_pace * 2, 1.0))
            elif base_pace:
                current_pace = min(5.0, max(current_pace * 2,
                                            base_pace, 0.5))
        else:
            if snapshot is not None and verdict.get("eventId"):
                snapshot[verdict["eventId"]] = (
                    payload, retrieved_at or now_fn())
            outcome = _apply_payload_mode(
                verdict, payload, retrieved_at, source, now_fn,
                snapshot_id=snapshot_id,
                arbiter_final=arbiter_final)
            if outcome == "pending":
                # Named uncertainty, not a gone market and not
                # an ineligible final. The leg stays pending,
                # the snapshot entry is withdrawn so no
                # comparator claims this payload priced it, and
                # pending_needs stops regeneration fail-closed.
                stats["failed"] += 1
                stats["dc_pending"] += 1
                if snapshot is not None:
                    snapshot.pop(verdict.get("eventId"), None)
            elif outcome == "gone":
                if verdict.get("verdict") == "SELECTION":
                    stats["gone"] += 1
                    if arbiter_final \
                            and _is_arbiter_final(verdict):
                        _mark_arbiter_gone(
                            verdict,
                            checked_at=retrieved_at or now_fn(),
                            snapshot_id=snapshot_id)
                    elif _rescue_gone(verdict, payload,
                                      retrieved_at=retrieved_at,
                                      source=source,
                                      snapshot_id=snapshot_id,
                                      now_fn=now_fn):
                        stats["rescued"] += 1
                    else:
                        mark_gone(verdict)
                else:
                    stats["candidate_gone"] += 1
            else:
                stats["ok"] += 1
                # Decay toward base pace, never reset in one step:
                # one success does not prove the limit has cooled.
                current_pace = max(base_pace, current_pace * 0.5)
                if verdict in candidates:
                    verdict["odds_check"]["candidate_fresh"] = True
        if progress_fn and (index + 1) % 10 == 0:
            progress_fn(
                "refresh progress %d/%d ok=%d gone=%d failed=%d "
                "rate_limited=%d elapsed=%.0fs"
                % (index + 1, len(queue), stats["ok"], stats["gone"],
                   stats["failed"], stats["rate_limited"],
                   time.monotonic() - _started))
        if current_pace and index < len(queue) - 1:
            sleep_fn(current_pace)
    stats["pending_needs"] = sum(
        1 for v in verdicts if isinstance(v, dict)
        and v.get("verdict") == "SELECTION"
        and v.get("needs_odds_refresh"))
    return stats


def atomic_write_json(path, doc, indent=1):
    """Write JSON atomically: temp file beside target, fsync, replace."""
    path = os.fspath(path)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=directory, prefix=".refresh-odds-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=indent, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _cache_path(cache_dir, event_id):
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(event_id).split(":")[-1])
    return os.path.join(cache_dir, name + ".json")


class TransportError(Exception):
    """One failed read; cause names it for logs and retry policy."""

    def __init__(self, cause, http_status=None):
        super().__init__(cause)
        self.cause = cause
        self.http_status = http_status


def _curl_get_json(url, timeout, headers=None, run_fn=None):
    """GET JSON through curl; return (http_status, payload).

    Curl is the proven transport on this egress path: booking,
    acquire and sweep all read the book through curl because
    urllib truncates/drops large bodies here (book_slips_api
    transport note). Refresh was the last urllib reader and its
    1.74MB listing pages died with IncompleteRead on 18 Dec 2026
    while curl paths kept working. --compressed also shrinks the
    wire body; urllib sent no Accept-Encoding at all, so every
    listing page crossed identity-encoded at full size. A
    truncated transfer is curl exit 18, raised as a named cause
    instead of a silent partial read."""
    args = ["curl", "-s", "--compressed", "-m", str(timeout),
            "-A", USER_AGENT, "-H", "Accept: application/json"]
    for key, value in (headers or {}).items():
        args += ["-H", "%s: %s" % (key, value)]
    args += ["-w", "\n%{http_code}", url]
    run = run_fn or subprocess.run
    try:
        out = run(args, capture_output=True, timeout=timeout + 10)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TransportError("curl_spawn: %s" % exc)
    body, _, status_text = (out.stdout or b"").rpartition(b"\n")
    try:
        status = int(status_text)
    except ValueError:
        status = None
    if out.returncode != 0:
        raise TransportError("curl_rc_%d" % out.returncode, status)
    if status is not None and status >= 400:
        raise TransportError("http_%d" % status, status)
    try:
        payload = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise TransportError("bad_json: %s" % exc, status)
    return status, payload


def _fetch_once(event_id, urlopen_fn=None, run_fn=None):
    url = EVENT_URL.format(urllib.parse.quote(str(event_id), safe=""))
    if urlopen_fn is None:
        try:
            _status, payload = _curl_get_json(
                url, FETCH_TIMEOUT, run_fn=run_fn)
        except TransportError as exc:
            if exc.http_status == 429:
                return {"http_status": 429,
                        "bizCode": RATE_LIMIT_BIZ_CODE}
            return None
        return payload if isinstance(payload, dict) else None
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })
    try:
        with urlopen_fn(request, timeout=FETCH_TIMEOUT) as response:
            body = response.read()
        if isinstance(body, bytes):
            body = body.decode("utf-8", "replace")
        payload = json.loads(body)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return {"http_status": 429, "bizCode": RATE_LIMIT_BIZ_CODE}
        return None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return payload if isinstance(payload, dict) else None


def fetch_event(event_id, cache_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                *, dry_run=False, urlopen_fn=None, run_fn=None,
                sleep_fn=time.sleep, max_attempts=MAX_ATTEMPTS,
                backoff_base=RETRY_BACKOFF_BASE,
                backoff_cap=RETRY_BACKOFF_CAP, now_fn=time.time):
    """Event payload from fresh cache or the book, or None.

    A cache copy younger than cache_max_age seconds is used as-is.
    Otherwise the event endpoint is fetched; bizCode 19411 retries
    up to max_attempts with backoff_base * (attempt + 1) seconds,
    capped at backoff_cap, and no sleep after the final attempt.
    A usable fresh payload is cached atomically unless dry_run."""
    cache_path = _cache_path(cache_dir, event_id)
    try:
        if now_fn() - os.path.getmtime(cache_path) < cache_max_age:
            with open(cache_path, encoding="utf-8") as f:
                cached = json.load(f)
            if _payload_usable(cached):
                mtime = os.path.getmtime(cache_path)
                return cached, datetime.fromtimestamp(
                    mtime, timezone.utc).isoformat(
                        timespec="seconds").replace("+00:00", "Z")
    except (OSError, ValueError):
        pass
    payload = None
    for attempt in range(max_attempts):
        payload = _fetch_once(event_id, urlopen_fn, run_fn=run_fn)
        if payload and payload.get("http_status") == 429:
            return payload, _now_iso()
        if payload and payload.get("bizCode") == RATE_LIMIT_BIZ_CODE:
            if attempt < max_attempts - 1:
                sleep_fn(min(backoff_base * (attempt + 1), backoff_cap))
            continue
        break
    if _payload_usable(payload) and not dry_run:
        try:
            atomic_write_json(cache_path, payload, indent=None)
        except OSError:
            pass
    return payload, _now_iso()


def _listing_events(payload):
    data = payload.get("data") or {}
    events = []
    for tourney in data.get("tournaments") or []:
        events.extend((tourney or {}).get("events") or [])
    events.extend(data.get("events") or [])
    return [e for e in events if isinstance(e, dict)], data.get("totalNum")


LISTING_BACKOFF_BASE = 10.0
LISTING_BACKOFF_CAP = 40.0


def fetch_listing_batch(market_ids, *, urlopen_fn=None, run_fn=None,
                        sleep_fn=time.sleep, pace=LISTING_PACE,
                        chunk=LISTING_MARKET_CHUNK,
                        page_size=LISTING_PAGE_SIZE, now_fn=_now_iso,
                        log_fn=None, pace_first=False,
                        return_outcomes=False):
    """{eventId: (payload, retrieved_at)} from chunked listing pages.

    One page carries 100 events with every requested market in the
    chunk; chunks merge by eventId. Rate limit 19411 retries the
    page at a 10 second base, doubling capped at 40 (10, 20, 40),
    matching the file's per-event backoff evidence. With
    return_outcomes=True returns (by_event, requests, outcomes)
    where each chunk outcome names its market ids, exhausted flag
    and bizCode so callers never treat an exhausted chunk as gone.
    """
    by_event = {}
    requests = 0
    outcomes = []
    ids = [str(m) for m in dict.fromkeys(market_ids) if m is not None]
    if pace_first and pace and ids:
        sleep_fn(pace)
    for start in range(0, len(ids), chunk):
        part = ids[start:start + chunk]
        chunk_outcome = {"market_ids": list(part), "exhausted": False,
                         "biz_code": None}
        outcomes.append(chunk_outcome)
        page, seen = 1, 0
        while page <= 40:
            url = LISTING_URL.format(
                urllib.parse.quote(",".join(part), safe=""),
                page_size, page)
            request = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT, "Accept": "application/json",
                "Origin": "https://www.sportybet.com",
                "Referer": "https://www.sportybet.com/ng/"})
            payload = None
            for attempt in range(4):
                requests += 1
                cause = None
                try:
                    if urlopen_fn is None:
                        _status, payload = _curl_get_json(
                            url, 60, run_fn=run_fn, headers={
                                "Origin": "https://www.sportybet.com",
                                "Referer":
                                    "https://www.sportybet.com/ng/"})
                    else:
                        with urlopen_fn(request, timeout=60) as response:
                            payload = json.loads(response.read())
                except TransportError as exc:
                    payload, cause = None, exc.cause
                    retryable = exc.http_status in (408, 425, 429) \
                        or (exc.http_status or 0) >= 500 \
                        or exc.cause.startswith("curl_rc_")
                except urllib.error.HTTPError as exc:
                    payload, cause = None, "http_%d" % exc.code
                    retryable = exc.code in (408, 425, 429) \
                        or exc.code >= 500
                except (OSError, ValueError,
                        http.client.HTTPException) as exc:
                    payload = None
                    cause = "%s: %s" % (type(exc).__name__, exc)
                    retryable = not isinstance(exc, ValueError)
                else:
                    retryable = isinstance(payload, dict) and \
                        payload.get("bizCode") == RATE_LIMIT_BIZ_CODE
                    if retryable:
                        cause = "bizCode_%d" % RATE_LIMIT_BIZ_CODE
                if retryable and attempt < 3:
                    if log_fn:
                        log_fn("listing chunk %s page %d attempt %d "
                               "failed %s, retrying"
                               % (",".join(part), page, attempt + 1,
                                  cause))
                    sleep_fn(min(
                        LISTING_BACKOFF_BASE * (2 ** attempt),
                        LISTING_BACKOFF_CAP))
                    continue
                if cause and log_fn:
                    log_fn("listing chunk %s page %d failed %s"
                           % (",".join(part), page, cause))
                break
            if not isinstance(payload, dict) or payload.get(
                    "bizCode") not in OK_BIZ_CODES:
                chunk_outcome["exhausted"] = True
                chunk_outcome["biz_code"] = (
                    payload.get("bizCode")
                    if isinstance(payload, dict) else None)
                if log_fn and isinstance(payload, dict):
                    log_fn("listing chunk %s page %d bizCode=%s "
                           "events=0 total=None"
                           % (",".join(part), page,
                              payload.get("bizCode")))
                break
            retrieved_at = now_fn()
            events, total = _listing_events(payload)
            if log_fn:
                log_fn("listing chunk %s page %d bizCode=%s "
                       "events=%d total=%s"
                       % (",".join(part), page, payload.get("bizCode"),
                          len(events), total))
            if not events:
                break
            for event in events:
                eid = event.get("eventId")
                if not eid:
                    continue
                seen += 1
                prior = by_event.get(eid)
                markets = list((prior[0]["data"]["markets"]
                                if prior else []))
                markets.extend(event.get("markets") or [])
                by_event[eid] = ({"bizCode": 10000, "data": {
                    "markets": markets}}, retrieved_at)
            if total and seen >= total:
                break
            page += 1
            if pace:
                sleep_fn(pace)
        if pace and start + chunk < len(ids):
            sleep_fn(pace)
    if return_outcomes:
        return by_event, requests, outcomes
    return by_event, requests


def batch_refresh(verdicts, *, date=None, include_candidates=False,
                  batch_fn=fetch_listing_batch, now_fn=_now_iso,
                  snapshot=None, snapshot_id=None, pending_only=False,
                  log_fn=None, arbiter_final=False):
    """Refresh the whole queue from listing pages; return stats.

    Unresolved verdicts keep needs_odds_refresh for the per-event
    fallback tier -- batch failure never ships stale odds."""
    if arbiter_final:
        include_candidates = False
    queue = [v for v in verdicts if isinstance(v, dict)
             and _book_as(v)
             and (not arbiter_final or _is_arbiter_final(v))
             and (v.get("verdict") == "SELECTION"
                  or include_candidates)]
    if pending_only:
        queue = [v for v in queue if v.get("needs_odds_refresh")
                 or not _stamp_fresh(v, now_fn)]
    market_ids = (list(SNAPSHOT_ALWAYS_MARKET_IDS)
                  + [_book_as(v).get("market_id") for v in queue])
    chunk_outcomes = []
    try:
        result = batch_fn(market_ids, log_fn=log_fn,
                          return_outcomes=True)
    except TypeError:
        try:
            result = batch_fn(market_ids, log_fn=log_fn)
        except TypeError:
            result = batch_fn(market_ids)
    if len(result) == 3:
        by_event, requests, chunk_outcomes = result
    else:
        by_event, requests = result
    exhausted_markets = set()
    for outcome in chunk_outcomes or []:
        if isinstance(outcome, dict) and outcome.get("exhausted"):
            exhausted_markets.update(
                str(m) for m in outcome.get("market_ids") or [])
    source = "book_fresh_%s" % date if date else "book_fresh"
    snapshot_id = snapshot_id or _new_snapshot_id(now_fn)
    stats = {"batch_queue": len(queue), "batch_requests": requests,
             "batch_ok": 0, "batch_gone": 0, "batch_unresolved": 0,
             "batch_ok_ids": [], "snapshot_id": snapshot_id,
             "rate_limited": len([
                 o for o in chunk_outcomes or []
                 if isinstance(o, dict) and o.get("exhausted")]),
             "exhausted_chunk_outcomes": [
                 o for o in chunk_outcomes or []
                 if isinstance(o, dict) and o.get("exhausted")]}
    for verdict in sorted(queue, key=_queue_priority):
        market_id = str((_book_as(verdict) or {}).get("market_id") or "")
        if market_id and market_id in exhausted_markets:
            # Exhausted listing chunk: rate limited, not gone. The
            # selection stays pending for the per-event exact read
            # in every mode; never rescue, never mark_gone.
            verdict["needs_odds_refresh"] = True
            verdict["needs_odds_refresh_reason"] = "rate_limited"
            if snapshot is not None:
                snapshot.pop(verdict.get("eventId"), None)
            stats["batch_unresolved"] += 1
            continue
        got = by_event.get(verdict.get("eventId"))
        if not got or not _payload_usable(got[0]):
            stats["batch_unresolved"] += 1
            continue
        if snapshot is not None and verdict.get("eventId"):
            snapshot[verdict["eventId"]] = got
        outcome = _apply_payload_mode(
            verdict, got[0], got[1], source, now_fn,
            snapshot_id=snapshot_id,
            arbiter_final=arbiter_final)
        if outcome == "ok":
            stats["batch_ok"] += 1
            stats["batch_ok_ids"].append(verdict.get("eventId"))
        elif arbiter_final and _is_arbiter_final(verdict):
            # A listing page is a filtered view. Absence of the
            # exact market there is uncertainty, not proof the
            # signed market is gone. Leave the final pending for
            # the per-event exact read in refresh. No rescue and
            # no mark-gone decision is taken from the listing.
            # A Double Chance listing without the complete
            # triple is the same uncertainty under its named
            # pending reason.
            verdict["needs_odds_refresh"] = True
            if outcome == "pending" and snapshot is not None:
                snapshot.pop(verdict.get("eventId"), None)
            stats["batch_unresolved"] += 1
        elif verdict.get("verdict") == "SELECTION":
            stats["batch_gone"] += 1
            if _rescue_gone(verdict, got[0], retrieved_at=got[1],
                            source=source, snapshot_id=snapshot_id,
                            now_fn=now_fn):
                stats["batch_rescued"] = stats.get("batch_rescued", 0) + 1
            else:
                mark_gone(verdict)
        else:
            stats["batch_unresolved"] += 1
    return stats


def make_fetch_fn(run_dir, cache_max_age=DEFAULT_CACHE_MAX_AGE,
                  dry_run=False, max_attempts=MAX_ATTEMPTS):
    cache_dir = os.path.join(os.fspath(run_dir), "raw", "odds")

    def fetch_fn(event_id):
        return fetch_event(event_id, cache_dir, cache_max_age,
                           dry_run=dry_run, max_attempts=max_attempts)

    return fetch_fn


def _resolve(run_dir, path):
    path = os.fspath(path)
    return path if os.path.isabs(path) else os.path.join(run_dir, path)


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _verdicts_of(doc, path):
    verdicts = doc.get("verdicts") if isinstance(doc, dict) else doc
    if not isinstance(verdicts, list):
        raise ValueError("no verdicts list in %s" % path)
    return verdicts


def build_parser():
    parser = argparse.ArgumentParser(
        description="Refresh shipped selection odds from the book.")
    parser.add_argument("--run-dir", required=True,
                        help="run folder holding verdicts and raw/odds cache")
    parser.add_argument("--date", default=None,
                        help="run date label for the fresh odds source "
                             "(book_fresh_<date>)")
    parser.add_argument("--verdicts", default="verdicts.json",
                        help="verdicts file (relative paths resolve "
                             "inside --run-dir)")
    parser.add_argument("--swapped", default=None,
                        help="swapped verdicts file to restore into the "
                             "verdicts envelope before refreshing "
                             "(relative paths resolve inside --run-dir)")
    parser.add_argument("--cache-max-age", type=float,
                        default=DEFAULT_CACHE_MAX_AGE,
                        help="seconds a cached event payload stays fresh")
    parser.add_argument("--candidates", action="store_true")
    parser.add_argument("--batch", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="chunked pcUpcomingEvents listing sweep "
                             "before per-event fallback (F-346)")
    parser.add_argument("--candidate-pace", type=float, default=None,
                        help="seconds between candidate fetches "
                             "(default max(pace, 1.0))")
    parser.add_argument("--max-attempts", type=int, default=MAX_ATTEMPTS,
                        help="19411 retry attempts per event")
    parser.add_argument("--regate", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="re-apply board gate (no deferral) after "
                             "refresh so repriced picks are re-labelled "
                             "or fall through (15 Dec final board: "
                             "Zaragoza repriced into negative value "
                             "edge, unlabelled, validator FAIL). "
                             "--no-regate only for diagnostics.")
    parser.add_argument("--max-candidates", type=int, default=0)
    parser.add_argument("--pace", type=float, default=DEFAULT_PACE,
                        help="seconds to wait between selections")
    parser.add_argument("--pending-only", action="store_true",
                        help="recovery mode: fetch only pending or "
                             "stale selections, preserve stamps "
                             "inside the snapshot window")
    parser.add_argument("--force-all", action="store_true",
                        help="refresh every live SELECTION regardless "
                             "of odds age (revised/midday board)")
    parser.add_argument("--snapshot-out", default=None,
                        help="fresh snapshot path (relative paths "
                             "resolve inside --run-dir; default "
                             "events_fresh_<date>.json when --date "
                             "is given)")
    parser.add_argument("--events-in", default="events.json",
                        help="base events file the snapshot merges "
                             "over (relative paths resolve inside "
                             "--run-dir)")
    parser.add_argument("--no-snapshot", action="store_true",
                        help="do not write the fresh snapshot")
    parser.add_argument("--no-dead-conversion", action="store_true",
                        help="keep kicked-off/buffer selections "
                             "(default: convert to NO_BET first)")
    parser.add_argument("--buffer-minutes", type=float,
                        default=KICKOFF_BUFFER_MINUTES,
                        help="kickoff booking buffer for dead-leg "
                             "conversion (default 10)")
    parser.add_argument("--now", default=None,
                        help="ISO timestamp for dead-leg conversion "
                             "(default: now; tests/repro only)")
    parser.add_argument("--invalidate-priced-board", action="store_true",
                        help="rename priced artefacts (slips/checklist/"
                             "report) aside before refreshing; without "
                             "it a refresh into a priced board is "
                             "refused (exit 4) so slips never price "
                             "off a stale snapshot")
    parser.add_argument("--arbiter-final", action="store_true",
                        help="refresh signed Arbiter finals exactly: "
                             "no rescue, no regate, no candidate "
                             "refresh and no downstream swap, "
                             "watchlist or erase for odds drift; a "
                             "gone exact market becomes the named "
                             "market_gone exception for that leg only")
    parser.add_argument("--dry-run", action="store_true",
                        help="fetch and report counts, write nothing")
    return parser


def _repair_dc_selections(verdicts):
    """Final R33 sweep: every shipped pick carries one coherent
    set of printed values, and every DC pick is priced from its
    actual triple margin-removed, or its edge claim is suppressed.

    Covers legs assigned by rescue/regate after their snapshot
    fetch. 22 Dec 2026 this sweep repaired Double Chance rows
    only, so non-DC rows reached validation with printed values
    describing the raw chance instead of the calibrated chance.
    A stored triple is used only when its entry for the shipped
    outcome still equals the shipped odds; a stale triple
    suppresses the claim instead of pricing from old odds.
    Returns (priced, suppressed) counts."""
    priced = suppressed = 0
    try:
        import goat_pricing
    except Exception:
        goat_pricing = None
    keys = {"home or draw": "1X", "1x": "1X", "1 or x": "1X",
            "home or away": "12", "12": "12", "1 or 2": "12",
            "draw or away": "X2", "x2": "X2", "x or 2": "X2"}
    for v in verdicts:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        fam = str(v.get("market_family") or "").strip().lower()
        is_dc = fam == "double_chance" or (
            not fam and "double chance"
            in str(v.get("market") or "").lower())
        triple = v.get("dc_odds") if is_dc else None
        key = keys.get(str(v.get("outcome") or "").strip().lower())
        odds = v.get("odds")
        usable = (isinstance(triple, dict) and key
                  and isinstance(odds, (int, float))
                  and isinstance(triple.get(key), (int, float))
                  and abs(float(triple[key]) - float(odds)) < 0.005
                  and all(isinstance(triple.get(k), (int, float))
                          and triple[k] > 1
                          for k in ("1X", "12", "X2")))
        if goat_pricing is not None:
            v.update(goat_pricing.repair_verdict_pricing(
                v, dc_odds=triple if usable else None))
        else:
            v["edge_suppressed"] = True
            v["edge_suppressed_reason"] = "dc_refresh_unpriced"
            for f in ("raw_edge", "value_edge", "edge_live_pts",
                      "claimed_raw_edge_pts", "ev_value",
                      "ev_printed_pts"):
                v[f] = None
            v["slip_eligible"] = False
        # Labels must describe the repriced pick, not the price
        # before the sweep. 22 Dec 2026 a negative expected value
        # shipped unlabelled because the label predated pricing.
        # All four edge labels restamp, not expected value alone:
        # value edge, raw edge and quarantine cross their lines
        # in the same repricing (25 Dec 2026).
        _restamp_edge_labels(v)
        if v.get("edge_suppressed"):
            suppressed += 1
        else:
            priced += 1
            # Pricing a previously suppressed leg restores the
            # eligibility suppression took away (R30 C-plus).
            if str(v.get("slip_ineligible_reason") or "").startswith(
                    "edge suppressed"):
                v["slip_eligible"] = True
                v["slip_ineligible_reason"] = None
    return priced, suppressed


def _mark_refresh_transition_failed(run_dir, step):
    """Name the failed step on an open refresh transition marker.

    Returns the marker path when a marker existed, else None. Never
    raises into the failing refresh path.
    """
    path = os.path.join(run_dir, "refresh_transition.json")
    try:
        with open(path, encoding="utf-8") as handle:
            marker = json.load(handle)
        marker["status"] = "failed"
        marker["failed_step"] = step
        marker["codes_zero"] = True
        marker["failed_at"] = _now_iso()
        atomic_write_json(path, marker, indent=1)
        return path
    except Exception:  # noqa: BLE001 - no marker to update
        return None


def main(argv=None, fetch_fn=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cache_max_age < 0 or args.pace < 0 or (
            args.candidate_pace is not None and args.candidate_pace < 0):
        parser.error("--cache-max-age and --pace must be >= 0")
    run_dir = os.fspath(args.run_dir)
    verdicts_path = _resolve(run_dir, args.verdicts)
    try:
        doc = _load_json(verdicts_path)
        verdicts = _verdicts_of(doc, verdicts_path)
        if args.swapped:
            swapped_path = _resolve(run_dir, args.swapped)
            verdicts = _verdicts_of(_load_json(swapped_path), swapped_path)
            if isinstance(doc, dict):
                doc["verdicts"] = verdicts
            else:
                doc = verdicts
    except (OSError, ValueError) as exc:
        print("refresh_selection_odds: %s" % exc, file=sys.stderr)
        return 2
    if args.arbiter_final:
        # Signed-final mode is a contract, not a hint. The
        # envelope must prove Arbiter promotion and every
        # selection must carry a signed final. Anything else
        # fails closed before priced artefacts are touched, so
        # ordinary rescue and regate behaviour can never leak
        # onto a board that only claims to be promoted.
        args.regate = False
        args.candidates = False
        if not isinstance(doc, dict) \
                or doc.get("arbiter_promoted") is not True:
            print("refresh_selection_odds: refusing Arbiter "
                  "final refresh because the verdicts envelope "
                  "does not carry arbiter_promoted true",
                  file=sys.stderr)
            return 4
        non_final = [
            str(v.get("eventId") or "unknown")
            for v in verdicts if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"
            and not _is_arbiter_final(v)]
        if non_final:
            print("refresh_selection_odds: refusing Arbiter "
                  "final refresh because %d selection(s) carry "
                  "no signed Arbiter final (%s)"
                  % (len(non_final), ", ".join(non_final[:5])),
                  file=sys.stderr)
            return 4
    if not args.dry_run:
        booked = [n for n in os.listdir(run_dir)
                  if n == "codes.json"
                  or (n.startswith("booking_") and n.endswith(".json"))]
        # Early booked artefacts are protected in the booked
        # refusal outside Arbiter final mode, where no
        # standing-row contract preserves them. Arbiter final
        # refresh reprices main finals only and leaves every
        # early artefact byte-identical, so their presence is
        # the normal morning state there, never a refusal and
        # never an invalidation target.
        early_booked = [n for n in EARLY_BOOKED_ARTEFACTS
                        if os.path.exists(
                            os.path.join(run_dir, n))]
        if early_booked and not args.arbiter_final:
            booked = booked + early_booked
        priced = [n for n in PRICED_ARTEFACTS
                  if os.path.exists(os.path.join(run_dir, n))]
        if booked:
            print("refresh_selection_odds: refusing to refresh a "
                  "booked board (%s); reprice before booking, in "
                  "one snapshot, then validate" % ", ".join(booked),
                  file=sys.stderr)
            return 4
        if priced and not args.invalidate_priced_board:
            print("refresh_selection_odds: refusing to refresh into "
                  "a priced board (%s); rebuild slips after the "
                  "snapshot or pass --invalidate-priced-board"
                  % ", ".join(priced), file=sys.stderr)
            return 4
        if priced:
            stamp = _now_iso().replace("-", "").replace(":", "")
            backups = {}
            for name in priced:
                backup = "%s.pre-refresh-%s.bak" % (name, stamp)
                backups[name] = backup
            # Transition marker written before the rename so every
            # reader sees transition in progress by name, names the
            # backup stamp and rollback target, and booking refuses
            # until checklist and report are rebuilt same generation.
            atomic_write_json(os.path.join(
                run_dir, "refresh_transition.json"), {
                "status": "in_transition",
                "stamp": stamp,
                "backups": backups,
                "failed_step": None,
                "codes_zero": True,
                "written_at": _now_iso(),
                "rollback": (
                    "restore each backup file to its live name only "
                    "after proving the generation, then rerun the "
                    "lawful chain order")}, indent=1)
            for name in priced:
                os.replace(os.path.join(run_dir, name),
                           os.path.join(run_dir, backups[name]))
    dead_converted = []
    if not args.no_dead_conversion:
        now = _parse_kickoff(args.now) if args.now else None
        # The regeneration driver states its regeneration
        # time in the environment. That stated time is the
        # exclusion cutoff only; the wall clock still decides
        # kicked off against buffer. A pinned --now clock is
        # both clocks, for a reproducible replay. A malformed
        # stated time fails closed by name.
        cutoff = now
        if cutoff is None:
            stated = os.environ.get("GOAT_REGEN_TIME_WAT")
            if stated:
                cutoff = _parse_kickoff(stated)
                if cutoff is None:
                    _mark_refresh_transition_failed(
                        run_dir, "dead_conversion_invalid_regen_time")
                    print("refresh_selection_odds: "
                          "GOAT_REGEN_TIME_WAT is not a valid "
                          "stated regeneration time: %r"
                          % stated, file=sys.stderr)
                    return 2
        dead_converted = convert_dead_to_no_bet(
            verdicts, now=now, buffer_minutes=args.buffer_minutes,
            cutoff_now=cutoff)
        if dead_converted:
            print("dead-leg conversion: %d kicked-off/buffer "
                  "selection(s) -> NO_BET (%s)"
                  % (len(dead_converted),
                     ", ".join(str(e) for e in dead_converted[:5])),
                  flush=True)
    snapshot_payloads = {}
    # --now pins the whole run clock, not just dead-leg
    # conversion: without it the R32 stale-cache guard judges a
    # repro payload against the real clock and rejects it.
    now_fn = (lambda: args.now) if args.now else _now_iso
    snapshot_id = _new_snapshot_id(now_fn)
    batch_stats = {}
    if args.batch and fetch_fn is None and not args.dry_run:
        batch_stats = batch_refresh(
            verdicts, date=args.date,
            include_candidates=args.candidates,
            snapshot=snapshot_payloads, snapshot_id=snapshot_id,
            now_fn=now_fn, pending_only=args.pending_only,
            log_fn=lambda line: print(line, flush=True),
            arbiter_final=args.arbiter_final)
    if fetch_fn is None:
        # Cache reuse must stay inside the R32 snapshot window.
        fetch_fn = make_fetch_fn(
            run_dir,
            min(args.cache_max_age, SNAPSHOT_WINDOW_SECONDS - 300),
                                 dry_run=args.dry_run,
                                 max_attempts=args.max_attempts)
    stats = refresh(verdicts, fetch_fn, date=args.date, pace=args.pace,
                    include_candidates=args.candidates,
                    max_candidates=args.max_candidates,
                    candidate_pace=args.candidate_pace,
                    force_all=args.force_all,
                    snapshot=snapshot_payloads,
                    skip_event_ids=batch_stats.get("batch_ok_ids"),
                    snapshot_id=snapshot_id, now_fn=now_fn,
                    pending_only=args.pending_only,
                    progress_fn=lambda line: print(line, flush=True),
                    arbiter_final=args.arbiter_final)
    if args.regate and not args.dry_run:
        from board_gate import apply_board_gate
        # The regate can assign a market priced from a recorded
        # best_line (upstream no-bet resurrection, gone-market
        # replacement); that leg carries needs_odds_refresh and
        # must be priced in this same snapshot, then re-gated,
        # or the board withholds on R32 pending (16 Dec 2026:
        # Dinamo U19 resurrected at Data 55). Loop while pending
        # legs remain and each pass makes progress; a leg whose
        # fetch keeps failing stays pending and exits 3.
        def _pending_ids():
            return {v.get("eventId") for v in verdicts
                    if isinstance(v, dict)
                    and v.get("verdict") == "SELECTION"
                    and v.get("needs_odds_refresh")}
        _known_pending = _pending_ids()
        for _pass in range(3):
            report = apply_board_gate(verdicts, {}, {},
                                      defer_odds_refresh=False)
            stats["regated_selections"] = report["counts"].get(
                "selections_after", 0)
            _pending = _pending_ids()
            stats["pending_needs"] = len(_pending)
            # Only legs the regate itself made pending get another
            # fetch pass; a leg already pending from a failed
            # fetch is not hammered again in this run.
            if not (_pending - _known_pending) or _pass == 2:
                break
            _before = stats["pending_needs"]
            _extra = refresh(verdicts, fetch_fn, date=args.date,
                             pace=args.pace,
                             include_candidates=False,
                             force_all=False,
                             snapshot=snapshot_payloads,
                             snapshot_id=snapshot_id, now_fn=now_fn,
                             pending_only=args.pending_only,
                             progress_fn=lambda line: print(
                                 line, flush=True),
                             arbiter_final=args.arbiter_final)
            for _k in ("ok", "gone", "rescued", "failed",
                       "rate_limited", "candidate_gone"):
                stats[_k] = stats.get(_k, 0) + _extra.get(_k, 0)
            stats["pending_needs"] = _extra["pending_needs"]
            _known_pending = _pending_ids()
            if stats["pending_needs"] >= _before and \
                    not (_extra["ok"] or _extra["gone"]):
                break
    if not args.dry_run:
        if args.arbiter_final:
            # The exact payload already priced each signed
            # final, including the Double Chance triple in
            # _apply_payload. A second sweep judged from a
            # stored triple could suppress a final whose exact
            # market is still offered, which is downstream
            # meddling for odds drift. Count the priced state
            # the exact refresh left, and change nothing.
            _finals = [v for v in verdicts
                       if isinstance(v, dict)
                       and v.get("verdict") == "SELECTION"
                       and _is_arbiter_final(v)]
            _dc_suppressed = sum(
                1 for v in _finals if v.get("edge_suppressed"))
            _dc_priced = len(_finals) - _dc_suppressed
            print("arbiter final pricing: priced=%d "
                  "edge_suppressed=%d dc_pending=%d; no rescue, "
                  "no regate, no second sweep"
                  % (_dc_priced, _dc_suppressed,
                     stats.get("dc_pending", 0)), flush=True)
        else:
            _dc_priced, _dc_suppressed = \
                _repair_dc_selections(verdicts)
            print("dc repair sweep: priced=%d "
                  "edge_suppressed=%d"
                  % (_dc_priced, _dc_suppressed), flush=True)
        stats["dc_priced"] = _dc_priced
        stats["dc_edge_suppressed"] = _dc_suppressed
    stats.update(batch_stats)
    stats["dead_converted"] = len(dead_converted)
    stats["snapshot_fixtures"] = len(snapshot_payloads)
    print("selections %d batch %s" % (stats["selections"], batch_stats),
          flush=True)
    if not args.dry_run:
        # Snapshot first, then verdicts: a crash between the two
        # leaves fresh prices in the snapshot with older verdicts
        # (coherence check fails closed), never fresh verdict
        # prices checked against a stale comparator.
        snapshot_path = None
        if not args.no_snapshot:
            if args.snapshot_out:
                snapshot_path = _resolve(run_dir, args.snapshot_out)
            elif args.date:
                snapshot_path = os.path.join(
                    run_dir, "events_fresh_%s.json" % args.date)
        if snapshot_path:
            base_events = []
            try:
                base_doc = _load_json(_resolve(run_dir, args.events_in))
                base_events = (base_doc.get("events")
                               if isinstance(base_doc, dict)
                               else base_doc) or []
            except (OSError, ValueError):
                base_events = []
            snapshot_doc = build_fresh_snapshot(
                base_events, snapshot_payloads, verdicts,
                snapshot_id=snapshot_id)
            atomic_write_json(snapshot_path, snapshot_doc, indent=None)
            print("fresh snapshot: %s (%d fixtures, %d refreshed)"
                  % (snapshot_path, len(snapshot_doc),
                     len(snapshot_payloads)), flush=True)
        atomic_write_json(verdicts_path, doc, indent=1)
    print("DONE refresh ok=%(ok)d gone=%(gone)d failed=%(failed)d "
          "needs=%(needs_odds_refresh)d pending=%(pending_needs)d "
          "rate_limited=%(rate_limited)d dead=%(dead_converted)d "
          "snapshot=%(snapshot_fixtures)d"
          "%(dry)s" % dict(stats, dry=" (dry-run)" if args.dry_run else ""),
          flush=True)
    if stats.get("pending_needs"):
        _mark_refresh_transition_failed(run_dir, "pending_needs")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
