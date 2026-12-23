#!/usr/bin/env python3
"""Book the early-pass slips for 3 Dec 2026 on Bookie Nigeria via E3.

Usage:
    python3 book_early_slips.py --dry-run   # print categories + binding only
    python3 book_early_slips.py --book      # bind live, create codes
    python3 book_early_slips.py --suite-gate
        # exit 0 only on a fresh green suite record in the run folder
    python3 book_early_slips.py --record-suite-log early_suite.log \
        --suite-exit-code N --suite-dir ~/workspace/goat-engine/files
        # record the suite result, then apply the same gate

Rules (task body, early pass):
- Codes only, no login, no stake. Book at whatever live odds for the
  chosen market (Peter's standing instruction). Skip a leg only if its
  market is no longer offered or its kickoff is inside 10 minutes.
- Transport: Bookie API GET reads use curl with retries (up to 5
  attempts, growing backoff). The E3 share-code POST is NOT idempotent
  (it mints a live code) and is retried ONLY on curl exit 6 (DNS failure)
  / 7 (connect failure), max 3 attempts. A timeout, an unparseable
  response or any other failure is an AMBIGUITY error and is NEVER
  retried — the slip is recorded ambiguous and skipped, never re-booked
  blindly.
- Journal: each slip's code is journaled to early_booking_journal.json
  IMMEDIATELY after its E3 success (atomic write: tmp + os.replace).
  On start, any slip that already has a journaled code is skipped unless
  --force is given. A corrupt booking journal ABORTS the run — it is
  never treated as empty, because it may already hold live codes.
- Suite stop rule (23 Dec 2026): --book refuses, exit 2, before any
  live binding or E3 call, unless the run folder holds a fresh green
  suite_result.json recorded from the repo checkout suite. A red,
  missing, corrupt, stale or stale-live-tree record stops booking;
  --force never overrides it. On 23 Dec the suite ran in the stale
  live tree (27 failures, 73 errors) and only the operator's
  judgement stopped booking, because no code consumed the result.
- Exact bind on bookAs (market name + specifier + outcome desc) against
  the LIVE event inventory, re-read per event at booking time.
Outputs: early_codes.json (slip codes table) and early_booking.json
(per-leg record) in the run folder; journal at early_booking_journal.json.
"""
import argparse
import re
import json
import os
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

def resolve_run_dir(env=None, here=None):
    """Run folder and date without a hand patched copy (23 Dec 2026).

    GOAT_RUN_DIR wins, then a date-named script folder, then the
    legacy default for imports in tests. The stale hardcoded folder
    pointed booking at an old date, so the checklist booking items
    stayed pending and Telegram refused the board as withheld.
    """
    env = os.environ if env is None else env
    here = os.path.dirname(os.path.abspath(__file__)) if here is None else here
    run = env.get("GOAT_RUN_DIR") or here
    base = os.path.basename(os.path.abspath(run))
    if len(base) == 10 and base[4] == "-" and base[7] == "-":
        return run, base
    if env.get("GOAT_RUN_DIR"):
        return run, env.get("GOAT_RUN_DATE") or base
    return "/home/hatch/workspace/daily-runs/2026-12-06", "2026-12-06"


RUN, DATE = resolve_run_dir()
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
E2 = "https://www.sportybet.com/api/ng/factsCenter/event"
E3 = "https://www.sportybet.com/api/ng/orders/share"
KICKOFF_BUFFER_MIN = 10
PACE = 2.0  # F-206 pacing: 0.15s triggered bizCode 19411 after ~6 rapid E2 calls (6 Dec early re-book); 2.0s is the proven acquire pace
JOURNAL = os.path.join(RUN, "early_booking_journal.json")


def ts():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def get_json(url, timeout=25):
    """GET via curl, up to 5 attempts with growing backoff. Idempotent.
    A bizCode 19411 response (Bookie rate limit, F-206) is retried
    with backoff like a transport error — it is transient, not a dead
    market. After 5 attempts the last 19411 response is returned as-is
    so the caller can report fetch_failed:bizCode_19411."""
    last = None
    last_resp = None
    for attempt in range(5):
        try:
            cmd = ["curl", "-s", "-m", str(timeout), "-A", UA, url]
            out = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
            if out.returncode != 0 or not out.stdout:
                raise RuntimeError(f"curl rc={out.returncode}: {out.stderr[:200]!r}")
            resp = json.loads(out.stdout.decode("utf-8"))
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
            continue
        if isinstance(resp, dict) and resp.get("bizCode") == 19411:
            last_resp = resp
            # Back off before retrying a rate-limit (F-206 ladder, shortened
            # for the time-sensitive booker: 10/20/40/80s).
            if attempt < 4:
                time.sleep([10, 20, 40, 80][attempt])
            continue
        return resp
    if last_resp is not None:
        return last_resp
    raise last


