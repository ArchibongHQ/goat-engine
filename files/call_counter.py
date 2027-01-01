#!/usr/bin/env python3
"""call_counter.py — per-run API call counting for the GOAT AI daily pipeline.

STAGED build (1 Dec 2026) — do NOT copy into the live files dir until the
integration coordinator lands it. Live files are NOT edited by this module.

Closes the known gap "per-run call-counting not built" (8-imports build):
the pipeline makes metered calls — Bookie E2 reads + E3 share-code
POSTs, MSport, OddsPapi on a 250/month free quota (reconciled truth for
December 2026: 13 used / 237 left, root ledger
~/workspace/daily-runs/cost_ledger.json) — and until now nothing counted
them per run. The run manifest's cost block therefore reported
"not_available" (build review H4). This module is the feed that makes it
real.

What it does
------------
* Records every outbound call the pipeline makes — provider, endpoint,
  fixture/event id, timestamp, quota-consuming yes/no, result — in memory
  and, on demand, in a per-run call log ``call_log_<date>.json`` in the
  run folder (atomic write, schema v1).
* Prints a per-run summary: calls by provider, quota consumed this run,
  quota remaining this month, free (quota-free) calls, pacing warnings,
  failures.
* FAILS LOUDLY, never silently, when the OddsPapi monthly quota would be
  exceeded: ``check_before_quota_call()`` raises ``QuotaExceededError``
  (CONFIG_ERROR / oddspapi_monthly_cap — the same code and subtype
  run_manifest.py raises; retryable is "no" here, the CONFIG_ERROR
  default, while run_manifest.py currently says "ask-human" — the
  integration coordinator aligns run_manifest.py:236 to "no" at
  landing, or this module to "ask-human"; do not land with both)
  BEFORE the call is made. A quota-free history call is refused too
  once the quota is used up — OddsPapi refuses history on a used-up
  quota (FAQ), so the history path is gated by the same ``allow()``
  check. Use ``record_checked()`` at wrap points: it checks then
  records in one call. ``record()`` alone performs NO gating.
* Refuses ``/v4/account`` outright (it returns the API key in its
  response body — connector rule) and strips key-like query params from
  every recorded endpoint, so no credential can ever land in a call log.

What it does NOT do
-------------------
* It does not make any HTTP call itself and never retries one. The E3
  share-code POST is NOT idempotent — this module only records; the
  retry rule (only curl exit 6/7, max 3) stays with the booking code.
* It does not invent a month-to-date baseline. If no baseline source
  resolves, the quota status is "not_available" and a quota-consuming
  call is REFUSED with ``QuotaBaselineUnknownError`` naming the missing
  source — silently assuming zero is exactly how a quota gets blown.
* It never records a share code, an API key, or a response body. E3
  records carry the outcome ("code minted" / "ambiguous" / "failed"),
  never the code — codes live in the booking journal only.

Baseline resolution (first hit wins)
------------------------------------
1. ``month_to_date`` passed explicitly (e.g. from the cron's cost.json).
2. The root cost ledger ``~/workspace/daily-runs/cost_ledger.json``
   (``oddspapi_calls_month_to_date``), when its ``month`` matches the
   run's month. Reconciled truth for December 2026: 13.
3. A JSONL ledger (the D1 reconciled ledger
   ``builds/multiuser/D1/quota_ledger_2026-12.jsonl``): seed + recorded
   quota calls for the month.
4. Unknown — see above.

WARNING — stale seeds elsewhere: the E2 staged ledger
(``builds/holistic/E2/oddspapi_call_ledger.py``) seeds December 2026
with 8 and its PATCH_NOTES says 12. Both are stale against the
reconciled figure 13 (8 verification + 4 E2 + 1 OD20) — but do NOT
"correct the seed to 13": the E2 ledger FILE already contains the
seed 8 PLUS 4 recorded quota calls (2 discovery + 2 live_board), so
a seed of 13 would total 17. The correct reconciliation is to
RETIRE the E2 ledger in favour of this module (it emits the same
--cost JSON shape) and remove the import in
``capture_fixture_ids.py:39`` — or, if it is kept, append the one
missing OD20 ``/v4/bookmakers`` record (seed stays 8) or set the
seed record to 9 (8 + OD20). Editing the SEED_DECEMBER_2026
constant alone repairs nothing: ``_ensure_seed`` only writes a seed
into a file with no seed record. The connector doc's "8 used, 242
remaining" is stale for the same reason.

Guard scope (read before wiring): the quota guard is per-process
and in-memory — ``check_before_quota_call`` counts only this
counter's records against the last-advanced baseline. Two
concurrent processes can both pass it, and a crash between the HTTP
call and the ``record`` loses the call (no provider-side
reconciliation exists — /v4/account is banned, so there is no usage
endpoint to check against). The CLI serialises log writes with a
file lock, but the check → call → record sequence is still
best-effort across processes. In practice OddsPapi calls happen in
one process per run (the cron advances the root ledger after every
run), which is the pattern this module is built for. Use
``record_checked()`` at wrap points — it checks then records — and
never call ``record()`` alone for a quota-consuming call:
``record()`` performs NO gating itself.

Quota table (verified live 1 Dec 2026)
----------------------------------------
* oddspapi   250 calls/month.  /v4/fixtures, /v4/odds, /v4/bookmakers,
  /v4/sports, /v4/markets cost 1 each; /v4/historical-odds costs 0
  (quota-free) but is refused once the quota is used up, and is
  rate-limited to 1 call / 5 s (pacing is audited from the recorded
  timestamps, not enforced here — the puller already sleeps).
  Unknown /v4/* paths are assumed quota-consuming (fail-closed).
* bookie  no monthly cap. E2 reads + E3 POSTs are counted for the
  record, not for a cap.
* msport     no monthly cap. Counted for the record.
* gismo      no monthly cap (Sportradar gismo via Bookie, keyless).
  Counted for the record.
* football_data  no monthly cap (CSV refresh). Counted for the record.
* odds_api   20,000 credits/month (The Odds API, fallback-only). Quota
  cost per call is caller-supplied (default 1); credits are NOT
  interchangeable with calls, so the summary reports the unit.

Usage (library — the intended integration):
    from call_counter import CallCounter
    counter = CallCounter(run_date="2026-12-02",
                          run_dir="~/workspace/daily-runs/2026-12-02")
    counter.record_checked("oddspapi", "/v4/fixtures")  # check + record
    counter.record("bookie", "factsCenter/event", event_id="sr:match:123",
                   status="ok")
    counter.record("bookie", "orders/share", status="ok",
                   note="code minted")  # never the code value
    counter.write_call_log()             # call_log_2026-12-02.json
    counter.print_summary()              # per-run summary to stdout
    cost = counter.cost_json()           # --cost JSON for run_manifest.py

Usage (CLI — for shell call sites, e.g. curl wrappers):
    python3 call_counter.py --run-dir <dir> --run-date 2026-12-02 \\
        check --provider oddspapi --endpoint /v4/fixtures
    python3 call_counter.py --run-dir <dir> --run-date 2026-12-02 \\
        record --provider bookie --endpoint factsCenter/event \\
        --event-id sr:match:123 --status ok
    python3 call_counter.py --run-dir <dir> --run-date 2026-12-02 summary
    python3 call_counter.py --run-dir <dir> --run-date 2026-12-02 \\
        cost-json --out <dir>/cost.json

Exit codes: 0 ok; 1 quota refused / baseline unknown / over cap at
summary time; 2 usage / unreadable input.
"""

import glob
import json
import os
import posixpath
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, unquote, parse_qsl, urlunsplit, urlencode

try:
    import fcntl  # Unix-only; the CLI lock degrades to a no-op without it
except Exception:  # pragma: no cover - non-Unix platforms
    fcntl = None

# ---------------------------------------------------------------------------
# Constants — quota facts verified live 1 Dec 2026 (see module docstring).
# ---------------------------------------------------------------------------
SCHEMA_VERSION = 1
ODDSPAPI_MONTHLY_CAP = 250
# The Odds API $30/mo paid tier (20,000 credits). The FREE tier is 500
# credits/month — too small to use, so the paid tier is the registered
# cap. No baseline source exists for odds_api anywhere in the tree, so
# it refuses every quota call unless an explicit baselines entry is
# passed (see month_to_date_for).
ODDS_API_MONTHLY_CAP = 20000  # credits, The Odds API fallback-only
ODDSPAPI_HISTORY_RATE_LIMIT_SECONDS = 5.0

# Africa/Lagos (WAT) is UTC+1 all year; no daylight saving.
WAT = timezone(timedelta(hours=1))

DEFAULT_ROOT_LEDGER = os.path.expanduser(
    "~/workspace/daily-runs/cost_ledger.json")

# Provider table: monthly cap (None = unmetered) and the quota unit the
# summary reports. Register new providers with register_provider().
PROVIDERS = {
    "bookie": {"cap": None, "unit": "calls"},
    "msport": {"cap": None, "unit": "calls"},
    "gismo": {"cap": None, "unit": "calls"},
    "football_data": {"cap": None, "unit": "calls"},
    "oddspapi": {"cap": ODDSPAPI_MONTHLY_CAP, "unit": "calls"},
    "odds_api": {"cap": ODDS_API_MONTHLY_CAP, "unit": "credits"},
}

# OddsPapi endpoint classification: (kind, quota_cost). Unknown /v4/*
# paths are assumed quota-consuming (fail-closed, quota_cost 1).
ODDSPAPI_ENDPOINTS = {
    "/v4/fixtures": ("discovery", 1),
    "/v4/odds": ("live", 1),
    "/v4/historical-odds": ("history", 0),
    "/v4/bookmakers": ("catalogue", 1),
    "/v4/sports": ("catalogue", 1),
    "/v4/markets": ("catalogue", 1),
}

# Query-param names that must never appear unredacted in a recorded
# endpoint. The API key is passed via the vaulted helper, never in a
# URL — but a caller that builds a URL by hand must not leak it into
# the log either. Matching is by decoded name, case-insensitive, on
# either an exact name or a name CONTAINING one of these substrings
# (covers apiKey, X-Api-Key, client_secret, bearer, passwd, pwd,
# session, cookie, ...). Param names are identifiers, not prose, so
# the substring rule is safe here.
_SENSITIVE_PARAM_NAMES = (
    "apikey", "api_key", "api-key", "x-api-key", "key", "token",
    "access_token", "auth", "authorization", "bearer", "secret",
    "api_secret", "client_secret", "client_id", "password", "passwd",
    "pwd", "pass", "signature", "session", "sessionid", "cookie",
)
_SENSITIVE_PARAM_SUBSTRINGS = (
    "key", "token", "secret", "auth", "password", "credential",
    "signature", "pass", "session", "cookie",
)


def _is_sensitive_param_name(name):
    """True when a decoded query-param name must be redacted."""
    n = (name or "").strip().lower()
    if n in _SENSITIVE_PARAM_NAMES:
        return True
    return any(sub in n for sub in _SENSITIVE_PARAM_SUBSTRINGS)


# A Bookie share code is exactly 6 uppercase alphanumerics with at
# least one letter (QV2EF0, KWTDBC). The check is a SUBSTRING search,
# deliberately without word boundaries: "see_QV2EF0" and "xQV2EF0y"
# carry an extractable code just as surely as a standalone one.
# The letter requirement keeps pure digit runs (fixture-id fragments)
# out of the pattern.
_SHARE_CODE_WINDOW_RE = re.compile(r"[A-Z0-9]{6}")


def _contains_share_code(text):
    """True when text holds a share-code-shaped token: 6 consecutive
    uppercase alphanumerics with at least one letter, anywhere in
    the text — no word-boundary requirement."""
    if not text:
        return False
    return any(any(ch.isalpha() for ch in m.group(0))
               for m in _SHARE_CODE_WINDOW_RE.finditer(text))


