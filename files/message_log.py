#!/usr/bin/env python3
"""Message log for the G.O.A.T. Telegram agent — the audit trail.

Every inbound message the bot receives and every reply the agent sends
is recorded here as one JSON object per line (JSONL). The log is the
audit trail for everything the agent did in the channel: an auditor can
reconstruct, for any update_id, what Peter wrote, what the agent
decided, which gates it checked, and what it sent back (with the
Telegram message_id of the reply).

Schema (version 1) — every entry carries all of these fields:
    schema_version  int     1
    logged_at_utc   str     ISO-8601 UTC timestamp of this log write
    kind            str     "inbound" | "reply" | "reply_failed" | "system"
    update_id       int     Telegram update_id (null for system entries)
    message_id      int     Telegram message_id of Peter's message
                            (null when the update had no message)
    chat_id         int     Telegram chat id the update came from
    sender          str     sender display name ("First (@user)" or "")
    text            str     the message text, verbatim (null for replies
                            that are not tied to a text message)
    intent          str     routed intent (see telegram_agent.ROUTE_*)
    action          str     what the agent did: "answered" | "resent_codes"
                            | "rebooked" | "refused" | "refused_forbidden"
                            | "ignored_foreign_chat" | "ignored_non_text"
                            | "duplicate_skipped" | "approval_recorded"
                            | "clarified" | "reply_sent" | "reply_failed"
                            | "poll_quiet" | "error"
    gates_checked   list    gate check records, each {"gate": str,
                            "passed": bool, "detail": str}
    instruction_quote str   the explicit instruction quoted from Peter's
                            message, when a booking action was gated on
                            it (null otherwise)
    reply_text      str     the exact text sent back (null on inbound
                            entries; truncated to 500 chars on the
                            inbound entry, full on the reply entry)
    reply_message_ids list  Telegram message_ids of the reply (null on
                            inbound entries)
    reply_status    str     ledger status of the reply: SENT | AMBIGUOUS
                            | FAILED_TERMINAL | NOT_SENT | null
    run_date        str     run date YYYY-MM-DD the entry relates to
    note            str     free-form detail (missing file named, refusal
                            reason, error text — never a token)

Rules enforced here, not just documented:
- append-only: entries are appended, never edited or deleted.
- atomic append: each line is written + flushed + fsynced before the
  caller proceeds (a crash after a reply is sent still leaves the
  inbound entry; the reply entry is written immediately after the send
  returns, and a redelivered update is deduped against this log, so a
  reply is never sent twice for one update_id).
- no secrets: the log never contains a bot token. append_log() REDACTS
  any token-shaped substring ("bot<digits>:" shaped material) to
  "<redacted-token>" and notes the redaction — it never refuses the
  entry, because refusing would brick the poller: the offset only
  advances after a successful log write, so a refused entry would be
  re-fetched and re-refused forever (H1, security review 2 Dec 2026).

Stdlib only. No import of the live pipeline.
"""

import json
import os
import re
import tempfile
from datetime import datetime, timezone

LOG_SCHEMA_VERSION = 1

# A Telegram bot token looks like <digits>:<~35 chars>. If one ever
# reaches this module it is a bug, not data — refuse to log it.
_TOKEN_RE = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b")

REQUIRED_FIELDS = (
    "schema_version", "logged_at_utc", "kind", "update_id", "message_id",
    "chat_id", "sender", "text", "intent", "action", "gates_checked",
    "instruction_quote", "reply_text", "reply_message_ids",
    "reply_status", "run_date", "note",
)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def new_entry(*, kind, update_id=None, message_id=None, chat_id=None,
              sender="", text=None, intent="unknown", action="",
              gates_checked=None, instruction_quote=None, reply_text=None,
              reply_message_ids=None, reply_status=None, run_date=None,
              note=""):
    """Build one log entry dict. Missing fields default to null/empty."""
    entry = {
        "schema_version": LOG_SCHEMA_VERSION,
        "logged_at_utc": _now_iso(),
        "kind": kind,
        "update_id": update_id,
        "message_id": message_id,
        "chat_id": chat_id,
        "sender": sender or "",
        "text": text,
        "intent": intent,
        "action": action,
        "gates_checked": list(gates_checked or []),
        "instruction_quote": instruction_quote,
        "reply_text": reply_text,
        "reply_message_ids": reply_message_ids,
        "reply_status": reply_status,
        "run_date": run_date,
        "note": note or "",
    }
    return entry


def redact_token_text(value):
    """Replace token-shaped substrings with "<redacted-token>".

    Non-strings pass through unchanged. Shared by append_log() and by
    telegram_agent.log_escalation() so no log file ever holds a token.
    """
    if isinstance(value, str):
        return _TOKEN_RE.sub("<redacted-token>", value)
    return value


def _redact_tokens(entry):
    """Redact token-shaped substrings in an entry's text fields.

    Returns the list of fields redacted (empty when nothing matched).
    The entry is mutated in place; the note records which fields were
    redacted so the audit trail stays honest about what was removed.
    """
    redacted = []
    for field in ("text", "reply_text", "note", "instruction_quote"):
        value = entry.get(field)
        if isinstance(value, str) and _TOKEN_RE.search(value):
            entry[field] = _TOKEN_RE.sub("<redacted-token>", value)
            redacted.append(field)
    if redacted:
        entry["note"] = (entry.get("note") or "") + \
            " [token-shaped text redacted in: %s]" % ", ".join(redacted)
    return redacted


def append_log(path, entry):
    """Append one entry (dict) to the JSONL log, atomically per line.

    Validates the schema (all REQUIRED_FIELDS present), redacts
    token-shaped text (never refuses — see module docstring, H1),
    creates parent dirs, appends one line, flushes and fsyncs.
    Returns the entry as written.
    """
    missing = [f for f in REQUIRED_FIELDS if f not in entry]
    if missing:
        raise ValueError("log entry missing fields: %s" % ", ".join(missing))
    if entry.get("schema_version") != LOG_SCHEMA_VERSION:
        raise ValueError("log entry schema_version must be %d"
                         % LOG_SCHEMA_VERSION)
    _redact_tokens(entry)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())
    return entry


def load_log(path):
    """Load all entries. Missing file -> []. Corrupt line -> ValueError."""
    if not os.path.exists(path):
        return []
    entries = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except ValueError as exc:
                raise ValueError("corrupt log line %d in %s: %s"
                                 % (lineno, path, exc))
    return entries


def logged_update_ids(path):
    """Set of update_ids with an inbound entry (the dedup source)."""
    ids = set()
    for entry in load_log(path):
        if entry.get("kind") == "inbound" and entry.get("update_id") is not None:
            ids.add(entry["update_id"])
    return ids


def find_entries(path, *, update_id=None, kind=None, action=None):
    """Filter loaded entries by update_id / kind / action."""
    out = []
    for entry in load_log(path):
        if update_id is not None and entry.get("update_id") != update_id:
            continue
        if kind is not None and entry.get("kind") != kind:
            continue
        if action is not None and entry.get("action") != action:
            continue
        out.append(entry)
    return out
