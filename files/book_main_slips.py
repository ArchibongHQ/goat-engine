#!/usr/bin/env python3
"""Book the 4 Dec 2026 main-run slips on Bookie Nigeria via E3.

D-77 (10 Dec 2026): this is NOT the pipeline booker — book_slips_api.py
is (pipeline step 8). This file stays only as a gated fallback: --book
refuses unless invoked with an explicit --fallback flag, and the flag's
use is logged. The gate exists because the 9 Dec wrong-program run
used this file as the booker by mistake (it minted the same 8 codes
without bound ids, and its snake_case journal keys defeated the
journal guard). --dry-run is not gated: it mints nothing. F-251
(10 Dec 2026): its entries now record bound ids and journal by
display name, so any run through it still passes book-verify; do not
point the pipeline at it again. It is kept for the booking-driver
tests and because book_feeling_lucky.py imports its bind / journal
helpers. (The regen driver uses book_slips_api.py, not this file.)

NE14 (staged): builds the APPROVED 13-slip structure (slips_config.json
v2.5 next to this script) via the NE14 slip_builder. The booking driver
gains --journal / --out-dir / --regen-time so a regeneration run writes
its OWN journal and outputs under a regen folder, never the morning
run's journal/files; and the never_rebook (Overnight) slip is SKIPPED
when its pool is empty (early fixtures kicked off) instead of aborting
the run — the delivered Overnight code stands.

Usage:
    python3 book_main_slips.py --dry-run   # verify slips.json match + merge plan; writes nothing
    python3 book_main_slips.py --book --fallback  # D-77: --book refuses without --fallback
    python3 book_main_slips.py --run-dir <run folder> --suite-gate
        # exit 0 only on a fresh green suite record in the run folder
    python3 book_main_slips.py --run-dir <run folder> \
        --record-suite-log main_suite.log --suite-exit-code N \
        --suite-dir ~/workspace/goat-engine/files
        # record the suite result, then apply the same gate

Reads slips.json (verified board — membership is authoritative),
verdicts.json (merged board, leg details) + early_codes.json (early
pass already booked). The rebuild via slip_builder is only a
leg-detail resolver: it is forced into slips.json's build context and
must reproduce slips.json leg-for-leg, or the run aborts before any
E3 call (see main()). Slip categories are NOT defined here: they come
from slips_config.json (see slip_builder.py) and are built by
slip_builder. This file owns only binding, E3 booking, journaling and
codes output.
--config selects the slips config (default: slips_config.json next to this
script, else the live-files location). --run-dir selects the run folder.
Rules (approved plan):
- Codes only, no login, no stake.
- Book at whatever live odds for the chosen market (Peter's standing rule).
  Skip a leg only if its market is no longer offered or its kickoff is
  inside 10 minutes.
- Exact bind on bookAs (market name + specifier + outcome desc).
  Specifier matching is normalised (NE12): exact equality wins; a
  "total=3.5" bookAs otherwise matches a per-line entry whose
  specifier is null but whose line is 3.5 (parsed from the outcome
  desc or the entry desc). A line never matches a different line.
  No looser fallback beyond that. Live odds re-read per event (E2,
  curl, cached within the run).
- E3 share-code POST is NOT idempotent: retried ONLY on curl exit 6/7
  (DNS/connect failure), max 3 attempts. A timeout, unparseable response or
  any other failure is an ambiguity error and is NEVER retried.
- Journal: each slip's code is journaled to booking_2026-12-04_journal.json
  IMMEDIATELY after its E3 success (atomic write). On start, any slip that
  already has a journaled code is skipped unless --force. A corrupt booking
  journal ABORTS the run — it is never treated as empty.
- Suite stop rule (23 Dec 2026, same check as the early booker):
  --book refuses, exit 2, before any board work, live binding or E3
  call, unless the run folder holds a fresh green suite_result.json
  recorded from the repo checkout suite. A red, missing, corrupt,
  stale over twelve hours, future-dated, wrong run date,
  stale-live-tree or unprovenanced record stops booking, as does a
  red suite log written after the green record; --force and
  --fallback never override it. --dry-run is not gated, exactly as
  in the early booker, because it mints nothing.
- E2 binds are paced (PACE = 2.0s between event fetches) and 19411-aware:
  a bizCode 19411 body is a rate-limit rejection, not a dead fixture —
  the cached body is evicted and the fetch retried after a 120s
  escalating backoff, max 5 retries (F-198, 4 Dec 2026). Retrying a BIND
  is safe (no code was minted). The E3 retry rule (curl 6/7 only) is
  unchanged. F-206 (6 Dec 2026): get_json itself retries a 19411 body
  (10/20/40/80s ladder, max 5 attempts) before returning it, so a
  transient rate-limit is absorbed at the transport layer and only a
  sustained one reaches bind_live's 120s loop.
 - The early-pass slip is already booked at 22:00 — never re-booked.
Outputs: booking_2026-12-04.json (per-leg record, MERGED with the
existing early-pass Overnight entry) and codes.json (booked display-name
-> code map for the report + delivery — D-21: the key is the ACHIEVED
name when an odds-target slip fell short, not the target name; the
"slips" array carries "category" = internal name plus
"display_name", existing Overnight entry preserved) in the run folder.
"""
# LEGACY FALLBACK (D-77, 10 Dec 2026): this is NOT the pipeline booker —
# book_slips_api.py is. It stays only as a gated fallback (--book refuses
# without an explicit --fallback flag). Rescued 4 Dec 2026, F-198: the
# operative copy lived only in the run folders (GitHub migration §3
# rescue gap). Source: ~/workspace/daily-runs/2026-12-04/book_main_slips.py
# (md5 eb2680736944cb2d9f8ebdbbbd5aa714) + the F-198 pacing fix below.
# STAGING RULE: the run agent copies this file into the day's run folder
# and re-pins RUN / JOURNAL / SLIPS_JSON_MD5 for that day (the pin is
# fail-safe: a stale md5 refuses to book rather than booking the wrong
# board). Never copy the booker forward from a run folder — sync from here.
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

