#!/usr/bin/env python3
"""Book slips on Bookie Nigeria via the API (E3 share codes) — API booker.

Replaces book_main_slips.py (which sat on 19411 rate limits for 44 min
with zero codes on 6 Dec 2026) and the live-browser booking fallback
(56 min, no market verification). Follows OpenCode's runbook
(docs/BOOKING_RUNBOOK.md, 6 Dec 2026): three undocumented internal API
calls, exact bind, sequential booking, reload-verify every code, ~4-6 min
for 9 slips.

Method:
  1. GET /api/ng/factsCenter/pcUpcomingEvents (paginated, timeline=24,
     todayGames=false) — fixture listing. Each slip leg's fixture is
     matched to an eventId by Dice coefficient on team names (stopwords
     removed, +0.08 seniority bonus for non-youth/non-reserve/non-women;
     accept score >= 1.2). The slip leg's own eventId is the primary
     key and is verified against the listing; Dice is the fallback when
     the slip id is absent from the listing. The /search endpoint is
     NEVER used (returns 422).
  2. GET /api/ng/factsCenter/event?eventId=<id>&productId=3 — that
     fixture's live markets (marketId, specifier, outcomeId, odds).
  3. POST /api/ng/orders/share with
     {selections: [{eventId, gameId, marketId, specifier, outcomeId,
     odds}]} — returns shareCode. Success requires bizCode == 10000
     and data.shareCode.

CRITICAL BINDING RULE (Oracle exact-bind identity, PR #422, 16 Dec
2026): identity is the exact triple (market name, specifier,
outcome). The live market must match the slip leg on all three,
character for character on name and outcome and exactly on
specifier (the one dialect exception: a specifier that reduces to
the same kind and line, for example hcp=0:1 and hcp=-1, counts as
the same line). marketId is an OUTPUT of the bind, never its key:
SportyBet reassigns market ids between analysis and booking
(Handicap analysed under 20, 29 and 14, bound under 16), so a leg
whose exact triple sits under a different id binds under the live
id and the correction is logged as market_id_corrected_from. Two
or more live markets matching the exact triple drop the leg as
ambiguous, even when one of them carries the slip's analysis-time
market_id: never guess. No exact triple drops the leg as
BOOK_AS_NOT_OFFERED: never a close match, never a different
market with a similar name (the 6 Dec 2026 Goal Bounds 450001
versus Multigoals 548 lesson: those are different triples, so the
triple rule already refuses that substitution). Every bound leg
logs its live marketId so a later audit can verify it.

Rules (runbook + pipeline AGENTS.md):
- Codes only — never log in, never stake money. No browser needed.
- Book slips SEQUENTIALLY (one POST per slip), never in parallel.
- 30-minute kickoff buffer (F-324): drop any leg whose kickoff is
  inside 30 min (kickoff_too_close), re-checked per leg at bind AND
  immediately before each share POST (check-then-act gap booked a
  leg 26s after kickoff, 11 Dec). Never disable this gate.
- Book at live price (no EV gate, no odds band, no engine veto).
  F5c exception (8 Dec 2026): at bind time each leg is re-priced
  against the morning price and the Pinnacle fair close when F5a
  has one (`reprice.py`); a leg whose live price has fallen below
  the fair close — or whose lineup turned adverse and whose price
  shortened — is dropped as `repriced_below_fair_close` /
  `repriced_lineup_adverse`. That drop is a BOOKING decision (the
  market moved after the board was built), not a board gate and not
  the D1 gate. With no fair close the leg books at live as before;
  a re-price failure never blocks a booking (fail open).
- Zero bookable legs -> no code, no share POST.
- RELOAD-VERIFY every code before reporting: GET
  /api/ng/orders/share/<code>, check legs.length matches what was
  booked and totalOdds is in the same neighbourhood. Fewer legs on
  reload means the slip was silently trimmed -> re-book that slip
  once; if it trims again, report it as trimmed with the reload leg
  count.
- Report planned vs booked vs dropped per slip, with the reason
  string verbatim (no_event_id, fetch_failed, kickoff_too_close,
  BOOK_AS_NOT_OFFERED, suspended, ambiguous).
- Journal each slip's code IMMEDIATELY after its share POST success
  (atomic write to booking_<date>_journal.json); on start, skip any
  slip that already has a journaled code unless --force. A corrupt
  booking journal ABORTS the run (never treated as empty).
- E3 POST is NOT idempotent: retry ONLY on curl exit 6 (DNS) / 7
  (connect), max 3 attempts. A timeout, unparseable response or any
  other failure is an ambiguity error and is NEVER retried.
- SUITE STOP GATE (23 Dec 2026): --book refuses with exit 2
  before the output folder, the booking lock, the journal, any
  live binding and any share-code request, unless the run folder
  holds a fresh green suite record from the repo checkout. The
  check is the one shared suite_gate.py check the early and main
  bookers apply: red, missing, corrupt, non-object, stale over
  twelve hours, future-dated, wrong run date, stale-tree and
  unprovenanced records stop, a red early or main suite log
  written after the green record stops, and --force never
  overrides. Dry-run, verify-codes and the lock-hold test mode
  mint nothing and stay ungated.
- SINGLE-OWNER LOCK: a lock file (booking.lock in the run folder)
  held via flock for the whole booking run. If the lock is held, exit
  with "booking already in progress" and mint NOTHING. This prevents
  the duplicate-code problem from two agents/sessions booking the
  same slips in parallel (6 Dec 2026).
- The Overnight slip (00:00-06:00 early pass) is never re-booked;
  its standing code comes from early_codes.json.

Usage:
    python3 book_slips_api.py --run-dir ~/workspace/daily-runs/2026-12-07 --dry-run
    python3 book_slips_api.py --run-dir ~/workspace/daily-runs/2026-12-07 --book
    python3 book_slips_api.py --run-dir ~/workspace/daily-runs/2026-12-06 --verify-codes
    python3 book_slips_api.py --run-dir ~/workspace/daily-runs/2026-12-07 --book --force

Transport: Bookie API reads go via curl with a short retry ladder
(urllib truncates/drops responses on this egress path). A bizCode
19411 body is a rate-limit rejection, not a dead fixture. Event
fetches are deduped across legs and slips, prefetched with bounded
parallelism behind a paced token bucket (one request start per
EVENT_MIN_INTERVAL, slowing on 19411), and bound from cache. Share
code POSTs stay sequential, one slip at a time.
"""
import argparse
import concurrent.futures
import fcntl
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from market_register import is_gg_no, is_simulated_fixture  # noqa: E402
import booking_journal  # journal schema, leg hashes, atomic writes
import booking_links  # shared proven market aliases
import board_generation
import run_date as _run_date  # one calendar date from any run label
import safety_gates  # authoritative withheld event and hard blockers

# Suite stop gate (23 Dec 2026), shared with the early and main
# bookers: the same suite_gate.py check, so the 01:00 pipeline
# booker cannot mint on a red, missing, corrupt, non-object,
# stale, future-dated, wrong-date, stale-tree or unprovenanced
# suite record, or beside a newer red suite log. suite_gate.py
# is in gate_modules_manifest.json and syncs into every run
# folder beside this booker; if it is absent the import fails
# and nothing books, which is the safe direction.
from suite_gate import (  # noqa: E402,F401
    SUITE_RECORD_NAME,
    SuiteRecordRefused,
    evaluate_suite_gate,
    executing_head,
    record_suite_result,
    suite_gate_or_stop,
)

# Release gate composition (25 Dec 2026): release_gate.json
# passed while the Arbiter record withheld the board, the
# validator had failed and the suite was red, and the release
# record alone read as booking permission. Booking authority is
# the composition of validator, Arbiter verification, checklist,
# exact-head suite and release gate on one generation, never
# one record. The module syncs with the gate set; if it is
# absent the import fails and nothing books, the safe direction.
from release_gate_composition import (  # noqa: E402
    assess_release_composition,
)

# F5c re-price + F13 lineup feed (guarded: the booker must keep
# booking at live price if the modules are absent — fail open).
try:
    import reprice as _reprice_mod
except ImportError:
    _reprice_mod = None
try:
    import lineup_feed as _lineup_feed_mod
except ImportError:
    _lineup_feed_mod = None

# D-21 (F-286): the booked display name + product-identity check.
# Guarded like reprice/lineup_feed: the booker must keep booking
# if the module is absent — display names then fall back to the
# analysis name and the identity check is skipped (with a loud
# warning). Only the script's own dir is added to sys.path (never
# the live dir — the sibling's sys.path-poisoning note applies).
try:
    import slip_builder as _slip_builder_mod
except ImportError:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import slip_builder as _slip_builder_mod
    except ImportError:
        _slip_builder_mod = None

# F-311 (board audit Finding 3): post-backfill slip gate. Slice 3
# (15 Dec 2026 audit): FAIL CLOSED. slip_gate was absent at booking
# on 15 Dec and copied in after codes minted; booking now refuses
# when the gate module is absent (require_slip_gate).
try:
    import slip_gate as _slip_gate_mod
except ImportError:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import slip_gate as _slip_gate_mod
    except ImportError:
        _slip_gate_mod = None
try:
    import leg_parity as _parity_mod
except ImportError:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import leg_parity as _parity_mod
    except ImportError:
        _parity_mod = None
try:
    import slip_contract as _contract_mod
except ImportError:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import slip_contract as _contract_mod
    except ImportError:
        _contract_mod = None
try:
    import slip_eligibility as _slip_eligibility_mod
except ImportError:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import slip_eligibility as _slip_eligibility_mod
    except ImportError:
        _slip_eligibility_mod = None

# Oracle native category identity (lane 6021): every native
# display name maps back to its native category, so the booking
# log stamp preserves STATS_GOALS and friends instead of
# overwriting the category with its display text. Guarded like
# slip_builder: absent module means an empty map and the stamp
# falls back to the analysis name, never a booking block.
try:
    from oracle_native_slips import DISPLAY as _NATIVE_DISPLAY
except ImportError:
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from oracle_native_slips import DISPLAY as _NATIVE_DISPLAY
    except ImportError:
        _NATIVE_DISPLAY = {}
NATIVE_DISPLAY_TO_CATEGORY = {
    display: category
    for category, display in _NATIVE_DISPLAY.items()}

UA_STR = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
# Non-negotiable headers (runbook §2): without the full Chrome UA +
# Accept + Origin + Referer, Bookie answers 403.
HEADERS = {
    "User-Agent": UA_STR,
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://www.sportybet.com",
    "Referer": "https://www.sportybet.com/ng/",
}
LISTING = ("https://www.sportybet.com/api/ng/factsCenter/pcUpcomingEvents"
           "?sportId=sr%3Asport%3A1"
           "&marketId=1%2C18%2C10%2C29%2C11%2C26%2C36%2C14%2C60100"
           "&pageSize=100&pageNum={page}&todayGames=false&timeline=24")
EVENT = "https://www.sportybet.com/api/ng/factsCenter/event"
SHARE = "https://www.sportybet.com/api/ng/orders/share"
KICKOFF_BUFFER_MIN = 30  # F-324 delivered-board buffer
PACE = 2.0            # legacy serial pace (no longer slept here)
# Event fetch speed (16 Dec 2026): 187 legs bound serially with a
# 2.0s sleep after every fetch took 23+ minutes. Fetches now run
# EVENT_FETCH_WORKERS wide behind a token bucket that spaces
# request STARTS by EVENT_MIN_INTERVAL and doubles the interval
# (to EVENT_MAX_INTERVAL, the old proven-clean pace) whenever the
# book answers bizCode 19411. Starts stay polite; latency overlaps.
EVENT_FETCH_WORKERS = 4
EVENT_MIN_INTERVAL = 1.0
EVENT_MAX_INTERVAL = 2.0
# Soft budget for one slip's backfill candidate pre-bind. Passing
# it only stops prefetching; candidates still fetch on demand and
# no leg ever drops for budget.
BACKFILL_PREFETCH_BUDGET_S = 30.0
LISTING_PACE = 2.0    # seconds between listing pages — 0.5s triggered
                      # bizCode 19411 rate limits on pages 2+ (6 Dec 2026);
                      # 2.0s is clean (verified live: pages 1-3 all 10000)
MAX_LEGS_PER_SLIP = 50  # Bookie site cap; split above this at booking
NEVER_REBOOK = {"Overnight"}  # early-pass slip names (display names)

# Display name -> normalized (config) name for the approved 12 slips.
# Mirrors run_checklist.SLIP_DISPLAY_TO_NORMALIZED (slips_config.json
# categories[].display / [].name is the source of truth). A booking
# file can hold either spelling: this booker keys by display name,
# the legacy booker by normalized name — the merge must treat them as
# the same slip (F-252), or a re-book leaves the stale entry beside
# the new one and the checklist reads the stale one first.
SLIP_DISPLAY_TO_NORMALIZED = {
    "3 odds": "three_odds",
    "100 odds": "hundred_odds",
    "1000 odds": "thousand_odds",
    "Lottery ticket": "lottery_ticket",
    "20,000 odds": "twenty_thousand_odds",
    "Defensible 10": "defensible_10",
    "Match result 10": "match_result_10",
    "Halves 10": "halves_10",
    "Corners 10": "corners_10",
    "Corners Rush 10": "corners_10",
    "3.0 Odds Enhanced": "three_odds_enhanced",
    "EV+ Six": "ev_plus_six",
    "Plus-Line Away Five": "plus_line_away_five",
    "xG 10": "xg_10",
    "NONSENIOR": "nonsenior",
    "Overnight": "overnight",
    "Goal Rush": "goal_rush",
    "Steady 2": "steady_2", "Steady 5": "steady_5",
    "Bold 10": "bold_10", "Bold 20": "bold_20",
    "Long 50": "long_50", "Long 100+": "long_100",
    "Value Picks": "value_picks", "Banker Treble": "banker_treble",
    "Clean Sheet": "clean_sheet",
    # Best 40 five, Peter 28 Dec 2026, optional class.
    "Oracle only Best 40": "oracle_best_40",
    "GOAT only Best 40": "goat_best_40",
    "Oracle and GOAT Best 40": "oracle_goat_best_40",
    "Oracle and GOAT Agreement 40": "agreement_best_40",
    "Arbiter Best 40": "arbiter_best_40",
    "Single Pick": "single_pick", "Double Pick": "steady_2",
    # Historical aliases only for categories retired on
    # 23 Dec 2026. A new board carrying one is refused below.
    "Top 3 by Slip Score": "top_3_slip_score",
    "Top 5 by Slip Score": "top_5_slip_score",
    "Top 8 by Slip Score (step-up only)": "top_8_slip_score",
    # D1/D4 19 Dec 2026 names; old names stay as parse aliases.
    "Top 3 by Slip Score (provisional)": "top_3_slip_score",
    "Short 5 by Slip Score (provisional)": "top_5_slip_score",
    "Top 8 by Slip Score (provisional, step-up only)":
        "top_8_slip_score",
    "Non-Under Three": "non_under_three",
    "Singles Basket (separate codes)": "singles_basket",
    "Verified Three": "verified_three",
    "EV +6": "ev_plus_six",
}

# P1 to P7 labels, stable ids, basket expansion and the hashed
# manifest live in slip_contract, shared with book_main_slips.py
# so the same slip mints the same record on both paths.
P_CATEGORY = (_contract_mod.P_CATEGORY if _contract_mod is not None
              else {"single_pick": "P1", "steady_2": "P2",
                    "singles_basket": "P7"})


def _require_contract():
    if _contract_mod is None:
        raise RuntimeError(
            "slip_contract module absent, booking refused; sync "
            "modules and re-run preflight before booking")
    return _contract_mod


def stable_slip_id(category, singles_index=None):
    """Within-day slip id from slip_contract (date plus slip_id
    is the history key)."""
    return _require_contract().stable_slip_id(category, singles_index)


def expand_singles_basket(slips):
    """Singles Basket as separate 1-leg codes (slip_contract)."""
    return _require_contract().expand_singles_basket(slips)


def booking_order_slips(slips, cfg=None, slips_doc=None):
    """Core booking order and retired-row refusal for new boards.

    Three Odds books first, Lottery second, other core next and
    optional after core, so optional booking or refill cannot
    starve a core slip. A board carrying the current frozen
    empty-majority record must contain only the twenty-six
    active categories. Historical boards without that record
    remain readable and keep their recorded order after active
    categories.
    """
    build_order = (((cfg or {}).get("global") or {}).get(
        "build_order") or [])
    rank = {name: index for index, name in enumerate(build_order)}
    frozen = (slips_doc or {}).get("empty_majority_gate") or {}
    current = frozen.get("config_version") == \
        "empty-majority-core-2026-12-28-v2"
    active = set(build_order)
    retired = {
        "top_3_slip_score", "top_5_slip_score",
        "top_8_slip_score", "non_under_three",
        "verified_three", "plus_line_away_five"}
    decorated = []
    for index, slip in enumerate(slips or []):
        category = str((slip or {}).get("category") or "")
        if not category:
            category = SLIP_DISPLAY_TO_NORMALIZED.get(
                (slip or {}).get("name"),
                str((slip or {}).get("name") or ""))
        base = category
        if base.startswith("singles_basket_"):
            base = "singles_basket"
        if current and base in retired:
            raise ValueError(
                "retired category %s appears on a new board; "
                "booking refused" % category)
        if current and active and base not in active:
            raise ValueError(
                "unknown category %s appears on a new board; "
                "booking refused" % category)
        decorated.append((rank.get(base, len(rank) + index),
                          index, slip))
    return [slip for _rank, _index, slip in sorted(decorated)]


def booking_manifest_for_log(log, date=None, booker=None):
    """Hashed per-slip booking manifest (Q17), shared builder.

    Keyed by stable slip id, booked legs with analysed and bound
    odds, drops with reasons, printed joint, implied, EV and
    1-in-N from bound odds, hashed with no secret key. The hash
    catches edits that left the old hash in place; it is not
    tamper proof."""
    return _require_contract().booking_manifest_for_log(
        log, date=date, booker=booker,
        display_to_category=SLIP_DISPLAY_TO_NORMALIZED)


def _reprice_reason(category, leg, bound_odds):
    """Q17 live reprice judgement for one bound leg: the drop
    reason from slip_contract.reprice_slip, or None to book.
    Contract absent fails closed."""
    if _contract_mod is None:
        return "gate_unavailable"
    out = _contract_mod.reprice_slip(
        category, [leg],
        {str((leg or {}).get("eventId")): bound_odds})
    return out["dropped"][0]["reason"] if out["dropped"] else None


def _canonical_slip_key_by_display(name):
    """A slip name resolved to its normalized (config) key, so DISPLAY
    and NORMALIZED spellings of the same slip compare equal. Unknown
    names pass through unchanged. (F-252 helper; named apart from the
    two-arg _canonical_slip_key(key, internal_by_name) from D-77, which
    shadows this name at module level — _merge_booking_slips must call
    this one-arg form.)"""
    if isinstance(name, str) and name in SLIP_DISPLAY_TO_NORMALIZED:
        return SLIP_DISPLAY_TO_NORMALIZED[name]
    return name


def _merge_booking_slips(existing_slips, new_slips, never_rebook):
    """Merge new booking entries over an existing booking file (F-252).

    A re-booked slip REPLACES its earlier entry — including an entry
    spelled the other way (display vs normalized name), which the old
    exact-key update kept beside the new one. A never_rebook slip
    keeps its existing (early-pass) record verbatim and the new entry
    for it is dropped. Returns a new dict; inputs are untouched.
    ``never_rebook`` is a set of slip names in either spelling.
    """
    merged = dict(existing_slips or {})
    new = dict(new_slips or {})
    never_canon = {_canonical_slip_key_by_display(n) for n in (never_rebook or set())}
    for name in list(new):
        if _canonical_slip_key_by_display(name) in never_canon and any(
                _canonical_slip_key_by_display(k) == _canonical_slip_key_by_display(name)
                for k in merged):
            del new[name]
    new_canon = {_canonical_slip_key_by_display(n) for n in new}
    for key in list(merged):
        if _canonical_slip_key_by_display(key) in new_canon:
            del merged[key]
    merged.update(new)
    return merged

# --- Dice matching (runbook §5, step 2; code on runbook p.4) ---
STOP = set(["fc", "sc", "sk", "ac", "cd", "cf", "club", "de", "do",
            "the", "if", "fk", "pfk", "city", "united", "sportive",
            "sporting", "sports", "cs"])
_SENIOR_RE = re.compile(r"youth|u1[5-9]|u2[0-3]|reserve|women|wom\.|paf",
                        re.IGNORECASE)


def _norm(s):
    import unicodedata
    s = str(s or "")
    s = unicodedata.normalize("NFD", s.lower())
    s = re.sub(r"[\u0300-\u036f]", "", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


def _toks(s):
    return [t for t in _norm(s).split(" ") if t and t not in STOP]


def _dice(a, b):
    A, B = _toks(a), _toks(b)
    if not A or not B:
        return 0.0
    Bs = set(B)
    i = sum(1 for t in A if t in Bs)
    return (2 * i) / (len(A) + len(B))


def _senior(league):
    return not _SENIOR_RE.search(league or "")


def _dice_score(home_want, away_want, home_got, away_got, league_got):
    """Runbook score: dice(home) + dice(away) + (senior ? 0.08 : 0).
    Accept >= 1.2."""
    return (_dice(home_want, home_got) + _dice(away_want, away_got)
            + (0.08 if _senior(league_got) else 0.0))


# --- transport: curl (urllib truncates/drops on this egress path) ---
def _curl_args(url, timeout=10, extra_headers=None):
    args = ["curl", "-s", "-m", str(timeout), "-A", UA_STR,
            "-H", "Accept: application/json",
            "-H", "Origin: https://www.sportybet.com",
            "-H", "Referer: https://www.sportybet.com/ng/"]
    for k, v in (extra_headers or {}).items():
        args += ["-H", f"{k}: {v}"]
    args.append(url)
    return args


# Short read ladder (16 Dec 2026): 3 attempts, no sleep after the
# last one. The old 5 attempts with 5/10/20/40s rate-limit sleeps
# (plus a trailing transport sleep) let one bad event stall the
# whole board for minutes. A read that still fails drops its leg
# as fetch_failed and the one bind-level retry refetches it.
READ_TRANSPORT_SLEEPS = (0.5, 1.5)
READ_RATE_LIMIT_SLEEPS = (3, 8)
# Set by EventFetcher for the run (the booking lock means one run
# at a time): called on every 19411 get_json sees, including the
# ones its own ladder retries, so the bucket slows immediately.
_RATE_LIMIT_HOOK = None


def get_json(url, timeout=None, retries=3):
    """GET via curl. A bizCode 19411 body is a rate-limit rejection
    (F-206): retried on the short ladder above. After `retries`
    attempts the last 19411 response is returned as-is so the
    caller can report fetch_failed:bizCode_19411. The listing is a
    big page and keeps a 25s timeout; event and share reads get
    10s. Callers pass retries only (test stubs pin that shape)."""
    if timeout is None:
        timeout = 25 if "pcUpcomingEvents" in url else 10
    last = None
    last_resp = None
    for attempt in range(retries):
        try:
            out = subprocess.run(_curl_args(url, timeout),
                                 capture_output=True,
                                 timeout=timeout + 10)
            if out.returncode != 0 or not out.stdout:
                raise RuntimeError(
                    f"curl rc={out.returncode}: {out.stderr[:200]!r}")
            resp = json.loads(out.stdout.decode("utf-8"))
        except Exception as e:
            last = e
            if attempt < retries - 1:
                time.sleep(READ_TRANSPORT_SLEEPS[
                    min(attempt, len(READ_TRANSPORT_SLEEPS) - 1)])
            continue
        if isinstance(resp, dict) and resp.get("bizCode") == 19411:
            if _RATE_LIMIT_HOOK is not None:
                _RATE_LIMIT_HOOK()
            last_resp = resp
            if attempt < retries - 1:
                time.sleep(READ_RATE_LIMIT_SLEEPS[
                    min(attempt, len(READ_RATE_LIMIT_SLEEPS) - 1)])
            continue
        return resp
    if last_resp is not None:
        return last_resp
    raise last


class Pacer:
    """Token bucket spacing request starts. acquire() reserves the
    next start slot under a lock, then sleeps outside the lock, so
    workers overlap latency without bursting starts. A 19411
    answer doubles the interval up to the proven-clean cap and
    pushes the next start out by one interval."""

    def __init__(self, interval=EVENT_MIN_INTERVAL,
                 max_interval=EVENT_MAX_INTERVAL,
                 clock=None, sleep=None):
        self.interval = interval
        self.max_interval = max_interval
        # Resolved at construction, not def time, so a stubbed
        # time.sleep in tests still stubs the pacer.
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()
        self._next_start = None

    def acquire(self):
        with self._lock:
            now = self._clock()
            start = now if self._next_start is None else max(
                now, self._next_start)
            self._next_start = start + self.interval
            wait = start - now
        if wait > 0:
            self._sleep(wait)

    def note_rate_limited(self):
        with self._lock:
            self.interval = min(self.interval * 2,
                                self.max_interval)
            now = self._clock()
            self._next_start = max(self._next_start or now,
                                   now + self.interval)


def format_progress(label, done, total, elapsed):
    """One progress line with elapsed and ETA from measured rate."""
    rate = done / elapsed if elapsed > 0 and done else 0.0
    eta = (total - done) / rate if rate > 0 else 0.0
    return (f"{label}: {done}/{total} elapsed {elapsed:.1f}s "
            f"rate {rate:.2f}/s eta {eta:.1f}s")


def _event_url(eid):
    return (EVENT + "?eventId=" + urllib.parse.quote(eid)
            + "&productId=3&_t=" + str(int(time.time() * 1000)))


class EventFetcher:
    """Deduped, singleflight, paced event fetch over a shared
    cache dict (the same event_cache bind_leg reads). One fetch
    per eventId across legs, slips and backfill candidates,
    however many threads ask at once. A prefetch transport error
    is kept aside and raised once by get(), then evicted, so the
    bind fetch-retry is a real refetch. force=True refetches for
    the not-offered recheck. A 19411 answer slows the pacer."""

    def __init__(self, cache, fetch=None, pacer=None,
                 workers=EVENT_FETCH_WORKERS):
        self.cache = cache
        self._fetch = fetch or (
            lambda eid: get_json(_event_url(eid)))
        self.pacer = pacer or Pacer()
        global _RATE_LIMIT_HOOK
        _RATE_LIMIT_HOOK = self.pacer.note_rate_limited
        self.workers = workers
        self._lock = threading.Lock()
        self._inflight = {}
        self._errors = {}

    def _fetch_and_store(self, eid):
        self.pacer.acquire()
        resp = self._fetch(eid)
        if isinstance(resp, dict) and resp.get("bizCode") == 19411:
            self.pacer.note_rate_limited()
        with self._lock:
            self.cache[eid] = resp
            self._errors.pop(eid, None)
        return resp

    def get(self, eid, force=False):
        with self._lock:
            if force:
                self.cache.pop(eid, None)
                self._errors.pop(eid, None)
            elif eid in self.cache:
                return self.cache[eid]
            elif eid in self._errors:
                raise self._errors.pop(eid)
            fut = self._inflight.get(eid)
            owner = fut is None
            if owner:
                fut = concurrent.futures.Future()
                self._inflight[eid] = fut
        if not owner:
            return fut.result()
        try:
            resp = self._fetch_and_store(eid)
        except Exception as e:
            fut.set_exception(e)
            raise
        else:
            fut.set_result(resp)
            return resp
        finally:
            with self._lock:
                self._inflight.pop(eid, None)

    def prefetch(self, eids, label="prefetch", deadline=None,
                 progress=print):
        """Fetch every uncached eventId in `eids` (deduped, order
        kept) with bounded parallelism. `deadline` is a monotonic
        soft budget: events not started by then are skipped and
        counted, and bind fetches them on demand instead. Returns
        {fetched, cached, errors, skipped_budget, elapsed}."""
        seen = []
        for eid in eids or []:
            eid = str(eid or "")
            if eid and eid not in seen:
                seen.append(eid)
        with self._lock:
            todo = [e for e in seen if e not in self.cache]
            cached = len(seen) - len(todo)
        stats = {"fetched": 0, "cached": cached, "errors": 0,
                 "skipped_budget": 0, "elapsed": 0.0}
        if not todo:
            return stats
        t0 = time.monotonic()
        done = [0]
        last_log = [0.0]

        def work(eid):
            if deadline is not None and time.monotonic() > deadline:
                return "skipped"
            try:
                self.get(eid)
                return "fetched"
            except Exception as e:
                # Keep the error for bind to report once as
                # fetch_failed; its retry then refetches for real.
                with self._lock:
                    self._errors.setdefault(eid, e)
                return "error"

        with concurrent.futures.ThreadPoolExecutor(
                max_workers=max(1, self.workers)) as pool:
            futures = [pool.submit(work, e) for e in todo]
            for fut in concurrent.futures.as_completed(futures):
                outcome = fut.result()
                done[0] += 1
                if outcome == "fetched":
                    stats["fetched"] += 1
                elif outcome == "error":
                    stats["errors"] += 1
                else:
                    stats["skipped_budget"] += 1
                elapsed = time.monotonic() - t0
                if (done[0] == len(todo) or done[0] % 10 == 0
                        or elapsed - last_log[0] >= 5.0):
                    last_log[0] = elapsed
                    progress(format_progress(
                        label, done[0], len(todo), elapsed))
        stats["elapsed"] = time.monotonic() - t0
        if stats["skipped_budget"]:
            progress(
                f"{label}: budget reached, "
                f"{stats['skipped_budget']} event(s) left to "
                f"on-demand fetch (no leg drops for budget)")
        return stats


def post_json(url, payload, timeout=60):
    """E3 POST. Retried ONLY on curl exit 6/7 (never reached the
    server), max 3 attempts. Any other failure raises an ambiguity
    error WITHOUT retrying: a failed slip can be re-run, a duplicate
    live code cannot be un-booked."""
    body = json.dumps(payload)
    last = None
    for attempt in range(3):
        try:
            out = subprocess.run(
                ["curl", "-s", "-m", str(timeout), "-X", "POST",
                 "-H", "Content-Type: application/json",
                 "-H", "Origin: https://www.sportybet.com",
                 "-H", "Referer: https://www.sportybet.com/ng/",
                 "-H", "User-Agent: " + UA_STR,
                 "-d", body, url],
                capture_output=True, timeout=timeout + 10)
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                "E3 POST ambiguous: timed out — the share-code request "
                "may have reached the server; NOT retried")
        if out.returncode in (6, 7):
            last = RuntimeError(
                f"E3 POST never reached the server "
                f"(curl rc={out.returncode}); retrying")
            time.sleep(3 * (attempt + 1))
            continue
        if out.returncode != 0 or not out.stdout:
            raise RuntimeError(
                f"E3 POST ambiguous: curl rc={out.returncode} — the "
                "share-code request may have reached the server; NOT retried")
        try:
            return 200, json.loads(out.stdout.decode("utf-8"))
        except Exception:
            raise RuntimeError(
                "E3 POST ambiguous: unparseable response — the "
                "share-code request may have reached the server; NOT retried")
    raise last


