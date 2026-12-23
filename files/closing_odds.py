#!/usr/bin/env python3
"""Closing-odds capture for EVERY scored candidate (ORACLE import item 5a).

Adapted from ORACLE `tools/settlement/closing_odds.py` + `tools/
closing_odds_snapshot.py` (verbatim copies in oracle_closing_odds.py and
oracle_closing_odds_snapshot.py). GOAT AI adaptations: the Bookie
factsCenter/event endpoint is read with curl (pipeline transport rule)
against GOAT AI's own E2 endpoint, and candidates come from a verdicts
file (one row per SELECTION verdict) instead of a method file.

HOW IT RUNS (pipeline step, closing capture):
  - A sweep tick (every 5 min) calls capture_due() with the verdicts file.
  - Fixtures kicking off within window_min (default 20 min) are due; the
    live event is fetched once per due fixture and one row is appended
    per OUTCOME OF EVERY MARKET on the book (full-book capture, fix
    round 3 slice C, 5 Dec 2026 -- see below), each row carrying the
    outcome's own market_id / specifier / market_family:
      {date, eventId, market, market_family, market_id, specifier, outcome,
       odds_closing, seen_at, kickoff_utc, minutes_to_ko, source}
    to <run-dir>/closing_odds/<date>.jsonl. Every tick appends; the CLOSING
    price of a candidate is the row with the latest seen_at STRICTLY before
    kickoff (latest_closing, ORACLE clv window rule). main() skips a row
    whose (eventId, market_id, specifier, outcome, odds_closing) is
    already in the file, so repeated ticks do not re-append an unchanged
    price (caveat: if a price moves away and back to an earlier value,
    the return tick writes no row and the close reads one tick stale --
    bounded by one 5-min move, and the T-30 snapshot is exact).
  - Early-pass verdicts (00:00-06:00 fixtures, in early_verdicts.json) are
    captured too when passed via --extra-verdicts; without it the sweep
    only sees verdicts.json and those fixtures get no Bookie close.
  - Missing is not zero: an outcome off the book (suspended / withdrawn)
    writes no row.

  F1 (6 Dec 2026, Peter-approved): under sustained Bookie rate
  limiting the 5/10/20/40s retry ladder made a tick WORSE than the old
  code (worst case 85s of sleeps per event; 59 due events ~5,015s vs
  the 300s cron window), and the old write-at-end discarded a whole
  tick when the cron killed it. Three fixes, all in this module: (1) a
  shared tick deadline (tick start + 240s) -- fetch_event stops
  retrying and capture_due stops fetching once it is hit; (2) due
  events are fetched most-urgent-first (minutes-to-kickoff ascending),
  so the fixtures about to kick off are captured before time runs out;
  (3) each event's rows are appended to the jsonl as they are captured
  (one flush per event), so a kill leaves the rows captured so far on
  disk. The T-30 driver (closing_snapshot_driver.py) inherits the
  deadline through fetch_event and sorts the same way; it keeps its
  end-of-tick atomic write because closing_prices.json is a 61 MB
  document and a full rewrite per event would cost more than the tick
  itself -- the deadline bounds its fetch loop so the write happens.

  C1 (6 Dec 2026, Peter-approved; trip-on-exhaustion decided 6 Dec
  2026): a shared per-tick 19411 circuit breaker (RateLimitBreaker).
  The F1 deadline caps a sustained storm at 240s but each doomed
  event still burns its full ladder (~85s), so a tick attempts ~3
  events and captures ~0. After a fetch whose retry ladder is
  exhausted with 19411 as the final outcome, the breaker trips and
  new fetch attempts are skipped for 120s (RATE_LIMIT_COOLDOWN_S --
  longer than one ladder burn, short enough to resume mid-tick if the
  storm clears). A transient 19411 that recovers mid-event does not
  trip it. The ladder itself is unchanged for an event that IS
  attempted; the breaker only decides WHETHER to attempt. Per-tick
  state, never the booker.

  WHY FULL-BOOK (fix round 3, slice C): the 4 Dec capture wrote one row
    per due VERDICT -- the delivered pick's shape only (0 of 215 events
    in closing_odds/2026-12-04.jsonl carries more than one distinct
    shape; closing_prices.json likewise 0 of 196). The fixed engine
    re-picks 105 of 110 fixtures onto a different shape, so per-fixture
    matching found a closing price for only 5 of 110 re-run picks and
    mean CLV was unmeasurable (0 usable). Capturing the whole book
    costs one fetch per due event -- the fetch already returns the full
    payload -- and makes ANY re-run pick matchable. The T-30 snapshot
    driver (closing_snapshot_driver.py) captures the same full book
    into closing_prices.json.

CLOSING PRICE PRIORITY ORDER (Peter's decision, 1 Dec 2026):
  1. Bookie's own close (this module) -- every fixture, always; the
     DEFAULT closing price and the only one that exists for every fixture.
  2. Pinnacle via OddsPapi HISTORY after settlement (sharp_history_pull.py,
     quota-free, 1 call/5s) — the PRIMARY sharp close. Recorded as a
     SEPARATE sharp_clv field, never replacing the Bookie close.
  3. Pinnacle via OddsPapi LIVE sampling (pre-kickoff only, <=7/day,
     quota-guarded) — sharp_clv field only.
  4. The Odds API key -- FALLBACK ONLY, activates only if Peter supplies
     a key later; nothing waits on it.

CORROBORATION (adapted from ORACLE settle_daily.closing_quote_for): a
closing quote is usable only if the partner leg is present AND the pair
implies positive overround (1/ours + 1/theirs > 1). The partner map covers
1X2 (any two of the three legs corroborate the third), DC (the complementary
1X2 outcome), DNB (the other side), totals Over/Under 2.5 (the other side),
BTTS Yes/No. Fix round 3 slice C (5 Dec 2026) extends the partner concept
to the families the fixed engine actually picks, because the old map left
every one of them unusable -- on 4 Dec, 401 of 718 jsonl rows were
unusable, ALL of them in asian_handicap / team_totals / goal_bounds /
halves / both_halves / corners, and the re-run board's only 5 matched
picks were all unusable, so mean CLV counted 0 of 110. The extension
(_closing_block_prices): a two-way complement pair (Over X / Under X,
Yes / No) in the same market block corroborates for totals-like,
second-half totals, both-halves, win-either-half, corners, team totals
and Yes/No combo markets; a full partition (3+ mutually exclusive
outcomes in the block, sum(1/v) > 1) corroborates for Handicap 3-way,
result & totals combos and 2nd Half DC; Goal Bounds corroborates on
its subset ordering instead (its ranges overlap, so no partition sum
exists -- a subset range must carry longer-or-equal odds than every
range containing it; validated on the 4 Dec book, 9,061 nested pairs,
0 violations). Asian Handicap keeps
NO partner concept (pinned: a two-sided AH ladder block stays
unusable), and 1X2 / DC keep their trio rule -- an incomplete trio is
never rescued by a pair or a partial partition. Excluded Goals has
no block-internal check (overlapping "not exactly N" events) and
stays unusable -- a known gap. A quote with no
partner is still published with usable=False and excluded from the
CLV mean. An uncorroborated -65% CLV from a feed swap is what this
guards; the extension admits a price only when its own market block
corroborates it, never on the pick's word alone.

OPENING odds (movement metric): ORACLE's `run._stamp_odds_open` HAS been
located since this paragraph was written — it lives at
tools/oracle_engine/run.py:960 (HEAD 184ce80d) and is ported in
odds_open.py (item 4): a first-write-wins per-date store
(odds_open_<date>.json), stamped onto verdicts post-analysis. The
canonical odds_open is therefore the STAMPED value on the verdict
(learning.py prefers it); the events.json first-scrape price (the
analysis-time odds, retrieved_at ~00:37 on 1 Dec) is the FALLBACK when
no stamp exists yet. The board price is NOT a substitute for odds_open
against the same close (it would make movement a function of CLV).
Movement = (odds_open - close) / odds_open, null without a stamped open.
[GOAT AI docstring correction, A5 ratification 1 Dec 2026: the previous
paragraph claimed the stamper could not be located. That was stale the
day item 4 located it; this paragraph replaces it. No code changes.]

Usage:
  python3 closing_odds.py --run-dir <run folder> [--verdicts verdicts.json]
      [--window-min 20] [--now 2026-12-01T19:30:00Z] [--dry-run]
  Appends to <run-dir>/closing_odds/<date>.jsonl (one row per candidate).
  --dry-run prints what would be captured and writes nothing.
"""

import argparse
import inspect
import fcntl
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from functools import partial

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_clv as oclv
import closing_sweep_summary as sweep_summary

EVENT_URL = "https://www.sportybet.com/api/ng/factsCenter/event?eventId={eid}&productId=3"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
DEFAULT_WINDOW_MIN = 20.0
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"
# F1 (6 Dec 2026): a sweep tick runs under a 300s cron window. The fetch
# loop must stop retrying once the tick is this old, leaving ~60s for
# the write + exit. The deadline is a time.monotonic() timestamp, set
# by main() at tick start and threaded into fetch_event / capture_due.
# 19 Dec 2026: cut 240s to 180s. The worker exec cap observed that
# morning is 265s, and fixture load, the prices write and
# maybe_finalize all sit outside this fetch deadline, so a 240s
# fetch budget plus load/write under contention was killed after
# the tick record but before the write was proven. Pace stays 1s:
# the rate limit, not the pace, is the binding constraint.
TICK_DEADLINE_S = 180.0

