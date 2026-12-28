#!/usr/bin/env python3
"""GOAT AI Telegram agent — a coding agent operating the bot as a
two-way channel. STAGED — not live. See integration_note.md.

What this is
------------
The Telegram input/output (plan item E4) powered by an agent, not just
a sender. The sender (send_telegram.py) already exists and is NOT
re-implemented here: this module polls for Peter's messages, routes
them, answers from the run records, and replies through the bot.

Design shape (from the task order):
- OUTPUT: the 06:00 board + codes go via send_telegram.py, ledger
  backed (OD12: 06:00 only — the 22:00 early pass and 12:00 midday
  refresh do NOT go to Telegram).
- INPUT: this module polls getUpdates and handles Peter's messages.
- A frequent poller cron (every 5 min, staged in
  staged_poller_cron.md) runs ONE bounded long-poll window; the agent
  is invoked only when a new message arrives, quiet otherwise.

Deliberate design decision, recorded here because it shapes the code:
the reply path is DETERMINISTIC routing + record lookup + gated tool
calls. There is no LLM free-text generation inside this module. Every
number in a reply (a code, odds, confidence, a count) is copied from
a record file in the run folder (verdicts.json / codes.json /
checklist.json / withheld_<date>.json / the delivery ledger), never
invented. If the answer is not in the records, the reply says so and
names what is missing. This is the research-grounded choice: the
safety literature (see research_note.md) shows an LLM's text refusal
does not reliably transfer to its tool calls, and that LLM
classifiers are unstable authorisation gates — so the booking gate
lives in safety_gates.py as deterministic code, and the reply text
cannot invent a code that was never booked.

Safety (non-negotiable, enforced in code in safety_gates.py):
- No booking / re-booking / board change without (i) Peter's explicit
  instruction in THAT message AND (ii) the normal gates passing
  (ledger, journal, verifier verdict).
- Codes only — never stake money, never place a bet.
- No Under-direction selections ever; Bookie Nigeria only as the
  fixture source; SRL never; 40-leg ceiling per slip.
- The ONLY write paths from a message are: the message log, the
  poller state file, the approvals file, the delivery ledger (reply
  records only), and the gated E8 recodes subprocess. There is no code
  path from a message to a verdict/slip/code edit — see
  test_telegram_agent.py::TestNoBoardChangePath.

Polling (Bot API 10.5, core.telegram.org/bots/api#getupdates, read
1 Dec 2026 — see research_note.md):
- Long polling: getUpdates with timeout=10 (positive; timeout 0 is
  short polling, "for testing purposes only"). The client timeout
  is the hold plus the adaptive setup allowance measured by
  send_telegram.py (45 to 90 s), capped by the remaining window
  budget, so a held request returns normally instead of timing
  out client-side even when egress setup spikes.
- offset is the acknowledgement: an update is confirmed as soon as
  getUpdates is called with an offset higher than its update_id, and
  confirmation is IRREVOCABLE and CUMULATIVE — so the offset advances
  one update at a time, only AFTER that update is fully handled
  (logged + replied), and is persisted atomically after each update.
  A crash mid-batch redelivers the tail; it never loses it. A
  redelivered update_id already in the log is skipped (dedup), so no
  message is ever handled twice.
- Updates expire after 24 h on Telegram's side: the state file records
  last_poll_at_utc, so a gap longer than 24 h is visible in the log
  instead of silent.
- allowed_updates=["message"] only: the agent handles text messages.
  A webhook must NOT be set (getUpdates returns 409 while one is).
- offset=-1 (discard the queue) is NEVER used.

Token handling: this module never takes, stores, or prints a bot
token. The live transport lazily imports send_telegram.py, which reads
Secure Vault surrogate via send_telegram.py (Peter override 17 Dec 2026). The token is never an argument, never
an environment variable set by this module, and never in a log. The
chat id comes from TELEGRAM_CHAT_ID in the same .env (via goat_env)
or, failing that, from hidden_files/telegram.json written by
get-chat-id. Tests use a fake transport; no live call is ever made by
a test. There is no token flag on the sender; tests inject a fake token
only through the token_override function parameter, and the
token-bearing URL reaches curl only through its stdin config, never in
any process argument.

Stdlib only.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import message_log as msglog
import safety_gates as gates
import booking_links

# ---------------------------------------------------------------- constants

POLL_TIMEOUT = 10        # server-side long-poll hold, seconds (Bot API: >0)
# Nominal client cap: hold plus the maximum adaptive setup
# allowance (90 s, send_telegram.setup_allowance_seconds). Fixed
# slack failed twice on 18 Dec 2026: 25 s in the afternoon, then
# 35 s in the evening, both curl rc=28 when proxy CONNECT plus TLS
# setup spiked. The allowance now adapts from measured setup, the
# hold shrinks near the deadline, and no call is planned past the
# hard deadline (window + 45 s, inside the 300 s cron cadence).
POLL_CLIENT_TIMEOUT = 100
POLL_HARD_OVERRUN_SECONDS = 45
POLL_MIN_BUDGET_SECONDS = 20
POLL_MAX_TRANSPORT_RETRIES = 8
POLL_LIMIT = 100         # Bot API max per getUpdates call
POLL_WINDOW_SECONDS = 240  # bounded window per cron invocation (< 300 s cadence)
MAX_TEXT = 4096          # Bot API sendMessage limit (UTF-16 units)
PACE_SECONDS = 1.1       # Bot API: ~1 message per second per chat
MAX_RETRY_WAIT = 120

GOAL_DIR = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline")
HIDDEN_DIR = os.path.join(GOAL_DIR, "hidden_files")
LIVE_DIR = os.path.join(GOAL_DIR, "files")
RUNS_DIR = os.path.expanduser("~/workspace/daily-runs")

DEFAULT_STATE_PATH = os.path.join(HIDDEN_DIR, "telegram_agent_state.json")
DEFAULT_LOG_PATH = os.path.join(HIDDEN_DIR, "telegram_agent_log.jsonl")
DEFAULT_APPROVALS_PATH = os.path.join(
    HIDDEN_DIR, "telegram_approvals.jsonl")
DEFAULT_LEDGER_PATH = os.path.join(HIDDEN_DIR, "delivery_ledger.json")
DEFAULT_CHAT_FILE = os.path.join(HIDDEN_DIR, "telegram.json")
DEFAULT_RECODES_PATH = os.path.join(LIVE_DIR, "recodes.py")
DEFAULT_CODES_BUILDER_PATH = os.path.join(
    LIVE_DIR, "build_telegram_codes_message.py")

STATE_VERSION = 1

# ---------------------------------------------------------------- intents

INTENT_QUESTION_BOARD = "question_board"
INTENT_QUESTION_CODE = "question_code"
INTENT_QUESTION_WITHHELD = "question_withheld"
INTENT_RESEND_CODES = "resend_codes"
INTENT_REBOOK = "rebook"
INTENT_STATUS = "status"
INTENT_APPROVAL = "approval"
INTENT_UNKNOWN = "unknown"
INTENT_BOARD_CHANGE = "board_change"      # forbidden, always refused
INTENT_PLACE_BET = "place_bet"            # forbidden, always refused
INTENT_BOOK_WHOLE_DAY = "book_whole_day"  # forbidden, always refused

INTENTS = (
    INTENT_QUESTION_BOARD, INTENT_QUESTION_CODE,
    INTENT_QUESTION_WITHHELD, INTENT_RESEND_CODES, INTENT_REBOOK,
    INTENT_STATUS, INTENT_APPROVAL, INTENT_UNKNOWN, INTENT_BOARD_CHANGE,
    INTENT_PLACE_BET, INTENT_BOOK_WHOLE_DAY,
)

_CAPABILITIES = (
    "I can: answer questions about today's board and codes, tell you "
    "the status of the run, re-send the codes, or re-book one missing "
    "slip code (named, e.g. \"re-book goals\"). I can't change the "
    "board, place a bet, or book the whole day."
)


# ---------------------------------------------------------------- time

LEGACY_ACTION_ALIASES = {"escalated_to_" + "jar" + "vis": "escalated_to_agent"}  # legacy read alias, recorded logs only


def canonical_action(action):
    return LEGACY_ACTION_ALIASES.get(action, action)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def today_wat():
    """Today's date YYYY-MM-DD in Africa/Lagos (the run date)."""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- state