def post_share(payload, timeout=60):
    """E3 share-code POST. Retried ONLY on curl exit 6/7, max 3 attempts.

    Returns (code_dict, None) on success, (None, error_string) otherwise.
    A timeout (exit 28), unparseable response or any non-6/7 failure is an
    AMBIGUITY error: the code may or may not have been minted server-side,
    so it is NEVER retried.
    """
    body = json.dumps(payload)
    last_err = None
    for attempt in range(3):
        cmd = ["curl", "-s", "-m", str(timeout), "-X", "POST",
               "-H", "Content-Type: application/json",
               "-H", "Origin: https://www.sportybet.com",
               "-H", "Referer: https://www.sportybet.com/ng/",
               "-H", "User-Agent: " + UA,
               "-d", body, E3]
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
        except subprocess.TimeoutExpired:
            return None, "AMBIGUITY: E3 POST timed out (subprocess) — code may exist server-side; never retried"
        rc = out.returncode
        if rc in (6, 7):
            last_err = f"curl exit {rc} ({out.stderr[:200]!r})"
            time.sleep(2 * (attempt + 1))
            continue
        if rc != 0:
            return None, f"AMBIGUITY: E3 POST curl exit {rc} ({out.stderr[:200]!r}) — never retried"
        if not out.stdout:
            return None, "AMBIGUITY: E3 POST empty response — never retried"
        try:
            resp = json.loads(out.stdout.decode("utf-8"))
        except ValueError:
            return None, "AMBIGUITY: E3 POST unparseable response — never retried"
        if resp.get("bizCode") != 10000 or not (resp.get("data") or {}).get("shareCode"):
            return None, f"E3 business failure: {json.dumps(resp)[:400]}"
        data = resp["data"]
        return {
            "code": data["shareCode"],
            "loadUrl": data.get("shareURL") or f"https://www.sportybet.com/ng/?shareCode={data['shareCode']}",
            "ticket_legs": len((data.get("ticket") or {}).get("selections") or []),
        }, None
    return None, f"E3 POST failed after 3 attempts on curl exit 6/7: {last_err}"


def load_journal():
    if not os.path.exists(JOURNAL):
        return {"date": DATE, "run": "early_pass", "slips": {}}
    try:
        with open(JOURNAL, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("slips"), dict):
            raise ValueError("journal has wrong shape")
        return data
    except (OSError, ValueError) as e:
        print(f"ABORT: booking journal {JOURNAL} is corrupt/unreadable: {e}")
        print("A corrupt journal is never treated as empty — it may hold live codes.")
        sys.exit(2)


def journal_write(data):
    tmp = JOURNAL + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, JOURNAL)



# ---------------------------------------------------------------------------
# Specifier normalisation for the booking bind (NE12, 2 Dec 2026).
# Ported from book_main_slips.py (same rules as the verifier's
# specifier_matches): exact string equality wins first; otherwise both
# sides reduce to (kind, line) and the lines must be EQUAL — a line never
# matches a different line. A line-free bookAs (""/None) matches by
# market+outcome as before; a lined bookAs against an entry whose line
# cannot be parsed fails closed (BOOK_AS_NOT_OFFERED) rather than
# guessing. Needed on the early pass because the live inventory carries
# per-line entries with a null specifier (e.g. Away Team Total Corners
# Over 3.5) while the verdicts record the normalised "total=3.5".
# ---------------------------------------------------------------------------

_BIND_SPEC_KV_RE = re.compile(r"^(total|line|hcp)\s*=\s*(-?\d+(?:\.\d+)?)$")
_BIND_SPEC_HCP_XY_RE = re.compile(r"^hcp\s*=\s*(\d+)\s*:\s*(\d+)$")
_BIND_SPEC_BARE_RE = re.compile(r"^(-?\d+(?:\.\d+)?)$")
_BIND_OVER_UNDER_RE = re.compile(r"^(Over|Under)\s+(-?\d+(?:\.\d+)?)$")
_BIND_HCP_PAREN_RE = re.compile(r"^(Home|Away)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*\)$")
_BIND_HCP_BARE_RE = re.compile(r"^(Home|Away)\s+([+-]\d+(?:\.\d+)?)$")
_BIND_ASIAN_HCP_DESC_RE = re.compile(r"Asian Handicap\s+([+-]?\d+(?:\.\d+)?)")
_BIND_TOTAL_DESC_RE = re.compile(r"(?:Over|Under)\s+(-?\d+(?:\.\d+)?)")


