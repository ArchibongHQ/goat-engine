#!/usr/bin/env python3
"""T-30m odds-only snapshot driver for the G.O.A.T. daily pipeline.

Closes the known gap recorded in the goat-closing-sweep cron and in the
8-imports build (entry 5): the odds-only T-30m re-snapshot tool
(closing_odds_snapshot.py) has no driver, so the per-fixture snapshot
files and the closing_prices.json writer exist only on paper.

WHAT THIS DOES, once per 5-min tick (same cadence as the sweep):
  - Selects fixtures whose kickoff is 25-35 min away (the T-25..35
    window; ORACLE worker-sweep shape, "T-30m" is the label).
  - Fetches each due event ONCE via the SportyBet factsCenter/event
    endpoint with curl, up to 5 attempts and growing backoff
    (1s, 2s, 4s, 8s) -- the pipeline transport rule. The stdlib URL
    opener is never used anywhere in this module.
  - Verifies every fetched payload before stamping it: the payload's
    eventId must match the requested event (when present), matchStatus
    must be 'Not start' (when present), and the payload's
    estimateStartTime (epoch ms, when parseable) is used as a second
    kickoff anchor -- the effective kickoff is the EARLIER of the
    fixture kickoff and the payload kickoff, so a brought-forward
    fixture can never have an in-play price stamped as a close.
  - Stamps each snapshot with the OBSERVATION time (fetch-completion
    time, via an injectable clock), never the tick-start time, and
    re-checks kickoff after the fetch: a fetch that straddles kickoff
    yields no snapshot.
  - Writes a timestamped snapshot file per tick into
    <run-dir>/closing_snapshots/snapshot_<UTC ts, microseconds>.json.
    Each snapshot carries the ORACLE 12-field subset (1x2, ou15, ou25,
    ou35, btts, dc, dnb, ah, ahLadder, tt_home_05, tt_away_05, gb)
    AND the full normalized book, so any pick can be resolved from it
    later. The specifier rides through normalisation (the live payload
    carries it: 'total=2.5', 'total=0.5', None for 1X2/DNB) and every
    market row gets its own price-book key, so the five Over/Under
    rows (id 18, lines 0.5-4.5) no longer collapse to one.
  - When verdicts are supplied (--verdicts / --extra-verdicts), also
    merges pick-scoped entries into <run-dir>/closing_prices.json with
    the audited closing_quote_for corroboration (partner leg present +
    positive overround). Picks are resolved against their OWN market
    only, with precedence agreement > name > id: the name is the
    analyst-selected identifier and ids have proven unstable (the
    snapshot parser's DNB id "20" vs the live book's "11"), so the
    name wins when id and name disagree; the id decides only when
    the name matches nothing in the book; neither identifier means
    no price at all (fail closed, never a guess from insertion
    order). Entries carry market name + market family + market_id,
    and the merge key is (market, specifier, outcome) -- market_id is
    deliberately NOT in the key for named entries, because the same
    pick can arrive with the id present or absent; name-less entries
    (the E3 driver's, which carry only market_id) fall back to
    "id:<market_id>" so they cannot collapse each other. Per key the
    LATEST entry strictly before kickoff wins and exactly ONE entry
    survives per key; pre-existing undated or at/after-kickoff
    entries are purged (they can never be placed on the timeline and
    must not block a legitimate entry forever). An entry at/after
    kickoff or an undated entry is never written. The purge runs
    every tick and is persisted whenever it removes anything, not
    only when new entries merge.
  - resolve_closing() reads the snapshot files (and closing_prices.json)
    and returns the closing quote for a pick as the latest snapshot
    strictly before kickoff; missing is None, never 0. It type-guards
    every document it reads (a corrupt file degrades to "no close",
    never a crash), rejects non-numeric / non-finite / <= 1.0 odds,
    drops future-dated snapshots (seen after `now`), and takes an
    optional external kickoff anchor (eventId -> kickoff) -- the
    effective kickoff is the earlier of the anchor and the entry's
    own kickoff_utc.

WHY A SECOND CAPTURE BESIDES THE 20-MIN SWEEP: redundancy. The sweep
misses a fixture when its verdicts are not yet written at T-20, when a
tick's fetch fails, or when the cron itself is down; the T-30 snapshot
is a second, earlier capture in a different window, so a close exists
even then. Either capture is a valid SportyBet own close (both strictly
pre-kickoff); scoring.py prefers closing_prices.json, then the jsonl.
A future unification could take the latest pre-kickoff price across
both artifacts -- not needed for correctness of either.

CONCURRENCY: one tick holds an exclusive non-blocking flock on
<run-dir>/.t30m.lock for its whole duration; a second tick that finds
the lock held exits 0 quietly. closing_prices.json is written
atomically (tmp + os.replace) under that lock. Any OTHER writer of
closing_prices.json in the run folder (notably the E3 staged driver)
must hold the same lockfile with the same protocol, or the two can
still race read-modify-write -- see integration_note.md.
Each tick also has a deadline (default 240s, monotonic clock): once
it passes, no new fixture is started, so a correlated API outage
cannot pile ticks up past the 5-min cadence.

RELATION TO THE E3 STAGED DRIVER (builds/holistic/E3/new_files/
closing_snapshot_driver.py): that driver already merges pick-scoped
entries into closing_prices.json from verdicts. This driver is the
fixture-level complement the task asked for: it takes a FIXTURE LIST
(events.json), writes TIMESTAMPED SNAPSHOT FILES (E3 writes none),
uses the 5-attempt growing-backoff transport (E3 reuses
closing_odds.fetch_event, which retries only twice with no backoff),
and adds resolve_closing() for the scoring run. The merge RULES are
deliberately identical (latest pre-kickoff wins; undated/post-kickoff
never written) but the KEYS differ: E3 keys on market_id, this
driver on market name with an "id:<market_id>" fallback for
name-less entries. Entries are therefore interchangeable for
RESOLUTION, but a T30M tick will not fully dedupe against E3 entries
for the same pick (both survive; resolution picks the latest, so the
close stays correct). Full dedupe needs the E3 driver to write
market names -- an integration-level change, see
integration_note.md. Either driver alone is a valid close; running
both is redundancy, and safe to run both (this driver no longer
deletes E3's id-distinguished pairs), but not a full dedupe until
that E3 change lands.

Early-pass verdicts (00:00-06:00 fixtures) live in early_verdicts.json,
not verdicts.json: pass --extra-verdicts early_verdicts.json (repeatable)
so their picks are merged too. The fixture list itself can be
early_events.json for the early pass.

Usage:
  python3 t30m_snapshot_driver.py --run-dir <run folder>
      [--fixtures events.json] [--verdicts verdicts.json]
      [--extra-verdicts early_verdicts.json]
      [--window-min 25] [--window-max 35] [--now 2026-12-02T10:00:00Z]
      [--dry-run] [--out closing_prices.json]
  python3 t30m_snapshot_driver.py --run-dir <run folder>
      --resolve sr:match:123 --market-id 1 --specifier "" --outcome Home
      # prints the closing quote as JSON, or null when missing

Exit codes: 0 on success (including "nothing due" and "no verdicts yet"
-- both normal before the board exists); 2 on usage error.
"""

