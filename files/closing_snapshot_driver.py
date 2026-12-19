#!/usr/bin/env python3
"""T-30m odds-only re-snapshot driver (E3 completion; E2 follow-up).

Closes the known gap recorded in the goat-closing-sweep cron: the
per-candidate capture (closing_odds.py, 20-min window, every 5 min)
exists, but the odds-only T-30m re-snapshot (closing_odds_snapshot.py)
has no driver, so closing_prices.json -- the artifact scoring.py prefers
-- is never written by anything.

WHAT THIS DOES, once per 5-min tick (same cadence as the sweep):
  - Selects SELECTION verdicts whose kickoff is 25-35 min away
    (the T-25..35 window; ORACLE worker-sweep shape).
  - Fetches each due event once via the Bookie factsCenter/event
    endpoint (curl, retries -- the pipeline transport rule) and resolves
    EVERY outcome of EVERY market on the fetched book with
    closing_odds.closing_quote_for (the audited corroboration: partner
    leg present + positive overround), reusing that path instead of
    inventing a second one. FULL-BOOK capture (fix round 3 slice C,
    5 Dec 2026): the due verdicts decide WHICH EVENTS are due, but
    every outcome gets an entry -- the 4 Dec pick-only capture wrote
    exactly one shape per fixture (0 of 196 events in
    closing_prices.json carries more than one distinct shape), so a
    re-run pick on a different shape had no closing price (5 of 110
    matched) and mean CLV was unmeasurable. The fetch already returns
    the whole payload, so full-book costs no extra API call.
  - Merges the entries into <run-dir>/closing_prices.json, stamped
    with retrieved_at + kickoff_utc. Per (market_id, specifier, outcome)
    the LATEST entry strictly before kickoff wins; an entry at/after
    kickoff is never written (defensive guard -- in-window by
    construction, but the guard is the point), and an undated entry is
    never written either (ORACLE rule: undated snapshots are dropped,
    never assumed pre-kickoff).
  - A fetch failure skips the event (retried next tick while still in
    the window); a missing verdicts file exits 0 quietly (normal before
    the board exists). --dry-run prints and writes nothing.

WHY A SECOND CAPTURE BESIDES THE 20-MIN SWEEP: redundancy. The sweep
misses a fixture when its verdicts are not yet written at T-20, when a
tick's fetch fails, or when the cron itself is down; the T-30 snapshot
is a second, earlier capture in a different window, so a close exists
even then. Either capture is a valid Bookie own close (both strictly
pre-kickoff); scoring.py prefers closing_prices.json, then the jsonl.
A future unification could take the latest pre-kickoff price across
both artifacts -- not needed for correctness of either.

T-10 RETRY QUEUE (gap fix slice 4, 17 Dec 2026): --retry-missed runs
the same driver as one last-chance queue in a 5-15 min window. The
window sits after the T-20 sweep's first-due band (15-20 min), so a
fixture in it has already had a T-20 chance and a miss is known; the
5 min floor leaves fetch plus write margin before kickoff; 10 min
wide at the 5 min cadence gives two ticks per fixture. Only fixtures
with NO close in either artifact (closing_prices.json or the T-20
jsonl, strictly pre-kickoff stamps only) are fetched, so the queue
never burns the shared SportyBet rate budget refetching a captured
close. Shipped selections fetch first, paced, under the same 19411
breaker and tick deadline, and a booking yield defers everything
except a shipped selection inside 6 min (the T-20 urgent rule).
Entries stamp the honest fetch time, not tick start, so a fetch
landing after kickoff writes nothing: a close is never invented or
backdated. Entries carry source bookie:close:t10_retry, snapshot
window T-5..15 and closing_source_tier sportybet -- the same book,
so the same headline tier as the T-30/T-20 captures, with the
provenance recorded per pick so the windows can be split later.
16 Dec coverage was 140/143 (97.9%); this queue exists for the 3.

Early-pass verdicts (00:00-06:00 fixtures) live in early_verdicts.json,
not verdicts.json: pass --extra-verdicts early_verdicts.json (repeatable)
so they are snapshotted too.

H3 (6 Dec 2026): T-30 checkpointing. The merged doc is ~90 MB by
end of day (61 MB mid-day, 90.6 MB / 191,864 entries at 17:00 on
6 Dec -- it grows through the day) and used to be written once at
the end of the tick, so a hard kill during the ~240s fetch window
lost the whole tick (0 entries landed); only the deadline-break path
was safe. run() now checkpoints the merged doc to
closing_prices.json.checkpoint -- same shape
({"date":..., "source":..., "prices":...}), same atomic
tmp+fsync+os.replace write -- after every 10 attempted events
(CHECKPOINT_EVERY_N; a checkpoint costs 6-9s of dump depending on
box load -- measured 5.7-6.7s on a 61.1 MB synthetic doc and 6.2-9.0s
on the live 90.6 MB doc, 6 Dec -- so ~2 checkpoints, ~12-18s, per
typical tick) and on a deadline break when entries were added since
the last checkpoint. The N-boundary checkpoint is skipped when less
than 15s of deadline remains (the deadline-break checkpoint is the
backstop). The next tick absorbs the checkpoint into its base
(merge_closing_prices per event, pre-kickoff guard and latest-wins
enforced); the checkpoint file is NOT deleted at absorb -- it is
superseded by the first new checkpoint write or deleted by main()
after the final write, so a kill in between loses nothing. A tick
that absorbs entries but captures 0 new ones still writes the final
doc (absorbed entries count toward the write decision). A corrupt
checkpoint is warned about and ignored (it is a recovery artifact,
not the primary doc, which keeps its quarantine behaviour). Stale
.tmp-* files from killed atomic writes are removed at tick start.
After the final write main() deletes the checkpoint; on dry-run or
an empty tick with nothing absorbed it stays for the next tick to
absorb.

Usage:
  python3 closing_snapshot_driver.py --run-dir <run folder>
      [--verdicts verdicts.json] [--extra-verdicts early_verdicts.json]
      [--window-min 25] [--window-max 35] [--now 2026-12-02T10:00:00Z]
      [--dry-run] [--out closing_prices.json]
"""