def _bind_parse_specifier_line(specifier):
    if specifier is None:
        return None, None
    text = str(specifier).strip()
    if not text:
        return None, None
    m = _BIND_SPEC_HCP_XY_RE.match(text)
    if m:
        # 3-way dialect hcp=X:Y: home starts X, away Y, so the
        # home-signed line is X-Y (hcp=0:1 == hcp=-1, 15 Dec).
        return "hcp", float(int(m.group(1)) - int(m.group(2)))
    m = _BIND_SPEC_KV_RE.match(text)
    if m:
        return ("total" if m.group(1) in ("total", "line") else "hcp",
                float(m.group(2)))
    m = _BIND_SPEC_BARE_RE.match(text)
    if m:
        return "total", float(m.group(1))
    return None, None


def _bind_entry_line(market, outcome_desc=None):
    market = market or {}
    spec = market.get("specifier")
    if spec is not None and str(spec).strip() != "":
        kind, line = _bind_parse_specifier_line(spec)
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
        m = _BIND_OVER_UNDER_RE.match(text)
        if m:
            return "total", float(m.group(2))
        m = _BIND_HCP_PAREN_RE.match(text)
        if m:
            value = float(m.group(2))
            return "hcp", value if m.group(1) == "Home" else -value
        m = _BIND_HCP_BARE_RE.match(text)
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
        m = _BIND_ASIAN_HCP_DESC_RE.search(str(text))
        if m:
            return "hcp", float(m.group(1))
        m = _BIND_TOTAL_DESC_RE.search(str(text))
        if m:
            return "total", float(m.group(1))
    return None, None


def _bind_specifier_matches(want, market, outcome_desc=None):
    market = market or {}
    entry_spec = market.get("specifier")
    if entry_spec is not None and str(entry_spec).strip() != "":
        if str(entry_spec) == str(want):
            return True
    want_kind, want_line = _bind_parse_specifier_line(want)
    if want_kind is None:
        if want is None or str(want).strip() == "":
            return True
        return False
    entry_kind, entry_line = _bind_entry_line(market, outcome_desc)
    if entry_kind is None:
        return False
    return entry_kind == want_kind and abs(entry_line - want_line) < 1e-9


def bind_live(leg, event_cache):
    """Re-read the live event, bind the leg exactly. Returns (selection, reason)."""
    eid = leg["eventId"]
    if eid not in event_cache:
        url = E2 + "?eventId=" + urllib.parse.quote(eid) + "&productId=3"
        event_cache[eid] = get_json(url)
        time.sleep(PACE)
    d = event_cache[eid]
    if d.get("bizCode") != 10000 or not d.get("data"):
        return None, f"fetch_failed:bizCode_{d.get('bizCode')}"
    data = d["data"]
    est = data.get("estimateStartTime")
    if est:
        ms = est if est > 1e12 else est * 1000
        kickoff = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        now = datetime.now(timezone.utc)
        if (kickoff - now).total_seconds() < KICKOFF_BUFFER_MIN * 60:
            return None, "kickoff_too_close"
    if str(data.get("matchStatus", "")).lower() not in ("not start", "not started", ""):
        if data.get("matchStatus") not in (None, "Not start"):
            return None, f"already_started:{data.get('matchStatus')}"
    want_name = leg["market"]
    want_spec = leg["specifier"]
    want_out = leg["outcome"]
    for m in data.get("markets") or []:
        if str(m.get("name")) != str(want_name):
            continue
        if not _bind_specifier_matches(want_spec, m, want_out):
            continue
        for o in m.get("outcomes") or []:
            if str(o.get("desc")) == str(want_out):
                return {
                    "eventId": eid,
                    "gameId": str(data.get("gameId")),
                    "marketId": str(m.get("id")),
                    "specifier": str(m.get("specifier") or ""),
                    "outcomeId": str(o.get("id")),
                    "odds": float(o.get("odds")),
                    "_match": f"{leg['home']} v {leg['away']}",
                    "_market": str(m.get("name")),
                    "_outcome": str(o.get("desc")),
                    "_analysed_odds": leg["odds"],
                }, None
    return None, "BOOK_AS_NOT_OFFERED"


