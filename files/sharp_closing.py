#!/usr/bin/env python3
"""OPTIONAL sharp-closing tier for CLV (ORACLE import item 5a, enhancement).

VERIFIED LIVE 1 Dec 2026: OddsPapi DOES cover Pinnacle closing
("Pinnacle Sports", slug `pinnacle`, liveOdds true; 325 bookmakers).
The Odds API key is NOT needed -- it is fallback only and is not pursued.

PRIORITY ORDER (final, Peter's decision):
  1. Bookie's own close -- every fixture, always; the DEFAULT closing
     price (clv.py / closing_odds.py), used whenever no sharp tier is active.
  2. Pinnacle via OddsPapi HISTORY path (after settlement) -- top leagues,
     quota-free. The PRIMARY sharp path.
  3. Pinnacle via OddsPapi LIVE sampling (pre-kickoff only) -- at most 7
     fixtures/day within the 250/month quota.
  4. The Odds API key -- FALLBACK ONLY, activates only if Peter supplies
     a key later; nothing waits on it.

HISTORY PATH (primary sharp close):
  - Capture OddsPapi fixtureIds PRE-MATCH via /v4/fixtures with 3-day
    windows (from/to -- NOT a date param; single-day ranges return
    almost nothing). Soccer is sportId 10, NOT 1 as the stale connector
    doc says.
  - After settlement, pull /v4/historical-odds?bookmakers=pinnacle per
    fixture. This endpoint is QUOTA-FREE (rate-limited 1 call/5s) and
    returns full timestamped Pinnacle history. Only works on settled
    fixtures (statusId=2) -- pre-kickoff use is impossible.
  - Closing = the last market-101 (1X2) price with createdAt STRICTLY
    before Bookie's kickoff time. Use Bookie's kickoff, because
    OddsPapi's own startTime is unreliable (showed midnight UTC). The
    history spans pre-match AND in-play, so the strict-before-kickoff
    filter is load-bearing.
  - PAYLOAD WARNING: history responses are heavy (~12.5 MB per bookmaker
    per fixture; live boards up to ~63 MB). The parsers below STREAM
    (_ChunkReader reads in 64 KB chunks and discards consumed bytes);
    a whole board is never held in memory. The parsers were rewritten
    for the REAL nested response shapes (E2, verified live 1 Dec 2026):
    fixtures carry participant1Name/participant2Name + fixtureId;
    history is bookmakers.pinnacle.markets."101".outcomes."101"|"102"|
    "103".players."0" = lists of {createdAt, price, active}; the live
    board carries the same path with ONE point object per outcome.

LIVE PATH (sampling only):
  - /v4/odds has NO history -- only the current price + per-outcome
    changedAt. One quota call per fixture; at 250/month that is ~7
    fixtures/day with headroom. NEVER build 180-fixtures/day live
    polling (5,400/month -- impossible). SharpQuotaTracker enforces the
    daily budget (refuses the 8th fixture when the budget is 7).

QUOTA MATH (December 2026, reconciled 1 Dec ~22:30 WAT): 13 of 250
used (8 Pinnacle-verification calls + 4 E2 calls + 1 OD20 call), 237
left. Every OddsPapi call is guarded and counted by the transports
themselves (fetch_via_helper / open_stream_via_helper, F-287): the
quota check runs BEFORE the helper is invoked and the call is recorded
on the CallCounter exactly once AFTER it is made. A caller that passes
no counter gets no call at all — the transport refuses loudly — so the
December 2026 exhaustion (~232 unbudgeted, unrecorded calls from
live-sampling settled picks with no counter) cannot recur. The old
December-8 seed is stale and must never be asserted. The history
path consumes quota ONLY on fixture discovery (~10-30 calls/month
for 3-day windows), so full-board sharp closing after settlement is
feasible within quota.

COVERAGE (measured 1 Dec 2026, E2): Pinnacle coverage of minor
leagues is NOT absent -- Arnett Gardens v Chapelton Maroons (Jamaica
Premier League) has a full Pinnacle market-101 history, and 70.6% of
all settled fixtures (60/85) have a Pinnacle close. Bookie's own
close remains the universal default; where Pinnacle has no price the
code degrades to the Bookie close with sharp_clv not_available +
reason -- never invented.

SECURITY: NEVER call /v4/account and NEVER log its raw output -- it
returns the API key in its response body. No function in this module
touches /v4/account. Keys are passed in (config dict or env names),
NEVER hard-coded and NEVER written into any file.

The tier is CONFIG-DRIVEN and INERT WITHOUT A KEY: with no key
configured the whole keyless pipeline works exactly as briefed. The
OddsPapi branch is additionally gated on pinnacle_confirmed: true
(the live verification confirmed coverage; the flag is the switch the
coordinator sets when wiring it in).

PRODUCTION HTTP PATH (build review H3, 1 Dec 2026): the OddsPapi key is
vaulted (custom.oddspapi) and is NEVER a value in this code, in a file,
or in a log. Production calls go through the connector helper CLI
(oddspapi.py), which resolves the credential itself via a surrogate URL
and prints the JSON response; see fetch_via_helper / open_stream_via_helper
and production_sharp_config. The fetch functions take injectable callables
precisely so the production HTTP path and the stubbed path share the same
parsing/matching code (tests/test_item5_sharp_closing.py).
"""

import io
import json
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, quote, urlencode, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_clv as oclv
from call_counter import QuotaBaselineUnknownError, QuotaExceededError
from call_counter import _is_account_endpoint  # canonical spelling rules
from closing_odds import family_for_pick

# Env names the pipeline reads. The values are never logged, never written.
ENV_ODDS_API_KEY = "ODDS_API_KEY"
ENV_ODDSPAPI_KEY = "ODDSPAPI_KEY"

ODDS_API_BASE = "https://api.the-odds-api.com/v4/sports"
ODDSPAPI_BASE = "https://api.oddspapi.io"
# Soccer sportId is 10 (verified live); the stale connector doc says 1.
ODDSPAPI_SOCCER_SPORT_ID = 10
# Pinnacle 1X2 market id in the history feed. A STRING: the real
# responses key markets/outcomes by string ids "101"/"102"/"103".
PINNACLE_MARKET_1X2 = "101"
# History endpoint: quota-free, rate-limited to 1 call per 5 seconds.
HISTORY_RATE_LIMIT_SECONDS = 5.0
# Live sampling budget: 7 fixtures/day of the 250/month quota.
LIVE_SAMPLES_PER_DAY = 7
MONTHLY_QUOTA = 250
# January 2027 quota budget split (Batch F2): discovery is capped so it
# can never starve closing pulls, the December failure mode. Recorded in
# oddspapi_quota_budget.json beside this file; these constants mirror it.
QUOTA_BUDGET_MONTH = "2027-01"
DISCOVERY_BUDGET = 50
CLOSING_RESERVE = 200
# Quota already spent in December 2026 by the verification agent.
QUOTA_SPENT_DECEMBER = 8

ODDS_API_SPORT_KEYS = (
    "soccer_epl", "soccer_spain_la_liga", "soccer_germany_bundesliga",
    "soccer_italy_serie_a", "soccer_france_ligue_one",
    "soccer_uefa_champs_league", "soccer_uefa_europa_league",
)

QUALITY_TICK_LEVEL = "TICK_LEVEL"
QUALITY_KICKOFF_PROXY = "KICKOFF_PROXY"