import argparse
import fcntl
import glob
import json
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from functools import partial

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import closing_odds as co_mod
import closing_sweep_summary as sweep_summary
import oracle_clv as oclv

DEFAULT_WINDOW_MIN = 25.0
DEFAULT_WINDOW_MAX = 35.0
DEFAULT_RUN_DIR = "/home/hatch/workspace/daily-runs/2026-12-01"
SNAPSHOT_WINDOW_LABEL = "T-25..35"
# T-10 retry queue window (see module docstring): 5-15 min.
RETRY_WINDOW_MIN = 5.0
RETRY_WINDOW_MAX = 15.0
RETRY_WINDOW_LABEL = "T-5..15"
RETRY_SOURCE = "bookie:close:t10_retry"
# The retry queue is small (missed fixtures only) and shares the
# .t30m.lock with the T-30 driver. Its cron slot starts at
# xx:x3:55 and the next T-30 snapshot starts at xx:x5:10, 75s
# later, so the fetch deadline is 60s: a longer budget would hold
# the shared lock into the T-30 slot and starve that tick (it
# skips when the lock is held), while 60s leaves about 15s for the
# final write (measured 4-9s) and the summary inside the slot.
# Load and dedup time counts against the 60s, since the deadline
# anchors at tick start. A fetch landing after kickoff is dropped
# anyway, and a fixture the deadline cuts is named missed for the
# next tick.
RETRY_TICK_DEADLINE_S = 60.0
# Shared with t30m_snapshot_driver.py: every writer of
# closing_prices.json in a run folder holds this lock for the whole
# read-modify-write tick (M2, security review 2 Dec 2026 — the plain
# open("w") write raced the T-20 sweep and the t30m driver).
LOCKFILE_NAME = ".t30m.lock"
# H3 (6 Dec 2026): checkpoint the merged doc after this many ATTEMPTED
# events, and on deadline break when entries were added since the last
# checkpoint. A checkpoint costs 6-9s of dump depending on box load
# (measured 5.7-6.7s on a 61.1 MB synthetic doc and 6.2-9.0s on the
# live 90.6 MB doc, 6 Dec); with ~20 due events/tick that is
# ~2 checkpoints, ~12-18s -- acceptable inside the 300s cron window
# against the 240s fetch budget (worst case ~240s fetch + checkpoints
# + final write ~= 258-275s typical, up to ~300s on a 59-event tick;
# the N-boundary checkpoint is skipped inside the last 15s of
# deadline so the deadline-break checkpoint + final write are the
# only writes past it).
CHECKPOINT_EVERY_N = 10


def due_picks(verdicts, now, window_min=DEFAULT_WINDOW_MIN,
              window_max=DEFAULT_WINDOW_MAX):
    """SELECTION verdicts whose kickoff is in (now+min, now+max]."""
    due = []
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            continue
        if not v.get("eventId"):
            # A malformed verdict with no eventId would burn the full
            # retry ladder on a URL that can never succeed: skip it.
            print(f"due_picks: skipping verdict with no eventId: "
                  f"{str(v)[:120]!r}", file=sys.stderr)
            continue
        ko = oclv.parse_utc(v.get("kickoff_wat") or v.get("kickoff_utc"))
        if ko is None:
            continue
        mins = (ko - now).total_seconds() / 60.0
        if window_min < mins <= window_max:
            due.append((v, ko, mins))
    return due


def snapshot_event(event_id, picks, now, fetch=None, ko=None,
                   window_label=SNAPSHOT_WINDOW_LABEL,
                   source="bookie:close", failures_out=None):
    """Closing entries for one due event. Returns list of entry dicts.

    ko (D-14): the fixture's kickoff. When given it stamps the
    entries, so an event with no due pick still gets a close; when
    absent it falls back to the first due pick's kickoff, and with
    neither there is nothing to stamp the entries with.

    FULL-BOOK capture (fix round 3 slice C): every active outcome of
    every market on the fetched book gets an entry, not just the due
    picks -- the due picks only decide that the event is due and stamp
    the kickoff (all picks for one event share it). Entries carry the
    market name alongside market_id so a later match can tell markets
    apart (the old pick-only entries carried no market name).

    now may be a callable, resolved AFTER the fetch: the T-10 retry
    stamps the honest fetch-completion time, so a fetch landing after
    kickoff produces no entry instead of a backdated close.
    fetch: injectable event fetcher (default closing_odds.fetch_event).
    An entry is written only with a retrieved_at strictly before the
    pick's kickoff; picks whose outcome is off the book get no entry
    (missing is not zero).
    """
    fetch = fetch or co_mod.fetch_event
    if ko is None:
        if not picks:
            return []  # no due pick and no fixture kickoff: nothing to stamp with
        ko = picks[0][1]
    payload = fetch(event_id)
    if payload is None:
        if failures_out is not None:
            failures_out.setdefault(event_id, "fetch_failed")
        return []  # retried next tick while still in the window
    if callable(now):
        now = now()
    prices = co_mod.book_prices(payload)
    seen_at = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    entries = []
    n_outcomes = 0
    for market_id, market_name, spec, outcome, _book_odds in co_mod.iter_book_outcomes(payload):
        n_outcomes += 1
        pick = {"market": market_name, "market_id": market_id,
                "market_family": co_mod.family_for_market(market_name, market_id),
                "specifier": spec, "outcome": outcome}
        odds, usable, why = co_mod.closing_quote_for(pick, prices)
        if odds is None:
            continue
        if now >= ko:
            continue  # defensive: never stamp a post-kickoff close
        entries.append({
            "market": market_name,
            "market_id": co_mod.resolve_market_id(market_id, market_name, spec, picks),
            "specifier": spec or "",
            "outcome": outcome,
            "odds": odds,
            "retrieved_at": seen_at,
            "kickoff_utc": ko.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "source": source,
            "reference": "bookie_close",
            "closing_source_tier": "sportybet",
            "usable": usable,
            "usable_why": why,
            "snapshot_window": window_label,
        })
    if not entries and failures_out is not None:
        if not n_outcomes:
            failures_out[event_id] = "empty_book"
        elif now >= ko:
            failures_out[event_id] = "kickoff_passed"
        else:
            failures_out[event_id] = "no_usable_quote"
    return entries


