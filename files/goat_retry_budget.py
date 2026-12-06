#!/usr/bin/env python3
"""Single documented 19411 retry budget for the G.O.A.T. pipeline (F-robustness, 3a).

PROBLEM (5 Dec 2026): every SportyBet fetch path hardcoded its own retry
numbers, so the same rate-limit (bizCode 19411 inside an HTTP 200 body) was
handled five different ways and two paths handled it not at all:

  path                 max tries   19411 backoff          source (pre-fix)
  -------------------  ----------  ---------------------  ---------------------------
  bulk_acquire         5 + up to 5 60,120,180,240,300      acquire.py curl_get_json
  listing_sweep        5           1,2,4,8 (NO bizCode    sweep.py curl_get
                                   check at all)
  closing_sweep        2           5s once                closing_odds.py fetch_event
  repair               5           120,240,360,480        repair_s4.py fetch_one
  livecheck            3           2,8 (BACKOFFS 2,8,30)  livescore_common.py
  booking_bind         6 (5 retry) 120,240,360,480,600     book_main_slips.py bind_live
  feeling_lucky        2 (1 retry) 180s once              book_feeling_lucky.py

UNIFICATION (this module is the single source of truth):
  * ONE bizCode gate: biz_code_of / is_rate_limited / is_good_response.
    A 19411 body is never data, never cached as data, on any path.
  * ONE canonical ladder: backoff_19411(attempt) = 120 * attempt seconds
    (120, 240, 360, 480, 600). The F-198 booker and repair_s4 already agree
    on these exact rungs; this module just names them once.
  * TWO documented exceptions, each with its reason (not silent drift):
      - bulk_acquire uses base 60 (60,120,180,240,300): the bulk path
        fires ~720 calls, and slice-E evidence cleared all 9 flares with a
        10s cooldown + 6s pacing, so 60s is conservative against the
        evidence while far cheaper than 120s (acquire.py Fix-1 comment).
      - closing_sweep uses (2, 8) with max 3 attempts and a 240s global
        deadline: the sweep lives inside a 300s tick window, so a 120s
        ladder cannot fit (see CLOSING_SWEEP below). The window forces the
        truncation; the deadline, not the ladder, is the budget.
  * booking_bind and feeling_lucky are RECORDED here but NOT changed: their
    numbers are pinned by tests (test_book_main_slips_pace.py) and by the
    live booking path. A profile listed here is a statement of what the
    path does, so the next reader does not re-invent a sixth ladder.

LANDING: copy this file alongside every module that imports it
(goal-dir files/ for closing_odds.py; the run folder for repair_s4.py /
acquire.py). Every importer uses a defensive import (try/except
ImportError with inline fallback constants equal to the values below),
so a missing copy degrades to the same numbers instead of breaking the
sweep/repair at import time.
"""

RATE_LIMIT_BIZCODE = 19411
OK_BIZCODE = 10000

# Canonical 19411 ladder base (seconds). backoff_19411(attempt) = base * attempt.
BACKOFF_19411_BASE_S = 120
# Bulk-acquire exception base (see module docstring).
BACKOFF_19411_BULK_BASE_S = 60
# Closing-sweep exception: short ladder forced by the 300s tick window.
CLOSING_BACKOFF_S = (2.0, 8.0)
CLOSING_MAX_ATTEMPTS = 3
# Closing sweep global fetch deadline: the tick is 300s; 240s of fetching
# leaves 60s for the write + next-tick handover. The sweep NEVER exceeds
# this, however many fixtures are due.
CLOSING_SWEEP_BUDGET_S = 240.0
CLOSING_SWEEP_WINDOW_S = 300.0
# Stage-1 / booker pacing between SportyBet event calls (F-206 + F-198).
ACQUIRE_PACE_S = 2.0


def backoff_19411(attempt, base_s=BACKOFF_19411_BASE_S):
    """Escalating 19411 backoff after attempt N (1-based): base * N.

    attempt=1 -> 120s, 2 -> 240s, 3 -> 360s, 4 -> 480s, 5 -> 600s.
    Matches book_main_slips.py bind_live (120 * (attempt + 1) over
    0-based attempts) and repair_s4.py BACKOFF_19411 exactly.
    """
    return base_s * attempt