# --- listing: fixture -> eventId ---
def _listing_event_fields(ev, league=""):
    """Best-effort home/away/league/eventId/kickoff off one listing row.
    Field names verified live 6 Dec 2026: the listing nests events
    under data.tournaments[].events[]; each event carries eventId,
    homeTeamName, awayTeamName, estimateStartTime (ms), matchStatus,
    and its league is the parent tournament's name."""
    def pick(*names):
        for n in names:
            v = ev.get(n)
            if v not in (None, ""):
                return v
        return ""
    home = pick("homeTeamName", "homeTeam", "home", "homeName")
    away = pick("awayTeamName", "awayTeam", "away", "awayName")
    if not league:
        league = pick("leagueName", "tournamentName", "league",
                      "competitionName")
    eid = pick("eventId", "id", "event_id", "matchId")
    kickoff = pick("estimateStartTime", "startTime", "kickoffTime",
                   "startDate")
    return {"home": str(home), "away": str(away),
            "league": str(league), "eventId": str(eid),
            "kickoff": kickoff}


def fetch_listing():
    """Paginate pcUpcomingEvents to totalNum. Returns
    {eventId: {home, away, league, kickoff}}."""
    listing = {}
    page = 1
    total = None
    while True:
        url = LISTING.format(page=page)
        resp = get_json(url)
        # SportyBet rate limit (bizCode 19411) is transient: retry the
        # same page with backoff instead of aborting the whole booking
        # (full-suite regen e2e hit it on page 4, 11 Dec 2026).
        for attempt in range(2):
            if isinstance(resp, dict) and resp.get("bizCode") == 19411:
                time.sleep(5.0)
                resp = get_json(url)
            else:
                break
        if not isinstance(resp, dict) or resp.get("bizCode") != 10000:
            raise RuntimeError(
                f"listing fetch failed page {page}: "
                f"bizCode={booking_journal.safe_biz_code_label(resp)}")
        data = resp.get("data")
        if not isinstance(data, dict):
            raise RuntimeError(
                f"listing fetch failed page {page}: "
                f"bizCode={booking_journal.safe_biz_code_label(resp)} "
                f"data is not a JSON object")
        # Live shape (verified 6 Dec 2026): data.tournaments[].events[];
        # tolerate a flat data.events[] as well.
        events = []
        tournaments = data.get("tournaments")
        for t in tournaments if isinstance(tournaments, list) else []:
            if not isinstance(t, dict):
                continue
            tname = t.get("name") or ""
            t_events = t.get("events")
            for ev in t_events if isinstance(t_events, list) else []:
                if isinstance(ev, dict):
                    events.append((ev, tname))
        flat_events = data.get("events")
        for ev in flat_events if isinstance(flat_events, list) else []:
            if isinstance(ev, dict):
                events.append((ev, ""))
        if total is None:
            total = data.get("totalNum") or data.get("total") or 0
        for ev, tname in events:
            row = _listing_event_fields(ev, league=tname)
            if row["eventId"]:
                listing[row["eventId"]] = row
        if not events or (total and len(listing) >= total):
            break
        page += 1
        if page > 40:  # safety: ~4,000 events is far past the real total
            break
        time.sleep(LISTING_PACE)
    return listing


def fetch_listing_or_error(fetch, dry_run):
    """(listing, error). Live booking: a listing failure is fatal
    (listing None), never book unverified. Dry run posts nothing,
    so it proceeds on an empty listing and legs bind by slip
    eventId as unlisted (16 Dec 2026: an unparseable listing body
    aborted the regen e2e dry run at the book step)."""
    try:
        return fetch(), None
    except Exception as e:
        return ({}, str(e)) if dry_run else (None, str(e))


def resolve_event_id(leg, listing):
    """The slip leg's eventId is primary; verify it against the
    listing. If absent, fall back to Dice matching on team names
    (accept >= 1.2, kickoff within 12h of the slip's kickoff when
    both are known). Returns (eventId, how, score) where how is
    'slip_id', 'slip_id_unlisted' (id used but not in the listing —
    the E2 fetch will confirm it), 'dice', or (None, 'no_event_id', 0).
    """
    want_id = str(leg.get("eventId") or "")
    if want_id and want_id in listing:
        return want_id, "slip_id", 2.0
    if want_id:
        # Not in the forward listing (e.g. already kicked off, or a
        # late card). The E2 fetch is the real test — use the slip id
        # and let bind fail closed if the event is gone.
        return want_id, "slip_id_unlisted", 2.0
    # No eventId on the leg at all: Dice-match on team names.
    best, best_score = None, 0.0
    for eid, row in listing.items():
        score = _dice_score(leg.get("home", ""), leg.get("away", ""),
                            row["home"], row["away"], row["league"])
        if score > best_score:
            best, best_score = eid, score
    if best is not None and best_score >= 1.2:
        return best, "dice", best_score
    return None, "no_event_id", 0.0