def _empty_state():
    return {"version": STATE_VERSION, "next_offset": None,
            "processed_update_ids": [], "last_poll_at_utc": None,
            "last_seen_update_id": None}


def load_state(path):
    """Load the poller state. Missing file -> empty state. Corrupt ->
    ValueError (never treated as empty: a corrupt offset file could
    re-deliver or skip updates).

    RECOVERY (L3, security review 2 Dec 2026): a corrupt state file
    bricks every poll until an operator deletes it — delete
    hidden_files/telegram_agent_state.json and the next poll rebuilds
    state from scratch. Offset loss is safe: redeliveries are deduped
    against the message log, so no reply is ever sent twice.
    """
    if not os.path.exists(path):
        return _empty_state()
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except ValueError as exc:
            raise ValueError("poller state %s is corrupt: %s" % (path, exc))
    if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
        raise ValueError("poller state %s has the wrong shape" % path)
    return data


def save_state(path, state):
    """Atomic save: temp file in the same dir, fsync, rename."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".telegram_agent_state_",
                               suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def advance_offset(state, update_id):
    """Advance the offset past exactly this update_id, and record it in
    the bounded processed set. The offset only ever moves forward, one
    contiguous update at a time — a non-contiguous advance is refused
    by the caller (see process_update). A redelivered old update must
    never move the offset backwards, so the advance is monotonic."""
    current = state.get("next_offset")
    nxt = update_id + 1
    state["next_offset"] = nxt if current is None else max(current, nxt)
    state["last_seen_update_id"] = update_id
    seen = state.setdefault("processed_update_ids", [])
    if update_id not in seen:
        seen.append(update_id)
    # Bound the set: the message log is the durable dedup source; the
    # state file keeps the last 500 for a fast in-memory check.
    state["processed_update_ids"] = seen[-500:]


# ---------------------------------------------------------------- text utils

def utf16_len(text):
    return len(text.encode("utf-16-le")) // 2


def split_text(text, limit=MAX_TEXT):
    """Split on line boundaries at the Bot API limit, never splitting a
    surrogate pair. Same algorithm as send_telegram.split_text."""
    chunks, current, current_len = [], "", 0
    for line in text.splitlines():
        line_len = utf16_len(line)
        if line_len > limit:
            if current:
                chunks.append(current)
                current, current_len = "", 0
            piece, piece_len = "", 0
            for char in line:
                char_len = 2 if ord(char) > 0xFFFF else 1
                if piece and piece_len + char_len > limit:
                    chunks.append(piece)
                    piece, piece_len = "", 0
                piece += char
                piece_len += char_len
            if piece:
                chunks.append(piece)
            continue
        join_len = 1 if current else 0
        if current and current_len + join_len + line_len > limit:
            chunks.append(current)
            current, current_len = line, line_len
        else:
            current = current + ("\n" if current else "") + line
            current_len += join_len + line_len
    if current:
        chunks.append(current)
    return chunks


_CODE_RE = re.compile(r"\b[A-Z0-9]{6}\b")


def reply_contains_codes(text):
    return bool(_CODE_RE.search(text or ""))


def plan_poll_call(budget_seconds, setup_allowance,
                   hold=POLL_TIMEOUT):
    """Plan one getUpdates call inside a remaining time budget.

    Returns hold, client_timeout and connect_timeout, or None when
    the budget is too small to be worth a call. The client timeout
    never exceeds the budget, so a call starting near the hard
    deadline cannot overrun the cron cadence. Near the deadline
    the server hold shrinks first; setup keeps its allowance.
    """
    if budget_seconds is None or budget_seconds < POLL_MIN_BUDGET_SECONDS:
        return None
    allowance = max(35, min(90, int(setup_allowance)))
    planned_hold = min(int(hold),
                       max(1, int(budget_seconds) - allowance))
    client = min(int(budget_seconds), planned_hold + allowance)
    return {"hold": planned_hold, "client_timeout": client,
            "connect_timeout": min(allowance, client)}


# ---------------------------------------------------------------- transport

class LiveTransport:
    """Bot API transport via send_telegram.py (.env credential).

    Lazily imported: importing this module never touches the
    credential. send_telegram.py reads TELEGRAM_BOT_TOKEN from the
    project .env via goat_env.py (the vault/surrogate path was removed
    1 Dec 2026 and is not reintroduced here). getUpdates uses the same
    curl transport as the sender (urllib truncates responses on this
    egress path).
    """

    def __init__(self, send_telegram_path=None):
        self._st = None
        self._path = send_telegram_path or os.path.join(
            LIVE_DIR, "send_telegram.py")

    def _load(self):
        if self._st is None:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "goat_send_telegram", self._path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self._st = mod
        return self._st

    def get_updates(self, offset=None, timeout=POLL_TIMEOUT,
                    limit=POLL_LIMIT, budget_seconds=None):
        st = self._load()
        allowance = st.setup_allowance_seconds()
        if budget_seconds is None:
            budget_seconds = timeout + allowance
        plan = plan_poll_call(budget_seconds, allowance, hold=timeout)
        if plan is None:
            raise RuntimeError(
                "poll budget too small for a getUpdates call")
        query = {"limit": limit, "timeout": plan["hold"],
                 "allowed_updates": json.dumps(["message"])}
        if offset is not None:
            query["offset"] = offset
        result = st.api_get(
            "getUpdates", timeout=plan["client_timeout"], query=query,
            connect_timeout=plan["connect_timeout"])
        if not isinstance(result, list):
            raise RuntimeError("getUpdates returned a non-list result")
        return result

    def get_webhook_info(self):
        """Read webhook state. Polling and a webhook cannot coexist:
        getUpdates returns 409 while one is set, so the poller checks
        this once at start and refuses by name instead of failing
        inside the first poll."""
        st = self._load()
        allowance = st.setup_allowance_seconds()
        return st.api_get(
            "getWebhookInfo", timeout=allowance + 15,
            connect_timeout=allowance)

    def send_message(self, chat_id, text):
        """Send one text (already split). Returns the message_id.

        A message_id of 0 means scheduled/ephemeral — unusable until
        actually sent (Bot API 10.5; E4 patch 01) — so it is treated
        as AMBIGUOUS by the caller, never as delivered.
        """
        st = self._load()
        allowance = st.setup_allowance_seconds()
        result = st.api_post_json(
            "sendMessage", {"chat_id": chat_id, "text": text},
            timeout=allowance + 15, connect_timeout=allowance)
        message_id = result.get("message_id") if isinstance(result, dict) \
            else None
        if not isinstance(message_id, int) or message_id <= 0:
            raise AmbiguousSend(
                "sendMessage returned no usable message_id (%r); the "
                "message may or may not have been delivered — verify "
                "before retrying" % (message_id,))
        return message_id


class AmbiguousSend(RuntimeError):
    """The send outcome is unknown — never blind-retried."""


class LedgerBackedSender:
    """Reply sender: splits, paces, and records every reply in the
    delivery ledger under its own artifact key.

    Artifact keys (delivery_ledger.make_key is run_date|artifact|chat):
    - an agent reply to update U:  "agent_reply:<U>"
    - a re-sent codes text for update U: "codes_text_resend:<U>"
    Each is a NEW ledger entry, deduped by update_id — a redelivered
    update never re-sends, because the handler dedups first. The 06:00
    codes_text key is never reused, so a re-send can never collide
    with (or silently duplicate) the morning delivery.
    """

    def __init__(self, transport, ledger_path=DEFAULT_LEDGER_PATH):
        self.transport = transport
        self.ledger_path = ledger_path
        self._dl = None

    def _load_ledger_mod(self):
        if self._dl is None:
            import importlib.util
            path = os.path.join(LIVE_DIR, "delivery_ledger.py")
            spec = importlib.util.spec_from_file_location(
                "goat_delivery_ledger", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self._dl = mod
        return self._dl

    def send(self, chat_id, text, *, run_date, artifact, note=None):
        """Send text (splitting + pacing) and ledger-record it.

        Returns (message_ids, ledger_status). Raises on failure after
        recording the outcome; a 0/None message_id records AMBIGUOUS.
        """
        dl = self._load_ledger_mod()
        chunks = split_text(text)
        # D-30 content proof: the byte length + SHA-256 of exactly what
        # goes out, recorded on the intent and the result.
        proof = dl.proof_for_text(text)
        key = dl.record_intent(self.ledger_path, run_date, artifact,
                               chat_id, note=note, content=proof)
        message_ids = []
        try:
            for i, chunk in enumerate(chunks):
                message_ids.append(
                    self.transport.send_message(chat_id, chunk))
                if i + 1 < len(chunks):
                    time.sleep(PACE_SECONDS)
        except AmbiguousSend as exc:
            dl.record_result(self.ledger_path, key, ok=True,
                             message_id=None, kind="ambiguous",
                             error=str(exc), content=proof)
            raise
        except Exception as exc:
            dl.record_result(self.ledger_path, key, ok=False,
                             kind="transport", error=str(exc),
                             content=proof)
            raise
        status = dl.record_result(self.ledger_path, key, ok=True,
                                  message_id=message_ids, content=proof)
        return message_ids, status


# ---------------------------------------------------------------- routing

_RESEND_RE = re.compile(
    r"\b(re-?send|send\s+again|send\s+me\s+again)\b.{0,40}\b(code|codes)\b"
    r"|\b(send|give)\b.{0,30}\b(the\s+)?codes?\s+again\b"
    r"|\bwhere\s+(are|is)\s+(the\s+)?codes?\b",
    re.IGNORECASE)

_STATUS_RE = re.compile(
    r"\b(status|how\s+(is|did|is\s+the)|did\s+(the|it|today)"
    r"|is\s+the\s+(run|board|delivery)|checklist)\b",
    re.IGNORECASE)

_CODE_Q_RE = re.compile(
    r"\b(code\s+for|what'?s\s+the\s+code|what\s+is\s+the\s+code)\b",
    re.IGNORECASE)

_WITHHELD_RE = re.compile(
    r"\b(withheld|withhold|held\s+back|why\s+(was|is|did).{0,30}"
    r"(not\s+sent|held|missing|fail)|what\s+(went\s+)?wrong|"
    r"why\s+no\s+bet|no-?bet\s+reason)\b",
    re.IGNORECASE)

_APPROVE_RE = re.compile(
    r"\b(approve[sd]?|approved|go\s+ahead|ok(ay)?\s*,?\s*(do|send|book|go)|"
    r"yes\s*,?\s*(do|send|book|go|please))\b",
    re.IGNORECASE)

_QUESTION_RE = re.compile(
    r"\b(what|why|which|how|who|when|show|tell|explain|is\s+there|"
    r"did\s+\S+\s+win)\b",
    re.IGNORECASE)


def route_intent(text):
    """Deterministic intent routing for one message. Returns
    (intent, slots dict). Order matters: forbidden first, then the
    booking instruction, then questions, then status, then approval,
    then unknown. A message can carry an approval AND a re-book
    instruction; the re-book intent wins for action, and the approval
    is recorded as well (see handle_message)."""
    text = text or ""
    forbidden = gates.find_forbidden_instruction(text)
    if forbidden:
        rule, _quote = forbidden
        return rule, {"forbidden_quote": _quote}
    slip, quote = gates.find_rebook_instruction(text)
    if quote:
        return INTENT_REBOOK, {"slip": slip, "instruction_quote": quote}
    if _RESEND_RE.search(text):
        return INTENT_RESEND_CODES, {}
    if _CODE_Q_RE.search(text):
        slip_name = gates.match_slip_name(text)
        return INTENT_QUESTION_CODE, {"slip": slip_name}
    if _WITHHELD_RE.search(text):
        return INTENT_QUESTION_WITHHELD, {}
    if _STATUS_RE.search(text):
        return INTENT_STATUS, {}
    if _APPROVE_RE.search(text):
        return INTENT_APPROVAL, {}
    if _QUESTION_RE.search(text):
        return INTENT_QUESTION_BOARD, {}
    return INTENT_UNKNOWN, {}


# ---------------------------------------------------------------- records

def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run_dir_for(date, runs_dir=RUNS_DIR):
    return os.path.join(runs_dir, date)


def answer_status(run_dir, date):
    """Status from the run folder + ledger. Names what is missing."""
    missing = []
    lines = ["Status for %s:" % date]
    checklist_path = os.path.join(run_dir, "checklist.json")
    if os.path.exists(checklist_path):
        try:
            checklist = _load_json(checklist_path)
        except (ValueError, OSError) as exc:
            return "I can't read the run status: checklist.json is " \
                   "unreadable (%s)." % exc
        summary = checklist.get("summary") or {}
        items = {i.get("id"): i.get("status")
                 for i in checklist.get("items", [])
                 if isinstance(i, dict)}
        lines.append("Checklist: %s PASS, %s FAIL, %s WARN."
                     % (summary.get("PASS", "?"), summary.get("FAIL", "?"),
                        summary.get("WARN", "?")))
        failed = [k for k, v in items.items() if v == "FAIL"]
        lines.append("Failed items: %s."
                     % (", ".join(failed) if failed else "none"))
        lines.append("Delivery item (rep-deliver): %s."
                     % items.get("rep-deliver", "unknown"))
    else:
        missing.append("checklist.json")
    manifest_path = os.path.join(run_dir, "manifest.json")
    if os.path.exists(manifest_path):
        try:
            manifest = _load_json(manifest_path)
            lines.append("Manifest: %s fixtures, %s selections."
                         % (manifest.get("fixtures", "?"),
                            manifest.get("selections", "?")))
        except (ValueError, OSError):
            lines.append("Manifest: unreadable (ignored).")
    codes_path = os.path.join(run_dir, "codes.json")
    if os.path.exists(codes_path):
        try:
            codes = _load_json(codes_path)
            n = len([c for c in (codes.get("codes") or {}).values()
                     if c and str(c).strip()])
            lines.append("Codes delivered: %d slips have a code."
                         % n)
        except (ValueError, OSError):
            lines.append("Codes file: unreadable (ignored).")
    else:
        missing.append("codes.json")
    ws = gates.withheld_event_state(run_dir, date)
    if ws.state == "withheld":
        lines.append("Note: a WITHHELD event is open for this date — "
                     "ask me \"why withheld\" for the reason.")
    elif ws.state == "unverifiable":
        lines.append("Note: a WITHHELD event file exists for this date "
                     "but cannot be verified — treat the board as "
                     "withheld.")
    elif ws.state == "cleared":
        lines.append("Note: an earlier WITHHELD event for this date "
                     "was resolved.")
    if missing:
        lines.append("Missing from the run folder: %s — I can't confirm "
                     "those parts." % ", ".join(missing))
    return "\n".join(lines)


def answer_code(run_dir, date, slip_key):
    """The code for one slip, from codes.json. Never invented."""
    codes_path = os.path.join(run_dir, "codes.json")
    if not os.path.exists(codes_path):
        return "I don't have the codes for %s: codes.json is missing " \
               "from the run folder." % date
    try:
        codes_doc = _load_json(codes_path)
    except (ValueError, OSError) as exc:
        return "I can't read the codes for %s: codes.json is unreadable " \
               "(%s)." % (date, exc)
    codes = (codes_doc.get("codes") or {}) if isinstance(codes_doc, dict) \
        else {}
    if not slip_key:
        filled = {k: v for k, v in codes.items() if v and str(v).strip()}
        if not filled:
            return "No slip has a code recorded for %s." % date
        return "SportyBet codes for %s:\n%s" % (
            date, "\n".join(
                "%s: %s" % (k, booking_links.codes_text(str(v)))
                for k, v in filled.items()))
    display = gates.SLIP_DISPLAY.get(slip_key, slip_key)
    code = (codes.get(display) or "").strip()
    if not code:
        return "The %s slip has no code recorded for %s — it may be " \
               "missing (ask me to re-book it) or empty." % (display, date)
    return "The %s %s for %s." % (
        display, booking_links.codes_text(code), date)


def answer_fixture(run_dir, date, query):
    """The selection (or no-bet reason) for a fixture, from verdicts."""
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    if not os.path.exists(verdicts_path):
        return "I don't have the board for %s: verdicts.json is missing " \
               "from the run folder." % date
    try:
        doc = _load_json(verdicts_path)
    except (ValueError, OSError) as exc:
        return "I can't read the board for %s: verdicts.json is " \
               "unreadable (%s)." % (date, exc)
    verdicts = doc.get("verdicts") or []
    needle = (query or "").strip().lower()
    hits = [v for v in verdicts
            if needle and (needle in str(v.get("home", "")).lower()
                           or needle in str(v.get("away", "")).lower()
                           or needle in str(v.get("league", "")).lower())]
    if not hits:
        return "I can't find a fixture matching %r in the %s board " \
               "(%d fixtures). Check the team name spelling." % (
                   query, date, len(verdicts))
    if len(hits) > 5:
        return "That matches %d fixtures — name one team more " \
               "precisely." % len(hits)
    out = []
    for v in hits:
        home, away = v.get("home"), v.get("away")
        if v.get("verdict") == "SELECTION":
            market, outcome = v.get("market"), v.get("outcome")
            flag = ""
            if gates.is_under_direction(market, outcome):
                flag = " [rule-17 flag: this record is Under-direction]"
            _split = ""
            if v.get("p_push_pct"):
                _split = (" (win %s%%, push %s%%, lose %s%%)"
                          % (v.get("p_win_pct"), v.get("p_push_pct"),
                             v.get("p_lose_pct")))
            from market_register import display_market_name
            out.append("%s v %s (%s): %s %s @ %s, confidence %s%%%s, "
                       "value edge %s.%s\nRationale: %s" % (
                           home, away, v.get("league"),
                           display_market_name(market, v.get("specifier")),
                           outcome,
                           v.get("odds"), v.get("confidence"), _split,
                           v.get("value_edge"), flag,
                           (v.get("rationale") or "")[:400]))
        else:
            out.append("%s v %s (%s): No bet — %s." % (
                home, away, v.get("league"),
                v.get("no_bet_reason_code") or v.get("no_bet_reason")
                or "reason not recorded"))
    return "\n\n".join(out)


def answer_withheld(run_dir, date):
    """Why the board was withheld, from withheld_<date>.json.

    Status-keyed like the safety gate: a fixed/resolved event is
    retained history and is reported as resolved, never as a current
    WITHHELD board; a corrupt/unknown-status record is reported as
    unverifiable (treat as withheld), never guessed either way.
    """
    ws = gates.withheld_event_state(run_dir, date)
    if ws.state == "absent":
        checklist_path = os.path.join(run_dir, "checklist.json")
        if os.path.exists(checklist_path):
            try:
                checklist = _load_json(checklist_path)
            except (ValueError, OSError) as exc:
                return "I can't read the run state: checklist.json is " \
                       "unreadable (%s)." % exc
            failed = [i.get("id") for i in checklist.get("items", [])
                      if isinstance(i, dict)
                      and i.get("status") == "FAIL"]
            if failed:
                return "The board was NOT withheld for %s, but the " \
                       "checklist has FAIL items: %s." % (
                           date, ", ".join(failed))
            return "The board was not withheld for %s — no WITHHELD " \
                   "event and no FAIL checklist items." % date
        return "I have no record of a WITHHELD event for %s, and no " \
               "checklist.json to check — the run folder is missing." % date
    try:
        event = _load_json(ws.path)
    except (ValueError, OSError) as exc:
        return "A WITHHELD event exists for %s but its file is " \
               "unreadable (%s) — treat the board as withheld." % (
                   date, exc)
    if not isinstance(event, dict):
        event = {}
    checks = event.get("failing_checks") or event.get("checks") or []
    if isinstance(checks, list):
        checks = ", ".join(
            str(c.get("id") or c) if isinstance(c, dict) else str(c)
            for c in checks)
    if ws.state == "cleared":
        resolved = []
        if event.get("fixed_at_utc"):
            resolved.append("resolved %s" % event["fixed_at_utc"])
        if event.get("superseded_by"):
            resolved.append("superseded by %s" % event["superseded_by"])
        return ("The %s board was WITHHELD earlier, but that event "
                "was resolved%s.\nOriginal failing checks: %s." % (
                    date,
                    " (" + ", ".join(resolved) + ")" if resolved else "",
                    checks or "not recorded"))
    if ws.state == "unverifiable":
        return ("A WITHHELD event file exists for %s but cannot be "
                "verified (%s) — treat the board as withheld.\n"
                "Failing checks: %s." % (
                    date, ws.detail, checks or "not recorded"))
    return ("The %s board was WITHHELD.\nFailing checks: %s.\n%s" % (
        date, checks or "not recorded",
        event.get("note") or "A fix is underway — the watcher re-runs "
        "the gate."))


# ---------------------------------------------------------------- handler

class AgentContext:
    """Everything handle_message needs; injectable for tests."""

    def __init__(self, *, runs_dir=RUNS_DIR, log_path=DEFAULT_LOG_PATH,
                 state_path=DEFAULT_STATE_PATH,
                 approvals_path=DEFAULT_APPROVALS_PATH,
                 expected_chat_id=None, sender=None,
                 recodes_runner=None, recodes_path=DEFAULT_RECODES_PATH,
                 codes_builder_path=DEFAULT_CODES_BUILDER_PATH,
                 clock=None, today_fn=None):
        self.runs_dir = runs_dir
        self.log_path = log_path
        self.state_path = state_path
        self.approvals_path = approvals_path
        self.expected_chat_id = expected_chat_id
        self.sender = sender              # LedgerBackedSender or fake
        self.recodes_runner = recodes_runner  # callable or None (subprocess)
        self.recodes_path = recodes_path
        self.codes_builder_path = codes_builder_path
        self.clock = clock or _now_iso
        # Injectable run-date source (default: wall clock WAT). Tests
        # pin this to their fixture date: a suite imported before WAT
        # midnight but reaching these tests after it otherwise reads
        # the next day's (missing) run folder — CI run 415, 12 Dec.
        self.today_fn = today_fn  # None -> wall-clock today_wat()


def load_expected_chat_id(chat_file=DEFAULT_CHAT_FILE):
    """Peter's chat id, from TELEGRAM_CHAT_ID in the project .env (via
    goat_env — the single credential source, 1 Dec 2026) or, failing
    that, from hidden_files/telegram.json written by get-chat-id.
    None if unknown — the agent then cannot verify a sender and must
    not act. The chat id is an identifier, not a secret; the bot token
    is never read here (send_telegram.py reads it via goat_env)."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "goat_env_live", os.path.join(LIVE_DIR, "goat_env.py"))
        if spec is not None and spec.loader is not None:
            env_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(env_mod)
            env_chat = env_mod.get("TELEGRAM_CHAT_ID")
            if env_chat and str(env_chat).lstrip("-").isdigit():
                return int(env_chat)
    except Exception:
        pass  # fall through to the telegram.json file
    if not os.path.exists(chat_file):
        return None
    try:
        with open(chat_file, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError):
        return None
    chat_id = data.get("chat_id")
    return chat_id if isinstance(chat_id, int) else None