# ---------------------------------------------------------- suite stop gate
# The regression suite is the booking gate, so its result must be a
# record this booker reads, not a sentence in a cron brief that only
# the operator may or may not act on. Fail closed on every doubt:
# missing, corrupt, red, stale, wrong-date and stale-tree records
# all stop booking. The WITHHELD page still goes out; only minting
# codes (and therefore delivering codes) is stopped.
SUITE_RECORD_NAME = "suite_result.json"
SUITE_LOG_NAME = "early_suite.log"
SUITE_MAX_AGE = timedelta(hours=12)
# The live tree holds synced gate modules beside stale non-manifest
# code and no repo-root files (.qa, docs, app), so a suite run there
# fails on drift, not on the board. The repo checkout is the only
# suite location whose green result may open booking.
STALE_SUITE_MARKER = "goals/daily-oracle-report-pipeline"


def _parse_recorded_at(value):
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _log_result_line(log_path):
    """Last unittest result line in a suite log, or None."""
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f
                     if ln.startswith(("OK", "FAILED"))]
    except OSError:
        return None
    return lines[-1] if lines else None


def evaluate_suite_gate(run_dir, now=None):
    """(allowed, reasons): may booking proceed for this run folder?

    Allowed only on a fresh PASS record (exit 0, recorded within
    twelve hours, for this run date, from the repo checkout) with
    no newer red suite log beside it. Every other state stops.
    """
    now = now or datetime.now(timezone.utc)
    record_path = os.path.join(run_dir, SUITE_RECORD_NAME)
    log_path = os.path.join(run_dir, SUITE_LOG_NAME)
    log_line = _log_result_line(log_path)
    try:
        with open(record_path, encoding="utf-8") as f:
            rec = json.load(f)
    except FileNotFoundError:
        reasons = [f"no suite record at {record_path}: the suite "
                   "result was never recorded, so booking stops "
                   "until the repo suite runs green and is recorded"]
        if log_line and log_line.startswith("FAILED"):
            reasons.append(f"the suite log beside it is red: "
                           f"{log_line}")
        return False, reasons
    except (OSError, ValueError) as e:
        return False, [f"suite record {record_path} is unreadable "
                       f"({e}); booking stops rather than guessing"]
    if not isinstance(rec, dict):
        return False, [f"suite record {record_path} is not a JSON "
                       "object; booking stops"]
    reasons = []
    if rec.get("status") != "PASS" or rec.get("exit_code") != 0:
        reasons.append(
            f"the recorded suite result is {rec.get('status')!r} "
            f"with exit code {rec.get('exit_code')!r} "
            f"({rec.get('result_line') or 'no result line'}); "
            "a red suite stops booking")
    result_line = str(rec.get("result_line") or "")
    if result_line.startswith("FAILED"):
        reasons.append(f"the recorded result line is red: "
                       f"{result_line}")
    suite_dir = str(rec.get("suite_dir") or "")
    if not suite_dir:
        reasons.append(
            "the suite record names no suite_dir, so where the "
            "suite ran cannot be proven; a record copied in from "
            "elsewhere never opens booking")
    elif STALE_SUITE_MARKER in suite_dir.replace(os.sep, "/"):
        reasons.append(
            f"the suite ran in the stale live tree ({suite_dir}), "
            "whose drift failures say nothing about the board; "
            "re-run it in the repo checkout and record that result")
    run_date = os.path.basename(os.path.abspath(run_dir))
    if (len(run_date) == 10 and rec.get("run_date")
            and rec.get("run_date") != run_date):
        reasons.append(
            f"the suite record is for run date "
            f"{rec.get('run_date')}, not {run_date}; a leftover "
            "record from another run never opens booking")
    recorded_at = _parse_recorded_at(rec.get("recorded_at_utc"))
    if recorded_at is None:
        reasons.append("the suite record has no readable "
                       "recorded_at_utc, so its freshness cannot "
                       "be proven; booking stops")
    elif recorded_at > now + timedelta(minutes=5):
        reasons.append(f"the suite record is dated in the future "
                       f"({rec.get('recorded_at_utc')}); booking "
                       "stops until a real green run is recorded")
    elif now - recorded_at > SUITE_MAX_AGE:
        reasons.append(
            f"the suite record is stale: recorded "
            f"{rec.get('recorded_at_utc')}, over twelve hours "
            "ago; re-run the repo suite for this board")
    elif (log_line and log_line.startswith("FAILED")
            and os.path.getmtime(log_path)
            > recorded_at.timestamp() + 5):
        # A red log written after the green record is a later,
        # redder truth (restart, re-run): it wins.
        reasons.append(
            f"a red suite log ({log_line}) was written after the "
            "green record; the later red result stops booking "
            "until a fresh green run replaces both")
    return not reasons, reasons