# --- specifier normalisation (NE12; local copy of the verifier's
# specifier_matches — this script is standalone and must not import
# the verifier). Exact string equality wins; otherwise both sides
# reduce to (kind, line) and the lines must be EQUAL — a line never
# matches a different line. ---
_SPEC_KV_RE = re.compile(r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$")
_SPEC_HCP_XY_RE = re.compile(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$")
_SPEC_BARE_RE = re.compile(r"^(-?\d+(?:\.\d+)?)$")
_OVER_UNDER_RE = re.compile(r"^(Over|Under)\s+(-?\d+(?:\.\d+)?)$")
_HCP_PAREN_RE = re.compile(r"^(Home|Away)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*\)$")
_HCP_BARE_RE = re.compile(r"^(Home|Away)\s+([+-]\d+(?:\.\d+)?)$")
_ASIAN_HCP_DESC_RE = re.compile(r"Asian Handicap\s+([+-]?\d+(?:\.\d+)?)")
_TOTAL_DESC_RE = re.compile(r"(?:Over|Under)\s+(-?\d+(?:\.\d+)?)")


def _parse_specifier_line(specifier):
    if specifier is None:
        return None, None
    text = str(specifier).strip()
    if not text:
        return None, None
    m = _SPEC_HCP_XY_RE.match(text)
    if m:
        # 3-way dialect hcp=X:Y: home starts X, away Y, so the
        # home-signed line is X-Y (hcp=0:1 == hcp=-1, 15 Dec).
        return "hcp", float(int(m.group(1)) - int(m.group(2)))
    m = _SPEC_KV_RE.match(text)
    if m:
        return ("total" if m.group(1) in ("total", "line") else "hcp",
                float(m.group(2)))
    m = _SPEC_BARE_RE.match(text)
    if m:
        return "total", float(m.group(1))
    return None, None


def _entry_line(market, outcome_desc=None):
    market = market or {}
    spec = market.get("specifier")
    if spec is not None and str(spec).strip() != "":
        kind, line = _parse_specifier_line(spec)
        if kind is not None:
            return kind, line
        return None, None
    outcomes = market.get("outcomes") or []
    descs = [o.get("desc") for o in outcomes
             if isinstance(o, dict) and isinstance(o.get("desc"), str)]

    def _from_desc(text):
        text = str(text).strip()
        m = re.match(r"^(Home|Draw|Away)\s*\(\s*(\d+)\s*:\s*(\d+)\s*\)$", text)
        if m:
            return "hcp", float(int(m.group(2)) - int(m.group(3)))
        m = _OVER_UNDER_RE.match(text)
        if m:
            return "total", float(m.group(2))
        m = _HCP_PAREN_RE.match(text)
        if m:
            value = float(m.group(2))
            return "hcp", value if m.group(1) == "Home" else -value
        m = _HCP_BARE_RE.match(text)
        if m:
            value = float(m.group(2))
            return "hcp", value if m.group(1) == "Home" else -value
        return None, None

    if outcome_desc is not None and outcome_desc in descs:
        kind, line = _from_desc(outcome_desc)
        if kind is not None:
            return kind, line
    if descs:
        parsed = {_from_desc(d) for d in descs}
        parsed.discard((None, None))
        if len(parsed) == 1:
            return parsed.pop()
        if parsed:
            return None, None
    for text in (market.get("desc"), market.get("name")):
        if not text:
            continue
        m = _ASIAN_HCP_DESC_RE.search(str(text))
        if m:
            return "hcp", float(m.group(1))
        m = _TOTAL_DESC_RE.search(str(text))
        if m:
            return "total", float(m.group(1))
    return None, None


def _specifier_matches(want, market, outcome_desc=None):
    market = market or {}
    entry_spec = market.get("specifier")
    if entry_spec is not None and str(entry_spec).strip() != "":
        if str(entry_spec) == str(want):
            return True
    want_kind, want_line = _parse_specifier_line(want)
    if want_kind is None:
        if want is None or str(want).strip() == "":
            return True
        return False
    entry_kind, entry_line = _entry_line(market, outcome_desc)
    if entry_kind is None:
        return False
    return entry_kind == want_kind and abs(entry_line - want_line) < 1e-9


# --- binding: slip leg -> live selection (by marketId) ---
def kickoff_check(leg, data, now=None):
    """(ok, reason, audit). Uses the live estimateStartTime; falls
    back to the slip's kickoff_wat when the live value is absent.

    F-351: the audit always records the live estimateStartTime (ms
    and ISO) beside the analysed kickoff, so a buffer drop whose
    live start differs from the verdict kickoff (Al Nassr, 12 Dec)
    is reconcilable from the journal alone."""
    est = (data or {}).get("estimateStartTime")
    kickoff = None
    est_ms = None
    if est:
        try:
            est_ms = int(est if est > 1e12 else est * 1000)
            kickoff = datetime.fromtimestamp(est_ms / 1000,
                                             tz=timezone.utc)
        except Exception:
            kickoff = None
            est_ms = None
    audit = {
        "live_estimate_start_time_ms": est_ms,
        "live_estimate_start_time": (kickoff.isoformat()
                                     if kickoff is not None else None),
        "analysed_kickoff_wat": leg.get("kickoff_wat"),
        "kickoff_buffer_min": KICKOFF_BUFFER_MIN,
    }
    if kickoff is None and leg.get("kickoff_wat"):
        try:
            kickoff = datetime.fromisoformat(
                str(leg["kickoff_wat"]).replace("Z", "+00:00"))
        except Exception:
            kickoff = None
    if kickoff is None:
        return True, None, audit  # no kickoff known: fail open
    now = now or datetime.now(timezone.utc)
    if kickoff.tzinfo is None:
        # Naive kickoff_wat is WAT (UTC+1), never UTC: reading
        # it as UTC lets a leg book inside the buffer.
        kickoff = kickoff.replace(
            tzinfo=timezone(timedelta(hours=1)))
    audit["minutes_to_kickoff"] = round(
        (kickoff - now).total_seconds() / 60.0, 2)
    if (kickoff - now).total_seconds() < KICKOFF_BUFFER_MIN * 60:
        return False, "kickoff_too_close", audit
    return True, None, audit


def _kickoff_ok(leg, data, now=None):
    ok, reason, _audit = kickoff_check(leg, data, now=now)
    return ok, reason


def bind_with_not_offered_recheck(leg, binder):
    """Bind one leg; a BOOK_AS_NOT_OFFERED result is re-checked
    ONCE (fresh fetch in the caller's binder) before the leg drops.

    F-351 (Meknes, 12 Dec): the main bind said not-offered and the
    same market bound minutes later in another slip -- a transient
    inventory miss must not evaporate a leg. Exact bookAs only on
    both attempts; no name fallback, ever."""
    sel, reason, audit = binder(leg)
    audit = dict(audit or {})
    if sel is None and reason == "BOOK_AS_NOT_OFFERED":
        audit["not_offered_rechecked"] = True
        audit["not_offered_first_reason"] = reason
        sel2, reason2, audit2 = binder(leg)
        audit.update(audit2 or {})
        audit["not_offered_rechecked"] = True
        audit["not_offered_first_reason"] = reason
        return sel2, reason2, audit
    return sel, reason, audit


def _drop_audit(audit):
    """Audit fields every unmatched drop record carries (slice D
    review): the kickoff evidence behind the reason, so the
    checklist exemption can verify it instead of trusting the
    reason string. Absent values stay None, never invented."""
    audit = audit or {}
    return {"minutes_to_kickoff": audit.get("minutes_to_kickoff"),
            "kickoff_buffer_min": audit.get("kickoff_buffer_min"),
            "match_status": audit.get("match_status"),
            "not_offered_first_reason":
                audit.get("not_offered_first_reason")}


def _drop_tuple_key(drop):
    return (str(drop.get("eventId") or ""),
            str(drop.get("market_id") or drop.get("bound_market_id")
                or drop.get("market") or ""),
            str(drop.get("specifier") or drop.get("bound_specifier")
                or ""),
            str(drop.get("outcome") or drop.get("bound_outcome") or ""))


def drop_summary(drops):
    """Drop counts that reconcile (F-351): unique leg tuples,
    instances (a tuple dropped from 5 slips is 5 instances), and
    fixtures -- never one number standing for all three (the
    12 Dec delivery said 28 unique; truth was 29/46/24, the
    mint-time drop omitted)."""
    drops = [d for d in (drops or []) if isinstance(d, dict)]
    by_reason = {}
    for d in drops:
        reason = str(d.get("reason") or "unknown")
        by_reason[reason] = by_reason.get(reason, 0) + 1
    return {
        "unique_tuples": len({_drop_tuple_key(d) for d in drops}),
        "instances": len(drops),
        "fixtures": len({str(d.get("eventId") or "") for d in drops
                         if d.get("eventId")}),
        "mint_instances": sum(1 for d in drops
                              if d.get("stage") == "mint"),
        "by_reason": dict(sorted(by_reason.items())),
    }


def _is_halves_leg(leg):
    if _slip_builder_mod is not None:
        try:
            return _slip_builder_mod._is_halves_leg(leg)
        except Exception:
            pass
    if leg.get("market_family") in ("halves", "both_halves",
                                    "second_half_goals"):
        return True
    market = str(leg.get("market") or "")
    return "Half" in market or "Halves" in market


def _penalty_rank_key(leg):
    if _slip_builder_mod is not None:
        try:
            return _slip_builder_mod.cplus_rank_key(leg)
        except Exception:
            pass
    penalty = leg.get("ranking_penalty_pts")
    if not isinstance(penalty, (int, float)):
        penalty = 25.0 * len(leg.get("gate_labels") or [])
    edge = leg.get("value_edge")
    return (float(penalty), -(float(edge) if isinstance(
        edge, (int, float)) else 0.0),
        str(leg.get("kickoff_wat") or ""), str(leg.get("eventId") or ""))


def _leg_kickoff_dt(leg):
    raw = leg.get("kickoff_wat") or leg.get("_kickoff_wat")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except Exception:
        return None
    # Naive kickoff_wat is WAT (UTC+1), pinned convention.
    return dt if dt.tzinfo else dt.replace(
        tzinfo=timezone(timedelta(hours=1)))


_TIER1_BAND_CATEGORIES = frozenset(
    ("three_odds", "three_odds_enhanced"))


def _num_or_none(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _tier1_probability_pct(leg):
    """Model probability for the exact Over 1.5 leg, in percent.

    p_model_pct is the Tier 1 field. Callers first prove the leg
    is exact Over 1.5, so raw_prob then describes that same leg.
    A missing probability returns None and fails closed.
    """
    for key in ("p_model_pct", "raw_prob"):
        value = _num_or_none((leg or {}).get(key))
        if value is not None and 0.0 < value <= 100.0:
            return value
    return None


def _is_exact_tier1_over15(leg):
    leg = leg or {}
    book_as = leg.get("bookAs") or {}
    market = str(leg.get("market") or
                 book_as.get("market_name") or "").strip()
    specifier = str(leg.get("specifier") or
                    book_as.get("specifier") or "").strip()
    outcome = str(leg.get("outcome") or
                  book_as.get("selection_desc") or "").strip()
    market_id = str(leg.get("market_id") or
                    book_as.get("market_id") or "").strip()
    return (market == "Over/Under" and specifier == "total=1.5"
            and outcome == "Over 1.5"
            and market_id in ("", "18"))


def _tier1_fifth_rules(category, cfg, want_legs, max_legs,
                       floor, ceiling):
    """Rules for the one lawful growth past builder count.

    A built four-leg Tier 1 band slip may take a fifth leg at
    booking when bound prices drift below the floor. The category
    cap is five. Every other slip keeps the builder-count cap.
    """
    if want_legs != 4 or not max_legs or max_legs < 5:
        return None
    if _parity_mod is not None:
        norm = _parity_mod.normalize_category(category)
    else:
        norm = str(category or "").strip().lower().replace(" ", "_")
    if norm not in _TIER1_BAND_CATEGORIES:
        return None
    build = {}
    for cat in (cfg or {}).get("categories") or []:
        if not isinstance(cat, dict):
            continue
        name = cat.get("name")
        if _parity_mod is not None:
            name = _parity_mod.normalize_category(name)
        if name == norm:
            build = cat.get("build") or {}
            break
    rule_floor = _num_or_none(build.get("product_floor"))
    if rule_floor is None:
        rule_floor = _num_or_none(build.get("target"))
    rule_ceiling = _num_or_none(build.get("ceiling"))
    if rule_floor is None:
        rule_floor = 3.0
    if rule_ceiling is None:
        rule_ceiling = 4.0
    if _num_or_none(floor) != rule_floor or \
            _num_or_none(ceiling) != rule_ceiling:
        return None
    fifth_min = _num_or_none(build.get("fifth_min"))
    joint_floor = _num_or_none(build.get("joint_floor"))
    return {
        "category": norm,
        "floor": rule_floor,
        "ceiling": rule_ceiling,
        "fifth_min": 70.0 if fifth_min is None else fifth_min,
        "joint_floor": 0.25 if joint_floor is None else joint_floor,
    }


def _tier1_fifth_rejection(rules, current_legs, cand, total_before,
                           candidate_odds):
    """Named reason a prospective fifth leg is unlawful, or None."""
    if rules is None or len(current_legs) != 4:
        return None
    if total_before >= rules["floor"]:
        return "fifth_not_needed"
    if not _is_exact_tier1_over15(cand) or any(
            not _is_exact_tier1_over15(leg)
            for leg, _sel in current_legs):
        return "fifth_definition"
    probabilities = [_tier1_probability_pct(leg)
                     for leg, _sel in current_legs]
    candidate_p = _tier1_probability_pct(cand)
    if candidate_p is None or candidate_p < rules["fifth_min"]:
        return "fifth_probability_floor"
    if any(p is None or p < rules["fifth_min"]
           for p in probabilities):
        # The optimizer's five-leg rule judges the weakest leg,
        # not only the added one. Binding a fifth the gate must
        # remove would waste the one lawful repair.
        return "fifth_probability_floor"
    joint = candidate_p / 100.0
    for p in probabilities:
        joint *= p / 100.0
    if joint < rules["joint_floor"]:
        return "fifth_joint_floor"
    odds = _num_or_none(candidate_odds)
    if odds is None or odds <= 1.0:
        return "fifth_band_miss"
    combined = total_before * odds
    if combined < rules["floor"] or combined >= rules["ceiling"]:
        return "fifth_band_miss"
    return None


def refill_slip(current, pool, binder, *, want_legs, max_legs,
                floor=None, ceiling=None, halves_exempt=False,
                rank_mode="cplus", now=None, exclude_event_ids=None,
                buffer_min=KICKOFF_BUFFER_MIN, leg_ok=None,
                category=None, cfg=None):
    """Refill one slip after booking drops (F-351 P0).

    current: [(leg, selection)] already bound. pool: candidate legs
    (penalty-ranked here; Tier 1 by c_hat). binder(leg) ->
    (selection|None, reason, audit) -- mocked in tests, the exact-
    bookAs Nigeria share-code binder in production. Iterates
    bind -> drop -> backfill until the slip is full (want_legs, or
    the band floor for odds-target slips), the leg cap binds, or
    the pool exhausts. Backfill replaces dropped legs only: the
    final count never exceeds want_legs (the requested count), so a
    band shortfall renames the slip instead of growing it past what
    was built (14 Dec 2026: three slips booked requested+1). One
    narrow exception: a built four-leg Tier 1 band slip whose bound
    prices drift below the 3.00 floor may add the category's lawful
    fifth exact Over 1.5 leg, subject to the fifth probability,
    joint floor, band ceiling, definition and kickoff buffer. On
    24 Dec 2026 four legs drifted from 3.026 to 2.96 and the old
    builder-count cap made that lawful fifth impossible.
    leg_ok, when given, is the slip-definition predicate -- a
    candidate outside the definition is never backfilled in.
    Respects the kickoff buffer, band ceiling
    (exclusive; a breaching candidate is skipped for a later leg
    that fits), halves <= 35% (unless exempt by definition),
    dedup and one-leg-per-fixture. C-plus labels rank, never block.
    Returns {legs, added, drops, candidates_dropped, shortfall,
    total_odds}; shortfall is explicit text when full/band was not
    reached, else None. Current legs are rejudged at their bound
    price first (Option A fences): a fence-failing current leg
    drops at stage bind and backfills, never rides through. Every
    other entry in drops is a backfill CANDIDATE that was tried
    and dropped before it could be added (bind failure, kickoff
    buffer, band ceiling, mint recheck), so candidates_dropped
    counts candidate drops only and none of them is counted in
    requested or in added (F-362)."""
    legs = list(current or [])
    fifth_rules = _tier1_fifth_rules(
        category, cfg, want_legs, max_legs, floor, ceiling)
    if want_legs:
        max_legs = 5 if fifth_rules else min(max_legs, want_legs)
    added, drops = [], []
    cap_blocked_candidates = 0
    _dropped_current_ids = set()
    if category is not None:
        _kept_current = []
        for _leg, _sel in legs:
            _bound = (_sel.get("odds", _sel.get("bound_odds"))
                      if isinstance(_sel, dict) else None)
            _reason = _reprice_reason(category, _leg, _bound)
            if _reason is None:
                _kept_current.append((_leg, _sel))
                continue
            _drift, _analysed, _bo = _parity_mod.bind_drift(
                _leg, _bound)
            drops.append({
                "eventId": _leg.get("eventId"),
                "match": f"{_leg.get('home')} v {_leg.get('away')}",
                "market": _leg.get("market"),
                "outcome": _leg.get("outcome"),
                "market_id": _leg.get("market_id"),
                "specifier": _leg.get("specifier"),
                "reason": _reason, "stage": "bind",
                "analysed_odds": _analysed, "bound_odds": _bo,
                "drift_pct": (round(_drift * 100.0, 1)
                              if _drift is not None else None),
                "admission_reasons": _parity_mod
                .admission_reasons(category, _leg, odds=_bound),
                "lb_ev": _leg.get("lb_ev")})
            _dropped_current_ids.add(
                str(_leg.get("eventId") or ""))
        legs = _kept_current
    now = now or datetime.now(timezone.utc)

    def total():
        prod = 1.0
        for _leg, sel in legs:
            prod *= float(sel["odds"])
        return prod

    def satisfied():
        if floor is not None:
            return bool(legs) and total() >= floor
        return len(legs) >= want_legs

    if rank_mode == "calibrated_p":
        ranked = sorted(
            pool or [],
            key=lambda l: (-(l.get("c_hat") if isinstance(
                l.get("c_hat"), (int, float)) else
                l.get("confidence") or 0),
                _penalty_rank_key(l)))
    else:
        ranked = sorted(pool or [], key=_penalty_rank_key)
    # F-354: original bind drops are never re-tried from the pool;
    # re-trying recorded the same drop twice (bind + backfill) and
    # broke drop reconciliation on 13 Dec NONSENIOR.
    seen_events = {str(l.get("eventId") or "") for l, _ in legs}
    seen_events |= _dropped_current_ids
    seen_events |= {str(e) for e in (exclude_event_ids or set())}
    seen_keys = {_leg_key(l) for l, _ in legs}
    for cand in ranked:
        if satisfied() or len(legs) >= max_legs:
            break
        eid = str(cand.get("eventId") or "")
        if not eid or eid in seen_events or _leg_key(cand) in seen_keys:
            continue
        if str(cand.get("outcome") or "").strip().lower().startswith(
                "under"):
            continue
        if leg_ok is not None and not leg_ok(cand):
            continue  # outside the slip definition; never backfill
        if _parity_mod is not None and category is not None:
            if _parity_mod.parity_required(cand) \
                    and not (cand.get("parity") or {}).get("ok"):
                drops.append({
                    "eventId": eid, "match": f"{cand.get('home')} v "
                    f"{cand.get('away')}", "market": cand.get("market"),
                    "outcome": cand.get("outcome"),
                    "market_id": cand.get("market_id"),
                    "specifier": cand.get("specifier"),
                    "reason": "parity_fail", "stage": "backfill"})
                seen_events.add(eid)
                continue
            _parity_mod.ensure_lb_fields(cand)
            if not _parity_mod.shippable_proof_ok(cand):
                drops.append({
                    "eventId": eid, "match": f"{cand.get('home')} v "
                    f"{cand.get('away')}", "market": cand.get("market"),
                    "outcome": cand.get("outcome"),
                    "market_id": cand.get("market_id"),
                    "specifier": cand.get("specifier"),
                    "reason": "parity_fail", "stage": "backfill"})
                seen_events.add(eid)
                continue
            if not _parity_mod.slip_admission_ok(category, cand):
                _reasons = _parity_mod.admission_reasons(
                    category, cand)
                _reason = ("coherence_quarantine"
                           if "coherence_quarantine" in _reasons
                           else "lottery_fence"
                           if _parity_mod.normalize_category(
                               category) == "lottery_ticket"
                           else "negative_lb_ev")
                drops.append({
                    "eventId": eid, "match": f"{cand.get('home')} v "
                    f"{cand.get('away')}", "market": cand.get("market"),
                    "outcome": cand.get("outcome"),
                    "market_id": cand.get("market_id"),
                    "specifier": cand.get("specifier"),
                    "reason": _reason, "stage": "backfill",
                    "admission_reasons": _reasons,
                    "analysed_odds": cand.get("odds"),
                    "lb_ev": cand.get("lb_ev")})
                seen_events.add(eid)
                continue
        ko = _leg_kickoff_dt(cand)
        if ko is not None and (ko - now).total_seconds() \
                < buffer_min * 60:
            drops.append({
                "eventId": eid, "match": f"{cand.get('home')} v "
                f"{cand.get('away')}", "market": cand.get("market"),
                "outcome": cand.get("outcome"),
                "market_id": cand.get("market_id"),
                "specifier": cand.get("specifier"),
                "reason": "kickoff_too_close", "stage": "backfill",
                "analysed_kickoff_wat": cand.get("kickoff_wat"),
                "live_estimate_start_time": None,
                "live_estimate_start_time_ms": None,
                "not_offered_rechecked": False,
                "minutes_to_kickoff": round(
                    (ko - now).total_seconds() / 60.0, 2),
                "kickoff_buffer_min": buffer_min,
                "match_status": None,
                "not_offered_first_reason": None})
            seen_events.add(eid)
            continue
        if not halves_exempt and _is_halves_leg(cand):
            halves = sum(1 for l, _ in legs if _is_halves_leg(l))
            if (halves + 1) / (len(legs) + 1) > 0.35:
                continue  # try a later non-halves leg
        if category is not None and _slip_gate_mod is not None:
            # Family/handicap caps bind refill itself, not only
            # the post-backfill gate: the mint-time refill runs
            # AFTER that gate, so a cap-blind refill minted
            # 40%-handicap slips the gate had just passed
            # (slice B, 16 Dec 2026). A cap-breaking candidate
            # is skipped for a later leg, like the halves cap.
            sg = _slip_gate_mod
            prospective = len(legs) + 1
            fam = sg._family_name(cand)
            fam_n = sum(1 for l, _ in legs
                        if sg._family_name(l) == fam) + 1
            if any(f in ("*", fam) and fam_n >
                   sg._max_capped_legs(prospective, cap)
                   for f, cap in
                   sg.family_cap_for(category, cfg).items()):
                # Named in the shortfall, never a silent skip:
                # 23 Dec 2026 Long/Lottery shortfalls said only
                # pool exhausted while caps blocked the pool.
                cap_blocked_candidates += 1
                continue
            if sg._norm(category) != "lottery_ticket" and \
                    sg._is_handicap(cand):
                h_n = sum(1 for l, _ in legs
                          if sg._is_handicap(l)) + 1
                if h_n > sg._max_capped_legs(
                        prospective, sg.handicap_cap_for(cfg)):
                    cap_blocked_candidates += 1
                    continue
        est_odds = cand.get("odds")
        if fifth_rules is not None and len(legs) == 4:
            rejection = _tier1_fifth_rejection(
                fifth_rules, legs, cand, total(), est_odds)
            # Analysed odds below the floor may still bind higher.
            # Probability, joint and definition failures are final;
            # a band miss is judged again at bound odds below.
            est = _num_or_none(est_odds)
            if rejection and not (
                    rejection == "fifth_band_miss" and est is not None
                    and total() * est < fifth_rules["floor"]):
                drops.append({
                    "eventId": eid,
                    "match": f"{cand.get('home')} v {cand.get('away')}",
                    "market": cand.get("market"),
                    "outcome": cand.get("outcome"),
                    "market_id": cand.get("market_id"),
                    "specifier": cand.get("specifier"),
                    "reason": rejection, "stage": "backfill",
                    "analysed_odds": cand.get("odds"),
                    "p_model_pct": _tier1_probability_pct(cand)})
                seen_events.add(eid)
                continue
        if ceiling is not None and isinstance(est_odds, (int, float)) \
                and legs and total() * float(est_odds) >= ceiling:
            continue  # band ceiling: try a later leg that fits
        sel, reason, audit = binder(cand)
        audit = audit or {}
        if sel is None:
            drops.append({
                "eventId": eid, "match": f"{cand.get('home')} v "
                f"{cand.get('away')}", "market": cand.get("market"),
                "outcome": cand.get("outcome"),
                "market_id": cand.get("market_id"),
                "specifier": cand.get("specifier"),
                "reason": reason, "stage": "backfill",
                "analysed_kickoff_wat": cand.get("kickoff_wat"),
                "live_estimate_start_time":
                    audit.get("live_estimate_start_time"),
                "live_estimate_start_time_ms":
                    audit.get("live_estimate_start_time_ms"),
                "not_offered_rechecked":
                    bool(audit.get("not_offered_rechecked")),
                **_drop_audit(audit)})
            seen_events.add(eid)
            seen_keys.add(_leg_key(cand))
            continue
        if category is not None and _parity_mod is not None:
            # Judge first, reprice stamps after. Repricing lb_ev
            # and ev_value at the bound odds before judgement made
            # the release gate read bound numbers against the
            # analysed price: a drift drop read as quarantined
            # and below the clean floor, never bind_drift, and a
            # kept leg could fail on its own bound EV. The gate
            # judges the analysed leg; bound fences judge the
            # bound price inside reprice_slip (Q17).
            _drift, _analysed, _bound = _parity_mod.bind_drift(
                cand, float(sel["odds"]))
            _reason = _reprice_reason(
                category, cand, float(sel["odds"]))
            if _reason is None:
                _parity_mod.ensure_lb_fields(
                    cand, odds=float(sel["odds"]))
                if isinstance(cand.get("parity"), dict):
                    cand["parity"]["bound_odds"] = float(sel["odds"])
                    cand["parity"]["lb_ev"] = cand.get("lb_ev")
                    cand["parity"]["repriced"] = True
            if _reason is not None:
                _reasons = _parity_mod.admission_reasons(
                    category, cand, odds=float(sel["odds"]))
                drops.append({
                    "eventId": eid, "match": f"{cand.get('home')} v "
                    f"{cand.get('away')}", "market": cand.get("market"),
                    "outcome": cand.get("outcome"),
                    "market_id": cand.get("market_id"),
                    "specifier": cand.get("specifier"),
                    "reason": _reason,
                    "stage": "backfill", "live_odds": sel["odds"],
                    "analysed_odds": _analysed,
                    "bound_odds": _bound,
                    "drift_pct": (round(_drift * 100.0, 1)
                                  if _drift is not None else None),
                    "admission_reasons": _reasons,
                    "lb_ev": cand.get("lb_ev")})
                seen_events.add(eid)
                continue
        elif category is not None:
            # Fence modules absent: fail closed, never book blind.
            drops.append({
                "eventId": eid, "match": f"{cand.get('home')} v "
                f"{cand.get('away')}", "market": cand.get("market"),
                "outcome": cand.get("outcome"),
                "market_id": cand.get("market_id"),
                "specifier": cand.get("specifier"),
                "reason": "gate_unavailable", "stage": "backfill",
                "live_odds": sel["odds"]})
            seen_events.add(eid)
            continue
        if ceiling is not None and legs \
                and total() * float(sel["odds"]) >= ceiling:
            drops.append({
                "eventId": eid, "match": f"{cand.get('home')} v "
                f"{cand.get('away')}", "market": cand.get("market"),
                "outcome": cand.get("outcome"),
                "market_id": cand.get("market_id"),
                "specifier": cand.get("specifier"),
                "reason": "band_ceiling", "stage": "backfill",
                "live_odds": sel["odds"]})
            seen_events.add(eid)
            continue
        if fifth_rules is not None and len(legs) == 4:
            rejection = _tier1_fifth_rejection(
                fifth_rules, legs, cand, total(), sel["odds"])
            if rejection:
                drops.append({
                    "eventId": eid,
                    "match": f"{cand.get('home')} v {cand.get('away')}",
                    "market": cand.get("market"),
                    "outcome": cand.get("outcome"),
                    "market_id": cand.get("market_id"),
                    "specifier": cand.get("specifier"),
                    "reason": rejection, "stage": "backfill",
                    "live_odds": sel["odds"],
                    "p_model_pct": _tier1_probability_pct(cand)})
                seen_events.add(eid)
                continue
        ok, mint_reason = kickoff_recheck(sel, now=now)
        if not ok:
            drops.append({
                "eventId": eid, "match": sel.get("_match"),
                "market": sel.get("_market"),
                "outcome": sel.get("_outcome"),
                "market_id": sel.get("_market_id"),
                "specifier": sel.get("specifier"),
                "reason": mint_reason, "stage": "mint",
                "analysed_kickoff_wat": cand.get("kickoff_wat"),
                "live_estimate_start_time":
                    sel.get("_live_estimate_start_time")
                    or audit.get("live_estimate_start_time"),
                "live_estimate_start_time_ms":
                    sel.get("_live_estimate_start_time_ms")
                    or audit.get("live_estimate_start_time_ms"),
                "not_offered_rechecked": bool(
                    audit.get("not_offered_rechecked")),
                "minutes_to_kickoff":
                    sel.get("_minutes_to_kickoff")
                    if sel.get("_minutes_to_kickoff") is not None
                    else audit.get("minutes_to_kickoff"),
                "kickoff_buffer_min":
                    sel.get("_kickoff_buffer_min")
                    or audit.get("kickoff_buffer_min"),
                "match_status": sel.get("_match_status")
                    or audit.get("match_status"),
                "not_offered_first_reason":
                    audit.get("not_offered_first_reason")})
            seen_events.add(eid)
            continue
        legs.append((cand, sel))
        added.append(cand)
        seen_events.add(eid)
        seen_keys.add(_leg_key(cand))
    # Rank order is the presentation contract (slip-build): a
    # backfill leg appended at the end broke rank verification on
    # 9 slips (16 Dec). Sort the final pairs by the category key.
    if category is not None and _slip_builder_mod is not None:
        _cat = next((c for c in (cfg or {}).get("categories") or []
                     if _parity_mod is not None and
                     _parity_mod.normalize_category(c.get("name"))
                     == _parity_mod.normalize_category(category)
                     or c.get("name") == category), None)
        legs = sorted(legs, key=lambda p: _slip_builder_mod
                      .category_rank_key(_cat, p[0]))
    shortfall = None
    if floor is not None and not satisfied():
        shortfall = (
            f"shortfall: combined odds {total():.2f} below the "
            f"{floor:g} floor after backfill ({len(legs)} leg(s), "
            f"leg cap {max_legs}): pool exhausted, band ceiling, "
            f"or no lawful backfill leg; renamed to achieved odds, "
            f"never padded")
    elif floor is None and len(legs) < want_legs:
        shortfall = (
            f"shortfall: {len(legs)} of {want_legs} legs after "
            f"backfill — pool exhausted"
            + (f", {cap_blocked_candidates} cap-blocked "
               f"candidate(s) skipped"
               if cap_blocked_candidates else "")
            + "; ships short, never padded")
    if shortfall and floor is not None and cap_blocked_candidates:
        shortfall += (f"; {cap_blocked_candidates} cap-blocked "
                      f"candidate(s) skipped")
    return {"legs": legs, "added": added, "drops": drops,
            "candidates_dropped": sum(
                1 for d in drops if d.get("stage") != "bind"),
            "cap_blocked_candidates": cap_blocked_candidates,
            "shortfall": shortfall,
            "total_odds": round(total(), 2) if legs else None}


HALVES_EXEMPT_CATEGORIES = ("lottery_ticket", "halves_10", "overnight",
                            "xg_10", "corners_10", "match_result_10",
                            "goal_rush", "clean_sheet")


def backfill_leg_record(leg):
    """One backfilled leg as recorded in booking/codes entries, so
    the checklist can triple-check it like an original slip leg."""
    return {k: leg.get(k) for k in (
        "eventId", "home", "away", "market", "market_family",
        "market_id", "specifier", "outcome", "odds", "kickoff_wat",
        "ranking_penalty_pts", "combined_score_labelled",
        "sourced_from", "c_hat", "confidence",
        "confidence_calibrated", "ev_value", "lb_ev",
        # Push fields ride along: the clean floor is push-corrected
        # (lb_ev + p_push >= -0.218), so a record without p_push
        # reads below-floor even when the leg was admitted on the
        # corrected basis (16 Dec hundred_odds -0.4225 + 0.2706).
        "p_push", "p_push_pct", "p_draw", "implied_prob",
        "lb_chance", "evidence_verdict", "parity")}



def booked_leg_records(chunk):
    """Audit records for bound selections, verified or not.

    An unverified alias-only code still booked real legs; leaving
    booked_legs empty made slip-merge and book-verify read the
    Lottery ticket as zero legs and recomputed odds 1.0 on
    24 Dec 2026. The audit trail rides every coded entry.
    """
    return [booked_leg_record(s) for s in chunk or []]

def exact_legs_for(category, cfg):
    """Fixed leg count for a category, or None.

    Steady 2 is exactly 2 legs (B1, 18 Dec 2026: it booked 3 legs
    at 2.44 odds because the config allowed 3 to 5). The count
    lives in slips_config build.exact_legs so the builder and the
    booker read one contract; the booker enforces it again here
    so a stale builder can never mint past it."""
    for cat in (cfg or {}).get("categories") or []:
        if cat.get("name") == category:
            exact = (cat.get("build") or {}).get("exact_legs")
            if isinstance(exact, int) and not isinstance(exact, bool) \
                    and exact > 0:
                return exact
            return None
    return None


def enforce_exact_legs(name, category, pairs, cfg):
    """Trim bound pairs to the category exact leg count.

    Excess legs are ledger drops (reason exact_legs_cap), never
    silently minted and never silently vanished. Returns
    (kept_pairs, drops)."""
    exact = exact_legs_for(category, cfg)
    pairs = list(pairs or [])
    if exact is None or len(pairs) <= exact:
        return pairs, []
    drops = []
    for leg, _sel in pairs[exact:]:
        drops.append({
            "eventId": leg.get("eventId"),
            "match": f"{leg.get('home')} v {leg.get('away')}",
            "market": leg.get("market"),
            "outcome": leg.get("outcome"),
            "market_id": leg.get("market_id"),
            "specifier": leg.get("specifier"),
            "reason": "exact_legs_cap", "stage": "pre_mint",
            "slip": name,
            "analysed_kickoff_wat": leg.get("kickoff_wat")})
    return pairs[:exact], drops


def achieved_odds(booked_legs):
    """Combined odds recomputed from booked legs only.

    Stored totals (journal, early pass, pre-drop combined odds)
    are never trusted for the achieved figure: a dropped leg
    must not inflate the name or the table. None when any booked
    leg has no usable bound odds, so callers say so plainly."""
    legs = list(booked_legs or [])
    if not legs:
        return None
    total = 1.0
    for leg in legs:
        odds = None
        if isinstance(leg, dict):
            odds = leg.get("bound_odds", leg.get("odds"))
        if not isinstance(odds, (int, float)) \
                or isinstance(odds, bool) or odds <= 0:
            return None
        total *= float(odds)
    return round(total, 2)


_COUNTED_DROP_STAGES = ("bind", "post_backfill_gate", "mint",
                        "pre_mint")


def dropped_leg_ledger(unmatched):
    """Slim dropped-leg ledger for codes/report data.

    Every dropped leg with its reason and stage, plus whether it
    counts against the requested leg count. Backfill candidates
    that were tried and dropped do not count: they were never in
    the requested slip."""
    out = []
    for drop in unmatched or []:
        if not isinstance(drop, dict):
            continue
        out.append({
            "eventId": drop.get("eventId"),
            "match": drop.get("match"),
            "market": drop.get("market"),
            "outcome": drop.get("outcome"),
            "market_id": drop.get("market_id"),
            "specifier": drop.get("specifier"),
            "reason": drop.get("reason"),
            "stage": drop.get("stage"),
            "slip": drop.get("slip"),
            "counts_against_requested":
                drop.get("stage") in _COUNTED_DROP_STAGES
                and drop.get("reason") != "exact_legs_cap"})
    return out


def stamp_booking_integrity(entry, display_name=None):
    """Stamp requested vs booked, achieved odds and the drop
    ledger onto one booking entry, in place.

    totalOdds is overwritten by the product of the booked legs
    whenever that product is computable. Title and display_name
    are the same string, so the report heading and the codes
    table can never disagree. A short slip always carries an
    explicit shortfall."""
    if display_name:
        entry["display_name"] = display_name
    entry["title"] = entry.get("display_name") or entry.get("title")
    requested = entry.get("requested")
    entry["requested_legs"] = requested
    booked_legs = entry.get("booked_legs")
    achieved = achieved_odds(booked_legs)
    entry["achieved_odds"] = achieved
    entry["odds_recomputable"] = achieved is not None
    if achieved is not None:
        entry["totalOdds"] = achieved
    if isinstance(booked_legs, list) and (booked_legs
                                           or entry.get("code")):
        entry["booked"] = len(booked_legs)
    entry["booked_count"] = entry.get("booked")
    entry["dropped_legs"] = dropped_leg_ledger(
        entry.get("unmatched"))
    if isinstance(requested, int) and requested > 0 \
            and isinstance(entry.get("booked"), int) \
            and entry["booked"] < requested \
            and not entry.get("shortfall"):
        entry["shortfall"] = (
            f"shortfall: ships {entry['booked']}/{requested} legs "
            "after booking drops; see dropped_legs")
    # Q11/Q17 printed figures from bound odds, fractions, on
    # the booked legs (codes and booking are the truth, not
    # the pre-booking slips file).
    category = entry.get("category") or \
        SLIP_DISPLAY_TO_NORMALIZED.get(display_name, display_name)
    entry.setdefault("slip_id", stable_slip_id(
        category, entry.get("singles_index")))
    entry["p_category"] = (
        _contract_mod.p_category_for(category)
        if _contract_mod is not None
        else P_CATEGORY.get(category))
    entry.setdefault("is_default",
                     category != "top_8_slip_score")
    if _contract_mod is None:
        # Fail closed: ids without metrics would let a checker
        # read absent figures as zero.
        raise RuntimeError(
            "slip_contract module absent, booking figures cannot "
            "be stamped; sync modules and re-run")
    if isinstance(booked_legs, list):
        legs = []
        for leg in booked_legs:
            row = dict(leg)
            row.setdefault("market", leg.get("bound_market"))
            row.setdefault("outcome", leg.get("bound_outcome"))
            row.setdefault("odds", leg.get("analysed_odds"))
            legs.append(row)
        bound = {str(l.get("eventId")): l.get("bound_odds")
                 for l in legs if l.get("bound_odds")}
        metrics = _contract_mod.slip_metrics(legs, bound)
        entry["slip_metrics"] = metrics
        entry["joint_p"] = metrics["joint_hit_probability"]
        entry["implied_p"] = metrics["implied_probability"]
        entry["ev"] = metrics["ev"]
        entry["one_in_n"] = metrics["one_in_n"]
        entry["label_class"] = _contract_mod.label_class(
            category, legs)
        entry["metrics_line"] = _contract_mod.metrics_line(
            category, legs, metrics)
        # Never write slip copy in text: metrics_line is its
        # own field for the checker, and filling absent text
        # with metrics lets a consumer read figures as copy.
    return entry


def codes_slip_entry(entry, internal, disp):
    """One codes.json slips[] entry from a booking entry.

    Requested vs booked, the title, achieved odds from booked
    legs only and the dropped-leg ledger all print here, so the
    report table is built from booked truth, not stored totals."""
    recorded = entry.get("totalOdds")
    stamp_booking_integrity(entry, disp)
    return {"category": internal, "display_name": disp,
            "title": disp,
            "code": entry["code"],
            "status": ("alias" if entry.get("code_claim") is False
                       else "booked"),
            "loadUrl": entry.get("loadUrl"),
            "legs": entry.get("booked"),
            "booked_legs": entry.get("booked"),
            "requested_legs": entry.get("requested"),
            "backfill_added": entry.get("backfill_added"),
            "backfill_candidates_dropped":
                entry.get("backfill_candidates_dropped"),
            "shortfall": entry.get("shortfall"),
            "achieved_odds": entry.get("achieved_odds"),
            "odds_recomputable": entry.get("odds_recomputable"),
            "combined_odds": entry.get("achieved_odds"),
            "recorded_total_odds": recorded,
            "dropped_legs": entry.get("dropped_legs") or [],
            "slip_id": entry.get("slip_id"),
            "p_category": entry.get("p_category"),
            "is_default": entry.get("is_default"),
            "label_class": entry.get("label_class"),
            "joint_p": entry.get("joint_p"),
            "implied_p": entry.get("implied_p"),
            "ev": entry.get("ev"),
            "one_in_n": entry.get("one_in_n"),
            "slip_metrics": entry.get("slip_metrics"),
            "metrics_line": entry.get("metrics_line"),
            "text": entry.get("text"),
            "booked_leg_records":
                entry.get("booked_legs") or [],
            "alias_of": entry.get("alias_of"),
            "canonical_category": entry.get("canonical_category"),
            "alias_categories": entry.get("alias_categories") or [],
            "alias_disclosure": entry.get("alias_disclosure"),
            "code_claim": entry.get("code_claim"),
            "shared_identical_leg_set": bool(
                entry.get("shared_identical_leg_set")),
            "generation_id": (
                None if board_generation.find_generation_conflict(entry)
                else entry.get("generation_id")),
            "generation_conflict": (
                board_generation.find_generation_conflict(entry)
                or entry.get("generation_conflict"))}


def slip_target(category, slip, cfg):
    """(want_legs, floor, ceiling, max_legs, halves_exempt,
    rank_mode) for backfill, from the category definition."""
    cats = {c["name"]: c for c in (cfg or {}).get("categories") or []}
    cat = cats.get(category) or {}
    build = cat.get("build") or {}
    exact = exact_legs_for(category, cfg)
    want = exact or len((slip or {}).get("legs") or [])
    max_legs = exact or int(cat.get("max_legs") or build.get("cap")
                            or build.get("n") or 40)
    max_legs = min(max_legs, MAX_LEGS_PER_SLIP)
    floor = ceiling = None
    if _slip_builder_mod is not None and cfg is not None:
        band = _slip_builder_mod.odds_target_band(cat)
        if band is not None:
            floor, ceiling = band
    if floor is None and category not in (
            "lottery_ticket", "nonsenior", "overnight"):
        # Combined-odds cap for top-N slips (config global rule).
        cap_spec = ((cfg or {}).get("global") or {}).get(
            "combined_odds_cap") or {}
        if category not in (cap_spec.get("exempt") or []):
            ceiling = cap_spec.get("cap") or 1000.0
    rank_mode = ("calibrated_p" if category == "three_odds"
                 else "cplus")
    return (want, floor, ceiling, max_legs,
            category in HALVES_EXEMPT_CATEGORIES, rank_mode)


def _tier1_backfill_pool(verdicts, category="three_odds", cfg=None):
    """Tier 1 backfill candidates: exact FT Over 1.5 legs from each
    senior main-run fixture's evaluated totals best line.

    The full calibrated pool (league priors, shape test, stakes)
    is rated at build time from the events inventory, which the
    booker does not load; the recorded best line is the exact
    bookAs the Tier 1 leg would bind, ranked by c_hat/confidence
    in refill_slip. Thin-data fixtures stay out (Tier 1 gate)."""
    pool = []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        if v.get("thin_data") or v.get("early_pass_done"):
            continue
        if _slip_builder_mod is not None and \
                _slip_builder_mod.is_nonsenior_leg(v):
            continue
        totals = (v.get("evaluated_families") or {}).get("totals") or {}
        line = totals.get("best_line") if isinstance(totals, dict) \
            else None
        if not isinstance(line, dict):
            continue
        if str(line.get("outcome") or "") != "Over 1.5":
            continue
        if _slip_builder_mod is not None and \
                _slip_builder_mod._valid_best_line(line) is None:
            continue
        leg = dict(v)
        leg.update({
            "c_hat": line.get("confidence"),
            "confidence": line.get("confidence"),
            "confidence_calibrated": line.get("confidence"),
            # Slice A/B: the synthetic leg stamps its OWN ev proof
            # (line confidence at line odds), never the verdict's.
            "ev_value": (round(float(line["confidence"])
                               * float(line["odds"]) - 100, 4)
                         if isinstance(line.get("confidence"),
                                       (int, float)) else None),
            "implied_prob": line.get("implied_prob"),
            "raw_prob": line.get("raw_prob"),
            # The verdict probability describes the verdict pick,
            # which may be Over 0.5 or another market. The fifth
            # leg and joint tests judge this Over 1.5 line, so its
            # model probability is the best line raw probability.
            "p_model_pct": line.get("raw_prob"),
            "market": line["market"], "market_family": "totals",
            "market_id": str(line["market_id"]),
            "specifier": line["specifier"], "outcome": line["outcome"],
            "odds": float(line["odds"]),
            "value_edge": line.get("value_edge"),
            "raw_edge": line.get("raw_edge"),
            "sourced_from": "tier1_calibrated_pool",
            "evaluated_not_selected": True,
            "confidence_basis": "calibrated_p_over15",
            "evidence_verdict": (line.get("evidence_verdict")
                                 or v.get("evidence_verdict")),
            "evidence_audit_stale": False,
            # Never borrow the verdict pick audit. An exact-leg
            # audit is stamped below only when parity passes.
            "goal_verifier": None,
            "odds_age_hours": (line.get("odds_age_hours")
                               if line.get("odds_age_hours") is not None
                               else v.get("odds_age_hours")),
            "bookAs": {"market_id": str(line["market_id"]),
                       "market_name": line["market"],
                       "specifier": line["specifier"],
                       "selection_desc": line["outcome"]},
        })
        if _slip_builder_mod is not None:
            # Rollover guard: a gate-failed, thin or audit-blocked
            # fixture is padded filler on three_odds/Enhanced,
            # never a backfill leg.
            ok, _reasons = _slip_builder_mod.slip_admission(
                leg, cfg, category, verdict=v)
            if not ok:
                continue
        if _parity_mod is not None:
            _parity_mod.stamp_parity(leg, v)
            _parity_mod.ensure_lb_fields(leg)
            if (leg.get("parity") or {}).get("ok"):
                # Same exact-leg audit producer as the builder
                # Tier 1 synthetic leg: deterministic parity judged
                # on this Over 1.5 leg, bound to its identity and
                # analysed odds. Without it reprice correctly
                # rejects the candidate as a synthetic leg with a
                # borrowed or missing audit.
                leg["goal_verifier"] = {"evidence_audit": {
                    "verdict": leg.get("evidence_verdict"),
                    "audited_market": leg["market"],
                    "audited_specifier": leg["specifier"],
                    "audited_outcome": leg["outcome"],
                    "audited_odds": leg["odds"],
                    "basis": "parity_exact_leg",
                    "evidence": (
                        "Parity exact-leg audit: direction agrees, "
                        "evidence %s, estimated chance %s "
                        "percent, cautious value margin %s"
                        % (leg.get("evidence_verdict"),
                           leg.get("c_hat"), leg.get("lb_ev"))),
                }}
        pool.append(leg)
    return pool


def backfill_pool_for_category(category, verdicts, cfg,
                               slips_by_category=None):
    """Penalty-ranked eligible backfill pool for one category,
    respecting its definition: family slips draw family best-line
    candidates, three_odds the Tier 1 Over 1.5 pool, hundred_odds
    its source slip's legs first, nonsenior/xG their filtered
    pools, everything else the senior eligible pool. C-plus labels
    rank, never block. Empty when verdicts/config are unavailable
    (the shortfall is then explicit, never padded)."""
    if not verdicts or cfg is None or _slip_builder_mod is None:
        return []
    sb = _slip_builder_mod
    cats = {c["name"]: c for c in cfg.get("categories") or []}
    cat = cats.get(category)
    if cat is None:
        return []
    try:
        eligible, _ineligible = sb.eligible_legs(verdicts, cfg)
        eligible = [sb.haircut_copy(v) for v in eligible]
        if category == "three_odds" or \
                (cat.get("build") or {}).get("pool_source") == \
                "tier1_calibrated_pool":
            # Goal Rush is the Tier 1 duplicate (Over 1.5 only);
            # drawing it from the generic eligible pool backfilled a
            # Handicap leg into it on 14 Dec 2026.
            pool = _tier1_backfill_pool(verdicts, category, cfg)
        elif sb._family_sources(cat):
            pool, _counts = sb._family_candidates(
                cat, eligible, verdicts, cfg)
        elif category in ("hundred_odds", "thousand_odds"):
            generic = dict(cat)
            generic["build"] = dict(cat.get("build") or {},
                                    pool="eligible")
            pool = sb._filtered_pool(generic, eligible, cfg)
            if category == "hundred_odds":
                source = (slips_by_category or {}).get(
                    "lottery_ticket") or {}
                source_legs = list(source.get("legs") or [])
                source_ids = {str(l.get("eventId") or "")
                              for l in source_legs}
                pool = source_legs + [
                    l for l in pool
                    if str(l.get("eventId") or "") not in source_ids]
        else:
            pool = sb._filtered_pool(cat, eligible, cfg)
    except Exception:
        return []
    # Slice 2 parity: non-verdict candidates must carry a passing
    # parity record; clean categories drop legs failing the clean
    # gate (push-corrected lb_ev below -0.218, or lb_ev missing;
    # Peter, 16 Dec 2026 09:15 WAT).
    if _parity_mod is not None:
        by_id = {str(v.get("eventId")): v for v in verdicts
                 if isinstance(v, dict)}
        gated = []
        for leg in pool:
            verdict = by_id.get(str(leg.get("eventId") or ""))
            if verdict is None or verdict.get("verdict") != "SELECTION":
                continue  # orphan/NO_BET: never pool
            if not _parity_mod.is_verdict_leg(leg, verdict) or \
                    _parity_mod.parity_required(leg):
                _parity_mod.stamp_parity(leg, verdict)
                if not (leg.get("parity") or {}).get("ok"):
                    continue
            _parity_mod.ensure_lb_fields(leg)
            if not _parity_mod.slip_admission_ok(category, leg):
                continue
            if not _parity_mod.shippable_proof_ok(leg) or \
                    not _parity_mod.verdict_r25_ok(verdict):
                continue
            gated.append(leg)
        pool = gated
    # One leg per fixture, penalty-ranked (Tier 1 by c_hat in
    # refill_slip; family candidates keep their family leg).
    ranked = sorted(pool, key=_penalty_rank_key)
    seen, out = set(), []
    for leg in ranked:
        eid = str(leg.get("eventId") or "")
        if not eid or eid in seen:
            continue
        seen.add(eid)
        out.append(leg)
    return out




def require_slip_gate():
    """Refuse booking when the post-backfill gate is absent."""
    if _slip_gate_mod is None or _parity_mod is None \
            or _contract_mod is None:
        raise RuntimeError(
            "slip gate or contract module absent, booking "
            "refused; sync the "
            "gate modules (gate_modules_manifest.json) into the run "
            "folder and re-run preflight before booking")
    return _slip_gate_mod


def _definition_predicate(category, cfg):
    require_slip_gate()
    return lambda cand: _slip_gate_mod.leg_definition_ok(
        category, cand, cfg)


def _gate_drop(leg, reason, name):
    return {"eventId": leg.get("eventId"),
            "match": f"{leg.get('home')} v {leg.get('away')}",
            "market": leg.get("market"), "outcome": leg.get("outcome"),
            "market_id": leg.get("market_id"),
            "specifier": leg.get("specifier"),
            "reason": reason, "stage": "post_backfill_gate",
            "slip": name,
            "analysed_kickoff_wat": leg.get("kickoff_wat")}


def gate_mint_pairs(name, category, pairs, requested, cfg,
                    others_by_category=None):
    """Re-run the slip gate on the FINAL mint composition.

    Mint-time drops shrink a slip after apply_post_backfill_gate
    passed it (3/10 handicap becomes 3/7), and mint refill adds
    legs after it too; without this re-validation the minted code
    could breach the family/handicap/band/overlap caps the gate
    exists to hold (slice B, 16 Dec 2026). Returns
    (kept_pairs, gate_drops, gate_record)."""
    require_slip_gate()
    # Peter: Simulated Reality fixtures are not real and are
    # banned. A simulated leg is dropped by name at mint time and
    # can never be booked, whatever reached the slip.
    srl_drops = [_gate_drop(leg, "srl_simulated", name)
                 for leg, _sel in pairs
                 if is_simulated_fixture(leg)]
    pairs = [(leg, sel) for leg, sel in pairs
             if not is_simulated_fixture(leg)]
    kept, removed, record = _slip_gate_mod.enforce_post_backfill(
        category, pairs, requested, cfg)
    drops = srl_drops + [_gate_drop(leg, reason, name)
                         for leg, reason in removed]
    # Overlap trims Defensible alone: enforce_overlap returns
    # Defensible's kept legs, so running it while minting another
    # slip replaced that slip's legs with Defensible's and the
    # definition gate then emptied three_odds/goal_rush/Corners
    # (16 Dec replacement board). Other slips' mint refill is
    # judged by the checklist overlap recompute, never by
    # rewriting them here.
    if others_by_category and category == _slip_gate_mod.OVERLAP_SLIP:
        by_category = dict(others_by_category)
        by_category[category] = kept
        kept2, removed2 = _slip_gate_mod.enforce_overlap(
            by_category, base_size=requested)
        if removed2:
            drops.extend(_gate_drop(leg, reason, name)
                         for leg, reason in removed2)
            # Overlap trims shrink the denominator too: caps again.
            kept, removed3, record = \
                _slip_gate_mod.enforce_post_backfill(
                    category, kept2, requested, cfg)
            drops.extend(_gate_drop(leg, reason, name)
                         for leg, reason in removed3)
    if not record.get("ok"):
        drops.extend(_gate_drop(leg, "mint_gate_not_ok", name) for leg,_ in kept); kept=[]
    # A below-half record alone keeps its legs: the mint step
    # refuses the code by name. Dropping every leg here as
    # mint_gate_not_ok misnamed the Bold 20 suppression as a
    # kickoff-buffer drop on 24 Dec 2026.
    if kept:
        # Q12 hard assertion on the exact mint composition:
        # shorten to contract-clean legs, record every drop,
        # then assert what remains. Never mint gate-broken.
        _legs = [leg for leg, _sel in kept]
        _clean, _exclusions = _require_contract() \
            .enforce_slip_contract(category, _legs, pool=[])
        if _exclusions:
            _clean_ids = {id(l) for l in _clean}
            drops.extend(_gate_drop(
                leg, "slip_contract:%s" % next(
                    (e["reason"] for e in _exclusions
                     if str(e.get("eventId"))
                     == str(leg.get("eventId"))), "excluded"), name)
                for leg, _sel in kept if id(leg) not in _clean_ids)
            kept = [(leg, sel) for leg, sel in kept
                    if id(leg) in _clean_ids]
        _require_contract().assert_slip_contract(
            category, [leg for leg, _sel in kept])
    if drops:
        record = dict(record)
        record["mint_gate_removed"] = len(drops)
    return kept, drops, record


def apply_post_backfill_gate(final_slip_legs, slip_backfill, slips,
                             internal_by_name, cfg):
    """Re-validate every slip's FINAL composition before minting.

    Definition, requested leg-count cap, family-cap hook and band
    rename per slip, then the Defensible overlap cap across slips.
    Violating legs are removed (recorded as post_backfill_gate
    drops) so the slip ships short/renamed, never definition-broken,
    over-filled, over a family/handicap cap, or over its band
    ceiling. Returns the extra drop instances. Raises when the gate
    module is absent: booking refuses ungated (slice 3)."""
    extra = []
    require_slip_gate()
    for slip in slips:
        name = slip.get("name") or "?"
        if name in NEVER_REBOOK:
            continue
        category = internal_by_name.get(name, name)
        info = slip_backfill.setdefault(name, {"added": [], "drops": []})
        requested = info.get("original_count",
                             len(slip.get("legs") or []))
        pairs = final_slip_legs.get(name, [])
        kept, removed, record = _slip_gate_mod.enforce_post_backfill(
            category, pairs, requested, cfg)
        info["gate"] = record
        if removed:
            drops = [_gate_drop(leg, reason, name)
                     for leg, reason in removed]
            info.setdefault("drops", []).extend(drops)
            extra.extend(drops)
            final_slip_legs[name] = kept
            note = (f"post-backfill gate removed {len(removed)} "
                    f"leg(s) ({', '.join(r for _l, r in removed)}); "
                    f"ships {len(kept)}/{requested}")
            info["shortfall"] = ((info.get("shortfall") + "; ")
                                 if info.get("shortfall") else "") + note
            print(f"post-backfill gate {name}: {note}")
        if record.get("shortfall") and not info.get("shortfall"):
            info["shortfall"] = record["shortfall"]
        if record.get("renamed_name"):
            print(f"post-backfill gate {name}: band missed at "
                  f"{record['total_odds']} — renamed "
                  f"{record['renamed_name']!r}")
    # Defensible overlap cap across the final slips.
    by_category = {}
    name_by_category = {}
    for slip in slips:
        name = slip.get("name") or "?"
        category = internal_by_name.get(name, name)
        by_category[category] = final_slip_legs.get(name, [])
        name_by_category[category] = name
    _def_name = name_by_category.get(_slip_gate_mod.OVERLAP_SLIP)
    _def_info = slip_backfill.get(_def_name) or {}
    kept, removed = _slip_gate_mod.enforce_overlap(
        by_category,
        base_size=_def_info.get("original_count") or None)
    if removed:
        name = _def_name
        info = slip_backfill.setdefault(name, {"added": [], "drops": []})
        # Overlap trims shrink Defensible and can re-break its
        # family/handicap caps; re-enforce before recording.
        kept, _cap_removed, _cap_record = \
            _slip_gate_mod.enforce_post_backfill(
                _slip_gate_mod.OVERLAP_SLIP, kept,
                info.get("original_count", len(kept)), cfg)
        removed = removed + _cap_removed
        if isinstance(info.get("gate"), dict):
            info["gate"].update(_cap_record)
        drops = [_gate_drop(leg, reason, name)
                 for leg, reason in removed]
        info.setdefault("drops", []).extend(drops)
        extra.extend(drops)
        final_slip_legs[name] = kept
        requested = info.get("original_count", len(kept) + len(removed))
        note = (f"overlap cap removed {len(removed)} shared leg(s); "
                f"Defensible shares <=70% with every other slip, "
                f"ships {len(kept)}/{requested}")
        info["shortfall"] = ((info.get("shortfall") + "; ")
                             if info.get("shortfall") else "") + note
        if isinstance(info.get("gate"), dict):
            info["gate"]["overlap_removed"] = len(removed)
            info["gate"]["legs"] = len(kept)
            if not info["gate"].get("shortfall"):
                info["gate"]["shortfall"] = note
        print(f"post-backfill gate {name}: {note}")
    return extra


def backfill_after_gate(final_slip_legs, slip_backfill, slips,
                        internal_by_name, cfg, pool_fn, binder,
                        gate_fn=None, rounds=2):
    """Gate, refill from the penalty pool, re-gate. Bounded.

    18 Dec 2026: the post-backfill gate removed 7 legs across
    Steady 5, Bold 10, Value Picks and Lottery and nothing
    refilled after it, so every one shipped short with
    backfill_added empty. A gate drop is a booking drop like any
    other: refill it from the penalty-ranked pool where safe
    (definition, caps, ceiling and kickoff rules all still bind
    inside refill_slip), then judge the new composition again.
    When the pool cannot fill the slip, the gate shortfall stays
    explicit. Returns every extra drop instance."""
    gate_fn = gate_fn or apply_post_backfill_gate
    extra = []
    for _round in range(rounds + 1):
        extra.extend(gate_fn(final_slip_legs, slip_backfill, slips,
                             internal_by_name, cfg))
        short = []
        for slip in slips:
            name = slip.get("name") or "?"
            if name in NEVER_REBOOK:
                continue
            info = slip_backfill.get(name) or {}
            category = internal_by_name.get(name, name)
            want = exact_legs_for(category, cfg) \
                or info.get("original_count") \
                or len(slip.get("legs") or [])
            if category != "singles_basket" and want and len(final_slip_legs.get(name, [])) < want:
                short.append((name, category, want, slip))
        if not short or _round == rounds:
            break
        added_any = False
        for name, category, want, slip in short:
            info = slip_backfill.setdefault(
                name, {"added": [], "drops": []})
            _want, floor, ceiling, max_legs, halves_exempt, \
                rank_mode = slip_target(category, slip, cfg)
            excluded = {
                d.get("eventId")
                for d in (info.get("original_drops") or [])
                + (info.get("drops") or []) if isinstance(d, dict)}
            leg_ok = None
            if _slip_gate_mod is not None and hasattr(
                    _slip_gate_mod, "leg_definition_ok"):
                leg_ok = _definition_predicate(category, cfg)
            result = refill_slip(
                list(final_slip_legs.get(name, [])),
                pool_fn(category), binder,
                want_legs=want, max_legs=max(max_legs, want),
                floor=floor, ceiling=ceiling,
                halves_exempt=halves_exempt, rank_mode=rank_mode,
                leg_ok=leg_ok, category=category, cfg=cfg,
                exclude_event_ids=excluded)
            final_slip_legs[name] = result["legs"]
            if result["added"]:
                added_any = True
                info.setdefault("added", []).extend(result["added"])
                print(f"backfill after gate {name}: "
                      f"+{len(result['added'])} leg(s) -> "
                      f"{len(result['legs'])} legs")
            new_drops = [dict(d, slip=name) for d in result["drops"]]
            info.setdefault("drops", []).extend(new_drops)
            extra.extend(new_drops)
            info["candidates_dropped"] = int(
                info.get("candidates_dropped") or 0) \
                + result["candidates_dropped"]
            if len(result["legs"]) >= want \
                    and not result["shortfall"]:
                # Filled: the gate shortfall note is history now;
                # the drops themselves stay in the ledger.
                info["shortfall"] = None
            elif result["shortfall"]:
                info["shortfall"] = result["shortfall"]
        if not added_any:
            break
    return extra


def kickoff_recheck(leg, now=None):
    """F-324 per-leg re-check at mint time from the leg's own
    kickoff_wat (bound selections carry _kickoff_wat). Unknown
    kickoff passes: bind already checked live estimateStartTime;
    a known kickoff inside the buffer always drops."""
    raw = leg.get("kickoff_wat") or leg.get("_kickoff_wat")
    if not raw:
        return True, None
    try:
        kickoff = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except Exception:
        return False, "kickoff_too_close"
    if kickoff.tzinfo is None:
        # Naive kickoff_wat is WAT (UTC+1), never UTC.
        kickoff = kickoff.replace(
            tzinfo=timezone(timedelta(hours=1)))
    now = now or datetime.now(timezone.utc)
    if (kickoff - now).total_seconds() < KICKOFF_BUFFER_MIN * 60:
        return False, "kickoff_too_close"
    return True, None


def _reprice_for_leg(leg, live_odds, reprice_ctx):
    """F5c re-price decision for one bound leg, or None.

    reprice_ctx: {"fair_closes": {event_id: {outcome: fair_odds}},
    "lineup_shifts": {event_id: shift_against_pick},
    "lineup_status": {event_id: "ok"|"not_available: ..."}} — built
    once in main(). Returns the `reprice.reprice_decision` record
    (with a "drop_reason" short token when action is "drop"), or
    None when the re-price module is absent / the context is empty.
    Never raises: any failure here is fail-open (book at live).
    """
    if _reprice_mod is None or not reprice_ctx:
        return None
    try:
        fair_closes = reprice_ctx.get("fair_closes") or {}
        fair, _why = _reprice_mod.fair_close_for_leg(fair_closes, leg)
        shift = (reprice_ctx.get("lineup_shifts") or {}).get(
            str(leg.get("eventId") or ""))
        return _reprice_mod.reprice_decision(
            leg.get("odds"), live_odds, fair_close_odds=fair,
            lineup_shift_against_pick=shift)
    except Exception:
        return None


def bind_leg(leg, event_cache, listing, reprice_ctx=None,
             fetcher=None, force_fetch=False):
    """Bind one slip leg to a live selection.

    Returns (selection_or_None, reason_or_None, audit). The audit
    records market_bound (bool) and bound_market_id even when the
    leg is dropped on kickoff, so a dry run can verify the market
    binding independently of the kickoff gate. Identity is the
    exact (market name, specifier, outcome) triple; marketId is
    an output of the bind, never its key. With a fetcher, a cache
    miss fetches through the paced singleflight path; a cache hit
    fetches and sleeps nothing.
    """
    audit = {"market_bound": False, "bound_market_id": None,
             "resolve_how": None, "resolve_score": None}
    # Last line of defence (Peter, 16 Dec 2026 13:24 WAT): a GG-No
    # leg never binds, never substitutes a close match.
    if is_gg_no(leg.get("market"), leg.get("outcome"),
                leg.get("market_family") or leg.get("family")):
        return None, "gg_no_banned", audit
    eid, how, score = resolve_event_id(leg, listing)
    audit["resolve_how"] = how
    audit["resolve_score"] = round(score, 3) if score else score
    if not eid:
        return None, "no_event_id", audit
    if eid not in event_cache or force_fetch:
        try:
            if fetcher is not None:
                fetcher.get(eid, force=force_fetch)
            elif force_fetch or eid not in event_cache:
                event_cache[eid] = get_json(_event_url(eid))
        except Exception as e:
            return None, f"fetch_failed:{type(e).__name__}", audit
    d = event_cache[eid]
    if not isinstance(d, dict) or d.get("bizCode") != 10000 \
            or not isinstance(d.get("data"), dict) or not d.get("data"):
        return None, ("fetch_failed:bizCode_%s"
                      % booking_journal.safe_biz_code_label(d)), audit
    data = d["data"]
    audit["match_status"] = str(data.get("matchStatus") or "")
    kickoff_ok, kickoff_reason, _ko_audit = kickoff_check(leg, data)
    audit.update(_ko_audit)
    # --- bind by exact triple (the critical rule) ---
    # Oracle exact-bind identity: (market name, specifier, outcome)
    # is the identity; market_id is analysis-time metadata that
    # SportyBet reassigns between inventory and booking (Handicap
    # 20/29/14 analysed, 16 bound). One candidate scope only: an
    # exact specifier under any id, or a dialect specifier (same
    # kind and line, for example hcp=0:1 versus hcp=-1) under the
    # slip's own id. Every candidate is collected first: two or
    # more drops as ambiguous even when one carries the slip id
    # (the old tier order bound the first and never saw the twin),
    # none drops as BOOK_AS_NOT_OFFERED, never a close match. The
    # binding is attempted BEFORE the kickoff return, so a dry run
    # can verify the market binding even for a leg dropped on
    # kickoff; the kickoff reason still wins the reported reason.
    want_mid = str(leg.get("market_id") or "")
    want_spec = leg.get("specifier")
    if want_spec is None:
        want_spec = ""
    want_out = str(leg.get("outcome") or "")
    want_name = str(leg.get("market") or "")
    market_reason = "BOOK_AS_NOT_OFFERED"
    live_market = None
    live_outcome = None
    live_name = want_name
    name_mismatch_seen = None

    def _outcome_of(m):
        for o in m.get("outcomes") or []:
            if isinstance(o, dict) and str(o.get("desc")) == want_out:
                return o
        return None

    markets = [m for m in data.get("markets") or []
               if isinstance(m, dict)]
    candidates = []
    for m in markets:
        if str(m.get("name") or "") != want_name:
            if want_mid and str(m.get("id")) == want_mid:
                # The slip id now names a different market. That
                # alone binds nothing; the exact triple elsewhere
                # still can, and its absence fails closed below.
                name_mismatch_seen = (
                    f"live={str(m.get('name') or '')!r} "
                    f"slip={want_name!r}")
            continue
        outcome = _outcome_of(m)
        if outcome is None:
            continue
        spec_exact = (str(m.get("specifier") or "")
                      == str(want_spec or ""))
        if spec_exact or (want_mid
                          and str(m.get("id")) == want_mid
                          and _specifier_matches(want_spec, m,
                                                 want_out)):
            candidates.append((m, outcome))
    if len(candidates) > 1:
        return None, (kickoff_reason if not kickoff_ok
                      else "ambiguous"), audit
    if candidates:
        live_market, live_outcome = candidates[0]
        if str(live_market.get("id")) != want_mid:
            audit["market_id_corrected_from"] = want_mid
    if live_market is None or live_outcome is None:
        if name_mismatch_seen:
            audit["name_mismatch"] = name_mismatch_seen
        return None, (kickoff_reason if not kickoff_ok else market_reason), audit
    live_name = str(live_market.get("name") or "")
    bound_mid = str(live_market.get("id"))
    if str(live_market.get("specifier") or "") != str(want_spec or ""):
        audit["specifier_dialect_normalised"] = True
    try:
        odds = float(live_outcome.get("odds"))
    except Exception:
        return None, (kickoff_reason if not kickoff_ok else market_reason), audit
    if odds <= 1 or live_market.get("status") not in (0, "0", None) \
            or live_market.get("banned") \
            or live_outcome.get("isActive") in (0, False, "0"):
        return None, (kickoff_reason if not kickoff_ok else "suspended"), audit
    audit["market_bound"] = True
    audit["bound_market_id"] = bound_mid
    if not kickoff_ok:
        return None, kickoff_reason, audit
    status = str(data.get("matchStatus") or "")
    if status and status.lower() not in ("not start", "not started", ""):
        return None, f"already_started:{status}", audit
    # --- F5c re-price: morning vs live vs Pinnacle fair close. ---
    # Runs only when main() supplied a context; without one the leg
    # books at live exactly as before (fail open). A drop here is a
    # booking decision, recorded in the audit + booking log — not a
    # board gate and not the D1 gate.
    reprice_record = _reprice_for_leg(leg, odds, reprice_ctx)
    if reprice_record is not None:
        audit["reprice"] = reprice_record
        if (reprice_ctx or {}).get("lineup_status"):
            audit["lineup"] = (reprice_ctx["lineup_status"].get(eid)
                               or "not_available: no packet row")
        if reprice_record.get("action") == "drop":
            return None, reprice_record.get(
                "drop_reason") or "repriced_below_fair_close", audit
    selection = {
        "eventId": eid,
        "gameId": str(data.get("gameId")),
        "marketId": bound_mid,
        "specifier": str(live_market.get("specifier") or ""),
        "outcomeId": str(live_outcome.get("id")),
        "odds": odds,
        "_match": f"{leg.get('home')} v {leg.get('away')}",
        "_market": live_name,
        "_outcome": want_out,
        "_market_id": bound_mid,
        "_analysed_odds": leg.get("odds"),
        "_confidence": leg.get("confidence"),
        "_drift_flag": (_parity_mod.drift_flag(leg, odds)
                        if _parity_mod is not None else None),
        "_market_family": leg.get("market_family"),
        # F-351: mint re-check uses the LIVE start when known, so a
        # fixture whose live estimate moved inside the buffer drops
        # (and backfills) instead of booking into kickoff.
        "_kickoff_wat": (audit.get("live_estimate_start_time")
                         or leg.get("kickoff_wat")),
        "_analysed_kickoff_wat": leg.get("kickoff_wat"),
        "_live_estimate_start_time":
            audit.get("live_estimate_start_time"),
        "_live_estimate_start_time_ms":
            audit.get("live_estimate_start_time_ms"),
        "_minutes_to_kickoff": audit.get("minutes_to_kickoff"),
        "_kickoff_buffer_min": audit.get("kickoff_buffer_min"),
        "_match_status": audit.get("match_status"),
        # Slip definition and support labels are part of the
        # booked leg identity for checklist and postbooking.
        # Dropping them here made a lawful Oracle odds3 bridge
        # leg read as an unmarked any-market leg after booking.
        "sourced_from": leg.get("sourced_from"),
        "gate_labels": list(leg.get("gate_labels") or []),
        "home": leg.get("home"), "away": leg.get("away"),
    }
    if reprice_record is not None:
        selection["_reprice"] = reprice_record
    return selection, None, audit


def _booked_leg_records(chunk):
    """Complete booked-leg evidence for verified and unverified codes.

    A code with a total but no booked legs cannot be judged by
    slip merge, book verify or postbooking coverage. On 24 Dec
    2026 the Lottery reload mismatch branch recorded exactly
    that empty shape. Every coded branch now records the same
    bound identity and support labels. A source stamp is
    evidence only. It never widens a slip definition.
    """
    return [booked_leg_record(s) for s in chunk or []]


def create_code(selections, attempts=3):
    """Mint one share code, retrying transient mint failures.

    Peter decision 21 December 2026: a leg must never be lost
    because one mint request timed out. A share code is a load
    only ticket reference, never a stake and never a login, so
    retrying the identical selections while no code is known
    cannot place money or deliver a duplicate code. Only the
    first code actually returned is journaled, reload verified,
    and delivered. An earlier attempt that reached the server
    without its response arriving may leave an orphan code that
    is never shared, which is harmless beside losing the slip.
    A parsed rejection response, including the rate limit
    response, is also retried, because the server answered and
    named no code. After every attempt fails the caller records
    a loud mint failure, never a silent empty slip.
    """
    body = {"selections": [
        {k: v for k, v in s.items() if not k.startswith("_")}
        for s in selections]}
    last_error = None
    last_resp = None
    for attempt in range(1, attempts + 1):
        try:
            status, resp = post_json(SHARE, body, timeout=30)
        except Exception as e:
            last_error = e
            if attempt < attempts:
                time.sleep(5 * attempt)
                continue
            raise
        last_resp = resp
        data = resp.get("data") if isinstance(resp, dict) else None
        if isinstance(data, dict) and resp.get("bizCode") == 10000 \
                and data.get("shareCode"):
            try:
                # Server shareURL is never stored as returned: a
                # spoofed response could plant a phishing load
                # link. Code shape is validated and the URL is
                # the canonical shape or a local rebuild.
                code, load_url = booking_links.validated_code_info(data)
            except ValueError as exc:
                # A success response with an unusable code may
                # already hold a live code server-side. Retrying
                # the POST would mint duplicates, none journaled.
                # Ambiguous: journal it, never retry, human call.
                raise RuntimeError(
                    "AMBIGUITY: success response carried an "
                    "invalid share code (%s); a code may exist "
                    "server-side, never retried" % exc)
            ticket = data.get("ticket")
            ticket_legs = len(ticket["selections"]) if (
                isinstance(ticket, dict)
                and isinstance(ticket.get("selections"), list)) else 0
            return {
                "code": code,
                "loadUrl": load_url,
                "ticket_legs": ticket_legs,
                "mint_attempts": attempt,
            }, resp
        if attempt < attempts:
            time.sleep(5 * attempt)
    return None, last_resp


def _share_read(code):
    """GET the share code (read-only). Returns the parsed response."""
    url = SHARE + "/" + urllib.parse.quote(code)
    return get_json(url, retries=3)


def _share_legs_and_total(resp):
    """(legs, total_odds, event_ids) from a share-read response.

    The response carries NO totalOdds field: ticket.selections hold
    (eventId, marketId, specifier, outcomeId) with no odds and no
    outcome desc, and the live odds live in data.outcomes[] (the
    full event objects). The total is therefore the product of the
    outcome odds resolved through outcomes, matching each selection
    by (eventId, marketId, specifier, outcomeId). Each leg gains an
    _odds / _outcome_desc when resolvable. If no leg's odds resolve
    the total is None (unverifiable); if only some resolve the total
    is the partial product (a mismatch against the booked total,
    which is the correct signal — a leg's market changed).
    """
    data = (resp or {}).get("data") or {}
    ticket = data.get("ticket") or {}
    legs = ticket.get("selections") or []
    if not isinstance(legs, list):
        legs = []
    outcomes_by_eid = {}
    for o in data.get("outcomes") or []:
        if isinstance(o, dict) and o.get("eventId"):
            outcomes_by_eid[str(o["eventId"])] = o
    total = 1.0
    resolved = 0
    for sel in legs:
        if not isinstance(sel, dict):
            continue
        ev = outcomes_by_eid.get(str(sel.get("eventId")))
        odds = None
        desc = None
        if ev:
            for m in ev.get("markets") or []:
                if str(m.get("id")) != str(sel.get("marketId")):
                    continue
                spec = m.get("specifier")
                want_spec = sel.get("specifier")
                if spec is not None and want_spec is not None and \
                        str(spec) != str(want_spec):
                    continue
                for o in m.get("outcomes") or []:
                    if str(o.get("id")) == str(sel.get("outcomeId")):
                        odds = o.get("odds")
                        desc = o.get("desc")
                        break
                if odds is not None:
                    sel["_market_name"] = m.get("name") or \
                        m.get("desc") or m.get("marketName")
                    break
        if odds is not None:
            try:
                total *= float(odds)
                resolved += 1
            except Exception:
                pass
            sel["_odds"] = odds
            sel["_outcome_desc"] = desc
    if resolved == 0:
        total = None
    eids = [str(s.get("eventId")) for s in legs
            if isinstance(s, dict) and s.get("eventId")]
    return legs, total, eids


def _canonical_market_name(market, specifier="", home="", away=""):
    """Delegate to the one proven alias table in booking_links.

    Reload verification and the final checklist must judge the
    same market identity. Two copies drifted on 24 Dec 2026.
    """
    return booking_links.canonical_market_name(
        market, specifier=specifier, home=home, away=away)

def _canonical_specifier(specifier):
    """One identity for equivalent specifier spellings.

    Pair order and numeric spelling do not change a market.
    A colon handicap is the same signed line the binder already
    accepts: 1:0 is +1 and 0:2 is -2. Unknown values stay exact.
    """
    parts = []
    for raw in str(specifier or "").split("&"):
        raw = raw.strip()
        if not raw:
            continue
        if "=" not in raw:
            parts.append(raw)
            continue
        key, value = [part.strip() for part in raw.split("=", 1)]
        colon = re.fullmatch(r"([+-]?\d+(?:\.\d+)?):([+-]?\d+(?:\.\d+)?)", value)
        if key == "hcp" and colon:
            line = float(colon.group(1)) - float(colon.group(2))
            value = str(int(line)) if line.is_integer() else str(line)
        else:
            try:
                number = float(value)
            except ValueError:
                pass
            else:
                value = (str(int(number)) if number.is_integer()
                         else ("%f" % number).rstrip("0").rstrip("."))
        parts.append("%s=%s" % (key, value))
    return "&".join(sorted(parts))


def verify_code(code, want_legs, want_total, want_selections=None,
                check_total=True):
    """Reload-verify one code. Returns (ok, detail) where detail has
    reload_legs, reload_total, and a mismatch note when not ok.
    Checks, in order: the share-read succeeds; the leg count matches
    what was booked (fewer = silently trimmed); the total odds are
    within 15% of the booked total (when check_total is set); and,
    when want_selections is given, every reloaded leg's
    (eventId, market name, specifier, outcome) matches a booked
    selection. Identifiers are only a fallback when names are
    absent, because the bookmaker may reassign them.
    NOTE: the total check is only meaningful for a FRESH code
    (verified seconds after booking). For a code booked hours ago
    the reload resolves live/in-play odds for legs that have kicked
    off, so the total drifts from the booked total even when the
    code is intact — pass check_total=False for old codes and rely
    on the leg count + market-level checks."""
    resp = _share_read(code)
    if not isinstance(resp, dict) or resp.get("bizCode") != 10000:
        return False, {"error": "share_read_failed",
                       "bizCode": booking_journal.safe_biz_code(resp)}
    legs, total, _ = _share_legs_and_total(resp)
    detail = {"reload_legs": len(legs),
              "reload_total": round(total, 2) if total is not None else None}
    if want_selections is not None and want_legs != len(want_selections):
        detail["mismatch"] = (
            "booked leg count %s does not match %d booked selections; "
            "reload identity cannot be proven"
            % (want_legs, len(want_selections)))
        return False, detail
    if want_legs and len(legs) != want_legs:
        detail["mismatch"] = (f"reload has {len(legs)} legs, "
                              f"booked {want_legs} (silently trimmed)")
        return False, detail
    if check_total and want_total:
        if total is None:
            detail["mismatch"] = ("reload total could not be resolved "
                                  "from the share-read outcomes")
            return False, detail
        lo, hi = want_total * 0.85, want_total * 1.15
        if not (lo <= total <= hi):
            detail["mismatch"] = (f"reload total {round(total, 2)} outside "
                                  f"15% of booked {want_total}")
            return False, detail
    if want_selections:
        # Booking identity is market name, specifier and outcome
        # (Oracle exact-bind rule). SportyBet may reassign
        # market and outcome identifiers, so identifiers alone
        # must not fail a true reload or pass a substitution.
        # Fall back to identifiers only when a name is absent.
        _teams = {}
        for _want in want_selections:
            if isinstance(_want, dict):
                _match = str(_want.get("_match") or "")
                _home = _want.get("home") or (
                    _match.split(" v ")[0] if " v " in _match else "")
                _away = _want.get("away") or (
                    _match.split(" v ", 1)[1]
                    if " v " in _match else "")
                _teams[str(_want.get("eventId"))] = (_home, _away)

        def _identity(sel, market_keys, outcome_keys):
            market = next((str(sel.get(k)).strip() for k in
                           market_keys if sel.get(k)), "")
            outcome = next((str(sel.get(k)).strip() for k in
                            outcome_keys if sel.get(k)), "")
            if market and outcome:
                _home, _away = _teams.get(
                    str(sel.get("eventId")), ("", ""))
                market = _canonical_market_name(
                    market, sel.get("specifier"),
                    home=sel.get("home") or _home,
                    away=sel.get("away") or _away)
                return (str(sel.get("eventId")), market,
                        _canonical_specifier(sel.get("specifier")),
                        " ".join(outcome.split()))
            return (str(sel.get("eventId")),
                    str(sel.get("marketId") or sel.get("market_id")),
                    _canonical_specifier(sel.get("specifier")),
                    str(sel.get("outcomeId") or sel.get("outcome_id")))
        from collections import Counter
        want_list = [_identity(s, ("market", "_market", "marketName"),
                                ("outcome", "_outcome", "outcomeDesc"))
                     for s in want_selections]
        got_list = [_identity(s, ("_market_name", "market",
                                   "marketName"),
                              ("_outcome_desc", "outcome",
                               "outcomeDesc"))
                    for s in legs if isinstance(s, dict)]
        want_keys = Counter(want_list)
        got_keys = Counter(got_list)
        if got_keys != want_keys:
            detail["mismatch"] = ("reloaded legs do not match the booked "
                                  "selections (substitution or trim)")
            missing = list((want_keys - got_keys).elements())
            extra = list((got_keys - want_keys).elements())
            detail["missing"] = sorted(missing)[:5]
            detail["extra"] = sorted(extra)[:5]
            # Alias-only mismatch: every differing leg pairs up
            # on fixture, specifier and outcome, and only the
            # market display name differs. That is an unproven
            # SportyBet alias, not a trim or substitution, and
            # re-booking would only mint a duplicate code with
            # the same reload name. The caller must not re-book;
            # the code stays unverified until the alias shape
            # is proven and canonicalised.
            detail["alias_only"] = bool(missing) and \
                sorted((k[0], k[2], k[3]) for k in missing) == \
                sorted((k[0], k[2], k[3]) for k in extra)
            return False, detail
        if check_total:
            # Total odds can hide two wrong legs whose prices
            # compensate. A fresh reload must also carry each
            # booked leg price within the same fifteen percent
            # neighbourhood, paired by full identity.
            def _odds(sel, keys):
                for key in keys:
                    try:
                        value = float(sel.get(key))
                    except (TypeError, ValueError):
                        continue
                    if value > 0:
                        return value
                return None
            want_odds = {}
            for sel, key in zip(want_selections, want_list):
                want_odds.setdefault(key, []).append(_odds(
                    sel, ("odds", "_odds", "bound_odds")))
            got_odds = {}
            for sel, key in zip(
                    [s for s in legs if isinstance(s, dict)], got_list):
                got_odds.setdefault(key, []).append(_odds(
                    sel, ("_odds", "odds", "bound_odds")))
            for key in want_list:
                wanted = sorted(want_odds[key],
                                  key=lambda value: value is None)
                reloaded = sorted(got_odds[key],
                                    key=lambda value: value is None)
                for booked_price, reload_price in zip(wanted, reloaded):
                    if booked_price is not None and (
                            reload_price is None or
                            not (booked_price * 0.85 <= reload_price
                                 <= booked_price * 1.15)):
                        detail["mismatch"] = (
                            "reload leg odds %s do not match booked "
                            "odds %s for %s; total odds alone cannot "
                            "prove this leg" % (
                                reload_price, booked_price, key))
                        detail["odds_mismatch"] = {
                            "identity": key,
                            "booked_odds": booked_price,
                            "reload_odds": reload_price}
                        return False, detail
    return True, detail


# --- files: journal, codes, booking log ---
def atomic_write_json(path, obj):
    """Unique staging, owner-only, file and folder sync.

    The shared booking_journal writer: a crash after mint leaves
    the old journal or the new one, never a torn file, and
    concurrent writers never share one staging path."""
    return booking_journal.atomic_write_json(path, obj)


# Leg identity binding for journal skip proof (security review
# high finding 8). One implementation in booking_journal.
leg_identity_hash = booking_journal.leg_identity_hash
leg_set_hash = booking_journal.leg_set_hash
journal_skip_proof = booking_journal.journal_skip_proof


def load_journal(journal_path):
    if not os.path.exists(journal_path):
        return {"slips": {}}
    try:
        # Strict entry schema and duplicate-key refusal: a
        # corrupt or non-record entry aborts here, named,
        # instead of falling through to a duplicate mint.
        # --force never bypasses this.
        return booking_journal.load_journal_file(journal_path)
    except Exception as e:
        print(f"FATAL: booking journal corrupt ({journal_path}): {e}")
        print("Aborting. The journal may already hold live codes and "
              "re-booking would mint duplicates. A corrupt journal "
              "aborts even under --force. Repair or archive the "
              "journal by hand, with the codes named, then rerun.")
        raise SystemExit(2)


def _superseded_rows(existing, current_code=None, category=None):
    entries = existing if isinstance(existing, list) else [existing]
    rows = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for row in entry.get("superseded") or []:
            if isinstance(row, dict) and row.get("code") and                     row["code"] != current_code and                     row["code"] not in seen:
                rows.append(dict(row)); seen.add(row["code"])
        old_code = entry.get("code")
        if old_code and old_code != current_code and old_code not in seen:
            rows.append({
                "code": old_code, "loadUrl": entry.get("loadUrl"),
                "booked": entry.get("booked"),
                "totalOdds": entry.get("totalOdds"),
                "display_name": entry.get("display_name"),
                "category": entry.get("category") or category,
                "verified": entry.get("verified"),
                "error": entry.get("error"),
                "reload": entry.get("reload"),
                "booked_at_utc": entry.get("booked_at_utc")})
            seen.add(old_code)
    return rows


def ambiguous_journal_record(name, error, requested, category=None,
                             existing=None):
    """Journal entry for an ambiguous mint (Slice C item 6): the
    share-code request may have reached the server, so the slip is
    recorded ambiguous with no code and is never retried without
    Peter's decision. --force is not that decision. Category rides
    along so the guard resolves the entry under any achieved-odds
    rename of the same slip (PR #480 residual)."""
    return {"status": "ambiguous", "code": None, "loadUrl": None,
            "booked": 0, "totalOdds": None, "requested": requested,
            "category": category,
            "error": str(error),
            "note": "mint failed after 3 attempts; board "
                    "must be withheld, never shipped empty",
            "verified": False,
            "superseded": _superseded_rows(existing, category=category),
            "booked_at_utc": datetime.now(timezone.utc).isoformat()}


def booked_leg_record(sel):
    """The booked-leg audit record, verified or not.

    An unverified code still has submitted legs. Omitting them
    made slip-merge read a shortfall against empty unmatched and
    made post-booking quality treat the code as uncoded instead
    of trimmed, so every minted entry carries the same record.
    """
    return {"eventId": sel["eventId"], "match": sel["_match"],
            "home": sel.get("home"), "away": sel.get("away"),
            "bound_market": sel["_market"],
            "bound_market_id": sel["_market_id"],
            "bound_specifier": sel.get("specifier"),
            "bound_outcome": sel["_outcome"],
            "bound_outcome_id": sel["outcomeId"],
            "bound_odds": sel["odds"],
            "analysed_odds": sel.get("_analysed_odds"),
            "confidence": sel.get("_confidence"),
            "drift_flag": sel.get("_drift_flag"),
            "kickoff_wat": sel.get("_kickoff_wat"),
            "kickoff_minutes_from_booking":
                sel.get("_minutes_to_kickoff"),
            "market_family": sel.get("_market_family"),
            "sourced_from": sel.get("sourced_from"),
            "gate_labels": list(sel.get("gate_labels") or []),
            "reprice": sel.get("_reprice")}


def journal_code_record(existing, code_info, booked, total,
                        display_name, category, verified=True,
                        error=None, reload_detail=None,
                        booked_at_utc=None, booked_legs=None):
    """Build one journal code entry without losing prior truth.

    Verification state rides in the journal itself. A later skip
    must never turn an unverified or trimmed code clean merely
    because the booking file was rebuilt. Replacing a different
    code records that code as superseded once, with its own
    verification state, so idempotent reruns do not duplicate
    history and cancelled codes remain auditable.
    """
    superseded = _superseded_rows(
        existing, current_code=code_info.get("code"),
        category=category)
    code = code_info.get("code")
    record = {
        "code": code,
        "loadUrl": (booking_links.load_url(
            code, code_info.get("loadUrl")) if code else None),
        "booked": booked,
        "totalOdds": total,
        "display_name": display_name,
        "category": category,
        "verified": bool(verified),
        "error": error,
        "reload": reload_detail,
        "superseded": superseded,
        "booked_at_utc": booked_at_utc or
        datetime.now(timezone.utc).isoformat(),
    }
    if booked_legs:
        # Bind the code to the exact legs it was minted for, so
        # a later skip can prove identity instead of trusting
        # whatever legs an old booking file happens to hold.
        record["leg_identity_hash"] = leg_identity_hash(
            booked_legs, category=category)
        record["leg_set_hash"] = leg_set_hash(
            booked_legs, category=category)
    return record


def journal_entry_blocks_retry(entry, force=False):
    """True when a journal entry stops this slip booking again.

    A booked entry blocks unless --force deliberately re-books.
    An ambiguous or corrupt entry blocks even under --force: it
    may hold a live code and rebooking would mint a duplicate."""
    return booking_journal.journal_entry_blocks_retry(
        entry, force=force)


def load_early_codes(run_dir):
    path = os.path.join(run_dir, "early_codes.json")
    if not os.path.exists(path):
        return {"slips": []}
    with open(path, encoding="utf-8") as f:
        return booking_journal.strict_json_load(f)


def load_early_booking(run_dir):
    # F-244: the early pass's booking record (early_booking.json) holds
    # the bound legs for the already-booked Overnight slip; early_codes
    # holds code/odds only. Returns {"slips": {name: entry}}.
    path = os.path.join(run_dir, "early_booking.json")
    if not os.path.exists(path):
        return {"slips": {}}
    with open(path, encoding="utf-8") as f:
        return booking_journal.strict_json_load(f)


def load_slips(run_dir):
    path = os.path.join(run_dir, "slips.json")
    with open(path, encoding="utf-8") as f:
        doc = booking_journal.strict_json_load(f)
    if not isinstance(doc, dict):
        raise ValueError("slips.json is not a JSON object")
    slips = doc.get("slips") or []
    if not isinstance(slips, list):
        raise ValueError("slips.json slips is not a list")
    return doc, slips


def refuse_if_withheld(run_dir, expected_head, now=None):
    """Refuse booking unless the gate composition passed.

    A gate-failed report build leaves a stale slips.json in the
    folder and exits nonzero with withheld_release_gate.txt
    written (19 Dec 2026 wiring). slips.json presence proves
    nothing, and since 25 Dec 2026 neither does a passing
    release_gate.json alone: that record passed while the
    Arbiter record withheld the board, the validator had
    failed and the suite was red. Booking needs no withheld
    file and one authoritative composition decision: final
    validator, Arbiter board verification, checklist,
    exact-head suite record and release gate all present, all
    passing, all stamped with the same board generation.
    Absent, corrupt, stale, mismatched or failing records all
    refuse with exit 2, same shape as a corrupt journal, and
    are named superseded. An open withheld event or an
    explicit hard blockers record also refuses, and a stale
    passed release gate from an earlier generation never
    overrides either record. Dry runs mint nothing and are not
    gated here; the minting path is."""
    block = safety_gates.authoritative_withheld_block(
        run_dir, _run_date.run_date(run_dir))
    if block:
        print("FATAL: %s; refusing to book" % block)
        raise SystemExit(2)
    if os.path.exists(os.path.join(run_dir,
                                   "withheld_release_gate.txt")):
        print("FATAL: withheld_release_gate.txt present, board "
              "withheld by the release gate; refusing to book "
              "from a stale slips.json")
        raise SystemExit(2)
    gate_path = os.path.join(run_dir, "release_gate.json")
    try:
        with open(gate_path, encoding="utf-8") as f:
            gate = booking_journal.strict_json_load(f)
    except (OSError, ValueError) as e:
        print(f"FATAL: release_gate.json unreadable ({e}); "
              "refusing to book without a passed release gate")
        raise SystemExit(2)
    if not isinstance(gate, dict) or gate.get("passed") is not True \
            or gate.get("withheld") is True:
        print("FATAL: release gate did not pass cleanly "
              f"({gate_path}); refusing to book")
        raise SystemExit(2)
    decision = assess_release_composition(
        run_dir, expected_head=expected_head, now=now)
    if not decision["booking_allowed"]:
        for failure in decision["failures"]:
            print(f"FATAL: release gate composition: {failure}")
        print("FATAL: governing gate records do not agree on "
              "one passing generation; refusing to book until "
              "every record passes on the same generation")
        raise SystemExit(2)


def _load_existing_json(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return booking_journal.strict_json_load(f)
    except Exception as e:
        print(f"FATAL: existing file corrupt ({path}): {e} — refusing "
              "to overwrite it")
        raise SystemExit(2)


def fixture_universe(run_dir, existing_codes=None):
    """The fixture universe for the board coverage audit (CP-19/B30).

    Same definition merge_main.py writes into verdicts.json: the six
    batch assignment eventIds, then the early overnight verdict ids,
    deduplicated in order. The booker copies it into codes.json so
    the audit still has a universe when a later writer rewrites
    verdicts.json without the key. Order: verdicts.json, then the
    existing codes.json, then the run folder assignments. Returns
    None when no source supplies one: absent stays absent, and the
    audit reports universe-not-supplied instead of guessing. A
    partial assignment set also returns None, never a partial
    universe that could read as complete.
    """
    def _clean(ids):
        if not isinstance(ids, list):
            return None
        out = list(dict.fromkeys(
            i for i in ids if isinstance(i, str) and i.strip()))
        return out or None

    def _read(path):
        # Tolerant: a corrupt source supplies no universe. It must
        # never abort the booker after codes are minted.
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            return doc if isinstance(doc, dict) else None
        except Exception:
            return None

    verdicts_doc = _read(os.path.join(run_dir, "verdicts.json")) or {}
    universe = _clean(verdicts_doc.get("fixture_universe_event_ids"))
    if universe:
        return universe
    universe = _clean((existing_codes or {}).get(
        "fixture_universe_event_ids"))
    if universe:
        return universe
    ids = []
    for i in range(1, 7):
        doc = _read(os.path.join(
            run_dir, "analysis_batches", "batch_%d.json" % i))
        if not doc or not isinstance(doc.get("eventIds"), list):
            return None
        ids.extend(doc["eventIds"])
    early = _read(os.path.join(run_dir, "early_verdicts.json"))
    if not early or not isinstance(early.get("verdicts"), list):
        return None
    ids.extend(v.get("eventId") for v in early["verdicts"]
               if isinstance(v, dict) and v.get("eventId"))
    return _clean(ids)


# --- single-owner lock (flock, held for the whole booking run) ---
class BookingLock:
    def __init__(self, path):
        self.path = path
        self.fd = None

    def __enter__(self):
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self.fd)
            self.fd = None
            print("booking already in progress — another booking run "
                  "holds the lock; minting NOTHING.")
            raise SystemExit(3)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
                self.fd = None
        return False


def _leg_key(leg):
    """Booking identity of one slip leg: eventId + exact triple
    (market name, specifier, outcome). The analysis-time market_id
    is not part of identity (SportyBet reassigns it), so the same
    triple under two ids binds once and reuses the result."""
    return (str(leg.get("eventId") or ""),
            str(leg.get("market") or ""),
            str(leg.get("specifier") or ""),
            str(leg.get("outcome") or ""))


def _build_reprice_ctx(run_dir, date):
    """F5c re-price context for one booking run (best-effort).

    {"fair_closes": ..., "lineup_shifts": {}, "lineup_status": {...}}.
    Fair closes come from the run-folder sharp_closing.json (F5a
    contract); lineup_status comes from the in-pipeline livescore
    packet (ok / not_available + reason per fixture). lineup_shifts
    is EMPTY in the morning booking call: computing a shift needs an
    expected-XI baseline to diff the confirmed XI against, and the
    morning pipeline carries none — the shift is supplied by the
    pre-kickoff pass (Phase C follow-up), never guessed here. Any
    failure returns a context with empty maps, never an exception —
    booking proceeds at live price.
    """
    ctx = {"fair_closes": {}, "lineup_shifts": {}, "lineup_status": {}}
    if _reprice_mod is not None:
        try:
            closes, note = _reprice_mod.load_fair_closes(run_dir)
            ctx["fair_closes"] = closes
            print(f"re-price: {note}")
        except Exception as e:
            print(f"re-price: fair-close load failed ({e}); "
                  "booking at live price")
    if _lineup_feed_mod is not None:
        packet_path = os.path.join(run_dir,
                                   f"livescore_packet_{date}.json")
        try:
            with open(packet_path, encoding="utf-8") as f:
                packet = json.load(f)
            live = (packet or {}).get("livescore") or {}
            for event_id in live:
                row = _lineup_feed_mod.lineups_from_livescore_packet(
                    packet, event_id)
                ctx["lineup_status"][str(event_id)] = (
                    "ok" if row.get("status") == "ok"
                    else "not_available: %s" % row.get("reason", "?"))
            n_ok = sum(1 for v in ctx["lineup_status"].values()
                       if v == "ok")
            print(f"re-price: livescore lineups for {len(live)} fixtures "
                  f"({n_ok} with a confirmed XI); shifts need an "
                  "expected-XI baseline (pre-kickoff pass), none applied")
        except FileNotFoundError:
            print("re-price: no livescore packet in run dir "
                  "(lineup status unavailable)")
        except Exception as e:
            print(f"re-price: livescore packet unreadable ({e})")
    return ctx


# --- D-21 booked display names (F-286) ---
# book_main_slips.py got these in PR #107; this booker is THE live
# booker (pipeline step 8) and its codes.json writing never did.
# The rules, ported from the sibling's merge_codes_doc /
# _validate_merged_codes / _display_name_for:
#   * the codes map is keyed by the BOOKED display name
#     (re-evaluated from the booked odds, never the analysis name);
#   * slips[] carries category = internal name + display_name;
#   * a merged-codes identity violation raises instead of writing
#     a lying file.


def _load_slips_config(config_arg):
    """The slips config for D-21 display names, or None.

    Same defaulting as book_main_slips.py: --config, else
    slips_config.json beside this script, else the live-files
    location. Unreadable or invalid -> None + a loud warning:
    the booker still books (display names fall back to the
    analysis name, the identity check is skipped) — a missing
    config must never block booking.
    """
    if _slip_builder_mod is None:
        return None
    path = config_arg
    if path is None:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "slips_config.json")
        live = os.path.expanduser(
            "~/workspace/goals/daily-oracle-report-pipeline/files/slips_config.json")
        path = here if os.path.exists(here) else live
    try:
        return _slip_builder_mod.load_config(path)
    except Exception as e:
        print(f"WARNING: slips config unreadable ({path}): {e} — "
              "display names fall back to analysis names (D-21)")
        return None


def _internal_name_for(log_key, internal_by_name):
    """The internal (config) name for one log key (D-21).

    The log key is the slips.json name (a display name); split
    parts keep their suffix on the internal name ("100 odds_part2"
    -> "hundred_odds_part2"). An unknown name stands as-is.
    """
    base, _, part = log_key.partition("_part")
    # Historical display names (Corners 10 before the 23 Dec 2026
    # rename to Corners Rush 10) are absent from the current
    # config display map, so fall back to the alias map or the
    # same slip reads as two identities and aliases survive.
    internal = (internal_by_name.get(base)
                or NATIVE_DISPLAY_TO_CATEGORY.get(base)
                or SLIP_DISPLAY_TO_NORMALIZED.get(base, base))
    if part:
        return f"{internal}_part{part}"
    return internal


def _canonical_slip_key(key, internal_by_name):
    """One identity for a slip across its two name forms (D-77, F-251).

    The journal and the booking file have been keyed BOTH ways: the
    display name ("3 odds", "Lottery ticket") and the internal
    snake_case name ("three_odds", "lottery_ticket"). Both forms name
    the same slip, and the 9 Dec wrong-program run proved an exact-key
    lookup misses across the forms: the legacy booker keyed
    "three_odds" while the journal held "3 odds", so the guard let it
    re-book. The canonical key is the internal name: a display name
    resolves through internal_by_name, an internal name stands as-is.
    Split parts ("<base>_partN") keep their suffix.
    """
    return _internal_name_for(key, internal_by_name)


def _entry_canon(key, entry, internal_by_name):
    """Canonical identity of one stored entry: its recorded
    category when present (an achieved-odds key such as
    "99.59 odds" resolves no other way once the slip renames
    again), else its key (PR #480 residual)."""
    if isinstance(entry, dict) and entry.get("category"):
        if entry["category"] == "singles_basket":
            # Each basket single is its own code and entry.
            # Category alone collapses all ten into one identity
            # and the alias drop deletes nine of them.
            idx = entry.get("singles_index")
            if not idx:
                tail = str(key or "").replace(
                    " ", "_").rsplit("_", 1)[-1]
                idx = int(tail) if tail.isdigit() else None
            if idx:
                return "singles_basket_%02d" % int(idx)
        return entry["category"]
    return _canonical_slip_key(key, internal_by_name)


def _lookup_by_canonical(entries, name, internal_by_name):
    """(key, entry) for one slip, matching either name form.

    Exact key first; otherwise the entry whose canonical identity
    matches the wanted name's canonical key. (None, None) when no
    form matches. entries is a {key: entry} map (journal slips, or
    an existing booking file's slips).
    """
    if name in entries:
        return name, entries[name]
    want = _canonical_slip_key(name, internal_by_name)
    for key, entry in entries.items():
        if _entry_canon(key, entry, internal_by_name) == want:
            return key, entry
    return None, None


def _drop_superseded_aliases(existing, new_names, internal_by_name,
                             protected_canons=()):
    """Drop stale alias entries for slips a re-book covers (D-77, F-252).

    existing is a {key: entry} map (an existing booking file's slips);
    new_names are the log keys the new run writes. An existing entry
    whose canonical key matches a new entry's canonical key but whose
    key DIFFERS from the new entry's key is a superseded alias (on
    9 Dec: "three_odds" beside the re-booked "3 odds") — it is dropped
    so the merged file holds exactly one entry per slip. Entries with
    no new counterpart are kept verbatim, and the new entry's own key
    is never dropped (the caller overwrites it by assignment).
    protected_canons are never dropped: the legacy booker passes its
    never_rebook canons, because its Overnight log entry can be the
    thin pool-empty entry and must never displace the good early-pass
    record. This booker passes none: its Overnight entry is the
    faithful carried record (F-244/F-259), so a thin alias IS
    superseded by it. Returns a new dict; the input is untouched.
    """
    def _canon(key, entry):
        # Category is the identity when stamped: an achieved-odds
        # key ("1.83 odds") resolves to no internal name, so keying
        # on the name alone left the stale canonical placeholder
        # ("3 odds", requested 0) beside the renamed entry
        # (16 Dec 2026 slip-merge FAIL).
        return _entry_canon(key, entry, internal_by_name)

    new_by_canon = {}
    items = (new_names.items() if isinstance(new_names, dict)
             else ((name, None) for name in new_names))
    for name, entry in items:
        new_by_canon.setdefault(
            _entry_canon(name, entry, internal_by_name), name)
    protected = set(protected_canons or ())
    kept = {}
    for key, entry in existing.items():
        canon = _entry_canon(key, entry, internal_by_name)
        new_key = new_by_canon.get(canon)
        if new_key is not None and key != new_key and canon not in protected:
            continue  # superseded alias for a re-booked slip
        kept[key] = entry
    return kept


def _internal_by_name(slips, display_by_internal):
    """Display/renamed name -> internal category for every slip.

    Config display names resolve too, not only today's slips.json
    names: a renamed slip ("1.83 odds") must supersede the stale
    config-name entry ("3 odds") a previous booking merged in,
    or the booking file holds both and checklist joins the stale
    empty one (16 Dec slip-merge/book-verify FAIL)."""
    out = {disp: internal for internal, disp
           in (display_by_internal or {}).items()}
    for slip in slips or []:
        nm = slip.get("name") or "?"
        out[nm] = slip.get("category") or out.get(nm, nm)
    return out


def _drop_stale_code_keys(codes, internal, disp, display_by_internal,
                          internal_by_name=None):
    """Drop codes-map keys naming this category under another name.

    A renamed booking ("2,169.46 odds") beside the stale config
    key ("20,000 odds": "") made checklist read the config key
    against the renamed booking entry (16 Dec book-verify). A key
    that is today's slips name for the category goes too when the
    booked display name differs again (PR #480 residual)."""
    config_disp = (display_by_internal or {}).get(internal)
    for key in list(codes or {}):
        if key != disp and (key in (internal, config_disp)
                            or (internal_by_name or {}).get(key)
                            == internal):
            del codes[key]
    return codes


def _drop_stale_booked_entries(slips_arr, categories,
                               internal_by_name=None):
    """codes.json slips[] without entries for categories that ship
    with no code this run, so the file never keeps claiming a
    superseded code (PR #480 residual). Legacy entries keyed by
    display name resolve through internal_by_name."""
    cats = set(categories or ())

    def _cat(s):
        return ((internal_by_name or {}).get(s.get("category"))
                or s.get("category")
                or (internal_by_name or {}).get(s.get("display_name")))

    return [s for s in slips_arr or []
            if not (isinstance(s, dict) and _cat(s) in cats)]


def _display_name_for(log_key, total_odds, cfg, internal_by_name):
    """The booked display name for one slip (D-21).

    Re-evaluated from the BOOKED odds, not the analysis odds — a
    slip in-band at analysis can fall below the floor at booking
    (10 Dec: 100-odds 88.77 -> 56.99). The log key is the
    slips.json name (a display name); the internal name resolves
    through internal_by_name first, because
    achieved_display_name keys on the internal name. Split parts
    ("<base>_partN") take the base slip's band and gain a part
    suffix; a part never occurs in practice (max 40 legs < the
    50-leg site cap) but the name must still be honest if it ever
    does. Without the module or the config, the base name stands
    (no rename) — booking never blocks on naming.
    """
    base, _, part = log_key.partition("_part")
    if base in NATIVE_DISPLAY_TO_CATEGORY:
        # Native display names stand as booked: no odds-band
        # rename ever overwrites a native category identity.
        disp = base
    elif _slip_builder_mod is not None and cfg is not None:
        internal = internal_by_name.get(base, base)
        disp, _renamed, _note = _slip_builder_mod.achieved_display_name(
            internal, total_odds, cfg)
    else:
        disp = base
    if part:
        return f"{disp} — Part {part}"
    return disp


def _would_be_total(log_key, slips_by_name, bound):
    """Product of the BOUND selections' odds for one slip (D-21).

    Used only when the log entry has no booked total (a faithful
    drop): the slip's achieved figure is the product of the legs
    that were actually bound and submitted, not the analysis
    total. Returns None when nothing bound (no achieved figure
    exists). Part names ("<base>_partN") resolve to the base slip
    — parts never occur in practice (max 40 legs < the 50-leg
    site cap). Only odds-target slips can be renamed by the
    figure this returns: achieved_display_name returns the config
    display for every other slip whatever the odds, so a
    never_rebook slip keeps its name here.
    """
    base, _, _part = log_key.partition("_part")
    slip = slips_by_name.get(base)
    if not slip:
        return None
    total = 1.0
    n = 0
    for leg in slip.get("legs") or []:
        got = bound.get(_leg_key(leg))
        sel = got[0] if got else None
        if sel is None:
            continue
        total *= sel["odds"]
        n += 1
    if not n:
        return None
    return round(total, 2)


def _booked_leg_key(v):
    """Booked leg identity with specifier, shared with acceptance."""
    if _slip_builder_mod is not None:
        return _slip_builder_mod.booked_leg_key(v)
    return (v.get("eventId"), str(v.get("bound_market") or ""),
            str(v.get("bound_specifier") or ""),
            str(v.get("bound_outcome") or ""))


def _validate_merged_codes(log, order, display, merged_codes):
    """Run slip_builder.validate_product_identity on the merged
    codes (D-21). Products are keyed by internal name; the codes
    map's display keys resolve through the booked display names
    (renamed slips) and the config display map. Codes carried in
    the file that belong to no morning product (early-pass extras)
    are their own products, keyed by their name. Raises ValueError
    on any violation — the caller must not write the file. Skipped
    (with a warning) when slip_builder is unavailable — booking
    never blocks on the check.

    NOTE on the sibling: book_main_slips.py's version iterates
    ``for disp_name, cat in display.items()`` where display is
    {internal: config-display}, so it maps internal -> display —
    the wrong way round for a display->category lookup (a legacy
    internal-name key for the same product with the same code
    would raise there). This port maps config-display -> internal,
    per this docstring; the sibling is left as-is (aligning it is
    a separate job).
    """
    if _slip_builder_mod is None:
        print("WARNING: slip_builder unavailable — merged-codes "
              "identity check skipped (D-21)")
        return
    disp_to_cat = {}
    for name in order:
        entry = log["slips"].get(name) or {}
        _disp_cat = _slip_builder_mod.canonical_product_category(
            entry, name)
        disp_to_cat[entry.get("display_name")
                    or display.get(entry.get("category") or name, name)] = \
            _disp_cat
    for cat, disp_name in display.items():
        disp_to_cat.setdefault(disp_name, cat)
    # Booking drops can make categories converge to one identical
    # leg set after slip construction. Canonicalise before codes are
    # written: one category claims the code, every other category is
    # alias disclosure only and is removed from the codes map. The
    # old auto shared flag allowed two category claims on one code.
    _aliases = _slip_builder_mod.canonicalise_identical_code_claims(
        list(log["slips"].items()), leg_key=_booked_leg_key)
    for _alias in _aliases:
        for _key in (_alias.get("alias_display_name"),
                     _alias.get("alias_name")):
            _value = (merged_codes or {}).get(_key) if _key else None
            _plain_claim = isinstance(_value, str) or (
                isinstance(_value, (list, tuple))
                and all(isinstance(item, str) for item in _value))
            if _key and _plain_claim and [part.upper() for part in
                         _slip_builder_mod.code_parts(_value)] \
                    == [str(_alias["code"]).upper()]:
                merged_codes.pop(_key, None)
    for _alias in _aliases:
        for _key in list((merged_codes or {}).keys()):
            _cat = disp_to_cat.get(_key) or \
                _slip_builder_mod.canonical_product_category({}, _key)
            if _cat != _alias.get("alias_category"):
                continue
            _value = merged_codes.get(_key)

            def _explicit_dict(item):
                if isinstance(item, dict):
                    return bool(item.get("status")
                                or item.get("code_claim") is True
                                or item.get("code_claim") is False)
                if isinstance(item, (list, tuple)):
                    return any(_explicit_dict(child) for child in item)
                return False

            _parts = [part.upper()
                      for part in _slip_builder_mod.code_parts(_value)]
            if (_parts and not _explicit_dict(_value)
                    and set(_parts) == {str(_alias["code"]).upper()}):
                merged_codes.pop(_key, None)
    products = []
    for name in order:
        entry = log["slips"].get(name) or {}
        _cat = _slip_builder_mod.canonical_product_category(
            entry, name)
        products.append({
            "category": _cat,
            "name": name if entry.get("category") == "singles_basket" else (entry.get("display_name")
                    or display.get(entry.get("category") or name, name)),
            "code": entry.get("code") or "",
            "legs": entry.get("booked_legs") or None,
            "shared_identical_leg_set": bool(
                entry.get("shared_identical_leg_set")),
            "alias_of": entry.get("alias_of"),
            "canonical_category": entry.get("canonical_category"),
            "alias_categories": entry.get("alias_categories") or [],
            "alias_disclosure": entry.get("alias_disclosure"),
            "code_claim": entry.get("code_claim"),
        })
    order_cats = {p["category"] for p in products}
    aggregate_codes = set()
    numbered_codes = set()
    for disp_name, code in (merged_codes or {}).items():
        cat = disp_to_cat.get(disp_name) or \
            _slip_builder_mod.canonical_product_category({}, disp_name)
        parts = {part.upper() for part in _slip_builder_mod.code_parts(code)}
        if cat == "singles_basket":
            aggregate_codes.update(parts)
        elif str(cat or "").startswith("singles_basket_"):
            numbered_codes.update(parts)
    overlap = aggregate_codes & numbered_codes
    if overlap:
        raise ValueError(
            "D-21 product-identity violation in codes.json: "
            "Singles Basket aggregate and numbered keys both claim "
            + ", ".join(sorted(overlap))
            + "; keep one basket presentation")
    product_codes = {}
    for row in products:
        if row.get("code"):
            product_codes.setdefault(row["category"], set()).add(
                str(row["code"]).strip().upper())
    for disp_name, code in (merged_codes or {}).items():
        cat = disp_to_cat.get(disp_name) or \
            _slip_builder_mod.canonical_product_category({}, disp_name)
        parts = _slip_builder_mod.code_parts(code)
        def _flatten(item):
            if isinstance(item, (list, tuple)):
                leaves = []
                for child in item:
                    leaves.extend(_flatten(child))
                return leaves
            return [item]

        for code in _flatten(code):
            parts = _slip_builder_mod.code_parts(code)
            if isinstance(code, dict) and (
                    str(code.get("status") or "").strip().lower() == "alias"
                    or code.get("code_claim") is False):
                disclosure = str(code.get("alias_disclosure") or "").lower()
                alias_rows = [row for row in products
                              if row["category"] == cat
                              and row.get("code_claim") is False]
                def _named_category(value):
                    if not isinstance(value, str):
                        return None
                    text = value.strip().lower().replace(
                        " ", "_").replace("-", "_")
                    return _slip_builder_mod.canonical_product_category({}, text)

                canonical_categories = {
                    _named_category(row.get("alias_of"))
                    or _named_category(row.get("canonical_category"))
                    for row in alias_rows}
                named_fields = [
                    _named_category(code.get(field))
                    for field in ("alias_of", "canonical_category")
                    if code.get(field)]
                if alias_rows and code.get("code_claim") is False \
                        and isinstance(
                            code.get("alias_disclosure"), str) \
                        and (code.get("status") in (None, "")
                             or (isinstance(code.get("status"), str)
                                 and code.get("status").strip().lower()
                                 == "alias")) \
                        and named_fields and all(
                            field in canonical_categories
                            for field in named_fields) and all(
                        part.upper() in product_codes.get(cat, set())
                        and part.lower() in disclosure
                        and "not a separate category claim" in disclosure
                        for part in parts):
                    continue
                raise ValueError(
                    "D-21 product-identity violation in codes.json: "
                    "codes map alias %s does not match a proven booking "
                    "alias disclosure" % cat)
            if isinstance(code, dict) and "code_claim" in code \
                    and code.get("code_claim") is not True \
                    and code.get("code_claim") is not False:
                raise ValueError(
                    "D-21 product-identity violation in codes.json: "
                    "codes map entry %s carries a malformed code_claim "
                    "value; it must be exactly true or false" % cat)
            if isinstance(code, dict) and (
                    str(code.get("status") or "").strip().lower()
                    not in ("", "alias")
                    or code.get("code_claim") is True) and any(
                    row["category"] == cat
                    and row.get("code_claim") is False
                    for row in products):
                raise ValueError(
                    "D-21 product-identity violation in codes.json: "
                    "codes map claim %s is only a proven alias "
                    "disclosure, not a category claim" % cat)
            if any(row["category"] == cat
                   and row.get("code_claim") is False
                   for row in products) and not (
                    isinstance(code, dict)
                    and (str(code.get("status") or "").strip().lower()
                         == "alias"
                         or code.get("code_claim") is False)) and any(
                    part.upper() in product_codes.get(cat, set())
                    for part in parts):
                raise ValueError(
                    "D-21 product-identity violation in codes.json: "
                    "codes map alias %s mixes a plain claim leaf with "
                    "its alias disclosure; never two category claims "
                    "on one code" % cat)
            if cat in order_cats:
                for part in parts:
                    if part.upper() not in product_codes.get(cat, set()):
                        products.append({
                            "category": cat, "name": disp_name,
                            "code": part, "legs": None})
                continue
            if cat == "singles_basket" and any(
                    category.startswith("singles_basket_")
                    for category in order_cats):
                numbered_codes = set()
                for category, codes in product_codes.items():
                    if category.startswith("singles_basket_"):
                        numbered_codes.update(codes)
                stale = [part for part in parts
                         if part.upper() not in numbered_codes]
                if stale:
                    raise ValueError(
                        "D-21 product-identity violation in codes.json: "
                        "Singles Basket aggregate carries stale code "
                        + ", ".join(stale)
                        + " with no numbered single owner; keep one "
                        "basket presentation")
                continue
            for part in _slip_builder_mod.code_parts(code):
                products.append({"category": cat or disp_name,
                                 "name": disp_name, "code": part,
                                 "legs": None})
    problems = _slip_builder_mod.validate_product_identity(
        products, leg_key=_booked_leg_key)
    if problems:
        raise ValueError("D-21 product-identity violation in codes.json: "
                         + "; ".join(problems))


def _bind_decision(sel, reason):
    """The audit decision for one leg from its bind outcome (D-77).

    bound / not_offered / suspended / fetch_failed / kickoff_too_close /
    already_started / no_event_id / repriced_drop, else "dropped".
    """
    if sel is not None:
        return "bound"
    if not reason:
        return "dropped"
    if reason == "BOOK_AS_NOT_OFFERED":
        return "not_offered"
    if reason == "suspended":
        return "suspended"
    if reason == "kickoff_too_close":
        return "kickoff_too_close"
    if reason == "no_event_id":
        return "no_event_id"
    if reason.startswith("fetch_failed"):
        return "fetch_failed"
    if reason.startswith("already_started"):
        return "already_started"
    if reason.startswith("repriced"):
        return "repriced_drop"
    return "dropped"


def build_bind_audit(bound, event_cache, slips, date, booker, mode):
    """The bind audit for one booking run (D-77).

    One record per unique leg: the slip(s) carrying it, the analysed
    leg, the decision, the raw drop reason, and the LIVE response
    state that decided it — how the event resolved, whether the event
    payload was found, the bound line when bound, and, for a dropped
    leg, the markets the event actually offered (id / name /
    specifier). That snapshot is what the 9 Dec investigation lacked:
    the exact 02:42 response for the MC Alger leg was never persisted,
    so absent-vs-no-specifier was unprovable after the fact. A bound
    leg records its bound line, not the offered list, to keep the file
    small. Pure function: no I/O, no network.
    """
    slip_names = {}
    for slip in slips or []:
        for leg in slip.get("legs") or []:
            slip_names.setdefault(_leg_key(leg), []).append(
                slip.get("name") or "?")
    records = []
    by_decision = {}
    for key, (sel, reason, audit, leg) in bound.items():
        decision = _bind_decision(sel, reason)
        by_decision[decision] = by_decision.get(decision, 0) + 1
        eid = str(leg.get("eventId") or "")
        data = (event_cache.get(eid) or {}).get("data") \
            if isinstance(event_cache.get(eid), dict) else None
        event_found = bool(data)
        rec = {
            "slips": slip_names.get(key, []),
            "eventId": eid,
            "match": f"{leg.get('home')} v {leg.get('away')}",
            "market": leg.get("market"),
            "outcome": leg.get("outcome"),
            "specifier": leg.get("specifier"),
            "market_id": str(leg.get("market_id") or ""),
            "analysed_odds": leg.get("odds"),
            "decision": decision,
            "reason": reason,
            "resolve_how": (audit or {}).get("resolve_how"),
            "resolve_score": (audit or {}).get("resolve_score"),
            "event_found": event_found,
            "market_bound": bool((audit or {}).get("market_bound")),
            "bound_market_id": (audit or {}).get("bound_market_id"),
            "bound_specifier": sel.get("specifier") if sel else None,
            "bound_outcome_id": sel.get("outcomeId") if sel else None,
            "live_odds": sel.get("odds") if sel else None,
            "offered_markets": None,
            "name_mismatch": (audit or {}).get("name_mismatch"),
            "reprice": (audit or {}).get("reprice"),
        }
        if sel is None and event_found:
            rec["offered_markets"] = [
                {"id": str(m.get("id") or ""),
                 "name": m.get("name"),
                 "specifier": m.get("specifier")}
                for m in data.get("markets") or []]
        records.append(rec)
    n_bound = by_decision.get("bound", 0)
    return {
        "date": date,
        "booker": booker,
        "mode": mode,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "legs": len(records),
        "bound": n_bound,
        "dropped": len(records) - n_bound,
        "by_decision": by_decision,
        "records": records,
    }


def write_bind_audit(out_dir, date, mode, audit):
    """Write the bind audit to a NEW file per run (D-77).

    bind_audit_<date>_<HHMMSS>Z_<mode>.json in out_dir; on a
    same-second collision a -2/-3 suffix is added. The audit never
    overwrites the booking file (or any earlier audit). Returns the
    path written.
    """
    stamp = datetime.now(timezone.utc).strftime("%H%M%S")
    base = f"bind_audit_{date}_{stamp}Z_{mode}"
    path = os.path.join(out_dir, base + ".json")
    n = 2
    while os.path.exists(path):
        path = os.path.join(out_dir, f"{base}-{n}.json")
        n += 1
    atomic_write_json(path, audit)
    return path


def main():
    ap = argparse.ArgumentParser(
        description="Book slips on Bookie Nigeria via the API "
                    "(E3 share codes). Codes only — never log in, "
                    "never stake money.")
    ap.add_argument("--run-dir", default=None,
                    help="run folder holding slips.json (default: "
                    "today's folder in Africa/Lagos)")
    ap.add_argument("--dry-run", action="store_true",
                    help="resolve every leg and print the bookAs it "
                    "WOULD post; never POST to /orders/share")
    ap.add_argument("--book", action="store_true",
                    help="bind and mint share codes")
    ap.add_argument("--verify-codes", action="store_true",
                    help="reload-verify every code in codes.json by "
                    "share-read (GET only, no POST)")
    ap.add_argument("--force", action="store_true",
                    help="re-book slips that already have a journaled "
                         "code; never overrides the suite gate")
    ap.add_argument("--suite-gate", action="store_true",
                    help="check the recorded suite result only; "
                         "exit 0 green, exit 2 stop")
    ap.add_argument("--record-suite-log", default=None,
                    help="suite log to record into the run folder, "
                         "then apply the suite gate")
    ap.add_argument("--suite-exit-code", type=int, default=None,
                    help="exit code of the suite run being recorded")
    ap.add_argument("--suite-dir", default=None,
                    help="directory the suite ran in (repo checkout)")
    ap.add_argument("--journal", default=None,
                    help="booking journal path (default: "
                    "booking_<date>_journal.json in the run folder)")
    ap.add_argument("--out-dir", default=None,
                    help="output dir for booking_<date>.json and "
                    "codes.json (default: the run folder)")
    ap.add_argument("--config", default=None,
                    help="slips config path (default: slips_config.json next "
                    "to this script, else the live-files location)")
    ap.add_argument("--lock-hold-secs", type=int, default=0,
                    help="TEST ONLY: hold the booking lock this many "
                    "seconds after acquiring it, then exit")
    args = ap.parse_args()
    if args.run_dir:
        run_dir = args.run_dir
    else:
        today = datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")
        run_dir = os.path.expanduser(f"~/workspace/daily-runs/{today}")
    # The folder label may carry a suffix (2026-12-23-fresh). The
    # booking file, journal and every dated artifact carry the
    # calendar date, or the checklist looks for names the booker
    # never wrote (23 Dec 2026 fresh board seam).
    date = _run_date.run_date(run_dir)
    # Suite record and gate modes mint nothing; they mirror the
    # early and main bookers exactly, so the pipeline can record
    # and check the suite through this booker as well as through
    # suite_gate.py itself.
    if args.record_suite_log:
        if args.suite_exit_code is None or not args.suite_dir:
            ap.error("--record-suite-log needs --suite-exit-code "
                     "and --suite-dir")
        log_path = args.record_suite_log
        if not os.path.isabs(log_path):
            log_path = os.path.join(run_dir, log_path)
        try:
            rec = record_suite_result(run_dir, log_path,
                                      args.suite_exit_code,
                                      args.suite_dir)
        except SuiteRecordRefused as exc:
            print(f"suite record: STOP, {exc}")
            return 2
        print(f"suite record: {rec['status']} "
              f"({rec.get('result_line') or 'no result line'}) "
              f"in {os.path.join(run_dir, SUITE_RECORD_NAME)}")
        return 0 if suite_gate_or_stop(run_dir) else 2
    if args.suite_gate:
        return 0 if suite_gate_or_stop(run_dir) else 2
    # Suite stop rule: the minting path refuses before the output
    # folder is created, before the booking lock and journal,
    # and before any fixture listing, live binding or share-code
    # request, so a stopped run writes and mints nothing and the
    # printed reason is the record of the refusal. --force never
    # overrides it. The modes that mint nothing stay ungated,
    # exactly as in the early and main bookers: dry-run previews,
    # verify-codes only reads back minted codes, and the
    # lock-hold test mode only holds the lock and exits. A
    # --book run combined with one of those modes takes that
    # mode's path below and never reaches minting, and --book
    # with --dry-run is refused as mutually exclusive below.
    _mints = (args.book and not args.dry_run
              and not args.verify_codes and not args.lock_hold_secs)
    if _mints and not suite_gate_or_stop(run_dir):
        return 2
    generation_id = None
    if (args.book or args.dry_run) and not args.verify_codes \
            and not args.lock_hold_secs:
        # Resolve one board generation before output folder,
        # journal, listing, binding or minting. A mixed board
        # must mint nothing, never mint first and fail while
        # writing booking or codes records.
        try:
            generation_id = board_generation.resolve_from_files(
                run_dir, ("verdicts.json", "slips.json",
                          "arbiter_record.json", "release_gate.json",
                          "suite_result.json"))
            _out_dir = args.out_dir or run_dir
            _journal = args.journal or \
                _run_date.default_journal_path(run_dir)
            _carried_paths = [_journal]
            for _folder in (run_dir, _out_dir):
                if not os.path.isdir(_folder):
                    continue
                _carried_paths.extend(
                    os.path.join(_folder, name)
                    for name in ("codes.json", "early_codes.json",
                                 "early_booking.json"))
                _carried_paths.extend(
                    os.path.join(_folder, name)
                    for name in sorted(os.listdir(_folder))
                    if name.startswith("booking_")
                    and name.endswith(".json"))
            carried = board_generation.conflict_in_paths(
                _carried_paths)
            if carried:
                raise board_generation.GenerationConflict(
                    "carried booking record records a generation "
                    "conflict: %s" % carried)
        except board_generation.GenerationConflict as exc:
            print("FATAL: generation identity conflict, "
                  "booking refused: %s" % exc)
            return 2
    if args.book or args.dry_run:
        try:
            require_slip_gate()
        except RuntimeError as e:
            ap.exit(2, f"book_slips_api: {e}\n")
    out_dir = args.out_dir or run_dir
    os.makedirs(out_dir, exist_ok=True)
    journal_path = args.journal or _run_date.default_journal_path(run_dir)
    lock_path = os.path.join(run_dir, "booking.lock")

    if args.verify_codes:
        # Read-only verification of already-minted codes (no lock
        # needed: nothing is minted here).
        codes_path = os.path.join(run_dir, "codes.json")
        codes_doc = _load_existing_json(codes_path)
        if not codes_doc:
            print(f"no codes.json at {codes_path}")
            return 1
        slips_arr = codes_doc.get("slips") or []
        codes_map = codes_doc.get("codes") or {}
        ok_all, checked = True, 0
        for entry in slips_arr:
            code = (entry or {}).get("code")
            # D-21 (F-286): the user reads the display name, so it
            # is the label; the internal name is the fallback for
            # pre-D-21 entries that carry no display_name.
            name = ((entry or {}).get("display_name")
                    or (entry or {}).get("category") or "?")
            want_legs = (entry or {}).get("legs")
            want_total = (entry or {}).get("combined_odds")
            if not code:
                print(f"  {name}: no code recorded — skipped")
                continue
            checked += 1
            # These codes were booked hours ago: the reload total
            # resolves live/in-play odds for kicked-off legs and
            # drifts from the booked total, so the total is reported
            # but not failed on here. The leg count (the trim check)
            # is the binding assertion for old codes.
            ok, detail = verify_code(code, want_legs or 0, want_total,
                                     check_total=False)
            status = "OK" if ok else "MISMATCH"
            if not ok:
                ok_all = False
            drift = ""
            if detail.get("reload_total") is not None and want_total:
                pct = (detail["reload_total"] / want_total - 1) * 100
                drift = f" (reload total {detail['reload_total']} vs booked {want_total}, {pct:+.1f}%)"
            print(f"  {name}: {code} reload {detail.get('reload_legs')} legs "
                  f"total {detail.get('reload_total')} — {status}"
                  + (f" ({detail.get('mismatch')})" if detail.get("mismatch") else "")
                  + (f" ({detail.get('error')})" if detail.get("error") else "")
                  + drift)
        # Also verify any codes in the map that have no slips entry.
        # D-21 (F-286): map keys are BOOKED display names, so a key
        # is known when it matches either the category or the
        # display_name of a slips entry — checking the category
        # alone re-verified every display-named key as a second
        # "map only" product.
        known_keys = set()
        for e in slips_arr:
            if not isinstance(e, dict):
                continue
            if e.get("category"):
                known_keys.add(e["category"])
            if e.get("display_name"):
                known_keys.add(e["display_name"])
        for name, code in codes_map.items():
            if code and name not in known_keys:
                checked += 1
                ok, detail = verify_code(code, 0, None)
                print(f"  {name}: {code} (map only) reload "
                      f"{detail.get('reload_legs')} legs — "
                      f"{'OK' if ok else 'MISMATCH'}")
                if not ok:
                    ok_all = False
        print(f"verify-codes: {checked} codes checked, "
              f"{'ALL OK' if ok_all else 'MISMATCHES FOUND'}")
        return 0 if ok_all else 1

    if not args.dry_run and not args.book:
        ap.error("nothing to do: pass --dry-run, --book, or --verify-codes")
    if args.dry_run and args.book:
        ap.error("--dry-run and --book are mutually exclusive")

    with BookingLock(lock_path):
        if args.lock_hold_secs:
            print(f"TEST: holding booking lock for {args.lock_hold_secs}s")
            time.sleep(args.lock_hold_secs)
            print("TEST: lock released, exiting without minting")
            return 0
        if args.book:
            # Shared journal lock: the legacy and early bookers
            # take the same lock, so two bookers on one journal
            # cannot lose entries to a last-writer-wins replace.
            _journal_lock = booking_journal.acquire_journal_lock(
                journal_path)
            _executing_head, _executing_detail = executing_head(fallback_dir=run_dir)
            print(_executing_detail)
            refuse_if_withheld(run_dir,
                               expected_head=_executing_head)
        # Journal load before slips, listing and binding
        # (lane727 c6): tombstone validation aborts a malformed
        # tombstone before binding, and the loaded journal is
        # the one the mint phase writes, never a second read.
        # Dry run loads read-only and aborts on a corrupt
        # journal too, fail closed.
        journal = load_journal(journal_path)
        slips_doc, slips = load_slips(run_dir)
        slips = expand_singles_basket(slips)
        # D-21 (F-286): the booked display names come from the slips
        # config (same defaulting as book_main_slips.py). The
        # internal name per slips.json entry: the entry's own
        # "category" (post-D-21 files) is authoritative; pre-D-21
        # files carry only the display name, which resolves through
        # the config display map.
        cfg = _load_slips_config(args.config)
        if _slip_builder_mod is not None and cfg is not None:
            display_by_internal = _slip_builder_mod.display_map(cfg)
        else:
            display_by_internal = {}
        display_to_internal = {d: i for i, d in
                               display_by_internal.items()}
        slips = booking_order_slips(slips, cfg, slips_doc)
        internal_by_name = _internal_by_name(
            slips, display_by_internal)
        slips_by_name = {s.get("name"): s for s in slips}
        print(f"run date: {date} (from run folder); journal: {journal_path}")
        print(f"slips.json: {len(slips)} slips")
        early = load_early_codes(run_dir)
        early_by_cat = {s.get("category"): s for s in early.get("slips") or []}
        early_booking = load_early_booking(run_dir)
        _eb_slips = early_booking.get("slips") or {}
        early_booking_by_cat = _eb_slips if isinstance(_eb_slips, dict) else {}
        booking_t0 = time.monotonic()
        # Fixture listing (once) for eventId verification / Dice fallback.
        print("fetching fixture listing (pcUpcomingEvents, timeline=24)...")
        listing, listing_error = fetch_listing_or_error(
            fetch_listing, dry_run=args.dry_run)
        if listing is None:
            print(f"FATAL: listing fetch failed: {listing_error}")
            return 1
        if listing_error:
            print(f"WARNING: listing fetch failed ({listing_error}); "
                  "dry run continues on an empty listing, legs bind "
                  "by slip eventId as unlisted")
        print(f"listing: {len(listing)} events")
        # F5c re-price context (best-effort; never blocks booking).
        reprice_ctx = _build_reprice_ctx(run_dir, date)
        # Deduplicate legs by (eventId, exact triple) for binding,
        # then prefetch each unique event once across all slips.
        event_cache = {}
        fetcher = EventFetcher(event_cache)
        bound = {}
        order = []
        _seen_keys = set()
        for slip in slips:
            name = slip.get("name") or "?"
            for leg in slip.get("legs") or []:
                key = _leg_key(leg)
                if key not in _seen_keys:
                    _seen_keys.add(key)
                    order.append((key, leg))
        print(f"unique legs to bind: {len(order)}")
        _prefetch_eids = []
        for _key, leg in order:
            _eid, _how, _score = resolve_event_id(leg, listing)
            if _eid:
                _prefetch_eids.append(_eid)
        _stats = fetcher.prefetch(_prefetch_eids,
                                  label="bind prefetch")
        print(f"bind prefetch done: {_stats['fetched']} fetched, "
              f"{_stats['cached']} cached, {_stats['errors']} "
              f"error(s), elapsed {_stats['elapsed']:.1f}s, "
              f"pacer interval {fetcher.pacer.interval:.2f}s")

        def bind_candidate(leg):
            """Bind one leg (cached by leg key) with the F-311 fetch
            retry and the F-351 not-offered re-check. The re-check
            evicts the cached event payload, so it is a real fresh
            fetch -- exact bookAs on both attempts."""
            key = _leg_key(leg)
            if key in bound:
                sel, reason, audit, _leg = bound[key]
                return sel, reason, audit
            attempts = [0]

            def _bind_once():
                attempts[0] += 1
                # Retry and not-offered recheck both refetch fresh
                # through the pacer: exact triple on both attempts,
                # no serial PACE sleep.
                return bind_leg(leg, event_cache, listing,
                                reprice_ctx, fetcher=fetcher,
                                force_fetch=attempts[0] > 1)

            def _bind_with_fetch_retry():
                if _slip_eligibility_mod is not None:
                    return _slip_eligibility_mod.bind_with_one_retry(
                        _bind_once)
                return _bind_once()

            sel, reason, audit = bind_with_not_offered_recheck(
                leg, lambda _leg: _bind_with_fetch_retry())
            bound[key] = (sel, reason, audit, leg)
            return sel, reason, audit

        _bind_t0 = time.monotonic()
        for _i, (key, leg) in enumerate(order, 1):
            bind_candidate(leg)
            if _i == len(order) or _i % 25 == 0:
                print(format_progress(
                    "bind legs", _i, len(order),
                    time.monotonic() - _bind_t0))
        print(f"bind phase elapsed "
              f"{time.monotonic() - booking_t0:.1f}s "
              f"(listing + prefetch + bind)")

        # F-351 P0 booking backfill: after gone / buffer /
        # not-offered drops, refill each slip from the penalty-
        # ranked eligible pool (category definition respected)
        # until full / band floor, cap, or pool exhausted. The
        # 12 Dec board evaporated 143 -> 97 instances with no
        # refill and every band slip shipped below its floor.
        verdicts_for_pool = []
        try:
            with open(os.path.join(run_dir, "verdicts.json"),
                      encoding="utf-8") as _f:
                _vdoc = json.load(_f)
            verdicts_for_pool = (_vdoc.get("verdicts")
                                 if isinstance(_vdoc, dict)
                                 else _vdoc) or []
        except Exception as _e:
            print(f"backfill: verdicts.json unreadable ({_e}); "
                  "pool empty, shortfalls will be explicit")
        slips_by_category = {
            internal_by_name.get(s.get("name") or "?", s.get("name")): s
            for s in slips}
        final_slip_legs = {}
        slip_backfill = {}
        all_drop_instances = []
        for slip in slips:
            name = slip.get("name") or "?"
            category = internal_by_name.get(name, name)
            original_legs = list(slip.get("legs") or [])
            current, original_drops = [], []
            for leg in original_legs:
                sel, reason, audit, _l = bound[_leg_key(leg)]
                if sel is None:
                    original_drops.append({
                        "eventId": leg.get("eventId"),
                        "match": f"{leg.get('home')} v {leg.get('away')}",
                        "market": leg.get("market"),
                        "outcome": leg.get("outcome"),
                        "market_id": leg.get("market_id"),
                        "specifier": leg.get("specifier"),
                        "reason": reason, "stage": "bind",
                        "slip": name,
                        "analysed_kickoff_wat": leg.get("kickoff_wat"),
                        "live_estimate_start_time":
                            (audit or {}).get(
                                "live_estimate_start_time"),
                        "live_estimate_start_time_ms":
                            (audit or {}).get(
                                "live_estimate_start_time_ms"),
                        "not_offered_rechecked": bool(
                            (audit or {}).get(
                                "not_offered_rechecked")),
                        **_drop_audit(audit),
                        "reprice": (audit or {}).get("reprice")})
                elif name not in NEVER_REBOOK and \
                        _reprice_reason(
                            category, leg, float(sel["odds"])) \
                        is not None:
                    # Sanity fences at the bound price, judged
                    # before refill so the drop backfills instead
                    # of shipping short after the post-backfill
                    # gate. Reason recorded for drop_summary.
                    _drift, _analysed, _bound = \
                        _parity_mod.bind_drift(
                            leg, float(sel["odds"]))
                    original_drops.append({
                        "eventId": leg.get("eventId"),
                        "match": f"{leg.get('home')} v "
                        f"{leg.get('away')}",
                        "market": leg.get("market"),
                        "outcome": leg.get("outcome"),
                        "market_id": leg.get("market_id"),
                        "specifier": leg.get("specifier"),
                        "reason": _reprice_reason(
                            category, leg, float(sel["odds"])),
                        "stage": "bind", "slip": name,
                        "analysed_odds": _analysed,
                        "bound_odds": _bound,
                        "drift_pct": (round(_drift * 100.0, 1)
                                      if _drift is not None
                                      else None),
                        "admission_reasons": _parity_mod
                        .admission_reasons(
                            category, leg,
                            odds=float(sel["odds"])),
                        "analysed_kickoff_wat":
                            leg.get("kickoff_wat")})
                else:
                    current.append((leg, sel))
            # B1: exact-leg categories (Steady 2 = 2) never mint
            # past the contract, even from a stale builder. The
            # excess is a ledger drop; requested is the contract
            # count, and the excess rides in candidates_dropped
            # so requested + added + candidates - booked still
            # reconciles against unmatched.
            current, _exact_drops = enforce_exact_legs(
                name, category, current, cfg)
            original_drops = original_drops + _exact_drops
            _exact = exact_legs_for(category, cfg)
            info = {"added": [], "drops": [], "shortfall": None,
                    "candidates_dropped": len(_exact_drops),
                    "original_drops": original_drops,
                    "original_count": _exact or len(original_legs)}
            if name not in NEVER_REBOOK and original_legs:
                want, floor, ceiling, max_legs, halves_exempt, \
                    rank_mode = slip_target(category, slip, cfg)
                total_now = 1.0
                for _l, _s in current:
                    total_now *= float(_s["odds"])
                needs_refill = category != "singles_basket" and (bool(original_drops) or (
                    floor is not None and total_now < floor) or (
                    floor is None and len(current) < want))
                if needs_refill:
                    _slip_t0 = time.monotonic()
                    pool = backfill_pool_for_category(
                        category, verdicts_for_pool, cfg,
                        slips_by_category)
                    # Pre-bind reuse: fetch the first candidates'
                    # events in parallel under a per-slip soft
                    # budget; refill then binds from cache, and
                    # candidates past the cap or budget fetch on
                    # demand. Already-bound legs are cache hits.
                    if rank_mode == "calibrated_p":
                        _ranked_pool = sorted(
                            pool, key=lambda l: (
                                -(l.get("c_hat") if isinstance(
                                    l.get("c_hat"), (int, float))
                                  else l.get("confidence") or 0),
                                _penalty_rank_key(l)))
                    else:
                        _ranked_pool = sorted(
                            pool, key=_penalty_rank_key)
                    _cand_eids = []
                    for _cand in _ranked_pool:
                        _ceid = str(_cand.get("eventId") or "")
                        if _ceid and _ceid not in event_cache:
                            _cand_eids.append(_ceid)
                        if len(_cand_eids) >= 30:
                            break
                    if _cand_eids:
                        fetcher.prefetch(
                            _cand_eids,
                            label=f"backfill prefetch {name}",
                            deadline=(_slip_t0
                                      + BACKFILL_PREFETCH_BUDGET_S))
                    result = refill_slip(
                        current, pool, bind_candidate,
                        want_legs=want, max_legs=max_legs,
                        floor=floor, ceiling=ceiling,
                        halves_exempt=halves_exempt,
                        rank_mode=rank_mode,
                        leg_ok=_definition_predicate(category, cfg),
                        category=category, cfg=cfg,
                        exclude_event_ids={
                            d.get("eventId") for d in original_drops})
                    current = result["legs"]
                    info["added"] = result["added"]
                    info["drops"] = [dict(d, slip=name)
                                     for d in result["drops"]]
                    info["candidates_dropped"] = \
                        result["candidates_dropped"]
                    info["shortfall"] = result["shortfall"]
                    if info["added"]:
                        print(f"backfill {name}: +{len(info['added'])} "
                              f"leg(s) -> {len(current)} legs "
                              f"@{result['total_odds']}")
                    if info["shortfall"]:
                        print(f"backfill {name}: {info['shortfall']}")
                    print(f"backfill {name}: elapsed "
                          f"{time.monotonic() - _slip_t0:.1f}s "
                          f"(budget "
                          f"{BACKFILL_PREFETCH_BUDGET_S:.0f}s "
                          f"prefetch, on-demand after)")
            final_slip_legs[name] = current
            slip_backfill[name] = info
            all_drop_instances.extend(original_drops)
            all_drop_instances.extend(info["drops"])
            # _would_be_total / display naming must see final legs.
            slips_by_name[name] = dict(
                slip, legs=[l for l, _s in current])
        # Post-backfill re-validation gate: judge the FINAL
        # composition of every slip before anything is minted.
        _gate_drops = backfill_after_gate(
            final_slip_legs, slip_backfill, slips,
            internal_by_name, cfg,
            pool_fn=lambda _cat: backfill_pool_for_category(
                _cat, verdicts_for_pool, cfg, slips_by_category),
            binder=bind_candidate)
        all_drop_instances.extend(_gate_drops)
        for _slip in slips:
            _nm = _slip.get("name") or "?"
            slips_by_name[_nm] = dict(
                _slip, legs=[l for l, _s in
                             final_slip_legs.get(_nm, [])])
        # Cancelled-code tombstones (lane727 c6): judged for
        # every slip on its final bound leg set after the
        # post-backfill gate and before the bind audit write,
        # so a match refuses the whole run before any mint or
        # new file, force included. A recorded code that was
        # cancelled blocks beside its journal entry too.
        # Overnight never mints here and stays with the early
        # booker check. Dry run warns per matched slip below
        # and never claims it bookable.
        _tombstone_matches = {}
        for _slip in slips:
            _nm = _slip.get("name") or "?"
            if _nm in NEVER_REBOOK:
                continue
            _category = internal_by_name.get(_nm, _nm)
            _sels = [sel for _leg, sel in
                     final_slip_legs.get(_nm, [])]
            _jkey, _j = _lookup_by_canonical(
                journal["slips"], _nm, internal_by_name)
            _leg_hash = (booking_journal.leg_set_hash(
                _sels, category=_category) if _sels
                else (_j or {}).get("leg_set_hash")
                if _jkey is not None else None)
            _tomb = booking_journal.tombstone_match(
                journal, _category, generation_id, _leg_hash,
                recorded_code=(_j or {}).get("code")
                if _jkey is not None else None)
            if _tomb is not None:
                _tombstone_matches[_nm] = (_category, _tomb)
        if _tombstone_matches and args.book:
            for _nm in sorted(_tombstone_matches):
                _category, _tomb = _tombstone_matches[_nm]
                print(booking_journal.tombstone_refusal(
                    _tomb, _category, generation_id))
            try:
                _journal_lock.close()
            except Exception:
                pass
            return 2
        _drop_summary = drop_summary(all_drop_instances)
        print(f"drops: {_drop_summary['unique_tuples']} unique "
              f"tuple(s) / {_drop_summary['instances']} instance(s) / "
              f"{_drop_summary['fixtures']} fixture(s) "
              f"{_drop_summary['by_reason']}")
        # F-311: named drop notes for the delivered board — every leg
        # dropped at booking is named with its slip(s), reason, and
        # whether the fetch retry was attempted.
        booking_drop_notes = []
        if _slip_eligibility_mod is not None:
            _slip_names = {}
            for slip in slips:
                for leg in slip.get("legs") or []:
                    _slip_names.setdefault(_leg_key(leg), []).append(
                        slip.get("name") or "?")
            for key, (sel, reason, audit, leg) in bound.items():
                if sel is None:
                    booking_drop_notes.append(
                        _slip_eligibility_mod.booking_drop_note(
                            leg, reason, audit,
                            slips=_slip_names.get(key, [])))
            for _note in booking_drop_notes:
                print("  " + _note["note"])
        n_bound = sum(1 for s, _, _, _ in bound.values() if s is not None)
        print(f"bound: {n_bound}/{len(bound)}; "
              f"dropped: {len(bound) - n_bound}")
        n_repriced = sum(
            1 for _, _, a, _ in bound.values()
            if (a or {}).get("reprice", {}).get("action") == "reprice")
        n_redropped = sum(
            1 for _, _, a, _ in bound.values()
            if (a or {}).get("reprice", {}).get("action") == "drop")
        if n_repriced or n_redropped:
            print(f"re-price: {n_repriced} repriced, {n_redropped} dropped "
                  "(below fair close / adverse lineup)")
        for key, (sel, reason, audit, leg) in bound.items():
            if sel is None:
                print(f"  dropped: {leg.get('home')} v {leg.get('away')} "
                      f"[{leg.get('market')}: {leg.get('outcome')}] — {reason}"
                      + (f" (market bound to {audit.get('bound_market_id')})"
                         if audit.get("market_bound") else ""))
        # D-77: persist a bind audit for this run — per leg, the live
        # response state that decided it — so the next transient
        # (9 Dec: the exact 02:42 response for the MC Alger leg was
        # never persisted, and absent-vs-no-specifier was unprovable)
        # is diagnosable from the audit alone. A new file per run; it
        # never overwrites the booking file.
        _audit_mode = "book" if args.book else "dry-run"
        _audit = build_bind_audit(bound, event_cache, slips, date,
                                  "book_slips_api.py", _audit_mode)
        _audit["booking_drop_notes"] = booking_drop_notes
        _audit["drop_summary"] = _drop_summary
        _audit["drops"] = all_drop_instances
        _audit["backfill"] = {
            name: {"added": [l.get("eventId") for l in info["added"]],
                   "shortfall": info["shortfall"],
                   "original_count": info["original_count"]}
            for name, info in slip_backfill.items()}
        _audit_path = write_bind_audit(out_dir, date, _audit_mode, _audit)
        print(f"bind audit: {_audit_path}")
        if args.dry_run:
            print("\n--dry-run: bookAs each slip WOULD post (no E3 call) --")
            for slip in slips:
                name = slip.get("name") or "?"
                if name in NEVER_REBOOK:
                    e = early_by_cat.get(name)
                    print(f"{name}: SKIPPED (never_rebook; standing code "
                          f"{(e or {}).get('code') or 'none'})")
                    continue
                if name in _tombstone_matches:
                    _category, _tomb = _tombstone_matches[name]
                    print("WARNING: %s This slip is not "
                          "bookable." % (
                              booking_journal.tombstone_refusal(
                                  _tomb, _category,
                                  generation_id)))
                    continue
                sels = [sel for _leg, sel in
                        final_slip_legs.get(name, [])]
                _info = slip_backfill.get(name) or {}
                dropped = [({"home": d.get("match"), "away": "",
                             "market": d.get("market"),
                             "outcome": d.get("outcome")},
                            d.get("reason"))
                           for d in (_info.get("original_drops") or [])
                           + (_info.get("drops") or [])]
                total = 1.0
                for s in sels:
                    total *= s["odds"]
                print(f"{name}: WOULD BOOK {len(sels)}/"
                      f"{_info.get('original_count', len(sels))} "
                      f"legs total {round(total, 2)}"
                      + (f" — {_info['shortfall']}"
                         if _info.get("shortfall") else "")
                      + (f" (backfilled +{len(_info.get('added') or [])})"
                         if _info.get("added") else ""))
                for s in sels:
                    print(f"    {s['_match']} | {s['_market']} "
                          f"(id {s['_market_id']}) {s['_outcome']} "
                          f"@ {s['odds']} | outcomeId {s['outcomeId']} "
                          f"| gameId {s['gameId']}")
                for leg, reason in dropped:
                    print(f"    DROP {leg.get('home')} v {leg.get('away')} "
                          f"[{leg.get('market')}: {leg.get('outcome')}] — {reason}")
            print(f"drop summary: {_drop_summary}")
            print("dry-run OK: nothing posted, nothing journalled")
            return 0

        # --book: mint codes sequentially, journal each immediately.
        # The journal was loaded and tombstone-validated before
        # binding above; this phase writes that same record.
        # F-244: a journal-skipped slip keeps its recorded booking. The
        # journal holds code/odds only, so the legs come from the
        # existing booking file; writing booked_legs [] would leave the
        # shortfall unaccounted and the totals unrecomputable.
        _booking_path = os.path.join(out_dir, f"booking_{date}.json")
        _existing_booking = _load_existing_json(_booking_path) or {}
        _existing_slips = _existing_booking.get("slips") or {}
        log = {"date": date,
               "booked_at_utc": datetime.now(timezone.utc).isoformat(),
               "booker": "book_slips_api.py",
               "booking_drop_notes": booking_drop_notes,
               "drop_summary": _drop_summary,
               "drops": all_drop_instances,
               "slips": {}}

        def journal_drops(drops):
            """F-351: journal EVERY drop (bind, backfill, mint) with
            its live estimateStartTime, immediately and atomically.
            Deduplicated by slip+tuple+stage+reason so a re-run
            never double-counts an instance."""
            existing = journal.setdefault("drops", [])
            seen = {(d.get("slip"), _drop_tuple_key(d),
                     d.get("stage"), d.get("reason"))
                    for d in existing if isinstance(d, dict)}
            changed = False
            for d in drops or []:
                key = (d.get("slip"), _drop_tuple_key(d),
                       d.get("stage"), d.get("reason"))
                if key not in seen:
                    existing.append(dict(d))
                    seen.add(key)
                    changed = True
            if changed:
                journal["drop_summary"] = drop_summary(existing)
                atomic_write_json(journal_path, journal)

        def journal_code(name, code_info, n_legs, total,
                         verified=True, error=None, reload_detail=None,
                         booked_legs=None):
            # D-77: a re-book under the canonical name drops any alias
            # entry for the same slip (e.g. a snake_case key the legacy
            # booker wrote), so the journal never holds two keys for
            # one slip again. The replaced entry is captured first:
            # a different prior code becomes superseded history, and
            # verification truth rides in the journal so a skip can
            # never clean an unverified code.
            _existing = []
            for _k in list(journal["slips"]):
                if _entry_canon(
                        _k, journal["slips"][_k],
                        internal_by_name) == _canonical_slip_key(
                        name, internal_by_name):
                    _existing.append(journal["slips"][_k])
                    if _k != name:
                        del journal["slips"][_k]
            journal["slips"][name] = journal_code_record(
                _existing, code_info, n_legs, total,
                _display_name_for(name, total, cfg, internal_by_name),
                _internal_name_for(name, internal_by_name),
                verified=verified, error=error,
                reload_detail=reload_detail,
                booked_legs=booked_legs)
            atomic_write_json(journal_path, journal)

        def journal_ambiguous(name, error, requested):
            _existing = []
            for _k in list(journal["slips"]):
                if _entry_canon(
                        _k, journal["slips"][_k],
                        internal_by_name) == _canonical_slip_key(
                        name, internal_by_name):
                    _existing.append(journal["slips"][_k])
                    if _k != name:
                        del journal["slips"][_k]
            journal["slips"][name] = ambiguous_journal_record(
                name, error, requested,
                category=_internal_name_for(name, internal_by_name),
                existing=_existing)
            atomic_write_json(journal_path, journal)

        def book_one(name, legs):
            # D-77 (F-251): the journal guard matches EITHER name form.
            # The 9 Dec run was defeated by an exact-key lookup: the
            # journal held "3 odds" and the legacy booker asked for
            # "three_odds". The existing booking legs resolve the same
            # way, so a skip keeps the recorded booking verbatim
            # whichever form the file was keyed under.
            # F-244: a journal-skipped slip keeps its recorded
            # booking. The journal holds code/odds only, so the legs
            # come from the existing booking file (loaded above as
            # _existing_slips); writing booked_legs [] would leave the
            # shortfall unaccounted and the totals unrecomputable.
            _info = slip_backfill.get(name) or {}
            _requested = _info.get("original_count", len(legs))
            _backfill_added = list(_info.get("added") or [])
            # F-362: backfill candidates tried and dropped before
            # they could be added. They ride in unmatched but are
            # in neither requested nor backfill_added, so the
            # count is recorded explicitly on every entry for the
            # checklist identity requested + backfill_added +
            # backfill_candidates_dropped - booked == unmatched.
            _candidates_dropped = int(
                _info.get("candidates_dropped") or 0)
            _shortfall = _info.get("shortfall")
            _jkey, _j = _lookup_by_canonical(
                journal["slips"], name, internal_by_name)
            if _jkey is not None and journal_entry_blocks_retry(
                    _j, force=args.force) \
                    and _j.get("status") in (
                        "ambiguous", "intent", "pending"):
                log["slips"][name] = {
                    "code": None, "requested": _requested,
                    "booked": 0, "totalOdds": None, "booked_legs": [],
                    "unmatched": [],
                    "backfill_added":
                        list(_info.get("added") or []),
                    "backfill_candidates_dropped":
                        _candidates_dropped,
                    "error": "%s booking entry journaled; "
                             "NOT retried without Peter's decision"
                             % _j.get("status"),
                    "note": "skipped: %s journal entry kept"
                            % _j.get("status")}
                print(f"{name}: SKIPPED ({_j.get('status')} journal "
                      "entry; not retried without Peter's decision)")
                return
            if _jkey is not None and not args.force \
                    and _j.get("code"):
                # Journal skip with identity proof (security review
                # high finding 8). The old path kept recorded legs
                # and the verified flag on trust: a changed board or
                # a stale booking file could present an old code as
                # verified for legs it never contained. Now verified
                # survives only when the journal leg hashes match
                # the recorded booked legs and the current slip
                # legs. Otherwise the code is reload-proved against
                # the current bound legs, never re-minted, and
                # ships unverified until that proof lands.
                j = _j
                _ekey, _prev = _lookup_by_canonical(
                    _existing_slips, name, internal_by_name)
                prev = _prev if isinstance(_prev, dict) else {}
                prev_legs = prev.get("booked_legs")
                if not isinstance(prev_legs, list):
                    prev_legs = []
                prev_unmatched = prev.get("unmatched") or []
                _chunk = []
                for _leg in legs:
                    _sel = bound.get(_leg_key(_leg), (None,))[0]
                    if _sel is not None:
                        _chunk.append(_sel)
                _category = j.get("category") or _internal_name_for(
                    name, internal_by_name)
                _proof, _why = journal_skip_proof(
                    j, _chunk, prev_legs, category=_category)
                _base = {
                    "generation_id": j.get("generation_id"),
                    "_preserve_generation": True,
                    "code": j["code"],
                    "loadUrl": booking_links.load_url(
                        j["code"], j.get("loadUrl")),
                    "requested": _requested,
                    "booked": j["booked"],
                    "totalOdds": j["totalOdds"],
                    "unmatched": prev_unmatched,
                    "backfill_added":
                        prev.get("backfill_added") or [],
                    "backfill_candidates_dropped":
                        prev.get("backfill_candidates_dropped"),
                    "category": _category,
                    "display_name": j.get("display_name") or
                        prev.get("display_name"),
                    "superseded": j.get("superseded") or [],
                }
                if _proof:
                    log["slips"][name] = dict(
                        _base, generation_id=None,
                        _preserve_generation=False,
                        booked_legs=prev_legs, verified=True,
                        reload=j.get("reload") or prev.get("reload"),
                        error=None,
                        note="skipped: already journaled "
                             f"{j['code']}; leg identity hash proof")
                    print(f"{name}: SKIPPED (already journaled "
                          f"{j['code']}; identity proof)")
                    return
                if _chunk and len(_chunk) == j.get("booked") \
                        and len(_chunk) == len(legs):
                    _ok, _detail = verify_code(
                        j["code"], len(_chunk), j["totalOdds"],
                        want_selections=_chunk)
                    _records = booked_leg_records(_chunk)
                    if _ok:
                        # Reload proves identity: upgrade the
                        # journal entry with hashes so the next
                        # skip proves from the record alone.
                        j["verified"] = True
                        j["error"] = None
                        j["reload"] = _detail
                        j["category"] = _category
                        j["leg_identity_hash"] = leg_identity_hash(
                            _records, category=_category)
                        j["leg_set_hash"] = leg_set_hash(
                            _records, category=_category)
                        atomic_write_json(journal_path, journal)
                        # F-244: recorded legs stay verbatim
                        # when their leg-set identity is the
                        # reload-proved set; otherwise the
                        # proved current records ship.
                        try:
                            _keep_prev = bool(prev_legs) and \
                                leg_set_hash(
                                    prev_legs,
                                    category=_category) == \
                                j["leg_set_hash"]
                        except ValueError:
                            _keep_prev = False
                        log["slips"][name] = dict(
                            _base, generation_id=None,
                            _preserve_generation=False,
                            booked_legs=(prev_legs if _keep_prev
                                         else _records),
                            verified=True, reload=_detail, error=None,
                            note="already journaled; reload identity "
                                 "proof, no re-mint")
                        print(f"{name}: {j['code']} already "
                              "journaled; re-verify PASS "
                              "(no re-mint)")
                        return
                    _error = (
                        "%s; reload identity proof failed (%s); "
                        "not re-booked, duplicate mint refused"
                        % (_why, _detail.get("mismatch")
                           or _detail.get("error") or _detail))
                    j["verified"] = False
                    j["error"] = _error
                    j["reload"] = _detail
                    atomic_write_json(journal_path, journal)
                    log["slips"][name] = dict(
                        _base,
                        booked_legs=prev_legs or _records,
                        verified=False, reload=_detail,
                        error=_error,
                        note="already journaled; identity unproven, "
                             "no re-mint")
                    print(f"{name}: {j['code']} already journaled; "
                          "identity UNPROVEN (no re-mint)")
                    return
                _error = (
                    "%s; current legs do not bind to the journaled "
                    "leg count, so reload identity is unproven; "
                    "not re-booked, duplicate mint refused" % _why)
                log["slips"][name] = dict(
                    _base, booked_legs=prev_legs, verified=False,
                    reload=j.get("reload") or prev.get("reload"),
                    error=_error,
                    note="skipped: already journaled but identity "
                         "is unproven")
                print(f"{name}: SKIPPED (already journaled "
                      f"{j['code']}; identity unproven)")
                return
            # F-351/F-362: legs are the FINAL (post-backfill)
            # legs; unmatched carries every original drop, every
            # backfill-candidate drop and every mint drop. Only
            # the original + mint drops of counted legs balance
            # requested + backfill_added - booked; candidate
            # drops were never counted in either term, so the
            # checklist identity is requested + backfill_added +
            # backfill_candidates_dropped - booked == unmatched.
            sels = []
            pairs = []
            unmatched = [dict(d) for d in
                         (_info.get("original_drops") or [])
                         + (_info.get("drops") or [])]
            # Journal this slip's drops only once it actually
            # books: a journal-guard skip must leave the journal
            # byte-untouched (D-77).
            journal_drops(unmatched)
            for leg in legs:
                sel, reason, audit, _ = bound[_leg_key(leg)]
                if sel is None:
                    unmatched.append({"eventId": leg.get("eventId"),
                                      "match": f"{leg.get('home')} v {leg.get('away')}",
                                      "market": leg.get("market"),
                                      "outcome": leg.get("outcome"),
                                      "market_id": leg.get("market_id"),
                                      "specifier": leg.get("specifier"),
                                      "reason": reason, "stage": "bind",
                                      "slip": name,
                                      "analysed_kickoff_wat":
                                          leg.get("kickoff_wat"),
                                      "live_estimate_start_time":
                                          (audit or {}).get(
                                              "live_estimate_start_time"),
                                      "live_estimate_start_time_ms":
                                          (audit or {}).get(
                                              "live_estimate_start_time_ms"),
                                      "not_offered_rechecked": bool(
                                          (audit or {}).get(
                                              "not_offered_rechecked")),
                                      **_drop_audit(audit),
                                      "reprice": audit.get("reprice")})
                else:
                    sels.append(sel)
                    pairs.append((leg, sel))
            if len(pairs) < _requested and not _shortfall:
                _shortfall = (f"shortfall: ships {len(pairs)}/"
                              f"{_requested} legs after booking drops")
            if not sels:
                # F-245: a slip whose every leg vanished at booking is
                # a faithful drop, not a booking failure: the legs are
                # recorded in unmatched with their allowed reasons, no
                # code is created (a code with zero legs is never
                # created), and no "error" is set — the checklist's
                # book-verify exempts exactly this shape.
                log["slips"][name] = {"code": None, "requested": _requested,
                                      "booked": 0, "totalOdds": None,
                                      "booked_legs": [],
                                      "unmatched": unmatched,
                                      "backfill_added":
                                          [backfill_leg_record(l) for l in
                                           _backfill_added],
                                      "backfill_candidates_dropped":
                                          _candidates_dropped,
                                      "shortfall": _shortfall,
                                      "error": None,
                                      "note": "no picks could be mapped — "
                                              "slip dropped, no code"}
                print(f"{name}: NO CODE (0/{_requested} bound)")
                return
            # F-324/F-351: re-check every leg immediately before
            # minting; a mint-time drop is journalled with its live
            # estimateStartTime and the slip refills again --
            # bind -> drop -> backfill until full/band or the pool
            # exhausts. Never mint a sub-band slip silently.
            _mint_tried = set()
            while True:
                kept, mint_drops = [], []
                kept_pairs = []
                for _leg, s in pairs:
                    ok, reason = kickoff_recheck(s)
                    if ok:
                        kept.append(s)
                        kept_pairs.append((_leg, s))
                    else:
                        mint_drops.append({
                            "eventId": s["eventId"],
                            "match": s["_match"],
                            "market": s["_market"],
                            "outcome": s["_outcome"],
                            "market_id": s["_market_id"],
                            "specifier": s.get("specifier"),
                            "reason": reason, "stage": "mint",
                            "slip": name,
                            "analysed_kickoff_wat":
                                s.get("_analysed_kickoff_wat"),
                            "live_estimate_start_time":
                                s.get("_live_estimate_start_time"),
                            "live_estimate_start_time_ms":
                                s.get("_live_estimate_start_time_ms"),
                            "not_offered_rechecked": False,
                            "minutes_to_kickoff":
                                s.get("_minutes_to_kickoff"),
                            "kickoff_buffer_min":
                                s.get("_kickoff_buffer_min"),
                            "match_status": s.get("_match_status"),
                            "not_offered_first_reason": None,
                            "reprice": s.get("_reprice")})
                        print(f"  mint-time drop: {s['_match']} "
                              f"— {reason}")
                sels = kept
                pairs = kept_pairs
                if not mint_drops:
                    break
                unmatched.extend(mint_drops)
                all_drop_instances.extend(mint_drops)
                journal_drops(mint_drops)
                _mint_tried.update(d["eventId"] for d in mint_drops)
                _category = internal_by_name.get(name, name)
                _want, _floor, _ceiling, _max, _hex, _rank = \
                    slip_target(_category,
                                {"legs": [None] * _requested}, cfg)
                _pool = [] if _category == "singles_basket" else [l for l in backfill_pool_for_category(
                    _category, verdicts_for_pool, cfg,
                    slips_by_category)
                    if str(l.get("eventId") or "") not in _mint_tried]
                _current = list(pairs)
                _result = refill_slip(
                    _current, _pool, bind_candidate,
                    want_legs=_want, max_legs=_max, floor=_floor,
                    ceiling=_ceiling, halves_exempt=_hex,
                    rank_mode=_rank,
                    leg_ok=_definition_predicate(_category, cfg),
                    category=_category, cfg=cfg)
                _backfill_added.extend(_result["added"])
                _candidates_dropped += _result["candidates_dropped"]
                _new_drops = [dict(d, slip=name)
                              for d in _result["drops"]]
                unmatched.extend(_new_drops)
                all_drop_instances.extend(_new_drops)
                journal_drops(_new_drops)
                _shortfall = _result["shortfall"]
                pairs = list(_result["legs"])
                sels = [sel for _leg, sel in pairs]
                if not _result["added"]:
                    break
            # Slice B mint gate: mint drops/refill changed the
            # composition after the post-backfill gate; judge the
            # exact pairs about to mint, caps and overlap included.
            _others = {
                internal_by_name.get(_n, _n): _p
                for _n, _p in final_slip_legs.items() if _n != name}
            # A mint-gate drop backfills from the penalty pool
            # and re-gates, bounded, like a post-backfill gate
            # drop. Pool exhausted means the shortfall note below
            # stays explicit; the slip never mints gate-broken.
            for _gate_round in range(3):
                pairs, _mint_gate_drops, _mint_gate_record = \
                    gate_mint_pairs(
                        name, internal_by_name.get(name, name), pairs,
                        _requested, cfg, _others)
                if not _mint_gate_drops:
                    break
                unmatched.extend(_mint_gate_drops)
                all_drop_instances.extend(_mint_gate_drops)
                journal_drops(_mint_gate_drops)
                if len(pairs) >= _requested or _gate_round == 2:
                    _note = ("mint gate removed %d leg(s) (%s); ships "
                             "%d/%d" % (
                                 len(_mint_gate_drops),
                                 ", ".join(d["reason"] for d in
                                           _mint_gate_drops),
                                 len(pairs), _requested))
                    _shortfall = ((_shortfall + "; ") if _shortfall
                                  else "") + _note
                    print(f"mint gate {name}: {_note}")
                    break
                _category = internal_by_name.get(name, name)
                _want, _floor, _ceiling, _max, _hex, _rank = \
                    slip_target(_category,
                                {"legs": [None] * _requested}, cfg)
                _excluded = {d.get("eventId") for d in unmatched
                             if isinstance(d, dict)}
                _pool = [] if _category == "singles_basket" else [l for l in backfill_pool_for_category(
                    _category, verdicts_for_pool, cfg,
                    slips_by_category)
                    if str(l.get("eventId") or "")
                    not in {str(e) for e in _excluded}]
                _result = refill_slip(
                    list(pairs), _pool, bind_candidate,
                    want_legs=_requested,
                    max_legs=max(_max, _requested), floor=_floor,
                    ceiling=_ceiling, halves_exempt=_hex,
                    rank_mode=_rank,
                    leg_ok=_definition_predicate(_category, cfg),
                    category=_category, cfg=cfg,
                    exclude_event_ids=_excluded)
                _backfill_added.extend(_result["added"])
                _candidates_dropped += _result["candidates_dropped"]
                _new_drops = [dict(d, slip=name)
                              for d in _result["drops"]]
                unmatched.extend(_new_drops)
                all_drop_instances.extend(_new_drops)
                journal_drops(_new_drops)
                pairs = list(_result["legs"])
                if _result["added"]:
                    print(f"backfill after mint gate {name}: "
                          f"+{len(_result['added'])} leg(s) -> "
                          f"{len(pairs)} legs")
                if not _result["added"]:
                    _note = ("mint gate removed %d leg(s) (%s); "
                             "pool exhausted, ships %d/%d" % (
                                 len(_mint_gate_drops),
                                 ", ".join(d["reason"] for d in
                                           _mint_gate_drops),
                                 len(pairs), _requested))
                    _shortfall = ((_shortfall + "; ") if _shortfall
                                  else "") + _note
                    print(f"mint gate {name}: {_note}")
                    break
                if len(pairs) >= _requested \
                        and not _result["shortfall"]:
                    _shortfall = None
                elif _result["shortfall"]:
                    _shortfall = _result["shortfall"]
            final_slip_legs[name] = pairs
            if isinstance(_info.get("gate"), dict):
                _info["gate"].update(_mint_gate_record)
            sels = [sel for _leg, sel in pairs]
            if not sels:
                log["slips"][name] = {"code": None,
                                      "requested": _requested,
                                      "booked": 0, "totalOdds": None,
                                      "booked_legs": [],
                                      "unmatched": unmatched,
                                      "backfill_added":
                                          [backfill_leg_record(l) for l in
                                           _backfill_added],
                                      "backfill_candidates_dropped":
                                          _candidates_dropped,
                                      "shortfall": _shortfall,
                                      "error": None,
                                      "note": "all legs inside kickoff "
                                              "buffer at mint — no code"}
                print(f"{name}: NO CODE (kickoff buffer at mint)")
                return
            if isinstance(_mint_gate_record, dict) and \
                    _mint_gate_record.get("below_half"):
                # Peter discarded below-half suppression on
                # 24 Dec 2026. The slip mints under its
                # achieved name, which the gate record carries
                # as renamed_name. It is never an empty code
                # published silently.
                _bh = _mint_gate_record["below_half"]
                print(f"{name}: below half target at "
                      f"{_bh.get('achieved_odds')} odds against "
                      f"{_bh.get('target_odds')} target; minting "
                      f"under the achieved name "
                      f"{_mint_gate_record.get('renamed_name')!r}")
            def mint_failure_drops(chunk):
                drops = [
                    {"eventId": s["eventId"], "match": s["_match"],
                     "market": s["_market"], "outcome": s["_outcome"],
                     "market_id": s["_market_id"],
                     "specifier": s.get("specifier"),
                     "reason": "mint_failed: E3 POST ambiguous "
                               "after 3 attempts",
                     "stage": "mint", "slip": name,
                     "analysed_kickoff_wat":
                         s.get("_analysed_kickoff_wat"),
                     "live_estimate_start_time":
                         s.get("_live_estimate_start_time"),
                     "live_estimate_start_time_ms":
                         s.get("_live_estimate_start_time_ms"),
                     "not_offered_rechecked": False,
                     "minutes_to_kickoff": s.get("_minutes_to_kickoff"),
                     "kickoff_buffer_min": s.get("_kickoff_buffer_min"),
                     "match_status": s.get("_match_status"),
                     "not_offered_first_reason": None,
                     "reprice": s.get("_reprice")}
                    for s in chunk]
                # The booking entry, journal drops and run drop
                # summary must tell the same story. Mint failures
                # previously reached only the booking entry.
                journal_drops(drops)
                all_drop_instances.extend(drops)
                return drops

            # Split above the 50-leg site cap into sequential parts.
            parts = [sels[i:i + MAX_LEGS_PER_SLIP]
                     for i in range(0, len(sels), MAX_LEGS_PER_SLIP)]
            for pi, chunk in enumerate(parts):
                part_name = name if len(parts) == 1 else f"{name}_part{pi + 1}"
                try:
                    code_info, resp = create_code(chunk)
                except Exception as e:
                    # F-258 (10 Dec 2026): an ambiguous E3 failure is a
                    # faithful drop, not a booked slip — the chunk was
                    # SUBMITTED, never confirmed. Record booked 0 and
                    # the chunk legs in unmatched (a bind_error: reason
                    # is in the checklist's allowed set); keep the error
                    # as the reason for the drop. Never re-attempt the
                    # POST (ambiguity rule). The chunk legs are the
                    # bound selections, so their fields are the
                    # underscore keys (match/market/outcome/market_id)
                    # and the re-price record is _reprice — the plain
                    # names (match, bound_market, ...) do not exist
                    # on a selection (as in the booked_legs
                    # construction below).
                    log["slips"][part_name] = {
                        "code": None, "requested": _requested,
                        "booked": 0, "totalOdds": None,
                        "booked_legs": [],
                        "unmatched": unmatched + mint_failure_drops(chunk),
                        "backfill_added":
                            [backfill_leg_record(l) for l in
                             _backfill_added],
                        "backfill_candidates_dropped":
                            _candidates_dropped,
                        "error": f"{type(e).__name__}: {e}"}
                    journal_ambiguous(part_name, e, _requested)
                    print(f"{part_name}: E3 FAILED ({type(e).__name__})")
                    return
                if code_info is None:
                    # F-258: same faithful-drop shape as the exception
                    # branch above (see the comment there).
                    log["slips"][part_name] = {
                        "code": None, "requested": _requested,
                        "booked": 0, "totalOdds": None,
                        "booked_legs": [],
                        "unmatched": unmatched + mint_failure_drops(chunk),
                        "backfill_added":
                            [backfill_leg_record(l) for l in
                             _backfill_added],
                        "backfill_candidates_dropped":
                            _candidates_dropped,
                        "error": booking_journal.safe_response_label(resp)}
                    journal_ambiguous(
                        part_name,
                        "E3 response without a code: %s"
                        % booking_journal.safe_response_label(resp),
                        _requested)
                    print(f"{part_name}: E3 FAILED "
                          f"bizCode="
                          f"{booking_journal.safe_biz_code_label(resp)}")
                    return
                total = 1.0
                for s in chunk:
                    total *= s["odds"]
                total = round(total, 2)
                # Journal the minted code before reload verification.
                # A crash in the verify window must not leave a live
                # code invisible to the idempotency guard. It starts
                # unverified and is updated in place, never re-minted
                # by a rerun.
                journal_code(
                    part_name, code_info, len(chunk), total, booked_legs=_booked_leg_records(chunk),
                    verified=False,
                    error="reload verification pending")
                ok, detail = verify_code(code_info["code"], len(chunk),
                                         total, want_selections=chunk)
                final_detail = detail
                if not ok and detail.get("alias_only"):
                    # Display-name alias only: fixture, specifier
                    # and outcome all pair up. Re-booking mints a
                    # duplicate with the same reload name, so it
                    # never runs. The code is journalled once and
                    # recorded unverified until the alias shape
                    # is proven and canonicalised.
                    log["slips"][part_name] = {
                        "code": code_info["code"],
                        "loadUrl": code_info.get("loadUrl"),
                        "ticket_legs": code_info.get("ticket_legs"),
                        "requested": _requested, "booked": len(chunk),
"totalOdds": total, "unmatched": unmatched,
"category": _internal_name_for(
    name, internal_by_name),
"display_name": _display_name_for(
    name, total, cfg, internal_by_name),
"booked_legs": _booked_leg_records(chunk),
                        "backfill_added": [
                            backfill_leg_record(l) for l in
                            _backfill_added],
                        "backfill_candidates_dropped":
                            _candidates_dropped,
                        "error": ("reload market-name alias unproven; "
                                  "not re-booked, duplicate mint "
                                  "refused"),
                        "verified": False, "reload": detail,
                        "booked_legs": booked_leg_records(chunk)}
                    print(f"{part_name}: {code_info['code']} reload "
                          "alias-only mismatch — not re-booking, "
                          "code UNVERIFIED")
                    journal_code(
                        part_name, code_info, len(chunk), total, booked_legs=_booked_leg_records(chunk),
                        verified=False,
                        error=("reload market-name alias unproven; "
                               "not re-booked, duplicate mint refused"),
                        reload_detail=detail)
                    continue
                if not ok:
                    print(f"{part_name}: {code_info['code']} reload "
                          f"MISMATCH ({detail.get('mismatch') or detail}) — "
                          "re-booking once")
                    try:
                        code_info2, resp2 = create_code(chunk)
                    except Exception as e:
                        log["slips"][part_name] = {
                            "code": code_info["code"],
                            "loadUrl": code_info.get("loadUrl"),
                            "ticket_legs": code_info.get("ticket_legs"),
                            "requested": _requested, "booked": len(chunk),
"totalOdds": total, "unmatched": unmatched,
"category": _internal_name_for(
    name, internal_by_name),
"display_name": _display_name_for(
    name, total, cfg, internal_by_name),
"booked_legs": _booked_leg_records(chunk),
                            "backfill_added":
                                [backfill_leg_record(l) for l in
                                 _backfill_added],
                            "backfill_candidates_dropped":
                                _candidates_dropped,
                            "error": f"reload mismatch; re-book failed: {e}",
                            "verified": False,
                            "reload": detail}
                        print(f"{part_name}: re-book failed ({e}) — "
                              f"keeping first code {code_info['code']} "
                              "as UNVERIFIED")
                        journal_code(
                            part_name, code_info, len(chunk), total, booked_legs=_booked_leg_records(chunk),
                            verified=False,
                            error=f"reload mismatch; re-book failed: {e}",
                            reload_detail=detail)
                        continue
                    if code_info2 is None:
                        log["slips"][part_name] = {
                            "code": code_info["code"],
                            "loadUrl": code_info.get("loadUrl"),
                            "ticket_legs": code_info.get("ticket_legs"),
                            "requested": _requested, "booked": len(chunk),
"totalOdds": total, "unmatched": unmatched,
"category": _internal_name_for(
    name, internal_by_name),
"display_name": _display_name_for(
    name, total, cfg, internal_by_name),
"booked_legs": _booked_leg_records(chunk),
                            "backfill_added":
                                [backfill_leg_record(l) for l in
                                 _backfill_added],
                            "backfill_candidates_dropped":
                                _candidates_dropped,
                            "error": "reload mismatch; re-book failed",
                            "verified": False, "reload": detail}
                        print(f"{part_name}: re-book failed — keeping "
                              f"first code {code_info['code']} as UNVERIFIED")
                        journal_code(
                            part_name, code_info, len(chunk), total, booked_legs=_booked_leg_records(chunk),
                            verified=False,
                            error="reload mismatch; re-book failed",
                            reload_detail=detail)
                        continue
                    total2 = round(
                        __import__("math").prod(s["odds"] for s in chunk), 2)
                    journal_code(
                        part_name, code_info2, len(chunk), total2, booked_legs=_booked_leg_records(chunk),
                        verified=False,
                        error="reload verification pending after re-book",
                        reload_detail=detail)
                    ok2, detail2 = verify_code(code_info2["code"],
                                               len(chunk), total2,
                                               want_selections=chunk)
                    final_detail = detail2
                    if not ok2:
                        log["slips"][part_name] = {
                            "code": code_info2["code"],
                            "loadUrl": code_info2.get("loadUrl"),
                            "ticket_legs": code_info2.get("ticket_legs"),
                            "requested": _requested, "booked": len(chunk),
"totalOdds": total2, "unmatched": unmatched,
"category": _internal_name_for(
    name, internal_by_name),
"display_name": _display_name_for(
    name, total2, cfg, internal_by_name),
"booked_legs": _booked_leg_records(chunk),
                            "backfill_added":
                                [backfill_leg_record(l) for l in
                                 _backfill_added],
                            "backfill_candidates_dropped":
                                _candidates_dropped,
                            "error": "reload mismatch after re-book",
                            "verified": False, "reload": detail2}
                        print(f"{part_name}: {code_info2['code']} STILL "
                              f"trimmed on reload ({detail2}) — reporting "
                              "as trimmed")
                        journal_code(
                            part_name, code_info2, len(chunk), total2, booked_legs=_booked_leg_records(chunk),
                            verified=False,
                            error="reload mismatch after re-book",
                            reload_detail=detail2)
                        continue
                    code_info, total = code_info2, total2
                    print(f"{part_name}: re-booked as {code_info['code']} "
                          "(reload verified)")
                journal_code(
                    part_name, code_info, len(chunk), total, booked_legs=_booked_leg_records(chunk),
                    verified=True, error=None,
                    reload_detail=final_detail)
                log["slips"][part_name] = {
                    "code": code_info["code"], "loadUrl": code_info["loadUrl"],
                    "requested": _requested, "booked": len(chunk),
                    "ticket_legs": code_info["ticket_legs"],
                    "totalOdds": total,
                    "booked_legs": _booked_leg_records(chunk),
                    "unmatched": unmatched,
                    "backfill_added": [backfill_leg_record(l) for l in
                                       _backfill_added],
                    "backfill_candidates_dropped": _candidates_dropped,
                    "shortfall": _shortfall,
                    "category": _internal_name_for(
                        name, internal_by_name),
                    "display_name": _display_name_for(
                        name, total, cfg, internal_by_name),
                    "reload": final_detail,
                    "error": None,
                    "verified": True}
                print(f"{part_name}: {code_info['code']} "
                      f"booked {len(chunk)}/{_requested} requested "
                      f"legs, achieved total {total} "
                      f"(ticket {code_info['ticket_legs']}, reload verified)")
            time.sleep(0.5)

        for slip in slips:
            name = slip.get("name") or "?"
            legs = slip.get("legs") or []
            if name in NEVER_REBOOK:
                e = early_by_cat.get(name)
                if not legs:
                    log["slips"][name] = {
                        "code": (e or {}).get("code"),
                         "loadUrl": (booking_links.load_url(
                            e["code"], e.get("loadUrl"))
                         if e and e.get("code") else None),
                        "requested": 0, "booked": 0, "totalOdds": None,
                        "booked_legs": [], "unmatched": [],
                        "error": "skipped: pool empty — early fixtures "
                                 "kicked off; delivered Overnight code "
                                 "stands, not re-booked"}
                    print(f"{name}: SKIPPED (pool empty; delivered code "
                          f"{(e or {}).get('code') or 'unknown'} stands)")
                    continue
                if not e or not e.get("code"):
                    # F-354: the legs' drops ride in unmatched so
                    # slip-merge/book-live/book-verify reconcile
                    # (faithful drop shape); the error stays loud.
                    _od = list((slip_backfill.get(name) or {})
                               .get("original_drops") or [])
                    log["slips"][name] = {
                        "code": None, "requested": len(legs), "booked": 0,
                        "totalOdds": None, "booked_legs": [],
                        "unmatched": _od, "backfill_added": [],
                        "backfill_candidates_dropped": 0,
                        "error": "never_rebook but no standing code in "
                                 "early_codes.json — refusing to guess"}
                    print(f"{name}: NO STANDING CODE — not re-booked")
                    continue
                # F-244: copy the early pass's booked legs (bound market
                # / specifier / outcome / odds) into the entry — an
                # already-booked slip with booked_legs [] leaves the
                # shortfall unaccounted (slip-merge FAIL) and the totals
                # unrecomputable (book-verify FAIL). No "error": the
                # booking is faithful, it was simply made earlier. When
                # no early booking record exists, keep the error shape
                # so the checklist fails honestly.
                eb = early_booking_by_cat.get(name) or {}
                eb_legs = eb.get("booked_legs") or []
                eb_unmatched = eb.get("unmatched") or []
                if eb_legs:
                    # Security review high 8 residual: the early
                    # code is reload-proved against its recorded
                    # legs before it may ship verified. Old code,
                    # so identity only, no total or price check.
                    # Never re-minted either way.
                    _want = [{
                        "eventId": _l.get("eventId"),
                        "market": _l.get("bound_market")
                        or _l.get("market"),
                        "specifier": _l.get("bound_specifier")
                        if _l.get("bound_specifier") is not None
                        else _l.get("specifier"),
                        "outcome": _l.get("bound_outcome")
                        or _l.get("outcome"),
                        "_match": _l.get("match"),
                        "home": _l.get("home"),
                        "away": _l.get("away")}
                        for _l in eb_legs if isinstance(_l, dict)]
                    try:
                        _ok, _detail = verify_code(
                            e["code"], len(eb_legs), None,
                            want_selections=_want,
                            check_total=False)
                    except Exception as _exc:
                        _ok, _detail = False, {
                            "error": "reload read failed: %s"
                                     % _exc}
                    # F-259 (10 Dec 2026): for a carried slip, requested
                    # is the legs of the slip actually booked (the early
                    # code's legs), not the legs of the slips.json entry
                    # handed in — otherwise requested (1) != booked (10)
                    # and book-verify's shortfall line fails. F-362:
                    # when the early booking recorded its own
                    # requested/backfill accounting, preserve it
                    # verbatim — resetting requested to the booked
                    # count orphaned any early unmatched drops.
                    _eb_req = eb.get("requested")
                    log["slips"][name] = {
                        "code": e["code"],
                        "loadUrl": booking_links.load_url(
                            e["code"], e.get("loadUrl")),
                        "requested": (_eb_req if isinstance(_eb_req, int)
                                      and not isinstance(_eb_req, bool)
                                      else len(eb_legs)),
                        "booked": len(eb_legs),
                        "totalOdds": e.get("combined_odds"),
                        "booked_legs": eb_legs, "unmatched": eb_unmatched,
                        "backfill_added": eb.get("backfill_added") or [],
                        "backfill_candidates_dropped":
                            eb.get("backfill_candidates_dropped"),
                        "verified": bool(_ok),
                        "reload": _detail,
                        "error": None if _ok else (
                            "early code identity unproven: %s"
                            % (_detail.get("mismatch")
                               or _detail.get("error")
                               or "reload proof failed")),
                        "note": "already booked by early pass — not re-booked"}
                else:
                    log["slips"][name] = {
                        "code": e["code"],
                        "loadUrl": booking_links.load_url(
                            e["code"], e.get("loadUrl")),
                        "requested": e.get("legs") or len(legs),
                        "booked": e.get("legs") or len(legs),
                        "totalOdds": e.get("combined_odds"),
                        "booked_legs": [], "unmatched": [],
                        "error": "already booked by early pass — not re-booked"}
                print(f"{name}: {e['code']} (early pass, not re-booked)")
                continue
            _mint_t0 = time.monotonic()
            book_one(name, [l for l, _s in
                            final_slip_legs.get(name, [])])
            print(f"mint {name}: elapsed "
                  f"{time.monotonic() - _mint_t0:.1f}s, booking "
                  f"elapsed {time.monotonic() - booking_t0:.1f}s")

        # Oracle native daily booking (lane 6011 extraction of
        # PR 1171): the native chosen population binds through
        # the same live bind_leg seam, event cache and listing
        # as every GOAT slip. A mapped population holds under
        # decision A7 by name and mints nothing. Only reload
        # verified native rows join the booking log and codes;
        # held rows stay in the native summary, never as codes.
        _native_result = {"decision": "not_run", "rows": [],
                          "counts": {}, "minted": 0, "verified": 0}
        try:
            import oracle_native_caller as _native_caller
            _native_result = _native_caller.book_oracle_native_daily(
                run_dir, journal_path,
                bind=lambda _leg: bind_leg(
                    _leg, event_cache, listing,
                    reprice_ctx=reprice_ctx, fetcher=fetcher),
                create_code=create_code, share_read=_share_read,
                generation_id=generation_id,
                dry_run=args.dry_run,
                journal_lock_held=bool(args.book))
        except Exception as _native_exc:  # noqa: BLE001
            # Lane 6031: raw exception text can carry a code,
            # credential or address. Name the type only.
            _native_result = {
                "decision": "native_caller_failed",
                "reason": "%s: native caller failed; nothing "
                          "booked by this route" % (
                              type(_native_exc).__name__,),
                "rows": [], "counts": {}, "minted": 0,
                "verified": 0}
            print("oracle native booking FAILED by name: %s"
                  % _native_result["reason"])
        print("oracle native booking: %s counts=%s minted=%s "
              "verified=%s" % (
                  _native_result.get("decision"),
                  _native_result.get("counts"),
                  _native_result.get("minted"),
                  _native_result.get("verified")))
        if args.book:
            for _nrow in _native_result.get("rows") or []:
                if not _nrow.get("code"):
                    continue
                _nname = _nrow.get("name") or _nrow.get("category")
                log["slips"][_nname] = {
                    "code": _nrow["code"],
                    "loadUrl": _nrow.get("loadUrl"),
                    "requested": _nrow.get("legs") or 0,
                    "booked": len(_nrow.get("booked_legs") or []),
                    "totalOdds": None,
                    "booked_legs": _nrow.get("booked_legs") or [],
                    "unmatched": [],
                    "verified": bool(_nrow.get("reload_verified")),
                    "reload": {"ok": bool(
                        _nrow.get("reload_verified")),
                        "drift": _nrow.get("reload_drift") or []},
                    "error": None,
                    "category": _nrow.get("category"),
                    "display_name": _nname,
                    "alias_of": _nrow.get("alias_of"),
                }

        # D-21 (F-286): stamp the booked identity on every log entry
        # before anything is merged or written. display_name is
        # re-evaluated from the BOOKED odds — or, for a faithful drop
        # with no booked total, from the bound legs' product (the
        # figure the slip was submitted at); category is the internal
        # name. Additive only: no booked/drop shape changes.
        for _name, _entry in log["slips"].items():
            # Achieved odds come from booked legs only; a stored
            # total is a fallback for naming a faithful drop, and
            # is then flagged odds_recomputable False by the stamp.
            _total = achieved_odds(_entry.get("booked_legs"))
            if _total is None:
                _total = _entry.get("totalOdds")
            if _total is None:
                _total = _would_be_total(_name, slips_by_name, bound)
            _prev_shortfall = _entry.get("shortfall")
            stamp_booking_integrity(
                _entry, _display_name_for(
                    _name, _total, cfg, internal_by_name))
            if "_part" in _name:
                # A split part ships its chunk of a larger slip;
                # the per-part count is not a shortfall.
                _entry["shortfall"] = _prev_shortfall
            _entry["category"] = _internal_name_for(
                _name, internal_by_name)
            _gate = (slip_backfill.get(_name) or {}).get("gate")
            if _gate is not None:
                _entry["post_backfill_gate"] = _gate

        # Identical booked leg sets get one canonical category claim
        # plus alias disclosure before booking or codes are written.
        # Never two category claims on one code.
        if _slip_builder_mod is not None:
            _slip_builder_mod.canonicalise_identical_code_claims(
                list(log["slips"].items()), leg_key=_booked_leg_key)

        # Merge booking log + codes.json with any existing files
        # (preserving the early-pass Overnight entry verbatim).
        booking_path = os.path.join(out_dir, f"booking_{date}.json")
        existing_booking = _load_existing_json(booking_path)
        merged = {"date": date,
                  "booked_at_utc": datetime.now(timezone.utc).isoformat(),
                  "booker": "book_slips_api.py",
                  # D-77: the bind audit for this run lives beside the
                  # booking file; the run folder's record points at it.
                  "bind_audit": os.path.basename(_audit_path),
                  # F-351: final drop counts incl. mint-time drops.
                  "drop_summary": drop_summary(all_drop_instances),
                  "drops": all_drop_instances,
                  "slips": {}}
        merged["oracle_native_booking"] = {
            "decision": _native_result.get("decision"),
            "reason": _native_result.get("reason"),
            "counts": _native_result.get("counts") or {},
            "minted": _native_result.get("minted") or 0,
            "verified": _native_result.get("verified") or 0,
            "rows": [{
                "category": _r.get("category"),
                "name": _r.get("name"),
                "decision": _r.get("decision"),
                "reason": _r.get("reason"),
                "code": _r.get("code"),
                "legs": _r.get("legs"),
                "alias_of": _r.get("alias_of"),
                "reload_verified": bool(
                    _r.get("reload_verified")),
                "reload_drift": _r.get("reload_drift") or [],
            } for _r in _native_result.get("rows") or []],
        }
        if generation_id:
            merged["generation_id"] = generation_id
        if existing_booking:
            for k, v in existing_booking.items():
                # bind_audit is this run's audit, never the old file's.
                if k not in ("date", "booked_at_utc", "slips",
                             "booker", "bind_audit", "drop_summary",
                             "drops") \
                        and k not in \
                        board_generation.GENERATION_KEYS:
                    merged[k] = v
            for _name, _entry in (
                    existing_booking.get("slips") or {}).items():
                # Preserved entries keep only identity they
                # already carry. An unstamped entry in a mixed
                # file must not inherit the top level generation.
                merged["slips"][_name] = _entry
        # D-77 (F-252): a re-book REPLACES the old entries for the same
        # slips — including entries keyed under the other name form.
        # Without this the 9 Dec 20-entry merge recurs (10 display-name
        # entries beside 10 snake_case ones, the checklist reading the
        # stale one first).
        merged["slips"] = _drop_superseded_aliases(
            merged["slips"], log["slips"], internal_by_name)
        for name, entry in log["slips"].items():
            if name in NEVER_REBOOK and name in merged["slips"]:
                continue
            if isinstance(entry, dict) and entry.pop(
                    "_preserve_generation", False):
                if entry.get("generation_id") != generation_id:
                    entry["generation_conflict"] = (
                        "journaled code generation %s is not "
                        "proven for current generation %s"
                        % (entry.get("generation_id"),
                           generation_id))
            elif generation_id and isinstance(entry, dict):
                board_generation.stamp_document(entry, generation_id)
            merged["slips"][name] = entry
        for _name, _entry in log["slips"].items():
            if isinstance(_entry, dict):
                _cat = _entry.get("category") or \
                    _internal_name_for(_name, internal_by_name)
                _entry.setdefault("category", _cat)
                if _cat == "singles_basket" and \
                        not _entry.get("singles_index"):
                    _tail = str(_name).rsplit(" ", 1)[-1]
                    if _tail.isdigit():
                        _entry["singles_index"] = int(_tail)
                stamp_booking_integrity(
                    _entry, _entry.get("display_name"))
        _merged_drops = []
        for _mn, _me in (merged.get("slips") or {}).items():
            if isinstance(_me, dict):
                for _u in _me.get("unmatched") or []:
                    if isinstance(_u, dict):
                        _merged_drops.append(dict(_u, slip=_mn))
        merged["drops"] = _merged_drops
        merged["drop_summary"] = drop_summary(_merged_drops)
        _booking_conflict = \
            board_generation.find_generation_conflict(
                merged, "booking document")
        if not _booking_conflict:
            _stale = board_generation.stale_preserved_entries(
                merged["slips"], generation_id,
                exempt=NEVER_REBOOK)
            if _stale:
                _booking_conflict = (
                    "preserved booking entry generation is not "
                    "proven for current generation in: %s"
                    % ", ".join(sorted(_stale)))
        if _booking_conflict:
            board_generation.strip_generation_keys(merged)
            merged["generation_conflict"] = _booking_conflict
        # Manifest failure must never strand a completed booking:
        # codes and booking writes below still land, the failure
        # is recorded in both files and the run exits loud.
        _manifest_error = None
        try:
            merged["booking_manifest"] = booking_manifest_for_log(
                {"slips": merged["slips"]}, date=date,
                booker="book_slips_api.py")
            if not _require_contract().verify_manifest(
                    merged["booking_manifest"]):
                raise RuntimeError(
                    "booking manifest hash does not verify")
        except Exception as _exc:  # noqa: BLE001 - recorded below
            merged["booking_manifest"] = None
            _manifest_error = "%s: %s" % (type(_exc).__name__, _exc)
            merged["booking_manifest_error"] = _manifest_error
            print("FATAL: booking manifest failed (%s); codes "
                  "still written, manifest missing"
                  % _manifest_error)
        atomic_write_json(booking_path, merged)
        codes_path = os.path.join(out_dir, "codes.json")
        existing_codes = _load_existing_json(codes_path)
        merged_codes = dict((existing_codes or {}).get("codes") or {})
        if any(((_slip_builder_mod.canonical_product_category(
                    entry, name) if _slip_builder_mod is not None
                 else str(entry.get("category") or name))
                .startswith("singles_basket"))
               for name, entry in log["slips"].items()
               if isinstance(entry, dict)) \
                and "singles_basket" not in NEVER_REBOOK:
            # One basket presentation only: numbered keys written
            # below. Remove a joined aggregate preserved from the
            # other booker.
            for _aggregate in (
                    display_by_internal.get("singles_basket"),
                    "Singles Basket (separate codes)", "singles_basket"):
                if _aggregate:
                    merged_codes.pop(_aggregate, None)
        slips_arr = []
        for _entry in (existing_codes or {}).get("slips") or []:
            # Preserved entries keep only identity they already
            # carry. An unstamped entry in a mixed file must not
            # inherit the top level generation.
            slips_arr.append(_entry)
        # D-21 (F-286): slips[] is indexed by the INTERNAL name
        # ("category") from this change on; pre-D-21 entries carry
        # the display name there, so index by both fields and by the
        # entry's display_name when present.
        by_cat = {}
        for _idx, _s in enumerate(slips_arr):
            if not isinstance(_s, dict):
                continue
            for _key in (_s.get("category"), _s.get("display_name")):
                if _key:
                    by_cat.setdefault(_key, _idx)
        for name, entry in log["slips"].items():
            # D-21: the codes map is keyed by the BOOKED display name
            # (the achieved-odds name when the slip fell short), never
            # the config target name — the map is what the user reads.
            disp = entry.get("display_name") or _display_name_for(
                name, entry.get("totalOdds"), cfg, internal_by_name)
            internal = entry.get("category") or _internal_name_for(
                name, internal_by_name)
            if internal == "singles_basket":
                # Each single is its own code record. The log
                # slip_id is the set id, so derive the numbered
                # identity and display key from the booked name;
                # otherwise nine codes overwrite one another.
                _tail = str(name).rsplit(" ", 1)[-1]
                internal = ("singles_basket_%s" % _tail
                            if _tail.isdigit() else name)
                disp = name
            code = entry.get("code") or ""
            _drop_stale_code_keys(merged_codes, internal, disp,
                                  display_by_internal,
                                  internal_by_name)
            if code and entry.get("code_claim") is not False:
                merged_codes[disp] = code
            elif entry.get("code_claim") is False:
                if merged_codes.get(disp) == code:
                    merged_codes.pop(disp, None)
            elif disp not in merged_codes:
                merged_codes[disp] = ""
            if not entry.get("code"):
                continue
            if name in NEVER_REBOOK and (internal in by_cat or disp in by_cat):
                continue  # existing never_rebook entry stands verbatim
            new_entry = codes_slip_entry(entry, internal, disp)
            if internal in by_cat:
                slips_arr[by_cat[internal]] = new_entry
            elif disp in by_cat:
                # Legacy entry keyed by its display name.
                slips_arr[by_cat[disp]] = new_entry
            else:
                by_cat[internal] = len(slips_arr)
                slips_arr.append(new_entry)
        # A slip this run ships with no code replaces any stale
        # booked slips[] entry for its category: codes.json must
        # not keep claiming the superseded code (PR #480 residual).
        # Never-rebook slips stand verbatim, as above.
        _no_code_cats = {
            (e.get("category") or _internal_name_for(n, internal_by_name))
            for n, e in log["slips"].items()
            if not e.get("code") and n not in NEVER_REBOOK}
        slips_arr = _drop_stale_booked_entries(
            slips_arr, _no_code_cats, internal_by_name)
        # D-21: one name, one definition, one code per product —
        # validate the merged codes before writing. A violation
        # raises instead of silently mapping two products to one
        # code (the 5 Dec YZ36X0 shape) or overwriting one
        # product's code with another's.
        _validate_merged_codes(log, list(log["slips"]),
                               display_by_internal, merged_codes)
        codes_doc = {"date": date,
                     "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                     "drop_summary": merged.get("drop_summary"),
                     "drops": dropped_leg_ledger(
                         merged.get("drops") or all_drop_instances),
                     "codes": merged_codes, "slips": slips_arr}
        _codes_conflict = board_generation.find_generation_conflict(
            codes_doc, "codes document")
        if not _codes_conflict:
            _stale = board_generation.stale_preserved_entries(
                slips_arr, generation_id, exempt=NEVER_REBOOK)
            _stale += board_generation.stale_codes_map(
                merged_codes, slips_arr, generation_id,
                exempt=NEVER_REBOOK)
            if _stale:
                _codes_conflict = (
                    "preserved codes entry generation is not "
                    "proven for current generation in: %s"
                    % ", ".join(sorted(set(_stale))))
        if _codes_conflict:
            codes_doc["generation_conflict"] = _codes_conflict
        elif generation_id:
            codes_doc["generation_id"] = generation_id
        # CP-19/B30: carry the fixture universe in codes.json too, so
        # the board coverage audit can prove every fixture was
        # accounted for even if verdicts.json is later rewritten
        # without the key. Absent universe stays absent.
        codes_doc["booking_manifest"] = \
            merged["booking_manifest"]
        if _manifest_error:
            codes_doc["booking_manifest_error"] = _manifest_error
        _universe = fixture_universe(run_dir, existing_codes)
        if _universe:
            codes_doc["fixture_universe_event_ids"] = _universe
        atomic_write_json(codes_path, codes_doc)
        print(f"wrote {os.path.basename(booking_path)} and codes.json: "
              f"{sorted(merged['slips'])}")
        if _manifest_error:
            print("FATAL: booking completed and codes.json "
                  "written, but the booking manifest failed: %s"
                  % _manifest_error)
            return 1
        # Phase 5 (10 Dec 2026): post-booking verification, engine-owned.
        # When the Phase 5 flag is on, the engine self-check
        # cross-checks codes.json against the board it was booked from
        # (offline, deterministic — no network, no booking call). A
        # mismatch is a loud failure (exit 1): the codes are already
        # minted, but the run must not silently ship unverified ones.
        # Flag OFF: no hook (the cron's --verify-codes step runs only
        # under the flag too). If the facade is not importable the
        # hook is skipped loudly — the cron step is the binding gate.
        if os.environ.get("GOAT_PHASE5_VERIFIER_FOLDIN", "").lower() in (
                "1", "true", "yes", "on"):
            try:
                from engine_selfcheck import verify_booked_codes as _vbc
            except Exception as _exc:  # noqa: BLE001 — never block booking
                print("post-booking verify SKIPPED: engine_selfcheck.py "
                      f"not importable ({_exc}) — the cron's "
                      "--verify-codes step is the binding gate")
            else:
                _ok, _problems, _detail = _vbc(out_dir, date)
                print(f"post-booking verify: {_detail.get('slips_checked', 0)} "
                      f"slip(s), {_detail.get('verdicts', 0)} verdict(s), "
                      f"{len(_problems)} problem(s)")
                for _p in _problems:
                    print(f"  FAIL: {_p}")
                if not _ok:
                    print("post-booking verify FAILED — codes minted but "
                          "unverified against the board")
                    return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