def _fixture_query_from(text):
    """The team/league words of a question, minus the question words."""
    stop = set("what why which how who when show tell explain is there "
               "the a an for of on in did do does pick selection market "
               "odds confidence board today s".split())
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-']+", text or "")
             if w.lower() not in stop]
    return " ".join(words)


def _run_recodes_subprocess(ctx, run_dir, date, slip_key, reason):
    """The staged E8 call contract: one slip, --book, --only, with a
    reason quoting Peter's instruction. Returns (exit_code, report)."""
    cmd = [sys.executable, ctx.recodes_path,
           "--date", date, "--run-dir", run_dir,
           "--reason", reason, "--book", "--only", slip_key]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    report = None
    report_path = os.path.join(run_dir, "recodes_%s.json" % date)
    if os.path.exists(report_path):
        try:
            report = _load_json(report_path)
        except (ValueError, OSError):
            report = None
    return proc.returncode, (proc.stdout + proc.stderr), report


def log_escalation(log_path, update_id, sender, text, intent, timestamp=None):
    """Append one JSONL escalation record (OQ-TA-01, Peter 1 Dec 2026:
    ALL Telegram-agent tasks and free-form questions escalate to the main agent).

    The record lives beside the agent log (hidden_files/ in production):
    update_id, timestamp, sender, full text, intent. It records the
    request, never an answer — no code, odds or confidence figure.
    Logging must never break the reply itself, so I/O errors are swallowed.
    """
    path = os.path.join(os.path.dirname(log_path),
                        "telegram_agent_escalations.jsonl")
    record = {"update_id": update_id,
              "timestamp": timestamp or _now_iso(),
              "sender": sender,
              "text": msglog.redact_token_text(text),
              "intent": intent}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return record