def _entry_key(entry):
    return (str(entry.get("market_id") or ""),
            str(entry.get("specifier") or ""),
            str(entry.get("outcome") or "").strip())


def merge_closing_prices(existing, event_id, new_entries):
    """Merge new entries into a closing_prices {"prices": {...}} doc.

    Per key the latest retrieved_at strictly before kickoff wins. An
    existing undated entry is always replaced by a stamped pre-kickoff
    one (the stamped price can be placed on the timeline; the undated
    one cannot). Existing entries are otherwise left untouched.
    Returns the merged prices dict.
    """
    prices = dict(existing or {})
    current = list(prices.get(event_id) or [])
    by_key = {}
    for entry in current:
        by_key.setdefault(_entry_key(entry), []).append(entry)
    for entry in new_entries:
        key = _entry_key(entry)
        seen = oclv.parse_utc(entry.get("retrieved_at") or entry.get("seen_at"))
        ko = oclv.parse_utc(entry.get("kickoff_utc"))
        if seen is None or ko is None or seen >= ko:
            continue  # never merge an undated or post-kickoff entry
        rivals = by_key.get(key, [])
        keep = True
        for rival in list(rivals):
            rival_seen = oclv.parse_utc(rival.get("retrieved_at") or rival.get("seen_at"))
            if rival_seen is None or seen >= rival_seen:
                rivals.remove(rival)  # new entry is later (or rival undated)
            else:
                keep = False  # an existing later pre-kickoff entry wins
        if keep:
            rivals.append(entry)
        by_key[key] = rivals
    merged = []
    for key in sorted(by_key):
        merged.extend(sorted(
            by_key[key],
            key=lambda e: oclv.parse_utc(e.get("retrieved_at") or e.get("seen_at"))
            or datetime.min.replace(tzinfo=timezone.utc)))
    if merged:
        prices[event_id] = merged
    return prices