def _contains_long_token(text):
    """True when a whitespace-delimited token is a long opaque value:
    32+ alphanumeric chars once [.-_] separators are ignored
    ("AAAA…(20).BBBB…(20)" is a 40-char token, not two short ones).
    Checked per token so a hyphenated phrase never joins into one."""
    for tok in (text or "").split():
        compact = re.sub(r"[.\-_]", "", tok)
        if len(compact) >= 32 \
                and re.fullmatch(r"[A-Za-z0-9+/=]+", compact):
            return True
    return False


# Whole-word sensitive names for the free-text fragment check. Names
# are matched as whole words (so "authentication" does not match
# "auth") and must be followed by a value: "apiKey: hunter2",
# "apiKey hunter2", "token is hunter2" all count; a bare word with
# nothing after it does not.
_SENSITIVE_NAME_WORD_RE = re.compile(
    r"\b(api[_-]?key|apikey|token|secret|auth|password|passwd"
    r"|credential|signature)\b", re.IGNORECASE)
_FRAGMENT_VALUE_RE = re.compile(
    r"\s*(?:[:=]\s*)?(?:(?:is|was)\s+)?\S")


def _contains_credential_fragment(text):
    """True when text holds a sensitive name followed by a value
    (colon, equals, bare whitespace, or "is"/"was" in between)."""
    if not text:
        return False
    for m in _SENSITIVE_NAME_WORD_RE.finditer(text):
        if _FRAGMENT_VALUE_RE.match(text, m.end()):
            return True
    return False

MAX_NOTE_CHARS = 200

# Statuses a call record may carry. "ambiguous" is the E3 outcome where a
# POST may already have minted (timeout after send) — recorded, never
# retried by this module.
RECORD_STATUSES = ("ok", "failed", "ambiguous", "timeout", "refused")


def register_provider(name, cap, unit="calls"):
    """Register (or override) a provider in the quota table."""
    PROVIDERS[name] = {"cap": cap, "unit": unit}


# ---------------------------------------------------------------------------
# Typed errors — goat_errors when importable (live files dir on the path),
# else a local shim with the same .to_dict() shape, so this module works
# standalone in staging and landed alike. No new top-level error code is
# introduced: both errors are CONFIG_ERROR, the taxonomy's cap class
# (goat_errors.py: "Includes the OddsPapi 250/month cap being exceeded").
# ---------------------------------------------------------------------------
try:
    from goat_errors import make_error as _make_error
except Exception:  # pragma: no cover - staging has no goat_errors on path
    _make_error = None


class _LocalError:
    """Minimal AgentError-shaped stand-in for staging use."""

    def __init__(self, code, subtype, message, context=None,
                 retryable="ask-human"):
        if retryable not in ("yes", "no", "ask-human"):
            raise ValueError(
                f"retryable must be one of ('yes', 'no', 'ask-human'), "
                f"got {retryable!r}")
        self.code = code
        self.subtype = subtype
        self.message = message
        self.context = context or {}
        self.retryable = retryable
        self.timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self):
        # Same keys as goat_errors.AgentError.to_dict() — including
        # "default_action". This shim is only ever constructed with
        # CONFIG_ERROR (via _typed_error), so its default action is
        # the CONFIG_ERROR one; any other code gets a generic action
        # rather than the wrong code's text.
        action = ("stop the run; fix the configuration "
                  "(cap, key, threshold, category list) and re-run. "
                  "Includes the OddsPapi 250/month cap being exceeded."
                  if self.code == "CONFIG_ERROR" else
                  "stop the run; hand to the coordinator.")
        return {"code": self.code, "subtype": self.subtype,
                "message": self.message, "retryable": self.retryable,
                "default_action": action,
                "context": self.context, "timestamp": self.timestamp}


def _typed_error(subtype, message, context, retryable="ask-human"):
    if _make_error is not None:
        return _make_error("CONFIG_ERROR", subtype, message,
                           context=context, retryable=retryable)
    return _LocalError("CONFIG_ERROR", subtype, message, context=context,
                       retryable=retryable)


class QuotaExceededError(Exception):
    """Raised BEFORE a call that would exceed a provider's monthly cap.
    Carries the typed AgentError in .error so callers can record it in
    the manifest (same shape as run_manifest.CostCapExceededError)."""

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


class QuotaBaselineUnknownError(Exception):
    """Raised when a quota-consuming call is attempted and no
    month-to-date baseline resolves. Fail-closed: silently assuming zero
    is exactly how a quota gets blown. The message names the missing
    source and how to fix it."""

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


class RefusedEndpointError(Exception):
    """Raised when a caller tries to record /v4/account (or any other
    refused endpoint). The call must never be made and its output must
    never be logged — the refusal itself is recorded with status
    "refused" so the attempt leaves evidence."""

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


class QuotaFrozenError(Exception):
    """Raised BEFORE an OddsPapi call the quota freeze record refuses.
    The refusal name is the typed error subtype, one fault one name
    from the closed set below. No spend is recorded: the call was
    never made."""

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


class UnknownSpendReplacementError(Exception):
    """Raised BEFORE a same-purpose replacement call whose predecessor
    outcome is unknown (timeout or ambiguous) and no written
    double-spend acceptance was recorded first. The unknown charge
    stays charged either way."""

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


# Closed refusal names for the OddsPapi quota freeze. Consumers match
# the subtype exactly, never the prose. Renaming one keeps the old
# name mapped in the change that renames it.
FREEZE_REFUSAL_NAMES = (
    "oddspapi_quota_frozen",
    "oddspapi_quota_freeze_record_missing",
    "oddspapi_quota_freeze_malformed",
    "oddspapi_quota_freeze_month_mismatch",
    "oddspapi_quota_freeze_month_unrecorded",
    "oddspapi_quota_release_evidence_missing",
    "oddspapi_quota_release_allowance_missing",
    "oddspapi_quota_release_actor_missing",
    "oddspapi_quota_unknown_spend_replacement",
    "oddspapi_quota_daily_allowance_exceeded",
    "oddspapi_quota_prior_log_unreadable",
)

DEFAULT_QUOTA_BUDGET_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "oddspapi_quota_budget.json")


def validate_quota_freeze(budget, run_month, current_month=None):
    """Judge the freeze record in a quota budget document.

    Inputs: parsed budget dict, run month as YYYY-MM, and the real
    current month in Nigerian time (defaults to today). Output:
    (allowed, refusal_name, message). Failure behaviour is fail
    closed: a missing, malformed or month-mismatched record refuses,
    and missing never means released. The month judged is the later
    of the run month and the real current month, so a backdated run
    executed inside the frozen month still refuses, and a run dated
    in a released month executed later spends nothing under the old
    release. A judged month other than the budget month, before or
    after it, refuses as unrecorded, because one month position is
    never inferred from another and a future budget file must not
    lift the current month position early, and a run dated after
    the real current month refuses as unrecorded.
    """
    if not isinstance(budget, dict) \
            or budget.get("provider") != "oddspapi" \
            or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",
                                str(budget.get("month") or "")):
        return (False, "oddspapi_quota_freeze_malformed",
                "OddsPapi quota budget is malformed; refusing the call.")
    budget_month = budget["month"]
    if current_month is None:
        current_month = datetime.now(timezone.utc).astimezone(
            WAT).strftime("%Y-%m")
    if run_month > current_month:
        return (False, "oddspapi_quota_freeze_month_unrecorded",
                "OddsPapi quota position for %s is unrecorded; a "
                "future-dated run cannot spend under a future month "
                "position while %s is current. Refusing the call."
                % (run_month, current_month))
    judged_month = max(run_month, current_month)
    if judged_month != budget_month:
        return (False, "oddspapi_quota_freeze_month_unrecorded",
                "OddsPapi quota position for %s is unrecorded; the %s "
                "budget position is never inferred to another month. "
                "Refusing the call until a named owner records the "
                "%s position."
                % (judged_month, budget_month, judged_month))
    freeze = budget.get("quota_freeze")
    if not isinstance(freeze, dict):
        return (False, "oddspapi_quota_freeze_record_missing",
                "OddsPapi quota freeze record is missing for %s; "
                "missing never means released. Refusing the call."
                % run_month)
    if freeze.get("month") != budget_month:
        return (False, "oddspapi_quota_freeze_month_mismatch",
                "OddsPapi quota freeze month does not equal the budget "
                "month %s. Refusing the call." % budget_month)
    reason = freeze.get("reason")
    conditions = freeze.get("release_conditions")
    if freeze.get("provider") != "oddspapi" \
            or type(freeze.get("frozen")) is not bool \
            or not isinstance(reason, str) or not reason.strip() \
            or not isinstance(conditions, dict) \
            or "governing_daily_allowance" not in freeze \
            or "released_by" not in freeze \
            or "released_at" not in freeze:
        return (False, "oddspapi_quota_freeze_malformed",
                "OddsPapi quota freeze record for %s is malformed; "
                "frozen must be exactly true or false. Refusing the "
                "call." % run_month)
    for key in ("board_proof", "lawful_sharp_producer"):
        entry = conditions.get(key)
        if not isinstance(entry, dict) \
                or "evidence_pointer" not in entry:
            return (False, "oddspapi_quota_freeze_malformed",
                    "OddsPapi quota freeze release condition %s is "
                    "malformed. Refusing the call." % key)
    if freeze["frozen"]:
        if freeze["governing_daily_allowance"] is not None \
                or freeze["released_by"] or freeze["released_at"]:
            return (False, "oddspapi_quota_freeze_malformed",
                    "OddsPapi quota freeze record for %s carries "
                    "release fields while frozen. Refusing the call."
                    % run_month)
        return (False, "oddspapi_quota_frozen",
                "OddsPapi quota is frozen for %s. %s No quota call "
                "was made and no spend was recorded."
                % (run_month, reason.strip()))
    for key in ("board_proof", "lawful_sharp_producer"):
        pointer = conditions[key]["evidence_pointer"]
        if not isinstance(pointer, str) or not pointer.strip():
            return (False, "oddspapi_quota_release_evidence_missing",
                    "OddsPapi quota release condition %s has no "
                    "evidence pointer; an entry with no pointer counts "
                    "as unmet. Refusing the call." % key)
    allowance = freeze["governing_daily_allowance"]
    if type(allowance) is not int or allowance < 1 or allowance > 250:
        return (False, "oddspapi_quota_release_allowance_missing",
                "OddsPapi quota release names no governing daily "
                "allowance; silence is not approval. Refusing the "
                "call.")
    released_by = freeze["released_by"]
    released_at = freeze["released_at"]
    try:
        parsed_at = datetime.fromisoformat(
            str(released_at).replace("Z", "+00:00"))
    except ValueError:
        parsed_at = None
    if not isinstance(released_by, str) or not released_by.strip() \
            or parsed_at is None or parsed_at.tzinfo is None \
            or parsed_at > datetime.now(timezone.utc):
        return (False, "oddspapi_quota_release_actor_missing",
                "OddsPapi quota release names no releaser or no "
                "release time. Refusing the call.")
    return (True, None, "")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _month_of(run_date):
    return (run_date or "")[:7]


def _pre_split_endpoint(endpoint):
    """The string to feed urlsplit. A leading double slash is a path
    spelling ("//v4/account"), not a scheme-relative URL — urlsplit
    would read "v4" as a host and return path "/account". Collapse
    leading slashes when there is no "://" scheme marker."""
    raw = str(endpoint)
    if "://" not in raw:
        raw = re.sub(r"^/+", "/", raw)
    return raw


def _parse_query_params(endpoint):
    """Decoded (name, value) pairs from an endpoint's query string.
    Returns [] when there is no query. A query that cannot be parsed
    at all is reported as None so the caller can drop it."""
    try:
        query = urlsplit(_pre_split_endpoint(endpoint)).query
    except ValueError:
        return None
    if not query:
        return []
    try:
        return parse_qsl(query, keep_blank_values=True)
    except ValueError:
        return None