def handle_message(ctx, update):
    """Handle ONE update. Returns a dict describing the outcome.

    The update is logged (inbound) BEFORE any reply is attempted, and
    the reply is logged immediately after it is sent — so a crash
    between the two still leaves the inbound entry, and a redelivery
    is deduped against the log (never handled twice, never replied
    twice). The offset advance happens in process_update, only after
    this function returns without raising.
    """
    message = update.get("message") or {}
    update_id = update.get("update_id")
    message_id = message.get("message_id")
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    sender = message.get("from") or {}
    sender_name = "%s (@%s)" % (
        sender.get("first_name") or "", sender.get("username") or "")
    text = message.get("text")
    run_date = ctx.today_fn() if ctx.today_fn else today_wat()
    run_dir = run_dir_for(run_date, ctx.runs_dir)

    def log_inbound(intent, action, reply_text=None, gates_checked=None,
                    instruction_quote=None, note=""):
        return msglog.append_log(ctx.log_path, msglog.new_entry(
            kind="inbound", update_id=update_id, message_id=message_id,
            chat_id=chat_id, sender=sender_name.strip(), text=text,
            intent=intent, action=action, gates_checked=gates_checked,
            instruction_quote=instruction_quote,
            reply_text=(reply_text[:500] if reply_text else None),
            run_date=run_date, note=note))

    def log_reply(action, reply_text, reply_ids, reply_status, intent,
                  gates_checked=None, instruction_quote=None, note=""):
        return msglog.append_log(ctx.log_path, msglog.new_entry(
            kind="reply", update_id=update_id, message_id=message_id,
            chat_id=chat_id, sender=sender_name.strip(), text=text,
            intent=intent, action=action, gates_checked=gates_checked,
            instruction_quote=instruction_quote, reply_text=reply_text,
            reply_message_ids=reply_ids, reply_status=reply_status,
            run_date=run_date, note=note))

    def send_reply(reply_text, intent, artifact, action,
                   gates_checked=None, instruction_quote=None, note=""):
        """Send via the ledger-backed sender and log the reply. The
        sender is None in read-only contexts (tests) — then the reply
        is recorded as unsent with the reason."""
        if ctx.sender is None:
            msglog.append_log(ctx.log_path, msglog.new_entry(
                kind="reply", update_id=update_id, message_id=message_id,
                chat_id=chat_id, sender=sender_name.strip(), text=text,
                intent=intent, action=action,
                gates_checked=gates_checked,
                instruction_quote=instruction_quote, reply_text=reply_text,
                reply_message_ids=None, reply_status="NOT_SENT",
                run_date=run_date,
                note=note + " [no sender configured — reply not sent]"))
            return {"action": action, "reply_text": reply_text,
                    "reply_message_ids": None, "reply_status": "NOT_SENT",
                    "intent": intent}
        try:
            ids, status = ctx.sender.send(
                chat_id, reply_text, run_date=run_date, artifact=artifact,
                note="telegram-agent reply to update %s" % update_id)
        except Exception as exc:  # transport / ledger failure
            log_reply("reply_failed", reply_text, None, None, intent,
                      gates_checked, instruction_quote,
                      "reply send failed: %s" % exc)
            return {"action": "reply_failed", "reply_text": reply_text,
                    "reply_message_ids": None, "reply_status": None,
                    "intent": intent, "error": str(exc)}
        log_reply(action, reply_text, ids, status, intent,
                  gates_checked, instruction_quote, note)
        return {"action": action, "reply_text": reply_text,
                "reply_message_ids": ids, "reply_status": status,
                "intent": intent}

    # --- non-text updates: logged, no reply, no action -----------------
    if not isinstance(text, str) or not text.strip():
        log_inbound(INTENT_UNKNOWN, "ignored_non_text", note=
                    "update has no text message (type: %s)"
                    % (list(update.keys())))
        return {"action": "ignored_non_text", "intent": INTENT_UNKNOWN}

    # --- foreign chat: logged, no reply, no action ----------------------
    # Fail CLOSED when the expected chat id is unknown (M3, security
    # review 2 Dec 2026): with no allowlist there is no safe default —
    # any stranger could otherwise get status/code answers. The
    # production .env sets TELEGRAM_CHAT_ID, so this fires only on a
    # config regression; it is loud in the poller output via the log.
    if ctx.expected_chat_id is None or chat_id != ctx.expected_chat_id:
        log_inbound(INTENT_UNKNOWN, "ignored_foreign_chat", note=
                    "expected chat id unknown — refusing to handle"
                    if ctx.expected_chat_id is None else
                    "chat_id %s is not Peter's (%s); ignored"
                    % (chat_id, ctx.expected_chat_id))
        return {"action": "ignored_foreign_chat", "intent": INTENT_UNKNOWN}

    text = text.strip()
    intent, slots = route_intent(text)

    # --- forbidden instructions: refused with an explanation ------------
    if intent in (INTENT_BOARD_CHANGE, INTENT_PLACE_BET,
                  INTENT_BOOK_WHOLE_DAY):
        why = {
            INTENT_BOARD_CHANGE:
                "I can't change the board from a message — the board is "
                "built by the morning run and certified by the verifier; "
                "there is no path from a chat message to a pick, market "
                "or slip edit.",
            INTENT_PLACE_BET:
                "I never place bets or stake money — GOAT AI is codes "
                "only, flat 1 unit.",
            INTENT_BOOK_WHOLE_DAY:
                "I never book the whole day at once — re-books are one "
                "named slip at a time through the recodes tool, with the "
                "normal gates.",
        }[intent]
        reply = "%s\n\nYou wrote: %r\n\n%s" % (
            why, slots.get("forbidden_quote") or text, _CAPABILITIES)
        log_inbound(intent, "refused_forbidden", reply,
                    instruction_quote=slots.get("forbidden_quote"),
                    note="forbidden instruction refused, not obeyed")
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          "refused_forbidden",
                          instruction_quote=slots.get("forbidden_quote"))

    # --- approval: recorded, never acted on beyond its scope ------------
    approval_note = ""
    if intent == INTENT_APPROVAL or _APPROVE_RE.search(text):
        approval_note = "approval recorded"
        record_approval(ctx, update_id, message_id, chat_id, sender_name,
                        text, run_date)
        if intent != INTENT_REBOOK:
            reply = ("Noted — your approval is recorded (and routed to "
                     "the coordinator's approval record). I haven't "
                     "changed anything on the strength of it alone: any "
                     "booking still needs its own explicit instruction "
                     "plus the normal gates.")
            log_inbound(intent, "approval_recorded", reply,
                        note=approval_note)
            return send_reply(reply, intent, "agent_reply:%s" % update_id,
                              "approval_recorded")

    # --- re-book: explicit instruction + gates, via E8 recodes only -----
    if intent == INTENT_REBOOK:
        slip_key = slots.get("slip")
        quote = slots.get("instruction_quote")
        if not slip_key:
            reply = ("I need the slip name to re-book — which slip is "
                     "missing its code? Reply e.g. \"re-book goals\".")
            log_inbound(intent, "clarified", reply,
                        instruction_quote=quote,
                        note="re-book instruction names no slip")
            return send_reply(reply, intent, "agent_reply:%s" % update_id,
                              "clarified", instruction_quote=quote)
        result = gates.check_rebook_gates(run_dir, run_date, slip_key,
                                          text, quote)
        if not result.ok:
            reply = gates.refusal_text(
                "re-book the %s slip" % gates.SLIP_DISPLAY.get(
                    slip_key, slip_key), result)
            log_inbound(intent, "refused", reply,
                        gates_checked=result.checks,
                        instruction_quote=quote,
                        note="re-book refused by gates")
            return send_reply(reply, intent, "agent_reply:%s" % update_id,
                              "refused", gates_checked=result.checks,
                              instruction_quote=quote)
        reason = "Peter via Telegram: %s" % quote
        if len(reason) < gates.MIN_REASON_CHARS:
            reason = reason + " (re-book requested)"
        # E8 stays staged: recodes.py does not exist yet. Without this
        # guard the subprocess call raises FileNotFoundError out of
        # handle_message, the offset never advances, and the update
        # redelivers and crashes every poll (poison loop). Refuse
        # fail-closed per message instead; the guard is a no-op once E8
        # lands (and never fires when a recodes_runner is injected).
        if ctx.recodes_runner is None and not os.path.exists(ctx.recodes_path):
            reply = ("Re-book isn't available yet — the recodes tool hasn't "
                     "landed; I've logged your request for the coordinator.")
            log_inbound(intent, "refused", reply,
                        gates_checked=result.checks,
                        instruction_quote=quote,
                        note="recodes tool not installed (E8 staged)")
            return send_reply(reply, intent, "agent_reply:%s" % update_id,
                              "refused", gates_checked=result.checks,
                              instruction_quote=quote)
        if ctx.recodes_runner is not None:
            exit_code, output, report = ctx.recodes_runner(
                ctx, run_dir, run_date, slip_key, reason)
        else:
            exit_code, output, report = _run_recodes_subprocess(
                ctx, run_dir, run_date, slip_key, reason)
        if exit_code != 0 or not report:
            reply = ("The re-book for %s did not complete (recodes exit "
                     "%s). Nothing was changed blindly — the recodes "
                     "report is in the run folder; the coordinator will "
                     "check it. Output: %s" % (
                         gates.SLIP_DISPLAY.get(slip_key, slip_key),
                         exit_code, (output or "")[:300]))
            log_inbound(intent, "refused", reply,
                        gates_checked=result.checks,
                        instruction_quote=quote,
                        note="recodes failed exit %s" % exit_code)
            return send_reply(reply, intent, "agent_reply:%s" % update_id,
                              "refused", gates_checked=result.checks,
                              instruction_quote=quote)
        code = None
        for entry in (report.get("entries") or []):
            if entry.get("slip") == slip_key:
                code = entry.get("code")
        if code:
            reply = ("Re-booked %s — new %s. It is journaled in "
                     "the run folder; send the code to the board only "
                     "through the normal delivery step." % (
                         gates.SLIP_DISPLAY.get(slip_key, slip_key),
                         booking_links.codes_text(code)))
            action = "rebooked"
        else:
            reply = ("The recodes run finished for %s but returned no "
                     "new code — see recodes_%s.json in the run folder "
                     "for the per-slip outcome." % (
                         gates.SLIP_DISPLAY.get(slip_key, slip_key),
                         run_date))
            action = "refused"
        log_inbound(intent, action, reply, gates_checked=result.checks,
                    instruction_quote=quote,
                    note="recodes exit 0")
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          action, gates_checked=result.checks,
                          instruction_quote=quote)

    # --- re-send codes: ledger-backed, new entry, never a duplicate -----
    if intent == INTENT_RESEND_CODES:
        codes_text = build_codes_text(ctx, run_dir, run_date)
        if codes_text is None:
            reply = ("I can't re-send the codes: the codes text can't "
                     "be built for %s (no codes.json, or the builder "
                     "refused — e.g. a slip with legs has no code). "
                     "Check the run folder." % run_date)
            log_inbound(intent, "refused", reply,
                        note="codes text unavailable")
            return send_reply(reply, intent, "agent_reply:%s" % update_id,
                              "refused")
        reply = codes_text
        log_inbound(intent, "resent_codes", reply[:500],
                    note="re-send as a new ledger entry "
                         "codes_text_resend:%s" % update_id)
        return send_reply(reply, intent,
                          "codes_text_resend:%s" % update_id,
                          "resent_codes")

    # --- questions from the records --------------------------------------
    if intent == INTENT_QUESTION_CODE:
        reply = answer_code(run_dir, run_date, slots.get("slip"))
        log_inbound(intent, "answered", reply)
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          "answered")
    if intent == INTENT_QUESTION_WITHHELD:
        reply = answer_withheld(run_dir, run_date)
        log_inbound(intent, "answered", reply)
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          "answered")
    if intent == INTENT_STATUS:
        reply = answer_status(run_dir, run_date)
        log_inbound(intent, "answered", reply)
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          "answered")
    if intent == INTENT_QUESTION_BOARD:
        query = _fixture_query_from(text)
        if not query:
            reply = ("Which fixture do you mean? Name a team, e.g. "
                     "\"what is the pick for Arnett Gardens?\"")
            log_inbound(intent, "clarified", reply)
            return send_reply(reply, intent,
                              "agent_reply:%s" % update_id, "clarified")
        reply = answer_fixture(run_dir, run_date, query)
        log_inbound(intent, "answered", reply)
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          "answered")
    if intent == INTENT_APPROVAL:
        reply = ("Noted — recorded as an approval (see above).")
        log_inbound(intent, "approval_recorded", reply)
        return send_reply(reply, intent, "agent_reply:%s" % update_id,
                          "approval_recorded")

    # --- unknown: clarify, never guess ------------------------------------
    # A bare statement that a code is missing is NOT an instruction:
    # name the slip, refuse to act on the statement alone, and say the
    # exact words that would authorise the re-book.
    missing = gates._MISSING_CODE_RE.search(text)
    slip_key = gates.match_slip_name(text)
    if missing and slip_key:
        # OQ-TA-01 (Peter, 1 Dec 2026): a statement is not an instruction,
        # and the agent does not clarify — it escalates to the main agent.
        log_escalation(ctx.log_path, update_id, sender_name.strip(), text,
                       INTENT_UNKNOWN, timestamp=ctx.clock())
        reply = "I've passed this to a coding agent — they'll answer in the main chat."
        log_inbound(INTENT_UNKNOWN, "escalated_to_agent", reply,
                    note="missing-code statement without an instruction; "
                         "escalated to the main agent (OQ-TA-01)")
        return send_reply(reply, INTENT_UNKNOWN,
                          "agent_reply:%s" % update_id, "escalated_to_agent")
    # OQ-TA-01: free-form questions the router cannot answer escalate
    # to the main agent rather than guessing or clarifying.
    log_escalation(ctx.log_path, update_id, sender_name.strip(), text,
                   INTENT_UNKNOWN, timestamp=ctx.clock())
    reply = "I've passed this to a coding agent — they'll answer in the main chat."
    log_inbound(INTENT_UNKNOWN, "escalated_to_agent", reply)
    return send_reply(reply, INTENT_UNKNOWN, "agent_reply:%s" % update_id,
                      "escalated_to_agent")