import argparse
import fcntl
import json
import math
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closing_odds as co_mod
import closing_odds_snapshot as snap_mod
import oracle_clv as oclv

EVENT_URL = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={eid}&productId=3"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
PACE = 0.15
MAX_ATTEMPTS = 5
BACKOFF_DELAYS = (1.0, 2.0, 4.0, 8.0)  # sleeps after attempts 1..4
MAX_FILESIZE = 10_485_760  # 10 MB cap on a fetched payload
DEFAULT_WINDOW_MIN = 25.0
DEFAULT_WINDOW_MAX = 35.0
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"
DEFAULT_DEADLINE_S = 240.0  # per-tick wall-clock budget (monotonic)
MAX_CLOCK_SKEW_S = 6 * 3600  # --now further than this from system clock warns
LOCKFILE_NAME = ".t30m.lock"
SNAPSHOT_DIR_NAME = "closing_snapshots"
SNAPSHOT_WINDOW_LABEL = "T-25..35"


def _quote_eid(event_id):
    """Percent-encode an event id for the query string (RFC 3986).

    Local encoder so this module needs no URL library at all: event
    ids are `sr:match:<digits>` in practice, so only `:` is ever
    escaped, but any other reserved byte is encoded too.
    """
    safe = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"
    out = []
    for ch in str(event_id):
        if ch in safe:
            out.append(ch)
        else:
            for b in ch.encode("utf-8"):
                out.append(f"%{b:02X}")
    return "".join(out)


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if (f > 1.0 and math.isfinite(f)) else None


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _compact_ts(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _compact_ts_us(dt):
    """Microsecond-resolution stamp for snapshot filenames (no same-second collision)."""
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _utc_or_none(dt):
    """Coerce a naive datetime to UTC; None stays None."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def fetch_event_5(event_id, timeout=25, sleep=time.sleep,
                  delays=BACKOFF_DELAYS, run=None):
    """Live factsCenter event payload (data object) or None.

    curl, up to MAX_ATTEMPTS attempts with growing backoff between them.
    --fail makes HTTP errors a curl failure (a 404/500 body that parses
    as JSON is never accepted); --max-filesize caps the body. A curl
    failure, a timeout, an unparseable body, a non-dict payload, a
    payload whose eventId does not match the request, a payload whose
    matchStatus is not 'Not start', or a payload with no markets list
    all consume one attempt. Never the stdlib URL opener.
    `run` and `sleep` are injectable for tests.
    """
    run = run or subprocess.run
    url = EVENT_URL.format(eid=_quote_eid(event_id))
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            proc = run(
                ["curl", "-sS", "--fail", "--max-time", str(timeout),
                 "--max-filesize", str(MAX_FILESIZE),
                 "-H", f"User-Agent: {UA}", "-H", "Accept: application/json", url],
                capture_output=True, text=True, timeout=timeout + 10)
        except (subprocess.TimeoutExpired, OSError):
            proc = None
        if proc is not None and proc.returncode == 0:
            try:
                doc = json.loads(proc.stdout or "")
            except (ValueError, RecursionError):
                doc = None
            if isinstance(doc, dict):
                data = doc.get("data", doc)
                if isinstance(data, dict) and isinstance(data.get("markets"), list):
                    if data.get("eventId") is not None and str(data["eventId"]) != str(event_id):
                        data = None  # wrong event (stale cache / misroute)
                    elif data.get("matchStatus") is not None and data["matchStatus"] != "Not start":
                        data = None  # already started / in play
                    else:
                        return data
        if attempt < MAX_ATTEMPTS:
            sleep(delays[attempt - 1] if attempt - 1 < len(delays) else delays[-1])
    return None


def _normalize_markets(payload):
    """Raw E2 payload markets -> events.json dict shape.

    The live factsCenter payload carries outcomes as a LIST of
    {desc, odds, isActive}; closing_odds_snapshot.parse_odds_snapshot
    reads the events.json shape (outcomes as a DICT {desc: odds}).
    Only active outcomes with odds > 1.0 survive; inactive, missing
    or unusable odds are dropped, never invented. The specifier rides
    through (the payload carries it: 'total=2.5' on totals rows,
    None on 1X2/DNB) -- dropping it made every specifier-carrying
    pick unresolvable, because closing_quote_for requires sp == spec.
    """
    markets = []
    for m in (payload or {}).get("markets") or []:
        if not isinstance(m, dict):
            continue
        outcomes = m.get("outcomes")
        if isinstance(outcomes, list):
            outs = {}
            for o in outcomes:
                if not isinstance(o, dict):
                    continue
                # The live payload uses INT isActive (1/0), not bools:
                # `0 is False` is False in CPython, so `is False` never
                # matches 0 and suspended legs survived normalisation
                # (4 inactive outcomes in the real 1 Dec payload,
                # including Early Goals Under 1.5 @4.30). Drop every
                # explicitly-inactive form, but NOT a missing field:
                # an outcome with no isActive at all stays (absent
                # means unknown, and `not o.get(...)` would drop it).
                if o.get("isActive") in (False, 0, "0", "false", "False"):
                    continue
                odds = _num(o.get("odds"))
                if odds is not None and o.get("desc") is not None:
                    outs[str(o["desc"])] = odds
        elif isinstance(outcomes, dict):
            outs = {}
            for desc, odds in outcomes.items():
                v = _num(odds)
                if v is not None:
                    outs[str(desc)] = v
        else:
            outs = {}
        if not outs:
            continue
        markets.append({"id": m.get("id"), "name": m.get("name"),
                        "desc": m.get("desc"),
                        "specifier": m.get("specifier") or "",
                        "outcomes": outs})
    return markets


def _flatten_book(book):
    """Merge same-id market rows into one row (fields extraction only).

    The live payload carries Over/Under as one row per line (id 18,
    total=0.5..4.5) and Home/Away O/U the same way (ids 19/20).
    closing_odds_snapshot.parse_odds_snapshot indexes by id and
    overwrites per row, so feeding it the raw book leaves ou15/ou25
    as None (only the last line survives). Merging the rows' outcomes
    restores the shape the parser expects (the events.json flattening).
    The merged row's specifier is "" -- it is meaningless across
    lines, and the parser never reads it. NEVER use the flattened
    book for price resolution: the per-line specifiers are what keep
    a total=2.5 pick off the total=4.5 price.
    """
    grouped = {}
    order = []
    for m in book or []:
        if not isinstance(m, dict):
            continue
        key = str(m.get("id")) if m.get("id") is not None else str(m.get("name") or "")
        if key not in grouped:
            grouped[key] = {"id": m.get("id"), "name": m.get("name"),
                            "desc": m.get("desc"), "specifier": "",
                            "outcomes": {}}
            order.append(key)
        for desc, odds in (m.get("outcomes") or {}).items():
            grouped[key]["outcomes"].setdefault(str(desc), odds)
    return [grouped[k] for k in order]


def _name_matches(market, name):
    if name is None:
        return False
    return (str(market.get("name") or "") == str(name)
            or str(market.get("desc") or "") == str(name))


def _prices_for_pick(book, market_id=None, market_name=None):
    """Price book scoped to ONE pick's market.

    closing_odds.closing_quote_for matches by (specifier, outcome)
    only, so against a full book a DNB "Home" pick can resolve to the
    1X2 "Home" price (both share specifier "" and outcome "Home").
    Scope the book to the pick's own market first, by market_id AND
    market name with this precedence: agreement (id and name point at
    the same rows) > name > id > nothing. The name wins on
    disagreement: it is the analyst-selected, user-visible identifier,
    while ids have proven unstable across the pipeline (the snapshot
    parser's DNB id "20" vs the live book's "11"), so trusting a stale
    id over the name is exactly how a wrong close happens. The id
    still decides when the name matches nothing in the book (a bogus
    name with a good id resolves to the id's market). When NEITHER
    identifier is given, nothing resolves: the whole-book fallback
    was insertion-order dependent (five rows share (total=2.5,
    "Over 2.5") at five different prices on the real book), so a
    caller that cannot name its market gets no price, never a guess.
    """
    scoped = [m for m in (book or []) if isinstance(m, dict)]
    if market_id is None and market_name is None:
        return {}  # fail closed: no market identifier, no price
    if market_id is not None:
        by_id = [m for m in scoped if str(m.get("id")) == str(market_id)]
        if market_name is not None:
            named = [m for m in scoped if _name_matches(m, market_name)]
            agree = [m for m in by_id if _name_matches(m, market_name)]
            if agree:
                scoped = agree
            elif named:
                scoped = named  # name wins: the id is stale
            elif by_id:
                scoped = by_id  # name matches nothing: id decides
            else:
                return {}
        else:
            if not by_id:
                return {}  # id given, matches nothing, no name to fall back on
            scoped = by_id
    elif market_name is not None:
        scoped = [m for m in scoped if _name_matches(m, market_name)]
    return _prices_from_book(scoped)


def _prices_from_book(book):
    """{(market name, specifier): {outcome: odds}} from a normalized book.

    Same indexing as closing_odds.book_prices (name, specifier), so
    closing_quote_for resolves identically -- except every market ROW
    gets its own key (name suffixed with its row index). The live
    payload carries Over/Under as five rows (id 18, lines 0.5-4.5)
    sharing one (name, specifier) pair per line only via the
    specifier; keying by (name, specifier) alone collapses them and
    only the last line survives. closing_quote_for ignores the name
    element of the key entirely (it matches on specifier + outcome
    membership), so the suffix is free. The corroboration partner
    (e.g. Under 2.5 for an Over 2.5 pick) lives in the same row's
    block, so it still resolves within the row.
    """
    out = {}
    for idx, m in enumerate(book or []):
        if not isinstance(m, dict):
            continue
        spec = str(m.get("specifier") or "")
        prices = dict(m.get("outcomes") or {})
        if not prices:
            continue
        nm = m.get("name") or m.get("desc")
        if not nm:
            continue
        out[(f"{nm}#{idx}", spec)] = prices
    return out


def due_fixtures(fixtures, now, window_min=DEFAULT_WINDOW_MIN,
                 window_max=DEFAULT_WINDOW_MAX):
    """Fixtures whose kickoff is in (now+min, now+max].

    Fixture records are events.json-shaped: eventId + kickoff_wat
    (or kickoff_utc). A fixture without a parseable kickoff is never
    due -- it cannot be placed on the timeline. kickoff_wat is tried
    first and kickoff_utc second (a truthy-but-unparseable wat must
    not block a valid utc). A naive `now` is read as UTC.
    """
    now = _utc_or_none(now)
    due = []
    for fx in fixtures or []:
        if not isinstance(fx, dict):
            continue
        ko = oclv.parse_utc(fx.get("kickoff_wat"))
        if ko is None:
            ko = oclv.parse_utc(fx.get("kickoff_utc"))
        if ko is None:
            continue
        mins = (ko - now).total_seconds() / 60.0
        if window_min < mins <= window_max:
            due.append((fx, ko, mins))
    return due


def snapshot_fixture(event_id, kickoff, now, fetch=None, clock=None):
    """One odds-only snapshot for a due fixture, or None.

    fetch: injectable event fetcher returning a raw E2 payload
    (default fetch_event_5). clock: injectable observation-time
    source, default real now (UTC). None when the fetch fails (missed
    snapshot -- retried next tick while still in the window), when
    the payload fails identity checks (wrong eventId, matchStatus
    not 'Not start'), when the normalized book is empty, or when the
    OBSERVED time (fetch completion) is at/after the effective
    kickoff. The effective kickoff is the earlier of the fixture
    kickoff and the payload's estimateStartTime (epoch ms, when
    parseable), so a brought-forward fixture can never have an
    in-play price stamped as a close. The snapshot is stamped with
    the observed time, never the tick-start time.
    """
    now = _utc_or_none(now)
    kickoff = _utc_or_none(kickoff)
    if now is None or kickoff is None or now >= kickoff:
        return None
    fetch = fetch or fetch_event_5
    payload = fetch(event_id)
    if not isinstance(payload, dict):
        return None
    if payload.get("eventId") is not None and str(payload["eventId"]) != str(event_id):
        return None  # wrong event (stale cache / misroute)
    if payload.get("matchStatus") is not None and payload["matchStatus"] != "Not start":
        return None  # already started / in play
    clock = clock or (lambda: datetime.now(timezone.utc))
    observed = _utc_or_none(clock())
    payload_ko = None
    est = payload.get("estimateStartTime")
    if est is not None:
        try:
            payload_ko = datetime.fromtimestamp(float(est) / 1000.0, tz=timezone.utc)
        except (TypeError, ValueError, OverflowError, OSError):
            payload_ko = None
    eff_ko = min(kickoff, payload_ko) if payload_ko is not None else kickoff
    if observed is None or observed >= eff_ko:
        return None
    book = _normalize_markets(payload)
    if not book:
        return None
    fields = snap_mod.parse_odds_snapshot({"markets": _flatten_book(book)})
    return {
        "eventId": event_id,
        "retrieved_at": _iso(observed),
        "kickoff_utc": _iso(eff_ko),
        "kickoff_source": "payload" if (payload_ko is not None and payload_ko < kickoff) else "fixture",
        "snapshot_window": SNAPSHOT_WINDOW_LABEL,
        "fields": fields,
        "book": book,
    }


def pick_entries(event_id, picks, book, now, ko):
    """closing_prices.json entries for due picks against a snapshot book.

    Uses the audited closing_odds.closing_quote_for corroboration; a
    pick whose outcome is off the book gets no entry (missing is not
    zero). `now` is the OBSERVATION time (fetch completion), and each
    pick's own kickoff (when the verdict carries one) is cross-checked
    against the fixture kickoff: the effective kickoff per pick is the
    earlier of the two, so a verdict whose real kickoff is earlier
    than the fixture list's can never yield a post-kickoff entry.
    Entries carry market name + market family + market_id, and the
    merge key is (market, specifier, outcome) -- market_id is
    deliberately NOT the key's first element (see _entry_key).
    """
    now = _utc_or_none(now)
    ko = _utc_or_none(ko)
    if now is None or ko is None or now >= ko:
        return []
    seen_at = _iso(now)
    entries = []
    for v in picks or []:
        if not isinstance(v, dict):
            continue
        vko = oclv.parse_utc(v.get("kickoff_wat"))
        if vko is None:
            vko = oclv.parse_utc(v.get("kickoff_utc"))
        eff_ko = min(ko, vko) if vko is not None else ko
        if now >= eff_ko:
            continue
        prices = _prices_for_pick(book, v.get("market_id"), v.get("market"))
        odds, usable, why = co_mod.closing_quote_for(v, prices)
        if odds is None:
            continue
        entries.append({
            "market": v.get("market"),
            "market_family": v.get("market_family"),
            "market_id": v.get("market_id"),
            "specifier": v.get("specifier") or "",
            "outcome": v.get("outcome"),
            "odds": odds,
            "retrieved_at": seen_at,
            "kickoff_utc": _iso(eff_ko),
            "source": "sportybet:close",
            "reference": "sportybet_close",
            "usable": usable,
            "usable_why": why,
            "snapshot_window": SNAPSHOT_WINDOW_LABEL,
        })
    return entries


def _entry_key(entry):
    """Merge key: (market name or family or id, specifier, outcome).

    Real verdicts carry no market_id at all, so the market NAME is
    what keeps a 1X2 "Home" pick apart from a DNB "Home" pick on the
    same event. market_family is the fallback when the name is absent.
    market_id is NOT part of the key for entries that carry a name:
    the same pick can arrive with the id present (an older entry) or
    absent (a fresh verdict), and keying on it would let both survive
    as separate entries for one pick. BUT entries that carry NEITHER
    name nor family (the E3 driver's entries carry only market_id)
    fall back to "id:<market_id>": without that, two E3 entries for
    different markets would collapse to one key ('', spec, outcome)
    and a merge would silently delete one of them. The remaining
    interop gap is the reverse direction -- a T30M entry (named) and
    an E3 entry (id-only) for the same pick do NOT dedupe against
    each other and both survive; resolution still picks the latest,
    so the close stays correct, but full dedupe needs the E3 driver
    to write market names (integration-level change, see
    integration_note.md). The id is still checked at resolve time
    (_entry_matches) when both sides carry it.
    """
    market = entry.get("market") or entry.get("market_family")
    if not market and entry.get("market_id") is not None:
        market = "id:" + str(entry["market_id"])
    return (str(market or ""),
            str(entry.get("specifier") or ""),
            str(entry.get("outcome") or "").strip())

def merge_closing_prices(existing, event_id, new_entries):
    """Merge new entries into a closing_prices {"prices": {...}} doc.

    Returns (prices, n_kept): n_kept counts the new entries that
    became their key's winner. Per key exactly ONE entry survives --
    the latest retrieved_at strictly before kickoff; on equal
    timestamps the FIRST writer wins (stable across re-runs). An
    undated or at/after-kickoff new entry is never merged.
    Pre-existing entries are purged when they are undated, have no
    kickoff, or sit at/after kickoff: such an entry can never be
    placed on the timeline, and left in place it would block a
    legitimate pre-kickoff entry forever. Entries are otherwise left
    untouched. Identical semantics to the E3 staged driver, so both
    drivers write interchangeable closing_prices.json entries.
    """
    prices = dict(existing or {})
    current = [e for e in (prices.get(event_id) or []) if isinstance(e, dict)]
    by_key = {}
    for entry in current:
        seen = oclv.parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        ko = oclv.parse_utc(entry.get("kickoff_utc"))
        if seen is None or ko is None or seen >= ko:
            continue  # purged: undated or at/after kickoff
        key = _entry_key(entry)
        rivals = by_key.get(key)
        if not rivals:
            by_key[key] = [entry]
        else:
            rival_seen = oclv.parse_utc(rivals[0].get("retrieved_at") or rivals[0].get("seen_at"))
            if rival_seen is None or seen > rival_seen:
                by_key[key] = [entry]  # dedupe: latest only
    n_kept = 0
    for entry in new_entries or []:
        if not isinstance(entry, dict):
            continue
        key = _entry_key(entry)
        seen = oclv.parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        ko = oclv.parse_utc(entry.get("kickoff_utc"))
        if seen is None or ko is None or seen >= ko:
            continue  # never merge an undated or post-kickoff entry
        rivals = by_key.get(key)
        if rivals:
            rival_seen = oclv.parse_utc(rivals[0].get("retrieved_at") or rivals[0].get("seen_at"))
            if rival_seen is not None and seen <= rival_seen:
                continue  # existing later (or equal) entry wins
        by_key[key] = [entry]
        n_kept += 1
    merged = []
    for key in sorted(by_key):
        merged.extend(by_key[key])
    if merged:
        prices[event_id] = merged
    elif event_id in prices:
        del prices[event_id]
    return prices, n_kept


def _load_json_list(path):
    """Events/verdicts file -> list. A corrupt or unreadable file
    degrades to [] (with a stderr warning) instead of killing the tick:
    a missing board is normal before it exists, a corrupt one is a
    data problem, never a reason to lose every other fixture's close."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"t30m driver: WARNING cannot read {path}: {exc}", file=sys.stderr)
        return []
    if isinstance(doc, dict):
        return doc.get("events") or doc.get("verdicts") or doc.get("fixtures") or []
    return doc if isinstance(doc, list) else []


def _load_prices_doc(path):
    """closing_prices.json -> {eventId: [entries]}.

    Accepts both the wrapped {"prices": {...}} shape and a bare
    {eventId: [...]} doc. A corrupt, non-dict, or wrongly-shaped file
    degrades to {} (the tick rebuilds from snapshots); entries that
    are not dicts are dropped.
    """
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    raw = doc.get("prices", doc)
    if not isinstance(raw, dict):
        return {}
    out = {}
    for event_id, entries in raw.items():
        if isinstance(entries, list):
            out[str(event_id)] = [e for e in entries if isinstance(e, dict)]
    return out


def _snapshot_files(run_dir):
    snap_dir = os.path.join(run_dir, SNAPSHOT_DIR_NAME)
    if not os.path.isdir(snap_dir):
        return []
    return sorted(os.path.join(snap_dir, fn) for fn in os.listdir(snap_dir)
                  if fn.startswith("snapshot_") and fn.endswith(".json"))


def _valid_odds(v):
    """A close must be a finite number above 1.0. Strings, 0,
    negatives and infinities are corrupt, never a price. (An
    implausibly HIGH finite price, e.g. 999, cannot be distinguished
    from a real longshot by value alone and is accepted -- a known
    limit, recorded in integration_note.md.)"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if (math.isfinite(f) and f > 1.0) else None


def _entry_matches(entry, market_id, market_name, specifier, outcome):
    """Does a closing_prices.json entry belong to this pick?

    Every identifier the caller supplies AND the entry carries must
    agree. When the entry lacks an identifier the caller supplies,
    the other identifiers decide (real entries often carry no
    market_id, so an id-only caller cannot match them -- pass
    market_name when available). When the entry carries no market
    identity at all and the caller supplied one, it does not match.
    When the caller supplies NO market identifier at all, nothing
    matches: matching on (specifier, outcome) alone would let a 1X2
    "Home" close answer a DNB "Home" query (latest-seen wins across
    markets), so the caller must name its market.
    """
    if market_id is None and market_name is None:
        return False
    opinions = []
    if market_id is not None and entry.get("market_id") is not None:
        opinions.append(str(entry["market_id"]) == str(market_id))
    if market_name is not None and (entry.get("market") or entry.get("market_family")):
        opinions.append(str(entry.get("market") or "") == str(market_name)
                        or str(entry.get("market_family") or "") == str(market_name))
    if (market_id is not None or market_name is not None) and not opinions:
        return False
    if opinions and not all(opinions):
        return False
    if specifier is not None and str(entry.get("specifier") or "") != str(specifier or ""):
        return False
    if outcome is not None and str(entry.get("outcome") or "").strip() != str(outcome).strip():
        return False
    return True


def resolve_closing(run_dir, event_id, market_id=None, specifier=None,
                    outcome=None, market_family=None, market_name=None,
                    now=None, kickoffs=None):
    """Closing quote for one pick: latest snapshot strictly before kickoff.

    Reads the timestamped snapshot files first, then closing_prices.json
    (same rule on both). Returns {"odds", "retrieved_at", "kickoff_utc",
    "usable", "usable_why", "source"} or None when no pre-kickoff
    snapshot exists. Missing is None, never 0. market_family is
    needed for corroboration (1X2/DC need the full trio); without it
    the odds are still returned but usable=False.
    `now` (default: real now) drops future-dated snapshots -- a
    snapshot stamped after `now` cannot be a close yet. `kickoffs`
    (optional {eventId: kickoff datetime or ISO string}) is the
    external anchor: the effective kickoff is the EARLIER of the
    anchor and the entry's own kickoff_utc, so a postponed fixture's
    old snapshot and a brought-forward fixture's in-play snapshot are
    both dropped. Every document read is type-guarded: a corrupt file
    or entry degrades to "no close", never a crash.
    """
    now = _utc_or_none(now) if now is not None else datetime.now(timezone.utc)
    anchor = None
    if kickoffs:
        raw_anchor = kickoffs.get(event_id) if isinstance(kickoffs, dict) else None
        anchor = (raw_anchor if isinstance(raw_anchor, datetime)
                  else oclv.parse_utc(raw_anchor))
        anchor = _utc_or_none(anchor)
    best = None
    best_seen = None

    def consider(odds, usable, why, seen, ko):
        nonlocal best, best_seen
        odds = _valid_odds(odds)
        seen = _utc_or_none(seen)
        ko = _utc_or_none(ko)
        if odds is None or seen is None or ko is None:
            return
        if anchor is not None:
            ko = min(ko, anchor)
        if seen >= ko or seen > now:
            return
        if best_seen is None or seen > best_seen:
            best_seen = seen
            best = {"odds": odds, "retrieved_at": _iso(seen),
                    "kickoff_utc": _iso(ko), "usable": usable,
                    "usable_why": why, "source": "sportybet:close"}

    for path in _snapshot_files(run_dir):
        try:
            with open(path) as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        snapshots = doc.get("snapshots")
        if not isinstance(snapshots, list):
            continue
        for snap in snapshots:
            if not isinstance(snap, dict):
                continue
            if snap.get("eventId") != event_id:
                continue
            seen = oclv.parse_utc(snap.get("retrieved_at"))
            ko = oclv.parse_utc(snap.get("kickoff_utc"))
            if seen is None or ko is None:
                continue
            book = snap.get("book")
            if not isinstance(book, list):
                continue
            pick = {"market_id": market_id, "specifier": specifier or "",
                    "outcome": outcome, "market_family": market_family}
            odds, usable, why = co_mod.closing_quote_for(
                pick, _prices_for_pick(book, market_id, market_name))
            consider(odds, usable, why, seen, ko)

    prices_path = os.path.join(run_dir, "closing_prices.json")
    if os.path.exists(prices_path):
        for entry in _load_prices_doc(prices_path).get(event_id) or []:
            if not isinstance(entry, dict):
                continue
            if not _entry_matches(entry, market_id, market_name, specifier, outcome):
                continue
            seen = oclv.parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
            ko = oclv.parse_utc(entry.get("kickoff_utc"))
            consider(entry.get("odds"), entry.get("usable", False),
                     entry.get("usable_why", ""), seen, ko)
    return best


def _write_prices_doc(prices_path, run_dir, prices):
    """Atomic closing_prices.json write (tmp + os.replace)."""
    prices_tmp = prices_path + f".tmp-{os.getpid()}-{uuid.uuid4().hex}"
    with open(prices_tmp, "w") as f:
        date = os.path.basename(os.path.normpath(run_dir))
        json.dump({"date": date, "source": "sportybet:close",
                   "prices": prices}, f, indent=1)
    os.replace(prices_tmp, prices_path)


def run(run_dir, fixtures_path, verdicts_paths, now,
        window_min=DEFAULT_WINDOW_MIN, window_max=DEFAULT_WINDOW_MAX,
        fetch=None, dry_run=False, out_path=None, clock=None,
        deadline_s=DEFAULT_DEADLINE_S):
    """One snapshot tick.

    Returns (summary, n_events, n_entries, n_snapshots). Writes a
    timestamped snapshot file under <run-dir>/closing_snapshots/ when
    at least one fixture was captured, and merges pick entries into
    closing_prices.json when verdicts were supplied. A missing fixtures
    file exits quietly (normal before the board exists). --dry-run
    writes nothing. `clock` (default real now) is the observation-time
    source passed to snapshot_fixture. `deadline_s` (default 240s,
    monotonic) bounds the tick: once it passes, no new fixture is
    started, so a correlated API outage cannot pile ticks up past
    the 5-min cadence. n_entries counts entries that actually survived
    the merge (a new entry older than an existing one is not counted).
    """
    now = _utc_or_none(now)
    deadline = (time.monotonic() + deadline_s) if deadline_s is not None else None
    if not fixtures_path or not os.path.exists(fixtures_path):
        return {"status": "no_fixtures", "events": 0, "entries": 0,
                "snapshots": 0}, 0, 0, 0
    fixtures = _load_json_list(fixtures_path)
    verdicts = []
    for vp in verdicts_paths or []:
        if vp and os.path.exists(vp):
            verdicts.extend(_load_json_list(vp))
    due = due_fixtures(fixtures, now, window_min, window_max)
    by_event = {}
    for fx, ko, mins in due:
        by_event.setdefault(fx.get("eventId"), []).append((fx, ko, mins))
    picks_by_event = {}
    for v in verdicts:
        if isinstance(v, dict) and v.get("verdict") == "SELECTION":
            picks_by_event.setdefault(v.get("eventId"), []).append(v)

    snapshots = []
    prices = {}
    prices_path = out_path or os.path.join(run_dir, "closing_prices.json")
    if os.path.exists(prices_path):
        prices = _load_prices_doc(prices_path)
    n_entries = 0
    fetch = fetch or fetch_event_5
    for event_id, items in by_event.items():
        if deadline is not None and time.monotonic() > deadline:
            print("t30m driver: tick deadline reached -- stopping before "
                  f"{event_id} (remaining fixtures retried next tick)",
                  file=sys.stderr)
            break
        ko = items[0][1]
        snap = snapshot_fixture(event_id, ko, now, fetch=fetch, clock=clock)
        if snap is None:
            continue  # missed snapshot: retried next tick, never faked
        snapshots.append(snap)
        observed = oclv.parse_utc(snap["retrieved_at"])
        entries = pick_entries(event_id, picks_by_event.get(event_id, []),
                               snap["book"], observed, ko)
        if entries:
            prices, kept = merge_closing_prices(prices, event_id, entries)
            n_entries += kept
        time.sleep(PACE)
    # Purge/dedupe pass, every tick: a poisoned closing_prices.json is
    # cleaned even on ticks that merge nothing (a purge that only
    # exists in a return value never reaches disk). Rewriting happens
    # only when new entries merged or the purge removed something.
    purged = dict(prices)
    for eid in list(purged):
        purged, _ = merge_closing_prices(purged, eid, [])
    n_before = sum(len(v) for v in prices.values())
    n_after = sum(len(v) for v in purged.values())
    prices = purged
    prices_changed = n_entries > 0 or n_after < n_before
    if not snapshots:
        if not dry_run and prices_changed:
            _write_prices_doc(prices_path, run_dir, prices)
        return {"status": "nothing_captured", "events": len(by_event),
                "entries": 0, "snapshots": 0}, len(by_event), 0, 0
    if dry_run:
        return {"status": "dry_run", "events": len(by_event),
                "entries": n_entries, "snapshots": len(snapshots)}, \
            len(by_event), n_entries, len(snapshots)
    snap_dir = os.path.join(run_dir, SNAPSHOT_DIR_NAME)
    os.makedirs(snap_dir, exist_ok=True)
    snap_path = os.path.join(
        snap_dir,
        f"snapshot_{_compact_ts_us(now)}-{os.getpid()}-{uuid.uuid4().hex[:8]}.json")
    tmp_path = snap_path + f".tmp-{os.getpid()}-{uuid.uuid4().hex}"
    with open(tmp_path, "w") as f:
        json.dump({"retrieved_at": _iso(now),
                   "snapshot_window": SNAPSHOT_WINDOW_LABEL,
                   "snapshots": snapshots}, f, indent=1)
    os.replace(tmp_path, snap_path)
    if prices_changed:
        _write_prices_doc(prices_path, run_dir, prices)
    return {"status": "ok", "events": len(by_event), "entries": n_entries,
            "snapshots": len(snapshots), "snapshot_file": snap_path}, \
        len(by_event), n_entries, len(snapshots)


def _acquire_tick_lock(run_dir):
    """Exclusive non-blocking flock on <run-dir>/.t30m.lock.

    Returns the fd on success, None when another tick holds it (the
    caller exits 0 quietly). The lock is held for the whole tick so
    two ticks can never race the closing_prices.json
    read-modify-write. Any other writer of closing_prices.json in
    the run folder must hold this same lockfile.
    """
    os.makedirs(run_dir, exist_ok=True)
    lock_path = os.path.join(run_dir, LOCKFILE_NAME)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def main(argv=None):
    ap = argparse.ArgumentParser(description="T-30m odds-only snapshot driver (T-25..35 window).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--fixtures", default=None,
                    help="fixture list, e.g. events.json (default <run-dir>/events.json)")
    ap.add_argument("--verdicts", default=None,
                    help="verdicts file for pick-scoped closing_prices.json merge")
    ap.add_argument("--extra-verdicts", action="append", default=[],
                    help="additional verdicts file(s), e.g. early_verdicts.json (repeatable)")
    ap.add_argument("--window-min", type=float, default=DEFAULT_WINDOW_MIN)
    ap.add_argument("--window-max", type=float, default=DEFAULT_WINDOW_MAX)
    ap.add_argument("--now", default=None, help="ISO UTC now (default: real now)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default=None, help="closing_prices.json path (default <run-dir>/closing_prices.json)")
    ap.add_argument("--resolve", default=None, metavar="EVENT_ID",
                    help="resolve mode: print the closing quote for this event as JSON, or null")
    ap.add_argument("--market-id", default=None)
    ap.add_argument("--market-name", default=None)
    ap.add_argument("--specifier", default=None)
    ap.add_argument("--outcome", default=None)
    ap.add_argument("--market-family", default=None)
    args = ap.parse_args(argv)

    if args.now:
        try:
            now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        except ValueError:
            print(f"t30m driver: --now {args.now!r} is not a valid ISO timestamp",
                  file=sys.stderr)
            return 2
        if now.tzinfo is None:
            print("t30m driver: --now must carry a timezone (naive wall time "
                  "would shift the whole window); pass e.g. 2026-12-02T10:00:00Z",
                  file=sys.stderr)
            return 2
        skew = abs((now - datetime.now(timezone.utc)).total_seconds())
        if skew > MAX_CLOCK_SKEW_S:
            print(f"t30m driver: WARNING --now is {skew / 3600:.1f}h from the "
                  "system clock; the window and all stamps follow --now",
                  file=sys.stderr)
    else:
        now = datetime.now(timezone.utc)
    if args.resolve:
        # Read-only: no tick lock needed. --now (when given) is the
        # resolution time, so a past day's closes can be re-resolved.
        # A market identifier is required: resolving on
        # specifier+outcome alone can answer a 1X2 query with a DNB
        # price (latest-seen wins across markets).
        if not args.market_id and not args.market_name:
            print("t30m driver: --resolve needs --market-id or "
                  "--market-name", file=sys.stderr)
            return 2
        quote_out = resolve_closing(args.run_dir, args.resolve,
                                    market_id=args.market_id,
                                    specifier=args.specifier,
                                    outcome=args.outcome,
                                    market_family=args.market_family,
                                    market_name=args.market_name,
                                    now=now if args.now else None)
        print(json.dumps(quote_out))
        return 0
    lock_fd = _acquire_tick_lock(args.run_dir)
    if lock_fd is None:
        print("t30m driver: another tick holds the lock -- exiting quietly")
        return 0
    try:
        fixtures_path = args.fixtures or os.path.join(args.run_dir, "events.json")
        verdicts_paths = []
        if args.verdicts:
            verdicts_paths.append(args.verdicts)
        elif os.path.exists(os.path.join(args.run_dir, "verdicts.json")):
            verdicts_paths.append(os.path.join(args.run_dir, "verdicts.json"))
        for extra in args.extra_verdicts:
            extra_path = extra if os.path.isabs(extra) else os.path.join(args.run_dir, extra)
            verdicts_paths.append(extra_path)
        # NE31: --now is the tick's observation time, not just the window
        # anchor: the CLI's own skew warning says "the window and all
        # stamps follow --now", but snapshot_fixture stamps the OBSERVED
        # (fetch-completion) time from the real clock by default, so a
        # --now tick for a past fixture captured nothing even though
        # --now said it was 30 min out. Passing clock=lambda: now when
        # --now is given makes the tick deterministic; with no --now the
        # clock stays live (observed = fetch completion, as documented).
        summary, n_events, n_entries, n_snaps = run(
            args.run_dir, fixtures_path, verdicts_paths, now,
            window_min=args.window_min, window_max=args.window_max,
            dry_run=args.dry_run, out_path=args.out,
            clock=(lambda: now) if args.now else None)
        if summary["status"] == "no_fixtures":
            print("t30m driver: no fixtures yet -- nothing due (normal before the board exists)")
            return 0
        print(f"t30m driver: {n_snaps} snapshots, {n_entries} closing entries "
              f"for {n_events} events (window T-{args.window_min:.0f}..{args.window_max:.0f}m, "
              f"now {now.isoformat()})")
        if summary.get("snapshot_file"):
            print(f"-> {summary['snapshot_file']}")
        return 0
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