# C1 (6 Dec 2026): a shared per-tick 19411 circuit breaker. Under a
# sustained rate-limit storm the F1 deadline caps the damage (a 240s
# tick attempts ~3 events, all failing, captures ~0) but does not fix
# the waste: each doomed event still burns its full 5/10/20/40s ladder
# (~85s). After a fetch whose retry ladder is exhausted with 19411 as
# the final outcome, new fetch attempts are skipped until the cooldown
# passes, so one storm cannot burn the whole tick's budget on retries
# (trip-on-exhaustion, Peter-decided 6 Dec 2026 -- a transient 19411
# that recovers mid-event does not trip it). The cooldown (120s) is
# longer than one full ladder burn (~85s), so a tripped breaker
# actually skips at least one doomed event, and short enough that a
# storm clearing mid-tick lets fetching resume within ~2 min. The
# breaker is per-tick state (a fresh instance per capture_due /
# driver run() call); a new tick starts fresh. It gates ONLY
# closing_odds.fetch_event -- never the booker (book_slips_api.py has
# its own get_json and never calls fetch_event) or any other caller.
RATE_LIMIT_COOLDOWN_S = 120.0


class RateLimitBreaker:
    """Per-tick shared 19411 circuit breaker (C1).

    trip() records rate_limited_until (now + cooldown). is_blocked()
    is True until that time passes. skipped counts fetch_event calls
    that returned early because the breaker was tripped (for the tick
    summary). Capacity mode shares one breaker across its fetch
    workers, so every state change takes the lock.
    """

    def __init__(self, cooldown_s=RATE_LIMIT_COOLDOWN_S):
        self.cooldown_s = cooldown_s
        self.rate_limited_until = None
        self.skipped = 0
        self._lock = threading.Lock()

    def is_blocked(self):
        with self._lock:
            return (self.rate_limited_until is not None
                    and time.monotonic() < self.rate_limited_until)

    def trip(self):
        with self._lock:
            self.rate_limited_until = (time.monotonic()
                                       + self.cooldown_s)

    def note_skipped(self):
        with self._lock:
            self.skipped += 1

    @property
    def tripped(self):
        with self._lock:
            return self.rate_limited_until is not None


# Closing capacity (19 Dec 2026): ticks with 42 to 53 due fixtures
# hit the 180s deadline after 12 to 29 sequential attempts, because
# one slow curl stalls every event behind it. At CAPACITY_PARALLEL_
# MIN_DUE or more due events the fetch runs CAPACITY_MAX_WORKERS
# wide behind one StartGate. The gate spaces every request start,
# retries included, by the proven booking interval: 1.0s, doubling
# to 2.0s on bizCode 19411 (book_slips_api Pacer, live since
# 16 Dec 2026). Latency overlaps; the start rate never rises past
# that interval, however wide the pool is. The shared breaker, the
# tick deadline and the booking yield all stop new starts at the
# gate. Payload and row building are unchanged, so exact identity
# (market name plus specifier plus outcome) is unchanged.
CAPACITY_PARALLEL_MIN_DUE = 20
CAPACITY_MAX_WORKERS = 4
EVENT_START_MIN_INTERVAL_S = 1.0
EVENT_START_MAX_INTERVAL_S = 2.0


class StartGate:
    """One start pace for every closing fetch attempt in a tick.

    acquire() reserves the next start slot under a lock, sleeps
    outside the lock, then rechecks the breaker, deadline and
    booking yield before the start is allowed. Returns None when
    the attempt may start, else the named reason it must not:
    deadline_not_attempted, rate_limit:breaker_skipped or
    deferred_booking. A reserved slot is spent even when the
    recheck refuses the start, so a refusal can only slow the
    tick, never burst it. note_rate_limited() doubles the start
    interval up to the proven-clean cap and pushes the next start
    out by one interval, the book_slips_api Pacer rule.
    """

    def __init__(self, pace_seconds=0.0, deadline=None, breaker=None,
                 sleep=None, monotonic=None, booking_check=None):
        self.interval = max(float(pace_seconds or 0.0),
                            EVENT_START_MIN_INTERVAL_S)
        self.deadline = deadline
        self.breaker = breaker
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self.booking_check = booking_check
        self._lock = threading.Lock()
        self._next_start = None
        self.starts = []  # reserved start times, for proof

    def _refusal(self, urgent):
        if self.deadline is not None and \
                self._monotonic() >= self.deadline:
            return "deadline_not_attempted"
        if self.breaker is not None and self.breaker.is_blocked():
            return "rate_limit:breaker_skipped"
        if not urgent and self.booking_check is not None and \
                self.booking_check():
            return "deferred_booking"
        return None

    def acquire(self, urgent=False, first=True):
        why = self._refusal(urgent)
        if why:
            if why == "rate_limit:breaker_skipped" and first and \
                    self.breaker is not None:
                self.breaker.note_skipped()
            return why
        with self._lock:
            now = self._monotonic()
            start = now if self._next_start is None else max(
                now, self._next_start)
            if self.deadline is not None and start >= self.deadline:
                return "deadline_not_attempted"
            self._next_start = start + self.interval
            self.starts.append(start)
            wait = start - now
        if wait > 0:
            self._sleep(wait)
        why = self._refusal(urgent)
        if why:
            if why == "rate_limit:breaker_skipped" and first and \
                    self.breaker is not None:
                self.breaker.note_skipped()
            return why
        return None

    def note_rate_limited(self):
        with self._lock:
            self.interval = min(self.interval * 2,
                                EVENT_START_MAX_INTERVAL_S)
            now = self._monotonic()
            self._next_start = max(self._next_start or now,
                                   now + self.interval)

    def for_event(self, event_id, urgent=False, started=None):
        """Per-event start callable for fetch_event(start_gate=...).

        Records the event in `started` (a set) on its first allowed
        start, so attempted counts name real attempts only. The
        callable carries .starts and .gate for proof in tests.
        """
        state = {"first": True}

        def _gate():
            first = state["first"]
            state["first"] = False
            why = self.acquire(urgent=urgent, first=first)
            if why is None and first and started is not None:
                with self._lock:
                    started.add(event_id)
            return why

        _gate.starts = self.starts
        _gate.gate = self
        return _gate


# Booking yield (16 Dec 2026): booking and the closing sweeps share
# one SportyBet rate budget. On 16 Dec a 24.7 min booking overlapped
# 23 sweep event fetches (T-20 15 + T-30 8, 12:18-12:40 WAT); the
# 12:29 WAT T-20 tick tripped its breaker and missed 4 of 5. The
# booker holds <run-dir>/booking.lock (flock) for its whole run, so
# the sweeps can see it and yield. The probe must NEVER take that
# lock, not even shared or briefly: BookingLock uses LOCK_EX|LOCK_NB
# and exits minting nothing if anything else holds it, so a probe
# lock held at the instant a booking starts would kill the booking.
# Instead scan /proc for another process holding the lock file open
# (the booker keeps the fd for the whole run; a crashed booker closes
# it). Measured 12 ms for a full fd scan on this box, 16 Dec 2026.
# Race left: a booking starting between probe and fetch overlaps one
# fetch; the next event yields. That is the safe direction.
BOOKING_YIELD_URGENT_MIN = 6.0