# INTEGRATION (sys.path poisoning fix): the pipeline files dir in the
# integrated tree is the PARENT of run-folder/, not the live dir. The
# live-dir insert used to come first, so any later `import
# story_selector` resolved to the LIVE (shadow-mode) module instead of
# the integrated one. Tree root first; the live dir stays as a
# fallback for modules not yet in the tree. LANDING NOTE: when this
# script lands in the run folder its parent dir holds no pipeline
# modules, so the fallback live-dir line is what finds slip_builder
# there -- keep both lines at landing.
sys.path.insert(0, os.path.expanduser("~/workspace/goals/daily-oracle-report-pipeline/files"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import booking_journal  # journal schema, leg hashes, atomic writes
import booking_links  # validated share code and load URL
import slip_builder
import board_generation
import empty_majority_gate as _empty_gate
import run_date as _run_date  # one calendar date from any run label
import safety_gates  # authoritative withheld event and hard blockers
# Suite stop gate (23 Dec 2026), shared with the early booker: the
# same suite_gate.py check, so the main pass cannot book on a red,
# missing, corrupt, stale, future-dated, wrong-date, stale-tree or
# unprovenanced suite record, or beside a newer red suite log.
# suite_gate.py is in gate_modules_manifest.json and syncs into
# every run folder beside this booker; if it is absent the import
# fails and nothing books, which is the safe direction.
from suite_gate import (  # noqa: E402,F401
    SUITE_RECORD_NAME,
    SuiteRecordRefused,
    evaluate_suite_gate,
    executing_head,
    record_suite_result,
    suite_gate_or_stop,
)
# Release gate composition (25 Dec 2026): the fallback booker
# applies the same one authoritative decision as the pipeline
# booker, so --fallback can never mint on a release pass alone
# while validator, Arbiter, checklist or suite records fail.
from release_gate_composition import (  # noqa: E402
    assess_release_composition,
)
try:
    import leg_parity as _parity_mod
    import slip_contract as _contract_mod
except Exception:  # noqa: BLE001 - fence fails closed below
    _parity_mod = None
    _contract_mod = None

RUN = "/home/hatch/workspace/daily-runs/2026-12-04"  # default; see --run-dir
UA_STR = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0"
E2 = "https://www.sportybet.com/api/ng/factsCenter/event"
E3 = "https://www.sportybet.com/api/ng/orders/share"
KICKOFF_BUFFER_MIN = 30  # F-324
# F-198 (4 Dec 2026): Bookie rate-limits the E2 event endpoint with
# bizCode 19411 after ~30-40 rapid requests. The 4 Dec morning run paced
# binds at 0.15s and dropped 116 legs on it (morning board booked 45 of
# 163 intended; all 116 unmatched legs failed at BIND with
# fetch_failed:bizCode_19411 — see evidence_book_main_slips_pacing_
# 2026-12-04.md; 118 not booked at delivery = 116 dropped + 2 Overnight
# legs never attempted, correctly excluded). The paced re-book (2s +
# 120s escalating backoff, max 5 retries) recovered every flare (16/16)
# and lost 0 legs to 19411; final tally 147 of 163 booked (11 lost to
# kickoff, 3 to a dead market, 2 Overnight excluded). PACE and the bind
# retry in bind_live are the fix; the E3 retry rule (curl 6/7 only) is
# unchanged.
PACE = 2.0
BIND_19411_MAX_RETRIES = 5
BIND_19411_BASE_BACKOFF_S = 120
JOURNAL = os.path.join(RUN, "booking_2026-12-04_journal.json")
MAX_LEGS_PER_SLIP = 50  # default; replaced from the slips config at runtime

# 4 Dec 2026: the slip SOURCE is the verified slips.json — membership is
# authoritative. Its md5 is pinned; booking from any other slips file is
# refused outright.
# F7 re-pin (9 Dec 2026): the 2 Dec regen board's report rebuild now
# yields 9 slips ('3 odds' at 5 legs, thousand_odds 23) with the
# fitted map live AND Tier 1 available in the staged layout.
# CORRECTION (F-269): the earlier e5bed4e7 pin (8 slips, no '3 odds')
# was measured with Tier 1 silently unavailable in the staged layout
# — tier1_ratings could not import goat_scoring, so the report
# rebuild built three_odds empty while the booker rebuilt it with
# 5 legs and refused the mismatch. Do not re-pin to e5bed4e7.
# F6 re-pin (9 Dec 2026): the fitted pooled RHO -0.042 (was hand-set
# -0.1) changes the Tier 1 ratings (league-mean p_model 74.5 -> 73.8),
# so the rebuilt slips.json differs. Measured fresh on the F6 branch
# via the regen e2e probe (slips rebuilt + verify promoted, hashed at
# the book step): 19,443 bytes. Do not re-pin to 3e851fd9 — that pin
# is main's value without the F6 change.
# Re-pin (10 Dec 2026, WITHHELD-fix branch): the D-26 staging fix in
# tests/test_regen_e2e.py (stage xg_provenance.py — model_core imports
# it since D-26, so the staged Tier-1 chain died on ModuleNotFoundError
# and the report rebuild built three_odds empty) restores the 5-slip
# rebuild. The new slips.json (18,371 bytes, md5 6798d11d) is the 9 Dec
# output minus the approved main changes since: D-17 moves the 2
# non-senior SWAP legs (sr:match:73842754, sr:match:76512772) from
# '100 odds'/'1000 odds'/'Match result 10' into the new NONSENIOR
# slip; D-21 renames the shortfalls to their achieved odds ('100 odds'
# -> '1.95 odds', '1000 odds' -> '5.03 odds'); D-23 reorders by story
# conviction. Verified leg-for-leg against the 9 Dec pin (live run
# ne15-e2e-ecp4u21w): '3 odds' identical 5 legs, 'Halves 10' identical
# 1 leg, the other 7 legs identical sets. Do not re-pin to 5b188626 —
# that pin is the pre-D-17/pre-D-21/pre-D-23 output.
# Re-pin (10 Dec 2026, rebase onto main 727d15d — Phase 4): md5
# 6798d11d -> a62cfdd3, same 5 slips, same legs byte-for-byte
# (verified against live run ne15-e2e-ecp4u21w; two runs agree on
# a62cfdd3). Only the per-slip note text changed: Phase 4's v2.5
# config notes name the calibrated-edge rank key ("ranked by
# calibrated edge (Phase 4; combined score while the Phase 4 flag is
# OFF)") on '3 odds', 'Halves 10' and 'NONSENIOR'. The envelope
# (date, generated_at, note) is unchanged. The flag is OFF here, so
# the builder still ranks by combined score — the legs did not move.
SLIPS_JSON_MD5 = "a62cfdd3655f07fd761569d894a5c951"

# Display names come from the slips config (slip_builder.display_map);
# no category names are hardcoded in this file.
def codes_leg_count(entry):
    """Booked leg count from a codes entry in either shape.

    New entries carry leg detail in legs and leg_detail, with the
    count in leg_count and booked_legs. Legacy entries carry the
    count in legs and may have no count fields. Order: leg_count
    int, booked_legs int, legs int, then the length of leg_detail
    or legs when either is an array. Booleans are not ints. The
    detail itself is never returned, so it cannot leak into a
    message, a scorecard cell or a log line. Local copy in each
    script: these files also run copied into a run folder, where
    a new shared import could be missing.
    """
    if not isinstance(entry, dict):
        return None
    for key in ("leg_count", "booked_legs", "legs"):
        value = entry.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    for key in ("leg_detail", "legs"):
        value = entry.get(key)
        if isinstance(value, list) and value:
            return len(value)
    if isinstance(entry.get("leg_detail"), list) \
            or isinstance(entry.get("legs"), list):
        return 0
    return None


def _valid_booked_at_utc(value):
    """Strict mint stamp with an explicit zone, or None. Local
    copy: this script also runs copied into a run folder."""
    if not isinstance(value, str) or len(value) > 64:
        return None
    if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}"
            r"(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:[0-5]\d)",
            value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    offset = parsed.utcoffset()
    if offset is None or not timedelta(hours=-12) <= offset <= timedelta(hours=14):
        return None
    return value


def stamp_for_code(source, code):
    """Mint stamp only from a record carrying this exact code."""
    if not code or not isinstance(source, dict):
        return None
    if source.get("code") != code:
        return None
    return _valid_booked_at_utc(source.get("booked_at_utc"))


def codes_leg_detail(booked_legs):
    """Bound booked leg detail, same shape as the API booker.
    Local copy for the copied-script surface. Bound identity
    only, percent-scale confidence only, at most 50 legs."""
    def text(value, limit=200):
        return value[:limit] if isinstance(value, str) and value else None
    detail = []
    for leg in (booked_legs or [])[:50]:
        if not isinstance(leg, dict):
            continue
        confidence_pct = None
        for key in ("c_hat", "confidence", "confidencePct"):
            value = leg.get(key)
            if isinstance(value, (int, float)) \
                    and not isinstance(value, bool) and 1 < value <= 100:
                confidence_pct = float(value)
                break
        outcome = text(leg.get("bound_outcome"))
        bound_odds = leg.get("bound_odds")
        analysed_odds = leg.get("analysed_odds")
        detail.append({
            "eventId": text(leg.get("eventId"), 128),
            "game": text(leg.get("match") or leg.get("game")),
            "home": text(leg.get("home")), "away": text(leg.get("away")),
            "market": text(leg.get("bound_market")),
            "specifier": text(leg.get("bound_specifier"), 60)
                if isinstance(leg.get("bound_specifier"), str)
                else leg.get("bound_specifier")
                if isinstance(leg.get("bound_specifier"), (int, float))
                and not isinstance(leg.get("bound_specifier"), bool)
                else None,
            "outcome": outcome, "selection": outcome,
            "odds": float(bound_odds)
                if isinstance(bound_odds, (int, float))
                and not isinstance(bound_odds, bool)
                and 1 < bound_odds <= 1000000 else None,
            "analysed_odds": float(analysed_odds)
                if isinstance(analysed_odds, (int, float))
                and not isinstance(analysed_odds, bool)
                and 1 < analysed_odds <= 1000000 else None,
            "bound_market_id": text(
                str(leg["bound_market_id"])
                if leg.get("bound_market_id") is not None else None, 64),
            "bound_outcome_id": text(
                str(leg["bound_outcome_id"])
                if leg.get("bound_outcome_id") is not None else None, 64),
            "c_hat": confidence_pct, "confidence": confidence_pct,
            "confidencePct": confidence_pct})
    return detail


def atomic_write_json(path, obj):
    """Shared durable writer: unique staging, owner-only
    permissions, file and folder sync (booking_journal)."""
    return booking_journal.atomic_write_json(path, obj)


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
            out = subprocess.run(["curl", "-s", "-m", str(timeout), "-A", UA_STR, url],
                                 capture_output=True, timeout=timeout + 10)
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


def post_json(url, payload, timeout=60):
    """E3 POST. Retried ONLY on curl exit 6/7 (never reached the server),
    max 3 attempts. Any other failure raises an ambiguity error WITHOUT
    retrying: a failed slip can be re-run, a duplicate live code cannot be
    un-booked."""
    body = json.dumps(payload)
    last = None
    for attempt in range(3):
        try:
            out = subprocess.run(["curl", "-s", "-m", str(timeout), "-X", "POST",
                                  "-H", "Content-Type: application/json",
                                  "-H", "Origin: https://www.sportybet.com",
                                  "-H", "Referer: https://www.sportybet.com/ng/",
                                  "-H", "User-Agent: " + UA_STR,
                                  "-d", body, url],
                                 capture_output=True, timeout=timeout + 10)
        except subprocess.TimeoutExpired:
            raise RuntimeError("E3 POST ambiguous: timed out — the share-code "
                               "request may have reached the server; NOT retried")
        if out.returncode in (6, 7):
            last = RuntimeError(f"E3 POST never reached the server "
                                f"(curl rc={out.returncode}); retrying")
            time.sleep(3 * (attempt + 1))
            continue
        if out.returncode != 0 or not out.stdout:
            raise RuntimeError(f"E3 POST ambiguous: curl rc={out.returncode} — the "
                               "share-code request may have reached the server; NOT retried")
        try:
            return 200, json.loads(out.stdout.decode("utf-8"))
        except Exception:
            raise RuntimeError("E3 POST ambiguous: unparseable response — the "
                               "share-code request may have reached the server; NOT retried")
    raise last


def load_verdicts():
    v = json.load(open(f"{RUN}/verdicts.json"))
    return v["verdicts"], v


def load_slips():
    """The VERIFIED slips.json: membership is authoritative.

    Morning legs are bare eventIds; the builder resolves the leg dicts
    (see main(): the rebuild is forced into slips.json's build context
    and must reproduce it leg-for-leg). The file's md5 is pinned:
    booking from any other slips file is refused.
    """
    path = f"{RUN}/slips.json"
    with open(path, "rb") as f:
        raw = f.read()
    if hashlib.md5(raw).hexdigest() != SLIPS_JSON_MD5:
        raise SystemExit(
            f"FATAL: slips.json md5 mismatch — refusing to book from an "
            f"unverified slips file (expected {SLIPS_JSON_MD5})")
    return json.loads(raw.decode("utf-8"))


def verify_against_slips(cats, slips_doc, display, never_rebook,
                         singles_name=None, singles_legs=None):
    """Assert the rebuilt morning slips reproduce slips.json leg-for-leg.

    slips.json is the verified board; the rebuild is only a leg-detail
    resolver. Any mismatch aborts the run before any E3 call (the
    caller exits 1 on ok=False). Overnight is excluded: slips.json
    preserves the 6-leg early-pass entry while the rebuild's pool is
    the 4 booked legs — the 2 unbooked legs are never re-booked and the
    standing code comes from early_codes.json, not from the rebuild.
    D-21 (10 Dec 2026): the match is by slips.json "category" (the
    internal name) and the display name is read off the slips.json
    entry — never re-derived from the config display map, because an
    odds-target slip that fell short is renamed to its achieved odds
    ("99.59 odds", not "100 odds"). Legacy slips.json files without
    "category" still resolve by display name. Returns (ok, report_lines).
    """
    lines, ok = [], True
    slips = slips_doc.get("slips") or []
    by_cat = {}
    by_name = {}
    for s in slips:
        if not isinstance(s, dict):
            continue
        if s.get("category"):
            by_cat.setdefault(s["category"], s)
        if s.get("name"):
            by_name.setdefault(s["name"], s)
    seen_display = set()
    # The Singles Basket is popped out of cats and booked as
    # separate 1-leg codes, but slips.json carries it as one
    # combined entry. Verify that entry leg-for-leg against the
    # singles legs, or the basket reads as having no rebuilt
    # counterpart and this booker refuses the whole board.
    check_cats = dict(cats)
    if singles_name:
        check_cats[singles_name] = list(singles_legs or [])
    for internal, legs in check_cats.items():
        if internal in never_rebook:
            continue
        disp = display.get(internal, internal)
        want = by_cat.get(internal) or by_name.get(disp)
        if want is not None:
            seen_display.add(want.get("name") or disp)
        if want is None:
            if not legs:
                # Empty category: the rebuild agrees there is no slip
                # (build_report drops empty categories from slips.json).
                lines.append(f"  {internal} ({disp}): MATCH 0 legs (no slip)")
                continue
            lines.append(f"  {internal} ({disp}): NO entry in slips.json")
            ok = False
            continue
        want_legs = want["legs"] or []
        want_ids = (want_legs if isinstance(want_legs[0], str)
                    else [l["eventId"] for l in want_legs]) if want_legs else []
        got_ids = [x["eventId"] for x in legs]
        if got_ids == want_ids:
            lines.append(f"  {internal} ({disp}): MATCH {len(got_ids)} legs")
        else:
            ok = False
            lines.append(f"  {internal} ({disp}): MISMATCH "
                         f"rebuilt={len(got_ids)} slips.json={len(want_ids)}")
            lines.append(f"    only in rebuild: "
                         f"{[e for e in got_ids if e not in want_ids]}")
            lines.append(f"    only in slips.json: "
                         f"{[e for e in want_ids if e not in got_ids]}")
    for s in slips:
        if not isinstance(s, dict):
            continue
        disp = s.get("name")
        if disp not in seen_display and disp not in (
                display.get(n, n) for n in never_rebook):
            lines.append(f"  slips.json slip {disp!r} has no rebuilt "
                         f"counterpart")
            ok = False
    return ok, lines


def _load_existing_json(primary_path, fallback_path=None):
    """Load an existing JSON file for merging, or None if absent.

    A corrupt existing file aborts the run (exit 2): overwriting it
    would destroy already-booked codes.
    """
    path = primary_path
    if (not os.path.exists(path) and fallback_path
            and fallback_path != primary_path
            and os.path.exists(fallback_path)):
        path = fallback_path
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return booking_journal.strict_json_load(f)
    except Exception as e:
        print(f"FATAL: existing file corrupt ({path}): {e} — refusing "
              f"to overwrite it")
        raise SystemExit(2)


def _canonical_slip_key(key, internal_by_name):
    """One identity for a slip across its two name forms (D-77, F-251).

    Port of book_slips_api.py's helper: the display name ("3 odds")
    resolves through internal_by_name (display -> internal), an
    internal snake_case name ("three_odds") stands as-is. Split parts
    ("<base>_partN") keep their suffix. The 9 Dec wrong-program run
    proved an exact-key lookup misses across the forms.
    """
    base, _, part = str(key or "").partition("_part")
    # Historical display fallback, twin of book_slips_api.py:
    # Corners 10 renamed to Corners Rush 10 on 23 Dec 2026 must
    # still resolve to corners_10 in old journals.
    canon = ((internal_by_name or {}).get(base)
             or _FALLBACK_DISPLAY_TO_INTERNAL.get(base, base))
    return f"{canon}_part{part}" if part else canon


def _lookup_by_canonical(entries, name, internal_by_name):
    """(key, entry) for one slip, matching either name form.

    Exact key first; otherwise the entry whose canonical key matches
    the wanted name's canonical key. (None, None) when no form
    matches.
    """
    if name in entries:
        return name, entries[name]
    want = _canonical_slip_key(name, internal_by_name)
    for key, entry in entries.items():
        if _canonical_slip_key(key, internal_by_name) == want:
            return key, entry
    return None, None


def _drop_superseded_aliases(existing, new_names, internal_by_name,
                             protected_canons=()):
    """Drop stale alias entries for slips a re-book covers (D-77, F-252).

    Port of book_slips_api.py's helper: an existing entry whose
    canonical key matches a new entry's canonical key but whose key
    DIFFERS from the new entry's key is a superseded alias (on 9 Dec:
    "three_odds" beside the re-booked "3 odds") and is dropped, so the
    merged file holds exactly one entry per slip. Entries whose canon
    is in protected_canons are never dropped (the caller passes its
    never_rebook canons: this booker's Overnight log entry can be the
    thin pool-empty entry and must never displace the good early-pass
    record). Returns a new dict.
    """
    def _canon(key, entry):
        # Category is the identity when stamped: an achieved-odds
        # key ("1.83 odds") resolves to no internal name, so keying
        # on the name alone left the stale canonical placeholder
        # ("3 odds", requested 0) beside the renamed entry
        # (16 Dec 2026 slip-merge FAIL).
        if isinstance(entry, dict) and entry.get("category"):
            if entry["category"] == "singles_basket":
                # Each basket single is its own code and entry.
                # Category alone collapses all ten into one
                # identity and the alias drop deletes nine.
                idx = entry.get("singles_index")
                if not idx:
                    tail = str(key or "").replace(
                        " ", "_").rsplit("_", 1)[-1]
                    idx = int(tail) if tail.isdigit() else None
                if idx:
                    return "singles_basket_%02d" % int(idx)
            return entry["category"]
        return _canonical_slip_key(key, internal_by_name)

    new_by_canon = {}
    _new_items = (new_names.items() if isinstance(new_names, dict)
                  else ((n, None) for n in new_names))
    for name, entry in _new_items:
        new_by_canon.setdefault(_canon(name, entry), name)
    protected = set(protected_canons or ())
    kept = {}
    for key, entry in existing.items():
        canon = _canon(key, entry)
        new_key = new_by_canon.get(canon)
        if new_key is not None and key != new_key and canon not in protected:
            continue  # superseded alias for a re-booked slip
        kept[key] = entry
    return kept


# Fallback display -> internal name map (F-252). Used only when
# merge_booking_log is called without internal_by_name (standalone /
# unit-test calls). Mirrors slips_config.json categories (display /
# name) and run_checklist.SLIP_DISPLAY_TO_NORMALIZED. The config-derived
# internal_by_name takes precedence whenever it is given; this map is
# a fallback so the canonical merge works without it. Keep in sync
# with the config if a slip is added or renamed.
_FALLBACK_DISPLAY_TO_INTERNAL = {
    "3 odds": "three_odds",
    "Goal Rush": "goal_rush",
    "Top 5": "top_5",
    "100 odds": "hundred_odds",
    "1000 odds": "thousand_odds",
    "Lottery ticket": "lottery_ticket",
    "20,000 odds": "twenty_thousand_odds",
    "Defensible 10": "defensible_10",
    "Match result 10": "match_result_10",
    "Halves 10": "halves_10",
    "Corners 10": "corners_10",
    "xG 10": "xg_10",
    "NONSENIOR": "nonsenior",
    "Overnight": "overnight",
    "Steady 2": "steady_2", "Steady 5": "steady_5",
    "Bold 10": "bold_10", "Bold 20": "bold_20",
    "Long 50": "long_50", "Long 100+": "long_100",
    "Value Picks": "value_picks", "Banker Treble": "banker_treble",
    "Clean Sheet": "clean_sheet",
    "Single Pick": "single_pick", "Double Pick": "steady_2",
    "Corners Rush 10": "corners_10",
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
    "Verified Three": "verified_three", "EV +6": "ev_plus_six",
}


def validate_new_board_categories(slips_doc, cfg):
    """Refuse retired or unknown rows on a current new board.

    Historical boards without the current frozen gate record
    remain readable. A board carrying that record must contain
    only the twenty-six approved active categories.
    """
    frozen = (slips_doc or {}).get("empty_majority_gate") or {}
    if frozen.get("config_version") != _empty_gate.CONFIG_VERSION:
        return True
    active = set(cfg.get("approved_slips") or [])
    for slip in (slips_doc or {}).get("slips") or []:
        category = str((slip or {}).get("category") or "")
        if not category:
            category = _FALLBACK_DISPLAY_TO_INTERNAL.get(
                (slip or {}).get("name"),
                str((slip or {}).get("name") or ""))
        base = ("singles_basket"
                if category.startswith("singles_basket_")
                else category)
        if base not in active:
            raise ValueError(
                "category %s is not one of the twenty-six active "
                "categories on a new board; booking refused"
                % category)
    return True


def _require_contract():
    if _contract_mod is None:
        raise RuntimeError(
            "slip_contract module absent, booking refused; sync "
            "modules first")
    return _contract_mod


def booking_manifest_for_log(log, date=None, booker=None):
    """Hashed per-slip booking manifest (Q17), shared builder
    with book_slips_api.py: same shape, Singles Basket entries
    one leg each with distinct codes (a combined basket entry
    is refused, never split), p_category always set. Hash catches
    edits that left the old hash in place; not tamper proof."""
    return _require_contract().booking_manifest_for_log(
        log, date=date, booker=booker,
        display_to_category=_FALLBACK_DISPLAY_TO_INTERNAL)


def _reprice_reason(category, leg, bound_odds):
    """Q17 live reprice judgement via slip_contract.reprice_slip.
    Contract absent fails closed."""
    if _contract_mod is None:
        return "gate_unavailable"
    out = _contract_mod.reprice_slip(
        category, [leg],
        {str((leg or {}).get("eventId")): bound_odds})
    return out["dropped"][0]["reason"] if out["dropped"] else None


def _main_generation_id(run_dir):
    return board_generation.resolve_from_files(
        run_dir, ("verdicts.json", "slips.json",
                  "arbiter_record.json", "release_gate.json",
                  "suite_result.json"))


def merge_booking_log(log, date, out_dir, run_dir, never_rebook,
                      internal_by_name=None):
    """Merge this run's slips into the existing booking file (if any).

    The existing file's slips are kept verbatim; new slips are added.
    A never_rebook slip keeps its existing entry verbatim (the
    early-pass record: code, booked legs, odds) and is never replaced
    by the thin standing-code entry the loop builds. Top-level keys
    from the existing file are preserved (except date/booked_at_utc);
    when merging, "run" becomes "<existing>+main" so the merged file
    says what it covers. D-77 (F-252): a re-book REPLACES the old
    entries for the same slips — including entries keyed under the
    other name form (a display-name entry beside this run's
    internal-name key, or vice versa) — so the 9 Dec 20-entry merge
    cannot recur. The canonical map is internal_by_name when given,
    else the built-in display map above (standalone / test calls).
    """
    booking_path = os.path.join(out_dir, f"booking_{date}.json")
    existing = _load_existing_json(
        booking_path, os.path.join(run_dir, f"booking_{date}.json"))
    generation_id = _main_generation_id(run_dir)
    merged = {"date": date,
              "booked_at_utc": datetime.now(timezone.utc).isoformat(),
              "slips": {}}
    if generation_id:
        merged["generation_id"] = generation_id
    # F-252 canonical map: the config-derived map when given, else the
    # built-in fallback (standalone / test calls pass none).
    _canon_map = (internal_by_name if internal_by_name is not None
                  else _FALLBACK_DISPLAY_TO_INTERNAL)
    # D-77: never_rebook canons are protected in the drop AND in the
    # loop below — this booker's Overnight log entry can be the thin
    # pool-empty entry, and it must never displace (or delete) the
    # good early-pass record, whichever key form that record is under.
    _protected = {_canonical_slip_key(n, _canon_map)
                  for n in never_rebook}
    if existing:
        for k, v in existing.items():
            if k not in ("date", "booked_at_utc", "slips") \
                    and k not in board_generation.GENERATION_KEYS:
                merged[k] = v
        for _name, _entry in (existing.get("slips") or {}).items():
            # Preserved entries keep only identity they already
            # carry. An unstamped entry in a mixed file must not
            # inherit the top level generation.
            merged["slips"][_name] = _entry
        merged["slips"] = _drop_superseded_aliases(
            merged["slips"], log["slips"], _canon_map,
            protected_canons=_protected)
        if "run" in existing:
            merged["run"] = f"{existing['run']}+main"
    for name, entry in log["slips"].items():
        _canon = _canonical_slip_key(name, _canon_map)
        if _canon in _protected and any(
                _canonical_slip_key(k, _canon_map) == _canon
                for k in merged["slips"]):
            continue  # keep the existing (early-pass) record verbatim
        if isinstance(entry, dict) and entry.pop(
                "_preserve_generation", False):
            if entry.get("generation_id") != generation_id:
                entry["generation_conflict"] = (
                    "journaled code generation %s is not proven "
                    "for current generation %s"
                    % (entry.get("generation_id"), generation_id))
        elif generation_id and isinstance(entry, dict):
            board_generation.stamp_document(entry, generation_id)
        merged["slips"][name] = entry
    conflict = board_generation.find_generation_conflict(
        merged, "booking document")
    if not conflict:
        stale = board_generation.stale_preserved_entries(
            merged["slips"], generation_id, exempt=never_rebook)
        if stale:
            conflict = (
                "preserved booking entry generation is not "
                "proven for current generation in: %s"
                % ", ".join(sorted(stale)))
    if conflict:
        board_generation.strip_generation_keys(merged)
        merged["generation_conflict"] = conflict
    return merged, booking_path, bool(existing)


def merge_codes_doc(log, order, display, early_by_cat, singles_label,
                    top10, date, out_dir, run_dir, never_rebook):
    """Merge this run's codes into the existing codes.json (if any).

    The existing "codes" map and "slips" array are preserved: the
    Overnight entry (ZU18G8) is never dropped or rewritten, and the
    "slips" array keeps its existing entries verbatim. Morning slips
    add their codes; a slip with no code never overwrites an existing
    code with "". Early-pass extras (Strongest early / Early singles)
    are added only when early_codes.json actually has them.
    """
    slip_builder.canonicalise_identical_code_claims(
        list(log["slips"].items()), leg_key=_booked_leg_key)
    codes_path = os.path.join(out_dir, "codes.json")
    existing = _load_existing_json(
        codes_path, os.path.join(run_dir, "codes.json"))
    generation_id = _main_generation_id(run_dir)
    merged_codes = dict((existing or {}).get("codes") or {})
    for name in order:
        entry = log["slips"].get(name) or {}
        code = entry.get("code") or ""
        # D-21: the codes map is keyed by the BOOKED display name
        # (the achieved-odds name when the slip fell short), never
        # the config target name — the map is what the user reads.
        disp = entry.get("display_name") or display[name]
        if code and entry.get("code_claim") is not False:
            merged_codes[disp] = code
        elif entry.get("code_claim") is False:
            if merged_codes.get(disp) == code:
                merged_codes.pop(disp, None)
        elif disp not in merged_codes:
            merged_codes[disp] = ""
    singles_names = []
    if singles_label:
        singles_names = [
            f"{singles_label}_{i:02d}"
            for i in range(1, len(top10) + 1)]
        for name in log["slips"]:
            if re.fullmatch(re.escape(singles_label) + r"_\d+", name) \
                    and name not in singles_names:
                singles_names.append(name)
        singles_names.sort()
        joined = ", ".join(
            (log["slips"].get(name, {}).get("code") or "")
            for name in singles_names
            if (log["slips"].get(name, {}).get("code")
                and log["slips"].get(name, {}).get("code_claim")
                is not False))
        # The joined display key is an aggregate of numbered
        # singles, recomputed on every merge that owns the label.
        # An empty aggregate overwrites a stale joined code, so an
        # alias single cannot leave its canonical code behind as a
        # second Singles Basket claim. A proven never-rebook label
        # keeps its standing aggregate.
        if singles_label not in never_rebook:
            # One basket presentation only: the joined aggregate.
            # Remove numbered keys preserved from the other booker,
            # or acceptance rightly sees aggregate plus numbered
            # as two claims on the canonical single code.
            for key in list(merged_codes):
                if re.fullmatch(
                        re.escape(display[singles_label]) + r" \d+",
                        str(key)) or re.fullmatch(
                        r"singles_basket_\d+", str(key)):
                    merged_codes.pop(key, None)
            merged_codes[display[singles_label]] = joined
    if early_by_cat.get("strongest_early"):
        merged_codes["Strongest early"] = early_by_cat["strongest_early"]
    for i in range(1, 7):
        if early_by_cat.get(f"single_{i}"):
            merged_codes[f"Early single {i}"] = early_by_cat[f"single_{i}"]
    slips_arr = []
    for _entry in (existing or {}).get("slips") or []:
        # Preserved entries keep only identity they already
        # carry. An unstamped entry in a mixed file must not
        # inherit the top level generation.
        slips_arr.append(_entry)
    # D-21: slips[] entries are keyed by the INTERNAL name
    # ("category") from this change on; pre-D-21 entries carry the
    # display name there, so index by both fields and by the entry's
    # display_name when present.
    by_cat = {}
    for idx, s in enumerate(slips_arr):
        if not isinstance(s, dict):
            continue
        for key in (s.get("category"), s.get("display_name")):
            if key:
                by_cat.setdefault(key, idx)
    for name in list(order) + [
            name for name in singles_names if name not in order]:
        s = log["slips"].get(name) or {}
        if not s.get("code"):
            continue
        category = slip_builder.canonical_product_category(s, name)
        disp = s.get("display_name") or display.get(name)
        if not disp and category.startswith("singles_basket_"):
            disp = "%s %s" % (
                display.get("singles_basket",
                            "Singles Basket (separate codes)"),
                category.rsplit("_", 1)[-1])
        disp = disp or name
        if name in never_rebook and (
                name in by_cat or category in by_cat
                or disp in by_cat):
            continue  # existing never_rebook entry stands verbatim
        _detail = codes_leg_detail(s.get("booked_legs"))
        _stamp = _valid_booked_at_utc(s.get("booked_at_utc"))
        entry = {"category": category, "display_name": disp,
                 "code": s["code"],
                 "status": ("alias" if s.get("code_claim") is False
                            else "booked"),
                 "loadUrl": s.get("loadUrl"),
                 "legs": _detail if _detail else s.get("booked"),
                 "leg_count": len(_detail) if _detail else s.get("booked"),
                 "booked_legs": len(_detail) if _detail else s.get("booked"),
                 "leg_detail": _detail,
                 "combined_odds": s.get("totalOdds"),
                 # codeIssuedAt origin: per-slip mint stamp verbatim,
                 # legacy absent stays absent.
                 **({"booked_at_utc": _stamp} if _stamp else {}),
                 "alias_of": s.get("alias_of"),
                 "canonical_category": s.get("canonical_category"),
                 "alias_categories": s.get("alias_categories") or [],
                 "alias_disclosure": s.get("alias_disclosure"),
                 "code_claim": s.get("code_claim"),
                 "shared_identical_leg_set": bool(
                     s.get("shared_identical_leg_set")),
                 "generation_id": (
                     None if board_generation.find_generation_conflict(s)
                     else s["generation_id"]
                     if "generation_id" in s
                     else generation_id),
                 "generation_conflict": (
                     board_generation.find_generation_conflict(s)
                     or s.get("generation_conflict"))}
        if category in by_cat:
            slips_arr[by_cat[category]] = entry
        elif name in by_cat:
            slips_arr[by_cat[name]] = entry
        elif disp in by_cat:
            # Legacy entry keyed by its display name.
            slips_arr[by_cat[disp]] = entry
        else:
            by_cat[category] = len(slips_arr)
            slips_arr.append(entry)
    # D-21: one name, one definition, one code per product — validate
    # the merged codes before writing. A violation raises instead of
    # silently mapping two products to one code (the 5 Dec YZ36X0
    # shape) or overwriting one product's code with another's.
    _validate_merged_codes(log, order, display, merged_codes)
    doc = {"date": date,
           "generated_at_utc": datetime.now(timezone.utc).isoformat(),
           "codes": merged_codes, "slips": slips_arr}
    conflict = board_generation.find_generation_conflict(
        doc, "codes document")
    if not conflict:
        stale = board_generation.stale_preserved_entries(
            slips_arr, generation_id, exempt=never_rebook)
        stale += board_generation.stale_codes_map(
            merged_codes, slips_arr, generation_id,
            exempt=never_rebook)
        if stale:
            conflict = (
                "preserved codes entry generation is not proven "
                "for current generation in: %s"
                % ", ".join(sorted(set(stale))))
    if conflict:
        doc["generation_conflict"] = conflict
    elif generation_id:
        doc["generation_id"] = generation_id
    return doc, codes_path, bool(existing)


def _booked_leg_key(v):
    """Booked leg identity with specifier, shared with acceptance."""
    return slip_builder.booked_leg_key(v)


def _validate_merged_codes(log, order, display, merged_codes):
    """Run slip_builder.validate_product_identity on the merged
    codes (D-21). Products are keyed by internal name; the codes
    map's display keys resolve through the booked display names
    (renamed slips) and the config display map. Codes carried in the
    file that belong to no morning product (early-pass extras) are
    their own products, keyed by their name. Raises ValueError on
    any violation — the caller must not write the file."""
    disp_to_cat = {}
    for name, entry in log["slips"].items():
        if not isinstance(entry, dict):
            continue
        category = slip_builder.canonical_product_category(entry, name)
        for key in (entry.get("display_name"), name, category):
            if key:
                disp_to_cat.setdefault(str(key), category)
    for cat, disp_name in display.items():
        disp_to_cat.setdefault(disp_name, cat)
    _aliases = slip_builder.canonicalise_identical_code_claims(
        list(log["slips"].items()), leg_key=_booked_leg_key)
    for _alias in _aliases:
        for _key in (_alias.get("alias_display_name"),
                     _alias.get("alias_name")):
            _value = (merged_codes or {}).get(_key) if _key else None
            _plain_claim = isinstance(_value, str) or (
                isinstance(_value, (list, tuple))
                and all(isinstance(item, str) for item in _value))
            if _key and _plain_claim and [part.upper() for part in
                         slip_builder.code_parts(_value)] \
                    == [str(_alias["code"]).upper()]:
                merged_codes.pop(_key, None)
    for _alias in _aliases:
        for _key in list((merged_codes or {}).keys()):
            _cat = disp_to_cat.get(_key) or \
                slip_builder.canonical_product_category({}, _key)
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
                      for part in slip_builder.code_parts(_value)]
            if (_parts and not _explicit_dict(_value)
                    and set(_parts) == {str(_alias["code"]).upper()}):
                merged_codes.pop(_key, None)
    products = []
    product_names = list(order) + [
        name for name in log["slips"] if name not in order]
    for name in product_names:
        entry = log["slips"].get(name) or {}
        if not isinstance(entry, dict):
            continue
        products.append({
            "category": slip_builder.canonical_product_category(
                entry, name),
            "name": entry.get("display_name") or display.get(name, name),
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
    order_cats = {row["category"] for row in products}
    aggregate_codes = set()
    numbered_codes = set()
    for disp_name, code in (merged_codes or {}).items():
        cat = disp_to_cat.get(disp_name) or \
            slip_builder.canonical_product_category({}, disp_name)
        parts = {part.upper() for part in slip_builder.code_parts(code)}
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
            slip_builder.canonical_product_category({}, disp_name)
        parts = slip_builder.code_parts(code)
        def _flatten(item):
            if isinstance(item, (list, tuple)):
                leaves = []
                for child in item:
                    leaves.extend(_flatten(child))
                return leaves
            return [item]

        for code in _flatten(code):
            parts = slip_builder.code_parts(code)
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
                    return slip_builder.canonical_product_category({}, text)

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
            for part in slip_builder.code_parts(code):
                products.append({"category": cat or disp_name,
                                 "name": disp_name, "code": part,
                                 "legs": None})
    problems = slip_builder.validate_product_identity(
        products, leg_key=_booked_leg_key)
    if problems:
        raise ValueError("D-21 product-identity violation in codes.json: "
                         + "; ".join(problems))


def _load_early_codes():
    """Early-pass codes (early_codes.json), or no early codes.

    m4 (review, 2 Dec 2026): a missing file used to crash the booker
    with FileNotFoundError before booking anything, even when no
    never_rebook slip has legs. A missing file now means "no early
    codes": a never_rebook slip with an empty pool is still SKIPPED
    (delivered code unknown), and the existing FATAL still fires when
    a never_rebook slip WITH legs needs its standing code (e is None
    there). A corrupt file still raises — absence and corruption are
    different failures.
    """
    path = f"{RUN}/early_codes.json"
    if not os.path.exists(path):
        print(f"note: {path} absent — treating as no early codes")
        return {"slips": []}
    with open(path, encoding="utf-8") as f:
        return booking_journal.strict_json_load(f)


def _load_early_booking():
    # F-244: the early pass's booking record (early_booking.json) holds
    # the bound legs for the already-booked Overnight slip; early_codes
    # holds code/odds only. Returns {"slips": {name: entry}}.
    path = f"{RUN}/early_booking.json"
    if not os.path.exists(path):
        print(f"note: {path} absent — treating as no early booking")
        return {"slips": {}}
    with open(path, encoding="utf-8") as f:
        return booking_journal.strict_json_load(f)


def kickoff_dt(x):
    return datetime.fromisoformat(x["kickoff_wat"].replace("Z", "+00:00"))


def _leg_key(x):
    """The booking identity of one slip leg: the fixture plus the market
    being booked. NE25: a fixture can now carry TWO different markets
    across slips — its selected pick (lottery/defensible/...) and its
    evaluated totals Over 1.5 line (three_odds) — so eventId alone no
    longer identifies a leg. Keying by eventId would bind the first
    occurrence and book that market on every slip holding the fixture.
    The triple (market_id, specifier, outcome) is the same identity the
    validator's R26 checks; bookAs carries all three fields."""
    return (x["eventId"], str(x.get("market_id") or ""),
            str(x.get("specifier") or ""), str(x.get("outcome") or ""))


def categories(vs, full, cfg, regen_time=None, events=None,
               enrichment=None, stakes_parsed_path=None, stakes_as_of=None,
               team_mapping=None, story_verdicts=None, run_dir=None,
               board_type="main"):
    """Build every configured slip from verdicts + merge board lists.

    Delegates entirely to slip_builder (slips_config.json is the only
    source of slip definitions). Returns (cats, top10, bookable) in the
    original shape: cats maps internal name -> legs, top10 is the
    ranked top-10 list booked as separate 1-leg codes (empty under the
    13-slip structure — Top 10 singles is a pool, not separate codes),
    bookable is the deduplicated union of all slip legs (the legs the
    binder must bind; NE14 replaces the old global bookable rule, which
    no longer exists — slip-eligibility is the Q1+Q2 contract inside
    slip_builder). NE25: bookable is deduplicated by leg identity
    (eventId + market triple), not by eventId alone, so a fixture in
    three_odds (Over 1.5 line) and in another slip (selected pick)
    binds twice — once per market — instead of booking the first
    market on both slips. ``events`` (3 Dec 2026) is the events
    inventory for the three_odds calibrated pool — passed through
    to slip_builder; None means three_odds builds empty. ``enrichment``
    / ``stakes_parsed_path`` + ``stakes_as_of`` (+ ``team_mapping``)
    are the Tier 1 calibrated-pool inputs (4 Dec 2026, C2/C5): without
    them Tier 1 rates at league means with stakes fail-open — the
    degraded behaviour, recorded in the slip notes. ``story_verdicts``
    (D-23) is the story selector's verdicts for the day — a loaded
    story_verdicts.json doc, a {eventId: story-verdict} dict, or None
    — passed through to slip_builder so the 100-odds and 1000-odds
    slips rank by story conviction, exactly as the report build does.
    The booker's rebuild must reproduce slips.json leg-for-leg, so
    this input is loaded from the same run folder and the same file
    the report read; with None both sides fall back to combined-score
    order together.
    """
    built = slip_builder.build_slips(vs, full, cfg, regen_time=regen_time,
                                     events=events, enrichment=enrichment,
                                     stakes_parsed_path=stakes_parsed_path,
                                     stakes_as_of=stakes_as_of,
                                     team_mapping=team_mapping,
                                     story_verdicts=story_verdicts,
                                     run_dir=run_dir,
                                     board_type=board_type)
    cats = {name: info["legs"] for name, info in built.items()}
    singles = slip_builder.singles_categories(cfg)
    top10 = []
    for name in singles:
        top10 = cats.pop(name)
    seen, bookable = set(), []
    for legs in cats.values():
        for x in legs:
            if _leg_key(x) not in seen:
                seen.add(_leg_key(x))
                bookable.append(x)
    for x in top10:
        if _leg_key(x) not in seen:
            seen.add(_leg_key(x))
            bookable.append(x)
    return cats, top10, bookable


# ---------------------------------------------------------------------------
# Specifier normalisation for the booking bind (NE12, 2 Dec 2026).
# Local copy of the verifier's specifier_matches() (goat_verifier_
# rederive.py) — this script is standalone and must not import the
# verifier. Same rules: exact string equality wins first (the live
# Bookie API carries the specifier verbatim — the 2 Dec booking
# bound total=/hcp= legs that way); otherwise both sides reduce to
# (kind, line) and the lines must be EQUAL — a line never matches a
# different line. A line-free bookAs (""/None) matches by market+
# outcome as before; a lined bookAs against an entry whose line
# cannot be parsed fails closed (BOOK_AS_NOT_OFFERED) rather than
# guessing. The per-line fallback matters for any inventory shape
# that strips the specifier key (as the events.json capture does).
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
    """(kind, line) for a bookAs specifier, or (None, None)."""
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
    """(kind, line) for one live inventory entry, or (None, None).

    The entry's own specifier field first; then the entry's OWN
    outcome descs (a per-line entry's outcomes all carry the same
    line — the line is read off the entry, never off the desired
    outcome string, so a 2.5 entry cannot pose as a 3.5 entry); then
    the entry's desc/name ("Asian Handicap -2", "Both Halves Under
    1.5"). The desired outcome desc, when offered by this entry,
    pins the line directly."""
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
    """True when a bookAs specifier identifies this live entry."""
    market = market or {}
    entry_spec = market.get("specifier")
    if entry_spec is not None and str(entry_spec).strip() != "":
        if str(entry_spec) == str(want):
            return True
    want_kind, want_line = _bind_parse_specifier_line(want)
    if want_kind is None:
        if want is None or str(want).strip() == "":
            return True  # line-free: market+outcome decides
        return False
    entry_kind, entry_line = _bind_entry_line(market, outcome_desc)
    if entry_kind is None:
        return False
    return entry_kind == want_kind and abs(entry_line - want_line) < 1e-9


def bind_live(x, event_cache):
    """Re-read the live event, bind the pick exactly, return selection or reason.

    19411-aware (F-198): a bizCode 19411 body is a rate-limit rejection,
    not a dead fixture. Evict the cached 19411 body, back off 120s
    escalating (120/240/360/480/600), and re-fetch, max 5 retries.
    Retrying a BIND is safe — no code was minted. Any other non-10000
    bizCode returns immediately with fetch_failed (no retry). The E3
    retry rule (curl 6/7 only) is untouched.
    """
    eid = x["eventId"]
    d = None
    for attempt in range(BIND_19411_MAX_RETRIES + 1):
        if eid not in event_cache:
            url = E2 + "?eventId=" + urllib.parse.quote(eid) + "&productId=3"
            event_cache[eid] = get_json(url)
            time.sleep(PACE)
        d = event_cache[eid]
        if isinstance(d, dict) and d.get("bizCode") == 19411 \
                and attempt < BIND_19411_MAX_RETRIES:
            del event_cache[eid]
            time.sleep(BIND_19411_BASE_BACKOFF_S * (attempt + 1))
            continue
        break
    if not isinstance(d, dict) or d.get("bizCode") != 10000 \
            or not isinstance(d.get("data"), dict) \
            or not d.get("data"):
        return None, ("fetch_failed:bizCode_%s"
                      % booking_journal.safe_biz_code_label(d))
    data = d["data"]
    est = data.get("estimateStartTime")
    if est:
        ms = est if est > 1e12 else est * 1000
        kickoff = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        now = datetime.now(timezone.utc)
        if (kickoff - now).total_seconds() < KICKOFF_BUFFER_MIN * 60:
            return None, "kickoff_too_close"
    elif x.get("kickoff_wat"):
        try:
            ko = datetime.fromisoformat(
                str(x["kickoff_wat"]).replace("Z", "+00:00"))
            if ko.tzinfo is None:
                ko = ko.replace(tzinfo=timezone(timedelta(hours=1)))
            if (ko - datetime.now(timezone.utc)).total_seconds() \
                    < KICKOFF_BUFFER_MIN * 60:
                return None, "kickoff_too_close"
        except Exception:
            return None, "kickoff_too_close"
    if str(data.get("matchStatus", "")).lower() not in ("not start", "not started", ""):
        if data.get("matchStatus") not in (None, "Not start"):
            return None, f"already_started:{data.get('matchStatus')}"
    book_as = x.get("bookAs") or {}
    want_name = book_as.get("market_name") or x.get("market")
    want_spec = book_as.get("specifier")
    if want_spec is None:
        want_spec = x.get("specifier") or ""
    want_out = book_as.get("selection_desc") or x.get("outcome")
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
                    "_match": f"{x['home']} v {x['away']}",
                    "_market": str(m.get("name")),
                    "_outcome": str(o.get("desc")),
                    "_analysed_odds": x["odds"],
                    "_confidence": x.get("confidence"),
                    "_drift_flag": (_parity_mod.drift_flag(
                        x, float(o.get("odds")))
                        if _parity_mod is not None else None),
                    "_kickoff_wat": x.get("kickoff_wat"),
                }, None
    return None, "BOOK_AS_NOT_OFFERED"


def kickoff_recheck(sel, now=None):
    """F-324 mint-time per-leg buffer re-check (legacy booker)."""
    raw = sel.get("_kickoff_wat") or sel.get("kickoff_wat")
    if not raw:
        return True  # bind checked live estimateStartTime
    try:
        ko = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except Exception:
        return False
    if ko.tzinfo is None:
        ko = ko.replace(tzinfo=timezone(timedelta(hours=1)))
    now = now or datetime.now(timezone.utc)
    return (ko - now).total_seconds() >= KICKOFF_BUFFER_MIN * 60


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
            status, resp = post_json(E3, body, timeout=30)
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
                code, load_url = booking_links.validated_code_info(data)
            except ValueError as exc:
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


def load_journal(journal_path=None):
    journal_path = journal_path or JOURNAL
    if not os.path.exists(journal_path):
        return {"slips": {}}
    try:
        return booking_journal.load_journal_file(journal_path)
    except Exception as e:
        print(f"FATAL: booking journal corrupt ({journal_path}): {e}")
        print("Aborting. The journal may already hold live codes and "
              "re-booking would mint duplicates. A corrupt journal "
              "aborts even under --force. Repair or archive the "
              "journal by hand, with the codes named, then rerun.")
        raise SystemExit(2)


def _main():
    global RUN, JOURNAL, MAX_LEGS_PER_SLIP
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--book", action="store_true")
    ap.add_argument("--fallback", action="store_true",
                    help="D-77: explicit opt-in to run this LEGACY booker "
                    "as the booker. Required for --book: without it the "
                    "run refuses, so the file can never be used as the "
                    "booker by mistake again (9 Dec 2026 wrong-program "
                    "run). The flag's use is logged.")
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
    ap.add_argument("--config", default=None,
                    help="slips config path (default: slips_config.json next "
                    "to this script, else the live-files location)")
    ap.add_argument("--run-dir", default=RUN,
                    help="run folder holding verdicts.json / booking journal")
    # NE14: the regen run writes its OWN journal and outputs under a
    # regen folder, never the morning run's journal/files. --journal is
    # the full journal path; --out-dir is where booking_<date>.json
    # and codes.json go (default: the run folder, as before).
    ap.add_argument("--journal", default=None,
                    help="booking journal path (default: "
                    "booking_<date>_journal.json in the run folder)")
    ap.add_argument("--out-dir", default=None,
                    help="output dir for booking_<date>.json and "
                    "codes.json (default: the run folder)")
    ap.add_argument("--regen-time", default=None,
                    help="WAT ISO time; fixtures kicked off or inside "
                    "the ten minute buffer after it are excluded "
                    "from every slip (default: now)")
    args = ap.parse_args()
    # Suite record and gate modes mint nothing, so they need no
    # --fallback flag; they mirror the early booker exactly.
    if args.record_suite_log:
        if args.suite_exit_code is None or not args.suite_dir:
            ap.error("--record-suite-log needs --suite-exit-code "
                     "and --suite-dir")
        log_path = args.record_suite_log
        if not os.path.isabs(log_path):
            log_path = os.path.join(args.run_dir, log_path)
        try:
            rec = record_suite_result(args.run_dir, log_path,
                                      args.suite_exit_code,
                                      args.suite_dir)
        except SuiteRecordRefused as exc:
            print(f"suite record: STOP, {exc}")
            return 2
        print(f"suite record: {rec['status']} "
              f"({rec.get('result_line') or 'no result line'}) "
              f"in {os.path.join(args.run_dir, SUITE_RECORD_NAME)}")
        return 0 if suite_gate_or_stop(args.run_dir) else 2
    if args.suite_gate:
        return 0 if suite_gate_or_stop(args.run_dir) else 2
    # D-77 gate: this file is a fallback, never the booker. --book
    # without --fallback refuses BEFORE any board work (no E3 call, no
    # journal write, no booking file). --dry-run is not gated: it mints
    # nothing and is the safe way to verify the board.
    if args.book and not args.fallback:
        print("REFUSED: book_main_slips.py is NOT the pipeline booker — "
              "book_slips_api.py is. This legacy booker runs as the "
              "booker only with an explicit --fallback flag (D-77, "
              "9 Dec 2026 wrong-program run). Re-run with --fallback "
              "only if the API booker has failed outright; "
              "--dry-run needs no flag.")
        return 2
    if args.book and args.fallback:
        print("WARNING: --fallback: running the LEGACY booker "
              "book_main_slips.py as the booker (D-77 gate) — the "
              "pipeline booker is book_slips_api.py.")
    # Suite stop rule: refuse before any board work, live binding
    # or E3 call, and before the output folder is created, so a
    # stopped run writes and mints nothing. --force and --fallback
    # never override it. --dry-run is not gated (it mints nothing),
    # exactly as in the early booker.
    if args.book and not suite_gate_or_stop(args.run_dir):
        return 2
    # Authoritative withheld stop: an open withheld event or an
    # explicit hard blockers record refuses minting even beside a
    # stale passed release gate or validator log from an earlier
    # generation. Dry runs mint nothing and stay ungated.
    if args.book:
        block = safety_gates.authoritative_withheld_block(
            args.run_dir, _run_date.run_date(args.run_dir))
        if block:
            print("REFUSED: %s; refusing to book" % block)
            return 2
    if args.book:
        _executing_head, _executing_detail = executing_head(fallback_dir=args.run_dir)
        print(_executing_detail)
        _composition = assess_release_composition(
            args.run_dir, expected_head=_executing_head)
        if not _composition["booking_allowed"]:
            for _failure in _composition["failures"]:
                print(f"FATAL: release gate composition: "
                      f"{_failure}")
            print("FATAL: governing gate records do not agree "
                  "on one passing generation; the fallback "
                  "booker refuses exactly as the pipeline "
                  "booker refuses")
            return 2
    if args.book and _contract_mod is None:
        print("REFUSED: slip_contract module absent, booking "
              "manifest cannot be hashed; sync modules first")
        return 2
    generation_id = None
    if args.book or args.dry_run:
        # Resolve one board generation before output folder,
        # journal, binding or minting. A mixed board must mint
        # nothing, never mint first and fail in the merge step.
        try:
            generation_id = _main_generation_id(args.run_dir)
            _out_dir = args.out_dir or args.run_dir
            _journal = args.journal or \
                _run_date.default_journal_path(args.run_dir)
            _carried_paths = [_journal]
            for _folder in (args.run_dir, _out_dir):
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
            print("REFUSED: generation identity conflict, "
                  "booking refused: %s" % exc)
            return 2
    RUN = args.run_dir
    # The run date comes from the run folder name, never a hardcoded
    # value (merge_main.py does the same). All outputs/journal/log
    # dates derive from it.
    DATE = _run_date.run_date(RUN)
    OUT_DIR = args.out_dir or RUN
    os.makedirs(OUT_DIR, exist_ok=True)
    JOURNAL = args.journal or _run_date.default_journal_path(RUN)
    cfg_path = args.config
    if cfg_path is None:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "slips_config.json")
        live = os.path.expanduser(
            "~/workspace/goals/daily-oracle-report-pipeline/files/slips_config.json")
        cfg_path = here if os.path.exists(here) else live
    cfg = slip_builder.load_config(cfg_path)
    _, MAX_LEGS_PER_SLIP = slip_builder.global_caps(cfg)
    display = slip_builder.display_map(cfg)
    # D-77: display -> internal map for canonical slip keys (the journal
    # guard and the booking-file merge match either name form).
    internal_by_name = {disp: name for name, disp in display.items()}
    never_rebook = set(slip_builder.never_rebook_categories(cfg))
    print(f"slips config: {cfg_path} "
          f"({len(cfg['categories'])} categories, "
          f"ceiling {cfg['global']['max_legs_per_slip']} legs, "
          f"site cap {MAX_LEGS_PER_SLIP} legs)")
    print(f"run date: {DATE} (from run folder); journal: {JOURNAL}")
    # Slip source is the VERIFIED slips.json (md5-pinned). A bare
    # rebuild drifts from it (4 Dec: 1000 odds 35 vs 38 legs, 20,000
    # odds 10 vs 11) because best_value_5 ranks by edge_winsorized
    # only when slip_honesty.py is importable — it lives in the live
    # files dir, not the run folder, so the regen driver's run-folder
    # build of slips.json used the plain-edge fallback. The rebuild
    # below is only a leg-detail resolver: force the same fallback
    # context slips.json was built in, then ASSERT the rebuild
    # reproduces slips.json leg-for-leg (verify_against_slips). Any
    # mismatch aborts before any E3 call. If slips.json is ever
    # rebuilt with slip_honesty importable, this override will make
    # the assert fail loudly instead of booking the wrong legs — that
    # is the guard working, not a bug: update the pinned context then.
    slip_builder._HONESTY_AVAILABLE = False
    slip_builder.RANKERS["edge_winsorized"] = slip_builder._rank_edge
    slips_doc = load_slips()
    validate_new_board_categories(slips_doc, cfg)
    print(f"slips.json: verified md5 {SLIPS_JSON_MD5[:12]}… "
          f"({len(slips_doc.get('slips') or [])} slips)")
    vs, full = load_verdicts()
    # 3 Dec 2026: the three_odds calibrated pool needs the events
    # inventory (FT Over 1.5 live odds, strict market id-18 lookup).
    # Missing or corrupt events.json is not fatal here — three_odds
    # builds empty with the reason recorded, and the other slips build
    # as usual.
    events = None
    _events_path = os.path.join(RUN, "events.json")
    if os.path.exists(_events_path):
        try:
            with open(_events_path, encoding="utf-8") as f:
                events = json.load(f)
        except (json.JSONDecodeError, OSError, ValueError):
            events = None
    # D-23: the 100-odds and 1000-odds slips rank by story conviction,
    # so the booker's rebuild needs the same story verdicts the report
    # build read (story_verdicts.json in this run folder). Missing or
    # corrupt means None: both sides fall back to combined-score order
    # together, and the rebuild still reproduces slips.json.
    story_verdicts = None
    _story_path = os.path.join(RUN, "story_verdicts.json")
    if os.path.exists(_story_path):
        try:
            with open(_story_path, encoding="utf-8") as f:
                story_verdicts = json.load(f)
        except (json.JSONDecodeError, OSError, ValueError):
            story_verdicts = None
    # Tier 1 calibrated-pool inputs (4 Dec 2026, C2/C5): enrichment for
    # the Dixon-Coles attack/defence ratings, football-data parsed rows
    # (+ run date as-of, + team mapping) for the stakes labels. Every
    # input is fail-open — a missing or corrupt file means that input is
    # None and Tier 1 degrades with a note instead of crashing the run.
    # The stakes path is only passed when parsed.json exists; label_board
    # with a missing path would raise instead of failing open.
    enrichment = None
    _enr_path = os.path.join(RUN, "enrichment_v2.json")
    if os.path.exists(_enr_path):
        try:
            with open(_enr_path, encoding="utf-8") as f:
                enrichment = json.load(f)
        except (json.JSONDecodeError, OSError, ValueError):
            enrichment = None
    stakes_parsed_path = None
    stakes_as_of = None
    team_mapping = None
    _parsed_path = os.path.join(RUN, "football_data", "parsed.json")
    if os.path.exists(_parsed_path):
        stakes_parsed_path = _parsed_path
        stakes_as_of = DATE
        _tm_path = os.path.join(RUN, "football_data", "team_mapping.json")
        if os.path.exists(_tm_path):
            try:
                with open(_tm_path, encoding="utf-8") as f:
                    team_mapping = json.load(f)
            except (json.JSONDecodeError, OSError, ValueError):
                team_mapping = None
    cats, top10, bookable = categories(
        vs, full, cfg,
        regen_time=args.regen_time or datetime.now(timezone.utc),
                                       events=events,
                                       enrichment=enrichment,
                                       stakes_parsed_path=stakes_parsed_path,
                                       stakes_as_of=stakes_as_of,
                                       team_mapping=team_mapping,
                                       story_verdicts=story_verdicts,
                                       run_dir=RUN,
                                       board_type=(
                                           slips_doc.get("board_type")
                                           or "main"))
    print("bookable legs:", len(bookable))
    for name, legs in cats.items():
        print(f"  {name}: {len(legs)} legs")
    _singles = slip_builder.singles_categories(cfg)
    if _singles:
        print(f"  {display[_singles[0]]}: "
              f"{len(top10)} separate 1-leg codes")
    # slips.json is authoritative: the rebuild must reproduce it.
    # This check runs in BOTH --dry-run and --book, before any E3 call.
    print("slips.json verification (rebuild vs verified board):")
    slips_ok, slips_lines = verify_against_slips(
        cats, slips_doc, display, never_rebook,
        singles_name=_singles[0] if _singles else None,
        singles_legs=top10)
    for line in slips_lines:
        print(line)
    if not slips_ok:
        print("FATAL: rebuild does not reproduce slips.json — refusing "
              "to book from a drifted board")
        return 1
    # never_rebook resolution (Overnight): the early-pass code must be
    # found by its real category, never guessed.
    early = _load_early_codes()
    early_by_cat = {s.get("category"): s for s in early.get("slips") or []}
    # F-244: the early pass's booking record (early_booking.json) holds
    # the bound legs for the already-booked Overnight slip; early_codes
    # holds code/odds only.
    early_booking = _load_early_booking()
    _eb_slips = early_booking.get("slips") or {}
    early_booking_by_cat = _eb_slips if isinstance(_eb_slips, dict) else {}
    early_codes = {s.get("category"): s.get("code")
                   for s in early.get("slips") or []}
    for name in sorted(never_rebook):
        e = (early_by_cat.get(display.get(name))
             or early_by_cat.get(name)
             or early_by_cat.get("all_early"))
        print(f"never_rebook {name}: standing code "
              f"{(e or {}).get('code') or 'MISSING — would FATAL'} "
              f"(early_codes category "
              f"{(e or {}).get('category') or 'none'}) — not re-booked")
    if args.dry_run or not args.book:
        # Cancelled-code tombstone warnings (lane727 c6): dry
        # run binds nothing, so it warns by category and never
        # claims a tombstoned category bookable. The journal
        # load also validates tombstones and aborts on a
        # corrupt one, fail closed.
        _dry_journal = load_journal()
        for _name in sorted(cats):
            if booking_journal.category_tombstones(
                    _dry_journal, _name):
                print(f"WARNING: cancelled-code tombstone "
                      f"recorded for category {_name}; booking "
                      f"refuses if the bound leg set matches, "
                      f"and this slip is not claimed bookable")
        # Read-only merge plan: what --book WOULD write. Nothing is
        # written here (no E3, no journal, no booking/codes files).
        print(f"outputs (date {DATE}):")
        print(f"  booking file: {os.path.join(OUT_DIR, f'booking_{DATE}.json')}")
        print(f"  codes file: {os.path.join(OUT_DIR, 'codes.json')}")
        print(f"  journal: {JOURNAL}")
        _existing_booking = _load_existing_json(
            os.path.join(OUT_DIR, f"booking_{DATE}.json"),
            os.path.join(RUN, f"booking_{DATE}.json"))
        if _existing_booking:
            _existing_slips = _existing_booking.get("slips") or {}
            _after_drop = _drop_superseded_aliases(
                _existing_slips, cats, internal_by_name,
                protected_canons={_canonical_slip_key(n, internal_by_name)
                                  for n in never_rebook})
            _dropped = sorted(set(_existing_slips) - set(_after_drop))
            _kept = sorted(_after_drop.keys())
            print(f"  merge: existing booking file found — keeping "
                  f"{_kept} verbatim, adding "
                  f"{sorted(set(cats) - set(_kept))}"
                  + (f", dropping superseded aliases {_dropped}"
                     if _dropped else ""))
            _ov = (_existing_booking.get("slips") or {}).get("overnight") or {}
            print(f"  Overnight preserved: code {_ov.get('code')}, "
                  f"booked {_ov.get('booked')} @ {_ov.get('totalOdds')}")
        else:
            print("  merge: no existing booking file — writing a fresh one")
        _existing_codes = _load_existing_json(
            os.path.join(OUT_DIR, "codes.json"),
            os.path.join(RUN, "codes.json"))
        if _existing_codes:
            print(f"  codes.json: existing file found — keeping "
                  f"{sorted((_existing_codes.get('codes') or {}).keys())} "
                  f"and its \"slips\" array "
                  f"({len(_existing_codes.get('slips') or [])} entries), "
                  f"adding the 9 morning codes")
        else:
            print("  codes.json: no existing file — writing a fresh one")
        print("dry-run OK: 9 morning slips match slips.json leg-for-leg; "
              "Overnight preserved (never_rebook); no FATAL; nothing written")
        return 0

    _journal_lock = (booking_journal.acquire_journal_lock(JOURNAL)
                     if getattr(args, "book", False) else None)
    journal = load_journal()
    # F-244: a journal-skipped slip keeps its recorded booking. The
    # journal holds code/odds only, so the legs come from the existing
    # booking file; writing booked_legs [] would leave the shortfall
    # unaccounted and the totals unrecomputable.
    _existing_booking = _load_existing_json(
        os.path.join(OUT_DIR, f"booking_{DATE}.json"),
        os.path.join(RUN, f"booking_{DATE}.json")) or {}
    _existing_slips = _existing_booking.get("slips") or {}
    event_cache = {}
    log = {"date": DATE,
           "booked_at_utc": datetime.now(timezone.utc).isoformat(),
           "slips": {}}
    bound = {}
    for x in bookable:
        sel, reason = bind_live(x, event_cache)
        bound[_leg_key(x)] = (sel, reason, x)
    skipped = {key: r for key, (s, r, x) in bound.items() if s is None}
    print(f"bound: {len(bound) - len(skipped)}/{len(bound)}; skipped: {len(skipped)}")
    for key, r in skipped.items():
        print("  skipped:", bound[key][2]["home"], "v",
              bound[key][2]["away"], "-", r)

    try:
        import shadow as _shadow
        _shadow_ok = True
    except Exception as e:
        raise SystemExit(
            f"shadow guard unavailable ({e}) - refusing to book")

    def _display_name_for(name, total_odds):
        """The booked display name for one slip (D-21).

        Re-evaluated from the BOOKED odds, not the analysis odds —
        a slip in-band at analysis can fall below the floor at
        booking (10 Dec: 100-odds 88.77 -> 56.99). Split parts
        ("<base>_partN") take the base slip's band and gain a part
        suffix; a part never occurs in practice (max 40 legs <
        50-leg site cap) but the name must still be honest if it
        ever does.
        """
        base, _, part = name.partition("_part")
        disp, _renamed, _note = slip_builder.achieved_display_name(
            base, total_odds, cfg)
        if part:
            return f"{disp} — Part {part}"
        return disp

    def journal_code(name, code_info, n_legs, total, disp_name,
                     booked_legs=None, category=None):
        # D-77: a re-book under the canonical name drops any alias
        # entry for the same slip, so the journal never holds two keys
        # for one slip again.
        for _k in list(journal["slips"]):
            if _k != name and _canonical_slip_key(
                    _k, internal_by_name) == _canonical_slip_key(
                    name, internal_by_name):
                del journal["slips"][_k]
        entry = {
            "code": code_info["code"],
            "loadUrl": booking_links.load_url(
                code_info["code"], code_info.get("loadUrl")),
            "booked": n_legs, "totalOdds": total,
            "display_name": disp_name, "category": category,
            # This legacy booker does no reload verification, so
            # the entry is honestly unverified until the API
            # booker reload-proves it.
            "verified": False,
            "error": "reload verification pending",
            "booked_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        if booked_legs:
            entry["leg_identity_hash"] = \
                booking_journal.leg_identity_hash(
                    booked_legs, category=category)
            entry["leg_set_hash"] = booking_journal.leg_set_hash(
                booked_legs, category=category)
        journal["slips"][name] = entry
        atomic_write_json(JOURNAL, journal)
        return entry["booked_at_utc"]

    def book_slip(name, legs):
        if name == "singles_basket":
            # Separate 1-leg codes, never one combined code.
            for i, x in enumerate(legs, 1):
                book_slip("singles_basket_%02d" % i, [x])
            return
        if name.startswith("singles_basket_") and len(legs) > 1:
            raise ValueError(
                "Singles Basket entry %s carries %d legs; each "
                "basket code is exactly one leg, refusing to "
                "book a combined code" % (name, len(legs)))
        if len(legs) > MAX_LEGS_PER_SLIP:
            nparts = (len(legs) + MAX_LEGS_PER_SLIP - 1) // MAX_LEGS_PER_SLIP
            for pi in range(nparts):
                chunk = legs[pi * MAX_LEGS_PER_SLIP:(pi + 1) * MAX_LEGS_PER_SLIP]
                _book_one(f"{name}_part{pi + 1}", chunk)
            return
        _book_one(name, legs)

    def _book_one(name, legs):
        # D-77 (F-251): the journal guard matches EITHER name form.
        # The 9 Dec run was defeated by an exact-key lookup: the
        # journal held "3 odds" and this booker asked for
        # "three_odds". The existing booking legs resolve the same
        # way, so a skip keeps the recorded booking verbatim whichever
        # form the file was keyed under.
        _jkey, _j = _lookup_by_canonical(
            journal["slips"], name, internal_by_name)
        if _jkey is not None and _j.get("code"):
            _tomb = booking_journal.tombstone_match(
                journal, name, generation_id,
                _j.get("leg_set_hash"),
                recorded_code=_j.get("code"))
            if _tomb is not None:
                print(booking_journal.tombstone_refusal(
                    _tomb, name, generation_id))
                raise SystemExit(2)
        if _jkey is not None and _j.get("status") in (
                "ambiguous", "intent", "pending"):
            log["slips"][name] = {
                "code": None, "requested": len(legs), "booked": 0,
                "generation_id": _j.get("generation_id"),
                "_preserve_generation": True,
                "totalOdds": None, "booked_legs": [],
                "unmatched": [], "verified": False,
                "error": "%s booking entry journaled; NOT retried "
                         "without Peter's decision"
                         % _j.get("status")}
            print(f"{name}: SKIPPED ({_j.get('status')} journal "
                  "entry; not retried without Peter's decision)")
            return
        if _jkey is not None and not args.force and _j.get("code"):
            j = _j
            _ekey, _prev = _lookup_by_canonical(
                _existing_slips, name, internal_by_name)
            prev = _prev if isinstance(_prev, dict) else {}
            prev_legs = prev.get("booked_legs")
            if not isinstance(prev_legs, list):
                prev_legs = []
            prev_unmatched = prev.get("unmatched") or []
            _proof, _why = booking_journal.journal_skip_proof(
                j, legs, prev_legs,
                category=j.get("category") or name)
            if prev_legs:
                # F-244 legs kept for audit, verified only on leg
                # identity hash proof (security review high 8).
                log["slips"][name] = {
                                      "generation_id": (
                                          None if _proof else
                                          j.get("generation_id")),
                                      "_preserve_generation":
                                          not _proof,
                                      "code": j["code"],
                                      "loadUrl": booking_links.load_url(
                                          j["code"], j.get("loadUrl")),
                                      "requested": len(legs), "booked": j["booked"],
                                      "totalOdds": j["totalOdds"],
                                      **({"booked_at_utc":
                                          j["booked_at_utc"]}
                                         if j.get("booked_at_utc")
                                         else {}),
                                      "verified": bool(_proof),
                                      # D-21: re-derive from the journaled
                                      # booked odds (old journals carry no
                                      # display_name) so the code still
                                      # merges under its achieved name.
                                      "display_name": _display_name_for(
                                          name, j.get("totalOdds")),
                                      "booked_legs": prev_legs,
                                      "unmatched": prev_unmatched,
                                      "error": None if _proof else _why,
                                      "note": "skipped: already journaled "
                                              f"{j['code']}"
                                              + ("; identity proof"
                                                 if _proof else
                                                 "; identity unproven")}
                print(f"{name}: SKIPPED (already journaled {j['code']})")
                return
            log["slips"][name] = {"code": j["code"],
                                  "generation_id":
                                      j.get("generation_id"),
                                  "_preserve_generation": True,
                                  "loadUrl": booking_links.load_url(
                                      j["code"], j.get("loadUrl")),
                                  "requested": len(legs), "booked": j["booked"],
                                  "totalOdds": j["totalOdds"],
                                  **({"booked_at_utc":
                                      j["booked_at_utc"]}
                                     if j.get("booked_at_utc")
                                     else {}),
                                  # D-21: re-derive from the journaled
                                  # booked odds (old journals carry no
                                  # display_name) so the code still
                                  # merges under its achieved name.
                                  "display_name": _display_name_for(
                                      name, j.get("totalOdds")),
                                  "booked_legs": [],
                                  "unmatched": [],
                                  "verified": False,
                                  "error": _why}
            print(f"{name}: SKIPPED (already journaled {j['code']})")
            return
        sels, unmatched, kept_legs = [], [], []
        for x in legs:
            # NE25: resolve by leg identity (eventId + market triple),
            # not eventId alone — a fixture in three_odds (Over 1.5
            # line) and another slip (selected pick) has two bindings.
            sel, reason, _ = bound[_leg_key(x)]
            if sel is not None:
                # Sanity fences at the bound price (Option A,
                # 17 Dec 2026): coherence quarantine, Lottery
                # fence, bind drift. A failing leg drops with
                # the reason recorded; this legacy booker has
                # no backfill, so the slip ships short. A missing
                # leg_parity module fails closed: the leg drops
                # with the reason recorded, never books unfenced.
                if _parity_mod is None or _contract_mod is None:
                    _fence = "gate_unavailable"
                    _drift = _an = None
                    _bo = sel.get("odds")
                else:
                    _cat = _parity_mod.normalize_category(
                        "singles_basket" if name.startswith(
                            "singles_basket_") else name)
                    _fence = _reprice_reason(
                        _cat, x, float(sel["odds"]))
                    _drift, _an, _bo = _parity_mod.bind_drift(
                        x, float(sel["odds"]))
                if _fence is not None:
                    unmatched.append({
                        "eventId": x["eventId"],
                        "match": f"{x['home']} v {x['away']}",
                        "market": x.get("market"),
                        "outcome": x.get("outcome"),
                        "market_id": x.get("market_id"),
                        "specifier": x.get("specifier"),
                        "reason": _fence, "stage": "bind",
                        "analysed_odds": _an, "bound_odds": _bo,
                        "drift_pct": (round(_drift * 100.0, 1)
                                      if _drift is not None
                                      else None),
                        "analysed_kickoff_wat":
                            x.get("kickoff_wat")})
                    continue
            if sel is None:
                unmatched.append({
                    "eventId": x["eventId"],
                    "match": f"{x['home']} v {x['away']}",
                    "market": x.get("market"),
                    "outcome": x.get("outcome"),
                    "market_id": x.get("market_id"),
                    "specifier": x.get("specifier"),
                    "reason": reason, "stage": "bind",
                    "analysed_kickoff_wat": x.get("kickoff_wat"),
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
                kept_legs.append(x)
        if not sels:
            # F-245: a slip whose every leg vanished at booking is a
            # faithful drop, not a booking failure: the legs are recorded
            # in unmatched with their allowed reasons, no code is created
            # (a code with zero legs is never created), and no "error"
            # is set — the checklist's book-verify exempts exactly this
            # shape.
            log["slips"][name] = {"code": None, "requested": len(legs),
                                  "booked": 0, "totalOdds": None,
                                  "display_name": _display_name_for(name, None),
                                  "booked_legs": [],
                                  "unmatched": unmatched,
                                  "error": None,
                                  "note": "no picks could be mapped — "
                                          "slip dropped, no code"}
            print(f"{name}: NO CODE (0/{len(legs)} bound)")
            return
        if _shadow_ok:
            try:
                _by_id = {v["eventId"]: v for v in vs}
                _shadow.assert_no_shadow_in_slips(
                    {"slips": [{"name": name, "legs": legs}]}, _by_id)
            except _shadow.ShadowLegInSlipError as _e:
                log["slips"][name] = {"code": None, "requested": len(legs),
                                      "booked": 0, "totalOdds": None,
                                      "display_name": _display_name_for(name, None),
                                      "unmatched": unmatched,
                                      "error": f"SHADOW_GUARD: {_e}"}
                print(f"{name}: REFUSED — shadow leg in slip ({_e})")
                return
        kept = [s for s in sels if kickoff_recheck(s)]
        for s in sels:
            if s not in kept:
                unmatched.append({
                    "eventId": s["eventId"], "match": s["_match"],
                    "market": s.get("_market"),
                    "outcome": s.get("_outcome"),
                    "market_id": s.get("marketId"),
                    "specifier": s.get("specifier"),
                    "reason": "kickoff_too_close", "stage": "mint",
                    "analysed_kickoff_wat": s.get("_kickoff_wat"),
                    "live_estimate_start_time": None,
                    "live_estimate_start_time_ms": None,
                    "not_offered_rechecked": False,
                    "minutes_to_kickoff": None,
                    "kickoff_buffer_min": KICKOFF_BUFFER_MIN,
                    "match_status": None,
                    "not_offered_first_reason": None})
        kept_legs = [x for x, s in zip(kept_legs, sels)
                     if s in kept]
        sels = kept
        if not sels:
            log["slips"][name] = {"code": None, "requested": len(legs),
                                  "booked": 0, "totalOdds": None,
                                  "display_name": _display_name_for(name, None),
                                  "booked_legs": [],
                                  "unmatched": unmatched, "error": None,
                                  "note": "kickoff buffer at mint — no code"}
            return
        # Q12 hard assertion on the exact mint composition:
        # shorten to contract-clean legs, record drops, assert.
        _cat = ("singles_basket" if name.startswith(
            "singles_basket_") else name)
        _clean, _exclusions = _require_contract() \
            .enforce_slip_contract(_cat, kept_legs, pool=[])
        if _exclusions:
            _clean_ids = {id(l) for l in _clean}
            for _x, _s in zip(kept_legs, sels):
                if id(_x) not in _clean_ids:
                    unmatched.append({
                        "eventId": _x.get("eventId"),
                        "match": f"{_x.get('home')} v "
                                 f"{_x.get('away')}",
                        "market": _x.get("market"),
                        "outcome": _x.get("outcome"),
                        "reason": "slip_contract:%s" % next(
                            (e["reason"] for e in _exclusions
                             if str(e.get("eventId"))
                             == str(_x.get("eventId"))),
                            "excluded"),
                        "stage": "mint"})
            sels = [_s for _x, _s in zip(kept_legs, sels)
                    if id(_x) in _clean_ids]
            kept_legs = _clean
            if not sels:
                log["slips"][name] = {
                    "code": None, "requested": len(legs),
                    "booked": 0, "totalOdds": None,
                    "display_name": _display_name_for(name, None),
                    "booked_legs": [], "unmatched": unmatched,
                    "error": None,
                    "note": "slip contract excluded every leg; "
                            "no code, never padded"}
                return
        _require_contract().assert_slip_contract(_cat, kept_legs)
        # Cancelled-code tombstone (lane727 c6): judged on the
        # exact bound leg set that would mint, before the post,
        # force included. Earlier slips in this run may already
        # have minted; that multi-slip limit is named in the
        # merge record, and the refusal stops every later slip
        # and the end-of-run writes.
        _tomb = booking_journal.tombstone_match(
            journal, _cat, generation_id,
            booking_journal.leg_set_hash(sels, category=_cat),
            recorded_code=(_j or {}).get("code")
            if _jkey is not None else None)
        if _tomb is not None:
            print(booking_journal.tombstone_refusal(
                _tomb, _cat, generation_id))
            raise SystemExit(2)
        try:
            code_info, resp = create_code(sels)
        except Exception as e:
            if str(e).startswith("AMBIGUITY"):
                journal["slips"][name] = {
                    "status": "ambiguous", "code": None,
                    "booked": 0, "totalOdds": None,
                    "requested": len(legs), "error": str(e),
                    "verified": False}
                atomic_write_json(JOURNAL, journal)
            log["slips"][name] = {"code": None, "requested": len(legs),
                                  "booked": len(sels), "totalOdds": None,
                                  "display_name": _display_name_for(name, None),
                                  "unmatched": unmatched,
                                  "error": f"{type(e).__name__}: {e}"}
            print(f"{name}: E3 FAILED ({type(e).__name__})")
            return
        if code_info is None:
            log["slips"][name] = {"code": None, "requested": len(legs),
                                  "booked": len(sels), "totalOdds": None,
                                  "display_name": _display_name_for(name, None),
                                  "unmatched": unmatched,
                                  "error": booking_journal.safe_response_label(resp)}
            print(f"{name}: E3 FAILED bizCode="
                  f"{booking_journal.safe_biz_code_label(resp)}")
            return
        total = 1.0
        for s in sels:
            total *= s["odds"]
        total = round(total, 2)
        # D-21: the delivered product is the BOOKED slip — its name
        # is re-evaluated from these booked odds.
        disp_name = _display_name_for(name, total)
        # F-251: journal by DISPLAY name (the spelling the API booker
        # uses — slips.json "name" is the display name), so a slip
        # booked by either booker is journal-skipped by the other.
        # Singles codes (top10_01, ...) have no display name and keep
        # their own name as the key. The D-77 canonical guard above
        # still matches either form, so old internal-keyed journals
        # are skipped correctly too.
        jkey = display.get(name, name)
        _cat = ("singles_basket" if name.startswith(
            "singles_basket_") else name)
        _issued = journal_code(
            jkey, code_info, len(sels), total, disp_name,
            category=_cat,
            booked_legs=[{"eventId": s["eventId"],
                          "bound_market": s["_market"],
                          "bound_specifier": s["specifier"],
                          "bound_outcome": s["_outcome"],
                          "bound_odds": s["odds"]} for s in sels])
        _idx = _require_contract()._singles_index_of(name) \
            if _cat == "singles_basket" else None
        log["slips"][name] = {
            "booked_at_utc": _issued,
            "code": code_info["code"], "loadUrl": code_info["loadUrl"],
            "category": _cat,
            "slip_id": _require_contract().stable_slip_id(
                _cat, _idx),
            "p_category": _require_contract().p_category_for(_cat),
            "requested": len(legs), "booked": len(sels),
            "ticket_legs": code_info["ticket_legs"],
            "totalOdds": total,
            "display_name": disp_name,
            "booked_legs": [{"eventId": s["eventId"], "match": s["_match"],
                             "bound_market": s["_market"],
                             "bound_outcome": s["_outcome"],
                             "bound_odds": s["odds"],
                             # F-251: record the bound ids on every booked
                             # leg, mirroring book_slips_api.py — without
                             # bound_market_id / bound_specifier /
                             # bound_outcome_id the checklist's C9 triple
                             # check cannot verify the leg against the
                             # slip. This booker has no re-price context,
                             # so reprice is None.
                             "bound_market_id": s["marketId"],
                             "bound_specifier": s["specifier"],
                             "bound_outcome_id": s["outcomeId"],
                             "analysed_odds": s["_analysed_odds"],
                             "confidence": s.get("_confidence"),
                             "drift_flag": s.get("_drift_flag"),
                             "reprice": None}
                            for s in sels],
            "unmatched": unmatched, "error": None}
        print(f"{name}: {code_info['code']} {len(sels)}/{len(legs)} legs "
              f"total {total} (ticket {code_info['ticket_legs']})")

    # Booking order is build order: Three Odds first, Lottery
    # second, other core next, optional after core. Singles are
    # deferred to the end (as in the original script) and booked one leg
    # at a time. never_rebook categories are logged from
    # early_codes.json and never re-booked.
    # Phase 4 (10 Dec 2026): a category the builder did not build
    # (top_5 while the Phase 4 flag is OFF) has no legs in cats — leave
    # it out of the booking order instead of KeyErroring on cats[name]
    # below. The booking loop then books exactly the slips built.
    _build_order = ((cfg.get("global") or {}).get("build_order")
                    or [c["name"] for c in cfg["categories"]])
    order = [name for name in _build_order
             if name in cats
             and name not in slip_builder.singles_categories(cfg)]
    for name in order:
        if name in never_rebook:
            # 4 Dec 2026 fix (Conflict A): early_codes.json records the
            # category as its DISPLAY name ("Overnight"), not
            # "all_early" — the old lookup always returned None and
            # the run FATAL-aborted whenever the pool was non-empty
            # (it is: 4 legs — the builder has no kickoff filter).
            # Look up by display name, then internal name, then the
            # legacy "all_early" key.
            e = (early_by_cat.get(display.get(name))
                 or early_by_cat.get(name)
                 or early_by_cat.get("all_early"))
            # NE14: when the Overnight pool is empty (today: the 6 early
            # fixtures have kicked off), the slip is SKIPPED, not booked
            # and not re-coded — the delivered Overnight code stands.
            # The standing code is recorded in the log so the regen
            # report still shows it; the journal gains no new entry.
            # This must not abort the run.
            if not cats[name]:
                log["slips"][name] = {
                    "code": (e or {}).get("code"),
                    "loadUrl": (booking_links.load_url(
                        e["code"], e.get("loadUrl"))
                     if e and e.get("code") else None),
                    "requested": 0, "booked": 0, "totalOdds": None,
                    **({"booked_at_utc": e["booked_at_utc"]}
                       if (e or {}).get("booked_at_utc") else {}),
                    "display_name": _display_name_for(name, None),
                    "booked_legs": [], "unmatched": [],
                    "error": "skipped: pool empty — early fixtures kicked "
                             "off; delivered Overnight code stands, "
                             "not re-booked"}
                print(f"{name}: SKIPPED (pool empty — early fixtures "
                      f"kicked off; delivered code "
                      f"{(e or {}).get('code') or 'unknown'} stands)")
                continue
            if not e or not e.get("code"):
                raise SystemExit(
                    "FATAL: a slip is marked never_rebook but "
                    "early_codes.json has no booked code for category "
                    f"{display.get(name) or name!r} (tried display name, "
                    "internal name, 'all_early') — refusing to guess "
                    "a code")
            # F-244: copy the early pass's booked legs (bound market /
            # specifier / outcome / odds) into the entry — an
            # already-booked slip with booked_legs [] leaves the shortfall
            # unaccounted (slip-merge FAIL) and the totals unrecomputable
            # (book-verify FAIL). No "error": the booking is faithful, it
            # was simply made earlier. When no early booking record
            # exists, keep the error shape so the checklist fails
            # honestly. (On a re-run the merge keeps the existing
            # early-pass record verbatim anyway; this is the fresh-run
            # shape.)
            eb = (early_booking_by_cat.get(display.get(name))
                  or early_booking_by_cat.get(name)
                  or early_booking_by_cat.get("all_early"))
            _stamp = (stamp_for_code(eb, e.get("code"))
                      or stamp_for_code(e, e.get("code")))
            eb_legs = (eb or {}).get("booked_legs") or []
            eb_unmatched = (eb or {}).get("unmatched") or []
            if eb_legs:
                # F-259: for a carried slip, requested is the legs of
                # the slip actually booked (the early code's legs), not
                # the legs of the rebuilt slip handed in — otherwise
                # requested != booked and book-verify's shortfall line
                # fails.
                log["slips"][name] = {"code": e["code"],
                                      "loadUrl": booking_links.load_url(
                                          e["code"], e.get("loadUrl")),
                                      "requested": len(eb_legs),
                                      "booked": len(eb_legs),
                                      "totalOdds": e.get("combined_odds"),
                                      **({"booked_at_utc": _stamp}
                                         if _stamp else {}),
                                      "display_name": _display_name_for(
                                          name, e.get("combined_odds")),
                                      "booked_legs": eb_legs,
                                      "unmatched": eb_unmatched,
                                      "verified": False,
                                      "error": "early code identity "
                                               "unproven in legacy "
                                               "booker; reload proof "
                                               "required",
                                      "note": "already booked by early pass — not re-booked"}
            else:
                log["slips"][name] = {"code": e["code"],
                                      "loadUrl": booking_links.load_url(
                                          e["code"], e.get("loadUrl")),
                                      "requested": codes_leg_count(e) or len(cats[name]),
                                      "booked": codes_leg_count(e) or len(cats[name]),
                                      "totalOdds": e.get("combined_odds"),
                                      **({"booked_at_utc": _stamp}
                                         if _stamp else {}),
                                      "display_name": _display_name_for(
                                          name, e.get("combined_odds")),
                                      "booked_legs": [], "unmatched": [],
                                      "error": "already booked by early pass — not re-booked"}
            print(f"{name}: {e['code']} (early pass, not re-booked)")
            continue
        book_slip(name, cats[name])
        time.sleep(0.5)
    singles_name = slip_builder.singles_categories(cfg)
    singles_label = singles_name[0] if singles_name else None
    for i, x in enumerate(top10, 1):
        book_slip(f"{singles_label}_{i:02d}", [x])
        time.sleep(0.5)

    # 4 Dec 2026 fix (Conflict B): MERGE with the existing booking
    # file instead of writing a fresh one — the delivered Overnight
    # entry (code ZU18G8, 4 booked @1.89, with its booked legs) stays
    # verbatim and the 9 morning slips are added. Likewise codes.json
    # preserves the existing Overnight entry and "slips" array.
    slip_builder.canonicalise_identical_code_claims(
        list(log["slips"].items()), leg_key=_booked_leg_key)
    merged_log, booking_path, had_booking = merge_booking_log(
        log, DATE, OUT_DIR, RUN, never_rebook,
        internal_by_name=internal_by_name)
    # Manifest failure must never strand a completed booking:
    # booking and codes writes still land, failure recorded in
    # both and the run exits loud. Contract presence was checked
    # before any booking call above.
    _manifest_error = None
    try:
        _manifest = booking_manifest_for_log(
            merged_log, date=DATE, booker="book_main_slips.py")
        if not _require_contract().verify_manifest(_manifest):
            raise RuntimeError(
                "booking manifest hash does not verify")
    except Exception as _exc:  # noqa: BLE001 - recorded below
        _manifest = None
        _manifest_error = "%s: %s" % (type(_exc).__name__, _exc)
        print("FATAL: booking manifest failed (%s); codes "
              "still written, manifest missing" % _manifest_error)
    merged_log["booking_manifest"] = _manifest
    if _manifest_error:
        merged_log["booking_manifest_error"] = _manifest_error
    atomic_write_json(booking_path, merged_log)
    # codes.json in display-name map form (what build_report.py reads).
    codes, codes_path, had_codes = merge_codes_doc(
        log, order, display, early_codes, singles_label, top10,
        DATE, OUT_DIR, RUN, never_rebook)
    codes["booking_manifest"] = _manifest
    if _manifest_error:
        codes["booking_manifest_error"] = _manifest_error
    atomic_write_json(codes_path, codes)
    print(f"wrote {os.path.basename(booking_path)} "
          f"({'merged with existing Overnight entry' if had_booking else 'fresh'}) "
          f"and codes.json "
          f"({'merged with existing file' if had_codes else 'fresh'}): "
          f"{sorted(merged_log['slips'])}")
    if _manifest_error:
        print("FATAL: booking completed and codes.json written, "
              "but the booking manifest failed: %s"
              % _manifest_error)
        return 1
    return 0


def main():
    """Run the booker, then restore the shared slip_builder state.

    _main pins the run-folder honesty-fallback context by setting
    slip_builder._HONESTY_AVAILABLE False and swapping the
    edge_winsorized ranker to plain edge. In a one-shot process
    that pin is the point. In a long-lived process (the test
    suite, any importer) it leaked: every later slip build in
    the same process ranked by plain edge and recorded honesty
    unavailable, whatever its own context (20 Dec 2026 suite
    investigation: test_booking_driver left the ranker swapped
    for the rest of its shard). Restore both on every exit,
    including SystemExit, so the pin scopes to this run only.
    Booking behaviour inside the run is unchanged.
    """
    honesty = slip_builder._HONESTY_AVAILABLE
    ranker = slip_builder.RANKERS.get("edge_winsorized")
    try:
        return _main()
    finally:
        slip_builder._HONESTY_AVAILABLE = honesty
        if ranker is None:
            slip_builder.RANKERS.pop("edge_winsorized", None)
        else:
            slip_builder.RANKERS["edge_winsorized"] = ranker


if __name__ == "__main__":
    raise SystemExit(main())