# Production HTTP path (build review H3, 1 Dec 2026). The OddsPapi key is
# vaulted (custom.oddspapi) and is NEVER a value in this code. Production
# calls go through the connector helper CLI, which resolves the credential
# itself via a surrogate URL and prints the JSON response. A config with
# key_source "oddspapi_helper" (see production_sharp_config) means "route
# every OddsPapi call through the helper". The Odds API fallback still
# takes a key value (inert without one).
ODDSPAPI_HELPER = ("/home/hatch/workspace/custom-connectors/custom.oddspapi"
                   "/bin/oddspapi.py")


def _is_helper_mode(config):
    return bool(config) and config.get("key_source") == "oddspapi_helper"


def _with_key(url, config):
    """Append the apiKey param in key-value mode; in helper mode the URL
    is returned WITHOUT a key (the helper supplies the credential)."""
    if _is_helper_mode(config):
        return url
    return url + "&apiKey=" + quote(config["api_key"], safe="")


def _helper_args(url):
    """Split a sharp-closing OddsPapi URL into (endpoint, params) for the
    helper CLI. Any apiKey query param (a test key or a sentinel) is
    DROPPED -- the helper supplies the real credential itself. The URL
    itself is never logged (it may carry a key value in tests)."""
    parsed = urlparse(url)
    endpoint = parsed.path
    params = {}
    for key, value in parse_qsl(parsed.query):
        if key.lower() == "apikey":
            continue
        params[key] = value
    return endpoint, params


def _recordable_event_id(event_id):
    """event_id for the call log, or None when it is not a well-formed
    sr:match:<digits> id (the counter refuses anything else; a bad id
    must not break the call — the call is still counted)."""
    if isinstance(event_id, str) \
            and re.fullmatch(r"sr:match:\d+", event_id):
        return event_id
    return None


def _recordable_fixture_id(fixture_id):
    """fixture_id for the call log, or None when it is not a well-formed
    id<digits> id (same reasoning as _recordable_event_id)."""
    if isinstance(fixture_id, str) \
            and re.fullmatch(r"id\d+", fixture_id):
        return fixture_id
    return None


def _record_transport_call(counter, endpoint, status, event_id, fixture_id):
    """Record one transport call on the counter — exactly once per
    helper invocation. kind/quota_cost are derived from the endpoint
    by the counter (/v4/fixtures 1, /v4/odds 1, /v4/historical-odds 0,
    unknown /v4/* 1, fail-closed). A recording failure is loud but
    never loses the fetched doc: the call was already made."""
    try:
        counter.record("oddspapi", endpoint,
                       event_id=_recordable_event_id(event_id),
                       fixture_id=_recordable_fixture_id(fixture_id),
                       status=status)
    except Exception as exc:
        print("sharp_closing: could not record %s on the call counter "
              "(%s: %s) — the call was made but is uncounted; fix the "
              "counter, do not re-run the call"
              % (endpoint, type(exc).__name__, exc), file=sys.stderr)


def fetch_via_helper(url, helper=ODDSPAPI_HELPER, counter=None,
                     event_id=None, fixture_id=None):
    """Production fetch for OddsPapi URLs: shell out to the vaulted helper
    CLI, return the parsed JSON doc, or None on any failure. The key is
    never a value here and never appears in the diagnostic.

    H2 (security review 2 Dec 2026): /v4/account is refused HERE, at
    the transport boundary — not only in call_counter's accounting
    layer. The account endpoint returns the API key in its response
    body, so no caller may ever reach the helper with it, in any
    spelling (call_counter._is_account_endpoint semantics).

    F-287 (10 Dec 2026): this function and open_stream_via_helper are
    the ONLY code that invokes the helper CLI, and they are the ONE
    counting boundary for OddsPapi calls. Every call is guarded by
    the counter's quota check BEFORE it is made and recorded on the
    counter exactly once AFTER it is made (status ok / failed /
    timeout, from the helper's outcome). A caller that passes no
    counter gets NO call at all — the function refuses loudly and
    returns None — so an uncounted call can no longer happen (the
    December 2026 exhaustion was ~232 unbudgeted, unrecorded calls
    from call sites that never passed a counter). A quota refusal
    likewise makes no call and records nothing (the call never
    happened). A helper that fails to start (missing binary) never
    left the machine, so nothing is recorded for it; a timeout IS
    recorded (the call may have consumed quota server-side)."""
    endpoint, params = _helper_args(url)
    if _is_account_endpoint(endpoint):
        print("sharp_closing: fetch_via_helper: refusing /v4/account "
              "(returns the API key — never call it)", file=sys.stderr)
        return None
    if not endpoint.startswith("/v4/"):
        print("sharp_closing: fetch_via_helper: refusing non-/v4/ endpoint",
              file=sys.stderr)
        return None
    if counter is None:
        print("sharp_closing: fetch_via_helper: refusing %s — no "
              "CallCounter supplied; every OddsPapi call must be "
              "counted (F-287)" % endpoint, file=sys.stderr)
        return None
    if not os.path.exists(helper):
        # The helper script itself is missing: python would exit 2
        # ("can't open file") without any API call, so nothing is
        # recorded — a phantom record would inflate the quota.
        print("sharp_closing: fetch_via_helper: helper missing: %s"
              % helper, file=sys.stderr)
        return None
    try:
        counter.check_before_quota_call("oddspapi", endpoint)
    except (QuotaExceededError, QuotaBaselineUnknownError) as exc:
        print("sharp_closing: fetch_via_helper: quota refuses %s "
              "(%s: %s)" % (endpoint, type(exc).__name__, exc),
              file=sys.stderr)
        return None
    cmd = [sys.executable, helper, endpoint]
    cmd += ["%s=%s" % (k, v) for k, v in params.items()]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        _record_transport_call(counter, endpoint, "timeout",
                               event_id, fixture_id)
        print("sharp_closing: fetch_via_helper: helper timed out for %s"
              % endpoint, file=sys.stderr)
        return None
    except OSError as exc:
        # The helper binary could not even be started (missing path):
        # the call never left the machine, so nothing is recorded.
        print("sharp_closing: fetch_via_helper: helper failed to start "
              "(%s: %s)" % (type(exc).__name__, exc), file=sys.stderr)
        return None
    except Exception as exc:
        print("sharp_closing: fetch_via_helper: helper failed (%s: %s)"
              % (type(exc).__name__, exc), file=sys.stderr)
        return None
    if proc.returncode != 0:
        _record_transport_call(counter, endpoint, "failed",
                               event_id, fixture_id)
        print("sharp_closing: fetch_via_helper: helper exit %d for %s"
              % (proc.returncode, endpoint), file=sys.stderr)
        return None
    try:
        doc = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:
        _record_transport_call(counter, endpoint, "failed",
                               event_id, fixture_id)
        print("sharp_closing: fetch_via_helper: bad JSON from helper "
              "(%s: %s)" % (type(exc).__name__, exc), file=sys.stderr)
        return None
    _record_transport_call(counter, endpoint, "ok", event_id, fixture_id)
    return doc