def record_suite_result(run_dir, log_path, exit_code, suite_dir,
                        now=None):
    """Record a finished suite run in the run folder, atomically.

    PASS needs exit 0 and an OK result line with no FAILED line;
    anything else records FAIL, so a crashed or truncated suite
    can never be recorded green by its exit code alone.
    """
    now = now or datetime.now(timezone.utc)
    ran_line = result_line = None
    try:
        with open(log_path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                ln = ln.strip()
                if ln.startswith("Ran "):
                    ran_line = ln
                elif ln.startswith(("OK", "FAILED")):
                    result_line = ln
    except OSError:
        pass
    status = ("PASS" if exit_code == 0 and result_line
              and result_line.startswith("OK") else "FAIL")
    rec = {"status": status, "exit_code": exit_code,
           "run_date": os.path.basename(os.path.abspath(run_dir)),
           "suite_dir": os.path.abspath(os.path.expanduser(suite_dir)),
           "log": os.path.basename(log_path),
           "ran_line": ran_line, "result_line": result_line,
           "recorded_at_utc": now.isoformat()}
    os.makedirs(run_dir, exist_ok=True)
    path = os.path.join(run_dir, SUITE_RECORD_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
    return rec


def suite_gate_or_stop(run_dir):
    """Print the gate verdict; True only when booking may proceed."""
    allowed, reasons = evaluate_suite_gate(run_dir)
    if allowed:
        print("suite gate: PASS, fresh green suite record; "
              "booking may proceed")
        return True
    for reason in reasons:
        print(f"suite gate: STOP, {reason}")
    print("suite gate: no code will be minted; deliver the "
          "WITHHELD page naming this stop instead")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--book", action="store_true")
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
    args = ap.parse_args()
    if args.record_suite_log:
        if args.suite_exit_code is None or not args.suite_dir:
            ap.error("--record-suite-log needs --suite-exit-code "
                     "and --suite-dir")
        log_path = args.record_suite_log
        if not os.path.isabs(log_path):
            log_path = os.path.join(RUN, log_path)
        rec = record_suite_result(RUN, log_path,
                                  args.suite_exit_code,
                                  args.suite_dir)
        print(f"suite record: {rec['status']} "
              f"({rec.get('result_line') or 'no result line'}) "
              f"in {os.path.join(RUN, SUITE_RECORD_NAME)}")
        return 0 if suite_gate_or_stop(RUN) else 2
    if args.suite_gate:
        return 0 if suite_gate_or_stop(RUN) else 2
    slips_doc = json.load(open(os.path.join(RUN, "early_slips.json")))
    cats = [(s["name"], s) for s in slips_doc["slips"]]
    journal = load_journal()
    print(f"journal: {len(journal['slips'])} slip(s) already recorded")
    for name, _ in cats:
        if name in journal["slips"] and not args.force:
            print(f"  skip (journaled): {name} -> {journal['slips'][name].get('code') or journal['slips'][name].get('status')}")
    if args.dry_run or not args.book:
        for name, s in cats:
            print(f"  {name}: {len(s['legs'])} legs, combined odds {s['combined_odds']}")
        return 0

    # Suite stop rule: refuse before any live binding or E3 call.
    if not suite_gate_or_stop(RUN):
        return 2

    event_cache = {}
    results = {}
    booking = {"date": DATE, "run": "early_pass", "booked_at_utc": ts(), "slips": {}}
    # Bind every unique leg event once.
    all_legs = []
    for name, s in cats:
        for lg in s["legs"]:
            if lg["eventId"] not in {x["eventId"] for x in all_legs}:
                all_legs.append(lg)
    bound = {}
    for lg in all_legs:
        sel, reason = bind_live(lg, event_cache)
        bound[lg["eventId"]] = (sel, reason)
    for eid, (sel, reason) in bound.items():
        if sel is None:
            print(f"  leg skipped: {eid} — {reason}")

    for name, s in cats:
        _journaled = journal["slips"].get(name) or {}
        if name in journal["slips"] and (
                not args.force
                or _journaled.get("status") == "ambiguous"):
            # Slice C item 6: ambiguous is never retried, --force
            # included; retry needs Peter's decision.
            results[name] = {"status": (
                "ambiguous" if _journaled.get("status") == "ambiguous"
                else "skipped_journaled"),
                             "code": journal["slips"][name].get("code"),
                             "note": ("ambiguous journal entry; not retried without Peter's decision"
                                      if _journaled.get("status") == "ambiguous"
                                      else "already journaled; use --force to deliberately re-book")}
            booking["slips"][name] = results[name]
            continue
        sels, dropped = [], []
        for lg in s["legs"]:
            sel, reason = bound[lg["eventId"]]
            if sel is None:
                dropped.append({
                    "eventId": lg["eventId"],
                    "match": f"{lg['home']} v {lg['away']}",
                    "market": lg["market"], "outcome": lg["outcome"],
                    "market_id": lg.get("market_id"),
                    "specifier": lg.get("specifier"),
                    "reason": reason, "stage": "bind",
                    "analysed_kickoff_wat": lg.get("kickoff_wat"),
                    "live_estimate_start_time": None,
                    "live_estimate_start_time_ms": None,
                    # This booker never re-checks not-offered.
                    "not_offered_rechecked": False,
                    "minutes_to_kickoff": None,
                    "kickoff_buffer_min": KICKOFF_BUFFER_MIN,
                    "match_status": None,
                    "not_offered_first_reason": None})
            else:
                sels.append(sel)
        if not sels:
            results[name] = {"status": "not_booked",
                             "reason": (s.get("empty_reason")
                                        if not s["legs"]
                                        else "all legs dropped"),
                             "unmatched": dropped,
                             "requested": len(s["legs"]), "booked": 0}
            booking["slips"][name] = results[name]
            print(f"  {name}: NOT BOOKED — all legs dropped ({dropped})")
            continue
        payload = {"selections": [{k: v for k, v in x.items() if not k.startswith("_")} for x in sels]}
        code_info, err = post_share(payload)
        if err is not None:
            results[name] = {"status": "ambiguous" if err.startswith("AMBIGUITY") else "failed",
                             "error": err, "unmatched": dropped,
                             "requested": len(s["legs"]), "booked": len(sels)}
            # Record the ambiguity in the journal too, so a later run never
            # blindly re-books a slip whose code state is unknown.
            journal["slips"][name] = {"status": results[name]["status"], "error": err,
                                      "booked_at_utc": ts(), "requested_legs": len(s["legs"])}
            journal_write(journal)
            booking["slips"][name] = results[name]
            print(f"  {name}: {results[name]['status'].upper()} — {err}")
            continue
        live_total = round(__import__("math").prod(x["odds"] for x in sels), 2)
        entry = {"status": "booked", "code": code_info["code"], "loadUrl": code_info["loadUrl"],
                 "ticket_legs": code_info["ticket_legs"], "requested": len(s["legs"]),
                 "booked": len(sels),
                 "totalOdds": live_total,
                 "combined_odds_live": live_total,
                 "combined_odds_analysed": s["combined_odds"],
                 "unmatched": dropped, "booked_at_utc": ts(),
                 "booked_legs": [{"eventId": x["eventId"], "match": x["_match"],
                                  "bound_market": x["_market"], "bound_outcome": x["_outcome"],
                                  "bound_odds": x["odds"], "analysed_odds": x["_analysed_odds"],
                                  "bound_market_id": x["marketId"],
                                  "bound_specifier": x["specifier"],
                                  "bound_outcome_id": x["outcomeId"],
                                  "fallback": None} for x in sels]}
        journal["slips"][name] = entry
        journal_write(journal)  # atomic, immediately after E3 success
        results[name] = entry
        booking["slips"][name] = entry
        print(f"  {name}: BOOKED {code_info['code']} ({len(sels)}/{len(s['legs'])} legs, live odds {entry['combined_odds_live']})")

    with open(os.path.join(RUN, "early_codes.json"), "w") as f:
        json.dump({"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                   "slips": [{"category": n, "code": r.get("code"), "status": r.get("status"),
                              "loadUrl": r.get("loadUrl"), "legs": r.get("booked"),
                              "combined_odds": r.get("totalOdds")}
                             for n, r in results.items()]}, f, indent=2)
    with open(os.path.join(RUN, "early_booking.json"), "w") as f:
        json.dump(booking, f, indent=2)
    n_booked = sum(1 for r in results.values() if r.get("status") == "booked")
    print(f"booked {n_booked}/{len(cats)} slips; codes in early_codes.json, record in early_booking.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