def _redact_endpoint(endpoint):
    """Strip credentials from a recorded endpoint. Rebuilds the URL
    with urllib.parse so encoded names, a second '?', ';' separators
    and userinfo cannot smuggle a secret past the redactor:
    * userinfo (https://key@host/...) is dropped;
    * the path is URL-decoded before splitting, so an encoded
      "orders%2Fshare%2F<code>" is caught, not recorded verbatim;
    * any path segment after 'orders/share' is the share code — redacted;
    * any path segment carrying a share-code-shaped substring or a
      long opaque token is redacted;
    * every query param whose decoded name is sensitive is redacted,
      whatever its value — and so is any value carrying a credential
      fragment, a share code, or a long token;
    * an unparseable query is dropped entirely.
    The fragment is always dropped."""
    if not endpoint:
        return endpoint
    try:
        parts = urlsplit(_pre_split_endpoint(endpoint))
    except ValueError:
        return "<unparseable endpoint>"
    # Decode the path BEFORE splitting: an encoded slash (%2F) must
    # not hide a segment from the checks below.
    path = unquote(parts.path or "")
    segments = path.split("/")
    redacted_segments = []
    after_share = False
    for seg in segments:
        if after_share and seg:
            redacted_segments.append("<redacted>")
            continue
        if seg and (_contains_share_code(seg)
                    or _contains_long_token(seg)):
            redacted_segments.append("<redacted>")
            continue
        redacted_segments.append(seg)
        if seg == "share" and len(redacted_segments) >= 2 \
                and redacted_segments[-2] == "orders":
            after_share = True
    path = "/".join(redacted_segments)
    params = _parse_query_params(endpoint)
    if params is None:
        query = ""
    else:
        # safe="<>" keeps the <redacted> marker literal — urlencode
        # would otherwise percent-encode it to %3Credacted%3E, which
        # the validator's per-param check would not recognise.
        query = urlencode([(name, _redacted_param_value(name, value))
                           for name, value in params], safe="<>")
    # Rebuild without userinfo and without a fragment.
    netloc = parts.hostname or ""
    try:
        port = parts.port
    except ValueError:
        port = None
    if port:
        netloc = f"{netloc}:{port}"
    return urlunsplit((parts.scheme, netloc, path, query, ""))


def _redacted_param_value(name, value):
    """The value to record for one query param. A sensitive NAME is
    always redacted. A value that itself carries a key-like fragment,
    a share code, or a long opaque token (e.g. the tail of a second
    '?' landing in an innocent param's value, or an arbitrary secret
    passed as ?from=SECRET) is redacted too — a legitimate value
    never looks like that."""
    if _is_sensitive_param_name(name):
        return "<redacted>"
    if _contains_credential_fragment(value) \
            or _contains_share_code(value) \
            or _contains_long_token(value):
        return "<redacted>"
    return value


def _normalize_endpoint_path(endpoint):
    """The path of an endpoint, normalised for the /v4/account check:
    URL-decoded, duplicate slashes collapsed, dot segments removed,
    backslashes treated as slashes, trailing slash stripped, leading
    slash added, surrounding whitespace/control chars stripped.
    Full URLs, encoded forms, dot-segment forms and missing-slash
    forms all normalise to the same path."""
    raw = _pre_split_endpoint(endpoint)
    raw = raw.strip(" \t\r\n\x00\x0b\x0c")
    try:
        path = urlsplit(raw).path or ""
    except ValueError:
        path = raw.split("?", 1)[0].split("#", 1)[0]
    path = unquote(path)
    path = path.replace("\\", "/")
    # A ";" starts a path parameter (RFC 3986) — some servers strip
    # it, so the check strips it too.
    path = path.split(";", 1)[0]
    path = re.sub(r"/+", "/", path)
    # Dot-segment removal (RFC 3986): "/v4/./account" is "/v4/account"
    # to any server or proxy that normalises paths.
    path = posixpath.normpath(path)
    if path in ("", "."):
        path = "/"
    if not path.startswith("/"):
        path = "/" + path
    path = path.strip(" \t\r\n\x00\x0b\x0c").rstrip("/") or "/"
    return path.lower()


def _is_account_endpoint(endpoint):
    """True when the endpoint is /v4/account (or a path ending in it,
    or anything under it), in any spelling: case, full URL, double
    slash, percent-encoding, trailing slash, missing leading slash.
    There is no legitimate /v4/account/* endpoint — anything under
    it is the account resource, refused the same way."""
    path = _normalize_endpoint_path(endpoint)
    return (path == "/v4/account" or path.endswith("/v4/account")
            or path.startswith("/v4/account/"))


def _endpoint_path(endpoint):
    """The path part of an endpoint (no query, no fragment)."""
    if not endpoint:
        return ""
    return _normalize_endpoint_path(endpoint)


def _classify_oddspapi(endpoint):
    """Return (kind, quota_cost) for an OddsPapi endpoint. /v4/account
    raises RefusedEndpointError. Unknown /v4/* paths are assumed
    quota-consuming (fail-closed)."""
    path = _endpoint_path(endpoint)
    if _is_account_endpoint(endpoint):
        raise RefusedEndpointError(_typed_error(
            "oddspapi_account_refused",
            "Refusing /v4/account: it returns the API key in its response "
            "body — never call it and never log its raw output.",
            context={"endpoint": path}, retryable="no"))
    if path in ODDSPAPI_ENDPOINTS:
        return ODDSPAPI_ENDPOINTS[path]
    return ("unknown", 1)