def open_stream_via_helper(url, helper=ODDSPAPI_HELPER, counter=None,
                           event_id=None, fixture_id=None):
    """Stream a history pull to a temp file; return an open binary handle.
    The key is never a value here (the helper supplies the credential).

    H2 (security review 2 Dec 2026): /v4/account is refused here too,
    before the helper is invoked (see fetch_via_helper).

    F-287 (10 Dec 2026): same counting boundary as fetch_via_helper —
    the call is guarded by the counter's quota check before it is made
    and recorded exactly once after the helper exits (status ok /
    failed / timeout from the helper's outcome; a downstream parse
    failure is the caller's business, not the transport's). No counter
    means no call; a quota refusal means no call and no record; a
    helper that fails to start records nothing."""
    import tempfile
    endpoint, params = _helper_args(url)
    if _is_account_endpoint(endpoint):
        print("sharp_closing: refusing /v4/account "
              "(returns the API key — never call it)", file=sys.stderr)
        return None
    if not endpoint.startswith("/v4/"):
        print("sharp_closing: refusing non-/v4/ endpoint", file=sys.stderr)
        return None
    if counter is None:
        print("sharp_closing: open_stream_via_helper: refusing %s — no "
              "CallCounter supplied; every OddsPapi call must be "
              "counted (F-287)" % endpoint, file=sys.stderr)
        return None
    if not os.path.exists(helper):
        # See fetch_via_helper: a missing helper script never makes
        # an API call, so nothing is recorded for it.
        print("sharp_closing: open_stream_via_helper: helper missing: %s"
              % helper, file=sys.stderr)
        return None
    try:
        counter.check_before_quota_call("oddspapi", endpoint)
    except (QuotaExceededError, QuotaBaselineUnknownError) as exc:
        print("sharp_closing: open_stream_via_helper: quota refuses %s "
              "(%s: %s)" % (endpoint, type(exc).__name__, exc),
              file=sys.stderr)
        return None
    cmd = [sys.executable, helper, endpoint]
    cmd += ["%s=%s" % (k, v) for k, v in params.items()]
    tmp = tempfile.TemporaryFile()
    try:
        proc = subprocess.run(cmd, stdout=tmp, timeout=120)
    except subprocess.TimeoutExpired:
        tmp.close()
        _record_transport_call(counter, endpoint, "timeout",
                               event_id, fixture_id)
        print("sharp_closing: helper timed out for %s" % endpoint,
              file=sys.stderr)
        return None
    except OSError as exc:
        tmp.close()
        print("sharp_closing: helper failed to start (%s: %s)"
              % (type(exc).__name__, exc), file=sys.stderr)
        return None
    except Exception as exc:
        tmp.close()
        print("sharp_closing: helper failed (%s: %s)"
              % (type(exc).__name__, exc), file=sys.stderr)
        return None
    if proc.returncode != 0:
        tmp.close()
        _record_transport_call(counter, endpoint, "failed",
                               event_id, fixture_id)
        print("sharp_closing: helper exit %d for %s"
              % (proc.returncode, endpoint), file=sys.stderr)
        return None
    _record_transport_call(counter, endpoint, "ok", event_id, fixture_id)
    tmp.seek(0)
    return tmp


# The helper-mode config for the OddsPapi sharp tier: provider oddspapi,
# Pinnacle confirmed, key resolved by the vaulted helper at call time
# (no key value anywhere). production_sharp_config() returns this when
# the helper CLI exists; callers that inject transport doubles (unit
# tests) use it directly, since the doubles ARE the transport and the
# config only selects provider/mode.
HELPER_MODE_CONFIG = {"provider": "oddspapi", "pinnacle_confirmed": True,
                      "key_source": "oddspapi_helper"}


def production_sharp_config():
    """The live-run config for the OddsPapi sharp tier: provider oddspapi,
    Pinnacle confirmed, key resolved by the vaulted helper at call time
    (key_source "oddspapi_helper"). No key value exists anywhere in this
    process. Returns {} if the helper script is missing (tier inert)."""
    if not os.path.exists(ODDSPAPI_HELPER):
        return {}
    return dict(HELPER_MODE_CONFIG)


def load_sharp_config(config=None):
    """Config-driven provider selection. Returns {} when the tier is inert.

    Priority: OddsPapi history/live (2/3) before The Odds API (4).
    `config`: {"sharp_provider": "oddspapi"|"odds_api",
    "pinnacle_confirmed": bool, "odds_api_key": ..., "oddspapi_key": ...}.
    Env names ODDS_API_KEY / ODDSPAPI_KEY fill in what config does not
    set. The OddsPapi branch requires BOTH the key AND
    pinnacle_confirmed: true (live verification confirmed coverage; the
    flag is the switch the coordinator sets). An explicit sharp_provider
    wins; otherwise the single key present decides, OddsPapi first.
    No key (or no confirmation where required) -> {} (tier inert).
    """
    cfg = dict(config or {})
    odds_api_key = cfg.get("odds_api_key") or os.environ.get(ENV_ODDS_API_KEY)
    oddspapi_key = cfg.get("oddspapi_key") or os.environ.get(ENV_ODDSPAPI_KEY)
    provider = cfg.get("sharp_provider") or cfg.get("provider")
    pinnacle_confirmed = bool(cfg.get("pinnacle_confirmed"))
    if not provider:
        if oddspapi_key and pinnacle_confirmed:
            provider = "oddspapi"
        elif odds_api_key:
            provider = "odds_api"
        else:
            return {}
    if provider == "oddspapi":
        if not oddspapi_key or not pinnacle_confirmed:
            return {}
        return {"provider": "oddspapi", "api_key": oddspapi_key,
                "pinnacle_confirmed": True}
    if provider == "odds_api":
        if not odds_api_key:
            return {}
        return {"provider": "odds_api", "api_key": odds_api_key}
    raise ValueError(f"unknown sharp-closing provider: {provider!r} "
                     "(expected 'oddspapi' or 'odds_api')")