def biz_code_of(doc):
    """bizCode from a SportyBet response body, or None if absent/unparseable."""
    if not isinstance(doc, dict):
        return None
    biz = doc.get("bizCode")
    try:
        return int(biz)
    except (TypeError, ValueError):
        return None


def is_rate_limited(doc):
    """True when the body is a SportyBet rate-limit rejection (bizCode 19411)."""
    return biz_code_of(doc) == RATE_LIMIT_BIZCODE


def is_good_response(doc, require_data=True):
    """True only for a usable SportyBet success body.

    bizCode must be 10000 (or absent, for legacy cache files without the
    key) AND, when require_data is True, `data` must be a dict. A 19411
    body, any other non-10000 bizCode, and a 10000 body with no `data`
    dict are all NOT good responses — never cached, never returned as data.
    """
    if not isinstance(doc, dict):
        return False
    biz = biz_code_of(doc)
    if biz is not None and biz != OK_BIZCODE:
        return False
    if require_data and not isinstance(doc.get("data"), dict):
        return False
    return True


# ---------------------------------------------------------------- profiles
# One row per fetch path. max_attempts = TOTAL tries including the first.
# backoff_s = sleeps after attempts 1..n-1 (tuple, or ("ladder", base) for
# the canonical backoff_19411 ladder). worst_case_s is computed by
# worst_case_seconds() below from per-call timeout + sleeps.
PROFILES = {
    "bulk_acquire": {
        "max_attempts": 5, "rate_limit_retries": 5,
        "retries_consume_attempt": False,
        "backoff_s": ("ladder", BACKOFF_19411_BULK_BASE_S),
        "transport_backoff_s": (1.0, 2.0, 4.0, 8.0),
        "pace_s": ACQUIRE_PACE_S, "per_call_timeout_s": 30,
        "source": "acquire.py curl_get_json",
        "notes": "720-call bulk path. 19411 retries do NOT consume a transport "
                 "attempt (a 19411 is a successful HTTP round-trip). Pacing "
                 "(2.0s) is what stops the next 19411 storm; the ladder only "
                 "cleans up the stragglers.",
    },
    "listing_sweep": {
        "max_attempts": 5, "rate_limit_retries": 4,
        "retries_consume_attempt": True,
        "backoff_s": ("ladder", BACKOFF_19411_BASE_S),
        "transport_backoff_s": (1.0, 2.0, 4.0, 8.0),
        "pace_s": 0.0, "per_call_timeout_s": 30,
        "source": "sweep.py curl_get",
        "notes": "12 listing pages, once a day. Pre-fix: NO bizCode check — a "
                 "19411 page parsed as valid JSON and was cached as an empty "
                 "page (0 events, silent fixture loss). Now gated like every "
                 "other path.",
    },
    "closing_sweep": {
        "max_attempts": CLOSING_MAX_ATTEMPTS, "rate_limit_retries": 2,
        "retries_consume_attempt": True,
        "backoff_s": CLOSING_BACKOFF_S,
        "transport_backoff_s": (2.0,),
        "pace_s": 0.0, "per_call_timeout_s": 25,
        "deadline_s": CLOSING_SWEEP_BUDGET_S, "window_s": CLOSING_SWEEP_WINDOW_S,
        "source": "closing_odds.py fetch_event / capture_due",
        "notes": "5-min tick, 300s window. Short (2, 8) ladder + 240s global "
                 "deadline: the deadline, not the ladder, bounds the sweep. "
                 "A fixture that is still 19411-gated at the deadline is "
                 "retried on the NEXT tick while still in its window.",
    },
    "repair": {
        "max_attempts": 5, "rate_limit_retries": 4,
        "retries_consume_attempt": True,
        "backoff_s": (120.0, 240.0, 360.0, 480.0),
        "transport_backoff_s": (5.0,),
        "pace_s": ACQUIRE_PACE_S, "per_call_timeout_s": 30,
        "source": "repair_s4.py fetch_one",
        "notes": "One-off repair of poisoned cache files. Canonical ladder "
                 "(120 x attempt). Writes the cache ONLY on a verified-good "
                 "response; never writes a 19411 body.",
    },
    "livecheck": {
        "max_attempts": 3, "rate_limit_retries": 2,
        "retries_consume_attempt": True,
        "backoff_s": (2.0, 8.0, 30.0),
        "transport_backoff_s": (2.0, 8.0),
        "pace_s": 0.0, "per_call_timeout_s": 15,
        "timeout_retry_after_s": 8.0,
        "source": "livescore_common.py fetch_sportybet_event",
        "notes": "Read-only re-check path. Effective 19411 ladder is (2, 8) "
                 "(3rd rung unreachable: 3 attempts = 2 sleeps). Same short "
                 "ladder as closing_sweep, for the same reason: a re-check "
                 "must not stall the caller.",
    },
    "booking_bind": {
        "max_attempts": 6, "rate_limit_retries": 5,
        "retries_consume_attempt": True,
        "backoff_s": ("ladder", BACKOFF_19411_BASE_S),
        "transport_backoff_s": (),
        "pace_s": ACQUIRE_PACE_S, "per_call_timeout_s": 30,
        "source": "book_main_slips.py bind_live (F-198)",
        "notes": "RECORDED, NOT CHANGED. Pinned by tests/test_book_main_slips_pace.py "
                 "(BIND_19411_MAX_RETRIES=5, BIND_19411_BASE_BACKOFF_S=120). "
                 "Booking can afford the long ladder: a leg is worth minutes.",
    },
    "feeling_lucky": {
        "max_attempts": 2, "rate_limit_retries": 1,
        "retries_consume_attempt": True,
        "backoff_s": (180.0,),
        "transport_backoff_s": (),
        "pace_s": 0.0, "per_call_timeout_s": 30,
        "source": "book_feeling_lucky.py (RATE_LIMIT_WAIT_S=180)",
        "notes": "RECORDED, NOT CHANGED. One retry after 180s on E3 create-code "
                 "19411. Single-slip path; the long single wait fits its shape.",
    },
}