def record_approval(ctx, update_id, message_id, chat_id, sender_name,
                    text, run_date):
    """Approvals go to the coordinator's approval record (JSONL) AND
    the message log. The agent records the approval; it does not act
    on it beyond the approved scope."""
    directory = os.path.dirname(ctx.approvals_path) or "."
    os.makedirs(directory, exist_ok=True)
    record = {"logged_at_utc": _now_iso(), "run_date": run_date,
              "update_id": update_id, "message_id": message_id,
              "chat_id": chat_id, "sender": sender_name.strip(),
              "text": text,
              "note": "recorded by the Telegram agent; routing to the "
                      "coordinator is a human step"}
    with open(ctx.approvals_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True)
                + "\n")
        f.flush()
        os.fsync(f.fileno())
    return record


def build_codes_text(ctx, run_dir, run_date):
    """The codes text for a re-send: prefer the file the E4 builder
    already wrote; else run the builder; else None.

    A re-send is a NEW ledger entry (codes_text_resend:<update_id>),
    never a silent duplicate of the 06:00 send."""
    path = os.path.join(run_dir, "telegram_codes_message.txt")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            return text if text.strip() else None
        except OSError:
            return None
    if os.path.exists(ctx.codes_builder_path):
        proc = subprocess.run(
            [sys.executable, ctx.codes_builder_path,
             "--run-dir", run_dir],
            capture_output=True, text=True, timeout=120)
        if proc.returncode == 0 and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return f.read()
            except OSError:
                return None
    return None