def _norm_team(name):
    """Normalise a team name for fuzzy matching (lowercase, strip common
    suffixes and punctuation). Apostrophes are REMOVED, not spaced:
    "Ta'zim" must normalise to "tazim", not "ta zim" (Johor Darul
    Ta'zim, 1 Dec 2026 — the spaced form broke the match)."""
    import re
    s = (name or "").lower() if isinstance(name, str) else ""
    s = s.replace("'", "").replace("’", "")
    s = re.sub(r"\b(fc|cf|sc|afc|u21|u23|ii|b)\b", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(s.split())

def _team_match(a, b):
    """True when two normalised team names are the same team.

    Two rules (either suffices): substring containment (e.g. 'coventry'
    vs 'coventry city'), or TOKEN SUBSET — every token of the shorter
    name appears in the longer one, in any order, ignoring extra tokens
    (e.g. 'cfr cluj' vs 'cfr 1907 cluj' — the year is not part of the
    name; 'johor darul tazim' vs 'johor darul ta zim' after the
    apostrophe fix). The SRL guard runs before this, so a subset match
    can never land on an SRL fixture."""
    na, nb = _norm_team(a), _norm_team(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = set(na.split()), set(nb.split())
    return ta <= tb or tb <= ta

def is_srl_fixture(fx):
    """True for Simulated Reality League fixtures. SRL is NEVER analysed
    or booked (plan rule); the OddsPapi catalogue lists SRL fixtures next
    to real ones and the substring matcher would otherwise match them
    (e.g. 'Coventry City Srl' contains 'Coventry City')."""
    names = " ".join(str(fx.get(k) or "") for k in
                     ("participant1Name", "participant2Name",
                      "tournamentName", "tournamentSlug", "categoryName"))
    low = names.lower()
    return ("srl" in low.split() or " srl" in low
            or "simulated reality" in low)

def _fixture_start(fx):
    """(datetime|None, which) — prefer trueStartTime, fall back to
    startTime. Either may be None (pre-game fixtures have no
    trueStartTime; some finished fixtures have neither)."""
    for key in ("trueStartTime", "startTime"):
        raw = fx.get(key)
        if raw:
            try:
                dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            except ValueError:
                continue
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt, key
    return None, None

def match_fixture(doc, home, away, kickoff_utc):
    """Find the OddsPapi fixture id matching home/away/kickoff, or None.

    Real shape: participant1Name/participant2Name (plain strings),
    fixtureId (string like 'id1000189274695564'), startTime (unreliable:
    midnight UTC on some fixtures, real hour on others) and
    trueStartTime (real kickoff when present). Match by fuzzy team names
    AND the fixture's start date == Bookie kickoff date (loose: the
    date only, never the hour). SRL fixtures are rejected outright.
    Returns (fixture_id, info) or (None, None); info carries
    trueStartTime/startTime/statusName/tournamentName for the audit trail.
    """
    items = doc if isinstance(doc, list) else (
        doc.get("fixtures") or doc.get("data") or [])
    # Defence in depth: an SRL query is a caller bug (SRL is never on the
    # Bookie board). Refuse it outright instead of fuzzy-matching it
    # onto the real fixture of the same name.
    if "srl" in _norm_team(home).split() or "srl" in _norm_team(away).split():
        return None, None
    for fx in items if isinstance(items, list) else []:
        if not isinstance(fx, dict):
            continue
        if is_srl_fixture(fx):
            continue
        if not (_team_match(fx.get("participant1Name"), home)
                and _team_match(fx.get("participant2Name"), away)):
            continue
        start_dt, _which = _fixture_start(fx)
        if start_dt is not None and kickoff_utc is not None:
            if start_dt.date() != kickoff_utc.date():
                continue
        fid = fx.get("fixtureId") or fx.get("id")
        if fid is None:
            continue
        info = {"fixtureId": str(fid),
                "startTime": fx.get("startTime"),
                "trueStartTime": fx.get("trueStartTime"),
                "statusId": fx.get("statusId"),
                "statusName": fx.get("statusName"),
                "tournamentName": fx.get("tournamentName"),
                "categoryName": fx.get("categoryName")}
        return str(fid), info
    return None, None

def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 1.0 and math.isfinite(f) else None


# ------------------------------------------------------- OddsPapi: discovery
def oddspapi_fixtures_url(from_date, to_date):
    """Fixture discovery URL: 3-day windows with from/to (NOT a date
    param -- single-day ranges return almost nothing). sportId 10."""
    qs = urlencode({"sportId": ODDSPAPI_SOCCER_SPORT_ID,
                    "from": from_date, "to": to_date})
    return f"{ODDSPAPI_BASE}/v4/fixtures?{qs}"


def oddspapi_bookmakers_url():
    return f"{ODDSPAPI_BASE}/v4/bookmakers"


def oddspapi_odds_url(fixture_id):
    """Live board URL (sampling only -- 1 quota call per fixture)."""
    return f"{ODDSPAPI_BASE}/v4/odds?{urlencode({'fixtureId': fixture_id})}"


def oddspapi_history_url(fixture_id, bookmakers="pinnacle"):
    """Quota-free history URL (1 call/5s). Full timestamped history."""
    return (f"{ODDSPAPI_BASE}/v4/historical-odds?"
            f"{urlencode({'fixtureId': fixture_id, 'bookmakers': bookmakers})}")


def parse_oddspapi_bookmakers(doc):
    """True when Pinnacle is present in the /v4/bookmakers catalogue.

    Verified live: "Pinnacle Sports", slug `pinnacle`, liveOdds true."""
    items = doc if isinstance(doc, list) else (doc.get("bookmakers") or doc.get("data") or [])
    for b in items if isinstance(items, list) else []:
        if isinstance(b, dict):
            name = str(b.get("name", "")).strip().lower()
            slug = str(b.get("slug", "")).strip().lower()
            if name in ("pinnacle", "pinnacle sports") or slug == "pinnacle":
                return True
        if isinstance(b, str) and b.strip().lower() in ("pinnacle", "pinnacle sports"):
            return True
    return False


def parse_oddspapi_fixtures(doc, home, away, kickoff_utc):
    """Drop-in replacement for sharp_closing.parse_oddspapi_fixtures:
    fixture id or None (same return contract, real shape)."""
    fid, _info = match_fixture(doc, home, away, kickoff_utc)
    return fid


# ---------------------------------------------------------------------------
# Fair (de-vigged) prices — research: CLV is measured against the FAIR
# close, never the raw close (StatPair 25,007 matches; oddshistory.io;
# pinnacleterminal.io; SportsLabs SLR-2026-01). Proportional de-vig is
# the documented standard; power/Shin differences are economically tiny
# (<1.5e-4 nats, SportsLabs) and are not adopted.
# ---------------------------------------------------------------------------

OUTCOME_IDS = {"101": "Home", "102": "Draw", "103": "Away"}

def parse_live_board_stream(stream, chunk_size=65536):
    """Streaming Pinnacle 1X2 from a /v4/odds live board.

    Navigates bookmakerOdds -> "pinnacle" -> markets -> "101" -> outcomes,
    then reads each outcome's single live point (players "0" is ONE
    object here, not a list). Returns {"odds", "changed_at", "active",
    "bookmaker", "provider", "source"} or None (Pinnacle/1X2 absent ->
    degrade to the Bookie close, never invented). The ~63 MB board
    is never held in memory.
    """
    reader = _ChunkReader(stream, chunk_size=chunk_size)
    if not reader.find('"bookmakerOdds"'):
        return None
    reader.skip(len('"bookmakerOdds"'))
    if not reader.find('"pinnacle"'):
        return None
    reader.skip(len('"pinnacle"'))
    for needle in ('"markets"', '"%s"' % PINNACLE_MARKET_1X2, '"outcomes"'):
        if not reader.find(needle):
            return None
        reader.skip(len(needle))
    if not _open_outcomes(reader):
        return None
    odds, changed_at, active = {}, {}, {}
    while len(odds) < 3:
        key = _next_key(reader)
        if key is None:
            return None  # outcomes ended before all 3 legs were found
        if key not in OUTCOME_IDS:
            reader.raw_object()  # skip an unknown outcome's value
            continue
        # The whole outcome value is one small point object (~300 B),
        # so decode it at once; this leaves the reader exactly after
        # the outcome's '}', where _next_key expects ',' or '}'.
        value = reader.raw_object()
        if not isinstance(value, dict):
            return None
        point = value.get("players", {}).get("0")
        if isinstance(point, list):
            point = point[0] if point else None
        if not isinstance(point, dict):
            return None
        price = _num(point.get("price"))
        if price is None:
            return None
        label = OUTCOME_IDS[key]
        odds[label] = price
        changed_at[label] = point.get("changedAt")
        active[label] = point.get("active", True) is not False
    if len(odds) != 3:
        return None
    fair, book = devig_1x2_proportional(odds)
    out = {"odds": odds, "changed_at": changed_at, "active": active,
           "market": "1X2", "market_id": PINNACLE_MARKET_1X2, "markets": {},
           "bookmaker": "pinnacle", "provider": "oddspapi",
           "quality": QUALITY_KICKOFF_PROXY,
           "source": "oddspapi:pinnacle:live"}
    if fair is not None:
        out["fair_odds"] = fair
        out["booksum"] = book
        out["margin"] = round(book - 1.0, 4)
    return out

def parse_oddspapi_odds_doc(doc):
    """Non-streaming live-board parse from a loaded /v4/odds doc (tests
    and small payloads). Same contract as parse_live_board_stream."""
    try:
        outcomes = (doc["bookmakerOdds"]["pinnacle"]["markets"]
                    [PINNACLE_MARKET_1X2]["outcomes"])
    except (KeyError, TypeError):
        return None
    odds, changed_at, active = {}, {}, {}
    for oid, label in OUTCOME_IDS.items():
        try:
            point = outcomes[oid]["players"]["0"]
        except (KeyError, TypeError):
            return None
        if isinstance(point, list):
            point = point[0] if point else None
        if not isinstance(point, dict):
            return None
        price = _num(point.get("price"))
        if price is None:
            return None
        odds[label] = price
        changed_at[label] = point.get("changedAt")
        active[label] = point.get("active", True) is not False
    if len(odds) != 3:
        return None
    fair, book = devig_1x2_proportional(odds)
    out = {"odds": odds, "changed_at": changed_at, "active": active,
           "market": "1X2", "market_id": PINNACLE_MARKET_1X2, "markets": {},
           "bookmaker": "pinnacle", "provider": "oddspapi",
           "quality": QUALITY_KICKOFF_PROXY,
           "source": "oddspapi:pinnacle:live"}
    if fair is not None:
        out["fair_odds"] = fair
        out["booksum"] = book
        out["margin"] = round(book - 1.0, 4)
    return out

# ------------------------------------------------------- history: streaming parse
# Real shape (E2, verified live 1 Dec 2026):
#   bookmakers.pinnacle.markets."101".outcomes."101"|"102"|"103"
#   .players."0" = list of {createdAt, price, active}. Outcome ids
#   101/102/103 = Home/Draw/Away. The history spans pre-match AND
#   in-play, so the strict-before-kickoff filter is load-bearing.
#   The old iter_json_array_elements/_history_point parsers assumed
#   a top-level array of points and returned None on real data.
def devig_1x2_proportional(odds):
    """Proportional de-vig of a 1X2 trio -> (fair_odds, booksum).

    fair_p_i = (1/o_i) / sum(1/o_j); fair_o_i = 1/fair_p_i.
    Returns (None, None) unless all three legs are usable prices."""
    try:
        vals = [float(odds[k]) for k in ("Home", "Draw", "Away")]
    except (KeyError, TypeError, ValueError):
        return None, None
    if any(v is None or v <= 1.0 for v in vals):
        return None, None
    inv = [1.0 / v for v in vals]
    book = sum(inv)
    if book <= 0:
        return None, None
    fair = {k: round(1.0 / (iv / book), 4)
            for k, iv in zip(("Home", "Draw", "Away"), inv)}
    return fair, round(book, 4)

def _parse_ts(raw):
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

def _iso_millis(dt):
    """ISO-8601 UTC with exactly 3 fractional digits, matching the
    source format ("2026-12-01T08:29:51.583Z"). datetime.isoformat()
    emits 6 digits when microseconds are present, which breaks string
    equality against the source timestamps."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + \
        "%03dZ" % (dt.microsecond // 1000)

def _assemble_close(per_outcome, kickoff_utc):
    """Assemble the close trio from per-outcome point lists.

    per_outcome: {label: [(created_dt, price, active), ...]} (any order).
    Closing price per outcome = the LAST ACTIVE point with createdAt
    STRICTLY before kickoff. In-play points (createdAt >= kickoff) are
    dropped, never averaged in. Returns the sharp-close dict or None
    when any leg has no pre-kickoff active point (minor league / no
    Pinnacle coverage -> degrade to the Bookie close, never invented).
    """
    odds = {}
    created_at = {}
    n_before = {}
    for label, points in per_outcome.items():
        pre = [(dt, p) for (dt, p, active) in points
               if dt is not None and dt < kickoff_utc]
        n_before[label] = len(pre)
        active_pre = [(dt, p) for (dt, p, active) in points
                      if dt is not None and dt < kickoff_utc and active]
        if not active_pre:
            return None
        best_dt, best_price = max(active_pre, key=lambda t: t[0])
        odds[label] = best_price
        created_at[label] = _iso_millis(best_dt)
    if len(odds) != 3:
        return None
    fair, book = devig_1x2_proportional(odds)
    out = {"odds": odds,
           "created_at": created_at,
           "n_points_before_kickoff": n_before,
           "market": "1X2", "market_id": PINNACLE_MARKET_1X2,
           # Extension point for non-1X2 Pinnacle closes (F5a groundwork):
           # {"asian_handicap": {...}, "totals": {...}} keyed by the
           # SportyBet canonical family key. Empty until F5b verifies the
           # Pinnacle market ids and populates it; the loader ignores it.
           "markets": {},
           "bookmaker": "pinnacle", "provider": "oddspapi",
           "quality": QUALITY_KICKOFF_PROXY,
           "source": "oddspapi:pinnacle:history"}
    if fair is not None:
        out["fair_odds"] = fair
        out["booksum"] = book
        out["margin"] = round(book - 1.0, 4)
    return out

def sharp_close_from_history_doc(doc, kickoff_utc):
    """Reference (non-streaming) close from a loaded history doc.

    Real shape: doc["bookmakers"]["pinnacle"]["markets"]["101"]
    ["outcomes"]["101"|"102"|"103"]["players"]["0"] = list of points
    {createdAt, price, active}. Returns the close dict or None.
    """
    try:
        markets = doc["bookmakers"]["pinnacle"]["markets"]
        outcomes = markets[PINNACLE_MARKET_1X2]["outcomes"]
    except (KeyError, TypeError):
        return None
    per_outcome = {}
    for oid, label in OUTCOME_IDS.items():
        try:
            points = outcomes[oid]["players"]["0"]
        except (KeyError, TypeError):
            return None
        if isinstance(points, dict):  # single-point shape: {"0": {...}}
            points = [points]
        parsed = []
        for p in points if isinstance(points, list) else []:
            if not isinstance(p, dict):
                continue
            price = _num(p.get("price"))
            if price is None:
                continue
            dt = _parse_ts(p.get("createdAt"))
            if dt is None:
                continue
            parsed.append((dt, price, p.get("active", True) is not False))
        per_outcome[label] = parsed
    if len(per_outcome) != 3:
        return None
    return _assemble_close(per_outcome, kickoff_utc)


# ---------------------------------------------------------------------------
# Streaming parsers — bounded memory (chunked reads, consumed bytes
# discarded). The history payload is 3.6–15.5 MB per fixture and the live
# board is ~63 MB; neither is ever held whole in memory.
# ---------------------------------------------------------------------------

class _ChunkReader:
    """Buffered reader over a binary/text stream.

    find(needle) positions the buffer AT the needle, discarding everything
    before it (keeping only a len(needle)-1 tail while searching, so a
    needle split across a chunk boundary is still found). raw_object()
    decodes one JSON value starting at the current position, refilling
    until the value is complete. Peak memory is ~2 chunks + one value.
    """

    def __init__(self, stream, chunk_size=65536):
        self.stream = stream
        self.chunk_size = chunk_size
        self.buf = ""
        self.eof = False
        self.decoder = json.JSONDecoder()

    def _fill(self):
        if self.eof:
            return False
        chunk = self.stream.read(self.chunk_size)
        if isinstance(chunk, bytes):
            chunk = chunk.decode("utf-8", errors="replace")
        if not chunk:
            self.eof = True
            return False
        self.buf += chunk
        return True

    def find(self, needle):
        """True (and positioned at needle) when found; False at EOF."""
        tail = max(len(needle) - 1, 0)
        while True:
            i = self.buf.find(needle)
            if i != -1:
                self.buf = self.buf[i:]
                return True
            if self.eof:
                return False
            if len(self.buf) > tail:
                self.buf = self.buf[-tail:] if tail else ""
            if not self._fill():
                if self.buf.find(needle) != -1:
                    self.buf = self.buf[self.buf.find(needle):]
                    return True
                return False

    def skip(self, n):
        self.buf = self.buf[n:]

    def skip_ws(self):
        while True:
            i = 0
            while i < len(self.buf) and self.buf[i] in " \t\r\n":
                i += 1
            if i:
                self.buf = self.buf[i:]
            if self.buf or self.eof:
                return
            if not self._fill():
                return

    def peek(self):
        self.skip_ws()
        while not self.buf and not self.eof:
            if not self._fill():
                break
            self.skip_ws()
        return self.buf[0] if self.buf else ""

    def raw_object(self):
        """Decode one JSON value at the current position (after whitespace).
        Returns the value, or None at EOF / on undecodable input."""
        self.skip_ws()
        while True:
            if not self.buf:
                if self.eof:
                    return None
                if not self._fill():
                    return None
                self.skip_ws()
                continue
            try:
                obj, end = self.decoder.raw_decode(self.buf)
            except json.JSONDecodeError:
                if self.eof:
                    return None
                if not self._fill():
                    return None
                continue
            self.buf = self.buf[end:]
            return obj

def _read_points_array(reader, kickoff_utc):
    """Read one outcome's points array at the current position.

    The reader must be positioned at '['. Returns the list of
    (created_dt, price, active) for ALL points (pre- and in-play; the
    strict-before filter is applied in _assemble_close). Points are
    decoded one at a time; consumed bytes are discarded."""
    points = []
    if not reader.find("["):
        return points
    reader.skip(1)  # '['
    while True:
        ch = reader.peek()
        if ch == "":
            break
        if ch == "]":
            reader.skip(1)
            break
        if ch == ",":
            reader.skip(1)
            continue
        obj = reader.raw_object()
        if obj is None:
            break
        if isinstance(obj, dict):
            price = _num(obj.get("price"))
            dt = _parse_ts(obj.get("createdAt"))
            if price is not None and dt is not None:
                points.append((dt, price, obj.get("active", True) is not False))
    return points

def _next_key(reader):
    """Read the next key of the JSON object the reader is inside.

    Consumes the key and the following ':' when present. Returns the key
    string, or None at '}' (object ended) / EOF / undecodable input.
    The outcomes objects are NOT ordered (the real live board lists
    them 103, 102, 101), so both streaming parsers scan keys instead
    of assuming 101/102/103 order."""
    reader.skip_ws()
    ch = reader.peek()
    if ch == "}":
        reader.skip(1)
        return None
    if ch == ",":
        reader.skip(1)
        reader.skip_ws()
        ch = reader.peek()
        if ch == "}":
            reader.skip(1)
            return None
    if ch == "":
        return None
    key = reader.raw_object()
    if not isinstance(key, str):
        return None
    reader.skip_ws()
    if reader.peek() == ":":
        reader.skip(1)
    return key

def _open_outcomes(reader):
    """Position the reader just inside the outcomes object: the caller
    has found the '"outcomes"' key. Consumes ':' and '{'. False when
    the shape is wrong."""
    reader.skip_ws()
    if reader.peek() == ":":
        reader.skip(1)
    reader.skip_ws()
    if reader.peek() != "{":
        return False
    reader.skip(1)
    return True

def _close_two(reader):
    """Consume the two closing braces that remain after an outcome's
    value was read by navigation (not by raw_object): '}' closes
    players, '}' closes the outcome object. False when the shape is
    not the verified one (caller degrades to None, never invents)."""
    for _ in range(2):
        reader.skip_ws()
        if reader.peek() != "}":
            return False
        reader.skip(1)
    return True

def sharp_close_from_history_stream(stream, kickoff_utc, chunk_size=65536,
                                    market_id=PINNACLE_MARKET_1X2):
    """Streaming Pinnacle history close from a /v4/historical-odds body.

    Navigates bookmakers -> pinnacle -> markets -> "<market_id>" ->
    outcomes, then scans the outcomes object key-by-key (keys are
    unordered in the real responses) and streams each outcome's points
    array one point at a time. Closing = last ACTIVE market-<market_id>
    point with createdAt STRICTLY before Bookie's kickoff, per outcome.
    Returns the close dict or None (wrong shape / no pre-kickoff active
    point -> degrade, never invent). `market_id` defaults to "101"
    (1X2); other Pinnacle market ids are F5b's to verify before use.
    """
    close, _reason, _detail = sharp_close_from_history_stream_detailed(
        stream, kickoff_utc, chunk_size=chunk_size, market_id=market_id)
    return close


def sharp_close_from_history_stream_detailed(stream, kickoff_utc,
                                             chunk_size=65536,
                                             market_id=PINNACLE_MARKET_1X2):
    """(close, reason, detail) version of sharp_close_from_history_stream.

    F5a: the plain parser returns None for three different failures and
    the pull used to record all three as one undifferentiated "failed".
    The reasons are: "ok"; "no_history" (no Pinnacle section, or no
    market-<market_id> section / incomplete outcomes — the fixture has
    no 1X2 history on OddsPapi's side); "no_pre_kickoff_point" (history
    exists but some leg has no ACTIVE point strictly before kickoff —
    market opened late or never opened pre-kickoff); "shape" (the
    payload is not the verified shape — navigation inside an outcome
    fails). `detail` carries per-outcome point counts for the audit
    trail. The close dict is identical to the plain parser's on success.
    """
    reader = _ChunkReader(stream, chunk_size=chunk_size)
    for needle in ('"bookmakers"', '"pinnacle"'):
        if not reader.find(needle):
            return None, "no_history", {"stage": needle}
        reader.skip(len(needle))
    for needle in ('"markets"', '"%s"' % market_id, '"outcomes"'):
        if not reader.find(needle):
            return None, "no_history", {"stage": needle}
        reader.skip(len(needle))
    if not _open_outcomes(reader):
        return None, "shape", {"stage": "outcomes-open"}
    per_outcome = {}
    while len(per_outcome) < 3:
        key = _next_key(reader)
        if key is None:
            # Outcomes ended before all 3 legs were found: the market
            # section is incomplete, not a parse error.
            return None, "no_history", {
                "stage": "outcomes-ended",
                "found": sorted(per_outcome)}
        if key not in OUTCOME_IDS:
            reader.raw_object()  # skip an unknown outcome's value
            continue
        if not reader.find('"players"'):
            return None, "shape", {"stage": "players", "outcome": key}
        reader.skip(len('"players"'))
        if not reader.find('"0"'):
            return None, "shape", {"stage": "players-0", "outcome": key}
        reader.skip(3)
        per_outcome[OUTCOME_IDS[key]] = _read_points_array(
            reader, kickoff_utc)
        if not _close_two(reader):
            return None, "shape", {"stage": "close-two", "outcome": key}
    detail = {}
    for label, points in per_outcome.items():
        pre = [(dt, p) for (dt, p, active) in points
               if dt is not None and dt < kickoff_utc]
        active_pre = [(dt, p) for (dt, p, active) in points
                      if dt is not None and dt < kickoff_utc and active]
        detail[label] = {"points_total": len(points),
                         "points_before_kickoff": len(pre),
                         "active_before_kickoff": len(active_pre)}
    close = _assemble_close(per_outcome, kickoff_utc)
    if close is None:
        return None, "no_pre_kickoff_point", detail
    return close, "ok", detail

def fetch_sharp_history(config, fixture_id, kickoff_utc, open_stream=None,
                        market_id=PINNACLE_MARKET_1X2, counter=None,
                        event_id=None):
    """Fetch the Pinnacle history close for one settled fixture.

    `open_stream` is an injectable callable url -> binary stream (the
    production path opens the URL with curl and streams it; tests pass a
    stub returning a BytesIO). Returns the sharp_close_from_history
    dict or None. Quota-free (1 call/5s); the caller paces calls.
    Only valid for settled fixtures (statusId=2).

    In helper mode (key_source "oddspapi_helper", see
    production_sharp_config) open_stream defaults to
    open_stream_via_helper and the URL carries no key -- the helper
    supplies the vaulted credential. In key-value mode open_stream is
    required; when it is missing the call degrades to None with a loud
    stderr warning (M4, security review 2 Dec 2026 — same rationale as
    fetch_sharp_close: the sharp tier is an enhancement, never a
    reason to fail the morning). `market_id` defaults to "101" (1X2);
    other Pinnacle market ids are F5b's to verify before use.

    F-287: `counter` is the CallCounter the transport counts the call
    on. Without one the transport refuses the call and this returns
    None — a history pull can no longer happen uncounted (the old
    fetch_sharp_history had no counter parameter at all). An injected
    open_stream double is the transport in tests and is called as-is
    (no real call, nothing to count).
    """
    close, _reason = fetch_sharp_history_detailed(
        config, fixture_id, kickoff_utc, open_stream=open_stream,
        market_id=market_id, counter=counter, event_id=event_id)
    return close


def fetch_sharp_history_detailed(config, fixture_id, kickoff_utc,
                                 open_stream=None,
                                 market_id=PINNACLE_MARKET_1X2,
                                 counter=None, event_id=None):
    """(close, reason) version of fetch_sharp_history (F5a).

    Reasons: "ok"; "config" (tier inert — no provider/key); "transport"
    (the stream could not be opened — helper failure, timeout, bad
    exit, or the transport refusing for want of a counter / quota);
    "no_history" / "no_pre_kickoff_point" / "shape" (see
    sharp_close_from_history_stream_detailed). The pull records the
    reason per fixture instead of one undifferentiated "failed".
    """
    if not config or config.get("provider") != "oddspapi":
        return None, "config"
    if not config.get("api_key") and not _is_helper_mode(config):
        return None, "config"
    url = _with_key(oddspapi_history_url(fixture_id), config)
    if open_stream is None:
        if _is_helper_mode(config):
            stream = open_stream_via_helper(
                url, counter=counter, fixture_id=fixture_id,
                event_id=event_id)
        else:
            print("sharp_closing: fetch_sharp_history called without an "
                  "open_stream callable in key-value mode — degrading to "
                  "None (no sharp close for this fixture)",
                  file=sys.stderr)
            return None, "transport"
    elif open_stream is open_stream_via_helper:
        # The caller passed the real transport: route through it with
        # the counter (F-287 — the transport counts, the caller must
        # not). A wrapper around the real transport is NOT identical
        # to it and is treated as a double below: it must pass the
        # counter through itself, or the transport refuses the call.
        stream = open_stream_via_helper(
            url, counter=counter, fixture_id=fixture_id, event_id=event_id)
    else:
        stream = open_stream(url)
    if stream is None:
        return None, "transport"
    try:
        close, reason, _detail = sharp_close_from_history_stream_detailed(
            stream, kickoff_utc, market_id=market_id)
        return close, reason
    finally:
        try:
            stream.close()
        except Exception:
            pass


# ------------------------------------------------------- live sampling quota
class SharpQuotaTracker:
    """Daily live-sampling budget for /v4/odds (1 quota call per fixture).

    Budget: LIVE_SAMPLES_PER_DAY (7) per day. The history path is
    quota-free and is NOT counted here; fixture discovery calls are
    recorded for the monthly ledger only (~10-30/month). State is a
    small JSON file (counts only -- never a key, never a response body).
    """

    def __init__(self, path=None):
        self.path = path
        self.state = {"live_samples": {}, "discovery_calls": {}}
        if path and os.path.exists(path):
            try:
                with open(path) as f:
                    self.state = json.load(f)
            except (OSError, ValueError):
                self.state = {"live_samples": {}, "discovery_calls": {}}

    def _save(self):
        """Write the quota state through an exclusive temp inode.

        A fixed temp name could be planted as a hardlink or symlink
        and written through, so the temp file is created exclusively
        in the target folder, flushed and fsynced, given the existing
        file mode with special bits masked (0o644 for a new file or a
        symlink target), then moved over the target with os.replace.
        A failure removes only this temp, keeps the old target, and
        re-raises, as before.
        """
        if not self.path:
            return
        folder = os.path.dirname(os.path.abspath(self.path))
        try:
            mode = stat.S_IMODE(os.lstat(self.path).st_mode) & 0o777
            if os.path.islink(self.path):
                mode = 0o644
        except OSError:
            mode = 0o644
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(
                dir=folder, prefix=".quota-state-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.state, f)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, mode)
            os.replace(tmp, self.path)
        except BaseException:
            if tmp is not None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise

    def live_remaining(self, date_iso):
        used = len(self.state.get("live_samples", {}).get(date_iso, []))
        return LIVE_SAMPLES_PER_DAY - used

    def allow_live_sample(self, date_iso, event_id):
        """True (and records the spend) when the daily budget allows one
        more live sample; False when the budget is exhausted -- the 8th
        fixture in a day is refused, never silently overspent."""
        samples = self.state.setdefault("live_samples", {}).setdefault(date_iso, [])
        if event_id in samples:
            return True  # already counted today: a re-poll is free
        if len(samples) >= LIVE_SAMPLES_PER_DAY:
            return False
        samples.append(event_id)
        self._save()
        return True

    def discovery_remaining(self, month_iso):
        """Discovery calls left before the closing reserve is touched."""
        used = self.state.get("discovery_calls", {}).get(month_iso, 0)
        return max(0, DISCOVERY_BUDGET - used)

    def allow_discovery(self, month_iso):
        """True while discovery stays inside its budget slice. Discovery
        never borrows from the closing reserve (Batch F2)."""
        return self.discovery_remaining(month_iso) > 0

    def record_discovery(self, month_iso):
        """Record one fixture-discovery call. Returns False (and records
        nothing) when the month's discovery budget is exhausted, so the
        closing reserve stays intact."""
        if month_iso >= QUOTA_BUDGET_MONTH and not self.allow_discovery(month_iso):
            return False
        calls = self.state.setdefault("discovery_calls", {})
        calls[month_iso] = calls.get(month_iso, 0) + 1
        self._save()
        return True

    def monthly_summary(self, month_iso):
        discovery = self.state.get("discovery_calls", {}).get(month_iso, 0)
        return {"monthly_quota": MONTHLY_QUOTA,
                "already_spent_december": QUOTA_SPENT_DECEMBER,
                "discovery_calls_this_month": discovery,
                "remaining_december": MONTHLY_QUOTA - QUOTA_SPENT_DECEMBER - discovery,
                "budget_month": QUOTA_BUDGET_MONTH,
                "discovery_budget": DISCOVERY_BUDGET,
                "closing_reserve": CLOSING_RESERVE,
                "discovery_remaining": self.discovery_remaining(month_iso)}


# ------------------------------------------------------- The Odds API (fallback only)
def odds_api_url(sport_key, kickoff_utc):
    """Odds API URL for Pinnacle h2h odds in the kickoff +/- 2h window."""
    ko = kickoff_utc
    frm = (ko - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    to = (ko + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    qs = urlencode({"regions": "uk,eu", "markets": "h2h", "oddsFormat": "decimal",
                    "bookmakers": "pinnacle", "commenceTimeFrom": frm,
                    "commenceTimeTo": to, "apiKey": "__KEY__"})
    return f"{ODDS_API_BASE}/{sport_key}/odds/?{qs}"


def parse_odds_api_response(doc, home, away):
    """Parse an Odds API /odds response -> Pinnacle 1X2 prices, or None."""
    if not isinstance(doc, list):
        return None
    for ev in doc:
        if not isinstance(ev, dict):
            continue
        if not (_team_match(ev.get("home_team"), home)
                and _team_match(ev.get("away_team"), away)):
            continue
        for bk in ev.get("bookmakers") or []:
            if str(bk.get("key", "")).lower() != "pinnacle":
                continue
            for mkt in bk.get("markets") or []:
                if mkt.get("key") != "h2h":
                    continue
                prices = {}
                for o in mkt.get("outcomes") or []:
                    name = o.get("name")
                    price = _num(o.get("price"))
                    if name in ("Home", "Draw", "Away") and price is not None:
                        prices[name] = price
                if len(prices) == 3:
                    return {"odds": prices, "commence_time": ev.get("commence_time"),
                            "bookmaker": "pinnacle", "provider": "odds_api"}
    return None


# ------------------------------------------------------- provider interface
def fetch_sharp_close(config, pick, fetch=None, quota=None, date_iso=None,
                      counter=None, open_stream=None):
    """Fetch the sharp (Pinnacle) closing 1X2 for one pick, or None.

    LIVE SAMPLING path (pre-kickoff only): /v4/odds, 1 quota call per
    fixture, guarded by `quota` (SharpQuotaTracker; when exhausted the
    pick degrades to the Bookie close). `fetch` is an injectable
    callable url -> parsed JSON (used for discovery and, when no stream
    is available, for the board). `open_stream` is an injectable
    callable url -> binary stream; in helper mode it defaults to
    open_stream_via_helper and the ~63 MB board is streamed through
    parse_live_board_stream, never held whole. `counter` is the
    CallCounter the transports count on: in helper mode the default
    fetch and the default stream are the counting transports, so a
    live-sampling call without a counter is refused by the transport
    and this returns None (F-287 — the December 2026 exhaustion was
    live sampling with no counter at all). An injected fetch /
    open_stream double is the transport in tests and is called as-is
    (no real call, nothing to count).
    Returns {"odds":
    {Home, Draw, Away}, "provider": ..., "bookmaker": "pinnacle",
    "quality": "KICKOFF_PROXY", "source": ...} or None. 1X2 picks
    only -- other families return None (the sharp tier does not supply
    them). The family is normalised with closing_odds.family_for_pick:
    real verdicts carry market "1X2" and NO market_family key, so
    gating on market_family alone rejects every real 1X2 pick (E2
    F-E2-3). The HISTORY path is the primary sharp close and runs
    separately after settlement via fetch_sharp_history; this function
    is the sampling-only live path.

    In helper mode (key_source "oddspapi_helper") `fetch` defaults to
    fetch_via_helper and the URLs carry no key. In key-value mode `fetch`
    is required; when it is missing the call degrades to None with a
    loud stderr warning (M4, security review 2 Dec 2026 — the old
    RuntimeError crashed scoring.py, which calls this with fetch=None
    and never passes a fetch in key-value mode; the sharp tier is an
    enhancement, never a reason to fail the morning).
    """
    if not config:
        return None
    if not config.get("api_key") and not _is_helper_mode(config):
        return None
    if (family_for_pick(pick) or "").lower() != "1x2":
        return None
    ko = oclv.parse_utc(pick.get("kickoff_wat"))
    home, away = pick.get("home"), pick.get("away")
    if ko is None or not home or not away:
        return None
    if fetch is None:
        if _is_helper_mode(config):
            fetch = lambda url: fetch_via_helper(
                url, counter=counter, event_id=pick.get("eventId"))
        else:
            print("sharp_closing: fetch_sharp_close called without a "
                  "fetch callable in key-value mode — degrading to None "
                  "(no sharp close for this pick)", file=sys.stderr)
            return None
    provider = config["provider"]
    if provider == "odds_api":
        if not config.get("api_key"):
            return None
        for sport_key in ODDS_API_SPORT_KEYS:
            url = odds_api_url(sport_key, ko).replace(
                "__KEY__", quote(config["api_key"], safe=""))
            doc = fetch(url)
            if doc is None:
                continue
            parsed = parse_odds_api_response(doc, home, away)
            if parsed is not None:
                parsed["quality"] = QUALITY_KICKOFF_PROXY
                parsed["source"] = "the-odds-api:pinnacle"
                return parsed
        return None
    if provider == "oddspapi":
        if quota is not None and date_iso is not None:
            if not quota.allow_live_sample(date_iso, pick.get("eventId")):
                return None  # daily budget exhausted: degrade to Bookie close
        date_iso = ko.astimezone(timezone.utc).date().isoformat()
        fx_doc = fetch(_with_key(oddspapi_fixtures_url(
            (ko - timedelta(days=1)).date().isoformat(),
            (ko + timedelta(days=1)).date().isoformat()), config))
        fid = parse_oddspapi_fixtures(fx_doc, home, away, ko) if fx_doc is not None else None
        if fid is None:
            return None
        # Live board: stream it when possible (a whole board is ~63 MB).
        stream = None
        if open_stream is not None:
            stream = open_stream(_with_key(oddspapi_odds_url(fid), config))
        elif _is_helper_mode(config):
            stream = open_stream_via_helper(
                _with_key(oddspapi_odds_url(fid), config),
                counter=counter, event_id=pick.get("eventId"),
                fixture_id=fid)
        if stream is not None:
            try:
                parsed = parse_live_board_stream(stream)
            finally:
                try:
                    stream.close()
                except Exception:
                    pass
        else:
            odds_doc = fetch(_with_key(oddspapi_odds_url(fid), config))
            parsed = (parse_oddspapi_odds_doc(odds_doc)
                      if odds_doc is not None else None)
        if parsed is None:
            return None
        parsed["quality"] = QUALITY_KICKOFF_PROXY
        parsed["source"] = "oddspapi:pinnacle:live"
        return parsed
    raise ValueError(f"unknown sharp-closing provider: {provider!r}")


def sharp_price_for_outcome(sharp_close, outcome):
    """The Pinnacle closing price for one 1X2 outcome, or None."""
    if not sharp_close:
        return None
    return (sharp_close.get("odds") or {}).get(outcome)