def _read_json_file(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _read_jsonl_records(path):
    """Return (records, skipped): malformed lines are COUNTED, not
    silently skipped — a ledger with malformed lines is refused as a
    baseline source (see resolve_baseline)."""
    records = []
    skipped = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                skipped += 1
    return records, skipped


def _nonneg_int(v):
    """A non-negative int, or None. Floats and bools are NOT ints here:
    a float or bool baseline/quota_cost is a caller bug, not a value
    to round or accept (bool is an int subclass in Python)."""
    if type(v) is int and v >= 0:
        return v
    return None


def _coerce_int_or_none(v, field):
    """http_status / duration_ms must be an int or None; a string or
    float is a caller bug — raise, never silently coerce. The error
    never embeds the value: it may itself be a code."""
    if v is None or type(v) is int:
        return v
    raise ValueError(f"{field} must be an int or None")


def _validate_event_id(event_id):
    """The pipeline's unique key is always sr:match:<digits> (plan
    rule). Anything else in event_id is a caller bug — or a share code
    smuggled into the wrong field. The error never embeds the value:
    it may itself be the secret (CLI stderr is routinely captured)."""
    if event_id is None:
        return None
    if not isinstance(event_id, str) \
            or not re.fullmatch(r"sr:match:\d+", event_id):
        raise ValueError(
            "event_id must be sr:match:<digits> — never put a code or "
            "any other value in event_id")
    return event_id


def _validate_fixture_id(fixture_id):
    """OddsPapi fixture ids are exactly id<digits> (e.g.
    id1000002371945434). Anything else — a long opaque token, a
    key-shaped string, a code — is a caller bug. The error never
    embeds the value."""
    if fixture_id is None:
        return None
    if not isinstance(fixture_id, str) \
            or not re.fullmatch(r"id\d+", fixture_id):
        raise ValueError(
            "fixture_id must be id<digits> — never put a code, key or "
            "other value in fixture_id")
    return fixture_id


def _validate_kind(kind):
    """kind is a short lowercase tag (discovery, live, history,
    catalogue, unknown, call, refused_call). Uppercase, long opaque
    tokens and code-shaped substrings are caller bugs. The error
    never embeds the value."""
    if kind is None:
        return None
    if not isinstance(kind, str) \
            or not re.fullmatch(r"[a-z0-9_-]{1,32}", kind) \
            or _contains_share_code(kind) \
            or _contains_long_token(kind):
        raise ValueError(
            "kind must be a short lowercase tag — never put a code, "
            "key or other value in kind")
    return kind


def _scrub_note(note):
    """Fail-closed scrub for the free-text note field. A note is a
    short human phrase ("code minted", "POST timed out after send");
    it must never carry a share code, a credential fragment, or a
    long opaque token. Violations raise ValueError — the caller fixes
    the note, the module never silently truncates or stores it. The
    errors never embed the note: it may itself be the secret."""
    if note is None:
        return None
    if not isinstance(note, str):
        raise ValueError("note must be a string or None")
    if len(note) > MAX_NOTE_CHARS:
        raise ValueError(
            f"note is {len(note)} chars (max {MAX_NOTE_CHARS}): keep "
            f"notes short — long text is where keys and bodies leak in")
    if _contains_share_code(note):
        raise ValueError(
            "note carries a share-code-shaped token (6 uppercase "
            "alphanumerics) — never put a code in a note; codes live "
            "in the booking journal only")
    if _contains_credential_fragment(note):
        raise ValueError(
            "note carries a key-like fragment — never put credentials "
            "in a note")
    if _contains_long_token(note):
        raise ValueError(
            "note carries a long opaque token (>=32 chars) — never put "
            "keys or tokens in a note")
    return note


def _pacing_warnings_for(records):
    """History calls less than the 5 s rate limit apart. Records with
    a missing or unparseable timestamp are reported as malformed and
    skipped — never a crash (a hand-edited log must not break the
    summary). Defensive .get() throughout: a record missing a key
    must not raise KeyError here — the validator flags it."""
    warns = []
    last = None
    for r in records:
        if r.get("provider") != "oddspapi" or r.get("kind") != "history":
            continue
        try:
            ts = datetime.fromisoformat(r.get("timestamp_utc"))
        except (ValueError, TypeError):
            warns.append({"seq": r.get("seq"),
                          "event_id": r.get("event_id"),
                          "malformed_timestamp": True,
                          "message": "history record has a missing or "
                                     "unparseable timestamp_utc; pacing "
                                     "not auditable"})
            continue
        if last is not None:
            try:
                gap = (ts - last[0]).total_seconds()
            except TypeError:
                warns.append({"seq": r.get("seq"),
                              "event_id": r.get("event_id"),
                              "malformed_timestamp": True,
                              "message": "history timestamps mix naive "
                                         "and aware values; pacing not "
                                         "auditable"})
                continue
            if gap < ODDSPAPI_HISTORY_RATE_LIMIT_SECONDS:
                warns.append(
                    {"seq": r.get("seq"), "event_id": r.get("event_id"),
                     "gap_seconds": round(gap, 2),
                     "limit_seconds": ODDSPAPI_HISTORY_RATE_LIMIT_SECONDS,
                     "message": "history calls less than 5 s apart"})
        last = (ts, r.get("seq"))
    return warns


def _record_identity(record):
    """Identity of one call record for merge dedup: every field except
    "seq" (seq is re-assigned on merge). Two records with the same
    identity are the same call recorded twice — e.g. a counter loaded
    from the log via from_call_log() and written again."""
    return tuple(sorted((k, _jsonable(v)) for k, v in record.items()
                        if k != "seq"))


def _jsonable(value):
    """A hashable stand-in for a JSON value (records are JSON-shaped)."""
    if isinstance(value, dict):
        return tuple(sorted((k, _jsonable(v)) for k, v in value.items()))
    if isinstance(value, list):
        return tuple(_jsonable(v) for v in value)
    return value


def _merge_records(existing, new):
    """Merge two record lists for one run date (M1, security review
    2 Dec 2026): existing file records first, then this counter's
    records that are not already present (full-record dedup, so a
    counter re-loaded from the log never duplicates its own records).
    Returns the merged list re-sequenced 1..N in file order."""
    seen = set()
    merged = []
    for rec in list(existing) + list(new):
        key = _record_identity(rec)
        if key in seen:
            continue
        seen.add(key)
        merged.append(dict(rec))
    for i, rec in enumerate(merged, start=1):
        rec["seq"] = i
    return merged


def _summarize_records(records):
    """The record-derived part of the summary, computed from the
    records alone. summary() and validate_call_log() share this one
    implementation, so a tampered summary cannot pass validation.
    Defensive .get() throughout: a structurally incomplete record
    must produce a validator problem, never a KeyError here."""
    by_provider = {}
    for r in records:
        p = by_provider.setdefault(r.get("provider"), {
            "total": 0, "ok": 0, "failed": 0, "ambiguous": 0,
            "timeout": 0, "refused": 0, "quota_consumed": 0})
        p["total"] += 1
        if r.get("status") in p:
            p[r.get("status")] += 1
        p["quota_consumed"] += r.get("quota_cost") or 0
    free = sum(1 for r in records
               if r.get("provider") == "oddspapi"
               and (r.get("quota_cost") or 0) == 0
               and r.get("status") != "refused")
    failures = [{"seq": r.get("seq"), "provider": r.get("provider"),
                 "endpoint": r.get("endpoint"),
                 "status": r.get("status"),
                 "event_id": r.get("event_id"), "note": r.get("note")}
                for r in records if r.get("status") != "ok"]
    return {"total_calls": len(records),
            "calls_by_provider": by_provider,
            "free_calls_this_run": {"oddspapi": free},
            "pacing_warnings": _pacing_warnings_for(records),
            "failures": failures}


def _baseline_stale(updated_at, run_date):
    """True when the root ledger's updated_at is more than 48 h older
    than the run date. The cron advances the ledger after every run,
    so a ledger that old means the advance step failed and the
    baseline undercounts. None when there is no updated_at to judge."""
    if not updated_at:
        return None
    try:
        updated = datetime.fromisoformat(
            str(updated_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    # Run start is midnight WAT (the pipeline's timezone), not UTC —
    # a UTC-midnight comparison understates the ledger's age by an
    # hour at the 48 h boundary.
    try:
        run_start = datetime.fromisoformat(run_date).replace(tzinfo=WAT)
    except ValueError:
        return None
    return (run_start - updated).total_seconds() > 48 * 3600


# ---------------------------------------------------------------------------
# CallCounter
# ---------------------------------------------------------------------------
class CallCounter:
    """Per-run call counter. One instance per run (one run_date).

    Records are kept in memory and written to call_log_<date>.json in
    the run folder on write_call_log(). The month-to-date baseline is
    resolved once, lazily, from the first available source (see the
    module docstring); it is the usage BEFORE this run, so the cap
    check is baseline + this run's recorded quota calls.
    """

    def __init__(self, run_date, run_dir=None, month_to_date=None,
                 root_ledger_path=DEFAULT_ROOT_LEDGER,
                 jsonl_ledger_path=None, baselines=None):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date or ""):
            raise ValueError(
                f"run_date must be YYYY-MM-DD, got {run_date!r}")
        try:
            datetime.strptime(run_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError(
                f"run_date must be a real calendar date, got "
                f"{run_date!r}")
        self.run_date = run_date
        self.month = _month_of(run_date)
        self.run_dir = run_dir
        if month_to_date is not None \
                and _nonneg_int(month_to_date) is None:
            raise ValueError(
                f"month_to_date must be a non-negative int, got "
                f"{month_to_date!r}")
        self._explicit_mtd = month_to_date
        self._root_ledger_path = root_ledger_path
        self._jsonl_ledger_path = jsonl_ledger_path
        # The freeze record lives in the quota budget file beside
        # this module. There is deliberately no constructor
        # parameter for its path: a caller that could point the
        # guard at a fake released budget could spend through the
        # freeze. Tests substitute the module constant.
        # Per-provider explicit baselines, e.g. {"odds_api": 1234}.
        # The OddsPapi baseline is NOT shared with other providers: the
        # 13 calls in the root ledger are OddsPapi calls, not The Odds
        # API credits. An invalid baseline value (negative, float,
        # bool) is a caller bug — raise, never silently drop it.
        self._provider_mtd = {}
        for k, v in (baselines or {}).items():
            if _nonneg_int(v) is None:
                raise ValueError(
                    f"baselines[{k!r}] must be a non-negative int, got "
                    f"{v!r}")
            self._provider_mtd[k] = v
        self._baseline = None          # (mtd, source) once resolved
        self._baseline_resolved = False
        self.double_spend_acceptances = []
        self._baseline_updated_at = None  # root ledger updated_at_utc
        self.records = []

    # -- baseline ----------------------------------------------------------
    def resolve_baseline(self):
        """Return (month_to_date, source) or (None, 'not_available').

        Sources, first hit wins: explicit month_to_date; the root cost
        ledger (month must match the run's month); the JSONL ledger
        (seed + recorded quota calls for the month)."""
        if self._baseline_resolved:
            return self._baseline
        self._baseline_resolved = True
        if self._explicit_mtd is not None:
            self._baseline = (self._explicit_mtd, "explicit")
            return self._baseline
        root = self._root_ledger_path
        if root and os.path.exists(root):
            try:
                doc = _read_json_file(root)
                if isinstance(doc, dict) and doc.get("month") == self.month:
                    mtd = _nonneg_int(
                        doc.get("oddspapi_calls_month_to_date"))
                    if mtd is not None:
                        self._baseline_updated_at = doc.get(
                            "updated_at_utc")
                        self._baseline = (mtd, f"root_ledger:{root}")
                        return self._baseline
            except (OSError, ValueError):
                pass
        jl = self._jsonl_ledger_path
        if jl and os.path.exists(jl):
            try:
                records, skipped = _read_jsonl_records(jl)
                # A ledger with malformed lines is refused as a source:
                # silently skipping lines undercounts the baseline.
                if skipped:
                    raise ValueError(
                        f"JSONL ledger {jl} has {skipped} malformed "
                        f"line(s); refusing it as a baseline source")
                total = 0
                seeds = 0
                seen = False
                for r in records:
                    if not isinstance(r, dict) \
                            or r.get("month") != self.month:
                        continue
                    seen = True
                    if r.get("kind") == "seed":
                        seeds += 1
                        seed_calls = _nonneg_int(r.get("quota_calls"))
                        if seed_calls is None:
                            raise ValueError(
                                "JSONL seed has a bad quota_calls value")
                        total += seed_calls
                    else:
                        cost = _nonneg_int(r.get("quota_cost"))
                        if cost is None:
                            raise ValueError(
                                "JSONL record has a bad quota_cost value")
                        total += cost
                # A JSONL ledger with no seed for the month invents a
                # zero baseline (history-only files do this) — refuse
                # it. Two seeds for one month would double-count —
                # refuse that too.
                if seen and seeds == 1:
                    self._baseline = (total, f"jsonl_ledger:{jl}")
                    return self._baseline
            except (OSError, ValueError):
                pass
        self._baseline = (None, "not_available")
        return self._baseline

    def month_to_date_before_run(self):
        """Baseline usage before this run, or None when unknown."""
        return self.resolve_baseline()[0]

    def month_to_date_for(self, provider):
        """Month-to-date baseline for one provider, or None when
        unknown. The OddsPapi baseline resolves from the ledger chain;
        every other capped provider needs an explicit baselines entry
        — one provider's usage is never read as another's."""
        if provider in self._provider_mtd:
            return self._provider_mtd[provider]
        if provider == "oddspapi":
            return self.resolve_baseline()[0]
        return None

    def baseline_source_for(self, provider):
        """Where month_to_date_for(provider) came from."""
        if provider in self._provider_mtd:
            return "explicit"
        if provider == "oddspapi":
            return self.resolve_baseline()[1]
        return "not_available"

    # -- recording ---------------------------------------------------------
    def record(self, provider, endpoint, kind=None, event_id=None,
               fixture_id=None, quota_cost=None, status="ok",
               http_status=None, duration_ms=None, note=None):
        """Record one outbound call. Returns the record dict.

        quota_cost defaults by classification: OddsPapi endpoints by
        the /v4/* table (unknown paths assumed quota-consuming); other
        CAPPED providers default to 1 per call; unmetered providers
        default to 0. An explicit quota_cost below the classified
        cost (OddsPapi) or below zero (any provider) is a caller bug
        and raises ValueError — a caller must never be able to
        understate a call's cost.

        /v4/account is refused for EVERY provider, not just OddsPapi
        (the refusal is recorded with status "refused" and
        RefusedEndpointError is raised).

        Free-text fields are scrubbed fail-closed: event_id must be
        sr:match:<digits>; fixture_id/kind must not be a share code;
        note must be a short phrase with no code, credential fragment
        or long token (ValueError otherwise). http_status and
        duration_ms must be ints or None.

        THIS METHOD PERFORMS NO QUOTA GATING. A caller that only
        records can silently exceed the cap — use record_checked()
        for quota-consuming calls, or call
        check_before_quota_call() first.
        """
        if provider not in PROVIDERS:
            raise ValueError(
                f"unknown provider {provider!r}; register it with "
                f"register_provider() first (known: {sorted(PROVIDERS)})")
        if status not in RECORD_STATUSES:
            raise ValueError(
                f"unknown record status {status!r}; expected one of "
                f"{sorted(RECORD_STATUSES)}")
        redacted = _redact_endpoint(endpoint)
        if _is_account_endpoint(endpoint):
            rec = self._append(provider, redacted, "refused_call",
                               event_id, fixture_id, 0, "refused",
                               http_status, duration_ms, note)
            raise RefusedEndpointError(_typed_error(
                "oddspapi_account_refused",
                "Refusing /v4/account: it returns the API key in its "
                "response body — never call it and never log its raw "
                "output.",
                context={"endpoint": _endpoint_path(endpoint)},
                retryable="no"))
        if provider == "oddspapi":
            auto_kind, auto_cost = _classify_oddspapi(redacted)
            # kind is DERIVED from the endpoint, not caller-set: a
            # caller that relabels a history pull as "live" would
            # evade the pacing audit and the history-after-exhaustion
            # flag. A matching kind is accepted (same value).
            if kind is not None and kind != auto_kind:
                raise ValueError(
                    f"kind {kind!r} contradicts the OddsPapi "
                    f"classification {auto_kind!r} for {redacted!r} — "
                    f"kind is derived from the endpoint")
            kind = auto_kind
            quota_cost = auto_cost if quota_cost is None else quota_cost
        elif PROVIDERS[provider]["cap"] is not None:
            kind = kind or "call"
            quota_cost = 1 if quota_cost is None else quota_cost
        else:
            kind = kind or "call"
            quota_cost = 0 if quota_cost is None else quota_cost
        # Type check BEFORE any floor comparison: a non-numeric cost
        # must raise ValueError, not TypeError from the comparison.
        if type(quota_cost) is not int or quota_cost < 0:
            raise ValueError(
                f"quota_cost must be a non-negative int, got "
                f"{quota_cost!r}")
        if provider == "oddspapi" and quota_cost < auto_cost:
            raise ValueError(
                f"quota_cost {quota_cost} is below the classified "
                f"cost {auto_cost} for {redacted!r} — a caller must "
                f"never understate a call's cost")
        # The same floor for every OTHER capped provider: an explicit
        # quota_cost of 0 would otherwise defeat the cap exactly as
        # understating an OddsPapi cost would.
        if provider != "oddspapi" \
                and PROVIDERS[provider]["cap"] is not None \
                and quota_cost < 1:
            raise ValueError(
                f"quota_cost must be >= 1 for a capped provider "
                f"({provider}), got {quota_cost}")
        return self._append(provider, redacted, kind, event_id, fixture_id,
                            quota_cost, status, http_status,
                            duration_ms, note)

    def record_checked(self, provider, endpoint, **kwargs):
        """Check the quota guard, THEN record — the pattern wrap
        points should use for quota-consuming calls. Raises
        QuotaExceededError / QuotaBaselineUnknownError before the
        record is made (the refused call is never recorded — it was
        never made). A /v4/account attempt IS recorded as a refusal
        before the error propagates. For unmetered providers the
        check is a no-op and this behaves like record()."""
        try:
            self.check_before_quota_call(
                provider, endpoint, quota_cost=kwargs.get("quota_cost"),
                event_id=kwargs.get("event_id"),
                fixture_id=kwargs.get("fixture_id"),
                double_spend_acceptance=kwargs.pop(
                    "double_spend_acceptance", None))
        except RefusedEndpointError:
            # record() appends the refusal and raises again.
            self.record(provider, endpoint, **kwargs)
        return self.record(provider, endpoint, **kwargs)

    def _append(self, provider, endpoint, kind, event_id, fixture_id,
                quota_cost, status, http_status, duration_ms, note):
        event_id = _validate_event_id(event_id)
        fixture_id = _validate_fixture_id(fixture_id)
        kind = _validate_kind(kind)
        note = _scrub_note(note)
        http_status = _coerce_int_or_none(http_status, "http_status")
        duration_ms = _coerce_int_or_none(duration_ms, "duration_ms")
        now_utc = datetime.now(timezone.utc)
        rec = {
            "seq": len(self.records) + 1,
            "run_date": self.run_date,
            "timestamp_utc": now_utc.isoformat(),
            "timestamp_wat": now_utc.astimezone(WAT).isoformat(),
            "provider": provider,
            "endpoint": endpoint,
            "kind": kind,
            "event_id": event_id,
            "fixture_id": fixture_id,
            "quota_cost": int(quota_cost),
            "quota_consuming": int(quota_cost) > 0,
            "status": status,
            "http_status": http_status,
            "duration_ms": duration_ms,
            "note": note,
        }
        self.records.append(rec)
        return rec

    # -- quota guard -------------------------------------------------------
    def remaining(self, provider="oddspapi"):
        """Quota remaining this month AFTER this run's recorded calls,
        or None when the baseline is unknown."""
        info = PROVIDERS[provider]
        if info["cap"] is None:
            return None
        mtd = self.month_to_date_for(provider)
        if mtd is None:
            return None
        return info["cap"] - (mtd + self.quota_consumed_this_run(provider))

    def quota_consumed_this_run(self, provider="oddspapi"):
        """Quota units consumed by this run's recorded calls. Unknown
        outcomes (timeout, ambiguous) stay charged in full: the
        provider may already have counted the call, and freeing the
        charge would invent allowance."""
        return sum(r.get("quota_cost") or 0 for r in self.records
                   if r.get("provider") == provider)

    def unknown_spend_this_run(self, provider="oddspapi"):
        """Quota units whose outcome is unknown this run. Printed
        separately from answered spend, never folded into it, and
        already included in quota_consumed_this_run."""
        return sum(r.get("quota_cost") or 0 for r in self.records
                   if r.get("provider") == provider
                   and r.get("status") in ("timeout", "ambiguous"))

    def allow(self, provider="oddspapi"):
        """True when at least one quota unit remains — the pre-call
        check. Unknown baseline is NOT allowed (fail-closed)."""
        rem = self.remaining(provider)
        return rem is not None and rem > 0

    def _check_quota_freeze(self, endpoint):
        """Refuse an OddsPapi call the freeze record does not allow.

        This sits in the counted guard both transports call before a
        request leaves the machine, so a caller that forgets a
        counter still cannot spend. An unreadable budget file refuses
        as malformed, never as released. Returns the governing daily
        allowance on a complete release record, else None."""
        try:
            budget = _read_json_file(DEFAULT_QUOTA_BUDGET_PATH)
        except (OSError, ValueError, TypeError):
            budget = None
        allowed, name, message = validate_quota_freeze(
            budget, self.month)
        if not allowed:
            raise QuotaFrozenError(_typed_error(
                name, message,
                context={"provider": "oddspapi", "month": self.month,
                         "endpoint": _endpoint_path(endpoint)},
                retryable="no"))
        freeze = budget.get("quota_freeze") if isinstance(budget, dict) \
            else None
        if isinstance(freeze, dict) and freeze.get("frozen") is False:
            return freeze.get("governing_daily_allowance")
        return None

    @staticmethod
    def _prior_record_valid(rec):
        """One prior record carries provable spend fields.

        A parseable log with a garbage timestamp, a missing or
        non-integer quota cost or an unknown status proves nothing
        about earlier spend, so it is unreadable for guard
        purposes. Records written by write_call_log always pass."""
        if rec.get("provider") not in PROVIDERS \
                or rec.get("status") not in RECORD_STATUSES \
                or type(rec.get("quota_cost")) is not int \
                or rec.get("quota_cost") < 0 \
                or not isinstance(rec.get("endpoint"), str) \
                or not rec.get("endpoint").strip() \
                or not re.fullmatch(
                    r"\d{4}-\d{2}-\d{2}",
                    str(rec.get("run_date") or "")):
            return False
        try:
            _validate_event_id(rec.get("event_id"))
            _validate_fixture_id(rec.get("fixture_id"))
            if rec.get("provider") == "oddspapi" \
                    and rec.get("status") != "refused":
                _kind, floor = _classify_oddspapi(rec["endpoint"])
                if rec["quota_cost"] < floor:
                    return False
        except (ValueError, RefusedEndpointError):
            return False
        for field in ("timestamp_wat", "timestamp_utc"):
            try:
                stamp = datetime.fromisoformat(
                    str(rec.get(field) or "").replace("Z", "+00:00"))
            except ValueError:
                continue
            if stamp.tzinfo is not None:
                return True
        return False

    def _prior_call_records(self):
        """Records already in nearby call logs, read only.

        An unknown spend from an earlier process must still block a
        replacement in this one, and rotating the claimed run date
        or run folder must not hide it, so the guard reads every
        call log in this run folder, in sibling run folders and
        in the canonical daily-runs root, so rotating the run tree
        or dropping the run folder cannot hide canonical spend.
        An existing log that cannot be read, parsed or validated
        refuses the call by name before any spend; only a
        genuinely absent log means no prior records."""
        candidates = set(glob.glob(os.path.join(
            os.path.dirname(DEFAULT_ROOT_LEDGER), "*",
            "call_log_*.json")))
        if self.run_dir:
            run_dir = os.path.abspath(self.run_dir)
            candidates.update(glob.glob(os.path.join(
                run_dir, "call_log_*.json")))
            candidates.update(glob.glob(os.path.join(
                os.path.dirname(run_dir), "*", "call_log_*.json")))
        records = []
        for path in sorted(candidates):
            try:
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError):
                raise QuotaFrozenError(_typed_error(
                    "oddspapi_quota_prior_log_unreadable",
                    "Refusing the OddsPapi call: the prior call log "
                    "%s exists but cannot be read, so earlier spend "
                    "cannot be proven. No call was made."
                    % os.path.basename(path),
                    context={"provider": "oddspapi",
                             "month": self.month,
                             "prior_log": os.path.basename(path)},
                    retryable="no"))
            prior = doc.get("records") if isinstance(doc, dict) \
                else None
            if not isinstance(prior, list) or not all(
                    isinstance(r, dict) for r in prior) \
                    or not all(self._prior_record_valid(r)
                               for r in prior):
                raise QuotaFrozenError(_typed_error(
                    "oddspapi_quota_prior_log_unreadable",
                    "Refusing the OddsPapi call: the prior call log "
                    "%s carries no readable records, so earlier "
                    "spend cannot be proven. No call was made."
                    % os.path.basename(path),
                    context={"provider": "oddspapi",
                             "month": self.month,
                             "prior_log": os.path.basename(path)},
                    retryable="no"))
            records.extend(prior)
        return records

    @staticmethod
    def _spent_on_real_day(records, real_day):
        """Quota cost in records spent on one real Nigerian day.

        Judged by record timestamp in Nigerian time, never by the
        claimed run date, so rotating the run date cannot reset a
        daily allowance. Identical records seen twice, once in this
        counter and once in its prior log, count once."""
        seen = set()
        total = 0
        for rec in records:
            if rec.get("provider") != "oddspapi":
                continue
            key = json.dumps(rec, sort_keys=True, default=str)
            if key in seen:
                continue
            seen.add(key)
            spent_day = None
            for field in ("timestamp_wat", "timestamp_utc"):
                try:
                    stamp = datetime.fromisoformat(
                        str(rec.get(field) or "").replace(
                            "Z", "+00:00"))
                except ValueError:
                    continue
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=WAT)
                spent_day = stamp.astimezone(WAT).strftime(
                    "%Y-%m-%d")
                break
            if spent_day is None:
                spent_day = rec.get("run_date")
            if spent_day == real_day:
                cost = rec.get("quota_cost")
                total += cost if type(cost) is int and cost > 0 else 0
        return total

    def _check_unknown_spend_replacement(
            self, endpoint, event_id, fixture_id,
            double_spend_acceptance):
        """Refuse a same-purpose replacement after unknown spend.

        Purpose identity is field by field: same endpoint path and
        the same event or fixture identity. Where the two calls
        carry no comparable identity field, sameness cannot be
        disproven, so any unknown spend on that endpoint blocks
        the call. A written
        acceptance, scrubbed like a note and bound to the
        predecessor it authorises, recorded before the call lets it
        proceed; the unknown charge stands either way."""
        event_id = _validate_event_id(event_id)
        fixture_id = _validate_fixture_id(fixture_id)
        path = _endpoint_path(endpoint)
        predecessor = None
        for rec in list(self.records) + self._prior_call_records():
            if rec.get("provider") != "oddspapi" \
                    or rec.get("status") not in ("timeout", "ambiguous") \
                    or _endpoint_path(rec.get("endpoint")) != path:
                continue
            same_event = event_id is not None \
                and rec.get("event_id") == event_id
            same_fixture = fixture_id is not None \
                and rec.get("fixture_id") == fixture_id
            comparable = (event_id is not None
                          and rec.get("event_id") is not None) \
                or (fixture_id is not None
                    and rec.get("fixture_id") is not None)
            if same_event or same_fixture or not comparable:
                predecessor = rec
                break
        if predecessor is None:
            return
        if isinstance(double_spend_acceptance, str) \
                and double_spend_acceptance.strip():
            # Recorded before the call counts, never reconstructed
            # afterwards from the counter. Persisted in the call log.
            self.double_spend_acceptances.append({
                "endpoint": path, "event_id": event_id,
                "fixture_id": fixture_id,
                "predecessor_seq": predecessor.get("seq"),
                "acceptance": _scrub_note(
                    double_spend_acceptance.strip()),
                "recorded_at_wat": datetime.now(timezone.utc)
                .astimezone(WAT).isoformat()})
            return
        raise UnknownSpendReplacementError(_typed_error(
            "oddspapi_quota_unknown_spend_replacement",
            "Refusing a replacement OddsPapi call for %s: the "
            "predecessor outcome is unknown and may already have "
            "been charged. A written double-spend acceptance "
            "recorded before the call is required." % path,
            context={"provider": "oddspapi", "month": self.month,
                     "endpoint": path, "event_id": event_id,
                     "fixture_id": fixture_id,
                     "predecessor_seq": predecessor.get("seq")},
            retryable="no"))

    def check_before_quota_call(self, provider, endpoint, quota_cost=None,
                                event_id=None, fixture_id=None,
                                double_spend_acceptance=None):
        """The loud pre-call guard. Call BEFORE a quota-consuming call
        (and before a quota-free history call too — a used-up quota
        refuses history). Raises QuotaFrozenError,
        UnknownSpendReplacementError, QuotaExceededError or
        QuotaBaselineUnknownError; returns the remaining quota on
        success so the caller can log it. /v4/account is refused for
        every provider. A quota refusal here leaves NO record — the
        call was never made; only record() refusals (e.g. /v4/account)
        are written as evidence."""
        if provider not in PROVIDERS:
            raise ValueError(f"unknown provider {provider!r}")
        if _is_account_endpoint(endpoint):
            raise RefusedEndpointError(_typed_error(
                "oddspapi_account_refused",
                "Refusing /v4/account: it returns the API key in its "
                "response body — never call it and never log its raw "
                "output.",
                context={"endpoint": _endpoint_path(endpoint)},
                retryable="no"))
        if provider == "oddspapi":
            # Freeze first, then unknown-spend replacement, then
            # baseline and cap: a frozen month refuses by its own
            # name whatever the baseline says.
            daily_allowance = self._check_quota_freeze(endpoint)
            self._check_unknown_spend_replacement(
                endpoint, event_id, fixture_id,
                double_spend_acceptance)
        else:
            daily_allowance = None
        info = PROVIDERS[provider]
        if info["cap"] is None:
            return None
        if quota_cost is not None and (type(quota_cost) is not int
                                       or quota_cost < 0):
            raise ValueError(
                f"quota_cost must be a non-negative int, got "
                f"{quota_cost!r}")
        if provider == "oddspapi":
            kind, auto_cost = _classify_oddspapi(endpoint)
            cost = auto_cost if quota_cost is None else quota_cost
            if cost < auto_cost:
                raise ValueError(
                    f"quota_cost {cost} is below the classified cost "
                    f"{auto_cost} for {_redact_endpoint(endpoint)!r} — "
                    f"a caller must never understate a call's cost")
            is_history = (kind == "history")
        else:
            cost = 1 if quota_cost is None else quota_cost
            if cost < 1:
                raise ValueError(
                    f"quota_cost must be >= 1 for a capped provider "
                    f"({provider}), got {cost}")
            is_history = False
        if provider == "oddspapi" and daily_allowance is not None \
                and cost > 0:
            real_day = datetime.now(timezone.utc).astimezone(
                WAT).strftime("%Y-%m-%d")
            spent_today = self._spent_on_real_day(
                list(self.records) + self._prior_call_records(),
                real_day)
            if spent_today + cost > daily_allowance:
                raise QuotaFrozenError(_typed_error(
                    "oddspapi_quota_daily_allowance_exceeded",
                    "OddsPapi governing daily allowance of %d would "
                    "be exceeded: %d spent today plus %d this call. "
                    "Refusing the call."
                    % (daily_allowance, spent_today, cost),
                    context={"provider": provider, "month": self.month,
                             "daily_allowance": daily_allowance,
                             "spent_today": spent_today,
                             "this_call": cost},
                    retryable="no"))
        mtd = self.month_to_date_for(provider)
        if mtd is None:
            # The message stays generic; the attempted sources (which
            # embed filesystem paths) live in the error context, not
            # in the message text.
            if provider == "oddspapi":
                sources = ("explicit month_to_date, root ledger, "
                           "JSONL ledger")
            else:
                sources = (f"explicit baselines for {provider}")
            raise QuotaBaselineUnknownError(_typed_error(
                "oddspapi_baseline_unknown"
                if provider == "oddspapi" else "quota_baseline_unknown",
                f"Cannot check the {provider} monthly cap: no "
                f"month-to-date baseline resolves for {self.month} "
                f"({sources}). Refusing the call rather than silently "
                f"assuming zero usage.",
                context={"provider": provider, "month": self.month,
                         "run_date": self.run_date,
                         "attempted_sources": {
                             "root_ledger": self._root_ledger_path,
                             "jsonl_ledger": self._jsonl_ledger_path}},
                retryable="ask-human"))
        this_run = self.quota_consumed_this_run(provider)
        projected = mtd + this_run + cost
        if projected > info["cap"]:
            raise QuotaExceededError(_typed_error(
                "oddspapi_monthly_cap"
                if provider == "oddspapi" else "monthly_cap_exceeded",
                f"{provider} usage would exceed the "
                f"{info['cap']}/{info['unit']} monthly cap: {mtd} used "
                f"this month + {this_run} this run + {cost} this call = "
                f"{projected}. No further {provider} calls this month.",
                context={"provider": provider, "monthly_cap": info["cap"],
                         "month_to_date": mtd, "this_run": this_run,
                         "this_call": cost, "projected": projected},
                retryable="no"))
        if is_history and not self.allow(provider):
            raise QuotaExceededError(_typed_error(
                "oddspapi_history_refused",
                "OddsPapi history is quota-free but refused once the "
                "monthly quota is used up (OddsPapi FAQ): 0 quota "
                "remaining, so the history call is refused too.",
                context={"provider": provider, "monthly_cap": info["cap"],
                         "month_to_date": mtd, "this_run": this_run},
                retryable="no"))
        return info["cap"] - projected

    # -- summary -----------------------------------------------------------
    def calls_by_provider(self):
        """{provider: {total, ok, failed, ambiguous, timeout, refused,
        quota_consumed}}."""
        return _summarize_records(self.records)["calls_by_provider"]

    def free_calls_this_run(self, provider="oddspapi"):
        """Quota-free calls recorded this run (the history pulls)."""
        return sum(1 for r in self.records
                   if r.get("provider") == provider
                   and (r.get("quota_cost") or 0) == 0
                   and r.get("status") != "refused")

    def pacing_warnings(self):
        """History calls less than the 5 s rate limit apart. The puller
        sleeps between calls; this audits it from the timestamps."""
        return _pacing_warnings_for(self.records)

    def quota_status(self, provider="oddspapi"):
        """The quota block for one capped provider. Includes the
        baseline's updated_at and a staleness flag when the source is
        the root ledger (a stale ledger means the cron's advance step
        failed and the baseline undercounts)."""
        info = PROVIDERS[provider]
        if info["cap"] is None:
            return {"provider": provider, "status": "unmetered",
                    "monthly_cap": None, "unit": info["unit"]}
        mtd = self.month_to_date_for(provider)
        source = self.baseline_source_for(provider)
        this_run = self.quota_consumed_this_run(provider)
        stale = None
        updated_at = None
        if provider == "oddspapi" and source.startswith("root_ledger"):
            updated_at = self._baseline_updated_at
            stale = _baseline_stale(updated_at, self.run_date)
        if mtd is None:
            return {"provider": provider, "status": "not_available",
                    "monthly_cap": info["cap"], "unit": info["unit"],
                    "calls_month_to_date_before_run": None,
                    "calls_this_run": this_run,
                    "projected_month_total": None,
                    "remaining_after_run": None,
                    "within_cap": None,
                    "baseline_source": source,
                    "baseline_updated_at": updated_at,
                    "baseline_stale": stale}
        projected = mtd + this_run
        return {"provider": provider,
                "status": "ok" if projected <= info["cap"] else "over_cap",
                "monthly_cap": info["cap"], "unit": info["unit"],
                "calls_month_to_date_before_run": mtd,
                "calls_this_run": this_run,
                "projected_month_total": projected,
                "remaining_after_run": info["cap"] - projected,
                "within_cap": projected <= info["cap"],
                "baseline_source": source,
                "baseline_updated_at": updated_at,
                "baseline_stale": stale}

    def summary(self):
        """The per-run summary dict (also embedded in the call log).
        history_after_exhaustion lists history records in a run that
        ended with the quota exhausted: record() alone does not gate,
        so their ordering against the cap is unverified — verify they
        ran before the cap was hit (record_checked() prevents this)."""
        agg = _summarize_records(self.records)
        by_provider = agg["calls_by_provider"]
        quota = {p: self.quota_status(p) for p, info in PROVIDERS.items()
                 if info["cap"] is not None and p in by_provider}
        # A capped provider with zero calls this run still gets a quota
        # line when ITS OWN baseline resolves — the remaining figure
        # matters. One provider's baseline is never read as another's.
        for p, info in PROVIDERS.items():
            if info["cap"] is not None and p not in quota \
                    and self.month_to_date_for(p) is not None:
                quota[p] = self.quota_status(p)
        hist_flag = []
        odd_q = quota.get("oddspapi")
        if odd_q and odd_q.get("remaining_after_run") is not None \
                and odd_q["remaining_after_run"] <= 0:
            hist_flag = [r["seq"] for r in self.records
                         if r["provider"] == "oddspapi"
                         and r["kind"] == "history"
                         and r["status"] != "refused"]
        return {
            "schema_version": SCHEMA_VERSION,
            "run_date": self.run_date,
            "month": self.month,
            "total_calls": agg["total_calls"],
            "calls_by_provider": by_provider,
            "quota": quota,
            "free_calls_this_run": agg["free_calls_this_run"],
            "pacing_warnings": agg["pacing_warnings"],
            "failures": agg["failures"],
            "history_after_exhaustion": hist_flag,
            "over_cap": any(q.get("status") == "over_cap"
                            for q in quota.values()),
            "baseline_unknown": any(q.get("status") == "not_available"
                                    for q in quota.values()),
        }

    def summary_text(self):
        """Human-readable per-run summary (stdout)."""
        s = self.summary()
        lines = [f"call log {self.run_date}: {s['total_calls']} calls"]
        for p, c in sorted(s["calls_by_provider"].items()):
            lines.append(
                f"  {p}: {c['total']} calls "
                f"(ok {c['ok']}, failed {c['failed']}, "
                f"ambiguous {c['ambiguous']}, timeout {c['timeout']}, "
                f"refused {c['refused']}), quota consumed "
                f"{c['quota_consumed']}")
        for p, q in sorted(s["quota"].items()):
            if q["status"] == "unmetered":
                continue
            if q["status"] == "not_available":
                lines.append(
                    f"  {p} quota: NOT AVAILABLE (no month-to-date "
                    f"baseline for {self.month}) — quota calls were "
                    f"refused, never silently assumed zero")
            else:
                lines.append(
                    f"  {p} quota: {q['calls_month_to_date_before_run']} "
                    f"used this month + {q['calls_this_run']} this run = "
                    f"{q['projected_month_total']}/{q['monthly_cap']} "
                    f"{q['unit']}, remaining "
                    f"{q['remaining_after_run']}, status {q['status']}")
        free = s["free_calls_this_run"].get("oddspapi", 0)
        lines.append(f"  oddspapi free (history) calls this run: {free}")
        if s["pacing_warnings"]:
            lines.append(
                f"  PACING WARNINGS: {len(s['pacing_warnings'])} history "
                f"calls under 5 s apart")
        if s["history_after_exhaustion"]:
            lines.append(
                "  HISTORY AFTER EXHAUSTION: "
                f"{len(s['history_after_exhaustion'])} history calls "
                "recorded in a run that ended with the quota exhausted "
                "— verify they ran before the cap was hit "
                "(record() alone does not gate; use record_checked())")
        for p, q in sorted(s["quota"].items()):
            if q.get("baseline_stale"):
                lines.append(
                    f"  BASELINE STALE: {p} baseline last updated "
                    f"{q.get('baseline_updated_at')} — the cron's "
                    f"ledger advance may have failed; the baseline "
                    f"may undercount")
        if s["failures"]:
            lines.append(
                f"  FAILURES: {len(s['failures'])} non-ok calls recorded")
        if s["over_cap"]:
            lines.append("  OVER CAP — the run exceeded a monthly quota")
        if s["baseline_unknown"]:
            lines.append("  BASELINE UNKNOWN — quota status not_available")
        return "\n".join(lines)

    def print_summary(self):
        """Print the summary; return the summary dict."""
        text = self.summary_text()
        print(text)
        return self.summary()

    # -- cost JSON (run_manifest --cost contract) --------------------------
    def cost_json(self):
        """The --cost JSON file run_manifest.py accepts. Feeding this to
        run_manifest stops its cost block reporting not_available.
        Keys absent from the manifest's contract stay absent here; the
        OddsPapi keys are None when the baseline is unknown (the
        manifest then reports not_available honestly, never an invented
        zero).

        A2↔E2 contract decision (integration review 2 Dec 2026):
        RELAXED — no schema_version/run_date/month/updated_at_utc are
        emitted, because the manifest's reader consumes only the two
        call-count keys (see run_manifest.check_cost_cap). The file is
        generated fresh per run by that run's own counter and consumed
        in the same run; run_date/month are implicit in the run folder
        that holds it."""
        mtd, _ = self.resolve_baseline()
        out = {}
        odd = self.quota_status("oddspapi")
        out["oddspapi_calls"] = odd["calls_this_run"]
        out["oddspapi_calls_month_to_date"] = mtd
        # Always emit both keys: 0 means "zero calls recorded", while
        # their absence used to mean "unknown" — the manifest must
        # never conflate the two.
        by_provider = self.calls_by_provider()
        out["bookie_calls"] = by_provider.get("bookie", {}).get(
            "total", 0)
        out["msport_calls"] = by_provider.get("msport", {}).get("total", 0)
        return out

    # -- call log file -----------------------------------------------------
    def call_log_filename(self):
        return f"call_log_{self.run_date}.json"

    def build_call_log(self):
        """The call-log document (dict). Does not write anything.
        Records are copied per record, so mutating the returned doc
        can never mutate this counter's live records."""
        now_utc = datetime.now(timezone.utc)
        return {
            "schema_version": SCHEMA_VERSION,
            "run_date": self.run_date,
            "month": self.month,
            "generated_at_utc": now_utc.isoformat(),
            "generated_at_wat": now_utc.astimezone(WAT).isoformat(),
            "records": [dict(r) for r in self.records],
            "double_spend_acceptances": [
                dict(a) for a in self.double_spend_acceptances],
            "summary": self.summary(),
        }

    def write_call_log(self, run_dir=None):
        """Write call_log_<date>.json atomically (temp + os.replace,
        the run_manifest pattern). Validates first; raises ValueError
        on an invalid log. Returns the path written.

        MERGE, not overwrite (M1, security review 2 Dec 2026): when a
        log already exists for this run date — e.g. the pre-match
        capture wrote it and the post-settlement history pull writes
        again — the existing records are loaded, merged with this
        counter's records (full-record dedup, re-sequenced 1..N) and
        the merged log is written. A second writer used to silently
        destroy the first writer's records, losing quota evidence and
        under-reporting the month-to-date count. A corrupt or
        wrong-date existing log is refused loudly, never clobbered.
        One counter per run is still the intended usage; the merge is
        the safety net for the two-stage pipeline, not a licence to
        run two counters at once."""
        import copy
        run_dir = run_dir or self.run_dir
        if not run_dir:
            raise ValueError("write_call_log needs a run_dir")
        path = os.path.join(run_dir, self.call_log_filename())
        writer = self
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    existing_doc = json.load(f)
            except (OSError, ValueError) as exc:
                raise ValueError(
                    "refusing to merge into an unreadable call log %s: %s"
                    % (path, exc))
            problems = validate_call_log(existing_doc)
            if problems:
                raise ValueError(
                    "refusing to merge into an invalid call log %s: %s"
                    % (path, "; ".join(problems)))
            if existing_doc.get("run_date") != self.run_date:
                raise ValueError(
                    "refusing to merge: existing log %s is for run_date "
                    "%r, this counter is %r"
                    % (path, existing_doc.get("run_date"), self.run_date))
            merged_records = _merge_records(
                existing_doc.get("records") or [],
                [dict(r) for r in self.records])
            writer = copy.copy(self)
            writer.records = merged_records
            merged_acceptances = []
            for acceptance in list(
                    existing_doc.get("double_spend_acceptances")
                    or []) + list(self.double_spend_acceptances):
                if acceptance not in merged_acceptances:
                    merged_acceptances.append(dict(acceptance))
            writer.double_spend_acceptances = merged_acceptances
        doc = writer.build_call_log()
        problems = validate_call_log(doc)
        if problems:
            raise ValueError("refusing to write an invalid call log: "
                             + "; ".join(problems))
        fd, tmp = tempfile.mkstemp(dir=os.path.abspath(run_dir),
                                   prefix=".call-log-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return path

    @classmethod
    def from_call_log(cls, path, run_dir=None, **kwargs):
        """Load a CallCounter from an existing call_log_<date>.json
        (re-prints / re-checks a finished run without re-running it)."""
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        problems = validate_call_log(doc)
        if problems:
            raise ValueError("invalid call log %s: %s"
                             % (path, "; ".join(problems)))
        counter = cls(doc["run_date"], run_dir=run_dir, **kwargs)
        counter.records = list(doc.get("records") or [])
        counter.double_spend_acceptances = [
            dict(a) for a in
            doc.get("double_spend_acceptances") or []]
        return counter


def validate_call_log(doc):
    """Return a list of problems with a call-log document (empty =
    valid). Fail-closed on STRUCTURE: bad schema version, bad
    run_date, a record with an unknown provider/status, a bad
    quota_cost (bool counts as bad), a record whose run_date does
    not match, an unredacted sensitive param or share code, a
    /v4/account endpoint recorded as anything but a refusal, or a
    summary that does not recompute from the records.

    Deliberately NOT a problem: an over-cap quota block. An over-cap
    run's log is the evidence — write_call_log() must persist it, not
    destroy it. over_cap is a summary flag, enforced by the manifest's
    check_cost_cap, not by this validator."""
    problems = []
    if not isinstance(doc, dict):
        return ["call log is not an object"]
    if doc.get("schema_version") != SCHEMA_VERSION:
        problems.append(
            f"bad schema_version: {doc.get('schema_version')!r}, expected "
            f"{SCHEMA_VERSION}")
    run_date = doc.get("run_date")
    if not isinstance(run_date, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}", run_date):
        problems.append(f"run_date is not YYYY-MM-DD: {run_date!r}")
    records = doc.get("records")
    if not isinstance(records, list):
        problems.append("records is not a list")
        return problems
    seqs = []
    for i, r in enumerate(records):
        if not isinstance(r, dict):
            problems.append(f"records[{i}] is not an object")
            continue
        # Every record carries the full schema: a missing key is a
        # problem here, so _summarize_records never has to raise
        # KeyError on a structurally incomplete record.
        for key in ("seq", "run_date", "timestamp_utc", "timestamp_wat",
                    "provider", "endpoint", "kind", "event_id",
                    "fixture_id", "quota_cost", "quota_consuming",
                    "status", "http_status", "duration_ms", "note"):
            if key not in r:
                problems.append(f"records[{i}] is missing {key!r}")
        if r.get("provider") not in PROVIDERS:
            problems.append(
                f"records[{i}] unknown provider: {r.get('provider')!r}")
        if r.get("status") not in RECORD_STATUSES:
            problems.append(
                f"records[{i}] unknown status: {r.get('status')!r}")
        qc = r.get("quota_cost")
        if type(qc) is not int or qc < 0:
            problems.append(f"records[{i}] bad quota_cost")
        if r.get("run_date") != run_date:
            problems.append(f"records[{i}] run_date mismatch")
        try:
            datetime.fromisoformat(
                str(r.get("timestamp_utc") or "").replace("Z", "+00:00"))
        except (ValueError, TypeError):
            problems.append(
                f"records[{i}] timestamp_utc is not parseable")
        # http_status / duration_ms must be ints or None — a string
        # here is a caller bug, and the value may itself be a code.
        for field in ("http_status", "duration_ms"):
            v = r.get(field)
            if v is not None and type(v) is not int:
                problems.append(
                    f"records[{i}] {field} must be an int or None")
        seqs.append(r.get("seq"))
        # Free-text fields: the same scrub record() enforces, checked
        # per field (a ValueError message becomes the problem).
        for field, checker in (("event_id", _validate_event_id),
                               ("fixture_id", _validate_fixture_id),
                               ("kind", _validate_kind),
                               ("note", _scrub_note)):
            try:
                checker(r.get(field))
            except ValueError as e:
                problems.append(f"records[{i}] {field}: {e}")
        ep = r.get("endpoint") or ""
        if _is_account_endpoint(ep) and r.get("status") != "refused":
            problems.append(
                f"records[{i}] endpoint is /v4/account — must never be "
                f"recorded except as a refused attempt")
        # kind is derived from the endpoint for OddsPapi — a record
        # that relabels a history pull as "live" evades the pacing
        # audit and the history-after-exhaustion flag.
        if r.get("provider") == "oddspapi" and r.get("status") != "refused":
            try:
                auto_kind, _ = _classify_oddspapi(ep)
                if r.get("kind") != auto_kind:
                    problems.append(
                        f"records[{i}] kind does not match the "
                        f"endpoint classification")
            except RefusedEndpointError:
                pass  # the account check above already flags this
        # An endpoint with userinfo (credentials in the URL) or a
        # fragment must never be recorded — the redactor drops both.
        try:
            split_ep = urlsplit(_pre_split_endpoint(ep))
        except ValueError:
            split_ep = None
        if split_ep is not None and split_ep.username is not None:
            problems.append(
                f"records[{i}] endpoint carries userinfo (credentials "
                f"in a URL)")
        if split_ep is not None and split_ep.fragment:
            problems.append(
                f"records[{i}] endpoint carries a fragment")
        # Query params, checked per param (not endpoint-wide): every
        # sensitive-named param must be exactly <redacted>.
        params = _parse_query_params(ep)
        if params is None:
            problems.append(
                f"records[{i}] endpoint query is unparseable")
        else:
            for name, value in params:
                if _is_sensitive_param_name(name) \
                        and value != "<redacted>":
                    problems.append(
                        f"records[{i}] endpoint carries an unredacted "
                        f"sensitive param: {name}")
                elif value != "<redacted>" and (
                        _contains_credential_fragment(value)
                        or _contains_share_code(value)
                        or _contains_long_token(value)):
                    problems.append(
                        f"records[{i}] endpoint query value carries a "
                        f"credential fragment, share code or long "
                        f"token: {name}")
        # Path segments: a segment carrying a share-code-shaped
        # substring or a long opaque token, or any segment after
        # orders/share that is not <redacted>, is a leak. Segments
        # are URL-decoded first, so an encoded slash cannot hide one.
        try:
            raw_path = unquote(
                urlsplit(_pre_split_endpoint(ep)).path or "")
        except ValueError:
            raw_path = ""
        segs = raw_path.split("/")
        for j, seg in enumerate(segs):
            if seg and (_contains_share_code(seg)
                        or _contains_long_token(seg)):
                problems.append(
                    f"records[{i}] endpoint path carries a share-code-"
                    f"shaped segment or long token")
            if j >= 2 and segs[j - 1] == "share" \
                    and segs[j - 2] == "orders" and seg \
                    and seg != "<redacted>":
                problems.append(
                    f"records[{i}] endpoint path carries an unredacted "
                    f"share code after orders/share")
    if seqs != list(range(1, len(records) + 1)):
        problems.append("record seq values are not 1..N in order")
    acceptances = doc.get("double_spend_acceptances")
    if acceptances is not None:
        if not isinstance(acceptances, list):
            problems.append("double_spend_acceptances is not a list")
        else:
            for i, acceptance in enumerate(acceptances):
                if not isinstance(acceptance, dict):
                    problems.append(
                        f"double_spend_acceptances[{i}] is not "
                        f"an object")
                    continue
                for key in ("endpoint", "predecessor_seq",
                            "acceptance", "recorded_at_wat"):
                    if key not in acceptance:
                        problems.append(
                            f"double_spend_acceptances[{i}] is "
                            f"missing {key!r}")
                text = acceptance.get("acceptance")
                if not isinstance(text, str) or not text.strip():
                    problems.append(
                        f"double_spend_acceptances[{i}] acceptance "
                        f"is empty")
    summary = doc.get("summary")
    if not isinstance(summary, dict):
        problems.append("summary is not an object")
    else:
        # Recompute the record-derived summary from the records and
        # compare every field — a tampered total, count, remaining,
        # projected, failure list or pacing warning is a problem.
        agg = _summarize_records(records)
        if summary.get("total_calls") != agg["total_calls"]:
            problems.append(
                f"summary total_calls ({summary.get('total_calls')}) != "
                f"records ({agg['total_calls']})")
        if summary.get("calls_by_provider") != agg["calls_by_provider"]:
            problems.append(
                "summary calls_by_provider does not recompute from "
                "the records")
        if summary.get("free_calls_this_run") != \
                agg["free_calls_this_run"]:
            problems.append(
                "summary free_calls_this_run does not recompute from "
                "the records")
        if summary.get("pacing_warnings") != agg["pacing_warnings"]:
            problems.append(
                "summary pacing_warnings does not recompute from the "
                "records")
        if summary.get("failures") != agg["failures"]:
            problems.append(
                "summary failures does not recompute from the records")
        quota = summary.get("quota") or {}
        for p, q in quota.items():
            if p not in PROVIDERS:
                problems.append(f"summary quota has unknown provider {p!r}")
                continue
            if not isinstance(q, dict):
                problems.append(f"summary quota[{p}] is not an object")
                continue
            cap = PROVIDERS[p]["cap"]
            status = q.get("status")
            if cap is None:
                if status != "unmetered":
                    problems.append(
                        f"summary quota[{p}] status {status!r} for an "
                        f"unmetered provider")
                continue
            if status == "not_available":
                for key in ("calls_month_to_date_before_run",
                            "projected_month_total", "remaining_after_run",
                            "within_cap"):
                    if q.get(key) is not None:
                        problems.append(
                            f"summary quota[{p}].{key} must be None when "
                            f"the baseline is not_available")
                continue
            mtd = q.get("calls_month_to_date_before_run")
            this_run = q.get("calls_this_run")
            mine_q = sum(r.get("quota_cost") or 0 for r in records
                         if r.get("provider") == p)
            if this_run != mine_q:
                problems.append(
                    f"summary quota[{p}].calls_this_run ({this_run}) "
                    f"!= records summed ({mine_q})")
            if type(mtd) is not int or type(this_run) is not int:
                problems.append(
                    f"summary quota[{p}] has a non-int baseline or "
                    f"this_run")
                continue
            projected = mtd + this_run
            if q.get("projected_month_total") != projected:
                problems.append(
                    f"summary quota[{p}].projected_month_total "
                    f"({q.get('projected_month_total')}) != baseline + "
                    f"this_run ({projected})")
            if q.get("remaining_after_run") != cap - projected:
                problems.append(
                    f"summary quota[{p}].remaining_after_run "
                    f"({q.get('remaining_after_run')}) != cap - "
                    f"projected ({cap - projected})")
            if q.get("within_cap") != (projected <= cap):
                problems.append(
                    f"summary quota[{p}].within_cap is wrong for "
                    f"projected {projected} vs cap {cap}")
            expected = "ok" if projected <= cap else "over_cap"
            if status != expected:
                problems.append(
                    f"summary quota[{p}].status {status!r} != "
                    f"{expected!r} for projected {projected} vs cap "
                    f"{cap}")
        if summary.get("over_cap") != any(
                isinstance(q, dict) and q.get("status") == "over_cap"
                for q in quota.values()):
            problems.append("summary over_cap flag is wrong")
        # A quota entry is REQUIRED for every capped provider that
        # appears in the records — a deleted block must not validate.
        for p in agg["calls_by_provider"]:
            if PROVIDERS.get(p, {}).get("cap") is not None \
                    and p not in quota:
                problems.append(
                    f"summary quota is missing an entry for capped "
                    f"provider {p!r}")
        # monthly_cap, unit and baseline_stale must match the provider
        # table / recomputation. (A self-consistent falsification of
        # the baseline VALUE itself is undetectable without the ledger
        # — that is a limitation, not something this check can catch.)
        for p, q in quota.items():
            if p in PROVIDERS and isinstance(q, dict):
                if q.get("monthly_cap") != PROVIDERS[p]["cap"]:
                    problems.append(
                        f"summary quota[{p}].monthly_cap "
                        f"({q.get('monthly_cap')}) != "
                        f"{PROVIDERS[p]['cap']}")
                if q.get("unit") != PROVIDERS[p]["unit"]:
                    problems.append(
                        f"summary quota[{p}].unit ({q.get('unit')!r}) "
                        f"!= {PROVIDERS[p]['unit']!r}")
                if q.get("baseline_updated_at") is not None:
                    expected_stale = _baseline_stale(
                        q["baseline_updated_at"], run_date)
                    if expected_stale is not None \
                            and q.get("baseline_stale") != expected_stale:
                        problems.append(
                            f"summary quota[{p}].baseline_stale is "
                            f"wrong for updated_at "
                            f"{q.get('baseline_updated_at')!r}")
        if summary.get("baseline_unknown") != any(
                isinstance(q, dict) and q.get("status") == "not_available"
                for q in quota.values()):
            problems.append("summary baseline_unknown flag is wrong")
        odd_q = quota.get("oddspapi")
        hist_flag = []
        if isinstance(odd_q, dict) \
                and odd_q.get("remaining_after_run") is not None \
                and odd_q["remaining_after_run"] <= 0:
            hist_flag = [r["seq"] for r in records
                         if r.get("provider") == "oddspapi"
                         and r.get("kind") == "history"
                         and r.get("status") != "refused"]
        if summary.get("history_after_exhaustion") != hist_flag:
            problems.append(
                "summary history_after_exhaustion does not recompute "
                "from the records")
    return problems


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_counter_for_run(run_dir, run_date, mtd, root_ledger, jsonl_ledger):
    """Build a counter for a run folder, loading its existing call log
    when one is present (so `record` appends and `summary` re-prints)."""
    path = os.path.join(run_dir, f"call_log_{run_date}.json")
    if os.path.exists(path):
        return CallCounter.from_call_log(
            path, run_dir=run_dir, month_to_date=mtd,
            root_ledger_path=root_ledger, jsonl_ledger_path=jsonl_ledger)
    return CallCounter(run_date, run_dir=run_dir, month_to_date=mtd,
                       root_ledger_path=root_ledger,
                       jsonl_ledger_path=jsonl_ledger)


def _write_json_atomic(path, obj):
    """Atomic JSON write (temp + fsync + os.replace), the
    write_call_log / run_manifest pattern."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".cost-json-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class _CallLogLock:
    """Exclusive lock on <run_dir>/.call-log.lock, serialising CLI log
    writes across processes. The lock serialises writes only — it
    does NOT make check -> call -> record atomic across processes
    (see the module docstring). No-op where fcntl is unavailable."""

    def __init__(self, run_dir):
        self.path = os.path.join(run_dir, ".call-log.lock")
        self._fh = None

    def __enter__(self):
        if fcntl is None:
            return self
        self._fh = open(self.path, "a", encoding="utf-8")
        fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self._fh is not None:
            try:
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
            finally:
                self._fh.close()
        return False


def _nonneg_int_arg(value):
    """argparse type: a non-negative int (quota costs and mtd)."""
    import argparse
    iv = int(value)
    if iv < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return iv


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Per-run API call counting for the GOAT AI pipeline.")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--run-date", required=True)
    ap.add_argument("--mtd", type=_nonneg_int_arg, default=None,
                    help="month-to-date OddsPapi usage before this run "
                         "(overrides ledger resolution)")
    ap.add_argument("--root-ledger", default=DEFAULT_ROOT_LEDGER)
    ap.add_argument("--jsonl-ledger", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="pre-call quota guard")
    p_check.add_argument("--provider", required=True)
    p_check.add_argument("--endpoint", required=True)
    p_check.add_argument("--quota-cost", type=_nonneg_int_arg, default=None)

    p_record = sub.add_parser("record", help="log one call after it ran")
    p_record.add_argument("--provider", required=True)
    p_record.add_argument("--endpoint", required=True)
    p_record.add_argument("--kind", default=None)
    p_record.add_argument("--event-id", default=None)
    p_record.add_argument("--fixture-id", default=None)
    p_record.add_argument("--quota-cost", type=_nonneg_int_arg, default=None)
    p_record.add_argument("--status", default="ok",
                          choices=list(RECORD_STATUSES))
    p_record.add_argument("--http-status", type=int, default=None)
    p_record.add_argument("--duration-ms", type=int, default=None)
    p_record.add_argument("--note", default=None)

    sub.add_parser("summary", help="print the per-run summary")
    p_cost = sub.add_parser("cost-json",
                            help="write the --cost JSON for run_manifest.py")
    p_cost.add_argument("--out", default=None)

    args = ap.parse_args(argv)
    run_dir = os.path.abspath(args.run_dir)
    try:
        return _dispatch(args, run_dir)
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as e:
        # Usage / unreadable input: one line on stderr, exit 2 — never
        # a traceback (a traceback is exit 1 and looks like a quota
        # refusal to the caller). KeyError covers a corrupt log
        # missing a field the validator has not yet rejected.
        print(f"call_counter: ERROR — {e}", file=sys.stderr)
        return 2


def _dispatch(args, run_dir):
    if args.cmd == "check":
        counter = _load_counter_for_run(
            run_dir, args.run_date, args.mtd, args.root_ledger,
            args.jsonl_ledger)
        try:
            remaining = counter.check_before_quota_call(
                args.provider, args.endpoint, args.quota_cost)
        except QuotaExceededError as e:
            print(f"call_counter: QUOTA REFUSED — {e.error.message}",
                  file=sys.stderr)
            return 1
        except QuotaBaselineUnknownError as e:
            print(f"call_counter: BASELINE UNKNOWN — {e.error.message}",
                  file=sys.stderr)
            return 1
        except RefusedEndpointError as e:
            print(f"call_counter: REFUSED — {e.error.message}",
                  file=sys.stderr)
            return 1
        except (QuotaFrozenError, UnknownSpendReplacementError) as e:
            print(f"call_counter: QUOTA REFUSED ({e.error.subtype}) — "
                  f"{e.error.message}", file=sys.stderr)
            return 1
        # The endpoint is printed REDACTED — the raw endpoint may
        # carry a key in a query param.
        shown = _redact_endpoint(args.endpoint)
        if remaining is None:
            print(f"call_counter: allowed ({args.provider} {shown}); "
                  f"unmetered — no cap")
        else:
            print(f"call_counter: allowed ({args.provider} {shown}); "
                  f"remaining after this call: {remaining}")
        return 0

    if args.cmd == "record":
        with _CallLogLock(run_dir):
            counter = _load_counter_for_run(
                run_dir, args.run_date, args.mtd, args.root_ledger,
                args.jsonl_ledger)
            try:
                rec = counter.record(
                    args.provider, args.endpoint, kind=args.kind,
                    event_id=args.event_id, fixture_id=args.fixture_id,
                    quota_cost=args.quota_cost, status=args.status,
                    http_status=args.http_status, duration_ms=args.duration_ms,
                    note=args.note)
            except RefusedEndpointError as e:
                print(f"call_counter: REFUSED — {e.error.message}",
                      file=sys.stderr)
                counter.write_call_log(run_dir)
                return 1
            counter.write_call_log(run_dir)
        print(f"call_counter: recorded seq {rec['seq']} "
              f"{args.provider} {rec['endpoint']} "
              f"quota_cost={rec['quota_cost']} status={rec['status']}")
        return 0

    if args.cmd == "summary":
        counter = _load_counter_for_run(
            run_dir, args.run_date, args.mtd, args.root_ledger,
            args.jsonl_ledger)
        s = counter.print_summary()
        if s["over_cap"]:
            print("call_counter: OVER CAP", file=sys.stderr)
            return 1
        if s["baseline_unknown"]:
            print("call_counter: BASELINE UNKNOWN", file=sys.stderr)
            return 1
        return 0

    if args.cmd == "cost-json":
        counter = _load_counter_for_run(
            run_dir, args.run_date, args.mtd, args.root_ledger,
            args.jsonl_ledger)
        out = counter.cost_json()
        if args.out:
            _write_json_atomic(args.out, out)
            print(f"wrote {args.out}: {json.dumps(out)}")
        else:
            print(json.dumps(out, indent=1))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