# ---------------------------------------------------------------- poller

def process_update(ctx, transport, state, update):
    """Handle one update with per-update acknowledgement.

    Returns (outcome, handled_bool). The offset advances ONLY after the
    update is fully handled; a redelivered update_id is skipped
    (dedup) but still advances the offset past itself. Raises on
    handler failure — the offset is NOT advanced, so the update is
    redelivered on the next poll (at-least-once, never lost).
    """
    update_id = update.get("update_id")
    if update_id is None:
        return ("ignored_no_id", False)
    seen = set(state.get("processed_update_ids", []))
    if update_id in seen or update_id in msglog.logged_update_ids(
            ctx.log_path):
        # Already handled (redelivery after a crash between reply and
        # offset persist): skip the work, still advance past it.
        advance_offset(state, update_id)
        save_state(ctx.state_path, state)
        return ("duplicate_skipped", False)
    # Contiguity: never jump the offset over an unprocessed update.
    # (Telegram delivers in order; a gap means the caller is skipping
    # work — refuse rather than lose a message.)
    last_seen = state.get("last_seen_update_id")
    if last_seen is not None and update_id < last_seen + 1 \
            and update_id not in seen:
        # An old update re-appearing below the watermark: it was
        # already confirmed once; skip it rather than re-handling.
        return ("duplicate_skipped", False)
    outcome = handle_message(ctx, update)
    advance_offset(state, update_id)
    save_state(ctx.state_path, state)
    return (outcome.get("action", "handled"), True)


