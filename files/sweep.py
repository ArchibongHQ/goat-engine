#!/usr/bin/env python3
"""Main-pass sweep (full day, WAT).
Fresh Bookie Nigeria S2 24h listing (todayGames=false&timeline=24),
paginated to an empty page. Keeps fixtures kicking off on the run
date WAT (previous day 23:00 UTC .. run day 22:59:59 UTC).
Early-window fixtures (00:00-06:00 WAT) are flagged by kickoff time
only (early_pass_window); the separate 22:00 early-pass job owns
them, and this sweep re-adds any early-pass fixture the live
listing missed, from early_events.json (see merge_early_pass).
SRL guard: a fixture is SRL if its league contains "SRL" or either
team name ends in "Srl" -- dropped at the in-scope stage, counted
under dropped["srl_simulated"]; hard-stop if one survives.
Writes fixtures.json + sweep summary into the run log.
Run: python3 sweep.py [--work DIR] [--date YYYY-MM-DD]
The run date defaults to the run folder's basename (the folder is
the date, as in acquire.py); --date / GOAT_RUN_DATE override it.
No calendar date is hardcoded: the windows are derived from the
run date, so a stale date can never silently sweep the wrong day.
"""
import json, os, stat, subprocess, sys, tempfile, time
from datetime import datetime, timezone, timedelta

# The run folder is the date (acquire.py convention): --date /
# GOAT_RUN_DATE override it, otherwise the folder basename is used
# and must be a YYYY-MM-DD date -- a bad date fails loudly here,
# never silently sweeps the wrong day.
_DEFAULT_WORK = "/home/hatch/workspace/daily-runs/2026-12-06"