def _ladder_sleeps(backoff_s, max_attempts):
    """Concrete sleep tuple for a profile's backoff_s spec.

    Only max_attempts-1 sleeps can ever happen (no sleep after the last
    attempt), so a plain tuple is truncated to that length — e.g.
    livecheck's (2, 8, 30) is effectively (2, 8) at 3 attempts.
    """
    if isinstance(backoff_s, tuple) and len(backoff_s) == 2 \
            and backoff_s[0] == "ladder":
        return tuple(backoff_s[1] * i for i in range(1, max_attempts))
    return tuple(backoff_s)[:max_attempts - 1]


def worst_case_seconds(profile_name):
    """Worst-case wall time (seconds) for ONE fixture/call under a profile.

    Assumes every call burns its full per-call timeout and every sleep is
    taken. Whether 19411 retries consume a transport attempt differs per
    path (see PROFILES "retries_consume_attempt"): bulk_acquire's do NOT
    (acquire.py does attempt -= 1 on a 19411), so its worst case is 10
    calls; every other path's retries consume attempts. For closing_sweep
    the deadline caps the real worst case at 240s (the ladder sum below
    is the per-event figure, not the sweep total).
    """
    p = PROFILES[profile_name]
    n = p["max_attempts"]
    r = p.get("rate_limit_retries", n - 1)
    if p.get("retries_consume_attempt", True):
        max_calls = n
        sleeps_19411 = sum(_ladder_sleeps(p["backoff_s"], n))
    else:
        max_calls = n + r
        base = p["backoff_s"][1] if isinstance(p["backoff_s"], tuple) \
            and len(p["backoff_s"]) == 2 and p["backoff_s"][0] == "ladder" \
            else None
        sleeps_19411 = sum(base * i for i in range(1, r + 1)) \
            if base is not None else sum(tuple(p["backoff_s"])[:r])
    sleeps_transport = sum(p.get("transport_backoff_s", ()))
    timeouts = max_calls * p["per_call_timeout_s"]
    total = timeouts + sleeps_19411 + sleeps_transport
    if profile_name == "closing_sweep":
        # The global deadline overrides the per-event sum for the sweep.
        return min(total, p["deadline_s"])
    return total


if __name__ == "__main__":
    for name in PROFILES:
        p = PROFILES[name]
        print(f"{name:15s} attempts={p['max_attempts']} "
              f"backoff={_ladder_sleeps(p['backoff_s'], p['max_attempts'])} "
              f"pace={p['pace_s']}s worst_case~{worst_case_seconds(name):.0f}s "
              f"[{p['source']}]")