def booking_active(run_dir, proc_root="/proc"):
    """True when another process holds <run_dir>/booking.lock open.

    Read-only: creates nothing, locks nothing. A missing lock file
    means no booking has run in this folder yet. Own pid is excluded
    so a caller holding the file open does not yield to itself.
    """
    lock_path = os.path.join(run_dir, "booking.lock")
    try:
        st = os.stat(lock_path)
    except OSError:
        return False
    target = (st.st_dev, st.st_ino)
    own = str(os.getpid())
    try:
        pids = os.listdir(proc_root)
    except OSError:
        return False
    for pid in pids:
        if not pid.isdigit() or pid == own:
            continue
        fd_dir = os.path.join(proc_root, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                fst = os.stat(os.path.join(fd_dir, fd))
            except OSError:
                continue
            if (fst.st_dev, fst.st_ino) == target:
                return True
    return False


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def bind_reason_out(fetch, failures):
    """Bind reason_out into fetch only when it accepts the kwarg.

    The real fetch_event does; a patched or injected fake with the
    older (event_id, deadline, breaker) shape does not, and reason
    logging must never break the fetch itself. Such a fetch still
    gets the generic fetch_failed reason from the caller.
    """
    try:
        params = inspect.signature(fetch).parameters
    except (TypeError, ValueError):
        return fetch
    if "reason_out" in params or any(
            p.kind is inspect.Parameter.VAR_KEYWORD
            for p in params.values()):
        return partial(fetch, reason_out=failures)
    return fetch


def fetch_event(event_id, timeout=25, deadline=None, breaker=None,
                reason_out=None, start_gate=None,
                rate_limit_hook=None):
    """Live factsCenter event payload (data object) or None. curl, retries.

    Bookie success is bizCode == 10000. Any other bizCode (e.g. 19411
    rate limit) is rejected, never returned as event data -- a rate-limit
    payload has no `data` key, and the old `doc.get("data", doc)` fallback
    returned the whole error document as if it were event data. A payload
    with no `data` dict is likewise rejected. Returns None on any failure
    (the sweep retries next tick); a diagnostic goes to stderr so the
    sweep log shows WHY a capture was skipped. Mirrors the midday
    scraper's bizCode gate (midday_scrape.py curl_json / curl_to_file).

    Headers are the full Chrome set (Origin + Referer, as in
    book_slips_api.py get_json) and 19411 retries follow the 5/10/20/40s
    ladder, max 5 attempts, plus a 10s pause when a 19411 survives all
    attempts (the booker's post-19411-event pause). The thin UA+Accept
    headers with a 2-attempt retry timed the T-20 sweep out 4
    consecutive ticks on 6 Dec 2026.

    deadline (F1, 6 Dec 2026): a time.monotonic() timestamp, or None for
    no deadline (the old behaviour). Once the deadline is hit, no new
    attempt starts and no retry sleep is taken -- the fetch returns None
    at once so the sweep moves on (or ends) instead of burning the rest
    of the tick. A sleep that would cross the deadline is skipped the
    same way, and the curl itself is capped so it cannot run past the
    deadline either (the per-attempt timeout shrinks as the deadline
    approaches). The deadline bounds TOTAL tick time: the caller sets
    it once (main() at tick start) and every fetch in the tick shares it.
    With deadline=None the 5-attempt ladder is unbounded by any clock:
    under sustained 19411 one event can take ~210s (5 curls at up to
    25s each plus the 5/10/20/40s ladder and the 10s pause). Both
    production callers bind a deadline; a future caller that does not
    inherits that worst case.

    breaker (C1, 6 Dec 2026; trip-on-exhaustion decided 6 Dec 2026):
    a RateLimitBreaker shared across the tick's fetch_event calls, or
    None for no breaker. When the breaker is tripped (a fetch earlier
    in this tick ended in 19411 and the cooldown has not passed),
    fetch_event returns None at once with 0 curl calls -- the event
    is skipped, not attempted. Only a fetch whose retry ladder is
    exhausted with 19411 as the final outcome trips the breaker; a
    transient 19411 that recovers mid-event does not. The ladder
    itself is unchanged for an event that IS attempted: the breaker
    only decides WHETHER to attempt, never how the attempt retries.
    """
    from urllib.parse import quote
    url = EVENT_URL.format(eid=quote(event_id, safe=""))

    def _reason(code):
        # 18 Dec 2026 audit: the tick file named missed events but
        # not why, so a lost close could not be proven from disk.
        # Record the final failure category per event for the tick
        # record (rate_limit / removed / network / empty / deadline).
        if reason_out is not None:
            reason_out[event_id] = code

    def _reason_default(code):
        # A deadline exit after a real failure keeps that failure as
        # the cause; deadline is the reason only when nothing else
        # failed first.
        if reason_out is not None:
            reason_out.setdefault(event_id, code)
    if breaker is not None and breaker.is_blocked():
        # C1: a 19411 storm is in progress -- skip this event
        # entirely (0 curl calls) instead of burning its ladder.
        print(f"fetch_event {event_id}: skipped by rate-limit breaker",
              file=sys.stderr)
        breaker.note_skipped()
        _reason("rate_limit:breaker_skipped")
        return None

    def _past_deadline():
        return deadline is not None and time.monotonic() >= deadline

    def _sleep_or_give_up(seconds):
        """Sleep unless it would cross the deadline. False = stop now."""
        if deadline is None:
            time.sleep(seconds)
            return True
        if time.monotonic() + seconds > deadline:
            return False
        time.sleep(seconds)
        return True

    for attempt in range(5):
        if start_gate is not None:
            # Capacity mode: every attempt, retries included, takes
            # a paced start slot. A refusal (deadline, breaker,
            # booking yield) ends this fetch without a request.
            why = start_gate()
            if why:
                _reason_default(why)
                return None
        if _past_deadline():
            _reason_default("deadline")
            return None
        # Cap the curl so an attempt started just before the deadline
        # cannot run far past it (max-time 25s would otherwise add up
        # to ~25s past a 240s deadline; the tick still ends ~265s,
        # inside the 300s window, but the cap keeps it tight).
        eff_timeout = timeout
        if deadline is not None:
            eff_timeout = max(1, min(timeout, int(deadline - time.monotonic())))
        try:
            proc = subprocess.run(
                ["curl", "-sS", "--max-time", str(eff_timeout),
                 "-H", f"User-Agent: {UA}", "-H", "Accept: application/json",
                 "-H", "Origin: https://www.sportybet.com",
                 "-H", "Referer: https://www.sportybet.com/ng/", url],
                capture_output=True, text=True, timeout=eff_timeout + 2)
        except (subprocess.TimeoutExpired, OSError):
            _reason("network:transport")
            # Transport failure: back off like the booker's get_json
            # (2/4/6/8s) instead of re-firing immediately.
            if attempt < 4:
                if not _sleep_or_give_up(2 * (attempt + 1)):
                    return None
            continue
        if _past_deadline():
            # A slow-but-successful fetch that ran past the deadline:
            # drop it rather than spend more of the tick parsing it and
            # writing rows for it -- the tick is out of time.
            _reason_default("deadline")
            return None
        if proc.returncode != 0:
            _reason(f"network:curl_exit={proc.returncode}")
            if attempt < 4:
                if not _sleep_or_give_up(2 * (attempt + 1)):
                    return None
            continue
        try:
            doc = json.loads(proc.stdout or "")
        except ValueError:
            _reason("network:unparseable_body")
            # Truncated/unparseable body (the known egress failure
            # mode): retry with backoff like a transport error; a GET
            # is safe to retry.
            if attempt < 4:
                if not _sleep_or_give_up(2 * (attempt + 1)):
                    return None
                continue
            return None
        if not isinstance(doc, dict):
            _reason("network:non_dict_body")
            # A body that parses but is not a dict (null / bare string
            # from the egress path) is the same fault as a truncated
            # body: retry with backoff, do not give up at once.
            if attempt < 4:
                if not _sleep_or_give_up(2 * (attempt + 1)):
                    return None
                continue
            return None
        # --- bizCode gate (mirrors midday_scrape.py) ---
        biz = doc.get("bizCode")
        if biz is not None and biz != 10000:
            print(f"fetch_event {event_id}: rejected bizCode={biz} "
                  f"msg={str(doc.get('message'))[:120]!r}", file=sys.stderr)
            if biz == 19411:
                _reason("rate_limit:bizCode=19411")
                if rate_limit_hook is not None:
                    # Slow the shared start gate at once, including
                    # for the retries this ladder is about to take.
                    rate_limit_hook()
                # C1 trip-on-exhaustion (6 Dec 2026, Peter-decided):
                # a transient 19411 does NOT trip the breaker -- only
                # a fetch whose retry ladder is exhausted with 19411
                # as the final outcome trips it, so the next event in
                # this tick is skipped until the cooldown passes. A
                # 19411 on an intermediate attempt that is followed
                # by a successful retry leaves the breaker untripped
                # and the tick continues.
                if attempt < 4:
                    # rate limit: back off along the 5/10/20/40s ladder
                    # (book_slips_api.py get_json), don't hammer it
                    if not _sleep_or_give_up([5, 10, 20, 40][attempt]):
                        return None
                else:
                    # 19411 survived all 5 attempts: the fetch ENDS
                    # in 19411 -- trip the shared breaker. Then pause
                    # before the sweep moves to the next event
                    # (booker's post-19411 10s pause). Skipped when
                    # it would cross the deadline -- the next event
                    # will not be fetched anyway once the deadline is
                    # hit.
                    if breaker is not None:
                        breaker.trip()
                    if not _sleep_or_give_up(10):
                        return None
                continue
            # Any other bizCode is a deterministic error (bad/removed
            # event): do not burn the remaining attempts on it.
            _reason(f"removed:bizCode={biz}")
            return None
        data = doc.get("data")
        if not isinstance(data, dict):
            print(f"fetch_event {event_id}: no 'data' dict in payload "
                  f"(bizCode={biz})", file=sys.stderr)
            _reason("empty:no_data")
            if attempt < 4:
                if not _sleep_or_give_up(2 * (attempt + 1)):
                    return None
                continue
            return None
        if not book_index(data):
            # Empty book is transient, not success (23 Dec 2026
            # sr:match:77499746: no outcomes at 35 and 30 minutes
            # to kickoff, full book minutes later). Retry inside
            # the tick; exhausted returns None so the next tick
            # and the later T-20/T-10 windows retry capture.
            # No price is invented from an empty book.
            print(f"fetch_event {event_id}: empty book, retrying",
                  file=sys.stderr)
            _reason("empty_book")
            if attempt < 4:
                if not _sleep_or_give_up(2 * (attempt + 1)):
                    return None
                continue
            return None
        if reason_out is not None:
            reason_out.pop(event_id, None)
        return data
    _reason_default("fetch_failed")
    return None


def book_index(payload):
    """{(market_name, specifier): {"market_id": id, "prices": {outcome: odds}}}.

    Same indexing as book_prices (both the market name and desc), plus
    the market id. A later market with the same key overwrites an
    earlier one. Inactive outcomes (isActive False -- and int 0, which
    `is False` misses) are dropped; outcomes without a usable price
    (> 1.0, finite) are dropped.
    """
    out = {}
    for m in (payload or {}).get("markets") or []:
        if not isinstance(m, dict):
            continue
        spec = str(m.get("specifier") or "")
        prices = {}
        for o in m.get("outcomes") or []:
            if not isinstance(o, dict) or o.get("isActive") is False or o.get("isActive") == 0:
                continue
            odds = _num(o.get("odds"))
            if odds is not None and odds > 1.0 and o.get("desc") is not None:
                prices[str(o["desc"])] = odds
        if not prices:
            continue
        entry = {"market_id": m.get("id"), "prices": prices}
        for nm in dict.fromkeys((m.get("name"), m.get("desc"))):
            if nm:
                out[(str(nm), spec)] = entry
    return out


def book_prices(payload):
    """{(market_name, specifier): {outcome desc: odds}} from an event payload.

    Indexed under both the market name and desc. A later market with the
    same key overwrites an earlier one.
    """
    return {k: v["prices"] for k, v in book_index(payload).items()}


def iter_book_outcomes(payload):
    """Yield (market_id, market_name, specifier, outcome, odds) for every
    active outcome on the book (full-book capture, fix round 3 slice C).

    Each (market, specifier) block is yielded once even when it is
    indexed under both its name and its desc (the two keys share one
    prices dict); within a block every outcome is yielded once.
    """
    seen_blocks = set()
    for (name, spec), entry in book_index(payload).items():
        if id(entry["prices"]) in seen_blocks:
            continue
        seen_blocks.add(id(entry["prices"]))
        for outcome, odds in entry["prices"].items():
            yield entry["market_id"], name, spec, outcome, odds


def due_verdicts(verdicts, now, window_min=DEFAULT_WINDOW_MIN):
    """SELECTION verdicts whose kickoff is in (now, now + window_min]."""
    due = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        if not v.get("eventId"):
            # A malformed verdict with no eventId would burn the full
            # retry ladder on a URL that can never succeed (fetching
            # "None"): skip it and say so.
            print(f"due_verdicts: skipping verdict with no eventId: "
                  f"{str(v)[:120]!r}", file=sys.stderr)
            continue
        ko = oclv.parse_utc(v.get("kickoff_wat"))
        if ko is None:
            continue
        mins = (ko - now).total_seconds() / 60.0
        if 0.0 < mins <= window_min:
            due.append((v, ko, mins))
    return due


def due_fixtures(fixtures, now, window_min, window_max):
    """Fixtures whose kickoff is in (now + window_min, now + window_max].

    D-14: the sweep is due on every scored candidate, not only on
    fixtures with a shipped pick -- so the due universe is the
    fixture list (events.json + early_events.json), with the verdicts
    only annotating the capture (odds_taken). A fixture without a
    parseable kickoff is never due (it cannot be placed on the
    timeline); a fixture without an eventId is skipped and reported.
    Returns [(fixture, kickoff, minutes_to_kickoff)].
    """
    due = []
    for fx in fixtures or []:
        if not isinstance(fx, dict):
            continue
        if not fx.get("eventId"):
            print(f"due_fixtures: skipping fixture with no eventId: "
                  f"{str(fx)[:120]!r}", file=sys.stderr)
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


def _load_json_list(path, slim=False):
    if slim:
        import fixture_stream
        return fixture_stream.load_slim_fixtures(path)
    """Events/verdicts file -> list. A missing or corrupt file
    degrades to [] (a missing board is normal before it exists)."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    if isinstance(doc, dict):
        return doc.get("events") or doc.get("verdicts") or doc.get("fixtures") or []
    return doc if isinstance(doc, list) else []


# Market-name -> canonical family, for verdicts that do not carry
# market_family. ONLY the families with a corroborating partner set are
# inferred (1X2, DC, DNB, totals, BTTS): halves / team totals / corners
# / cards / both-halves / AH have no partner concept in
# _closing_block_prices, so inferring them would change nothing -- they
# stay unusable by design. Deliberately exact on the market name: a
# "1st Half - Over/Under" pick must NOT inherit the full-time totals
# block (its "Over 1.5" would match the wrong market's price).
# DO NOT extend this map: family-less picks stay unusable by design
# (pinned by test_halves_market_gets_no_inference and
# test_explicit_family_still_wins). Full-book capture sets the family
# explicitly via family_for_market() below instead.
_FAMILY_BY_MARKET_NAME = {
    "1X2": "1x2",
    "Double Chance": "double_chance",
    "Draw No Bet": "draw_no_bet",
    "GG/NG": "btts",
    "Both Teams To Score": "btts",
    "Over/Under": "totals",
}


def family_for_pick(pick):
    """Canonical family for a pick: its market_family when present, else
    the market-name inference above, else None (unusable, never guessed).

    Evidence: the 1 Dec verdicts.json carries market_family None on all
    180 picks, so all 25 closing rows captured that day were published
    unusable and CLV was 0/123. The v6 board populates the family, so
    this is a fallback for a family-less pick, not the primary path.
    """
    fam = pick.get("market_family")
    if fam:
        return fam
    return _FAMILY_BY_MARKET_NAME.get(str(pick.get("market") or "").strip())


# (market name, market id) -> canonical family, used ONLY for the
# synthetic picks full-book capture builds (capture_due /
# closing_snapshot_driver.snapshot_event). Market ids are verified
# from the 4 Dec verdicts / jsonl / the live-shape payload fixture:
# DNB is id "11" live (not "20"), Away O/U is "20", and "Handicap"
# is id "14" (3-way) vs id "16" (Asian Handicap) -- the id is the
# only thing that tells those two apart, so it is consulted first.
# Names alone disambiguate everything else. Unknown markets return
# None: the row is still captured, published unusable (fail-closed).
_FAMILY_BY_MARKET_ID = {
    ("Handicap", "14"): "handicap_3way",
    ("Handicap", "16"): "asian_handicap",
    ("Asian Handicap", "16"): "asian_handicap",
    ("Draw No Bet", "11"): "draw_no_bet",
}

# Exact market names -> canonical family (full-book capture only).
# The " Or Over/Under X.5" suffix rule covers the OR-combo markets
# (Home/Away/Draw Team Or Over/Under X.5) under result_and_totals.
_FAMILY_BY_MARKET_NAME_FULL = {
    "1X2": "1x2",
    "Double Chance": "double_chance",
    "Draw No Bet": "draw_no_bet",
    "GG/NG": "btts",
    "Both Teams To Score": "btts",
    "Over/Under": "totals",
    "Goal Bounds": "goal_bounds",
    "Both Halves Under X.5": "both_halves",
    "Home To Win Either Half": "halves",
    "Away To Win Either Half": "halves",
    "2nd Half - Double Chance": "halves",
    "1st Half - Over/Under": "halves",
    "2nd Half - Total": "second_half_goals",
    "Home Team Total Corners": "corners",
    "Away Team Total Corners": "corners",
    "Total Corners": "corners",
    "Home O/U": "team_totals",
    "Away O/U": "team_totals",
    "1X2 & Over/Under": "result_and_totals",
    "Double Chance & Total": "result_and_totals",
}


def family_for_market(market_name, market_id=None):
    """Canonical family for one market on the book (full-book capture).

    Id first (it disambiguates Handicap 14 vs 16), then the exact
    market name, then the OR-combo / Excluded-Goals name rules.
    Returns None for an unknown market -- never guessed.
    """
    name = str(market_name or "").strip()
    if market_id is not None:
        fam = _FAMILY_BY_MARKET_ID.get((name, str(market_id)))
        if fam:
            return fam
    fam = _FAMILY_BY_MARKET_NAME_FULL.get(name)
    if fam:
        return fam
    if name.startswith("Excluded Goals"):
        return "excluded_number_of_goals"
    if name.endswith(" Or Over X.5") or name.endswith(" Or Under X.5"):
        return "result_and_totals"
    return None


# Families whose two-way complement (Over X / Under X, Yes / No) in the
# same market block corroborates a quote (fix round 3 slice C). 1X2 /
# DC keep their trio rule and AH keeps NO partner concept (pinned);
# totals / DNB / BTTS already resolve through the partners map above,
# so listing them here only covers outcomes that map misses.
_PAIR_FAMILIES = frozenset({
    "totals", "asian_totals", "second_half_goals", "both_halves",
    "halves", "corners", "team_totals", "result_and_totals",
})

# Families whose full block (3+ mutually exclusive outcomes,
# sum(1/v) > 1) corroborates a quote: the block is the market's own
# partition, so a price that fits the partition is corroborated.
# Handicap 3-way trios (one handicap per block), result & totals
# combos (one line per block: 6 outcomes), 2nd Half DC (one trio).
# 1X2 / DC are excluded (their trio rule is authoritative -- an
# incomplete trio is never rescued by a partial partition) and AH is
# excluded (pinned: no partner concept). Goal Bounds is NOT here --
# its ranges overlap, so no partition sum exists; it gets the subset
# rule in _closing_block_prices instead. Excluded Goals is NOT here
# either -- its outcomes are overlapping "not exactly N" events with
# no subset relation, so it has no block-internal check and stays
# unusable (known gap).
_PARTITION_FAMILIES = frozenset({
    "handicap_3way", "result_and_totals", "halves",
})


def _complement(outcome):
    """The two-way complement of an outcome, or None.

    Over X <-> Under X (same line text), Yes <-> No. Anything else
    (a 1X2 side, a DC leg, a Goal Bounds range, an AH side) has no
    complement in this sense.
    """
    if outcome.startswith("Over "):
        return "Under " + outcome[5:]
    if outcome.startswith("Under "):
        return "Over " + outcome[6:]
    if outcome == "Yes":
        return "No"
    if outcome == "No":
        return "Yes"
    return None


def _parse_goal_range(outcome):
    """(lo, hi) inclusive goal-count interval for a Goal Bounds range.

    '0' -> (0, 0); '1' -> (1, 1); '1-3' -> (1, 3); '2-5+' -> (2, 99);
    '5+' -> (5, 99). Returns None for an unparseable range.
    """
    s = str(outcome).strip()
    m = re.match(r"^(\d+)-(\d+)\+?$", s)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return (lo, 99) if s.endswith("+") else (lo, hi)
    m = re.match(r"^(\d+)\+?$", s)
    if m:
        lo = int(m.group(1))
        return (lo, 99) if s.endswith("+") else (lo, lo)
    return None


def _closing_block_prices(pick, prices):
    """(ours, usable, why) for one pick against a snapshot book.

    Corroboration (ORACLE settle_daily.closing_quote_for, verbatim rule):
    1X2 and DC are THREE-leg markets -- the FULL trio must be present and
    sum(1/v) over all three must exceed 1. DNB / totals / BTTS are
    TWO-way markets -- the partner leg must be present and
    1/ours + 1/theirs > 1. A single partner leg of a 1X2 trio does NOT
    corroborate anything (1/ours + 1/partner is below 1 for any real
    three-way price); the earlier adapter version made exactly that
    mistake and marked nearly every 1X2/DC quote unusable.

    Fix round 3 slice C (5 Dec 2026) adds rules AFTER the ones above,
    for the families the fixed engine picks:
    - Complement pair: a two-way market whose complement (Over X /
      Under X, Yes / No) sits in the SAME market block with positive
      overround corroborates (second_half_goals, both_halves, halves,
      corners, team_totals, result_and_totals Yes/No arms).
    - Goal Bounds subset ordering: Goal Bounds ranges OVERLAP (1-3
      and 1-4 both win on 2 goals), so no partition sum exists -- the
      check is the subset ordering instead. A strict subset range must
      carry longer-or-equal odds than every range containing it (a
      subset event is less likely). Validated on the 4 Dec book: 9,061
      nested pairs across 221 Goal Bounds blocks, 0 ordering
      violations. At least one comparable range must be present.
    - Partition: a market whose block carries 3+ mutually exclusive
      outcomes summing to overround > 1 corroborates (Handicap 3-way
      trios, result & totals combos, 2nd Half DC). AH keeps NO partner
      concept (pinned) and 1X2 / DC keep their trio rule -- no new
      rule ever rescues them. Excluded Goals has NO block-internal
      check (its outcomes are overlapping "not exactly N" events with
      no subset relation) and stays unusable -- a known gap, 1 pick
      on the 4 Dec re-run board.

    Block lookup prefers the pick's own market name: (specifier,
    outcome) alone is ambiguous on a real book (a DNB "Home" shares
    both with 1X2 "Home"; Home O/U "Over 0.5" shares both with
    full-time Over/Under "Over 0.5"). A pick with no market name, or
    whose name matches no block, falls back to the first block with
    the specifier + outcome -- the previous behaviour, unchanged.
    """
    fam = family_for_pick(pick)
    outcome = str(pick.get("outcome") or "").strip()
    spec = str(pick.get("specifier") or "")
    name = str(pick.get("market") or "").strip()
    outs = None
    fallback = None
    for (nm, sp), block in prices.items():
        if sp == spec and outcome in block:
            if nm == name or (name and nm.startswith(name + "#")):
                outs = block
                break
            if fallback is None:
                fallback = block
    if outs is None:
        outs = fallback
    if outs is None:
        return None, False, "outcome not on the book at capture time (suspended / withdrawn)"
    ours = outs.get(outcome)
    if fam == "1x2":
        trio = [outs.get(o) for o in ("Home", "Draw", "Away")]
        if any(v is None for v in trio):
            return ours, False, "1x2 incomplete in the snapshot (missing leg)"
        total = sum(1.0 / v for v in trio)
        if total <= 1.0:
            return ours, False, ("1x2 trio complete but implied overround %.3f <= 1 "
                                 "-- feed-swap suspect, quote unusable" % total)
        return ours, True, "1x2 trio complete, implied overround %.3f" % total
    if fam == "double_chance":
        trio = [outs.get(o) for o in ("Home or Draw", "Home or Away", "Draw or Away")]
        if any(v is None for v in trio):
            return ours, False, "dc trio incomplete in the snapshot (missing leg)"
        total = sum(1.0 / v for v in trio)
        if total <= 1.0:
            return ours, False, ("dc trio complete but implied overround %.3f <= 1 "
                                 "-- feed-swap suspect, quote unusable" % total)
        return ours, True, "dc trio complete, implied overround %.3f" % total
    partners = {}
    if fam == "draw_no_bet":
        partners = {"Home": "Away", "Away": "Home"}
    elif fam in ("totals", "asian_totals"):
        if outcome.startswith("Over"):
            partners = {outcome: "Under " + outcome.split(" ", 1)[1]}
        elif outcome.startswith("Under"):
            partners = {outcome: "Over " + outcome.split(" ", 1)[1]}
    elif fam == "btts":
        partners = {"Yes": "No", "No": "Yes"}
    if outcome in partners:
        theirs = outs.get(partners[outcome])
        if theirs is None:
            return ours, False, "partner leg absent -- quote uncorroborated"
        overround = 1.0 / ours + 1.0 / theirs
        if overround <= 1.0:
            return ours, False, ("pair complete but implied overround %.3f <= 1 "
                                 "-- feed-swap suspect, quote unusable" % overround)
        return ours, True, "pair complete, implied overround %.3f" % overround
    if fam in _PAIR_FAMILIES:
        comp = _complement(outcome)
        if comp is not None:
            theirs = outs.get(comp)
            if theirs is None:
                return ours, False, "partner leg absent -- quote uncorroborated"
            overround = 1.0 / ours + 1.0 / theirs
            if overround <= 1.0:
                return ours, False, ("pair complete but implied overround %.3f <= 1 "
                                     "-- feed-swap suspect, quote unusable" % overround)
            return ours, True, "pair complete, implied overround %.3f" % overround
    if fam == "goal_bounds":
        ours_range = _parse_goal_range(outcome)
        if ours_range is None:
            return ours, False, ("goal-bounds range %r unparseable "
                                 "-- quote uncorroborated" % outcome)
        comparable = 0
        for other, other_odds in outs.items():
            if other == outcome:
                continue
            r = _parse_goal_range(other)
            if r is None:
                continue
            if (ours_range[0] >= r[0] and ours_range[1] <= r[1]
                    and ours_range != r):
                # Ours is a strict subset of the other range: ours is
                # less likely, so its odds must be longer (or equal).
                comparable += 1
                if ours < other_odds - 0.01:
                    return ours, False, ("goal-bounds subset ordering violated: "
                                         "%r @%.2f is shorter than containing range "
                                         "%r @%.2f -- feed-swap suspect, quote "
                                         "uncorroborated" % (outcome, ours, other, other_odds))
            elif (r[0] >= ours_range[0] and r[1] <= ours_range[1]
                    and ours_range != r):
                # The other range is a strict subset of ours: ours must
                # be shorter (or equal).
                comparable += 1
                if ours > other_odds + 0.01:
                    return ours, False, ("goal-bounds subset ordering violated: "
                                         "%r @%.2f is longer than contained range "
                                         "%r @%.2f -- feed-swap suspect, quote "
                                         "uncorroborated" % (outcome, ours, other, other_odds))
        if comparable == 0:
            return ours, False, ("goal-bounds range has no comparable range in "
                                 "the block -- quote uncorroborated")
        return ours, True, ("goal-bounds subset ordering holds across %d "
                            "comparable ranges" % comparable)
    if fam in _PARTITION_FAMILIES and len(outs) >= 3:
        total = sum(1.0 / v for v in outs.values())
        if total <= 1.0:
            return ours, False, ("partition implies no overround (%.3f) "
                                 "-- feed-swap suspect, quote uncorroborated" % total)
        return ours, True, ("partition complete (%d outcomes), implied "
                            "overround %.3f" % (len(outs), total))
    return ours, False, f"no partner concept for family {fam!r} -- price published, excluded from CLV mean"


def closing_quote_for(pick, prices):
    """(odds, usable, why) for one pick against a snapshot's price book.

    Usable only when the market's full corroborating set is present AND
    its implied overround exceeds 1 (ORACLE rule above). Families with
    no partner concept are published but unusable -- never a fake CLV.
    """
    ours, usable, why = _closing_block_prices(pick, prices)
    if ours is None:
        return None, False, why
    if not usable:
        return ours, False, why
    return ours, True, f"corroborated ({why})"


def resolve_market_id(market_id, market_name, spec, picks):
    """Payload market id, or a due pick's market_id as fallback.

    Live payloads always carry ids, so the fallback never fires
    there. It exists for id-less payloads (synthetic/legacy): the
    pick-only writers stamped entries with the verdict's market_id,
    and match_closing_price keys on market_id, so without the fallback
    a full-book entry from an id-less payload would never match its
    own due pick. Non-pick markets keep the payload's id (None when
    absent) -- a later pick for them can only match by id when the
    payload carried one, which live payloads always do.
    """
    if market_id is not None and str(market_id) != "":
        return market_id
    for p in picks:
        v = p[0] if isinstance(p, tuple) else p
        if not isinstance(v, dict):
            continue
        if (str(v.get("market") or "") == str(market_name or "")
                and str(v.get("specifier") or "") == str(spec or "")):
            return v.get("market_id")
    return market_id


def _event_rows(event_id, picks, payload, now):
    """Closing rows for one fetched event. Returns (rows, n_outcomes).

    Shared by the sequential and capacity-parallel fetch paths, so
    both write identical rows from the same payload: exact identity
    is market name plus specifier plus outcome on every row.
    """
    prices = book_prices(payload)
    taken_by_key = {}
    for v, _ko, _mins in picks:
        taken_by_key[(str(v.get("market_id") or ""),
                      str(v.get("specifier") or ""),
                      str(v.get("outcome") or "").strip())] = v.get("odds")
    ko = picks[0][1]
    mins = picks[0][2]
    seen_at = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    ko_utc = ko.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    event_rows = []
    n_outcomes = 0
    for market_id, market_name, spec, outcome, _book_odds in iter_book_outcomes(payload):
        n_outcomes += 1
        pick = {"market": market_name, "market_id": market_id,
                "market_family": family_for_market(market_name, market_id),
                "specifier": spec, "outcome": outcome}
        odds, usable, why = closing_quote_for(pick, prices)
        if odds is None:
            continue  # outcome off the book: no row (missing is not zero)
        event_rows.append({
            "eventId": event_id,
            "market": market_name, "market_family": pick["market_family"],
            "market_id": resolve_market_id(market_id, market_name, spec, picks),
            "specifier": spec,
            "outcome": outcome,
            "odds_closing": odds,
            "odds_taken": taken_by_key.get(
                (str(market_id or ""), str(spec or ""), str(outcome).strip())),
            "usable": usable, "usable_why": why,
            "seen_at": seen_at,
            "kickoff_utc": ko_utc,
            "minutes_to_ko": round(mins, 1),
            "source": "bookie:close",
        })
    return event_rows, n_outcomes


def capture_due(verdicts, now, window_min=DEFAULT_WINDOW_MIN, fetch=None,
                deadline=None, on_event_rows=None, breaker=None,
                fixtures=None, attempted_out=None,
                pace_seconds=0.0, sleep=None, booking_check=None,
                deferred_out=None, failures_out=None,
                captured_ids=None, monotonic=None):
    """Capture closing rows for due verdicts. Returns list of row dicts.

    fixtures (D-14): when given, the due universe is the fixture
    list, not the verdicts -- every scored candidate gets a capture
    attempt, not only fixtures with a shipped pick. The verdicts then
    only annotate the rows (odds_taken for the due pick's shape); a
    fixture with no verdict is captured with odds_taken None on every
    row. When fixtures is None, the old verdicts-only behaviour
    applies. attempted_out, when given, is filled with the eventIds
    the tick actually attempted to fetch (a deadline break before the
    fetch leaves the event out -- due but unattempted, which the tick
    record counts as missed).

    fetch defaults to None, resolved to fetch_event at call time (not
    bound at def time): mock.patch.object(closing_odds, "fetch_event")
    then actually stubs the default fetch, instead of silently hitting
    the real network.

    breaker (C1, 6 Dec 2026): a RateLimitBreaker shared across the
    tick's fetches, or None for a fresh one (capture_due is called
    once per tick, so a fresh breaker per call is per-tick state).
    It is bound into the real fetch_event via partial; an injected
    fake fetch never sees it (a fake does not call fetch_event, so
    there is nothing to gate). main() passes its own breaker in so
    the tick summary can report how many events it skipped.

    FULL-BOOK capture (fix round 3 slice C): the due verdicts decide
    WHICH EVENTS are due, but every active outcome of every market on
    the fetched book gets a row -- not just the due pick. The 4 Dec
    pick-only capture recorded exactly one shape per fixture, so a
    re-run pick on a different shape had no closing price (5 of 110
    matched). A row per outcome makes any later pick matchable; the
    fetch already returns the whole payload, so this costs no extra
    API call. Rows keep the historical shape; rows for non-pick
    outcomes carry odds_taken None (no board price was taken on them)
    and market_family from family_for_market() (None for an unknown
    market -- published unusable, never guessed). The due pick's own
    row is identical to before (odds_taken = the verdict's odds).

    F1 (6 Dec 2026):
    - Due events are fetched MOST-URGENT FIRST (minutes-to-kickoff
      ascending), so the fixtures closest to kickoff are captured
      before the tick runs out of time. Previously the sweep walked
      the verdicts file in order, so a slow tick could lose exactly
      the fixtures about to kick off.
    - deadline is a time.monotonic() timestamp (None = no deadline).
      The real fetch_event gets it bound in (injected fakes keep the
      plain fetch(event_id) call, so test doubles are unaffected);
      the event loop also stops once the deadline is hit. The
      deadline bounds TOTAL tick time, not one event.
    - on_event_rows, when given, is called once per event with that
      event's rows as they are built (main() uses it to append each
      event's rows to the jsonl immediately, so a kill at the 300s
      cron timeout leaves the rows captured so far on disk instead
      of discarding the whole tick). The full row list is still
      returned, so callers that do not pass a callback see no change.
    """
    rows = []
    by_event = {}
    if fixtures is not None:
        # D-14: due on every fixture in the window; the verdicts only
        # annotate (odds_taken). A fixture with no verdict at all
        # carries an empty verdict dict -- its rows still capture the
        # full book, with odds_taken None throughout.
        verdict_by_event = {}
        for v in verdicts or []:
            if isinstance(v, dict) and v.get("eventId"):
                verdict_by_event.setdefault(v["eventId"], []).append(v)
        for fx, ko, mins in due_fixtures(fixtures, now, 0.0, window_min):
            eid = fx.get("eventId")
            vs = verdict_by_event.get(eid) or [{}]
            by_event.setdefault(eid, []).extend((v, ko, mins) for v in vs)
    else:
        for v, ko, mins in due_verdicts(verdicts, now, window_min):
            by_event.setdefault(v.get("eventId"), []).append((v, ko, mins))
    if fetch is None:
        fetch = fetch_event
    breaker_passed = breaker is not None
    if breaker is None:
        # Per-tick state: a fresh breaker per capture_due call. main()
        # may pass its own in instead, so the tick summary can report
        # how many events the breaker skipped.
        breaker = RateLimitBreaker()
    # E3 (11 Dec 2026): fixtures with a shipped SELECTION are fetched
    # first (most-urgent first within each group), then the rest of
    # the due universe. Under SportyBet rate limiting the tick may
    # not reach every due fixture; the closes that feed headline CLV
    # must not be the ones lost. pace_seconds staggers requests
    # between fetches (client-side pacing against the shared rate
    # limit); 0 keeps the old unpaced behaviour.
    def _shipped(picks):
        return any(isinstance(v, dict) and v.get("verdict") == "SELECTION"
                   for v, _ko, _mins in picks)
    # 19 Dec 2026: a first capture outranks refreshing an existing
    # close. The 13:16 WAT tick had 36 due, hit the deadline after
    # 21 attempts and left 13 never attempted, while later ticks
    # spent their budget re-fetching events already captured. The
    # refresh still runs, after every uncaptured event, so the
    # close stays the latest pre-kickoff price when time allows.
    _captured = captured_ids or set()
    ordered = sorted(by_event.items(),
                     key=lambda kv: (1 if kv[0] in _captured else 0,
                                     0 if _shipped(kv[1]) else 1,
                                     kv[1][0][2], kv[0]))
    if failures_out is None:
        failures_out = {}
    effective_fetch = fetch
    if fetch is fetch_event:
        # Bind the deadline AND the breaker into the real fetch. A
        # partial with deadline=None / a fresh breaker is a
        # pass-through; binding unconditionally (rather than only when
        # a deadline is set) keeps one code path. An injected fake
        # never takes this branch, so a fake fetch is unaffected.
        effective_fetch = bind_reason_out(
            partial(fetch_event, deadline=deadline, breaker=breaker),
            failures_out)
    elif deadline is not None or breaker_passed:
        # The deadline (and the breaker) are silently dropped for a
        # non-identical fetch (a wrapper / partial / delegating double
        # runs the full ladder past it, with only the loop-break below
        # as backstop). Say so loudly instead of letting it pass
        # unnoticed. A fake fetch bypasses the breaker by design --
        # it never calls fetch_event.
        if deadline is not None:
            print(f"capture_due: deadline set but fetch is not fetch_event "
                  f"({type(fetch).__name__}); the fetch runs unbounded",
                  file=sys.stderr)
        if breaker_passed:
            print(f"capture_due: breaker passed but fetch is not "
                  f"fetch_event ({type(fetch).__name__}); the breaker "
                  f"is not consulted", file=sys.stderr)
    if sleep is None:
        sleep = time.sleep
    mono = monotonic or time.monotonic
    if (fetch is fetch_event and pace_seconds and pace_seconds > 0
            and len(ordered) >= CAPACITY_PARALLEL_MIN_DUE):
        # Capacity mode (19 Dec 2026): bounded parallel fetches
        # behind one StartGate. Starts stay at the proven interval
        # (retries included), the breaker, deadline and booking
        # yield stop new starts at the gate, and rows are built by
        # the same _event_rows as the sequential path. Completion
        # handling stays on this thread, so on_event_rows writes
        # never race. Small ticks keep the sequential path below.
        booking_cache = {"at": None, "active": False}

        def _booking_active():
            if booking_check is None:
                return False
            now_mono = mono()
            if booking_cache["at"] is None or \
                    now_mono - booking_cache["at"] >= 1.0:
                booking_cache["at"] = now_mono
                booking_cache["active"] = bool(booking_check())
            return booking_cache["active"]

        gate = StartGate(pace_seconds=pace_seconds, deadline=deadline,
                         breaker=breaker, sleep=sleep, monotonic=mono,
                         booking_check=_booking_active)
        eligible = []
        for event_id, picks in ordered:
            urgent_shipped = (_shipped(picks)
                              and picks[0][2] <= BOOKING_YIELD_URGENT_MIN)
            if _booking_active() and not urgent_shipped:
                if deferred_out is not None:
                    deferred_out.append(event_id)
                failures_out[event_id] = "deferred_booking"
                print(f"capture_due {event_id}: deferred, booking active",
                      file=sys.stderr)
                continue
            eligible.append((event_id, picks, urgent_shipped))
        started = set()

        def _work(item):
            event_id, picks, urgent_shipped = item
            payload = fetch_event(
                event_id, deadline=deadline, breaker=breaker,
                reason_out=failures_out,
                start_gate=gate.for_event(event_id,
                                          urgent=urgent_shipped,
                                          started=started),
                rate_limit_hook=gate.note_rate_limited)
            return event_id, picks, payload

        with ThreadPoolExecutor(
                max_workers=CAPACITY_MAX_WORKERS) as pool:
            futures = [pool.submit(_work, item) for item in eligible]
            for fut in as_completed(futures):
                event_id, picks, payload = fut.result()
                if payload is None:
                    failures_out.setdefault(event_id, "fetch_failed")
                    if failures_out.get(event_id) == "deferred_booking" \
                            and deferred_out is not None \
                            and event_id not in deferred_out:
                        deferred_out.append(event_id)
                    continue
                event_rows, n_outcomes = _event_rows(
                    event_id, picks, payload, now)
                if on_event_rows is not None:
                    try:
                        on_event_rows(event_rows)
                    except Exception as exc:  # noqa: BLE001
                        print(f"capture_due {event_id}: on_event_rows "
                              f"failed ({exc!r}); rows will be retried "
                              f"by the caller's safety net",
                              file=sys.stderr)
                if not event_rows:
                    failures_out[event_id] = (
                        "empty_book" if not n_outcomes
                        else "no_usable_quote")
                rows.extend(event_rows)
        if attempted_out is not None:
            attempted_out.extend(
                event_id for event_id, _p, _u in eligible
                if event_id in started)
        return rows
    for idx, (event_id, picks) in enumerate(ordered):
        if deadline is not None and time.monotonic() >= deadline:
            for rest_id, _rest in ordered[idx:]:
                failures_out.setdefault(rest_id,
                                        "deadline_not_attempted")
            break
        if booking_check is not None and booking_check():
            # Yield the shared rate budget to the booking run, checked
            # per event so a booking starting mid-tick stops later
            # fetches. One override: a shipped selection inside
            # BOOKING_YIELD_URGENT_MIN of kickoff fetches anyway, its
            # close is unrecoverable after kickoff and the next tick
            # may land after it. Everything else defers to a later
            # tick (still inside the 20 min window) and is named in
            # deferred_out, never silently dropped.
            urgent_shipped = (_shipped(picks)
                              and picks[0][2] <= BOOKING_YIELD_URGENT_MIN)
            if not urgent_shipped:
                if deferred_out is not None:
                    deferred_out.append(event_id)
                failures_out[event_id] = "deferred_booking"
                print(f"capture_due {event_id}: deferred, booking active",
                      file=sys.stderr)
                continue
        if idx and pace_seconds and pace_seconds > 0:
            # Stagger requests; never pace past the tick deadline.
            wait = pace_seconds
            if deadline is not None:
                wait = min(wait, max(0.0, deadline - time.monotonic()))
            if wait > 0:
                sleep(wait)
            if deadline is not None and time.monotonic() >= deadline:
                for rest_id, _rest in ordered[idx:]:
                    failures_out.setdefault(rest_id,
                                            "deadline_not_attempted")
                break
        if attempted_out is not None:
            attempted_out.append(event_id)
        payload = effective_fetch(event_id)
        if payload is None:
            failures_out.setdefault(event_id, "fetch_failed")
            continue  # retried next tick
        event_rows, n_outcomes = _event_rows(event_id, picks, payload, now)
        if on_event_rows is not None:
            try:
                on_event_rows(event_rows)
            except Exception as exc:  # noqa: BLE001 - a write failure
                # must not kill the fetch loop: log it and fall through
                # so the caller's safety net can complete the unwritten
                # rows. Only the callback error is swallowed, never the
                # fetch error (a failed fetch already returned None).
                print(f"capture_due {event_id}: on_event_rows failed "
                      f"({exc!r}); rows will be retried by the caller's "
                      f"safety net", file=sys.stderr)
        if not event_rows:
            # Fetched fine but nothing usable on the book: name it,
            # so an empty book is not read as a fetch failure.
            failures_out[event_id] = ("empty_book" if not n_outcomes
                                      else "no_usable_quote")
        rows.extend(event_rows)
    return rows


def _acquire_tick_lock(run_dir):
    """Exclusive non-blocking flock on <run-dir>/.t20.lock.

    Returns the fd on success, None when another tick holds it (the
    caller exits 0 quietly). Mirrors closing_snapshot_driver.py's
    .t30m.lock: two T-20 ticks must never append to the same jsonl
    concurrently -- both hold a per-process `seen` snapshot from tick
    start, so both would write the same rows (duplicates), and their
    separate 8 KB Python buffers flush multi-row chunks through
    O_APPEND with no atomicity guarantee for multi-KB appends, so
    chunks can interleave mid-line and produce torn lines. The lock
    is dedicated to the T-20 jsonl (it does NOT guard
    closing_prices.json, which has its own .t30m.lock), so the two
    jobs can still run concurrently -- they write different files.
    """
    os.makedirs(run_dir, exist_ok=True)
    lock_path = os.path.join(run_dir, ".t20.lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _existing_close_keys(out_path):
    """(eventId, market_id, specifier, outcome, odds_closing) keys
    already in a closing jsonl file (for the append dedupe in main).

    A corrupt/unparseable line is skipped, never fatal: the dedupe is
    best-effort, and a missed key only re-appends a duplicate row.
    """
    keys = set()
    if not os.path.exists(out_path):
        return keys
    # Fast path (19 Dec 2026): full json.loads per row measured 18s
    # on the day file under CPU load, inside the tick deadline.
    # Extract only the five key fields by regex; any line the regex
    # cannot read exactly falls back to full parsing, so keys stay
    # identical to the parsed form (pinned by test).
    # Rows are written in one fixed field order (eventId, market,
    # market_family, market_id, specifier, outcome, odds_closing),
    # so one anchored regex reads a whole row. Anything else falls
    # back to full parsing below.
    s = r'"((?:[^"\\]|\\.)*)"'
    row_pat = re.compile(
        r'^\{"eventId":\s*(?:%s|null).*?"market_id":\s*(?:%s|(-?[\d.]+)|null)'
        r'.*?"specifier":\s*(?:%s|null).*?"outcome":\s*(?:%s|null)'
        r'.*?"odds_closing":\s*(-?[\d.]+|null)' % (s, s, s, s))
    names = ("eventId", "market_id", "specifier", "outcome",
             "odds_closing")
    try:
        with open(out_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                m = row_pat.search(line)
                vals = None
                if m is not None:
                    try:
                        def _s(g):
                            return None if g is None else json.loads(
                                '"%s"' % g)
                        mid = _s(m.group(2))
                        if mid is None and m.group(3) is not None:
                            num = float(m.group(3))
                            mid = int(num) if num.is_integer() else num
                        vals = {
                            "eventId": _s(m.group(1)),
                            "market_id": mid,
                            "specifier": _s(m.group(4)),
                            "outcome": _s(m.group(5)),
                            "odds_closing": (None if m.group(6) == "null"
                                             else float(m.group(6))),
                        }
                    except ValueError:
                        vals = None
                if vals is None:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    vals = {name: r.get(name) for name in names}
                keys.add((vals["eventId"],
                          str(vals["market_id"] or ""),
                          str(vals["specifier"] or ""),
                          str(vals["outcome"] or "").strip(),
                          vals["odds_closing"]))
    except OSError:
        return set()
    return keys


def latest_closing(rows, event_id, market_id=None, specifier=None, outcome=None):
    """Latest closing row for a candidate strictly before its kickoff.

    rows: closing_odds/<date>.jsonl rows. Returns the row or None.
    Undated rows and rows at/after kickoff are dropped (ORACLE window rule).
    """
    best = None
    best_at = None
    for r in rows or []:
        if r.get("eventId") != event_id:
            continue
        if market_id is not None and str(r.get("market_id") or "") != str(market_id):
            continue
        if specifier is not None and str(r.get("specifier") or "") != str(specifier or ""):
            continue
        if outcome is not None and str(r.get("outcome") or "").strip() != str(outcome).strip():
            continue
        seen = oclv.parse_utc(r.get("seen_at"))
        ko = oclv.parse_utc(r.get("kickoff_utc"))
        if seen is None or ko is None or seen >= ko:
            continue
        if best_at is None or seen > best_at:
            best, best_at = r, seen
    return best


def movement(odds_open, odds_close):
    """Price movement from the OPENING price to the close.

    (odds_open - close) / odds_open. odds_open is GOAT AI's own
    opening price (the stamped odds_open -- see odds_open.py -- falling
    back to the events.json first scrape), NOT the board price. None when
    either price is unusable; never 0 by default.
    """
    o, c = _num(odds_open), _num(odds_close)
    if o is None or c is None or o <= 1.0 or c <= 1.0:
        return None
    return (o - c) / o


def main(argv=None):
    # Lock first (19 Dec 2026): the loads below (verdicts, slim
    # fixtures, dedupe scan) measured ~40s under CPU load inside the
    # tick deadline. A tick that will only skip because another tick
    # holds the lock must not pay them first, and the dedupe `seen`
    # snapshot must be taken under the lock so it cannot go stale
    # between scan and append.
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    run_dir = pre.parse_known_args(argv)[0].run_dir
    lock_fd = _acquire_tick_lock(run_dir)
    if lock_fd is None:
        print("closing capture: tick lock held, skipping")
        return 0
    try:
        return _main_locked(argv)
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


def _main_locked(argv=None):
    ap = argparse.ArgumentParser(description="Capture closing odds for due fixtures (T-20m window).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--window-min", type=float, default=DEFAULT_WINDOW_MIN)
    ap.add_argument("--now", default=None, help="ISO UTC now (default: real now)")
    ap.add_argument("--extra-verdicts", action="append", default=[],
                    help="additional verdicts file(s) to capture for (repeatable, "
                         "relative to --run-dir unless absolute); the 22:00 early "
                         "pass writes early_verdicts.json, whose 00:00-06:00 "
                         "fixtures the sweep otherwise never sees, so their CLV "
                         "would fall back to the football-data consensus only")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pace-seconds", type=float, default=0.0,
                    help="stagger fetches by this many seconds (E3 client-side "
                         "pacing against the shared SportyBet rate limit; "
                         "0 = unpaced, the old behaviour)")
    args = ap.parse_args(argv)
    # F1: the tick clock starts here; the fetch loop shares one deadline
    # (start + 240s) so a sustained 19411 cannot eat the 300s window.
    tick_start = time.monotonic()

    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    date = os.path.basename(os.path.normpath(args.run_dir))
    if not os.path.exists(verdicts_path):
        # Board not produced yet (normal before ~05:00): keep going on
        # --extra-verdicts alone (the early pass's fixtures). Only when
        # there are no extra verdicts either is there nothing to do.
        print(f"closing capture: no board yet at {verdicts_path}; using extra verdicts only.")
        verdicts = []
    else:
        with open(verdicts_path) as f:
            verdicts = json.load(f)
        if isinstance(verdicts, dict):
            verdicts = verdicts.get("verdicts") or []
    for extra in args.extra_verdicts:
        extra_path = extra if os.path.isabs(extra) else os.path.join(args.run_dir, extra)
        if not os.path.exists(extra_path):
            continue  # an early-pass file that does not exist yet is normal
        with open(extra_path) as f:
            extra_verdicts = json.load(f)
        if isinstance(extra_verdicts, dict):
            extra_verdicts = extra_verdicts.get("verdicts") or []
        verdicts.extend(extra_verdicts)
    # D-14: the due universe is the fixture list. The next day's
    # early files are loaded too -- a 00:00-00:35 kickoff's capture
    # windows fall before midnight, when this tick still reads
    # today's folder.
    nd_fixtures, nd_verdicts = sweep_summary.load_next_day_early(args.run_dir)
    fixtures = _load_json_list(os.path.join(args.run_dir, "events.json"), slim=True)
    fixtures += _load_json_list(os.path.join(args.run_dir, "early_events.json"), slim=True)
    fixtures += nd_fixtures
    verdicts += nd_verdicts
    now = (datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
           else datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    # F1: one deadline for the whole tick (start + 240s); ~60s of the
    # 300s cron window is left for the write + exit.
    deadline = tick_start + TICK_DEADLINE_S
    # C1: one breaker for the whole tick (a new tick starts fresh).
    breaker = RateLimitBreaker()
    out_dir = os.path.join(args.run_dir, "closing_odds")
    out_path = os.path.join(out_dir, f"{date}.jsonl")
    # Full-book capture repeats every outcome every tick: skip a row
    # whose (event, market, specifier, outcome, odds) is already in
    # the file, so an unchanged price is written once, not once per
    # tick. (Caveat, documented in the module docstring: a price that
    # moves away and back to an earlier value writes no new row, so
    # the close reads one tick stale. The T-30 snapshot is exact.)
    # F1: incremental per-event writes. capture_due appends each event's
    # rows as soon as they are captured (the on_event_rows callback), so
    # a kill at the 300s cap leaves the rows captured so far on disk.
    # Each row is one complete jsonl line (append-only, never rewrite
    # the whole file per event). The dedupe set `seen` is seeded from
    # the existing file and prevents re-appending a row captured on an
    # earlier tick.
    #
    # Two ordering rules, both load-bearing:
    #   * _write_row adds the key to `seen` ONLY AFTER the write()
    #     succeeds. A failed open/write must not poison `seen`, or the
    #     safety-net pass below would skip a row that never reached
    #     disk and it would be silently lost.
    #   * _flush_and_fsync() flushes the Python buffer to the OS and
    #     fsyncs it, so the rows survive a host/VM crash, not just a
    #     process kill. A flush failure un-marks the batch (the safety
    #     net retries it); an fsync failure is only a warning, because
    #     the rows are already in the OS buffer.
    # The dedupe scan runs inside the tick window and grows through
    # the day (measured 2.6-2.9s on the 89 MB / 197k-line jsonl, 6 Dec);
    # log its duration so the budget it consumes stays visible.
    scan_start = time.monotonic()
    if os.path.exists(out_path):
        seen = _existing_close_keys(out_path)
        print(f"closing capture: dedupe scan took "
              f"{time.monotonic() - scan_start:.1f}s ({len(seen)} keys)")
    else:
        seen = set()
    written = {}  # dedupe key -> row, in first-write order (display)
    counts = {"callback": 0, "safety_net": 0}  # rows written per path (H4)
    fh = {"f": None}

    def _row_key(r):
        return (r.get("eventId"), str(r.get("market_id") or ""),
                str(r.get("specifier") or ""),
                str(r.get("outcome") or "").strip(),
                r.get("odds_closing"))

    def _write_row(r):
        # Append one row if it is not already in the file (dedupe key
        # = event + market + specifier + outcome + odds). Returns True
        # when the row was actually written.
        key = _row_key(r)
        if key in seen:
            return False
        if fh["f"] is None:
            os.makedirs(out_dir, exist_ok=True)
            fh["f"] = open(out_path, "a")
        fh["f"].write(json.dumps(r) + "\n")
        seen.add(key)
        written[key] = r
        return True

    def _flush_and_fsync():
        # Flush failure propagates (the caller un-marks the batch and
        # the safety net retries it). fsync failure is a warning only.
        if fh["f"] is None:
            return
        fh["f"].flush()
        try:
            os.fsync(fh["f"].fileno())
        except OSError as exc:
            print(f"closing capture: fsync failed ({exc!r}); rows are "
                  f"in the OS buffer", file=sys.stderr)

    def _append_event_rows(event_rows):
        # F1: append each event's rows as they are captured, one flush
        # per event, so the rows reach the OS even if the tick is
        # killed at the 300s timeout. The file is opened lazily on the
        # first real write, so a tick with nothing new creates no
        # file. One complete json.dumps line per row: readers skip an
        # unparseable line, so a torn final line from a kill is
        # tolerated, never fatal.
        batch_keys = []
        for r in event_rows:
            if _write_row(r):
                counts["callback"] += 1
                batch_keys.append(_row_key(r))
        try:
            _flush_and_fsync()
        except OSError:
            # Flush failed: un-mark this batch so the safety net
            # retries it instead of silently losing it.
            for k in batch_keys:
                seen.discard(k)
            raise

    # C3: the tick lock is held by main() for the whole tick (loads,
    # fetch and write), so two ticks never append concurrently and
    # the `seen` snapshot cannot go stale. Released by main()'s
    # finally, so even a kill during capture_due releases it.
    try:
        attempted = []
        deferred_booking = []
        failures = {}
        pace_kw = ({"pace_seconds": args.pace_seconds}
                   if args.pace_seconds else {})
        if args.dry_run:
            rows = capture_due(verdicts, now, window_min=args.window_min,
                               deadline=deadline, breaker=breaker,
                               fixtures=fixtures if fixtures else None,
                               attempted_out=attempted, **pace_kw,
                               booking_check=lambda: booking_active(args.run_dir),
                               deferred_out=deferred_booking,
                               failures_out=failures,
                               captured_ids={k[0] for k in seen})
            display_rows = [r for r in rows if _row_key(r) not in seen]
        else:
            rows = capture_due(verdicts, now, window_min=args.window_min,
                               deadline=deadline, breaker=breaker,
                               fixtures=fixtures if fixtures else None,
                               attempted_out=attempted, **pace_kw,
                               booking_check=lambda: booking_active(args.run_dir),
                               deferred_out=deferred_booking,
                               failures_out=failures,
                               captured_ids={k[0] for k in seen},
                               on_event_rows=_append_event_rows)
            # Safety net: the callback above is what makes the write
            # incremental (kill-safe), but the returned rows are still
            # the source of truth -- if capture_due never invoked the
            # callback (e.g. a mocked/stubbed capture in a test, or a
            # future caller), write any row it missed here. Rows the
            # callback already wrote are in `seen`, so this pass is
            # normally a no-op and never duplicates.
            for r in rows:
                if _write_row(r):
                    counts["safety_net"] += 1
            try:
                _flush_and_fsync()
            except OSError as exc:
                print(f"closing capture: final flush failed ({exc!r})",
                      file=sys.stderr)
            display_rows = list(written.values())
    finally:
        if fh["f"] is not None:
            try:
                fh["f"].close()
            except OSError as exc:
                print(f"closing capture: close failed ({exc!r})",
                      file=sys.stderr)
    summary = (f"closing capture: {len(display_rows)} rows for "
               f"{len({r['eventId'] for r in display_rows})} fixtures "
               f"(window {args.window_min} min, now {now.isoformat()})")
    if breaker.tripped:
        # C1: say the breaker fired and how many events it skipped --
        # a tick that captured 0 rows because of the breaker is a
        # rate-limit story, not a no-due-fixtures story. F5: `tripped`
        # is a latch -- say whether it is still blocking or the
        # cooldown elapsed and fetching resumed.
        state = "blocked" if breaker.is_blocked() else "resumed"
        summary += (f" [breaker tripped, {state}, "
                    f"skipped {breaker.skipped}]")
    if not args.dry_run:
        # H4: say which path wrote what. In production the callback
        # writes everything and the safety net writes 0; a non-zero
        # safety-net count means the incremental path was dead for
        # those rows, which must be loud, not silent.
        summary += (f" [callback {counts['callback']}, "
                    f"safety net {counts['safety_net']}]")
        if counts["safety_net"] > 0:
            print(f"closing capture: WARNING safety net wrote "
                  f"{counts['safety_net']} rows -- the incremental "
                  f"callback did not fire for them", file=sys.stderr)
    print(summary)
    for r in display_rows:
        print(f"  {r['eventId']} {r['market_family']} {r['outcome']} close {r['odds_closing']} "
              f"taken {r['odds_taken']} usable={r['usable']} ({r['usable_why']})")
    if not args.dry_run:
        # D-14: every tick records its coverage, and once the day's
        # kickoffs have all passed the per-run summary is finalized
        # with an explicit missing count (zero is a real number, not
        # an absence of reporting).
        if fixtures:
            due_ids = [fx.get("eventId") for fx, _ko, _mins
                       in due_fixtures(fixtures, now, 0.0, args.window_min)]
        else:
            due_ids = [v.get("eventId") for v, _ko, _mins
                       in due_verdicts(verdicts, now, args.window_min)]
        captured_ids = {r["eventId"] for r in rows}
        missed_ids = sorted(set(due_ids) - captured_ids)
        sweep_summary.append_tick_record(args.run_dir, {
            "driver": "t20",
            "window_min": args.window_min,
            "due_events": len(due_ids),
            "attempted_events": len(attempted),
            "captured_events": len(captured_ids),
            "missed_event_ids": missed_ids,
            "missed_event_reasons": {
                eid: failures.get(eid, "unknown") for eid in missed_ids},
            "breaker_skipped": breaker.skipped,
            "deadline_hit": time.monotonic() >= deadline,
            "deferred_booking_event_ids": sorted(deferred_booking),
        })
        sweep_summary.maybe_finalize(
            args.run_dir, now=now,
            kickoffs=[sweep_summary._kickoff_of(r)
                      for r in verdicts + fixtures
                      if isinstance(r, dict)])
    if args.dry_run or not display_rows:
        return 0
    print(f"-> appended to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