def _resolve_work_and_date(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Main-pass sweep (full day, WAT)")
    ap.add_argument("--work", default=None,
                    help="run folder (default: GOAT_WORK_DIR or %s)"
                    % _DEFAULT_WORK)
    ap.add_argument("--date", default=None,
                    help="run date YYYY-MM-DD (default: GOAT_RUN_DATE "
                    "or the run folder basename)")
    args = ap.parse_args(argv)
    work = args.work or os.environ.get("GOAT_WORK_DIR") or _DEFAULT_WORK
    date = args.date or os.environ.get("GOAT_RUN_DATE")
    if date is None:
        date = os.path.basename(work.rstrip("/"))
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        ap.error("run date must be YYYY-MM-DD, got %r (pass --date)"
                 % (date,))
    return work, date


WORK, RUN_DATE = _resolve_work_and_date()
RAW = os.path.join(WORK, "raw")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
TS = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
WAT = timezone(timedelta(hours=1))

LOG_LINES = []
def log(msg):
    print(msg, flush=True)
    LOG_LINES.append(f"{TS()} {msg}")

def curl_get(url, out_path, max_attempts=5):
    backoff = 1.0
    for attempt in range(1, max_attempts + 1):
        r = subprocess.run(
            ["curl", "-s", "-m", "30", "-A", UA, "-o", out_path, "-w", "%{http_code}", url],
            capture_output=True, text=True)
        code = (r.stdout or "").strip()
        if r.returncode == 0 and code == "200":
            try:
                with open(out_path, encoding="utf-8") as f:
                    json.load(f)
                return True, code
            except (OSError, ValueError):
                log(f"  curl {url[:100]} attempt {attempt}: HTTP 200 but unparseable JSON")
        else:
            log(f"  curl {url[:100]} attempt {attempt}: exit={r.returncode} http={code or '?'}")
        if attempt < max_attempts:
            time.sleep(backoff)
            backoff *= 2
    return False, code if 'code' in dir() else "?"

BASE = ("https://www.sportybet.com/api/ng/factsCenter/pcUpcomingEvents"
        "?sportId=sr%3Asport%3A1&marketId=1%2C18%2C10%2C29%2C11%2C26%2C36%2C14%2C60100"
        "&pageSize=100&pageNum={N}&todayGames=false&timeline=24")

# F-255 (10 Dec 2026): the listing bizCode guard. A SportyBet listing
# page is a page ONLY when bizCode is 10000. bizCode 19411 is the
# rate limit (~1-2 listing calls per few minutes at 01:00 WAT): it
# is NEVER an empty page, and fixtures.json must never be written
# from a partial / rate-limited read. On 10 Dec the sweep hit 19411
# twice and, with no guard, treated the rate-limit pages as empty —
# attempt 1 wrote an EMPTY fixtures.json (restored from the prep
# backup), attempt 2 stopped early at 81 fixtures. The same 19411
# class already has a retry in the odds path (acquire.py); the
# listing path never got the guard.
SB_BIZCODE_OK = 10000
SB_BIZCODE_RATE_LIMIT = 19411
SWEEP_19411_MAX_RETRIES = int(os.environ.get("SWEEP_19411_MAX_RETRIES", "5"))
SWEEP_19411_BACKOFF_S = float(os.environ.get("SWEEP_19411_BACKOFF_S", "60"))


def fetch_listing_page(n):
    """Fetch listing page n under the bizCode guard. Returns the
    parsed page (bizCode 10000). A 19411 page is retried with a
    growing backoff (base SWEEP_19411_BACKOFF_S seconds, x attempt);
    any other non-10000 bizCode, or a 19411 that persists past
    SWEEP_19411_MAX_RETRIES attempts, aborts the sweep LOUDLY
    (sys.exit(1)) before fixtures.json is written — the run folder
    keeps whatever fixtures.json it already had (e.g. the prep
    backup) instead of gaining a partial one. A page with no
    bizCode key at all is accepted with a warning (unknown shape,
    fail-open on the field's absence, never on its value)."""
    path = os.path.join(RAW, f"sweep_p{n}.json")
    for attempt in range(1, SWEEP_19411_MAX_RETRIES + 1):
        ok, _ = curl_get(BASE.format(N=n), path)
        if not ok:
            log(f"page {n}: FAILED after retries -- aborting sweep")
            sys.exit(1)
        page = json.load(open(path, encoding="utf-8"))
        biz = page.get("bizCode")
        if biz is None:
            log(f"page {n}: WARNING: no bizCode on listing page -- "
                "accepting (unknown shape)")
            return page
        if biz == SB_BIZCODE_OK:
            return page
        if biz == SB_BIZCODE_RATE_LIMIT:
            if attempt >= SWEEP_19411_MAX_RETRIES:
                log(f"page {n}: bizCode 19411 rate limit persists after "
                    f"{attempt} attempts -- aborting sweep WITHOUT "
                    "writing fixtures.json (a 19411 page is never an "
                    "empty page)")
                sys.exit(1)
            wait = SWEEP_19411_BACKOFF_S * attempt
            log(f"page {n}: bizCode 19411 rate limit (attempt "
                f"{attempt}/{SWEEP_19411_MAX_RETRIES}) -- retrying in "
                f"{wait:g}s, never treating as an empty page")
            time.sleep(wait)
            continue
        log(f"page {n}: unexpected bizCode {biz} -- aborting sweep "
            "WITHOUT writing fixtures.json")
        sys.exit(1)


try:
    from book_signals import listing_identity
except ImportError:  # run folder predates book_signals sync
    def listing_identity(tournament, event):
        return {}


total_num = None
pages_fetched = 0
all_events = []
for n in range(1, 13):
    page = fetch_listing_page(n)
    pages_fetched += 1
    data = page.get("data") or {}
    if n == 1:
        total_num = data.get("totalNum")
    tourns = data.get("tournaments") or []
    n_ev = 0
    for t in tourns:
        for ev in t.get("events") or []:
            all_events.append((t, ev))
            n_ev += 1
    log(f"page {n}: {len(tourns)} tournaments, {n_ev} events (totalNum={total_num})")
    if n_ev == 0:
        break

# Early-window flagging is by kickoff time only. A kept fixture
# kicking off 00:00-06:00 WAT is flagged early_pass_window=True and
# early_pass_done=False; the re-add below then restores any
# early-pass fixture the live listing missed. Windows are derived
# from RUN_DATE (merge_early_pass.run_date_windows); the local
# fallback only covers a run folder the merge module was never
# synced into, and is the same rule, not a second one.
try:
    from merge_early_pass import readd_early_fixtures, run_date_windows
    _WINDOWS = run_date_windows(RUN_DATE)
except ImportError:
    readd_early_fixtures = None
    _day = datetime.strptime(RUN_DATE, "%Y-%m-%d").date()
    _prev = _day - timedelta(days=1)
    _to_ms = lambda dt: int(dt.timestamp() * 1000)
    _WINDOWS = {
        "win_start_ms": _to_ms(datetime(
            _prev.year, _prev.month, _prev.day, 23, 0, 0,
            tzinfo=timezone.utc)),
        "win_end_ms": _to_ms(datetime(
            _day.year, _day.month, _day.day, 22, 59, 59,
            tzinfo=timezone.utc)),
        "early_start_ms": _to_ms(datetime(
            _prev.year, _prev.month, _prev.day, 23, 0, 0,
            tzinfo=timezone.utc)),
        "early_end_ms": _to_ms(datetime(
            _day.year, _day.month, _day.day, 5, 0, 0,
            tzinfo=timezone.utc))}
EARLY_WIN_START = _WINDOWS["early_start_ms"]
EARLY_WIN_END = _WINDOWS["early_end_ms"]
WIN_START = _WINDOWS["win_start_ms"]
WIN_END = _WINDOWS["win_end_ms"]
seen = set()
dropped = {"kickoff_outside_window": 0, "missing_identity": 0, "srl_simulated": 0,
           "duplicate_eventId": 0, "bad_event_id": 0}
kept = []
def is_srl(league, home, away):
    return ("srl" in (league or "").lower()
            or (home or "").strip().lower().endswith(" srl")
            or (away or "").strip().lower().endswith(" srl"))
import re
for tourn, ev in all_events:
    league = tourn.get("name", "")
    eid = ev.get("eventId")
    if not eid:
        dropped["missing_identity"] += 1
        continue
    if eid in seen:
        dropped["duplicate_eventId"] += 1
        continue
    seen.add(eid)
    ko_ms = ev.get("estimateStartTime")
    home, away = ev.get("homeTeamName"), ev.get("awayTeamName")
    if not home or not away or not isinstance(ko_ms, int):
        dropped["missing_identity"] += 1
        continue
    if not re.match(r"^sr:match:\d+$", eid):
        dropped["bad_event_id"] += 1
        continue
    if is_srl(league, home, away):
        dropped["srl_simulated"] += 1
        continue
    if not (WIN_START <= ko_ms <= WIN_END):
        dropped["kickoff_outside_window"] += 1
        continue
    ko_wat = datetime.fromtimestamp(ko_ms / 1000, tz=WAT).strftime("%Y-%m-%d %H:%M:%S+01:00")
    early_window = EARLY_WIN_START <= ko_ms <= EARLY_WIN_END
    # Audit fix 4: listing identity fields (ids, venue, bookingStatus,
    # eventSource) so fixtures join on ids, not names alone.
    # Audit fix 7: listing odds snapshot kept for freshness cross-check.
    try:
        from listing_snapshot import flatten_listing_markets
        _listing_markets = flatten_listing_markets(ev)
    except ImportError:
        _listing_markets = []
    kept.append({"ko": ko_wat, "league": league, "home": home, "away": away,
                 "eventId": eid, "markets": ev.get("totalMarketSize"),
                 "listing_markets": _listing_markets,
                 "listing_snapshot_at": TS(),
                 "early_pass_window": early_window, "early_pass_done": False,
                 **listing_identity(tourn, ev)})
log(f"sweep events total: {len(all_events)}; kept {RUN_DATE} WAT: {len(kept)}; dropped: {dropped}")
log(f"early-window fixtures among kept (00:00-06:00 WAT): {sum(1 for k in kept if k['early_pass_window'])}")

# Re-add the early pass: any fixture in early_events.json that the
# live listing missed joins the kept list (7 Dec 2026: 9 of 11 early
# fixtures were missing from fixtures.json and had to be added by
# hand). Already-present fixtures are never duplicated; SRL / bad-id
# / out-of-window early records are dropped, same as the live sweep.
# The SRL hard-stop below runs after this, so it covers re-added
# fixtures too. A missing merge module (run folder never synced)
# degrades to the old behaviour with a loud log line, never a crash.
if readd_early_fixtures is None and os.path.exists(
        os.path.join(WORK, "early_events.json")):
    # Safety fault (17 Dec 2026 class): early fixtures would stay
    # missing or unflagged. Refuse; sync the run folder first.
    log("GUARD FAILURE: early_events.json present but merge_early_pass "
        "not importable -- re-run sync_run_folder.py, then sweep")
    sys.exit(2)
if readd_early_fixtures is None:
    log("WARNING: merge_early_pass not importable -- no early "
        "re-add; fixtures the live listing missed stay missing")
    early_merge = {"early_events_found": False, "n_early_total": 0,
                   "n_early_readded": 0, "n_early_already_present": 0,
                   "n_early_done_true": 0, "n_early_done_false": 0,
                   "dropped": {"kickoff_outside_window": 0,
                               "missing_identity": 0, "srl_simulated": 0,
                               "duplicate_eventId": 0, "bad_event_id": 0},
                   "error": "merge_early_pass not importable"}
else:
    kept, early_merge = readd_early_fixtures(kept, WORK, RUN_DATE)
    if early_merge.get("error"):
        log("WARNING: early re-add skipped: %s" % early_merge["error"])
    else:
        log("early re-add: %d re-added (%d already present, %d with "
            "early odds cache, %d without) from %d early events; "
            "dropped: %s"
            % (early_merge["n_early_readded"],
               early_merge["n_early_already_present"],
               early_merge["n_early_done_true"],
               early_merge["n_early_done_false"],
               early_merge["n_early_total"], early_merge["dropped"]))
n_early_readded = early_merge["n_early_readded"]

surv = [k for k in kept if is_srl(k["league"], k["home"], k["away"])]
if surv:
    log(f"GUARD FAILURE: SRL fixture survived: {surv}")
    sys.exit(2)
log("SRL verification: 0 SRL eventIds in kept fixtures")

def atomic_write(path, data):
    """Write a JSON doc through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written fixtures file
    behind, and a fixed temp name could be planted as a hardlink or
    symlink and written through, so the temp file is created
    exclusively in the target folder, flushed and fsynced, given the
    existing file mode with special bits masked (0o644 for a new file
    or a symlink target), then moved over the target with os.replace.
    The byte format is unchanged. A failure removes only this temp,
    keeps the old target, and re-raises under the existing contract.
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
            dir=folder, prefix=".sweep-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise

atomic_write(os.path.join(WORK, "fixtures.json"), kept)
# D-16: per-run sidecar snapshot of this run's fixture capture
# (gzipped + hash, in <run folder>/sidecar/). Archiving must never
# break the run: failures are logged, not raised.
try:
    from sidecar_archive import archive_sidecar
    _sc = archive_sidecar(os.path.join(WORK, "fixtures.json"), WORK, RUN_DATE)
    log("sidecar: fixtures.json snapshot %s" % (
        _sc["snapshot"] if _sc.get("ok") else "FAILED: %s" % _sc.get("error")))
except Exception as _e:
    log("sidecar: fixtures.json snapshot failed: %s" % _e)
cov = {"date": RUN_DATE, "run": "prep_sweep", "generated_at_utc": TS(),
       "sweep": {"totalNum": total_num, "pages_fetched": pages_fetched,
                 "events_seen": len(all_events)},
       "events_in_window": len(kept),
       "early_pass_window_count": sum(1 for k in kept if k["early_pass_window"]),
       "early_pass_done_count": sum(1 for k in kept if k["early_pass_done"]),
       "early_readded": n_early_readded,
       "early_merge": early_merge,
       "dropped": dropped, "srl_in_fixtures_json": 0}
atomic_write(os.path.join(WORK, "sweep_summary.json"), cov)
with open(os.path.join(WORK, "sweep.log"), "w", encoding="utf-8") as f:
    f.write("\n".join(LOG_LINES) + "\n")
log("DONE")