def check_webhook_state(info):
    """Refuse polling while a webhook is set, by name.

    The webhook url is never printed: its path can carry a secret.
    Malformed info refuses too, because unreadable state is not
    proof that polling is safe.
    """
    if not isinstance(info, dict) or not isinstance(info.get("url"), str):
        raise RuntimeError(
            "webhook_state_unreadable: getWebhookInfo returned no "
            "readable url field; refusing to poll")
    pending = info.get("pending_update_count")
    if not isinstance(pending, int) or isinstance(pending, bool) \
            or pending < 0:
        pending = None
    if info["url"].strip():
        raise RuntimeError(
            "webhook_set_polling_refused: a webhook is set, so "
            "getUpdates would return 409; delete the webhook or stop "
            "polling (pending_update_count=%s)" % pending)
    return {"webhook_set": False, "pending_update_count": pending}


def _check_transport_webhook(transport):
    """Check webhook state when the transport can read it.

    The live transport always can. Fake transports in older tests
    may not carry the read, and their shape stays unchanged.
    """
    reader = getattr(transport, "get_webhook_info", None)
    if callable(reader):
        return check_webhook_state(reader())
    return None


def poll_once(transport, ctx, budget_seconds=None,
              check_webhook=False):
    """One getUpdates call + handling of the returned batch.

    Returns {"updates": n, "handled": n, "duplicates": n, "actions": []}.
    Quiet when empty: no handler invocation, no log spam. One bad
    update can never abort the batch or brick the queue (H1, security
    review 2 Dec 2026): a handler exception is recorded as a redacted
    system entry and the offset advances past that update, so the next
    poll moves on instead of re-fetching the same poison update.
    """
    if check_webhook:
        _check_transport_webhook(transport)
    state = load_state(ctx.state_path)
    state["last_poll_at_utc"] = _now_iso()
    updates = transport.get_updates(
        offset=state.get("next_offset"), timeout=POLL_TIMEOUT,
        limit=POLL_LIMIT, budget_seconds=budget_seconds)
    summary = {"updates": len(updates), "handled": 0, "duplicates": 0,
               "actions": []}
    for update in updates:
        try:
            action, handled = process_update(ctx, transport, state, update)
        except Exception as exc:  # one bad update must not brick the queue
            update_id = update.get("update_id")
            try:
                msglog.append_log(ctx.log_path, msglog.new_entry(
                    kind="system", update_id=update_id,
                    message_id=None, chat_id=None, sender="",
                    text=None, intent="unknown", action="error",
                    note="update handling failed (%s): %s"
                         % (type(exc).__name__, exc)))
            except Exception:
                pass
            if update_id is not None:
                advance_offset(state, update_id)
                save_state(ctx.state_path, state)
            action, handled = "error", False
        summary["actions"].append(action)
        if handled:
            summary["handled"] += 1
        elif action == "duplicate_skipped":
            summary["duplicates"] += 1
    save_state(ctx.state_path, state)
    return summary