def _acquire_tick_lock(run_dir):
    """Exclusive non-blocking flock on <run-dir>/.t30m.lock.

    Returns the fd on success, None when another tick holds it (the
    caller exits 0 quietly). Mirrors t30m_snapshot_driver.py: the lock
    is held for the whole tick so two writers can never race the
    closing_prices.json read-modify-write.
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


def _write_prices_doc(out_path, doc):
    """Atomic closing_prices.json write (tmp + fsync + os.replace)."""
    tmp_path = out_path + ".tmp-%d-%s" % (os.getpid(), uuid.uuid4().hex)
    with open(tmp_path, "w") as f:
        json.dump(doc, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, out_path)


def _cleanup_stale_tmps(*base_paths):
    """Delete abandoned .tmp-* files from killed atomic writes.

    H3: only the two patterns belonging to this tick's docs -- the
    final doc and its checkpoint -- are removed, nothing broader.
    A temp file left by a hard kill during _write_prices_doc is dead
    weight; the atomic write never resumes from one.
    """
    for base in base_paths:
        for tmp in glob.glob(base + ".tmp-*"):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _write_checkpoint(checkpoint_path, date, prices):
    """Atomic checkpoint write: same helper and shape as the final doc.

    The checkpoint doc is EXACTLY the final doc's shape
    ({"date":..., "source":..., "prices":...}) -- no format change, no
    extra keys -- so the next tick can absorb it with the same merge.
    Returns the seconds the write took (logged by the caller).
    """
    start = time.monotonic()
    _write_prices_doc(checkpoint_path,
                      {"date": date, "source": "bookie:close",
                       "prices": prices})
    return time.monotonic() - start


def _absorb_checkpoint(checkpoint_path, prices):
    """Merge a checkpoint doc's entries into the base prices dict.

    H3: a checkpoint left by a killed earlier tick holds entries that
    never reached the final doc. Each event's entries merge via
    merge_closing_prices, which enforces the pre-kickoff guard and
    latest-wins. Returns (merged prices, n_absorbed) -- the count of
    checkpoint entries merged, so the caller knows the tick has
    something to persist even when it captures 0 new entries (F1,
    review 6 Dec 2026: a zero-entry tick must not silently discard
    them).

    The checkpoint file is NOT deleted here (F1 fix shape (b)): it is
    superseded by the first new checkpoint write (atomic replace of
    the same path) or deleted by main() after the final write.
    Deleting at absorb would lose the entries if this tick is
    hard-killed before either -- the file is the only copy until
    then. The one exception is a corrupt/unparseable checkpoint: it
    holds no recoverable data, so it is deleted (with a warning)
    instead of warning about it on every tick. A merge failure
    mid-way returns the ORIGINAL prices untouched (merge works on a
    copy) with 0 absorbed, so a half-merged state is never
    returned.
    """
    if not os.path.exists(checkpoint_path):
        return prices, 0
    try:
        with open(checkpoint_path) as f:
            checkpoint = json.load(f)
        if not isinstance(checkpoint, dict):
            raise ValueError("checkpoint doc is not an object")
        checkpoint_prices = checkpoint.get("prices") or {}
        if not isinstance(checkpoint_prices, dict):
            raise ValueError("checkpoint prices is not an object")
        merged = prices
        n_absorbed = 0
        for event_id, entries in checkpoint_prices.items():
            if not isinstance(entries, list):
                raise ValueError("checkpoint entries for %r are not "
                                 "a list" % (event_id,))
            for entry in entries:
                if not isinstance(entry, dict):
                    raise ValueError("checkpoint entry for %r is not "
                                     "an object" % (event_id,))
            merged = merge_closing_prices(merged, event_id, entries)
            n_absorbed += len(entries)
    except (OSError, ValueError, AttributeError, TypeError):
        print("snapshot driver: WARNING checkpoint %s unparseable; "
              "ignoring" % checkpoint_path, file=sys.stderr)
        try:
            os.remove(checkpoint_path)
        except OSError:
            pass
        return prices, 0
    return merged, n_absorbed


def load_verdicts(run_dir, verdicts_path, extra_paths):
    # A missing main board (normal before ~05:00) is not an error: the
    # early pass's --extra-verdicts may still carry due fixtures.
    if not os.path.exists(verdicts_path):
        verdicts = []
    else:
        with open(verdicts_path) as f:
            verdicts = json.load(f)
        if isinstance(verdicts, dict):
            verdicts = verdicts.get("verdicts") or []
    for extra in extra_paths:
        extra_path = extra if os.path.isabs(extra) else os.path.join(run_dir, extra)
        if not os.path.exists(extra_path):
            continue
        with open(extra_path) as f:
            extra_verdicts = json.load(f)
        if isinstance(extra_verdicts, dict):
            extra_verdicts = extra_verdicts.get("verdicts") or []
        verdicts.extend(extra_verdicts)
    return verdicts


def _load_fixtures_file(path):
    """Fixture file (events.json / early_events.json) -> list.

    A missing or corrupt file degrades to [] (a missing fixture list
    is normal before acquisition writes it)."""
    import fixture_stream
    return fixture_stream.load_slim_fixtures(path)


def run(run_dir, verdicts_path, extra_paths, now, window_min, window_max,
        fetch=None, deadline=None, checkpoint_every=CHECKPOINT_EVERY_N,
        breaker=None, out_path=None, fixtures_paths=None, tick_summary=None,
        pace_seconds=0.0, sleep=None, booking_check=None,
        retry_only=False, monotonic=None, tick_start=None):
    """One snapshot tick. Returns (prices_doc, n_events, n_entries,
    n_absorbed).

    n_events is the number of events actually attempted (the fetch
    loop called snapshot_event for them), which may be less than the
    number due when the deadline breaks the loop -- the log line must
    not overstate coverage on a truncated tick. n_absorbed is the
    number of entries absorbed from a previous tick's checkpoint (F1:
    a tick that absorbs entries but captures 0 new ones still has
    something to persist, so main() writes the final doc when
    n_entries + n_absorbed > 0).

    F1 (6 Dec 2026): due events are fetched most-urgent-first
    (minutes-to-kickoff ascending) and the shared tick deadline
    (time.monotonic() timestamp, None = no deadline) is bound into
    the real fetch_event, so a sustained 19411 cannot eat the 300s
    cron window. Injected fakes keep the plain fetch(event_id) call.
    The final doc is still written once at the end of the tick by
    main() (an atomic rewrite per event is unaffordable:
    closing_prices.json is a ~90 MB document by end of day) -- the deadline bounds
    the fetch loop, so the tick completes and the write happens. The
    write itself is outside the deadline budget; its duration is
    logged each tick so the reserve stays evidence-based (measured
    4-9s on 6 Dec, against a 60s reserve).

    fixtures_paths (D-14): fixture files (events.json /
    early_events.json) -- when given, due events come from the
    fixture list, not the verdicts, so every scored candidate gets a
    capture attempt. tick_summary, when given, is filled with the
    tick's coverage (due/attempted/captured/missed/breaker/deadline)
    for the per-run summary.

    H3 (6 Dec 2026): the merged doc is checkpointed to
    <out_path>.checkpoint (same shape, same atomic write) after every
    checkpoint_every ATTEMPTED events and on a deadline break, but
    only when entries were added since the last checkpoint
    (last_checkpoint_n tracks the entry count at the last checkpoint,
    so a tick that captured nothing writes no redundant checkpoint).
    The N-boundary checkpoint is skipped when less than 15s of
    deadline remains (F4: a 6-9s checkpoint write fired at ~239s
    would push the tick past the deadline; the deadline-break
    checkpoint is the backstop). At tick start, stale .tmp-* files
    from killed atomic writes are removed, and a checkpoint left by
    a killed earlier tick is absorbed into the base (its file is NOT
    deleted at absorb -- it is superseded by the first new
    checkpoint or by main()'s final write, so a kill in between
    loses nothing). checkpoint_every <= 0 disables the periodic
    checkpoint (the deadline-break checkpoint still applies).
    retry_only (T-10 queue): fixtures already captured in either
    artifact are skipped before fetching (named in tick_summary as
    skipped_captured_event_ids), entries carry the retry source and
    window label, the stamp is the fetch-completion time, and a
    booking yield defers all but a shipped selection inside
    BOOKING_YIELD_URGENT_MIN of kickoff. monotonic is injectable for
    tests; it only measures elapsed tick time for the retry stamp.
    The elapsed anchor is tick_start when main() passes it (captured
    with now, before the lock), else run() entry: either way it sits
    BEFORE the verdict, fixture and prices load and the dedup scan,
    so load time counts in both the retrieved_at stamp and the
    effective minutes to kickoff. Anchoring after the load (the
    PR #544 review finding) stamped closes earlier than the fetch
    really happened and overstated the minutes left.
    breaker is the shared per-tick C1 RateLimitBreaker; None creates
    a fresh one per run() call. out_path overrides the default
    <run-dir>/closing_prices.json (main() passes its --out so the
    checkpoint sits next to the doc it protects).
    """
    # Anchor first, before any load: see the docstring. now is the
    # wall time at tick_start, so now + (mono() - run_start_mono)
    # is the honest current time whenever it is read.
    mono = monotonic or time.monotonic
    run_start_mono = tick_start if tick_start is not None else mono()
    date = os.path.basename(os.path.normpath(run_dir))
    if out_path is None:
        out_path = os.path.join(run_dir, "closing_prices.json")
    checkpoint_path = out_path + ".checkpoint"
    # H3: a hard kill during an atomic write leaves an abandoned
    # .tmp-* file behind; remove only the two patterns for this
    # tick's docs, nothing broader.
    _cleanup_stale_tmps(out_path, checkpoint_path)
    verdicts = load_verdicts(run_dir, verdicts_path, extra_paths)
    picks_by_event = {}
    for v in verdicts:
        if isinstance(v, dict) and v.get("verdict") == "SELECTION":
            picks_by_event.setdefault(v.get("eventId"), []).append(v)
    # by_event: eventId -> (ko, mins, picks). D-14: when fixture
    # files are given, the due universe is the fixture list -- every
    # scored candidate gets a capture attempt, not only fixtures with
    # a shipped pick; the picks only annotate (resolve_market_id
    # fallback). Without fixtures, the old verdicts-only path applies.
    by_event = {}
    if fixtures_paths:
        fixtures = []
        for fp in fixtures_paths:
            fixtures.extend(_load_fixtures_file(fp))
        for fx, ko, mins in co_mod.due_fixtures(fixtures, now, window_min, window_max):
            eid = fx.get("eventId")
            picks = [(v, ko, mins) for v in picks_by_event.get(eid, [])]
            by_event[eid] = (ko, mins, picks)
    else:
        due = due_picks(verdicts, now, window_min, window_max)
        for v, ko, mins in due:
            eid = v.get("eventId")
            if eid in by_event:
                by_event[eid][2].append((v, ko, mins))
            else:
                by_event[eid] = (ko, mins, [(v, ko, mins)])
    # E3 (11 Dec 2026): fixtures with a shipped SELECTION first
    # (most-urgent first within each group), then the rest -- under
    # rate limiting the closes feeding headline CLV are captured
    # before no-verdict fixtures. pace_seconds staggers fetches.
    ordered = sorted(by_event.items(),
                     key=lambda kv: (0 if kv[1][2] else 1, kv[1][1], kv[0]))
    breaker_passed = breaker is not None
    if breaker is None:
        # C1: per-tick state -- a fresh breaker per run() call, so a
        # new tick starts fresh.
        breaker = co_mod.RateLimitBreaker()
    # Per-event failure reasons for the tick record (18 Dec 2026
    # audit: missed ids alone could not prove why a close was lost).
    failures = {}
    fetch_was_none = fetch is None
    if fetch is None:
        # Bind the deadline AND the breaker into the real fetch.
        fetch = co_mod.bind_reason_out(
            partial(co_mod.fetch_event, deadline=deadline,
                    breaker=breaker), failures)
    elif deadline is not None or breaker_passed:
        # The deadline (and the breaker) are never bound into an
        # explicitly passed fetch: say so loudly instead of letting
        # it pass unnoticed. A fake fetch bypasses the breaker by
        # design -- it never calls fetch_event.
        if deadline is not None:
            print("snapshot driver: deadline set but fetch was passed "
                  "explicitly; the fetch runs unbounded", file=sys.stderr)
        if breaker_passed:
            print("snapshot driver: breaker passed but fetch was "
                  "passed explicitly; the breaker is not consulted",
                  file=sys.stderr)
    prices = {}
    if os.path.exists(out_path):
        try:
            with open(out_path) as f:
                prices = json.load(f).get("prices") or {}
        except (OSError, ValueError):
            # A corrupt/unparseable file is QUARANTINED, never silently
            # reset to {} (M2, security review 2 Dec 2026): the prior
            # closes are unrecoverable from a torn file, but the file
            # itself is preserved for forensics and the tick proceeds.
            quarantine = "%s.corrupt-%d-%s" % (
                out_path, os.getpid(), uuid.uuid4().hex)
            try:
                os.replace(out_path, quarantine)
            except OSError:
                pass
            print("snapshot driver: WARNING existing %s unparseable; "
                  "quarantined to %s" % (out_path, quarantine))
            prices = {}
    # H3: absorb a checkpoint left by a killed earlier tick before
    # fetching anything new. The file is NOT deleted here -- it is
    # superseded by the first new checkpoint write or by main()'s
    # final write (F1 fix shape (b)).
    prices, n_absorbed = _absorb_checkpoint(checkpoint_path, prices)
    skipped_captured = []
    if retry_only:
        # Dedup against BOTH artifacts: a close captured by the T-20
        # jsonl or an earlier T-30/T-10 tick means this fixture is
        # done. Only strictly pre-kickoff stamps count, so an undated
        # or post-kickoff entry never blocks the retry.
        kickoffs = {eid: ko for eid, (ko, _mins, _p) in by_event.items()}
        captured = sweep_summary.captured_close_events(
            run_dir, kickoffs, prices=prices)
        skipped_captured = sorted(set(by_event) & captured)
        ordered = [(eid, v) for eid, v in ordered
                   if eid not in captured]
    n_entries = 0
    n_attempted = 0
    last_checkpoint_n = 0

    def _checkpoint_or_warn(what):
        # F7: the checkpoint is best-effort recovery -- a failing
        # write must not kill the tick. Log it and keep fetching;
        # last_checkpoint_n does NOT advance, so the next boundary
        # retries the write.
        nonlocal last_checkpoint_n
        try:
            took = _write_checkpoint(checkpoint_path, date, prices)
        except OSError as exc:
            print(f"snapshot driver: WARNING checkpoint write failed "
                  f"({exc!r}); continuing", file=sys.stderr)
            return
        last_checkpoint_n = n_entries
        print(f"snapshot driver: checkpoint {what} "
              f"({n_entries} entries, "
              f"write took {took:.1f}s) -> {checkpoint_path}")

    deadline_hit = False
    captured_events = set()
    deferred_booking = []
    if sleep is None:
        sleep = time.sleep
    parallel_done = False
    if (fetch_was_none and pace_seconds and pace_seconds > 0
            and len(ordered) >= co_mod.CAPACITY_PARALLEL_MIN_DUE):
        # Capacity mode (19 Dec 2026): bounded parallel fetches
        # behind one StartGate, the closing_odds rule. Starts stay
        # at the proven interval (retries included); the breaker,
        # deadline and booking yield stop new starts at the gate.
        # snapshot_event and the merge stay identical, and merging
        # plus checkpointing stay on this thread. Small ticks and
        # injected fakes keep the sequential loop below.
        parallel_done = True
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

        gate = co_mod.StartGate(
            pace_seconds=pace_seconds, deadline=deadline,
            breaker=breaker, sleep=sleep, monotonic=mono,
            booking_check=_booking_active)
        eligible = []
        for event_id, (ko, mins, picks) in ordered:
            elapsed = mono() - run_start_mono if retry_only else 0.0
            effective_mins = mins - elapsed / 60.0
            if retry_only and effective_mins <= 0:
                failures[event_id] = "kickoff_passed"
                continue
            urgent_shipped = (retry_only and bool(picks)
                              and effective_mins
                              <= co_mod.BOOKING_YIELD_URGENT_MIN)
            if _booking_active() and not urgent_shipped:
                deferred_booking.append(event_id)
                failures[event_id] = "deferred_booking"
                print(f"snapshot driver {event_id}: deferred, "
                      f"booking active", file=sys.stderr)
                continue
            eligible.append((event_id, ko, mins, picks, urgent_shipped))
        started = set()
        started_lock = threading.Lock()

        def _work(item):
            event_id, ko, _mins, picks, urgent_shipped = item

            def _fetch(eid):
                return co_mod.fetch_event(
                    eid, deadline=deadline, breaker=breaker,
                    reason_out=failures,
                    start_gate=gate.for_event(
                        eid, urgent=urgent_shipped, started=started),
                    rate_limit_hook=gate.note_rate_limited)

            if retry_only:
                entries = snapshot_event(
                    event_id, picks,
                    lambda: now + timedelta(
                        seconds=mono() - run_start_mono),
                    fetch=_fetch, ko=ko, window_label=RETRY_WINDOW_LABEL,
                    source=RETRY_SOURCE, failures_out=failures)
            else:
                entries = snapshot_event(
                    event_id, picks, now, fetch=_fetch, ko=ko,
                    failures_out=failures)
            return event_id, entries

        completed = 0
        with ThreadPoolExecutor(
                max_workers=co_mod.CAPACITY_MAX_WORKERS) as pool:
            futures = [pool.submit(_work, item) for item in eligible]
            for fut in as_completed(futures):
                event_id, entries = fut.result()
                completed += 1
                if failures.get(event_id) == "deferred_booking" \
                        and event_id not in deferred_booking:
                    deferred_booking.append(event_id)
                if entries:
                    captured_events.add(event_id)
                    prices = merge_closing_prices(
                        prices, event_id, entries)
                    n_entries += len(entries)
                if (checkpoint_every and checkpoint_every > 0
                        and completed % checkpoint_every == 0
                        and n_entries > last_checkpoint_n
                        and (deadline is None
                             or mono() < deadline - 15)):
                    _checkpoint_or_warn(
                        "after %d events" % completed)
        with started_lock:
            n_attempted = len(started)
        if any(failures.get(eid) == "deadline_not_attempted"
               for eid, _v in ordered):
            deadline_hit = True
            if n_entries > last_checkpoint_n:
                _checkpoint_or_warn(
                    "on deadline break after %d events" % n_attempted)
    for idx, (event_id, (ko, mins, picks)) in enumerate(
            [] if parallel_done else ordered):
        elapsed = mono() - run_start_mono if retry_only else 0.0
        effective_mins = mins - elapsed / 60.0
        if retry_only and effective_mins <= 0:
            # Kickoff passed while the queue worked: fetching now
            # could only produce an in-play price. Named missed.
            failures[event_id] = "kickoff_passed"
            continue
        if booking_check is not None and booking_check():
            # Yield to the booking run (see closing_odds.booking_active).
            # T-30 window: no urgency override, a later tick or the
            # T-20 sweep still captures the close. T-10 retry: a
            # shipped selection inside the urgent band fetches anyway
            # (the T-20 rule); its close is unrecoverable after
            # kickoff and there may be no later tick.
            urgent_shipped = (retry_only and picks and effective_mins
                              <= co_mod.BOOKING_YIELD_URGENT_MIN)
            if not urgent_shipped:
                deferred_booking.append(event_id)
                failures[event_id] = "deferred_booking"
                print(f"snapshot driver {event_id}: deferred, booking active",
                      file=sys.stderr)
                continue
        if deadline is not None and time.monotonic() >= deadline:
            deadline_hit = True
            for rest_id, _rest in ordered[idx:]:
                failures.setdefault(rest_id, "deadline_not_attempted")
            # H3: deadline break -- checkpoint anything captured since
            # the last checkpoint so the tick is not lost whole.
            if n_entries > last_checkpoint_n:
                _checkpoint_or_warn("on deadline break after %d events"
                                    % n_attempted)
            break
        if idx and pace_seconds and pace_seconds > 0:
            wait = pace_seconds
            if deadline is not None:
                wait = min(wait, max(0.0, deadline - time.monotonic()))
            if wait > 0:
                sleep(wait)
            if deadline is not None and time.monotonic() >= deadline:
                deadline_hit = True
                for rest_id, _rest in ordered[idx:]:
                    failures.setdefault(rest_id,
                                        "deadline_not_attempted")
                if n_entries > last_checkpoint_n:
                    _checkpoint_or_warn("on deadline break after %d events"
                                        % n_attempted)
                break
        n_attempted += 1
        if retry_only:
            entries = snapshot_event(
                event_id, picks,
                lambda: now + timedelta(seconds=mono() - run_start_mono),
                fetch=fetch, ko=ko, window_label=RETRY_WINDOW_LABEL,
                source=RETRY_SOURCE, failures_out=failures)
        else:
            entries = snapshot_event(event_id, picks, now, fetch=fetch,
                                     ko=ko, failures_out=failures)
        if entries:
            captured_events.add(event_id)
            prices = merge_closing_prices(prices, event_id, entries)
            n_entries += len(entries)
        if (checkpoint_every and checkpoint_every > 0
                and n_attempted % checkpoint_every == 0
                and n_entries > last_checkpoint_n
                # F4: skip the N-boundary checkpoint when the deadline
                # is nearly hit -- a 6-9s write here would push the
                # tick past it. The deadline-break checkpoint above
                # is the backstop.
                and (deadline is None
                     or time.monotonic() < deadline - 15)):
            _checkpoint_or_warn("after %d events" % n_attempted)
    doc = {"date": date, "source": "bookie:close", "prices": prices}
    if tick_summary is not None:
        # D-14: the tick's coverage, for the per-run summary. An event
        # due but without entries has no close this tick -- missed,
        # whether the fetch failed, the book carried no usable quote,
        # or the deadline broke the loop.
        tick_summary.update({
            "due_events": len(by_event),
            "queued_events": len(ordered),
            "attempted_events": n_attempted,
            "captured_events": len(captured_events),
            "captured_event_ids": sorted(captured_events),
            "skipped_captured_event_ids": skipped_captured,
            "missed_event_ids": sorted(
                {eid for eid, _v in ordered} - captured_events),
            "missed_event_reasons": {
                eid: failures.get(eid, "unknown")
                for eid in sorted(
                    {eid for eid, _v in ordered} - captured_events)},
            "breaker_skipped": breaker.skipped,
            "deadline_hit": deadline_hit,
            "deferred_booking_event_ids": sorted(deferred_booking),
        })
    return doc, n_attempted, n_entries, n_absorbed


def main(argv=None):
    ap = argparse.ArgumentParser(description="T-30m closing snapshot driver (T-25..35 window).")
    ap.add_argument("--run-dir", default=DEFAULT_RUN_DIR)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--extra-verdicts", action="append", default=[],
                    help="additional verdicts file(s), e.g. early_verdicts.json (repeatable)")
    ap.add_argument("--window-min", type=float, default=None)
    ap.add_argument("--window-max", type=float, default=None)
    ap.add_argument("--retry-missed", action="store_true",
                    help="T-10 retry queue: window 5-15 min, fetch only "
                         "fixtures with no close in either artifact")
    ap.add_argument("--now", default=None, help="ISO UTC now (default: real now)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default=None, help="closing_prices.json path (default <run-dir>/closing_prices.json)")
    ap.add_argument("--pace-seconds", type=float, default=0.0,
                    help="stagger fetches by this many seconds (E3 client-side "
                         "pacing; 0 = unpaced, the old behaviour)")
    args = ap.parse_args(argv)
    if args.window_min is None:
        args.window_min = RETRY_WINDOW_MIN if args.retry_missed else DEFAULT_WINDOW_MIN
    if args.window_max is None:
        args.window_max = RETRY_WINDOW_MAX if args.retry_missed else DEFAULT_WINDOW_MAX
    verdicts_path = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    out_path = args.out or os.path.join(args.run_dir, "closing_prices.json")
    # A missing main board is handled inside load_verdicts (empty list +
    # extras); with no board and no extras there is simply nothing due.
    # F1: the tick clock starts here, captured with now so the pair
    # stays honest: run() reads now + elapsed as the current time,
    # and the fetch loop shares one deadline (start + 240s,
    # closing_odds.TICK_DEADLINE_S; start + 60s for the retry queue)
    # so a sustained 19411 cannot eat the cron window. tick_start is
    # passed into run() so lock, load and dedup time all count.
    tick_start = time.monotonic()
    now = (datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now
           else datetime.now(timezone.utc))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    # Hold the shared tick lock for the whole read-modify-write: run()
    # reads closing_prices.json and main() writes it, and the T-20 sweep
    # and the t30m driver run on the same 5-minute cadence.
    lock_fd = _acquire_tick_lock(args.run_dir)
    if lock_fd is None:
        print("snapshot driver: tick lock held, skipping")
        return 0
    # C1: one breaker for the whole tick (a new tick starts fresh).
    breaker = co_mod.RateLimitBreaker()
    # D-14: the due universe is the fixture list. The next day's
    # early files are included too -- a 00:00-00:35 kickoff's capture
    # windows fall before midnight, when this tick still reads
    # today's folder.
    nd_fx_path, nd_v_path = sweep_summary.next_day_early_paths(args.run_dir)
    fixtures_paths = []
    for name in ("events.json", "early_events.json"):
        p = os.path.join(args.run_dir, name)
        if os.path.exists(p):
            fixtures_paths.append(p)
    if nd_fx_path is not None and os.path.exists(nd_fx_path):
        fixtures_paths.append(nd_fx_path)
    extra_paths = list(args.extra_verdicts)
    if nd_v_path is not None and os.path.exists(nd_v_path):
        extra_paths.append(nd_v_path)
    tick_summary = {}
    try:
        doc, n_events, n_entries, n_absorbed = run(
            args.run_dir, verdicts_path, extra_paths,
            now, args.window_min, args.window_max,
            deadline=tick_start + (RETRY_TICK_DEADLINE_S if args.retry_missed
                                   else co_mod.TICK_DEADLINE_S),
            breaker=breaker, out_path=out_path,
            fixtures_paths=fixtures_paths if fixtures_paths else None,
            tick_summary=tick_summary,
            booking_check=lambda: co_mod.booking_active(args.run_dir),
            retry_only=args.retry_missed, tick_start=tick_start,
            **({"pace_seconds": args.pace_seconds} if args.pace_seconds else {}))
        summary = (f"{'retry driver' if args.retry_missed else 'snapshot driver'}: "
                   f"{n_entries} entries for {n_events} events "
                   f"(window T-{args.window_min:.0f}..{args.window_max:.0f}m, now {now.isoformat()})")
        if n_absorbed:
            # F1: the tick persisted absorbed entries too -- say so,
            # or a 0-entry tick that saved a checkpoint looks empty.
            summary += f" [absorbed {n_absorbed}]"
        if breaker.tripped:
            # F5: `tripped` is a latch -- say whether the breaker is
            # still blocking or the cooldown elapsed and fetching
            # resumed, or a tick that recovered looks storm-hit.
            state = "blocked" if breaker.is_blocked() else "resumed"
            summary += f" [breaker tripped, {state}, skipped {breaker.skipped}]"
        print(summary)
        # 19 Dec 2026: write the prices BEFORE the tick record, so a
        # tick record proves the write landed. The old order recorded
        # the tick first and a kill in the write/finalize tail left
        # a tick claiming captures that were not yet on disk.
        if not args.dry_run and (n_entries or n_absorbed):
            write_start = time.monotonic()
            _write_prices_doc(out_path, doc)
            print(f"snapshot driver: write took "
                  f"{time.monotonic() - write_start:.1f}s "
                  f"(fetch budget was {co_mod.TICK_DEADLINE_S:.0f}s)")
            print(f"-> {out_path}")
            # H3: the final doc now holds everything the checkpoint
            # held; the checkpoint is stale -- delete it.
            checkpoint_path = out_path + ".checkpoint"
            if os.path.exists(checkpoint_path):
                try:
                    os.remove(checkpoint_path)
                except OSError:
                    pass
        if not args.dry_run:
            # D-14: every tick records its coverage -- a tick that
            # captured nothing still records its misses, so a missing
            # close is a counted fact, never a silent absence.
            sweep_summary.append_tick_record(args.run_dir, {
                "driver": "t10" if args.retry_missed else "t30",
                "window_min": args.window_min,
                "window_max": args.window_max,
                **tick_summary,
            })
            # maybe_finalize reloads the fixture lists; skip it when
            # the tick is already old and let the next tick finalize.
            # The summary is end-of-day bookkeeping, never worth
            # pushing a tick into the worker cap.
            if time.monotonic() - tick_start < 210:
                sweep_summary.maybe_finalize(args.run_dir, now=now)
        return 0
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


if __name__ == "__main__":
    sys.exit(main())