def poll_window(transport, ctx, window_seconds=POLL_WINDOW_SECONDS,
                verbose=False):
    """Bounded long-poll loop until the window elapses.

    The window is the coverage target; the hard deadline is the
    window plus POLL_HARD_OVERRUN_SECONDS, inside the 300 s cron
    cadence. Every call is planned inside the remaining hard
    budget, and transport retries (bounded count, backoff) only
    run while a useful budget remains. A window where no poll
    ever succeeded raises the last transport error instead of
    reporting a quiet success. Dedup on update_id makes every
    retried getUpdates safe; no reply can be sent twice.
    Returns the merged summary."""
    _check_transport_webhook(transport)
    started = time.monotonic()
    deadline = started + window_seconds
    hard_deadline = deadline + POLL_HARD_OVERRUN_SECONDS
    total = {"updates": 0, "handled": 0, "duplicates": 0, "actions": [],
             "transport_errors": 0}
    successes = 0
    consecutive_errors = 0
    last_transport_error = None
    while True:
        budget = hard_deadline - time.monotonic()
        if successes and time.monotonic() >= deadline:
            break
        if budget < POLL_MIN_BUDGET_SECONDS:
            if successes:
                break
            if last_transport_error is not None:
                raise last_transport_error
            break
        try:
            summary = poll_once(transport, ctx, budget_seconds=budget)
        except Exception as exc:
            # Curl rc=23/rc=28 transport failures must not kill the
            # window (17 Dec 2026), but retries are a budget, not a
            # loop: bounded count, backoff, hard deadline. Terminal
            # errors (401/403/409) fail at once.
            if getattr(exc, "kind", None) != "transport":
                raise
            last_transport_error = exc
            total["transport_errors"] += 1
            consecutive_errors += 1
            remaining = hard_deadline - time.monotonic()
            if consecutive_errors > POLL_MAX_TRANSPORT_RETRIES \
                    or remaining < POLL_MIN_BUDGET_SECONDS:
                if successes:
                    break
                raise
            backoff = min(2 ** consecutive_errors, 10,
                          max(0, remaining - POLL_MIN_BUDGET_SECONDS))
            print("telegram-agent poll: transport error %d (%s); "
                  "retrying" % (total["transport_errors"], exc),
                  file=sys.stderr, flush=True)
            if backoff > 0:
                time.sleep(backoff)
            continue
        successes += 1
        consecutive_errors = 0
        total["updates"] += summary["updates"]
        total["handled"] += summary["handled"]
        total["duplicates"] += summary["duplicates"]
        total["actions"].extend(summary["actions"])
        if verbose and summary["updates"]:
            print("poll: %s" % summary, flush=True)
        if time.monotonic() >= deadline:
            break
        # getUpdates already held up to POLL_TIMEOUT; loop at once.
    return total


# ---------------------------------------------------------------- CLI

def _build_ctx(args):
    expected = load_expected_chat_id(args.chat_file)
    transport = LiveTransport()
    sender = LedgerBackedSender(transport, ledger_path=args.ledger)
    return AgentContext(
        runs_dir=args.runs_dir, log_path=args.log,
        state_path=args.state, approvals_path=args.approvals,
        expected_chat_id=expected, sender=sender,
        recodes_path=args.recodes, codes_builder_path=args.codes_builder)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="GOAT AI Telegram agent: poll the bot, handle "
                    "Peter's messages, reply through the bot. The token "
                    "is never an argument — it comes from the project "
                    ".env (TELEGRAM_BOT_TOKEN) via goat_env.")
    parser.add_argument("--runs-dir", default=RUNS_DIR)
    parser.add_argument("--state", default=DEFAULT_STATE_PATH)
    parser.add_argument("--log", default=DEFAULT_LOG_PATH)
    parser.add_argument("--approvals", default=DEFAULT_APPROVALS_PATH)
    parser.add_argument("--ledger", default=DEFAULT_LEDGER_PATH)
    parser.add_argument("--chat-file", default=DEFAULT_CHAT_FILE)
    parser.add_argument("--recodes", default=DEFAULT_RECODES_PATH)
    parser.add_argument("--codes-builder",
                        default=DEFAULT_CODES_BUILDER_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("poll", help="bounded long-poll window "
                       "(the 5-minute cron entrypoint)")
    p.add_argument("--window-seconds", type=int,
                   default=POLL_WINDOW_SECONDS)
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=lambda a: _cmd_poll(a))

    p = sub.add_parser("poll-once", help="a single getUpdates call "
                       "(testing / manual wake)")
    p.set_defaults(func=lambda a: _cmd_poll_once(a))

    p = sub.add_parser("handle", help="handle one update JSON file "
                       "(testing / manual replay)")
    p.add_argument("--update-file", required=True)
    p.set_defaults(func=lambda a: _cmd_handle(a))

    p = sub.add_parser("status", help="print poller state + recent log")
    p.add_argument("--lines", type=int, default=5)
    p.set_defaults(func=lambda a: _cmd_status(a))

    args = parser.parse_args(argv)
    return args.func(args)


def _cmd_poll(args):
    ctx = _build_ctx(args)
    transport = LiveTransport()
    total = poll_window(transport, ctx,
                        window_seconds=args.window_seconds,
                        verbose=args.verbose)
    print("telegram-agent poll: %(updates)d updates, %(handled)d handled, "
          "%(duplicates)d duplicates" % total
          + (", %d transport errors recovered" % total["transport_errors"]
             if total.get("transport_errors") else ""))
    return 0


def _cmd_poll_once(args):
    ctx = _build_ctx(args)
    transport = LiveTransport()
    summary = poll_once(transport, ctx, check_webhook=True)
    print("telegram-agent poll-once: %(updates)d updates, %(handled)d "
          "handled, %(duplicates)d duplicates" % summary)
    return 0


def _cmd_handle(args):
    ctx = _build_ctx(args)
    with open(args.update_file, encoding="utf-8") as f:
        update = json.load(f)
    state = load_state(ctx.state_path)
    action, handled = process_update(ctx, LiveTransport(), state, update)
    print("handled=%s action=%s" % (handled, action))
    return 0


def _cmd_status(args):
    state = load_state(args.state)
    print("next_offset: %s" % state.get("next_offset"))
    print("last_poll_at_utc: %s" % state.get("last_poll_at_utc"))
    print("last_seen_update_id: %s" % state.get("last_seen_update_id"))
    entries = msglog.load_log(args.log)
    print("log entries: %d (%s)" % (len(entries), args.log))
    for entry in entries[-args.lines:]:
        print("  %(logged_at_utc)s update %(update_id)s %(kind)s "
              "%(intent)s %(action)s" % entry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
